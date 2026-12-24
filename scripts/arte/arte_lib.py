#!/usr/bin/env python3
"""arte_lib.py (chantier arte-20261224) : fonctions communes de la rubrique « Documentaires ARTE ».

Sources : uniquement ce qu'un navigateur reçoit SANS connexion sur arte.tv (API publique du site, emac v4 ; configuration du lecteur,
player v2 ; images du CDN). Aucun compte, aucune clé, aucun jeton, aucun cookie, aucune information sur le foyer dans les requêtes
(en-tête de navigateur générique). Cadence douce : une requête toutes les PAUSE_API secondes au plus, arrêt au premier refus répété.
Format des fichiers écrits : plan/ARTE-20261224.md § 6.
"""
import datetime, json, os, re, subprocess, sys, time, unicodedata, urllib.error, urllib.request

MARQUEUR = 'arte-20261224'
PILE = os.environ.get('ARTE_PILE', '/srv/media-stack')
DONNEES = os.environ.get('ARTE_DONNEES', PILE + '/config/demandes/data/arte')     # lu par la page (monté /data/arte dans media-demandes)
CONFIG = os.environ.get('ARTE_CONFIG', PILE + '/config/arte')                    # file, réglages, goûts, cache (interne)
BIBLIO = os.environ.get('ARTE_BIBLIO', '/srv/media/library/documentaires-arte')
TRAVAIL = os.environ.get('ARTE_TRAVAIL', '/srv/media/library/.arte-travail')
SAUVE = os.environ.get('ARTE_SAUVE', '/var/lib/autre-service/sauvegardes/' + MARQUEUR)
UID, GID = 985, 966                     # utilisateur « media » de la pile (la page tourne sous 985:966)

UA = 'Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0'
EMAC = 'https://api-cdn.arte.tv/api/emac/v4/fr/web'
PLAYER = 'https://api.arte.tv/api/player/v2/config/fr'
PAUSE_API = float(os.environ.get('ARTE_PAUSE', '3'))
PAUSE_IMAGE = float(os.environ.get('ARTE_PAUSE_IMAGE', '1'))
GENRE_DOCUMENTAIRE = 1                  # genre.id des « Documentaires et reportages » dans l'API du site

THEMES = ('histoire', 'sciences', 'nature', 'societe', 'geopolitique', 'arts')
THEMES_LIBELLES = {'histoire': 'Histoire', 'sciences': 'Sciences', 'nature': 'Nature et évasion', 'societe': 'Société',
                   'geopolitique': 'Géopolitique', 'arts': 'Arts et culture'}

REGLAGES_DEFAUT = {
    '_aide': "Réglages de la rubrique Documentaires ARTE (arte-20261224). Modifiable à la main ; relu à chaque passage. Voir plan/ARTE-20261224.md.",
    'plafond_go': 150,                  # place maximale du dossier documentaires-arte
    'marge_libre_go': None,             # None = échelle commune du WD : seuils_espace.pool_arret_go("qualite") (ARTE est « facultatif »,
                                        # 800 Go au 24/12, config/seuils-espace.json) ; un nombre ici force une autre marge (essais)
    'debit_max': '2M',                  # limite de débit de yt-dlp (octets/s ; 2M = 16 Mb/s)
    'plages': ['00:30-07:30', '13:00-16:30'],   # heures creuses où la file avance
    'codec_prefere': 'hevc',            # hevc (ARTE le classe devant : SCORE 5.2 contre 5.1, même débit) ou avc
    'seulement_telechargeable_app': True,   # ne prendre que les programmes qu'ARTE laisse télécharger dans son appli (offlineAvailability)
    'duree_min_s': 900,                 # le catalogue ignore les vidéos de moins de 15 min (extraits, bonus)
    'auto': {'actif': False, 'jour': 'sam', 'n': 2, 'profil': 'parent'},   # COUPÉ par défaut
    'menage': {'actif': False, 'vus_depuis_jours': 60, 'fin_droits': False,  # proposition seulement : rien n'est supprimé
               'retention': 'mixte'},   # arte-mixte-20261224 : « aime » ou « Ma liste » = gardé ; le reste PROPOSÉ au ménage à la fin des droits
    # arte-mixte-20261224 : source mixte (site ARTE ou indexeur de Prowlarr, la meilleure version MESURÉE, en français)
    'mixte': {'actif': True, 'ecart_duree': 0.03, 'sondes_max': 2},
    # rayon « Introuvables sur ARTE » : recherches par titre demandées sur la page ; prises au plus 2 par nuit ; auto COUPÉ
    'introuvables': {'prises_nuit': 2, 'recherches_nuit': 4, 'auto': False, 'go_max': 60},
    'profils_exclus': ['enfants'],
    'details_max_jour': 40, 'images_max_jour': 40, 'pages_max_zone': 5,
}


