#!/usr/bin/env python3
# config-restauration-test.py : test de restauration « à blanc » de la dernière sauvegarde des CONFIGURATIONS (sauvegarder-configs.sh), 19/12/2026.
# Modèle : box-restauration-test.py. Tout se passe sur la STATION, dans un dossier temporaire privé (700) : /dev/shm si la place suffit, sinon /var/tmp.
# Rien n'est écrit dans /srv/media-stack, ni sur la box, ni dans le pool ; l'extraction est supprimée à la fin (même en cas d'erreur ou de signal).
#
#   config-restauration-test.py --simuler  [--archive CHEMIN]   test complet, aucun fichier d'état écrit
#   config-restauration-test.py --appliquer [--archive CHEMIN]  idem + état dans $MEDIA_CFG_ETAT/config-restauration.etat (600)
#
# Contrôles : 1) les deux copies (pool, NVMe) : sha256 de chacune, même archive la plus récente ; zstd -t ; chemins sûrs (ni absolu, ni « .. »)
#   2) extraction complète (propriétaires numériques conservés) 3) CHAQUE base SQLite (reconnue par son en-tête) : PRAGMA integrity_check = ok,
#   tables non vides pour les bases clés, comptes comparés aux bases vivantes (alerte si < 50 %) 4) CHAQUE .json se lit ; CHAQUE ligne des .jsonl se lit
#   5) pièces non reconstructibles présentes (repères, goûts, Ma liste, Garder/état, relais assistant, unités, Séance, réglages TV, clé d'appairage TV)
#   6) secrets exclus ABSENTS (ssd-prive*, rclone.conf, rclone-crypt*, disque-proche*) 7) scripts : python compilable, shell « bash -n »
#   8) unités media-* / prive-* / hors-site-* vivantes présentes dans l'archive (différence = avertissement).
# Verdict : OK (0), OK AVEC RÉSERVES (0), ÉCHEC (1), usage (2). Un échec déclenche OnFailure= (ntfy) dans l'unité systemd.
# Archives chiffrées (22/12/2026, audit M-8) : media-config-*.tar.zst.gpg (gpg AES256, clé secrets/sauvegarde-config.cle) ; les anciennes archives en clair
#   (media-config-*.tar.zst) restent lisibles. Le déchiffrement se fait EN FLUX (gpg -> zstd -> tar) : le clair de l'archive ne touche jamais le disque ;
#   seule l'extraction de contrôle va dans /dev/shm (ou /var/tmp), supprimée à la fin comme avant. La clé et GNUPGHOME jetable ne sont jamais affichés.
#   Contrôle supplémentaire : la clé de chiffrement elle-même est ABSENTE de l'archive (elle est exclue).
# 22/12/2026 (restauration-essai-20261222) : + notes.db, vus.db, certificats TLS, known_hosts de la box, Dockerfile de l'image locale, .env, MANIFESTE.txt,
#   services du compose (archive / vivant), fichiers de secrets (archive / vivant), repère « clé copiée hors station ».
#   Essai complet (copie de la pile démarrée dans un bac isolé) : scripts/restauration-essai-complet.sh.
# Les fichiers de l'archive contiennent des secrets : ils sont lus (JSON valide) mais jamais affichés.
import ast, glob, json, os, re, shutil, signal, sqlite3, subprocess, sys, tarfile, tempfile, time
from pathlib import Path
import shlex

PILE = Path("/srv/media-stack")
DEST = Path(os.environ.get("MEDIA_SAUV_DEST", "/srv/media/library/.sauvegardes-config"))
DEST2 = Path(os.environ.get("MEDIA_SAUV_DEST2", "/var/lib/media-sauvegardes"))
ETAT = Path(os.environ.get("MEDIA_CFG_ETAT", "/var/lib/media-bilan"))
CLE = os.environ.get("MEDIA_SAUV_CLE", str(PILE / "secrets/sauvegarde-config.cle"))
GNUPG = None                               # dossier GNUPGHOME jetable (créé à la demande, supprimé par nettoyer)
PLANCHER_ARCHIVE = 20 * 1024 * 1024        # en dessous : archive certainement tronquée (la normale est ≈ 300 Mo)
RATIO_COMPTE = 0.5                         # restauré / vivant : en dessous, base jugée vidée (avertissement)

