#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design TV (design-tv-20261222, C6, choix n° 2 de jmorin) : sur les affiches, seulement les EXCEPTIONS.
- pastille de disponibilité (Object_DispoBadge, patch DISPO v2 + DESIGN-PASTILLE) : masquée quand DispoCode vaut « dispo » (Dispo) ou « bib »
  (Chez toi) ; restent « Bientôt », « Au cinéma », « À demander », demandes en cours (« 45 % ») ;
  limite : les rangées TMDb Helper (hubs) n'ont pas la propriété DispoCode sur l'élément, leur pastille reste comme avant ;
- pastille de provenance (Object_ProvenanceBadge, patch PROVENANCE : « Streaming », « Disque », « Mixte ») : masquée sur les affiches ;
  la provenance reste dans la fiche (Options > Version et pistes) et dans la PWA.
Includes_Layouts.xml. Marqueurs DTV-PASTILLES-* ; idempotent ; retour à l'octet près (à retirer AVANT un retour des patchs DISPO / PROVENANCE).
usage : patch-tv-pastilles.py appliquer|retour|verifier DOSSIER_1080i | Includes_Layouts.xml"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tvlib import Rempl, lancer

D_AV = '                <!-- DESIGN-PASTILLE -->\n                <control type="image">\n                    <texture colordiffuse="$VAR[DispoCouleurVar]"'
D_AP = ('                <!-- DESIGN-PASTILLE -->\n                <visible>!String.IsEqual(ListItem.Property(DispoCode),dispo) + !String.IsEqual(ListItem.Property(DispoCode),bib)</visible>'
        '<!-- DTV-PASTILLES-DISPO -->\n                <control type="image">\n                    <texture colordiffuse="$VAR[DispoCouleurVar]"')
P_AV = '                <left>8</left>\n                <top>8</top>\n                <width>114</width>\n'
P_AP = '                <left>8</left>\n                <top>8</top>\n                <width>114</width>\n                <visible>false</visible><!-- DTV-PASTILLES-PROV -->\n'
FICHIERS = {'Includes_Layouts.xml': [Rempl('disponibilité : exceptions seulement', D_AV, D_AP), Rempl('provenance masquée', P_AV, P_AP)]}
if __name__ == '__main__':
    lancer(FICHIERS)
