#!/usr/bin/env python3
"""pwa-suite-20261224 (lot E) : deux versions gardées (contrat station 2d23f96). Essai HORS LIGNE : fichiers fabriqués dans un dossier
temporaire, box et Radarr remplacés par des doublures ; aucune requête vers la box, la TV, Radarr ou la station ; aucune décision réelle.
1. versions-gardees.json : lecture, refus des chemins hors movies/ ; « Version avec piste française » principale pour Enfants et règle VF.
2. TV : la fiche principale n'est jamais la version gardée ; la version gardée est lue par sa fiche Kodi, sinon par son chemin sur le partage.
3. Téléphone : type « mv » (jeton, fichier relu depuis versions-gardees.json, jamais depuis le client).
4. retours.json « gardée à côté » : phrase, pas de bouton « Revenir ».
5. Cartes : « Garder les deux » (place dite, conseillé pour une perte d'édition ou de VF), décision garder_les_deux.
Usage : python3 -I pwa-lote-20261225-tests.py [DOSSIER_APP]"""
import importlib, json, os, sys, tempfile, types

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
TMP = tempfile.mkdtemp(prefix="pwa-lote-")
E = {"DEMANDES_ETAT": "etat.db", "A_CHOISIR": "a-choisir.json", "A_CHOISIR_DECISIONS": "decisions", "PISTES_AUDIO": "pistes-audio.json",
     "A_CHOISIR_RETOURS": "retours.json", "VERSIONS_GARDEES": "versions-gardees.json"}
for k, v in E.items():
    os.environ[k] = os.path.join(TMP, v)
os.environ["DEMANDES_SECRET"] = "essai-lote"
sys.path.insert(0, APP)
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


def ecrire(n, d):
    with open(os.environ[n], "w", encoding="utf-8") as f:
        json.dump(d, f)


IMAX = "/data/library/movies/Essai (2021) {tmdb-634649} - Version IMAX/Essai (2021) {tmdb-634649} {edition-IMAX} [WEBDL-2160p][DTS-HD MA 5.1][x265].mkv"
VF = "/data/library/movies/Thor (2017) {tmdb-284053} - Version VF/Thor (2017) {tmdb-284053} [WEBDL-1080p][AC3 5.1][x264].mkv"
ecrire("VERSIONS_GARDEES", {"genere": "x", "films": {
    "634649": [{"id": "634649-imax", "version": "IMAX", "libelle": "Autre version : IMAX", "radarr_id": 246, "taille_go": 92.6, "fichier": IMAX}],
    "284053": [{"id": "284053-vf", "version": "VF", "libelle": "Version avec piste française", "radarr_id": 291, "taille_go": 12.9, "fichier": VF}],
    "1": [{"id": "1-x", "version": "X", "libelle": "Hors racine", "fichier": "/etc/passwd"},
          {"id": "1-y", "version": "Y", "libelle": "Remontée", "fichier": "/data/library/movies/../../etc/x.mkv"}]}})
G = importlib.import_module("gardees")
verifier("versions-gardees.json lu : une version par film", [x["id"] for x in G.pour(634649)] == ["634649-imax"] and G.par_id("284053-vf")["version"] == "VF")
verifier("chemin hors de movies/ ou avec « .. » refusé", G.pour(1) == [] and G.par_id("1-x") is None)
verifier("VF principale pour le profil Enfants", G.pour_fiche(284053, "enfants", "MULTi / VF")["principale"] == "284053-vf")
verifier("VF principale pour une règle de langue VF", G.pour_fiche(284053, "parent", "VF (film français)")["principale"] == "284053-vf")
verifier("règle VO + ST FR : la meilleure version reste principale, la VF en seconde entrée", G.pour_fiche(284053, "parent", "VO + sous-titres FR")["principale"] == "")
verifier("IMAX jamais principale par la règle de langue", G.pour_fiche(634649, "enfants", "")["principale"] == "")
verifier("fichier absent : rien", (os.rename(os.environ["VERSIONS_GARDEES"], os.environ["VERSIONS_GARDEES"] + ".x") or True) and G.pour_fiche(634649, "parent", "") is None
         and (os.rename(os.environ["VERSIONS_GARDEES"] + ".x", os.environ["VERSIONS_GARDEES"]) or True))
G._CACHE.update(m=None)

# --- TV : doublures de la box (aucune requête réelle)
T = importlib.import_module("tv")
FILMS = [{"movieid": 10, "title": "Essai", "uniqueid": {"tmdb": "634649"}, "file": "smb://station/media/movies/Essai (2021) {tmdb-634649} - Version IMAX/" + os.path.basename(IMAX)},
         {"movieid": 11, "title": "Essai", "uniqueid": {"tmdb": "634649"}, "file": "smb://station/media/movies/Essai (2021) {tmdb-634649}/Essai.Remux.mkv"},
         {"movieid": 20, "title": "Thor", "uniqueid": {"tmdb": "284053"}, "file": "smb://station/media/movies/Thor (2017) {tmdb-284053}/Thor.Remux.mkv"}]
ENVOIS = []
T.memo = lambda cle, ttl, f: FILMS
T.rpc = lambda m, p=None, delai=4: ENVOIS.append((m, p)) or ({} if m != "Player.GetActivePlayers" else [])
T.lecteur = lambda: (None, None)
T.profil_kodi = lambda: "Parent"
T.CTX["journaliser"] = lambda *a: None
verifier("TV : la fiche principale n'est jamais la version gardée (deux fiches du même TMDb)", T.film_kodi(634649)["movieid"] == 11)
verifier("TV : la version gardée est lue par sa propre fiche Kodi", T.film_kodi(634649, G.par_id("634649-imax"))["movieid"] == 10)
verifier("TV : version pas encore scannée : son chemin sur le partage, à côté de la principale",
         T.fichier_version_kodi(284053, G.par_id("284053-vf")) == "smb://station/media/movies/" + VF[len("/data/library/movies/"):])
