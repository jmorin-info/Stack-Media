#!/usr/bin/env python3
"""repli-series.py : episodes de SERIES surveilles, diffuses et introuvables -> nouvelle recherche reguliere et REPLI PROGRESSIF
(22/12/2026, chantier repli-series-20261222 ; extension aux series de repli-demandes.py, qui ne traite que les films).
Regle de jmorin : « mieux vaut une version correcte maintenant, remplacee plus tard par une meilleure, que rien du tout ».

Constat (plan/REPLI-SERIES-20261222.md) : Sonarr ne cherche un episode qu'a la mise sous surveillance, puis n'ecoute que le RSS ;
un episode ancien (saison mise sous surveillance plus tard, fichier defectueux retire) ou dont les seules versions en cache AllDebrid
sont « hors profil » (FastSUB, groupe LQ, HDTV, trop petite) reste manquant indefiniment.

Perimetre : series surveillees de /data/library/tv et /data/trident/series (liens AllDebrid dans les deux cas), profil autre que
« Local (sans mise a niveau) », episodes surveilles, diffuses depuis au moins 6 h, sans fichier, absents de la file.
Laisses a leur traitement en cours (pas de doublon de recherche) :
  - series-montee.py (saisons « recentes » et episodes defectueux) tant qu'il n'a pas conclu « aucune » / « echec » ;
  - greys-saisons.py (saisons de Grey's Anatomy entierement diffusees et sans aucun fichier) tant que sa minuterie a un passage prevu ;
  - L'Attaque des Titans (rapatriement sur disque en cours) : jamais touchee.
  - « Garder mon choix » (config/demandes/data/versions/choix.json, via choix_manuel.py) : saison ou episode marque = jamais cherche,
    jamais couvert par un pack, suivi arrete.
  - episodes-recents.py fait les recherches des 24 premieres heures d'un nouvel episode : ici, rien avant 24 h pour ces episodes.

Paliers (age = depuis la diffusion, ou depuis le premier constat si l'episode est devenu recherche plus tard : saison ancienne
mise sous surveillance) :
  niveau 0 (des 6 h)  : nouvelle recherche ; la meilleure release ACCEPTEE par le profil, en cache, aux langues strictes est prise.
  niveau 1 (des 24 h) : si aucune : la meilleure release EN CACHE (infohash verifie, aucune prise gaspillee) ecartee seulement pour des
                        raisons « de confort » : taille sous le minimum, groupe note LQ / FR LQ, FastSUB, x265 en HD, qualite HD hors
                        du profil (HDTV, WEB 720p, 2160p), sources sans seeders, liste noire « hors cache » (le cache est reverifie).
                        Langues strictes : prise de vues reelles = VO (VOSTFR, MULTi ou VO seule : sous-titres par Bazarr) ;
                        serie francaise = VF ; anime japonais = piste japonaise ; dessin anime occidental = MULTi.
  niveau 2 (des 72 h) : niveau suivant des regles de langue : VF seule pour une serie etrangere en prise de vues reelles, VO seule
                        ou VF seule pour un dessin anime ; anime : la piste japonaise reste obligatoire ; serie francaise : la VF.
                        SD (DVD, 480p, 576p) seulement pour une serie d'avant 2008 (pas de HD publiee).
Jamais : SDTV, qualite inconnue, BR-DISK, AV1, upscale, extras, raws et groupes LQ d'anime, doublage seul d'un anime, packs
multi-saisons (bogue Decypharr), release hors cache, release qui couvre un episode DEJA PRESENT (aucun remplacement d'un fichier
existant, hors version de repli suivie).
Packs : une recherche par saison quand au moins 2 episodes de la saison manquent ; a qualite egale (meme resolution) un pack en cache
passe avant les episodes isoles. Animes : une recherche par episode (Sonarr cherche aussi le numero absolu), 1 par passage, 1 par serie
et par 24 h (une recherche anime coute ~30 requetes par indexeur).
Episode du jour d'une serie en cours de diffusion : aucune version de repli avant 24 h apres la diffusion (la bonne version WEB
sort en general dans les heures qui suivent ; episodes-recents.py la cherche a +1, +3, +6, +12 h).
Frequence : une recherche par saison/episode toutes les 12 h (24 h au niveau 2, 24 h pour un anime), au plus 3 recherches par passage,
2 par serie et par 24 h, 30 par 24 h au total ; budget Prowlarr « fond » (150 req/h) ; quota de prises 7/h par indexeur prive ;
une recherche toutes les 25 s ; meme verrou qu'ameliorer.py et repli-demandes.py ; rien si les indexeurs prives sont suspendus.
Suivi : une version de repli reste suivie ; sa saison est recherchee toutes les 48 h (7 jours pour un anime) et seule une release
ACCEPTEE par le profil (vraie mise a niveau, Sonarr l'approuve) et en cache est prise ; le suivi s'arrete quand le fichier a change.
Le RSS de Sonarr (mise a niveau automatique, profils avec cutoff) continue aussi. Notification ntfy (categorie « a voir », regroupee)
a chaque version de repli.

Modes : --simuler [--series ID[:S[:E]] [--niveau N]] [--detail] (rien n'est pris ; --detail : verdict de chaque release) | --appliquer [idem] | --liste (cibles, sans recherche)
        | --etat | --retour (arrete la minuterie ; aucun fichier supprime).
Etat : config/qualite/repli-series.json ; journal : config/qualite/repli-series.log. Aucun secret affiche. Lancer avec python3 -I.
"""
import datetime, fcntl, json, os, re, subprocess, sys, time, urllib.error, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
import qualite_lib as Q
import ameliorer as A
import choix_manuel as CM          # « garder mon choix » (pwa-versions-20261222) : jamais touche

