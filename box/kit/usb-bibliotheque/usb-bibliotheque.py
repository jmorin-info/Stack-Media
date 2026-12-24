#!/usr/bin/python3
# usb-bibliotheque : ajoute AUTOMATIQUEMENT à la bibliothèque Kodi tout disque USB monté sous /var/media/<LABEL>
# (CoreELEC 21.3 / Kodi 21, profil « home »), en complément de la bibliothèque de la station (Radarr/Sonarr).
#
# Principe (service systemd « usb-bibliotheque », sondage toutes les 5 s, aucune dépendance hors bibliothèque standard) :
#   1. un dossier non vide apparaît sous /var/media  ->  disque « branché » (stable sur deux sondages) ;
#   2. détection de la disposition : sous-dossiers Films/Movies et/ou Séries/Series/TV  ->  sources
#      « USB <LABEL> – Films » et « USB <LABEL> – Séries » ; sinon UNE source racine : Séries si la majorité des
#      vidéos ressemble à des épisodes (SxxEyy, 1x02, E123…), Films sinon ;
#   3. enregistrement idempotent : lignes de la table `path` de la base vidéo (type de contenu + scrapers TMDb fr copiés
#      des sources de la station, donc actifs tout de suite, sans redémarrer Kodi) et entrées de sources.xml
#      (visibles dans Vidéos > Fichiers au prochain démarrage de Kodi) ; dossiers système (RECYCLE.BIN…) exclus ;
#   4. VideoLibrary.Scan CIBLÉ sur ces seuls dossiers (JSON-RPC TCP 127.0.0.1:9090, sans mot de passe), différé tant qu'une
#      lecture est en cours ou qu'un autre scan tourne ;
#   5. à la déconnexion : RIEN n'est supprimé (ni Clean, ni source, ni ligne de base) ; au rebranchement, nouveau scan
#      ciblé (Kodi saute les dossiers inchangés).
# Les dossiers Extras/bonus sont ignorés par la regexp d'advancedsettings.xml (gérée à part, non touchée ici).
#
# Usage : usb-bibliotheque.py [demon] | simuler | etat | rescan LABEL | oublier LABEL
#   simuler : montre ce qui serait fait pour chaque disque présent, n'écrit RIEN ;
#   oublier : retire d'un disque ses entrées sources.xml + lignes `path` (NE supprime ni films ni fichiers) ; retour arrière de l'enregistrement.
# Variables d'environnement (tests sur la station seulement) : USB_MEDIA, USB_PROFILE, USB_ETAT, USB_JOURNAL, USB_SANS_KODI=1.
import json, os, re, shutil, socket, sqlite3, sys, time, unicodedata, glob
from xml.sax.saxutils import escape

MEDIA = os.environ.get('USB_MEDIA', '/var/media')
PROFIL = os.environ.get('USB_PROFILE', '/storage/.kodi/userdata/profiles/home')
ETAT = os.environ.get('USB_ETAT', '/storage/.config/usb-bibliotheque/etat.json')
JOURNAL = os.environ.get('USB_JOURNAL', '/storage/.claude-usb-biblio.log')
SANS_KODI = os.environ.get('USB_SANS_KODI') == '1'
RPC = ('127.0.0.1', 9090)
SONDAGE = 5
REF_FILMS = 'smb://10.0.0.10/media/movies/'    # lignes `path` dont on copie le scraper (TMDb fr + fanart.tv)
REF_SERIES = 'smb://10.0.0.10/media/tv/'
NOMS_FILMS = {'films', 'film', 'movies', 'movie', 'cinema'}
NOMS_SERIES = {'series', 'serie', 'tv', 'tvshows', 'tv shows', 'tv series', 'shows'}
DOSSIERS_SYSTEME = re.compile(r'^(\$recycle\.bin|system volume information|found\.\d+|lost\+found|\.trash-\d+|\.trashes|'
                              r'\.spotlight-v100|\.fseventsd|@eaDir|recycler|\.android_secure)$', re.I)
