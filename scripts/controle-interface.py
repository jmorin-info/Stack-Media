#!/usr/bin/env python3
"""Contrôle quotidien de l'interface de la box (analyse UI/UX, 19/12/2026) — LECTURE SEULE, rien n'est écrit sur la box.

usage : python3 -I controle-interface.py [--sans-ntfy]
  1. af3-patchs.sh --verifier : patchs du skin, traduction, add-ons gelés, correctifs tiers (0 écart attendu) ;
  2. kodi.log (+ kodi.old.log) : erreurs des dernières 24 h, hors bruit de démarrage connu ; taux par heure (objectif SPEC § 3.10 : ≤ 1/h au repos) ;
  3. crashlogs : nouveau crashlog depuis le contrôle précédent ;
  4. accueil : temps et nombre d'éléments de chaque rangée (Files.GetDirectory, seulement si aucune lecture et personne ne navigue).
Résultat : plan/produit-20261218/mesures/controle-interface-<date>.json et une ligne dans sauvegardes/controle-interface/journal.tsv.
Une seule notification ntfy (niveau 3) si anomalie : écart de patch, nouveau crashlog, plus de 24 erreurs/24 h, rangée > 3 s ou vide anormalement.
Code 0 = rien à signaler, 3 = anomalie signalée, 1 = erreur du contrôle.
"""
import base64, json, os, re, subprocess, sys, time, urllib.request

PILE = '/srv/media-stack'
sys.path.insert(0, PILE + '/scripts/qualite'); sys.path.insert(0, PILE + '/scripts')
import lib_commun as lc
SORTIE = os.environ.get('CONTROLE_SORTIE') or PILE + '/plan/produit-20261218/mesures'      # variables d'essai (CONTROLE_*) : jamais posées en production
JOURNAL = os.environ.get('CONTROLE_JOURNAL') or PILE + '/sauvegardes/controle-interface'
BRUIT = re.compile(r'connman\.|xkb\]|UPower|Kodi is not playing any file|non-fanart images|image results will be trimmed|Unable to find plugin plugin.program.autocompletion')
RANGEES_VIDES_PERMISES = {'En cours de téléchargement', 'Sur disque USB', 'Ma liste'}


def env(f):
    d = {}
    for l in open(f'{PILE}/secrets/{f}', encoding='utf-8'):
        l = l.strip()
        if '=' in l and not l.startswith('#'):
            k, v = l.split('=', 1); d[k.replace('export ', '')] = v.strip().strip('"').strip("'")
    return d


A, M = env('apps.env'), env('media.env')
HOTE = os.environ.get('CONTROLE_HOTE') or M['COREELEC_HOST']
AUTH = base64.b64encode(f"{A['KODI_WEB_USER']}:{A['KODI_WEB_PASSWORD']}".encode()).decode()


class BoxInjoignable(Exception):
    """revue-pm I-4 : box éteinte ou en veille = « contrôle reporté », jamais une anomalie ni un compteur remis à zéro."""


def rpc(m, p=None, delai=20):
    return lc.kodi_rpc(m, p, timeout=delai, hote=os.environ.get('CONTROLE_HOTE'))      # lib_commun (22/12/2026) ; CONTROLE_HOTE = essais contre un faux Kodi


def ssh(cmd):
    d = '/dev/shm/controle-interface'; os.makedirs(d, mode=0o700, exist_ok=True)
    fd = os.open(d + '/pw', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)      # revue-pm M-20 : jamais lisible, même un instant
    with os.fdopen(fd, 'w') as f: f.write(M['COREELEC_PASSWORD'])
    fd = os.open(d + '/ap', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o700)
    with os.fdopen(fd, 'w') as f: f.write(f'#!/bin/sh\ncat {d}/pw\n')
    try:
        c = subprocess.run(['ssh', '-o', 'ConnectTimeout=8', '-o', f'UserKnownHostsFile={PILE}/config/kodi-ssh/known_hosts', '-o', 'PubkeyAuthentication=no',
                               '-o', 'NumberOfPasswordPrompts=1', '-o', 'LogLevel=ERROR', f'root@{HOTE}', cmd],
                              env=dict(os.environ, SSH_ASKPASS=d + '/ap', SSH_ASKPASS_REQUIRE='force'), capture_output=True, text=True,
                              timeout=60, stdin=subprocess.DEVNULL)
        if c.returncode == 255:      # code de ssh lui-même : connexion impossible (les autres codes sont ceux de la commande, ex. grep sans résultat)
            raise BoxInjoignable('ssh')
        return c.stdout
    except subprocess.TimeoutExpired:
        raise BoxInjoignable('délai')
    finally:
        for f in ('pw', 'ap'):
            try: os.remove(f'{d}/{f}')
            except OSError: pass


