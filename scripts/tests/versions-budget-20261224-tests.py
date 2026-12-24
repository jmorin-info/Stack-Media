#!/usr/bin/env python3
"""pwa-suite-20261224 (revue de la semaine, constat 1) : essais HORS LIGNE du coût des recherches de versions lancées par la page.
Faux Radarr / Sonarr / Prowlarr en mémoire, état du budget dans un dossier temporaire : AUCUNE recherche réelle d'indexeur.
Cas : animé (saison -> Prowlarr, 4 requêtes), saison longue, saison classique courte (Sonarr), épisode d'animé (coût par titre),
budget presque atteint (recherche étalée, message clair, journal), budget revenu (relance seule), état illisible, plafond en coût.
Usage : python3 -I versions-budget-20261224-tests.py [DOSSIER_APP]"""
import importlib, json, os, sys, tempfile, threading, time, types

APP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app")
TMP = tempfile.mkdtemp(prefix="versions-budget-")
os.environ["DEMANDES_ETAT"] = os.path.join(TMP, "etat.db")
os.environ["VERSIONS_HOTE_ETAT"] = os.path.join(TMP, "hote-etat.json")
os.makedirs(os.path.join(TMP, "versions"), exist_ok=True)
sys.path.insert(0, os.path.abspath(APP))
versions = importlib.import_module("versions")
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


APPELS = []   # chaque appel « indexeur » (Sonarr /release, Prowlarr) est noté ; rien ne sort de ce processus


class Err(Exception):
    pass


AOT = {"id": 7, "title": "Attack on Titan", "tmdbId": 1429, "seriesType": "anime", "genres": ["Anime"],
       "alternateTitles": [{"title": "Shingeki no Kyojin", "seasonNumber": -1}, {"title": "L'Attaque des Titans", "seasonNumber": -1}]}
BB = {"id": 8, "title": "Breaking Bad", "tmdbId": 1396, "seriesType": "standard", "genres": ["Drama"], "alternateTitles": []}
LONG = {"id": 9, "title": "Feuilleton", "tmdbId": 555, "seriesType": "standard", "genres": ["Drama"], "alternateTitles": []}
FILM = {"id": 3, "title": "Dune", "tmdbId": 438631, "hasFile": False, "genres": ["Science Fiction"], "alternateTitles": []}
EPIS = {7: 25, 8: 7, 9: 60}


def arr(genre, chemin, *a, **k):
    if chemin.startswith("episode?seriesId="):
        sid = int(chemin.split("=")[1])
        return [{"id": sid * 1000 + i, "seasonNumber": 1, "episodeNumber": i, "episodeFileId": 0} for i in range(1, EPIS[sid] + 1)]
    if chemin.startswith("episodefile"):
        return []
    if chemin.startswith("release"):
        APPELS.append(("arr", genre, chemin))
        return []
    return []


dispo = types.SimpleNamespace(
    titres_arr=lambda g: [FILM] if g == "movie" else [AOT, BB, LONG],
    meta=lambda g, t: {"titre": "x", "annee": 2013, "langue": "ja", "genres": []},
    requetes=lambda m, g: ["Titre S01", "Autre S01"],
    prowlarr_chercher=lambda q, idx, cats: APPELS.append(("prowlarr", idx, q)) or [],
    correspond=lambda *a: (False, None), ad_prets=lambda h: [], Erreur=Err)
versions.init({"log": lambda m: None, "arr": arr, "dispo": dispo, "Erreur": Err, "journaliser": None})
versions.arr_long = lambda g, chemin, delai=150: arr(g, chemin)
versions.D = lambda: dispo


def etat_budget(pire, plafond=100, res=0, age=0):
    with open(os.environ["VERSIONS_HOTE_ETAT"], "w") as f:
        json.dump({"maj": int(time.time() - age), "budget_fond_ok": True, "plafond_fond": plafond,
                   "budget_detail": "%d+2/%d req/h (C411 %d, TorrentLeech 1)%s" % (pire, plafond, pire, " ; %d reservees (recherches en cours)" % res if res else "")}, f)


def attendre():
    for _ in range(100):
        if not versions._EN_COURS:
            return
        time.sleep(0.05)


