#!/usr/bin/env python3
"""Test de nuit HORS LIGNE des bacs à sable durcissement-20261224 (plan/DURCISSEMENT-20261224.md).

Ne lance aucune tâche, n'écrit rien hors d'un dossier temporaire, aucun réseau. Vérifie, pour chaque unité de la liste UNITES de
scripts/durcissement-20261224.sh :
  1. le drop-in du dépôt existe, ne contient que des clés de bac à sable connues, et garde les protections de base
     (NoNewPrivileges, ProtectSystem strict ou full, ProtectHome, station IA inaccessible, filtre réseau, capacités bornées) ;
  2. ReadWritePaths ne rouvre jamais un dossier sensible (/, /etc, /root, /home, /usr, station IA) ;
  3. systemd-analyze verify de l'unité avec ce drop-in (copie dans un dossier prioritaire, SYSTEMD_UNIT_PATH) ne signale rien ;
  4. le drop-in posé dans /etc/systemd/system est identique au dépôt (s'il est posé : un drop-in absent est signalé comme retiré) ;
  5. contrôle du contrôleur : un drop-in volontairement faux est bien refusé par la même vérification ;
  6. bash -n du script de pose.
usage : python3 -I scripts/tests/durcissement-20261224-test.py    (code 0 = vert, 1 = rouge)
"""
import os, re, shutil, subprocess, sys, tempfile

PILE = "/srv/media-stack"
SCRIPT = PILE + "/scripts/durcissement-20261224.sh"
NOM = "50-durcissement-20261224.conf"
ETC = "/etc/systemd/system"
CLES = {"NoNewPrivileges", "ProtectSystem", "ReadWritePaths", "ProtectHome", "InaccessiblePaths", "PrivateTmp", "PrivateDevices",
        "ProtectKernelTunables", "ProtectKernelModules", "ProtectKernelLogs", "ProtectControlGroups", "ProtectClock", "ProtectHostname",
        "RestrictNamespaces", "RestrictRealtime", "RestrictSUIDSGID", "LockPersonality", "SystemCallFilter", "SystemCallArchitectures",
        "RestrictAddressFamilies", "IPAddressAllow", "IPAddressDeny", "PrivateNetwork", "CapabilityBoundingSet", "RuntimeDirectory",
        "RuntimeDirectoryPreserve"}
INTERDITS_RW = ("/", "/etc", "/root", "/home", "/usr", "/boot", "/var", "/srv", "/etc/autre-service", "/srv/autre-service-secrets", "/srv/autre-service-kb", "/srv/autre-service-app",
                "/opt", "/opt/autre-service", "/run")
CAPS_INTERDITES = ("CAP_SYS_ADMIN", "CAP_NET_ADMIN", "CAP_SYS_MODULE", "CAP_SYS_PTRACE", "CAP_SYS_RAWIO", "CAP_SETUID", "CAP_SETGID")

erreurs, ok = [], 0


def rouge(m):
    erreurs.append(m)
    print("ROUGE", m)


def unites():
    texte = open(SCRIPT, encoding="utf-8").read()
    bloc = re.search(r"^UNITES=\((.*?)^\)", texte, re.S | re.M).group(1)
    return [l.strip() for l in bloc.splitlines() if l.strip() and not l.strip().startswith("#")]


def lire(chemin):
    d, section = {}, None
    for n, l in enumerate(open(chemin, encoding="utf-8"), 1):
        l = l.strip()
        if not l or l.startswith("#"):
            continue
        if l.startswith("["):
            section = l
            continue
        if section != "[Service]" or "=" not in l:
            raise ValueError("ligne %d hors de [Service] ou illisible : %s" % (n, l[:60]))
        k, v = l.split("=", 1)
        d.setdefault(k, []).append(v)
    return d


def verify(unite, conf):
    """systemd-analyze verify de l'unité réelle avec `conf` comme drop-in prioritaire ; -> texte des remarques ('' = propre)."""
    t = tempfile.mkdtemp(prefix="durc-test.")
    try:
        os.makedirs("%s/%s.service.d" % (t, unite))
        shutil.copy(conf, "%s/%s.service.d/%s" % (t, unite, NOM))
        r = subprocess.run(["systemd-analyze", "verify", "--man=no", unite + ".service"], capture_output=True, text=True, timeout=120,
                           env=dict(os.environ, SYSTEMD_UNIT_PATH=t + ":", LC_ALL="C"))
        return "\n".join(l for l in (r.stdout + r.stderr).splitlines() if l.strip())
    finally:
        shutil.rmtree(t, ignore_errors=True)


