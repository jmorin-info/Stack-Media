#!/usr/bin/env python3
"""Veille des nouveautés chez les indexeurs (chantier sorties-monde-20261224, demande de jmorin : « un outil qui cherche aussi sur les
indexeurs pour tracker les nouvelles sorties »).

Ce qui APPARAÎT réellement, lu par la voie la moins coûteuse : le flux des dernières publications de chaque indexeur branché dans Prowlarr
(liste lue dans Prowlarr à chaque passage, aucun nom écrit en dur), catégories films et séries, UNE requête par indexeur et par passage,
comptée dans le budget commun (Q.budget_requetes, fond 150/h, 100/h de 17 h à 23 h). Aucune recherche par titre.
Pour chaque nouveauté jamais vue :
  - identification par Radarr / Sonarr (analyse du nom, appel local, sans indexeur) et par les identifiants publiés (tmdb, imdb, tvdb) ;
  - classement par qualite_lib (source, résolution, Dolby Vision, son, langue, édition) ; CAM / TELESYNC / proscrits toujours écartés ;
  - rapprochement : (1) titres attendus (Radarr suivis sans fichier, épisodes suivis manquants, Ma liste, sagas commencées : monde.json),
    (2) films possédés en moins bien (meilleur palier : noté pour le relevé des versions réelles, sans recherche), (3) goûts (fichier de
    scores du chantier intelligence s'il existe, sinon rien).
Sorties :
  config/demandes/data/sorties/nouveautes.json (644, atomique, hors git) : « Vient de sortir » pour la page ;
  déclencheur : film SUIVI dans Radarr et sans fichier + version que son profil accepte + identifiant de cache publié et EN CACHE + mesure
  chez le débrideur lisible -> UNE recherche Radarr de ce film (voie normale : Radarr choisit selon le profil ; une recherche demandée passe
  outre la date de « disponibilité »), sous le budget, le plafond de nuit (classe manuel) et la garde d'espace. Rien n'est pris pour un titre
  ni demandé ni suivi : seulement proposé. Séries : Sonarr prend lui-même les épisodes suivis par son propre flux (pas de date bloquante) :
  la veille les signale seulement.
  Indexeur qui ne publie pas l'identifiant de cache : la nouveauté est montrée (« prenable : inconnu avant la prise ») mais ne déclenche rien.
  Bilan : à 06:xx, s'il a paru cette nuit quelque chose qui le concerne, UN message silencieux « Paru cette nuit : … » (règle B -> bilan).

Usage : python3 -I veille-nouveautes.py --simuler | --appliquer | --etat
  --simuler : lit les flux (requêtes comptées), analyse, n'écrit rien, ne déclenche rien.
"""
import datetime, email.utils, glob, importlib.util, json, os, re, sqlite3, sys, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI)); sys.path.insert(0, os.path.dirname(ICI) + '/qualite')
import lib_commun as lc
import qualite_lib as Q

PILE = '/srv/media-stack'
SORTIE = os.environ.get('VN_SORTIE', PILE + '/config/demandes/data/sorties')
NOUV = SORTIE + '/nouveautes.json'
MONDE = SORTIE + '/monde.json'
ETAT = os.environ.get('VN_ETAT', PILE + '/config/sorties-monde')
VUS = ETAT + '/veille-vus.json'
DECL = ETAT + '/veille-declenchements.json'
DEBIT = ETAT + '/veille-debit.jsonl'
JOURNAL = ETAT + '/veille.log'
VR_VEILLE = Q.DONNEES + '/versions-reelles/veille.jsonl'
GOUTS = PILE + '/config/demandes/data/intelligence/usage'      # scores-<profil>.json (chantier intelligence-20261224)
SEUIL_GOUTS = 75               # score 0-100 au-delà duquel un titre « proche de ses goûts » est montré (proposition seulement)
GOUTS_VALIDE_S = 7 * 86400
MA_LISTE = PILE + '/config/demandes/data/ma-liste.json'
PROWLARR = 'http://127.0.0.1:9696'
CATS = (2000, 5000)
GARDE_J = 7                    # éléments de la page gardés 7 jours
QUALITES_ECARTEES = {'CAM', 'TELESYNC', 'TELECINE', 'WORKPRINT', 'DVDSCR', 'REGIONAL', 'Unknown'}
RX_FR = re.compile(r'\b(MULTI|MULTi|VFF|VFQ|VFI|VF2|VOF|FRENCH|TRUEFRENCH)\b', re.I)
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


