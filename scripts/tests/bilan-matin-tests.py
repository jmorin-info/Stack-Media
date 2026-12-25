#!/usr/bin/env python3
"""Tests hors ligne du chantier bilan-matin-20261223 (série « bilan-matin » des tests de la nuit, réseau privé).

Couvre : heures calmes (scripts/nuit_calme.py), aiguillage des notifications de qualite_lib.ntfy (sujet media-nuit la nuit, rien d'envoyé :
lib_commun.ntfy est remplacé par une fonction qui note l'appel), partage du budget des indexeurs (soirée), composition du bilan du matin
(scripts/bilan-matin.py, fonction pure composer() sur des faits fabriqués), calendrier des automatismes (scripts/calendrier-automatismes.py :
lecture des horaires et détection des collisions sur des minuteries fabriquées). Aucun service réel, aucun réseau, rien d'écrit hors d'un
dossier temporaire. Code 0 si tout passe, 1 sinon.
"""
import datetime, importlib.util, os, re, sys, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, SCRIPTS + "/qualite")
sys.dont_write_bytecode = True
os.environ["NUIT_CALME"] = "1"

ECHECS, N = [], [0]


def verifier(nom, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + nom)
    if not cond:
        ECHECS.append(nom)


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# ------------------------------------------------------------------ 1. heures calmes
import nuit_calme as nc
D = lambda h, m=0: datetime.datetime(2026, 12, 23, h, m)
verifier("22:59 : sujet habituel", nc.sujet(maintenant=D(22, 59)) is None)
verifier("23:00 : sujet de nuit", nc.sujet(maintenant=D(23, 0)) == "media-nuit")
verifier("03:00 : sujet de nuit", nc.sujet(maintenant=D(3)) == "media-nuit")
verifier("07:29 : sujet de nuit", nc.sujet(maintenant=D(7, 29)) == "media-nuit")
verifier("07:30 (heure du bilan) : sujet habituel", nc.sujet(maintenant=D(7, 30)) is None)
verifier("urgent la nuit : sujet habituel", nc.sujet(urgent=True, maintenant=D(3)) is None)
os.environ["NUIT_CALME"] = "0"
verifier("NUIT_CALME=0 : sujet habituel", nc.sujet(maintenant=D(3)) is None)
os.environ["NUIT_CALME"] = "1"
with tempfile.TemporaryDirectory() as t:
    ancien = nc.INTERRUPTEUR
    nc.INTERRUPTEUR = os.path.join(t, "nuit-calme.off")
    open(nc.INTERRUPTEUR, "w").close()
    verifier("interrupteur config/nuit-calme.off : sujet habituel", nc.sujet(maintenant=D(3)) is None)
    nc.INTERRUPTEUR = ancien
verifier("fin des heures calmes = heure de la minuterie du bilan (07:30)",
         "OnCalendar=*-*-* %s:00" % nc.FIN_CALME in open(SCRIPTS + "/media-bilan-matin.timer", encoding="utf-8").read())

# ------------------------------------------------------------------ 2. aiguillage de qualite_lib.ntfy (rien n'est envoyé)
import lib_commun as lc
import qualite_lib as Q
appels = []
lc.ntfy = lambda *a, **k: appels.append(k) or True
nc_heures = nc.heures_calmes
nc.heures_calmes = lambda maintenant=None: True
Q.ntfy("Remplacements de langue : nuit du 22/12", "11 remplacés", 3, "sparkles")
verifier("la nuit, qualite_lib.ntfy -> sujet media-nuit", appels and appels[-1].get("topic") == "media-nuit")
Q.ntfy("Disque presque plein", "Trident", 4, urgent=True)
verifier("la nuit, urgent=True -> sujet habituel (et « urgent » n'est pas transmis à lib_commun)", appels[-1].get("topic") is None and "urgent" not in appels[-1])
Q.ntfy("X", "Y", 3, topic="autre")
verifier("sujet imposé par l'appelant conservé", appels[-1].get("topic") == "autre")
nc.heures_calmes = lambda maintenant=None: False
Q.ntfy("Meilleure qualité : Dune", "ok", 3)
verifier("le jour, qualite_lib.ntfy -> sujet habituel", appels[-1].get("topic") is None)
nc.heures_calmes = nc_heures

