# -*- coding: utf-8 -*-
"""tv : « Lire sur la TV » et mini-télécommande (19/12/2026, chantier registre-20261219), et page « Quoi de neuf ».
Module de media-demandes (stdlib seule), chargé par serveur.py.

Règles (demande de jmorin du 19/12/2026) :
  - la box ne reçoit un ordre de lecture (Player.Open en JSON-RPC) QUE sur action explicite d'un utilisateur (bouton de la page 8480
    ou lien d'une notification ntfy suivi d'un appui sur « Lire sur la TV ») ; aucune tâche de fond n'appelle ce module ;
  - si une lecture est déjà en cours sur la box : rien n'est remplacé sans confirmation (réponse {confirmer: true}) ;
  - profil Enfants (page) ou profil Kodi « enfants » : jamais un titre non familial (mêmes règles que portail.ok_enfants + classification) ;
  - aucune commande CEC, aucun changement de profil Kodi, aucune écriture dans la bibliothèque Kodi.
Lecture : fiche de la bibliothèque Kodi (film par identifiant TMDb, épisode par série + saison + numéro, reprise là où on s'était arrêté),
sinon le lecteur « Streaming AllDebrid » de la box (plugin.video.stream.alldebrid, même chemin que TMDb Helper).

Routes web (identifiants web ; POST : mêmes contrôles anti-CSRF que /w/action) :
  GET  /w/tv/etat                      box joignable ?, lecture en cours (titre, position, pause, pistes audio et sous-titres)
  POST /w/tv   {action: lire|pause|reprendre|stop|avancer|reculer|audio|soustitres, type, tmdb, s, e, profil, confirmer, index}
  GET  /w/nouveautes                   « Quoi de neuf » (data/nouveautes.json, écrit par scripts/quoi-de-neuf.py)
  GET  /w/quota                        V1-06 : indexeurs dont la recherche automatique est en pause (data/quota.json, scripts/hors-cache.py)
Lien de notification (jeton signé, 24 h, usage unique, sans identifiants) : GET /a/tv/<jeton> -> page de confirmation ; POST -> lecture.
"""
import base64, html, json, os, re, secrets, socket, sys, threading, time, urllib.error, urllib.parse, urllib.request

