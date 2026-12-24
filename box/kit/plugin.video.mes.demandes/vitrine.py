# -*- coding: utf-8 -*-
"""Rangée « Image et son d'exception » (1.4.1, finitions 19/12/2026, SPEC-PRODUIT § 3.2 n° 8 et ligne qualité § 3.3) :
JSON-RPC LOCAL uniquement (aucun appel réseau). Films de la bibliothèque triés par étiquette qualité (posées par V3-03,
scripts/kodi-etiquettes-qualite.py) : dv-fel > dv-mel > dv-p8 / dv-p5 > atmos ou dtsx ; dans chaque groupe, non vus d'abord, puis
les plus récemment ajoutés. Chaque affiche porte une LIGNE QUALITÉ (« 4K · Dolby Vision FEL · TrueHD Atmos 7.1 ») en label2 et en
accroche (tagline), sans patch du skin. OK = lecture du fichier de la bibliothèque (Kodi propose la reprise s'il y a lieu)."""
import json

import xbmc
import xbmcgui
import xbmcplugin

LIMITE = 40
GROUPES = [("dv-fel",), ("dv-mel",), ("dv-p8", "dv-p5"), ("atmos", "dtsx")]
PROPS = ["title", "year", "plot", "art", "rating", "genre", "file", "uniqueid", "streamdetails", "tag", "runtime", "playcount",
         "dateadded", "mpaa", "tagline"]
DV = {"dv-fel": "Dolby Vision FEL", "dv-mel": "Dolby Vision MEL", "dv-p8": "Dolby Vision", "dv-p5": "Dolby Vision"}


def rpc(methode, params):
    r = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params})))
    return r.get("result", {}) or {}


def ligne_qualite(m):
    """« 4K · Dolby Vision FEL · TrueHD Atmos 7.1 » : étiquettes d'abord (FEL, MEL, Atmos, DTS:X), infolabels natifs ensuite."""
    tags = set(m.get("tag") or [])
    sd = m.get("streamdetails") or {}
    v = (sd.get("video") or [{}])[0] if sd.get("video") else {}
    morceaux = []
    w = int(v.get("width") or 0)
    if w >= 3200:
        morceaux.append("4K")
    elif w >= 1800:
        morceaux.append("1080p")
    dv = next((DV[t] for t in ("dv-fel", "dv-mel", "dv-p8", "dv-p5") if t in tags), "")
    if dv:
        morceaux.append(dv)
    elif (v.get("hdrtype") or "") == "dolbyvision":
        morceaux.append("Dolby Vision")
    elif (v.get("hdrtype") or "") in ("hdr10", "hdr10plus"):
        morceaux.append("HDR10+" if v.get("hdrtype") == "hdr10plus" else "HDR10")
    audios = sd.get("audio") or []
    meilleur, rang_max = None, -1
    for x in audios:                                  # noms de codec de Kodi : « truehd atmos », « eac3 atmos », « dts-hd ma », « dtshd_ma »…
        c = (x.get("codec") or "").lower()
        nom, rang = _audio(c, tags)
        if nom and (rang, int(x.get("channels") or 0)) > (rang_max, int((meilleur or {}).get("channels") or 0)):
            meilleur, rang_max, meilleur_nom = x, rang, nom
    if meilleur is not None:
        canaux = {8: "7.1", 7: "6.1", 6: "5.1", 2: "2.0"}.get(int(meilleur.get("channels") or 0), "")
        morceaux.append((meilleur_nom + " " + canaux).strip())
    return " · ".join(morceaux)


def _audio(c, tags):
    """-> (nom affiché, rang) ; rang : TrueHD Atmos > DTS:X > TrueHD > DTS-HD MA > E-AC3 Atmos > E-AC3 > DTS > AC3 (SPEC § 3.3)."""
    if c.startswith("truehd"):
        return ("TrueHD Atmos", 9) if ("atmos" in c or "atmos" in tags) else ("TrueHD", 7)
    if c.startswith("dts"):
        if "x" in c.replace("dts-hd", "").replace("dtshd", "") or ("dtsx" in tags and ("ma" in c or "hd" in c)):
            return "DTS:X", 8
        if "ma" in c or "hd" in c:
            return "DTS-HD MA", 6
        return "DTS", 3
    if c.startswith("eac3"):
        return ("Dolby Atmos", 5) if "atmos" in c else ("Dolby Digital+", 4)
    if c.startswith("ac3"):
        return "Dolby Digital", 2
    if c in ("flac", "pcm", "lpcm", "pcm_s24le", "pcm_s16le"):
        return c.upper().replace("PCM_S24LE", "PCM").replace("PCM_S16LE", "PCM"), 6
    return (c.upper(), 1) if c else ("", -1)


def _films():
    vus, sortie = set(), []
    for groupe in GROUPES:
        filtre = {"or": [{"field": "tag", "operator": "is", "value": t} for t in groupe]} if len(groupe) > 1 else \
            {"field": "tag", "operator": "is", "value": groupe[0]}
        films = rpc("VideoLibrary.GetMovies", {"properties": PROPS, "filter": filtre,
                                               "sort": {"method": "dateadded", "order": "descending"}}).get("movies", [])
        films.sort(key=lambda m: 1 if m.get("playcount") else 0)          # stable : non vus d'abord, puis date d'ajout
        for m in films:
            if m["movieid"] not in vus:
                vus.add(m["movieid"])
                sortie.append(m)
        if len(sortie) >= LIMITE:
            break
    return sortie[:LIMITE]


