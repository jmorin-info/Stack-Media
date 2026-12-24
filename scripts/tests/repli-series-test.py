#!/usr/bin/env python3
"""Tests HORS LIGNE de scripts/qualite/repli-series.py (repli-series-20261222).

Faux Sonarr : petit serveur HTTP sur 127.0.0.1 (port libre) qui sert /series, /qualityprofile, /queue, /wanted/missing, /episode,
/release (GET) et enregistre les prises (POST /release). Faux Prowlarr : base prowlarr.db temporaire (table History) lue par le
vrai budget de requetes (qualite_lib.budget_requetes). Cache AllDebrid, quota de prises, ntfy, pause entre recherches et minuterie
de greys-saisons : remplaces par des fonctions locales. Aucun acces a la vraie pile, a AllDebrid, a ntfy ni a la box ;
tout est ecrit dans un dossier temporaire. Lancement : python3 -I repli-series-test.py (code 0 = tout vert)."""
import datetime, http.server, importlib.util, json, os, shutil, socketserver, sqlite3, sys, tempfile, threading, urllib.parse

TMP = tempfile.mkdtemp(prefix='repli-series-test-')
os.environ['REPLI_SERIES_DONNEES'] = TMP
os.environ['REPLI_SERIES_VERROU'] = TMP + '/verrou'
sys.dont_write_bytecode = True
QUALITE = '/srv/media-stack/scripts/qualite'
sys.path.insert(0, QUALITE)

NOW = datetime.datetime.now(datetime.timezone.utc)


def iso(d):
    return d.strftime('%Y-%m-%dT%H:%M:%SZ')


def il_y_a(h):
    return iso(NOW - datetime.timedelta(hours=h))


# ------------------------------------------------------------------ faux Sonarr
class Faux:
    def __init__(self):
        self.series, self.episodes, self.queue, self.releases, self.posts, self.recherches = {}, {}, [], {}, [], []

    def serie(self, sid, titre, langue='English', genres=('Drama',), annee=2015, profil=8, chemin='/data/library/tv', type_='standard', tags=()):
        self.series[sid] = {'id': sid, 'title': titre, 'originalLanguage': {'name': langue}, 'genres': list(genres), 'year': annee,
                            'qualityProfileId': profil, 'path': '%s/%s' % (chemin, titre), 'seriesType': type_, 'monitored': True,
                            'tags': list(tags), 'images': [], 'tmdbId': sid * 10}

    def ep(self, eid, sid, s, e, air_h, fichier=None, monitored=True):
        self.episodes[eid] = {'id': eid, 'seriesId': sid, 'seasonNumber': s, 'episodeNumber': e, 'airDateUtc': il_y_a(air_h),
                              'monitored': monitored, 'hasFile': bool(fichier), 'episodeFileId': fichier or 0}


F = Faux()


class Gestion(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def repondre(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        p = u.path.replace('/api/v3', '')
        if p == '/series':
            return self.repondre(list(F.series.values()))
        if p == '/qualityprofile':
            return self.repondre([{'id': 8, 'name': 'WEB-DL 1080p VO'}, {'id': 11, 'name': 'Local (sans mise à niveau)'},
                                  {'id': 9, 'name': 'Anime VO (MULTi/VOSTFR)'}])
        if p == '/queue':
            return self.repondre({'records': F.queue})
        if p == '/wanted/missing':
            rec = [dict(e) for e in F.episodes.values() if e['monitored'] and not e['hasFile'] and e['airDateUtc'] <= iso(NOW)
                   and F.series[e['seriesId']]['monitored']]
            return self.repondre({'records': rec, 'totalRecords': len(rec)})
        if p == '/episode':
            return self.repondre([e for e in F.episodes.values() if e['seriesId'] == int(q['seriesId'])])
        if p == '/release':
            cle = ('ep', int(q['episodeId'])) if 'episodeId' in q else ('saison', int(q['seriesId']), int(q['seasonNumber']))
            F.recherches.append(cle)
            return self.repondre(F.releases.get(cle, []))
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0)
        corps = json.loads(self.rfile.read(n) or b'null')
        F.posts.append(corps)
        self.repondre({})


serveur = socketserver.TCPServer(('127.0.0.1', 0), Gestion)
threading.Thread(target=serveur.serve_forever, daemon=True).start()
PORT = serveur.server_address[1]
os.environ['REPLI_SERIES_SONARR'] = 'http://127.0.0.1:%d/api/v3' % PORT

spec = importlib.util.spec_from_file_location('repli_series', QUALITE + '/repli-series.py')
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)
Q = R.Q

