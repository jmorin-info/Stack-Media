# -*- coding: utf-8 -*-
"""Rangée d'accueil « Reprendre et À suivre » (1.4.0, V2-02, SPEC-PRODUIT § 3.2 n° 2) : JSON-RPC LOCAL uniquement (aucun appel réseau).
Une seule rangée, films et épisodes mêlés, triés par date de dernière lecture (la plus récente d'abord) :
  - films commencés (point de reprise) ;
  - épisodes commencés (point de reprise) ;
  - « À suivre » : pour chaque série en cours sans épisode commencé, le premier épisode non vu qui suit le dernier épisode vu
    (saison 0 ignorée), daté par la dernière lecture de la série.
OK = lecture en 1 appui : l'élément pointe sur action=jouer (résolution directe du fichier, reprise à la position enregistrée, sans boîte
« Reprendre / Depuis le début »). « Lire depuis le début » reste dans le menu contextuel (entrée de l'élément)."""
import json
import urllib.parse

import xbmc
import xbmcgui
import xbmcplugin

BASE = "plugin://plugin.video.mes.demandes/"
LIMITE = 30
SERIES_MAX = 25            # séries « en cours » examinées (les plus récemment regardées)


def rpc(methode, params):
    r = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params})))
    return r.get("result", {}) or {}


def lien(**kw):
    return BASE + "?" + urllib.parse.urlencode(kw)


PROP_FILM = ["title", "year", "plot", "runtime", "art", "resume", "lastplayed", "rating", "genre", "file", "uniqueid", "playcount", "streamdetails", "tag"]
PROP_EP = ["title", "showtitle", "season", "episode", "plot", "runtime", "art", "resume", "lastplayed", "rating", "file", "tvshowid",
           "playcount", "firstaired", "uniqueid", "streamdetails"]


def _films():
    f = {"field": "inprogress", "operator": "true", "value": ""}
    r = rpc("VideoLibrary.GetMovies", {"properties": PROP_FILM, "filter": f, "sort": {"method": "lastplayed", "order": "descending"},
                                       "limits": {"start": 0, "end": LIMITE}})
    return [("movie", m, m.get("lastplayed") or "") for m in r.get("movies", [])]


def _episodes_commences():
    f = {"field": "inprogress", "operator": "true", "value": ""}
    r = rpc("VideoLibrary.GetEpisodes", {"properties": PROP_EP, "filter": f, "sort": {"method": "lastplayed", "order": "descending"},
                                         "limits": {"start": 0, "end": LIMITE}})
    return [("episode", e, e.get("lastplayed") or "") for e in r.get("episodes", [])]


def _a_suivre(deja):
    """Épisode suivant des séries en cours (au moins un épisode vu, au moins un non vu) qui n'ont pas déjà un épisode commencé."""
    f = {"field": "inprogress", "operator": "true", "value": ""}
    r = rpc("VideoLibrary.GetTVShows", {"properties": ["title", "lastplayed", "art"], "filter": f,
                                         "sort": {"method": "lastplayed", "order": "descending"}, "limits": {"start": 0, "end": SERIES_MAX}})
    sortie = []
    for s in r.get("tvshows", []):
        if s["tvshowid"] in deja:
            continue
        eps = rpc("VideoLibrary.GetEpisodes", {"tvshowid": s["tvshowid"], "properties": PROP_EP,
                                                "sort": {"method": "episode", "order": "ascending"}}).get("episodes", [])
        eps = sorted((e for e in eps if e.get("season", 0) > 0), key=lambda e: (e.get("season", 0), e.get("episode", 0)))
        dernier_vu = max((i for i, e in enumerate(eps) if e.get("playcount")), default=-1)
        suivant = next((e for e in eps[dernier_vu + 1:] if not e.get("playcount")), None)
        if suivant is None:          # rien après le dernier vu : premier non vu restant (trou dans la saison)
            suivant = next((e for e in eps if not e.get("playcount")), None)
        if suivant:
            sortie.append(("episode", dict(suivant, _a_suivre=True), s.get("lastplayed") or ""))
    return sortie


def _hdr(sd):
    v = (sd or {}).get("video") or [{}]
    return (v[0].get("hdrtype") or "") if v else ""


