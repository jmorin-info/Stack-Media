#!/usr/bin/env python3
"""Tests HORS LIGNE de scripts/qualite/remplacements-langue.py (chantier remplacements-langue-20261222).

Rien n'est lu ni écrit dans la vraie pile : faux Radarr (fonction locale), base SQLite en mémoire, cache du débrideur, lecture chez le
débrideur et ffprobe remplacés par des fonctions locales, corbeille / Trident / file Kodi / file de remplacements dans un dossier temporaire.
Vérifie : règles de qualité (jamais de perte de définition ou de source ; un cran = liste à part), langues obligatoires (VF toujours, VO ou
japonais), exclusions (garder mon choix, à vérifier, Attaque des Titans, Naruto / DBZ / Pokémon), fenêtre de nuit, arrêt après deux échecs de
vérification, choix de la version (pré-vérification par les pistes réelles), plan des vagues, journal et script de retour par nuit, retour d'un
titre (le lien du débrideur est rangé sans être suivi, l'ancien fichier revient, la file Kodi et la file de remplacements sont mises à jour).
Lancement : python3 -I remplacements-langue-test.py (code 0 = tout vert)."""
import datetime, importlib.util, json, os, shutil, sqlite3, subprocess, sys, tempfile

TMP = tempfile.mkdtemp(prefix='rl-test-')
os.environ['RL_DONNEES'] = TMP + '/donnees'
os.environ['VERSIONS_DONNEES'] = TMP + '/versions'
sys.dont_write_bytecode = True
sp = importlib.util.spec_from_file_location('rl', '/srv/media-stack/scripts/qualite/remplacements-langue.py')
R = importlib.util.module_from_spec(sp)
sp.loader.exec_module(R)
R.SIMULER = True
R.VERIFS = TMP + '/absent-verifications.tsv'     # les tests ne lisent jamais les verdicts réels (section 8 bis : fichier d'essai)
R.LE.ETAT = TMP + '/absent-langues-entendues.json'   # ni le vrai fichier d'état de l'écoute (bazarr-etiquettes-20261223)
Q, A = R.Q, R.A

OK, KO = [], []


def verif(nom, cond, detail=''):
    (OK if cond else KO).append(nom)
    print(('  ok   ' if cond else '  ÉCHEC ') + nom + ('' if cond else '  ' + str(detail)))


def rel(titre, qnom, res, langues, h='a' * 40, taille=8e9, idx='C411 (Prowlarr)'):
    return {'title': titre, 'quality': {'quality': {'name': qnom, 'resolution': res}}, 'languages': [{'name': l} for l in langues], 'infoHash': h,
            'protocol': 'torrent', 'indexer': idx, 'indexerId': 2, 'guid': 'g-' + h[:6], 'size': taille, 'rejections': [], 'customFormats': [],
            'seeders': 10, 'tmdbId': 619, 'mappedMovieId': 906}


# ------------------------------------------------------------------ 1. règles de qualité
print('1. qualité : jamais de perte, un cran = à part')
c = lambda a, b: R.verdict_qualite(*R.crans_perdus(a[0], R.rang_source(a[1]), a[2], b[0], R.rang_source(b[1]), b[2]))
verif('SDTV 480 -> Bluray-1080p : ok', c((480, 'SDTV', 5), (1080, 'Bluray-1080p', 30)) == 'ok')
verif('inconnue 480 -> WEB 1080 : ok', c((480, 'Unknown', 5), (1080, 'WEBDL-1080p', 25)) == 'ok')
verif('Remux-2160p -> Bluray-2160p : un cran (source)', c((2160, 'Remux-2160p', 70), (2160, 'Bluray-2160p', 50)) == 'un-cran')
verif('Remux-1080p -> Bluray-1080p : un cran', c((1080, 'Remux-1080p', 40), (1080, 'Bluray-1080p', 30)) == 'un-cran')
verif('WEB 2160p -> Remux 1080p : un cran (définition)', c((2160, 'WEBDL-2160p', 60), (1080, 'Remux-1080p', 40)) == 'un-cran')
verif('Remux-2160p -> WEB 1080p : refusé', c((2160, 'Remux-2160p', 70), (1080, 'WEBDL-1080p', 25)) == 'non')
verif('2160p DV -> 2160p HDR même source : un cran (image)', c((2160, 'WEBDL-2160p', 60), (2160, 'WEBDL-2160p', 48)) == 'un-cran')
verif('HDTV-2160p -> Bluray-2160p : ok (The Mandalorian)', c((2160, 'HDTV-2160p', 45), (2160, 'Bluray-2160p', 52)) == 'ok')
verif('Bluray-720p -> Bluray-1080p : ok', c((720, 'Bluray-720p', 15), (1080, 'Bluray-1080p', 30)) == 'ok')

