#!/usr/bin/env python3
"""V3-02 (19/12/2026) : rattrapage nocturne de la bibliothèque Kodi (SPEC-PRODUIT § 3.8, B3-08).

Compare les fichiers importés par Radarr et Sonarr pendant les dernières HEURES (24 par défaut, date d'ajout du fichier Arr)
avec les fiches Kodi (VideoLibrary.GetMovies / GetEpisodes, champ `file`, LECTURE SEULE) et liste ceux qui manquent dans Kodi.
C'est le filet de sécurité qui permettra de passer `videolibrary.updateonstartup` à faux (V3-02) après 7 jours de V1-08 sans défaut.

usage : python3 -I kodi-rattrapage.py --verifier [--heures N]   observation : rapport + journal, rien n'est écrit (défaut du minuteur)
        python3 -I kodi-rattrapage.py --rattraper [--heures N]  ajoute les manquants à la file V1-08 (config/demandes/data/biblio-file.jsonl,
                                                                 sous DEMANDES-VERROU) ; kodi-biblio-file.py les scanne ensuite (dossier seul).
Les imports de moins de 15 min sont ignorés (file V1-08 en cours). Journal : sauvegardes/kodi-rattrapage/AAAAMMJJ.json
Code 0 : rien ne manque (ou rattrapage déposé) ; 3 : manquants trouvés en observation (une notification ntfy de niveau 3) ; 1 : erreur.
Aucune écriture sur la box, aucun scan direct, aucun Clean. Secrets lus dans secrets/*.env, jamais affichés.
"""
import base64, datetime, json, os, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc
import verrous; verrous.sigterm()   # REVUE-CODE I-5 : SIGTERM -> finally exécuté, verrou rendu
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'qualite'))
import qualite_lib as Q

PILE = '/srv/media-stack'
FILE = PILE + '/config/demandes/data/biblio-file.jsonl'
DVERROU = PILE + '/DEMANDES-VERROU'
JOURNAL = PILE + '/sauvegardes/kodi-rattrapage'
STATION = '10.0.0.10'
ARR_KODI = [('/data/library/movies/', f'smb://{STATION}/media/movies/'), ('/data/library/tv/', f'smb://{STATION}/media/tv/'),
            ('/data/trident/films/', f'smb://{STATION}/trident/films/'), ('/data/trident/series/', f'smb://{STATION}/trident/series/')]


def sec(cle, fichier):
    for l in open(f'{PILE}/secrets/{fichier}', encoding='utf-8'):
        if l.startswith(cle + '='):
            return l.split('=', 1)[1].strip()
    raise SystemExit(f'secret manquant : {cle}')




def rpc(methode, params=None, delai=180):
    return lc.kodi_rpc(methode, params, timeout=delai)      # lib_commun (22/12/2026) : principale puis repli CPL 10.0.0.21, liste noire, erreurs claires


def vers_kodi(p):
    for a, k in ARR_KODI:
        if p.startswith(a): return k + p[len(a):]
    return None


def date_arr(s):
    return datetime.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()


def main(a):
    if not a or a[0] not in ('--verifier', '--rattraper'):
        print(__doc__); return 2
    heures = float(a[a.index('--heures') + 1]) if '--heures' in a else 24.0
    maintenant = time.time(); debut = maintenant - heures * 3600; fin = maintenant - 900
    imports = []   # (genre, chemin Arr, dossier Arr, tmdb, titre)
    for f in Q.Arr('radarr')('GET', '/movie'):
        mf = f.get('movieFile') if f.get('hasFile') else None
        if mf and debut <= date_arr(mf['dateAdded']) <= fin:
            imports.append(('movie', mf['path'], f['path'], f.get('tmdbId'), f"{f['title']} ({f.get('year')})"))
    sonarr = Q.Arr('sonarr')
    for s in sonarr('GET', '/series'):
        st = s.get('statistics') or {}
        if not st.get('episodeFileCount'): continue
        for ef in sonarr('GET', f"/episodefile?seriesId={s['id']}"):
            if debut <= date_arr(ef['dateAdded']) <= fin:
                imports.append(('tv', ef['path'], s['path'], s.get('tmdbId'), f"{s['title']} {ef.get('relativePath', '').rsplit('/', 1)[-1][:60]}"))
    films = {m['file'] for m in rpc('VideoLibrary.GetMovies', {'properties': ['file']}).get('movies', [])}
    episodes = set()
    if any(i[0] == 'tv' for i in imports):
        episodes = {e['file'] for e in rpc('VideoLibrary.GetEpisodes', {'properties': ['file']}, 300).get('episodes', [])}
    manquants = []
    for genre, p, dossier, tmdb, titre in imports:
        k = vers_kodi(p)
        if k is None: continue
        if k not in (films if genre == 'movie' else episodes):
            manquants.append({'genre': genre, 'chemin': p, 'dossier': dossier, 'tmdb': tmdb, 'titre': titre})
    os.makedirs(JOURNAL, exist_ok=True)
    rapport = {'date': time.strftime('%F %T'), 'heures': heures, 'imports': len(imports), 'manquants': manquants, 'mode': a[0]}
    with open(f"{JOURNAL}/{time.strftime('%Y%m%d')}.json", 'a', encoding='utf-8') as j:
        j.write(json.dumps(rapport, ensure_ascii=False) + '\n')
    print(f"{len(imports)} imports Arr en {heures:g} h (hors 15 dernières min) ; {len(manquants)} absents de Kodi")
    for m in manquants[:20]: print(f"  manque : [{m['genre']}] {m['titre']}")
    if not manquants: return 0
    if a[0] == '--verifier':
        try: Q.ntfy('Kodi : rattrapage', f'{len(manquants)} import(s) Arr absent(s) de Kodi (observation V3-02)', 3)
        except Exception: pass
        return 3
    verrous.surveiller(DVERROU)   # REVUE-CODE I-5 / M-26 : verrou périmé retiré (alerte), verrou tenu > 60 min signalé
    try:
        fd = os.open(DVERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        print('DEMANDES-VERROU pris : rattrapage reporté'); return 0
    try:
        os.write(fd, f'kodi-rattrapage pid {os.getpid()} {time.strftime("%F %T")}\n'.encode()); os.close(fd)
        with open(FILE, 'a', encoding='utf-8') as f:
            for m in manquants:
                f.write(json.dumps({'t': int(time.time()), 'genre': m['genre'], 'ev': 'Rattrapage', 'tmdb': m['tmdb'], 'dossier': m['dossier'],
                                    'nouveaux': [m['chemin']], 'anciens': [], 'upgrade': False}, ensure_ascii=False) + '\n')
    finally:
        if open(DVERROU).read().startswith('kodi-rattrapage'): os.remove(DVERROU)
    print(f'{len(manquants)} ajout(s) à la file V1-08'); return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:
        if str(e).startswith('Kodi injoignable'):   # registre-20261219 : box éteinte ou Wi-Fi coupé = report sans alerte d'échec (le contrôle de la nuit le signale)
            print(f'{e} : rattrapage reporté au passage suivant'); sys.exit(0)
        print(f'ERREUR : {e}'); sys.exit(1)
