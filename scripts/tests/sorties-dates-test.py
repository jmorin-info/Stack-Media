#!/usr/bin/env python3
"""Essais hors ligne de la veille des dates (scripts/sorties/dates_lib.py et dates-veille.py, chantier ia-autour-20261225). Aucun réseau,
aucun fichier de la station : tout est fabriqué ici. Vérifie : dates en nombre (jamais en texte), règle mesurée et estimation avec fourchette,
niveaux de confiance (Radarr et la base de films = une seule origine), dates de remplissage, changements (repoussé, avancé, annoncé), séries
recoupées par la seconde source, « vient d'être annoncé » sans rien au premier passage, cadence (plafond, arrêt à la première erreur)."""
import datetime, importlib.util, json, os, sys, tempfile, urllib.error
T = tempfile.mkdtemp()
os.environ.update(SM_SORTIE=T + '/page', SM_ETAT=T + '/etat', DV_CALENDRIER=T + '/calendrier.json')
R = '/srv/media-stack/scripts/sorties'
sys.path.insert(0, R)
def charger(nom, f):
    s = importlib.util.spec_from_file_location(nom, f); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
import dates_lib as DL
DV = charger('dv', R + '/dates-veille.py')
ok = ko = 0
def verif(nom, c):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', nom)

A = datetime.date(2026, 12, 25)
J = lambda n: (A + datetime.timedelta(days=n)).isoformat()
M = DL.ep(A) + 3600

# ---------------------------------------------------------------- nombres
verif('epoch de midi UTC, entier', DL.ep('2026-12-25') == 1798200000 and isinstance(DL.ep('2026-12-25'), int))
verif('aller et retour', DL.de_ep(DL.ep('2027-02-12')) == datetime.date(2027, 2, 12))
verif('date illisible : None, pas d\'erreur', DL.ep('bientôt') is None and DL.de_ep('x') is None)
verif('1er janvier et 31 décembre : remplissage', DL.remplissage('2027-01-01') and DL.remplissage('2026-12-31') and not DL.remplissage('2027-02-12'))
verif('date en français', DL.date_fr('2027-02-01', A) == '1er février 2027' and DL.date_fr('2026-12-28', A) == '28 décembre')

# ---------------------------------------------------------------- règle mesurée
def film(i, ecart, studio='Indépendant', phys=None, annee=2023):
    c = datetime.date(annee, 1, 1) + datetime.timedelta(days=i * 20)
    return {'tmdbId': 1000 + i, 'title': 'F%d' % i, 'inCinemas': c.isoformat(), 'digitalRelease': (c + datetime.timedelta(days=ecart)).isoformat(),
            'physicalRelease': (c + datetime.timedelta(days=phys)).isoformat() if phys else None, 'studio': studio, 'hasFile': True}
FILMS = [film(i, e, phys=e + 35) for i, e in enumerate([30, 40, 45, 48, 50, 55, 55, 60, 62, 70, 90, 120])]
FILMS += [film(20 + i, e, 'Walt Disney Pictures') for i, e in enumerate([60, 62, 65, 65, 70, 72, 83, 90])]
FILMS += [film(40, 0), film(41, 3), film(42, 400), film(43, 50, annee=2015)]
r = DL.regle(FILMS, A)
verif('20 films mesurés, 2 sorties directes écartées, l\'écart de 400 jours et le film de 2015 aussi', r['n'] == 20 and r['directs'] == 2)
verif('famille Disney : sa propre règle (8 films)', r['familles']['Disney']['n'] == 8 and r['familles']['Disney']['mediane'] == 67)
verif('pas de famille « autre »', 'autre' not in r['familles'])
verif('médiane et fourchette globales', r['global']['mediane'] == 62 and r['global']['p10'] <= 45 and r['global']['p90'] >= 83)
verif('essai rejoué présent, comparé à salle + 60', r['rejoue']['n'] == 20 and 'salle_plus_60' in r['rejoue'] and 0 <= r['rejoue']['dans_la_fourchette_pct'] <= 100)
verif('physique mesuré', r['physique']['n'] == 12 and r['num_vers_physique']['mediane'] == 35)
e = DL.estimer(J(10), 'autre', r, A)
verif('film pas encore en salle : salle + médiane', DL.de_ep(e['t']) == A + datetime.timedelta(days=10 + 62) and e['t_min'] < e['t'] < e['t_max'] and e['segment'] == 'tous')
e2 = DL.estimer(J(-70), 'autre', r, A)
verif('70 jours après la salle : seuls les films plus lents comptent, la date est dans le futur', e2 and DL.de_ep(e2['t']) > A and DL.de_ep(e2['t_min']) >= A)
verif('délai dépassé : aucune estimation (on ne sait pas)', DL.estimer(J(-300), 'autre', r, A) is None)
verif('famille connue : sa règle', DL.estimer(J(0), 'Disney', r, A)['segment'] == 'Disney')
verif('sans règle : rien', DL.estimer(J(0), 'autre', DL.regle([], A), A) is None)