# ------------------------------------------------------------------ 2. langues
print('2. langues obligatoires')
verif('film anglais : VF + VO', R.langues_voulues({'originalLanguage': {'name': 'English'}}) == {'fre', 'eng'})
verif('film français : hors chantier', R.langues_voulues({'originalLanguage': {'name': 'French'}}) is None)
verif('animé japonais : japonais + VF', R.langues_voulues({'originalLanguage': {'name': 'Japanese'}}) == {'fre', 'jpn'})
verif('langue d\'origine inconnue : hors chantier', R.langues_voulues({}) is None)

# ------------------------------------------------------------------ 3. exclusions
print('3. exclusions')
choix = {'movie:906': {'titre': 'Bodyguard'}, 'tv:8:3:5': {}}
verif('garder mon choix (film)', (R.exclusion('film:906', 'Bodyguard', choix) or ('',))[0] == 'garde')
verif('garder mon choix (épisode -> saison)', (R.exclusion('serie:8:3', 'Castle', choix) or ('',))[0] == 'garde')
verif('Attaque des Titans exclue', (R.exclusion('serie:23:4', 'Attack on Titan', {}) or ('',))[0] == 'exclu')
verif('Stargate Origins à vérifier', (R.exclusion('serie:40:1', 'Stargate Origins', {}) or ('',))[0] == 'a-verifier')
verif('Bitcoin Big Bang à vérifier', (R.exclusion('film:522', 'Bitcoin', {}) or ('',))[0] == 'a-verifier')
verif('film de langue inconnue (Lucy) à vérifier', (R.exclusion('film:655', 'Lucy', {}) or ('',))[0] == 'a-verifier')
verif('Fear the Walking Dead S02 (inconnue) à vérifier, S01 non', (R.exclusion('serie:65:2', 'FTWD', {}) or ('',))[0] == 'a-verifier'
      and R.exclusion('serie:65:1', 'FTWD', {}) is None)
verif('série Pokémon (autre id) exclue par le titre', (R.exclusion('serie:999:1', 'Pokémon', {}) or ('',))[0] == 'exclu')
verif('film « Boruto : Naruto, le film » pas exclu', R.exclusion('film:12', 'Boruto : Naruto, le film', {}) is None)
verif('titre ordinaire : rien', R.exclusion('film:774', 'My Cousin Rachel', {}) is None)

# ------------------------------------------------------------------ 4. fenêtre de nuit
print('4. fenêtre de nuit')
d = lambda h, m: datetime.datetime(2026, 12, 23, h, m)
verif('00:20 prise permise', R.dans_fenetre(d(0, 20)))
verif('02:39 prise permise', R.dans_fenetre(d(2, 39)))
verif('02:41 plus de prise', not R.dans_fenetre(d(2, 41)))
verif('02:50 suivi permis', R.dans_fenetre(d(2, 50), prise=False))
verif('03:05 rien (recréation 03:30, sauvegarde 04:30, tests 05:30 non croisés)', not R.dans_fenetre(d(3, 5), prise=False))
verif('23:00 rien', not R.dans_fenetre(d(23, 0)))

# ------------------------------------------------------------------ 5. arrêt après deux échecs
print('5. arrêt automatique')
e = {'titres': {}, 'echecs_suite': 0, 'arret': None}
verif('1er échec : pas d\'arrêt', not R.compter_echec(e, 'A') and e['arret'] is None)
verif('2e échec de suite : arrêt', R.compter_echec(e, 'B') and e['arret'] and 'B' in e['arret']['raison'])

# ------------------------------------------------------------------ 6. sonde
print('6. contrôle d\'une sonde ffprobe')
s_ok = {'h': 534, 'w': 1280, 'duree': 7700, 'langues': ['eng', 'fre']}
verif('720p 2,39:1 VF + VO : conforme', R.verifier_sonde(s_ok, {'fre', 'eng'}, 720, 7761) == [])
verif('VO absente : refus', any('absente' in x for x in R.verifier_sonde(dict(s_ok, langues=['fre']), {'fre', 'eng'}, 720, 7761)))
verif('définition plus basse qu\'annoncée : refus', any('définition' in x for x in R.verifier_sonde(s_ok, {'fre', 'eng'}, 1080, 7761)))
verif('durée +20 % (autre montage) : refus', any('durée' in x for x in R.verifier_sonde(dict(s_ok, duree=9300), {'fre', 'eng'}, 720, 7761)))
verif('durée -4 % (25 i/s) : admis', R.verifier_sonde(dict(s_ok, duree=7450), {'fre', 'eng'}, 720, 7761) == [])
verif('illisible : refus', R.verifier_sonde({'erreur': 'x'}, {'fre'}, 0) != [])

