#!/usr/bin/env python3
"""box-telemetrie.py : télémétrie légère de la mémoire de Kodi sur la box (demande de jmorin du 22/12/2026, suite de l'incident et du relevé de 1,97 Go).
Une ligne toutes les 15 min dans /var/lib/media-box-telemetrie/memoire.tsv : VmRSS, RssAnon, RssFile (Mo) de kodi.bin, MemAvailable, swap utilisé (Mo),
charge (1 min), températures du SoC (deux sondes, °C), nombre de fils de kodi.bin, compteur noyau « soft lockup|vfree()|Internal error ».
LECTURE SEULE sur la box : UN SSH qui lit /proc/<pid>/status, /proc/meminfo, /proc/loadavg, /sys/class/thermal et `dmesg | grep -c` ; ni /dev/fb0, ni Kodi, ni écriture.
Alerte ntfy (catégorie « Problème », sans émoji, lib_commun.ntfy) si RssAnon > 1200 Mo, ou MemAvailable < 500 Mo, ou si le compteur noyau augmente ;
au plus un message par motif toutes les 6 h tant que le motif dure (état dans etat.json). Box éteinte ou injoignable : aucune ligne, aucune alerte, sortie 0.
usage : box-telemetrie.py --cycle | --simuler (un relevé, rien d'écrit, aucune alerte) | --essai (tests de logique, sans réseau)"""
import os, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

ETAT_DIR = os.environ.get("BT_DIR", "/var/lib/media-box-telemetrie")
TSV = ETAT_DIR + "/memoire.tsv"
ETAT = ETAT_DIR + "/etat.json"
SEUIL_ANON_MO = int(os.environ.get("BT_ANON_MO", "1200"))
SEUIL_DISPO_MO = int(os.environ.get("BT_DISPO_MO", "500"))
RAPPEL_S = 6 * 3600
MAX_LIGNES = 20000                  # ~ 200 jours à 15 min
ENTETE = "date\tvmrss_mo\trssanon_mo\trssfile_mo\tmemdispo_mo\tswap_utilise_mo\tcharge1\ttemp_soc_c\ttemp2_c\tfils_kodi\tdmesg_noyau"
CMD = r"""p=$(pidof kodi.bin | cut -d' ' -f1); [ -n "$p" ] || { echo "kodi=absent"; exit 0; }
echo "pid=$p"; grep -E '^(VmRSS|RssAnon|RssFile|Threads):' /proc/$p/status | tr -s ' \t' ' '
grep -E '^(MemAvailable|SwapTotal|SwapFree):' /proc/meminfo | tr -s ' '
echo "load=$(cut -d' ' -f1 /proc/loadavg)"
i=0; for z in /sys/class/thermal/thermal_zone*/temp; do echo "temp$i=$(cat $z 2>/dev/null)"; i=$((i+1)); done
echo "dmesg=$(dmesg | grep -ciE 'soft lockup|vfree\(\)|Internal error')" """


def parser(sortie):
    """Texte de la box -> dict de valeurs (Mo, °C), ou None si Kodi absent / sortie inexploitable."""
    d = {}
    for l in sortie.splitlines():
        l = l.strip()
        if l == "kodi=absent":
            return None
        if ":" in l and not l.startswith(("pid=", "load=", "temp", "dmesg=")):
            k, v = l.split(":", 1)
            d[k.strip()] = v.strip().split()[0] if v.strip() else ""
        elif "=" in l:
            k, v = l.split("=", 1)
            d[k] = v
    try:
        kb = lambda k: int(d[k]) / 1024.0
        t = lambda k: (int(d[k]) / 1000.0) if d.get(k, "").lstrip("-").isdigit() else None
        return {"vmrss": kb("VmRSS"), "anon": kb("RssAnon"), "file": kb("RssFile"), "dispo": kb("MemAvailable"),
                "swap": kb("SwapTotal") - kb("SwapFree"), "charge": float(d["load"]), "t0": t("temp0"), "t1": t("temp1"),
                "fils": int(d["Threads"]), "dmesg": int(d["dmesg"])}
    except (KeyError, ValueError):
        return None


def releve():
    """Un SSH en lecture seule. Renvoie le dict de parser() ou None (box éteinte, injoignable, Kodi absent)."""
    host, pw = lc.env("COREELEC_HOST"), lc.env("COREELEC_PASSWORD")
    if not host or not pw:
        return None
    rd = os.environ.get("RUNTIME_DIRECTORY") or tempfile.gettempdir()
    ap = os.path.join(rd, "askpass-%d.sh" % os.getpid())
    try:
        fd = os.open(ap, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o700)
        with os.fdopen(fd, "w") as f:
            f.write("#!/bin/sh\nprintf '%s\\n' \"$BT_PW\"\n")
        env = dict(os.environ, SSH_ASKPASS=ap, SSH_ASKPASS_REQUIRE="force", BT_PW=pw)
        r = subprocess.run(["ssh", "-F", "/dev/null", "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=2",
                            "-o", "UserKnownHostsFile=" + lc.RACINE + "/config/kodi-ssh/known_hosts", "-o", "StrictHostKeyChecking=yes",
                            "-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=password,keyboard-interactive",
                            "-o", "NumberOfPasswordPrompts=1", "-o", "LogLevel=ERROR", "root@" + host, "sh", "-s"],
                           input=CMD, capture_output=True, text=True, timeout=25, env=env)
        return parser(r.stdout) if r.returncode == 0 else None
    except (subprocess.TimeoutExpired, OSError):
        return None
    finally:
        try:
            os.unlink(ap)
        except OSError:
            pass


