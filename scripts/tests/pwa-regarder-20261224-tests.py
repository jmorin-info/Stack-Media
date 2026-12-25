#!/usr/bin/env python3
"""pwa-suite-20261224 (lot « Regarder / Versions et qualité ») : essais HORS LIGNE de regarder.py.
Faux module « versions » (aucun Radarr, aucun indexeur), état des liens et relevé des versions réelles dans un dossier temporaire.
Cas : film absent, remux sur le disque seul (sceau « Meilleure version »), lien à renouveler (proposition « Garder sur le disque »),
lien introuvable, relevé : meilleure version existante prenable, IMAX de streaming à côté d'un remux (remux par défaut, écart honnête),
relevé absent, fichiers illisibles, textes sans vocabulaire d'outil.
Usage : python3 -I pwa-regarder-20261224-tests.py [DOSSIER_APP]"""
import importlib, json, os, sys, tempfile, types

APP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app")
TMP = tempfile.mkdtemp(prefix="pwa-regarder-")
os.environ["LIENS_ETAT"] = os.path.join(TMP, "liens.json")
os.environ["VERSIONS_REELLES"] = os.path.join(TMP, "reelles.json")
os.environ["VERSIONS_REELLES_DETAIL"] = os.path.join(TMP, "detail.json")   # lot G (audit E6) : gain nommé
sys.path.insert(0, os.path.abspath(APP))
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def version(**k):
    v = {"id": "f1", "nom": "Film.2021.2160p.UHD.BluRay.REMUX.DV.HDR.TrueHD.Atmos.7.1-GRP", "res_txt": "4K", "hdr_txt": "Dolby Vision FEL",
         "source_txt": "Remux", "audio": "TrueHD Atmos", "canaux": "7.1", "langues": "VF + VO", "edition": "", "taille": 62.4e9, "tier": 9,
         "provenance": "H", "actuelle": True}
    v.update(k)
    return v


CIBLES = {}
faux = types.ModuleType("versions")
faux.cible = lambda genre, tmdb, s=None, e=None: CIBLES.get(tmdb) or {"arr_id": None, "actuelles": [], "nom": ""}
sys.modules["versions"] = faux
sys.modules["versions_lib"] = types.ModuleType("versions_lib")
R = importlib.import_module("regarder")


def ecrire(chemin, d):
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(d, f)
    os.utime(chemin, (os.path.getmtime(chemin) + 1,) * 2)   # nouvelle date : le cache relit


print("1. film absent de la médiathèque")
d = R.vue(1)
verifier("dans_mediatheque faux, aucune version", d["ok"] and d["dans_mediatheque"] is False and d["versions"] == [])

print("2. remux sur le disque, aucun relevé")
CIBLES[10] = {"arr_id": 5, "nom": "Dune", "actuelles": [version()]}
d = R.vue(10)
l0 = d["versions"][0]
verifier("une ligne, possédée, par défaut ; sans relevé, pas de sceau (audit E2)", len(d["versions"]) == 1 and l0["possedee"] and l0["defaut"] and not l0["meilleure"])
verifier("image : 4K · Dolby Vision FEL · copie intégrale du disque", l0["image"] == "4K · Dolby Vision FEL · copie intégrale du disque")
verifier("son : TrueHD Atmos sans perte, langues", l0["son"] == "TrueHD Atmos · sans perte · VF + VO")
verifier("état en un mot : Sur le disque", l0["etat"] == "Sur le disque")
verifier("résumé : 4K · Dolby Vision FEL · son Atmos · 62,4 Go", d["resume"] == "4K · Dolby Vision FEL · son Atmos · 62,4 Go")
verifier("relevé inconnu dit tel quel", d["existante"] == {"connue": False})

print("3. lien de streaming à renouveler, proposition de garder")
CIBLES[11] = {"arr_id": 6, "nom": "Film B", "actuelles": [version(provenance="A", source_txt="WEB", hdr_txt="HDR10", audio="EAC3 Atmos", taille=18e9)]}
ecrire(os.environ["LIENS_ETAT"], {"titres": {"film:6": {"etat": "a-renouveler", "message": "Lien expiré, renouvellement cette nuit",
                                                        "proposition": {"disque": "WD", "besoin_go": 18, "reste_apres_go": 1200, "possible": True,
                                                                        "cle_garder": "film:6", "texte": "Garder sur le disque WD (18 Go)", "marge_go": 300}}}})
