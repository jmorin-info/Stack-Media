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
try:                                                             # ia-autour-20261225 : la décision est DITE (journal de nuit), jamais devinée
    sys.path.append('/srv/media-stack/scripts/intelligence'); import journal_ecrire as JE
except Exception:                                                # le journal ne doit jamais empêcher la tâche de tourner
    class JE:
        decision = staticmethod(lambda *a, **k: False)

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
PARUTIONS = ETAT + '/parutions-par-titre.json'   # series-nouveautes-20261225 (B7) : registre des parutions par titre (tendance locale)
PARUTIONS_J = 60
TRES_DEMANDE = 100             # reprises-indexeur-20261225 : « très demandé » au-delà de ce nombre de prises (jamais affiché en chiffre)
# Codes de raison (B4) : la page trie sur ces codes ; les phrases restent pour l'affichage.
# Codes de l'étude plan/series-nouveautes-20261225 § B4 / B5.
CODES = {'arrive': 'Arrivé chez toi', 'depasse': 'Tu as déjà mieux', 'attendu': "Tu l'attends", 'ma_liste': 'Dans Ma liste', 'saga': 'Dans une saga', 'serie_suivie': 'Ta série',
         'mieux': 'Mieux que ta version', 'premiere_vf': 'Première version française', 'gouts': 'Proche de tes goûts'}
CODES_GAIN = {'remux': 'remux du disque', 'dolby_vision': 'Dolby Vision', 'son_sans_perte': 'son sans perte', 'francais': 'piste française',
              'imax': 'IMAX', 'version_longue': 'version longue', '4k': '4K'}
CODES_ETAT = {'paru': 'paru', 'pret': 'prêt chez le débrideur', 'pris': 'prise lancée', 'arrive': 'arrivé chez toi',
              'depasse': 'une version au moins aussi bonne est arrivée'}


def gains(rel, tier, dv, etat):
    """B4 : ce que la version parue apporte par rapport au fichier possédé (codes) ; [] si rien de mesurable ou pas de fichier."""
    if not etat:
        return []
    g, q = [], rel['quality']['quality']
    if 'remux' in q['name'].lower() and 'remux' not in (etat.get('qualite') or '').lower():
        g.append('remux')
    if dv and dv not in ('aucun', None) and etat.get('dv') in (None, 'aucun'):
        g.append('dolby_vision')
    if Q.rang_audio_release(rel['title']) >= 3 and (etat.get('audio') or 0) < 3:
        g.append('son_sans_perte')
    if 'fre' in Q.langues_candidat(rel)[0] and 'fre' not in (etat.get('langues') or set()):
        g.append('francais')
    ed, ed_p = Q.edition_fine(rel['title']), etat.get('edition') or ''
    if ed.startswith('imax') and not ed_p.startswith('imax'):
        g.append('imax')
    if 'longue' in ed and 'longue' not in ed_p:
        g.append('version_longue')
    if (q.get('resolution') or 0) >= 2000 and (etat.get('res') or 0) < 2000:
        g.append('4k')
    return g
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
            noms = {}
            pile = list((i.get('capabilities') or {}).get('categories') or [])
            while pile:
                c = pile.pop()
                noms[c['id']] = c.get('name') or ''
                pile += c.get('subCategories') or []
            out.append({'id': i['id'], 'nom': i['name'], 'cats': voulu, 'noms_cats': noms})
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
                    'cats': sorted({int(c) for c in a.get('category') or [] if c.isdigit()}), 'indexeur': indexeur,
                    'grabs': int(un('grabs')) if (un('grabs') or '').isdigit() else None})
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
    if Q.est_allegee(rel.get('title') or ''):          # reprises-indexeur-20261225 : aussi par le nom
        return 'version allégée'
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
    if 'fre' in langs or Q.etiquettes_nom(rel['title'])['vf']:      # reprises-indexeur-20261225 : lu après le titre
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