# ---------------------------------------------------------------- confiance
d, c = DL.confiance([('base-films', J(30)), ('radarr', J(30))])
verif('Radarr et la base de films : une seule origine, donc « une_source »', c['confiance'] == 'une_source' and c['sources'] == ['base-films', 'radarr'])
d, c = DL.confiance([('base-films', J(30)), ('wikidata', J(31))])
verif('deux origines d\'accord à un jour près : « confirmee »', c['confiance'] == 'confirmee' and c['desaccord'] is None)
d, c = DL.confiance([('sonarr', J(5)), ('tvmaze', J(12))])
verif('désaccord dit, avec l\'écart', c['confiance'] == 'une_source' and c['desaccord'][0]['jours'] == 7 and isinstance(c['desaccord'][0]['t'], int))
verif('aucun avis : rien', DL.confiance([]) == (None, None))

PP = {'AS': {'numerique': [J(38)]}, 'US': {'salle': [J(-20)], 'numerique': [J(40)]}, 'FR': {'salle': [J(-13)], 'physique': [J(110)]},
      'BR': {'numerique': [J(35)]}, 'NZ': {'salle': [J(-21)]}}
dates = DL.dates_film(PP, {'inCinemas': J(-21), 'digitalRelease': J(40)})
par = {(x['type'], x['zone']): x for x in dates}
verif('territoire rattaché aux États-Unis écarté', par[('numerique', 'monde')]['pays'] == 'BR')
verif('pays mineur signalé', par[('numerique', 'monde')]['pays_mineur'] and not par[('numerique', 'us')]['pays_mineur'])
verif('cinéma France, cinéma États-Unis, première mondiale', DL.de_ep(par[('salle', 'fr')]['t']).isoformat() == J(-13) and par[('salle', 'us')]['pays_nom'] == 'États-Unis'
      and par[('salle', 'monde')]['pays'] == 'NZ' and 'radarr' in par[('salle', 'monde')]['sources'])
verif('Radarr en désaccord sur le numérique : noté', par[('numerique', 'monde')]['desaccord'][0]['source'] == 'radarr')
verif('toutes les dates en entier', all(isinstance(x['t'], int) for x in dates))
dd = DL.dates_film({'US': {'salle': [J(-30)], 'numerique': ['2027-01-01']}})
verif('1er janvier : date douteuse', [x for x in dd if x['type'] == 'numerique'][0]['douteuse'])

# ---------------------------------------------------------------- la date en vidéo, une seule
v = DL.video(dates, None, r, A)
verif('date annoncée : pas une estimation', v['estimee'] is False and v['confiance'] == 'une_source' and DL.de_ep(v['t']).isoformat() == J(35) and v['libelle'].startswith('En vidéo le '))
v = DL.video(dd, None, r, A)
verif('date douteuse écartée : estimation dite « date estimée », avec fourchette', v['estimee'] and v['confiance'] == 'estimee' and 'date estimée, entre le' in v['libelle']
      and v['t_min'] <= v['t'] <= v['t_max'] and v['base']['zone'] == 'us' and 'médiathèque' in v['explication'])
v = DL.video(DL.dates_film({'US': {'salle': [J(-300)]}}), None, r, A)
verif('délai dépassé : « pas encore annoncée », aucune date', v['t'] is None and v['confiance'] == 'inconnue' and 'pas encore annoncée' in v['libelle'])
v = DL.video(DL.dates_film({'US': {'salle': [J(-60)], 'numerique': [J(-5)]}}), None, r, A, constat=M - 86400)
verif('parution vue par la veille : « constatee »', v['confiance'] == 'constatee' and v['passee'] and v['libelle'].startswith('En vidéo depuis'))
v = DL.video(DL.dates_film({'US': {'salle': [J(-60)]}}), None, r, A, constat=M - 86400)
verif('parue sans date annoncée : le constat fait la date', v['confiance'] == 'constatee' and v['t'] == M - 86400)
v = DL.video(DL.dates_film({'US': {'salle': [J(-10)]}, 'NL': {'physique': ['2000-05-04']}}), None, r, A)
verif('vidéo bien avant la salle (autre édition) : écartée', v['estimee'])

