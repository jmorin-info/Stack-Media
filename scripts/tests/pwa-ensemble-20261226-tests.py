#!/usr/bin/env python3
"""pwa-suite-20261224, lot À voir ensemble (26/12) : /w/ensemble (proposer, répondre, retirer, remettre), « Ce soir » à deux, profil Enfants.
Essai HORS LIGNE : dossier temporaire, deux profils adultes et un profil Enfants, faux gestionnaire ; aucune requête, aucune notification.
Les décisions écrites sont aussi relues par le vrai calcul de la station (scripts/fonctions/ensemble.py).
Usage : python3 -I pwa-ensemble-20261226-tests.py [DOSSIER_APP]"""
import importlib.util, json, os, shutil, sys, tempfile, threading, time, types

ICI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:400]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


D = tempfile.mkdtemp(prefix="pwa-ensemble-")
FO, DE = D + "/fonctions", D + "/ensemble/decisions"
os.makedirs(FO + "/fiches"); os.makedirs(FO + "/vus"); os.makedirs(D + "/profils")
os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=FO)
sys.dont_write_bytecode = True
sys.path.insert(0, APP)
N = [0]


def ecrire(nom, d, base=FO):
    ch = base + "/" + nom
    with open(ch, "w", encoding="utf-8") as h:
        h.write(d if isinstance(d, str) else json.dumps(d))
    N[0] += 10 ** 9
    os.utime(ch, ns=(10 ** 18 + N[0],) * 2)


def registre(*L):
    ecrire("profils.json", {"profils": [{"id": i, "nom": n, "couleur": "bleu", "enfant": e} for i, n, e in L]}, D + "/profils")
    foyer._CACHE["t"] = 0


import foyer  # noqa: E402
A1, A2 = ("parent", "Parent", False), ("alix", "Alix", False)      # le second prénom est inventé : la page doit le lire dans les profils
registre(A1, A2, ("enfants", "Enfants", True))
sys.modules["portail"] = types.SimpleNamespace(exclu=lambda *a: False, ok_enfants=lambda *a: True)
import accueil, ce_soir, ensemble, filtre_enfants, vues  # noqa: E402,F401


class H:
    def __init__(self, corps=None, essai=False, entete=True, impose=None, origine=True, web=True, chemin="/w/ensemble"):
        self.path, self.corps, self.impose, self.rep, self.o, self.web = chemin, corps, impose, None, origine, web
        self.headers = dict({"Content-Type": "application/json"}, **({"X-Requested-With": "demandes"} if entete else {}), **({"X-Essai-Navigateur": "1"} if essai else {}))

    def exiger_web(self):
        return self.web

    def profil_impose(self):
        return self.impose

    def origine_ok(self):
        return self.o

    def corps_json(self, brut=False):
        return self.corps

    def envoyer(self, code, d, *a, **k):
        self.rep = (code, d)


def appel(pid, corps=None, **k):
    foyer.COURANT.qui = pid
    h = H(corps, **k)
    ensemble.route(h, "GET" if corps is None else "POST", "/w/ensemble")
    return h.rep


def g(pid, action, tmdb, type_="movie", **k):
    return appel(pid, {"action": action, "type": type_, "tmdb": tmdb}, **k)


def L(pid, quoi):
    return [x["tmdb"] for x in appel(pid)[1][quoi]]


def quatre(pid):
    v = appel(pid)[1]
    return tuple([x["tmdb"] for x in v[q]] for q in ("recues", "envoyees", "ensemble", "reponses"))


fichiers = lambda: sorted(os.listdir(DE)) if os.path.isdir(DE) else []


def vieillir(s):
    """Recule toutes les décisions de s secondes."""
    for n in fichiers():
        x = json.load(open(DE + "/" + n))
        x["quand"] -= s
        with open(DE + "/" + n, "w") as h:
            json.dump(x, h)
    ensemble._MEMO["cle"] = None


def vider():
    shutil.rmtree(DE, ignore_errors=True)
    ensemble._MEMO["cle"] = None


