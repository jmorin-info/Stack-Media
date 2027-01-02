#!/usr/bin/env python3
"""versions-prendre.py : exécute les choix de « Choisir la version » (pwa-versions-20261222) déposés par media-demandes (versions.py).
Tickets : config/demandes/data/versions/file/<id>.json. Le conteneur ne fait que déposer ; ce script (root, unité media-versions) écrit dans
Radarr/Sonarr, jamais dans Kodi.

« prendre » (remplacer la version de la médiathèque par la release choisie), proprement :
  1. contrôles : ticket complet, titre toujours là, aucune autre opération en cours sur le titre, quota de prises de l'indexeur (règle de
     ameliorer.quota_ok : 7/h tous services), release TOUJOURS en cache AllDebrid (qualite_lib.en_cache_alldebrid : magnet par hash seul) ;
  2. prise de CETTE release par l'API (POST /release {guid, indexerId}) ; si Radarr/Sonarr ne l'a plus en mémoire, UNE nouvelle recherche
     interactive pour la retrouver (même nom, même indexeur) ;
  3. suivi de la file : import automatique si Radarr/Sonarr la jugent meilleure ; sinon (« pas une mise à niveau »), import MANUEL du
     fichier téléchargé (commande ManualImport) : c'est le choix de jmorin, il prime sur le profil ;
  4. l'ancienne version n'est retirée QU'À l'import de la nouvelle, par Radarr/Sonarr eux-mêmes : corbeille de la médiathèque
     (/srv/media/library/.corbeille, 14 jours depuis le 25/12). Un fichier RÉEL (disque) n'est jamais traité sans la confirmation explicite donnée à l'écran
     (champ confirme_disque du ticket, exigé par versions.py) ;
  5. vérification après import : nouveau fichier présent, taille cohérente (±15 %), résolution au moins celle annoncée, langue française
     présente si la release l'annonçait ; sinon statut « alerte » + notification + commande de retour ;
  6. « garder mon choix » (coché par défaut) : titre ou épisodes NON SURVEILLÉS (plus de mise à niveau Radarr/Sonarr) + choix.json
     (qualite-audit.py, ameliorer.py). État d'avant gardé dans etat-worker.json pour le retour.
« garder » / « liberer » : seulement la surveillance (monitored) du film ou des épisodes, avec l'état d'avant.

Usage : --etat | --simuler | --appliquer | --retour <id> [--appliquer]
  --simuler : lit tout, n'écrit rien (ni Radarr/Sonarr, ni ticket). --appliquer : traite les tickets (unité media-versions.service).
  --retour <id> : montre (ou avec --appliquer, fait) le retour d'un changement : nouvelle version à la corbeille, ancienne remise en place depuis
  la corbeille, nouvelle analyse du dossier, surveillance d'avant. Journal : config/demandes/data/versions/worker.log."""
import fcntl, glob, json, os, re, shutil, sys, time, urllib.error, urllib.parse

RACINE = '/srv/media-stack'
sys.path.insert(0, RACINE + '/scripts/qualite')
import qualite_lib as Q          # noqa: E402

DONNEES = os.environ.get('VERSIONS_DONNEES', RACINE + '/config/demandes/data/versions')
FILE = DONNEES + '/file'
ETAT = DONNEES + '/etat-worker.json'
CHOIX = DONNEES + '/choix.json'
JOURNAL = DONNEES + '/worker.log'
VERROU = '/run/lock/media-versions.lock'
CORBEILLE = {'movie': '/srv/media/library/.corbeille/radarr', 'tv': '/srv/media/library/.corbeille/sonarr'}
HOTE = (('/data/trident/films', '/srv/media/trident/Films'), ('/data/trident/series', '/srv/media/trident/Séries'), ('/data/library', '/srv/media/library'))
DELAI_MAX = 6 * 3600
UID, GID = 985, 966
FINIS = ('fini', 'annule', 'refuse', 'echec', 'alerte')
SIMULER = '--simuler' in sys.argv


