#!/usr/bin/env python3
"""Design 22/12/2026 : la ligne technique de la fiche (Includes_DialogInfo.xml : rond « Codecs » de la fiche et propriété Data06.Label2 du panneau
d'infos de lecture) affichait les valeurs BRUTES de Kodi (« hevc • 4K • 1.78 • dtshd_ma • 7.1 »). Remplacées par trois variables du skin
(DESIGNFR_VideoCodec, DESIGNFR_Aspect, DESIGNFR_AudioCodec) : « HEVC • 4K • 16:9 • DTS-HD MA • 7.1 ». Les valeurs inconnues retombent sur la valeur
brute (majuscules pour le codec). Marqueur DESIGN-FR:ligne-tech, idempotent ; « retour » rend le fichier d'origine à l'octet près.
usage : patch-ligne-tech.py appliquer|retour|verifier Includes_DialogInfo.xml   (copie locale du fichier de la box)"""
import sys, xml.dom.minidom
VIDEO = '$INFO[ListItem.VideoCodec]$VAR[Label_ListItem_VideoQuality, • ,]$INFO[ListItem.HdrType, • ,]$INFO[ListItem.VideoAspect, • ,]$INFO[ListItem.AudioCodec, • ,]'
VIDEO_P = '$VAR[DESIGNFR_VideoCodec]$VAR[Label_ListItem_VideoQuality, • ,]$INFO[ListItem.HdrType, • ,]$VAR[DESIGNFR_Aspect, • ,]$VAR[DESIGNFR_AudioCodec, • ,]'
VIDEO2 = '$INFO[ListItem.VideoCodec]$VAR[Label_ListItem_VideoQuality, • ,]$INFO[ListItem.VideoAspect, • ,]$INFO[ListItem.AudioCodec, • ,]'
VIDEO2_P = '$VAR[DESIGNFR_VideoCodec]$VAR[Label_ListItem_VideoQuality, • ,]$VAR[DESIGNFR_Aspect, • ,]$VAR[DESIGNFR_AudioCodec, • ,]'
BLOC = '''    <!-- DESIGN-FR:ligne-tech (debut) -->
    <variable name="DESIGNFR_VideoCodec">
        <value condition="String.IsEqual(ListItem.VideoCodec,hevc)">HEVC</value>
        <value condition="String.IsEqual(ListItem.VideoCodec,h264) | String.IsEqual(ListItem.VideoCodec,avc1)">H.264</value>
        <value condition="String.IsEqual(ListItem.VideoCodec,av1)">AV1</value>
        <value condition="String.IsEqual(ListItem.VideoCodec,vc1)">VC-1</value>
        <value condition="String.IsEqual(ListItem.VideoCodec,mpeg2video)">MPEG-2</value>
        <value condition="String.IsEqual(ListItem.VideoCodec,mpeg4)">MPEG-4</value>
        <value condition="String.IsEqual(ListItem.VideoCodec,vp9)">VP9</value>
        <value>[UPPERCASE]$INFO[ListItem.VideoCodec][/UPPERCASE]</value>
    </variable>
    <variable name="DESIGNFR_Aspect">
        <value condition="String.IsEqual(ListItem.VideoAspect,1.78)">16:9</value>
        <value condition="String.IsEqual(ListItem.VideoAspect,1.33)">4:3</value>
        <value condition="String.IsEqual(ListItem.VideoAspect,2.35) | String.IsEqual(ListItem.VideoAspect,2.39) | String.IsEqual(ListItem.VideoAspect,2.40)">2,39:1</value>
        <value condition="!String.IsEmpty(ListItem.VideoAspect)">$INFO[ListItem.VideoAspect,,:1]</value>
    </variable>
    <variable name="DESIGNFR_AudioCodec">
        <value condition="String.IsEqual(ListItem.AudioCodec,dtshd_ma)">DTS-HD MA</value>
        <value condition="String.IsEqual(ListItem.AudioCodec,dtshd_hra)">DTS-HD HRA</value>
        <value condition="String.IsEqual(ListItem.AudioCodec,dts)">DTS</value>
        <value condition="String.IsEqual(ListItem.AudioCodec,truehd)">Dolby TrueHD</value>
        <value condition="String.IsEqual(ListItem.AudioCodec,eac3)">Dolby Digital+</value>
        <value condition="String.IsEqual(ListItem.AudioCodec,ac3)">Dolby Digital</value>
        <value condition="String.IsEqual(ListItem.AudioCodec,aac)">AAC</value>
        <value condition="String.IsEqual(ListItem.AudioCodec,flac)">FLAC</value>
        <value condition="String.IsEqual(ListItem.AudioCodec,opus)">Opus</value>
        <value condition="String.IsEqual(ListItem.AudioCodec,mp3)">MP3</value>
        <value>[UPPERCASE]$INFO[ListItem.AudioCodec][/UPPERCASE]</value>
    </variable>
    <!-- DESIGN-FR:ligne-tech (fin) -->
'''
mode, f = sys.argv[1], sys.argv[2]
s = open(f, encoding='utf-8').read()
pose = 'DESIGN-FR:ligne-tech (debut)' in s
if mode == 'verifier':
    print('present' if pose and VIDEO_P in s and VIDEO2_P in s else 'absent'); sys.exit(0)
if mode == 'retour':
    if pose:
        a = s.index(BLOC[:BLOC.index('\n') + 1]); s = s[:a] + s[a + len(BLOC):]
    s = s.replace(VIDEO_P, VIDEO).replace(VIDEO2_P, VIDEO2)
elif mode == 'appliquer':
    if not pose:
        if s.count(VIDEO) != 1 or s.count(VIDEO2) != 1 or s.count('</includes>') != 1:
            sys.exit('ancres introuvables ou multiples (%d, %d, %d) : rien fait' % (s.count(VIDEO), s.count(VIDEO2), s.count('</includes>')))
        s = s.replace(VIDEO, VIDEO_P).replace(VIDEO2, VIDEO2_P).replace('</includes>', BLOC + '</includes>')
else: sys.exit('mode inconnu')
open(f, 'w', encoding='utf-8').write(s); xml.dom.minidom.parse(f); print(mode, 'OK (XML bien formé)')