E = os.environ
CTX = {}
HOTES = [h for h in E.get("KODI_HOTES", "10.0.0.20,10.0.0.21").split(",") if h]
KODI_PORT = E.get("KODI_PORT", "8080")      # pwa-20261222 : essais avec un FAUX Kodi (jamais la vraie box)
KUSER, KPASS = E.get("KODI_USER", ""), E.get("KODI_PASSWORD", "")
APP = os.path.dirname(os.path.abspath(__file__))
NOUVEAUTES = os.path.join(os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db")), "nouveautes.json")
PLUGIN = "plugin://plugin.video.stream.alldebrid/?"
_MEMO, _VERROU = {}, threading.Lock()
_DERNIER = {"t": 0.0}


def init(ctx):
    CTX.update(ctx)


def P():
    import sys
    return sys.modules["portail"]


def log(m):
    CTX["log"]("tv : " + m)


class Injoignable(Exception):
    pass


# pwa-suite-20261224 (décision de jmorin du 24/12) : « pause d'absence » de la box. Le socle pose le témoin /data/box-absente.json
# (interrupteur config/BOX-ABSENTE) : plus rien ne part vers la box (ni ordre ni lecture d'état). La page dit « Box en pause pendant ton
# absence » et propose « Je suis rentré : réveiller la box », qui DÉPOSE une demande (/data/box-reveil.json) ; la station l'exécute.
BOX_ABSENTE = os.environ.get("BOX_ABSENTE", "/data/box-absente.json")
BOX_REVEIL = os.environ.get("BOX_REVEIL", "/data/box-reveil.json")   # forme du socle (commit c822979)
MSG_ABSENTE = "Box en pause pendant ton absence. La lecture sur la box reprendra à ton retour."


def absente():
    return os.path.exists(BOX_ABSENTE)


def reveil_demande():
    try:
        with open(BOX_REVEIL, encoding="utf-8") as f:
            return json.load(f).get("quand")
    except (OSError, ValueError, AttributeError):
        return None


BOX_LEVEE = os.environ.get("BOX_LEVEE", os.path.join(os.path.dirname(BOX_REVEIL), "box-pause-levee.json"))
# Garde du 26/12 (un seul appui avait levé la pause d'absence sans que la personne le sache) : la levée demande DEUX temps.
# 1er envoi : rien n'est écrit, la page reçoit un jeton à usage unique et ouvre la feuille « Tu es rentré ? ». 2e envoi : le jeton rendu
# avec « confirme: true », au plus tôt 1 s et au plus tard 2 min après. Avec l'en-tête des essais : refus aux deux temps.
REVEIL_MIN_S, REVEIL_MAX_S = 1.0, 120.0
_JETONS_REVEIL = {}
_VERROU_REVEIL = threading.Lock()


def reveil_deux_temps(c, essai=False, qui="", maintenant=None):
    """c : corps de la requête (dict, ou n'importe quoi). -> réponse. N'écrit la demande de réveil QUE sur une confirmation valide."""
    t = time.time() if maintenant is None else maintenant
    if essai:
        return {"ok": False, "essai": True, "message": "Essai : la pause de la box n'est pas levée."}
    c = c if isinstance(c, dict) else {}
    if c.get("annuler") is True:
        return annuler_reveil()
    if c.get("pause") is True:
        return demander_pause(qui)
    if not absente():
        return {"ok": True, "message": "La box n'est pas en pause : rien à réveiller."}
    j = c.get("jeton")
    with _VERROU_REVEIL:
        for k in [k for k, v in _JETONS_REVEIL.items() if t - v > REVEIL_MAX_S]:
            del _JETONS_REVEIL[k]
        if c.get("confirme") is True and isinstance(j, str) and j in _JETONS_REVEIL:
            if t - _JETONS_REVEIL[j] < REVEIL_MIN_S:
                return {"ok": False, "message": "Trop rapide : confirme encore une fois."}
            _JETONS_REVEIL.clear()
            return demander_reveil(qui)
        if len(_JETONS_REVEIL) > 20:
            _JETONS_REVEIL.clear()
        j = secrets.token_urlsafe(18)
        _JETONS_REVEIL[j] = t
    return {"ok": False, "confirmer": True, "jeton": j, "titre": "Tu es rentré ?",
            "message": "Le lecteur de salon est en pause pendant ton absence. Si tu confirmes, il va reprendre ses tâches et la lecture sur la TV.",
            "bouton": "Oui, lever la pause"}


def annuler_reveil():
    """Retire une demande de réveil que la station n'a pas encore exécutée (la box est toujours en pause). Rien d'autre n'est touché."""
    if not absente():
        return {"ok": False, "message": "La pause est déjà levée."}
    try:
        os.remove(BOX_REVEIL)
        try:
            os.remove(BOX_LEVEE)
        except OSError:
            pass
    except FileNotFoundError:
        return {"ok": True, "message": "Aucune demande en attente : la box reste en pause.", "reveil_demande": None}
    except OSError:
        return {"ok": False, "cause": "station", "message": "La médiathèque ne répond pas. Elle redémarre peut-être."}
    log("box : demande de réveil annulée par la page")
    return {"ok": True, "message": "Demande annulée : la box reste en pause.", "reveil_demande": None}


BOX_PAUSE_ETAT = os.environ.get("BOX_PAUSE_ETAT", os.path.join(os.path.dirname(BOX_REVEIL), "box-pause-etat.json"))


def demander_pause(qui=""):
    """« Remettre en pause » (station c06fa41) : dépose {demande: "pause", quand, profil} ; la station pose la pause. Sens sûr : un seul temps."""
    if absente():
        return {"ok": True, "message": "Le lecteur de salon est déjà en pause."}
    d = {"demande": "pause", "quand": int(time.time()), "profil": qui or ""}
    try:
        with open(BOX_REVEIL + ".tmp", "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(BOX_REVEIL + ".tmp", BOX_REVEIL)
        try:
            os.remove(BOX_LEVEE)
        except OSError:
            pass
    except OSError:
        return {"ok": False, "cause": "station", "message": "La médiathèque ne répond pas. Elle redémarre peut-être."}
    log("box : pause demandée par la page")
    return {"ok": True, "message": "C'est noté : le lecteur de salon se remet en pause dans les prochaines minutes.", "pause_demandee": d["quand"]}


def pause_etat():
    """État écrit par la station (box-pause-etat.json) : heure de levée en NOMBRE ou None ; tout autre type, fichier absent ou abîmé : None."""
    try:
        with open(BOX_PAUSE_ETAT, encoding="utf-8") as f:
            d = json.load(f)
        q = d.get("levee_a") if isinstance(d, dict) and d.get("en_pause") is False else None
    except (OSError, ValueError):
        q = None
    return int(q) if isinstance(q, (int, float)) and not isinstance(q, bool) and q > 0 else None


def pause_levee(maintenant=None):
    """Heure (epoch, NOMBRE) de la dernière levée de pause demandée par la page, si la box n'est plus en pause et que c'était il y a moins de 12 h ; sinon None."""
    try:      # trace écrite par la page à la confirmation (la station déplace box-reveil.json quand elle l'a exécuté)
        with open(BOX_LEVEE, encoding="utf-8") as f:
            q = json.load(f).get("quand")
    except (OSError, ValueError, AttributeError):
        q = None
    t = time.time() if maintenant is None else maintenant
    if absente():
        return None
    e = pause_etat()                      # l'état de la station fait foi ; à défaut, la trace de la page
    if e and 0 <= t - e < 43200:
        return e
    if isinstance(q, bool) or not isinstance(q, (int, float)) or not 0 <= t - q < 43200:
        return None
    return int(q)


def demander_reveil(qui=""):
    if not absente():
        return {"ok": True, "message": "La box n'est pas en pause : rien à réveiller."}
    d = {"demande": "reveil", "quand": int(time.time()), "profil": qui or ""}
    tmp = BOX_REVEIL + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f)
    os.replace(tmp, BOX_REVEIL)
    try:      # trace de la page (« Pause levée à … ») : date en NOMBRE
        with open(BOX_LEVEE + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"quand": d["quand"], "profil": d["profil"]}, f)
        os.replace(BOX_LEVEE + ".tmp", BOX_LEVEE)
    except OSError:
        pass
    log("box : réveil demandé par la page")
    return {"ok": True, "message": "Pause levée : le lecteur de salon reprend ses tâches dans les prochaines minutes.", "reveil_demande": d["quand"]}