def norm(t):
    t = re.sub(r'[^a-z0-9]+', ' ', (t or '').lower().replace('&', 'and'))
    return re.sub(r'\b(the|a|an|le|la|les|l)\b', ' ', t).split()


# ------------------------------------------------------------------------------------------------ flux
def prowlarr(chemin, **p):
    p['apikey'] = Q.env('PROWLARR_API_KEY')
    with urllib.request.urlopen(PROWLARR + chemin + '?' + urllib.parse.urlencode(p), timeout=120) as r:
        return r.read()


def indexeurs():
    out = []
    for i in json.loads(prowlarr('/api/v1/indexer')):
        if not i.get('enable') or i.get('protocol') != 'torrent':
            continue
        cats = {c['id'] for c in (i.get('capabilities') or {}).get('categories') or []}
        voulu = [c for c in CATS if c in cats]
        if voulu:
            out.append({'id': i['id'], 'nom': i['name'], 'cats': voulu})
    return out


def lire_flux(xml_texte, indexeur):
    """Flux torznab -> éléments {titre, quand, taille, hash, tmdb, imdb, tvdb, cats, indexeur}. Aucune adresse n'est gardée (elles portent
    la clé de l'indexeur). Pure, testée hors ligne."""
    ns = {'torznab': 'http://torznab.com/schemas/2015/feed'}
    out = []
    for it in ET.fromstring(xml_texte).iter('item'):
        a = {}
        for x in it.findall('torznab:attr', ns):
            a.setdefault(x.get('name'), []).append(x.get('value'))
        un = lambda k: (a.get(k) or [None])[0]
        try:
            quand = email.utils.parsedate_to_datetime(it.findtext('pubDate')).astimezone().isoformat(timespec='seconds')
        except (TypeError, ValueError):
            quand = None
        out.append({'titre': (it.findtext('title') or '').strip(), 'quand': quand, 'taille': int(it.findtext('size') or 0),
                    'hash': (un('infohash') or '').lower() or None, 'tmdb': int(un('tmdbid')) if (un('tmdbid') or '0').isdigit() and int(un('tmdbid') or 0) else None,
                    'imdb': ('tt%07d' % int(un('imdb'))) if (un('imdb') or '').isdigit() and int(un('imdb')) else None,
                    'tvdb': int(un('tvdbid')) if (un('tvdbid') or '0').isdigit() and int(un('tvdbid') or 0) else None,
                    'cats': sorted({int(c) for c in a.get('category') or [] if c.isdigit()}), 'indexeur': indexeur})
    return out


def cle_element(x):
    return x['hash'] or ('%s|%s' % (x['indexeur'], x['titre']))


# ------------------------------------------------------------------------------------------------ classement
def genre_de(x):
    c = [k for k in x['cats'] if k < 100000]
    if any(2000 <= k < 3000 for k in c):
        return 'movie'
    if any(5000 <= k < 6000 for k in c):
        return 'tv'
    return None


def ecarte(rel):
    """Motif d'écart (CAM / TELESYNC, proscrits, version allégée) ou None."""
    q = rel['quality']['quality']['name']
    if q in QUALITES_ECARTEES or re.search(r'\b(CAM|HDCAM|TS|HDTS|TELESYNC|TC|TELECINE|SCREENER|SCR)\b', rel['title']):
        return 'copie filmée en salle ou de qualité inconnue'
    noms = {c['name'] for c in rel.get('customFormats') or []}
    if noms & Q.PROSCRITS:
        return 'version écartée par les règles (' + ', '.join(sorted(noms & Q.PROSCRITS))[:60] + ')'
    return None