# pièces dont la perte ne se répare pas en quelques minutes : (chemin dans l'archive, taille mini en octets)
PIECES = [
    ("srv/media-stack/config/reperes/reperes.db", 1_000_000),                # repères de génériques : plusieurs nuits de calcul
    ("srv/media-stack/config/demandes/data/reperes.db", 4096),               # signalements de repères
    ("srv/media-stack/config/demandes/data/gouts.db", 4096),                 # goûts
    ("srv/media-stack/config/demandes/data/etat.db", 4096),                  # demandes, « Garder », état des notifications
    ("srv/media-stack/config/demandes/data/dispo.db", 4096),
    ("srv/media-stack/config/demandes/data/ma-liste.json", 2),               # Ma liste
    ("srv/media-stack/config/maliste-etat.json", 2),
    ("srv/media-stack/config/demandes/data/gouts-reglages.json", 2),
    ("srv/media-stack/config/demandes/data/quota.json", 2),
    ("srv/media-stack/config/demandes/data/visionnage/etat.json", 2),        # journal de visionnage (les .jsonl suivent dès la 1re séance)
    ("srv/media-stack/config/demandes/data/collections/collections.json", 100),
    ("srv/media-stack/config/integrite/etat.json", 100),
    ("srv/media-stack/config/radarr/radarr.db", 4096), ("srv/media-stack/config/sonarr/sonarr.db", 4096),
    ("srv/media-stack/config/prowlarr/prowlarr.db", 4096),
    ("srv/media-stack/compose.yaml", 100), ("srv/media-stack/GUIDE.md", 100),
    ("srv/media-stack/scripts/sauvegarder-configs.sh", 100),
    ("srv/media-stack/secrets/tv-lg-c4.json", 2),                            # clé d'appairage TV (sauvegardée avec les secrets, archive 600)
    ("srv/media-stack/outils/box/kodi-rpc.py", 10),
    ("usr/local/lib/media-assistant/media-assistant-relais.py", 1000),
    ("etc/systemd/system/media-assistant.service", 100),
    ("etc/fstab", 10),
    ("etc/systemd/journald.conf.d/91-ssd-ram.conf", 10),                     # journal en RAM (22/12)
    ("etc/systemd/system/media-ata5-veille.service", 50), ("etc/systemd/system/media-journal-archive.timer", 50),
    ("etc/systemd/system/media-garde-devnull.timer", 50), ("etc/systemd/system/media-ssd-usure.timer", 50),
    ("etc/systemd/system/media-series-montee.timer", 50), ("etc/systemd/system/media.slice", 50), ("srv/media-stack/scripts/media-slice.sh", 50),
    ("srv/media-stack/scripts/journal-archive.sh", 50), ("srv/media-stack/scripts/ssd-usure.sh", 50), ("srv/media-stack/scripts/garde-devnull.sh", 50),
    ("srv/media/library/seance/historique.json", 2),                         # historique des séances (le pool, lui, garde les MKV)
    ("srv/media/library/seance/seance.json", 2),
    ("srv/media/library/seance/clips/demos/provenance.json", 2),            # provenance des démos (les fichiers eux-mêmes ne sont pas sauvegardés)
    # 22/12/2026 (restauration-essai-20261222) : pièces vérifiées par l'essai de restauration complet, sans contrôle jusque-là
    ("srv/media-stack/config/demandes/data/notes.db", 4096),                 # notes (notes-20261222)
    ("srv/media-stack/config/demandes/data/vus.db", 4096),                   # vus / masqués
    ("srv/media-stack/secrets/tls/demandes.crt", 100), ("srv/media-stack/secrets/tls/demandes.key", 100),   # certificat TLS du 8484
    ("srv/media-stack/config/porte/app/porte.py", 1000), ("srv/media-stack/secrets/porte.env", 20),   # pwa-flux-20261223 : point d'entrée stable 8480 / 8484
    ("srv/media-stack/secrets/tls/ca.crt", 100), ("srv/media-stack/secrets/tls/ca.key", 100),              # AC maison (installée sur les téléphones)
    ("srv/media-stack/config/kodi-ssh/known_hosts", 10),                     # empreinte SSH de la box
    ("srv/media-stack/config/trailers/build/Dockerfile", 50),                # recette de l'image locale media-trailers (et media-dovi:1)
    ("srv/media-stack/config/decypharr/config.json", 50),
    ("srv/media-stack/.env", 50), ("srv/media-stack/MANIFESTE.txt", 50),
    ("etc/logrotate.d/media-pile", 50),
]
# Autre maison (kit d'installation, kit-publication-20261223) : liste propre lue dans $MEDIA_PIECES_ATTENDUES (défaut plan/pieces-attendues.txt,
# le même fichier que sauvegarder-configs.sh --verifier) : « chemin [taille mini] » par ligne, # = commentaire. Fichier absent : liste ci-dessus.
PIECES_FICHIER = Path(os.environ.get("MEDIA_PIECES_ATTENDUES", str(PILE / "plan/pieces-attendues.txt")))
if PIECES_FICHIER.is_file():
    PIECES = [(c[0], int(c[1]) if len(c) > 1 else 1) for c in (l.split() for l in PIECES_FICHIER.read_text(encoding="utf-8").splitlines())
              if c and not c[0].startswith("#")]

