#!/usr/bin/env python3
"""arte-telecharger.py (chantier arte-20261224) : file de téléchargement des documentaires ARTE vers /srv/media/library/documentaires-arte.

Ce qui est pris : le flux d'origine servi par ARTE à un navigateur sans connexion (HLS, 1080p au plus), SANS AUCUN RÉENCODAGE : yt-dlp
copie les segments, ffmpeg (dans le conteneur) et mkvmerge (sur la station) ne font que réunir les pistes dans un MKV (remux).
Langue (règle de la maison pour un documentaire) : VF si elle existe (piste française, ni « confort audio » ni audiodescription), sinon
VO avec sous-titres français par défaut ; tous les sous-titres français sont gardés (forcés, complets, sourds et malentendants), convertis
de WebVTT en SRT (texte). Nommage : Films/Titre (Année)/Titre (Année).mkv ou Séries/Série/Saison 01/Série - S01E04 - Titre.mkv, fiche .nfo,
poster.jpg et fanart.jpg pour Kodi.

Outil : yt-dlp ÉPINGLÉ dans l'image media-arte:actuel (scripts/arte/image ; mise à jour : scripts/arte/arte-image.sh), conteneur jetable :
utilisateur 985:966, système en lecture seule, aucune capacité, réseau « bridge » (Internet seulement), 1 cœur, 768 Mo, un seul dossier monté.

Gardes (avant chaque documentaire et toutes les 60 s pendant) : disque WD sain (disques-veille), aucune lecture en cours (Kodi par Samba,
media-stream, téléphone : > 300 ko/s), aucun transfert de la pile (déplacement, rapatriement, intégrité, sauvegarde…), heures creuses
(réglage « plages »), plafond du dossier (150 Go) et marge du disque (300 Go libres). Une garde qui tombe pendant un téléchargement
l'arrête proprement : il reprend au passage suivant là où il s'était arrêté (fragments déjà reçus gardés). Débit limité (2 Mo/s).

Demandes de la page : un petit fichier JSON par demande dans config/demandes/data/arte/demandes/ (format : plan/ARTE-20261224.md § 6.4),
relevé ici (et tout de suite par media-arte-demandes.path). Rien n'est jamais supprimé de la médiathèque par ce script.

Usage :
  arte-telecharger.py --simuler [--formats ID]      ce qui serait fait (file, gardes, place) ; --formats : pistes qui seraient prises (1 requête)
  arte-telecharger.py --relever                     relève seulement les demandes de la page (rapide, aucun téléchargement)
  arte-telecharger.py --appliquer [--max N] [--maintenant]   passage de la file (heures creuses sauf --maintenant ; gardes toujours)
  arte-telecharger.py --ajouter ID [--profil P]     met un programme en file (origine « manuel »)
  arte-telecharger.py --etat                        état de la file et du dossier (lecture seule)
  arte-telecharger.py --retour [--appliquer]        retour arrière : minuteries arrêtées et retirées, file mise de côté ; les documentaires
                                                    téléchargés restent en place (commande de suppression affichée, jamais lancée)
Codes : 0 fait (ou passage arrêté proprement par une garde), 1 échec d'un téléchargement, 2 usage.
"""
import fcntl, glob, json, os, re, shutil, subprocess, sys, threading, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arte_lib as A          # noqa: E402
import arte_indexeurs as I    # noqa: E402  (arte-mixte-20261224)

FILE = A.CONFIG + '/file.json'
GOUTS = A.CONFIG + '/gouts.json'
DEMANDES = A.DONNEES + '/demandes'
TRAITEES = A.CONFIG + '/demandes-traitees'
ETAT_PAGE = A.DONNEES + '/telechargements.json'
IMAGE = os.environ.get('ARTE_IMAGE', 'media-arte:actuel')
FAUX_OUTIL = os.environ.get('ARTE_FAUX_OUTIL')          # tests : remplace « docker run … media-arte » (yt-dlp / ffmpeg)
CONTENEUR = 'media-arte-dl'
ID_RE = re.compile(r'^(\d{6}-\d{3}-[A-Z]|RC-\d{6})$')
ACTIONS = ('telecharger', 'annuler', 'aime', 'pas-pour-moi', 'retirer-avis', 'chercher', 'prendre')   # chercher / prendre : arte-mixte
IND_RE = re.compile(r'^IND-[0-9a-f]{10}$')                 # élément « Introuvables sur ARTE » (titre libre)
INTROUVABLES = A.DONNEES + '/introuvables.json'
LANGUES_MKV = {'fr': 'fr', 'de': 'de', 'en': 'en', 'es': 'es', 'it': 'it', 'pl': 'pl', 'mul': 'mul'}
NOMS_LANGUES = {'fr': 'Français', 'de': 'Allemand', 'en': 'Anglais', 'es': 'Espagnol', 'it': 'Italien', 'pl': 'Polonais', 'mul': 'Version originale'}
SERIE_MAX_EPISODES = 30


# ------------------------------------------------------------------------------------------------ file (verrou court)
class Verrou:
    def __init__(self, nom, bloquant=True):
        os.makedirs(A.CONFIG, exist_ok=True)
        self.f = open(A.CONFIG + '/' + nom, 'a+')
        self.bloquant = bloquant
        self.tenu = False

    def __enter__(self):
        try:
            fcntl.flock(self.f, fcntl.LOCK_EX | (0 if self.bloquant else fcntl.LOCK_NB))
            self.tenu = True
        except BlockingIOError:
            self.tenu = False
        return self

    def __exit__(self, *a):
        if self.tenu:
            fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


def lire_file():
    f = A.lire_json(FILE, None) or {}
    f.setdefault('version', 1)
    f.setdefault('elements', [])
    f.setdefault('auto', {})
    return f


def modifier_file(fn):
    """Lecture-modification-écriture de file.json sous verrou court ; fn(file) -> valeur rendue."""
    with Verrou('file.lock'):
        f = lire_file()
        r = fn(f)
        A.ecrire_json(FILE, f, proprio=False)
    return r


def element(f, pid):
    return next((x for x in f['elements'] if x['id'] == pid), None)


def maj_element(pid, **champs):
    def fn(f):
        x = element(f, pid)
        if x is not None:
            x.update(champs)
            x['maj'] = A.iso()
        return x
    return modifier_file(fn)


def ajouter(f, pid, profil, origine, titre=None):
    x = element(f, pid)
    if x and x['etat'] in ('en-file', 'en-cours', 'attente', 'telecharge'):
        return x, False
    if x:
        f['elements'].remove(x)
    x = {'id': pid, 'titre': titre, 'profil': profil, 'origine': origine, 'etat': 'en-file', 'demande_le': A.iso(), 'essais': 0,
         'maj': A.iso()}
    f['elements'].append(x)
    return x, True


# ------------------------------------------------------------------------------------------------ demandes de la page
def gouts_avis(gouts, profil, pid, action, catalogue):
    g = gouts.setdefault(profil, {'aime': [], 'pas_pour_moi': [], 'themes': {}})
    for k in ('aime', 'pas_pour_moi'):
        if pid in g.setdefault(k, []):
            g[k].remove(pid)
    e = (catalogue.get('programmes') or {}).get(pid) or {}
    if action == 'aime':
        g['aime'].append(pid)
    elif action == 'pas-pour-moi':
        g['pas_pour_moi'].append(pid)
    th = {}
    for i in g['aime']:
        t = ((catalogue.get('programmes') or {}).get(i) or {}).get('theme') or (g.get('themes_ids') or {}).get(i)
        if t:
            th[t] = th.get(t, 0) + 1
    g.setdefault('themes_ids', {})
    if e.get('theme'):
        g['themes_ids'][pid] = e['theme']
    for i, t in (g.get('telecharges_themes') or {}).items():
        th[t] = th.get(t, 0) + .5
    g['themes'] = th


def id_introuvable(titre, annee=None):
    import hashlib
    return 'IND-' + hashlib.sha1(('%s|%s' % (I.norm(titre), annee or '')).encode()).hexdigest()[:10]


