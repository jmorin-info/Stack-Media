# -*- coding: utf-8 -*-
"""v102_sante : note de santé globale, incidents et dérive de configuration (v1.0.2, lot sante-seance). LECTURE SEULE, adultes seulement.
GET /w/sante/note -> {ok, pret, note{globale 0-100|null, raisons[], composants{}}, incidents[{titre, etat, debut, fin|null, en_cours, plus_suivi, duree_s}], derive{etat, phrase, details[]}|null, maj}
Source : /data/assistant/releve.json (relevé expurgé de scripts/assistant_plus/releve-assistant.py ; le conteneur ne voit pas /var/lib/media-bilan-sante).
Relevé absent, illisible, de plus de 6 h ou sans note : « non mesuré » (pret false), jamais une erreur ni une bonne nouvelle. Profil Enfants : rien."""
import json, math, os, time

FICHIER = os.environ.get("V102_RELEVE", "/data/assistant/releve.json")
VIEUX_S = 6 * 3600
JOURS = 7
ETATS = ("vert", "orange", "rouge")
FIN = "plus-suivi"
NM = {"ok": True, "pret": False, "note": {"globale": None, "raisons": [], "composants": {}}, "incidents": [], "derive": None,
      "message": "Non mesuré : le relevé de santé n'est pas disponible ou est trop ancien."}


def _n(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


def _t(x, n=300):
    return x[:n] if isinstance(x, str) else ""


def _lire():
    try:
        with open(FICHIER, encoding="utf-8") as f:
            d = json.load(f, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def incidents(etats, titres, maintenant):
    """Périodes hors du vert par ligne (même règle que bilan-sante.incidents) sur les JOURS derniers jours."""
    cours, res = {}, []
    lst = [e for e in etats if isinstance(e, dict) and _n(e.get("t")) is not None and isinstance(e.get("id"), str) and e.get("vers") in ETATS + (FIN,)]
    for e in sorted(lst, key=lambda e: e["t"]):
        i = cours.get(e["id"])
        if e["vers"] in ("orange", "rouge"):
            if i is None:
                cours[e["id"]] = {"id": e["id"], "titre": _t(e.get("titre")) or titres.get(e["id"]) or e["id"], "etat": e["vers"], "debut": int(e["t"]), "fin": None, "plus_suivi": False}
            elif e["vers"] == "rouge":
                i["etat"] = "rouge"
        elif i is not None:
            i["fin"], i["plus_suivi"] = int(e["t"]), e["vers"] == FIN
            res.append(cours.pop(e["id"]))
    res += list(cours.values())
    out = []
    for i in res:
        if (i["fin"] or maintenant) < maintenant - JOURS * 86400:
            continue
        out.append({"titre": i["titre"], "etat": i["etat"], "debut": i["debut"], "fin": i["fin"], "en_cours": i["fin"] is None, "plus_suivi": i["plus_suivi"],
                    "duree_s": int(max(0, (i["fin"] or maintenant) - i["debut"]))})
    return sorted(out, key=lambda i: -i["debut"])[:20]


def vue(enfants=False, maintenant=None):
    if enfants:
        return {"ok": True, "pret": False, "note": {"globale": None, "raisons": [], "composants": {}}, "incidents": [], "derive": None}
    t = time.time() if maintenant is None else maintenant
    d = _lire()
    q = _n((d or {}).get("quand"))
    if not d or q is None or q > t + 900 or t - q > VIEUX_S:
        return dict(NM)
    b = d.get("bilan") if isinstance(d.get("bilan"), dict) else {}
    lignes = [x for x in b.get("lignes") or [] if isinstance(x, dict)]
    titres = {x["id"]: _t(x.get("titre"), 80) for x in lignes if isinstance(x.get("id"), str)}
    n = b.get("note") if isinstance(b.get("note"), dict) else None
    g = _n(n.get("globale")) if n else None
    note = {"globale": int(g) if g is not None and 0 <= g <= 100 else None,
            "raisons": [_t(r) for r in (n.get("raisons") if n and isinstance(n.get("raisons"), list) else []) if isinstance(r, str)][:12],
            "composants": {str(k): int(v) for k, v in (n.get("composants") or {}).items() if _n(v) is not None} if n and isinstance(n.get("composants"), dict) else {}}
    dv = next((x for x in lignes if x.get("id") == "derive"), None)
    derive = None
    if dv and dv.get("etat") in ETATS and _t(dv.get("phrase")):
        derive = {"etat": dv["etat"], "phrase": _t(dv["phrase"]), "details": [_t(x, 200) for x in (dv.get("details") or []) if isinstance(x, str)][:10]}
    inc = incidents(d.get("etats") if isinstance(d.get("etats"), list) else [], titres, t)
    pret = note["globale"] is not None
    r = {"ok": True, "pret": pret, "note": note, "incidents": inc, "derive": derive, "maj": int(q)}
    if not pret:
        r["message"] = "Note non mesurée : le relevé ne contient pas encore la note de santé."
    return r


def route(h, meth, chemin):
    if chemin != "/w/sante/note" or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    import sys
    fe = sys.modules.get("filtre_enfants")
    try:
        h.envoyer(200, vue(enfants=bool(fe.actif(h)) if fe else h.profil_impose() == "enfants"))
    except Exception:  # noqa: BLE001
        h.envoyer(200, dict(NM))
    return True
