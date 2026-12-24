# -*- coding: utf-8 -*-
"""Épisode suivant (box-episodes-20261222, version 1.3.0 de service.reperes.saut) : logique sans fenêtre, testable hors Kodi.

Constat qui a motivé ce module (kodi.log du 21/12/2026, L'Attaque des Titans S01E16 à E19) : un épisode lancé par la fiche
(bouton Lire d'Arctic Fuse 3 = TMDb Helper, « Lire avec Kodi ») remplissait la liste de lecture vidéo avec le reste de la saison
d'après TMDb (« lib.player - Playlist: Updating ») ; Up Next voyait alors une liste de lecture et se taisait (réglage
enablePlaylist faux : « Playlist integration disabled »). Résultat : aucune proposition, générique joué jusqu'au bout, puis 3 à 4 s
de résolution TMDb Helper par épisode ; pas de passage à la saison suivante ; épisodes pas encore diffusés ou absents de la
médiathèque dans la liste. Lancé depuis « Reprendre » ou la bibliothèque, Up Next proposait bien la suite (20/12 10:44).

Ce module donne à Up Next (add-on officiel, maintenu, déjà habillé par Arctic Fuse 3) la suite calculée sur la médiathèque Kodi,
par son interface documentée d'intégration (NotifyAll « upnext_data », champ play_info renvoyé au service pour lancer la suite) :
- suite = épisode n+1 de la même saison, sinon 1er épisode présent de la saison suivante (déjà vu compris : revisionnage) ;
- trou dans la saison (n+1 absent mais n+2 présent) : pas de saut par-dessus, message « S01E03 pas encore dans la médiathèque » ;
- générique connu (repère de la station, sans scène après le générique) : la fenêtre d'Up Next s'ouvre au début du générique ;
- fichier de la suite lu à l'avance (4 Mo au début, 2 Mo à la fin) 2 min 30 avant la fin : disque réveillé, lien AllDebrid ouvert ;
- pistes audio et sous-titres choisis à la main pendant l'épisode : reprises à l'épisode suivant de la même série.
Aucune requête réseau ici hors JSON-RPC local de Kodi (le message « Prochain épisode le … » passe par saut.chercher_suite)."""
import base64
import json
import os
import time

try:
    import xbmc
except ImportError:                      # banc de test
    xbmc = None

# Propriétés demandées pour les fiches envoyées à Up Next (les mêmes que son mode bibliothèque : resources/lib/api.py)
PROPRIETES = ["art", "dateadded", "episode", "file", "firstaired", "lastplayed", "playcount", "plot", "rating", "resume",
              "runtime", "season", "showtitle", "streamdetails", "title", "tvshowid", "writer"]
PISTES_PROP = "Reperes.Pistes"           # propriété de la fenêtre Accueil (partagée entre le service et RunScript)
PISTES_S = 45 * 60                       # un choix de pistes vaut pour l'épisode suivant s'il a été noté il y a moins de 45 min
PRECHAUFFE_S = 150                       # lecture anticipée du fichier suivant à 2 min 30 de la fin
PRECHAUFFE_DEBUT, PRECHAUFFE_FIN = 4 << 20, 2 << 20
DUREES_UPNEXT = ((60 * 60, "autoPlayTimeXL", 90), (40 * 60, "autoPlayTimeL", 75), (20 * 60, "autoPlayTimeM", 60),
                 (10 * 60, "autoPlayTimeS", 40), (0, "autoPlayTimeXS", 15))
TMDBH = "plugin://plugin.video.themoviedb.helper"


def log(m, niveau=None):
    if xbmc is not None:
        xbmc.log("[service.reperes.saut] %s" % m, xbmc.LOGINFO if niveau is None else niveau)


def rpc(m, p=None):
    try:
        r = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": m, "params": p or {}})))
        return r.get("result", {}) if isinstance(r, dict) else {}
    except Exception:
        return {}


