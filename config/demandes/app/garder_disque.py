# -*- coding: utf-8 -*-
"""garder_disque : « Garder sur le disque » (rapatriement des titres lus depuis AllDebrid vers le pool), 19/12/2026, chantier rapatriement-20261219.
Module de media-demandes (stdlib seule), chargé par serveur.py (un seul crochet). Spécification : plan/RAPATRIEMENT-SPEC-INTERFACE.md.

PRINCIPE : ce module ne fait que DÉPOSER une demande (ticket JSON dans /data/rapatriement/demandes/) et LIRE un état
(/data/rapatriement/etat.json, publié par scripts/rapatrier.py sur la station). Il n'exécute rien, n'appelle ni Radarr ni Sonarr en écriture,
ne touche ni Kodi ni le disque de la bibliothèque. La station revalide tout (identité, place, copie vérifiée).

Routes :
  POST /api/garder-local        (jeton)  {type, tmdb|tvdb, saison?, episode?, action?: garder|retour, origine?: 8480|kodi, profil?}
  GET  /api/garder-local/etat   (jeton)  ?type=movie&tmdb=N | ?type=tv&tvdb=N|tmdb=N[&saison=s[&episode=e]]  (sans paramètre : état brut nettoyé)
  POST /w/garder-local          (page web : identifiants web si hors LAN, Origin sur liste blanche, X-Requested-With)
  GET  /w/garder-local/etat     (page web, mêmes paramètres ; ajoute les champs d'affichage de la carte)
Profil Enfants : refusé côté serveur (profil imposé par cookie ou déclaré dans le corps), sans jamais lire Radarr/Sonarr."""
import json, os, re, secrets, sys, threading, time, urllib.parse

E = os.environ
CTX = {}
REP = E.get("GARDER_DIR", "/data/rapatriement")
DEMANDES = REP + "/demandes"
ETAT = REP + "/etat.json"
MAX_TICKET = 4096          # taille maximale d'un ticket (spécification § 2)
MAX_DEMANDES = 40          # demandes non encore prises par la station : au-delà, refus (garde-fou anti-rafale)
MAX_ETAT = 20 * 1024 * 1024
DEBIT = 80e6               # octets/s (limite de la station), copie puis relecture : taille / 80 Mo/s x 2 + 1 min
TRIDENT_SERIES = ("/data/trident/series/", "/mnt/trident/series/")
VIEIL_AGE = 600            # une demande encore non prise par la station au bout de 10 min : on le dit
MSG_ENFANTS = "Réservé au profil Parent."
ACTIFS = ("demande", "en_file", "en_cours", "nouvelle_version_en_cours", "echec_a_reessayer", "retour_en_cours")
PRIORITE = ("en_cours", "en_file", "demande", "echec_a_reessayer", "retour_en_cours", "nouvelle_version_en_cours", "echec_definitif",
            "sur_le_disque", "nouvelle_version_locale")
LIBELLES = {"aucun": "", "demande": "Demandé", "en_file": "En file", "en_cours": "En cours", "sur_le_disque": "Sur le disque",
            "nouvelle_version_en_cours": "Nouvelle version en cours", "nouvelle_version_locale": "Nouvelle version déjà locale",
            "echec_a_reessayer": "Échec, nouvel essai prévu", "echec_definitif": "Échec définitif", "retour_en_cours": "Retour au streaming en cours",
            "refuse": "Refusé"}
_LOCK = threading.Lock()
_CACHE = {}


def init(ctx):
    CTX.update(ctx)


def log(m):
    CTX["log"]("garder : " + m)


def O():
    return sys.modules["options"]


