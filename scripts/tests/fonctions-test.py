#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fonctions-test.py : essais hors ligne des fonctions de la page (chantier fonctions-20261225).

Fausse pile dans un dossier temporaire (FONCTIONS_RACINE), date figée (FONCTIONS_MAINTENANT), réseau coupé (socket refusé) :
sagas (ordre de l'histoire, manquant à venir, volet en dessous, prochain par profil), calendrier (états en mots, date prenable,
agenda .ics sans raison personnelle), reprises (la séance la plus récente gagne, marque « vu » de la page), ce soir (Enfants :
classification connue et adaptée seulement ; à deux : jamais un titre vu par l'un), prêt pour ce soir, santé (+ historique d'un point
par jour), fiches (même réalisateur, mêmes acteurs, saga), « Nouveau chez toi » (vague d'installation écartée, montée avec gain,
remplacement sans gain ignoré), affiches locales et clarté du logo, index de la médiathèque (sorte, vu, dv, langues, date d'arrivée réelle), saisons d'une série (vus par profil, titres des épisodes, sous-titres), demandes (qui, quand, étapes, blocages, gestes réels), noms de disque affichables, « Pour toi » (rayons sans doublon, Enfants), « Ta semaine », phrase « pour toi » du calendrier. Empreinte des données de la fausse pile identique avant / après.

usage : python3 -I scripts/tests/fonctions-test.py
"""
import datetime, hashlib, json, os, socket, sqlite3, subprocess, sys, tempfile, unittest

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(ICI), "fonctions")
TMP = tempfile.mkdtemp(prefix="fonctions-test-")
AUJ = datetime.date(2026, 12, 25)
os.environ.update(FONCTIONS_RACINE=TMP, FONCTIONS_SORTIE=os.path.join(TMP, "sortie"), FONCTIONS_ETAT=os.path.join(TMP, "etat"),
                  FONCTIONS_MAINTENANT=str(datetime.datetime(2026, 12, 25, 12, 0).timestamp()), FONCTIONS_SANS_CHOWN="1",
                  FONCTIONS_SAUVEGARDES=os.path.join(TMP, "sauvegardes"), FONCTIONS_LIB=os.path.join(TMP, "lib"),
                  FONCTIONS_TRIDENT=os.path.join(TMP, "trident"))


def _pas_de_reseau(*a, **k):
    raise OSError("réseau interdit pendant les essais")


socket.socket.connect = _pas_de_reseau
socket.create_connection = _pas_de_reseau
sys.path.insert(0, SCRIPTS)
sys.dont_write_bytecode = True


def w(rel, d):
    p = os.path.join(TMP, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        if isinstance(d, str):
            f.write(d)
        else:
            json.dump(d, f, ensure_ascii=False)


def ts(j, h=20):
    return int(datetime.datetime(2026, 12, j, h, 0).timestamp())


def q(qn="Remux-2160p", dv="7-FEL", hdr="DV HDR10"):
    return {"k4": "2160" in qn, "remux": "Remux" in qn, "qn": qn, "dv": dv, "hdr": hdr, "atmos": False, "thd_atmos": True, "dtsx": False, "go": 50}


def film(t, titre, to, a, d, g, cert, saga=None, qq=None, r=("R1",), ac=("A1", "A2"), note=7.5, ajout="2026-12-01", l="en"):
    return {"t": titre, "to": to, "a": a, "d": d, "g": g, "ge": g, "cert": cert, "l": l, "p": "https://image.tmdb.org/t/p/original/x%d.jpg" % t,
            "s": saga, "q": qq or q(), "note": note, "votes": 1000, "sortie": "%d-06-01" % a, "ajout": ajout, "r": list(r), "ac": list(ac), "vu": False}


def hist(ev, t, item, nom, res, client=True, raison=None, langues=("English", "French"), serie=None, se=None, qualite=None):
    hist.n += 1
    return {"h": hist.n, "ev": ev, "t": t, "item": item, "serie": serie, "s": se[0] if se else None, "e": se[1] if se else None, "nom": nom,
            "qualite": qualite, "res": res, "langues": list(langues), "cf": [], "client": client, "raison": raison}


hist.n = 0


def historique():
    """Journal des imports : vague d'installation le 13/12 (60 films sans client), puis vraies arrivées et montées."""
    r = [hist("import", ts(13, 11), 1000 + i, "Vieux film %d.avi" % i, 480, client=False) for i in range(60)]
    r += [hist("import", ts(10), 22, "Thriller.2012.1080p.BluRay", 1080),                                    # avant la mise en service
          hist("suppr", ts(23, 10), 2, "Saga two (2004) [Bluray-1080p][AC3 5.1].mkv", 1080, raison="Upgrade"),
          hist("import", ts(23, 10) + 5, 2, "Saga.Two.2004.2160p.UHD.BluRay.REMUX.DV.HDR10.TrueHD.Atmos.7.1", 2160, qualite="Remux-2160p"),
          hist("suppr", ts(23, 11), 3, "Saga three (2008) [Remux-2160p][DV HDR10].mkv", 2160, raison="Upgrade"),           # même qualité
          hist("import", ts(23, 11) + 5, 3, "Saga.Three.2008.2160p.REMUX.DV.HDR10", 2160, client=False),
          hist("suppr", ts(22, 9), 23, "Seen (2013) [Remux-2160p].mkv", 2160, raison="MissingFromDisk"),               # rétabli
          hist("import", ts(22, 9) + 60, 23, "Seen.2013.2160p.REMUX.DV", 2160),
          hist("import", ts(24, 9), 24, "Fresh.2020.2160p.WEB-DL.DV.HDR.DDP5.1", 2160)]                                # vraie arrivée
    s = [hist("import", ts(24, 8) + i, 300 + i, "Serie.S01E0%d.1080p.WEB" % i, 1080, serie=1, se=(1, i)) for i in (1, 2, 3)]
    s += [hist("suppr", ts(24, 7), 304, "Série - S01E04 [WEBDL-1080p].mkv", 1080, raison="Upgrade", langues=("English",), serie=1, se=(1, 4)),
          hist("import", ts(24, 7) + 3, 304, "Serie.S01E04.MULTI.1080p.WEB", 1080, serie=1, se=(1, 4))]
    return {"quand": ts(25, 6), "radarr": sorted(r, key=lambda x: (x["t"], x["h"])), "sonarr": sorted(s, key=lambda x: (x["t"], x["h"]))}


def construire():
    D = "config/demandes/data/"
    w(D + "profils/profils.json", {"profils": [{"id": "parent", "nom": "Parent"}, {"id": "second", "nom": "Camille"},
                                               {"id": "enfants", "nom": "Enfants", "enfant": True}]})
    w(D + "profils/regles.json", {"regles": []})
    sg = {"id": 10, "nom": "Saga Test Collection"}
    films = {
        1: film(1, "Saga 1", "saga one", 2001, 120, ["Aventure"], "12", sg),
        2: film(2, "Saga 2", "saga two", 2004, 125, ["Aventure"], "12", sg, qq=q("Bluray-1080p", "", "")),
        3: film(3, "Saga 3", "saga three", 2008, 130, ["Aventure"], "12", sg),
        5: film(5, "Prequel", "the prequel", 2015, 110, ["Aventure"], "12", sg),
        20: film(20, "Dessin animé", "cartoon", 2010, 85, ["Animation", "Familial"], "TP", r=("R1",)),
        21: film(21, "Animé sans classification", "noclass", 2011, 80, ["Animation", "Familial"], ""),
        22: film(22, "Thriller", "thriller", 2012, 100, ["Thriller"], "16"),
        23: film(23, "Vu par Camille", "seen", 2013, 115, ["Comédie"], "TP", ac=("A2",)),
        24: film(24, "Arrivé hier", "fresh", 2020, 88, ["Drame"], "12", ajout="2026-12-24"),
    }
    w(D + "collections/collections.json", {"films": {str(k): v for k, v in films.items()},
                                           "collections": [{"groupe": "sagas", "id": "saga-10", "titre": "Saga Test", "items": [1, 2, 3, 5]}]})
    rad = [{"id": k, "tmdb": k, "titre": v["t"], "annee": v["a"], "fichier": True, "suivi": True, "statut": "released", "genres": [], "cert": v["cert"]}
           for k, v in films.items()]
    rad.append({"tmdb": 4, "titre": "Saga 4", "annee": 2027, "fichier": False, "suivi": True, "statut": "announced", "genres": ["Adventure"]})
    rad.append({"tmdb": 50, "titre": "Famille 50", "annee": 2026, "fichier": False, "suivi": False, "statut": "released", "genres": ["Animation", "Family"]})
    rad.append({"tmdb": 30, "titre": "Demandé", "annee": 2026, "fichier": False, "suivi": True, "statut": "inCinemas", "genres": ["Drama"]})
    col = [{"tmdb": 10, "titre": "Saga Test Collection", "films": [
        {"tmdb": i, "titre": t, "tri": n, "annee": a, "statut": s, "exclu": False} for i, t, n, a, s in
        ((1, "Saga 1", "saga one", 2001, "released"), (2, "Saga 2", "saga two", 2004, "released"), (3, "Saga 3", "saga three", 2008, "released"),
         (5, "Prequel", "prequel", 2015, "released"), (4, "Saga 4", "saga four", 2027, "announced"))]}]
    w("etat/releve.json", {"radarr": {"films": rad, "collections": col}, "radarr_quand": ts(25, 6),
                           "sonarr": {"series": [{"id": 1, "tmdb": 100, "tvdb": 1000, "titre": "Série", "suivi": True, "duree": 45, "reseau": "Réseau",
                                                  "episodes_fichiers": 5, "cert": "TV-14", "genres": ["Drama"]}],
                                      "calendrier": [{"serie": 1, "s": 2, "e": 1, "titre": "TBA", "utc": "2027-01-08T02:00:00Z", "date": "2027-01-07",
                                                      "fichier": False, "suivi": True},
                                                     {"serie": 1, "s": 2, "e": 2, "titre": "Fin", "utc": "2027-01-15T02:00:00Z", "date": "2027-01-14",
                                                      "fichier": False, "suivi": True}],
                                      "saisons": {"1": {"2": {"n": 2, "derniere": "2027-01-14", "fin": "2027-01-14", "dernier_e": 2}}}},
                           "historique": historique()})
    w("scripts/collections-calcul.py", 'UNIVERS = [("univ", "Univers Test", [("prequel", 2015), ("saga one", 2001), ("saga two", 2004), ("saga three", 2008), ("saga four", 2027)])]\n')
    pist = {}
    for k, v in films.items():
        pist["smb://x/films/%s {tmdb-%d}/f [Remux-2160p].mkv" % (v["to"], k)] = {
            "type": "film", "titre": v["t"], "regle": "vo-stfr", "vo": "eng", "repli": False, "pistes": [[0, "eng", "TrueHD Atmos", 7.1], [1, "fre", "AC3", 5.1]],
            "attendue": {"index": 0, "langue": "eng", "codec": "AC3" if k == 2 else "TrueHD Atmos", "canaux": 5.1 if k == 2 else 7.1},
            "attendue_enfants": {"index": 1, "langue": "fre", "codec": "AC3", "canaux": 5.1}}
    pist["smb://x/series/Série/S01E01.mkv"] = {"type": "episode", "titre": "Série", "regle": "vo-stfr", "vo": "eng", "langues": ["eng"]}
    w(D + "pistes-audio.json", pist)
    w(D + "qualite/mediatheque-filtres.json", {"films": {str(k): {"sous_titres": ["fre"] if k != 3 else []} for k in films}})
    w(D + "qualite/series-releve.json", {"series": {"1": {"tvdb": 1000, "titre": "Série", "saisons": [{"saison": 1, "episodes": [
        {"e": e, "etat": "au_niveau", "image": "1080p WEB", "son": "DD+ 5.1", "langues": ["eng"], "st_fr": e != 5} for e in range(1, 6)]}]}}})
    j = [{"type": "episode", "serie": "Série", "tmdb_serie": 100, "s": 1, "e": 3, "debut": ts(20), "fin": ts(20, 21), "duree": 2700, "pos_fin": 2700, "termine": True},
         {"type": "episode", "serie": "Série", "tmdb_serie": 100, "s": 1, "e": 4, "debut": ts(23), "fin": ts(23, 21), "duree": 2700, "pos_fin": 900, "termine": False},
         {"type": "movie", "tmdb": 1, "titre": "Saga 1", "debut": ts(22), "fin": ts(22, 22), "duree": 7200, "pos_fin": 7200, "termine": True},
         {"type": "movie", "tmdb": 3, "titre": "Saga 3", "debut": ts(24), "fin": ts(24, 21), "duree": 7800, "pos_fin": 3600, "termine": False}]
    w(D + "visionnage/journal-2026.jsonl", "".join(json.dumps(x) + "\n" for x in j))
    w(D + "profils/vus-second.json", {"movie:23": "vu"})
    w(D + "ma-liste.json", {"parent": [{"type": "movie", "tmdb": 30}]})
    w(D + "profils/demandes-par.jsonl", json.dumps({"t": ts(20), "type": "movie", "tmdb": 30, "profil": "second", "sorte": "demander"}) + "\n")
    w(D + "box-absente.json", {"absente": True, "depuis": ts(24, 9), "source": "essai"})
    os.makedirs(os.path.join(TMP, "config/bazarr/db"), exist_ok=True)
    b = sqlite3.connect(os.path.join(TMP, "config/bazarr/db/bazarr.db"))
    b.executescript("create table table_history_movie (action integer, language text, radarrId integer, timestamp text);"
                    "create table table_history (action integer, language text, sonarrEpisodeId integer, sonarrSeriesId integer, timestamp text);"
                    "create table table_episodes (sonarrEpisodeId integer, sonarrSeriesId integer, season integer, episode integer, title text);"
                    "insert into table_episodes values (301, 1, 1, 1, 'Pilote'), (303, 1, 1, 3, 'Le troisième');"
                    "insert into table_history_movie values (1, 'fr', 20, '2026-12-21 10:00:00'), (1, 'en', 21, '2026-12-21 10:00:00'),"
                    "(1, 'fr', 24, '2026-12-24 12:00:00');")
    b.commit()
    b.close()
    w(D + "enfants-exclusions.json", {"movie": [], "tv": [], "motifs": []})
    w(D + "liens/etat.json", {"titres": {"film:9": {"type": "film", "tmdb": 1, "etat": "pret", "vu": ts(25, 12)}}, "maj": ts(25, 12)})
    w(D + "intelligence/usage/scores-parent.json", {"bibliotheque": [{"cle": "film-23", "score": 90, "raison": "Parce que tu as aimé « Saga 1 » (aventure)."}]})
    w(D + "intelligence/usage/gouts.json", {"profils": {"parent": {"signaux": 40, "dimensions": {"realisateurs": [{"valeur": "R9", "preuves": [{"titre": "Saga 1"}]}]}},
                                                        "second": {"signaux": 2, "dimensions": {}}}})
    w(D + "intelligence/anticiper/suite.json", {"series": []})
    w(D + "intelligence/anticiper/espace.json", {"disques": {"wd": {"libre_go": 1000, "taille_go": 6000, "alerte_go": 400}}, "rythme_go_nuit": 50})
    w("config/sorties-monde/cache-dates.json", {"30": {"par_pays": {"US": {"salle": ["2026-12-10"], "numerique": ["2027-01-20"]}, "BR": {"numerique": ["2027-01-12"]},
                                                                    "FR": {"salle": ["2026-12-17"]}}},
                                                "4": {"par_pays": {"US": {"salle": ["2027-03-05"]}}},
                                                # classification française dans le cache des dates ; seule date dans la fenêtre : le disque en France
                                                "50": {"par_pays": {"US": {"physique": ["2026-11-01"]}, "FR": {"physique": ["2027-01-10"]}},
                                                       "certification": {"fr": "TP", "us": None}}})
    w("etat/roles.json", {"23": [["A2", "Le Héros"], ["A9", None]]})
    w("config/home-cinema/chaine-decodage.json", {"formats": {"truehd_atmos": {"tv_relaie": True, "barre_decode": True},
                                                              "dtsx": {"tv_relaie": True, "barre_decode": "a_verifier"}},
                                                  "image": {"fel_traitee": "a_verifier"}})
    dec = D + "ensemble/decisions/"
    w(dec + "1.json", {"action": "ajouter", "genre": "movie", "tmdb": 20, "profil": "second", "quand": ts(20)})
    w(dec + "2.json", {"action": "ajouter", "genre": "movie", "tmdb": 23, "profil": "parent", "quand": ts(21)})
    w(dec + "3.json", {"action": "ajouter", "genre": "movie", "tmdb": 22, "profil": "parent", "quand": ts(21)})
    w(dec + "4.json", {"action": "retirer", "genre": "movie", "tmdb": 22, "profil": "second", "quand": ts(22)})
    w(dec + "5.txt", "pas une décision")
    w(dec + "6.json", {"action": "ajouter", "genre": "movie", "tmdb": 20, "profil": "parent", "quand": ts(21, 21)})   # Parent dit oui : 20 accepté ; 23 reste une proposition
    # « vu » d'avant le journal, note, « Déjà vu » en lot
    w("etat/vus-anciens.json", {"source": "box-x.tar.zst", "profils": {"master": {"films": [{"tmdb": 24, "titre": "Arrivé hier", "quand": "2025-03-19"}],
                                                                                 "episodes": [{"tmdb_serie": 100, "s": 1, "e": 1, "quand": "2025-04-01"}]}}})
    lot = D + "vus-lot/decisions/"
    w(lot + "a.json", {"action": "vu", "profil": "second", "films": [22, 21], "series": [], "saga": None, "quand": ts(20)})
    w(lot + "b.json", {"action": "pas_vu", "profil": "second", "films": [21], "quand": ts(21)})
    w(lot + "c.json", {"action": "vu", "profil": "inconnu", "films": [3], "quand": ts(21)})
    # images de fond locales (Radarr) : une vraie, un logo SVG déguisé en .png
    from PIL import Image
    for i, coul in ((23, (200, 30, 30)), (20, (20, 40, 160))):
        os.makedirs(os.path.join(TMP, "config/radarr/MediaCover/%d" % i), exist_ok=True)
        Image.new("RGB", (1920, 1080), coul).save(os.path.join(TMP, "config/radarr/MediaCover/%d/fanart.jpg" % i))
    w("config/radarr/MediaCover/20/clearlogo.png", "<svg xmlns='http://www.w3.org/2000/svg'></svg>")
    # affiches locales (point 1 du 25/12 soir) : film 23 (avec image de fond) et film 1 (affiche seule) ; logo clair RGBA pour le 23
    Image.new("RGB", (1000, 1500), (90, 60, 30)).save(os.path.join(TMP, "config/radarr/MediaCover/23/poster.jpg"))
    os.makedirs(os.path.join(TMP, "config/radarr/MediaCover/1"), exist_ok=True)
    Image.new("RGB", (1000, 1500), (30, 60, 90)).save(os.path.join(TMP, "config/radarr/MediaCover/1/poster.jpg"))
    lg = Image.new("RGBA", (800, 300), (0, 0, 0, 0))
    lg.paste((240, 240, 235, 255), (100, 100, 700, 200))
    lg.save(os.path.join(TMP, "config/radarr/MediaCover/23/clearlogo.png"))
    # disques : dossiers connus du WD
    w("lib/.corbeille/radarr/Vieux film/f.mkv", "x" * 5000)
    w("lib/movies/A/a.mkv", "x" * 3000)
    os.makedirs(os.path.join(TMP, "trident/Films"), exist_ok=True)
    w("config/sorties-monde/parutions-par-titre.json", {})
    c = sqlite3.connect(os.path.join(TMP, D + "gouts.db"))
    c.executescript("create table fiche (cle text primary key, maj integer, json text); create table ignore (profil text, cle text, quand integer);"
                    "create table resultat (profil text primary key, maj integer, json text);")
    c.execute("insert into fiche values (?,?,?)", ("movie:40", 0, json.dumps({"tmdb": 40, "titre": "Nouveau R9", "realisateurs": ["R9"], "acteurs": [],
                                                                            "cin_monde": "2027-02-01", "pop": 50, "genres": ["Drame"]})))
    c.commit()
    c.close()
    c = sqlite3.connect(os.path.join(TMP, D + "notes.db"))
    c.execute("create table notes (profil text, genre text, tmdb integer, etoiles integer)")
    c.execute("insert into notes values ('parent','movie',24,0)")
    c.execute("insert into notes values ('parent','movie',1,5)")
    c.commit()
    c.close()


def empreinte():
    h = hashlib.sha256()
    base = os.path.join(TMP, "config")
    for r, _, fs in sorted(os.walk(base)):
        for f in sorted(fs):
            with open(os.path.join(r, f), "rb") as x:
                h.update(x.read())
    return h.hexdigest()


construire()
AVANT = empreinte()
import fonctions  # noqa: E402
RC = fonctions.main(["--appliquer"])
SORTIE = os.environ["FONCTIONS_SORTIE"]


def Fc_lire_etat(n):
    with open(os.path.join(os.environ["FONCTIONS_ETAT"], n), encoding="utf-8") as f:
        return json.load(f)


def lire(n):
    with open(os.path.join(SORTIE, n), encoding="utf-8") as f:
        return json.load(f)


class Essais(unittest.TestCase):
    def test_00_sans_erreur_et_pile_intacte(self):
        self.assertEqual(RC, 0, lire("etat.json").get("erreurs"))
        self.assertEqual(empreinte(), AVANT)

    def test_sagas_univers_et_manquant(self):
        idx = lire("sagas.json")
        ids = [s["id"] for s in idx["sagas"]]
        self.assertIn("univers-univ", ids)
        self.assertNotIn("saga-10", ids)            # couverte par l'univers
        s = lire("sagas/univers-univ.json")
        self.assertEqual(s["ordre_histoire"][0], 5)
        self.assertEqual(s["ordre_sortie"][0], 1)
        m = {x["tmdb"]: x for x in s["manquants"]}
        self.assertTrue(m[4]["a_venir"])
        self.assertIn("5 mars 2027", m[4]["phrase"])
        self.assertIn("en_dessous", s["volets"]["2"])
        # Parent a vu Saga 1 : dans l'ordre de l'histoire (5,1,2,3,4), le prochain est Saga 2
        self.assertEqual(s["profils"]["parent"]["prochain"], 2)
        self.assertEqual(s["profils"]["second"]["vus"], 0)

    def test_calendrier(self):
        c = lire("calendrier.json")
        t = c["titres"]["film-30"]
        self.assertEqual(t["etat"]["code"], "demande")
        self.assertEqual(t["prenable"]["date"], "2027-01-12")
        self.assertIn("Brésil", t["prenable"]["phrase"])
        self.assertEqual(t["raisons"].get("second"), "Tu l'as demandé.")
        self.assertIn("parent", t["raisons"])          # Ma liste
        self.assertIn("film-40", c["titres"])           # réalisateur aimé
        self.assertIn("R9", c["titres"]["film-40"]["raisons"]["parent"])
        se = c["titres"]["serie-100"]
        self.assertEqual(se["saisons"]["2"]["fin_saison"]["date"], "2027-01-14")
        types = {e["type"] for e in c["evenements"] if e["cle"] == "serie-100"}
        self.assertEqual(types, {"nouvelle_saison", "fin_saison"})
        noms = [s["id"] for s in c["vues"]["pour_toi_parent"]["sections"]]
        self.assertEqual(noms, sorted(noms, key=["passe", "cette_semaine", "semaine_prochaine", "ce_mois_ci", "plus_tard"].index))

    def test_ics(self):
        with open(os.path.join(SORTIE, "calendrier-pour-toi.ics"), "rb") as f:
            b = f.read()
        self.assertTrue(b.startswith(b"BEGIN:VCALENDAR\r\n") and b.endswith(b"END:VCALENDAR\r\n"))
        self.assertTrue(all(len(l) <= 75 for l in b.split(b"\r\n")))
        t = b.decode()
        self.assertNotIn("Tu l'as demandé", t)
        self.assertNotIn("parent", t.lower())
        self.assertTrue(os.path.exists(os.path.join(SORTIE, "calendrier-pour-toi-second.ics")))

    def test_reprises(self):
        r = lire("reprises.json")["profils"]["parent"]
        s = next(x for x in r if x["cle"] == "serie-100")
        self.assertEqual(s["type"], "reprendre")             # la séance du 23 (E4 à 33 %) est la plus récente
        self.assertEqual(s["episode"], "S01E04")
        self.assertEqual(s["reste_min"], 30)
        f = next(x for x in r if x["cle"] == "film-3")
        self.assertEqual(f["ligne"], "Reste 1 h 10")

    def test_ce_soir_enfants(self):
        c = lire("ce-soir.json")["propositions"]
        tous = [x["tmdb"] for l in c["famille"]["creneaux"].values() for x in l]
        self.assertIn(20, tous)
        for interdit in (21, 22, 1, 2, 3):                   # sans classification ; « 16 » + thriller ; sagas sans genre familial
            self.assertNotIn(interdit, tous)

    def test_ce_soir_a_deux(self):
        c = lire("ce-soir.json")["propositions"]
        duo = c["parent+second"]
        tous = [x["tmdb"] for l in duo["creneaux"].values() for x in l if x["genre"] == "movie"]
        self.assertNotIn(23, tous)                           # vu par Camille
        self.assertNotIn(1, tous)                            # vu par Parent
        self.assertIn("Camille", duo["confiance"])
        seul = [x for l in c["parent"]["creneaux"].values() for x in l]
        self.assertTrue(any(x["tmdb"] == 23 and "Saga 1" in x["raison"] for x in seul))
        self.assertFalse(any(x["tmdb"] == 24 for x in seul))  # « Je n'aime pas »
        self.assertTrue(all(x["raison"].endswith(".") for x in seul))

    def test_pret(self):
        p = lire("pret.json")["titres"]
        self.assertIn("film-23", p)
        self.assertTrue(p["film-23"]["pret"])
        c = lire("ce-soir.json")["propositions"]
        e = [x for x in c["famille"]["creneaux"]["court"] if x["tmdb"] == 20][0]
        self.assertIn("VF", p[e["pret_cle"]]["ligne"])

    def test_sante(self):
        s = lire("sante.json")
        self.assertEqual(s["films"]["total"], 9)
        self.assertEqual(s["episodes"]["total"], 5)
        self.assertEqual(s["episodes"]["vo"]["conformes"], 4)
        self.assertEqual(len(lire("sante-historique.json")["points"]), 1)
        fonctions.main(["--appliquer", "--seulement", "sante"])
        self.assertEqual(len(lire("sante-historique.json")["points"]), 1)     # un point par jour
        self.assertIn("12 jours", s["lignes"][1]["phrase"])

    def test_fiches(self):
        f = lire("fiches/film-23.json")
        self.assertEqual(f["memes_acteurs"][0]["acteur"], "A2")
        self.assertTrue(any(x["tmdb"] == 20 for x in f["meme_realisateur"]["titres"]))
        g = lire("fiches/film-2.json")
        self.assertEqual(g["saga"]["rang"], 3)
        self.assertIn("Film 3 sur 5", g["saga"]["phrase"])

    def test_fiche_qualite_et_roles(self):
        f = lire("fiches/film-23.json")
        self.assertEqual(f["qualite"]["image"], {"palier": 6, "libelle": "4K Dolby Vision"})
        self.assertEqual(f["qualite"]["son"]["palier"], 5)
        ct = f["qualite"]["chez_toi"]
        self.assertTrue(ct.startswith("Chez toi : ") and "Dolby Atmos sans perte transmis tel quel à ta barre" in ct)
        self.assertIn("reste à vérifier à l'écran", ct)        # FEL non vérifiée à l'écran
        for mot in ("FEL", "eARC", "bitstream", "passthrough", "TrueHD"):
            self.assertNotIn(mot, ct)
        self.assertEqual(f["roles"], {"A2": "Le Héros"})
        self.assertEqual(lire("fiches/film-20.json")["roles"], {})

    def test_sante_place_projection(self):
        """verif-20261225 : la phrase de place suit la projection d'espace.json, et n'annonce une alerte que si elle en prévoit une."""
        import fonctions_commun as F
        ch = os.path.join(SORTIE, "espace.json")
        try:
            for alerte, age, attendu, jours in ((None, 0, "sans alerte en vue", None), ("2027-01-10", 0, "vers le", True), (None, 40 * 3600, "Au rythme des", True)):
                with open(ch, "w", encoding="utf-8") as f:
                    json.dump({"maj": int(F.maintenant()) - age, "projection": {"alerte_wd": alerte, "plus_bas": {"date": "2027-01-04", "wd_libre_go": 700}}}, f)
                fonctions.main(["--appliquer", "--seulement", "sante"])
                d = next(x for x in lire("sante.json")["place"]["disques"] if x["id"] == "wd")
                self.assertIn(attendu, d["phrase"])
                self.assertEqual(d["jours_avant_alerte"] is not None, bool(jours))
        finally:
            os.remove(ch)
            fonctions.main(["--appliquer", "--seulement", "sante"])

    def test_sante_part_et_tendance(self):
        s = lire("sante.json")
        for l in s["lignes"]:
            self.assertNotIn("tendance", l)                   # moins de 7 jours de relevés
            self.assertTrue(l["part"] is None or 0 <= l["part"] <= 1)
        self.assertAlmostEqual(next(l for l in s["lignes"] if l["id"] == "place")["part"], 1000 / 6000, places=3)
        h = lire("sante-historique.json")
        vieux = dict(h["points"][0], date="2026-12-15", parts=dict(h["points"][0]["parts"], place=0.1))
        with open(os.path.join(SORTIE, "sante-historique.json"), "w", encoding="utf-8") as f:
            json.dump({"points": [vieux] + h["points"]}, f)
        fonctions.main(["--appliquer", "--seulement", "sante"])
        pl = next(l for l in lire("sante.json")["lignes"] if l["id"] == "place")
        self.assertEqual(pl["tendance"]["sens"], "hausse")
        self.assertEqual(pl["tendance"]["phrase"], "+6,7 points depuis le 15 décembre.")

    def test_trois_autres(self):
        c = lire("ce-soir.json")["propositions"]
        for g in c.values():
            for l in g["creneaux"].values():
                self.assertEqual([x["rang"] for x in l], list(range(1, len(l) + 1)))
                self.assertEqual([x["rang"] for x in l if x["trois_autres"]], [r for r in (4, 5, 6) if r <= len(l)])

    def test_a_voir_ensemble(self):
        e = lire("ensemble.json")
        self.assertEqual(e["groupe"], "parent+second")
        t = {x["tmdb"]: x for x in e["titres"]}
        self.assertEqual(set(t), {20, 23})                   # 22 ajouté puis retiré
        self.assertTrue(t[20]["ni_l_un_ni_l_autre"])
        self.assertIn("Vous ne l'avez vu ni l'un ni l'autre", t[20]["phrase"])
        self.assertEqual(t[20]["propose_par"], {"id": "second", "nom": "Camille"})
        self.assertEqual((t[20]["etat"], t[20]["attend"], t[20]["propose_t"], t[20]["quand"]), ("accepte", None, ts(20), "2026-12-20"))
        self.assertEqual((t[23]["etat"], t[23]["attend"]), ("propose", "second"))   # Parent propose, Camille doit répondre
        self.assertIn("Vous êtes d'accord tous les deux", t[20]["phrase"])
        self.assertIn("En attente de la réponse de Camille", t[23]["phrase"])
        self.assertIsNone(t[23]["ce_soir"])
        self.assertEqual([x["tmdb"] for x in e["titres"]], [20, 23])       # le dernier geste d'abord (comme la page)
        self.assertFalse(t[23]["ni_l_un_ni_l_autre"])
        self.assertEqual([v["nom"] for v in t[23]["vu_par"]], ["Camille"])
        self.assertEqual(t[20]["ce_soir"]["groupe"], "parent+second")
        duo = lire("ce-soir.json")["propositions"]["parent+second"]["creneaux"]
        x = duo[t[20]["ce_soir"]["creneau"]][t[20]["ce_soir"]["rang"] - 1]
        self.assertEqual((x["tmdb"], x["source"]), (20, "ensemble"))
        avant = duo[t[20]["ce_soir"]["creneau"]][:x["rang"] - 1]
        self.assertTrue(all(y["source"] in ("reprendre", "suite") for y in avant))   # seules les reprises en cours passent devant
        self.assertIn("proposé par Camille", x["raison"])

    def test_ensemble_meme_regle_que_la_page(self):
        """etats() de la station = etats() de la page (app/ensemble.py), sur des suites de gestes tirées au hasard autour des délais."""
        import ast, random
        import ensemble
        app = os.environ.get("ENSEMBLE_APP") or os.path.join(os.path.dirname(os.path.dirname(SCRIPTS)), "config/demandes/app/ensemble.py")
        with open(app, encoding="utf-8") as f:
            arbre = ast.parse(f.read())
        garde = [n for n in arbre.body if isinstance(n, ast.FunctionDef) and n.name == "etats"
                 or isinstance(n, ast.Assign) and any(isinstance(c, ast.Tuple) and "REFUS_S" in [x.id for x in c.elts if isinstance(x, ast.Name)] for c in n.targets)]
        self.assertEqual(len(garde), 2)
        ns = {}
        exec(compile(ast.Module(body=garde, type_ignores=[]), app, "exec"), ns)
        self.assertEqual((ns["REFUS_S"], ns["REMETTRE_S"]), (ensemble.REFUS_S, ensemble.REMETTRE_S))
        hasard = random.Random(20261226)
        pas = (1, 30, 300, 599, 600, 601, 3600, 86399, 86400, 86401, 200000)
        for _ in range(3000):
            t, L = 1798000000, []
            for _ in range(hasard.randint(1, 9)):
                t += hasard.choice(pas)
                L.append({"action": hasard.choice(("ajouter", "retirer")), "genre": hasard.choice(("movie", "tv")), "tmdb": hasard.choice((1, 2)),
                          "profil": hasard.choice(("parent", "second", "second", "parent", "enfants")), "quand": t})
            fin = t + hasard.choice((0, 10, 599, 601, 86399, 86401))
            page = ns["etats"](["parent", "second"], [{"action": x["action"], "k": (x["genre"], x["tmdb"]), "profil": x["profil"], "quand": x["quand"]} for x in L], fin)
            station = {k: {c: v for c, v in e.items() if c != "le"} for k, e in ensemble.etats(["parent", "second"], L, fin).items()}
            self.assertEqual(station, page, L)

    def test_ensemble_parcours(self):
        """Proposition, accord, pas ce soir, oui finalement, retrait, Annuler, délais, autres profils et fichiers abîmés, lus par la station."""
        import tempfile as tf
        import donnees, ensemble
        M = int(float(os.environ["FONCTIONS_MAINTENANT"]))
        avant, ensemble.DOSSIER = ensemble.DOSSIER, tf.mkdtemp(prefix="ensemble-", dir=TMP)
        D = donnees.Donnees()
        n = [0]

        def geste(p, a, t, quand, g="movie"):
            n[0] += 1
            w(os.path.relpath(os.path.join(ensemble.DOSSIER, "%03d.json" % n[0]), TMP), {"action": a, "genre": g, "tmdb": t, "profil": p, "quand": quand})

        def etat():
            return {x["tmdb"]: (x["etat"], x["attend"], x["propose_par"]["id"]) for x in ensemble.calculer(D)["titres"]}
        try:
            self.assertEqual(etat(), {})                                           # aucun fichier : liste vide
            geste("parent", "ajouter", 21, M - 5000)
            self.assertEqual(etat(), {21: ("propose", "second", "parent")})       # proposition : Camille doit répondre
            geste("parent", "ajouter", 21, M - 4900)
            self.assertEqual(etat(), {21: ("propose", "second", "parent")})       # double toucher : rien ne change
            geste("second", "ajouter", 21, M - 4800)
            self.assertEqual(etat(), {21: ("accepte", None, "parent")})           # accord
            geste("second", "ajouter", 22, M - 4000)
            self.assertEqual(etat()[22], ("propose", "parent", "second"))         # l'inverse : Parent doit répondre
            geste("parent", "retirer", 22, M - 3900)
            self.assertNotIn(22, etat())                                          # pas ce soir : hors de la liste
            geste("parent", "ajouter", 22, M - 3000)
            self.assertEqual(etat()[22], ("accepte", None, "second"))             # oui finalement (moins d'un jour après)
            geste("second", "ajouter", 24, M - 3 * 86400)
            geste("parent", "retirer", 24, M - 3 * 86400 + 60)
            geste("parent", "ajouter", 24, M - 3 * 86400 + 60 + 86401)
            self.assertEqual(etat()[24], ("propose", "second", "parent"))         # « oui » plus d'un jour après : nouvelle proposition, de Parent
            geste("parent", "retirer", 21, M - 2000)
            self.assertNotIn(21, etat())                                          # retrait d'un titre accepté
            geste("parent", "ajouter", 21, M - 2000 + 600)
            self.assertEqual(etat()[21], ("accepte", None, "parent"))             # Annuler dans les dix minutes : accepté de nouveau
            geste("second", "retirer", 21, M - 1000)
            geste("second", "ajouter", 21, M - 1000 + 601)
            self.assertEqual(etat()[21], ("propose", "parent", "second"))         # après dix minutes : une nouvelle proposition
            geste("parent", "ajouter", 1, M - 500)
            geste("parent", "retirer", 1, M - 400)
            self.assertNotIn(1, etat())                                           # proposition retirée par celui qui propose
            geste("enfants", "ajouter", 2, M - 300)
            geste("inconnu", "ajouter", 2, M - 300)
            self.assertNotIn(2, etat())                                           # ni Enfants ni un profil hors du couple
            geste("parent", "ajouter", 100, M - 200, "tv")
            self.assertEqual(etat()[100], ("propose", "second", "parent"))        # une série aussi
            ref = etat()
            for nom, contenu in (("x1.json", "{abîmé"), ("x2.json", "[1, 2]"), ("x3.json", json.dumps({"action": "ajouter", "genre": "movie", "tmdb": 3, "profil": "parent", "quand": M, "x": "y" * 5000})),
                                 ("x4.json", json.dumps({"action": "ajouter", "genre": "movie", "tmdb": "007", "profil": "parent", "quand": M})),
                                 ("x5.json", json.dumps({"action": "ajouter", "genre": "movie", "tmdb": True, "profil": "parent", "quand": M})),
                                 ("x6.json", json.dumps({"action": "ajouter", "genre": "movie", "tmdb": 3, "profil": "parent", "quand": "hier"})),
                                 ("x7.json", json.dumps({"action": "ajouter", "genre": "movie", "tmdb": 3, "profil": "", "quand": M})),
                                 ("x8.json", json.dumps({"action": "garder", "genre": "movie", "tmdb": 3, "profil": "parent", "quand": M})),
                                 ("x9.json.tmp", json.dumps({"action": "retirer", "genre": "movie", "tmdb": 22, "profil": "parent", "quand": M})),
                                 ("x10.json", json.dumps({"action": "retirer", "genre": "film", "tmdb": 22, "profil": "parent", "quand": M})),
                                 ("x11.json", "\u0000" * 10), ("x12.json", "[" * 3000 + "]" * 3000)):
                w(os.path.relpath(os.path.join(ensemble.DOSSIER, nom), TMP), contenu)
            os.makedirs(os.path.join(ensemble.DOSSIER, "x13.json"))
            self.assertEqual(etat(), ref)                                         # fichiers abîmés, trop gros, d'une autre forme : ignorés
            geste("parent", "ajouter", 22, M - 100, "movie")
            w(os.path.relpath(os.path.join(ensemble.DOSSIER, "999.json"), TMP), json.dumps({"action": "ajouter", "genre": "movie", "tmdb": "23", "profil": "parent", "quand": M - 50}))
            self.assertEqual(etat()[23], ("propose", "second", "parent"))         # tmdb écrit en texte : lu comme la page
            # « Ce soir » de la station : seule la proposition acceptée passe devant
            import ce_soir, reprises, sagas
            S_ = sagas.calculer(D)
            R_ = reprises.calculer(D, S_)
            shutil_rm = __import__("shutil").rmtree
            shutil_rm(ensemble.DOSSIER)
            os.makedirs(ensemble.DOSSIER)
            geste("second", "ajouter", 20, M - 100)
            E1 = ensemble.calculer(D)
            duo = [x for l in ce_soir.calculer(D, S_, R_, E1)[0]["propositions"]["parent+second"]["creneaux"].values() for x in l]
            self.assertFalse(any(x["tmdb"] == 20 and x["source"] == "ensemble" for x in duo), duo)   # proposition sans réponse : pas devant
            self.assertIsNone(E1["titres"][0]["ce_soir"])
            geste("parent", "ajouter", 20, M - 50)
            E2 = ensemble.calculer(D)
            duo = [x for l in ce_soir.calculer(D, S_, R_, E2)[0]["propositions"]["parent+second"]["creneaux"].values() for x in l]
            self.assertTrue(any(x["tmdb"] == 20 and x["source"] == "ensemble" for x in duo))          # acceptée : devant
            self.assertEqual(E2["titres"][0]["ce_soir"]["groupe"], "parent+second")
            for g in ("parent", "famille"):                                                          # les autres groupes ne bougent pas
                self.assertEqual(ce_soir.calculer(D, S_, R_, E1)[0]["propositions"][g], ce_soir.calculer(D, S_, R_, E2)[0]["propositions"][g])
        finally:
            ensemble.DOSSIER = avant

    def test_calendrier_enfants_classification_francaise(self):
        c = lire("calendrier.json")
        t = c["titres"]["film-50"]
        self.assertTrue(t["enfants"])
        self.assertTrue(any(e["cle"] == "film-50" and e["type"] == "physique_fr" and e["phrase"] == "Sortie en disque en France."
                            for e in c["evenements"]))
        self.assertGreaterEqual(c["vues"]["tout_enfants"]["nb"], 1)
        self.assertEqual(c["vues"]["pour_toi_enfants"]["nb"], c["vues"]["tout_enfants"]["nb"])

    def test_images(self):
        import images
        self.assertEqual(images.main(["--appliquer"]), 0)
        x = lire("images.json")
        f = x["titres"]["film-23"]
        self.assertEqual((f["largeur"], f["hauteur"]), (1280, 720))
        self.assertEqual(f["paysage"], "/data/fonctions/images/film-23.webp")
        self.assertTrue(f["couleur_dominante"].startswith("#"))
        self.assertIsNone(x["titres"]["film-20"]["logo"])          # logo SVG : écarté, pas d'erreur
        self.assertIn("film-1", x["sans_image"])
        self.assertTrue(os.path.getsize(os.path.join(SORTIE, "images/film-23.webp")) < 100000)
        m = os.path.getmtime(os.path.join(SORTIE, "images/film-23.webp"))
        images.main(["--appliquer"])                                 # rien à refaire
        self.assertEqual(os.path.getmtime(os.path.join(SORTIE, "images/film-23.webp")), m)

    def test_images_affiches_et_clarte_du_logo(self):
        import images
        self.assertEqual(images.main(["--appliquer"]), 0)
        x = lire("images.json")
        f = x["titres"]["film-23"]
        self.assertEqual(f["affiche"]["petite"], "/data/fonctions/images/film-23-affiche-185.webp")
        self.assertEqual((f["affiche"]["largeur_petite"], f["affiche"]["hauteur_petite"]), (185, 278))
        self.assertEqual((f["affiche"]["largeur_grande"], f["affiche"]["hauteur_grande"]), (342, 513))
        self.assertGreater(f["logo_clair"], 0.85)                        # logo blanc cassé : clair
        self.assertIsNone(x["titres"]["film-20"]["logo_clair"])          # logo SVG écarté : pas de clarté
        a = x["titres"]["film-1"]                                        # affiche seule, pas d'image de fond
        self.assertIsNone(a["paysage"])
        self.assertTrue(a["affiche"]["grande"].endswith("film-1-affiche-342.webp"))
        self.assertIn("film-1", x["sans_image"])
        self.assertNotIn("film-1", x["sans_affiche"])
        self.assertIn("film-2", x["sans_affiche"])
        self.assertEqual(x["mesure"]["affiches"], 2)
        ch = os.path.join(SORTIE, "images/film-1-affiche-342.webp")
        m = os.path.getmtime(ch)
        images.main(["--appliquer"])                                     # rien à refaire
        self.assertEqual(os.path.getmtime(ch), m)
        self.assertEqual(lire("images.json")["titres"]["film-1"]["affiche"], a["affiche"])

    def test_index_mediatheque(self):
        import fiches
        x = lire("fiches/index.json")
        self.assertIn("film-23", x["cles"])                              # ce que lit déjà la page
        t = {c["cle"]: c for c in x["titres"]}
        self.assertEqual(t["film-20"]["sorte"], "animation")
        self.assertEqual(t["serie-100"]["sorte"], "serie")
        self.assertEqual(fiches.sorte("tv", ["Drame"], "en", "anime"), "anime")
        self.assertEqual(fiches.sorte("movie", ["Animation"], "ja"), "anime")
        self.assertEqual(t["film-1"]["vu"], {"parent": True})
        self.assertEqual(t["film-23"]["vu"], {"second": True})
        self.assertTrue(t["film-23"]["dv"])
        self.assertFalse(t["film-2"]["dv"])
        self.assertEqual(t["film-23"]["langues"], ["eng", "fre"])
        self.assertEqual((t["film-23"]["sous_titres"], t["film-3"]["sous_titres"]), (["fre"], []))
        s = t["serie-100"]
        self.assertEqual(s["entame"], {"parent": 2})                     # S1E1 (sauvegarde de la box) et S1E3 (journal)
        self.assertEqual(s["sous_titres"], ["fre"])                      # 4 épisodes sur 5
        self.assertEqual(t["film-24"]["ajoute"], ts(24, 9))              # vraie arrivée
        self.assertNotIn("installation", t["film-24"])
        self.assertIsNone(t["film-22"]["ajoute"])                        # avant la mise en service
        self.assertTrue(t["film-22"]["installation"])
        self.assertTrue(isinstance(x["mise_en_service"], int))
        self.assertEqual(Fc_lire_etat("arrivees.json").get("film-24"), ts(24, 9))   # registre gardé d'un passage à l'autre

    def test_fiche_serie_saisons(self):
        f = lire("fiches/serie-100.json")
        sa = f["saisons"][0]
        self.assertEqual((sa["s"], sa["presents"]), (1, 5))
        self.assertEqual(sa["vus"], {"parent": [1, 3]})                  # par profil, numéros d'épisode
        self.assertEqual([e["titre"] for e in sa["episodes"][:3]], ["Pilote", None, "Le troisième"])   # titres de Bazarr (lecture seule)
        self.assertEqual((sa["st_fr"], sa["sous_titres"]), (4, []))
        self.assertEqual(sa["langues"], ["eng"])
        self.assertEqual(f["langues_phrases"]["sous_titres"], "Sous-titres français sur 4 épisodes sur 5.")
        self.assertEqual(f["langues_phrases"]["langues"], "En anglais sur tous les épisodes.")
        self.assertNotIn("saisons", lire("fiches/film-23.json"))

    def test_demandes(self):
        d = lire("demandes.json")
        t = d["titres"]["film-30"]
        self.assertEqual(t["demande_par"], [{"profil": "second", "nom": "Camille", "quand": ts(20)}])
        self.assertEqual((t["demande_le"], t["source"]), (ts(20), "registre"))
        self.assertEqual(t["phrase"], "Demandé par Camille le 20 décembre.")
        self.assertEqual(t["prenable"]["date"], "2027-01-12")
        self.assertEqual(d["codes"]["bloque"]["etape_mots"], "en cours d'arrivée")
        self.assertEqual(d["codes"]["disponible"]["etape_maquette"], 3)
        self.assertEqual([g["id"] for g in d["blocages"]["bloque"]["gestes"]], ["attendre", "annuler"])
        self.assertTrue(all(g["route"] in (None, "POST /w/action") for b in d["blocages"].values() for g in b["gestes"]))
        self.assertEqual({g["id"] for g in d["gestes_sans_route"]} >= {"prendre_en_attendant", "qualite_moindre"}, True)
        txt = json.dumps({k: d[k] for k in ("codes", "blocages", "gestes_sans_route")}, ensure_ascii=False).lower()
        for mot in ("radarr", "sonarr", "bazarr", "alldebrid", "débrideur", "indexeur", "decypharr"):
            self.assertNotIn(mot, txt)

    def test_espace(self):
        import espace
        espace.fichiers_pile = lambda: [("trident", "films", 40 * 10 ** 9, "2026-12-01", False), ("trident", "films", 0, "2026-12-01", True),
                                        ("wd", "series", 10 ** 9, "2026-12-01", False)]
        e = espace.calculer()
        self.assertEqual(len(e["projection"]["points"]), 91)
        self.assertEqual(len(e["scenarios"]), 3)
        self.assertEqual(e["mediatheque"]["liens_vers_le_debrideur"], {"films": 1})
        self.assertEqual(e["repartition"]["trident"][0]["id"], "films")
        self.assertTrue(e["phrases"]["resume"] and e["phrases"]["wd"] and e["phrases"]["trident"])
        self.assertTrue(any(x["id"] == "corbeille_films" for x in e["repartition"]["wd"]))
        # 25/12 soir : libellés affichables, commentaires internes, corbeille en place
        self.assertEqual((e["disques"]["wd"]["nom"], e["disques"]["trident"]["nom"]), ("disque principal", "grand disque"))
        for x in e["scenarios"]:
            self.assertNotIn("comment", x)
            self.assertTrue(x["_interne"]["comment"])
            self.assertTrue(x["phrase"])
        cb = next(x for x in e["scenarios"] if x["id"] == "corbeille_14_jours")
        self.assertIn("en place depuis le 25/12", cb["titre"])
        self.assertEqual(cb["en_place_depuis"], int(datetime.datetime(2026, 12, 25).timestamp()))
        aff = json.dumps([list(e["phrases"].values()), [x["phrase"] for x in e["scenarios"]], [x["titre"] for x in e["scenarios"]],
                          [r["libelle"] for r in e["repartition"]["wd"] + e["repartition"]["trident"]]], ensure_ascii=False).lower()
        for mot in ("trident", "radarr", "sonarr", "débrideur", "alldebrid", "decypharr", " wd"):
            self.assertNotIn(mot, aff)
        self.assertEqual(e["mediatheque"]["liens_de_lecture"], {"films": 1})
        self.assertEqual(empreinte(), AVANT)                          # lecture seule

    def test_vus_sources_et_lot(self):
        import fonctions_commun as Fc
        v = Fc.Vus()
        self.assertTrue(v.vu("parent", "movie", 24))                 # sauvegarde de la box (propriétaire : Parent)
        self.assertEqual(v.etat("parent", "tv:100:1:1"), "vu")
        self.assertTrue(v.vu("second", "movie", 22))                 # « Déjà vu » en lot
        self.assertFalse(v.vu("second", "movie", 21))                # puis « pas vu »
        self.assertNotIn("inconnu", v.par)
        x = lire("vus.json")
        self.assertEqual(x["sources"]["sauvegarde_box_films"], 1)
        self.assertEqual(x["profils"]["second"]["films_vus"], 2)     # 23 (marque de la page) + 22 (lot)

    def test_simulation_n_ecrit_rien(self):
        m = os.path.getmtime(os.path.join(SORTIE, "sagas.json"))
        self.assertEqual(fonctions.main(["--simuler"]), 0)
        self.assertEqual(os.path.getmtime(os.path.join(SORTIE, "sagas.json")), m)

    def test_nouveau_arrivees_reelles(self):
        n = lire("nouveau.json")
        self.assertEqual(n["mise_en_service"], int(datetime.datetime(2026, 12, 14).timestamp()))   # lendemain de la vague du 13/12
        t = {(x["cle"], x["quoi"]): x for j in n["sept_jours"]["jours"] for x in j["titres"]}
        self.assertIn("4K Dolby Vision", t[("film-24", "film")]["phrase"])                          # vraie arrivée
        self.assertEqual(t[("film-2", "montee")]["phrase"], "« Saga 2 » : passé en 4K Dolby Vision et son Atmos ou DTS:X sans perte.")
        self.assertEqual(t[("serie-100", "saison")]["phrase"], "« Série » : saison 1 arrivée (3 épisodes).")
        self.assertIn("version française ajoutée", t[("serie-100", "montee")]["phrase"])
        self.assertEqual(t[("film-20", "montee")]["phrase"], "« Dessin animé » : sous-titres français ajoutés.")
        cles = {x[0] for x in t}
        self.assertNotIn("film-3", cles)          # même qualité : pas une montée
        self.assertNotIn("film-23", cles)         # revenu après disparition : pas une arrivée
        self.assertNotIn("film-22", cles)         # avant la mise en service
        self.assertNotIn("film-21", cles)         # sous-titres anglais
        self.assertEqual(sum(1 for x in t if x[0] == "film-24"), 1)   # sous-titres du lendemain de l'arrivée : déjà dit
        self.assertEqual(n["sept_jours"]["nb_titres"], 5)
        self.assertEqual([j["date"] for j in n["trente_jours"]["jours"]], sorted((j["date"] for j in n["trente_jours"]["jours"]), reverse=True))
        self.assertTrue(all(isinstance(j["date"], int) for j in n["trente_jours"]["jours"]))

    def test_pour_toi(self):
        p = lire("pour-toi.json")["profils"]
        r = p["parent"]["rayons"]
        self.assertEqual(r[0]["titre"], "Parce que tu as aimé « Saga 1 »")
        cles = [x["cle"] for y in r for x in y["titres"]]
        self.assertEqual(len(cles), len(set(cles)))                       # pas de doublon entre rayons
        self.assertNotIn("film-1", cles)                                   # vu
        self.assertNotIn("film-24", cles)                                  # « Je n'aime pas » et vu
        for y in (z for pr in p.values() for z in pr["rayons"]):
            self.assertGreaterEqual(len(y["titres"]), 4)
            self.assertTrue(y["titre"] and y["raison"])
            self.assertTrue(all(x["raison"].endswith(".") for x in y["titres"]))
        self.assertTrue(all("Saga 1" in x["raison"] for x in r[0]["titres"]))
        self.assertNotIn("film-23", [x["cle"] for y in p["second"]["rayons"] for x in y["titres"]])   # vu par Camille
        enf = [x["tmdb"] for y in p["enfants"]["rayons"] for x in y["titres"]]
        for interdit in (21, 22, 1, 2, 3):
            self.assertNotIn(interdit, enf)

    def test_recap_semaine(self):
        r = lire("recap-semaine.json")
        j = r["profils"]["parent"]
        self.assertEqual(j["etat"], "active")
        self.assertEqual(j["semaine"]["debut"], int(datetime.datetime(2026, 12, 19).timestamp()))
        self.assertEqual({(x["cle"], x["episode"]) for x in j["titres_finis"]}, {("film-1", None), ("serie-100", "S01E03")})
        self.assertEqual(j["serie_du_moment"]["tmdb"], 100)
        self.assertGreater(j["temps_vu_min"], 200)
        c = r["profils"]["second"]
        self.assertEqual(c["etat"], "calme")
        self.assertIn("en pause depuis le 24 décembre", c["phrase"])
        self.assertTrue(c["arrive"])
        self.assertTrue(all(isinstance(r["profils"][x]["semaine"]["fin"], int) for x in r["profils"]))

    def test_calendrier_pour_toi_et_compteurs(self):
        c = lire("calendrier.json")
        t = c["titres"]["film-30"]["pour_toi"]
        self.assertEqual(t["second"], "Tu l'as demandé le 20 décembre, attendu en vidéo le 12 janvier 2027.")
        self.assertEqual(t["parent"], "Demandé le 20 décembre, dans ta liste, attendu en vidéo le 12 janvier 2027.")
        self.assertNotIn("enfants", t)
        for v in c["vues"].values():
            self.assertLessEqual(v["nb_cette_semaine"], v["nb_ce_mois"])
        self.assertEqual((c["vues"]["tout"]["nb_cette_semaine"], c["vues"]["tout"]["nb_ce_mois"]), (0, 4))   # 7, 10, 12 et 14 janvier

    def test_images_calendrier(self):
        import images
        images.main(["--appliquer"])
        x = lire("images.json")["calendrier"]
        cal = lire("calendrier.json")["titres"]
        self.assertEqual(x["titres"], len(cal))
        self.assertEqual(x["sans_image"], len(x["sans_image_cles"]))
        self.assertEqual(x["avec_image"] + x["sans_image"], len(cal))

    def test_dates_uniques(self):
        """Point 1 du 25/12 (nuit) : une seule estimation (celle de la veille des dates), dite « date estimée » partout, agenda compris ;
        date annoncée mise en avant = grands marchés ; sans dates.json ou avec un fichier abîmé : calendrier inchangé."""
        import donnees, sagas, calendrier
        utc = datetime.timezone.utc
        ep = lambda a, m, j: int(datetime.datetime(a, m, j, 12, tzinfo=utc).timestamp())
        D = donnees.Donnees()
        self.assertEqual(D.dates_veille, {})                               # pas de dates.json dans la fausse pile
        S = sagas.calculer(D)
        base = calendrier.calculer(D, S)
        ecrit = lire("calendrier.json")
        self.assertEqual(base["evenements"], ecrit["evenements"])
        self.assertFalse(any(e["type"] == "video_estimee" for e in base["evenements"]))
        self.assertFalse(base["titres"]["film-4"]["video"]["estimee"])
        self.assertEqual(base["titres"]["film-30"]["video"]["t"], ep(2027, 1, 12))     # sans la veille : première date mondiale, comme avant
        # fichier abîmé (pas un objet, puis des textes à la place des nombres) : aucune exception, aucune estimation
        ch = os.path.join(TMP, "config/demandes/data/sorties/dates.json")
        try:
            w("config/demandes/data/sorties/dates.json", ["pas", "un", "objet"])
            self.assertEqual(donnees.Donnees().dates_veille, {})
            w("config/demandes/data/sorties/dates.json", {"titres": "texte"})
            self.assertEqual(donnees.Donnees().dates_veille, {})
        finally:
            os.unlink(ch)
            os.rmdir(os.path.dirname(ch))
        D.dates_veille = {"film-4": {"video": {"estimee": True, "t": "2027-04-10", "t_min": None, "t_max": []}, "repousse": "x", "dates": "y"},
                          "film-30": 3, "film-40": {"video": 5, "dates": [1, "a", {"type": "numerique", "t": "x"}], "repousse": {"libelle": 3}}}
        abime = calendrier.calculer(D, S)
        self.assertEqual(abime["evenements"], base["evenements"])
        self.assertEqual({k: v["etat"] for k, v in abime["titres"].items()}, {k: v["etat"] for k, v in base["titres"].items()})
        # la veille estime « Saga 4 » (aucune date de vidéo) et marque la date brésilienne de « Demandé » comme pays mineur
        D.dates_veille = {
            "film-4": {"video": {"estimee": True, "t": ep(2027, 4, 10), "t_min": ep(2027, 3, 25), "t_max": ep(2027, 5, 10), "confiance": "estimee",
                                 "explication": "Aucune date annoncée. Estimation : 36 jours après la sortie en salle."},
                       "repousse": {"sens": "repousse", "libelle": "Repoussé au 5 mars", "detail": "Sortie en salle repoussée au 5 mars (au lieu du 26 février)",
                                    "avant": ep(2027, 2, 26), "apres": ep(2027, 3, 5), "jours": 7, "t_constat": ts(24)}},
            "film-30": {"video": {"estimee": False, "t": ep(2027, 1, 12), "confiance": "une_source", "pays_mineur": True},
                        "dates": [{"type": "numerique", "zone": "monde", "pays": "BR", "pays_nom": "Brésil", "t": ep(2027, 1, 12), "pays_mineur": True},
                                  {"type": "numerique", "zone": "us", "pays": "US", "pays_nom": "États-Unis", "t": ep(2027, 1, 20), "pays_mineur": False}]}}
        c = calendrier.calculer(D, S)
        t = c["titres"]["film-4"]
        self.assertEqual((t["video"]["estimee"], t["video"]["t"], t["video"]["t_min"], t["video"]["t_max"]),
                         (True, ep(2027, 4, 10), ep(2027, 3, 25), ep(2027, 5, 10)))
        self.assertIsNone(t["prenable"])                                    # une date estimée n'est jamais « prenable »
        self.assertIn("(date estimée, entre le 25 mars 2027 et le 10 mai 2027)", t["etat"]["detail"])
        self.assertIn("repoussée au 5 mars", t["etat"]["detail"])
        self.assertEqual(t["repousse"]["libelle"], "Repoussé au 5 mars")
        self.assertTrue(all(isinstance(t["repousse"][k], int) for k in ("avant", "apres", "jours", "t_constat")))
        self.assertTrue(t["pour_toi"]["parent"].endswith("attendu en vidéo vers le 10 avril 2027 (date estimée)."))
        ev = [e for e in c["evenements"] if e["type"] == "video_estimee"]
        self.assertEqual([(e["cle"], e["date"], e["libelle"], e["prenable"], e["estime"], e["t"]) for e in ev],
                         [("film-4", "2027-04-10", "En vidéo · date estimée", False, True, ep(2027, 4, 10))])
        # grands marchés : la date mise en avant est celle des États-Unis, le Brésil reste dans le détail
        t = c["titres"]["film-30"]
        self.assertEqual((t["video"]["zone"], t["video"]["t"], t["video"]["ailleurs"]["t"]), ("us", ep(2027, 1, 20), ep(2027, 1, 12)))
        self.assertIn("le 20 janvier 2027", t["etat"]["detail"])
        self.assertIn("dans un premier pays (Brésil) le 12 janvier 2027", t["etat"]["detail"])
        self.assertEqual(t["pour_toi"]["second"], "Tu l'as demandé le 20 décembre, attendu en vidéo le 20 janvier 2027.")
        self.assertTrue(next(x for x in t["dates"] if x["type"] == "numerique_monde")["pays_mineur"])
        self.assertEqual((t["prenable"]["date"], t["prenable"]["pays_mineur"]), ("2027-01-12", True))
        self.assertEqual({(e["type"], e["date"]) for e in c["evenements"] if e["cle"] == "film-30" and e["type"].startswith("numerique")},
                         {("numerique_us", "2027-01-20")})
        # même jour dans un grand marché : on nomme le grand marché, aucun pays mineur mis en avant
        D.dates_veille["film-30"]["dates"][1]["t"] = ep(2027, 1, 12)
        D.cache_dates[30]["par_pays"]["US"]["numerique"] = ["2027-01-12"]
        t = calendrier.calculer(D, S)["titres"]["film-30"]
        self.assertIn("États-Unis", t["prenable"]["phrase"])
        self.assertNotIn("Brésil", json.dumps(t, ensure_ascii=False))
        # une « vidéo » plus de 30 jours avant la salle (autre édition) n'est pas mise en avant : même garde que la veille
        m = calendrier.marches(D, "film-4", {"salle_monde": {"date": "2027-03-05", "pays_nom": "États-Unis"}, "numerique_us": "2026-12-01",
                                             "numerique_monde": {"date": "2026-12-01", "pays_nom": "États-Unis"}})
        self.assertEqual((m["avant"], m["mineur"]), (None, None))
        # agenda du téléphone : une date estimée n'est jamais présentée comme certaine (titre marqué, fourchette dans la description)
        ag = calendrier.ics(c, "parent").replace("\r\n ", "")
        blocs = [b for b in ag.split("BEGIN:VEVENT")[1:] if "DTSTART;VALUE=DATE:20270410" in b]
        self.assertEqual(len(blocs), 1)
        self.assertIn("SUMMARY:Saga 4 : En vidéo · date estimée", blocs[0])
        self.assertIn("Date estimée\\, entre le 25 mars 2027 et le 10 mai 2027", blocs[0])
        for b in ag.split("BEGIN:VEVENT")[1:]:
            if "Saga 4" in b and "En vidéo" in b:
                self.assertIn("date estimée", b.split("SUMMARY:")[1].split("\r\n")[0])

    def test_affiches_locales_partout(self):
        """Point 2 du 25/12 (nuit) : chaque carte des fichiers de la page garde son `affiche` (même type), avec `affiche_distante` et
        `affiche_locale{petite, grande}` quand l'affiche locale existe ; un seul préfixe ; `affiche` ne bascule que route en service."""
        import re, images, fonctions_commun as F
        self.assertEqual(images.main(["--appliquer"]), 0)                  # affiches locales : film-23 et film-1
        self.assertEqual(fonctions.main(["--appliquer", "--seulement", "sagas,calendrier,reprises,ensemble,ce-soir,nouveau,pour-toi,recap"]), 0)
        nom = re.compile(r"^/data/fonctions/images/[a-z]+-\d+(-logo|-affiche-(185|342))?\.webp$")
        vus = {"cartes": 0, "locales": 0}

        def cartes(o):
            if isinstance(o, dict):
                if "affiche" in o:
                    yield o
                for v in o.values():
                    yield from cartes(v)
            elif isinstance(o, list):
                for v in o:
                    yield from cartes(v)
        fichiers = ["sagas.json", "sagas/univers-univ.json", "calendrier.json", "reprises.json", "ensemble.json", "ce-soir.json", "nouveau.json",
                    "pour-toi.json", "recap-semaine.json"]
        for f in fichiers:
            d = lire(f)
            n = 0
            for c in cartes(d):
                n += 1
                self.assertIn("affiche_distante", c, f)
                self.assertIn("affiche_locale", c, f)
                self.assertTrue(c["affiche"] is None or isinstance(c["affiche"], str), f)       # jamais changé de type
                self.assertEqual(c["affiche"], c["affiche_distante"], f)                         # route pas en service : `affiche` inchangée
                if c["affiche_locale"]:
                    vus["locales"] += 1
                    self.assertEqual(set(c["affiche_locale"]), {"petite", "grande"})
                    self.assertTrue(nom.match(c["affiche_locale"]["petite"]) and nom.match(c["affiche_locale"]["grande"]), c["affiche_locale"])
                    self.assertRegex(c["affiche_locale"]["grande"], r"/film-(1|23)-affiche-342\.webp$")
            self.assertGreater(n, 0, f)
            self.assertIn("affiche_distante", d["forme"], f) if "forme" in d else None
            vus["cartes"] += n
        self.assertGreater(vus["locales"], 3)
        s = lire("sagas/univers-univ.json")
        self.assertEqual(s["volets"]["1"]["affiche_locale"]["petite"], "/data/fonctions/images/film-1-affiche-185.webp")
        self.assertIsNone(s["volets"]["2"]["affiche_locale"])                                    # pas d'affiche locale : repli
        self.assertTrue(s["volets"]["2"]["affiche_distante"].startswith("https://"))
        idx = next(x for x in lire("sagas.json")["sagas"] if x["id"] == "univers-univ")
        self.assertEqual(idx["affiche_tmdb"], 1)
        self.assertTrue(idx["affiche_locale"]["grande"].endswith("/film-1-affiche-342.webp"))
        # les fiches et leur index ne passent pas par là (l'index porte déjà l'affiche locale)
        self.assertNotIn("affiche_distante", json.dumps(lire("fiches/film-1.json")))
        # route en service : `affiche` pointe sur la grande affiche locale, l'ancienne valeur reste en repli
        c = {"cle": "film-1", "affiche": "https://x/a.jpg", "autres": [{"genre": "tv", "tmdb": 100, "affiche": None}, {"tmdb": 2, "affiche": "https://x/b.jpg"}]}
        self.assertEqual(F.poser_affiches(c, {"film-1", "serie-100"}, en_service=True), 3)
        self.assertEqual((c["affiche"], c["affiche_distante"]), ("/data/fonctions/images/film-1-affiche-342.webp", "https://x/a.jpg"))
        self.assertEqual((c["autres"][0]["affiche"], c["autres"][0]["affiche_distante"]), ("/data/fonctions/images/serie-100-affiche-342.webp", None))
        self.assertEqual((c["autres"][1]["affiche"], c["autres"][1]["affiche_locale"]), ("https://x/b.jpg", None))
        self.assertEqual(F.poser_affiches(c, {"film-1"}, en_service=True), 0)                    # déjà posé : rien n'est refait
        # un seul préfixe à changer : F.URL_IMAGES (images.json suit au passage suivant, sans refaire une image)
        ch = os.path.join(SORTIE, "images/film-1-affiche-342.webp")
        m = os.path.getmtime(ch)
        try:
            F.URL_IMAGES = "/w/images/"
            images.main(["--appliquer"])
            x = lire("images.json")["titres"]
            self.assertEqual((x["film-23"]["paysage"], x["film-23"]["logo"], x["film-1"]["affiche"]["petite"]),
                             ("/w/images/film-23.webp", "/w/images/film-23-logo.webp", "/w/images/film-1-affiche-185.webp"))
            c = {"cle": "film-1", "affiche": None}
            F.poser_affiches(c, F.affiches_locales())
            self.assertEqual(c["affiche_locale"]["grande"], "/w/images/film-1-affiche-342.webp")
        finally:
            F.URL_IMAGES = "/data/fonctions/images/"
            images.main(["--appliquer"])
        self.assertEqual(os.path.getmtime(ch), m)
        self.assertEqual(lire("images.json")["titres"]["film-23"]["paysage"], "/data/fonctions/images/film-23.webp")

    def test_suites_annoncees(self):
        """Point 3 du 25/12 (nuit) : prochain film annoncé de chaque saga (date annoncée ou estimée, en nombre) ; rayon « Annoncés pour toi »
        seulement avec au moins 4 titres liés à ce que le profil a vu ou noté ; sans la veille des dates : rien."""
        import donnees, sagas, pour_toi
        ep = lambda a, m, j: int(datetime.datetime(a, m, j, 12, tzinfo=datetime.timezone.utc).timestamp())
        rayon = lambda P, pid: next((r for r in P["profils"][pid]["rayons"] if r["id"] == "annonces-pour-toi"), None)
        D = donnees.Donnees()
        self.assertEqual(D.a_venir_connu, [])                              # pas de dates.json dans la fausse pile
        u = next(s for s in lire("sagas.json")["sagas"] if s["id"] == "univers-univ")
        self.assertIsNone(u["annonce"])
        self.assertEqual(lire("sagas/univers-univ.json")["annonces"], [])
        self.assertIsNone(rayon(lire("pour-toi.json"), "parent"))
        suite = lambda t, titre, an, **k: dict({"sorte": "suite", "cle": "film-%d" % t, "genre": "movie", "tmdb": t, "titre": titre, "annee": an,
                                                "saga": "Univers Test", "t": None, "deja_en_video": False, "dans_radarr": False}, **k)
        D.a_venir_connu = [suite(7, "Saga 7", None), suite(6, "Saga 6", 2028), suite(4, "Saga 4", 2027, saga="Saga Test Collection", dans_radarr=True),
                           suite(8, "Déjà en vidéo", 2026, deja_en_video=True), suite(3, "Saga 3", 2008),            # sortie, ou chez toi : écartées
                           {"sorte": "saison", "cle": "serie-100", "genre": "tv", "tmdb": 100, "titre": "Série", "saison": 3, "t": ep(2027, 6, 1)},
                           "texte", {"sorte": "suite", "tmdb": "x", "titre": "abîmé"}, {"sorte": "saison", "tmdb": 100, "titre": 5}, None]
        D.dates_veille = {"film-4": {"video": {"estimee": True, "t": ep(2027, 4, 10), "t_min": ep(2027, 3, 25), "t_max": ep(2027, 5, 10)},
                                     "dates": [{"type": "salle", "zone": "us", "pays_nom": "États-Unis", "t": ep(2027, 3, 5)}, "abîmé"]}}
        S = sagas.calculer(D)
        u = next(s for s in S["sagas"] if s["id"] == "univers-univ")
        self.assertEqual([a["tmdb"] for a in u["annonces"]], [4, 6, 7])       # la plus proche d'abord, les sans date ensuite
        a = u["annonce"]
        self.assertEqual(a["phrase"], "Prochain film annoncé : « Saga 4 », en salle le 5 mars 2027 (États-Unis), en vidéo vers le 10 avril 2027 (date estimée).")
        self.assertEqual((a["t"], a["estimee"], a["salle"]["t"], a["video"]["t"], a["video"]["estimee"], a["dans_radarr"]),
                         (ep(2027, 3, 5), False, ep(2027, 3, 5), ep(2027, 4, 10), True, True))
        self.assertTrue(all(isinstance(a["video"][k], int) for k in ("t", "t_min", "t_max")))
        self.assertEqual(u["annonces"][1]["phrase"], "Prochain film annoncé : « Saga 6 », pour 2028, sans date précise.")
        self.assertEqual((u["annonces"][2]["t"], u["annonces"][2]["video"], u["annonces"][2]["salle"]), (None, None, None))
        self.assertEqual((S["nb_annonces"], S["annonces_sans_saga"]), (3, []))
        # « Annoncés pour toi » : Parent a vu un film de la saga et commencé la série -> 4 titres liés, rayon posé en dernier
        P = pour_toi.calculer(D, S, None)
        r = rayon(P, "parent")
        self.assertIs(P["profils"]["parent"]["rayons"][-1], r)
        self.assertEqual([x["cle"] for x in r["titres"]], ["film-4", "serie-100", "film-6", "film-7"])
        self.assertTrue(r["a_venir"] and all(x["a_venir"] and x["raison"].endswith(".") and x["quand"].endswith(".") for x in r["titres"]))
        self.assertEqual(r["titres"][0]["raison"], "La suite de « Univers Test » : tu en as vu 1 sur 5.")
        self.assertEqual((r["titres"][0]["saga"], r["titres"][0]["t"], r["titres"][1]["saison"], r["titres"][1]["t"]),
                         ("univers-univ", ep(2027, 3, 5), 3, ep(2027, 6, 1)))
        self.assertEqual(r["titres"][1]["quand"], "Saison 3 le 1er juin 2027.")
        self.assertEqual(P["annonces_liees"]["parent"], 4)
        autres = [x for y in P["profils"]["parent"]["rayons"][:-1] for x in y["titres"]]
        self.assertFalse(any(x.get("a_venir") for x in autres))               # les autres rayons restent « chez toi »
        # Camille n'a rien vu de la saga ni de la série, les enfants n'ont aucun titre adapté : pas de rayon
        self.assertIsNone(rayon(P, "second"))
        self.assertIsNone(rayon(P, "enfants"))
        self.assertEqual(P["annonces_liees"]["enfants"], 0)
        # trois titres liés seulement : pas de rayon
        D.a_venir_connu = D.a_venir_connu[1:]
        P = pour_toi.calculer(D, sagas.calculer(D), None)
        self.assertIsNone(rayon(P, "parent"))
        self.assertEqual(P["annonces_liees"]["parent"], 3)

    def test_zz_retour(self):
        self.assertEqual(fonctions.main(["--retour"]), 0)
        self.assertFalse(os.path.exists(SORTIE))


if __name__ == "__main__":
    r = unittest.main(exit=False, verbosity=1).result
    subprocess.run(["rm", "-rf", TMP])
    sys.exit(0 if r.wasSuccessful() else 1)
