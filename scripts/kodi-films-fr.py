#!/usr/bin/env python3
"""Films en français dans Kodi (A-FAIRE-KODI-APRES-NETTOYAGE § 9, 19/12/2026) : Radarr n'écrit plus que l'URL TMDb/IMDb dans les NFO ;
un VideoLibrary.RefreshMovie (ignorenfo=false) relit le scraper TMDb fr-FR (certification fr) : genres, saga, classification en français.

usage : python3 -I kodi-films-fr.py --simuler [--max N] | --appliquer [--max N] [--ids 1,2,3] | --retour FICHIER_AVANT.json
  Précautions, à CHAQUE lot de 10 (hors lecture, KODI-VERROU pris puis rendu) :
   - relevé de l'état de chaque film : compteur vu, point de reprise, dernière lecture, date d'ajout, étiquettes, note perso ;
   - RefreshMovie film par film, attente de la fin (Library.IsScanningVideo) ;
   - nouvelle fiche retrouvée par son FICHIER (l'identifiant peut changer) ; état restauré à l'identique (SetMovieDetails), étiquettes
     d'avant fusionnées (les étiquettes du scraper sont gardées, celles d'avant remises : qualité V3-03, provenance src-a/src-h, autres) ;
   - contrôle : état relu identique, identifiant TMDb inchangé ; arrêt net sinon, ou si une lecture démarre.
  Films avec point de reprise > 0 : EXCLUS (jamais rafraîchis par cet outil) tant que --avec-reprises n'est pas donné.
  Hanna/Nocturne ne sont pas des films : non concernés. Aucun Clean, aucun scan de dossier, aucune commande CEC.
  Journal et état d'avant : sauvegardes/kodi-films-fr/avant-<TS>.json (le --retour remet titres, genres, saga, classification d'avant
  par SetMovieDetails ; illustrations non remises).
"""
import base64, json, os, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import verrous; verrous.sigterm()   # REVUE-CODE I-5 : SIGTERM -> finally exécuté, verrou rendu

PILE = '/srv/media-stack'
VERROU = PILE + '/KODI-VERROU'
SAUV = PILE + '/sauvegardes/kodi-films-fr'
LOT = 10
ETAT = ['playcount', 'resume', 'lastplayed', 'dateadded', 'tag', 'userrating']
INFO = ['title', 'genre', 'set', 'mpaa', 'uniqueid', 'file', 'plot', 'country', 'studio', 'tagline']


def env(f):
    d = {}
    for l in open(f'{PILE}/secrets/{f}', encoding='utf-8'):
        l = l.strip()
        if '=' in l and not l.startswith('#'):
            k, v = l.split('=', 1); d[k.replace('export ', '')] = v.strip().strip('"').strip("'")
    return d


A, M = env('apps.env'), env('media.env')
AUTH = base64.b64encode(f"{A['KODI_WEB_USER']}:{A['KODI_WEB_PASSWORD']}".encode()).decode()
HOTE = M['COREELEC_HOST']


import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); import lib_commun as lc
def rpc(m, p=None, delai=60):
    return lc.kodi_rpc(m, p, timeout=delai) or {}      # lib_commun.kodi_rpc (22/12/2026) : repli CPL, liste noire, erreurs claires


def lecture():
    return bool(rpc('Player.GetActivePlayers'))


def inactif():
    """Consigne de l'orchestrateur (19/12, après 11:38) : jamais d'écriture si quelqu'un navigue (≥ 120 s sans appui)."""
    try:
        return bool(rpc('XBMC.GetInfoBooleans', {'booleans': ['System.IdleTime(120)']}).get('System.IdleTime(120)'))
    except Exception:
        return False


def prendre():
    t0 = time.time()
    while True:                                   # attend : aucune lecture, personne ne navigue, verrou libre (jusqu'à 4 h)
        if not lecture() and inactif():
            try:
                fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                break
            except FileExistsError:
                pass
        if time.time() - t0 > 4 * 3600:
            raise SystemExit('box occupée depuis 4 h : arrêt (reprise par --reprendre)')
        time.sleep(15)
    if False:
        fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.write(fd, f"kodi-films-fr {time.strftime('%F %T')} pid {os.getpid()}\n".encode()); os.close(fd)


def ecrire_journal(fav, journal):
    """REVUE-CODE M-22 : fichier « avant » (sert au --retour) écrit de façon atomique."""
    with open(fav + '.tmp', 'w', encoding='utf-8') as fh:
        json.dump(journal, fh, ensure_ascii=False)
    os.replace(fav + '.tmp', fav)


