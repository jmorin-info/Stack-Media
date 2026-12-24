#!/usr/bin/env python3
"""V3-03 (19/12/2026) : synchronisation des étiquettes qualité de la station vers Kodi (box AM6B+).

Étiquettes gérées (et seulement elles) :
  films  : dv-fel, dv-mel, dv-p8, dv-p5 (profil DV LU dans le fichier, table `sonde` de config/qualite/etat.db),
           atmos (TrueHD Atmos ou E-AC3 Atmos dans une piste), dtsx (DTS:X), vo-<code> (langue originale Radarr),
           type-anime (animation japonaise), type-animation (autre animation)
  séries : vo-<code>, type-anime (seriesType anime, ou animation japonaise), type-animation
Écriture par FUSION : étiquettes Kodi existantes (TMDb, « anime », etc.) conservées ; seules les étiquettes gérées sont
ajoutées ou retirées, et seulement sur les fiches qui diffèrent (VideoLibrary.SetMovieDetails / SetTVShowDetails, `tag`).

usage : python3 -I kodi-etiquettes-qualite.py --simuler | --appliquer | --verifier | --retour FICHIER_AVANT.json
  --simuler   calcule et affiche les différences (lecture seule)
  --appliquer CoreELEC vérifié (hostname + os-release), aucune lecture en cours, KODI-VERROU pris par blocs de 50
              écritures puis rendu ; arrêt net si une lecture démarre. Copie d'avant : sauvegardes/kodi-etiquettes/avant-<TS>.json
  --verifier  2e passage : code 0 si 0 différence
  --retour    remet, sur les fiches modifiées, la liste d'étiquettes exacte d'avant (mêmes garde-fous)
Aucune commande CEC, aucun scan, aucun Clean, aucun changement de profil. Secrets jamais affichés.
"""
import json, os, re, subprocess, sys, tempfile, time, urllib.request, base64
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import verrous; verrous.sigterm()   # REVUE-CODE I-5 : SIGTERM -> finally exécuté, verrou rendu
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'qualite'))
import qualite_lib as Q

PILE = '/srv/media-stack'
VERROU = PILE + '/KODI-VERROU'
SAUV = PILE + '/sauvegardes/kodi-etiquettes'
STATION = '10.0.0.10'
ARR_KODI = [('/data/library/movies/', f'smb://{STATION}/media/movies/'), ('/data/library/tv/', f'smb://{STATION}/media/tv/'),
            ('/data/trident/films/', f'smb://{STATION}/trident/films/'), ('/data/trident/series/', f'smb://{STATION}/trident/series/')]
GEREE = re.compile(r'^(dv-(fel|mel|p8|p5)|atmos|dtsx|vo-[a-z]{2,3}|type-(anime|animation)|src-[ah])$')
# finitions 19/12 (lot 2) : provenance du fichier lu par Kodi : src-a = lien vers le montage AllDebrid (streaming), src-h = fichier réel
# (WD, Trident, USB de la box). Série : src-a et/ou src-h selon ses épisodes. Lu sur la station (lien symbolique), jamais sur la box.
STATION_LOCAL = [(f'smb://{STATION}/trident/films/', '/srv/media/trident/Films/'), (f'smb://{STATION}/trident/series/', '/srv/media/trident/Séries/'),
                 (f'smb://{STATION}/media/movies/', '/srv/media/library/movies/'), (f'smb://{STATION}/media/tv/', '/srv/media/library/tv/')]


def provenance(fichier_kodi):
    if fichier_kodi.startswith('/var/media/') or fichier_kodi.startswith('/storage/'):
        return 'src-h'                                   # disque branché sur la box
    for a, b in STATION_LOCAL:
        if fichier_kodi.startswith(a):
            loc = b + fichier_kodi[len(a):]
            if os.path.islink(loc):
                return 'src-a' if '/debrid/' in os.readlink(loc) else 'src-h'
            return 'src-h' if os.path.exists(loc) else None
    return None

