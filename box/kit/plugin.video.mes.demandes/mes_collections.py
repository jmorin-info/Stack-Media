# -*- coding: utf-8 -*-
"""Collections (19/12/2026, route media-demandes /api/collections, agent « collections » ; page_demandes.md § 12.1).
action=collections                       groupes (Vitrines, Pour ce soir, À finir, Sagas, Réalisateurs, Acteurs, Primés, Ambiances, Jamais vus, Décennies)
action=collections&groupe=G              collections du groupe (dossiers)
action=collection&id=I[&ordre=histoire]  films de la collection (fiches de la bibliothèque, ligne qualité et pastille A/H) ; sagas : ordre de l'histoire
action=collection_du_jour                rangée d'accueil tournante : une collection par jour (vitrines, primés, réalisateurs, sagas, ambiances)
Les titres sont tous dans la bibliothèque : correspondance par uniqueid.tmdb (une requête GetMovies, cache 5 min). Profil Kodi « enfant… » ->
profil=enfants (filtrage familial côté station). Cache local 5 min ; station muette -> dernier cache. Aucune écriture hors addon_data."""
import json
import os
import time
import urllib.parse

import xbmc
import xbmcgui
import xbmcplugin
import xbmcvfs

from demandes_api import Erreur, appeler
import vitrine

BASE = "plugin://plugin.video.mes.demandes/"
CACHE = "special://profile/addon_data/plugin.video.mes.demandes/collections/"
DUREE = 300
DELAI = 2          # M-21 : station éteinte -> échec en 2 s au plus (6 s avant), puis repli sur le cache sans nouvel appel pendant MUETTE s
MUETTE = 90
TOURNANTES = ("vitrines", "primes", "realisateurs", "sagas", "ambiances", "decennies")


def profil():
    n = (xbmc.getInfoLabel("System.ProfileName") or "").lower()
    return "enfants" if "enfant" in n or "kids" in n else "parent"


def _ecrire(f, d):
    """M-21 : écriture atomique (fichier temporaire puis os.replace) : jamais de cache à moitié écrit."""
    tmp = f + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as h:
            json.dump(d, h, ensure_ascii=False)
        os.replace(tmp, f)
    except OSError as e:
        xbmc.log("[plugin.video.mes.demandes] cache non écrit : %r" % (e,), xbmc.LOGWARNING)


def _cache(nom):
    d = xbmcvfs.translatePath(CACHE)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, nom.replace("/", "_") + ".json")


def obtenir(q):
    """GET /api/collections?… avec cache local de 5 min ; station muette -> dernier cache (même périmé)."""
    q = dict(q, profil=profil())
    cle = urllib.parse.urlencode(sorted(q.items()))
    f = _cache(cle)
    try:
        if time.time() - os.path.getmtime(f) < DUREE:
            return json.load(open(f, encoding="utf-8"))
    except (OSError, ValueError):
        pass
    muette = _cache("station-muette")
    try:
        station_muette = time.time() - os.path.getmtime(muette) < MUETTE
    except OSError:
        station_muette = False
    try:
        if station_muette:
            raise Erreur("station muette depuis moins de %d s, pas de nouvel essai" % MUETTE)
        d = appeler("GET", "/api/collections?" + cle, delai=DELAI)
        _ecrire(f, d)
        return d
    except Erreur as e:
        xbmc.log("[plugin.video.mes.demandes] collections : %s (cache)" % e, xbmc.LOGWARNING)
        if not station_muette:
            _ecrire(muette, {"t": time.time()})
        try:
            return json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            return {}


def films_par_tmdb():
    """{tmdb: [movieid, titre Kodi]} : UNE requête GetMovies, cache 5 min."""
    f = _cache("bib-tmdb2")
    try:
        if time.time() - os.path.getmtime(f) < DUREE:
            return json.load(open(f, encoding="utf-8"))
    except (OSError, ValueError):
        pass
    m = {}
    for x in vitrine.rpc("VideoLibrary.GetMovies", {"properties": ["uniqueid", "title"]}).get("movies", []):
        t = (x.get("uniqueid") or {}).get("tmdb")
        if t:
            m[str(t)] = [x["movieid"], x.get("title") or ""]
    _ecrire(f, m)
    return m


def lien(**kw):
    return BASE + "?" + urllib.parse.urlencode(kw)


