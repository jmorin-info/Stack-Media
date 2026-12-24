#!/usr/bin/env python3
"""liens-veille.py (socle-suite-20261224, partie C, demande de jmorin) : « si un film est périmé sur AllDebrid, rechercher de nouveau puis
proposer de garder le film sur le disque ».

1. Détection (chaque heure, à la suite de media-rapatriement-surveiller, sans nouvelle minuterie) : pour chaque film (Radarr) et chaque
   épisode (fichiers des dossiers de séries) qui est un LIEN vers le débrideur, on regarde seulement si la cible existe encore dans le montage
   (métadonnées : aucun fichier lu, rien vers la box). Montage vide ou illisible : passage sauté (jamais de faux « liens morts »).
   Un lien n'est déclaré mort qu'après CONFIRMATIONS passages successifs (le montage rafraîchit sa liste par intervalles).
2. États, un par titre (film « film:ID », saison « saison:<dossier>:<Season NN> ») dans config/demandes/data/liens/etat.json (lu par la page) :
   « pret » (lien valable), « a-renouveler » (lien mort, relance en cours), « renouvele » (nouvelle version arrivée, 7 jours), « introuvable »
   (ESSAIS_MAX recherches sans version au moins égale ; rien n'est supprimé).
3. Relance : UNE recherche par titre (film : /release?movieId ; épisodes : par épisode, ou par saison hors animé ; JAMAIS de recherche de
   saison sur un animé), budget des indexeurs lu avant chacune (qualite_lib.budget_requetes, fond), plafond commun de la nuit (plafond_nuit,
   classe « defaut » : correction). Choix : la MÊME version si elle est encore en cache, sinon la meilleure version au moins égale selon le
   classement de qualite_lib (candidats : langues, éditions, garde B-6) ; une version moindre n'est JAMAIS prise : le titre passe
   « introuvable » avec la version moindre nommée dans le message. Avant l'envoi, la fiche du fichier mort est retirée (le lien mort part dans
   la corbeille Radarr/Sonarr, rien d'autre n'est touché).
4. Proposition « garder sur le disque » pour tout titre déjà mort une fois et de nouveau lisible : disque (WD ou Trident, comme le ferait
   rapatrier.py), place nécessaire et restante, clé pour la route /api/garder-local de la page. AUCUN rapatriement d'office ; le cas
   « d'office » pour « mort deux fois » est seulement calculé (office_serait, OFFICE_ACTIF coupé) ; pour « Ma liste » il est EN SERVICE
   (OFFICE_MA_LISTE, accord de jmorin) : après renouvellement, demande rapatrier.py --ajouter si plus de 500 Go resteraient, sous le plafond.
5. Bilan du matin : champ « bilan » de l'état (« 2 liens renouvelés, 1 film introuvable »), seulement s'il y a quelque chose. Aucune notification.

Usage : liens-veille.py --simuler   (inventaire, transitions ; aucune recherche, aucune écriture)
        liens-veille.py --appliquer (drop-in ExecStartPost de media-rapatriement-surveiller)
        liens-veille.py --etat      (lecture seule)
        liens-veille.py --retour    (retire l'état ; le drop-in se retire avec scripts/liens-veille-pose.sh --retour)
"""
import datetime, fcntl, json, os, re, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
sys.path.insert(0, ICI + "/qualite")
import qualite_lib as Q   # noqa: E402

