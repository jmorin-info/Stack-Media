#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design v3 (22/12/2026), 6/ économiseur « ambiance » : remplace la fenêtre screensaver-arctic-mirage.xml du skin (utilisée par l'add-on screensaver.arctic.mirage, à installer :
 voir LISEZMOI) par une version sobre pour OLED : fond noir, fanart à 55 %, fondu enchaîné lent de 2,5 s toutes les 45 s, aucun zoom ni glissement, logo + horloge discrète en bas
 (alternance gauche/droite), extinction progressive vers le noir complet après 20 minutes. Fichier source : veille/ambiance-v3.window.xml.
 Ce patch ne change PAS le réglage de Kodi : l'économiseur reste « Noir, 5 min » tant que reglages-skin-v3.sh --veille n'a pas été lancé.
Marqueur V3-VEILLE ; l'original est conservé en base64 dans le commentaire ; retour à l'octet près.
usage : patch-v3-veille.py appliquer|retour|verifier DOSSIER_1080i"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from v3lib import Region, Ancre, lancer, lire


def loc(t):
    i = t.index('<window>') if '<window>' in t else -1
    if i < 0 or t.count('</window>') != 1: raise Ancre('screensaver-arctic-mirage.xml : racine <window> introuvable')
    return i, t.index('</window>') + len('</window>')


def nouveau(orig): return lire(os.path.join(HERE, 'veille', 'ambiance-v3.window.xml')).strip('\n')


FICHIERS = {'screensaver-arctic-mirage.xml': [Region('fenêtre ambiance', loc, nouveau, 'V3-VEILLE')]}

if __name__ == '__main__':
    lancer(FICHIERS)
