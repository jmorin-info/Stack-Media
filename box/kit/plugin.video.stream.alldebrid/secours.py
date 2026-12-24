# -*- coding: utf-8 -*-
"""MODE SECOURS (PC éteint, 20/12/2026) de plugin.video.stream.alldebrid : la box lit seule les fichiers « A » (AllDebrid) de la médiathèque.

Principe : un index « fiche Kodi -> magnet / fichier AllDebrid » (construit par la station, scripts/secours-index.py) est TIRÉ par la box quand le PC
est allumé (service.py, toutes les heures, GET /secours/index du service media-stream, ETag). PC éteint, l'add-on débride le lien du fichier
(API officielle AllDebrid v4 : link/unlock ; magnet/files seulement si le lien est périmé) et lance la lecture directe en HTTPS : aucun transcodage,
Dolby Vision, TrueHD / Atmos et changement de fréquence intacts.

Sécurité : la clé AllDebrid est dans un fichier 600 (special://masterprofile/addon_data/<id>/secours.cle), jamais dans le kit, ni dans git, ni dans les
journaux (on ne journalise ni la clé, ni une URL débridée). Aucune écriture dans le compte AllDebrid (ni ajout ni suppression de magnet) : lecture
(magnet/files) et link/unlock seulement, au plus ~3 appels par lecture, 3 appels/s au plus.
Aucune autre donnée sensible sur la box. Aucun passkey de tracker.
"""
import json
import os
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import xbmc
import xbmcgui
import xbmcplugin
import xbmcvfs

from lib import FENETRE, ICONE, ID, NOM, S, Echec, log, norm, notifier, rpc

AGENT = "decypharr"                       # identifiant d'application demandé par l'API AllDebrid (le même que Decypharr)
HOTE_DEFAUT = "10.0.0.10"
PROP_ETAT = "stream.alldebrid.secours.pc"        # « horodatage|1 (PC joignable) ou 0 »
PROP_TEST = "stream.alldebrid.secours.test"      # « horodatage|adresse » : PC simulé injoignable (essais), expire seul au bout de 30 min
PROP_ACTIF = "secours.actif"                     # lue par le skin (patch SECOURS) : « 1 » seulement quand le PC est injoignable
PROP_LECTURE = "stream.alldebrid.secours.lecture"  # lecture secours en cours (JSON), lue par le service pour la reprise et l'état vu
PROP_APPEL = "stream.alldebrid.secours.appel"    # horodatage du dernier appel AllDebrid (espacement)
TTL_PC = 45                                      # secondes de mémoire du test « PC joignable ? »
DOSSIER = xbmcvfs.translatePath("special://masterprofile/addon_data/%s/" % ID)   # partagé par tous les profils (home, enfants)
F_CLE = os.path.join(DOSSIER, "secours.cle")
F_INDEX = os.path.join(DOSSIER, "secours-index.json")
F_ETAG = os.path.join(DOSSIER, "secours-index.etag")
MIN_REPRISE = 8                                  # secondes : en dessous, pas de point de reprise
GENRES_ENFANTS = {"animation", "family", "famille", "familial", "kids", "children"}
SANS_CLASSEMENT = ("r", "nc-17", "rated 16", "rated 18", "tv-ma", "tv-14", "fr-18", "fr-16", "16", "rated tv-ma")   # mêmes listes que le profil Enfants


# ---------------------------------------------------------------- PC joignable ?
def hote():
    """Adresse testée : essai temporaire (action secours_test), réglage « secours_hote », sinon la station."""
    t = FENETRE.getProperty(PROP_TEST)
    if t:
        try:
            quand, adr = t.split("|", 1)
            if time.time() - float(quand) < 1800:
                return adr
        except ValueError:
            pass
        FENETRE.clearProperty(PROP_TEST)
    return S("secours_hote") or HOTE_DEFAUT


