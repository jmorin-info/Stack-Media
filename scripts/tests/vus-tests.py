#!/usr/bin/env python3
"""Essais HORS LIGNE de l'état vu de la page (pwa-vus-20261222) : config/demandes/app/vus.py (file, routes, profil Enfants, état lu de Kodi) et
scripts/vus-appliquer.py (écritures sur la box) contre un FAUX Kodi local (faux-kodi-vus.py, 127.0.0.1) et une base temporaire. Jamais la vraie box :
MEDIA_STACK_RACINE pointe vers une racine temporaire avec de FAUX identifiants, VUS_HOTE vers le faux Kodi, VUS_VERROU vers un verrou temporaire.
Vérifie : rien d'écrit en simulation ; aucune écriture pendant une lecture (pause comprise), si la box a servi récemment, si KODI-VERROU est tenu par
un autre travail ; seuls playcount / lastplayed / resume sont écrits ; relecture ; vu / non vu / reprendre du début / annuler (avant et après
application) ; saison, série (bonus S00 jamais touché), film ; lecture qui démarre au milieu = arrêt, la suite plus tard ; verrou rendu ; jamais Clean ;
Enfants refusé (paramètre et cookie) ; « Mes notes » du profil seulement ; masques.
usage : python3 -I vus-tests.py"""
import importlib.util, json, os, subprocess, sys, tempfile, time
HOTE = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.abspath(os.path.join(HOTE, "..", ".."))
PORT = 18093


def charger(nom, chemin):
    sp = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(sp)
    sys.modules[nom] = m
    sp.loader.exec_module(m)
    return m


D = tempfile.mkdtemp(prefix="vus-essai-")
os.makedirs(D + "/secrets")
with open(D + "/secrets/apps.env", "w") as f:
    f.write("KODI_WEB_USER=essai\nKODI_WEB_PASSWORD=essai-factice\n")
os.environ.update(VUS_DB=D + "/vus.db", VUS_SIGNAL=D + "/vus-signal", NOTES_DB=D + "/notes.db", DEMANDES_ETAT=D + "/etat.db")
fk = charger("fkv", os.path.join(HOTE, "faux-kodi-vus.py"))
srv, ETAT = fk.demarrer(PORT)
vus = charger("vus", os.path.join(PILE, "config", "demandes", "app", "vus.py"))
notes = charger("notes", os.path.join(PILE, "config", "demandes", "app", "notes.py"))


def kodi_lecture(m, p=None):        # CTX["kodi"] du conteneur, remplacé par un appel au FAUX Kodi (lecture seule ici)
    import urllib.request
    r = urllib.request.Request("http://127.0.0.1:%d/jsonrpc" % PORT, json.dumps({"jsonrpc": "2.0", "id": 1, "method": m, "params": p or {}}).encode(),
                               {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=5)).get("result")


LOGS = []
vus.init({"log": LOGS.append, "kodi": kodi_lecture})
notes.init({"log": LOGS.append, "dispo": None})
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond)
    KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:400] if detail and not cond else ""))


def appliquer(*args):
    env = dict(os.environ, MEDIA_STACK_RACINE=D, VUS_HOTE="127.0.0.1:%d" % PORT, VUS_VERROU=D + "/KODI-VERROU", KODI_RPC_PAUSE_S="0", VUS_IDLE_S="30")
    r = subprocess.run([sys.executable, "-I", os.path.join(PILE, "scripts", "vus-appliquer.py")] + list(args or ["--appliquer"]),
                       capture_output=True, text=True, env=env, timeout=120)
    return r.stdout + r.stderr


def act(i):
    return vus.lire_action(i)


def ep(eid):
    return ETAT["episodes"][eid]


def ecr():
    return list(ETAT["ecritures"])


class FauxH:
    def __init__(self, chemin, impose=None, corps=None, csrf=True):
        self.path, self._impose, self._corps, self.rep = chemin, impose, corps, None
        self.headers = {"X-Requested-With": "demandes" if csrf else "", "Content-Type": "application/json"}

    def exiger_web(self): return True
    def profil_impose(self): return self._impose
    def origine_ok(self): return True
    def corps_json(self): return self._corps
    def envoyer(self, code, obj, *a): self.rep = (code, obj)


