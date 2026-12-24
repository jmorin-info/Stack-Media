#!/usr/bin/env python3
"""Profils de langue Bazarr du chantier bazarr-force-series-20261223 (« français forcé » plus réclamé pour les SÉRIES en VF).

Décision de jmorin (23/12/2026, option recommandée) : le « français forcé » reste voulu pour les FILMS en VF ; il n'est plus
réclamé pour les SÉRIES en VF (il n'existe presque jamais pour une série : Bazarr le cherchait en vain à chaque passage).
Deux profils ajoutés (les profils 1 à 5 ne changent pas) :
  - profil 6 « Série VF + VO : FR + EN (sans forcés) » : FR complet et EN, comme le profil 2, sans le FR forcé ;
  - profil 7 « Série en VF : rien à chercher (sans forcés) » : aucune langue voulue (le profil 3 des séries ne voulait que le forcé).
Un sous-titre forcé déjà présent (intégré ou externe) reste à sa place et reste utilisé par Kodi : changer de profil ne supprime
aucun sous-titre. L'affectation des titres est faite par scripts/bazarr-profil-audio.py (minuterie media-bazarr-profils).
Bazarr remplace TOUTE la liste des profils à l'enregistrement (un profil absent est supprimé et ses titres perdent leur profil) :
ce script relit les profils actuels et renvoie la liste complète.
Modes : --simuler (défaut sûr) | --appliquer | --retour [--appliquer]
  --retour : remet chaque titre des profils 6 et 7 à son profil d'avant (copie profils-titres.avant.json), puis la liste des
  profils d'avant (profils-langues.avant.json) : 6 et 7 supprimés. Sans --appliquer : simulation du retour.
Clé API lue dans secrets/apps.env, jamais affichée."""
import json
import sqlite3
import sys
import urllib.parse
import urllib.request

URL = 'http://127.0.0.1:6767/api'
DB = 'file:/srv/media-stack/config/bazarr/db/bazarr.db?mode=ro'
SAUVE = '/var/lib/autre-service/sauvegardes/bazarr-force-series-20261223'
NOUVEAUX = (6, 7)


def cle():
    with open('/srv/media-stack/secrets/apps.env', encoding='utf-8') as f:
        for ligne in f:
            if ligne.startswith('BAZARR_API_KEY='):
                return ligne.split('=', 1)[1].strip()
    sys.exit('clé Bazarr absente')


def item(i, lg, forced=False):
    return {'id': i, 'language': lg, 'audio_exclude': 'False', 'audio_only_include': 'False', 'hi': 'False',
            'forced': 'True' if forced else 'False'}


def profil(pid, nom, cut, items, mc=None, mnc=None, of=None, tag=None):
    lit = lambda x: json.loads((x or '[]').replace("'", '"')) if isinstance(x, str) else (x or [])
    return {'profileId': pid, 'name': nom, 'cutoff': cut, 'items': json.loads(items) if isinstance(items, str) else items,
            'mustContain': lit(mc), 'mustNotContain': lit(mnc), 'originalFormat': of if of is not None else 0, 'tag': tag}


def actuels():
    db = sqlite3.connect(DB, uri=True)
    return [profil(*r) for r in db.execute('select profileId, name, cutoff, items, mustContain, mustNotContain, originalFormat, tag '
                                           'from table_languages_profiles order by profileId')]


def voulus(prof):
    p = {x['profileId']: x for x in prof}
    assert set(p) >= {2, 3, 4, 5}, 'profils 2 à 5 attendus'
    assert [(x['language'], x['forced']) for x in p[2]['items']] == [('fr', 'False'), ('fr', 'True'), ('en', 'False')], 'profil 2 inattendu'
    p[6] = profil(6, 'Série VF + VO : FR + EN (sans forcés)', None, [item(1, 'fr'), item(2, 'en')])
    p[7] = profil(7, 'Série en VF : rien à chercher (sans forcés)', None, [])
    return [p[k] for k in sorted(p)]


def poster(chemin, champs):
    corps = urllib.parse.urlencode(champs).encode()
    r = urllib.request.Request(URL + chemin, data=corps, method='POST',
                               headers={'X-API-KEY': cle(), 'Content-Type': 'application/x-www-form-urlencoded'})
    with urllib.request.urlopen(r, timeout=900) as x:
        x.read()
        return x.status


def montrer(prof):
    for p in prof:
        print(p['profileId'], p['name'], 'seuil', p['cutoff'],
              [(i['language'] + (':forcé' if i['forced'] == 'True' else '') + (' (si audio FR)' if i['audio_only_include'] == 'True' else ''))
               for i in p['items']])


def retour(appliquer):
    avant_titres = {(x['t'], x['id']): x['profileId'] for x in json.load(open(f'{SAUVE}/profils-titres.avant.json', encoding='utf-8'))}
    avant_prof = [profil(x['profileId'], x['name'], x['cutoff'], x['items'], x['mustContain'], x['mustNotContain'], x['originalFormat'], x['tag'])
                  for x in json.load(open(f'{SAUVE}/profils-langues.avant.json', encoding='utf-8'))]
    db = sqlite3.connect(DB, uri=True)
    n = 0
    for t, req, champ, chemin in (('serie', 'select sonarrSeriesId, title, profileId from table_shows', 'seriesid', '/series'),
                                  ('film', 'select radarrId, title, profileId from table_movies', 'radarrid', '/movies')):
        for i, titre, pid in db.execute(req).fetchall():
            if pid in NOUVEAUX:
                v = avant_titres.get((t, i))
                if v in NOUVEAUX:
                    v = None
                n += 1
                print(f'  {t} {i} « {titre} » : profil {pid} -> {v}')
                if appliquer:
                    poster(chemin, {champ: i, 'profileid': '' if v is None else v})
    print(f'{n} titre(s) à remettre ; profils remis :')
    montrer(avant_prof)
    if not appliquer:
        print('[simulation] rien n\'a été envoyé')
        return
    print('HTTP', poster('/system/settings', {'languages-profiles': json.dumps(avant_prof)}))


def main():
    args = sys.argv[1:] or ['--simuler']
    if args[0] == '--retour':
        retour('--appliquer' in args[1:])
        return
    if args[0] not in ('--simuler', '--appliquer') or len(args) != 1:
        sys.exit('modes : --simuler | --appliquer | --retour [--appliquer]')
    prof = voulus(actuels())
    montrer(prof)
    if args[0] != '--appliquer':
        print('[simulation] rien n\'a été envoyé')
        return
    print('HTTP', poster('/system/settings', {'languages-profiles': json.dumps(prof)}))
    apres = {p['profileId'] for p in actuels()}
    print('profils présents après :', sorted(apres))
    if not set(NOUVEAUX) <= apres:
        sys.exit('ERREUR : profils 6 et 7 absents après l\'envoi')


if __name__ == '__main__':
    main()
