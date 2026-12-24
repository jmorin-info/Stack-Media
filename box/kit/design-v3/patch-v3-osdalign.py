#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design v3 (22/12/2026), 4d/ alignement de l'écran de lecture : les deux rangées de boutons (VideoOSD.xml, grouplist 6091 à gauche, 6092 à droite) débordaient de 20 px
de la marge `view_pad` (left / right = -20) alors que le titre, le temps écoulé, la durée et l'indication « Appuyer bas » restent dans la marge : le cercle de focus dépassait
d'environ 18 px à gauche (x = 82 contre 100 sur `demo-osd.png`) et de la même valeur à droite. Ici le décalage passe de -20 à 0 : le bord du cercle de focus tombe
sur la même colonne que les textes. Aucun autre fichier, aucun identifiant ni ordre de navigation modifié.
Marqueurs V3-OSDALIGN-* ; idempotent ; retour à l'octet près.
usage : patch-v3-osdalign.py appliquer|retour|verifier DOSSIER_1080i"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v3lib import Rempl, lancer

G_AV = '<control type="grouplist" id="6091">\n                        <centerbottom>80</centerbottom>\n                        <height>120</height>\n                        <left>-20</left>\n'
G_AP = '<control type="grouplist" id="6091">\n                        <centerbottom>80</centerbottom>\n                        <height>120</height>\n                        <left>0</left><!-- V3-OSDALIGN-G -->\n'
D_AV = '<control type="grouplist" id="6092">\n                        <centerbottom>80</centerbottom>\n                        <height>120</height>\n                        <right>-20</right>\n'
D_AP = '<control type="grouplist" id="6092">\n                        <centerbottom>80</centerbottom>\n                        <height>120</height>\n                        <right>0</right><!-- V3-OSDALIGN-D -->\n'

FICHIERS = {'VideoOSD.xml': [Rempl('rangée gauche', G_AV, G_AP), Rempl('rangée droite', D_AV, D_AP)]}

if __name__ == '__main__':
    lancer(FICHIERS)
