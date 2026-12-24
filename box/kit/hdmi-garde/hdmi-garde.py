#!/usr/bin/python3
"""hdmi-garde.py : garde « écran noir à l'allumage de la TV » côté box (CoreELEC AM6B+). Posé par scripts/box-hdmi-garde.sh (22/12/2026).
Attente légère : lit hpd_state toutes les 2 s (un petit fichier sysfs, coût nul).
Front montant 0 -> 1 de hpd_state, puis 20 s de CALME (aucun nouveau changement ; TV qui se rétracte = abandon), puis :
  - Kodi ne répond pas OU une lecture est en cours (pause comprise) : AUCUNE action (journal) ;
  - sinon échantillon de fb0 (32 lignes réparties sur la page visible, canaux RGB ; verrou /tmp/fb0.lock, voir fb_noir) : s'il est noir -> /usr/bin/hdmi-phy-cycle, nouvel échantillon 8 s plus tard ;
    encore noir et toujours aucune lecture -> kodi-send ReloadSkin, dernier échantillon 8 s plus tard.
Jamais : redémarrage de Kodi, CEC, écriture hors journal, lecture lancée. Au plus une intervention par 5 min.
Journal court : /storage/.kodi/temp/hdmi-garde.log (tronqué à ~64 Ko). Neutralisation : touch /storage/.config/hdmi-garde.off
Identifiants JSON-RPC lus à la volée dans guisettings.xml de Kodi (rien de recopié). Variables d'essai : HG_* ; --essai : tests autonomes."""
import base64, fcntl, json, os, subprocess, sys, time, urllib.request
import xml.etree.ElementTree as ET

HPD = os.environ.get('HG_HPD', '/sys/class/amhdmitx/amhdmitx0/hpd_state')
FB = os.environ.get('HG_FB', '/sys/class/graphics/fb0')
FBDEV = os.environ.get('HG_FBDEV', '/dev/fb0')
LOCK = os.environ.get('HG_LOCK', '/tmp/fb0.lock')     # même verrou que la station (flock -n /tmp/fb0.lock) : un seul lecteur de fb0 à la fois (incident du 22/12)
LIGNES = int(os.environ.get('HG_LIGNES', '32'))       # nombre de lignes échantillonnées (et non 16 Mo)
OCCUPE = 'occupe'
LOG = os.environ.get('HG_LOG', '/storage/.kodi/temp/hdmi-garde.log')
OFF = os.environ.get('HG_OFF', '/storage/.config/hdmi-garde.off')
GUI = '/storage/.kodi/userdata/guisettings.xml'
PAS = float(os.environ.get('HG_PAS', '2'))
CALME = float(os.environ.get('HG_CALME', '20'))
APRES = float(os.environ.get('HG_APRES', '8'))
COOL = float(os.environ.get('HG_COOL', '300'))
PHY = os.environ.get('HG_PHYCYCLE', '/usr/bin/hdmi-phy-cycle')
KSEND = os.environ.get('HG_KODISEND', '/usr/bin/kodi-send')


def log(*a):
    try:
        if os.path.exists(LOG) and os.path.getsize(LOG) > 65536:
            t = open(LOG, 'rb').read()[-16384:]
            t = t[t.find(b'\n') + 1:]
            open(LOG, 'wb').write(t)
        open(LOG, 'a').write(time.strftime('%F %T ') + ' '.join(str(x) for x in a) + '\n')
    except Exception:
        pass


def hpd():
    try:
        return open(HPD).read().strip()
    except Exception:
        return '?'


def lecture_en_cours():
    """True / False ; None si Kodi ne répond pas (dans le doute : pas d'action)."""
    try:
        r = ET.parse(GUI).getroot()
        def v(i):
            e = r.find(".//setting[@id='%s']" % i)
            return (e.text or '') if e is not None else ''
        port = v('services.webserverport') or '8080'
        user, pw = v('services.webserverusername') or 'kodi', v('services.webserverpassword')
        b = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "Player.GetActivePlayers", "params": {}}).encode()
        h = {"Content-Type": "application/json"}
        if v('services.webserverauthentication') != 'false':
            h["Authorization"] = "Basic " + base64.b64encode((user + ':' + pw).encode()).decode()
        res = json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%s/jsonrpc" % port, b, h), timeout=6))["result"]
        return bool(res)
    except Exception:
        return None