# ---------------------------------------------------------------- changements
s1 = {'numerique|monde': DL.ep(J(40)), 'salle|us': DL.ep(J(-20))}
verif('premier relevé : aucun changement', DL.changements(None, s1, 'film-1', M, A) == [])
ch = DL.changements(s1, dict(s1, **{'numerique|monde': DL.ep(J(54))}), 'film-1', M, A, 'Film')
verif('repoussé de 14 jours', len(ch) == 1 and ch[0]['sens'] == 'repousse' and ch[0]['jours'] == 14 and 'repoussée au' in ch[0]['libelle'] and 'au lieu du' in ch[0]['libelle'])
ch2 = DL.changements(s1, dict(s1, **{'numerique|monde': DL.ep(J(30)), 'physique|monde': DL.ep(J(90))}), 'film-1', M, A)
verif('avancé, et une date annoncée', {c['sens'] for c in ch2} == {'avance', 'annonce'})
verif('date retirée', DL.changements(s1, {'salle|us': s1['salle|us']}, 'film-1', M, A)[0]['sens'] == 'retire')
verif('vieille date corrigée : ignorée', DL.changements({'salle|us': DL.ep('1998-10-22')}, {'salle|us': DL.ep('1998-10-23')}, 'film-2', M, A) == [])
rp = DL.repousse(ch, M)
verif('« Repoussé au … » pour la carte', rp['libelle'].startswith('Repoussé au ') and rp['jours'] == 14 and isinstance(rp['apres'], int))
verif('report de plus de 45 jours : plus dit', DL.repousse(ch, M + 50 * 86400) is None)
verif('une simple annonce n\'est pas un report', DL.repousse([c for c in ch2 if c['sens'] == 'annonce'], M) is None)

# ---------------------------------------------------------------- séries
TV = {'id': 82, 'status': 'Running', '_embedded': {'nextepisode': {'season': 3, 'number': 4, 'airstamp': J(3) + 'T02:00:00+00:00', 'airdate': J(2)},
                                                     'previousepisode': {'season': 3, 'number': 3, 'airstamp': J(-4) + 'T02:00:00+00:00'}}}
tv = DL.lire_tvmaze(TV)
verif('fiche de la seconde source lue', tv['statut'] == 'Running' and tv['prochain']['s'] == 3 and tv['prochain']['e'] == 4 and isinstance(tv['prochain']['t'], int))
S = {'id': 7, 'tmdbId': 500, 'tvdbId': 900, 'tvMazeId': 82, 'title': 'Série', 'status': 'continuing', 'nextAiring': J(3) + 'T02:00:00Z',
     'seasons': [{'seasonNumber': 0}, {'seasonNumber': 2, 'statistics': {'episodeFileCount': 8, 'totalEpisodeCount': 8, 'previousAiring': J(-400) + 'T02:00:00Z'}},
                 {'seasonNumber': 3, 'statistics': {'episodeFileCount': 3, 'totalEpisodeCount': 8, 'nextAiring': J(3) + 'T02:00:00Z', 'previousAiring': J(-4) + 'T02:00:00Z'}}]}