def relever(appliquer=True, journal=print):
    """Demandes de la page -> file / goûts. Fichier invalide : mis de côté avec la raison. Retourne le nombre traité."""
    fichiers = sorted(f for f in glob.glob(DEMANDES + '/*.json') if not f.endswith('.tmp'))
    if not fichiers:
        return 0
    catalogue = A.lire_json(A.DONNEES + '/catalogue.json', {}) or {}
    profils = {p['id'] for p in (A.lire_json(A.PILE + '/config/demandes/data/profils/profils.json', {}) or {}).get('profils') or []} or {'parent'}
    traites, avis = [], False
    for chemin in fichiers:
        raison, d = None, None
        try:
            if os.path.getsize(chemin) > 4096:
                raise ValueError('fichier trop gros')
            d = json.load(open(chemin, encoding='utf-8'))
            if not isinstance(d, dict):
                raise ValueError('objet attendu')
            act, pid, prof = d.get('action'), str(d.get('id') or ''), d.get('profil') or 'parent'
            if act not in ACTIONS:
                raise ValueError('action inconnue')
            if act == 'chercher':                    # « Introuvables sur ARTE » : titre libre (+ année facultative)
                t = str(d.get('titre') or '').strip()
                if not 2 <= len(t) <= 120 or any(ord(c) < 32 for c in t):
                    raise ValueError('titre invalide')
                if d.get('annee') not in (None, '') and not re.match(r'^(19|20)\d{2}$', str(d.get('annee'))):
                    raise ValueError('année invalide')
            elif act == 'prendre':                   # choix d'une version trouvée pour un introuvable
                if not (IND_RE.match(pid) or ID_RE.match(pid)) or not re.match(r'^[0-9a-f]{40}$', str(d.get('hash') or '')):
                    raise ValueError('choix invalide')
            elif not ID_RE.match(pid) and not (act == 'annuler' and IND_RE.match(pid)):
                raise ValueError('identifiant ARTE invalide')
            if prof not in profils:
                raise ValueError('profil inconnu')
        except (OSError, ValueError) as e:
            raison = str(e)
        traites.append((chemin, d, raison))
    if not appliquer:
        for chemin, d, raison in traites:
            journal('demande %s : %s' % (os.path.basename(chemin), raison or d))
        return len(traites)
    gouts = A.lire_json(GOUTS, {}) or {}

    def fn(f):
        nonlocal avis
        for chemin, d, raison in traites:
            if raison:
                continue
            act, pid, prof = d['action'], str(d.get('id') or ''), d.get('profil') or 'parent'
            e = (catalogue.get('programmes') or {}).get(pid) or {}
            if act == 'telecharger' and (element(f, pid) or {}).get('etat') == 'choix':   # « garder la version ARTE »
                element(f, pid).update(etat='en-file', source='arte', choix_fait=True, maj=A.iso(),
                                       raison_source='version du site ARTE choisie sur la page (un autre montage était proposé)')
                journal('version ARTE choisie pour %s' % pid)
            elif act == 'telecharger':
                x, nouveau = ajouter(f, pid, prof, 'page', e.get('titre'))
                journal('demande de la page : %s %s (%s)' % (pid, e.get('titre') or '', 'mis en file' if nouveau else 'déjà ' + x['etat']))
            elif act == 'chercher':
                titre = re.sub(r'\s+', ' ', d['titre'].strip())
                iid = id_introuvable(titre, d.get('annee'))
                x = element(f, iid)
                if not x or x['etat'] in ('annule', 'echec', 'refuse'):
                    if x:
                        f['elements'].remove(x)
                    f['elements'].append({'id': iid, 'titre': titre, 'annee': int(d['annee']) if d.get('annee') else None, 'profil': prof,
                                          'origine': 'page', 'etat': 'a-chercher', 'source': 'indexeur', 'demande_le': A.iso(),
                                          'essais': 0, 'maj': A.iso()})
                journal('recherche « Introuvables sur ARTE » demandée : %s « %s »' % (iid, titre))
            elif act == 'prendre':
                x = element(f, pid)
                montages = {v['hash']: v for v in (x or {}).get('autre_montage') or [] if v.get('hash')}
                versions = {v['hash']: v for v in (x or {}).get('versions') or []}
                if x and x['etat'] == 'choix' and d['hash'] in montages:          # autre montage d'un programme ARTE, choisi par jmorin
                    v = montages[d['hash']]
                    x.update(etat='en-file', source='indexeur', choix_fait=True, montage=True, maj=A.iso(), essais=0, erreur=None,
                             indexeur={'hash': v['hash'], 'titre': v['titre'], 'taille': v.get('taille'), 'qualite': v.get('qualite'),
                                       'mesure': {'duree_s': v.get('duree_s')}},
                             raison_source='autre montage choisi sur la page : ' + (v.get('gain') or ''))
                    journal('autre montage choisi pour %s : %s' % (pid, v.get('titre')))
                elif x and x['etat'] in ('trouve', 'attente', 'echec') and d['hash'] in versions:
                    x.update(etat='en-file', choix_hash=d['hash'], maj=A.iso(), essais=0, erreur=None)
                    journal('version choisie pour %s : %s' % (pid, versions[d['hash']].get('titre')))
                else:
                    journal('choix ignoré pour %s (élément ou version inconnus)' % pid)
            elif act == 'annuler':
                x = element(f, pid)
                if x and x['etat'] in ('en-file', 'attente', 'echec', 'refuse', 'a-chercher', 'trouve', 'choix'):
                    x['etat'], x['maj'] = 'annule', A.iso()
                elif x and x['etat'] == 'en-cours':
                    x['annuler'] = True               # le passage en cours l'arrête à la prochaine vérification (60 s)
                journal('annulation demandée : %s' % pid)
            else:
                gouts_avis(gouts, prof, pid, act, catalogue)
                avis = True
    modifier_file(fn)
    if avis:
        A.ecrire_json(GOUTS, gouts, proprio=False)
    os.makedirs(TRAITEES, exist_ok=True)
    for chemin, d, raison in traites:
        dest = '%s/%s-%s%s' % (TRAITEES, time.strftime('%Y%m%d-%H%M%S'), os.path.basename(chemin), '.rejetee' if raison else '')
        try:
            shutil.move(chemin, dest)
        except OSError:
            pass
        if raison:
            journal('demande rejetée %s : %s' % (os.path.basename(chemin), raison))
    for vieux in sorted(glob.glob(TRAITEES + '/*'))[:-300]:
        os.remove(vieux)
    return len(traites)


# ------------------------------------------------------------------------------------------------ outil isolé (conteneur)
def commande_outil(args, travail=None, reseau=True, entree='yt-dlp'):
    if FAUX_OUTIL:
        env_travail = ['--travail-hote', travail] if travail else []
        return [sys.executable, '-I', FAUX_OUTIL, entree] + env_travail + args
    c = ['docker', 'run', '--rm', '--name', CONTENEUR if entree == 'yt-dlp' and travail else CONTENEUR + '-%d' % os.getpid(),
         '--user', '%d:%d' % (A.UID, A.GID), '--read-only', '--tmpfs', '/tmp:size=64m', '--cap-drop', 'ALL',
         '--security-opt', 'no-new-privileges:true', '--cpus', '1', '--cpu-shares', '128', '--memory', '768m', '--pids-limit', '128',
         '--log-driver', 'none']
    c += ['--network', 'bridge', '--dns', '1.1.1.1'] if reseau else ['--network', 'none']
    if travail:
        c += ['-v', '%s:/travail' % travail]
    if entree != 'yt-dlp':
        c += ['--entrypoint', entree]
    return c + [IMAGE] + args


def infos_ytdlp(pid):
    url = 'https://www.arte.tv/fr/videos/%s/' % pid
    r = subprocess.run(commande_outil(['--no-warnings', '--no-cache-dir', '--no-playlist', '-J', url]), capture_output=True, text=True,
                       timeout=180)
    if r.returncode != 0:
        raise RuntimeError('yt-dlp : ' + (r.stderr.strip().splitlines() or ['échec'])[-1][:200])
    return json.loads(r.stdout)


def code_version(url):
    m = re.search(r'_aud_([A-Z\[\]]+)-([A-Z]{3})_', url or '')
    return (m.group(1), m.group(2)) if m else (None, None)


