#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design TV (design-tv-20261222, G6) : alignement des boutons de l'écran de lecture sur la marge (VideoOSD.xml). Enveloppe du patch déjà prêt
kit/design-v3/patch-v3-osdalign.py (mêmes éditions, mêmes marqueurs V3-OSDALIGN-*) pour l'appeler aussi en mode « fichiers » (scripts/af3-patchs.sh).
usage : patch-tv-osdalign.py appliquer|retour|verifier DOSSIER_1080i | VideoOSD.xml"""
import importlib.util, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tvlib import lancer
_s = importlib.util.spec_from_file_location('v3osdalign', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'design-v3', 'patch-v3-osdalign.py'))
_m = importlib.util.module_from_spec(_s); _s.loader.exec_module(_m)
FICHIERS = _m.FICHIERS
if __name__ == '__main__':
    lancer(FICHIERS)
