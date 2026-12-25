#!/usr/bin/env python3
"""naruto-absolu-20261225 : essais hors ligne des fonctions pures de scripts/qualite/ranger-absolu.py (numéro absolu, règle des animés,
pertes, corbeille). Aucun réseau, aucun fichier de la médiathèque touché."""
import importlib.util, sys
s = importlib.util.spec_from_file_location('ra', '/srv/media-stack/scripts/qualite/ranger-absolu.py')
R = importlib.util.module_from_spec(s); s.loader.exec_module(R)
ok = ko = 0
def v(m, c, i=''):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', m, i)

v('« 362-La décision de Kakashi.mkv » -> 362', R.numero_absolu('362-La décision de Kakashi.mkv') == 362)
v('« 054-Titre.mkv » -> 54', R.numero_absolu('054-Titre.mkv') == 54)
v('« 72 - Titre.mkv » -> 72', R.numero_absolu('72 - Titre.mkv') == 72)
v('« Naruto.Shippuden.E091.MULTi.1080p.x264-Raton.mkv » -> 91', R.numero_absolu('Naruto.Shippuden.E091.MULTi.1080p.x264-Raton.mkv') == 91)
v('« [DragonMax] Olive et Tom - 110.mkv » -> 110', R.numero_absolu('[DragonMax] Olive et Tom - 110.mkv') == 110)
v('SxxEyy jamais pris pour un numéro absolu', R.numero_absolu('Serie.S01E05.MULTi.mkv') is None and R.numero_absolu('Serie - S01E05 (005).mkv') is None)
v('--absolus : plages lues', R.lire_absolus('84,85,89-91,103') == {84, 85, 89, 90, 91, 103} and R.lire_absolus(None) is None)
v('groupe de la version', R.groupe('Naruto.Shippuden.2007.S05.MULTI.VFF.1080p.WEB.AAC.2.0.x264-BMA') == 'BMA' and R.groupe('Olive et Tom - x264 AAC - DragonMax') == 'DragonMax')
v('nom sans numéro en tête : aucune devinette', R.numero_absolu('Naruto.S17E01.mkv') is None and R.numero_absolu('2160p.mkv') is None)
BMA = {'w': 1920, 'h': 1080, 'audio': ['fre', 'jpn'], 'st': [('fre', 1, 'Francais pour la VF'), ('fre', 180, 'Francais pour la VO'), ('eng', 210, '')], 'duree': 1391}
SD = {'w': 720, 'h': 404, 'audio': ['eng'], 'st': [], 'duree': None}
d, mot, g, p = R.decider(BMA, SD, (), 23 * 60)
v('pack BMA contre SDTV anglais : à ranger', d == 'ranger' and not mot, mot)
v('gains : image, japonais, sous-titres français', any('1920x1080' in x for x in g) and 'son japonais ajouté' in g and 'sous-titres français complets ajoutés' in g, g)
v('perte affichée (son anglais), non bloquante', p == ['son eng'], p)
v('sous-titre « VF » d\'une réplique seul : pas complet', not R.fr_complets({'st': [('fre', 1, 'Francais pour la VF')]}))
sans_jpn = dict(BMA, audio=['fre'])
v('sans piste japonaise : refus', R.decider(sans_jpn, SD)[0] == 'refus')
sans_st = dict(BMA, st=[('fre', 1, 'forcés')])
v('sans sous-titres français complets : refus', R.decider(sans_st, SD)[0] == 'refus')
v('image plus petite que l\'actuelle : refus', R.decider(dict(BMA, w=1280, h=720), dict(SD, w=1920, h=1080, audio=['jpn'])) [0] == 'refus')
v('perte du japonais actuel : refus', R.decider(dict(BMA, audio=['fre', 'jpn']), dict(SD, audio=['jpn', 'ger']))[0] == 'ranger'
  and R.decider(dict(BMA, audio=['fre']), dict(SD, audio=['jpn']))[0] == 'refus')
v('durée sans rapport (film dans le pack) : refus', R.decider(dict(BMA, duree=5400), SD, (), 23 * 60)[0] == 'refus')
v('sous-titres français externes actuels comptés', R.fr_complets(SD, ['x.fr.srt']) and not R.fr_complets(SD, ['x.fr.forced.srt']))
v('fichier du pack illisible : refus', R.decider({'erreur': 'x'}, SD)[0] == 'refus')
v('corbeille Sonarr : <corbeille>/<dossier série>/<saison>/<fichier>',
  R.corbeille_de('/data/trident/series/Naruto/Season 17/a.mp4', '/data/trident/series/Naruto') == '/srv/media/library/.corbeille/sonarr/Naruto/Season 17/a.mp4')
v('chemins conteneur -> hôte', R.hote('/data/trident/series/N/a.mkv') == '/srv/media/trident/Séries/N/a.mkv'
  and R.hote('/mnt/debrid/alldebrid/__all__/P/a.mkv') == '/srv/media/debrid/alldebrid/__all__/P/a.mkv')
