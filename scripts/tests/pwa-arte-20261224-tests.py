#!/usr/bin/env python3
"""pwa-suite-20261224 : essais HORS LIGNE de arte.py (rubrique « Documentaires ARTE », contrat plan/ARTE-20261224.md § 6 et § 13.3).
Dossier /data/arte simulé dans un dossier temporaire : catalogue, propositions, file (dont un état « choix »), bibliothèque (source, qualité,
raison), introuvables. Cas : rayons du profil, aucune URL d'ARTE envoyée à la page, « Plus que N jours », choix à deux versions, demandes
valides déposées par renommage (jamais de .tmp dans demandes/), demandes invalides refusées, profil Enfants refusé, image : pas de sortie du dossier.
Profils neutres : « adulte1 », « adulte2 ». Usage : python3 -I pwa-arte-20261224-tests.py [DOSSIER_APP]"""
import datetime, importlib, json, os, sys, tempfile, types

APP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app")
TMP = tempfile.mkdtemp(prefix="pwa-arte-")
os.environ["ARTE_DONNEES"] = TMP
sys.path.insert(0, os.path.abspath(APP))
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def ecrire(nom, d):
    with open(os.path.join(TMP, nom), "w", encoding="utf-8") as f:
        json.dump(d, f)


fin_proche = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=9, hours=2)).isoformat()
PROG = {"111111-000-A": {"id": "111111-000-A", "type": "unitaire", "titre": "Les volcans", "resume": "Un film sur les volcans.", "duree_texte": "52 min",
                         "theme": "sciences", "image": "https://api-cdn.arte.tv/x.jpg", "image_locale": "images/111111-000-A.jpg", "url": "https://www.arte.tv/x",
                         "fin": fin_proche, "langues": {"texte": "VF · VOSTF"}},
        "222222-001-A": {"id": "222222-001-A", "type": "episode", "titre": "Épisode 1", "serie": {"titre": "La grande histoire"}, "duree_texte": "45 min",
                         "fin": "2028-01-01T00:00:00Z", "image": "https://api-cdn.arte.tv/y.jpg"}}
ecrire("catalogue.json", {"version": 1, "genere": "2026-12-24T11:30:00+01:00", "programmes": PROG})
ecrire("propositions.json", {"profils": {"adulte1": {"gouts": {"origine": "D'après tes notes"}, "pour_toi": [{"id": "111111-000-A", "raisons": ["Tu aimes : sciences"], "etat": None}],
                                                     "nouveautes": [{"id": "222222-001-A", "raisons": ["Nouveau sur ARTE"], "etat": None}], "bientot": []},
                                         "adulte2": {"pour_toi": [{"id": "222222-001-A", "raisons": [], "etat": None}]}}})
ecrire("telechargements.json", {"attente": "hors des heures creuses", "file": [
    {"id": "222222-001-A", "titre": "Épisode 1", "etat": "choix", "source": "indexeur", "raison_source": "Un montage plus complet existe.",
     "autre_montage": [{"titre": "x", "qualite": "1080p H.265", "duree_s": 3600, "duree_arte_s": 2700, "hash": "a" * 40, "taille": 3.2e9, "gain": "15 min de plus"}]},
    {"id": "111111-000-A", "titre": "Les volcans", "etat": "annule"}],
    "bibliotheque": [{"id": "333333-000-A", "titre": "Les glaciers", "source": "arte", "qualite": "1080p H.265 2.4 Mb/s, son AAC stéréo (VF)",
                      "raison_source": "Seule version en français.", "garde": "aimé (adulte1)", "taille": 1.07e9, "fin_droits": "2027-03-01T00:00:00Z"}]})
ecrire("introuvables.json", {"demandes": [{"id": "IND-1", "titre": "Le désert", "profil": "adulte1", "etat": "trouve",
                                           "versions": [{"hash": "b" * 40, "qualite": "1080p", "langue": "VF", "taille": 4e9, "duree_s": 5400}]},
                                          {"id": "IND-2", "titre": "Autre", "profil": "adulte2", "etat": "a-chercher"}]})
os.makedirs(os.path.join(TMP, "images"))
open(os.path.join(TMP, "images", "111111-000-A.jpg"), "wb").write(b"\xff\xd8jpeg")
open(os.path.join(TMP, "secret.txt"), "w").write("non")

foyer = types.ModuleType("foyer")
foyer.QUI = "adulte1"
foyer.qui = lambda: foyer.QUI
foyer.enfant = lambda p: p == "enfants"
sys.modules["foyer"] = foyer
A = importlib.import_module("arte")

print("1. vue du profil")
v = A.vue("adulte1")
r = {x["cle"]: x for x in v["rayons"]}
verifier("trois rayons, « Pour toi » d'abord", [x["cle"] for x in v["rayons"]] == ["pour_toi", "nouveautes", "bientot"])
it = r["pour_toi"]["items"][0]
verifier("image locale seulement (aucune URL d'ARTE envoyée)", it["image"] == "/w/arte/image/111111-000-A.jpg" and "arte.tv" not in json.dumps(v))
verifier("« Plus que 9 jours » : fin proche reconnue", it["bientot_fini"] and it["jours"] == 9)
verifier("épisode : titre de la série", r["nouveautes"]["items"][0]["serie"] == "La grande histoire")
verifier("état de file repris dans le rayon (choix)", r["nouveautes"]["items"][0]["etat"] == "choix")
verifier("« À choisir » : une carte, version et gain", len(v["choix"]) == 1 and v["choix"][0]["autres"][0]["hash"] == "a" * 40
         and v["choix"][0]["autres"][0]["duree"] == "60 min" and v["choix"][0]["autres"][0]["duree_arte"] == "45 min")
