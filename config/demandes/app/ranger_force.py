# -*- coding: utf-8 -*-
"""bouton-ranger-20270102 : « Ranger quand même » (profil Parent seulement) : film en attente dont le fichier est déjà sur AllDebrid, mais que
la station laisse de côté (pas encore sorti, ou copie de salle). La page DÉPOSE une demande et LIT l'état ; elle n'exécute rien.
Échange avec la station (scripts/qualite/debrid-ranger-demandes.py), dossier /data/ranger-force :
  propositions.json : {genere, films[{cle, radarr_id, titre, element, motifs}]} ; demandes/<id>.json : {id, cle} ; etats/<id>.json.
Dossier demandes/ absent (unité pas installée) : aucun bouton, la route refuse sans rien écrire.
Le client n'envoie que « cle » ; elle doit figurer dans propositions.json. Écriture et gardes : celles de trident_fusion.py.
Route : POST /w/ranger-force {cle}."""
import calendar, json, os, re, secrets, threading, time

import trident_fusion

DOSSIER = os.environ.get("DEMANDES_RANGER_FORCE", "/data/ranger-force")
ROUTE = "/w/ranger-force"
RX_CLE = re.compile(r"^[0-9a-f]{24}$")
MAX_OCTETS = 4096
MAX_PROPOSITIONS = 1 << 20
MAX_EN_ATTENTE = 10
EN_COURS_MAX = 15 * 60      # « en cours » plus vieux : la station a été interrompue, nouvel essai possible
MEMOIRE_S = 2
_LOCK = threading.Lock()
_M = {"t": 0.0, "d": None, "props": {}, "etats": {}}
CTX = {}


def init(ctx):
    CTX.update(ctx)


def actif():
    d = os.path.join(DOSSIER, "demandes")
    return os.path.isdir(d) and not os.path.islink(d)


def _json(f, maxi):
    try:
        if os.path.islink(f) or os.path.getsize(f) > maxi:
            return None
        with open(f, encoding="utf-8") as h:
            d = json.load(h)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError, RecursionError):
        return None