def element(genre, d, handle):
    reprise = (d.get("resume") or {})
    pos, total = float(reprise.get("position") or 0), float(reprise.get("total") or 0)
    if genre == "movie":
        titre = d.get("title", "")
        li = xbmcgui.ListItem(titre, str(d.get("year") or ""), offscreen=True)
        tag = li.getVideoInfoTag()
        tag.setMediaType("movie")
        tag.setDbId(int(d["movieid"]))
        if d.get("year"):
            tag.setYear(int(d["year"]))
        libelle = "Reprendre · reste %d min" % max(1, int((total - pos) / 60)) if total > pos > 0 else "Reprendre"
    else:
        # 22/12 : libellé « Série · SxxExx » (le titre d'épisode seul, souvent anglais, ne disait pas quelle série on reprend)
        titre = "%s · S%02dE%02d" % (d.get("showtitle") or d.get("title", ""), int(d.get("season") or 0), int(d.get("episode") or 0))
        li = xbmcgui.ListItem(titre, d.get("title", ""), offscreen=True)
        tag = li.getVideoInfoTag()
        tag.setMediaType("episode")
        tag.setDbId(int(d["episodeid"]))
        tag.setTvShowTitle(d.get("showtitle", ""))
        tag.setSeason(int(d.get("season") or 0))
        tag.setEpisode(int(d.get("episode") or 0))
        if d.get("firstaired"):
            tag.setFirstAired(d["firstaired"])
        se = "S%02dE%02d" % (int(d.get("season") or 0), int(d.get("episode") or 0))
        libelle = d["_libelle"] if d.get("_libelle") else ("À suivre · %s" % se) if d.get("_a_suivre") else ("Reprendre · %s · reste %d min" % (se, max(1, int((total - pos) / 60))) if total > pos > 0 else "Reprendre · %s" % se)
    tag.setTitle(titre)
    tag.setPlot(d.get("plot", ""))
    tag.setTagLine(libelle)
    if d.get("runtime"):
        tag.setDuration(int(d["runtime"]))
    if d.get("rating"):
        tag.setRating(float(d["rating"]))
    if d.get("genre"):
        tag.setGenres(d["genre"])
    if d.get("lastplayed"):
        tag.setLastPlayed(d["lastplayed"])
    if d.get("uniqueid"):
        tag.setUniqueIDs({k: str(v) for k, v in d["uniqueid"].items() if v}, "tmdb" if d["uniqueid"].get("tmdb") else "")
    if d.get("file"):
        tag.setPath(d["file"])
    art = {k: v for k, v in (d.get("art") or {}).items() if v}
    if genre == "episode":           # vignette paysage : image de l'épisode, sinon fanart/paysage de la série
        art.setdefault("landscape", art.get("thumb") or art.get("tvshow.landscape") or art.get("tvshow.fanart", ""))
        art.setdefault("fanart", art.get("tvshow.fanart", ""))
        art.setdefault("poster", art.get("tvshow.poster", ""))
        art.setdefault("clearlogo", art.get("tvshow.clearlogo", ""))
    li.setArt(art)
    if total > pos > 0:
        li.setProperty("PercentPlayed", str(int(100 * pos / total)))
        li.setProperty("Reprendre.Position", str(int(pos)))
    li.setProperty("Reprendre.Libelle", libelle)
    tags = set(d.get("tag") or [])                              # lot 2 : provenance (films ; épisodes : étiquettes de la série si fournies)
    if tags & {"src-a", "src-h"}:
        li.setProperty("Provenance", "A" if "src-a" in tags else "H")
    li.setProperty("IsPlayable", "true")
    cible = dict(type=genre, dbid=d["movieid"] if genre == "movie" else d["episodeid"])
    li.addContextMenuItems([("Lire depuis le début", "PlayMedia(%s)" % lien(action="jouer", debut="1", **cible)),
                            ("Informations", "Action(Info)")])
    xbmcplugin.addDirectoryItem(handle, lien(action="jouer", **cible), li, False)


def rangee(handle):
    try:
        films, commences = _films(), _episodes_commences()
        deja = {e.get("tvshowid") for _, e, _ in commences}
        tous = films + commences + _a_suivre(deja)
    except Exception as e:
        xbmc.log("[plugin.video.mes.demandes] reprendre : %r" % (e,), xbmc.LOGERROR)
        tous = []
    tous.sort(key=lambda t: t[2], reverse=True)
    xbmcplugin.setContent(handle, "videos")
    for genre, d, _ in tous[:LIMITE]:
        try:
            element(genre, d, handle)
        except Exception as e:
            xbmc.log("[plugin.video.mes.demandes] reprendre, élément ignoré : %r" % (e,), xbmc.LOGWARNING)
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def jouer(handle, p):
    """Résolution directe : fichier de la bibliothèque, reprise à la position enregistrée (sauf debut=1)."""
    if p.get("type") == "movie":
        d = rpc("VideoLibrary.GetMovieDetails", {"movieid": int(p["dbid"]), "properties": ["file", "resume", "title"]}).get("moviedetails", {})
    else:
        d = rpc("VideoLibrary.GetEpisodeDetails", {"episodeid": int(p["dbid"]), "properties": ["file", "resume", "title"]}).get("episodedetails", {})
    if not d.get("file"):
        xbmcgui.Dialog().notification("Reprendre", "Fichier introuvable dans la bibliothèque", xbmcgui.NOTIFICATION_ERROR, 6000)
        xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem())
        return
    li = xbmcgui.ListItem(d.get("title", ""), path=d["file"])
    tag = li.getVideoInfoTag()
    tag.setMediaType("movie" if p.get("type") == "movie" else "episode")
    tag.setDbId(int(p["dbid"]))
    pos = float((d.get("resume") or {}).get("position") or 0)
    if pos > 0 and p.get("debut") != "1":
        li.setProperty("StartOffset", str(pos))
    xbmcplugin.setResolvedUrl(handle, True, li)


