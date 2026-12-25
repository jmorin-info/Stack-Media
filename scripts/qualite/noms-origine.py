#!/usr/bin/env python3
"""lexique-equipes-20261225 : garder le NOM D'ORIGINE et l'ÉQUIPE de chaque fichier importé (films et épisodes), lus en LECTURE dans
Radarr / Sonarr : historique d'import (sourceTitle, releaseGroup, fileId), puis le nom de scène et le chemin d'origine du fichier.
Avant : l'équipe n'était connue que pour 155 films sur 1 078 (nom de fichier rangé sans équipe). Rattrapage complet à chaque passage,
sans requête d'indexeur. Sortie : config/qualite/noms-origine.json {"films": {fileId: {nom, equipe, source}}, "episodes": {...}}.
Usage : noms-origine.py --simuler | --appliquer"""
import json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qualite_lib as Q
SORTIE = os.environ.get('NO_SORTIE', Q.DONNEES + '/noms-origine.json')
RX_NOM = re.compile(r'(19|20)\d\d|S\d\dE\d\d', re.I)


def equipe_du_nom(nom):
    n = re.sub(r'\.(mkv|mp4|avi|m2ts|ts)$', '', os.path.basename(nom or '').strip(), flags=re.I)
    n = re.sub(r'\[[^\]]*\]$', '', n).strip()
    m = re.search(r'-([A-Za-z0-9][A-Za-z0-9_]{1,30})$', n)
    return m.group(1) if m else None


def historique_imports(arr, maxi=20000):
    """{fileId: (sourceTitle, releaseGroup)} depuis l'historique d'import (le plus récent gagne)."""
    out, page = {}, 1
    while True:
        h = arr('GET', '/history?pageSize=1000&page=%d&eventType=3&sortKey=date&sortDirection=descending' % page) or {}
        rec = h.get('records') or []
        for x in rec:
            d = x.get('data') or {}
            fid = d.get('fileId')
            if fid and str(fid) not in out:
                out[str(fid)] = (x.get('sourceTitle'), d.get('releaseGroup'))
        if not rec or page * 1000 >= min(h.get('totalRecords') or 0, maxi):
            return out
        page += 1


def fiche(f, hist):
    """Nom et équipe d'un fichier : historique d'import, puis nom de scène, puis chemin d'origine (s'il ressemble à un nom de version)."""
    st, rg = hist.get(str(f['id']), (None, None))
    orig = os.path.basename(f.get('originalFilePath') or '')
    orig = '' if '{tmdb-' in orig or '{tvdb-' in orig else orig      # nom déjà rangé par Radarr : pas un nom d'origine
    for nom, src in ((st, 'import'), (f.get('sceneName'), 'scene'), (orig if RX_NOM.search(orig) else None, 'origine')):
        if nom:
            return {'nom': re.sub(r'https?://\S+', '', nom)[:200], 'equipe': rg or f.get('releaseGroup') or equipe_du_nom(nom), 'source': src}
    if f.get('releaseGroup'):
        return {'nom': None, 'equipe': f['releaseGroup'], 'source': 'radarr'}
    return None


def calculer(radarr, sonarr):
    out = {'genere': time.strftime('%Y-%m-%dT%H:%M:%S'), 'films': {}, 'episodes': {}}
    hr = historique_imports(radarr)
    for m in radarr('GET', '/movie'):
        f = m.get('movieFile')
        if m.get('hasFile') and f:
            x = fiche(f, hr)
            if x:
                out['films'][str(f['id'])] = dict(x, tmdb=m.get('tmdbId'))
    hs = historique_imports(sonarr)
    for s in sonarr('GET', '/series'):
        for f in sonarr('GET', '/episodefile?seriesId=%d' % s['id']) or []:
            x = fiche(f, hs)
            if x:
                out['episodes'][str(f['id'])] = dict(x, serie=s.get('tvdbId'), saison=f.get('seasonNumber'))
    return out


def main(a):
    if not ({'--simuler', '--appliquer'} & set(a)):
        print(__doc__); return 2
    out = calculer(Q.Arr('radarr'), Q.Arr('sonarr'))
    for k in ('films', 'episodes'):
        v = out[k].values()
        print('%s : %d avec nom ou équipe, %d avec équipe' % (k, len(v), sum(1 for x in v if x.get('equipe'))))
    if '--appliquer' in a:
        tmp = SORTIE + '.tmp'
        json.dump(out, open(tmp, 'w'), ensure_ascii=False)
        os.replace(tmp, SORTIE)
        print('écrit : ' + SORTIE)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
