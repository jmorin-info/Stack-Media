#!/usr/bin/env python3
"""Séance de la semaine AUTOMATIQUE au départ d'un film (agent box, 19/12/2026, consigne de jmorin via l'orchestrateur).
Le bouton « Lecture » de la fiche AF3 (variable Action_DialogInfo_PlayMedia de 1080i/Includes_Actions.xml) appelle
RunPlugin(plugin://service.seance.cinema/?action=film&movieid=…) QUAND la séance est due (Window(Home).Property(seance.due)=1, tenue par le
service), pour un film de la bibliothèque sans point de reprise ; sinon l'action d'origine (TMDb Helper playmedia). Le film ne commence donc
jamais avant la séance (pas d'interception de Player.OnPlay). Conditions sans $INFO ni « + » dans un argument. Patch à marqueur, idempotent.
usage : patch-lecture.py appliquer|retour|verifier Includes_Actions.xml"""
import sys, xml.dom.minidom
D = '        <!-- SEANCE-DEPART:debut -->\n'
F = '        <!-- SEANCE-DEPART:fin -->\n'
VAL = ('        <value condition="String.IsEqual(Window(Home).Property(seance.due),1) + String.IsEqual(ListItem.DBType,movie) + '
       '!String.IsEmpty(ListItem.DBID) + !ListItem.IsResumable">'
       'RunPlugin(plugin://service.seance.cinema/?action=film&amp;movieid=$INFO[ListItem.DBID])</value>\n')
VAL_EP = ('        <value condition="String.IsEqual(Window(Home).Property(seance.due.serie),1) + String.IsEqual(ListItem.DBType,episode) + '
          '!String.IsEmpty(ListItem.DBID) + !ListItem.IsResumable">'
          'RunPlugin(plugin://service.seance.cinema/?action=episode&amp;episodeid=$INFO[ListItem.DBID])</value>\n')
ANCRE = '    <variable name="Action_DialogInfo_PlayMedia">\n'
mode, f = sys.argv[1], sys.argv[2]
s = open(f, encoding='utf-8').read()
if mode == 'verifier':
    print('present' if D in s and 'seance.due.serie' in s else 'absent'); sys.exit(0)
if D in s:
    i = s.index(D); j = s.index(F) + len(F); s = s[:i] + s[j:]
if mode == 'appliquer':
    if s.count(ANCRE) != 1:
        sys.exit('ancre introuvable : rien fait')
    s = s.replace(ANCRE, ANCRE + D + VAL + VAL_EP + F)
open(f, 'w', encoding='utf-8').write(s)
xml.dom.minidom.parse(f); print(mode, 'OK (XML bien formé)')
