#!/usr/bin/env python3
"""image-origine-20261225 : essais hors ligne de la règle de jmorin du 25/12 (format d'image d'origine des animés, avant la résolution)
et du refus des versions allégées prouvées par le débit (packs gismo65 de Game of Thrones). Aucun réseau, aucun fichier touché."""
import os, sys, tempfile
D = tempfile.mkdtemp(); os.environ['QUALITE_DONNEES'] = D
sys.path.insert(0, '/srv/media-stack/scripts/qualite')
import image_origine as IO, qualite_lib as Q
ok = ko = 0
def v(m, c, i=''):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', m, i)

# règles : le vrai fichier se lit et chaque ligne a sa source
import json
vrai = json.load(open('/srv/media-stack/config/qualite/animes-format-origine.json'))['series']
v('fichier de règles lisible, une source par ligne', vrai and all(p.get('source') and p.get('format') in ('4:3', '16:9', 'non établi') for s in vrai for p in s['plages']))
v('Naruto Shippuden : 1-53 en 4:3, 54 et suivants en 16:9', IO.origine(91, 20, vrai)['format'] == '4:3' and IO.origine(91, 362, vrai)['format'] == '16:9')
v('série absente : « non établi »', IO.origine(12345, 1, vrai)['format'] == 'non établi')
SORTIE = '{"streams":[{"width":1920,"height":1080,"sample_aspect_ratio":"1:1","display_aspect_ratio":"16:9"}],"format":{"duration":"1391.0","bit_rate":"3377795"}}\n=====POS 278\ncrop=1920:1080:0:0\n=====POS 556\ncrop=1440:1080:240:0\n=====FIN\n'
m = IO.analyser(SORTIE)
v('analyse : plus grande zone utile retenue (une scène sombre ne compte pas)', m['actif'] == (1920, 1080) and m['debit'] == 3377795, m)
v('mesure impossible : non établi', IO.verdict(IO.analyser('ERREUR'), {'format': '16:9'})[0] == 'non etabli')
f43 = {'format': '4:3'}; f169 = {'format': '16:9'}
v('4:3 d\'origine en 640x480 (DVD) : conforme', IO.verdict({'w': 640, 'h': 480, 'sar': '1:1', 'dar': '4:3', 'actif': (640, 480)}, f43)[0] == 'conforme')
v('4:3 d\'origine en 720x576 pixels non carrés (DVD PAL) : conforme', IO.verdict({'w': 720, 'h': 576, 'sar': '16:15', 'dar': '4:3', 'actif': (720, 576)}, f43)[0] == 'conforme')
v('4:3 d\'origine, Blu-ray 1080p avec bandes latérales : conforme', IO.verdict({'w': 1920, 'h': 1080, 'sar': '1:1', 'dar': '16:9', 'actif': (1440, 1080)}, f43)[0] == 'conforme')
v('4:3 d\'origine en 16:9 plein cadre : recadrée', IO.verdict({'w': 1920, 'h': 1080, 'sar': '1:1', 'dar': '16:9', 'actif': (1920, 1080)}, f43)[0] == 'recadree')
v('4:3 d\'origine étiré par le rapport d\'affichage : étirée', IO.verdict({'w': 1440, 'h': 1080, 'sar': '1:1', 'dar': '16:9', 'actif': (1440, 1080)}, f43)[0] == 'etiree')
v('16:9 d\'origine avec bandes haut et bas incrustées : bandes', IO.verdict({'w': 1920, 'h': 1080, 'sar': '1:1', 'dar': '16:9', 'actif': (1920, 816)}, f169)[0] == 'bandes')
v('image en fenêtre : bandes', IO.verdict({'w': 1920, 'h': 1080, 'sar': '1:1', 'dar': '16:9', 'actif': (1440, 800)}, f169)[0] == 'bandes')
v('16:9 d\'origine rogné en 4:3 plein écran : recadrée', IO.verdict({'w': 640, 'h': 480, 'sar': '1:1', 'dar': '4:3', 'actif': (640, 480)}, f169)[0] == 'recadree')
v('1920x1072 (8 lignes d\'encodage) : conforme', IO.verdict({'w': 1920, 'h': 1072, 'sar': '1:1', 'dar': '240:134', 'actif': (1920, 1072)}, f169)[0] == 'conforme')

