#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design v3 (22/12/2026), 4/ écran de lecture (OSD et barre de recherche) : barre laiton fine, informations discrètes, fond en dégradé noir profond.
 Includes_OSD.xml
  - OSD_Progress_BarControls, OSD_Progress_Markers, OSD_Progress_Bar : barre de progression 12 px -> 6 px (ligne de cache 8 -> 4 px) ; la couleur reste l'accent (laiton, ColorHighlight) ;
    la pastille de recherche (112 px) et les marqueurs de chapitres suivent la même hauteur ;
  - OSD_Progress_Labels : temps écoulé / durée en 70 % de blanc et font_mini (24 px) au lieu de 100 % et font_main (28 px) ;
  - OSD_BackgroundFade_Bottom : dégradé noir à 90 % (au lieu de 75 %) ; OSD_BackgroundFade_Seekbar : le dégradé commence à 36 % de la hauteur (au lieu de 50 %), plus doux, sans aplat.
 Les boutons (Defs_OSD_Button, 80 px) et leur alignement ne sont PAS modifiés (à régler d'après capture, voir LISEZMOI).
Marqueurs V3-OSD-* ; idempotent ; retour à l'octet près.
usage : patch-v3-osd.py appliquer|retour|verifier DOSSIER_1080i"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v3lib import Rempl, Bloc, lancer

S_AV = '            <visible>Window.IsActive(DialogSeekBar.xml) | Window.IsVisible(1152)</visible>\n            <top>50%</top>\n            <bottom>0</bottom>\n'
S_AP = '            <visible>Window.IsActive(DialogSeekBar.xml) | Window.IsVisible(1152)</visible>\n            <top>36%</top><!-- V3-OSD-FOND -->\n            <bottom>0</bottom>\n'

FICHIERS = {
    'Includes_OSD.xml': [
        Rempl('dégradé Seekbar', S_AV, S_AP),
        Bloc('dégradé Bottom', 'OSD_BackgroundFade_Bottom', [('colordiffuse="shadow_full"', 'colordiffuse="e6000000"', 2)], '<!-- V3-OSD-BAS -->'),
        Bloc('barre', 'OSD_Progress_BarControls', [('<height>12</height>', '<height>6</height>', 3), ('<height>8</height>', '<height>4</height>', 1)], '<!-- V3-OSD-BARRE -->'),
        Bloc('marqueurs', 'OSD_Progress_Markers', [('<height>12</height>', '<height>6</height>', 1)], '<!-- V3-OSD-MARQ -->'),
        Bloc('barre groupe', 'OSD_Progress_Bar', [('<height>12</height>', '<height>6</height>', 1)], '<!-- V3-OSD-GROUPE -->'),
        Bloc('temps', 'OSD_Progress_Labels', [('<textcolor>main_fg_100</textcolor>', '<textcolor>main_fg_70</textcolor>', 2), ('<font>font_main</font>', '<font>font_mini</font>', 2)], '<!-- V3-OSD-TEMPS -->'),
    ],
}

if __name__ == '__main__':
    lancer(FICHIERS)
