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

# qualite-lot-20261225 point 3 : durée RÉELLE de la corbeille de Radarr et Sonarr (recycleBinCleanupDays), lue une fois par processus ;
# repli CORBEILLE_REPLI_JOURS (réglage du 25/12, accord du propriétaire : 30 -> 14). Le plus court des deux : un retour n'est jamais promis après
# la purge. Seul endroit où ce nombre est écrit pour scripts/qualite (la corbeille des doublons du Trident, 30 jours, est un autre réglage).
CORBEILLE_REPLI_JOURS = 14
_CORBEILLE_JOURS = []


def corbeille_jours(lire=None):
    """Jours de garde de la corbeille Radarr / Sonarr (le plus court des deux), repli 14. lire(service) -> réglages (essais)."""
    if _CORBEILLE_JOURS and lire is None:
        return _CORBEILLE_JOURS[0]
    vus = []
    for s in ('radarr', 'sonarr'):
        try:
            v = int(((lire or (lambda x: Arr(x)('GET', '/config/mediamanagement', delai=5)))(s) or {}).get('recycleBinCleanupDays') or 0)
            if v > 0:
                vus.append(v)
        except Exception:
            pass
    j = min(vus) if vus else CORBEILLE_REPLI_JOURS
    if lire is None:
        _CORBEILLE_JOURS[:] = [j]
    return j


def corbeille_texte():
    """« corbeille (14 jours) » : pour les messages."""
    return 'corbeille (%d jours)' % corbeille_jours()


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
HOTE_VERS_CONTENEUR = (('/srv/media/trident/Films', '/data/trident/films'), ('/srv/media/trident/Séries', '/data/trident/series'), ('/srv/media/library', '/data/library'), ('/srv/media/debrid', '/mnt/debrid'))
def _docker_sonde(commande, chemin, delai):
    base_cmd = ['docker', 'run', '--rm', '--network', 'none', '--user', f'{PUID}:{PGID}', '--cap-drop', 'ALL',
        '--security-opt', 'no-new-privileges', '--read-only', '--tmpfs', '/tmp:size=64m', '--memory', '768m', '--cpus', '1',
        '--cpu-shares', '64', '--blkio-weight', '10',
        '-v', f'{DOVI_TOOL}:/usr/local/bin/dovi_tool:ro',
        '-v', '/srv/media/library:/data/library:ro,rslave', '-v', '/srv/media/debrid:/mnt/debrid:ro,rslave',
        '-v', '/srv/media/trident/Films:/data/trident/films:ro', '-v', '/srv/media/trident/Séries:/data/trident/series:ro',   # coherence-20261225 : épisodes (contrôle après arrivée)
        '--entrypoint', 'sh', IMAGE_SONDE, '-c']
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
# coherence-20261225 : TOUTES les pistes vidéo (Dolby Vision rangé dans une 2e piste : la box n'en lit qu'une, donc HDR10)
V0=$(ffprobe -v error -select_streams v:0 -show_entries stream=index -of csv=p=0 "$F" | head -1)
for I in $(ffprobe -v error -select_streams v -show_entries stream=index,codec_name -of csv=p=0 "$F" | sed -n 's/^\([0-9]*\),hevc$/\1/p'); do
  [ "$I" = "$V0" ] && continue
  echo "=====PISTE $I"
  rm -f /tmp/s.hevc /tmp/r2.bin
  timeout 90 ffmpeg -v quiet -ss 300 -i "$F" -map 0:$I -c copy -bsf:v hevc_mp4toannexb -frames:v 48 -f hevc /tmp/s.hevc
  dovi_tool extract-rpu /tmp/s.hevc -o /tmp/r2.bin >/dev/null 2>&1 && dovi_tool info -s -i /tmp/r2.bin 2>&1 | grep -m1 Profile
