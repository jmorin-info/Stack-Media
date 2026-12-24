#!/usr/bin/env python3
"""Tests hors ligne des fonctions qui suppriment, déplacent ou retirent (fiabilite-disques-20261223, audit 23/12 M7) :
  1. verrous.py : examiner / surveiller (verrou périmé gardé en copie, verrou vivant jamais retiré) ;
  2. trident_lib.verrou_prendre / verrou_rendre (création exclusive, rendu seulement par le porteur) ;
  3. trident-corbeille.py, code réel lancé dans un dossier temporaire (faux trident_lib) : avertissement avant purge, PAS-DE-PURGE,
     lots privés et a-garder jamais purgés, noms inattendus et liens ignorés, ntfy en panne = pas de purge, corbeille absente (disque
     absent), purge interrompue au milieu puis reprise, état illisible = arrêt sans suppression ;
  4. doublons-appliquer.py (controler, deplacer, retour) : fichier changé ou absent refusé, collision refusée sans perte, chemin qui
     sort du disque refusé, disque absent = rien déplacé, retour après arrêt au milieu.
Aucun vrai disque, aucun service, aucun réseau : faux modules api et lib_commun, dossiers temporaires."""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, time, types

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    if cond:
        OK += 1
    else:
        KO += 1
        print("ÉCHEC :", nom)


TMP = tempfile.mkdtemp(prefix="suppressions-test-")
envois = []
faux_lc = types.ModuleType("lib_commun")
faux_lc.ntfy = lambda *a, **k: envois.append(a[:2]) or True
sys.modules["lib_commun"] = faux_lc
faux_api = types.ModuleType("api")
faux_api.call = lambda *a, **k: []
sys.modules["api"] = faux_api


def charger(nom, chemin, retirer_main=False):
    src = open(chemin, encoding="utf-8").read()
    if retirer_main:
        assert src.rstrip().endswith("main()")
        src = src.rstrip()[:-len("main()")]
    mod = types.ModuleType(nom)
    mod.__file__ = chemin
    exec(compile(src, chemin, "exec"), mod.__dict__)
    return mod


# ---------------------------------------------------------------- 1. verrous.py
sys.path.insert(0, SCRIPTS)
verrous = charger("verrous", os.path.join(SCRIPTS, "verrous.py"))
verrous.ETAT = os.path.join(TMP, "run-verrous")
v = os.path.join(TMP, "KODI-VERROU")
verifier("verrou absent = libre", verrous.surveiller(v, avec_ntfy=False, journal=lambda m: None) is True)
open(v, "w").write("agent essai 2026-12-23 (pid %d)\n" % os.getpid())
verifier("verrou vivant : non périmé", verrous.examiner(v)["perime"] is False and verrous.examiner(v)["vivant"] is True)
verifier("verrou vivant jamais retiré", verrous.surveiller(v, avec_ntfy=False, journal=lambda m: None) is False and os.path.exists(v))
os.utime(v, (time.time() - 3 * 3600,) * 2)
verifier("verrou vivant long : signalé, gardé", verrous.surveiller(v, avec_ntfy=False, journal=lambda m: None) is False and os.path.exists(v)
         and os.listdir(verrous.ETAT))
p = subprocess.Popen(["true"]); p.wait()
open(v, "w").write("agent essai (pid %d)\n" % p.pid)
verifier("verrou pid mort : retiré en copie", verrous.surveiller(v, avec_ntfy=False, journal=lambda m: None) is True and not os.path.exists(v)
         and any(f.startswith("KODI-VERROU.perime-") for f in os.listdir(TMP)))
open(v, "w").write("soiree jmorin\n")
verifier("verrou sans pid récent : gardé", verrous.surveiller(v, avec_ntfy=False, journal=lambda m: None) is False and os.path.exists(v))
os.utime(v, (time.time() - 2 * 3600 - 60,) * 2)
verifier("verrou sans pid > 2 h : périmé (comportement documenté, audit M3)", verrous.examiner(v)["perime"] is True)
os.remove(v)

# ---------------------------------------------------------------- 2. trident_lib : verrou Kodi
tl = charger("trident_lib", os.path.join(SCRIPTS, "trident", "trident_lib.py"))
tl.VERROU = os.path.join(TMP, "KODI-VERROU-2")
verifier("prendre un verrou libre", tl.verrou_prendre("a", "essai") is True)
verifier("prise exclusive", tl.verrou_prendre("b", "essai") is False)
tl.verrou_rendre("b")
verifier("rendu refusé à un autre porteur", os.path.exists(tl.VERROU))
tl.verrou_rendre("a")
verifier("rendu par le porteur", not os.path.exists(tl.VERROU))

# ---------------------------------------------------------------- 3. trident-corbeille.py (code réel, faux trident_lib)
FAUX_LIB = '''import json, os
CORB = os.environ["T_CORB"]; PLAN = os.environ["T_PLAN"]
def go(n): return "%d o" % n
def ntfy(titre, message, prio=3, tags="", **o):
    if os.environ.get("T_NTFY_PANNE"): return False
    open(os.environ["T_ENVOIS"], "a").write(json.dumps([titre, message]) + "\\n"); return True
'''