# ------------------------------------------------------------------ faux Prowlarr (budget de requetes) et autres remplacements
DB = TMP + '/prowlarr.db'
con = sqlite3.connect(DB)
con.execute('CREATE TABLE History (Id INTEGER PRIMARY KEY, IndexerId INTEGER, Date TEXT, EventType INTEGER, Data TEXT)')
con.commit()
con.close()
Q.PROWLARR_DB = DB
CACHE = {}
NOTIFS = []
QUOTA_OK = [True]
GREYS = [False]
R.CACHE = lambda h: CACHE.get(h)
R.QUOTA = lambda rad, son, idx: (QUOTA_OK[0], 0)
R.PAUSE = lambda: None
R.INDISPONIBLES = lambda api: set()
R.NOTIFIER = lambda titre, message, serie: NOTIFS.append((titre, message))
R.greys_actif = lambda: GREYS[0]
R.SERIES_MONTEE = TMP + '/series-montee.json'
R.HORS_CACHE = TMP + '/hors-cache.json'
json.dump({'recentes': {}, 'episodes': {}}, open(R.SERIES_MONTEE, 'w'))
json.dump({'liste': {}, 'pauses': {}}, open(R.HORS_CACHE, 'w'))
R.CM.FICHIER = TMP + '/choix.json'                       # « garder mon choix » (faux fichier de la page)
json.dump({}, open(R.CM.FICHIER, 'w'))
SON = R.Api(os.environ['REPLI_SERIES_SONARR'], 'faux')
RAD = R.Api('http://127.0.0.1:9/api/v3', 'faux')        # jamais appele (quota remplace)

N = [0, 0]


def ok(cond, nom):
    N[0] += 1
    if cond:
        print('[OK] ' + nom)
    else:
        N[1] += 1
        print('[KO] ÉCHEC : ' + nom)


def rel(titre, sid, eps, approuvee=True, rejets=(), qualite='WEBDL-1080p', res=1080, langues=('English',), cfs=(), score=0, h='',
        indexeur='C411 (Prowlarr)', taille=2e9):
    return {'title': titre, 'guid': 'guid-' + titre, 'indexerId': 1, 'indexer': indexeur, 'protocol': 'torrent', 'size': taille,
            'quality': {'quality': {'name': qualite, 'resolution': res}}, 'languages': [{'name': l} for l in langues],
            'customFormats': [{'name': c} for c in cfs], 'customFormatScore': score, 'approved': approuvee, 'rejected': not approuvee,
            'rejections': list(rejets), 'infoHash': h, 'seeders': 10, 'mappedSeriesId': sid, 'releaseGroup': 'GRP',
            'mappedEpisodeInfo': [{'id': i} for i in eps], 'fullSeason': len(eps) > 1}


def remise_a_zero(etat=None):
    F.posts.clear(); F.recherches.clear(); NOTIFS.clear(); CACHE.clear(); QUOTA_OK[0] = True
    F.series.clear(); F.episodes.clear(); F.releases.clear(); F.queue.clear()
    if os.path.exists(R.ETAT):
        os.remove(R.ETAT)
    if etat:
        json.dump(etat, open(R.ETAT, 'w'))