# ------------------------------------------------------------------------------------------------ outils
def maintenant():
    return datetime.datetime.now(datetime.timezone.utc)


def iso(d=None):
    return (d or maintenant()).astimezone().isoformat(timespec='seconds')


def lire_date(s):
    if not s:
        return None
    try:
        return datetime.datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except ValueError:
        return None


def lire_json(chemin, defaut=None):
    try:
        with open(chemin, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def ecrire_json(chemin, obj, proprio=True):
    """Écriture atomique (.tmp puis renommage), lisible par la page (0644, 985:966)."""
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write('\n')
    os.chmod(tmp, 0o644)
    if proprio and os.geteuid() == 0:
        try:
            os.chown(tmp, UID, GID)
        except OSError:
            pass
    os.replace(tmp, chemin)


def reglages():
    r = json.loads(json.dumps(REGLAGES_DEFAUT))
    lu = lire_json(CONFIG + '/reglages.json', {}) or {}
    for k, v in lu.items():
        if isinstance(v, dict) and isinstance(r.get(k), dict):
            r[k].update(v)
        else:
            r[k] = v
    return r


def journal(texte, appliquer=True):
    ligne = '%s %s' % (time.strftime('%Y-%m-%d %H:%M:%S'), texte)
    print(ligne, flush=True)
    if appliquer:
        try:
            os.makedirs(CONFIG, exist_ok=True)
            with open(CONFIG + '/journal.log', 'a', encoding='utf-8') as f:
                f.write(ligne + '\n')
        except OSError:
            pass


def proprio_media(chemin):
    if os.geteuid() == 0:
        try:
            os.chown(chemin, UID, GID)
        except OSError:
            pass


# ------------------------------------------------------------------------------------------------ réseau (doux, anonyme)
class Refus(Exception):
    pass


class Client:
    """Client HTTP minimal : en-tête de navigateur générique, aucune donnée du foyer, pause entre deux requêtes, compteur.
    hors_ligne : dossier de réponses figées (tests) ; la clé est l'URL rendue en nom de fichier (voir nom_fige)."""

    def __init__(self, hors_ligne=None, pause=PAUSE_API, pause_image=PAUSE_IMAGE, max_requetes=200):
        self.hors_ligne, self.pause, self.pause_image, self.max = hors_ligne, pause, pause_image, max_requetes
        self.n, self.dernier, self.echecs = 0, 0.0, 0

    @staticmethod
    def nom_fige(url):
        return re.sub(r'[^A-Za-z0-9._-]+', '_', url.split('://', 1)[-1]).strip('_')[:200]

    def _attendre(self, image):
        p = self.pause_image if image else self.pause
        d = self.dernier + p - time.monotonic()
        if d > 0:
            time.sleep(d)
        self.dernier = time.monotonic()

    def brut(self, url, image=False):
        if self.hors_ligne:
            f = os.path.join(self.hors_ligne, self.nom_fige(url))
            if not os.path.exists(f):
                raise Refus('absent du catalogue figé : ' + url)
            self.n += 1
            return open(f, 'rb').read()
        if self.n >= self.max:
            raise Refus('plafond de %d requêtes atteint pour ce passage' % self.max)
        for essai in range(3):
            self._attendre(image)
            self.n += 1
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'image/*' if image else 'application/json',
                                                       'Accept-Language': 'fr-FR,fr;q=0.9'})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    self.echecs = 0
                    b = r.read()
                if os.environ.get('ARTE_FIGER'):            # capture d'un catalogue figé pour les tests hors ligne
                    os.makedirs(os.environ['ARTE_FIGER'], exist_ok=True)
                    with open(os.path.join(os.environ['ARTE_FIGER'], self.nom_fige(url)), 'wb') as f:
                        f.write(b)
                return b
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and essai < 2:
                    time.sleep(30 * (essai + 1))
                    continue
                self.echecs += 1
                raise Refus('HTTP %d : %s' % (e.code, url))
            except (urllib.error.URLError, OSError) as e:
                if essai < 2:
                    time.sleep(15)
                    continue
                self.echecs += 1
                raise Refus('%s : %s' % (type(e).__name__, url))
        raise Refus('échec : ' + url)

    def json(self, url):
        return json.loads(self.brut(url).decode('utf-8'))