# ------------------------------------------------------------------ 3. partage du budget des indexeurs
verifier("budget de fond 100/h à 20:00 (soirée réservée aux demandes)", Q.plafond_fond(D(20)) == 100)
verifier("budget de fond 100/h à 17:00", Q.plafond_fond(D(17)) == 100)
verifier("budget de fond 150/h à 23:00", Q.plafond_fond(D(23)) == 150)
verifier("budget de fond 150/h à 03:00", Q.plafond_fond(D(3)) == 150)
verifier("réserve des demandes le soir >= 170/h", Q.BUDGET_INTERACTIF - Q.BUDGET_FOND_SOIR >= 170)

# ------------------------------------------------------------------ 4. composition du bilan (faits fabriqués)
B = charger("bilan_matin", SCRIPTS + "/bilan-matin.py")
t0 = datetime.datetime(2026, 12, 22, 21).timestamp()


def faits(**k):
    d = {"debut": t0, "fin": t0 + 10.5 * 3600, "erreurs": [],
         "messages": [{"time": t0 + 5 * 3600, "title": "Sur le disque : Attack on Titan", "message": "89 épisode(s) rapatrié(s), 0 en échec ou refusé(s).",
                       "tags": [], "topic": "media-nuit"},
                      {"time": t0 + 6 * 3600, "title": "2 points à voir", "tags": ["à voir", "regroupé"], "topic": "media-nuit",
                       "message": "• Grey's Anatomy S23E01-E06 (3 episodes) : version de repli : Aucune version conforme\n• Santé des fichiers : 114 nouveaux : désynchronisés"},
                      {"time": t0 + 9 * 3600, "title": "Échec : restauration-essai", "message": "L'unité a échoué", "tags": ["problème"], "topic": "media"}],
         "arr": {"films": [(1, "Dune")], "films_ameliores": [(774, "My Cousin Rachel")],
                 "episodes": {(5, 1, "Lost"): {1, 2, 3}}, "episodes_ameliores": {(9, 2, "Game of Thrones"): {7, 8}, (72, 1, "Iron Fist"): {11}}},
         "langue": {"faits": [{"cle": "film:774", "titre": "My Cousin Rachel", "statut": "fait"}, {"cle": "film:720", "statut": "fait"},
                              {"cle": "serie:72:1", "titre": "Iron Fist S01", "statut": "fait"}],
                    "annules": [{"titre": "The Innocent S01", "message": "vérification en échec : durée 51 min au lieu de 45 min"}], "a_part": [],
                    "tuile": {"v1": "11 / 113", "v2": "3 / 55", "arret": None}},
         "sante": {"tests": (18, 0, []), "sauvegarde_age_h": 3.0, "test_sauvegarde": "ok",
                   "restaurations": [(t0 + 8.9 * 3600, False), (t0 + 11.4 * 3600, True)], "pool": (25, 9000.0), "trident": (95, 1062.0),
                   "controle": {"controles": [{"nom": "Conteneurs", "ok": True, "detail": "19 en marche", "grave": True}]}, "unites_ko": []}}
    d.update(k)
    return d


b = B.composer(faits())
txt = b["texte"]
print("--- bilan fabriqué ---\n" + txt + "\n---")
verifier("tout va bien : « Rien à faire », catégorie rapport (priorité 2), bouton vers la PWA",
         txt.rstrip().splitlines()[-2 if "repris ici" in txt else -1] == "Rien à faire." and b["categorie"] == "nuit" and b["lien"].startswith(lc.PWA_PUBLIC))