def choisir_formats(info, regl):
    """Pistes prises : {video, audio {id, langue, nom, version}, sous_titres [{cle, langue, nom, force, defaut}], taille, decision}
    ou {refus: raison}. Aucune piste n'est réencodée."""
    fmts = info.get('formats') or []
    videos = [f for f in fmts if f.get('vcodec') not in (None, 'none') and f.get('height')]
    if not videos:
        return {'refus': 'aucune piste vidéo'}
    pref = 'hev' if regl.get('codec_prefere', 'hevc') == 'hevc' else 'avc'
    videos.sort(key=lambda f: (f.get('height') or 0, (f.get('vcodec') or '').startswith(pref), f.get('tbr') or 0), reverse=True)
    v = videos[0]
    audios = []
    for f in fmts:
        if f.get('vcodec') != 'none' or f.get('acodec') == 'none':      # pistes audio seules (HLS ARTE : vcodec « none »)
            continue
        code, lang3 = code_version(f.get('url'))
        ca = (f.get('url') or '').endswith('_CA.m3u8') or 'confort' in (f.get('format_id') or '')
        ad = (code or '').endswith('AUD') or 'audiodescription' in (f.get('format_id') or '')
        audios.append({'id': f['format_id'], 'langue': f.get('language') or 'und', 'code': code, 'ca': ca, 'ad': ad})
    propres = [a for a in audios if not a['ca'] and not a['ad']]
    vf = [a for a in propres if a['code'] in ('VF', 'VOF') or (a['code'] is None and a['langue'] == 'fr')]
    vo = [a for a in propres if (a['code'] or '').startswith('VO') and a['code'] != 'VOF']
    subs = info.get('subtitles') or {}
    fr = {k: v for k, v in subs.items() if k == 'fr' or k.startswith('fr-')}
    st = []
    if vf:
        a, decision = vf[0], 'VF'
        for cle in sorted(fr, key=lambda k: {'fr-forced': 0, 'fr': 1, 'fr-acc': 2}.get(k, 3)):
            st.append({'cle': cle, 'langue': 'fr', 'force': cle == 'fr-forced', 'defaut': cle == 'fr-forced',
                       'nom': {'fr-forced': 'Français (passages en langue étrangère)', 'fr': 'Français (complets)',
                               'fr-acc': 'Français (sourds et malentendants)'}.get(cle, 'Français')})
    elif vo and fr:
        a, decision = vo[0], 'VO sous-titrée français'
        premier = 'fr' if 'fr' in fr else sorted(fr)[0]
        for cle in sorted(fr, key=lambda k: {'fr': 0, 'fr-acc': 1, 'fr-forced': 2}.get(k, 3)):
            st.append({'cle': cle, 'langue': 'fr', 'force': False, 'defaut': cle == premier,
                       'nom': {'fr': 'Français (complets)', 'fr-acc': 'Français (sourds et malentendants)',
                               'fr-forced': 'Français (passages)'}.get(cle, 'Français')})
    else:
        return {'refus': 'ni VF ni sous-titres français (règle de la maison)'}
    duree = info.get('duration') or 0
    taille = int(((v.get('tbr') or 2500) + 160) * 1000 / 8 * duree * 1.05)
    lang = a['langue'] if a['langue'] in LANGUES_MKV else 'und'
    return {'video': {'id': v['format_id'], 'codec': v.get('vcodec'), 'hauteur': v.get('height'), 'largeur': v.get('width'),
                      'debit_k': round(v.get('tbr') or 0), 'images_s': v.get('fps')},
            'audio': {'id': a['id'], 'langue': lang, 'version': a['code'], 'nom': ('Français' if decision == 'VF' else
                      'VO ' + NOMS_LANGUES.get(lang, lang)) + ' (ARTE)'},
            'sous_titres': st, 'taille_estimee': taille, 'decision': decision, 'duree_s': duree,
            'autres_audio': [x['code'] or x['langue'] for x in audios if x['id'] != a['id']]}


# ------------------------------------------------------------------------------------------------ entrée complète d'un programme
def entree_programme(pid, cli, catalogue, cache):
    e = dict((catalogue.get('programmes') or {}).get(pid) or {})
    d = cache.get(pid)
    if not e or not d:
        page = cli.json(f'{A.EMAC}/programs/{pid}/')
        d = A.details_de_programme(page) or {}
        cache[pid] = dict(d, lu_le=A.iso())
        if not e:
            for z in page.get('zones') or []:
                for it in (z.get('content') or {}).get('data') or []:
                    if it.get('programId') != pid:
                        continue
                    x = A.entree_de_teaser(dict(it, genre={'id': A.GENRE_DOCUMENTAIRE}), 'DOR', '', A.iso())
                    if x and (not e or (x.get('episode') and not e.get('episode'))):
                        ep = e.get('episode')
                        e = dict(e, **x) if e else x
                        if ep and not x.get('episode'):
                            e['episode'] = ep
    for k, v in (d or {}).items():
        if v is not None and k != 'lu_le':
            e[k] = v
    if e.get('episode') and e.get('serie'):
        e['type'] = 'episode'
    elif e.get('type') == 'episode' and not e.get('serie'):
        e['type'] = 'unitaire'
    return e


def episodes_de_collection(rc, cli):
    page = cli.json(f'{A.EMAC}/collections/{rc}/')
    ids = []
    for z in page.get('zones') or []:
        if not (z.get('code') or '').startswith('collection_videos'):
            continue
        for it in (z.get('content') or {}).get('data') or []:
            if (it.get('kind') or {}).get('code') == 'SHOW' and it.get('programId') and (it.get('availability') or {}).get('hasVideoStreams'):
                ids.append(it['programId'])
    return ids[:SERIE_MAX_EPISODES]


# ------------------------------------------------------------------------------------------------ gardes
def gardes(regl, maintenant_force=False, lecture=True):
    if not maintenant_force and not A.dans_plages(regl.get('plages')):
        return 'hors des heures creuses (%s)' % ', '.join(regl.get('plages') or [])
    for f in (A.garde_disques, A.transfert_en_cours) + ((A.lecture_en_cours,) if lecture else ()):
        r = f()
        if r:
            return r
    return None


def place(regl, besoin=0):
    utilise = A.taille_dossier(A.BIBLIO) if os.path.isdir(A.BIBLIO) else 0
    plafond = float(regl['plafond_go'] if regl.get('plafond_go') is not None else 150) * 1e9
    libre = A.libre_octets(os.path.dirname(A.BIBLIO)) or 0
    marge = A.marge_go(regl) * 1e9                          # échelle commune du WD (seuils_espace, classe « qualite »)
    if utilise + besoin > plafond:
        return 'plafond du dossier atteint (%.1f Go utilisés + %.1f Go prévus > %d Go)' % (utilise / 1e9, besoin / 1e9, plafond / 1e9), utilise, libre
    if libre - besoin < marge:
        return 'place du disque : il resterait %.0f Go (< %d Go de marge)' % ((libre - besoin) / 1e9, marge / 1e9), utilise, libre
    return None, utilise, libre