# ------------------------------------------------------------------------------------------------ thèmes
MOTS = {
    'geopolitique': r"g[ée]opolit|guerre en|conflit|ukrain|russie|poutine|chine|iran|isra[ëe]l|gaza|palestin|otan|diplomat|"
                    r"dictat|[ée]lection|frontière|terroris|espion|arm[ée]e |nucl[ée]aire militaire|empire am[ée]ricain|pouvoir",
    'histoire': r"histoire|si[èe]cle|antiquit|moyen[- ][âa]ge|empire|guerre mondiale|1914|1939|1945|napol[ée]on|pharaon|romain|"
                r"r[ée]volution|roi |reine |civilisation|arch[ée]olog|m[ée]di[ée]val|nazi|colonial",
    'sciences': r"scien|cerveau|espace|univers|cosmos|plan[èe]te|physique|chimie|math|g[ée]n[ée]tique|m[ée]decin|sant[ée]|"
                r"intelligence artificielle|\bIA\b|technolog|climat|astronom|biolog|virus|quantique|recherche",
    'nature': r"animal|animaux|faune|flore|for[êe]t|oc[ée]an|mer |montagne|volcan|sauvage|nature|oiseau|baleine|requin|insecte|"
              r"jungle|d[ée]sert|r[ée]cif|parc national|voyage|paysage|[îi]le",
    'arts': r"peintre|peinture|artiste|\bart\b|mus[ée]e|musique|musicien|cin[ée]ma|cin[ée]aste|[ée]crivain|litt[ée]ratur|"
            r"architect|photograph|danse|op[ée]ra|th[ée][âa]tre|sculpt|po[èe]te|rock|jazz|mode |chanteu|chanson|\bpop\b|"
            r"concert|album|compositeur|rappeu|\bstar\b|acteur|actrice|ic[ôo]ne|romanci",
    'societe': r"soci[ée]t|travail|famille|jeunes|ville|[ée]cole|justice|pauvret|migr|femmes|religion|consomm|alimentation|"
               r"agricult|logement|banlieue|sport",
}
# Zones (rangées) du site -> thème ; clé = (page, début du titre de zone en minuscules) ; page seule = thème par défaut de la page.
ZONES = {
    ('DOR', 'histoire'): 'histoire', ('DOR', 'sciences'): 'sciences', ('DOR', 'animaux'): 'nature', ('DOR', 'la planète'): 'nature',
    ('DOR', 'évasion'): 'nature', ('DOR', 'société'): 'societe', ('DOR', 'regards sur le monde'): 'geopolitique',
    ('DOR', 'culture'): 'arts', ('DOR', 'les grands portraits'): 'arts', ('DOR', "les documentaires d'auteur"): 'arts',
    ('SCI', 'la planète'): 'nature', ('SCI', 'santé'): 'sciences',
    ('DEC', 'vies d'): 'societe', ('DEC', 'à table'): 'societe', ('DEC', 'voyage en cuisine'): 'societe',
    ('ACT', ''): 'geopolitique',
}
PAGES = {'DOR': None, 'HIS': 'histoire', 'SCI': 'sciences', 'DEC': 'nature', 'CPO': 'arts', 'ACT': 'geopolitique'}


def theme_de_zone(page, zone_titre):
    t = (zone_titre or '').strip().lower()
    for (p, debut), th in ZONES.items():
        if p == page and debut and t.startswith(debut):
            return th
    if (page, '') in ZONES:
        return ZONES[(page, '')]
    return PAGES.get(page)