def L(m):
    ligne = time.strftime('%Y-%m-%d %H:%M:%S ') + m
    print(ligne, flush=True)
    if not SIMULER:
        try:
            with open(JOURNAL, 'a') as f:
                f.write(ligne + '\n')
        except OSError:
            pass


def lire_json(p, defaut):
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def ecrire_json(p, d):
    if SIMULER:
        return
    tmp = p + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    try:
        os.chown(tmp, UID, GID)
        os.chmod(tmp, 0o660)
    except OSError:
        pass
    os.replace(tmp, p)


def maj(t, etat=None, message=None, **k):
    if etat:
        t['etat'] = etat
    if message:
        t['message'] = message
    t.update(k)
    t['maj'] = int(time.time())
    if t.get('guid'):
        t['guid'] = Q.guid_masque(t['guid'])     # jamais la clé de l'indexeur dans un ticket (dossier lu par la page)
    ecrire_json(os.path.join(FILE, t['id'] + '.json'), t)
    L('%s [%s] %s : %s' % (t['id'], t.get('action'), t.get('etat'), t.get('message', '')))


def api(genre):
    return Q.Arr('radarr' if genre == 'movie' else 'sonarr')


def vers_hote(p):
    for c, h in HOTE:
        if p.startswith(c + '/'):
            return h + p[len(c):]
    return p


def notifier(t, titre, message, prio=3):
    if SIMULER or t.get('simulation'):
        L('(notification non envoyée) %s : %s' % (titre, message))
        return
    Q.ntfy(titre, message, prio, 'film_frames', categorie='meilleure')


# ---------------------------------------------------------------- surveillance (« garder mon choix »)
def cle_surv(t):
    return 'movie:%d' % t['arr_id'] if t['genre'] == 'movie' else 'tv:%d:%d' % (t['arr_id'], t['s']) + (':%d' % t['e'] if t.get('e') else '')


def episodes_cible(arr, t):
    eps = arr('GET', '/episode?seriesId=%d' % t['arr_id'])
    return [e for e in eps if e['seasonNumber'] == t['s'] and (not t.get('e') or e['episodeNumber'] == t['e'])]


def rien_a_garder(t, k, etat):
    """Aucun fichier : le suivi reste comme il est. Un état déjà noté (ancienne coupure) est gardé pour « libérer »."""
    if k not in etat and not SIMULER:
        choix_json(t, False)
    return 'aucun fichier à garder : suivi inchangé'


def surveiller(t, garder):
    """garder=True : plus de mise à niveau (monitored=False), état d'avant noté ; False : état d'avant remis.
    02/01/2027 : un film ou un épisode SANS fichier reste suivi (sinon il n'arriverait jamais) ; rien à garder du tout : le choix est retiré."""
    arr = api(t['genre'])
    etat = lire_json(ETAT, {})
    k = cle_surv(t)
    if t['genre'] == 'movie':
        f = arr('GET', '/movie/%d' % t['arr_id'])
        if garder and not f.get('hasFile'):
            return rien_a_garder(t, k, etat)
        if garder:
            etat.setdefault(k, {'monitored': f['monitored']})
            if f['monitored'] and not SIMULER:
                f['monitored'] = False
                arr('PUT', '/movie/%d' % f['id'], f)
            msg = 'film non surveillé (plus de mise à niveau automatique)'
        else:
            avant = etat.pop(k, {}).get('monitored', True)
            if f['monitored'] != avant and not SIMULER:
                f['monitored'] = avant
                arr('PUT', '/movie/%d' % f['id'], f)
            msg = 'surveillance d\'avant remise (%s)' % ('surveillé' if avant else 'non surveillé')
    else:
        eps = episodes_cible(arr, t)
        if garder and not any(e.get('hasFile') for e in eps):
            return rien_a_garder(t, k, etat)
        if garder:
            ids = [e['id'] for e in eps if e['monitored'] and e.get('hasFile')]
            etat.setdefault(k, {'surveilles': ids})
            if ids and not SIMULER:
                arr('PUT', '/episode/monitor', {'episodeIds': ids, 'monitored': False})
            msg = '%d épisode(s) non surveillé(s)' % len(ids)
        else:
            ids = etat.pop(k, {}).get('surveilles', [])
            if ids and not SIMULER:
                arr('PUT', '/episode/monitor', {'episodeIds': ids, 'monitored': True})
            msg = '%d épisode(s) de nouveau surveillé(s)' % len(ids)
    ecrire_json(ETAT, etat)
    return msg


