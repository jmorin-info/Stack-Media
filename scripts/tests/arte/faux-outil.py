#!/usr/bin/env python3
"""Faux outil des tests arte-20261224 : remplace « docker run … media-arte » (yt-dlp, ffmpeg). Aucun réseau, aucun Docker.
  faux-outil.py yt-dlp [--travail-hote DOSSIER] ARGS…   -J -> info figée ; téléchargement -> copie de mini.mkv + sous-titres WebVTT
  faux-outil.py ffmpeg [--travail-hote DOSSIER] ARGS…   -> code 0 (ou FAUX_FFMPEG_ERREUR=1 : message d'erreur de décodage)
Variables : FAUX_INFO (fichier JSON rendu par -J), FAUX_COUPURES (nombre de téléchargements à faire échouer d'abord, compteur dans le
dossier de travail), FAUX_TRACE (fichier où chaque appel est noté, pour vérifier les options passées)."""
import json, os, shutil, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
a = sys.argv[1:]
outil = a.pop(0)
travail = None
if a and a[0] == '--travail-hote':
    travail = a[1]
    a = a[2:]
if os.environ.get('FAUX_TRACE'):
    with open(os.environ['FAUX_TRACE'], 'a') as f:
        f.write(json.dumps([outil, travail, a]) + '\n')
if outil == 'curl':                       # arte-mixte : copie d'un fichier débridé -> mini.mkv avec audio français (remux réel)
    sys.stdin.read()                      # configuration (lien) lue sur l'entrée, jamais en argument
    import subprocess
    r = subprocess.run(['mkvmerge', '-q', '-o', a[0], '--language', '1:fr', ICI + '/mini.mkv'], capture_output=True)
    sys.exit(0 if r.returncode in (0, 1) else 22)
if outil == 'ffmpeg':
    if os.environ.get('FAUX_FFMPEG_ERREUR') == '1':
        print('[hevc @ 0x0] Invalid NAL unit size', file=sys.stderr)
        sys.exit(0)
    sys.exit(0)
if '-J' in a:
    print(open(os.environ.get('FAUX_INFO', ICI + '/info-vf.json')).read())
    sys.exit(0)
fmt = a[a.index('-f') + 1]
v, au = fmt.split('+')
compteur = os.path.join(travail, '.coupures')
deja = int(open(compteur).read()) if os.path.exists(compteur) else 0
print('[ArteTV] Extracting URL: ' + a[-1])
print('[download] Destination: /travail/video.f%s.mp4' % v)
for p in (10.0, 50.0):
    print('[download]  %.1f%% of ~ 1.00MiB at 1.00MiB/s ETA 00:01 (frag 1/2)' % p, flush=True)
if deja < int(os.environ.get('FAUX_COUPURES', '0')):
    open(compteur, 'w').write(str(deja + 1))
    open(os.path.join(travail, 'video.f%s.mp4.part' % v), 'w').write('partiel')
    print('ERROR: fragment 2 not found, unable to continue', flush=True)
    sys.exit(1)
if os.environ.get('FAUX_LENT'):
    time.sleep(float(os.environ['FAUX_LENT']))
print('[download] 100% of 1.00MiB')
print('[download] Destination: /travail/video.f%s.mp4' % au)
print('[download] 100% of 0.10MiB')
if '--sub-langs' in a:
    for cle in a[a.index('--sub-langs') + 1].split(','):
        with open(os.path.join(travail, 'video.%s.vtt' % cle), 'w', encoding='utf-8') as f:
            f.write('WEBVTT\n\n1\n00:00:01.000 --> 00:00:03.500 line:90%%\n<c.white>Bonjour</c> &amp; bienvenue (%s)\n\n'
                    '00:00:05.000 --> 00:00:07.000\nDeuxième ligne\n' % cle)
print('[Merger] Merging formats into "/travail/video.mkv"')
shutil.copy(ICI + '/mini.mkv', os.path.join(travail, 'video.mkv'))
for f in os.listdir(travail):
    if f.endswith('.part'):
        os.remove(os.path.join(travail, f))
sys.exit(0)