def controler(unite):
    global ok
    src = "%s/scripts/%s.service.d/%s" % (PILE, unite, NOM)
    n0 = len(erreurs)
    if not os.path.isfile(src):
        return rouge("%s : drop-in absent du dépôt" % unite)
    try:
        d = lire(src)
    except ValueError as e:
        return rouge("%s : %s" % (unite, e))
    inconnues = set(d) - CLES
    if inconnues:
        rouge("%s : clés inattendues %s" % (unite, sorted(inconnues)))
    un = lambda k: (d.get(k) or [""])[-1]
    if un("NoNewPrivileges") != "yes": rouge("%s : NoNewPrivileges absent" % unite)
    if un("ProtectSystem") not in ("strict", "full"): rouge("%s : ProtectSystem ni strict ni full" % unite)
    if un("ProtectHome") != "yes": rouge("%s : ProtectHome absent" % unite)
    if "/etc/autre-service" not in un("InaccessiblePaths"): rouge("%s : station IA non masquée" % unite)
    if un("IPAddressDeny") != "any" and un("PrivateNetwork") != "yes" and un("IPAddressAllow"):
        rouge("%s : IPAddressAllow sans IPAddressDeny=any" % unite)
    caps = un("CapabilityBoundingSet").split()
    if not caps: rouge("%s : capacités non bornées" % unite)
    for c in CAPS_INTERDITES:
        if c in caps: rouge("%s : capacité %s accordée" % (unite, c))
    for rw in " ".join(d.get("ReadWritePaths", [])).split():
        p = rw.lstrip("-+")
        if not p.startswith("/"):
            rouge("%s : ReadWritePaths relatif %s" % (unite, rw))
        elif os.path.normpath(p) in INTERDITS_RW:
            rouge("%s : ReadWritePaths rouvre %s" % (unite, p))
    remarques = verify(unite, src)
    if remarques:
        rouge("%s : systemd-analyze verify : %s" % (unite, remarques[:300]))
    pose = "%s/%s.service.d/%s" % (ETC, unite, NOM)
    if not os.path.exists(pose):
        rouge("%s : drop-in non posé dans %s (retiré ? relancer durcissement-20261224.sh --appliquer %s)" % (unite, ETC, unite))
    elif open(pose, "rb").read() != open(src, "rb").read():
        rouge("%s : drop-in posé différent du dépôt" % unite)
    if len(erreurs) == n0:
        ok += 1
        print("ok   ", unite)


def controle_du_controleur(unite):
    """Un drop-in faux (valeur invalide, clé inconnue) doit être signalé par verify : sinon le test ne prouverait rien."""
    t = tempfile.mkdtemp(prefix="durc-faux.")
    try:
        faux = t + "/faux.conf"
        open(faux, "w").write("[Service]\nProtectSystem=peut-etre\nCleQuiNExistePas=1\n")
        if not verify(unite, faux):
            rouge("contrôle du contrôleur : un drop-in faux n'est pas détecté par systemd-analyze verify")
        else:
            print("ok    contrôle du contrôleur (drop-in faux détecté)")
    finally:
        shutil.rmtree(t, ignore_errors=True)


def main():
    r = subprocess.run(["bash", "-n", SCRIPT], capture_output=True, text=True)
    if r.returncode:
        rouge("bash -n %s : %s" % (SCRIPT, r.stderr.strip()[:200]))
    if b"\r" in open(SCRIPT, "rb").read():
        rouge("fins de ligne CRLF dans le script de pose")
    liste = unites()
    if not liste:
        rouge("liste UNITES vide")
    for u in liste:
        controler(u)
    if liste:
        controle_du_controleur(liste[0])
    print("%d unité(s) conformes sur %d ; %d remarque(s)" % (ok, len(liste), len(erreurs)))
    return 1 if erreurs else 0


if __name__ == "__main__":
    sys.exit(main())