def qualite_texte(rel, tier, dv):
    r = rel['quality']['quality'].get('resolution') or 0
    q = rel['quality']['quality']['name']
    src = 'remux' if 'remux' in q.lower() else ('Blu-ray' if 'bluray' in q.lower() else 'WEB' if 'web' in q.lower() else q)
    ps = ['4K' if r >= 2000 else '%dp' % r if r else '?', src]
    if dv and dv not in ('aucun', None):
        ps.append('Dolby Vision')
    elif re.search(r'\bHDR', rel['title'], re.I):
        ps.append('HDR')
    son = Q.rang_audio_release(rel['title'])
    ps.append({6: 'TrueHD Atmos', 5: 'DTS:X', 4: 'TrueHD', 3: 'son sans perte', 2: 'DD+ Atmos'}.get(son, 'son compressé'))
    ed = Q.edition_fine(rel['title']).split(':')[0]
    if ed not in ('cinema', ''):
        ps.append({'imax': 'IMAX', 'longue': 'version longue', 'imax+longue': 'IMAX version longue'}.get(ed, ed))
    return ' · '.join(ps) + ' (annoncé dans le nom)'


def francais(rel):
    langs, _ = Q.langues_candidat(rel)
    if 'fre' in langs or RX_FR.search(rel['title']):
        return True
    return False if langs else None


def accepte_par_profil(parse, profil):
    """La qualité est permise par le profil du film et le score des formats atteint le minimum : Radarr la prendrait."""
    q = parse['parsedMovieInfo']['quality']['quality']['name']
    permis = set()
    for it in profil['items']:
        if it.get('allowed'):
            permis |= {y['quality']['name'] for y in it.get('items') or []} or {it['quality']['name']}
    return q in permis and (parse.get('customFormatScore') or 0) >= (profil.get('minFormatScore') or 0)


# ------------------------------------------------------------------------------------------------ passage
def contexte(radarr, sonarr):
    films = radarr('GET', '/movie')
    monde = lire(MONDE, {})
    gouts = lire_gouts()
    return {'films': films, 'par_tmdb': {m['tmdbId']: m for m in films}, 'par_imdb': {m.get('imdbId'): m for m in films if m.get('imdbId')},
            'profils': {p['id']: p for p in radarr('GET', '/qualityprofile')},
            'monde': {f['tmdb']: f for f in monde.get('films') or []},
            'monde_titres': {(' '.join(norm(f.get('titre'))), f.get('annee')): f['tmdb'] for f in monde.get('films') or []},
            'ma_liste': {x['tmdb'] for x in (lire(MA_LISTE, {}).get('parent') or []) if x.get('type') == 'movie'},
            'gouts': gouts}


def lire_gouts(dossier=None):
    """{'film-<tmdb>' | 'serie-<tmdb>': (score, raison, profil)} depuis usage/scores-<profil>.json (meilleur score si plusieurs profils).
    Fichier absent, illisible ou plus vieux que 7 jours : ignoré. Ne sert qu'à PROPOSER : jamais de prise sur ce seul motif."""
    out = {}
    for p in sorted(glob.glob(os.path.join(dossier or GOUTS, 'scores-*.json'))):
        d = lire(p, None)
        if not isinstance(d, dict) or time.time() - float(d.get('maj') or 0) > GOUTS_VALIDE_S:
            continue
        profil = d.get('profil') or os.path.basename(p)[7:-5]
        for x in (d.get('pour_toi') or []) + (d.get('bibliotheque') or []):
            if isinstance(x, dict) and x.get('cle') and isinstance(x.get('score'), (int, float)):
                if x['score'] > out.get(x['cle'], (-1,))[0]:
                    out[x['cle']] = (x['score'], x.get('raison') or '', profil)
    return out