EXT_VIDEO = {'.mkv', '.mp4', '.avi', '.m4v', '.mov', '.ts', '.m2ts', '.wmv', '.mpg', '.mpeg', '.iso', '.webm', '.flv'}
RE_EPISODE = re.compile(r'(?i)(\bs\d{1,3}[ ._-]?e\d{1,3}|\b\d{1,2}x\d{2,3}\b|[ ._-]e\d{2,4}[ ._-]|[ ._-]e\d{2,4}$|\bsaison[ ._-]?\d|\bseason[ ._-]?\d)')
RE_BONUS = re.compile(r'(?i)[-._ /\\](extras?|featurettes?|bonus|behind.the.scenes|deleted.scenes|samples?)[/\\]')


def log(msg):
    ligne = time.strftime('%Y-%m-%d %H:%M:%S ') + msg
    print(ligne, flush=True)
    try:
        if os.path.exists(JOURNAL) and os.path.getsize(JOURNAL) > 200_000:
            os.replace(JOURNAL, JOURNAL + '.1')
        with open(JOURNAL, 'a', encoding='utf-8') as f:
            f.write(ligne + '\n')
    except OSError:
        pass


def norm(nom):
    s = unicodedata.normalize('NFKD', nom).encode('ascii', 'ignore').decode().lower().strip()
    return re.sub(r'\s+', ' ', s)


# ------------------------------------------------------------------ détection
def disques_presents():
    """Dossiers non vides de /var/media (un point de montage démonté est retiré ou vide)."""
    res = {}
    try:
        for e in os.scandir(MEDIA):
            if e.is_dir(follow_symlinks=False) or e.is_symlink():
                try:
                    if any(True for _ in os.scandir(e.path)):
                        res[e.name] = e.path
                except OSError:
                    pass
    except OSError:
        pass
    return res


def compter_videos(racine, limite=4000, profondeur=3):
    """(vidéos, épisodes) jusqu'à 3 niveaux, hors dossiers système et bonus."""
    n = ep = vus = 0
    base = racine.rstrip('/').count('/')
    for dp, dns, fns in os.walk(racine):
        dns[:] = [d for d in dns if not DOSSIERS_SYSTEME.match(d) and not d.startswith('.')]
        if dp.count('/') - base >= profondeur:
            dns[:] = []
        for fn in fns:
            vus += 1
            if os.path.splitext(fn)[1].lower() in EXT_VIDEO and not RE_BONUS.search('/' + os.path.relpath(os.path.join(dp, fn), racine)):
                n += 1
                if RE_EPISODE.search(fn) or RE_EPISODE.search(os.path.basename(dp) + '/'):
                    ep += 1
        if vus > limite:
            break
    return n, ep


def plan_disque(label, chemin):
    """Liste de sources à enregistrer : [{'nom','chemin','contenu'}] + dossiers système à exclure."""
    sous = {}
    try:
        for e in os.scandir(chemin):
            if e.is_dir():
                sous.setdefault(norm(e.name), e.name)
    except OSError:
        pass
    sources, note = [], ''
    films = next((sous[k] for k in sous if k in NOMS_FILMS), None)
    series = next((sous[k] for k in sous if k in NOMS_SERIES), None)
    if films:
        sources.append({'nom': f'USB {label} – Films', 'chemin': f'{chemin}/{films}/', 'contenu': 'movies'})
    if series:
        sources.append({'nom': f'USB {label} – Séries', 'chemin': f'{chemin}/{series}/', 'contenu': 'tvshows'})
    if not sources:
        n, ep = compter_videos(chemin)
        serie = n > 0 and ep * 100 >= 60 * n
        note = f'racine : {n} vidéos dont {ep} épisodes -> {"Séries" if serie else "Films"}'
        sources.append({'nom': f'USB {label} – ' + ('Séries' if serie else 'Films'), 'chemin': chemin + '/',
                        'contenu': 'tvshows' if serie else 'movies'})
    exclus = sorted(d for d in sous.values() if DOSSIERS_SYSTEME.match(d))
    return sources, exclus, note


