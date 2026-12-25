#!/usr/bin/env python3
"""Dates de sortie MONDIALES des titres attendus (chantier sorties-monde-20261224, demande de jmorin : « par rapport aux US, pas que la France »).

Écrit config/demandes/data/sorties/monde.json (644, atomique, hors git : il nomme ses titres) pour la page et pour la veille des nouveautés :
  films  : attendus de Radarr (suivis sans fichier), Ma liste, films manquants des sagas commencées (sortis il y a moins d'un an ou à venir) ;
           pour chacun, la PREMIÈRE date mondiale par type (salle, numérique, physique, télé) avec le pays, les dates US et françaises, et
           « peut exister » = la plus ancienne date numérique ou physique tous pays confondus (une WEB-DL paraît avec la 1re sortie numérique) ;
           comparaison avec les dates que Radarr utilise pour décider qu'un film est « disponible ».
  séries : épisodes des séries suivies diffusés de J-14 à J+120 : date de PREMIÈRE diffusion (réseau d'origine, données de Sonarr), jamais
           la date française, et la fin de la saison en cours (dernier épisode connu de la saison).
  classification : française (Radarr, pays de classification « fr ») ; américaine non disponible par les outils existants.
  vue « Tout » (sorties-calendrier-20261225) : films au cinéma et à venir, séries en cours de diffusion, listes de la base de films
           relues une fois par semaine ; fiches des séries gardées 7 jours.
Source des dates par pays : la base de films déjà utilisée par la page (portail de demandes, sa clé à lui : jamais lue ici), avec le compte
du portail lu dans les secrets sans l'afficher. Cache par film (3 jours si une date est à moins de 120 jours, 14 jours sinon), 40 fiches au
plus par passage, une requête toutes les 1,5 s. Aucune requête d'indexeur. La date reste une indication : le constat réel (veille) prime.

Usage : python3 -I sorties-monde.py --simuler | --appliquer | --etat
"""
import datetime, json, os, sys, time, urllib.request
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI)); sys.path.insert(0, os.path.dirname(ICI) + '/qualite')
import lib_commun as lc
import qualite_lib as Q

PILE = '/srv/media-stack'
SORTIE = os.environ.get('SM_SORTIE', PILE + '/config/demandes/data/sorties')
MONDE = SORTIE + '/monde.json'
ETAT = os.environ.get('SM_ETAT', PILE + '/config/sorties-monde')
CACHE = ETAT + '/cache-dates.json'
JOURNAL = ETAT + '/sorties-monde.log'
MA_LISTE = PILE + '/config/demandes/data/ma-liste.json'
OMBI = 'http://127.0.0.1:3579'
MAX_FICHES = 40
MAX_SERIES = 20                 # fiches de séries de la vue « Tout » lues par passage
JOURS_SERIES = 120              # sorties-calendrier-20261225 : 60 -> 120 jours
LISTES = ETAT + '/cache-listes.json'
CACHE_SERIES = ETAT + '/cache-series.json'
SEMAINE = 7 * 86400
PAUSE_S = 1.5
TYPES = {1: 'premiere', 2: 'salle', 3: 'salle', 4: 'numerique', 5: 'physique', 6: 'tv'}
PAYS = {'US': 'États-Unis', 'FR': 'France', 'GB': 'Royaume-Uni', 'NZ': 'Nouvelle-Zélande', 'AU': 'Australie', 'CA': 'Canada', 'DE': 'Allemagne',
        'JP': 'Japon', 'KR': 'Corée du Sud', 'IT': 'Italie', 'ES': 'Espagne', 'NL': 'Pays-Bas', 'BE': 'Belgique', 'IE': 'Irlande', 'BR': 'Brésil',
        'MX': 'Mexique', 'CN': 'Chine', 'IN': 'Inde', 'SE': 'Suède', 'DK': 'Danemark', 'NO': 'Norvège', 'CH': 'Suisse'}
