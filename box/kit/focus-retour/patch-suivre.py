#!/usr/bin/env python3
"""UIUX-11 / V2-10 / B3-01 (registre box n° 12) : vignette jamais vide dans l'incrustation « À suivre » de l'OSD (fenêtre 1143,
1080i/Custom_1143_OSD_NextOverlay.xml d'Arctic Fuse 3).

Constat : la vignette lit $VAR[Image_OSD_UpNext_Playlist_Landscape] sur la liste cachée 450 (liste de lecture, ou recommandation
TMDb Helper). Quand l'élément suivant n'a ni vignette ni fond (épisode ajouté par un plugin, fiche TMDb sans image), le cadre reste
vide. Patch : une image de repli DESSOUS la vignette d'AF3, pour les ÉPISODES seulement (l'élément suivant est alors de la même
série) : $VAR[Image_OSD_Landscape] d'AF3 (paysage ou fond de la série en cours). La vignette d'AF3, dessinée par-dessus, la cache
dès qu'elle existe. Rien pour les films (la recommandation est un autre film : le fond du film en cours tromperait).

Patch à marqueurs SUIVRE-VIGNETTE, idempotent ; « retour » rend le fichier d'origine à l'octet près.
usage : patch-suivre.py appliquer|retour|verifier Custom_1143_OSD_NextOverlay.xml   (copie locale du fichier de la box)"""
import sys, xml.dom.minidom
D = '                        <!-- SUIVRE-VIGNETTE:debut -->\n'
F = '                        <!-- SUIVRE-VIGNETTE:fin -->\n'
BLOC = (D +
        '                        <control type="image">\n'
        '                            <visible>VideoPlayer.Content(episodes)</visible>\n'
        '                            <texture background="true" diffuse="diffuse/landscape_w410_h231.png">$VAR[Image_OSD_Landscape]</texture>\n'
        '                            <aspectratio scalediffuse="false">scale</aspectratio>\n'
        '                        </control>\n' + F)
CIBLE = '$VAR[Image_OSD_UpNext_Playlist_Landscape]'
mode, f = sys.argv[1], sys.argv[2]
if mode not in ('appliquer', 'retour', 'verifier'):
    sys.exit('mode inconnu : ' + mode)
s = open(f, encoding='utf-8').read()
if mode == 'verifier':
    print(('present' if BLOC in s else 'perime') if D in s else 'absent'); sys.exit(0)
if D in s:
    i = s.index(D); j = s.index(F) + len(F); s = s[:i] + s[j:]
if mode == 'appliquer':
    if s.count(CIBLE) != 1:
        sys.exit('ancre introuvable : rien fait')
    c = s.index(CIBLE)
    k = s.rfind('<control type="image">', 0, c)
    if k < 0 or s.count('<control', k, c) != 1:
        sys.exit('ancre inattendue : rien fait')
    k = s.rfind('\n', 0, k) + 1          # début de la ligne de l'image d'AF3 : le repli est inséré AVANT (donc dessous)
    s = s[:k] + BLOC + s[k:]
open(f, 'w', encoding='utf-8').write(s)
xml.dom.minidom.parse(f); print(mode, 'OK (XML bien formé)')
