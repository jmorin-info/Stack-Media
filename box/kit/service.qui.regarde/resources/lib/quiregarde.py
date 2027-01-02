# -*- coding: utf-8 -*-
"""Logique de service.qui.regarde sans fenêtre (testable hors Kodi) : appels à la station, nettoyage des réponses, règle d'ouverture.

Contrat (côté station) : GET / POST /api/tv/profil de media-demandes (« Profils du foyer », 24/12/2026, profils-box-20261224) :
- GET  -> {"ok":true,"profil","nom","enfant","choisi","depuis","par","retour_auto","retour_h","profils":[{id,nom,teinte,enfant}]} ;
- POST {"profil":"<id>","par":"box"} (corps JSON) -> 200 même objet ; 404 profil inconnu ; 415 corps non JSON ; 403 ; 401 hors réseau.
- Sans identifiant depuis le réseau de la maison : AUCUN jeton n'est envoyé ni lu par cet add-on.
Règles de robustesse : délais courts (GET 2 s, POST 3 s) ; station injoignable = plus aucune requête automatique pendant 5 min,
une seule ligne d'information au journal ; jamais d'exception qui remonte ; jamais d'adresse ni de corps de réponse au journal.
Le profil Kodi n'est JAMAIS changé : seul « qui regarde » (profil de données de la station) l'est."""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

try:
    import xbmc
    import xbmcaddon
except ImportError:                      # banc de test sans bouchons
    xbmc = xbmcaddon = None
try:
    import xbmcvfs
except ImportError:
    xbmcvfs = None

ADDON_ID = "service.qui.regarde"
ROUTE = "/api/tv/profil"
DELAI_LIRE = 2.0
DELAI_CHOISIR = 3.0
MUET_S = 300                 # station injoignable : plus aucune requête automatique pendant 5 min
AUTO_ECART_S = 1800          # ouverture automatique : au plus une fois par 30 min
PAR_BOX, PAR_AUTO = "box", "box-auto"
ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,23}$")
TEINTE_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
PHOTO_RE = re.compile(r"^[0-9a-f]{10}\Z")      # 1.1.0 : empreinte de la photo de profil (page « Mes demandes »)
ROUTE_PHOTO = "/w/profils/photo"
PHOTOS = "special://profile/addon_data/service.qui.regarde/photos"
PHOTO_MAX = 150 * 1024
PHOTOS_S = 2.0               # temps total laissé aux photos avant d'ouvrir la fenêtre ; au-delà : l'initiale
TEINTE_DEFAUT = "#4A5A6E"    # ardoise (palette de la direction de design)
MAX_PROFILS = 12             # le contrat en prévoit 8 au plus : marge, jamais une liste sans fin
CFG_HOME = "special://masterprofile/profiles/home/addon_data/plugin.video.mes.demandes/settings.xml"
CACHE = "special://profile/addon_data/service.qui.regarde/dernier.json"
_L = threading.Lock()
_ETAT = {"muet_jusqua": 0.0, "origine_dite": ""}


def log(m, niveau=None):
    if xbmc is not None:
        xbmc.log("[%s] %s" % (ADDON_ID, m), xbmc.LOGINFO if niveau is None else niveau)


def _debug(m):
    if xbmc is not None:
        log(m, xbmc.LOGDEBUG)


# ---------------------------------------------------------------- adresse de la station
def _reglage(addon_id, cle):
    try:
        return (xbmcaddon.Addon(addon_id).getSetting(cle) or "").strip()
    except Exception:
        return ""


def _lire_home():
    """Adresse de « Mes demandes » du profil home : LECTURE SEULE de son settings.xml (jamais écrit). Seule la clé service_url est lue."""
    try:
        chemin = xbmcvfs.translatePath(CFG_HOME) if xbmcvfs is not None else ""
        if chemin and os.path.isfile(chemin):
            with open(chemin, "rb") as f:
                racine = ET.fromstring(f.read())
            for x in racine.iter("setting"):
                if x.get("id") == "service_url":
                    v = x.get("value") if x.get("value") is not None else x.text      # format 1 (value=) ou 2 (texte)
                    return (v or "").strip()
    except Exception as e:
        _debug("réglages du profil home illisibles : %s" % type(e).__name__)
    return ""