LECTURE_SEULE = ("Player.GetActivePlayers", "Player.GetItem", "Player.GetProperties", "Profiles.GetCurrentProfile",
                 "VideoLibrary.GetMovies", "VideoLibrary.GetTVShows", "VideoLibrary.GetEpisodes", "JSONRPC.Ping")


def rpc(methode, params=None, delai=4):
    """REVUE-CODE M-1 : un ordre (Player.Open, Stop, Seek…) n'est renvoyé à l'adresse suivante que sur un refus de connexion,
    jamais après un délai dépassé (les deux adresses peuvent être la même box : l'ordre serait exécuté deux fois)."""
    if absente():
        raise Injoignable()
    auth = "Basic " + base64.b64encode(("%s:%s" % (KUSER, KPASS)).encode()).decode()
    for h in HOTES:
        try:
            r = urllib.request.Request("http://%s:%s/jsonrpc" % (h, KODI_PORT), method="POST", headers={"Content-Type": "application/json", "Authorization": auth},
                                       data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params or {}}).encode())
            with urllib.request.urlopen(r, timeout=delai) as f:
                d = json.loads(f.read())
            if "error" in d:
                raise ValueError(d["error"].get("message", "erreur"))
            return d.get("result")
        except (urllib.error.URLError, OSError) as e:
            cause = getattr(e, "reason", e)
            if methode not in LECTURE_SEULE and isinstance(cause, (TimeoutError, socket.timeout)):
                raise Injoignable()
            continue
    raise Injoignable()


def memo(cle, ttl, f):
    c = _MEMO.get(cle)
    if c and time.time() - c[0] < ttl:
        return c[1]
    v = f()
    _MEMO[cle] = (time.time(), v)
    return v


# ---------------------------------------------------------------- état de la box
def lecteur():
    """-> (playerid, type) du lecteur vidéo actif, ou (None, None)."""
    for p in rpc("Player.GetActivePlayers") or []:
        if p.get("type") == "video":
            return p["playerid"], "video"
        return p["playerid"], p.get("type")
    return None, None


def sec(t):
    return int((t or {}).get("hours", 0)) * 3600 + int((t or {}).get("minutes", 0)) * 60 + int((t or {}).get("seconds", 0))


def profil_kodi():
    try:
        return str((rpc("Profiles.GetCurrentProfile", delai=3) or {}).get("label") or "")
    except (Injoignable, ValueError):
        return ""


_ETAT = {"t": 0.0, "v": None}


def etat():
    """revue-pm M-13 : la page interroge /w/tv/etat chaque minute et par appareil ; box éteinte, chaque appel attendait 4 s par adresse. Cache de 5 s,
    et de 20 s quand la box est injoignable."""
    now = time.time()
    v = _ETAT["v"]
    if v is not None and now - _ETAT["t"] < (5 if v.get("joignable") else 20):
        return v
    v = _etat()
    if isinstance(v, dict) and not v.get("absente"):
        pl = pause_levee()
        if pl:
            v["pause_levee"] = pl
    _ETAT.update(t=time.time(), v=v)
    return v


