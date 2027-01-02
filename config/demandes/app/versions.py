# -*- coding: utf-8 -*-
"""versions : « Choisir la version » d'un film, d'un épisode ou d'une saison (pwa-versions-20261222, demande de jmorin du 22/12/2026 :
« pouvoir choisir la qualité, sur la PWA ou l'AM6B+ : les plus gros fichiers, leurs spécificités »).
Module de media-demandes (stdlib seule), chargé par serveur.py (insertions marquées pwa-versions-20261222). Analyse : versions_lib.py.

Ce que fait le module :
  - liste TOUTES les versions connues d'une cible : celle(s) de la médiathèque (fichier Radarr/Sonarr, lien AllDebrid « A » ou disque « H »)
    et celles de la RECHERCHE INTERACTIVE de Radarr/Sonarr (GET /api/v3/release : rien n'est téléchargé) ; pour un titre hors médiathèque,
    recherche Prowlarr (C411 puis TorrentLeech, mêmes plafonds que dispo.py) ;
  - enrichit chaque version : en cache AllDebrid ou non (dispo.ad_prets : magnet par hash seul, magnet de test supprimé aussitôt, jamais ceux de
    Decypharr), taille, débit moyen, image / son / langues / groupe (versions_lib), score de la maison (score Radarr/Sonarr), règles de langue,
    lecture par la box ;
  - cache 15 min par cible, une recherche à la fois par cible, plafond global VERSIONS_RECH_HEURE (12/h par défaut) : la réponse est immédiate
    (« recherche en cours » puis interrogation toutes les 2,5 s par la page ou la box) ;
  - actions : Regarder cette version (streaming de CETTE release par media-stream ?hash=, téléphone ou TV), Prendre cette version (ticket déposé
    pour scripts/versions-prendre.py, qui fait le travail côté station : AUCUNE écriture Radarr/Sonarr ici), Garder mon choix (idem, ticket),
    Vérifier le cache d'une release TorrentLeech (une « prise », plafond de dispo.py), Me prévenir quand une release arrive en cache.
Routes web (identifiants web ; POST : X-Requested-With + JSON + Origin sur liste blanche, comme /w/action) :
  GET  /versions.js · GET /w/versions?type=movie|tv&tmdb=&s=&e=[&rafraichir=1]
  POST /w/versions/regarder {cle, vid, ou: telephone|tv, confirmer} · /w/versions/prendre {cle, vid, garder, confirme_disque}
  POST /w/versions/garder {cle, garder} · /w/versions/verifier {cle, vid} · /w/versions/prevenir {cle, vid}
Routes à jeton (DEMANDES_API_TOKEN, box Kodi) : mêmes chemins sous /api/versions… ; /api/versions/regarder renvoie un lien absolu.
Profil Enfants : refus (vue réservée au profil Parent). Journal : /data/versions/journal.jsonl (un choix par ligne, sans secret)."""
import datetime, hashlib, json, os, re, secrets, sys, threading, time, urllib.parse
try:   # pwa-suite-20261224 : délai de la corbeille (14 jours), lu à un seul endroit (corbeille.py)
    import corbeille
except ImportError:   # module chargé par son chemin (essais) : corbeille.py est à côté
    import importlib.util as _iu, os as _os
    _sp = _iu.spec_from_file_location("corbeille", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "corbeille.py"))
    corbeille = _iu.module_from_spec(_sp)
    _sp.loader.exec_module(corbeille)
import masque   # pwa-suite-20261224 (lot D)
import pertes   # pwa-suite-20261224 (lot D) : « Tu perds : … »

import versions_lib as V

E = os.environ
CTX = {}
DONNEES = os.path.join(os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db")), "versions")
FILE = os.path.join(DONNEES, "file")          # tickets « prendre » / « garder » pour scripts/versions-prendre.py
JOURNAL = os.path.join(DONNEES, "journal.jsonl")
CHOIX = os.path.join(DONNEES, "choix.json")    # « garder mon choix » (lu aussi par scripts/qualite/choix_manuel.py)
VEILLE = os.path.join(DONNEES, "veille.json")  # « me prévenir quand elle sera en cache »
TTL = int(E.get("VERSIONS_TTL", "900"))
RECH_HEURE = int(E.get("VERSIONS_RECH_HEURE", "12"))
MAX_CACHE_VERIF = int(E.get("VERSIONS_MAX_VERIF", "40"))
STREAM = E.get("STREAM_URL", "http://stream:8080")
STREAM_TOKEN = E.get("STREAM_API_TOKEN", "")
BASE_BOX = E.get("VERSIONS_BASE_BOX", "http://10.0.0.10:8480").rstrip("/")
IDX_C411, IDX_TL = 2, 1
_VERROU = threading.RLock()
_RES = {}        # cle -> {"t", "etat", "versions", "message", "prive": {vid: {...}}}
_EN_COURS = set()
_RECH = []       # horodatages des recherches lancées (plafond horaire)
_SIM = {"actif": E.get("VERSIONS_SIMULER", "") == "1"}
# pwa-suite-20261224 (revue de la semaine, constat 1) : le plafond compte le COÛT réel en requêtes d'indexeur, pas le nombre de recherches.
# Une recherche Sonarr « de saison » d'un animé devient une recherche par épisode (Attack on Titan S01 le 24/12 : 252 requêtes sur C411 en
# 30 min). Ici : jamais de recherche Sonarr de saison pour un animé ni pour une saison longue (Prowlarr direct, 4 requêtes au plus) ; avant
# chaque recherche, le budget commun (fond 150/h, 100/h de 17 h à 23 h, /data/hote-etat.json écrit chaque minute par la station) est lu ;
# s'il ne suffit pas, la recherche est mise en attente et relancée seule quand le budget le permet (« étalée »). Chaque lancement est journalisé.
COUT_HEURE = int(E.get("VERSIONS_COUT_HEURE", "60"))     # requêtes (pire indexeur) que la page s'accorde par heure
SAISON_LONGUE = int(E.get("VERSIONS_SAISON_LONGUE", "24"))
COUT_PROWLARR = 4
COUT_SANS_ETAT = 16      # état du budget illisible ou périmé : une recherche classique (film, saison courte) passe, rien de plus
HOTE_ETAT = E.get("VERSIONS_HOTE_ETAT", "/data/hote-etat.json")
_DIFFERE = {}    # cle -> {"c": cible, "cout": n, "depuis": t, "qui": profil}
_ETALEUR = {"actif": False}
MSG_ETALEE = ("Recherche reportée à plus tard dans la soirée : elle partira toute seule. "
              "Les versions de la médiathèque restent affichées.")


def titres_recherche(serie, saison=None):
    """[pur] Titres distincts que Sonarr envoie aux indexeurs (titre + titres alternatifs de la saison) ; même règle que qualite_lib."""
    noms = {re.sub(r"[\W_]", "", (serie.get("title") or "").lower())}
    for a in serie.get("alternateTitles") or []:
        sn = a.get("sceneSeasonNumber")
        sn = a.get("seasonNumber") if sn in (None, -1) else sn
        if saison is None or sn in (None, -1) or sn == saison:
            noms.add(re.sub(r"[\W_]", "", (a.get("title") or "").lower()))
    noms.discard("")
    return max(1, min(len(noms), 12))


def anime(c):
    t = c.get("titre") or {}
    return t.get("seriesType") == "anime" or "anime" in [str(g).lower() for g in (c.get("genres") or [])]


def voie(c):
    """[pur] -> (source, coût estimé sur le pire indexeur). Source : radarr | sonarr | prowlarr."""
    if not c.get("arr_id"):
        return "prowlarr", COUT_PROWLARR
    if c["genre"] == "movie":
        return "radarr", 2 + 2 * titres_recherche(c.get("titre") or {})
    t = titres_recherche(c.get("titre") or {}, c.get("s"))
    if c.get("e"):
        return "sonarr", (2 + 4 * t) if anime(c) else (2 + 2 * t)
    if anime(c) or len(c.get("episodes") or []) > SAISON_LONGUE:
        return "prowlarr", COUT_PROWLARR     # jamais de recherche Sonarr de saison : elle partirait épisode par épisode
    return "sonarr", 2 + 2 * t


def budget(cout, maintenant=None):
    """-> (ok, detail) d'après /data/hote-etat.json (« pire+2/plafond req/h … ; N reservees »). État illisible ou périmé (10 min) : seule
    une recherche de COUT_SANS_ETAT requêtes au plus passe."""
    try:
        with open(HOTE_ETAT, encoding="utf-8") as f:
            e = json.load(f)
        if (maintenant or time.time()) - float(e.get("maj") or 0) > 600:
            raise ValueError("périmé")
        d = str(e.get("budget_detail") or "")
        m = re.match(r"\s*(\d+)\+\d+/(\d+)", d)
        pire, plafond = (int(m.group(1)), int(m.group(2))) if m else (0, int(e.get("plafond_fond") or 150))
        r = re.search(r";\s*(\d+)\s+r[ée]serv", d)
        res = int(r.group(1)) if r else 0
        return pire + res + cout <= plafond, "%d+%d+%d/%d req/h" % (pire, res, cout, plafond)
    except (OSError, ValueError, TypeError) as ex:
        return cout <= COUT_SANS_ETAT, "budget illisible (%s)" % (ex if isinstance(ex, ValueError) else type(ex).__name__)

FINIS = ("fini", "annule", "refuse", "echec", "alerte")


def init(ctx):
    CTX.update(ctx)
    os.makedirs(FILE, exist_ok=True)
    threading.Thread(target=veilleur, daemon=True, name="versions-veille").start()
    log("module prêt (cache %d s, %d recherches/h)" % (TTL, RECH_HEURE))


def log(m):
    (CTX.get("log") or print)("versions : " + m)


def D():
    return CTX["dispo"]


# ---------------------------------------------------------------- outils
def _ecrire_json(chemin, d):
    d = masque.masquer(d)   # pwa-suite-20261224 (lot D) : jamais la clé d'un indexeur dans un fichier (adresse de téléchargement : {secret:?})
    tmp = chemin + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, chemin)