# ------------------------------------------------------------------ 6 bis. durée : ancien fichier ET durée officielle (suites du 23/12)
print('6 bis. durée comparée à l\'ancien fichier et à la durée officielle (The Innocent, The Rain)')
# The Innocent S01 : ancien fichier = autre série (The Innocents 2018), nouveau pack = durées officielles TMDb / TVDB (51, 49… 71 min)
verif('The Innocent E01 51 min, ancien 45 min, officielle 51 : admis', R.controle_duree(3064, 2752, 51 * 60)[0])
verif('The Innocent E08 71 min, ancien 55 min, officielle 71 : admis (remarque ancien hors durée)',
      R.controle_duree(4270, 3352, 71 * 60)[0] and 'ancien fichier hors durée officielle' in R.controle_duree(4270, 3352, 71 * 60)[1])
verif('ne colle à aucune des deux : refus (ancien 55, officielle 71, nouveau 90 min)', not R.controle_duree(5400, 3352, 71 * 60)[0])
verif('colle à l\'ancien mais pas à l\'officielle (fiche approximative) : admis', R.controle_duree(2800, 2752, 40 * 60)[0])
verif('sans durée officielle : contrôle d\'avant (+20 % refusé)', not R.controle_duree(9300, 7761, 0)[0])
verif('officielle seule (ancien sans durée), à 2 min près : admis', R.controle_duree(51 * 60 + 100, 0, 51 * 60)[0])
verif('officielle seule, 10 min d\'écart : refus', not R.controle_duree(61 * 60, 0, 51 * 60)[0])
verif('The Rain S02E01 : pack 37 min, ancien E01 37 min 38, officielle 38 (et non la médiane 43) : admis', R.controle_duree(37 * 60 + 20, 2258, 38 * 60)[0]
      and not R.controle_duree(37 * 60 + 20, 43 * 60, 0)[0])
verif('épisode court (< 20 min) : pas de contrôle', R.controle_duree(600, 1100, 1000)[0])
verif('sonde : la remarque est gardée pour le journal', 'remarque_duree' in (lambda s: (R.verifier_sonde(s, {'fre', 'spa'}, 720, 3352, 4260), s)[1])(
    {'h': 1080, 'w': 1920, 'duree': 4270, 'langues': ['fre', 'spa']}))
# vérification APRÈS import d'une saison : chaque épisode est comparé à SON ancien fichier et à SA durée officielle
anc = [{'e': e, 'fichier_id': 100 + e, 'chemin': '/data/trident/series/X/Season 01/X - S01E%02d - old.mkv' % e, 'nom': 'X - S01E%02d - old.mkv' % e,
        'duree': d, 'officielle': o * 60} for e, d, o in ((1, 2752, 51), (2, 3218, 49), (8, 3352, 71))]
nouv = [{'id': 200 + e, 'path': '/data/trident/series/X/Season 01/X - S01E%02d - new.mkv' % e, 'mediaInfo': {'audioLanguages': 'fre/spa'}} for e in (1, 2, 8)]
DUREES = {1: 3064, 2: 2992, 8: 4270}
_s, _l, _c = R.sonder, R.lien_valide, R.dans_corbeille
R.sonder = lambda p, reseau: {'h': 1080, 'w': 1920, 'duree': DUREES[int(p.split('S01E')[1][:2])], 'langues': ['fre', 'spa']}
R.lien_valide = lambda p: (True, p)
R.dans_corbeille = lambda genre, nom, depuis=0: '/corbeille/' + nom
ex_s = {'voulues': ['fre', 'spa'], 'avant': {'res': 720, 'fichiers': anc}, 'apres': {'res': 1080}}
pb, det, _ = R.verifier_apres('tv', ex_s, nouv)
verif('saison The Innocent (durées officielles) : vérification après import sans problème', pb == [], pb)
verif('saison : remarque « ancien fichier hors durée officielle » notée au journal', any('hors durée officielle' in d.get('remarque', '') for d in det))
DUREES[8] = 5400
pb, det, _ = R.verifier_apres('tv', ex_s, nouv)
verif('saison : un épisode qui ne colle à rien (90 min) : refus', any('S01E08' in x and 'durée' in x for x in pb), pb)
ex_s['avant']['fichiers'] = [dict(a, officielle=0) for a in anc]
DUREES[8] = 4270
pb, det, _ = R.verifier_apres('tv', ex_s, nouv)
verif('saison sans durée officielle (ancien journal) : contrôle d\'avant, E08 refusé', any('S01E08' in x for x in pb), pb)
R.sonder, R.lien_valide, R.dans_corbeille = _s, _l, _c