DONNEES = os.environ.get('REPLI_SERIES_DONNEES', Q.DONNEES)
ETAT = DONNEES + '/repli-series.json'
JOURNAL = DONNEES + '/repli-series.log'
VERROU = os.environ.get('REPLI_SERIES_VERROU', A.VERROU)
SERIES_MONTEE = Q.DONNEES + '/series-montee.json'
HORS_CACHE = Q.RACINE + '/config/hors-cache/etat.json'
SONARR_URL = os.environ.get('REPLI_SERIES_SONARR', 'http://127.0.0.1:8989/api/v3')
RADARR_URL = os.environ.get('REPLI_SERIES_RADARR', 'http://127.0.0.1:7878/api/v3')
RACINES = ('/data/library/tv/', '/data/trident/series/')
PROFIL_LOCAL = 'Local (sans mise à niveau)'
EXCLUS = re.compile(r'attack on titan|shingeki|attaque des titans', re.I)     # rapatriement sur disque en cours (autre chantier)
GREYS_ID, GREYS_TIMER, GREYS_FIN = 79, 'media-greys-saisons.timer', '2026-12-25T06:00:00Z'

DELAI_H = 6
NIVEAU1_H = 24
NIVEAU2_H = 72
RECENT_H = 24                   # episode diffuse depuis moins de 24 h : laisse a episodes-recents.py
INTERVALLE_H = {0: 12, 1: 12, 2: 24}
INTERVALLE_ANIME_H = 24
SUIVI_H, SUIVI_ANIME_H = 48, 168
ATTENTE_IMPORT_H = 6            # apres une prise : delai avant de considerer l'episode a nouveau manquant (prise refusee, import rate)
MAX_RECHERCHES_PASSE = 3
MAX_ANIME_PASSE = 1
MAX_SERIE_24H = 2
MAX_JOUR = 30
MAX_PRISES_UNITE = 3            # envois par saison/episode et par passage (episodes isoles d'une meme saison)
MAX_AVEUGLES_UNITE = 1          # release acceptee par le profil sans infohash connu (TorrentLeech) : 1 essai par passage
DETAIL = False                  # --detail : une ligne par release (constat)
COUT = {'anime': 30, 'saison': 4, 'episode': 3}     # requetes estimees PAR indexeur (mesure du 22/12 : Pokemon 26-28, saison 4)

QUALITES_HD = {'HDTV-720p', 'WEBDL-720p', 'WEBRip-720p', 'Bluray-720p', 'HDTV-1080p', 'WEBDL-1080p', 'WEBRip-1080p', 'Bluray-1080p',
               'Bluray-1080p Remux', 'HDTV-2160p', 'WEBDL-2160p', 'WEBRip-2160p', 'Bluray-2160p', 'Bluray-2160p Remux'}
QUALITES_SD = {'DVD', 'WEBDL-480p', 'WEBRip-480p', 'Bluray-480p', 'Bluray-576p'}      # niveau 2, series d'avant 2008 seulement
ANNEE_SD = 2008
PROSCRITS = {'AV1', 'BR-DISK', 'Extras', 'Upscaled', 'Anime Raws', 'Anime LQ Groups', 'Dubs Only', 'Multi-Season Pack (hors Recyclarr)'}
REJETS_TOLERES = ('smaller than minimum', 'is not wanted in profile', 'profile minimum', 'Not enough seeders', 'Contains these ignored terms')
RX_MULTI = re.compile(r'\bMULTI\w*\b', re.I)
RX_VOSTFR = re.compile(r'\b(VOSTFR|SUBFRENCH|FANSUB|FASTSUB)\b', re.I)
RX_VF = re.compile(r'\b(VFF|VFQ|VFI|VF2|VOF|TRUEFRENCH|FRENCH)\b', re.I)