def banc_corbeille(nom):
    d = os.path.join(TMP, "corb-" + nom)
    os.makedirs(os.path.join(d, "bin"))
    shutil.copy(os.path.join(SCRIPTS, "trident", "trident-corbeille.py"), os.path.join(d, "bin"))
    open(os.path.join(d, "bin", "trident_lib.py"), "w").write(FAUX_LIB)
    os.makedirs(os.path.join(d, "plan"))
    return d


def lancer_corbeille(d, *args, corb=None, panne=False):
    env = dict(os.environ, T_CORB=corb or os.path.join(d, "disque", ".corbeille-doublons"), T_PLAN=os.path.join(d, "plan"),
               T_ENVOIS=os.path.join(d, "envois.jsonl"))
    if panne:
        env["T_NTFY_PANNE"] = "1"
    return subprocess.run([sys.executable, "-I", os.path.join(d, "bin", "trident-corbeille.py")] + list(args),
                          capture_output=True, text=True, env=env, timeout=60)


def lot(d, age_j, nom=None, fichiers=2):
    n = nom or time.strftime("%Y%m%d-%H%M%S", time.localtime(time.time() - age_j * 86400))
    p = os.path.join(d, "disque", ".corbeille-doublons", n, "Films", "X")
    os.makedirs(p, exist_ok=True)
    for i in range(fichiers):
        open(os.path.join(p, "f%d.mkv" % i), "w").write("x" * 10)
    return n, os.path.dirname(os.path.dirname(p))


def envois_de(d):
    try:
        return [json.loads(l) for l in open(os.path.join(d, "envois.jsonl"))]
    except OSError:
        return []


# 3a. corbeille absente (disque absent : point de montage vide) : rien, pas d'erreur
d = banc_corbeille("absente")
r = lancer_corbeille(d, "--appliquer")
verifier("corbeille absente : code 0, rien fait", r.returncode == 0 and not envois_de(d))
# 3b. lot de 31 jours jamais averti : avertissement, PAS de purge
d = banc_corbeille("avertir")
n, p = lot(d, 31)
r = lancer_corbeille(d, "--appliquer")
verifier("lot âgé non averti : avertissement seul", os.path.isdir(p) and len(envois_de(d)) == 1 and "purge prochaine" in envois_de(d)[0][0])
# 3c. averti il y a 4 jours : purgé, journalisé
e = json.load(open(os.path.join(d, "plan", "corbeille-etat.json")))
e[n]["prevenu"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 4 * 86400))
json.dump(e, open(os.path.join(d, "plan", "corbeille-etat.json"), "w"))
r = lancer_corbeille(d, "--appliquer")
verifier("averti depuis 4 j : purgé", not os.path.exists(p) and os.path.exists(os.path.join(d, "plan", "corbeille-purges.jsonl")))
# 3d. simulation : jamais de purge ni d'envoi
d = banc_corbeille("simuler")
n, p = lot(d, 40)
r = lancer_corbeille(d, "--simuler")
verifier("simulation : rien", os.path.isdir(p) and not envois_de(d) and not os.path.exists(os.path.join(d, "plan", "corbeille-etat.json")))
# 3e. PAS-DE-PURGE, lot privé, a-garder, nom inattendu, lien vers l'extérieur : jamais purgés
d = banc_corbeille("gardes")
n1, p1 = lot(d, 40)
n2, p2 = lot(d, 41)
open(os.path.join(p2, "journal-prive.jsonl"), "w").write("{}\n")
ext = os.path.join(TMP, "hors-corbeille")
os.makedirs(ext, exist_ok=True)
open(os.path.join(ext, "precieux"), "w").write("x")
corb = os.path.join(d, "disque", ".corbeille-doublons")
os.symlink(ext, os.path.join(corb, time.strftime("%Y%m%d-%H%M%S", time.localtime(time.time() - 50 * 86400))))
os.makedirs(os.path.join(corb, "a-garder", "Films"))
os.makedirs(os.path.join(corb, "pas-un-horodatage"))
etat = {x: {"prevenu": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 10 * 86400))} for x in os.listdir(corb)}
json.dump(etat, open(os.path.join(d, "plan", "corbeille-etat.json"), "w"))
open(os.path.join(corb, "PAS-DE-PURGE"), "w").close()
lancer_corbeille(d, "--appliquer")
verifier("PAS-DE-PURGE suspend tout", os.path.isdir(p1) and os.path.isdir(p2))
os.remove(os.path.join(corb, "PAS-DE-PURGE"))
lancer_corbeille(d, "--appliquer")
verifier("lot ordinaire averti : purgé", not os.path.exists(p1))
verifier("lot privé jamais purgé", os.path.isdir(p2))
verifier("lien vers l'extérieur jamais suivi", os.path.exists(os.path.join(ext, "precieux")))
verifier("a-garder et nom inattendu intacts", os.path.isdir(os.path.join(corb, "a-garder", "Films")) and os.path.isdir(os.path.join(corb, "pas-un-horodatage")))
# 3f. ntfy en panne : pas d'avertissement donc pas de purge
d = banc_corbeille("panne")
n, p = lot(d, 35)
lancer_corbeille(d, "--appliquer", panne=True)
verifier("ntfy en panne : pas de purge sans avertissement", os.path.isdir(p) and not json.load(open(os.path.join(d, "plan", "corbeille-etat.json")))[n].get("prevenu"))
# 3g. purge interrompue au milieu (une partie des fichiers déjà supprimée) : la passe suivante termine sans erreur
d = banc_corbeille("milieu")
n, p = lot(d, 35, fichiers=4)
json.dump({n: {"prevenu": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 5 * 86400))}}, open(os.path.join(d, "plan", "corbeille-etat.json"), "w"))
os.remove(os.path.join(p, "Films", "X", "f0.mkv"))
os.remove(os.path.join(p, "Films", "X", "f1.mkv"))
r = lancer_corbeille(d, "--appliquer")
verifier("reprise après purge interrompue", r.returncode == 0 and not os.path.exists(p))
# 3h. état illisible : arrêt en erreur (alerte d'échec de l'unité), aucune suppression
d = banc_corbeille("etat-casse")
n, p = lot(d, 60)
open(os.path.join(d, "plan", "corbeille-etat.json"), "w").write("{tronqué")
r = lancer_corbeille(d, "--appliquer")
verifier("état illisible : échec sans suppression", r.returncode != 0 and os.path.isdir(p))

