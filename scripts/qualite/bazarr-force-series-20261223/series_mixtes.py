#!/usr/bin/env python3
"""Séries à saisons VF et VO mêlées (chantier bazarr-force-series-20261223) : LECTURE SEULE (Sonarr GET, base Bazarr, état d'écoute).

Pour chaque série non animée, chaque saison est classée d'après ses fichiers : langues entendues (confiance haute, même taille) sinon
étiquettes des pistes (Sonarr mediaInfo), sinon langue audio de Bazarr (nom de la version) :
VF (français seul), VO (pas de français), MULTi (français + autre), ? (inconnu). Une série est « mixte » si elle a au moins une saison
VF et une saison VO. Sortie : tableau Markdown sur la sortie standard, et les ST FR complets manquants par saison selon Bazarr.
usage : python3 -I series_mixtes.py"""
import ast
import collections
import json
import sqlite3
import sys
import urllib.request

sys.path.insert(0, '/srv/media-stack/scripts')
sys.dont_write_bytecode = True
import langues_entendues as LE  # noqa: E402

SONARR = 'http://127.0.0.1:8989/api/v3'
DB = 'file:/srv/media-stack/config/bazarr/db/bazarr.db?mode=ro'
NEUTRES = {'', 'und', 'unknown'}


def cle(n):
    with open('/srv/media-stack/secrets/apps.env', encoding='utf-8') as f:
        for l in f:
            if l.startswith(n + '='):
                return l.split('=', 1)[1].strip()


def get(chemin, k):
    req = urllib.request.Request(SONARR + chemin, headers={'X-Api-Key': k})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def classe(langs):
    if not langs:
        return '?'
    if langs == {'fre'}:
        return 'VF'
    return 'MULTi' if 'fre' in langs else 'VO'


def main():
    k = cle('SONARR_API_KEY')
    etat = LE.charger()
    db = sqlite3.connect(DB, uri=True)
    bz = {}
    for eid, sid, saison, audio, manq, prof in db.execute(
            'select e.episode_file_id, e.sonarrSeriesId, e.season, e.audio_language, e.missing_subtitles, s.profileId '
            'from table_episodes e join table_shows s using(sonarrSeriesId)'):
        bz[eid] = (audio, manq, prof)
    print('| Série (Sonarr) | Profil Bazarr | Saisons VF | Saisons VO | Saisons MULTi / ? | ST FR complet réclamé (épisodes VF / VO) |')
    print('|---|---|---|---|---|---|')
    for s in sorted(get('/series', k), key=lambda x: x['title']):
        g = {x.lower() for x in s.get('genres') or []}
        if g & {'animation', 'anime'} and ((s.get('originalLanguage') or {}).get('name') or '').lower() == 'japanese':
            continue
        par_saison = collections.defaultdict(set)
        fr_vf = fr_vo = 0
        prof = None
        cls_fichier = {}
        for f in get(f'/episodefile?seriesId={s["id"]}', k):
            ent = LE.langues_fichier(etat, f['path'], f['size'])
            if ent is not None:
                langs = {LE.code3(x) for x in ent}
            else:
                langs = {LE.code3(x.strip()) for x in ((f.get('mediaInfo') or {}).get('audioLanguages') or '').split('/')} - NEUTRES - {''}
                if not langs and f['id'] in bz:
                    langs = {LE.code3(x) for x in ast.literal_eval(bz[f['id']][0] or '[]') if x and x != 'Unknown'}
            c = classe(langs)
            par_saison[f['seasonNumber']].add(c)
            cls_fichier[f['id']] = c
            if f['id'] in bz:
                audio, manq, prof = bz[f['id']]
                if "'fr'" in (manq or ''):
                    if c == 'VF':
                        fr_vf += 1
                    elif c == 'VO':
                        fr_vo += 1
        sais = {n: (lambda cs: cs.pop() if len(cs) == 1 else 'mêlée')(set(c)) for n, c in par_saison.items()}
        vf = sorted(n for n, c in sais.items() if c == 'VF')
        vo = sorted(n for n, c in sais.items() if c == 'VO')
        mel = sorted(n for n, c in sais.items() if c not in ('VF', 'VO'))
        dans_saison = any({'VF', 'VO'} <= set(c) for c in par_saison.values())
        if (vf and vo) or dans_saison:
            print(f'| {s["title"]} ({s["id"]}) | {prof} | {",".join(map(str, vf)) or "-"} | {",".join(map(str, vo)) or "-"} | '
                  f'{",".join(f"{n}:{sais[n]}" for n in mel) or "-"} | {fr_vf} / {fr_vo} |')


if __name__ == '__main__':
    main()
