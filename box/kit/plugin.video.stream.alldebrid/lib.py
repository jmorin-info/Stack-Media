# -*- coding: utf-8 -*-
"""Fonctions communes de plugin.video.stream.alldebrid (résolution + service). Aucune dépendance externe."""
import json
import re
import socket
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

ID = "plugin.video.stream.alldebrid"
ADDON = xbmcaddon.Addon(ID)
NOM = "Streaming AllDebrid"
ICONE = ADDON.getAddonInfo("icon")
FENETRE = xbmcgui.Window(10000)
PROP_ACTIF = "stream.alldebrid.actif"      # dernière lecture lancée par nous (JSON), lue par le service
PROP_EN_COURS = "stream.alldebrid.encours"  # horodatage : une résolution est en cours (le service n'intercepte pas)


def S(cle):
    return (ADDON.getSetting(cle) or "").strip()


def log(msg, niveau=xbmc.LOGINFO):
    xbmc.log("[%s] %s" % (ID, msg), niveau)


def L(n):
    return ADDON.getLocalizedString(n)


def notifier(msg, duree=5000, erreur=False):
    xbmcgui.Dialog().notification(NOM, msg, xbmcgui.NOTIFICATION_ERROR if erreur else ICONE, duree)


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def rpc(methode, **params):
    r = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params})))
    return r.get("result")


# ---------------------------------------------------------------- bibliothèque Kodi (lecture seule)
def _tmdb(u):
    return str((u or {}).get("tmdb") or "")


def biblio_film(tmdb, titre=""):
    essais = [{"field": "title", "operator": "is", "value": titre}] if titre else []
    for filtre in essais + [None]:
        p = {"properties": ["file", "uniqueid", "title", "year"]}
        if filtre:
            p["filter"] = filtre
        for m in (rpc("VideoLibrary.GetMovies", **p) or {}).get("movies", []):
            if _tmdb(m.get("uniqueid")) == str(tmdb):
                return {"file": m["file"], "dbid": m["movieid"], "title": m.get("title"), "year": m.get("year")}
    return None


def biblio_episode(tmdb, saison, episode, titre=""):
    series = (rpc("VideoLibrary.GetTVShows", properties=["uniqueid", "title"]) or {}).get("tvshows", [])
    cible = [s for s in series if _tmdb(s.get("uniqueid")) == str(tmdb)]
    if not cible and titre:      # série sans identifiant TMDb connu de Kodi : repli sur le titre
        cible = [s for s in series if norm(s.get("title")) == norm(titre)]
    for sh in cible:
        eps = (rpc("VideoLibrary.GetEpisodes", tvshowid=sh["tvshowid"], season=int(saison),
                   properties=["file", "season", "episode"]) or {}).get("episodes", [])
        for e in eps:
            if int(e.get("episode", -1)) == int(episode):
                return {"file": e["file"], "dbid": e["episodeid"], "title": sh.get("title")}
    return None


def biblio_par_fichier(chemin):
    """Chemin d'un fichier de la bibliothèque -> {type, tmdb, season, episode, title, year} ou None."""
    nom = chemin.replace("\\", "/").rstrip("/").split("/")[-1]
    filtre = {"field": "filename", "operator": "is", "value": nom}
    for m in (rpc("VideoLibrary.GetMovies", filter=filtre, properties=["file", "uniqueid", "title", "year"]) or {}).get("movies", []):
        if m.get("file") == chemin and _tmdb(m.get("uniqueid")):
            return {"type": "movie", "tmdb": _tmdb(m["uniqueid"]), "season": 0, "episode": 0, "title": m.get("title"), "year": m.get("year")}
    for e in (rpc("VideoLibrary.GetEpisodes", filter=filtre, properties=["file", "tvshowid", "season", "episode", "showtitle"]) or {}).get("episodes", []):
        if e.get("file") != chemin:
            continue
        sh = (rpc("VideoLibrary.GetTVShowDetails", tvshowid=e["tvshowid"], properties=["uniqueid", "title"]) or {}).get("tvshowdetails", {})
        t = _tmdb(sh.get("uniqueid"))
        if t:
            return {"type": "episode", "tmdb": t, "season": e["season"], "episode": e["episode"], "title": sh.get("title"), "year": 0}
    return None


