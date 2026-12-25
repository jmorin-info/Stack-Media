# -*- coding: utf-8 -*-
"""push : notifications de l'application sur le téléphone, côté page (push-20261225 ; stdlib seule, chargé par serveur.py).
La page ne chiffre et n'envoie RIEN : elle range l'abonnement donné par le navigateur (un fichier par profil et par appareil), les
préférences du profil et les demandes d'essai ; l'envoi est fait par la station (scripts/push/). Contrat : plan/ia-autour-20261225/push/CONTRAT.md.

Routes (toutes derrière exiger_web ; écritures : JSON, X-Requested-With: demandes, origine sur liste blanche) :
  GET  /w/push/etat?appareil=<id>   -> {ok, disponible, cle, abonne, appareils, non_lus, preferences}
  POST /w/push/abonner              {abonnement: <PushSubscription.toJSON()>} -> {ok, appareil}
  POST /w/push/desabonner           {appareil}
  POST /w/push/essai                {appareil} : dépose une demande d'essai (une par minute et par appareil)
  POST /w/push/preferences          {types, sonner, calme, resume} : fusionné dans les préférences du profil
Profil Enfants : jamais d'abonnement, jamais de clé rendue. Abonnement accepté seulement depuis l'adresse HTTPS et vers le service de
notifications d'Apple. Toutes les dates sont des nombres (epoch)."""
import hashlib, json, os, re, time, urllib.parse

E = os.environ
RACINE = os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db"))
DOSSIER = os.path.join(RACINE, "push")
NOTIFS = os.path.join(RACINE, "intelligence", "notifications")
HOTE_OK = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)*\.push\.apple\.com$")
ID_OK = re.compile(r"^[0-9a-f]{16}$")
PROFIL_OK = re.compile(r"^[a-z][a-z0-9-]{1,23}$")
B64_OK = re.compile(r"^[A-Za-z0-9_-]{16,200}=*$")
HEURE_OK = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
TYPES = ("sortie", "episode", "arrivee", "montee", "probleme", "info", "date", "annonce", "nuit")
PREFS_DEFAUT = {"types": {"sortie": True, "episode": True, "arrivee": True, "montee": True, "probleme": True, "info": False, "date": True, "annonce": True, "nuit": True},
                "calme": {"debut": "23:00", "fin": "07:30"},
                "sonner": {"sortie": True, "episode": True, "arrivee": False, "montee": False, "probleme": True, "info": False, "date": False, "annonce": False, "nuit": False},
                "resume": {"actif": True, "heure": "07:30"}}
MAX_APPAREILS = 6


def _lire(chemin, defaut):
    try:
        with open(chemin, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, type(defaut)) else defaut
    except (OSError, ValueError, RecursionError):
        return defaut


def _epoch(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and 0 < x < 1e11 else 0


def _ecrire(chemin, d, mode=0o600):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = "%s.tmp%d" % (chemin, os.getpid())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, chemin)


def _dossier(profil):
    return os.path.join(DOSSIER, "abonnements", profil)


def _appareils(profil):
    try:
        return sorted(n[:-5] for n in os.listdir(_dossier(profil)) if n.endswith(".json") and ID_OK.match(n[:-5]))
    except OSError:
        return []


def preferences(profil):
    d = _lire(os.path.join(NOTIFS, "preferences", profil + ".json"), {})
    p = {}
    for bloc, defaut in PREFS_DEFAUT.items():
        lu = d.get(bloc) if isinstance(d.get(bloc), dict) else {}
        p[bloc] = {k: (lu[k] if type(lu.get(k)) is type(v) else v) for k, v in defaut.items()}
    return p


def regler(profil, c, maintenant=None):
    """Fusionne les réglages reçus dans les préférences du profil (champs inconnus ignorés, les autres champs du fichier gardés)."""
    chemin = os.path.join(NOTIFS, "preferences", profil + ".json")
    d = _lire(chemin, {})
    p = preferences(profil)
    for bloc in ("types", "sonner"):
        for k, v in (c.get(bloc) or {}).items() if isinstance(c.get(bloc), dict) else ():
            if k in TYPES and isinstance(v, bool):
                p[bloc][k] = v
    for bloc, cles in (("calme", ("debut", "fin")), ("resume", ("heure",))):
        for k in cles:
            v = (c.get(bloc) or {}).get(k) if isinstance(c.get(bloc), dict) else None
            if isinstance(v, str) and HEURE_OK.match(v):
                p[bloc][k] = v
    if isinstance(c.get("resume"), dict) and isinstance(c["resume"].get("actif"), bool):
        p["resume"]["actif"] = c["resume"]["actif"]
    for k in TYPES:                       # un type qui sonne est forcément affiché dans le centre
        if p["sonner"][k]:
            p["types"][k] = True
    d.update(p, profil=profil, quand=int(maintenant or time.time()))
    _ecrire(chemin, d, 0o644)
    return 200, {"ok": True, "preferences": p}


def _adresse():
    """Adresse sécurisée de l'application (celle qui convient à l'iPhone), d'après les noms admis par la page ; "" si inconnue."""
    for x in E.get("DEMANDES_HOTES_SUPP", "").split(","):
        x = x.strip().lower()
        if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)*\.ts\.net:8484", x):
            return "https://" + x
    return ""