# territoires rattachés qui répètent la date US : à date égale, le pays affiché est celui-ci en premier
ORDRE_PAYS = ['US', 'GB', 'CA', 'AU', 'NZ', 'DE', 'FR']
# territoires rattachés aux États-Unis : leurs dates répètent la date US, souvent la veille (fuseau horaire) ; ils ne font pas une « première »
TERRITOIRES_US = {'AS', 'GU', 'MP', 'PR', 'UM', 'VI'}
SIMULER = False


def L(m):
    print(m)
    if SIMULER:
        return
    try:
        os.makedirs(ETAT, exist_ok=True)
        with open(JOURNAL, 'a') as f:
            f.write(f'{Q.horodatage()} {m}\n')
    except OSError:
        pass


def lire(p, d):
    try:
        return json.load(open(p))
    except (OSError, ValueError):
        return d


def ecrire(p, d):
    if SIMULER:
        return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = os.path.join(os.path.dirname(p), '.' + os.path.basename(p) + '.tmp')
    with open(tmp, 'w') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def jour(v):
    try:
        return datetime.date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


# ------------------------------------------------------------------------------------------------ base de films (via le portail)
class Portail:
    def __init__(self):
        self.jeton, self.n = None, 0

    def _http(self, chemin, corps=None, entetes=None):
        req = urllib.request.Request(OMBI + chemin, data=None if corps is None else json.dumps(corps).encode(),
                                     headers=dict({'Content-Type': 'application/json'}, **(entetes or {})), method='POST' if corps is not None else 'GET')
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b'null')

    def _jeton(self):
        if not self.jeton:
            e = lc.lire_env('apps.env')
            self.jeton = (self._http('/api/v1/token', {'username': e.get('MEDIA_WEB_USER', ''), 'password': e.get('MEDIA_WEB_PASSWORD', ''),
                                                        'rememberMe': False}) or {}).get('access_token')

    def get(self, chemin):
        self._jeton()
        if self.n:
            time.sleep(PAUSE_S)
        self.n += 1
        return self._http(chemin, entetes={'Authorization': 'Bearer ' + (self.jeton or '')})

    def film(self, tmdb):
        return self.get('/api/v2/Search/movie/%d' % tmdb)


def dates_par_pays(det):
    """Fiche de la base de films -> {pays: {type: [dates]}} (types 1 à 6) et date numérique globale. Pure, testée hors ligne."""
    par = {}
    for p in (det.get('releaseDates') or {}).get('results') or []:
        code = p.get('isoCode') or '?'
        for r in p.get('releaseDate') or []:
            d, t = jour(r.get('releaseDate')), r.get('type')
            if d and t in TYPES:
                par.setdefault(code, {}).setdefault(TYPES[t], []).append(d.isoformat())
    return {'par_pays': par, 'numerique_global': (det.get('digitalReleaseDate') or '')[:10] or None,
            'titre': det.get('title'), 'annee': int((det.get('releaseDate') or '0')[:4] or 0) or None, 'statut': det.get('status'),
            'genres': [g.get('name') for g in det.get('genres') or [] if isinstance(g, dict) and g.get('name')]}


def premiere(par, genre, pays=None):
    """Plus ancienne date d'un type (tous pays, ou un pays) -> {'date', 'pays', 'pays_nom'} ou None. À date égale : ORDRE_PAYS."""
    best = None
    for code, ty in par.items():
        if (pays and code != pays) or (not pays and code in TERRITOIRES_US):
            continue
        for d in ty.get(genre) or []:
            rang = ORDRE_PAYS.index(code) if code in ORDRE_PAYS else 99
            if best is None or (d, rang) < (best[0], best[2]):
                best = (d, code, rang)
    return {'date': best[0], 'pays': best[1], 'pays_nom': PAYS.get(best[1], best[1])} if best else None


def genres_connus(radarr_film):
    """Genres d'un film déjà connus de Radarr (noms anglais de la base de films ; traduits par les fonctions de la page). Pure."""
    return list((radarr_film or {}).get('genres') or []) or None


