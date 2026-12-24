#!/usr/bin/env python3
"""Tests HORS LIGNE (anime-20261223) : budget commun des indexeurs et recherche des animés de scripts/qualite/ameliorer.py.

Faux Sonarr et faux Prowlarr = fonctions Python (aucun réseau) ; fausse base prowlarr.db (table History) lue par le vrai
qualite_lib.budget_requetes ; réservations, journal, état et base des tentatives dans un dossier temporaire ; cache du débrideur,
quota de prises et pause entre recherches remplacés. Aucun accès à la vraie pile, au débrideur, à ntfy ni à la box.
Lancement : python3 -I anime-budget-test.py (code 0 = tout vert)."""
import datetime, json, os, shutil, sqlite3, sys, tempfile, urllib.parse

sys.dont_write_bytecode = True
sys.path.insert(0, '/srv/media-stack/scripts/qualite')
import qualite_lib as Q
import ameliorer as A

TMP = tempfile.mkdtemp(prefix='anime-budget-test-')
Q.PROWLARR_DB = TMP + '/prowlarr.db'
Q.RESERVATIONS = TMP + '/budget-reservations.json'
A.JOURNAL = TMP + '/ameliorer.log'
A.ETAT_ANIME = TMP + '/anime-etat.json'
A.DERNIERE_RECHERCHE = TMP + '/derniere'
A.PAUSE_RECHERCHE = 0
A.CM.saison_protegee = lambda sid, n, *a: False
A.quota_ok = lambda radarr, sonarr, ix: (True, 0)
A.indexeurs_indisponibles = lambda api: set()
A.time.sleep = lambda s: None
CACHE = set()
Q.en_cache_alldebrid = lambda h: h in CACHE

ECHECS = []
def verifier(nom, cond):
    print(('[OK] ' if cond else '[ECHEC] ') + nom)
    if not cond: ECHECS.append(nom)

def prowlarr_db(n_c411=0, n_tl=0):
    if os.path.exists(Q.PROWLARR_DB): os.remove(Q.PROWLARR_DB)
    con = sqlite3.connect(Q.PROWLARR_DB)
    con.execute('CREATE TABLE History (Id INTEGER PRIMARY KEY, IndexerId INTEGER, Date DATETIME, Data TEXT, EventType INTEGER, DownloadId TEXT, Successful INTEGER)')
    d = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=5)).strftime('%Y-%m-%d %H:%M:%S.0000000Z')
    for ix, n in ((2, n_c411), (1, n_tl)):
        con.executemany('INSERT INTO History (IndexerId, Date, Data, EventType, Successful) VALUES (?,?,?,2,1)', [(ix, d, '{}')] * n)
    con.commit(); con.close()

def ajouter_requete(ix_nom):
    con = sqlite3.connect(Q.PROWLARR_DB)
    d = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S.0000000Z')
    con.execute('INSERT INTO History (IndexerId, Date, Data, EventType, Successful) VALUES (?,?,?,2,1)', ({'C411': 2, 'TorrentLeech': 1}.get(ix_nom, 3), d, '{}'))
    con.commit(); con.close()

# ------------------------------------------------------------------ 1. coût réel d'une recherche Sonarr
naruto = {'title': 'Naruto Shippuden', 'seriesType': 'anime', 'alternateTitles': [{'title': 'Naruto Shippuuden', 'sceneSeasonNumber': -1},
          {'title': 'NARUTO 疾風伝', 'sceneSeasonNumber': -1}, {'title': 'Naruto Shippuuden', 'sceneSeasonNumber': -1}]}
bb = {'title': 'Breaking Bad', 'seriesType': 'standard', 'alternateTitles': [{'title': t, 'sceneSeasonNumber': -1} for t in ('Breaking Bad - Reazioni collaterali', 'Breaking Bad: Ölümcül Oyun', 'Perníkový tatko', 'Во все тяжкие')]}
c = Q.cout_recherche_sonarr(naruto, 21, 2)
verifier('anime : saison de 21 épisodes (Naruto S02) estimée au moins aux ~215 requêtes mesurées le 23/12 (estimé %d)' % c, c >= 215)
verifier('anime : un épisode coûte au moins 10 requêtes (mesuré pour Naruto)', Q.cout_recherche_sonarr(naruto, episode=True) >= 10)
c = Q.cout_recherche_sonarr(bb, 13, 1)
verifier('classique : saison avec titres alternatifs >= 11,6 mesurées (estimé %d, 4 avant)' % c, c >= 11)
verifier('titres valables pour une autre saison non comptés', Q.titres_recherche_sonarr({'title': 'X', 'alternateTitles': [{'title': 'X S2', 'sceneSeasonNumber': 2}]}, 1) == 1)

