#!/usr/bin/env python3
"""OSD-SUIVANT (22/12/2026, box-episodes-20261222) : bouton ⏭ de l'OSD d'Arctic Fuse 3 pendant un ÉPISODE = « Épisode suivant »
(RunScript(service.reperes.saut,suivant) : élément suivant de la liste de lecture, sinon épisode suivant de la médiathèque, sinon message).
Avant : avec des chapitres (la plupart des remux), le bouton sautait au chapitre suivant et n'allait à l'épisode suivant qu'au dernier
chapitre ; sans liste de lecture, il ne lançait l'épisode suivant qu'à moins de 10 min de la fin, par Stop puis PlayMedia (retour au
menu, double changement de mode de l'écran). Films et autres vidéos : inchangé (variable Action_OSD_SkipNext de 1080i/Includes_Actions.xml).
Patch à marqueurs, idempotent ; retour = octet pour octet.
usage : patch-osd-suivant.py appliquer|retour|verifier Includes_Actions.xml   (copie locale du fichier de la box)"""
import sys, xml.dom.minidom
ANCRE = '    <variable name="Action_OSD_SkipNext">\n'
AJOUT = ('        <!-- OSD-SUIVANT:debut -->\n'
         '        <value condition="VideoPlayer.Content(episodes) + System.HasAddon(service.reperes.saut)">RunScript(service.reperes.saut,suivant)</value>\n'
         '        <!-- OSD-SUIVANT:fin -->\n')
if len(sys.argv) != 3 or sys.argv[1] not in ("appliquer", "retour", "verifier"):
    sys.exit(__doc__)
mode, f = sys.argv[1], sys.argv[2]
s = open(f, encoding="utf-8").read()
if mode == "verifier":
    print("present" if ANCRE + AJOUT in s else "absent"); sys.exit(0)
if mode == "appliquer" and AJOUT not in s:
    assert s.count(ANCRE) == 1, "variable Action_OSD_SkipNext introuvable : rien fait"
    s = s.replace(ANCRE, ANCRE + AJOUT)
elif mode == "retour":
    s = s.replace(AJOUT, "")
xml.dom.minidom.parseString(s.encode("utf-8"))
open(f, "w", encoding="utf-8").write(s)
print(mode, "OK")
