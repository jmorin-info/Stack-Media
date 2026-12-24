#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design TV (design-tv-20261222, G12) : au démarrage de Kodi, le focus arrive sur la 1re rangée (« Reprendre », contrôle 501) au lieu du bouton
« Lire » de la bannière (contrôle 310) : OK reprend directement. Includes_Actions.xml, variable Action_FirstStart_HomeFocus (onload de Home.xml).
Si la rangée n'est pas encore affichée à ce moment, la suite de la variable s'applique comme avant (bannière).
Marqueur DTV-FOCUS ; idempotent ; retour à l'octet près.
usage : patch-tv-focus.py appliquer|retour|verifier DOSSIER_1080i | Includes_Actions.xml"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tvlib import Rempl, lancer

L1 = '        <value condition="Skin.HasSetting(HomeSwitcher.DisableFirstWidgetFocus)">SetFocus(300)</value>\n'
L2 = '        <value condition="!String.IsEmpty(Skin.String(HomeSwitcher.Home.Spotlight.Target))">SetFocus(310)</value>\n'
NV = '        <value condition="Control.IsVisible(501)">SetFocus(501)</value><!-- DTV-FOCUS -->\n'
FICHIERS = {'Includes_Actions.xml': [Rempl('focus sur Reprendre', L1 + L2, L1 + NV + L2)]}
if __name__ == '__main__':
    lancer(FICHIERS)