# ------------------------------------------------------------------ 2. réservations dans le budget commun
prowlarr_db(100, 90)
ok, d = Q.budget_requetes(10, fond=True)
verifier('budget de fond libre à 100+10 (plafond 100 ou 150 selon l heure)', ok == (110 <= Q.plafond_fond()))
rid = Q.reserver_requetes(45, 'essai')
verifier('réservation écrite', rid is not None and len(Q.reservations_actives()) == 1)
ok, d = Q.budget_requetes(10, fond=True)
verifier('réservation comptée : 100 + 45 réservées + 10 > 100/150 selon l heure (%s)' % d, ok == (155 <= Q.plafond_fond()) and '45 reservees' in d)
Q.liberer_requetes(rid)
verifier('libération : plus de réservation', Q.reservations_actives() == [])
Q.reserver_requetes(30, 'expire', duree=-1)
verifier('réservation expirée ignorée (recherche abandonnée par Sonarr couverte jusqu à l expiration seulement)', Q.reservations_actives() == [])

# ------------------------------------------------------------------ 3. faux Sonarr / Prowlarr pour un anime
class FauxSonarr:
    def __init__(self, serie, eps, fichiers, decision):
        self.s, self.eps, self.fichiers, self.decision = serie, eps, fichiers, decision
        self.appels, self.surv_pendant, self.push = [], [], []
    def __call__(self, m, chemin, corps=None, delai=300):
        self.appels.append((m, chemin.split('?')[0]))
        p = chemin.split('?')[0]
        q = dict(urllib.parse.parse_qsl(chemin.split('?', 1)[1])) if '?' in chemin else {}
        if p.startswith('/series/') and m == 'GET': return dict(self.s)
        if p.startswith('/series/') and m == 'PUT': self.s.update(corps); return corps
        if p == '/episode': return [dict(e) for e in self.eps]
        if p == '/episodefile': return list(self.fichiers.values())
        if p == '/qualityprofile': return [{'id': 9, 'name': 'Anime VO (MULTi/VOSTFR)'}, {'id': 8, 'name': 'WEB-DL 1080p VO'}]
        if p == '/tag': return [{'id': 1, 'label': 'anime'}]
        if p == '/queue': return {'records': []}
        if p == '/series': return [dict(self.s)]
        if p == '/release' and m == 'GET': raise AssertionError('recherche Sonarr /release interdite pour un anime')
        if p == '/episode/monitor':
            for e in self.eps:
                if e['id'] in corps['episodeIds']: e['monitored'] = corps['monitored']
            return None
        if p == '/release/push':
            self.surv_pendant.append(all(e['monitored'] for e in self.eps if e['seasonNumber'] == 3))
            self.push.append(corps['title'])
            return [self.decision(corps['title'], self)]
        if p == '/parse':
            titre = q['title']
            if 'S01-S22' in titre or '001-500' in titre:
                return {'series': {'id': 91}, 'parsedEpisodeInfo': {'isMultiSeason': True}, 'episodes': [{'id': 1, 'seasonNumber': 1}, {'id': 99, 'seasonNumber': 3}],
                        'quality': {'quality': {'name': 'WEBDL-1080p', 'resolution': 1080}}, 'languages': [{'name': 'Japanese'}], 'customFormats': []}
            if '054-071' in titre:
                return {'series': {'id': 91}, 'parsedEpisodeInfo': {'fullSeason': False, 'absoluteEpisodeNumbers': list(range(54, 72))},
                        'episodes': [{'id': 300 + i, 'seasonNumber': 3} for i in range(3)], 'quality': {'quality': {'name': 'WEBDL-1080p', 'resolution': 1080}},
                        'languages': [{'name': 'Japanese'}, {'name': 'French'}], 'customFormats': [], 'customFormatScore': 1000}
            if 'S03' in titre:
                res = 720 if '720p' in titre else 1080
                return {'series': {'id': 91}, 'parsedEpisodeInfo': {'fullSeason': True, 'seasonNumber': 3},
                        'episodes': [{'id': 300 + i, 'seasonNumber': 3} for i in range(3)], 'quality': {'quality': {'name': 'WEBDL-%dp' % res, 'resolution': res}},
                        'languages': [{'name': 'Japanese'}], 'customFormats': [], 'customFormatScore': 500}
            return {'series': {}, 'parsedEpisodeInfo': {}}
        raise AssertionError('appel inattendu ' + m + ' ' + chemin)

