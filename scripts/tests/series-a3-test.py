#!/usr/bin/env python3
"""series-nouveautes-20261225 (A3, préparé non appliqué) : séparation Blu-ray / WEB-DL / WEBRip d'un profil Sonarr (fonction pure), cas réel d'une
série (Blu-ray présent, pack WEB : plus une montée). Hors ligne : profil reconstitué d'après le profil 14 du 25/12."""
import importlib.util, sys
s = importlib.util.spec_from_file_location('a3', '/srv/media-stack/scripts/qualite/profils-sonarr-a3.py'); A = importlib.util.module_from_spec(s)
sys.path.insert(0, '/srv/media-stack/scripts/qualite'); s.loader.exec_module(A)
q = lambda i, n: {'id': i, 'name': n}
p14 = {'id': 14, 'name': '1080p VO', 'cutoff': 1004, 'items': [
    {'id': 1005, 'name': 'Bluray|WEB 720p', 'allowed': False, 'items': [{'quality': q(5, 'WEBDL-720p')}, {'quality': q(14, 'WEBRip-720p')}, {'quality': q(6, 'Bluray-720p')}]},
    {'quality': q(1, 'SDTV'), 'items': [], 'allowed': False},
    {'quality': q(7, 'Bluray-1080p Remux'), 'items': [], 'allowed': False},
    {'id': 1004, 'name': 'Bluray|WEB 1080p', 'allowed': True, 'items': [{'quality': q(3, 'WEBDL-1080p')}, {'quality': q(15, 'WEBRip-1080p')}, {'quality': q(7 + 100, 'Bluray-1080p')}]}]}
n = A.separer(p14)
r = A.rangs(n)
ok = ko = 0
def v(m, c):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', m)
v('Blu-ray 1080p au-dessus du WEB-DL, WEB-DL au-dessus du WEBRip', r['Bluray-1080p'] > r['WEBDL-1080p'] > r['WEBRip-1080p'])
v('épisodes en Blu-ray : Blu-ray présent, pack WEB-DL plus une montée', not r['WEBDL-1080p'] > r['Bluray-1080p'])
v('remux 1080p autorisé, au-dessus du Blu-ray (profil 14)', r['Bluray-1080p Remux'] > r['Bluray-1080p'])
v('seuil « bas » (appliqué) : le rang le plus bas de l\'ancien groupe : le RSS ne lance aucune montée seul', n['cutoff'] == 15)
v('seuil « haut » : le Blu-ray', A.separer(p14, 'haut')['cutoff'] == 107)
r_ = A.rangs(n)
v('un WEB-DL 1080p atteint encore le seuil (pas de montée automatique hors plafond)', r_['WEBDL-1080p'] >= r_['WEBRip-1080p'] and r_['WEBRip-1080p'] == min(v_ for k_, v_ in r_.items() if k_.endswith('1080p') and 'Remux' not in k_))
v('720p non autorisé reste non autorisé', 'WEBDL-720p' not in r)
v('profil d\'origine intact (pur)', p14['items'][3].get('items') and p14['cutoff'] == 1004)
print('series-a3 : %d vérifications, %d échec(s)' % (ok + ko, ko)); sys.exit(1 if ko else 0)