# ---------------------------------------------------------------- 4. doublons-appliquer.py
da = charger("doublons_appliquer", os.path.join(SCRIPTS, "trident", "doublons-appliquer.py"), retirer_main=True)
R = os.path.join(TMP, "dbl", "trident")
da.R, da.CORB, da.P = R, R + "/.corbeille-doublons", os.path.join(TMP, "dbl", "plan")
os.makedirs(da.P)
os.makedirs(R + "/Films/A")
f = R + "/Films/A/a.mkv"
open(f, "w").write("abc")
st = os.stat(f)
ok, ko = da.controler([("Films/A/a.mkv", 3, "E1", int(st.st_mtime), None), ("Films/A/absent.mkv", 3, "E1", None, None),
                       ("Films/A/a.mkv", 99, "E2", None, None)], None)
verifier("controler : bon fichier accepté", len(ok) == 1)
verifier("controler : absent et taille changée refusés", sorted(r for _, r in ko)[0] == "absent" and len(ko) == 2)
os.utime(f, (st.st_mtime - 100,) * 2)
ok, ko = da.controler([("Films/A/a.mkv", 3, "E1", int(st.st_mtime), None)], None)
verifier("controler : date changée refusée", not ok and "date" in ko[0][1])
dst = da.deplacer("Films/A/a.mkv", "20261223-120000")
verifier("deplacer : même chemin relatif dans la corbeille", dst == da.CORB + "/20261223-120000/Films/A/a.mkv" and os.path.exists(dst) and not os.path.exists(f))
open(f, "w").write("autre")
try:
    da.deplacer("Films/A/a.mkv", "20261223-120000")
    collision = False
except FileExistsError:
    collision = True
verifier("deplacer : collision refusée, rien écrasé", collision and open(dst).read() == "abc" and open(f).read() == "autre")
hors = os.path.join(TMP, "dbl", "hors-disque.mkv")
open(hors, "w").write("x")
try:
    da.deplacer("../hors-disque.mkv", "20261223-120001")
    sort = False
except (ValueError, OSError):
    sort = True
verifier("deplacer : chemin qui sort du disque refusé", sort and os.path.exists(hors))
# disque absent : point de montage vide -> controler ne retient rien, donc rien n'est déplacé
R2 = os.path.join(TMP, "dbl", "vide")
os.makedirs(R2 + "/Films")
da.R = R2
ok, ko = da.controler([("Films/A/a.mkv", 3, "E1", None, None)], None)
verifier("disque absent : rien retenu", not ok and ko[0][1] == "absent")
da.R, da.CORB = R, R + "/.corbeille-doublons"
# retour après arrêt au milieu : une ligne du journal sans fichier en corbeille est ignorée, les autres reviennent
os.remove(f)
json_l = os.path.join(da.P, "doublons-journal-20261223-120000.jsonl")
open(json_l, "w").write(json.dumps({"rel": "Films/A/a.mkv"}) + "\n" + json.dumps({"rel": "Films/A/jamais-deplace.mkv"}) + "\n")
da.retour("20261223-120000")
verifier("retour : fichier remis, ligne orpheline ignorée", os.path.exists(f) and open(f).read() == "abc")
open(json_l, "a").write(json.dumps({"rel": "../../hors-retour.mkv"}) + "\n")
os.makedirs(da.CORB + "/20261223-120000", exist_ok=True)
try:
    da.retour("20261223-120000")
    sorti = not os.path.exists(os.path.join(TMP, "hors-retour.mkv"))
except (ValueError, OSError, SystemExit):
    sorti = True
verifier("retour : chemin qui sort du disque jamais écrit", sorti)

shutil.rmtree(TMP, ignore_errors=True)
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
