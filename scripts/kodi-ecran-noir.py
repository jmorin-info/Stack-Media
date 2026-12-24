#!/usr/bin/env python3
"""kodi-ecran-noir.py : chien de garde « écran noir » de la box AM6B+ (incidents du 20/12/2026 à 20:20 et du 21/12 à 18:00 : Kodi sur l'Accueil, framebuffer entièrement noir,
résolu par un redémarrage de Kodi). Lancé toutes les MINUTES par media-ecran-noir.timer (voir ecran-noir-installer.sh).

  --cycle     un passage (minuterie) : garde -> capture -> (30 s) -> deuxième capture -> escalade
  --simuler   mêmes contrôles et mêmes captures, AUCUNE action, aucun état écrit : dit ce que le cycle ferait
  --essai     tests autonomes de la logique (faux Kodi, aucune box touchée)

Conditions pour agir (toutes) : Kodi répond ; AUCUNE lecture (pause comprise) ; économiseur d'écran inactif ; fenêtre active = Accueil, sans boîte de dialogue modale ;
Kodi démarré depuis plus de 3 min ; aucune génération SkinVariables (journal de Kodi des 3 dernières min, boîte de progression) ; KODI-VERROU absent ; TV détectée (hpd_state=1).
Détection : capture du framebuffer (kodi-capture-fb.sh, lecture seule), entièrement noire (code 4) DEUX fois de suite à 30 s d'intervalle, conditions revérifiées entre les deux.
Depuis le 22/12 : l'écran noir confirmé est traité TOUT DE SUITE, sans exiger l'écran « au repos » (jmorin vient d'allumer la TV et appuie sur la télécommande : l'écran est
inutilisable, il n'y a rien à gâcher ; l'ancienne exigence a laissé l'écran noir sans rien faire le 21/12). Escalade, de la plus légère à la plus lourde, nouvelle capture après chacune :
  1) réaffichage léger côté box : fb0/blank = 0 et déverrouillage AVMUTE HDMI (sans effet si déjà le cas) ;
  2) cycle du PHY HDMI (/usr/bin/hdmi-phy-cycle, outil fourni par CoreELEC avdvplus : phy 0, 1 s, phy 1, 4 s ; resynchronise le lien avec la TV) ;
  3) ReloadSkin (kodi-send) ;
  4) systemctl restart kodi, au plus UN redémarrage par 30 min (état /var/lib/media-ecran-noir/etat.json).
Journal : journald (journalctl -u media-ecran-noir) ; alerte ntfy (sujet media) à chaque action.
Jamais : lecture lancée, VideoLibrary.Clean, changement de profil, CEC, écriture de fichier de la box, /flash, advancedsettings.xml. KODI-VERROU pris pendant les actions."""
import json, os, re, subprocess, sys, time

P = '/srv/media-stack'
RPC = P + '/outils/box/kodi-rpc.py'; RSSH = P + '/outils/box/kodi-rssh.sh'
VERROU = P + '/KODI-VERROU'
ETAT = os.environ.get('ECRAN_NOIR_ETAT', '/var/lib/media-ecran-noir/etat.json')
ATTENTE_S = int(os.environ.get('ECRAN_NOIR_ATTENTE', '30'))
SIMULER = '--simuler' in sys.argv


def log(*a):
    print(time.strftime('%F %T'), *a, flush=True)


# ----------------------------------------------------------------- accès box (lecture seule, sauf action() explicites)
def rpc(m, p='{}'):
    r = subprocess.run(['python3', '-I', RPC, m, p], capture_output=True, text=True, timeout=25)
    return json.loads(r.stdout)['result']


def ssh(cmd, timeout=60):
    try:
        return subprocess.run([RSSH, cmd], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 255, '', 'délai dépassé')


def capture():
    """('noir' | 'image' | 'tv-eteinte' | 'erreur', détail). Lecture seule du framebuffer."""
    d = '/dev/shm/ecran-noir-%d' % os.getpid(); os.makedirs(d, exist_ok=True)
    try:
        r = subprocess.run([P + '/scripts/kodi-capture-fb.sh', '--capturer', 'ecran-noir'], capture_output=True, text=True, timeout=90,
                           env=dict(os.environ, KODI_CAPTURE_DEST=d))
        if 'hpd_state=0' in r.stdout:
            return 'tv-eteinte', 'hpd_state=0'
        return {0: 'image', 4: 'noir'}.get(r.returncode, 'erreur'), 'code %d' % r.returncode
    except Exception as e:
        return 'erreur', str(e)[:80]
    finally:
        subprocess.run(['rm', '-rf', d])


