#!/usr/bin/env python3
"""Lot du soir du 19/12/2026 (box AM6B+) : attend que la box soit libre (aucune lecture ET System.IdleTime(600), jusqu'à 03:00), pose KODI-VERROU
(pid de CE processus durable, levé par trap/finally), puis en série : addons -> seance -> logos+correctif OSD (sauvegarde, un seul ReloadSkin) -> fiches USB -> contrôles.
Aucun Clean, aucun redémarrage de Kodi, aucun changement de profil, aucune commande CEC, advancedsettings.xml intact.
usage : kodi-lot-20261219-soir.py [--attendre-seulement]"""
import datetime, json, os, signal, subprocess, sys, time

IDLE = int(os.environ.get('BOX_IDLE_S', '600'))
PILE = '/srv/media-stack'; V = PILE + '/KODI-VERROU'; KIT = PILE + '/plan/am6b/kit'
import importlib.util
spec = importlib.util.spec_from_file_location('uf', PILE + '/scripts/kodi-usb-fiches.py'); uf = importlib.util.module_from_spec(spec); spec.loader.exec_module(uf)
rpc, ssh = uf.rpc, uf.ssh
LIMITE = datetime.datetime.combine(datetime.date.today() + datetime.timedelta(days=1), datetime.time(3, 0))
def log(*a): print(time.strftime('%F %T'), *a, flush=True)
DERNIERE_ECRITURE = [0.0]          # horodatage de la dernière écriture du script LUI-MÊME (add-ons, UpdateLocalAddons, fichiers du skin...)
def ecriture():
    DERNIERE_ECRITURE[0] = time.time()
def libre(apres_ecriture=False):
    """aucune lecture ET System.IdleTime(600) ; avec apres_ecriture : IdleTime(120) suffit si >= 120 s se sont écoulées depuis NOTRE dernière
    écriture (l'installation d'un add-on remet IdleTime à zéro : ce n'est pas jmorin)."""
    try:
        if rpc('Player.GetActivePlayers'): return False
        if rpc('XBMC.GetInfoBooleans', {'booleans': [f'System.IdleTime({IDLE})']})[f'System.IdleTime({IDLE})']: return True
        return bool(apres_ecriture and DERNIERE_ECRITURE[0] and time.time() - DERNIERE_ECRITURE[0] >= 120
                    and rpc('XBMC.GetInfoBooleans', {'booleans': ['System.IdleTime(120)']})['System.IdleTime(120)'])
    except Exception as e:
        log('box muette :', e); return False
def attendre(apres_ecriture=False):
    ok = 0
    while datetime.datetime.now() < LIMITE:
        if libre(apres_ecriture):
            ok += 1
            if ok >= 2: return True      # deux contrôles consécutifs à 20 s d'écart
        else: ok = 0
        time.sleep(20)
    return False
def sh(cmd, **kw):
    log('$', cmd if isinstance(cmd, str) else ' '.join(cmd))
    r = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True, **kw); print(r.stdout[-3000:], r.stderr[-1500:], flush=True); return r
def verifier_libre(etape):
    """entre deux étapes : ATTEND (verrou conservé) que la box redevienne libre, au plus tard LIMITE ; sinon arrêt propre."""
    if libre(DERNIERE_ECRITURE[0] > 0): return
    log(f'box pas libre avant « {etape} » : j\'attends (verrou conservé)')
    if not attendre(True): raise SystemExit(f'box jamais libre avant la limite, étape « {etape} » non faite : arrêt propre')
    log(f'box libre, reprise : {etape}')
def version_kit(a):
    import re; return re.findall(r'version="([0-9.]+)"', open(f'{KIT}/{a}/addon.xml').read())[1]
def a_jour(a):
    try: return rpc('Addons.GetAddonDetails', {'addonid': a, 'properties': ['version']})['addon']['version'] == version_kit(a)
    except Exception: return False