def etat_vu(eids, depuis_h):
    """Etat initial : episodes vus pour la premiere fois il y a `depuis_h` heures."""
    return {'episodes': {str(i): {'serie': F.series[F.episodes[i]['seriesId']]['title'], 'sid': F.episodes[i]['seriesId'], 's': F.episodes[i]['seasonNumber'],
                                  'e': F.episodes[i]['episodeNumber'], 'diffusion': F.episodes[i]['airDateUtc'], 'premier_vu': il_y_a(depuis_h)} for i in eids},
            'unites': {}, 'series': {}, 'jour': []}


def passe(simuler=False, filtre=None, forcer=None, t=None):
    return R.passe_avec(SON, RAD, simuler, filtre, forcer, t)


REJ_SCORE = 'Custom Formats FastSUB, Language: Not French, VOSTFR have score -9500 below Series profile minimum -400'
REJ_TAILLE = '1.0 GB is smaller than minimum allowed 2.1 GB (for 43min)'

# ------------------------------------------------------------------ 1. niveau 0 : seulement la version acceptee par le profil, en cache
remise_a_zero()
F.serie(1, 'Serie Reelle')
F.ep(101, 1, 1, 1, 30)
F.releases[('ep', 101)] = [rel('Reelle.S01E01.VOSTFR.FASTSUB.1080p.WEB', 1, [101], False, [REJ_SCORE], cfs=['FastSUB'], score=-9500, h='aa'),
                           rel('Reelle.S01E01.1080p.WEB-DL-GRP', 1, [101], h='bb', score=1700)]
CACHE.update({'aa': True, 'bb': True})
passe()
ok([p['title'] for p in F.posts] == ['Reelle.S01E01.1080p.WEB-DL-GRP'], 'niveau 0 : la release acceptee par le profil et en cache est prise')
ok(not NOTIFS, 'niveau 0 : pas de notification de repli')
e = json.load(open(R.ETAT))
ok(e['episodes']['101']['pris']['groupe'] == 'profil', 'etat : prise « profil » notee')

# ------------------------------------------------------------------ 2. niveau 0 : rien de conforme en cache -> on attend (pas de repli avant 24 h)
remise_a_zero()
F.serie(1, 'Serie Reelle', chemin='/data/trident/series')
F.ep(101, 1, 1, 1, 10)
F.releases[('ep', 101)] = [rel('Reelle.S01E01.VOSTFR.FASTSUB.1080p.WEB', 1, [101], False, [REJ_SCORE], cfs=['FastSUB'], score=-9500, h='aa'),
                           rel('Reelle.S01E01.1080p.WEB-DL-GRP', 1, [101], h='bb', score=1700)]
CACHE.update({'aa': True, 'bb': False})
passe()
ok(F.posts == [], 'niveau 0 : la version FastSUB en cache n\'est pas prise avant 24 h')
ok(F.recherches == [('ep', 101)], 'niveau 0 : une recherche faite')

# ------------------------------------------------------------------ 3. niveau 1 : repli en cache, langue stricte, notification
remise_a_zero()
F.serie(1, 'Serie Reelle')
F.ep(101, 1, 1, 1, 30)
F.releases[('ep', 101)] = [rel('Reelle.S01E01.FRENCH.1080p.WEB-DL', 1, [101], False, ['Custom Formats Language: Not Original have score -300 below Series profile minimum -200'],
                               langues=('French',), score=-300, h='vf'),
                           rel('Reelle.S01E01.VOSTFR.FASTSUB.1080p.WEB', 1, [101], False, [REJ_SCORE], cfs=['FastSUB'], score=-9500, h='aa'),
                           rel('Reelle.S01E01.1080p.WEB-DL-GRP', 1, [101], h='bb', score=1700),
                           rel('Reelle.S01E01.720p.HDTV.CAMRIP', 1, [101], False, ['Unknown quality'], qualite='SDTV', res=480, h='sd')]
