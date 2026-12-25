#!/usr/bin/env python3
"""gouts-profil-test.py (ia-autour-20261225, amélioration 10) : goûts corrigeables, hors ligne, dans un dossier temporaire.
Gestes fabriqués ; rien n'est écrit dans les données de la station ; aucun réseau, aucun modèle."""
import json, os, subprocess, sys, tempfile, time

PILE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp(prefix="gouts-test-")
os.environ["INTEL_SORTIE"] = TMP
os.environ["INTEL_SANS_CHOWN"] = "1"
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(PILE, "scripts/intelligence"))
import gouts_profil as G
import criteres as C
import saison_suivante as S

N = KO = 0


def v(nom, cond, detail=""):
    global N, KO
    N += 1
    KO += not cond
    print(("ok    " if cond else "ÉCHEC ") + nom + ((" : " + str(detail)[:300]) if detail and not cond else ""))


M = time.mktime((2026, 12, 25, 18, 0, 0, 0, 0, -1))
J24 = time.mktime((2026, 12, 24, 21, 0, 0, 0, 0, -1))
os.makedirs(G.GESTES)


def geste(nom, **k):
    with open(os.path.join(G.GESTES, nom + ".json"), "w", encoding="utf-8") as f:
        json.dump(k, f)


geste("a1", quand=J24, profil="parent", sorte="genre", valeur="horreur", geste="pas_pour_moi", raison="trop violent")
geste("a2", quand=J24 + 10, profil="parent", sorte="personne", valeur="Tom  Hanks", geste="pas_pour_moi")
geste("a3", quand=J24 + 20, profil="parent", sorte="titre", cle="film-3", geste="pas_pour_moi")
geste("a4", quand=J24 + 30, profil="parent", sorte="genre", valeur="Science-Fiction", geste="plus_comme_ca")
geste("a5", quand=J24 + 40, profil="parent", sorte="titre", cle="serie-7", geste="pas_pour_moi")
geste("a6", quand=M - 60, profil="parent", sorte="genre", valeur="Horreur", geste="annuler")                       # défait a1
geste("a7", quand=J24 + 5, profil="parent", sorte="titre", cle="film-9", geste="plus_comme_ca")
geste("a8", quand=J24 + 50, profil="parent", sorte="titre", cle="film-9", geste="pas_pour_moi")                    # le plus récent gagne
geste("b1", quand=J24, profil="camille", sorte="genre", valeur="Guerre", geste="pas_pour_moi")
geste("x1", quand="hier", profil="parent", sorte="genre", valeur="Horreur", geste="pas_pour_moi")                  # date pas un nombre
geste("x2", quand=J24, profil="parent", sorte="genre", valeur="Tartiflette", geste="pas_pour_moi")                 # genre inconnu
geste("x3", quand=J24, profil="parent", sorte="titre", cle="../../etc", geste="pas_pour_moi")                      # clé invalide
geste("x4", quand=J24, profil="parent", sorte="genre", valeur="Drame", geste="effacer")                            # geste inconnu
geste("x5", quand=J24, profil="inconnu", sorte="genre", valeur="Drame", geste="pas_pour_moi")                      # profil inconnu
with open(os.path.join(G.GESTES, "x6.json"), "w") as f:
    f.write("{pas du json")
avant = sorted(os.listdir(G.GESTES))

gestes, ignores = G.lire_gestes()
v("gestes valides lus, les mauvais ignorés avec leur raison (un fichier illisible n'arrête rien)", len(gestes) == 10 and len(ignores) == 5 and
  all(x["pourquoi"] for x in ignores), (len(gestes), ignores))
F = G.calculer(gestes, ["parent", "camille", "enfants"], {"film-3": "Avengers : Endgame", "film-9": "La La Land"}, M)
j = F["parent"]
v("le geste le plus récent gagne : horreur écarté puis annulé = plus écarté", not j["genres"]["ecartes"] and any(a["valeur"] == "Horreur" for a in j["annules"]), j["genres"])
v("le geste le plus récent gagne : film voulu puis écarté = écarté", [x["cle"] for x in j["titres"]["ecartes"]].count("film-9") == 1 and not j["titres"]["voulus"])
v("genre voulu rangé à part", [x["valeur"] for x in j["genres"]["voulus"]] == ["Science-Fiction"])
v("personne : valeur nettoyée", [x["valeur"] for x in j["personnes"]["ecartes"]] == ["Tom Hanks"])
e3 = next(x for x in j["titres"]["ecartes"] if x["cle"] == "film-3")
v("phrase affichable avec la date en mots", e3["phrase"] == "Tu as dit : pas pour moi, le 24 décembre" and e3["titre"] == "Avengers : Endgame" and
  isinstance(e3["quand"], int), e3)
