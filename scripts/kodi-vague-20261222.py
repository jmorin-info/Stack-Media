#!/usr/bin/env python3
"""Vague du 22/12/2026 (« pose tout » de jmorin), box AM6B+. Seul écrivain après la pose media-vague-2212.
  --simuler                    ce que chaque lot ferait (versions, diff), n'écrit rien
  --appliquer LOT[,LOT...]     LOT = 1 menu d'actions + libellés (add-on mes.demandes, keymap) ; 2 pastilles (mes.suggestions + provenance) ;
                               3 onglet de la fiche série + « Sorti Inconnu » (skin) ; 5 service.reperes.saut seul (pause prolongée) ; 4 passer l'intro, boîte Regarder/Télécharger, barre TMDb Helper, widgets (hub Séries, rangée 2)
  --retour TS                  remet les fichiers de la sauvegarde TS (dossier /storage/backup-claude-TS-vague2212 sur la box, copie station sauvegardes/vague-20261222/TS)
Gardes : aucune lecture (pause comprise) ET IdleTime(120) (en tenant compte de MA dernière action), KODI-VERROU pris pour la durée, copie datée sur la box ET sur la station,
écran au repos (kodi-ecran-repos.py) avant buildtemplate / ReloadSkin (un seul ReloadSkin par exécution), télécommande qui reprend = arrêt immédiat. Jamais de Clean, de CEC, de /flash,
de changement de profil ; advancedsettings.xml intact."""
import json, os, subprocess, sys, time, shutil, importlib.util
PILE = '/srv/media-stack'; KIT = PILE + '/plan/am6b/kit'; V = PILE + '/KODI-VERROU'; RSSH = PILE + '/outils/box/kodi-rssh.sh'
spec = importlib.util.spec_from_file_location('uf', PILE + '/scripts/kodi-usb-fiches.py'); uf = importlib.util.module_from_spec(spec); spec.loader.exec_module(uf)
rpc, ssh = uf.rpc, uf.ssh
SK = '/storage/.kodi/addons/skin.arctic.fuse.3/1080i'; AD = '/storage/.kodi/addons'; P = '/storage/.kodi/userdata/profiles/home'
N = P + '/addon_data/script.skinvariables/nodes/skin.arctic.fuse.3'; TMDBH = AD + '/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/player/dialog/player.py'
KEYMAP = P + '/keymaps/zz-menu-actions.xml'
TS = time.strftime('%Y%m%d-%H%M%S'); BOX = '/storage/backup-claude-%s-vague2212' % TS; ST = '%s/sauvegardes/vague-20261222/%s' % (PILE, TS)
DERNIERE = [0.0]; STOP = []
def log(*a): print(time.strftime('%F %T'), *a, flush=True)
def action(): DERNIERE[0] = time.time()
def libre():
    if rpc('Player.GetActivePlayers'): return False
    n = 120 if not DERNIERE[0] else min(120, int(time.time() - DERNIERE[0]) - 3)
    return n <= 0 or bool(rpc('XBMC.GetInfoBooleans', {'booleans': ['System.IdleTime(%d)' % n]})['System.IdleTime(%d)' % n])
def attendre(max_s=1200):
    t = time.time(); ok = 0
    while time.time() - t < max_s:
        try: ok = ok + 1 if libre() else 0
        except Exception as e: log('box muette', e); ok = 0
        if ok >= 2: return
        time.sleep(15)
    raise SystemExit('box jamais libre : arrêt propre, rien de plus écrit')
def repos(max_s=1800):
    t = time.time()
    while time.time() - t < max_s:
        if subprocess.run(['python3', '-I', PILE + '/scripts/kodi-ecran-repos.py']).returncode == 0 and libre(): return True
        time.sleep(20)
    return False
