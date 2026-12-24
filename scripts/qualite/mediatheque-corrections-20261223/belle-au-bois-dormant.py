#!/usr/bin/env python3
"""La Belle au bois dormant : remet chaque fichier sous sa bonne fiche Radarr, par l'import manuel de Radarr (mode move), sans suppression
(chantier mediatheque-corrections-20261223, accord de jmorin : « ok go pour les trois »).
  - le ballet filmé (Opéra national de Paris, Noureev, captation 2000, 2 h 29) rangé sous « La Belle au bois dormant (1959) » (981)
    -> nouvelle fiche TMDb 1071638 « La belle au bois dormant (2000) » (profil Local, non surveillée, aucune recherche) ;
  - le Disney en VF (1 h 12) rangé sous « The Sleeping Beauty (2020) » (59, TMDb 1325375 = une pièce de théâtre de J.-M. Rabeux)
    -> « La Belle au bois dormant (1959) » (981) ;
  - le sous-titre anglais du Disney (.en.srt, « Once Upon a Dream ») posé à côté du ballet : suit le Disney ;
  - la fiche 59 reste dans Radarr, sans fichier, non surveillée (ses images et son .nfo restent dans son dossier) : à décider par jmorin.
Toutes les annexes des deux dossiers sont copiées avant toute action. Verrou commun des traitements de qualité tenu pendant l'opération.
usage : belle-au-bois-dormant.py --simuler | --appliquer"""
import sys, os, json, time, fcntl, shutil, filecmp, glob
sys.path.insert(0, '/srv/media-stack/scripts/qualite'); sys.dont_write_bytecode = True
import qualite_lib as Q
R = Q.Arr('radarr')
B = '/var/lib/autre-service/sauvegardes/mediatheque-corrections-20261223'
J = B + '/deplacements.jsonl'
H = lambda p: p.replace('/data/trident/films', '/srv/media/trident/Films')
TMDB_BALLET = 1071638
FICHE_1959, FICHE_2020 = 981, 59
mode = sys.argv[1] if len(sys.argv) > 1 else ''
if mode not in ('--simuler', '--appliquer'):
    sys.exit(__doc__)
app = mode == '--appliquer'


def jl(d):
    with open(J, 'a') as f:
        f.write(json.dumps(dict(d, t=time.strftime('%F %T')), ensure_ascii=False) + '\n')


def attendre(cmd):
    for _ in range(60):
        time.sleep(5)
        c = R('GET', '/command/%d' % cmd['id'])
        if c['status'] in ('completed', 'failed', 'aborted'):
            return c
    return c


def import_move(chemin, movie_id, mf):
    f = {'path': chemin, 'movieId': movie_id, 'quality': mf['quality'], 'languages': mf.get('languages') or [], 'releaseGroup': mf.get('releaseGroup') or '',
         'indexerFlags': 0}
    c = attendre(R('POST', '/command', {'name': 'ManualImport', 'importMode': 'move', 'files': [f]}))
    print('   import manuel :', c['status'], c.get('message'))
    return c


m59, m981 = R('GET', '/movie/%d' % FICHE_2020), R('GET', '/movie/%d' % FICHE_1959)
mf_disney, mf_ballet = m59['movieFile'], m981['movieFile']
assert mf_disney['relativePath'].endswith('.avi') and mf_ballet['relativePath'].endswith('.mp4')
assert abs(Q.duree_s(mf_disney['mediaInfo']['runTime']) - 4341) < 60 and abs(Q.duree_s(mf_ballet['mediaInfo']['runTime']) - 8934) < 60
d59, d981 = H(m59['path']), H(m981['path'])
srt = glob.glob(os.path.join(d981, '*.en.srt'))
print('Disney  :', mf_disney['path'], '(fiche 59) -> fiche 981')
print('Ballet  :', mf_ballet['path'], '(fiche 981) -> nouvelle fiche TMDb %d' % TMDB_BALLET)
print('ST Disney à déplacer :', srt)
if not app:
    print('(simulation : rien n\'est fait)')
    sys.exit(0)

lock = open('/srv/media-stack/config/qualite/ameliorer.lock', 'w')
fcntl.flock(lock, fcntl.LOCK_EX)
# 1. copie de toutes les annexes (petits fichiers) des deux dossiers
for d in (d59, d981):
    for x in os.listdir(d):
        p = os.path.join(d, x)
        if os.path.isfile(p) and os.path.getsize(p) < 50e6:
            dst = os.path.join(B, 'annexes-belle-au-bois-dormant', os.path.basename(d), x)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(p, dst)
