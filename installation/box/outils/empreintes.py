#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""empreintes.py DOSSIER_ADDONS ID... : affiche « ID EMPREINTE » pour chaque add-on (« ID - » s'il est absent).
Exécuté tel quel sur le serveur (arbre préparé) ET sur la box (envoyé par SSH sur l'entrée standard : python3 -I - ...),
pour savoir quels add-ons sont déjà en place à l'identique. Même calcul que kit_box.empreinte_arbre, sauf qu'il ignore ce que
Kodi régénère lui-même dans un add-on : caches Python (__pycache__) et fichiers produits par script.skinvariables dans le skin."""
import hashlib, os, re, sys

GENERES = re.compile(r"^1080i/(script-skinvariables-generator-includes[^/]*|script-skinviewtypes-includes)\.xml$")


def empreinte(racine):
    h = hashlib.sha256()
    for d, sd, fs in os.walk(racine):
        sd[:] = sorted(x for x in sd if x != "__pycache__")
        for f in sorted(fs):
            p = os.path.join(d, f)
            rel = os.path.relpath(p, racine).replace(os.sep, "/")
            if GENERES.match(rel) or f.endswith(".pyc"):
                continue
            if os.path.islink(p):
                h.update(rel.encode() + b"\0L" + os.readlink(p).encode() + b"\n")
                continue
            with open(p, "rb") as fh:
                fd = hashlib.sha256(fh.read()).hexdigest()
            h.update(rel.encode() + b"\0" + fd.encode() + b"\n")
    return h.hexdigest()


def main(a):
    base = a[0]
    for aid in a[1:]:
        d = os.path.join(base, aid)
        print(aid, empreinte(d) if os.path.isfile(os.path.join(d, "addon.xml")) else "-")


if __name__ == "__main__":
    main(sys.argv[1:])