def serie_anime():
    s = {'id': 91, 'title': 'Naruto Shippuden', 'seriesType': 'anime', 'path': '/data/trident/series/Naruto', 'qualityProfileId': 9, 'monitored': True,
         'genres': ['Animation', 'Anime'], 'originalLanguage': {'name': 'Japanese'}, 'alternateTitles': [{'title': 'Naruto Shippuuden', 'sceneSeasonNumber': -1}], 'tags': [1]}
    eps = [{'id': 300 + i, 'seriesId': 91, 'seasonNumber': 3, 'episodeNumber': i + 1, 'monitored': False, 'episodeFileId': 700 + i, 'airDateUtc': '2010-01-01T00:00:00Z'} for i in range(3)]
    return s, eps

def fichiers(res=480, qn='SDTV', st=''):
    return {700 + i: {'id': 700 + i, 'quality': {'quality': {'name': qn, 'resolution': res}}, 'mediaInfo': {'audioLanguages': 'jpn', 'subtitles': st}} for i in range(3)}

class FauxProwlarr:
    def __init__(self, resultats, pages=None):
        self.resultats, self.pages, self.requetes = resultats, pages or {}, []
    def __call__(self, chemin, delai=120):
        if chemin == 'indexer': return [{'id': 2, 'name': 'C411'}, {'id': 1, 'name': 'TorrentLeech'}, {'id': 3, 'name': 'Nyaa.si'}]
        q = dict(urllib.parse.parse_qsl(chemin.split('?', 1)[1]))
        ix = {'2': 'C411', '1': 'TorrentLeech', '3': 'Nyaa.si'}[q['indexerIds']]
        self.requetes.append((ix, q['query'], int(q.get('offset', 0))))
        ajouter_requete(ix)                                 # la requête est comptée par Prowlarr, comme en vrai
        if int(q.get('offset', 0)) > 0: return self.pages.get(ix, [])
        return self.resultats.get(ix, [])

def rel(titre, h): return {'title': titre, 'infoHash': h, 'downloadUrl': 'http://127.0.0.1:9696/x', 'seeders': 5, 'indexer': 'C411'}

def nouvelle_db():
    A._PROW_PASSAGE.clear(); A._ENVOIS.clear()
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE tentatives(film_id INTEGER, release TEXT, date TEXT, resultat TEXT)')
    return db

H1, H2, H3, H4 = 'a' * 40, 'b' * 40, 'c' * 40, 'd' * 40

# 3a. pack S03 refusé par Sonarr puis pack suivant approuvé ; surveillance temporaire ; aucune recherche Sonarr
prowlarr_db(0, 0)
s, eps = serie_anime()
refus = 'One or more episodes is not monitored'
def decision(titre, faux):
    if 'GRPA' in titre: return {'approved': False, 'rejections': [refus, 'Existing file on disk is of equal or higher preference']}
    return {'approved': True, 'rejections': []}
son = FauxSonarr(s, eps, fichiers(), decision)
pr = FauxProwlarr({'C411': [rel('Naruto Shippuden S03 VOSTFR 1080p WEB x264-GRPA', H1), rel('Naruto Shippuden S03 VOSTFR 1080p WEB x264-GRPB', H2),
                            rel('Naruto Shippuden S01-S22 VOSTFR 1080p', H3)]})
