#!/usr/bin/env python3
# box-restauration-test.py : test de restauration « à blanc » de la dernière sauvegarde de la box AM6B+ (CoreELEC / Kodi 21).
# Tout se passe sur la STATION : rien n'est lu ni écrit sur la box (sauf, avec --kodi, deux appels JSON-RPC en lecture « Get* »).
#
#   box-restauration-test.py --simuler   [--archive CHEMIN] [--kodi]   test complet, AUCUNE écriture hors du dossier temporaire /dev/shm
#   box-restauration-test.py --appliquer [--archive CHEMIN] [--kodi]   idem + état écrit dans $MEDIA_BOX_ETAT/box-restauration.etat (600)
#
# Étapes : 0) verrou de sauvegarde-box.sh ($MEDIA_BOX_ETAT/.verrou-box) pris en lecture partagée ; attente bornée
#             (MEDIA_BOX_VERROU_ATTENTE, 600 s par défaut) ; sauvegarde toujours en cours au-delà : test REPORTÉ (code 0, état non écrit)
#          1) choix de l'archive (la plus récente des deux destinations de sauvegarde-box.sh, ou --archive) ; les deux copies
#             pool / NVMe sont contrôlées par « sha256sum -c » chacune (et leurs sommes comparées)
#          2) intégrité : somme sha256, zstd -t, liste tar lue en entier, chemins sûrs, parcours des en-têtes tar jusqu'aux
#             deux blocs nuls de fin (une archive coupée entre deux fichiers est un ÉCHEC), pièces que sauvegarde-box.sh
#             exige (ANCRES, MyVideos du profil home, .cache/connman, sans Thumbnails) + .cache/ssh, comparaison avec l'archive
#             de référence (nombre d'entrées, taille décompressée, fichiers de /flash), taille plausible (médiane des précédentes)
#             Références : toujours les archives des destinations officielles (DEST2 puis DEST), jamais les voisines d'un --archive.
#          3) extraction complète dans /dev/shm (700) si la place libre couvre la taille décompressée connue ; contrôle des pièces :
#             profiles.xml, guisettings.xml, sources.xml (au moins une source vidéo dans le profil actif), advancedsettings.xml,
#             bases *.db de chaque profil (taille plancher, tables attendues, PRAGMA integrity_check, MyVideos + Addons dans chaque
#             dossier Database, comptes films / séries / épisodes), skin actif, add-ons maison du kit, .config, connman, clés SSH, /flash
#             Liens symboliques résolus après extraction : sur les pièces contrôlées, seuls les liens relatifs internes sont admis ;
#             tout autre lien est retiré avant analyse (jamais suivi). Ancres non vides. Sources smb:// => passwords.xml exigé.
#             Comptes plancher (MyVideos files/path, Addons installed) comparés à l'archive de référence.
#          4) nettoyage du dossier temporaire (toujours, même en cas d'erreur, d'exception imprévue ou de signal) ; au démarrage,
#             purge des dossiers box-restau.* laissés par un passage tué. Taille décompressée plafonnée avant extraction.
# Verdict : OK (0), OK AVEC RÉSERVES (0, avertissements), REPORTÉ (0, sauvegarde en cours), ÉCHEC (1) ; usage (2).
# Un ÉCHEC déclenche OnFailure= (ntfy) dans l'unité systemd.
# Les fichiers de l'archive contiennent des secrets (passwords.xml, connman, clés SSH, sources SMB) : ils sont analysés, jamais affichés.
# Variables : MEDIA_BOX_DEST, MEDIA_BOX_DEST2, MEDIA_BOX_ETAT (mêmes défauts que sauvegarde-box.sh), MEDIA_BOX_KIT (kit des add-ons maison),
#             MEDIA_BOX_VERROU_ATTENTE (secondes).
import json, os, re, shutil, signal, sqlite3, stat, statistics, subprocess, sys, tempfile, time, traceback, base64, fcntl, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

PILE = Path("/srv/media-stack")
DEST = Path(os.environ.get("MEDIA_BOX_DEST", "/srv/media/library/.sauvegardes-box"))
DEST2 = Path(os.environ.get("MEDIA_BOX_DEST2", "/var/lib/media-sauvegardes/box"))
ETAT = Path(os.environ.get("MEDIA_BOX_ETAT", "/var/lib/media-bilan"))
KIT = Path(os.environ.get("MEDIA_BOX_KIT", str(PILE / "plan/am6b/kit")))
TAILLE_MIN = 5 * 1024 * 1024          # en dessous : archive certainement tronquée (la normale est ≈ 20 Mo)
RATIO_MIN, RATIO_MAX = 0.6, 1.6       # taille / médiane des archives précédentes
ENTREES_RATIO_MIN = 0.85              # nombre d'entrées / archive de référence en dessous duquel l'archive est jugée incomplète
BRUT_RATIO_MIN = 0.70                 # taille décompressée / archive de référence en dessous de laquelle l'archive est jugée incomplète
BRUT_RATIO_MAX = 3.0                  # au-dessus : archive gonflée, extraction refusée (la normale est ≈ 1,0)
BRUT_MAX_SANS_REF = 4 * 1024 ** 3     # plafond absolu de la taille décompressée quand aucune référence n'est disponible
PLANCHER_RATIO = 0.5                  # comptes (files, path, add-ons installés) / archive de référence en dessous desquels la base est jugée vidée
PURGE_ANCIEN_FORMAT = 6 * 3600        # dossiers box-restau.XXXX sans PID (ancienne version) purgés au-delà de cet âge
BAISSE_MAX = 0.20                     # baisse du nombre de films par rapport au test précédent au-delà de laquelle on avertit
SHM_MARGE = 1.10, 256 * 1024 ** 2     # place exigée dans /dev/shm : 1,1 × l'emprise estimée + 256 Mo
SKINS_SYSTEME = re.compile(r"^skin\.(estuary|estouchy|cpm\.estuary)$")   # skins fournis par l'image CoreELEC (/usr/share/kodi/addons)
NOM_ARCHIVE = re.compile(r"^box-\d{8}-\d{6}\.tar\.zst$")
UD = "storage/.kodi/userdata"
# pièces que sauvegarde-box.sh (controler) juge bloquantes, reprises telles quelles
ANCRES = ("storage/.kodi/userdata/profiles.xml", "storage/.kodi/userdata/profiles/home/guisettings.xml", "storage/.config/autostart.sh",
          "storage/.config/connman_main.conf", "flash/config.ini", "flash/dtb.img")
MYVIDEOS_HOME = re.compile(r"^storage/\.kodi/userdata/profiles/home/Database/MyVideos[0-9]*\.db$")
# bases de Kodi : tables attendues (relevées sur Kodi 21 : MyVideos131, Addons33, Epg16, TV46, ViewModes6, MyMusic83)
TABLES_KODI = {
    "MyVideos": {"version", "movie", "tvshow", "episode", "files", "path"},
    "Addons": {"version", "addons", "installed", "repo"},
    "Epg": {"version", "epg", "epgtags"},
    "TV": {"version", "channels", "channelgroups"},
    "ViewModes": {"version", "view"},
    "MyMusic": {"version", "song", "album", "artist"},
}
TAILLE_MIN_BASE = 8192                # une base Kodi réelle fait au moins 5 pages de 4 Ko (ViewModes : 20 Ko)
BASES_PAR_PROFIL = ("MyVideos", "Addons")   # présentes dans chaque dossier Database (maître et profils à bibliothèque propre)
try:
    VERROU_ATTENTE = max(0, int(os.environ.get("MEDIA_BOX_VERROU_ATTENTE", "600")))