# ------------------------------------------------------------------ 7. examen d'un film (faux Radarr, faux débrideur, fausse sonde)
print('7. examen d\'un film')
film = {'id': 906, 'title': 'Bodyguard', 'path': '/data/trident/films/The Bodyguard (1992)', 'tmdbId': 619, 'runtime': 129,
        'originalLanguage': {'name': 'English'}, 'genres': ['Drama'], 'hasFile': True,
        'movieFile': {'id': 940, 'path': '/data/trident/films/The Bodyguard (1992)/The Bodyguard [WEBDL-720p].mkv', 'size': 2061080517,
                      'relativePath': 'The Bodyguard [WEBDL-720p].mkv', 'quality': {'quality': {'name': 'WEBDL-720p', 'resolution': 720}},
                      'mediaInfo': {'audioLanguages': 'fre', 'resolution': '1280x720', 'runTime': '2:09:21', 'audioCodec': 'AAC'}}}
releases = [rel('Bodyguard.1992.VFF.1080p.BluRay.x264', 'Bluray-1080p', 1080, ['French'], 'b' * 40),
            rel('The.Bodyguard.1992.MULTI.VFF.1080p.BLURAY.REMUX.AVC-X', 'Remux-1080p', 1080, ['French', 'English'], 'c' * 40),
            rel('Bodyguard.1992.MULTI.VFF.1080p.BluRay.x264-Y', 'Bluray-1080p', 1080, ['French', 'English'], 'd' * 40),
            rel('Bodyguard.1992.EXTENDED.MULTI.1080p.BluRay.x264', 'Bluray-1080p', 1080, ['French', 'English'], 'e' * 40)]
faux_radarr = lambda m, p, *a, **k: film if p.startswith('/movie/') else releases
db = sqlite3.connect(':memory:')
db.row_factory = sqlite3.Row
db.execute('CREATE TABLE tentatives(film_id INTEGER, release TEXT, date TEXT, resultat TEXT)')
db.execute('CREATE TABLE sonde(fichier_id INTEGER, film_id INTEGER, chemin TEXT, taille INTEGER, dv TEXT, hdr TEXT, hauteur INTEGER, codec TEXT, erreur TEXT, date TEXT)')
A.pause_recherche = lambda: None
R.CM.lire = lambda: {}
SONDES = {'c' * 40: {'h': 1080, 'w': 1920, 'duree': 7761, 'langues': ['fre'], 'pistes': [], 'ecoute': {}},       # Remux annoncé MULTi : VF seule en réalité
          'd' * 40: {'h': 1080, 'w': 1920, 'duree': 7740, 'langues': ['eng', 'fre'], 'pistes': [], 'ecoute': {}}}
Q.en_cache_alldebrid = lambda h: True
R.lire_chez_debrideur = lambda g, t, h, s=0, e=0: ('http://faux/' + h, 'f.mkv', 1)
R.sonder = lambda src, reseau: SONDES[src.rsplit('/', 1)[1]]
p = {'cle': 'film:906', 'type': 'film', 'vague': 1, 'titre': 'Bodyguard'}
x = R.examiner_film(faux_radarr, db, p, [], True)
verif('version retenue = MULTi vérifiée (le Remux annoncé MULTi n\'a que la VF)', x['statut'] == 'pret' and x['hash'] == 'd' * 40, x.get('message'))
verif('le Remux est écarté avec la raison « piste absente »', any('absente' in m for t, m in x.get('refus', [])), x.get('refus'))
# home-cinema-v2-20261224 : selon les règles B-6 (garde, éditions), l'Extended est retirée en amont par qualite_lib.candidats ou écartée ici
# (« montage ») ; dans tous les cas elle n'est JAMAIS prise par ce script.
verif('la VF seule et l\'Extended sont écartées', any('VFF.1080p' in t and 'langues' in m for t, m in x['ecartes'])
      and all('montage' in m for t, m in x['ecartes'] if 'EXTENDED' in t) and 'EXTENDED' not in str(x.get('release') or x.get('choisi') or ''), x['ecartes'])