CACHE.clear(); CACHE.update({H1, H2, H3})
db = nouvelle_db()
t = A.nouveau_ticket('tv', 91)
etat, msg = A.traiter_serie(None, son, pr, db, t, False, complement=True, fond=True)
verifier('anime : envoyé (%s : %s)' % (etat, msg), etat == 'envoye')
verifier('anime : aucune recherche Sonarr /release', not any(p == '/release' and m == 'GET' for m, p in son.appels))
verifier('recherche texte sur les 3 indexeurs, une requête par nom (titre, titre alternatif, dossier) et par indexeur (%d)' % len(pr.requetes), len(pr.requetes) == 3 * 3)
verifier('épisodes surveillés pendant la décision de Sonarr seulement', son.surv_pendant and all(son.surv_pendant))
verifier('surveillance remise comme avant après la poussée', all(not e['monitored'] for e in son.eps))
verifier('pack refusé puis pack suivant poussé', len(son.push) == 2 and 'GRPB' in son.push[1])
lg = open(A.JOURNAL).read()
verifier('raison complète du refus au journal', refus in lg and 'Existing file on disk' in lg)
verifier('pack multi-saisons jamais poussé, noté au journal', not any('S01-S22' in p for p in son.push) and 'pack multi-saisons vu' in lg)
r = dict(db.execute('SELECT release, resultat FROM tentatives').fetchall())
verifier('tentative refusée marquée « refus » (retentée plus tard)', r.get(H1, '').startswith('refus') and r.get(H2, '').startswith('serie'))

# 3b. budget atteint au milieu : arrêt avant de dépasser, état « quota »
prowlarr_db(int(Q.plafond_fond()) - 3, 0)
s, eps = serie_anime()
son = FauxSonarr(s, eps, fichiers(), decision)
pr = FauxProwlarr({'C411': []})
etat, msg = A.traiter_serie(None, son, pr, nouvelle_db(), A.nouveau_ticket('tv', 91), False, complement=True, fond=True)
c = Q.requetes_derniere_heure()
verifier('budget : arrêt en « quota » (%s)' % etat, etat == 'quota')
verifier('budget : jamais au-delà du plafond de fond (%s)' % c, max(c.values()) <= Q.plafond_fond())

# 3c. pagination : page pleine -> page suivante
prowlarr_db(0, 0)
s, eps = serie_anime()
son = FauxSonarr(s, eps, fichiers(), decision)
pr = FauxProwlarr({'Nyaa.si': [rel('Naruto Shippuden - %03d [1080p]' % i, '%040d' % i) for i in range(100)]}, {'Nyaa.si': []})
A.traiter_serie(None, son, pr, nouvelle_db(), A.nouveau_ticket('tv', 91), True, complement=True, fond=True)
verifier('page pleine (100) : page suivante demandée', ('Nyaa.si', 'Naruto Shippuden', 100) in pr.requetes)

# 3d. lot en numérotation absolue couvrant la saison : retenu
prowlarr_db(0, 0)
s, eps = serie_anime()
son = FauxSonarr(s, eps, fichiers(), lambda ti, f: {'approved': True})
pr = FauxProwlarr({'C411': [rel('[Team] Naruto Shippuden 054-071 VOSTFR 1080p', H4)]})
CACHE.clear(); CACHE.add(H4)
etat, msg = A.traiter_serie(None, son, pr, nouvelle_db(), A.nouveau_ticket('tv', 91), False, complement=True, fond=True)
verifier('lot absolu 054-071 = saison 3 entière : poussé (%s)' % msg, etat == 'envoye' and son.push and '054-071' in son.push[0])