# ------------------------------------------------------------------------------------------------ téléchargement (reprise possible)
def telecharger(pid, choix, travail, regl, surveiller, journal=print):
    """yt-dlp dans le conteneur ; surveiller() -> raison d'arrêt ou None (appelée toutes les 60 s). Retour (ok, raison)."""
    os.makedirs(travail, exist_ok=True)
    A.proprio_media(travail)
    url = 'https://www.arte.tv/fr/videos/%s/' % pid
    cles = ','.join(s['cle'] for s in choix['sous_titres'])
    args = ['--no-warnings', '--no-cache-dir', '--no-playlist', '--newline', '--continue', '--no-mtime',
            '-f', '%s+%s' % (choix['video']['id'], choix['audio']['id']), '--merge-output-format', 'mkv',
            '--limit-rate', str(regl.get('debit_max') or '2M'), '-N', '1', '--retries', '10', '--fragment-retries', '20',
            '--socket-timeout', '30', '-o', '/travail/video.%(ext)s']
    if cles:
        args += ['--write-subs', '--sub-langs', cles, '--sub-format', 'vtt']
    p = subprocess.Popen(commande_outil(args + [url], travail=travail), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    arret = {'raison': None}
    fini = threading.Event()

    def veille():
        while not fini.wait(60):
            r = surveiller()
            if r:
                arret['raison'] = r
                journal('arrêt demandé (%s) : %s' % (pid, r))
                if FAUX_OUTIL:
                    p.terminate()
                else:
                    subprocess.run(['docker', 'stop', '-t', '10', CONTENEUR], capture_output=True, timeout=60)
                return
    t = threading.Thread(target=veille, daemon=True)
    t.start()
    dernier, phase, derniere_maj = '', 0, 0
    for ligne in p.stdout:
        ligne = ligne.strip()
        if ligne.startswith('[download] Destination:'):           # vidéo puis audio (les sous-titres ne comptent pas)
            if '.f%s.' % choix['video']['id'] in ligne:
                phase = 1
            elif '.f%s.' % choix['audio']['id'] in ligne:
                phase = 2
        m = re.match(r'\[download\]\s+([\d.]+)%', ligne)
        if m and time.monotonic() - derniere_maj > 30:
            pc = float(m.group(1))
            total = (pc if phase <= 1 else 100) * .85 + (pc if phase >= 2 else 0) * .15
            maj_element(pid, progression=round(min(total, 99), 1))
            derniere_maj = time.monotonic()
        if ligne and not ligne.startswith('[download]'):
            dernier = ligne
    code = p.wait()
    fini.set()
    if arret['raison']:
        return False, arret['raison']
    if code != 0:
        return False, 'yt-dlp code %d : %s' % (code, dernier[:200])
    if not os.path.exists(travail + '/video.mkv'):
        return False, 'fichier fusionné absent'
    return True, None


def assembler(travail, choix, e, sortie):
    """Sous-titres WebVTT -> SRT, puis mkvmerge : pistes nommées, langue, défaut et forcé. Copie pure (remux)."""
    cmd = ['nice', '-n', '19', 'ionice', '-c3', 'mkvmerge', '-q', '-o', sortie, '--title', e.get('titre_fichier') or e.get('titre') or '',
           '--no-global-tags',
           '--language', '1:' + choix['audio']['langue'], '--track-name', '1:' + choix['audio']['nom'],
           '--default-track-flag', '0:yes', '--default-track-flag', '1:yes', travail + '/video.mkv']
    pistes = []
    for s in choix['sous_titres']:
        vtt = '%s/video.%s.vtt' % (travail, s['cle'])
        if not os.path.exists(vtt):
            continue
        srt, n = A.vtt_vers_srt(open(vtt, encoding='utf-8', errors='replace').read())
        if n == 0:
            continue
        f = '%s/st.%s.srt' % (travail, s['cle'])
        open(f, 'w', encoding='utf-8').write(srt)
        cmd += ['--sub-charset', '0:UTF-8', '--language', '0:' + s['langue'], '--track-name', '0:' + s['nom'],
                '--default-track-flag', '0:' + ('yes' if s['defaut'] else 'no'), '--forced-display-flag', '0:' + ('yes' if s['force'] else 'no'), f]
        pistes.append(dict(s, lignes=n))
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if r.returncode not in (0, 1):            # 1 = avertissements seulement
        raise RuntimeError('mkvmerge : ' + (r.stdout + r.stderr).strip()[-300:])
    return pistes


def mesurer(fichier):
    """mkvmerge -J : durée, pistes (codec, langue, nom, défaut, forcé), taille."""
    r = subprocess.run(['mkvmerge', '-J', fichier], capture_output=True, text=True, timeout=120)
    j = json.loads(r.stdout)
    duree = (j.get('container') or {}).get('properties', {}).get('duration')
    pistes = []
    for t in j.get('tracks') or []:
        p = t.get('properties') or {}
        pistes.append({'type': t.get('type'), 'codec': t.get('codec'), 'langue': p.get('language_ietf') or p.get('language'),
                       'nom': p.get('track_name'), 'defaut': p.get('default_track'), 'force': p.get('forced_track'),
                       'dimensions': p.get('pixel_dimensions'), 'canaux': p.get('audio_channels'), 'frequence': p.get('audio_sampling_frequency')})
    return {'duree_s': round(duree / 1e9, 1) if duree else None, 'pistes': pistes, 'taille': os.path.getsize(fichier)}


def lisible(fichier, duree):
    """Décodage réel de 5 s au début, au milieu et à la fin (ffmpeg du conteneur, sans réseau, lecture seule). {position: 'ok'|erreur}."""
    res = {}
    d = os.path.dirname(fichier)
    for nom, pos in (('debut', 5), ('milieu', max(0, duree / 2)), ('fin', max(0, duree - 15))):
        args = ['-v', 'error', '-ss', '%.1f' % pos, '-i', '/travail/' + os.path.basename(fichier), '-t', '5', '-map', '0:v:0', '-map', '0:a:0',
                '-f', 'null', '-']
        if FAUX_OUTIL:
            cmd = commande_outil(args, travail=d, reseau=False, entree='ffmpeg')
        else:
            cmd = ['docker', 'run', '--rm', '--network', 'none', '--user', '%d:%d' % (A.UID, A.GID), '--read-only', '--cap-drop', 'ALL',
                   '--security-opt', 'no-new-privileges:true', '--cpus', '1', '--memory', '512m', '--log-driver', 'none',
                   '-v', '%s:/travail:ro' % d, '--entrypoint', 'ffmpeg', IMAGE] + args
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        err = (r.stderr or '').strip()
        res[nom] = 'ok' if r.returncode == 0 and not err else ('code %d : %s' % (r.returncode, err[:160]))
    return res


def poser_images(cli, e, dossier, base, serie_dossier=None):
    """Film : poster.jpg + fanart.jpg (image 16/9 d'ARTE : pas d'affiche verticale servie). Épisode : <base>-thumb.jpg ;
    série : poster.jpg + fanart.jpg du dossier de la série s'ils manquent."""
    if not e.get('image_grande'):
        return
    try:
        b = cli.brut(e['image_grande'], image=True)
    except A.Refus:
        return
    if b[:2] != b'\xff\xd8':
        return
    cibles = [os.path.join(dossier, 'poster.jpg'), os.path.join(dossier, 'fanart.jpg')] if not serie_dossier else \
        [os.path.join(dossier, base + '-thumb.jpg')] + [os.path.join(serie_dossier, n) for n in ('poster.jpg', 'fanart.jpg')
                                                         if not os.path.exists(os.path.join(serie_dossier, n))]
    for f in cibles:
        with open(f, 'wb') as fh:
            fh.write(b)
        os.chmod(f, 0o644)
        A.proprio_media(f)


def creer_dossiers(chemin):
    """Crée les dossiers manquants sous BIBLIO, propriétaire media (985:966), 0755."""
    rel = os.path.relpath(chemin, A.BIBLIO)
    cur = A.BIBLIO
    if not os.path.isdir(cur):
        os.makedirs(cur, exist_ok=True)
        os.chmod(cur, 0o755)
        A.proprio_media(cur)
    for part in rel.split(os.sep):
        if part in ('.', ''):
            continue
        cur = os.path.join(cur, part)
        if not os.path.isdir(cur):
            os.mkdir(cur)
            os.chmod(cur, 0o755)
            A.proprio_media(cur)


def traiter(x, cli, regl, catalogue, cache, maintenant_force, journal):
    pid = x['id']
    if IND_RE.match(pid):                                   # arte-mixte : rayon « Introuvables sur ARTE »
        return traiter_introuvable(x, cli, regl, catalogue, maintenant_force, journal)
    e = entree_programme(pid, cli, catalogue, cache)
    if not e.get('titre'):
        return 'echec', 'programme introuvable sur arte.tv'
    fin = A.lire_date(e.get('fin'))
    if fin and fin <= A.maintenant():
        return 'refuse', 'plus disponible sur ARTE (fin des droits passée)'
    if regl.get('seulement_telechargeable_app') and e.get('telechargeable_app') is False:
        return 'refuse', "ARTE ne propose pas ce programme au téléchargement dans son application (réglage « seulement_telechargeable_app »)"
    info = infos_ytdlp(pid)
    choix = choisir_formats(info, regl)
    if choix.get('refus'):
        return 'refuse', choix['refus']
    # arte-mixte-20261224 : la version d'un indexeur n'est prise que si elle est MESURÉE meilleure (une seule comparaison par élément)
    mx = regl.get('mixte') or {}
    if mx.get('actif') and not x.get('source'):
        x = comparer_sources(x, e, choix, regl, journal)
        if not x.get('source'):                             # budget commun des indexeurs atteint : comparaison au passage suivant
            return 'differe', 'budget des indexeurs atteint : comparaison des sources au passage suivant'
    if x.get('source') == 'indexeur':
        return traiter_indexeur(x, e, cli, regl, catalogue, maintenant_force, journal, ref=I.qualite_site(choix))
    # autre montage nettement meilleur (durée différente) : jmorin choisit sur la page, sauf si les droits ARTE finissent dans 7 jours
    if x.get('autre_montage') and not x.get('choix_fait'):
        fin = A.lire_date(e.get('fin'))
        if not fin or (fin - A.maintenant()).days >= 7:
            return 'choix', 'un autre montage nettement meilleur existe (%s) : à choisir sur la page' % x['autre_montage'][0].get('qualite')
    raison, utilise, libre = place(regl, choix['taille_estimee'])
    if raison:
        return 'attente', raison
    dossier_rel, base, nature = A.chemins_kodi(e)
    maj_element(pid, etat='en-cours', titre=e.get('titre'), decision=choix['decision'], taille_estimee=choix['taille_estimee'],
                chemin=dossier_rel + '/' + base + '.mkv', progression=x.get('progression') or 0)
    travail = os.path.join(A.TRAVAIL, pid)
    journal('téléchargement %s « %s » : %s %sp %s %d kb/s, audio %s, %d sous-titre(s), ~%.2f Go'
            % (pid, e.get('titre'), choix['decision'], choix['video']['hauteur'], choix['video']['codec'], choix['video']['debit_k'],
               choix['audio']['version'], len(choix['sous_titres']), choix['taille_estimee'] / 1e9))

    def surveiller():
        f = lire_file()
        y = element(f, pid) or {}
        if y.get('annuler'):
            return 'annulé depuis la page'
        return gardes(regl, maintenant_force)
    ok, raison = telecharger(pid, choix, travail, regl, surveiller, journal)
    if not ok:
        y = element(lire_file(), pid) or {}
        if y.get('annuler'):
            shutil.rmtree(travail, ignore_errors=True)
            return 'annule', 'annulé depuis la page'
        return ('attente' if not raison.startswith('yt-dlp') else 'echec'), raison
    e['titre_fichier'] = base
    sortie_tmp = os.path.join(travail, 'final.mkv')
    if os.path.exists(sortie_tmp):
        os.remove(sortie_tmp)
    pistes_st = assembler(travail, choix, e, sortie_tmp)
    m = mesurer(sortie_tmp)
    attendu = choix['duree_s'] or e.get('duree_s') or 0
    if not m['duree_s'] or (attendu and abs(m['duree_s'] - attendu) > max(30, attendu * .02)):
        return 'echec', 'durée inattendue (%s s pour %s s annoncées)' % (m['duree_s'], attendu)
    lect = lisible(sortie_tmp, m['duree_s'])
    if any(v != 'ok' for v in lect.values()):
        return 'echec', 'lecture imparfaite : %s' % lect
    return ranger(x, e, cli, catalogue, travail, sortie_tmp, dossier_rel, base, nature, m, lect, journal,
                  choix={k: choix[k] for k in ('video', 'audio', 'decision', 'autres_audio')}, pistes_st=pistes_st,
                  source='arte', qualite='%dp %s %.1f Mb/s, son AAC stéréo 128 kb/s (%s)' % (
                      choix['video']['hauteur'], 'H.265' if (choix['video']['codec'] or '').startswith('hev') else 'H.264',
                      (choix['video']['debit_k'] or 0) / 1000, choix['decision']),
                  raison_source=x.get('raison_source') or 'version du site ARTE')


def ranger(x, e, cli, catalogue, travail, sortie_tmp, dossier_rel, base, nature, m, lect, journal, choix=None, pistes_st=None,
           source='arte', qualite=None, raison_source=None):
    """Fichier vérifié -> médiathèque (nom Kodi, .nfo, images) et élément « telecharge » ; commun aux deux sources."""
    pid = x['id']
    dossier = os.path.join(A.BIBLIO, dossier_rel)
    creer_dossiers(dossier)
    final = os.path.join(dossier, base + '.mkv')
    if os.path.exists(final):                               # arte-mixte : jamais d'écrasement d'un fichier déjà rangé
        return 'refuse', 'un fichier du même nom est déjà dans la médiathèque (%s) : rien remplacé' % os.path.relpath(final, A.BIBLIO)
    shutil.move(sortie_tmp, final)
    os.chmod(final, 0o644)
    A.proprio_media(final)
    serie_dossier = None
    if nature == 'film':
        nfo = os.path.join(dossier, base + '.nfo')
        open(nfo, 'w', encoding='utf-8').write(A.nfo_film(e, m['duree_s']))
    else:
        serie_dossier = os.path.dirname(dossier)
        nfo = os.path.join(dossier, base + '.nfo')
        open(nfo, 'w', encoding='utf-8').write(A.nfo_episode(e, m['duree_s']))
        tv = os.path.join(serie_dossier, 'tvshow.nfo')
        if not os.path.exists(tv):
            open(tv, 'w', encoding='utf-8').write(A.nfo_serie(e['serie']['titre'], e['serie']['id'], e.get('resume_long') or e.get('resume'), e.get('annee')))
            os.chmod(tv, 0o644)
            A.proprio_media(tv)
    os.chmod(nfo, 0o644)
    A.proprio_media(nfo)
    poser_images(cli, e, dossier, base, serie_dossier)
    shutil.rmtree(travail, ignore_errors=True)
    maj_element(pid, etat='telecharge', progression=100, termine_le=A.iso(), mesures=dict(m, lisibilite=lect, sous_titres=pistes_st,
                choix=choix), fin_droits=e.get('fin'),
                theme=e.get('theme'), annee=e.get('annee'), serie=(e.get('serie') or {}).get('titre'), type=nature,
                image_locale=(catalogue.get('programmes') or {}).get(pid, {}).get('image_locale'), resume=e.get('resume'),
                chemin=dossier_rel + '/' + base + '.mkv', source=source, qualite=qualite, raison_source=raison_source, erreur=None)
    journal('terminé %s : %s (%.2f Go, %s s, lisible : %s ; source %s)' % (pid, final, m['taille'] / 1e9, m['duree_s'], ', '.join(lect), source))
    return 'telecharge', None


# ------------------------------------------------------------------------------------------------ arte-mixte-20261224 : version d'indexeur
def comparer_sources(x, e, choix, regl, journal):
    """Une comparaison par élément (coût : 1 requête par indexeur) ; résultat gardé dans l'élément (source, raison, version)."""
    pid = x['id']
    I.SONDES_MAX = int((regl.get('mixte') or {}).get('sondes_max') or 2)
    ref = I.qualite_site(choix)
    r = I.examiner(dict(e, id=pid), ref, choix['decision'] == 'VF', journal=journal)
    if (r.get('raison') or '').startswith('budget'):
        journal('%s : %s' % (pid, r['raison']))           # budget : on ne décide pas, comparaison au passage suivant
        return x
    ret = r.get('retenu')
    champs = {'source': 'indexeur' if ret else 'arte', 'raison_source': r['raison'],
              'comparaison': {'date': A.iso(), 'requetes': r['requetes'], 'resultats': r['resultats'],
                              'lues': [{'titre': s['titre'], 'qualite': s.get('qualite'), 'resultat': s.get('raison') or s.get('resultat')}
                                       for s in r['sondes']], 'site': ref}}
    if r.get('autres_montages'):                            # meilleur mais d'une autre durée : signalé, jamais pris d'office
        champs['autre_montage'] = r['autres_montages']
    if ret:
        champs['indexeur'] = {'hash': ret['hash'], 'titre': ret['titre'], 'indexeur': ret['indexeur'], 'taille': ret.get('taille'),
                              'qualite': ret.get('qualite'), 'mesure': ret.get('mesure'), 'magnet': ret.get('magnet'), 'notre': ret.get('notre')}
    journal('%s : source %s — %s' % (pid, champs['source'], r['raison']))
    return maj_element(pid, **champs) or dict(x, **champs)


def telecharger_lien(url, dest, taille, regl, surveiller, journal):
    """Copie du fichier débridé (curl, débit limité, reprise -C -) ; le lien n'apparaît ni dans la ligne de commande ni au journal.
    -> (ok, raison)."""
    cfg = 'url = "%s"\n' % url.replace('\\', '\\\\').replace('"', '\\"')
    cmd = ['nice', '-n', '19', 'ionice', '-c3', 'curl', '-sS', '-f', '-L', '-C', '-', '--retry', '3', '--limit-rate', str(regl.get('debit_max') or '2M'),
           '-A', A.UA, '-o', dest, '-K', '-']
    if FAUX_OUTIL:
        cmd = [sys.executable, FAUX_OUTIL, 'curl', dest]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    p.stdin.write(cfg)
    p.stdin.close()
    arret = None
    while p.poll() is None:
        for _ in range(60):
            if p.poll() is not None:
                break
            time.sleep(1)
        if p.poll() is None:
            arret = surveiller()
            if arret:
                p.terminate()
                try:
                    p.wait(20)
                except subprocess.TimeoutExpired:
                    p.kill()
                break
            fait = os.path.getsize(dest) if os.path.exists(dest) else 0
            maj_element(os.path.basename(os.path.dirname(dest)), progression=min(99, int(100 * fait / taille)) if taille else 0)
    if arret:
        return False, 'arrêté (%s) ; reprise au passage suivant' % arret
    if p.returncode != 0:
        return False, 'curl : code %s %s' % (p.returncode, (p.stderr.read() or '').strip()[:120])
    if taille and os.path.getsize(dest) != taille:
        return False, 'curl : taille %d pour %d attendus' % (os.path.getsize(dest), taille)
    return True, None


def traiter_indexeur(x, e, cli, regl, catalogue, maintenant_force, journal, ref=None):
    """Prise de la version d'indexeur retenue : plafond commun de nuit, garde d'espace du WD, place du dossier, copie, mesure, rangement.
    La version est relue à l'arrivée (durée ±3 %, pistes, décodage) ; un écart = échec, jamais rangée."""
    pid = x['id']
    v = x.get('indexeur') or {}
    if not v.get('hash'):
        return 'echec', 'version d\'indexeur sans empreinte'
    Q = I._q()
    taille = int(v.get('taille') or 0)
    classe = 'manuel' if x.get('origine') in ('page', 'manuel') else 'qualite'
    ok, raison = Q.plafond_autoriser('arte-mixte', 'film', go=taille, classe=classe, titre=e.get('titre') or '')
    if not ok:
        return 'attente', 'plafond commun de la nuit : %s' % raison
    ok, libre, seuil = Q.garde_espace_remplacement('arte-mixte')
    if not ok:
        return 'attente', 'garde d\'espace du disque : %.0f Go libres pour %.0f Go exigés' % (libre, seuil)
    raison, _, _ = place(regl, taille)
    if raison:
        return 'attente', raison
    try:
        d = I.debrider(v['hash'])
    except Exception as ex:
        return 'attente', 'débrideur : %s' % type(ex).__name__
    if not d.get('pret') or not d.get('url'):
        maj_element(pid, source='arte', raison_source='la version d\'indexeur n\'est plus en cache chez le débrideur : version du site')
        return 'attente', 'version d\'indexeur plus en cache : la version du site sera prise au passage suivant'
    dossier_rel, base, nature = A.chemins_kodi(e)
    travail = os.path.join(A.TRAVAIL, pid)
    os.makedirs(travail, exist_ok=True)
    A.proprio_media(travail)
    ext = os.path.splitext(d.get('fichier') or '')[1].lower() or '.mkv'
    brut = os.path.join(travail, 'indexeur' + ext)
    maj_element(pid, etat='en-cours', titre=e.get('titre'), taille_estimee=d.get('taille'), chemin=dossier_rel + '/' + base + '.mkv',
                decision='indexeur')
    journal('téléchargement %s « %s » depuis un indexeur : %s (%.2f Go)' % (pid, e.get('titre'), v.get('qualite'), (d.get('taille') or 0) / 1e9))

    def surveiller():
        y = element(lire_file(), pid) or {}
        return 'annulé depuis la page' if y.get('annuler') else gardes(regl, maintenant_force)
    ok, raison = telecharger_lien(d['url'], brut, d.get('taille'), regl, surveiller, journal)
    if not ok:
        if (element(lire_file(), pid) or {}).get('annuler'):
            shutil.rmtree(travail, ignore_errors=True)
            return 'annule', 'annulé depuis la page'
        return ('echec' if raison.startswith('curl') else 'attente'), raison
    sortie_tmp = os.path.join(travail, 'final.mkv')
    if os.path.exists(sortie_tmp):
        os.remove(sortie_tmp)
    if ext == '.mkv':
        os.replace(brut, sortie_tmp)
    else:                                                   # MP4 / TS : simple remise en MKV (copie des pistes, aucun réencodage)
        r = subprocess.run(['nice', '-n', '19', 'ionice', '-c3', 'mkvmerge', '-q', '-o', sortie_tmp, brut], capture_output=True, text=True)
        if r.returncode not in (0, 1):
            return 'echec', 'mkvmerge : %s' % (r.stdout or r.stderr).strip()[:160]
        os.remove(brut)
    m = mesurer(sortie_tmp)
    attendu = ((v.get('mesure') or {}).get('duree_s') if x.get('montage') else None) or e.get('duree_s') or (ref or {}).get('duree_s') or 0
    ecart = float((regl.get('mixte') or {}).get('ecart_duree') or .03)
    if attendu and (not m['duree_s'] or abs(m['duree_s'] - attendu) > ecart * attendu):
        return 'echec', 'durée à l\'arrivée %s s pour %s s (±%d %%)' % (m['duree_s'], attendu, ecart * 100)
    audio_fr = [p for p in m['pistes'] if p['type'] == 'audio' and (p.get('langue') or '').startswith('fr')]
    st_fr = [p for p in m['pistes'] if p['type'] == 'subtitles' and (p.get('langue') or '').startswith('fr')]
    if not audio_fr and not st_fr:
        return 'echec', 'à l\'arrivée : ni piste ni sous-titres français'
    lect = lisible(sortie_tmp, m['duree_s'])
    if any(val != 'ok' for val in lect.values()):
        return 'echec', 'lecture imparfaite : %s' % lect
    res = ranger(x, e, cli, catalogue, travail, sortie_tmp, dossier_rel, base, nature, m, lect, journal,
                 choix={'release': v.get('titre'), 'indexeur': v.get('indexeur'), 'mesure_avant': v.get('mesure')},
                 source='indexeur', qualite=v.get('qualite'), raison_source=x.get('raison_source'))
    Q.plafond_noter('arte-mixte', 'film', go=m['taille'], titre=e.get('titre') or '', classe=classe)
    if d.get('notre'):
        I.retirer(d['id'])                                  # copie faite : le magnet ajouté pour l'occasion quitte le compte
    return res


# ------------------------------------------------------------------------------------------------ « Introuvables sur ARTE »
def lire_introuvables():
    return A.lire_json(INTROUVABLES, {}) or {}


def nuit_introuvables():
    """Compteur de la nuit (12:00 -> 12:00) : recherches et prises du rayon « Introuvables »."""
    f = lire_file()
    debut = time.strftime('%Y-%m-%d', time.localtime(time.time() - 12 * 3600))
    c = f.get('introuvables_nuit') or {}
    return c if c.get('nuit') == debut else {'nuit': debut, 'recherches': 0, 'prises': 0}


def compter_introuvable(cle):
    c = nuit_introuvables()
    c[cle] = c.get(cle, 0) + 1
    modifier_file(lambda f: f.__setitem__('introuvables_nuit', c))


def traiter_introuvable(x, cli, regl, catalogue, maintenant_force, journal):
    """a-chercher : une recherche texte par indexeur, versions lues chez le débrideur (2 au plus), puis « trouve » (jmorin choisit sur la
    page) ; en-file avec choix_hash : prise (plafond, gardes) comme une version d'indexeur. Aucune prise sans choix sauf mode auto (coupé)."""
    pid = x['id']
    ri = regl.get('introuvables') or {}
    c = nuit_introuvables()
    if x['etat'] == 'a-chercher':
        if c['recherches'] >= int(ri.get('recherches_nuit') or 4):
            return 'differe', 'recherches « Introuvables » de la nuit faites (%d)' % c['recherches']
        try:
            res, n = I.rechercher_titre(x['titre'], x.get('annee'), journal=journal)
        except I.BudgetAtteint as b:
            return 'differe', 'budget des indexeurs atteint (%s)' % b
        compter_introuvable('recherches')
        versions = []
        for v in res:
            if len(versions) >= int((regl.get('mixte') or {}).get('sondes_max') or 2):
                break
            try:
                d = I.debrider(v['hash'])
            except Exception:
                continue
            if not d.get('pret'):
                continue
            try:
                m = I.mesurer(I.sonder(d['url']))
            except Exception:
                m = {}
            if d.get('notre'):
                I.retirer(d['id'])
            fr = [a for a in m.get('audio') or [] if a['langue'] == 'fr']
            stfr = [s for s in m.get('sous_titres') or [] if s['langue'] == 'fr']
            if not m.get('hauteur') or m['hauteur'] < 1080 or not (fr or stfr):
                continue
            versions.append(dict(v, taille=d.get('taille') or v['taille'], qualite=I.phrase_qualite(m), duree_s=m.get('duree_s'),
                                 langue='VF' if fr else 'VOSTFR', fichier=d.get('fichier')))
        etat = 'trouve' if versions else 'refuse'
        maj_element(pid, versions=versions, recherche={'date': A.iso(), 'requetes': n, 'resultats': len(res)},
                    raison_source=('%d version(s) en français, lues et vérifiées : à choisir sur la page' % len(versions)) if versions else
                    'aucune version 1080p au moins, en français, identifiée par le titre et disponible chez le débrideur')
        if versions and ri.get('auto') and len(versions) == 1 and c['prises'] < int(ri.get('prises_nuit') or 2):
            maj_element(pid, etat='en-file', choix_hash=versions[0]['hash'])
            return 'en-file', None
        return etat, None if versions else 'rien trouvé de sûr'
    # prise de la version choisie
    if c['prises'] >= int(ri.get('prises_nuit') or 2):
        return 'differe', 'prises « Introuvables » de la nuit faites (%d)' % c['prises']
    v = next((v for v in x.get('versions') or [] if v['hash'] == x.get('choix_hash')), None)
    if not v:
        return 'echec', 'version choisie inconnue'
    if (v.get('taille') or 0) > float(ri.get('go_max') or 60) * 1e9:
        return 'refuse', 'version de %.0f Go : au-delà du réglage go_max' % (v['taille'] / 1e9)
    e = {'id': pid, 'titre': x['titre'], 'annee': x.get('annee'), 'type': 'unitaire', 'duree_s': v.get('duree_s'),
         'resume': 'Ajouté depuis le rayon « Introuvables sur ARTE ».'}
    x = maj_element(pid, indexeur={'hash': v['hash'], 'titre': v['titre'], 'taille': v.get('taille'), 'qualite': v.get('qualite')},
                    source='indexeur', raison_source='introuvable sur ARTE : version choisie sur la page (%s)' % v.get('qualite')) or x
    etat, err = traiter_indexeur(x, e, cli, regl, catalogue, maintenant_force, journal)
    if etat == 'telecharge':
        compter_introuvable('prises')
    return etat, err


# ------------------------------------------------------------------------------------------------ état pour la page
def ecrire_etat_page(regl, raison_attente=None):
    f = lire_file()
    utilise = A.taille_dossier(A.BIBLIO) if os.path.isdir(A.BIBLIO) else 0
    libre = A.libre_octets(os.path.dirname(A.BIBLIO))
    biblio, file_ = [], []
    for x in f['elements']:
        if x['etat'] == 'telecharge':
            m = x.get('mesures') or {}
            biblio.append({'id': x['id'], 'titre': x.get('titre'), 'type': x.get('type'), 'serie': x.get('serie'), 'annee': x.get('annee'),
                           'theme': x.get('theme'), 'chemin': 'documentaires-arte/' + (x.get('chemin') or ''), 'taille': m.get('taille'),
                           'duree_s': m.get('duree_s'), 'decision': x.get('decision'), 'fin_droits': x.get('fin_droits'),
                           'ajoute_le': x.get('termine_le'), 'profil': x.get('profil'), 'image_locale': x.get('image_locale'),
                           'resume': x.get('resume'), 'source': x.get('source') or 'arte', 'qualite': x.get('qualite'),
                           'raison_source': x.get('raison_source') or 'version du site ARTE', 'autre_montage': x.get('autre_montage'),
                           'pistes': [{k: p.get(k) for k in ('type', 'codec', 'langue', 'nom', 'defaut', 'force', 'dimensions')}
                                      for p in m.get('pistes') or []]})
        elif x['etat'] not in ('annule',):
            file_.append({k: x.get(k) for k in ('id', 'titre', 'etat', 'progression', 'profil', 'origine', 'demande_le', 'maj',
                                                  'erreur', 'decision', 'taille_estimee', 'essais', 'source', 'raison_source',
                                                  'autre_montage')})
    m = regl.get('menage') or {}
    proposes = []
    now = A.maintenant()
    gardes_ids = a_garder()
    for b in biblio:
        b['garde'] = gardes_ids.get(b['id'])
        fin = A.lire_date(b.get('fin_droits'))
        # arte-mixte-20261224, rétention « mixte » : « aime » / « Ma liste » = gardé ; le reste est PROPOSÉ à la fin des droits (jamais supprimé)
        if fin and fin < now and not b['garde'] and (m.get('retention') == 'mixte' or m.get('fin_droits')):
            proposes.append({'id': b['id'], 'raison': 'droits ARTE terminés le %s, ni « aime » ni dans « Ma liste »' % fin.date().isoformat()})
    if utilise > float(regl.get('plafond_go') or 150) * 1e9 * .9:
        for b in sorted([b for b in biblio if not b['garde']], key=lambda b: b.get('ajoute_le') or '')[:5]:
            proposes.append({'id': b['id'], 'raison': 'dossier plein à plus de 90 %, parmi les plus anciens'})
    A.ecrire_json(ETAT_PAGE, {
        'version': 1, 'marqueur': A.MARQUEUR, 'genere': A.iso(), 'dossier': 'documentaires-arte',
        'plafond_go': regl.get('plafond_go'), 'utilise_go': round(utilise / 1e9, 2), 'libre_disque_go': round((libre or 0) / 1e9),
        'plages': regl.get('plages'), 'debit_max': regl.get('debit_max'),
        'auto': dict(regl.get('auto') or {}, derniere=f.get('auto', {}).get('semaine')),
        'menage': {'actif': False, 'regle_proposee': 'rien n\'est supprimé automatiquement ; proposition : retirer un documentaire vu depuis '
                   '%d jours, ou dont les droits ARTE sont terminés, sur validation' % int(m.get('vus_depuis_jours') or 60),
                   'retention': m.get('retention') or 'mixte',
                   'retention_texte': 'mixte : ce que tu as marqué « J\'aime » ou mis dans « Ma liste » est gardé ; le reste est proposé au '
                                      'ménage quand les droits ARTE se terminent (proposé, jamais supprimé automatiquement)',
                   'candidats': proposes},
        'derniere_passe': f.get('derniere_passe'), 'attente': raison_attente,
        'file': sorted(file_, key=lambda x: x.get('demande_le') or ''),
        'bibliotheque': sorted(biblio, key=lambda b: b.get('ajoute_le') or '', reverse=True)})
    # arte-mixte-20261224 : rayon « Introuvables sur ARTE » (recherches demandées par titre, versions trouvées à choisir)
    ri = regl.get('introuvables') or {}
    A.ecrire_json(INTROUVABLES, {
        'version': 1, 'marqueur': 'arte-mixte-20261224', 'genere': A.iso(), 'prises_nuit': ri.get('prises_nuit'), 'auto': bool(ri.get('auto')),
        'demandes': [{k: x.get(k) for k in ('id', 'titre', 'annee', 'profil', 'etat', 'demande_le', 'maj', 'erreur', 'raison_source',
                                            'progression', 'choix_hash', 'source', 'qualite')} |
                     {'versions': [{k: v.get(k) for k in ('hash', 'titre', 'taille', 'qualite', 'langue', 'duree_s', 'res', 'hdr')}
                                   for v in x.get('versions') or []]}
                     for x in f['elements'] if IND_RE.match(x['id']) and x['etat'] != 'annule']})


def a_garder():
    """arte-mixte-20261224 : {id: raison} des documentaires gardés (« J'aime » d'un profil dans gouts.json, ou « Ma liste » : entrées
    {"type": "arte", "id": ...} de config/demandes/data/ma-liste.json, lu seulement)."""
    g = {}
    for prof, v in (A.lire_json(GOUTS, {}) or {}).items():
        for pid in (v or {}).get('aime') or []:
            g[pid] = 'aimé (%s)' % prof
    for prof, liste in (A.lire_json(A.PILE + '/config/demandes/data/ma-liste.json', {}) or {}).items():
        for it in liste if isinstance(liste, list) else []:
            if isinstance(it, dict) and it.get('type') == 'arte' and it.get('id'):
                g.setdefault(str(it['id']), 'dans « Ma liste » (%s)' % prof)
    return g


def recalculer_propositions():
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location('arte_catalogue', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'arte-catalogue.py'))
        C = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(C)
        if os.path.exists(C.CATALOGUE):
            C.propositions(True)
    except Exception as e:                      # les propositions seront recalculées au relevé suivant
        print('propositions non recalculées : %s' % e)


