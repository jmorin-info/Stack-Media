# -*- coding: utf-8 -*-
"""Enveloppes de rangées (1.2.0, REV-01 / REV-05, 18/12/2026).

action=enveloppe&chemin=<dossier>[&chemin=<autre>][&limite=20]
    Relit un ou plusieurs dossiers (TMDb Helper en pratique) par JSON-RPC local (Files.GetDirectory), entrelace les éléments sans doublon
    et les renvoie avec les propriétés DispoCode / DispoLabel / DispoDetail / DispoPct / DispoCouleur / DispoFond posées sur l'élément
    lui-même : le skin les lit déjà (Object_DispoBadge) ; Kodi 21 n'évalue pas le $INFO imbriqué des rangées TMDb Helper.
    Les badges viennent des propriétés Dispo.<movie|tv>.<tmdb>.* publiées par le service de l'add-on (fenêtre Home), donc sans réseau.
    Cache local par chemin : affichage immédiat, rafraîchi APRÈS l'affichage au-delà de 15 min (la rangée ne fait jamais attendre).
action=maliste
    « Ma liste » : chaque favori Kodi devient un élément complet (affiche, fond, résumé, note, propriétés Dispo). Le clic garde la cible
    du favori. Les favoris restent la source (synchro Radarr/Sonarr par kodi-maliste-sync.py inchangée).
action=tuiles&hub=films|series
    4 tuiles « plateformes » (Netflix, Disney+, Prime Video, Apple TV+) : dossiers TMDb Helper, pour les hubs 1101 / 1102 (§ 3.2).
Aucune écriture hors de addon_data/plugin.video.mes.suggestions/cache/. Jamais d'exception remontée à Kodi."""
import json
import re
import time
import urllib.parse

import xbmc
import xbmcgui
import xbmcplugin

import lib

PROPS = ["title", "year", "plot", "art", "rating", "votes", "genre", "uniqueid", "premiered", "file", "mpaa", "runtime", "tagline",
         "originaltitle", "studio", "country"]
BUDGET_AVANT = 4.0           # s : au premier affichage sans cache, temps maximal passé à relire les dossiers


def _rpc(methode, params):
    r = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params})))
    if "error" in r:
        raise lib.Erreur("%s : %s" % (methode, r["error"].get("message", "erreur")))
    return r.get("result") or {}


def _dossier(chemin):
    """Éléments d'un dossier ; customproperties demandé d'abord (tmdb_id, tmdb_type de TMDb Helper), sans si la version ne le connaît pas."""
    try:
        return _rpc("Files.GetDirectory", {"directory": chemin, "media": "video", "properties": PROPS + ["customproperties"]}).get("files") or []
    except lib.Erreur:
        return _rpc("Files.GetDirectory", {"directory": chemin, "media": "video", "properties": PROPS}).get("files") or []


def _ident(f):
    """-> (tmdb_type 'movie'|'tv'|'', tmdb_id str|'')"""
    cp = f.get("customproperties") or {}
    q = urllib.parse.parse_qs(urllib.parse.urlparse(f.get("file") or "").query)
    tid = str(cp.get("tmdb_id") or (f.get("uniqueid") or {}).get("tmdb") or (q.get("tmdb_id") or [""])[0] or "")
    typ = cp.get("tmdb_type") or (q.get("tmdb_type") or [""])[0]
    if not typ:
        typ = {"movie": "movie", "tvshow": "tv"}.get(f.get("type") or "", "")
    typ = "tv" if typ in ("tv", "tvshow") else "movie" if typ == "movie" else ""
    return typ, (tid if tid.isdigit() else "")


def _compact(f):
    typ, tid = _ident(f)
    garde = {k: f.get(k) for k in PROPS if f.get(k) not in (None, "", [], {}, 0)}
    garde.update(label=f.get("label") or f.get("title") or "", filetype=f.get("filetype") or "file", tmdb_type=typ, tmdb_id=tid,
                 type=f.get("type") or "")
    return garde