def _sonde(adr):
    """Test TCP 445 (Samba) puis 8481 (media-stream) : 0,9 s au plus chacun ; ≤ 1,8 s quand le PC est éteint ou l'adresse inaccessible."""
    for port in (445, 8481):
        try:
            socket.create_connection((adr, port), 0.9).close()
            return True
        except OSError:
            continue
    return False


def pc_joignable(forcer=False):
    """Résultat mis en cache 45 s (propriété de la fenêtre Home, partagée par le service et les appels du plugin)."""
    adr = hote()
    if not forcer:
        c = FENETRE.getProperty(PROP_ETAT)
        try:
            quand, ok, a = c.split("|", 2)
            if a == adr and time.time() - float(quand) < TTL_PC:
                return ok == "1"
        except ValueError:
            pass
    ok = _sonde(adr)
    FENETRE.setProperty(PROP_ETAT, "%d|%d|%s" % (time.time(), 1 if ok else 0, adr))
    FENETRE.setProperty(PROP_ACTIF, "" if ok else "1")
    return ok


def actif():
    """Réglage « secours_actif » (par défaut oui) : désactivé, l'add-on se comporte exactement comme avant 1.3.0."""
    return S("secours_actif") != "false"


def fiche_par_fichier(chemin):
    """Chemin d'un fichier de la bibliothèque -> (type, dbid) ou None."""
    filtre = {"field": "filename", "operator": "is", "value": chemin.replace("\\", "/").rstrip("/").split("/")[-1]}
    for m in (rpc("VideoLibrary.GetMovies", filter=filtre, properties=["file"]) or {}).get("movies", []):
        if m.get("file") == chemin:
            return "movie", m["movieid"]
    for e in (rpc("VideoLibrary.GetEpisodes", filter=filtre, properties=["file"]) or {}).get("episodes", []):
        if e.get("file") == chemin:
            return "episode", e["episodeid"]
    return None


def pc_injoignable(forcer=False):
    return not pc_joignable(forcer)


def en_chemin_pc(chemin):
    return chemin.startswith("smb://")


