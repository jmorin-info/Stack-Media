#!/usr/bin/env python3
"""Essai HORS LIGNE de scripts/vitrine-etape2-installer.sh et de l'unité media-vitrine-liaison.service (vitrine-etape2-20270102).

ISOLATION TOTALE (leçon du 02/01 : un essai fautif avait désinstallé une vraie minuterie) : tout se passe sous un dossier temporaire.
Le script reçoit, par variables, une fausse racine de pile, un faux /etc/systemd/system, de fausses sauvegardes, un faux état, une
fausse vitrine, un faux Samba, et un dossier VITRINE_BIN qui ne contient QUE de faux systemctl, docker, mountpoint, lsattr et
systemd-analyze : chacun note son appel et ne fait rien. Ni /etc, ni /srv/media, ni montage, ni systemctl, ni docker réels.
Le PATH de l'essai est limité aux outils de lecture ordinaires (bash, cat, grep, awk, sed, find, cp, install, date, id, ls, tr, head, od, tail, rm, mkdir).
usage : python3 -I vitrine-etape2-test.py"""
import json, os, re, shutil, subprocess, sys, tempfile

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PILE_REELLE = os.path.dirname(SCRIPTS)
OUTIL = os.path.join(SCRIPTS, "vitrine-etape2-installer.sh")
T = os.path.realpath(tempfile.mkdtemp(prefix="vitrine-etape2-essai-"))
PILE, ETC, SAUV, ETAT, VIT, BIN = (T + "/pile", T + "/etc", T + "/sauv", T + "/etat", T + "/vitrine", T + "/bin")
APPELS = T + "/appels.txt"
SAMBA = PILE + "/config/samba/config.yml"
ko = ok = 0
for _f in ("vitrine-etape2-installer.sh", "media-vitrine-liaison.service"):
    if not os.path.exists(SCRIPTS + "/" + _f):
        print("ÉCHEC  %s absent (pas encore sur cette branche)" % _f); print("vitrine-etape2 : 0 ok, 1 échec(s)"); shutil.rmtree(T, ignore_errors=True); sys.exit(1)
PRODUCTION = ["/etc/systemd/system/media-vitrine-liaison.service", "/srv/media/vitrine/disques", "/var/lib/autre-service/sauvegardes/vitrine-etape2-essai"]


def verif(nom, cond, detail=""):
    global ko, ok
    ok += bool(cond); ko += not cond
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond else "  %s" % (str(detail)[:600],)), flush=True)


# --- isolement : refuser de tourner si un chemin de l'essai pointait vers le vrai système
for c in (PILE, ETC, SAUV, ETAT, VIT, BIN):
    assert c.startswith(T + "/"), c
avant_prod = {p: os.path.exists(p) for p in PRODUCTION}

for d in (PILE + "/scripts", PILE + "/config/samba", ETC, SAUV, ETAT, VIT + "/films", VIT + "/series", BIN):
    os.makedirs(d, exist_ok=True)
for f in ("media-vitrine-liaison.service", "media-disques-evenements.service", "media-disques-evenements.timer"):
    shutil.copy(SCRIPTS + "/" + f, PILE + "/scripts/" + f)
shutil.copy(PILE_REELLE + "/compose.yaml", PILE + "/compose.yaml")
COMPOSE_BON = open(PILE + "/compose.yaml", encoding="utf-8").read()
open(ETC + "/media-disques-evenements.service", "w").write("[Unit]\nDescription=ancienne version de l'étape 1\n")
open(ETC + "/media-disques-evenements.timer", "w").write("[Timer]\nOnUnitActiveSec=5min\n")
SAMBA_AVANT = "auth:\n  - user: kodi\nshare:\n  - name: media\n    path: /srv-media\n  - name: arrivee-disques\n    path: /srv-arrivee"   # SANS fin de ligne
open(SAMBA, "w").write(SAMBA_AVANT)


def faux(nom, corps):
    p = os.path.join(BIN, nom)
    with open(p, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\necho \"%s $*\" >> '%s'\n%s\n" % (nom, APPELS, corps))
    os.chmod(p, 0o755)