# ------------------------------------------------------------------------------------------------ mode automatique (coupé par défaut)
def mode_auto(regl, journal):
    a = regl.get('auto') or {}
    if not a.get('actif'):
        return 0
    jours = ['lun', 'mar', 'mer', 'jeu', 'ven', 'sam', 'dim']
    if jours[time.localtime().tm_wday] != a.get('jour', 'sam'):
        return 0
    semaine = time.strftime('%G-S%V')
    prop = A.lire_json(A.DONNEES + '/propositions.json', {}) or {}
    import arte_gouts as G

    def fn(f):
        if f['auto'].get('semaine') == semaine:
            return 0
        etats = {x['id']: x['etat'] for x in f['elements'] if x['etat'] != 'annule'}
        ids = G.meilleurs(prop, a.get('profil', 'parent'), int(a.get('n') or 2), etats)
        for pid in ids:
            ajouter(f, pid, a.get('profil', 'parent'), 'auto')
        f['auto']['semaine'] = semaine
        journal('mode automatique : %d documentaire(s) mis en file (%s)' % (len(ids), ', '.join(ids)))
        return len(ids)
    return modifier_file(fn)


# ------------------------------------------------------------------------------------------------ passage
def passage(regl, maxi, maintenant_force, journal):
    with Verrou('passe.lock', bloquant=False) as v:
        if not v.tenu:
            journal('un passage est déjà en cours : rien à faire')
            return 0
        relever(True, journal)
        mode_auto(regl, journal)
        catalogue = A.lire_json(A.DONNEES + '/catalogue.json', {}) or {}
        cache = A.lire_json(A.CONFIG + '/fiches-cache.json', {}) or {}
        cli = A.Client(pause=0 if FAUX_OUTIL or os.environ.get('ARTE_HORS_LIGNE') else A.PAUSE_API,
                       pause_image=0 if FAUX_OUTIL or os.environ.get('ARTE_HORS_LIGNE') else A.PAUSE_IMAGE,
                       hors_ligne=os.environ.get('ARTE_HORS_LIGNE'), max_requetes=60)
        code, faits, raison_attente = 0, 0, None
        # séries entières demandées : développées en épisodes
        for x in [x for x in lire_file()['elements'] if x['id'].startswith('RC-') and x['etat'] == 'en-file']:
            try:
                ids = episodes_de_collection(x['id'], cli)
            except A.Refus as e:
                maj_element(x['id'], etat='echec', erreur=str(e))
                continue

            def fn(f, x=x, ids=ids):
                for pid in ids:
                    ajouter(f, pid, x.get('profil'), 'serie ' + x['id'])
                y = element(f, x['id'])
                y['etat'], y['erreur'] = 'developpe', '%d épisode(s) mis en file' % len(ids)
            modifier_file(fn)
        differes = set()                                     # arte-mixte : quota de la nuit atteint / budget, revu au passage suivant
        while faits < maxi:
            f = lire_file()
            a_faire = [x for x in f['elements'] if x['etat'] in ('en-cours', 'attente', 'en-file', 'a-chercher') and x['id'] not in differes]
            a_faire.sort(key=lambda x: ({'en-cours': 0, 'attente': 1, 'en-file': 2, 'a-chercher': 3}[x['etat']], x.get('demande_le') or ''))
            if not a_faire:
                break
            raison = gardes(regl, maintenant_force)
            if raison:
                raison_attente = raison
                journal('file en attente : ' + raison)
                break
            x = a_faire[0]
            try:
                etat, err = traiter(x, cli, regl, catalogue, cache, maintenant_force, journal)
            except (A.Refus, RuntimeError, subprocess.SubprocessError, OSError, ValueError) as ex:
                etat, err = 'echec', '%s : %s' % (type(ex).__name__, str(ex)[:200])
            if etat == 'differe':
                differes.add(x['id'])
                maj_element(x['id'], erreur=err)
                journal('%s : différé (%s)' % (x['id'], err))
                continue
            essais = (x.get('essais') or 0) + (1 if etat == 'echec' else 0)
            if etat == 'echec' and essais < 3:
                etat_final = 'attente'
            else:
                etat_final = etat
            if etat != 'telecharge':
                maj_element(x['id'], etat=etat_final, erreur=err, essais=essais)
                journal('%s : %s (%s)' % (x['id'], etat_final, err))
            if etat_final == 'echec':                       # échec définitif (3 essais) : alerte par OnFailure
                code = 1
            if etat == 'telecharge':
                faits += 1
                g = A.lire_json(GOUTS, {}) or {}
                th = (element(lire_file(), x['id']) or {}).get('theme')
                if th:
                    g.setdefault(x.get('profil') or 'parent', {}).setdefault('telecharges_themes', {})[x['id']] = th
                    gouts_avis(g, x.get('profil') or 'parent', '', 'recalcul', catalogue)
                    A.ecrire_json(GOUTS, g, proprio=False)
            if etat_final == 'attente':
                raison_attente = err
                if etat != 'echec':
                    break
                time.sleep(30 if not FAUX_OUTIL else 0)     # coupure réseau ou outil : nouvel essai (reprise) après une pause
        A.ecrire_json(A.CONFIG + '/fiches-cache.json', cache, proprio=False)
        modifier_file(lambda f: f.__setitem__('derniere_passe', {'date': A.iso(), 'faits': faits, 'attente': raison_attente}))
        ecrire_etat_page(regl, raison_attente)
        recalculer_propositions()
        return code