def element_film(handle, m, q=None):
    """Un film de la bibliothèque en élément lisible (ligne qualité, provenance A/H) ; partagé par « exception » et « bib »."""
    q = ligne_qualite(m) if q is None else q
    li = xbmcgui.ListItem(m.get("title", ""), q, offscreen=True)
    tag = li.getVideoInfoTag()
    tag.setMediaType("movie")
    tag.setDbId(int(m["movieid"]))
    tag.setTitle(m.get("title", ""))
    tag.setPlot(m.get("plot", ""))
    tag.setTagLine(q or m.get("tagline", ""))
    if m.get("year"):
        tag.setYear(int(m["year"]))
    if m.get("rating"):
        tag.setRating(float(m["rating"]))
    if m.get("genre"):
        tag.setGenres(m["genre"])
    if m.get("mpaa"):
        tag.setMpaa(m["mpaa"])
    if m.get("runtime"):
        tag.setDuration(int(m["runtime"]))
    if m.get("playcount"):
        tag.setPlaycount(int(m["playcount"]))
    if m.get("uniqueid"):
        tag.setUniqueIDs({k: str(v) for k, v in m["uniqueid"].items() if v}, "tmdb" if m["uniqueid"].get("tmdb") else "")
    tag.setPath(m.get("file", ""))
    li.setArt({k: v for k, v in (m.get("art") or {}).items() if v})
    li.setProperty("Qualite.Ligne", q)
    tags = set(m.get("tag") or [])
    li.setProperty("Provenance", "A" if "src-a" in tags else "H" if "src-h" in tags else "")
    li.setProperty("IsPlayable", "true")
    xbmcplugin.addDirectoryItem(handle, m.get("file", ""), li, False)


def element_serie(handle, s):
    li = xbmcgui.ListItem(s.get("title") or s.get("label", ""), offscreen=True)
    tag = li.getVideoInfoTag()
    tag.setMediaType("tvshow")
    tag.setDbId(int(s["tvshowid"]))
    tag.setTitle(s.get("title") or s.get("label", ""))
    tag.setPlot(s.get("plot", ""))
    if s.get("year"):
        tag.setYear(int(s["year"]))
    if s.get("rating"):
        tag.setRating(float(s["rating"]))
    if s.get("genre"):
        tag.setGenres(s["genre"])
    art = {k: v for k, v in (s.get("art") or {}).items() if v}
    art.setdefault("icon", art.get("poster", "DefaultTVShows.png"))
    li.setArt(art)
    tags = set(s.get("tag") or [])
    li.setProperty("Provenance", "A·H" if {"src-a", "src-h"} <= tags else "A" if "src-a" in tags else "H" if "src-h" in tags else "")
    xbmcplugin.addDirectoryItem(handle, "videodb://tvshows/titles/%d/" % int(s["tvshowid"]), li, True)


def bib(handle, chemin):
    """Rangée de la bibliothèque (liste intelligente .xsp, nœud library://…) relue par JSON-RPC local, mêmes éléments et même ordre,
    avec la pastille de provenance (les étiquettes ne sont pas chargées par les listes natives de Kodi). Lot 3, finitions 19/12."""
    try:
        r = rpc("Files.GetDirectory", {"directory": chemin, "media": "video", "properties": PROPS})
        if "files" not in r:
            xbmc.log("[plugin.video.mes.demandes] bib : réponse vide pour %s" % chemin, xbmc.LOGWARNING)
        f = r.get("files", [])
        # Files.GetDirectory ne charge pas les étiquettes : provenance par 2 requêtes légères (fiches « src-a » seulement, ≈ 80)
        a_films = {m["movieid"] for m in rpc("VideoLibrary.GetMovies", {"filter": {"field": "tag", "operator": "is", "value": "src-a"}}).get("movies", [])}
        h_films = {m["movieid"] for m in rpc("VideoLibrary.GetMovies", {"filter": {"field": "tag", "operator": "is", "value": "src-h"}}).get("movies", [])}   # M-15
        a_series = {t["tvshowid"] for t in rpc("VideoLibrary.GetTVShows", {"filter": {"field": "tag", "operator": "is", "value": "src-a"}}).get("tvshows", [])}
        h_series = {t["tvshowid"] for t in rpc("VideoLibrary.GetTVShows", {"filter": {"field": "tag", "operator": "is", "value": "src-h"}}).get("tvshows", [])}
    except Exception as e:
        xbmc.log("[plugin.video.mes.demandes] bib : %r" % (e,), xbmc.LOGERROR)
        f, a_films, h_films, a_series, h_series = [], set(), set(), set(), set()
    films = [x for x in f if x.get("type") == "movie" and x.get("id")]
    series = [x for x in f if x.get("type") == "tvshow" and x.get("id")]
    xbmcplugin.setContent(handle, "tvshows" if series and not films else "movies")
    for x in f:
        try:
            if x.get("type") == "movie" and x.get("id"):
                element_film(handle, dict(x, movieid=x["id"], tag=["src-a"] if x["id"] in a_films else ["src-h"] if x["id"] in h_films else []))   # M-15 : sans étiquette, pas de pastille
            elif x.get("type") == "tvshow" and x.get("id"):
                element_serie(handle, dict(x, tvshowid=x["id"], tag=(["src-a"] if x["id"] in a_series else []) + (["src-h"] if x["id"] in h_series else [])))
        except Exception as e:
            xbmc.log("[plugin.video.mes.demandes] bib, élément ignoré : %r" % (e,), xbmc.LOGWARNING)
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def rangee(handle):
    try:
        films = _films()
    except Exception as e:
        xbmc.log("[plugin.video.mes.demandes] vitrine : %r" % (e,), xbmc.LOGERROR)
        films = []
    xbmcplugin.setContent(handle, "movies")
    for m in films:
        try:
            element_film(handle, m)
        except Exception as e:
            xbmc.log("[plugin.video.mes.demandes] vitrine, élément ignoré : %r" % (e,), xbmc.LOGWARNING)
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
