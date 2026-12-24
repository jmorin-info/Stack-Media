#!/usr/bin/env python3
"""Côté Kodi, après le nettoyage station du 19/12/2026 (plan/produit-20261218/A-FAIRE-KODI-APRES-NETTOYAGE.md, sections 1 à 4).

usage : python3 -I kodi-apres-nettoyage.py --simuler | --appliquer
  1. Marvels (32) et Dragon Ball (12) : état vu relevé, RemoveTVShow, scan ciblé des 8 nouveaux dossiers, état reporté par nom de fichier.
  2. Fiches de séries vides 107 à 113 : RemoveTVShow (seulement si titre attendu et 0 épisode).
  3. Épisodes dont le fichier n'existe plus : Mr. Robot 1304-1313, Hanna 953-960, The Expanse 3061-3068. Retrait SEULEMENT si une autre
     fiche du même épisode (même série, saison, épisode) existe et si le fichier n'existe plus sur la station ; état vu reporté dessus
     (compteur, reprise, dernière lecture) seulement s'il apporte quelque chose. Aucun autre changement.
  4. Breaking Bad S03 : retrait des fiches qui pointent vers un .m4v de « Season 03/ » ; contrôle des 13 épisodes.
Garde-fous : hostname + os-release CoreELEC, aucune lecture (contrôle avant CHAQUE écriture), KODI-VERROU posé pendant les écritures,
jamais VideoLibrary.Clean, aucune commande CEC. Copie de l'état d'avant : sauvegardes/finitions-kodi-20261219/apres-nettoyage-<TS>.json.
Rejouable : ce qui est déjà fait est sauté.
"""
import base64, json, os, subprocess, sys, time, urllib.request

PILE = '/srv/media-stack'
VERROU = PILE + '/KODI-VERROU'
SMB = {'smb://10.0.0.10/trident/series/': '/srv/media/trident/Séries/', 'smb://10.0.0.10/media/tv/': '/srv/media/library/tv/'}
NOUVEAUX = ['Marvels - Cloak and Dagger', 'Marvels - Iron Fist', 'Marvels - Luke Cage', 'Marvels - Runaways',
            'Dragon Ball Z', 'Dragon Ball Super', 'Dragon Ball GT', 'Dragon Ball Super Heroes']
VIDES = {107: 'My Hero Academia', 108: 'Nu', 109: 'Rick et Morty', 110: 'Saint Seiya - The Lost Canvas', 111: 'The Witcher', 112: 'Toon', 113: 'Valeria'}
EPISODES = {'Mr. Robot': range(1304, 1314), 'Hanna': range(953, 961), 'The Expanse': range(3061, 3069)}
PROPS = ['title', 'season', 'episode', 'file', 'playcount', 'resume', 'lastplayed', 'dateadded', 'tvshowid', 'showtitle']


def env(f):
    d = {}
    for l in open(f'{PILE}/secrets/{f}', encoding='utf-8'):
        l = l.strip()
        if '=' in l and not l.startswith('#'):
            k, v = l.split('=', 1); d[k.replace('export ', '')] = v.strip().strip('"').strip("'")
    return d


A = env('apps.env'); M = env('media.env')
HOTE = M['COREELEC_HOST']
AUTH = base64.b64encode(f"{A['KODI_WEB_USER']}:{A['KODI_WEB_PASSWORD']}".encode()).decode()
APPLIQUER = '--appliquer' in sys.argv
if not APPLIQUER and '--simuler' not in sys.argv:
    sys.exit(__doc__)
JOURNAL = []


import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); import lib_commun as lc
def rpc(m, p=None, delai=60):
    return lc.kodi_rpc(m, p, timeout=delai)      # lib_commun.kodi_rpc (22/12/2026) : repli CPL, liste noire, erreurs claires


