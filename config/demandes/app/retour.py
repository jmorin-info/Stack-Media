"""pwa-suite-20261224 : « À ton retour » (réglages TV, box, barre, essais, points ouverts de la box), cases « Vu » / « Pas bon » mémorisées.

GET  /w/retour         -> liste (data/retour/liste.json, écrite par scripts/pwa-retour-liste.py depuis la fiche 08 et le registre de la box)
                          + cases cochées (data/retour/coches.json)
POST /w/retour/coche   -> {id, etat: "vu" | "pas-bon" | ""} : mémorise la case (écriture atomique). Profils adultes seulement.
Rien n'est envoyé à la box ni à la TV : c'est une liste à suivre télécommande en main.
"""
import json, os, re, sys, threading, time

DOSSIER = os.environ.get("RETOUR_DONNEES", "/data/retour")
ID = re.compile(r"^[A-Za-z0-9 -]{1,12}$")
_V = threading.Lock()


def mod(n):
    return sys.modules.get(n)


def _lire(nom, defaut):
    try:
        with open(os.path.join(DOSSIER, nom), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def vue():
    liste = _lire("liste.json", None)
    if not isinstance(liste, dict) or not liste.get("sections"):
        return {"ok": True, "disponible": False}
    coches = _lire("coches.json", {})
    if not isinstance(coches, dict):
        coches = {}
    total = vus = pas_bons = 0
    sections = []
    for s in liste["sections"] if isinstance(liste["sections"], list) else []:
        if not isinstance(s, dict):   # pwa-suite-20261224 : lecture tolérante (section ou élément d'un autre type : sauté)
            continue
        items = []
        for it in s.get("items") if isinstance(s.get("items"), list) else []:
            if not isinstance(it, dict):
                continue
            c = coches.get(it.get("id")) if isinstance(it.get("id"), (str, int)) else None
            c = c if isinstance(c, dict) else {}
            e = c.get("etat") if c.get("etat") in ("vu", "pas-bon") else ""
            total += 1
            vus += e == "vu"
            pas_bons += e == "pas-bon"
            items.append(dict(it, coche=e))
        sections.append({"cle": s.get("cle"), "titre": s.get("titre"), "items": items})
    return {"ok": True, "disponible": True, "genere": liste.get("genere"), "sections": sections,
            "total": total, "vus": vus, "pas_bons": pas_bons}


def cocher(id_, etat, profil=""):
    if not ID.match(str(id_ or "")) or etat not in ("vu", "pas-bon", ""):
        return False
    liste = _lire("liste.json", {}) or {}
    if not any(it.get("id") == id_ for s in liste.get("sections") or [] for it in s.get("items") or []):
        return False
    with _V:
        c = _lire("coches.json", {})
        if not isinstance(c, dict):
            c = {}
        if etat:
            c[id_] = {"etat": etat, "quand": int(time.time()), "profil": profil or ""}
        else:
            c.pop(id_, None)
        tmp = os.path.join(DOSSIER, ".coches.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False)
        os.replace(tmp, os.path.join(DOSSIER, "coches.json"))
    return True


def _enfants(h):
    fe = sys.modules.get("filtre_enfants")      # pwa-verif-20261226 : cookie, identifiant, en-tête X-Profil ou ?profil=
    return fe.actif(h) if fe else h.profil_impose() == "enfants"


def route(h, meth, chemin):
    if chemin not in ("/w/retour", "/w/retour/coche"):
        return False
    if not h.exiger_web():
        return True
    if _enfants(h):
        h.envoyer(200, {"ok": False, "disponible": False})
        return True
    if chemin == "/w/retour" and meth == "GET":
        h.envoyer(200, vue())
        return True
    if chemin == "/w/retour/coche" and meth == "POST":
        if not (h.headers.get("X-Requested-With") == "demandes" and "json" in h.headers.get("Content-Type", "") and h.origine_ok()):
            h.envoyer(403, {"ok": False})
            return True
        c = h.corps_json() or {}
        f_ = mod("foyer")
        qui = ""
        try:
            qui = f_.qui() if f_ else ""
        except Exception:
            pass
        try:
            ok = cocher(c.get("id"), c.get("etat") or "", qui)
        except OSError:
            ok = False
        h.envoyer(200 if ok else 400, {"ok": ok})
        return True
    h.envoyer(405, {"erreur": "méthode"})
    return True