def choix_json(t, garder):
    d = lire_json(CHOIX, {})
    k = cle_surv(t)
    if garder:
        d.setdefault(k, {'depuis': time.strftime('%Y-%m-%d %H:%M'), 'titre': t.get('titre', ''), 'cle': t.get('cle'), 'source': 'versions-prendre'})
    else:
        d.pop(k, None)
    ecrire_json(CHOIX, d)


# ---------------------------------------------------------------- prendre
def fichiers_actuels(arr, t):
    if t['genre'] == 'movie':
        f = arr('GET', '/movie/%d' % t['arr_id'])
        mf = f.get('movieFile') or {}
        return f, ([mf] if f.get('hasFile') and mf else [])
    eps = episodes_cible(arr, t)
    fic = {x['id']: x for x in arr('GET', '/episodefile?seriesId=%d' % t['arr_id'])}
    return eps, [fic[i] for i in dict.fromkeys(e.get('episodeFileId') for e in eps) if i in fic]


def norm(n):
    n = re.sub(r'\.(mkv|mp4|avi|webm|m2ts|ts)$', '', (n or '').strip(), flags=re.I)
    return re.sub(r'[^a-z0-9]', '', n.lower())


def prise(arr, t):
    """POST /release ; si la release n'est plus en mémoire de Radarr/Sonarr : UNE recherche interactive puis nouvel essai."""
    reel = Q.guid_reel(t['guid'], t.get('indexeur') or ('C411' if t.get('hash') else ''))           # coherence-20261225 : adresse reconstruite en mémoire depuis les secrets, jamais écrite
    if reel:
        try:
            arr('POST', '/release', {'guid': reel, 'indexerId': t['indexerId']}, delai=120)
            return True, 'prise envoyée'
        except urllib.error.HTTPError as e:
            if e.code not in (404, 400, 500):
                raise
    if t['genre'] == 'movie':
        rel = arr('GET', '/release?movieId=%d' % t['arr_id'], delai=200)
    elif t.get('e'):
        rel = arr('GET', '/release?episodeId=%d' % t['episode_ids'][0], delai=200)
    else:
        rel = arr('GET', '/release?seriesId=%d&seasonNumber=%d' % (t['arr_id'], t['s']), delai=200)
    r = next((x for x in rel if reel and x.get('guid') == reel), None) or \
        next((x for x in rel if norm(x.get('title')) == norm(t['release']) and x.get('indexerId') == t['indexerId']), None)
    if not r:
        return False, 'release introuvable dans une nouvelle recherche (retirée de l\'indexeur ?)'
    arr('POST', '/release', {'guid': r['guid'], 'indexerId': r['indexerId']}, delai=120)
    t['guid'] = Q.guid_masque(r['guid'])
    return True, 'prise envoyée (après nouvelle recherche)'


def file_item(arr, t):
    dl = (t.get('hash') or '').upper()
    q = arr('GET', '/queue?pageSize=500&includeUnknownMovieItems=false' if t['genre'] == 'movie' else '/queue?pageSize=500')
    return [x for x in q.get('records', []) if (x.get('downloadId') or '').upper() == dl]