# versions allégées prouvées par le débit
gismo = {'title': 'Game.Of.Thrones.2011.S02.MULTI.VFF.1080p.BluRay.AC3.5.1.x264-gismo65', 'size': 18.0e9, 'quality': {'quality': {'resolution': 1080}}}
v('pack gismo65 (18 Go, 10 × 55 min) : allégé par le débit', 'allégée' in (Q.proscrite(gismo, 550) or ''), Q.proscrite(gismo, 550))
v('sans durée connue : rien de neuf (nom seul)', Q.proscrite(gismo) is None)
v('vrai Blu-ray 1080p (60 Go la saison) : accepté', Q.proscrite(dict(gismo, size=60e9), 550) is None)
v('WEB 1080p à faible débit : non concerné (débit du service)', Q.proscrite(dict(gismo, title='Lost.S05.MULTi.1080p.DSNP.WEB.H264-BYOR', size=15e9), 17 * 43) is None)
v('remux : non concerné', Q.proscrite(dict(gismo, title='X.S01.1080p.BluRay.REMUX.AVC', size=5e9), 550) is None)
v('Blu-ray 2160p à 10 Mb/s : allégé', 'allégée' in (Q.proscrite({'title': 'Film.2019.2160p.BluRay.x265', 'size': 9e9, 'quality': {'quality': {'resolution': 2160}}}, 120) or ''))
v('Blu-ray 2160p à 25 Mb/s : accepté', Q.proscrite({'title': 'Film.2019.2160p.BluRay.x265', 'size': 22.5e9, 'quality': {'quality': {'resolution': 2160}}}, 120) is None)
# branchements avant prise
src = {n: open('/srv/media-stack/scripts/qualite/%s' % n).read() for n in ('ameliorer.py', 'series-montee.py', 'qualite_lib.py')}
v('ameliorer : durée couverte passée au refus (saisons et packs Prowlarr)', src['ameliorer.py'].count("Q.proscrite(r, (s.get('runtime') or 0) * len(") == 2 and "'size': x.get('size') or 0," in src['ameliorer.py'])
v('series-montee et films : durée passée au refus', "Q.proscrite(r, s.get('runtime'))" in src['series-montee.py'] and "proscrite(r, film.get('runtime'))" in src['qualite_lib.py'])
# classement et refus avant prise (œuvres 4:3)
IO.regles = lambda chemin=None: vrai
v('DBZ (4:3) : sortie « Remastered 16x9 » refusée avant prise', IO.refus_nom('Dragon.Ball.Z.S01.1080p.BluRay.Remastered.16x9.x264', 75) is not None)
v('DBZ (4:3) : Blu-ray sans mention de recadrage accepté', IO.refus_nom('Dragon.Ball.Z.S01.1080p.BluRay.x264.VOSTFR', 75) is None)
v('Naruto Shippuden 362 (16:9) : rien refusé sur le nom', IO.refus_nom('Naruto.Shippuden.S17.1080p.WEB.Remastered', 91, 362) is None)
v('source disque d\'abord : Blu-ray > DVD > WEB', IO.rang_source('X.BluRay.1080p') > IO.rang_source('X.DVD.REMUX.576p') > IO.rang_source('X.1080p.WEB'))
cands = [{'rel': {'title': 'DBZ.S01.1080p.WEB.x264', 'quality': {'quality': {'resolution': 1080}}}, 'tier': 3.0, 'score': 0},
         {'rel': {'title': 'DBZ.S01.576p.DVD.REMUX', 'quality': {'quality': {'resolution': 576}}}, 'tier': 1.0, 'score': 0}]
cands.sort(key=lambda c: (IO.rang_source(c['rel']['title']), c['tier']), reverse=True)
v('œuvre 4:3 : le DVD remux d\'origine passe devant le WEB 1080p', cands[0]['rel']['title'].startswith('DBZ.S01.576p.DVD'))
am = open('/srv/media-stack/scripts/qualite/ameliorer.py').read()
v('ameliorer : refus sur le nom et source disque d\'abord branchés (packs Sonarr et Prowlarr)',
  am.count('IO.refus_nom(') == 2 and am.count('IO.rang_source(') == 2 and "IO.refus_nom(r.get('title'), s.get('id'), e.get('absoluteEpisodeNumber'))" in open('/srv/media-stack/scripts/qualite/series-montee.py').read())
# contrôle après arrivée
import importlib.util
sp = importlib.util.spec_from_file_location('ca', '/srv/media-stack/scripts/qualite/controle-arrivee.py'); CA = importlib.util.module_from_spec(sp); sp.loader.exec_module(CA)
r = CA.juger_image('ok', [], '1920x1080', {'w': 1920, 'h': 1080, 'sar': '1:1', 'dar': '16:9', 'actif': (1920, 1080)}, f43)
v('après arrivée : animé 4:3 d\'origine arrivé en 16:9 plein cadre -> écart', r[0] == 'ecart' and 'image' in r[1][0], r)
r = CA.juger_image('ok', [], '1920x1080', {'w': 1920, 'h': 1080, 'sar': '1:1', 'dar': '16:9', 'actif': (1920, 1080)}, f169)
v('après arrivée : au format d\'origine -> ok, « conforme » dans le résumé', r[0] == 'ok' and 'conforme' in r[2], r)
r = CA.juger_image('ok', [], 'x', {'erreur': 'x'}, f43)
v('après arrivée : mesure d\'image impossible -> rien conclu (verdict inchangé, « non établi »)', r[0] == 'ok' and 'non établi' in r[2], r)
print('image-origine : %d vérifications, %d échec(s)' % (ok + ko, ko)); sys.exit(1 if ko else 0)