def _relire(chemins, limite):
    listes = []
    for c in chemins:
        try:
            listes.append([_compact(f) for f in _dossier(c)])
        except Exception as e:  # un dossier en échec n'empêche pas les autres
            xbmc.log("[plugin.video.mes.suggestions] enveloppe %s : %r" % (c[:80], e), xbmc.LOGWARNING)
            listes.append([])
    sortie, vus = [], set()
    for i in range(max([len(l) for l in listes] or [0])):          # entrelacement : films et séries alternés
        for l in listes:
            if i < len(l):
                x = l[i]
                cle = (x["tmdb_type"], x["tmdb_id"]) if x["tmdb_id"] else ("f", x.get("file"))
                if cle not in vus:
                    vus.add(cle)
                    sortie.append(x)
    return {"items": sortie[:limite], "t": int(time.time())}


def _dispo(li, typ, tid):
    if not (typ and tid):
        return
    w = xbmcgui.Window(lib.FENETRE)
    p = "Dispo.%s.%s." % (typ, tid)
    code, label = w.getProperty(p + "Code"), w.getProperty(p + "Label")
    couleur, fond = lib.badge_visuel(code, label)
    for k, v in (("tmdb_id", tid), ("tmdb_type", typ), ("DispoCode", code), ("DispoLabel", label), ("DispoDetail", w.getProperty(p + "Detail")),
                 ("DispoPct", w.getProperty(p + "Pct") or "0"), ("DispoCouleur", couleur), ("DispoFond", fond)):
        li.setProperty(k, v)


def _element(x):
    li = xbmcgui.ListItem(x.get("label") or x.get("title") or "", offscreen=True)
    tag = li.getVideoInfoTag()
    typ = x.get("tmdb_type")
    tag.setMediaType("tvshow" if typ == "tv" else "movie" if typ == "movie" else (x.get("type") if x.get("type") in ("movie", "tvshow", "episode") else "video"))
    tag.setTitle(x.get("title") or x.get("label") or "")
    if x.get("originaltitle"):
        tag.setOriginalTitle(x["originaltitle"])
    if x.get("plot"):
        tag.setPlot(x["plot"])
    if x.get("tagline"):
        tag.setTagLine(x["tagline"])
    if x.get("year"):
        tag.setYear(int(x["year"]))
    if x.get("premiered"):
        tag.setPremiered(x["premiered"])
    if x.get("rating"):
        tag.setRating(float(x["rating"]), int(x.get("votes") or 0) if str(x.get("votes") or "0").isdigit() else 0, "tmdb", True)
    if x.get("genre"):
        tag.setGenres(list(x["genre"]))
    if x.get("studio"):
        tag.setStudios(list(x["studio"]))
    if x.get("country"):
        tag.setCountries(list(x["country"]))
    if x.get("mpaa"):
        tag.setMpaa(x["mpaa"])
    if x.get("runtime"):
        tag.setDuration(int(x["runtime"]))
    if x.get("tmdb_id"):
        tag.setUniqueIDs({"tmdb": x["tmdb_id"]}, "tmdb")
    art = {k: v for k, v in (x.get("art") or {}).items() if v}
    art.setdefault("icon", art.get("poster") or art.get("thumb") or ("DefaultTVShows.png" if typ == "tv" else "DefaultMovies.png"))
    li.setArt(art)                     # finitions 19/12 : icône explicite (sinon DefaultFolder.png, absent d'AF3 : erreur en boucle)
    _dispo(li, typ, x.get("tmdb_id"))
    dossier = x.get("filetype") == "directory"
    if not dossier:
        li.setProperty("IsPlayable", "true")
    return x.get("file") or "", li, dossier


