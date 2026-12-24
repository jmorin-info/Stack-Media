#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design TV (design-tv-20261222, G11) : les rangées voisines de l'accueil et des hubs restent lisibles : estompage des rangées non focalisées
30 % -> 60 % (Includes_Animations.xml, include Animation_Widget_FadeOut ; même animation, même durée, aucun coût de rendu).
Marqueur DTV-FONDU ; idempotent ; retour à l'octet près.
usage : patch-tv-fondu.py appliquer|retour|verifier DOSSIER_1080i | Includes_Animations.xml"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tvlib import Rempl, lancer

AV = ('    <include name="Animation_Widget_FadeOut">\n        <param name="condition">true</param>\n        <definition>\n'
      '            <include content="_Animation_Widget_FadeOut">\n                <param name="end">30</param>\n')
AP = ('    <include name="Animation_Widget_FadeOut">\n        <param name="condition">true</param>\n        <definition>\n'
      '            <include content="_Animation_Widget_FadeOut">\n                <param name="end">60</param><!-- DTV-FONDU -->\n')
FICHIERS = {'Includes_Animations.xml': [Rempl('estompage des rangées', AV, AP)]}
if __name__ == '__main__':
    lancer(FICHIERS)
