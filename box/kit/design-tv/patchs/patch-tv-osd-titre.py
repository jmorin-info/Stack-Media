#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design TV (design-tv-20261222, L2) : en lecture, le titre de la barre (Label_OSD_Header, Includes_Labels.xml) dit ce qu'on regarde au lieu de
« Lecture en cours » / « Pause » : « Hanna  ·  S1 É3  ·  City » pour un épisode, le titre pour un film. Les états temporaires (avance rapide, saut,
chargement, chapitre pendant une recherche) gardent la priorité ; « Lecture en cours » reste le repli (musique, flux sans titre).
Marqueur DTV-OSD-TITRE ; idempotent ; retour à l'octet près.
usage : patch-tv-osd-titre.py appliquer|retour|verifier DOSSIER_1080i | Includes_Labels.xml"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tvlib import Rempl, lancer

AV = '        <value condition="Player.Paused">$LOCALIZE[112]</value>\n        <value>$LOCALIZE[31134]</value>\n    </variable>\n'
NV = ('        <value condition="Player.HasVideo + !String.IsEmpty(VideoPlayer.TVShowTitle)">$INFO[VideoPlayer.TVShowTitle]$INFO[VideoPlayer.Season,  ·  S,]'
      '$INFO[VideoPlayer.Episode, É,]$INFO[VideoPlayer.Title,  ·  ,]</value><!-- DTV-OSD-TITRE -->\n'
      '        <value condition="Player.HasVideo + !String.IsEmpty(VideoPlayer.Title)">$INFO[VideoPlayer.Title]</value>\n')
FICHIERS = {'Includes_Labels.xml': [Rempl('titre de la lecture', AV, NV + AV)]}
if __name__ == '__main__':
    lancer(FICHIERS)