def coreelec():
    pw = M['COREELEC_PASSWORD']
    d = '/dev/shm/kodi-apres-nettoyage'; os.makedirs(d, mode=0o700, exist_ok=True)
    open(d + '/pw', 'w').write(pw); os.chmod(d + '/pw', 0o600)
    open(d + '/ap', 'w').write(f'#!/bin/sh\ncat {d}/pw\n'); os.chmod(d + '/ap', 0o700)
    try:
        out = subprocess.run(['ssh', '-o', 'ConnectTimeout=8', '-o', f'UserKnownHostsFile={PILE}/config/kodi-ssh/known_hosts',
                              '-o', 'PubkeyAuthentication=no', '-o', 'NumberOfPasswordPrompts=1', '-o', 'LogLevel=ERROR', f'root@{HOTE}',
                              'hostname; grep "^NAME=" /etc/os-release'], env=dict(os.environ, SSH_ASKPASS=d + '/ap', SSH_ASKPASS_REQUIRE='force'),
                             capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL).stdout
    finally:
        for f in ('pw', 'ap'):
            try: os.remove(f'{d}/{f}')
            except OSError: pass
    if not (out.startswith('CoreELEC') and 'CoreELEC' in out.splitlines()[-1]):
        sys.exit('cible non CoreELEC : arrêt')


def sans_lecture():
    if rpc('Player.GetActivePlayers'):
        raise SystemExit('lecture en cours : arrêt immédiat (rien de plus n\'est écrit)')


class Verrou:
    def __enter__(self):
        if not APPLIQUER:
            return self
        sans_lecture()
        fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY)   # échoue si quelqu'un d'autre le tient
        os.write(fd, f"kodi-apres-nettoyage {time.strftime('%F %T')} pid {os.getpid()}\n".encode()); os.close(fd)
        return self

    def __exit__(self, *a):
        if APPLIQUER and os.path.exists(VERROU) and open(VERROU).read().startswith('kodi-apres-nettoyage'):
            os.remove(VERROU)


def ecrire(m, p, quoi):
    JOURNAL.append({'methode': m, 'params': p, 'quoi': quoi})
    print(('  ÉCRIT  ' if APPLIQUER else '  (simul.) ') + quoi)
    if APPLIQUER:
        sans_lecture()
        rpc(m, p)


def existe(p):
    """Existence réelle vue de la station : un lien Decypharr pointe vers /mnt/debrid (chemin des conteneurs), monté ici sous /srv/media/debrid."""
    if p and os.path.islink(p):
        t = os.readlink(p)
        if t.startswith('/mnt/debrid/'):
            t = '/srv/media/debrid/' + t[len('/mnt/debrid/'):]
        return os.path.exists(t if os.path.isabs(t) else os.path.join(os.path.dirname(p), t))
    return bool(p) and os.path.exists(p)


def station(f):
    for a, b in SMB.items():
        if f.startswith(a):
            return b + f[len(a):]
    return None


def episodes(tvshowid):
    return (rpc('VideoLibrary.GetEpisodes', {'tvshowid': tvshowid, 'properties': PROPS}) or {}).get('episodes', [])


def etat(e):
    return {'playcount': e.get('playcount', 0), 'resume': e.get('resume') or {}, 'lastplayed': e.get('lastplayed') or '', 'dateadded': e.get('dateadded') or ''}


def reporter(cible, ancien, quoi):
    """Report de l'état vu seulement s'il apporte quelque chose à la fiche gardée."""
    p = {'episodeid': cible['episodeid']}
    if ancien['playcount'] > (cible.get('playcount') or 0):
        p['playcount'] = ancien['playcount']
    if (ancien['resume'].get('position') or 0) > 0 and not (cible.get('resume') or {}).get('position'):
        p['resume'] = {'position': ancien['resume']['position'], 'total': ancien['resume'].get('total') or 0}
    if ancien['lastplayed'] and ancien['lastplayed'] > (cible.get('lastplayed') or ''):
        p['lastplayed'] = ancien['lastplayed']
    if len(p) > 1:
        ecrire('VideoLibrary.SetEpisodeDetails', p, f"{quoi} : état reporté sur {cible['episodeid']} {p}")


def attendre_scan(t0):
    time.sleep(2)
    while rpc('XBMC.GetInfoBooleans', {'booleans': ['Library.IsScanningVideo']}).get('Library.IsScanningVideo'):
        if time.time() - t0 > 900:
            raise SystemExit('scan trop long : arrêt')
        time.sleep(3)