LANGUES = {'English': 'en', 'French': 'fr', 'Japanese': 'ja', 'German': 'de', 'Spanish': 'es', 'Chinese': 'zh', 'Italian': 'it',
           'Danish': 'da', 'Russian': 'ru', 'Norwegian': 'no', 'Korean': 'ko', 'Swedish': 'sv', 'Dutch': 'nl', 'Flemish': 'nl',
           'Turkish': 'tr', 'Finnish': 'fi', 'Polish': 'pl', 'Hebrew': 'he', 'Czech': 'cs', 'Arabic': 'ar', 'Romanian': 'ro',
           'Portuguese': 'pt', 'Portuguese (Brazil)': 'pt', 'Hindi': 'hi', 'Thai': 'th', 'Icelandic': 'is', 'Greek': 'el',
           'Hungarian': 'hu', 'Ukrainian': 'uk', 'Indonesian': 'id', 'Vietnamese': 'vi', 'Persian': 'fa', 'Tamil': 'ta',
           'Telugu': 'te', 'Cantonese': 'zh', 'Mandarin': 'zh', 'Catalan': 'ca', 'Serbian': 'sr', 'Croatian': 'hr',
           'Bulgarian': 'bg', 'Estonian': 'et', 'Latvian': 'lv', 'Lithuanian': 'lt', 'Slovak': 'sk', 'Slovenian': 'sl',
           'Malay': 'ms', 'Tagalog': 'tl', 'Bengali': 'bn', 'Urdu': 'ur', 'Georgian': 'ka', 'Albanian': 'sq'}
DV = {'7-FEL': 'dv-fel', '7-MEL': 'dv-mel', '8': 'dv-p8', '5': 'dv-p5'}
BLOC = 50
ETIQ_RADARR = {}


def sec(cle, fichier):
    for l in open(f'{PILE}/secrets/{fichier}', encoding='utf-8'):
        if l.startswith(cle + '='):
            return l.split('=', 1)[1].strip()
    raise SystemExit(f'secret manquant : {cle}')


HOTE = sec('COREELEC_HOST', 'media.env')
AUTH = 'Basic ' + base64.b64encode(f"{sec('KODI_WEB_USER', 'apps.env')}:{sec('KODI_WEB_PASSWORD', 'apps.env')}".encode()).decode()


import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); import lib_commun as lc
def rpc(methode, params=None, delai=60):
    return lc.kodi_rpc(methode, params, timeout=delai)      # lib_commun.kodi_rpc (22/12/2026) : repli CPL, liste noire, erreurs claires


def lecture_vide():
    return rpc('Player.GetActivePlayers') == []