E = os.environ.get
PILE = "/srv/media-stack"
ETAT = E("LIENS_ETAT", PILE + "/config/demandes/data/liens/etat.json")
DEBRID_HOTE = E("LIENS_DEBRID_HOTE", "/srv/media/debrid/").rstrip("/") + "/"
DEBRID_CONT = "/mnt/debrid/"
POOL = E("LIENS_POOL", "/srv/media/library").rstrip("/")
TRIDENT = E("LIENS_TRIDENT", "/srv/media/trident").rstrip("/")
ARR_HOTE = [("/data/library/", POOL + "/"), ("/data/trident/films/", TRIDENT + "/Films/"), ("/data/trident/series/", TRIDENT + "/Séries/")]
RACINES_SERIES = [POOL + "/tv", POOL + "/trident-series", TRIDENT + "/Séries"]
MA_LISTE = E("LIENS_MA_LISTE", PILE + "/config/demandes/data/ma-liste.json")
VIDEO = re.compile(r"\.(mkv|mp4|avi|m2ts|ts|m4v|webm)$", re.I)
SAISON = re.compile(r"[Ss](\d{1,2})[Ee](\d{1,3})")
CONFIRMATIONS = 2              # passages successifs (1 h d'écart) avant de déclarer un lien mort
ESSAIS_MAX = 3                 # recherches sans résultat avant « introuvable »
RETENTE_S = 24 * 3600          # une recherche par titre et par jour au plus
IMPORT_MAX_S = 6 * 3600        # envoi fait mais rien d'arrivé après 6 h : compté comme un essai
RECHERCHES_PASSE = 3           # recherches par passage (tous titres confondus)
RENOUVELE_GARDE_S = 7 * 86400  # « renouvele » affiché 7 jours puis « pret »
OFFICE_ACTIF = False           # rapatriement d'office pour « mort 2 fois » : CALCULÉ seulement (office_serait), jamais fait
OFFICE_MA_LISTE = True         # socle-suite-20261224, accord de jmorin : un titre de « Ma liste » dont le lien a péri puis est renouvelé
try:                           # socle-coherence-20261224 : échelle unique du WD (config/seuils-espace.json, pool.garde_office_go)
    import seuils_espace as _SE
    OFFICE_RESTE_MIN_GO = float(_SE.lire()["pool"]["garde_office_go"])
except Exception:
    OFFICE_RESTE_MIN_GO = 500.0  # est gardé sur le disque d'office, seulement s'il reste plus de 500 Go sur le disque choisi après la copie,
RAPATRIER = PILE + "/scripts/rapatrier.py"   # sous le plafond commun de nuit (classe corrections), par une demande à rapatrier.py
COUT_FILM = 2
SIMULER = False


def L(m):
    print(time.strftime("%H:%M:%S ") + m, flush=True)


def hote(c):
    for a, b in ARR_HOTE:
        if c.startswith(a):
            return b + c[len(a):]
    return c


def montage_ok():
    try:
        return bool(os.listdir(DEBRID_HOTE + "alldebrid/__all__"))
    except OSError:
        return False


def etat_lien(h):
    """True = lien débrideur valable, False = mort, None = pas un lien vers le débrideur (fichier local)."""
    if not os.path.islink(h):
        return None
    c = os.readlink(h)
    if not c.startswith(DEBRID_CONT):
        return None
    return os.path.exists(DEBRID_HOTE + c[len(DEBRID_CONT):])