def _lire_json(chemin, defaut):
    try:
        with open(chemin) as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def journaliser(action, cle, detail):
    ligne = dict({"quand": time.strftime("%Y-%m-%dT%H:%M:%S"), "action": action, "cible": cle}, **detail)
    d_ = CTX.get("dispo")
    if d_ is not None and getattr(getattr(d_, "_ESSAI", None), "oui", False):   # lot A 26/12 : ligne due à une requête d'essai (garde de pwa-qualite)
        ligne["essai"] = True
    try:
        with _VERROU, open(JOURNAL, "a") as f:
            f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
        if os.path.getsize(JOURNAL) > 2_000_000:
            os.replace(JOURNAL, JOURNAL + ".1")
    except OSError as e:
        log("journal : %s" % type(e).__name__)
    if CTX.get("journaliser"):
        CTX["journaliser"]("versions", cle.split(":")[0], str(detail.get("titre") or cle)[:80], action)


def cle_de(genre, tmdb, s=None, e=None):
    if genre == "movie":
        return "movie:%d" % tmdb
    return "tv:%d:%d" % (tmdb, s) + (":%d" % e if e else "")


def lire_cle(cle):
    m = re.fullmatch(r"(movie):(\d{1,9})|(tv):(\d{1,9}):(\d{1,3})(?::(\d{1,4}))?", cle or "")
    if not m:
        return None
    if m.group(1):
        return "movie", int(m.group(2)), None, None
    return "tv", int(m.group(4)), int(m.group(5)), (int(m.group(6)) if m.group(6) else None)


def vid_de(r):
    base = (r.get("infoHash") or "").lower() or "%s|%s" % (r.get("indexerId"), r.get("guid") or r.get("title"))
    return hashlib.sha1(base.encode()).hexdigest()[:12]


def arr_long(genre, chemin, delai=150):
    base, cle = CTX["RADARR"] if genre == "movie" else CTX["SONARR"]
    return CTX["http"](base, "/api/v3/" + chemin, "GET", None, {"X-Api-Key": cle, "Accept": "application/json"}, delai)


def lang_orig(t):
    lo = t.get("originalLanguage") or {}
    return V.code_langue(lo.get("name") if isinstance(lo, dict) else lo)


def provenance(chemin):
    o = sys.modules.get("options")
    return o.provenance(chemin) if o else None


# ---------------------------------------------------------------- cible : titre Radarr/Sonarr et fichiers actuels
def cible(genre, tmdb, s=None, e=None):
    """-> dict : titre (objet Radarr/Sonarr ou None), runtime (min), orig, genres, actuelles [versions], episodes."""
    titres = D().titres_arr(genre) or []
    t = next((x for x in titres if x.get("tmdbId") == tmdb), None)
    c = {"genre": genre, "tmdb": tmdb, "s": s, "e": e, "titre": None, "arr_id": None, "duree": 0, "orig": "", "genres": [], "actuelles": [],
         "nom": "", "annee": None, "episodes": [], "episode_ids": [], "chemin": ""}
    if not t:
        try:
            m = D().meta(genre, tmdb) or {}
        except Exception:
            m = {}
        c.update(nom=m.get("titre") or "", annee=m.get("annee"), orig=V.code_langue(m.get("langue") or ""), genres=m.get("genres") or [],
                 duree=m.get("duree") or (110 if genre == "movie" else 45))
        return c
    c.update(titre=t, arr_id=t["id"], nom=t.get("title") or "", annee=t.get("year"), orig=lang_orig(t), genres=t.get("genres") or [],
             duree=t.get("runtime") or (110 if genre == "movie" else 45), chemin=t.get("path") or "")
    if genre == "movie":
        if t.get("hasFile") and t.get("movieFile"):
            c["actuelles"].append(version_fichier(t["movieFile"], c, t))
        return c
    eps = CTX["arr"]("tv", "episode?seriesId=%d" % t["id"]) or []
    fic = {x["id"]: x for x in CTX["arr"]("tv", "episodefile?seriesId=%d" % t["id"]) or []}
    sel = [x for x in eps if x.get("seasonNumber") == s and (e is None or x.get("episodeNumber") == e)]
    c["episodes"] = sel
    c["episode_ids"] = [x["id"] for x in sel]
    vus = set()
    for x in sel:
        fid = x.get("episodeFileId")
        if fid and fid in fic and fid not in vus:
            vus.add(fid)
            v = version_fichier(fic[fid], c, t)
            v["episodes"] = sorted(y.get("episodeNumber") for y in sel if y.get("episodeFileId") == fid)
            c["actuelles"].append(v)
    return c