def rendre():
    if os.path.exists(VERROU) and open(VERROU).read().startswith('kodi-films-fr') and f"pid {os.getpid()}" in open(VERROU).read():   # REVUE-CODE M-22
        os.remove(VERROU)


def attendre_scan():
    t0 = time.time(); time.sleep(1.5)
    while rpc('XBMC.GetInfoBooleans', {'booleans': ['Library.IsScanningVideo']}).get('Library.IsScanningVideo'):
        if time.time() - t0 > 120:
            return False
        time.sleep(1)
    return True


def par_fichier(f):
    # recherche par DOSSIER (champ « path ») : le filtre « filename is » ne retrouve pas les noms avec [ ] { } (constaté le 19/12)
    dossier = f.replace('\\', '/').rsplit('/', 1)[0] + '/'
    for m in rpc('VideoLibrary.GetMovies', {'filter': {'field': 'path', 'operator': 'is', 'value': dossier}, 'properties': ETAT + INFO}).get('movies', []):
        if m['file'] == f:
            return m
    return None


def etat_egal(a, b):
    ra, rb = a.get('resume') or {}, b.get('resume') or {}
    return (a.get('playcount') == b.get('playcount') and int(ra.get('position') or 0) == int(rb.get('position') or 0)
            and (a.get('lastplayed') or '') == (b.get('lastplayed') or '') and (a.get('dateadded') or '') == (b.get('dateadded') or '')
            and set(a.get('tag') or []) <= set(b.get('tag') or []) and (a.get('userrating') or 0) == (b.get('userrating') or 0))