def journal():
    try:
        with open(versions.JOURNAL) as f:
            return [json.loads(l) for l in f]
    except OSError:
        return []


etat_budget(10)
# 1. animé : saison -> Prowlarr (4 requêtes au plus), jamais Sonarr /release de saison
c = versions.cible("tv", 1429, 1)
verifier("animé, saison : voie Prowlarr, coût 4", versions.voie(c) == ("prowlarr", 4))
APPELS.clear()
r = versions.lister("tv", 1429, 1)
attendre()
verifier("animé, saison : aucune recherche Sonarr, 4 requêtes Prowlarr au plus", not [a for a in APPELS if a[0] == "arr"] and len([a for a in APPELS if a[0] == "prowlarr"]) <= 4)
j = journal()
verifier("journal : qui, quoi, combien", j and j[-1]["action"] == "recherche" and j[-1]["cout"] == 4 and j[-1]["source"] == "prowlarr" and j[-1]["qui"])

# 2. épisode d'animé : Sonarr, coût par titre (3 titres -> 2 + 4 x 3 = 14)
c = versions.cible("tv", 1429, 1, 3)
verifier("animé, épisode : Sonarr, coût 14 (3 titres)", versions.voie(c) == ("sonarr", 14))

# 3. série longue (60 épisodes dans la saison) : Prowlarr ; série classique courte : Sonarr 2 + 2 x titres
verifier("saison longue : voie Prowlarr", versions.voie(versions.cible("tv", 555, 1)) == ("prowlarr", 4))
verifier("saison classique courte : Sonarr, coût 4", versions.voie(versions.cible("tv", 1396, 1)) == ("sonarr", 4))
verifier("film : Radarr, coût 4", versions.voie(versions.cible("movie", 438631)) == ("radarr", 4))

# 4. budget presque atteint (98/100) : l'épisode d'animé (14) est étalé, message clair, rien d'appelé
etat_budget(98)
APPELS.clear()
r = versions.lister("tv", 1429, 1, 3)
verifier("budget presque atteint : recherche étalée, aucun appel", r["etat"] == "limite" and r["etalee"] and "étalée" in r["message"] and not APPELS)
verifier("journal : recherche étalée notée", journal()[-1]["action"] == "recherche-etalee" and journal()[-1]["cout"] == 14)
r2 = versions.lister("tv", 1429, 1, 3)
verifier("redemander pendant l'attente : toujours étalée, pas de doublon", r2["etalee"] and len(versions._DIFFERE) == 1 and not APPELS)
# réservations en cours (recherches Sonarr d'autres tâches) comptées aussi
etat_budget(60, res=30)
verifier("réservations comptées : 60 + 30 + 14 > 100", versions.budget(14)[0] is False)
# 5. budget revenu : l'étaleur relance seul
etat_budget(20)
ok, det = versions.budget(14)
verifier("budget revenu : la recherche passe", ok)
cle, x = next(iter(versions._DIFFERE.items()))
versions._DIFFERE.pop(cle)
versions.lancer(cle, x["c"], x["cout"], x["qui"], det, differee=True)
attendre()
verifier("relance : Sonarr appelé pour l'épisode seulement", [a for a in APPELS if a[0] == "arr" and "episodeId" in a[2]] and journal()[-1]["differee"] is True)

# 6. état du budget illisible ou périmé : seule une recherche classique passe
etat_budget(0, age=3600)
verifier("état périmé : 16 requêtes au plus (recherche classique), pas au-delà", versions.budget(4)[0] and versions.budget(16)[0] and not versions.budget(17)[0])
os.remove(os.environ["VERSIONS_HOTE_ETAT"])
verifier("état absent : même règle", versions.budget(4)[0] and not versions.budget(40)[0])

# 7. plafond de la page en COÛT (60 requêtes / h) : 15 recherches de 4 = plein
versions._RECH[:] = [(time.time(), 4)] * 11
verifier("plafond en coût : 44 + 14 passe, 44 + 20 non", versions.plafond_ok(14) and not versions.plafond_ok(20))
versions._RECH[:] = [time.time()] * 3
verifier("anciennes entrées (horodatage seul) toujours lues", versions.plafond_ok(4))

print("versions-budget : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
