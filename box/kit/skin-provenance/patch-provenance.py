#!/usr/bin/env python3
"""Finitions 19/12/2026 (lot 2, demande jmorin) : pastille de PROVENANCE sur les affiches et dans la fiche d'Arctic Fuse 3.
  22/12 : libellés « Streaming » / « Disque » / « Mixte » (plus A/H), pastille en HAUT à gauche de l'affiche (jamais sur le titre incrusté), couleurs laiton foncé / ardoise.
  (avant : A (orange) = lu en streaming depuis AllDebrid (lien vers le montage debrid) ; H (ardoise) = fichier sur disque (WD, Trident, USB) ; A·H = série mixte).
Source : étiquettes Kodi src-a / src-h (scripts/kodi-etiquettes-qualite.py, V3-03), ou ListItem.Property(Provenance) posée par les rangées maison.
Conditions sans $INFO ni « + » dans un argument (Kodi 21). Patch à marqueurs PROVENANCE:, idempotent.
usage : patch-provenance.py appliquer|retour|verifier LAYOUTS.xml FICHE.xml   (copies locales des fichiers de la box)"""
import sys, xml.dom.minidom
D1, D2 = '<!-- PROVENANCE:debut -->', '<!-- PROVENANCE:fin -->'
I1, I2 = '<!-- PROVENANCE-APPEL:debut -->', '<!-- PROVENANCE-APPEL:fin -->'
F1, F2 = '<!-- PROVENANCE-FICHE:debut -->', '<!-- PROVENANCE-FICHE:fin -->'
A = '[String.Contains(ListItem.Tag,src-a) | String.IsEqual(ListItem.Property(Provenance),A)]'
H = '[String.Contains(ListItem.Tag,src-h) | String.IsEqual(ListItem.Property(Provenance),H)]'
# Kodi 21 ne résout pas $INFO imbriqué dans un nom de propriété : le service mes.suggestions recopie la taille du titre de la fiche ouverte
T_M = T_T = '$INFO[Window(Home).Property(Fichier.Courant.Taille), · ,]'   # préfixe « · » seulement si la taille est connue (séries : vide, plus de « · » orphelin, design 20/12)
FILM, SERIE = 'String.IsEqual(ListItem.DBType,movie)', 'String.IsEqual(ListItem.DBType,tvshow)'
# lot 6 : la taille du fichier (service mes.suggestions, /api/fichiers) suit le libellé de provenance dans la fiche
DETAIL = '    <variable name="ProvenanceDetail">\n' + ''.join('        <value condition="%s">%s</value>\n' % (c, v) for c, v in [
    (A + ' + ' + H + ' + ' + SERIE, 'Streaming et disque' + T_T),
    (A + ' + ' + FILM, 'Streaming' + T_M), (H + ' + ' + FILM, 'Sur disque' + T_M),
    (A + ' + ' + SERIE, 'Streaming' + T_T), (H + ' + ' + SERIE, 'Sur disque' + T_T),
    (A + ' + ' + H, 'Streaming et disque'), (A, 'Streaming'), (H, 'Sur disque')]) + '    </variable>'
DEF = D1 + '''
    <variable name="ProvenanceLabel">
        <value condition="''' + A + ' + ' + H + '''">Mixte</value>
        <value condition="''' + A + '''">Streaming</value>
        <value condition="''' + H + '''">Disque</value>
    </variable>
''' + DETAIL + '''
    <variable name="ProvenanceCouleur">
        <value condition="''' + A + '''">E0A97F2F</value>
        <value condition="''' + H + '''">E0455A64</value>
    </variable>
    <variable name="ProvenanceFond">
        <value condition="''' + A + ' | ' + H + '''">common/box.png</value>
    </variable>
    <include name="Object_ProvenanceBadge">
        <definition>
            <control type="group">
                <left>8</left>
                <top>8</top>
                <width>114</width>
                <height>24</height>
                <control type="image">
                    <texture colordiffuse="$VAR[ProvenanceCouleur]" border="16">$VAR[ProvenanceFond]</texture>
                </control>
                <control type="label">
                    <font>font_hint_bold</font>
                    <textcolor>FFFFFFFF</textcolor>
                    <align>center</align>
                    <aligny>center</aligny>
                    <label>$VAR[ProvenanceLabel]</label>
                </control>
            </control>
        </definition>
    </include>
    ''' + D2 + '\n    '
APPEL = '\n                    ' + I1 + '<include content="Object_ProvenanceBadge" />' + I2
FICHE = '\n        ' + F1 + '''
        <control type="group">
            <right>740</right>   <!-- 22/12 : même famille que les pastilles d'affiche (laiton/gris), libellé court « Streaming · 56,3 Go », centrée (440 px) -->
            <top>34</top>
            <width>440</width>
            <height>36</height>
            <control type="image">
                <texture colordiffuse="$VAR[ProvenanceCouleur]" border="20">$VAR[ProvenanceFond]</texture>
            </control>
            <control type="label">
                <left>16</left>
                <right>16</right>
                <font>font_small_bold</font>
                <textcolor>FFFFFFFF</textcolor>
                <align>center</align>
                <aligny>center</aligny>
                <label>$VAR[ProvenanceDetail]</label>
            </control>
        </control>
        ''' + F2


def retirer(s, a, b, apres=False):
    """Retire le bloc a…b et l'espacement inséré avec lui (avant le bloc, ou après pour la définition)."""
    while a in s:
        i = s.index(a); j = s.index(b, i) + len(b)
        if apres:
            while j < len(s) and s[j] in ' \n' and s[j:j + 1] != '<':
                j += 1
                if s[j - 1] == '\n' and not s[j:].startswith(' '):
                    break
            k = s.rfind('\n', 0, j)
            j = k + 1 if False else j
        else:
            k = i
            while k > 0 and s[k - 1] == ' ':
                k -= 1
            if k > 0 and s[k - 1] == '\n':
                k -= 1
            i = k
        s = s[:i] + s[j:]
    return s


def ancre(s, nom):
    debut = s.index('<include name="%s">' % nom)
    fin = s.index('</include>', s.index('</definition>', debut))
    a = s.index('<include content="Object_SelectBox" condition="$PARAM[selected]">', debut)
    assert a < fin, 'ancre hors de ' + nom
    return s.rfind('\n', 0, a)


mode, fl, fd = sys.argv[1], sys.argv[2], sys.argv[3]
s, d = open(fl, encoding='utf-8').read(), open(fd, encoding='utf-8').read()
if mode == 'verifier':
    print('affiches', 'present' if D1 in s else 'absent', '| fiche', 'present' if F1 in d else 'absent'); sys.exit(0)
s = retirer(retirer(s, D1, D2, apres=True), I1, I2); d = retirer(d, F1, F2)
if mode == 'appliquer':
    for nom in ('Layout_Landscape', 'Layout_Poster'):
        l = ancre(s, nom); s = s[:l] + APPEL + s[l:]
    i = s.index('<include name="Layout_Poster">'); s = s[:i] + DEF + s[i:]
    i = d.index('<controls>') + len('<controls>'); d = d[:i] + FICHE + d[i:]
open(fl, 'w', encoding='utf-8').write(s); open(fd, 'w', encoding='utf-8').write(d)
xml.dom.minidom.parse(fl); xml.dom.minidom.parse(fd); print(mode, 'OK (XML bien formés)')