# ------------------------------------------------------------------ base vidéo et sources.xml
def chemin_base():
    c = sorted(glob.glob(os.path.join(PROFIL, 'Database', 'MyVideos*.db')),
               key=lambda p: int(re.findall(r'(\d+)\.db$', p)[0]) if re.findall(r'(\d+)\.db$', p) else 0)
    return c[-1] if c else None


def connexion():
    p = chemin_base()
    if not p:
        raise RuntimeError('base vidéo introuvable')
    con = sqlite3.connect(p, timeout=30)
    con.execute('pragma busy_timeout=30000')
    return con


def reference(con, contenu):
    ref = REF_FILMS if contenu == 'movies' else REF_SERIES
    cols = 'strContent,strScraper,scanRecursive,useFolderNames,strSettings,noUpdate,allAudio'
    r = con.execute(f'select {cols} from path where strPath=?', (ref,)).fetchone()
    if not r or not r[1]:
        r = con.execute(f'select {cols} from path where strContent=? and strScraper<>"" order by idPath limit 1', (contenu,)).fetchone()
    return dict(zip(cols.split(','), r)) if r and r[1] else None


def enregistrer_base(con, sources, exclus, chemin_disque, ecrire=True):
    actions = []
    colonnes = {r[1] for r in con.execute('pragma table_info(path)')}
    for s in sources:
        ref = reference(con, s['contenu'])
        if not ref:
            actions.append(f'ERREUR : scraper de référence introuvable pour {s["contenu"]} (aucune source de la station)')
            continue
        row = con.execute('select idPath,strContent,strScraper from path where strPath=?', (s['chemin'],)).fetchone()
        if row is None:
            actions.append(f'path + {s["chemin"]} ({s["contenu"]})')
            if ecrire:
                val = dict(ref, strPath=s['chemin'], exclude=0)
                if 'dateAdded' in colonnes:
                    val['dateAdded'] = time.strftime('%Y-%m-%d %H:%M:%S')
                con.execute(f'insert into path ({",".join(val)}) values ({",".join("?" * len(val))})', list(val.values()))
        elif not row[1] or not row[2]:          # ligne existante sans contenu (ex. disque retiré à la main) : on la remplit
            actions.append(f'path ~ {s["chemin"]} (contenu rétabli : {s["contenu"]})')
            if ecrire:
                con.execute('update path set strContent=?,strScraper=?,scanRecursive=?,useFolderNames=?,strSettings=?,noUpdate=?,allAudio=?,exclude=0 where idPath=?',
                            (ref['strContent'], ref['strScraper'], ref['scanRecursive'], ref['useFolderNames'], ref['strSettings'], ref['noUpdate'], ref['allAudio'], row[0]))
        elif row[1] != s['contenu']:
            actions.append(f'path = {s["chemin"]} : contenu « {row[1]} » choisi à la main, conservé')
    if any(s['chemin'] == chemin_disque + '/' for s in sources):    # source racine : exclure les dossiers système
        for d in exclus:
            p = f'{chemin_disque}/{d}/'
            if con.execute('select 1 from path where strPath=?', (p,)).fetchone() is None:
                actions.append(f'path exclu {p}')
                if ecrire:
                    val = {'strPath': p, 'strContent': '', 'strScraper': '', 'scanRecursive': 0, 'useFolderNames': 0, 'strSettings': '', 'noUpdate': 0, 'exclude': 1}
                    if 'dateAdded' in colonnes:
                        val['dateAdded'] = time.strftime('%Y-%m-%d %H:%M:%S')
                    con.execute(f'insert into path ({",".join(val)}) values ({",".join("?" * len(val))})', list(val.values()))
    if ecrire:
        con.commit()
    return actions


