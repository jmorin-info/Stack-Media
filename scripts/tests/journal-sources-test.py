#!/usr/bin/env python3
"""journal-sources-test.py (ia-autour-20261225, suite) : les files de qualité et les sous-titres d'épisodes DISENT leur décision.
Hors ligne : chaque passage réel est déroulé avec des doublures (Radarr, Sonarr, indexeurs, débrideur, plafond) ; rien n'est cherché, pris ni
notifié. Les décisions vont dans un dossier d'essai (MEDIA_DECISIONS_DITES) ; les vrais journaux sont comparés avant / après."""
import importlib.util, json, os, sys, tempfile, time, types

PILE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp(prefix="journal-sources-test-")
DITES = os.path.join(TMP, "dites")
os.environ.update(MEDIA_DECISIONS_DITES=DITES, RL_DONNEES=os.path.join(TMP, "rl"), SA_DONNEES=os.path.join(TMP, "sa"), BAZARR_SERIES_VO_ETAT=os.path.join(TMP, "bz"),
                  BAZARR_VO_ETAT=os.path.join(TMP, "bzf"), INTEL_SANS_CHOWN="1")
sys.dont_write_bytecode = True
sys.path[:0] = [os.path.join(PILE, "scripts", x) for x in ("qualite", "intelligence", "")]
import journal_ecrire as JE
N = KO = 0


def v(nom, cond, detail=""):
    global N, KO
    N += 1
    KO += not cond
    print(("ok    " if cond else "ÉCHEC ") + nom + ((" : " + str(detail)[:500]) if detail and not cond else ""))


def vrais():
    """Taille et date des vrais journaux de décisions et des fichiers d'état des files (lecture seule)."""
    out = {}
    fichiers = [os.path.join(PILE, "config/qualite", n) for n in ("file-remux.json", "file-remux-envois.jsonl", "series-montee.json", "remplacements-langue/etat.json", "son-animation/etat.json")]
    for d in set(JE.LIEUX.values()):
        fichiers += [os.path.join(d, n) for n in (os.listdir(d) if os.path.isdir(d) else [])]
    for f in fichiers:
        if os.path.exists(f):
            out[f] = sum(1 for l in open(f, encoding="utf-8") if "ESSAI-JOURNAL" in l)      # un vrai passage peut écrire pendant l'essai : on cherche NOS lignes
    return out


def charger(rel):
    s = importlib.util.spec_from_file_location("essai_" + os.path.basename(rel).replace("-", "_")[:-3], os.path.join(PILE, "scripts", rel))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def interdit(*a, **k):
    raise AssertionError("appel réel interdit dans l'essai : %r" % (a[:2],))


def dites(vider=True):
    out = {}
    for d in JE.lire([DITES]):
        out.setdefault(d["cle"], []).append((d["source"], d["effet"], d["raison"]))
        LIGNES.append(d)
    if vider and os.path.isdir(DITES):
        for n in os.listdir(DITES):
            os.remove(os.path.join(DITES, n))
    return out


LIGNES = []
AVANT = vrais()
import qualite_lib as Q
import ameliorer as A
Q.ntfy = Q.log = lambda *a, **k: None
Q.Arr = lambda n: (lambda *a, **k: {"records": []})
Q.plafond_noter = Q.plafond_rendre = lambda *a, **k: None
Q.plafond_autoriser = lambda *a, **k: (True, "")
Q.budget_requetes = lambda *a, **k: (True, "")
Q.garde_espace_remplacement = lambda *a, **k: (True, 900.0, 300)
Q.grabs_derniere_heure = lambda *a: {}
Q.bientot = lambda *a: {}
Q.rang_bientot = lambda *a: 0
Q.en_cache_alldebrid = interdit
A.init_db = lambda: types.SimpleNamespace(execute=lambda *a: types.SimpleNamespace(fetchone=lambda: (0,), fetchall=lambda: []), commit=lambda: None)
A.tickets_actifs = lambda: []
A.ecrire_ticket = lambda t: None
A.Prowlarr = lambda: None