def fiche_monde(f, radarr=None, aujourdhui=None):
    """Fiche monde d'un film (pure). f = sortie de dates_par_pays ; radarr = film Radarr ou None."""
    a = aujourdhui or datetime.date.today()
    par = f.get('par_pays') or {}
    if f.get('numerique_global') and not any(f['numerique_global'] in (ty.get('numerique') or []) for ty in par.values()):
        us = dict(par.get('US') or {}); us['numerique'] = (us.get('numerique') or []) + [f['numerique_global']]   # date numérique globale : US
        par = dict(par, US=us)
    out = {g: premiere(par, g) for g in ('salle', 'numerique', 'physique', 'tv')}
    out['us'] = {g: (premiere(par, g, 'US') or {}).get('date') for g in ('salle', 'numerique', 'physique')}
    out['fr'] = {g: (premiere(par, g, 'FR') or {}).get('date') for g in ('salle', 'numerique', 'physique', 'tv')}
    cand = [x for x in (out['numerique'], out['physique']) if x]
    pe = min(cand, key=lambda x: x['date']) if cand else None
    out['peut_exister'] = dict(pe, type='numerique' if pe is out['numerique'] else 'physique') if pe else None
    fr_v = [x for x in (out['fr']['numerique'], out['fr']['physique']) if x]
    out['avance_sur_fr_jours'] = ((jour(min(fr_v)) - jour(pe['date'])).days if pe and fr_v else None)
    if radarr is not None:
        rd = {'salle': (radarr.get('inCinemas') or '')[:10] or None, 'numerique': (radarr.get('digitalRelease') or '')[:10] or None,
              'physique': (radarr.get('physicalRelease') or '')[:10] or None}
        r_v = [jour(x) for x in (rd['numerique'], rd['physique']) if x]
        retard = (min(r_v) - jour(pe['date'])).days if pe and r_v else None
        out['radarr'] = dict(rd, disponible_selon_radarr=bool(radarr.get('isAvailable')), disponibilite_min=radarr.get('minimumAvailability'),
                             retard_jours=retard,
                             bloque=bool(pe and jour(pe['date']) <= a and not radarr.get('isAvailable')))
    out['passe'] = bool(pe and jour(pe['date']) <= a)
    return out


# ------------------------------------------------------------------------------------------------ titres attendus
def attendus(radarr):
    """{tmdb: {'pourquoi': [...], 'radarr': film|None}} : Radarr (suivis sans fichier), Ma liste (parent), sagas commencées (manquants récents)."""
    a = datetime.date.today()
    films = radarr('GET', '/movie')
    par_tmdb = {m['tmdbId']: m for m in films}
    out = {}
    for m in films:
        if m.get('monitored') and not m.get('hasFile'):
            out.setdefault(m['tmdbId'], {'pourquoi': [], 'radarr': m, 'titre': m['title'], 'annee': m.get('year')})['pourquoi'].append('attendu')
    for x in (lire(MA_LISTE, {}).get('parent') or []):
        if x.get('type') == 'movie' and x.get('tmdb') and not (par_tmdb.get(x['tmdb']) or {}).get('hasFile'):
            out.setdefault(x['tmdb'], {'pourquoi': [], 'radarr': par_tmdb.get(x['tmdb'])})['pourquoi'].append('ma-liste')
    try:
        for c in radarr('GET', '/collection'):
            ms = c.get('movies') or []
            if not any((par_tmdb.get(x.get('tmdbId')) or {}).get('hasFile') for x in ms):
                continue
            for x in ms:
                t = x.get('tmdbId')
                if not t or (par_tmdb.get(t) or {}).get('hasFile'):
                    continue
                an = x.get('year') or 0
                if an and an < a.year - 1:
                    continue
                e = out.setdefault(t, {'pourquoi': [], 'radarr': par_tmdb.get(t), 'titre': x.get('title'), 'annee': an or None})
                e['pourquoi'].append('saga')
                e['saga'] = c.get('title')
    except Exception as ex:
        L('sagas illisibles (%s)' % type(ex).__name__)
    return out