def main(a):
    if not a or a[0] not in ('--simuler', '--appliquer', '--retour', '--reparer'):
        print(__doc__); return 2
    if a[0] == '--reparer':                       # remet l'état d'avant (vu, reprise, dates, étiquettes, note) sur les fiches du fichier « avant »
        av = json.load(open(a[1], encoding='utf-8'))
        prendre()
        try:
            for f, m in av['films'].items():
                n = par_fichier(f)
                if not n:
                    print('  introuvable : ' + f); continue
                if etat_egal(m, n):
                    continue
                rpc('VideoLibrary.SetMovieDetails', {'movieid': n['movieid'], 'playcount': m.get('playcount') or 0, 'lastplayed': m.get('lastplayed') or '',
                                                     'dateadded': m.get('dateadded') or '', 'userrating': m.get('userrating') or 0,
                                                     'tag': sorted(set(n.get('tag') or []) | set(m.get('tag') or [])),
                                                     'resume': {'position': (m.get('resume') or {}).get('position') or 0, 'total': (m.get('resume') or {}).get('total') or 0}})
                print(f"  réparé : {m['label']} ({n['movieid']}) : {'OK' if etat_egal(m, par_fichier(f)) else 'ÉCART'}")
        finally:
            rendre()
        return 0
    if a[0] == '--retour':
        av = json.load(open(a[1], encoding='utf-8'))
        for f, s in av['films'].items():
            n = par_fichier(f)
            if n:
                prendre()
                try:
                    rpc('VideoLibrary.SetMovieDetails', {'movieid': n['movieid'], 'title': s['title'], 'genre': s['genre'], 'set': s.get('set') or '',
                                                         'mpaa': s['mpaa'], 'country': s.get('country') or [], 'studio': s.get('studio') or []})
                finally:
                    rendre()
        print('retour fait'); return 0
    films = rpc('VideoLibrary.GetMovies', {'properties': ETAT + INFO}, 180).get('movies', [])
    avec_reprise = '--avec-reprises' in a
    cibles = [m for m in films if avec_reprise or not int((m.get('resume') or {}).get('position') or 0)]
    deja = []   # pas de critère « déjà en français » fiable (Action, Thriller… identiques) : tout film non entamé est candidat
    cibles = [m for m in cibles if m not in deja]
    if '--reprendre' in a:                         # saute les fichiers déjà rafraîchis avec état conservé (journaux avant-*.json)
        faits = set()
        for j in sorted(os.listdir(SAUV)) if os.path.isdir(SAUV) else []:
            if j.startswith('avant-') and j.endswith('.json'):
                try:
                    jj = json.load(open(os.path.join(SAUV, j), encoding='utf-8'))
                except Exception:
                    continue
                for r in jj.get('resultats', []):
                    if r.get('etat_conserve'):
                        mid = r['avant'].get('movieid')
                        f = next((f for f, m in jj.get('films', {}).items() if m.get('movieid') == mid), None)
                        if f:
                            faits.add(f)
        avant_n = len(cibles)
        cibles = [m for m in cibles if m['file'] not in faits]
        print(f"reprise : {avant_n - len(cibles)} déjà faits sautés")
    if '--ids' in a:
        ids = {int(x) for x in a[a.index('--ids') + 1].split(',')}
        cibles = [m for m in cibles if m['movieid'] in ids]
    if '--max' in a:
        cibles = cibles[:int(a[a.index('--max') + 1])]
    print(f"{len(films)} films ; {len(films) - len([m for m in films if not int((m.get('resume') or {}).get('position') or 0)])} entamés exclus ; "
          f"{len(deja)} déjà en français ; {len(cibles)} à rafraîchir")
    if a[0] == '--simuler':
        for m in cibles[:12]:
            print(f"  {m['movieid']:5} {m['label'][:40]:40} {m.get('genre')} | saga {m.get('set')!r} | {m.get('mpaa')!r}")
        return 0
    os.makedirs(SAUV, exist_ok=True); ts = time.strftime('%Y%m%d-%H%M%S'); fav = f'{SAUV}/avant-{ts}.json'
    journal = {'date': ts, 'films': {m['file']: m for m in cibles}, 'resultats': []}
    ecrire_journal(fav, journal)
    print('état d’avant : ' + fav)
    for i in range(0, len(cibles), LOT):
        prendre()
        try:
            for m in cibles[i:i + LOT]:
                if lecture() or not inactif():
                    raise SystemExit('lecture démarrée ou navigation : pause (reprise par --reprendre)')
                rpc('VideoLibrary.RefreshMovie', {'movieid': m['movieid'], 'ignorenfo': False})
                if not attendre_scan():
                    raise SystemExit(f"rafraîchissement de « {m['label']} » non terminé en 120 s : arrêt")
                n, t0 = None, time.time()
                while time.time() - t0 < 90:            # le rafraîchissement est une tâche de fond : la nouvelle fiche arrive après
                    n = par_fichier(m['file'])
                    if n and (n['movieid'] != m['movieid'] or n.get('mpaa') != m.get('mpaa') or n.get('set') != m.get('set')):
                        break
                    time.sleep(1.5)
                if not n:
                    raise SystemExit(f"« {m['label']} » : fiche introuvable après rafraîchissement (fichier {m['file']}) : arrêt")
                if (n.get('uniqueid') or {}).get('tmdb') != (m.get('uniqueid') or {}).get('tmdb'):
                    raise SystemExit(f"« {m['label']} » : identifiant TMDb changé {m.get('uniqueid')} -> {n.get('uniqueid')} : arrêt")
                tags = sorted(set(n.get('tag') or []) | set(m.get('tag') or []))
                p = {'movieid': n['movieid'], 'playcount': m.get('playcount') or 0, 'lastplayed': m.get('lastplayed') or '',
                     'dateadded': m.get('dateadded') or '', 'tag': tags, 'userrating': m.get('userrating') or 0,
                     'resume': {'position': (m.get('resume') or {}).get('position') or 0, 'total': (m.get('resume') or {}).get('total') or 0}}
                rpc('VideoLibrary.SetMovieDetails', p)
                n2 = par_fichier(m['file'])
                ok = etat_egal(m, n2)
                journal['resultats'].append({'avant': {k: m.get(k) for k in ('movieid', 'label', 'genre', 'set', 'mpaa')},
                                             'apres': {k: n2.get(k) for k in ('movieid', 'label', 'genre', 'set', 'mpaa')}, 'etat_conserve': ok})
                ecrire_journal(fav, journal)
                print(f"  {m['label'][:34]:34} {m['movieid']}->{n2['movieid']} | {n2.get('genre')} | {n2.get('set')!r} | {n2.get('mpaa')!r} | état {'OK' if ok else 'ÉCART'}", flush=True)
                if not ok:
                    raise SystemExit('état non conservé : arrêt (voir ' + fav + ')')
        finally:
            rendre()
        time.sleep(2)
    print('retour : python3 -I %s --retour %s' % (os.path.abspath(__file__), fav))
    return 0


GENRES_FR = {'Action', 'Aventure', 'Animation', 'Comédie', 'Crime', 'Documentaire', 'Drame', 'Familial', 'Fantastique', 'Histoire', 'Horreur',
             'Musique', 'Mystère', 'Romance', 'Science-Fiction', 'Téléfilm', 'Thriller', 'Guerre', 'Western'}

if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    finally:
        rendre()
