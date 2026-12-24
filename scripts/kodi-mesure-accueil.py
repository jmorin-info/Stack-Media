#!/usr/bin/env python3
"""kodi-mesure-accueil.py ETIQUETTE : mesures de chargement de l'accueil de la box (lecture seule), ajoutées à plan/am6b/captures/design-20261220/mesures.txt.
1) donnée : durée de Files.GetDirectory (3 essais, médiane) des chemins des rangées « Collection du jour » et « Collections » (ne dépend pas du format de rangée) ;
2) skin : durée du dernier chargement du skin d'après kodi.log (première « Loading skin file » jusqu'à « skin loaded... ») et de Home.xml qui suit ;
3) cache : nombre d'images de fanart de ces rangées déjà dans le cache de textures (Textures13.db) sur le nombre d'éléments.
Garde : aucune lecture en cours. Aucune écriture sur la box, aucune navigation."""
import json, os, re, statistics, subprocess, sys, time, sqlite3, tempfile
P = '/srv/media-stack'; RPC = P + '/outils/box/kodi-rpc.py'; RSSH = P + '/outils/box/kodi-rssh.sh'
import base64, urllib.request, urllib.parse
_E = dict(l.rstrip('\n').split('=', 1) for l in open(P + '/secrets/apps.env') if '=' in l and not l.startswith('#'))
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); import lib_commun as lc
def rpc(m, p='{}', t=60):     # sans la troncature à 3000 caractères de kodi-rpc.py ; lib_commun.kodi_rpc (22/12/2026), réponse entière
    return lc.kodi_rpc(m, json.loads(p), timeout=t, brut=True)
def norm(u): return urllib.parse.unquote(u[8:-1]) if u.startswith('image://') and u.endswith('/') else u
def ssh(c): return subprocess.run([RSSH, c], capture_output=True, timeout=120).stdout
et = sys.argv[1]
assert rpc('Player.GetActivePlayers')['result'] == [], 'lecture en cours'
CH = {'collection_du_jour': 'plugin://plugin.video.mes.demandes/?action=collection_du_jour', 'collections': 'plugin://plugin.video.mes.demandes/?action=collections'}
res = {'etiquette': et, 'date': time.strftime('%F %T')}
for k, c in CH.items():
    t = []; n = 0; fan = []; pos = []
    for _ in range(3):
        a = time.time(); r = rpc('Files.GetDirectory', json.dumps({'directory': c, 'media': 'video', 'properties': ['art']}), 90); t.append(time.time() - a)
        it = (r.get('result') or {}).get('files') or []; n = len(it); fan = [(i.get('art') or {}).get('fanart') or (i.get('art') or {}).get('landscape') for i in it]; pos = [(i.get('art') or {}).get('poster') or (i.get('art') or {}).get('thumb') for i in it]
    res[k] = {'elements': n, 'mediane_s': round(statistics.median(t), 3), 'essais_s': [round(x, 3) for x in t]}
    d = tempfile.mkdtemp(dir='/dev/shm'); open(d + '/t.db', 'wb').write(ssh('cat /storage/.kodi/userdata/profiles/home/Database/Textures13.db'))
    db = sqlite3.connect(d + '/t.db'); urls = set()
    for (u,) in db.execute('select url from texture'):
        urls.add(u); urls.add(urllib.parse.unquote(u[8:-1]) if u.startswith('image://') and u.endswith('/') else u)
    db.close(); os.system('rm -rf ' + d)
    res[k]['affiche_en_cache'] = '%d/%d' % (sum(1 for f in pos if f and (f in urls or norm(f) in urls)), len([f for f in pos if f]))
    res[k]['fanart_en_cache'] = '%d/%d' % (sum(1 for f in fan if f and (f in urls or norm(f) in urls)), len([f for f in fan if f]))
log = ssh('cat /storage/.kodi/temp/kodi.log').decode('utf-8', 'replace').splitlines()
def ts(l):
    m = re.match(r'(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\.(\d+)', l); return time.mktime(time.strptime(m.group(1), '%Y-%m-%d %H:%M:%S')) + int(m.group(2)) / 1000 if m else None
fins = [i for i, l in enumerate(log) if 'skin loaded...' in l]
blocs = []
for n, fin in enumerate(fins):
    prec = fins[n - 1] if n else -1
    debut = next((i for i in range(max(prec + 1, fin - 60), fin) if 'Loading skin file' in log[i] and ts(log[fin]) - ts(log[i]) < 5), fin)
    blocs.append({'date': log[fin][:19], 'chargement_s': round(ts(log[fin]) - ts(log[debut]), 3)})
res['chargements_skin_recents'] = blocs[-4:]      # chaque ReloadSkin / buildtemplate de la session de Kodi, du plus ancien au plus récent
print(json.dumps(res, ensure_ascii=False))
open(P + '/plan/am6b/captures/design-20261220/mesures.txt', 'a').write(json.dumps(res, ensure_ascii=False) + '\n')
