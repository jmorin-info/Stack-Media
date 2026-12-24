#!/usr/bin/env python3
"""optimisation-test.py (optimisation-20261223) : vérifications hors réseau des optimisations du 23/12/2026.
  1. remplacements-langue.examiner_saison : budget des indexeurs au coût RÉEL d'une recherche de saison Sonarr (titres alternatifs,
     animé = par épisode), réservations des recherches en cours comptées, réservation libérée après réponse (faux Sonarr, fausses mesures).
  2. scripts/vus-a-faire.sh (condition de media-vus.service) : file vide -> passage sauté ; action en attente ou base illisible -> passage.
Aucune requête réelle (Sonarr, Prowlarr, box) ; fichiers dans un dossier temporaire."""
import importlib.util, json, os, shutil, sqlite3, subprocess, sys, tempfile
PILE = '/srv/media-stack'
sys.path.insert(0, PILE + '/scripts/qualite'); sys.path.insert(0, PILE + '/scripts')
TMP = tempfile.mkdtemp(prefix='optimisation-test-')
spec = importlib.util.spec_from_file_location('rl', PILE + '/scripts/qualite/remplacements-langue.py')
rl = importlib.util.module_from_spec(spec); spec.loader.exec_module(rl)
Q = rl.Q
Q.RESERVATIONS = TMP + '/res.json'
n_ok = n_ko = 0
def verif(nom, cond):
    global n_ok, n_ko
    if cond: n_ok += 1
    else: n_ko += 1
    print(('[OK] ' if cond else '[ÉCHEC] ') + nom)

# ---- 1. garde de budget de examiner_saison
appels = []
classique = {'id': 7, 'title': 'Essai', 'seriesType': 'standard', 'path': '/data/trident/series/Essai',
             'alternateTitles': [{'title': 'Alt %d' % i, 'seasonNumber': -1} for i in range(5)]}
anime = dict(classique, seriesType='anime')
rl.exclusion = lambda *a: None
rl.langues_voulues = lambda s: {'eng', 'fre'}
rl.A.est_anime_ja = lambda s: False
rl.A.pause_recherche = lambda: None
rl.etat_saison_actuel = lambda sonarr, s, num: {'episodes': list(range(10)), 'fichiers': []}
def faux_sonarr(s):
    def f(m, chemin, **k):
        appels.append(chemin)
        return s if chemin.startswith('/series/') else []
    return f
def cherche(): return any(a.startswith('/release') for a in appels)
P = {'cle': 'serie:7:1'}
Q.requetes_derniere_heure = lambda: {'C411': 10, 'TorrentLeech': 3}
appels.clear(); r = rl.examiner_saison(faux_sonarr(classique), None, P, False)
verif('budget large : recherche faite', cherche())
verif('budget large : réservation libérée après la réponse', Q.reservations_actives() == [])
verif('coût réel d\'une saison classique à 6 titres = 14 (forfait 6)', Q.cout_recherche_sonarr(classique, 10, 1) == 14)
Q.requetes_derniere_heure = lambda: {'C411': 110}
appels.clear(); r = rl.examiner_saison(faux_sonarr(classique), None, P, False)
verif('110 + 14 > 120 : aucune recherche, statut « attente »', not cherche() and r['statut'] == 'attente' and 'budget' in r['message'])
Q.requetes_derniere_heure = lambda: {'C411': 40}
Q.reserver_requetes(70, 'autre recherche')
appels.clear(); r = rl.examiner_saison(faux_sonarr(classique), None, P, False)
verif('40 + 70 réservées + 14 > 120 : attente', not cherche() and r['statut'] == 'attente')
json.dump([], open(Q.RESERVATIONS, 'w'))
Q.requetes_derniere_heure = lambda: {'C411': 0}
appels.clear(); r = rl.examiner_saison(faux_sonarr(anime), None, P, False)
verif('animé de 10 épisodes (≈ 273 requêtes) : jamais lancé par le fond', not cherche() and r['statut'] == 'attente')
Q.requetes_derniere_heure = lambda: None
appels.clear(); r = rl.examiner_saison(faux_sonarr(classique), None, P, False)
verif('prowlarr.db illisible : attente, aucune recherche', not cherche() and r['statut'] == 'attente')

# ---- 2. condition de media-vus
def cond(db):
    return subprocess.run([PILE + '/scripts/vus-a-faire.sh'], env=dict(os.environ, VUS_DB=db)).returncode
db = TMP + '/vus.db'
c = sqlite3.connect(db); c.execute("CREATE TABLE actions (id INTEGER PRIMARY KEY, etat TEXT)"); c.execute("INSERT INTO actions (etat) VALUES ('faite')"); c.commit()
verif('vus : file vide -> passage sauté (code 1)', cond(db) == 1)
c.execute("INSERT INTO actions (etat) VALUES ('attente')"); c.commit(); c.close()
verif('vus : une action en attente -> passage (code 0)', cond(db) == 0)
verif('vus : base absente -> sauté (vus-appliquer ne ferait rien)', cond(TMP + '/absente.db') == 1)
open(TMP + '/casse.db', 'w').write('pas une base')
verif('vus : base illisible -> passage (comportement d\'avant)', cond(TMP + '/casse.db') == 0)

shutil.rmtree(TMP, ignore_errors=True)
print('%d vérifications, %d en échec' % (n_ok + n_ko, n_ko))
sys.exit(1 if n_ko else 0)
