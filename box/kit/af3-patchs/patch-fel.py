#!/usr/bin/env python3
"""V2-06 (registre box n° 22) : pastille « FEL » dans la ligne qualité d'Arctic Fuse 3 (1080i/Includes_InfoLine.xml, include
InfoLine_Badges), juste après la pastille HDR / Dolby Vision, pour les FILMS portant l'étiquette Kodi « dv-fel » (Dolby Vision
profil 7 FEL lu dans le fichier : scripts/kodi-etiquettes-qualite.py, V3-03).

- Affichée seulement si la pastille HDR est activée dans le skin (InfoTags.EnableHDR, réglage « Ligne d'info ») : elle la complète.
- Pastille texte (Info_Line_Pill_Text d'AF3), quel que soit le style de la ligne (drapeaux ou texte) : aucune image à fournir.
- Jamais dans l'OSD du lecteur (include conditionnel « ![$PARAM[player]] ») : VideoPlayer n'a pas d'étiquettes, aucune info inconnue
  n'est donc analysée par Kodi.

Patch à marqueurs V2-06-FEL, idempotent ; « retour » rend le fichier d'origine à l'octet près.
usage : patch-fel.py appliquer|retour|verifier Includes_InfoLine.xml   (copie locale du fichier de la box)"""
import sys, xml.dom.minidom
D = '            <!-- V2-06-FEL:debut -->\n'
F = '            <!-- V2-06-FEL:fin -->\n'
BLOC = (D +
        '            <include content="Info_Line_Pill_Text" condition="![$PARAM[player]]">\n'
        '                <param name="visible">String.IsEqual($PARAM[dbtype],movie) + Skin.HasSetting(InfoTags.EnableHDR) + '
        'String.Contains($PARAM[source].Tag,dv-fel)</param>\n'
        '                <param name="colordiffuse">$PARAM[colordiffuse]</param>\n'
        '                <param name="font">$PARAM[font]</param>\n'
        '                <param name="label">FEL</param>\n'
        '            </include>\n' + F)
PILL = '<param name="pill">Info_Line_VideoQuality_HDRType</param>'
mode, f = sys.argv[1], sys.argv[2]
if mode not in ('appliquer', 'retour', 'verifier'):
    sys.exit('mode inconnu : ' + mode)
s = open(f, encoding='utf-8').read()
if mode == 'verifier':
    print(('present' if BLOC in s else 'perime') if D in s else 'absent'); sys.exit(0)
if D in s:
    i = s.index(D); j = s.index(F) + len(F); s = s[:i] + s[j:]
if mode == 'appliquer':
    if s.count(PILL) != 1 or s.count('<include name="InfoLine_Badges">') != 1:
        sys.exit('ancre introuvable : rien fait')
    p = s.index(PILL)
    fin = s.index('</include>\n', p) + len('</include>\n')       # fin de l'include Info_Line_Badge de la pastille HDR
    if not (s.index('<include name="InfoLine_Badges">') < p) or s.count('<include', p, fin) != 0:
        sys.exit('ancre inattendue : rien fait')
    s = s[:fin] + BLOC + s[fin:]
open(f, 'w', encoding='utf-8').write(s)
xml.dom.minidom.parse(f); print(mode, 'OK (XML bien formé)')