def lire_etat():
    try:
        d = json.load(open(ETAT, encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("titres", {})
    d.setdefault("historique", [])
    return d


def ecrire_etat(d):
    if SIMULER:
        return
    os.makedirs(os.path.dirname(ETAT), exist_ok=True)
    tmp = ETAT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    try:
        os.chown(tmp, 985, 966)          # media:media, comme le reste de config/demandes/data
    except OSError:
        pass
    os.chmod(tmp, 0o644)
    os.replace(tmp, ETAT)


def libre_go(chemin):
    try:
        st = os.statvfs(chemin)
        return st.f_bavail * st.f_frsize / 1e9
    except OSError:
        return -1.0


def ma_liste_tmdb():
    try:
        d = json.load(open(MA_LISTE, encoding="utf-8"))
        return {(x.get("type"), x.get("tmdb")) for v in d.values() if isinstance(v, list) for x in v if isinstance(x, dict)}
    except (OSError, ValueError, AttributeError):
        return set()


# ------------------------------------------------------------------------------------------------ inventaire
def inventaire(radarr, sonarr):
    """-> {cle: {type, titre, ids…, vivant: bool, fichiers: […]}} pour les titres en LIEN vers le débrideur."""
    out = {}
    for m in radarr("GET", "/movie"):
        f = m.get("movieFile")
        if not m.get("hasFile") or not f:
            continue
        v = etat_lien(hote(f["path"]))
        if v is None:
            continue
        out["film:%d" % m["id"]] = {"type": "film", "titre": "%s (%s)" % (m.get("title", ""), m.get("year", "")), "radarr_id": m["id"],
                                    "tmdb": m.get("tmdbId"), "chemin": f["path"], "fichier_id": f["id"], "taille": f.get("size", 0),
                                    "version": f.get("sceneName") or os.path.splitext(f.get("relativePath") or "")[0], "vivant": v}
    series = {}
    for s in sonarr("GET", "/series"):
        series[os.path.basename(s["path"].rstrip("/"))] = s
    for racine in RACINES_SERIES:
        if not os.path.isdir(racine):
            continue
        for nom in sorted(os.listdir(racine)):
            d = os.path.join(racine, nom)
            if os.path.islink(d) or not os.path.isdir(d):
                continue                     # dossier lié (déplacement WD) : parcouru par sa vraie racine
            s = series.get(nom)
            for dp, _dn, fn in os.walk(d):
                for f in fn:
                    if not VIDEO.search(f):
                        continue
                    h = os.path.join(dp, f)
                    v = etat_lien(h)
                    if v is None:
                        continue
                    m = SAISON.search(f)
                    sn = int(m.group(1)) if m else 0
                    cle = "saison:%s:S%02d" % (nom, sn)
                    it = out.setdefault(cle, {"type": "saison", "titre": "%s S%02d" % (s["title"] if s else nom, sn), "dossier": nom,
                                              "saison": sn, "sonarr_id": s["id"] if s else None, "tvdb": s.get("tvdbId") if s else None,
                                              "tmdb": s.get("tmdbId") if s else None, "anime": bool(s and s.get("seriesType") == "anime"),
                                              "racine": racine, "fichiers": [], "vivant": True, "taille": 0})
                    it["fichiers"].append({"chemin": h, "vivant": v, "episode": int(m.group(2)) if m else None})
                    it["vivant"] = it["vivant"] and v
                    try:
                        it["taille"] += os.stat(h).st_size if v else 0
                    except OSError:
                        pass
    return out


# ------------------------------------------------------------------------------------------------ choix d'une version
def norm(t):
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())


def choisir_film(film, rel):
    """-> (release, 'meme'|'meilleure'|'egale', message) ou (None, None, message). Jamais une version moindre."""
    etat = Q.etat_film(None, film, sonder=False)
    if not etat:
        return None, None, "fiche Radarr sans fichier"
    cands = Q.candidats(film, etat, rel)
    ancien = norm(etat.get("annonce") or "") or norm((film.get("movieFile") or {}).get("sceneName"))
    for c in cands:
        if ancien and norm(c["rel"]["title"]) == ancien and Q.en_cache_alldebrid(c["rel"]["infoHash"].lower()):
            return c["rel"], "meme", "même version, encore en cache"
    moindre = None
    for c in cands:
        if not Q.en_cache_alldebrid(c["rel"]["infoHash"].lower()):
            continue
        if Q.meilleur_que(c, etat):
            return c["rel"], "meilleure", "version meilleure que l'ancienne"
        if c["tier"] >= etat["tier"] and c["audio"] >= etat["audio"]:
            return c["rel"], "egale", "version équivalente"
        moindre = moindre or c["rel"]["title"]
    if moindre:
        return None, None, "seule une version moindre est disponible (%s) : non prise, à décider" % moindre[:90]
    return None, None, "aucune version en cache"


RANG_SOURCE = {"bluray": 4, "webdl": 3, "webrip": 3, "hdtv": 2, "dvd": 1, "sdtv": 0}


def rang_qualite(q):
    q = (q or {}).get("quality") or {}
    return (q.get("resolution") or 0, RANG_SOURCE.get(re.sub(r"[^a-z]", "", (q.get("source") or "").lower()), 1))


def choisir_episode(serie, ancien, rel, langues):
    """ancien = episodefile (Sonarr). Même version d'abord, sinon au moins la même résolution et la même source, langues sûres, en cache."""
    import ameliorer as A
    cands = []
    for r in rel or []:
        if r.get("protocol") != "torrent" or not r.get("infoHash"):
            continue
        if any("Unknown Series" in x or "smaller than" in x or "larger than" in x for x in r.get("rejections", [])):
            continue
        if not A.langue_ok_serie(serie, langues, r)[0]:
            continue
        cands.append(r)
    old = norm(ancien.get("sceneName") or os.path.splitext(os.path.basename(ancien.get("relativePath") or ""))[0])
    for r in cands:
        if old and norm(r["title"]) == old and Q.en_cache_alldebrid(r["infoHash"].lower()):
            return r, "meme", "même version, encore en cache"
    base = rang_qualite(ancien.get("quality"))
    cands.sort(key=lambda r: (rang_qualite(r.get("quality")), r.get("customFormatScore", 0), r.get("seeders", 0)), reverse=True)
    moindre = None
    for r in cands:
        if not Q.en_cache_alldebrid(r["infoHash"].lower()):
            continue
        if rang_qualite(r.get("quality")) >= base:
            return r, "egale" if rang_qualite(r.get("quality")) == base else "meilleure", "version au moins égale"
        moindre = moindre or r["title"]
    if moindre:
        return None, None, "seule une version moindre est disponible (%s) : non prise, à décider" % moindre[:90]
    return None, None, "aucune version en cache"


# ------------------------------------------------------------------------------------------------ relances
def relance_film(radarr, it, t):
    ok, det = Q.budget_requetes(COUT_FILM, fond=True)
    if not ok:
        return "attente", "budget des indexeurs (%s)" % det
    okc, rc = Q.plafond_autoriser("liens-veille", "film", 0, "defaut")
    if not okc:
        return "attente", rc
    if SIMULER:
        return "attente", "recherche prévue (aucune requête en simulation)"
    film = radarr("GET", "/movie/%d" % it["radarr_id"])
    rel = radarr("GET", "/release?movieId=%d" % it["radarr_id"], delai=300) or []
    r, genre, msg = choisir_film(film, rel)
    if not r:
        return "rien", msg
    okc, rc = Q.plafond_autoriser("liens-veille", "film", r.get("size", 0), "defaut")
    if not okc:
        return "attente", rc
    f = film.get("movieFile") or {}
    if f.get("id") and etat_lien(hote(f.get("path", ""))) is False:
        radarr("DELETE", "/moviefile/%d" % f["id"])          # lien MORT seulement -> corbeille Radarr ; un vrai fichier n'est jamais touché
    radarr("POST", "/release", r)
    Q.plafond_noter("liens-veille", "film", r.get("size", 0), it["titre"], "defaut")
    return "envoye", "%s : %s" % (msg, r["title"][:100])


def relance_saison(sonarr, it, t, restant):
    """Épisodes morts d'une saison : recherche par épisode (toujours pour un animé), ou UNE recherche de saison (hors animé, 3 épisodes morts
    ou plus). -> (statut, message, recherches faites)."""
    if not it.get("sonarr_id"):
        return "rien", "série inconnue de Sonarr", 0
    morts = [f for f in it["fichiers"] if f["vivant"] is False]
    serie = sonarr("GET", "/series/%d" % it["sonarr_id"])          # lecture Sonarr (pas une recherche d'indexeur)
    g = {x.lower() for x in serie.get("genres", [])}
    anime = it["anime"] or serie.get("seriesType") == "anime" or bool(g & {"anime"}) or (
        "animation" in g and ((serie.get("originalLanguage") or {}).get("name") or "").lower() == "japanese")
    saison_entiere = not anime and len(morts) >= 3               # JAMAIS de recherche de saison sur un animé
    cout = Q.cout_recherche_sonarr(serie, saison=it["saison"]) if saison_entiere else Q.cout_recherche_sonarr(serie, 1, saison=it["saison"], episode=True)
    ok, det = Q.budget_requetes(cout, fond=True)
    if not ok:
        return "attente", "budget des indexeurs (%s)" % det, 0
    okc, rc = Q.plafond_autoriser("liens-veille", "saison", 0, "defaut", titre=it["titre"])
    if not okc:
        return "attente", rc, 0
    if SIMULER:
        return "attente", "recherche prévue (%s ; aucune requête en simulation)" % ("saison" if saison_entiere else "par épisode"), 0
    orig = Q.code_langue((serie.get("originalLanguage") or {}).get("name"))
    langues = {"fre", orig} if anime else {orig}
    fichiers = {hote(f["path"]): f for f in sonarr("GET", "/episodefile?seriesId=%d" % it["sonarr_id"])}
    eps = [e for e in sonarr("GET", "/episode?seriesId=%d" % it["sonarr_id"]) if e.get("seasonNumber") == it["saison"]]
    envois, messages, faites = 0, [], 0
    if saison_entiere:
        ancien = next((fichiers.get(m["chemin"]) for m in morts if fichiers.get(m["chemin"])), None) or {}
        rel = [r for r in sonarr("GET", "/release?seriesId=%d&seasonNumber=%d" % (it["sonarr_id"], it["saison"]), delai=600) or [] if r.get("fullSeason")]
        faites = 1
        r, genre, msg = choisir_episode(serie, ancien, rel, langues)
        if not r:
            return "rien", msg, faites
        cibles = [(m, fichiers.get(m["chemin"])) for m in morts]
    else:
        cibles, r = [], None
        for m in morts[:max(1, restant)]:
            fe = fichiers.get(m["chemin"])
            ep = next((e for e in eps if fe and e.get("episodeFileId") == fe["id"]), None)
            if not ep:
                continue
            rel = sonarr("GET", "/release?episodeId=%d" % ep["id"], delai=600) or []
            faites += 1
            r1, genre, msg = choisir_episode(serie, fe, [x for x in rel if not x.get("fullSeason")], langues)
            if r1:
                cibles.append((m, fe, r1))
            messages.append(msg)
        if not cibles:
            return "rien", "; ".join(sorted(set(messages)))[:200] or "aucun épisode retrouvé", faites
    okc, rc = Q.plafond_autoriser("liens-veille", "saison", 0, "defaut", titre=it["titre"])
    if not okc:
        return "attente", rc, faites
    if saison_entiere:
        for m, fe in cibles:
            if fe and etat_lien(m["chemin"]) is False:
                sonarr("DELETE", "/episodefile/%d" % fe["id"])
        sonarr("POST", "/release", r)
        envois = 1
        Q.plafond_noter("liens-veille", "saison", r.get("size", 0), it["titre"], "defaut")
        return "envoye", "%s : %s" % (msg, r["title"][:100]), faites
    for m, fe, r1 in cibles:
        if etat_lien(m["chemin"]) is False:
            sonarr("DELETE", "/episodefile/%d" % fe["id"])
        sonarr("POST", "/release", r1)
        envois += 1
        Q.plafond_noter("liens-veille", "saison", r1.get("size", 0), it["titre"], "defaut")
    return "envoye", "%d épisode(s) relancé(s)" % envois, faites


# ------------------------------------------------------------------------------------------------ proposition « garder sur le disque »
def proposition(it):
    if it["type"] == "film":
        disque, racine, marge = "WD", POOL, 300.0        # rapatrier.py : un film du Trident est copié sur le pool (movies/)
        cle = "film:%d" % it["radarr_id"]
    else:
        sur_trident = it.get("racine", "").startswith(TRIDENT)
        disque, racine, marge = ("Trident", TRIDENT, 300.0) if sur_trident else ("WD", POOL, 300.0)
        cle = "serie:%s:%d" % (it.get("sonarr_id"), it.get("saison", 0))
    besoin = (it.get("taille") or 0) / 1e9
    lib = libre_go(racine)
    return {"disque": disque, "besoin_go": round(besoin, 1), "libre_go": round(lib), "reste_apres_go": round(lib - besoin),
            "possible": lib - besoin >= marge, "marge_go": marge, "cle_garder": cle,
            "texte": "Garder sur le disque %s : %.1f Go, il resterait %.0f Go" % (disque, besoin, lib - besoin)}


# ------------------------------------------------------------------------------------------------ passage
def demander_garde(args):
    """Dépose la demande « garder sur le disque » (rapatrier.py --ajouter … --appliquer). -> (ok, message)."""
    import subprocess
    r = subprocess.run(["/usr/bin/python3", "-I", RAPATRIER, "--ajouter"] + args + ["--appliquer"], capture_output=True, text=True, timeout=600)
    lignes = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
    return r.returncode == 0, (lignes[-1] if lignes else "code %d" % r.returncode)[:200]


def garde_office(d, cle, it, t, maintenant):
    """« Ma liste » : demande de rapatriement d'office après un renouvellement (une seule fois par mort)."""
    p = t.get("proposition") or {}
    if t.get("garde_office", {}).get("mort") == t["morts_total"]:
        return
    if p.get("reste_apres_go", -1) < OFFICE_RESTE_MIN_GO:
        t["garde_office"] = {"quand": int(maintenant), "mort": t["morts_total"], "fait": False,
                             "message": "place insuffisante sur %s (%s Go resteraient, minimum %.0f) : proposé seulement" % (p.get("disque"), p.get("reste_apres_go"), OFFICE_RESTE_MIN_GO)}
        return
    genre = "film" if it["type"] == "film" else "saison"
    okc, rc = Q.plafond_autoriser("liens-veille", genre, (it.get("taille") or 0), "defaut", titre=it["titre"] if genre == "saison" else "")
    if not okc:
        t["message"] = "garde d'office reportée : " + rc
        return
    if SIMULER:
        t["message"] = "garde d'office prévue (simulation)"
        return
    args = ["film:%d" % it["radarr_id"]] if genre == "film" else ["serie:%d" % it["sonarr_id"], str(it["saison"])]
    ok, msg = demander_garde(args)
    t["garde_office"] = {"quand": int(maintenant), "mort": t["morts_total"], "fait": ok, "disque": p.get("disque"), "message": msg}
    if ok:
        Q.plafond_noter("liens-veille", genre, (it.get("taille") or 0), it["titre"], "defaut")
        evenement(d, cle, "garde-office", it["titre"], "Ma liste : gardé sur le disque %s" % p.get("disque"))


def evenement(d, cle, quoi, titre, message=""):
    d["historique"].append({"quand": int(time.time()), "cle": cle, "quoi": quoi, "titre": titre, "message": message[:200]})
    d["historique"] = d["historique"][-500:]


def ligne_bilan(d, depuis):
    ev = [e for e in d.get("historique", []) if e["quand"] >= depuis]
    n_ren = len({e["cle"] for e in ev if e["quoi"] == "renouvele"})
    n_int = [e for e in ev if e["quoi"] == "introuvable"]
    films = sum(1 for e in n_int if e["cle"].startswith("film:"))
    saisons = len(n_int) - films
    parts = []
    if n_ren:
        parts.append("%d lien%s renouvelé%s" % (n_ren, "s" if n_ren > 1 else "", "s" if n_ren > 1 else ""))
    if films:
        parts.append("%d film%s introuvable%s" % (films, "s" if films > 1 else "", "s" if films > 1 else ""))
    if saisons:
        parts.append("%d saison%s introuvable%s" % (saisons, "s" if saisons > 1 else "", "s" if saisons > 1 else ""))
    g = len({e["cle"] for e in ev if e["quoi"] == "garde-office"})
    if g:
        parts.append("%d titre%s de Ma liste gardé%s sur le disque" % (g, "s" if g > 1 else "", "s" if g > 1 else ""))
    return ", ".join(parts) or None


def passage(radarr, sonarr, maintenant=None):
    maintenant = maintenant or time.time()
    d = lire_etat()
    if not montage_ok():
        L("montage du débrideur vide ou illisible : passage sauté (pas de faux liens morts)")
        return d, "montage"
    inv = inventaire(radarr, sonarr)
    liste = ma_liste_tmdb()
    recherches = 0
    vus = set()
    for cle, it in sorted(inv.items(), key=lambda kv: kv[1]["vivant"]):
        vus.add(cle)
        t = d["titres"].setdefault(cle, {"etat": "pret", "morts_vus": 0, "morts_total": 0, "essais": 0})
        t.update(type=it["type"], titre=it["titre"], vu=int(maintenant), taille_go=round((it.get("taille") or 0) / 1e9, 1))
        for k in ("radarr_id", "sonarr_id", "saison", "tmdb", "tvdb", "dossier", "anime"):
            if k in it:
                t[k] = it[k]
        if it["type"] == "saison":
            t["episodes"] = len(it["fichiers"])
            t["episodes_morts"] = sum(1 for f in it["fichiers"] if f["vivant"] is False)
        if it["vivant"]:
            if t["etat"] in ("a-renouveler", "introuvable"):
                t.update(etat="renouvele", renouvele_le=int(maintenant), message="nouvelle version arrivée, lisible")
                evenement(d, cle, "renouvele", it["titre"])
            elif t["etat"] == "renouvele" and maintenant - t.get("renouvele_le", 0) > RENOUVELE_GARDE_S:
                t["etat"] = "pret"
            t["morts_vus"] = 0
            if t["morts_total"]:
                t["proposition"] = proposition(it)
                dans_liste = (("movie" if it["type"] == "film" else "tv"), it.get("tmdb")) in liste
                t["office_serait"] = t["morts_total"] >= 2 or dans_liste
                if OFFICE_MA_LISTE and dans_liste and t["etat"] == "renouvele":
                    garde_office(d, cle, it, t, maintenant)
            continue
        t["morts_vus"] += 1
        if t["morts_vus"] < CONFIRMATIONS:
            t["message"] = "lien mort vu %d fois : confirmation au prochain passage" % t["morts_vus"]
            continue
        if t["etat"] != "a-renouveler" and t["etat"] != "introuvable":
            t.update(etat="a-renouveler", depuis=int(maintenant), morts_total=t["morts_total"] + 1, essais=0, envoi=None)
            evenement(d, cle, "mort", it["titre"])
        if t["etat"] == "introuvable":
            if maintenant - t.get("dernier_essai", 0) < 7 * 86400:
                continue                     # introuvable : nouvel essai une fois par semaine
        if t.get("envoi") and maintenant - t["envoi"] < IMPORT_MAX_S:
            t["message"] = "version envoyée, arrivée attendue"
            continue
        if t.get("envoi"):
            t["envoi"] = None
            t["essais"] += 1                 # envoyée mais rien d'arrivé : compte comme un essai
        if maintenant - t.get("dernier_essai", 0) < RETENTE_S or recherches >= RECHERCHES_PASSE:
            continue
        if it["type"] == "film":
            st, msg = relance_film(radarr, it, t)
            n = 0 if st == "attente" else 1
        else:
            st, msg, n = relance_saison(sonarr, it, t, RECHERCHES_PASSE - recherches)
        recherches += n
        t["message"] = msg
        if st == "attente":
            continue
        t["dernier_essai"] = int(maintenant)
        if st == "envoye":
            t["envoi"] = int(maintenant)
            evenement(d, cle, "relance", it["titre"], msg)
        else:
            t["essais"] += 1
            if t["essais"] >= ESSAIS_MAX:
                t["etat"] = "introuvable"
                evenement(d, cle, "introuvable", it["titre"], msg)
    for cle in list(d["titres"]):
        if cle not in vus and d["titres"][cle]["etat"] in ("pret",) and not d["titres"][cle].get("morts_total"):
            del d["titres"][cle]                  # devenu un vrai fichier (rapatrié) ou retiré : plus suivi
    c = {}
    for t in d["titres"].values():
        c[t["etat"]] = c.get(t["etat"], 0) + 1
    d.update(maj=int(maintenant), compteurs=c, office_actif=OFFICE_ACTIF, office_ma_liste=OFFICE_MA_LISTE,
             bilan={"quand": int(maintenant), "ligne": ligne_bilan(d, maintenant - 24 * 3600)})
    ecrire_etat(d)
    return d, "ok"


def main(a):
    global SIMULER
    modes = [m for m in ("--simuler", "--appliquer", "--etat", "--retour") if m in a]
    if len(modes) != 1:
        print(__doc__.split("Usage :")[1], file=sys.stderr)
        return 2
    if modes[0] == "--etat":
        d = lire_etat()
        print(json.dumps({k: d.get(k) for k in ("maj", "compteurs", "bilan", "office_actif")}, ensure_ascii=False, indent=1))
        for cle, t in sorted(d["titres"].items()):
            if t["etat"] != "pret" or t.get("morts_total"):
                print("%-14s %-40s %s" % (t["etat"], t["titre"][:40], t.get("message", "")[:100]))
        return 0
    if modes[0] == "--retour":
        if os.path.exists(ETAT):
            os.rename(ETAT, ETAT + ".retire-%s" % time.strftime("%Y%m%d-%H%M%S"))
            print("état mis de côté :", ETAT + ".retire-…")
        return 0
    SIMULER = modes[0] == "--simuler"
    verrou = open("/run/liens-veille.lock" if os.geteuid() == 0 else "/tmp/liens-veille.lock", "w")
    try:
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("un autre passage tourne déjà")
        return 0
    d, r = passage(Q.Arr("radarr"), Q.Arr("sonarr"))
    print(json.dumps({"resultat": r, "compteurs": d.get("compteurs"), "bilan": d.get("bilan")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
