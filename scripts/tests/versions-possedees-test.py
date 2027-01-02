#!/usr/bin/env python3
"""Essai HORS LIGNE du lot versions-possedees : scripts/lot_versions/{comparer,regroupement,compatibilite}.py et le correctif de versions_lib.
Fiches fabriquées, aucun disque, aucun réseau. Usage : python3 -I scripts/tests/versions-possedees-test.py"""
import os, sys
R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(R, "scripts", "lot_versions"))
sys.path.insert(0, os.path.join(R, "config", "demandes", "app"))
sys.dont_write_bytecode = True
import comparer as C, regroupement as G, compatibilite as K, fiche as FI, versions_lib as VL
OK = KO = 0


def v(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ("" if cond else " : " + str(detail)[:300]))
    OK, KO = OK + bool(cond), KO + (not cond)


SHA = "a" * 64
A = {"id": "p", "libelle": "Cinéma", "nom": "Film (2020).mkv", "hauteur": 2160, "dv": "7-FEL", "debit": 40, "duree_s": 8500, "tier": 100, "taille": 5e10,
     "audio": [{"format": "TrueHD Atmos", "canaux": 8, "langue": "eng"}, {"format": "AC3", "canaux": 6, "langue": "fra"}], "st": [{"langue": "fre", "format": "PGS (image)"}],
     "emplacement": "station", "sha256": SHA}
B = {"id": "i", "libelle": "IMAX", "nom": "Film (2020) {edition-IMAX}.mkv", "hauteur": 2160, "dv": "aucun", "hdr": "HDR10", "debit": 90, "duree_s": 8800, "tier": 70,
     "audio": [{"format": "DTS:X", "canaux": 8, "langue": "eng"}], "st": [], "emplacement": "disque"}
