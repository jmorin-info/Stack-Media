#!/usr/bin/env python3
"""V3-02 (19/12/2026) : rattrapage nocturne de la bibliothèque Kodi (SPEC-PRODUIT § 3.8, B3-08).

Compare les fichiers importés par Radarr et Sonarr pendant les dernières HEURES (24 par défaut, date d'ajout du fichier Arr)
avec les fiches Kodi (VideoLibrary.GetMovies / GetEpisodes, champ `file`, LECTURE SEULE) et liste ceux qui manquent dans Kodi.
C'est le filet de sécurité qui permettra de passer `videolibrary.updateonstartup` à faux (V3-02) après 7 jours de V1-08 sans défaut.

usage : python3 -I kodi-rattrapage.py --verifier [--heures N]   observation : rapport + journal, rien n'est écrit (défaut du minuteur)
        python3 -I kodi-rattrapage.py --rattraper [--heures N]  ajoute les manquants à la file V1-08 (config/demandes/data/biblio-file.jsonl,
                                                                 sous DEMANDES-VERROU) ; kodi-biblio-file.py les scanne ensuite (dossier seul).
Les imports de moins de 15 min sont ignorés (file V1-08 en cours). Journal : sauvegardes/kodi-rattrapage/AAAAMMJJ.json
Code 0 : rien ne manque (ou rattrapage déposé) ; 3 : manquants trouvés en observation (une notification ntfy de niveau 3), ou absents DÉJÀ
analysés par kodi-biblio-file.py depuis leur import (kodi-nfo-20261225 ; champ « deja » du journal) ; 1 : erreur. Un absent déjà analysé
n'est remis en file qu'UNE fois (kodi-biblio-file.py écrit alors le NFO d'épisode qui manque) ; après deux analyses, il est seulement signalé.
Aucune écriture sur la box, aucun scan direct, aucun Clean. Secrets lus dans secrets/*.env, jamais affichés.
"""
import base64, datetime, glob, json, os, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc
import verrous; verrous.sigterm()   # REVUE-CODE I-5 : SIGTERM -> finally exécuté, verrou rendu
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'qualite'))
import qualite_lib as Q

PILE = '/srv/media-stack'
FILE = PILE + '/config/demandes/data/biblio-file.jsonl'
DVERROU = PILE + '/DEMANDES-VERROU'
JOURNAL = PILE + '/sauvegardes/kodi-rattrapage'
FAITS = PILE + '/sauvegardes/kodi-biblio-file/biblio-file.jsonl.fait-*'   # files traitées par kodi-biblio-file.py
ARR_LOCAL = [('/data/library/tv/', '/srv/media/library/tv/'), ('/data/trident/series/', '/srv/media/trident/Séries/')]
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


def analyses():
    """-> {chemin Arr: [dates des analyses]} d'après les files traitées et archivées (nom : …fait-AAAAMMJJ-HHMMSS)."""
    d = {}
    for f in glob.glob(FAITS):
        try:
            t = time.mktime(time.strptime(f.rsplit('.fait-', 1)[1], '%Y%m%d-%H%M%S'))
            lignes = open(f, encoding='utf-8').read().splitlines()
        except (OSError, ValueError):
            continue
        vus = set()
        for l in lignes:
            try: vus.update(json.loads(l).get('nouveaux') or [])
            except (ValueError, AttributeError): pass
        for p in vus: d.setdefault(p, []).append(t)
    return d


def sans_nfo(p):
    """Vrai si ce fichier de série n'a pas de NFO d'épisode à côté de lui."""
    for a, l in ARR_LOCAL:
        if p.startswith(a): return not os.path.lexists(os.path.splitext(l + p[len(a):])[0] + '.nfo')
    return False