def _etat():
    if absente():
        return {"joignable": False, "absente": True, "message": MSG_ABSENTE, "reveil_demande": reveil_demande()}
    try:
        pid, typ = lecteur()
    except Injoignable:
        return {"joignable": False, "message": "La box est éteinte ou injoignable (Wi-Fi). Allume la télé et la box, puis réessaie."}
    except ValueError:
        return {"joignable": False, "message": "La box ne répond pas correctement pour l'instant."}
    r = {"joignable": True, "lecture": None, "profil_kodi": profil_kodi()}
    if pid is None:
        return r
    try:
        it = (rpc("Player.GetItem", {"playerid": pid, "properties": ["title", "showtitle", "season", "episode", "year", "art"]}) or {}).get("item") or {}
        pr = rpc("Player.GetProperties", {"playerid": pid, "properties": ["time", "totaltime", "speed", "audiostreams", "currentaudiostream",
                                                                          "subtitles", "currentsubtitle", "subtitleenabled"]}) or {}
    except (Injoignable, ValueError):
        return r
    titre = it.get("title") or it.get("label") or ""
    if it.get("showtitle"):
        titre = "%s · S%02dE%02d %s" % (it["showtitle"], it.get("season") or 0, it.get("episode") or 0, titre)
    piste = lambda s: {"index": s.get("index"), "nom": " · ".join(x for x in (s.get("language") or "", s.get("name") or "", (s.get("codec") or "").upper()) if x) or "piste %s" % s.get("index")}
    r["lecture"] = {"type": typ, "titre": titre[:160], "position": sec(pr.get("time")), "duree": sec(pr.get("totaltime")), "pause": pr.get("speed") == 0,
                    "audio": [piste(s) for s in pr.get("audiostreams") or []], "audio_actuel": (pr.get("currentaudiostream") or {}).get("index"),
                    "soustitres": [piste(s) for s in pr.get("subtitles") or []],
                    "st_actuel": (pr.get("currentsubtitle") or {}).get("index") if pr.get("subtitleenabled") else None}
    return r


# ---------------------------------------------------------------- recherche dans la bibliothèque Kodi
def films_kodi():
    return memo("films", 600, lambda: (rpc("VideoLibrary.GetMovies", {"properties": ["uniqueid", "title", "file"]}, delai=15) or {}).get("movies") or [])


def smb_connu(liste):
    """Un chemin du partage de la station déjà connu de Kodi (pour l'hôte), None s'il n'y en a pas."""
    return next((x["file"] for x in liste if re.match(r"smb://[^/]+/(?:media|trident)/", str(x.get("file") or ""))), None)


def film_kodi(tmdb, version=None):
    """version : entrée de versions-gardees.json (lot E) ; None = la version principale. Une version gardée vit dans un dossier voisin
    « <film> - Version <…> » : Kodi peut en faire une seconde fiche du même TMDb ; elle n'est jamais prise pour la principale."""
    films = films_kodi()
    c = [m for m in films if str((m.get("uniqueid") or {}).get("tmdb")) == str(tmdb)]
    g = sys.modules.get("gardees")
    gardes = {os.path.basename(x["fichier"]) for x in (g.pour(tmdb) if g else [])}
    base = lambda m: str(m.get("file", "")).replace("\\", "/").rsplit("/", 1)[-1]
    c = [m for m in c if base(m) == os.path.basename(version["fichier"])] if version else [m for m in c if base(m) not in gardes]
    c.sort(key=lambda m: 0 if str(m.get("file", "")).startswith("smb://") else 1)   # fiche de la station d'abord (pas le disque USB de la box)
    return c[0] if c else None


def fichier_version_kodi(tmdb, version):
    """Version gardée pas encore dans la bibliothèque de Kodi : son chemin sur le partage, déduit de celui de la fiche principale
    (même racine movies/ ; dossier voisin « <film> - Version <…> »)."""
    return partage(version["fichier"], (film_kodi(tmdb) or {}).get("file")) or partage(version["fichier"], smb_connu(films_kodi()))


# lot Versions (26/12) : dossier vu par Radarr / Sonarr -> partage de la station vu par Kodi (mêmes couples que scripts/kodi-biblio-file.py). Avant, la
# version gardée d'un film dont la principale est sur le Trident était cherchée dans le mauvais partage (trident/films au lieu de media/movies).
PARTAGES = (("/data/library/movies/", "media/movies/"), ("/data/library/tv/", "media/tv/"), ("/data/trident/films/", "trident/films/"), ("/data/trident/series/", "trident/series/"))


def partage(fichier, connu):
    """Chemin d'un fichier de la station pour Kodi. connu : un chemin smb:// déjà dans la bibliothèque de Kodi (il donne l'hôte) ; sinon None."""
    m = re.match(r"smb://([^/]+)/(?:media|trident)/", str(connu or ""))
    p = next((b + fichier[len(a):] for a, b in PARTAGES if fichier.startswith(a)), None)
    return "smb://%s/%s" % (m.group(1), p) if m and p and ".." not in p.split("/") else None


def series_kodi():
    return memo("series", 600, lambda: (rpc("VideoLibrary.GetTVShows", {"properties": ["uniqueid", "title", "file"]}, delai=15) or {}).get("tvshows") or [])