CACHE.update({'aa': True, 'bb': False, 'vf': True, 'sd': True})
remise = etat_vu([101], 30)
json.dump(remise, open(R.ETAT, 'w'))
passe()
ok([p['title'] for p in F.posts] == ['Reelle.S01E01.VOSTFR.FASTSUB.1080p.WEB'], 'niveau 1 : la VOSTFR FastSUB en cache est prise (VF seule et SD ecartees)')
ok(len(NOTIFS) == 1 and 'version de repli' in NOTIFS[0][0], 'niveau 1 : une notification « version de repli »')
e = json.load(open(R.ETAT))
ok(e['episodes']['101']['pris']['groupe'] == 'repli' and e['episodes']['101']['pris']['niveau'] == 1, 'etat : version de repli de niveau 1 notee')

# ------------------------------------------------------------------ 4. niveau 2 : VF seule d'une serie etrangere, en dernier recours
remise_a_zero()
F.serie(1, 'Serie Reelle')
F.ep(101, 1, 1, 1, 100)
F.releases[('ep', 101)] = [rel('Reelle.S01E01.FRENCH.1080p.WEB-DL', 1, [101], False, ['Custom Formats Language: Not Original have score -500 below Series profile minimum -400'],
                               langues=('French',), score=-500, h='vf'),
                           rel('Reelle.S01E01.1080p.WEB-DL-GRP', 1, [101], h='bb', score=1700)]
CACHE.update({'bb': False, 'vf': True})
json.dump(etat_vu([101], 30), open(R.ETAT, 'w'))
passe()
ok(F.posts == [], 'niveau 1 (30 h) : VF seule refusee')
json.dump(etat_vu([101], 80), open(R.ETAT, 'w'))
F.posts.clear()
passe()
ok([p['title'] for p in F.posts] == ['Reelle.S01E01.FRENCH.1080p.WEB-DL'], 'niveau 2 (80 h) : VF seule acceptee en dernier recours')

# ------------------------------------------------------------------ 5. jamais hors cache, jamais sans infohash en repli
remise_a_zero()
F.serie(1, 'Serie Reelle')
F.ep(101, 1, 1, 1, 100)
F.releases[('ep', 101)] = [rel('Reelle.S01E01.x265.1080p', 1, [101], False, [REJ_TAILLE], h='hc'),
                           rel('Reelle.S01E01.LQ.1080p', 1, [101], False, [REJ_TAILLE], h='', indexeur='TorrentLeech (Prowlarr)')]
CACHE.update({'hc': False})
json.dump(etat_vu([101], 100), open(R.ETAT, 'w'))
passe()
ok(F.posts == [], 'repli : ni release hors cache, ni release sans infohash')
e = json.load(open(R.ETAT))
ok('hors cache' in (e['unites']['1:1:1'].get('raison') or ''), 'raison notee : hors cache')

# ------------------------------------------------------------------ 6. pack de saison en cache prefere ; pack couvrant un episode present refuse
remise_a_zero()
F.serie(2, 'Serie Packs')
for i in range(1, 5):
    F.ep(200 + i, 2, 1, i, 500)
F.ep(205, 2, 2, 1, 400, fichier=55)
F.ep(206, 2, 2, 2, 400)
F.releases[('saison', 2, 1)] = [rel('Packs.S01E0%d.1080p' % i, 2, [200 + i], False, [REJ_TAILLE], h='e%d' % i) for i in range(1, 5)] + \
    [rel('Packs.S01.1080p.BluRay-GRP', 2, [201, 202, 203, 204], False, [REJ_TAILLE], qualite='Bluray-1080p', h='pk')]
F.releases[('ep', 206)] = [rel('Packs.S02.1080p.WEB', 2, [205, 206], False, [REJ_TAILLE], h='p2')]
CACHE.update({'e1': True, 'e2': True, 'e3': True, 'e4': True, 'pk': True, 'p2': True})
json.dump(etat_vu([201, 202, 203, 204, 206], 30), open(R.ETAT, 'w'))
passe()
ok([p['title'] for p in F.posts] == ['Packs.S01.1080p.BluRay-GRP'], 'saison : le pack en cache passe avant les 4 episodes isoles (une seule prise)')
ok(('saison', 2, 1) in F.recherches and ('ep', 206) in F.recherches, 'une recherche par saison (2 manquants et plus), par episode sinon')
ok(all(p['title'] != 'Packs.S02.1080p.WEB' for p in F.posts), 'pack couvrant un episode deja present : refuse (aucun remplacement)')