# --- comparer
r = C.comparer([A, B])
tout = " | ".join(r["change"])
v("image comparée", "Image : Cinéma 4K Dolby Vision FEL, IMAX 4K HDR10" in r["change"], tout)
v("son, langues, ST, débit, durée, édition, lieu", all(any(x.startswith(k) for x in r["change"]) for k in ("Son", "Langues", "Sous-titres", "Débit", "Durée", "Édition", "Emplacement")), tout)
v("écart de durée long dit", "5 min d'écart" in tout, tout)
v("pas de nom de fichier dans le texte", "mkv" not in tout)
C2 = dict(A, id="q", libelle="Copie", debit=42, nom="Film (2020).mkv")
r2 = C.comparer([A, C2])
v("débit proche = identique, pas changé", "Débit" in r2["identique"] and not any(x.startswith("Débit") for x in r2["change"]), r2)
N = {"id": "n", "libelle": "Vide"}
r3 = C.comparer([A, N])
v("non mesuré jamais présenté comme identique", not r3["identique"] and not r3["change"] and any("Image" in x for x in r3["non_mesure"]), r3)
v("moins de deux fichiers", C.comparer([A])["change"] == [])
v("NaN = non mesuré", C.debit_txt({"debit": float("nan")}) is None and C.duree_val({"duree_s": float("inf")}) is None)
# --- regroupement
L = dict(A, id="l", libelle="Longue", sha256=None, nom="Film {edition-Director's Cut}.mkv")
P2 = dict(A, id="p2", libelle="Cinéma bis", debit=12, sha256="b" * 64)
X = dict(A, id="x", libelle="Copie exacte")
g = G.grouper([A, B, L, P2, X], gardes={"i", "p2"})
v("familles", g["editions"]["cinema"] == ["p", "p2", "x"] and g["editions"]["imax"] == ["i"] and g["editions"]["longue"] == ["l"], g["editions"])
ex = [d for d in g["doublons"] if d["type"] == "exact"]
me = [d for d in g["doublons"] if d["type"] == "meme_edition"]
v("doublon exact par sha256", len(ex) == 1 and set(ex[0]["ids"]) == {"p", "x"}, g["doublons"])
v("même édition, deux encodages", len(me) == 1 and "p2" in me[0]["ids"] and "p" in me[0]["ids"], g["doublons"])
v("gardée = à conserver", g["fiches"]["p2"]["a_conserver"] and "p2" in me[0]["a_conserver"] and not g["fiches"]["p"]["a_conserver"] and "conserver" in me[0]["phrase"])
v("jamais de suppression proposée", all("rien n'est supprimé" in d["phrase"] for d in g["doublons"]))
v("édition non lue : pas de doublon", not G.grouper([{"id": "a"}, {"id": "b"}])["doublons"])
v("sha faux ignoré", G.sha({"sha256": "zz"}) is None)
# --- compatibilité
c = K.compat(A)
v("compat_box enveloppé : DV FEL noté", any("FEL" in n for n in c["notes"]) and c["niveau"] == "ok", c)
v("PGS : information, niveau inchangé", any("PGS" in n for n in c["notes"]) and c["niveau"] == "ok")
vo = dict(B, vo=True, debit=20)
cb = K.compat(vo)
v("VO sans ST français : attention", cb["niveau"] == "attention" and any("sans sous-titres français" in n for n in cb["notes"]), cb)
v("ST non lus : pas d'avertissement inventé", K.compat({"id": "z", "vo": True, "hauteur": 2160})["sous_titres"]["non_mesure"] and K.compat({"id": "z", "vo": True, "hauteur": 2160})["niveau"] == "partiel")
v("AV1 = non", K.compat({"id": "z", "codec": "AV1"})["niveau"] == "non")
s = K.choisir([A, B])
v("meilleure lisible = la meilleure image", s["id"] == "p" and "meilleure image" in s["raison"], s)
v("choix manuel passe avant", K.choisir([A, B], "i")["id"] == "i" and K.choisir([A, B], "i")["manuel"])
AV = dict(A, codec="AV1")
v("illisible écartée", K.choisir([AV, B])["id"] == "i", K.choisir([AV, B]))
v("rien de lisible : None", K.choisir([AV])["id"] is None)
v("manuel illisible gardé, avec alerte", K.choisir([AV, B], "p")["id"] == "p" and "attention" in K.choisir([AV, B], "p")["raison"])
# --- NaN, infini et fiche vide : protégés ICI, sans dépendre d'un correctif de versions_lib
nan, inf = float("nan"), float("inf")
a, b = dict(A, id="a", score=nan, tier=None, debit=inf), dict(B, id="b", score=5, debit=20)
v("NaN/infini : pas de plantage, ordre sans effet", K.choisir([a, b])["id"] == K.choisir([b, a])["id"] and K.compat(dict(A, debit=inf, codec="HEVC"))["niveau"] in ("ok", "info"), (K.choisir([a, b]), K.choisir([b, a])))
vide = K.compat({"id": "z"})
v("fiche sans mesure : non mesuré, jamais « Lu parfaitement »", vide["niveau"] == "non_mesure" and "parfaitement" not in vide["court"], vide)
v("NaN seuls : non mesuré", K.compat({"id": "z", "debit": nan, "hauteur": nan})["niveau"] == "non_mesure")
v("non mesuré jamais conseillé devant une version mesurée", K.choisir([{"id": "z"}, B])["id"] == "i" and K.choisir([{"id": "z"}])["raison"].endswith("non fiable."))
# --- valeurs réelles des fiches (relevées dans fiche-image.json : fr-fr, Timed Text, libellés commerciaux, profil + couche)
v("codes fr-fr, fr-ca, en-us", C.code("fr-FR") == "fre" and C.code("fr-ca") == "fre" and C.code("en-us") == "eng" and C.code("fra") == "fre")
v("libellés commerciaux réels", C.nom_son("Dolby TrueHD with Dolby Atmos") == "TrueHD Atmos" and C.nom_son("DTS-HD MA + DTS:X") == "DTS:X" and C.nom_son("E-AC-3") == "Dolby Digital Plus"
  and C.nom_son("Dolby Digital Plus with Dolby Atmos") == "Dolby Digital Plus Atmos" and C.nom_son("AC-3") == "Dolby Digital")
x = {"profil": "7", "couche": "FEL", "duree_s": 7000, "provenance": "Trident", "chemin": "/d/Film (2020) {edition-IMAX}.mkv",
     "image": {"res": 2160, "hdr_format": "", "hdr10plus": False, "transfert": "PQ", "debit_video": 55.5, "codec": "hevc", "bits": 10,
               "audio": [{"format": "Dolby TrueHD with Dolby Atmos", "canaux": 8, "langue": "en-us"}],
               "sous_titres": [{"format": "Timed Text", "langue": "fr-fr", "force": False}, {"format": "PGS (image)", "langue": "fr-ca", "force": True}]}}