def import_manuel(arr, t):
    dl = (t.get('hash') or '').upper()
    if t['genre'] == 'movie':
        items = arr('GET', '/manualimport?downloadId=%s&movieId=%d&filterExistingFiles=false' % (dl, t['arr_id']), delai=200)
        files = [{'path': x['path'], 'movieId': t['arr_id'], 'quality': x.get('quality'), 'languages': x.get('languages') or [],
                  'releaseGroup': x.get('releaseGroup') or '', 'downloadId': dl, 'indexerFlags': x.get('indexerFlags') or 0}
                 for x in items if x.get('path') and re.search(r'\.(mkv|mp4|m2ts|avi|ts)$', x['path'], re.I)]
        files = sorted(files, key=lambda f: -next((x.get('size') or 0 for x in items if x['path'] == f['path']), 0))[:1]
    else:
        items = arr('GET', '/manualimport?downloadId=%s&seriesId=%d&filterExistingFiles=false' % (dl, t['arr_id']), delai=200)
        voulus = set(t.get('episode_ids') or [])
        files = []
        for x in items:
            ids = [e['id'] for e in (x.get('episodes') or [])]
            if not ids or (voulus and not set(ids) & voulus):
                continue
            files.append({'path': x['path'], 'seriesId': t['arr_id'], 'episodeIds': ids, 'quality': x.get('quality'),
                          'languages': x.get('languages') or [], 'releaseGroup': x.get('releaseGroup') or '', 'downloadId': dl,
                          'indexerFlags': x.get('indexerFlags') or 0, 'releaseType': x.get('releaseType') or 'singleEpisode'})
    if not files:
        return False, 'aucun fichier importable dans le téléchargement'
    if not SIMULER:
        arr('POST', '/command', {'name': 'ManualImport', 'importMode': 'auto', 'files': files})
    return True, '%d fichier(s) importé(s) à la main' % len(files)


def verifier(arr, t):
    """-> (ok, problèmes, nouveaux fichiers). Nouveau = fichier dont l'id n'était pas dans les actuelles du ticket."""
    _, fics = fichiers_actuels(arr, t)
    anciens = {a.get('fichier_id') for a in t.get('actuelles') or []}
    nouveaux = [f for f in fics if f.get('id') not in anciens]
    if not nouveaux:
        return None, [], []
    pb = []
    total = sum(f.get('size') or 0 for f in nouveaux)
    attendu = t.get('taille') or 0
    if t['genre'] == 'movie' and attendu and not (0.85 * attendu <= total <= 1.15 * attendu):
        pb.append('taille %.1f Go au lieu de %.1f Go' % (total / 1e9, attendu / 1e9))
    res_att = (t.get('attendu') or {}).get('res') or 0
    for f in nouveaux:
        mi = f.get('mediaInfo') or {}
        try:
            larg, haut = [int(x) for x in (mi.get('resolution') or '0x0').split('x')]
        except ValueError:
            larg = haut = 0
        res = 2160 if (larg >= 3200 or haut >= 1800) else 1080 if (larg >= 1800 or haut >= 1000) else 720 if (larg >= 1200 or haut >= 700) else (480 if larg else 0)
        if res and res_att and res < res_att:
            pb.append('définition %dp au lieu de %dp' % (res, res_att))
        langues = Q.codes_fichier(mi.get('audioLanguages'))
        if 'fre' in ((t.get('attendu') or {}).get('langues') or []) and langues and 'fre' not in langues and langues != {'und'}:
            pb.append('piste française annoncée mais absente')
    if t['genre'] == 'tv' and not t.get('e'):
        couverts = {e['id'] for e in episodes_cible(arr, t) if e.get('episodeFileId') in {f['id'] for f in nouveaux}}
        if len(couverts) < 0.8 * len(t.get('episode_ids') or []):
            return None, ['import partiel (%d épisodes sur %d)' % (len(couverts), len(t.get('episode_ids') or []))], nouveaux
    return not pb, pb, nouveaux


ESSAIS_MAX = 3      # erreurs-optimisation-20261225 : trois essais en erreur au plus, puis échec dit à l'utilisateur