SONDES['d' * 40] = dict(SONDES['d' * 40], langues=['fre'])
x = R.examiner_film(faux_radarr, db, p, [], True)
verif('aucune version aux pistes réelles VF + VO : « aucune »', x['statut'] == 'aucune', x)
film2 = json.loads(json.dumps(film))
film2['movieFile'].update(quality={'quality': {'name': 'Remux-2160p', 'resolution': 2160}}, mediaInfo={'audioLanguages': 'eng', 'resolution': '3840x2160', 'runTime': '1:30:00'})
# reprises-indexeur-20261225 : une version allégée (4KLight) n'est plus même proposée « à part » : écartée par son nom (jamais de version allégée)
releases2 = [rel('Aladdin.1992.MULTI.VFF.2160p.BluRay.4KLight.HDR10.x265', 'Bluray-2160p', 2160, ['French', 'English'], 'f' * 40)]
x = R.examiner_film(lambda m, pth, *a, **k: film2 if pth.startswith('/movie/') else releases2, db, dict(p, cle='film:881'), [], True)
verif('Remux-2160p -> 4KLight : ni prise ni proposée à part', x['statut'] not in ('a-part', 'remplace', 'pris') and '4KLight' not in json.dumps(x.get('a_part') or ''), x)
# qualite-lot-20261225 : 25 Go (37 Mb/s) ; à 8 Go (12 Mb/s, sous le minimum de 15 Mb/s d'un Blu-ray 2160p) l'encode est une version
# allégée prouvée par le débit (règle du 25/12) : écarté avant même la liste à part, ce qui faisait échouer cet essai.
releases2 = [rel('Aladdin.1992.MULTI.VFF.2160p.BluRay.HDR10.x265', 'Bluray-2160p', 2160, ['French', 'English'], 'f' * 40, taille=25e9)]
x = R.examiner_film(lambda m, pth, *a, **k: film2 if pth.startswith('/movie/') else releases2, db, dict(p, cle='film:881'), [], True)
verif('Remux-2160p -> encode Blu-ray 2160p : liste à part (un cran), rien pris', x['statut'] == 'a-part' and 'cran de source' in x['message'], x)
film3 = json.loads(json.dumps(film))
film3['movieFile']['mediaInfo']['audioLanguages'] = 'fre/eng'
x = R.examiner_film(lambda m, pth, *a, **k: film3 if pth.startswith('/movie/') else releases, db, p, [], True)
verif('déjà VF + VO : rien à faire', x['statut'] == 'deja', x)
R.CM.lire = lambda: {'movie:906': {}}
x = R.examiner_film(faux_radarr, db, p, [], True)
verif('garder mon choix : jamais examiné', x['statut'] == 'garde', x)
R.CM.lire = lambda: {}

# ------------------------------------------------------------------ 8. plan des vagues
print('8. plan des vagues')
tsv = TMP + '/audit.tsv'
ent = ['classe', 'type', 'id_arr', 'titre', 'categorie', 'vo', 'pistes_audio', 'sous_titres', 'taille_go', 'qualite', 'enfants', 'cache_conforme', 'cache_detail',
       'effort', 'source_langue', 'detail', 'profil_qualite', 'file_remplacements', 'trident']
lignes = [('C', 'film', '774', 'My Cousin Rachel (2017)', '0', 'oui', '4.7'), ('C', 'film', '900', 'Film sans cache', '0', 'incertain', '3'),
          ('A', 'saison', '28', 'Lucifer S03', '0', '?', '9.8'), ('A', 'saison', '56', 'The Mandalorian S01', '0', 'oui', '56.4'),
          ('D', 'saison', '36', 'Scooby-Doo, Where Are You! S01', '1', 'oui', '3.1'), ('D', 'film', '881', 'Aladdin (1992)', '1', 'oui', '57'),
          ('D', 'film', '700', 'Dessin animé', '1', 'oui', '0.7'), ('G', 'film', '5', 'Dead Awake', '0', '?', '1.8')]
with open(tsv, 'w') as f:
    f.write('\t'.join(ent) + '\n')
    for cl, ty, i, t, enf, ca, go in lignes:
        v = dict.fromkeys(ent, '')
        v.update(classe=cl, type=ty, id_arr=i, titre=t, enfants=enf, cache_conforme=ca, taille_go=go)
        f.write('\t'.join(v[k] for k in ent) + '\n')