def version_fichier(f, c, t):
    """Fichier de la médiathèque -> version (données RÉELLES de mediaInfo quand elles existent)."""
    mi = f.get("mediaInfo") or {}
    q = (f.get("quality") or {}).get("quality") or {}
    nom = f.get("sceneName") or f.get("relativePath") or ""
    langues = [V.norm_langue(x) for x in (mi.get("audioLanguages") or "").split("/") if x.strip()]
    a = V.analyser(nom + " " + (f.get("relativePath") or ""), f.get("size") or 0, _duree_mi(mi) or c["duree"], [], q)
    # données réelles : résolution, HDR, audio, langues
    try:
        larg, haut = [int(x) for x in (mi.get("resolution") or "0x0").split("x")]
    except ValueError:
        larg, haut = 0, 0
    if larg or haut:
        a["res"] = 2160 if (larg >= 3200 or haut >= 1800) else 1080 if (larg >= 1800 or haut >= 1000) else 720 if (larg >= 1200 or haut >= 700) else 480
    dr = (mi.get("videoDynamicRangeType") or "").upper()
    tags = {x.get("label") for x in tags_arr(c["genre"]) if x.get("id") in (t.get("tags") or [])}
    reel = {"dv-fel": "7-FEL", "dv-mel": "7-MEL", "dv-reel-p8": "8", "dv-reel-p5": "5", "dv-p7-inconnu": "7-?"}
    dvt = next((reel[x] for x in reel if x in tags), None) if c["genre"] == "movie" else None
    if "DV" in dr or dvt:
        a["dv"] = dvt or a.get("dv") or "dv?"
        a["dv_eff"] = dvt or a.get("dv_eff") or "8"
    elif dr:
        a["dv"] = None
    if "HDR10PLUS" in dr.replace("+", "PLUS"):
        a["hdr10p"] = True
    if "HDR" in dr:
        a["hdr10"] = True
    if mi.get("videoCodec"):
        vc = mi["videoCodec"].upper()
        a["codec"] = "HEVC" if ("265" in vc or "HEVC" in vc) else "AVC" if ("264" in vc or "AVC" in vc) else mi["videoCodec"]
        if mi.get("videoBitDepth"):
            a["bits"] = mi["videoBitDepth"]
    if mi.get("audioCodec"):
        au = V.audio_txt("%s %s" % (mi.get("audioCodec"), mi.get("audioAdditionalFeatures") or "")) or a["audio"]
        if a["audio"] and V.rang_audio(a["audio"]) > V.rang_audio(au):
            au = a["audio"]          # le nom annonce Atmos / DTS:X que mediaInfo ne distingue pas toujours
        a["audio"] = au
        a["audio_rang"] = V.rang_audio(au)
        ch = mi.get("audioChannels")
        if ch:
            a["canaux"] = {8: "7.1", 7: "6.1", 6: "5.1", 2: "2.0", 1: "1.0"}.get(int(float(ch)), a["canaux"])
    if langues and any(x not in ("und",) for x in langues):
        a["langues"]["audio"] = [x for x in dict.fromkeys(langues) if x != "und"]
        a["langues"]["multi"] = "fre" in a["langues"]["audio"] and len(a["langues"]["audio"]) > 1
    st = [V.norm_langue(x) for x in (mi.get("subtitles") or "").split("/") if x.strip()]
    a["sous_titres"] = list(dict.fromkeys(x for x in st if x != "und"))
    a["tier"] = V.tier(a)
    a["titre_court"] = V.titre_court(a)
    chemin = f.get("path") or os.path.join(c.get("chemin") or "", f.get("relativePath") or "")
    pv = provenance(chemin)
    v = enrichir(a, c, nom or f.get("relativePath") or "")
    v.update(id="f%d" % f.get("id", 0), actuelle=True, cache="local", provenance=pv,
             provenance_txt={"A": "Lu en streaming (lien vers le cloud)", "H": "Fichier réel sur le disque de la station"}.get(pv, ""),
             score=f.get("customFormatScore") or 0, fichier_id=f.get("id"), indexeur="", reel=bool(mi), ajoute=f.get("dateAdded") or "")
    return v


_TAGS = {}


def tags_arr(genre):
    """Étiquettes Radarr (dv-fel, dv-mel… posées par qualite-dv-file.py après lecture réelle du fichier), mémoire 10 min."""
    x = _TAGS.get(genre)
    if not x or time.time() - x[0] > 600:
        try:
            x = (time.time(), CTX["arr"](genre, "tag") or [])
        except Exception:
            x = (time.time(), [])
        _TAGS[genre] = x
    return x[1]


def _duree_mi(mi):
    m = re.fullmatch(r"(?:(\d+):)?(\d+):(\d+)(?:\.\d+)?", (mi.get("runTime") or "").strip())
    if not m:
        return 0
    return int(m.group(1) or 0) * 60 + int(m.group(2)) + int(m.group(3)) / 60


def enrichir(a, c, nom):
    niv, txt = V.langue_regle(a, c["orig"], c["genres"])
    cp = V.compat_box(a)
    st = a.get("sous_titres")
    return {"nom": (nom or "")[:200], "titre_court": a["titre_court"], "taille": a["taille"], "taille_txt": V.taille_txt(a["taille"]),
            "debit": a["debit"], "debit_txt": ("%d Mb/s" % a["debit"]) if a["debit"] else "", "res": a["res"], "res_txt": V.res_txt(a["res"]),
            "source": a["source"], "source_txt": V.SOURCE_TXT.get(a["source"], ""), "source_long": V.SOURCE_LONG.get(a["source"], ""),
            "hdr_txt": V.hdr_txt(a) or "SDR", "dv": a["dv"], "hdr10p": a["hdr10p"], "codec": a["codec"], "bits": a["bits"], "audio": a["audio"],
            "canaux": a["canaux"], "audio_rang": a["audio_rang"], "langues": V.langues_txt(a["langues"], c["orig"]), "langues_audio": a["langues"]["audio"],
            "vf": "fre" in a["langues"]["audio"], "multi": a["langues"]["multi"], "vostfr": a["langues"]["vostfr"],
            "sous_titres": st if st is not None else (["fre"] if a["langues"]["vostfr"] else []), "sous_titres_txt": _st_txt(st, a),
            "groupe": a["groupe"], "edition": a["edition"], "service": a["service"], "ad": a["ad"], "tier": a["tier"],
            "vf_type": a["langues"].get("vf_type") or "",   # pwa-suite-20261224 (lot I, n° 3) : doublage dit en clair côté page (lexique_textes.js)
            "langue_niveau": niv, "langue_txt": txt, "compat": cp, "actuelle": False, "recommandee": False}