def pourquoi_gouts(gouts, cle):
    g = (gouts or {}).get(cle)
    if not g or g[0] < SEUIL_GOUTS:
        return None
    return 'Proche de tes goûts' + (' (%s)' % g[2] if g[2] and g[2] != 'parent' else '') + (' : ' + g[1].rstrip('.') if g[1] else '')


def juger_film(x, radarr, ctx, S, db):
    p = radarr('GET', '/parse?title=' + urllib.parse.quote(x['titre']))
    pi = p.get('parsedMovieInfo') or {}
    if not pi.get('quality'):
        return None
    m = p.get('movie') or (x['tmdb'] and ctx['par_tmdb'].get(x['tmdb'])) or (x['imdb'] and ctx['par_imdb'].get(x['imdb']))
    tmdb = (m or {}).get('tmdbId') or x['tmdb']
    if not tmdb:
        cle = (' '.join(norm(pi.get('movieTitle') or (pi.get('movieTitles') or [''])[0])), pi.get('year'))
        tmdb = ctx['monde_titres'].get(cle)
    rel = {'title': x['titre'], 'quality': pi['quality'], 'customFormats': p.get('customFormats') or [], 'languages': pi.get('languages') or [],
           'infoHash': x['hash'], 'size': x['taille'], 'indexer': x['indexeur'], 'protocol': 'torrent', 'rejections': [], 'customFormatScore': p.get('customFormatScore') or 0}
    r = {'genre': 'movie', 'tmdb': tmdb, 'titre': (m or {}).get('title') or (ctx['monde'].get(tmdb) or {}).get('titre') or pi.get('movieTitle'),
         'annee': (m or {}).get('year') or pi.get('year'), 'paru': x['titre'], 'quand': x['quand'], 'ou': x['indexeur'],
         'taille_go': round(x['taille'] / 1e9, 1), 'hash': x['hash']}
    e = ecarte(rel)
    if e:
        return dict(r, ecarte=e, pourquoi=[])
    tier, dv = Q.tier_release(rel)
    r.update(qualite=qualite_texte(rel, tier, dv), palier=tier, francais=francais(rel))
    pourquoi, action = [], 'proposé'
    if m and m.get('monitored') and not m.get('hasFile'):
        pourquoi.append('Tu l\'attends (suivi, pas encore dans ta médiathèque)')
        r['accepte_par_profil'] = accepte_par_profil(p, ctx['profils'].get(m['qualityProfileId']) or {'items': []})
        r['_film'] = m
    elif m and m.get('hasFile'):
        etat = S.etat(Q, db, m)
        if etat and tier > etat['tier'] + 0.5:
            pourquoi.append('Meilleure que ta version (%s)' % (etat.get('qualite') or '?'))
            r['_vr'] = (m, rel)
    if tmdb in ctx['ma_liste'] and not (m and m.get('hasFile')):
        pourquoi.append('Dans Ma liste')
    mo = ctx['monde'].get(tmdb)
    if mo and 'saga' in (mo.get('pourquoi') or []) and not (m and m.get('hasFile')):
        pourquoi.append('Dans une saga que tu as commencée' + (' (%s)' % mo['saga'] if mo.get('saga') else ''))
    pg = pourquoi_gouts(ctx['gouts'], 'film-%s' % tmdb) if tmdb and not (m and m.get('hasFile')) else None
    if pg:
        pourquoi.append(pg)
    r.update(pourquoi=pourquoi, action=action)
    return r