def repos_ok():
    return subprocess.run(['python3', '-I', P + '/scripts/kodi-ecran-repos.py'], capture_output=True, timeout=30).returncode == 0


def verrou_pris():
    try:
        open(VERROU, 'x').write('kodi-ecran-noir %s pid %d\n' % (time.strftime('%Y%m%d-%H%M%S'), os.getpid()))
        return True
    except FileExistsError:
        return False


def verrou_rendu():
    try:
        if open(VERROU).read().startswith('kodi-ecran-noir'):
            os.remove(VERROU)
    except OSError:
        pass


def ntfy(titre, texte, prio=4):
    """2e passe homepage-ntfy-20261222 : passe par lib_commun.ntfy avec la clé « ecran-noir » : un incident = UNE notification, mise à jour
    à chaque étape (alerte, puis « résolu » ou redémarrage) au lieu de deux ou trois messages ; priorité et lien fixés par lib_commun.FAMILLES."""
    if SIMULER:
        return
    try:
        sys.path.insert(0, P + '/scripts')
        import lib_commun as lc
        if not lc.ntfy(titre, texte, prio, cle='ecran-noir'):
            log('ntfy : envoi refusé ou serveur injoignable')
    except Exception as e:
        log('ntfy impossible :', str(e)[:80])


# ----------------------------------------------------------------- état
def etat_lire():
    try:
        return json.load(open(ETAT))
    except (OSError, ValueError):
        return {}


def etat_ecrire(e):
    if SIMULER:
        return
    os.makedirs(os.path.dirname(ETAT), exist_ok=True)
    json.dump(e, open(ETAT + '.n', 'w')); os.replace(ETAT + '.n', ETAT)


# ----------------------------------------------------------------- garde
def skinvariables_recent():
    """Génération SkinVariables dans les 3 dernières minutes (journal de Kodi) ou boîte de progression ouverte."""
    j = ssh("tail -n 400 /storage/.kodi/temp/kodi.log; date +%s").stdout.splitlines()
    if not j:
        return True        # dans le doute : on n'agit pas
    now = time.time()
    for l in j[:-1]:
        if 'skinvariables' in l.lower() and ('buildtemplate' in l or 'RunScript' in l or 'Building' in l or 'Skin Variables' in l):
            m = re.match(r'(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)', l)
            if m and now - time.mktime(time.strptime(m.group(1), '%Y-%m-%d %H:%M:%S')) < 180:
                return True
    return False


def conditions():
    """(ok, raison). Toutes les conditions de la docstring, sauf capture. Aucune écriture."""
    if tv_eteinte_volontairement():   # tv-lg-20261222
        return False, 'TV éteinte volontairement (tv-lg.py)'
    if os.path.exists(VERROU) and not open(VERROU).read().startswith('kodi-ecran-noir'):
        return False, 'KODI-VERROU pris'
    try:
        if rpc('Player.GetActivePlayers') != []:
            return False, 'lecture en cours'
        b = rpc('XBMC.GetInfoBooleans', json.dumps({'booleans': ['System.ScreenSaverActive', 'Window.IsActive(home)', 'System.HasActiveModalDialog',
                                                                   'Window.IsActive(progressdialog)']}))
    except Exception as e:
        return False, 'Kodi ne répond pas (%s)' % str(e)[:40]
    if b['System.ScreenSaverActive']:
        return False, 'économiseur actif'
    if not b['Window.IsActive(home)']:
        return False, 'fenêtre active autre que l\'Accueil'
    if b['System.HasActiveModalDialog'] or b['Window.IsActive(progressdialog)']:
        return False, 'boîte de dialogue ouverte'
    r = ssh('p=$(pidof kodi.bin | cut -d" " -f1); [ -n "$p" ] && echo $(( $(date +%s) - $(stat -c %Y /proc/$p) ))')
    if not r.stdout.strip().isdigit():
        return False, 'Kodi non démarré'
    if int(r.stdout.strip()) < 180:
        return False, 'Kodi démarré depuis moins de 3 min'
    if skinvariables_recent():
        return False, 'génération SkinVariables récente'
    return True, 'ok'