def _ent(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def sxe(s, e):
    return "S%02dE%02d" % (s, e) if _ent(s) is not None and _ent(e) is not None else ""


# ---------------------------------------------------------------------------------------------------------------- choix de la suite
def prochain(episodes, courant):
    """episodes : VideoLibrary.GetEpisodes (episodeid, season, episode, file) de la série ; courant : idem pour l'épisode lu.
    -> ("ok", épisode) | ("absent", {"season", "episode"}) | ("fin", None) | ("ignorer", None).
    Règles : épisodes spéciaux (saison 0) ignorés ; fichier multi-épisodes (même fichier que l'épisode lu) sauté ; dans la saison,
    on ne saute JAMAIS par-dessus un épisode manquant ; à la saison suivante, son premier épisode présent (numérotations absolues des
    animés : pas de contrôle du numéro) ; doublon d'un même SxxEyy : celui du même dossier que l'épisode lu, sinon le premier."""
    s, e, f = _ent(courant.get("season")), _ent(courant.get("episode")), courant.get("file") or ""
    if s is None or e is None or s <= 0:
        return ("ignorer", None)
    eps = [x for x in episodes if isinstance(x, dict) and _ent(x.get("season")) is not None and _ent(x.get("episode")) is not None
           and x.get("season") > 0 and x.get("episodeid") != courant.get("episodeid")]
    meme = [x["episode"] for x in eps if f and x.get("file") == f and x["season"] == s]
    e_fin = max([e] + meme)                       # dernier numéro couvert par le fichier lu (épisode double)
    autres = [x for x in eps if not (f and x.get("file") == f)]
    dossier = os.path.dirname(f.replace("\\", "/"))

    def choisir(cands):
        cands = sorted(cands, key=lambda x: (os.path.dirname((x.get("file") or "").replace("\\", "/")) != dossier, x.get("episodeid") or 0))
        return cands[0]

    dans = [x for x in autres if x["season"] == s and x["episode"] > e_fin]
    if dans:
        n = min(x["episode"] for x in dans)
        if n != e_fin + 1:
            return ("absent", {"season": s, "episode": e_fin + 1})
        return ("ok", choisir([x for x in dans if x["episode"] == n]))
    apres = [x for x in autres if x["season"] > s]
    if not apres:
        return ("fin", None)
    sn = min(x["season"] for x in apres)
    en = min(x["episode"] for x in apres if x["season"] == sn)
    return ("ok", choisir([x for x in apres if x["season"] == sn and x["episode"] == en]))


def delai_upnext(duree, reglage):
    """Secondes avant la fin où Up Next ouvre sa fenêtre sans repère (même table que son réglage « durée personnalisée »).
    reglage(cle) -> texte du réglage d'Up Next ou "" ."""
    try:
        if (reglage("customAutoPlayTime") or "").lower() == "true":
            for seuil, cle, defaut in DUREES_UPNEXT:
                if duree > seuil:
                    return int(reglage(cle) or defaut)
        return int(reglage("autoPlaySeasonTime") or 30)
    except (TypeError, ValueError):
        return 60


def offset_generique(rep, duree):
    """Début du générique de fin (s) si le repère est utilisable pour Up Next : pas de scène après le générique, au moins 10 s avant
    la fin, dans les 6 dernières minutes. Sinon None (Up Next garde sa durée par défaut)."""
    g = (rep or {}).get("generique_fin")
    if not isinstance(g, dict) or g.get("post_generique"):
        return None
    try:
        d = float(g.get("debut"))
    except (TypeError, ValueError):
        return None
    if not duree or not (duree - 360 <= d <= duree - 10):
        return None
    return int(d)


def donnees_upnext(courant, suivant, offset=None):
    """Charge utile « upnext_data » (format de l'intégration Up Next). suivant None = veto : Up Next ne propose rien."""
    d = {"current_episode": _fiche(courant), "next_episode": _fiche(suivant) if suivant else None}
    if suivant:
        d["play_info"] = {"episodeid": suivant.get("episodeid")}
    if offset:
        d["notification_offset"] = int(offset)
    return d


def _fiche(ep):
    ep = dict(ep or {})
    ep.setdefault("art", {})
    for k in ("title", "showtitle", "plot", "firstaired"):
        ep[k] = ep.get(k) or ""
    return ep


def encoder(d):
    return base64.b64encode(json.dumps(d).encode("utf-8")).decode("ascii")


def decoder(data):
    """data d'une notification Kodi (texte JSON d'une liste contenant du base64, ou un objet JSON) -> dict, {} si illisible."""
    try:
        v = json.loads(data) if isinstance(data, str) else data
        if isinstance(v, list) and v:
            v = json.loads(base64.b64decode(v[0]).decode("utf-8"))
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def message_fin(etat, absent=None, suite=None):
    """Texte de la notification de fin quand il n'y a pas de suite à lancer. suite = réponse /api/suite (ou {})."""
    x = (suite or {}).get("suite") if isinstance((suite or {}).get("suite"), dict) else {}
    et = x.get("etat")
    if etat == "absent" and absent:
        n = sxe(absent.get("season"), absent.get("episode"))
        return "%s pas encore dans la médiathèque" % n if n else "Épisode suivant pas encore dans la médiathèque"
    if et == "pas_encore_diffuse":
        d = str(x.get("date") or "")[:10].split("-")
        if len(d) == 3 and all(p.isdigit() for p in d):
            return "Dernier épisode disponible · prochain le %s/%s/%s" % (d[2], d[1], d[0])
        return "Dernier épisode disponible · la suite n'est pas encore diffusée"
    if et == "pas_telecharge":
        n = sxe(x.get("saison"), x.get("episode"))
        return "Dernier épisode disponible · %s pas encore dans la médiathèque" % n if n else "Dernier épisode disponible"
    if et == "fin":
        return "Dernier épisode de la série"
    return "Dernier épisode disponible dans la médiathèque"


# ---------------------------------------------------------------------------------------------------------------- pistes
def _cle_audio(a):
    return ((a or {}).get("language") or "").lower()


def _cle_sous(on, s):
    return (bool(on), ((s or {}).get("language") or "").lower() if on else "", bool((s or {}).get("isforced")) if on else False)


def pistes(props):
    """Player.GetProperties (currentaudiostream, subtitleenabled, currentsubtitle) -> choix comparable."""
    a = props.get("currentaudiostream") or {}
    on = bool(props.get("subtitleenabled")) and bool(props.get("currentsubtitle"))
    s = props.get("currentsubtitle") or {}
    return {"audio": _cle_audio(a), "audio_codec": (a.get("codec") or "").lower(), "audio_canaux": a.get("channels") or 0,
            "sous": list(_cle_sous(on, s))}


def meme_choix(a, b):
    return bool(a) and bool(b) and a.get("audio") == b.get("audio") and list(a.get("sous") or []) == list(b.get("sous") or [])


def plan_pistes(voulu, props):
    """-> (index audio à poser ou None, sous-titre à poser : None = rien, "off", ou index). Langue absente : on ne touche pas."""
    act = pistes(props)
    audio = None
    if voulu.get("audio") and voulu["audio"] != act["audio"]:
        cands = [x for x in props.get("audiostreams") or [] if _cle_audio(x) == voulu["audio"]]
        if cands:
            cands.sort(key=lambda x: ((x.get("codec") or "").lower() != voulu.get("audio_codec"), x.get("channels") != voulu.get("audio_canaux"),
                                      x.get("index", 0)))
            audio = cands[0].get("index")
    sous = None
    v_on, v_lg, v_forc = (list(voulu.get("sous") or []) + [False, "", False])[:3]
    if list(voulu.get("sous") or []) != act["sous"]:
        if not v_on:
            sous = "off"
        else:
            cands = [x for x in props.get("subtitles") or [] if (x.get("language") or "").lower() == v_lg]
            exact = [x for x in cands if bool(x.get("isforced")) == bool(v_forc)]
            c = (exact or cands)
            if c:
                sous = c[0].get("index")
    return audio, sous


# ---------------------------------------------------------------------------------------------------------------- Kodi (JSON-RPC local)
def _joueur():
    act = rpc("Player.GetActivePlayers")
    return next((p.get("playerid") for p in act if isinstance(p, dict) and p.get("type") == "video"), None) if isinstance(act, list) else None


def liste_video():
    """-> {"position", "taille", "suivants", "tmdbh_suivants"} de la liste de lecture vidéo pour la lecture en cours (position -1 : la vidéo
    n'a pas été lancée depuis une liste)."""
    r = {"position": -1, "taille": 0, "suivants": 0, "tmdbh_suivants": 0, "items": []}
    pid = _joueur()
    if pid is None:
        return r
    pos = rpc("Player.GetProperties", {"playerid": pid, "properties": ["position", "playlistid"]})
    p, lid = pos.get("position"), pos.get("playlistid")
    items = rpc("Playlist.GetItems", {"playlistid": lid if isinstance(lid, int) and lid >= 0 else 1, "properties": ["file"]}).get("items") or []
    r.update(position=p if isinstance(p, int) else -1, taille=len(items), items=items, playlistid=lid if isinstance(lid, int) and lid >= 0 else 1)
    if isinstance(p, int) and p == -1 and len(items) > 1 and all(str(x.get("file") or "").startswith(TMDBH) for x in items[1:]):
        # lancement par la fiche : TMDb Helper résout l'élément 0 (l'épisode lu) hors liste et met le reste de la saison derrière
        r.update(position=0, suivants=len(items) - 1, tmdbh_suivants=len(items) - 1)
        return r
    if isinstance(p, int) and 0 <= p < len(items) - 1:
        apres = items[p + 1:]
        r["suivants"] = len(apres)
        if all(str(x.get("file") or "").startswith(TMDBH) for x in apres):
            r["tmdbh_suivants"] = len(apres)
    return r


def retirer_suivants(liste):
    """Retire de la liste de lecture les éléments APRÈS celui qui est lu (jamais l'élément en cours), en partant de la fin."""
    for i in range(liste["taille"] - 1, liste["position"], -1):
        rpc("Playlist.Remove", {"playlistid": liste.get("playlistid", 1), "position": i})


def details(episodeid):
    return rpc("VideoLibrary.GetEpisodeDetails", {"episodeid": episodeid, "properties": PROPRIETES}).get("episodedetails") or None


def tmdbh_episode(adresse):
    """plugin://plugin.video.themoviedb.helper/?info=play&tmdb_type=tv&tmdb_id=X&season=S&episode=E -> (X, S, E) ou None."""
    from urllib.parse import urlsplit, parse_qs
    if not str(adresse or "").startswith(TMDBH):
        return None
    q = {k: v[0] for k, v in parse_qs(urlsplit(adresse).query).items()}
    if q.get("info") != "play" or q.get("tmdb_type") != "tv":
        return None
    x, sa, ep = (int(q[k]) if str(q.get(k, "")).isdigit() else None for k in ("tmdb_id", "season", "episode"))
    return (x, sa, ep) if x and sa is not None and ep is not None else None


def item_episode(item, fichier):
    """True si la lecture est un épisode : épisode de Kodi, ou épisode lancé par la fiche (TMDb Helper) que Kodi présente comme
    « unknown » avec l'adresse plugin://."""
    return item.get("type") == "episode" or bool(tmdbh_episode(item.get("file")) or tmdbh_episode(fichier))


def _par_tmdb(t):
    x, sa, ep = t
    shows = rpc("VideoLibrary.GetTVShows", {"properties": ["uniqueid"]}).get("tvshows") or []
    tv = next((sh.get("tvshowid") for sh in shows if str((sh.get("uniqueid") or {}).get("tmdb") or "") == str(x)), None)
    if not tv:
        return None, None
    e = rpc("VideoLibrary.GetEpisodes", {"tvshowid": tv, "season": sa, "properties": ["season", "episode"]}).get("episodes") or []
    e = [y for y in e if y.get("season") == sa and y.get("episode") == ep]
    return (e[0].get("episodeid"), tv) if e else (None, tv)


def episode_courant(item, fichier):
    """-> (fiche de l'épisode lu, épisodes de la série) d'après la médiathèque, ou (None, []). Lecture résolue par TMDb Helper sans
    identifiant de bibliothèque : recherche par nom de fichier."""
    eid, tvid = _ent(item.get("id")), _ent(item.get("tvshowid"))
    t = tmdbh_episode(item.get("file")) or tmdbh_episode(fichier)
    if (not eid or eid <= 0) and t:
        eid, tvid = _par_tmdb(t)
        if not eid:
            return None, []
    if not eid or eid <= 0 or not tvid or tvid <= 0:
        nom = os.path.basename((fichier or "").split("?")[0])
        if not nom:
            return None, []
        e = rpc("VideoLibrary.GetEpisodes", {"filter": {"field": "filename", "operator": "is", "value": nom},
                                              "properties": ["tvshowid", "file"], "limits": {"end": 5}}).get("episodes") or []
        e = [x for x in e if x.get("file") == fichier] or e
        if not e:
            return None, []
        eid, tvid = e[0].get("episodeid"), e[0].get("tvshowid")
    cur = details(eid)
    if not cur:
        return None, []
    tvid = cur.get("tvshowid") or tvid
    eps = rpc("VideoLibrary.GetEpisodes", {"tvshowid": tvid, "properties": ["season", "episode", "file"]}).get("episodes") or []
    return cur, eps


def envoyer_upnext(d):
    rpc("JSONRPC.NotifyAll", {"sender": "service.reperes.saut.SIGNAL", "message": "upnext_data", "data": [encoder(d)]})


def reglage_upnext(cle):
    try:
        import xbmcaddon
        return xbmcaddon.Addon("service.upnext").getSetting(cle)
    except Exception:
        return ""


def prechauffer(chemin):
    """Lit 4 Mo au début et 2 Mo à la fin du fichier suivant (SMB) : disque réveillé, lien AllDebrid ouvert par la station. Rien n'est gardé."""
    if not chemin or chemin.startswith(("plugin://", "http")):
        return
    t0 = time.time()
    try:
        import xbmcvfs
        f = xbmcvfs.File(chemin)
        try:
            taille = f.size()
            f.readBytes(PRECHAUFFE_DEBUT)
            if taille > PRECHAUFFE_DEBUT + PRECHAUFFE_FIN:
                f.seek(taille - PRECHAUFFE_FIN, 0)
                f.readBytes(PRECHAUFFE_FIN)
        finally:
            f.close()
        log("épisode suivant lu à l'avance en %.1f s (%s)" % (time.time() - t0, os.path.basename(chemin)))
    except Exception as e:
        log("lecture anticipée impossible (%s) : %r" % (os.path.basename(chemin), e))


def props_pistes():
    pid = _joueur()
    if pid is None:
        return {}
    return rpc("Player.GetProperties", {"playerid": pid, "properties": ["currentaudiostream", "audiostreams", "subtitleenabled",
                                                                       "currentsubtitle", "subtitles"]}) or {}


def _fen():
    import xbmcgui
    return xbmcgui.Window(10000)


def _lire_prop(nom):
    try:
        v = json.loads(_fen().getProperty(nom) or "{}")
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def pistes_debut(cur, encore):
    """4 s après le début (Language Preference Manager a choisi) : note ce choix automatique, puis pose le choix manuel de l'épisode
    précédent de la même série s'il existe (moins de 45 min). encore() -> False si la lecture a changé."""
    for _ in range(8):
        time.sleep(0.5)
        if not encore():
            return
    props = props_pistes()
    if not props:
        return
    tvid = cur.get("tvshowid")
    _fen().setProperty(PISTES_PROP + "Auto", json.dumps({"episodeid": cur.get("episodeid"), "tvshowid": tvid, "choix": pistes(props)}))
    v = _lire_prop(PISTES_PROP)
    if v.get("tvshowid") != tvid or time.time() - float(v.get("t") or 0) > PISTES_S or not v.get("choix"):
        return
    audio, sous = plan_pistes(v["choix"], props)
    pid = _joueur()
    if pid is None or not encore():
        return
    if audio is not None:
        rpc("Player.SetAudioStream", {"playerid": pid, "stream": audio})
    if sous == "off":
        rpc("Player.SetSubtitle", {"playerid": pid, "subtitle": "off"})
    elif sous is not None:
        rpc("Player.SetSubtitle", {"playerid": pid, "subtitle": sous, "enable": True})
    if audio is not None or sous is not None:
        so = list(v["choix"].get("sous") or []) + [False, "", False]
        log("pistes de l'épisode précédent reprises (audio %s, sous-titres %s)" % (v["choix"].get("audio") or "-",
                                                                                     (so[1] or "?") + (" forcés" if so[2] else "") if so[0] else "coupés"))


def noter_choix_avant_suite():
    """Juste avant de lancer la suite : si les pistes en cours diffèrent du choix automatique noté au début (choix manuel), elles valent
    pour l'épisode suivant de la même série ; sinon le choix automatique reprend la main."""
    auto = _lire_prop(PISTES_PROP + "Auto")
    props = props_pistes()
    if not auto or not props:
        return
    act = pistes(props)
    if meme_choix(act, auto.get("choix")):
        _fen().clearProperty(PISTES_PROP)
    else:
        _fen().setProperty(PISTES_PROP, json.dumps({"tvshowid": auto.get("tvshowid"), "t": time.time(), "choix": act}))


def upnext_reconnait(cur):
    """True si Up Next (mode bibliothèque) retrouvera lui-même l'épisode lu : identifiant de série du lecteur, sinon titre de série
    identique à celui de la médiathèque (sa recherche showtitle_to_id compare le libellé exact)."""
    pid = _joueur()
    if pid is None:
        return False
    it = rpc("Player.GetItem", {"playerid": pid, "properties": ["tvshowid", "showtitle"]}).get("item") or {}
    if it.get("type") != "episode":
        return False
    tv = _ent(it.get("tvshowid"))
    if tv and tv > 0:
        return tv == cur.get("tvshowid")
    titre = it.get("showtitle") or ""
    shows = rpc("VideoLibrary.GetTVShows", {"filter": {"field": "title", "operator": "is", "value": titre}}).get("tvshows") or [] if titre else []
    return any(t.get("label") == titre and t.get("tvshowid") == cur.get("tvshowid") for t in shows)