# repère posé par jmorin quand la clé de chiffrement des archives est recopiée HORS de la station (gestionnaire de mots de passe) :
#   touch /var/lib/media-bilan/cle-sauvegarde-hors-station.ok   (sans ce repère : avertissement, car une panne du NVMe rendrait les deux copies illisibles)
REPERE_CLE = Path(os.environ.get("MEDIA_CLE_REPERE", "/var/lib/media-bilan/cle-sauvegarde-hors-station.ok"))
EXCLUS_ATTENDUS = [r"^srv/media-stack/secrets/sauvegarde-config\.cle", r"^srv/media-stack/secrets/ssd-prive", r"^srv/media-stack/secrets/rclone\.conf$", r"^srv/media-stack/secrets/rclone-crypt",
                   r"^srv/media-stack/secrets/disque-proche"]
BASES_NON_VIDES = {"reperes/reperes.db", "demandes/data/gouts.db", "radarr/radarr.db", "sonarr/sonarr.db", "demandes/data/dispo.db"}
BASES_MIN = 20
if PIECES_FICHIER.is_file():
    # autre maison (kit) : pile neuve, plus petite et sans les tâches de la station ; seuils de la station trop hauts
    # (essai du kit : archive de 1,7 Mo, 14 bases, dispo.db / gouts.db / reperes.db encore vides)
    PLANCHER_ARCHIVE, BASES_MIN = 512 * 1024, 5
    BASES_NON_VIDES = {"radarr/radarr.db", "sonarr/sonarr.db"}

TMP = None
nb_avert = 0
nb_echec = 0


def log(niv, msg):
    global nb_avert, nb_echec
    if niv == "AVERT": nb_avert += 1
    if niv == "ECHEC": nb_echec += 1
    # socle-20261224 (constat 2) : échecs et avertissements sur la sortie d'erreur, seule gardée au journal (60-journal-erreurs-socle-20261224.conf)
    print("%s %-5s %s" % (time.strftime("%H:%M:%S"), niv, msg), flush=True, file=sys.stderr if niv in ("ECHEC", "AVERT") else sys.stdout)


def nettoyer(*_):
    global TMP
    global GNUPG
    if TMP and os.path.isdir(TMP):
        shutil.rmtree(TMP, ignore_errors=True)
    TMP = None
    if GNUPG and os.path.isdir(GNUPG):
        subprocess.run(["gpgconf", "--kill", "gpg-agent"], env=dict(os.environ, GNUPGHOME=GNUPG), capture_output=True)
        shutil.rmtree(GNUPG, ignore_errors=True)
    GNUPG = None
    if _:
        sys.exit(1)


