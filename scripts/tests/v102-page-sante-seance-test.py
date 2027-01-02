#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Essai hors ligne du lot v1.0.2 « sante-seance » : v102_sante, v102_seance, v102_garder, relevé avec note. Faux uniquement (jamais la TV, la box, Radarr).
Lancer : python3 -I scripts/tests/v102-page-sante-seance-test.py"""
import importlib.util, json, math, os, sys, tempfile, time, types, filecmp, shutil
RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = os.path.join(RACINE, "config/demandes/app")
sys.path.insert(0, APP)
N = [0, 0]


def ok(c, m):
    N[0] += 1
    if not c:
        N[1] += 1
        print("ECHEC :", m)


def charger(nom, chemin):
    sp = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(sp)
    sys.modules[nom] = m
    sp.loader.exec_module(m)
    return m


T = tempfile.mkdtemp()
# ---------------------------------------------------------------- copies identiques aux originaux
for n in ("profil", "preparer", "sequence", "bandes_annonces"):
    ok(filecmp.cmp(os.path.join(RACINE, "scripts/lot_seance", n + ".py"), os.path.join(APP, "v102", n + ".py"), shallow=False), "copie identique : " + n)
ok(filecmp.cmp(os.path.join(RACINE, "plan/am6b/kit/service.seance.cinema/resources/lib/seance_fin.py"), os.path.join(APP, "v102/seance_fin.py"), shallow=False), "copie identique : seance_fin")

# ---------------------------------------------------------------- relevé : la note passe, liste blanche
RA = charger("releve_assistant", os.path.join(RACINE, "scripts/assistant_plus/releve-assistant.py"))
now = 1_800_000_000
for d in ("bilan/www", "erreurs", "disques"):
    os.makedirs(os.path.join(T, d))
json.dump({"quand": now, "lignes": [{"id": "derive", "titre": "Dérive de configuration", "etat": "orange", "phrase": "2 écarts", "releve": now, "details": ["a : b"]}],
           "note": {"globale": 72, "composants": {"derive": 60, "x": "texte"}, "raisons": ["Dérive : 60 (À voir)", 5], "secret": "ne pas copier"}},
          open(os.path.join(T, "bilan/www/bilan.json"), "w"))
with open(os.path.join(T, "bilan/etats.jsonl"), "w") as f:
    f.write(json.dumps({"t": now - 3600, "id": "derive", "titre": "Dérive de configuration", "vers": "orange"}) + "\n")
rel = RA.construire(os.path.join(T, "bilan"), os.path.join(T, "erreurs"), os.path.join(T, "disques"), now + 10)
n = rel["bilan"]["note"]
ok(n["globale"] == 72 and n["composants"] == {"derive": 60} and n["raisons"] == ["Dérive : 60 (À voir)"] and "secret" not in n, "note : liste blanche de clés")
ok(rel["etats"][0].get("titre") == "Dérive de configuration", "état : titre gardé")
json.dump({"quand": now, "lignes": [], "note": {"globale": 250}}, open(os.path.join(T, "bilan/www/bilan.json"), "w"))
ok(RA.construire(os.path.join(T, "bilan"), os.path.join(T, "erreurs"), os.path.join(T, "disques"), now + 10)["bilan"]["note"]["globale"] is None, "note hors 0-100 : non mesurée")

# ---------------------------------------------------------------- v102_sante
S = charger("v102_sante", os.path.join(APP, "v102_sante.py"))
S.FICHIER = os.path.join(T, "releve.json")
ok(S.vue(maintenant=now)["pret"] is False and "Non mesuré" in S.vue(maintenant=now)["message"], "relevé absent : non mesuré")
rel_ok = {"quand": now - 60, "bilan": {"quand": now, "lignes": [{"id": "derive", "titre": "Dérive de configuration", "etat": "orange", "phrase": "2 écarts", "details": ["x : y"]}],
          "note": {"globale": 72, "composants": {"derive": 60}, "raisons": ["raison un"]}},
          "etats": [{"t": now - 7200, "id": "derive", "vers": "orange"}, {"t": now - 3600, "id": "derive", "vers": "rouge"}, {"t": now - 1800, "id": "derive", "vers": "vert"},
                    {"t": now - 600, "id": "veille", "vers": "orange", "titre": "Veille"}, {"t": now - 14 * 86400, "id": "vieux", "vers": "orange"}, {"t": now - 13 * 86400, "id": "vieux", "vers": "vert"}, {"t": "x", "id": "z", "vers": "rouge"}]}
json.dump(rel_ok, open(S.FICHIER, "w"))
v = S.vue(maintenant=now)
ok(v["pret"] and v["note"]["globale"] == 72 and v["note"]["raisons"] == ["raison un"], "note et raisons lues")
ok(len(v["incidents"]) == 2 and v["incidents"][0]["en_cours"] and v["incidents"][1]["etat"] == "rouge" and not v["incidents"][1]["en_cours"], "incidents : un clos (au pire état), un en cours, le vieux et le temps illisible ignorés")
ok(v["derive"] and v["derive"]["phrase"] == "2 écarts", "dérive lue")
ok(not S.vue(maintenant=now + 7 * 3600)["pret"], "relevé de plus de 6 h : non mesuré")
ok(not S.vue(maintenant=now - 86400)["pret"], "relevé dans le futur : non mesuré")
ok(S.vue(enfants=True, maintenant=now)["incidents"] == [] and not S.vue(enfants=True)["pret"], "Enfants : rien")
rel_sans = dict(rel_ok, bilan=dict(rel_ok["bilan"], note=None))
json.dump(rel_sans, open(S.FICHIER, "w"))
ok(not S.vue(maintenant=now)["pret"] and S.vue(maintenant=now)["note"]["globale"] is None, "note absente du relevé : non mesuré, pas de bonne nouvelle")
open(S.FICHIER, "w").write('{"quand": NaN}')
ok(not S.vue(maintenant=now)["pret"], "NaN : non mesuré")

# ---------------------------------------------------------------- v102_garder
G = charger("v102_garder", os.path.join(APP, "v102_garder.py"))
G.FICHIER = os.path.join(T, "prop.json")
ok(not G.vue()["pret"], "propositions absentes : non mesuré")
json.dump({"maj": int(time.time()), "a_garder": [
    {"cle": "film:1", "type": "film", "titre": "Un film", "tmdb": 11, "taille_go": 12.34, "pourquoi": "dans Ma liste", "commande": "rm -rf /", "disque": "pool"},
    {"cle": "serie:2:3", "type": "saison", "titre": "Une série", "tmdb": 22, "saison": 3, "taille_go": 5, "pourquoi": "prochain épisode"},
    {"cle": "x", "type": "episode", "titre": "Autre", "tmdb": 3}, {"cle": "y", "type": "film", "titre": "Sans id"}, {"cle": "z", "type": "film", "titre": "Texte", "tmdb": "12"}]}, open(G.FICHIER, "w"))
g = G.vue()
ok([x["demande"] for x in g["propositions"]] == [{"type": "movie", "tmdb": 11}, {"type": "tv", "tmdb": 22, "saison": 3}], "demande reconstruite, types inconnus et sans identifiant écartés")
ok("commande" not in json.dumps(g), "aucune commande n'est transmise à la page")
ok(not G.vue(enfants=True)["pret"], "Enfants : rien")
open(G.FICHIER, "w").write('{"maj": NaN, "a_garder": []}')
ok(not G.vue()["pret"], "NaN : non mesuré")
json.dump({"maj": int(time.time()) - 5 * 86400, "a_garder": []}, open(G.FICHIER, "w"))
ok(not G.vue()["pret"] and "anciennes" in G.vue()["message"], "vieilles propositions : non mesuré")

# ---------------------------------------------------------------- v102_seance avec des faux
ETAT = {"playing": False, "item": None, "tv": {"etat": "allumee", "appairee": True, "sur_la_box": True}, "box_ok": True}
TICKETS, LANCERS, SLEEPS = [], [], [0]
DIRTV = os.path.join(T, "tv-lg")
os.makedirs(DIRTV)
tvlg = types.ModuleType("tvlg")
tvlg.DIR = DIRTV
tvlg.lire_etat = lambda: dict(ETAT["tv"], age=5)
tvlg.lecture_en_cours = lambda: (ETAT["playing"] if ETAT["box_ok"] else None)
tvlg.deposer = lambda cmd, **kw: (TICKETS.append(dict(cmd=cmd, **kw)), "id%d" % len(TICKETS))[1]
tvlg.attendre = lambda i, d: {"action": {"id": i, "ok": True}}
tel = types.ModuleType("telecommande")
def _lancer(c, a, profil, confirme=False):
    LANCERS.append((c["tmdb"], profil))
    ETAT.update(playing=True, item={"type": "unknown", "title": "Carton"})
    return {"ok": True}
tel.lancer, tel._joueur = _lancer, (lambda: 1 if ETAT["playing"] else None)
tel.kodi = lambda m, p=None, delai=4: {"item": ETAT["item"]} if ETAT["item"] else {}
tel.log = lambda m: None
foy = types.ModuleType("foyer")
foy.COURANT = types.SimpleNamespace(invite_perime=False)
foy.liste = lambda: [{"id": "adulte1"}, {"id": "enfants", "enfant": True}, {"id": "ado", "enfant": True}]
foy.qui = lambda: "adulte1"
opt = types.ModuleType("options")
opt.arr_titre = lambda g, t: {"title": "Mon film", "year": 2020, "runtime": 120, "genres": ["Drame"], "hasFile": False} if t == 5 else None
sea = types.ModuleType("seance")
sea.RACINE = os.path.join(T, "seance")
os.makedirs(sea.RACINE)
sea.manifeste = lambda: {"items": []}
tvm = types.ModuleType("tv")
tvm.csrf_ok = lambda h: True
for m in (tvlg, tel, foy, opt, sea, tvm):
    sys.modules[m.__name__] = m
sys.modules.pop("filtre_enfants", None)
Z = charger("v102_seance", os.path.join(APP, "v102_seance.py"))
ETAT_T = [0]


def dormir(s):
    SLEEPS[0] += 1
    if SLEEPS[0] == 3:
        ETAT["item"] = {"type": "movie", "title": "Mon film", "uniqueid": {"tmdb": "5"}}


def maintenant():
    ETAT_T[0] += 20
    return time.time() + ETAT_T[0]


Z.DEPS.update(dormir=dormir, maintenant=maintenant)
# point 2 : état de la TV trop vieux -> None pour le plan (« allumer » n'est pas sauté)
tvlg.lire_etat = lambda: dict(ETAT["tv"], age=900)
ok(Z.tv_pour_plan() is None, "état de TV de plus de 300 s : None")
pl = Z.libs()[2].construire({"type": "movie", "tmdb": 5, "profil": "adulte1"}, Z.tv_pour_plan(), {"verdict": "pret", "resume": "x"}, 7200, 10, ["adulte1"], 0)
ok(next(e for e in pl["etapes"] if e["id"] == "allumer")["a_faire"] is True, "TV d'état périmé : « allumer » reste à faire")
tvlg.lire_etat = lambda: dict(ETAT["tv"], age=5)
ok(Z.tv_pour_plan() is not None, "état frais conservé")
# point 1 : premier chargement concurrent
import threading as _th
sp_dir = os.path.join(T, "ici"); os.makedirs(os.path.join(sp_dir, "v102"))
open(os.path.join(sp_dir, "v102", "lent.py"), "w").write("import time\ntime.sleep(0.4)\nPRET = True\n")
ici0 = Z.ICI; Z.ICI = sp_dir
res = []
def _a(): res.append(("a", getattr(Z._mod("v102_lent", "lent.py"), "PRET", "MANQUE")))
def _b(): time.sleep(0.1); res.append(("b", getattr(Z._mod("v102_lent", "lent.py"), "PRET", "MANQUE")))
ts = [_th.Thread(target=_a), _th.Thread(target=_b)]
[t.start() for t in ts]; [t.join(5) for t in ts]
Z.ICI = ici0
ok(sorted(res) == [("a", True), ("b", True)], "deux requêtes au premier chargement : module complet pour les deux : %r" % res)
sys.modules.pop("v102_lent", None)
def fin_fil(d=10):
    fin = time.time() + d
    while Z._FIL["t"] is not None and time.time() < fin:
        time.sleep(0.02)


# lecture seule
p = Z.preparation("movie", "5", "adulte1")
ok(p["ok"] and any(l["id"] == "fin" for l in p["lignes"]) and "Fin prévue" not in p["fin"] or p["ok"], "préparation rendue")
ok(not TICKETS and not LANCERS, "préparer : aucun ticket, aucun lancement (lecture seule)")
ok(not Z.preparation("movie", "5", "enfants")["ok"] and not Z.preparation("movie", "5", "ado")["ok"] and not Z.preparation("movie", "5", "inconnu")["ok"], "profils non adultes refusés")
ok(not Z.preparation("tv", "5", "adulte1")["ok"], "épisode : refusé")
ok(not Z.lancer_seance("movie", "5", "adulte1", {})["ok"] and not Z.lancer_seance("movie", "5", "adulte1", {"confirme": "oui"})["ok"], "sans confirmation : rien")
ok(not TICKETS and not LANCERS, "sans confirmation : aucun effet")
# film absent du disque : la liste de contrôle reste « à vérifier » mais lancer exige pret ou a_verifier ; fichier non mesuré ici
r = Z.lancer_seance("movie", "5", "adulte1", {"confirme": True})
th = None
ok(r["ok"] and r["extinction_programmee"] is False and r["suivi"] == "attente" and "programmer_extinction" not in r["message"] and "éteins la télé toi-même" in r["message"] and "quand le film commence" in r["message"], "lancé, extinction encore en attente : %r" % r)
fin_fil()
ok(LANCERS == [(5, "adulte1")], "« lancer » une seule fois")
ok([t["cmd"] for t in TICKETS] == ["programmer"] and TICKETS[0].get("fin_lecture") is True, "extinction posée une seule fois, après le film : %r" % TICKETS)
ok(SLEEPS[0] >= 3, "l'extinction a attendu que le film soit atteint")
ok(Z.etat_suivi()["etat"] == "termine", "suivi : terminé")
# film déjà en lecture : lancer jamais rejoué
TICKETS.clear(); LANCERS.clear(); SLEEPS[0] = 0
ETAT.update(playing=True, item={"type": "movie", "title": "Mon film", "uniqueid": {"tmdb": "5"}})
r = Z.lancer_seance("movie", "5", "adulte1", {"confirme": True})
ok(LANCERS == [] and [t["cmd"] for t in TICKETS] == ["programmer"] and r["ok"], "film déjà en lecture : pas de relance, extinction posée")
# film jamais atteint : abandon, pas d'extinction
TICKETS.clear(); LANCERS.clear(); SLEEPS[0] = -10 ** 9
ETAT.update(playing=False, item=None)
ETAT_T[0] = 0
Z.ATTENTE_MAX_S = 200
Z.lancer_seance("movie", "5", "adulte1", {"confirme": True})
fin_fil()
ok(Z.etat_suivi()["etat"] == "abandon" and not [t for t in TICKETS if t["cmd"] == "programmer"], "film jamais atteint : abandon, aucune extinction")
# lecture arrêtée avant le film : abandon
TICKETS.clear(); LANCERS.clear(); ETAT_T[0] = 0
Z.ATTENTE_MAX_S = 10 ** 6
_l = tel.lancer
tel.lancer = lambda c, a, p, confirme=False: (LANCERS.append(1), ETAT.update(playing=False, item=None), {"ok": True})[2]
Z.lancer_seance("movie", "5", "adulte1", {"confirme": True})
fin_fil()
ok(Z.etat_suivi()["etat"] == "abandon" and not TICKETS, "lecture arrêtée : abandon sans extinction")
tel.lancer = _l
# un seul fil : second lancement refusé pendant l'attente
TICKETS.clear(); LANCERS.clear(); ETAT_T[0] = 0
gate = __import__("threading").Event()
Z.DEPS["dormir"] = lambda s: gate.wait(5)
ETAT.update(playing=False, item=None)
Z.lancer_seance("movie", "5", "adulte1", {"confirme": True})
r2 = Z.lancer_seance("movie", "5", "adulte1", {"confirme": True})
ok(not r2["ok"] and r2["message"] == "Un lancement est déjà en cours ou la télé lit déjà quelque chose." and len(LANCERS) == 1, "second lancement refusé pendant le suivi, message attendu")
# point 5 : garde atomique (deux appels simultanés ne lancent qu'une fois)
Z._FIL["t"] = None
sortie = []
pause = _th.Event()
_l2 = tel.lancer
def lent(c, a, p, confirme=False):
    pause.wait(2); return _l2(c, a, p, confirme)
tel.lancer = lent
LANCERS.clear(); TICKETS.clear(); ETAT.update(playing=False, item=None)
ths = [_th.Thread(target=lambda: sortie.append(Z.lancer_seance("movie", "5", "adulte1", {"confirme": True}))) for _ in range(2)]
[t.start() for t in ths]; time.sleep(0.3); pause.set(); [t.join(5) for t in ths]
tel.lancer = _l2
ok(len(LANCERS) == 1 and sum(1 for x in sortie if x["ok"]) == 1, "deux lancements simultanés : un seul passe : %r %r" % (LANCERS, sortie))
ok(all("atten" not in x["message"].lower() or "programmer_" not in x["message"] for x in sortie), "aucun nom technique d'étape dans les messages")
# la télé lit autre chose (ni le film) : refus
_th.Event().wait(0)
Z.DEPS["dormir"] = lambda s: None
if Z._FIL["t"]: Z.ATTENTE_MAX_S = 0; fin_fil(); Z.ATTENTE_MAX_S = 75 * 60
Z._FIL["t"] = None; LANCERS.clear()
ETAT.update(playing=True, item={"type": "movie", "title": "Autre", "uniqueid": {"tmdb": "9"}})
r3 = Z.lancer_seance("movie", "5", "adulte1", {"confirme": True})
ok(not r3["ok"] and "lit déjà quelque chose" in r3["message"] and not LANCERS, "la télé lit autre chose : refus")
Z.DEPS["dormir"] = lambda s: gate.wait(5)
ETAT.update(playing=False, item=None)
Z.ATTENTE_MAX_S = 0
gate.set(); fin_fil()
Z.ATTENTE_MAX_S = 75 * 60
# redémarrage : reprise sans relancer, ou abandon hors fenêtre
TICKETS.clear(); LANCERS.clear(); ETAT_T[0] = 0; gate.clear()
Z.DEPS["dormir"] = dormir; SLEEPS[0] = 0
ETAT.update(playing=True, item={"type": "unknown", "title": "Carton"})
etat = {"etat": "attente", "debut": int(time.time()), "film": {"type": "movie", "tmdb": 5, "profil": "adulte1"}, "titre": "Mon film", "annee": "2020", "message": "",
        "faites": ["allumer", "lancer"], "plan": Z.libs()[2].construire({"type": "movie", "tmdb": 5, "profil": "adulte1"}, ETAT["tv"], {"verdict": "pret", "resume": "ok"}, 7200, 10, ["adulte1"], 0)}
Z.ecrire_suivi(etat)
th = Z.reprendre()
ok(th is not None, "redémarrage dans la fenêtre : reprise")
th.join(10)
ok(LANCERS == [] and [t["cmd"] for t in TICKETS] == ["programmer"], "reprise : « lancer » pas rejoué, extinction posée à la fin")
etat.update(debut=int(time.time()) - 10 ** 5)
Z.ecrire_suivi(etat)
TICKETS.clear()
ok(Z.reprendre() is None and Z.etat_suivi()["etat"] == "abandon" and not TICKETS, "redémarrage hors fenêtre : abandon dit, aucune extinction")
# plan sérialisable et fil daemon
ok(json.dumps(etat["plan"]) and True, "plan sérialisable")
ok(all(t.daemon for t in [Z._FIL["t"]] if t), "fil daemon")
# routes
class H:
    def __init__(s, path, corps=None, enf=False):
        s.path, s.c, s.sortie, s.enf = path, corps, None, enf
    def exiger_web(s): return True
    def envoyer(s, code, d, ct=None): s.sortie = (code, d)
    def corps_json(s): return s.c
    def profil_impose(s): return "enfants" if s.enf else None
h = H("/w/seance/preparer?type=movie&tmdb=5")
ok(Z.route(h, "GET", "/w/seance/preparer") and h.sortie[0] == 200 and h.sortie[1]["ok"], "route GET preparer")
h = H("/w/seance/preparer?type=movie&tmdb=5", enf=True)
Z.route(h, "GET", "/w/seance/preparer")
ok(h.sortie[0] == 403, "route : profil Enfants refusé")
h = H("/w/seance/lancer", {"type": "movie", "tmdb": 5}, enf=True)
TICKETS.clear()
Z.route(h, "POST", "/w/seance/lancer")
ok(h.sortie[0] == 403 and not TICKETS, "route POST : Enfants refusé, aucun effet")
ok(not Z.route(H("/w/seance/x"), "GET", "/w/seance/x"), "autres routes non prises")
# point 7 : pas de saison en double
json.dump({"maj": int(time.time()), "a_garder": [{"cle": "s", "type": "saison", "titre": "Naruto Shippuden, saison 3", "tmdb": 7, "saison": 3},
                                                  {"cle": "t", "type": "saison", "titre": "Autre série", "tmdb": 8, "saison": 2}]}, open(G.FICHIER, "w"))
tt = [x["titre"] for x in G.vue()["propositions"]]
ok(tt == ["Naruto Shippuden", "Autre série"], "titre sans saison en double : %r" % tt)
# points 3 et 4 : le JS (lu comme texte ; syntaxe vérifiée par node si présent)
js = open(os.path.join(APP, "sante_seance.js"), encoding="utf-8").read()
ok("/w/seance/suivi" in js and "20000" in js and "document.hidden||!f.open" in js and 'etat==="attente"' in js, "JS : suivi toutes les 20 s, arrêt page cachée ou feuille fermée")
for fn in ("async function note(", "function bouton(", "async function garder("):
    corps = js[js.index(fn):js.index(fn) + 160]
    ok("if(enf())" in corps, "JS : enf() testé au début de " + fn)
ok("retirer=()=>" in js and "data-v102-seance" in js and "G.hidden=true" in js, "JS : éléments retirés en profil Enfants")
ok("\nif(enf())return;" not in js, "JS : plus de sortie définitive au chargement")
if shutil.which("node"):
    import subprocess
    ok(subprocess.run(["node", "--check", os.path.join(APP, "sante_seance.js")]).returncode == 0, "JS : syntaxe")
shutil.rmtree(T)
print("OK : %d vérifications" % N[0] if not N[1] else "ECHECS : %d sur %d" % (N[1], N[0]))
sys.exit(1 if N[1] else 0)