def correspond(parse, t):
    """erreurs-optimisation-20261225 : la sortie est-elle bien celle du titre du ticket ? (réponse de /parse de Radarr ou Sonarr)
    -> (True, '') ou (False, raison). Cas réel : un épisode avec la sortie d'une autre série."""
    parse = parse or {}
    if t['genre'] == 'movie':
        m = parse.get('movie') or {}
        if not m:
            return False, 'le nom de la version ne désigne aucun film connu'
        if int(m.get('id') or -1) != int(t['arr_id']) and str(m.get('tmdbId')) != str(t.get('tmdb')):
            return False, 'cette version est celle d\'un autre film (%s)' % (m.get('title') or '?')
        return True, ''
    se = parse.get('series') or {}
    if not se:
        lu = (parse.get('parsedEpisodeInfo') or {}).get('seriesTitle')
        return False, ('cette version est celle d\'une autre série (« %s »)' % lu) if lu else 'le nom de la version ne désigne aucune série connue'
    if int(se.get('id') or -1) != int(t['arr_id']):
        return False, 'cette version est celle d\'une autre série (%s)' % (se.get('title') or '?')
    pe = parse.get('parsedEpisodeInfo') or {}
    if t.get('s') not in (None, '') and pe.get('seasonNumber') is not None and int(pe['seasonNumber']) != int(t['s']):
        return False, 'cette version est d\'une autre saison (S%02d)' % int(pe['seasonNumber'])
    if t.get('e') not in (None, '') and pe.get('episodeNumbers') and int(t['e']) not in [int(x) for x in pe['episodeNumbers']]:
        return False, 'cette version est d\'un autre épisode'
    return True, ''


def compter_erreur(t, e):
    """Une erreur au passage (404 de Radarr/Sonarr…) : nouvel essai, trois au plus, puis échec dit (plus de reprise sans fin)."""
    t['erreurs'] = int(t.get('erreurs') or 0) + 1
    quoi = 'erreur %s' % (getattr(e, 'code', None) or type(e).__name__)
    if t['erreurs'] >= ESSAIS_MAX:
        maj(t, 'echec', '%s, %d essais : rien n\'a été changé, l\'ancienne version est intacte' % (quoi, t['erreurs']))
        notifier(t, 'Version choisie : échec', '%s : %s, %d essais ; rien n\'a été changé' % (t.get('titre', ''), quoi, t['erreurs']), 4)
        return True
    maj(t, None, '%s : nouvel essai au prochain passage (%d sur %d)' % (quoi, t['erreurs'], ESSAIS_MAX))
    return False


