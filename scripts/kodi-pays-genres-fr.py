#!/usr/bin/env python3
"""Pays et genres en français dans la bibliothèque Kodi (vague 22/12/2026, lot 5) : « Japan » -> « Japon », « Drama » -> « Drame ».
Champs touchés : country (films) et genre (films, séries) UNIQUEMENT, par VideoLibrary.SetMovieDetails / SetTVShowDetails (jamais Clean, jamais l'état vu, ni les points de reprise,
ni les étiquettes). Les valeurs inconnues restent telles quelles. Journal d'avant : sauvegardes/kodi-pays-genres-fr/avant-<TS>.json.
  --simuler | --appliquer | --retour FICHIER_AVANT ; gardes : aucune lecture, IdleTime(120), KODI-VERROU.
Un nouvel import ou un rafraîchissement du scraper peut remettre l'anglais : relancer --appliquer (idempotent)."""
import importlib.util, json, os, sys, time
PILE = '/srv/media-stack'
s = importlib.util.spec_from_file_location('fr', PILE + '/plan/am6b/kit/tmdbh-fr/fr_format.py'); fr = importlib.util.module_from_spec(s); s.loader.exec_module(fr)
s = importlib.util.spec_from_file_location('uf', PILE + '/scripts/kodi-usb-fiches.py'); uf = importlib.util.module_from_spec(s); s.loader.exec_module(uf)
rpc = uf.rpc
PAYS = dict(fr._PAYS, **{'Hong Kong SAR China': 'Hong Kong', 'Northern Ireland': 'Irlande du Nord', 'Democratic Republic of the Congo (Kinshasa)': 'RD Congo',
                         'Macao SAR China': 'Macao', 'Palestinian Territories': 'Territoires palestiniens', 'Türkiye': 'Turquie'})
GENRES = {'Drama': 'Drame', 'Adventure': 'Aventure', 'Comedy': 'Comédie', 'Family': 'Familial', 'Fantasy': 'Fantastique', 'Kids': 'Enfants', 'Children': 'Enfants',
          'Horror': 'Horreur', 'Science Fiction': 'Science-Fiction', 'Sci-Fi & Fantasy': 'Science-Fiction & Fantastique', 'Mystery': 'Mystère', 'Documentary': 'Documentaire',
          'Mini-Series': 'Mini-série', 'History': 'Histoire', 'War': 'Guerre', 'Music': 'Musique', 'TV Movie': 'Téléfilm', 'Reality': 'Téléréalité', 'News': 'Actualités',
          'War & Politics': 'Guerre & Politique', 'Soap': 'Feuilleton', 'Talk': 'Talk-show'}
def tr(liste, table): 
    sortie = []
    for v in liste or []:
        n = table.get(v, v)
        if n not in sortie: sortie.append(n)
    return sortie
def libre():
    if rpc('Player.GetActivePlayers'): return False
    return rpc('XBMC.GetInfoBooleans', {'booleans': ['System.IdleTime(120)']})['System.IdleTime(120)']
def plan():
    p = []
    for m in rpc('VideoLibrary.GetMovies', {'properties': ['genre', 'country']}).get('movies', []):
        n = {'genre': tr(m.get('genre'), GENRES), 'country': tr(m.get('country'), PAYS)}
        av = {'genre': m.get('genre') or [], 'country': m.get('country') or []}
        if n != av: p.append(('movie', m['movieid'], av, n))
    for t in rpc('VideoLibrary.GetTVShows', {'properties': ['genre']}).get('tvshows', []):
        n = {'genre': tr(t.get('genre'), GENRES)}; av = {'genre': t.get('genre') or []}
        if n != av: p.append(('tvshow', t['tvshowid'], av, n))
    return p
def ecrire(genre, i, champs):
    m, k = ('VideoLibrary.SetMovieDetails', 'movieid') if genre == 'movie' else ('VideoLibrary.SetTVShowDetails', 'tvshowid')
    rpc(m, dict(champs, **{k: i}))
if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else '--simuler'
    if mode == '--retour':
        for g, i, av, n in json.load(open(sys.argv[2]))['plan']: ecrire(g, i, av)
        print('retour fait'); sys.exit(0)
    p = plan(); print(len(p), 'fiche(s) à franciser (pays/genres) :', sum(1 for x in p if x[0] == 'movie'), 'films,', sum(1 for x in p if x[0] == 'tvshow'), 'séries')
    for g, i, av, n in p[:6]: print('  ', g, i, av, '->', n)
    if mode == '--simuler': sys.exit(0)
    assert mode == '--appliquer'
    V = PILE + '/KODI-VERROU'
    t = time.time()
    while not libre():
        assert time.time() - t < 1200, 'box jamais libre'; time.sleep(15)
    fd = os.open(V, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, b'kodi-pays-genres-fr\n'); os.close(fd)
    try:
        d = PILE + '/sauvegardes/kodi-pays-genres-fr'; os.makedirs(d, exist_ok=True); f = '%s/avant-%s.json' % (d, time.strftime('%Y%m%d-%H%M%S'))
        json.dump({'plan': p}, open(f, 'w'), ensure_ascii=False); print('avant :', f, '; retour :', sys.argv[0], '--retour', f)
        for k, (g, i, av, n) in enumerate(p):
            if k % 25 == 0 and not libre(): print('télécommande reprise : arrêt propre à', k); break
            ecrire(g, i, n)
        print('fait')
    finally: os.remove(V)