def episode_kodi(tmdb, s, e, fichier=None):
    """fichier (lot Versions) : LE fichier voulu (nom comparé), sinon rien. Sans fichier : l'épisode de la bibliothèque ; un dossier voisin
    « <série> - Version <…> » n'est pris que s'il n'y a rien d'autre."""
    secours, L = (None, None), sys.modules.get("series_tele")
    L = L if L and L.est(tmdb) else None   # lot Télé (26/12) : série sans TMDb, reconnue par son identifiant propre
    for sh in [x for x in series_kodi() if (L.numero(x) == int(tmdb) if L else str((x.get("uniqueid") or {}).get("tmdb")) == str(tmdb))]:
        eps = (rpc("VideoLibrary.GetEpisodes", {"tvshowid": sh["tvshowid"], "season": int(s), "properties": ["episode", "title", "file"]}, delai=8) or {}).get("episodes") or []
        for x in eps:
            if int(x.get("episode") or -1) == int(e):
                f = str(x.get("file") or "").replace("\\", "/")
                if fichier:
                    if f.rsplit("/", 1)[-1] == os.path.basename(fichier):
                        return x, sh
                elif not re.search(r" - Version [^/]{1,24}/", f):
                    return x, sh
                elif not secours[0]:
                    secours = (x, sh)
    return (None, None) if fichier else secours


def est_locale(tmdb):
    L = sys.modules.get("series_tele")
    return bool(L and L.est(tmdb))


def titre_ok_enfants(genre, tmdb, titre=""):
    p = P()
    try:
        if not p.ok_enfants(genre, tmdb, titre):
            return False
        return genre != "movie" or p.certif_ok_enfants(p.certif_film(tmdb))
    except Exception:
        return False


