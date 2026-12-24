#!/usr/bin/env python3
"""MODE SECOURS (PC éteint, 20/12/2026) : construit l'index « fiche Kodi -> magnet / fichier AllDebrid » que la box télécharge (elle le TIRE
quand le PC est allumé : la station n'écrit rien sur la box).

Entrées :
  - les liens symboliques de la médiathèque (/srv/media/library, /srv/media/trident) qui pointent vers le montage AllDebrid (fichiers « A »,
    étiquette Kodi src-a) : clé = chemin Kodi de la fiche (smb://10.0.0.10/media/...), valeur = magnet + fichier + lien AllDebrid ;
  - les autres fichiers vidéo des magnets prêts du compte (« autres » : streams déjà résolus, hors médiathèque).
AllDebrid : lecture seule (v4.1 magnet/status, v4 magnet/files), agent « decypharr » comme Decypharr, 8 appels au plus, pauses entre appels.
Aucun magnet ajouté ni supprimé. Aucune clé dans l'index ni dans la sortie.

usage : secours-index.py --simuler | --appliquer | --retour
  --simuler   calcule, affiche le bilan (aucune écriture)
  --appliquer écrit config/stream/data/secours-index.json (atomique, sous verrou flock), copie d'avant sous sauvegardes/secours-index/ ;
              refuse d'écraser si le résultat est nettement plus petit que l'index actuel (compte AllDebrid illisible ou vidé)
  --retour    remet la dernière copie d'avant
Servi à la box par media-stream (GET /secours/index, jeton, ETag)."""
import fcntl, hashlib, json, os, re, shutil, signal, sys, time, urllib.parse, urllib.request

PILE = '/srv/media-stack'
SORTIE = PILE + '/config/stream/data/secours-index.json'
SAUV = PILE + '/sauvegardes/secours-index'
VERROU = PILE + '/config/stream/data/.secours-index.lock'
AGENT = 'decypharr'
STATION = '10.0.0.10'
RACINES = [('/srv/media/library/movies/', f'smb://{STATION}/media/movies/'), ('/srv/media/library/tv/', f'smb://{STATION}/media/tv/'),
           ('/srv/media/trident/Films/', f'smb://{STATION}/trident/films/'), ('/srv/media/trident/Séries/', f'smb://{STATION}/trident/series/')]
EXT = ('.mkv', '.mp4', '.avi', '.m4v', '.ts', '.mov', '.webm', '.wmv')
MIN_OCTETS = 50 * 1024 * 1024
signal.signal(signal.SIGTERM, lambda *a: sys.exit(143))


def cle_ad():
    for l in open(PILE + '/secrets/media.env', encoding='utf-8'):
        if l.startswith('ALLDEBRID_API_KEY='):
            return l.split('=', 1)[1].strip().strip('"\'')
    sys.exit('ALLDEBRID_API_KEY absente')


def ad(chemin, donnees=None):
    d = urllib.parse.urlencode(dict(donnees or {}, agent=AGENT), doseq=True).encode()
    r = urllib.request.Request('https://api.alldebrid.com' + chemin, data=d, headers={'Authorization': 'Bearer ' + CLE})
    time.sleep(0.4)                                    # limite AllDebrid : 12 requêtes/s, 600/min : nous restons très en dessous
    try:
        with urllib.request.urlopen(r, timeout=40) as f:
            j = json.loads(f.read())
    except Exception as e:
        sys.exit('AllDebrid injoignable (%s)' % type(e).__name__)
    if j.get('status') != 'success':
        sys.exit('AllDebrid : %s' % ((j.get('error') or {}).get('code') or 'réponse inattendue'))
    return j.get('data') or {}


def aplatir(noeuds, chemin=''):
    for n in noeuds or []:
        if 'e' in n:
            yield from aplatir(n['e'], chemin + n.get('n', '') + '/')
        else:
            yield {'chemin': chemin + n.get('n', ''), 'nom': n.get('n', ''), 'taille': n.get('s') or 0, 'lien': n.get('l')}


def vers_kodi(chemin):
    for a, k in RACINES:
        if chemin.startswith(a):
            return k + chemin[len(a):]
    return None


def liens_debrid():
    """-> [(chemin Kodi, chemin relatif dans le montage)] pour chaque lien symbolique vers /debrid/."""
    sortie = []
    for racine, _ in RACINES:
        for d, _, fs in os.walk(racine):
            for f in fs:
                p = os.path.join(d, f)
                if not os.path.islink(p) or not f.lower().endswith(EXT):
                    continue
                cible = os.readlink(p)
                if '/debrid/' not in cible or '/__all__/' not in cible:
                    continue
                k = vers_kodi(p)
                if k:
                    sortie.append((k, cible.split('/__all__/', 1)[1]))
    return sortie