# ---- langue
RL = charger("qualite/remplacements-langue.py")
RL.L = lambda m: None
RL.conditions = RL.prises_libres = lambda *a, **k: None
RL.Verrou = lambda: types.SimpleNamespace(prendre=lambda: True, rendre=lambda: None)
RL.charger_plan, RL.charger_etat, RL.resume, RL.ecrire_json = (lambda: {}), (lambda: {"titres": {}}), (lambda *a: None), (lambda *a: None)
cas = {"film:1": ("pret", (True, ""), "fait"), "film:2": ("a-part", None, None), "film:3": ("aucune", None, None), "film:4": ("exclu", None, None), "film:5": ("pret", (False, "refus"), None),
       "film:6": ("pret", (True, ""), "echec-verif"), "film:7": ("pret", (None, "plafond commun de la nuit : 390 Go + 60 Go dépasserait 400 Go (classe qualite)"), None)}
RL.a_traiter = lambda plan, etat, genre, ids: [{"cle": c, "type": "film", "titre": "ESSAI-JOURNAL " + c, "vague": 1} for c in cas] if genre == "film" else [{"cle": "serie:9:2", "type": "saison", "titre": "ESSAI-JOURNAL série", "vague": 1}]
msgs = {"a-part": "seule version", "aucune": "X : pas en cache", "exclu": "hors", "pret": "A -> B"}
RL.examiner_film = lambda r, d, p, m, sim: {"statut": cas[p["cle"]][0], "message": msgs[cas[p["cle"]][0]], "titre": p["titre"], "tmdb": 100 + int(p["cle"][5:]), "avant": {}, "apres": {"taille": 30e9}, "release": {"title": "x"}}
RL.examiner_saison = lambda *a: {"statut": "attente", "message": "budget des indexeurs : reportée", "titre": "ESSAI-JOURNAL série"}
RL.prendre = lambda r, s, d, p, ex, m: cas[p["cle"]][1]
RL.remplacer = lambda r, s, d, p, ex, n: (cas[p["cle"]][2], "msg", {"apres": {"qualite": "x"}})
RL.compter_echec = lambda *a: False
RL.passage(True, False, 20, 1, None)
S = "qualite/langue"
d = dites()
v("langue : fait, à toi, pas prêt, envoi en échec, vérification en échec, plafond ; exclu : rien de dit", d == {
    "film-101": [(S, "ameliore", "langue")], "film-102": [(S, "laisse", "a_toi")], "film-103": [(S, "laisse", "pas_pret")], "film-105": [(S, "laisse", "echec")],
    "film-106": [(S, "laisse", "echec")], "film-107": [(S, "laisse", "plafond_go")], "serie-s9": [(S, "laisse", "budget")]}, d)
v("langue : taille et saison dites", any(x["cle"] == "film-101" and x["go"] == 30.0 for x in LIGNES) and any(x["cle"] == "serie-s9" and x["saison"] == 2 for x in LIGNES))
RL.budget_simulation = lambda c: None
RL.passage(False, False, 20, 1, None)
v("langue : une simulation ne dit rien", not dites())

# ---- son des films d'animation
SA = charger("qualite/son-animation.py")
SA.L = lambda m: None
R2 = SA.RL
R2.Verrou, R2.ecrire_json, R2.charger_etat, R2.compter_echec, SA.ecrire_bilan = RL.Verrou, (lambda *a: None), (lambda: {"titres": {}}), (lambda *a: False), (lambda *a: None)
SA.charger_file, SA.conditions, SA.espace_ok = (lambda: []), (lambda *a: None), (lambda *a: (True, ""))
casS = {"film:21": ("pret", (True, ""), "fait"), "film:22": ("pas-mieux", None, None), "film:23": ("pret", (True, ""), "suivi"), "film:24": ("pret", (None, "quota de prises : 8"), None)}
SA.a_traiter = lambda *a: [{"cle": c, "id": int(c[5:]), "titre": "ESSAI-JOURNAL " + c} for c in casS]
SA.examiner = lambda r, d, p: {"statut": casS[p["cle"]][0], "message": "m", "titre": p["titre"], "tmdb": int(p["cle"][5:]), "apres": {"taille": 1e10}}
SA.prendre = lambda r, d, p, ex, m: casS[p["cle"]][1]
SA.remplacer = lambda r, d, p, ex, n: (casS[p["cle"]][2], "msg", {})
SA.passage(True, False, 9)
S = "qualite/son"
d = dites()
v("son : amélioré, pas mieux, demandé (import en cours), quota", d == {"film-21": [(S, "ameliore", "qualite")], "film-22": [(S, "laisse", "pas_mieux")],
                                                                    "film-23": [(S, "demande", "qualite")], "film-24": [(S, "laisse", "budget")]}, d)

