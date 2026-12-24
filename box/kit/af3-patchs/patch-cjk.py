#!/usr/bin/env python3
"""Design 22/12/2026 : repli CJK (japonais, coréen) des polices du skin Arctic Fuse 3 (noms de réalisateurs et d'acteurs en cases vides).
Le jeu « Default » du skin (non unicode) utilise Inter-Regular / Inter-Light / Inter-Bold (latin seulement). Les trois fichiers « *-CJK.ttf »
(kit/af3-patchs/polices-cjk/, fabriqués par construire.py : Inter + kana, ponctuation CJK, kanji JIS X 0208 niveaux 1 et 2, hangul KS X 1001,
glyphes pris dans RobotoCJKSC) sont déposés dans fonts/ du skin ; ce patch ne change QUE les trois paramètres du jeu Font_Default
(font_regular, font_light, font_bold) dans Includes_Font.xml. Métriques latines identiques (vérifié) : rien ne bouge.
Marqueur DESIGN-CJK, idempotent ; « retour » rend le fichier d'origine à l'octet près.
usage : patch-cjk.py appliquer|retour|verifier Includes_Font.xml (copie locale du fichier de la box)"""
import sys, re, xml.dom.minidom
M = ' <!-- DESIGN-CJK -->'
PARAMS = [('font_bold', 'Inter-Bold'), ('font_regular', 'Inter-Regular'), ('font_light', 'Inter-Light')]
mode, ff = sys.argv[1], sys.argv[2]
F = open(ff, encoding='utf-8').read()
def av(p, n): return '<param name="%s">%s.ttf</param>' % (p, n)
def ap(p, n): return '<param name="%s">%s-CJK.ttf</param>%s' % (p, n, M)
if mode == 'verifier':
    print('present' if all(ap(p, n) in F for p, n in PARAMS) else 'absent'); sys.exit(0)
for p, n in PARAMS: F = F.replace(ap(p, n), av(p, n))      # retour d'abord (idempotence)
if mode == 'appliquer':
    for p, n in PARAMS:
        if F.count(av(p, n)) != 1: sys.exit('ancre %s introuvable (%d) : rien fait' % (p, F.count(av(p, n))))
        F = F.replace(av(p, n), ap(p, n))
elif mode != 'retour': sys.exit('mode inconnu')
open(ff, 'w', encoding='utf-8').write(F); xml.dom.minidom.parse(ff); print(mode, 'OK (XML bien formé)')
