#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Déploiement du design v3 (22/12/2026) sur la box AM6B+ : patchs à marqueurs V3-* d'Arctic Fuse 3, script des boutons de la bannière, rangées de l'accueil.
ÉCRIT SUR LA BOX : à lancer par l'agent qui en a le droit. Modèle : scripts/kodi-design.py (mêmes gardes : CoreELEC, aucune lecture, IdleTime 120 s, KODI-VERROU, écran au repos avant ReloadSkin).

  --simuler [--skin DOSSIER]  AUCUNE écriture sur la box : copie le 1080i de la box en lecture (ou prend DOSSIER), joue tous les patchs deux fois, puis le retour, et contrôle
                              XML bien formé, idempotence, retour octet pour octet, includes référencés qui existent. Code 0 = tout est bon.
  --verifier                  lecture seule : état « present / absent / partiel » de chaque étape sur la box
  --appliquer [ETAPE ...]     ETAPES : scripts fond ligne spotlight fiche osd  (défaut : ces 6) ; en option : zoom, veille, osdalign (alignement des boutons de l'OSD) ; accueil (rangées, voir plus bas)
  --retour [ETAPE ...]        mêmes étapes, ordre inverse ; défaut : tout ce qui est posé
Chaque pose : copies d'avant dans sauvegardes/design-v3/<TS>/ (station) et /storage/backup-claude-<TS>-design-v3/ (box) ; patchs joués sur des copies locales (/dev/shm) puis renvoyés
(cat > fichier.nouveau && mv) ; ReloadSkin seulement quand l'écran est au repos (kodi-ecran-repos.py) ; ensuite contrôle automatique : kodi.log (nouvelles lignes ERROR de skin / include /
« Misplaced [ ») et capture non noire ; SI UN DÉFAUT EST VU : retour automatique des fichiers de CETTE pose et nouveau ReloadSkin (message clair, code 1).
« accueil » : dépose accueil/skinvariables-shortcut-homewidgets.json (ordre et formats des rangées) dans les nodes du profil home, puis buildtemplate et ReloadSkin ; retour = homewidgets-avant-v3.json.
Jamais de CEC, de redémarrage de Kodi, de changement de profil, de VideoLibrary.Clean."""
import glob, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, time

P = '/srv/media-stack'; HERE = os.path.dirname(os.path.abspath(__file__))
SK = '/storage/.kodi/addons/skin.arctic.fuse.3/1080i'
NODES = '/storage/.kodi/userdata/profiles/home/addon_data/script.skinvariables/nodes/skin.arctic.fuse.3'
JSON_HW = 'skinvariables-shortcut-homewidgets.json'
SCRIPTS_BOX = '/storage/.kodi/userdata/scripts-v3'
KLOG = '/storage/.kodi/temp/kodi.log'
RSSH = P + '/outils/box/kodi-rssh.sh'; RPC = P + '/outils/box/kodi-rpc.py'; VERROU = P + '/KODI-VERROU'
SAUV = P + '/sauvegardes/design-v3'
PATCHS = [('fond', 'patch-v3-fond.py'), ('ligne', 'patch-v3-ligne-info.py'), ('spotlight', 'patch-v3-spotlight.py'), ('fiche', 'patch-v3-fiche.py'),
          ('osd', 'patch-v3-osd.py'), ('osdalign', 'patch-v3-osdalign.py'), ('veille', 'patch-v3-veille.py'), ('zoom', 'patch-v3-zoom-focus.py')]
DEFAUT = ['scripts', 'fond', 'ligne', 'spotlight', 'fiche', 'osd']
TOUTES = ['scripts'] + [n for n, _ in PATCHS] + ['accueil']
MOTIFS_ERREUR = re.compile(r'ERROR.*(Skin|skin|CGUI|GUIInclude|include|Include|texture|Texture|Control|control)|Misplaced \[|Error loading|Unable to load skin|Failed to load skin')


def ssh(cmd, entree=None, delai=90): return subprocess.run([RSSH, cmd], input=entree, capture_output=True, timeout=delai)
def rpc(m, p='{}'): return json.loads(subprocess.run(['python3', '-I', RPC, m, p], capture_output=True, text=True, timeout=25).stdout)


def charger(nom):
    spec = importlib.util.spec_from_file_location('p_' + nom, os.path.join(HERE, nom)); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def fichiers_de(nom_patch): return list(charger(nom_patch).FICHIERS)


def lancer_patch(nom_patch, sens, dossier):
    r = subprocess.run(['python3', '-I', os.path.join(HERE, nom_patch), sens, dossier], capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


# ----------------------------------------------------------------------------------------------------------------------------- simulation locale
def controle_includes(dossier):
    """Chaque <include content="X"> / <include>X</include> dont X est un nom littéral doit être défini quelque part dans le dossier."""
    noms, refs = set(), {}
    for f in glob.glob(dossier + '/*.xml'):
        t = open(f, encoding='utf-8', errors='replace').read()
        noms |= set(re.findall(r'<include name="([^"]+)"', t))
        for r in re.findall(r'<include content="([^"$]+)"', t) + re.findall(r'<include(?: condition="[^"]*")?>([^<$]+)</include>', t): refs.setdefault(r.strip(), os.path.basename(f))
    return sorted(r for r in refs if r not in noms and not r.startswith('skinvariables') and not r.startswith('Info_Line_Caption_Div'))


def simuler(source):
    tmp = tempfile.mkdtemp(prefix='dv3-sim-', dir='/dev/shm'); ok = True
    try:
        d = tmp + '/1080i'
        if source: shutil.copytree(source, d)
        else:
            os.makedirs(d)
            lst = set(sum((fichiers_de(p) for _, p in PATCHS), []))
            for f in sorted(lst):
                o = ssh('cat %s/%s' % (SK, f)).stdout
                if not o: sys.exit('lecture impossible de %s sur la box (box éteinte ?) : utiliser --skin DOSSIER' % f)
                open(d + '/' + f, 'wb').write(o)
            # contrôle d'includes : il faut tout le dossier ; on le prend en lecture (tar) si on peut
            tar = ssh('cd %s && tar cf - . 2>/dev/null' % SK, delai=180).stdout
            if tar: subprocess.run(['tar', 'xf', '-', '-C', d], input=tar)
        avant = {f: open(os.path.join(d, f), 'rb').read() for f in set(sum((fichiers_de(p) for _, p in PATCHS), []))}
        manques0 = controle_includes(d)
        for n, p in PATCHS:
            rc, s = lancer_patch(p, 'appliquer', d); print('%-10s appliquer : %s' % (n, s)); ok &= rc == 0
        un = {f: open(os.path.join(d, f), 'rb').read() for f in avant}
        for n, p in PATCHS:
            rc, s = lancer_patch(p, 'appliquer', d); ok &= rc == 0
        deux = {f: open(os.path.join(d, f), 'rb').read() for f in avant}
        print('appliquer deux fois = une fois :', 'OUI' if un == deux else 'NON'); ok &= un == deux
        for n, p in PATCHS:
            rc, s = lancer_patch(p, 'verifier', d); print('%-10s verifier  : %s' % (n, s)); ok &= (rc == 0)
        manques1 = controle_includes(d)
        nouveaux = [m for m in manques1 if m not in manques0]
        print('includes référencés mais non définis (nouveaux) :', nouveaux or 'aucun'); ok &= not nouveaux
        for n, p in reversed(PATCHS):
            rc, s = lancer_patch(p, 'retour', d); ok &= rc == 0
        retour = {f: open(os.path.join(d, f), 'rb').read() for f in avant}
        diff = [f for f in avant if retour[f] != avant[f]]
        print('retour = octet pour octet :', 'OUI' if not diff else 'NON : ' + ', '.join(diff)); ok &= not diff
        try: json.load(open(HERE + '/accueil/' + JSON_HW)); print('JSON des rangées : valide')
        except Exception as e: print('JSON des rangées INVALIDE :', e); ok = False
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print('RESULTAT :', 'OK' if ok else 'ECHEC'); return 0 if ok else 1


# ----------------------------------------------------------------------------------------------------------------------------- garde (écriture)
def libre():
    assert b'CoreELEC' in ssh('grep -i coreelec /etc/os-release').stdout, 'pas CoreELEC'
    assert rpc('Player.GetActivePlayers')['result'] == [], 'lecture en cours'
    r = rpc('XBMC.GetInfoBooleans', json.dumps({'booleans': ['System.IdleTime(120)']}))['result']
    assert r['System.IdleTime(120)'], 'entrée récente (inactif moins de 120 s)'


def attendre_libre(max_s=900):
    t = time.time()
    while time.time() - t < max_s:
        try: libre(); return
        except AssertionError: time.sleep(10)
    sys.exit('box jamais libre : rien n\'est écrit')


def deposer(chemin, data):
    r = ssh('cat > %s.nouveau && mv %s.nouveau %s' % (chemin, chemin, chemin), data); assert r.returncode == 0, 'dépôt de %s impossible' % chemin


def recharger_si_repos():
    for _ in range(60):
        if subprocess.run(['python3', '-I', P + '/scripts/kodi-ecran-repos.py']).returncode == 0:
            libre(); taille = int((ssh('wc -c < %s' % KLOG).stdout or b'0').strip() or 0)
            print('ReloadSkin :', ssh('kodi-send --action="ReloadSkin()"').returncode); time.sleep(12)
            return taille
        time.sleep(10); libre()
    return None


def controle_apres(taille_avant):
    nouveau = ssh('tail -c +%d %s' % (taille_avant + 1, KLOG)).stdout.decode('utf-8', 'replace')
    bad = [l for l in nouveau.splitlines() if MOTIFS_ERREUR.search(l)]
    cap = subprocess.run([P + '/scripts/kodi-capture-fb.sh', '--capturer', 'design-v3-controle'], capture_output=True, text=True)
    noir = cap.returncode == 4      # code 4 = capture noire (scripts/kodi-capture-fb.sh)
    return bad, noir, (cap.stdout.strip().splitlines() or [''])[-1]


# ----------------------------------------------------------------------------------------------------------------------------- pose / retour
def poser(etapes, sens):
    ts = time.strftime('%Y%m%d-%H%M%S'); tmp = tempfile.mkdtemp(prefix='dv3-', dir='/dev/shm'); d = '%s/%s-%s' % (SAUV, ts, sens); os.makedirs(d)
    attendre_libre()
    try: fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, ('design-v3 pid %d\n' % os.getpid()).encode()); os.close(fd)
    except FileExistsError: sys.exit('KODI-VERROU présent : rien n\'est écrit')
    try:
        libre()
        patchs = [(n, p) for n, p in PATCHS if n in etapes]
        if sens == 'retour': patchs.reverse()
        fichiers = sorted(set(sum((fichiers_de(p) for _, p in patchs), [])))
        avant = {}
        for f in fichiers:
            avant[f] = ssh('cat %s/%s' % (SK, f)).stdout
            assert avant[f], 'lecture de %s impossible' % f
            open(d + '/' + f, 'wb').write(avant[f]); open(tmp + '/' + f, 'wb').write(avant[f])
        if fichiers: ssh('b=/storage/backup-claude-%s-design-v3-%s; mkdir -p $b && cd %s && cp -p %s $b/' % (ts, sens, SK, ' '.join(fichiers)))
        if sens == 'appliquer' and 'scripts' in etapes:
            for s in glob.glob(HERE + '/scripts-box/*.py'):
                ssh('mkdir -p %s' % SCRIPTS_BOX); deposer('%s/%s' % (SCRIPTS_BOX, os.path.basename(s)), open(s, 'rb').read()); print('script déposé :', os.path.basename(s))
        if sens == 'retour' and 'scripts' in etapes: ssh('rm -f %s/spotlight-actions.py; rmdir %s 2>/dev/null' % (SCRIPTS_BOX, SCRIPTS_BOX))
        for n, p in patchs:
            rc, s = lancer_patch(p, sens, tmp); print('%-10s %s : %s' % (n, sens, s)); assert rc == 0, 'patch %s refusé : rien n\'est déposé' % n
        changes = [f for f in fichiers if open(tmp + '/' + f, 'rb').read() != avant[f]]
        ok_json = False
        if 'accueil' in etapes:
            old = ssh('cat %s/%s' % (NODES, JSON_HW)).stdout; open(d + '/' + JSON_HW, 'wb').write(old)
            ssh('b=/storage/backup-claude-%s-design-v3-%s; mkdir -p $b && cp -p %s/%s $b/' % (ts, sens, NODES, JSON_HW))
            src = HERE + '/accueil/' + (JSON_HW if sens == 'appliquer' else 'homewidgets-avant-v3.json'); json.load(open(src))
            libre(); deposer('%s/%s' % (NODES, JSON_HW), open(src, 'rb').read()); ok_json = True; print('rangées déposées :', os.path.basename(src))
        for f in changes: libre(); deposer('%s/%s' % (SK, f), open(tmp + '/' + f, 'rb').read()); print('déposé', f)
        if not changes and not ok_json: print('rien à recharger'); return 0
        taille = recharger_si_repos() if not ok_json else None
        if ok_json:
            for _ in range(60):
                if subprocess.run(['python3', '-I', P + '/scripts/kodi-ecran-repos.py']).returncode == 0:
                    libre(); taille = int((ssh('wc -c < %s' % KLOG).stdout or b'0').strip() or 0)
                    print('buildtemplate :', ssh('kodi-send --action="RunScript(script.skinvariables,action=buildtemplate,force=True)"').returncode); time.sleep(30); libre()
                    print('ReloadSkin :', ssh('kodi-send --action="ReloadSkin()"').returncode); time.sleep(12); break
                time.sleep(10); libre()
            else: taille = None
        if taille is None: print('écran jamais au repos : fichiers écrits, rechargement NON lancé (à refaire quand l\'écran est au repos : kodi-send ReloadSkin())'); return 0
        bad, noir, cap = controle_apres(taille); print('contrôle : lignes d\'erreur de skin :', len(bad), '; capture noire :', noir, '; ', cap)
        if (bad or noir) and sens == 'appliquer':
            print('DÉFAUT DÉTECTÉ : retour automatique de cette pose'); [print('  ', l[:200]) for l in bad[:8]]
            for f in changes: libre(); deposer('%s/%s' % (SK, f), avant[f])
            if ok_json: deposer('%s/%s' % (NODES, JSON_HW), open(d + '/' + JSON_HW, 'rb').read())
            time.sleep(2); print('ReloadSkin :', ssh('kodi-send --action="ReloadSkin()"').returncode); return 1
        return 0
    finally:
        try: os.remove(VERROU)
        except OSError: pass
        shutil.rmtree(tmp, ignore_errors=True)


def verifier():
    tmp = tempfile.mkdtemp(prefix='dv3-v-', dir='/dev/shm'); code = 0
    try:
        for n, p in PATCHS:
            for f in fichiers_de(p):
                o = ssh('cat %s/%s' % (SK, f)).stdout
                if o: open(tmp + '/' + f, 'wb').write(o)
            rc, s = lancer_patch(p, 'verifier', tmp); print('%-10s %s' % (n, s))
        print('scripts   ', 'present' if ssh('test -f %s/spotlight-actions.py && echo oui' % SCRIPTS_BOX).stdout.strip() == b'oui' else 'absent')
        a = ssh('cat %s/%s' % (NODES, JSON_HW)).stdout
        print('accueil   ', 'present' if a and json.loads(a) == json.load(open(HERE + '/accueil/' + JSON_HW)) else 'absent')
    finally: shutil.rmtree(tmp, ignore_errors=True)
    return code


if __name__ == '__main__':
    a = sys.argv[1:]; mode = a[0] if a else '--simuler'
    if mode == '--simuler': sys.exit(simuler(a[a.index('--skin') + 1] if '--skin' in a else None))
    if mode == '--verifier': sys.exit(verifier())
    if mode in ('--appliquer', '--retour'):
        et = a[1:] or (DEFAUT if mode == '--appliquer' else [e for e in TOUTES if e != 'accueil'])
        mauvais = [e for e in et if e not in TOUTES]
        if mauvais: sys.exit('étape inconnue : %s (valides : %s)' % (', '.join(mauvais), ' '.join(TOUTES)))
        sys.exit(poser(et, mode[2:]))
    sys.exit('usage : --simuler [--skin DOSSIER] | --verifier | --appliquer [ETAPE ...] | --retour [ETAPE ...]')
