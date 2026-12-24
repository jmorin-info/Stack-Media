#!/usr/bin/env python3
"""Tests HORS LIGNE de scripts/qualite/son-animation.py (son-animation-20261224) : aucune requête vers Radarr, les indexeurs, le débrideur ou la
box ; dossier de données temporaire. Jugement des pistes mesurées, indices du nom, ordre de la file, et passage de nuit simulé :
arrivée meilleure -> remplace ; arrivée pas meilleure -> écartée (retour) ; deux arrivées écartées de suite -> pause ; pause -> rien ;
version absente du cache -> rien pris ; budget, espace."""
import importlib.util, json, os, re, sqlite3, sys, tempfile

TMP = tempfile.mkdtemp(prefix='son-animation-test-')
os.environ['SA_DONNEES'] = TMP + '/donnees'
os.environ['SA_FILE'] = TMP + '/file.json'
os.makedirs(TMP + '/donnees')
PILE = '/srv/media-stack'
s = importlib.util.spec_from_file_location('sa', PILE + '/scripts/qualite/son-animation.py')
SA = importlib.util.module_from_spec(s)
s.loader.exec_module(SA)
Q, RL = SA.Q, SA.RL

OK, KO = 0, []


def verifier(lib, cond, detail=''):
    global OK
    if cond:
        OK += 1; print('  ok  ', lib)
    else:
        KO.append(lib); print('  ÉCHEC', lib, detail)


verifier('données du test dans un dossier temporaire', RL.DONNEES == TMP + '/donnees' and RL.ETAT.startswith(TMP) and SA.FILE.startswith(TMP))
verifier('aucun marquage de file-remux par un retour', RL.file_remux_marquer('x', 'attente', 'm') is None)

# ---- pistes mesurées
P = SA.libelle_piste
verifier('libellés des pistes (codec + profil ffprobe)',
         (P('truehd', 'Dolby TrueHD + Dolby Atmos'), P('truehd', None), P('dts', 'DTS-HD MA + DTS:X'), P('dts', 'DTS-HD MA'), P('dts', 'DTS-HD HRA'),
          P('dts', 'DTS'), P('eac3', 'Dolby Digital Plus + Dolby Atmos'), P('eac3', None), P('ac3', None), P('pcm_s24le', None), P('flac', None))
         == ('TrueHD Atmos', 'TrueHD', 'DTS-X', 'DTS-HD MA', 'DTS-HD HRA', 'DTS', 'EAC3 Atmos', 'EAC3', 'AC3', 'PCM', 'FLAC'))


def sonde(vf=('eac3', None, 6), vo=('truehd', 'Dolby TrueHD + Dolby Atmos', 8), h=2160, w=3840, duree=5400, st=('fre', 'eng'), tier=None, extra=()):
    p = []
    if vf:
        p.append({'langue': 'fre', 'codec': vf[0], 'profil': vf[1], 'canaux': vf[2], 'titre': 'Français'})
    if vo:
        p.append({'langue': 'eng', 'codec': vo[0], 'profil': vo[1], 'canaux': vo[2], 'titre': 'Anglais'})
    p += list(extra)
    return {'h': h, 'w': w, 'duree': duree, 'pistes': p, 'st': list(st), 'tier': tier}


AV = sonde(tier=78.0)
J = lambda ap, av=AV: SA.juger(av, ap, 'eng', 0)
verifier('VF EAC3 -> TrueHD Atmos, rien perdu : prouvée meilleure', J(sonde(vf=('truehd', 'Dolby TrueHD + Dolby Atmos', 8), tier=78.0))[0])
verifier('VF EAC3 -> DTS-HD MA : prouvée meilleure', J(sonde(vf=('dts', 'DTS-HD MA', 6), tier=80.0))[0])
verifier('VF AC3 -> DD+ Atmos : nettement meilleure', J(sonde(vf=('eac3', 'Dolby Digital Plus + Dolby Atmos', 6)), sonde(vf=('ac3', None, 6)))[0])
verifier('VF EAC3 -> EAC3 : pas meilleure', not J(sonde(vf=('eac3', None, 6)))[0])
verifier('VF EAC3 -> DTS-HD HRA (avec perte) : pas meilleure', not J(sonde(vf=('dts', 'DTS-HD HRA', 6)))[0])
verifier('VF annoncée mais absente : écartée', not J(sonde(vf=None))[0])
verifier('VO TrueHD Atmos -> DTS-HD MA : VO perdue, écartée', not J(sonde(vf=('truehd', None, 8), vo=('dts', 'DTS-HD MA', 8)))[0])
verifier('2160p -> 1080p : écartée', not J(sonde(vf=('truehd', None, 8), h=1080, w=1920))[0])
verifier('palier d\'image plus bas (DV perdu) : écartée', not J(sonde(vf=('truehd', None, 8), tier=70.0))[0])
verifier('sous-titres français intégrés perdus : écartée', not J(sonde(vf=('truehd', None, 8), st=('eng',)))[0])
verifier('durée +15 min (autre montage) : écartée', not J(sonde(vf=('truehd', None, 8), duree=6300))[0])
verifier('commentaire en TrueHD ignoré', not J(sonde(vf=('eac3', None, 6), extra=({'langue': 'fre', 'codec': 'truehd', 'profil': None, 'canaux': 2,
                                                                                      'titre': 'Commentaire du réalisateur'},)))[0])