except ValueError:
    VERROU_ATTENTE = 600
NICE = ["nice", "-n19", "ionice", "-c3"]
# pièces contrôlées : seuls des liens RELATIFS résolus DANS l'archive y sont admis (ex. profiles/enfants -> ../home)
ZONE_CONTROLEE = ("storage/.kodi/", "storage/.cache/", "flash/")
# liens absolus légitimes de la box : activation d'unités systemd (cible /storage/.config/system.d/<unité> présente dans l'archive)
LIEN_WANTS = re.compile(r"^storage/\.config/system\.d/[^/]+\.wants/[^/]+$")
NUL = b"\0" * 512

ok_n = avert_n = echec_n = 0
TMP = None
RACINE = None                         # dossier d'extraction (chemin réel) : aucune analyse ne lit hors de lui
REF = None                            # archive de référence retenue par comparer_reference (chemin) ou None


def log(niveau, msg):
    global ok_n, avert_n, echec_n
    if niveau == "OK": ok_n += 1
    elif niveau == "AVERT": avert_n += 1
    elif niveau == "ECHEC": echec_n += 1
    print("[%s] %-5s %s" % (time.strftime("%d/%m %H:%M:%S"), niveau, msg), flush=True)


def info(msg): log("INFO", msg)


def h(n):
    for u in ("o", "Ko", "Mo", "Go"):
        if n < 1024 or u == "Go": return ("%.1f %s" % (n, u)) if u != "o" else "%d o" % n
        n /= 1024


def nettoyer(*_):
    global TMP
    if TMP and Path(TMP).exists():
        shutil.rmtree(TMP, ignore_errors=True)
        TMP = None
    if _:  # appelé par un signal
        print("interrompu : dossier temporaire supprimé", file=sys.stderr); sys.exit(1)


def purger_anciens():
    """Supprime les dossiers /dev/shm/box-restau.* laissés par un passage tué (SIGKILL, OOM) : nom box-restau.<PID>.xxxx dont le
    processus n'existe plus, ou ancien format sans PID vieux de plus de PURGE_ANCIEN_FORMAT. Jamais un lien, jamais un dossier non root."""
    for d in Path("/dev/shm").glob("box-restau.*"):
        try:
            st = os.lstat(d)
            if not stat.S_ISDIR(st.st_mode) or st.st_uid != 0: continue
            m = re.match(r"^box-restau\.(\d+)\.", d.name)
            if m:
                pid = int(m.group(1))
                if pid == os.getpid(): continue
                try:
                    if b"box-restauration" in Path("/proc/%d/cmdline" % pid).read_bytes(): continue   # passage en cours
                except OSError:
                    pass
            elif time.time() - st.st_mtime < PURGE_ANCIEN_FORMAT:
                continue
            shutil.rmtree(d, ignore_errors=True)
            info("dossier %s laissé par un passage interrompu : supprimé" % d.name)
        except OSError:
            continue


def lancer(cmd, **kw):
    # nice/ionice idle : la bibliothèque peut être lue par la box au même moment
    return subprocess.run(NICE + cmd, capture_output=True, **kw)


def lire_env(fichier, cle):
    try:
        for l in (PILE / "secrets" / fichier).read_text(errors="replace").splitlines():
            if l.startswith(cle + "="): return l.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def lire_etat(nom):
    try:
        return dict(l.split("=", 1) for l in (ETAT / nom).read_text().splitlines() if "=" in l)
    except OSError:
        return {}


# ------------------------------------------------------------------ 0. verrou partagé avec sauvegarde-box.sh
def prendre_verrou():
    """Verrou de sauvegarde-box.sh (flock exclusif sur $ETAT/.verrou-box) pris en PARTAGÉ, fichier ouvert en lecture seule
    (rien n'est créé ni écrit). Renvoie (descripteur, pris). Tant qu'on le tient, une sauvegarde qui démarre se reporte d'elle-même."""
    v = ETAT / ".verrou-box"
    try:
        fd = os.open(str(v), os.O_RDONLY)
    except FileNotFoundError:
        info("verrou %s absent (aucune sauvegarde n'a encore tourné ici) : test sans verrou" % v); return None, True
    fin = time.time() + VERROU_ATTENTE
    annonce = False
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            info("verrou de sauvegarde-box.sh pris en lecture partagée%s" % (" (après attente)" if annonce else ""))
            return fd, True
        except BlockingIOError:
            if not annonce:
                info("une sauvegarde de la box tient le verrou %s : attente au plus %d s" % (v, VERROU_ATTENTE)); annonce = True
            reste = fin - time.time()
            if reste <= 0:
                os.close(fd); return None, False
            time.sleep(min(5.0, max(0.2, reste)))


# ------------------------------------------------------------------ 1. choix de l'archive
def archives(d):
    return sorted(p for p in d.glob("box-*.tar.zst") if NOM_ARCHIVE.match(p.name)) if d.is_dir() else []


def somme_ok(c):
    """sha256sum -c réel sur une copie (et texte de la somme, pour comparer les copies)."""
    s = Path(str(c) + ".sha256")
    if not s.is_file(): return False, None
    r = lancer(["sha256sum", "-c", "--quiet", s.name], cwd=str(c.parent))
    t = s.read_text(errors="replace").split()[:1]
    return r.returncode == 0, (t[0] if t else None)


def copies(nom):
    """Les deux copies (pool, NVMe) d'une archive : chacune vérifiée par sha256sum -c, sommes comparées."""
    c1, c2 = DEST / nom, DEST2 / nom
    if not (c1.is_file() and c2.is_file()):
        log("AVERT", "l'archive %s n'existe que sur une destination (%s)" % (nom, "pool" if c1.is_file() else "NVMe")); return
    ok1, s1 = somme_ok(c1)
    ok2, s2 = somme_ok(c2)
    if ok1 and ok2 and s1 == s2:
        log("OK", "copies pool et NVMe vérifiées une à une par sha256sum -c, sommes identiques")
    else:
        log("ECHEC", "copies pool / NVMe de %s : pool %s, NVMe %s, sommes %s" % (
            nom, "conforme" if ok1 else "INVALIDE", "conforme" if ok2 else "INVALIDE", "identiques" if s1 == s2 else "DIFFÉRENTES"))


def references(nom, exclure):
    """Archives antérieures des destinations OFFICIELLES (NVMe d'abord, toujours écrite ; sinon pool)."""
    for d in (DEST2, DEST):
        l = [p for p in archives(d) if p.name < nom and p.resolve() != exclure]
        if l: return l
    return []