r = T.lire("movie", 284053, version="284053-vf", titre="Thor")
verifier("TV : lire(version) ouvre le fichier de la version gardée (doublure, rien n'est envoyé)", r["ok"] and ENVOIS[-1][0] == "Player.Open"
         and ENVOIS[-1][1]["item"]["file"].endswith(os.path.basename(VF)))
T._DERNIER["t"] = 0
r = T.lire("movie", 284053, version="634649-imax")
verifier("TV : identifiant d'un autre film refusé", not r["ok"])
verifier("TV : la version vient de la requête (id), jamais un chemin", 'str(c.get("version") or "")[:40]' in lire("tv.py") and "corps.version=o.version" in lire("tv.js"))

# --- téléphone : type « mv »
M = importlib.import_module("mobile")
M.CTX["arr"] = lambda g, p: {"title": "Essai", "year": 2021, "tmdbId": 634649, "runtime": 148, "genres": [], "originalLanguage": {"name": "English"}} if p == "movie/246" else None
M.CTX["Erreur"] = RuntimeError
i = G.ident(G.par_id("634649-imax"), 634649)
r = M._resoudre("mv", i)
verifier("téléphone : « mv » résout le fichier de versions-gardees.json (Radarr contrôlé : même TMDb)", r["chemin"] == IMAX and r["tmdb"] == 634649 and r["version"] == "634649-imax")
verifier("téléphone : jeton « mv » accepté, signé", M.lire_jeton(M.jeton("mv", i)) == ("mv", i))
try:
    M._resoudre("mv", 284053 * 100 + 5)
    refus = False
except M.Refus:
    refus = True
verifier("téléphone : rang inconnu refusé", refus)
verifier("téléphone : la route info accepte « mv » ; bloc de mobile.js réutilisé", '"mv": "mv"' in lire("mobile.py") and "window.blocTelephoneVersion=" in lire("mobile.js"))

# --- retours.json et feuille « Versions et qualité »
importlib.import_module("versions_lib"), importlib.import_module("son_lib")
R = importlib.import_module("regarder")
ecrire("A_CHOISIR_RETOURS", {"films": [{"ticket": "20261225-040940-ach5ebc", "tmdb": 634649, "cle": "634649-retour", "possible": False,
                                        "message": "ton ancienne version est gardée à côté (Autre version : IMAX) : les deux sont là"}]})
rt = R.retour(634649)
verifier("retours.json « gardée à côté » : la phrase, pas de bouton « Revenir »", rt == {"possible": False, "deux": True,
         "message": "ton ancienne version est gardée à côté (Autre version : IMAX) : les deux sont là"})
js = lire("regarder.js")
verifier("feuille : phrase « les deux sont là » à la place du bouton ; image, son, durée de chaque version gardée", "v.retour&&v.retour.deux" in js
         and "const pied=[x.taille_txt,x.duree_txt,x.etat]" in js and "<dt>Image</dt>" in js and "<dt>Son</dt>" in js   # c0b988e (ECARTS B6) : la durée est dans le pied de la carte
         and "data-rg-gardee" in js)

# --- cartes « Garder les deux »
ecrire("A_CHOISIR", {"films": [{"cle": "634649-abc", "tmdb": 634649, "titre": "Essai", "possede": {"edition": "IMAX", "taille_go": 92.6}, "candidate": {},
                                "perd": "Tu perds l'édition IMAX.", "pertes": ["imax"],
                                "garder_les_deux": {"possible": True, "version": "IMAX", "libelle": "Garder les deux",
                                                    "explication": "Tu prends la nouvelle version et tu gardes aussi ton édition IMAX, à côté."}},
                               {"cle": "1-def", "tmdb": 1, "titre": "Sans", "possede": {}, "candidate": {}, "perd": "Rien de mesuré en moins."}]})
a = R.a_choisir()["films"]
g = a[0]["garder_les_deux"]
verifier("carte : « Garder les deux » avec la place prise dite", g["possible"] and "92,6 Go" in g["place"] and g["explication"].startswith("Tu prends"))
verifier("carte sans le champ : pas d'action", a[1]["garder_les_deux"] is None)
ok, _ = R.decider("634649-abc", "garder_les_deux", "parent")
with open(os.path.join(os.environ["A_CHOISIR_DECISIONS"], "634649-abc.json")) as f:
    d = json.load(f)
verifier("décision garder_les_deux écrite (cle, tmdb, decision) dans le dossier temporaire", ok and d["decision"] == "garder_les_deux" and d["tmdb"] == 634649 and d["cle"] == "634649-abc")
verifier("garder_les_deux refusé quand la station ne le propose pas", not R.decider("1-def", "garder_les_deux", "parent")[0])
verifier("carte : conseillé pour une perte d'édition ou de VF, confirmation avec la place", "Conseillé : " in js and 'data-choix="garder_les_deux"' in js
         and 'window.confirmerFeuille("Garder les deux"' in js)

# --- fiche
dj = lire("design.js")
verifier("fiche : seconde entrée sous le bouton principal, VF principale si demandé", "d.versions_gardees" in dj and "VG.principale" in dj and "window.versionGardee" in dj)
verifier("fiche : feuille de la version gardée (TV + téléphone), chargée après l'affichage", "window.versionGardee=" in lire("gardees.js")
         and 'data-plus-tard src="/gardees.js' in lire("page.html"))
print(f"lot E : {OK} ok, {KO} échec(s)")
sys.exit(1 if KO else 0)
