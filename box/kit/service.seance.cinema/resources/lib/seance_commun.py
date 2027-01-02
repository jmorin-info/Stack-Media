# -*- coding: utf-8 -*-
"""Fonctions communes du service et du plugin « Séance de la semaine » (Kodi 21, Python 3, aucune dépendance externe).

Manifeste : GET <service_url>/api/seance (media-demandes, jeton porteur de l'add-on « Mes demandes » : aucun secret dans ce code),
gardé en cache dans addon_data/service.seance.cinema/manifeste.json : la décision au lancement d'un film ne fait AUCUN appel HTTP.
État « déjà vue » : addon_data/service.seance.cinema/etat.json (par profil Kodi)."""
import datetime
import json
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import unicodedata

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

ID = "service.seance.cinema"
NOM = "Séance de la semaine"
PROP = "SeanceCinema."                     # propriétés de la fenêtre Home (10000) : Mode, N, Semaine
MANIFESTE_MAX_AGE = 14 * 86400             # un manifeste de plus de 14 jours (minuterie en panne) n'est plus joué
BUDGET_CHOIX = 1.0                         # s : au-delà, le choix assorti au film est abandonné (listes de 1.3.0) ; la décision entière reste bornée à 2 s
AGE_FAMILLE = 12                           # film familial ou d'animation : ni horreur, ni thriller, ni crime, ni guerre avant le film
RECENTES_MAX = 24                          # bandes gardées dans etat.json comme « déjà passées lors des dernières séances »


def addon():
    return xbmcaddon.Addon(ID)


def log(m, niveau=xbmc.LOGINFO):
    xbmc.log("[%s] %s" % (ID, m), niveau)


def texte(i):
    return addon().getLocalizedString(i) or str(i)


def reglage_bool(cle, defaut=True):
    try:
        return addon().getSettingBool(cle)
    except Exception:
        return defaut


def reglage_int(cle, defaut):
    try:
        return addon().getSettingInt(cle)
    except Exception:
        return defaut


def dossier():
    d = xbmcvfs.translatePath("special://profile/addon_data/%s/" % ID)
    if not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    return d


def lire(nom, defaut):
    try:
        with open(os.path.join(dossier(), nom), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def ecrire(nom, d):
    p = os.path.join(dossier(), nom)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)


def profil_enfants():
    nom = (xbmc.getInfoLabel("System.ProfileName") or "").strip().lower()
    return "enfant" in nom or "kids" in nom


# ---------------------------------------------------------------- service media-demandes
def service():
    """(url, jeton) : réglages de l'add-on « Mes demandes » (comme plugin.video.mes.suggestions), sinon ceux de cet add-on."""
    for ident in ("plugin.video.mes.demandes", "plugin.video.mes.suggestions", ID):
        try:
            a = xbmcaddon.Addon(ident)
        except RuntimeError:
            continue
        url, jeton = (a.getSetting("service_url") or "").strip().rstrip("/"), (a.getSetting("service_token") or "").strip()
        if url and jeton:
            return url, jeton
    return None, None


def appeler(chemin, corps=None, delai=8):
    url, jeton = service()
    if not url:
        raise IOError("service non configuré (réglages de « Mes demandes »)")
    req = urllib.request.Request(url + chemin, method="GET" if corps is None else "POST", data=None if corps is None else json.dumps(corps).encode("utf-8"))
    req.add_header("Authorization", "Bearer " + jeton)
    if corps is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=delai) as r:
        return json.loads(r.read().decode("utf-8", "replace") or "{}")


def rafraichir_manifeste(delai=6):
    """Télécharge le manifeste et le met en cache. -> manifeste ou None (le cache précédent reste en place)."""
    try:
        m = appeler("/api/seance", delai=delai)
    except Exception as e:
        log("manifeste : service injoignable (%s)" % type(e).__name__)
        return None
    if not isinstance(m, dict) or "items" not in m:
        return None
    m["_recu"] = int(time.time())
    ecrire("manifeste.json", m)
    return m