def main(a):
    if not a or a[0] not in ('--verifier', '--rattraper'):
        print(__doc__); return 2
    heures = float(a[a.index('--heures') + 1]) if '--heures' in a else 24.0
    maintenant = time.time(); debut = maintenant - heures * 3600; fin = maintenant - 900
    imports = []   # (genre, chemin Arr, dossier Arr, tmdb, titre)
    for f in Q.Arr('radarr')('GET', '/movie'):
        mf = f.get('movieFile') if f.get('hasFile') else None
        if mf and debut <= date_arr(mf['dateAdded']) <= fin:
            imports.append(('movie', mf['path'], f['path'], f.get('tmdbId'), f"{f['title']} ({f.get('year')})", date_arr(mf['dateAdded'])))
    sonarr = Q.Arr('sonarr')
    for s in sonarr('GET', '/series'):
        st = s.get('statistics') or {}
        if not st.get('episodeFileCount'): continue
        for ef in sonarr('GET', f"/episodefile?seriesId={s['id']}"):
            if debut <= date_arr(ef['dateAdded']) <= fin:
                imports.append(('tv', ef['path'], s['path'], s.get('tmdbId'), f"{s['title']} {ef.get('relativePath', '').rsplit('/', 1)[-1][:60]}", date_arr(ef['dateAdded'])))
    films = {m['file'] for m in rpc('VideoLibrary.GetMovies', {'properties': ['file']}).get('movies', [])}
    episodes = set()
    if any(i[0] == 'tv' for i in imports):
        episodes = {e['file'] for e in rpc('VideoLibrary.GetEpisodes', {'properties': ['file']}, 300).get('episodes', [])}
    manquants, faites = [], analyses()
    for genre, p, dossier, tmdb, titre, ajout in imports:
        k = vers_kodi(p)
        if k is None: continue
        if k not in (films if genre == 'movie' else episodes):
            manquants.append({'genre': genre, 'chemin': p, 'dossier': dossier, 'tmdb': tmdb, 'titre': titre,
                              'analyses': sum(t >= ajout for t in faites.get(p, [])), 'sans_nfo': genre == 'tv' and sans_nfo(p)})
    deja = [m for m in manquants if m['analyses']]
    remettre = [m for m in manquants if m['analyses'] < 2]
    os.makedirs(JOURNAL, exist_ok=True)
    rapport = {'date': time.strftime('%F %T'), 'heures': heures, 'imports': len(imports), 'manquants': manquants, 'deja': len(deja), 'mode': a[0]}
    with open(f"{JOURNAL}/{time.strftime('%Y%m%d')}.json", 'a', encoding='utf-8') as j:
        j.write(json.dumps(rapport, ensure_ascii=False) + '\n')
    print(f"{len(imports)} imports Arr en {heures:g} h (hors 15 dernières min) ; {len(manquants)} absents de Kodi")
    for m in manquants[:20]: print(f"  manque : [{m['genre']}] {m['titre']}")
    if len(manquants) > 20:
        print(f"  liste plafonnée à 20 lignes sur {len(manquants)} ; liste complète : {JOURNAL}/{time.strftime('%Y%m%d')}.json")
    if deja:
        print(f"{len(deja)} absent(s) DÉJÀ analysé(s) depuis l'import, dont {sum(m['sans_nfo'] for m in deja)} épisode(s) sans NFO "
              f"(numérotation sans doute inconnue de TMDb) ; {len(manquants) - len(remettre)} analysé(s) deux fois ou plus : plus jamais remis en file")
    if not manquants: return 0
    if a[0] == '--verifier':
        try: Q.ntfy('Kodi : rattrapage', f'{len(manquants)} import(s) Arr absent(s) de Kodi (observation V3-02)' + (f', dont {len(deja)} déjà analysé(s) sans résultat' if deja else ''), 3)
        except Exception: pass
        return 3
    if not remettre:
        print('rien remis en file : une nouvelle analyse ne changerait rien'); return 3
    verrous.surveiller(DVERROU)   # REVUE-CODE I-5 / M-26 : verrou périmé retiré (alerte), verrou tenu > 60 min signalé
    try:
        fd = os.open(DVERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        print('DEMANDES-VERROU pris : rattrapage reporté'); return 3 if deja else 0
    try:
        os.write(fd, f'kodi-rattrapage pid {os.getpid()} {time.strftime("%F %T")}\n'.encode()); os.close(fd)
        with open(FILE, 'a', encoding='utf-8') as f:
            for m in remettre:
                f.write(json.dumps({'t': int(time.time()), 'genre': m['genre'], 'ev': 'Rattrapage', 'tmdb': m['tmdb'], 'dossier': m['dossier'],
                                    'nouveaux': [m['chemin']], 'anciens': [], 'upgrade': False}, ensure_ascii=False) + '\n')
    finally:
        if open(DVERROU).read().startswith('kodi-rattrapage'): os.remove(DVERROU)
    print(f'{len(remettre)} ajout(s) à la file V1-08'); return 3 if deja else 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:
        if str(e).startswith('Kodi injoignable'):   # registre-20261219 : box éteinte ou Wi-Fi coupé = report sans alerte d'échec (le contrôle de la nuit le signale)
            print(f'{e} : rattrapage reporté au passage suivant'); sys.exit(0)
        print(f'ERREUR : {e}'); sys.exit(1)
