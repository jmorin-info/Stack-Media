#!/usr/bin/env python3
"""Tests hors ligne de sorties-monde.py et veille-nouveautes.py (chantier sorties-monde-20261224). Aucun réseau : flux, fiches et
gestionnaires simulés. Vérifie : première date mondiale (territoires US écartés, date numérique globale), avance sur la France, blocage
Radarr ; lecture d'un flux sans garder d'adresse ; CAM écarté ; film suivi + profil + cache -> une recherche ; titre ni demandé ni suivi ->
seulement proposé ; identifiant de cache absent -> rien ne se déclenche ; ligne du bilan seulement s'il y a du nouveau qui le concerne."""
import datetime, importlib.util, json, os, sys, tempfile
T = tempfile.mkdtemp()
os.environ.update(SM_SORTIE=T + '/page', SM_ETAT=T + '/etat', VN_SORTIE=T + '/page', VN_ETAT=T + '/etat')
R = '/srv/media-stack/scripts/sorties'
def charger(nom, f):
    s = importlib.util.spec_from_file_location(nom, f); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
SM = charger('sm', R + '/sorties-monde.py')
VN = charger('vn', R + '/veille-nouveautes.py')
ok = ko = 0
def verif(nom, c):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', nom)

# ---------------------------------------------------------------- dates mondiales
det = {'title': 'Film', 'releaseDate': '2026-11-20', 'digitalReleaseDate': '2026-12-28T00:00:00',
       'releaseDates': {'results': [
           {'isoCode': 'AS', 'releaseDate': [{'releaseDate': '2026-12-27', 'type': 4}]},
           {'isoCode': 'US', 'releaseDate': [{'releaseDate': '2026-11-20', 'type': 3}, {'releaseDate': '2027-02-10', 'type': 5}]},
           {'isoCode': 'NZ', 'releaseDate': [{'releaseDate': '2026-11-19', 'type': 3}, {'releaseDate': '2026-12-20', 'type': 4}]},
           {'isoCode': 'FR', 'releaseDate': [{'releaseDate': '2026-12-02', 'type': 3}, {'releaseDate': '2027-04-01', 'type': 4}]}]}}
f = SM.dates_par_pays(det)
m = SM.fiche_monde(f, {'isAvailable': False, 'minimumAvailability': 'released', 'inCinemas': '2026-11-20', 'digitalRelease': '2026-12-28'},
                   aujourdhui=datetime.date(2026, 12, 24))
verif('première salle mondiale : Nouvelle-Zélande', m['salle'] == {'date': '2026-11-19', 'pays': 'NZ', 'pays_nom': 'Nouvelle-Zélande'})
verif('territoire US écarté (veille par fuseau horaire)', m['numerique']['pays'] != 'AS')
verif('peut exister = 1re sortie numérique mondiale (NZ)', m['peut_exister']['date'] == '2026-12-20' and m['peut_exister']['type'] == 'numerique')
verif('date numérique globale rangée aux US', m['us']['numerique'] == '2026-12-28')
verif('dates françaises gardées à part', m['fr']['numerique'] == '2027-04-01' and m['fr']['salle'] == '2026-12-02')
verif('avance sur la France : 102 jours', m['avance_sur_fr_jours'] == 102)
verif('Radarr bloqué : date mondiale passée, Radarr pas encore « disponible »', m['radarr']['bloque'] and m['radarr']['retard_jours'] == 8)
m2 = SM.fiche_monde(f, {'isAvailable': True}, aujourdhui=datetime.date(2026, 12, 24))
verif('Radarr déjà disponible : pas bloqué', not m2['radarr']['bloque'])
verif('sans date numérique ni physique : peut_exister vide', SM.fiche_monde({'par_pays': {'US': {'salle': ['2026-12-18']}}})['peut_exister'] is None)