# ---------------------------------------------------------------- accessibilité d'un fichier
def accessible(chemin, delai=15):
    """Fichier lisible ? Sonde TCP 445 pour un partage SMB (3 s), puis ouverture en lecture avec limite de temps."""
    if chemin.startswith(("http://", "https://", "plugin://", "upnp://")):
        return True
    if chemin.startswith("smb://"):
        try:
            socket.create_connection((urllib.parse.urlsplit(chemin).hostname, 445), 3).close()
        except OSError:
            return False
    res = {"ok": False}

    def sonde():
        try:
            if xbmcvfs.exists(chemin):
                f = xbmcvfs.File(chemin)
                try:
                    res["ok"] = f.size() > 0
                finally:
                    f.close()
        except Exception as ex:
            log("accessible(%s) : %s" % (type(ex).__name__, ex), xbmc.LOGWARNING)

    t = threading.Thread(target=sonde, daemon=True)
    t.start()
    t.join(delai)
    return res["ok"]


# ---------------------------------------------------------------- service media-stream
class Echec(Exception):
    def __init__(self, msg, code=0):
        super().__init__(msg)
        self.code = code


def appeler_service(type_, tmdb, saison, episode, titre, annee, delai, progression=None, mode=""):
    """-> dict de la réponse ; Echec sinon. Exécuté dans un fil pour garder l'annulation réactive."""
    base = S("serveur_url").rstrip("/")
    q = {"type": type_, "tmdb": tmdb}
    if type_ != "movie":
        q.update({"s": saison, "e": episode})
    if titre:
        q["title"] = titre
    if annee:
        q["year"] = annee
    if mode:
        q["mode"] = mode                 # lot 4 (19/12) : « qualite » (défaut du service) ou « rapide », choisi dans la boîte d'options
    req = urllib.request.Request(base + "/stream?" + urllib.parse.urlencode(q), headers={"Authorization": "Bearer " + S("jeton")})
    res = {}

    def tache():
        try:
            with urllib.request.urlopen(req, timeout=delai) as r:
                res["d"] = json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            try:
                d = json.loads(e.read().decode("utf-8", "replace"))
            except Exception:
                d = {}
            res["e"] = Echec(d.get("erreur") or "HTTP %s" % e.code, e.code)
        except Exception as ex:
            res["e"] = Echec(L(30106), -1)
            log("service injoignable : %s" % type(ex).__name__, xbmc.LOGWARNING)

    t = threading.Thread(target=tache, daemon=True)
    t.start()
    debut = time.time()
    mon = xbmc.Monitor()
    while t.is_alive():
        if mon.waitForAbort(0.5):
            raise Echec("abandon")
        if progression and not progression(time.time() - debut):
            raise Echec(L(30107), -2)
        if time.time() - debut > delai + 5:
            raise Echec("délai dépassé", 504)
    if "e" in res:
        raise res["e"]
    d = res.get("d") or {}
    if not d.get("ok") or not d.get("url"):
        raise Echec(d.get("erreur") or "réponse inattendue", 0)
    return d