def retour(appliquer):
    dest = A.SAUVE + '/retour-' + time.strftime('%Y%m%d-%H%M%S')
    unites = ['media-arte-file.timer', 'media-arte-file.service', 'media-arte-demandes.path', 'media-arte-demandes.service']
    print('retour arrière de la file ARTE :')
    print('  arrêter et retirer : ' + ', '.join(unites) + ' (et leurs ajustements .d)')
    print('  mettre de côté dans %s : config/arte/ (file, goûts, réglages, journal), telechargements.json, dossier demandes/' % dest)
    print('  dossier de travail %s : supprimé (fragments partiels seulement)' % A.TRAVAIL)
    print('  documentaires téléchargés : LAISSÉS EN PLACE dans %s ; pour les retirer (à la main, après vérification) :' % A.BIBLIO)
    print('      rm -r -- %s' % A.BIBLIO)
    if not appliquer:
        print('(simulation : rien fait ; relancer avec --retour --appliquer)')
        return 0
    for u in ('media-arte-file.timer', 'media-arte-demandes.path'):
        subprocess.run(['systemctl', 'disable', '--now', u], check=False)
    subprocess.run(['docker', 'stop', '-t', '10', CONTENEUR], capture_output=True)
    for u in unites:
        for f in ('/etc/systemd/system/' + u, '/etc/systemd/system/' + u + '.d'):
            if os.path.isdir(f):
                shutil.rmtree(f)
            elif os.path.exists(f):
                os.remove(f)
    subprocess.run(['systemctl', 'daemon-reload'], check=False)
    os.makedirs(dest, exist_ok=True)
    for f in (A.CONFIG, ETAT_PAGE, DEMANDES):
        if os.path.exists(f):
            shutil.move(f, dest + '/' + os.path.basename(f))
    shutil.rmtree(A.TRAVAIL, ignore_errors=True)
    print('fait.')
    return 0


