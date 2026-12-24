#!/usr/bin/env python3
"""Design 20/12/2026 : classification en français. Le skin (3.7.5) n'a pas de $MAP sous Kodi 21 : la valeur brute de la bibliothèque s'affichait
(« Rated TP », « Rated U », « TV-MA »…). Le premier include d'Info_Line_Caption_MPAA (Includes_Maps_MPAA.xml, Kodi < 22) est remplacé par des
variantes à libellé fixe, choisies par la valeur (conditions dynamiques sur $PARAM[source].MPAA) : « Tous publics », « -10 », « -12 », « -16 », « -18 » ;
toute autre valeur reste affichée telle quelle. L'include d'origine est mémorisé dans un commentaire (base64) : retour à l'octet près.
Marqueur DESIGN-FR:classification. usage : patch-classification.py appliquer|retour|verifier Includes_Maps_MPAA.xml (copie locale du fichier de la box)"""
import sys, re, base64, xml.dom.minidom
D, F = '            <!-- DESIGN-FR:classification:debut -->\n', '            <!-- DESIGN-FR:classification:fin -->\n'
ORIG = ('            <include content="Info_Line_Caption" condition="!$EXP[Exp_Kodi_IsPiers]">\n'
        '                <param name="visible">$PARAM[visible]</param>\n'
        '                <param name="label">$INFO[$PARAM[source].MPAA]</param>\n'
        '                <param name="caption">$PARAM[caption]</param>\n'
        '                <param name="tint">$PARAM[tint]</param>\n'
        '                <param name="min_width">$PARAM[min_width]</param>\n'
        '                <param name="colordiffuse">$PARAM[colordiffuse]</param>\n'
        '            </include>\n')
TABLE = [('Tous publics', ['Rated TP', 'TP', 'Rated U', 'U', 'G', 'Rated G', 'TV-Y', 'Rated TV-Y', 'TV-G', 'Rated TV-G', 'Rated: TP']),
         ('-10', ['Rated 10', '10', 'TV-PG', 'Rated TV-PG', 'PG', 'Rated PG']),
         ('-12', ['Rated 12', '12', 'TV-14', 'Rated TV-14', 'PG-13', 'Rated PG-13']),
         ('-16', ['Rated 16', '16', 'TV-MA', 'Rated TV-MA', 'R', 'Rated R']),
         ('-18', ['Rated 18', '18', 'Rated NC-17', 'NC-17'])]
def egal(vs): return ' | '.join('String.IsEqual($PARAM[source].MPAA,%s)' % v for v in vs)
def variante(vis, label):
    return ('            <include content="Info_Line_Caption" condition="!$EXP[Exp_Kodi_IsPiers]">\n'
            '                <param name="visible">%s</param>\n                <param name="label">%s</param>\n' % (vis, label) +
            '                <param name="caption">$PARAM[caption]</param>\n                <param name="tint">$PARAM[tint]</param>\n'
            '                <param name="min_width">$PARAM[min_width]</param>\n                <param name="colordiffuse">$PARAM[colordiffuse]</param>\n            </include>\n')
def nouveau():
    tout = [v for _, vs in TABLE for v in vs]
    b = ''.join(variante('[$PARAM[visible]] + [%s]' % egal(vs), lab) for lab, vs in TABLE)
    b += variante('[$PARAM[visible]] + ![%s]' % egal(tout), '$INFO[$PARAM[source].MPAA]')
    mem = base64.b64encode(ORIG.encode()).decode()
    return D + '            <!-- ORIG:' + mem + ':ORIG -->\n' + b.replace('&', '&amp;') + F
mode, f = sys.argv[1], sys.argv[2]
s = open(f, encoding='utf-8').read()
if mode == 'verifier':
    print('present' if D in s and F in s else 'absent'); sys.exit(0)
if D in s:
    m = re.search(re.escape(D) + r' *<!-- ORIG:([A-Za-z0-9+/=]+):ORIG -->\n.*?' + re.escape(F), s, re.S)
    s = s[:m.start()] + base64.b64decode(m.group(1)).decode() + s[m.end():]
if mode == 'appliquer':
    if s.count(ORIG) != 1: sys.exit('ancre introuvable ou multiple (%d) : rien fait' % s.count(ORIG))
    s = s.replace(ORIG, nouveau())
elif mode != 'retour': sys.exit('mode inconnu')
open(f, 'w', encoding='utf-8').write(s); xml.dom.minidom.parse(f); print(mode, 'OK (XML bien formé)')