def traiter_prendre(t, radarr, sonarr):
    arr = radarr if t['genre'] == 'movie' else sonarr
    if t.get('simulation'):
        return maj(t, 'fini', 'simulation (essai de la page) : rien n\'a été envoyé à Radarr/Sonarr')
    e = t.get('etat')
    if e == 'demande':
        for k in ('arr_id', 'guid', 'indexerId', 'hash', 'release'):
            if not t.get(k):
                return maj(t, 'refuse', 'ticket incomplet (%s)' % k)
        if any(a.get('provenance') == 'H' for a in t.get('actuelles') or []) and not t.get('confirme_disque'):
            return maj(t, 'refuse', 'fichier réel sur le disque sans confirmation à l\'écran : rien n\'est fait')
        try:
            okc, pourquoi = correspond(arr('GET', '/parse?title=' + urllib.parse.quote(t['release'])), t)
        except urllib.error.HTTPError:
            okc, pourquoi = False, 'le nom de la version n\'a pas pu être lu'
        if not okc and SIMULER:
            return L('%s : (simulation) refus : %s' % (t['id'], pourquoi))
        if not okc:
            notifier(t, 'Version choisie : refusée', '%s : %s ; rien n\'a été changé' % (t.get('titre', ''), pourquoi), 4)
            return maj(t, 'refuse', pourquoi + ' : rien n\'a été changé')
        autres = [x for x in actifs() if x['id'] != t['id'] and x.get('cle') == t.get('cle') and x.get('action') == 'prendre' and x.get('etat') != 'demande']
        if autres:
            return maj(t, 'refuse', 'un autre changement de version est déjà en cours pour ce titre')
        if file_item(arr, t):
            pass                               # déjà dans la file (relance) : on suit
        else:
            import ameliorer as A
            ok, n = A.quota_ok(radarr, sonarr, t.get('indexeur') or ('C411' if t['hash'] else 'TorrentLeech'))
            if not ok:
                return maj(t, None, 'quota de prises de l\'indexeur atteint (%s cette heure) : nouvel essai au prochain passage' % n)
            c = Q.en_cache_alldebrid(t['hash'])
            if c is False:
                return maj(t, 'echec', 'cette version n\'est plus en cache chez le débrideur : rien n\'a été changé')
            if c is None:
                return maj(t, None, 'cache du débrideur indéterminé : nouvel essai au prochain passage')
            if SIMULER:
                return L('%s : (simulation) prise de « %s » par %s' % (t['id'], t['release'], 'Radarr' if t['genre'] == 'movie' else 'Sonarr'))
            ok, msg = prise(arr, t)
            if not ok:
                return maj(t, 'echec', msg)
        return maj(t, 'envoye', 'téléchargement demandé ; l\'ancienne version reste en place jusqu\'à l\'arrivée de la nouvelle', envoye_le=int(time.time()))
    if e in ('envoye', 'import'):
        ok, pb, nouveaux = verifier(arr, t)
        if ok is not None or (pb and pb[0].startswith('import partiel') and time.time() - t.get('envoye_le', 0) > 3 * 3600):
            if ok:
                msg = 'nouvelle version en place et vérifiée'
                if t.get('garder'):
                    msg += ' ; ' + surveiller(t, True)
                    choix_json(t, True)
                maj(t, 'fini', msg, nouveaux=[f['id'] for f in nouveaux])
                notifier(t, 'Nouvelle version en place', '%s : %s' % (t.get('titre', ''), t.get('titre_court', '')))
            else:
                maj(t, 'alerte', 'nouvelle version importée mais à contrôler : %s. Retour : versions-prendre.py --retour %s --appliquer' % ('; '.join(pb), t['id']),
                    nouveaux=[f['id'] for f in nouveaux])
                notifier(t, 'Version choisie : à contrôler', '%s : %s' % (t.get('titre', ''), '; '.join(pb)), 4)
            return
        items = file_item(arr, t)
        if items:
            x = items[0]
            etat_dl = (x.get('trackedDownloadState') or '').lower()
            textes = ' '.join(m for s in x.get('statusMessages') or [] for m in s.get('messages') or []).lower()
            if (x.get('status') or '').lower() == 'failed' or 'not cached' in textes or 'not_cached' in textes:
                return maj(t, 'echec', 'téléchargement refusé (%s) : l\'ancienne version est intacte' % (textes[:120] or x.get('status')))
            if etat_dl in ('importblocked', 'importpending') and ('upgrade' in textes or 'existing' in textes or 'not an upgrade' in textes or etat_dl == 'importblocked'):
                if not t.get('import_manuel'):
                    ok, msg = import_manuel(arr, t)
                    return maj(t, 'import', msg, import_manuel=ok)
            pct = 0
            if x.get('size'):
                pct = int(100 * (1 - (x.get('sizeleft') or 0) / x['size']))
            return maj(t, 'import' if etat_dl.startswith('import') else 'envoye', 'téléchargement %d %%' % pct)
        if time.time() - t.get('envoye_le', t.get('quand', 0)) > DELAI_MAX:
            return maj(t, 'echec', 'rien n\'est arrivé en 6 h : l\'ancienne version est intacte (voir la file de Radarr/Sonarr)')
        return None


def traiter_garder(t):
    if t.get('simulation'):
        return maj(t, 'fini', 'simulation : rien n\'a été changé')
    msg = surveiller(t, t['action'] == 'garder')
    if not SIMULER:
        maj(t, 'fini', msg)
    else:
        L('%s : (simulation) %s' % (t['id'], msg))


def actifs():
    out = []
    for f in sorted(glob.glob(FILE + '/*.json')):
        t = lire_json(f, None)
        if t and t.get('etat') not in FINIS:
            out.append(t)
    return out


