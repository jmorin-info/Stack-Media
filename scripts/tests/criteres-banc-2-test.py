#!/usr/bin/env python3
"""criteres-banc-2-test.py (ia-autour-20261225, amélioration 9) : banc 2 de la recherche par phrase : studio ou marque, tri (« le dernier »,
« le plus long », « le mieux noté »), exclusions de qualité, de langue et de public, noir et blanc, genres composés. Sans modèle, hors ligne.

40 phrases écrites AVANT toute modification du moteur (scripts/tests/criteres-banc-2.json). 20 (numéros pairs, « reserve ») ne servent
JAMAIS à corriger le moteur : leur taux est la mesure honnête. Juge : celui du banc indépendant, en mode STRICT.
Aussi : le filtre sur un petit catalogue (tri, limite, studio, exclusions, noir et blanc, goûts) et la vitesse par phrase.
Option : --detail."""
import importlib.util, json, os, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.dirname(os.path.dirname(ICI))
sys.path.insert(0, os.path.join(PILE, "scripts", "intelligence"))
sys.dont_write_bytecode = True
import criteres as C

_s = importlib.util.spec_from_file_location("banc_indep", os.path.join(ICI, "criteres-banc-independant-test.py"))
J = importlib.util.module_from_spec(_s)
_s.loader.exec_module(J)

SEUIL_TRAVAIL = 19    # sur 20
SEUIL_RESERVE = 18    # sur 20 (plancher de non-régression, mesuré le 25/12 : 20/20)
BANC = json.load(open(os.path.join(ICI, "criteres-banc-2.json"), encoding="utf-8"))["phrases"]
N, KO = 0, 0


def v(nom, cond, detail=""):
    global N, KO
    N += 1
    KO += not cond
    print(("ok    " if cond else "ÉCHEC ") + nom + ((" : " + str(detail)) if detail and not cond else ""))


def it(cle, titre, **k):
    d = {"cle": cle, "type": "movie", "sorte": "film", "titre": titre, "annee": 2000, "duree_min": 100, "genres": [], "enfants": False, "image": 1,
         "son": 1, "remux": False, "dv": False, "langues": ["fre"], "sous_titres": [], "vu": {}, "ou": "mediatheque", "note": 6.0,
         "langue_orig": "en", "saisons": None, "affiche": None, "studios": [], "saga": None, "nb": False}
    d.update(k)
    return d


CAT = [it("film-1", "Toy Story", studios=["Pixar", "Disney"], saga="toy story", annee=1995, duree_min=81, note=8.0, enfants=True, genres=["Animation", "Familial"], personnes=["Tom Hanks"]),
       it("film-2", "Toy Story 4", studios=["Pixar", "Disney"], saga="toy story", annee=2019, duree_min=100, note=7.5, enfants=True, genres=["Animation", "Familial"], image=4),
       it("film-3", "Avengers : Endgame", studios=["Marvel"], annee=2019, duree_min=181, note=8.2, genres=["Action", "Science-Fiction"], image=4),
       it("film-4", "Iron Man", studios=["Marvel"], annee=2008, duree_min=126, note=7.6, genres=["Action", "Science-Fiction"]),
       it("film-5", "Le Troisième Homme", annee=1949, duree_min=104, note=7.9, genres=["Thriller", "Mystère"], nb=True),
       it("film-6", "Intouchables", annee=2011, duree_min=112, note=8.3, genres=["Comédie", "Drame"], langue_orig="fr"),
       it("film-7", "Mad Max : Fury Road", studios=["Warner"], annee=2015, duree_min=120, note=7.6, genres=["Action", "Aventure"], image=4),
       it("film-8", "Le Voyage de Chihiro", studios=["Ghibli"], annee=2001, duree_min=125, note=8.5, genres=["Animation", "Fantastique"], langue_orig="ja", langues=["jpn"]),
       it("film-9", "La La Land", annee=2016, duree_min=128, note=7.9, genres=["Comédie", "Drame", "Romance", "Musique"])]
LEX = {"personnes": {"tom hanks": ["film-1"]}, "noms_famille": {"hanks": "tom hanks"}, "roles": {"tom hanks": "acteur"}, "affichage": {"tom hanks": "Tom Hanks"},
       "titres": sorted(C.norm(x["titre"]) for x in CAT), "sagas": {"toy story": ["film-1", "film-2"]}, "sagas_affichage": {"toy story": "Toy Story"}}