# ------------------------------------------------------------------ 7. anime : piste japonaise obligatoire, recherche par episode, 1 par passage
remise_a_zero()
F.serie(3, 'Anime Test', langue='Japanese', genres=('Animation', 'Anime'), type_='anime', profil=9, chemin='/data/trident/series')
F.ep(301, 3, 1, 5, 200)
F.ep(302, 3, 1, 6, 200)
F.releases[('ep', 301)] = [rel('Anime.Test.E05.VF.1080p', 3, [301], False, [REJ_TAILLE], langues=('French',), h='vf'),
                           rel('Anime.Test.E05.MULTI.DUB.1080p', 3, [301], False, [REJ_TAILLE], langues=('English',), cfs=['Dubs Only'], h='dub'),
                           rel('[Fansub] Anime Test - 05 VOSTFR 1080p', 3, [301], False, ['Not enough seeders: 0. Minimum seeders: 1'], langues=('Japanese',), h='fs')]
F.releases[('ep', 302)] = [rel('[Fansub] Anime Test - 06 VOSTFR 1080p', 3, [302], False, ['Not enough seeders: 0. Minimum seeders: 1'], langues=('Japanese',), h='fs6')]
CACHE.update({'vf': True, 'dub': True, 'fs': True, 'fs6': True})
json.dump(etat_vu([301, 302], 100), open(R.ETAT, 'w'))
passe()
ok(len(F.recherches) == 1 and F.recherches[0][0] == 'ep', 'anime : une seule recherche par passage, par episode')
ok([p['title'] for p in F.posts] in (['[Fansub] Anime Test - 05 VOSTFR 1080p'], ['[Fansub] Anime Test - 06 VOSTFR 1080p']),
   'anime : la VOSTFR japonaise en cache est prise ; VF et doublage seul ecartes meme au niveau 2')

# ------------------------------------------------------------------ 8. dessin anime occidental : MULTi au niveau 1, VO seule au niveau 2 ; serie francaise : VF
remise_a_zero()
F.serie(4, 'Dessin Test', genres=('Animation', 'Family'))
F.ep(401, 4, 1, 1, 100)
F.releases[('ep', 401)] = [rel('Dessin.S01E01.1080p.WEB', 4, [401], False, [REJ_TAILLE], h='vo')]
CACHE.update({'vo': True})
json.dump(etat_vu([401], 30), open(R.ETAT, 'w'))
passe()
ok(F.posts == [], 'dessin anime, niveau 1 : VO seule refusee (MULTi exige)')
json.dump(etat_vu([401], 80), open(R.ETAT, 'w'))
passe()
ok([p['title'] for p in F.posts] == ['Dessin.S01E01.1080p.WEB'], 'dessin anime, niveau 2 : VO seule acceptee')
remise_a_zero()
F.serie(5, 'Serie Francaise', langue='French')
F.ep(501, 5, 1, 1, 100)
F.releases[('ep', 501)] = [rel('Francaise.S01E01.VOSTFR.1080p', 5, [501], False, [REJ_TAILLE], langues=('English',), h='vost')]
CACHE.update({'vost': True})
json.dump(etat_vu([501], 100), open(R.ETAT, 'w'))
passe()
ok(F.posts == [], 'serie francaise : jamais sans VF, meme au niveau 2')