def main():
    if not attendre(): log('box jamais libre avant 03:00 : abandon, rien écrit'); return 3
    fd = os.open(V, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.write(fd, f'lot-soir-20261219 pid {os.getpid()} {time.strftime("%F %T")}\n'.encode()); os.close(fd)
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(143))
    env = dict(os.environ, KODI_VERROU_PROPRIO='1')
    try:
        log('verrou posé'); debut_log = int(ssh('wc -l < /storage/.kodi/temp/kodi.log').strip() or 0)
        crash0 = ssh('ls /storage/.kodi/temp | grep -c crashlog').strip()
        env['KODI_SANS_RELOAD'] = '1'    # un seul ReloadSkin, à la fin, écran au repos
        if all(a_jour(a) for a in ('plugin.video.mes.demandes', 'plugin.video.mes.suggestions')): log('add-ons déjà à la bonne version : bloc addons sauté')
        else:
            verifier_libre('addons'); r = sh([PILE + '/scripts/v2-kodi-blocs.sh', '--appliquer', 'addons'], env=env); ecriture()
        verifier_libre('seance'); r2 = sh([PILE + '/scripts/v2-kodi-blocs.sh', '--appliquer', 'seance'], env=env); ecriture()
        # studio Geißendörfer : nom exact dans les journaux
        log('studio :', ssh("grep -a -h -o 'studios.coloured/Gei[^.]*' /storage/.kodi/temp/kodi.log /storage/.kodi/temp/kodi.old.log | sort | uniq -c").strip())
        verifier_libre('skin'); TS = time.strftime('%Y%m%d-%H%M%S'); B = f'/storage/backup-claude-{TS}-lot-soir-skin'; ST = f'{PILE}/sauvegardes/lot-soir-20261219/{TS}'
        os.makedirs(ST, exist_ok=True); S = '/storage/.kodi/addons/skin.arctic.fuse.3/1080i/'
        fich = {'Includes_Images.xml': (KIT + '/v3-logos/patch-logos.py'), 'Includes_Paths.xml': (KIT + '/af3-patchs/patch-osd-episodes.py')}
        ssh(f'mkdir -p {B} && cp -p {S}Includes_Images.xml {S}Includes_Paths.xml {B}/ && ls {B}')
        os.makedirs('/dev/shm/lot-soir', exist_ok=True, mode=0o700); changes = 0
        for f, sc in fich.items():
            loc = '/dev/shm/lot-soir/' + f; open(loc, 'w', encoding='utf-8').write(ssh(f'cat {S}{f}'))
            subprocess.run(['cp', loc, f'{ST}/{f}.avant'])
            avant = open(loc, encoding='utf-8').read()
            rr = subprocess.run(['python3', '-I', sc, 'appliquer', loc], capture_output=True, text=True); log(f, rr.stdout.strip(), rr.stderr.strip())
            if rr.returncode: raise SystemExit('échec patch ' + f)
            apres = open(loc, encoding='utf-8').read()
            if apres != avant:
                ssh(f'cat > {S}{f}.claude-new && mv -f {S}{f}.claude-new {S}{f}', stdin=apres); changes += 1; ecriture()
                assert ssh(f'cat {S}{f}') == apres, 'relecture différente ' + f
        log('retour arrière skin : cp -p', B + '/Includes_*.xml', S, ' puis ReloadSkin()')
        verifier_libre('fiches USB'); sh(['python3', '-I', PILE + '/scripts/kodi-usb-fiches.py', '--appliquer'], env=dict(env, KODI_IDLE_MIN='120')); ecriture()
        # ReloadSkin unique, seulement si le skin a changé et l'écran est au repos
        if changes or True:     # le patch secours (Includes_Actions.xml, 18:06:57) et le patch séance attendent aussi un rechargement
            t = time.time()
            while datetime.datetime.now() < LIMITE and not (subprocess.run(['python3', '-I', PILE + '/scripts/kodi-ecran-repos.py']).returncode == 0 and libre()):
                if time.time() - t < 25: log('écran pas au repos : j\'attends avant l\'unique ReloadSkin')
                time.sleep(20)
            if subprocess.run(['python3', '-I', PILE + '/scripts/kodi-ecran-repos.py']).returncode == 0 and libre():
                ssh('kodi-send --action="ReloadSkin()" >/dev/null 2>&1'); log('ReloadSkin demandé'); time.sleep(25)
            else: log('écran pas au repos : ReloadSkin NON fait (fichiers écrits, effet au prochain rechargement)')
        # contrôles
        sk = rpc('Settings.GetSettingValue', {'setting': 'lookandfeel.skin'}); log('skin actif :', sk)
        for a in ('plugin.video.mes.demandes', 'plugin.video.mes.suggestions', 'service.seance.cinema', 'skin.arctic.fuse.3'):
            d = rpc('Addons.GetAddonDetails', {'addonid': a, 'properties': ['version', 'enabled']})['addon']; log('add-on', a, d['version'], d['enabled'])
        try: log('GetDirectory mes.demandes :', len(rpc('Files.GetDirectory', {'directory': 'plugin://plugin.video.mes.demandes/', 'media': 'files'}).get('files', [])), 'entrées')
        except Exception as e: log('GetDirectory mes.demandes ERREUR', e)
        log('nouvelles erreurs kodi.log :'); print(ssh(f"tail -n +{debut_log} /storage/.kodi/temp/kodi.log | grep -a -i ' error \\| exception\\|Misplaced' | grep -v 'non-fanart\\|fanart images' | cut -c1-300 | head -30"))
        log('crashlogs avant/après :', crash0, ssh('ls /storage/.kodi/temp | grep -c crashlog').strip())
        log('FIN OK')
    finally:
        try: os.remove(V); log('verrou levé')
        except OSError: pass
if __name__ == '__main__':
    if '--attendre-seulement' in sys.argv: print(attendre()); sys.exit(0)
    sys.exit(main() or 0)