# ---------------------------------------------------------------- lecture
def lire(genre, tmdb, s=None, e=None, profil="parent", confirmer=False, titre="", annee="", version=""):
    if genre not in ("movie", "tv") or not tmdb or (genre == "tv" and (s is None or not e)):
        return {"ok": False, "message": "Cette demande n'a pas été comprise."}
    fv = sys.modules.get("v102_foyer")      # v102-foyer : permissions.autorise « lancer_tv » (garde ajoutée, aucune retirée)
    if fv and not fv.permis_profil(profil, "lancer_tv"):
        return {"ok": False, "refuse": True, "message": "Ce profil ne peut pas lancer de lecture sur la télé."}
    he = sys.modules.get("heures_enfants")      # idée C (26/12) : heures permises du profil Enfants, refus en mots, rien n'est envoyé à la box
    enf_h = bool(he) and (profil == "enfants" or he.enfant_courant())
    r_h = he.refus() if enf_h else None
    if r_h:
        return r_h
    with _VERROU:
        if time.time() - _DERNIER["t"] < 3:
            return {"ok": False, "message": "Un ordre vient d'être envoyé à la télé : patiente quelques secondes."}
        try:
            pid, _ = lecteur()
        except Injoignable:
            return {"ok": False, "message": "La box est éteinte ou injoignable : allume la télé (la box se réveille avec elle), puis réessaie."}
        pk = profil_kodi()
        if (profil == "enfants" or "enfant" in pk.lower()) and not titre_ok_enfants(genre, tmdb, titre):
            return {"ok": False, "refuse": True, "message": "Profil Enfants : ce titre n'est pas un titre familial, il ne sera pas lancé sur la télé."}
        if pid is not None and not confirmer:
            _ETAT["t"] = 0
            en = (etat().get("lecture") or {}).get("titre") or "un autre titre"
            return {"ok": False, "confirmer": True, "message": "La télé lit déjà « %s ». Arrêter cette lecture et lancer le nouveau titre ?" % en}
        try:
            vg = ve = None
            vi = sys.modules.get("versions_ici")   # lot Versions (26/12) : version voulue par la page, sinon celle retenue pour ce profil (fichiers présents seulement)
            if vi:
                try:
                    ch = vi.a_lire(genre, int(tmdb), None if s is None else int(s), None if e is None else int(e), profil == "enfants", version)
                except ValueError:
                    return {"ok": False, "message": "Cette version n'est plus sur le disque."}
                except Exception as x:
                    log("versions_ici : %s" % type(x).__name__)
                    if version:      # version demandée : jamais une autre à sa place
                        return {"ok": False, "message": "La médiathèque ne répond pas pour l'instant : réessaie dans un moment."}
                    ch = None
                version = ch["id"] if ch and ch["n"] is not None else ""
                ve = ch
            if genre == "movie" and version:   # lot E : version gardée à côté (id de versions-gardees.json, relu ici ; aucun chemin du client)
                g = sys.modules.get("gardees")
                vg = g.par_id(version) if g else None
                if not vg or str(vg["id"]).split("-")[0] != str(tmdb):
                    return {"ok": False, "message": "Cette version n'est plus gardée."}
            if vg:
                m = film_kodi(tmdb, vg)
                if m:
                    item, nom, src = {"movieid": m["movieid"]}, "%s (%s)" % (m.get("title"), vg.get("libelle") or ""), "bibliotheque"
                else:
                    f = fichier_version_kodi(tmdb, vg)
                    if not f:
                        return {"ok": False, "message": "La box ne trouve pas encore cette version : réessaie après la prochaine mise à jour de sa bibliothèque."}
                    item, nom, src = {"file": f}, "%s (%s)" % (titre or "film", vg.get("libelle") or ""), "fichier"
            elif genre == "movie":
                m = film_kodi(tmdb)
                item, nom, src = ({"movieid": m["movieid"]}, m.get("title"), "bibliotheque") if m else (None, None, None)
                f = partage(ve["chemin"], smb_connu(films_kodi())) if ve and not m else None
                if f:
                    item, nom, src = {"file": f}, titre or "film", "fichier"
                elif ve and not m:
                    return {"ok": False, "message": "La box ne trouve pas ce fichier : réessaie après la prochaine mise à jour de sa bibliothèque."}
            elif ve:
                x, sh = episode_kodi(tmdb, s, e, ve["chemin"])
                if x:
                    item, nom, src = {"episodeid": x["episodeid"]}, "%s S%02dE%02d (%s)" % (sh.get("title"), int(s), int(e), ve["libelle"]), "bibliotheque"
                else:      # pas de fiche dans Kodi : le fichier est lu par son chemin sur le partage ; la bibliothèque de Kodi n'est pas touchée
                    f = partage(ve["chemin"], smb_connu(series_kodi()))
                    if not f:
                        return {"ok": False, "message": "La box ne trouve pas cette version : réessaie après la prochaine mise à jour de sa bibliothèque."}
                    item, nom, src = {"file": f}, "%s S%02dE%02d (%s)" % (titre or "série", int(s), int(e), ve["libelle"]), "fichier"
            else:
                x, sh = episode_kodi(tmdb, s, e)
                item, nom, src = ({"episodeid": x["episodeid"]}, "%s S%02dE%02d" % (sh.get("title"), int(s), int(e)), "bibliotheque") if x else (None, None, None)
            if item is None and est_locale(tmdb):   # lot Télé (26/12) : jamais de recherche en streaming pour une série sans TMDb
                return {"ok": False, "message": "La télé ne trouve pas cet épisode dans sa bibliothèque : réessaie après sa prochaine mise à jour."}
            if item is None:
                q = {"action": "play", "type": "movie" if genre == "movie" else "episode", "tmdb": int(tmdb)}
                if genre == "tv":
                    q.update(season=int(s), episode=int(e))
                if titre:
                    q["title"] = titre[:120]
                if annee and str(annee).isdigit():
                    q["year"] = int(annee)
                item, nom, src = {"file": PLUGIN + urllib.parse.urlencode(q)}, titre or "titre", "streaming"
            if pid is not None:
                rpc("Player.Stop", {"playerid": pid})
                time.sleep(1)
            rpc("Player.Open", {"item": item, "options": {"resume": True}} if src == "bibliotheque" else {"item": item}, delai=10)
        except Injoignable:
            return {"ok": False, "message": "La box ne répond plus : réessaie dans un instant."}
        except ValueError as x:
            return {"ok": False, "message": "La box a refusé la lecture (%s)." % str(x)[:80]}
        _DERNIER["t"] = time.time()
    CTX["journaliser"]("tv" + ("-enfants" if profil == "enfants" else ""), genre, (nom or titre or str(tmdb))[:80], "lancé sur la TV (%s)" % src)
    if enf_h:
        he.lecture_lancee()      # idée C : « encore un épisode » : cette lecture est la dernière
    return {"ok": True, "source": src, "message": ("« %s » démarre sur la télé." % nom if src in ("bibliotheque", "fichier") else
                                                   "Lancé sur la TV en streaming : la box cherche la meilleure version prête (quelques secondes).")}


def commande(action, index=None):
    try:
        pid, _ = lecteur()
    except Injoignable:
        return {"ok": False, "message": "La box est éteinte ou injoignable."}
    if pid is None:
        return {"ok": False, "message": "Rien n'est en lecture sur la télé."}
    try:
        if action in ("pause", "reprendre"):
            rpc("Player.PlayPause", {"playerid": pid, "play": action == "reprendre"})
        elif action == "stop":
            rpc("Player.Stop", {"playerid": pid})
        elif action in ("avancer", "reculer"):
            rpc("Player.Seek", {"playerid": pid, "value": {"seconds": 30 if action == "avancer" else -30}})
        elif action == "audio":
            rpc("Player.SetAudioStream", {"playerid": pid, "stream": int(index) if str(index).isdigit() else "next"})
        elif action == "soustitres":
            if index in ("off", None, ""):
                rpc("Player.SetSubtitle", {"playerid": pid, "subtitle": "off"})
            else:
                rpc("Player.SetSubtitle", {"playerid": pid, "subtitle": int(index) if str(index).isdigit() else "next", "enable": True})
        else:
            return {"ok": False, "message": "commande inconnue"}
    except Injoignable:
        return {"ok": False, "message": "La box ne répond plus."}
    except ValueError as x:
        return {"ok": False, "message": "Commande refusée par la box (%s)." % str(x)[:80]}
    time.sleep(0.4)
    _ETAT["t"] = 0      # après un ordre, l'état est relu pour de bon
    return {"ok": True, "etat": etat()}


