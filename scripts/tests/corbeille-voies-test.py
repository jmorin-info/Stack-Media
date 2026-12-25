#!/usr/bin/env python3
"""erreurs-optimisation-20261225 : aucune voie ne met un fichier en corbeille avant que son remplaçant soit importé et contrôlé
(cas réel : deux épisodes retirés sans remplaçant). Hors ligne, Sonarr simulé."""
import importlib.util, json, os, re, sys, tempfile
D = tempfile.mkdtemp()
os.environ['QUALITE_DONNEES'] = D; os.environ['VERSIONS_DONNEES'] = D
sys.path.insert(0, '/srv/media-stack/scripts/qualite'); sys.path.insert(0, '/srv/media-stack/scripts')
ok = ko = 0
def v(m, c, i=''):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', m, i)
def charger(n, p):
    s = importlib.util.spec_from_file_location(n, p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
SM = charger('sm', '/srv/media-stack/scripts/qualite/series-montee.py')
Q, A = SM.Q, SM.A
journal = []
class Faux:
    def __init__(self, cache=True, file_queue=None, apres=None):
        self.cache, self.q, self.apres = cache, file_queue or [], apres
    def __call__(self, m, p, corps=None, **k):
        journal.append((m, p, corps))
        if m == 'GET' and p == '/series': return [{'id': 91, 'title': 'Naruto Shippuden', 'originalLanguage': {'name': 'Japanese'}, 'seriesType': 'anime'}]
        if m == 'GET' and p.startswith('/episode?'): return [{'id': 8610, 'seasonNumber': 13, 'episodeNumber': 10, 'episodeFileId': 3516, 'monitored': True, 'hasFile': True}]
        if m == 'GET' and p == '/episodefile/3516': return {'id': 3516, 'path': '/data/x/S13E10.mkv', 'size': 121683968}
        if m == 'GET' and p.startswith('/release'): return [{'protocol': 'torrent', 'infoHash': 'ab' * 20, 'title': 'Naruto.Shippuden.S13E10.VOSTFR.1080p', 'indexer': 'C411',
                                                              'quality': {'quality': {'name': 'WEBDL-1080p', 'resolution': 1080}}, 'rejections': [], 'customFormats': []}]
        if m == 'GET' and p.startswith('/queue'): return {'records': self.q}
        if m == 'GET' and p.startswith('/manualimport'): return [{'path': '/dl/n.mkv', 'episodes': [{'id': 8610}], 'quality': {}}]
        if m == 'GET' and p == '/episode/8610': return self.apres or {'hasFile': True, 'episodeFileId': 3516}
        if m == 'GET' and p == '/episodefile/9999': return {'id': 9999, 'path': '/data/x/S13E10-nouveau.mkv'}
        return {}
etat = {'series': [], 'recentes': {}, 'episodes': {}}
SM.charger = lambda: etat; SM.ecrire = lambda d: None; SM.L = lambda m: None
SM.EPISODES = [('Naruto Shippuden', 13, 10)]
Q.plafond_autoriser = lambda *a, **k: (True, ''); Q.plafond_noter = lambda *a, **k: None
Q.budget_requetes = lambda *a, **k: (True, ''); Q.cout_recherche_sonarr = lambda *a, **k: 6
Q.en_cache_alldebrid = lambda h: True; A.pause_recherche = lambda: None; A.quota_ok = lambda *a: (True, 0)
A.langue_ok_serie = lambda *a: (True, ''); SM.time.sleep = lambda s: None
f = Faux(); Q.Arr = lambda nom: f
SM.episodes(False)
dels = [x for x in journal if x[0] == 'DELETE']
v('épisode défectueux : aucune mise en corbeille avant l\'import du remplaçant', not dels, dels)
ep = etat['episodes']['91-S13E10']
v('remplaçant envoyé, ancien fichier toujours en place et noté', ep['etat'] == 'envoye' and ep['hash'] == 'AB' * 20 and 'mis_en_corbeille' not in ep, ep)
# rien en cache : rien n'est retiré (le cas réel)
journal.clear(); etat['episodes'].clear(); Q.en_cache_alldebrid = lambda h: False
SM.episodes(False)
v('cas réel : aucune version en cache -> le fichier reste en place (aucun DELETE)', not [x for x in journal if x[0] == 'DELETE'] and etat['episodes']['91-S13E10']['etat'] == 'aucune')
# suivi : import bloqué -> import manuel du seul épisode ; importé -> mesure
d = {'episodes': {'91-S13E10': {'etat': 'envoye', 'hash': 'AB' * 20, 'episode_id': 8610, 'fichier_id': 3516}}}
journal.clear()
SM.suivre_episodes(Faux(file_queue=[{'downloadId': 'AB' * 20, 'trackedDownloadState': 'importBlocked'}]), d, mesurer=lambda *a: {})
imp = [x for x in journal if x[0] == 'POST' and (x[2] or {}).get('name') == 'ManualImport']
v('import bloqué (« pas une montée ») : import manuel du seul épisode visé', imp and imp[0][2]['files'][0]['episodeIds'] == [8610] and d['episodes']['91-S13E10']['etat'] == 'import')
d['episodes']['91-S13E10']['etat'] = 'envoye'
SM.suivre_episodes(Faux(), d, mesurer=lambda *a: {})
v('pas encore importé : rien ne change', d['episodes']['91-S13E10']['etat'] == 'envoye')
SM.suivre_episodes(Faux(apres={'hasFile': True, 'episodeFileId': 9999}), d, mesurer=lambda *a: {'video': [{'w': 1920, 'h': 1080}]})
v('remplaçant importé et lu : terminé', d['episodes']['91-S13E10']['etat'] == 'termine')
d['episodes']['91-S13E10']['etat'] = 'envoye'
SM.suivre_episodes(Faux(apres={'hasFile': True, 'episodeFileId': 9999}), d, mesurer=lambda *a: {'erreur': 'EBML header parsing failed'})
v('remplaçant illisible : alerte (l\'ancien reste en corbeille 30 jours)', d['episodes']['91-S13E10']['etat'] == 'alerte')
# retour d'une prise de version : jamais retirer la version en place si l'ancienne n'est pas en corbeille
VP = charger('vp', '/srv/media-stack/scripts/versions-prendre.py')
VP.FILE = D
json.dump({'id': 't9', 'action': 'prendre', 'genre': 'tv', 'arr_id': 91, 's': 13, 'e': 10, 'actuelles': [{'nom': 'absent-de-la-corbeille.mkv'}], 'nouveaux': [9999]},
          open(D + '/t9.json', 'w'))
journal.clear()
class FA:
    def __call__(self, m, p, corps=None, **k):
        journal.append((m, p))
        if p.startswith('/episode?'): return [{'id': 8610, 'seasonNumber': 13, 'episodeNumber': 10, 'episodeFileId': 9999}]
        if p.startswith('/episodefile?'): return [{'id': 9999, 'relativePath': 'S13E10.mkv'}]
        return {}
VP.api = lambda g: FA(); VP.episodes_cible = lambda arr, t: [{'id': 8610, 'episodeFileId': 9999}]
VP.retour('t9', True)
v('retour d\'une prise : ancienne version absente de la corbeille -> rien retiré', not [x for x in journal if x[0] == 'DELETE'])
# les autres voies ne retirent jamais un fichier elles-mêmes : l'ancien part en corbeille par Radarr / Sonarr À l'import du remplaçant
for nom in ('qualite/ameliorer.py', 'qualite/file-remux.py', 'qualite/repli-series.py', 'repli-demandes.py', 'sante-fichiers/animes-vo.py', 'qualite/series-montee.py'):
    p = '/srv/media-stack/scripts/' + nom
    if not os.path.exists(p):
        p = '/srv/media-stack/scripts/qualite/' + os.path.basename(nom)
    src = open(p).read()
    v('%s : aucune suppression de fichier par l\'API' % nom, not re.search(r"'DELETE',\s*f?['\"]/(movie|episode)file", src))
src = open('/srv/media-stack/scripts/qualite/remplacements-langue.py').read()
v('remplacements-langue (retour) : la nouvelle version n\'est retirée qu\'après avoir vérifié que l\'ancienne est en corbeille',
  src.index('if not a_remettre:') < src.index("arr('DELETE', ('/moviefile/%d'"))
# plafond de nuit contrôlé AVANT toute requête aux indexeurs (cas réel : deux saisons cherchées pour rien)
appels = []
Q.budget_requetes = lambda *a, **k: (appels.append('budget'), (True, ''))[1]
SM.traiter = lambda *a, **k: (appels.append('recherche'), ({}, 'aucune', 'rien'))[1]
SM.A.Prowlarr = lambda: None; SM.A.init_db = lambda: None; SM.A.tickets_actifs = lambda: []
SM.installer_profil_wrapper = lambda k: None; SM.espace_trident = lambda: 10**13; SM.est_croissance = lambda x: 0
Q.plafond_rendre = lambda f: None
etat.update(series=[{'id': 46, 'titre': 'Castle', 'etat': 'attente'}], recentes={'200': {'titre': 'Black Mirror', 'saison': 7}})
SM.RECENTES = {200: (7, 'recent', 0)}
Q.plafond_autoriser = lambda *a, **k: (False, 'plafond de la nuit atteint')
SM.appliquer(False, 2)
r = SM.recherche_recente(False, 200)
v('nuit pleine : aucune requête aux indexeurs (séries SD et saison récente)', appels == [] and r[0] == 'quota', (appels, r))
Q.plafond_autoriser = lambda *a, **k: (True, '')
SM.appliquer(False, 2); SM.recherche_recente(False, 200)
v('nuit libre : la recherche part (plafond vérifié puis budget puis recherche)', appels == ['budget', 'recherche', 'recherche'], appels)
print('corbeille-voies : %d vérifications, %d échec(s)' % (ok + ko, ko)); sys.exit(1 if ko else 0)