verifier('ffprobe illisible : écartée', not SA.juger(AV, {'erreur': 'ffprobe sans réponse'}, 'eng')[0])

# ---- indices du nom (ordre de lecture seulement)
fort = SA.indice_nom('Coco.2017.MULTi.VFF.2160p.UHD.BluRay.REMUX.DV.HDR.TrueHD.Atmos.7.1-ROMKENT', 60e9, 105, 2160)
faible = SA.indice_nom('Coco.2017.MULTi.2160p.WEB-DL.DDP5.1.Atmos.H265-XYZ', 15e9, 105, 2160)
deux = SA.indice_nom('Coco.2017.MULTi.VFF.2160p.REMUX.HDR.DTS-HD.MA.7.1.VFF.TrueHD.Atmos.7.1-QTZ', 62e9, 105, 2160)
verifier('indices : remux VFF + TrueHD d\'un groupe connu devant un WEB MULTi', fort[0] > faible[0] and faible[0] == 0, (fort, faible))
verifier('indices : deux pistes sans perte écrites', deux[0] >= 4, deux)

# ---- liste : construction et ordre
films = [
    {'id': 1, 'tmdbId': 11, 'title': 'Dessin A', 'year': 2017, 'genres': ['Animation'], 'hasFile': True, 'runtime': 100,
     'movieFile': {'path': '/a', 'size': 50e9, 'quality': {'quality': {'name': 'Remux-2160p'}}, 'mediaInfo': {'runTime': '1:40:00', 'resolution': '3840x2160'}}},
    {'id': 2, 'tmdbId': 22, 'title': 'Dessin B', 'year': 2018, 'genres': ['Animation'], 'hasFile': True, 'runtime': 90,
     'movieFile': {'path': '/b', 'size': 40e9, 'quality': {'quality': {'name': 'Remux-2160p'}}, 'mediaInfo': {'runTime': '1:30:00', 'resolution': '3840x2160'}}},
    {'id': 3, 'tmdbId': 33, 'title': 'Anime C', 'year': 2001, 'genres': ['Animation'], 'hasFile': True, 'runtime': 120,
     'movieFile': {'path': '/c', 'size': 20e9, 'quality': {'quality': {'name': 'Bluray-1080p'}}, 'mediaInfo': {'runTime': '2:00:00', 'resolution': '1920x1080'}}},
    {'id': 4, 'tmdbId': 44, 'title': 'Film adulte', 'year': 2018, 'genres': ['Action'], 'hasFile': True, 'runtime': 90,
     'movieFile': {'path': '/d', 'size': 40e9, 'quality': {'quality': {'name': 'Remux-2160p'}}, 'mediaInfo': {'runTime': '1:30:00', 'resolution': '3840x2160'}}},
]
TABLE = {
    '/a': {'vo': 'eng', 'attendue': {'codec': 'TrueHD Atmos'}, 'attendue_enfants': {'codec': 'EAC3'}, 'pistes': [[0, 'eng', 'TrueHD Atmos', 8], [1, 'fre', 'EAC3', 6]]},
    '/b': {'vo': 'eng', 'attendue': {'codec': 'TrueHD Atmos'}, 'attendue_enfants': {'codec': 'DTS'}, 'pistes': [[0, 'eng', 'TrueHD Atmos', 8], [1, 'fre', 'DTS', 6]]},
    '/c': {'vo': 'jpn', 'attendue': {'codec': 'FLAC'}, 'attendue_enfants': {'codec': 'AC3'}, 'pistes': [[0, 'jpn', 'FLAC', 2], [1, 'fre', 'AC3', 2]]},
    '/d': {'vo': 'eng', 'attendue': {'codec': 'AC3'}, 'attendue_enfants': {'codec': 'AC3'}, 'pistes': [[0, 'eng', 'TrueHD', 8], [1, 'fre', 'AC3', 6]]},
}
Q.entree_pistes = lambda ch: TABLE.get(ch)
SA.visionnages = lambda: {22: (3, '2026-12-20')}
SA._lire = lambda p, d: {} if p == SA.ENFANTS_EXCL else d
liste = SA.construire(films)
verifier('liste : animation seulement (le film adulte n\'y est pas)', [x['id'] for x in liste] == [2, 1, 3], [x['id'] for x in liste])
verifier('ordre : le plus regardé d\'abord', liste[0]['titre'].startswith('Dessin B'))
verifier('animé japonais : dans la file, APRÈS les autres films', liste[2]['groupe'] == 'a-chercher' and liste[2]['anime'] and not liste[0]['anime'])