def archives(d):
    if not Path(d).is_dir():
        return []
    return sorted(list(Path(d).glob("media-config-*.tar.zst")) + list(Path(d).glob("media-config-*.tar.zst.gpg")), key=lambda p: p.name.split(".")[0])


def cmd_flux(a):
    """Commande shell produisant le tar.zst EN CLAIR d'une archive (déchiffrement en flux : rien n'est écrit sur disque)."""
    global GNUPG
    if str(a).endswith(".gpg"):
        if GNUPG is None:
            GNUPG = tempfile.mkdtemp(prefix="media-gnupg.", dir="/run"); os.chmod(GNUPG, 0o700)
        return "GNUPGHOME=%s gpg --batch --quiet --no-tty --pinentry-mode loopback --passphrase-file %s --decrypt %s" % (shlex.quote(GNUPG), shlex.quote(CLE), shlex.quote(str(a)))
    return "cat %s" % shlex.quote(str(a))


def somme_ok(a):
    s = Path(str(a) + ".sha256")
    if not s.is_file():
        return False
    return subprocess.run(["sha256sum", "-c", "--quiet", s.name], cwd=a.parent, capture_output=True).returncode == 0


def entete_sqlite(f):
    try:
        with open(f, "rb") as fh:
            return fh.read(15) == b"SQLite format 3"
    except OSError:
        return False


def compte_tables(chemin, ro=True):
    """{table: lignes} ; None si illisible. Lecture seule (base vivante : jamais modifiée)."""
    try:
        c = sqlite3.connect("file:%s?mode=ro" % chemin, uri=True, timeout=10)
        try:
            out = {}
            for (t,) in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'"):
                out[t] = c.execute('select count(*) from "%s"' % t.replace('"', '""')).fetchone()[0]
            return out
        finally:
            c.close()
    except sqlite3.Error:
        return None