# ------------------------------------------------------------------ 9. perimetre : Local, rapatriement (L'Attaque des Titans), series-montee, Grey's, episode du jour
remise_a_zero()
F.serie(6, 'Locale', profil=11)
F.ep(601, 6, 1, 1, 100)
F.serie(7, 'Attack on Titan', langue='Japanese', genres=('Anime',), type_='anime', profil=9)
F.ep(701, 7, 4, 1, 100)
F.serie(8, 'Recente')
F.ep(801, 8, 3, 1, 100)
F.serie(79, "Grey's Anatomy")
F.ep(7901, 79, 16, 1, 1000)
F.serie(9, 'Du Jour')
F.ep(901, 9, 1, 1, 8)
json.dump({'recentes': {'8': {'titre': 'Recente', 'saison': 3}}, 'episodes': {}}, open(R.SERIES_MONTEE, 'w'))
GREYS[0] = True
_, unites, ecartes = passe()
motifs = {ep['id']: m for s, ep, m in ecartes}
ok(set(motifs) == {601, 701, 801, 7901}, 'perimetre : Local, L\'Attaque des Titans, saison de series-montee et saison de greys-saisons ecartees')
ok(F.recherches == [] and F.posts == [], 'perimetre : aucune recherche (episode du jour < 24 h laisse a episodes-recents)')
GREYS[0] = False
json.dump({'recentes': {'8': {'titre': 'Recente', 'saison': 3, 'etat': 'aucune'}}, 'episodes': {}}, open(R.SERIES_MONTEE, 'w'))
_, unites, ecartes = passe(simuler=True)
ok('8:3:1' in unites and '79:16:1' in unites, 'series-montee conclu « aucune » et greys-saisons termine : le repli reprend la main')
json.dump({'recentes': {}, 'episodes': {}}, open(R.SERIES_MONTEE, 'w'))

# ------------------------------------------------------------------ 10. frequence : pas de nouvelle recherche avant 12 h ; plafond par passage
remise_a_zero()
F.serie(1, 'Serie Reelle')
F.ep(101, 1, 1, 1, 30)
passe()
n1 = len(F.recherches)
passe()
ok(n1 == 1 and len(F.recherches) == 1, 'frequence : pas de deuxieme recherche du meme episode dans les 12 h')
passe(t=NOW + datetime.timedelta(hours=13))
ok(len(F.recherches) == 2, 'frequence : nouvelle recherche apres 12 h')
remise_a_zero()
for k in range(10):
    F.serie(20 + k, 'Serie %d' % k)
    F.ep(2000 + k, 20 + k, 1, 1, 30)
passe()
ok(len(F.recherches) == R.MAX_RECHERCHES_PASSE, 'plafond : %d recherches par passage au plus' % R.MAX_RECHERCHES_PASSE)

# ------------------------------------------------------------------ 11. budget des indexeurs (faux Prowlarr) et quota de prises
remise_a_zero()
F.serie(1, 'Serie Reelle')
F.ep(101, 1, 1, 1, 30)
con = sqlite3.connect(DB)
heure = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=5)).strftime('%Y-%m-%d %H:%M:%S')
con.executemany('INSERT INTO History (IndexerId, Date, EventType, Data) VALUES (?,?,?,?)', [(2, heure, 2, '{}')] * 149)
con.commit()
passe()
ok(F.recherches == [], 'budget : 149 requetes C411 dans l\'heure (faux Prowlarr) -> aucune recherche')
con.execute('DELETE FROM History')
con.commit()
con.close()
remise_a_zero()
F.serie(1, 'Serie Reelle')
F.ep(101, 1, 1, 1, 30)
F.releases[('ep', 101)] = [rel('Reelle.S01E01.1080p.WEB-DL-GRP', 1, [101], h='bb')]
CACHE.update({'bb': True})
QUOTA_OK[0] = False
passe()
ok(F.posts == [], 'quota de prises atteint : rien n\'est envoye')

# ------------------------------------------------------------------ 12. essai « a l'aveugle » (TorrentLeech sans infohash) : apres le repli en cache, une fois
remise_a_zero()
F.serie(1, 'Serie Reelle')
F.ep(101, 1, 1, 1, 30)
F.releases[('ep', 101)] = [rel('Reelle.S01E01.1080p.WEB-DL-TL1', 1, [101], h='', indexeur='TorrentLeech (Prowlarr)', score=1700),
                           rel('Reelle.S01E01.1080p.WEB-DL-TL2', 1, [101], h='', indexeur='TorrentLeech (Prowlarr)')]
