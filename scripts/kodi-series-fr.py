#!/usr/bin/env python3
"""V3-05 (19/12/2026, B2-15) : fiches de séries Kodi en français, par lots de 10, après la coupure du NFO Sonarr.

Préalable (fait sur la station) : Sonarr « Kodi (XBMC) / Emby » seriesMetadata et episodeMetadata à faux, seriesMetadataUrl et images
gardés ; RefreshSeries : chaque tvshow.nfo géré par Sonarr ne contient plus que l'URL TheTVDB (le scraper TMDb de Kodi, réglé en fr-FR,
retrouve la série par son identifiant, sans recherche par titre). Les NFO d'épisodes (dont les 493 NFO de renumérotation) ne sont PAS
touchés : refreshepisodes=false.

usage : python3 -I kodi-series-fr.py --simuler | --appliquer [--max N] | --retour FICHIER_AVANT.json
  --appliquer : CoreELEC vérifié ; par lot de 10 : aucune lecture, KODI-VERROU pris, VideoLibrary.RefreshTVShow (ignorenfo=false,
                refreshepisodes=false) série par série, attente de la fin (Library.IsScanningVideo), contrôle : identifiants tvdb/tmdb
                inchangés ; verrou rendu entre deux lots. Arrêt net si une lecture démarre, si Kodi ne répond plus en 120 s, ou si un
                identifiant change (la série fautive est listée). État d'avant : sauvegardes/kodi-series-fr/avant-<TS>.json
  --exclure "T1,T2" : séries laissées de côté (titres Kodi exacts), par ex. une série en cours de visionnage
  --retour    : remet titre, titre original, résumé, genres, classification et étiquettes d'avant par VideoLibrary.SetTVShowDetails
                (complément : réactiver le NFO Sonarr, voir CONFIG-APPLIQUEE § 41).
Aucune commande CEC, aucun Clean, aucun scan de dossier, aucun changement de profil. Secrets jamais affichés.
"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request

PILE = '/srv/media-stack'
VERROU = PILE + '/KODI-VERROU'
SAUV = PILE + '/sauvegardes/kodi-series-fr'
LOCAL = [('smb://10.0.0.10/media/tv/', '/srv/media/library/tv/'), ('smb://10.0.0.10/trident/series/', '/srv/media/trident/Séries/')]
PROPS = ['title', 'originaltitle', 'plot', 'genre', 'mpaa', 'tag', 'uniqueid', 'file', 'year']
LOT = 10
GENRES_ENF = {'animation', 'family', 'famille', 'familial', 'kids', 'children'}
MPAA_EXCL = {'tv-ma', 'tv-14', 'rated 18', 'rated 16', 'fr-18', 'fr-16', '16', 'rated tv-ma'}


def sec(cle, fichier):
    for l in open(f'{PILE}/secrets/{fichier}', encoding='utf-8'):
        if l.startswith(cle + '='): return l.split('=', 1)[1].strip()
    raise SystemExit('secret manquant : ' + cle)


HOTE = sec('COREELEC_HOST', 'media.env')
AUTH = 'Basic ' + base64.b64encode(f"{sec('KODI_WEB_USER', 'apps.env')}:{sec('KODI_WEB_PASSWORD', 'apps.env')}".encode()).decode()


import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); import lib_commun as lc
def rpc(m, p=None, delai=60):
    return lc.kodi_rpc(m, p, timeout=delai)      # lib_commun.kodi_rpc (22/12/2026) : repli CPL, liste noire, erreurs claires


def lecture_vide(): return rpc('Player.GetActivePlayers') == []


def coreelec():
    d = tempfile.mkdtemp(dir='/dev/shm')
    try:
        os.chmod(d, 0o700)
        open(d + '/pw', 'w').write(sec('COREELEC_PASSWORD', 'media.env')); os.chmod(d + '/pw', 0o600)
        open(d + '/ap', 'w').write(f"#!/bin/sh\ncat '{d}/pw'\n"); os.chmod(d + '/ap', 0o700)
        r = subprocess.run(['ssh', '-o', 'ConnectTimeout=8', '-o', f'UserKnownHostsFile={PILE}/config/kodi-ssh/known_hosts', '-o',
                            'PubkeyAuthentication=no', '-o', 'PreferredAuthentications=password,keyboard-interactive', '-o',
                            'NumberOfPasswordPrompts=1', '-o', 'LogLevel=ERROR', f'root@{HOTE}', 'hostname; cat /etc/os-release'],
                           env=dict(os.environ, SSH_ASKPASS=d + '/ap', SSH_ASKPASS_REQUIRE='force'), stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=30)
        l = r.stdout.splitlines()
        return bool(l) and l[0] == 'CoreELEC' and 'NAME="CoreELEC"' in r.stdout and '21.3' in r.stdout
    finally:
        subprocess.run(['rm', '-rf', d])


def local(p):
    for a, b in LOCAL:
        if p.startswith(a): return b + p[len(a):]
    return None


def nfo_url_seule(s):
    l = local(s['file'])
    if not l: return False
    try: t = open(os.path.join(l, 'tvshow.nfo'), encoding='utf-8', errors='replace').read().strip()
    except FileNotFoundError: return False
    return t.startswith('http') and '\n' not in t and 'thetvdb.com' in t


def enfants(series):
    r = []
    for s in series:
        g = {x.lower() for x in s.get('genre') or []}
        if g & GENRES_ENF and (s.get('mpaa') or '').lower() not in MPAA_EXCL: r.append(s['label'])
    return sorted(r)


def prendre():
    if not lecture_vide(): raise SystemExit('lecture en cours : arrêt')
    try: fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError: raise SystemExit('KODI-VERROU présent : ' + open(VERROU).read()[:70].strip())
    os.write(fd, f'agent v3-kodi series-fr pid {os.getpid()} {time.strftime("%F %T")}\n'.encode()); os.close(fd)
    if not lecture_vide(): rendre(); raise SystemExit('lecture démarrée : arrêt')


def rendre():
    try:
        if open(VERROU).read().startswith('agent v3-kodi series-fr'): os.remove(VERROU)
    except FileNotFoundError: pass


def attendre_fin_scan(delai=120):
    t = time.time(); time.sleep(1.5)
    while time.time() - t < delai:
        if not rpc('XBMC.GetInfoBooleans', {'booleans': ['Library.IsScanningVideo']}, 20)['Library.IsScanningVideo']: return True
        time.sleep(1.5)
    return False


def main(a):
    if not a or a[0] not in ('--simuler', '--appliquer', '--retour'): print(__doc__); return 2
    series = rpc('VideoLibrary.GetTVShows', {'properties': PROPS}, 120)['tvshows']
    if a[0] == '--retour':
        av = json.load(open(a[1], encoding='utf-8'))['series']
        if not coreelec(): print('cible non CoreELEC'); return 1
        ids = list(av)
        for i in range(0, len(ids), LOT):
            prendre()
            try:
                for k in ids[i:i + LOT]:
                    s = av[k]
                    rpc('VideoLibrary.SetTVShowDetails', {'tvshowid': int(k), 'title': s['title'], 'originaltitle': s['originaltitle'],
                                                         'plot': s['plot'], 'genre': s['genre'], 'mpaa': s['mpaa'], 'tag': s['tag']})
            finally: rendre()
        print(f'{len(ids)} fiches remises'); return 0
    cibles = [s for s in series if nfo_url_seule(s)]
    print(f'{len(series)} séries Kodi ; {len(cibles)} avec un tvshow.nfo « URL seule » (Sonarr) : à actualiser en français')
    print(f'profil Enfants (règles kit-enfants-series.xsp) avant : {len(enfants(series))} séries')
    if '--anglais' in a:                     # rattrapage 22/12 : seulement les séries dont le résumé est encore en anglais (heuristique : mots anglais courants, aucun mot français courant)
        import re
        def en(s): p = (s.get('plot') or '').lower(); return bool(re.search(r'\b(the|and|with|his|her|their)\b', p)) and not re.search(r'\b(le|la|les|des|une|est|dans)\b', p)
        cibles = [s for s in cibles if en(s)]; print(f'résumé anglais : {len(cibles)} séries')
    if '--max' in a: cibles = cibles[:int(a[a.index('--max') + 1])]
    if '--exclure' in a:                     # finitions 19/12 : --exclure "Hanna,Nocturne,Pokémon" (titres Kodi, sans tenir compte de la casse)
        ex = {x.strip().lower() for x in a[a.index('--exclure') + 1].split(',') if x.strip()}
        print('exclues : ' + ', '.join(s['label'] for s in cibles if s['label'].lower() in ex))
        cibles = [s for s in cibles if s['label'].lower() not in ex]
    if a[0] == '--simuler':
        for s in cibles[:12]: print(f"  {s['tvshowid']:4} {s['label']}")
        return 0
    if not coreelec(): print('cible non CoreELEC : arrêt'); return 1
    os.makedirs(SAUV, exist_ok=True); ts = time.strftime('%Y%m%d-%H%M%S'); fav = f'{SAUV}/avant-{ts}.json'
    json.dump({'date': ts, 'series': {str(s['tvshowid']): s for s in cibles}, 'enfants_avant': enfants(series)},
              open(fav, 'w', encoding='utf-8'), ensure_ascii=False)
    print('état d’avant : ' + fav)
    faits, changes, fautes = 0, [], []
    for i in range(0, len(cibles), LOT):
        prendre()
        try:
            for s in cibles[i:i + LOT]:
                rpc('VideoLibrary.RefreshTVShow', {'tvshowid': s['tvshowid'], 'ignorenfo': False, 'refreshepisodes': False})
                if not attendre_fin_scan():
                    raise SystemExit(f"actualisation de « {s['label']} » non terminée en 120 s : arrêt (verrou rendu)")
                n = rpc('VideoLibrary.GetTVShowDetails', {'tvshowid': s['tvshowid'], 'properties': PROPS}, 30)['tvshowdetails']
                faits += 1
                u0, u1 = s.get('uniqueid') or {}, n.get('uniqueid') or {}
                if any(u0.get(k) and u1.get(k) and u0[k] != u1[k] for k in ('tvdb', 'tmdb')):
                    fautes.append((s['tvshowid'], s['label'], u0, u1))
                if n['title'] != s['title']: changes.append((s['label'], n['title']))
        finally:
            rendre()
        print(f'  lot {i // LOT + 1} : {faits}/{len(cibles)} actualisées ; titres changés : {len(changes)}', flush=True)
        if fautes:
            print('ARRÊT : identifiant changé : ' + '; '.join(f'{f[0]} {f[1]} {f[2]} -> {f[3]}' for f in fautes)); break
        time.sleep(3)
    apres = rpc('VideoLibrary.GetTVShows', {'properties': PROPS}, 120)['tvshows']
    e0, e1 = set(json.load(open(fav))['enfants_avant']), set(enfants(apres))
    rapport = {'faites': faits, 'titres_changes': changes, 'identifiants_changes': fautes,
               'enfants_entrees': sorted(e1 - e0), 'enfants_sorties': sorted(e0 - e1)}
    json.dump(rapport, open(f'{SAUV}/rapport-{ts}.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f"{faits} actualisées, {len(changes)} titres changés, {len(fautes)} identifiants changés ; profil Enfants : "
          f"+{len(e1 - e0)} {sorted(e1 - e0)[:6]} / -{len(e0 - e1)} {sorted(e0 - e1)[:6]}")
    for x in changes[:12]: print(f'  {x[0]} -> {x[1]}')
    print(f'retour : python3 -I {os.path.abspath(__file__)} --retour {fav}')
    return 0 if not fautes else 1


if __name__ == '__main__':
    try: sys.exit(main(sys.argv[1:]))
    finally: rendre()
