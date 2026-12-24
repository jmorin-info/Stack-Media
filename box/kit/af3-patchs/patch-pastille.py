#!/usr/bin/env python3
"""Design 20/12/2026 (lot 4) : badge de disponibilité en petite pastille.
1) Includes_Layouts.xml : l'include Object_DispoBadge (barre pleine largeur de 34 px en haut des affiches, qui masquait les titres et chevauchait le texte)
   devient une pastille de 164 x 28 px dans le coin haut-droit, police font_hint_bold si elle existe sinon font_tiny_bold.
2) DialogVideoInfo.xml : le bandeau vert « Disponible maintenant (VO + VF) » de la fiche (doublon de la ligne verte à gauche) est masqué (<visible>false</visible>).
Marqueur DESIGN-PASTILLE ; appliquer deux fois = une fois ; « retour » rend les fichiers d'origine à l'octet près.
usage : patch-pastille.py appliquer|retour|verifier Includes_Layouts.xml DialogVideoInfo.xml (copies locales des fichiers de la box)"""
import sys, xml.dom.minidom
M = '<!-- DESIGN-PASTILLE -->'
# largeur 164 px depuis le 20/12 23:30 (« À demander » était tronqué à 132 px) ; l'ancienne forme (132) reste reconnue par « retour »
L_AV = ('            <control type="group">\n                <left>10</left>\n                <right>10</right>\n                <top>10</top>\n                <height>34</height>\n')
L_AP164 = ('            <control type="group">\n                <right>10</right>\n                <top>10</top>\n                <width>164</width>\n                <height>28</height>\n                ' + M + '\n')
L_AP132 = L_AP164.replace('<width>164</width>', '<width>132</width>')
# 22/12 (jmorin : PETITE pastille dans un coin) : 124 x 24 px, marge de 8 px, police font_hint_bold (15 px) ; libellés raccourcis côté add-on (mes.suggestions lib.py)
L_AP = ('            <control type="group">\n                <right>8</right>\n                <top>8</top>\n                <width>124</width>\n                <height>24</height>\n                ' + M + '\n')
L_AP108 = L_AP.replace('<width>124</width>', '<width>108</width>')   # variante du 22/12 10:55, reconnue par « retour »
D_AV = '            <right>70</right>\n            <top>34</top>\n            <width>760</width>\n            <height>46</height>\n'
D_AP = D_AV + '            <visible>false</visible>' + M + '\n'
mode, fl, fd = sys.argv[1], sys.argv[2], sys.argv[3]
L, D = open(fl, encoding='utf-8').read(), open(fd, encoding='utf-8').read()
DEB = L.index('<include name="Object_DispoBadge">') if '<include name="Object_DispoBadge">' in L else -1
if mode == 'verifier':
    print('present' if M in L and M in D and L_AP in L else 'absent'); sys.exit(0)
L = L.replace(L_AP, L_AV).replace(L_AP108, L_AV).replace(L_AP164, L_AV).replace(L_AP132, L_AV); D = D.replace(D_AP, D_AV)               # retour d'abord (idempotence)
if DEB >= 0:                                                                                  # police d'origine (retour exact)
    _k = L.index('</include>', DEB); L = L[:DEB] + L[DEB:_k].replace('<font>font_hint_bold</font>', '<font>font_tiny_bold</font>') + L[_k:]
if mode == 'appliquer':
    if DEB < 0 or L.count(L_AV) < 1: sys.exit('ancre Object_DispoBadge introuvable : rien fait')
    i = L.index('<include name="Object_DispoBadge">'); j = L.index(L_AV, i)
    L = L[:j] + L_AP + L[j + len(L_AV):]
    k = L.index('</include>', i); L = L[:i] + L[i:k].replace('<font>font_tiny_bold</font>', '<font>font_hint_bold</font>') + L[k:]
    if D.count(D_AV) != 1: sys.exit('ancre du bandeau de fiche introuvable : rien fait')
    D = D.replace(D_AV, D_AP)
elif mode != 'retour': sys.exit('mode inconnu')
open(fl, 'w', encoding='utf-8').write(L); open(fd, 'w', encoding='utf-8').write(D)
xml.dom.minidom.parse(fl); xml.dom.minidom.parse(fd); print(mode, 'OK (XML bien formés)')
