"""pwa-suite-20261224 (lot 5) : « Ma façon de regarder », un réglage par profil (gardé sur la station, suit la personne d'un appareil à l'autre).

- Qualité : toujours la meilleure version (règle de la maison, non modifiable, jamais de version allégée).
- Où garder : « streaming » (par défaut : sur le disque seulement à la demande) ou « favoris » (ce que je note « J'adore » est gardé sur le
  disque tout de suite, sans nouvelle question : le choix vaut accord). Appliqué par la page au moment de la note (route habituelle /w/garder-local).
- Édition : décidée (IMAX d'abord, version longue par défaut, version cinéma proposée à côté) : dite, pas réglable ici.

GET  /w/facon          -> {ok, garder: "streaming"|"favoris", qualite, edition}
POST /w/facon {garder} -> {ok}
Profil Enfants : refusé (rien à régler). Fichier : <DEMANDES_ETAT>/../profils/facon.json, {profil: {garder, maj}}.
"""
import json, os, sys, threading, time

DOSSIER = os.path.join(os.path.dirname(os.environ.get("DEMANDES_ETAT", "/data/etat.db")), "profils")
FICHIER = "facon.json"
GARDER = ("streaming", "favoris")
QUALITE = "Toujours la meilleure version (règle de la maison)"
EDITION = "IMAX d'abord, sinon la version longue ; la version cinéma est proposée à côté"
_V = threading.Lock()


def mod(n):
    return sys.modules.get(n)


def _lire():
    try:
        with open(os.path.join(DOSSIER, FICHIER), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def lire(profil):
    p = _lire().get(str(profil or "")) or {}
    g = p.get("garder") if p.get("garder") in GARDER else "streaming"
    return {"ok": True, "garder": g, "qualite": QUALITE, "edition": EDITION}


def ecrire(profil, garder):
    if garder not in GARDER or not profil or profil == "enfants":
        return False
    with _V:
        d = _lire()
        d[str(profil)] = {"garder": garder, "maj": int(time.time())}
        os.makedirs(DOSSIER, exist_ok=True)
        tmp = os.path.join(DOSSIER, FICHIER + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, os.path.join(DOSSIER, FICHIER))
    return True


def _enfants(h):
    fe = sys.modules.get("filtre_enfants")      # pwa-verif-20261226 : cookie, identifiant, en-tête X-Profil ou ?profil=
    return fe.actif(h) if fe else h.profil_impose() == "enfants"


def route(h, meth, chemin):
    if chemin != "/w/facon":
        return False
    if not h.exiger_web():
        return True
    if _enfants(h):
        h.envoyer(200, {"ok": False})
        return True
    f_ = mod("foyer")
    try:
        qui = (f_.qui() if f_ else None) or "parent"
    except Exception:
        qui = "parent"
    if qui == "enfants":
        h.envoyer(200, {"ok": False})
        return True
    if meth == "GET":
        h.envoyer(200, lire(qui))
        return True
    if meth == "POST":
        if not (h.headers.get("X-Requested-With") == "demandes" and "json" in h.headers.get("Content-Type", "") and h.origine_ok()):
            h.envoyer(403, {"ok": False})
            return True
        c = h.corps_json() or {}
        try:
            ok = ecrire(qui, c.get("garder"))
        except OSError:
            ok = False
        h.envoyer(200 if ok else 400, {"ok": ok})
        return True
    h.envoyer(405, {"ok": False})
    return True