def fin_de_saison(episodes, saison):
    """Date (AAAA-MM-JJ) du dernier épisode connu d'une saison, ou None. Pure."""
    d = [str(e.get('airDate') or e.get('airDateUtc') or '')[:10] for e in episodes or [] if e.get('seasonNumber') == saison]
    d = [x for x in d if x]
    return max(d) if d else None


def series(sonarr, aujourdhui=None):
    """Épisodes des séries suivies diffusés de J-14 à J+120 : première diffusion (réseau d'origine, Sonarr), et fin de la saison en cours."""
    a = aujourdhui or datetime.date.today()
    ep = sonarr('GET', '/calendar?start=%s&end=%s&includeSeries=true&unmonitored=false' % ((a - datetime.timedelta(days=14)).isoformat(),
                                                                                           (a + datetime.timedelta(days=JOURS_SERIES)).isoformat()))
    par = {}
    for e in ep or []:
        s = e.get('series') or {}
        x = par.setdefault(s.get('id'), {'titre': s.get('title'), 'annee': s.get('year'), 'tvdb': s.get('tvdbId'), 'tmdb': s.get('tmdbId'),
                                         'reseau': s.get('network'), 'langue_origine': (s.get('originalLanguage') or {}).get('name'),
                                         'genres': list(s.get('genres') or []) or None, 'episodes': []})
        x['episodes'].append({'s': e.get('seasonNumber'), 'e': e.get('episodeNumber'), 'titre': e.get('title'),
                              'premiere_diffusion_utc': e.get('airDateUtc'), 'date_origine': e.get('airDate'),
                              'possede': bool(e.get('hasFile')), 'suivi': bool(e.get('monitored'))})
    for sid, x in par.items():
        saison = max((y['s'] or 0) for y in x['episodes'])
        try:
            x['fin_de_saison'] = {'saison': saison, 'date': fin_de_saison(sonarr('GET', '/episode?seriesId=%d' % sid), saison)}
        except Exception:
            x['fin_de_saison'] = {'saison': saison, 'date': None}
    return sorted(par.values(), key=lambda x: min((y['premiere_diffusion_utc'] or '9') for y in x['episodes']))


# ------------------------------------------------------------------------------------------------ vue « Tout » (sorties-calendrier-20261225)
def listes_semaine(portail, cache, maintenant=None):
    """Films au cinéma et à venir, séries en vogue : listes de la base de films relues au plus une fois par semaine (4 requêtes).
    -> (cache à jour, nombre de requêtes)."""
    t = maintenant or time.time()
    if cache and t - cache.get('_t', 0) < SEMAINE:
        return cache, 0
    out, n = {'_t': t, 'au_cinema': [], 'a_venir': [], 'series': []}, 0
    for cle, ch in (('au_cinema', '/api/v2/Search/movie/nowplaying/0/20'), ('a_venir', '/api/v2/Search/movie/upcoming/0/40'),
                    ('series', '/api/v2/Search/tv/trending/0/20'), ('series', '/api/v2/Search/tv/popular/0/20')):
        try:
            lot = portail.get(ch) or []; n += 1
        except Exception as e:
            L('liste %s illisible (%s)' % (ch, type(e).__name__)); continue
        for x in lot:
            i = x.get('id')
            if i and i not in [y['id'] for y in out[cle]]:
                out[cle].append({'id': i, 'titre': x.get('title'), 'date': (x.get('releaseDate') or x.get('firstAired') or '')[:10] or None,
                                 'statut': x.get('status')})
    return out, n


