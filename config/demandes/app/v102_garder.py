# -*- coding: utf-8 -*-
"""v102_garder : « À garder ? » (v1.0.2, lot sante-seance). LECTURE SEULE.
GET /w/garder/propositions -> {ok, pret, maj, propositions[{cle, type film|saison, titre, saison?, taille_go, pourquoi, disque, demande{type, tmdb, saison?}}], rendre[…]?}
Source : /data/garder/propositions.json, écrit par scripts/garder-propositions.py (station ; film ou saison à garder : score, raisons en mots).
Aucune copie ici : la page n'affiche que des propositions ; le bouton appelle le geste existant POST /w/garder-local (garder_disque.py), titre par titre,
par un appui de la personne. La demande est RECONSTRUITE ici à partir du type, du tmdb et de la saison (jamais une commande ni un chemin).
Absent, illisible, vieux (plus de 3 jours) : « non mesuré », jamais une bonne nouvelle. Adultes seulement (profil Enfants : rien)."""
import json, math, os, re, sys, time

FICHIER = os.environ.get("V102_PROPOSITIONS", "/data/garder/propositions.json")
VIEUX_S = 3 * 86400
MAX = 12


def _n(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


def _t(x, n=240):
    return " ".join(x.split())[:n] if isinstance(x, str) else ""


def _entier(x):
    v = _n(x)
    return int(v) if v is not None and 0 < v < 10 ** 9 and v == int(v) else None


def _demande(x):
    tmdb, saison = _entier(x.get("tmdb")), _entier(x.get("saison"))
    if not tmdb:
        return None
    if x.get("type") == "film":
        return {"type": "movie", "tmdb": tmdb}
    if x.get("type") == "saison" and saison:
        return {"type": "tv", "tmdb": tmdb, "saison": saison}
    return None


def vue(enfants=False, maintenant=None):
    vide = {"ok": True, "pret": False, "propositions": []}
    if enfants:
        return vide
    t = time.time() if maintenant is None else maintenant
    try:
        with open(FICHIER, encoding="utf-8") as f:
            d = json.load(f, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
    except (OSError, ValueError):
        return dict(vide, message="Non mesuré : pas encore de propositions.")
    m = _n(d.get("maj")) if isinstance(d, dict) else None
    if m is None or m > t + 900 or t - m > VIEUX_S:
        return dict(vide, message="Non mesuré : les propositions sont trop anciennes.")
    out = []
    for x in (d.get("a_garder") or [])[:60]:
        if not isinstance(x, dict) or not _t(x.get("titre")):
            continue
        dm = _demande(x)
        go = _n(x.get("taille_go"))
        if dm:
            titre = _t(x["titre"])
            if dm.get("saison"):      # « Série, saison 3 » + saison 3 ne doit pas donner « saison 3 · saison 3 »
                titre = re.sub(r"[\s,;:·-]*saison\s*%d\s*$" % dm["saison"], "", titre, flags=re.I) or titre
            out.append({"cle": _t(x.get("cle"), 60), "type": x["type"], "titre": titre, "saison": dm.get("saison"), "taille_go": round(go, 1) if go is not None and go >= 0 else None,
                        "pourquoi": _t(x.get("pourquoi")), "demande": dm})
    return {"ok": True, "pret": bool(out), "maj": int(m), "propositions": out[:MAX], "reste": max(0, len(out) - MAX),
            **({} if out else {"message": "Rien à proposer pour l'instant."})}


def route(h, meth, chemin):
    if chemin != "/w/garder/propositions" or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    fe = sys.modules.get("filtre_enfants")
    try:
        enf = bool(fe.actif(h)) if fe else h.profil_impose() == "enfants"
    except Exception:  # noqa: BLE001
        enf = True
    try:
        h.envoyer(200, vue(enf))
    except Exception:  # noqa: BLE001
        h.envoyer(200, {"ok": True, "pret": False, "propositions": [], "message": "Non mesuré."})
    return True