def section1(avant):
    print('== 1. Marvels et Dragon Ball')
    shows = {s['tvshowid']: s for s in rpc('VideoLibrary.GetTVShows', {'properties': ['title', 'file']})['tvshows']}
    etats = {}
    for sid, dossier in ((12, 'Dragon Ball/'), (32, 'Marvels/')):
        s = shows.get(sid)
        if not s:
            print(f'  fiche {sid} déjà retirée'); continue
        if not s['file'].endswith('/trident/series/' + dossier):
            raise SystemExit(f'fiche {sid} inattendue : {s["file"]}')
        eps = episodes(sid)
        avant[f'serie-{sid}'] = eps
        for e in eps:
            if e['playcount'] or (e['resume'] or {}).get('position') or e['lastplayed']:
                etats[e['file'].rsplit('/', 1)[-1]] = etat(e)
        print(f'  {sid} {s["title"]} : {len(eps)} épisodes, {sum(1 for e in eps if e["playcount"])} vus, état à reporter : {len(etats)}')
        ecrire('VideoLibrary.RemoveTVShow', {'tvshowid': sid}, f'RemoveTVShow {sid} {s["title"]}')
    avant['etats-section1'] = etats
    for n in NOUVEAUX:
        d = f'smb://10.0.0.10/trident/series/{n}/'
        if not os.path.isdir(station(d)):
            raise SystemExit(f'dossier absent sur la station : {station(d)}')
        deja = [s for s in shows.values() if s['file'] == d]
        if deja:
            print(f'  {n} : déjà une fiche ({deja[0]["tvshowid"]}), pas de scan'); continue
        t0 = time.time()
        ecrire('VideoLibrary.Scan', {'directory': d, 'showdialogs': False}, f'scan ciblé {d}')
        if APPLIQUER:
            attendre_scan(t0)
    if APPLIQUER:
        shows = {s['tvshowid']: s for s in rpc('VideoLibrary.GetTVShows', {'properties': ['title', 'file', 'episode']})['tvshows']}
        total = 0
        for n in NOUVEAUX:
            f = [s for s in shows.values() if s['file'] == f'smb://10.0.0.10/trident/series/{n}/']
            nb = f[0]['episode'] if f else 0; total += nb
            print(f'  contrôle {n} : {"fiche " + str(f[0]["tvshowid"]) + " " + f[0]["title"] if f else "ABSENTE"}, {nb} épisodes')
            for e in (episodes(f[0]['tvshowid']) if f else []):
                a = etats.get(e['file'].rsplit('/', 1)[-1])
                if a:
                    reporter(e, a, f'{n} {e["file"].rsplit("/", 1)[-1][:50]}')
        print(f'  total épisodes des 8 fiches : {total} (attendu : Marvel 75, Dragon Ball 504)')


def section2(avant):
    print('== 2. Fiches de séries vides')
    shows = {s['tvshowid']: s for s in rpc('VideoLibrary.GetTVShows', {'properties': ['title', 'file', 'episode']})['tvshows']}
    for sid, titre in VIDES.items():
        s = shows.get(sid)
        if not s:
            print(f'  {sid} {titre} : déjà absente'); continue
        if s['title'] != titre or s['episode'] != 0:
            print(f'  {sid} : INATTENDU ({s["title"]}, {s["episode"]} épisodes), laissé'); continue
        avant[f'vide-{sid}'] = s
        ecrire('VideoLibrary.RemoveTVShow', {'tvshowid': sid}, f'RemoveTVShow {sid} {titre} (0 épisode, dossier en corbeille)')


