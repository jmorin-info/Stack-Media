#!/usr/bin/env python3
"""Clôture du pilote de remplacement VF (terminé le 15/12/2026 03:35, « en cours=33 »).
Remet les films du Trident restés en profil 7/8 SURVEILLÉS (mise à niveau permise, donc remplaçables par le RSS de Radarr
sans les garde-fous du pilote) en profil 10 « Local (sans mise à niveau) », non surveillés.
À LANCER SEULEMENT APRÈS ACCORD DE JMORIN (revue du 18/12/2026, préparé sans être appliqué).

usage : python3 -I pilote-cloture.py --simuler | --appliquer | --retour FICHIER_ETAT  [--avec-365] [--avec-remplaces]
  défaut           : les 33 films « en attente » de pilote.json (fichier inchangé depuis fid0)
  --avec-365       : ajoute Ratchet et Clank (id 365, laissé en attente par anim_grab)
  --avec-remplaces : ajoute les 32 films déjà remplacés (eux aussi restés en 7/8 surveillés)
Méthode : pour chaque id, GET /movie/{id}, seuls qualityProfileId=10 et monitored=False changent, PUT, relecture.
L'état d'avant (profil, surveillance) est écrit dans plan/trident/remplacement-vf-etat/cloture-avant-<date>.json ;
--retour <ce fichier> remet profil et surveillance d'avant (même méthode GET/PUT champ par champ)."""
import json, sys, time, urllib.request
ETAT = '/srv/media-stack/plan/trident/remplacement-vf-etat'
PROFIL_LOCAL = 10
def _env(k, f='/srv/media-stack/secrets/apps.env'):
    for l in open(f):
        if l.startswith(k + '='): return l.split('=', 1)[1].strip().strip('"').strip("'")
KEY = _env('RADARR_API_KEY'); BASE = 'http://127.0.0.1:7878/api/v3'
def api(m, p, body=None):
    r = urllib.request.Request(BASE + p, data=json.dumps(body).encode() if body is not None else None, method=m,
                               headers={'X-Api-Key': KEY, 'Content-Type': 'application/json'})
    with urllib.request.urlopen(r, timeout=120) as x:
        t = x.read(); return json.loads(t) if t else None
def poser(mid, profil, surv, appliquer):
    m = api('GET', f'/movie/{mid}')
    avant = (m['qualityProfileId'], m['monitored'])
    if avant == (profil, surv): return avant, 'deja'
    if not appliquer: return avant, 'a changer'
    m['qualityProfileId'] = profil; m['monitored'] = surv
    api('PUT', f'/movie/{mid}?moveFiles=false', m)
    n = api('GET', f'/movie/{mid}')
    return avant, 'ok' if (n['qualityProfileId'], n['monitored']) == (profil, surv) else 'ECHEC relecture'
def main(a):
    if '--retour' in a:
        f = a[a.index('--retour') + 1]; etat = json.load(open(f))
        for mid, v in etat.items():
            print(mid, v['title'], poser(int(mid), v['qualityProfileId'], v['monitored'], True))
        return
    if not ({'--simuler', '--appliquer'} & set(a)): sys.exit(__doc__)
    appliquer = '--appliquer' in a
    p = json.load(open(ETAT + '/pilote.json'))
    ids = [int(k) for k, v in p.items() if not v.get('ok')]
    if '--avec-remplaces' in a: ids += [int(k) for k, v in p.items() if v.get('ok')]
    if '--avec-365' in a: ids.append(365)
    films = {m['id']: m for m in api('GET', '/movie')}
    file_att = {q['movieId'] for q in api('GET', '/queue?pageSize=200')['records'] if q.get('movieId')}
    sauve = {}
    for mid in ids:
        m = films.get(mid)
        if not m: print(mid, 'absent de Radarr : ignoré'); continue
        if not m['path'].startswith('/data/trident'): print(mid, m['title'], 'hors Trident : ignoré'); continue
        if mid in file_att: print(mid, m['title'], 'dans la file Radarr : ignoré'); continue
        sauve[str(mid)] = {'title': m['title'], 'qualityProfileId': m['qualityProfileId'], 'monitored': m['monitored']}
    if appliquer:
        f = ETAT + '/cloture-avant-' + time.strftime('%Y%m%d-%H%M%S') + '.json'
        json.dump(sauve, open(f, 'w'), ensure_ascii=False, indent=1); print('état d\'avant :', f)
    n = 0
    for mid, v in sauve.items():
        r = poser(int(mid), PROFIL_LOCAL, False, appliquer); n += r[1] in ('ok', 'a changer')
        print(('APPLIQUE ' if appliquer else 'SIMULATION ') + mid, v['title'], r)
    print(f'{len(sauve)} film(s) examinés, {n} {"modifiés" if appliquer else "à modifier"}')
    if appliquer: print('retour arrière : python3 -I', sys.argv[0], '--retour', f)
if __name__ == '__main__': main(sys.argv[1:])