# tv-lg-20261222 : TV éteinte par tv-lg.py (page, minuterie, veille auto) : rien à surveiller pendant 12 h au plus. Le drapeau est retiré par
# « tv-lg.py allumer » et dès que tv-lg.py voit la TV allumée (etat ; la minuterie media-tv-veille le lit toutes les 10 min). TV éteinte, la box voit hpd_state=0 (constat du 22/12) : la garde couvre
# surtout les secondes de transition, et une TV en veille réseau qui garderait le HPD.
TV_DRAPEAU = '/var/lib/media-tv-lg/eteinte-volontaire.json'


def tv_eteinte_volontairement():
    try:
        return time.time() - float(json.load(open(TV_DRAPEAU)).get('t', 0)) < 12 * 3600
    except (OSError, ValueError, TypeError, AttributeError):
        return False


# ----------------------------------------------------------------- cycle
DELAI_RESTART_S = 1800


def restart_autorise(e):
    return time.time() - e.get('dernier_redemarrage', 0) >= DELAI_RESTART_S


REPRISE = os.environ.get('BOX_ABSENCE_REPRISE', '/var/lib/media-box-absence/reprise')


def reprise_recente():
    """box-absence-20261224 : la box est revenue d'une pause d'absence il y a moins de 30 min -> jamais de cycle HDMI ni de redémarrage de Kodi."""
    try:
        return time.time() - int(open(REPRISE).read().strip() or 0) < DELAI_RESTART_S
    except (OSError, ValueError):
        return False


def cycle(f=None):
    """f : dictionnaire de fonctions de remplacement (essai). Renvoie la décision (texte)."""
    f = f or {}
    cond = f.get('conditions', conditions); cap = f.get('capture', capture); dormir = f.get('dormir', time.sleep)
    e = etat_lire()
    ok, raison = cond()
    if not ok:
        return fin(e, 'garde : ' + raison)
    c, d = cap()
    if c == 'tv-eteinte':
        return fin(e, 'TV éteinte ou non détectée : rien')
    if c == 'erreur':
        return fin(e, 'capture impossible (%s) : rien' % d)
    if c == 'image':
        return fin(e, 'ok : écran non noir')
    log('premier cliché entièrement noir ; contrôle dans %d s' % ATTENTE_S)
    dormir(ATTENTE_S)
    ok, raison = cond()
    if not ok:
        return fin(e, 'faux positif écarté : %s entre les deux clichés' % raison)
    c, d = cap()
    if c != 'noir':
        return fin(e, 'faux positif écarté : deuxième cliché %s' % c)
    return traiter(e, f)


def fin(e, decision):
    if e.get('derniere_decision') != decision:
        log(decision)
    e['derniere_decision'] = decision
    if not decision.startswith('ECRAN NOIR'):
        e['reportes'] = 0
    etat_ecrire(e)
    return decision