def push(cible, data, mode=None):
    """écrit data (bytes) sur la box de façon atomique, relit pour comparer."""
    r = subprocess.run([RSSH, 'cat > %s.claude-new && mv -f %s.claude-new %s%s' % (cible, cible, cible, (' && chmod %s %s' % (mode, cible)) if mode else '')], input=data, capture_output=True)
    assert r.returncode == 0, r.stderr
    assert subprocess.run([RSSH, 'cat ' + cible], stdin=subprocess.DEVNULL, capture_output=True).stdout == data, 'relecture différente ' + cible
    action()
def lire(f): return subprocess.run([RSSH, 'cat ' + f], stdin=subprocess.DEVNULL, capture_output=True).stdout
def tar_dir(a):
    return subprocess.run(['tar', '-C', KIT, '--exclude=__pycache__', '-cf', '-', a], capture_output=True).stdout
def sauver(lot, chemins):
    os.makedirs(ST, exist_ok=True)
    ssh('mkdir -p %s && cd / && tar cf %s/avant-lot%s.tar %s 2>/dev/null; echo ok' % (BOX, BOX, lot, ' '.join(c.lstrip('/') for c in chemins)))
    open('%s/avant-lot%s.tar' % (ST, lot), 'wb').write(subprocess.run([RSSH, 'cat %s/avant-lot%s.tar' % (BOX, lot)], stdin=subprocess.DEVNULL, capture_output=True).stdout)
    log('sauvegarde lot %s : %s/avant-lot%s.tar (box) et %s (station)' % (lot, BOX, lot, ST))
def addon(a, lot):
    attendre()
    avant = ssh('grep -o \'version="[0-9.]*"\' %s/%s/addon.xml | sed -n 2p' % (AD, a)).strip()
    subprocess.run([RSSH, 'tar -C %s -xf - && rm -rf %s/%s/__pycache__ && chmod -R go-w %s/%s' % (AD, AD, a, AD, a)], input=tar_dir(a), capture_output=True, check=True); action()
    log('add-on', a, avant, '->', ssh('grep -o \'version="[0-9.]*"\' %s/%s/addon.xml | sed -n 2p' % (AD, a)).strip())
def maj_addons(liste):
    ssh('kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1; sleep 5'); action()
    for a in liste:
        try: rpc('Addons.SetAddonEnabled', {'addonid': a, 'enabled': False}); time.sleep(1); rpc('Addons.SetAddonEnabled', {'addonid': a, 'enabled': True}); action()
        except Exception as e: log('rechargement', a, e)
    time.sleep(3)
def skin_patch(lot, fichiers, script, extra_args=()):
    """récupère les fichiers du skin, les patche sur copie à la station, dépose, relit ; -> True si changé."""
    d = '/dev/shm/vague2212-%s' % lot; os.makedirs(d, exist_ok=True, mode=0o700); chg = False; avant = {}
    for f in fichiers: open('%s/%s' % (d, f), 'wb').write(lire('%s/%s' % (SK, f))); avant[f] = open('%s/%s' % (d, f), 'rb').read()
    r = subprocess.run(['python3', '-I', KIT + '/' + script, 'appliquer'] + ['%s/%s' % (d, f) for f in fichiers], capture_output=True, text=True); log(script, r.stdout.strip(), r.stderr.strip()[-300:])
    assert r.returncode == 0, 'patch en échec : rien déposé'
    for f in fichiers:
        apres = open('%s/%s' % (d, f), 'rb').read()
        if apres != avant[f]: attendre(); push('%s/%s' % (SK, f), apres); chg = True; log('déposé', f)
    return chg
def captures(tag, nav):
    for nom, args in nav:
        for _ in range(30):
            if libre(): break
            time.sleep(10)
        r = subprocess.run(['timeout', '150', 'python3', '-I', PILE + '/scripts/kodi-design.py', '--nav', '%s-%s' % (nom, tag)] + args, capture_output=True, text=True, cwd=PILE)
        log('capture', nom, tag, (r.stdout + r.stderr).strip()[-120:]); action()
