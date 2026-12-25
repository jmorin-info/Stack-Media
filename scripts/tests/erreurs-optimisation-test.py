#!/usr/bin/env python3
"""erreurs-optimisation-20261225 (zone qualité) : F4 (clé de Prowlarr hors du journal de Sonarr), prise d'une version (trois essais,
correspondance de la sortie, cas réel : un épisode de Hanna). Hors ligne."""
import importlib.util, json, os, sys, tempfile
D = tempfile.mkdtemp()
os.environ.setdefault('QUALITE_DONNEES', D); os.environ['VERSIONS_DONNEES'] = D
sys.path.insert(0, '/srv/media-stack/scripts/qualite'); sys.path.insert(0, '/srv/media-stack/scripts')
ok = ko = 0
def v(m, c, i=''):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', m, i)
import ameliorer as A
l = A.lien_sans_cle('ABCDEF0123456789ABCDEF0123456789ABCDEF01', 'Hanna.S01.2160p-G')
v('F4 : lien poussé = aimant sur le hash, sans adresse ni clé', l.startswith('magnet:?xt=urn:btih:abcdef01') and 'apikey' not in l and 'http' not in l, l)
src = open('/srv/media-stack/scripts/qualite/ameliorer.py').read()
v('F4 : plus d\'adresse Prowlarr dans la poussée', "replace('http://127.0.0.1:9696', 'http://prowlarr:9696')" not in src and "lien_sans_cle(h, x['title'])" in src)
envoye = []
class Faux:
    def __call__(self, m, p, corps=None, **k):
        if m == 'GET' and p.startswith('/episode'): return []
        envoye.append(corps); return [{'approved': True}]
r = {'infoHash': 'ab' * 20, '_push': {'title': 'X.S01-G', 'downloadUrl': 'http://prowlarr:9696/2/download?apikey=SECRET&link=z', 'protocol': 'torrent'}}
A.pousser_release(Faux(), {'id': 1}, 1, r)
v('F4 : garde finale, une adresse avec clé n\'est jamais poussée', envoye and 'SECRET' not in json.dumps(envoye) and envoye[0]['downloadUrl'].startswith('magnet:'), envoye)
s = importlib.util.spec_from_file_location('vp', '/srv/media-stack/scripts/versions-prendre.py'); VP = importlib.util.module_from_spec(s)
sys.argv = ['x']; s.loader.exec_module(VP)
VP.FILE = D; VP.notifier = lambda *a, **k: None
hanna = {'id': 't1', 'action': 'prendre', 'genre': 'tv', 'arr_id': 16, 's': 1, 'e': 8, 'tmdb': '54155', 'titre': 'Hanna'}
faux = {'series': {}, 'parsedEpisodeInfo': {'seasonNumber': 1, 'episodeNumbers': [8], 'seriesTitle': 'La ville nous appartient'}}   # réponse de /parse
r = VP.correspond(faux, hanna)
v('cas réel : Hanna S01E08 avec la sortie de « La ville nous appartient » : refusée', r == (False, "cette version est celle d'une autre série (« La ville nous appartient »)"), r)
bon = {'series': {'id': 16, 'title': 'Hanna', 'tmdbId': 54155}, 'parsedEpisodeInfo': {'seasonNumber': 1, 'episodeNumbers': [8]}}
v('la bonne sortie passe', VP.correspond(bon, hanna) == (True, ''))
v('autre épisode refusé', VP.correspond(dict(bon, parsedEpisodeInfo={'seasonNumber': 1, 'episodeNumbers': [9]}), hanna)[0] is False)
v('autre saison refusée', VP.correspond(dict(bon, parsedEpisodeInfo={'seasonNumber': 2, 'episodeNumbers': [8]}), hanna)[0] is False)
film = {'genre': 'movie', 'arr_id': 5, 'tmdb': '99'}
v('film : autre film refusé', VP.correspond({'movie': {'id': 6, 'tmdbId': 100, 'title': 'Autre'}}, film)[0] is False and VP.correspond({'movie': {'id': 5, 'tmdbId': 99}}, film)[0])
class E404(Exception):
    code = 404
t = dict(hanna, etat='demande')
fin = [VP.compter_erreur(t, E404()) for _ in range(3)]
v('404 : deux nouveaux essais puis échec au troisième (plus de reprise sans fin)', fin == [False, False, True] and t['etat'] == 'echec' and '3 essais' in t['message'], t)
v('ticket en échec : sorti des tickets actifs', 'echec' in VP.FINIS)
print('erreurs-optimisation : %d vérifications, %d échec(s)' % (ok + ko, ko)); sys.exit(1 if ko else 0)