def fauxes():
    faux("systemctl", 'exit 0')
    faux("mountpoint", 'exit 0')
    faux("lsattr", 'echo "----i---------e------- $3"')
    faux("systemd-analyze", 'exit 0')
    # docker : inspect -> sain ; inspect -f ... .Mounts -> propagation rslave ; compose config / up : notés ; FAUX_MALSAIN=<service> : ce service ne revient pas sain
    faux("docker", r'''case "$1" in
  inspect)
    case "$*" in
      *Propagation*) echo "/data/disques rslave" ;;
      *) if [ "$FAUX_MALSAIN" != "" ] && [ -e "$FAUX_ETAT/recree-$FAUX_MALSAIN" ] && echo "$*" | grep -q "media-$FAUX_MALSAIN"; then echo "running unhealthy"; else echo "running healthy"; fi ;;
    esac ;;
  compose)
    case "$*" in
      *" up "*) svc="$(echo "$*" | sed 's/.*--no-deps //')"; touch "$FAUX_ETAT/recree-$svc" ;;
    esac ;;
esac
exit 0''')


fauxes()
ENV_BASE = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "MEDIA_STACK_RACINE": PILE, "VITRINE_PROJET_DIR": PILE, "MEDIA_VITRINE": VIT, "VITRINE_ETC": ETC,
            "VITRINE_SAUVEGARDES": SAUV, "VITRINE_ETAT": ETAT, "VITRINE_BIN": BIN, "VITRINE_SAMBA": SAMBA, "VITRINE_SANS_ATTENTE": "1",
            "FAUX_ETAT": T + "/faux"}
os.makedirs(T + "/faux", exist_ok=True)
for v in ("DEMANDES-VERROU", "KODI-VERROU"):
    assert not os.path.exists(PILE + "/" + v)


def lancer(*args, **env):
    e = dict(ENV_BASE); e.update(env)
    for f in os.listdir(T + "/faux"):
        os.unlink(T + "/faux/" + f)
    open(APPELS, "w").close()
    r = subprocess.run(["/bin/bash", OUTIL] + list(args), capture_output=True, text=True, env=e, timeout=120)
    return r.returncode, r.stdout + r.stderr, [l.split() for l in open(APPELS).read().splitlines()]


def arbre():
    """Empreinte de tout ce que l'essai a posé (hors faux/, appels et sauvegardes)."""
    out = {}
    for base in (PILE, ETC, ETAT, VIT):
        for b, ds, fs in os.walk(base):
            for f in fs:
                p = os.path.join(b, f)
                out[p] = open(p, "rb").read()
    return out


def ecritures(appels):
    return [a for a in appels if "--dry-run" not in a and (
        (a[0] == "systemctl" and a[1] in ("enable", "disable", "daemon-reload", "start", "stop", "restart"))
        or (a[0] == "docker" and "up" in a) or a[0] in ("mount", "umount", "chattr"))]


def up_dans_l_ordre(appels):
    return [a[-1] for a in appels if a[0] == "docker" and "up" in a and "--dry-run" not in a]


print("1. l'unité de liaison (D-E3)")
U = open(SCRIPTS + "/media-vitrine-liaison.service", encoding="utf-8").read()
verif("bash -n du script", subprocess.run(["bash", "-n", OUTIL]).returncode == 0)
verif("unité : avant docker et avant la détection des disques, après les systèmes de fichiers locaux",
      re.search(r"^Before=.*docker\.service", U, re.M) and re.search(r"^Before=.*media-disques-evenements\.service", U, re.M) and "After=local-fs.target" in U)
verif("unité : oneshot, RemainAfterExit, WantedBy=multi-user.target", "Type=oneshot" in U and "RemainAfterExit=yes" in U and "WantedBy=multi-user.target" in U)
verif("unité : lie la racine sur elle-même seulement si ce n'est pas déjà un point de montage, puis make-rshared",
      "mountpoint -q /srv/media/vitrine ||" in U and "mount --bind /srv/media/vitrine /srv/media/vitrine" in U and "--make-rshared /srv/media/vitrine" in U)
verif("unité : aucun ExecStop (jamais de démontage), aucun espace de noms privé, jamais -l ni -f",
      not re.search(r"^ExecStop", U, re.M) and not re.search(r"^(PrivateMounts|ProtectSystem|PrivateTmp|ProtectHome)=(yes|true|full|strict|read-only)", U, re.M)
      and not re.search(r"umount|\s-[lf]\b", "\n".join(l for l in U.splitlines() if l.startswith("Exec"))))
verif("unité d'événements : ordonnée APRÈS la liaison",
      re.search(r"^After=.*media-vitrine-liaison\.service", open(SCRIPTS + "/media-disques-evenements.service", encoding="utf-8").read(), re.M))
if shutil.which("systemd-analyze"):
    r = subprocess.run(["systemd-analyze", "verify", SCRIPTS + "/media-vitrine-liaison.service"], capture_output=True, text=True)
    verif("systemd-analyze verify de l'unité : aucun message", r.returncode == 0 and not r.stdout.strip() and not r.stderr.strip(), r.stdout + r.stderr)

