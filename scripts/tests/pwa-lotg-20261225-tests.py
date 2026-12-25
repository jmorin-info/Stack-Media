#!/usr/bin/env python3
"""pwa-suite-20261224 (lot G, audit erreurs-optimisation-20261225, zone « page ») : un essai par défaut corrigé.
E1 version d'une autre série ; E2 sceau sans preuve ; E3 son contradictoire ; E4 N/N épisodes ; E5 badges par le nom ; E6 « meilleure » sans gain
ou relevé périmé ; E7 « Arrivé chez toi » faux ; E8 bilan ; F2 allégée possédée ; E10 résumé anglais.
Essai HORS LIGNE : fonctions pures et doubles ; aucune requête. Usage : python3 -I pwa-lotg-20261225-tests.py [DOSSIER_APP]"""
import importlib, json, os, sys, tempfile, types

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
TMP = tempfile.mkdtemp(prefix="pwa-lotg-")
os.environ["DEMANDES_ETAT"] = os.path.join(TMP, "etat.db")
os.environ["VERSIONS_REELLES"] = os.path.join(TMP, "reelles.json")
os.environ["VERSIONS_REELLES_DETAIL"] = os.path.join(TMP, "detail.json")
sys.path.insert(0, APP)
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


D = importlib.import_module("dispo")
VS = importlib.import_module("versions")
VS.CTX["dispo"] = types.SimpleNamespace(meta=lambda g, t: {"titre": "Hanna", "titre_orig": "Hanna", "annee": 2019, "alternes": []},
                                        titres_de=D.titres_de, correspond=D.correspond)
c = {"genre": "tv", "tmdb": 54155, "s": 1, "e": 8, "nom": "Hanna", "annee": 2019, "titre": {"title": "Hanna", "alternateTitles": []}}
verifier("E1 : Hanna S01E08 : « La.ville.nous.appartient.S01E08… » n'est jamais proposée",
         not VS.meme_titre("La.ville.nous.appartient.S01E08.Episode.8.MULTi.VFF.2160p.WEB.DV.HDR.EAC3.5.1.x265-BYOR", c))
verifier("E1 : la bonne série, le bon épisode : proposée ; mauvais épisode : non", VS.meme_titre("Hanna.S01E08.MULTi.1080p.WEB.x264-EQ", c)
         and not VS.meme_titre("Hanna.S01E07.MULTi.1080p.WEB.x264-EQ", c) and not VS.meme_titre("Hanna.S02E08.MULTi.1080p.WEB-EQ", c))
VS.CTX["dispo"].meta = lambda g, t: {}
verifier("E1 : sans titre connu, dans le doute : non proposée", not VS.meme_titre("Hanna.S01E08.1080p-EQ", {**c, "nom": "", "titre": {}}))
vp = lire("versions.py")
verifier("E1 : contrôle à la liste ET à la prise", "if not meme_titre(r.get(\"title\")" in vp and "if not meme_titre(p.get(\"nom\")" in vp and "mappedSeriesId" in vp)
# E2, E6, F2 : regarder.existante / sceau
importlib.import_module("versions_lib"), importlib.import_module("son_lib")
R = importlib.import_module("regarder")
with open(os.environ["VERSIONS_REELLES"], "w") as f:
    json.dump({"films": {"1": {"releve": "2026-12-24 19:50:00", "mieux_que_possede": True, "meilleure": {"texte": "Remux-2160p", "prenable": True}},
                         "2": {"releve": "2026-12-25 05:00:00", "mieux_que_possede": True, "meilleure": {"texte": "Remux-2160p", "prenable": True}},
                         "3": {"releve": "2026-12-25 05:00:00", "mieux_que_possede": True, "meilleure": {"texte": "Remux-2160p", "prenable": True}}}}, f)
with open(os.environ["VERSIONS_REELLES_DETAIL"], "w") as f:
    json.dump({"films": {"3": {"versions": [{"proposable": True, "ecart": "couche complète FEL", "comparaison": {"image": "mieux", "son": "pareil"}}]}}}, f)
pos = {"ajoute": "2026-12-25 03:20:00", "resume": "x"}
e1 = R.existante(1, pos)
verifier("E6 : relevé antérieur à l'arrivée du fichier : pas de « meilleure existe », relevé tenu pour inconnu", not e1["lignes"] and e1["connue"] is False)
verifier("E6 : sans gain nommé : rien proposé", not R.existante(2, pos)["lignes"])
l3 = R.existante(3, pos)["lignes"]
verifier("E6 : gain nommé : proposé avec « Tu gagnes : … »", l3 and l3[0]["ecart"] == "Tu gagnes : couche complète FEL")
rp = lire("regarder.py")
verifier("E2 : sceau seulement sur preuve (relevé connu, récent, rien de mieux), jamais sur une allégée",
         'p0["meilleure"] = bool(recent and not p0.get("allegee")' in rp and 'ex.get("connue") and ex.get("releve")' in rp)
