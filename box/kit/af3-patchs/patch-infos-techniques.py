#!/usr/bin/env python3
"""Ligne « Infos techniques » dans le panneau Vidéo de l'OSD de lecture d'Arctic Fuse 3 (fenêtre 1148, Custom_1148_OSD_VideoStreams.xml).
Dans l'OSD, le bouton Vidéo (6008) ouvre ce panneau ; Haut mène à la liste (Vitesse de lecture, Résolution/codec) : on y ajoute une 3e ligne,
icône gauge-high, dont le clic lance RunScript(script.infos.techniques) (add-on maison, panneau lisible à 3 m).
Ajouter un 9e bouton à la rangée de l'OSD n'est pas possible proprement : chaque panneau (1145 à 1149) redessine toute la rangée avec des
« faux boutons » alignés sur les 8 vrais (OSD_CustomDialog_GroupList) ; la liste du panneau Vidéo prend des lignes sans toucher à l'alignement.
Patch à marqueurs INFOS-TECH, idempotent ; « retour » rend le fichier d'origine à l'octet près.
usage : patch-infos-techniques.py appliquer|retour|verifier Custom_1148_OSD_VideoStreams.xml   (copie locale du fichier de la box)"""
import sys, xml.dom.minidom
D = '                        <!-- INFOS-TECH:debut -->\n'
F = '                        <!-- INFOS-TECH:fin -->\n'
ANCRE = '                    </content>\n'
BLOC = D + '''                        <item>
                            <label>Infos techniques</label>
                            <label2>Fichier, vidéo, audio, HDMI, réseau, box</label2>
                            <icon>special://skin/extras/icons/gauge-high.png</icon>
                            <onclick>RunScript(script.infos.techniques)</onclick>
                        </item>
''' + F
mode, f = sys.argv[1], sys.argv[2]
if mode not in ('appliquer', 'retour', 'verifier'):
    sys.exit('mode inconnu : ' + mode)
s = open(f, encoding='utf-8').read()
if mode == 'verifier':
    print('present' if BLOC in s else 'absent'); sys.exit(0)
s = s.replace(BLOC, '')
if mode == 'appliquer':
    if s.count(ANCRE) != 1:
        sys.exit('ancre </content> introuvable ou multiple : rien fait')
    s = s.replace(ANCRE, BLOC + ANCRE)
open(f, 'w', encoding='utf-8').write(s)
xml.dom.minidom.parse(f); print(mode, 'OK (XML bien formé)')