def manifeste_cache():
    return lire("manifeste.json", None)


def bandes(m, nombre=None):
    """Éléments jouables du manifeste (présents côté station), dans l'ordre, limités à « nombre »."""
    if not m:
        return []
    items = [x for x in m.get("items") or [] if x.get("present", True) and x.get("chemin_smb")]
    return items[:nombre] if nombre else items


# ---------------------------------------------------------------- choix des bandes-annonces selon le film (1.4.0)
# Genres : le manifeste (TMDb fr) est en français ; Kodi peut donner l'anglais (fiches non francisées) ou le français (kodi-films-fr.py). Tout est ramené au français.
GENRES_FR = {"action": "Action", "adventure": "Aventure", "animation": "Animation", "comedy": "Comédie", "crime": "Crime", "documentary": "Documentaire",
             "drama": "Drame", "family": "Familial", "fantasy": "Fantastique", "history": "Histoire", "horror": "Horreur", "music": "Musique", "mystery": "Mystère",
             "romance": "Romance", "science fiction": "Science-Fiction", "sci fi": "Science-Fiction", "tv movie": "Téléfilm", "thriller": "Thriller",
             "war": "Guerre", "western": "Western"}


def _sans_accent(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join("".join(c if c.isalnum() else " " for c in s).split())


def genres_fr(liste):
    return [GENRES_FR.get(_sans_accent(g), str(g)) for g in liste or [] if g]


def _ident(x):
    return x.get("cle") or "%s:%s" % (x.get("type") or "movie", x.get("tmdb_id"))


def _est_le_film(x, film):
    tmdb = str((film or {}).get("tmdb") or "")
    return bool(tmdb) and x.get("type", "movie") == "movie" and str(x.get("tmdb_id")) == tmdb


def lire_film(film):
    """Film lancé, lu sur la box elle-même (JSON-RPC local, aucun HTTP) : -> {type, tmdb, titre, genres, saga, profil, mpaa}."""
    r = (rpc("VideoLibrary.GetMovieDetails", {"movieid": int(film["movieid"]), "properties": ["genre", "uniqueid", "set", "setid", "title", "mpaa"]}) or {}).get("moviedetails")
    if not r:
        raise RuntimeError("film illisible")
    return {"type": "movie", "tmdb": str((r.get("uniqueid") or {}).get("tmdb") or film.get("tmdb") or "") or None, "titre": r.get("title") or "",
            "genres": genres_fr(r.get("genre")), "saga": int(r.get("setid") or 0) or None, "mpaa": r.get("mpaa") or "",
            "profil": (xbmc.getInfoLabel("System.ProfileName") or "").strip()}


def bandes_choisies(m, film=None, nombre=None, exclure=False):
    """LA liste de bandes-annonces de toute la séance. film = {"movieid": n[, "tmdb"]} : choix assorti au film lancé (bandes_annonces.choisir) parmi les
    bandes DÉJÀ présentes du manifeste en cache ; sans film (séance libre, menu, épisode) : liste hebdomadaire. Réglage « assorties » coupé, erreur, lenteur
    (> BUDGET_CHOIX) ou module illisible : liste de 1.3.0 (exclure=True : sans le film lancé, comme « Séance » à la demande). Résultat gardé dans etat.json
    avec la semaine et le film : main.py et service.py voient la MÊME liste. Profil Enfants : aucune séance."""
    n = max(1, min(6, nombre or 4)) if nombre else None
    def hebdo():
        return [x for x in bandes(m) if not (exclure and _est_le_film(x, film))][:n] if exclure else bandes(m, n)
    if not film:
        return bandes(m, n)
    if profil_enfants():
        return []
    if not reglage_bool("assorties", True):
        return hebdo()
    try:
        t0 = time.time()
        cle_film, semaine, tous = "movieid:%s" % film.get("movieid"), (m or {}).get("semaine"), bandes(m)
        par_id = {_ident(x): x for x in tous}
        memo = lire("etat.json", {}).get("choix") or {}
        if memo.get("semaine") == semaine and memo.get("film") == cle_film and memo.get("nombre") == n and memo.get("cles") and all(c in par_id for c in memo["cles"]):
            return [par_id[c] for c in memo["cles"]]
        import bandes_annonces as B                                   # copie identique de scripts/lot_seance (résolue ici : module illisible = repli)
        f = lire_film(film)
        if time.time() - t0 > BUDGET_CHOIX:
            raise TimeoutError("lecture du film trop lente")
        copies = [dict(x, present=True, genres=genres_fr(x.get("genres")), _o=x) for x in tous]
        ctx = {"recentes": lire("etat.json", {}).get("recentes") or [], "age_public": AGE_FAMILLE if set(f["genres"]) & {"Familial", "Animation"} else 18, "hebdo": copies[:n]}
        r = B.choisir(f, copies, ctx, n or 4, "%s|%s" % (semaine, cle_film), [f["profil"]])
        if r.get("motif"):
            raise ValueError(r["motif"])
        if time.time() - t0 > BUDGET_CHOIX:
            raise TimeoutError("choix trop lent")
        pris = list(r.get("bandes") or [])
        manque = (n or 4) - len(pris)
        if pris and manque > 0:                                       # « nombre » reste tenu : complété par la semaine (mêmes filtres), l'assorti au plus près du film
            deja = {_ident(x) for x in pris}
            pris = [x for x in B.filtrer(copies, f, ctx)[0] if _ident(x) not in deja][:manque] + pris
            pris.sort(key=B.mode)                                     # SDR d'abord (pas de bascule HDMI), ordre gardé sinon
        sel = [x["_o"] for x in pris]
        if not sel:                                                   # tout écarté (films vus, bande du film lancé…) : hebdomadaire sans le film, pas zéro bande
            return [x for x in tous if not _est_le_film(x, f)][:n]
        e = lire("etat.json", {})
        e["choix"] = {"semaine": semaine, "film": cle_film, "nombre": n, "cles": [_ident(x) for x in sel]}
        ecrire("etat.json", e)
        log("bandes assorties à « %s » : %s" % (f["titre"], ", ".join(_ident(x) for x in sel)))
        return sel
    except Exception as e:
        log("choix des bandes-annonces : %s (%s) : liste hebdomadaire" % (type(e).__name__, e), xbmc.LOGWARNING)
        return hebdo()


def station_joignable(m, delai=0.8):
    """Test TCP du port SMB de la station (445) : borne le temps de décision quand la station est éteinte."""
    try:
        hote = urllib.parse.urlsplit(bandes(m)[0]["chemin_smb"]).hostname
        with socket.create_connection((hote, 445), timeout=delai):
            return True
    except Exception:
        return False


def dossier_local():
    d = (addon().getSetting("dossier_local") or "/storage/seance-clips/").strip()
    return d if d.endswith("/") else d + "/"


def chemin_clip(clip):
    """Copie locale de la box d'abord (synchronisée par scripts/seance-clips-box.sh : marche station éteinte), sinon Samba.
    Le chemin relatif sous clips/ est conservé (ex. demos/dolby-amaze.mkv)."""
    smb = (clip or {}).get("chemin_smb") or ""
    rel = smb.split("/clips/", 1)[1] if "/clips/" in smb else ""
    if rel:
        loc = dossier_local() + rel
        try:
            if xbmcvfs.exists(loc):
                return loc
        except Exception:
            pass
    return smb


def est_local(chemin):
    return bool(chemin) and not chemin.startswith(("smb://", "nfs://", "http://", "https://"))


# ---------------------------------------------------------------- semaine et état « vue »
def periode_ok(m):
    """La séance du manifeste est proposable aujourd'hui : manifeste récent, jour réglé atteint (mercredi par défaut)."""
    if not m or not m.get("semaine") or not m.get("mercredi"):
        return False
    try:
        mer = datetime.date(*[int(x) for x in m["mercredi"].split("-")])
    except (ValueError, TypeError):
        return False
    jour = reglage_int("jour", 2)                     # 0 = lundi … 6 = dimanche
    debut = mer + datetime.timedelta(days=(jour - 2) % 7)
    auj = datetime.date.today()
    return debut <= auj <= mer + datetime.timedelta(days=13) and time.time() - m.get("_recu", time.time()) < MANIFESTE_MAX_AGE


def deja_vue(m):
    return lire("etat.json", {}).get("semaine_vue") == (m or {}).get("semaine")


def marquer_vue(m):
    e = lire("etat.json", {})
    e.update(semaine_vue=m.get("semaine"), vue_le=int(time.time()))
    c = e.get("choix") or {}
    if c.get("semaine") == m.get("semaine") and isinstance(c.get("cles"), list):       # bandes de cette séance : écartées des prochaines (liste bornée)
        e["recentes"] = (c["cles"] + [x for x in e.get("recentes") or [] if x not in c["cles"]])[:RECENTES_MAX]
    ecrire("etat.json", e)


def rejouer():
    e = lire("etat.json", {})
    e.pop("semaine_vue", None)
    ecrire("etat.json", e)


# ---------------------------------------------------------------- JSON-RPC (sur la box elle-même)
def rpc(methode, params=None):
    r = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params or {}})))
    if "error" in r:
        raise RuntimeError("%s : %s" % (methode, r["error"].get("message")))
    return r.get("result")