verifier("titre reconnu par la table des familles (rapports)", lc.famille(b["titre"]) is not None and lc.famille(b["titre"])[0] == "rapports")
verifier("arrivées : 1 film et 3 épisodes", "1 film (Dune)" in txt and "3 épisodes (Lost)" in txt)
verifier("copie sur le disque, avec élision", "89 épisodes d'Attack on Titan copiés sur le disque" in txt)
verifier("remplacements : 2 films et 1 saison, avancement", "2 films et 1 saison remplacés" in txt and "11 / 113" in txt)
verifier("meilleures versions hors remplacements de langue (Iron Fist S01 exclu)", "Meilleures versions : 2 épisodes (Game of Thrones)" in txt)
verifier("repli lu dans un message regroupé", "Versions de repli prises : 1 (Grey's Anatomy S23E01-E06)" in txt)
verifier("annulé tout seul : titre et raison courte", "The Innocent S01 (durée des épisodes différente)" in txt)
verifier("restauration : en échec puis réussie", re.search(r"essai de restauration en échec à \d\d:\d\d puis réussi à \d\d:\d\d", txt) is not None)
verifier("santé : disques et conteneurs", "Trident 95 %" in txt and "pool 25 %" in txt and "19 conteneurs en marche" in txt)
verifier("messages de la nuit comptés", "2 messages de la nuit repris ici" in txt)
verifier("aucun nom d'unité ni de script", not re.search(r"media-|\.service|\.py|\.sh\b|systemd", txt))
verifier("aucun émoji", not any(ord(c) >= 0x2190 and c not in "…•" for c in txt + b["titre"]))
verifier("court : 12 lignes au plus", len(txt.splitlines()) <= 12)

b = B.composer(faits(sante=dict(faits()["sante"], trident=(99, 30.0), unites_ko=["media-sauvegarde.service"], tests=(18, 2, ["vus", "notes"]))))
verifier("problèmes : UNE seule action, la plus importante (disque presque plein)",
         b["texte"].count("À regarder") == 1 and "Trident est presque plein" in b["texte"] and b["categorie"] == "avoir")
verifier("problèmes : bouton vers la page d'accueil (tuiles Santé)", b["lien"] == lc.HOMEPAGE_PUBLIC)
b = B.composer(faits(sante=dict(faits()["sante"], unites_ko=["media-sauvegarde.service"])))
verifier("unité en échec : dite en langage simple", "À regarder : la sauvegarde en échec." in b["texte"])
# nuit-suites-20261223 : messages de Sonarr / Radarr eux-mêmes (connexion ntfy, sujet media-nuit la nuit : scripts/arr-ntfy-nuit.py)
mi = [{"time": t0 + 7 * 3600 + i, "title": "Sonarr - Manual Interaction", "tags": ["tv"], "topic": "media-nuit",
       "message": "Game of Thrones - %dx01x02 - The North Remembers + The Night Lands [Bluray-1080p]" % s} for i, s in enumerate((2, 3, 5, 6))]
sante_mi = [{"time": t0 + 8 * 3600, "title": "Radarr - Health Issue", "tags": ["movie_camera"], "topic": "media-nuit", "message": "Indexer unavailable"}]
b = B.composer(faits(messages=faits()["messages"] + mi + sante_mi))
verifier("Sonarr « Manual Interaction » de la nuit : à regarder (série nommée une fois, 4 arrivées, sans nom d'outil ; notifs-20261223)",
         "À regarder : Game of Thrones : 4 arrivées bloquées avant la médiathèque, à trancher à ton retour." in b["texte"] and b["categorie"] == "avoir"
         and "Sonarr" not in b["texte"])
verifier("Radarr « Health Issue » de la nuit : à voir sans urgence (notifs-20261223 : sans nom d'outil)",
         "le gestionnaire de films signale un problème" in b["texte"] and "Radarr" not in b["texte"])
verifier("messages de Sonarr / Radarr comptés dans la nuit", "7 messages de la nuit repris ici" in b["texte"])
b = B.composer(faits(messages=faits()["messages"] + mi[:1], sante=dict(faits()["sante"], unites_ko=["media-sauvegarde.service"])))
verifier("action plus urgente : l'import à la main reste dit (à voir sans urgence)",
         "À regarder : la sauvegarde en échec." in b["texte"] and "Game of Thrones : 1 arrivée bloquée avant la médiathèque" in b["texte"])