x = DL.serie(S, tv, A)
verif('prochaine diffusion confirmée par deux sources', x['prochain']['confiance'] == 'confirmee' and x['prochain']['s'] == 3 and x['prochain']['e'] == 4)
verif('statuts d\'accord', x['statuts_d_accord'] is True and x['statut_libelle'] == 'en cours' and x['derniere_saison'] == 3)
x1 = DL.serie(S, None, A)
verif('sans la seconde source : une seule source', x1['prochain']['confiance'] == 'une_source' and x1['statut_source2'] is None)
tv_d = DL.lire_tvmaze(dict(TV, _embedded={'nextepisode': {'season': 3, 'number': 4, 'airstamp': J(10) + 'T02:00:00+00:00'}}))
verif('sources en désaccord : dit, date de Sonarr gardée', DL.serie(S, tv_d, A)['prochain']['desaccord'][0]['jours'] == 7 and DL.serie(S, tv_d, A)['prochain']['t'] == DL.instant(S['nextAiring']))
S4 = dict(S, nextAiring=None, status='ended', seasons=S['seasons'][:2] + [{'seasonNumber': 4, 'monitored': False, 'statistics': {'episodeFileCount': 0, 'totalEpisodeCount': 2}}])
verif('saison sans date après la dernière diffusée : à venir', DL.serie(dict(S4, _saisons={'4': {'debut': None, 'episodes': 2}}), None, A)['saison_a_venir'] == {'s': 4, 't': None})
verif('saison datée dans le futur : à venir, avec sa date', DL.serie(dict(S4, _saisons={'4': {'debut': M + 86400 * 40, 'episodes': 2}}), None, A)['saison_a_venir'] == {'s': 4, 't': M + 86400 * 40})
verif('vieille saison absente (déjà diffusée) : pas « à venir »', DL.serie(dict(S4, _saisons={'4': {'debut': M - 86400 * 900, 'episodes': 2}}), None, A)['saison_a_venir'] is None)
verif('sans les dates des épisodes : on ne dit rien', DL.serie(S4, None, A)['saison_a_venir'] is None)
verif('dates des épisodes par saison', DV.saisons_dates([{'seasonNumber': 4, 'airDateUtc': J(40) + 'T02:00:00Z'}, {'seasonNumber': 4, 'airDateUtc': J(33) + 'T02:00:00Z'}, {'seasonNumber': 5}])
      == {'4': {'debut': DL.instant(J(33) + 'T02:00:00Z'), 'episodes': 2}, '5': {'debut': None, 'episodes': 1}})

# ---------------------------------------------------------------- vient d'être annoncé
COLS = [{'tmdbId': 87096, 'title': 'Saga', 'movies': [{'tmdbId': 1, 'isExisting': True, 'year': 2009, 'title': 'Un'},
                                                      {'tmdbId': 2, 'isExisting': False, 'year': 2029, 'title': 'Deux', 'status': 'announced'},
                                                      {'tmdbId': 3, 'isExisting': False, 'year': 2012, 'title': 'Vieux'}]},
        {'tmdbId': 5, 'title': 'Pas chez toi', 'movies': [{'tmdbId': 9, 'isExisting': False, 'year': 2028, 'title': 'Autre'}]}]
sg = DL.suites_connues(COLS, 2026)
verif('suites des sagas possédées seulement, à venir seulement', list(sg) == ['saga-87096'] and list(sg['saga-87096']['films']) == ['2'])
es = {'serie-500': {'tmdb': 500, 'titre': 'Série', 'statut': 'ended', 'statut_source2': 'Ended', 'derniere_saison': 3}}
verif('premier passage : rien n\'est « annoncé »', DL.annonces(None, sg, es, M) == [])
COLS[0]['movies'].append({'tmdbId': 4, 'isExisting': False, 'year': 2031, 'title': 'Trois', 'status': 'announced'})
an = DL.annonces({'sagas': sg, 'series': es}, DL.suites_connues(COLS, 2026),
                 {'serie-500': dict(es['serie-500'], statut='continuing', derniere_saison=4)}, M)
verif('nouveau film de la saga, nouvelle saison, reprise', sorted(a['sorte'] for a in an) == ['reprise', 'saison', 'suite'] and 'Trois (2031)' in [a for a in an if a['sorte'] == 'suite'][0]['libelle'])
verif('une annonce ne demande rien (aucune action dans la fiche)', all('action' not in a and 'demander' not in json.dumps(a) for a in an))
an2 = DL.annonces({'sagas': sg, 'series': es}, sg, {'serie-500': dict(es['serie-500'], statut_source2='Running')}, M)
verif('reprise vue par la seconde source seule', [a['sorte'] for a in an2] == ['reprise'])

# ---------------------------------------------------------------- seconde source des films (prête, pas en service)
wd = DL.wikidata_lire({'results': {'bindings': [{'tmdb': {'value': '77'}, 'date': {'value': J(-20) + 'T00:00:00Z'}, 'pays': {'value': 'US'}},
                                               {'tmdb': {'value': '77'}, 'date': {'value': J(5) + 'T00:00:00Z'}, 'pays': {'value': 'FR'}, 'format': {'value': 'Q1'}},
                                               {'tmdb': {'value': '77'}, 'date': {'value': J(-13) + 'T00:00:00Z'}}]}})
