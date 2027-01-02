# -*- coding: utf-8 -*-
"""v102_fichier : deux lignes de plus dans « Ton fichier » d'un FILM présent (v1.0.2, chantier qualité, 02/01/2027).
  « Note du fichier » : note informative sur 100, lettre, « note partielle » si une mesure manque, raisons dépliables (v102_note_fichier.py,
  copie de scripts/fichiers/note_fichier.py) ; « Arrivée » : source, équipe, date d'arrivée, lieu (v102_provenance.py, copie de provenance.py).
Lecture seule. Aucun appel qui modifie quoi que ce soit. L'historique du gestionnaire n'est demandé que si la date ou l'équipe manquent dans la
fiche du fichier, avec un délai court et une mémoire (réussite ou échec) ; sinon la ligne dit « Non mesuré ». Le nom de l'indexeur n'est jamais lu."""
import os, sys, threading, time

import v102_note_fichier as N
import v102_provenance as P

DELAI, TTL_OK, TTL_KO = 1.5, 600, 120
MONTAGES = (("/data/trident/films/", "/mnt/trident/films/"), ("/data/trident/series/", "/mnt/trident/series/"))
_H, _V = {}, threading.Lock()
NV = "Non mesuré"


def _hauteur(f):
    r = str(((f or {}).get("mediaInfo") or {}).get("resolution") or "")
    try:
        return int(r.lower().split("x")[-1]) if r else None
    except ValueError:
        return None


def _note(fi, f, t, chemin):
    q = ((f.get("quality") or {}).get("quality") or {}).get("name")
    mi = f.get("mediaInfo") or {}
    ctx = {"nom": f.get("sceneName") or os.path.basename(chemin or "") or None, "qualite": q, "hauteur": _hauteur(f), "hdr": mi.get("videoDynamicRangeType"),
           "langue_vo": ((t or {}).get("originalLanguage") or {}).get("name"), "edition": f.get("edition") or ""}
    n = N.note_fichier(fi, ctx)
    raisons = ["%s : %s" % (r["texte"][:1].upper() + r["texte"][1:], "non mesuré" if r["points"] is None else ("%d sur %d" % (r["points"], r["max"]) if r["max"] else "sans effet sur la note"))
               for r in n["raisons"]]
    if n["note"] is None:
        return {"cle": "note", "terme": "Note du fichier", "valeur": NV, "note": "", "verifie": False, "raisons": raisons}
    v = "%d sur 100" % n["note"] + ("" if n["lettre"] == "?" else ", lettre " + n["lettre"])
    if n["partielle"]:
        v += " (note partielle)"
    nt = "Note partielle : %d %% de ce qui compte est mesuré ; au pire %d sur 100." % (n["mesure_pct"], n["plancher"]) if n["partielle"] and n["plancher"] is not None else ""
    return {"cle": "note", "terme": "Note du fichier", "valeur": v, "note": nt, "verifie": True, "raisons": raisons}


def _historique(t):
    """Historique du film (lecture seule), mémoire et délai court ; None si non lu."""
    o = sys.modules.get("options")
    if not o or not t or not isinstance(t.get("id"), int):
        return None
    k = t["id"]
    with _V:
        c = _H.get(k)
        if c and c[2] is None and time.time() - c[0] < (TTL_OK if c[1] is not None else TTL_KO):
            return c[1]
        th = c[2] if c and c[2] is not None and c[2].is_alive() else None
        lance = th is None
        if lance:
            def lire():
                try:
                    r = o.CTX["arr"]("movie", "history/movie?movieId=%d" % k)
                    r = r if isinstance(r, list) else None
                except Exception:
                    r = None
                with _V:
                    _H[k] = (time.time(), r, None)
            th = threading.Thread(target=lire, daemon=True)
            _H[k] = (time.time(), None, th)
            th.start()
    if not lance:
        return None                # une lecture est déjà en cours : pas d'attente, « non lu » tout de suite
    th.join(DELAI)
    with _V:
        c = _H.get(k)
        return c[1] if c and c[2] is None else None


def lien_distant(chemin):
    """True si le fichier est un lien vers le débrideur ; OSError si le chemin n'est pas visible ici (lieu inconnu)."""
    h = str(chemin or "")
    for a, b in MONTAGES:
        if h.startswith(a):
            h = b + h[len(a):]
    if not os.path.lexists(h):
        raise FileNotFoundError(h)
    if not os.path.islink(h):
        return False
    d = os.readlink(h)
    return d == "/mnt/debrid" or d.startswith("/mnt/debrid/")


def _arrivee(fi, f, t, chemin):
    r = P.provenance(f, None, fi, lien_distant)
    if not (r["arrivee"] and r["equipe"]):
        h = _historique(t)
        if h:
            r = P.provenance(f, h, fi, lien_distant)
    if not (r["source"] or r["equipe"] or r["arrivee"] or r["lieu"]["code"] != "inconnu"):
        return {"cle": "arrivee", "terme": "Arrivée", "valeur": NV, "note": "", "verifie": False}
    return {"cle": "arrivee", "terme": "Arrivée", "valeur": r["phrase"][:1].upper() + r["phrase"][1:], "note": "", "verifie": True}


def lignes(t, f, chemin, fi):
    """-> [ligne note, ligne arrivée] ; une panne d'un calcul n'enlève que sa ligne."""
    out = []
    for fn in (_note, _arrivee):
        try:
            out.append(fn(fi, f, t, chemin))
        except Exception:
            pass
    return out
