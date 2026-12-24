#!/usr/bin/env python3
"""Bibliotheque commune « meilleure qualite automatique » (14/12/2026).

Lecture reelle du Dolby Vision (ffprobe + dovi_tool dans un conteneur sans reseau), hierarchie de qualite
adaptee a l'AM6B+ (DV P7 FEL > MEL > P8 ...), classement des releases, API Radarr/Sonarr, limites de grabs,
etat SQLite (config/qualite/etat.db), ntfy. Aucun secret n'est ecrit dans les journaux.
Lancer avec : python3 -I (jamais depuis un dossier contenant du code non fiable).
"""
import base64, datetime, json, os, re, sqlite3, subprocess, sys, time, urllib.parse, urllib.request

RACINE = '/srv/media-stack'
DONNEES = RACINE + '/config/qualite'
DB = DONNEES + '/etat.db'
FILE_RADARR = RACINE + '/config/radarr/qualite-file'      # vu par Radarr sous /config/qualite-file
DOVI_TOOL = RACINE + '/outils/bin/dovi_tool'
IMAGE_SONDE = 'media-dovi:1'                              # alias local de media-trailers:actuel (ffmpeg/ffprobe, Alpine)
PUID, PGID = '985', '966'

def maintenant():
    return datetime.datetime.now()

def horodatage():
    return maintenant().strftime('%Y-%m-%d %H:%M:%S')

def log(msg, f=None):
    ligne = f'{horodatage()} {msg}'
    print(ligne, flush=True)
    if f:
        with open(f, 'a') as h:
            h.write(ligne + '\n')

# ---------------------------------------------------------------- secrets et API
_ENV = {}
def env(cle):
    if not _ENV:
        for fic in ('apps.env', 'media.env'):
            try:
                for l in open(f'{RACINE}/secrets/{fic}'):
                    if '=' in l and not l.lstrip().startswith('#'):
                        k, v = l.rstrip('\n').split('=', 1)
                        _ENV.setdefault(k, v.strip().strip('"'))
            except FileNotFoundError:
                pass
    return _ENV.get(cle, '')