def get(chemin, impose=None):
    h = FauxH(chemin, impose)
    vus.route(h, "GET", chemin.split("?")[0])
    return h.rep


def post(chemin, corps, impose=None, csrf=True):
    h = FauxH(chemin, impose, corps, csrf)
    vus.route(h, "POST", chemin)
    return h.rep


print("1. lecture de l'état (Kodi en lecture seule)")
e = get("/w/vus/etat?type=tv&tmdb=2001")
verif("200, série connue de Kodi", e and e[0] == 200 and e[1]["connu"], e)
s1 = e[1]["saisons"]["1"]
verif("S01 : 3 vus sur 8", (s1["vus"], s1["total"]) == (3, 8), s1)
verif("E04 en cours à 30 %", s1["episodes"]["4"]["etat"] == "encours" and s1["episodes"]["4"]["pct"] == 30, s1["episodes"]["4"])
verif("E01 vu, E05 non vu", s1["episodes"]["1"]["etat"] == "vu" and s1["episodes"]["5"]["etat"] == "nonvu")
verif("Reprendre à S01E04 (épisode entamé)", e[1]["serie"]["prochain"]["s"] == 1 and e[1]["serie"]["prochain"]["e"] == 4, e[1]["serie"])
verif("série : 3 vus sur 12 (bonus S00 exclu)", (e[1]["serie"]["vus"], e[1]["serie"]["total"]) == (3, 12), e[1]["serie"])
f = get("/w/vus/etat?type=movie&tmdb=438631")
verif("film Dune : en cours 40 %, déjà vu", f[1]["film"]["etat"] == "encours" and f[1]["film"]["pct"] == 40 and f[1]["film"]["deja_vu"], f)
verif("phrase ménage : rien n'est supprimé, proposition seulement", "Rien n'est supprimé" in f[1]["menage"] and "jamais sans ton appui" in f[1]["menage"], f[1]["menage"])
a = get("/w/vus/etat?type=movie&tmdb=999")
verif("titre absent de Kodi : connu=false, message", a[1]["connu"] is False and "pas (encore) dans la bibliothèque" in a[1]["message"], a)
verif("aucune écriture pendant ces lectures", not ecr() and not any(m.startswith("VideoLibrary.Set") for m, _ in ETAT["appels"]))

print("2. profil Enfants : aucun accès à l'état vu")
for chemin, imp, nom in (("/w/vus/etat?type=tv&tmdb=2001&profil=enfants", None, "paramètre"), ("/w/vus/etat?type=tv&tmdb=2001", "enfants", "cookie Enfants"),
                         ("/w/vus/etat?type=tv&tmdb=2001&profil=parent", "enfants", "cookie Enfants + profil=parent")):
    r = get(chemin, imp)
    verif("GET état refusé (%s) : 403" % nom, r[0] == 403 and r[1]["refuse"], r)
r = post("/w/vus/marquer", {"type": "tv", "tmdb": 2001, "portee": "episode", "saison": 1, "episode": 5, "action": "vu", "profil": "enfants"})
verif("POST marquer refusé (profil Enfants)", r[0] == 403, r)
r = post("/w/vus/marquer", {"type": "tv", "tmdb": 2001, "portee": "episode", "saison": 1, "episode": 5, "action": "vu"}, impose="enfants")
verif("POST marquer refusé (cookie Enfants)", r[0] == 403, r)
r = post("/w/vus/annuler", {"id": 1}, impose="enfants")
verif("POST annuler refusé (cookie Enfants)", r[0] == 403, r)
verif("rien en file", not vus.en_attente())
r = post("/w/vus/marquer", {"type": "tv", "tmdb": 2001, "portee": "episode", "saison": 1, "episode": 5, "action": "vu"}, csrf=False)
verif("sans en-tête anti-CSRF : 403", r[0] == 403, r)
r = post("/w/vus/marquer", {"type": "tv", "tmdb": 2001, "portee": "film", "action": "vu"})
verif("portée incohérente (film sur une série) : 400", r[0] == 400, r)