def reporte(r, a, raison):
    """Box injoignable : on note « contrôle reporté » (sans anomalie, sans toucher à crashlogs.txt) ; seul le 3e jour de suite déclenche une information."""
    f = JOURNAL + '/reportes.txt'
    try: n = int(open(f).read().strip() or 0) + 1
    except (OSError, ValueError): n = 1
    open(f, 'w').write(str(n))
    r.update(anomalies=[], controle='reporté : box injoignable (%s)' % raison, jours_reportes=n)
    json.dump(r, open(f"{SORTIE}/controle-interface-{time.strftime('%Y%m%d')}.json", 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    with open(JOURNAL + '/journal.tsv', 'a', encoding='utf-8') as j:
        j.write('\t'.join([r['date'], '', '', '', '', 'REPORTÉ : box injoignable, contrôle reporté (%d jour(s) de suite)' % n]) + '\n')
    print('box injoignable, contrôle reporté (%d jour(s) de suite) | rien à signaler' % n)
    if n >= 3 and '--sans-ntfy' not in a:
        try:
            import qualite_lib as Q
            Q.ntfy('Interface de la box', 'Contrôle reporté %d jours de suite : la box est injoignable (éteinte ?).' % n, 2)
        except Exception as e:
            print('ntfy impossible :', e)
    return 0


def main(a):
    os.makedirs(SORTIE, exist_ok=True); os.makedirs(JOURNAL, exist_ok=True)
    r = {'date': time.strftime('%F %T')}
    try:
        rpc('Player.GetActivePlayers', delai=8)      # sonde : box allumée ?
    except Exception as e:
        return reporte(r, a, type(e).__name__)
    try:
        return controle(a, r)
    except BoxInjoignable as e:
        return reporte(r, a, 'ssh ' + str(e))


def controle(a, r):
    anomalies = []
    try: os.remove(JOURNAL + '/reportes.txt')
    except OSError: pass
    # 1. patchs
    v = subprocess.run(['bash', PILE + '/scripts/af3-patchs.sh', '--verifier'], capture_output=True, text=True, timeout=600)
    m = re.search(r'bilan : (\d+) écart', v.stdout)
    r['ecarts_patchs'] = int(m.group(1)) if m else -1
    r['ecarts_detail'] = [l.strip() for l in v.stdout.splitlines() if 'ÉCART' in l][:10]
    if r['ecarts_patchs'] != 0:
        anomalies.append('%s écart(s) de patchs du skin ou des add-ons (af3-patchs.sh --appliquer)' % r['ecarts_patchs'])
    # 2. erreurs kodi.log sur 24 h
    limite = time.strftime('%Y-%m-%d %H:%M', time.localtime(time.time() - 86400))
    lignes = ssh('cat /storage/.kodi/temp/kodi.old.log /storage/.kodi/temp/kodi.log 2>/dev/null | grep " error <general>: "').splitlines()
    err = [l for l in lignes if l[:16] >= limite and not BRUIT.search(l)]
    types = {}
    for l in err:
        k = re.sub(r'\d{3,}', 'N', l.split('error <general>: ', 1)[-1])[:90]
        types[k] = types.get(k, 0) + 1
    r['erreurs_24h'] = len(err)
    r['erreurs_par_heure'] = round(len(err) / 24, 2)
    r['erreurs_types'] = sorted(types.items(), key=lambda x: -x[1])[:8]
    if len(err) > 24:
        anomalies.append('%d erreurs kodi.log en 24 h (objectif ≤ 24) : %s' % (len(err), r['erreurs_types'][0][0] if types else ''))
    # 3. crashlogs
    n = len([l for l in ssh('ls /storage/.kodi/temp').split() if l.startswith('kodi_crashlog_')])
    prec_f = JOURNAL + '/crashlogs.txt'
    prec = int(open(prec_f).read().strip() or 0) if os.path.exists(prec_f) else n
    open(prec_f, 'w').write(str(n))
    r['crashlogs'], r['nouveaux_crashlogs'] = n, max(0, n - prec)
    if n > prec:
        anomalies.append('%d nouveau(x) crashlog(s) Kodi' % (n - prec))
    # 4. accueil
    r['accueil'] = []
    try:
        occupe = bool(rpc('Player.GetActivePlayers')) or not rpc('XBMC.GetInfoBooleans', {'booleans': ['System.IdleTime(120)']}).get('System.IdleTime(120)')
    except Exception as e:
        occupe = True; anomalies.append('Kodi injoignable (%s)' % type(e).__name__)
    if occupe:
        r['accueil_note'] = 'box occupée (lecture ou navigation) : rangées non mesurées'
    else:
        lent = []
        for x in json.load(open(PILE + '/plan/am6b/kit/v2-accueil/skinvariables-shortcut-homewidgets.json')):
            try:        # revue-pm M-20 : une lecture a pu démarrer entre deux rangées : on s'arrête là
                if rpc('Player.GetActivePlayers', delai=8):
                    r['accueil_note'] = 'lecture démarrée pendant la mesure : rangées suivantes non mesurées'
                    break
            except Exception:
                break
            chemin = re.sub(r'\$INFO\[Window\(Home\)\.Property\([A-Za-z.]+\)\]', '', x['path'])
            t = time.time()
            try:
                f = (rpc('Files.GetDirectory', {'directory': chemin, 'media': 'video', 'properties': ['title']}, 30) or {}).get('files') or []
            except Exception:
                f = None
            d = round(time.time() - t, 2)
            r['accueil'].append({'rangee': x['label'], 'elements': None if f is None else len(f), 'secondes': d})
            if d > 3 or (f is not None and not f and x['label'] not in RANGEES_VIDES_PERMISES) or f is None:
                lent.append('%s (%s s, %s élément(s))' % (x['label'], d, 'erreur' if f is None else len(f)))
        r['accueil_total_s'] = round(sum(y['secondes'] for y in r['accueil']), 2)
        if lent:
            anomalies.append('rangées lentes ou vides : ' + ', '.join(lent))
    r['anomalies'] = anomalies
    p = f"{SORTIE}/controle-interface-{time.strftime('%Y%m%d')}.json"
    json.dump(r, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    with open(JOURNAL + '/journal.tsv', 'a', encoding='utf-8') as j:
        j.write('\t'.join([r['date'], str(r['ecarts_patchs']), str(r['erreurs_24h']), str(r['nouveaux_crashlogs']),
                           str(r.get('accueil_total_s', '')), ' | '.join(anomalies) or 'OK']) + '\n')
    print(json.dumps({k: r[k] for k in ('ecarts_patchs', 'erreurs_24h', 'erreurs_par_heure', 'crashlogs', 'nouveaux_crashlogs')}, ensure_ascii=False),
          '| accueil', r.get('accueil_total_s', r.get('accueil_note')), '|', anomalies or 'rien à signaler')
    if anomalies and '--sans-ntfy' not in a:
        try:
            import qualite_lib as Q
            Q.ntfy('Interface de la box', ' ; '.join(anomalies)[:900], 3)
        except Exception as e:
            print('ntfy impossible :', e)
    return 3 if anomalies else 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:
        print('ERREUR du contrôle :', repr(e)); sys.exit(1)
