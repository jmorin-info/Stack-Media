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
verifier("une ligne, possédée, par défaut, sceau", len(d["versions"]) == 1 and l0["possedee"] and l0["defaut"] and l0["meilleure"])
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

print("regarder : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