def _st_txt(st, a):
    if st:   # correctif-sintel (27/12) : le français d'abord (il était tu au-delà de la 4e piste), puis « et N autres »
        st = sorted(st, key=lambda x: x != "fre")
        return ", ".join(V.LANGUES_NOM.get(x, x).replace("VF", "français") for x in st[:4]) + (" et %d autre%s" % (len(st) - 4, "s" if len(st) > 5 else "") if len(st) > 4 else "")
    if a["langues"]["vostfr"]:
        return "français (intégrés)"
    if a["langues"]["multi"]:
        return "souvent intégrés (non annoncés)"
    return "pas annoncés : ils sont ajoutés tout seuls après l'arrivée"


# ---------------------------------------------------------------- recherche (fil de fond)
def plafond_ok(cout=0):
    """Nombre de recherches (RECH_HEURE) ET coût cumulé en requêtes (COUT_HEURE) de la dernière heure."""
    with _VERROU:
        while _RECH and time.time() - (_RECH[0][0] if isinstance(_RECH[0], tuple) else _RECH[0]) > 3600:
            _RECH.pop(0)
        return len(_RECH) < RECH_HEURE and sum(x[1] for x in _RECH if isinstance(x, tuple)) + cout <= COUT_HEURE


def _etaleur():
    """Relance les recherches mises en attente quand le budget le permet (toutes les 5 min, la plus ancienne d'abord ; 6 h au plus)."""
    while True:
        time.sleep(300)
        with _VERROU:
            att = sorted(_DIFFERE.items(), key=lambda kv: kv[1]["depuis"])
        if not att:
            with _VERROU:
                if not _DIFFERE:
                    _ETALEUR["actif"] = False
                    return
            continue
        cle, x = att[0]
        if time.time() - x["depuis"] > 6 * 3600:
            with _VERROU:
                _DIFFERE.pop(cle, None)
            journaliser("recherche-abandonnee", cle, {"cout": x["cout"], "qui": x["qui"], "titre": x["c"].get("nom")})
            continue
        ok, det = budget(x["cout"])
        if ok and plafond_ok(x["cout"]) and cle not in _EN_COURS:
            with _VERROU:
                _DIFFERE.pop(cle, None)
            lancer(cle, x["c"], x["cout"], x["qui"], det, differee=True)


def lancer(cle, c, cout, qui, det, differee=False):
    with _VERROU:
        _EN_COURS.add(cle)
        _RECH.append((time.time(), cout))
    source = voie(c)[0]
    journaliser("recherche", cle, {"qui": qui, "titre": c.get("nom"), "source": source, "cout": cout, "budget": det, "differee": differee})
    threading.Thread(target=chercher, args=(cle, c), daemon=True, name="versions-recherche").start()


def chercher(cle, c):
    genre, tmdb, s, e = c["genre"], c["tmdb"], c["s"], c["e"]
    prive, versions, msg = {}, [], ""
    try:
        if voie(c)[0] != "prowlarr":
            if genre == "movie":
                rel = arr_long("movie", "release?movieId=%d" % c["arr_id"]) or []
            elif e:
                if not c["episode_ids"]:
                    raise CTX["Erreur"]("épisode inconnu de Sonarr", "releve")
                rel = arr_long("tv", "release?episodeId=%d" % c["episode_ids"][0]) or []
            else:   # saison d'une série classique et courte seulement (voie())
                rel = [r for r in (arr_long("tv", "release?seriesId=%d&seasonNumber=%d" % (c["arr_id"], s)) or []) if r.get("fullSeason")]
            source = "Radarr" if genre == "movie" else "Sonarr"
        else:
            rel = chercher_prowlarr(c)
            source = "Prowlarr"
        mt = titres_cible(c)
        for r in rel:
            if r.get("protocol") not in (None, "torrent"):
                continue
            if genre == "movie" and r.get("mappedMovieId") and c["arr_id"] and r["mappedMovieId"] != c["arr_id"]:
                continue
            if genre == "tv" and r.get("mappedSeriesId") and c["arr_id"] and r["mappedSeriesId"] != c["arr_id"]:
                continue
            if not meme_titre(r.get("title") or "", c, mt):   # E1 : jamais la sortie d'un autre titre (Hanna S01E08 / « La ville nous appartient »)
                continue
            nom = r.get("title") or ""
            q = (r.get("quality") or {}).get("quality") or {}
            duree = c["duree"] * (max(1, len(c["episodes"])) if (genre == "tv" and not e) else 1)
            a = V.analyser(nom, r.get("size") or 0, duree, [x.get("name") for x in (r.get("languages") or [])], q)
            v = enrichir(a, c, nom)
            vid = vid_de(r)
            h = (r.get("infoHash") or "").lower()
            idx = r.get("indexer") or ""
            v.update(id=vid, cache="inconnu", indexeur=re.sub(r"\s*\(Prowlarr\)\s*$", "", idx), seeders=r.get("seeders"),
                     age_j=r.get("age"), score=r.get("customFormatScore") or 0, rejets=V.rejets_fr(r.get("rejections")),
                     approuvee=bool(r.get("approved")), pack=bool(r.get("fullSeason")) or bool(re.search(r"(?i)\bS\d{1,2}(?!E\d)", nom)),
                     hash_connu=bool(h), source_recherche=source)
            if r.get("episodeNumbers"):
                v["episodes"] = r["episodeNumbers"]
            prive[vid] = {"guid": r.get("guid"), "indexerId": r.get("indexerId"), "hash": h, "nom": nom, "taille": r.get("size") or 0,
                          "r_prowlarr": {"downloadUrl": r.get("downloadUrl")} if (not h and r.get("downloadUrl")) else None,
                          "res": a["res"], "langues": a["langues"]["audio"],
                          "kind": "film" if genre == "movie" else ("episode" if e and not v["pack"] else "pack")}
            versions.append(v)
        # cache AllDebrid : les plus intéressantes d'abord (qualité puis taille), au plus MAX_CACHE_VERIF
        a_verifier = sorted([v for v in versions if prive[v["id"]]["hash"] and not (v["compat"]["niveau"] == "non")],
                            key=lambda v: (-v["tier"], -v["taille"]))[:MAX_CACHE_VERIF]
        prets, verifies = set(), set()
        hs = [prive[v["id"]]["hash"] for v in a_verifier]
        for i in range(0, len(hs), 10):
            try:
                prets |= set(D().ad_prets(hs[i:i + 10]))
                verifies |= set(hs[i:i + 10])
            except Exception as ex:
                msg = "vérification du cache interrompue (%s)" % (ex if isinstance(ex, D().Erreur) else type(ex).__name__)
                log(msg)
                break
        for v in versions:
            h = prive[v["id"]]["hash"]
            if h and h in prets:
                v["cache"] = "oui"
            elif h and h in verifies:
                v["cache"] = "non"
        # l'une des versions trouvées est-elle le fichier actuel ? (même nom de release)
        noms_act = {_norm_nom(x["nom"]) for x in c["actuelles"]}
        for v in versions:
            if _norm_nom(v["nom"]) in noms_act:
                v["meme_que_actuelle"] = True
        etat = "pret"
    except Exception as ex:
        # lot « erreurs et mots » (G2) : le détail (nom d'outil, nom d'exception) va au journal, l'écran reçoit une phrase fixe
        log("%s : recherche impossible pour l'instant (%s)" % (cle, ex if isinstance(ex, (CTX["Erreur"], D().Erreur)) else type(ex).__name__))
        etat, msg = "erreur", "La recherche n'a pas abouti. Réessaie dans quelques minutes."
    with _VERROU:
        _RES[cle] = {"t": time.time(), "etat": etat, "versions": versions, "message": msg, "prive": prive}
        _EN_COURS.discard(cle)


