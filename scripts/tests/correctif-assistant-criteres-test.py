#!/usr/bin/env python3
"""correctif-assistant-criteres-test.py (ia-autour-20261225, amélioration 3) : essai hors ligne du correctif prêt pour la page
plan/ia-autour-20261225/correctifs-page/assistant-criteres.patch (assistant.py + criteres.py).

Copie config/demandes/app/*.py dans un dossier temporaire, y applique le correctif (s'il n'est pas déjà posé), importe assistant.py avec des
doublures (aucune médiathèque lue par le réseau, aucun modèle, aucun relais) et le catalogue précalculé par criteres.py, puis :
  - « un film avec Tom Cruise de moins de 2 h pas vu » : réponse par le moteur de critères, avec TOUS les critères (avant : 5 films de 109 à 147 min) ;
  - « pas d'horreur, plutôt feel good » : aucun film d'horreur ;
  - une phrase avec des mots non compris ne passe PAS par le moteur (chemin habituel, modèle ou règles) ;
  - modèle (doublure) : sa fiche est fusionnée avec les règles, rien n'est jeté (personne du modèle + durée des règles) ;
  - le schéma envoyé au modèle est l'ancien plus personnes, durée minimale, années, note, action.
La page n'est pas touchée ; aucun réseau."""
import glob, json, os, shutil, subprocess, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.dirname(os.path.dirname(ICI))
PATCH = os.path.join(PILE, "plan/ia-autour-20261225/correctifs-page/assistant-criteres.patch")
sys.dont_write_bytecode = True
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = (OK + 1, KO) if cond else (OK, KO + 1)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or not detail else " : %s" % str(detail)[:300]))