print("3. file : marquer un épisode vu, en attente pendant une lecture (pause comprise)")
r = post("/w/vus/marquer", {"type": "tv", "tmdb": 2001, "portee": "episode", "saison": 1, "episode": 5, "action": "vu", "titre": "Nocturne"})
verif("en file, réponse « en attente »", r[0] == 200 and r[1]["attente"] and "jamais pendant une lecture" in r[1]["message"], r)
i5 = r[1]["id"]
verif("signal écrit pour réveiller la station", os.path.exists(D + "/vus-signal"))
e = get("/w/vus/etat?type=tv&tmdb=2001")
verif("la page voit E05 « en attente : vu »", e[1]["saisons"]["1"]["episodes"]["5"].get("attente") == "vu" and len(e[1]["attente"]) == 1, e[1]["attente"])
out = appliquer("--simuler")
verif("--simuler : rien écrit, action toujours en attente", not ecr() and act(i5)["etat"] == "attente" and "S01E05" in out, out)
ETAT["joueur"] = {"type": "video", "pause": True}
out = appliquer()
verif("pause = lecture : aucune écriture", not ecr() and act(i5)["etat"] == "attente", out)
verif("message « lecture en cours » pour la page", "lecture en cours" in act(i5)["message"], act(i5)["message"])
ETAT["joueur"] = None
ETAT["idle"] = False
out = appliquer()
verif("télécommande utilisée il y a peu : aucune écriture", not ecr() and act(i5)["etat"] == "attente", out)
ETAT["idle"] = True
open(D + "/KODI-VERROU", "w").write("enchainement-episodes pid 1 (autre agent)\n")
out = appliquer()
verif("KODI-VERROU d'un autre travail : aucune écriture, verrou laissé", not ecr() and act(i5)["etat"] == "attente" and open(D + "/KODI-VERROU").read().startswith("enchainement"), out)
verif("message « box occupée par une autre tâche »", "autre tâche" in act(i5)["message"], act(i5)["message"])
os.remove(D + "/KODI-VERROU")
out = appliquer()
w = ecr()
verif("box libre : une écriture", len(w) == 1 and act(i5)["etat"] == "faite", (w, out))
verif("champs écrits : episodeid + playcount, lastplayed, resume SEULS", w and set(w[0]) == {"episodeid", "playcount", "lastplayed", "resume"} and w[0]["episodeid"] == 105, w)
verif("E05 vu dans Kodi, reprise nulle", ep(105)["playcount"] == 1 and ep(105)["resume"]["position"] == 0 and ep(105)["lastplayed"], ep(105))
verif("relecture faite (GetEpisodeDetails)", any(m == "VideoLibrary.GetEpisodeDetails" for m, _ in ETAT["appels"]))
verif("verrou rendu", not os.path.exists(D + "/KODI-VERROU"))
verif("état d'avant relevé pour « Annuler »", json.loads(act(i5)["avant"])["105"]["playcount"] == 0, act(i5)["avant"])
e = get("/w/vus/etat?type=tv&tmdb=2001")
verif("la page annonce le résultat (terminées)", any(x["id"] == i5 and x["etat"] == "faite" for x in e[1]["terminees"]), e[1]["terminees"])

print("4. Annuler : après application (remise de l'avant) et avant application (rien écrit)")
r = post("/w/vus/annuler", {"id": i5})
verif("annuler après application : remise en file", r[1]["ok"] and r[1]["id"], r)
appliquer()
verif("E05 revenu non vu (playcount 0, lastplayed vide)", ep(105)["playcount"] == 0 and ep(105)["lastplayed"] == "", ep(105))
n0 = len(ecr())
r = post("/w/vus/marquer", {"type": "tv", "tmdb": 2001, "portee": "episode", "saison": 1, "episode": 6, "action": "vu"})
r2 = post("/w/vus/annuler", {"id": r[1]["id"]})
appliquer()
verif("annulé avant application : aucune écriture", r2[1]["ok"] and len(ecr()) == n0 and act(r[1]["id"])["etat"] == "annulee", (r2, act(r[1]["id"])))
r = post("/w/vus/marquer", {"type": "tv", "tmdb": 2001, "portee": "episode", "saison": 1, "episode": 6, "action": "vu"})
r2 = post("/w/vus/marquer", {"type": "tv", "tmdb": 2001, "portee": "episode", "saison": 1, "episode": 6, "action": "nonvu"})
verif("deux choix sur la même cible : le premier est remplacé", act(r[1]["id"])["etat"] == "remplacee", act(r[1]["id"]))
appliquer()
verif("… et rien à écrire (E06 déjà non vu)", len(ecr()) == n0 and act(r2[1]["id"])["etat"] == "faite" and "rien à changer" in act(r2[1]["id"])["message"], act(r2[1]["id"]))

