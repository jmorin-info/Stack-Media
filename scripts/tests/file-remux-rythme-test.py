#!/usr/bin/env python3
"""Essai hors ligne (coherence-20261225, accord de jmorin du 25/12) : file des remux à 5 par nuit, 35 sur 7 jours, ne comptant que SES
envois ; toujours sous le plafond commun de la nuit (8 films, 400 Go) et la garde d'espace ; classement inchangé. Faux Radarr, faux examen
(qui passe par le vrai plafond commun comme ameliorer.traiter_film), aucune recherche, aucun réseau."""
import datetime, importlib.util, json, os, sqlite3, sys, tempfile

PILE = "/srv/media-stack"
T = tempfile.mkdtemp(prefix="file-remux-")
os.environ["PLAFOND_NUIT_ETAT"] = T + "/plafond.json"
os.environ["PLAFOND_NUIT_CONFIG"] = T + "/plafond-config.json"
json.dump({"films": 8, "saisons": 3, "go": 400}, open(T + "/plafond-config.json", "w"))
sys.path.insert(0, PILE + "/scripts")
sys.path.insert(0, PILE + "/scripts/qualite")
ok = ko = 0


def verifier(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("  ok  " if c else "  KO  ") + nom + ("" if c else "   %s" % (detail,)))


import qualite_lib as Q  # noqa: E402
import plafond_nuit as PN  # noqa: E402
sp = importlib.util.spec_from_file_location("file_remux", PILE + "/scripts/qualite/file-remux.py")
FR = importlib.util.module_from_spec(sp); sp.loader.exec_module(FR)
A = FR.A

NUIT = datetime.datetime(2026, 12, 26, 3, 10)
Q.maintenant = lambda: NUIT
Q.horodatage = lambda: NUIT.strftime("%Y-%m-%d %H:%M:%S")
Q.ntfy = lambda *a, **k: True
Q.budget_requetes = lambda *a, **k: (True, "")
Q.grabs_derniere_heure = lambda r: {}
Q.bientot = lambda f: {}
Q.rang_bientot = lambda b, i: 0
A.tickets_actifs = lambda: False
A.ecrire_ticket = lambda t: None
FR.L = lambda m: None
FR.subprocess.run = lambda *a, **k: type("R", (), {"returncode": 1})()
FR.time.sleep = lambda s: None
GARDE = {"ok": True}
Q.garde_espace_remplacement = lambda *a, **k: (GARDE["ok"], 2900.0, 600.0)
GO = {"go": 30}
ENVOYES = []


def examiner(radarr, sonarr, db, e, simuler):
    t = {"origine": "file-remux"}
    okc, rc = Q.plafond_autoriser("file-remux", "film", GO["go"] * 1e9, "qualite")     # comme ameliorer.traiter_film avant le POST /release
    if not okc:
        return t, "quota", rc
    Q.plafond_noter("file-remux", "film", GO["go"] * 1e9, e["titre"], "qualite")
    ENVOYES.append(e["id"])
    return t, "envoye", "Envoyé."


FR.examiner = examiner
radarr = lambda m, c, *a, **k: {"records": []} if c.startswith("/queue") else {}
Q.Arr = lambda n: radarr
db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE remplacements(id INTEGER PRIMARY KEY, film_id INTEGER, date TEXT, statut TEXT, detail TEXT)")
A.init_db = lambda: db


