#!/usr/bin/env python3
"""V2-09 / B2-04 (registre box n° 23) : le bouton « Bande-annonce » de la fiche AF3 n'apparaît que s'il peut jouer quelque chose.

Constat : la visibilité d'AF3 (include DialogInfo_VideoButtons_Trailer, 1080i/Includes_DialogInfo.xml) accepte toute fiche TMDb
($EXP[Exp_Trailer_HasTMDbHelper]) et tout lien de bande-annonce, y compris plugin.video.youtube (désactivé sur la box) et
plugin.video.tubed (absent). Or l'action (shortcuts/builtins/skinvariables-playtrailer.json) ne joue que la bande-annonce de la fiche
(base_trailer, sinon Trailer) ou IMDb Trailers : sur 101 films à lien YouTube et sur les fiches TMDb sans lien, le bouton est mort.
Nouvelle condition : bande-annonce de la fiche présente ET jouable (YouTube / Tubed seulement si l'add-on est actif), ou IMDb
Trailers actif avec un identifiant IMDb (expression d'AF3 inchangée). La fenêtre 1123 (Custom_1123) n'est pas touchée.

Patch à marqueurs V2-09-BA (remplacement d'une ligne), idempotent ; « retour » remet la ligne d'AF3 à l'octet près.
usage : patch-bouton-ba.py appliquer|retour|verifier Includes_DialogInfo.xml   (copie locale du fichier de la box)"""
import sys, xml.dom.minidom
IND = '            '
ORIG = (IND + '<visible>!String.IsEmpty(Window(Home).Property(TMDbHelper.ListItem.base_trailer)) | '
        '!String.IsEmpty(Window(Home).Property(TMDbHelper.ListItem.Trailer)) | $EXP[Exp_Trailer_HasIMDb] | '
        '$EXP[Exp_Trailer_HasTMDbHelper]</visible>\n')
BT = 'Window(Home).Property(TMDbHelper.ListItem.base_trailer)'
T = 'Window(Home).Property(TMDbHelper.ListItem.Trailer)'


def jouable(x):
    return ('[System.AddonIsEnabled(plugin.video.youtube) | !String.Contains(%s,plugin.video.youtube)] + '
            '[System.AddonIsEnabled(plugin.video.tubed) | !String.Contains(%s,plugin.video.tubed)]' % (x, x))


D, F = '<!-- V2-09-BA:debut -->', '<!-- V2-09-BA:fin -->'
NOUV = (IND + D + '<visible>[!String.IsEmpty(%s) + %s] | [String.IsEmpty(%s) + !String.IsEmpty(%s) + %s] | '
        '$EXP[Exp_Trailer_HasIMDb]</visible>' % (BT, jouable(BT), BT, T, jouable(T)) + F + '\n')
mode, f = sys.argv[1], sys.argv[2]
if mode not in ('appliquer', 'retour', 'verifier'):
    sys.exit('mode inconnu : ' + mode)
s = open(f, encoding='utf-8').read()
if mode == 'verifier':
    print(('present' if NOUV in s else 'perime') if D in s else 'absent'); sys.exit(0)
if D in s:                                   # retire toute version posée : la ligne marquée redevient la ligne d'AF3
    i = s.rfind('\n', 0, s.index(D)) + 1; j = s.index('\n', s.index(F)) + 1
    s = s[:i] + ORIG + s[j:]
if mode == 'appliquer':
    if s.count(ORIG) != 1:
        sys.exit('ancre introuvable (ligne visible du bouton Bande-annonce modifiée par une mise à jour d AF3 ?) : rien fait')
    s = s.replace(ORIG, NOUV)
open(f, 'w', encoding='utf-8').write(s)
xml.dom.minidom.parse(f); print(mode, 'OK (XML bien formé)')
