#!/usr/bin/env python3
"""kodi-design.py --simuler | --appliquer | --retour | --capturer NOM : lot design du 20/12/2026 (patchs à marqueurs DESIGN-FR du skin Arctic Fuse 3).
Lot 1 : « Sortie » (au lieu de « CRÉÉ ») et classification française (« Tous publics », « -12 »…).
GARDE (chaque écriture / navigation) : CoreELEC, aucune lecture, System.IdleTime(120) ; après une action de ce script, un temps d'inactivité plus court n'est
accepté que s'il couvre au moins le temps écoulé depuis cette action (preuve qu'aucune autre entrée n'est survenue). KODI-VERROU pris puis rendu ;
kodi-ecran-repos.py avant ReloadSkin. Copies : sauvegardes/design-20261220/<TS>/ (station) et /storage/backup-claude-<TS>-design/ (box).
Retour : --retour (rend les fichiers d'origine, ReloadSkin). Jamais Clean, jamais de changement de profil, aucun redémarrage de Kodi."""
import os, sys, subprocess, time, json, shutil, glob
P = '/srv/media-stack'; SK = '/storage/.kodi/addons/skin.arctic.fuse.3/1080i'
RSSH = P + '/outils/box/kodi-rssh.sh'; RPC = P + '/outils/box/kodi-rpc.py'; VERROU = P + '/KODI-VERROU'
KIT = P + '/plan/am6b/kit/af3-patchs'; SAUV = P + '/sauvegardes/design-20261220'
PATCHS = [('patch-sortie.py', 'Includes_InfoLine.xml'), ('patch-classification.py', 'Includes_Maps_MPAA.xml')]
PROV = P + '/plan/am6b/kit/skin-provenance/patch-provenance.py'   # lot 2 : bandeau de provenance de la fiche élargi (2 fichiers)
PROV_F = ('Includes_Layouts.xml', 'DialogVideoInfo.xml')
FDER = '/dev/shm/kodi-design-derniere'      # horodatage de la dernière action de ce script, conservé entre deux appels
try: DERNIERE = [float(open(FDER).read())]
except (OSError, ValueError): DERNIERE = [0.0]
def ssh(cmd, entree=None): return subprocess.run([RSSH, cmd], input=entree, capture_output=True, timeout=90)
def rpc(m, p='{}'): return json.loads(subprocess.run(['python3', '-I', RPC, m, p], capture_output=True, text=True, timeout=20).stdout)
def action():
    DERNIERE[0] = time.time()
    try: open(FDER, 'w').write(repr(DERNIERE[0]))
    except OSError: pass
def libre(demo=False):
    """Lève AssertionError si la box n'est pas libre (lecture, ou entrée d'un tiers)."""
    assert b'CoreELEC' in ssh('grep -i coreelec /etc/os-release').stdout, 'pas CoreELEC'
    pl = rpc('Player.GetActivePlayers')['result']
    if demo and pl:      # seule exception : la démonstration lancée par ce script (clip maison, jamais un titre de jmorin)
        f = rpc('Player.GetItem', '{"playerid":%d,"properties":["file"]}' % pl[0]['playerid'])['result']['item'].get('file', '')
        assert f.startswith('/storage/seance-clips/'), 'lecture étrangère : ' + f
    else: assert pl == [], 'lecture en cours'
    n = 120 if not DERNIERE[0] else min(120, int(time.time() - DERNIERE[0]) - 3)   # après ma dernière action : au moins le temps écoulé
    if n > 0:
        r = rpc('XBMC.GetInfoBooleans', json.dumps({"booleans": ["System.IdleTime(%d)" % n]}))['result']
        assert r['System.IdleTime(%d)' % n], 'entrée récente (inactif moins de %d s)' % n
def attendre_libre(max_s=900):
    t = time.time()
    while time.time() - t < max_s:
        try: libre(); return
        except AssertionError as e: time.sleep(10)
    sys.exit('box jamais libre : rien n\'est écrit')
mode = sys.argv[1] if len(sys.argv) > 1 else '--simuler'
ts = time.strftime('%Y%m%d-%H%M%S'); import tempfile; TMP = tempfile.mkdtemp(prefix='design-%s-' % ts, dir='/dev/shm')
import atexit; atexit.register(shutil.rmtree, TMP, True)
def recuperer(): return {f: ssh('cat %s/%s' % (SK, f)).stdout for _, f in PATCHS}
def deposer(f, data): ssh('cat > %s/%s.nouveau && mv %s/%s.nouveau %s/%s' % (SK, f, SK, f, SK, f), data); action()
if mode == '--simuler':
    for sc, f in PATCHS:
        open(TMP + '/' + f, 'wb').write(ssh('cat %s/%s' % (SK, f)).stdout)
        print(sc, subprocess.run(['python3', '-I', KIT + '/' + sc, 'appliquer', TMP + '/' + f], capture_output=True, text=True).stdout.strip())
    shutil.rmtree(TMP); sys.exit(0)
