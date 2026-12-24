#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design v3 (22/12/2026), 1/ fond de l'accueil : dégradés plus profonds vers le vrai noir sur le fanart plein cadre.
Includes_Background.xml, include Background_Main_Overlay : après les deux calques d'origine (combined_flixart / combined_overlay), ajoute un groupe de
4 dégradés NOIRS (gauche 65 %, bas 80 %, haut 40 %, bord droit 35 %), visible seulement sur l'accueil et les hubs 1101 à 1104 hors fiche (Exp_InfoDialogs),
avec fondu 350 ms à l'apparition et 250 ms à la disparition. Textures du skin déjà présentes (common/gradient-h.png et gradient-v.png).
Marqueur V3-FOND ; idempotent ; retour = suppression du groupe (octet pour octet).
usage : patch-v3-fond.py appliquer|retour|verifier DOSSIER_1080i"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v3lib import Perso, Ancre, lancer

DEB, FIN = '\n        <!-- V3-FOND:debut -->', '<!-- V3-FOND:fin -->'
GROUPE = DEB + '''
        <control type="group">
            <visible>[Window.IsVisible(Home) | Window.IsVisible(1101) | Window.IsVisible(1102) | Window.IsVisible(1103) | Window.IsVisible(1104)] + !$EXP[Exp_InfoDialogs]</visible>
            <include content="Animation_Fade_In">
                <param name="type">Visible</param>
                <param name="time">350</param>
            </include>
            <include content="Animation_Fade_Out">
                <param name="type">Hidden</param>
                <param name="time">250</param>
            </include>
            <control type="image">
                <left>0</left>
                <width>1300</width>
                <texture colordiffuse="a6000000" border="0,4,0,4" flipx="true">common/gradient-h.png</texture>
            </control>
            <control type="image">
                <bottom>0</bottom>
                <height>640</height>
                <texture colordiffuse="cc000000" border="4,0,4,0">common/gradient-v.png</texture>
            </control>
            <control type="image">
                <top>0</top>
                <height>200</height>
                <texture colordiffuse="66000000" border="4,0,4,0" flipy="true">common/gradient-v.png</texture>
            </control>
            <control type="image">
                <right>0</right>
                <width>360</width>
                <texture colordiffuse="59000000" border="0,4,0,4">common/gradient-h.png</texture>
            </control>
        </control>
        ''' + FIN


def borne(t):
    i = t.find('<include name="Background_Main_Overlay">')
    if i < 0: raise Ancre('Background_Main_Overlay introuvable')
    return t.index('\n    </include>', i)


def present(t): return GROUPE in t


def appliquer(t):
    j = borne(t)
    return t[:j] + GROUPE + t[j:]


def retour(t):
    if GROUPE not in t: return t
    return t.replace(GROUPE, '')


FICHIERS = {'Includes_Background.xml': [Perso('fond', appliquer, retour, present)]}

if __name__ == '__main__':
    lancer(FICHIERS)
