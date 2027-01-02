#!/usr/bin/env python3
"""QUI-REGARDE (profils-box-20261224) : patch de l'en-tête d'Arctic Fuse 3, joué par le kit de la box (manifeste/chaine-skin.txt, option QUI_REGARDE de box.env, kit-suite-20261224) ; pas posé sur la box de référence.
Arctic Fuse 3 : l'en-tête en haut à droite (accueil, hubs, recherche, réglages) affiche discrètement qui regarde, avant l'heure :
« Béatrice • 21:04 • 7°C ». Texte du profil en vigueur, posé par service.qui.regarde dans Window(Home).Property(QuiRegarde.Nom) ;
propriété vide (add-on absent, station jamais jointe) = en-tête inchangé (la forme $INFO[…,,suffixe] n'écrit rien).
Fichier : 1080i/Includes_Furniture.xml, include Furniture_Header_Right (une ligne). Patch à marqueurs, idempotent ; retour octet pour octet.
usage : patch-entete-qui-regarde.py appliquer|retour|verifier Includes_Furniture.xml   (copie locale du fichier)"""
import sys
import xml.dom.minidom

ANCRE = '                <label>$INFO[System.Time]$VAR[Furniture_Header_Right_Temperature, • ,]</label>\n'
ANCIEN = ('                <!-- QUI-REGARDE:debut -->\n'
           '                <label>$INFO[Window(Home).Property(QuiRegarde.Nom),, • ]$INFO[System.Time]$VAR[Furniture_Header_Right_Temperature, • ,]</label>\n'
           '                <!-- QUI-REGARDE:fin -->\n')
# 02/01/2027 (1.1.0) : photo de profil ronde au bord droit ; le texte se décale seulement s'il y a une photo
PHOTO = 'Window(Home).Property(QuiRegarde.Photo)'
NOUVEAU = ANCIEN.replace('                <!-- QUI-REGARDE:fin -->\n',
    '                <animation effect="slide" end="-84,0" time="0" condition="!String.IsEmpty(' + PHOTO + ')">Conditional</animation>\n'
    '                <!-- QUI-REGARDE:fin -->\n')
FIN = ('                <font>font_midi_bold</font>\n                <height>80</height>\n            </control>\n')
IMAGE = ('            <!-- QUI-REGARDE-PHOTO:debut -->\n'
         '            <control type="image">\n'
         '                <right>0</right><top>8</top><width>64</width><height>64</height>\n'
         '                <aspectratio>scale</aspectratio>\n'
         '                <texture background="true" diffuse="special://home/addons/service.qui.regarde/resources/skins/default/media/qr-rond.png">$INFO[' + PHOTO + ']</texture>\n'
         '                <visible>!String.IsEmpty(' + PHOTO + ')</visible>\n'
         '            </control>\n'
         '            <!-- QUI-REGARDE-PHOTO:fin -->\n')
if len(sys.argv) != 3 or sys.argv[1] not in ("appliquer", "retour", "verifier"):
    sys.exit(__doc__)
mode, f = sys.argv[1], sys.argv[2]
s = open(f, encoding="utf-8").read()
if mode == "verifier":
    print("present" if NOUVEAU in s and IMAGE in s else "ancien" if ANCIEN in s else "absent")
    sys.exit(0)
if mode == "appliquer" and NOUVEAU not in s:
    s = s.replace(ANCIEN, ANCRE)          # en-tête déjà posé sans la photo
    if s.count(ANCRE) != 1:
        sys.exit("ligne de l'heure de Furniture_Header_Right introuvable (version d'Arctic Fuse 3 différente) : rien fait")
    i = s.find(FIN, s.index(ANCRE))
    if i < 0 or i - s.index(ANCRE) > 600:
        sys.exit("fin du libellé de l'heure introuvable (version d'Arctic Fuse 3 différente) : rien fait")
    s = s[:i + len(FIN)] + IMAGE + s[i + len(FIN):]
    s = s.replace(ANCRE, NOUVEAU)
elif mode == "retour":
    s = s.replace(IMAGE, "").replace(NOUVEAU, ANCRE).replace(ANCIEN, ANCRE)
xml.dom.minidom.parseString(s.encode("utf-8"))
open(f, "w", encoding="utf-8").write(s)
print(mode, "OK")