# ---- passage de nuit simulé (aucun réseau)
class Faux:
    def __init__(self):
        self.appels = []

    def __call__(self, meth, chemin, corps=None, delai=300):
        self.appels.append((meth, chemin))
        if chemin.startswith('/movie/'):
            return {'id': int(chemin.split('/')[2]), 'title': 'F', 'tmdbId': 1, 'hasFile': True, 'runtime': 90, 'genres': ['Animation'],
                    'originalLanguage': {'name': 'English'},
                    'movieFile': {'id': 99, 'path': '/data/library/movies/F/F.mkv', 'relativePath': 'F.mkv', 'size': 1, 'quality': {'quality': {'name': 'Remux-2160p'}}}}
        if chemin.startswith('/release'):
            return [{'title': 'F.2017.MULTi.VFF.2160p.REMUX.TrueHD.Atmos-ROMKENT', 'infoHash': 'ab' * 20, 'size': 50e9, 'guid': 'g', 'indexerId': 1,
                     'indexer': 'C411 (Prowlarr)', 'languages': [{'name': 'French'}, {'name': 'English'}],
                     'quality': {'quality': {'name': 'Remux-2160p', 'resolution': 2160}}}]
        raise AssertionError('appel inattendu ' + chemin)


def db_neuve():
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE tentatives (film_id INTEGER, release TEXT, date TEXT, note TEXT)')
    return db


class VerrouFaux:
    def prendre(self, attente=600): return True
    def rendre(self): pass


ETAT_RADARR = {'tier': 78.0}
RETOURS, PRISES, EXAMENS = [], [], []
ARRIVEE = {'sonde': None}
faux = Faux()
Q.Arr = lambda nom: faux
SA.A.init_db = db_neuve
SA.A.pause_recherche = lambda: None
RL.Verrou = VerrouFaux
SA.conditions = lambda radarr, nuit, mp: None
SA.espace_ok = lambda ecrire=True: (True, 'ok')
RL.dans_fenetre = lambda *a, **k: True
SA.prendre = lambda radarr, db, p, ex, mp: (PRISES.append(p['cle']) or (True, 'prise'))
RL.attendre_import = lambda arr, g, i, ex, nuit: (True, 'importé', [{'id': 100, 'path': '/data/library/movies/F/F2.mkv'}])
RL.verifier_apres = lambda g, ex, nouveaux: ([], [], [{'avant': ex['avant']['chemin'], 'corbeille': '/corbeille/F.mkv'}])
RL.retour_entree = lambda e, appliquer: RETOURS.append(e['cle'])
Q.etat_film = lambda db, f: dict(ETAT_RADARR)
EXAMINER_VRAI = SA.examiner


def examiner_pret(radarr, db, p, sim=False):
    EXAMENS.append(p['cle'])
    return {'statut': 'pret', 'titre': p['titre'], 'tmdb': 1, 'vo': 'eng', 'hash': 'ab' * 20, 'message': 'VF EAC3 -> TrueHD Atmos',
            'release': {'title': 'F.MULTi.REMUX', 'indexer': 'C411'}, 'avant': {'chemin': '/data/library/movies/F/F.mkv', 'sonde': AV, 'officielle': 0,
                                                                              'duree': 5400, 'res': 2160}, 'apres': {'qualite': 'Remux-2160p', 'res': 2160}}


def file_de(n):
    return [{'cle': 'film:%d' % i, 'id': i, 'titre': 'Film %d' % i, 'groupe': 'a-chercher', 'vf': 'EAC3', 'vo_piste': 'TrueHD Atmos', 'vus': 0,
             'enfants': True, 'vo': 'eng'} for i in range(1, n + 1)]