# ---------------------------------------------------------------- outils (remplacables par les tests hors ligne)
class Api:
    def __init__(self, base, cle):
        self.base, self.cle = base, cle

    def __call__(self, methode, chemin, corps=None, delai=300):
        req = urllib.request.Request(self.base + chemin, method=methode, data=None if corps is None else json.dumps(corps).encode(),
                                     headers={'X-Api-Key': self.cle, 'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=delai) as r:
            brut = r.read()
        return json.loads(brut) if brut else None


def apis():
    return Api(SONARR_URL, Q.env('SONARR_API_KEY')), Api(RADARR_URL, Q.env('RADARR_API_KEY'))


CACHE = Q.en_cache_alldebrid
BUDGET = Q.budget_requetes
QUOTA = A.quota_ok
PAUSE = A.pause_recherche
INDISPONIBLES = A.indexeurs_indisponibles
LIMITE_PROWLARR = A.limite_prowlarr


def NOTIFIER(titre, message, serie):
    return Q.ntfy(titre, message, 3, 'arrow_down_small', categorie='avoir', **Q.options_titre(serie, 'tv'))


def maintenant():
    return datetime.datetime.now(datetime.timezone.utc)


def iso(d):
    return d.strftime('%Y-%m-%dT%H:%M:%SZ')


def lire_iso(s):
    try:
        return datetime.datetime.strptime((s or '')[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return None


def heures(depuis, t=None):
    d = lire_iso(depuis)
    return ((t or maintenant()) - d).total_seconds() / 3600 if d else 1e9


def log(m, ecrire=True):
    ligne = '%s %s' % (Q.horodatage(), m)
    print(ligne, flush=True)
    if ecrire:
        os.makedirs(DONNEES, exist_ok=True)
        with open(JOURNAL, 'a') as f:
            f.write(ligne + '\n')


def lire_etat():
    try:
        e = json.load(open(ETAT))
    except (OSError, ValueError):
        e = {}
    for k in ('episodes', 'unites', 'series'):
        e.setdefault(k, {})
    e.setdefault('jour', [])
    return e


def ecrire_etat(e):
    os.makedirs(DONNEES, exist_ok=True)
    tmp = ETAT + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(e, f, indent=1, ensure_ascii=False)
    os.replace(tmp, ETAT)


def hashs_connus():
    """titre de release -> infohash appris par hors-cache.py (TorrentLeech : lu dans les journaux de Decypharr)."""
    try:
        e = json.load(open(HORS_CACHE))
        return {v['titre']: v['hash'] for v in (e.get('liste') or {}).values() if v.get('hash')}
    except (OSError, ValueError):
        return {}


def rss_coupe_partout():
    try:
        p = json.load(open(HORS_CACHE)).get('pauses') or {}
    except (OSError, ValueError):
        return False
    return 'C411' in p and 'TorrentLeech' in p


def greys_actif():
    """True tant que la minuterie de greys-saisons.py a un passage prevu (repli au-dela de GREYS_FIN si systemctl est illisible)."""
    try:
        p = subprocess.run(['systemctl', 'show', '-P', 'NextElapseUSecRealtime', GREYS_TIMER], capture_output=True, text=True, timeout=20)
        if p.returncode == 0:
            return p.stdout.strip() not in ('', 'n/a', '0')
    except (OSError, subprocess.SubprocessError):
        pass
    return maintenant() < lire_iso(GREYS_FIN)


def choix():
    return CM.lire()


def garde(d, sid, saison, episode=None):
    """Vrai si jmorin a coche « Garder mon choix » sur la saison ou sur cet episode (cles tv:<serie>:<saison>[:<episode>])."""
    return ('tv:%d:%d' % (sid, saison)) in d or (episode is not None and ('tv:%d:%d:%d' % (sid, saison, episode)) in d)


def proprietaires():
    """{(serie, saison) | (serie, saison, episode): motif} : saisons/episodes laisses a un autre traitement en cours."""
    res = {}
    try:
        d = json.load(open(SERIES_MONTEE))
    except (OSError, ValueError):
        d = {}
    for sid, r in (d.get('recentes') or {}).items():
        if r.get('etat') not in ('aucune', 'echec', 'refuse', 'termine'):
            res[(int(sid), int(r.get('saison', -1)))] = 'series-montee (saison recente, passage de nuit)'
    for cle, r in (d.get('episodes') or {}).items():
        m = re.match(r'^(\d+)-S(\d+)E(\d+)$', cle)
        if m and r.get('etat') not in ('aucune', 'echec', 'refuse', 'termine'):
            res[(int(m.group(1)), int(m.group(2)), int(m.group(3)))] = 'series-montee (episode defectueux)'
    return res


# ---------------------------------------------------------------- regles
def categorie(s):
    orig = Q.code_langue((s.get('originalLanguage') or {}).get('name'))
    if orig == 'fre':
        return 'fr'
    if A.est_anime_ja(s) or s.get('seriesType') == 'anime':
        return 'anime'
    if A.est_dessin_anime(s):
        return 'dessin'
    return 'reel'


def langues_release(s, r):
    """(langues audio annoncees, sous-titres FR annonces) d'apres Sonarr et le nom de la release."""
    orig = Q.code_langue((s.get('originalLanguage') or {}).get('name')) or 'und'
    cand, inconnu = Q.langues_candidat(r)
    t = r.get('title') or ''
    if inconnu or not cand:
        cand = cand | {orig}
    vost = bool(RX_VOSTFR.search(t))
    if RX_MULTI.search(t):
        cand = cand | {orig, 'fre'}
    elif vost:
        cand = (cand - {'fre'}) | ({orig} if orig != 'fre' else set()) or {'und'}   # VOSTFR : VO etrangere + sous-titres FR
    elif Q.etiquettes_nom(t)['vf'] and orig != 'fre':      # reprises-indexeur-20261225 : lu après le titre (« French » d'un titre n'est pas une VF)
        cand = {'fre'}                            # « VFF » sans MULTi : VF seule (Sonarr l'analyse parfois en anglais)
    return cand, vost


def regle_langue(s, r, niveau):
    """(acceptable, rang) selon les regles de jmorin. rang : 2 MULTi/VOSTFR, 1 VO seule, 0 VF seule."""
    orig = Q.code_langue((s.get('originalLanguage') or {}).get('name')) or 'und'
    cand, vost = langues_release(s, r)
    multi = 'fre' in cand and len(cand) >= 2
    rang = 2 if (multi or vost) else (1 if orig in cand else 0)
    cat = categorie(s)
    if cat == 'fr':
        return 'fre' in cand, rang
    if cat == 'anime':
        return 'jpn' in cand, rang                 # piste japonaise obligatoire, a tous les niveaux
    if cat == 'dessin':
        return (multi or (niveau >= 2 and ('fre' in cand or orig in cand))), rang
    return (orig in cand or (niveau >= 2 and 'fre' in cand)), rang


def classe_resolution(r):
    h = (r.get('quality') or {}).get('quality', {}).get('resolution') or 0
    return 3 if h >= 2000 else 2 if h >= 1000 else 1 if h >= 700 else 0


def motif_rejet(r):
    """Cause lisible d'un refus Sonarr (constat)."""
    rej = ' ; '.join(r.get('rejections') or [])
    noms = {c['name'] for c in r.get('customFormats') or []}
    for motif, cle in (('serie non reconnue (titre ou numerotation)', 'Unknown Series'), ('episode non identifie (numerotation)', 'Unable to identify'),
                       ('nom illisible', 'Unable to parse'), ('pack multi-saisons', 'Multi-season'), ('autre saison', 'Wrong season'),
                       ("episode non demande", "wasn't requested"), ('episode deja present', 'Existing file'),
                       ('liste noire hors cache', 'ignored terms'), ('taille sous le minimum', 'smaller than minimum'),
                       ('qualite hors profil', 'not wanted in profile'), ('0 source', 'Not enough seeders')):
        if cle in rej:
            return motif
    if 'profile minimum' in rej:
        for m, n in (('FastSUB', 'FastSUB'), ('groupe LQ', 'LQ'), ('groupe FR LQ', 'FR LQ'), ('x265 en HD', 'x265 (HD)'), ('AV1', 'AV1'),
                     ('VF seule', 'Language: Not Original')):
            if n in noms:
                return 'score : ' + m
        return 'score sous le minimum'
    return rej[:60] or 'refus inconnu'


def evaluer(s, r, eps, cibles, suivis):
    """Release r pour la serie s. eps : {id: episode Sonarr}, cibles : {id episode: niveau}, suivis : {id episode}.
    -> dict(ok, groupe 'profil'|'suivi'|'repli', couverts, niveau, rang, motif)."""
    res = {'ok': False, 'groupe': None, 'couverts': [], 'niveau': -1, 'rang': 0, 'motif': ''}
    if r.get('protocol') != 'torrent':
        res['motif'] = 'pas un torrent'; return res
    if r.get('mappedSeriesId') != s['id']:
        res['motif'] = motif_rejet(r) if r.get('rejections') else 'autre serie'; return res
    couv = [m['id'] for m in r.get('mappedEpisodeInfo') or [] if m.get('id')]
    res['couverts'] = couv
    if not couv:
        res['motif'] = 'episode non identifie (numerotation)'; return res
    presents = [i for i in couv if (eps.get(i) or {}).get('hasFile') and i not in suivis]
    if presents:
        res['motif'] = 'couvre %d episode(s) deja present(s)' % len(presents); return res
    utiles = [i for i in couv if i in cibles or i in suivis]
    if not utiles:
        res['motif'] = 'aucun episode recherche'; return res
    noms = {c['name'] for c in r.get('customFormats') or []}
    if noms & PROSCRITS or 'Multi-season' in ' '.join(r.get('rejections') or []):
        res['motif'] = 'format proscrit (%s)' % (', '.join(sorted(noms & PROSCRITS)) or 'pack multi-saisons'); return res
    if Q.est_allegee(r.get('title') or '') or 'Version allegee (HDLight, 4KLight, mHD)' in noms:   # reprises-indexeur-20261225 : jamais, même en repli
        res['motif'] = 'version allégée'; return res
    qn = r['quality']['quality']['name']
    niv = min([cibles[i] for i in couv if i in cibles] or [-1])
    res['niveau'] = niv
    if qn not in QUALITES_HD and not (qn in QUALITES_SD and niv >= 2 and (s.get('year') or 9999) < ANNEE_SD):
        res['motif'] = 'qualite exclue (%s)' % qn; return res
    suivi = any(i in suivis for i in couv)
    ok_l, rang = regle_langue(s, r, max(niv, 1) if r.get('approved') else niv)
    res['rang'] = rang
    if not ok_l:
        res['motif'] = 'langue hors regles (niveau %d)' % max(niv, 1 if r.get('approved') else niv); return res
    if r.get('approved') and not r.get('rejected'):
        res.update(ok=True, groupe='suivi' if suivi else 'profil'); return res
    if suivi or niv < 1:
        res['motif'] = motif_rejet(r) + ('' if suivi else ' (repli des 24 h)'); return res
    for x in r.get('rejections') or []:
        if not any(t in x for t in REJETS_TOLERES):
            res['motif'] = 'refus non tolere : ' + motif_rejet(r); return res
        if 'Contains these ignored terms' in x and '/^' not in x:
            res['motif'] = 'terme ignore hors liste noire automatique'; return res
    res.update(ok=True, groupe='repli')
    return res


def cle_tri(c):
    r = c['rel']
    tier, _ = Q.tier_release(r)
    return (classe_resolution(r), len([i for i in c['couverts'] if i in c['_utiles']]), tier, c['rang'],
            Q.rang_audio_release(r['title']), r.get('customFormatScore', 0), r.get('seeders') or 0)


def libelle_eps(eps, ids):
    l = sorted((eps[i]['seasonNumber'], eps[i]['episodeNumber']) for i in ids if i in eps)
    if not l:
        return '?'
    if len(l) == 1:
        return 'S%02dE%02d' % l[0]
    if all(x[0] == l[0][0] for x in l):
        return 'S%02dE%02d-E%02d (%d episodes)' % (l[0][0], l[0][1], l[-1][1], len(l))
    return '%d episodes' % len(l)


# ---------------------------------------------------------------- cibles
def manquants(son):
    out, page = [], 1
    while True:
        r = son('GET', '/wanted/missing?page=%d&pageSize=500&monitored=true&includeSeries=false&sortKey=airDateUtc&sortDirection=descending' % page)
        out += r.get('records') or []
        if len(out) >= (r.get('totalRecords') or 0) or not r.get('records'):
            return out
        page += 1


def niveau_de(age_h):
    return 2 if age_h >= NIVEAU2_H else 1 if age_h >= NIVEAU1_H else 0 if age_h >= DELAI_H else -1


def cibles(son, e, filtre=None, forcer=None, t=None, ecrire=True):
    """-> (unites {cle: unite}, series {id: serie}, ecartes [(serie, episode, motif)]). Met a jour e['episodes'] (premier constat, suivi)."""
    t = t or maintenant()
    series = {s['id']: s for s in son('GET', '/series')}
    profils = {p['id']: p['name'] for p in son('GET', '/qualityprofile')}
    file_ = son('GET', '/queue?pageSize=1000&includeUnknownSeriesItems=false') or {}
    en_file = {q.get('episodeId') for q in file_.get('records') or []}
    prop = proprietaires()
    gardes = choix()
    greys, eps_cache = None, {}
    unites, ecartes, vus = {}, [], set()
    for ep in manquants(son):
        sid = ep['seriesId']
        s = series.get(sid)
        if not s or (filtre and not filtre(ep)):
            continue
        k = str(ep['id'])
        vus.add(k)
        st = e['episodes'].get(k)
        air = ep.get('airDateUtc')
        if not air or heures(air, t) < 0:
            continue
        if st is None:
            st = e['episodes'][k] = {'serie': s['title'], 'sid': sid, 's': ep['seasonNumber'], 'e': ep['episodeNumber'],
                                     'diffusion': air[:19] + 'Z', 'premier_vu': iso(t)}
        motif = None
        if profils.get(s.get('qualityProfileId')) == PROFIL_LOCAL:
            motif = 'profil Local (sans recherche automatique)'
        elif not (s.get('path') or '').startswith(RACINES):
            motif = 'hors bibliotheque'
        elif garde(gardes, sid, ep['seasonNumber'], ep['episodeNumber']):
            motif = 'garder mon choix (version choisie par jmorin)'
        elif EXCLUS.search(s['title']) or EXCLUS.search(s.get('path') or ''):
            motif = 'exclue (rapatriement sur disque en cours, autre chantier)'
        elif not s.get('monitored'):
            motif = 'serie non surveillee'
        elif ep['id'] in en_file:
            motif = 'deja dans la file'
        elif (sid, ep['seasonNumber']) in prop or (sid, ep['seasonNumber'], ep['episodeNumber']) in prop:
            motif = prop.get((sid, ep['seasonNumber'])) or prop.get((sid, ep['seasonNumber'], ep['episodeNumber']))
        elif sid == GREYS_ID:
            if greys is None:
                greys = greys_actif()
            if greys:
                if sid not in eps_cache:
                    eps_cache[sid] = son('GET', '/episode?seriesId=%d' % sid)
                eps_s = [x for x in eps_cache[sid] if x['seasonNumber'] == ep['seasonNumber']]
                if not any(x.get('hasFile') for x in eps_s) and all(heures(x.get('airDateUtc'), t) > 0 for x in eps_s if x.get('airDateUtc')):
                    motif = 'greys-saisons.py (saison complete sans fichier, passages de nuit jusqu\'au 25/12)'
        pris = st.get('pris') or {}
        if not motif and pris and not pris.get('echec') and heures(pris.get('date'), t) < ATTENTE_IMPORT_H:
            motif = 'prise envoyee, import attendu'
        # age : depuis la diffusion, ou depuis le premier constat (saison mise sous surveillance plus tard)
        ref = max(lire_iso(st['diffusion']) or t, lire_iso(st['premier_vu']) or t)
        age = (t - ref).total_seconds() / 3600
        niv = niveau_de(age)
        if niv < 0 and heures(air, t) >= DELAI_H:
            niv = 0                                    # diffuse depuis plus de 6 h : la simple recherche (niveau 0) est due tout de suite
        if forcer is not None:
            niv = forcer
        elif heures(air, t) < RECENT_H and (s.get('path') or '').startswith('/data/library/tv/'):
            niv = -1                                   # episode du jour : episodes-recents.py cherche ; pas de repli avant 24 h
        st['niveau'] = niv
        if motif:
            st['ecarte'] = motif
            ecartes.append((s, ep, motif))
            continue
        st.pop('ecarte', None)
        if niv < 0:
            continue
        anime = s.get('seriesType') == 'anime'
        cle = '%d:%d' % (sid, ep['seasonNumber'])
        u = unites.setdefault(cle, {'cle': cle, 'sid': sid, 'saison': ep['seasonNumber'], 'anime': anime, 'cibles': {}, 'suivis': set(),
                                    'en_file': en_file})
        u['cibles'][ep['id']] = niv
    # episodes sans fichier qui ne sont plus « manquants » (arrives, desurveilles) : oubli, sauf version prise (suivi)
    for k in [k for k, v in e['episodes'].items() if k not in vus and not v.get('pris')]:
        if not filtre:
            del e['episodes'][k]
    # unites : saison si >= 2 episodes recherches (packs), sinon episode ; anime : toujours episode par episode
    finales = {}
    for u in unites.values():
        if u['anime'] or len(u['cibles']) == 1:
            for i, niv in u['cibles'].items():
                ep = e['episodes'][str(i)]
                c = '%d:%d:%d' % (u['sid'], u['saison'], ep['e'])
                finales[c] = dict(u, cle=c, cibles={i: niv}, episode_id=i, suivis=set())
        else:
            finales[u['cle']] = u
    return finales, series, ecartes


def suivis(son, e, series, unites, t=None, ecrire=True):
    """Versions de repli : fichier arrive (id note), remplace (fin du suivi), import rate (l'episode redevient cible). Ajoute les unites de suivi."""
    t = t or maintenant()
    gardes = choix()
    par_serie = {}
    for k, v in e['episodes'].items():
        if (v.get('pris') or {}).get('date'):
            par_serie.setdefault(v['sid'], []).append(k)
    for sid, cles in par_serie.items():
        try:
            eps = {x['id']: x for x in son('GET', '/episode?seriesId=%d' % sid)}
        except Exception:
            continue
        for k in cles:
            v, ep = e['episodes'][k], eps.get(int(k))
            p = v['pris']
            if ep is None:
                del e['episodes'][k]; continue
            if garde(gardes, sid, v['s'], v['e']):
                log('%s S%02dE%02d : « garder mon choix » coche : fin du suivi' % (v['serie'], v['s'], v['e']), ecrire)
                del e['episodes'][k]; continue
            if p.get('groupe') != 'repli':
                if ep.get('hasFile') or heures(p['date'], t) > 48:
                    del e['episodes'][k]                  # prise conforme au profil : rien a suivre
                continue
            if ep.get('hasFile'):
                if not p.get('fichier_id'):
                    p['fichier_id'] = ep['episodeFileId']
                    log('%s S%02dE%02d : version de repli arrivee (fichier %s), suivie pour une meilleure version'
                        % (v['serie'], v['s'], v['e'], ep['episodeFileId']), ecrire)
                elif ep['episodeFileId'] != p['fichier_id'] or v.get('remplacee'):
                    log('%s S%02dE%02d : version de repli remplacee : fin du suivi' % (v['serie'], v['s'], v['e']), ecrire)
                    del e['episodes'][k]; continue
                s = series.get(sid)
                if s is None or not s.get('monitored'):
                    continue
                anime = s.get('seriesType') == 'anime'
                cle = '%d:%d:%d' % (sid, v['s'], v['e']) if anime else '%d:%d' % (sid, v['s'])
                u = unites.get(cle) or unites.setdefault(cle, {'cle': cle, 'sid': sid, 'saison': v['s'], 'anime': anime, 'cibles': {}, 'suivis': set(),
                                                                'episode_id': int(k) if anime else None, 'en_file': set()})
                u['suivis'].add(int(k))
                u['suivi_depuis'] = max(u.get('suivi_depuis') or '', p.get('date') or '')
            elif not p.get('fichier_id') and heures(p['date'], t) >= ATTENTE_IMPORT_H:
                log('%s S%02dE%02d : la version de repli n\'est pas arrivee (%s) : l\'episode redevient recherche'
                    % (v['serie'], v['s'], v['e'], p.get('release', '')[:70]), ecrire)
                v.setdefault('tentees', []).append(p.get('hash') or p.get('release'))
                v['pris'] = {}


def due(u, e, t):
    """La recherche de cette unite est-elle due ? -> (oui, motif)."""
    st = e['unites'].get(u['cle']) or {}
    der = st.get('derniere_recherche')
    if u['cibles']:
        niv = max(u['cibles'].values())
        ecart = INTERVALLE_ANIME_H if u['anime'] else INTERVALLE_H.get(niv, 12)
        if not der or heures(der, t) >= ecart:
            return True, 'cible'
    ref = max(der or '', u.get('suivi_depuis') or '')
    if u['suivis'] and (not ref or heures(ref, t) >= (SUIVI_ANIME_H if u['anime'] else SUIVI_H)):
        return True, 'suivi'
    return False, ''


# ---------------------------------------------------------------- recherche et prise
def envoyer(son, rad, r, simuler):
    ok, g = QUOTA(rad, son, r['indexer'])
    if not ok:
        log('  quota de prises atteint sur %s (%s/h) : nouvel essai au prochain passage' % (r['indexer'].split(' ')[0], g), not simuler)
        return None
    titre_pn = '%s S%02d' % (r.get('seriesTitle') or '', int(r.get('seasonNumber') or 0))
    okc, rc = Q.plafond_autoriser('repli-series', 'saison', r.get('size', 0), titre=titre_pn)   # socle-suite-20261224 (constat 6) : plafond commun de la nuit
    if not okc:
        log('  %s : nouvel essai au prochain passage' % rc, not simuler)
        return None
    if simuler:
        return True
    try:
        son('POST', '/release', r)
        Q.plafond_noter('repli-series', 'saison', r.get('size', 0), titre_pn)
        return True
    except urllib.error.HTTPError as ex:
        if LIMITE_PROWLARR(ex):
            log('  limite de prises Prowlarr : nouvel essai au prochain passage')
            return None
        log('  refus a l\'envoi (HTTP %s) : %s' % (ex.code, r['title'][:90]))
        return False


def traiter_unite(son, rad, u, s, e, simuler, t=None):
    """Recherche + choix + envoi pour une unite. -> 'fait' | 'quota' | 'echec'."""
    t = t or maintenant()
    st = e['unites'].setdefault(u['cle'], {'serie': s['title']})
    if u.get('episode_id'):
        chemin = '/release?episodeId=%d' % u['episode_id']
    else:
        chemin = '/release?seriesId=%d&seasonNumber=%d' % (u['sid'], u['saison'])
    PAUSE()
    try:
        rel = son('GET', chemin, delai=600) or []
    except Exception as ex:
        log('%s : recherche impossible (%s)' % (u['cle'], type(ex).__name__), not simuler)
        return 'echec'
    st['derniere_recherche'] = iso(t)
    e['series'].setdefault(str(u['sid']), {}).setdefault('recherches', []).append(iso(t))
    e['jour'].append(iso(t))
    eps = {x['id']: x for x in son('GET', '/episode?seriesId=%d' % u['sid'])}
    gardes = choix()
    for x in eps.values():                     # « garder mon choix » : episode traite comme present, jamais couvert par une prise
        if garde(gardes, u['sid'], x['seasonNumber'], x['episodeNumber']):
            x['hasFile'] = True
            u['cibles'].pop(x['id'], None)
            u['suivis'].discard(x['id'])
    tentees = set(st.get('tentees') or [])
    for i in list(u['cibles']) + list(u['suivis']):
        tentees |= set((e['episodes'].get(str(i)) or {}).get('tentees') or [])
    connus = hashs_connus()
    motifs, bons = {}, []
    utiles = set(u['cibles']) | set(u['suivis'])
    for r in rel:
        c = evaluer(s, r, eps, u['cibles'], u['suivis'])
        if DETAIL:
            print('    %-5s %-6s %-13s %5.1f Go %-16s score %6s %s  %s' % (c['groupe'] or 'NON', r.get('indexer', '?').split(' ')[0][:6],
                  r['quality']['quality']['name'], r.get('size', 0) / 1e9, '/'.join(l['name'] for l in r.get('languages') or [])[:16],
                  r.get('customFormatScore'), r['title'][:70], c['motif']))
        if not c['ok']:
            motifs[c['motif']] = motifs.get(c['motif'], 0) + 1
            continue
        if c['groupe'] == 'repli' and u['suivis'] and not u['cibles']:
            continue
        c['rel'], c['_utiles'] = r, utiles
        bons.append(c)
    profil = sorted([c for c in bons if c['groupe'] in ('profil', 'suivi')], key=cle_tri, reverse=True)
    repli = sorted([c for c in bons if c['groupe'] == 'repli'], key=cle_tri, reverse=True)
    restants = set(u['cibles']) | set(u['suivis'])
    pris, prises, aveugles, notes = set(), [], 0, {'hors cache': 0, 'cache inconnu (pas d\'infohash)': 0, 'deja tentee': 0}
    def a_hash(c):
        return bool(c['rel'].get('infoHash') or connus.get(c['rel']['title']))
    # ordre : profil (infohash connu, cache verifie) > repli (cache verifie) > profil sans infohash (1 essai « a l'aveugle » :
    # Decypharr refuse une release hors cache, hors-cache.py la met en liste noire ; jamais pour le repli ni le suivi)
    for groupe, liste in (('profil', [c for c in profil if a_hash(c)]), ('repli', repli), ('profil', [c for c in profil if not a_hash(c)])):
        for c in liste:
            r = c['rel']
            couv = set(c['couverts'])
            if not (couv & restants) or (couv & pris) or (couv & set(u.get('en_file') or ())):
                continue
            if c['groupe'] == 'suivi' and not couv <= (set(u['suivis']) | set(u['cibles'])):
                continue
            h = (r.get('infoHash') or connus.get(r['title']) or '').lower()
            if (h and h in tentees) or r['title'] in tentees:
                notes['deja tentee'] += 1; continue
            if not h and (groupe == 'repli' or c['groupe'] == 'suivi'):
                notes['cache inconnu (pas d\'infohash)'] += 1; continue      # repli et suivi : jamais sans infohash verifie
            cache = CACHE(h) if h else None
            if cache is False:
                notes['hors cache'] += 1; tentees.add(h); continue
            if groupe == 'repli' and cache is not True:
                notes['cache inconnu (pas d\'infohash)'] += 1; continue
            if not h:
                if aveugles >= MAX_AVEUGLES_UNITE:
                    notes['cache inconnu (pas d\'infohash)'] += 1; continue
                aveugles += 1
            if len(prises) >= MAX_PRISES_UNITE:
                break
            fait = envoyer(son, rad, r, simuler)
            if fait is None:
                st['tentees'] = sorted(tentees)[-200:]
                return 'quota'
            tentees.add(h or r['title'])
            for i in couv:
                v = e['episodes'].get(str(i))
                if v is not None and not simuler:
                    v['tentees'] = (v.get('tentees') or [])[-30:] + [h or r['title']]
            if not fait:
                continue
            prises.append((groupe, c))
            pris |= couv
            restants -= couv
            q = r['quality']['quality']['name']
            langues = '/'.join(l['name'] for l in r.get('languages') or [])
            motif = 'profil' if groupe == 'profil' else 'repli niveau %d (%s)' % (c['niveau'], motif_rejet(r))
            log('%s%s %s : PRISE %s [%s, %.1f Go, %s, score %s, %s] -> %s' % ('[simulation] ' if simuler else '', s['title'], libelle_eps(eps, couv),
                r['title'][:90], q, r.get('size', 0) / 1e9, langues, r.get('customFormatScore'), r['indexer'].split(' ')[0], motif), not simuler)
            if simuler:
                continue
            for i in couv:
                v = e['episodes'].get(str(i))
                if v is None:
                    ep = eps.get(i) or {}
                    v = e['episodes'][str(i)] = {'serie': s['title'], 'sid': s['id'], 's': ep.get('seasonNumber'), 'e': ep.get('episodeNumber'),
                                                 'diffusion': (ep.get('airDateUtc') or '')[:19] + 'Z', 'premier_vu': iso(t)}
                if c['groupe'] == 'suivi' and i in u['suivis']:
                    v['remplacee'] = iso(t)               # version conforme envoyee : fin du suivi apres l'import
                    continue
                v['pris'] = {'date': iso(t), 'release': r['title'], 'groupe': 'repli' if groupe == 'repli' else 'profil', 'niveau': c['niveau'],
                             'qualite': q, 'langues': langues, 'hash': h, 'pack': len(couv) > 1, 'indexeur': r['indexer'].split(' ')[0]}
            if not restants:
                break
        if not restants:
            break
    st['tentees'] = sorted(x for x in tentees if x)[-200:]
    st['resultats'] = len(rel)
    st['motifs'] = dict(sorted(motifs.items(), key=lambda kv: -kv[1]))
    st['notes'] = {k: v for k, v in notes.items() if v}
    st['prises'] = len(prises)
    if prises:
        st.pop('raison', None)
        repl = [c for g, c in prises if g == 'repli']
        if repl and not simuler:
            couv = set().union(*[set(c['couverts']) for c in repl])
            age = max([heures(max(e['episodes'][str(i)]['diffusion'], e['episodes'][str(i)]['premier_vu']), t)
                       for i in couv if str(i) in e['episodes']] or [0])
            detail = ' ; '.join('%s %s %s (%s, %.1f Go)' % (c['rel']['quality']['quality']['name'], '/'.join(l['name'] for l in c['rel'].get('languages') or []) or '?',
                                c['rel'].get('releaseGroup') or '?', motif_rejet(c['rel']), c['rel'].get('size', 0) / 1e9) for c in repl[:3])
            NOTIFIER('%s %s : version de repli' % (s['title'], libelle_eps(eps, couv)),
                     'Aucune version conforme au profil en cache depuis %d h. Prise : %s. Une meilleure version remplacera celle-ci '
                     'automatiquement dès qu\'elle sera disponible.' % (int(age), detail), s)
        return 'fait'
    principaux = ', '.join('%s %d' % (k, v) for k, v in list(st['motifs'].items())[:4])
    extra = ', '.join('%s %d' % (k, v) for k, v in st['notes'].items())
    st['raison'] = ('%d resultat(s) ; ecartes : %s%s' % (len(rel), principaux or '-', (' ; ' + extra) if extra else '')) if rel else 'aucun resultat chez les indexeurs'
    niv = max(u['cibles'].values()) if u['cibles'] else -1
    log('%s%s %s : niveau %d, %s' % ('[simulation] ' if simuler else '', s['title'], libelle_eps(eps, set(u['cibles']) | set(u['suivis'])),
        niv, st['raison']), not simuler)
    return 'fait'


def passe(simuler, filtre=None, forcer=None, t=None):
    son, rad = apis()
    return passe_avec(son, rad, simuler, filtre, forcer, t)


def passe_avec(son, rad, simuler, filtre=None, forcer=None, t=None):
    t = t or maintenant()
    e = lire_etat()
    e['jour'] = [x for x in e['jour'] if heures(x, t) < 24]
    for v in e['series'].values():
        v['recherches'] = [x for x in v.get('recherches') or [] if heures(x, t) < 24]
    unites, series, ecartes = cibles(son, e, filtre, forcer, t, not simuler)
    suivis(son, e, series, unites, t, not simuler)
    for k in [k for k in e['unites'] if k not in unites and heures(e['unites'][k].get('derniere_recherche'), t) > 7 * 24]:
        del e['unites'][k]
    ordre = sorted(unites.values(), key=lambda u: ((e['unites'].get(u['cle']) or {}).get('derniere_recherche') or '',
                                                   -max(list(u['cibles'].values()) or [-1])))
    faites, animes = 0, 0
    for u in ordre:
        s = series[u['sid']]
        oui, pourquoi = (True, 'force') if filtre else due(u, e, t)
        if not oui:
            continue
        if faites >= MAX_RECHERCHES_PASSE:
            break
        if u['anime'] and animes >= MAX_ANIME_PASSE:
            continue
        if not filtre and (len(e['series'].get(str(u['sid']), {}).get('recherches') or []) >= MAX_SERIE_24H or len(e['jour']) >= MAX_JOUR):
            continue
        cout = COUT['anime'] if u['anime'] else (COUT['episode'] if u.get('episode_id') else COUT['saison'])
        # anime-20261223 : cout reel (titres alternatifs ; saison d'anime = une recherche par episode), jamais moins que l'estimation d'avant
        nb_eps = next((x.get('statistics', {}).get('totalEpisodeCount') for x in s.get('seasons', []) if x.get('seasonNumber') == u['saison']), None) or len(u['cibles']) or 1
        cout = max(cout, Q.cout_recherche_sonarr(dict(s, seriesType='anime') if u['anime'] else s, nb_eps, u['saison'], episode=bool(u.get('episode_id'))))
        ok, detail = BUDGET(cout, fond=True)
        if not ok:
            log('budget des indexeurs atteint (%s) : suite au prochain passage' % detail, not simuler)
            break
        if INDISPONIBLES(son):
            log('indexeurs suspendus par Sonarr : suite au prochain passage', not simuler)
            break
        if rss_coupe_partout():
            log('RSS des deux indexeurs prives coupe par le quota : suite au prochain passage', not simuler)
            break
        faites += 1
        animes += 1 if u['anime'] else 0
        if traiter_unite(son, rad, u, s, e, simuler, t) == 'quota':
            break
    if not simuler:
        ecrire_etat(e)
    return e, unites, ecartes


# ---------------------------------------------------------------- affichage
def lister(filtre=None):
    son, _ = apis()
    e = lire_etat()
    t = maintenant()
    unites, series, ecartes = cibles(son, e, filtre, None, t, False)
    suivis(son, e, series, unites, t, False)
    print('%d saison(s)/episode(s) a chercher :' % len(unites))
    for u in sorted(unites.values(), key=lambda u: u['cle']):
        s = series[u['sid']]
        st = e['unites'].get(u['cle']) or {}
        oui, pourquoi = due(u, e, t)
        print('  %-10s %-32s %s cibles %-3d niveau %s suivis %d  %s  derniere recherche %s %s' % (
            u['cle'], s['title'][:32], 'anime ' if u['anime'] else '', len(u['cibles']), max(list(u['cibles'].values()) or [-1]),
            len(u['suivis']), ('DUE (' + pourquoi + ')') if oui else 'attente', (st.get('derniere_recherche') or '-')[:16], st.get('raison', '')[:90]))
    par = {}
    for s, ep, motif in ecartes:
        par.setdefault((s['title'], ep['seasonNumber'], motif), []).append(ep['episodeNumber'])
    print('%d episode(s) manquant(s) laisse(s) a un autre traitement ou hors perimetre :' % len(ecartes))
    for (titre, sa, motif), l in sorted(par.items()):
        print('  %-32s S%02d %2d ep. : %s' % (titre[:32], sa, len(l), motif))
    return 0


def afficher_etat():
    e = lire_etat()
    suiv = [(k, v) for k, v in e['episodes'].items() if (v.get('pris') or {}).get('groupe') == 'repli']
    print('%d version(s) de repli suivie(s) :' % len(suiv))
    for k, v in sorted(suiv, key=lambda kv: (kv[1]['serie'], kv[1]['s'], kv[1]['e'])):
        p = v['pris']
        print('  %-30s S%02dE%02d depuis %s niveau %s %s %s%s' % (v['serie'][:30], v['s'], v['e'], p['date'][:16], p.get('niveau'), p.get('qualite'),
              p.get('release', '')[:60], '  (fichier %s)' % p['fichier_id'] if p.get('fichier_id') else '  (import attendu)'))
    print('%d saison(s)/episode(s) cherche(s) :' % len(e['unites']))
    for k, v in sorted(e['unites'].items()):
        print('  %-10s %-30s derniere recherche %s : %s' % (k, v.get('serie', '')[:30], (v.get('derniere_recherche') or '-')[:16],
              v.get('raison') or ('%s prise(s)' % v.get('prises', 0))))
    print('recherches des dernieres 24 h : %d / %d' % (len([x for x in e['jour'] if heures(x) < 24]), MAX_JOUR))


def filtre_de(spec):
    """« ID », « ID:S » ou « ID:S:E » (identifiants Sonarr, liste separee par des virgules)."""
    voulus = []
    for x in spec.split(','):
        p = [int(y) for y in x.split(':') if y.strip()]
        if p:
            voulus.append(p)

    def f(ep):
        for p in voulus:
            if ep['seriesId'] == p[0] and (len(p) < 2 or ep['seasonNumber'] == p[1]) and (len(p) < 3 or ep['episodeNumber'] == p[2]):
                return True
        return False
    return f


def main(a=None):
    a = sys.argv[1:] if a is None else a
    if not a or a[0] not in ('--simuler', '--appliquer', '--etat', '--retour', '--liste'):
        print('modes : --simuler [--series ID[:S[:E]] [--niveau N]] [--detail] | --appliquer [idem] | --liste | --etat | --retour')
        return 2
    if a[0] == '--etat':
        afficher_etat(); return 0
    if a[0] == '--retour':
        subprocess.run(['systemctl', 'disable', '--now', 'media-repli-series.timer'], check=False)
        log('retour arriere : minuterie media-repli-series arretee (aucun fichier supprime ; les versions prises restent, '
            'Sonarr les remplacera par une meilleure). Etat conserve : %s' % ETAT)
        return 0
    global DETAIL
    DETAIL = '--detail' in a
    filtre = filtre_de(a[a.index('--series') + 1]) if '--series' in a else None
    if a[0] == '--liste':
        return lister(filtre)
    forcer = int(a[a.index('--niveau') + 1]) if ('--niveau' in a and filtre) else None
    os.makedirs(DONNEES, exist_ok=True)
    verrou = open(VERROU, 'w')                     # meme verrou qu'ameliorer.py et repli-demandes.py
    try:
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('un autre traitement est en cours'); return 0
    passe(a[0] == '--simuler', filtre, forcer)
    return 0


if __name__ == '__main__':
    sys.exit(main())