def titres_cible(c):
    """Audit erreurs-optimisation E1 : titres connus du titre demandé (fiche, titre d'origine, titres alternatifs de Radarr/Sonarr)."""
    m = {}
    try:
        m = dict(D().meta(c["genre"], c["tmdb"]) or {})
    except Exception:
        m = {}
    t = c.get("titre") or {}
    alt = list(m.get("alternes") or []) + [x.get("title") for x in (t.get("alternateTitles") or []) if isinstance(x, dict)] + [t.get("title"), t.get("originalTitle"), c.get("nom")]
    m["alternes"] = [x for x in alt if x]
    if c.get("annee"):   # l'année de Radarr/Sonarr fait foi
        m["annee"] = c["annee"]
    return m


def _dp():
    """Fonctions de comparaison de titre de dispo.py (le module réel si le contexte n'en fournit pas)."""
    d = D()
    if hasattr(d, "correspond") and hasattr(d, "titres_de"):
        return d
    import dispo
    return dispo


def meme_titre(nom, c, m=None):
    """E1 : une version n'est proposée que si le nom désigne bien CE film ou CETTE série (titre ou titre alternatif en tête du nom),
    et pour un épisode la bonne saison et le bon épisode. Dans le doute : non."""
    m = m if m is not None else titres_cible(c)
    if not _dp().titres_de(m):
        return False
    s, e = c.get("s") or 1, c.get("e") or 1
    ok, kind = _dp().correspond(nom, m, c["genre"], s, e)
    if not ok:
        return False
    if c["genre"] == "tv" and c.get("e") and kind != "episode":
        return kind == "pack"
    return True


def _norm_nom(n):
    n = re.sub(r"\.(mkv|mp4|avi|webm|m2ts|ts)$", "", (n or "").strip(), flags=re.I)
    return re.sub(r"[^a-z0-9]", "", n.lower())


def chercher_prowlarr(c):
    """Titre hors médiathèque : Prowlarr (C411 d'abord, TorrentLeech ensuite), plafonds de dispo.py. -> releases façon Radarr."""
    m = D().meta(c["genre"], c["tmdb"]) or {}
    cats = "2000" if c["genre"] == "movie" else "5000"
    reqs = D().requetes(m, c["genre"])
    if c["genre"] == "tv":
        reqs = [re.sub(r" S01$", " S%02d" % c["s"], q) + ("E%02d" % c["e"] if c["e"] else "") for q in reqs]
    out = []
    for idx in (IDX_C411, IDX_TL):
        for q in reqs[:2]:
            for r in D().prowlarr_chercher(q, idx, cats) or []:
                ok, kind = D().correspond(r.get("title") or "", m, c["genre"], c["s"] or 1, c["e"] or 1)
                if ok:
                    r = dict(r, fullSeason=(kind == "pack"))
                    out.append(r)
        if any(x.get("infoHash") for x in out):
            break
    return out


# ---------------------------------------------------------------- réponse
def lister(genre, tmdb, s=None, e=None, rafraichir=False):
    cle = cle_de(genre, tmdb, s, e)
    c = cible(genre, tmdb, s, e)
    with _VERROU:
        r = _RES.get(cle)
        frais = r and time.time() - r["t"] < TTL and r["etat"] == "pret"
        if rafraichir and r and time.time() - r["t"] < 300:
            frais = True if r["etat"] == "pret" else frais       # pas plus d'une recherche toutes les 5 min, même à la demande
        lance, limite, etalee = False, False, cle in _DIFFERE
        voulu = not frais and cle not in _EN_COURS and not etalee and not (r and r["etat"] == "pret" and not rafraichir and time.time() - r["t"] < TTL)
        d_ = CTX.get("dispo")
        if d_ is not None and getattr(getattr(d_, "_ESSAI", None), "oui", False):   # pwa-suite-20261224 (lot A) : requête d'essai : jamais de recherche
            voulu = False
    if voulu:
        cout = voie(c)[1]
        f_ = sys.modules.get("foyer")
        qui = (f_.qui() if f_ else None) or "parent"
        ok_b, det = budget(cout)
        if not plafond_ok(cout) and cout <= COUT_PROWLARR:
            limite = True
        elif ok_b and plafond_ok(cout):
            lancer(cle, c, cout, qui, det)
            lance = True
        else:   # étalée : en attente, relancée par _etaleur quand le budget le permet
            with _VERROU:
                _DIFFERE.setdefault(cle, {"c": c, "cout": cout, "depuis": time.time(), "qui": qui})
                demarrer = not _ETALEUR["actif"]
                _ETALEUR["actif"] = True
            journaliser("recherche-etalee", cle, {"qui": qui, "titre": c.get("nom"), "cout": cout, "budget": det})
            if demarrer:
                threading.Thread(target=_etaleur, daemon=True, name="versions-etaleur").start()
            etalee = True
    with _VERROU:
        r = _RES.get(cle)
        en_cours = cle in _EN_COURS
    trouvees = [dict(v) for v in (r["versions"] if r else [])]
    allegees = sum(1 for v in trouvees if v.get("source") == "light" or V.est_allegee(v.get("nom")))   # lot F (A1) : jamais proposées, comptées
    trouvees = [v for v in trouvees if not (v.get("source") == "light" or V.est_allegee(v.get("nom")))]
    actuelles = c["actuelles"]
    tout = actuelles + [v for v in trouvees if not v.get("meme_que_actuelle")]
    for v in trouvees:
        if v.get("meme_que_actuelle"):
            for a in actuelles:
                a["cache"] = "local"
                a.setdefault("seeders", v.get("seeders"))
    if actuelles:   # pwa-suite-20261224 (lot D) : « Tu perds : … » face à ta version, avant tout « Prendre »
        for v in trouvees:
            if not v.get("meme_que_actuelle"):
                v["perte"] = pertes.versions(actuelles[0], v, tmdb=tmdb if genre == "movie" else None)
    reco = V.recommander(tout)
    for v in tout:
        v["recommandee"] = v["id"] == reco
    etat = "recherche" if en_cours else ("limite" if (limite or etalee) and not r else (r["etat"] if r else "recherche"))
    n_cache = sum(1 for v in trouvees if v["cache"] == "oui")
    choix = choix_actif(c)
    tickets = tickets_cible(cle)
    message = (r or {}).get("message") or ""
    if limite and not r:
        message = "Trop de recherches cette heure-ci : réessaie dans quelques minutes. Les versions de la médiathèque restent affichées."
    if etalee:
        message = MSG_ETALEE
    return {"ok": True, "cle": cle, "etat": etat, "titre": c["nom"], "annee": c["annee"], "dans_mediatheque": bool(c["arr_id"]),
            "saison": s, "episode": e, "pack_saison": genre == "tv" and not e,
            "versions": [publique(v) for v in V.trier(tout, "recommandee")], "nb": len(tout), "allegees": allegees, "nb_cache": n_cache, "recommandee": reco,
            "maj": int(r["t"]) if r else None, "message": message, "etalee": bool(etalee), "garder": choix, "tickets": tickets,
            "regles": regles_txt(c), "explication": EXPLICATION}