def enregistrer_sources_xml(sources, ecrire=True):
    f = os.path.join(PROFIL, 'sources.xml')
    try:
        txt = open(f, encoding='utf-8').read()
    except OSError:
        txt = None
    actions, nouveau = [], ''
    for s in sources:
        if txt is not None and f'>{escape(s["chemin"])}</path>' in txt:
            continue
        actions.append(f'sources.xml + {s["nom"]}')
        nouveau += (f'        <source>\n            <name>{escape(s["nom"])}</name>\n'
                    f'            <path pathversion="1">{escape(s["chemin"])}</path>\n'
                    f'            <allowsharing>true</allowsharing>\n        </source>\n')
    if nouveau and ecrire:
        if txt is None:
            txt = '<?xml version="1.0" encoding="utf-8"?>\n<sources>\n    <video>\n        <default pathversion="1" />\n    </video>\n</sources>\n'
        if '</video>' not in txt:
            actions.append('sources.xml : balise </video> absente, non modifié')
            return actions
        sauv = os.path.join(os.path.dirname(ETAT), 'sauvegardes')
        os.makedirs(sauv, exist_ok=True)
        shutil.copy2(f, os.path.join(sauv, 'sources.xml.' + time.strftime('%Y%m%d-%H%M%S'))) if os.path.exists(f) else None
        for old in sorted(glob.glob(os.path.join(sauv, 'sources.xml.*')))[:-10]:
            os.remove(old)
        txt = txt.replace('    </video>', nouveau + '    </video>', 1)
        tmp = f + '.usb-new'
        with open(tmp, 'w', encoding='utf-8') as fh:
            fh.write(txt)
        os.chmod(tmp, 0o644)
        os.replace(tmp, f)
    return actions


# ------------------------------------------------------------------ JSON-RPC (TCP 9090, local, sans authentification)
class Rpc:
    def __init__(self):
        self.s = socket.create_connection(RPC, timeout=10)
        self.buf, self.n = b'', 0

    def appel(self, methode, params=None, delai=30):
        self.n += 1
        req = {'jsonrpc': '2.0', 'id': self.n, 'method': methode}
        if params:
            req['params'] = params
        self.s.sendall(json.dumps(req).encode())
        fin = time.time() + delai
        dec = json.JSONDecoder()
        while time.time() < fin:
            txt = self.buf.decode('utf-8', 'ignore')
            while txt.strip():
                try:
                    obj, idx = dec.raw_decode(txt.lstrip())
                except ValueError:
                    break
                txt = txt.lstrip()[idx:]
                self.buf = txt.encode()
                if obj.get('id') == self.n:
                    if 'error' in obj:
                        raise RuntimeError(f'{methode} : {obj["error"].get("message")}')
                    return obj.get('result')
            self.s.settimeout(max(0.5, fin - time.time()))
            try:
                d = self.s.recv(65536)
            except socket.timeout:
                break
            if not d:
                raise ConnectionError('JSON-RPC fermé')
            self.buf += d
        raise TimeoutError(f'{methode} : pas de réponse')

    def fermer(self):
        try:
            self.s.close()
        except OSError:
            pass


def kodi_pret():
    """(rpc, raison) : rpc si Kodi répond, ne joue rien et ne scanne pas ; sinon None et la raison."""
    if SANS_KODI:
        return None, 'USB_SANS_KODI'
    try:
        r = Rpc()
        r.appel('JSONRPC.Ping', delai=5)
    except Exception as e:
        return None, f'Kodi injoignable ({e})'
    try:
        if r.appel('Player.GetActivePlayers'):
            r.fermer()
            return None, 'lecture en cours'
        if r.appel('XBMC.GetInfoBooleans', {'booleans': ['Library.IsScanningVideo']}).get('Library.IsScanningVideo'):
            r.fermer()
            return None, 'scan en cours'
    except Exception as e:
        r.fermer()
        return None, f'Kodi : {e}'
    return r, ''


