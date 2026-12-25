#!/usr/bin/env python3
"""journal-dites-test.py (ia-autour-20261225, amélioration 11) : décisions DITES par leur source, raison non précisée, résumé court.
Hors ligne, dans un dossier temporaire (MEDIA_DECISIONS_DITES) ; aucun fichier des autres zones n'est touché ; rien n'est envoyé."""
import json, os, subprocess, sys, tempfile, time

PILE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp(prefix="journal-dites-test-")
os.environ["MEDIA_DECISIONS_DITES"] = os.path.join(TMP, "dites")
os.environ["INTEL_SANS_CHOWN"] = "1"
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(PILE, "scripts/intelligence"))
import journal_ecrire as JE
import journal_nuit as JN

N = KO = 0


def v(nom, cond, detail=""):
    global N, KO
    N += 1
    KO += not cond
    print(("ok    " if cond else "ÉCHEC ") + nom + ((" : " + str(detail)[:400]) if detail and not cond else ""))


M = time.mktime((2026, 12, 25, 9, 0, 0, 0, 0, -1))          # matin : la nuit du 24 est en cours jusqu'à 12:00
Q = M - 6 * 3600                                           # 03:00

# ---- la fonction commune
v("decision() écrit une ligne et rend vrai", JE.decision("qualite/ameliorer", "laisse", "plafond", "le nombre prévu pour la nuit était atteint", "film-603",
                                                          titre="Matrix", go=58.24, classe="qualite", quand=Q, detail="plafond commun : 3 films"))
v("… deuxième zone, même dossier d'essai", JE.decision("sous-titres", "sous_titres_trouves", "langue", "il manquait des sous-titres français", "film-11", titre="Star Wars", langue="fre", quand=Q + 60))
v("… sur disque marqué", JE.decision("rapatriement", "sur_disque", "demande", "tu as demandé à le garder sur le disque", "film-12", titre="Nemo", go=30, quand=Q + 120))
v("raison inconnue : écrite, gardée dans raison_dite, comptée non précisée", JE.decision("sorties/veille", "laisse", "humeur", "", "film-13", titre="Sans raison", quand=Q + 180))
v("effet inconnu : refusé, sans exception", JE.decision("qualite", "detruit", "plafond", "x", "film-1") is False)
v("clé invalide : refusée, sans exception", JE.decision("qualite", "laisse", "plafond", "x", "../etc/passwd") is False and JE.decision("qualite", "laisse", "plafond", "x", None) is False)
v("source invalide : refusée", JE.decision("Qualité !", "laisse", "plafond", "x", "film-1") is False)
os.environ["MEDIA_DECISIONS_DITES"] = "/proc/pas/ici"
v("dossier impossible : rend faux, ne lève jamais (la tâche appelante continue)", JE.decision("qualite", "laisse", "plafond", "x", "film-1") is False)
os.environ["MEDIA_DECISIONS_DITES"] = os.path.join(TMP, "dites")
with open(os.path.join(TMP, "dites", "qualite--ameliorer.jsonl"), "a") as f:
    f.write("{ligne abîmée\n")
dites = JE.lire()
v("lecture : 4 lignes, la ligne abîmée sautée", len(dites) == 4 and sorted(os.listdir(os.path.join(TMP, "dites"))) ==
  ["qualite--ameliorer.jsonl", "rapatriement.jsonl", "sorties--veille.jsonl", "sous-titres.jsonl"], (len(dites), os.listdir(os.path.join(TMP, "dites"))))
x = next(d for d in dites if d["cle"] == "film-13")
v("ligne : dates en nombre, raison_dite gardée", x["raison"] == "non_precisee" and x["raison_dite"] == "humeur" and all(isinstance(d["quand"], int) for d in dites))
v("zones connues : un dossier par bac à sable", JE.LIEUX["qualite"].endswith("config/qualite/decisions-dites") and JE.LIEUX["sous-titres"].startswith("/var/lib/media-bazarr-vo"))

# ---- le journal de nuit : dit > deviné


def l(cle, quoi, pourquoi, source, quand=Q, titre="T", dit=None, regle=""):
    d = {"cle": cle, "titre": titre, "quand": quand, "quoi": quoi, "pourquoi": pourquoi, "regle": regle, "mesure": "", "source": source}
    if dit:
        d["dit"] = dit
    return d


