#!/usr/bin/env python3
"""Correctif TMDb Helper « ListEpisodes.get_items() missing 'season' » (constat du 19/12/2026, kodi.log 18:57:34, fenêtre 11140 =
Custom_1140_OSD_Playlist.xml, contrôle 7000) : 1080i/Includes_Paths.xml d'Arctic Fuse 3, variable Path_OSD_Episodes.

Cause : le 3e cas de la variable (repli TMDb Helper, quand l'épisode en cours n'a pas de TvShowDBID ou de saison dans la
bibliothèque) ne teste que VideoPlayer.Content(episodes). Au moment où la lecture démarre ou s'arrête, les infolabels sont vides :
l'URL devient « plugin://plugin.video.themoviedb.helper/?info=episodes&nextpage=false&cacheonly=true&length=1&tmdb_type=tv » sans
tmdb_id, sans titre, SANS SEASON, et TMDb Helper lève TypeError. Patch : ce cas n'est joué que si la saison est connue ET si la série est
identifiable (tmdb_id de TMDb Helper ou titre) ; sinon la variable reste vide (la liste de l'OSD est vide, comme avant l'erreur, sans
exception Python). Les deux premiers cas (liste de lecture, base vidéo) ne changent pas.

Patch à marqueurs OSD-EPISODES, idempotent ; « retour » rend le fichier d'origine à l'octet près.
usage : patch-osd-episodes.py appliquer|retour|verifier Includes_Paths.xml   (copie locale du fichier de la box)"""
import sys, xml.dom.minidom
D = '        <!-- OSD-EPISODES:debut -->\n'
F = '        <!-- OSD-EPISODES:fin -->\n'
ORIG = '        <value condition="VideoPlayer.Content(episodes)">plugin://plugin.video.themoviedb.helper/?info=episodes&amp;nextpage=false'
NEW = ('        <value condition="VideoPlayer.Content(episodes) + !String.IsEmpty(VideoPlayer.Season) + '
       '[!String.IsEmpty(Window(Home).Property(TMDbHelper.Player.TVShow.TMDb_ID)) | !String.IsEmpty(VideoPlayer.TVShowTitle)]">'
       'plugin://plugin.video.themoviedb.helper/?info=episodes&amp;nextpage=false')
mode, f = sys.argv[1], sys.argv[2]
if mode not in ('appliquer', 'retour', 'verifier'):
    sys.exit('mode inconnu : ' + mode)
s = open(f, encoding='utf-8').read()
if mode == 'verifier':
    print('present' if D in s and NEW in s else 'absent'); sys.exit(0)
if D in s:                                   # retour : retire le marqueur et rétablit la ligne d'origine
    s = s.replace(D, '').replace(F, '').replace(NEW, ORIG)
if mode == 'appliquer':
    if s.count(ORIG) != 1:
        sys.exit('ancre introuvable : rien fait')
    s = s.replace(ORIG, D + NEW).replace('</value>\n    </variable>\n\n    <variable name="Path_OSD_Cast">',
                                         '</value>\n' + F + '    </variable>\n\n    <variable name="Path_OSD_Cast">')
    if s.count(F) != 1:
        sys.exit('ancre de fin introuvable : rien fait')
open(f, 'w', encoding='utf-8').write(s)
xml.dom.minidom.parse(f); print(mode, 'OK (XML bien formé)')