# ---- file des remux
FR = charger("qualite/file-remux.py")
FR.L, FR.ecrire, FR.noter_envoi = (lambda m: None), (lambda d: None), (lambda *a: None)
FR.propres_7j = FR.propres_nuit = lambda: 0
FR.subprocess = types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(returncode=1))
FR.time = types.SimpleNamespace(time=time.time, sleep=lambda s: None, strftime=time.strftime)
film = lambda i: {"id": i, "titre": "ESSAI-JOURNAL %d" % i, "motif": "qualite", "etat": "attente", "prio": i}
FR.charger = lambda: {"films": [film(31), film(32), film(33), film(34), film(35)]}
rep = {31: ("aucune", "Déjà la meilleure version disponible"), 32: ("aucune", "Ta version est un encodage allégé : rien de complet prêt tout de suite"), 33: ("envoye", "Envoyé"), 34: ("echec", "Erreur")}
FR.examiner = lambda r, s, d, e, sim: ({"classe": "qualite"},) + rep[e["id"]]
aut = iter([(True, "")] * 4 + [(False, "plafond commun de la nuit : 8 film(s) sur 8")])
Q.plafond_autoriser = lambda *a, **k: next(aut)
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()):
    FR.passage(False, 9)
S = "qualite/file-remux"
d = dites()
v("remux : pas mieux, pas prêt, échec, plafond ; l'envoi n'est pas dit deux fois (ameliorer le dit)", d == {
    "film-r31": [(S, "laisse", "pas_mieux")], "film-r32": [(S, "laisse", "pas_pret")], "film-r34": [(S, "laisse", "echec")], "film-r35": [(S, "laisse", "plafond")]}, d)
Q.plafond_autoriser = lambda *a, **k: (True, "")
with contextlib.redirect_stdout(io.StringIO()):
    FR.passage(True, 4)
v("remux : une simulation ne dit rien", not dites())

# ---- montée des séries
SM = charger("qualite/series-montee.py")
SM.L, SM.ecrire, SM.installer_profil_wrapper, SM.est_croissance = (lambda m: None), (lambda d: None), (lambda k: None), (lambda x: x.get("cr", 0))
SM.espace_trident, SM.en_cours = (lambda: 2e12), (lambda s, d: [])
serie = lambda i, **k: dict({"id": i, "titre": "ESSAI-JOURNAL %d" % i, "etat": "attente"}, **k)
SM.charger = lambda: {"series": [serie(41, cr=1.9e12), serie(42), serie(43), serie(44), serie(45, etat="espace", cr=1.9e12)], "recentes": {}, "episodes": {}}
rs = {42: ("envoye", "Envoyé"), 43: ("aucune", "Rien de mieux prêt tout de suite"), 44: ("quota", "Budget de recherches des indexeurs atteint")}
SM.traiter = lambda so, r, p, d, x, sim, k: ({}, *rs[x["id"]])
SM.appliquer(False, 9)
S = "qualite/series"
d = dites()
v("séries : place (dite une seule fois), demandé, pas prêt, budget", d == {"serie-s41": [(S, "laisse", "place")], "serie-s42": [(S, "demande", "qualite")],
                                                                          "serie-s43": [(S, "laisse", "pas_pret")], "serie-s44": [(S, "laisse", "budget")]}, d)
SM.appliquer(True, 9)
v("séries : une simulation ne dit rien", not dites())
SM.plafond_avant_recherche = lambda *a: (False, "plafond commun de la nuit : 3 saison(s) sur 3")
SM.appliquer(False, 9)
d = dites()
v("séries : plafond de la nuit dit", d.get("serie-s42") == [(S, "laisse", "plafond")], d)
SM.dire(46, "ESSAI-JOURNAL", "termine", "Passé de A à B"); SM.dire(47, "ESSAI-JOURNAL", "envoye", "", 5, True); SM.dire(48, "ESSAI-JOURNAL", "refuse", "")
d = dites()
v("séries : amélioré, fichier abîmé (entretien), refus de jmorin non dit", d == {"serie-s46": [(S, "ameliore", "qualite")], "serie-s47": [(S, "demande", "entretien")]}, d)