SEUIL_RARE = 5


def _age_txt(j):
    j = int(j)
    return "%d jour%s" % (j, "s" if j > 1 else "") if j < 45 else "%d mois" % round(j / 30.4) if j < 730 else "%d ans" % round(j / 365)


def fiabilite(v):
    """Lot I, n° 6 : au plus trois pastilles en mots (lexique_textes.js : FIABILITE) ; jamais de chiffre de partage."""
    f = []
    if v.get("cache") == "oui" and not v.get("actuelle"):
        f.append({"k": "prete"})
    if re.search(r"(?i)\b(repack|proper|rerip)\b", v.get("nom") or ""):
        f.append({"k": "corrigee"})
    if isinstance(v.get("age_j"), (int, float)) and v["age_j"] >= 0 and not v.get("actuelle"):
        d = (datetime.date.today() - datetime.timedelta(days=int(v["age_j"]))).strftime("%d/%m/%Y")   # lot II (C3) : date exacte de parution
        f.append({"k": "parue", "age": _age_txt(v["age_j"]), "date": d})
    if isinstance(v.get("seeders"), int) and v["seeders"] < SEUIL_RARE and not v.get("actuelle"):
        f.append({"k": "rare"})
    return f[:3]


def publique(v):
    """Version telle qu'envoyée à la page : le nombre de sources n'en sort jamais (lot I) ; « rare » le remplace."""
    d = {k: x for k, x in v.items() if k != "seeders"}
    d["fiab"] = fiabilite(v)
    return d


EXPLICATION = {"cache": "« Prête » : la version est déjà prête au service de streaming, elle se lit tout de suite. « Pas prête » : elle n'y est pas ; la maison ne "
                        "télécharge jamais une version qui n'est pas prête, elle ne peut donc ni être lue ni être prise pour l'instant.",
               "taille": "Plus le fichier est gros, plus l'image et le son sont proches du disque d'origine (un remux 4K pèse 50 à 90 Go).",
               "recommandee": "La version que la maison aurait choisie : prête, conforme à tes règles de langue, lisible par la box, la meilleure image puis le meilleur son.",
               "garder": "« Garder mon choix » : la recherche automatique de meilleure qualité ne remplacera plus cette version."}


def regles_txt(c):
    cat = V.categorie(c["orig"], c["genres"])
    return {"fr": "Film français : en français, sans sous-titres.",
            "anime": "Animé japonais : japonais avec sous-titres FR (VF en plus bienvenue).",
            "dessin_anime": "Dessin animé : VF + VO préférées.",
            "vo": "Titre étranger : VO avec sous-titres FR (VF en plus bienvenue)."}[cat]


# ---------------------------------------------------------------- « garder mon choix »
def cle_choix(c):
    if c["genre"] == "movie":
        return "movie:%d" % c["arr_id"] if c["arr_id"] else None
    if not c["arr_id"]:
        return None
    return "tv:%d:%d" % (c["arr_id"], c["s"]) + (":%d" % c["e"] if c["e"] else "")


def choix_actif(c):
    k = cle_choix(c)
    if not k:
        return False
    d = _lire_json(CHOIX, {})
    if k in d:
        return True
    if c["genre"] == "tv" and c["e"]:      # une saison gardée couvre ses épisodes
        return ("tv:%d:%d" % (c["arr_id"], c["s"])) in d
    return False


def tickets_cible(cle):
    out = []
    try:
        noms = sorted(os.listdir(FILE))
    except OSError:
        noms = []
    for n in noms[-200:]:
        if not n.endswith(".json"):
            continue
        t = _lire_json(os.path.join(FILE, n), None)
        if t and t.get("cle") == cle and (t.get("etat") not in FINIS or time.time() - t.get("maj", 0) < 86400):
            out.append({k: t.get(k) for k in ("id", "action", "etat", "message", "release", "titre_court", "quand", "maj")})
    return out[-5:]


def deposer(t):
    t["id"] = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    t["quand"] = int(time.time())
    t["maj"] = t["quand"]
    t["etat"] = "demande"
    if _SIM["actif"]:
        t["simulation"] = True
    _ecrire_json(os.path.join(FILE, t["id"] + ".json"), t)
    return t


# ---------------------------------------------------------------- actions
def _version(cle, vid):
    with _VERROU:
        r = _RES.get(cle)
        if not r:
            return None, None
        v = next((x for x in r["versions"] if x["id"] == vid), None)
        return v, r["prive"].get(vid)


def regarder(cle, vid, ou="telephone", confirmer=False, profil="parent", pour_box=False):
    lc = lire_cle(cle)
    if not lc:
        return {"ok": False, "message": "Cette demande n'a pas été comprise."}
    genre, tmdb, s, e = lc
    if genre == "tv" and not e:
        return {"ok": False, "message": "Choisis d'abord un épisode : une version de saison se regarde épisode par épisode."}
    v, p = _version(cle, vid)
    if not v:
        return {"ok": False, "perime": True, "message": "Liste des versions périmée : rouvre « Choisir la version »."}
    if v.get("source") == "light" or V.est_allegee(v.get("nom")):   # lot F (A1)
        return {"ok": False, "message": "Version allégée : la maison lit toujours l'original."}
    if v["cache"] != "oui" or not p.get("hash"):
        return {"ok": False, "message": "Cette version n'est pas prête au service de streaming : elle ne peut pas être lue maintenant."}
    if not STREAM_TOKEN:
        return {"ok": False, "cause": "lien", "message": "La lecture en streaming n'est pas disponible pour l'instant."}
    q = {"type": "movie" if genre == "movie" else "episode", "tmdb": tmdb, "hash": p["hash"], "kind": p["kind"]}
    if genre == "tv":
        q.update(s=s, e=e)
    if _SIM["actif"]:
        d = {"ok": True, "url": "https://exemple.invalid/simulation.mkv", "release": p["nom"], "taille": p["taille"]}
    else:
        import http.client
        u = urllib.parse.urlsplit(STREAM)
        try:
            cx = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=120)
            cx.request("GET", "/stream?" + urllib.parse.urlencode(q), headers={"Authorization": "Bearer " + STREAM_TOKEN})
            rr = cx.getresponse()
            d = json.loads(rr.read() or b"{}")
            cx.close()
        except (OSError, ValueError) as ex:
            log("media-stream : %s" % type(ex).__name__)
            return {"ok": False, "cause": "lien", "message": "Le service de lecture ne répond pas."}
    if not d.get("ok") or not str(d.get("url") or "").startswith("http"):
        if d.get("erreur"):
            log("media-stream : refus (%s)" % str(d.get("erreur"))[:160])
        return {"ok": False, "cause": "lien", "message": "Cette version ne se lit pas pour l'instant."}
    o = sys.modules.get("options")
    ident = secrets.token_urlsafe(18)
    with o._LOCK:
        o._FLUX[ident] = (d["url"], time.time() + o.TTL_FLUX)
    lien = "/w/flux/" + ident
    journaliser("regarder", cle, {"titre": v["titre_court"], "release": p["nom"][:160], "ou": ou, "taille": p["taille"], "profil": profil})
    rep = {"ok": True, "lien": lien, "lien_box": BASE_BOX + lien, "valable_min": o.TTL_FLUX // 60, "titre_court": v["titre_court"],
           "taille_txt": v["taille_txt"], "release": p["nom"][:160]}
    if ou == "tv" and not pour_box:
        rep.update(lire_tv(BASE_BOX + lien, v, confirmer))
    return rep


