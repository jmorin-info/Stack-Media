#!/usr/bin/env python3
"""vus-unique-test.py (coherence-20261225, constats 1.2, 1.3, 1.6, 1.7, 2.5, 2.10) : une seule fonction « vus », même réponse partout.
Fausse pile dans un dossier temporaire, date figée, réseau refusé, faux « tar » en échec (le bac à sable de l'unité le bloque).
usage : python3 -I vus-unique-test.py"""
import datetime, importlib, io, json, os, shutil, socket, sqlite3, subprocess, sys, tarfile, tempfile, unittest
ICI = os.path.dirname(os.path.abspath(__file__))
T = tempfile.mkdtemp(prefix="vus-unique-")
os.environ.update(FONCTIONS_RACINE=T, FONCTIONS_SORTIE=T + "/sortie", FONCTIONS_ETAT=T + "/etat", FONCTIONS_SANS_CHOWN="1", FONCTIONS_SAUVEGARDES_BOX=T + "/box",
                  FONCTIONS_MAINTENANT=str(datetime.datetime(2026, 12, 25, 20).timestamp()), MEDIA_DECISIONS_DITES=T + "/dites", PATH=T + "/bin:" + os.environ.get("PATH", "/usr/bin"))


def refuse(*a, **k):
    raise OSError("réseau interdit")


socket.socket.connect = refuse
sys.dont_write_bytecode = True
sys.path[:0] = [os.environ.get("ESSAI_FONCTIONS") or os.path.join(ICI, "..", "fonctions")]
D = "config/demandes/data/"