h = F["camille"]["genres"]["ecartes"][0]
v("chaque profil a ses goûts ; la raison est gardée quand elle est dite", h["valeur"] == "Guerre" and not F["enfants"]["n_gestes"] and
  G.calculer(gestes[:1], ["parent"], {}, M)["parent"]["genres"]["ecartes"][0]["phrase"] == "Tu as dit : pas pour moi, le 24 décembre (« trop violent »)")
v("année dite quand ce n'est pas l'année en cours", G.jour_long(time.mktime((2025, 3, 1, 12, 0, 0, 0, 0, -1)), M) == "le 1er mars 2025")
v("geste d'un profil inconnu : sans effet", "inconnu" not in F)
v("phrase de synthèse", j["phrase"] == "4 écartés ; 1 voulu en plus." and F["enfants"]["phrase"].startswith("Tu n'as encore rien"), j["phrase"])

# ---- le script entier, dans le dossier temporaire
env = dict(os.environ, INTEL_MAINTENANT=str(M))
r = subprocess.run([sys.executable, "-I", os.path.join(PILE, "scripts/intelligence/gouts_profil.py"), "--simuler"], capture_output=True, text=True, env=env)
v("--simuler n'écrit rien", r.returncode == 0 and sorted(os.listdir(TMP)) == ["gouts"] and sorted(os.listdir(G.DOSSIER)) == ["decisions"], (r.stderr, os.listdir(G.DOSSIER)))
r = subprocess.run([sys.executable, "-I", os.path.join(PILE, "scripts/intelligence/gouts_profil.py"), "--appliquer"], capture_output=True, text=True, env=env)
fj = G.charger("parent")
v("--appliquer écrit un fichier par profil et l'état", r.returncode == 0 and fj and fj["contrat"] == 1 and os.path.exists(os.path.join(G.DOSSIER, "etat.json")), r.stderr)
v("aucun geste effacé ni déplacé", sorted(os.listdir(G.GESTES)) == avant)
v("rien d'autre n'est écrit (pas de pour-toi.json)", sorted(os.listdir(TMP)) == ["gouts"] and
  all(n.endswith(".json") and n.split(".")[0] in ("parent", "camille", "enfants", "etat") for n in os.listdir(G.DOSSIER) if n != "decisions"), os.listdir(G.DOSSIER))
et = json.load(open(os.path.join(G.DOSSIER, "etat.json")))
v("état : gestes ignorés comptés et dits", et["n_ignores"] == 6 and et["gestes_lus"] == 10, et)
v("toutes les dates sont des nombres", all(isinstance(x["quand"], int) for s in ("genres", "personnes", "titres") for k in ("ecartes", "voulus") for x in fj[s][k]) and isinstance(fj["genere"], int))
r = subprocess.run([sys.executable, "-I", os.path.join(PILE, "scripts/intelligence/gouts_profil.py"), "--retour"], capture_output=True, text=True, env=env)
v("--retour met les fichiers de côté, garde les gestes", G.charger("parent") is None and sorted(os.listdir(G.GESTES)) == avant and
  any(n.startswith("parent.json.retour-") for n in os.listdir(G.DOSSIER)))
r = subprocess.run([sys.executable, "-I", os.path.join(PILE, "scripts/intelligence/gouts_profil.py"), "--effacer"], capture_output=True, text=True, env=env)
v("mode inconnu refusé", r.returncode == 2)

# ---- usage : recherche par phrase (criteres.filtrer) avec la fiche telle qu'elle est écrite


def it(cle, titre, **k):
    d = {"cle": cle, "type": "movie", "sorte": "film", "titre": titre, "annee": 2000, "duree_min": 100, "genres": [], "enfants": False, "image": 1, "son": 1,
         "remux": False, "dv": False, "langues": ["fre"], "sous_titres": [], "vu": {}, "ou": "mediatheque", "note": 6.0, "langue_orig": "en", "saisons": None}
    d.update(k)
    return d