def dossier(handle, titre, chemin, art=None, plot=""):
    li = xbmcgui.ListItem(titre, offscreen=True)
    tag = li.getVideoInfoTag()
    tag.setTitle(titre)
    if plot:
        tag.setPlot(plot)
    a = {k: v for k, v in (art or {}).items() if v}
    a.setdefault("icon", a.get("poster") or "DefaultSets.png")
    a.setdefault("thumb", a.get("poster") or a.get("icon"))
    li.setArt(a)
    xbmcplugin.addDirectoryItem(handle, chemin, li, True)


def groupes(handle):
    d = obtenir({"limite": 1})
    xbmcplugin.setContent(handle, "sets")
    vus = []
    for c in d.get("collections") or []:
        g = c.get("groupe")
        if g and g not in vus:
            vus.append(g)
    noms = dict((k, v) for k, v in (d.get("groupes") or {}).items()) if isinstance(d.get("groupes"), dict) else dict(d.get("groupes") or [])
    for g in (list(noms) or vus):
        ex = next((c for c in d.get("collections") or [] if c.get("groupe") == g), {})
        it = (ex.get("items") or [{}])[0]
        dossier(handle, noms.get(g, g), lien(action="collections", groupe=g), {"poster": it.get("poster"), "fanart": it.get("fanart")},
                "%d collections" % sum(1 for c in d.get("collections") or [] if c.get("groupe") == g))
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def collections_du_groupe(handle, g):
    d = obtenir({"groupe": g, "limite": 1})
    xbmcplugin.setContent(handle, "sets")
    for c in d.get("collections") or []:
        it = (c.get("items") or [{}])[0]
        dossier(handle, "%s (%s)" % (c.get("titre"), c.get("n")) if c.get("n") else c.get("titre", ""),
                lien(action="collection", id=c["id"], **({"ordre": "histoire"} if c.get("a_ordre_histoire") else {})),
                {"poster": it.get("poster"), "fanart": it.get("fanart")}, c.get("sous") or "")
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def films(handle, cid, ordre="", libelle=""):
    q = {"id": cid, "limite": 60}
    if ordre:
        q["ordre"] = ordre
    d = obtenir(q)
    c = (d.get("collections") or [{}])[0]
    bib = films_par_tmdb()
    items = [x for x in c.get("items") or [] if bib.get(str(x.get("tmdb")))]
    xbmcplugin.setContent(handle, "movies")
    if items:
        # M-21 : UN seul appel groupé (filtre « ou » sur les titres Kodi exacts, 60 au plus) au lieu d'un GetMovieDetails par film
        # (mesuré sur la box : 0,17 s contre 2,4 s pour 60 films) ; on ne garde que les movieid voulus (homonymes écartés).
        vus = {bib[str(x["tmdb"])][0]: x for x in items}
        titres = sorted({bib[str(x["tmdb"])][1] for x in items if bib[str(x["tmdb"])][1]})
        details = {}
        if titres:
            r = vitrine.rpc("VideoLibrary.GetMovies", {"properties": vitrine.PROPS,
                            "filter": {"or": [{"field": "title", "operator": "is", "value": t} for t in titres]}})
            details = {m["movieid"]: m for m in r.get("movies", []) if m.get("movieid") in vus}
        for mid in [i for i in vus if i not in details][:5]:        # repli : titre modifié depuis le cache, 5 appels au plus
            m = vitrine.rpc("VideoLibrary.GetMovieDetails", {"movieid": int(mid), "properties": vitrine.PROPS}).get("moviedetails")
            if m:
                m["movieid"] = int(mid)
                details[mid] = m
        for x in items:                                             # ordre de la collection conservé
            mid = bib[str(x["tmdb"])][0]
            m = details.get(mid)
            if not m:
                continue
            prov = x.get("provenance")
            m["tag"] = ["src-a"] if prov == "A" else ["src-h"] if prov == "H" else list(m.get("tag") or [])
            q_ = vitrine.ligne_qualite(m)
            if libelle:
                q_ = (libelle + " · " + q_) if q_ else libelle
            try:
                vitrine.element_film(handle, m, q_)
            except Exception as e:
                xbmc.log("[plugin.video.mes.demandes] collection, élément ignoré : %r" % (e,), xbmc.LOGWARNING)
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def du_jour(handle):
    """Une collection par jour, tirée de façon stable parmi les groupes « tournants » (même collection toute la journée)."""
    d = obtenir({"limite": 1})
    cands = [c for c in d.get("collections") or [] if c.get("groupe") in TOURNANTES and (c.get("n") or 0) >= 4]
    if not cands:
        xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
        return
    c = cands[int(time.strftime("%j")) % len(cands)]
    films(handle, c["id"], "histoire" if c.get("a_ordre_histoire") else "", "Collection du jour : %s" % c.get("titre", ""))
