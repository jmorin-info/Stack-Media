#!/usr/bin/env python3
"""hors-cache.py : releases hors cache AllDebrid et quota de prises (V1-12, bogue B1-05, 18/12/2026).

Probleme : Radarr/Sonarr telechargent le .torrent (une « prise » Prowlarr, 10/h/indexeur) AVANT que Decypharr ne
refuse la release en 404 « torrent not cached ». Ce refus ne cree ni historique ni liste noire dans les *arr :
la meme release revient a chaque synchro RSS (30 min) et epuise le quota (« Grab Limit »).

Ce que fait le script (station seulement, rien sur la box, rien dans config/demandes) :
  1. LISTE NOIRE 48 h : lit les journaux Docker de media-radarr et media-sonarr (« Couldn't add release 'X' »
     precede du code torrent_not_cached) et met le titre EXACT (regex ancree) dans un profil de release
     « Hors cache AllDebrid (auto 48 h) » (Radarr et Sonarr, termes « Must not contain »). Une release rejetee
     par un profil n'est jamais telechargee : aucune prise consommee.
  2. CONTROLE PAR INFOHASH : a l'echeance des 48 h, une release C411 (infohash connu par l'historique Prowlarr)
     n'est rendue aux *arr que si AllDebrid l'a en cache ; sinon la liste noire est prolongee (48 h, 3 fois au plus).
     Logique de dispo.py : on lit d'abord les magnets du compte (jamais de suppression d'un magnet existant),
     sinon ajout par hash seul (sans tracker) puis suppression immediate du magnet de test.
  3. QUOTA RESERVE : si un indexeur prive (C411, TorrentLeech) a deja SEUIL_PAUSE prises dans l'heure glissante,
     son RSS est coupe dans Radarr et Sonarr jusqu'a ce que le compte redescende : le reste du quota (10 - SEUIL)
     reste aux recherches demandees par l'utilisateur (Ombi, « Chercher une meilleure qualite », recherche manuelle).

  4. (22/12/2026, demandes-introuvables-20261222) INFOHASH AUSSI POUR TORRENTLEECH : lu dans les journaux de Decypharr
     (« Processing torrent ... Hash=... Name=... »), et CONTROLE ANTICIPE : une release dont l'infohash est connu est
     revérifiée toutes les 12 h pendant sa liste noire ; si elle est entrée en cache entre-temps, elle est rendue tout de
     suite (avant les 48 h). Sans infohash : 48 h, comme avant.

Modes : --simuler (aucune ecriture) | --appliquer (timer media-hors-cache, toutes les 5 min) | --retour (retire les
profils, rallume le RSS coupe par le script, arrete le timer) | --etat | --test (test d'acceptation sur 72 h).
Aucun secret n'est affiche ni journalise (les URL Prowlarr ne sont jamais ecrites). Lancer avec python3 -I.
"""
import datetime, json, os, re, sqlite3, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # python3 -I : le dossier du script n'est pas dans sys.path
import lib_commun as lc

RACINE = '/srv/media-stack'
DOSSIER = RACINE + '/config/hors-cache'
ETAT = DOSSIER + '/etat.json'
JOURNAL = DOSSIER + '/hors-cache.log'
PROWLARR_DB = RACINE + '/config/prowlarr/prowlarr.db'
NOM_PROFIL = 'Hors cache AllDebrid (auto 48 h)'
TERME_VIDE = '/^hors-cache-aucune-release$/i'
DUREE = 48 * 3600
PROLONGATIONS_MAX = 3
SEUIL_PAUSE = int(os.environ.get('HORS_CACHE_SEUIL', '5'))    # prises/h/indexeur au-dela desquelles le RSS est coupe
INDEXEURS_PRIVES = {2: 'C411', 1: 'TorrentLeech'}               # id Prowlarr -> nom ; dans les *arr : « <nom> (Prowlarr) »
AD_MAX_PAR_PASSE = 6
CONTROLE_ANTICIPE = 12 * 3600                                   # 22/12/2026 : revérification du cache pendant la liste noire
REFERENCE_GRAB_LIMIT_72H = 45                                   # mesure du 18/12 a 18:25 (Radarr 3 + Sonarr 42)
APPS = {'radarr': ('http://127.0.0.1:7878/api/v3', 'media-radarr'), 'sonarr': ('http://127.0.0.1:8989/api/v3', 'media-sonarr')}

