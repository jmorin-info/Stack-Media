#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""design-tv-20261222.py : phase 2 du design TV « Kodi à l'image de la PWA » (plan/design-tv-20261222/DIRECTION.md), par LOTS réversibles séparément.
Appelé par scripts/design-tv-20261222.sh (même usage). Kit : plan/am6b/kit/design-tv/ (patchs DTV-*, rangées et menus en JSON avant / après).

  --simuler [LOT ...]     AUCUNE écriture sur la box : copie en lecture du 1080i et des nœuds SkinVariables, joue chaque patch deux fois puis le retour
                          (idempotence, XML bien formé, retour octet pour octet, includes référencés qui existent), contrôle les JSON du kit
                          (avant = état actuel de la box, après valide) et affiche les réglages qui changeraient. Code 0 = tout est bon.
  --verifier              lecture seule : état posé / absent / partiel de chaque lot.
  --appliquer LOT         pose UN lot (voir LOTS) ; --retour LOT|tout : le retire (tout = ordre inverse de pose).
  --mesurer ETIQUETTE     lecture seule : temps de chargement (Files.GetDirectory) de chaque rangée de l'accueil tel qu'il est sur la box ;
                          résultat ajouté à plan/design-tv-20261222/reel/mesures-accueil.json.
  --capturer NOM ECRAN    navigation gardée (liste blanche) puis capture kodi-capture-fb.sh dans plan/design-tv-20261222/reel/NOM.png, retour à l'accueil.
                          ECRAN : accueil, accueil-rangees, hub-films, hub-series, demandes, maliste, fiche-film (Tears of Steel), osd-film (lecture de
                          Tears of Steel, mise en pause, arrêt), menu-choix (fenêtre de choix « Lire » de Tears of Steel).

GARDES (toute écriture) : TV ALLUMÉE (hpd_state = 1 : un lot dont on ne peut pas voir le résultat n'est pas posé), CoreELEC, aucune lecture (pause comprise),
System.IdleTime(120), pas de KODI-VERROU tenu par un autre (attente), dmesg (soft lockup, vfree(), Internal error) à 0 avant et après.
Chaque lot : KODI-VERROU « design-tv-20261222 LOT » pris puis rendu ; copies /storage/backup-claude-<TS>-design-tv-<LOT>/ (box) et
/var/lib/autre-service/sauvegardes/design-tv-20261222/<TS>-<LOT>-<sens>/ (station) ; patchs joués sur des copies puis renvoyés (cat > .nouveau && mv) ;
rechargement seulement écran au repos (kodi-ecran-repos.py), media-ecran-noir.timer suspendu pendant le seul rechargement puis réactivé ;
contrôle : nouvelles lignes d'erreur de skin dans kodi.log, capture non noire, dmesg ; UN DÉFAUT = retour automatique du lot (code 1).
Jamais : CEC, VideoLibrary.Clean, changement de profil, redémarrage de Kodi, advancedsettings.xml, /flash, `paste`."""
import glob, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.parse

P = '/srv/media-stack'
KIT = P + '/plan/am6b/kit/design-tv'; KPATCH = KIT + '/patchs'; KJSON = KIT + '/json'
V3 = P + '/plan/am6b/kit/design-v3'
REEL = P + '/plan/design-tv-20261222/reel'
SAUV = '/var/lib/autre-service/sauvegardes/design-tv-20261222'
POSES = P + '/plan/am6b/kit/af3-patchs/design-tv-poses.txt'     # lu par scripts/af3-patchs.sh (patchs à rejouer après une mise à jour du skin)
SK = '/storage/.kodi/addons/skin.arctic.fuse.3/1080i'
NODES = '/storage/.kodi/userdata/profiles/home/addon_data/script.skinvariables/nodes/skin.arctic.fuse.3'
KLOG = '/storage/.kodi/temp/kodi.log'
RSSH = P + '/outils/box/kodi-rssh.sh'; VERROU = P + '/KODI-VERROU'
TIMER = 'media-ecran-noir.timer'
MOTIFS_ERREUR = re.compile(r'ERROR.*(Skin|skin|CGUI|GUIInclude|include|Include|texture|Texture|Control|control)|Misplaced \[|Error loading|Unable to load skin|Failed to load skin')

# --------------------------------------------------------------------------------------------------------------------------- les lots
# patchs : (nom, script, [fichiers du 1080i]) ; json : noms courts des nœuds SkinVariables ; reglages : (type, nom, valeur) type b = booléen, s = texte
LOTS = {
    'reglages': dict(titre='réglages : logo du studio, une seule note (IMDb), logos audio et étoiles retirés (G1, G2, G3)',
                     reglages=[('b', 'Footer.DisableStudio', True), ('b', 'InfoTags.EnableAudioCodec', False), ('b', 'InfoTags.EnableAudioChannels', False),
                               ('b', 'InfoLine.movie.DisableStars', True), ('b', 'InfoLine.tvshow.DisableStars', True),
                               ('b', 'InfoLine.season.DisableStars', True), ('b', 'InfoLine.episode.DisableStars', True), ('b', 'Ratings.EnableColor', False)],
                     json=['ratingsmovies', 'ratingstvshows'], patchs=[]),
    'accueil': dict(titre='accueil : 8 rangées aux mots de la PWA, 7 rangées thématiques dans le hub Films, rangées voisines lisibles, focus sur « Reprendre » (G4, G11, G12)',
                    json=['homewidgets', '1101widgets'],
                    patchs=[('fondu', KPATCH + '/patch-tv-fondu.py', ['Includes_Animations.xml']),
                            ('focus', KPATCH + '/patch-tv-focus.py', ['Includes_Actions.xml'])]),
    'barre': dict(titre='barre du haut : Films, Séries, Ma liste, Demandes ; sous-menu Vidéos / Musique / Images retiré (G5)',
                  json=['hubs', 'homesubmenu', '1104widgets', '1104submenu'], patchs=[]),
    'libelles': dict(titre="libellés : titre de ce qu'on regarde dans la barre de lecture, temps en 28 px, indice « Appuyer bas » seulement pour les épisodes, "
                           "compteur « PAGE 1 SUR 1 » retiré (G7, G9, L2, L3)",
                     patchs=[('indice', KPATCH + '/patch-tv-indice.py', ['DialogSeekBar.xml']),
                             ('compteur', KPATCH + '/patch-tv-compteur.py', ['Dialog_Parts.xml']),
                             ('osd-titre', KPATCH + '/patch-tv-osd-titre.py', ['Includes_Labels.xml']),
                             ('osd-temps', KPATCH + '/patch-tv-osd-temps.py', ['Includes_OSD.xml'])]),
    'osdalign': dict(titre="alignement des boutons de l'écran de lecture sur la marge (G6, patch V3-OSDALIGN déjà prêt)",
                     patchs=[('osdalign', KPATCH + '/patch-tv-osdalign.py', ['VideoOSD.xml'])]),
    'pastilles': dict(titre='pastilles des affiches : seulement les exceptions (Au cinéma, Bientôt, À demander, demandes en cours) (C6, choix n° 2)',
                      patchs=[('pastilles', KPATCH + '/patch-tv-pastilles.py', ['Includes_Layouts.xml'])]),
    'fiche': dict(titre='fiche film : bouton « Lire » / « Reprendre » plein, Bande-annonce et Noter, « Plus », pastille de provenance retirée (C1)',
                  reglages=[('s', 'DialogInfo.movies.item01', 'Trailer'), ('s', 'DialogInfo.movies.item02', 'UserRating'), ('s', 'DialogInfo.movies.item03', '')],
                  patchs=[('fiche', KPATCH + '/patch-tv-fiche.py', ['Includes_Buttons.xml', 'Includes_DialogInfo.xml', 'Includes_Labels.xml', 'DialogVideoInfo.xml'])]),
}
ORDRE = ['reglages', 'accueil', 'barre', 'libelles', 'osdalign', 'pastilles', 'fiche']


def jnom(n): return 'skinvariables-shortcut-%s.json' % n


# --------------------------------------------------------------------------------------------------------------------------- accès box
def ssh(cmd, entree=None, delai=90): return subprocess.run([RSSH, cmd], input=entree, capture_output=True, timeout=delai)


_spec = importlib.util.spec_from_file_location('kodi_rpc_outil', P + '/outils/box/kodi-rpc.py'); _m = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(_m)


def rpc(m, p=None, t=20):
    try: return _m.rpc(m, p or {}, t)
    except Exception as e: return {'error': str(e)}


def hpd(): return ssh('cat /sys/class/amhdmitx/amhdmitx0/hpd_state').stdout.strip() == b'1'
def dmesg_n(): return int((ssh('dmesg | grep -ciE "soft lockup|vfree\\(\\)|Internal error" || true').stdout.strip() or b'0'))


def libre(idle=120):
    assert b'CoreELEC' in ssh('grep -i coreelec /etc/os-release').stdout, 'pas CoreELEC'
    assert rpc('Player.GetActivePlayers').get('result') == [], 'lecture en cours (pause comprise)'
    if idle:
        r = rpc('XBMC.GetInfoBooleans', {'booleans': ['System.IdleTime(%d)' % idle]}).get('result') or {}
        assert r.get('System.IdleTime(%d)' % idle), 'entrée récente (inactif moins de %d s)' % idle


FDER = '/dev/shm/design-tv-derniere-action'


def action():
    try: open(FDER, 'w').write(repr(time.time()))
    except OSError: pass


def idle_requis():
    """120 s ; juste après une action de CE script, il suffit que l'inactivité couvre le temps écoulé depuis cette action (aucune autre entrée)."""
    try: d = time.time() - float(open(FDER).read())
    except (OSError, ValueError): return 120
    return max(1, min(120, int(d) - 3)) if d < 120 else 120


def attendre_libre(max_s=1800):
    t = time.time(); dernier = ''
    while time.time() - t < max_s:
        try: libre(); return
        except AssertionError as e:
            if str(e) != dernier: print('attente :', e); dernier = str(e)
            time.sleep(15)
    sys.exit('box jamais libre : rien n\'est écrit')


def prendre_verrou(lot, max_s=1800):
    t = time.time()
    while True:
        try:
            fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, ('design-tv-20261222 %s pid %d %s\n' % (lot, os.getpid(), time.strftime('%F %T'))).encode()); os.close(fd); return
        except FileExistsError:
            if time.time() - t > max_s: sys.exit('KODI-VERROU tenu par un autre depuis plus de %d s : rien n\'est écrit' % max_s)
            print('KODI-VERROU tenu :', open(VERROU).read().strip()[:120], '-> attente'); time.sleep(30)


