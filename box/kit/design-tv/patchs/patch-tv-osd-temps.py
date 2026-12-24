#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design TV (design-tv-20261222, L3) : temps écoulé et durée de la barre de lecture lisibles à 3 m : font_main (28 px) à 90 % de blanc au lieu de
font_mini (24 px) à 70 % (réglage du patch V3-OSD du 22/12). Includes_OSD.xml, include OSD_Progress_Labels.
À RETIRER AVANT un retour du patch V3-OSD (même include). Marqueurs DTV-OSD-TEMPS ; idempotent ; retour à l'octet près.
usage : patch-tv-osd-temps.py appliquer|retour|verifier DOSSIER_1080i | Includes_OSD.xml"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tvlib import Rempl, lancer

def r(var, n):
    av = '            <label>$VAR[%s]</label>\n            <textcolor>main_fg_70</textcolor>\n            <font>font_mini</font>\n' % var
    ap = '            <label>$VAR[%s]</label>\n            <textcolor>main_fg_90</textcolor>\n            <font>font_main</font><!-- DTV-OSD-TEMPS-%s -->\n' % (var, n)
    return Rempl(var, av, ap)
FICHIERS = {'Includes_OSD.xml': [r('Label_OSD_Time', 'A'), r('Label_OSD_Duration', 'B')]}
if __name__ == '__main__':
    lancer(FICHIERS)
