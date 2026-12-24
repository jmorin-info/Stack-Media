#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design v3 (22/12/2026), 5/ fiche film / série : onglets lisibles et casting en ronds.
 Includes_Buttons.xml, Button_Underline_Switcher (les onglets « Lire / Bande-annonce / Détails du fichier / Options », « Casting / Réalisation… », même composant partout) :
   texte des onglets NON sélectionnés 30 % -> 50 % de blanc (le sélectionné reste à 100 % avec le soulignement laiton).
 Includes_DialogInfo.xml : les deux rangées « Casting » (id 50, avec ou sans casting en ligne TMDb) passent de List_Poster_Row à List_Circle_Row (portraits ronds,
   même hauteur de rangée, 5 visages par écran) ; les rangées d'équipe (réalisation, scénario…) ne sont pas touchées.
 La hiérarchie logo / ligne d'infos / boutons / résumé et la marge gauche (80 px) sont déjà cohérentes dans le skin (mesure sur les captures v22) : rien d'autre n'est déplacé.
Marqueur V3-FICHE ; idempotent ; retour à l'octet près.
usage : patch-v3-fiche.py appliquer|retour|verifier DOSSIER_1080i"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v3lib import Bloc, Rempl, lancer

M = '<!-- V3-FICHE -->'
CAST = ('            <param name="basegroupid">51</param>\n            <param name="label">$LOCALIZE[206]</param>\n            <param name="labelinclude">Object_Null</param>\n'
        '            <param name="categoryid">5029</param>\n            <param name="visible">$EXP[Exp_InfoDialogs_CastCrew_IsCast]</param>\n')
C1_AV = '            <param name="baseid" />\n' + CAST + '            <param name="include">List_Poster_Row</param>\n'
C1_AP = '            <param name="baseid" />\n' + CAST + '            <param name="include">List_Circle_Row</param>' + M + '\n'
C2_AV = '            <param name="baseid">50</param>\n' + CAST + '            <param name="include">List_Poster_Row</param>\n'
C2_AP = '            <param name="baseid">50</param>\n' + CAST + '            <param name="include">List_Circle_Row</param>' + M + '\n'

FICHIERS = {
    'Includes_Buttons.xml': [
        Bloc('onglets', 'Button_Underline_Switcher', [('<textcolor>dialog_fg_30</textcolor>', '<textcolor>dialog_fg_50</textcolor>', 1)], M),
    ],
    'Includes_DialogInfo.xml': [
        Rempl('casting sans TMDb', C1_AV, C1_AP),
        Rempl('casting TMDb', C2_AV, C2_AP),
    ],
}

if __name__ == '__main__':
    lancer(FICHIERS)