f = FI.depuis_fiche_image("radarr:9:123", x)
v("adaptateur fiche-image", f["dv"] == "7-FEL" and f["hdr"] == "HDR10" and f["emplacement"] == "disque" and f["taille"] == 123 and f["hauteur"] == 2160, f)
v("ST réels lus", C.st_txt(f) == "français texte (et forcés)" and C.edition_txt(C.edition_fine(f)) == "IMAX" and C.son_txt(f) == "TrueHD Atmos 7.1", (C.st_txt(f), C.son_txt(f)))
v("adaptateur : absent = None", FI.depuis_fiche_image("radarr:9:x", {})["dv"] is None and FI.depuis_fiche_image("radarr:9:x", {})["audio"] is None)
# --- relecture : source/tier, image partielle, édition, préférences, partiel, contenu
def reelle(cle, nom, profil, couche, hdr10p, audio, res=2160, titre="Essai", tr="PQ", prov="débrideur"):
    return FI.depuis_fiche_image(cle, {"profil": profil, "couche": couche, "duree_s": 7000, "provenance": prov, "chemin": nom, "titre": titre,
        "image": {"res": res, "hdr10plus": hdr10p, "transfert": tr, "debit_video": 30, "codec": "hevc", "bits": 10, "audio": [{"format": audio, "canaux": 8, "langue": "eng"}],
                  "sous_titres": [{"format": "PGS (image)", "langue": "fre", "force": False}]}})
RM = reelle("radarr:1:1", "/m/Essai (2020)/Essai (2020) [Remux-2160p][DV HDR10][DTS-HD MA 5.1][h265]-GRP.mkv", "7", "FEL", False, "DTS-HD Master Audio")
WE = reelle("radarr:2:2", "/m/Essai (2020)/Essai (2020) [WEBDL-2160p][DV HDR10][DDP Atmos 5.1][h265]-GRP.mkv", "8.1", None, False, "Dolby Digital Plus with Dolby Atmos")
v("source lue dans le nom du fichier", RM["source"] == "remux" and WE["source"] == "webdl" and RM["qualite"] == "Remux-2160p", (RM["source"], WE["source"]))
v("tier calculé dès que la définition est connue", K.tier(RM) == 100.0 and K.tier(WE) is not None and K.tier(RM) > K.tier(WE), (K.tier(RM), K.tier(WE)))
c1 = K.choisir([WE, RM])
v("remux FEL devant WEB-DL P8 Atmos, raison juste", c1["id"] == RM["id"] and "non lue" not in c1["raison"] and "meilleure source" in c1["raison"], c1)
P8R = reelle("radarr:3:3", "/m/x/Essai (2020) [Remux-2160p][DV HDR10][TrueHD Atmos 7.1]-GRP.mkv", "8.1", None, False, "Dolby TrueHD with Dolby Atmos")
v("vrai FEL devant Atmos P8", K.choisir([P8R, RM])["id"] == RM["id"], K.choisir([P8R, RM]))
SANS = reelle("radarr:4:4", "/m/x/Essai (2020).mkv", "7", "FEL", False, "DTS-HD Master Audio")
v("source inconnue : tier non mesuré, dit", K.tier(SANS) is None and "seule version dont la source" in K.choisir([SANS, WE])["raison"], K.choisir([SANS, WE]))
# 2) image partielle
D1 = {"id": "d1", "hauteur": 2160, "dv": "7-FEL", "hdr": "HDR10"}
D2 = {"id": "d2", "hauteur": 2160}
D3 = {"id": "d3", "hauteur": 2160}
ri = C.comparer([D2, D3])
v("image identique refusée si HDR/DV non mesuré", "Image" not in ri["identique"] and any(x.startswith("Image") for x in ri["non_mesure"]), ri)
v("pas d'écart inventé contre un fichier dont le DV est inconnu", not any(x.startswith("Image") for x in C.comparer([D1, D2])["change"]))
# 3) édition : nom du fichier seulement, sans dossiers ni titre
def ed(**k):
    return C.edition_txt(C.edition_fine(k))