def rangee(handle, chemins, limite=20):
    if handle < 0:
        return
    chemins = [c for c in chemins if c]
    cle = "enveloppe:" + "|".join(chemins) + ":%d" % limite
    d, age = lib.cache_lire(cle)
    a_rafraichir = d is None or age > lib.CACHE_FRAIS
    if d is None:                                      # premier passage : relecture directe (TMDb Helper a son propre cache)
        debut = time.time()
        d = _relire(chemins, limite)
        if d["items"]:
            lib.cache_ecrire(cle, d)
        a_rafraichir = False
        xbmc.log("[plugin.video.mes.suggestions] enveloppe sans cache : %d éléments en %.2f s" % (len(d["items"]), time.time() - debut), xbmc.LOGINFO)
    types = {x.get("tmdb_type") for x in d.get("items", [])}
    xbmcplugin.setContent(handle, "movies" if types == {"movie"} else "tvshows" if types == {"tv"} else "videos")
    for x in d.get("items", []):
        try:
            chemin, li, dossier = _element(x)
            if chemin:
                xbmcplugin.addDirectoryItem(handle, chemin, li, dossier)
        except Exception as e:
            xbmc.log("[plugin.video.mes.suggestions] enveloppe, élément ignoré : %r" % (e,), xbmc.LOGWARNING)
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
    if a_rafraichir:                                   # déjà affiché : la relecture ne fait attendre personne
        nouveau = _relire(chemins, limite)
        if nouveau["items"]:
            lib.cache_ecrire(cle, nouveau)


# ------------------------------------------------------------------ Ma liste
_URL = re.compile(r"plugin://[^\"'\s)]+")


def _favoris():
    r = _rpc("Favourites.GetFavourites", {"properties": ["path", "window", "windowparameter", "thumbnail"]})
    return r.get("favourites") or []


def _details_tmdb(typ, tid):
    """Fiche TMDb Helper d'un titre (dossier info=details : premier élément de même tmdb). TMDb Helper a son cache disque."""
    chemin = "plugin://plugin.video.themoviedb.helper/?info=details&tmdb_type=%s&tmdb_id=%s" % (typ, tid)
    for f in _dossier(chemin):
        x = _compact(f)
        if x["tmdb_id"] == tid:
            return x
    return None


def _fiche_fichier(chemin):
    """Favori « fichier » (finitions 19/12) : fiche de la bibliothèque qui le porte.
    Épisode -> (dict série, 'videodb://tvshows/titles/<id>/', True) : la rangée montre la série et l'ouvre (pas l'épisode : aucun spoil).
    Film -> (dict film, chemin du fichier, False). Sinon None."""
    nom = chemin.replace("\\", "/").rsplit("/", 1)[-1]
    if not nom:
        return None
    filtre = {"field": "filename", "operator": "is", "value": nom}
    for e in _rpc("VideoLibrary.GetEpisodes", {"filter": filtre, "properties": ["file", "tvshowid"]}).get("episodes") or []:
        if e.get("file") == chemin:
            s = _rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": e["tvshowid"], "properties": PROPS_BIB}).get("tvshowdetails") or {}
            if s:
                return dict(_bib(s), tmdb_type="tv", filetype="directory"), "videodb://tvshows/titles/%d/" % e["tvshowid"], True
    for m in _rpc("VideoLibrary.GetMovies", {"filter": filtre, "properties": ["file"]}).get("movies") or []:
        if m.get("file") == chemin:
            d = _rpc("VideoLibrary.GetMovieDetails", {"movieid": m["movieid"], "properties": PROPS_BIB + ["runtime", "tagline"]}).get("moviedetails") or {}
            if d:
                return dict(_bib(d), tmdb_type="movie", filetype="file"), chemin, False
    return None


