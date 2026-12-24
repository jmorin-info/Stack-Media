#!/usr/bin/env python3
"""Mesure Bazarr du chantier bazarr-force-series-20261223 (LECTURE SEULE de la base de Bazarr, aucun appel réseau).

Compte, pour les épisodes et les films :
  - éléments ayant au moins un manquant et nombre de manquants (élément × langue = compteurs de Bazarr), par langue et par profil ;
  - éléments qui ne manquent QUE de « fr:forced » (le sous-titre français forcé) ;
  - « cherchables par passage » : élément-langues manquants (borne haute de ce qu'un passage de recherche peut chercher ;
    la recherche adaptative de Bazarr ne ralentit qu'après 3 semaines de recherches vaines) ;
  - recherches FAITES dans une fenêtre horaire (Bazarr garde, par élément et par langue, la première et la dernière recherche :
    failedAttempts ; une dernière recherche dans la fenêtre = une recherche faite par le passage).
Fournisseurs : fichier throttled_providers.dat (fournisseurs suspendus) et historique de Bazarr (trouvés / téléchargés) dans la fenêtre.
usage : python3 -I mesure.py [--base COPIE.db] ETIQUETTE SORTIE.json [AAAA-MM-JJ_HH:MM AAAA-MM-JJ_HH:MM]   (fenêtre facultative ;
--base : mesurer une copie de la base, par exemple celle d'avant le chantier)"""
import ast
import collections
import json
import sqlite3
import sys
import time

DB = 'file:/srv/media-stack/config/bazarr/db/bazarr.db?mode=ro'
THROTTLE = '/srv/media-stack/config/bazarr/config/throttled_providers.dat'


def lit(txt):
    try:
        a = ast.literal_eval(txt or '[]')
        return a if isinstance(a, list) else []
    except (ValueError, SyntaxError):
        return []


def ts(x):
    return time.mktime(time.strptime(x, '%Y-%m-%d_%H:%M'))


def mesurer(db, debut=None, fin=None):
    res = {}
    for typ, req in (('episodes', 'select e.missing_subtitles, e.failedAttempts, s.profileId, s.title from table_episodes e '
                                  'join table_shows s using(sonarrSeriesId)'),
                     ('films', 'select missing_subtitles, failedAttempts, profileId, title from table_movies')):
        rows = db.execute(req).fetchall()
        manq = [(r, lit(r[0])) for r in rows]
        manq = [(r, m) for r, m in manq if m]
        forces_seuls = [(r, m) for r, m in manq if set(m) == {'fr:forced'}]
        d = {'elements_avec_manquant': len(manq), 'manquants': sum(len(m) for _, m in manq),
             'par_langue': dict(collections.Counter(x for _, m in manq for x in m)),
             'par_profil': dict(collections.Counter(str(r[2]) for r, _ in manq)),
             'forces_seuls_elements': len(forces_seuls),
             'forces_seuls_par_profil': dict(collections.Counter(str(r[2]) for r, _ in forces_seuls)),
             'forces_seuls_top': collections.Counter(r[3] for r, _ in forces_seuls).most_common(12),
             'cherchables_par_passage': sum(len(m) for _, m in manq)}
        if debut is not None:
            n = 0
            par_langue = collections.Counter()
            for r in rows:
                a = lit(r[1])
                # paires [langue, horodatage] : par langue, la 2e occurrence est la dernière recherche (la 1re seule si une seule)
                dern = {}
                for x in a:
                    if isinstance(x, (list, tuple)) and len(x) >= 2 and isinstance(x[1], (int, float)):
                        dern[x[0]] = max(dern.get(x[0], 0), x[1])
                for lg, t in dern.items():
                    if debut <= t <= fin:
                        n += 1
                        par_langue[lg] += 1
            d['recherches_fenetre'] = n
            d['recherches_fenetre_par_langue'] = dict(par_langue)
        res[typ] = d
    return res


def main():
    global DB
    if sys.argv[1:2] == ['--base']:
        DB = 'file:%s?mode=ro' % sys.argv[2]
        del sys.argv[1:3]
    etiquette, sortie = sys.argv[1], sys.argv[2]
    debut = fin = None
    if len(sys.argv) >= 5:
        debut, fin = ts(sys.argv[3]), ts(sys.argv[4])
    db = sqlite3.connect(DB, uri=True)
    res = {'etiquette': etiquette, 'quand': time.strftime('%Y-%m-%d %H:%M:%S')}
    if debut is not None:
        res['fenetre'] = [sys.argv[3], sys.argv[4]]
    res.update(mesurer(db, debut, fin))
    res['profils_series'] = dict(db.execute('select coalesce(profileId, 0), count(*) from table_shows group by 1').fetchall())
    res['profils_films'] = dict(db.execute('select coalesce(profileId, 0), count(*) from table_movies group by 1').fetchall())
    try:
        res['fournisseurs_suspendus'] = open(THROTTLE, encoding='utf-8').read().strip()
    except OSError:
        res['fournisseurs_suspendus'] = '?'
    if debut is not None:
        h = {}
        for table in ('table_history', 'table_history_movie'):
            h[table] = [list(r) for r in db.execute(
                f"select action, coalesce(provider, ''), count(*) from {table} where timestamp between ? and ? group by 1, 2",
                (time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(debut)), time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(fin))))]
        res['historique_fenetre'] = h
    json.dump(res, open(sortie, 'w'), ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
