#!/usr/bin/env python3
"""pwa-suite-20261224, lot Goûts (26/12) : « Pas pour moi » (/w/gouts*), goûts passés à la recherche.
Essai HORS LIGNE : dossier temporaire, faux gestionnaire ; aucune requête, aucune demande.
Usage : python3 -I pwa-gouts-20261226-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, sys, tempfile, time, types

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


D = tempfile.mkdtemp(prefix="pwa-gouts-")
F, GO = D + "/fonctions", D + "/intelligence/gouts"
for x in (F, GO):
    os.makedirs(x)
CAT = D + "/catalogue.json"
os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=F, CATALOGUE_CRITERES=CAT)
sys.path.insert(0, APP)
sys.dont_write_bytecode = True


def ecrire(ch, d):
    with open(ch, "w", encoding="utf-8") as h:
        h.write(d if isinstance(d, str) else json.dumps(d))


def it(i, titre, genres, **k):
    return dict({"cle": "film-%d" % i, "type": "movie", "sorte": "film", "titre": titre, "annee": 2010, "duree_min": 100, "genres": genres, "enfants": False, "image": 3, "son": 3, "remux": False,
                 "dv": False, "langues": ["fre"], "sous_titres": [], "vu": {}, "ou": "mediatheque", "note": 7.0, "langue_orig": "en", "saisons": None, "affiche": "", "studios": [], "studio": "", "saga": "", "nb": False}, **k)


ecrire(CAT, {"items": [it(1, "Alpha", ["Action"], note=9.0), it(2, "Beta", ["Action", "Horreur"], note=8.0), it(3, "Gamma", ["Action"], note=5.0)],
             "lexique": {"personnes": {"anna essai": ["film-1"], "bob essai": ["film-1"]}, "noms_famille": {}, "roles": {"anna essai": "acteur", "bob essai": "realisateur"},
                         "affichage": {"anna essai": "Anna Essai", "bob essai": "Bob Essai"}, "titres": [], "sagas": {}, "sagas_affichage": {}}})


class Foyer(types.ModuleType):
    pid = "parent"

    def qui(self):
        return self.pid

    def enfant(self, p):
        return p == "enfants"


class Vus(types.ModuleType):
    L = []

    def masquer(self, *a):
        self.L.append(a)

    def masques(self, p):
        return []


FO, VU = Foyer("foyer"), Vus("vus")
sys.modules.update(foyer=FO, vus=VU)


class H:
    def __init__(self, chemin, corps=None, essai=False, entete=True, web=True, impose=None):
        self.path, self.corps, self.web, self.impose, self.rep = chemin, corps, web, impose, None
        self.headers = {"Content-Type": "application/json"}
        if entete:
            self.headers["X-Requested-With"] = "demandes"
        if essai:
            self.headers["X-Essai-Navigateur"] = "1"

    def exiger_web(self):
        if not self.web:
            self.rep = (401, {})
        return self.web

    def profil_impose(self):
        return self.impose

    def origine_ok(self):
        return True

    def corps_json(self, brut=False):
        return self.corps

    def envoyer(self, code, d, *a, **k):
        self.rep = (code, d)


import accueil, assistant, gestes  # noqa: E402


def appel(ch, corps=None, **k):
    h = H(ch, corps, **k)
    return h.rep if gestes.route(h, "GET" if corps is None else "POST", ch.split("?")[0]) else None


def fichiers(d):
    try:
        return sorted(os.listdir(d + "/decisions"))
    except OSError:
        return []


G = "/w/gouts/geste"
try:
    verifier("aucune fiche : listes vides", appel("/w/gouts") == (200, {"ok": True, "ecartes": [], "voulus": []}), appel("/w/gouts"))
    for m in ("", "[]", "3", '{"titres": 4, "genres": {"ecartes": {"a": 1}}, "genere": "hier"}', '{"titres": {"ecartes": [1, null, {"cle": 4}, {"cle": "../x"}]}}'):
        ecrire(GO + "/parent.json", m)
        r = appel("/w/gouts")
        verifier("fiche abîmée (%s) : 200" % m[:20], r[0] == 200 and not r[1]["ecartes"], r)
    ecrire(GO + "/parent.json", {"genere": time.time() - 100, "genres": {"ecartes": [{"valeur": "Drame", "nom": "Drame", "quand": 1798000000, "phrase": "Tu as dit : pas pour moi, le 23 décembre"}], "voulus": []}})
    # ---- gestes
    r = appel(G, {"sorte": "titre", "cle": "film-1", "geste": "pas_pour_moi", "raison": "trop long\n"})
    d = json.load(open(GO + "/decisions/" + fichiers(GO)[0]))
    verifier("un fichier par geste, forme du contrat", len(fichiers(GO)) == 1 and d["sorte"] == "titre" and d["cle"] == "film-1" and d["geste"] == "pas_pour_moi" and d["profil"] == "parent" and isinstance(d["quand"], int), d)
    verifier("message clair avec le nom du titre", r[1]["message"] == "« Alpha » ne te sera plus proposé.", r)
    verifier("même masque que « Pas intéressé »", VU.L[-1][:4] == ("parent", "suggestions", "movie", 1) and VU.L[-1][-1] is False, VU.L)
    L = appel("/w/gouts")[1]["ecartes"]
    verifier("visible tout de suite, avec les choix d'avant", [x["nom"] for x in L] == ["Alpha", "Drame"], L)
    appel(G, {"sorte": "genre", "valeur": "HORREUR", "geste": "pas_pour_moi"})
    appel(G, {"sorte": "personne", "valeur": "Bob Essai", "geste": "plus_comme_ca"})
    s = appel("/w/gouts/sujets?type=movie&tmdb=1")[1]
    verifier("sujets d'un titre : état, genres, réalisation d'abord", s["titre"]["etat"] == "ecarte" and [x["valeur"] for x in s["genres"]] == ["Action"]
             and [(x["valeur"], x["etat"]) for x in s["personnes"]] == [("Bob Essai", "voulu"), ("Anna Essai", "")], s)
    # ---- effets
    f = assistant._fiche_gouts("parent")
    c = assistant.catalogue_criteres()
    r = assistant.CRIT.chercher("un film d'action", c["items"], c["lexique"], "parent", None, gouts=f)
    verifier("recherche : titre écarté absent, genre écarté en dernier", [x["cle"] for x in r["items"]] == ["film-3", "film-2"], [x["cle"] for x in r["items"]])
    r = assistant.CRIT.chercher("un film d'horreur", c["items"], c["lexique"], "parent", None, gouts=f)
    verifier("genre écarté mais demandé : servi", [x["cle"] for x in r["items"]] == ["film-2"], r["items"])
    verifier("profil Enfants : recherche inchangée", assistant._fiche_gouts("enfants") is None)
    ecrire(F + "/pour-toi.json", {"profils": {"parent": {"rayons": [{"id": "a", "titre": "A", "raison": "B", "titres": [{"cle": "film-1", "titre": "Alpha"}, {"cle": "film-3", "titre": "Gamma"}]}]}}})
    r = accueil.pour_toi("parent")
    verifier("« Pour toi » : titre écarté retiré", [x["tmdb"] for x in r[0]["items"]] == [3] if r else False, r)
    n = len(fichiers(GO))
    r = appel(G, {"sorte": "titre", "cle": "film-1", "geste": "annuler"})
    verifier("annuler : nouveau fichier, rien d'effacé, titre remis", len(fichiers(GO)) == n + 1 and "Alpha" not in [x["nom"] for x in appel("/w/gouts")[1]["ecartes"]] and VU.L[-1][-1] is True)
    # ---- refus
    n = len(fichiers(GO))
    mauvais = ([], "x", {}, {"sorte": "titre", "cle": "../../x", "geste": "pas_pour_moi"}, {"sorte": "titre", "cle": "film-0", "geste": "annuler"}, {"sorte": "genre", "valeur": "Cuisine", "geste": "pas_pour_moi"},
               {"sorte": "personne", "valeur": 4, "geste": "pas_pour_moi"}, {"sorte": "genre", "valeur": "Action", "geste": "supprimer"}, {"sorte": ["genre"], "geste": "annuler"} if False else {"sorte": "autre", "geste": "annuler"})
    verifier("demandes invalides : 400, rien d'écrit", all(appel(G, m)[0] == 400 for m in mauvais) and len(fichiers(GO)) == n)
    verifier("essai de navigateur : rien d'écrit", appel(G, {"sorte": "genre", "valeur": "Action", "geste": "pas_pour_moi"}, essai=True)[1]["simule"] and len(fichiers(GO)) == n)
    verifier("sans l'en-tête de la page : refusé", appel(G, {"sorte": "genre", "valeur": "Action", "geste": "pas_pour_moi"}, entete=False)[0] == 403)
    verifier("profil Enfants : refusé", appel(G, {"sorte": "genre", "valeur": "Action", "geste": "pas_pour_moi"}, impose="enfants")[0] == 403 and len(fichiers(GO)) == n)
    verifier("sujets : paramètres aberrants refusés", appel("/w/gouts/sujets?type=x&tmdb=1")[0] == 400 and appel("/w/gouts/sujets?type=tv&tmdb=a")[0] == 400)
    # ---- branchement
    R = lambda n: open(os.path.join(APP, n), encoding="utf-8").read()
    s = R("serveur.py")
    verifier("branchement", "import gestes" in s and s.count("gestes.route(") == 2 and "/gestes.js" in R("page.html") and "data-ge-ouvrir" in R("affiche.js") and "goutsOuvrir" in R("vus.js"))
    verifier("les trois recherches par critères reçoivent les goûts", R("assistant.py").count("gouts=_fiche_gouts(") == 2 and "gouts=a_._fiche_gouts(" in R("portail.py"))
    verifier("saison suivante : ni proposition, ni route, ni geste", all("saison-suivante" not in R(n) and "goutsSuites" not in R(n) for n in ("gestes.py", "gestes.js", "accueil.py", "accueil.js", "serveur.py")))
finally:
    shutil.rmtree(D, ignore_errors=True)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
