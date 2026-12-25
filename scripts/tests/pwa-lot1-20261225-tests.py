#!/usr/bin/env python3
"""pwa-suite-20261224 (lot 1, cohérence restante, 25/12) : essais HORS LIGNE.
- « En cours » d'une amélioration : l'échec écrit par la station est dit « échec » avec la cause en mots simples, jamais « envoyée » ;
  « envoyé » donne l'heure de la demande, puis « rien reçu » au-delà de 2 h (serveur.amel_item, extrait du fichier sans lancer le serveur).
- Bilan : les 12 semaines viennent de la même source que le Bilan annuel et le récap (retro.evenements).
- Un seul vocabulaire (« Trouvable » pour un titre trouvable, « Médiathèque » partout).
- Contrôle de nuit : sous-titres générés dits « français généré », sans « reconnaissance de la parole ».
- Saison : état du lien de streaming (clé saison:…) pour « Garder la saison sur le disque ».
- Durée et édition d'une version longue d'après le fichier.
Aucun réseau, aucune écriture hors d'un dossier temporaire.
Usage : python3 -I pwa-lot1-20261225-tests.py [DOSSIER_APP]"""
import ast, datetime, importlib, json, os, re, sys, tempfile, time, types

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
TMP = tempfile.mkdtemp(prefix="pwa-lot1-")
os.environ["LIENS_ETAT"] = os.path.join(TMP, "liens.json")
os.environ["VERSIONS_REELLES"] = os.path.join(TMP, "reelles.json")
sys.path.insert(0, APP)
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- amel_item (extrait de serveur.py)
src = lire("serveur.py")
arbre = ast.parse(src)
fn = next(n for n in arbre.body if isinstance(n, ast.FunctionDef) and n.name == "amel_item")
G = {"re": re, "time": time, "AMEL_ACTIFS": ("demande", "quota", "envoye"), "AMEL_RECENT": 3 * 3600,
     "etat_titre": lambda *a: ("telechargement", "42 %", 42)}
exec(compile(ast.Module(body=[fn], type_ignores=[]), "amel_item", "exec"), G)
amel = G["amel_item"]
now = time.time()
msg = ("32 prises marquées en échec depuis l'envoi (marquées par le client du débrideur, en général : version absente de son cache) : arrêté. "
       "Nouvel essai par la file habituelle, une saison à la fois, sous le budget des indexeurs.")
r = amel("tv", {"id": 91}, {"etat": "echec", "message": msg, "maj": now - 600}, [], [], now)
verifier("échec de la station : code « echec »", r and r[0] == "echec")
verifier("échec : cause en mots simples (32 essais refusés)", r and "32 essais refusés" in r[1] and "fournisseur" in r[1])
verifier("échec : jamais « envoyée », ni « débrideur », ni « indexeur »", r and not re.search(r"envoy|débrideur|indexeur", r[1]))
verifier("échec ancien (plus de 48 h) : rien", amel("tv", {"id": 91}, {"etat": "echec", "message": msg, "maj": now - 50 * 3600}, [], [], now) is None)
r = amel("movie", {"id": 5}, {"etat": "envoye", "maj": now - 600}, [], [], now)
verifier("envoyé récent : heure de la demande, pas « envoyée »", r and r[0] == "attente" and "demandée à" in r[1] and "envoy" not in r[1])
r = amel("movie", {"id": 5}, {"etat": "envoye", "maj": now - 3 * 3600}, [], [], now)
verifier("envoyé il y a 3 h : « rien reçu depuis plus de 2 h »", r and "rien reçu" in r[1])
r = amel("movie", {"id": 5}, {"etat": "envoye", "maj": now - 60}, [{"movieId": 5}], [], now)
verifier("envoyé et dans la file : progression réelle", r and r[0] == "telechargement" and r[2] == 42)
verifier("plus aucun libellé fixe « Meilleure version envoyée »", "Meilleure version envoyée" not in src)

# ---------------------------------------------------------------- Bilan : semaines depuis retro.evenements
B = importlib.import_module("biblio")
rel = os.path.join(TMP, "releve.json")
auj = datetime.date.today()
with open(rel, "w", encoding="utf-8") as f:
    json.dump({"maj": int(now), "films": [], "series": [{"id": 1, "titre": "S", "tmdb": "1", "vus": 1, "total": 3, "der": auj.isoformat(), "genres": []}],
               "episodes": [{"s": 1, "vu": 1, "der": auj.isoformat(), "min": 40}]}, f)
B.RELEVE = rel
faux = types.ModuleType("retro")
faux.evenements = lambda: ([{"date": auj, "type": "episode", "min": 40}, {"date": auj, "type": "episode", "min": 40},
                            {"date": auj, "type": "episode", "min": 40}, {"date": auj, "type": "movie", "min": 120}], None, {}, {}, {})
sys.modules["retro"] = faux
st = B.stats()
sem = st["semaines"][-1]
verifier("semaine en cours : 3 épisodes et 1 film (journal, pas le relevé seul)", sem["episodes"] == 3 and sem["films"] == 1)
verifier("source des semaines annoncée « journal »", st.get("source_semaines") == "journal")
faux.evenements = lambda: (_ for _ in ()).throw(RuntimeError("x"))
st = B.stats()
verifier("journal illisible : repli sur le relevé, sans planter", st.get("source_semaines") == "releve" and st["semaines"][-1]["episodes"] == 1)
del sys.modules["retro"]

