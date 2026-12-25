#!/usr/bin/env python3
"""donnees-claires-test.py (coherence-20261225, constats 2.4, 2.7, 2.9, 2.11, 2.12, genres, sagas, années, marque « enfants ») : hors ligne,
sur la fausse pile de fonctions-test.py (dossier temporaire, date figée au 25/12/2026, réseau refusé).
usage : python3 -I donnees-claires-test.py"""
import importlib.util, json, os, re, shutil, sys, tempfile, unittest
ICI = os.path.dirname(os.path.abspath(__file__)); PILE = os.path.abspath(os.path.join(ICI, "..", ".."))
DITES = tempfile.mkdtemp(prefix="dites-"); os.environ["MEDIA_DECISIONS_DITES"] = DITES
sys.dont_write_bytecode = True
sp = importlib.util.spec_from_file_location("base_fonctions", os.path.join(ICI, "fonctions-test.py"))
B = importlib.util.module_from_spec(sp); sp.loader.exec_module(B)               # construit la fausse pile (B.TMP)
sys.path.insert(1, os.path.join(PILE, "scripts"))
import annonces, calendrier, donnees, espace, fonctions_commun as F, sante  # noqa: E402


class Essai(unittest.TestCase):
    def test_genres_en_francais(self):
        self.assertEqual(F.genres_fr(["Mini-Series", "Children", "Suspense", "Martial Arts", "Musical", "Drama"]),
                         ["Mini-série", "Enfants", "Thriller", "Arts martiaux", "Comédie musicale", "Drame"])

    def test_annee_pas_collee(self):
        self.assertEqual([F.sans_annee(t, a) for t, a in (("Titans (2018)", 2018), ("Blade Runner (2049)", 2017), ("1917", 2019), ("Reign", 2013))],
                         ["Titans", "Blade Runner (2049)", "1917", "Reign"])
        D = donnees.Donnees()
        D.series_tmdb[100].update(titre="Série (2018)", annee=2018)
        self.assertEqual(D.serie(100)["titre"], "Série")

    def test_sagas_en_francais(self):
        for brut, cache, titres, premier, attendu in (
                ("The Incredibles Collection", None, ["Les Indestructibles", "Les Indestructibles 2"], True, "Les Indestructibles"),
                ("Zootopia Collection", "Zootopie - Saga", ["Zootopie"], True, "Zootopie"), ("Taken Collection", None, ["Taken", "Taken 2"], True, "Taken"),
                ("Marvel Cinematic Universe", None, [], True, "Univers cinématographique Marvel"), ("Son of Batman Collection", None, ["Batman vs. Robin"], False, "Son of Batman"),
                ("Sicario Collection", None, ["Sicario : La guerre des cartels"], False, "Sicario")):
            self.assertEqual(F.nom_saga(brut, cache, titres, premier), attendu)

    def test_meme_titre_que_le_calendrier(self):
        D = donnees.Donnees()
        D.cache_dates[4] = {"titre": "La Saga 4 : le titre français"}
        D.radarr.pop(4, None)
        D.a_venir_connu = [{"sorte": "suite", "tmdb": 4, "titre": "Saga 4: Open World", "annee": 2027, "saga": "Saga Test"}]
        self.assertEqual(annonces.suites(D)[0]["titre"], "La Saga 4 : le titre français")
        D.cache_dates[4] = {"titre": "Untitled Fourth Saga Test Film"}
        self.assertEqual(annonces.suites(D)[0]["titre"], "Suite de « Saga Test » (titre à venir)")

    def test_episodes_deja_chez_toi(self):
        D = donnees.Donnees()
        D.calendrier = [{"serie": 1, "s": 2, "e": n, "titre": "x", "utc": None, "date": d, "fichier": f, "suivi": True}
                        for n, d, f in ((1, "2026-12-25", True), (2, "2026-12-25", True), (3, "2027-01-03", False), (4, "2027-01-10", False))]
        e = calendrier.calculer(D, None)["titres"]["serie-100"]["etat"]
        self.assertIn("2 épisodes à venir, 2 déjà chez toi", e["detail"])
        self.assertNotIn("Épisode 1", e["libelle"])

    def test_trois_parts_de_definition(self):
        D = donnees.Donnees()
        ep = [{"e": i, "etat": "au_niveau", "image": q, "langues": ["fre"], "son": ""} for i, q in enumerate(["1080p WEB"] * 5 + ["720p WEB"] * 2 + ["480p TV"] * 3)]
        D.series_releve = {"1": {"titre": "Série", "saisons": [{"saison": 1, "episodes": ep}]}}
        p = next(l["phrase"] for l in sante.calculer(D)["lignes"] if l["id"] == "series")
        self.assertRegex(p, r"50(,0)? % en HD 1080p ou mieux, 20(,0)? % en HD 720p, 30(,0)? % en définition standard")

    def test_point_bas_annonce(self):
        s = open(os.path.join(PILE, "scripts/fonctions/espace.py"), encoding="utf-8").read()
        self.assertIn('"point_bas": "Place libre : %s aujourd\'hui, au plus bas %s le %s', s)

    def test_quoi_de_neuf(self):
        for f in ("scripts/quoi-de-neuf-source.json", "config/demandes/data/nouveautes.json"):
            p = os.path.join(PILE, f)
            if os.path.exists(p):
                t = open(p, encoding="utf-8").read()
                self.assertIsNone(re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", t), f)
                self.assertNotIn("60 jours", t); self.assertIn("corbeille de 14 jours", t)

    def test_collections_meme_marque_enfants(self):
        sys.path.insert(0, os.path.join(PILE, "scripts"))
        C = importlib.import_module("collections-calcul")
        f = lambda t, g, c, **k: dict({"tmdbId": t, "id": t, "hasFile": True, "title": "Film %d" % t, "originalTitle": "", "year": 2010, "genres": g, "certification": c, "movieFile": {},
                                       "originalLanguage": {"name": "English"}, "ratings": {}, "inCinemas": "2010-01-01"}, **k)
        C.radarr = lambda ch: [f(20, ["Animation", "Family"], "TP"), f(21, ["Animation", "Family"], ""), f(22, ["Thriller"], "16"), f(50, ["Animation", "Family"], "")] if ch == "movie" else []
        C.credits = lambda films, simuler: ({}, 0, 0); C.primes = lambda simuler: {}; C.sondes = dict
        s = C.calculer(True)[0]["films"]
        # 21 : classification inconnue, écarté comme dans la Médiathèque ; 50 : classification trouvée dans les dates, gardé des deux côtés
        self.assertEqual({k: v["enfants"] for k, v in s.items()}, {"20": True, "21": False, "22": False, "50": True})
        self.assertEqual(s["22"]["vu_par"], ["second"])


if __name__ == "__main__":
    r = unittest.main(exit=False, verbosity=1).result
    shutil.rmtree(B.TMP); shutil.rmtree(DITES)
    sys.exit(0 if r.wasSuccessful() else 1)