v("dossier ignoré", ed(nom="/films/Extended/Essai (2019) {tmdb-1}.mkv") == "cinéma", ed(nom="/films/Extended/Essai (2019) {tmdb-1}.mkv"))
v("dossier ignoré, nom sans année", ed(nom="/films/Extended Cut/Essai {tmdb-1}.mkv") == "cinéma")
v("mot du titre ignoré", ed(nom="/f/Extended Family (2019) [Remux-2160p].mkv", titre="Extended Family") == "cinéma" and ed(nom="/f/The Final Cut (2004).mkv", titre="The Final Cut") == "cinéma")
TR = FI.depuis_fiche_image("radarr:7:7", {"titre": "Les Pépites", "profil": "aucun", "image": {"res": 2160, "transfert": "PQ"}, "chemin": "/f/Uncut Gems (2019) [WEBDL-2160p].mkv"})
v("titre traduit : le titre du nom de fichier est retiré", C.edition_txt(C.edition_fine(TR)) == "cinéma" and TR["source"] == "webdl", (TR["titre"], TR["source"]))
v("Director.Cut = version longue", (ed(nom="/f/Essai (2020) Director.Cut [Remux-2160p].mkv") or "").startswith("longue") and "Director" in ed(nom="Essai.2020.Director.Cut.2160p.mkv"), ed(nom="Essai.2020.Director.Cut.2160p.mkv"))
v("édition du gestionnaire d'abord", ed(edition="IMAX", nom="/f/Essai (2020) Extended.mkv") == "IMAX")
v("édition dans le nom du fichier", ed(nom="/d/Essai (2020) {edition-Extended Cut}.mkv").startswith("longue"))
# 4) préférences
def ver(i, nom, **k):
    return dict(RM, id=i, nom=nom, libelle=i, **k)
IM = ver("imax", "/m/Essai (2020) {edition-IMAX} [Remux-2160p].mkv")
LG = ver("longue", "/m/Essai (2020) {edition-Extended} [Remux-2160p].mkv")
CI = ver("cine", "/m/Essai (2020) [Remux-2160p].mkv")
WI = dict(WE, id="webimax", nom="/m/Essai (2020) {edition-IMAX} [WEBDL-2160p].mkv", libelle="webimax")
v("WEB-DL IMAX jamais devant un remux", K.choisir([WI, CI])["id"] == "cine", K.choisir([WI, CI]))
o = K.choisir([IM, LG, CI])
v("IMAX contre longue de même qualité : ne tranche pas", o["id"] is None and o["ouvert"] and set(o["alternatives"]) == {"imax", "longue"}, o)
v("IMAX devant cinéma à image égale", K.choisir([CI, IM])["id"] == "imax" and "Édition préférée" in K.choisir([CI, IM])["raison"], K.choisir([CI, IM]))
v("longue devant cinéma à image égale", K.choisir([CI, LG])["id"] == "longue")
v("le choix manuel passe avant le croisement", K.choisir([IM, LG], "longue")["id"] == "longue")
v("l'édition ne passe qu'après l'image", K.choisir([dict(IM, tier=50), dict(CI, tier=90)])["id"] == "cine")
# 5) partiel
v("« ok » exige codec ou débit et son", K.compat({"id": "z", "hauteur": 2160})["niveau"] == "partiel" and K.compat({"id": "z", "codec": "HEVC"})["niveau"] == "partiel"
  and K.compat({"id": "z", "codec": "HEVC", "audio": [{"format": "DTS-HD Master Audio", "langue": "eng"}]})["niveau"] == "ok")
# 6) même contenu
def e(i, nom, **k):
    return dict({"id": i, "nom": nom, "libelle": i}, **k)
v("épisodes différents : pas de doublon", not G.grouper([e("a", "/s/Serie S01E01 [WEB].mkv"), e("b", "/s/Serie S01E02 [WEB].mkv")])["doublons"])
v("années différentes : pas de doublon", not G.grouper([e("a", "/f/Essai (2019) [Remux].mkv"), e("b", "/f/Essai (2020) [Remux].mkv")])["doublons"])
v("parties différentes : pas de doublon", not G.grouper([e("a", "/f/Essai (2019) part1.mkv"), e("b", "/f/Essai (2019) part2.mkv")])["doublons"])
v("même contenu : doublon signalé", len(G.grouper([e("a", "/f/Essai (2019) [Remux].mkv"), e("b", "/f/Essai (2019) [WEB].mkv")])["doublons"]) == 1)
v("trois fichiers, deux années : seul le vrai doublon", [d["ids"] for d in G.grouper([e("a", "/f/Essai (2019) [A].mkv"), e("b", "/f/Essai (2020) [B].mkv"), e("c", "/f/Essai (2020) [C].mkv")])["doublons"]] == [["b", "c"]])
# --- seconde vérification
v("sans titre : le texte avant l'année est lu", ed(nom="/f/Film.IMAX.2010.2160p.mkv") == "IMAX" and (ed(nom="/f/Film.Extended.Cut.2010.mkv") or "").startswith("longue"))
v("sans titre : incertain dit quand le mot précède l'année", C.edition_incertaine({"nom": "/f/Film.IMAX.2010.mkv"}) and C.edition_incertaine({"nom": "/f/Uncut.Gems.2019.mkv"})
  and not C.edition_incertaine({"nom": "/f/Film.2010.IMAX.mkv"}) and not C.edition_incertaine({"nom": "/f/Film.2010.mkv"}) and not C.edition_incertaine({"nom": "/f/Film.IMAX.2010.mkv", "titre": "Film"}))
