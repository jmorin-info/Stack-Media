#!/usr/bin/env python3
"""pwa-suite-20261224 : essais HORS LIGNE des dates mondiales (monde.py, dispo.doit_chercher) et de « Vient de sortir ».
Cas précis : film attendu sorti aux États-Unis le 25/12, en France le 27/01. Avant : recherche seulement à partir du 13/03 (27/01 + 45 j).
Maintenant : dès la date « peut_exister » de la station ; sans elle, dès la 1re sortie numérique/physique mondiale ; à défaut 25/12 + 45 j.
Aucune donnée réelle lue ni écrite (dossiers temporaires).
Usage : python3 -I pwa-monde-20261224-tests.py [DOSSIER_APP]"""
import datetime, importlib, json, os, sys, tempfile
APP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app")
TMP = tempfile.mkdtemp(prefix="pwa-monde-")
os.environ["SORTIES_DONNEES"] = TMP
os.environ["VERSIONS_REELLES"] = os.path.join(TMP, "absent.json")
sys.path.insert(0, os.path.abspath(APP))
M = importlib.import_module("monde")
D = importlib.import_module("dispo")
OK = KO = 0
J = datetime.date


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def ecrire(films, nouv=None):
    json.dump({"genere": "x", "films": films, "series": []}, open(os.path.join(TMP, "monde.json"), "w"))
    if nouv is not None:
        json.dump({"genere": "x", "elements": nouv}, open(os.path.join(TMP, "nouveautes.json"), "w"))
    t = os.path.getmtime(os.path.join(TMP, "monde.json")) + len(films) + (OK + KO)   # mtime différent à chaque écriture
    os.utime(os.path.join(TMP, "monde.json"), (t, t))


m = {"tmdb": 900001, "titre": "Film attendu", "cin_fr": "2027-01-27", "cin_monde": "2026-12-25", "statut_tmdb": "Released"}
US = {"date": "2026-12-25", "pays": "US", "pays_nom": "États-Unis"}
FR = {"salle": "2027-01-27", "numerique": None, "physique": None, "tv": None}
def le(j):
    D.aujourdhui = lambda: j
    return D.doit_chercher("movie", m)

verifier("sans monde.json : rien n'est lu", M.film(900001) is None and M.phrase(900001) == "" and M.nouveautes() == [])
ecrire([{"tmdb": 900001, "titre": "Film attendu", "salle": US, "fr": FR, "peut_exister": {"date": "2026-12-29", "pays": "US", "pays_nom": "États-Unis", "type": "numerique"}}])
verifier("peut_exister : pas avant le 29/12", not le(J(2026, 12, 28)))
verifier("peut_exister : cherché dès le 29/12 (avant : 13/03)", le(J(2026, 12, 29)))
verifier("phrase : « Sorti le 25/12 aux États-Unis · en France le 27/01/2027 »", M.phrase(900001, J(2026, 12, 30)) == "Sorti le 25/12 aux États-Unis · en France le 27/01/2027")
verifier("phrase au futur : « Sort le … »", M.phrase(900001, J(2026, 12, 20)).startswith("Sort le 25/12"))
ecrire([{"tmdb": 900001, "salle": US, "numerique": {"date": "2027-01-10", "pays": "US", "pays_nom": "États-Unis"}, "fr": FR}])
verifier("sans peut_exister : 1re sortie numérique mondiale (10/01)", not le(J(2027, 1, 9)) and le(J(2027, 1, 10)))
ecrire([{"tmdb": 900001, "salle": US, "fr": FR}])
verifier("sans numérique : salle MONDIALE + 45 j (08/02, pas 13/03)", not le(J(2027, 2, 7)) and le(J(2027, 2, 8)))
ecrire([])
verifier("film absent de monde.json : première salle mondiale + 45 j aussi", not le(J(2027, 2, 7)) and le(J(2027, 2, 8)))
ecrire([{"tmdb": 5, "salle": {"date": "2026-12-01", "pays": "FR", "pays_nom": "France"}, "fr": {"salle": "2026-12-01"}},
        {"tmdb": 6, "salle": {"date": "2026-12-01", "pays": "JP", "pays_nom": "Japon"}, "fr": {"salle": "2026-12-01"}},
        {"tmdb": 7, "salle": {"date": "2026-12-01", "pays": "DE", "pays_nom": "Allemagne"}, "fr": {}}])
verifier("France d'abord : une seule date", M.phrase(5, J(2026, 12, 24)) == "Sorti le 01/12 en France")
verifier("même jour en France", M.phrase(6, J(2026, 12, 24)) == "Sorti le 01/12 au Japon · le même jour en France")
verifier("France inconnue", M.phrase(7, J(2026, 12, 24)) == "Sorti le 01/12 en Allemagne · en France : date inconnue")
ecrire([], [{"cle": "a", "genre": "movie", "tmdb": 1, "titre": "Goûts", "pourquoi": ["gouts"], "quand": "2026-12-24T10:00"},
            {"cle": "b", "genre": "movie", "tmdb": 2, "titre": "Attendu", "pourquoi": ["attendu"], "quand": "2026-12-20T10:00", "ou": "site-x"},
            {"cle": "c", "genre": "movie", "tmdb": 3, "titre": "Liste", "pourquoi": ["ma-liste"], "quand": "2026-12-23T10:00"}])
v = M.vue_nouveautes()["elements"]
verifier("Vient de sortir : ce qu'il attend d'abord, puis ses goûts", [x["titre"] for x in v] == ["Attendu", "Liste", "Goûts"])
verifier("Vient de sortir : aucun nom de site renvoyé", all("ou" not in x and "indexeur" not in x for x in v))
open(os.path.join(TMP, "nouveautes.json"), "w").write("abîmé")
verifier("nouveautes.json illisible : rien", M.nouveautes() == [])
print("monde : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