lignes = [l(d["cle"], "x", d["pourquoi"], d["source"], d["quand"], d.get("titre"), dit=d) for d in dites]
lignes += [l("film-603", "report", "quelque chose d'illisible pour les motifs", "file-remux", Q - 30, "Matrix"),      # même décision, devinée : remplacée par la dite
           l("film-20", "report", "motif jamais vu zzz", "file-remux", Q, "Inconnu 1"),
           l("serie-21", "refus", "autre motif jamais vu", "series", Q, "Inconnu 2"),
           l("film-22", "remplace", "meilleure version", "etat.db", Q, "Mieux"), l("film-23", "remplace", "meilleure version", "etat.db", Q, "Mieux 2"),
           l("serie-24", "remplace", "meilleure version", "series", Q, "Série mieux"), l("film-25", "prise", "demande de jmorin", "tickets", Q, "Demandé")]
docs = JN.construire(lignes, M)
doc = docs["2026-12-24"]
dec = {(d["cle"], d["effet"]): d for d in doc["decisions"]}
m = dec[("film-603", "laisse")]
v("décision dite : effet, raison et pourquoi repris tels quels", m["dit"] and m["raison"] == "plafond" and m["pourquoi"] == "Laissé parce que le nombre prévu pour la nuit était atteint.", m)
v("la même décision devinée est remplacée par la dite (une seule ligne)", sum(1 for d in doc["decisions"] if d["cle"] == "film-603") == 1)
i1 = dec[("film-20", "laisse")]
v("raison non reconnue : « raison non précisée », plus « la station a préféré attendre »", i1["raison"] == "non_precisee" and i1["pourquoi"] == "Laissé : raison non précisée." and
  "préféré attendre" not in json.dumps(doc, ensure_ascii=False), i1)
v("… et COMPTÉE (résumé et index)", doc["resume"]["n_non_precisees"] == 3 and doc["resume"]["n_dites"] == 4 and doc["resume"]["n_deduites"] == 6, doc["resume"])
v("… dite dans le résumé long", "(raison non précisée)" in doc["resume"]["phrase"], doc["resume"]["phrase"])
v("sous-titres TROUVÉS et sur disque : dits par la source, donc au résumé", any(f["effet"] == "sous_titres_trouves" and f["n"] == 1 for f in doc["resume"]["faits"]) and
  any(f["effet"] == "sur_disque" for f in doc["resume"]["faits"]) and dec[("film-12", "sur_disque")].get("disque") is True, doc["resume"]["faits"])
v("aucun nom d'outil dans les phrases", not any(o in JN.ic.norm(doc["resume"]["phrase"] + " " + doc["resume_court"] + " ".join(d["pourquoi"] for d in doc["decisions"])).split() for o in JN.OUTILS))
d2 = JN.classer(l("film-30", "x", "", "qualite", dit={"effet": "laisse", "raison": "pas_pret", "pourquoi": "AllDebrid ne l'avait pas en cache"}))
v("pourquoi dit avec un nom d'outil : remplacé par la phrase du code", d2["pourquoi"] == "Laissé parce que la meilleure version n'était pas disponible tout de suite.", d2)

# ---- résumé court (notification du matin)
c = doc["resume_court"]
v("résumé court : l'essentiel d'abord, 80 caractères au plus", c.startswith("2 films et 1 série améliorés, 1 demande") and len(c) <= 80, c)
gros = {"faits": [{"effet": "ameliore", "genre": "film", "n": 125, "texte": ""}, {"effet": "ameliore", "genre": "serie", "n": 112, "texte": ""},
                  {"effet": "a_toi", "genre": "film", "n": 14, "texte": ""}, {"effet": "demande", "genre": "film", "n": 101, "texte": ""},
                  {"effet": "choix", "genre": "film", "n": 12, "texte": ""}, {"effet": "sous_titres_trouves", "genre": "serie", "n": 133, "texte": ""},
                  {"effet": "sur_disque", "genre": "film", "n": 118, "texte": ""}], "laisses": [{"n": 140}]}