print("5. reprendre du début, saison, série, film")
r = post("/w/vus/marquer", {"type": "tv", "tmdb": 2001, "portee": "episode", "saison": 1, "episode": 4, "action": "debut"})
appliquer()
verif("E04 : point de reprise effacé, playcount inchangé", ep(104)["resume"]["position"] == 0 and ep(104)["playcount"] == 0 and set(ecr()[-1]) == {"episodeid", "resume"}, ecr()[-1:])
e = get("/w/vus/etat?type=tv&tmdb=2001")
verif("Reprendre passe à « prochain non vu » : S01E04", e[1]["serie"]["prochain"] == {"s": 1, "e": 4, "titre": "Épisode 4", "pct": 0, "entame": False}, e[1]["serie"]["prochain"])
n0 = len(ecr())
r = post("/w/vus/marquer", {"type": "tv", "tmdb": 2001, "portee": "saison", "saison": 1, "action": "vu"})
appliquer()
verif("saison 1 vue : 5 écritures (E04-E08), E01-E03 déjà vus non réécrits", len(ecr()) - n0 == 5 and all(ep(100 + i)["playcount"] >= 1 for i in range(1, 9)), len(ecr()) - n0)
verif("E01 garde sa date de dernière lecture", ep(101)["lastplayed"] == "2026-12-11 21:00:00", ep(101))
e = get("/w/vus/etat?type=tv&tmdb=2001")
verif("Reprendre passe à S02E01", e[1]["serie"]["prochain"]["s"] == 2 and e[1]["serie"]["prochain"]["e"] == 1, e[1]["serie"]["prochain"])
r = post("/w/vus/annuler", {"id": r[1]["id"]})
appliquer()
verif("annuler la saison : E01-E03 vus, E04-E08 non vus comme avant", [ep(100 + i)["playcount"] for i in range(1, 9)] == [1, 1, 1, 0, 0, 0, 0, 0], [ep(100 + i)["playcount"] for i in range(1, 9)])
n0 = len(ecr())
r = post("/w/vus/marquer", {"type": "tv", "tmdb": 2001, "portee": "serie", "action": "vu"})
appliquer()
verif("série entière vue : 9 écritures (S01E04-08 + S02), bonus S00 jamais touché", len(ecr()) - n0 == 9 and ep(300)["playcount"] == 0, len(ecr()) - n0)
r = post("/w/vus/marquer", {"type": "tv", "tmdb": 2001, "portee": "serie", "action": "nonvu"})
appliquer()
verif("série entière non vue", all(x["playcount"] == 0 for x in ETAT["episodes"].values()))
r = post("/w/vus/marquer", {"type": "movie", "tmdb": 133701, "portee": "film", "action": "vu"})
appliquer()
verif("film vu : SetMovieDetails movieid + 3 champs", ETAT["films"][1]["playcount"] == 1 and set(ecr()[-1]) == {"movieid", "playcount", "lastplayed", "resume"}, ecr()[-1])
post("/w/vus/annuler", {"id": r[1]["id"]})
appliquer()
verif("film : annuler = non vu comme avant", ETAT["films"][1]["playcount"] == 0 and ETAT["films"][1]["lastplayed"] == "", ETAT["films"][1])
r = post("/w/vus/marquer", {"type": "movie", "tmdb": 438631, "portee": "film", "action": "debut"})
appliquer()
verif("Dune : reprendre du début (playcount 2 et date gardés)", ETAT["films"][2]["resume"]["position"] == 0 and ETAT["films"][2]["playcount"] == 2
      and ETAT["films"][2]["lastplayed"] == "2026-11-02 20:00:00", ETAT["films"][2])
post("/w/vus/annuler", {"id": r[1]["id"]})
appliquer()
verif("Dune : annuler = point de reprise remis à 1 h", ETAT["films"][2]["resume"] == {"position": 3600.0, "total": 9000.0}, ETAT["films"][2])
r = post("/w/vus/marquer", {"type": "movie", "tmdb": 999, "portee": "film", "action": "vu"})
appliquer()
verif("film absent de Kodi : échec propre, rien écrit", act(r[1]["id"])["etat"] == "echec" and "pas dans la bibliothèque" in act(r[1]["id"])["message"], act(r[1]["id"]))

