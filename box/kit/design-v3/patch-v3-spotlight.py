#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design v3 (22/12/2026), 3/ bannière d'accueil (Spotlight « À la une ») plus immersive.
 Includes_Info.xml
  - Info_Title : la hauteur du bloc titre et du logo deviennent des paramètres (title_h, logo_h ; défauts = constantes d'origine info_title_h 140 et info_title_logo_h 135) ;
  - Info_Panel : nouveaux paramètres title_h, logo_h, title_w (mêmes défauts) transmis à Info_Title ; l'espaceur « sans titre » prend title_h aussi.
    => RIEN ne change ailleurs (fiche, rangées, OSD) tant qu'on ne passe pas d'autres valeurs.
 Includes_Hubs.xml
  - Hub_Spotlight_Info : logo 180 px de haut (au lieu de 135) sur 800 px de large (au lieu de 640) ; bloc remonté de 50 px (280 -> 230) ET zone d'affichage allongée de 50 px (nouvel include Info_Panel_Dimensions_V3, 470 au lieu de 420 de haut) pour que la ligne d'infos,
    le résumé et les notes restent EXACTEMENT où ils sont et que le bas de la zone (écrêtage du grouplist) ne bouge pas (le logo grandit vers le haut) ; résumé limité à 2 lignes (plotheight 120) ; fondu 300 ms du bloc d'infos pendant le changement
    de titre (animation conditionnelle sur Container(301).Scrolling).
  - Hub_Spotlight : deux boutons de plus à droite de « Plus d'informations » : « Bande-annonce » (id 317) et « + Ma liste » (id 318) ; mêmes cercles de 60 px que « Plus d'informations »,
    focus laiton automatique, navigation gauche/droite native du grouplist 310 ; clic = RunScript du fichier scripts-box/spotlight-actions.py (déposé dans /storage/.kodi/userdata/scripts-v3/).
Marqueur V3-SPOT ; idempotent ; retour à l'octet près.
usage : patch-v3-spotlight.py appliquer|retour|verifier DOSSIER_1080i"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v3lib import Rempl, Bloc, Perso, Ancre, lancer

M = '<!-- V3-SPOT -->'

# ---------- Includes_Info.xml ----------
T_AV = ('        <param name="croplogo">Window.Property(TMDbHelper.ListItem.CropImage)</param>\n        <definition>\n            <control type="group">\n'
        '                <left>$PARAM[left]</left>\n                <width>$PARAM[width]</width>\n                <height>info_title_h</height>')
T_AP = ('        <param name="croplogo">Window.Property(TMDbHelper.ListItem.CropImage)</param>\n'
        '        <param name="title_h">info_title_h</param>' + M + '\n        <param name="logo_h">info_title_logo_h</param>\n        <definition>\n            <control type="group">\n'
        '                <left>$PARAM[left]</left>\n                <width>$PARAM[width]</width>\n                <height>$PARAM[title_h]</height>')
P_AV = ('        <param name="plotwidth">800</param>\n        <param name="plotaligny">center</param>\n')
P_AP = P_AV + '        <param name="title_h">info_title_h</param>' + M + '\n        <param name="logo_h">info_title_logo_h</param>\n        <param name="title_w">info_title_w</param>\n'
C_AV = ('                <include content="Info_Title" condition="$PARAM[include_title]">\n                    <param name="colordiffuse">$PARAM[colordiffuse]</param>\n'
        '                    <param name="container">$PARAM[container]</param>\n                    <param name="service">$PARAM[service]</param>\n'
        '                    <param name="croplogo">$PARAM[croplogo]</param>\n                </include>\n'
        '                <include content="Object_Control" condition="![$PARAM[include_title]]">\n                    <param name="control">group</param>\n'
        '                    <height>info_title_h</height>\n                </include>')
C_AP = ('                <include content="Info_Title" condition="$PARAM[include_title]">\n                    <param name="colordiffuse">$PARAM[colordiffuse]</param>\n'
        '                    <param name="container">$PARAM[container]</param>\n                    <param name="service">$PARAM[service]</param>\n'
        '                    <param name="croplogo">$PARAM[croplogo]</param>\n'
        '                    <param name="title_h">$PARAM[title_h]</param>' + M + '\n                    <param name="logo_h">$PARAM[logo_h]</param>\n'
        '                    <param name="width">$PARAM[title_w]</param>\n                </include>\n'
        '                <include content="Object_Control" condition="![$PARAM[include_title]]">\n                    <param name="control">group</param>\n'
        '                    <height>$PARAM[title_h]</height>\n                </include>')

# ---------- Includes_Hubs.xml ----------
H_AV = ('    <include name="Hub_Spotlight_Info">\n        <control type="group">\n            <top>280</top>\n            <visible>!$EXP[Exp_InfoDialogs]</visible>\n'
        '            <visible>$EXP[Hub_Spotlight_Visible_Expression]</visible>\n')
H_AP = ('    <include name="Hub_Spotlight_Info">\n        <control type="group">\n            <top>230</top>' + M + '\n            <visible>!$EXP[Exp_InfoDialogs]</visible>\n'
        '            <visible>$EXP[Hub_Spotlight_Visible_Expression]</visible>\n'
        '            <animation effect="fade" start="100" end="0" time="300" tween="sine" easing="inout" condition="Container(301).Scrolling">Conditional</animation>\n')
I_AV = ('            <include>Info_Panel_Dimensions</include>\n            <include content="Info_Panel">\n                <param name="container">Container(301).</param>\n'
        '                <param name="visible_line">String.IsEmpty(Window(Home).Property(Background.ShowOverlay))</param>\n')
I_AP = ('            <include>Info_Panel_Dimensions_V3</include>' + M + '\n            <include content="Info_Panel">\n                <param name="container">Container(301).</param>\n'
        '                <param name="title_h">190</param>\n                <param name="logo_h">180</param>\n                <param name="title_w">800</param>\n'
        '                <param name="plotheight">120</param>\n'
        '                <param name="visible_line">String.IsEmpty(Window(Home).Property(Background.ShowOverlay))</param>\n')

# zone d'affichage du bloc d'infos : 470 px de haut (au lieu de 420) depuis 50 px plus haut -> le bas de la zone (et donc l'écrêtage du grouplist) ne bouge pas
DIM = ('    <!-- V3-SPOT:dim:debut -->\n    <include name="Info_Panel_Dimensions_V3">\n        <width>info_panel_w</width>\n        <left>view_pad</left>\n        <height>470</height>\n'
       '        <top>view_pad</top>\n    </include>\n    <!-- V3-SPOT:dim:fin -->\n\n')
D_ANCRE = '    <include name="Info_Panel_Dimensions">\n'


def app_dim(t):
    n = t.count(D_ANCRE)
    if n != 1: raise Ancre('Info_Panel_Dimensions trouvé %d fois' % n)
    return t.replace(D_ANCRE, DIM + D_ANCRE)


def bouton(n, groupe, libelle, icone, arg):
    return '''                    <include content="Hub_Spotlight_Button_Circle">
                        <param name="id">%d</param>
                        <param name="groupid">%d</param>
                        <param name="label">%s</param>
                        <param name="image">special://skin/extras/icons/%s.png</param>
                        <param name="size">60</param>
                        <param name="bordersize">0</param>
                        <param name="left">40</param>
                        <onclick>RunScript(/storage/.kodi/userdata/scripts-v3/spotlight-actions.py,%s)</onclick>
                        <include content="Hub_Spotlight_Button">
                            <param name="id">%d</param>
                            <param name="window">$PARAM[window]</param>
                        </include>
                    </include>
''' % (n, groupe, libelle, icone, arg, n)


BOUTONS = ('                    <!-- V3-SPOT:boutons:debut -->\n' + bouton(317, 327, 'Bande-annonce', 'clapperboard', 'ba')
           + bouton(318, 328, '+ Ma liste', 'plus', 'maliste') + '                    <!-- V3-SPOT:boutons:fin -->\n')
B_ANCRE = '                    <control type="image" id="315">\n'


def app_boutons(t):
    n = t.count(B_ANCRE)
    if n != 1: raise Ancre('boutons : ancre id=315 trouvée %d fois' % n)
    return t.replace(B_ANCRE, BOUTONS + B_ANCRE)


FICHIERS = {
    'Includes_Info.xml': [
        Rempl('Info_Title', T_AV, T_AP),
        Bloc('Info_Title logo', 'Info_Title', [('<height>info_title_logo_h</height>', '<height>$PARAM[logo_h]</height>', 4)], '<!-- V3-SPOT-LOGO -->'),
        Rempl('Info_Panel params', P_AV, P_AP),
        Rempl('Info_Panel appel Info_Title', C_AV, C_AP),
        Perso('zone 470 px', app_dim, lambda t: t.replace(DIM, ''), lambda t: DIM in t),
    ],
    'Includes_Hubs.xml': [
        Rempl('Hub_Spotlight_Info', H_AV, H_AP),
        Rempl('Hub_Spotlight_Info Info_Panel', I_AV, I_AP),
        Perso('Hub_Spotlight boutons', app_boutons, lambda t: t.replace(BOUTONS, ''), lambda t: BOUTONS in t),
    ],
}

if __name__ == '__main__':
    lancer(FICHIERS)