if mode == '--capturer':
    libre()
    if len(sys.argv) > 3 and sys.argv[3] == 'accueil': rpc('GUI.ActivateWindow', '{"window":"home"}'); action(); time.sleep(6); libre()
    print(subprocess.run([P + '/scripts/kodi-capture-fb.sh', '--capturer', sys.argv[2]], capture_output=True, text=True).stdout.strip().splitlines()[-1]); sys.exit(0)
if mode == '--demo':
    # démonstration gardée : clip maison DV + Atmos ; captures OSD, Infos techniques ; arrêt et retour à l'accueil
    CLIP = '/storage/seance-clips/intro-dv-atmos.mkv'; D = P + '/plan/am6b/captures/design-20261220/'
    def cap(nom):
        libre(demo=True); subprocess.run([P + '/scripts/kodi-capture-fb.sh', '--capturer', 'd-' + nom], capture_output=True)
        shutil.move(P + '/plan/am6b/captures/revue-%s/d-%s.png' % (time.strftime('%Y%m%d'), nom), D + nom + '.png'); print('capturé', nom)
    libre(); print(rpc('Player.Open', json.dumps({'item': {'file': CLIP}}))); action(); time.sleep(14)
    try:
        libre(demo=True)
        print(ssh('echo dv_video_on=$(cat /sys/class/amdolby_vision/dv_video_on 2>&1); cat /sys/class/display/mode; cat /sys/class/amhdmitx/amhdmitx0/hdmi_hdr_status 2>&1').stdout.decode().strip())
        cap('demo-lecture')
        rpc('Input.ShowOSD'); action(); time.sleep(3); cap('demo-osd')
        libre(demo=True); rpc('Addons.ExecuteAddon', '{"addonid":"script.infos.techniques"}'); action(); time.sleep(5); cap('demo-infos-techniques')
        libre(demo=True); rpc('Input.Back'); action(); time.sleep(1)
    finally:
        try:
            pl = rpc('Player.GetActivePlayers')['result']
            if pl and rpc('Player.GetItem', '{"playerid":%d,"properties":["file"]}' % pl[0]['playerid'])['result']['item'].get('file', '').startswith('/storage/seance-clips/'):
                rpc('Player.Stop', '{"playerid":%d}' % pl[0]['playerid']); time.sleep(4); rpc('GUI.ActivateWindow', '{"window":"home"}'); action()
        except Exception: pass
    sys.exit(0)
if mode == '--nav':
    # --nav NOM [METHODE=JSON ...] : navigation GARDÉE (liste blanche, jamais Input.Select ni lecture), puis capture dans design-20261220/NOM.png
    OK = ('Input.ShowOSD', 'GUI.ActivateWindow', 'Input.Down', 'Input.Up', 'Input.Left', 'Input.Right', 'Input.Back', 'Input.Home', 'Input.Info', 'Input.ContextMenu')
    for a in sys.argv[3:]:
        m, _, j = a.partition('='); assert m in OK, 'méthode refusée : ' + m
        libre(); r = rpc(m, j or '{}'); action(); time.sleep(float(os.environ.get('NAV_PAUSE', '1.5')))
    time.sleep(3); libre()
    nom = sys.argv[2]; t = subprocess.run([P + '/scripts/kodi-capture-fb.sh', '--capturer', 'nav-' + nom], capture_output=True, text=True).stdout.strip().splitlines()[-1]
    os.makedirs(P + '/plan/am6b/captures/design-20261220', exist_ok=True)
    shutil.move(P + '/plan/am6b/captures/revue-%s/nav-%s.png' % (time.strftime('%Y%m%d'), nom), P + '/plan/am6b/captures/design-20261220/%s.png' % nom); print('capturé', nom); sys.exit(0)
ACCENTS = {'laiton': 'ffd4a54a', 'ambre': 'ffe8a33d', 'bleu': 'ff4da3ff', 'defaut': None}
if mode == '--accent':
    # --accent ambre|bleu|defaut : couleur de focus du skin (Skin.SetString(focuscolor.name,…) ; « defaut » = Skin.Reset, état d'origine : vide). Gardé.
    nom = sys.argv[2]; assert nom in ACCENTS, 'accent inconnu'
    libre()
    act = 'Skin.Reset(focuscolor.name)' if ACCENTS[nom] is None else 'Skin.SetString(focuscolor.name,%s)' % ACCENTS[nom]
    pg = 'Skin.Reset(watchedprogresscolor.name)' if ACCENTS[nom] is None else 'Skin.SetString(watchedprogresscolor.name,%s)' % ACCENTS[nom]
    print(ssh('kodi-send --action="%s"; kodi-send --action="%s"' % (act, pg)).returncode); action(); sys.exit(0)