# 3e. sous-titres français : à qualité égale, VOSTFR retenu si la saison n'en a pas ; release sans ST FR refusée si la saison en a
prowlarr_db(0, 0)
s, eps = serie_anime()
son = FauxSonarr(s, eps, fichiers(1080, 'HDTV-1080p', 'eng'), lambda ti, f: {'approved': True})
pr = FauxProwlarr({'C411': [rel('Naruto Shippuden S03 VOSTFR 1080p WEB-GRPC', H1)]})
CACHE.clear(); CACHE.add(H1)
etat, msg = A.traiter_serie(None, son, pr, nouvelle_db(), A.nouveau_ticket('tv', 91), False, complement=True, fond=True)
verifier('qualité égale + apport des ST FR : envoyé (%s)' % msg, etat == 'envoye' and 'ST FR' in msg)
prowlarr_db(0, 0)
s, eps = serie_anime()
son = FauxSonarr(s, eps, fichiers(720, 'HDTV-720p', 'fre'), lambda ti, f: {'approved': True})
pr = FauxProwlarr({'Nyaa.si': [rel('[Sub] Naruto Shippuden S03 1080p', H2)]})
CACHE.clear(); CACHE.add(H2)
etat, msg = A.traiter_serie(None, son, pr, nouvelle_db(), A.nouveau_ticket('tv', 91), False, complement=True, fond=True)
verifier('saison avec ST FR : release sans ST FR annoncés jamais prise (%s)' % etat, etat == 'aucune' and not son.push)
prowlarr_db(0, 0)
s, eps = serie_anime()
son = FauxSonarr(s, eps, fichiers(1080, 'WEBDL-1080p', 'eng'), lambda ti, f: {'approved': True})
pr = FauxProwlarr({'C411': [rel('Naruto Shippuden S03 VOSTFR 720p WEB-GRPD', H3)]})
CACHE.clear(); CACHE.add(H3)
etat, msg = A.traiter_serie(None, son, pr, nouvelle_db(), A.nouveau_ticket('tv', 91), False, complement=True, fond=True)
verifier('jamais de qualité inférieure, même avec des ST FR (%s)' % etat, etat == 'aucune' and not son.push)

# 3f. simulation : aucune poussée, aucune surveillance modifiée
prowlarr_db(0, 0)
s, eps = serie_anime()
son = FauxSonarr(s, eps, fichiers(), lambda ti, f: {'approved': True})
pr = FauxProwlarr({'C411': [rel('Naruto Shippuden S03 VOSTFR 1080p WEB-GRPB', H2)]})
CACHE.clear(); CACHE.add(H2)
etat, msg = A.traiter_serie(None, son, pr, nouvelle_db(), A.nouveau_ticket('tv', 91), True, complement=True, fond=True)
verifier('simulation : rien poussé ni surveillé (%s)' % etat, etat == 'simule' and not son.push and not any(p == '/episode/monitor' for m, p in son.appels))

# 3g. nouvel essai dans le même passage (attente du quota de prises) : aucune nouvelle requête ; saison en file jamais reprise
prowlarr_db(0, 0)
s, eps = serie_anime()
son = FauxSonarr(s, eps, fichiers(), lambda ti, f: {'approved': True})
pr = FauxProwlarr({'C411': [rel('Naruto Shippuden S03 VOSTFR 1080p WEB-GRPB', H2)]})
CACHE.clear(); CACHE.add(H2)
db = nouvelle_db()
ok_q = [False]
A.quota_ok = lambda radarr, sonarr, ix: (ok_q[0], 0)
etat1, _ = A.traiter_serie(None, son, pr, db, A.nouveau_ticket('tv', 91), False, complement=True, fond=True)
n1 = len(pr.requetes); ok_q[0] = True
etat2, _ = A.traiter_serie(None, son, pr, db, A.nouveau_ticket('tv', 91), False, complement=True, fond=True)
verifier('quota de prises puis nouvel essai : %s puis %s, aucune requête de plus (%d -> %d)' % (etat1, etat2, n1, len(pr.requetes)), etat1 == 'quota' and etat2 == 'envoye' and len(pr.requetes) == n1)
class EnFile(FauxSonarr):
    def __call__(self, m, chemin, corps=None, delai=300):
        if chemin.startswith('/queue'): return {'records': [{'seriesId': 91, 'seasonNumber': 3}]}
        return super().__call__(m, chemin, corps, delai)
son = EnFile(s, eps, fichiers(), lambda ti, f: {'approved': True})
etat3, msg3 = A.traiter_serie(None, son, pr, db, A.nouveau_ticket('tv', 91), False, complement=True, fond=True)
verifier('saison déjà en file : rien repris (%s)' % msg3, etat3 == 'aucune' and not son.push)
A.quota_ok = lambda radarr, sonarr, ix: (True, 0)