def remise_a_zero(n):
    for f in os.listdir(TMP + '/donnees'):
        p = os.path.join(TMP + '/donnees', f)
        if os.path.isfile(p):
            os.unlink(p)
    RL.ecrire_json(SA.FILE, {'films': file_de(n)})
    RETOURS.clear(); PRISES.clear(); EXAMENS.clear()


SA.examiner = examiner_pret
SA.sonder = lambda src, reseau: ARRIVEE['sonde']

remise_a_zero(3)
ARRIVEE['sonde'] = sonde(vf=('truehd', 'Dolby TrueHD + Dolby Atmos', 8))
SA.passage(True, True, 2)
et = RL.charger_etat()
j = RL.journal()
verifier('arrivée meilleure -> remplacée (état « fait », journal avec commande de retour)',
         et['titres'].get('film:1', {}).get('statut') == 'fait' and j and j[0]['statut'] == 'fait' and '--retour film:1' in j[0]['retour'], (et, j[:1]))
verifier('2 films par nuit au plus', len(PRISES) == 2 and 'film:3' not in EXAMENS, PRISES)
b = json.load(open(SA.BILAN))
verifier('ligne du bilan du matin « Son amélioré : 2 films »', (b.get('ligne_bilan') or '').startswith('Son amélioré : 2 films'), b)
verifier('aucun retour quand l\'arrivée est meilleure', RETOURS == [])

remise_a_zero(1)
ARRIVEE['sonde'] = sonde(vf=('eac3', None, 6))
SA.passage(True, True, 2)
et = RL.charger_etat()
verifier('arrivée pas meilleure -> écartée : retour automatique (corbeille), film noté « pas mieux trouvé »',
         RETOURS == ['film:1'] and et['titres']['film:1']['statut'] == 'pas-mieux' and et.get('echecs_suite') == 1 and not et.get('arret'), et)
b = json.load(open(SA.BILAN))
verifier('rien d\'amélioré : aucune ligne au bilan', b.get('ligne_bilan') is None, b)

remise_a_zero(3)
SA.FILMS_PAR_NUIT = 3
ARRIVEE['sonde'] = sonde(vf=('eac3', None, 6), vo=('dts', 'DTS-HD MA', 8))
SA.passage(True, True, 3)
et = RL.charger_etat()
verifier('deux arrivées écartées de suite -> pause automatique, le 3e film n\'est pas cherché',
         et.get('arret') and len(RETOURS) == 2 and EXAMENS == ['film:1', 'film:2'], (et.get('arret'), RETOURS, EXAMENS))
b = json.load(open(SA.BILAN))
verifier('la pause est dite au bilan du matin', 'pause' in (b.get('ligne_bilan') or ''), b)
EXAMENS.clear()
SA.passage(True, True, 3)
verifier('en pause : aucune recherche', EXAMENS == [])
SA.main.__globals__['sys'].argv = ['x', '--reprendre']
SA.main()
verifier('--reprendre lève la pause', not RL.charger_etat().get('arret'))

# un échec puis un succès : le compte repart de zéro
remise_a_zero(3)
SEQ = [sonde(vf=('eac3', None, 6)), sonde(vf=('truehd', None, 8)), sonde(vf=('eac3', None, 6))]
SA.sonder = lambda src, reseau: SEQ.pop(0)
SA.passage(True, True, 3)
et = RL.charger_etat()
verifier('écartée, réussie, écartée : pas de pause (deux échecs DE SUITE seulement)', not et.get('arret') and et.get('echecs_suite') == 1, et)
SA.sonder = lambda src, reseau: ARRIVEE['sonde']

# gardes : budget, espace
remise_a_zero(2)
SA.conditions = lambda radarr, nuit, mp: 'budget des indexeurs (149+2/150 req/h)'
RL.dans_fenetre = lambda *a, **k: False if a == () and not k else True
SA.passage(True, False, 2)
verifier('budget des indexeurs dépassé : aucune recherche', EXAMENS == [])
SA.conditions = lambda radarr, nuit, mp: None
SA.espace_ok = lambda ecrire=True: (False, 'Trident 120 Go libres')
SA.passage(True, False, 2)
verifier('moins de 300 Go libres : aucune recherche', EXAMENS == [])
SA.espace_ok = lambda ecrire=True: (True, 'ok')
RL.dans_fenetre = lambda *a, **k: True

# examen réel (fonction d'origine) avec faux Radarr : version absente du cache -> rien lu, rien pris
SA.examiner = EXAMINER_VRAI
SA.CM.film_protege = lambda i, d=None: False
SA.etat_avant = lambda db, film: ({'tier': 78.0, 'qualite': 'Remux-2160p', 'res': 2160, 'langues': ['eng', 'fre'], 'taille': 1, 'fichier_id': 99,
                                   'chemin': film['movieFile']['path'], 'duree': 5400, 'edition': 'cinema', 'audio': 6}, dict(AV))