def juger_serie(x, sonarr, ctx=None):
    p = sonarr('GET', '/parse?title=' + urllib.parse.quote(x['titre']))
    pe = p.get('parsedEpisodeInfo') or {}
    if not pe.get('quality'):
        return None
    s = p.get('series') or {}
    rel = {'title': x['titre'], 'quality': pe['quality'], 'customFormats': p.get('customFormats') or [], 'languages': pe.get('languages') or []}
    r = {'genre': 'tv', 'tvdb': s.get('tvdbId') or x['tvdb'], 'tmdb': s.get('tmdbId'), 'titre': s.get('title') or pe.get('seriesTitle'),
         'saison': pe.get('seasonNumber'), 'episodes': pe.get('episodeNumbers') or [], 'saison_complete': bool(pe.get('fullSeason')),
         'paru': x['titre'], 'quand': x['quand'], 'ou': x['indexeur'], 'taille_go': round(x['taille'] / 1e9, 1), 'hash': x['hash']}
    e = ecarte(rel)
    if e:
        return dict(r, ecarte=e, pourquoi=[])
    tier, dv = Q.tier_release(rel)
    r.update(qualite=qualite_texte(rel, tier, dv), palier=tier, francais=francais(rel), pourquoi=[], action='proposé')
    eps = p.get('episodes') or []
    if s.get('monitored') and eps and any(ep.get('monitored') and not ep.get('hasFile') for ep in eps):
        r['pourquoi'].append('Épisode que tu suis, pas encore dans ta médiathèque')
        r['action'] = 'le gestionnaire de séries le prend lui-même par son flux'
    pg = pourquoi_gouts((ctx or {}).get('gouts'), 'serie-%s' % r['tmdb']) if r.get('tmdb') and not r['pourquoi'] else None
    if pg:
        r['pourquoi'].append(pg)
    return r


def prenable(r, verifier):
    if not r.get('hash'):
        return 'inconnu (l\'indexeur ne publie pas l\'identifiant : vérifiable seulement à la prise)'
    if not verifier:
        return 'à vérifier'
    c = Q.en_cache_alldebrid(r['hash'])
    return {True: 'oui (prêt chez le débrideur)', False: 'non (pas prêt chez le débrideur)', None: 'indéterminé'}[c]


