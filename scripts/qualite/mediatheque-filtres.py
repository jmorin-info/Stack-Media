#!/usr/bin/env python3
"""Maquettes de la page (25/12) : champs de filtre de la médiathèque, par film. Lecture seule : Radarr (/movie) et la table des pistes
(config/demandes/data/pistes-audio.json, lue sur les fichiers). Aucune requête d'indexeur.
Sortie : config/demandes/data/qualite/mediatheque-filtres.json
  {"genere", "films": {tmdb: {titre, francais, francais_sans_perte, sans_perte, imax, longue, edition, ajoute_le, sous_titres, source_pistes}}}
  francais : une piste audio française (mesurée dans la table des pistes ; à défaut, langues lues par Radarr) ;
  sans_perte : au moins une piste TrueHD, DTS-HD MA, DTS:X, FLAC ou PCM ; imax / longue : édition du fichier (nom d'origine, puis nom rangé) ;
  ajoute_le : date d'import du fichier actuel (AAAA-MM-JJ) ; sous_titres : langues des sous-titres du fichier possédé.
Usage : mediatheque-filtres.py --simuler | --appliquer"""
import json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qualite_lib as Q
SORTIE = os.environ.get('MF_SORTIE', Q.RACINE + '/config/demandes/data/qualite/mediatheque-filtres.json')
PISTES = os.environ.get('MF_PISTES', Q.RACINE + '/config/demandes/data/pistes-audio.json')
SANS_PERTE = ('TRUEHD', 'DTS-HD MA', 'DTS-X', 'DTS:X', 'FLAC', 'PCM', 'LPCM', 'MLP')
FR = ('fre', 'fra', 'fr', 'french')
try:      # étude des éditions du 24/12 : films déjà en IMAX (vérifiés), en plus du nom
    IMAX_ETUDE = {x['id'] for x in json.load(open(Q.RACINE + '/plan/home-cinema-v2-20261224/EDITIONS.json'))['groupes'].get('imax_deja', [])}
except (OSError, ValueError, KeyError):
    IMAX_ETUDE = set()


def pistes_par_tmdb(table):
    out = {}
    for chemin, x in (table or {}).items():
        m = re.search(r'\{tmdb-(\d+)\}', chemin)
        if m and isinstance(x, dict) and x.get('type', 'film') == 'film':
            out[int(m.group(1))] = x.get('pistes') or []
    return out


def ligne(m, pistes):
    f = m.get('movieFile') or {}
    mi = f.get('mediaInfo') or {}
    if pistes:
        fr = [p for p in pistes if str(p[1]).lower() in FR]
        sp = [p for p in pistes if str(p[2]).upper().startswith(SANS_PERTE)]
        francais, sans_perte, fr_sp, src = bool(fr), bool(sp), any(p in sp for p in fr), 'mesure'
    else:
        langs = Q.codes_fichier(mi.get('audioLanguages'))
        francais, sans_perte, fr_sp, src = 'fre' in langs, str(mi.get('audioCodec') or '').upper().startswith(SANS_PERTE), None, 'radarr'
    noms = [f.get('sceneName'), os.path.basename(f.get('originalFilePath') or ''), f.get('relativePath'), f.get('edition')]
    ed = next((e for e in (Q.edition_fine(n) for n in noms if n) if e and not e.startswith('cinema')), 'cinema')
    if not ed.startswith('imax') and (m.get('id') in IMAX_ETUDE or any(n and re.search(r'IMAX', n) for n in noms)):
        ed = 'imax' + ('+longue' if ed.startswith('longue') else '')
    return {'titre': '%s (%s)' % (m['title'], m.get('year')), 'francais': francais, 'francais_sans_perte': fr_sp, 'sans_perte': sans_perte,
            'imax': ed.startswith('imax'), 'longue': ed.split(':')[0] in ('longue', 'imax+longue'), 'edition': ed,
            'ajoute_le': (f.get('dateAdded') or m.get('added') or '')[:10] or None,
            'sous_titres': sorted(Q.codes_fichier(mi.get('subtitles')) - {'und', ''}), 'source_pistes': src}