def sans_ext(s):
    return s.rsplit('.', 1)[0] if s.lower().endswith(EXT) else s


def parse_biblio(kodi):
    """Titre, année, saison, épisode depuis le chemin de la fiche (nommage Radarr / Sonarr)."""
    parts = urllib.parse.unquote(kodi).split('/')
    nom = parts[-1]
    dossier = parts[-2] if len(parts) > 1 else ''
    if '/movies/' in kodi or '/films/' in kodi:
        m = re.match(r'(.+?) \((\d{4})\)(?: \{tmdb-(\d+)\})?', dossier)
        return {'t': 'movie', 'titre': m.group(1) if m else sans_ext(nom), 'annee': int(m.group(2)) if m else 0, 'tmdb': int(m.group(3) or 0) if m else 0, 's': 0, 'e': 0}
    serie = next((p for p in parts if re.search(r'\{tvdb-\d+\}', p)), '')
    if not serie and len(parts) > 2:
        serie = parts[-3]
    m = re.match(r'(.+?) \((\d{4})\)', serie)
    tv = re.search(r'\{tvdb-(\d+)\}', serie)
    se = re.search(r'[Ss](\d{1,2})[Ee](\d{1,3})', nom)
    return {'t': 'episode', 'titre': m.group(1) if m else serie, 'annee': int(m.group(2)) if m else 0, 'tmdb': 0,
            'tvdb': int(tv.group(1)) if tv else 0, 's': int(se.group(1)) if se else 0, 'e': int(se.group(2)) if se else 0}


COUPE = re.compile(r'(?i)(?<![a-z0-9])(?:(?:19|20)\d\d|s\d{1,2}e\d{1,3}|\d{3,4}p|2160|4k|uhd|multi|vff|vf2|vostfr|french|truefrench|bluray|web[- ]?dl|webrip|remux|hdtv|x26[45]|hevc)(?![a-z0-9])')


def parse_libre(nom):
    """Titre / année / saison / épisode d'un nom de release (hors médiathèque) : au mieux, sans deviner."""
    base = re.sub(r'[._]+', ' ', sans_ext(nom)).strip()
    se = re.search(r'(?i)(?<![a-z0-9])s(\d{1,2})e(\d{1,3})(?![0-9])', base)
    an = re.search(r'(?<![0-9])((?:19|20)\d\d)(?![0-9])', base)
    m = COUPE.search(base)
    titre = (base[:m.start()] if m else base).strip(' -[]()') or base
    if se:
        return {'t': 'episode', 'titre': titre, 'annee': 0, 's': int(se.group(1)), 'e': int(se.group(2)), 'tmdb': 0}
    return {'t': 'movie', 'titre': titre, 'annee': int(an.group(1)) if an else 0, 'tmdb': 0, 's': 0, 'e': 0}


def construire():
    magnets = [m for m in ad('/v4.1/magnet/status').get('magnets') or [] if m.get('statusCode') == 4]
    par_nom = {}
    for m in magnets:
        par_nom.setdefault(m['filename'], []).append(m)
        par_nom.setdefault(sans_ext(m['filename']), []).append(m)
    fichiers = {}
    ids = [m['id'] for m in magnets]
    for i in range(0, len(ids), 20):
        for m in ad('/v4/magnet/files', {'id[]': ids[i:i + 20]}).get('magnets') or []:
            if not m.get('error'):
                fichiers[int(m['id'])] = list(aplatir(m.get('files')))
    biblio, utilises, non_trouves = [], set(), []
    for kodi, rel in liens_debrid():
        comp = rel.split('/')
        reste = '/'.join(comp[1:])
        trouve = None
        for m in par_nom.get(comp[0], []) + par_nom.get(sans_ext(comp[0]), []):
            fs = fichiers.get(m['id'], [])
            f = next((x for x in fs if x['chemin'] == reste), None) or next((x for x in fs if x['nom'] == comp[-1]), None)
            if not f and len(fs) == 1 and comp[-1].lower().endswith(EXT):
                f = fs[0]
            if f and f.get('lien'):
                trouve = (m, f)
                break
        if not trouve:
            non_trouves.append(kodi)
            continue
        m, f = trouve
        utilises.add((m['id'], f['chemin']))
        e = parse_biblio(kodi)
        e.update({'k': kodi, 'mid': m['id'], 'f': f['nom'], 'sz': f['taille'], 'l': f['lien'], 'src': 'biblio'})
        biblio.append(e)
    autres = []
    for m in magnets:
        for f in fichiers.get(m['id'], []):
            if (m['id'], f['chemin']) in utilises or not f['nom'].lower().endswith(EXT) or not f.get('lien') or f['taille'] < MIN_OCTETS \
               or re.search(r'(?i)(?<![a-z0-9])(sample|trailer|extras?|featurette)(?![a-z0-9])', f['chemin']):
                continue
            e = parse_libre(f['nom'] if len(fichiers[m['id']]) > 1 else m['filename'])
            e.update({'mid': m['id'], 'f': f['nom'], 'sz': f['taille'], 'l': f['lien'], 'src': 'autres'})
            autres.append(e)
    biblio.sort(key=lambda e: e['k'])
    autres.sort(key=lambda e: (e['titre'].lower(), e['s'], e['e']))
    return {'version': 1, 'magnets': len(magnets), 'biblio': biblio, 'autres': autres}, non_trouves