def element_serie(s, e, n, handle):
    """Série présentée dans « Nouveaux épisodes » (finitions 19/12) : titre, résumé et images de la SÉRIE (pas de l'épisode : aucun spoil),
    libellé « S01E08 · 4 nouveaux épisodes ». OK ouvre la série (dossier de la bibliothèque) : jamais de lecture d'un épisode en avance."""
    se = "S%02dE%02d" % (int(e.get("season") or 0), int(e.get("episode") or 0))
    libelle = ("%d nouveaux épisodes · jusqu'à %s" % (n, se)) if n > 1 else ("Nouvel épisode · %s" % se)
    titre = s.get("title") or e.get("showtitle", "")
    li = xbmcgui.ListItem(titre, libelle, offscreen=True)
    tag = li.getVideoInfoTag()
    tag.setMediaType("tvshow")
    tag.setDbId(int(s["tvshowid"]))
    tag.setTitle(titre)
    tag.setTvShowTitle(titre)
    tag.setPlot(s.get("plot", ""))
    tag.setTagLine(libelle)
    if s.get("year"):
        tag.setYear(int(s["year"]))
    if s.get("rating"):
        tag.setRating(float(s["rating"]))
    if s.get("genre"):
        tag.setGenres(s["genre"])
    if s.get("uniqueid"):
        tag.setUniqueIDs({k: str(v) for k, v in s["uniqueid"].items() if v}, "tmdb" if s["uniqueid"].get("tmdb") else "")
    art = {k: v for k, v in (s.get("art") or {}).items() if v}
    art.setdefault("landscape", art.get("fanart", ""))
    art["thumb"] = art.get("landscape") or art.get("fanart", "")
    art["icon"] = art.get("poster") or art["thumb"] or "DefaultTVShows.png"   # sans icône, Kodi pose DefaultFolder.png, absent d'AF3 (erreur en boucle)
    li.setArt(art)
    li.setProperty("Reprendre.Libelle", libelle)
    li.setProperty("Nouveaux.Nombre", str(n))
    li.setProperty("Nouveaux.Dernier", se)
    xbmcplugin.addDirectoryItem(handle, "videodb://tvshows/titles/%d/" % int(s["tvshowid"]), li, True)


def nouveaux(handle, par_serie=1, limite=25):
    """« Nouveaux épisodes » regroupés (REV-06) : une entrée par série parmi les 400 derniers ajouts, la plus récente d'abord ;
    le libellé dit combien d'épisodes de la série sont arrivés. Finitions 19/12 : l'entrée présente la série (résumé et images de la série,
    jamais ceux d'un épisode non vu) et ouvre la série ; `par_serie` est gardé pour compatibilité (ignoré)."""
    try:
        r = rpc("VideoLibrary.GetEpisodes", {"properties": ["season", "episode", "tvshowid", "showtitle", "dateadded"],
                                             "sort": {"method": "dateadded", "order": "descending"}, "limits": {"start": 0, "end": 400}})
        eps = r.get("episodes", [])
        series = {s["tvshowid"]: s for s in rpc("VideoLibrary.GetTVShows", {"properties": ["title", "plot", "art", "year", "rating", "genre", "uniqueid"]}).get("tvshows", [])}
    except Exception as e:
        xbmc.log("[plugin.video.mes.demandes] nouveaux : %r" % (e,), xbmc.LOGERROR)
        eps, series = [], {}
    compte, gardes = {}, []
    for e in eps:
        s = e.get("tvshowid")
        compte[s] = compte.get(s, 0) + 1
        if compte[s] == 1 and len(gardes) < limite and s in series:
            gardes.append(e)
    xbmcplugin.setContent(handle, "tvshows")
    for e in gardes:
        try:
            element_serie(series[e["tvshowid"]], e, compte.get(e["tvshowid"], 1), handle)
        except Exception as ex:
            xbmc.log("[plugin.video.mes.demandes] nouveaux, élément ignoré : %r" % (ex,), xbmc.LOGWARNING)
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
