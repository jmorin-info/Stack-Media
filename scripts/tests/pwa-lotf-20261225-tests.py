#!/usr/bin/env python3
"""pwa-suite-20261224 (lot F, étude source-indexeur-20261225 § 4a) : deux défauts contre les règles de jmorin.
A1 : jamais de version allégée proposée (HDLight, 4KLight, mHD et variantes) : écartée partout où la page propose une version, comptée.
A2 : « French » / « FR » du TITRE n'est pas une VF (« The French Dispatch » en VO) : l'étiquette de langue se lit après le titre et l'année.
Essai HORS LIGNE : noms fabriqués, fonctions pures ; aucune requête. Usage : python3 -I pwa-lotf-20261225-tests.py [DOSSIER_APP]"""
import importlib, os, sys, tempfile

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
os.environ["DEMANDES_ETAT"] = os.path.join(tempfile.mkdtemp(prefix="pwa-lotf-"), "etat.db")
sys.path.insert(0, APP)
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


V = importlib.import_module("versions_lib")
LEGERES = ["Film.2021.MULTi.VFF.1080p.HDLight.x264-EQ", "Film.2021.MULTi.4KLight.HDR.2160p-EQ", "Film 2021 MULTi mHD 1080p x264-EQ",
           "Film.2021.FRENCH.HD-Light.1080p-EQ", "Film.2021.Ultra.HDLight.2160p-EQ", "Film.2021.MULTi.1080p.Light.x265-EQ", "Film.2021.m-HD.720p-EQ",
           "Film.2021.MULTi.4K.Light.HDR-EQ"]
verifier("HDLight, 4KLight, mHD et variantes reconnus", all(V.est_allegee(n) for n in LEGERES))
verifier("aucune fausse alerte (remux, WEB, titre « Light »)", not any(V.est_allegee(n) for n in (
    "Film.2021.MULTi.2160p.UHD.BluRay.REMUX.DV-EQ", "Film.2021.MULTi.1080p.WEB.H264-EQ", "Light.Year.2022.MULTi.2160p.WEB-EQ",
    "Nightlight.2022.1080p.BluRay-EQ", "MHDX.2021.1080p.WEB-EQ")))
verifier("versions_lib : une allégée est classée « light »", V.analyser("Film.2021.MULTi.mHD.1080p-EQ")["source"] == "light")
D = importlib.import_module("dispo")
m = {"titre": "Film", "annee": 2021}
rel = [{"title": n, "size": 8e9, "infoHash": "%040d" % i} for i, n in enumerate(LEGERES)] + [{"title": "Film.2021.MULTi.VFF.2160p.WEB.DV-EQ", "size": 2e10, "infoHash": "f" * 40}]
c = D.candidats(rel, m, "movie", 1, 1)
verifier("dispo.candidats : aucune allégée parmi les options", [x["nom"] for x in c] == ["Film.2021.MULTi.VFF.2160p.WEB.DV-EQ"])
verifier("dispo : nombre d'allégées écartées transmis", '"allegees_ecartees": sum(1 for r in pool if versions_lib.est_allegee' in lire("dispo.py"))
O = importlib.import_module("options")
g, n = O.sans_allegees([{"release": LEGERES[0]}, {"release": "Film.2021.MULTi.2160p.WEB-EQ"}, {"release": LEGERES[2]}])
verifier("options : allégées retirées de « Regarder / Télécharger », comptées", n == 2 and [x["release"] for x in g] == ["Film.2021.MULTi.2160p.WEB-EQ"])
vp = lire("versions.py")
verifier("Choisir la version : allégées retirées de la liste, comptées ; prise et lecture refusées", '"allegees": allegees' in vp
         and vp.count('V.est_allegee(v.get("nom"))') >= 4 and "d.allegees" in lire("versions.js"))
verifier("« Vient de sortir » : une allégée n'est pas proposée", "vl.est_allegee(e.get(\"paru\"))" in lire("monde.py"))
verifier("une ligne « N versions allégées écartées »", "allégée${R.allegees_ecartees>1" in lire("options.js"))
# A2
FD = "The.French.Dispatch.2021.2160p.WEB.DDP5.1.Atmos.H265-EQ"
verifier("« The French Dispatch » en VO : pas une VF (dispo)", D.langue_release(FD) == "vo")
verifier("« The French Dispatch » en VO : pas une VF (versions_lib)", "fre" not in V.langues_nom(FD)["audio"] and V.langues_nom(FD)["vf_type"] is None)
verifier("« French Connection » 1971 en VO : pas une VF", D.langue_release("The.French.Connection.1971.1080p.BluRay.DTS-EQ") == "vo")
verifier("une vraie VF reste une VF", D.langue_release("The.French.Dispatch.2021.FRENCH.1080p.WEB-EQ") == "vf"
         and V.langues_nom("Film.2021.TRUEFRENCH.1080p.WEB-EQ")["vf_type"] == "VFF" and D.langue_release("Film.2021.MULTi.VFF.1080p-EQ") == "multi")
verifier("titre commençant par une année (« 1917 ») : l'année du film sert de repère", D.langue_release("1917.2019.FRENCH.1080p.BluRay-EQ") == "vf"
         and D.langue_release("1917.2019.1080p.BluRay-EQ") == "vo")
verifier("série : repère SxxEyy", D.langue_release("French.Kiss.S01E02.1080p.WEB-EQ") == "vo" and D.langue_release("Show.S01E02.FRENCH.1080p.WEB-EQ") == "vf")
I = importlib.import_module("intelligence")
verifier("intelligence : même lecture", "VF" not in I.qualite(FD).split(" · ") and "VF" in I.qualite("Film.2021.FRENCH.1080p.WEB-EQ").split(" · "))
print(f"lot F : {OK} ok, {KO} échec(s)")
sys.exit(1 if KO else 0)