def main():
    global TMP
    args = sys.argv[1:]
    if not args or args[0] not in ("--simuler", "--appliquer"):
        print("usage : %s --simuler|--appliquer [--archive CHEMIN]" % sys.argv[0], file=sys.stderr); return 2
    ecrire_etat = args[0] == "--appliquer"
    arch = None
    if "--archive" in args:
        arch = Path(args[args.index("--archive") + 1])
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, nettoyer)
    t0 = time.time()

    # 1) choix et intégrité des archives
    if arch is None:
        c2, c1 = archives(DEST2), archives(DEST)
        cand = [x[-1] for x in (c2, c1) if x]
        if not cand:
            log("ECHEC", "aucune archive de configuration"); return 1
        arch = max(cand, key=lambda p: p.name)
        for d, lst in ((DEST2, c2), (DEST, c1)):
            if not lst:
                log("AVERT" if d == DEST and not os.path.ismount("/srv/media/library") else "ECHEC", "aucune archive dans %s" % d); continue
            if lst[-1].name != arch.name:
                log("AVERT", "la copie %s n'a pas la plus récente (%s au lieu de %s)" % (d, lst[-1].name, arch.name))
            if not somme_ok(lst[-1]):
                log("ECHEC", "sha256 incorrect : %s" % lst[-1])
    else:
        if not somme_ok(arch): log("ECHEC", "sha256 incorrect : %s" % arch)
    taille = arch.stat().st_size
    log("INFO", "archive %s (%.0f Mo)" % (arch.name, taille / 1e6))
    if taille < PLANCHER_ARCHIVE:
        log("ECHEC", "archive trop petite (tronquée ?)")
    if str(arch).endswith(".gpg") and not os.path.isfile(CLE):
        log("ECHEC", "clé de chiffrement absente : impossible de déchiffrer %s" % arch.name); return 1
    r = subprocess.run("set -o pipefail; %s | zstd -tq" % cmd_flux(arch), shell=True, executable="/bin/bash", capture_output=True)
    if r.returncode != 0:
        log("ECHEC", "déchiffrement / zstd -t : %s" % r.stderr.decode(errors="replace")[:200]); return 1
    if str(arch).endswith(".gpg"):
        log("INFO", "déchiffrement gpg en flux : OK")

    # liste et chemins sûrs (lecture complète du tar)
    p = subprocess.Popen("set -o pipefail; %s | zstd -dcq" % cmd_flux(arch), shell=True, executable="/bin/bash", stdout=subprocess.PIPE)
    membres = {}
    brut = 0
    try:
        with tarfile.open(fileobj=p.stdout, mode="r|") as tf:
            for m in tf:
                n = m.name.lstrip("./")
                if n.startswith("/") or ".." in n.split("/"):
                    log("ECHEC", "chemin dangereux dans l'archive : %s" % n)
                if m.issym() or m.islnk():
                    tgt = m.linkname
                    res = os.path.normpath(os.path.join(os.path.dirname(n), tgt)) if m.issym() else tgt
                    if tgt.startswith("/") or res.startswith(".."):
                        log("ECHEC", "lien hors arbre : %s" % n)
                membres[n] = m.size if m.isreg() else 0
                brut += m.size if m.isreg() else 0
    finally:
        p.stdout.close(); p.wait()
    if p.returncode != 0:
        log("ECHEC", "lecture du tar interrompue"); return 1
    log("INFO", "%d entrées, %.0f Mo décompressés" % (len(membres), brut / 1e6))
    if nb_echec:
        return finir(ecrire_etat, arch, t0)

    # 2) extraction
    base = "/dev/shm" if shutil.disk_usage("/dev/shm").free > brut * 1.2 + 256 * 1024 ** 2 else "/var/tmp"
    if shutil.disk_usage(base).free < brut * 1.2:
        log("ECHEC", "place insuffisante dans %s" % base); return 1
    TMP = tempfile.mkdtemp(prefix="config-restau.", dir=base); os.chmod(TMP, 0o700)
    log("INFO", "extraction dans %s" % TMP)
    r = subprocess.run("set -o pipefail; %s | zstd -dcq | tar -xpf - -C %s --numeric-owner" % (cmd_flux(arch), shlex_q(TMP)), shell=True, executable="/bin/bash", capture_output=True)
    if r.returncode != 0:
        log("ECHEC", "extraction : %s" % r.stderr.decode(errors="replace")[:300]); return finir_net(ecrire_etat, arch, t0)
    T = Path(TMP)

    # 3) bases SQLite
    nb_db = 0
    for f in sorted(T.rglob("*")):
        if not f.is_file() or f.is_symlink() or f.stat().st_size < 100 or not entete_sqlite(f):
            continue
        rel = str(f.relative_to(T))
        nb_db += 1
        try:
            c = sqlite3.connect("file:%s?mode=ro" % f, uri=True, timeout=10)
            res = c.execute("PRAGMA integrity_check").fetchone()[0]
            c.close()
        except sqlite3.Error as e:
            res = "erreur : %s" % e
        if res != "ok":
            log("ECHEC", "integrity_check %s : %s" % (rel, res[:120])); continue
        court = rel.replace("srv/media-stack/config/", "")
        cr = compte_tables(str(f))
        vivant = PILE / rel.replace("srv/media-stack/", "") if rel.startswith("srv/media-stack/") else None
        cv = compte_tables(str(vivant)) if vivant and vivant.is_file() else None
        if cr is None:
            log("ECHEC", "base illisible : %s" % rel); continue
        if court in BASES_NON_VIDES and sum(cr.values()) == 0:
            log("ECHEC", "base vide : %s" % court)
        if cv:
            for t, n in cv.items():
                if n >= 20 and cr.get(t, 0) < n * RATIO_COMPTE:
                    log("AVERT", "%s : table %s %d lignes restaurées pour %d en vivant" % (court, t, cr.get(t, 0), n))
        log("INFO", "ok  %-46s %2d tables, %9d lignes" % (court, len(cr), sum(cr.values())))
    log("INFO", "bases SQLite contrôlées : %d (integrity_check ok)" % nb_db)
    if nb_db < BASES_MIN:
        log("ECHEC", "trop peu de bases (%d) : archive incomplète ?" % nb_db)

    # 4) JSON / JSONL
    nj = nl = 0
    for f in sorted(T.rglob("*.json")):
        if f.is_file() and not f.is_symlink():
            try:
                with open(f, encoding="utf-8") as fh: json.load(fh)
                nj += 1
            except Exception as e:
                log("ECHEC", "JSON illisible : %s (%s)" % (f.relative_to(T), type(e).__name__))
    for f in sorted(T.rglob("*.jsonl")):
        try:
            with open(f, encoding="utf-8") as fh:
                for i, ligne in enumerate(fh, 1):
                    if ligne.strip(): json.loads(ligne)
            nl += 1
        except Exception as e:
            log("ECHEC", "JSONL illisible : %s (ligne %s)" % (f.relative_to(T), i))
    log("INFO", "JSON lus : %d ; JSONL lus : %d" % (nj, nl))

    # 5) pièces attendues
    for rel, mini in PIECES:
        f = T / rel
        if not f.is_file():
            log("ECHEC", "pièce absente : %s" % rel)
        elif f.stat().st_size < mini:
            log("ECHEC", "pièce trop petite : %s (%d o)" % (rel, f.stat().st_size))
    # tv-lg-c4.json : droits conservés (600) et propriétaire
    k = T / "srv/media-stack/secrets/tv-lg-c4.json"
    if k.is_file() and (k.stat().st_mode & 0o077):
        log("AVERT", "secrets/tv-lg-c4.json : droits trop ouverts dans l'archive (%o)" % (k.stat().st_mode & 0o777))
    # propriétaire 985:966 des configurations applicatives (restauration fidèle)
    for rel in ("srv/media-stack/config/radarr/radarr.db", "srv/media-stack/config/demandes/data/gouts.db"):
        f = T / rel
        if f.is_file() and (f.stat().st_uid, f.stat().st_gid) != (985, 966):
            log("AVERT", "propriétaire %s:%s au lieu de 985:966 : %s" % (f.stat().st_uid, f.stat().st_gid, rel))

    # 6) exclusions de secrets respectées
    for rx in EXCLUS_ATTENDUS:
        if any(re.search(rx, n) for n in membres):
            log("ECHEC", "secret exclu présent dans l'archive : motif %s" % rx)

    # 7) code : python compilable, shell valide
    npy = nsh = 0
    for f in sorted((T / "srv/media-stack/scripts").glob("*.py")):
        try:
            ast.parse(f.read_text(encoding="utf-8"), str(f)); npy += 1
        except SyntaxError as e:
            log("ECHEC", "python invalide : %s (ligne %s)" % (f.name, e.lineno))
    for f in sorted((T / "srv/media-stack/scripts").glob("*.sh")):
        if subprocess.run(["bash", "-n", str(f)], capture_output=True).returncode != 0:
            log("ECHEC", "shell invalide : %s" % f.name)
        else:
            nsh += 1
    log("INFO", "scripts : %d python, %d shell valides" % (npy, nsh))

    # 8) unités vivantes présentes dans l'archive
    vivantes = [Path(u) for pat in ("media-*", "media.slice", "prive-*", "hors-site-*") for u in glob.glob("/etc/systemd/system/" + pat) if os.path.isfile(u)]
    manque = diff = 0
    for u in vivantes:
        a = T / "etc/systemd/system" / u.name
        if not a.is_file():
            manque += 1; log("AVERT", "unité absente de l'archive (créée depuis la sauvegarde ?) : %s" % u.name)
        elif a.read_bytes() != u.read_bytes():
            diff += 1; log("AVERT", "unité modifiée depuis la sauvegarde : %s" % u.name)
    log("INFO", "unités vivantes : %d ; absentes : %d ; différentes : %d" % (len(vivantes), manque, diff))
    # 22/12/2026 (restauration-essai-20261222) : services du compose, fichiers de secrets, manifeste « hôte », clé hors station
    def services(f):
        try:
            noms, dedans = [], False
            for l in Path(f).read_text(encoding="utf-8").splitlines():
                if re.match(r"^services:\s*$", l): dedans = True; continue
                if dedans and re.match(r"^\S", l) and not l.startswith("#"): dedans = False
                m = re.match(r"^  ([A-Za-z0-9_-]+):\s*(#.*)?$", l) if dedans else None
                if m: noms.append(m.group(1))
            return set(noms)
        except OSError:
            return set()
    sa, sv = services(T / "srv/media-stack/compose.yaml"), services(PILE / "compose.yaml")
    if not sa:
        log("ECHEC", "compose.yaml de l'archive : aucun service lu")
    elif sv - sa:
        log("AVERT", "services du compose vivant absents de l'archive (ajoutés depuis ?) : %s" % ", ".join(sorted(sv - sa)))
    log("INFO", "compose : %d services dans l'archive, %d en vivant" % (len(sa), len(sv)))
    exclus = re.compile(r"^(ssd-prive|rclone\.conf$|rclone-crypt|disque-proche|sauvegarde-config\.cle$)")
    sec_v = {str(f.relative_to(PILE / "secrets")) for f in (PILE / "secrets").rglob("*") if f.is_file()}
    sec_a = {str(f.relative_to(T / "srv/media-stack/secrets")) for f in (T / "srv/media-stack/secrets").rglob("*") if f.is_file()} if (T / "srv/media-stack/secrets").is_dir() else set()
    manq = sorted(x for x in sec_v - sec_a if not exclus.match(x))
    if manq:
        log("AVERT", "fichiers de secrets vivants absents de l'archive : %d (noms : %s)" % (len(manq), ", ".join(manq)[:200]))
    mf = T / "srv/media-stack/MANIFESTE.txt"
    if mf.is_file() and "== unités" not in mf.read_text(encoding="utf-8", errors="replace"):
        log("AVERT", "MANIFESTE.txt sans l'état d'activation des unités (archive antérieure au 22/12/2026 soir ?)")
    if str(arch).endswith(".gpg") and not REPERE_CLE.exists():
        log("AVERT", "clé de chiffrement des archives : aucune copie hors station déclarée (%s absent) ; sans elle, une panne du disque système rend toutes les archives illisibles" % REPERE_CLE)
    # relais assistant : copie installée == copie de scripts/ == archive
    rel = Path("/usr/local/lib/media-assistant/media-assistant-relais.py")
    ar = T / "usr/local/lib/media-assistant/media-assistant-relais.py"
    if ar.is_file() and rel.is_file() and ar.read_bytes() != rel.read_bytes():
        log("AVERT", "relais assistant : la copie installée a changé depuis la sauvegarde")
    return finir_net(ecrire_etat, arch, t0)


