#!/usr/bin/env python3
"""outillage-20261228, verrou-deux-places-20270102 : scripts/essai-lourd.sh (essai lourd en priorité basse, un seul navigateur à la fois,
à côté d'une suite seulement sous la charge maximale) et le verrou des navigateurs de tout-lancer.py. Verrous temporaires, aucune vraie
suite, aucun navigateur : la « commande lourde » est un petit shell."""
import fcntl, importlib.util, os, subprocess, sys, tempfile, threading, time

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
OUTIL = PILE + "/scripts/essai-lourd.sh"
LANCEUR = PILE + "/scripts/tests/tout-lancer.py"
ok = ko = 0


def verifier(m, c, info=""):
    global ok, ko
    if c:
        ok += 1
        print("ok    " + m)
    else:
        ko += 1
        print("ÉCHEC " + m + ((" : " + str(info)[:300]) if info else ""))


D = tempfile.mkdtemp(prefix="essai-lourd-")
VERROU = D + "/v/.suite-machine"
NAV = D + "/v/.navigateur"
os.makedirs(D + "/v")
for k in ("TESTS_SUITE_PARENT", "TESTS_NAVIGATEUR_TENU"):   # lancé par la suite de nuit : ces marques fausseraient les cas
    os.environ.pop(k, None)