def empreinte(idx):
    return hashlib.sha256(json.dumps({k: idx[k] for k in ('biblio', 'autres')}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ''
    if mode not in ('--simuler', '--appliquer', '--retour'):
        sys.exit('usage : secours-index.py --simuler | --appliquer | --retour')
    os.makedirs(os.path.dirname(VERROU), exist_ok=True)
    with open(VERROU, 'w') as vf:
        try:
            fcntl.flock(vf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit('une autre exécution est en cours (verrou) : rien fait')
        if mode == '--retour':
            copies = sorted(x for x in os.listdir(SAUV) if x.startswith('avant-') and x.endswith('.json')) if os.path.isdir(SAUV) else []
            if not copies:
                sys.exit('aucune copie d\'avant')
            shutil.copy2(os.path.join(SAUV, copies[-1]), SORTIE + '.tmp')
            st = os.stat(os.path.dirname(SORTIE)); os.chown(SORTIE + '.tmp', st.st_uid, st.st_gid); os.replace(SORTIE + '.tmp', SORTIE)
            print('index remis depuis', copies[-1]); return
        global CLE
        CLE = cle_ad()
        idx, non_trouves = construire()
        ancien = None
        try:
            ancien = json.load(open(SORTIE, encoding='utf-8'))
        except (OSError, ValueError):
            pass
        print('magnets prêts : %d ; fiches src-a retrouvées : %d ; sans correspondance : %d ; autres fichiers : %d'
              % (idx['magnets'], len(idx['biblio']), len(non_trouves), len(idx['autres'])))
        for k in non_trouves[:10]:
            print('  sans correspondance :', urllib.parse.unquote(k).split('/')[-1][:100])
        if not idx['biblio']:
            sys.exit('aucune fiche retrouvée : index non écrit')
        if ancien and len(idx['biblio']) + len(idx['autres']) < 0.5 * (len(ancien.get('biblio', [])) + len(ancien.get('autres', []))):
            sys.exit('résultat moitié plus petit que l\'index actuel : non écrit (compte AllDebrid vidé ou illisible ?)')
        if ancien and empreinte(ancien) == empreinte(idx):
            print('inchangé : rien à écrire'); return
        if mode == '--simuler':
            print('(simulation : rien écrit)'); return
        idx['genere'] = time.strftime('%Y-%m-%dT%H:%M:%S')
        idx['empreinte'] = empreinte(idx)
        os.makedirs(SAUV, mode=0o700, exist_ok=True)
        if ancien:
            shutil.copy2(SORTIE, '%s/avant-%s.json' % (SAUV, time.strftime('%Y%m%d-%H%M%S')))
            for vieux in sorted(x for x in os.listdir(SAUV) if x.startswith('avant-'))[:-20]:
                os.remove(os.path.join(SAUV, vieux))
        tmp = SORTIE + '.tmp'
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640), 'w', encoding='utf-8') as f:
            json.dump(idx, f, ensure_ascii=False, separators=(',', ':'))
            f.flush(); os.fsync(f.fileno())
        st = os.stat(os.path.dirname(SORTIE))          # le conteneur media-stream (utilisateur du dossier) doit pouvoir lire
        os.chown(tmp, st.st_uid, st.st_gid)
        os.replace(tmp, SORTIE)
        print('écrit :', SORTIE, '(%d Ko)' % (os.path.getsize(SORTIE) // 1024))


if __name__ == '__main__':
    main()