TYPO = P + '/plan/am6b/kit/af3-patchs/patch-typo.py'; TYPO_F = ('Includes_Font.xml', 'Includes_Info.xml')
PAST = P + '/plan/am6b/kit/af3-patchs/patch-pastille.py'
if mode in ('--provenance', '--typo', '--typo-retour', '--pastille', '--pastille-retour'):
    SC, FL, TAG = {'--provenance': (PROV, PROV_F, 'prov'), '--pastille': (PAST, PROV_F, 'pastille'), '--pastille-retour': (PAST, PROV_F, 'pastille-r')}.get(mode, (TYPO, TYPO_F, 'typo'))
    SENS = 'retour' if mode.endswith('-retour') else 'appliquer'
    # lot 2 : bandeau de provenance de la fiche élargi et centré. Copies : SAUV/<TS>-prov/ ; --retour les remet (octet pour octet).
    attendre_libre()
    try: fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, ('design-prov pid %d\n' % os.getpid()).encode()); os.close(fd)
    except FileExistsError: sys.exit('KODI-VERROU présent : rien n\'est écrit')
    try:
        libre(); d = '%s/%s-%s' % (SAUV, ts, TAG); os.makedirs(d)
        loc = {f: TMP + '/' + f for f in FL}
        for f in FL:
            o = ssh('cat %s/%s' % (SK, f)).stdout; open(d + '/' + f, 'wb').write(o); open(loc[f], 'wb').write(o)
        ssh('b=/storage/backup-claude-%s-design-%s; mkdir -p $b && cp %s/%s %s/%s $b/' % (ts, TAG, SK, FL[0], SK, FL[1]))
        r = subprocess.run(['python3', '-I', SC, SENS, loc[FL[0]], loc[FL[1]]], capture_output=True, text=True); assert r.returncode == 0, r.stdout + r.stderr; print(r.stdout.strip())
        for f in FL: libre(); deposer(f, open(loc[f], 'rb').read())
        for _ in range(60):
            if subprocess.run(['python3', '-I', P + '/scripts/kodi-ecran-repos.py']).returncode == 0:
                libre(); print('ReloadSkin :', ssh('kodi-send --action="ReloadSkin()"').returncode); action(); break
            time.sleep(10); libre()
    finally:
        try: os.remove(VERROU)
        except OSError: pass
    sys.exit(0)
