#!/usr/bin/env python3
"""v102, chantier « qualité » de la page : note du fichier, arrivée, versions possédées. Hors ligne, données fabriquées, sans variable d'environnement.
Usage : python3 -I scripts/tests/v102-page-qualite-test.py"""
import json, os, shutil, subprocess, sys, tempfile, time, types

RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP = os.path.join(RACINE, "config", "demandes", "app")
TMP = tempfile.mkdtemp(prefix="v102q-")
os.makedirs(os.path.join(TMP, "qualite"))
os.environ["REPERES_DATA"] = TMP
sys.path.insert(0, APP)
OK = KO = 0


def v(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ("" if cond else " : " + str(detail)[:300]))
    OK, KO = OK + bool(cond), KO + (not cond)


# ---- 1. copies identiques aux originaux
COPIES = {"v102_note_fichier.py": "scripts/fichiers/note_fichier.py", "v102_provenance.py": "scripts/fichiers/provenance.py"}
COPIES.update({"v102/%s.py" % n: "scripts/lot_versions/%s.py" % n for n in ("comparer", "compatibilite", "regroupement", "fiche")})
COPIES["v102/qualite_lib.py"] = "scripts/qualite/qualite_lib.py"
for c, o in COPIES.items():
    v("copie identique : " + c, open(os.path.join(APP, c), "rb").read() == open(os.path.join(RACINE, o), "rb").read())

# ---- données fabriquées
IMG = {"res": 2160, "hdr_format": "Dolby Vision", "transfert": "PQ", "hdr10plus": False, "codec": "hevc", "bits": 10, "debit_video": 60.0,
       "audio": [{"format": "Dolby TrueHD with Dolby Atmos", "canaux": 8, "langue": "eng"}, {"format": "AC-3", "canaux": 6, "langue": "fr-FR"}],
       "sous_titres": [{"format": "SubRip", "langue": "fr-FR", "force": False}], "son_vo": {"langue": "eng"}}
NOM = "Un.Film.2020.2160p.UHD.BluRay.REMUX.DV.HDR.TrueHD.Atmos-GRP.mkv"
CH = "/data/trident/films/Un Film (2020)/" + NOM
CH2 = "/data/trident/films/Un Film (2020)/Un Film (2020) {edition-IMAX} [Remux-2160p].mkv"
FI = {"chemin": CH, "nom_origine": NOM, "provenance": "Trident", "profil": "7", "couche": "FEL", "duree_s": 7200, "image": IMG}
FI2 = {"chemin": CH2, "nom_origine": "Un Film (2020) IMAX Remux-2160p.mkv", "provenance": "débrideur", "profil": "7", "couche": "FEL", "duree_s": 7200, "image": dict(IMG, debit_video=58.0)}
json.dump({"titres": {"radarr:7:1000": FI, "radarr:8:2000": FI2}}, open(os.path.join(TMP, "qualite", "fiche-image.json"), "w"))
F = {"id": 7, "size": 1000, "path": CH, "relativePath": NOM, "sceneName": NOM.rsplit(".", 1)[0], "dateAdded": "2026-12-13T23:30:00Z", "releaseGroup": "GRP",
     "quality": {"quality": {"name": "Remux-2160p", "source": "blurayRaw"}}, "mediaInfo": {"resolution": "3840x2160", "videoDynamicRangeType": "DV HDR10"}}
T = {"id": 5, "tmdbId": 99, "hasFile": True, "movieFile": F, "originalLanguage": {"name": "English"}}
APPELS = []
ATTENTE = [0]
HIST = [[]]
opt = types.ModuleType("options")
opt.arr_titre = lambda g, t: T
opt.CTX = {"arr": lambda g, c, *a: (APPELS.append(c), time.sleep(ATTENTE[0]), HIST[0])[2]}
sys.modules["options"] = opt
RACINE_T = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fiche_claire as FC
import v102_fichier as VF
VF.DELAI = 0.4


def ligne(d, cle):
    return next((x for x in d["lignes"] if x["cle"] == cle), None)


