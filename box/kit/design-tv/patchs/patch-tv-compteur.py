#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design TV (design-tv-20261222, G9) : l'en-tête « 6 ÉLÉMENTS • PAGE 1 SUR 1 » des fenêtres de choix (menu d'actions, listes courtes) n'est affiché
que s'il y a plus d'une page. Dialog_Parts.xml, include Part_ItemPage (condition visible). Marqueur DTV-COMPTEUR ; idempotent ; retour à l'octet près.
usage : patch-tv-compteur.py appliquer|retour|verifier DOSSIER_1080i | Dialog_Parts.xml"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tvlib import Bloc, lancer

AV = '<param name="visible">Control.IsVisible($PARAM[id])</param>'
AP = '<param name="visible">Control.IsVisible($PARAM[id]) + Integer.IsGreater(Container($PARAM[id]).NumPages,1)</param>'
FICHIERS = {'Dialog_Parts.xml': [Bloc('compteur', 'Part_ItemPage', [(AV, AP, 1)], '<!-- DTV-COMPTEUR -->')]}
if __name__ == '__main__':
    lancer(FICHIERS)
