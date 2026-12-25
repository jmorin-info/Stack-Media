#!/usr/bin/env python3
"""pwa-suite-20261224 : essais hors ligne de « À la une » (une.py) : sources factices, aucune requête, rien d'écrit.
Usage : python3 -I pwa-une-20261224-tests.py [dossier de l'app]"""
import importlib, os, sys, time, types

APP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app")
sys.path.insert(0, os.path.abspath(APP))
une = importlib.import_module("une")
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


# horloge : jeudi 24/12/2026 21:00 (soir), 08:30 (matin), samedi 26/12 15:00 (week-end), 15/06 (hors saison)
def t(a, mo, j, h, mi=0):
    return time.mktime((a, mo, j, h, mi, 0, 0, 0, -1))


SOIR, MATIN, SAMEDI, JUIN = t(2026, 12, 24, 21), t(2026, 12, 24, 8, 30), t(2026, 12, 26, 15), t(2026, 6, 15, 21)
verifier("créneaux : soir / matin / week-end", une.creneau(SOIR)[0] == "soir" and une.creneau(MATIN)[0] == "matin" and une.creneau(SAMEDI)[1] is True)
verifier("saison : Noël en décembre, rien en juin", une.saison_du_jour(SOIR)[0] == "noel" and une.saison_du_jour(JUIN)[0] is None)

# ---------------- sources factices
NOW = SOIR
F = {"fa": "https://image.tmdb.org/t/p/original/x.jpg"}
collec = types.ModuleType("collec")
collec.donnees = lambda: {"films": {"771": dict(F, t="Maman, j'ai raté l'avion !", to="Home Alone", a=1990, p="", vu=0),
                                    "10": dict(F, t="Film vu", to="Seen", a=2000, p="", vu=2),
                                    "120": dict(F, t="Le Seigneur des anneaux", to="LOTR", a=2001, p="", vu=0)},
                          "collections": [{"id": "saga-1", "items": [120, 121]}]}
portail = types.ModuleType("portail")
REP = {"items": [{"type": "tv", "tmdb": 1429, "titre": "L'Attaque des Titans", "pct": 40, "sous": "Prochain : S02E05", "poster": "p"}]}
VUE = {"demandes": [
    {"type": "movie", "tmdb": 936075, "titre": "Michael", "section": "recents", "ajoute": NOW - 3 * 3600, "fanart": "f", "badges": ["4K", "Dolby Vision"]},
    {"type": "tv", "tmdb": 1429, "titre": "L'Attaque des Titans", "section": "recents", "ajoute": NOW - 5 * 3600, "fanart": "f"},
    {"type": "movie", "tmdb": 10, "titre": "Film vu", "section": "recents", "ajoute": NOW - 86400, "fanart": "f"},
    {"type": "movie", "tmdb": 55, "titre": "Détesté", "section": "recents", "ajoute": NOW - 86400, "fanart": "f"},
    {"type": "movie", "tmdb": 66, "titre": "Pas fini", "section": "encours", "ajoute": NOW, "fanart": "f"}]}
VIT = {"pour_toi": [{"type": "movie", "tmdb": 121, "titre": "Les Deux Tours", "code": "dispo", "raison": "Saga « LOTR » · Parce que tu as aimé X", "affinite": 90, "poster": "p", "enfants": True},
                    {"type": "movie", "tmdb": 200, "titre": "Jumanji 3", "code": "cinema", "badge": "Au cinéma", "raison": "Au cinéma depuis le 23 déc.", "poster": "p", "enfants": True},
                    {"type": "movie", "tmdb": 201, "titre": "Horreur", "code": "dispo", "raison": "Parce que tu as aimé Y", "affinite": 70, "poster": "p", "enfants": False}],
       "dispo": [{"type": "movie", "tmdb": 300, "titre": "Le Grinch", "code": "dispo", "resume": "Noël", "poster": "p", "enfants": True}]}
LISTE = {"items": [{"type": "movie", "tmdb": 400, "titre": "Dans ma liste", "code": "bib", "poster": "p"}, {"type": "movie", "tmdb": 401, "titre": "Pas là", "code": "bientot"}]}
portail.reprendre = lambda p: REP
portail.vue = lambda p: VUE
portail.vitrine = lambda p: VIT
portail.ma_liste = lambda p: LISTE
portail.enfants_refuse = lambda g, t: t not in (771, 300, 121, 200)
foyer = types.ModuleType("foyer")
foyer.attribuer_journal = lambda: [{"qui": "parent", "type": "episode", "tmdb": 1429, "debut": NOW - 86400}]
foyer.demandes_par = lambda: {("movie", 936075): "parent"}
foyer.enfant = lambda p: p == "enfants"
foyer.vus_profil = lambda p: {"movie:771": "vu"} if p == "adulte2" else {}
notes = types.ModuleType("notes")
notes.toutes = lambda p: {("movie", 55): {"etoiles": 1}} if p == "parent" else {}
seance = types.ModuleType("seance")
seance.manifeste = lambda: {"items": [{"type": "movie", "tmdb": 500, "titre": "Bande de la semaine", "poster": "p"}]}
dispo = types.ModuleType("dispo")
dispo.lire = lambda tb, k, ttl: {"fanart": "fa"}
for m in (collec, portail, foyer, notes, seance, dispo):
    sys.modules[m.__name__] = m

