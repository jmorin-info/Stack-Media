#!/usr/bin/env python3
"""Veille des DATES DE SORTIE (chantier ia-autour-20261225, dates) : une seule estimation, des sources citées, un niveau de confiance, l'historique
des changements. Écrit config/demandes/data/sorties/dates.json (644, atomique, hors git : il nomme des titres), lu par la page et par le
calendrier (contrat : plan/ia-autour-20261225/dates/CONTRAT.md). TOUTE date y est un NOMBRE (epoch), jamais un texte.

Sources, dans l'ordre où elles coûtent :
  1. ce que la station a DÉJÀ, sans rien demander : Radarr (salle, numérique, physique, studio, sagas), Sonarr (statut, saisons, prochaine
     diffusion), les dates par pays déjà relevées par sorties-monde.py (config/sorties-monde/cache-dates.json), les parutions réellement vues
     par la veille des nouveautés (constat) ;
  2. la base de films déjà utilisée par la page (par le portail, comme sorties-monde.py) pour les seuls titres du calendrier absents du cache :
     20 fiches au plus par passage, relues tous les 3 à 14 jours ;
  3. SECONDE SOURCE des séries (accord de jmorin du 25/12) : TVmaze, interface publique sans compte ni clé, licence CC BY-SA (source citée
     dans le fichier), au moins 20 appels par 10 s permis : ici 1 appel toutes les 1,5 s, 40 séries au plus par passage, fiche gardée 3 jours
     (série en cours) à 14 jours (terminée), arrêt de la source pour le passage à la première erreur (aucune boucle). Seul l'identifiant
     public de la série part ; agent utilisateur générique ; rien de personnel ;
  4. seconde source des FILMS : en service dès qu'un contact est posé (25/12 17:45). Wikidata exige un contact dans l'agent utilisateur (règle des agents utilisateurs
     de Wikimedia) : rien ne part tant que jmorin n'a pas choisi ce contact dans config/sorties-monde/dates-reglages.json.
Aucune requête d'indexeur. Aucune demande automatique : « vient d'être annoncé » ne fait que proposer.

Usage : python3 -I dates-veille.py --simuler | --appliquer | --retour | --etat
  --simuler   : calcule tout avec ce qui est déjà sur la station, n'appelle aucune source en ligne, n'écrit rien, affiche les chiffres ;
  --appliquer : un passage complet ;
  --retour    : retire dates.json (la page et le calendrier reprennent leur calcul d'avant) ; l'historique est gardé.
"""
import datetime, importlib.util, json, os, sys, time, urllib.error, urllib.parse, urllib.request
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI); sys.path.insert(0, os.path.dirname(ICI)); sys.path.insert(0, os.path.dirname(ICI) + '/qualite')
import dates_lib as DL

PILE = '/srv/media-stack'
SORTIE = os.environ.get('SM_SORTIE', PILE + '/config/demandes/data/sorties')
ETAT = os.environ.get('SM_ETAT', PILE + '/config/sorties-monde')
DATES = SORTIE + '/dates.json'
CACHE_MONDE = ETAT + '/cache-dates.json'
COMPLEMENT = ETAT + '/dates-complement.json'
HISTORIQUE = ETAT + '/dates-historique.json'
ANNONCES = ETAT + '/dates-annonces.json'
CACHE_TVMAZE = ETAT + '/dates-tvmaze.json'
REGLE = ETAT + '/dates-regle.json'
REGLAGES = ETAT + '/dates-reglages.json'
PARUTIONS = ETAT + '/parutions-par-titre.json'
JOURNAL = ETAT + '/dates-veille.log'
CALENDRIER = os.environ.get('DV_CALENDRIER', PILE + '/config/demandes/data/fonctions/calendrier.json')
AGENT = 'mediatheque-dates/1.0 (calendrier domestique de dates de sortie)'
TVMAZE = 'https://api.tvmaze.com'
WIKIDATA = 'https://query.wikidata.org/sparql'
MAX_TVMAZE, MAX_COMPLEMENT, PAUSE_S = 40, 20, 1.5
PALIER_CONSTAT = 15           # une parution vue à ce palier ou mieux : une vraie version vidéo existe
GARDE_CHANGEMENTS_J, GARDE_ANNONCES_J = 365, 90
SIMULER = False


