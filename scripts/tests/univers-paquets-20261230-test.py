#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lot F (30/12/2026) : univers étendus, films ET séries, source « paquets » de sagas.py. Essais HORS LIGNE : aucun appel réseau (urlopen
remplacé par une panne qui compte), paquets fabriqués dans un dossier temporaire (PAQUETS_SOURCE), fausse médiathèque, titres inventés.
Vérifie : slim() (repris de Moonlight) sur un paquet abîmé ; relevé une fois par semaine, la nuit, 12 au plus, ancienne version gardée ;
un univers nouveau seulement à partir de 3 titres chez toi ; un paquet ÉTEND l'univers ou la saga qui existe (aucun doublon, identifiant,
nom et ordre d'avant gardés) ; séries avec saisons demandées, deux ordres (sortie, histoire) ; drapeau FONCTIONS_PAQUETS=0 = comme avant ;
saga_etat et collec.js : séries mêlées aux films, filtre Enfants commun ; Collections reçoit l'univers nouveau sans saga en double.
Usage : python3 -I univers-paquets-20261230-test.py"""
import datetime, importlib.util, json, os, re, sys, tempfile, time, types, urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.abspath(os.path.join(ICI, "..", ".."))
TMP = tempfile.mkdtemp(prefix="paquets-essai-")
SRC = os.path.join(TMP, "paquets")
os.makedirs(SRC)
os.environ.update(FONCTIONS_ETAT=os.path.join(TMP, "etat"), FONCTIONS_SORTIE=os.path.join(TMP, "sortie"), FONCTIONS_RACINE=TMP, PAQUETS_SOURCE=SRC,
                  DEMANDES_ETAT=os.path.join(TMP, "etat.db"), FONCTIONS_SANS_CHOWN="1")
for d in ("etat", "sortie/sagas", "scripts"):
    os.makedirs(os.path.join(TMP, d), exist_ok=True)
RESEAU = []


def _pas_de_reseau(*a, **k):
    RESEAU.append(a[0] if a else "?")
    raise OSError("réseau interdit dans les essais")


urllib.request.urlopen = _pas_de_reseau
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(*ch):
    with open(os.path.join(PILE, *ch), encoding="utf-8") as f:
        return f.read()


# un univers « connu » inventé, sous l'identifiant d'un vrai (mcu) pour essayer l'extension, et deux titres reconnus par leur nom
with open(os.path.join(TMP, "scripts", "collections-calcul.py"), "w", encoding="utf-8") as f:
    f.write('UNIVERS = [("mcu", "Univers Inventé", [("heros de fer", 2008), ("dieu du tonnerre", 2011)])]\n')
sys.path.insert(0, os.path.join(PILE, "scripts", "fonctions"))
import paquets as P  # noqa: E402
import sagas  # noqa: E402

# ---------------------------------------------------------------- slim (Moonlight tools/test_worlds.py, adapté)
node = lambda k, i, t="movie", y=2010, **x: dict({"key": k, "tmdb": i, "type": t, "title": k.title(), "year": y}, **x)
verifier("slim : paquet abîmé (clé manquante, type faux, liste au lieu d'objet) -> None",
         P.slim({"name": "x", "nodes": [{"key": "a"}], "routes": {}}) is None and P.slim({"nodes": "x"}) is None and P.slim([]) is None and P.slim(None) is None)
verifier("slim : ordre sans titre connu -> None", P.slim({"name": "x", "nodes": [node("a", 1)], "routes": {"release": {"name": "r", "keys": ["zz"]}}}) is None)
sl = P.slim({"name": "U", "popularity": 5, "nodes": [node("a", 1), node("s", 50, "tv", seasons=[3], episodeRange={"from": 2, "to": 5})],
             "routes": {"release": {"name": "Sortie", "keys": ["a", "inconnu", "s"]}}})
verifier("slim : saisons, plage d'épisodes, clés inconnues retirées", sl["nodes"]["s"]["seasons"] == [3] and sl["nodes"]["s"]["range"] == [2, 5]
         and sl["routes"][0]["keys"] == ["a", "s"] and sl["nodes"]["a"]["type"] == "movie")
verifier("partie : « Saisons 1 à 3 », « Saison 3 · épisodes 2 à 5 »", sagas.partie({"seasons": [1, 2, 3]}) == "Saisons 1 à 3"
         and sagas.partie({"seasons": [3], "range": [2, 5]}) == "Saison 3 · épisodes 2 à 5" and sagas.partie({"seasons": []}) == "")
verifier("fusion_ordre : l'ordre d'avant reste, les nouveaux suivent leur prédécesseur", sagas.fusion_ordre([1, 2, 3], [9, 1, 7, 3, 8]) == [9, 1, 7, 2, 3, 8])

# ---------------------------------------------------------------- relevé (une fois par semaine, la nuit, ancienne version gardée)
EXT = {"name": "Inventé étendu", "popularity": 90,
       "nodes": [node("fer", 101, y=2008), node("tonnerre", 102, y=2011), node("bouclier", 103, y=2014), node("serie-a", 501, "tv", y=2021, seasons=[1, 2]),
                 node("origine", 104, y=1990), node("serie-b", 502, "tv", y=2023)],
       "routes": {"release": {"name": "Sortie", "keys": ["origine", "fer", "tonnerre", "bouclier", "serie-a", "serie-b"]},
                  "chronological": {"name": "Histoire", "keys": ["bouclier", "origine", "fer", "serie-a", "tonnerre", "serie-b"]}}}
NEUF = {"name": "Univers Nouveau Inventé", "popularity": 50,
        "nodes": [node("n1", 201, y=2000), node("n2", 202, y=2003), node("ns", 601, "tv", y=2005, seasons=[1, 3])],
        "routes": {"release": {"name": "Sortie", "keys": ["n1", "n2", "ns"]}}}
PETIT = {"name": "Univers Trop Petit", "nodes": [node("p1", 301), node("p2", 302)], "routes": {"release": {"name": "Sortie", "keys": ["p1", "p2"]}}}
SAGA = {"name": "Saga Étendue", "nodes": [node("c1", 401, y=2001), node("c2", 402, y=2004), node("c3", 403, y=1999)],
        "routes": {"release": {"name": "Sortie", "keys": ["c3", "c1", "c2"]}, "chronological": {"name": "Histoire", "keys": ["c2", "c3", "c1"]}}}
for pid, d in (("mcu", EXT), ("xmen", NEUF), ("dceu", PETIT), ("rocky", SAGA), ("matrix", {"autre": "forme"})):
    with open(os.path.join(SRC, pid + ".json"), "w", encoding="utf-8") as f:
        json.dump(d, f)
NUIT = time.mktime((2026, 12, 30, 3, 0, 0, 0, 0, -1))
verifier("hors de la nuit : rien n'est lu", "nuit" in P.relever(NUIT + 11 * 3600)[1] and not os.path.exists(P.CACHE))
c1, msg = P.relever(NUIT)
verifier("au plus 12 paquets par passage (%s)" % msg, len(c1["at"]) == 12)
c2, _ = P.relever(NUIT + 3600)
c3, _ = P.relever(NUIT + 7200)
verifier("tous lus en trois passages, absents (404) sans erreur", len(c3["at"]) == len(P.PACKS) and set(c3["paquets"]) == {"mcu", "xmen", "dceu", "rocky"})
n0 = dict(c3["at"])
verifier("rien n'est relu dans la semaine", P.relever(NUIT + 2 * 86400)[0]["at"] == n0)
with open(os.path.join(SRC, "mcu.json"), "w", encoding="utf-8") as f:
    f.write("{abîmé")
c4, _ = P.relever(NUIT + 8 * 86400)
verifier("paquet devenu illisible : panne, l'ancienne version reste", c4["paquets"]["mcu"] == c3["paquets"]["mcu"])
with open(os.path.join(SRC, "mcu.json"), "w", encoding="utf-8") as f:
    json.dump({"forme": "inconnue"}, f)
c5, _ = P.relever(NUIT + 8 * 86400 + 60, forcer=True)
verifier("paquet d'une autre forme : l'ancienne version reste", c5["paquets"]["mcu"] == c3["paquets"]["mcu"])
verifier("charger : formes valides seulement", set(P.charger()) == {"mcu", "xmen", "dceu", "rocky"})


# ---------------------------------------------------------------- fausse médiathèque
class Vus:
    def __init__(self, vus):
        self.v = vus

    def vu(self, pid, genre, tmdb):
        return (pid, genre, int(tmdb)) in self.v


FILMS = {101: ("Héros de Fer", 2008, True, True), 102: ("Dieu du Tonnerre", 2011, True, True), 103: ("Bouclier Inventé", 2014, False, True),
         104: ("Origine Inventée", 1990, False, True), 201: ("Nouveau Un", 2000, True, False), 202: ("Nouveau Deux", 2003, True, False),
         301: ("Petit Un", 2001, True, True), 401: ("Volet Un", 2001, True, True), 402: ("Volet Deux", 2004, True, True), 403: ("Volet Zéro", 1999, False, True),
         701: ("Hors Univers A", 2005, True, True), 702: ("Hors Univers B", 2007, True, True)}
SERIES = {501: ("Série Inventée", True, True), 502: ("Autre Série", False, False), 601: ("Série Nouvelle", True, False)}


class Donnees:
    def __init__(self):
        self.auj = datetime.date(2026, 12, 30)
        self.radarr = {i: {"titre": t, "annee": a, "fichier": p} for i, (t, a, p, e) in FILMS.items()}
        self.collections_radarr = [{"tmdb": 9001, "titre": "Volet Collection", "films": [{"tmdb": 401, "annee": 2001}, {"tmdb": 402, "annee": 2004}]},
                                   {"tmdb": 9002, "titre": "Hors Univers Collection", "films": [{"tmdb": 701, "annee": 2005}, {"tmdb": 702, "annee": 2007}]}]
        self.col = {i: {"t": t, "to": t.lower().replace("é", "e"), "a": a} for i, (t, a, p, e) in FILMS.items() if p}
        self.sagas_cache = {}
        self.profils = [{"id": "parent"}, {"id": "enfants", "enfant": True}]
        self.vus = Vus({("parent", "movie", 101), ("parent", "tv", 501)})
        self.series_tmdb = {i: {"episodes_fichiers": 10 if p else 0} for i, (t, p, e) in SERIES.items()}

    def possede_film(self, i):
        return bool(FILMS.get(int(i), (0, 0, False))[2])

    def film(self, i):
        t, a, p, e = FILMS.get(int(i), (None, None, False, False))
        return {"tmdb": int(i), "titre": t, "annee": a, "possede": p, "sortie": "%d-06-01" % a if a else None, "duree_min": 100, "affiche": None, "enfants": e}

    def dates_film(self, i):
        return {}

    def qualite_film(self, i):
        return {"image": 4, "son": 2, "remux": False}

    def serie(self, i):
        t, p, e = SERIES.get(int(i), (None, False, False))
        return {"tmdb": int(i), "titre": t, "possede": p, "enfants": e, "affiche": None}


os.environ["FONCTIONS_PAQUETS"] = "0"
AVANT = sagas.calculer(Donnees())
os.environ.pop("FONCTIONS_PAQUETS")
APRES = sagas.calculer(Donnees())
A = {s["id"]: s for s in AVANT["sagas"]}
B = {s["id"]: s for s in APRES["sagas"]}
verifier("drapeau à faux : univers et sagas d'avant seulement", sorted(A) == ["saga-9001", "saga-9002", "univers-mcu"] and AVANT["paquets"] == 0)
u0, u1 = A["univers-mcu"], B["univers-mcu"]
verifier("univers connu : même identifiant et même nom, un seul (pas de doublon)", u1["nom"] == u0["nom"] == "Univers Inventé"
         and sum(1 for k in B if k.startswith("univers-mcu")) == 1)
verifier("univers connu : volets d'avant gardés, ceux du paquet ajoutés par TMDb", set(u0["volets"]) <= set(u1["volets"]) and {"103", "104"} <= set(u1["volets"]))
hist0 = u0["ordre_histoire"] or u0["ordre_sortie"]
verifier("univers connu : l'ordre d'avant reste dans le même sens", [i for i in u1["ordre_histoire"] if i in hist0] == hist0)
verifier("univers connu : ordre de l'histoire du paquet (le plus ancien dans l'histoire d'abord)", u1["ordre_histoire"][0] == 103)
verifier("séries : saisons demandées et partie en mots", u1["series"]["tv:501:s1-2"]["partie"] == "Saisons 1 à 2" and u1["series"]["tv:501:s1-2"]["possede"] is True
         and u1["series"]["tv:502"]["possede"] is False)
verifier("deux ordres mêlés (sortie, histoire)", u1["ordre_mixte"]["sortie"].index("tv:501:s1-2") > u1["ordre_mixte"]["sortie"].index("movie:103")
         and u1["ordre_mixte"]["histoire"].index("tv:501:s1-2") < u1["ordre_mixte"]["histoire"].index("movie:102"))
verifier("univers nouveau à partir de 3 titres chez toi (2 films + 1 série)", "univers-xmen" in B and B["univers-xmen"]["nom"] == "Univers Nouveau Inventé"
         and B["univers-xmen"]["series"]["tv:601:s1-3"]["partie"] == "Saisons 1 à 3")
verifier("moins de 3 titres : pas d'univers", "univers-dceu" not in B)
verifier("paquet couvert par UNE saga : la saga est étendue, pas d'univers en double", "univers-rocky" not in B and "403" in B["saga-9001"]["volets"]
         and B["saga-9001"]["ordre_histoire"] == [402, 403, 401] and B["saga-9001"]["paquet"] == "rocky")
verifier("saga hors paquet inchangée", json.dumps(A["saga-9002"], sort_keys=True) == json.dumps(B["saga-9002"], sort_keys=True))
verifier("par_film : clés de films seulement", all(k.isdigit() for k in APRES["par_film"]))
verifier("aucun appel TMDb ni réseau", not RESEAU)

# ---------------------------------------------------------------- page : saga_etat et collec.js
APP = os.path.join(PILE, "config", "demandes", "app")
sys.path.insert(0, APP)
import saga_etat  # noqa: E402
r = saga_etat.composer(u1, "parent", False, vus={101})
cles = [f.get("cle") or "movie:%d" % f["tmdb"] for f in r["films"]]
verifier("saga_etat : films et séries mêlés dans l'ordre de sortie", cles == u1["ordre_mixte"]["sortie"] and any(f["type"] == "tv" for f in r["films"]))
s501 = next(f for f in r["films"] if f.get("cle") == "tv:501:s1-2")
verifier("saga_etat : série vue, partie dite", s501["mot"] == "Vu" and s501["partie"] == "Saisons 1 à 2")
verifier("saga_etat : ordre de l'histoire en clés, prochain à voir", r["histoire"] == u1["ordre_mixte"]["histoire"] and r["mixte"] is True and r["prochain"]["sortie"]["tmdb"] == 102)
e = saga_etat.composer(u1, "enfants", True)
verifier("saga_etat : filtre Enfants commun (série non marquée « enfants » écartée)", not any(f.get("cle") == "tv:502" for f in e["films"])
         and all(f.get("type") != "tv" or f["tmdb"] == 501 for f in e["films"]))
classique = saga_etat.composer(B["saga-9001"], "parent", False)
verifier("saga sans série : réponse de la forme d'avant (histoire en numéros)", classique["histoire"] == [402, 403, 401] and classique["mixte"] is False)
c = lire("config", "demandes", "app", "collec.js")
verifier("collec.js : type de la tuile (film ou série), partie, ordre par clé", 'o.type==="tv"?"tv":"movie"' in c and "coll-part" in c and 'hist.map(ch)' in c)

# ---------------------------------------------------------------- Collections : l'univers nouveau, sans saga en double
sortie = os.path.join(TMP, "sortie", "sagas")
for s in APRES["sagas"]:
    with open(os.path.join(sortie, s["id"] + ".json"), "w", encoding="utf-8") as f:
        json.dump(s, f)
sp = importlib.util.spec_from_file_location("cc", os.path.join(PILE, "scripts", "collections-calcul.py"))
try:
    cc = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(cc)
    up = cc.univers_paquets(sortie)
    verifier("Collections : l'univers nouveau est lu (les autres non)", [u[0] for u in up if u[0] == "xmen"] == ["xmen"] and ("dceu" not in [u[0] for u in up]))
    verifier("Collections : les 9 univers d'avant sont tous reliés à un paquet (aucun doublon possible)", {u[0] for u in cc.UNIVERS} <= set(sagas.ALIAS_PAQUETS.values()))
except Exception as x:
    verifier("Collections : module lisible (%s)" % type(x).__name__, False)

# ---------------------------------------------------------------- lecture du code
f = lire("scripts", "fonctions", "paquets.py")
verifier("paquets.py : SPDX GPL-2.0-or-later, origine (Moonlight, Skolven, commit)", "SPDX-License-Identifier: GPL-2.0-or-later" in f and "Skolven" in f and "95dacb0" in f)
verifier("paquets.py : aucun appel TMDb", "themoviedb" not in f and "tmdb.org" not in f)
u = lire("scripts", "fonctions", "media-episodes-fr.service")
verifier("relevé dans le passage existant, toléré en panne, avant les épisodes", re.search(r"ExecStart=-/usr/bin/python3 -I \S+/paquets\.py --relever\n(?:#.*\n|ExecStart=-.*\n)*ExecStart=\S+ -I \S+/episodes_fr\.py", u) is not None)
verifier("aucune minuterie nouvelle", not [n for n in os.listdir(os.path.join(PILE, "scripts", "fonctions")) if "paquet" in n and n.endswith((".timer", ".service"))])
verifier("aucun appel réseau pendant les essais", not RESEAU)
print("univers (lot F) : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
