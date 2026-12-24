#!/usr/bin/env python3
"""Design 20/12/2026 : l'étiquette de la date de sortie d'un film (ligne d'infos : accueil, fiche) s'affichait « CRÉÉ » ($LOCALIZE[20473] de Kodi,
« Created » = date de création) ; la date est celle de SORTIE (Premiered). Remplacée par « Sortie ». Une seule occurrence modifiée
(<param name="caption"> de l'include de la ligne Premiered, Includes_InfoLine.xml ; les libellés « [••] » des réglages restent).
Marqueur DESIGN-FR:sortie, idempotent ; « retour » rend le fichier d'origine à l'octet près.
usage : patch-sortie.py appliquer|retour|verifier Includes_InfoLine.xml   (copie locale du fichier de la box)"""
import sys, xml.dom.minidom
AV = '                <param name="label">$INFO[$PARAM[source].Premiered]</param>\n                <param name="caption">$LOCALIZE[20473]</param>\n'
AP = '                <param name="label">$INFO[$PARAM[source].Premiered]</param>\n                <param name="caption">Sortie</param><!-- DESIGN-FR:sortie -->\n'
mode, f = sys.argv[1], sys.argv[2]
s = open(f, encoding='utf-8').read()
if mode == 'verifier':
    print('present' if AP in s else 'absent'); sys.exit(0)
if mode == 'retour':
    s = s.replace(AP, AV)
elif mode == 'appliquer':
    if AP in s: pass
    elif s.count(AV) != 1: sys.exit('ancre introuvable ou multiple (%d) : rien fait' % s.count(AV))
    else: s = s.replace(AV, AP)
else: sys.exit('mode inconnu')
open(f, 'w', encoding='utf-8').write(s); xml.dom.minidom.parse(f); print(mode, 'OK (XML bien formé)')