# 3h. refus temporaire (indexeur suspendu par Sonarr) : attente (« quota »), tentative retentable, aucune requête de plus au nouvel essai
prowlarr_db(0, 0)
db = nouvelle_db()
bloque = [True]
def decider(ti, f):
    if bloque[0]: return {'approved': False, 'temporarilyRejected': True, 'rejections': ['Indexer C411 (Prowlarr) is blocked till 12/23/2026 15:26:58 due to failures, cannot grab release.']}
    return {'approved': True}
s, eps = serie_anime()
son = FauxSonarr(s, eps, fichiers(), decider)
pr = FauxProwlarr({'C411': [rel('Naruto Shippuden S03 VOSTFR 1080p WEB-GRPX', H1)]})
CACHE.clear(); CACHE.add(H1)
etat_d, msg_d = A.traiter_serie(None, son, pr, db, A.nouveau_ticket('tv', 91), False, complement=True, fond=True)
r = [x[0] for x in db.execute('SELECT resultat FROM tentatives')]
verifier('refus temporaire : attente, pas d envoi compté (%s)' % msg_d, etat_d == 'quota' and A.envois_recents('C411') == 0)
verifier('refus temporaire : tentative retentable (« refus … temporaire »)', r and r[0].startswith('refus') and 'temporaire' in r[0])
n1 = len(pr.requetes); bloque[0] = False
etat_e, _ = A.traiter_serie(None, son, pr, db, A.nouveau_ticket('tv', 91), False, complement=True, fond=True)
verifier('déblocage : nouvel essai envoyé sans nouvelle requête (%s, %d -> %d)' % (etat_e, n1, len(pr.requetes)), etat_e == 'envoye' and len(pr.requetes) == n1)
for i in range(A.SEUIL_GRABS): A.noter_envoi('C411')      # même règle que quota_ok : au-delà de SEUIL_GRABS dans l'heure
s, eps = serie_anime()
son = FauxSonarr(s, eps, fichiers(), decider)
pr = FauxProwlarr({'C411': [rel('Naruto Shippuden S03 VOSTFR 1080p WEB-GRPY', H2)]})
CACHE.clear(); CACHE.add(H2); A._PROW_PASSAGE.clear()
etat_q, _ = A.traiter_serie(None, son, pr, db, A.nouveau_ticket('tv', 91), False, complement=True, fond=True)
verifier('envois du passage comptés : au-delà de %d dans l heure sur C411, attente (%s)' % (A.SEUIL_GRABS, etat_q), etat_q == 'quota' and not son.push)

# ------------------------------------------------------------------ 4. passage : reprise là où il s'est arrêté
prowlarr_db(int(Q.plafond_fond()), 0)
s, eps = serie_anime()
s2 = dict(s, id=93, title='Fool Night')
class Multi(FauxSonarr):
    def __call__(self, m, chemin, corps=None, delai=300):
        if chemin.split('?')[0] == '/series': return [dict(s2), dict(self.s)]
        return super().__call__(m, chemin, corps, delai)
son = Multi(s, eps, fichiers(), decision)
json.dump({'series': {'93': {'dernier': '2026-12-23 14:45:29'}}}, open(A.ETAT_ANIME, 'w'))
vues = []
orig = A.traiter_serie
def espion(radarr, sonarr, prowlarr, db, t, simuler, complement=False, fond=False):
    vues.append(t['id']); return orig(radarr, sonarr, prowlarr, db, t, simuler, complement, fond)
A.traiter_serie = espion
A.Q.Arr = lambda nom: son
A.Prowlarr = lambda: FauxProwlarr({})
A.init_db = nouvelle_db
A.anime(False, attendre=False)
A.traiter_serie = orig
verifier('ordre : la série jamais faite (Naruto) passe avant celle faite au dernier passage (%s)' % vues, vues[:1] == [91])
verifier('budget pris : passage arrêté, série non marquée faite (reprise au prochain passage)', vues == [91] and '91' not in json.load(open(A.ETAT_ANIME))['series'])

shutil.rmtree(TMP, ignore_errors=True)
print('%d vérification(s) en échec' % len(ECHECS) if ECHECS else 'toutes les vérifications sont vertes')
sys.exit(1 if ECHECS else 0)
