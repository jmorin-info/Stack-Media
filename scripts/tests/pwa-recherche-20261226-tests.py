#!/usr/bin/env python3
"""pwa-suite-20261224, lot Recherche (26/12) : un titre de la médiathèque passe avant une personne (« harry potter saison 1 »), rayon « Dans la même saga ».
Essai HORS LIGNE : dossier temporaire, faux gestionnaire et fausse base de films ; aucun modèle, aucune requête, aucune demande.
Usage : python3 -I pwa-recherche-20261226-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, sys, tempfile, time, types

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


D = tempfile.mkdtemp(prefix="pwa-recherche-")
F = D + "/fonctions"
for x in ("/fiches", "/sagas"):
    os.makedirs(F + x)
os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=F)
sys.path.insert(0, APP)
sys.dont_write_bytecode = True


def ecrire(ch, d):
    with open(ch, "w", encoding="utf-8") as h:
        h.write(d if isinstance(d, str) else json.dumps(d))
    os.utime(ch, (time.time() + ecrire.n, time.time() + ecrire.n))
    ecrire.n += 5


ecrire.n = 1
try:
    TITRES = [("serie-224377", "Harry Potter", 2026, False), ("film-672", "Harry Potter et la Chambre des secrets", 2002, True), ("film-671", "Harry Potter à l'école des sorciers", 2001, True),
              ("serie-1396", "Breaking Bad", 2008, False), ("film-693134", "Dune : Deuxième partie", 2024, False), ("film-438631", "Dune", 2021, False), ("film-27205", "Inception", 2010, False)]
    ecrire(F + "/fiches/index.json", {"titres": [{"cle": c, "titre": t, "annee": a, "enfants": e, "vu": {"parent": True} if c == "film-671" else {}} for c, t, a, e in TITRES] + [4, {"cle": "x"}, {"cle": "film-9", "titre": 3}]})
    ecrire(F + "/fiches/serie-224377.json", {"saisons": [{"s": 1, "nb": 8, "presents": 2, "episodes": [{"e": 1, "etat": "au_niveau"}, {"e": 2, "etat": "au_niveau"}, {"e": 5, "etat": "a_venir"}, {"e": 6, "etat": "absent"}]}]})
    import accueil, titres, memesaga, recherche_lib as RL
    IDX = {"alias": {"harry potter": ["film-671", "serie-224377"], "dune": ["film-438631"], "dune part two": ["film-693134"], "breaking bad": ["serie-1396"]}, "entrees": {}, "sagas": {},
           "personnes": {"debbie harry": ["film-1"], "harry carey": ["film-2"], "ryan potter": ["film-3"], "christopher nolan": ["film-27205", "film-4", "film-5"], "jeanette nolan": ["film-6"],
                         "jean martin": ["film-7"], "paul martin": ["film-8"], "louis gaulle": ["film-9"]}, "synonymes": {}}
    titres._index = lambda: IDX
    T = lambda q, p="parent": [(x["type"], x["tmdb"]) for x in (titres.trouver(q, p) or {"items": []})["items"]]
    P = lambda q: titres.trouver(q, "parent")["items"][0]
    HP = [("tv", 224377), ("movie", 671), ("movie", 672)]
    for q in ("harry potter saison 1", "harry potter la serie", "Harry Potter S01E02", "harry potter 1x02", "je veux voir la saison 1 de Harry Potter", "la série harry potter", "harry potter"):
        verifier("« %s » : la série, puis les films du même nom" % q, T(q) == HP, T(q))
    x = P("harry potter saison 1")
    verifier("ouverte sur la saison, état en mots", x["ouvre_saison"] == 1 and "ouvre_episode" not in x and x["phrase"] == "Saison 1 : 2 épisodes sur 8 chez toi", x)
    x = P("harry potter s01e02")
    verifier("ouverte sur l'épisode", (x["ouvre_saison"], x["ouvre_episode"], x["phrase"]) == (1, 2, "Saison 1, épisode 2 : chez toi"), x)
    verifier("épisode à venir, absent ou inconnu : dit", [P("harry potter saison 1 episode %d" % n)["phrase"].split(" : ")[1] for n in (5, 6, 9)] == ["pas encore sorti", "pas chez toi", "introuvable dans cette saison"])
    verifier("« breaking bad saison 4 », fiche sans détail : la série quand même", T("breaking bad saison 4") == [("tv", 1396)] and P("breaking bad saison 4")["phrase"] == "")
    verifier("« dune », « le film dune en 4K » : le film puis la suite", T("dune") == T("le film dune en 4K") == [("movie", 438631), ("movie", 693134)], T("dune"))
    verifier("titre d'origine reconnu", T("dune part two") == [("movie", 693134)], T("dune part two"))
    for q in ("une série absente", "the wire saison 2", "dune saison 2", "un nolan", "un film avec debbie harry", "potter", "harry", "", "saison 1", "un film de guerre", "s01e02"):
        verifier("« %s » : pas un titre d'ici, la suite est inchangée" % q, titres.trouver(q, "parent") is None, titres.trouver(q, "parent"))
    verifier("profil Enfants : seulement les titres pour enfants", T("harry potter", "enfants") == [("movie", 671), ("movie", 672)], T("harry potter", "enfants"))
    # ---- personnes
    C = lambda q: RL.comprendre(q, IDX)
    verifier("un prénom dans une phrase n'est plus une personne", all(C(q)["intention"] != "personne" for q in ("harry potter saison 1", "harry potter la serie", "la bataille de gaulle", "harry brown")), [C(q) for q in ("harry potter saison 1", "la bataille de gaulle")])
    verifier("« un nolan », « un film de nolan » : la personne", C("un nolan").get("personne") == C("un film de nolan").get("personne") == "christopher nolan", C("un nolan"))
    verifier("« un film avec debbie harry » : la personne", C("un film avec debbie harry").get("personne") == "debbie harry")
    verifier("nom de famille ambigu : on ne devine pas", C("un martin")["intention"] != "personne", C("un martin"))
    # ---- saga
    CACHE, APPELS = {}, []
    COL = [{"title": "De Gaulle Collection", "tmdbId": 90, "movies": [{"tmdbId": 11, "title": "La Bataille de Gaulle : L'Âge de fer", "year": 2026, "genres": ["Histoire"]}, {"tmdbId": 12, "title": "De Gaulle: Part 2", "year": 2027, "genres": []}]},
           4, {"movies": [3, {"tmdbId": "x"}]}, {"title": "Seul", "tmdbId": 91, "movies": [{"tmdbId": 77, "title": "Seul"}]}]
    BASE = {"movie/11": {}, "movie/collection/90": {"name": "La Bataille de Gaulle - Saga", "collection": [{"id": "12", "title": "La Bataille de Gaulle : J'écris ton nom", "releaseDate": "2099-07-03T00:00:00Z", "posterPath": "/b.jpg"},
            {"id": "11", "title": "La Bataille de Gaulle : L'Âge de fer", "releaseDate": "2026-06-03T00:00:00Z", "posterPath": "/a.jpg"}]},
            "movie/21": {"belongsToCollection": {"id": 92, "name": "Les Lointains - Saga"}}, "movie/collection/92": {"name": "Les Lointains - Saga", "collection": [{"id": "21", "title": "Les Lointains", "releaseDate": "1999-01-02"},
            {"id": "22", "title": "Le Retour", "releaseDate": "0001-01-01T00:00:00"}, 5, {"id": None}]}, "movie/31": {"belongsToCollection": None}, "movie/41": [], "movie/77": {}}

    def ombi(ch, *a):
        APPELS.append(ch)
        k = ch.split("/Search/")[1]
        if k not in BASE:
            raise OSError("panne")
        return BASE[k]
    dispo = types.SimpleNamespace(ombi=ombi, lire=lambda t, c, ttl: CACHE.get(c), ecrire=lambda t, c, v, ok=None: CACHE.__setitem__(c, v), local=lambda g, i: {671: {"code": "bib"}, 672: {"code": "bib"}, 22: {"code": "encours"}}.get(i))
    MEMO = {}
    import portail
    faux = types.SimpleNamespace(memo=lambda c, t, f: MEMO.setdefault(c, f()) if c not in MEMO else MEMO[c], pour_enfants=portail.pour_enfants, exclu=lambda *a: False, ok_enfants=lambda *a: False,
                                 jour=portail.jour, court=portail.court)
    memesaga.init({"arr": lambda g, c: COL, "dispo": dispo, "portail": faux})
    E = lambda t, enf=False, p="parent": memesaga.saga(t, p, enf)
    ecrire(F + "/sagas/par-film.json", {"671": [{"saga": "univers-x"}, {"saga": "saga-1241"}], "672": 4, "61": [{"saga": "saga-abime"}], "62": "x"})
    ecrire(F + "/sagas/univers-x.json", {"nom": "Univers", "univers": True, "ordre_sortie": [671, 5], "volets": {"671": {"tmdb": 671, "titre": "A"}, "5": {"tmdb": 5, "titre": "B"}}})
    V = {"671": {"tmdb": 671, "titre": "Harry Potter à l'école", "annee": 2001, "sortie": "2001-11-16", "enfants": True, "affiche": "https://image.tmdb.org/t/p/w342/x.jpg", "vu": {"parent": True}},
         "672": {"tmdb": 672, "titre": "La Chambre", "annee": 2002, "sortie": "2002-11-13", "enfants": True, "vu": {}}, "999": {"tmdb": 999, "titre": "Another One", "annee": 2010, "enfants": False}}
    V["671"]["possede"] = V["672"]["possede"] = True
    CACHE["saga:collection:1241"] = {"nom": "Harry Potter", "films": [{"tmdb": 999, "titre": "Un autre", "sortie": "2010-01-01", "poster": ""}]}
    ecrire(F + "/sagas/saga-1241.json", {"nom": "Harry Potter", "ordre_sortie": [999, 672, 671, "z", 4], "volets": V})
    r = E(671)
    verifier("saga possédée : ordre de sortie, films repérés, états en mots", r["nom"] == "Harry Potter" and [(x["tmdb"], x["etat_txt"], x["ici"]) for x in r["films"]] == [(671, "Vu", True), (672, "Chez toi", False), (999, "À demander", False)], r)
    verifier("saga possédée : titre français d'un film absent, données gardées, aucun nouvel appel", r["films"][2]["titre"] == "Un autre" and APPELS == [], r)
    verifier("profil Enfants : mêmes filtres", [x["tmdb"] for x in E(671, True, "enfants")["films"]] == [671, 672])
    r = E(11)
    verifier("saga non possédée connue du gestionnaire : titres français, date à venir", r["nom"] == "La Bataille de Gaulle" and [(x["tmdb"], x["etat_txt"]) for x in r["films"]] == [(11, "À demander"), (12, "Sort le " + portail.court(portail.jour("2099-07-03")))], r)
    E(12), E(11)
    verifier("un seul appel, gardé 7 jours", len(APPELS) == 1 and memesaga.CACHE == 7 * 86400, APPELS)
    CACHE.clear(); del BASE["movie/collection/90"]
    r = E(11)
    verifier("base de films en panne : la collection connue suffit", [x["tmdb"] for x in r["films"]] == [11, 12] and "Gaulle" in r["nom"], r)
    APPELS.clear()
    r = E(21)
    verifier("film inconnu du gestionnaire : la base de films", r["nom"] == "Les Lointains" and [(x["tmdb"], x["etat_txt"]) for x in r["films"]] == [(21, "À demander"), (22, "Demandé")], r)
    E(21), E(22)
    verifier("gardé pour toute la saga", len(APPELS) == 2, APPELS)
    vide = {"ok": True, "nom": "", "films": []}
    APPELS.clear()
    verifier("film sans saga : pas de rayon, pas de nouvel appel", E(31) == vide and E(31) == vide and len(APPELS) == 1, APPELS)
    verifier("données abîmées ou base en panne : pas de rayon, pas d'erreur", all(E(t) == vide for t in (41, 61, 62, 77, 555)))
    for mauvais in ("[]", "", "{", '{"671": {"saga": 3}}'):
        ecrire(F + "/sagas/par-film.json", mauvais)
        verifier("index des sagas « %s » : pas d'erreur" % mauvais, E(672)["ok"] is True)
    memesaga.CTX["arr"] = lambda g, c: 1 / 0
    MEMO.clear()
    verifier("gestionnaire en panne : pas d'erreur", E(31) == vide and memesaga.grouper([{"type": "movie", "tmdb": 11}]) == [{"type": "movie", "tmdb": 11}])
    memesaga.CTX["arr"] = lambda g, c: COL
    MEMO.clear()
    g = memesaga.grouper([{"type": "tv", "tmdb": 12}, {"type": "movie", "tmdb": 12, "annee": 2027}, {"type": "movie", "tmdb": 5}, {"type": "movie", "tmdb": 11, "annee": 2026}])
    verifier("résultats : une saga côte à côte, dans l'ordre de sortie", [(x["type"], x["tmdb"]) for x in g] == [("tv", 12), ("movie", 11), ("movie", 12), ("movie", 5)], g)
    # ---- branchement
    R = lambda n: open(os.path.join(APP, n), encoding="utf-8").read()
    s, js = R("serveur.py"), R("memesaga.js")
    verifier("branchement", "memesaga.route(" in s and "memesaga.init(" in s and "/memesaga.js" in R("page.html") and "ouvre_saison" in R("options.js") and "ouvre_saison" in R("design.js") and "titres" in R("assistant.py"))
    verifier("le rayon ne demande rien", "POST" not in js and "/w/action" not in js and "demander" not in js.replace("rien n'est demandé", ""))
finally:
    shutil.rmtree(D, ignore_errors=True)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