NAV = [('v22-accueil', ['GUI.ActivateWindow={"window":"home"}']),
       ('v22-fiche-film', ['GUI.ActivateWindow={"window":"videos","parameters":["videodb://movies/titles/"]}', 'Input.Down', 'Input.Info'])]
def lot1():
    sauver(1, [AD + '/plugin.video.mes.demandes', KEYMAP]); addon('plugin.video.mes.demandes', 1)
    attendre(); push(KEYMAP, open(KIT + '/menu-actions/zz-menu-actions.xml', 'rb').read(), '644')
    ssh('kodi-send --action="Action(reloadkeymaps)" >/dev/null 2>&1'); action(); log('keymap posé :', ssh("grep -a 'zz-menu-actions' /storage/.kodi/temp/kodi.log | tail -2").strip())
    return ['plugin.video.mes.demandes']
def lot2():
    sauver(2, [AD + '/plugin.video.mes.suggestions', SK + '/Includes_Layouts.xml', SK + '/DialogVideoInfo.xml']); addon('plugin.video.mes.suggestions', 2)
    skin_patch(2, ['Includes_Layouts.xml', 'DialogVideoInfo.xml'], 'skin-provenance/patch-provenance.py'); skin_patch(2, ['Includes_Layouts.xml', 'DialogVideoInfo.xml'], 'af3-patchs/patch-pastille.py'); return ['plugin.video.mes.suggestions'], True
def lot3():
    sauver(3, [SK + '/Includes_Labels.xml', SK + '/Includes_Info.xml']); skin_patch(3, ['Includes_Labels.xml', 'Includes_Info.xml'], 'skin-vague-2212/patch-vague-2212.py'); return [], True
def lot4():
    sauver(4, [AD + '/service.reperes.saut', AD + '/plugin.video.stream.alldebrid', TMDBH, N + '/skinvariables-shortcut-homewidgets.json', N + '/skinvariables-shortcut-1102widgets.json'])
    for a in ('service.reperes.saut', 'plugin.video.stream.alldebrid'): addon(a, 4)
    d = '/dev/shm/vague2212-4'; os.makedirs(d, exist_ok=True, mode=0o700); open(d + '/player.py', 'wb').write(lire(TMDBH))
    r = subprocess.run(['python3', '-I', KIT + '/tmdbh-fr/patch-barre.py', 'appliquer', d + '/player.py'], capture_output=True, text=True); log('patch-barre', r.stdout.strip(), r.stderr.strip()[-200:])
    if r.returncode == 0 and open(d + '/player.py', 'rb').read() != lire(TMDBH): attendre(); push(TMDBH, open(d + '/player.py', 'rb').read()); log('TMDb Helper : barre masquée (effet à la prochaine lecture)')
    for j in ('skinvariables-shortcut-homewidgets.json', 'skinvariables-shortcut-1102widgets.json'):
        json.load(open('%s/v2-accueil/%s' % (KIT, j))); attendre(); push('%s/%s' % (N, j), open('%s/v2-accueil/%s' % (KIT, j), 'rb').read()); log('déposé', j)
    return ['service.reperes.saut', 'plugin.video.stream.alldebrid'], 'buildtemplate'
def lot5():
    sauver(5, [AD + '/service.reperes.saut']); addon('service.reperes.saut', 5); return ['service.reperes.saut']