v("avec titre : seul le titre est retiré", ed(nom="/f/Uncut.Gems.2019.mkv", titre="Uncut Gems") == "cinéma" and ed(nom="/f/Final.Cut.2004.mkv", titre="Final Cut") == "cinéma"
  and ed(nom="/f/Film.IMAX.2010.mkv", titre="Film") == "IMAX")
v("édition incertaine : rien de préféré", K.rang_edition({"nom": "/f/Film.IMAX.2010.mkv"}) == 0 and K.rang_edition({"nom": "/f/Film.IMAX.2010.mkv", "titre": "Film"}) == 1)
v("édition incertaine dite dans la comparaison", any("incertaine" in x for x in C.comparer([{"id": "a", "nom": "/f/Film.IMAX.2010.mkv"}, {"id": "b", "nom": "/f/Film.2010.mkv"}])["change"]))
# 2) grappes indépendantes de l'ordre, comparées à tous les membres
import itertools
fx = [e("a", "/f/Essai (2019) [A].mkv"), e("b", "/f/Essai [B].mkv"), e("c", "/f/Essai (2020) [C].mkv"), e("d", "/f/Essai (2020) [D].mkv")]
res = {tuple(sorted(tuple(d["ids"]) for d in G.grouper(list(p))["doublons"])) for p in itertools.permutations(fx)}
v("grappes : même résultat dans tous les ordres", len(res) == 1, res)
dbl = [set(d["ids"]) for d in G.grouper(fx)["doublons"]]
v("grappes : comparée à tous les membres (2019 et 2020 jamais ensemble)", {"c", "d"} in [x & {"c", "d"} for x in dbl] and not any("a" in x and x & {"c", "d"} for x in dbl), dbl)
# 3) source : bluray avant « web » nu, mot du titre sans effet
v("bluray avant le mot web nu", FI.source_depuis_nom("/f/Essai (2020) Blu-ray WEB.mkv", "Essai") == "bluray" and FI.source_depuis_nom("/f/Essai (2020) WEB.mkv", "Essai") == "webdl")
v("mot du titre : pas de source", FI.source_depuis_nom("/f/Web of Lies (2020) [Bluray-1080p].mkv", "Web of Lies") == "bluray" and FI.source_depuis_nom("/f/The Web (2019).mkv", "The Web") is None
  and FI.source_depuis_nom("/f/Remux Boys.2019.mkv", "Remux Boys") is None and FI.source_depuis_nom("/f/Web.Of.Lies.2020.mkv") is None)
# 4) notes vraies
ic = K.choisir([CI, ver("vide", "/m/Essai (2020) [Remux-2160p].mkv")])
v("pas d'édition citée quand aucune n'est préférée", "Édition préférée" not in ic["raison"], ic)
v("édition citée exactement", "(IMAX)" in K.choisir([CI, IM])["raison"] and "(version longue)" in K.choisir([CI, LG])["raison"] and "longue" not in K.choisir([CI, IM])["raison"].replace("Édition préférée", ""))
un = K.choisir([SANS, WE])
v("un seul tier connu : pas « meilleure source et meilleure image »", "meilleure source et meilleure image" not in un["raison"] and "seule version" in un["raison"], un)
v("deux tiers connus : meilleure source et image", "meilleure source et meilleure image" in K.choisir([WE, RM])["raison"])
gx = [e("p", "/f/Serie S01E01 [A].mkv"), e("q", "/f/Serie (2019) [B].mkv"), e("r", "/f/Serie (2020) [C].mkv")]
v("grappes : un membre inconnu ne fait pas le pont (q et r jamais ensemble)", all(not {"q", "r"} <= set(d["ids"]) for d in G.grouper(gx)["doublons"]) and [d["ids"] for d in G.grouper(gx)["doublons"]] == [["p", "q"]], G.grouper(gx)["doublons"])
print("\n%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