def themes_par_mots(texte):
    t = ' ' + (texte or '').lower() + ' '
    res = []
    for th, motif in MOTS.items():
        n = len(re.findall(motif, t))
        if n:
            res.append((n, th))
    return [th for n, th in sorted(res, key=lambda x: -x[0])]


# ------------------------------------------------------------------------------------------------ fiches (teaser du site -> entrée)
def image_taille(url, taille):
    return url.replace('__SIZE__', taille) if url else None


def langues_de(audio_versions):
    codes = [a.get('code') for a in (audio_versions or []) if a.get('code')]
    return {'connues': bool(codes), 'codes': codes, 'vf': 'VF' in codes, 'vo': 'VO' in codes, 'vostf': 'ST' in codes,
            'stm': 'STM' in codes, 'ad': 'AD' in codes,
            'texte': ' · '.join(x for x, ok in (('VF', 'VF' in codes), ('VO', 'VO' in codes), ('VOSTF', 'ST' in codes),
                                                ('sous-titres sourds et malentendants', 'STM' in codes)) if ok)}


def entree_de_teaser(it, page, zone_titre, vu_le):
    """Teaser de l'API du site -> entrée du catalogue (None si ce n'est pas un documentaire complet)."""
    if (it.get('genre') or {}).get('id') != GENRE_DOCUMENTAIRE:
        return None
    kind = (it.get('kind') or {}).get('code')
    pid = it.get('programId') or ''
    if kind not in ('SHOW', 'TV_SERIES') or not pid:
        return None
    dispo = it.get('availability') or {}
    if kind == 'SHOW' and not dispo.get('hasVideoStreams'):
        return None
    ep = it.get('episodeInfo') or None
    serie = pid.startswith('RC-') or kind == 'TV_SERIES'
    texte = ' '.join(filter(None, (it.get('title'), it.get('subtitle'), it.get('shortDescription'), it.get('teaserText'))))
    th_zone = theme_de_zone(page, zone_titre)
    themes = ([th_zone] if th_zone else []) + [t for t in themes_par_mots(texte) if t != th_zone]
    img = (it.get('mainImage') or {}).get('url')
    e = {
        'id': pid,
        'type': 'serie' if serie else ('episode' if ep else 'unitaire'),
        'titre': (it.get('title') or '').strip(),
        'sous_titre': (it.get('subtitle') or '').strip() or None,
        'resume': re.sub(r'<[^>]+>', '', it.get('shortDescription') or it.get('teaserText') or '').strip(),
        'accroche': (it.get('teaserText') or '').strip() or None,
        'duree_s': it.get('duration'),
        'duree_texte': it.get('durationLabel'),
        'theme': themes[0] if themes else 'societe',
        'themes': themes[:3] or ['societe'],
        'image': image_taille(img, '400x225'),
        'image_grande': image_taille(img, '1920x1080'),
        'url': it.get('url'),
        'debut': dispo.get('start'),
        'fin': dispo.get('end'),
        'langues': langues_de(it.get('audioVersions')),
        'telechargeable_app': it.get('offlineAvailability'),       # True / False / None (inconnu dans cette liste)
        'geoblocage': (it.get('geoblocking') or {}).get('code'),
        'age': it.get('ageRating') or 0,
        'vu_le': vu_le,
        'zones': [f'{page}:{zone_titre}'],
    }
    if ep:
        e['episode'] = {'saison': ep.get('season'), 'numero': ep.get('episode') or ep.get('absoluteEpisode'),
                        'total': ep.get('totalEpisodes')}
    return e