def appliquer(lots):
    if os.path.exists(V): raise SystemExit('KODI-VERROU présent : arrêt')
    attendre(); fd = os.open(V, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, ('vague-20261222 pid %d %s\n' % (os.getpid(), time.strftime('%F %T'))).encode()); os.close(fd)
    try:
        log('verrou posé ; copie datée', TS); debut = int(ssh('wc -l < /storage/.kodi/temp/kodi.log').strip() or 0)
        captures('avant-' + TS[-4:], NAV) if os.environ.get('VAGUE_CAPTURES', '1') == '1' else None
        recharger, skin, bt = [], False, False
        for l in lots:
            r = {1: lot1, 2: lot2, 3: lot3, 4: lot4, 5: lot5}[l](); recharger += r[0] if isinstance(r, tuple) else r
            if isinstance(r, tuple): skin = skin or r[1] is True or r[1] == 'buildtemplate'; bt = bt or r[1] == 'buildtemplate'
        maj_addons(sorted(set(recharger)))
        if skin or bt:
            if repos():
                if bt: ssh('kodi-send --action="RunScript(script.skinvariables,action=buildtemplate,force=True)" >/dev/null 2>&1'); action(); time.sleep(25)
                ssh('kodi-send --action="ReloadSkin()" >/dev/null 2>&1'); action(); log('ReloadSkin unique demandé'); time.sleep(25)
            else: log('écran jamais au repos : ReloadSkin / buildtemplate NON faits (fichiers écrits)')
        captures('apres-' + TS[-4:], NAV) if os.environ.get('VAGUE_CAPTURES', '1') == '1' else None
        if libre(): rpc('GUI.ActivateWindow', {'window': 'home'}); action()
        log('erreurs kodi.log depuis le début :'); print(ssh("tail -n +%d /storage/.kodi/temp/kodi.log | grep -a -i ' error \\| exception\\|Misplaced\\|menu-actions\\|reperes' | grep -v 'fanart images\\|DefaultFolder' | cut -c1-260 | head -25" % debut))
        log('retour arrière : %s --retour %s' % (sys.argv[0], TS))
    finally:
        try: os.remove(V); log('verrou levé')
        except OSError: pass
def retour(ts):
    d = '/storage/backup-claude-%s-vague2212' % ts
    attendre(); open(V, 'x').write('vague-20261222 retour\n')
    try:
        for t in sorted(ssh('ls %s' % d).split()):
            lot = t.replace('avant-lot', '').replace('.tar', ''); log('retour lot', lot)
            if lot == '1': ssh('rm -rf %s/plugin.video.mes.demandes %s' % (AD, KEYMAP))
            if lot == '2': ssh('rm -rf %s/plugin.video.mes.suggestions' % AD)
            if lot == '5': ssh('rm -rf %s/service.reperes.saut' % AD)
            if lot == '4': ssh('rm -rf %s/service.reperes.saut %s/plugin.video.stream.alldebrid' % (AD, AD))
            ssh('cd / && tar xf %s/%s' % (d, t)); action()
        ssh('kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1; kodi-send --action="Action(reloadkeymaps)" >/dev/null 2>&1'); action()
        if repos(): ssh('kodi-send --action="RunScript(script.skinvariables,action=buildtemplate,force=True)" >/dev/null 2>&1'); time.sleep(25); ssh('kodi-send --action="ReloadSkin()" >/dev/null 2>&1'); log('ReloadSkin demandé')
    finally: os.remove(V)
if __name__ == '__main__':
    m = sys.argv[1] if len(sys.argv) > 1 else ''
    if m == '--simuler':
        for a in ('plugin.video.mes.demandes', 'plugin.video.mes.suggestions', 'service.reperes.saut', 'plugin.video.stream.alldebrid'):
            log(a, 'box', ssh('grep -o \'version="[0-9.]*"\' %s/%s/addon.xml | sed -n 2p' % (AD, a)).strip(), 'kit', subprocess.run("grep -o 'version=\"[0-9.]*\"' %s/%s/addon.xml | sed -n 2p" % (KIT, a), shell=True, capture_output=True, text=True).stdout.strip())
        log('keymap', ssh('ls -l %s 2>&1' % KEYMAP).strip())
    elif m == '--appliquer': appliquer([int(x) for x in sys.argv[2].split(',')])
    elif m == '--retour': retour(sys.argv[2])
    else: print(__doc__); sys.exit(2)