def rendre_verrou():
    try:
        if open(VERROU).read().startswith('design-tv-20261222'): os.remove(VERROU)
    except OSError: pass


def deposer(chemin, data):
    libre(idle=0)
    r = ssh('cat > %s.nouveau && mv %s.nouveau %s' % (chemin, chemin, chemin), data); assert r.returncode == 0, 'dépôt de %s impossible' % chemin


def kodi_send(action): return ssh('kodi-send --action="%s"' % action).returncode


# --------------------------------------------------------------------------------------------------------------------------- patchs locaux
def lancer_patch(script, sens, dossier):
    r = subprocess.run(['python3', '-I', script, sens, dossier], capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def controle_includes(dossier):
    noms, refs = set(), {}
    for f in glob.glob(dossier + '/*.xml'):
        t = open(f, encoding='utf-8', errors='replace').read()
        noms |= set(re.findall(r'<include name="([^"]+)"', t))
        for r in re.findall(r'<include content="([^"$]+)"', t) + re.findall(r'<include(?: condition="[^"]*")?>([^<$]+)</include>', t): refs.setdefault(r.strip(), os.path.basename(f))
    return sorted(r for r in refs if r not in noms and not r.startswith('skinvariables') and not r.startswith('Info_Line_Caption_Div'))


# --------------------------------------------------------------------------------------------------------------------------- réglages
def lire_reglages(regs):
    b = [n for t, n, _ in regs if t == 'b']; s = [n for t, n, _ in regs if t == 's']; e = {}
    if b:
        r = rpc('XBMC.GetInfoBooleans', {'booleans': ['Skin.HasSetting(%s)' % n for n in b]}).get('result') or {}
        e.update({n: bool(r.get('Skin.HasSetting(%s)' % n)) for n in b})
    if s:
        r = rpc('XBMC.GetInfoLabels', {'labels': ['Skin.String(%s)' % n for n in s]}).get('result') or {}
        e.update({n: r.get('Skin.String(%s)' % n, '') for n in s})
    return e


def poser_reglage(t, n, v):
    if t == 'b': return kodi_send(('Skin.SetBool(%s)' if v else 'Skin.Reset(%s)') % n)
    return kodi_send('Skin.SetString(%s,%s)' % (n, v) if v else 'Skin.Reset(%s)' % n)


# --------------------------------------------------------------------------------------------------------------------------- simulation
def simuler(lots):
    tmp = tempfile.mkdtemp(prefix='dtv-sim-', dir='/dev/shm'); ok = True
    try:
        d = tmp + '/1080i'; os.makedirs(d)
        tar = ssh('cd %s && tar cf - . 2>/dev/null' % SK, delai=180).stdout
        if not tar: sys.exit('lecture du skin impossible (box injoignable ?)')
        subprocess.run(['tar', 'xf', '-', '-C', d], input=tar, check=True)
        print('== skin lu sur la box (lecture seule) :', len(os.listdir(d)), 'fichiers')
        manques0 = controle_includes(d)
        patchs = [p for l in lots for p in LOTS[l].get('patchs', [])]
        fichiers = sorted(set(f for _, _, fs in patchs for f in fs))
        avant = {f: open(os.path.join(d, f), 'rb').read() for f in fichiers}
        for n, s, _ in patchs:
            rc, o = lancer_patch(s, 'verifier', d); print('%-10s état sur la box : %s' % (n, o.splitlines()[-1] if o else rc))
        for n, s, _ in patchs:
            rc, o = lancer_patch(s, 'appliquer', d); print('%-10s appliquer : %s' % (n, o)); ok &= rc == 0
        un = {f: open(os.path.join(d, f), 'rb').read() for f in fichiers}
        for n, s, _ in patchs: ok &= lancer_patch(s, 'appliquer', d)[0] == 0
        deux = {f: open(os.path.join(d, f), 'rb').read() for f in fichiers}
        print('appliquer deux fois = une fois :', 'OUI' if un == deux else 'NON'); ok &= un == deux
        for n, s, _ in patchs:
            rc, o = lancer_patch(s, 'verifier', d); ok &= rc == 0
            if rc: print('%-10s verifier après pose : %s' % (n, o))
        nouveaux = [m for m in controle_includes(d) if m not in manques0]
        print('includes référencés mais non définis (nouveaux) :', nouveaux or 'aucun'); ok &= not nouveaux
        for n, s, _ in reversed(patchs): ok &= lancer_patch(s, 'retour', d)[0] == 0
        diff = [f for f in fichiers if open(os.path.join(d, f), 'rb').read() != avant[f]]
        print('retour = octet pour octet :', 'OUI' if not diff else 'NON : ' + ', '.join(diff)); ok &= not diff
        # mode « fichiers » (celui de scripts/af3-patchs.sh) : même résultat que le mode dossier, patch par patch, depuis l'état de la box
        for n, s, fs in patchs:
            e1 = tempfile.mkdtemp(dir=tmp); e2 = tempfile.mkdtemp(dir=tmp); cps = []
            for i, f in enumerate(fs):
                open(os.path.join(e1, f), 'wb').write(avant[f]); open('%s/pl%d.xml' % (e2, i), 'wb').write(avant[f]); cps.append('%s/pl%d.xml' % (e2, i))
            r1 = lancer_patch(s, 'appliquer', e1)[0]; r2 = subprocess.run(['python3', '-I', s, 'appliquer'] + cps, capture_output=True, text=True)
            same = r1 == 0 and r2.returncode == 0 and all(open(c, 'rb').read() == open(os.path.join(e1, f), 'rb').read() for c, f in zip(cps, fs))
            r3 = subprocess.run(['python3', '-I', s, 'retour'] + cps, capture_output=True, text=True)
            same = same and r3.returncode == 0 and all(open(c, 'rb').read() == avant[f] for c, f in zip(cps, fs))
            print('%-10s mode fichiers (af3-patchs.sh) : %s' % (n, 'OK' if same else 'ÉCART ' + r2.stdout + r2.stderr)); ok &= bool(same)
        # JSON
        for l in lots:
            for j in LOTS[l].get('json', []):
                a, b = KJSON + '/avant/' + jnom(j), KJSON + '/apres/' + jnom(j)
                try: apres = json.load(open(b))
                except Exception as ex: print('JSON après INVALIDE', j, ex); ok = False; continue
                box = ssh('cat %s/%s 2>/dev/null' % (NODES, jnom(j))).stdout
                if os.path.exists(a):
                    ref = json.load(open(a)); cur = json.loads(box) if box else None
                    etat = 'avant (prêt à poser)' if cur == ref else ('déjà posé' if cur == apres else 'DIFFÉRENT du kit (modifié depuis le 22/12 : à refaire)')
                    ok &= cur in (ref, apres)
                else:
                    etat = 'absent sur la box (créé à la pose)' if not box else ('déjà posé' if json.loads(box) == apres else 'PRÉSENT et différent')
                    ok &= (not box) or json.loads(box) == apres
                print('JSON %-15s %d élément(s) ; box : %s' % (j, len(apres), etat))
        for l in lots:
            regs = LOTS[l].get('reglages', [])
            if regs:
                e = lire_reglages(regs)
                for t, n, v in regs: print('réglage %-32s actuel=%-12r voulu=%-12r %s' % (n, e.get(n), v, '' if e.get(n) == v else '<- changerait'))
        for l in lots:
            for _, s, _ in LOTS[l].get('patchs', []):
                if subprocess.run(['python3', '-I', '-m', 'py_compile', s]).returncode: ok = False
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print('RESULTAT :', 'OK' if ok else 'ECHEC'); return 0 if ok else 1


# --------------------------------------------------------------------------------------------------------------------------- pose / retour
def recharger(json_change):
    """ReloadSkin (et buildtemplate si des rangées ou menus changent) seulement écran au repos ; minuterie du chien de garde suspendue pendant ce temps."""
    for _ in range(90):
        if subprocess.run(['python3', '-I', P + '/scripts/kodi-ecran-repos.py']).returncode == 0:
            libre(idle=0); taille = int((ssh('wc -c < %s' % KLOG).stdout or b'0').strip() or 0)
            subprocess.run(['systemctl', 'stop', TIMER])
            try:
                if json_change:
                    mt = lambda: int((ssh('stat -c %%Y $(ls -t %s/script-skinvariables-generator-includes--kodiprofile-*.xml | head -1)' % SK).stdout or b'0').strip() or 0)
                    m0 = mt(); print('buildtemplate :', kodi_send('RunScript(script.skinvariables,action=buildtemplate,force=True)'))
                    for _ in range(36):
                        time.sleep(5)
                        if mt() > m0: break
                    time.sleep(5); print('includes générés :', 'régénérés' if mt() > m0 else 'NON régénérés en 180 s'); libre(idle=0)
                print('ReloadSkin :', kodi_send('ReloadSkin()')); time.sleep(12)
            finally: subprocess.run(['systemctl', 'start', TIMER]); print(TIMER, ':', subprocess.run(['systemctl', 'is-active', TIMER], capture_output=True, text=True).stdout.strip())
            return taille
        time.sleep(20); libre(idle=0)
    return None


def controle(taille, lot):
    nouveau = ssh('tail -c +%d %s' % (taille + 1, KLOG)).stdout.decode('utf-8', 'replace')
    bad = [l for l in nouveau.splitlines() if MOTIFS_ERREUR.search(l)]
    rpc('Input.ExecuteAction', {'action': 'noop'}); action(); time.sleep(4)          # sort de l'économiseur pour voir l'interface (aucune autre action)
    os.makedirs(REEL, exist_ok=True)
    cap = subprocess.run([P + '/scripts/kodi-capture-fb.sh', '--capturer', 'dtv-controle-' + lot], capture_output=True, text=True,
                         env=dict(os.environ, KODI_CAPTURE_DEST=REEL + '/controles'))
    return bad, cap.returncode == 4, (cap.stdout.strip().splitlines() or [''])[-1]


def journal_poses(lot, sens):
    lignes = [l for l in (open(POSES).read().splitlines() if os.path.exists(POSES) else []) if l and not l.startswith('#')]
    entete = ['# design-tv-20261222 : patchs DTV posés ET vérifiés à l\'écran (écrit par scripts/design-tv-20261222.py ; lu par scripts/af3-patchs.sh)',
              '# format : nom|script|fichier[,fichier...] (chemins du kit ; fichiers du dossier 1080i du skin)']
    autres = [l for l in lignes if l.split('|')[0] not in [n for n, _, _ in LOTS[lot].get('patchs', [])]]
    neuves = ['%s|%s|%s' % (n, s.replace(P + '/', ''), ','.join(fs)) for n, s, fs in LOTS[lot].get('patchs', [])] if sens == 'appliquer' else []
    open(POSES, 'w').write('\n'.join(entete + autres + neuves) + '\n')


def poser(lot, sens, sans_ecran=False):
    L = LOTS[lot]; ts = time.strftime('%Y%m%d-%H%M%S')
    if sans_ecran: print('MODE SANS ÉCRAN (décision de jmorin du 22/12, 21:4x : TV débranchée, pose autorisée sans contrôle à l\'image) : lot « %s »' % lot)
    if sens == 'appliquer' and not sans_ecran and not hpd(): sys.exit('TV éteinte (hpd_state = 0) : résultat invisible, lot « %s » NON posé (règle du 22/12)' % lot)
    if sens == 'retour' and not hpd(): print('TV éteinte : retour fait sans contrôle visuel (il remet un état connu)')
    if sens == 'retour' and LOTS[lot].get('reglages') and not os.path.exists(SAUV + '/reglages-avant-%s.json' % lot) and not LOTS[lot].get('patchs') and not LOTS[lot].get('json'):
        print('lot « %s » jamais posé : rien à retirer' % lot); return 0
    n0 = dmesg_n()
    if n0: sys.exit('dmesg : %d ligne(s) soft lockup / vfree / Internal error AVANT le lot : rien n\'est écrit' % n0)
    attendre_libre(); prendre_verrou(lot)
    d = '%s/%s-%s-%s' % (SAUV, ts, lot, sens); os.makedirs(d, exist_ok=True); bx = '/storage/backup-claude-%s-design-tv-%s' % (ts, lot)
    tmp = tempfile.mkdtemp(prefix='dtv-', dir='/dev/shm'); depose = {}; json_change = False; reg_avant = {}
    try:
        libre()
        patchs = L.get('patchs', []) if sens == 'appliquer' else list(reversed(L.get('patchs', [])))
        fichiers = sorted(set(f for _, _, fs in patchs for f in fs))
        avant = {}
        for f in fichiers:
            avant[f] = ssh('cat %s/%s' % (SK, f)).stdout; assert avant[f], 'lecture de %s impossible' % f
            open(d + '/' + f, 'wb').write(avant[f]); open(tmp + '/' + f, 'wb').write(avant[f])
        jsons = {}
        for j in L.get('json', []):
            jsons[j] = ssh('cat %s/%s 2>/dev/null' % (NODES, jnom(j))).stdout
            if jsons[j]: open(d + '/' + jnom(j), 'wb').write(jsons[j])
        ssh('mkdir -p %s' % bx)
        if fichiers: ssh('cd %s && cp -p %s %s/' % (SK, ' '.join(fichiers), bx))
        for j, o in jsons.items():
            if o: ssh('cp -p %s/%s %s/' % (NODES, jnom(j), bx))
        regs = L.get('reglages', [])
        if regs:
            reg_avant = lire_reglages(regs); json.dump(reg_avant, open(d + '/reglages-avant.json', 'w'), ensure_ascii=False, indent=1)
            ref = SAUV + '/reglages-avant-%s.json' % lot
            if sens == 'appliquer' and not os.path.exists(ref): json.dump(reg_avant, open(ref, 'w'), ensure_ascii=False, indent=1)
        print('copies : station %s ; box %s' % (d, bx))
        for n, s, _ in patchs:
            rc, o = lancer_patch(s, sens, tmp); print('%-10s %s : %s' % (n, sens, o)); assert rc == 0, 'patch %s refusé : rien n\'est déposé' % n
        changes = [f for f in fichiers if open(tmp + '/' + f, 'rb').read() != avant[f]]
        cibles_json = {}
        for j, o in jsons.items():
            ref_av, ref_ap = KJSON + '/avant/' + jnom(j), KJSON + '/apres/' + jnom(j)
            cur = json.loads(o) if o else None; ap = json.load(open(ref_ap)); av = json.load(open(ref_av)) if os.path.exists(ref_av) else None
            if sens == 'appliquer':
                assert cur in (av, ap), '%s a changé sur la box depuis le kit (22/12) : refaire le kit, rien n\'est écrit' % jnom(j)
                if cur != ap: cibles_json[j] = open(ref_ap, 'rb').read()
            else:
                assert cur in (av, ap), '%s différent du kit : retour à faire à la main depuis %s' % (jnom(j), d)
                if cur != av: cibles_json[j] = open(ref_av, 'rb').read() if av is not None else None
        import xml.dom.minidom
        for f in changes: xml.dom.minidom.parse(tmp + '/' + f)          # XML bien formé de chaque fichier patché, avant tout envoi (exception = rien d'envoyé)
        if changes: print('XML bien formé avant envoi :', ', '.join(changes))
        for f in changes: deposer('%s/%s' % (SK, f), open(tmp + '/' + f, 'rb').read()); depose[f] = avant[f]; print('déposé', f)
        for j, data in cibles_json.items():
            if data is None: libre(idle=0); ssh('rm -f %s/%s' % (NODES, jnom(j))); print('retiré', jnom(j))
            else: deposer('%s/%s' % (NODES, jnom(j)), data); print('déposé', jnom(j))
            json_change = True
        reg_change = False
        if regs:
            ref = SAUV + '/reglages-avant-%s.json' % lot
            cible = dict((n, v) for _, n, v in regs) if sens == 'appliquer' else (json.load(open(ref)) if os.path.exists(ref) else reg_avant)
            for t, n, _ in regs:
                if reg_avant.get(n) != cible.get(n): libre(idle=0); print('réglage', n, '->', cible.get(n), ':', poser_reglage(t, n, cible.get(n))); reg_change = True
        if not (changes or json_change or reg_change): print('rien à changer'); return 0
        if sans_ecran: base = releve_avant()
        taille = recharger(json_change)
        if taille is None: print('écran jamais au repos : fichiers écrits, rechargement NON fait : à relancer (--appliquer %s) quand la box est au repos' % lot); return 2
        if sans_ecran:
            defauts = controles_sans_ecran(lot, sens, taille, base); n1 = dmesg_n(); bad = defauts; noir = False
            if n1: defauts.append('dmesg : %d ligne(s) soft lockup / vfree / Internal error' % n1)
            print('contrôle sans écran : %d défaut(s)%s' % (len(defauts), ''.join('\n   DÉFAUT ' + x for x in defauts)))
        else:
            bad, noir, cap = controle(taille, lot); n1 = dmesg_n()
            print('contrôle : erreurs de skin %d ; capture noire %s ; dmesg %d ; %s' % (len(bad), noir, n1, cap))
        if sens == 'appliquer' and (bad or noir or n1):
            print('DÉFAUT : retour automatique du lot « %s »' % lot); [print('  ', l[:200]) for l in bad[:8]]
            for f, data in depose.items(): deposer('%s/%s' % (SK, f), data)
            for j in cibles_json:
                if jsons[j]: deposer('%s/%s' % (NODES, jnom(j)), jsons[j])
                else: ssh('rm -f %s/%s' % (NODES, jnom(j)))
            for t, n, _ in regs:
                if reg_avant.get(n) is not None: poser_reglage(t, n, reg_avant[n])
            recharger(json_change)
            if sans_ecran:
                ok_ret = rpc('JSONRPC.Ping').get('result') == 'pong'; print('après retour : Kodi répond', ok_ret, '; fenêtre', fenetre())
            return 1
        journal_poses(lot, sens)
        print('lot « %s » : %s fait. Captures « après » : scripts/design-tv-20261222.sh --capturer NOM ECRAN' % (lot, sens)); return 0
    finally:
        rendre_verrou(); shutil.rmtree(tmp, ignore_errors=True)


def verifier():
    tmp = tempfile.mkdtemp(prefix='dtv-v-', dir='/dev/shm')
    try:
        for l in ORDRE:
            L = LOTS[l]; etats = []
            for n, s, fs in L.get('patchs', []):
                for f in fs:
                    o = ssh('cat %s/%s' % (SK, f)).stdout
                    if o: open(tmp + '/' + f, 'wb').write(o)
                rc, o = lancer_patch(s, 'verifier', tmp); etats.append('%s=%s' % (n, o.splitlines()[-1] if o else rc))
            for j in L.get('json', []):
                b = ssh('cat %s/%s 2>/dev/null' % (NODES, jnom(j))).stdout
                etats.append('%s=%s' % (j, 'posé' if b and json.loads(b) == json.load(open(KJSON + '/apres/' + jnom(j))) else 'absent'))
            regs = L.get('reglages', [])
            if regs:
                e = lire_reglages(regs); etats.append('réglages=%d/%d' % (sum(1 for _, n, v in regs if e.get(n) == v), len(regs)))
            print('%-10s %s' % (l, ' ; '.join(etats)))
    finally: shutil.rmtree(tmp, ignore_errors=True)
    return 0


# --------------------------------------------------------------------------------------------------------------------------- mesures et captures
def mesurer(etiquette):
    t0 = time.time()
    while True:
        try: libre(idle=idle_requis()); break
        except AssertionError as e:
            if time.time() - t0 > 900: sys.exit('box jamais libre : pas de mesure (%s)' % e)
            time.sleep(15)
    hw = json.loads(ssh('cat %s/%s' % (NODES, jnom('homewidgets'))).stdout)
    res = {'etiquette': etiquette, 'date': time.strftime('%F %T'), 'rangees': []}
    for w in hw:
        ch = re.sub(r'&?reload=\$INFO\[[^\]]*\]', '', w.get('path', ''))
        a = time.time(); r = rpc('Files.GetDirectory', {'directory': ch, 'media': 'video'}, 120); dt = time.time() - a
        n = len(((r.get('result') or {}).get('files')) or [])
        res['rangees'].append({'rangee': w.get('label'), 'elements': n, 's': round(dt, 2)}); print('%-28s %3d éléments  %.2f s' % (w.get('label'), n, dt))
    res['total_s'] = round(sum(x['s'] for x in res['rangees']), 2); print('total : %.2f s pour %d rangées' % (res['total_s'], len(hw)))
    os.makedirs(REEL, exist_ok=True); f = REEL + '/mesures-accueil.json'
    tout = json.load(open(f)) if os.path.exists(f) else []; tout.append(res); json.dump(tout, open(f, 'w'), ensure_ascii=False, indent=1); return 0


TEARS = 'Tears of Steel'
def xsp_titre(t):
    return 'videodb://movies/titles/?xsp=' + urllib.parse.quote(json.dumps({'rules': {'and': [{'field': 'title', 'operator': 'is', 'value': [t]}]}, 'type': 'movies'}))


ECRANS = {
    'accueil': [('GUI.ActivateWindow', {'window': 'home'})],
    'accueil-rangees': [('GUI.ActivateWindow', {'window': 'home'}), ('Input.Down', {}), ('Input.Down', {}), ('Input.Down', {})],
    'hub-films': [('builtin', 'ActivateWindow(1101)')],
    'hub-series': [('builtin', 'ActivateWindow(1102)')],
    'demandes': [('builtin', 'ActivateWindow(1103)')],
    'maliste': [('builtin', 'ActivateWindow(1104)')],
    'fiche-film': [('GUI.ActivateWindow', {'window': 'videos', 'parameters': [xsp_titre(TEARS)]}), ('Input.Info', {})],   # ouvrir_titre() saute « .. »
}


def capturer(nom, ecran):
    assert re.fullmatch(r'[a-z0-9-]+', nom), 'nom de capture : minuscules, chiffres, tirets'
    if not hpd(): sys.exit('TV éteinte (hpd_state = 0) : capture impossible (image noire)')
    t0 = time.time()
    while True:
        try: libre(idle=idle_requis()); break
        except AssertionError as e:
            if time.time() - t0 > 900: sys.exit('box jamais libre : pas de capture (%s)' % e)
            time.sleep(10)
    prendre_verrou('capture-' + nom); os.makedirs(REEL, exist_ok=True)
    pid = None
    try:
        rpc('Input.ExecuteAction', {'action': 'noop'}); action(); time.sleep(2)
        if ecran == 'osd-film':
            m = rpc('VideoLibrary.GetMovies', {'filter': {'field': 'title', 'operator': 'is', 'value': TEARS}}).get('result', {}).get('movies') or []
            assert m, TEARS + ' absent de la médiathèque'
            rpc('Player.Open', {'item': {'movieid': m[0]['movieid']}, 'options': {'resume': False}}); time.sleep(12)
            pl = rpc('Player.GetActivePlayers').get('result') or []; assert pl, 'lecture non démarrée'; pid = pl[0]['playerid']
            it = rpc('Player.GetItem', {'playerid': pid, 'properties': ['title']}).get('result', {}).get('item', {})
            assert it.get('title') == TEARS, 'lecture étrangère : ' + str(it.get('title'))
            rpc('Player.PlayPause', {'playerid': pid, 'play': False}); time.sleep(1); rpc('Input.ShowOSD'); time.sleep(3)
        elif ecran == 'fiche-film':
            ouvrir_titre('fiche film', xsp_titre(TEARS), TEARS, [], [], info=True); time.sleep(3)
        else:
            assert ecran in ECRANS, 'écran inconnu : %s (%s, osd-film)' % (ecran, ', '.join(ECRANS))
            for m, p in ECRANS[ecran]:
                assert rpc('Player.GetActivePlayers').get('result') == [], 'lecture démarrée par quelqu\'un : arrêt'
                assert m != 'builtin' or re.fullmatch(r'ActivateWindow\(\d+\)', p)
                r = {'result': kodi_send(p)} if m == 'builtin' else rpc(m, p); action(); time.sleep(2.5)
                if 'error' in r: print(m, '->', r['error'])
            time.sleep(4)
        cap = subprocess.run([P + '/scripts/kodi-capture-fb.sh', '--capturer', nom], capture_output=True, text=True, env=dict(os.environ, KODI_CAPTURE_DEST=REEL))
        print((cap.stdout.strip().splitlines() or [''])[-1])
    finally:
        if pid is not None:
            it = rpc('Player.GetItem', {'playerid': pid, 'properties': ['title']}).get('result', {}).get('item', {})
            if it.get('title') == TEARS: rpc('Player.Stop', {'playerid': pid}); time.sleep(4)
        if rpc('Player.GetActivePlayers').get('result') == []:
            rpc('GUI.ActivateWindow', {'window': 'home'}); action()
        rendre_verrou()
    return 0


# --------------------------------------------------------------------------------------------------------------------------- contrôles sans écran
# Mode demandé par jmorin le 22/12 (TV débranchée pour deux semaines) : la capture est impossible ; tout ce qui peut se prouver sans image l'est.
NORM = [(re.compile(r'^\S+ \S+ T:\d+\s+'), ''), (re.compile(r'\d+'), 'N')]
DEFAUT_LOG = re.compile(r'(?i)include|variable|misplaced|pars|error loading|unable to load|failed to load|xml|skin|condition|invalid|unknown|window|control')
BRUIT_LOG = re.compile(r'Direct texture file loading failed|non-fanart images|image results will be trimmed|Kodi is not playing any file|connman|UPower')


def norm(l):
    for r, s in NORM: l = r.sub(s, l)
    return l.strip()


def kodi_ressources():
    o = ssh('p=$(pidof kodi.bin); echo $p; grep VmRSS /proc/$p/status; cut -d" " -f1-3 /proc/loadavg').stdout.decode().split('\n')
    try: return {'pid': o[0].strip(), 'rss_ko': int(o[1].split()[1]), 'charge': o[2].strip()}
    except Exception: return {'pid': '', 'rss_ko': 0, 'charge': '?'}


def releve_avant():
    log = ssh('cat %s' % KLOG, delai=120).stdout.decode('utf-8', 'replace').splitlines()
    msgs = set(norm(l) for l in log if re.search(r' (error|warning) <', l))
    return {'msgs': msgs, 'res': kodi_ressources()}


def fenetre():
    r = rpc('GUI.GetProperties', {'properties': ['currentwindow']}).get('result') or {}
    return (r.get('currentwindow') or {}).get('id')


def lab(*n):
    r = rpc('XBMC.GetInfoLabels', {'labels': list(n)}).get('result') or {}
    return [r.get(x, '') for x in n]


def boo(*n):
    r = rpc('XBMC.GetInfoBooleans', {'booleans': list(n)}).get('result') or {}
    return [bool(r.get(x)) for x in n]


def genere():
    """Includes générés par SkinVariables pour le profil courant (le plus récent des fichiers générés)."""
    nom = ssh('ls -t %s/script-skinvariables-generator-includes--kodiprofile-*.xml | head -1' % SK).stdout.decode().strip()
    return nom, ssh('cat %s' % nom, delai=120).stdout.decode('utf-8', 'replace')


def include_de(t, nom):
    i = t.find('<include name="%s">' % nom)
    if i < 0: return ''
    j = t.find('\n    </include>', i); return t[i:j]


def sonde(nom, actions, attendu, defauts, obs, nav=True, dialogue=False):
    """Ouvre une fenêtre (liste blanche de méthodes), vérifie la fenêtre, le focus et la réponse à la navigation, puis revient à l'accueil."""
    OK = ('GUI.ActivateWindow', 'Input.Info', 'Input.Down', 'Input.Up', 'Input.Back', 'Input.Home', 'builtin')
    assert all(m != 'builtin' or re.fullmatch(r'ActivateWindow\(\d+\)', p) for m, p in actions), 'builtin : ActivateWindow(N) seulement'
    try:
        for m, p in actions:
            assert m in OK, m
            assert rpc('Player.GetActivePlayers').get('result') == [], 'lecture démarrée : arrêt des sondes'
            r = {'result': kodi_send(p)} if m == 'builtin' else rpc(m, p); action(); time.sleep(3)
            if 'error' in r: obs.append('%s : %s -> %s' % (nom, m, str(r['error'])[:120]))
        w = fenetre(); cid, cl = lab('System.CurrentControlID', 'System.CurrentControl')
        if attendu is not None and w != attendu: defauts.append('%s : fenêtre %s au lieu de %s' % (nom, w, attendu)); return {}
        if not cid or cid == '0': defauts.append('%s : aucun contrôle n\'a le focus' % nom)
        res = {'fenetre': w, 'focus': cid, 'focus_libelle': cl}
        if nav:
            rpc('Input.Down'); action(); time.sleep(1.5); c2 = lab('System.CurrentControlID', 'System.CurrentControl', 'Container.CurrentItem')
            rpc('Input.Up'); action(); time.sleep(1.5); c3 = lab('System.CurrentControlID', 'System.CurrentControl')
            res['bas'] = c2[:2]; res['haut'] = c3
            if [cid, cl] == c2[:2] and [cid, cl] == c3: obs.append('%s : bas / haut sans changement de focus (%s « %s »)' % (nom, cid, cl))
        print('   sonde %-14s %s' % (nom, res)); return res
    finally:
        if dialogue: rpc('Input.Back'); time.sleep(1.5)
        if rpc('Player.GetActivePlayers').get('result') == []: rpc('GUI.ActivateWindow', {'window': 'home'}); action(); time.sleep(2)


def ouvrir_titre(nom, chemin, titre, defauts, obs, info):
    """Liste filtrée de la médiathèque (lecture seule), focus sur le titre (saute « .. »), puis fiche (Input.Info) si demandé."""
    rpc('GUI.ActivateWindow', {'window': 'videos', 'parameters': [chemin]}); action(); time.sleep(4)
    for _ in range(3):
        if lab('ListItem.Label')[0] not in ('..', ''): break
        rpc('Input.Down'); action(); time.sleep(1.5)
    li = lab('ListItem.Label')[0]
    if titre and titre not in li: obs.append('%s : élément sous le focus « %s » (attendu %s)' % (nom, li, titre))
    if info: rpc('Input.Info'); action(); time.sleep(5)
    return li


def controles_sans_ecran(lot, sens, taille, base):
    defauts, obs = [], []
    t0 = time.time()
    while time.time() - t0 < 60 and rpc('JSONRPC.Ping').get('result') != 'pong': time.sleep(5)
    if rpc('JSONRPC.Ping').get('result') != 'pong': return ['Kodi ne répond plus en JSON-RPC']
    res = kodi_ressources()
    if res['pid'] != base['res']['pid']: defauts.append('Kodi a redémarré (pid %s -> %s)' % (base['res']['pid'], res['pid']))
    # journal : nouvelles sortes d'erreurs / avertissements depuis le rechargement
    nouveau = ssh('tail -c +%d %s' % (taille + 1, KLOG)).stdout.decode('utf-8', 'replace').splitlines()
    neufs = sorted(set(norm(l) for l in nouveau if re.search(r' (error|warning) <', l)) - base['msgs'])
    for m in neufs:
        if BRUIT_LOG.search(m): obs.append('journal (bruit connu) : ' + m[:160])
        elif DEFAUT_LOG.search(m) or MOTIFS_ERREUR.search(m): defauts.append('journal : ' + m[:200])
        else: obs.append('journal (nouveau, hors habillage) : ' + m[:160])
    w = fenetre()
    if w != 10000: obs.append('fenêtre après rechargement : %s (accueil attendu) -> accueil' % w); rpc('GUI.ActivateWindow', {'window': 'home'}); action(); time.sleep(3)
    if fenetre() != 10000: defauts.append('l\'accueil ne s\'ouvre pas')
    if sens != 'appliquer': return defauts
    # contrôles propres au lot
    for n, s, fs in LOTS[lot].get('patchs', []):
        tmp = tempfile.mkdtemp(prefix='dtv-c-', dir='/dev/shm')
        for f in fs: open(tmp + '/' + f, 'wb').write(ssh('cat %s/%s' % (SK, f)).stdout)
        rc, o = lancer_patch(s, 'verifier', tmp); shutil.rmtree(tmp, ignore_errors=True)
        if rc: defauts.append('patch %s non présent sur la box après dépôt : %s' % (n, o))
    regs = LOTS[lot].get('reglages', [])
    if regs:
        e = lire_reglages(regs)
        for _, n, v in regs:
            if e.get(n) != v: defauts.append('réglage %s = %r (attendu %r)' % (n, e.get(n), v))
    if LOTS[lot].get('json'):
        nomg, g = genere(); print('   includes générés :', nomg)
        if lot == 'reglages':
            for inc in ('skinvariables-ratingsmovies', 'skinvariables-ratingstvshows'):
                ch = re.findall(r'<param name="path">([^<]+)</param>', include_de(g, inc))
                print('   %s : %s' % (inc, ch))
                if ch != ['IMDb_Rating']: defauts.append('%s : notes générées %s (IMDb seule attendue)' % (inc, ch))
        if lot == 'accueil':
            att = [w['label'] for w in json.load(open(KJSON + '/apres/' + jnom('homewidgets')))]
            got = re.findall(r'<param name="label">([^<]+)</param>', include_de(g, 'skinvariables-homewidgets-standard'))
            print('   rangées générées (accueil) :', got)
            if got != att: defauts.append('rangées générées de l\'accueil %s (attendu %s)' % (got, att))
            att1 = [w['label'] for w in json.load(open(KJSON + '/apres/' + jnom('1101widgets')))]
            got1 = re.findall(r'<param name="label">([^<]+)</param>', include_de(g, 'skinvariables-1101widgets-standard'))
            if got1 != att1: defauts.append('rangées générées du hub Films : %d (attendu %d)' % (len(got1), len(att1)))
            else: print('   hub Films : %d rangées générées, conformes' % len(got1))
        if lot == 'barre':
            fen = re.findall(r'<param name="window">(\d+)</param>', include_de(g, 'skinvariables-hubs-all'))
            def hl(w):
                m = re.search(r'<variable name="Hub_Label_%s">\s*<value>([^<]*)</value>' % w, g); return m.group(1) if m else '?'
            got = [hl(w) for w in fen]; print('   barre générée : %s %s' % (fen, got))
            if got != ['Films', 'Séries', 'Ma liste', 'Demandes']: defauts.append('barre du haut générée %s (attendu Films, Séries, Ma liste, Demandes)' % got)
            sub = include_de(g, 'skinvariables-homesubmenu-staticitems')
            if 'ActivateWindow(music)' in sub or 'ActivateWindow(pictures)' in sub: obs.append('sous-menu de l\'accueil : Musique / Images toujours générés (entrées « disabled » non filtrées)')
    # sondes de fenêtres (navigation d'interface uniquement, jamais Input.Select ni lecture)
    s_acc = sonde('accueil', [('GUI.ActivateWindow', {'window': 'home'})], 10000, defauts, obs)
    if lot == 'accueil':
        vis = boo(*['Control.IsVisible(5%02d)' % i for i in range(1, 16)])
        n = sum(vis); print('   rangées visibles sur l\'accueil : %d (%s)' % (n, ''.join('1' if v else '0' for v in vis)))
        if any(vis[8:]): defauts.append('plus de 8 rangées visibles sur l\'accueil (%d)' % n)
        nb = lab(*['Container(5%02d).NumItems' % i for i in range(1, 9)]); print('   éléments par rangée :', nb)
        obs.append('focus de départ sur « Reprendre » : ne se vérifie qu\'au démarrage de Kodi (non redémarré) ; focus actuel %s' % (s_acc or {}).get('focus'))
        sonde('hub Films', [('builtin', 'ActivateWindow(1101)')], 11101, defauts, obs)
    if lot == 'barre':
        for win in ('1104', '1103'):
            sonde('hub ' + win, [('builtin', 'ActivateWindow(%s)' % win)], 10000 + int(win), defauts, obs)
    if lot in ('fiche', 'reglages', 'pastilles'):
        ouvrir_titre('fiche film', xsp_titre(TEARS), TEARS, defauts, obs, info=True)
        w = fenetre(); l = lab('Control.GetLabel(4001)', 'Control.GetLabel(4002)', 'Control.GetLabel(4003)', 'Control.GetLabel(4004)', 'Control.GetLabel(4005)',
                              'System.CurrentControl', 'ListItem.Title')
        print('   fiche film : fenêtre %s ; boutons %s ; focus « %s » ; titre %s' % (w, l[:5], l[5], l[6]))
        if w != 12003: defauts.append('la fiche du film ne s\'ouvre pas (fenêtre %s)' % w)
        elif lot == 'fiche':
            if l[0] not in ('Lire', 'Reprendre'): defauts.append('bouton principal : « %s » (Lire / Reprendre attendu)' % l[0])
            if l[4] != 'Plus': defauts.append('bouton « Plus » : « %s »' % l[4])
            if 'Trakt' in l[1:4]: defauts.append('Trakt toujours dans les boutons de la fiche')
            rpc('Input.Down'); action(); time.sleep(1.5); a = lab('System.CurrentControlID'); rpc('Input.Up'); action(); time.sleep(1.5)
            print('   fiche : bas -> focus', a)
        rpc('Input.Back'); action(); time.sleep(2); rpc('GUI.ActivateWindow', {'window': 'home'}); action(); time.sleep(2)
    if lot in ('libelles', 'osdalign', 'fiche', 'pastilles'):
        ouvrir_titre('épisodes', 'videodb://tvshows/titles/25/1/', '', defauts, obs, info=False)
        w = fenetre(); cid = lab('System.CurrentControlID')[0]; print('   liste d\'épisodes : fenêtre %s ; focus %s' % (w, cid))
        if w != 10025 or not cid: defauts.append('liste d\'épisodes : fenêtre %s, focus %r' % (w, cid))
        rpc('GUI.ActivateWindow', {'window': 'home'}); action(); time.sleep(2)
        sonde('Mes demandes', [('builtin', 'ActivateWindow(1103)')], 11103, defauts, obs, nav=False)
    if lot in ('libelles', 'osdalign'):
        obs.append('écran de lecture : NON essayé (lecture de Tears of Steel TV débranchée = chemin vidéo à risque sur cette box ; vérification à l\'écran au retour)')
    r2 = kodi_ressources(); print('   Kodi : RSS %d -> %d Mo ; charge %s -> %s' % (base['res']['rss_ko'] // 1024, r2['rss_ko'] // 1024, base['res']['charge'], r2['charge']))
    if base['res']['rss_ko'] and r2['rss_ko'] > base['res']['rss_ko'] * 1.35: defauts.append('mémoire de Kodi +35 %% (%d -> %d Mo)' % (base['res']['rss_ko'] // 1024, r2['rss_ko'] // 1024))
    if fenetre() != 10000: rpc('GUI.ActivateWindow', {'window': 'home'}); action(); time.sleep(2)
    for o in obs: print('   observation :', o)
    JOURNAL.append({'lot': lot, 'defauts': defauts, 'observations': obs, 'ressources': [base['res'], r2]})
    return defauts


JOURNAL = []


def autres_agents():
    """Contrôles en lecture seule : « Choisir la version » (Mes demandes 1.6.1), service.reperes.saut 1.3.0, box-episodes --verifier."""
    r = {}
    for a in ('plugin.video.mes.demandes', 'service.reperes.saut'):
        d = (rpc('Addons.GetAddonDetails', {'addonid': a, 'properties': ['version', 'enabled']}).get('result') or {}).get('addon') or {}
        r[a] = '%s %s' % (d.get('version'), 'activé' if d.get('enabled') else 'DÉSACTIVÉ')
    A = '/storage/.kodi/addons/plugin.video.mes.demandes'
    r['contexte_versions.py'] = ssh('test -f %s/contexte_versions.py && python3 -I -m py_compile %s/contexte_versions.py 2>&1 && echo present-compile' % (A, A)).stdout.decode().strip()[-40:]
    r['entrée de menu'] = ssh('grep -c "contexte_versions" %s/addon.xml' % A).stdout.decode().strip()
    e = subprocess.run([P + '/scripts/box-episodes-20261222.sh', '--verifier'], capture_output=True, text=True, timeout=600)
    r['box-episodes --verifier'] = 'code %d : %s' % (e.returncode, (e.stdout.strip().splitlines() or [''])[-1][:160])
    return r


def poser_sans_ecran(lots):
    os.makedirs(REEL, exist_ok=True); bilan = {'debut': time.strftime('%F %T'), 'lots': {}}
    print('== autres agents, avant :', autres_agents())
    for l in lots:
        print('\n==================== lot', l, time.strftime('%T'))
        try: code = poser(l, 'appliquer', sans_ecran=True)
        except SystemExit as e: code = 'arrêt : %s' % e
        except Exception as e: code = 'erreur : %r' % e
        bilan['lots'][l] = {0: 'posé', 1: 'ANNULÉ (retour automatique)', 2: 'écrit, rechargement non fait'}.get(code, str(code))
        print('== lot %s : %s' % (l, bilan['lots'][l]))
    bilan['autres_agents_apres'] = autres_agents(); print('== autres agents, après :', bilan['autres_agents_apres'])
    bilan['controles'] = JOURNAL; bilan['fin'] = time.strftime('%F %T')
    json.dump(bilan, open(REEL + '/bilan-sans-ecran.json', 'w'), ensure_ascii=False, indent=1, default=str)
    return 0 if all(v == 'posé' for v in bilan['lots'].values()) else 1


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a: sys.exit(__doc__)
    mode = a[0]
    if mode == '--simuler':
        lots = a[1:] or ORDRE; bad = [l for l in lots if l not in LOTS]
        if bad: sys.exit('lot inconnu : %s (lots : %s)' % (', '.join(bad), ' '.join(ORDRE)))
        sys.exit(simuler(lots))
    if mode == '--verifier': sys.exit(verifier())
    if mode == '--mesurer' and len(a) == 2: sys.exit(mesurer(a[1]))
    if mode == '--capturer' and len(a) == 3: sys.exit(capturer(a[1], a[2]))
    if mode == '--captures-apres' and len(a) == 1:
        # toutes les captures « après » d'un coup (TV allumée et libre), dans reel/apres-<ECRAN>.png ; la lecture d'essai (osd-film) en dernier
        code = 0
        for e in ['accueil', 'accueil-rangees', 'hub-films', 'hub-series', 'demandes', 'maliste', 'fiche-film', 'osd-film']:
            try: code |= capturer('apres-' + e, e) or 0
            except (SystemExit, AssertionError, Exception) as x: print('capture', e, ':', x); code = 1
        sys.exit(code)
    if mode == '--appliquer' and len(a) == 2 and a[1] in LOTS: sys.exit(poser(a[1], 'appliquer'))
    if mode == '--appliquer' and len(a) >= 2 and a[1] == '--sans-ecran':
        lots = a[2:] or ORDRE; bad = [l for l in lots if l not in LOTS]
        if bad: sys.exit('lot inconnu : %s' % ', '.join(bad))
        sys.exit(poser_sans_ecran(lots))
    if mode == '--retour' and len(a) == 2 and (a[1] in LOTS or a[1] == 'tout'):
        if a[1] != 'tout': sys.exit(poser(a[1], 'retour'))
        code = 0
        for l in reversed(ORDRE): code |= poser(l, 'retour') or 0
        sys.exit(code)
    sys.exit('usage : --simuler [LOT ...] | --verifier | --appliquer LOT | --appliquer --sans-ecran [LOT ...] | --retour LOT|tout | --mesurer ETIQUETTE | --capturer NOM ECRAN\nlots : ' + ' '.join(ORDRE))
