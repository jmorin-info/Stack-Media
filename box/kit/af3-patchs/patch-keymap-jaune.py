#!/usr/bin/env python3
"""Touche JAUNE de la télécommande, en lecture plein écran = RunScript(script.infos.techniques) (panneau « Infos techniques »).
Le <global> de Kodi 21 donne au jaune ActivateWindow(Music) : inutile pendant un film. Section <FullscreenVideo> du keymap du profil « home »
(userdata/profiles/home/keymaps/remote.xml) : on y ajoute la ligne <yellow>, entre marqueurs INFOS-TECH-TOUCHE. Rien d'autre ne change.
Idempotent ; « retour » rend le fichier d'origine à l'octet près. Effet : Action(reloadkeymaps) ou prochain démarrage de Kodi.
usage : patch-keymap-jaune.py appliquer|retour|verifier remote.xml   (copie locale du fichier de la box)"""
import sys, xml.dom.minidom
LIGNE = '      <!-- INFOS-TECH-TOUCHE:debut -->\n      <yellow>RunScript(script.infos.techniques)</yellow>\n      <!-- INFOS-TECH-TOUCHE:fin -->\n'
ANCRE = '  <FullscreenVideo>\n    <remote>\n'
mode, f = sys.argv[1], sys.argv[2]
if mode not in ('appliquer', 'retour', 'verifier'):
    sys.exit('mode inconnu : ' + mode)
s = open(f, encoding='utf-8').read()
if mode == 'verifier':
    print('present' if LIGNE in s else 'absent'); sys.exit(0)
s = s.replace(LIGNE, '')
if mode == 'appliquer':
    if s.count(ANCRE) != 1 or '<yellow>' in s.split(ANCRE)[1].split('</FullscreenVideo>')[0]:
        sys.exit('section <FullscreenVideo> introuvable ou jaune déjà affecté : rien fait')
    s = s.replace(ANCRE, ANCRE + LIGNE)
open(f, 'w', encoding='utf-8').write(s)
xml.dom.minidom.parse(f); print(mode, 'OK (XML bien formé)')