def coreelec():
    """hostname CoreELEC + os-release CoreELEC 21.3 par SSH (SSH_ASKPASS, fichier 600 en /dev/shm)."""
    d = tempfile.mkdtemp(dir='/dev/shm')
    try:
        os.chmod(d, 0o700)
        with open(d + '/pw', 'w') as f: f.write(sec('COREELEC_PASSWORD', 'media.env'))
        os.chmod(d + '/pw', 0o600)
        with open(d + '/ap', 'w') as f: f.write(f"#!/bin/sh\ncat '{d}/pw'\n")
        os.chmod(d + '/ap', 0o700)
        env = dict(os.environ, SSH_ASKPASS=d + '/ap', SSH_ASKPASS_REQUIRE='force')
        r = subprocess.run(['ssh', '-o', 'ConnectTimeout=8', '-o', 'StrictHostKeyChecking=accept-new', '-o',
                            f'UserKnownHostsFile={PILE}/config/kodi-ssh/known_hosts', '-o', 'PubkeyAuthentication=no',
                            '-o', 'PreferredAuthentications=password,keyboard-interactive', '-o', 'NumberOfPasswordPrompts=1',
                            '-o', 'LogLevel=ERROR', f'root@{HOTE}', 'hostname; cat /etc/os-release'],
                           env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        lignes = r.stdout.splitlines()
        return bool(lignes) and lignes[0] == 'CoreELEC' and 'NAME="CoreELEC"' in r.stdout and '21.3' in r.stdout
    finally:
        subprocess.run(['rm', '-rf', d])


def vers_kodi(chemin):
    for a, k in ARR_KODI:
        if chemin.startswith(a):
            return k + chemin[len(a):]
    return None


def code_langue(ol):
    nom = (ol or {}).get('name') or ''
    return LANGUES.get(nom)


def voulues_film(film, db):
    v = set()
    f = film['movieFile']
    mi = f.get('mediaInfo') or {}
    if 'DV' in (mi.get('videoDynamicRangeType') or ''):
        # profil DV lu dans le fichier (sonde de qualite-inventaire / qualite-dv), sans relire le fichier ici
        ligne = db.execute('SELECT dv FROM sonde WHERE fichier_id=? AND taille=? AND erreur IS NULL', (f['id'], f['size'])).fetchone()
        dv = ligne[0] if ligne else None
        if dv is None:   # repli : étiquettes Radarr posées par qualite-inventaire --etiqueter
            lab = {ETIQ_RADARR.get(t) for t in film.get('tags') or []}
            dv = '7-FEL' if 'dv-fel' in lab else '7-MEL' if 'dv-mel' in lab else '8' if 'dv-reel-p8' in lab else '5' if 'dv-reel-p5' in lab else None
        if dv in DV: v.add(DV[dv])
    codecs = [a.get('codec', '') for a in (mi.get('audioStreams') or [])] or [mi.get('audioCodec', '')]
    if any('Atmos' in c for c in codecs): v.add('atmos')
    if any(c in ('DTS-X', 'DTS:X') for c in codecs): v.add('dtsx')
    c = code_langue(film.get('originalLanguage'))
    if c: v.add('vo-' + c)
    if 'Animation' in (film.get('genres') or []):
        v.add('type-anime' if c == 'ja' else 'type-animation')
    return v


def voulues_serie(s):
    v = set()
    c = code_langue(s.get('originalLanguage'))
    if c: v.add('vo-' + c)
    anim = 'Animation' in (s.get('genres') or []) or 'Anime' in (s.get('genres') or [])
    if s.get('seriesType') == 'anime' or (anim and c == 'ja'): v.add('type-anime')
    elif anim: v.add('type-animation')
    return v


def calculer():
    db = Q.base()
    radarr, sonarr = Q.Arr('radarr'), Q.Arr('sonarr')
    par_chemin, par_tmdb = {}, {}
    ETIQ_RADARR.update({t['id']: t['label'] for t in radarr('GET', '/tag')})
    for f in radarr('GET', '/movie'):
        if f.get('hasFile') and f.get('movieFile'):
            k = vers_kodi(f['movieFile']['path'])
            v = voulues_film(f, db)
            if k: par_chemin[k] = v
            par_tmdb.setdefault(str(f.get('tmdbId')), v)
    ser_chemin, ser_tvdb = {}, {}
    for s in sonarr('GET', '/series'):
        k = vers_kodi(s['path'].rstrip('/') + '/')
        v = voulues_serie(s)
        if k: ser_chemin[k] = v
        ser_tvdb[str(s.get('tvdbId'))] = v
    films = rpc('VideoLibrary.GetMovies', {'properties': ['file', 'tag', 'uniqueid']}, 180).get('movies', [])
    series = rpc('VideoLibrary.GetTVShows', {'properties': ['file', 'tag', 'uniqueid']}, 120).get('tvshows', [])
    prov_series = {}
    for e in rpc('VideoLibrary.GetEpisodes', {'properties': ['file', 'tvshowid']}, 300).get('episodes', []):
        pr = provenance(e['file'])
        if pr: prov_series.setdefault(e['tvshowid'], set()).add(pr)
    diffs, stats = [], {'films': len(films), 'series': len(series), 'films_sans_source': 0, 'series_sans_source': 0}
    for m in films:
        v = par_chemin.get(m['file'])
        if v is None: v = par_tmdb.get(str((m.get('uniqueid') or {}).get('tmdb')))
        if v is None: stats['films_sans_source'] += 1; v = set()
        pr = provenance(m['file'])
        v = set(v) | ({pr} if pr else set())
        actuelles = m.get('tag') or []
        nouvelles = [t for t in actuelles if not GEREE.match(t)] + sorted(v)
        if sorted(nouvelles) != sorted(actuelles):
            diffs.append(('movie', m['movieid'], m['label'], actuelles, nouvelles))
    for s in series:
        v = ser_chemin.get(s['file'])
        if v is None: v = ser_tvdb.get(str((s.get('uniqueid') or {}).get('tvdb')))
        if v is None: stats['series_sans_source'] += 1; v = set()
        v = set(v) | prov_series.get(s['tvshowid'], set())
        actuelles = s.get('tag') or []
        nouvelles = [t for t in actuelles if not GEREE.match(t)] + sorted(v)
        if sorted(nouvelles) != sorted(actuelles):
            diffs.append(('tvshow', s['tvshowid'], s['label'], actuelles, nouvelles))
    return diffs, stats, films, series


def prendre(motif):
    if not lecture_vide(): raise SystemExit('lecture en cours : arrêt (rien de plus n’est écrit)')
    try:
        fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        raise SystemExit('KODI-VERROU présent : ' + open(VERROU).read()[:70].strip())
    os.write(fd, f'agent v3-kodi etiquettes {motif} pid {os.getpid()} {time.strftime("%F %T")}\n'.encode()); os.close(fd)
    if not lecture_vide():
        rendre(); raise SystemExit('lecture démarrée : arrêt')


def rendre():
    try:
        if open(VERROU).read().startswith('agent v3-kodi etiquettes'): os.remove(VERROU)
    except FileNotFoundError:
        pass


def ecrire(liste, motif):
    """liste : (type, id, label, avant, apres). Blocs de BLOC écritures sous verrou."""
    n = 0
    for i in range(0, len(liste), BLOC):
        prendre(motif)
        try:
            for typ, ident, label, avant, apres in liste[i:i + BLOC]:
                if typ == 'movie': rpc('VideoLibrary.SetMovieDetails', {'movieid': ident, 'tag': apres})
                else: rpc('VideoLibrary.SetTVShowDetails', {'tvshowid': ident, 'tag': apres})
                n += 1
        finally:
            rendre()
        print(f'  bloc {i // BLOC + 1} : {n}/{len(liste)} écritures', flush=True)
        time.sleep(2)
    return n


def main(a):
    if not a or a[0] not in ('--simuler', '--appliquer', '--verifier', '--retour'):
        print(__doc__); return 2
    mode = a[0]
    if mode == '--retour':
        if len(a) < 2: print('--retour exige le fichier avant-*.json'); return 2
        avant = json.load(open(a[1], encoding='utf-8'))
        if not coreelec(): print('cible non CoreELEC : arrêt'); return 1
        films = {m['movieid']: m.get('tag') or [] for m in rpc('VideoLibrary.GetMovies', {'properties': ['tag']}, 180).get('movies', [])}
        series = {s['tvshowid']: s.get('tag') or [] for s in rpc('VideoLibrary.GetTVShows', {'properties': ['tag']}, 120).get('tvshows', [])}
        liste = []
        for d in avant['modifiees']:
            cur = (films if d['type'] == 'movie' else series).get(d['id'])
            if cur is not None and sorted(cur) != sorted(d['avant']):
                liste.append((d['type'], d['id'], d['label'], cur, d['avant']))
        print(f'retour : {len(liste)} fiches à remettre'); n = ecrire(liste, 'retour'); print(f'{n} écritures'); return 0
    diffs, stats, films, series = calculer()
    from collections import Counter
    ajouts, retraits = Counter(), Counter()
    for _, _, _, av, ap in diffs:
        for t in set(ap) - set(av): ajouts[t if not t.startswith('vo-') else 'vo-*'] += 1
        for t in set(av) - set(ap): retraits[t if not t.startswith('vo-') else 'vo-*'] += 1
    print(f"Kodi : {stats['films']} films, {stats['series']} séries ; sans source Arr : {stats['films_sans_source']} films, "
          f"{stats['series_sans_source']} séries")
    print(f'différences : {len(diffs)} fiches ({sum(1 for d in diffs if d[0] == "movie")} films, '
          f'{sum(1 for d in diffs if d[0] == "tvshow")} séries)')
    print('  ajouts   : ' + ', '.join(f'{k} {v}' for k, v in sorted(ajouts.items())))
    print('  retraits : ' + (', '.join(f'{k} {v}' for k, v in sorted(retraits.items())) or 'aucun'))
    for d in diffs[:5]: print(f'  ex. {d[0]} {d[1]} {d[2]} : +{sorted(set(d[4]) - set(d[3]))} -{sorted(set(d[3]) - set(d[4]))}')
    if mode == '--verifier':
        print('RÉSULTAT ' + ('OK : 0 écriture nécessaire' if not diffs else f'KO : {len(diffs)} fiches diffèrent')); return 0 if not diffs else 1
    if mode == '--simuler' or not diffs: return 0
    if not coreelec(): print('cible non CoreELEC : arrêt'); return 1
    os.makedirs(SAUV, exist_ok=True)
    ts = time.strftime('%Y%m%d-%H%M%S'); f = f'{SAUV}/avant-{ts}.json'
    json.dump({'date': ts, 'modifiees': [{'type': t, 'id': i, 'label': l, 'avant': av, 'apres': ap} for t, i, l, av, ap in diffs],
               'tous_films': {m['movieid']: m.get('tag') or [] for m in films},
               'toutes_series': {s['tvshowid']: s.get('tag') or [] for s in series}}, open(f, 'w', encoding='utf-8'), ensure_ascii=False)
    print(f'copie d’avant : {f}')
    n = ecrire(diffs, 'sync')
    print(f'{n} écritures ; retour : python3 -I {os.path.abspath(__file__)} --retour {f}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    finally:
        rendre()