print("2. simulation : rien n'est écrit, rien n'est lancé")
empreinte = arbre(); sauv_avant = os.listdir(SAUV)
c, o, ap = lancer()
verif("simulation : code 0, aucune écriture (fichiers inchangés, aucune sauvegarde, pas de systemctl enable/reload, pas de docker up)",
      c == 0 and arbre() == empreinte and os.listdir(SAUV) == sauv_avant and not ecritures(ap), (c, o[-300:], ecritures(ap)))
verif("simulation : dit l'ordre complet (copie, unités, Samba, sept recréations, samba en dernier)",
      "[simulation] mkdir -p" in o and re.search(r"\[simulation\] \S*systemctl enable --now media-vitrine-liaison\.service", o) and "ajouter le partage" in o
      and re.findall(r"dc up -d --no-deps (\S+)", o) == ["porte", "mobile-flux", "demandes", "bazarr", "radarr", "sonarr", "samba"], o)
verif("simulation : annonce l'indisponibilité attendue", "Indisponibilité attendue" in o)
verif("simulation : n'a appelé que des commandes de lecture (is-active, inspect, compose config / dry-run)",
      all(a[0] in ("systemctl", "docker", "mountpoint", "lsattr", "systemd-analyze") for a in ap)
      and all(a[1] in ("is-active", "is-enabled") for a in ap if a[0] == "systemctl"), ap)

print("3. refus avant toute écriture")
open(PILE + "/compose.yaml", "w").write(re.sub(r"(?m)^.*source: /srv/media/vitrine.*$", "", COMPOSE_BON))
empreinte = arbre()
c, o, ap = lancer("--appliquer")
verif("compose.yaml sans la vitrine : REFUS, rien écrit, rien recréé", c == 1 and "REFUS" in o and "7 volumes" in o and arbre() == empreinte and not ecritures(ap), o[-300:])
c, o, ap = lancer()
verif("la simulation le dit (BLOQUANT) sans rien écrire et montre quand même tout le déroulement",
      c == 0 and "BLOQUANT" in o and "BILAN" in o and "dc up -d --no-deps samba" in o and arbre() == empreinte, o[-400:])
open(PILE + "/compose.yaml", "w").write(COMPOSE_BON)
open(ETAT + "/quarantaine-trident", "w").write("essai")
c, o, ap = lancer("--appliquer")
verif("quarantaine en cours : REFUS, rien recréé ; une quarantaine « .levee- » ne compte pas",
      c == 1 and "quarantaine en cours" in o and not ecritures(ap), o[-300:])
os.unlink(ETAT + "/quarantaine-trident"); open(ETAT + "/quarantaine-trident.levee-20270102-054000", "w").write("levée")
open(PILE + "/DEMANDES-VERROU", "w").write("pris")
c, o, ap = lancer("--appliquer")
verif("verrou DEMANDES-VERROU pris : REFUS", c == 1 and "verrou" in o and not ecritures(ap), o[-300:])
os.unlink(PILE + "/DEMANDES-VERROU")

print("4. --appliquer (faux système)")
c, o, ap = lancer("--appliquer")
sauvs = [d for d in os.listdir(SAUV) if d.startswith("vitrine-etape2-")]
verif("appliquer : code 0", c == 0, o[-500:])
verif("copie datée AVANT : compose, Samba, ancienne unité d'événements, RETOUR.txt, montages avant",
      len(sauvs) == 1 and all(os.path.exists("%s/%s/%s" % (SAUV, sauvs[0], f)) for f in
                              ("compose.yaml", "samba-config.yml", "media-disques-evenements.service", "RETOUR.txt", "mounts-avant.txt")), sauvs)
verif("la copie garde l'ancien Samba tel quel", open("%s/%s/samba-config.yml" % (SAUV, sauvs[0])).read() == SAMBA_AVANT)
verif("unités posées dans le FAUX /etc : liaison + événements à jour (ordre après la liaison)",
      os.path.exists(ETC + "/media-vitrine-liaison.service") and "media-vitrine-liaison.service" in open(ETC + "/media-disques-evenements.service").read())
verif("systemctl : daemon-reload puis enable --now de la liaison (et rien d'autre : ni la minuterie, ni docker)",
      [a[1:] for a in ap if a[0] == "systemctl" and a[1] in ("enable", "disable", "daemon-reload", "start", "stop", "restart")] ==
      [["daemon-reload"], ["enable", "--now", "media-vitrine-liaison.service"]], [a for a in ap if a[0] == "systemctl"])
