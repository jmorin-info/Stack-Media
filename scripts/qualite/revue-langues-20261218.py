#!/usr/bin/env python3
"""Revue bibliotheque du 18/12/2026 : corrections PREPAREES, NON APPLIQUEES (decision de jmorin requise).

Constat A : 34 films en prise de vues reelles, profil VO, fichier en VF seule (reliquat du pilote VF ; tous sur /data/trident).
            -> aucune action automatique : le cutoff de score CF (10000/25000) laisse le RSS chercher une MULTi/VOSTFR.
               Relancer une recherche remplacerait des fichiers du Trident : decision jmorin + plafond 7 grabs/h/indexeur.
Constat B : 10 dessins animes occidentaux au profil 8 « 1080p Bluray/WEB VO » (MULTi +500, VO seule 0).
            NE PAS les passer au profil 11 « Animation MULTi » : il n'accepte que le 2160p (le RSS prendrait n'importe quel 2160p, VO seule comprise).
            Option preparee ici : passer en NON SURVEILLES les films B deja MULTi (fre+eng) pour que le RSS ne les remplace pas par une VO seule.
            Ratchet et Clank (365, VF seule) reste surveille : ameliorer.py --simuler film:365 -> « deja la meilleure version disponible » le 18/12.

Modes
  --simuler                          lecture seule : etat actuel des films A et B (profil, langues audio, cutoff, surveille)
  --appliquer --accord-jmorin        option B : monitored=false pour les dessins animes B deja MULTi ; copie JSON avant
  --retour <copie.json>              remet monitored a sa valeur d'origine d'apres la copie
Aucune recherche n'est lancee, aucun profil n'est change, aucun fichier n'est touche. Kodi n'est pas concerne.
"""
import datetime
import json
import os
import sys

sys.path.insert(0, '/srv/media-stack/scripts/trident')
import api  # noqa: E402

A = [30, 52, 263, 495, 496, 505, 553, 579, 587, 638, 639, 640, 641, 654, 677, 702, 709, 720, 754, 774, 775,
     781, 782, 798, 816, 823, 829, 833, 846, 906, 907, 915, 917, 935]
B = [304, 355, 365, 388, 391, 783, 830, 885, 950, 968]
SAUV = '/srv/media-stack/sauvegardes/revue-20261218/bibliotheque'


def langues(m):
    mi = (m.get('movieFile') or {}).get('mediaInfo') or {}
    return (mi.get('audioLanguages') or '').lower()


def multi(m):
    l = {x.strip() for x in langues(m).replace(',', '/').split('/')}
    return bool(l & {'fre', 'fra', 'french'}) and bool(l & {'eng', 'english'})


def etat():
    profils = {p['id']: p['name'] for p in api.call('radarr', 'GET', '/qualityprofile')}
    films = {m['id']: m for m in api.call('radarr', 'GET', '/movie')}
    cutoff = {r['id'] for r in api.call('radarr', 'GET', '/wanted/cutoff', params={'pageSize': 2000}).get('records', [])}
    return profils, films, cutoff


def simuler():
    profils, films, cutoff = etat()
    for nom, ids in (('A (prise de vues reelles VO, VF seule)', A), ('B (dessins animes profil 8)', B)):
        print('== Constat', nom, ':', len(ids), 'films')
        for i in ids:
            m = films.get(i)
            if not m:
                print('  %4d  (absent de Radarr)' % i)
                continue
            print('  %4d  %-45.45s  %-26.26s  audio=%-22.22s  surveille=%-5s  cutoff-non-atteint=%s%s' % (
                i, m['title'], profils.get(m['qualityProfileId'], '?'), langues(m) or '-', m['monitored'],
                i in cutoff, '  [MULTi -> serait non surveille]' if nom.startswith('B') and multi(m) and m['monitored'] else ''))
    print('\nSIMULATION : rien n\'a ete ecrit.')


def appliquer():
    if '--accord-jmorin' not in sys.argv:
        sys.exit('refuse : ajouter --accord-jmorin (decision de jmorin requise)')
    _, films, _ = etat()
    cibles = [films[i] for i in B if i in films and multi(films[i]) and films[i]['monitored']]
    os.makedirs(SAUV, exist_ok=True)
    copie = '%s/radarr-dessins-animes-B-avant-%s.json' % (SAUV, datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))
    with open(copie, 'w') as f:
        json.dump([{'id': m['id'], 'monitored': m['monitored']} for m in cibles], f)
    print('copie :', copie)
    if cibles:
        api.call('radarr', 'PUT', '/movie/editor', body={'movieIds': [m['id'] for m in cibles], 'monitored': False})
    apres = {m['id']: m['monitored'] for m in api.call('radarr', 'GET', '/movie')}
    for m in cibles:
        print('  %4d %-45.45s surveille=%s' % (m['id'], m['title'], apres.get(m['id'])))
    print('retour : python3 -I %s --retour %s' % (os.path.abspath(__file__), copie))


def retour(copie):
    for e in json.load(open(copie)):
        api.call('radarr', 'PUT', '/movie/editor', body={'movieIds': [e['id']], 'monitored': e['monitored']})
        print('  %4d surveille remis a %s' % (e['id'], e['monitored']))


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['--simuler']:
        simuler()
    elif a[:1] == ['--appliquer']:
        appliquer()
    elif a[:1] == ['--retour'] and len(a) == 2:
        retour(a[1])
    else:
        sys.exit('mode attendu : --simuler | --appliquer --accord-jmorin | --retour <copie.json>')