def passage():
    radarr, sonarr = Q.Arr('radarr'), Q.Arr('sonarr')
    for t in actifs():
        try:
            if t.get('action') == 'prendre':
                traiter_prendre(t, radarr, sonarr)
            elif t.get('action') in ('garder', 'liberer') and t.get('etat') == 'demande':
                traiter_garder(t)
        except Exception as e:
            L('%s : erreur %s (nouvel essai au prochain passage)' % (t.get('id'), e if isinstance(e, (OSError, ValueError)) else type(e).__name__))
            if t.get('action') == 'prendre' and not SIMULER:
                compter_erreur(t, e)


# ---------------------------------------------------------------- retour
def retour(id_, appliquer):
    t = lire_json(os.path.join(FILE, id_ + '.json'), None)
    if not t or t.get('action') != 'prendre':
        sys.exit('ticket « prendre » introuvable : %s' % id_)
    arr = api(t['genre'])
    _, fics = fichiers_actuels(arr, t)
    nouveaux = [f for f in fics if f['id'] in (t.get('nouveaux') or [])]
    print('Retour de « %s » (%s), ticket %s, état %s' % (t.get('titre'), t.get('titre_court'), id_, t.get('etat')))
    anciens = []
    for a in t.get('actuelles') or []:
        nom = os.path.basename((a.get('nom') or '').strip())
        trouve = [p for p in glob.glob(CORBEILLE[t['genre']] + '/**/*', recursive=True) if os.path.basename(p) == nom] if nom else []
        anciens.append((a, trouve[:1]))
        print('  ancien fichier %s : %s' % (nom or '?', trouve[0] if trouve else 'PAS TROUVÉ dans la corbeille'))
    for f in nouveaux:
        print('  nouvelle version à mettre à la corbeille : %s' % f.get('relativePath'))
    if not appliquer:
        print('(lecture seule ; ajouter --appliquer pour faire le retour)')
        return
    if not anciens or not all(tr for _, tr in anciens):
        # erreurs-optimisation-20261225 : jamais retirer la version en place si l'ancienne n'est pas sûre de revenir
        print('  ancienne version absente de la corbeille : retour annulé, rien n\'a été touché')
        return
    titre = arr('GET', ('/movie/%d' if t['genre'] == 'movie' else '/series/%d') % t['arr_id'])
    for f in nouveaux:
        arr('DELETE', ('/moviefile/%d' if t['genre'] == 'movie' else '/episodefile/%d') % f['id'])
    dossier = vers_hote(titre['path'])
    for a, tr in anciens:
        if tr:
            dest = os.path.join(dossier, os.path.relpath(tr[0], CORBEILLE[t['genre']]).split(os.sep, 1)[-1]) if t['genre'] == 'tv' else os.path.join(dossier, os.path.basename(tr[0]))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(tr[0], dest)
            print('  remis : %s' % dest)
    arr('POST', '/command', {'name': 'RescanMovie', 'movieId': t['arr_id']} if t['genre'] == 'movie' else {'name': 'RescanSeries', 'seriesId': t['arr_id']})
    if t.get('garder'):
        print('  ' + surveiller(t, False))
        choix_json(t, False)
    maj(t, 'annule', 'retour fait : ancienne version remise')


def etat():
    for f in sorted(glob.glob(FILE + '/*.json'))[-30:]:
        t = lire_json(f, {})
        print('%s  %-8s %-8s %-40s %s' % (t.get('id'), t.get('action'), t.get('etat'), (t.get('titre') or '')[:40], (t.get('message') or '')[:100]))
    print('garder mon choix :', ', '.join(sorted(lire_json(CHOIX, {}))) or 'aucun')


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ('--etat', '--simuler', '--appliquer', '--retour'):
        sys.exit('usage : versions-prendre.py --etat | --simuler | --appliquer | --retour <id> [--appliquer]')
    if a[0] == '--etat':
        return etat()
    os.makedirs(FILE, exist_ok=True)
    with open(VERROU, 'w') as v:
        try:
            fcntl.flock(v, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return print('un autre passage est en cours')
        if a[0] == '--retour':
            if len(a) < 2:
                sys.exit('--retour <id>')
            return retour(a[1], '--appliquer' in a[2:])
        passage()


if __name__ == '__main__':
    main()