passe()
ok([p['title'] for p in F.posts] == ['Reelle.S01E01.1080p.WEB-DL-TL1'], 'profil sans infohash : un seul essai (Decypharr refuse s\'il est hors cache)')
remise_a_zero()
F.serie(1, 'Serie Reelle')
F.ep(101, 1, 1, 1, 30)
F.releases[('ep', 101)] = [rel('Reelle.S01E01.1080p.WEB-DL-TL1', 1, [101], h='', indexeur='TorrentLeech (Prowlarr)', score=1700),
                           rel('Reelle.S01E01.VOSTFR.FASTSUB.1080p.WEB', 1, [101], False, [REJ_SCORE], cfs=['FastSUB'], h='aa')]
CACHE.update({'aa': True})
json.dump(etat_vu([101], 30), open(R.ETAT, 'w'))
passe()
ok([p['title'] for p in F.posts] == ['Reelle.S01E01.VOSTFR.FASTSUB.1080p.WEB'], 'niveau 1 : le repli verifie en cache passe avant l\'essai a l\'aveugle')

# ------------------------------------------------------------------ 13. suivi : version de repli arrivee, remplacee seulement par une release acceptee par le profil
remise_a_zero()
F.serie(1, 'Serie Reelle')
F.ep(101, 1, 1, 1, 30)
F.ep(102, 1, 1, 2, 30, fichier=77)
F.releases[('ep', 101)] = [rel('Reelle.S01E01.VOSTFR.FASTSUB.1080p.WEB', 1, [101], False, [REJ_SCORE], cfs=['FastSUB'], h='aa')]
CACHE.update({'aa': True})
json.dump(etat_vu([101], 30), open(R.ETAT, 'w'))
passe()
ok(len(F.posts) == 1, 'suivi : version de repli prise')
F.episodes[101].update(hasFile=True, episodeFileId=99)
F.releases[('saison', 1, 1)] = [rel('Reelle.S01.1080p.WEB-DL', 1, [101, 102], h='pk'),
                                rel('Reelle.S01E01.1080p.WEB-DL.LQ', 1, [101], False, [REJ_TAILLE], h='lq'),
                                rel('Reelle.S01E01.1080p.WEB-DL-NOTAG', 1, [101], h='ok')]
CACHE.update({'pk': True, 'lq': True, 'ok': True})
F.posts.clear()
passe(t=NOW + datetime.timedelta(hours=1))
e = json.load(open(R.ETAT))
ok(e['episodes']['101']['pris'].get('fichier_id') == 99 and F.posts == [], 'suivi : fichier de repli note, pas de recherche avant 48 h')
passe(t=NOW + datetime.timedelta(hours=50))
ok([p['title'] for p in F.posts] == ['Reelle.S01E01.1080p.WEB-DL-NOTAG'], 'suivi (48 h) : seule une release acceptee par le profil, sans toucher a l\'episode present')
F.episodes[101].update(episodeFileId=100)
passe(t=NOW + datetime.timedelta(hours=51))
e = json.load(open(R.ETAT))
ok('101' not in e['episodes'], 'suivi : fin du suivi quand le fichier a change')

# ------------------------------------------------------------------ 14. SD : seulement niveau 2 et serie d'avant 2008
remise_a_zero()
F.serie(1, 'Vieille Serie', annee=1995)
F.ep(101, 1, 1, 1, 100000)
F.releases[('ep', 101)] = [rel('Vieille.S01E01.DVDRip', 1, [101], False, ['DVD is not wanted in profile'], qualite='DVD', res=480, h='dvd')]
CACHE.update({'dvd': True})
json.dump(etat_vu([101], 30), open(R.ETAT, 'w'))
passe()
ok(F.posts == [], 'SD : refusee au niveau 1')
json.dump(etat_vu([101], 80), open(R.ETAT, 'w'))
passe()
ok([p['title'] for p in F.posts] == ['Vieille.S01E01.DVDRip'], 'SD : DVD accepte au niveau 2 pour une serie de 1995')
remise_a_zero()
F.serie(1, 'Serie Recente HD', annee=2015)
F.ep(101, 1, 1, 1, 100)
F.releases[('ep', 101)] = [rel('Recente.S01E01.DVDRip', 1, [101], False, ['DVD is not wanted in profile'], qualite='DVD', res=480, h='dvd')]
CACHE.update({'dvd': True})
json.dump(etat_vu([101], 80), open(R.ETAT, 'w'))
passe()
ok(F.posts == [], 'SD : jamais pour une serie de 2015')