def preparer(n=10, envois=None, autres_nuit=0, plafond=None):
    ENVOYES.clear(); GARDE["ok"] = True
    FR.FILE, FR.ENVOIS = T + "/file.json", T + "/envois.jsonl"
    films = [{"id": 100 + i, "titre": "F%d" % i, "motif": "sans-perte", "etat": "attente", "prio": [4, 1, 0, 8, 1, 0.5, 4, 3, 1, 4][i % 10],
              "dernier_examen": 0, "message": "", "ajoute": "x"} for i in range(n)]
    json.dump({"films": films}, open(FR.FILE, "w"))
    with open(FR.ENVOIS, "w") as f:
        for d in envois or []:
            f.write(json.dumps({"date": d, "id": 1}) + "\n")
    db.execute("DELETE FROM remplacements")
    for i in range(autres_nuit):
        db.execute("INSERT INTO remplacements(film_id, date, statut, detail) VALUES (?, '2026-12-25 21:00:00', 'ok', 'audit')", (900 + i,))
    if os.path.exists(os.environ["PLAFOND_NUIT_ETAT"]):
        os.remove(os.environ["PLAFOND_NUIT_ETAT"])
    for i in range(plafond or 0):
        PN.noter("remplacements-langue", "film", 10, "Autre %d" % i, "defaut")
    return films


print("== 5 par nuit, ses envois seulement")
films = preparer()
FR.passage(False, 2)
verifier("dix films en attente : exactement 5 envoyés", len(ENVOYES) == 5, ENVOYES)
attendu = [f["id"] for f in sorted(films, key=lambda e: e["prio"])][:5]
verifier("classement inchangé (prio, puis ordre de la file)", ENVOYES == attendu, (ENVOYES, attendu))
verifier("cinq lignes au journal des envois de la file", sum(1 for _ in open(FR.ENVOIS)) == 5)
FR.passage(False, 2)
verifier("second passage la même nuit : aucun envoi de plus", len(ENVOYES) == 5, ENVOYES)
preparer(autres_nuit=3)
FR.passage(False, 2)
verifier("trois remplacements de l'audit cette nuit : la file en envoie quand même 5 (elle ne compte que les siens)", len(ENVOYES) == 5, ENVOYES)
preparer(envois=["2026-12-25 22:00:00"] * 2)
FR.passage(False, 2)
verifier("deux envois de la file déjà cette nuit : 3 de plus seulement", len(ENVOYES) == 3, ENVOYES)

print("== plafond commun, garde d'espace, 7 jours")
preparer(plafond=6)
FR.passage(False, 2)
verifier("plafond commun : 6 films déjà envoyés par d'autres files -> 0 (la classe « qualité » s'arrête à 5 films, réserves comprises)", len(ENVOYES) == 0, ENVOYES)
preparer(plafond=2)
FR.passage(False, 2)
verifier("plafond commun : 2 films déjà envoyés par d'autres files -> 3 seulement", len(ENVOYES) == 3, ENVOYES)
preparer(); GO["go"] = 90
FR.passage(False, 2)
verifier("plafond commun en Go : remux de 90 Go -> 2 seulement (la classe « qualité » a 260 Go : 400 moins les réserves de 60 et 80)", len(ENVOYES) == 2, ENVOYES)
GO["go"] = 30
preparer(); GARDE["ok"] = False
FR.passage(False, 2)
verifier("garde d'espace du WD refusée : aucun envoi", ENVOYES == [])
preparer(envois=["2026-12-2%d 03:15:00" % j for j in range(0, 5) for _ in range(7)][:33])
FR.passage(False, 2)
verifier("33 envois de la file sur 7 jours : 2 de plus seulement (35)", len(ENVOYES) == 2, ENVOYES)
preparer(envois=["2026-12-18 03:15:00"] * 40)
FR.passage(False, 2)
verifier("envois de plus de 7 jours : ne comptent plus", len(ENVOYES) == 5, ENVOYES)

print("== amorce du journal")
preparer(); os.remove(FR.ENVOIS)
json.dump({"films": [{"id": 1, "envoye": "2026-12-25 22:11:00", "etat": "envoye"}, {"id": 2, "etat": "attente"}]}, open(FR.FILE, "w"))
verifier("journal absent : amorcé depuis les « envoye » de la file", FR.propres_nuit() == 1, FR.propres_nuit())
verifier("constantes : 5 par nuit, 35 sur 7 jours", FR.PAR_NUIT_FILE == 5 and FR.PART_PROPRE == 35)

print("file-remux-rythme : %d vérifications, %d échec(s)" % (ok + ko, ko))
sys.exit(1 if ko else 0)
