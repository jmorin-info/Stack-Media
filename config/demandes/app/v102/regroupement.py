# -*- coding: utf-8 -*-
"""regroupement : éditions et doublons parmi les fichiers DÉJÀ POSSÉDÉS d'un titre (lot versions-possedees, v1.0.2). Fonctions PURES, stdlib seule.

Un doublon est SIGNALÉ, jamais supprimé : ce module ne touche à aucun fichier et ne propose aucune suppression. Une version gardée
volontairement (registre gardees.py : versions-gardees.json, versions-rattachees.json) est marquée « à conserver ».
Fiches : mêmes champs que comparer.py (id, nom, edition, sha256, taille...). `gardes` : ensemble d'identifiants gardés (gardees.pour(tmdb)[i]["id"]).
grouper(fiches, gardes) -> {editions{famille: [ids]}, fiches{id: {famille, edition, a_conserver, libelle}}, doublons[{type, ids, a_conserver[ids], phrase}]}
Familles : cinema, longue (dont Director's Cut), imax, autre. Doublon « exact » : même sha256 déjà connu ; « meme_edition » : même montage
(qualite_lib.edition_fine identique), fichiers différents (deux encodages)."""
import os
import re

import comparer as C

FAMILLES = (("cinema", "Cinéma"), ("longue", "Version longue / Director's Cut"), ("imax", "IMAX"), ("autre", "Autre"))


def famille(fine):
    base = str(fine or "").split(":")[0]
    return "cinema" if base == "cinema" else "longue" if base == "longue" else "imax" if base in ("imax", "imax+longue") else "autre"


def sha(f):
    s = str(f.get("sha256") or "").strip().lower()
    return s if len(s) == 64 and all(c in "0123456789abcdef" for c in s) else None


RX_EPISODE = re.compile(r"(?<![a-z0-9])s(\d{1,3})[ ._-]?e(\d{1,4})(?![0-9])", re.I)
RX_PARTIE = re.compile(r"(?<![a-z0-9])(?:part|partie|pt|cd|disc|disque)[ ._-]?(\d{1,2})(?![0-9])", re.I)


def contenu(f):
    """(épisode SxxEyy, partie N, année) lus dans le NOM du fichier (ou donnés : episode, partie, annee) ; None = inconnu."""
    n = os.path.basename(str(f.get("nom") or "").replace("\\", "/"))
    e = re.search(RX_EPISODE, n)
    p = re.search(RX_PARTIE, n)
    return (f.get("episode") or (("S%02dE%02d" % (int(e.group(1)), int(e.group(2)))) if e else None),
            f.get("partie") or (int(p.group(1)) if p else None), f.get("annee") or C.annee_nom(n))


def meme_contenu(a, b):
    """Faux dès qu'un des trois repères (épisode, partie, année) est connu des deux côtés et diffère : pas le même contenu, jamais un doublon."""
    return all(x is None or y is None or x == y for x, y in zip(contenu(a), contenu(b)))


def grouper(fiches, gardes=()):
    L = [f for f in (fiches or []) if isinstance(f, dict) and f.get("id")]
    gardes = set(gardes or ())
    E = C.etiquettes(L)
    r = {"editions": {k: [] for k, _ in FAMILLES}, "fiches": {}, "doublons": []}
    fines = {}
    for f in L:
        fine = C.edition_fine(f)
        fines[f["id"]] = fine
        fam = famille(fine) if fine else "autre"
        garde = f["id"] in gardes or f.get("garde") is True
        r["editions"][fam].append(f["id"])
        r["fiches"][f["id"]] = {"famille": fam, "edition": C.edition_txt(fine) or "édition non lue", "a_conserver": garde, "libelle": E[f["id"]]}
    vus = set()
    par_sha = {}
    for f in L:
        if sha(f):
            par_sha.setdefault(sha(f), []).append(f["id"])
    for ids in par_sha.values():
        if len(ids) > 1:
            vus.update(ids)
            r["doublons"].append(_doublon("exact", ids, r, E))
    par_ed = {}
    for f in L:
        if fines[f["id"]]:                          # édition non lue : pas de rapprochement
            par_ed.setdefault(fines[f["id"]], []).append(f["id"])
    grappes = [g for lot in par_ed.values() for g in _grappes(lot, L)]
    for ids in grappes:
        # un exact déjà signalé compte pour un seul fichier ; deux groupes exacts distincts de même édition = deux encodages
        reste = [i for i in ids if i not in vus]
        exacts = {tuple(d["ids"]) for d in r["doublons"] if d["type"] == "exact" and set(d["ids"]) <= set(ids)}
        rep = reste + [list(e)[0] for e in exacts]
        if len(rep) > 1:
            tout = reste + [i for e in exacts for i in e]
            r["doublons"].append(_doublon("meme_edition", tout, r, E))
    return r


def _grappes(ids, L):
    """Sépare un lot de même édition en grappes de même contenu : un fichier entre dans une grappe seulement s'il est compatible avec TOUS ses
    membres (épisode, partie, année). Ordre fixé (le plus renseigné d'abord, puis l'identifiant) : le résultat ne dépend pas de l'ordre d'entrée."""
    par, out = {f["id"]: f for f in L}, []
    for i in sorted(ids, key=lambda i: (sum(x is None for x in contenu(par[i])), str(i))):
        g = next((g for g in out if all(meme_contenu(par[m], par[i]) for m in g)), None)
        g.append(i) if g else out.append([i])
    return [sorted(g, key=str) for g in out]


def _doublon(type_, ids, r, E):
    gardes = [i for i in ids if r["fiches"][i]["a_conserver"]]
    noms = ", ".join(E[i] for i in ids)
    if type_ == "exact":
        p = "Fichiers identiques (même empreinte) : %s." % noms
    else:
        p = "Même édition (%s) en plusieurs encodages : %s." % (r["fiches"][ids[0]]["edition"], noms)
    if gardes:
        p += " À conserver : %s (gardé volontairement)." % ", ".join(E[i] for i in gardes)
    return {"type": type_, "ids": list(ids), "a_conserver": gardes, "phrase": p + " Signalé seulement, rien n'est supprimé."}
