#!/usr/bin/env python3
"""nuc-pret.py : la nouvelle machine est-elle prête à recevoir la pile ? Contrôle en LECTURE SEULE, à lancer SUR LA MACHINE CIBLE.

  python3 -I nuc-pret.py [--archive A.tar.zst.gpg --cle C] [--jour-j] [--json]
         [--fstab F] [--crypttab F] [--manifeste F] [--env F]        (fichiers de l'ancienne machine, à défaut de l'archive)
         [--uuid UUID ...] [--adresse IP] [--uid N --gid N] [--nom-tailscale NOM.ts.net] [--fuseau Europe/Paris]

Relève : système (Ubuntu ou Debian, architecture), processeur, mémoire, place, interface réseau et adresse, ports de la pile libres, disques attendus
(UUID de /etc/fstab, de /etc/crypttab et du registre config/disques.json de l'archive), paquets de migrer.sh (mergerfs...), système de fichiers ntfs3,
utilisateur media et ses numéros, Tailscale, horloge et fuseau. Chaque ligne dit PRÊT, À FAIRE ou BLOQUANT, avec l'action à mener.
  - avant le jour J, les disques et l'adresse de l'ancienne machine manquent forcément : « À FAIRE » ; avec --jour-j, ils deviennent « BLOQUANT » ;
  - une mesure impossible (fichier illisible, commande absente) n'est JAMAIS « PRÊT » : elle est « À FAIRE : non mesuré » ;
  - sur l'ANCIENNE machine (/srv/media-stack présent et non posé par migrer.sh), le contrôle le dit et s'arrête : BLOQUANT.
Code de sortie : 0 tout est prêt ; 3 il reste des « À FAIRE » ; 1 au moins un « BLOQUANT » ; 2 usage.
Rien n'est écrit sur la machine (l'archive, si elle est donnée, est lue en flux ; un dossier temporaire de gpg est créé puis effacé).
Bibliothèque standard seulement."""
import json, os, re, shutil, subprocess, sys, tarfile, tempfile

PRET, AFAIRE, BLOQUANT = "PRÊT", "À FAIRE", "BLOQUANT"
# ports publiés par la pile (même liste que migrer.sh, étape « ports »)
PORTS = (445, 2586, 3010, 3579, 6767, 7878, 7889, 8191, 8282, 8480, 8481, 8484, 8485, 8989, 9696, 11011)
# paquets exigés par migrer.sh (PAQUETS)
PAQUETS = ("ca-certificates curl git jq sqlite3 zstd gnupg rsync openssl python3 python3-venv fuse3 iproute2 procps mergerfs nftables logrotate "
           "smartmontools cryptsetup smbclient ffmpeg util-linux").split()
DISQUES_RE = re.compile(r"^[^#\s]+\s+/(srv/media|mnt/media|mnt/prive)")
UUID_RE = re.compile(r"^[0-9a-fA-F][0-9a-fA-F-]{6,}$")


def lire(chemin):
    try:
        with open(chemin, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def commande(args, delai=20):
    """Sortie standard d'une commande de lecture, ou None si elle manque ou échoue."""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=delai, env=dict(os.environ, LC_ALL="C"))
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def contexte(**remplacements):
    c = {"os_release": "/etc/os-release", "cpuinfo": "/proc/cpuinfo", "meminfo": "/proc/meminfo", "passwd": "/etc/passwd", "group": "/etc/group",
         "tcp": ["/proc/net/tcp", "/proc/net/tcp6"], "by_uuid": "/dev/disk/by-uuid", "filesystems": "/proc/filesystems", "racine": "/",
         "pile": "/srv/media-stack", "migration": "/var/lib/media-migration", "net": "/sys/class/net", "cmd": commande,
         "machine": os.uname().machine, "euid": os.geteuid(), "modules": "/lib/modules/" + os.uname().release, "usage": shutil.disk_usage}
    c.update(remplacements)
    return c