def ligne(m, quand=None):
    f = lambda x: "" if x is None else ("%.1f" % x)
    return "\t".join([quand or time.strftime("%F %T"), "%.0f" % m["vmrss"], "%.0f" % m["anon"], "%.0f" % m["file"], "%.0f" % m["dispo"], "%.0f" % m["swap"],
                      "%.2f" % m["charge"], f(m["t0"]), f(m["t1"]), str(m["fils"]), str(m["dmesg"])])


def motifs(m, dmesg_prec):
    """Liste de (clé, texte) des alertes à envoyer pour ce relevé."""
    out = []
    if m["anon"] > SEUIL_ANON_MO:
        out.append(("anon", "Kodi (RssAnon) occupe %.0f Mo de mémoire privée, au-delà de %d Mo : fuite possible. Mémoire disponible : %.0f Mo." % (m["anon"], SEUIL_ANON_MO, m["dispo"])))
    if m["dispo"] < SEUIL_DISPO_MO:
        out.append(("dispo", "Il ne reste que %.0f Mo de mémoire disponible sur la box (seuil %d Mo). Kodi : %.0f Mo dont %.0f Mo privés." % (m["dispo"], SEUIL_DISPO_MO, m["vmrss"], m["anon"])))
    if dmesg_prec is not None and m["dmesg"] > dmesg_prec:
        out.append(("noyau", "Le journal du noyau de la box signale %d nouvel événement (soft lockup, vfree ou Internal error) : voir plan/am6b/INCIDENT-BOX-20261222.md." % (m["dmesg"] - dmesg_prec)))
    return out


def ecrire(m):
    os.makedirs(ETAT_DIR, exist_ok=True)
    nouveau = not os.path.exists(TSV)
    with open(TSV, "a") as f:
        if nouveau:
            f.write(ENTETE + "\n")
        f.write(ligne(m) + "\n")
    try:
        L = open(TSV).read().splitlines()
        if len(L) > MAX_LIGNES + 1:
            tmp = TSV + ".tmp"
            open(tmp, "w").write("\n".join([L[0]] + L[-MAX_LIGNES:]) + "\n")
            os.replace(tmp, TSV)
    except OSError:
        pass


def cycle(simuler=False):
    m = releve()
    if m is None:
        print("box injoignable, éteinte ou Kodi absent : aucune ligne")
        return 0
    print(ligne(m))
    if simuler:
        print("(simulation : rien d'écrit, aucune alerte ; alertes qui partiraient :", [k for k, _ in motifs(m, None)] or "aucune", ")")
        return 0
    import json
    try:
        etat = json.load(open(ETAT))
    except (OSError, ValueError):
        etat = {}
    ecrire(m)
    now = time.time()
    actifs = motifs(m, etat.get("dmesg"))
    for cle, txt in actifs:
        if now - etat.get("alerte_" + cle, 0) >= RAPPEL_S:
            if lc.ntfy("Box : mémoire ou noyau", txt, categorie="probleme", regrouper=False):
                etat["alerte_" + cle] = now
    for k in [k for k in etat if k.startswith("alerte_") and k[7:] not in [c for c, _ in actifs]]:
        del etat[k]                       # motif levé : la prochaine alerte repartira sans délai
    etat["dmesg"] = m["dmesg"]
    tmp = ETAT + ".tmp"
    json.dump(etat, open(tmp, "w"))
    os.replace(tmp, ETAT)
    return 0


def essai():
    s = """pid=123
VmRSS: 1971764 kB
RssAnon: 573784 kB
RssFile: 1397980 kB
Threads: 64
MemAvailable: 1652404 kB
SwapTotal: 1048572 kB
SwapFree: 1048572 kB
load=0.43
temp0=33700
temp1=35800
dmesg=0"""
    m = parser(s)
    assert round(m["vmrss"]) == 1926 and round(m["anon"]) == 560 and round(m["dispo"]) == 1614 and m["swap"] == 0 and m["fils"] == 64 and m["t0"] == 33.7, m
    assert motifs(m, 0) == [], "relevé normal : aucune alerte"
    assert ligne(m, "X").split("\t")[:6] == ["X", "1926", "560", "1365", "1614", "0"]
    m2 = dict(m, anon=1300.0, dispo=400.0, dmesg=2)
    assert [k for k, _ in motifs(m2, 0)] == ["anon", "dispo", "noyau"]
    assert motifs(dict(m, anon=1200.0), None) == [], "le seuil est strict (> 1200 Mo)"
    assert parser("kodi=absent") is None and parser("") is None and parser("VmRSS: x kB") is None
    # cycle complet sur un dossier d'essai, sans réseau : écriture TSV et entête une seule fois
    global ETAT_DIR, TSV, ETAT
    ETAT_DIR = tempfile.mkdtemp(); TSV = ETAT_DIR + "/memoire.tsv"; ETAT = ETAT_DIR + "/etat.json"
    ecrire(m); ecrire(m2)
    L = open(TSV).read().splitlines()
    assert L[0] == ENTETE and len(L) == 3 and len(L[1].split("\t")) == len(ENTETE.split("\t")), L
    print("essai : OK (analyse, seuils stricts, 3 motifs, TSV avec entête unique)")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["--essai"]:
        essai()
    elif a == ["--cycle"]:
        sys.exit(cycle())
    elif a == ["--simuler"]:
        sys.exit(cycle(True))
    else:
        print(__doc__.splitlines()[-1], file=sys.stderr); sys.exit(2)