def etat(profil, enfant, appareil):
    if enfant or not PROFIL_OK.match(profil or ""):
        return {"ok": True, "disponible": False, "raison": "enfant" if enfant else "profil"}
    cle = _lire(os.path.join(DOSSIER, "cle-publique.json"), {}).get("cle")
    liste = _appareils(profil)
    journal = _lire(os.path.join(NOTIFS, profil + ".json"), {})
    return {"ok": True, "disponible": bool(cle), "cle": cle or "", "abonne": bool(appareil) and appareil in liste, "appareils": len(liste),
            "adresse": _adresse(), "non_lus": journal.get("non_lus") if isinstance(journal.get("non_lus"), int) else 0, "preferences": preferences(profil)}


def abonner(profil, enfant, abo, origine, maintenant=None):
    if enfant:
        return 403, {"ok": False, "message": "Pas de notifications sur le profil Enfants."}
    if not PROFIL_OK.match(profil or ""):
        return 400, {"ok": False, "message": "Profil inconnu."}
    if not str(origine or "").lower().startswith("https://"):
        return 400, {"ok": False, "message": "Ouvre l'application depuis son adresse sécurisée pour activer les notifications."}
    abo = abo if isinstance(abo, dict) else {}
    adresse, cles = str(abo.get("endpoint") or ""), abo.get("keys") if isinstance(abo.get("keys"), dict) else {}
    try:
        u = urllib.parse.urlsplit(adresse)
        bon = u.scheme == "https" and not u.username and u.port in (None, 443) and HOTE_OK.match((u.hostname or "").lower()) and len(adresse) < 2000
    except ValueError:
        bon = False
    if not bon or not B64_OK.match(str(cles.get("p256dh") or "")) or not B64_OK.match(str(cles.get("auth") or "")):
        return 400, {"ok": False, "message": "Cet appareil ne peut pas recevoir les notifications de l'application."}
    appareil = hashlib.sha256(adresse.encode()).hexdigest()[:16]
    liste = _appareils(profil)
    if appareil not in liste and len(liste) >= MAX_APPAREILS:
        return 409, {"ok": False, "message": "Trop d'appareils pour ce profil : désactive les notifications sur un ancien appareil."}
    chemin = os.path.join(_dossier(profil), appareil + ".json")
    ancien = _lire(chemin, {})
    t = int(maintenant or time.time())
    _ecrire(chemin, {"profil": profil, "endpoint": adresse, "cles": {"p256dh": cles["p256dh"], "auth": cles["auth"]},
                     "origine": origine.rstrip("/"), "cree": ancien.get("cree", t), "vu": t})
    return 200, {"ok": True, "appareil": appareil}


def desabonner(profil, appareil):
    if not PROFIL_OK.match(profil or "") or not ID_OK.match(str(appareil or "")):
        return 400, {"ok": False, "message": "Cette demande n'a pas été comprise."}
    try:
        os.remove(os.path.join(_dossier(profil), appareil + ".json"))
    except OSError:
        pass
    return 200, {"ok": True}


def essai(profil, enfant, appareil, maintenant=None):
    if enfant or not PROFIL_OK.match(profil or "") or not ID_OK.match(str(appareil or "")):
        return 400, {"ok": False, "message": "Cette demande n'a pas été comprise."}
    if appareil not in _appareils(profil):
        return 404, {"ok": False, "message": "Active d'abord les notifications sur cet appareil."}
    t = int(maintenant or time.time())
    chemin = os.path.join(DOSSIER, "essais", "%s--%s.json" % (profil, appareil))
    dernier = os.path.join(DOSSIER, "essais-derniers", "%s--%s.json" % (profil, appareil))   # hors du dossier « essais », que la station surveille
    if t - _epoch(_lire(dernier, {}).get("quand")) < 60:
        return 429, {"ok": False, "message": "Un essai vient d'être demandé : attends une minute."}
    _ecrire(dernier, {"quand": t})
    _ecrire(chemin, {"profil": profil, "appareil": appareil, "quand": t})
    return 200, {"ok": True, "message": "Essai demandé : la notification arrive dans la minute."}


def route(h, meth, chemin):
    """/w/push/* -> True si traité."""
    if not chemin.startswith("/w/push/"):
        return False
    if not h.exiger_web():
        return True
    import foyer
    profil = foyer.qui() or "parent"
    enfant = h.profil_impose() == "enfants" or foyer.enfant(profil)
    if meth == "GET" and chemin == "/w/push/etat":
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(h.path).query))
        appareil = q.get("appareil", "")
        h.envoyer(200, etat(profil, enfant, appareil if ID_OK.match(appareil) else ""))
        return True
    if meth != "POST" or chemin not in ("/w/push/abonner", "/w/push/desabonner", "/w/push/essai", "/w/push/preferences"):
        return False
    if not (h.headers.get("X-Requested-With") == "demandes" and "json" in (h.headers.get("Content-Type") or "") and h.origine_ok()):
        h.envoyer(403, {"ok": False, "message": "Cette demande n'a pas été comprise."})
        return True
    c = h.corps_json() or {}
    if enfant:
        h.envoyer(403, {"ok": False, "message": "Pas de notifications sur le profil Enfants."})
    elif h.headers.get("X-Essai-Navigateur") == "1":      # essai de navigateur : aucun abonnement, aucun réglage, aucun envoi demandé
        h.envoyer(200, {"ok": False, "message": "Essai : rien n'est enregistré."})
    elif chemin == "/w/push/abonner":
        h.envoyer(*abonner(profil, enfant, c.get("abonnement"), h.headers.get("Origin") or ""))
    elif chemin == "/w/push/desabonner":
        h.envoyer(*desabonner(profil, c.get("appareil")))
    elif chemin == "/w/push/essai":
        h.envoyer(*essai(profil, enfant, c.get("appareil")))
    else:
        h.envoyer(*regler(profil, c))
    return True
