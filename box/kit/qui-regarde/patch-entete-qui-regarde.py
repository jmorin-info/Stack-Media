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
NOUVEAU = ('                <!-- QUI-REGARDE:debut -->\n'
           '                <label>$INFO[Window(Home).Property(QuiRegarde.Nom),, • ]$INFO[System.Time]$VAR[Furniture_Header_Right_Temperature, • ,]</label>\n'
           '                <!-- QUI-REGARDE:fin -->\n')
if len(sys.argv) != 3 or sys.argv[1] not in ("appliquer", "retour", "verifier"):
    sys.exit(__doc__)
mode, f = sys.argv[1], sys.argv[2]
s = open(f, encoding="utf-8").read()
if mode == "verifier":
    print("present" if NOUVEAU in s else "absent")
    sys.exit(0)
if mode == "appliquer" and NOUVEAU not in s:
    if s.count(ANCRE) != 1:
        sys.exit("ligne de l'heure de Furniture_Header_Right introuvable (version d'Arctic Fuse 3 différente) : rien fait")
    s = s.replace(ANCRE, NOUVEAU)
elif mode == "retour":
    s = s.replace(NOUVEAU, ANCRE)
xml.dom.minidom.parseString(s.encode("utf-8"))
open(f, "w", encoding="utf-8").write(s)
print(mode, "OK")