def adresse_valide(base):
    return bool(re.match(r"^https?://[^/\s]+", base or ""))


def adresse():
    """-> adresse de la station (http://<serveur>:8480) : réglage de l'add-on, sinon « Mes demandes » du profil courant, sinon
    celui du profil home (lecture seule). Seule l'ORIGINE est journalisée, une fois ; jamais l'adresse."""
    for origine, lire in (("service", lambda: _reglage(ADDON_ID, "adresse")),
                          ("profil courant", lambda: _reglage("plugin.video.mes.demandes", "service_url")),
                          ("profil home", _lire_home)):
        base = lire()
        if adresse_valide(base):
            if _ETAT["origine_dite"] != origine:
                _ETAT["origine_dite"] = origine
                log("adresse de la station : réglages %s" % {"service": "de l'add-on", "profil courant": "de « Mes demandes »",
                                                            "profil home": "de « Mes demandes » du profil home (lecture seule)"}[origine])
            return base.rstrip("/")
    return ""


# ---------------------------------------------------------------- appels
def station_muette():
    return time.time() < _ETAT["muet_jusqua"]


def rendre_muette():
    with _L:
        deja = station_muette()
        _ETAT["muet_jusqua"] = time.time() + MUET_S
    if not deja:
        log("station injoignable : profil gardé, nouvel essai dans %d min" % (MUET_S // 60))


def reveiller():
    """Une ouverture à la demande essaie toujours (un appui de quelqu'un vaut bien une requête de 2 s)."""
    _ETAT["muet_jusqua"] = 0.0


def appeler(base, methode, corps=None, delai=DELAI_LIRE):
    """-> (code HTTP, dict). code 0 = station injoignable ou réponse illisible. Jamais d'exception, jamais de jeton envoyé."""
    if not adresse_valide(base):
        return 0, {}
    data = None if corps is None else json.dumps(corps).encode("utf-8")
    req = urllib.request.Request(base.rstrip("/") + ROUTE, method=methode, data=data)
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", "kodi-qui-regarde/1.0")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=delai) as r:
            d = json.loads(r.read(65536).decode("utf-8", "replace") or "{}")
            return r.status, (d if isinstance(d, dict) else {})
    except urllib.error.HTTPError as e:          # la station répond : elle n'est pas rendue muette
        _debug("HTTP %s sur %s" % (e.code, ROUTE))
        try:
            d = json.loads(e.read(65536).decode("utf-8", "replace") or "{}")
        except Exception:                        # 401 : texte, pas du JSON
            d = {}
        finally:
            e.close()
        return e.code, (d if isinstance(d, dict) else {})
    except (urllib.error.URLError, OSError, ValueError) as e:
        _debug("appel %s : %s" % (ROUTE, type(e).__name__))
        rendre_muette()
        return 0, {}
    except Exception as e:                       # filet
        _debug("appel %s : %s" % (ROUTE, type(e).__name__))
        return 0, {}


def _txt(v, n=40):
    return v.strip()[:n] if isinstance(v, str) else ""


def nettoyer(d):
    """Réponse de GET (ou POST 200) -> état propre, ou None si inexploitable. Les profils mal formés sont ignorés un à un."""
    if not isinstance(d, dict) or d.get("ok") is not True:
        return None
    profils, vus = [], set()
    for p in d.get("profils") if isinstance(d.get("profils"), list) else []:
        if not isinstance(p, dict):
            continue
        pid, nom = p.get("id"), _txt(p.get("nom"), 20)
        if not isinstance(pid, str) or not ID_RE.match(pid) or pid in vus or not nom:
            continue
        teinte = p.get("teinte") if isinstance(p.get("teinte"), str) and TEINTE_RE.match(p.get("teinte")) else TEINTE_DEFAUT
        vus.add(pid)
        photo = p.get("photo") if isinstance(p.get("photo"), str) and PHOTO_RE.match(p.get("photo")) else ""
        profils.append({"id": pid, "nom": nom, "teinte": teinte.upper(), "enfant": p.get("enfant") is True, "photo": photo})
        if len(profils) >= MAX_PROFILS:
            break
    actif = d.get("profil") if isinstance(d.get("profil"), str) else ""
    if not profils or actif not in vus:
        return None
    choisi = d.get("choisi") if isinstance(d.get("choisi"), str) else None
    depuis = d.get("depuis") if isinstance(d.get("depuis"), (int, float)) and not isinstance(d.get("depuis"), bool) else None
    return {"profil": actif, "nom": next(p["nom"] for p in profils if p["id"] == actif), "choisi": choisi, "depuis": depuis,
            "par": _txt(d.get("par"), 20), "retour_auto": d.get("retour_auto") is True, "profils": profils}


def lire(base, delai=DELAI_LIRE):
    """-> (état nettoyé ou None, code). Ne passe rien au journal hors de l'état de la station."""
    code, d = appeler(base, "GET", delai=delai)
    etat = nettoyer(d) if code == 200 else None
    if code == 200 and etat is None:
        log("réponse inattendue de la station : ignorée")
    return etat, code


def choisir(base, pid, par=PAR_BOX, delai=DELAI_CHOISIR):
    """POST du choix. -> (ok, état nettoyé ou None, code, message court pour l'écran)."""
    if not isinstance(pid, str) or not ID_RE.match(pid):
        return False, None, 0, "Profil inconnu."
    code, d = appeler(base, "POST", {"profil": pid, "par": par}, delai=delai)
    if code == 200:
        etat = nettoyer(d)
        return etat is not None, etat, code, ""
    if code == 404:
        return False, None, code, "Profil inconnu de la station."
    if code == 0:
        return False, None, code, "Station injoignable : profil inchangé."
    return False, None, code, "Choix refusé par la station (%d)." % code


# ---------------------------------------------------------------- photos de profil (1.1.0)
def _dossier_photos():
    try:
        return xbmcvfs.translatePath(PHOTOS) if xbmcvfs is not None else ""
    except Exception:
        return ""


def photo_locale(p, dossier=None):
    """-> chemin de la photo déjà copiée ici, ou "" (l'initiale reste alors affichée)."""
    dossier = dossier or _dossier_photos()
    if not dossier or not p.get("photo"):
        return ""
    f = os.path.join(dossier, "%s-%s.jpg" % (p["id"], p["photo"]))
    return f if os.path.isfile(f) else ""


def copier_photos(base, etat, dossier=None, budget=PHOTOS_S):
    """Copie les photos qui manquent et retire celles qui ne servent plus. Une photo qui ne vient pas : l'initiale, rien d'autre ; la station n'est pas rendue muette."""
    dossier = dossier or _dossier_photos()
    if not dossier or etat is None or not adresse_valide(base):
        return
    fin = time.time() + budget
    try:
        os.makedirs(dossier, exist_ok=True)
        for p in etat["profils"]:
            reste = fin - time.time()
            if not p["photo"] or photo_locale(p, dossier) or reste <= 0.05:
                continue
            try:
                req = urllib.request.Request("%s%s?id=%s&v=%s" % (base.rstrip("/"), ROUTE_PHOTO, p["id"], p["photo"]), headers={"User-Agent": "kodi-qui-regarde/1.1"})
                with urllib.request.urlopen(req, timeout=min(1.0, reste)) as r:
                    b = r.read(PHOTO_MAX + 1)
                if len(b) > PHOTO_MAX or b[:2] != b"\xff\xd8" or b[-2:] != b"\xff\xd9":
                    continue
                f = os.path.join(dossier, "%s-%s.jpg" % (p["id"], p["photo"]))
                tmp = "%s.%d.tmp" % (f, threading.get_ident())      # le service et la fenêtre peuvent copier en même temps
                with open(tmp, "wb") as g:
                    g.write(b)
                os.replace(tmp, f)
            except Exception as e:
                _debug("photo de profil : %s" % type(e).__name__)
        garde = {"%s-%s.jpg" % (p["id"], p["photo"]) for p in etat["profils"] if p["photo"]}
        for n in os.listdir(dossier):
            if n.endswith(".jpg") and n not in garde:
                os.remove(os.path.join(dossier, n))
    except OSError as e:
        _debug("photos de profil : %s" % type(e).__name__)


# ---------------------------------------------------------------- présentation
def couleur_kodi(teinte):
    """#D4A54A -> FFD4A54A (format AARRGGBB de Kodi)."""
    t = teinte if isinstance(teinte, str) and TEINTE_RE.match(teinte) else TEINTE_DEFAUT
    return "FF" + t[1:].upper()


def clair(teinte):
    """Même seuil que la page (profils.js) : texte foncé sur une teinte claire, blanc sinon."""
    t = teinte if isinstance(teinte, str) and TEINTE_RE.match(teinte) else TEINTE_DEFAUT
    n = int(t[1:], 16)
    r, g, b = n >> 16, (n >> 8) & 255, n & 255
    return (0.299 * r + 0.587 * g + 0.114 * b) > 150


def couleur_initiale(teinte):
    return "FF15100A" if clair(teinte) else "FFFFFFFF"


def initiale(nom):
    nom = (nom or "").strip()
    return nom[0].upper() if nom else "?"


def bonjour(nom):
    return "Bonjour %s" % nom


# ---------------------------------------------------------------- règle d'ouverture automatique
def faut_ouvrir(etat, maintenant, derniere_auto, lecture, auto_actif=True):
    """-> (bool, raison). Ouvre la fenêtre de lui-même seulement si :
    - l'ouverture automatique est permise (réglage) ;
    - aucune lecture (pause comprise) ;
    - pas d'ouverture automatique depuis AUTO_ECART_S ;
    - la station dit que personne n'a choisi depuis longtemps : retour_auto (dernier choix expiré, règle du contrat § 4 d)
      ou choisi null (personne n'a encore jamais choisi)."""
    if not auto_actif:
        return False, "ouverture automatique coupée"
    if lecture:
        return False, "lecture en cours"
    if etat is None:
        return False, "station injoignable ou réponse inattendue"
    if maintenant - (derniere_auto or 0) < AUTO_ECART_S:
        return False, "déjà proposé il y a moins de %d min" % (AUTO_ECART_S // 60)
    if etat.get("retour_auto"):
        return True, "dernier choix expiré"
    if etat.get("choisi") is None:
        return True, "personne n'a encore choisi"
    return False, "choix en cours (%s)" % (etat.get("par") or "?")


# ---------------------------------------------------------------- dernier état connu (aucun secret : profils publics du foyer)
def _chemin_cache():
    try:
        return xbmcvfs.translatePath(CACHE) if xbmcvfs is not None else ""
    except Exception:
        return ""


def garder(etat, chemin=None):
    chemin = chemin or _chemin_cache()
    if not chemin or etat is None:
        return
    try:
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        tmp = chemin + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(dict(etat, lu=int(time.time())), f, ensure_ascii=False)
        os.replace(tmp, chemin)
    except Exception as e:
        _debug("dernier état non gardé : %s" % type(e).__name__)


def dernier(chemin=None):
    chemin = chemin or _chemin_cache()
    try:
        with open(chemin, encoding="utf-8") as f:
            d = json.load(f)
        e = nettoyer(dict(d, ok=True))
        if e is not None:
            e["lu"] = d.get("lu")
        return e
    except Exception:
        return None


# ---------------------------------------------------------------- propriétés de l'accueil (lues par l'habillage)
PROPS = ("Id", "Nom", "Initiale", "Teinte", "TexteInitiale", "Enfant", "Etat", "Photo")


def proprietes(etat, joignable=True):
    """-> {propriété: valeur} posées sur Window(Home) sous le préfixe QuiRegarde. (vide si aucun état connu)."""
    if etat is None:
        return {k: "" for k in PROPS}
    p = next((x for x in etat["profils"] if x["id"] == etat["profil"]), {"teinte": TEINTE_DEFAUT, "enfant": False})
    return {"Id": etat["profil"], "Nom": etat["nom"], "Initiale": initiale(etat["nom"]), "Teinte": couleur_kodi(p["teinte"]),
            "TexteInitiale": couleur_initiale(p["teinte"]), "Enfant": "1" if p.get("enfant") else "",
            "Etat": "ok" if joignable else "ancien", "Photo": photo_locale(p)}
