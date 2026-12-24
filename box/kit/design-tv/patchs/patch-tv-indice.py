#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design TV (design-tv-20261222, G7) : l'indice permanent « ↓ Appuyer bas : Signets et chapitres » de l'écran de lecture n'est plus affiché pendant
un FILM ; il reste pendant un ÉPISODE (« Appuyer bas : Liste de lecture », demandé par jmorin le 20/12, patch HINT-OSD). DialogSeekBar.xml :
la région HINT-OSD (intacte) est entourée d'un groupe visible seulement si VideoPlayer.TVShowTitle est rempli. La fonction reste : bas depuis la barre.
Marqueurs DTV-INDICE ; idempotent ; retour à l'octet près.
usage : patch-tv-indice.py appliquer|retour|verifier DOSSIER_1080i | DialogSeekBar.xml"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tvlib import Rempl, lancer

D = '                    <!-- HINT-OSD:debut -->\n'
F = '                    <!-- HINT-OSD:fin -->\n'
FICHIERS = {'DialogSeekBar.xml': [
    Rempl('ouverture', D, '                    <control type="group"><visible>!String.IsEmpty(VideoPlayer.TVShowTitle)</visible><!-- DTV-INDICE:debut -->\n' + D),
    Rempl('fermeture', F, F + '                    </control><!-- DTV-INDICE:fin -->\n')]}
if __name__ == '__main__':
    lancer(FICHIERS)