# ---------------------------------------------------------------- flux
XML = '''<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:torznab="http://torznab.com/schemas/2015/feed"><channel>
<item><title>Digger.2026.MULTi.VFF.2160p.WEB-DL.DV.HDR.DDP5.1.Atmos.H265-GRP</title><guid>https://exemple.invalid/api?t=get&amp;id=1&amp;apikey=SECRET</guid>
<pubDate>Thu, 24 Dec 2026 22:49:03 +0100</pubDate><size>20000000000</size><category>2000</category>
<torznab:attr name="category" value="2000" /><torznab:attr name="tmdbid" value="1248832" /><torznab:attr name="infohash" value="ABCDEF0123456789ABCDEF0123456789ABCDEF01" /></item>
<item><title>Digger 2026 HDCAM x264</title><guid>https://exemple.invalid/download/2?passkey=SECRET</guid><pubDate>Thu, 24 Dec 2026 22:00:00 +0100</pubDate>
<size>1500000000</size><category>2000</category><torznab:attr name="category" value="2000" /><torznab:attr name="imdb" value="1234567" /></item>
</channel></rss>'''
el = VN.lire_flux(XML, 'Indexeur A')
verif('flux : deux éléments lus', len(el) == 2)
verif('flux : aucune adresse ni clé gardée', 'SECRET' not in json.dumps(el) and 'exemple.invalid' not in json.dumps(el))
verif('flux : identifiants lus', el[0]['tmdb'] == 1248832 and el[0]['hash'] == 'abcdef0123456789abcdef0123456789abcdef01' and el[1]['imdb'] == 'tt1234567')
verif('flux : sans identifiant de cache -> clé par indexeur et titre', VN.cle_element(el[1]) == 'Indexeur A|Digger 2026 HDCAM x264')
verif('genre par catégorie', VN.genre_de(el[0]) == 'movie' and VN.genre_de({'cats': [5000, 105000]}) == 'tv')

# ---------------------------------------------------------------- classement et rapprochement (gestionnaires simulés)
WEB = {'quality': {'quality': {'name': 'WEBDL-2160p', 'resolution': 2160}}}
CAM = {'quality': {'quality': {'name': 'CAM', 'resolution': 0}}}
profil = {'items': [{'allowed': True, 'items': [{'quality': {'name': 'WEBDL-2160p'}}, {'quality': {'name': 'Bluray-2160p'}}]},
                    {'allowed': True, 'quality': {'name': 'Remux-2160p'}}], 'minFormatScore': -400}
digger = {'id': 7, 'tmdbId': 1248832, 'title': 'Digger', 'year': 2026, 'monitored': True, 'hasFile': False, 'qualityProfileId': 1, 'runtime': 110}
autre = {'id': 8, 'tmdbId': 555, 'title': 'Inconnu', 'year': 2026, 'monitored': False, 'hasFile': False, 'qualityProfileId': 1}
def faux_radarr(parses):
    def r(meth, chemin, corps=None, **k):
        if chemin.startswith('/parse'):
            import urllib.parse
            return parses[urllib.parse.unquote(chemin.split('=', 1)[1])]
        if meth == 'POST':
            appels.append((chemin, corps)); return {}
        raise AssertionError(chemin)
    return r
appels = []
parses = {el[0]['titre']: {'parsedMovieInfo': dict(WEB, languages=[{'name': 'French'}, {'name': 'English'}], movieTitle='Digger', year=2026),
                           'movie': digger, 'customFormats': [], 'customFormatScore': 120},
          el[1]['titre']: {'parsedMovieInfo': dict(CAM, languages=[], movieTitle='Digger', year=2026), 'movie': digger, 'customFormats': [], 'customFormatScore': 0},
          'Inconnu.2026.2160p.WEB-DL.DV-GRP': {'parsedMovieInfo': dict(WEB, languages=[], movieTitle='Inconnu', year=2026), 'movie': autre,
                                               'customFormats': [], 'customFormatScore': 0}}
ctx = {'par_tmdb': {1248832: digger, 555: autre}, 'par_imdb': {}, 'profils': {1: profil}, 'monde': {}, 'monde_titres': {}, 'ma_liste': set(), 'gouts': None}
rad = faux_radarr(parses)
r = VN.juger_film(el[0], rad, ctx, None, None)
verif('film suivi sans fichier : « tu l\'attends », accepté par le profil', r['pourquoi'] and r['accepte_par_profil'] and r['francais'] is True)
verif('qualité dite « annoncée »', 'annoncé' in r['qualite'] and r['qualite'].startswith('4K · WEB · Dolby Vision'))
r2 = VN.juger_film(el[1], rad, ctx, None, None)
verif('CAM toujours écarté', bool(r2.get('ecarte')))
r3 = VN.juger_film({'titre': 'Inconnu.2026.2160p.WEB-DL.DV-GRP', 'quand': None, 'taille': 1, 'hash': 'aa' * 20, 'tmdb': None, 'imdb': None,
                    'indexeur': 'Indexeur A', 'cats': [2000]}, rad, ctx, None, None)
verif('ni demandé ni suivi : ne concerne pas, jamais déclenché', r3['pourquoi'] == [] and '_film' not in r3)

# déclencheur : budget, plafond, espace, mesure simulés
Q = VN.Q
Q.budget_requetes = lambda cout=0, fond=True: (True, 'essai')
Q.plafond_autoriser = lambda *a, **k: (True, '')
Q.plafond_noter = lambda *a, **k: None
Q.garde_espace_remplacement = lambda *a, **k: (True, 900, 600)
class FauxMAP:
    @staticmethod
    def mesurer(tmdb, h): return {'h': 2160, 'duree': 6500}