CAT = [it("film-1", "Seul au monde", note=7.7), it("film-3", "Avengers : Endgame", note=8.2, genres=["Action"]), it("film-4", "Iron Man", note=7.6, genres=["Action"]),
       it("film-5", "Dunkerque", note=7.5, genres=["Guerre"]), it("film-9", "La La Land", note=7.9)]
LEX = {"personnes": {"tom hanks": ["film-1"]}, "noms_famille": {"hanks": "tom hanks"}, "roles": {}, "affichage": {"tom hanks": "Tom Hanks"}, "titres": []}
c = C.comprendre("un film", LEX, M)["criteres"]
r = C.filtrer(c, CAT, "parent", ["parent"], LEX, 20, gouts=fj)
k = [x["cle"] for x in r["items"]]
v("recherche : titres écartés retirés (film-3, film-9), personne écartée en fin de liste", k == ["film-4", "film-5", "film-1"] and r["gouts"]["retires"] == 2 and r["gouts"]["relegues"] == 1, (k, r.get("gouts")))
r = C.filtrer(C.comprendre("un film avec tom hanks", LEX, M)["criteres"], CAT, "parent", ["parent"], LEX, 20, gouts=fj)
v("recherche : personne écartée mais DEMANDÉE dans la phrase : rendue normalement", [x["cle"] for x in r["items"]] == ["film-1"] and r["gouts"]["relegues"] == 0, r.get("gouts"))
r = C.filtrer(c, CAT, "camille", ["parent", "camille"], LEX, 20, gouts=G.calculer(gestes, ["camille"], {}, M)["camille"])
v("recherche : chaque profil a son effet (Camille : guerre en fin de liste, rien de retiré)", [x["cle"] for x in r["items"]][-1] == "film-5" and r["n"] == 5)
v("recherche : sans goûts, rien ne change", [x["cle"] for x in C.filtrer(c, CAT, "parent", ["parent"], LEX, 20)["items"]][0] == "film-3")

# ---- usage : saison suivante (série écartée = jamais proposée, jamais demandée seule en son nom)
props = {"parent": [{"cle": "serie-7", "saison": 2}, {"cle": "serie-8", "saison": 3}], "camille": [{"cle": "serie-7", "saison": 2}]}
auto = [{"cle": "serie-7", "saison": 2, "profil": "parent"}, {"cle": "serie-8", "saison": 3, "profil": "parent"}]
p2, a2, ret = S.ecarter_gouts(props, auto, {"parent": fj, "camille": None})
v("saison suivante : série écartée retirée des propositions du profil, pas de celles des autres",
  [x["cle"] for x in p2["parent"]] == ["serie-8"] and [x["cle"] for x in p2["camille"]] == ["serie-7"] and ret == [("parent", "serie-7")], (p2, ret))
v("saison suivante : jamais demandée seule au nom de ce profil", [x["cle"] for x in a2] == ["serie-8"])
v("saison suivante : sans fiche de goûts, rien ne change", S.ecarter_gouts(props, auto, {})[:2] == (props, auto))
v("saison suivante : toujours INACTIVE (aucune clé active dans les réglages)", not S.actif())

# ---- unités
u = os.path.join(PILE, "scripts/intelligence")
pa = open(os.path.join(u, "media-intelligence-gouts.path"), encoding="utf-8").read()
se = open(os.path.join(u, "media-intelligence-gouts.service"), encoding="utf-8").read()
v("unité .path : surveille le dossier des gestes et lance le recalcul", "PathChanged=/srv/media-stack/config/demandes/data/intelligence/gouts/decisions" in pa and
  "Unit=media-intelligence-gouts.service" in pa and "gouts_profil.py --appliquer" in se)
v("unité : nom couvert par le bac à sable commun (media-intelligence-*, sans réseau)", os.path.isdir(os.path.join(u, "media-intelligence-.service.d")))
kit = open(os.path.join(PILE, "installation/serveur/kit.py"), encoding="utf-8").read()
v("unité déclarée dans le kit", '"media-intelligence-gouts.path"' in kit)
print("%d vérifications, %d échec(s)" % (N, KO))
sys.exit(1 if KO else 0)