verif('réponse lue : salle aux États-Unis seulement', wd == {77: {('salle', 'us'): datetime.date.fromisoformat(J(-20))}})
verif('requête : identifiants publics seulement', '"77"' in DL.wikidata_requete([77]) and 'P4947' in DL.wikidata_requete([77]))
dc = DL.dates_film({'US': {'salle': [J(-20)]}}, None, wd[77])
verif('salle confirmée par deux sources', [x for x in dc if x['zone'] == 'us'][0]['confiance'] == 'confirmee')
DV.SIMULER = False
src = DV.Source('essai', 2, ouvrir=lambda *a, **k: (_ for _ in ()).throw(AssertionError('aucun appel attendu')))
verif('sans contact choisi : rien ne part vers la seconde source des films', DV.wikidata_films([77], {}, src) == {} and src.n == 0)

# ---------------------------------------------------------------- cadence
DV.PAUSE_S = 0
appels = []
class Rep:
    def __init__(s, d): s.d = d
    def __enter__(s): return s
    def __exit__(s, *a): return False
    def read(s): return json.dumps(s.d).encode()
def ouvrir(req, timeout=0):
    appels.append((req.full_url, req.get_header('User-agent')))
    if len(appels) == 3:
        raise urllib.error.HTTPError(req.full_url, 429, 'trop', {}, None)
    return Rep(TV)
src = DV.Source('essai', 10, ouvrir)
series = [dict(S, id=i, tvdbId=900 + i, title='S%d' % i) for i in range(6)]
cache = {}
tvs = DV.tvmaze_series(series, cache, src, M)
verif('arrêt à la première erreur, sans boucle', len(appels) == 3 and src.arret == 'HTTP 429' and len(tvs) == 2)
verif('agent utilisateur générique, identifiant public seulement', all(a[1] == DV.AGENT and '/shows/82?' in a[0] for a in appels) and 'parent' not in DV.AGENT.lower())
appels.clear(); src = DV.Source('essai', 10, ouvrir)
DV.tvmaze_series(series[:2], cache, src, M + 3600)
verif('cache : pas de nouvel appel pour une fiche fraîche', appels == [])
appels.clear(); src = DV.Source('essai', 2, lambda req, timeout=0: (appels.append(1), Rep(TV))[1])
DV.tvmaze_series(series, {}, src, M)
verif('plafond par passage tenu', len(appels) == 2)
appels.clear(); cache_i = {}
inconnue = [dict(S, id=50, tvdbId=555, tvMazeId=None)]
DV.tvmaze_series(inconnue, cache_i, DV.Source('essai', 10, lambda req, timeout=0: (appels.append(req.full_url), Rep({}))[1]), M)
DV.tvmaze_series(inconnue, cache_i, DV.Source('essai', 10, lambda req, timeout=0: (appels.append(req.full_url), Rep({}))[1]), M + 3600)
verif('série inconnue de la seconde source : demandée une fois, pas à chaque passage', len(appels) == 1 and 'thetvdb=555' in appels[0] and cache_i['555']['absente'])
DV.SIMULER = True
appels.clear(); DV.tvmaze_series(series, {}, DV.Source('essai', 10, ouvrir), M)
verif('simulation : aucun appel', appels == [])

# ---------------------------------------------------------------- de bout en bout, deux passages
RAD = FILMS + [{'tmdbId': 77, 'title': 'Attendu', 'inCinemas': J(-20), 'studio': 'Walt Disney Pictures', 'hasFile': False, 'monitored': True},
               {'tmdbId': 78, 'title': 'Daté', 'inCinemas': J(-30), 'digitalRelease': J(20), 'hasFile': False, 'monitored': True}]
CACHE = {'77': {'titre': 'Attendu', 'par_pays': {'US': {'salle': [J(-20)]}, 'FR': {'salle': [J(-13)]}}},
         '78': {'titre': 'Daté', 'par_pays': {'US': {'salle': [J(-30)], 'numerique': [J(20)]}}}}
CAL = {'titres': {'film-77': {'genre': 'movie', 'tmdb': 77, 'etat': {'code': 'salle'}, 'prenable': None},
                  'film-78': {'genre': 'movie', 'tmdb': 78, 'etat': {'code': 'bientot_video'}, 'prenable': {'date': J(20)}},
                  'film-99': {'genre': 'movie', 'tmdb': 99, 'etat': {'code': 'salle'}, 'prenable': None}}}