if mode in ('--lot3', '--lot3-retour'):
    # lot 3 (20/12) : rangées « Collection du jour » (accueil) et « Collections » (hub films) en paysage (widget_style Landscape) via les JSON du kit v2-accueil,
    # + libellé de provenance sans « · » orphelin (séries). Copies : SAUV/<TS>-lot3/ (4 fichiers d'avant) ; --lot3-retour rend la PREMIÈRE copie. buildtemplate puis ReloadSkin, écran au repos seulement.
    NODES = '/storage/.kodi/userdata/profiles/home/addon_data/script.skinvariables/nodes/skin.arctic.fuse.3'
    JS = ('skinvariables-shortcut-homewidgets.json', 'skinvariables-shortcut-1101widgets.json'); KV2 = P + '/plan/am6b/kit/v2-accueil/'
    for j in JS: json.load(open(KV2 + j))                                  # JSON valides avant toute écriture
    attendre_libre()
    try: fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, ('design-lot3 pid %d\n' % os.getpid()).encode()); os.close(fd)
    except FileExistsError: sys.exit('KODI-VERROU présent : rien n\'est écrit')
    try:
        libre(); avant = {}
        if mode == '--lot3':
            d = '%s/%s-lot3' % (SAUV, ts); os.makedirs(d)
            for f in PROV_F: avant[f] = ssh('cat %s/%s' % (SK, f)).stdout
            for j in JS: avant[j] = ssh('cat %s/%s' % (NODES, j)).stdout
            for f, o in avant.items(): open(d + '/' + f, 'wb').write(o)
            ssh('b=/storage/backup-claude-%s-design-lot3; mkdir -p $b && cp %s/%s %s/%s %s/%s %s/%s $b/' % (ts, SK, PROV_F[0], SK, PROV_F[1], NODES, JS[0], NODES, JS[1]))
            loc = {f: TMP + '/' + f for f in PROV_F}
            for f in PROV_F: open(loc[f], 'wb').write(avant[f])
            for sc, sens in ((PAST, 'retour'), (PROV, 'retour'), (PROV, 'appliquer'), (PAST, 'appliquer')):    # la pastille s'appuie sur la provenance : retrait puis repose dans l'ordre
                r = subprocess.run(['python3', '-I', sc, sens, loc[PROV_F[0]], loc[PROV_F[1]]], capture_output=True, text=True); assert r.returncode == 0, r.stdout + r.stderr
            for f in PROV_F:
                if open(loc[f], 'rb').read() != avant[f]: libre(); deposer(f, open(loc[f], 'rb').read()); print('déposé', f)
            for j in JS: libre(); deposer_nodes = ssh('cat > %s/%s.claude-new && mv %s/%s.claude-new %s/%s' % (NODES, j, NODES, j, NODES, j), open(KV2 + j, 'rb').read()); action(); print('déposé', j)
        else:
            dp = sorted(glob.glob(SAUV + '/*-lot3'))[0]
            for f in PROV_F: libre(); deposer(f, open(dp + '/' + f, 'rb').read())
            for j in JS: libre(); ssh('cat > %s/%s.claude-new && mv %s/%s.claude-new %s/%s' % (NODES, j, NODES, j, NODES, j), open(dp + '/' + j, 'rb').read()); action()
        for _ in range(60):
            if subprocess.run(['python3', '-I', P + '/scripts/kodi-ecran-repos.py']).returncode == 0:
                libre(); t0 = time.time()
                print('buildtemplate :', ssh('kodi-send --action="RunScript(script.skinvariables,action=buildtemplate,force=True)"').returncode); action(); time.sleep(30); libre()
                print('ReloadSkin :', ssh('kodi-send --action="ReloadSkin()"').returncode, 'après %d s' % (time.time() - t0)); action(); break
            time.sleep(10); libre()
        else: print('écran jamais au repos : fichiers écrits, buildtemplate et ReloadSkin NON lancés (à refaire quand l\'écran est au repos)')
    finally:
        try: os.remove(VERROU)
        except OSError: pass
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(0)
if mode not in ('--appliquer', '--retour'): sys.exit('usage : --simuler | --appliquer | --retour | --capturer NOM | --lot3 | --lot3-retour')
attendre_libre()
try: fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, ('design pid %d\n' % os.getpid()).encode()); os.close(fd)
except FileExistsError: sys.exit('KODI-VERROU présent : rien n\'est écrit')
try:
    libre()
    orig = recuperer()
    if mode == '--retour':
        ssh('kodi-send --action="Skin.Reset(focuscolor.name)"; kodi-send --action="Skin.Reset(watchedprogresscolor.name)"')
        for dp in sorted(glob.glob(SAUV + '/*-prov'))[:1]:       # la PREMIÈRE copie = état d'avant le lot 2
            for f in PROV_F: deposer(f, open(dp + '/' + f, 'rb').read())
        for dp in sorted(glob.glob(SAUV + '/*-typo'))[:1]:
            for f in TYPO_F: deposer(f, open(dp + '/' + f, 'rb').read())
    if mode == '--appliquer':
        os.makedirs('%s/%s' % (SAUV, ts)); [open('%s/%s/%s' % (SAUV, ts, f), 'wb').write(d) for f, d in orig.items()]
        ssh('d=/storage/backup-claude-%s-design; mkdir -p $d && cp %s/Includes_InfoLine.xml %s/Includes_Maps_MPAA.xml $d/' % (ts, SK, SK))
    for sc, f in PATCHS:
        loc = TMP + '/' + f; open(loc, 'wb').write(orig[f])
        r = subprocess.run(['python3', '-I', KIT + '/' + sc, 'appliquer' if mode == '--appliquer' else 'retour', loc], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        libre(); deposer(f, open(loc, 'rb').read())
        print(sc, r.stdout.strip())
    for _ in range(60):                       # attend (verrou conservé) un écran au repos : économiseur actif ou 10 min sans appui
        if subprocess.run(['python3', '-I', P + '/scripts/kodi-ecran-repos.py']).returncode == 0:
            libre(); print('ReloadSkin :', ssh('kodi-send --action="ReloadSkin()"').returncode); action(); break
        time.sleep(10); libre()
    else: print('écran jamais au repos : effet au prochain rechargement du skin')
finally:
    try: os.remove(VERROU)
    except OSError: pass
    shutil.rmtree(TMP, ignore_errors=True)
