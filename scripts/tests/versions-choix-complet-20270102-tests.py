#!/usr/bin/env python3
"""Essai : correctif/versions-choix-complet-20270102 (décision n°2 du propriétaire, 02/01/2027).
1. « Chercher une meilleure qualité » n'est plus masqué sur la fiche d'un film (design.js le masquait, page.html cachait l'autre copie : plus aucun bouton).
2. « Choisir la version » : filtres 1080p et Prête ajoutés, la version actuelle reste visible. (Le correctif des versions grisées a son essai : meilleure-version-visible-20261230-tests.py.)
Usage : MEDIA_STACK_RACINE=<worktree> python3 -I scripts/tests/versions-choix-complet-20270102-tests.py"""
import json, os, re, subprocess, sys
R = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
APP = os.path.join(R, "config/demandes/app")
lire = lambda n: open(os.path.join(APP, n), encoding="utf-8").read()
dj, vj, ph = lire("design.js"), lire("versions.js"), lire("page.html")
echecs = []
def verifier(nom, ok):
    print(("ok    " if ok else "ECHEC ") + nom)
    if not ok: echecs.append(nom)

verifier("design.js ne masque plus le bouton de la carte (masquer(am,true) absent)", "masquer(am,true)" not in dj and "masquer(am,false)" in dj)
verifier("page.html : la copie de « Gérer » reste cachée quand la carte l'a (une seule fois par fiche)", '#f-corps:has(.opt [data-o="ameliorer"]) .bloc.gerer [data-a="ameliorer"]{display:none}' in ph)
verifier("options.js propose toujours le bouton dans la carte « Dans ta médiathèque »", 'data-o="ameliorer"' in lire("options.js"))

m = re.search(r"const FILTRES=.*?\n", vj); a = re.search(r"const AF=.*?\n", vj); f = re.search(r"function filtrees\(\)\{.*?\n  return x;\n\}", vj, re.S)
verifier("FILTRES, AF et filtrees() retrouvés", bool(m and a and f))
if not (m and a and f): sys.exit(1)
V = [{"id": "act", "actuelle": True, "res": 1080, "cache": "local"},
     {"id": "a", "res": 2160, "dv": True, "vf": True, "cache": "oui"},
     {"id": "b", "res": 1080, "vf": True, "cache": "non"},
     {"id": "c", "res": 1080, "cache": "oui"}]
def ids(filtres):
    js = "const VU={donnees:{versions:%s},filtres:%s,tri:'recommandee'};%s%s%s;console.log(JSON.stringify(filtrees().map(v=>v.id)))" % (json.dumps(V), json.dumps(filtres), m.group(0), a.group(0), f.group(0))
    p = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
    return json.loads(p.stdout) if p.returncode == 0 else p.stderr[:200]
verifier("filtre 1080p : actuelle + b + c", ids({"hd": True}) == ["act", "b", "c"])
verifier("filtre Prête : actuelle + a + c", ids({"pret": True}) == ["act", "a", "c"])
verifier("4K + Prête : actuelle + a", ids({"k4": True, "pret": True}) == ["act", "a"])
verifier("aucun filtre : tout", len(ids({})) == 4)
print("\n%d échec(s)" % len(echecs)); sys.exit(1 if echecs else 0)