Q.candidats = lambda film, e, rel: [{'rel': r, 'tier': 78.0, 'dv': 'aucun', 'audio': 1} for r in rel]
LUES = []
RL.lire_chez_debrideur = lambda *a: (LUES.append(a) or ('http://x', 'f', 1))
Q.en_cache_alldebrid = lambda h: False
db = db_neuve()
ex = SA.examiner(faux, db, {'id': 5, 'cle': 'film:5', 'vo': 'eng'})
verifier('version absente du cache du débrideur : rien lu, « pas mieux trouvé »', ex['statut'] == 'pas-mieux' and not LUES, ex.get('message'))
verifier('UNE recherche pour CE film (pas de recherche par lot)', [c for c in faux.appels if c[1].startswith('/release')][-1:] == [('GET', '/release?movieId=5')])
Q.en_cache_alldebrid = lambda h: True
SA.sonder = lambda src, reseau: sonde(vf=('eac3', None, 6))
ex = SA.examiner(faux, db, {'id': 5, 'cle': 'film:5', 'vo': 'eng'})
verifier('en cache mais VF mesurée pas meilleure : refusée avant toute prise, notée dans les tentatives',
         ex['statut'] == 'pas-mieux' and db.execute('SELECT count(*) FROM tentatives').fetchone()[0] == 1, ex.get('message'))
SA.sonder = lambda src, reseau: sonde(vf=('truehd', None, 8))
db = db_neuve()
ex = SA.examiner(faux, db, {'id': 6, 'cle': 'film:6', 'vo': 'eng'})
verifier('en cache et VF mesurée sans perte : prête à prendre', ex['statut'] == 'pret' and ex['hash'] == 'ab' * 20, ex.get('message'))
# animé japonais (Ghibli) : VF meilleure mais VO japonaise jamais moins bonne
AVJ = {'h': 1080, 'w': 1920, 'duree': 7200, 'st': ['fre'], 'tier': 30.0, 'pistes': [{'langue': 'jpn', 'codec': 'flac', 'profil': None, 'canaux': 2, 'titre': ''},
                                                                              {'langue': 'fre', 'codec': 'ac3', 'profil': None, 'canaux': 2, 'titre': ''}]}
def apj(vo, vf):
    return dict(AVJ, pistes=[{'langue': 'jpn', 'codec': vo[0], 'profil': vo[1], 'canaux': 2, 'titre': ''}, {'langue': 'fre', 'codec': vf, 'profil': 'DTS-HD MA', 'canaux': 6, 'titre': ''}])
verifier('Ghibli : VF AC3 -> DTS-HD MA, VO FLAC gardée en FLAC : meilleure', SA.juger(AVJ, apj(('flac', None), 'dts'), 'jpn')[0])
verifier('Ghibli : VO FLAC -> AC3 : écartée même si la VF gagne', not SA.juger(AVJ, apj(('ac3', None), 'dts'), 'jpn')[0])
verifier('Ghibli : VO FLAC -> DTS-HD MA (même rang, sans perte) : admise', SA.juger(AVJ, apj(('dts', 'DTS-HD MA'), 'dts'), 'jpn')[0])
verifier('Ghibli : VO japonaise absente : écartée', not SA.juger(AVJ, dict(AVJ, pistes=[{'langue': 'fre', 'codec': 'dts', 'profil': 'DTS-HD MA', 'canaux': 6, 'titre': ''}]), 'jpn')[0])
SA.sonder = lambda src, reseau: sonde(vf=('truehd', None, 8))
ex = SA.examiner(faux, db_neuve(), {'id': 7, 'cle': 'film:7', 'vo': 'jpn'})
verifier('animé japonais : recherche faite (une, pour ce film), VO japonaise exigée', ex['statut'] == 'pas-mieux' and 'jpn' in ex.get('voulues', []), ex.get('message'))

src = open(PILE + '/scripts/qualite/son-animation.py').read()
verifier('aucune recherche de saison ni « MoviesSearch », aucune notification', not re.search(r"SeasonSearch|SeriesSearch|MoviesSearch|MissingMoviesSearch|Q\.ntfy|lc\.ntfy", src))
verifier('aucune requête vers la box Kodi', '10.0.0.20' not in src and 'jsonrpc' not in src.lower())

print(f'\n{OK} vérifications vertes, {len(KO)} rouge(s)')
sys.exit(1 if KO else 0)
