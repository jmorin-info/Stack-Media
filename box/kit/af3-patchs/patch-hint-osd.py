#!/usr/bin/env python3
"""Indice « appuyer bas : liste de lecture » de l'OSD de lecture (constat de jmorin le 20/12/2026 : « devant l'épisode, je ne vois pas… »).

Diagnostic (1080i/DialogSeekBar.xml + Includes_OSD.xml, Arctic Fuse 3 3.7.5, non modifiés par nos patchs) : l'indice est l'include
OSD_CastInfo_HintText (flèche + « Appuyer bas » + $VAR[Label_OSD_HintText] = « Liste de lecture » pour un épisode), posé avec centerbottom=20,
hauteur 40 : texte centré à y=1060 sur 1080, soit 20 px du bord bas, SOUS la rangée de boutons (80 px centrés à y=1000, donc jusqu'à 1040),
en couleur main_fg_30 (30 % de blanc) et police font_tiny. La calibration d'overscan du mode 2160p23.98 coupe à y=1073 et la LG, tant que
« Juste balayage » n'est pas actif sur HDMI 4, rogne encore quelques pour cent : l'indice tombe hors champ (et il est très pâle).
Il n'est masqué par aucun de nos patchs (pastilles, bouton passer, saut ne touchent ni DialogSeekBar.xml ni cet include).

Correctif : le même indice, remonté à y=820-860 (zone sûre, au-dessus des heures 878-918 et de la barre), aligné à droite (marge 80),
en main_fg_90 et font_mini ; même condition de visibilité, mêmes étiquettes (rien d'autre ne change).
Patch à marqueurs HINT-OSD, idempotent ; « retour » rend le fichier d'origine à l'octet près.
usage : patch-hint-osd.py appliquer|retour|verifier DialogSeekBar.xml   (copie locale du fichier de la box)"""
import re, sys, xml.dom.minidom
D = '                    <!-- HINT-OSD:debut -->\n'
F = '                    <!-- HINT-OSD:fin -->\n'
RE = re.compile(r'                    <include content="OSD_CastInfo_HintText">\n'
                r'                        <param name="label">\$VAR\[Label_OSD_HintText\]</param>\n'
                r'                        <param name="visible">([^\n]*)</param>\n'
                r'                    </include>\n')
NEW = '''                    <control type="group">
                        <top>820</top>
                        <height>40</height>
                        <right>80</right>
                        <visible>%s</visible>
                        <include content="Animation_Fade_In"><param name="type">Visible</param><param name="reversible">true</param></include>
                        <include content="Animation_Fade_Out"><param name="type">Hidden</param><param name="reversible">true</param></include>
                        <control type="grouplist">
                            <left>0</left>
                            <right>0</right>
                            <orientation>horizontal</orientation>
                            <align>right</align>
                            <control type="image">
                                <height>40</height>
                                <width>40</width>
                                <aspectratio>keep</aspectratio>
                                <texture colordiffuse="main_fg_90">special://skin/extras/icons/arrow-down.png</texture>
                            </control>
                            <control type="label">
                                <textcolor>main_fg_90</textcolor>
                                <width>auto</width>
                                <font>font_mini</font>
                                <label>$LOCALIZE[31594]:  $VAR[Label_OSD_HintText]</label>
                            </control>
                        </control>
                    </control>
'''
mode, f = sys.argv[1], sys.argv[2]
if mode not in ('appliquer', 'retour', 'verifier'):
    sys.exit('mode inconnu : ' + mode)
s = open(f, encoding='utf-8').read()
if mode == 'verifier':
    print('present' if D in s and F in s else 'absent'); sys.exit(0)
if D in s:                                    # retour : rétablit l'include d'origine (mémorisé dans le commentaire)
    m = re.search(re.escape(D) + r' *<!-- ORIG:(.*?):ORIG -->\n(.*?)' + re.escape(F), s, re.S)
    vis = m.group(1)
    orig = ('                    <include content="OSD_CastInfo_HintText">\n                        <param name="label">$VAR[Label_OSD_HintText]</param>\n'
            '                        <param name="visible">' + vis + '</param>\n                    </include>\n')
    s = s[:m.start()] + orig + s[m.end():]
if mode == 'appliquer':
    ms = RE.findall(s)
    if len(ms) != 1:
        sys.exit('ancre introuvable ou multiple (%d) : rien fait' % len(ms))
    vis = ms[0]
    s = RE.sub(lambda m: D + '                    <!-- ORIG:' + vis.replace('--', '- -') + ':ORIG -->\n' + NEW % vis + F, s, count=1)
open(f, 'w', encoding='utf-8').write(s)
xml.dom.minidom.parse(f); print(mode, 'OK (XML bien formé)')
