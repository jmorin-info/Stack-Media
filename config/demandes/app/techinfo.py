# -*- coding: utf-8 -*-
"""techinfo : fiche qualité d'UN fichier pour le panneau « Infos techniques » de la box (20/12/2026), module de media-demandes (stdlib seule).
  GET /api/qualite/fiche?nom=<nom de fichier>[&taille=<octets>]   (jeton porteur DEMANDES_API_TOKEN, comme /api/demandes ; lecture seule)
     -> {trouve: bool, dv: "7-FEL"|"7-MEL"|"8"|"5"|"", fel: bool|null, hdr, hauteur, codec, date, taille_ok: bool|null, maj}
Source : /data/qualite-fiches.json, instantané publié par scripts/qualite-fiches-publier.py (la base etat.db n'est pas montée dans le conteneur).
Aucune écriture."""
import json, os, urllib.parse

FICHIER = os.path.join(os.environ.get("REPERES_DATA", "/data"), "qualite-fiches.json")
_C = {"m": None, "d": {}}


def _charger():
    try:
        m = os.stat(FICHIER).st_mtime
        if _C["m"] != m:
            _C["d"] = json.load(open(FICHIER, encoding="utf-8")); _C["m"] = m
    except (OSError, ValueError):
        _C["m"] = None; _C["d"] = {}
    return _C["d"]


def fiche(nom, taille=None):
    d = _charger(); f = (d.get("fiches") or {}).get(nom)
    if not f:
        return {"trouve": False, "maj": d.get("maj")}
    dv = f.get("dv") or ""
    return {"trouve": True, "dv": dv, "fel": (dv == "7-FEL") if dv.startswith("7") else (False if dv else None), "hdr": f.get("hdr", ""),
            "hauteur": f.get("hauteur"), "codec": f.get("codec", ""), "date": f.get("date", ""),
            "taille_ok": (f.get("taille") == taille) if taille else None, "maj": d.get("maj")}


def route(h, meth, chemin):
    if meth != "GET" or chemin != "/api/qualite/fiche":
        return False
    if not h.autorise_api():
        h.envoyer(401, {"erreur": "non autorisé"}); return True
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query)
    nom = (q.get("nom") or [""])[0][:400]
    try:
        t = int((q.get("taille") or ["0"])[0]) or None
    except ValueError:
        t = None
    h.envoyer(200, fiche(nom, t) if nom else {"trouve": False})
    return True