RE_TS = re.compile(r'^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?Z ')
RE_AJOUT = re.compile(r"Couldn't add release '(.+)' from Indexer (.+?) to download queue")
RE_HASH = re.compile(r'[?&]id=([0-9a-fA-F]{40})(?:&|$)')
RE_ANSI = re.compile(r'\x1b\[[0-9;]*m')
RE_DECYPHARR = re.compile(r'Processing torrent .*?Hash=([0-9a-fA-F]{40}) Name=("?)(.+?)\2 Provider=')

def env(cle):
    return lc.env(cle)   # lib_commun : apps.env puis media.env (audit 22/12, migration progressive)


def maintenant():
    return datetime.datetime.now(datetime.timezone.utc)


def iso(d):
    return d.strftime('%Y-%m-%dT%H:%M:%SZ')


def lire_iso(s):
    return datetime.datetime.strptime(s[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=datetime.timezone.utc)


def log(m, ecrire=True):
    lc.journal(m, JOURNAL if ecrire else None)


def arr(app, methode, chemin, corps=None, delai=60):
    base = APPS[app][0]
    req = urllib.request.Request(base + chemin, method=methode, data=None if corps is None else json.dumps(corps).encode(),
                                 headers={'X-Api-Key': env(app.upper() + '_API_KEY'), 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=delai) as r:
        brut = r.read()
    return json.loads(brut) if brut else None


def lire_etat():
    try:
        with open(ETAT) as f:
            return json.load(f)
    except FileNotFoundError:
        return {'vu': {}, 'liste': {}, 'pauses': {}, 'historique': []}


def ecrire_etat(e):
    os.makedirs(DOSSIER, mode=0o700, exist_ok=True)
    tmp = ETAT + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(e, f, indent=1, ensure_ascii=False)
    os.replace(tmp, ETAT)
    publier_quota(e)


QUOTA_PAGE = RACINE + '/config/demandes/data/quota.json'


def publier_quota(e):
    """V1-06 (registre-20261219) : état des quotas lisible par la page Mes demandes (aucun secret : noms d'indexeurs et heures)."""
    try:
        d = {'maj': iso(maintenant()), 'pauses': {k: {'depuis': v.get('depuis')} for k, v in (e.get('pauses') or {}).items()}}
        tmp = QUOTA_PAGE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False)
        st = os.stat(os.path.dirname(QUOTA_PAGE))
        os.chown(tmp, st.st_uid, st.st_gid)
        os.chmod(tmp, 0o644)
        os.replace(tmp, QUOTA_PAGE)
    except OSError as ex:
        log('quota.json non publié : %s' % type(ex).__name__)


# ------------------------------------------------------------------------------------------ 1. evenements 404
def evenements_404(app, depuis):
    """[(ts_iso, titre, indexeur)] des releases refusees par Decypharr en 404 torrent_not_cached depuis `depuis` (iso).
    Sequence attendue : « HttpClient: HTTP Error ... torrents/add: 404 », puis le JSON code torrent_not_cached, puis
    « Couldn't add release 'X' from Indexer Y ». Le meme JSON repete dans la pile d'exception (apres) est ignore."""
    conteneur = APPS[app][1]
    p = subprocess.run(['docker', 'logs', '-t', '--since', depuis, conteneur], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, errors='replace', timeout=300)
    sortie, motif, age, age_http = [], None, 99, 99
    for ligne in p.stdout.splitlines():
        m = RE_TS.match(ligne)
        ts = m.group(1) + 'Z' if m else None
        texte = ligne[m.end():] if m else ligne
        age += 1
        age_http += 1
        if 'HttpClient: HTTP Error' in texte and 'torrents/add: 404' in texte:
            age_http, motif = 0, None
        elif 'torrent_not_cached' in texte and age_http <= 4:
            motif, age = 'hors_cache', 0
        elif 'Grab Limit' in texte or 'TooManyRequests' in texte:
            motif, age = 'quota', 0
        a = RE_AJOUT.search(texte)
        if a:
            if motif == 'hors_cache' and age <= 6 and ts:
                sortie.append((ts, a.group(1), a.group(2).replace(' (Prowlarr)', '')))
            motif, age = None, 99
    return sortie


def hashs_prowlarr(titres):
    """titre -> infohash (C411 : l'id de l'URL de prise EST l'infohash). Lecture seule de la base Prowlarr ; l'URL n'est jamais affichee."""
    res = {}
    if not titres:
        return res
    try:
        con = sqlite3.connect(f'file:{PROWLARR_DB}?mode=ro', uri=True, timeout=10)
        for data, in con.execute("SELECT Data FROM History WHERE EventType=1 AND Date > datetime('now','-10 days') ORDER BY Date DESC"):
            try:
                d = json.loads(data)
            except ValueError:
                continue
            t = d.get('grabTitle') or ''
            if t in titres and t not in res:
                m = RE_HASH.search(d.get('url') or '')
                if m:
                    res[t] = m.group(1).lower()
        con.close()
    except sqlite3.Error as ex:
        log('prowlarr.db illisible : %s' % type(ex).__name__)
    return res


def hashs_decypharr(titres, depuis):
    """titre -> infohash lu dans les journaux de Decypharr (TorrentLeech compris : le .torrent pris contient le hash).
    22/12/2026 (demandes-introuvables-20261222). Lecture seule ; aucune URL n'est lue ni ecrite."""
    res = {}
    if not titres:
        return res
    try:
        p = subprocess.run(['docker', 'logs', '--since', depuis, 'media-decypharr'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, errors='replace', timeout=300)
    except (OSError, subprocess.SubprocessError) as ex:
        log('journaux Decypharr illisibles : %s' % type(ex).__name__)
        return res
    for ligne in p.stdout.splitlines():
        if 'Processing torrent' not in ligne:
            continue
        m = RE_DECYPHARR.search(RE_ANSI.sub('', ligne))
        if m and m.group(3) in titres:
            res[m.group(3)] = m.group(1).lower()
    return res


# ------------------------------------------------------------------------------------------ 2. cache AllDebrid
def _ad(chemin, champs):
    req = urllib.request.Request('https://api.alldebrid.com/' + chemin, method='POST', data=urllib.parse.urlencode(champs).encode(),
                                 headers={'Authorization': 'Bearer ' + env('ALLDEBRID_API_KEY')})
    with urllib.request.urlopen(req, timeout=40) as r:
        d = json.load(r)
    if d.get('status') != 'success':
        raise RuntimeError('AllDebrid : %s' % ((d.get('error') or {}).get('code') or 'reponse inattendue'))
    return d.get('data') or {}


_COMPTE = []


def magnet_ancien(ident, t0):
    """REVUE-CODE M-21 (registre-20261219) : True si le magnet renvoyé par l'upload existait AVANT ce test (ajouté entre-temps par Decypharr :
    AllDebrid renvoie alors l'identifiant existant). Relu juste avant la suppression ; en cas de doute, on ne supprime pas."""
    try:
        m = _ad('v4.1/magnet/status', [('id', ident), ('agent', 'media-stack-hors-cache')]).get('magnets')
        m = m[0] if isinstance(m, list) and m else m
        d = int((m or {}).get('uploadDate') or 0)
        return not d or d < t0 - 5
    except Exception:
        return True


def en_cache(h):
    """True / False / None (indetermine). Jamais de suppression d'un magnet deja present au compte (ceux de Decypharr)."""
    if not h or not env('ALLDEBRID_API_KEY'):
        return None
    try:
        if not _COMPTE:
            _COMPTE.append(_ad('v4.1/magnet/status', [('agent', 'media-stack-hors-cache')]).get('magnets') or [])
        compte = _COMPTE[0]
        if len(compte) >= 940:
            return None
        for m in compte:
            if (m.get('hash') or '').lower() == h:
                return m.get('statusCode') == 4
        t0 = time.time()
        mags = _ad('v4/magnet/upload', [('magnets[]', h), ('agent', 'media-stack-hors-cache')]).get('magnets') or []
        if not mags or mags[0].get('error'):
            return None
        pret = bool(mags[0].get('ready'))
        if mags[0].get('id') and not magnet_ancien(mags[0]['id'], t0):   # REVUE-CODE M-21 : jamais un magnet ajouté avant ce test (Decypharr)
            try:
                _ad('v4/magnet/delete', [('id', mags[0]['id']), ('agent', 'media-stack-hors-cache')])
            except Exception as ex:
                log('suppression du magnet de test impossible : %s' % type(ex).__name__)
        return pret
    except Exception as ex:
        log('AllDebrid indetermine : %s' % type(ex).__name__)
        return None


# ------------------------------------------------------------------------------------------ profils de release
def terme(titre):
    return '/^' + re.escape(titre) + '$/i'


def appliquer_profils(liste, simuler):
    for app in APPS:
        termes = sorted({terme(v['titre']) for v in liste.values() if v['app'] == app and not v.get('leve')})
        voulu = {'name': NOM_PROFIL, 'enabled': bool(termes), 'required': [], 'ignored': termes or [TERME_VIDE], 'indexerId': 0, 'tags': []}
        existants = [p for p in (arr(app, 'GET', '/releaseprofile') or []) if p.get('name') == NOM_PROFIL]
        if existants:
            p = existants[0]
            if sorted(p.get('ignored') or []) == sorted(voulu['ignored']) and bool(p.get('enabled')) == voulu['enabled']:
                continue
            if simuler:
                log('[simulation] %s : profil -> %d terme(s)' % (app, len(termes)), False)
                continue
            p.update(voulu)
            arr(app, 'PUT', '/releaseprofile/%d' % p['id'], p)
        else:
            if simuler:
                log('[simulation] %s : creation du profil (%d terme(s))' % (app, len(termes)), False)
                continue
            arr(app, 'POST', '/releaseprofile', voulu)
        log('%s : profil « %s » = %d release(s) en liste noire' % (app, NOM_PROFIL, len(termes)))


def retirer_profils():
    for app in APPS:
        for p in arr(app, 'GET', '/releaseprofile') or []:
            if p.get('name') == NOM_PROFIL:
                arr(app, 'DELETE', '/releaseprofile/%d' % p['id'])
                log('%s : profil « %s » supprime' % (app, NOM_PROFIL))


# ------------------------------------------------------------------------------------------ 3. quota reserve
def prises_heure():
    """{nom indexeur: prises (toutes sources) dans les 60 dernieres minutes} pour les indexeurs prives."""
    res = {n: 0 for n in INDEXEURS_PRIVES.values()}
    con = sqlite3.connect(f'file:{PROWLARR_DB}?mode=ro', uri=True, timeout=10)
    for idx, n in con.execute("SELECT IndexerId, count(*) FROM History WHERE EventType=1 AND Date > strftime('%Y-%m-%d %H:%M:%S', 'now', '-60 minutes') GROUP BY 1"):
        if idx in INDEXEURS_PRIVES:
            res[INDEXEURS_PRIVES[idx]] = n
    con.close()
    return res


def regler_rss(app, nom_idx, actif):
    for i in arr(app, 'GET', '/indexer') or []:
        if i.get('name') == nom_idx + ' (Prowlarr)':
            if bool(i.get('enableRss')) == actif:
                return False
            i['enableRss'] = actif
            # forceSave : pas de test de l'indexeur (pas de requete). Les champs secrets renvoyes masques sont conserves par l'*arr.
            arr(app, 'PUT', '/indexer/%d?forceSave=true' % i['id'], i)
            return True
    return False


def garde_quota(e, simuler):
    try:
        compte = prises_heure()
    except sqlite3.Error as ex:
        log('quota : prowlarr.db illisible (%s), rien change' % type(ex).__name__)
        return
    for nom, n in compte.items():
        en_pause = nom in e['pauses']
        if n >= SEUIL_PAUSE and not en_pause:
            if simuler:
                log('[simulation] %s : %d prises/h >= %d -> RSS coupe' % (nom, n, SEUIL_PAUSE), False)
                continue
            apps = [a for a in APPS if regler_rss(a, nom, False)]
            e['pauses'][nom] = {'depuis': iso(maintenant()), 'apps': apps}
            log('%s : %d prises dans l\'heure (seuil %d) -> RSS coupe dans %s ; le reste du quota est garde pour les demandes' % (nom, n, SEUIL_PAUSE, ', '.join(apps) or 'aucun'))
        elif n < SEUIL_PAUSE and en_pause:
            if simuler:
                log('[simulation] %s : %d prises/h -> RSS rallume' % (nom, n), False)
                continue
            for a in e['pauses'][nom].get('apps', []):
                regler_rss(a, nom, True)
            log('%s : %d prises dans l\'heure -> RSS rallume (%s)' % (nom, n, ', '.join(e['pauses'][nom].get('apps', []))))
            del e['pauses'][nom]


# ------------------------------------------------------------------------------------------ passe principale
def passe(simuler):
    e = lire_etat()
    t0 = maintenant()
    nouveaux = 0
    for app in APPS:
        depuis = e['vu'].get(app) or iso(t0 - datetime.timedelta(hours=72))
        evts = [x for x in evenements_404(app, depuis) if x[0] > depuis]
        for ts, titre, idx in evts:
            cle = app + '|' + titre
            v = e['liste'].get(cle)
            if v is None or v.get('leve'):
                v = {'app': app, 'titre': titre, 'indexeur': idx, 'premier': ts, 'nb': 0, 'prolongations': 0, 'hash': (v or {}).get('hash')}
                e['liste'][cle] = v
                nouveaux += 1
            v['nb'] += 1
            v['dernier'] = ts
            v['expire'] = iso(lire_iso(ts) + datetime.timedelta(seconds=DUREE))
            v.pop('leve', None)
        if evts:
            e['vu'][app] = evts[-1][0]
    # infohash des releases C411 (lecture seule de l'historique Prowlarr)
    trouves = hashs_prowlarr({v['titre'] for v in e['liste'].values() if not v.get('hash') and not v.get('leve')})
    for v in e['liste'].values():
        if not v.get('hash') and v['titre'] in trouves:
            v['hash'] = trouves[v['titre']]
    # 22/12/2026 : infohash des autres (TorrentLeech) par les journaux de Decypharr
    sans = {v['titre'] for v in e['liste'].values() if not v.get('hash') and not v.get('leve')}
    if sans:
        trouves = hashs_decypharr(sans, iso(t0 - datetime.timedelta(hours=72)))
        for v in e['liste'].values():
            if not v.get('hash') and v['titre'] in trouves:
                v['hash'] = trouves[v['titre']]
    # echeances : controle par infohash avant de rendre la release
    verifs = 0
    for cle, v in sorted(e['liste'].items()):
        if v.get('leve') or lire_iso(v['expire']) > t0:
            continue
        verdict = None
        if v.get('hash') and not simuler:
            if verifs >= AD_MAX_PAR_PASSE:
                continue                                 # controle a la passe suivante (5 min)
            verifs += 1
            verdict = en_cache(v['hash'])
        if verdict is False and v.get('prolongations', 0) < PROLONGATIONS_MAX:
            v['prolongations'] = v.get('prolongations', 0) + 1
            v['expire'] = iso(t0 + datetime.timedelta(seconds=DUREE))
            log('toujours hors cache (infohash) -> liste noire prolongee de 48 h : %s [%s]' % (v['titre'], v['app']))
        else:
            v['leve'] = iso(t0)
            raison = {True: 'en cache AllDebrid', False: 'prolongations epuisees', None: 'echeance 48 h'}[verdict]
            log('%sliste noire levee (%s) : %s [%s]' % ('[simulation] ' if simuler else '', raison, v['titre'], v['app']), not simuler)
    # 22/12/2026 : controle anticipe (toutes les 12 h) des releases a infohash connu, avant l'echeance
    for cle, v in sorted(e['liste'].items(), key=lambda kv: kv[1].get('controle') or ''):
        if v.get('leve') or not v.get('hash') or simuler or verifs >= AD_MAX_PAR_PASSE:
            continue
        dernier = v.get('controle') or v.get('dernier') or v['premier']
        if lire_iso(dernier) > t0 - datetime.timedelta(seconds=CONTROLE_ANTICIPE):
            continue
        verifs += 1
        v['controle'] = iso(t0)
        if en_cache(v['hash']) is True:
            v['leve'] = iso(t0)
            log('liste noire levee (entree en cache AllDebrid, controle anticipe) : %s [%s]' % (v['titre'], v['app']))
    # purge des entrees levees depuis plus de 7 jours
    for cle in [c for c, v in e['liste'].items() if v.get('leve') and lire_iso(v['leve']) < t0 - datetime.timedelta(days=7)]:
        del e['liste'][cle]
    actifs = [v for v in e['liste'].values() if not v.get('leve')]
    if nouveaux or simuler:
        log('%s%d nouvel(le)s release(s) hors cache ; %d en liste noire' % ('[simulation] ' if simuler else '', nouveaux, len(actifs)), not simuler)
    appliquer_profils(e['liste'], simuler)
    garde_quota(e, simuler)
    if simuler:
        for v in sorted(actifs, key=lambda x: x['expire']):
            print('  %-6s %-12s x%-3d jusqu\'au %s  %s%s' % (v['app'], v['indexeur'][:12], v['nb'], v['expire'], v['titre'][:90], '  (hash)' if v.get('hash') else ''))
        return
    ecrire_etat(e)


def retour():
    e = lire_etat()
    retirer_profils()
    for nom, p in list(e.get('pauses', {}).items()):
        for a in p.get('apps', []):
            if regler_rss(a, nom, True):
                log('%s : RSS rallume dans %s' % (nom, a))
        del e['pauses'][nom]
    ecrire_etat(e)
    subprocess.run(['systemctl', 'disable', '--now', 'media-hors-cache.timer'], check=False)
    log('retour arriere fait : profils retires, RSS rallume, timer media-hors-cache arrete (etat conserve dans %s)' % ETAT)


def afficher_etat():
    e = lire_etat()
    actifs = [v for v in e['liste'].values() if not v.get('leve')]
    print('vu jusqu\'a :', e.get('vu'))
    print('RSS coupe :', e.get('pauses') or 'aucun')
    print('prises dans l\'heure :', prises_heure())
    print('%d release(s) en liste noire :' % len(actifs))
    for v in sorted(actifs, key=lambda x: x['expire']):
        print('  %-6s %-12s x%-3d jusqu\'au %s  %s' % (v['app'], v['indexeur'][:12], v['nb'], v['expire'], v['titre'][:90]))


def test():
    """Test d'acceptation V1-12 sur 72 h : 0 release prise plus de 2 fois ; « Grab Limit » <= reference / 5."""
    con = sqlite3.connect(f'file:{PROWLARR_DB}?mode=ro', uri=True, timeout=10)
    rep = con.execute("SELECT json_extract(Data,'$.source'), json_extract(Data,'$.grabTitle'), count(*) FROM History WHERE EventType=1 "
                      "AND Date > datetime('now','-72 hours') GROUP BY 1,2 HAVING count(*) > 2 ORDER BY 3 DESC").fetchall()
    con.close()
    gl = 0
    for app in APPS:
        p = subprocess.run(['docker', 'logs', '--since', '72h', APPS[app][1]], capture_output=True, text=True, errors='replace', timeout=300)
        gl += sum(1 for l in (p.stdout + p.stderr).splitlines() if 'API Grab Limit reached' in l)
    cible = REFERENCE_GRAB_LIMIT_72H // 5
    print('releases prises plus de 2 fois en 72 h : %d %s' % (len(rep), 'OK' if not rep else 'ECHEC'))
    for s, t, n in rep[:15]:
        print('   %s x%d %s' % (s, n, (t or '')[:90]))
    print('« Grab Limit » en 72 h : %d (reference %d, cible <= %d) %s' % (gl, REFERENCE_GRAB_LIMIT_72H, cible, 'OK' if gl <= cible else 'ECHEC'))
    print('(le test n\'est probant qu\'apres 72 h de fonctionnement, soit le 21/12/2026 vers 19:00)')
    return 0 if not rep and gl <= cible else 1


if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else ''
    if mode == '--simuler':
        passe(True)
    elif mode == '--appliquer':
        passe(False)
    elif mode == '--retour':
        retour()
    elif mode == '--etat':
        afficher_etat()
    elif mode == '--test':
        sys.exit(test())
    else:
        print('modes : --simuler | --appliquer | --retour | --etat | --test')
        sys.exit(2)
