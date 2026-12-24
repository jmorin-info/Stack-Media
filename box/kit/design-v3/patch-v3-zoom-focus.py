#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design v3 (22/12/2026), 7/ OPTIONNEL : léger zoom du focus dans les rangées (affiches, paysages, numérotées, casting en ronds).
Includes_Lists.xml, List_Core_FocusedLayout : une animation type Focus (zoom 100 -> 104 % autour du centre, 180 ms, tween cubic easing out ; le retour est automatique à la perte du focus) sur le
groupe externe de l'élément sélectionné. Les 4 % de zoom restent dans l'espace entre deux éléments (40 px) : aucun recouvrement.
COÛT : une mise à l'échelle GPU d'un seul élément par déplacement ; à retirer (retour) si les rangées saccadent sur la capture vidéo (voir LISEZMOI § animations).
Marqueur V3-ZOOM ; idempotent ; retour à l'octet près.
usage : patch-v3-zoom-focus.py appliquer|retour|verifier DOSSIER_1080i"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v3lib import Rempl, lancer

AV = ('                    <bottom>-$PARAM[offset_y]</bottom>\n                    <control type="group">\n'
      '                        <animation effect="fade" start="100" end="0" condition="[Control.HasFocus($PARAM[id]) | $PARAM[altfocus]]">Conditional</animation>')
AP = ('                    <bottom>-$PARAM[offset_y]</bottom>\n'
      '                    <animation type="Focus" reversible="true"><effect type="zoom" start="100" end="104" center="auto" time="180" tween="cubic" easing="out" /></animation><!-- V3-ZOOM -->\n'
      '                    <control type="group">\n'
      '                        <animation effect="fade" start="100" end="0" condition="[Control.HasFocus($PARAM[id]) | $PARAM[altfocus]]">Conditional</animation>')

FICHIERS = {'Includes_Lists.xml': [Rempl('zoom du focus', AV, AP)]}

if __name__ == '__main__':
    lancer(FICHIERS)