RX_SOUS_CAT = ((r'collection|boxset|coffret|int[ée]grale', 'coffret'), (r'concert', 'concert'), (r'spectacle', 'spectacle'),
               (r'documentar|documentaire|documentary', 'documentaire'), (r'animation|cartoon|anime', 'animation'),
               (r'clip|music video', 'clip'), (r'sport', 'sport'), (r'emission|émission', 'emission'))


def sous_categorie(cats, noms):
    """reprises-indexeur-20261225 (B2) : {'code', 'libelle'} d'après la catégorie PROPRE à l'indexeur (numéros >= 100000, noms lus dans
    Prowlarr) ; code 'coffret', 'concert', 'spectacle', 'documentaire', 'animation', 'clip', 'sport', 'emission' ou None (film / série)."""
    propres = [c for c in cats or [] if c >= 100000 and (noms or {}).get(c)]
    for c in propres:
        for rx, code in RX_SOUS_CAT:
            if re.search(rx, noms[c], re.I):
                return {'code': code, 'libelle': noms[c]}
    return {'code': None, 'libelle': noms[propres[0]] if propres else None}


def champs_releve(x, pi=None, formats=None):
    """Champs gardés dans le relevé (forme pour la page) : sous-catégorie, date exacte, indicateur « très demandé » (jamais le chiffre),
    équipe et formats lus par Radarr / Sonarr."""
    return {'sous_categorie': x.get('sous_cat') or {'code': None, 'libelle': None}, 'paru_le': x.get('quand'),
            'tres_demande': bool((x.get('grabs') or 0) >= TRES_DEMANDE), 'cats': x.get('cats') or [],
            'equipe': (pi or {}).get('releaseGroup') or None, 'formats': sorted(c.get('name') for c in formats or [] if c.get('name'))}


def juger_film(x, radarr, ctx, S, db):
    p = radarr('GET', '/parse?title=' + urllib.parse.quote(x['titre']))
    pi = p.get('parsedMovieInfo') or {}
    if not pi.get('quality'):
        return None
    # series-nouveautes-20261225 (B1) : la réponse /parse n'a pas « hasFile » ; le film est lu dans la LISTE des films de Radarr.
    pm = p.get('movie') or {}
    tmdb0 = pm.get('tmdbId') or x['tmdb']
    m = (tmdb0 and ctx['par_tmdb'].get(tmdb0)) or (x.get('imdb') and ctx['par_imdb'].get(x['imdb'])) or None
    tmdb = (m or {}).get('tmdbId') or tmdb0
    if not tmdb:
        cle = (' '.join(norm(pi.get('movieTitle') or (pi.get('movieTitles') or [''])[0])), pi.get('year'))
        tmdb = ctx['monde_titres'].get(cle)
    rel = {'title': x['titre'], 'quality': pi['quality'], 'customFormats': p.get('customFormats') or [], 'languages': pi.get('languages') or [],
           'infoHash': x['hash'], 'size': x['taille'], 'indexer': x['indexeur'], 'protocol': 'torrent', 'rejections': [], 'customFormatScore': p.get('customFormatScore') or 0}
    r = {'genre': 'movie', 'tmdb': tmdb, 'titre': (m or {}).get('title') or pm.get('title') or (ctx['monde'].get(tmdb) or {}).get('titre') or pi.get('movieTitle'),
         'annee': (m or {}).get('year') or pi.get('year'), 'paru': x['titre'], 'quand': x['quand'], 'ou': x['indexeur'],
         'taille_go': round(x['taille'] / 1e9, 1), 'hash': x['hash'], 'possede': bool(m and m.get('hasFile'))}
    r.update(champs_releve(x, pi, p.get('customFormats')))
    e = ecarte(rel)
    if e:
        return dict(r, ecarte=e, pourquoi=[])
    tier, dv = Q.tier_release(rel)
    r.update(qualite=qualite_texte(rel, tier, dv), palier=tier, francais=francais(rel))
    pourquoi, action, codes = [], 'proposé', []
    r['gain'], r['etat'] = [], 'paru'
    if m and m.get('monitored') and not m.get('hasFile'):
        pourquoi.append('Tu l\'attends (suivi, pas encore dans ta médiathèque)'); codes.append('attendu')
        r['accepte_par_profil'] = accepte_par_profil(p, ctx['profils'].get(m['qualityProfileId']) or {'items': []})
        r['_film'] = m
    elif m and m.get('hasFile'):
        etat = S.etat(Q, db, m)
        g = gains(rel, tier, dv, etat)
        if etat and tier > etat['tier'] + 0.5:
            pourquoi.append('Meilleure que ta version (%s)' % (etat.get('qualite') or '?')); codes.append('mieux')
            r['gain'] = g or ['palier']
            r['_vr'] = (m, rel)
        elif etat and g == ['francais'] and tier >= etat['tier']:
            pourquoi.append('Première version française, au moins aussi bonne'); codes.append('premiere_vf'); r['gain'] = g
        elif etat:
            r['etat'] = 'depasse'
    if tmdb in ctx['ma_liste'] and not (m and m.get('hasFile')):
        pourquoi.append('Dans Ma liste'); codes.append('ma_liste')
    mo = ctx['monde'].get(tmdb)
    if mo and 'saga' in (mo.get('pourquoi') or []) and not (m and m.get('hasFile')):
        pourquoi.append('Dans une saga que tu as commencée' + (' (%s)' % mo['saga'] if mo.get('saga') else '')); codes.append('saga')
    pg = pourquoi_gouts(ctx['gouts'], 'film-%s' % tmdb) if tmdb and not (m and m.get('hasFile')) else None
    if pg:
        pourquoi.append(pg); codes.append('gouts')
    r.update(pourquoi=pourquoi, raisons=codes, raison=codes[0] if codes else None, action=action)
    return r


