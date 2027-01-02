#!/usr/bin/env python3
"""v1.0.2 (02/01/2027) : aucun dossier de scripts/ ne porte le nom d'un module de la page (config/demandes/app/*.py).
Le 02/01 à 10:38, scripts/foyer/ a masqué foyer.py : notes-synchro.py met scripts/ dans sys.path, « import foyer » rendait un dossier vide
(paquet d'espace de noms) et la synchronisation des notes échouait. Vérifie aussi que notes.py charge le vrai foyer comme le fait le service.
Usage : python3 -I noms-dossiers-test.py"""
import importlib.util, os, sys, tempfile
R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
S, A = os.path.join(R, "scripts"), os.path.join(R, "config", "demandes", "app")
ko = 0
# dossiers d'avant le 02/01, sans effet constaté (ces modules ne sont chargés que par la page) : ne pas allonger cette liste
ANCIENS = {"arte", "calibration", "intelligence", "mobile", "push", "reperes", "sorties", "trident"}


def ok(c, t):
    global ko
    ko += not c
    print(("  ok  " if c else "  ÉCHEC  ") + t)


dossiers = {d for d in os.listdir(S) if os.path.isdir(os.path.join(S, d))}
modules = {f[:-3] for f in os.listdir(A) if f.endswith(".py")}
neufs = sorted((dossiers & modules) - ANCIENS)
ok(not neufs, "aucun nouveau dossier de scripts/ au nom d'un module de la page : %s" % neufs)
sys.path.insert(0, S)
os.environ["NOTES_DB"] = os.path.join(tempfile.mkdtemp(prefix="noms-"), "notes.db")
try:
    sp = importlib.util.spec_from_file_location("notes", os.path.join(A, "notes.py"))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    ok(bool(m.PROFILS), "notes.py se charge comme dans notes-synchro.py (scripts/ dans le chemin)")
except Exception as e:
    ok(False, "notes.py : %r" % e)
print("noms-dossiers : %d échec(s)" % ko)
sys.exit(1 if ko else 0)