done
'''

def dv_piste_separee(sortie):
    """Profil Dolby Vision lu dans une piste vidéo AUTRE que la première (« 7-MEL », « 8 »…), ou None. Pure."""
    for bloc in (sortie or '').split('=====PISTE ')[1:]:
        m = re.search(r'Profile:\s*(\d+)(?:\s*\((FEL|MEL)\))?', bloc)
        if m:
            return m.group(1) + ('-' + m.group(2) if m.group(2) else '')
    return None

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
    resume, _, autres = resume.partition('=====PISTE ')
    res['dv_separe'] = dv_piste_separee('=====PISTE ' + autres) if autres else None    # info : la box lit la 1re piste (HDR10)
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

# Demande de l'agent de la page (24/12) : le conteneur media-demandes ne voit que config/demandes/{app,data,library} -> copie des sorties utiles
# sous config/demandes/data/qualite/ (dossier ignoré par git, donc hors de l'export public), 644, écriture atomique.
COPIE_PAGE = RACINE + '/config/demandes/data/qualite'

# ---------------------------------------------------------------- tickets d'amélioration (tickets-maj-20261225)
# La page lit config/demandes/data/ameliorations/*.json : un champ de date en TEXTE (« maj »: "1798…") l'a fait répondre 500 le 25/12.
# Toute écriture d'un ticket passe par valider_ticket ; ecrire_ticket_amelioration refuse d'écrire un ticket invalide.
TICKET_TYPES = {'genre': (str,), 'id': (int,), 'saison': (int, type(None)), 'etat': (str,), 'message': (str,), 'debut': (int,),
                'maj': (int,), 'faits': (list,), 'titre': (str,), 'faits_detail': (list,), 'resume': (dict,), 'phrase': (str,),
                'complements': (list,), 'avant': (str,), 'ancien_fichier_id': (int, type(None)), 'retry': (int,),
                'apres_attendu': (str,), 'remplacement': (int, type(None)), 'format': (str,)}   # format : « original » (absent aussi), « 2160p », « 1080p »
TICKET_OBLIGATOIRES = ('genre', 'id', 'etat', 'debut', 'maj', 'faits')
TICKET_DATES = ('debut', 'maj')


def valider_ticket(d):
    """-> liste d'erreurs (vide = ticket lisible par la page). Les champs inconnus sont acceptés ; bool n'est pas un nombre."""
    if not isinstance(d, dict):
        return ['ticket : objet attendu']
    err = ['%s : absent' % k for k in TICKET_OBLIGATOIRES if k not in d]
    for k, ty in TICKET_TYPES.items():
        if k in d and (not isinstance(d[k], ty) or (isinstance(d[k], bool) and bool not in ty)):
            err.append('%s : %s au lieu de %s' % (k, type(d[k]).__name__, '/'.join(t.__name__ for t in ty)))
    for k in TICKET_DATES:
        if isinstance(d.get(k), int) and not (1_600_000_000 <= d[k] <= 4_000_000_000):
            err.append('%s : date hors plage (%s)' % (k, d[k]))
    if d.get('genre') not in (None, 'movie', 'tv'):
        err.append('genre : %r' % d.get('genre'))
    return err


def ecrire_ticket_amelioration(d, chemin, uid=None, gid=None):
    """Écriture atomique d'un ticket : « maj » mis à l'heure (nombre), validé AVANT d'écrire ; ValueError si invalide (rien n'est écrit)."""
    d['maj'] = int(time.time())
    err = valider_ticket(d)
    if err:
        raise ValueError('ticket invalide, non écrit : ' + ' ; '.join(err))
    tmp = chemin + '.tmp'
    with open(tmp, 'w') as h:
        json.dump(d, h, ensure_ascii=False)
    st = os.stat(os.path.dirname(chemin))
    os.chmod(tmp, 0o640)
    os.chown(tmp, st.st_uid if uid is None else uid, st.st_gid if gid is None else gid)
    os.replace(tmp, chemin)



def copier_pour_page(source, nom, dossier=None):
    """Copie atomique de `source` vers <dossier>/<nom> (644). Jamais d'exception : False si la copie échoue."""
    d = dossier or COPIE_PAGE
    try:
        os.makedirs(d, exist_ok=True)
        tmp = os.path.join(d, '.' + nom + '.tmp')
        with open(source, 'rb') as a, open(tmp, 'wb') as b:
            b.write(a.read())
        os.chmod(tmp, 0o644)
        os.replace(tmp, os.path.join(d, nom))
        return True
    except OSError:
        return False

# ---------------------------------------------------------------- home-cinema-v2-20261224 : interrupteurs de la vague 2 (plan 09, § 3)
# Une règle par interrupteur : 'coupe' (rien), 'mesure' (le résultat est calculé et rangé dans des champs À PART : audio_servi,
# faux_remux, hdr_douteux, edition... ; tier, audio, étiquettes et choix INCHANGÉS), 'actif' (la règle change le classement).
# RÈGLE D'OR (consigne du 24/12) : n'est 'actif' par défaut qu'une règle qui ne peut conduire à AUCUN téléchargement ni remplacement nouveau.
# Surcharge sans toucher au code : config/qualite/regles-v2.json, ex. {"b1_son_servi": "actif"} (absent = valeurs ci-dessous).
# B-7 (« barre sans DTS ») n'est PAS ici : son interrupteur est dans config/home-cinema/chaine-decodage.json (secours_sans_dts.actif).
REGLES_V2_FICHIER = os.environ.get('QUALITE_REGLES_V2', DONNEES + '/regles-v2.json')
REGLES_V2_DEFAUT = {
    'b1_son_servi': 'mesure',        # B-1 : son jugé sur la piste servie (rouvrirait des recherches : ACCORD du propriétaire)
    'b2_faux_remux': 'mesure',       # B-2 : faux remux mesuré rétrogradé + étiquette remux-nom-trompeur (ACCORD)
    'b3_hdr_douteux': 'mesure',      # B-3 : HDR en 8 bits / en Rec.709 refusé après import (ACCORD)
    'b4_seuil_remux_4k': 'coupe',    # B-4 : débit « remux » 2160p 45 -> 40 Mb/s (fichiers « Unknown » ou incohérents seulement)
    'b5_debit_reference': 'actif',   # B-5 : la référence (règle de mesure, ne prend rien) ne départage plus deux remux par la taille
    'b5_debit_candidats': 'coupe',   # B-5 : les scripts de remplacement départagent deux encodes par le débit (changerait la release prise)
    'b6_garde_edition': 'actif',     # garde B-6 : jamais remplacer par une AUTRE édition (IMAX, longue, réalisateur...) : ne peut que retirer des candidats
    'b6_editions': 'mesure',         # B-6 (décisions du propriétaire du 24/12) : à palier égal ou supérieur, cinéma -> IMAX et cinéma -> longue permis et
                                     # préférés ; jamais IMAX / longue -> cinéma ; IMAX <-> longue : « à choisir » (jamais automatique)
    'b6_garder_les_deux': 'coupe',   # B-6 : IMAX / longue d'un palier INFÉRIEUR gardée EN PLUS du remux (téléchargerait : coupée, non codée)
    # audit-expert-integration-20261224, LOT 1 (protections : ne peuvent que RETIRER des remplacements, jamais en déclencher) : ACTIVES PAR DÉFAUT
    # (constat du relecteur, 24/12) : fichier absent ou illisible = protections actives, état écrit pour le bilan (regles-v2-etat.json)
    'c1_son_garde': 'actif',         # E1 : un remplacement qui fait perdre le son servi (sans perte -> avec perte, objets -> sans objets) = « à choisir »
    'c1_son_controle_apres': 'actif',   # E1 : contrôle après arrivée du son (promis et d'avant) ; actif = retour automatique tant que l'ancien est en corbeille
    'c2_edition_ordre': 'actif',     # E2 : IMAX nommé -> remux du disque = « à choisir » (jamais interdit) ; cinéma -> IMAX de streaming = « à choisir »
                                     # (ne bloque jamais le remux) ; montages Special Edition, Redux, Assembly, Rogue, Alternate, Roadshow reconnus
    'c2_remux_devant_imax_streaming': 'coupe',   # réponse 3 du propriétaire : remux lu par défaut, IMAX de streaming proposé ; actif = un WEB IMAX possédé
                                     # peut être remplacé par le remux du disque (DÉCLENCHE : coupé tant que « garder les deux » n'existe pas)
    'c3_dv_selon_master': 'actif',   # E5 / E6 : hybride vers remux HDR10 seulement si master justifié ET groupe de confiance ; P8 -> MEL jamais seul
    'c4_noms_son': 'actif',          # E4 / E8 : « DTS:X » de WEB-DL = avec perte et objets (2) ; « TrueHD + DD+ Atmos » = TrueHD (4)
    'c4_noms_son_hausse': 'coupe',   # E8 (LOT 2, hausse de rang : pourrait déclencher) : « DDPA » = DD+ Atmos (2) ; « Atmos » seul d'un remux = TrueHD Atmos (6)
    'c5_mesure_avant_prise': 'coupe',   # LOT 2 : lecture chez le débrideur avant la prise (durée, pistes, DV réel, débit, cadence, cadre) pour toutes les files
}
REGLES_V2_FORCE = {}                 # tests et banc : valeurs imposées (prioritaires sur le fichier)
_REGLES_V2_CACHE = {}

def regle_v2(nom):
    """Mode d'une règle de la vague 2 : 'coupe' | 'mesure' | 'actif'. Fichier illisible ou valeur inconnue : valeur par défaut."""
    if nom in REGLES_V2_FORCE:
        return REGLES_V2_FORCE[nom]
    try:
        mt = os.stat(REGLES_V2_FICHIER).st_mtime
        if _REGLES_V2_CACHE.get('mt') != mt:
            d = json.load(open(REGLES_V2_FICHIER))
            _REGLES_V2_CACHE.clear(); _REGLES_V2_CACHE.update(mt=mt, d=d if isinstance(d, dict) else {})
        v = _REGLES_V2_CACHE['d'].get(nom)
    except (OSError, ValueError) as ex:
        v = None
        _etat_regles_illisible(type(ex).__name__)
    return v if v in ('coupe', 'mesure', 'actif') else REGLES_V2_DEFAUT.get(nom, 'coupe')

REGLES_V2_ETAT = DONNEES + '/regles-v2-etat.json'

def _etat_regles_illisible(cause):
    """audit-expert-integration-20261224 : fichier de règles absent ou illisible -> valeurs du code (protections actives) ; une ligne pour le
    bilan du matin (même format que dv-perdu.json : ligne_bilan + quand), écrite au plus une fois par heure."""
    if REGLES_V2_FORCE or 'QUALITE_REGLES_V2' in os.environ:   # fichier surchargé (essais) : jamais d'état écrit dans la vraie pile
        return
    try:
        anc = json.load(open(REGLES_V2_ETAT))
        if time.time() - (anc.get('quand') or 0) < 3600:
            return
    except (OSError, ValueError):
        pass
    try:
        tmp = REGLES_V2_ETAT + '.tmp'
        json.dump({'quand': int(time.time()), 'cause': cause, 'ligne_bilan': 'Règles de qualité : fichier illisible (%s), protections par défaut' % cause},
                  open(tmp, 'w'), ensure_ascii=False)
        os.replace(tmp, REGLES_V2_ETAT)
    except OSError:
        pass

# B-7 : profil de décodage de la chaîne (A-13). Seule la clé « secours_sans_dts.actif » est lue ici ; vrai = la barre ne décode plus le DTS.
CHAINE_DECODAGE = os.environ.get('HOME_CINEMA_CHAINE', RACINE + '/config/home-cinema/chaine-decodage.json')
SECOURS_SANS_DTS_FORCE = None        # tests : True / False imposé

def secours_sans_dts():
    """B-7 endormie : True seulement si chaine-decodage.json porte « secours_sans_dts »: {"actif": true}. Absent / illisible : False."""
    if SECOURS_SANS_DTS_FORCE is not None:
        return bool(SECOURS_SANS_DTS_FORCE)
    try:
        return (json.load(open(CHAINE_DECODAGE)).get('secours_sans_dts') or {}).get('actif') is True
    except (OSError, ValueError, AttributeError):
        return False

# chaine-image-20261225 (P-4) : clé « image » du même profil, LUE POUR L'AFFICHAGE ET UN AVERTISSEMENT SEULEMENT. Le classement des
# versions (tier_fichier : FEL > MEL > P8 > HDR10) n'en dépend PAS (banc 500/500 inchangé) ; si la chaîne déclarée ne lit plus la FEL
# (fel_traitee = false, par exemple après un changement de build), une ligne au bilan dit que l'avantage FEL devient théorique.
CHAINE_IMAGE_FORCE = None            # tests : dictionnaire imposé
AVERT_FEL_ETAT = DONNEES + '/chaine-image-avertissement.json'

def chaine_image():
    """Section « image » du profil de la chaîne ({} si absente ou illisible)."""
    if CHAINE_IMAGE_FORCE is not None:
        return dict(CHAINE_IMAGE_FORCE)
    try:
        d = json.load(open(CHAINE_DECODAGE)).get('image')
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}

def avertissement_fel(img=None):
    """Texte de l'avertissement si la chaîne déclarée ne lit plus la FEL, sinon None (« à vérifier » ne déclenche rien)."""
    img = chaine_image() if img is None else img
    if img.get('fel_traitee') is False:
        return ("la chaîne déclarée (%s) ne lit plus la couche FEL du Dolby Vision : le classement des versions est inchangé, mais l'avantage "
                "des remux FEL devient théorique tant que la box ne la lit pas" % (img.get('build') or 'build inconnu'))
    return None

def avertir_chaine_image(maintenant=None, envoyer=None):
    """Une ligne au bilan (règle « chaine-image », classe B), au plus une fois par jour, tant que fel_traitee = false. -> texte ou None."""
    t = avertissement_fel()
    if not t:
        return None
    jour = time.strftime('%Y-%m-%d', time.localtime(maintenant or time.time()))
    try:
        if json.load(open(AVERT_FEL_ETAT)).get('jour') == jour:
            return t
    except (OSError, ValueError, AttributeError):
        pass
    if (envoyer or ntfy)('Chaîne image : FEL non lue par la box', t[0].upper() + t[1:] + '.', 2):
        try:
            with open(AVERT_FEL_ETAT + '.tmp', 'w') as f:
                json.dump({'jour': jour}, f)
            os.replace(AVERT_FEL_ETAT + '.tmp', AVERT_FEL_ETAT)
        except OSError:
            pass
    return t

# Sources déjà sur disque (aucune lecture de fichier vidéo) : table des pistes (pistes-audio.py, 05:50) et fiche image (dv-cm.py, nuit).
PISTES_AUDIO = RACINE + '/config/demandes/data/pistes-audio.json'
FICHE_IMAGE = DONNEES + '/fiche-image.json'
SOURCES_V2 = {'pistes': None, 'fiches': None}      # tests / banc : dictionnaires imposés
_SOURCES_CACHE = {}

def _charger_source(nom, chemin):
    if SOURCES_V2.get(nom) is not None:
        return SOURCES_V2[nom]
    try:
        mt = os.stat(chemin).st_mtime
        c = _SOURCES_CACHE.get(nom)
        if not c or c[0] != mt:
            d = json.load(open(chemin))
            if nom == 'pistes':           # index par « dossier/fichier » (les chemins Kodi et Radarr diffèrent par la racine)
                d = {'/'.join(k.split('/')[-2:]): v for k, v in d.items() if isinstance(v, dict) and v.get('type') == 'film'}
            else:
                d = d.get('titres') or {}
            _SOURCES_CACHE[nom] = c = (mt, d)
        return c[1]
    except (OSError, ValueError, AttributeError):
        return {}

def entree_pistes(chemin):
    """Ligne de la table des pistes (film) pour un chemin Radarr ; None si inconnue."""
    return _charger_source('pistes', PISTES_AUDIO).get('/'.join((chemin or '').split('/')[-2:]))

def fiche_image(service, fichier_id, taille):
    """Fiche image mesurée (dv-cm.py) d'un fichier PRÉCIS (clé service:id:taille ; un fichier changé n'a plus de fiche)."""
    return _charger_source('fiches', FICHE_IMAGE).get(f'{service}:{fichier_id}:{taille}')

def signalements_fiche(fiche):
    return {s.get('code') for s in ((fiche or {}).get('signalements') or []) if s.get('gravite') == 'a-regarder'}

# B-6 (garde seulement) : édition d'un nom de release ou de fichier. Absent / « Theatrical » = version cinéma.
# home-cinema-v2-20261224 (B-6, décisions du 24/12) : « longue » réunit Extended, Unrated / Uncut, Ultimate, Director's Cut, Final Cut,
# version longue ; « autre » = cas à part jamais traités comme longs (TV / censurée, fan edit, noir et blanc) ; « Theatrical » explicite = cinéma.
RX_IMAX = re.compile(r'\bimax\b', re.I)
RX_LONGUE = re.compile(r"\b(extended|unrated|uncut|ultimate|final[ ._-]?cut|version[ ._-]?longue|director'?s[ ._-]?(cut|edition))\b|\bdc\b(?=.*\b(remux|bluray|web)\b)", re.I)
RX_AUTRE = re.compile(r'\b(tv[ ._-]?(cut|version)|censored|fan[ ._-]?edit|b&w|black[ ._-]?(and|&)[ ._-]?white|noir[ ._-]?et[ ._-]?blanc|chrome)\b', re.I)
RX_OPEN_MATTE = re.compile(r'\bopen[ ._-]?matte\b', re.I)

# audit-expert-integration-20261224 (E2, c2_edition_ordre actif) : montages longs / alternatifs que RX_LONGUE ne voyait pas (classés « cinéma »)
RX_MONTAGES_AJOUT = re.compile(r"\b(special[ ._-]?edition|redux|assembly[ ._-]?cut|rogue[ ._-]?cut|alternat(e|ive)[ ._-]?(cut|version)|roadshow)\b", re.I)

def montages_ajout_actifs():
    return regle_v2('c2_edition_ordre') == 'actif'

def edition(nom):
    """'cinema' (aucune édition, ou « Theatrical »), 'imax', 'longue', 'imax+longue', 'open-matte' ou 'autre'."""
    t = (nom or '').replace('{edition-', ' ').replace('}', ' ')
    if RX_AUTRE.search(t):
        return 'autre'
    if RX_OPEN_MATTE.search(t) and not RX_IMAX.search(t):
        return 'open-matte'
    i, l = bool(RX_IMAX.search(t)), bool(RX_LONGUE.search(t)) or (montages_ajout_actifs() and bool(RX_MONTAGES_AJOUT.search(t)))
    return 'imax+longue' if i and l else 'imax' if i else 'longue' if l else 'cinema'

def edition_fine(nom):
    """Édition avec le montage précis (« longue:extended », « longue:directors », « autre:tv »...) : deux montages longs différents
    (Director's Cut contre Extended) ne sont jamais « la même édition »."""
    t = (nom or '').replace('{edition-', ' ').replace('}', ' ').lower()
    e = edition(t)
    if e in ('cinema', 'imax', 'open-matte'):
        return e
    mots = sorted({re.sub(r"[ ._'-]", '', m.group(0)) for m in re.finditer(r"\b(extended|unrated|uncut|ultimate|final[ ._-]?cut|version[ ._-]?longue|director'?s|dc|tv[ ._-]?(cut|version)|censored|fan[ ._-]?edit|chrome|black[ ._-]?(and|&)[ ._-]?white|noir[ ._-]?et[ ._-]?blanc|b&w|imax)\b", t)})
    if montages_ajout_actifs():
        mots += [re.sub(r"[ ._'-]", '', m.group(0)) for m in RX_MONTAGES_AJOUT.finditer(t)]
    mots = ['directors' if m in ('directors', 'dc') else m for m in mots]
    return e + ':' + '+'.join(sorted(set(mots)))

def passage_edition(avant, apres):
    """B-6 : 'meme' | 'montee' (cinéma -> IMAX ou longue, voulu par le propriétaire) | 'a-choisir' (IMAX <-> longue) | 'interdit'."""
    if avant == apres:
        return 'meme'
    ca, cb = avant.split(':')[0], apres.split(':')[0]
    if ca == cb and ca in ('longue', 'imax+longue'):
        return 'a-choisir'                         # deux montages longs différents
    if ca == cb:
        return 'interdit'
    if ca == 'cinema' and cb in ('imax', 'longue'):
        return 'montee'
    if {ca, cb} <= {'imax', 'longue', 'imax+longue'}:
        return 'a-choisir'
    return 'interdit'

SOURCE_DISQUE = re.compile(r'(?i)remux|bluray')

def passage_edition_v2(avant, apres, qualite_candidat='', imax_streaming_possede=False):
    """audit-expert-integration-20261224 (E2) : passage_edition corrigé. Le nom seul ne suffit pas à interdire :
    IMAX nommé -> remux / encode du disque nommé « cinéma » = « à choisir » (même disque possible : Top Gun Maverick) ;
    cinéma -> IMAX de streaming = « à choisir » (un WEB-DL IMAX ne doit jamais empêcher ensuite le remux de passer : IMAX seulement s'il est aussi
    la meilleure image et le meilleur son) ; cinéma -> montage ajouté (Special Edition, Redux...) = « à choisir » (le lot 1 ne déclenche rien)."""
    p = passage_edition(avant, apres)
    ca, cb = avant.split(':')[0], apres.split(':')[0]
    disque = bool(SOURCE_DISQUE.search(qualite_candidat or ''))
    if p == 'interdit' and ca in ('imax', 'imax+longue') and cb == ('cinema' if ca == 'imax' else 'longue') and disque:
        if imax_streaming_possede and 'remux' in (qualite_candidat or '').lower() and regle_v2('c2_remux_devant_imax_streaming') == 'actif':
            return 'meme'                 # réponse 3 : le remux est lu par défaut (l'IMAX de streaming reste proposé)
        return 'a-choisir'
    if p == 'montee' and 'imax' in cb and not disque:
        return 'a-choisir'
    if p == 'montee' and cb == 'longue' and RX_MONTAGES_AJOUT.search(apres.replace('+', ' ')) and not RX_LONGUE.search(apres.split(':', 1)[-1].replace('+', ' ')):
        return 'a-choisir'
    return p

def cadre_mesure(f, fiche=None):
    """Rapport d'image MESURÉ d'un fichier possédé, ou None : cadre de l'hybride lu en entier (fiche image, offsets L5 / cropdetect), sinon
    résolution codée quand elle est rognée (3840x1600 -> 2,40). Une image codée en 16:9 pleine (3840x2160) ne dit rien (bandes noires possibles)."""
    h = (fiche or {}).get('hybride') or {}
    m = re.match(r'(\d+)x(\d+)', ((f or {}).get('mediaInfo') or {}).get('resolution') or '')
    if not m:
        return None
    w, H = int(m.group(1)), int(m.group(2))
    c = h.get('cadre') or h.get('l5')
    if c and len(c) == 4 and w > c[2] + c[3] and H > c[0] + c[1]:
        return round((w - c[2] - c[3]) / (H - c[0] - c[1]), 2)
    if H < w * 9 / 16 * 0.97:
        return round(w / H, 2)
    return None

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

def rang_audio(codecs, sans_dts=None):
    """Meilleur rang audio parmi des libelles de codec (Radarr) : TrueHD Atmos 6 > DTS:X 5 > TrueHD 4 > DTS-HD MA 3 > DD+ Atmos 2 > reste 1.
    home-cinema-v2-20261224, B-7 (endormie, chaine-decodage.json « secours_sans_dts ») : barre sans DTS -> la box décode le DTS en PCM
    (sans perte, sans objets, AUCUN réencodage) : DTS:X 5 -> 3 (rang du DTS-HD MA), donc TrueHD Atmos > TrueHD > DTS:X = DTS-HD MA > DD+ Atmos."""
    if sans_dts is None:
        sans_dts = secours_sans_dts()
    meilleur = 0
    for c in codecs:
        t = (c or '').lower()
        if 'truehd' in t and 'atmos' in t: r = 6
        elif re.search(r'dts[ .:_-]?x\b', t): r = 3 if sans_dts else 5
        elif 'truehd' in t: r = 4
        elif 'dts-hd ma' in t or 'dts hd ma' in t or 'dts-hd' in t and 'hra' not in t: r = 3
        elif re.search(r'(?<![a-z0-9])(l?pcm(?!_(?:mu|a)law)|flac|alac)(?![a-z0-9])', t): r = 3   # qualite-preuve-20261223 : sans perte (avant : compte avec le reste, 1)
            # vague1-20261226 : noms ffprobe compris (pcm_s24le, pcm_s16le : « _ » coupait \b, piste mesurée rangée 1) et ALAC sans perte comme
            # dans dv-cm ; pcm_mulaw / pcm_alaw (compressés) restent dans le reste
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

RX_WEB_SRC = re.compile(r'\b(web[ _-]?(dl|rip)?|webdl|webrip|dsnp|amzn|atvp|hmax)\b', re.I)
RX_REMUX_NOM = re.compile(r'\bremux\b', re.I)
RX_DDP_NOM = re.compile(r'\b(ddp|dd\+|e-?ac-?3)', re.I)
RX_TRUEHD_ATMOS = re.compile(r'\btrue[ _-]?hd([ _-]?\d[ _]\d)?[ _-]?atmos\b|\batmos[ _-]?true[ _-]?hd\b', re.I)

def rang_audio_release(titre):
    t = titre.replace('.', ' ').replace('_', ' ')
    r = rang_audio([t])
    # audit-expert-integration-20261224 (E4 / E8, c4_noms_son) : baisses seulement (protection) ; mêmes lectures que reference.son
    if regle_v2('c4_noms_son') == 'actif':
        if r == 6 and RX_DDP_NOM.search(t) and not RX_TRUEHD_ATMOS.search(t):
            r = 4                     # « TrueHD 5.1 + DDP 5.1 Atmos » : l'Atmos est celui du DD+, la piste TrueHD n'a pas d'objets
        if r == 5 and RX_WEB_SRC.search(t) and not RX_REMUX_NOM.search(t):
            r = 2                     # DTS:X d'un WEB-DL (IMAX Enhanced, profil 2) : avec perte et objets, comme le DD+ Atmos
    if regle_v2('c4_noms_son_hausse') == 'actif' and r <= 1:   # LOT 2 (hausse : pourrait déclencher un remplacement)
        if re.search(r'\b(ddpa|dd\+a|eac3a)\d?', t, re.I):
            r = 2
        elif re.search(r'\batmos\b', t, re.I) and RX_REMUX_NOM.search(t):
            r = 6
    return r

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
    """Langues audio (codes) que la release annonce : Radarr (MULTi = Original + Francais ; Unknown -> original).
    reprises-indexeur-20261225 : « FRENCH.SUBS » sans autre étiquette de VF = sous-titres seulement (Radarr le lit comme une VF)."""
    noms = [l['name'] for l in (r.get('languages') or [])]
    langs = {code_langue(n) for n in noms if n and n.lower() not in ('unknown', 'any', 'original')}
    inconnu = any(n.lower() in ('unknown', 'any', 'original') for n in noms)
    if 'fre' in langs and etiquettes_nom(r.get('title') or '')['st_fr_seuls']:
        langs.discard('fre')
        inconnu = inconnu or not langs
    return langs, inconnu

def langue_ok(film, locales, r):
    """Regle : le candidat ne doit perdre aucune piste VF ou VO presente localement ; un film francais reste en VF ;
    dessin anime occidental -> MULTi ; anime japonais -> contient le japonais. Retourne (ok, raison)."""
    orig = code_langue((film.get('originalLanguage') or {}).get('name'))
    cand, inconnu = langues_candidat(r)
    titre = r['title']
    if inconnu or not cand:
        cand = cand | {orig}
    vostfr = bool(re.search(r'\b(VOSTFR|SUBFRENCH|SUBFORCED)\b', titre, re.I)) or etiquettes_nom(titre)['st_fr_seuls']
    multi = 'fre' in cand and len(cand) >= 2
    if etiquettes_nom(titre)['muet'] and not (cand - {orig, 'und'}):    # reprises-indexeur-20261225 : film muet, aucune piste de langue à exiger
        return True, ''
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
#   reserve interactive (demandes du propriétaire, tickets « meilleure qualite », streaming de secours, recherche manuelle) : >= 120 | marge 30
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

# bilan-matin-20261223 : partage explicite. Le soir (17:00-23:00), heures des demandes du propriétaire (pics de 159 a 300 req/h relevés les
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
    # Pilote de remplacement VF terminé le 15/12/2026 03:35 (archive : scripts/archives/2026-12-22-audit/remplacement-vf/).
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
# home-cinema-v2-20261224, B-4 (interrupteur b4_seuil_remux_4k) : 40 Mb/s en 2160p (la mediatheque a un vrai remux a 40,5 Mb/s).
# Portee reelle : fichiers « Unknown » (qualite_effective) ou a qualite incoherente (qualite_corrigee, arr-donnees-justes.py) seulement.
if regle_v2('b4_seuil_remux_4k') == 'actif':
    SEUIL_REMUX[2160] = 40.0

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

def codec_box(mi):
    """vague1-20261226 : codec vidéo d'un fichier POSSÉDÉ que la box (S922X) lit mal, d'après mediaInfo de Radarr : 'AV1' (pas de décodage
    matériel) | 'AVC 10 bits' (décodé sans aide matérielle) | None. SIGNALEMENT SEULEMENT : le classement (tier) et les remplacements n'en
    dépendent pas (décision du propriétaire à prendre) ; même règle que versions_lib.compat_box côté page."""
    vc = str((mi or {}).get('videoCodec') or '').upper().replace('.', '').replace('-', '')
    try:
        bits = int(float((mi or {}).get('videoBitDepth') or 0))
    except (TypeError, ValueError):
        bits = 0
    if 'AV1' in vc:
        return 'AV1'
    dr = str((mi or {}).get('videoDynamicRangeType') or '')
    if bits == 10 and ('264' in vc or 'AVC' in vc) and not dr:
        return 'AVC 10 bits'
    return None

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
    e = {'tier': tier_fichier(res, q, dv, hdr), 'audio': audio, 'dv': dv, 'hdr': hdr, 'res': res, 'qualite': q,
         'langues': codes_fichier(mi.get('audioLanguages')), 'taille': f['size'], 'fichier_id': f['id'], 'chemin': f['path'],
         'annonce': annonce_fichier(f), 'erreur': erreur, 'dr_radarr': dr,
         'edition': edition_fine(' '.join(x for x in (f.get('relativePath'), f.get('sceneName'), f.get('edition')) if x))}
    cb = codec_box(mi)
    if cb:                               # vague1-20261226 : champ ajouté seulement quand la box lit mal le fichier (sans effet sur le rang)
        e['codec_box'] = cb
    try:
        regles_v2_fichier(e, f)
    except Exception as ex:              # une source illisible ne doit jamais casser l'etat d'un film : regles sans effet
        e['regles_v2_erreur'] = type(ex).__name__
    # erreurs-optimisation-20261225 (F2) : une version allégée possédée n'est jamais « la meilleure » : comptée un demi-palier sous son nom,
    # toute version non allégée du même palier devient un gain (le nom d'origine est lu dans Radarr : nom de scène, chemin d'origine)
    noms = [f.get('sceneName'), os.path.basename(f.get('originalFilePath') or ''), f.get('relativePath')]
    if any(n and est_allegee(n) for n in noms):
        e['allegee'] = True
        e['tier'] = e['tier'] - 0.5
    return e

def audio_servi(v):
    """B-1 : rang de la piste REELLEMENT servie (table des pistes, règles de langue de la maison), le pire des deux profils du foyer
    (Parent et Enfants : pour l'animation, VO pour l'un, VF pour l'autre). None si la table ne connaît pas le fichier."""
    rangs = [rang_audio([a.get('codec') or '']) for a in ((v or {}).get('attendue'), (v or {}).get('attendue_enfants')) if a]
    return min(rangs) if rangs else None

def regles_v2_fichier(e, f):
    """Règles de la vague 2 sur un fichier déjà présent (données déjà sur disque : table des pistes, fiche image).
    Mode 'mesure' : champs à part seulement. Mode 'actif' : tier / audio / étiquettes changés."""
    if regle_v2('b1_son_servi') != 'coupe':
        s = audio_servi(entree_pistes(f.get('path')))
        e['audio_meilleure'] = e['audio']; e['audio_servi'] = s
        if s is not None and regle_v2('b1_son_servi') == 'actif':
            e['audio'] = s
    fiche = None
    if regle_v2('b6_editions') != 'coupe' and e.get('edition', '').startswith('imax'):
        fiche = fiche_image('radarr', f.get('id'), f.get('size'))
        e['cadre'] = cadre_mesure(f, fiche)
        if e['cadre'] and e['cadre'] >= 2.2:       # « IMAX » au nom mais cadre 2.39 constant mesuré : pas un IMAX (édition gardée, signalée)
            e['faux_imax'] = True
    m2, m3 = regle_v2('b2_faux_remux'), regle_v2('b3_hdr_douteux')
    if m2 == 'coupe' and m3 == 'coupe':
        return
    sig = signalements_fiche(fiche if fiche is not None else fiche_image('radarr', f.get('id'), f.get('size')))
    if m2 != 'coupe':
        e['faux_remux'] = 'faux-remux' in sig and 'remux' in (e['qualite'] or '').lower()
        if e['faux_remux'] and m2 == 'actif':      # remux annoncé, encode mesuré : rangé comme un encode Blu-ray de même résolution
            e['qualite'] = re.sub(r'(?i)remux', 'Bluray', e['qualite'])
            e['tier'] = tier_fichier(e['res'], e['qualite'], e['dv'], e['hdr'])
    if m3 != 'coupe':
        e['hdr_douteux'] = bool(sig & {'hdr-8-bits', 'hdr-rec709'})
        if e['hdr_douteux'] and m3 == 'actif':     # HDR en 8 bits ou en Rec.709 : refusé, rangé comme une image SDR
            e['tier'] = tier_fichier(e['res'], e['qualite'], 'aucun', 'SDR')

def libelle_etat(e):
    if e is None: return 'sans fichier'
    dv = {'7-FEL': 'DV P7 FEL', '7-MEL': 'DV P7 MEL', '7-?': 'DV P7', '8': 'DV P8', '5': 'DV P5', 'aucun': '', '?': 'DV ?'}.get(e['dv'], 'DV ' + e['dv'])
    return f"{e['qualite']} {dv or e['hdr']} audio{e['audio']}".replace('  ', ' ')

# ---------------------------------------------------------------- etiquettes Radarr (dv-fel, dv-mel, dv-reel-p8, ...)
TAGS_DV = {'7-FEL': 'dv-fel', '7-MEL': 'dv-mel', '7-?': 'dv-p7-inconnu', '8': 'dv-reel-p8', '5': 'dv-reel-p5'}
TOUS_TAGS = list(TAGS_DV.values()) + ['dv-nom-trompeur', 'dv-absent']
# home-cinema-v2-20261224 : étiquettes B-2 / B-3, posées (et gérées) seulement quand la règle est 'actif'
TAGS_V2 = {'b2_faux_remux': ('remux-nom-trompeur', 'faux_remux'), 'b3_hdr_douteux': ('hdr-douteux', 'hdr_douteux')}

def tous_tags():
    return TOUS_TAGS + [t for r, (t, _) in TAGS_V2.items() if regle_v2(r) == 'actif']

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
    for r, (tag, champ) in TAGS_V2.items():
        if regle_v2(r) == 'actif' and e.get(champ):
            voulues.add(tag)
    return voulues

def appliquer_etiquettes(radarr, film, voulues):
    """Ajoute/retire les etiquettes dv-* d'un film (sans toucher aux autres). Retourne True si modifie."""
    tags = tous_tags()
    ids = {label: id_etiquette(radarr, label) for label in tags}
    actuels = set(film.get('tags', []))
    cibles = {ids[l] for l in voulues if l in ids}
    a_retirer = {ids[l] for l in tags} - cibles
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

# coherence-20261225 : l'adresse de téléchargement d'un indexeur (guid Radarr/Sonarr) porte la clé de l'indexeur en clair
# (…&apikey=…). Elle n'est JAMAIS écrite dans un fichier : on écrit « {secret:NOM} » (nom de la clé dans secrets/media.env ou apps.env)
# et l'adresse réelle est reconstruite au moment de la prise, en mémoire seulement (guid_reel).
_PARAM_CLE = re.compile(r'(?i)([?&](?:apikey|api_key|passkey|key|token)=)([^&#]+)')
_FICHIERS_CLES = ('media.env', 'apps.env')


def _cles_connues():
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        import lib_commun as lc
    except Exception:
        return {}
    out = {}
    for fic in _FICHIERS_CLES:
        try:
            for nom, v in lc.lire_env(fic).items():
                if v and len(v) >= 8 and re.search(r'KEY|TOKEN|PASSKEY', nom):
                    out.setdefault(v, nom)
        except Exception:
            pass
    return out


def guid_masque(guid):
    """Adresse sans sa clé : la valeur est remplacée par {secret:NOM} (ou {secret:?} si la clé n'est pas dans les secrets)."""
    if not isinstance(guid, str) or not _PARAM_CLE.search(guid):
        return guid
    cles = _cles_connues()
    return _PARAM_CLE.sub(lambda m: m.group(1) + (m.group(2) if m.group(2).startswith('{secret:')
                                                  else '{secret:%s}' % cles.get(urllib.parse.unquote(m.group(2)), cles.get(m.group(2), '?'))), guid)


def guid_reel(guid, indexeur=None):
    """Adresse réelle (en mémoire seulement) : {secret:NOM} remplacé par la valeur lue dans les secrets. {secret:?} (déposé par un
    écrivain sans accès aux secrets, la page par exemple) : clé <INDEXEUR>_API_KEY d'après le nom de l'indexeur. None si une clé manque."""
    if not isinstance(guid, str) or '{secret:' not in guid:
        return guid
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        import lib_commun as lc
    except Exception:
        return None
    manque = []

    def rempl(m):
        nom = m.group(1) if m.group(1) != '?' else (re.sub(r'[^A-Z0-9]', '', (indexeur or '').upper()) + '_API_KEY' if indexeur else '')
        v = lc.env(nom, fichiers=_FICHIERS_CLES) if nom else ''
        if not v:
            manque.append(m.group(1))
        return v
    r = re.sub(r'\{secret:([A-Z0-9_?]+)\}', rempl, guid)
    return None if manque else r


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

# ---------------------------------------------------------------- étiquettes du NOM d'une version (reprises-indexeur-20261225)
# Règles écrites ici (aucune expression reprise d'un autre projet) : la langue et les détails techniques se lisent APRÈS le titre
# du film, c'est-à-dire après l'année (ou SxxEyy / Sxx pour une série) : « The French Dispatch », « French Kiss » ou « Fr » dans le
# titre ne sont pas une piste française. Faute d'année, tout le nom est lu (comme avant).
_SEP = r'[ ._\-\[\]()]'
RX_ANNEE_OU_SAISON = re.compile(r'(?:^|' + _SEP + r')((?:19|20)\d\d|S\d{1,2}(?:E\d{1,3})?)(?=' + _SEP + r'|$)', re.I)
RX_TECHNIQUE = re.compile(r'(?:^|' + _SEP + r')(2160p|1080[pi]|720p|576p|480p|4k|uhd|web[ ._-]?(?:dl|rip)?|blu[ ._-]?ray|bdrip|remux|hdtv|'
                          r'bdremux|dvdrip)(?=' + _SEP + r'|$)', re.I)
RX_ALLEGEE = re.compile(r'(?:^|' + _SEP + r')(?:(?:hd|fhd|uhd|4k|web|1080p|720p|2160p|blu[ ._-]?ray|bd)' + r'[ ._-]?(?:light|lite)|mhd|mini[ ._-]?(?:hd|4k|1080p|720p))'   # erreurs-optimisation-20261225 (F2) : + « BluRay Light »
                        r'(?=' + _SEP + r'|$)', re.I)
_T = lambda p: re.compile(r'(?:^|' + _SEP + r')(?:' + p + r')(?=' + _SEP + r'|$)', re.I)
RX_ST_SEULS = _T(r'vostfr|subfrench|stfr|french[ ._-]?subs?|fansub|fastsub|subforced')
RX_VF_NOM = _T(r'multi(?:[ ._-]?(?:vff|vfq|vf2|vfi|vfb|vof|voq|truefrench))?|multivf[fq2i]|vff|vfq|vf2|vfi|vfb|vof|voq|truefrench|french(?![ ._-]?subs?(?:' + _SEP + r'|$))|vf')
RX_MUET = _T(r'muet|silent')


def partie_technique(titre):
    """Ce qui suit le titre de l'œuvre : après la dernière année (ou saison) située AVANT la première étiquette technique."""
    t = titre or ''
    m_tech = RX_TECHNIQUE.search(t)
    fin = m_tech.start() if m_tech else len(t)
    ans = [m for m in RX_ANNEE_OU_SAISON.finditer(t) if m.start() <= fin]
    return t[ans[-1].end():] if ans else t


def est_allegee(titre):
    """Version allégée (HDLight, 4KLight, mHD, miniHD, HD Lite…) : jamais (règle du propriétaire)."""
    return bool(RX_ALLEGEE.search(partie_technique(titre)))


def rang_doublage(titre):
    """Départage d'une VF à qualité d'image et de son égales (règle du propriétaire : VFF pour la famille).
    3 VF2 (VFF et VFQ), 2 VFF / TRUEFRENCH, 1 VF non qualifiée (FRENCH, VFI, VFB, MULTi nu…), 0 VFQ seule ; None : pas de VF dans le nom."""
    p = partie_technique(titre)
    if not RX_VF_NOM.search(p):
        return None
    if _T(r'(?:multi[ ._-]?)?vf2').search(p):
        return 3
    if _T(r'(?:multi[ ._-]?)?(?:vff|truefrench)|multivff').search(p):
        return 2
    if _T(r'(?:multi[ ._-]?)?vfq|multivfq').search(p):
        return 0
    return 1


def cle_doublage(r):
    """Clé de départage par le doublage pour le tri (même ordre que la référence du propriétaire, « VFF/VF2 > VF > VFQ ») :
    3 VF2, 2 VFF, 1 VF non qualifiée ou pas de VF (VO, VOSTFR : rien à départager), 0 VFQ seule."""
    d = rang_doublage(r.get('title') or '') if 'fre' in langues_candidat(r)[0] else None
    return 1 if d is None else d


def etiquettes_nom(titre):
    """Lecture du nom : {'vf', 'st_fr_seuls', 'muet', 'allegee', 'doublage', 'reprise'} (lu après le titre de l'œuvre)."""
    p = partie_technique(titre)
    vf = bool(RX_VF_NOM.search(p))
    m = re.search(r'(?:^|' + _SEP + r')(?:real[ ._-]?)?(?:repack|proper|rerip|fix)[ ._-]?(\d?)(?=' + _SEP + r'|$)', p, re.I)
    return {'vf': vf, 'st_fr_seuls': bool(RX_ST_SEULS.search(p)) and not vf, 'muet': bool(RX_MUET.search(p)), 'allegee': est_allegee(titre),
            'doublage': rang_doublage(titre), 'reprise': (int(m.group(1) or 1) if m else 0)}


DEBIT_BLURAY_MIN = {1080: 6.0, 2160: 15.0}   # image-origine-20261225 : en dessous, un « Blu-ray » (encodage, hors remux) est une version allégée


def allegee_par_debit(titre, taille, minutes, resolution=None):
    """Version allégée prouvée par le DÉBIT, quel que soit le nom (cas des packs gismo65 de Game of Thrones : « 1080p.BluRay » dans le nom,
    HDLight dans les faits, 3,5 Mb/s). Seulement pour une source Blu-ray encodée (un WEB a le débit du service, un remux est intact).
    -> motif ou None. minutes = durée totale couverte (film, ou épisodes × durée d'un épisode)."""
    t = partie_technique(titre or '').lower()
    if not minutes or not taille or 'remux' in t or not re.search(r'blu[ ._-]?ray|bdrip|\bbd\b', t):
        return None
    res = resolution or (2160 if re.search(r'2160p|\b4k\b|uhd', t) else 1080 if '1080p' in t else 0)
    seuil = DEBIT_BLURAY_MIN.get(res)
    debit = taille * 8 / (minutes * 60) / 1e6
    if seuil and debit < seuil:
        return 'version allégée (débit %.1f Mb/s pour un Blu-ray %dp, minimum %.0f)' % (debit, res, seuil)
    return None


def proscrite(r, minutes=None):
    """Motif de refus dur d'une release (formats Radarr / Sonarr proscrits, version allégée lue dans le nom, ou prouvée par le débit
    quand la durée couverte est connue) ; None sinon."""
    noms = {c.get('name') for c in (r.get('customFormats') or [])} & PROSCRITS
    if noms:
        return 'format proscrit (%s)' % ', '.join(sorted(noms))
    if est_allegee(r.get('title') or ''):
        return 'version allégée (nom)'
    if minutes:
        return allegee_par_debit(r.get('title'), r.get('size') or 0, minutes, ((r.get('quality') or {}).get('quality') or {}).get('resolution'))
    return None

DERNIERS_A_CHOISIR = []              # audit-expert-integration-20261224 : versions « à choisir » vues par le dernier appel de candidats (affichage, jamais prises)

def candidats(film, etat, releases):
    """Releases utilisables (torrent, hors rejets de qualite, tailles conformes, langues sures), classees du meilleur au moins bon.
    Chaque element : dict(rel, tier, dv, audio, gain)."""
    sortie = []
    DERNIERS_A_CHOISIR.clear()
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
        if proscrite(r, film.get('runtime')):                 # reprises-indexeur-20261225 : formats proscrits ET version allégée lue dans le nom
            continue
        if any(('smaller than' in x or 'larger than' in x) for x in r.get('rejections', [])):
            continue
        ok, _ = langue_ok(film, etat['langues'], r)
        if not ok:
            continue
        # home-cinema-v2-20261224, garde B-6 : jamais remplacer par une AUTRE édition (IMAX, longue, réalisateur, final cut, open matte)
        # sans accord du propriétaire ; ne peut que retirer des candidats.
        ed_avant, ed = etat.get('edition', edition_fine(etat.get('chemin', ''))), edition_fine(r['title'])
        passage = passage_edition(ed_avant, ed)
        if regle_v2('c2_edition_ordre') == 'actif':        # audit-expert-integration-20261224 (E2) : ne peut que retirer (« à choisir »)
            passage = passage_edition_v2(ed_avant, ed, r['quality']['quality']['name'], 'web' in (etat.get('qualite') or '').lower())
            if passage == 'a-choisir':
                DERNIERS_A_CHOISIR.append({'titre': r['title'], 'motif': f'édition {ed_avant} -> {ed}', 'rel': r})
        m6 = regle_v2('b6_editions')
        if regle_v2('b6_garde_edition') == 'actif' and passage != 'meme' and not (passage == 'montee' and m6 == 'actif'):
            continue
        tier, dv = tier_release(r)
        c = {'rel': r, 'tier': tier, 'dv': dv, 'audio': rang_audio_release(r['title']), 'score': r.get('customFormatScore', 0),
             'langue': preference_langue(film, r), 'debit': 0, 'edition': ed, 'gain_edition': 0,
             'doublage': cle_doublage(r)}
        if regle_v2('b1_son_servi') == 'actif':
            c['audio'] = audio_servi_release(film, r, c['audio'])
        if regle_v2('b5_debit_candidats') == 'actif' and 'remux' not in r['quality']['quality']['name'].lower():
            c['debit'] = int((r.get('size') or 0) / 2**30)      # B-5 : entre deux ENCODES du même film, le plus gros débit (jamais entre deux remux)
        # B-6 : montée d'édition (cinéma -> IMAX / longue) à palier égal ou supérieur, sans perdre de son : préférée (mode actif seulement)
        if passage == 'montee' and m6 == 'actif' and tier >= etat['tier'] and c['audio'] >= etat['audio']:
            c['gain_edition'] = 1
        sortie.append(c)
    # qualite-preuve-20261223 : a qualite egale (meme tier, meme son), la preference de langue des guides departage (MULTi/VOSTFR > VO > VF),
    # puis le score Radarr (echelle lexicographique : VFF > VFQ, groupes), puis les sources. Avant : les sources seules.
    # reprises-indexeur-20261225 : puis le doublage (VF2 > VFF > VF > VFQ), seulement à image, son, langue et débit égaux, avant le score Radarr.
    sortie.sort(key=lambda c: (c['tier'], c['gain_edition'], c['audio'], c['langue'], c['debit'], c.get('doublage', 0), c['score'],
                               c['rel'].get('seeders', 0)), reverse=True)
    return sortie

def audio_servi_release(film, r, rang_nom):
    """B-1 côté release : le nom ne dit le codec que d'une piste (en général la meilleure, la VO). Si la piste servie à un profil du foyer
    peut être une AUTRE langue (MULTi d'un dessin animé ou d'un animé : VF pour les Enfants), son codec est inconnu : on ne prête
    au candidat aucun son meilleur qu'« avec perte » (1), pour ne jamais créer un faux gain de son."""
    genres = {g.lower() for g in film.get('genres', [])}
    cand, _ = langues_candidat(r)
    if ('animation' in genres or 'anime' in genres) and len(cand - {'und', 'unk', ''}) >= 2:
        return min(rang_nom, 1)
    return rang_nom

def preference_langue(film, r):
    """qualite-preuve-20261223 : rang de langue d'une release (guides) : 2 MULTi ou VOSTFR (ou VF d'un film francais), 1 VO seule, 0 VF seule d'un titre etranger."""
    orig = code_langue((film.get('originalLanguage') or {}).get('name'))
    cand, inconnu = langues_candidat(r)
    if inconnu or not cand:
        cand = cand | {orig}
    if orig == 'fre':
        return 2 if 'fre' in cand else 0
    if ('fre' in cand and orig in cand) or re.search(r'\b(VOSTFR|SUBFRENCH)\b', r.get('title', ''), re.I) or etiquettes_nom(r.get('title', ''))['st_fr_seuls']:
        return 2
    return 1 if orig in cand else 0

# audit-expert-integration-20261224 (E1) : son de la piste servie. Objets : TrueHD Atmos (6), DTS:X (5), DD+ Atmos (2) ; sans perte : 3 et plus.
SON_OBJETS = {6, 5, 2}

def perte_son(avant, apres):
    """Motif si passer du rang de son `avant` au rang `apres` perd le sans-perte ou les objets ; None sinon (ou rang inconnu).
    TrueHD contre DTS-HD MA, 7.1 contre 5.1 : jamais une perte ni un gain (aucun écart sur cette barre)."""
    if avant is None or apres is None:
        return None
    if avant >= 3 and apres < 3:
        return 'sans perte -> avec perte'
    if avant in SON_OBJETS and apres not in SON_OBJETS:
        return 'objets (Atmos / DTS:X) -> sans objets'
    return None

HYBRIDES_CONFIANCE = RACINE + '/config/home-cinema/hybrides-confiance.json'   # LOT 3 (préparé) : {"groupes": [...], "verifies": [...]} ; absent = personne
HYBRIDES_CONFIANCE_FORCE = None      # tests : dict imposé

def hybrides_confiance():
    if HYBRIDES_CONFIANCE_FORCE is not None:
        return HYBRIDES_CONFIANCE_FORCE
    try:
        d = json.load(open(HYBRIDES_CONFIANCE))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}

def groupe_release(titre):
    m = re.search(r'-([A-Za-z0-9]+)(\.[a-z0-9]{2,4})?$', (titre or '').strip())
    return m.group(1) if m else ''

def master_justifie(etat):
    """Master du fichier POSSÉDÉ (fiche image) : 4 000 nits ou MaxCLL > 1 000 -> le Dolby Vision apporte quelque chose sur le C4.
    Pas de fiche, ou MaxCLL absent : on ne bloque pas sur le master (l'audit : « absent » compté comme 4 000)."""
    f = fiche_image('radarr', etat.get('fichier_id'), etat.get('taille'))
    if not f:
        return True
    l6 = f.get('l6') or {}
    mm = f.get('mastering_max') or l6.get('mastering_max')
    cll = l6.get('maxcll')
    if mm is None and cll is None:
        return True
    return (mm or 0) >= 4000 or (cll or 0) > 1000

def dv_sans_gain(c, etat):
    """E5 / E6 : motif si le gain de palier d'image du candidat n'est pas un gain visible ici ; None sinon."""
    q = ((c.get('rel') or {}).get('quality') or {}).get('quality', {}).get('name', '')
    if etat.get('dv') == '8' and c.get('dv') == '7-MEL':
        return 'P8 -> MEL : même image en TV-led (couche MEL vide)'
    if (c.get('dv') == '8' and 'remux' in q.lower() and 'remux' in (etat.get('qualite') or '').lower()
            and etat.get('dv') in ('aucun', None) and etat.get('tier', 0) < 72):
        conf = hybrides_confiance()
        titre = (c.get('rel') or {}).get('title', '')
        confiance = groupe_release(titre).lower() in {g.lower() for g in conf.get('groupes', [])} or titre in conf.get('verifies', [])
        if not (master_justifie(etat) and confiance):
            return 'hybride non vérifié contre le remux HDR10 du disque (master ou groupe non justifiés)'
    return None

def verdict_remplacement(c, etat):
    """('remplace' | 'a-choisir' | 'non', motif). « à choisir » : jamais automatique (affiché pour le propriétaire)."""
    # qualite-preuve-20261223 : un remux « P7 non precise » (92) n'est pas une preuve de gain sur un MEL MESURE (90) : il peut etre MEL aussi
    # (9 lus : 5 FEL, 4 MEL) ; on ne remplace pas a pile ou face, il faut un autre gain (son de 2 crans).
    tc = 90.0 if (c['tier'] == 92.0 and etat.get('tier') == 90.0) else c['tier']
    motif_dv = dv_sans_gain(c, etat) if regle_v2('c3_dv_selon_master') == 'actif' and tc > etat['tier'] else None
    if motif_dv:
        tc = etat['tier']            # compté au palier du fichier possédé : seul un vrai gain de son peut encore le justifier
    # home-cinema-v2-20261224 (B-6) : à palier égal, une montée d'édition voulue (cinéma -> IMAX / longue) sans perte de son est un gain
    gain = tc > etat['tier'] or (tc == etat['tier'] and (c['audio'] >= etat['audio'] + 2 or c.get('gain_edition', 0) > 0))
    if not gain:
        return ('a-choisir', motif_dv) if motif_dv else ('non', None)
    if regle_v2('c1_son_garde') == 'actif':
        p = perte_son(etat.get('audio'), c.get('audio'))
        if p and not exception_son(c, etat):
            return 'a-choisir', 'son servi perdu : ' + p
    return 'remplace', motif_dv

def exception_son(c, etat):
    """Réponses du propriétaire aux questions de goût de l'audit (24/12) : la garde du son cède seulement
    (1) devant un VRAI FEL, MESURÉ (lecture chez le débrideur, lot 2 : release['mesure']['dv'] == '7-FEL') quand le fichier possédé n'est pas FEL :
        un « FEL » de nom non vérifié ne compte pas ;
    (5) devant un WEB-DL Dolby Vision contre un ENCODE 4K du disque sans Dolby Vision (le streaming DV passe devant)."""
    rel = c.get('rel') or {}
    if (rel.get('mesure') or {}).get('dv') == '7-FEL' and c.get('dv') == '7-FEL' and etat.get('dv') != '7-FEL':
        return 'vrai FEL mesuré'
    q = (rel.get('quality') or {}).get('quality', {}).get('name', '').lower()
    qa = (etat.get('qualite') or '').lower()
    if 'web' in q and c.get('dv') not in ('aucun', None) and qa.startswith('bluray-2160') and etat.get('dv') in ('aucun', None):
        return 'WEB-DL Dolby Vision devant un encode 4K sans Dolby Vision (garder sur le disque : à signaler)'
    return None

def pistes_origine(pistes):
    """Réponse 2 du propriétaire (24/12) : « piste d'origine » = piste mono ou stéréo (2 canaux au plus) d'une langue qui a AUSSI un remix
    multicanal dans le même fichier. pistes : [{'codec', 'langue', 'canaux'}]. -> {langue}."""
    par = {}
    for p in pistes or []:
        par.setdefault(norm_langue(p.get('langue')), []).append(int(p.get('canaux') or 0))
    return {l for l, cs in par.items() if any(0 < c <= 2 for c in cs) and any(c > 2 for c in cs)}

def perd_piste_origine(avant, apres):
    """Vrai si une langue avait sa piste d'origine (mono / stéréo à côté du remix) et que la nouvelle version n'a plus de piste de 2 canaux au plus
    dans cette langue (réponse 2 : la piste techniquement meilleure est servie, mais la piste d'origine n'est jamais perdue)."""
    garde = pistes_origine(avant)
    courtes = {norm_langue(p.get('langue')) for p in apres or [] if 0 < int(p.get('canaux') or 0) <= 2}
    return bool(garde - courtes)

# ---------------------------------------------------------------- audit-expert-integration-20261224, LOT 2 : mesurer avant de prendre (c5_mesure_avant_prise)
def rang_piste(p):
    """Rang de son d'une piste MESURÉE (ffprobe : codec_name + profile, ex. « truehd Dolby TrueHD + Dolby Atmos », « dts DTS-HD MA + DTS:X »)."""
    return rang_audio([f"{p.get('codec') or ''} {p.get('profil') or ''}".replace('dts DTS-HD MA', 'dts-hd ma')])

def son_servi_mesure(film, pistes):
    """Son servi d'après les pistes RÉELLES : VO (langue d'origine) ; film français : VF ; animation avec VF : le pire de VO et VF
    (Parent et les Enfants, comme B-1). None si aucune piste."""
    if not pistes:
        return None
    orig = code_langue((film.get('originalLanguage') or {}).get('name'))
    par = {}
    for p in pistes:
        l = norm_langue(p.get('langue'))
        par[l] = max(par.get(l, 0), rang_piste(p))
    genres = {g.lower() for g in film.get('genres', [])}
    vo = par.get(orig, max(par.values()))
    if orig != 'fre' and ('animation' in genres or 'anime' in genres) and 'fre' in par:
        return min(vo, par['fre'])
    return par.get('fre', vo) if orig == 'fre' else vo

def cadre_variable(cadres):
    """Cadres mesurés (cropdetect, plusieurs positions) : True si l'image s'ouvre (≤ 2,0) ET se referme (≥ 2,2) : IMAX à cadre variable."""
    c = [x for x in cadres or [] if x]
    return bool(c) and min(c) <= 2.0 and max(c) >= 2.2

SEUIL_REMUX_MESURE = {2160: 30.0, 1080: 15.0}   # vague1-20261226 : copie de dv-cm.SEUIL_REMUX_MBITS (Mb/s vidéo) pour juger_mesure

def juger_mesure(film, c, m, etat, duree_possede=0, pistes_possede=None):
    """Décision sur la version MESURÉE chez le débrideur (lot 2). m = {duree, w, h, cadence, debit_video, dv, hdr, pistes, cadres}.
    -> (verdict 'remplace' | 'a-choisir' | 'non', motif, c mesuré). Le nom ne compte plus : palier et son recalculés sur la mesure."""
    if not m or m.get('erreur'):
        return 'non', 'mesure impossible (%s)' % ((m or {}).get('erreur') or 'aucune réponse'), c
    c = dict(c, rel=dict(c['rel'], mesure={'dv': m.get('dv')}))
    q = c['rel']['quality']['quality']['name']
    if abs((m.get('cadence') or 24) - 25.0) < 0.01 and not re.search(r'(?i)\b(pal|25fps)\b', c['rel']['title']):
        return 'non', 'cadence 25 i/s (film accéléré de 4 %)', c
    sans_perte = any(rang_piste(p) >= 3 for p in m.get('pistes') or [])
    # vague1-20261226 : « Remux » au nom mais débit MESURÉ trop bas pour un disque (même seuil que dv-cm : 30 Mb/s en 2160p, 15 en 1080p) :
    # palier d'un encode Blu-ray, comme b2 actif. Borne haute prudente : débit vidéo estimé + 1,5 Mb/s par piste (= débit total du fichier) ;
    # sous le seuil même ainsi, ce n'est pas un remux. Ne peut que RETIRER un remplacement (le candidat descend, rien n'est déclenché).
    dv_mes, h_mes = m.get('debit_video') or 0, m.get('h') or 0
    seuil = SEUIL_REMUX_MESURE.get(2160 if h_mes >= 1600 else 1080 if h_mes >= 1000 else 0)
    if 'remux' in q.lower() and seuil and dv_mes > 0 and dv_mes + 1.5 * len(m.get('pistes') or []) < seuil:
        q = re.sub(r'(?i)remux', 'Bluray', q)
        c['faux_remux_mesure'] = True
    if 'web' in q.lower() and (m.get('h') or 0) >= 1600 and (m.get('debit_video') or 0) >= 60 and sans_perte:
        q = 'Remux-2160p'                 # WEB-DL à plus de 60 Mb/s avec piste sans perte : niveau disque (les deux Spider-Man IMAX)
    c['tier'] = tier_fichier(m.get('h') or 0, q, m.get('dv') or 'aucun', m.get('hdr') or 'SDR')
    c['dv'] = m.get('dv') or 'aucun'
    s = son_servi_mesure(film, m.get('pistes'))
    if s is not None:
        c['audio'] = s
    if (m.get('h') or 0) >= 1600 and (m.get('hdr') or 'SDR') == 'SDR' and c['dv'] == 'aucun' and etat.get('tier') == 40.0 and (etat.get('audio') or 0) >= 3:
        return 'a-choisir', '2160p SDR contre remux 1080p sans perte (souvent un agrandissement)', c
    d = m.get('duree') or 0
    if duree_possede and d and abs(d - duree_possede) / duree_possede > 0.01:
        return 'a-choisir', 'durée différente (%d min contre %d) : autre montage' % (d // 60, duree_possede // 60), c
    if pistes_possede and perd_piste_origine(pistes_possede, m.get('pistes')):
        return 'a-choisir', "piste d'origine (mono / stéréo) perdue", c
    v, motif = verdict_remplacement(c, etat)
    return v, motif, c

def controle_son_apres(r, e):
    """audit-expert-integration-20261224 (E1, c1_son_controle_apres) : contrôle du SON après l'arrivée d'un remplacement (ligne `r` de la table
    remplacements, état `e` du nouveau fichier). Son d'avant : piste servie de l'ancien fichier (table des pistes) ; son promis : nom de la release ;
    son réel : meilleure piste du nouveau fichier (mediaInfo de Radarr : borne haute de la piste servie, donc jamais une fausse alerte).
    -> texte du problème, ou None. Les exceptions du propriétaire (vrai FEL mesuré, WEB-DL DV contre encode 4K sans DV) valent ici aussi."""
    reel = e.get('audio_meilleure', e.get('audio'))
    avant = audio_servi(entree_pistes(r['ancien_chemin'])) if r['ancien_chemin'] else None
    promis = rang_audio_release(r['release'] or '')
    pb = []
    p = perte_son(avant, reel)
    if p:
        fel = e.get('dv') == '7-FEL' and (r['ancien_dv'] or '') != '7-FEL'
        q5 = 'web' in (e.get('qualite') or '').lower() and e.get('dv') not in ('aucun', None, '?') and re.search(r'Bluray-2160p', r['ancien_chemin'] or '') \
            and (r['ancien_dv'] or 'aucun') == 'aucun'
        if not (fel or q5):
            pb.append(f'son servi perdu ({p})')
    if promis and reel is not None and reel < promis and perte_son(promis, reel):
        pb.append(f'son promis non obtenu (nom : rang {promis}, fichier : rang {reel})')
    return ' ; '.join(pb) or None

A_CHOISIR_VUS = DONNEES + '/a-choisir/vus.jsonl'

def noter_a_choisir(film, rel, motif):
    """Version « à choisir » vue pendant un passage (ameliorer, file-remux, audit du vendredi) : notée pour a-choisir.py, qui la lira chez le
    débrideur et la proposera au propriétaire dans la page. Sans hash : pas notée (rien ne pourrait être vérifié). Jamais d'exception."""
    if not (rel or {}).get('infoHash'):
        return
    try:
        os.makedirs(os.path.dirname(A_CHOISIR_VUS), exist_ok=True)
        with open(A_CHOISIR_VUS, 'a') as f:
            f.write(json.dumps({'quand': horodatage(), 'film_id': film['id'], 'tmdb': film.get('tmdbId'), 'titre': rel.get('title'),
                                'hash': rel['infoHash'].lower(), 'guid': rel.get('guid'), 'indexer_id': rel.get('indexerId'),
                                'indexeur': (rel.get('indexer') or '').replace(' (Prowlarr)', ''), 'qualite': rel['quality']['quality']['name'],
                                'res': rel['quality']['quality'].get('resolution') or 0, 'taille': rel.get('size') or 0, 'motif': motif},
                               ensure_ascii=False) + '\n')
    except (OSError, KeyError, TypeError):
        pass

def meilleur_que(c, etat):
    """Strictement meilleur que le fichier actuel : tier superieur, ou meme tier et audio superieur d'au moins 2 crans ;
    audit-expert-integration-20261224 : jamais au prix du son servi (c1), ni pour un Dolby Vision sans gain visible (c3)."""
    return verdict_remplacement(c, etat)[0] == 'remplace'

# ---------------------------------------------------------------- qualite-decisions-20261224 : rythme des remplacements « meilleure version »
# Décision D1 du propriétaire (24/12/2026) : 3 remplacements par NUIT (au lieu de 5 par 7 jours), partagés entre l'audit du vendredi et la file
# remux (même table `remplacements`), dans le budget de fond des indexeurs (budget_requetes(fond=True) : 150/h, 100/h de 17 h à 23 h) ;
# garde d'espace : aucun remplacement si le Trident a moins de `trident_libre_min_go` Go libres. Réglages : config/qualite/rythme.json
# (facultatif, ex. {"par_nuit": 3, "trident_libre_min_go": 300}). État de la garde (bilan du matin, sans notification) : rythme-etat.json.
RYTHME = DONNEES + '/rythme.json'
RYTHME_ETAT = DONNEES + '/rythme-etat.json'
RYTHME_DEFAUT = {'par_nuit': 3, 'trident_libre_min_go': 300}
TRIDENT = '/srv/media/trident'

def rythme():
    d = dict(RYTHME_DEFAUT)
    try:
        d.update({k: int(v) for k, v in json.load(open(RYTHME)).items() if k in d})
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return d

def debut_nuit(t=None):
    """Une « nuit » va de 12:00 à 12:00 (l'audit du vendredi 21:00 et la file remux de 03:10 sont la même nuit)."""
    t = t or maintenant()
    d = t.replace(hour=12, minute=0, second=0, microsecond=0)
    return d if t >= d else d - datetime.timedelta(days=1)

def remplacements_nuit(db, t=None):
    lim = debut_nuit(t).strftime('%Y-%m-%d %H:%M:%S')
    return db.execute("SELECT COUNT(*) FROM remplacements WHERE date>=? AND statut NOT IN ('annule','refuse')", (lim,)).fetchone()[0]

def seuil_arret_trident_go():
    """socle-20261224 (constat 5) : seuil d'ARRÊT commun du Trident (config/seuils-espace.json, scripts/seuils_espace.py) ; 300 si illisible."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        import seuils_espace
        return float(seuils_espace.trident_arret_go())
    except Exception:
        return 300.0

def garde_espace_trident(appelant, ecrire=True):
    """(ok, libre_go, seuil_go) ; écrit l'état pour le bilan du matin (une ligne, pas de notification). Trident illisible : refus.
    Seuil : celui de rythme.json, jamais en dessous du seuil d'arrêt commun (seuils-espace.json)."""
    seuil = max(rythme()['trident_libre_min_go'], seuil_arret_trident_go())
    try:
        if not os.path.ismount(TRIDENT):
            raise OSError('non monté')
        st = os.statvfs(TRIDENT)
        libre = st.f_bavail * st.f_frsize / 1e9
    except OSError:
        libre = -1.0
    ok = libre >= seuil
    if ecrire:
        try:
            try:
                e = json.load(open(RYTHME_ETAT))
            except (OSError, ValueError):
                e = {}
            e.update(quand=int(time.time()), appelant=appelant, libre_go=round(libre), seuil_go=seuil, bloque=not ok)
            if not ok:          # dernier blocage gardé (le bilan du matin le lit même si un passage suivant est passé)
                e['dernier_blocage'] = {'quand': int(time.time()), 'appelant': appelant, 'libre_go': round(libre), 'seuil_go': seuil}
            tmp = RYTHME_ETAT + '.tmp'
            json.dump(e, open(tmp, 'w'), ensure_ascii=False)
            os.replace(tmp, RYTHME_ETAT)
        except OSError:
            pass
    return ok, libre, seuil

# ---------------------------------------------------------------- socle-suite-20261224 (place) : garde d'espace des remplacements sur le BON disque
# Mesuré le 24/12 : le seul client de téléchargement est Decypharr, une nouvelle version arrive en LIEN vers le débrideur (0 octet) ; l'ancien
# fichier part dans la corbeille Radarr/Sonarr, /srv/media/library/.corbeille (pool, corbeille_jours() : 14 jours depuis le 25/12) : 148 anciens fichiers du Trident y sont.
# Un remplacement libère donc le Trident et remplit le WD : la garde regarde le pool (seuils-espace.json : pool.arret_remplacements_go,
# interrupteur remplacements.garde = « pool » | « trident » = règle d'avant). Même état pour le bilan (rythme-etat.json, champ disque).
POOL = '/srv/media/library'

def garde_espace_remplacement(appelant, ecrire=True, classe='qualite'):
    """(ok, libre_go, seuil_go) sur le disque qui reçoit vraiment les octets d'un remplacement. socle-coherence-20261224 : seuil selon la
    classe dans l'échelle unique du WD (qualite = montée, facultatif : 800 ; defaut = correction : 600)."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        import seuils_espace
        mode = seuils_espace.garde_remplacements()
        seuil = seuils_espace.pool_arret_go(classe)
    except Exception:
        mode, seuil = 'trident', 0.0
    if mode != 'pool':
        return garde_espace_trident(appelant, ecrire)
    try:
        if not os.path.ismount(POOL):
            raise OSError('non monté')
        st = os.statvfs(POOL)
        libre = st.f_bavail * st.f_frsize / 1e9
    except OSError:
        libre = -1.0
    ok = libre >= seuil
    if ecrire:
        try:
            try:
                e = json.load(open(RYTHME_ETAT))
            except (OSError, ValueError):
                e = {}
            e.update(quand=int(time.time()), appelant=appelant, libre_go=round(libre), seuil_go=seuil, bloque=not ok, disque='pool')
            if not ok:
                e['dernier_blocage'] = {'quand': int(time.time()), 'appelant': appelant, 'libre_go': round(libre), 'seuil_go': seuil, 'disque': 'pool'}
            tmp = RYTHME_ETAT + '.tmp'
            json.dump(e, open(tmp, 'w'), ensure_ascii=False)
            os.replace(tmp, RYTHME_ETAT)
        except OSError:
            pass
    return ok, libre, seuil

# ---------------------------------------------------------------- socle-suite-20261224 (constat 6) : plafond commun des remplacements par nuit
# scripts/plafond_nuit.py, réglé dans config/plafond-nuit.json ; deux appels par point d'envoi (avant / après le POST /release).
def _plafond():
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import plafond_nuit
    return plafond_nuit

def plafond_autoriser(file, genre, go=0, classe=None, titre=''):
    """(ok, raison) ; genre « film » ou « saison » (titre « Série Snn » : plusieurs épisodes d'une saison = une saison). Refus = quota
    passager. Module absent ou en panne : laisse passer."""
    try:
        return _plafond().autoriser(file, genre, go, classe, titre=titre)
    except Exception:
        return True, ''

def plafond_rendre(file):
    """erreurs-optimisation-20261225 (option A) : une file de montée n'a rien à monter cette nuit : elle rend sa part garantie."""
    try:
        _plafond().rendre_part(file)
    except Exception:
        pass

def plafond_noter(file, genre, go=0, titre='', classe=None):
    try:
        _plafond().noter(file, genre, go, titre, classe)
    except Exception:
        pass


# ---------------------------------------------------------------- intelligence-20261224 (suite 1) : ordre « regardé bientôt »
# Les files de qualité passent d'abord, À L'INTÉRIEUR d'une même classe, les titres que l'on va regarder bientôt
# (config/demandes/data/intelligence/anticiper/priorite.json, écrit par media-intelligence-jour à 06:05 et 17:05). Aucune règle de
# classement, aucun plafond ne change : seul l'ordre de passage bouge. Fichier absent, illisible, plus vieux que 36 h, ou interrupteur
# propositions.priorite_bientot_branchee = false dans config/intelligence/reglages.json : ordre d'avant, à l'identique.
PRIORITE_BIENTOT = RACINE + '/config/demandes/data/intelligence/anticiper/priorite.json'
REGLAGES_INTELLIGENCE = RACINE + '/config/intelligence/reglages.json'
BIENTOT_VALIDE_S = 36 * 3600
BIENTOT_LOIN = 10 ** 6
BIENTOT_FORCE = None            # essais : contenu simulé de priorite.json (l'interrupteur et la date ne sont alors pas lus)

def bientot(file):
    """{'ids': {id Radarr: rang} (ordre_par_file[file]), 'cles': {'film-<tmdb>' | 'serie-<tmdb>': rang}} ; vide = ordre d'avant."""
    vide = {'ids': {}, 'cles': {}}
    try:
        if BIENTOT_FORCE is not None:
            p = BIENTOT_FORCE
        else:
            try:
                r = json.load(open(REGLAGES_INTELLIGENCE))
            except (OSError, ValueError):
                r = {}
            if (r.get('propositions') or {}).get('priorite_bientot_branchee') is False:
                return vide
            p = json.load(open(PRIORITE_BIENTOT))
            if time.time() - float(p.get('maj') or 0) > BIENTOT_VALIDE_S:
                return vide
        ids = {}
        for n, i in enumerate((p.get('ordre_par_file') or {}).get(file) or []):
            ids.setdefault(int(i), n)
        cles = {}
        for n, t in enumerate(p.get('titres') or []):
            if isinstance(t, dict) and t.get('cle'):
                cles.setdefault(str(t['cle']), n)
        return {'ids': ids, 'cles': cles}
    except Exception:
        return vide

def rang_bientot(b, ident=None, cle=None):
    """Rang « bientôt » d'un titre (0 = le plus proche) ; BIENTOT_LOIN s'il n'est pas dans la liste (même valeur pour tous : ordre d'avant)."""
    if ident is not None and ident in b['ids']:
        return b['ids'][ident]
    if cle and cle in b['cles']:
        return len(b['ids']) + b['cles'][cle]
    return BIENTOT_LOIN
