#!/usr/bin/env python3
"""UIUX-11 / V2-10 / B3-09 (registre box n° 12) : focus de repli dans la fenêtre vidéo 10025 (MyVideoNav.xml d'Arctic Fuse 3).

Constat (CONSTAT-V0-04 § 3) : « Control 50x/52x in window 10025 has been asked to focus, but it can't » au retour d'une lecture
ou quand la liste est encore vide au chargement. AF3 pose déjà AlarmClock(refocus_window,SetFocus(500),00:00) au chargement
(Action_Media_Onload) : ce rappel immédiat échoue si la liste se remplit après (répertoire de plugin, retour de lecture).
Patch : un second rappel 2 s plus tard, SEULEMENT au retour du lecteur plein écran (Window.Previous(12005)) ou si la liste est
vide / en cours de remplissage au chargement. SetFocus(500) vise la vue courante : Kodi redirige vers la vue active (501, 521…)
quand l'identifiant demandé est une des vues de la fenêtre (View_MediaWindows_ID) ; si le focus est déjà dans la vue, rien ne bouge.
Version 2 (19/12/2026, lot skin-patchs) : la version 1 préparée (ba4b7c8) testait Container(500) et SetFocus(500) tout de suite,
inopérant quand la vue active n'est pas 500 (9 échecs sur 17 concernaient 501) ou quand la liste n'est pas encore remplie.

Patch à marqueurs FOCUS-RETOUR, idempotent ; « retour » retire le bloc (quelle que soit sa version) et rend le fichier d'origine
à l'octet près. usage : patch-focus.py appliquer|retour|verifier MyVideoNav.xml   (copie locale du fichier de la box)"""
import sys, xml.dom.minidom
D, F = '    <!-- FOCUS-RETOUR:debut -->\n', '    <!-- FOCUS-RETOUR:fin -->\n'
VAL = ('    <onload condition="Window.Previous(12005) | Integer.IsEqual(Container.NumItems,0) | Container.IsUpdating">'
       'AlarmClock(focusretour_10025,SetFocus(500),00:02,silent)</onload>\n')
ANCRE = '    <defaultcontrol always="true">500</defaultcontrol>\n'
mode, f = sys.argv[1], sys.argv[2]
if mode not in ('appliquer', 'retour', 'verifier'):
    sys.exit('mode inconnu : ' + mode)
s = open(f, encoding='utf-8').read()
if mode == 'verifier':
    print(('present' if VAL in s else 'perime (version 1 : rejouer appliquer)') if D in s else 'absent'); sys.exit(0)
if D in s:
    i = s.index(D); j = s.index(F) + len(F); s = s[:i] + s[j:]
if mode == 'appliquer':
    if s.count(ANCRE) != 1:
        sys.exit('ancre introuvable : rien fait')
    s = s.replace(ANCRE, ANCRE + D + VAL + F)
open(f, 'w', encoding='utf-8').write(s)
xml.dom.minidom.parse(f); print(mode, 'OK (XML bien formé)')
