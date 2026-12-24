#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design TV (design-tv-20261222, C1 : fiche film, première étape, à juger par jmorin sur la TV avant toute suite).
1. « Lire » devient un vrai bouton : pilule pleine (gris #26262A au repos, laiton du skin quand il a le focus, texte sombre), au lieu d'un onglet
   souligné comme « Détails du fichier » ; il garde son id (4001), son action et sa place (premier, focus par défaut de la fenêtre).
   Includes_Buttons.xml (nouvel include TV_Bouton_Principal) + Includes_DialogInfo.xml (bouton 4001 des fiches vidéo ; la fiche musique n'est pas touchée).
2. « Reprendre » au lieu de « Lire » quand le titre a un point de reprise (Includes_Labels.xml, Label_DialogInfo_PlayButton, ListItem.IsResumable).
3. « Options » devient « Plus » (même fenêtre 1172).
4. La pastille « Streaming · 637,4 Go » du haut de la fiche est masquée (DialogVideoInfo.xml, région PROVENANCE-FICHE intacte).
Les boutons Bande-annonce / Noter / (rien) sont des RÉGLAGES (DialogInfo.movies.item01..03), posés par scripts/design-tv-20261222.py, pas ici.
Marqueurs DTV-FICHE-* ; idempotent ; retour à l'octet près (à retirer AVANT un retour de V3-FICHE, PROVENANCE ou BA-PLEIN-ECRAN).
usage : patch-tv-fiche.py appliquer|retour|verifier DOSSIER_1080i | Includes_Buttons.xml Includes_DialogInfo.xml Includes_Labels.xml DialogVideoInfo.xml"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tvlib import Rempl, lancer

BOUTON = '''
    <include name="TV_Bouton_Principal"> <!-- DTV-FICHE-BOUTON -->
        <param name="control">button</param>
        <definition>
            <control type="$PARAM[control]" id="$PARAM[id]">
                <nested />
                <width>auto</width>
                <height>57</height>
                <align>center</align>
                <aligny>center</aligny>
                <textoffsetx>40</textoffsetx>
                <font>font_main_bold</font>
                <textcolor>dialog_fg_100</textcolor>
                <focusedcolor>FF15100A</focusedcolor>
                <texturefocus colordiffuse="$VAR[ColorHighlight]" border="20">common/menu.png</texturefocus>
                <texturenofocus colordiffuse="FF26262A" border="20">common/menu.png</texturenofocus>
            </control>
        </definition>
    </include>
'''
LIRE_AV = ('                    <!-- Play/Browse -->\n                    <include content="Button_Underline_Switcher">\n                        <param name="id">4001</param>\n'
           '                        <param name="control">button</param>\n')
LIRE_AP = ('                    <!-- Play/Browse -->\n                    <include content="TV_Bouton_Principal"><!-- DTV-FICHE-LIRE -->\n                        <param name="id">4001</param>\n'
           '                        <param name="control">button</param>\n')
PLUS_AV = ('                        <param name="id">4005</param>\n                        <param name="control">button</param>\n'
           '                        <label>$LOCALIZE[33063]</label>\n')
PLUS_AP = ('                        <param name="id">4005</param>\n                        <param name="control">button</param>\n'
           '                        <label>Plus</label><!-- DTV-FICHE-PLUS -->\n')
LAB_AV = '        <value condition="$EXP[Exp_IsFolder]">$LOCALIZE[1024]</value>\n        <value>$LOCALIZE[208]</value>\n'
LAB_AP = ('        <value condition="$EXP[Exp_IsFolder]">$LOCALIZE[1024]</value>\n'
          '        <value condition="ListItem.IsResumable">Reprendre</value><!-- DTV-FICHE-REPRENDRE -->\n        <value>$LOCALIZE[208]</value>\n')
PROV_AV = '        <!-- PROVENANCE-FICHE:debut -->\n        <control type="group">\n'
PROV_AP = '        <!-- PROVENANCE-FICHE:debut -->\n        <control type="group">\n            <visible>false</visible><!-- DTV-FICHE-PROV -->\n'
FICHIERS = {
    'Includes_Buttons.xml': [Rempl('include du bouton principal', '\n</includes>', BOUTON + '\n</includes>')],
    'Includes_DialogInfo.xml': [Rempl('bouton Lire plein', LIRE_AV, LIRE_AP), Rempl('Options -> Plus', PLUS_AV, PLUS_AP)],
    'Includes_Labels.xml': [Rempl('Reprendre', LAB_AV, LAB_AP)],
    'DialogVideoInfo.xml': [Rempl('pastille de provenance de la fiche', PROV_AV, PROV_AP)],
}
if __name__ == '__main__':
    lancer(FICHIERS)
