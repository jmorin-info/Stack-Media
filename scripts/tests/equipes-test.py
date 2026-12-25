#!/usr/bin/env python3
"""lexique-equipes-20261225 : pastille d'équipe (affichage seulement) et nom d'origine. Hors ligne."""
import importlib.util, json, os, sys, tempfile
T = tempfile.mkdtemp()
def charger(n, p):
    s = importlib.util.spec_from_file_location(n, p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
sys.path.insert(0, '/srv/media-stack/scripts/qualite')
E = charger('eq', '/srv/media-stack/scripts/qualite/equipes-publier.py')
N = charger('no', '/srv/media-stack/scripts/qualite/noms-origine.py')
ok = ko = 0
def v(m, c, i=''):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', m, i)
base = {'equipes': {'AAA': {'titres': [{'titre': 'x', 'ecarts': []}, {'titre': 'y', 'ecarts': []}]}, 'BBB': {'titres': [{'titre': 'z', 'ecarts': ['Dolby Vision annoncé, absent']}]}}}
ctl = {'vus': {'1': {'nom': 'W.2020.2160p.BluRay.REMUX.DV-AAA', 'verdict': 'ok'}, '2': {'nom': 'X.2019.2160p.REMUX-AAA', 'verdict': 'ok'},
               '3': {'nom': 'Q.2018.1080p-CCC', 'verdict': 'sans-promesse'}, '4': {'nom': 'R.2018.1080p.DTS-HD.MA-DDD', 'verdict': 'ecart', 'ecarts': ['DTS-HD MA annoncé, autre son mesuré (DTS-HD HRA)']}}}
o = E.calculer(base, ctl)
v('fiable à 3 titres (un titre compté une fois)', o['AAA'] == {'note': 'fiable', 'titres_verifies': 3, 'explication': '3 titres vérifiés chez toi, tous conformes à leur nom.'}, o.get('AAA'))
v('à vérifier dès un écart', o['BBB']['note'] == 'à vérifier' and o['DDD']['note'] == 'à vérifier' and 'DTS-HD MA' in o['DDD']['explication'])
v('sans promesse : pas compté ; inconnu non publié', 'CCC' not in o)
v('rien d\'autre que note, explication, titres vérifiés', all(set(x) == {'note', 'explication', 'titres_verifies'} for x in o.values()))
src = open('/srv/media-stack/scripts/qualite/qualite_lib.py').read()
v('jamais dans le classement (qualite_lib ne lit pas equipes.json)', 'equipes.json' not in src)
v('équipe lue dans le nom', N.equipe_du_nom('Dune.2021.2160p.UHD.BluRay.REMUX-FraMeSToR.mkv') == 'FraMeSToR' and N.equipe_du_nom('Dune (2021) {tmdb-1}.mkv') is None)
f = {'id': 5, 'sceneName': None, 'releaseGroup': None, 'originalFilePath': 'Films/Dune (2021) {tmdb-438631} [Remux-2160p].mkv'}
v('nom déjà rangé : pas un nom d\'origine', N.fiche(f, {}) is None)
v('historique d\'import d\'abord', N.fiche(f, {'5': ('Dune.2021.2160p.REMUX-GRP', 'GRP')}) == {'nom': 'Dune.2021.2160p.REMUX-GRP', 'equipe': 'GRP', 'source': 'import'})
print('equipes : %d vérifications, %d échec(s)' % (ok + ko, ko)); sys.exit(1 if ko else 0)