def listitem_flux(d, type_, tmdb, saison, episode, titre, annee):
    nom = d.get("fichier") or "video.mkv"
    li = xbmcgui.ListItem(label=titre or d.get("titre") or nom, path=d["url"])
    tag = li.getVideoInfoTag()
    tag.setTitle(titre or d.get("titre") or nom)
    if annee or d.get("annee"):
        tag.setYear(int(annee or d.get("annee")))
    if type_ == "movie":
        tag.setMediaType("movie")
    else:
        tag.setMediaType("episode")
        tag.setTvShowTitle(titre or d.get("titre") or "")
        tag.setSeason(int(saison))
        tag.setEpisode(int(episode))
    tag.setUniqueIDs({"tmdb": str(tmdb)}, "tmdb")
    li.setProperty("IsPlayable", "true")
    li.setContentLookup(False)
    ext = nom.rsplit(".", 1)[-1].lower()
    li.setMimeType({"mkv": "video/x-matroska", "mp4": "video/mp4", "avi": "video/x-msvideo", "m4v": "video/mp4",
                    "ts": "video/mp2t", "mov": "video/quicktime", "webm": "video/webm"}.get(ext, "video/x-matroska"))
    return li


# ---------------------------------------------------------------- choix de la saison / de l'épisode (séries hors bibliothèque)
TMDBH = "plugin://plugin.video.themoviedb.helper/"


def _liste_tmdbh(query):
    r = rpc("Files.GetDirectory", directory=TMDBH + "?" + query, media="video", properties=["title", "season", "episode"])
    return (r or {}).get("files", [])


def choisir_episode(tmdb, saison, episode, titre):
    """Boîtes de sélection Saison puis Épisode (listes fournies par TMDb Helper : titres et nombres d'épisodes en français).
    -> (saison, épisode) ou None si l'utilisateur annule. En cas d'échec de la liste : valeurs transmises inchangées."""
    try:
        saisons = [s for s in _liste_tmdbh("info=seasons&tmdb_type=tv&tmdb_id=%s" % tmdb) if int(s.get("season", 0)) > 0]
    except Exception as ex:
        log("liste des saisons : %s" % ex, xbmc.LOGWARNING)
        saisons = []
    if not saisons:
        return int(saison or 1), int(episode or 1)
    noms = ["%s (%s ép.)" % (s.get("label") or "%s %s" % (L(30123), s["season"]), s.get("episode")) for s in saisons]
    pre = next((i for i, s in enumerate(saisons) if int(s["season"]) == int(saison or 1)), 0)
    i = xbmcgui.Dialog().select("%s : %s" % (titre or "", L(30125)), noms, preselect=pre)
    if i < 0:
        return None
    num = int(saisons[i]["season"])
    try:
        eps = [e for e in _liste_tmdbh("info=episodes&tmdb_type=tv&tmdb_id=%s&season=%d" % (tmdb, num)) if e.get("filetype") == "file"]
    except Exception as ex:
        log("liste des épisodes : %s" % ex, xbmc.LOGWARNING)
        eps = []
    if not eps:
        return num, 1
    pre = next((k for k, e in enumerate(eps) if num == int(saison or 1) and int(e.get("episode", 0)) == int(episode or 1)), 0)
    k = xbmcgui.Dialog().select("%s : %s %d - %s" % (titre or "", L(30123), num, L(30126)), [e.get("label") or str(e.get("episode")) for e in eps], preselect=pre)
    if k < 0:
        return None
    return num, int(eps[k]["episode"])


# ---------------------------------------------------------------- V1-04 (18/12/2026) : logique « Lire » en 4 niveaux (SPEC-PRODUIT § 3.4)
# Service media-demandes : adresse et jeton lus dans les réglages de plugin.video.mes.demandes (aucun nouveau secret, rien dans le code).
PROP_ECHECS = "stream.alldebrid.echecs"     # {cle: horodatage du dernier échec} : anti-boucle de 10 min


def _demandes():
    try:
        a = xbmcaddon.Addon("plugin.video.mes.demandes")
        return (a.getSetting("service_url") or "").strip().rstrip("/"), (a.getSetting("service_token") or "").strip()
    except Exception:
        return "", ""