# ---------------------------------------------------------------- liste de lecture
def element(x, rang, total):
    titre = "%s · %s" % (NOM, x.get("titre") or "")
    li = xbmcgui.ListItem(label=x.get("titre") or "", path=x["chemin_smb"], offscreen=True)
    tag = li.getVideoInfoTag()
    tag.setTitle(titre)
    tag.setMediaType("video")
    tag.setPlot("%s\n%s · %s%s" % (x.get("evenement") or "", x.get("version") or "", x.get("resolution") or "",
                                  (" " + x["hdr"]) if x.get("hdr") and x.get("hdr") != "SDR" else ""))
    tag.setTagLine("Bande-annonce %d/%d" % (rang, total))
    art = {}
    if x.get("affiche"):
        art.update(poster=x["affiche"], thumb=x["affiche"])
    if x.get("fond"):
        art.update(fanart=x["fond"], landscape=x["fond"])
    li.setArt(art)
    li.setProperty("seance.cinema", "1")
    li.setProperty("seance.tmdb", str(x.get("tmdb_id") or ""))
    li.setProperty("seance.type", x.get("type") or "movie")
    li.setContentLookup(False)
    return li


def ajouter_a_liste(x):
    try:
        r = appeler("/api/ma-liste", {"action": "ajouter", "type": x.get("type") or "movie", "tmdb": int(x.get("tmdb_id")), "profil": "parent"}, delai=8)
        return bool(r.get("ok")), "« %s » ajouté à Ma liste" % x.get("titre") if r.get("ok") else (r.get("message") or "Échec")
    except Exception as e:
        return False, "Service injoignable (%s)" % type(e).__name__


def prevenir(x):
    try:
        r = appeler("/api/pour-toi/action", {"action": "prevenir", "type": x.get("type") or "movie", "tmdb": int(x.get("tmdb_id")), "profil": "parent"}, delai=15)
        return bool(r.get("ok")), r.get("message") or ("C'est noté" if r.get("ok") else "Échec")
    except Exception as e:
        return False, "Service injoignable (%s)" % type(e).__name__


def notifier(msg, duree=4000, icone=None):
    xbmcgui.Dialog().notification(NOM, msg, icone or addon().getAddonInfo("icon"), duree, False)