def traiter(e, f):
    cond = f.get('conditions', conditions); cap = f.get('capture', capture); dormir = f.get('dormir', time.sleep)
    action = f.get('action', action_box)
    log('ECRAN NOIR confirmé (deux clichés à %d s, Accueil, hors lecture, hors économiseur) : action immédiate' % ATTENTE_S)
    if SIMULER:
        return 'ECRAN NOIR (simulation : réaffichage léger, cycle du PHY HDMI, ReloadSkin, puis redémarrage de Kodi si encore noir et aucun depuis 30 min ; rien fait)'
    if not (f.get('verrou_pris', verrou_pris))():
        return fin(e, 'ECRAN NOIR : KODI-VERROU pris par un autre travail, rien fait')
    try:
        (f.get('preuves', preuves))()
        ntfy('Écran noir de la box', 'Écran noir confirmé sur l\'Accueil : réaffichage, puis rechargement du skin, puis redémarrage de Kodi si besoin.', 4)
        retour = (f.get('reprise_recente', reprise_recente))()
        for nom, libelle in (('reaffichage', 'réaffichage léger (blank/avmute)'), ('phycycle', 'cycle du PHY HDMI'), ('reloadskin', 'ReloadSkin')):
            if retour and nom == 'phycycle':
                log('étape sautée : cycle du PHY HDMI (box revenue d\'absence il y a moins de 30 min)'); continue
            log('étape : ' + libelle); action(nom); e['dernier_' + nom] = time.time()
            dormir(8)
            ok, raison = cond()
            if not ok:
                return fin(e, 'ECRAN NOIR : après %s, garde non satisfaite (%s), pas de suite' % (libelle, raison))
            c, d = cap()
            if c in ('image', 'tv-eteinte'):
                ntfy('Écran noir résolu', 'Résolu par : %s.' % libelle, 3)
                return fin(e, 'ECRAN NOIR résolu par %s' % nom.upper())
        if retour:
            return fin(e, 'ECRAN NOIR : redémarrage refusé (box revenue d\'absence il y a moins de 30 min)')
        if not restart_autorise(e):
            ntfy('Écran noir : pas de nouveau redémarrage', 'Encore noir mais Kodi a déjà été redémarré par le chien de garde il y a moins de 30 min.', 4)
            return fin(e, 'ECRAN NOIR : redémarrage refusé (déjà un il y a %d min)' % ((time.time() - e['dernier_redemarrage']) // 60))
        ntfy('Écran noir : redémarrage de Kodi', 'Encore noir après réaffichage, cycle PHY et ReloadSkin : systemctl restart kodi (au plus un par 30 min).', 5)
        log('étape : systemctl restart kodi'); e['dernier_redemarrage'] = time.time(); etat_ecrire(e)
        action('restart')
        return fin(e, 'ECRAN NOIR : Kodi redémarré')
    finally:
        (f.get('verrou_rendu', verrou_rendu))()


def preuves():
    """Avant toute action : garde sur la station (lecture seule côté box) le journal noyau des 10 dernières minutes (hdmitx : plugin/plugout, modes), la fin de kodi.log et l'état sysfs HDMI/OSD,
    pour établir la cause au prochain incident (le kodi.log des incidents des 20 et 21/12 avait été écrasé par le redémarrage)."""
    d = '/var/lib/media-ecran-noir/preuves'
    try:
        os.makedirs(d, exist_ok=True)
        r = ssh("journalctl -k --since '-10 min' --no-pager | grep -v -E '^ {20,}|edid: ' | cut -c1-220; echo '== kodi.log (500 dernières lignes)'; tail -n 500 /storage/.kodi/temp/kodi.log; "
                "echo '== sysfs'; for f in hpd_state disp_mode avmute disp_cap; do echo \"-- $f\"; cat /sys/class/amhdmitx/amhdmitx0/$f; done; echo '-- fb0'; cat /sys/class/graphics/fb0/blank; cat /sys/class/graphics/fb0/osd_status 2>&1 | head -20",
                timeout=60)
        fichier = '%s/%s.txt' % (d, time.strftime('%Y%m%d-%H%M%S'))
        open(fichier, 'w').write(r.stdout); os.chmod(fichier, 0o600)
        for ancien in sorted(os.listdir(d))[:-20]:
            os.remove(os.path.join(d, ancien))
        log('preuves gardées :', fichier)
    except Exception as ex:
        log('preuves impossibles :', str(ex)[:80])


def action_box(nom):
    if nom in ('phycycle', 'restart') and reprise_recente():   # box-absence-20261224 : défense en profondeur
        log('action %s refusée : box revenue d\'absence il y a moins de 30 min' % nom); return
    if nom == 'reaffichage':
        # relevé du 22/12 : fb0/blank = 0 et avmute = -1 (« inactif ») en fonctionnement normal ; ces écritures sont donc sans effet si tout va bien
        ssh('echo 0 > /sys/class/graphics/fb0/blank; echo 0 > /sys/class/amhdmitx/amhdmitx0/avmute', timeout=30)
    elif nom == 'phycycle':
        ssh('/usr/bin/hdmi-phy-cycle', timeout=40)
    elif nom == 'reloadskin':
        ssh('kodi-send --action="ReloadSkin()" >/dev/null 2>&1')
    elif nom == 'restart':
        ssh('systemctl restart kodi', timeout=120)


# ----------------------------------------------------------------- essais autonomes
def essai():
    global ETAT, SIMULER
    import tempfile
    ETAT = tempfile.mktemp(); SIMULER = False
    global ntfy
    envoyes = []; ntfy = lambda t, x, p=4: envoyes.append(t)
    def jeu(conds, caps, repos=True, ancien_restart=None, retour=False):
        journal = []; conds = iter(conds); caps = iter(caps)
        if os.path.exists(ETAT): os.remove(ETAT)
        if ancien_restart: etat_ecrire({'dernier_redemarrage': ancien_restart})
        envoyes.clear()
        f = {'preuves': lambda: None, 'conditions': lambda: next(conds), 'capture': lambda: next(caps), 'dormir': lambda s: None, 'repos': lambda: repos,
             'action': journal.append, 'verrou_pris': lambda: True, 'verrou_rendu': lambda: None, 'reprise_recente': lambda: retour}
        return cycle(f), journal
    OK = (True, 'ok'); C = ('image', '')
    N = ('noir', '')
    def verif(nom, cond):
        print(('ok   ' if cond else 'ECHEC'), nom); assert cond, nom
    d, j = jeu([(False, 'lecture en cours')], []);                                  verif('lecture : rien', j == [] and 'lecture' in d)
    d, j = jeu([(False, 'économiseur actif')], []);                                 verif('économiseur : rien', j == [])
    d, j = jeu([OK], [C]);                                                          verif('écran normal : rien', j == [] and 'non noir' in d)
    d, j = jeu([OK], [('tv-eteinte', '')]);                                         verif('TV éteinte : rien', j == [])
    d, j = jeu([OK, OK], [N, C]);                                                   verif('un seul cliché noir : rien', j == [])
    d, j = jeu([OK, (False, 'lecture en cours')], [N]);                             verif('lecture démarrée entre les deux clichés : rien', j == [])
    d, j = jeu([OK, OK, OK], [N, N, C]);                                            verif('noir x2 puis réaffichage suffit : rien d\'autre', j == ['reaffichage'] and 'résolu' in d)
    d, j = jeu([OK, OK, OK, OK, OK], [N, N, N, N, C]);                                     verif('réaffichage insuffisant, ReloadSkin suffit', j == ['reaffichage', 'phycycle', 'reloadskin'] and 'résolu' in d)
    d, j = jeu([OK, OK, OK, OK, OK], [N, N, N, N, N]);                                     verif('encore noir : réaffichage, reloadskin, restart', j == ['reaffichage', 'phycycle', 'reloadskin', 'restart'])
    d, j = jeu([OK, OK, OK, OK, OK], [N, N, N, N, N], ancien_restart=time.time() - 600);   verif('redémarrage il y a 10 min : refusé', j == ['reaffichage', 'phycycle', 'reloadskin'] and 'refusé' in d)
    d, j = jeu([OK, OK, OK, OK, OK], [N, N, N, N, N], ancien_restart=time.time() - 2000);  verif('redémarrage il y a 33 min : autorisé', j == ['reaffichage', 'phycycle', 'reloadskin', 'restart'])
    d, j = jeu([OK, OK, OK, OK], [N, N, N, N], retour=True);                     verif('box revenue d\'absence < 30 min : ni cycle HDMI ni redémarrage', j == ['reaffichage', 'reloadskin'] and 'absence' in d)
    d, j = jeu([OK, OK, (False, 'lecture en cours')], [N, N]);               verif('lecture lancée après le réaffichage : pas de suite', j == ['reaffichage'])
    d, j = jeu([OK, OK, OK], [N, N, ('tv-eteinte', '')]);                           verif('TV éteinte pendant l\'action : considéré résolu', j == ['reaffichage'])
    d, j = jeu([OK, OK, OK], [N, N, C], repos=False);                               verif('écran pas au repos (télécommande) : agit quand même', j == ['reaffichage'])
    print('tous les essais passent'); os.remove(ETAT) if os.path.exists(ETAT) else None


if __name__ == '__main__':
    if '--essai' in sys.argv:
        essai()
    elif '--cycle' in sys.argv or SIMULER:
        d = cycle()
        if SIMULER:
            print('décision (simulation) :', d)
    else:
        print(__doc__); sys.exit(2)