# ---- 2. fiche d'un film : note + arrivée
d = FC.vue("movie", 99)
n, a = ligne(d, "note"), ligne(d, "arrivee")
v("note du fichier présente, lettre et raisons", n and n["verifie"] and "lettre" in n["valeur"] and len(n["raisons"]) >= 5, n)
v("note non partielle quand tout est lu (langue d'origine par le gestionnaire)", n and "partielle" not in n["valeur"], n)
v("arrivée : source, équipe, date locale (23h30 UTC = 14 au matin Paris), lieu", a and "14 décembre 2026" in a["valeur"] and "GRP" in a["valeur"] and "station" in a["valeur"], a)
v("pas d'appel à l'historique quand la fiche suffit", APPELS == [], APPELS)
v("lignes d'avant intactes (image, son, taille)", {"image", "son", "taille"} <= {x["cle"] for x in d["lignes"]})
d = FC.vue("movie", 99, technique=False)
v("profil Enfants : aucune ligne de plus", ligne(d, "note") is None and ligne(d, "arrivee") is None)
# fiche absente (taille changée) : note partielle, jamais une bonne nouvelle
F["size"] = 1234
d = FC.vue("movie", 99)
n = ligne(d, "note")
v("fiche absente : « note partielle » et plancher dit", n and "note partielle" in n["valeur"] and "au pire" in n["note"], n)
F["size"] = 1000
# historique : seulement si la date manque ; délai court ; échec = non mesuré
del F["dateAdded"]; del F["releaseGroup"]; F["sceneName"] = ""; F["path"] = "/x/y.mkv"
ATTENTE[0] = 3
t0 = time.time(); d = FC.vue("movie", 99); dt = time.time() - t0
a = ligne(d, "arrivee")
v("historique lent : réponse en moins de 2 s, date non inventée", dt < 2 and APPELS and (not a or "décembre" not in a["valeur"]), (dt, a))
v("historique lu par GET seulement, sur le film", all(c.startswith("history/movie?movieId=5") for c in APPELS), APPELS)
VF._H.clear(); ATTENTE[0] = 0; APPELS.clear()
HIST[0] = [{"eventType": "downloadFolderImported", "date": "2026-12-20T10:00:00Z", "sourceTitle": "Un.Film.2020.Remux-TEAM", "data": {"fileId": "7", "releaseGroup": "TEAM"}}]
a = ligne(FC.vue("movie", 99), "arrivee")
v("historique court : date et équipe reprises", a and "20 décembre 2026" in a["valeur"] and "TEAM" in a["valeur"], a)
n0 = len(APPELS); FC.vue("movie", 99)
v("mémoire : pas de second appel", len(APPELS) == n0, APPELS)
VF._H.clear(); APPELS.clear(); HIST[0] = None; F["size"] = 1234; Q = F.pop("quality")
a = ligne(FC.vue("movie", 99), "arrivee")
v("historique absent : « Non mesuré »", a and a["valeur"] == "Non mesuré" and a["verifie"] is False, a)
F["size"] = 1000; F["quality"] = Q

# ---- relecture 02/01 : point 6 (n'attendre que le fil lancé) et point 8 (garde Enfants de la route)
VF._H.clear(); APPELS.clear(); ATTENTE[0] = 2; HIST[0] = None
F.pop("dateAdded", None); F.pop("releaseGroup", None); F["sceneName"] = ""
VF._historique(T)                                  # lance le fil (attend DELAI)
t0 = time.time(); r2 = VF._historique(T); dt2 = time.time() - t0
v("fil déjà en cours : rendu tout de suite (pas de seconde attente de 0,4 s)", r2 is None and dt2 < 0.2, dt2)
time.sleep(2.2); ATTENTE[0] = 0


class HH:
    path = "/w/fiche-claire?type=movie&tmdb=99"
    def __init__(s): s.sortie = None
    def exiger_web(s): return True
    def envoyer(s, c, d, ct=None): s.sortie = d
    def profil_impose(s): return None
fe = types.ModuleType("filtre_enfants"); fe.actif = lambda h: True
sys.modules["filtre_enfants"] = fe
VF._H.clear(); h = HH(); FC.route(h, "GET", "/w/fiche-claire")
v("route : filtre_enfants.actif vrai = ni note ni arrivée", h.sortie and ligne(h.sortie, "note") is None and ligne(h.sortie, "arrivee") is None, h.sortie)
fe.actif = lambda h: False
VF._H.clear(); h = HH(); FC.route(h, "GET", "/w/fiche-claire")
v("route : adulte = note présente", h.sortie and ligne(h.sortie, "note") is not None, h.sortie)
del sys.modules["filtre_enfants"]