R.TSV = tsv
plan = R.preparer(True)
cles = [x['cle'] for x in plan]
verif('vague 4 (film adulte sans cache connu) laissée à la file existante', 'film:900' not in cles)
verif('classe G (sous-titres) hors plan', 'film:5' not in cles)
films = [x['cle'] for x in plan if x['type'] == 'film']
verif('films : vague 1, puis enfants sans VF, puis le reste', films == ['film:774', 'film:881', 'film:700'], films)
saisons = [x['cle'] for x in plan if x['type'] == 'saison']
verif('saisons : confirmées en cache, puis Scooby-Doo S01, puis les sondages', saisons == ['serie:56:1', 'serie:36:1', 'serie:28:3'], saisons)
et = {'titres': {'film:774': {'statut': 'fait'}, 'film:881': {'statut': 'aucune', 'quand': 0}, 'film:700': {'statut': 'aucune', 'quand': 4102444800}}}
verif('à traiter : ni les faits, ni les « aucune » récents ; les anciens « aucune » reviennent',
      [x['cle'] for x in R.a_traiter(plan, et, 'film')] == ['film:881'])
et['titres']['film:881'] = {'statut': 'suivi'}
verif('à traiter : un import pas terminé (« suivi ») n\'est jamais repris tout seul', [x['cle'] for x in R.a_traiter(plan, et, 'film')] == [])

# ------------------------------------------------------------------ 8 bis. verdicts de l'écoute du 23/12 (titres « à vérifier »)
print('8 bis. verdicts de l\'écoute du 23/12')
vt = TMP + '/verifications.tsv'
ent_v = ['cle', 'verdict', 'langues_entendues', 'confiance', 'motif'] + ent
with open(vt, 'w') as f:
    f.write('\t'.join(ent_v) + '\n')
    for cle, verdict, cl, ty, i, titre, enf, ca in (('film:655', 'non-conforme', 'C', 'film', '655', 'Lucy (2014)', '0', 'oui'),
                                                    ('film:910', 'non-conforme', 'C', 'film', '910', 'Crawl (2019)', '0', '?'),
                                                    ('film:35', 'non-conforme', 'D', 'film', '35', 'Aladdin et le Roi des voleurs (1996)', '1', 'oui'),
                                                    ('serie:65:2', 'non-conforme', 'A', 'saison', '65', 'Fear the Walking Dead S02', '0', '?'),
                                                    ('serie:28:3', 'conforme', '', 'saison', '28', 'Lucifer S03', '0', '?'),
                                                    ('film:981', 'a-verifier', '', 'film', '981', 'La Belle au bois dormant (1959)', '1', 'oui')):
        v = dict.fromkeys(ent_v, '')
        v.update(cle=cle, verdict=verdict, motif='essai', classe=cl, type=ty, id_arr=i, titre=titre, enfants=enf, cache_conforme=ca, taille_go='1')
        f.write('\t'.join(v[k] for k in ent_v) + '\n')
R.VERIFS = vt
vs = R.verifications()
verif('Lucy confirmée VF seule : n\'est plus « à vérifier »', R.exclusion('film:655', 'Lucy', {}, vs) is None)
verif('FTWD S02 confirmée VF seule : n\'est plus « à vérifier »', R.exclusion('serie:65:2', 'FTWD', {}, vs) is None)
verif('verdict conforme : écarté « conforme » (rien à remplacer)', (R.exclusion('serie:28:3', 'Lucifer', {}, vs) or ('',))[0] == 'conforme')
verif('verdict « à vérifier » (mauvais fichier) : reste écarté', (R.exclusion('film:981', 'Belle', {}, vs) or ('',))[0] == 'a-verifier')
verif('sans verdict : Stargate Origins reste « à vérifier » (liste du script)', (R.exclusion('serie:40:1', 'Stargate', {}, vs) or ('',))[0] == 'a-verifier')
verif('verdict non-conforme mais « plus tard » de jmorin : Naruto Shippuden reste exclu',
      (R.exclusion('serie:91:13', 'Naruto Shippuden', {}, {'serie:91:13': {'verdict': 'non-conforme', 'motif': ''}}) or ('',))[0] == 'exclu')
plan_v = R.preparer(False)
pv = {x['cle']: x for x in plan_v}
verif('VF seule confirmée, adulte, cache vu : vague 1', pv.get('film:655', {}).get('vague') == 1, pv.get('film:655'))
verif('VF seule confirmée, adulte, cache non sondé : vague 1 aussi (pas la file lente)', pv.get('film:910', {}).get('vague') == 1, pv.get('film:910'))
verif('dessin animé enfant confirmé VF seule : vague 3', pv.get('film:35', {}).get('vague') == 3)
verif('saison confirmée VF seule : vague 2', pv.get('serie:65:2', {}).get('vague') == 2)
verif('ligne de l\'audit + verdict conforme : reste au plan mais écartée à l\'examen', 'serie:28:3' in pv)
verif('verdict « à vérifier » : pas ajouté au plan', 'film:981' not in pv)
verif('« à vérifier » déjà noté dans l\'état : réexaminé (verdict relu chaque nuit)',
      'film:655' in [x['cle'] for x in R.a_traiter(plan_v, {'titres': {'film:655': {'statut': 'a-verifier'}}}, 'film')])
