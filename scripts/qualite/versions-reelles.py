#!/usr/bin/env python3
"""Relevé des versions RÉELLEMENT présentes chez les indexeurs (chantier versions-reelles-20261224 ; consigne de jmorin du 24/12 : « pour
IMAX / 4K DV il faut surtout vérifier et comparer ce qui est présent entre C411, TorrentLeech etc. et ne pas se fier qu'au calendrier de sortie »).

LECTURE SEULE : aucune prise, aucun téléchargement. Voie économe existante : UNE recherche interactive Radarr par film (GET /release?movieId=,
Radarr interroge en une fois tous ses indexeurs synchronisés depuis Prowlarr et rend des releases déjà analysées : qualité, langues, formats).
Budget commun lu avant CHAQUE recherche (qualite_lib.budget_requetes, fond : 150 req/h, 100 req/h de 17 h à 23 h ; limite dure 300/h jamais
approchée) + plafond propre (PLAFOND_PROPRE_H requêtes par heure sur le pire indexeur) + pause commune entre recherches (ameliorer.pause_recherche).
Coût réel de chaque recherche mesuré dans prowlarr.db (avant / après) et gardé.

Pour chaque film : toutes les releases (titre, indexeur d'origine, taille, qualité, langues, édition, palier d'image et rang de son de
qualite_lib, hash, sources), la meilleure par indexeur, la meilleure en tout, la meilleure MULTi / française, la meilleure IMAX et la meilleure
version longue ; présence dans le cache du débrideur (qualite_lib.en_cache_alldebrid, lecture seule) pour les meilleures seulement ;
comparaison avec le fichier possédé (palier, son, édition).
Sorties : config/qualite/versions-reelles/AAAAMMJJ/film-<id>.json (relevé complet daté), index.json (dernier relevé par film),
page.json (forme courte pour la page), plan/versions-reelles-20261224/CONSTAT.md (tableau lisible).

usage :
  versions-reelles.py --preparer (--simuler | --appliquer)   ordre du relevé (IMAX et versions longues, puis films sous le sommet, puis le reste)
  versions-reelles.py --simuler                             ce que ferait le prochain passage (aucune recherche)
  versions-reelles.py --appliquer [--films N] [--ids 1,2] [--fond]   relevé réel (lecture seule chez les indexeurs)
  versions-reelles.py --constat                             réécrit CONSTAT.md et page.json depuis index.json (aucune requête)
  versions-reelles.py --etat"""
import collections, datetime, json, os, re, sqlite3, subprocess, sys, time

RACINE = '/srv/media-stack'
sys.path.insert(0, RACINE + '/scripts/qualite')
sys.dont_write_bytecode = True
import qualite_lib as Q          # noqa: E402
import ameliorer as A            # noqa: E402

DONNEES = os.environ.get('VR_DONNEES', Q.DONNEES + '/versions-reelles')
ORDRE = DONNEES + '/ordre.json'
INDEX = DONNEES + '/index.json'
PAGE = DONNEES + '/page.json'
LOG = DONNEES + '/versions-reelles.log'
CONSTAT = RACINE + '/plan/versions-reelles-20261224/CONSTAT.md'
EDITIONS = RACINE + '/plan/home-cinema-v2-20261224/EDITIONS.json'
IMAX_REF = RACINE + '/config/home-cinema/imax-reference.json'
RELEVE_KODI = RACINE + '/config/demandes/data/biblio-releve.json'
PROWLARR_DB = Q.PROWLARR_DB

COUT_ESTIME = 2                  # requêtes par recherche de film sur le pire indexeur (remplacé par le coût mesuré dès qu'il existe)
PLAFOND_PROPRE_H = 40            # requêtes / heure de CE relevé sur le pire indexeur (reste au moins 60 aux autres tâches de fond)
FILMS_PAR_PASSAGE = 25
RELEVE_VALIDE_J = 30             # un film relevé il y a moins de 30 jours n'est pas relevé de nouveau
CACHE_MAX = 4                    # hashes lus dans le cache du débrideur par film
SOMMET = 80.0                    # remux 2160p Dolby Vision (P8 et mieux) : au sommet du classement
SERVICES_PRIORITAIRES = ('media-qualite-audit.service',)
QUALITES_EXCLUES = ('Unknown', 'BR-DISK', 'Raw-HD', 'HDTV-2160p', 'DVD-R')
QUALITES_SALLE = ('CAM', 'TELESYNC', 'TELECINE', 'WORKPRINT', 'DVDSCR', 'REGIONAL')   # filmées en salle ou fuites : n'existent pas « vraiment »


def L(m):
    os.makedirs(DONNEES, exist_ok=True)
    ligne = '%s %s' % (time.strftime('%Y-%m-%d %H:%M:%S'), m)
    print(ligne, flush=True)
    with open(LOG, 'a') as f:
        f.write(ligne + '\n')


def lire(p, d):
    try:
        return json.load(open(p, encoding='utf-8'))
    except (OSError, ValueError):
        return d