# ---------------------------------------------------------------------------------------------------------------- archive
def lire_archive(archive, cle):
    """Pièces utiles de l'archive chiffrée, lues en flux (rien n'est extrait sur disque). Renvoie {nom: texte} ou lève OSError."""
    voulues = {"srv/media-stack/.env": "env", "srv/media-stack/MANIFESTE.txt": "manifeste", "etc/fstab": "fstab", "etc/crypttab": "crypttab",
               "srv/media-stack/config/disques.json": "disques"}
    home = tempfile.mkdtemp(prefix="nuc-pret-gpg.")
    os.chmod(home, 0o700)
    env = dict(os.environ, GNUPGHOME=home, LC_ALL="C")
    out = {}
    try:
        g = subprocess.Popen(["gpg", "--batch", "--quiet", "--no-tty", "--pinentry-mode", "loopback", "--passphrase-file", cle, "--decrypt", archive],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
        z = subprocess.Popen(["zstd", "-dcq"], stdin=g.stdout, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        g.stdout.close()
        try:
            with tarfile.open(fileobj=z.stdout, mode="r|") as t:
                for m in t:
                    k = voulues.get(m.name.lstrip("./"))
                    if k and m.isfile() and m.size < 20_000_000:
                        out[k] = t.extractfile(m).read().decode("utf-8", "replace")
        except tarfile.TarError as e:
            raise OSError("archive illisible (mauvaise clé ou archive abîmée) : %s" % e)
        finally:
            z.stdout.close()
            for p in (z, g):
                p.kill() if p.poll() is None else None
                p.wait()
    finally:
        subprocess.run(["gpgconf", "--kill", "gpg-agent"], env=env, capture_output=True)
        shutil.rmtree(home, ignore_errors=True)
    if "env" not in out:
        raise OSError("archive sans srv/media-stack/.env : pas une archive de la pile ?")
    return out


def analyser_origine(pieces):
    """{lan_ip, uid, gid, disques: [(uuid, cible, type, origine)], fstab: [lignes]} d'après les pièces de l'ancienne machine."""
    o = {"lan_ip": None, "uid": None, "gid": None, "disques": [], "tailscale": None}
    e = pieces.get("env") or ""
    m = re.search(r"^LAN_IP=(\S+)", e, re.M)
    o["lan_ip"] = m.group(1) if m else None
    man = pieces.get("manifeste") or ""
    m = re.search(r"^  media:(\d+):(\d+)$", man, re.M)
    if m:
        o["uid"], o["gid"] = int(m.group(1)), int(m.group(2))
    else:
        for cle, k in (("PUID", "uid"), ("PGID", "gid")):
            m = re.search(r"^%s=(\d+)" % cle, e, re.M)
            o[k] = int(m.group(1)) if m else None
    m = re.search(r"https://([a-z0-9.-]+\.ts\.net)", (pieces.get("manifeste") or "") + "\n" + (pieces.get("env") or ""))
    o["tailscale"] = m.group(1) if m else None
    for l in (pieces.get("fstab") or "").splitlines():
        if not DISQUES_RE.match(l):
            continue
        p = l.split()
        if len(p) >= 3 and p[0].startswith("UUID="):
            o["disques"].append((p[0][5:], p[1], p[2], "fstab"))
        elif len(p) >= 3 and p[2] in ("ntfs3", "fuse.mergerfs", "ext4", "xfs", "btrfs", "exfat", "ntfs"):
            o["disques"].append((None, p[1], p[2], "fstab"))
    for l in (pieces.get("crypttab") or "").splitlines():
        p = l.split()
        if len(p) >= 2 and not l.lstrip().startswith("#") and p[1].startswith("UUID="):
            o["disques"].append((p[1][5:], "coffre " + p[0], "luks", "crypttab"))
    try:
        for d in json.loads(pieces.get("disques") or "{}").get("disques", []):
            i = d.get("id") or ""
            if i.startswith("uuid:"):
                o["disques"].append((i[5:], d.get("montage") or d.get("nom") or "?", d.get("systeme") or "?", "registre"))
    except (ValueError, AttributeError):
        pass
    return o


# ---------------------------------------------------------------------------------------------------------------- contrôles
def verifier(ctx, opt):
    """Liste de (statut, titre, détail, action). Fonction pure : tout vient de ctx et de opt."""
    R = []
    jj = opt.get("jour_j", False)
    o = opt.get("origine") or {}

    def ajout(s, t, d, a=""):
        R.append((s, t, d, a))

    # --- ancienne machine ?
    pile, mig = ctx["pile"], ctx["migration"]
    if os.path.exists(os.path.join(pile, "compose.yaml")) and not os.path.exists(os.path.join(mig, "pose-migration.txt")):
        ajout(BLOQUANT, "machine", "%s existe et n'a pas été posé par migrer.sh : c'est l'ANCIENNE machine" % pile,
              "lancer ce contrôle sur la NOUVELLE machine (rien n'est fait ici)")
        return R
    if ctx["euid"] != 0:
        ajout(AFAIRE, "droits", "pas en root : paquets, Docker et disques ne sont relevés qu'en partie", "relancer avec sudo")

    # --- système
    osr = lire(ctx["os_release"])
    if osr is None:
        ajout(AFAIRE, "système", "non mesuré (os-release illisible)", "vérifier la distribution à la main")
    else:
        d = dict(l.split("=", 1) for l in osr.splitlines() if "=" in l and not l.startswith("#"))
        ident, ver, nom = d.get("ID", "").strip('"'), d.get("VERSION_ID", "").strip('"'), d.get("PRETTY_NAME", "").strip('"')
        try:
            v = float(ver)
        except ValueError:
            v = None
        if ident not in ("ubuntu", "debian"):
            ajout(BLOQUANT, "système", "%s : migrer.sh n'est prévu que pour Ubuntu ou Debian" % (nom or ident), "installer Ubuntu Server ou Debian 13")
        elif v is None:
            ajout(AFAIRE, "système", "%s : version non mesurée" % nom, "vérifier à la main")
        elif (ident == "ubuntu" and v < 22.04) or (ident == "debian" and v < 12):
            ajout(AFAIRE, "système", "%s : ancien (noyau ntfs3 et paquets mergerfs/Docker incertains)" % nom, "installer Ubuntu 24.04 ou plus, ou Debian 13")
        else:
            ajout(PRET, "système", nom + " (le dépôt Docker de cette version est vérifié par --preparer, jamais essayé sur Ubuntu : voir MIGRATION-NUC.md)")
    arch = ctx["machine"]
    ajout(PRET if arch in ("x86_64", "aarch64") else BLOQUANT, "architecture", arch, "" if arch in ("x86_64", "aarch64") else "amd64 ou arm64 exigé")

    # --- processeur, mémoire, place
    cpu = lire(ctx["cpuinfo"])
    if cpu is None:
        ajout(AFAIRE, "processeur", "non mesuré", "relever à la main (nproc)")
    else:
        n = len(re.findall(r"^processor\s*:", cpu, re.M)) or None
        m = re.search(r"^(model name|Model)\s*:\s*(.+)$", cpu, re.M)
        nom = m.group(2).strip() if m else "?"
        if not n:
            ajout(AFAIRE, "processeur", "non mesuré", "relever à la main (nproc)")
        elif n >= 4:
            ajout(PRET, "processeur", "%d cœurs, %s" % (n, nom))
        elif n >= 2:
            ajout(AFAIRE, "processeur", "%d cœurs (%s) : 4 conseillés (premier démarrage de Radarr et Sonarr, ffmpeg)" % (n, nom), "acceptable si la machine fait peu de travail de nuit")
        else:
            ajout(BLOQUANT, "processeur", "%d cœur (%s)" % (n, nom), "machine trop petite")
    mem = lire(ctx["meminfo"])
    mo = None
    if mem:
        m = re.search(r"^MemTotal:\s+(\d+) kB", mem, re.M)
        mo = int(m.group(1)) // 1024 if m else None
    if mo is None:
        ajout(AFAIRE, "mémoire", "non mesurée", "relever à la main (free -m)")
    elif mo >= 15000:
        ajout(PRET, "mémoire", "%d Mo" % mo)
    elif mo >= 7000:
        ajout(AFAIRE, "mémoire", "%d Mo : 8 Go ont suffi à l'essai du 23/12, 16 Go sont conseillés (pointes de plusieurs Go)" % mo, "ajouter de la mémoire si possible")
    elif mo >= 4000:
        ajout(AFAIRE, "mémoire", "%d Mo : trop juste pour les 19 conteneurs" % mo, "ajouter de la mémoire avant le jour J")
    else:
        ajout(BLOQUANT, "mémoire", "%d Mo" % mo, "au moins 8 Go")
    try:
        u = ctx["usage"](ctx["racine"])
        go = u.free / 1e9
        if go >= 40:
            ajout(PRET, "place", "%.0f Go libres sur %s" % (go, ctx["racine"]))
        elif go >= 20:
            ajout(AFAIRE, "place", "%.0f Go libres : images (3 Go), archive (1,5 Go) et sa copie extraite, bases, journaux : 40 Go conseillés" % go, "libérer ou agrandir")
        else:
            ajout(BLOQUANT, "place", "%.0f Go libres sur %s" % (go, ctx["racine"]), "au moins 20 Go (40 conseillés)")
    except OSError:
        ajout(AFAIRE, "place", "non mesurée", "relever à la main (df -h /)")

    # --- réseau
    adresse = opt.get("adresse") or o.get("lan_ip")
    ifs = {}
    sortie = ctx["cmd"](["ip", "-4", "-o", "addr", "show"])
    if sortie is None:
        ajout(AFAIRE, "réseau", "non mesuré (commande ip absente ou en échec)", "relever à la main (ip -4 addr)")
    else:
        for l in sortie.splitlines():
            p = l.split()
            if len(p) >= 4 and p[1] != "lo":
                ifs.setdefault(p[1], []).append(p[3].split("/")[0])
        physiques = {k: v for k, v in ifs.items() if not re.match(r"(docker|br-|veth|tailscale|virbr|wg|tun)", k)}
        if not physiques:
            ajout(BLOQUANT, "interface réseau", "aucune interface avec une adresse IPv4", "brancher le câble Ethernet et vérifier le DHCP")
        else:
            for k, v in sorted(physiques.items()):
                wifi = os.path.isdir(os.path.join(ctx["net"], k, "wireless"))
                if wifi:
                    ajout(AFAIRE, "interface réseau", "%s (%s) est en Wi-Fi" % (k, ", ".join(v)), "utiliser un câble Ethernet (le serveur de la maison ne doit pas passer par le Wi-Fi)")
                else:
                    ajout(PRET, "interface réseau", "%s : %s" % (k, ", ".join(v)))
        if not adresse:
            ajout(AFAIRE, "adresse du serveur", "adresse attendue inconnue : non vérifiable", "donner --archive et --cle, ou --adresse IP")
        elif any(adresse in v for v in ifs.values()):
            ajout(PRET, "adresse du serveur", "%s est portée par cette machine" % adresse)
        else:
            ajout(BLOQUANT if jj else AFAIRE, "adresse du serveur",
                  "%s (adresse de l'ancienne machine) n'est pas sur cette machine" % adresse,
                  "déplacer la réservation dans la box Internet, ancienne machine éteinte, puis redémarrer (MIGRATION-NUC.md, étapes 14-15)")

    # --- ports
    pris = set()
    lus = 0
    for f in ctx["tcp"]:
        t = lire(f)
        if t is None:
            continue
        lus += 1
        for l in t.splitlines()[1:]:
            p = l.split()
            if len(p) > 3 and p[3] == "0A":
                try:
                    pris.add(int(p[1].rsplit(":", 1)[1], 16))
                except ValueError:
                    pass
    if not lus:
        ajout(AFAIRE, "ports", "non mesurés (/proc/net/tcp illisible)", "relever à la main (ss -ltn)")
    else:
        gen = sorted(set(PORTS) & pris)
        if gen:
            ajout(BLOQUANT, "ports", "déjà pris sur cette machine : %s" % " ".join(map(str, gen)), "arrêter le logiciel qui les tient (ss -ltnp) : Samba (445), un autre serveur web...")
        else:
            ajout(PRET, "ports", "les %d ports de la pile sont libres" % len(PORTS))

    # --- disques
    fs = lire(ctx["filesystems"]) or ""
    attendus = list(o.get("disques") or []) + [(u, "(--uuid)", "?", "option") for u in opt.get("uuid", [])]
    vus = set()
    if not attendus:
        ajout(AFAIRE, "disques", "UUID attendus inconnus : non vérifiables", "donner --archive et --cle (ou --fstab, --crypttab, --uuid UUID)")
    for uuid, cible, typ, src in attendus:
        if uuid is None:
            continue
        if not UUID_RE.match(uuid) or (uuid.lower(), cible) in vus:
            continue
        vus.add((uuid.lower(), cible))
        try:
            noms = {n.lower() for n in os.listdir(ctx["by_uuid"])}
        except OSError:
            noms = None
        if noms is None:
            ajout(AFAIRE, "disque " + cible, "non mesuré (%s illisible)" % ctx["by_uuid"], "lsblk -f à la main")
        elif uuid.lower() in noms:
            ajout(PRET, "disque " + cible, "UUID %s présent (%s, source : %s)" % (uuid, typ, src))
        else:
            ajout(BLOQUANT if jj else AFAIRE, "disque " + cible, "UUID %s absent (%s, source : %s)" % (uuid, typ, src),
                  "brancher le disque (boîtier USB 3 ou baie) puis lsblk -f" if jj else "normal avant le jour J (le disque est encore dans l'ancienne machine)")
    types = {t for _, _, t, _ in attendus}
    if "ntfs3" in types or "ntfs" in types:
        noyau = any(l.split()[-1] == "ntfs3" for l in fs.splitlines() if l.split())
        module = False
        try:
            for r, _, fichiers in os.walk(os.path.join(ctx["modules"], "kernel", "fs", "ntfs3")):
                module = module or any(x.startswith("ntfs3.ko") for x in fichiers)
        except OSError:
            pass
        if not fs:
            ajout(AFAIRE, "ntfs3", "non mesuré (/proc/filesystems illisible)", "modprobe ntfs3 à la main")
        elif noyau or module:
            ajout(PRET, "ntfs3", "pilote du noyau présent (disque d'archives en NTFS ; jamais essayé sur la vraie bibliothèque)")
        else:
            ajout(BLOQUANT, "ntfs3", "le noyau n'a pas le pilote ntfs3", "noyau 5.15 ou plus ; à défaut ntfs-3g et type fuse dans fstab (non prévu par migrer.sh)")

    # --- paquets
    dpkg = ctx["cmd"](["dpkg-query", "-W", "-f", "${Package} ${db:Status-Abbrev}\n"])
    if dpkg is None:
        ajout(AFAIRE, "paquets", "non mesurés (dpkg-query absent)", "sudo ./migrer.sh --preparer --simuler")
    else:
        ok_ = {l.split()[0].split(":")[0] for l in dpkg.splitlines() if len(l.split()) >= 2 and l.split()[1].startswith("ii")}
        manq = [p for p in PAQUETS if p not in ok_]
        if "mergerfs" in manq:
            ajout(AFAIRE, "mergerfs", "paquet absent (le pool de la bibliothèque en dépend)", "sudo ./migrer.sh --preparer (apt : dépôt « universe » actif sur Ubuntu)")
        else:
            ajout(PRET, "mergerfs", "paquet présent")
        autres = [p for p in manq if p != "mergerfs"]
        if autres:
            ajout(AFAIRE, "paquets", "%d absents : %s" % (len(autres), " ".join(autres)), "sudo ./migrer.sh --preparer")
        else:
            ajout(PRET, "paquets", "les %d paquets de migrer.sh sont présents" % len(PAQUETS))
    dk = ctx["cmd"](["docker", "compose", "version", "--short"])
    ajout(PRET if dk else AFAIRE, "Docker", ("compose " + dk.strip()) if dk else "Docker ou le plugin compose absent", "" if dk else "sudo ./migrer.sh --preparer")

    # --- utilisateur et numéros
    uid = opt.get("uid") or o.get("uid") or 985
    gid = opt.get("gid") or o.get("gid") or 966
    origine_num = "" if (opt.get("uid") or o.get("uid")) else " (numéros par défaut de la pile : ni archive ni option)"
    pw, gr = lire(ctx["passwd"]), lire(ctx["group"])
    if pw is None or gr is None:
        ajout(AFAIRE, "utilisateur media", "non mesuré (passwd ou group illisible)", "getent passwd media")
    else:
        pu = [l.split(":") for l in pw.splitlines() if l.count(":") >= 6]
        gg = [l.split(":") for l in gr.splitlines() if l.count(":") >= 3]
        media = next((p for p in pu if p[0] == "media"), None)
        if media:
            if media[2] == str(uid) and media[3] == str(gid):
                ajout(PRET, "utilisateur media", "présent avec %d:%d comme l'origine%s" % (uid, gid, origine_num))
            else:
                ajout(BLOQUANT, "utilisateur media", "existe avec %s:%s au lieu de %d:%d" % (media[2], media[3], uid, gid),
                      "userdel media puis sudo ./migrer.sh --preparer (les fichiers et le disque d'archives portent %d:%d)" % (uid, gid))
        else:
            pris_u = next((p[0] for p in pu if p[2] == str(uid)), None)
            pris_g = next((g[0] for g in gg if g[2] == str(gid)), None)
            if pris_u or pris_g:
                ajout(BLOQUANT, "utilisateur media", "les numéros %d (utilisateur) ou %d (groupe) sont pris par : %s %s" % (uid, gid, pris_u or "-", pris_g or "-"),
                      "déplacer CE compte (usermod -u / groupmod -g vers un numéro libre), jamais l'inverse")
            else:
                ajout(AFAIRE, "utilisateur media", "absent, numéros %d:%d libres%s" % (uid, gid, origine_num), "sudo ./migrer.sh --preparer le crée")

    # --- Tailscale
    ts = ctx["cmd"](["tailscale", "status", "--json"])
    attendu = opt.get("nom_tailscale") or o.get("tailscale")
    if ts is None:
        ajout(AFAIRE, "Tailscale", "absent, arrêté ou non mesuré", "installer Tailscale, tailscale up ; HTTPS du tailnet à refaire à la main (MIGRATION-NUC.md)")
    else:
        try:
            j = json.loads(ts)
            etat = j.get("BackendState")
            dns = (j.get("Self") or {}).get("DNSName", "").rstrip(".")
        except ValueError:
            etat, dns = None, ""
        if etat != "Running":
            ajout(AFAIRE, "Tailscale", "état : %s" % (etat or "non mesuré"), "tailscale up")
        elif attendu and dns != attendu:
            ajout(AFAIRE, "Tailscale", "connecté sous %s, la pile attend %s" % (dns, attendu),
                  "libérer l'ancien nom (le retirer de la console Tailscale, renommer la machine) ou --nom-tailscale %s=%s au jour J" % (attendu, dns))
        elif not attendu:
            ajout(AFAIRE, "Tailscale", "connecté sous %s ; nom attendu inconnu" % dns, "donner --archive ou --nom-tailscale")
        else:
            ajout(PRET, "Tailscale", "connecté sous %s (redirections HTTPS « tailscale serve » : toujours à refaire à la main)" % dns)

    # --- horloge
    td = ctx["cmd"](["timedatectl", "show", "-p", "NTPSynchronized", "-p", "Timezone", "-p", "TimeUSec"])
    if td is None:
        ajout(AFAIRE, "horloge", "non mesurée (timedatectl absent)", "vérifier date et fuseau à la main")
    else:
        d = dict(l.split("=", 1) for l in td.splitlines() if "=" in l)
        fuseau = opt.get("fuseau", "Europe/Paris")
        if d.get("NTPSynchronized") != "yes":
            ajout(AFAIRE, "horloge", "non synchronisée (NTP)", "timedatectl set-ntp true ; les minuteries (01:30, 04:55...) dépendent de l'heure")
        elif d.get("Timezone") != fuseau:
            ajout(AFAIRE, "horloge", "synchronisée, mais fuseau %s au lieu de %s : les minuteries partiraient à la mauvaise heure" % (d.get("Timezone"), fuseau),
                  "timedatectl set-timezone %s" % fuseau)
        else:
            ajout(PRET, "horloge", "synchronisée, fuseau %s" % fuseau)
    return R


def resume(R):
    n = {s: sum(1 for r in R if r[0] == s) for s in (PRET, AFAIRE, BLOQUANT)}
    if n[BLOQUANT]:
        return 1, "BLOQUANT : %d point(s) empêchent la migration (%d à faire, %d prêts)" % (n[BLOQUANT], n[AFAIRE], n[PRET])
    if n[AFAIRE]:
        return 3, "À FAIRE : %d point(s) à régler avant le jour J (%d prêts)" % (n[AFAIRE], n[PRET])
    return 0, "PRÊT : %d contrôles, aucun écart" % n[PRET]


def main(argv):
    opt = {"uuid": []}
    fichiers = {}
    a = list(argv)
    try:
        while a:
            x = a.pop(0)
            if x == "--jour-j": opt["jour_j"] = True
            elif x == "--json": opt["json"] = True
            elif x in ("--archive", "--cle", "--fstab", "--crypttab", "--manifeste", "--env", "--adresse", "--nom-tailscale", "--fuseau"):
                opt[x[2:].replace("-", "_")] = a.pop(0)
            elif x == "--uuid": opt["uuid"].append(a.pop(0))
            elif x in ("--uid", "--gid"): opt[x[2:]] = int(a.pop(0))
            else: raise ValueError(x)
        if ("archive" in opt) != ("cle" in opt):
            raise ValueError("--archive et --cle vont ensemble")
    except (IndexError, ValueError) as e:
        print("usage : voir l'en-tête de ce script (%s)" % e, file=sys.stderr)
        return 2
    pieces = {}
    if "archive" in opt:
        try:
            pieces = lire_archive(os.path.realpath(opt["archive"]), os.path.realpath(opt["cle"]))
        except OSError as e:
            print("ARCHIVE : %s" % e, file=sys.stderr)
            return 2
    for k in ("fstab", "crypttab", "manifeste", "env"):
        if k in opt:
            t = lire(opt[k])
            if t is None:
                print("illisible : %s" % opt[k], file=sys.stderr)
                return 2
            pieces[k] = t
    opt["origine"] = analyser_origine(pieces)
    R = verifier(contexte(), opt)
    code, texte = resume(R)
    if opt.get("json"):
        print(json.dumps({"resultat": texte, "code": code, "controles": [dict(zip(("statut", "titre", "detail", "action"), r)) for r in R]}, ensure_ascii=False, indent=1))
    else:
        for s, t, d, act in R:
            print("%-8s %-18s %s" % (s, t, d))
            if act:
                print("%-8s %-18s -> %s" % ("", "", act))
        print("\nRÉSULTAT : " + texte)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