def calculer(films, table):
    pt = pistes_par_tmdb(table)
    return {'genere': time.strftime('%Y-%m-%dT%H:%M:%S'),
            'films': {str(m['tmdbId']): ligne(m, pt.get(m['tmdbId'])) for m in films if m.get('hasFile') and m.get('movieFile') and m.get('tmdbId')}}


DATES = os.environ.get('MF_DATES', Q.RACINE + '/config/demandes/data/qualite/demandes-dates.json')
MONDE = Q.RACINE + '/config/demandes/data/sorties/monde.json'


def dates_demandes(films, series, monde):
    """Page « Demandes » : date d'arrivée et date attendue dans des champs à part (plus besoin de les relire dans la phrase).
    films : {radarr_id: {tmdb, arrive, quand, quand_pays, quand_type}} ; series : {sonarr_id: {arrive (dernier import), quand (prochain épisode)}}.
    « quand » : date de sortie en vidéo en France si connue, sinon aux États-Unis (et « quand_pays » le dit), sinon la sortie en salle."""
    M = {str(x.get('tmdb')): x for x in (monde or {}).get('films', [])}
    out = {'genere': time.strftime('%Y-%m-%dT%H:%M:%S'), 'films': {}, 'series': {}}
    for m in films:
        f = m.get('movieFile') or {}
        x = M.get(str(m.get('tmdbId'))) or {}
        fr, us = x.get('fr') or {}, x.get('us') or {}
        quand, pays, typ = None, None, None
        if not m.get('hasFile'):
            for d, p_, t_ in ((fr.get('numerique'), 'FR', 'video'), (fr.get('physique'), 'FR', 'video'), (us.get('numerique') or m.get('digitalRelease'), 'US', 'video'),
                              (us.get('physique') or m.get('physicalRelease'), 'US', 'video'), (m.get('inCinemas'), None, 'salle')):
                if d:
                    quand, pays, typ = str(d)[:10], p_, t_; break
        out['films'][str(m['id'])] = {'tmdb': m.get('tmdbId'), 'arrive': (f.get('dateAdded') or '')[:10] or None,
                                      'quand': quand, 'quand_pays': pays, 'quand_type': typ}
    for s_ in series or []:
        st = s_.get('statistics') or {}
        out['series'][str(s_['id'])] = {'tvdb': s_.get('tvdbId'), 'arrive': None, 'quand': (s_.get('nextAiring') or '')[:10] or None,
                                        'quand_pays': None, 'quand_type': 'episode' if s_.get('nextAiring') else None,
                                        'episodes_presents': st.get('episodeFileCount')}
    return out


def main(a):
    if not ({'--simuler', '--appliquer'} & set(a)):
        print(__doc__); return 2
    try:
        table = json.load(open(PISTES))
    except (OSError, ValueError):
        table = {}
    films = Q.Arr('radarr')('GET', '/movie')
    out = calculer(films, table)
    try:
        monde = json.load(open(MONDE))
    except (OSError, ValueError):
        monde = {}
    dd = dates_demandes(films, Q.Arr('sonarr')('GET', '/series'), monde)
    print('demandes : %d films sans fichier avec une date attendue' % sum(1 for x in dd['films'].values() if x['quand']))
    v = list(out['films'].values())
    print('%d films ; français %d ; sans perte %d ; IMAX %d ; version longue %d ; pistes mesurées %d' % (
        len(v), sum(x['francais'] for x in v), sum(x['sans_perte'] for x in v), sum(x['imax'] for x in v), sum(x['longue'] for x in v),
        sum(x['source_pistes'] == 'mesure' for x in v)))
    if '--appliquer' in a:
        tmp = SORTIE + '.tmp'
        json.dump(out, open(tmp, 'w'), ensure_ascii=False, separators=(',', ':'))
        os.chmod(tmp, 0o644); os.replace(tmp, SORTIE)
        print('écrit : ' + SORTIE)
        json.dump(dd, open(DATES + '.tmp', 'w'), ensure_ascii=False, separators=(',', ':'))
        os.chmod(DATES + '.tmp', 0o644); os.replace(DATES + '.tmp', DATES)
        print('écrit : ' + DATES)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