# image-origine-20261225 : contrôle de l'image AVANT de ranger (format d'origine, bandes, étirement, cadrage)
import os, json, tempfile
sys.path.insert(0, '/srv/media-stack/scripts/qualite')
import image_origine as IO
REG = [{'sonarr_id': 91, 'plages': [{'de': 1, 'a': 53, 'format': '4:3'}, {'de': 54, 'a': 500, 'format': '16:9'}]}]
IO.regles = lambda chemin=None: REG
L = [{'episode_id': 1, 'absolu': 362, 'fichier': '362-a.mkv', 'mesure_nouveau': dict(BMA, dw=1920, dh=1080), 'actuel': {'chemin': '/x.mp4'}, 'mesure_actuel': SD, 'decision': 'ranger'},
     {'episode_id': 2, 'absolu': 363, 'fichier': '363-b.mkv', 'mesure_nouveau': dict(BMA, dw=1920, dh=1080), 'decision': 'ranger'}]
plein = lambda ch: {'w': 1920, 'h': 1080, 'sar': '1:1', 'dar': '16:9', 'actif': (1920, 1080), 'debit': 3e6}
r = R.controle_image(91, 'P', L, mesurer=plein, cadrer=lambda a, b: 'meme')
v('pack 16:9 plein cadre, origine 16:9, même cadrage : accepté', r['refus'] is None and r['mesures'][0]['verdict'] == 'conforme', r)
r = R.controle_image(91, 'P', L, mesurer=lambda ch: dict(plein(ch), actif=(1920, 800)), cadrer=lambda a, b: 'meme')
v('bandes noires incrustées en haut et en bas : refusé', r['refus'] and 'bandes' in r['refus'], r)
r = R.controle_image(91, 'P', L, mesurer=plein, cadrer=lambda a, b: 'moins')
v('le pack montre moins d\'image que l\'actuel : refusé (recadré)', r['refus'] and 'recadré' in r['refus'], r)
r = R.controle_image(91, 'P', [dict(L[0], absolu=20)], mesurer=plein, cadrer=lambda a, b: 'meme')
v('épisode d\'origine 4:3 en 16:9 plein cadre : refusé même en 1080p', r['refus'] and 'recadrée' in r['refus'], r)
r = R.controle_image(91, 'P', [dict(L[0], absolu=20)], mesurer=lambda ch: dict(plein(ch), actif=(1440, 1080)), cadrer=lambda a, b: 'meme')
v('Blu-ray 4:3 en 1080p avec bandes latérales : conforme (image entière)', r['refus'] is None, r)
r = R.controle_image(91, 'P', [dict(L[0], mesure_nouveau=dict(BMA, dw=2400, dh=1080))], mesurer=plein, cadrer=lambda a, b: 'meme')
v('image étirée à l\'affichage : refusé', r['refus'] and 'étirée' in r['refus'], r)
v('pixels non carrés incohérents : étirée', IO.verdict({'w': 1440, 'h': 1080, 'sar': '1:1', 'dar': '16:9', 'actif': (1440, 1080)}, {'format': '4:3'})[0] == 'etiree')
v('origine non établie : « non etabli », jamais un refus silencieux', IO.verdict(plein(''), {'format': 'non établi'})[0] == 'non etabli')
# contrôle après rangement
class S:
    def __init__(s, eps, fichiers): s.eps, s.f = eps, fichiers
    def __call__(s, m, p, corps=None, **k):
        if p.startswith('/episode?'): return [{'id': i, 'episodeFileId': f} for i, f in s.eps.items()]
        if p.startswith('/episode/'): i = int(p.rsplit('/', 1)[1]); return {'hasFile': True, 'episodeFileId': s.eps[i]}
        if p.startswith('/episodefile/'): return {'id': int(p.rsplit('/', 1)[1]), 'path': '/n.mkv'}
t = tempfile.mkdtemp(); open(t + '/vieux.mp4', 'w').close()
J = [{'episode_id': 1, 'episode': 'S17E01', 'absolu': 362, 'ancien_id': 10, 'ancien_chemin': '/a', 'corbeille': t + '/vieux.mp4'}]
bon = lambda ch: {'video': [{}], 'audio': [{'langue': 'fre'}, {'langue': 'jpn'}], 'sous_titres': ['fre', 'eng']}
v('rangé, lu, japonais et sous-titres français, ancien en corbeille, rien d\'autre touché : aucun écart',
  R.controler(S({1: 99, 2: 20}, {}), 91, J, {1: 10, 2: 20}, mesurer=bon) == [])
v('un autre épisode a changé de fichier : écart', R.controler(S({1: 99, 2: 21}, {}), 91, J, {1: 10, 2: 20}, mesurer=bon) != [])
v('sous-titres français absents : écart', R.controler(S({1: 99}, {}), 91, J, {1: 10}, mesurer=lambda ch: dict(bon(ch), sous_titres=['eng'])) != [])
v('ancien fichier absent de la corbeille : écart', R.controler(S({1: 99}, {}), 91, [dict(J[0], corbeille=t + '/absent')], {1: 10}, mesurer=bon) != [])
v('non importé : écart', R.controler(S({1: 10}, {}), 91, J, {1: 10}, mesurer=bon) != [])
print('ranger-absolu : %d vérifications, %d échec(s)' % (ok + ko, ko)); sys.exit(1 if ko else 0)