r = une.selection("parent", "parent", NOW, forcer=True)
I = r["items"]
cles = [(x["type"], x["tmdb"]) for x in I]
sortes = [x["sorte"] for x in I]
print("    soir Parent :", [(x["sorte"], x["titre"], x["bouton"]["libelle"]) for x in I])
verifier("5 à 7 propositions", 5 <= len(I) <= 7)
verifier("la reprise d'abord, bouton « Reprendre S2 É5 » (TV)", I[0]["sorte"] == "reprise" and I[0]["bouton"] == {"libelle": "Reprendre S2 É5", "action": "tv", "s": 2, "e": 5})
verifier("demande de Parent arrivée : « tu l'avais demandé »", any(x["sorte"] == "arrivee" and x["tmdb"] == 936075 and "demandé" in x["raison"] for x in I))
verifier("jamais un titre « Je n'aime pas »", ("movie", 55) not in cles)
verifier("pas de titre déjà vu (hors reprise)", ("movie", 10) not in cles)
verifier("une demande pas encore arrivée n'est pas à la une", ("movie", 66) not in cles)
verifier("jamais deux fois la même saga (Seigneur des anneaux / Deux Tours)", not (("movie", 120) in cles and ("movie", 121) in cles))
verifier("titre de saison (Noël) présent, lisible sur le disque d'abord", any(x["sorte"] == "saison" and x["tmdb"] == 771 and x["lisible"] for x in I))
verifier("chaque proposition dit pourquoi elle est là et a un seul bouton", all(x["raison"] and x["bouton"]["libelle"] for x in I))
verifier("pas de doublon", len(set(cles)) == len(cles))
verifier("Ma liste : seulement ce qui est sur le disque", ("movie", 401) not in cles)
verifier("suggestion demandable : bouton « Demander »", all(x["bouton"]["action"] == "demander" for x in I if x["sorte"] == "gout"))

# stabilité : même créneau = même sélection ; autre créneau = rotation possible, toujours valide
r2 = une.selection("parent", "parent", NOW + 60)
verifier("stable dans le créneau (rechargement)", [x["tmdb"] for x in r2["items"]] == [x["tmdb"] for x in I])
VUE["demandes"].append({"type": "movie", "tmdb": 937, "titre": "Tout neuf", "section": "recents", "ajoute": NOW + 500, "fanart": "f"})
foyer.demandes_par = lambda: {("movie", 936075): "parent", ("movie", 937): "parent"}
r3 = une.selection("parent", "parent", NOW + 700)
verifier("une arrivée nouvelle change la sélection dans le créneau", 937 in [x["tmdb"] for x in r3["items"]])

# matin : épisodes d'abord
rm = une.selection("parent", "parent", MATIN, forcer=True)
verifier("matin : épisode avant les films (après la reprise)", [x["sorte"] for x in rm["items"]][:2] in (["reprise", "episode"], ["reprise", "arrivee"]) and rm["moment"] == "matin")
verifier("matin : pas de reprise en doublon avec l'épisode de la même série", len({(x["type"], x["tmdb"]) for x in rm["items"]}) == len(rm["items"]))

# hors saison : pas de proposition de saison
rj = une.selection("parent", "parent", JUIN, forcer=True)
verifier("juin : aucune proposition de saison", not any(x["sorte"] == "saison" for x in rj["items"]))

# le 2e adulte : le film vu par elle disparaît, la demande de Parent n'est pas « tu l'avais demandé »
rh = une.selection("parent", "adulte2", NOW, forcer=True)
verifier("le 2e adulte : son film vu exclu, demande de Parent sans « tu l'avais demandé »",
         ("movie", 771) not in [(x["type"], x["tmdb"]) for x in rh["items"]] and not any(x["sorte"] == "arrivee" for x in rh["items"]))

# Enfants : uniquement les titres adaptés
re_ = une.selection("enfants", "enfants", NOW, forcer=True)
verifier("Enfants : uniquement des titres adaptés", re_["items"] and all(x["tmdb"] in (771, 300, 121, 200) for x in re_["items"]))

# bibliothèque vide, sources en panne
for m, a in ((portail, "reprendre"), (portail, "vue"), (portail, "vitrine"), (portail, "ma_liste")):
    setattr(m, a, lambda p: {})
collec.donnees = lambda: None
seance.manifeste = lambda: (_ for _ in ()).throw(OSError("panne"))
rv = une.selection("parent", "parent", NOW, forcer=True)
verifier("bibliothèque vide / sources en panne : liste vide, pas d'erreur", rv["ok"] and rv["items"] == [])

# pwa-suite-20261224 (cohérence, constat 4) : lisible d'abord, un absent au plus, jamais en première position
CA = [{"sorte": "gout", "type": "movie", "tmdb": 100 + i, "titre": "Absent %d" % i, "lisible": False, "poids": 99} for i in range(6)] + \
     [{"sorte": "arrivee", "type": "movie", "tmdb": 200 + i, "titre": "Chez toi %d" % i, "lisible": True, "poids": 10} for i in range(6)]
P = une.choisir(CA, "soir", False, "g")
verifier("une : la première proposition se lit tout de suite", P and P[0]["lisible"])
verifier("une : un seul titre absent au plus", sum(1 for x in P if not x["lisible"]) <= 1)
verifier("une : les places libérées vont à des titres lisibles", len(P) >= 5)
print("une : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
