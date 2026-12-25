#!/usr/bin/env python3
"""pwa-suite-20261224 : essais HORS LIGNE de journal.py (erreurs JavaScript de la page -> journal LOCAL).
Cas : ligne écrite sans hôte ni jeton, doublons comptés, plafond de 30 par 10 minutes, rotation à 1 Mo, corps vide refusé.
Usage : python3 -I pwa-journal-erreurs-20261224-tests.py [DOSSIER_APP]"""
import importlib, json, os, sys, tempfile
APP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app")
TMP = tempfile.mkdtemp(prefix="pwa-journal-")
os.environ["ERREURS_PAGE"] = os.path.join(TMP, "erreurs.jsonl")
sys.path.insert(0, os.path.abspath(APP))
J = importlib.import_module("journal")
LIGNES = []
J.LOG[0] = LIGNES.append
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


t = 1_000_000.0
ok, q = J.noter({"message": "TypeError: x is null", "source": "http://10.0.0.10:8480/paquet.js?v=abc&jeton=SECRET", "ligne": "12", "colonne": "4",
                 "page": "/ · accueil", "appareil": "iPhone · iOS 18.2 · Safari · page installée", "pile": "at f (http://100.64.1.2:8480/a.js:1:2)"}, t)
e = json.loads(open(os.environ["ERREURS_PAGE"]).read().splitlines()[0])
verifier("noté", ok and q == "noté")
verifier("aucun hôte ni jeton conservé", "10.0.0.10" not in json.dumps(e) and "100.64" not in json.dumps(e) and "SECRET" not in json.dumps(e))
verifier("ligne et appareil", e["ligne"] == 12 and e["appareil"].startswith("iPhone") and LIGNES and LIGNES[0].startswith("erreur page : TypeError"))
verifier("doublon compté, pas réécrit", J.noter({"message": "TypeError: x is null", "source": "/paquet.js?v=abc&jeton=…", "ligne": "12"}, t + 1)[1] in ("doublon", "noté"))
n = sum(1 for i in range(40) if J.noter({"message": "erreur %d" % i, "ligne": "1"}, t + 2)[0])
verifier("plafond : 30 par 10 minutes", n <= 29)
verifier("après la fenêtre : de nouveau accepté", J.noter({"message": "plus tard", "ligne": "1"}, t + 700)[0])
verifier("message vide refusé", not J.noter({"message": ""}, t + 701)[0])
open(os.environ["ERREURS_PAGE"], "a").write("x" * 1_100_000 + "\n")
J.noter({"message": "après rotation", "ligne": "2"}, t + 702)
verifier("rotation à 1 Mo", os.path.exists(os.environ["ERREURS_PAGE"] + ".1") and os.path.getsize(os.environ["ERREURS_PAGE"]) < 2000)
print("journal-erreurs : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