def fb_noir():
    """True si l'échantillon de la page visible de fb0 est entièrement noir (RGB), False sinon, None si illisible, OCCUPE si un autre lecteur tient
    le verrou (cycle sauté, jamais d'attente). Échantillon : LIGNES lignes réparties de haut en bas de la page visible (une lecture de stride octets
    chacune, quelques dizaines de Ko au lieu de 16 Mo : la course du pilote osd est proportionnelle au nombre de vmap)."""
    lk = None
    try:
        lk = open(LOCK, 'a')
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return OCCUPE
        larg, haut = [int(x) for x in open(FB + '/virtual_size').read().strip().split(',')]
        stride = int(open(FB + '/stride').read().strip())
        try:
            yoff = int(open(FB + '/pan').read().strip().split(',')[1])
        except Exception:
            yoff = 0
        page = haut // 2 if haut >= 2160 else haut   # double tampon vertical : 2160 = 2 x 1080
        n = max(1, min(LIGNES, page))
        lignes = sorted(set(int(i * (page - 1) / max(1, n - 1)) for i in range(n)))
        d = b''
        with open(FBDEV, 'rb') as f:
            for y in lignes:
                f.seek((yoff + y) * stride)
                d += f.read(stride)
        if len(d) < stride:
            return None
        # BGRA : on ignore l'alpha ; échantillon d'un octet sur 4 par canal
        return not (d[0::4].strip(b'\0') or d[1::4].strip(b'\0') or d[2::4].strip(b'\0'))
    except Exception:
        return None
    finally:
        if lk is not None:
            lk.close()      # libère le verrou