def main(a):
    modes = [x for x in a if x in ('--simuler', '--relever', '--appliquer', '--ajouter', '--etat', '--retour')]
    if len(modes) != 1:
        print(__doc__.split('Usage :')[1].split('Codes')[0], file=sys.stderr)
        return 2
    mode = modes[0]
    regl = A.reglages()
    if mode == '--retour':
        return retour('--appliquer' in a)
    if mode == '--relever':
        with Verrou('releve.lock', bloquant=False) as v:
            if not v.tenu:
                return 0
            n = relever(True, lambda t: A.journal('demandes : ' + t))
            if n:
                ecrire_etat_page(regl)
                recalculer_propositions()
        return 0
    if mode == '--ajouter':
        pid = a[a.index('--ajouter') + 1] if a.index('--ajouter') + 1 < len(a) else ''
        prof = a[a.index('--profil') + 1] if '--profil' in a else 'parent'
        if not ID_RE.match(pid):
            print('identifiant ARTE invalide : %r (ex. 128047-000-A ou RC-026488)' % pid, file=sys.stderr)
            return 2
        x, nouveau = modifier_file(lambda f: ajouter(f, pid, prof, 'manuel'))
        print('%s : %s' % (pid, 'mis en file' if nouveau else 'déjà ' + x['etat']))
        ecrire_etat_page(regl)
        return 0
    if mode == '--etat':
        f = lire_file()
        for x in f['elements']:
            print('%-14s %-11s %5s%% %s %s' % (x['id'], x['etat'], x.get('progression') or 0, x.get('titre') or '', x.get('erreur') or ''))
        raison, utilise, libre = place(regl)
        print('dossier %s : %.2f Go / %d Go ; disque : %.0f Go libres ; %s' % (A.BIBLIO, utilise / 1e9, regl['plafond_go'], (libre or 0) / 1e9, raison or 'place OK'))
        return 0
    if mode == '--simuler':
        relever(False)
        f = lire_file()
        a_faire = [x for x in f['elements'] if x['etat'] in ('en-cours', 'attente', 'en-file')]
        print('file : %d à faire (%s)' % (len(a_faire), ', '.join('%s %s' % (x['id'], x['etat']) for x in a_faire) or 'vide'))
        print('heures creuses : %s (maintenant : %s)' % (', '.join(regl['plages']), 'oui' if A.dans_plages(regl['plages']) else 'non'))
        print('gardes : %s' % (gardes(regl, True) or 'OK (disque, transferts, lecture)'))
        raison, utilise, libre = place(regl)
        print('place : %.2f Go / %d Go, %.0f Go libres sur le disque : %s' % (utilise / 1e9, regl['plafond_go'], (libre or 0) / 1e9, raison or 'OK'))
        print('mode automatique : %s' % ('ACTIF (%s)' % regl['auto'] if regl['auto'].get('actif') else 'coupé'))
        if '--formats' in a:
            pid = a[a.index('--formats') + 1]
            if not ID_RE.match(pid) or pid.startswith('RC-'):
                print('identifiant de programme invalide', file=sys.stderr)
                return 2
            print(json.dumps(choisir_formats(infos_ytdlp(pid), regl), ensure_ascii=False, indent=1))
        print('(simulation : rien écrit, rien téléchargé)')
        return 0
    maxi = int(a[a.index('--max') + 1]) if '--max' in a else 4
    return passage(regl, maxi, '--maintenant' in a, lambda t: A.journal('file : ' + t))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