def action(c):
    a = c.get("action")
    if a == "lire":
        ent = lambda k: int(c[k]) if str(c.get(k, "")).lstrip("-").isdigit() else None
        r = lire(c.get("type"), ent("tmdb"), ent("s"), ent("e"), "enfants" if c.get("profil") == "enfants" else "parent",
                 bool(c.get("confirmer")), str(c.get("titre") or "")[:120], str(c.get("annee") or "")[:4], str(c.get("version") or "")[:40])
        import sys as _s
        f_ = _s.modules.get("foyer")     # pwa-suite-20261224 : contrat des profils (c) : la TV passe au profil qui lance la lecture
        if isinstance(r, dict) and r.get("ok") and f_ and f_.qui():
            try:
                f_.tv_choisir(f_.qui(), "lecture-pwa")
            except OSError:
                pass
        return r
    if a == "etat":
        return etat()
    return commande(a, c.get("index"))


# ---------------------------------------------------------------- lien de notification ntfy (jeton signé)
def jeton(genre, tmdb, titre, s=None, e=None):
    d = {"g": genre, "m": int(tmdb), "t": titre[:80], "e": int(time.time()) + 24 * 3600, "n": secrets.token_hex(8)}   # REVUE-CODE M-2 : 24 h, usage unique
    if s is not None and e:
        d.update(s=int(s), p=int(e))
    charge = base64.urlsafe_b64encode(json.dumps(d, separators=(",", ":"), ensure_ascii=False).encode()).decode().rstrip("=")
    return "%s.%s" % (charge, CTX["signer"](charge, "tv"))


def lire_jeton(j):
    import hmac
    try:
        charge, sig = j.rsplit(".", 1)
        if not hmac.compare_digest(sig, CTX["signer"](charge, "tv")):
            return None
        d = json.loads(base64.urlsafe_b64decode(charge + "=" * (-len(charge) % 4)))
    except Exception:
        return None
    return d if d.get("e", 0) >= time.time() else None


def action_ntfy(genre, tmdb, titre, s=None, e=None):
    """Bouton de notification « Lire sur la TV » (ouvre une page de confirmation : rien ne démarre sans appui)."""
    if not tmdb:
        return None
    return {"action": "view", "label": "▶ Lire sur la TV", "url": "%s/a/tv/%s" % (CTX["public"], jeton(genre, tmdb, titre, s, e)), "clear": False}


def page_jeton(h, j, post):
    d = lire_jeton(j)
    if not d:
        return h.page(403, "Lien refusé", "Lien invalide ou expiré (validité 24 h). Utilise la page Mes demandes.")
    t = html.escape(d.get("t") or "ce titre")
    if d.get("s") is not None:
        t += " · S%02dE%02d" % (d["s"], d["p"])
    if not post:
        return h.page(200, "Lire sur la TV ?", "« %s » va démarrer sur la télé du salon." % t,
                      '<form method="post"><button style="font-size:1.2em;padding:.6em 1.2em">Lire sur la TV</button></form>')
    n = int(h.headers.get("Content-Length") or 0)
    if n < 0:      # revue-code 29/12 (constat 19) : rfile.read(-1) lirait jusqu'à la fin du flux (fil bloqué)
        return h.page(400, "Requête invalide", "")
    corps = urllib.parse.parse_qs(h.rfile.read(min(n, 1024)).decode(errors="replace")) if n else {}
    if d.get("n") and not CTX["consommer"]("tv-" + d["n"], "tv"):
        return h.page(409, "Déjà utilisé", "Ce lien a déjà lancé la lecture (usage unique). Utilise la page Mes demandes ou la télécommande.")
    try:
        r = lire(d["g"], d["m"], d.get("s"), d.get("p"), "parent", (corps.get("confirmer") or [""])[0] == "1", d.get("t") or "")
    except Exception as e:      # revue-pm M-14 : jeton à usage unique rendu si lire() échoue de façon inattendue (le lien ne meurt plus)
        CTX["log"]("tv jeton : %r" % (e,))
        r = {"ok": False, "message": "Erreur inattendue : le lien reste utilisable, réessaie dans un instant."}
    if not r.get("ok") and d.get("n"):
        CTX["liberer"]("tv-" + d["n"])        # pas lancé (box éteinte, confirmation à donner) : le lien reste utilisable
    if r.get("confirmer"):
        return h.page(200, "Une lecture est en cours", html.escape(r["message"]),
                      '<form method="post"><input type="hidden" name="confirmer" value="1"><button style="font-size:1.2em;padding:.6em 1.2em">Remplacer la lecture</button></form>')
    return h.page(200 if r.get("ok") else 422, "Sur la TV" if r.get("ok") else "Pas lancé", html.escape(r.get("message") or ""))


