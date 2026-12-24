#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design v3 (22/12/2026), 2/ ligne d'infos épurée : « année · durée · classification · pastilles qualité · note », sur UNE ligne, partout où le skin
affiche la ligne d'infos (bannière d'accueil, fiche, OSD d'information).
 Includes_Info.xml
  a) Info_Line_Caption (valeur sous une légende minuscule « SORTIE / CLASSÉ / DURÉE », style d'origine) devient une simple valeur en texte fin (font_main, 90 %),
     précédée d'une petite pastille ronde laiton (Info_Line_Divider, déjà dans le skin) sauf pour la date/année qui ouvre la ligne ;
     quatre petits includes Info_Line_Caption_Div_<teinte> choisissent « pastille » ou « rien » (le nom de l'include est composé avec le paramètre tint).
  b) InfoLine_Content : l'ordre devient [valeurs texte] pastille [pastille résolution, HDR, 5.1, codec] [étoiles] au lieu de [pastilles][étoiles][valeurs].
 Includes_InfoLine.xml (généré par le skin, mêmes blocs déplacés) : Info_Line_Labels : l'ordre devient date/année, DURÉE, classification (au lieu de classification puis durée).
 Réglages associés (reglages-skin-v3.sh) : InfoLine.movie.EnableYear et InfoLine.tvshow.EnableYear (année au lieu de la date complète), InfoLine.movie.DisableDuration retiré.
Marqueurs V3-LIGNE-* ; idempotent ; retour à l'octet près (l'original est conservé en base64 dans le commentaire).
usage : patch-v3-ligne-info.py appliquer|retour|verifier DOSSIER_1080i"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v3lib import Region, Rempl, Perso, Ancre, entre, unique, lancer

# -- a) Info_Line_Caption ------------------------------------------------------------------------------------------
def loc_caption(t):
    h = unique(t, '<include name="Info_Line_Caption">')
    i = t.index('<definition>', h) + len('<definition>')
    return i, t.index('</definition>', i)

CAPTION_V3 = '''
            <include content="Info_Line_Caption_Div_$PARAM[tint]">
                <param name="visible">$PARAM[visible]</param>
            </include>
            <control type="label">
                <label>$PARAM[label]</label>
                <height>80</height>
                <width>auto</width>
                <aligny>center</aligny>
                <font>font_main</font>
                <textcolor>$PARAM[colordiffuse]_90</textcolor>
                <visible>$PARAM[visible]</visible>
            </control>
        '''

DIVS = ('''    <!-- V3-LIGNE-DIV:debut : pastille ronde avant la valeur (sauf la date/année qui ouvre la ligne) -->
    <include name="Info_Line_Caption_Div_date">
        <definition>
            <control type="group">
                <visible>false</visible>
            </control>
        </definition>
    </include>
''' + ''.join('''    <include name="Info_Line_Caption_Div_%s">
        <definition>
            <include content="Info_Line_Divider">
                <param name="visible">$PARAM[visible]</param>
            </include>
        </definition>
    </include>
''' % n for n in ('rating', 'runtime', 'provider')) + '''    <!-- V3-LIGNE-DIV:fin -->

''')


def app_div(t):
    i = unique(t, '    <include name="Info_Line_Label">')
    return t[:i] + DIVS + t[i:]


def ret_div(t): return t.replace(DIVS, '')

# -- b) ordre dans InfoLine_Content --------------------------------------------------------------------------------
def loc_ordre(t):
    h = unique(t, '<include name="InfoLine_Content">')
    i = t.index('                    <!-- Info Pill -->', h)
    j = t.index('                    <include content="Info_Line_Tags"', i)
    return i, j


DIV_PASTILLE = '''                    <include content="Info_Line_Divider">
                        <param name="visible">[!String.IsEmpty($PARAM[source].VideoResolution) | !String.IsEmpty($PARAM[source].AudioChannels) | !String.IsEmpty($PARAM[source].AudioCodec)] + [!String.IsEmpty($PARAM[source].Year) | !String.IsEmpty($PARAM[source].Duration)]</param>
                    </include>
'''


def nouvel_ordre(orig):
    k = orig.index('                    <include content="Info_Line_Labels" condition="Skin.String(InfoTags.Style,Text)">')
    pastilles, valeurs = orig[:k], orig[k:]
    return valeurs + DIV_PASTILLE + pastilles

# -- c) ordre année, durée, classification dans Includes_InfoLine.xml -----------------------------------------------
def blocs_labels(t):
    h = unique(t, '<include name="Info_Line_Labels">')
    fin = t.index('        </definition>', h)
    pos = [m.start() for m in re.finditer(r'(?m)^            <include content=', t[h:fin])]
    pos = [h + p for p in pos] + [fin]
    return [(pos[n], pos[n + 1]) for n in range(len(pos) - 1)]


def loc_labels(t):
    b = blocs_labels(t)
    if len(b) != 6 or 'Info_Line_Caption_MPAA' not in t[b[2][0]:b[2][1]] or 'InfoLine_Duration' not in t[b[4][0]:b[4][1]]:
        raise Ancre('Info_Line_Labels : structure inattendue (%d blocs)' % len(b))
    return b[2][0], b[5][0]


def ordre_labels(orig):
    # orig = MPAA (2 blocs) + durée ; neuf = durée + MPAA
    k = orig.index('            <include content="InfoLine_Duration">')
    return orig[k:] + orig[:k]


FICHIERS = {
    'Includes_Info.xml': [
        Region('Info_Line_Caption', loc_caption, CAPTION_V3, 'V3-LIGNE-A'),
        Perso('Info_Line_Caption_Div', app_div, ret_div, lambda t: DIVS in t),
        Region('ordre InfoLine_Content', loc_ordre, nouvel_ordre, 'V3-LIGNE-B'),
    ],
    'Includes_InfoLine.xml': [
        Region('ordre Info_Line_Labels', loc_labels, ordre_labels, 'V3-LIGNE-C'),
    ],
}

if __name__ == '__main__':
    lancer(FICHIERS)