# ---------------------------------------------------------------- vocabulaire et nom
page, man = lire("page.html"), json.loads(lire("manifest.webmanifest"))
verifier("nom installé : Médiathèque", man.get("name") == "Médiathèque" and man.get("short_name") == "Médiathèque")
verifier("titre de page et en-tête : Médiathèque", "<title>Médiathèque</title>" in page and 'content="Médiathèque"' in page and '"Mes demandes"' not in page)
verifier("badge « Trouvable » (plus « Dispo »)", '<span class="bd dispo">Trouvable</span>' in page and ">Dispo<" not in page)
verifier("dispo.py : « Trouvable tout de suite », plus « Disponible maintenant »",
         "Trouvable tout de suite" in lire("dispo.py") and '"Disponible maintenant"' not in lire("dispo.py"))

# ---------------------------------------------------------------- contrôle de nuit : sous-titres générés
RT = importlib.import_module("retro")
integ = os.path.join(TMP, "rapport.json")
with open(integ, "w", encoding="utf-8") as f:
    json.dump({"maj": 1, "problemes": [{"cat": "sous-titres", "genere": True, "texte": "français généré : seuls des sous-titres produits par reconnaissance de la parole (.ia.fr.srt)"},
                                       {"cat": "desynchro", "texte": "autre"}]}, f)
RT.INTEGRITE = integ
d = RT.integrite("parent")
t = d["problemes"][0]["texte"]
verifier("sous-titres générés : « français généré », sans « reconnaissance de la parole » ni nom de fichier",
         "français généré" in t and "parole" not in t and ".srt" not in t)
verifier("autres problèmes inchangés", d["problemes"][1]["texte"] == "autre")
verifier("profil Enfants : rien", RT.integrite("enfants") == {"absent": True})

# ---------------------------------------------------------------- saison : lien de streaming
fv = types.ModuleType("versions")
fv.cible = lambda genre, tmdb, s=None, e=None: CIBLES.get(tmdb) or {"arr_id": None, "actuelles": [], "nom": ""}
sys.modules["versions"] = fv
sys.modules["versions_lib"] = types.ModuleType("versions_lib")
R = importlib.import_module("regarder")
with open(os.environ["LIENS_ETAT"], "w", encoding="utf-8") as f:
    json.dump({"titres": {"saison:X (2020) {tvdb-1}:S02": {"etat": "a-renouveler", "type": "saison", "tmdb": 77, "saison": 2, "episodes": 10, "episodes_morts": 3,
                                                           "message": "La station renouvelle le lien.", "proposition": {"possible": True, "besoin_go": 20.5, "texte": "place ok"}},
                          "saison:X (2020) {tvdb-1}:S01": {"etat": "pret", "type": "saison", "tmdb": 77, "saison": 1}}}, f)
v = R.vue_saison(77, 2)
verifier("saison 2 : lien à renouveler, 3 épisodes sur 10, proposition de garde", v["lien"]["etat"] == "a-renouveler" and v["episodes_morts"] == 3
         and v["lien"]["proposition"]["possible"] is True)
verifier("saison 1 : prête", R.vue_saison(77, 1)["lien"]["etat"] == "pret")
verifier("saison inconnue : aucun lien (rien affiché)", R.vue_saison(77, 9)["lien"] is None)
js = lire("regarder.js")
verifier("page : bouton « Garder la saison N sur le disque » envoyé avec la saison", "data-rg-garder-saison" in js and "saison:+saison" in js)

# ---------------------------------------------------------------- durée et édition d'après le fichier
CIBLES = {}


def cible(nom, runtime, duree, edition=""):
    return {"arr_id": 1, "nom": "F", "duree": duree, "titre": {"movieFile": {"mediaInfo": {"runTime": runtime}}},
            "actuelles": [{"id": "a", "nom": nom, "res_txt": "4K", "hdr_txt": "", "source_txt": "Remux", "audio": "TrueHD", "canaux": "7.1",
                           "langues": "VO", "edition": edition, "taille": 80e9, "tier": 9, "provenance": "H", "actuelle": True}]}


CIBLES[120] = cible("LOTR.2001.2160p.REMUX-GRP", "3:48:10", 179)
x = R.vue(120)["versions"][0]
verifier("nom muet, 228 min contre 179 : « Version longue (d'après la durée…) »", x["edition"].startswith("Version longue (d'après la durée") and x["duree_txt"] == "3 h 48")
CIBLES[49051] = cible("Hobbit.2012.Extended.2160p.REMUX-GRP", "2:49:00", 169, "Version longue")
x = R.vue(49051)["versions"][0]
verifier("« Version longue » mais durée cinéma : dit « à vérifier »", "à vérifier" in x["edition"])
CIBLES[3] = cible("Film.2020.2160p.REMUX-GRP", "1:52:00", 112)
x = R.vue(3)["versions"][0]
verifier("film ordinaire : pas d'édition inventée", x["edition"] == "" and x["duree_txt"] == "1 h 52")

# ---------------------------------------------------------------- Ma liste sur l'accueil
vj = lire("vitrine.js")
# 26/12 : le lot Accueil (9d72985) a rangé, entre les deux, ce qui se lit tout de suite (Reprendre, Nouveau chez toi, rayons avec raison)
_o = re.findall(r'"([\w-]+)"', vj[vj.index("const ORDRE=["):].split("]", 1)[0])
verifier("rayon « Ma liste » rangé après « En cours » et avant les suggestions, les sorties et les sagas",
         _o.index("s-encours") < _o.index("s-maliste") < min(_o.index(x) for x in ("s-coll", "s-vient", "s-pourtoi", "s-dispo", "s-bientot", "s-sagas", "s-top")) and _o.count("s-maliste") == 1)
verifier("rayon « Ma liste » absent quand la liste est vide", "if(!it.length){if(s)s.remove();return}" in vj)

print("lot 1 : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