def choisir(arg):
    if arg:
        a = Path(arg).resolve()
        if not a.is_file(): log("ECHEC", "archive introuvable : %s" % a); return None, []
        officielles = {DEST.resolve(), DEST2.resolve()}
        if a.parent in officielles:
            copies(a.name)
        else:
            info("archive hors des destinations de sauvegarde : références prises dans %s / %s (pas dans son dossier)" % (DEST2, DEST))
        prec = references(a.name, a)
    else:
        l1, l2 = archives(DEST), archives(DEST2)
        if not l1 and not l2: log("ECHEC", "aucune archive dans %s ni %s" % (DEST, DEST2)); return None, []
        if not l1: log("AVERT", "aucune archive sur le pool (%s) : pool non monté ou copie absente" % DEST)
        if not l2: log("AVERT", "aucune archive sur le NVMe (%s)" % DEST2)
        der = max([p.name for p in l1 + l2])
        a = next(p for p in l1 + l2 if p.name == der)
        if l1 and l2: copies(der)
        prec = [p for p in (l2 if a.parent == DEST2 else l1) if p.name < der]
    age = (time.time() - a.stat().st_mtime) / 86400
    (log("AVERT", "dernière archive vieille de %.0f jours (attendu : hebdomadaire)" % age) if age > 9
     else info("archive testée : %s (%s, il y a %.1f j)" % (a, h(a.stat().st_size), age)))
    return a, prec


# ------------------------------------------------------------------ 2. intégrité
def num_tar(f):
    if f[:1] and f[0] & 0x80: return int.from_bytes(bytes([f[0] & 0x7f]) + f[1:], "big")   # base 256 (GNU)
    s = f.split(b"\0", 1)[0].strip(b" \0")
    return int(s, 8) if s else 0