def traiter(etat):
    """Après front montant et calme. Retourne le texte de décision."""
    lec = lecture_en_cours()
    if lec is None:
        return 'Kodi ne répond pas : aucune action'
    if lec:
        return 'lecture en cours : aucune action'
    n = fb_noir()
    if n == OCCUPE:
        return 'fb0 en cours de lecture par un autre outil (verrou) : cycle sauté'
    if n is None:
        return 'fb0 illisible : aucune action'
    if not n:
        return 'écran non noir : rien à faire'
    if time.time() - etat.get('derniere', 0) < COOL:
        return 'noir mais dernière intervention < %d s : rien' % COOL
    etat['derniere'] = time.time()
    log('fb0 noir, aucune lecture : hdmi-phy-cycle')
    subprocess.run([PHY], timeout=30)
    time.sleep(APRES)
    if lecture_en_cours() is not False:
        return 'après cycle PHY : lecture ou Kodi muet, stop'
    n = fb_noir()
    if n == OCCUPE:
        return 'après cycle PHY : fb0 verrouillé, contrôle sauté'
    if n is False:
        return 'résolu par hdmi-phy-cycle'
    log('toujours noir : ReloadSkin')
    subprocess.run([KSEND, '--action=ReloadSkin'], timeout=20, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(APRES)
    n = fb_noir()
    if n == OCCUPE:
        return 'après ReloadSkin : fb0 verrouillé, contrôle sauté'
    return 'résolu par ReloadSkin' if n is False else 'TOUJOURS NOIR après PHY + ReloadSkin (le chien de garde de la station prend le relais)'


def boucle():
    log('démarrage (hpd=%s)' % hpd())
    prec = hpd(); etat = {}
    while True:
        time.sleep(PAS)
        if os.path.exists(OFF):
            prec = hpd(); continue
        cur = hpd()
        if prec != '1' and cur == '1':
            log('front montant hpd_state, attente de calme %ds' % CALME)
            t0 = time.time(); stable = True
            while time.time() - t0 < CALME:
                time.sleep(PAS)
                if hpd() != '1':
                    stable = False; break
                # tout changement intermédiaire (plugout/plugin rapide) est invisible à 2 s : on revérifie à la fin
            if stable and hpd() == '1':
                log(traiter(etat))
            else:
                log('TV de nouveau absente pendant le calme : abandon')
            cur = hpd()
        prec = cur


def essai():
    import tempfile
    d = tempfile.mkdtemp()
    os.environ['HG_LOG'] = LOG_ = d + '/l.log'
    globals()['LOG'] = LOG_
    fbd = d + '/fb'; os.mkdir(fbd)
    open(fbd + '/virtual_size', 'w').write('4,4'); open(fbd + '/stride', 'w').write('16'); open(fbd + '/pan', 'w').write('0,0')
    globals()['FB'] = fbd; globals()['FBDEV'] = d + '/dev'; globals()['LOCK'] = d + '/fb0.lock'
    open(d + '/dev', 'wb').write(bytes([0, 0, 0, 255]) * 16)
    assert fb_noir() is True, 'noir avec alpha 255 doit rester noir'
    open(d + '/dev', 'wb').write(bytes([0, 0, 0, 255]) * 15 + bytes([0, 0, 9, 255]))
    assert fb_noir() is False, 'un pixel rouge = image'
    # échantillon réparti : un pixel non noir sur la dernière ligne est vu, et seules LIGNES lignes sont lues
    open(d + '/dev', 'wb').write(bytes([0, 0, 0, 255]) * 12 + bytes([0, 0, 0, 255]) * 3 + bytes([7, 0, 0, 255]))
    assert fb_noir() is False, 'pixel bleu sur la dernière ligne'
    open(d + '/dev', 'wb').write(bytes([0, 0, 0, 255]) * 16)
    # verrou pris par un autre lecteur : cycle sauté, aucune attente, aucune lecture
    import fcntl as _f
    autre = open(globals()['LOCK'], 'a'); _f.flock(autre, _f.LOCK_EX | _f.LOCK_NB)
    t0 = time.time(); assert fb_noir() == OCCUPE and time.time() - t0 < 1, 'verrou occupé = saut'
    globals()['lecture_en_cours'] = lambda: False
    assert 'verrou' in traiter({}), 'traiter doit sauter le cycle'
    autre.close()
    assert fb_noir() is True, 'verrou libéré = lecture à nouveau possible'
    open(d + '/dev', 'wb').write(bytes([0, 0, 0, 255]) * 15 + bytes([0, 0, 9, 255]))
    globals()['lecture_en_cours'] = lambda: True
    assert 'lecture' in traiter({})
    globals()['lecture_en_cours'] = lambda: None
    assert 'ne répond pas' in traiter({})
    globals()['lecture_en_cours'] = lambda: False
    assert 'non noir' in traiter({})
    open(d + '/dev', 'wb').write(bytes(64))
    open(d + '/phy', 'w').write('#!/bin/sh\necho phy >> %s/actions\n' % d); os.chmod(d + '/phy', 0o755)
    open(d + '/ks', 'w').write('#!/bin/sh\necho "ks $@" >> %s/actions\n' % d); os.chmod(d + '/ks', 0o755)
    globals()['PHY'] = d + '/phy'; globals()['KSEND'] = d + '/ks'; globals()['APRES'] = 0
    e = {}
    r = traiter(e)
    assert 'TOUJOURS NOIR' in r, r
    assert open(d + '/actions').read().split('\n')[:2] == ['phy', 'ks --action=ReloadSkin']
    assert 'dernière intervention' in traiter(e)
    print('essai : OK (alpha ignoré, échantillon réparti, verrou fb0 occupé = cycle sauté, lecture/Kodi muet = aucune action, escalade PHY puis ReloadSkin, délai de garde)')


if __name__ == '__main__':
    if '--essai' in sys.argv:
        essai()
    else:
        boucle()
