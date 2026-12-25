#!/usr/bin/env python3
"""pwa-suite-20261224, lot Déjà vu (26/12) : /w/deja-vu (lecture d'une saga, un fichier par geste, annulation).
Essai HORS LIGNE : dossier temporaire, faux gestionnaire ; aucune requête, rien sur la télé.
Usage : python3 -I pwa-dejavu-20261226-tests.py [DOSSIER_APP]"""
import json, os, shutil, sys, tempfile, time, types

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


D = tempfile.mkdtemp(prefix="pwa-dejavu-")
SG, DE = D + "/fonctions/sagas", D + "/vus-lot/decisions"
os.makedirs(SG)
os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=D + "/fonctions")
sys.path.insert(0, APP)
sys.dont_write_bytecode = True
N = [0]


def ecrire(n, d):
    N[0] += 1
    with open(SG + "/" + n, "w", encoding="utf-8") as h:
        h.write(d if isinstance(d, str) else json.dumps(d))
    os.utime(SG + "/" + n, (time.time() - 1000 + N[0],) * 2)


class Foyer(types.ModuleType):
    pid = "parent"

    def qui(self):
        return self.pid

    def enfant(self, p):
        return p == "enfants"


FO = Foyer("foyer")
sys.modules["foyer"] = FO


class H:
    def __init__(self, chemin, corps=None, essai=False, entete=True, impose=None):
        self.path, self.corps, self.impose, self.rep = chemin, corps, impose, None
        self.headers = dict({"Content-Type": "application/json"}, **({"X-Requested-With": "demandes"} if entete else {}), **({"X-Essai-Navigateur": "1"} if essai else {}))

    def exiger_web(self):
        return True

    def profil_impose(self):
        return self.impose

    def origine_ok(self):
        return True

    def corps_json(self, brut=False):
        return self.corps

    def envoyer(self, code, d, *a, **k):
        self.rep = (code, d)


import dejavu  # noqa: E402


def appel(ch="/w/deja-vu?saga=saga-1", corps=None, **k):
    h = H(ch, corps, **k)
    dejavu.route(h, "GET" if corps is None else "POST", ch.split("?")[0])
    return h.rep


fichiers = lambda: sorted(os.listdir(DE)) if os.path.isdir(DE) else []
P = "/w/deja-vu"
try:
    verifier("saga absente : réponse claire, pas d'erreur", appel()[0] == 200 and appel()[1]["ok"] is False)
    for m in ("", "[]", "4", '{"volets": [1]}', '{"volets": {"1": 3}, "ordre_sortie": [1, null, "x"]}', '{"volets": {"1": {"titre": 4}}, "ordre_sortie": {"a": 1}}'):
        ecrire("saga-1.json", m)
        verifier("saga abîmée (%s) : 200" % m[:16], appel()[0] == 200 and appel()[1]["ok"] is False)
    v = lambda n, **k: dict({"tmdb": n, "titre": "F%d" % n, "annee": 2000 + n, "sortie": "20%02d-01-01" % n, "possede": True, "enfants": False, "vu": {"parent": False}}, **k)
    ecrire("saga-1.json", {"nom": "Saga", "ordre_sortie": [1, 2, 3, 4], "volets": {"1": v(1, vu={"parent": True}), "2": v(2), "3": v(3, possede=False, enfants=True), "4": v(4, sortie="2090-01-01")}})
    r = appel()[1]
    verifier("films sortis seulement, vus et chez toi", [(f["tmdb"], f["vu"], f["chez_toi"]) for f in r["films"]] == [(1, True, True), (2, False, True), (3, False, False)] and r["saga"]["suite"] == "F2", r)
    r = appel(P, {"saga": "saga-1", "films": [2, "3", True, -1, 2], "action": "vu"})
    d = json.load(open(DE + "/" + fichiers()[0]))
    verifier("un fichier, forme du contrat, date en nombre", len(fichiers()) == 1 and d == {"action": "vu", "profil": "parent", "films": [2], "series": [], "saga": "saga-1", "quand": d["quand"]} and isinstance(d["quand"], int), d)
    verifier("visible tout de suite", appel()[1]["films"][1]["vu"] is True)
    time.sleep(1.05)
    appel(P, {"saga": "saga-1", "films": [2], "action": "pas_vu"})
    verifier("annuler : second fichier, rien d'effacé, film remis", len(fichiers()) == 2 and appel()[1]["films"][1]["vu"] is False)
    n = len(fichiers())
    verifier("demandes invalides : 400, rien d'écrit", all(appel(P, c)[0] == 400 for c in ([], {}, {"saga": "../x", "films": [1], "action": "vu"}, {"saga": "saga-1", "films": [], "action": "vu"},
             {"saga": "saga-1", "films": [1], "action": "supprimer"}, {"saga": 4, "films": 3, "action": "vu"})) and len(fichiers()) == n)
    verifier("chemin aberrant en lecture", appel(P + "?saga=../../etat")[1]["ok"] is False)
    verifier("essai de navigateur : rien d'écrit", appel(P, {"saga": "saga-1", "films": [1], "action": "vu"}, essai=True)[1]["ok"] and len(fichiers()) == n)
    verifier("sans l'en-tête de la page : refusé", appel(P, {"saga": "saga-1", "films": [1], "action": "vu"}, entete=False)[0] == 403)
    verifier("profil Enfants : refusé", appel(P, {"saga": "saga-1", "films": [1], "action": "vu"}, impose="enfants")[0] == 403 and len(fichiers()) == n)
    R = lambda n: open(os.path.join(APP, n), encoding="utf-8").read()
    verifier("branchement", R("serveur.py").count("dejavu.route(") == 2 and "/dejavu.js" in R("page.html") and "dejaVuBouton" in R("collec.js"))
finally:
    shutil.rmtree(D, ignore_errors=True)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
