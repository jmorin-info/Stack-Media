#!/usr/bin/env python3
"""kodi-perf-lot1.py --appliquer | --retour | --simuler : lot « performances » du 20/12/2026 (logo « MBS » absent du pack : plus de recherche répétée).
Garde-fous : CoreELEC, Player.GetActivePlayers vide, System.IdleTime(120), KODI-VERROU pris puis rendu, kodi-ecran-repos.py avant ReloadSkin.
Copies : sauvegardes/perf-20261220/ (station) et /storage/backup-claude-<TS>-perf1/ (box). Aucun redémarrage de Kodi, jamais de Clean."""
import os, sys, subprocess, time, json, shutil
P = '/srv/media-stack'; SK = '/storage/.kodi/addons/skin.arctic.fuse.3/1080i/Includes_Images.xml'
RSSH = P + '/outils/box/kodi-rssh.sh'; RPC = P + '/outils/box/kodi-rpc.py'; VERROU = P + '/KODI-VERROU'
KIT = P + '/plan/am6b/kit/v3-logos/patch-logos.py'; SAUV = P + '/sauvegardes/perf-20261220'
mode = sys.argv[1] if len(sys.argv) > 1 else '--simuler'
def ssh(cmd, entree=None):
    return subprocess.run([RSSH, cmd], input=entree, capture_output=True, timeout=60)
def rpc(m, p='{}'):
    return json.loads(subprocess.run(['python3', '-I', RPC, m, p], capture_output=True, text=True, timeout=20).stdout)
def garde():
    assert b'CoreELEC' in ssh('grep -i coreelec /etc/os-release').stdout, 'pas CoreELEC'
    assert rpc('Player.GetActivePlayers')['result'] == [], 'lecture en cours'
    r = rpc('XBMC.GetInfoBooleans', '{"booleans":["System.IdleTime(120)"]}')['result']
    assert r['System.IdleTime(120)'], 'box active depuis moins de 2 min'
os.makedirs(SAUV, exist_ok=True)
ts = time.strftime('%Y%m%d-%H%M%S')
loc = '/dev/shm/Includes_Images.perf1.xml'
if mode == '--simuler':
    open(loc, 'wb').write(ssh('cat ' + SK).stdout)
    print(subprocess.run(['python3', '-I', KIT, 'appliquer', loc], capture_output=True, text=True).stdout, 'MBS dans le fichier patché :', open(loc, encoding='utf-8').read().count('MBS')); sys.exit(0)
garde()
try: fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, ('perf-lot1 pid %d\n' % os.getpid()).encode()); os.close(fd)
except FileExistsError: sys.exit('KODI-VERROU présent : rien n\'est écrit')
try:
    garde()
    if mode == '--appliquer':
        orig = ssh('cat ' + SK).stdout
        open(SAUV + '/Includes_Images.xml.avant-' + ts, 'wb').write(orig)
        ssh('d=/storage/backup-claude-%s-perf1; mkdir -p $d && cp %s $d/' % (ts, SK))
        open(loc, 'wb').write(orig)
        print(subprocess.run(['python3', '-I', KIT, 'appliquer', loc], capture_output=True, text=True).stdout)
        assert open(loc, encoding='utf-8').read().count('MBS') >= 1
        ssh('cat > %s.nouveau && mv %s.nouveau %s' % (SK, SK, SK), open(loc, 'rb').read())
    elif mode == '--retour':
        av = sorted(f for f in os.listdir(SAUV) if f.startswith('Includes_Images.xml.avant-'))[0]   # la PREMIÈRE copie = état d'avant le lot
        ssh('cat > %s.nouveau && mv %s.nouveau %s' % (SK, SK, SK), open(SAUV + '/' + av, 'rb').read())
    else: sys.exit('usage : --simuler | --appliquer | --retour')
    chk = ssh('grep -c MBS ' + SK).stdout.decode().strip(); print('MBS dans le skin de la box :', chk)
    if subprocess.run(['python3', '-I', P + '/scripts/kodi-ecran-repos.py']).returncode == 0:
        print('ReloadSkin :', ssh('kodi-send --action="ReloadSkin()"').returncode)
        time.sleep(8); print('fenêtre :', rpc('XBMC.GetInfoLabels', '{"labels":["Skin.CurrentSkin","System.CurrentWindow"]}')['result'])
    else: print('écran pas au repos : le changement agira au prochain rechargement du skin')
finally:
    try: os.remove(VERROU)
    except OSError: pass