# ------------------------------------------------------------------ 15. « garder mon choix » : episode et saison jamais touches
remise_a_zero()
F.serie(2, 'Serie Packs')
for i in range(1, 4):
    F.ep(200 + i, 2, 1, i, 500)
F.ep(210, 2, 2, 1, 500)
F.releases[('saison', 2, 1)] = [rel('Packs.S01.1080p.BluRay-GRP', 2, [201, 202, 203], h='pk'),
                                rel('Packs.S01E01.1080p', 2, [201], h='e1'), rel('Packs.S01E03.1080p', 2, [203], h='e3')]
F.releases[('ep', 210)] = [rel('Packs.S02E01.1080p', 2, [210], h='s2')]
CACHE.update({'pk': True, 'e1': True, 'e3': True, 's2': True})
json.dump({'tv:2:1:2': {'titre': 'Serie Packs'}, 'tv:2:2': {'titre': 'Serie Packs'}}, open(R.CM.FICHIER, 'w'))
_, unites, ecartes = passe()
garde = {ep['id'] for s_, ep, m in ecartes if 'garder mon choix' in m}
ok(garde == {202, 210}, 'garder mon choix : episode S01E02 et saison S02 ecartes')
ok('Packs.S01.1080p.BluRay-GRP' not in [p['title'] for p in F.posts] and sorted(p['title'] for p in F.posts) == ['Packs.S01E01.1080p', 'Packs.S01E03.1080p'],
   'garder mon choix : le pack qui couvrirait l\'episode garde est refuse, les episodes isoles sont pris')
ok(('ep', 210) not in F.recherches, 'garder mon choix : aucune recherche pour la saison gardee')
remise_a_zero()
F.serie(1, 'Serie Reelle')
F.ep(101, 1, 1, 1, 30, fichier=99)
json.dump({'episodes': {'101': {'serie': 'Serie Reelle', 'sid': 1, 's': 1, 'e': 1, 'diffusion': il_y_a(30), 'premier_vu': il_y_a(30),
                                'pris': {'date': il_y_a(60), 'groupe': 'repli', 'fichier_id': 99, 'release': 'x'}}}, 'unites': {}, 'series': {}, 'jour': []},
          open(R.ETAT, 'w'))
json.dump({'tv:1:1:1': {'titre': 'Serie Reelle'}}, open(R.CM.FICHIER, 'w'))
passe()
e = json.load(open(R.ETAT))
ok('101' not in e['episodes'] and F.recherches == [], 'garder mon choix : le suivi d\'une version de repli s\'arrete, aucune recherche')
json.dump({}, open(R.CM.FICHIER, 'w'))

# ------------------------------------------------------------------ 16. simulation : rien n'est envoye ni ecrit
remise_a_zero()
F.serie(1, 'Serie Reelle')
F.ep(101, 1, 1, 1, 30)
F.releases[('ep', 101)] = [rel('Reelle.S01E01.1080p.WEB-DL-GRP', 1, [101], h='bb')]
CACHE.update({'bb': True})
passe(simuler=True)
ok(F.posts == [] and not os.path.exists(R.ETAT), '--simuler : aucune prise, aucun etat ecrit')

serveur.shutdown()
shutil.rmtree(TMP, ignore_errors=True)
print('%d verifications, %d en echec' % (N[0], N[1]))
sys.exit(1 if N[1] else 0)