# ---------------------------------------------------------------- lecture de l'état publié par la station
def lire_etat():
    """etat.json de la station -> (dict, erreur). Cache de 2 s. Absent ou illisible : ({}, texte)."""
    c = _CACHE.get("etat")
    if c and time.time() - c[0] < 2:
        return c[1], c[2]
    d, err = {}, None
    try:
        if os.path.getsize(ETAT) > MAX_ETAT:
            raise ValueError("trop gros")
        with open(ETAT, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            d, err = {}, "forme inattendue"
    except FileNotFoundError:
        err = "absent"
    except (OSError, ValueError) as e:
        d, err = {}, type(e).__name__
    with _LOCK:
        _CACHE["etat"] = (time.time(), d, err)
    return d, err


def entier(v, mini=0, maxi=10 ** 9):
    try:
        if isinstance(v, bool):
            return None
        n = int(v)
        return n if mini <= n <= maxi else None
    except (TypeError, ValueError):
        return None


def egal(a, b):
    return a is not None and b is not None and a == b


# ---------------------------------------------------------------- portée : quels fichiers de la médiathèque sont visés
def resoudre(genre, tmdb, tvdb, saison, episode):
    """-> (titre Radarr/Sonarr ou None, [élément, ...]). Un élément = un fichier : cle, prov (A|H|None), taille, s, e, ep_id.
    Lectures seules (mémoire courte d'options.py). Lève une exception si Radarr/Sonarr est injoignable."""
    o = O()
    if genre == "movie":
        t = o.arr_titre("movie", tmdb)
        f = o.fichier_film(t) if t else None
        if not f:
            return t, []
        return t, [{"cle": "film:%d" % t["id"], "prov": f["provenance"], "taille": f["taille"], "s": None, "e": None}]
    t = None
    for x in CTX["dispo"].titres_arr("tv"):
        if (tmdb and x.get("tmdbId") == tmdb) or (tvdb and x.get("tvdbId") == tvdb):
            t = x
            break
    if not t:
        return None, []
    eps, fic = o.episodes_sonarr(t["id"])
    items = []
    for e in eps:
        if not e.get("hasFile") or e.get("seasonNumber", 0) < 0:
            continue
        if saison is not None and e.get("seasonNumber") != saison:
            continue
        if episode is not None and e.get("episodeNumber") != episode:
            continue
        f = fic.get(e.get("episodeFileId"))
        if not f:
            continue
        fiche = o.fichier_episode(f, t)
        items.append({"cle": "episode:%d" % e["id"], "prov": fiche["provenance"], "taille": fiche["taille"], "s": e["seasonNumber"],
                      "e": e["episodeNumber"], "ep_id": e["id"]})
    return t, items


def ids_titre(genre, t, tmdb, tvdb):
    return {"radarr_id": t.get("id") if (t and genre == "movie") else None, "sonarr_serie_id": t.get("id") if (t and genre == "tv") else None,
            "tmdb_id": (t or {}).get("tmdbId") or tmdb, "tvdb_id": (t or {}).get("tvdbId") or tvdb}


def concerne(ids, genre, ref, saison, episode):
    """Une entrée de la station (film ou épisode) entre-t-elle dans la portée demandée ? ids = ids de l'entrée ; ref = ids du titre."""
    ids = ids or {}
    if genre == "movie":
        return egal(ids.get("radarr_id"), ref["radarr_id"]) or (ids.get("radarr_id") is None and egal(ids.get("tmdb_id"), ref["tmdb_id"]))
    serie = egal(ids.get("sonarr_serie_id"), ref["sonarr_serie_id"]) or egal(ids.get("tvdb_id"), ref["tvdb_id"]) or \
        (ids.get("sonarr_serie_id") is None and ids.get("tvdb_id") is None and egal(ids.get("tmdb_id"), ref["tmdb_id"]))
    if not serie:
        return False
    if saison is not None and ids.get("saison") != saison:
        return False
    if episode is not None and ids.get("episode") != episode:
        return False
    return True


# ---------------------------------------------------------------- état d'un titre (lecture seule de etat.json)
def titres_de(etat):
    """titres[] (un titre = un état, déjà résolu par la station). Pour un etat.json d'avant les corrections 2 : reconstitué du registre
    et des tickets actifs avec la même règle, en plus simple."""
    if isinstance(etat.get("titres"), list):
        return [x for x in etat["titres"] if isinstance(x, dict)]
    out, vus = [], set()
    for ou in ("file", "en_cours", "attente"):
        for t in etat.get(ou) or []:
            if isinstance(t, dict) and t.get("action", "garder") == "garder" and str(t.get("cle", "")).startswith(("film:", "episode:")):
                vus.add(t["cle"])
                e = "en_cours" if ou == "en_cours" else "echec_a_reessayer" if t.get("etat") == "a_reessayer" else "en_file" if ou == "attente" else "demande"
                out.append({"cle": t["cle"], "ids": t.get("ids") or {}, "titre": t.get("titre"), "etat": e, "message": t.get("message"),
                            "pct": t.get("pct"), "prochain_essai": t.get("reessayer_apres")})
    carte = {"sur_le_disque": "sur_le_disque", "orphelin": "sur_le_disque", "a_rapatrier": "nouvelle_version_en_cours", "nouvelle_locale": "nouvelle_version_locale",
             "remplace": "nouvelle_version_locale", "echec_definitif": "echec_definitif", "retour_en_cours": "retour_en_cours", "retour_kodi": "retour_en_cours",
             "bascule": "en_cours", "demande": "demande"}
    for r in etat.get("registre") or []:
        if isinstance(r, dict) and r.get("cle") not in vus and r.get("etat") in carte:
            out.append({"cle": r["cle"], "ids": r.get("ids") or {}, "titre": r.get("titre"), "etat": carte[r["etat"]], "message": r.get("message"),
                        "pct": 100.0 if r.get("etat") == "bascule" else None, "peut_revenir": r.get("etat") == "sur_le_disque"})
    return out


def en_attente_station(genre, ref, saison, episode):
    """Tickets déposés par la page ou le menu Kodi et pas encore pris par la station : -> (nombre, âge du plus ancien en s)."""
    n, age = 0, 0
    try:
        noms = os.listdir(DEMANDES)
    except OSError:
        return 0, 0
    for nom in sorted(noms)[:200]:
        if nom.startswith(".") or not nom.endswith(".json"):
            continue
        f = os.path.join(DEMANDES, nom)
        try:
            if os.path.getsize(f) > MAX_TICKET:
                continue
            with open(f, encoding="utf-8") as h:
                d = json.load(h)
            if d.get("action", "garder") != "garder" or d.get("type") != genre:
                continue
            ids = {"tmdb_id": entier(d.get("tmdb")), "tvdb_id": entier(d.get("tvdb")), "radarr_id": None, "sonarr_serie_id": None,
                   "saison": entier(d.get("saison")), "episode": entier(d.get("episode"))}
            # un ticket de série couvre sa portée : il « concerne » toute demande contenue dans cette portée, ou qui la contient
            if genre == "tv" and not (egal(ids["tvdb_id"], ref["tvdb_id"]) or egal(ids["tmdb_id"], ref["tmdb_id"])):
                continue
            if genre == "movie" and not egal(ids["tmdb_id"], ref["tmdb_id"]):
                continue
            ts, te = ids["saison"], ids["episode"]
            if genre == "tv" and ((ts is not None and saison is not None and ts != saison) or (te is not None and episode is not None and te != episode)):
                continue
            n += 1
            age = max(age, int(time.time() - os.path.getmtime(f)))
        except (OSError, ValueError):
            continue
    return n, age


def agreger(genre, t, items, tmdb, tvdb, saison, episode):
    """État du titre, de la saison ou de l'épisode demandé. -> dict (champs de la spécification § 4 + champs d'affichage)."""
    etat, err = lire_etat()
    ref = ids_titre(genre, t, tmdb, tvdb)
    mine = [x for x in titres_de(etat) if concerne(x.get("ids"), genre, ref, saison, episode)]
    reg = {r.get("cle"): r for r in etat.get("registre") or [] if isinstance(r, dict)}
    par = {}
    for x in mine:
        par.setdefault(x.get("etat"), []).append(x)
    vis = next((p for p in PRIORITE if par.get(p)), None)
    r = {"etat": vis or "aucun", "libelle": LIBELLES.get(vis or "aucun", ""), "pct": None, "prochain_essai": None, "message": None,
         "taille": None, "date": None, "peut_revenir": any(x.get("peut_revenir") for x in mine)}
    if vis:
        g = par[vis]
        pcts = [x["pct"] for x in g if isinstance(x.get("pct"), (int, float))]
        r["pct"] = round(sum(pcts) / len(pcts), 1) if pcts else None
        r["prochain_essai"] = min([x["prochain_essai"] for x in g if x.get("prochain_essai")] or [None]) if any(x.get("prochain_essai") for x in g) else None
        msgs = [x["message"] for x in g if x.get("message")]
        r["message"] = (msgs[0] if len(g) == 1 or len(set(msgs)) == 1 else "%s (+%d autre%s)" % (msgs[0], len(g) - 1, "s" if len(g) > 2 else "")) if msgs else None
        dates = [reg[x["cle"]].get("date") for x in g if x.get("cle") in reg and reg[x["cle"]].get("date")]
        r["date"] = max(dates) if dates else None
        tail = [reg[x["cle"]].get("taille") for x in g if x.get("cle") in reg and isinstance(reg[x["cle"]].get("taille"), (int, float))]
        r["taille"] = int(sum(tail)) if tail else None
    sur = len(par.get("sur_le_disque", []))
    if genre == "tv":
        a_garder = [i for i in items if i["prov"] == "A"]
        # chaque épisode déjà passé sur le disque a un fichier H chez Sonarr : le total compte A + gardés (non double-compté : un gardé n'est plus A)
        r["episodes"] = {"sur_le_disque": sur, "total": len(a_garder) + sur}
        r["par_episode"] = {"%d:%d" % (x["ids"]["saison"], x["ids"]["episode"]): {"etat": x.get("etat"), "pct": x.get("pct")}
                            for x in mine if isinstance(x.get("ids"), dict) and x["ids"].get("saison") is not None and x["ids"].get("episode") is not None
                            and x.get("etat") in ACTIFS + ("sur_le_disque", "echec_definitif")}
    if not vis:
        n, age = en_attente_station(genre, ref, saison, episode)
        if n:
            r.update(etat="demande", libelle="Demandé", message=("Demande déposée, en attente de la station." if age < VIEIL_AGE else
                     "Demande déposée il y a %d min : la station ne l'a pas encore prise en compte." % (age // 60)))
        else:
            ref_t = [x for x in etat.get("termines") or [] if isinstance(x, dict) and x.get("action", "garder") == "garder"
                     and x.get("etat") in ("refuse", "echec", "echec_definitif") and time.time() - (x.get("fin") or 0) < 86400
                     and (concerne(x.get("ids"), genre, ref, saison, episode) if x.get("ids") else False)]
            if ref_t:
                x = max(ref_t, key=lambda z: z.get("fin") or 0)
                r.update(etat="refuse", libelle="Refusé", message=x.get("message") or "Demande refusée par la station.")
    r["registre_illisible"] = bool(etat.get("registre_illisible"))
    r["maj"] = etat.get("maj")
    return r


def place(etat):
    """Place utilisable (libre moins le seuil que la station garde) : meilleure branche du pool. -> (octets utilisables, libre) ou (None, None)."""
    best = None
    for b in etat.get("place") or []:
        try:
            libre, seuil = int(b["libre"]), int(b.get("seuil") or 0)
        except (KeyError, TypeError, ValueError):
            continue
        if best is None or libre - seuil > best[0]:
            best = (libre - seuil, libre)
    return best if best else (None, None)


def duree_txt(octets):
    s = octets / DEBIT * 2 + 60
    m = max(1, int(round(s / 60)))
    return "environ %d min" % m if m < 120 else "environ %d h %02d" % (m // 60, m % 60)


def taille_fr(o):
    try:
        o = float(o or 0)
    except (TypeError, ValueError):
        return ""
    return ("%.1f To" % (o / 1e12)).replace(".", ",") if o >= 1e12 else O().taille_txt(o)


# ---------------------------------------------------------------- GET etat (carte de la page, menu Kodi)
def parametres(q):
    genre = {"movie": "movie", "tv": "tv"}.get(q.get("type"))
    tmdb, tvdb = entier(q.get("tmdb"), 1), entier(q.get("tvdb"), 1)
    saison = entier(q.get("saison"), 0, 500) if q.get("saison") not in (None, "") else None
    episode = entier(q.get("episode"), 1, 100000) if q.get("episode") not in (None, "") else None
    if not genre or not (tmdb or tvdb) or (genre == "movie" and not tmdb) or (episode is not None and saison is None):
        return None
    if (q.get("saison") not in (None, "") and saison is None) or (q.get("episode") not in (None, "") and episode is None):
        return None
    return genre, tmdb, tvdb, saison, episode


def etat_complet(genre, tmdb, tvdb, saison, episode, affichage=False):
    t, items = resoudre(genre, tmdb, tvdb, saison, episode)
    r = agreger(genre, t, items, tmdb, tvdb, saison, episode)
    etat, err = lire_etat()
    util, libre = place(etat)
    a_garder = [i for i in items if i["prov"] == "A"]
    if r.get("taille") is None and a_garder:
        r["taille"] = sum(i["taille"] for i in a_garder)
    if affichage:
        tr = bool(t) and genre == "tv" and str(t.get("path") or "").startswith(TRIDENT_SERIES)
        r.update(dans_mediatheque=bool(items), trident=tr, a_garder=len(a_garder), provenance=("A" if a_garder else "H") if items else None,
                 taille_txt=taille_fr(r.get("taille")) if r.get("taille") else "", duree_txt=duree_txt(sum(i["taille"] for i in a_garder)) if a_garder else "",
                 place_txt=taille_fr(libre) if libre else "", place_suffisante=(util is None or not a_garder or util >= sum(i["taille"] for i in a_garder)))
        # séries du Trident : copiées sur le Trident lui-même, au même chemin (rapatrier.py, cas trident-serie, 22/12/2026) ;
        # la place se juge sur le Trident (marge gardée par la station), pas sur le pool : pas de contrôle de place ici
        if tr:
            r.update(place_txt="", place_suffisante=True)
        r["eligible"], r["raison"] = (False, "Pas encore dans la médiathèque.") if not items else \
            (False, "Déjà sur le disque.") if not a_garder and r["etat"] == "aucun" else (True, "")
        if t and genre == "movie" and a_garder and str(t.get("path") or "").startswith("/data/trident/"):
            r["trident_film"] = True
        r["station"] = "absent" if err == "absent" else ("illisible" if err else "ok")
    return r


def nettoye(etat):
    """GET sans paramètre : etat.json sans chemins de fichiers."""
    out = {k: etat.get(k) for k in ("maj", "registre_illisible", "titres", "file", "en_cours", "attente", "termines", "place")}
    out["registre"] = [{k: v for k, v in r.items() if k != "chemin"} for r in etat.get("registre") or [] if isinstance(r, dict)]
    return out


# ---------------------------------------------------------------- POST : contrôles puis dépôt du ticket
def refus(msg):
    return 200, {"ok": False, "message": msg}


def poster(c, origine, enfants):
    """-> (code HTTP, corps). Aucune écriture dans Radarr/Sonarr ; un seul fichier déposé."""
    if enfants or c.get("profil") == "enfants":                                    # contrôle 1 : second filet (la carte est déjà masquée)
        return refus(MSG_ENFANTS)
    if c.get("profil") not in (None, "parent"):
        return 400, {"erreur": "paramètres : profil=parent"}
    p = parametres({k: c.get(k) for k in ("type", "tmdb", "tvdb", "saison", "episode")})
    action = c.get("action", "garder")
    if not p or action not in ("garder", "retour"):
        return 400, {"erreur": "paramètres : type=movie|tv, tmdb ou tvdb"}
    genre, tmdb, tvdb, saison, episode = p
    try:
        t, items = resoudre(genre, tmdb, tvdb, saison, episode)
        etat, err = lire_etat()
    except Exception as e:
        log("lecture Radarr/Sonarr : %s" % type(e).__name__)
        return 502, {"erreur": "service indisponible pour l'instant"}
    if not t or not items:                                                          # contrôle 2
        return refus("Pas encore dans la médiathèque.")
    if etat.get("registre_illisible"):                                              # contrôle 6
        return refus("Service en maintenance, réessayer plus tard.")
    nom = t.get("title") or "?"
    if genre == "tv":
        nom += (" S%02d" % saison if saison is not None else "") + ("E%02d" % episode if episode is not None else "")
    r = agreger(genre, t, items, tmdb, tvdb, saison, episode)
    ref = ids_titre(genre, t, tmdb, tvdb)
    mine = [x for x in titres_de(etat) if concerne(x.get("ids"), genre, ref, saison, episode)]
    a_garder = [i for i in items if i["prov"] == "A"]
    if action == "garder":
        trident_serie = genre == "tv" and str(t.get("path") or "").startswith(TRIDENT_SERIES)   # 22/12 : accepté (cas trident-serie de la station)
        if r["etat"] in ACTIFS:                                                      # contrôle 4
            return refus("Déjà en cours.")
        if not a_garder:
            return refus("Déjà sur le disque.")                                      # contrôle 3 (fichier « H »)
        taille = sum(i["taille"] for i in a_garder)
        util, libre = place(etat)
        if not trident_serie and util is not None and taille and taille > util:   # Trident : la station garde sa marge et signale le reste
            return refus("Place insuffisante sur le disque : %s à copier, %s utilisables." % (taille_fr(taille), taille_fr(max(util, 0)) or "0 Mo"))
        msg = "Copie sur le disque demandée : « %s » (%s, %s)." % (nom, taille_fr(taille) or "taille inconnue", duree_txt(taille))
    else:
        etats = {x.get("etat_registre") or x.get("etat") for x in mine}
        reg_etats = {rr.get("etat") for rr in etat.get("registre") or [] if isinstance(rr, dict) and concerne(rr.get("ids"), genre, ref, saison, episode)}
        sur = [x for x in mine if x.get("peut_revenir")]
        if not mine and not reg_etats:                                              # contrôle 5
            return refus("Ce titre n'est pas gardé sur le disque.")
        if not sur and (reg_etats & {"nouvelle_locale", "remplace"} or etats == {"nouvelle_version_locale"} or {x.get("etat") for x in mine} == {"nouvelle_version_locale"}):
            return refus("Une nouvelle version est déjà sur le disque : rien à faire. Le retour remettrait une version plus ancienne.")
        if not mine:
            return refus("Ce titre n'est pas gardé sur le disque.")
        if not sur and any(x.get("etat") in ("retour_en_cours",) for x in mine):
            return refus("Déjà en cours.")
        msg = "Retour au streaming demandé : « %s »." % nom if sur else "Demande annulée : « %s »." % nom
    ticket = {"type": genre, "action": action, "origine": origine}
    if genre == "movie":
        ticket["tmdb"] = t.get("tmdbId") or tmdb
    else:
        ticket["tvdb" if (t.get("tvdbId") or tvdb) else "tmdb"] = t.get("tvdbId") or tvdb or t.get("tmdbId") or tmdb
        if saison is not None:
            ticket["saison"] = saison
        if episode is not None:
            ticket["episode"] = episode
    cle = ("garder-local", action, genre, t.get("id"), saison, episode)
    try:
        n = len([x for x in os.listdir(DEMANDES) if not x.startswith(".")])
    except OSError:
        log("dossier d'échange absent : %s" % DEMANDES)
        return 502, {"erreur": "service indisponible pour l'instant"}
    if n >= MAX_DEMANDES:
        return refus("Trop de demandes en attente de la station : réessayer dans quelques minutes.")
    reste = O().anti(cle)                                                           # anti-répétition d'options.py (une fois par 15 min et cible)
    if reste:
        return refus("Demande déjà envoyée il y a peu : nouvel essai possible dans %d min." % reste)
    try:
        ecrire(ticket)
    except OSError as e:
        O()._ANTI.pop(cle, None)
        log("écriture du ticket impossible : %s" % type(e).__name__)
        return 502, {"erreur": "service indisponible pour l'instant"}
    CTX["journaliser"]("web" if origine == "8480" else "kodi", genre, t.get("title"), "garder sur le disque : %s %s" % (action, nom))
    with _LOCK:
        _CACHE.pop("etat", None)
    return 200, {"ok": True, "etat": "en_file", "message": msg}


def ecrire(ticket):
    """Écriture atomique : .tmp caché dans le même dossier (jamais lu par la station), puis os.replace."""
    corps = json.dumps(ticket, ensure_ascii=False, separators=(", ", ": ")).encode("utf-8")
    if len(corps) > MAX_TICKET:
        raise OSError("ticket trop gros")
    nom = "%s-%s.json" % (time.strftime("%Y%m%d-%H%M%S"), secrets.token_hex(3))
    tmp = os.path.join(DEMANDES, "." + nom + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o660)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(corps)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, os.path.join(DEMANDES, nom))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------- aiguillage (appelé par serveur.do_GET / do_POST)
def _q(h):
    return {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).items()}


def route(h, meth, chemin):
    """-> True si la requête a été traitée."""
    api = chemin in ("/api/garder-local", "/api/garder-local/etat")
    web = chemin in ("/w/garder-local", "/w/garder-local/etat")
    if not (api or web):
        return False
    if api and not h.autorise_api():
        h.envoyer(401, {"erreur": "non autorisé"})
        return True
    if web and not h.exiger_web():
        return True
    enfants = web and h.profil_impose() == "enfants"
    if chemin.endswith("/etat"):
        if meth != "GET":
            h.envoyer(405, {"erreur": "méthode"})
            return True
        q = _q(h)
        if enfants or q.get("profil") == "enfants":
            h.envoyer(200, {"ok": False, "etat": "aucun", "message": MSG_ENFANTS})
            return True
        try:
            if not any(k in q for k in ("type", "tmdb", "tvdb")):
                h.envoyer(200, nettoye(lire_etat()[0]))
                return True
            p = parametres(q)
            if not p:
                h.envoyer(400, {"erreur": "paramètres : type=movie|tv, tmdb ou tvdb"})
                return True
            h.envoyer(200, etat_complet(*p, affichage=web))
        except Exception as e:
            log("%s : %s" % (chemin, type(e).__name__))
            h.envoyer(502, {"erreur": "service indisponible pour l'instant"})
        return True
    if meth != "POST":
        h.envoyer(405, {"erreur": "méthode"})
        return True
    if web and (h.headers.get("X-Requested-With") != "demandes" or "json" not in h.headers.get("Content-Type", "") or not h.origine_ok()):   # C-1
        h.envoyer(403, {"ok": False, "message": "requête refusée"})
        return True
    try:
        c = h.corps_json()
    except ValueError:
        c = None
    if not isinstance(c, dict):
        h.envoyer(400, {"erreur": "paramètres : type=movie|tv, tmdb ou tvdb"})
        return True
    origine = "8480" if web else ("8480" if c.get("origine") == "8480" else "kodi")
    code, corps = poster(c, origine, enfants)
    h.envoyer(code, corps)
    return True