verifier("F2/E8 : une allégée possédée le dit", "Version allégée : une meilleure est recherchée." in rp and "def.allegee" in lire("regarder.js"))
# E3 : langue d'une seule source (pistes mesurées)
SL = importlib.import_module("son_lib")
SL._index = lambda: {5: {"regle": "vo-stfr", "attendue": {"langue": "fre", "codec": "MP3", "canaux": 2}, "pistes": [[0, "fre", "MP3", 2]]},
                     6: {"regle": "vo", "attendue": {"langue": "eng", "codec": "TrueHD Atmos", "canaux": 8}, "pistes": [[0, "eng", "TrueHD Atmos", 8], [1, "fre", "AC3", 6]]}}
s5 = R.son({"langues": "VO (anglais)"}, 5)
verifier("E3 : « VF : MP3 … » ne finit plus par « VO (anglais) » : « VF seule : la VO manque »", s5.startswith("VF :") and "VO (anglais)" not in s5 and s5.endswith("VF seule : la VO manque"))
verifier("E3 : VO + VF mesurées : « VF + VO (anglais) »", R.son({}, 6).endswith("VF + VO (anglais)"))
# E4
t = {"statistics": {"episodeFileCount": 49, "episodeCount": 49}, "seasons": [{"seasonNumber": 0, "statistics": {"totalEpisodeCount": 5}},
     {"seasonNumber": 1, "statistics": {"totalEpisodeCount": 150}}, {"seasonNumber": 2, "statistics": {"totalEpisodeCount": 143}}]}
verifier("E4 : Boruto : « 49 épisodes sur 293 », pas « 49/49 »", D.episodes_txt(t) == "49 épisodes sur 293")
verifier("E4 : série complète : « les 10 épisodes »", D.episodes_txt({"statistics": {"episodeFileCount": 10}, "seasons": [{"seasonNumber": 1, "statistics": {"totalEpisodeCount": 10}}]}) == "les 10 épisodes")
# E5
sys.argv = ["x"]
P = importlib.import_module("portail")
verifier("E5 : Dolby Vision dans le nom mais HDR10 mesuré : pas de badge Dolby Vision", "Dolby Vision" not in P.tech(2160, "3840x2160", "HDR10", "TrueHD Atmos", "Bad.Boys.2024.2160p.DV.mkv"))
verifier("E5 : « 2160p » dans le nom mais 1920×1080 mesuré : pas de badge 4K", "4K" not in P.tech(2160, "1920x1080", "", "DTS-HD MA", "Film.2160p.Remux"))
verifier("E5 : 4K scope (3840×1600) mesuré : 4K", "4K" in P.tech(2160, "3840x1600", "DV HDR10", "EAC3", "x"))
# E7 : Vient de sortir
M = importlib.import_module("monde")
src = {"codes_raisons": {"arrive": "Arrivé chez toi", "mieux": "Mieux que ta version", "attendu": "Tu l'attends"}, "codes_gain": {"4k": "4K"},
       "elements": [{"titre": "Titanic", "tmdb": 597, "raisons": ["arrive"], "raison": "arrive", "etat": "depasse", "possede": True, "gain": []},
                    {"titre": "Film A", "tmdb": 1, "raisons": ["arrive", "attendu"], "etat": "paru", "possede": False},
                    {"titre": "Film B", "tmdb": 2, "raisons": ["mieux"], "etat": "paru", "possede": True, "gain": []},
                    {"titre": "Film C", "tmdb": 3, "raisons": ["mieux"], "etat": "paru", "possede": True, "gain": ["4k"]}]}
M._lire = lambda n: src
L = {x["titre"]: x for x in M.nouveautes()}
verifier("E7 : Titanic (une version au moins aussi bonne est là) : pas affiché", "Titanic" not in L)
verifier("E7 : « Arrivé chez toi » seulement pour ce qui est arrivé", L.get("Film A", {}).get("raisons") == ["attendu"])
verifier("E7 : film possédé sans gain : pas affiché ; avec gain : « Tu gagnes : 4K »", "Film B" not in L and L.get("Film C", {}).get("gain_txt") == "Tu gagnes : 4K")
# E8, E10
verifier("E8 : bilan : totaux et semaines d'une même source ; phrase « ni remplacé » corrigée", "tot = {\"films\"" in lire("biblio.py") and "ni remplacé automatiquement.\"," in lire("retro.py"))
verifier("E10 : demandes : titre et résumé français de la fiche (cache, aucune requête)", "_meta_fr(genre, t).get(\"resume\")" in lire("serveur.py"))
print(f"lot G : {OK} ok, {KO} échec(s)")
sys.exit(1 if KO else 0)