diun = [{"time": t0 + 6.5 * 3600, "title": "Nouvelle version : binwiederhier/ntfy v2.39.0", "tags": ["mise à jour"], "topic": "media", "message": "…"},
        {"time": t0 + 6.5 * 3600 + 4, "title": "Nouvelle version : cleanuparr/cleanuparr 2.11.5", "tags": ["mise à jour"], "topic": "media", "message": "…"}]
b = B.composer(faits(messages=faits()["messages"] + diun))
verifier("Diun : mises à jour d'images = machinerie, absentes du bilan (notifs-20261223)", "versions d'images" not in b["texte"] and "ntfy" not in b["texte"])
# qualite-decisions-20261224 : garde d'espace des remplacements « meilleure version » : une ligne claire, aucune action ni notification à part
b = B.composer(faits(sante=dict(faits()["sante"], garde_espace={"quand": t0 + 3 * 3600, "libre_go": 280, "seuil_go": 300})))
verifier("garde d'espace : une ligne claire (Go libres et seuil), sans « À regarder »",
         "Remplacements « meilleure version » suspendus cette nuit : le Trident n'avait que 280 Go libres (seuil 300 Go)." in b["texte"]
         and "À regarder" not in b["texte"])
verifier("garde d'espace : rien quand elle n'a pas bloqué", "suspendus" not in B.composer(faits())["texte"])
# qualite-decisions-20261224 : rythme des remplacements (3 par nuit de 12:00 à 12:00) et garde d'espace, sur données fabriquées
import sqlite3
verifier("nuit : vendredi 21:00 et samedi 03:10 sont la même nuit",
         Q.debut_nuit(datetime.datetime(2026, 12, 25, 21, 0)) == Q.debut_nuit(datetime.datetime(2026, 12, 26, 3, 10)) == datetime.datetime(2026, 12, 25, 12, 0))
_db = sqlite3.connect(":memory:")
_db.execute("CREATE TABLE remplacements(date TEXT, statut TEXT)")
_db.executemany("INSERT INTO remplacements VALUES (?,?)", [("2026-12-25 11:59:00", "ok"), ("2026-12-25 21:05:00", "ok"),
                                                             ("2026-12-26 03:12:00", "grabbed"), ("2026-12-26 03:20:00", "annule")])
verifier("remplacements de la nuit : annulés et nuit d'avant exclus", Q.remplacements_nuit(_db, datetime.datetime(2026, 12, 26, 4, 0)) == 2)
with tempfile.TemporaryDirectory() as t:
    _anc = (Q.TRIDENT, Q.RYTHME, Q.RYTHME_ETAT)
    Q.TRIDENT, Q.RYTHME, Q.RYTHME_ETAT = t + "/pas-monte", t + "/rythme.json", t + "/rythme-etat.json"
    verifier("réglages par défaut : 3 par nuit, 300 Go", Q.rythme() == {"par_nuit": 3, "trident_libre_min_go": 300})
    open(Q.RYTHME, "w").write('{"trident_libre_min_go": 500}')
    ok_, libre_, seuil_ = Q.garde_espace_trident("test")
    verifier("Trident non monté : aucun remplacement, seuil réglable lu", not ok_ and seuil_ == 500)
    e_ = __import__("json").load(open(Q.RYTHME_ETAT))
    verifier("blocage noté pour le bilan du matin", e_["bloque"] and e_["dernier_blocage"]["seuil_go"] == 500)
    Q.TRIDENT = t                                        # dossier ordinaire : pas un point de montage -> refus aussi (prudence)
    verifier("dossier non monté refusé", not Q.garde_espace_trident("test", ecrire=False)[0])
    Q.TRIDENT, Q.RYTHME, Q.RYTHME_ETAT = _anc
b = B.composer(faits(arr=None, messages=[], erreurs=["arr : URLError"]))
verifier("historique illisible : dit sans planter", "illisible" in b["texte"] and "Lecture incomplète" in b["texte"])