def _norm_nom(n):
    n = os.path.basename(str(n or ''))
    n = re.sub(r'\.(mkv|mp4|avi|m2ts|ts)$', '', n, flags=re.I)
    return re.sub(r'[^a-z0-9]+', '', n.lower())


def importee(paru, noms):
    """erreurs-optimisation-20261225 (E7) : « Arrivé chez toi » seulement si CETTE version a été importée (nom de scène, nom d'origine)."""
    p = _norm_nom(paru)
    return bool(p) and any(_norm_nom(n) == p for n in noms if n)


def noms_fichier_film(m):
    f = (m or {}).get('movieFile') or {}
    return [f.get('sceneName'), f.get('originalFilePath'), f.get('relativePath')]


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
    r.update(champs_releve(x, pe, p.get('customFormats')))
    e = ecarte(rel)
    if e:
        return dict(r, ecarte=e, pourquoi=[])
    tier, dv = Q.tier_release(rel)
    r.update(qualite=qualite_texte(rel, tier, dv), palier=tier, francais=francais(rel), pourquoi=[], raisons=[], raison=None, action='proposé',
             gain=[], etat='paru')
    eps = p.get('episodes') or []
    if s.get('monitored') and eps and any(ep.get('monitored') and not ep.get('hasFile') for ep in eps):
        r['pourquoi'].append('Épisode que tu suis, pas encore dans ta médiathèque'); r['raisons'].append('serie_suivie')
    elif eps and all(ep.get('hasFile') for ep in eps):
        # E7 : un seul état par ligne. « arrivé » seulement si c'est CETTE version qui est chez toi ; sinon tu as déjà ces épisodes (dépassé)
        noms = []
        for fid in sorted({ep.get('episodeFileId') for ep in eps if ep.get('episodeFileId')})[:3]:
            try:
                f = sonarr('GET', '/episodefile/%d' % fid) or {}
                noms += [f.get('sceneName'), f.get('relativePath'), f.get('originalFilePath')]
            except Exception:
                pass
        r['etat'] = 'arrive' if importee(x['titre'], noms) else 'depasse'
        r['action'] = None
    pg = pourquoi_gouts((ctx or {}).get('gouts'), 'serie-%s' % r['tmdb']) if r.get('tmdb') and not r['pourquoi'] else None
    if pg:
        r['pourquoi'].append(pg); r['raisons'].append('gouts')
    r['raison'] = r['raisons'][0] if r['raisons'] else None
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
        if not SIMULER:
            JE.decision('sorties/veille-nouveautes', 'laisse', 'plafond_go' if ' Go' in raison else 'plafond', 'la place ou le nombre prévus pour la nuit étaient atteints',
                        'film-%s' % m.get('tmdbId'), titre=m.get('title'), go=r.get('taille_go') or 0, classe='manuel', detail=raison)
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
    JE.decision('sorties/veille-nouveautes', 'demande', 'demande', 'tu le suivais et une bonne version vient de paraître', 'film-%s' % m.get('tmdbId'),
                titre=m.get('title'), go=r.get('taille_go') or 0, classe='manuel', detail='paru : %s' % r['paru'])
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