def scanner(r, dossiers):
    for d in dossiers:
        log(f'  scan ciblé : {d}')
        r.appel('VideoLibrary.Scan', {'directory': d, 'showdialogs': False})
        time.sleep(3)
        fin = time.time() + 3600
        while time.time() < fin:
            if not r.appel('XBMC.GetInfoBooleans', {'booleans': ['Library.IsScanningVideo']}).get('Library.IsScanningVideo'):
                break
            time.sleep(3)


def compte(con, chemin):
    n_f = con.execute('select count(*) from movie m join files f on f.idFile=m.idFile join path p on p.idPath=f.idPath where substr(p.strPath,1,length(?))=?', (chemin, chemin)).fetchone()[0]
    n_e = con.execute('select count(*) from episode e join files f on f.idFile=e.idFile join path p on p.idPath=f.idPath where substr(p.strPath,1,length(?))=?', (chemin, chemin)).fetchone()[0]
    return n_f, n_e


# ------------------------------------------------------------------ état
def etat_lire():
    try:
        return json.load(open(ETAT, encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def etat_ecrire(e):
    os.makedirs(os.path.dirname(ETAT), exist_ok=True)
    tmp = ETAT + '.new'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(e, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ETAT)


def enregistrer(label, chemin, ecrire=True):
    """Enregistrement idempotent d'un disque ; renvoie (sources, actions)."""
    sources, exclus, note = plan_disque(label, chemin)
    actions = [note] if note else []
    if ecrire:
        con = connexion()
        try:
            actions += enregistrer_base(con, sources, exclus, chemin)
        finally:
            con.close()
        actions += enregistrer_sources_xml(sources)
    else:
        try:
            con = connexion()
            actions += enregistrer_base(con, sources, exclus, chemin, ecrire=False)
            con.close()
        except Exception as e:
            actions.append(f'base non lue ({e})')
        actions += enregistrer_sources_xml(sources, ecrire=False)
    return sources, actions


def traiter(label, chemin, etat):
    sources, actions = enregistrer(label, chemin)
    for a in actions:
        log(f'  {a}')
    e = etat.setdefault(label, {})
    e['sources'] = [s['chemin'] for s in sources]
    e['contenus'] = [s['contenu'] for s in sources]
    e['vu'] = time.strftime('%Y-%m-%d %H:%M:%S')
    etat_ecrire(etat)
    return sources


def finir_scan(label, sources, etat):
    r, raison = kodi_pret()
    if not r:
        return raison
    try:
        con = connexion()
        avant = [compte(con, s['chemin']) for s in sources]
        con.close()
        scanner(r, [s['chemin'] for s in sources])
        con = connexion()
        apres = [compte(con, s['chemin']) for s in sources]
        con.close()
        nf = sum(a[0] for a in apres) - sum(a[0] for a in avant)
        ne = sum(a[1] for a in apres) - sum(a[1] for a in avant)
        log(f'  scan terminé : +{nf} films, +{ne} épisodes (total {sum(a[0] for a in apres)} films, {sum(a[1] for a in apres)} épisodes)')
        etat[label]['dernier_scan'] = time.strftime('%Y-%m-%d %H:%M:%S')
        etat_ecrire(etat)
        try:
            r.appel('GUI.ShowNotification', {'title': f'Disque USB {label}', 'message': f'{sum(a[0] for a in apres)} films, {sum(a[1] for a in apres)} épisodes', 'displaytime': 6000})
        except Exception:
            pass
        return ''
    except Exception as e:
        return f'scan : {e}'
    finally:
        r.fermer()


def demon():
    log('usb-bibliotheque démarré')
    etat = etat_lire()
    precedent, stable, a_scanner, reessai = set(), {}, {}, {}
    while True:
        try:
            now = disques_presents()
            for label in list(precedent - set(now)):
                log(f'disque retiré : {label} (rien n\'est supprimé de la bibliothèque)')
            for label, chemin in now.items():
                if label in precedent:
                    continue
                stable[label] = stable.get(label, 0) + 1
                if stable[label] < 2 or time.time() < reessai.get(label, 0):
                    continue
                log(f'disque branché : {label}')
                try:
                    a_scanner[label] = traiter(label, chemin, etat)
                    precedent.add(label)
                except Exception as e:
                    log(f'  échec enregistrement {label} : {e} (nouvel essai dans 60 s)')
                    reessai[label] = time.time() + 60
            for label in list(stable):
                if label not in now:
                    stable.pop(label)
                    precedent.discard(label)
                    a_scanner.pop(label, None)
            for label in list(a_scanner):
                if time.time() < reessai.get(label, 0):
                    continue
                raison = finir_scan(label, a_scanner[label], etat)
                if raison:
                    if raison not in ('USB_SANS_KODI',):
                        log(f'  scan de {label} différé : {raison}')
                    reessai[label] = time.time() + 30
                else:
                    a_scanner.pop(label)
        except Exception as e:
            log(f'erreur boucle : {e}')
        time.sleep(SONDAGE)


def commande_oublier(label):
    chemin = f'{MEDIA}/{label}'
    etat = etat_lire()
    chemins = list(etat.get(label, {}).get('sources', [])) or [chemin + '/', chemin + '/Films/', chemin + '/Séries/']
    con = connexion()
    n = con.execute('delete from path where substr(strPath,1,length(?))=? and idPath not in (select idPath from files) and idPath not in (select idPath from tvshowlinkpath)', (chemin + '/', chemin + '/')).rowcount
    con.commit()
    con.close()
    f = os.path.join(PROFIL, 'sources.xml')
    txt = open(f, encoding='utf-8').read()
    avant = txt
    txt = re.sub(r'[ \t]*<source>\s*<name>USB ' + re.escape(escape(label)) + r' – [^<]*</name>.*?</source>\n', '', txt, flags=re.S)
    if txt != avant:
        shutil.copy2(f, os.path.join(os.path.dirname(ETAT), 'sauvegardes', 'sources.xml.avant-oublier-' + time.strftime('%Y%m%d-%H%M%S')))
        open(f + '.usb-new', 'w', encoding='utf-8').write(txt)
        os.replace(f + '.usb-new', f)
    etat.pop(label, None)
    etat_ecrire(etat)
    log(f'oublié : {label} ({n} lignes path sans fichier retirées, sources.xml {"modifié" if txt != avant else "inchangé"}) ; films et épisodes déjà dans la bibliothèque non touchés')


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'demon'
    if cmd == 'demon':
        demon()
    elif cmd == 'simuler':
        for lab, ch in disques_presents().items():
            print(f'== {lab} ({ch})')
            _, acts = enregistrer(lab, ch, ecrire=False)
            for a in acts:
                print('  ', a)
            print('   sources :', [(s['nom'], s['chemin'], s['contenu']) for s in plan_disque(lab, ch)[0]])
    elif cmd == 'etat':
        print(json.dumps(etat_lire(), ensure_ascii=False, indent=1))
        print('présents :', list(disques_presents()))
    elif cmd == 'rescan' and len(sys.argv) == 3:
        et = etat_lire()
        ch = f'{MEDIA}/{sys.argv[2]}'
        src = traiter(sys.argv[2], ch, et)
        print(finir_scan(sys.argv[2], src, et) or 'scan terminé')
    elif cmd == 'oublier' and len(sys.argv) == 3:
        commande_oublier(sys.argv[2])
    else:
        sys.exit('usage : usb-bibliotheque.py [demon|simuler|etat|rescan LABEL|oublier LABEL]')