def lire_tv(url, v, confirmer):
    tv = sys.modules.get("tv")
    if not tv:
        return {"ok": False, "cause": "tv", "message": "La TV ne répond pas pour l'instant."}
    if _SIM["actif"]:
        return {"ok": True, "message": "Simulation : rien n'est envoyé à la télé.", "simulation": True}
    try:
        pid, _ = tv.lecteur()
        if pid is not None and not confirmer:
            return {"ok": False, "confirmer": True, "message": "La télé lit déjà quelque chose. Arrêter et lancer cette version ?"}
        if pid is not None:
            tv.rpc("Player.Stop", {"playerid": pid})
            time.sleep(1)
        tv.rpc("Player.Open", {"item": {"file": url}}, delai=10)
    except tv.Injoignable:
        return {"ok": False, "cause": "tv", "message": "La lecture n'a pas démarré. La TV est peut-être éteinte."}
    except ValueError as x:
        log("lecture refusée par la box : %s" % str(x)[:160])
        return {"ok": False, "cause": "tv", "message": "La lecture n'a pas démarré. La TV est peut-être éteinte."}
    return {"ok": True, "message": "« %s » démarre sur la télé." % v["titre_court"]}


def prendre(cle, vid, garder=True, confirme_disque=False, profil="parent", source="pwa"):
    lc = lire_cle(cle)
    if not lc:
        return {"ok": False, "message": "Cette demande n'a pas été comprise."}
    genre, tmdb, s, e = lc
    v, p = _version(cle, vid)
    if not v:
        return {"ok": False, "perime": True, "message": "Liste des versions périmée : rouvre « Choisir la version »."}
    if v.get("source") == "light" or V.est_allegee(v.get("nom")):   # lot F (A1) : défense en profondeur
        return {"ok": False, "message": "Version allégée : la maison prend toujours l'original."}
    c = cible(genre, tmdb, s, e)
    if not c["arr_id"]:
        return {"ok": False, "message": "Ce titre n'est pas encore dans la médiathèque : demande-le d'abord, tu pourras choisir sa version ensuite."}
    if not meme_titre(p.get("nom") or v.get("nom") or "", c):   # E1 : défense en profondeur à la prise
        return {"ok": False, "message": "Cette version ne correspond pas à ce titre : elle n'est pas prise."}
    if v["cache"] != "oui":
        return {"ok": False, "message": "Cette version n'est pas prête au service de streaming : la maison ne peut pas la récupérer pour l'instant."}
    if any(t["etat"] not in FINIS and t.get("action") == "prendre" for t in tickets_cible(cle)):
        return {"ok": False, "message": "Un changement de version est déjà en cours pour ce titre."}
    reels = [a for a in c["actuelles"] if a.get("provenance") == "H"]
    if reels and not confirme_disque:
        go = sum(a["taille"] for a in reels)
        return {"ok": False, "confirmer_disque": True,
                "message": "La version actuelle est un fichier réel sur le disque (%s). Quand la nouvelle sera arrivée et vérifiée, l'ancienne partira "
                           "dans la corbeille de la médiathèque (gardée %s, récupérable). Confirmer ?" % (V.taille_txt(go), corbeille.phrase())}
    t = deposer({"action": "prendre", "cle": cle, "genre": genre, "tmdb": tmdb, "s": s, "e": e, "arr_id": c["arr_id"], "titre": c["nom"],
                 "episode_ids": c["episode_ids"], "release": p["nom"], "guid": masque.chaine(p["guid"]),   # lot D : {secret:?}, la station retrouve la clé par le nom de l'indexeur
                  "indexerId": p["indexerId"], "hash": p["hash"],
                 "taille": p["taille"], "kind": p["kind"], "indexeur": v.get("indexeur") or "", "attendu": {"res": p["res"], "langues": p["langues"]}, "titre_court": v["titre_court"],
                 "garder": bool(garder), "confirme_disque": bool(confirme_disque), "source": source, "profil": profil,
                 "actuelles": [{"fichier_id": a.get("fichier_id"), "provenance": a.get("provenance"), "taille": a.get("taille"), "nom": a.get("nom")}
                               for a in c["actuelles"]]})
    journaliser("prendre", cle, {"titre": c["nom"], "version": v["titre_court"], "release": p["nom"][:160], "garder": bool(garder),
                                 "ticket": t["id"], "source": source})
    return {"ok": True, "ticket": t["id"], "message": "C'est noté : la station récupère « %s ». L'ancienne version reste en place jusqu'à "
                                                      "l'arrivée et la vérification de la nouvelle. Suivi ici et par notification." % v["titre_court"]}


def garder_choix(cle, garder, source="pwa"):
    lc = lire_cle(cle)
    if not lc:
        return {"ok": False, "message": "Cette demande n'a pas été comprise."}
    c = cible(*lc)
    k = cle_choix(c)
    if not k:
        return {"ok": False, "message": "Ce titre n'est pas dans la médiathèque."}
    if garder and not c["actuelles"]:      # 02/01/2027 : sans fichier il n'y a aucun choix à garder, et couper le suivi empêcherait le titre d'arriver
        return {"ok": False, "message": "Il n'y a encore aucun fichier à garder : la maison continue de le chercher."}
    with _VERROU:
        d = _lire_json(CHOIX, {})
        if garder:
            d[k] = {"depuis": time.strftime("%Y-%m-%d %H:%M"), "titre": c["nom"], "cle": cle, "source": source}
        else:
            d.pop(k, None)
        if not _SIM["actif"]:
            _ecrire_json(CHOIX, d)
    t = deposer({"action": "garder" if garder else "liberer", "cle": cle, "genre": c["genre"], "arr_id": c["arr_id"], "s": c["s"], "e": c["e"],
                 "episode_ids": c["episode_ids"], "titre": c["nom"], "source": source})
    journaliser("garder" if garder else "liberer", cle, {"titre": c["nom"], "ticket": t["id"], "source": source})
    return {"ok": True, "garder": bool(garder),
            "message": ("Choix gardé : la recherche automatique de meilleure qualité ne remplacera plus cette version." if garder else
                        "Choix libéré : la maison pourra de nouveau chercher une meilleure qualité.")}