d = R.vue(11)
l0 = d["versions"][0]
verifier("état : lien à renouveler", l0["etat"] == "En streaming (lien à renouveler)" and l0["lien_mort"])
verifier("proposition transmise (clé, place avant/après), sans champ inutile", d["lien"]["proposition"]["cle_garder"] == "film:6"
         and d["lien"]["proposition"]["reste_apres_go"] == 1200 and "marge_go" not in d["lien"]["proposition"])
verifier("son compressé dit simplement", l0["son"].startswith("EAC3 Atmos · compressé"))

print("4. lien introuvable")
ecrire(os.environ["LIENS_ETAT"], {"titres": {"film:6": {"etat": "introuvable", "message": "Plus aucune source"}}})
verifier("état : lien perdu, recherche en cours", R.vue(11)["versions"][0]["etat"] == "Lien perdu, recherche en cours")

print("5. relevé : meilleure version existante, IMAX de streaming à côté du remux")
ecrire(os.environ["VERSIONS_REELLES_DETAIL"], {"films": {"11": {"versions": [{"proposable": True, "ecart": "couche complète FEL", "comparaison": {"image": "mieux"}}]}}})
ecrire(os.environ["VERSIONS_REELLES"], {"films": {"10": {"releve": "2026-12-24", "meilleure": {"texte": "2160p REMUX DV FEL TrueHD Atmos", "prenable": None},
                                                         "imax": {"texte": "IMAX 2160p WEB-DL DV DDP Atmos", "disque": False, "prenable": True},
                                                         "mieux_que_possede": False, "meilleure_fr": {"texte": "2160p REMUX MULTI"}},
                                                  "11": {"releve": "2026-12-24", "meilleure": {"texte": "2160p REMUX DV TrueHD Atmos", "prenable": True},
                                                         "imax": None, "mieux_que_possede": True}}})
d = R.vue(10)
verifier("le remux reste lu par défaut", d["versions"][0]["possedee"] and d["versions"][0]["defaut"])
imax = [x for x in d["versions"] if x.get("edition") == "IMAX"]
verifier("IMAX proposé au choix, non possédé", len(imax) == 1 and not imax[0]["possedee"] and not imax[0].get("defaut"))
verifier("écart honnête de l'IMAX de streaming", imax[0]["ecart"] == "IMAX (streaming) : image plus haute, son et débit inférieurs au disque")
verifier("sceau gardé : rien de mieux", d["versions"][0]["meilleure"] is True)
d = R.vue(11)
verifier("relevé en mots de la page", any(x.get("texte") == "4K · Dolby Vision · copie intégrale du disque · TrueHD Atmos" for x in d["versions"]))
verifier("meilleure existante prenable : ligne « mieux »", any(x.get("mieux") and x["etat"] == "Une meilleure existe, prenable" for x in d["versions"]))
verifier("sceau retiré quand mieux existe", d["versions"][0]["meilleure"] is False)

print("6. fichiers illisibles")
open(os.environ["VERSIONS_REELLES"], "w").write("{pas du json")
os.utime(os.environ["VERSIONS_REELLES"], (os.path.getmtime(os.environ["VERSIONS_REELLES"]) + 5,) * 2)
d = R.vue(10)
verifier("relevé illisible : traité comme absent, pas d'erreur", d["ok"] and len(d["versions"]) == 1)

print("7. vocabulaire")
tout = json.dumps([R.vue(10), R.vue(11)], ensure_ascii=False)
verifier("aucun nom d'outil (Radarr, Sonarr, AllDebrid, indexeur, débrideur)",
         not any(m in tout for m in ("Radarr", "Sonarr", "AllDebrid", "indexeur", "débrideur")))

print("7b. éditions")
CIBLES[20] = {"arr_id": 9, "nom": "Le Hobbit", "duree": 169, "titre": {"movieFile": {"mediaInfo": {"runTime": "3:02:10"}}},
              "actuelles": [version(edition="Version longue", nom="The.Hobbit.2012.EXTENDED.2160p.UHD.BluRay.REMUX")]}
