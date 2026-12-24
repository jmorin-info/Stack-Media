#!/usr/bin/env python3
"""Design 20/12/2026 : typographie plus fine et plus nette (interface 1080p agrandie en 2160p).
1) Includes_Font.xml : les 3 polices de TITRE (font_title_huge/midi/main) passent de la graisse Bold à Regular (même famille Inter, même corps).
2) Includes_Info.xml : le résumé (Info_Plot_TextBox) passe de 70 % à 90 % de blanc (contraste du texte secondaire).
Marqueur DESIGN-TYPO, idempotent ; « retour » rend les fichiers d'origine à l'octet près.
usage : patch-typo.py appliquer|retour|verifier Includes_Font.xml Includes_Info.xml (copies locales des fichiers de la box)"""
import sys, re, xml.dom.minidom
M = ' <!-- DESIGN-TYPO -->'
mode, ff, fi = sys.argv[1], sys.argv[2], sys.argv[3]
F, I = open(ff, encoding='utf-8').read(), open(fi, encoding='utf-8').read()
TIT = ['font_title_huge', 'font_title_midi', 'font_title_main']
def titre(n, bold): return re.compile(r'(<name>%s</name>\s*<filename>)\$PARAM\[%s\](</filename>)' % (n, 'font_bold' if bold else 'font_regular') + (r'' if bold else re.escape(M)))
AV_I = '<textcolor>$PARAM[colordiffuse]_70</textcolor>\n                    <label>$PARAM[label]</label>\n                    <font>font_main_plot</font>'
AP_I = '<textcolor>$PARAM[colordiffuse]_90</textcolor>' + M + '\n                    <label>$PARAM[label]</label>\n                    <font>font_main_plot</font>'
if mode == 'verifier':
    print('present' if M in F and AP_I in I else 'absent'); sys.exit(0)
for n in TIT:                                           # retour d'abord (idempotence)
    F = titre(n, False).sub(lambda m: m.group(1) + '$PARAM[font_bold]' + m.group(2), F)
I = I.replace(AP_I, AV_I)
if mode == 'appliquer':
    for n in TIT:
        F, k = titre(n, True).subn(lambda m: m.group(1) + '$PARAM[font_regular]' + m.group(2) + M, F)
        if k != 1: sys.exit('ancre %s introuvable (%d) : rien fait' % (n, k))
    if I.count(AV_I) != 1: sys.exit('ancre du résumé introuvable : rien fait')
    I = I.replace(AV_I, AP_I)
elif mode != 'retour': sys.exit('mode inconnu')
open(ff, 'w', encoding='utf-8').write(F); open(fi, 'w', encoding='utf-8').write(I)
xml.dom.minidom.parse(ff); xml.dom.minidom.parse(fi); print(mode, 'OK (XML bien formés)')