# ------------------------------------------------------------------ 5. calendrier des automatismes
C = charger("calendrier", SCRIPTS + "/calendrier-automatismes.py")
lundi = datetime.datetime(2026, 12, 28)
verifier("horaire hebdomadaire : 1 passage", len(C.occurrences("Fri *-*-* 22:15:00", lundi)) == 1)
verifier("toutes les 2 h à :47 : 84 passages", len(C.occurrences("*-*-* 00/2:47:00", lundi)) == 84)
verifier("plage 06..22 à :15 : 119 passages", len(C.occurrences("*-*-* 06..22:15:00", lundi)) == 119)
verifier("deux jours (mer, jeu)", len(C.occurrences("Wed,Thu *-*-* 06:30:00", lundi)) == 2)


def m(nom, cal, res, alea=0):
    return {"nom": nom, "service": "media-%s.service" % nom, "calendrier": cal, "alea_s": alea, "ressources": res.split(), "debut": "", "fin": ""}


runs = {"media-a.service": [(0, 3600, False)], "media-b.service": [(0, 1800, False)], "media-c.service": [(0, 1800, False)],
        "media-d.service": [(0, 20, False)]}
M = [m("a", ["*-*-* 01:00:00"], "indexeurs"), m("b", ["*-*-* 01:30:00"], "indexeurs"), m("c", ["*-*-* 01:30:00"], "box"),
     m("d", ["*-*-* 01:10:00"], "indexeurs")]
col = C.collisions(M, runs, lundi)
verifier("collision détectée (indexeurs, tous les jours)", any(r["a"] == "a" and r["b"] == "b" and r["jours"] == "tous" for r in col))
verifier("pas de collision sans ressource commune", not any({r["a"], r["b"]} == {"a", "c"} for r in col))
verifier("tâche de moins d'une minute ignorée", not any("d" in (r["a"], r["b"]) for r in col))

# nuit-suites-20261223 : la bascule du sujet ntfy de Sonarr / Radarr passe exactement au début et à la fin des heures calmes
cal = re.search(r"^OnCalendar=(.+)$", open(SCRIPTS + "/media-arr-ntfy-nuit.timer").read(), re.M).group(1)
heures = {datetime.datetime.fromtimestamp(t).strftime("%H:%M") for t in C.occurrences(cal, lundi)}
verifier("bascule Sonarr / Radarr à %s et à %s (minuterie media-arr-ntfy-nuit)" % (nc.DEBUT_CALME, nc.FIN_CALME),
         nc.DEBUT_CALME in heures and nc.FIN_CALME in heures)

# environnement-20261225 : le journal des échecs des unités n'entre au bilan que s'il reste un échec non corrigé ni attendu (24 h)
import json as _json, time as _time
with tempfile.TemporaryDirectory() as t:
    f, now = os.path.join(t, "erreurs.json"), _time.time()
    def ej(groupes, quand=None):
        _json.dump({"quand": quand or now, "ligne_bilan": "Échecs des tâches (24 h) : x", "groupes": groupes}, open(f, "w"))
        return B.erreurs_unites(now, f)
    g = lambda st, age=3600, cl="tache": {"unite": "media-x.service", "classe": cl, "statut": st, "dernier": now - age}
    verifier("erreurs des unités : échec non corrigé -> ligne", ej([g("corrigé"), g("non corrigé")]) == "Échecs des tâches (24 h) : x")
    verifier("erreurs des unités : expliquées ou attendues -> rien", ej([g("corrigé"), g("attendu"), g("repassé au vert")]) is None)
    verifier("erreurs des unités : essai (classe essai) -> rien", ej([g("non corrigé", cl="essai")]) is None)
    verifier("erreurs des unités : non corrigé de plus de 24 h -> rien", ej([g("non corrigé", age=90000)]) is None)
    verifier("erreurs des unités : journal de plus de 30 h -> rien", ej([g("non corrigé")], quand=now - 31 * 3600) is None)
    verifier("erreurs des unités : journal absent -> rien", B.erreurs_unites(now, os.path.join(t, "absent.json")) is None)

print("=> %d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