# ---------------------------------------------------------------- « Quoi de neuf »
def nouveautes():
    # lot Cohérence (2.11) : les nouveautés sont écrites avec la page (mots de tous les jours, à jour) ; l'ancien fichier, tiré du journal technique
    # et resté au 19/12, ne sert plus que de repli
    for f in (os.path.join(APP, "nouveautes.json"), NOUVEAUTES):
        try:
            with open(f, encoding="utf-8") as x:
                return json.load(x)
        except (OSError, ValueError):
            continue
    return {"entrees": [], "maj": None}


# ---------------------------------------------------------------- V1-06 : quota des indexeurs (data/quota.json, écrit par scripts/hors-cache.py)
def quota():
    try:
        with open(os.path.join(os.path.dirname(NOUVEAUTES), "quota.json"), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {"pauses": {}, "connu": False}
    p = d.get("pauses") or {}
    if not p:
        return {"pauses": {}, "connu": True}
    noms = ", ".join(sorted(p))
    return {"pauses": p, "connu": True, "message": "Recherche automatique ralentie : le quota horaire de %s est atteint. "
            "Tes demandes passent quand même (part du quota réservée) ; le reste reprend tout seul dans l'heure." % noms}


# ---------------------------------------------------------------- aiguillage (appelé par serveur.do_GET / do_POST)
def csrf_ok(h):
    return h.headers.get("X-Requested-With") == "demandes" and "json" in h.headers.get("Content-Type", "") and h.origine_ok()   # revue-pm C-1 : liste blanche, plus le Host du client


def _etat_pour(h, v):
    """revue-code 29/12 (constat 12) : profil Enfants : le titre en lecture sur la TV n'a ni numéro ni sorte connue, le filtre commun ne peut pas
    le juger ; il est vidé (copie : l'état gardé en mémoire sert aussi aux adultes). Dans le doute (filtre absent, erreur) : vidé."""
    if not isinstance(v, dict) or not isinstance(v.get("lecture"), dict) or not v["lecture"].get("titre"):
        return v
    try:
        import filtre_enfants
        enf = filtre_enfants.actif(h)
    except Exception:
        enf = True
    return dict(v, lecture=dict(v["lecture"], titre="")) if enf else v


def route(h, meth, chemin):
    """-> True si la requête a été traitée."""
    m = re.fullmatch(r"/a/tv/([A-Za-z0-9_\-]+\.[0-9a-f]{32})", chemin)
    if m:
        page_jeton(h, m.group(1), meth == "POST")
        return True
    if chemin not in ("/w/tv/etat", "/w/tv", "/w/nouveautes", "/w/quota", "/w/box/reveil"):
        return False
    if not h.exiger_web():
        return True
    try:
        if meth == "GET" and chemin == "/w/tv/etat":
            h.envoyer(200, _etat_pour(h, etat()))
        elif meth == "GET" and chemin == "/w/nouveautes":
            h.envoyer(200, nouveautes())
        elif meth == "GET" and chemin == "/w/quota":
            h.envoyer(200, quota())
        elif meth == "POST" and chemin == "/w/box/reveil":
            if not csrf_ok(h):
                h.envoyer(403, {"ok": False, "message": "requête refusée"})
            else:
                f_ = sys.modules.get("foyer")
                qui = ""
                try:
                    qui = f_.qui() if f_ else ""
                except Exception:
                    pass
                try:
                    c_ = h.corps_json()
                except Exception:
                    c_ = {}
                r_ = reveil_deux_temps(c_, h.headers.get("X-Essai-Navigateur") == "1", qui)
                if "reveil_demande" in r_ or "pause_demandee" in r_:
                    _ETAT["v"] = None
                h.envoyer(200, r_)
        elif meth == "POST" and chemin == "/w/tv" and absente():
            h.envoyer(200, {"ok": False, "absente": True, "message": MSG_ABSENTE})
        elif meth == "POST" and chemin == "/w/tv":
            if not csrf_ok(h):
                h.envoyer(403, {"ok": False, "message": "requête refusée"})
            else:
                h.envoyer(200, action(h.corps_json() or {}))
        else:
            h.envoyer(405, {"erreur": "méthode"})
    except Exception as e:
        log("%s : %s" % (chemin, type(e).__name__))
        h.envoyer(502, {"ok": False, "message": "service indisponible pour l'instant"})
    return True