class Arr:
    def __init__(self, service):
        self.base = {'radarr': 'http://127.0.0.1:7878/api/v3', 'sonarr': 'http://127.0.0.1:8989/api/v3'}[service]
        self.cle = env(service.upper() + '_API_KEY')
    def __call__(self, methode, chemin, corps=None, delai=300):
        req = urllib.request.Request(self.base + chemin, method=methode,
            data=None if corps is None else json.dumps(corps).encode(),
            headers={'X-Api-Key': self.cle, 'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=delai) as r:
            brut = r.read()
        return json.loads(brut) if brut else None

def ntfy(titre, message, priorite=3, tags='movie_camera', **options):
    """Notification ntfy : passe par lib_commun.ntfy (émoji par catégorie, priorités, affiche, bouton « Ouvrir », anti-rafale ; 22/12/2026).
    options : categorie=, affiche=, fiche=('movie'|'tv', tmdbId), ouvrir=, regrouper=. Jamais d'exception."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        import lib_commun as lc
        urgent = options.pop('urgent', False)          # bilan-matin-20261223 : heures calmes -> sujet media-nuit (repris par le bilan du matin)
        if 'topic' not in options:
            try:
                import nuit_calme
                options['topic'] = nuit_calme.sujet(urgent)
            except Exception:
                pass
        return lc.ntfy(titre, message, priorite, [t for t in str(tags or '').split(',') if t], **options)
    except Exception as e:
        print('ntfy: echec', type(e).__name__)
        return False

def options_titre(objet, genre='movie'):
    """Options ntfy (fiche PWA + affiche) d'après un film Radarr (genre 'movie') ou une série Sonarr ('tv') déjà lu(e). {} si inconnu."""
    try:
        o = {}
        if objet.get('tmdbId'):
            o['fiche'] = (genre, objet['tmdbId'])
        img = next((i.get('remoteUrl') for i in objet.get('images', []) if i.get('coverType') == 'poster' and i.get('remoteUrl')), '')
        if img:
            o['affiche'] = img
        return o
    except Exception:
        return {}

def options_film_id(film_id):
    """Idem à partir de l'identifiant Radarr (un appel API ; {} si indisponible)."""
    try:
        return options_titre(Arr('radarr')('GET', f'/movie/{int(film_id)}') or {})
    except Exception:
        return {}

# ---------------------------------------------------------------- etat SQLite
def base():
    os.makedirs(DONNEES, exist_ok=True)
    c = sqlite3.connect(DB, timeout=60)
    c.row_factory = sqlite3.Row
    c.executescript('''
    CREATE TABLE IF NOT EXISTS sonde(fichier_id INTEGER, film_id INTEGER, chemin TEXT, taille INTEGER, dv TEXT, hdr TEXT, hauteur INTEGER,
        codec TEXT, erreur TEXT, date TEXT, PRIMARY KEY(fichier_id, taille));
    CREATE TABLE IF NOT EXISTS audit(film_id INTEGER PRIMARY KEY, derniere_recherche TEXT, rang_actuel REAL, meilleur TEXT, verdict TEXT);
    CREATE TABLE IF NOT EXISTS remplacements(id INTEGER PRIMARY KEY AUTOINCREMENT, film_id INTEGER, titre TEXT, date TEXT, statut TEXT,
        ancien_fichier_id INTEGER, ancien_chemin TEXT, ancien_rang REAL, ancien_langues TEXT, ancien_dv TEXT,
        release TEXT, release_rang REAL, attendu_dv TEXT, profil_avant INTEGER, monitored_avant INTEGER, profil_pose INTEGER,
        indexeur TEXT, nouveau_fichier_id INTEGER, nouveau_dv TEXT, detail TEXT, fin TEXT);
    CREATE TABLE IF NOT EXISTS tentatives(film_id INTEGER, release TEXT, date TEXT, resultat TEXT);
    ''')
    return c

# ---------------------------------------------------------------- sonde Dolby Vision reelle
HOTE_VERS_CONTENEUR = (('/srv/media/trident/Films', '/data/trident/films'), ('/srv/media/library', '/data/library'), ('/srv/media/debrid', '/mnt/debrid'))
def _docker_sonde(commande, chemin, delai):
    base_cmd = ['docker', 'run', '--rm', '--network', 'none', '--user', f'{PUID}:{PGID}', '--cap-drop', 'ALL',
        '--security-opt', 'no-new-privileges', '--read-only', '--tmpfs', '/tmp:size=64m', '--memory', '768m', '--cpus', '1',
        '--cpu-shares', '64', '--blkio-weight', '10',
        '-v', f'{DOVI_TOOL}:/usr/local/bin/dovi_tool:ro',
        '-v', '/srv/media/library:/data/library:ro,rslave', '-v', '/srv/media/debrid:/mnt/debrid:ro,rslave',
        '-v', '/srv/media/trident/Films:/data/trident/films:ro', '--entrypoint', 'sh', IMAGE_SONDE, '-c']
    return subprocess.run(base_cmd + [commande, 'sh', chemin], capture_output=True, text=True, timeout=delai)

SCRIPT_SONDE = r'''
F="$1"
ffprobe -v error -select_streams v:0 -show_streams -of json "$F" > /tmp/p.json 2>/tmp/p.err || { echo "ERREUR lecture"; head -c 200 /tmp/p.err; exit 0; }
cat /tmp/p.json
echo "=====RPU"
for SS in 300 60 0; do
  rm -f /tmp/rpu.bin
  ffmpeg -v error -ss $SS -i "$F" -map 0:v:0 -c:v copy -bsf:v hevc_mp4toannexb -frames:v 120 -f hevc - 2>/dev/null | dovi_tool extract-rpu -i - -o /tmp/rpu.bin >/dev/null 2>&1
  [ -s /tmp/rpu.bin ] && break
done
[ -s /tmp/rpu.bin ] && dovi_tool info -i /tmp/rpu.bin --summary 2>&1 | head -12
'''

def sonde_fichier(chemin_conteneur, avec_rpu=True):
    """Retourne {dv: 'aucun'|'5'|'7-FEL'|'7-MEL'|'7-?'|'8'|'autre:N', hdr, hauteur, codec, erreur}.
    ffprobe lit l'enregistrement de configuration DV (profil) ; dovi_tool n'est utilise que pour separer FEL/MEL (profil 7)."""
    res = {'dv': '?', 'hdr': '?', 'hauteur': 0, 'codec': '', 'erreur': None}
    try:
        p = _docker_sonde(SCRIPT_SONDE if avec_rpu else SCRIPT_SONDE.split('echo "=====RPU"')[0], chemin_conteneur, 240)
    except subprocess.TimeoutExpired:
        res['erreur'] = 'delai'; return res
    sortie = p.stdout
    if sortie.startswith('ERREUR') or not sortie.strip():
        res['erreur'] = (sortie.strip() or p.stderr.strip())[:200] or 'sortie vide'; return res
    entete, _, resume = sortie.partition('=====RPU')
    try:
        s = json.loads(entete)['streams'][0]
    except Exception:
        res['erreur'] = 'ffprobe illisible'; return res
    res['codec'] = s.get('codec_name', ''); res['hauteur'] = int(s.get('height') or 0)
    ct = s.get('color_transfer', '')
    res['hdr'] = 'HDR10' if ct == 'smpte2084' else ('HLG' if ct == 'arib-std-b67' else 'SDR')
    dv = [x for x in (s.get('side_data_list') or []) if 'dv_profile' in x]
    if not dv:
        res['dv'] = 'aucun'; return res
    prof = int(dv[0]['dv_profile'])
    if prof != 7:
        res['dv'] = str(prof) if prof in (5, 8) else f'autre:{prof}'; return res
    m = re.search(r'Profile:\s*7\s*\((FEL|MEL)\)', resume)
    res['dv'] = '7-' + m.group(1) if m else '7-?'
    return res

# 19/12/2026 (V3-04, B2-14) : pistes audio REELLES d'un fichier, lues par ffprobe (meme conteneur sans reseau, lecture seule)
SCRIPT_AUDIO = r'''ffprobe -v error -select_streams a -show_entries stream=index,codec_name:stream_tags -of json "$1" 2>/dev/null || echo ERREUR'''

def pistes_audio_reelles(chemin_conteneur):
    """Codes de langue des pistes audio (hors commentaire / audiodescription) : liste triee, ou None si illisible."""
    try:
        p = _docker_sonde(SCRIPT_AUDIO, chemin_conteneur, 120)
        flux = json.loads(p.stdout).get('streams') or []
    except Exception:
        return None
    out = set()
    for x in flux:
        tags = {k.lower(): v for k, v in (x.get('tags') or {}).items()}     # MKV : « LANGUAGE » en majuscules selon le muxeur
        titre = (tags.get('title') or '').lower()
        if 'comment' in titre or 'audiodesc' in titre or 'description' in titre:
            continue
        out.add(norm_langue(tags.get('language')))
    return sorted(out)

def vf_seule_etrangere(film, langues):
    """True si le titre n'est PAS d'origine francaise et que ses pistes connues sont toutes francaises (B2-14).
    Pistes 'und' ignorees ; aucune piste connue -> False (langue inconnue, signalee a part)."""
    orig = code_langue((film.get('originalLanguage') or {}).get('name'))
    connues = {l for l in langues if l not in ('und', 'unk', '')}
    return bool(orig) and orig != 'fre' and connues == {'fre'}

def vers_conteneur(chemin):
    """Chemin vu par Radarr (/data/...) : identique dans le conteneur de sonde (memes montages)."""
    return chemin

# ---------------------------------------------------------------- hierarchie de qualite (AM6B+)
# tier : plus grand = meilleur. 2160p : remux DV P7 FEL > MEL > P8 / HDR10 > WEB DV > Bluray encode ; puis 1080p.
def tier_fichier(hauteur, qualite, dv, hdr):
    """qualite = nom Radarr (Remux-2160p, Bluray-1080p, WEBDL-2160p...). dv = '7-FEL'|'7-MEL'|'7-?'|'8'|'5'|'aucun'|'autre:N'|'?' ; hdr = 'HDR10'|'HLG'|'SDR'."""
    q = (qualite or '').lower()
    remux, web, blu = 'remux' in q, ('web' in q), q.startswith('bluray')
    dvp = dv if dv else 'aucun'
    if hauteur >= 2000 or '2160' in q:
        if remux:
            if dvp == '7-FEL': return 100.0
            if dvp == '7-?': return 92.0           # qualite-preuve-20261223 : P7 non precise d'un disque = FEL ou MEL, jamais moins que MEL (avant 88 < MEL 90)
            if dvp == '7-MEL': return 90.0
            if dvp == '8': return 80.0
            if dvp.startswith('autre') or dvp == '?': return 78.0
            if dvp == '5': return 72.0             # qualite-preuve-20261223 : P5 (lu par la box) > HDR10, comme dans Radarr (avant 62 < HDR10 70)
            return 70.0 if hdr in ('HDR10', 'HLG') else 65.0
        # qualite-preuve-20261223 : encodes 2160p (Blu-ray, WEB-DL, WEBRip) : l'IMAGE d'abord, puis la source (encode Blu-ray > WEB-DL > WEBRip).
        # Avant : un encode Blu-ray DV (52) passait derriere un WEB DV P5 (58) ; WEB-DL et WEBRip etaient egaux.
        src = 1.0 if blu else (0.5 if 'webrip' not in q else 0.0)
        if dvp == '5': return 56.0 + src
        if dvp not in ('aucun',): return 60.0 + src
        return (48.0 if hdr in ('HDR10', 'HLG') else 42.0) + src
    if hauteur >= 1000 or '1080' in q:
        return 40.0 if remux else (30.0 if blu else 25.0)
    if hauteur >= 700 or '720' in q:
        return 15.0
    return 5.0 if (hauteur or q not in ('', 'unknown')) else 0.0

def rang_audio(codecs):
    """Meilleur rang audio parmi des libelles de codec (Radarr) : TrueHD Atmos 6 > DTS:X 5 > TrueHD 4 > DTS-HD MA 3 > DD+ Atmos 2 > reste 1."""
    meilleur = 0
    for c in codecs:
        t = (c or '').lower()
        if 'truehd' in t and 'atmos' in t: r = 6
        elif re.search(r'dts[ .:_-]?x\b', t): r = 5
        elif 'truehd' in t: r = 4
        elif 'dts-hd ma' in t or 'dts hd ma' in t or 'dts-hd' in t and 'hra' not in t: r = 3
        elif re.search(r'\b(l?pcm|flac)\b', t): r = 3          # qualite-preuve-20261223 : sans perte (avant : compte avec le reste, 1)
        elif ('eac3' in t or 'dd+' in t or 'e-ac-3' in t or 'ddp' in t) and 'atmos' in t: r = 2
        elif t: r = 1
        else: r = 0
        meilleur = max(meilleur, r)
    return meilleur

RX_DV = re.compile(r'\b(dv|dovi|dolby[ ._]?v(ision)?)\b', re.I)
RX_FEL = re.compile(r'\b(FEL|dual[ ._-]?layer|full[ ._-]?enhancement)\b', re.I)
RX_MEL = re.compile(r'\b(MEL|minimal[ ._-]?enhancement)\b', re.I)
RX_P7 = re.compile(r'\b(p|profile)[ ._-]?7(\.[0-9])?\b', re.I)
RX_P8 = re.compile(r'\b(p|profile)[ ._-]?8(\.[0-9])?\b', re.I)
RX_P5 = re.compile(r'\b(p|profile)[ ._-]?5(\.[0-9])?\b', re.I)
RX_HYB = re.compile(r'\bhybrid(\b|\d)', re.I)
RX_HDR = re.compile(r'\b(HDR(10)?|HDR10(\+|P(lus)?)|HLG)\b', re.I)

def dv_annonce(titre):
    """Profil DV annonce par le NOM de release : '7-FEL' '7-MEL' '7-?' '8' '5' 'dv?' (DV sans profil) 'aucun'."""
    if not RX_DV.search(titre):
        return '7-FEL' if (RX_FEL.search(titre) and RX_P7.search(titre)) else 'aucun'
    if RX_FEL.search(titre): return '7-FEL'
    if RX_MEL.search(titre): return '7-MEL'
    if RX_P7.search(titre): return '7-?'
    if re.search(r'\bFraMeSToR\b', titre, re.I) and not RX_HYB.search(titre): return '7-?'
    if RX_P8.search(titre) or RX_HYB.search(titre): return '8'
    if RX_P5.search(titre): return '5'
    return 'dv?'

def tier_release(r):
    """r = ressource release de Radarr. dv 'dv?' (profil non precise) : traite comme P8 pour un remux, comme DV pour le reste."""
    titre = r['title']; q = r['quality']['quality']['name']
    dv = dv_annonce(titre)
    hdr = 'HDR10' if RX_HDR.search(titre) or 'hdr' in titre.lower() else 'SDR'
    haut = r['quality']['quality'].get('resolution', 0)
    if dv == 'dv?':
        dv = '8'
        if 'web' in q.lower() and not RX_HDR.search(titre):
            dv = '5'          # DV WEB sans HDR dans le nom = profil 5
        elif 'remux' in q.lower() and not RX_HYB.search(titre) and not re.search(r'(\bcustom\b|-(HYPERION|TMNL)\b)', titre, re.I):
            dv = '7-?'        # qualite-preuve-20261223 : remux « DV » du disque, ni Hybrid ni Custom : P7 (FEL ou MEL) dans 9 cas sur 11 lus le 23/12 ;
                              # les 2 autres : TMNL et HYPERION (Inception lu P8 : DV ajoute) -> P8
    return tier_fichier(haut, q, dv, hdr), dv

def rang_audio_release(titre):
    t = titre.replace('.', ' ').replace('_', ' ')
    return rang_audio([t])

# ---------------------------------------------------------------- langues
LANG_CODES = {'english': 'eng', 'french': 'fre', 'japanese': 'jpn', 'spanish': 'spa', 'german': 'ger', 'italian': 'ita', 'korean': 'kor',
              'chinese': 'chi', 'portuguese': 'por', 'russian': 'rus', 'polish': 'pol', 'dutch': 'dut', 'czech': 'cze', 'romanian': 'rum'}
# 19/12/2026 (V3-04, B2-18) : codes mediaInfo normalises (Radarr/ffprobe donnent aussi « fra », « french », « deu », « sp »...).
# Sans cela « fra » n'etait pas reconnu comme francais par les regles de langue. « qaa » (VO en diffusion FR) = langue originale.
ALIAS_LANGUE = {}
for _code, _alias in {'fre': 'fr fra french vff vfq', 'eng': 'en english', 'spa': 'es sp esp spanish', 'ger': 'de deu german',
                      'ita': 'it italian', 'jpn': 'ja jp japanese', 'kor': 'ko korean', 'chi': 'zh zho cmn chinese mandarin',
                      'dut': 'nl nld dutch', 'por': 'pt portuguese', 'rus': 'ru russian', 'pol': 'pl polish', 'swe': 'sv swedish',
                      'dan': 'da danish', 'nor': 'no nob nno norwegian', 'fin': 'fi finnish', 'cze': 'cs ces czech', 'rum': 'ro ron romanian',
                      'hin': 'hi hindi', 'ara': 'ar arabic', 'tur': 'tr turkish', 'und': 'unk unknown'}.items():
    for _a in _alias.split():
        ALIAS_LANGUE[_a] = _code
def norm_langue(c):
    c = (c or '').strip().lower()
    return ALIAS_LANGUE.get(c, c) if c else 'und'
def codes_fichier(audio_languages):
    return {norm_langue(c) for c in (audio_languages or '').split('/') if c.strip()}
def code_langue(nom):
    return LANG_CODES.get((nom or '').lower(), (nom or '').lower()[:3])

def langues_candidat(r):
    """Langues audio (codes) que la release annonce : Radarr (MULTi = Original + Francais ; Unknown -> original)."""
    noms = [l['name'] for l in (r.get('languages') or [])]
    return {code_langue(n) for n in noms if n and n.lower() not in ('unknown', 'any', 'original')}, any(n.lower() in ('unknown', 'any', 'original') for n in noms)

def langue_ok(film, locales, r):
    """Regle : le candidat ne doit perdre aucune piste VF ou VO presente localement ; un film francais reste en VF ;
    dessin anime occidental -> MULTi ; anime japonais -> contient le japonais. Retourne (ok, raison)."""
    orig = code_langue((film.get('originalLanguage') or {}).get('name'))
    cand, inconnu = langues_candidat(r)
    titre = r['title']
    if inconnu or not cand:
        cand = cand | {orig}
    vostfr = bool(re.search(r'\b(VOSTFR|SUBFRENCH|SUBFORCED)\b', titre, re.I))
    multi = 'fre' in cand and len(cand) >= 2
    if orig == 'fre':
        # film francais : la VF est la VO ; jamais une VO etrangere seule
        if 'fre' not in cand or re.search(r'\bVOSTFR\b', titre, re.I):
            return False, 'film francais : VF absente'
    connues = {l for l in locales if l not in ('und', 'unk', '')}
    if not connues and orig != 'fre' and not multi and orig not in cand:
        return False, 'langues locales inconnues : MULTi ou VO exigee'
    if 'fre' in locales and 'fre' not in cand:
        return False, 'perd la piste francaise locale'
    if orig != 'fre' and orig in locales and orig not in cand:
        return False, 'perd la piste VO locale'
    genres = {g.lower() for g in film.get('genres', [])}
    if 'animation' in genres or 'anime' in genres:
        if orig == 'jpn':
            if 'jpn' not in cand: return False, 'anime : japonais absent'
        elif orig != 'fre':
            if not multi: return False, 'dessin anime : MULTi seulement'
    return True, ''

def conforme_langue(film, langues):
    """Le jeu de pistes audio `langues` (codes) respecte-t-il les regles de langue du titre ? (18/12/2026, gain de langue)
    film francais (ou langue originale inconnue) : toujours conforme ; anime japonais : japonais present ;
    dessin anime occidental : MULTi (VF + VO) ; prise de vues reelles : VO presente (ST FR par Bazarr).
    Pistes 'und' seules = langue inconnue = non conforme."""
    orig = code_langue((film.get('originalLanguage') or {}).get('name'))
    if not orig or orig == 'fre':
        return True
    connues = {orig if l == 'qaa' else l for l in langues if l not in ('und', 'unk', '')}
    genres = {g.lower() for g in film.get('genres', [])}
    if 'animation' in genres or 'anime' in genres:
        if orig == 'jpn':
            return 'jpn' in connues
        return orig in connues and 'fre' in connues
    return orig in connues

def gain_langue(film, locales, r):
    """True si la release r rend le titre conforme alors que le fichier actuel ne l'est pas, SANS perdre aucune piste locale.
    Langues EXPLICITES de Radarr seulement (pas de « Unknown = VO » ici) et VF exigee : une VOSTFR seule perdrait la VF locale."""
    if conforme_langue(film, locales):
        return False
    ok, _ = langue_ok(film, locales, r)
    if not ok:
        return False
    cand, _ = langues_candidat(r)
    connues = {l for l in locales if l not in ('und', 'unk', '')}
    if not connues <= cand or 'fre' not in cand:
        return False
    return conforme_langue(film, cand)

# ---------------------------------------------------------------- limites de grabs (9/h/indexeur AU TOTAL, pilote inclus)
def grabs_derniere_heure(radarr):
    h = radarr('GET', '/history?pageSize=200&sortKey=date&sortDirection=descending&eventType=1')
    lim = (datetime.datetime.utcnow() - datetime.timedelta(minutes=62)).strftime('%Y-%m-%dT%H:%M')
    c = {}
    for x in h['records']:
        if x['date'] > lim:
            n = x['data'].get('indexer', '?'); c[n] = c.get(n, 0) + 1
    return c

# ---------------------------------------------------------------- budget de REQUETES Prowlarr (18/12/2026, chantier indexeurs-debit-20261218)
# Limite Prowlarr (inchangee) : 300 requetes/h par indexeur prive (C411, TorrentLeech), RSS compris. Repartition :
#   RSS Radarr + Sonarr (~4/h) | taches de fond (ameliorer --anime, qualite-audit) : BUDGET_FOND = 150
#   reserve interactive (demandes de jmorin, tickets « meilleure qualite », streaming de secours, recherche manuelle) : >= 120 | marge 30
LIMITE_REQUETES = 300
BUDGET_FOND = 150
BUDGET_INTERACTIF = LIMITE_REQUETES - 30        # un ticket interactif ne pousse jamais un indexeur au-dela de 270/h
PROWLARR_DB = RACINE + '/config/prowlarr/prowlarr.db'
INDEXEURS_LIMITES = {1: 'TorrentLeech', 2: 'C411'}

def requetes_derniere_heure():
    """Requetes (recherches + RSS) de la derniere heure par indexeur prive, lues en LECTURE SEULE dans prowlarr.db.
    None si la base est illisible (l'appelant doit alors s'abstenir)."""
    try:
        con = sqlite3.connect(f'file:{PROWLARR_DB}?mode=ro', uri=True, timeout=10)
        try:
            lignes = con.execute("SELECT IndexerId, count(*) FROM History WHERE EventType IN (2, 3) "
                                 "AND Date > strftime('%Y-%m-%d %H:%M:%S', 'now', '-60 minutes') GROUP BY 1").fetchall()
        finally:
            con.close()
    except Exception:
        return None
    c = {n: 0 for n in INDEXEURS_LIMITES.values()}
    for idx, n in lignes:
        if idx in INDEXEURS_LIMITES: c[INDEXEURS_LIMITES[idx]] = n
    return c

# bilan-matin-20261223 : partage explicite. Le soir (17:00-23:00), heures des demandes de jmorin (pics de 159 a 300 req/h relevés les
# 18 et 22/12), les taches de fond s'arretent a 100 req/h : il reste au moins 170 req/h aux demandes avant le plafond interactif (270).
BUDGET_FOND_SOIR = 100
SOIREE = (17, 23)                                 # heures locales [debut, fin[

def plafond_fond(maintenant=None):
    h = (maintenant or datetime.datetime.now()).hour
    return BUDGET_FOND_SOIR if SOIREE[0] <= h < SOIREE[1] else BUDGET_FOND

def budget_requetes(cout=0, fond=True):
    """(ok, detail) : ok si chaque indexeur prive reste sous son plafond (fond 150/h, 100/h de 17:00 a 23:00 ; interactif 270/h) apres `cout` requetes de plus.
    anime-20261223 : les requetes RESERVEES par une recherche Sonarr encore en cours (reserver_requetes) comptent aussi."""
    c = requetes_derniere_heure()
    if c is None: return False, 'prowlarr.db illisible'
    plafond = plafond_fond() if fond else BUDGET_INTERACTIF
    pire = max(c.values() or [0])
    res = sum(int(r.get('cout', 0)) for r in reservations_actives())
    detail = f"{pire}+{cout}/{plafond} req/h ({', '.join(f'{k} {v}' for k, v in sorted(c.items()))})" + (f" ; {res} reservees (recherches en cours)" if res else '')
    return pire + res + cout <= plafond, detail

# ---------------------------------------------------------------- anime-20261223 : cout REEL d'une recherche Sonarr, reservations
# Mesure dans prowlarr.db (48 h, 22-23/12/2026) : Sonarr interroge chaque indexeur par identifiant PUIS par chaque titre (titre de la serie
# et titres alternatifs), TorrentLeech recevant souvent chaque titre deux fois. Saison d'une serie classique : 7 a 16 requetes sur le pire
# indexeur (Breaking Bad 11,6, Game of Thrones 16), alors que les appelants en declaraient 4. Serie de type « anime » : une recherche de SAISON
# devient une recherche PAR EPISODE (numero absolu + SxxEyy, pour chaque titre) : 10 requetes par episode et par indexeur pour Naruto Shippuden,
# ~17 pour L'Attaque des Titans ; Naruto Shippuden S02 (21 episodes) = ~215 requetes par indexeur le 23/12 (105 declarees). Et Sonarr
# POURSUIT la recherche apres l'abandon de l'appelant (delai depasse) : d'ou la reservation, liberee seulement quand la recherche a rendu.
RESERVATIONS = DONNEES + '/budget-reservations.json'
SECONDES_PAR_REQUETE = 5                          # Sonarr enchaine ~1 requete / 4 s par indexeur (mesure du 23/12)

def titres_recherche_sonarr(serie, saison=None):
    """Nombre de titres distincts que Sonarr envoie aux indexeurs (titre + titres alternatifs valables pour la saison)."""
    noms = {re.sub(r'[\W_]', '', (serie.get('title') or '').lower())}
    for a in serie.get('alternateTitles') or []:
        sn = a.get('sceneSeasonNumber'); sn = a.get('seasonNumber') if sn in (None, -1) else sn
        if saison is None or sn in (None, -1) or sn == saison:
            noms.add(re.sub(r'[\W_]', '', (a.get('title') or '').lower()))
    noms.discard('')
    return max(1, len(noms))

def cout_recherche_sonarr(serie, nb_episodes=1, saison=None, episode=False):
    """Requetes estimees sur le PIRE indexeur pour une recherche Sonarr (GET /release ou EpisodeSearch / SeasonSearch).
    Classique : 2 + 2 x titres (saison ou episode). Anime : episode 2 + 4 x titres ; saison = 1 + 2 x titres + episodes x (2 + 4 x titres)."""
    t = min(titres_recherche_sonarr(serie, saison), 12)
    if serie.get('seriesType') == 'anime':
        par_ep = 2 + 4 * t
        return par_ep if episode else 1 + 2 * t + max(1, int(nb_episodes or 1)) * par_ep
    return 2 + 2 * t

def reservations_actives(instant=None):
    t = instant or time.time()
    try:
        with open(RESERVATIONS) as h:
            return [r for r in json.load(h) if r.get('fin', 0) > t]
    except (OSError, ValueError, TypeError, AttributeError):
        return []

def _modifier_reservations(f):
    import fcntl
    try:
        with open(RESERVATIONS + '.verrou', 'a') as v:
            fcntl.flock(v, fcntl.LOCK_EX)
            liste = f(reservations_actives())
            tmp = RESERVATIONS + '.tmp'
            with open(tmp, 'w') as h:
                json.dump(liste, h)
            os.replace(tmp, RESERVATIONS)
        return True
    except OSError:
        return False                                 # service sans droit d'ecriture : le budget reste lu dans prowlarr.db seulement

def reserver_requetes(cout, motif='', duree=None):
    """Reserve `cout` requetes (par indexeur) le temps d'une recherche Sonarr/Radarr ; -> identifiant (None si impossible).
    Expire seule (cout x 5 s + 2 min) : couvre une recherche que Sonarr poursuit apres un delai depasse."""
    rid = '%d-%.3f' % (os.getpid(), time.time())
    fin = time.time() + (duree if duree else int(cout) * SECONDES_PAR_REQUETE + 120)
    return rid if _modifier_reservations(lambda l: l + [{'id': rid, 'cout': int(cout), 'fin': fin, 'motif': (motif or '')[:80]}]) else None

def liberer_requetes(rid):
    """La recherche a rendu : ses requetes sont dans prowlarr.db, la reservation tombe."""
    if rid:
        _modifier_reservations(lambda l: [r for r in l if r.get('id') != rid])

def pilote_actif():
    # Pilote de remplacement VF terminé le 15/12/2026 03:35 (archive : scripts/remplacement-vf/).
    # L'ancien test « pgrep -f 'scratchpad/pilote.py' » donnait des faux positifs (toute ligne de commande contenant
    # la chaîne : cat, tail, bash -c d'un agent). Revue du 18/12/2026 : toujours inactif. Copie d'avant :
    # sauvegardes/revue-20261218/automatisations/qualite_lib.py.avant
    return False

def profil_cible(film, release):
    """Profil Radarr selon la release choisie et le type de titre (voir recyclarr.yml)."""
    q = release['quality']['quality']['name']
    genres = {g.lower() for g in film.get('genres', [])}
    orig = code_langue((film.get('originalLanguage') or {}).get('name'))
    anim = 'animation' in genres or 'anime' in genres
    h2160 = '2160' in q
    if anim and orig == 'jpn':
        return 7 if q == 'Remux-2160p' else 12
    if anim and orig != 'fre':
        return 11 if h2160 else 8
    if q == 'Remux-2160p': return 7
    if h2160 or q == 'Remux-1080p': return 9
    return 8

# ---------------------------------------------------------------- etat reel d'un film (Radarr + sonde)
def classe_resolution(res, qualite=''):
    """'3840x1600' -> 2160 (la largeur compte : un film en 2,39:1 a une hauteur reduite).
    19/12/2026 (V3-04, B2-17) : la hauteur compte aussi (image 4:3 ou recadree : 2958x2160 -> 2160, 1688x1080 -> 1080, 960x720 -> 720)."""
    m = re.match(r'(\d+)x(\d+)', res or '')
    if m:
        l, h = int(m.group(1)), int(m.group(2))
        if l >= 3000 or h >= 2000: return 2160
        if l >= 1700 or h >= 1000: return 1080
        if l >= 1100 or h >= 700: return 720
        return 480
    q = qualite or ''
    return 2160 if '2160' in q else 1080 if '1080' in q else 720 if '720' in q else 480 if q not in ('', 'Unknown') else 0

# 19/12/2026 (V3-04, B2-17) : debit global au-dela duquel un fichier est un remux (etalonne sur la bibliotheque :
# Remux-1080p 20-41 Mbit/s contre Bluray-1080p median 10 et WEBDL-1080p <= 11 ; Remux-2160p p10 51, median 62).
SEUIL_REMUX = {1080: 20.0, 2160: 45.0}

def duree_s(run_time):
    """'1:33:48' -> 5628 ; '52:06' -> 3126 ; illisible -> 0."""
    t = 0
    try:
        for x in (run_time or '').split(':'):
            t = t * 60 + int(float(x))
    except ValueError:
        return 0
    return t

def debit_mbits(taille, run_time):
    d = duree_s(run_time)
    return (taille or 0) * 8 / d / 1e6 if d >= 1200 else 0.0

def qualite_effective(q, res, taille, run_time):
    """Qualite utilisee pour le RANG quand Radarr ne sait pas (« Unknown ») : remux si le debit le prouve, sinon on garde « Unknown »
    (tier_fichier se fonde alors sur la resolution reelle). Les qualites connues ne sont pas changees ici (voir arr-donnees-justes.py)."""
    if q == 'Unknown' and res in SEUIL_REMUX and debit_mbits(taille, run_time) >= SEUIL_REMUX[res]:
        return f'Remux-{res}p'
    return q

def qualite_corrigee(q, res, taille, run_time):
    """Nom de qualite Radarr coherent avec la resolution REELLE (mediaInfo), source d'origine conservee
    (WEB -> WEBDL, Bluray -> Bluray, Remux -> Remux, TV -> HDTV/SDTV), remux si le debit le prouve. None si rien a corriger
    (qualite deja coherente, « Unknown », resolution illisible)."""
    if not q or q == 'Unknown' or not res:
        return None
    if classe_resolution('', q) == res or (res == 480 and classe_resolution('', q) == 480):
        return None
    ql = q.lower()
    if res >= 1080 and (debit_mbits(taille, run_time) >= SEUIL_REMUX[res] or 'remux' in ql):
        return f'Remux-{res}p'
    if res == 480:
        return {'web': 'WEBDL-480p', 'blu': 'Bluray-480p', 'hdt': 'SDTV', 'sdt': 'SDTV', 'dvd': 'DVD'}.get(ql[:3], 'SDTV')
    if ql.startswith('bluray'):
        return f'Bluray-{res}p'
    if ql.startswith('hdtv') or ql.startswith('sdtv'):
        return f'HDTV-{res}p'
    if ql.startswith('webrip'):
        return f'WEBRip-{res}p'
    return f'WEBDL-{res}p'

def annonce_fichier(f):
    """Profil DV annonce par le nom (scene d'origine, sinon nom de fichier)."""
    return dv_annonce(f.get('sceneName') or '') if dv_annonce(f.get('sceneName') or '') != 'aucun' else dv_annonce(f.get('relativePath', ''))

def sonder_si_besoin(db, f, film_id, force=False):
    """Retourne la ligne de sonde (dict) d'un fichier DV de Radarr, en la calculant si absente. Les fichiers sans DV ne sont pas lus."""
    mi = f.get('mediaInfo') or {}
    dr = mi.get('videoDynamicRangeType', '') or ''
    if 'DV' not in dr:
        return None
    ligne = db.execute('SELECT * FROM sonde WHERE fichier_id=? AND taille=?', (f['id'], f['size'])).fetchone()
    if ligne and not force and not ligne['erreur']:
        return dict(ligne)
    r = sonde_fichier(vers_conteneur(f['path']))
    db.execute('INSERT OR REPLACE INTO sonde VALUES (?,?,?,?,?,?,?,?,?,?)', (f['id'], film_id, f['path'], f['size'], r['dv'], r['hdr'], r['hauteur'], r['codec'], r['erreur'], horodatage()))
    db.commit()
    return dict(fichier_id=f['id'], film_id=film_id, chemin=f['path'], taille=f['size'], dv=r['dv'], hdr=r['hdr'], hauteur=r['hauteur'], codec=r['codec'], erreur=r['erreur'])

def etat_film(db, film, sonder=True):
    """Qualite REELLE du fichier actuel : dict(tier, audio, dv, hdr, res, qualite, langues, taille...) ou None si pas de fichier."""
    f = film.get('movieFile')
    if not film.get('hasFile') or not f:
        return None
    mi = f.get('mediaInfo') or {}
    q = f['quality']['quality']['name']
    res = classe_resolution(mi.get('resolution'), q)
    q = qualite_effective(q, res, f.get('size'), mi.get('runTime'))   # 19/12/2026 (V3-04) : « Unknown » lu d'apres le debit reel
    dr = mi.get('videoDynamicRangeType', '') or ''
    hdr = 'HDR10' if ('HDR' in dr or 'DV' in dr and mi.get('videoDynamicRange') == 'HDR') else 'SDR'
    dv = 'aucun'; erreur = None
    if 'DV' in dr:
        s = sonder_si_besoin(db, f, film['id']) if sonder else None
        if s and not s['erreur']:
            dv = s['dv']; hdr = s['hdr'] if s['hdr'] != '?' else hdr
        else:
            dv = '?'; erreur = (s or {}).get('erreur')
    flux = mi.get('audioStreams') or []
    audio = rang_audio([a.get('codec', '') for a in flux if 'comment' not in (a.get('title', '').lower())]) if flux else rang_audio([mi.get('audioCodec', '')])
    return {'tier': tier_fichier(res, q, dv, hdr), 'audio': audio, 'dv': dv, 'hdr': hdr, 'res': res, 'qualite': q,
            'langues': codes_fichier(mi.get('audioLanguages')), 'taille': f['size'], 'fichier_id': f['id'], 'chemin': f['path'],
            'annonce': annonce_fichier(f), 'erreur': erreur, 'dr_radarr': dr}

def libelle_etat(e):
    if e is None: return 'sans fichier'
    dv = {'7-FEL': 'DV P7 FEL', '7-MEL': 'DV P7 MEL', '7-?': 'DV P7', '8': 'DV P8', '5': 'DV P5', 'aucun': '', '?': 'DV ?'}.get(e['dv'], 'DV ' + e['dv'])
    return f"{e['qualite']} {dv or e['hdr']} audio{e['audio']}".replace('  ', ' ')

# ---------------------------------------------------------------- etiquettes Radarr (dv-fel, dv-mel, dv-reel-p8, ...)
TAGS_DV = {'7-FEL': 'dv-fel', '7-MEL': 'dv-mel', '7-?': 'dv-p7-inconnu', '8': 'dv-reel-p8', '5': 'dv-reel-p5'}
TOUS_TAGS = list(TAGS_DV.values()) + ['dv-nom-trompeur', 'dv-absent']

def id_etiquette(radarr, label, cache={}):
    if not cache:
        for t in radarr('GET', '/tag'): cache[t['label']] = t['id']
    if label not in cache:
        cache[label] = radarr('POST', '/tag', {'label': label})['id']
    return cache[label]

def etiquettes_voulues(e):
    """Etiquettes d'un fichier selon son DV reel et le DV annonce par son nom."""
    voulues = set()
    if e['dv'] in TAGS_DV: voulues.add(TAGS_DV[e['dv']])
    ann = e['annonce']
    if 'DV' in (e.get('dr_radarr') or '') and e['dv'] not in ('?',):
        a_cmp = {'dv?': None, 'aucun': None}.get(ann, ann)
        if a_cmp and a_cmp in ('7-FEL', '7-MEL', '8', '5') and a_cmp != e['dv']:
            voulues.add('dv-nom-trompeur')
    elif ann in ('7-FEL', '7-MEL', '7-?', '8', '5', 'dv?'):
        voulues.update(['dv-absent', 'dv-nom-trompeur'])
    return voulues

def appliquer_etiquettes(radarr, film, voulues):
    """Ajoute/retire les etiquettes dv-* d'un film (sans toucher aux autres). Retourne True si modifie."""
    ids = {label: id_etiquette(radarr, label) for label in TOUS_TAGS}
    actuels = set(film.get('tags', []))
    cibles = {ids[l] for l in voulues}
    a_retirer = {ids[l] for l in TOUS_TAGS} - cibles
    nouveau = (actuels - a_retirer) | cibles
    if nouveau == actuels:
        return False
    radarr('PUT', '/movie/editor', {'movieIds': [film['id']], 'tags': sorted(nouveau), 'applyTags': 'replace'})
    return True

# ---------------------------------------------------------------- cache AllDebrid (l'API « instant » n'existe plus : ajout par hash puis suppression)
def _ad(chemin, donnees):
    req = urllib.request.Request('https://api.alldebrid.com/v4/' + chemin, method='POST', data=urllib.parse.urlencode(donnees).encode(),
                                 headers={'Authorization': 'Bearer ' + env('ALLDEBRID_API_KEY')})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)

def en_cache_alldebrid(info_hash):
    """True si le torrent est deja en cache chez AllDebrid (telechargement instantane), False sinon, None si indetermine.
    Ajoute le magnet par son HASH SEUL (aucune URL de tracker, donc aucun passkey), lit `ready`, puis le supprime aussitot."""
    if not info_hash or not env('ALLDEBRID_API_KEY'):
        return None
    try:
        # V1-12 (logique de dispo.py) : un magnet deja present au compte (ceux de Decypharr) est lu, JAMAIS supprime
        st = urllib.request.Request('https://api.alldebrid.com/v4.1/magnet/status', method='POST', data=b'agent=media-stack-qualite',
                                    headers={'Authorization': 'Bearer ' + env('ALLDEBRID_API_KEY')})
        with urllib.request.urlopen(st, timeout=40) as f:
            compte = ((json.load(f).get('data') or {}).get('magnets')) or []
        if len(compte) >= 940:
            return None
        for m in compte:
            if (m.get('hash') or '').lower() == info_hash.lower():
                return m.get('statusCode') == 4
        r = _ad('magnet/upload', [('magnets[]', info_hash), ('agent', 'media-stack-qualite')])
        mags = (r.get('data') or {}).get('magnets') or []
        if not mags or mags[0].get('error'):
            return None
        pret = bool(mags[0].get('ready'))
        if mags[0].get('id'):
            try: _ad('magnet/delete', [('id', mags[0]['id']), ('agent', 'media-stack-qualite')])
            except Exception: pass
        return pret
    except Exception as e:
        print('alldebrid: indetermine', type(e).__name__)
        return None

# ---------------------------------------------------------------- selection des releases candidates
PROSCRITS = {'3D', 'AV1', 'Black and White Editions', 'BR-DISK', 'Extras', 'FR LQ', 'Generated Dynamic HDR', 'Line/Mic Dubbed', 'LQ',
             'LQ (Release Title)', 'Sing-Along Versions', 'Upscaled', 'x265 (no HDR/DV)', 'x265 (HD)', 'Anime Raws', 'Anime LQ Groups', 'Dubs Only',
             'Version allegee (HDLight, 4KLight, mHD)'}   # qualite-preuve-20261223 : « jamais de version allégée »

def candidats(film, etat, releases):
    """Releases utilisables (torrent, hors rejets de qualite, tailles conformes, langues sures), classees du meilleur au moins bon.
    Chaque element : dict(rel, tier, dv, audio, gain)."""
    sortie = []
    for r in releases:
        if r.get('protocol') != 'torrent' or not r.get('infoHash'):
            continue
        # la release doit etre bien rattachee a CE film (evite les faux appariements de titres)
        if r.get('tmdbId') and film.get('tmdbId') and r['tmdbId'] != film['tmdbId']:
            continue
        if r.get('mappedMovieId') and r['mappedMovieId'] != film['id']:
            continue
        if r['quality']['quality']['name'] in ('Unknown', 'BR-DISK', 'Raw-HD', 'HDTV-2160p', 'DVD-R'):
            continue
        noms = {c['name'] for c in r.get('customFormats', [])}
        if noms & PROSCRITS:
            continue
        if any(('smaller than' in x or 'larger than' in x) for x in r.get('rejections', [])):
            continue
        ok, _ = langue_ok(film, etat['langues'], r)
        if not ok:
            continue
        tier, dv = tier_release(r)
        sortie.append({'rel': r, 'tier': tier, 'dv': dv, 'audio': rang_audio_release(r['title']), 'score': r.get('customFormatScore', 0),
                       'langue': preference_langue(film, r)})
    # qualite-preuve-20261223 : a qualite egale (meme tier, meme son), la preference de langue des guides departage (MULTi/VOSTFR > VO > VF),
    # puis le score Radarr (echelle lexicographique : VFF > VFQ, groupes), puis les sources. Avant : les sources seules.
    sortie.sort(key=lambda c: (c['tier'], c['audio'], c['langue'], c['score'], c['rel'].get('seeders', 0)), reverse=True)
    return sortie

def preference_langue(film, r):
    """qualite-preuve-20261223 : rang de langue d'une release (guides) : 2 MULTi ou VOSTFR (ou VF d'un film francais), 1 VO seule, 0 VF seule d'un titre etranger."""
    orig = code_langue((film.get('originalLanguage') or {}).get('name'))
    cand, inconnu = langues_candidat(r)
    if inconnu or not cand:
        cand = cand | {orig}
    if orig == 'fre':
        return 2 if 'fre' in cand else 0
    if ('fre' in cand and orig in cand) or re.search(r'\b(VOSTFR|SUBFRENCH)\b', r.get('title', ''), re.I):
        return 2
    return 1 if orig in cand else 0

def meilleur_que(c, etat):
    """Strictement meilleur que le fichier actuel : tier superieur, ou meme tier et audio superieur d'au moins 2 crans."""
    # qualite-preuve-20261223 : un remux « P7 non precise » (92) n'est pas une preuve de gain sur un MEL MESURE (90) : il peut etre MEL aussi
    # (9 lus : 5 FEL, 4 MEL) ; on ne remplace pas a pile ou face, il faut un autre gain (son de 2 crans).
    tc = 90.0 if (c['tier'] == 92.0 and etat.get('tier') == 90.0) else c['tier']
    return tc > etat['tier'] or (tc == etat['tier'] and c['audio'] >= etat['audio'] + 2)