def declencher(r, radarr):
    """Film SUIVI, version acceptée par son profil, en cache, mesure lisible -> UNE recherche Radarr de ce film. -> texte de l'action."""
    m = r['_film']
    decl = lire(DECL, {})
    if str(m['id']) in decl and time.time() - decl[str(m['id'])]['t'] < 24 * 3600:
        return 'recherche déjà lancée dans les dernières 24 h'
    if not r.get('accepte_par_profil'):
        return 'proposé (pas dans la qualité demandée pour ce film)'
    if not str(r.get('prenable', '')).startswith('oui'):
        return 'proposé (pas prenable pour l\'instant)'
    ok, d = Q.budget_requetes(6, fond=True)
    if not ok:
        return 'en attente (budget des indexeurs : %s)' % d
    ok, raison = Q.plafond_autoriser('veille-nouveautes', 'film', r.get('taille_go') or 0, 'manuel', r['titre'] or '')
    if not ok:
        return 'en attente (plafond de la nuit : %s)' % raison
    ok, libre, seuil = Q.garde_espace_remplacement('veille-nouveautes', ecrire=not SIMULER, classe='defaut')
    if not ok:
        return 'en attente (espace disque : %s Go libres, seuil %s)' % (libre, seuil)
    MAP = module('map', os.path.dirname(ICI) + '/qualite/mesure_avant_prise.py')
    mes = MAP.mesurer(m['tmdbId'], r['hash'])
    if mes.get('erreur'):
        return 'proposé (lecture chez le débrideur impossible : %s)' % mes['erreur'][:60]
    if (mes.get('h') or 0) < 1000 or (m.get('runtime') and mes.get('duree') and mes['duree'] < 0.8 * m['runtime'] * 60):
        return 'écarté à la lecture (%sp, %s min)' % (mes.get('h'), (mes.get('duree') or 0) // 60)
    if SIMULER:
        return '(simulation) recherche Radarr de ce film'
    radarr('POST', '/command', {'name': 'MoviesSearch', 'movieIds': [m['id']]})
    Q.plafond_noter('veille-nouveautes', 'film', r.get('taille_go') or 0, r['titre'] or '', 'manuel')
    decl[str(m['id'])] = {'t': time.time(), 'quand': Q.horodatage(), 'titre': m['title'], 'vu': r['paru']}
    ecrire(DECL, decl)
    L('%s : bonne version parue (%s), recherche Radarr lancée' % (m['title'], r['paru']))
    return 'prise lancée (recherche du film par la voie normale)'


def module(nom, chemin):
    s = importlib.util.spec_from_file_location(nom, chemin); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m


def noter_versions_reelles(r, VR):
    m, rel = r['_vr']
    try:
        x = VR.analyser(m, dict(rel, seeders=None, ageDays=0))
        x['en_cache'] = None
        if not SIMULER:
            os.makedirs(os.path.dirname(VR_VEILLE), exist_ok=True)
            with open(VR_VEILLE, 'a') as f:
                f.write(json.dumps({'quand': Q.horodatage(), 'film_id': m['id'], 'tmdb': m['tmdbId'], 'release': x}, ensure_ascii=False) + '\n')
    except Exception as e:
        L('relevé des versions réelles : %s non noté (%s)' % (m.get('title'), type(e).__name__))


def ligne_bilan(elements, maintenant=None):
    """Titre du message du matin : nouveautés qui le CONCERNENT parues depuis 22:00 la veille ; None s'il n'y en a pas."""
    n = maintenant or datetime.datetime.now().astimezone()
    debut = (n - datetime.timedelta(days=1)).replace(hour=22, minute=0, second=0, microsecond=0)
    noms = []
    for e in elements:
        try:
            q = datetime.datetime.fromisoformat(e['quand'])
        except (TypeError, ValueError):
            continue
        if e.get('pourquoi') and q >= debut and e.get('titre') and e['titre'] not in noms:
            noms.append(e['titre'] + ('' if e['genre'] == 'movie' else ' (S%02d)' % (e.get('saison') or 0)))
    if not noms:
        return None
    return 'Paru cette nuit : ' + ', '.join(noms[:4]) + (' et %d autre%s' % (len(noms) - 4, 's' if len(noms) > 5 else '') if len(noms) > 4 else '')


def passage():
    radarr, sonarr = Q.Arr('radarr'), Q.Arr('sonarr')
    idx = indexeurs()
    ok, detail = Q.budget_requetes(len(idx), fond=True)
    if not ok:
        L('passage reporté : budget des indexeurs (%s)' % detail); return None
    vus = lire(VUS, {})
    nouveaux, debit = [], []
    for i in idx:
        try:
            el = lire_flux(prowlarr('/%d/api' % i['id'], t='search', cat=','.join(map(str, i['cats'])), limit=100), i['nom'])
        except Exception as e:
            L('%s : flux illisible (%s)' % (i['nom'], type(e).__name__)); continue
        qs = sorted(x['quand'] for x in el if x['quand'])
        neufs = [x for x in el if cle_element(x) not in vus]
        debit.append({'indexeur': i['nom'], 'elements': len(el), 'nouveaux': len(neufs), 'plus_ancien': qs[0] if qs else None, 'plus_recent': qs[-1] if qs else None,
                      'trou_possible': bool(vus) and len(neufs) == len(el) and len(el) > 0})
        nouveaux += neufs
    ctx = contexte(radarr, sonarr)
    S = module('sim', os.path.dirname(ICI) + '/qualite/preuve/simuler-regles-v2.py')
    VR = module('vr', os.path.dirname(ICI) + '/qualite/versions-reelles.py')
    db = sqlite3.connect(f'file:{Q.DB}?mode=ro', uri=True, timeout=30); db.row_factory = sqlite3.Row
    page = lire(NOUV, {'elements': []})
    gardes = [e for e in page.get('elements') or [] if e.get('quand') and
              datetime.datetime.fromisoformat(e['quand']) > datetime.datetime.now().astimezone() - datetime.timedelta(days=GARDE_J)]
    ecartes = concernes = 0
    for x in nouveaux:
        vus[cle_element(x)] = int(time.time())
        g = genre_de(x)
        try:
            r = juger_film(x, radarr, ctx, S, db) if g == 'movie' else juger_serie(x, sonarr, ctx) if g == 'tv' else None
        except Exception as e:
            L('%s : analyse impossible (%s)' % (x['titre'][:60], type(e).__name__)); continue
        if not r:
            continue
        if r.get('ecarte'):
            ecartes += 1; continue
        if not r['pourquoi']:
            continue
        concernes += 1
        r['prenable'] = prenable(r, verifier=not SIMULER)
        if r.get('_vr'):
            noter_versions_reelles(r, VR)
        if r.get('_film'):
            try:
                r['action'] = declencher(r, radarr)
            except Exception as e:
                r['action'] = 'proposé (déclenchement impossible : %s)' % type(e).__name__
        r = {k: v for k, v in r.items() if not k.startswith('_')}
        r['cle'] = (r['hash'] or re.sub(r'[^A-Za-z0-9]+', '-', r['paru']))[:64]
        gardes = [e for e in gardes if e.get('cle') != r['cle']] + [r]
    gardes.sort(key=lambda e: e.get('quand') or '', reverse=True)
    doc = {'genere': datetime.datetime.now().isoformat(timespec='seconds'), 'requetes': len(idx), 'indexeurs': len(idx),
           'vus_ce_passage': len(nouveaux), 'ecartes_ce_passage': ecartes, 'concernes_ce_passage': concernes,
           'explication': "Nouveautés parues chez les indexeurs qui te concernent (attendues, meilleures que ta version, Ma liste, sagas). "
                          "Qualité annoncée dans le nom ; « prenable » vérifié chez le débrideur quand l'indexeur publie l'identifiant.",
           'elements': gardes[:150]}
    ecrire(NOUV, doc)
    limite = int(time.time()) - 21 * 86400
    ecrire(VUS, {k: v for k, v in vus.items() if v > limite})
    if not SIMULER:
        os.makedirs(ETAT, exist_ok=True)
        with open(DEBIT, 'a') as f:
            f.write(json.dumps({'quand': Q.horodatage(), 'flux': debit}, ensure_ascii=False) + '\n')
    L('veille : %d requête(s), %d nouveauté(s) lue(s), %d écartée(s), %d te concernent' % (len(idx), len(nouveaux), ecartes, concernes))
    maintenant = datetime.datetime.now().astimezone()
    if maintenant.hour == 6 and not SIMULER:
        etat = lire(ETAT + '/veille-bilan.json', {})
        if etat.get('jour') != maintenant.date().isoformat():
            t = ligne_bilan(gardes, maintenant)
            if t:
                lc.ntfy(t, 'Détail dans la page, rubrique « Vient de sortir ».', 1, categorie='discret')
            ecrire(ETAT + '/veille-bilan.json', {'jour': maintenant.date().isoformat(), 'titre': t})
    return doc


def main():
    global SIMULER
    a = sys.argv[1:]
    if not ({'--simuler', '--appliquer', '--etat'} & set(a)):
        print(__doc__); sys.exit(2)
    if '--etat' in a:
        d = lire(NOUV, {})
        print(json.dumps({k: d.get(k) for k in ('genere', 'requetes', 'vus_ce_passage', 'concernes_ce_passage')} | {'elements': len(d.get('elements') or [])},
                         ensure_ascii=False)); return
    SIMULER = '--simuler' in a
    passage()


if __name__ == '__main__':
    main()