T = tempfile.mkdtemp(prefix="correctif-assistant-")
try:
    app = os.path.join(T, "config/demandes/app")
    os.makedirs(app)
    for f in glob.glob(os.path.join(PILE, "config/demandes/app/*.py")):
        shutil.copy(f, app)
    if "repondre_criteres" not in open(os.path.join(app, "assistant.py"), encoding="utf-8").read():
        r = subprocess.run(["git", "apply", "-p1", PATCH], cwd=T, capture_output=True, text=True)
        verifier("le correctif s'applique à la version actuelle de la page", r.returncode == 0, r.stderr.strip())
    else:
        print("(correctif déjà posé dans la page : essai sur la vraie version)")
    sys.path.insert(0, os.path.join(PILE, "scripts/intelligence"))
    import criteres as C0
    cat = C0.construire_catalogue(PILE)
    json.dump(cat, open(os.path.join(T, "catalogue.json"), "w"))
    os.environ["CATALOGUE_CRITERES"] = os.path.join(T, "catalogue.json")
    sys.path.remove(os.path.join(PILE, "scripts/intelligence"))
    sys.modules.pop("criteres", None)
    sys.path.insert(0, app)
    import assistant as A
    verifier("la copie de criteres.py (correctif ou page) est identique à scripts/intelligence/criteres.py (sinon : recopier)",
             open(os.path.join(app, "criteres.py"), encoding="utf-8").read() == open(os.path.join(PILE, "scripts/intelligence/criteres.py"), encoding="utf-8").read())
    verifier("assistant.py importe sa propre copie de criteres.py", A.CRIT is not None and A.CRIT.__file__.startswith(app), getattr(A.CRIT, "__file__", None))
    journal = []
    A.CTX["log"] = journal.append
    A.pool = lambda profil: ([], None)
    A.etat_modele = lambda: {"pret": False, "raison": "essai"}
    A.reponse_locale = lambda *a, **k: None
    etapes = []
    f = A.repondre("un film avec Tom Cruise de moins de 2 h pas vu", "parent", None, etapes.append)
    items = {it["cle"]: it for it in cat["items"]}
    tc = C0.personne_cles("tom cruise", cat["lexique"])
    cles = ["film-%d" % c["tmdb"] for c in f["items"]]
    verifier("Tom Cruise, moins de 2 h, pas vu : réponse du moteur de critères, tous critères respectés",
             f["source"] == "criteres" and cles and all(k in tc and (items[k]["duree_min"] or 999) <= 120 and not items[k]["vu"].get("parent") for k in cles),
             (f["source"], cles, f.get("message")))
    verifier("… la réponse dit ce qui a été compris (pastilles)", [x["libelle"] for x in f["compris"]] == ["pas vu par toi", "moins de 2 h", "film", "avec Tom Cruise"]
             and "avec Tom Cruise" in f["intro"], f.get("compris"))
    verifier("… journal de la page : source=criteres, sans le texte de la demande",
             any("source=criteres" in l for l in journal) and not any("Cruise" in l for l in journal), journal[-2:])
    f = A.repondre("pas d'horreur, plutôt feel good", "parent", None, etapes.append)
    verifier("« pas d'horreur » : aucun titre d'horreur", f["source"] == "criteres" and f["items"]
             and not any(any("horreur" in g.lower() for g in items["%s-%d" % ("film" if c["type"] == "movie" else "serie", c["tmdb"])]["genres"]) for c in f["items"]))
    verifier("phrase pas entièrement comprise : le moteur laisse la main (aucune réponse à moitié)",
             A.repondre_criteres("un film avec Tom Cruise qui se passe à Tokyo zigouigoui", "parent") is None)
    verifier("action (« ajoute Dune à ma liste ») : chemin habituel, rien n'est fait par le moteur", A.repondre_criteres("ajoute Dune à ma liste", "parent") is None)
    verifier("schéma du modèle : l'ancien + personnes, durée minimale, années, note, action",
             set(A.SCHEMA_REQUETE_ETENDU["properties"]) - set(A.SCHEMA_REQUETE["properties"]) == set(A.CHAMPS_ETENDUS)
             and set(A.CHAMPS_ETENDUS) <= set(A.SCHEMA_REQUETE_ETENDU["required"]))
    # modèle (doublure) : il comprend la personne, les règles la durée et « pas vu »
    A.etat_modele = lambda: {"pret": True, "raison": ""}
    fiche_modele = dict(A.requete_vide(), type="movie", personnes=["Tom Cruise"], annee_min=0, annee_max=0, note_min=0, duree_min_min=0, action="aucune")
    A.appeler_modele = lambda msg, schema, n, d: (fiche_modele, {})
    A.repondre_criteres_orig = A.repondre_criteres
    texte = "un truc avec Tom Cruise zigouigoui de moins de 2 h pas vu"
    f = A.repondre(texte, "parent", None, etapes.append)
    cles = ["film-%d" % c["tmdb"] for c in f["items"]]
    verifier("modèle + règles fusionnés : personne (modèle) ET durée, pas vu (règles), filtrés par le moteur",
             f["source"] == "modèle" and cles and all(k in tc and (items[k]["duree_min"] or 999) <= 120 and not items[k]["vu"].get("parent") for k in cles),
             (f.get("source"), cles, f.get("message")))
    fus = A.fusionner_criteres("un film de moins de 2 h", dict(A.requete_vide(), duree_max_min=150, _ext={"personnes": ["Tom Cruise"]}))
    verifier("fusion : ce que les règles ont compris gagne (2 h), ce que seul le modèle a compris reste (Tom Cruise)",
             fus["duree_max_min"] == 120 and fus["personnes"] == ["Tom Cruise"], fus)
    f = A.repondre("un film d'horreur", "enfants", None, etapes.append)
    verifier("profil Enfants : jamais un titre hors du filtre enfants",
             all(items["%s-%d" % ("film" if c["type"] == "movie" else "serie", c["tmdb"])]["enfants"] for c in f["items"]), f.get("items"))
finally:
    shutil.rmtree(T, ignore_errors=True)
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