verifier("file : l'annulé n'est pas affiché", v["file"] == [])
b = v["bibliotheque"][0]
verifier("bibliothèque : source, qualité, raison, garde, taille", b["source"] == "arte" and b["qualite"].startswith("1080p") and b["raison_source"]
         and b["garde"] == "aimé (adulte1)" and b["taille"] == "1,1 Go")
verifier("introuvables : seulement ceux du profil, versions lisibles", [x["id"] for x in v["introuvables"]] == ["IND-1"]
         and v["introuvables"][0]["versions"][0]["duree"] == "90 min")
verifier("autre profil : ses propres rayons", A.vue("adulte2")["rayons"][0]["items"][0]["id"] == "222222-001-A")

print("2. demandes")
ok = [{"action": "telecharger", "id": "111111-000-A"}, {"action": "telecharger", "id": "RC-123456"}, {"action": "aime", "id": "111111-000-A"},
      {"action": "prendre", "id": "222222-001-A", "hash": "a" * 40}, {"action": "prendre", "id": "IND-1", "hash": "b" * 40},
      {"action": "chercher", "titre": "Le désert", "annee": "1999"}, {"action": "annuler", "id": "IND-2"}]
verifier("demandes valides acceptées", all(A.valider(c)[0] for c in ok))
ko = [{"action": "supprimer", "id": "111111-000-A"}, {"action": "telecharger", "id": "../../etc"}, {"action": "prendre", "id": "111111-000-A"},
      {"action": "chercher", "titre": "x"}, {"action": "chercher", "titre": "ok ok", "annee": "99"}, {"action": "aime", "id": "IND-1"}]
verifier("demandes invalides refusées", not any(A.valider(c)[0] for c in ko))
d, _ = A.valider({"action": "telecharger", "id": "111111-000-A", "profil": "pirate"})
verifier("le profil du corps est ignoré", "profil" not in d)
verifier("dépôt", A.deposer(d, "adulte1"))
fs = os.listdir(os.path.join(TMP, "demandes"))
verifier("un fichier .json dans demandes/, aucun .tmp nulle part", len(fs) == 1 and fs[0].endswith(".json")
         and not any(x.endswith(".tmp") for x in os.listdir(TMP) + fs))
verifier("contenu du contrat", json.load(open(os.path.join(TMP, "demandes", fs[0]))) == {"action": "telecharger", "id": "111111-000-A", "profil": "adulte1"})


class H:
    def __init__(self, chemin, meth="GET", corps=None, impose=None):
        self.path, self.rep, self.c, self.imp = chemin, None, corps, impose
        self.headers = {"X-Requested-With": "demandes", "Content-Type": "application/json"}

    def exiger_web(self):
        return True

    def profil_impose(self):
        return self.imp

    def origine_ok(self):
        return True

    def corps_json(self):
        return self.c

    def envoyer(self, code, corps, *a):
        self.rep = (code, corps)


print("3. routes")
h = H("/w/arte")
A.route(h, "GET", "/w/arte")
verifier("GET /w/arte : 200, ok", h.rep[0] == 200 and h.rep[1]["ok"])
h = H("/w/arte", impose="enfants")
A.route(h, "GET", "/w/arte")
verifier("profil Enfants : refusé sans erreur", h.rep[0] == 200 and h.rep[1].get("enfants") and not h.rep[1]["ok"])
h = H("/w/arte/demande", "POST", {"action": "aime", "id": "111111-000-A"}, impose="enfants")
A.route(h, "POST", "/w/arte/demande")
verifier("profil Enfants : aucune demande déposée", len(os.listdir(os.path.join(TMP, "demandes"))) == 1)
h = H("/w/arte/demande", "POST", {"action": "aime", "id": "111111-000-A"})
A.route(h, "POST", "/w/arte/demande")
verifier("POST valide : déposé, message clair", h.rep[1]["ok"] and "gardé" in h.rep[1]["message"] and len(os.listdir(os.path.join(TMP, "demandes"))) == 2)
h = H("/w/arte/demande", "POST", {"action": "supprimer", "id": "111111-000-A"})
A.route(h, "POST", "/w/arte/demande")
verifier("POST invalide : 400", h.rep[0] == 400)
h = H("/w/arte/image/111111-000-A.jpg")
A.route(h, "GET", "/w/arte/image/111111-000-A.jpg")
verifier("image locale servie", h.rep[0] == 200 and h.rep[1].startswith(b"\xff\xd8"))
for p in ("/w/arte/image/../secret.txt", "/w/arte/image/..%2Fsecret.txt", "/w/arte/image/111111-000-A.png"):
    h = H(p)
    A.route(h, "GET", p)
    verifier("image : refus de %s" % p, h.rep[0] == 404)

print("4. fichiers absents ou illisibles")
os.environ["ARTE_DONNEES"] = os.path.join(TMP, "vide")
A.DOSSIER = os.environ["ARTE_DONNEES"]
v = A.vue("adulte1")
verifier("rubrique masquée sans erreur (disponible faux)", v["ok"] and v["disponible"] is False)

print("arte : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