def details_de_programme(page_programme):
    """Page « programme » de l'API du site -> {annee, pays, realisation, serie {id, titre}, resume_long, fin_publication}."""
    for z in page_programme.get('zones') or []:
        for it in (z.get('content') or {}).get('data') or []:
            if it.get('type') != 'program':
                continue
            cred = {c.get('code'): c.get('values') or [] for c in it.get('credits') or []}
            annee = None
            for v in cred.get('PRODUCTION_YEAR') or []:
                if re.fullmatch(r'\d{4}', str(v)):
                    annee = int(v)
            parents = [p for p in it.get('parentCollections') or [] if p.get('programId')]
            serie = None
            for p in parents:      # une vraie série (TV_SERIES / COLLECTION) passe devant un magazine
                if serie is None or p.get('kind') in ('TV_SERIES', 'COLLECTION'):
                    serie = {'id': p.get('programId'), 'titre': (p.get('title') or '').strip(), 'nature': p.get('kind')}
            return {'annee': annee or (int(it['firstBroadcastDate'][:4]) if it.get('firstBroadcastDate') else None),
                    'annee_source': 'production' if annee else 'premiere-diffusion',
                    'pays': ', '.join(cred.get('COUNTRY') or []) or None,
                    'realisation': ', '.join(cred.get('REA') or []) or None,
                    'serie': serie,
                    'resume_long': re.sub(r'<[^>]+>', '', it.get('fullDescription') or it.get('shortDescription') or '').strip() or None,
                    'telechargeable_app': it.get('offlineAvailability'),
                    'fin_publication': it.get('publishEnd')}
    return None


# ------------------------------------------------------------------------------------------------ noms de fichiers (Kodi)
def propre(nom, maxi=110):
    nom = unicodedata.normalize('NFC', nom or '').replace('’', "'")
    nom = re.sub(r'[\\/:*?"<>|]+', ' - ', nom)
    nom = re.sub(r'[\x00-\x1f]', '', nom)
    nom = re.sub(r'\s+', ' ', nom)
    nom = re.sub(r'(?:\s*-\s*){2,}', ' - ', nom).strip(' .-')
    return (nom[:maxi].rstrip(' .-')) or 'Sans titre'


def A_MEME(a, b):
    n = lambda x: re.sub(r'\W+', '', unicodedata.normalize('NFKD', x or '').lower())
    return n(a) == n(b)


def titre_episode(e):
    """Titre d'épisode lisible : sans le « (1/7) » final ; le sous-titre quand le titre n'est que le nom de la série ; « Épisode n » sinon."""
    serie = (e.get('serie') or {}).get('titre')
    t = re.sub(r'\s*\(\d+\s*/\s*\d+\)\s*$', '', e.get('titre') or '').strip()
    if serie and A_MEME(t, serie):
        n = (e.get('episode') or {}).get('numero')
        return e.get('sous_titre') or ('Épisode %d' % n if n else t)
    return t or e.get('titre')


def chemins_kodi(e):
    """Chemins relatifs à BIBLIO : (dossier, base du nom de fichier, nature 'film'|'episode'). Documentaire unitaire :
    Films/Titre (Année)/Titre (Année).mkv ; épisode : Séries/Série/Saison 01/Série - S01E04 - Titre.mkv."""
    annee = e.get('annee')
    serie = (e.get('serie') or {}).get('titre')
    ep = e.get('episode') or {}
    if e.get('type') == 'episode' and serie:
        s = int(ep.get('saison') or 1)
        n = int(ep.get('numero') or 0)
        nom_serie = propre(serie)
        titre = propre(titre_episode(e), 80)          # ARTE met souvent la série en titre et l'épisode en sous-titre
        base = f'{nom_serie} - S{s:02d}E{n:02d}' + (f' - {titre}' if titre and titre != nom_serie else '')
        return f'Séries/{nom_serie}/Saison {s:02d}', base, 'episode'
    t = propre(e.get('titre'))
    base = f'{t} ({annee})' if annee else t
    return f'Films/{base}', base, 'film'


# ------------------------------------------------------------------------------------------------ fiches Kodi (.nfo)
def _x(s):
    return (str(s or '')).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def nfo_film(e, duree_s):
    th = THEMES_LIBELLES.get(e.get('theme'), '')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<movie>\n'
            f'  <title>{_x(e.get("titre"))}</title>\n'
            + (f'  <tagline>{_x(e.get("sous_titre"))}</tagline>\n' if e.get('sous_titre') else '')
            + f'  <plot>{_x(e.get("resume_long") or e.get("resume"))}</plot>\n'
            + (f'  <year>{e["annee"]}</year>\n  <premiered>{e["annee"]}-01-01</premiered>\n' if e.get('annee') else '')
            + f'  <runtime>{round((duree_s or e.get("duree_s") or 0) / 60)}</runtime>\n'
            '  <genre>Documentaire</genre>\n' + (f'  <genre>{_x(th)}</genre>\n' if th else '')
            + '  <studio>ARTE</studio>\n  <tag>Documentaires ARTE</tag>\n'
            + (f'  <country>{_x(e.get("pays"))}</country>\n' if e.get('pays') else '')
            + (f'  <director>{_x(e.get("realisation"))}</director>\n' if e.get('realisation') else '')
            + f'  <uniqueid type="arte" default="true">{_x(e.get("id"))}</uniqueid>\n'
            '  <thumb aspect="poster">poster.jpg</thumb>\n  <fanart><thumb>fanart.jpg</thumb></fanart>\n'
            '</movie>\n')