def _ts(s):
    try:
        return calendar.timegm(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return 0


def _lire():
    """(propositions par identifiant de film, dernier état par clé). Jamais d'exception."""
    now = time.time()
    if _M["d"] == DOSSIER and 0 <= now - _M["t"] < MEMOIRE_S:
        return _M["props"], _M["etats"]
    props, etats = {}, {}
    if actif():
        for x in (_json(os.path.join(DOSSIER, "propositions.json"), MAX_PROPOSITIONS) or {}).get("films") or []:
            if isinstance(x, dict) and isinstance(x.get("cle"), str) and RX_CLE.match(x["cle"]) and isinstance(x.get("radarr_id"), int):
                props[x["radarr_id"]] = x
        for rep in ("etats", "demandes"):
            try:
                L = sorted(n for n in os.listdir(os.path.join(DOSSIER, rep)) if n.endswith(".json") and not n.startswith("."))[-500:]
            except OSError:
                L = []
            for n in L:
                d = _json(os.path.join(DOSSIER, rep, n), MAX_OCTETS)
                if d and d.get("id") == n[:-5] and isinstance(d.get("cle"), str):
                    e = dict(d, etat="en_attente", raison="") if rep == "demandes" else d
                    if d["cle"] not in etats or str(etats[d["cle"]]["id"]) <= d["id"]:
                        etats[d["cle"]] = e
    _M.update(t=now, d=DOSSIER, props=props, etats=etats)
    return props, etats


def oublier():
    _M.update(t=0.0, d=None)


def films():
    """Identifiants Radarr des films qui attendent une décision (gardés dans « Mes demandes » même anciens)."""
    return _lire()[0].keys()


LISIBLE = [(r"2160p|4k|uhd", "4K"), (r"1080p", "1080p"), (r"720p", "720p"), (r"dcp", "copie numérique de cinéma"), (r"cam|hdcam|camrip", "filmé en salle"),
           (r"ts|hdts|telesync|tc|hdtc|telecine", "copie d'écran de cinéma"), (r"bluray|blu-ray|bdrip|brrip|remux", "Blu-ray"), (r"web|web-dl|webdl|webrip", "version web"),
           (r"dv|dovi", "Dolby Vision"), (r"hdr|hdr10|hdr10\+|hdr10plus", "HDR"), (r"atmos", "Atmos"), (r"multi", "plusieurs langues"),
           (r"french|truefrench|vff|vf|vfq|vf2|vfi", "français"), (r"vostfr|subfrench", "sous-titré en français")]


def lisible(nom):
    """Nom du fichier -> ce qu'il annonce, en mots (aucun nom de fichier à l'écran : règle de la page)."""
    mots = set(re.split(r"[ ._\[\]()]+", str(nom or "").lower()))
    mots |= {m.rsplit("-", 1)[0] for m in mots if "-" in m}
    return " · ".join(t for r, t in LISIBLE if any(re.fullmatch(r, m) for m in mots)) or "son nom ne dit rien de la qualité"


def info(radarr_id):
    """-> {cle, fichier (en mots), motifs, bouton, etat, libelle, raison} ou None."""
    props, etats = _lire()
    p = props.get(radarr_id)
    if not p:
        return None
    e = etats.get(p["cle"]) or {}
    et, raison = e.get("etat"), re.sub(r"\s+", " ", str(e.get("raison") or "")).strip()[:300]
    if et == "en_cours" and time.time() - _ts(e.get("maj")) > EN_COURS_MAX:
        et, raison = "erreur", "La station a été interrompue."
    return {"cle": p["cle"], "fichier": lisible(p.get("element")), "motifs": [m for m in p.get("motifs") or [] if m in ("sortie", "source")],
            "bouton": et not in ("en_attente", "en_cours", "fait"), "etat": et, "raison": raison,
            "libelle": {"en_attente": "Rangement demandé", "en_cours": "Rangement en cours", "fait": "Rangé", "refus": "Rangement impossible",
                        "erreur": "Échec du rangement"}.get(et, "")}


def deposer(cle):
    """-> (code HTTP, corps). Un seul fichier écrit au plus."""
    if not actif():
        return 200, {"ok": False, "refuse": True, "message": "« Ranger quand même » n'est pas encore installé sur la station."}
    if not isinstance(cle, str) or not RX_CLE.match(cle):
        return 400, {"ok": False, "message": "Cette demande n'a pas été comprise."}
    with _LOCK:
        oublier()
        rid = next((i for i, p in _lire()[0].items() if p["cle"] == cle), None)
        if rid is None:
            return 200, {"ok": False, "refuse": True, "message": "Ce fichier n'attend plus de décision."}
        i = info(rid)
        if not i["bouton"]:
            return 200, {"ok": True, "deja": True, "ranger": i, "message": "Déjà demandé : la station s'en occupe."}
        rep = os.path.join(DOSSIER, "demandes")
        try:
            if len([n for n in os.listdir(rep) if not n.startswith(".")]) >= MAX_EN_ATTENTE:
                return 200, {"ok": False, "message": "Trop de demandes en attente de la station : réessaie dans quelques minutes."}
            ident = "%s-%s" % (time.strftime("%Y%m%d-%H%M%S", time.gmtime()), secrets.token_hex(3))
            tmp = os.path.join(rep, ".%s.json.tmp" % ident)
            with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o660), "w", encoding="utf-8") as f:
                json.dump({"id": ident, "cle": cle}, f)
            os.replace(tmp, os.path.join(rep, ident + ".json"))
        except OSError as x:
            if CTX.get("log"):
                CTX["log"]("ranger-force : écriture impossible : %s" % type(x).__name__)
            return 502, {"ok": False, "message": "Service indisponible pour l'instant."}
        oublier()
        i = dict(i, bouton=False, etat="en_attente", libelle="Rangement demandé", raison="")
    return 200, {"ok": True, "ranger": i, "message": "C'est demandé : le film sera prêt dans une minute ou deux."}


def route(h, meth, chemin):
    """-> True si la requête a été traitée (appelé par serveur.do_POST)."""
    if chemin != ROUTE:
        return False
    if not h.exiger_web():
        return True
    if h.headers.get("X-Requested-With") != "demandes" or "json" not in h.headers.get("Content-Type", "") or not h.origine_ok():
        h.envoyer(403, {"ok": False, "message": "requête refusée"})
        return True
    try:
        c = h.corps_json(maxi=MAX_OCTETS)
    except ValueError:
        c = None
    if not isinstance(c, dict):
        h.envoyer(400, {"ok": False, "message": "Cette demande n'a pas été comprise."})
    elif trident_fusion.enfants(h, c):
        h.envoyer(200, {"ok": False, "refuse": True, "message": trident_fusion.MSG_ENFANTS})
    else:
        h.envoyer(*deposer(c.get("cle")))
    return True