R.VERIFS = TMP + '/absent-verifications.tsv'
R.TSV = tsv

# ------------------------------------------------------------------ 9. journal, avancement, script de retour de la nuit
print('9. journal et retour')
os.makedirs(R.NUITS, exist_ok=True)
CORB = TMP + '/corbeille'
TRIDENT = TMP + '/trident'
DEBRID = TMP + '/debrid'
R.CORBEILLE = {'movie': CORB + '/radarr', 'tv': CORB + '/sonarr'}
R.HOTE = (('/data/trident/films', TRIDENT), ('/mnt/debrid', DEBRID))
R.BIBLIO_FILE = TMP + '/biblio-file.jsonl'
R.FILE_REMUX = TMP + '/file-remux.json'
json.dump({'films': [{'id': 774, 'titre': 'My Cousin Rachel', 'etat': 'attente', 'motif': 'langue'}]}, open(R.FILE_REMUX, 'w'))
R.file_remux_marquer(774, 'langue-nuit', 'remplacé')
verif('file de remplacements : film remplacé mis de côté', json.load(open(R.FILE_REMUX))['films'][0]['etat'] == 'langue-nuit')
os.makedirs(CORB + '/radarr/My Cousin Rachel (2017)', exist_ok=True)
os.makedirs(TRIDENT + '/My Cousin Rachel (2017)', exist_ok=True)
os.makedirs(DEBRID + '/__all__', exist_ok=True)
open(CORB + '/radarr/My Cousin Rachel (2017)/My Cousin Rachel [Bluray-720p].mkv', 'w').write('ANCIEN')
open(DEBRID + '/__all__/rachel.mkv', 'w').write('NOUVEAU' * 10)
open(CORB + '/radarr/My Cousin Rachel (2017)/My Cousin Rachel [Bluray-720p].en.srt', 'w').write('ST')
os.symlink('/mnt/debrid/__all__/rachel.mkv', TRIDENT + '/My Cousin Rachel (2017)/My Cousin Rachel [MULTi][Bluray-1080p].mkv')
verif('lien valide (cible sous le débrideur)', R.lien_valide('/data/trident/films/My Cousin Rachel (2017)/My Cousin Rachel [MULTi][Bluray-1080p].mkv')[0])
verif('ancien fichier retrouvé dans la corbeille', R.dans_corbeille('movie', 'My Cousin Rachel [Bluray-720p].mkv') is not None)
open(CORB + '/radarr/My Cousin Rachel (2017)/Autre [WEB]_2.mkv', 'w').write('x')
verif('corbeille : nom suffixé « _2 » (nom déjà présent) retrouvé', (R.dans_corbeille('movie', 'Autre [WEB].mkv') or '').endswith('_2.mkv'))
verif('corbeille : un autre nom n\'est pas pris pour l\'ancien', R.dans_corbeille('movie', 'Autre [WEB]x.mkv') is None)
entree = {'cle': 'film:774', 'nuit': '20261222', 'date': '2026-12-22 22:30:00', 'titre': 'My Cousin Rachel (2017)', 'vague': 1, 'genre': 'movie', 'tmdb': 1,
          'avant': {'qualite': 'Bluray-720p', 'chemin': '/data/trident/films/My Cousin Rachel (2017)/My Cousin Rachel [Bluray-720p].mkv'},
          'apres': {'qualite': 'Bluray-1080p', 'fichiers': [{'id': 2, 'chemin': '/data/trident/films/My Cousin Rachel (2017)/My Cousin Rachel [MULTi][Bluray-1080p].mkv'}]},
          'corbeille': [{'avant': '/data/trident/films/My Cousin Rachel (2017)/My Cousin Rachel [Bluray-720p].mkv',
                         'corbeille': CORB + '/radarr/My Cousin Rachel (2017)/My Cousin Rachel [Bluray-720p].mkv'}],
          'retour': 'x --retour film:774 --appliquer', 'statut': 'fait'}
R.journal_ajouter(entree)
R.ecrire_json(R.PLAN, {'titres': plan})
av = R.avancement(plan, {'titres': {}})
verif('avancement : 1 / 1 en vague 1', av[1] == (1, 1), av)
R.script_retour_nuit('20261222')
sh = R.NUITS + '/retour-20261222.sh'
txt = open(sh).read()
verif('script de retour de la nuit : set -euo pipefail, une ligne par titre', 'set -euo pipefail' in txt and '--retour film:774 $A' in txt)
verif('script de retour : bash -n', subprocess.run(['bash', '-n', sh]).returncode == 0)
appels = []