VN.module = lambda nom, chemin: FauxMAP
r['prenable'] = 'oui (prêt chez le débrideur)'
verif('bonne version en cache pour un film suivi : une recherche Radarr', VN.declencher(r, rad).startswith('prise lancée') and appels == [('/command', {'name': 'MoviesSearch', 'movieIds': [7]})])
verif('pas deux recherches en 24 h', VN.declencher(r, rad).startswith('recherche déjà lancée') and len(appels) == 1)
os.remove(VN.DECL)
sans = dict(r, hash=None); sans['prenable'] = VN.prenable(sans, verifier=False)
verif('identifiant de cache non publié : prenable inconnu, rien ne se déclenche', sans['prenable'].startswith('inconnu') and VN.declencher(sans, rad).startswith('proposé') and len(appels) == 1)
hors = dict(r, accepte_par_profil=False)
verif('qualité hors profil : proposé seulement', VN.declencher(hors, rad).startswith('proposé') and len(appels) == 1)
class Courte:
    @staticmethod
    def mesurer(tmdb, h): return {'h': 2160, 'duree': 600}
VN.module = lambda nom, chemin: Courte
verif('lecture : durée trop courte (faux) -> écarté', VN.declencher(r, rad).startswith('écarté à la lecture') and len(appels) == 1)

# ---------------------------------------------------------------- bilan
n = datetime.datetime(2026, 12, 25, 6, 30).astimezone()
els = [{'genre': 'movie', 'titre': 'Digger', 'quand': '2026-12-25T01:10:00+01:00', 'pourquoi': ['x']},
       {'genre': 'tv', 'titre': 'Série', 'saison': 2, 'quand': '2026-12-24T23:00:00+01:00', 'pourquoi': ['x']},
       {'genre': 'movie', 'titre': 'Rien pour lui', 'quand': '2026-12-25T02:00:00+01:00', 'pourquoi': []},
       {'genre': 'movie', 'titre': 'Hier midi', 'quand': '2026-12-24T12:00:00+01:00', 'pourquoi': ['x']}]
verif('bilan : seulement ce qui le concerne, paru cette nuit', VN.ligne_bilan(els, n) == 'Paru cette nuit : Digger, Série (S02)')
verif('bilan : rien de nouveau -> aucune ligne', VN.ligne_bilan(els[2:], n) is None)
sys.path.insert(0, '/srv/media-stack/scripts'); import lib_commun as lc
verif('bilan : message rangé au bilan, jamais sonnant (jour et nuit)', lc.regle_de('Paru cette nuit : Digger') == ('veille-paru', 'B', 'bilan', 'bilan'))
# goûts (intelligence-20261224, suite 3) : proposition seulement, jamais de prise
import time as _t
dg = tempfile.mkdtemp()
json.dump({'maj': _t.time(), 'profil': 'parent', 'pour_toi': [{'cle': 'film-555', 'tmdb': 555, 'score': 82, 'raison': 'Parce que tu as aimé « X ».'}],
           'bibliotheque': [{'cle': 'film-556', 'score': 40, 'raison': 'r'}]}, open(dg + '/scores-parent.json', 'w'))
json.dump({'maj': _t.time() - 30 * 86400, 'pour_toi': [{'cle': 'film-557', 'score': 99, 'raison': 'vieux'}]}, open(dg + '/scores-camille.json', 'w'))
g = VN.lire_gouts(dg)
verif('goûts : fichier frais lu, fichier vieux de 30 jours ignoré', 'film-555' in g and 'film-557' not in g)
verif('goûts : score bas non montré', VN.pourquoi_gouts(g, 'film-556') is None)
appels.clear()
ctx['gouts'] = g
r4 = VN.juger_film({'titre': 'Inconnu.2026.2160p.WEB-DL.DV-GRP', 'quand': None, 'taille': 1, 'hash': 'aa' * 20, 'tmdb': None, 'imdb': None,
                    'indexeur': 'Indexeur A', 'cats': [2000]}, rad, ctx, None, None)
verif('goûts : titre ni demandé ni suivi -> proposé avec la raison, jamais déclenché',
      r4['pourquoi'] == ['Proche de tes goûts : Parce que tu as aimé « X »'] and '_film' not in r4 and r4['action'] == 'proposé' and appels == [])
print(f'sorties-monde : {ok} vérifications, {ko} échec(s)')
sys.exit(1 if ko else 0)
