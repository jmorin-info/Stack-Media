# -*- coding: utf-8 -*-
"""dejavu : « Déjà vu » en lot sur une saga (pwa-suite-20261224, lot Déjà vu ; stdlib seule). Contrat : plan/fonctions-20261225/FONCTIONS-DONNEES.md.
  GET  /w/deja-vu?saga=saga-<n>|univers-<nom> -> {ok, saga{id, nom, phrase}, films[{tmdb, titre, annee, chez_toi, vu, affiche}]}
  POST /w/deja-vu                 {saga, films[tmdb], action: vu|pas_vu} -> un fichier par geste sous /data/vus-lot/decisions/
Rien n'est écrit sur la télé, rien n'est effacé ; la station recalcule la suite de la saga dès l'arrivée du fichier. Lecture tolérante."""
import json, os, re, secrets, sys, time, urllib.parse

import accueil, images_loc
from accueil import d_, l_, n_, t_

DOSSIER = os.path.join(os.path.dirname(os.environ.get("DEMANDES_ETAT", "/data/etat.db")), "vus-lot", "decisions")
ID_OK = re.compile(r"saga-\d{1,9}|univers-[a-z0-9-]{1,40}")
MAX = 200


def _num(x):
    return x if isinstance(x, int) and not isinstance(x, bool) and 0 < x < 10 ** 9 else 0


def _gestes(pid, depuis):
    """Gestes du profil pas encore repris par le calcul de la station."""
    out = []
    try:
        noms = [n for n in os.listdir(DOSSIER) if n.endswith(".json")]
    except OSError:
        return out
    for n in sorted(noms):
        ch = os.path.join(DOSSIER, n)
        try:
            if os.stat(ch).st_mtime < depuis - 5:
                continue
            with open(ch, encoding="utf-8") as f:
                g = d_(json.load(f))
        except (OSError, ValueError, RecursionError):
            continue
        if g.get("profil") == pid and n_(g.get("quand")):
            out.append(g)
    return sorted(out, key=lambda g: g["quand"])


def saga(pid, sid, enfants=False):
    if not ID_OK.fullmatch(sid or ""):
        return None
    s = accueil.lire("sagas/%s.json" % sid)
    V = d_(s.get("volets"))
    if not V:
        return None
    vus = {}
    try:
        depuis = os.stat(os.path.join(accueil.FONCTIONS, "sagas", sid + ".json")).st_mtime
    except OSError:
        depuis = 0
    for g in _gestes(pid, depuis):
        for x in l_(g.get("films")):
            if _num(x):
                vus[x] = g.get("action") == "vu"
    films = []
    for n in l_(s.get("ordre_sortie")):
        x = d_(V.get(str(n)))
        if not _num(n) or not t_(x.get("titre")) or (enfants and x.get("enfants") is not True):
            continue
        an = x.get("annee")
        so = t_(x.get("sortie"))
        if so and so > time.strftime("%Y-%m-%d"):                # pas encore sorti : personne ne l'a vu
            continue
        films.append({"tmdb": n, "titre": t_(x["titre"]), "annee": an if isinstance(an, int) and not isinstance(an, bool) else None, "chez_toi": x.get("possede") is True,
                      "vu": vus.get(n, d_(x.get("vu")).get(pid) is True), "affiche": images_loc.affiche("movie", n, grande=False)})
    if not films:
        return None
    suite = next((f["titre"] for f in films if not f["vu"] and f["chez_toi"]), "")
    return {"ok": True, "saga": {"id": sid, "nom": t_(s.get("nom")) or "Saga", "suite": suite}, "films": films}


def noter(pid, c):
    films = list(dict.fromkeys(x for x in l_(c.get("films")) if _num(x)))[:MAX]
    if c.get("action") not in ("vu", "pas_vu") or not ID_OK.fullmatch(t_(c.get("saga"))) or not films:
        return False
    os.makedirs(DOSSIER, exist_ok=True)
    ch = os.path.join(DOSSIER, "%d-%s-%s" % (int(time.time() * 1000), re.sub(r"[^a-z0-9-]", "", pid), secrets.token_hex(3)))
    with open(ch + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"action": c["action"], "profil": pid, "films": films, "series": [], "saga": c["saga"], "quand": int(time.time())}, f, ensure_ascii=False)
    os.replace(ch + ".tmp", ch + ".json")
    return True


def route(h, meth, chemin):
    if chemin != "/w/deja-vu" or meth not in ("GET", "POST"):
        return False
    if not h.exiger_web():
        return True
    f_ = sys.modules.get("foyer")
    pid = t_(f_.qui() if f_ else "") or "parent"
    enf = h.profil_impose() == "enfants" or bool(f_ and f_.enfant(pid))
    if enf and pid == "parent":
        pid = "enfants"
    if meth == "GET":
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(h.path).query))
        h.envoyer(200, saga(pid, q.get("saga"), enf) or {"ok": False, "message": "Cette saga n'est pas encore suivie."})
        return True
    if not (h.headers.get("X-Requested-With") == "demandes" and "json" in (h.headers.get("Content-Type") or "") and h.origine_ok()):
        h.envoyer(403, {"ok": False, "message": "Cette demande n'a pas été comprise."})
        return True
    c = d_(h.corps_json())
    if enf:
        h.envoyer(403, {"ok": False, "message": "Ce réglage se fait depuis un profil adulte."})
        return True
    if h.headers.get("X-Essai-Navigateur") == "1":
        h.envoyer(200, {"ok": True, "simule": True, "suite": ""})
        return True
    try:
        bon = noter(pid, c)
    except OSError:
        h.envoyer(200, {"ok": False, "message": "Pas enregistré pour l'instant. Réessaie dans un moment."})
        return True
    h.envoyer(200 if bon else 400, {"ok": True, "suite": d_(d_(saga(pid, c["saga"])).get("saga")).get("suite", "")} if bon else {"ok": False, "message": "Cette demande n'a pas été comprise."})
    return True