def fiche_serie_monde(x, aujourdhui=None):
    """Fiche d'une série de la base de films -> {statut, reseau, certification, saison, prochain, fin_de_saison} ou None si elle n'est pas
    en cours de diffusion (aucun épisode de J-14 à J+120). Pure."""
    a = aujourdhui or datetime.date.today()
    eps = []
    for sr in x.get('seasonRequests') or []:
        for e in sr.get('episodes') or []:
            d = jour(e.get('airDate'))
            if d:
                eps.append((d, sr.get('seasonNumber'), e.get('episodeNumber')))
    proches = [e for e in eps if -14 <= (e[0] - a).days <= JOURS_SERIES]
    if not proches:
        return None
    saison = max(e[1] for e in proches)
    futurs = sorted(e for e in eps if e[0] >= a)
    return {'genres': [g.get('name') if isinstance(g, dict) else g for g in x.get('genres') or [] if g] or None,
            'statut': x.get('status'), 'reseau': (x.get('network') or {}).get('name') if isinstance(x.get('network'), dict) else x.get('network'),
            'certification': x.get('certification') or None, 'saison': saison,
            'prochain': {'date': futurs[0][0].isoformat(), 's': futurs[0][1], 'e': futurs[0][2]} if futurs else None,
            'fin_de_saison': max(e[0] for e in eps if e[1] == saison).isoformat()}


def series_monde(portail, listes, cache, max_fiches=MAX_SERIES, maintenant=None):
    """Séries en cours de diffusion de la vue « Tout » ; fiche relue au plus une fois par semaine. -> (liste, requêtes)."""
    t = maintenant or time.time()
    out, n = [], 0
    for s in listes.get('series') or []:
        c = cache.get(str(s['id']))
        if (not c or t - c.get('_t', 0) >= SEMAINE or ('genres' not in c and not c.get('hors_diffusion'))) and n < max_fiches and not SIMULER:
            try:
                c = dict(fiche_serie_monde(portail.get('/api/v2/Search/tv/moviedb/%d' % s['id']) or {}) or {'hors_diffusion': True}, _t=t); n += 1
                cache[str(s['id'])] = c
            except Exception as e:
                L('série %s illisible (%s)' % (s['id'], type(e).__name__)); continue
        if c and not c.get('hors_diffusion'):
            out.append(dict({'tmdb_tv': s['id'], 'titre': s.get('titre')}, **{k: v for k, v in c.items() if k != '_t'}))
    return sorted(out, key=lambda x: (x.get('prochain') or {}).get('date') or '9999'), n


def certification_fr(radarr_film, cache_film, lookup=None):
    """Classification française (pays de classification de Radarr : « fr »). Film suivi par Radarr : sans coût ; sinon fiche de Radarr
    (lookup), gardée 30 jours dans le cache. -> (valeur ou '', requête faite ?)."""
    if radarr_film is not None and radarr_film.get('certification') is not None:
        return radarr_film.get('certification') or '', False
    c = (cache_film or {}).get('certification') or {}
    if c.get('_t') and time.time() - c['_t'] < 30 * 86400:
        return c.get('fr') or '', False
    if lookup is None:
        return c.get('fr') or '', False
    return (lookup() or {}).get('certification') or '', True