def annoncable(e):
    """series-nouveautes-20261225 (B1) : jamais d'annonce pour un film POSSÉDÉ sans gain mesuré (palier d'image supérieur)."""
    if e.get('etat') == 'arrive' or 'arrive' in (e.get('raisons') or []):
        return False                                   # déjà chez toi : rubrique « Arrivé chez toi », pas une parution à annoncer
    if e.get('genre') == 'movie' and e.get('possede') is not False:
        return bool(e.get('possede')) and bool(e.get('gain')) and bool({'mieux', 'premiere_vf'} & set(e.get('raisons') or []))
    return bool(e.get('pourquoi'))


def cle_titre(e):
    """B7 : un élément par titre (film : tmdb ; série : tvdb ou tmdb + saison)."""
    if e.get('genre') == 'movie':
        return 'film-%s' % (e.get('tmdb') or e.get('titre'))
    return 'serie-%s-S%s' % (e.get('tvdb') or e.get('tmdb') or e.get('titre'), e.get('saison'))


def un_par_titre(elements):
    """B7 : garde, par titre, la meilleure parution (palier puis la plus récente) ; compte les autres."""
    par = {}
    for e in elements:
        k = cle_titre(e)
        par.setdefault(k, []).append(e)
    out = []
    for k, l in par.items():
        l.sort(key=lambda e: (e.get('palier') or 0, e.get('quand') or ''), reverse=True)
        out.append(dict(l[0], autres_parutions=len(l) - 1, cle_titre=k))
    return out


def noter_parutions(reg, r, maintenant=None):
    """B7 : registre des parutions par titre (60 jours) : quand, où, palier, sous-catégorie ; rend possible la tendance locale."""
    k = cle_titre(r)
    l = [p for p in reg.get(k, {}).get('parutions', []) if p.get('paru') != r.get('paru')]
    l.append({'quand': r.get('quand'), 'ou': r.get('ou'), 'palier': r.get('palier'), 'sous_categorie': (r.get('sous_categorie') or {}).get('code'),
              'paru': r.get('paru')})
    n = maintenant or datetime.datetime.now().astimezone()
    lim = (n - datetime.timedelta(days=PARUTIONS_J)).isoformat()
    reg[k] = {'titre': r.get('titre'), 'genre': r.get('genre'), 'parutions': [p for p in l if (p.get('quand') or '') >= lim][-50:]}
    return reg


