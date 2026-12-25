#!/usr/bin/env python3
"""correctif-barre-recherche-test.py (ia-autour-20261225, amélioration 3) : essai hors ligne du correctif prêt pour la barre de recherche
plan/ia-autour-20261225/correctifs-page/barre-recherche-criteres.patch (portail.py ; s'appuie sur assistant-criteres.patch).

Copie config/demandes/app/*.py dans un dossier temporaire, y applique les deux correctifs, importe portail.py et assistant.py avec des
doublures (la base en ligne est une doublure qui NOTE chaque appel), et vérifie :
  - une phrase comprise est servie localement, avec ses pastilles, SANS appel à la base en ligne (le texte ne sort pas de la maison) ;
  - chaque résultat respecte tous les critères ; statut local et Ma liste toujours ajoutés (même décoration qu'avant) ;
  - un titre (« Oppenheimer ») ou une phrase pas entièrement comprise part comme avant vers la recherche par titre ;
  - profil Enfants : seulement des titres pour enfants."""
import glob, json, os, shutil, subprocess, sys, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.dirname(os.path.dirname(ICI))
P1 = os.path.join(PILE, "plan/ia-autour-20261225/correctifs-page/assistant-criteres.patch")
P2 = os.path.join(PILE, "plan/ia-autour-20261225/correctifs-page/barre-recherche-criteres.patch")
sys.dont_write_bytecode = True
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = (OK + 1, KO) if cond else (OK, KO + 1)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or not detail else " : %s" % str(detail)[:300]))


T = tempfile.mkdtemp(prefix="correctif-barre-")
try:
    app = os.path.join(T, "config/demandes/app")
    os.makedirs(app)
    for f in glob.glob(os.path.join(PILE, "config/demandes/app/*.py")):
        shutil.copy(f, app)
    for marque, fichier, patch in (("repondre_criteres", "assistant.py", P1), ("chercher_phrase", "portail.py", P2)):
        if marque not in open(os.path.join(app, fichier), encoding="utf-8").read():
            r = subprocess.run(["git", "apply", "-p1", patch], cwd=T, capture_output=True, text=True)
            verifier("le correctif %s s'applique" % os.path.basename(patch), r.returncode == 0, r.stderr.strip())
    sys.path.insert(0, os.path.join(PILE, "scripts/intelligence"))
    import criteres as C0
    cat = C0.construire_catalogue(PILE)
    json.dump(cat, open(os.path.join(T, "catalogue.json"), "w"))
    os.environ["CATALOGUE_CRITERES"] = os.path.join(T, "catalogue.json")
    sys.path.remove(os.path.join(PILE, "scripts/intelligence"))
    sys.modules.pop("criteres", None)
    sys.path.insert(0, app)
    import assistant as A
    import portail as P
    APPELS = []

    class Dispo:
        class Erreur(Exception):
            pass

        def ombi(self, chemin, corps=None):
            APPELS.append(chemin)
            return []

        def local(self, g, t):
            return {"code": "bib"} if "%s-%d" % ("film" if g == "movie" else "serie", t) in {it["cle"] for it in cat["items"] if it["ou"] == "mediatheque"} else None

        def statut_cache(self, g, t):
            return None

        def lire(self, *a):
            return None

        def titres_arr(self, g):
            return []

    P.CTX.update({"dispo": Dispo(), "log": lambda m: None})
    P.dans_liste = lambda profil, g, t: False
    P.ok_enfants = lambda g, t, *x: True
    P.exclu = lambda g, t, *x: False
    P.correction = lambda q: None
    items = {it["cle"]: it for it in cat["items"]}
    tc = C0.personne_cles("tom cruise", cat["lexique"])
    r = P.chercher("un film avec Tom Cruise de moins de 2 h pas vu", "parent")
    cles = ["film-%d" % x["tmdb"] for x in r["items"]]
    verifier("phrase comprise : résultats locaux, tous les critères respectés",
             r.get("phrase") and cles and all(k in tc and (items[k]["duree_min"] or 999) <= 120 and not items[k]["vu"].get("parent") for k in cles), r)
    verifier("… aucun appel à la base en ligne (le texte ne sort pas de la maison)", APPELS == [], APPELS)
    verifier("… pastilles « ce que j'ai compris » et nombre total", [x["libelle"] for x in r["compris"]] == ["pas vu par toi", "moins de 2 h", "film", "avec Tom Cruise"]
             and r["n_total"] >= len(r["items"]))
    verifier("… même décoration qu'avant (badge « Dans ta médiathèque »)", all(x["badge"] == "Dans ta médiathèque" for x in r["items"]))
    r = P.chercher("une comédie avec Louis de Funès", "parent")
    verifier("rien trouvé : la réponse dit pourquoi (bloquant), sans appel en ligne", r.get("phrase") and not r["items"] and r.get("bloquant") and APPELS == [], r)
    r = P.chercher("Oppenheimer", "parent")
    verifier("un titre : recherche par titre comme avant (base en ligne)", APPELS and "Oppenheimer" in APPELS[-1] and not r.get("phrase"), APPELS)
    APPELS.clear()
    r = P.chercher("film tchoupi bidule", "parent")
    verifier("phrase pas entièrement comprise : recherche par titre comme avant", APPELS and not r.get("phrase"), APPELS)
    r = P.chercher("un film d'horreur des années 80", "enfants")
    verifier("profil Enfants : seulement des titres pour enfants", all(items["%s-%d" % ("film" if x["type"] == "movie" else "serie", x["tmdb"])]["enfants"]
                                                                         for x in r["items"]), r.get("items"))
finally:
    shutil.rmtree(T, ignore_errors=True)
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