def ecrire(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    t = p + '.tmp'
    with open(t, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(t, p)
    os.chmod(p, 0o644)


def norm(t):
    import unicodedata
    t = unicodedata.normalize('NFKD', t or '').encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', t).strip()


# ------------------------------------------------------------------------------------------------ indexeurs branchés (lecture)
def indexeurs():
    """Indexeurs vus par Radarr (synchronisés depuis Prowlarr) et ceux de Prowlarr ; noms lus, jamais écrits en dur."""
    r = [{'nom': i['name'].replace(' (Prowlarr)', ''), 'recherche': bool(i.get('enableInteractiveSearch'))} for i in Q.Arr('radarr')('GET', '/indexer')]
    p = []
    try:
        con = sqlite3.connect('file:%s?mode=ro' % PROWLARR_DB, uri=True, timeout=10)
        p = [{'nom': n, 'actif': bool(e)} for n, e in con.execute('SELECT Name, Enable FROM Indexers')]
        con.close()
    except Exception:
        pass
    return r, p


def requetes_par_indexeur():
    """Requêtes de la dernière heure par indexeur (TOUS, lecture seule de prowlarr.db) : {nom: n}."""
    try:
        con = sqlite3.connect('file:%s?mode=ro' % PROWLARR_DB, uri=True, timeout=10)
        l = con.execute("SELECT i.Name, count(*) FROM History h JOIN Indexers i ON i.Id=h.IndexerId WHERE h.EventType IN (2, 3) "
                        "AND h.Date > strftime('%Y-%m-%d %H:%M:%S', 'now', '-60 minutes') GROUP BY 1").fetchall()
        con.close()
        return dict(l)
    except Exception:
        return None


# ------------------------------------------------------------------------------------------------ analyse d'une release
def analyser(film, r):
    q = r['quality']['quality']
    langs, inconnu = Q.langues_candidat(r)
    tier, dv = Q.tier_release(r)
    noms = {c['name'] for c in r.get('customFormats', [])}
    ed = Q.edition_fine(r['title'])
    # « utilisable » = existe vraiment pour CE film et n'est pas proscrite ; le hash n'est pas exigé : certains indexeurs ne le publient
    # pas dans leurs résultats (il n'est connu qu'à la prise) : la version existe, seule sa présence dans le cache reste inconnue.
    utilisable = (r.get('protocol') == 'torrent' and q['name'] not in QUALITES_EXCLUES + QUALITES_SALLE and not Q.proscrite(r)
                  and not any(('smaller than' in x or 'larger than' in x) for x in r.get('rejections', []))
                  and not (r.get('tmdbId') and film.get('tmdbId') and r['tmdbId'] != film['tmdbId'])
                  and not (r.get('mappedMovieId') and r['mappedMovieId'] != film['id']))
    return {'titre': r['title'], 'indexeur': (r.get('indexer') or '?').replace(' (Prowlarr)', ''), 'taille_go': round((r.get('size') or 0) / 1e9, 1),
            'qualite': q['name'], 'res': q.get('resolution') or 0, 'tier': tier, 'dv': dv, 'son': Q.rang_audio_release(r['title']),
            'langues': sorted(langs) + (['?'] if inconnu else []), 'francais': 'fre' in langs, 'pref_langue': Q.preference_langue(film, r),
            'edition': ed, 'imax': ed.startswith('imax'), 'longue': ed.split(':')[0] in ('longue', 'imax+longue'),
            'hash': (r.get('infoHash') or '').lower(), 'guid': Q.guid_masque(r.get('guid')), 'indexer_id': r.get('indexerId'), 'sources': r.get('seeders'), 'age_j': r.get('ageDays') if 'ageDays' in r else r.get('age'),
            'score': r.get('customFormatScore', 0), 'utilisable': utilisable, 'rejet_radarr': (r.get('rejections') or [])[:3],
            # reprises-indexeur-20261225 (B3, B5) : date exacte, équipe et formats lus par Radarr ; la sous-catégorie et le nombre de prises ne
            # sont pas dans la réponse de Radarr (None) : la veille des nouveautés les lit dans le flux de l'indexeur.
            'paru_le': r.get('publishDate'), 'equipe': r.get('releaseGroup') or None, 'formats': sorted(noms), 'sous_categorie': None,
            'allegee': Q.est_allegee(r['title']), 'doublage': Q.rang_doublage(r['title'])}


CLE = lambda x: (x['tier'], x['son'], x['pref_langue'], x['score'], x['sources'] or 0)


_MESURES = None


def mesures_connues():
    """coherence-20261225 (constat 3) : mesures déjà faites chez le débrideur, par empreinte (aucune nouvelle lecture) :
    config/qualite/a-choisir/mesures.json et config/qualite/mesure-avant-prise/mesures.jsonl. Les plus récentes l'emportent."""
    global _MESURES
    if _MESURES is None:
        _MESURES = {}
        for h, m in (lire(Q.DONNEES + '/a-choisir/mesures.json', {}) or {}).items():
            if isinstance(m, dict) and not m.get('erreur') and m.get('pistes') is not None and len(h) == 40:
                _MESURES[h.lower()] = m
        try:
            for l in open(Q.DONNEES + '/mesure-avant-prise/mesures.jsonl'):
                try:
                    x = json.loads(l)
                    if isinstance(x.get('mesure'), dict) and not x['mesure'].get('erreur') and x.get('hash'):
                        _MESURES[x['hash'].lower()] = x['mesure']
                except ValueError:
                    pass
        except OSError:
            pass
    return _MESURES


def son_vo_mesure(m):
    """Rang du son de la VERSION ORIGINALE d'après les pistes mesurées (pas la première piste) : VO = langue non française la plus
    présente ; si toutes les pistes sont françaises (film français), la française. None si aucune piste."""
    p = m.get('pistes') or []
    if not p:
        return None
    langs = [Q.norm_langue(x.get('langue')) for x in p]
    autres = [l for l in langs if l not in ('fre', 'und', '', None)]
    vo = max(set(autres), key=autres.count) if autres else 'fre'
    r = [Q.rang_piste(x) for x, l in zip(p, langs) if l == vo]
    return max(r) if r else max(Q.rang_piste(x) for x in p)


def libelle(x):
    if not x:
        return '—'
    m = mesures_connues().get((x.get('hash') or '').lower())
    dvv, sonv, mes = x.get('dv'), x['son'], ''
    if m:                                         # la mesure l'emporte sur le nom (le nom d'un MULTi dit souvent le codec de la VF)
        dvv = m.get('dv') or dvv
        sv = son_vo_mesure(m)
        sonv = sv if sv is not None else sonv
        mes = ' (mesuré)'
    dv = {'7-FEL': 'DV FEL', '7-MEL': 'DV MEL', '7-?': 'DV P7', '8': 'DV P8', '5': 'DV P5'}.get(dvv, '' if dvv in (None, 'aucun') else 'DV')
    son = {6: 'TrueHD Atmos', 5: 'DTS:X', 4: 'TrueHD', 3: 'sans perte', 2: 'DD+ Atmos'}.get(sonv, 'son avec perte')
    ed = {'imax': ' IMAX'}.get(x['edition'].split(':')[0], ' longue' if x['longue'] else '')
    return '%s%s %s%s, %s%s, %s' % (x['qualite'], (' ' + dv) if dv else '', son, mes, 'MULTi/VF' if x['francais'] else 'VO', ed, x['indexeur'])


def resumer(film, rels, etat):
    u = [x for x in rels if x['utilisable']]
    par_idx = {}
    for x in u:
        if x['indexeur'] not in par_idx or CLE(x) > CLE(par_idx[x['indexeur']]):
            par_idx[x['indexeur']] = x
    best = max(u, key=CLE, default=None)
    fr = max((x for x in u if x['francais']), key=CLE, default=None)
    imax = max((x for x in u if x['imax']), key=CLE, default=None)
    imax_disque = max((x for x in u if x['imax'] and re.search(r'remux|bluray', x['qualite'], re.I)), key=CLE, default=None)
    longue = max((x for x in u if x['longue']), key=CLE, default=None)
    s = {'nb_releases': len(rels), 'nb_utilisables': len(u), 'par_indexeur': par_idx, 'meilleure': best, 'meilleure_fr': fr,
         'meilleure_imax': imax, 'meilleure_imax_disque': imax_disque, 'meilleure_longue': longue,
         'meilleure_chez': sorted(k for k, x in par_idx.items() if best and CLE(x)[:2] == CLE(best)[:2]),
         'indexeurs_avec_fr': sorted({x['indexeur'] for x in u if x['francais']}), 'indexeurs_avec_imax': sorted({x['indexeur'] for x in u if x['imax']})}
    if etat and best:
        s['possede'] = {'tier': etat['tier'], 'son': etat['audio'], 'edition': etat.get('edition'), 'qualite': etat['qualite']}
        s['mieux_existe'] = best['tier'] > etat['tier'] or (best['tier'] == etat['tier'] and best['son'] >= etat['audio'] + 2)
        s['mieux_ou'] = sorted({x['indexeur'] for x in u if x['tier'] > etat['tier'] or (x['tier'] == etat['tier'] and x['son'] >= etat['audio'] + 2)})
        s['mieux_fr_existe'] = bool(fr) and (fr['tier'] > etat['tier'] or (fr['tier'] == etat['tier'] and fr['son'] >= etat['audio'] + 2))
    return s


def lire_cache(s):
    """Cache du débrideur pour les meilleures versions seulement (lecture, sans prise). True / False / None (indéterminé)."""
    vus = {}
    for k in ('meilleure', 'meilleure_fr', 'meilleure_imax', 'meilleure_imax_disque', 'meilleure_longue'):
        x = s.get(k)
        if not x:
            continue
        if not x.get('hash'):
            x['en_cache'] = None
            x['cache'] = 'hash non publié par l\'indexeur'
            continue
        if x['hash'] not in vus:
            if len(vus) >= CACHE_MAX:
                continue
            try:
                vus[x['hash']] = Q.en_cache_alldebrid(x['hash'])
            except Exception:
                vus[x['hash']] = None
        x['en_cache'] = vus[x['hash']]
    return len(vus)


# ------------------------------------------------------------------------------------------------ ordre du relevé
def construire_ordre(films=None):
    films = films if films is not None else Q.Arr('radarr')('GET', '/movie')
    db = sqlite3.connect('file:%s?mode=ro' % Q.DB, uri=True, timeout=30); db.row_factory = sqlite3.Row
    ed = lire(EDITIONS, {}).get('groupes', {})
    p1 = {x['id']: 'imax-' + g for g in ('imax_deja', 'imax_meme_palier', 'imax_streaming') for x in ed.get(g, [])}
    p1.update({x['id']: 'longue-vue' for x in ed.get('longue_meme_palier', [])})
    vus = {}
    for f in (lire(RELEVE_KODI, {}) or {}).get('films', []):
        try:
            vus[int(f['tmdb'])] = (int(f.get('vu') or 0), f.get('der') or '')
        except (KeyError, ValueError, TypeError):
            pass
    out = []
    for f in films:
        if not f.get('hasFile'):
            # films demandés que Radarr n'ira pas chercher avant sa date de disponibilité (minimumAvailability) : relevés d'abord, pour
            # savoir si une version existe DÉJÀ chez un indexeur (consigne de jmorin : ne pas se fier au calendrier de sortie)
            if f.get('monitored') and not f.get('isAvailable'):
                out.append({'id': f['id'], 'tmdb': f.get('tmdbId'), 'titre': '%s (%s)' % (f['title'], f.get('year')), 'groupe': 'attendu-calendrier',
                            'tier': 0, 'vus': 0, 'der': '', 'disponibilite': f.get('minimumAvailability')})
            continue
        try:
            e = Q.etat_film(db, f)
        except Exception:
            e = None
        tier = e['tier'] if e else 0
        n, der = vus.get(f.get('tmdbId'), (0, ''))
        groupe = p1.get(f['id']) or ('sous-sommet' if tier < SOMMET else 'sommet')
        out.append({'id': f['id'], 'tmdb': f.get('tmdbId'), 'titre': '%s (%s)' % (f['title'], f.get('year')), 'groupe': groupe, 'tier': tier,
                    'vus': n, 'der': der, 'fichier_le': epoch_iso((f.get('movieFile') or {}).get('dateAdded'))})
    rang = lambda g: 0 if g.startswith('imax') or g in ('longue-vue', 'attendu-calendrier') else 1 if g == 'sous-sommet' else 2
    out.sort(key=lambda x: (rang(x['groupe']), -x['vus'], x['der'] == '', x['tier'], x['titre']))
    return out


def epoch_iso(d):
    """'2026-12-25T03:12:40Z' -> époque (0 si absente ou illisible)."""
    try:
        return int(datetime.datetime.strptime(str(d)[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=datetime.timezone.utc).timestamp())
    except (ValueError, TypeError):
        return 0


def perime(entree, fichier_le):
    """erreurs-optimisation-20261225 (E6) : un relevé plus ancien que le fichier arrivé ne vaut plus (la « meilleure » est souvent celle qui vient d'arriver)."""
    return bool(fichier_le) and (entree or {}).get('quand', 0) < fichier_le


def a_relever(ordre, index, n, ids=None):
    if ids:
        return [x for x in ordre if x['id'] in ids][:n]
    lim = time.time() - RELEVE_VALIDE_J * 86400
    return [x for x in ordre if (index.get(str(x['id'])) or {}).get('quand', 0) < lim or perime(index.get(str(x['id'])), x.get('fichier_le'))][:n]


# ------------------------------------------------------------------------------------------------ passage
def cout_mesure(index):
    c = [v['cout'] for v in index.values() if isinstance(v.get('cout'), (int, float)) and v['cout'] > 0]
    return max(COUT_ESTIME, int(sorted(c)[len(c) // 2]) + 1) if c else COUT_ESTIME


def propre_derniere_heure(index):
    lim = time.time() - 3600
    return sum(v.get('cout') or COUT_ESTIME for v in index.values() if v.get('quand', 0) > lim)


def obstacle(index, cout):
    for u in SERVICES_PRIORITAIRES:
        if subprocess.run(['systemctl', 'is-active', '--quiet', u]).returncode == 0:
            return u + ' en cours'
    ok, det = Q.budget_requetes(cout, fond=True)
    if not ok:
        return 'budget commun des indexeurs : ' + det
    p = propre_derniere_heure(index)
    if p + cout > PLAFOND_PROPRE_H:
        return 'plafond propre du relevé (%d+%d > %d req/h)' % (p, cout, PLAFOND_PROPRE_H)
    return None


def relever(radarr, db, x, jour):
    film = radarr('GET', '/movie/%d' % x['id'])
    e = Q.etat_film(db, film) if film.get('hasFile') else None
    avant = requetes_par_indexeur()
    A.pause_recherche()
    t0 = time.time()
    rel = radarr('GET', '/release?movieId=%d' % x['id'], delai=300) or []
    duree = round(time.time() - t0)
    time.sleep(3)
    apres = requetes_par_indexeur()
    cout_idx = {k: apres.get(k, 0) - avant.get(k, 0) for k in apres} if avant is not None and apres is not None else {}
    cout = max([v for v in cout_idx.values() if v >= 0] or [COUT_ESTIME])
    rels = [analyser(film, r) for r in rel]
    s = resumer(film, rels, e)
    n_cache = lire_cache(s)
    d = {'film': x['id'], 'tmdb': film.get('tmdbId'), 'titre': x['titre'], 'date': Q.horodatage(), 'cout': cout, 'cout_par_indexeur': cout_idx,
         'duree_s': duree, 'caches_lus': n_cache, 'resume': s, 'releases': rels}
    ecrire(os.path.join(DONNEES, jour, 'film-%d.json' % x['id']), d)
    return d


def passage(appliquer, n, ids=None, fond=False):
    ordre = lire(ORDRE, None)
    if not ordre:
        sys.exit('ordre absent : --preparer --appliquer')
    ordre = ordre['films']
    index = lire(INDEX, {})
    lot = a_relever(ordre, index, n, ids)
    if not appliquer:
        print('Prochain passage (simulation, aucune recherche) : %d film(s) ; coût estimé %d req par film ; obstacle maintenant : %s'
              % (len(lot), cout_mesure(index), obstacle(index, cout_mesure(index)) or 'aucun'))
        for x in lot:
            print('  %s %s [%s]' % (x['id'], x['titre'], x['groupe']))
        return 0
    radarr = Q.Arr('radarr')
    db = sqlite3.connect('file:%s?mode=ro' % Q.DB, uri=True, timeout=30); db.row_factory = sqlite3.Row
    jour = time.strftime('%Y%m%d')
    faits = 0
    for x in lot:
        c = cout_mesure(index)
        raison = obstacle(index, c)
        if raison:
            L('arrêt du passage : %s' % raison)
            break
        try:
            d = relever(radarr, db, x, jour)
        except Exception as e:
            L('  %s %s : erreur %s' % (x['id'], x['titre'], type(e).__name__))
            continue
        s = d['resume']
        index[str(x['id'])] = {'quand': int(time.time()), 'date': d['date'], 'tmdb': d['tmdb'], 'jour': jour, 'cout': d['cout'], 'titre': x['titre'], 'groupe': x['groupe'],
                               'resume': {k: v for k, v in s.items() if k != 'par_indexeur'},
                               'par_indexeur': {k: libelle(v) for k, v in s['par_indexeur'].items()}}
        ecrire(INDEX, index)
        faits += 1
        L('  %s %s : %d releases (%d utilisables), coût %s, meilleure : %s' % (x['id'], x['titre'], s['nb_releases'], s['nb_utilisables'],
                                                                              d['cout_par_indexeur'] or d['cout'], libelle(s['meilleure'])))
    L('passage : %d film(s) relevé(s)' % faits)
    constat()
    return 0


# ------------------------------------------------------------------------------------------------ constat (aucune requête)
def prenable(x):
    if x and not x.get('hash'):
        return '? (hash non publié)'
    return {True: 'oui', False: 'non (pas en cache)', None: '?'}.get((x or {}).get('en_cache'), '?') if x else '—'


def recalculer(index):
    """Résumés recalculés depuis les relevés datés sur disque (règles de cette version du script) ; cache du débrideur repris (aucune requête)."""
    for k, v in index.items():
        d = lire(os.path.join(DONNEES, v.get('jour') or '', 'film-%s.json' % k), None)
        if not d:
            continue
        cache = {x['hash']: x.get('en_cache') for x in v['resume'].values() if isinstance(x, dict) and x.get('hash') and 'en_cache' in x}
        for x in d['releases']:
            if x['qualite'] in QUALITES_SALLE:
                x['utilisable'] = False
        p = v['resume'].get('possede')
        e = p and {'tier': p['tier'], 'audio': p['son'], 'edition': p.get('edition'), 'qualite': p['qualite']}
        s = resumer({}, d['releases'], e)
        for x in s.values():
            if isinstance(x, dict) and x.get('hash') in cache:
                x['en_cache'] = cache[x['hash']]
            elif isinstance(x, dict) and 'hash' in x and not x['hash']:
                x['en_cache'], x['cache'] = None, 'hash non publié par l\'indexeur'
        v['resume'] = {a: b for a, b in s.items() if a != 'par_indexeur'}
        v['par_indexeur'] = {a: libelle(b) for a, b in s['par_indexeur'].items()}
    return index


# ------------------------------------------------------------------------------------------------ series-nouveautes-20261225 (C2, C3) et maquettes
MOIS = ('janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.')
FAMILLES = {'disque_integral': 'Copie intégrale du disque', 'disque_recompresse': 'Disque recompressé', 'streaming': 'Streaming',
            'allegee': 'Version allégée (comptée, jamais proposée)', 'salle': 'Copie filmée en salle (jamais proposée)', 'autre': 'Autre (TV, DVD, inconnue)'}
MONDE = Q.RACINE + '/config/demandes/data/sorties/monde.json'
EQUIPES = Q.RACINE + '/config/demandes/data/qualite/equipes.json'


def jour_court(d):
    """'2026-12-28' -> '28 déc.' ; None -> None."""
    try:
        y, m, j = (int(x) for x in str(d)[:10].split('-'))
        return '%d %s' % (j, MOIS[m - 1]) + ('' if y == int(time.strftime('%Y')) else ' %d' % y)
    except (ValueError, TypeError):
        return None


def famille(x):
    q = x.get('qualite') or ''
    if x.get('allegee'):
        return 'allegee'
    if q in QUALITES_SALLE:
        return 'salle'
    if 'remux' in q.lower() or 'remux' in (x.get('titre') or '').lower():
        return 'disque_integral'
    if q.lower().startswith('bluray'):
        return 'disque_recompresse'
    if q.lower().startswith('web'):
        return 'streaming'
    return 'autre'


def comparer_possede(x, p):
    """Comparaison ligne à ligne avec la version possédée -> ({image, son, francais}, écart en mots)."""
    if not p:
        return None, None
    c = lambda a, b: 'mieux' if a > b else 'moins' if a < b else 'pareil'
    cmp = {'image': c(x['tier'], p.get('tier', 0)), 'son': c(x['son'], p.get('son', 0))}
    mots = []
    if cmp['image'] != 'pareil':
        mots.append('image %s que la tienne' % ('meilleure' if cmp['image'] == 'mieux' else 'moins bonne'))
    if cmp['son'] != 'pareil':
        mots.append('son %s' % ('meilleur' if cmp['son'] == 'mieux' else 'moins bon'))
    return cmp, (', '.join(mots) or 'même niveau que la tienne')


def raison_refus(x):
    if x.get('allegee'):
        return 'version allégée : jamais proposée'
    if x.get('qualite') in QUALITES_SALLE:
        return 'copie filmée en salle'
    if x.get('qualite') in QUALITES_EXCLUES:
        return 'qualité inconnue ou disque brut'
    rj = ' '.join(x.get('rejet_radarr') or [])
    if 'smaller than' in rj or 'larger than' in rj:
        return 'taille hors des limites'
    return 'autre film ou autre protocole' if not x.get('utilisable') else None


def versions_page(rels, possede, fiab):
    out = []
    for x in sorted(rels, key=lambda x: (x.get('utilisable', False), x['tier'], x['son']), reverse=True):
        x = dict(x, allegee=x.get('allegee', Q.est_allegee(x['titre'])))            # relevés d'avant le 25/12 : champs lus dans le nom
        x.setdefault('doublage', Q.rang_doublage(x['titre']))
        if not x.get('equipe'):
            m_ = re.search(r'-([A-Za-z0-9][A-Za-z0-9_]{1,30})$', re.sub(r'\.(mkv|mp4|avi)$', '', x['titre'].strip(), flags=re.I))
            x['equipe'] = m_.group(1) if m_ else None
        f = famille(x)
        cmp, ecart = comparer_possede(x, possede)
        out.append({'nom': x['titre'], 'indexeur': x['indexeur'], 'famille': f, 'famille_texte': FAMILLES[f], 'image': x['qualite'] + (' DV' if x.get('dv') not in (None, 'aucun') else ''),
                    'son': x['son'], 'langues': x.get('langues') or [], 'francais': x.get('francais'), 'doublage': x.get('doublage'), 'edition': x.get('edition'),
                    'taille_go': x.get('taille_go'), 'paru_le': x.get('paru_le'), 'equipe': x.get('equipe'),
                    'fiabilite': (fiab.get(x.get('equipe') or '') or {}).get('note'),      # pastille d'affichage seulement (jamais dans le classement)
                    'proposable': bool(x.get('utilisable')) and f not in ('allegee', 'salle'), 'refus': raison_refus(x),
                    'comparaison': cmp, 'ecart': ecart, 'prenable': x.get('en_cache')})
    return out


def situation(possede, b, s):
    """C3 : un film sans fichier n'a pas de « ta version »."""
    if not possede:
        if b:
            return 'Une version acceptable existe'
        return 'Pas encore de version acceptable' if s.get('nb_releases') else 'Rien de paru'
    if s.get('mieux_existe'):
        return 'Une meilleure version que la tienne existe'
    return 'Déjà au meilleur niveau connu' if b else 'Rien de mieux trouvé pour l\'instant'


def attente(v, s, rels, monde):
    """C2 : ce qui existe, ce qu'on attend, quand on regarde de nouveau. Les dates américaines sont dites comme telles."""
    b = s.get('meilleure')
    salle = [x for x in rels if x.get('qualite') in QUALITES_SALLE]
    refus = collections.Counter(r for r in (raison_refus(x) for x in rels) if r)
    if b:
        existe = 'Une version acceptable existe : %s.' % libelle(b)
    elif salle and len(salle) == len(rels):
        existe = 'Seulement des copies filmées en salle.'
    elif rels:
        existe = 'Des versions existent, toutes refusées (%s).' % refus.most_common(1)[0][0] if refus else 'Des versions existent, aucune acceptable.'
    else:
        existe = 'Rien de paru chez les indexeurs.'
    m = monde.get(str(v.get('tmdb'))) or {}
    us, fr = m.get('us') or {}, m.get('fr') or {}
    d_us = us.get('numerique') or us.get('physique')
    d_fr = fr.get('numerique') or fr.get('physique')
    if d_us or d_fr:
        attend = 'On attend la sortie en vidéo : %s, %s.' % ('le %s aux États-Unis' % jour_court(d_us) if d_us else 'pas de date aux États-Unis',
                                                          'le %s en France' % jour_court(d_fr) if d_fr else 'pas de date en France')
    else:
        attend = 'Pas de date de sortie en vidéo connue.' if not b else None
    try:
        verif = datetime.datetime.strptime(v['date'], '%Y-%m-%d %H:%M:%S')
        prochain = (verif + datetime.timedelta(days=RELEVE_VALIDE_J)).strftime('%Y-%m-%d')
    except (KeyError, ValueError):
        verif, prochain = None, None
    return {'existe': existe, 'attend': attend, 'verifie_le': v.get('date'), 'prochain_essai': prochain,
            'date_us': d_us, 'date_fr': d_fr,
            'phrase': ' '.join(x for x in (existe, attend, 'Vérifié le %s à %s.' % (jour_court(v['date']), v['date'][11:16]) if verif else None) if x)}


def constat(recalcul=False, fichiers_le=None):
    """fichiers_le : {radarr_id: époque d'arrivée du fichier actuel} (lu dans Radarr ; à défaut, l'ordre du relevé)."""
    if fichiers_le is None:
        try:
            fichiers_le = {f['id']: epoch_iso((f.get('movieFile') or {}).get('dateAdded')) for f in Q.Arr('radarr')('GET', '/movie') if f.get('hasFile')}
        except Exception:
            fichiers_le = {x['id']: x.get('fichier_le', 0) for x in (lire(ORDRE, {}) or {}).get('films', [])}
    index = lire(INDEX, {})
    if recalcul:
        index = recalculer(index)
        ecrire(INDEX, index)
    ref = lire(IMAX_REF, {})
    ref_imax = {(norm(t), a) for t, a in ref.get('films', [])}
    ed = lire(EDITIONS, {}).get('groupes', {})
    imax_ids = {x['id'] for g in ('imax_deja', 'imax_meme_palier', 'imax_streaming') for x in ed.get(g, [])}
    G = {'imax_disque': [], 'imax_streaming': [], 'imax_introuvable': [], 'longue_trouvee': [], 'longue_introuvable': [],
         'attendu_existe': [], 'attendu_rien': []}
    page, lignes, detail = {}, [], {}
    monde = {str(x.get('tmdb')): x for x in (lire(MONDE, {}) or {}).get('films', [])}
    fiab = (lire(EQUIPES, {}) or {}).get('equipes') or {}
    veille = {}                                   # sorties-monde-20261224 : meilleures versions vues par la veille des nouveautés (sans recherche)
    try:
        for l in open(DONNEES + '/veille.jsonl'):
            try:
                x = json.loads(l)
                if not veille.get(x['film_id']) or x['release']['tier'] >= veille[x['film_id']]['release']['tier']:
                    veille[x['film_id']] = x
            except (ValueError, KeyError):
                pass
    except OSError:
        pass
    for k, v in sorted(index.items(), key=lambda kv: kv[1]['titre']):
        s = v['resume']
        b, fr, im, imd, lg = s.get('meilleure'), s.get('meilleure_fr'), s.get('meilleure_imax'), s.get('meilleure_imax_disque'), s.get('meilleure_longue')
        if int(k) in imax_ids:
            G['imax_disque' if imd else 'imax_streaming' if im else 'imax_introuvable'].append((v['titre'], imd or im))
        if v.get('groupe') == 'attendu-calendrier':
            G['attendu_existe' if b else 'attendu_rien'].append((v['titre'], b))
        if v.get('groupe') == 'longue-vue':
            G['longue_trouvee' if lg else 'longue_introuvable'].append((v['titre'], lg))
        p = s.get('possede') or {}
        possede = v.get('groupe') != 'attendu-calendrier'          # C3 : hasFile au moment du relevé (les films sans fichier sont ce groupe)
        vieux = perime(v, fichiers_le.get(int(k)))                  # E6 : relevé plus ancien que le fichier possédé : ne dit plus « une meilleure existe »
        if vieux:
            possede = True
        rels = (lire(os.path.join(DONNEES, v.get('jour') or '', 'film-%s.json' % k), {}) or {}).get('releases') or []
        detail[str(v.get('tmdb') or k)] = {'titre': v['titre'], 'releve': v['date'], 'possede': possede, 'possedee': (p or None) if possede else None,
                                           'compte': dict(collections.Counter(famille(x) for x in rels)),
                                           'releve_perime': vieux, 'versions': versions_page(rels, p if possede and not vieux else None, fiab)}
        page[str(v.get('tmdb') or k)] = {
            'possede': possede, 'releve_perime': vieux,
            'situation': 'Ton fichier est plus récent que le dernier relevé : nouveau relevé à faire' if vieux else situation(possede, b, s),
            'attente': None if possede else attente(v, s, rels, monde),
            'releve': v['date'], 'film_id': int(k),
            'meilleure': b and {'texte': libelle(b), 'indexeurs': s.get('meilleure_chez') or [b['indexeur']], 'prenable': b.get('en_cache'),
                                 'tier': b['tier'], 'imax': b['imax']},
            'meilleure_fr': fr and {'texte': libelle(fr), 'prenable': fr.get('en_cache')},
            'imax': im and {'texte': libelle(im), 'disque': bool(imd), 'prenable': (imd or im).get('en_cache')},
            'mieux_que_possede': s.get('mieux_existe') if possede and not vieux else None, 'mieux_ou': (s.get('mieux_ou') or []) if possede and not vieux else [],
            'vu_par_la_veille': (lambda x: x and x['quand'] > (v.get('date') or '') and {'texte': libelle(x['release']), 'quand': x['quand'],
                                                                                         'indexeur': x['release'].get('indexeur')})(veille.get(int(k)))}
        lignes.append('| %s | %s | %s | %s | %s | %s |' % (
            v['titre'], p.get('qualite', '—'), libelle(b), ', '.join(s.get('mieux_ou') or []) or ('—' if not s.get('mieux_existe') else '?'),
            prenable(b), ('oui : ' + libelle(imd or im)) if im else 'non'))
    ecrire(PAGE, {'genere': Q.horodatage(), 'forme': 'tmdb -> {releve, meilleure{texte, indexeurs, prenable, tier, imax}, meilleure_fr, imax, mieux_que_possede, mieux_ou}',
                  'films': page})
    ecrire(DONNEES + '/detail.json', {'genere': Q.horodatage(), 'familles': FAMILLES, 'films': detail})
    if PAGE == Q.DONNEES + '/versions-reelles/page.json':          # copie lue par la page (conteneur media-demandes : data/ seulement)
        Q.copier_pour_page(PAGE, 'versions-reelles.json')
        Q.copier_pour_page(DONNEES + '/detail.json', 'versions-reelles-detail.json')
    tot_cout = sum(v.get('cout') or 0 for v in index.values())
    lib = lambda l: ['- %s : %s' % (t, libelle(x) if x else '—') for t, x in sorted(l)] or ['- aucun']
    md = ['# Versions réellement présentes chez les indexeurs (%s)' % Q.horodatage(), '',
          '> `scripts/qualite/versions-reelles.py` : une recherche Radarr par film (tous les indexeurs branchés), lecture seule, aucune prise. '
          'Relevé daté par film dans `config/qualite/versions-reelles/AAAAMMJJ/`. « Prenable » = présent dans le cache du débrideur (lu sans prise).',
          '> %d films relevés ; coût total %d requêtes (pire indexeur, mesuré dans prowlarr.db).' % (len(index), tot_cout), '',
          '## IMAX (liste publique = quoi chercher ; groupes = ce qui existe réellement)', '',
          '### IMAX au palier disque réellement trouvé (%d)' % len(G['imax_disque']), *lib(G['imax_disque']), '',
          '### IMAX seulement en streaming : meilleure version réelle (%d)' % len(G['imax_streaming']), *lib(G['imax_streaming']), '',
          '### Annoncé IMAX mais introuvable chez les indexeurs (%d)' % len(G['imax_introuvable']), *lib(G['imax_introuvable']), '',
          '## Versions longues vues lors de recherches passées', '',
          '### Trouvées aujourd\'hui (%d)' % len(G['longue_trouvee']), *lib(G['longue_trouvee']), '',
          '### Introuvables aujourd\'hui (%d)' % len(G['longue_introuvable']), *lib(G['longue_introuvable']), '',
          '## Films demandés que Radarr attend (date de disponibilité pas atteinte)', '',
          '### Une version existe DÉJÀ chez un indexeur (%d) : le calendrier bloque à tort' % len(G['attendu_existe']), *lib(G['attendu_existe']), '',
          '### Rien chez les indexeurs (%d)' % len(G['attendu_rien']), *lib(G['attendu_rien']), '',
          '## Par film', '', '| Film | Possédé | Mieux qui existe réellement | Où (mieux que possédé) | Prenable | IMAX |', '|---|---|---|---|---|---|', *lignes]
    os.makedirs(os.path.dirname(CONSTAT), exist_ok=True)
    open(CONSTAT, 'w').write('\n'.join(md) + '\n')
    return G


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ('--preparer', '--simuler', '--appliquer', '--constat', '--etat'):
        sys.exit(__doc__)
    try:
        os.nice(10)
    except OSError:
        pass
    if a[0] == '--preparer':
        o = construire_ordre()
        from collections import Counter
        print('ordre :', dict(Counter(x['groupe'] for x in o)), len(o), 'films')
        for x in o[:30]:
            print('  %s %s [%s]' % (x['id'], x['titre'], x['groupe']))
        r, p = indexeurs()
        print('indexeurs (Radarr) :', r, '; Prowlarr :', p)
        if '--appliquer' in a:
            ecrire(ORDRE, {'cree': Q.horodatage(), 'films': o, 'indexeurs_radarr': r, 'indexeurs_prowlarr': p})
        return 0
    if a[0] == '--constat':
        G = constat(recalcul=True)
        print({k: len(v) for k, v in G.items()})
        return 0
    if a[0] == '--etat':
        i = lire(INDEX, {})
        o = (lire(ORDRE, {}) or {}).get('films', [])
        print('%d films relevés sur %d ; coût total %d req ; coût médian %d' % (len(i), len(o), sum(v.get('cout') or 0 for v in i.values()), cout_mesure(i)))
        return 0
    n = int(a[a.index('--films') + 1]) if '--films' in a else FILMS_PAR_PASSAGE
    ids = {int(x) for x in a[a.index('--ids') + 1].split(',')} if '--ids' in a else None
    return passage(a[0] == '--appliquer', n, ids, '--fond' in a)


if __name__ == '__main__':
    sys.exit(main())