s = open(SAMBA).read()
verif("Samba : partage « disques » ajouté UNE fois, fichier sans fin de ligne bien recollé, anciens partages intacts",
      s.count("  - name: disques\n") == 1 and s.startswith(SAMBA_AVANT + "\n") and "path: /srv-disques" in s and "readonly: yes" in s and "validusers: kodi" in s, s[-400:])
verif("recréations : sept services dans l'ordre, UN à la fois, --no-deps, samba en dernier",
      up_dans_l_ordre(ap) == ["porte", "mobile-flux", "demandes", "bazarr", "radarr", "sonarr", "samba"], up_dans_l_ordre(ap))
verif("aucun mount, umount, chattr (la vitrine n'est ni remontée ni modifiée)", not [a for a in ap if a[0] in ("mount", "umount", "chattr")])
verif("la vitrine n'a reçu aucun fichier ni dossier", sorted(os.listdir(VIT)) == ["films", "series"] and os.listdir(VIT + "/films") == [] == os.listdir(VIT + "/series"))
empreinte = arbre()
c2, o2, ap2 = lancer("--appliquer")
verif("relance : Samba non ajouté une seconde fois, code 0", c2 == 0 and open(SAMBA).read().count("name: disques") == 1 and "déjà dans" in o2, o2[-300:])

print("5. arrêt si un conteneur ne revient pas sain")
open(SAMBA, "w").write(SAMBA_AVANT)
c, o, ap = lancer("--appliquer", FAUX_MALSAIN="radarr")
verif("radarr malsain après recréation : ARRÊT, sonarr et samba NON recréés, code non nul",
      c == 1 and up_dans_l_ordre(ap) == ["porte", "mobile-flux", "demandes", "bazarr", "radarr"] and "ARRÊT" in o, (c, up_dans_l_ordre(ap), o[-300:]))

print("6. retour")
open(SAMBA, "w").write(SAMBA_AVANT + "\n  - name: disques\n")
c, o, ap = lancer("--retour", "--sauvegarde", "%s/%s" % (SAUV, sauvs[0]))
verif("retour : code 0, Samba remis tel qu'avant, unité de liaison retirée, unité d'événements d'avant remise",
      c == 0 and open(SAMBA).read() == SAMBA_AVANT and not os.path.exists(ETC + "/media-vitrine-liaison.service")
      and "ancienne version" in open(ETC + "/media-disques-evenements.service").read(), o[-400:])
verif("retour : ne démonte rien, ne recrée aucun conteneur, ne touche pas la minuterie",
      not [a for a in ap if a[0] in ("mount", "umount", "chattr")] and not up_dans_l_ordre(ap)
      and not [a for a in ap if a[0] == "systemctl" and "media-disques-evenements.timer" in a], ap)
verif("retour : sans copie trouvée, refus net", lancer("--retour", "--sauvegarde", T + "/absent")[0] == 1)
c, o, ap = lancer("--retour", "--recreer", "--sauvegarde", "%s/%s" % (SAUV, sauvs[0]))
verif("retour --recreer avec compose.yaml contenant encore la vitrine : refus, rien recréé", c == 1 and not up_dans_l_ordre(ap), o[-300:])
open(PILE + "/compose.yaml", "w").write(re.sub(r"(?m)^.*source: /srv/media/vitrine.*$", "", COMPOSE_BON))
open(SAMBA, "w").write(SAMBA_AVANT + "\n  - name: disques\n")
c, o, ap = lancer("--retour", "--recreer", "--sauvegarde", "%s/%s" % (SAUV, sauvs[0]))
verif("retour --recreer après retrait de la vitrine du compose : les sept sont recréés", c == 0 and len(up_dans_l_ordre(ap)) == 7, o[-300:])
verif("--recreer sans --retour : refusé", lancer("--recreer")[0] == 2)
verif("option inconnue : refusée", lancer("--bidon")[0] == 2)

print("7. le vrai système n'a pas bougé")
apres_prod = {p: os.path.exists(p) for p in PRODUCTION}
verif("aucun des chemins de production surveillés n'a été créé", apres_prod == avant_prod, apres_prod)
verif("le script n'invoque jamais une commande système sans passer par les variables (aucun systemctl/docker/mount en dur hors cmd())",
      not re.search(r"(?m)^\s*(systemctl|docker|mount|umount|chattr)\s", open(OUTIL, encoding="utf-8").read()))

shutil.rmtree(T, ignore_errors=True)
print("vitrine-etape2 : %d ok, %d échec(s)" % (ok, ko))
sys.exit(1 if ko else 0)
