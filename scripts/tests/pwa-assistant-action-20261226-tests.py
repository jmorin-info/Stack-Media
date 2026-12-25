#!/usr/bin/env python3
"""pwa-suite-20261224 (26/12) : l'ACTION d'une phrase vient toujours des règles, jamais du modèle (plan/ia-autour-20261225/modeles/RAPPORT.md :
le modèle répondait « demander » à 132 recherches sur 180, et les critères combinés étaient alors ignorés).
Sans modèle : réponse simulée. Aucun réseau, aucune écriture hors du dossier temporaire (catalogue des critères construit en lecture seule).
Usage : python3 -I pwa-assistant-action-20261226-tests.py [DOSSIER_APP]"""
import json, os, shutil, sys, tempfile

PILE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(PILE, "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


sys.dont_write_bytecode = True
T = tempfile.mkdtemp(prefix="pwa-assistant-action-")
try:
    sys.path.insert(0, APP)
    import criteres as C
    cat = C.construire_catalogue(PILE)
    with open(T + "/catalogue.json", "w", encoding="utf-8") as f:
        json.dump(cat, f)
    os.environ["CATALOGUE_CRITERES"] = T + "/catalogue.json"
    import assistant as A
    A.CTX["log"] = lambda m: None
    A.pool = lambda profil: ([], None)
    A.reponse_locale = lambda *a, **k: None
    A.etat_modele = lambda *a, **k: {"pret": True, "raison": ""}
    fiche = dict(A.requete_vide(), type="movie", personnes=["Tom Cruise"], duree_max_min=120, vu="non_vu", titre_reference="Top Gun", action="demander",
                 annee_min=0, annee_max=0, note_min=0, duree_min_min=0)
    A.appeler_modele = lambda msg, schema, n, d: (dict(fiche), {})
    texte = "un film avec Tom Cruise de moins de 2 h pas vu"
    fus = A.fusionner_criteres(texte, dict(fiche))
    verifier("recherche : le « demander » du modèle est ignoré, le titre qu'il inventait aussi", fus["action"] == "aucune" and fus["titre_reference"] == "", (fus["action"], fus["titre_reference"]))
    verifier("recherche : personne, durée et « pas vu » gardés ensemble", fus["personnes"] and fus["duree_max_min"] == 120 and fus["vu"] == "non_vu", fus)
    vraie = A.repondre_criteres
    A.repondre_criteres = lambda t, p, c=None: vraie(t, p, c) if c is not None else None      # force le passage par le modèle simulé
    f = A.repondre(texte, "parent", None, lambda e: None)
    items = {it["cle"]: it for it in cat["items"]}
    tc = C.personne_cles("tom cruise", cat["lexique"])
    cles = ["film-%d" % c["tmdb"] for c in f["items"]]
    verifier("réponse entière : critères combinés par le moteur, aucune action", f["source"] == "modèle" and not f.get("action") and cles
             and all(k in tc and (items[k]["duree_min"] or 999) <= 120 and not items[k]["vu"].get("parent") for k in cles), (f.get("source"), f.get("action"), cles))
    d = A.fusionner_criteres("demande Dune", dict(A.requete_vide(), titre_reference="Dune", _ext={"action": "aucune"}))
    verifier("« demande Dune » : l'action demander des règles est conservée, avec son titre", d["action"] == "demander" and "dune" in d["titre_reference"].lower(), (d["action"], d["titre_reference"]))
    s = A.fusionner_criteres("dans le genre de Dune", dict(A.requete_vide(), intention="similaire", titre_reference="Dune", _ext={"action": "demander"}))
    verifier("« dans le genre de Dune » : pas d'action, le titre de référence reste", s["action"] == "aucune" and "dune" in s["titre_reference"].lower(), (s["action"], s["titre_reference"]))
finally:
    shutil.rmtree(T, ignore_errors=True)
print("%d vérifications, %d en échec" % (OK + KO, KO))
sys.exit(1 if KO else 0)