doc, hist, ann, _ = DV.construire(RAD, COLS, [S], CACHE, {7: tv}, {}, {}, None, None, CAL, M, A)
verif('aucune date en texte dans le fichier de la page', DV.sans_texte_de_date({k: v for k, v in doc.items() if k != 'forme'}) == [])
verif('le garde-fou voit une date en texte et un epoch en texte', DV.sans_texte_de_date({'a': [{'x': '2027-02-12'}], 'b': {'t': '1798200000'}}) == ['.a[0].x', '.b.t'])
verif('film sans date annoncée : estimé (règle Disney)', doc['titres']['film-77']['video']['estimee'] and doc['titres']['film-77']['video']['regle']['segment'] == 'Disney')
verif('film daté : annoncé, pas estimé', doc['titres']['film-78']['video']['confiance'] == 'une_source' and not doc['titres']['film-78']['video']['estimee'])
c = doc['chiffres']
verif('chiffres avant / après du calendrier', c['calendrier_avant'] == {'films_pas_encore_en_video': 3, 'sans_date': 2}
      and c['calendrier_apres']['date_estimee'] == 1 and c['calendrier_apres']['date_annoncee'] == 1 and c['calendrier_apres']['hors_du_fichier'] == 1)
verif('série confirmée comptée', c['series']['dont_confirmee'] == 1)
verif('premier passage : ni changement ni annonce', hist['changements'] == [] and doc['annonces'] == [] and doc['titres']['film-78']['repousse'] is None)
verif('suite à venir connue, sans annonce', [a['titre'] for a in doc['a_venir_connu'] if a['sorte'] == 'suite'] == ['Deux', 'Trois'])
verif('règle publiée sans la liste des écarts', 'ecarts' not in doc['regle']['global'] and 'ecarts' not in doc['regle']['familles']['Disney'])
CACHE2 = json.loads(json.dumps(CACHE)); CACHE2['78']['par_pays']['US']['numerique'] = [J(41)]; CACHE2['77']['par_pays']['US']['numerique'] = [J(45)]
RAD2 = [dict(f, digitalRelease=J(41)) if f['tmdbId'] == 78 else f for f in RAD]
doc2, hist2, ann2, _ = DV.construire(RAD2, COLS, [S], CACHE2, {7: tv}, {}, {}, json.loads(json.dumps(hist)), json.loads(json.dumps(ann)), CAL, M + 86400, A)
verif('deuxième passage : « Repoussé au … » sur le film daté', (doc2['titres']['film-78']['repousse'] or {}).get('jours') == 21
      and doc2['titres']['film-78']['repousse']['libelle'].startswith('Repoussé au '))
verif('deuxième passage : date qui vient d\'être annoncée', [a['sorte'] for a in doc2['annonces'] if a['cle'] == 'film-77'] == ['date', 'date']
      and not doc2['titres']['film-77']['video']['estimee'])
verif('l\'estimation est remplacée par la vraie date dès qu\'elle est connue', doc2['titres']['film-77']['video']['confiance'] == 'une_source')
verif('toujours aucune date en texte', DV.sans_texte_de_date({k: v for k, v in doc2.items() if k != 'forme'}) == [])
S_apres = dict(S, nextAiring=J(10) + 'T02:00:00Z', seasons=S['seasons'][:2] + [dict(S['seasons'][2], statistics=dict(S['seasons'][2]['statistics'], nextAiring=J(10) + 'T02:00:00Z'))])
doc3, hist3, _, _ = DV.construire(RAD2, COLS, [S_apres], CACHE2, {}, {}, {}, json.loads(json.dumps(hist2)), ann2, CAL, M + 2 * 86400, A)
verif('épisode d\'une série repoussé d\'une semaine', [c['sens'] for c in doc3['titres']['serie-500']['changements']] == ['repousse'])
DV.SIMULER = True
DV.ecrire(T + '/page/dates.json', doc)
verif('simulation : rien d\'écrit', not os.path.exists(T + '/page/dates.json'))

# environnement-20261225 : le libellé de la seconde source des films suit le réglage (le 25/12 il restait « pas en service » après 17:45)
verif('libellé Wikidata : en service quand un contact est posé', 'en service' in DV.libelle_wikidata({'wikidata_contact': 'https://exemple.invalid/contact'})
      and 'pas en service' not in DV.libelle_wikidata({'wikidata_contact': 'https://exemple.invalid/contact'}))
verif('libellé Wikidata : pas en service sans contact', 'pas en service' in DV.libelle_wikidata({}) and 'pas en service' in DV.libelle_wikidata(None))

print('%d vérifications, %d échec(s)' % (ok + ko, ko))
sys.exit(1 if ko else 0)