def nfo_serie(serie_titre, serie_id, resume, annee):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<tvshow>\n'
            f'  <title>{_x(serie_titre)}</title>\n  <plot>{_x(resume)}</plot>\n'
            + (f'  <year>{annee}</year>\n' if annee else '')
            + '  <genre>Documentaire</genre>\n  <studio>ARTE</studio>\n  <tag>Documentaires ARTE</tag>\n'
            f'  <uniqueid type="arte" default="true">{_x(serie_id)}</uniqueid>\n'
            '  <thumb aspect="poster">poster.jpg</thumb>\n  <fanart><thumb>fanart.jpg</thumb></fanart>\n</tvshow>\n')


def nfo_episode(e, duree_s):
    ep = e.get('episode') or {}
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<episodedetails>\n'
            f'  <title>{_x(titre_episode(e))}</title>\n  <showtitle>{_x((e.get("serie") or {}).get("titre"))}</showtitle>\n'
            f'  <season>{int(ep.get("saison") or 1)}</season>\n  <episode>{int(ep.get("numero") or 0)}</episode>\n'
            f'  <plot>{_x(e.get("resume_long") or e.get("resume"))}</plot>\n'
            f'  <runtime>{round((duree_s or e.get("duree_s") or 0) / 60)}</runtime>\n'
            + (f'  <aired>{e["annee"]}-01-01</aired>\n' if e.get('annee') else '')
            + '  <studio>ARTE</studio>\n'
            + (f'  <director>{_x(e.get("realisation"))}</director>\n' if e.get('realisation') else '')
            + f'  <uniqueid type="arte" default="true">{_x(e.get("id"))}</uniqueid>\n</episodedetails>\n')