jl({'type': 'copie-annexes', 'dossiers': [d59, d981], 'vers': B + '/annexes-belle-au-bois-dormant/'})
# 2. le sous-titre du Disney est mis de côté (sinon Radarr l'emmènerait avec le ballet), copie vérifiée puis retrait
garde = []
for s in srt:
    dst = os.path.join(B, 'attente-srt', os.path.basename(s))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(s, dst); assert filecmp.cmp(s, dst, shallow=False); os.unlink(s)
    garde.append(dst)
    jl({'type': 'srt-mis-de-cote', 'avant': s, 'apres': dst, 'retour': 'cp -a "%s" "%s" && chown media:media "%s"' % (dst, s, s)})
# 3. fiche du ballet
x = R('GET', '/movie/lookup/tmdb?tmdbId=%d' % TMDB_BALLET)
x.update(qualityProfileId=10, rootFolderPath='/data/trident/films', monitored=False, minimumAvailability='released', tags=[],
         addOptions={'searchForMovie': False, 'monitor': 'none'})
nb = R('POST', '/movie', x)
jl({'type': 'fiche-radarr-ajoutee', 'id': nb['id'], 'tmdb': TMDB_BALLET, 'titre': nb['title'], 'chemin': nb['path'],
    'retour': 'Radarr : DELETE /movie/%d (sans supprimer les fichiers) après avoir remis le ballet sous la fiche 981' % nb['id']})
print('fiche ballet :', nb['id'], nb['title'], nb['year'], nb['path'])
time.sleep(5)
# 4. ballet -> nouvelle fiche
c = import_move(mf_ballet['path'], nb['id'], mf_ballet)
attendre(R('POST', '/command', {'name': 'RescanMovie', 'movieId': FICHE_1959}))
nbm = R('GET', '/movie/%d' % nb['id'])
assert nbm.get('hasFile') and nbm['movieFile']['size'] == mf_ballet['size'], 'ballet non importé : arrêt (rien d\'autre n\'est fait)'
jl({'type': 'video-deplacee-radarr', 'avant': mf_ballet['path'], 'apres': nbm['movieFile']['path'], 'taille': mf_ballet['size'], 'fiche_de': FICHE_1959,
    'fiche_vers': nb['id'], 'retour': 'Radarr, import manuel (mode move) de "%s" vers la fiche 981' % nbm['movieFile']['path']})
# 5. Disney -> fiche 1959
assert not R('GET', '/movie/%d' % FICHE_1959).get('hasFile')
import_move(mf_disney['path'], FICHE_1959, mf_disney)
attendre(R('POST', '/command', {'name': 'RescanMovie', 'movieId': FICHE_2020}))
m = R('GET', '/movie/%d' % FICHE_1959)
assert m.get('hasFile') and m['movieFile']['size'] == mf_disney['size'], 'Disney non importé'
jl({'type': 'video-deplacee-radarr', 'avant': mf_disney['path'], 'apres': m['movieFile']['path'], 'taille': mf_disney['size'], 'fiche_de': FICHE_2020,
    'fiche_vers': FICHE_1959, 'retour': 'Radarr, import manuel (mode move) de "%s" vers la fiche 59' % m['movieFile']['path']})
# 6. sous-titre du Disney à côté du Disney, au nom du nouveau fichier
base = os.path.splitext(H(m['movieFile']['path']))[0]
for g in garde:
    dst = base + '.en.srt'
    shutil.copy2(g, dst); os.chown(dst, 985, 966); os.chmod(dst, 0o664)
    jl({'type': 'srt-remis', 'avant': g, 'apres': dst, 'retour': 'mv "%s" "%s"' % (dst, srt[0])})
attendre(R('POST', '/command', {'name': 'RescanMovie', 'movieId': FICHE_1959}))
attendre(R('POST', '/command', {'name': 'RescanMovie', 'movieId': nb['id']}))
fcntl.flock(lock, fcntl.LOCK_UN)
for i in (FICHE_2020, FICHE_1959, nb['id']):
    mm = R('GET', '/movie/%d' % i)
    print(i, mm['title'], mm['year'], (mm.get('movieFile') or {}).get('relativePath'), [e.get('relativePath') for e in R('GET', '/extrafile?movieId=%d' % i)])