class FauxArr:
    def __init__(self, svc):
        pass

    def __call__(self, m, chemin, corps=None, delai=0):
        appels.append((m, chemin))
        if chemin.startswith('/movie/'):
            return {'id': 774, 'path': '/data/trident/films/My Cousin Rachel (2017)', 'hasFile': True, 'movieFile': {'id': 2, 'path': entree['apres']['fichiers'][0]['chemin']}}
        return {}


Q.Arr = FauxArr
R.time.sleep = lambda s: None
R.retour_entree(entree, False)
verif('retour en lecture seule : rien de touché', os.path.islink(TRIDENT + '/My Cousin Rachel (2017)/My Cousin Rachel [MULTi][Bluray-1080p].mkv')
      and not any(m in ('DELETE', 'POST') for m, _ in appels))
R.retour_entree(entree, True)
verif('retour : ancien fichier remis à sa place', open(TRIDENT + '/My Cousin Rachel (2017)/My Cousin Rachel [Bluray-720p].mkv').read() == 'ANCIEN')
verif('retour : lien de la nouvelle version rangé dans la corbeille SANS être suivi (pas de recopie)',
      not os.path.lexists(TRIDENT + '/My Cousin Rachel (2017)/My Cousin Rachel [MULTi][Bluray-1080p].mkv')
      and any(os.path.islink(os.path.join(dp, f)) for dp, _, fs in os.walk(CORB + '/radarr/retours-langue') for f in fs))
verif('retour : contenu du débrideur intact', os.path.exists(DEBRID + '/__all__/rachel.mkv'))
verif('retour : sous-titres partis avec l\'ancien fichier remis aussi', os.path.exists(TRIDENT + '/My Cousin Rachel (2017)/My Cousin Rachel [Bluray-720p].en.srt'))
verif('retour : aucune suppression par l\'API (pas de DELETE)', not any(m == 'DELETE' for m, _ in appels))
k = [json.loads(l) for l in open(R.BIBLIO_FILE)]
verif('retour : file Kodi (ancienne fiche -> fichier remis, état vu reporté par kodi-biblio)', k and k[-1]['anciens'] and k[-1]['nouveaux']
      and k[-1]['nouveaux'][0].endswith('[Bluray-720p].mkv'))
verif('retour : film remis en attente dans la file de remplacements', json.load(open(R.FILE_REMUX))['films'][0]['etat'] == 'attente')
verif('retour : avancement revenu à 0', R.avancement(plan, {'titres': {}})[1] == (0, 1))

# ------------------------------------------------------------------ langue entendue par l'étape d'écoute (bazarr-etiquettes-20261223)
print('langue entendue (fichier d\'état de l\'écoute)')
os.makedirs(TMP + '/ecoute-hote/F', exist_ok=True)
open(TMP + '/ecoute-hote/F/f.avi', 'w').write('x' * 10)
R.HOTE = (('/data/trident/films', TMP + '/ecoute-hote'),)
P = lambda n, lg, c='haute': {'n': n, 'etiquette': 'und', 'langue': lg, 'confiance': c}
et = {'/data/trident/films/F/f.avi': {'taille': 10, 'pistes': [P(0, 'fre'), P(1, 'eng', 'moyenne')]}}
verif('piste 0 entendue (haute) : fre, sans nouvelle écoute', R.deja_entendue('/data/trident/films/F/f.avi', 0, False, et) == 'fre')
verif('piste 1 en confiance moyenne : None (écoute du script comme avant)', R.deja_entendue('/data/trident/films/F/f.avi', 1, False, et) is None)
verif('lecture chez le débrideur (réseau) : jamais lue', R.deja_entendue('/data/trident/films/F/f.avi', 0, True, et) is None)
open(TMP + '/ecoute-hote/F/f.avi', 'w').write('x' * 11)
verif('fichier changé depuis l\'écoute (autre taille) : None', R.deja_entendue('/data/trident/films/F/f.avi', 0, False, et) is None)
verif('fichier hors des dossiers connus : None', R.deja_entendue('/ailleurs/f.avi', 0, False, et) is None)
verif('état absent : None', R.deja_entendue('/data/trident/films/F/f.avi', 0, False, {}) is None)

shutil.rmtree(TMP, ignore_errors=True)
print('\n%d vérifications, %d en échec' % (len(OK) + len(KO), len(KO)))
sys.exit(1 if KO else 0)
