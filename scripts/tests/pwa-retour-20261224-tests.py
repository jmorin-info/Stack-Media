#!/usr/bin/env python3
"""pwa-suite-20261224 : essais HORS LIGNE de retour.py (« À ton retour » : liste et cases mémorisées).
Cas : liste absente (rien d'affiché), cases « Vu » / « Pas bon » / retirées, identifiant inconnu ou douteux refusé, compteurs, écriture atomique.
Usage : python3 -I pwa-retour-20261224-tests.py [DOSSIER_APP]"""
import importlib, json, os, sys, tempfile
APP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app")
TMP = tempfile.mkdtemp(prefix="pwa-retour-")
os.environ["RETOUR_DONNEES"] = TMP
sys.path.insert(0, os.path.abspath(APP))
R = importlib.import_module("retour")
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


verifier("liste absente : rien à afficher", R.vue() == {"ok": True, "disponible": False})
json.dump({"genere": "x", "sections": [{"cle": "fiche-1", "titre": "Téléviseur", "items": [{"id": "T-2", "titre": "Deep Colour"}, {"id": "T-8", "titre": "Bitstream"}]},
                                       {"cle": "fiche-8", "titre": "Essais", "items": [{"id": "E1 bis", "titre": "FEL"}]}]}, open(os.path.join(TMP, "liste.json"), "w"))
v = R.vue()
verifier("liste lue : 3 lignes, rien de coché", v["disponible"] and v["total"] == 3 and v["vus"] == 0)
verifier("cocher « Vu »", R.cocher("T-2", "vu", "adulte1"))
verifier("cocher « Pas bon » (identifiant avec espace)", R.cocher("E1 bis", "pas-bon"))
v = R.vue()
verifier("compteurs", v["vus"] == 1 and v["pas_bons"] == 1 and v["sections"][0]["items"][0]["coche"] == "vu")
verifier("retirer une case", R.cocher("T-2", "") and R.vue()["vus"] == 0)
verifier("identifiant inconnu refusé", not R.cocher("T-99", "vu"))
verifier("identifiant douteux refusé", not R.cocher("../x", "vu") and not R.cocher("T-8", "supprimer"))
verifier("aucun fichier temporaire laissé", not [x for x in os.listdir(TMP) if x.endswith(".tmp")])
verifier("coches.json : forme", json.load(open(os.path.join(TMP, "coches.json")))["E1 bis"]["etat"] == "pas-bon")
open(os.path.join(TMP, "coches.json"), "w").write("abîmé")
verifier("coches illisibles : rien de coché, pas d'erreur", R.vue()["vus"] == 0)
print("retour : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