def w(rel, d):
    p = os.path.join(T, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8").write(d if isinstance(d, str) else json.dumps(d, ensure_ascii=False))


ts = lambda j, h=20, m=0: int(datetime.datetime(2026, 12, j, h, m).timestamp())
w("bin/tar", "#!/bin/sh\necho 'open impossible : fonction non implantée' >&2\nexit 2\n"); os.chmod(T + "/bin/tar", 0o755)


def base_kodi(chemin, series):
    c = sqlite3.connect(chemin)
    c.executescript("create table movie(idMovie, idFile, c00); create table files(idFile, lastPlayed, playCount); create table tvshow(idShow, c00);"
                    "create table episode(idEpisode, idFile, idShow, c12, c13); create table uniqueid(media_id, media_type, value, type);")
    for i, (nom, tvdb, tmdb, eps) in enumerate(series, 1):
        c.execute("insert into tvshow values (?,?)", (i, nom))
        c.executemany("insert into uniqueid values (?,'tvshow',?,?)", [(i, str(tvdb), "tvdb"), (i, str(tmdb), "tmdb")])
        for s, e, q in eps:
            f = i * 1000 + s * 100 + e
            c.execute("insert into files values (?,?,1)", (f, q)); c.execute("insert into episode values (?,?,?,?,?)", (f, f, i, s, e))
    c.commit(); c.close()


os.makedirs(T + "/box"); os.makedirs(T + "/etat")
base_kodi(T + "/m.db", [("Sans id", 9001, 9001, [])])                              # base « Master » : TMDb = TVDB, faux
base_kodi(T + "/h.db", [("Sans id", 9001, 501, []), ("Nocturne", 700, 7, [(1, 9, "2026-12-18 21:00:00")])])
with tarfile.open(T + "/a.tar", "w") as t:
    t.add(T + "/m.db", "storage/.kodi/userdata/Database/MyVideos131.db"); t.add(T + "/h.db", "storage/.kodi/userdata/profiles/home/Database/MyVideos131.db")
subprocess.run(["zstd", "-q", T + "/a.tar", "-o", T + "/box/box-20261225-000000.tar.zst"], check=True)

w(D + "profils/profils.json", {"profils": [{"id": "parent", "nom": "A"}, {"id": "camille", "nom": "B"}, {"id": "enfants", "nom": "E", "enfant": True}]})
w(D + "profils/regles.json", {"regles": [{"genre": "tv", "tmdb": 14, "de": "parent", "vers": "camille", "futur": True}]})
S = [(1, 7, "Nocturne", 10), (2, 71, "Le Sorceleur", 4), (3, 14, "Série B", 7), (4, 5, "Friends", 3), (5, 0, "Sans id (2017)", 2), (6, 0, "Introuvable", 2), (7, 29, "Titans", 3)]
w("etat/releve.json", {"sonarr": {"series": [{"id": i, "tmdb": t, "tvdb": {5: 9001, 6: 9002}.get(i, i * 100), "titre": n, "episodes_fichiers": k, "suivi": True, "genres": ["Drama"]} for i, t, n, k in S],
                                  "calendrier": [{"serie": 3, "s": 2, "e": 7, "date": "2027-01-07", "fichier": False}]},
                       "historique": {"radarr": [], "sonarr": [{"h": 1, "ev": "import", "t": ts(25, 19), "serie": 2, "s": 2, "e": 2, "item": 9, "nom": "x", "langues": [], "cf": [], "client": True, "res": 1080}]}})      # arrivé APRÈS le marquage
eps = lambda s, l, etat="au_niveau": {"saison": s, "episodes": [{"e": e, "etat": etat, "langues": ["fre"], "st_fr": True} for e in l]}
w(D + "qualite/series-releve.json", {"series": {"1": {"saisons": [eps(1, range(1, 11))]}, "2": {"saisons": [eps(1, [1, 2]), eps(2, [1, 2])]},
                                                "3": {"saisons": [eps(2, range(1, 7)), eps(2, [7], "a_venir")]}, "4": {"saisons": [eps(1, [1, 2, 3])]},
                                                "5": {"saisons": [eps(1, [1, 2])]}, "6": {"saisons": [eps(1, [1, 2])]}, "7": {"saisons": [eps(1, [1, 2, 3]), eps(2, [1], "absent_non_suivi")]}}})
R = lambda s, e, vu=1, j="2026-12-17": {"s": s, "se": 1 if s != 30 else 2, "ep": e, "vu": vu, "der": j, "min": 42}
w(D + "biblio-releve.json", {"maj": ts(25, 17), "films": [{"tmdb": "900", "titre": "Vu télé", "vu": 1, "der": "2026-12-14"}],
                             "series": [{"id": 10, "tmdb": "7", "titre": "Nocturne"}, {"id": 30, "tmdb": "14", "titre": "Série B"}, {"id": 70, "tmdb": "29", "titre": "L'Attaque"}],
                             "episodes": [R(10, e) for e in range(1, 9)] + [R(30, 6), R(30, 6), R(30, 5, 0)] + [R(70, 1, 1, "2026-12-24")]})
seance = lambda serie, s, e, j, vu, duree=1449, fini=True, **k: dict({"type": "episode", "serie": serie, "s": s, "e": e, "debut": ts(j), "fin": ts(j) + vu, "vu_s": vu, "duree": duree,
                                                                       "pos_fin": vu, "termine": fini}, **k)
J = [seance("L'Attaque", 1, 1, 21, 1200, tmdb=29), seance("L'Attaque", 1, 2, 21, 1200, tmdb_serie=29), seance("L'Attaque", 1, 2, 21, 1200, tmdb=29),
     seance("Friends", 1, 1, 22, 75, 82, tmdb=5), seance("Friends", 1, 2, 22, 200, 1400, tmdb=5)]
J += [dict(seance("Le Sorceleur", 1, 1, 25, 0, 3600, tmdb=71), reconstitue=True, origine="marquage")]
w(D + "visionnage/journal-2026.jsonl", "".join(json.dumps(x) + "\n" for x in J))
c = sqlite3.connect(os.path.join(T, D + "vus.db"))
c.execute("create table actions (id integer primary key, quand integer, genre text, tmdb integer, portee text, saison integer, episode integer, action text, etat text, fait_quand integer, ref integer)")
c.executemany("insert into actions values (?,?,?,?,?,?,?,?,?,?,?)", [
    (1, ts(25, 17), "tv", 71, "serie", None, None, "vu", "faite", ts(25, 17) + 300, None), (2, ts(24, 12), "tv", 29, "episode", 1, 1, "vu", "faite", ts(24, 12) + 5, None),
    (3, ts(24, 13), "tv", 5, "saison", 1, None, "vu", "faite", ts(24, 13), None), (4, ts(24, 14), "tv", 5, "saison", 1, None, "restaurer", "faite", ts(24, 14), 3),
    (5, ts(23, 9), "movie", 901, "film", None, None, "nonvu", "faite", ts(23, 9), None)])
c.commit(); c.close()
c = sqlite3.connect(os.path.join(T, D + "notes.db"))
c.execute("create table notes (profil text, genre text, tmdb integer, etoiles integer, quand integer)")
c.executemany("insert into notes values (?,?,?,?,?)", [("parent", "movie", 900, 4, ts(20)), ("parent", "movie", 902, 5, ts(20)), ("parent", "movie", 901, 5, ts(20)),
                                                       ("parent", "movie", 903, 0, ts(20)), ("parent", "tv", 7, 5, ts(20))])
c.commit(); c.close()

import fonctions_commun as F  # noqa: E402
import vus_anciens, fonctions, fiches  # noqa: E402
lire = lambda n: json.load(open(T + "/sortie/" + n, encoding="utf-8"))
AVANT = {}
for d, _, fs in os.walk(T + "/config"):
    for f in fs:
        AVANT[os.path.join(d, f)] = open(os.path.join(d, f), "rb").read()


class Essai(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code_sauvegarde = vus_anciens.main(["--appliquer"])
        cls.err = io.StringIO(); vrai, sys.stderr = sys.stderr, cls.err
        try:
            cls.code = fonctions.main(["--appliquer"])
        finally:
            sys.stderr = vrai

    def serie(self, pid, cle):
        return next(x for x in lire("vus/%s.json" % pid)["series"] if x["cle"] == cle)

    def test_sauvegarde_lue_sans_tar(self):
        a = json.load(open(T + "/etat/vus-anciens.json"))
        self.assertEqual([(e["s"], e["e"]) for e in a["profils"]["home"]["episodes"]], [(1, 9)])
        self.assertEqual(a["ids_series"], {"9001": 501, "700": 7})             # « TMDb = TVDB » de la base Master écarté

    def test_union_et_prochain(self):
        x = self.serie("parent", "serie-7")                                    # 8 au relevé + 1 dans la sauvegarde
        self.assertEqual((x["vus"], x["presents"], x["prochain"]["s"], x["prochain"]["e"], x["prochain"]["etat"]), (9, 10, 1, 10, "chez_toi"))

    def test_marquage_serie(self):
        x = self.serie("parent", "serie-71")
        self.assertEqual([(e["s"], e["e"]) for e in x["episodes"]], [(1, 1), (1, 2), (2, 1)])    # pas l'épisode arrivé après le geste
        self.assertEqual((x["temps_s"], {e["origine"] for e in x["episodes"]}), (0, {"marque"}))

    def test_sans_doublon_et_date_reelle(self):
        x = self.serie("parent", "serie-29")
        self.assertEqual((x["vus"], x["temps_s"], x["prochain"]["etat"]), (2, 3600, "chez_toi"))
        self.assertEqual(datetime.date.fromtimestamp(x["quand"]).day, 21)      # pas le 24, jour du marquage
        r = {i["cle"]: i for i in lire("reprises.json")["profils"]["parent"]}
        self.assertEqual((r["serie-29"]["quand"], r["serie-29"]["episode"]), ("2026-12-21", "S01E03"))
        self.assertNotIn("serie-5", r)

    def test_duree_minimale_et_annulation(self):
        self.assertFalse([x for x in lire("vus/parent.json")["series"] if x["cle"] == "serie-5"])    # 75 s, puis un septième ; saison marquée puis annulée

    def test_camille(self):
        x = self.serie("camille", "serie-14")
        self.assertEqual((x["vus"], x["prochain"]["etat"], x["prochain"]["libelle"]), (1, "chez_toi", "5 épisodes non vus : commence par S2 É1"))
        self.assertFalse([y for y in lire("vus/parent.json")["series"] if y["cle"] == "serie-14"])

    def test_films_et_notes(self):
        self.assertEqual({(f["tmdb"], f["origine"]) for f in lire("vus/parent.json")["films"]}, {(900, "tele"), (902, "note")})      # 901 : « non vu » après la note

    def test_memes_nombres_partout(self):
        v, ix = lire("vus.json")["profils"], {x["cle"]: x for x in lire("fiches/index.json")["titres"]}
        for p in ("parent", "camille"):
            x = lire("vus/%s.json" % p)
            self.assertEqual((v[p]["episodes_vus"], v[p]["films_vus"]), (x["totaux"]["episodes_vus"], x["totaux"]["films_vus"]))
            for s in x["series"]:
                self.assertEqual(ix[s["cle"]]["entame"].get(p) or (s["presents"] if ix[s["cle"]]["vu"].get(p) else 0), s["vus_presents"])
        r = lire("recap-semaine.json")["profils"]["parent"]
        self.assertEqual((r["temps_vu_min"], len(r["titres_finis"])), (65, 2))      # 3 600 s + 75 s + 200 s, aucun marquage

    def test_series_sans_identifiant(self):
        ix = {x["cle"]: x for x in lire("fiches/index.json")["titres"]}
        self.assertIn("serie-501", ix); self.assertIn("serie-tvdb-9002", ix)
        f = lire("fiches/serie-tvdb-9002.json")
        self.assertEqual((f["tmdb"], f["tvdb"], len(f["saisons"][0]["episodes"])), (None, 9002, 2))
        self.assertIn("Introuvable", self.err.getvalue())
        self.assertEqual({x["etat"] for x in lire("etat.json")["series_signalees"]}, {"box", "repli"})

    def test_collections_meme_fonction(self):
        sys.path.insert(0, os.path.join(ICI, ".."))
        C = importlib.import_module("collections-calcul")
        self.assertEqual(set(C.vus()["parent"]), {f["tmdb"] for f in lire("vus/parent.json")["films"]})      # une note vaut « vu » ici aussi

    def test_lecture_seule(self):
        self.assertEqual(self.code, 0, self.err.getvalue())
        for p, o in AVANT.items():
            self.assertEqual(open(p, "rb").read(), o, p)


if __name__ == "__main__":
    r = unittest.main(exit=False, verbosity=1).result
    shutil.rmtree(T)
    sys.exit(0 if r.wasSuccessful() else 1)