print("6. une lecture démarre au milieu d'une saison : arrêt, la suite plus tard")
n0 = len(ecr())
ETAT["lecture_apres"] = n0 + 2
r = post("/w/vus/marquer", {"type": "tv", "tmdb": 2001, "portee": "saison", "saison": 1, "action": "vu"})
out = appliquer()
verif("2 écritures puis arrêt, action toujours en attente", len(ecr()) - n0 == 2 and act(r[1]["id"])["etat"] == "attente" and "lecture a démarré" in act(r[1]["id"])["message"], out)
ETAT["joueur"] = None
ETAT["lecture_apres"] = None
appliquer()
verif("reprise au passage suivant : saison entière vue", all(ep(100 + i)["playcount"] == 1 for i in range(1, 9)) and act(r[1]["id"])["etat"] == "faite", act(r[1]["id"]))
post("/w/vus/annuler", {"id": r[1]["id"]})
appliquer()
verif("annuler : l'avant d'origine (relevé sur deux passages) est remis", all(ep(100 + i)["playcount"] == 0 for i in range(1, 9)), [ep(100 + i)["playcount"] for i in range(1, 9)])

print("7. garde-fous généraux")
noms = {m for m, _ in ETAT["appels"]}
verif("jamais VideoLibrary.Clean, Scan, profil, CEC, système", not any(("Clean" in m or "Scan" in m or "Profile" in m or "CEC" in m or m.startswith("System.")) for m in noms), noms)
verif("seules écritures : SetEpisodeDetails / SetMovieDetails", {m for m in noms if ".Set" in m} <= {"VideoLibrary.SetEpisodeDetails", "VideoLibrary.SetMovieDetails"}, noms)
verif("tous les champs écrits sont permis", all(set(x) - {"episodeid", "movieid"} <= fk.CHAMPS_PERMIS for x in ecr()))
src = open(os.path.join(PILE, "config", "demandes", "app", "vus.py"), encoding="utf-8").read()
verif("vus.py (conteneur) ne contient aucune écriture Kodi", "SetEpisodeDetails\"" not in src and "\"VideoLibrary.Set" not in src)
n = len(ETAT["appels"])
appliquer()
verif("file vide : la station n'interroge même pas la box", len(ETAT["appels"]) == n)

print("8. Mes notes et masques par profil")
notes.noter("parent", "tv", 2001, niveau="aime_pas", titre="Nocturne")
notes.noter("parent", "movie", 98, niveau="adore", titre="Gladiator")
notes.noter("enfants", "movie", 8587, niveau="aime", titre="Le Roi Lion")
r = get("/w/vus/notes?profil=parent")
verif("Parent : ses 2 notes, la plus récente d'abord", [x["tmdb"] for x in r[1]["items"]] == [98, 2001] and r[1]["items"][1]["niveau"] == "aime_pas", r)
for chemin, imp, nom in (("/w/vus/notes?profil=enfants", None, "paramètre"), ("/w/vus/notes?profil=parent", "enfants", "cookie Enfants + profil=parent")):
    r = get(chemin, imp)
    verif("Enfants (%s) : seulement sa note" % nom, [x["tmdb"] for x in r[1]["items"]] == [8587], r)
r = post("/w/vus/masquer", {"type": "tv", "tmdb": 2001, "ou": "reprendre", "titre": "Nocturne"})
verif("Retirer de Reprendre : ok", r[1]["ok"] and "rien n'est supprimé" in r[1]["message"], r)
verif("masque visible pour Parent seulement", [x["tmdb"] for x in get("/w/vus/masques")[1]["items"]] == [2001] and get("/w/vus/masques", "enfants")[1]["items"] == [])
post("/w/vus/masquer", {"type": "tv", "tmdb": 2001, "ou": "reprendre", "retirer": True})
verif("Remettre : masque retiré", get("/w/vus/masques")[1]["items"] == [])

srv.shutdown()
print("\nRésultat : %d réussis, %d en échec" % (OK, KO))
sys.exit(1 if KO else 0)