md = open(os.path.join(RACINE_T, "plan/v102-page/qualite.md"), encoding="utf-8").read() if "RACINE_T" in dir() else ""
v("note de branchement : fiche-image.json recopié chaque nuit par dv-cm.py (juste)", "recopiée chaque nuit" in md and "aucun script ne la tient" not in md and "copier_pour_page" in open(os.path.join(RACINE_T, "scripts/qualite/dv-cm.py"), encoding="utf-8").read(), md[:0])

# ---- 3. versions possédées
import v102_versions as VV
L = [{"id": "principale", "nom": "Version principale"}, {"id": "99-imax", "nom": "IMAX"}]
V = [{"id": "99-imax", "n": 0, "version": "IMAX", "fichier": CH2}]
F["path"], F["size"] = CH, 1000
P = VV.possedees(T, F, CH, "radarr", V, L, ["99-imax"], None)
v("possedees : quatre clés du contrat", P and set(P) == {"comparaison", "groupes", "compat", "meilleure"}, P and list(P))
v("édition lue : deux familles (cinéma, IMAX)", P and sum(1 for k, x in P["groupes"]["editions"].items() if x) == 2, P and P["groupes"]["editions"])
v("« À conserver » d'après le registre", P and P["groupes"]["fiches"]["99-imax"]["a_conserver"] is True)
v("« Ce qui change » non vide", P and P["comparaison"]["change"], P and P["comparaison"])
v("conseillée : IMAX à image égale, pas manuel", P and P["meilleure"]["id"] == "99-imax" and not P["meilleure"]["manuel"], P and P["meilleure"])
P = VV.possedees(T, F, CH, "radarr", V, L, [], "principale")
v("le choix manuel passe avant", P and P["meilleure"]["id"] == "principale" and P["meilleure"]["manuel"] is True, P and P["meilleure"])
P = VV.possedees(T, F, CH, "radarr", [], [L[0]], [], None)
v("une seule version : rien", P is None)
v("jamais NaN dans la sortie JSON", "NaN" not in json.dumps(VV.possedees(T, dict(F, size=float("nan")), CH, "radarr", V, L, [], None) or {}))

# ---- 4. rendu : plan() côté page (node)
PL = json.dumps({"groupes": {"editions": {"cinema": ["a"], "imax": ["b"], "longue": [], "autre": []}, "fiches": {"a": {"a_conserver": True}, "b": {}},
                             "doublons": [{"ids": ["a", "b"], "phrase": "Doublon probable."}]},
                 "meilleure": {"id": "b", "manuel": False, "raison": "Parce que."}, "comparaison": {"change": ["Image : 4K"], "non_mesure": ["Son non mesuré"]}})
js = """const fs=require('fs');const w={};global.window=w;global.document={head:{insertAdjacentHTML(){}},body:{classList:{contains(){return false}}},querySelector(){return null}};
global.MutationObserver=function(){this.observe=()=>{}};eval(fs.readFileSync(process.argv[1],'utf8'));
const r=window.qualitePagePlan(JSON.parse(process.argv[2]));console.log(JSON.stringify(r));"""
if shutil.which("node"):
    r = json.loads(subprocess.run(["node", "-e", js, os.path.join(APP, "qualite_page.js"), PL], capture_output=True, text=True, check=True).stdout)
    v("rendu : Conseillée sur b, À conserver sur a", r["pastilles"] == {"b": ["Conseillée"], "a": ["À conserver"]}, r)
    v("rendu : regroupement IMAX puis cinéma", [k for k, _ in r["familles"]] == ["imax", "cinema"], r)
    v("rendu : doublon, ce qui change et non mesuré", r["doublons"]["a"] == "Doublon probable." and r["change"] == ["Image : 4K", "Son non mesuré"], r)
    m = json.loads(PL); m["meilleure"]["manuel"] = True
    r = json.loads(subprocess.run(["node", "-e", js, os.path.join(APP, "qualite_page.js"), json.dumps(m)], capture_output=True, text=True, check=True).stdout)
    v("rendu : « Ton choix » quand manuel", r["pastilles"]["b"] == ["Ton choix"], r)
    v("rendu : rien sans possedees", json.loads(subprocess.run(["node", "-e", js, os.path.join(APP, "qualite_page.js"), "null"], capture_output=True, text=True, check=True).stdout)["familles"] == [])
else:
    print("  (node absent : rendu non essayé)")
v("rendu : aucun emoji ni innerHTML dans qualite_page.js", "innerHTML" not in open(os.path.join(APP, "qualite_page.js"), encoding="utf-8").read().replace("insertAdjacentHTML", ""))
shutil.rmtree(TMP, ignore_errors=True)
print("\n%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