def L(m):
    print(m)
    if SIMULER:
        return
    try:
        os.makedirs(ETAT, exist_ok=True)
        with open(JOURNAL, 'a') as f:
            f.write('%s %s\n' % (datetime.datetime.now().isoformat(timespec='seconds'), m))
    except OSError:
        pass


def lire(p, d):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return d


def ecrire(p, d):
    if SIMULER:
        return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = os.path.join(os.path.dirname(p), '.' + os.path.basename(p) + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def sans_texte_de_date(doc):
    """Garde-fou : aucun champ de date en texte dans le fichier lu par la page. -> liste des chemins fautifs (vide = bon)."""
    faux = []

    def voir(x, ch):
        if isinstance(x, dict):
            for k, v in x.items():
                voir(v, ch + '.' + str(k))
        elif isinstance(x, list):
            for i, v in enumerate(x):
                voir(v, '%s[%d]' % (ch, i))
        elif isinstance(x, str) and len(x) >= 10 and x[:4].isdigit() and x[4] == '-' and x[7] == '-':
            faux.append(ch)
        elif ch.rsplit('.', 1)[-1] in ('t', 't_min', 't_max', 't_constat', 'maj', 'avant', 'apres') and not (x is None or (isinstance(x, int) and not isinstance(x, bool))):
            faux.append(ch)
    voir(doc, '')
    return faux


# ------------------------------------------------------------------------------------------------ sources en ligne (cadence douce)
class Source:
    """Lecture d'une source publique : pause entre deux appels, plafond par passage, arrêt à la première erreur (pas de boucle)."""
    def __init__(self, nom, plafond, ouvrir=None):
        self.nom, self.plafond, self.n, self.arret, self.ouvrir = nom, plafond, 0, None, ouvrir or urllib.request.urlopen

    def get(self, url, accept='application/json'):
        if self.arret or self.n >= self.plafond:
            return None
        if self.n:
            time.sleep(PAUSE_S)
        self.n += 1
        try:
            with self.ouvrir(urllib.request.Request(url, headers={'User-Agent': AGENT, 'Accept': accept}), timeout=20) as r:
                return json.loads(r.read() or b'null')
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {}
            self.arret = 'HTTP %d' % e.code
        except Exception as e:
            self.arret = type(e).__name__
        L('%s : arrêt pour ce passage (%s) après %d appel(s)' % (self.nom, self.arret, self.n))
        return None


def tvmaze_series(series, cache, src, maintenant):
    """Fiche de la seconde source pour chaque série (cache 3 jours en cours, 14 jours terminée). En cours d'abord. -> {id Sonarr: fiche}."""
    out = {}
    for s in sorted(series, key=lambda s: (s.get('status') == 'ended', s.get('title') or '')):
        k = str(s.get('tvdbId') or 's%s' % s.get('id'))
        c = cache.get(k)
        ttl = (14 if s.get('status') == 'ended' else 3) * 86400
        if (not c or maintenant - c.get('_t', 0) >= ttl) and not SIMULER:
            idm = s.get('tvMazeId') or (c or {}).get('id')
            if not idm and s.get('tvdbId'):
                idm = (src.get('%s/lookup/shows?thetvdb=%d' % (TVMAZE, s['tvdbId'])) or {}).get('id')
            x = src.get('%s/shows/%d?embed[]=nextepisode&embed[]=previousepisode' % (TVMAZE, idm)) if idm else None
            if x is not None:
                c = dict(DL.lire_tvmaze(x), _t=int(maintenant), absente=not x.get('id'))
                cache[k] = c
            elif not idm and not src.arret and src.n < src.plafond:      # la source a répondu « inconnue » : on ne redemande pas avant l'échéance
                c = cache[k] = {'absente': True, '_t': int(maintenant)}
        if c and not c.get('absente'):
            out[s.get('id')] = c
    return out


def wikidata_films(tmdbs, reglages, src):
    """Seconde source des films : ne part QUE si un contact a été choisi par jmorin (règle des agents utilisateurs de Wikimedia)."""
    contact = (reglages or {}).get('wikidata_contact')
    if not contact or SIMULER or not tmdbs:
        return {}
    url = WIKIDATA + '?format=json&query=' + urllib.parse.quote(DL.wikidata_requete(tmdbs))
    src.ouvrir = lambda req, timeout=20: urllib.request.urlopen(urllib.request.Request(req.full_url, headers={
        'User-Agent': 'mediatheque-dates/1.0 (%s)' % contact, 'Accept': 'application/sparql-results+json'}), timeout=60)
    return DL.wikidata_lire(src.get(url) or {})


def complement(cal, cache_monde, comp, maintenant):
    """Films du calendrier absents du cache des dates mondiales et pas encore en vidéo : dates par pays lues par le portail (source déjà en
    service, mêmes identifiants), 20 au plus par passage. -> nombre de fiches lues."""
    auj = datetime.date.today().isoformat()
    voulus = [t['tmdb'] for t in (cal.get('titres') or {}).values() if t.get('genre') == 'movie' and str(t.get('tmdb')) not in cache_monde
              and not ((t.get('prenable') or {}).get('date') or '9') <= auj and (t.get('etat') or {}).get('code') != 'chez_toi']
    for k in [k for k in comp if int(k) not in voulus and maintenant - comp[k].get('_t', 0) > 60 * 86400]:
        del comp[k]
    a_lire = [t for t in voulus if maintenant - (comp.get(str(t)) or {}).get('_t', 0) >= 3 * 86400]
    if SIMULER or not a_lire:
        return 0
    s = importlib.util.spec_from_file_location('sorties_monde', ICI + '/sorties-monde.py')
    SM = importlib.util.module_from_spec(s); s.loader.exec_module(SM)
    portail, n = SM.Portail(), 0
    for t in a_lire[:MAX_COMPLEMENT]:
        try:
            comp[str(t)] = dict(SM.dates_par_pays(portail.film(t) or {}), _t=int(maintenant)); n += 1
        except Exception as e:
            L('complément : arrêt pour ce passage (%s) après %d fiche(s)' % (type(e).__name__, n))
            break
    return n


# ------------------------------------------------------------------------------------------------ passage
def constats(reg):
    """{tmdb: epoch de la première parution réellement vue} d'après le registre de la veille (palier 15 ou mieux)."""
    out = {}
    for k, v in (reg or {}).items():
        if not k.startswith('film-') or not k[5:].isdigit():
            continue
        l = [DL.instant(p.get('quand')) for p in v.get('parutions') or [] if (p.get('palier') or 0) >= PALIER_CONSTAT]
        l = [x for x in l if x]
        if l:
            out[int(k[5:])] = min(l)
    return out


def saisons_dates(episodes):
    """{« n »: {debut: epoch de la première diffusion connue | None, episodes: nombre}} par saison, d'après les épisodes de Sonarr."""
    out = {}
    for e in episodes or []:
        x = out.setdefault(str(e.get('seasonNumber')), {'debut': None, 'episodes': 0})
        x['episodes'] += 1
        t = DL.instant(e.get('airDateUtc'))
        if t and (x['debut'] is None or t < x['debut']):
            x['debut'] = t
    return out


def libelle_wikidata(reglages):
    """environnement-20261225 : le libellé de la source suit le réglage (contact posé dans dates-reglages.json), il n'est plus figé."""
    if (reglages or {}).get('wikidata_contact'):
        return 'Wikidata (https://www.wikidata.org), licence CC0 : en service (contact posé dans dates-reglages.json)'
    return 'Wikidata (pas en service : aucun contact dans dates-reglages.json)'


def construire(films, collections, series, cache, tv, wd, parutions, hist, ann, cal, maintenant, auj=None):
    """Tout le calcul, sans réseau ni fichier (essayé hors ligne). -> (document dates.json, historique, annonces, règle)."""
    auj = auj or datetime.date.today()
    par_tmdb = {f['tmdbId']: f for f in films or [] if f.get('tmdbId')}
    r = DL.regle(films, auj)
    vus = constats(parutions)
    hist = hist or {'releves': {}, 'changements': []}
    titres, nouveaux = {}, []
    ids = {int(k) for k in cache if str(k).isdigit()} | {t for t, f in par_tmdb.items() if not f.get('hasFile') and f.get('monitored')}
    for t in sorted(ids):
        f, c = par_tmdb.get(t), cache.get(str(t)) or {}
        dates = DL.dates_film(c.get('par_pays'), f, (wd or {}).get(t))
        if not dates:
            continue
        cle = 'film-%d' % t
        possede = bool(f and f.get('hasFile'))
        v = DL.video(dates, f, r, auj, vus.get(t))
        suivi = DL.cles_suivies(dates)
        chg = DL.changements(hist['releves'].get(cle), suivi, cle, maintenant, auj, (f or {}).get('title') or c.get('titre'))
        nouveaux += chg
        hist['releves'][cle] = suivi
        titres[cle] = {'genre': 'movie', 'tmdb': t, 'titre': (f or {}).get('title') or c.get('titre'), 'possede': possede, 'dates': dates, 'video': v}
    etat_series = {}
    for s in series or []:
        if not s.get('tmdbId'):
            continue
        cle = 'serie-%d' % s['tmdbId']
        x = DL.serie(s, (tv or {}).get(s.get('id')), auj)
        suivi = {k: v for k, v in (('prochain', (x['prochain'] or {}).get('t')), ('saison', (x['saison_a_venir'] or {}).get('t'))) if v}
        chg = DL.changements(hist['releves'].get(cle), suivi, cle, maintenant, auj, s.get('title'))
        chg = [c for c in chg if not (c['champ'] == 'prochain' and c['sens'] != 'annonce' and (c['avant'] or 0) < maintenant)]   # l'épisode suivant n'est pas un report
        nouveaux += chg
        hist['releves'][cle] = suivi
        titres[cle] = dict({'genre': 'tv', 'tmdb': s['tmdbId'], 'titre': s.get('title')}, **x)
        etat_series[cle] = {'tmdb': s['tmdbId'], 'titre': s.get('title'), 'statut': x['statut'], 'statut_source2': x['statut_source2'],
                            'derniere_saison': x['derniere_saison']}
    lim = maintenant - GARDE_CHANGEMENTS_J * 86400
    hist['changements'] = [c for c in hist.get('changements') or [] if c.get('t_constat', 0) >= lim] + nouveaux
    par_cle = {}
    for c in hist['changements']:
        par_cle.setdefault(c['cle'], []).append({k: v for k, v in c.items() if k not in ('cle', 'titre')})
    for cle, x in titres.items():
        x['changements'] = par_cle.get(cle) or []
        x['repousse'] = DL.repousse(x['changements'], maintenant)
    # « vient d'être annoncé » : sagas possédées (Radarr) et séries (Sonarr + seconde source), comparées au passage précédent
    sagas = DL.suites_connues(collections, auj.year)
    ann = ann or {}
    neuves = DL.annonces(ann.get('etat'), sagas, etat_series, maintenant)
    lim = maintenant - GARDE_ANNONCES_J * 86400
    liste = [a for a in ann.get('annonces') or [] if a.get('t_constat', 0) >= lim] + neuves
    liste += [{'t_constat': c['t_constat'], 'sorte': 'date', 'cle': c['cle'], 'genre': 'movie' if c['cle'].startswith('film-') else 'tv',
               'tmdb': int(c['cle'].split('-')[1]), 'titre': c.get('titre'), 'libelle': c['libelle'], 't': c.get('apres')}
              for c in nouveaux if c['sens'] == 'annonce' and (c['champ'].split('|')[0] in ('numerique', 'physique', 'saison', 'prochain'))
              and (c.get('apres') or 0) >= maintenant]
    ann = {'etat': {'sagas': sagas, 'series': etat_series}, 'annonces': liste}
    a_venir = [{'sorte': 'suite', 'cle': 'film-%s' % t, 'genre': 'movie', 'tmdb': int(t), 'titre': f['titre'], 'annee': f['annee'], 'saga': s['nom'],
                't': (((titres.get('film-%s' % t) or {}).get('video') or {}).get('t')),
                'deja_en_video': bool(((titres.get('film-%s' % t) or {}).get('video') or {}).get('passee')), 'dans_radarr': int(t) in par_tmdb}
               for s in sagas.values() for t, f in s['films'].items()]
    a_venir += [{'sorte': 'saison', 'cle': cle, 'genre': 'tv', 'tmdb': x['tmdb'], 'titre': x['titre'], 'saison': x['saison_a_venir']['s'],
                 't': x['saison_a_venir']['t']} for cle, x in titres.items() if x['genre'] == 'tv' and x.get('saison_a_venir')]
    a_venir.sort(key=lambda x: (x['t'] is None, x['t'] or 0, x['titre'] or ''))
    doc = {'maj': int(maintenant),
           'forme': 'voir plan/ia-autour-20261225/dates/CONTRAT.md ; toute date est un epoch (films : midi UTC du jour ; épisodes : instant réel)',
           'sources': {'base-films': 'base de films de la page (par le portail), dates par pays', 'radarr': 'Radarr local (même origine que la base de films)',
                       'sonarr': 'Sonarr local', 'tvmaze': 'TVmaze (https://www.tvmaze.com), licence CC BY-SA', 'wikidata': libelle_wikidata(lire(REGLAGES, {})),
                       'constat': 'parution réellement vue par la veille'},
           'regle': {k: ({a: b for a, b in v.items() if a != 'ecarts'} if isinstance(v, dict) and 'ecarts' in v else
                         ({n: {a: b for a, b in s.items() if a != 'ecarts'} for n, s in v.items()} if k == 'familles' else v)) for k, v in r.items()},
           'titres': titres, 'annonces': sorted(liste, key=lambda a: -a['t_constat']), 'a_venir_connu': a_venir}
    doc['chiffres'] = chiffres(doc, cal, auj)
    return doc, hist, ann, r


def chiffres(doc, cal, auj):
    """Films pas encore en vidéo : combien ont une date annoncée, estimée, aucune ; par niveau de confiance. Et les mêmes sur le calendrier."""
    def compte(cles):
        n = {'films_pas_encore_en_video': 0, 'date_annoncee': 0, 'dont_confirmee': 0, 'dont_une_source': 0, 'date_estimee': 0, 'sans_date': 0,
             'hors_du_fichier': 0}
        for cle in cles:
            x = doc['titres'].get(cle)
            if x is None:
                n['films_pas_encore_en_video'] += 1; n['hors_du_fichier'] += 1; n['sans_date'] += 1
                continue
            v = x['video']
            if x.get('possede') or v.get('passee'):
                continue
            n['films_pas_encore_en_video'] += 1
            if v['confiance'] in ('confirmee', 'une_source'):
                n['date_annoncee'] += 1; n['dont_' + v['confiance']] += 1
            elif v['estimee']:
                n['date_estimee'] += 1
            else:
                n['sans_date'] += 1
        return n
    tous = compte([k for k, x in doc['titres'].items() if x['genre'] == 'movie'])
    out = {'tous_les_titres_suivis': tous}
    if cal:
        a = auj.isoformat()
        pas = [k for k, t in (cal.get('titres') or {}).items() if t.get('genre') == 'movie' and (t.get('etat') or {}).get('code') != 'chez_toi'
               and not ((t.get('prenable') or {}).get('date') or '9') <= a]
        out['calendrier_avant'] = {'films_pas_encore_en_video': len(pas), 'sans_date': sum(1 for k in pas if not cal['titres'][k].get('prenable'))}
        out['calendrier_apres'] = compte(pas)
    s = [x for x in doc['titres'].values() if x['genre'] == 'tv' and x.get('prochain')]
    out['series'] = {'suivies': sum(1 for x in doc['titres'].values() if x['genre'] == 'tv'), 'avec_prochaine_diffusion': len(s),
                     'dont_confirmee': sum(1 for x in s if x['prochain']['confiance'] == 'confirmee'),
                     'dont_en_desaccord': sum(1 for x in s if x['prochain'].get('desaccord')),
                     'vues_par_la_seconde_source': sum(1 for x in doc['titres'].values() if x['genre'] == 'tv' and x.get('statut_source2'))}
    return out


def passage():
    import qualite_lib as Q
    maintenant = int(time.time())
    radarr, sonarr = Q.Arr('radarr'), Q.Arr('sonarr')
    films, collections, series = radarr('GET', '/movie'), radarr('GET', '/collection'), sonarr('GET', '/series')
    for x in series:                                # dates des épisodes des saisons sans fichier ni diffusion connue (Sonarr local, rien ne sort)
        if any(n.get('seasonNumber') and not (n.get('statistics') or {}).get('episodeFileCount') and not (n.get('statistics') or {}).get('previousAiring')
               and (n.get('statistics') or {}).get('totalEpisodeCount') for n in x.get('seasons') or []):
            try:
                x['_saisons'] = saisons_dates(sonarr('GET', '/episode?seriesId=%d' % x['id']))
            except Exception as e:
                L('épisodes de la série %s illisibles (%s)' % (x.get('id'), type(e).__name__))
    cal = lire(CALENDRIER, {})
    cache = lire(CACHE_MONDE, {})
    comp = lire(COMPLEMENT, {})
    n_comp = complement(cal, cache, comp, maintenant)
    ecrire(COMPLEMENT, comp)
    cache = dict(comp, **cache)                     # le cache des dates mondiales prime ; le complément ne couvre que ses absents
    ctv = lire(CACHE_TVMAZE, {})
    src_tv = Source('seconde source des séries', MAX_TVMAZE)
    tv = tvmaze_series(series, ctv, src_tv, maintenant)
    ecrire(CACHE_TVMAZE, ctv)
    src_wd = Source('seconde source des films', 2)
    wd = wikidata_films([int(k) for k in cache if str(k).isdigit()], lire(REGLAGES, {}), src_wd)
    doc, hist, ann, r = construire(films, collections, series, cache, tv, wd, lire(PARUTIONS, {}), lire(HISTORIQUE, None), lire(ANNONCES, None),
                                   cal, maintenant)
    faux = sans_texte_de_date({k: v for k, v in doc.items() if k != 'forme'})
    if faux:
        L('REFUS d\'écrire dates.json : date en texte ou mal typée (%s)' % ', '.join(faux[:5]))
        sys.exit(1)
    ecrire(DATES, doc); ecrire(HISTORIQUE, hist); ecrire(ANNONCES, ann)
    ecrire(REGLE, dict({k: v for k, v in r.items()}, maj=maintenant))
    c = doc['chiffres']
    L('coût : %d fiche(s) de films (portail), %d appel(s) à la seconde source des séries, %d à celle des films' % (n_comp, src_tv.n, src_wd.n))
    L('dates : %d titre(s) ; films pas encore en vidéo %s ; séries %s ; %d changement(s) de date en mémoire, %d annonce(s)' % (
        len(doc['titres']), json.dumps(c['tous_les_titres_suivis'], ensure_ascii=False), json.dumps(c['series'], ensure_ascii=False),
        len(hist['changements']), len(doc['annonces'])))
    if c.get('calendrier_apres'):
        L('calendrier : avant %s ; après %s' % (json.dumps(c['calendrier_avant'], ensure_ascii=False), json.dumps(c['calendrier_apres'], ensure_ascii=False)))
    rj = (r.get('rejoue') or {})
    if rj:
        L('règle mesurée (%d films depuis %d, %d sorties directes écartées) : médiane %d jours, de %d à %d ; rejouée : %s ; « salle + 60 » : %s ; dans la fourchette %d %%' % (
            r['n'], r['depuis'], r['directs'], r['global']['mediane'], r['global']['p10'], r['global']['p90'], json.dumps(rj['regle_mesuree'], ensure_ascii=False),
            json.dumps(rj['salle_plus_60'], ensure_ascii=False), rj['dans_la_fourchette_pct']))
    return doc


def main():
    global SIMULER
    a = sys.argv[1:]
    if not ({'--simuler', '--appliquer', '--retour', '--etat'} & set(a)):
        print(__doc__); sys.exit(2)
    if '--etat' in a:
        d = lire(DATES, {})
        print(json.dumps({'maj': d.get('maj'), 'titres': len(d.get('titres') or {}), 'chiffres': d.get('chiffres')}, ensure_ascii=False)); return
    if '--retour' in a:
        try:
            os.remove(DATES); print('dates.json retiré : la page et le calendrier reprennent leur calcul d\'avant (historique gardé sous %s)' % ETAT)
        except FileNotFoundError:
            print('rien à retirer')
        return
    SIMULER = '--simuler' in a
    passage()


if __name__ == '__main__':
    main()