def demandes_api(chemin, corps=None, delai=4):
    """Appel court au service media-demandes -> dict, ou None (service absent, délai dépassé, erreur) : jamais d'exception."""
    base, jeton = _demandes()
    if not base or not jeton:
        return None
    req = urllib.request.Request(base + chemin, data=None if corps is None else json.dumps(corps).encode(),
                                 headers={"Authorization": "Bearer " + jeton, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=delai) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception as ex:
        log("media-demandes %s : %s" % (chemin.split("?")[0], type(ex).__name__), xbmc.LOGWARNING)
        return None


def chemin_arr(type_, tmdb, saison, episode):
    """Fichier ACTUEL connu de Radarr/Sonarr pour tmdb (+ saison/épisode), en chemin Kodi. -> {connu, chemin, sorti, date, surveille, titre}."""
    q = {"type": "movie" if type_ == "movie" else "tv", "tmdb": tmdb}
    if type_ != "movie":
        q.update({"s": int(saison or 0), "e": int(episode or 0)})
    return demandes_api("/api/chemin?" + urllib.parse.urlencode(q)) or {}


def signaler(type_, tmdb, saison, episode, ancien, nouveau):
    """Note « ancienne fiche -> nouveau fichier » pour la file de la bibliothèque (scan ciblé hors lecture), dans un fil : jamais bloquant."""
    corps = {"type": type_, "tmdb": str(tmdb), "s": saison, "e": episode, "ancien": ancien or "", "nouveau": nouveau or ""}
    threading.Thread(target=demandes_api, args=("/api/biblio/signaler", corps, 5), daemon=True).start()


def cle_titre(type_, tmdb, saison, episode):
    return "%s:%s" % (type_, tmdb) if type_ == "movie" else "tv:%s:%s:%s" % (tmdb, int(saison or 0), int(episode or 0))


def _echecs():
    try:
        return json.loads(FENETRE.getProperty(PROP_ECHECS) or "{}")
    except ValueError:
        return {}


def echec_recent(cle, fenetre=600):
    return time.time() - _echecs().get(cle, 0) < fenetre


def noter_echec(cle):
    d = {k: v for k, v in _echecs().items() if time.time() - v < 600}
    d[cle] = time.time()
    FENETRE.setProperty(PROP_ECHECS, json.dumps(d))


def effacer_echec(cle):
    d = _echecs()
    if d.pop(cle, None) is not None:
        FENETRE.setProperty(PROP_ECHECS, json.dumps(d))


def options_station(type_, tmdb, saison, episode):
    """Lot 4 (19/12/2026) : choix explicites de la station (media-demandes /api/options, agent web) : qualité, taille, langue, provenance,
    meilleure version présélectionnée. -> dict ou None (service muet : l'ancienne boîte s'affiche)."""
    q = {"type": "movie" if type_ == "movie" else "tv", "tmdb": tmdb}
    if type_ != "movie":
        q.update({"saison": int(saison or 0), "episode": int(episode or 0)})
    return demandes_api("/api/options?" + urllib.parse.urlencode(q), delai=5)


def telecharger_station(type_, tmdb, saison, episode):
    corps = {"type": "movie" if type_ == "movie" else "tv", "tmdb": int(tmdb)}
    if type_ != "movie":
        corps.update({"saison": int(saison or 0), "episode": int(episode or 0)})
    return demandes_api("/api/telecharger", corps, 10) or {"ok": False, "message": "Station injoignable"}


def alerte_cpl():
    """Analyse UI/UX n° 16 (19/12) : la box sur le CPL de secours (route par défaut hors wlan0) ne tient pas un remux 4K en streaming :
    une seule notification par session Kodi, avant un streaming. Rien si la route n'est pas lisible."""
    try:
        if FENETRE.getProperty("stream.alldebrid.cpl_prevenu"):
            return
        for l in open("/proc/net/route").read().splitlines()[1:]:
            c = l.split()
            if len(c) > 2 and c[1] == "00000000":
                if c[0] != "wlan0":
                    FENETRE.setProperty("stream.alldebrid.cpl_prevenu", "1")
                    notifier("Box sur le réseau de secours (%s) : la 4K en streaming risque de saccader" % c[0], 8000)
                return
    except Exception:
        pass
