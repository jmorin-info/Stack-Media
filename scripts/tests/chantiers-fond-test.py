#!/usr/bin/env python3
"""Essais hors ligne du lot chantiers-fond-20261225 : aucun réseau, aucun fichier de la médiathèque.
Vérifie : définition mesurée (« 1920x800 » -> classe 1080) et repli de la qualité d'un film sur la définition mesurée par Radarr (après le
nom de fichier, qui garde DV/HDR) ; relevé des séries : sous-titre français externe reconnu (pas « forced », pas un autre épisode),
langues entendues ; file Bazarr des épisodes : VO présente / VF seule / « und », sous-titre français intégré ou externe, attente, ordre."""
import importlib.util, json, os, sys, tempfile
ok = ko = 0
def verif(nom, c):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', nom)
def charger(nom, f):
    s = importlib.util.spec_from_file_location(nom, f); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
R = '/srv/media-stack/scripts'
sys.path.insert(0, R + '/fonctions')
import fonctions_commun as F
verif('définition mesurée -> classe', [F.hauteur_de_resolution(x) for x in ('640x288', '1920x800', '3840x1600', '1280x536', '720x576', '', None, 'x')]
      == [288, 1080, 2160, 720, 576, 0, 0, 0])
import donnees as Dm
D = Dm.Donnees.__new__(Dm.Donnees)
D.col = {1: {'q': {'qn': 'Unknown'}}, 2: {'q': {'qn': 'Unknown'}}}
D.pistes_film = {}
D.nom_film = {1: 'Film (2015) [Unknown][MP3 2.0].avi', 2: 'Film (2020) [Bluray-2160p][DV HDR10].mkv'}
D.radarr = {1: {'res': '640x288'}, 2: {'res': '3840x1600'}}
q1, q2 = D.qualite_film(1), D.qualite_film(2)
verif('qualité « Unknown » : définition mesurée par Radarr (SD)', q1 and q1['image'] == 1)
verif('nom de fichier d abord (DV gardé)', q2 and q2['image'] == 6)
D.radarr = {1: {}}
verif('rien de mesuré : non mesurée', D.qualite_film(1)['image'] == 0)

SR = charger('sr', R + '/qualite/series-releve.py')
liste = ['Serie - S01E01.mkv', 'Serie - S01E01.fr.srt', 'Serie - S01E02.mkv', 'Serie - S01E02.fr.forced.srt', 'Serie - S01E03.mkv',
         'Serie - S01E03.en.srt', 'Serie - S01E1.fr.srt']
SR._DOSSIERS.clear()
verif('sous-titre français externe reconnu', SR.st_fr_externe('/data/trident/series/X/Serie - S01E01.mkv', lambda d: liste))
verif('« forced » ne compte pas', not SR.st_fr_externe('/data/trident/series/X/Serie - S01E02.mkv', lambda d: liste))
verif('anglais ne compte pas', not SR.st_fr_externe('/data/trident/series/X/Serie - S01E03.mkv', lambda d: liste))
SR._ENTENDUES = {'/data/a.mkv': {'pistes': [{'langue': 'jpn', 'confiance': 'haute'}, {'langue': 'fre', 'confiance': 'basse'}]}}
verif('langues entendues : confiance haute ou moyenne seulement', SR.entendues('/data/a.mkv') == ['jpn'] and SR.entendues('/data/b.mkv') == [])

os.environ['BAZARR_SERIES_VO_ETAT'] = tempfile.mkdtemp()
BS = charger('bs', R + '/bazarr-series-vo.py')
verif('VO présente (Sonarr)', BS.vo_presente('jpn', 'jpn/fre'))
verif('VF seule : non', not BS.vo_presente('jpn', 'fre'))
verif('« und » non écoutée : oui', BS.vo_presente('eng', 'und'))
verif('« und » écoutée en français : non', not BS.vo_presente('eng', 'und', ['fre']))
verif('« und » écoutée en VO : oui', BS.vo_presente('eng', 'und', ['eng']))
series = [{'id': 1, 'title': 'A', 'tmdbId': 10, 'originalLanguage': {'name': 'English'}},
          {'id': 2, 'title': 'B', 'tmdbId': 20, 'originalLanguage': {'name': 'French'}},
          {'id': 3, 'title': 'C', 'tmdbId': 30, 'originalLanguage': {'name': 'Japanese'}}]
def ep(i, s, e): return {'id': i, 'seasonNumber': s, 'episodeNumber': e}
def fi(l, p='/x'): return {'mediaInfo': {'audioLanguages': l}, 'path': p}
eps = {1: [(ep(11, 1, 2), fi('eng')), (ep(12, 1, 1), fi('eng')), (ep(13, 1, 3), fi('fre')), (ep(14, 1, 4), None), (ep(15, 1, 5), fi('eng'))],
       2: [(ep(21, 1, 1), fi('fre'))],
       3: [(ep(31, 1, 1), fi('jpn/fre')), (ep(32, 1, 2), fi('jpn'))]}
bz = {11: {'subtitles': []}, 12: {'subtitles': []}, 15: {'subtitles': [{'code2': 'fr', 'forced': False, 'path': None}]},
      31: {'subtitles': [{'code2': 'fr', 'forced': True, 'path': '/x.fr.forced.srt'}]}, 32: {'subtitles': [{'code2': 'fr', 'forced': False, 'path': '/x.fr.srt'}]}}
liste, cpt = BS.candidats(series, eps, bz, {'episodes': {}}, {30: (0, 0)})
verif('file : série prioritaire d abord, puis ordre des épisodes', [x['eid'] for x in liste] == [31, 12, 11])
verif('compteurs (VF seule, avec français intégré ou externe, origine française exclue)', cpt['vf_seule'] == 1 and cpt['avec_fr'] == 2 and cpt['sans_fr'] == 3)
import time
liste2, cpt2 = BS.candidats(series, eps, bz, {'episodes': {'12': {'essais': 1, 't': time.time()}, '11': {'essais': 3}}}, {})
verif('relance après 14 jours, abandon après 3 essais', [x['eid'] for x in liste2] == [31] and cpt2['attente'] == 1 and cpt2['abandon'] == 1)
print(f'chantiers-fond : {ok} vérifications, {ko} échec(s)')
sys.exit(1 if ko else 0)