# ---------------------------------------------------------------- clé et API AllDebrid (lecture seule + link/unlock)
def cle():
    try:
        with open(F_CLE, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def ad(chemin, donnees=None, delai=15):
    """Appel AllDebrid (POST, Bearer, agent). -> data ; Echec sinon. Jamais de journal de la clé ni des URL."""
    k = cle()
    if not k:
        raise Echec("Clé AllDebrid absente de la box (mode secours non installé)", 401)
    attente = 0.35 - (time.time() - float(FENETRE.getProperty(PROP_APPEL) or 0))
    if attente > 0:
        xbmc.sleep(int(attente * 1000))
    FENETRE.setProperty(PROP_APPEL, str(time.time()))
    d = urllib.parse.urlencode(dict(donnees or {}, agent=AGENT), doseq=True).encode()
    req = urllib.request.Request("https://api.alldebrid.com" + chemin, data=d, headers={"Authorization": "Bearer " + k})
    for essai in (0, 1):
        try:
            with urllib.request.urlopen(req, timeout=delai) as r:
                j = json.loads(r.read().decode("utf-8", "replace"))
            break
        except urllib.error.HTTPError as e:
            if e.code == 429 and essai == 0:            # limite d'appels : une seule nouvelle tentative après 2 s
                xbmc.sleep(2000)
                continue
            raise Echec("AllDebrid : HTTP %s" % e.code, e.code)
        except Exception as ex:
            log("AllDebrid injoignable : %s" % type(ex).__name__, xbmc.LOGWARNING)
            raise Echec("AllDebrid injoignable (Internet ?)", -1)
    if j.get("status") != "success":
        code = (j.get("error") or {}).get("code") or "réponse inattendue"
        raise Echec(code, 0)
    return j.get("data") or {}


def message_erreur(code):
    if code.startswith("AUTH_"):
        return "Clé AllDebrid refusée (%s)" % code
    if code in ("LINK_DOWN", "LINK_HOST_UNAVAILABLE", "MAGNET_INVALID_ID", "MAGNET_INVALID_URI"):
        return "Ce fichier n'est plus dans le compte AllDebrid. Allume le PC."
    if code in ("PREMIUM_REQUIRED", "FREE_TRIAL_LIMIT_REACHED", "USER_NOT_PREMIUM", "LINK_NOT_PREMIUM"):
        return "Abonnement AllDebrid expiré ou limité"
    return code


def _aplatir(noeuds, chemin=""):
    for n in noeuds or []:
        if "e" in n:
            yield from _aplatir(n["e"], chemin + n.get("n", "") + "/")
        else:
            yield {"nom": n.get("n", ""), "taille": n.get("s") or 0, "lien": n.get("l")}


def debrider(e):
    """Entrée d'index -> (url directe, nom de fichier). Lien périmé : un seul rafraîchissement par magnet/files (lecture)."""
    try:
        u = ad("/v4/link/unlock", {"link": e["l"]})
    except Echec as ex:
        if ex.code != 0 or ex.args[0] not in ("LINK_DOWN", "LINK_HOST_UNAVAILABLE", "LINK_ERROR", "LINK_TEMPORARY_UNAVAILABLE"):
            raise
        log("lien périmé (%s) : rafraîchissement du magnet" % ex.args[0])
        ms = ad("/v4/magnet/files", {"id[]": [e["mid"]]}).get("magnets") or []
        fs = [f for m in ms if not m.get("error") for f in _aplatir(m.get("files"))]
        f = next((x for x in fs if x["nom"] == e["f"] and x.get("lien")), None) or next((x for x in fs if x["taille"] == e.get("sz") and x.get("lien")), None)
        if not f:
            raise Echec("LINK_DOWN", 0)
        u = ad("/v4/link/unlock", {"link": f["lien"]})
    if not u.get("link") or u.get("delayed"):
        raise Echec("Lien AllDebrid indisponible pour l'instant", 0)
    return u["link"], u.get("filename") or e["f"]


# ---------------------------------------------------------------- index
def charger_index():
    try:
        with open(F_INDEX, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def par_chemin(idx):
    return {e["k"]: e for e in (idx or {}).get("biblio", [])}


def synchroniser(force=False):
    """Tire l'index de la station (PC allumé), écriture atomique. -> « jour », « neuf », « absent » (service muet) ou « erreur ». Jamais d'exception."""
    base, jeton = S("serveur_url").rstrip("/"), S("jeton")
    if not base or not jeton:
        return "erreur"
    entetes = {"Authorization": "Bearer " + jeton}
    try:
        etag = open(F_ETAG, encoding="utf-8").read().strip() if (not force and os.path.exists(F_INDEX)) else ""
    except OSError:
        etag = ""
    if etag:
        entetes["If-None-Match"] = etag
    try:
        with urllib.request.urlopen(urllib.request.Request(base + "/secours/index", headers=entetes), timeout=15) as r:
            corps, nouvel = r.read(), r.headers.get("ETag") or ""
        json.loads(corps.decode("utf-8"))                      # refus d'un contenu illisible : l'ancien index reste
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return "jour"
        log("index : HTTP %s" % e.code, xbmc.LOGWARNING)
        return "absent" if e.code == 404 else "erreur"
    except Exception as ex:
        log("index : %s" % type(ex).__name__, xbmc.LOGWARNING)
        return "erreur"
    os.makedirs(DOSSIER, mode=0o700, exist_ok=True)
    for chemin, contenu in ((F_INDEX, corps), (F_ETAG, nouvel.encode())):
        tmp = chemin + ".tmp"
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
            f.write(contenu)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, chemin)
    log("index de secours mis à jour (%d Ko)" % (len(corps) // 1024))
    return "neuf"


# ---------------------------------------------------------------- bibliothèque Kodi (lecture seule) et profil Enfants
def profil_enfants():
    return (xbmc.getInfoLabel("System.ProfileName") or "").strip().lower() in ("enfants", "enfant", "kids")


def ok_enfants(genres, mpaa):
    g = {norm(x) for x in (genres or [])}
    if not g & GENRES_ENFANTS:
        return False
    return (mpaa or "").strip().lower() not in SANS_CLASSEMENT


def fiche(type_, dbid):
    """Détails d'une fiche de la bibliothèque -> dict ou None."""
    if type_ == "movie":
        d = (rpc("VideoLibrary.GetMovieDetails", movieid=int(dbid), properties=["file", "title", "year", "genre", "mpaa", "resume", "playcount", "art", "plot", "runtime"]) or {}).get("moviedetails")
    else:
        d = (rpc("VideoLibrary.GetEpisodeDetails", episodeid=int(dbid), properties=["file", "title", "showtitle", "season", "episode", "resume", "playcount", "art", "plot", "tvshowid"]) or {}).get("episodedetails")
        if d:
            sh = (rpc("VideoLibrary.GetTVShowDetails", tvshowid=d["tvshowid"], properties=["genre", "mpaa", "year"]) or {}).get("tvshowdetails") or {}
            d["genre"], d["mpaa"], d["year"] = sh.get("genre"), sh.get("mpaa"), sh.get("year")
    return d


def noter_etat(type_, dbid, position, total, vu, pc0):
    """Point de reprise et état vu enregistrés sur la fiche de la bibliothèque (le service les écrit à l'arrêt)."""
    p = {"resume": {"position": 0.0 if vu else float(position), "total": float(total)}}
    if vu:
        p["playcount"] = int(pc0) + 1
    p["lastplayed"] = time.strftime("%Y-%m-%d %H:%M:%S")
    if type_ == "movie":
        rpc("VideoLibrary.SetMovieDetails", movieid=int(dbid), **p)
    else:
        rpc("VideoLibrary.SetEpisodeDetails", episodeid=int(dbid), **p)


# ---------------------------------------------------------------- lecture
def dialogue(titre, texte):
    xbmcgui.Dialog().ok(titre, texte)


def message_disque(titre):
    dialogue("PC éteint", "« %s » est sur les disques du PC.\n\nAllume le PC pour le regarder." % titre)


def hms(s):
    s = int(s)
    return "%d:%02d:%02d" % (s // 3600, s % 3600 // 60, s % 60) if s >= 3600 else "%d:%02d" % (s // 60, s % 60)


def choisir_depart(f):
    """Reprise : propose « Reprendre à … » / « Depuis le début » (comme Kodi pour un fichier de la bibliothèque). -> secondes, ou None si annulé."""
    pos = float(((f or {}).get("resume") or {}).get("position") or 0)
    if pos < MIN_REPRISE:
        return 0.0
    i = xbmcgui.Dialog().contextmenu(["Reprendre à %s" % hms(pos), "Lire depuis le début"])
    return None if i < 0 else (pos if i == 0 else 0.0)


def lire_entree(e, f=None, type_="movie", dbid=None, depart=0.0, handle=-1, titre=""):
    """Débride et lance la lecture directe (HTTPS). f : fiche Kodi (art, plot…) si connue. -> True si lancée."""
    t0 = time.time()
    dp = xbmcgui.DialogProgress()
    dp.create(NOM, "Mode secours : lecture directe depuis AllDebrid\n" + (titre or e.get("titre", "")))
    try:
        url, nom = debrider(e)
    except Echec as ex:
        dp.close()
        msg = message_erreur(str(ex))
        log("secours : débridage refusé (%s)" % str(ex)[:60], xbmc.LOGWARNING)
        notifier(msg, 8000, True)
        if handle >= 0:
            xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem())
        return False
    dp.close()
    titre = titre or (f or {}).get("title") or e.get("titre") or nom
    li = xbmcgui.ListItem(label=titre, path=url)
    tag = li.getVideoInfoTag()
    tag.setTitle(titre)
    tag.setMediaType("movie" if type_ == "movie" else "episode")
    if type_ == "movie":
        if e.get("annee"):
            tag.setYear(int(e["annee"]))
    else:
        tag.setTvShowTitle((f or {}).get("showtitle") or e.get("titre") or "")
        tag.setSeason(int((f or {}).get("season") or e.get("s") or 0))
        tag.setEpisode(int((f or {}).get("episode") or e.get("e") or 0))
    if dbid:
        tag.setDbId(int(dbid))
    if e.get("tmdb"):
        tag.setUniqueIDs({"tmdb": str(e["tmdb"])}, "tmdb")
    if (f or {}).get("plot"):
        tag.setPlot(f["plot"])
    if (f or {}).get("art"):
        li.setArt({k: v for k, v in f["art"].items() if k in ("poster", "thumb", "fanart", "clearlogo", "landscape", "banner")})
    li.setProperty("IsPlayable", "true")
    li.setContentLookup(False)
    ext = nom.rsplit(".", 1)[-1].lower()
    li.setMimeType({"mkv": "video/x-matroska", "mp4": "video/mp4", "avi": "video/x-msvideo", "m4v": "video/mp4", "ts": "video/mp2t",
                    "mov": "video/quicktime", "webm": "video/webm"}.get(ext, "video/x-matroska"))
    if depart:
        li.setProperty("StartOffset", str(int(depart)))
    if dbid:
        FENETRE.setProperty(PROP_LECTURE, json.dumps({"type": type_, "dbid": int(dbid), "pc0": int((f or {}).get("playcount") or 0), "t": time.time()}))
    else:
        FENETRE.clearProperty(PROP_LECTURE)
    FENETRE.setProperty("stream.alldebrid.encours", str(time.time()))
    log("secours : lecture directe lancée (%s, %d ms avant la lecture, hôte %s)" % (e.get("src", "?"), (time.time() - t0) * 1000, urllib.parse.urlsplit(url).netloc))
    try:
        if handle >= 0:
            xbmcplugin.setResolvedUrl(handle, True, li)
        else:
            xbmc.Player().play(url, li)
    finally:
        threading.Timer(8, lambda: FENETRE.clearProperty("stream.alldebrid.encours")).start()
    return True


def lire_fiche(type_, dbid, handle=-1):
    """Appelé par le bouton Lecture de la fiche (skin) ou par le service (échec d'ouverture d'un fichier du PC) : le fichier est une fiche de la bibliothèque."""
    type_ = "movie" if type_ == "movie" else "episode"
    f = fiche(type_, dbid)
    if not f:
        notifier("Fiche introuvable dans la bibliothèque", 5000, True)
        return False
    titre = f.get("title") or ""
    chemin = f.get("file") or ""
    if profil_enfants() and not ok_enfants(f.get("genre"), f.get("mpaa")):
        dialogue(NOM, "Ce titre n'est pas disponible dans le profil Enfants.")
        return False
    if not en_chemin_pc(chemin) or pc_joignable(True):       # disque de la box, ou PC revenu : lecture normale
        xbmc.executebuiltin('PlayMedia("%s")' % chemin.replace('"', ""))
        return True
    idx = charger_index()
    e = par_chemin(idx).get(chemin)
    if not idx:
        dialogue("PC éteint", "Le mode secours n'a pas encore reçu la liste des titres AllDebrid (elle se télécharge quand le PC est allumé).\n\nAllume le PC.")
        return False
    if not e:
        message_disque(titre)                                  # titre « H » : sur disque, pas dans AllDebrid
        return False
    depart = choisir_depart(f)
    if depart is None:
        return False
    return lire_entree(e, f, type_, dbid, depart, handle, titre)


# ---------------------------------------------------------------- hub « Mode secours »
def url(**p):
    return "plugin://%s/?%s" % (ID, urllib.parse.urlencode(p))


def _art(f):
    return {k: v for k, v in ((f or {}).get("art") or {}).items() if k in ("poster", "thumb", "fanart", "clearlogo", "landscape", "banner", "keyart")}


def _entete(handle, idx):
    pc = pc_joignable()
    if pc:
        txt = "PC allumé : lecture directe depuis AllDebrid (mode secours)"
    else:
        txt = "PC éteint : seuls les titres en streaming sont disponibles"
    li = xbmcgui.ListItem(label="[COLOR gold]%s[/COLOR]" % txt)
    li.setArt({"icon": ICONE, "thumb": ICONE})
    li.getVideoInfoTag().setPlot(txt + "\nFilms et séries déjà dans ton compte AllDebrid, lus directement par la box. Les nouveaux titres et les titres sur disque demandent le PC.")
    xbmcplugin.addDirectoryItem(handle, url(action="secours_etat"), li, False)


def hub(handle, p):
    vue, serie, saison, titre_serie = p.get("vue", ""), p.get("serie", ""), p.get("saison", ""), p.get("t", "")
    idx = charger_index()
    enf = profil_enfants()
    bib = (idx or {}).get("biblio", [])
    if vue == "" or not idx:
        _entete(handle, idx)
        if not idx:
            li = xbmcgui.ListItem(label="Aucune liste reçue : allume le PC une fois pour la télécharger")
            xbmcplugin.addDirectoryItem(handle, url(action="secours_etat"), li, False)
        else:
            nf = sum(1 for e in bib if e["t"] == "movie")
            ns = len({(e.get("tvdb"), e["titre"]) for e in bib if e["t"] == "episode"})
            for lib, v, n in (("Films", "films", nf), ("Séries", "series", ns), ("Autres titres du compte AllDebrid", "autres", len(idx.get("autres", [])))):
                if v == "autres" and enf:
                    continue
                if n:
                    li = xbmcgui.ListItem(label="%s  [COLOR grey](%d)[/COLOR]" % (lib, n))
                    li.setArt({"icon": "DefaultMovies.png" if v == "films" else "DefaultTVShows.png"})
                    xbmcplugin.addDirectoryItem(handle, url(action="secours", vue=v), li, True)
        return xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
    if vue == "films":
        xbmcplugin.setContent(handle, "movies")
        lib = {m["file"]: m for m in (rpc("VideoLibrary.GetMovies", properties=["file", "title", "year", "genre", "mpaa", "art", "plot", "resume", "playcount", "runtime"]) or {}).get("movies", [])}
        lignes = []
        for e in bib:
            if e["t"] != "movie":
                continue
            f = lib.get(e["k"])
            if enf and not (f and ok_enfants(f.get("genre"), f.get("mpaa"))):
                continue
            lignes.append((norm((f or {}).get("title") or e["titre"]), e, f))
        for _, e, f in sorted(lignes, key=lambda x: x[0]):
            titre = (f or {}).get("title") or e["titre"]
            annee = (f or {}).get("year") or e.get("annee") or 0
            li = xbmcgui.ListItem(label="%s (%s)" % (titre, annee) if annee else titre)
            tag = li.getVideoInfoTag()
            tag.setMediaType("movie"); tag.setTitle(titre)
            if annee:
                tag.setYear(int(annee))
            if f:
                tag.setPlot(f.get("plot") or ""); tag.setPlaycount(int(f.get("playcount") or 0))
                r = f.get("resume") or {}
                if r.get("position"):
                    tag.setResumePoint(float(r["position"]), float(r.get("total") or 0))
                li.setArt(_art(f))
            li.setProperty("IsPlayable", "true")
            xbmcplugin.addDirectoryItem(handle, url(action="secours_lire", k=e["k"]), li, False)
        return xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
    if vue == "series":
        xbmcplugin.setContent(handle, "tvshows")
        shows = {}
        for e in bib:
            if e["t"] == "episode":
                shows.setdefault((e.get("tvdb") or 0, e["titre"]), []).append(e)
        kodi = {str((s.get("uniqueid") or {}).get("tvdb") or ""): s for s in (rpc("VideoLibrary.GetTVShows", properties=["title", "year", "genre", "mpaa", "art", "plot", "uniqueid"]) or {}).get("tvshows", [])}
        lignes = []
        for (tvdb, titre), eps in shows.items():
            s = kodi.get(str(tvdb)) if tvdb else None
            if enf and not (s and ok_enfants(s.get("genre"), s.get("mpaa"))):
                continue
            lignes.append((norm((s or {}).get("title") or titre), tvdb, titre, eps, s))
        for _, tvdb, titre, eps, s in sorted(lignes, key=lambda x: x[0]):
            nom = (s or {}).get("title") or titre
            li = xbmcgui.ListItem(label="%s  [COLOR grey](%d ép.)[/COLOR]" % (nom, len(eps)))
            tag = li.getVideoInfoTag()
            tag.setMediaType("tvshow"); tag.setTitle(nom)
            if s:
                tag.setPlot(s.get("plot") or "")
                li.setArt(_art(s))
            xbmcplugin.addDirectoryItem(handle, url(action="secours", vue="saisons", serie=str(tvdb), t=titre), li, True)
        return xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
    if vue in ("saisons", "episodes"):
        tvdb = int(serie or 0)
        eps = [e for e in bib if e["t"] == "episode" and (e.get("tvdb") or 0) == tvdb and (tvdb or e["titre"] == titre_serie)]
        s = next((x for x in (rpc("VideoLibrary.GetTVShows", properties=["uniqueid", "genre", "mpaa", "art"]) or {}).get("tvshows", []) if str((x.get("uniqueid") or {}).get("tvdb") or "") == str(tvdb)), None) if tvdb else None
        if enf and not (s and ok_enfants(s.get("genre"), s.get("mpaa"))):
            return xbmcplugin.endOfDirectory(handle, succeeded=False)
        if vue == "saisons":
            xbmcplugin.setContent(handle, "seasons")
            for n in sorted({e["s"] for e in eps}):
                li = xbmcgui.ListItem(label="Saison %d  [COLOR grey](%d ép.)[/COLOR]" % (n, sum(1 for e in eps if e["s"] == n)) if n else "Épisodes")
                li.getVideoInfoTag().setMediaType("season")
                li.setArt(_art(s))
                xbmcplugin.addDirectoryItem(handle, url(action="secours", vue="episodes", serie=str(tvdb), saison=str(n), t=titre_serie), li, True)
            return xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
        xbmcplugin.setContent(handle, "episodes")
        lib = {}
        if s:
            for x in (rpc("VideoLibrary.GetEpisodes", tvshowid=s["tvshowid"], season=int(saison), properties=["file", "title", "season", "episode", "art", "plot", "resume", "playcount", "runtime", "showtitle"]) or {}).get("episodes", []):
                lib[x["file"]] = x
        for e in sorted((x for x in eps if str(x["s"]) == saison), key=lambda x: (x["e"], x["k"])):
            f = lib.get(e["k"])
            nom = (f or {}).get("title") or titre_episode(e)
            li = xbmcgui.ListItem(label="%02d. %s" % (e["e"], nom))
            tag = li.getVideoInfoTag()
            tag.setMediaType("episode"); tag.setTitle(nom); tag.setSeason(e["s"]); tag.setEpisode(e["e"]); tag.setTvShowTitle(e["titre"])
            if f:
                tag.setPlot(f.get("plot") or ""); tag.setPlaycount(int(f.get("playcount") or 0))
                r = f.get("resume") or {}
                if r.get("position"):
                    tag.setResumePoint(float(r["position"]), float(r.get("total") or 0))
                li.setArt(_art(f))
            li.setProperty("IsPlayable", "true")
            xbmcplugin.addDirectoryItem(handle, url(action="secours_lire", k=e["k"]), li, False)
        return xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
    if vue == "autres" and not enf:
        xbmcplugin.setContent(handle, "videos")
        for e in idx.get("autres", []):
            if e["t"] == "episode":
                nom = "%s  S%02dE%02d" % (e["titre"], e["s"], e["e"])
            else:
                nom = "%s (%s)" % (e["titre"], e["annee"]) if e.get("annee") else e["titre"]
            li = xbmcgui.ListItem(label=nom)
            li.getVideoInfoTag().setTitle(nom)
            li.setLabel2("%.1f Go" % (e["sz"] / 1e9))
            li.setProperty("IsPlayable", "true")
            xbmcplugin.addDirectoryItem(handle, url(action="secours_lire", mid=str(e["mid"]), f=e["f"]), li, False)
        return xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
    return xbmcplugin.endOfDirectory(handle, succeeded=False)


def titre_episode(e):
    """Titre d'épisode sans fiche Kodi : lu dans le nom de la fiche (« Série (2026) - S01E06 - Titre [qualité]… »), sinon « Épisode N »."""
    import re
    m = re.search(r" - S\d+E\d+ - (.+?)(?: \[|\.[a-z0-9]{2,4}$)", urllib.parse.unquote(e.get("k", "")).rsplit("/", 1)[-1])
    return m.group(1).strip() if m else "Épisode %d" % e.get("e", 0)


def lire_hub(handle, p):
    """Clic sur un titre du hub (élément lisible : lecture résolue)."""
    idx = charger_index()
    if not idx:
        return xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem())
    if p.get("k"):
        e = par_chemin(idx).get(p["k"])
        f, type_, dbid = None, "movie" if (e or {}).get("t") == "movie" else "episode", None
        if e:
            if type_ == "movie":
                m = (rpc("VideoLibrary.GetMovies", filter={"field": "filename", "operator": "is", "value": e["k"].rsplit("/", 1)[-1]},
                         properties=["file", "title", "genre", "mpaa", "resume", "playcount", "art", "plot", "year"]) or {}).get("movies", [])
                f = next((x for x in m if x["file"] == e["k"]), None)
                dbid = f and f["movieid"]
            else:
                m = (rpc("VideoLibrary.GetEpisodes", filter={"field": "filename", "operator": "is", "value": e["k"].rsplit("/", 1)[-1]},
                         properties=["file", "title", "showtitle", "season", "episode", "resume", "playcount", "art", "plot", "tvshowid"]) or {}).get("episodes", [])
                f = next((x for x in m if x["file"] == e["k"]), None)
                dbid = f and f["episodeid"]
    else:
        e = next((x for x in idx.get("autres", []) if str(x["mid"]) == p.get("mid") and x["f"] == p.get("f")), None)
        f, type_, dbid = None, "movie" if (e or {}).get("t") == "movie" else "episode", None
    if not e or (profil_enfants() and (e.get("src") != "biblio" or not f or not ok_enfants(f.get("genre"), f.get("mpaa")))):
        notifier("Titre indisponible", 5000, True)
        return xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem())
    depart = choisir_depart(f)
    if depart is None:
        return xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem())
    return lire_entree(e, f, type_, dbid, depart, handle, (f or {}).get("title") or "")


def etat():
    """Boîte « État du mode secours » (entrée d'en-tête du hub)."""
    idx = charger_index()
    pc = pc_joignable(True)
    lignes = ["PC (%s) : %s" % (hote(), "allumé" if pc else "injoignable"),
              "Clé AllDebrid sur la box : %s" % ("présente" if cle() else "absente"),
              "Liste des titres : " + ("%d films/épisodes de la médiathèque + %d autres (générée le %s)" % (len((idx or {}).get("biblio", [])), len((idx or {}).get("autres", [])), (idx or {}).get("genere", "?").replace("T", " "))
                                        if idx else "absente (allume le PC pour la télécharger)")]
    xbmcgui.Dialog().ok("Mode secours", "\n".join(lignes))