d = R.vue(20)
verifier("libellé clair : Version longue (Extended)", d["versions"][0]["edition"] == "Version longue (Extended)")
ac = [x for x in d["versions"] if x.get("autre_edition")]
verifier("autre édition : version cinéma avec sa durée et la tienne", len(ac) == 1 and ac[0]["texte"] == "Durée 2 h 49 (la tienne : 3 h 02)"
         and "rien n'est téléchargé" in ac[0]["etat"] and not ac[0]["possedee"])
verifier("Unrated : version longue", R.edition({"edition": "Non censurée"}) == "Version longue (Unrated)")
CIBLES[21] = {"arr_id": 10, "nom": "Film", "duree": 120, "actuelles": [version()]}
verifier("version cinéma possédée : aucune autre édition proposée ici", not any(x.get("autre_edition") for x in R.vue(21)["versions"]))

print("8. « À choisir » (audit d'expert)")
os.environ["A_CHOISIR"] = os.path.join(TMP, "a-choisir.json")
R.A_CHOISIR = os.environ["A_CHOISIR"]
R.DECISIONS = os.path.join(TMP, "decisions")
verifier("fichier absent : liste vide, sans erreur", R.a_choisir() == {"ok": True, "genere": None, "films": []})
ecrire(R.A_CHOISIR, {"genere": "2026-12-24T22:00:00", "films": [
    {"cle": "157-hybride1", "tmdb": 157, "titre": "Dune", "annee": 2021, "possede": {"texte": "4K HDR10, TrueHD Atmos", "taille_go": 62},
     "candidate": {"texte": "4K Dolby Vision hybride, DD+ Atmos"}, "gagne": "Dolby Vision", "perd": "Son sans perte", "raison": "Hybride non vérifié"},
    {"cle": "../../x", "tmdb": 1, "titre": "piège"}]})
L = R.a_choisir()["films"]
verifier("une carte valide, la clé douteuse écartée", [x["cle"] for x in L] == ["157-hybride1"] and L[0]["perd"] == "Son sans perte")
ok, m = R.decider("157-hybride1", "garder", "adulte1")
d = json.load(open(os.path.join(R.DECISIONS, "157-hybride1.json")))
verifier("décision déposée (forme du contrat)", ok and d["decision"] == "garder" and d["tmdb"] == 157 and d["profil"] == "adulte1" and isinstance(d["quand"], int))
verifier("aucun fichier temporaire laissé", not any(x.endswith(".tmp") for x in os.listdir(TMP) + os.listdir(R.DECISIONS)))
verifier("film décidé marqué", R.a_choisir()["films"][0]["decide"] is True)
verifier("décision invalide refusée", not R.decider("157-hybride1", "supprimer", "")[0] and not R.decider("../x", "prendre", "")[0]
         and not R.decider("999-absent", "prendre", "")[0])

print("8b. face à face : remux par défaut, autre édition à côté (autre.cle)")
json.dump({"films": [{"cle": "299537-remux", "tmdb": 299537, "titre": "Captain Marvel", "defaut": "remux",
           "possede": {"texte": "4K WEB"}, "candidate": {"texte": "4K remux", "edition": "remux du disque", "taille_go": 50, "debit_mbits": 48.9},
           "autre": {"cle": "299537-imax", "texte": "4K WEB IMAX", "edition": "IMAX (mesurée)", "taille_go": 17, "debit_mbits": 15.0},
           "face_a_face": {"defaut": "Remux du disque, 49 Mb/s", "autre": "IMAX, 15 Mb/s"}}]}, open(R.A_CHOISIR, "w"))
os.utime(R.A_CHOISIR, (os.path.getmtime(R.A_CHOISIR) + 50,) * 2)
F = R.a_choisir()["films"][0]
verifier("carte : autre édition, débit et face à face transmis", F["autre"]["cle"] == "299537-imax" and F["candidate"]["debit_mbits"] == 48.9 and F["face_a_face"]["autre"] == "IMAX, 15 Mb/s")
verifier("« prendre l'autre » : décision acceptée avec autre.cle", R.decider("299537-imax", "prendre", "adulte1")[0]
         and json.load(open(os.path.join(R.DECISIONS, "299537-imax.json")))["tmdb"] == 299537)
verifier("film marqué décidé après « prendre l'autre »", R.a_choisir()["films"][0]["decide"] is True)
verifier("« garder » refusé avec autre.cle (seulement avec la clé de la carte)", not R.decider("299537-imax", "garder", "")[0])
print("regarder : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
