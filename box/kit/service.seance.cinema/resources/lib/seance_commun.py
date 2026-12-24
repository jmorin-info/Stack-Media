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

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

ID = "service.seance.cinema"
NOM = "Séance de la semaine"
PROP = "SeanceCinema."                     # propriétés de la fenêtre Home (10000) : Mode, N, Semaine
MANIFESTE_MAX_AGE = 14 * 86400             # un manifeste de plus de 14 jours (minuterie en panne) n'est plus joué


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