# ------------------------------------------------------------------------------------------------ sous-titres WebVTT -> SRT (texte seulement)
def vtt_vers_srt(texte):
    """Conversion de texte (aucune image, aucun son touché) : horodatages 00:00:01.000 -> 00:00:01,000, balises retirées."""
    blocs, cue = [], []
    for ligne in texte.replace('\r', '').split('\n') + ['']:
        if ligne.strip() == '':
            if cue:
                blocs.append(cue)
            cue = []
            continue
        cue.append(ligne)
    sortie, n = [], 0
    for b in blocs:
        idx = next((i for i, l in enumerate(b) if '-->' in l), None)
        if idx is None:
            continue
        m = re.match(r'\s*((?:\d+:)?\d{2}:\d{2}[.,]\d{3})\s*-->\s*((?:\d+:)?\d{2}:\d{2}[.,]\d{3})', b[idx])
        if not m:
            continue

        def h(t):
            t = t.replace('.', ',')
            return t if t.count(':') == 2 else '00:' + t
        lignes = [re.sub(r'<[^>]+>', '', l).strip() for l in b[idx + 1:]]
        lignes = [l.replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>').replace('&nbsp;', ' ') for l in lignes if l]
        if not lignes:
            continue
        n += 1
        sortie.append(f'{n}\n{h(m.group(1))} --> {h(m.group(2))}\n' + '\n'.join(lignes) + '\n')
    return '\n'.join(sortie), n


# ------------------------------------------------------------------------------------------------ gardes (mêmes règles que media-dv-cm)
CONTENEURS_LECTURE = ('media-samba', 'media-stream', 'media-mobile-flux')
SEUIL_LECTURE_OCTETS_S = 300_000
UNITES_TRANSFERT = ('deplacement-wd-20261224', 'media-rapatriement', 'media-integrite', 'media-remplacements-langue',
                    'media-sauvegarde', 'media-trident-hebdo', 'media-qualite-inventaire', 'media-config-restauration',
                    'media-restauration-essai')
DISQUES_ETAT = '/var/lib/media-disques'


def garde_disques():
    """Pool (disque WD) : sous systemd la garde complète passe en ExecCondition ; ici : quarantaine, incident, montage, témoin lisible."""
    if os.environ.get('ARTE_SANS_GARDES') == '1':
        return None
    if not os.environ.get('INVOCATION_ID'):
        r = subprocess.run([sys.executable, '-I', PILE + '/scripts/disques-veille.py', '--garde', 'pool'],
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            return 'garde des disques (pool) : ' + (r.stdout.strip().replace('<5>', '')[:160] or 'refusée')
        return None
    etat = lire_json(DISQUES_ETAT + '/etat.json', {}) or {}
    if os.path.exists(DISQUES_ETAT + '/quarantaine-pool'):
        return 'garde des disques (pool) : quarantaine'
    if (etat.get('pool') or {}).get('etat') == 'incident':
        return 'garde des disques (pool) : incident en cours'
    try:
        if not os.path.ismount('/srv/media/library') or not os.listdir('/srv/media/library/movies'):
            return 'garde des disques (pool) : non monté ou vide'
    except OSError as e:
        return 'garde des disques (pool) : illisible (%s)' % type(e).__name__
    return None


def octets_sortants(pid):
    tot = 0
    with open(f'/proc/{pid}/net/dev') as f:
        for ligne in f.readlines()[2:]:
            nom, _, v = ligne.partition(':')
            if nom.strip() != 'lo':
                tot += int(v.split()[8])
    return tot


def pid_conteneur(c):
    return subprocess.run(['docker', 'inspect', '-f', '{{.State.Pid}}', c], capture_output=True, text=True, timeout=20).stdout.strip()


def lecture_en_cours(conteneurs=CONTENEURS_LECTURE, intervalle=4.0, lire=octets_sortants, pid_de=pid_conteneur):
    if os.environ.get('ARTE_SANS_GARDES') == '1':
        return None
    pids = {}
    for c in conteneurs:
        try:
            p = int(pid_de(c) or 0)
            if p > 0:
                pids[c] = (p, lire(p))
        except (ValueError, OSError, subprocess.SubprocessError):
            continue
    if not pids:
        return None
    time.sleep(intervalle)
    for c, (p, avant) in pids.items():
        try:
            debit = (lire(p) - avant) / intervalle
        except OSError:
            continue
        if debit > SEUIL_LECTURE_OCTETS_S:
            return f'lecture en cours ({c} : {debit / 1e6:.1f} Mo/s)'
    return None


def transfert_en_cours(unites=UNITES_TRANSFERT, actif=None):
    if os.environ.get('ARTE_SANS_GARDES') == '1':
        return None
    actif = actif or (lambda u: subprocess.run(['systemctl', 'is-active', '--quiet', u], timeout=20).returncode == 0)
    for u in unites:
        if actif(u):
            return f'transfert en cours ({u})'
    return None


def dans_plages(plages, quand=None):
    quand = quand or datetime.datetime.now()
    m = quand.hour * 60 + quand.minute
    for p in plages or []:
        try:
            a, b = p.split('-')
            ma = int(a[:2]) * 60 + int(a[3:5])
            mb = int(b[:2]) * 60 + int(b[3:5])
        except (ValueError, IndexError):
            continue
        if (ma <= m < mb) if ma <= mb else (m >= ma or m < mb):
            return True
    return False


def taille_dossier(chemin):
    tot = 0
    for racine, _, fichiers in os.walk(chemin):
        for f in fichiers:
            try:
                tot += os.lstat(os.path.join(racine, f)).st_size
            except OSError:
                pass
    return tot


def marge_go(regl):
    """Place libre minimale du WD (Go) : réglage explicite, sinon l'arrêt « facultatif » de l'échelle commune ; 800 si illisible."""
    if regl.get('marge_libre_go') is not None:
        return float(regl['marge_libre_go'])
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # scripts/ (seuils_espace.py)
        import seuils_espace
        return float(seuils_espace.pool_arret_go('qualite'))
    except Exception:
        return 800.0


def libre_octets(chemin):
    try:
        s = os.statvfs(chemin)
        return s.f_bavail * s.f_frsize
    except OSError:
        return None
