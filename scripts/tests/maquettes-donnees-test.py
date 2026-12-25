#!/usr/bin/env python3
"""series-nouveautes-20261225 (C2, C3) et maquettes du 25/12 : liste complète des versions, phrases d'attente, filtres, dates des demandes. Hors ligne."""
import importlib.util, os, sys, tempfile
os.environ.setdefault('QUALITE_DONNEES', tempfile.mkdtemp())
os.environ['VR_DONNEES'] = tempfile.mkdtemp()
sys.path.insert(0, '/srv/media-stack/scripts/qualite')
def charger(n, p):
    s = importlib.util.spec_from_file_location(n, p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
VR = charger('vr', '/srv/media-stack/scripts/qualite/versions-reelles.py')
MF = charger('mf', '/srv/media-stack/scripts/qualite/mediatheque-filtres.py')
ok = ko = 0
def v(m, c, i=''):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', m, i)
R = lambda t, q, **k: dict({'titre': t, 'qualite': q, 'tier': 10, 'son': 1, 'utilisable': True, 'indexeur': 'X', 'edition': 'cinema', 'longue': False, 'francais': True, 'dv': 'aucun'}, **k)
v('familles', [VR.famille(R('A.2160p.REMUX-G', 'Remux-2160p')), VR.famille(R('A.1080p.BluRay.x264-G', 'Bluray-1080p')), VR.famille(R('A.WEB-DL-G', 'WEBDL-1080p')),
               VR.famille(R('A.4KLight-G', 'Bluray-2160p', allegee=True)), VR.famille(R('A.CAM', 'CAM'))] == ['disque_integral', 'disque_recompresse', 'streaming', 'allegee', 'salle'])
l = VR.versions_page([R('Film.2020.MULTi.VF2.2160p.4KLight-G', 'Bluray-2160p', tier=40), R('Film.2020.1080p.WEB-DL-OPTIMUM', 'WEBDL-1080p', tier=20, son=3)],
                     {'tier': 20, 'son': 1}, {'OPTIMUM': {'note': 'fiable'}})
al = next(x for x in l if x['famille'] == 'allegee')
v('allégée comptée, jamais proposée (même si utilisable)', al['proposable'] is False and al['refus'] == 'version allégée : jamais proposée')
w = next(x for x in l if x['famille'] == 'streaming')
v('comparaison ligne à ligne et écart en mots', w['comparaison'] == {'image': 'pareil', 'son': 'mieux'} and w['ecart'] == 'son meilleur', w)
v('fiabilité d\'équipe affichée (lue dans le nom)', w['equipe'] == 'OPTIMUM' and w['fiabilite'] == 'fiable')
v('film non possédé : pas de comparaison', VR.versions_page([R('a-G', 'WEBDL-1080p')], None, {})[0]['comparaison'] is None)
v('C3 : non possédé, rien -> « Rien de paru »', VR.situation(False, None, {'nb_releases': 0}) == 'Rien de paru')
v('C3 : non possédé, refusées -> « Pas encore de version acceptable »', VR.situation(False, None, {'nb_releases': 5}) == 'Pas encore de version acceptable')
v('C3 : jamais « ta version » pour un film non possédé', all('ta' not in VR.situation(False, b, {'nb_releases': 3}).lower().split() and 'tienne' not in VR.situation(False, b, {'nb_releases': 3}) for b in (None, {'x': 1})))
a = VR.attente({'date': '2026-12-24 19:45:10', 'tmdb': 7}, {'meilleure': None}, [R('F.CAM', 'CAM', utilisable=False)],
               {'7': {'us': {'numerique': '2026-12-28'}, 'fr': {}}})
v('C2 : ce qui existe, ce qu\'on attend (date américaine dite comme telle), quand on regarde', a['phrase'] ==
  'Seulement des copies filmées en salle. On attend la sortie en vidéo : le 28 déc. aux États-Unis, pas de date en France. Vérifié le 24 déc. à 19:45.', a['phrase'])
v('C2 : champs à part', a['date_us'] == '2026-12-28' and a['date_fr'] is None and a['prochain_essai'] == '2027-01-23')
# filtres
m = {'id': 1, 'tmdbId': 5, 'title': 'T', 'year': 2020, 'hasFile': True, 'added': '2026-01-02T00:00:00Z',
     'movieFile': {'dateAdded': '2026-12-20T10:00:00Z', 'sceneName': 'T.2020.IMAX.2160p.REMUX-G', 'mediaInfo': {'subtitles': 'French/English', 'audioLanguages': 'English'}}}
x = MF.ligne(m, [[0, 'eng', 'TrueHD Atmos', 8], [1, 'fre', 'AC3', 6]])
v('filtres : français, sans perte, IMAX, date d\'ajout, sous-titres', x['francais'] and x['sans_perte'] and x['francais_sans_perte'] is False and x['imax']
  and x['ajoute_le'] == '2026-12-20' and x['sous_titres'] == ['eng', 'fre'], x)
d = MF.dates_demandes([dict(m, id=2, hasFile=False, movieFile=None, digitalRelease='2027-01-05T00:00:00Z')], [], {'films': [{'tmdb': 5, 'fr': {'numerique': '2027-02-01'}}]})
v('demandes : date attendue en France d\'abord, pays dit', d['films']['2']['quand'] == '2027-02-01' and d['films']['2']['quand_pays'] == 'FR')
d = MF.dates_demandes([dict(m, id=2, hasFile=False, movieFile=None, digitalRelease='2027-01-05T00:00:00Z')], [], {})
v('demandes : à défaut, date américaine dite comme telle', d['films']['2']['quand'] == '2027-01-05' and d['films']['2']['quand_pays'] == 'US')
print('maquettes-donnees : %d vérifications, %d échec(s)' % (ok + ko, ko)); sys.exit(1 if ko else 0)