def parcourir_tar(a):
    """Parcourt le tar décompressé en-tête par en-tête, sans rien garder des données (seulement les noms).
    Renvoie {entrees, brut (octets des fichiers), emprise (estimation sur disque), noms, fin} ; fin = None si le tar se termine
    proprement par ses deux blocs nuls (suivis de zéros seulement), sinon le motif. GNU tar, lui, ne signale pas leur absence."""
    res = {"entrees": 0, "brut": 0, "emprise": 0, "noms": set(), "fin": None, "speciaux": [], "liens_physiques": []}
    p = subprocess.Popen(NICE + ["zstd", "-dcq", str(a)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    f = p.stdout
    pos, nom_long, lien_long = 0, None, None

    def sauter(n):
        while n > 0:
            b = f.read(min(n, 1 << 20))
            if not b: return False
            n -= len(b)
        return True
    try:
        while True:
            hd = f.read(512)
            if not hd:
                res["fin"] = "flux terminé sans les deux blocs nuls de fin du tar (archive coupée entre deux fichiers)"; break
            if len(hd) < 512:
                res["fin"] = "flux terminé au milieu d'un en-tête tar (octet %d)" % pos; break
            if hd == NUL:
                b2 = f.read(512)
                if b2 != NUL:
                    res["fin"] = "un seul bloc nul de fin du tar (fin incomplète)" if len(b2) < 512 else "bloc non nul après un bloc nul (octet %d)" % (pos + 512)
                    break
                while True:
                    r = f.read(1 << 20)
                    if not r: break
                    if r.count(0) != len(r): res["fin"] = "données après les blocs de fin du tar"; break
                break
            if num_tar(hd[148:156]) != sum(hd[:148]) + 256 + sum(hd[156:]):
                res["fin"] = "en-tête tar corrompu (somme de contrôle) à l'octet %d" % pos; break
            t, sz = hd[156:157], num_tar(hd[124:136])
            pad = (sz + 511) // 512 * 512
            pos += 512 + pad
            if t in (b"L", b"x", b"K", b"g"):          # méta-en-têtes (nom long GNU, pax) : pas une entrée
                d = f.read(pad)
                if len(d) < pad: res["fin"] = "flux coupé dans un en-tête étendu"; break
                if t == b"L": nom_long = d[:sz].split(b"\0", 1)[0].decode(errors="replace")
                elif t == b"K": lien_long = d[:sz].split(b"\0", 1)[0].decode(errors="replace")
                elif t == b"x":
                    m = re.search(rb"\d+ path=([^\n]*)\n", d[:sz])
                    if m: nom_long = m.group(1).decode(errors="replace")
                    m = re.search(rb"\d+ linkpath=([^\n]*)\n", d[:sz])
                    if m: lien_long = m.group(1).decode(errors="replace")
                continue
            if nom_long is not None:
                nom = nom_long
            else:
                nom = hd[0:100].split(b"\0", 1)[0].decode(errors="replace")
                if hd[257:263] == b"ustar\0":
                    pre = hd[345:500].split(b"\0", 1)[0].decode(errors="replace")
                    if pre: nom = pre + "/" + nom
            cible = lien_long if lien_long is not None else hd[157:257].split(b"\0", 1)[0].decode(errors="replace")
            nom_long = lien_long = None
            if t in (b"3", b"4", b"6"):              # périphérique caractère / bloc, FIFO : jamais dans une sauvegarde de /storage
                res["speciaux"].append(nom)
            elif t == b"1" and (not cible or cible.startswith("/") or ".." in Path(cible).parts):
                res["liens_physiques"].append(nom)
            res["entrees"] += 1
            res["noms"].add(nom)
            res["emprise"] += 4096
            if t in (b"0", b"\0", b"7"):
                res["brut"] += sz; res["emprise"] += (sz + 4095) // 4096 * 4096
            if pad and not sauter(pad):
                res["fin"] = "flux coupé au milieu du fichier %s" % nom.rsplit("/", 1)[-1]; break
    finally:
        f.close()
        if p.poll() is None: p.kill()
        p.wait()
    return res


def comparer_reference(a, prec, it):
    """Nombre d'entrées, taille décompressée et fichiers de /flash comparés à l'archive de référence
    (la plus récente des précédentes, destinations officielles) ou, à défaut, à ce que le test précédent a noté.
    Renvoie False si la taille décompressée dépasse le plafond (extraction refusée)."""
    global REF
    ref = None
    for p in reversed(prec):
        if p.name == a.name or not Path(str(p) + ".sha256").is_file(): continue
        ir = parcourir_tar(p)
        if ir["fin"] is None and ir["entrees"]:
            ref = (p.name, ir["entrees"], ir["brut"], ir["noms"]); REF = p; break
        log("AVERT", "archive de référence %s elle-même incomplète (%s) : on prend la précédente" % (p.name, ir["fin"]))
    if ref is None:
        e = lire_etat("box-restauration.etat")
        if e.get("archive") and e.get("archive") != a.name and e.get("entrees", "").isdigit() and e.get("octets_decompresses", "").isdigit():
            ref = (e["archive"] + " (noté par le test précédent)", int(e["entrees"]), int(e["octets_decompresses"]), None)
    if ref is None:
        log("AVERT", "aucune archive de référence : nombre d'entrées et taille décompressée non comparés")
        if it["brut"] > BRUT_MAX_SANS_REF:
            log("ECHEC", "%s décompressés, au-delà du plafond absolu de %s (aucune référence) : extraction refusée" % (h(it["brut"]), h(BRUT_MAX_SANS_REF)))
            return False
        return True
    nom, re_, rb, rnoms = ref
    r1, r2 = it["entrees"] / re_, (it["brut"] / rb if rb else 1)
    if r2 > BRUT_RATIO_MAX:
        log("ECHEC", "%s décompressés contre %s dans %s (%.2f, plafond %.2f) : archive gonflée, extraction refusée" % (h(it["brut"]), h(rb), nom, r2, BRUT_RATIO_MAX))
        return False
    (log("OK", "%d entrées (%.2f × les %d de %s)" % (it["entrees"], r1, re_, nom)) if r1 >= ENTREES_RATIO_MIN else
     log("ECHEC", "%d entrées seulement contre %d dans %s (%.2f, plancher %.2f) : archive incomplète" % (it["entrees"], re_, nom, r1, ENTREES_RATIO_MIN)))
    (log("OK", "%s décompressés (%.2f × %s de %s)" % (h(it["brut"]), r2, h(rb), nom)) if r2 >= BRUT_RATIO_MIN else
     log("ECHEC", "%s décompressés contre %s dans %s (%.2f, plancher %.2f) : archive incomplète" % (h(it["brut"]), h(rb), nom, r2, BRUT_RATIO_MIN)))
    if rnoms is not None:
        manque = sorted(n for n in rnoms if n.startswith("flash/") and n not in it["noms"])
        (log("ECHEC", "fichiers de /flash présents dans %s mais absents ici : %s" % (nom, ", ".join(manque))) if manque
         else log("OK", "fichiers de /flash : aucun ne manque par rapport à %s" % nom))
    return True


def integrite(a, prec):
    """Renvoie le résultat du parcours tar (dict) si l'archive peut être extraite, sinon None."""
    sha = Path(str(a) + ".sha256")
    if not sha.is_file(): log("ECHEC", "somme %s absente" % sha.name); return None
    r = lancer(["sha256sum", "-c", "--quiet", sha.name], cwd=str(a.parent))
    if r.returncode: log("ECHEC", "somme sha256 INVALIDE"); return None
    log("OK", "somme sha256 conforme")
    r = lancer(["zstd", "-tq", str(a)])
    if r.returncode: log("ECHEC", "zstd -t en échec : %s" % r.stderr.decode(errors="replace")[:120]); return None
    log("OK", "flux zstd lisible en entier")
    r = lancer(["tar", "--zstd", "-tvf", str(a)])
    if r.returncode: log("ECHEC", "liste tar illisible jusqu'au bout"); return None
    lignes = r.stdout.decode(errors="replace").splitlines()
    noms = [l.split(None, 5)[5] if len(l.split(None, 5)) == 6 else "" for l in lignes]
    noms = [n.split(" -> ")[0].split(" link to ")[0] for n in noms]
    dangereux = [n for n in noms if not n or n.startswith("/") or ".." in Path(n).parts]
    if dangereux: log("ECHEC", "%d chemin(s) dangereux ou vides dans l'archive : extraction refusée" % len(dangereux)); return None
    # structure du tar jusqu'aux blocs de fin
    it = parcourir_tar(a)
    if it["fin"]:
        log("ECHEC", "fin du tar non conforme : %s" % it["fin"]); return None
    if it["speciaux"]:
        log("ECHEC", "%d entrée(s) spéciale(s) (FIFO ou périphérique) dans l'archive, ex. %s : extraction refusée" % (len(it["speciaux"]), masque(it["speciaux"][0]))); return None
    if it["liens_physiques"]:
        log("ECHEC", "%d lien(s) physique(s) dont la cible est absolue ou sort par .., ex. %s : extraction refusée" % (len(it["liens_physiques"]), masque(it["liens_physiques"][0]))); return None
    if it["entrees"] != len(noms):
        log("ECHEC", "en-têtes tar (%d) et liste tar (%d) ne concordent pas" % (it["entrees"], len(noms))); return None
    log("OK", "tar parcouru jusqu'à ses blocs de fin : %d entrées, %s une fois décompressée, chemins relatifs sûrs" % (it["entrees"], h(it["brut"])))
    # pièces jugées bloquantes par sauvegarde-box.sh (+ clés SSH)
    ens = set(noms)
    manque = [f for f in ANCRES if f not in ens]
    if not any(MYVIDEOS_HOME.match(n) for n in noms): manque.append("profiles/home/Database/MyVideos*.db")
    for pre, lib in (("storage/.cache/connman/", ".cache/connman"), ("storage/.cache/ssh/", ".cache/ssh")):
        if not any(n.startswith(pre) for n in noms): manque.append(lib)
    (log("ECHEC", "pièces exigées par sauvegarde-box.sh absentes de l'archive : %s" % ", ".join(manque)) if manque
     else log("OK", "pièces exigées par sauvegarde-box.sh présentes (%d ancres, MyVideos du profil home, .cache/connman, .cache/ssh)" % len(ANCRES)))
    if any("/Thumbnails" in n for n in noms): log("ECHEC", "miniatures présentes (exclusion inopérante, bloquant pour sauvegarde-box.sh)")
    # comparaison avec la référence
    if not comparer_reference(a, prec, it): return None
    # taille plausible
    t = a.stat().st_size
    if t < TAILLE_MIN: log("ECHEC", "taille %s anormalement faible (< %s)" % (h(t), h(TAILLE_MIN))); return None
    tailles = [p.stat().st_size for p in prec[-7:]]
    if tailles:
        med = statistics.median(tailles); ratio = t / med
        if RATIO_MIN <= ratio <= RATIO_MAX:
            log("OK", "taille %s plausible : %.2f × la médiane des %d précédentes (%s)" % (h(t), ratio, len(tailles), h(med)))
        elif ratio > RATIO_MAX:
            # 22/12 : une archive qui GRANDIT (bases Kodi plus grosses : 22 -> 41 Mo le 19/12) n'est pas une archive tronquée ;
            # les contrôles d'entrées, de taille décompressée et de pièces exigées (plus haut) ont déjà réussi : avertissement seulement.
            log("AVERT", "taille %s en hausse : %.2f × la médiane des %d précédentes (%s) ; entrées et pièces conformes" % (h(t), ratio, len(tailles), h(med)))
        else:
            log("ECHEC", "taille %s hors norme : %.2f × la médiane des %d précédentes (%s)" % (h(t), ratio, len(tailles), h(med)))
    else:
        log("AVERT", "taille %s : aucune archive précédente pour comparer (seul le plancher de %s est vérifié)" % (h(t), h(TAILLE_MIN)))
    e = lire_etat("box-sauvegarde.etat")
    if e.get("archive") == a.name:
        (log("OK", "taille identique à celle notée par sauvegarde-box.sh") if e.get("taille_octets") == str(t)
         else log("ECHEC", "taille différente de celle notée à la sauvegarde (%s o)" % e.get("taille_octets")))
    return it


# ------------------------------------------------------------------ 3. contrôles après extraction
def dedans(p):
    """Vrai si le chemin, liens résolus, reste dans le dossier d'extraction (garde-fou de toutes les lectures)."""
    if RACINE is None: return False
    r = os.path.realpath(str(p))
    return r == RACINE or r.startswith(RACINE + os.sep)


def masque(rel):
    # les noms sous .cache/connman contiennent les noms de réseaux : jamais affichés
    return "storage/.cache/connman/(…)" if rel.startswith("storage/.cache/connman/") else rel


def verifier_liens(racine):
    """Résout chaque lien symbolique extrait. Admis : lien relatif dont la cible existe dans l'archive ; lien d'activation
    systemd (system.d/*.wants) vers /storage/.config/system.d/<unité> présente dans l'archive. Tout autre lien (absolu, sortant
    par .., pendant, en boucle) est supprimé du dossier temporaire avant toute analyse, donc jamais suivi ; ÉCHEC s'il touche
    une pièce contrôlée (userdata, .cache, flash, fichiers de .config, ancres), information sinon. Les liens systemd admis sont
    eux aussi retirés (jamais suivis) et leurs noms renvoyés pour l'inventaire des unités."""
    rr = os.path.realpath(str(racine))
    liens = []
    for dp, dn, fn in os.walk(rr):          # followlinks=False : un lien de dossier n'est pas parcouru
        liens += [os.path.join(dp, n) for n in dn + fn if os.path.islink(os.path.join(dp, n))]
    internes, wants, ko, tol = 0, [], [], []
    for p in liens:
        rel = os.path.relpath(p, rr)
        cible = os.readlink(p)
        fin = os.path.realpath(p)
        dans = fin == rr or fin.startswith(rr + os.sep)
        existe = os.path.exists(p)
        if dans and existe and not os.path.isabs(cible):
            internes += 1; continue
        if (LIEN_WANTS.match(rel) and cible.startswith("/storage/.config/system.d/") and ".." not in Path(cible).parts
                and os.path.isfile(rr + cible) and not os.path.islink(rr + cible)):
            wants.append(os.path.basename(p)); os.unlink(p); continue
        if not dans: motif = "absolu, hors du dossier d'extraction" if os.path.isabs(cible) else "relatif, sort du dossier d'extraction (par .. ou par un autre lien)"
        elif not existe: motif = "pendant ou en boucle"
        else: motif = "absolu (non admis sur une pièce contrôlée)"
        os.unlink(p)
        controle = rel.startswith(ZONE_CONTROLEE) or rel in ANCRES or os.path.dirname(rel) == "storage/.config"
        (ko if controle else tol).append("%s (%s)" % (masque(rel), motif))
    if ko:
        log("ECHEC", "%d lien(s) symbolique(s) non admis sur des pièces contrôlées, neutralisés et jamais lus : %s"
            % (len(ko), "; ".join(ko[:6]) + (" ; …" if len(ko) > 6 else "")))
    if tol:
        info("%d lien(s) hors pièces contrôlées pointant hors de l'archive (état d'exécution de la box), neutralisés : %s"
             % (len(tol), "; ".join(tol[:4]) + (" ; …" if len(tol) > 4 else "")))
    if not ko:
        log("OK", "liens symboliques : %d relatif(s) résolu(s) dans l'archive, %d activation(s) systemd, aucun lien non admis sur une pièce contrôlée"
            % (internes, len(wants)))
    return wants


def xml_ok(p, nom, obligatoire=True, racine=None):
    """XML bien formé (et balise racine attendue). Ne renvoie jamais le contenu (secrets possibles)."""
    if (p.is_symlink() or p.exists()) and not dedans(p):
        log("ECHEC", "%s : hors du dossier d'extraction, non lu" % nom); return None
    if not p.is_file():
        (log("ECHEC", "%s absent" % nom) if obligatoire else info("%s absent (facultatif)" % nom)); return None
    try:
        r = ET.parse(str(p)).getroot()
    except ET.ParseError as e:
        log("ECHEC" if obligatoire else "AVERT", "%s : XML mal formé (ligne %s)" % (nom, getattr(e, "position", ("?",))[0])); return None
    if racine and r.tag != racine:
        log("ECHEC" if obligatoire else "AVERT", "%s : racine <%s> au lieu de <%s>" % (nom, r.tag, racine)); return None
    return r


def famille(p):
    m = re.match(r"^([A-Za-z]+)\d*\.db$", p.name)
    return m.group(1) if m else p.stem


def base(p):
    """Taille, tables, integrity_check + comptes ; lecture seule immuable (aucun -journal créé). Une base de 0 octet
    répond « ok » à integrity_check : la taille et les tables sont donc contrôlées à part."""
    res = {"taille": 0, "tables": set()}
    if not dedans(p):
        res["integrite"] = "hors du dossier d'extraction, non lue"; return res
    try:
        res["taille"] = p.stat().st_size
    except OSError as e:
        res["integrite"] = "illisible (%s)" % type(e).__name__; return res
    if res["taille"] == 0:
        res["integrite"] = "vide (0 octet)"; return res
    try:
        c = sqlite3.connect("file:%s?mode=ro&immutable=1" % p, uri=True)
        r = c.execute("PRAGMA integrity_check").fetchall()
        res["integrite"] = r[0][0] if len(r) == 1 else "%d erreurs" % len(r)
        res["tables"] = {x[0] for x in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        comptes = {"MyVideos": ("movie", "tvshow", "episode", "files", "path"), "Addons": ("installed", "addons")}.get(famille(p), ())
        if comptes:
            for t in comptes:
                try: res[t] = c.execute("SELECT count(*) FROM %s" % t).fetchone()[0]
                except sqlite3.Error: res[t] = None
        c.close()
    except sqlite3.Error as e:
        res["integrite"] = "erreur : %s" % str(e)[:80]
    return res


def comptes_reference(rel_db, dossier):
    """Extrait de l'archive de référence les seules bases MyVideos*/Addons*.db du dossier Database du profil actif
    (dans un sous-dossier du dossier temporaire, à côté de l'extraction) et renvoie leurs comptes, ou None si impossible."""
    if REF is None: return None
    r = lancer(["sha256sum", "-c", "--quiet", REF.name + ".sha256"], cwd=str(REF.parent))
    if r.returncode: log("AVERT", "archive de référence %s : somme invalide, comptes plancher non comparés" % REF.name); return None
    dossier.mkdir(mode=0o700)
    r = lancer(["tar", "--zstd", "-xf", str(REF), "-C", str(dossier), "--no-same-owner", "--wildcards", "--no-wildcards-match-slash",
                rel_db + "/MyVideos*.db", rel_db + "/Addons*.db"])
    if r.returncode: log("AVERT", "bases du profil actif introuvables dans la référence %s : comptes plancher non comparés" % REF.name); return None
    out = {}
    for fam in ("MyVideos", "Addons"):
        l = sorted((p for p in (dossier / rel_db).glob(fam + "*.db") if p.is_file() and not p.is_symlink()),
                   key=lambda p: int(re.sub(r"\D", "", p.name) or 0))
        if not l: continue
        try:
            c = sqlite3.connect("file:%s?mode=ro&immutable=1" % l[-1], uri=True)
            for t in (("files", "path") if fam == "MyVideos" else ("installed",)):
                try: out[t] = c.execute("SELECT count(*) FROM %s" % t).fetchone()[0]
                except sqlite3.Error: pass
            c.close()
        except sqlite3.Error:
            pass
    return out


def controles(racine, a, wants=()):
    ud = racine / UD
    res = {"films": None, "series": None, "episodes": None}
    # profils
    pr = xml_ok(ud / "profiles.xml", "profiles.xml", racine="profiles")
    dossiers = [("maître", ud)]
    actif = ud
    if pr is not None:
        profils = pr.findall("profile")
        for p in profils:
            d = (p.findtext("directory") or "").strip()
            if d and not d.startswith("special://"):
                dossiers.append((p.findtext("name") or d, ud / d))
        try:
            dl = (profils[int(pr.findtext("lastloaded") or 0)].findtext("directory") or "").strip()
            actif = ud if dl.startswith("special://") else ud / dl
        except (ValueError, IndexError):
            log("AVERT", "profiles.xml : lastloaded incohérent")
        log("OK", "profiles.xml bien formé : %d profil(s) (%s), profil chargé en dernier : %s"
            % (len(profils), ", ".join(n for n, _ in dossiers), actif.relative_to(racine)))
    # ancres de sauvegarde-box.sh : présentes ET de taille non nulle (sh -n accepte un fichier vide)
    vides = [f for f in ANCRES if not ((racine / f).is_file() and dedans(racine / f) and (racine / f).stat().st_size > 0)]
    (log("ECHEC", "ancre(s) de sauvegarde-box.sh absente(s) ou vide(s) après extraction : %s" % ", ".join(vides)) if vides
     else log("OK", "les %d ancres de sauvegarde-box.sh sont des fichiers non vides" % len(ANCRES)))
    # XML indispensables, par profil
    adv = xml_ok(ud / "advancedsettings.xml", "advancedsettings.xml", racine="advancedsettings")
    if adv is not None:
        log("OK", "advancedsettings.xml bien formé (%s)" % (", ".join(c.tag for c in adv) or "vide"))
    skins, srcs = {}, {}
    for nom, d in dossiers:
        g = xml_ok(d / "guisettings.xml", "guisettings.xml (%s)" % nom, racine="settings")
        if g is not None:
            sk = next((s.text for s in g.iter("setting") if s.get("id") == "lookandfeel.skin"), None)
            skins[d] = sk
            log("OK", "guisettings.xml (%s) bien formé, %d réglages, skin %s" % (nom, sum(1 for _ in g.iter("setting")), sk))
        s = xml_ok(d / "sources.xml", "sources.xml (%s)" % nom, racine="sources")
        if s is not None:
            srcs[d] = s
            nv = len(s.findall("./video/source"))
            if nv: log("OK", "sources.xml (%s) bien formé, %d source(s) vidéo" % (nom, nv))
            elif d == actif: log("ECHEC", "sources.xml (%s, profil actif) sans aucune source vidéo : bibliothèque inaccessible après restauration" % nom)
            else: log("AVERT", "sources.xml (%s) sans source vidéo" % nom)
        for f in ("passwords.xml", "mediasources.xml", "RssFeeds.xml", "favourites.xml"):
            if f == "passwords.xml" and d == actif: continue      # contrôlé à part ci-dessous
            if (d / f).is_file() and xml_ok(d / f, "%s (%s)" % (f, nom), obligatoire=False) is not None:
                log("OK", "%s (%s) bien formé" % (f, nom))
    # identifiants SMB du profil actif : sources smb:// => passwords.xml présent, non vide, bien formé, avec au moins une entrée
    smb = [x for x in srcs[actif].iter("path") if (x.text or "").strip().lower().startswith("smb://")] if actif in srcs else []
    if smb:
        en_ligne = sum(1 for x in smb if "@" in (x.text or ""))
        pw = xml_ok(actif / "passwords.xml", "passwords.xml (profil actif, %d source(s) smb://)" % len(smb), racine="passwords")
        if pw is not None:
            n = len(pw.findall("path"))
            if n: log("OK", "passwords.xml (profil actif) bien formé : %d identifiant(s) pour %d source(s) smb://" % (n, len(smb)))
            elif en_ligne == len(smb): log("OK", "passwords.xml (profil actif) sans entrée, identifiants SMB dans les adresses des sources")
            else: log("ECHEC", "passwords.xml (profil actif) sans aucun identifiant alors que %d source(s) sont en smb:// : bibliothèque inaccessible après restauration" % len(smb))
    elif (actif / "passwords.xml").is_file() and xml_ok(actif / "passwords.xml", "passwords.xml (profil actif)", obligatoire=False) is not None:
        log("OK", "passwords.xml (profil actif) bien formé")
    # bases : chaque dossier Database (maître et profils) doit contenir MyVideos et Addons
    dbs = sorted({p for p in ud.glob("profiles/*/Database") if p.is_dir()} | {ud / "Database"})
    for d in dbs:
        manque = [f for f in BASES_PAR_PROFIL if not list(d.glob(f + "*.db"))]
        if not d.is_dir(): log("ECHEC", "dossier %s absent" % d.relative_to(ud)); continue
        if manque: log("ECHEC", "%s : base(s) %s absente(s)" % (d.relative_to(ud), ", ".join(manque)))
    bases = sorted(ud.rglob("*.db"))
    ko = 0
    for p in bases:
        r = base(p)
        kodi_db = p.parent.name == "Database"
        pb = []
        if r["taille"] == 0: pb.append("fichier de 0 octet (integrity_check répondrait « ok »)")
        elif r["integrite"] != "ok": pb.append("integrity_check = %s" % r["integrite"])
        if r["taille"] and kodi_db and r["taille"] < TAILLE_MIN_BASE: pb.append("taille %s < plancher %s" % (h(r["taille"]), h(TAILLE_MIN_BASE)))
        if r["taille"]:
            att = TABLES_KODI.get(famille(p), set()) if kodi_db else set()
            manq = sorted(att - r["tables"])
            if manq: pb.append("tables absentes : %s" % ", ".join(manq))
            elif not r["tables"]: pb.append("aucune table")
        if pb:
            if kodi_db or r["integrite"] not in ("ok", "vide (0 octet)"):
                ko += 1; log("ECHEC", "base %s : %s" % (p.relative_to(ud), " ; ".join(pb)))
            else:   # base d'add-on vide : cache régénérable
                log("AVERT", "base d'add-on %s : %s" % (p.relative_to(ud), " ; ".join(pb)))
        if p.parent.parent == actif and famille(p) == "MyVideos":
            res.update(films=r.get("movie"), series=r.get("tvshow"), episodes=r.get("episode"), base_videos=p.name, files=r.get("files"), path=r.get("path"))
        elif p.parent.parent == actif and famille(p) == "Addons":
            res.update(installed=r.get("installed"), base_addons=p.name)
    log("OK" if ko == 0 and bases else "ECHEC", "bases SQLite : %d contrôlées (taille, tables attendues, integrity_check), %d en défaut" % (len(bases), ko))
    mv = sorted((actif / "Database").glob("MyVideos*.db"))
    if not mv:
        log("ECHEC", "aucune base MyVideos*.db dans le profil actif")
    elif res["films"] is None:
        log("ECHEC", "%s du profil actif illisible (table movie inaccessible)" % mv[-1].name)
    elif not res["films"]:
        log("ECHEC", "%s ouvrable mais sans aucun film" % mv[-1].name)
    else:
        log("OK", "%s du profil actif : %s films, %s séries, %s épisodes" % (res["base_videos"], res["films"], res["series"], res["episodes"]))
    # comptes plancher du profil actif (base vidée mais structure intacte) comparés à l'archive de référence
    ref = None
    if (actif / "Database").is_dir() and dedans(actif / "Database"):
        ref = comptes_reference(os.path.relpath(os.path.realpath(str(actif / "Database")), RACINE), Path(TMP) / "ref")
    if REF is None: log("AVERT", "aucune archive de référence : comptes plancher comparés à zéro seulement")
    for t, lib in (("files", "fichiers (MyVideos.files)"), ("path", "dossiers (MyVideos.path)"), ("installed", "add-ons installés (Addons.installed)")):
        v, rv = res.get(t), (ref or {}).get(t)
        if v is None:
            log("ECHEC", "%s du profil actif : table illisible ou base absente" % lib)
        elif v == 0 or (rv and v < rv * PLANCHER_RATIO):
            log("ECHEC", "%s du profil actif : %d%s : base vidée" % (lib, v, " contre %d dans %s (plancher %.2f)" % (rv, REF.name, PLANCHER_RATIO) if rv else ""))
        else:
            log("OK", "%s du profil actif : %d%s" % (lib, v, " (%.2f × les %d de %s)" % (v / rv, rv, REF.name) if rv else " (non comparé à une référence)"))
    if len(mv) > 1: info("plusieurs bases MyVideos dans le profil actif (anciennes versions de schéma) : %s" % ", ".join(p.name for p in mv))
    # inventaire des add-ons (fichier compagnon de l'archive)
    inv = {}
    fa = Path(str(a)[:-len(".tar.zst")] + ".addons.txt")
    if fa.is_file():
        for l in fa.read_text(errors="replace").splitlines():
            if l.strip(): k, _, v = l.strip().partition(" "); inv[k] = v
        log("OK", "inventaire des add-ons : %d entrées (%s)" % (len(inv), fa.name))
    else:
        log("AVERT", "inventaire des add-ons absent (%s)" % fa.name)
    # skin actif
    sk = skins.get(actif)
    if not sk:
        log("ECHEC", "skin du profil actif introuvable dans guisettings.xml")
        nd = sorted((actif / "addon_data/script.skinvariables/nodes").glob("skin.*"))
        sk = nd[0].name if nd else None   # on contrôle quand même les nœuds présents
    if sk:
        if SKINS_SYSTEME.match(sk): info("skin actif %s fourni par CoreELEC" % sk)
        elif sk in inv: log("OK", "skin actif %s présent dans l'inventaire (version %s) : réinstallable depuis son dépôt" % (sk, inv[sk]))
        elif inv: log("AVERT", "skin actif %s absent de l'inventaire des add-ons" % sk)
        ad = actif / "addon_data"
        st = ad / sk / "settings.xml"
        r = xml_ok(st, "réglages du skin %s" % sk, racine="settings")
        if r is not None: log("OK", "réglages du skin %s bien formés (%d réglages)" % (sk, len(r.findall("setting"))))
        noeuds = sorted((ad / "script.skinvariables" / "nodes" / sk).glob("*.json"))
        bad = 0
        for n in noeuds:
            try:
                if not dedans(n): raise OSError("hors extraction")
                json.loads(n.read_text())
            except (ValueError, OSError): bad += 1; log("ECHEC", "nœud script.skinvariables illisible : %s" % n.name)
        gen = sorted((ad / "script.skinvariables").rglob("*.xml"))
        for g in gen:
            if xml_ok(g, "script.skinvariables/%s" % g.name, obligatoire=False) is None: bad += 1
        if noeuds or gen:
            log("OK" if bad == 0 else "ECHEC", "script.skinvariables (%s) : %d nœuds JSON et %d XML générés, %d en défaut" % (sk, len(noeuds), len(gen), bad))
        elif "arctic" in sk:
            log("AVERT", "aucun nœud script.skinvariables pour %s (menus et rangées d'accueil perdus à la restauration)" % sk)
    # tous les XML d'addon_data (non indispensables : avertissement seulement)
    nx = bx = 0
    for p in ud.rglob("addon_data/*/*.xml"):
        nx += 1
        try:
            if not dedans(p): raise OSError("hors extraction")
            ET.parse(str(p))
        except (ET.ParseError, OSError): bx += 1; log("AVERT", "XML mal formé : %s" % p.relative_to(ud))
    info("addon_data : %d fichiers de réglages XML, %d mal formés" % (nx, bx))
    # add-ons maison (kit)
    maison = {}
    for x in sorted(KIT.glob("*/addon.xml")):
        try:
            r = ET.parse(str(x)).getroot(); maison[r.get("id")] = r.get("version")
        except ET.ParseError:
            log("AVERT", "kit : %s mal formé" % x)
    for i, v in maison.items():
        if i not in inv:
            info("add-on maison %s (kit %s) non installé au moment de la sauvegarde" % (i, v)); continue
        src = "kit %s = installé %s" % (v, inv[i]) if v == inv[i] else "installé %s, kit %s (le kit fait foi à la restauration)" % (inv[i], v)
        ad = actif / "addon_data" / i
        log("OK", "add-on maison %s : source présente dans le kit (%s), addon_data %s" % (i, src, "présent" if ad.is_dir() else "absent (aucun réglage)"))
    tiers = [i for i in inv if i not in maison and not i.startswith(("packages", "temp"))]
    info("%d autres add-ons à réinstaller depuis le dépôt officiel ou les dépôts tiers (%s)" % (len(tiers), ", ".join(i for i in tiers if i.startswith("repository.")) or "aucun dépôt tiers"))
    # système : .config, connman, ssh, flash
    for f, oblig in (("storage/.config/autostart.sh", True), ("storage/.config/wifi-watch.sh", False)):
        p = racine / f
        if not p.is_file() or not dedans(p):
            log("ECHEC" if oblig else "AVERT", "%s absent" % f); continue
        r = subprocess.run(["sh", "-n", str(p)], capture_output=True)
        log("OK" if r.returncode == 0 else "ECHEC", "%s : syntaxe shell %s" % (f, "valide" if r.returncode == 0 else "INVALIDE"))
    p = racine / "storage/.config/connman_main.conf"
    log("OK" if dedans(p) and p.is_file() and p.stat().st_size else "ECHEC", "connman_main.conf %s" % ("présent" if p.is_file() and p.stat().st_size else "absent ou vide"))
    us = [u.name for u in (racine / "storage/.config/system.d").glob("*.service")]
    act = list(wants) + [u.name for u in (racine / "storage/.config/system.d").glob("*.target.wants/*.service")]
    info("unités système de la box : %s ; activées : %s" % (", ".join(sorted(us)) or "aucune", ", ".join(sorted(act)) or "aucune"))
    for w in act:
        if w not in us: log("AVERT", "unité activée %s sans fichier d'unité dans l'archive" % w)
    cm = [p for p in (racine / "storage/.cache/connman").rglob("settings") if dedans(p) and p.is_file() and p.stat().st_size]
    log("OK" if cm else "ECHEC", "réseaux connman mémorisés : %d%s" % (len(cm), "" if cm else " (la box ne retrouverait pas son réseau)"))
    cl = [p for p in (racine / "storage/.cache/ssh").glob("ssh_host_*_key") if dedans(p) and p.is_file() and p.stat().st_size]
    log("OK" if cl else "ECHEC", "clés d'hôte SSH de la box : %d" % len(cl))
    for f in ("flash/config.ini", "flash/dtb.img"):
        p = racine / f
        log("OK" if dedans(p) and p.is_file() and p.stat().st_size > 0 else "ECHEC", "%s %s" % (f, "présent" if p.is_file() else "absent"))
    return res


def kodi(res):
    """Comparaison informative avec la box (JSON-RPC, méthodes Get* uniquement)."""
    hote = lire_env("media.env", "COREELEC_HOST")
    u, pw = lire_env("apps.env", "KODI_WEB_USER"), lire_env("apps.env", "KODI_WEB_PASSWORD")
    if not (hote and u and pw): info("comparaison avec la box : hôte ou identifiants absents"); return
    auth = "Basic " + base64.b64encode(("%s:%s" % (u, pw)).encode()).decode()
    def rpc(m, p):
        q = urllib.request.Request("http://%s:8080/jsonrpc" % hote, data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": m, "params": p}).encode(),
                                   headers={"Content-Type": "application/json", "Authorization": auth})
        with urllib.request.urlopen(q, timeout=8) as r: return json.load(r)["result"]["limits"]["total"]
    try:
        f = rpc("VideoLibrary.GetMovies", {"limits": {"start": 0, "end": 1}})
        e = rpc("VideoLibrary.GetEpisodes", {"limits": {"start": 0, "end": 1}})
    except Exception as x:
        info("comparaison avec la box impossible (box en veille ou injoignable : %s)" % type(x).__name__); return
    info("box aujourd'hui : %d films, %d épisodes ; archive : %s films, %s épisodes (écart normal si la bibliothèque a bougé depuis la sauvegarde)"
         % (f, e, res.get("films"), res.get("episodes")))
    res["box_films"], res["box_episodes"] = f, e


def main():
    global TMP, RACINE
    args = sys.argv[1:]
    mode = [x for x in args if x in ("--simuler", "--appliquer")]
    if len(mode) != 1: print("usage : %s --simuler|--appliquer [--archive CHEMIN] [--kodi]" % sys.argv[0], file=sys.stderr); return 2
    arch = None
    if "--archive" in args:
        i = args.index("--archive")
        if i + 1 >= len(args): print("--archive attend un chemin", file=sys.stderr); return 2
        arch = args[i + 1]
    inconnus = [x for x in args if x.startswith("--") and x not in ("--simuler", "--appliquer", "--archive", "--kodi")]
    if inconnus: print("option inconnue : %s" % " ".join(inconnus), file=sys.stderr); return 2
    if os.geteuid() != 0: print("à lancer en root (archives 600 root)", file=sys.stderr); return 1
    for t in ("tar", "zstd", "sha256sum", "nice", "ionice", "sh"):
        if not shutil.which(t): print("outil manquant : %s" % t, file=sys.stderr); return 1
    os.umask(0o077)
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP): signal.signal(s, nettoyer)
    purger_anciens()
    info("test de restauration à blanc (%s) : rien n'est écrit sur la box%s" % (mode[0][2:], " ; --kodi : 2 lectures JSON-RPC Get*" if "--kodi" in args else ", rien n'y est lu"))
    verrou, pris = prendre_verrou()
    if not pris:
        print("VERDICT : REPORTÉ : une sauvegarde de la box tient encore le verrou après %d s ; test non fait, état non modifié" % VERROU_ATTENTE, flush=True)
        return 0
    res, it, a, prec, mon_tmp = {}, None, None, [], None
    try:
        a, prec = choisir(arch)
        it = integrite(a, prec) if a else None
        if it:
            TMP = mon_tmp = tempfile.mkdtemp(prefix="box-restau.%d." % os.getpid(), dir="/dev/shm")
            x = Path(TMP) / "x"; x.mkdir(mode=0o700)
            libre = shutil.disk_usage(TMP).free
            besoin = int(it["emprise"] * SHM_MARGE[0]) + SHM_MARGE[1]
            if libre < besoin:
                log("ECHEC", "place libre dans /dev/shm (%s) inférieure au besoin (%s pour %s décompressés) : extraction annulée" % (h(libre), h(besoin), h(it["brut"])))
            else:
                info("place libre dans /dev/shm : %s pour un besoin estimé de %s" % (h(libre), h(besoin)))
                r = lancer(["tar", "--zstd", "-xf", str(a), "-C", str(x), "--no-same-owner", "--no-overwrite-dir", "--delay-directory-restore"])
                if r.returncode: log("ECHEC", "extraction en échec : %s" % r.stderr.decode(errors="replace")[:160])
                else:
                    n = sum(1 for _ in x.rglob("*"))
                    log("OK", "extraction complète dans un dossier temporaire de /dev/shm : %d éléments" % n)
                    RACINE = os.path.realpath(str(x))
                    wants = verifier_liens(x)
                    res = controles(x, a, wants)
                    # baisse du nombre de films par rapport au test précédent
                    try:
                        e = lire_etat("box-restauration.etat")
                        pf = int(e.get("films", "0") or 0)
                        if pf and res.get("films") is not None and res["films"] < pf * (1 - BAISSE_MAX) and e.get("archive") != a.name:
                            log("AVERT", "films : %d dans cette archive contre %d au test précédent (%s)" % (res["films"], pf, e.get("archive")))
                    except ValueError:
                        pass
                    if "--kodi" in args: kodi(res)
        elif a and not echec_n:
            log("ECHEC", "intégrité non établie : extraction non tentée")
    except Exception as e:
        # aucune donnée de l'archive dans le message : type d'erreur et endroit du script seulement
        tb = traceback.extract_tb(e.__traceback__)
        ou = "%s ligne %d" % (tb[-1].name, tb[-1].lineno) if tb else "?"
        log("ECHEC", "erreur inattendue pendant les contrôles (%s, %s) : test interrompu" % (type(e).__name__, ou))
    finally:
        nettoyer()
        if mon_tmp: info("dossier temporaire supprimé" if not os.path.lexists(mon_tmp) else "ATTENTION : le dossier %s subsiste" % mon_tmp)
    verdict = "ECHEC" if echec_n else ("OK AVEC RÉSERVES" if avert_n else "OK")
    print("VERDICT : %s : %d contrôles conformes, %d avertissement(s), %d échec(s)%s" % (
        verdict, ok_n, avert_n, echec_n, " : l'archive %s permettrait de reconstruire Kodi" % a.name if a and not echec_n else ""), flush=True)
    if mode[0] == "--appliquer":
        ETAT.mkdir(parents=True, exist_ok=True)
        f = tempfile.NamedTemporaryFile("w", dir=str(ETAT), prefix=".box-restau.", delete=False)
        val = lambda k: res.get(k) if res.get(k) is not None else ""
        f.write("dernier_test=%d\narchive=%s\nverdict=%s\nok=%d\navertissements=%d\nechecs=%d\nfilms=%s\nseries=%s\nepisodes=%s\nentrees=%s\noctets_decompresses=%s\n" % (
            int(time.time()), a.name if a else "", verdict, ok_n, avert_n, echec_n, val("films"), val("series"), val("episodes"),
            it["entrees"] if it and not echec_n else "", it["brut"] if it and not echec_n else ""))
        f.close(); os.chmod(f.name, 0o600); os.replace(f.name, ETAT / "box-restauration.etat")
        info("état écrit : %s" % (ETAT / "box-restauration.etat"))
    if verrou is not None: os.close(verrou)
    return 1 if echec_n else 0


if __name__ == "__main__":
    sys.exit(main())