def lancer(cmd, attente=5, parent=None, tenu=None, charge_max=None):
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "TESTS_SUITE_VERROU": VERROU, "ESSAI_LOURD_ATTENTE": str(attente),
           "ESSAI_CHARGE_PAS": "1"}
    if parent:
        env["TESTS_SUITE_PARENT"] = parent
    if tenu:
        env["TESTS_NAVIGATEUR_TENU"] = "1"
    if charge_max is not None:
        env["ESSAI_CHARGE_MAX"] = str(charge_max)
    t0 = time.monotonic()
    r = subprocess.run([OUTIL, "sh", "-c", cmd], env=env, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout, r.stderr, time.monotonic() - t0


def tenir(chemin):
    f = open(chemin, "a+")
    fcntl.flock(f, fcntl.LOCK_EX)
    return f


def pris(chemin):
    f = open(chemin, "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(f, fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True
    finally:
        f.close()


# 1. rien ne tourne : la commande tourne en priorité basse, son code est rendu, le porteur est noté dans le verrou des navigateurs
code, out, err, _ = lancer("nice; exit 7")
verifier("rien ne tourne : code de la commande rendu (7)", code == 7, (code, err))
try:
    verifier("priorité basse : nice 15 au moins dans la commande", int(out.split()[0]) >= 15, out)
except (ValueError, IndexError):
    verifier("priorité basse : nice 15 au moins dans la commande", False, out)
qui = open(NAV + ".qui").read() if os.path.exists(NAV + ".qui") else ""
verifier("le porteur est noté (essai lourd sh)", "essai lourd sh" in qui, qui)
verifier("E/S « idle » demandées (ionice -c3)", "ionice -c3" in open(OUTIL).read())

# 2. un navigateur tourne déjà (verrou des navigateurs tenu) : attente épuisée -> 75, rien lancé, porteur cité
nav = tenir(NAV)
open(NAV + ".qui", "w").write("pid 4242, essai lourd x, depuis 05:30\n")
code, out, err, duree = lancer("echo LANCE", attente=1)
verifier("navigateur déjà lancé : code 75 après l'attente, commande non lancée", code == 75 and "LANCE" not in out, (code, out, err))
verifier("navigateur déjà lancé : le porteur est cité", "pid 4242" in err, err)

# 3. verrou des navigateurs rendu pendant l'attente : la commande part ensuite
threading.Timer(1.5, lambda: fcntl.flock(nav, fcntl.LOCK_UN)).start()
code, out, err, duree = lancer("echo LANCE", attente=20)
verifier("navigateur fini pendant l'attente : commande lancée ensuite", code == 0 and "LANCE" in out and duree >= 1.0, (code, duree, err))

# 4. deux places : une suite tourne (verrou des suites tenu), charge sous le seuil -> lancé tout de suite, à côté
suite = tenir(VERROU)
open(VERROU + ".qui", "w").write("pid 5151, racine /srv/media-stack, depuis 05:30\n")
code, out, err, duree = lancer("echo LANCE", attente=20, charge_max=1000)
verifier("suite en cours, charge basse : l'essai lourd part à côté, sans attendre la suite", code == 0 and "LANCE" in out and duree < 10, (code, duree, err))

# 5. une suite tourne et la charge dépasse le seuil : attente bornée puis 75, rien lancé, la suite et la charge sont citées
code, out, err, duree = lancer("echo LANCE", attente=2, charge_max=0)
verifier("suite en cours, charge haute : code 75, commande non lancée", code == 75 and "LANCE" not in out, (code, out, err))
verifier("suite en cours, charge haute : la suite et le seuil sont cités", "pid 5151" in err and "seuil 0" in err, err)

# 6. appelé depuis une série d'une suite (TESTS_SUITE_PARENT) : la suite parente ne bloque pas, pas de garde de charge
code, out, err, duree = lancer("echo LANCE", attente=20, parent="1", charge_max=0)
verifier("depuis une suite : lancé tout de suite malgré la suite parente et la charge", code == 0 and "LANCE" in out and duree < 10, (code, duree, err))

# 7. série d'une suite qui tient déjà le verrou des navigateurs (TESTS_NAVIGATEUR_TENU) : aucune attente, même verrou tenu
nav2 = tenir(NAV)
code, out, err, duree = lancer("echo LANCE", attente=20, tenu=True, parent="1")
verifier("verrou des navigateurs déjà tenu par la suite : lancé tout de suite", code == 0 and "LANCE" in out and duree < 10, (code, duree, err))
fcntl.flock(nav2, fcntl.LOCK_UN)
fcntl.flock(suite, fcntl.LOCK_UN)

# 8. pendant l'essai lourd, le verrou des NAVIGATEURS est tenu (jamais deux navigateurs) et celui des SUITES reste libre (deux places)
p = subprocess.Popen([OUTIL, "sh", "-c", "sleep 3"], env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "TESTS_SUITE_VERROU": VERROU})
time.sleep(1)
pendant_nav, pendant_suite = pris(NAV), pris(VERROU)
p.wait(timeout=30)
verifier("pendant l'essai lourd, le verrou des navigateurs est tenu", pendant_nav)
verifier("pendant l'essai lourd, le verrou des suites reste libre (une suite peut démarrer)", not pendant_suite)
verifier("… et le verrou des navigateurs est rendu à la fin de l'essai", not pris(NAV))
verifier("même fichier de verrou des suites que tout-lancer.py", "/var/lib/media-tests-nuit/.suite-machine" in open(OUTIL).read()
         and "/var/lib/media-tests-nuit/.suite-machine" in open(LANCEUR).read())

# 9. tout-lancer.py : le verrou des navigateurs est le même fichier, une série Playwright le prend, les autres non
os.environ["TESTS_SUITE_VERROU"] = VERROU
spec = importlib.util.spec_from_file_location("tl", LANCEUR)
TL = importlib.util.module_from_spec(spec)
sys_argv, sys.argv = sys.argv, [LANCEUR]
try:
    spec.loader.exec_module(TL)
finally:
    sys.argv = sys_argv
verifier("tout-lancer : verrou des navigateurs à côté de celui des suites (même fichier qu'essai-lourd)", TL.NAV_VERROU == NAV, TL.NAV_VERROU)
avec = D + "/serie-nav.py"
sans = D + "/serie-simple.py"
open(avec, "w").write("import os\n# from " + "play" + "wright.sync_api import sync_" + "play" + "wright\nprint('ok    navigateur tenu : ' + os.environ.get('TESTS_NAVIGATEUR_TENU', ''))\n")
open(sans, "w").write("print('ok    simple')\n")
verifier("tout-lancer : une série qui cite Playwright est reconnue", TL.utilise_navigateur([sys.executable, "-I", avec]))
verifier("tout-lancer : une série sans Playwright ne l'est pas", not TL.utilise_navigateur([sys.executable, "-I", sans]))
TL.TRAVAIL = D + "/travail"
os.makedirs(TL.TRAVAIL, exist_ok=True)
r = TL.lancer_serie("nav", [sys.executable, "-I", avec], 30, False, dict(os.environ))
verifier("tout-lancer : la série Playwright tourne avec le verrou des navigateurs tenu (TESTS_NAVIGATEUR_TENU=1)",
         r["ok"] and "navigateur tenu : 1" in r["sortie"], r)
verifier("tout-lancer : le verrou des navigateurs est rendu après la série", not pris(NAV))
nav3 = tenir(NAV)
TL.NAV_ATTENTE = 1
r = TL.lancer_serie("nav", [sys.executable, "-I", avec], 30, False, dict(os.environ))
verifier("tout-lancer : navigateur déjà lancé ailleurs -> série Playwright non lancée, rouge, code 75", not r["ok"] and r["code"] == 75
         and "navigateur tenu" not in r["sortie"], r)
r = TL.lancer_serie("simple", [sys.executable, "-I", sans], 30, False, dict(os.environ))
verifier("tout-lancer : une série sans navigateur tourne malgré le navigateur lancé ailleurs", r["ok"], r)
fcntl.flock(nav3, fcntl.LOCK_UN)

# 10. tout-lancer : une suite ne démarre à côté d'un essai lourd que sous la charge maximale
nav4 = tenir(NAV)
TL.SUITE_ATTENTE, TL.SUITE_PAS, TL.SUITE_CHARGE_MAX = 1, 0.2, 0
f = TL.prendre_verrou_machine()
verifier("tout-lancer : essai lourd en cours et charge au-dessus du seuil -> suite non lancée", f is None)
verifier("… et le verrou des suites n'est pas gardé", not pris(VERROU))
TL.SUITE_CHARGE_MAX = 1000
f = TL.prendre_verrou_machine()
verifier("tout-lancer : essai lourd en cours et charge basse -> la suite démarre à côté", f is not None and pris(VERROU))
if f:
    f.close()
fcntl.flock(nav4, fcntl.LOCK_UN)

print("=> %d vérifications, %d échec(s)" % (ok + ko, ko))
sys.exit(1 if ko else 0)
