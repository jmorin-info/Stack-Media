#!/usr/bin/env python3
"""(Déjà appliqué le 23/12 à 09:22 ; conservé pour mémoire : un nouveau --appliquer échouerait, la série 52 n'ayant plus ces fichiers.)
The Innocents (2018) : déplace par Sonarr (import manuel, mode move) les 8 fichiers rangés sous The Innocent (2021), série 52 -> 107.
Annexes .nfo / -thumb.jpg (métadonnées d'El Inocente, fausses pour ces vidéos) : archivées (copie vérifiée puis retrait) sous la sauvegarde.
usage : --simuler | --appliquer"""
import sys, os, json, time, fcntl, shutil, filecmp
sys.path.insert(0, '/srv/media-stack/scripts/qualite'); sys.dont_write_bytecode = True
import qualite_lib as Q
S = Q.Arr('sonarr')
B = '/var/lib/autre-service/sauvegardes/mediatheque-corrections-20261223'
J = B + '/deplacements.jsonl'
SRC = '/srv/media/trident/Séries/The Innocent/Season 01'
ARCH = B + '/annexes-the-innocent-2021/Season 01'
mode = sys.argv[1] if len(sys.argv) > 1 else ''
assert mode in ('--simuler', '--appliquer')
app = mode == '--appliquer'
eps = {e['episodeNumber']: e for e in S('GET', '/episode?seriesId=107') if e['seasonNumber'] == 1}
fic = sorted(S('GET', '/episodefile?seriesId=52'), key=lambda f: f['path'])
assert len(fic) == 8 and len(eps) == 8
def jl(d):
    with open(J, 'a') as f: f.write(json.dumps(dict(d, t=time.strftime('%F %T')), ensure_ascii=False) + '\n')
lock = open('/srv/media-stack/config/qualite/ameliorer.lock', 'w')
fcntl.flock(lock, fcntl.LOCK_EX)
files = []
for f in fic:
    import re
    n = int(re.search(r'S01E(\d\d)', f['path']).group(1))
    h = f['path'].replace('/data/trident/series', '/srv/media/trident/Séries')
    base = os.path.splitext(h)[0]
    for ann in (base + '.nfo', base + '-thumb.jpg'):
        if os.path.exists(ann):
            dst = os.path.join(ARCH, os.path.basename(ann))
            print(('archive' if app else 'archiverait'), os.path.basename(ann))
            if app:
                os.makedirs(ARCH, exist_ok=True)
                shutil.copy2(ann, dst)
                assert filecmp.cmp(ann, dst, shallow=False)
                os.unlink(ann)
                jl({'type': 'annexe-archivee', 'avant': ann, 'apres': dst, 'retour': 'cp -a "%s" "%s" && chown media:media "%s"' % (dst, ann, ann)})
    files.append({'path': f['path'], 'seriesId': 107, 'episodeIds': [eps[n]['id']], 'quality': f['quality'], 'languages': f['languages'],
                  'releaseGroup': f.get('releaseGroup') or '', 'indexerFlags': 0, 'releaseType': 'singleEpisode'})
    print('E%02d %s -> série 107 épisode %d (%s)' % (n, os.path.basename(f['path'])[:60], eps[n]['id'], eps[n]['title']))
if app:
    cmd = S('POST', '/command', {'name': 'ManualImport', 'importMode': 'move', 'files': files})
    jl({'type': 'import-manuel-sonarr', 'commande': cmd['id'], 'fichiers': [x['path'] for x in files], 'serie_de': 52, 'serie_vers': 107})
    for _ in range(90):
        time.sleep(10)
        c = S('GET', '/command/%d' % cmd['id'])
        if c['status'] in ('completed', 'failed', 'aborted'):
            break
    print('commande', c['status'], c.get('message'))
fcntl.flock(lock, fcntl.LOCK_UN)