# ---- audit hebdomadaire
QA = charger("qualite/qualite-audit.py")
QA.L = lambda m: None
QA.time = types.SimpleNamespace(time=time.time, sleep=lambda s: None)
QA.remplacements_7j = lambda db: 0
Q.rythme, Q.remplacements_nuit = (lambda: {"par_nuit": 2}), (lambda db: 0)
prop = lambda i, m="qualite": {"film": {"id": i, "tmdbId": i, "title": "ESSAI-JOURNAL %d" % i}, "motif": m, "cand": {"rel": {"size": 5e10, "indexer": "x"}}}
QA.lancer_remplacement = lambda r, d, p, s: (p["film"]["id"] != 52, "détail")
props = [prop(51, "langue"), prop(52), prop(53), prop(54), prop(55)]
argv = sys.argv
sys.argv = ["x", "--appliquer"]
QA.phase_application(Q.Arr("radarr"), None, props, {"max_remplacements": 21, "duree_max": 1})
sys.argv = argv
S = "qualite/audit"
d = dites()
v("audit : envois dits (langue, qualité), échec, propositions laissées par le plafond", d == {
    "film-51": [(S, "demande", "langue")], "film-52": [(S, "laisse", "echec")], "film-53": [(S, "demande", "qualite")], "film-54": [(S, "laisse", "plafond")], "film-55": [(S, "laisse", "plafond")]}, d)
QA.dire({"id": 1, "title": "ESSAI-JOURNAL"}, "laisse", "pas_pret", "x")
v("audit : rien de dit sans --appliquer", not dites())

# ---- sous-titres des épisodes
BS = charger("bazarr-series-vo.py")
BS.log = lambda m: None
BS.collecter = lambda: ([], {}, {}, {}, "")
ep = lambda sid, e: {"sid": sid, "eid": e, "serie": "ESSAI-JOURNAL", "s": 1, "e": e}
import collections
BS.candidats = lambda *a, **k: ([ep(61, 1), ep(61, 2)], collections.defaultdict(int))
BS.charger_recales = BS.charger_prio = lambda *a: {}
BS.rangs_series = lambda *a: {}
BS.time = types.SimpleNamespace(time=iter(range(0, 10**7, 500)).__next__, sleep=lambda s: None, strftime=time.strftime)
BS.BFV.http = lambda *a, **k: {"data": [{"subtitles": [{"code2": "fr", "path": "x.fr.srt"}] if str(a[2]).endswith("=1") else []}]}
BS.BFV.lc.ntfy = lambda *a, **k: None
BS.main(["--appliquer"])
d = dites()
v("sous-titres d'épisodes : trouvé dit une fois, non trouvé pas dit", d == {"serie-s61": [("sous-titres-series", "sous_titres_trouves", "langue")]}, d)
v("sous-titres d'épisodes : saison, épisode et langue dits", LIGNES[-1].get("episode") == 1 and LIGNES[-1].get("saison") == 1 and LIGNES[-1].get("langue") == "fre", LIGNES[-1])

# ---- toutes les phrases passent dans le journal de nuit, sans nom d'outil ni raison perdue
import journal_nuit as JN
cl = [JN.classer({"cle": x["cle"], "quand": x["quand"], "quoi": "x", "pourquoi": x["pourquoi"], "dit": x}) for x in LIGNES]
v("journal de nuit : toutes les raisons reconnues", not [c for c in cl if c["raison"] == JN.NON_PRECISEE], cl)
v("journal de nuit : la phrase dite est gardée (aucun nom d'outil)", all(JN.ic.norm(x["pourquoi"]) in JN.ic.norm(c["pourquoi"]) for x, c in zip(LIGNES, cl)), [(x["pourquoi"], c["pourquoi"]) for x, c in zip(LIGNES, cl)])
JD = charger("intelligence/journal-decisions.py")
I = types.SimpleNamespace(film=lambda radarr=None, tmdb=None: "film-%d" % (int(radarr) + 9000), serie=lambda sonarr=None, tmdb=None: "serie-%d" % (int(sonarr) + 9000))
JE.decision("qualite/essai", "laisse", "plafond", "x", "film-r31", titre="ESSAI-JOURNAL")
JD.src_dites(I)
v("clé de repli (numéro Radarr) ramenée à la fiche du titre : pas de doublon avec la décision devinée", [x["cle"] for x in JD.L] == ["film-9031"], JD.L)
del os.environ["MEDIA_DECISIONS_DITES"]
v("un essai qui oublie le dossier d'essai n'écrit rien (les autres essais appellent aussi ces files)", JE.decision("qualite/essai", "laisse", "plafond", "x", "film-1", titre="ESSAI-JOURNAL") is False)
APRES = vrais()
v("vrais journaux et vraies files : aucune ligne d'essai", not any(APRES.values()), {k: n for k, n in APRES.items() if n})
print("%d vérifications, %d échec(s)" % (N, KO))
sys.exit(1 if KO else 0)
