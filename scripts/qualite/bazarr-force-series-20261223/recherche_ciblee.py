#!/usr/bin/env python3
"""Recherche Bazarr ciblée sur les VRAIS manques (chantier bazarr-force-series-20261223) : une seule « chercher les manquants »
par série, 30 s entre deux séries. Aucun fichier vidéo touché ; Bazarr ne télécharge que des sous-titres (.srt à côté de la vidéo).
Séries : High School Musical: The Musical: The Series (17, S01 en VO anglaise), Scooby-Doo, Where Are You! (36, S01 en anglais),
Dr House (10 : S07 en VO sans ST FR, trouvé par ce chantier), L'Attaque des Titans (23 : S04E29-E30), Boruto (7 : S01),
Naruto Shippuden (91).
Avant / après : manquants de chaque série (base de Bazarr, lecture seule) et sous-titres téléchargés (historique de Bazarr).
Modes : --simuler (défaut sûr : liste les manquants, ne cherche rien) | --appliquer | --bilan (lecture seule, après les recherches :
Bazarr les fait en tâche de fond, la commande rend la main tout de suite ; relit manquants, téléchargements et tâches de Bazarr)
Clé API lue dans secrets/apps.env, jamais affichée."""
import json
import sqlite3
import sys
import time
import urllib.parse
import urllib.request

URL = 'http://127.0.0.1:6767/api'
DB = 'file:/srv/media-stack/config/bazarr/db/bazarr.db?mode=ro'
SERIES = ((17, 'High School Musical: The Musical: The Series'), (36, 'Scooby-Doo, Where Are You!'), (10, 'Dr House'),
          (23, "L'Attaque des Titans"), (7, 'Boruto'), (91, 'Naruto Shippuden'))


def cle():
    with open('/srv/media-stack/secrets/apps.env', encoding='utf-8') as f:
        for l in f:
            if l.startswith('BAZARR_API_KEY='):
                return l.split('=', 1)[1].strip()
    sys.exit('clé Bazarr absente')


def manquants(sid):
    db = sqlite3.connect(DB, uri=True)
    rows = db.execute("select season, episode, missing_subtitles from table_episodes where sonarrSeriesId=? "
                      "and missing_subtitles not in ('[]', '') order by season, episode", (sid,)).fetchall()
    par = {}
    for s, e, m in rows:
        par.setdefault(s, []).append((e, m))
    return {f'S{s:02d}': f'{len(v)} ép. ({", ".join(sorted({m for _, m in v}))})' for s, v in par.items()}


def telecharges(sid, depuis):
    db = sqlite3.connect(DB, uri=True)
    return db.execute("select h.timestamp, h.provider, h.language, e.season, e.episode, h.description from table_history h "
                      "join table_episodes e using(sonarrEpisodeId) where h.sonarrSeriesId=? and h.timestamp >= ? and h.action in (1, 3) "
                      "order by h.timestamp", (sid, depuis)).fetchall()


SORTIE = '/var/lib/autre-service/sauvegardes/bazarr-force-series-20261223/recherche-ciblee.json'


def bilan():
    res = json.load(open(SORTIE, encoding='utf-8'))
    req = urllib.request.Request(URL + '/system/jobs', headers={'X-API-KEY': cle()})
    with urllib.request.urlopen(req, timeout=60) as x:
        jobs = json.load(x).get('data') or []
    for nom, r in res['series'].items():
        sid = r['id']
        r['apres'] = manquants(sid)
        r['telecharges'] = [list(x) for x in telecharges(sid, res['debut'])]
        db = sqlite3.connect(DB, uri=True)
        r['derniere_recherche'] = max((t for (fa,) in db.execute('select failedAttempts from table_episodes where sonarrSeriesId=?', (sid,))
                                       for t in [x[1] for x in (eval_liste(fa)) if len(x) >= 2]), default=None)
        if r['derniere_recherche']:
            r['derniere_recherche'] = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(r['derniere_recherche']))
        print(f'{nom} ({sid}) : avant {json.dumps(r["avant"], ensure_ascii=False)}')
        print(f'  après {json.dumps(r["apres"], ensure_ascii=False)} ; dernière recherche {r["derniere_recherche"]} ; '
              f'{len(r["telecharges"])} sous-titre(s) téléchargé(s)')
        for x in r['telecharges']:
            print('   ', x)
    res['taches_bazarr'] = [{k: j.get(k) for k in ('job_name', 'status', 'last_run_time', 'progress_value', 'progress_max')}
                            for j in jobs if 'Downloaded missing subtitles for' in (j.get('job_name') or '')]
    for j in res['taches_bazarr']:
        print('tâche :', j)
    json.dump(res, open(SORTIE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


def eval_liste(txt):
    import ast
    try:
        a = ast.literal_eval(txt or '[]')
        return [x for x in a if isinstance(x, (list, tuple))] if isinstance(a, list) else []
    except (ValueError, SyntaxError):
        return []


def main():
    mode = (sys.argv[1:] or ['--simuler'])[0]
    if mode == '--bilan':
        bilan()
        return
    if mode not in ('--simuler', '--appliquer'):
        sys.exit('modes : --simuler | --appliquer | --bilan')
    debut = time.strftime('%Y-%m-%d %H:%M:%S')
    res = {'debut': debut, 'series': {}}
    for sid, nom in SERIES:
        avant = manquants(sid)
        print(f'{nom} ({sid}) : manquants avant {json.dumps(avant, ensure_ascii=False)}', flush=True)
        r = res['series'][nom] = {'id': sid, 'avant': avant}
        if mode != '--appliquer':
            continue
        t = time.time()
        corps = urllib.parse.urlencode({'seriesid': sid, 'action': 'search-missing'}).encode()
        req = urllib.request.Request(URL + '/series', data=corps, method='PATCH',
                                     headers={'X-API-KEY': cle(), 'Content-Type': 'application/x-www-form-urlencoded'})
        try:
            with urllib.request.urlopen(req, timeout=3600) as x:
                x.read()
            r['recherche'] = f'faite ({time.time() - t:.0f} s)'
        except Exception as e:  # noqa: BLE001
            r['recherche'] = f'échec {type(e).__name__}'
        r['apres'] = manquants(sid)
        r['telecharges'] = [list(x) for x in telecharges(sid, debut)]
        print(f'  recherche {r["recherche"]} ; après {json.dumps(r["apres"], ensure_ascii=False)} ; '
              f'{len(r["telecharges"])} sous-titre(s) téléchargé(s)', flush=True)
        for x in r['telecharges']:
            print('   ', x, flush=True)
        time.sleep(30)
    if mode == '--appliquer':
        json.dump(res, open(SORTIE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('résultat :', SORTIE, '(les recherches tournent en tâche de fond dans Bazarr : relire avec --bilan)')
    else:
        print('[simulation] aucune recherche lancée')


if __name__ == '__main__':
    main()