def section3(avant):
    print('== 3. Épisodes dont le fichier n\'existe plus')
    for serie, ids in EPISODES.items():
        for eid in ids:
            try:
                e = rpc('VideoLibrary.GetEpisodeDetails', {'episodeid': eid, 'properties': PROPS})['episodedetails']
            except RuntimeError:
                print(f'  {serie} {eid} : déjà absent'); continue
            if e['showtitle'] != serie:
                print(f'  {eid} : INATTENDU ({e["showtitle"]}), laissé'); continue
            loc = station(e['file'])
            if loc is None or os.path.lexists(loc):
                print(f'  {serie} {eid} : fichier encore présent ou chemin inconnu ({e["file"][-60:]}), laissé'); continue
            freres = [x for x in episodes(e['tvshowid']) if x['season'] == e['season'] and x['episode'] == e['episode'] and x['episodeid'] != eid
                      and existe(station(x['file']))]
            if not freres:
                print(f'  {serie} {eid} S{e["season"]:02d}E{e["episode"]:02d} : aucune fiche valide du même épisode, laissé'); continue
            avant[f'episode-{eid}'] = e
            reporter(freres[0], etat(e), f'{serie} S{e["season"]:02d}E{e["episode"]:02d} ({eid} -> {freres[0]["episodeid"]})')
            ecrire('VideoLibrary.RemoveEpisode', {'episodeid': eid},
                   f'RemoveEpisode {eid} {serie} S{e["season"]:02d}E{e["episode"]:02d} (gardé : {freres[0]["episodeid"]})')


def section4(avant):
    print('== 4. Breaking Bad S03')
    bb = [s for s in rpc('VideoLibrary.GetTVShows', {'properties': ['title']})['tvshows'] if s['title'] == 'Breaking Bad']
    if not bb:
        print('  Breaking Bad absente'); return
    eps = [e for e in episodes(bb[0]['tvshowid']) if e['season'] == 3]
    for e in eps:
        if '/Season 03/' in e['file'] and e['file'].lower().endswith('.m4v'):
            avant[f'bb-{e["episodeid"]}'] = e
            ecrire('VideoLibrary.RemoveEpisode', {'episodeid': e['episodeid']}, f'RemoveEpisode {e["episodeid"]} BB S03E{e["episode"]:02d} (clip m4v)')
    avi = sorted({e['episode'] for e in eps if e['file'].lower().endswith('.avi')})
    if len(avi) < 13:
        d = 'smb://10.0.0.10/trident/series/Breaking Bad/Breaking Bad Season 3/'
        if not os.path.isdir(station(d)):
            raise SystemExit('dossier BB S03 absent sur la station')
        t0 = time.time()
        ecrire('VideoLibrary.Scan', {'directory': d, 'showdialogs': False}, f'scan ciblé {d} ({len(avi)}/13 épisodes S03 dans Kodi)')
        if APPLIQUER:
            attendre_scan(t0)
            eps = [e for e in episodes(bb[0]['tvshowid']) if e['season'] == 3]
            avi = sorted({e['episode'] for e in eps if e['file'].lower().endswith('.avi')})
    print(f'  S03 : {len(eps)} fiches, épisodes en .avi : {avi} ({len(avi)}/13)')
    absents = [e['file'] for e in eps if not existe(station(e['file']))]
    print(f'  fiches S03 dont le fichier manque : {len(absents)} {absents[:3]}')


coreelec()
sans_lecture()
avant = {}
TS = time.strftime('%Y%m%d-%H%M%S')
with Verrou():
    for f in (section1, section2, section3, section4):
        f(avant)
        if APPLIQUER:                                   # état d'avant écrit après chaque section (rien de perdu si arrêt)
            os.makedirs(f'{PILE}/sauvegardes/finitions-kodi-20261219', exist_ok=True)
            json.dump({'avant': avant, 'ecritures': JOURNAL}, open(f'{PILE}/sauvegardes/finitions-kodi-20261219/apres-nettoyage-{TS}.json', 'w'),
                      ensure_ascii=False, indent=1)
if APPLIQUER:
    os.makedirs(f'{PILE}/sauvegardes/finitions-kodi-20261219', exist_ok=True)
    p = f'{PILE}/sauvegardes/finitions-kodi-20261219/apres-nettoyage-{TS}.json'
    json.dump({'avant': avant, 'ecritures': JOURNAL}, open(p, 'w'), ensure_ascii=False, indent=1)
    print('état d\'avant et journal :', p)
print(f'{len(JOURNAL)} écriture(s) {"faites" if APPLIQUER else "prévues"}')