def shlex_q(x):
    import shlex
    return shlex.quote(str(x))


def finir_net(ecrire_etat, arch, t0):
    nettoyer()
    return finir(ecrire_etat, arch, t0)


def finir(ecrire_etat, arch, t0):
    verdict = "ECHEC" if nb_echec else ("OK AVEC RESERVES" if nb_avert else "OK")
    log("INFO", "VERDICT : %s (%d échec, %d avertissement) en %.0f s ; dossier temporaire supprimé" % (verdict, nb_echec, nb_avert, time.time() - t0))
    if ecrire_etat:
        try:
            ETAT.mkdir(parents=True, exist_ok=True)
            tmp = ETAT / ".config-restauration.etat.tmp"
            tmp.write_text("%s %s archive=%s echecs=%d avertissements=%d\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), verdict, arch.name, nb_echec, nb_avert))
            os.chmod(tmp, 0o600); os.replace(tmp, ETAT / "config-restauration.etat")
        except OSError as e:
            log("AVERT", "état non écrit : %s" % e)
    return 1 if nb_echec else 0


if __name__ == "__main__":
    try:
        rc = main()
    except SystemExit:
        raise
    except Exception as e:
        import traceback; traceback.print_exc(); log("ECHEC", "exception imprévue : %s" % type(e).__name__); rc = 1
    finally:
        nettoyer()
    sys.exit(rc)