def cles(phrase, **k):
    r = C.chercher(phrase, CAT, LEX, "parent", ["parent"], J.MAINTENANT, **k)
    return [x["cle"] for x in r["items"]], r


def main(a):
    lex, quoi = J.lexique()
    res = {True: [0, 0], False: [0, 0]}
    stricts = 0
    t0 = time.perf_counter()
    for p in BANC:
        r = C.comprendre(p["phrase"], lex, J.MAINTENANT)
        # sujets libres ajoutés APRÈS ce banc : ses attendus ne pouvaient pas les citer (« un film catastrophe » = « dit non compris ») ;
        # jugés par le banc 3 (criteres-banc-3-test.py), pas comptés comme « inventés » ici
        nus = dict(r, criteres=dict(r["criteres"], sujets=[], exclure_sujets=[]))
        stricts += J.juger(p["phrase"], p["attendu"], r, True)[0]
        ok, pb = J.juger(p["phrase"], p["attendu"], nus, True)
        res[p["reserve"]][1] += 1
        res[p["reserve"]][0] += ok
        if not ok:
            print("%s %2d « %s » [%s] : %s" % ("RÉSERVE" if p["reserve"] else "échec  ", p["n"], p["phrase"], p["categorie"], " ; ".join(pb)[:300]))
            if "--detail" in a:
                c = r["criteres"]
                print("        rendu : %s | non compris : %s | repli : %s" % ({k: x for k, x in c.items() if x != J.DEF.get(k)}, r["non_compris"], r["repli_titre"]))
    ms = (time.perf_counter() - t0) * 1000 / len(BANC)
    t, s = res[False], res[True]
    print("lexique : %s" % quoi)
    print("banc 2 : %d/%d ; phrases de travail %d/%d ; phrases gardées de côté %d/%d ; %.2f ms par phrase ; sujets libres comptés comme inventés : %d/40" % (t[0] + s[0], t[1] + s[1], t[0], t[1], s[0], s[1], ms, stricts))
    v("40 phrases, dont 20 gardées de côté (numéros pairs)", t[1] == 20 and s[1] == 20 and all(p["reserve"] == (p["n"] % 2 == 0) for p in BANC))
    v("phrases de travail >= %d/20" % SEUIL_TRAVAIL, t[0] >= SEUIL_TRAVAIL, t[0])
    v("phrases gardées de côté >= %d/20" % SEUIL_RESERVE, s[0] >= SEUIL_RESERVE, s[0])
    v("vitesse : moins de 5 ms par phrase (vrai lexique)", ms < 5, "%.2f ms" % ms)
    if not hasattr(C, "MARQUES"):
        print("moteur d'avant (pas de studio ni de tri) : essais du filtre non lancés")
        print("%d vérifications, %d échec(s)" % (N, KO))
        return 1 if KO else 0
    # ---- filtre, sur un petit catalogue
    k, r = cles("un pixar")
    v("studio : « un pixar » rend les deux Pixar et rien d'autre", sorted(k) == ["film-1", "film-2"], k)
    k, r = cles("le dernier marvel")
    v("tri : « le dernier marvel » rend UN titre, le plus récent", k == ["film-3"] and r["n"] == 1, (k, r["n"]))
    v("tri : le nombre de candidats est dit (n_avant_limite)", r.get("n_avant_limite") == 2, r.get("n_avant_limite"))
    k, r = cles("le plus long film")
    v("tri : « le plus long film » = le plus long", k == ["film-3"], k)
    k, r = cles("le plus court film d'animation")
    v("tri : « le plus court film d'animation »", k == ["film-1"], k)
    k, r = cles("les 3 meilleurs films d'action")
    v("tri : « les 3 meilleurs films d'action » = trois, par note", k == ["film-3", "film-4", "film-7"] or k == ["film-3", "film-7", "film-4"], k)
    k, r = cles("le plus vieux film")
    v("tri : « le plus vieux film » = le plus ancien (pas « avant 1980 »)", k == ["film-5"] and r["criteres"]["annee_max"] == 0, k)
    k, r = cles("film d'action pas marvel")
    v("exclusion de studio : « film d'action pas marvel »", k == ["film-7"], k)
    k, r = cles("un film pas en 4k")
    v("exclusion de qualité : « pas en 4k » retire les 4K (jamais appliqué à l'envers)", k and not {"film-2", "film-3", "film-7"} & set(k), k)
    k, r = cles("un film pas américain")
    v("exclusion de langue : « pas américain » retire la langue d'origine anglaise, et le dit", sorted(k) == ["film-6", "film-8"] and
      any("pays" in x["libelle"] for x in r["compris"]), (k, r["compris"]))
    k, r = cles("un film en noir et blanc")
    v("noir et blanc : seuls les titres marqués", k == ["film-5"], k)
    k, r = cles("un film sans sous titres")
    v("sans sous-titres : une piste française", "film-8" not in k and len(k) == 8, k)
    k, r = cles("une comédie musicale")
    v("genre composé : « comédie musicale » = musique", k == ["film-9"], k)
    k, r = cles("le dernier toy story")
    v("saga : « le dernier toy story »", k == ["film-2"], (k, r["criteres"].get("saga")))
    k, r = cles("un film pas en 4k en 4k")
    v("contradiction dite : rien, avec la phrase qui explique", not k and r["bloquant"], r["bloquant"])
    # ---- valider_criteres connaît les nouveaux champs
    f = C.valider_criteres({"studios": ["Pixar", "Inconnu"], "tri": "note", "limite": 3, "exclure_qualite": ["4K", "x"], "exclure_langues": ["en"],
                            "couleur": "noir_blanc", "sous_titres": "sans", "saga": "Star Wars", "exclure_studios": ["Marvel"]})
    v("valider_criteres : nouveaux champs gardés, valeurs hors liste retirées",
      f["studios"] == ["Pixar"] and f["tri"] == "note" and f["limite"] == 3 and f["exclure_qualite"] == ["4K"] and f["exclure_langues"] == ["en"] and
      f["couleur"] == "noir_blanc" and f["sous_titres"] == "sans" and f["saga"] == "Star Wars" and f["exclure_studios"] == ["Marvel"], f)
    v("défaut : chaque champ du schéma a son défaut, et rien d'autre", set(C.defaut()) == set(C.SCHEMA_CRITERES["properties"]) == set(C.SCHEMA_CRITERES["required"]))
    # ---- goûts (paramètre facultatif) : titre écarté retiré ; genre ou personne écarté relégué en fin de liste, sauf s'il est demandé
    g = {"titres": {"ecartes": [{"cle": "film-3"}]}, "genres": {"ecartes": [{"valeur": "Animation"}]}, "personnes": {"ecartes": [{"valeur": "Tom Hanks"}]}}
    r = C.filtrer(C.comprendre("un film", LEX, J.MAINTENANT)["criteres"], CAT, "parent", ["parent"], LEX, 20, gouts=g)
    k = [x["cle"] for x in r["items"]]
    v("goûts : le titre écarté n'est plus proposé", "film-3" not in k and r["n"] == 8, k)
    v("goûts : genre écarté (animation) relégué en fin de liste", set(k[-3:]) == {"film-1", "film-2", "film-8"}, k)
    v("goûts : ce qui est relégué est compté et dit", r.get("gouts") and r["gouts"].get("relegues") == 3 and r["gouts"].get("retires") == 1, r.get("gouts"))
    r = C.filtrer(C.comprendre("un film d'animation", LEX, J.MAINTENANT)["criteres"], CAT, "parent", ["parent"], LEX, 20, gouts=g)
    k = [x["cle"] for x in r["items"]]
    v("goûts : genre écarté mais DEMANDÉ dans la phrase : pas relégué (la note commande)", k[0] == "film-8" and r["gouts"]["relegues"] <= 1, (k, r.get("gouts")))
    r0 = C.filtrer(C.comprendre("un film", LEX, J.MAINTENANT)["criteres"], CAT, "parent", ["parent"], LEX, 20)
    v("goûts absents : même résultat qu'avant, pas de bloc goûts", len(r0["items"]) == 9 and "gouts" not in r0)
    print("%d vérifications, %d échec(s)" % (N, KO))
    return 1 if KO else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
