# -*- coding: utf-8 -*-
"""choix_alldebrid : « Versions sur AllDebrid » (debrid-choix-versions-20270102, demande du propriétaire du 02/01) : choisir soi-même, sur la fiche,
la version d'un film ou d'une série à prendre dans le montage AllDebrid. Stdlib seule.

Ce module ne cherche rien et ne touche pas aux fichiers : il lit le relevé de l'outil (releve.json, recopié par
scripts/qualite/debrid-ajout-manuel.py à chaque passage dans /data/debrid-choix) et écrit UN choix dans choix.json (même dossier, DEBRID_AJOUT_ETAT).
Au passage suivant, l'outil rattache l'élément choisi ; l'ancien lien est retiré par Radarr/Sonarr lors du nouvel import (jamais de
suppression dans /mnt/debrid).

Routes : GET  /w/choix-alldebrid?type=movie|tv&tmdb=N   -> {ok, cle, mode, choisi, candidats: [{element, nom, qualite, son, taille_go, choisi}]}
         POST /w/choix-alldebrid {type, tmdb, element}   -> {ok, message} ; element vide : retire le choix (retour au choix automatique)
Garde : profil adulte connu seulement (ni enfant, ni invité « inv- », ni profil Enfants) ; en-tête X-Essai-Navigateur : rien n'est écrit ;
jeton CSRF comme les autres POST (tv.csrf_ok)."""
import json, os, re, sys, threading, time, urllib.parse

CTX = {}
# revue-code-20270102 : dossier de données de la page (/data = config/demandes/data sur l'hôte). /var/lib/media-debrid-ajout n'est pas monté
# dans le conteneur : l'outil y recopie releve.json (debrid-ajout-manuel.py, copier_page) et lit choix.json ici.
ETAT = os.environ.get("DEBRID_AJOUT_ETAT", "/data/debrid-choix")
RELEVE = os.path.join(ETAT, "releve.json")
CHOIX = os.path.join(ETAT, "choix.json")
APP = {"movie": "radarr", "tv": "sonarr"}
RX_ELT = re.compile(r"^[\w.+ '()\[\]&,-]{1,300}$")
RX_CLE = re.compile(r"^(?:film|serie):\d{1,9}$")
_VERROU = threading.Lock()     # revue-code-20270102 : serveur à fils : deux choix en même temps ne s'écrasent plus (lire, modifier, écrire sous verrou)


def init(ctx):
    CTX.update(ctx or {})
    try:                                                     # la page crée le dossier d'échange : l'outil de la station n'y fait que recopier
        os.makedirs(ETAT, exist_ok=True)
    except OSError as x:
        CTX.get("log", print)("choix_alldebrid : dossier %s : %s" % (ETAT, type(x).__name__))


def mod(n):
    return sys.modules.get(n)


def _entier(v, lo, hi):
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if lo <= n <= hi else None


