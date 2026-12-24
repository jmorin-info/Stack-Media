#!/usr/bin/env python3
"""Controle en LECTURE SEULE des liens symboliques AllDebrid (bibliotheque, Trident, corbeilles Radarr/Sonarr).

Les liens sont ecrits en chemin CONTENEUR (/mnt/debrid/...), qui correspond a /srv/media/debrid/... sur l'hote :
un `find -xtype l` lance sur l'hote les signalerait tous a tort comme casses. Ce script fait la correspondance.

Usage : python3 -I controle-liens-debrid.py [--detail]
Sortie : une ligne « liens N casses M hors-debrid K (corbeilles : C) » ; code 0 si M == 0, 1 sinon, 2 si montage absent.
Ajoute le 18/12/2026 (revue bibliotheque) ; appele par bilan-media.sh (check_liens_debrid, bilan complet).
Retour arriere : supprimer ce fichier et la fonction check_liens_debrid de bilan-media.sh.
"""
import os
import sys

RACINES = ["/srv/media/library/movies", "/srv/media/library/tv",
           "/srv/media/trident/Films", "/srv/media/trident/Séries",
           "/srv/media/library/.corbeille"]
CONTENEUR, HOTE = "/mnt/debrid/", "/srv/media/debrid/"
MONTAGE = "/srv/media/debrid/alldebrid"


def main():
    detail = "--detail" in sys.argv[1:]
    if not os.path.isdir(MONTAGE):
        print("montage AllDebrid absent (%s) : controle impossible" % MONTAGE)
        return 2
    total = casses = hors = corb = 0
    exemples = []
    for racine in RACINES:
        if not os.path.isdir(racine):
            continue
        for d, sous, fichiers in os.walk(racine):
            # on ne descend pas dans la corbeille des doublons du Trident ni dans $RECYCLE.BIN
            sous[:] = [s for s in sous if s not in (".corbeille-doublons", "$RECYCLE.BIN")]
            for f in fichiers + sous:
                p = os.path.join(d, f)
                if not os.path.islink(p):
                    continue
                total += 1
                if racine.endswith(".corbeille"):
                    corb += 1
                cible = os.readlink(p)
                if not cible.startswith(CONTENEUR):
                    hors += 1
                    continue
                if not os.path.exists(HOTE + cible[len(CONTENEUR):]):
                    casses += 1
                    if len(exemples) < 10:
                        exemples.append(p)
    print("liens %d casses %d hors-debrid %d (corbeilles : %d)" % (total, casses, hors, corb))
    if detail:
        for e in exemples:
            print("  casse :", e)
    return 0 if casses == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