def rejuger(e, radarr, sonarr, ctx, S, db):
    """B5 : un élément gardé est relu à chaque passage (possession, attente, goûts changent) ; None s'il ne concerne plus."""
    x = {'titre': e['paru'], 'quand': e.get('quand'), 'taille': int((e.get('taille_go') or 0) * 1e9), 'hash': e.get('hash'),
         'tmdb': e.get('tmdb'), 'imdb': None, 'tvdb': e.get('tvdb'), 'cats': e.get('cats') or [], 'indexeur': e.get('ou'),
         'sous_cat': e.get('sous_categorie'), 'grabs': TRES_DEMANDE if e.get('tres_demande') else None}
    r = juger_film(x, radarr, ctx, S, db) if e.get('genre') == 'movie' else juger_serie(x, sonarr, ctx)
    if r and not r.get('ecarte') and not r.get('pourquoi') and {'attendu', 'ma_liste', 'serie_suivie'} & set(e.get('raisons') or []) \
            and (r.get('possede') or r.get('etat') in ('arrive', 'depasse')):
        # B5 : attendu puis arrivé chez toi : gardé (rubrique « Arrivé chez toi »), jamais annoncé (annoncable)
        # E7 : « arrivé » seulement si CETTE version a été importée ; sinon une autre version est chez toi : « Tu as déjà mieux » (dépassé)
        if e.get('genre') == 'movie':
            m = (ctx.get('par_tmdb') or {}).get(int(r.get('tmdb') or e.get('tmdb') or 0))
            venue = importee(e['paru'], noms_fichier_film(m))
        else:
            venue = r.get('etat') == 'arrive'
        if venue:
            r.update(pourquoi=['Arrivé chez toi'], raisons=['arrive'], raison='arrive', etat='arrive', gain=[])
        else:
            r.update(pourquoi=['Tu as déjà mieux'], raisons=['depasse'], raison='depasse', etat='depasse', gain=[])
    if r and r.get('etat') in ('arrive', 'depasse'):
        e = {k: v for k, v in e.items() if k not in ('prenable', 'action')}      # E7 : plus de « prenable » ni d'action sur une ligne arrivée
        r['action'] = None
        r.pop('prenable', None)
    if not r or r.get('ecarte') or not r.get('pourquoi'):
        return None
    for k in ('prenable', 'action', 'cle'):
        if k in e:
            r[k] = e[k]
    if r.get('etat') == 'paru':
        if str(r.get('action', '')).startswith('prise lancée'):
            r['etat'] = 'pris'
        elif str(r.get('prenable', '')).startswith('oui'):
            r['etat'] = 'pret'
    if 'attendu' not in r.get('raisons', []) and str(r.get('action', '')).startswith(('proposé (pas', 'en attente')):
        r['action'] = 'proposé'
    return {k: v for k, v in r.items() if not k.startswith('_')}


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
        if not annoncable(e):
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
        for x in el:
            x['sous_cat'] = sous_categorie(x['cats'], i.get('noms_cats'))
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
    relus = []
    for e in gardes:                      # B5 : relus à chaque passage ; un film possédé sans gain disparaît
        try:
            r2 = rejuger(e, radarr, sonarr, ctx, S, db) if e.get('paru') else None
        except Exception as ex:
            L('%s : relecture impossible (%s), gardé tel quel' % ((e.get('titre') or '')[:60], type(ex).__name__)); r2 = e
        if r2:
            relus.append(r2)
    gardes = relus
    parutions = lire(PARUTIONS, {})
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
        noter_parutions(parutions, r)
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
        if r.get('etat') == 'paru':
            r['etat'] = 'pris' if str(r.get('action', '')).startswith('prise lancée') else ('pret' if str(r.get('prenable', '')).startswith('oui') else 'paru')
        r['cle'] = (r['hash'] or re.sub(r'[^A-Za-z0-9]+', '-', r['paru']))[:64]
        gardes = [e for e in gardes if e.get('cle') != r['cle']] + [r]
    gardes = un_par_titre(gardes)
    gardes.sort(key=lambda e: e.get('quand') or '', reverse=True)
    ecrire(PARUTIONS, parutions)
    doc = {'genere': datetime.datetime.now().isoformat(timespec='seconds'), 'requetes': len(idx), 'indexeurs': len(idx),
           'vus_ce_passage': len(nouveaux), 'ecartes_ce_passage': ecartes, 'concernes_ce_passage': concernes,
           'explication': "Nouveautés parues chez les indexeurs qui te concernent (attendues, meilleures que ta version, Ma liste, sagas). "
                          "Qualité annoncée dans le nom ; « prenable » vérifié chez le débrideur quand l'indexeur publie l'identifiant.",
           'codes_raisons': CODES, 'codes_gain': CODES_GAIN, 'codes_etat': CODES_ETAT,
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