# ------------------------------------------------------------------------------------------------ passage
def passage(max_fiches=MAX_FICHES):
    radarr, sonarr = Q.Arr('radarr'), Q.Arr('sonarr')
    cache = lire(CACHE, {})
    att = attendus(radarr)
    portail = Portail()
    lus = 0
    listes, n_listes = (lire(LISTES, {}), 0) if SIMULER else listes_semaine(portail, lire(LISTES, {}))
    for cle, pq in (('au_cinema', 'au-cinema'), ('a_venir', 'a-venir')):
        for x in listes.get(cle) or []:
            e = att.setdefault(x['id'], {'pourquoi': [], 'radarr': None, 'titre': x.get('titre')})
            if pq not in e['pourquoi']:
                e['pourquoi'].append(pq)
    n_cert = 0
    films = []
    for tmdb, x in sorted(att.items(), key=lambda kv: ('attendu' not in kv[1]['pourquoi'], 'ma-liste' not in kv[1]['pourquoi'], kv[0])):
        c = cache.get(str(tmdb))
        frais = False
        if c:
            dates = [jour(d) for ty in (c.get('par_pays') or {}).values() for ds in ty.values() for d in ds]
            proche = any(d and abs((d - datetime.date.today()).days) <= 120 for d in dates)
            frais = time.time() - c.get('_t', 0) < (3 if proche else 14) * 86400
            if 'genres' not in c:                        # chantiers-fond-20261225 : genres ajoutés au cache ; ceux de Radarr d'abord (sans requête)
                g = genres_connus(x.get('radarr'))
                if g:
                    c['genres'] = g; cache[str(tmdb)] = c
                else:
                    frais = False                        # sinon relu à la prochaine fiche (budget MAX_FICHES par passage)
        if not frais and lus < max_fiches and not SIMULER:
            try:
                c = dict(dates_par_pays(portail.film(tmdb) or {}), _t=time.time())
                cache[str(tmdb)] = c
                lus += 1
            except Exception as e:
                L(f'{tmdb} : fiche illisible ({type(e).__name__})')
        if not c:
            continue
        if not SIMULER and n_cert < max_fiches:
            v, req = certification_fr(x.get('radarr'), c, lambda: radarr('GET', '/movie/lookup/tmdb?tmdbId=%d' % tmdb))
            n_cert += req
            c['certification'] = {'fr': v or None, 'us': None, '_t': time.time() if req else (c.get('certification') or {}).get('_t', time.time())}
            cache[str(tmdb)] = c
        f = fiche_monde(c, x.get('radarr'))
        f['certification'] = {k: v for k, v in (c.get('certification') or {}).items() if k != '_t'} or None
        f['genres'] = c.get('genres') or genres_connus(x.get('radarr')) or None
        films.append(dict({'tmdb': tmdb, 'titre': x.get('titre') or c.get('titre') or (x.get('radarr') or {}).get('title'),
                           'annee': x.get('annee') or c.get('annee'), 'pourquoi': x['pourquoi'], 'saga': x.get('saga')}, **f))
    ecrire(CACHE, cache)
    try:
        ser = series(sonarr)
    except Exception as e:
        L(f'séries illisibles ({type(e).__name__})'); ser = []
    cs = lire(CACHE_SERIES, {})
    ser_monde, n_ser = series_monde(portail, listes, cs, 0 if SIMULER else MAX_SERIES)
    if not SIMULER:
        ecrire(LISTES, listes); ecrire(CACHE_SERIES, cs)
    films.sort(key=lambda f: ((f.get('peut_exister') or {}).get('date') or '9999', f['titre'] or ''))
    doc = {'genere': datetime.datetime.now().isoformat(timespec='seconds'),
           'explication': "Dates de la base de films, tous pays. « peut_exister » = première sortie numérique ou physique dans le monde : "
                          "une version en bonne qualité peut paraître dès ce jour-là. Indication seulement : la veille des nouveautés constate.",
           'films': films, 'series': ser, 'series_monde': ser_monde,
           'classification': "française (Radarr) ; américaine non disponible", 'fenetre_series_jours': JOURS_SERIES}
    ecrire(MONDE, doc)
    bloques = [f for f in films if (f.get('radarr') or {}).get('bloque')]
    L(f'coût : {lus} fiche(s) de films, {n_listes} liste(s), {n_ser} fiche(s) de séries, {n_cert} classification(s) (Radarr)')
    L(f'monde : {len(films)} film(s), {len(ser)} série(s) suivie(s), {len(ser_monde)} série(s) en diffusion ; {lus} fiche(s) lue(s) ; {len(bloques)} film(s) que Radarr juge pas encore disponibles '
      f'alors qu\'une sortie numérique ou physique a déjà eu lieu dans le monde')
    return doc


def main():
    global SIMULER
    a = sys.argv[1:]
    if not ({'--simuler', '--appliquer', '--etat'} & set(a)):
        print(__doc__); sys.exit(2)
    if '--etat' in a:
        d = lire(MONDE, {})
        print(json.dumps({'genere': d.get('genere'), 'films': len(d.get('films') or []), 'series': len(d.get('series') or [])}, ensure_ascii=False)); return
    SIMULER = '--simuler' in a
    passage(0 if SIMULER else MAX_FICHES)


if __name__ == '__main__':
    main()