def _lire(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def groupe_pour(type_, tmdb):
    """Le groupe (candidats, choisi, mode) du titre, lu dans le relevé ; None si le titre n'est pas dans le montage."""
    rel = _lire(RELEVE)
    if not isinstance(rel, dict) or not isinstance(rel.get("elements"), list):
        return None
    for e in rel["elements"]:
        if isinstance(e, dict) and e.get("app") == APP[type_] and str(e.get("tmdb")) == str(tmdb) and isinstance(e.get("groupe"), dict):
            return e["groupe"]
    return None


def profil_adulte():
    """Vrai seulement pour un profil adulte connu. Invité, enfant, profil Enfants, ou profil inconnu : faux (échec fermé)."""
    f = mod("foyer")
    if f is None:
        return False
    p = str(f.qui() or "").strip().lower()
    try:
        return bool(p) and f.connu(p) and not f.enfant(p) and not p.startswith("inv-") and p != "enfants"
    except Exception:
        return False


def _ecrire_choix(c):
    os.makedirs(ETAT, exist_ok=True)
    tmp = "%s.%d.%d.tmp" % (CHOIX, os.getpid(), threading.get_ident())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.chmod(tmp, 0o644)
    os.replace(tmp, CHOIX)


def poser(corps, profil):
    """Un choix par titre : {"choix": {"film:<id>"|"serie:<id>": {...}}}. Cle = celle du relevé (groupe.cle)."""
    type_ = corps.get("type")
    tmdb = _entier(corps.get("tmdb"), 1, 999999999)
    if type_ not in APP or not tmdb:
        return {"ok": False, "message": "Titre inconnu."}
    g = groupe_pour(type_, tmdb)
    if g is None:
        return {"ok": False, "message": "Ce titre n'est pas dans les versions connues en streaming (liste absente ou trop ancienne)."}
    cle = g.get("cle")
    if not isinstance(cle, str) or not RX_CLE.match(cle):
        return {"ok": False, "message": "Ce titre n'est pas dans les versions connues en streaming (liste absente ou trop ancienne)."}
    element = corps.get("element") or ""
    if element and (not isinstance(element, str) or not RX_ELT.match(element)):
        return {"ok": False, "message": "Version inconnue."}
    with _VERROU:
        return _poser(g, cle, element, profil)


def _poser(g, cle, element, profil):
    actuel = _lire(CHOIX)
    choix = dict(actuel.get("choix") or {}) if isinstance(actuel, dict) and isinstance(actuel.get("choix"), dict) else {}
    if not element:
        choix.pop(cle, None)
        _ecrire_choix({"choix": choix})
        return {"ok": True, "message": "Choix retiré : la version automatique est reprise au prochain passage."}
    if element not in [c.get("element") for c in g.get("candidats") or []]:
        return {"ok": False, "message": "Cette version ne fait pas partie des versions de ce titre."}
    choix[cle] = {"element": element, "le": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "par": profil}
    _ecrire_choix({"choix": choix})
    return {"ok": True, "message": "Version retenue. Elle sera prise en compte au prochain passage de la station (environ une heure)."}


def route(h, meth, chemin):
    if chemin != "/w/choix-alldebrid":
        return False
    if not h.exiger_web():
        return True
    try:
        if meth == "GET":
            q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).items()}
            tmdb = _entier(q.get("tmdb"), 1, 999999999)
            if q.get("type") not in APP or not tmdb:
                h.envoyer(400, {"ok": False, "message": "type=movie|tv&tmdb=<identifiant>"})
                return True
            g = groupe_pour(q["type"], tmdb)
            if g is None:
                h.envoyer(200, {"ok": True, "candidats": [], "montage": False})
            else:
                h.envoyer(200, {"ok": True, "montage": True, "cle": g.get("cle"), "mode": g.get("mode"), "egalite": bool(g.get("egalite")),
                                "choisi": g.get("choisi") or [], "candidats": g.get("candidats") or []})
        elif meth == "POST":
            if not mod("tv").csrf_ok(h):
                h.envoyer(403, {"ok": False, "message": "requête refusée"})
            elif h.headers.get("X-Essai-Navigateur") == "1":
                h.envoyer(200, {"ok": False, "essai": True, "message": "Essai : rien n'est retenu."})
            elif h.profil_impose() == "enfants" or not profil_adulte():
                h.envoyer(403, {"ok": False, "message": "Seul un profil adulte peut choisir la version."})
            else:
                c = h.corps_json() or {}
                h.envoyer(200, poser(c, str(mod("foyer").qui() or "")))
        else:
            h.envoyer(405, {"ok": False})
    except Exception as x:
        if type(x).__name__ == "CorpsInvalide":
            raise
        CTX.get("log", print)("choix_alldebrid : %s" % type(x).__name__)
        h.envoyer(502, {"ok": False, "message": "Le choix n'a pas pu être enregistré pour l'instant."})
    return True