def verifier_cache(cle, vid):
    """Release TorrentLeech (pas d'infohash) : une « prise » du .torrent (plafond de dispo.py) pour connaître son hash, puis cache."""
    v, p = _version(cle, vid)
    if not v:
        return {"ok": False, "perime": True, "message": "Liste des versions périmée : rouvre « Choisir la version »."}
    if p.get("hash"):
        h = p["hash"]
    else:
        r = p.get("r_prowlarr")
        if not r or not r.get("downloadUrl"):
            return {"ok": False, "cause": "releve", "message": "Impossible de vérifier cette version pour l'instant."}
        try:
            h = D().hash_depuis_torrent(r)
        except Exception as ex:
            log("vérifier %s : %s" % (cle, ex if isinstance(ex, D().Erreur) else type(ex).__name__))
            return {"ok": False, "cause": "releve", "message": "Impossible de vérifier cette version pour l'instant."}
        p["hash"] = h
    try:
        pret = h in set(D().ad_prets([h]))
    except Exception as ex:
        log("vérifier %s : service de lecture injoignable (%s)" % (cle, type(ex).__name__))
        return {"ok": False, "cause": "lien", "message": "Le service de lecture ne répond pas."}
    with _VERROU:
        v["cache"] = "oui" if pret else "non"
    return {"ok": True, "cache": v["cache"], "message": "Prête : elle se lit tout de suite." if pret else "Pas prête au service de streaming pour l'instant."}


def prevenir(cle, vid, source="pwa"):
    v, p = _version(cle, vid)
    if not v:
        return {"ok": False, "perime": True, "message": "Liste des versions périmée : rouvre « Choisir la version »."}
    if not p.get("hash"):
        return {"ok": False, "message": "Cette version ne peut pas être surveillée."}
    with _VERROU:
        d = _lire_json(VEILLE, {})
        d[p["hash"]] = {"cle": cle, "titre_court": v["titre_court"], "release": p["nom"][:160], "depuis": int(time.time()), "essais": 0}
        if not _SIM["actif"]:
            _ecrire_json(VEILLE, d)
    journaliser("prevenir", cle, {"version": v["titre_court"], "release": p["nom"][:160], "source": source})
    return {"ok": True, "message": "Surveillée : tu recevras une notification si elle devient prête (contrôle toutes les 6 h, pendant 14 jours)."}


def veilleur():
    """Toutes les 6 h : les releases à surveiller arrivées en cache -> notification (une fois), abandon après 14 jours. Lecture seule ailleurs."""
    time.sleep(600)
    while True:
        try:
            with _VERROU:
                d = _lire_json(VEILLE, {})
            if d:
                prets = set(D().ad_prets(list(d)[:20]))
                maintenant = time.time()
                for h in list(d):
                    x = d[h]
                    if h in prets:
                        if CTX.get("ntfy"):
                            CTX["ntfy"]("Version prête", "%s : %s est maintenant prête. Ouvre « Choisir la version »." % (x["cle"], x["titre_court"]), ["film_frames"])
                        journaliser("prete", x["cle"], {"version": x["titre_court"]})
                        d.pop(h)
                    elif maintenant - x.get("depuis", 0) > 14 * 86400:
                        d.pop(h)
                with _VERROU:
                    _ecrire_json(VEILLE, d)
        except Exception as ex:
            log("veille : %s" % type(ex).__name__)
        time.sleep(6 * 3600)


# ---------------------------------------------------------------- HTTP
def _q(h):
    return {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).items()}


def _ent(q, k):
    v = str(q.get(k, ""))
    return int(v) if v.isdigit() else None


ROUTES_POST = {"regarder", "prendre", "garder", "verifier", "prevenir"}


def route(h, meth, chemin):
    """-> True si la requête a été traitée."""
    if meth == "GET" and chemin == "/versions.js":
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "versions.js"), "rb") as f:
            h.envoyer(200, f.read(), "text/javascript")
        return True
    m = re.fullmatch(r"/(w|api)/versions(?:/([a-z]+))?", chemin)
    if not m:
        return False
    api, act = m.group(1) == "api", m.group(2)
    if api:
        if not h.autorise_api():
            h.envoyer(401, {"erreur": "non autorisé"})
            return True
    elif not h.exiger_web():
        return True
    try:
        if meth == "GET" and act is None:
            q = _q(h)
            if q.get("profil") == "enfants" or (not api and h.profil_impose() == "enfants"):
                h.envoyer(403, {"ok": False, "message": "Réservé aux profils adultes."})
                return True
            genre = {"movie": "movie", "tv": "tv"}.get(q.get("type"))
            tmdb = _ent(q, "tmdb")
            s, e = _ent(q, "s"), _ent(q, "e")
            if not genre or not tmdb or (genre == "tv" and s is None):
                h.envoyer(400, {"ok": False, "message": "Cette demande n'a pas été comprise."})
                return True
            h.envoyer(200, lister(genre, tmdb, s, e or None, q.get("rafraichir") == "1"))
            return True
        if meth == "POST" and act in ROUTES_POST:
            if not api and not (h.headers.get("X-Requested-With") == "demandes" and "json" in h.headers.get("Content-Type", "") and h.origine_ok()):
                h.envoyer(403, {"ok": False, "message": "Cette demande est refusée."})
                return True
            c = h.corps_json() or {}
            profil = "enfants" if (c.get("profil") == "enfants" or (not api and h.profil_impose() == "enfants")) else "parent"
            if profil == "enfants":
                h.envoyer(403, {"ok": False, "message": "Réservé aux profils adultes."})
                return True
            cle, vid = str(c.get("cle") or ""), str(c.get("vid") or "")
            if not lire_cle(cle) or (act != "garder" and not re.fullmatch(r"[0-9a-f]{12}|f\d{1,9}", vid)):
                h.envoyer(400, {"ok": False, "message": "Cette demande n'a pas été comprise."})
                return True
            src = "tv" if api else "pwa"
            if act == "regarder":
                ou = "tv" if c.get("ou") == "tv" else "telephone"
                rep = regarder(cle, vid, ou, bool(c.get("confirmer")), profil, pour_box=api)
            elif act == "prendre":
                rep = prendre(cle, vid, c.get("garder", True) is not False, bool(c.get("confirme_disque")), profil, src)
            elif act == "garder":
                rep = garder_choix(cle, bool(c.get("garder")), src)
            elif act == "verifier":
                rep = verifier_cache(cle, vid)
            else:
                rep = prevenir(cle, vid, src)
            h.envoyer(200, rep)
            return True
        h.envoyer(405, {"erreur": "méthode"})
    except Exception as ex:
        log("%s : %s" % (chemin, ex if isinstance(ex, CTX.get("Erreur", Exception)) else type(ex).__name__))
        h.envoyer(502, {"ok": False, "cause": "station", "message": "La médiathèque ne répond pas. Elle redémarre peut-être."})
    return True