cg = JN.resume_court(gros)
v("résumé court : jamais plus de 80 caractères, jamais coupé au milieu d'un morceau", len(cg) <= 80 and not cg.endswith(("…", ",", " ")) and cg.startswith("125 films et 112 séries améliorés"), (len(cg), cg))
v("résumé court : exemple de la consigne", JN.resume_court({"faits": [{"effet": "ameliore", "genre": "film", "n": 5}, {"effet": "ameliore", "genre": "serie", "n": 1},
                                                                    {"effet": "demande", "genre": "film", "n": 1}, {"effet": "demande", "genre": "serie", "n": 4}], "laisses": []}) ==
  "5 films et 1 série améliorés, 5 demandes")
v("résumé court : nuit calme", JN.resume_court({"faits": [], "laisses": []}) == "Nuit calme")
v("le résumé long ne change pas de forme", doc["resume"]["phrase"].startswith("2 films améliorés, 1 série améliorée") and doc["resume"]["phrase"].endswith("."), doc["resume"]["phrase"])

# ---- cumul : une nuit écrite avant (raison « autre ») est relue en « non précisée » ; écriture, index, élément du centre
anc = {"2026-12-24": {"nuit": "2026-12-24", "debut": doc["debut"], "fin": doc["fin"], "decisions": [
    {"quand": int(Q), "cle": "film-40", "titre": "Vieux", "genre": "film", "effet": "laisse", "raison": "autre", "pourquoi": "Laissé parce que la station a préféré attendre.",
     "source": "series", "detail": "", "fois": 1}], "mesures": {"n": 0, "par_type": {}, "lignes": []}}}
d3 = JN.construire([], M, anc)["2026-12-24"]
v("nuit d'avant : « autre » relu « non précisée »", d3["decisions"][0]["raison"] == "non_precisee" and "préféré attendre" not in json.dumps(d3, ensure_ascii=False), d3["decisions"])
dos = os.path.join(TMP, "decisions")
JN.mettre_a_jour(lignes, dos, M + 4 * 3600, vrai_plafond=False)            # 13:00 : la nuit du 24 est close
idx = json.load(open(os.path.join(dos, "nuits", "index.json"), encoding="utf-8"))
n0 = next(n for n in idx["nuits"] if n["nuit"] == "2026-12-24")
v("index : resume_court, n_non_precisees, n_dites par nuit", n0["resume_court"] == c and n0["n_non_precisees"] == 3 and n0["n_dites"] == 4, n0)
fich = json.load(open(os.path.join(dos, "nuits", "2026-12-24.json"), encoding="utf-8"))
v("fichier de la nuit : champ resume_court (80 au plus), résumé long intact", fich["resume_court"] == c and len(fich["resume_court"]) <= 80 and fich["resume"]["phrase"] == doc["resume"]["phrase"])
el = JN.element_matin(idx, M + 4 * 3600)
v("élément « nuit » du centre : resume_court à côté de la phrase longue", el and el[0]["resume_court"] == c and el[0]["phrase"] == doc["resume"]["phrase"] and el[0]["type"] == "nuit", el)

# ---- correctifs prêts : s'appliquent encore (ou sont déjà appliqués), sans que rien ne soit touché ici
cs = os.path.join(PILE, "plan/ia-autour-20261225/correctifs-sources")
noms = sorted(n for n in os.listdir(cs) if n.endswith(".patch"))
v("un correctif par zone (qualité, sorties, sous-titres, rapatriement)", [n.split("-")[0] for n in noms] == ["qualite", "rapatriement", "sorties", "sous"], noms)
for n in noms:
    a = subprocess.run(["git", "-C", PILE, "apply", "--check", os.path.join(cs, n)], capture_output=True, text=True)
    b = subprocess.run(["git", "-C", PILE, "apply", "--check", "-R", os.path.join(cs, n)], capture_output=True, text=True)
    v("correctif %s : s'applique tel quel (ou est déjà appliqué)" % n, a.returncode == 0 or b.returncode == 0, a.stderr)
    t = open(os.path.join(cs, n), encoding="utf-8").read()
    v("correctif %s : appelle la fonction commune, n'ajoute que des lignes" % n, "JE.decision(" in t and "journal_ecrire" in t and
      sum(1 for x in t.splitlines() if x.startswith("-") and not x.startswith("---")) <= 1, n)
print("%d vérifications, %d échec(s)" % (N, KO))
sys.exit(1 if KO else 0)
