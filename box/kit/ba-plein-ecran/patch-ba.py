#!/usr/bin/env python3
"""Finitions 19/12/2026 (demande jmorin) : la bande-annonce de la fiche AF3 (fenêtre 1123) s'ouvre directement EN GRAND.
Une ligne à marqueur dans 1080i/Custom_1123_Dialog_Trailer.xml : SetProperty(TrailerFullscreen,True,1123) au chargement. Le calque plein
écran d'AF3 (Dialog_DialogTrailer.xml : fond noir + videowindow, visible si Player.HasVideo + TrailerFullscreen) recouvre alors les boutons ;
gauche/droite gardent l'avance de 10 s, Retour ferme la fenêtre (onunload d'AF3 : Action(Stop)) et ramène à la fiche.
usage : patch-ba.py appliquer|retour|verifier FICHIER (copie locale du fichier de la box ; idempotent)."""
import sys
LIGNE = '    <onload>SetProperty(TrailerFullscreen,True,1123)</onload> <!-- FINITIONS:BA-PLEIN-ECRAN -->\n'
ANCRE = '    <onload>SetProperty(TMDbHelper.ServicePause,True)</onload>\n'
mode, f = sys.argv[1], sys.argv[2]
s = open(f, encoding='utf-8').read()
if mode == 'verifier':
    print('present' if LIGNE in s else 'absent'); sys.exit(0)
s = s.replace(LIGNE, '')
if mode == 'appliquer':
    if s.count(ANCRE) != 1:
        sys.exit('ancre introuvable : rien fait')
    s = s.replace(ANCRE, ANCRE + LIGNE)
open(f, 'w', encoding='utf-8').write(s)
import xml.dom.minidom; xml.dom.minidom.parse(f); print(mode, 'OK (XML bien formé)')
