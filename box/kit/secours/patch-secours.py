#!/usr/bin/env python3
"""MODE SECOURS (PC éteint, 20/12/2026) : détourne le bouton « Lecture » de la fiche Arctic Fuse 3 vers plugin.video.stream.alldebrid
QUAND le PC est injoignable (Window(Home).Property(secours.actif)=1, tenue par le service de l'add-on : test TCP 445/8481 mis en cache 45 s),
pour un film ou un épisode de la bibliothèque. Variable Action_DialogInfo_PlayMedia de 1080i/Includes_Actions.xml (comme SEANCE-DEPART).
PC allumé : propriété vide, condition fausse, comportement d'origine (aucun changement). Pas d'interception de Player.OnPlay.
Le bloc est placé AVANT le bloc SEANCE-DEPART (la séance a besoin du PC : PC éteint, le secours passe en premier) ; si SEANCE-DEPART est rejoué
après coup (il insère juste sous l'ancre), `appliquer` remet le bloc SECOURS en tête. Patch à marqueurs, idempotent, retour octet pour octet.
usage : patch-secours.py appliquer|retour|verifier Includes_Actions.xml   (verifier : « present », « present-mal-place » ou « absent »)"""
import sys, xml.dom.minidom
D = '        <!-- SECOURS:debut -->\n'
F = '        <!-- SECOURS:fin -->\n'
VAL = ('        <value condition="String.IsEqual(Window(Home).Property(secours.actif),1) + [String.IsEqual(ListItem.DBType,movie) | String.IsEqual(ListItem.DBType,episode)] + '
       '!String.IsEmpty(ListItem.DBID)">'
       'RunPlugin(plugin://plugin.video.stream.alldebrid/?action=secours_fiche&amp;dbtype=$INFO[ListItem.DBType]&amp;dbid=$INFO[ListItem.DBID])</value>\n')
ANCRE = '    <variable name="Action_DialogInfo_PlayMedia">\n'
mode, f = sys.argv[1], sys.argv[2]
s = open(f, encoding='utf-8').read()
if mode == 'verifier':
    if D not in s:
        print('absent')
    else:
        i = s.find('SEANCE-DEPART:debut')
        print('present' if i < 0 or s.index(D) < i else 'present-mal-place')
    sys.exit(0)
if D in s:
    i = s.index(D); j = s.index(F) + len(F); s = s[:i] + s[j:]
if mode == 'appliquer':
    if s.count(ANCRE) != 1:
        sys.exit('ancre introuvable : rien fait')
    s = s.replace(ANCRE, ANCRE + D + VAL + F)
open(f, 'w', encoding='utf-8').write(s)
xml.dom.minidom.parse(f); print(mode, 'OK (XML bien formé)')