R = lambda n: open(os.path.join(APP, n), encoding="utf-8").read()
VIDE = ([], [], [], [])
try:
    I = lambda t, d, genre="film", **k: dict({"cle": "%s-%d" % (genre, t), "titre": "T%d" % t, "annee": 2000, "duree_min": d, "enfants": True, "affiche": "https://image.tmdb.org/t/%d.jpg" % t}, **k)
    ecrire("fiches/index.json", {"titres": [I(1, 100), I(2, 110), I(3, 150), I(4, 45, "serie"), I(5, 80), I(6, 0)]})
    c = lambda t, src="gouts", genre="movie", raison="Aucun de vous deux ne l'a vu.": {"genre": genre, "tmdb": t, "titre": "T%d" % t, "raison": raison, "ligne": "1 h 40 · 4K", "episode": None, "source": src}
    CS = {"maj": int(time.time()) - 100, "creneaux": [{"id": "episode", "libelle": "Un épisode", "max_min": 60}, {"id": "court", "libelle": "Moins de 1 h 30", "max_min": 90},
          {"id": "deux_heures", "libelle": "2 h", "max_min": 125}, {"id": "soiree", "libelle": "Toute la soirée", "max_min": 400}],
          "groupes": [{"id": "parent", "libelle": "Parent seul", "profils": ["parent"], "enfants": False}, {"id": "parent+alix", "libelle": "Parent et Alix", "profils": ["parent", "alix"], "enfants": False},
                      {"id": "famille", "libelle": "Avec les enfants", "profils": ["parent", "alix", "enfants"], "enfants": True}],
          "propositions": {k: {"confiance": None, "creneaux": {"episode": [], "court": [c(5)], "deux_heures": [c(1), c(2)], "soiree": [c(3)]}} for k in ("parent", "parent+alix", "famille")}}
    ecrire("ce-soir.json", CS)

    print("--- lecture et noms")
    r = appel("parent")
    verifier("rien encore : quatre listes vides, dossier absent accepté", r[0] == 200 and r[1]["ok"] and quatre("parent") == VIDE, r)
    verifier("noms lus dans les profils, dans les deux sens", (r[1]["moi"]["nom"], r[1]["autre"]["nom"], appel("alix")[1]["autre"]["nom"], r[1]["groupe"]) == ("Parent", "Alix", "Parent", "parent+alix"))
    registre(A1, ("alix", "Alix B", False), ("enfants", "Enfants", True))
    verifier("nom changé dans les profils : suivi", appel("parent")[1]["autre"]["nom"] == "Alix B")
    registre(A1, A2, ("enfants", "Enfants", True))

    print("--- proposer, répondre")
    r = g("parent", "proposer", 1)
    d = json.load(open(DE + "/" + fichiers()[0]))
    verifier("une décision, exactement la forme de la station, sans fichier temporaire", len(fichiers()) == 1 and d == {"action": "ajouter", "genre": "movie", "tmdb": 1, "profil": "parent", "quand": d["quand"]}
             and isinstance(d["quand"], int), (fichiers(), d))
    verifier("geste visible tout de suite, sans la station", r[1]["ok"] and [x["tmdb"] for x in r[1]["vue"]["envoyees"]] == [1] and "Alix" in r[1]["message"], r)
    verifier("titre, année, affiche et durée viennent de l'index", (lambda x: (x["titre"], x["annee"], x["poster"], x["ligne"]))(r[1]["vue"]["envoyees"][0]) == ("T1", 2000, "https://image.tmdb.org/t/1.jpg", "Film · 2000 · 1 h 40"), r[1]["vue"]["envoyees"])
    verifier("l'autre voit la proposition", quatre("alix") == ([1], [], [], []) and appel("alix")[1]["recues"][0]["par"] == "Parent")
    n = len(fichiers())
    verifier("double toucher : une seule décision", g("parent", "proposer", 1)[1]["ok"] and len(fichiers()) == n)
    verifier("celui qui propose ne répond pas à sa place", g("parent", "oui", 1)[0] == 409 and g("parent", "non", 1)[0] == 409 and len(fichiers()) == n)
    verifier("l'autre ne retire pas la proposition sans répondre", g("alix", "retirer", 1)[0] == 409 and len(fichiers()) == n)
    r = g("alix", "oui", 1)
    verifier("oui : accepté pour les deux, proposé par Parent", r[1]["ok"] and quatre("alix") == quatre("parent") == ([], [], [1], []) and appel("alix")[1]["ensemble"][0]["par"] == "Parent", r)
    g("alix", "proposer", 2)
    r = g("parent", "non", 2)
    verifier("pas ce soir : hors des listes, réponse montrée des deux côtés", r[1]["ok"] and L("alix", "recues") == [] and L("alix", "ensemble") == [1] and L("alix", "reponses") == [2]
             and appel("alix")[1]["reponses"][0]["de_moi"] is False and appel("parent")[1]["reponses"][0]["de_moi"] is True, r)
    verifier("oui finalement", g("parent", "oui", 2)[1]["ok"] and sorted(L("alix", "ensemble")) == [1, 2] and [x["par"] for x in appel("alix")[1]["ensemble"] if x["tmdb"] == 2] == ["Alix"])
    vider()
    g("alix", "proposer", 2); g("parent", "non", 2); g("alix", "proposer", 2)
    verifier("reproposer après un refus : l'autre peut répondre de nouveau", quatre("parent") == ([2], [], [], []))
    g("parent", "non", 2); vieillir(90000)
    verifier("un jour après : le refus s'efface tout seul", quatre("parent") == quatre("alix") == VIDE)
    verifier("puis celui qui avait refusé propose : c'est une proposition, pas un oui", g("parent", "proposer", 2)[1]["ok"] and quatre("alix") == ([2], [], [], []))

    print("--- propositions croisées")
    vider()
    g("parent", "proposer", 3)
    r = g("alix", "proposer", 3)
    verifier("chacun propose le même titre : c'est oui", r[1]["ok"] and "oui" in r[1]["message"] and quatre("parent") == ([], [], [3], []), r)
    g("parent", "proposer", 1); g("alix", "proposer", 2)
    verifier("propositions croisées sur deux titres", quatre("parent") == ([2], [1], [3], []) and quatre("alix") == ([1], [2], [3], []))
    vider(); g("parent", "proposer", 1); av = len(fichiers())
    T_ = [threading.Thread(target=lambda: g("alix", "oui", 1)) for _ in range(12)]
    [t.start() for t in T_]; [t.join() for t in T_]
    verifier("12 « oui » en même temps : une seule décision", len(fichiers()) == av + 1 and quatre("parent") == ([], [], [1], []), len(fichiers()) - av)

    print("--- retrait et annulation")
    verifier("retirer un titre accepté", g("parent", "retirer", 1)[1]["ok"] and quatre("alix") == VIDE)
    verifier("l'autre ne peut pas annuler ce retrait", g("alix", "remettre", 1)[0] == 409)
    verifier("annuler juste après : l'accord des deux revient", g("parent", "remettre", 1)[1]["ok"] and quatre("alix") == ([], [], [1], []))
    g("alix", "retirer", 1); vieillir(700)
    verifier("dix minutes après : plus d'annulation ; proposer repart de zéro", g("alix", "remettre", 1)[0] == 409 and g("alix", "proposer", 1)[1]["ok"] and quatre("parent") == ([1], [], [], []))
    verifier("proposition retirée par son auteur, puis remise", g("alix", "retirer", 1)[1]["ok"] and quatre("parent") == VIDE and g("parent", "oui", 1)[0] == 409 and g("alix", "proposer", 1)[1]["ok"] and quatre("parent") == ([1], [], [], []))
    verifier("série et film de même numéro : deux titres", g("alix", "proposer", 1, "tv")[1]["ok"] and len(appel("parent")[1]["recues"]) == 2)

    print("--- fichiers abîmés, bornes, protections")
    vider(); g("parent", "proposer", 1); g("alix", "oui", 1)
    n = len(fichiers())
    MAUVAIS = ["", "[]", "4", "{", '{"action": "ajouter"}', '{"action": "ajouter", "genre": "movie", "tmdb": "x", "profil": "parent", "quand": 1}', '{"action": "retirer", "genre": "movie", "tmdb": 1, "profil": "alix", "quand": "hier"}',
               '{"action": "retirer", "genre": "movie", "tmdb": 1, "profil": ["alix"], "quand": 9999999999}', '{"action": "retirer", "genre": "movie", "tmdb": 1, "profil": "inconnu", "quand": 9999999999}', "[" * 60000, '{"a":"%s"}' % ("x" * 9000)]
    for i, m in enumerate(MAUVAIS):
        with open(DE + "/z%d.json" % i, "w") as h:
            h.write(m)
    with open(DE + "/zz.json", "wb") as h:
        h.write(b"\xff\xfe\x00")
    with open(DE + "/reste.tmp", "w") as h:
        h.write('{"action": "retirer", "genre": "movie", "tmdb": 1, "profil": "alix", "quand": 9999999999}')
    ensemble._MEMO["cle"] = None
    verifier("décisions abîmées ou d'un inconnu (%d formes) : ignorées, la liste reste" % (len(MAUVAIS) + 2), quatre("parent") == ([], [], [1], []), quatre("parent"))
    for m in ("", "[]", '{"titres": 4}', '{"titres": [1, null, {"cle": 3}, {"genre": "movie", "tmdb": 1, "titre": ["x"], "affiche": 4, "duree_min": "x"}]}'):
        ecrire("ensemble.json", m)
        verifier("ensemble.json abîmé (%s) : 200" % m[:14], appel("parent")[0] == 200 and quatre("parent") == ([], [], [1], []))
    vider(); g("parent", "proposer", 1); n = len(fichiers())
    verifier("demandes invalides : 400, rien d'écrit", all(appel("parent", x)[0] == 400 for x in ([], {}, {"action": "oui"}, {"action": "supprimer", "type": "movie", "tmdb": 1}, {"action": "proposer", "type": "x", "tmdb": 1},
             {"action": "proposer", "type": "movie", "tmdb": "../1"}, {"action": "proposer", "type": "movie", "tmdb": True}, {"action": "proposer", "type": "movie", "tmdb": -4}, {"action": ["oui"], "type": {}, "tmdb": 1e9})) and len(fichiers()) == n)
    verifier("sans l'en-tête de la page, ou d'une autre origine : refusé", g("parent", "proposer", 2, entete=False)[0] == 403 and g("parent", "proposer", 2, origine=False)[0] == 403 and len(fichiers()) == n)
    verifier("sans identification : rien n'est servi", appel("parent", web=False) is None)
    r = g("parent", "proposer", 2, essai=True)
    verifier("essai de navigateur : rien d'écrit", r[1]["ok"] and r[1]["simule"] and len(fichiers()) == n)
    ensemble.MAX_TITRES, m = 2, ensemble.MAX_TITRES
    g("parent", "proposer", 2)
    verifier("liste bornée ; on peut encore répondre", g("parent", "proposer", 3)[0] == 409 and g("alix", "oui", 2)[1]["ok"])
    ensemble.MAX_TITRES = m
    ensemble.MAX_FICHIERS, m, n = 1, ensemble.MAX_FICHIERS, len(fichiers())
    verifier("dossier plein : message clair, rien d'écrit", g("parent", "proposer", 5)[1] == {"ok": False, "message": "Pas enregistré pour l'instant. Réessaie dans un moment."} and len(fichiers()) == n)
    ensemble.MAX_FICHIERS = m
    x = os.replace
    ensemble.os.replace = lambda *a: (_ for _ in ()).throw(OSError("plein"))
    r = g("parent", "proposer", 5)
    ensemble.os.replace = x
    verifier("disque en panne : message clair, aucun reste", r[1]["ok"] is False and not [f for f in os.listdir(DE) if f.endswith(".tmp")], r)

    print("--- profil Enfants")
    n = len(fichiers())
    verifier("lecture refusée (en-tête, cookie)", appel("enfants")[1]["ok"] is False and "ensemble" not in appel("enfants")[1] and appel(None, impose="enfants")[1]["ok"] is False)
    verifier("écriture refusée", g("enfants", "proposer", 1)[0] == 403 and g("parent", "oui", 1, impose="enfants")[0] == 403 and len(fichiers()) == n)
    foyer.COURANT.qui = "enfants"
    verifier("filtre commun : réponse vide même si le module en rendait une", filtre_enfants.filtrer(H(), {"ok": True, "ensemble": [{"type": "movie", "tmdb": 1}]}) == {"ok": False, "message": "Réservé aux profils adultes."})
    registre(A1, ("enfants", "Enfants", True))
    verifier("un seul adulte : pas de liste commune", appel("parent")[1]["ok"] is False and g("parent", "proposer", 2)[0] == 403 and len(fichiers()) == n)
    registre(A1, A2, ("zoe", "Zoé", False), ("enfants", "Enfants", True))
    verifier("troisième adulte : la liste reste celle des deux premiers", appel("zoe")[1]["ok"] is False and g("zoe", "proposer", 2)[0] == 403 and appel("alix")[1]["autre"]["nom"] == "Parent")
    registre(A1, A2, ("enfants", "Enfants", True))

    print("--- « Ce soir » à deux")
    ici = {("movie", t) for t in (1, 2, 3, 5, 6)} | {("tv", 4)}
    ce_soir.chez_soi = lambda: (lambda a, b: (a, b) in ici)
    S = lambda gid="parent+alix": next(x["titres"] for x in ce_soir.ce_soir("parent", False)["groupes"] if x["id"] == gid)
    T = lambda cr, gid="parent+alix": [x["tmdb"] for x in S(gid)[cr]]
    vider()
    base = json.dumps(ce_soir.ce_soir("parent", False), sort_keys=True)
    verifier("aucune décision : « Ce soir » ne change pas", T("deux_heures") == [1, 2] and "_source" not in base)
    g("parent", "proposer", 1)
    verifier("proposition sans réponse : pas devant, et la carte le dit", T("deux_heures") == [2, 1] and S()["deux_heures"][1]["raison"] == "Proposé par Parent, en attente d'une réponse.", S()["deux_heures"])
    g("alix", "proposer", 2); g("parent", "oui", 2); g("alix", "non", 1)
    verifier("accepté par les deux : devant, avec la raison", T("deux_heures") == [2, 1] and "d'accord" in S()["deux_heures"][0]["raison"] and S()["deux_heures"][0]["ligne"] == "1 h 40 · 4K" and S()["deux_heures"][1]["raison"] == "Aucun de vous deux ne l'a vu.")
    verifier("Parent seul et « Avec les enfants » : inchangés", T("deux_heures", "parent") == T("deux_heures", "famille") == [1, 2])
    CS["propositions"]["parent+alix"]["creneaux"].update(soiree=[], deux_heures=[c(1)] )
    ecrire("ce-soir.json", CS)
    g("alix", "proposer", 3); g("parent", "oui", 3); g("parent", "proposer", 4, "tv"); g("alix", "oui", 4, "tv"); g("parent", "proposer", 6); g("alix", "oui", 6)
    verifier("accepté mais pas encore calculé : ajouté au bon temps", T("soiree") == [3] and T("deux_heures") == [2, 1] and T("episode") == [4] and T("court") == [4, 5], {k: T(k) for k in S()})
    ici -= {("movie", 3)}
    verifier("accepté mais pas chez soi : pas proposé pour ce soir, et la liste le dit", T("soiree") == [] and [x["ligne"] for x in appel("parent")[1]["ensemble"] if x["tmdb"] == 3] == ["Film · 2000 · 2 h 30 · pas encore chez vous"])
    ecrire("vus/alix.json", {"maj": int(time.time()), "films": [{"tmdb": 2, "titre": "T2", "quand": 1}], "series": []})
    verifier("déjà vu par l'un des deux : plus devant, et la liste le dit", 2 not in T("deux_heures") and [x["vu_par"] for x in appel("parent")[1]["ensemble"] if x["tmdb"] == 2] == [["Alix"]], T("deux_heures"))
    CS["propositions"]["parent+alix"]["creneaux"]["deux_heures"] = [c(1, "ensemble", raison="Sur votre liste à voir ensemble, proposé par Parent : …"), c(5)]
    ecrire("ce-soir.json", CS)
    verifier("retiré depuis le calcul de la station : l'ancienne raison disparaît", T("deux_heures") == [5], S()["deux_heures"])
    ensemble._etats, x = (lambda: 1 / 0), ensemble._etats
    verifier("panne de la liste : « Ce soir » reste servi", T("deux_heures") == [1, 5])
    ensemble._etats = x

    print("--- relecture par la station")
    sf = os.path.join(ICI, "..", "fonctions")
    sys.path.append(sf)
    sp = importlib.util.spec_from_file_location("ensemble_station", sf + "/ensemble.py")
    ST = importlib.util.module_from_spec(sp); sp.loader.exec_module(ST)
    ST.DOSSIER = DE
    vider()
    g("parent", "proposer", 1); g("alix", "oui", 1); g("alix", "proposer", 2); g("parent", "non", 2); g("alix", "proposer", 3); g("alix", "retirer", 3); g("parent", "proposer", 5); g("alix", "oui", 5); g("alix", "retirer", 5)
    Dn = types.SimpleNamespace(adultes=[{"id": "parent", "nom": "Parent"}, {"id": "alix", "nom": "Alix"}], profils=[{"id": "parent", "nom": "Parent"}, {"id": "alix", "nom": "Alix"}], auj=__import__("datetime").date.today(),
                               vus=types.SimpleNamespace(vu=lambda *a: False, par={}), film=lambda t: {"titre": "T%d" % t, "annee": 2000, "affiche": None, "duree_min": 100, "enfants": False, "possede": True})
    s = ST.calculer(Dn)["titres"]
    verifier("la station lit la même liste : seul le titre accepté, proposé par Parent", [(x["tmdb"], x["propose_par"]["nom"]) for x in s] == [(1, "Parent")] == [(x["tmdb"], x["par"]) for x in appel("parent")[1]["ensemble"]], s)
    g("alix", "proposer", 6); g("parent", "proposer", 7)                 # lot ensemble2 : la station distingue proposition et accord, comme la page
    s = {x["tmdb"]: (x["etat"], x["attend"]) for x in ST.calculer(Dn)["titres"]}
    v = appel("parent")[1]
    verifier("la station dit qui doit répondre, comme la page (reçues de Parent, envoyées par Parent)", s == {1: ("accepte", None), 6: ("propose", "parent"), 7: ("propose", "alix")}
             and [x["tmdb"] for x in v["recues"]] == [6] and [x["tmdb"] for x in v["envoyees"]] == [7] and [x["tmdb"] for x in v["ensemble"]] == [1], (s, v))

    print("--- branchement et textes")
    s, p, js, sw = R("serveur.py"), R("page.html"), R("ensemble.js"), R("sw.js")
    verifier("serveur, page et cache branchés", s.count("ensemble.route(self,") == 2 and 'STATIQUES["/ensemble.js"]' in s and p.index('src="/ce_soir.js') < p.index('src="/ensemble.js') and "ensemble.js" in sw)
    verifier("aucun prénom écrit en dur dans la page ni dans le module", not any(x in js + R("ensemble.py") for x in ("Camille", "camille", "Parent")))
    verifier("fiche : rien n'est réécrit si rien ne change", 'if(r.dataset.h!==R)' in js and 'if(b.dataset.h!==h)' in js and "if(p.previousElementSibling!==b)" in js)
    verifier("aucune notification, aucune demande", not any(x in js + R("ensemble.py") for x in ("ntfy", "/w/push", "/w/action", "/w/versions", "showNotification")))
    verifier("aucun émoji", not any(ord(ch) > 0x2700 for ch in js + R("ensemble.py")))
finally:
    shutil.rmtree(D, ignore_errors=True)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