def _fiche_dbid(typ, dbid):
    """Favori créé depuis « Reprendre » (plugin://plugin.video.mes.demandes/?action=jouer&type=episode|movie&dbid=N) : même résultat que _fiche_fichier
    (22/12 : ces favoris s'affichaient avec la vignette 16:9 de l'épisode et un titre « Épisode 7 » ; on montre la SÉRIE (affiche) ou le film)."""
    dbid = int(dbid)
    if typ == "episode":
        e = _rpc("VideoLibrary.GetEpisodeDetails", {"episodeid": dbid, "properties": ["tvshowid"]}).get("episodedetails") or {}
        s = _rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": e.get("tvshowid") or 0, "properties": PROPS_BIB}).get("tvshowdetails") or {}
        if s:
            return dict(_bib(s), tmdb_type="tv", filetype="directory"), "videodb://tvshows/titles/%d/" % e["tvshowid"], True
    else:
        d = _rpc("VideoLibrary.GetMovieDetails", {"movieid": dbid, "properties": PROPS_BIB + ["runtime", "tagline", "file"]}).get("moviedetails") or {}
        if d:
            return dict(_bib(d), tmdb_type="movie", filetype="file"), d.get("file") or "", False
    return None


PROPS_BIB = ["title", "year", "plot", "art", "rating", "votes", "genre", "uniqueid", "premiered", "mpaa", "studio"]


def _bib(d):
    x = {k: d.get(k) for k in PROPS_BIB + ["runtime", "tagline"] if d.get(k) not in (None, "", [], {}, 0)}
    x["label"] = d.get("title") or d.get("label") or ""
    x["tmdb_id"] = str((d.get("uniqueid") or {}).get("tmdb") or "")
    return x


def maliste(handle, exclure=frozenset()):
    """exclure : {"movie:<tmdb>", "tv:<tmdb>"} déjà affichés (liste de la station) ; finitions 19/12."""
    if handle < 0:
        return
    favs = _favoris()
    cache, age = lib.cache_lire("maliste:details")
    cache = cache or {}
    debut, manquants = time.time(), []
    if not exclure:
        xbmcplugin.setContent(handle, "videos")
    for f in favs:
        try:
            texte = " ".join(str(f.get(k) or "") for k in ("path", "windowparameter"))
            m = _URL.search(texte)
            q = urllib.parse.parse_qs(urllib.parse.urlparse(m.group(0)).query) if m and "themoviedb.helper" in m.group(0) else {}
            tid, typ = (q.get("tmdb_id") or [""])[0], (q.get("tmdb_type") or [""])[0]
            typ = "tv" if typ in ("tv", "tvshow") else typ
            x = None
            if "%s:%s" % (typ, tid) in exclure:
                continue
            if tid.isdigit() and typ in ("movie", "tv"):
                x = cache.get("%s:%s" % (typ, tid))
                if x is None and time.time() - debut < BUDGET_AVANT:
                    x = _details_tmdb(typ, tid)
                    if x:
                        cache["%s:%s" % (typ, tid)] = x
                if x is None:
                    manquants.append((typ, tid))
            if x is None and not tid and f.get("type") == "media" and f.get("path"):
                k = "bib2:" + f["path"]
                trouve = cache.get(k)
                if trouve is None:
                    mj = re.search(r"action=jouer&type=(episode|movie)&dbid=(\d+)", f["path"])
                    r = _fiche_dbid(*mj.groups()) if mj else _fiche_fichier(f["path"])
                    trouve = list(r) if r else []
                    cache[k] = trouve
                    manquants.append(("", ""))          # force l'écriture du cache
                if trouve:
                    xb, cible, dossier = trouve
                    _, li, _ = _element(xb)
                    li.setProperty("IsPlayable", "false" if dossier else "true")
                    xbmcplugin.addDirectoryItem(handle, cible, li, dossier)
                    continue
            if x:
                _, li, _ = _element(dict(x, label=f.get("title") or x.get("label")))
            else:
                li = xbmcgui.ListItem(f.get("title") or "", offscreen=True)
                li.getVideoInfoTag().setTitle(f.get("title") or "")
                li.setArt({"poster": f.get("thumbnail") or "", "thumb": f.get("thumbnail") or ""})
                _dispo(li, typ, tid if tid.isdigit() else "")
            # cible du favori conservée
            if f.get("type") == "media" and f.get("path"):
                li.setProperty("IsPlayable", "true")
                xbmcplugin.addDirectoryItem(handle, f["path"], li, False)
            elif f.get("type") == "window" and (f.get("windowparameter") or "").startswith(("plugin://", "videodb://", "library://", "special://")):
                li.setProperty("IsPlayable", "false")
                xbmcplugin.addDirectoryItem(handle, f["windowparameter"], li, True)
            # favoris de script ou de fenêtre système : ignorés dans la rangée (toujours visibles dans Favoris)
        except Exception as e:
            xbmc.log("[plugin.video.mes.suggestions] maliste, favori ignoré : %r" % (e,), xbmc.LOGWARNING)
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
    for typ, tid in manquants[:20]:                    # complété après l'affichage, pour le prochain passage
        if not tid:
            continue
        try:
            x = _details_tmdb(typ, tid)
            if x:
                cache["%s:%s" % (typ, tid)] = x
        except Exception:
            pass
    if manquants or age > lib.CACHE_MAX / 2 or not age:
        lib.cache_ecrire("maliste:details", cache)


# ------------------------------------------------------------------ tuiles des hubs
TUILES = {
    "films": [("Netflix", "plugin://plugin.video.themoviedb.helper/?info=discover&tmdb_type=movie&with_watch_providers=8&watch_region=FR&with_watch_monetization_types=flatrate&sort_by=popularity.desc"),
              ("Disney+", "plugin://plugin.video.themoviedb.helper/?info=discover&tmdb_type=movie&with_watch_providers=337&watch_region=FR&with_watch_monetization_types=flatrate&sort_by=popularity.desc"),
              ("Prime Video", "plugin://plugin.video.themoviedb.helper/?info=discover&tmdb_type=movie&with_watch_providers=119&watch_region=FR&with_watch_monetization_types=flatrate&sort_by=popularity.desc"),
              ("Apple TV+", "plugin://plugin.video.themoviedb.helper/?info=discover&tmdb_type=movie&with_watch_providers=350&watch_region=FR&with_watch_monetization_types=flatrate&sort_by=popularity.desc")],
    "series": [("Originaux Netflix", "plugin://plugin.video.themoviedb.helper/?info=discover&tmdb_type=tv&with_networks=213&first_air_date.gte=2013-02-01&without_genres=10763|10767&sort_by=popularity.desc"),
               ("Disney+", "plugin://plugin.video.themoviedb.helper/?info=discover&tmdb_type=tv&with_watch_providers=337&watch_region=FR&with_watch_monetization_types=flatrate&sort_by=popularity.desc"),
               ("Prime Video", "plugin://plugin.video.themoviedb.helper/?info=discover&tmdb_type=tv&with_watch_providers=119&watch_region=FR&with_watch_monetization_types=flatrate&sort_by=popularity.desc"),
               ("Apple TV+", "plugin://plugin.video.themoviedb.helper/?info=discover&tmdb_type=tv&with_watch_providers=350&watch_region=FR&with_watch_monetization_types=flatrate&sort_by=popularity.desc")],
}


def tuiles(handle, hub):
    if handle < 0:
        return
    xbmcplugin.setContent(handle, "videos")
    for nom, chemin in TUILES.get(hub, TUILES["films"]):
        li = xbmcgui.ListItem(nom, offscreen=True)
        li.getVideoInfoTag().setTitle(nom)
        li.setArt({"icon": "DefaultStudios.png", "thumb": "DefaultStudios.png", "poster": "DefaultStudios.png"})
        xbmcplugin.addDirectoryItem(handle, chemin, li, True)
    xbmcplugin.endOfDirectory(handle, cacheToDisc=True)
