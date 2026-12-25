#!/usr/bin/env python3
"""Essai hors ligne (qualite-lot-20261225) : garder-vf-series.py (dossier voisin, fichiers d'accompagnement, plan par épisode prouvé,
refus si destination occupée ou autre disque, contrôle d'image 4:3 progressif). Aucun réseau, aucun fichier touché."""
import importlib.util, os, sys, tempfile
PILE = "/srv/media-stack"
os.environ["GVS_REGISTRE"] = tempfile.mkdtemp(prefix="gvs-") + "/registre.json"
os.environ["GVS_SAUVE"] = tempfile.mkdtemp(prefix="gvs-s-")
sys.path.insert(0, PILE + "/scripts/qualite")
sp = importlib.util.spec_from_file_location("gvs", PILE + "/scripts/qualite/garder-vf-series.py"); G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G)
ok = ko = 0


def verifier(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("  ok  " if c else "  KO  ") + nom + ("" if c else "   %s" % (detail,)))


D = "/srv/media/trident/Séries/Naruto VF 1080p (Intégrale)"
verifier("dossier voisin : même disque, noms inchangés, hors du dossier de la série",
         G.voisin(D + "/Season 01/a b.mkv", D) == D + " - Version VF/Season 01/a b.mkv")
try:
    G.voisin("/ailleurs/x.mkv", D); verifier("fichier hors série refusé", False)
except ValueError:
    verifier("fichier hors série refusé", True)
noms = ["N - S01E01 - A.mkv", "N - S01E01 - A.nfo", "N - S01E01 - A.nfo.avant", "N - S01E01 - A-thumb.jpg", "N - S01E01 - A.fr.srt",
        "N - S01E01 - AB.mkv", "N - S01E01 - A.mp4", "N - S01E10 - Z.nfo"]
acc = G.accompagnants(noms, "N - S01E01 - A.mkv")
verifier("accompagnants : .nfo, .nfo.avant, -thumb.jpg, .srt ; jamais une autre vidéo ni un autre épisode",
         acc == ["N - S01E01 - A-thumb.jpg", "N - S01E01 - A.fr.srt", "N - S01E01 - A.nfo", "N - S01E01 - A.nfo.avant"], acc)
verifier("liste d'épisodes : 1-3,7", G.lire_episodes("1-3,7") == {1, 2, 3, 7} and G.lire_episodes("tous") is None)

serie = {"id": 96, "path": "/data/trident/series/Naruto VF 1080p (Intégrale)"}
eps = [{"id": 100 + n, "absoluteEpisodeNumber": n, "seasonNumber": 1, "episodeNumber": n, "hasFile": n != 4, "episodeFileId": 900 + n} for n in range(1, 7)]
fs = {900 + n: {"id": 900 + n, "path": serie["path"] + "/Season 01/N - S01E%02d - T.mkv" % n, "size": 10} for n in range(1, 7)}
preuves = {"serie": 96, "pack": "PACK", "episodes": [{"abs": n, "dvd": "Naruto.%03d.mkv" % n, "prouve": n != 2, "motif": "x"} for n in range(1, 7)]}
present = {"%s/PACK/Naruto.%03d.mkv" % (G.DEBRID_HOTE, n) for n in (1, 2, 3, 4, 6)}
occupe = {D + " - Version VF/Season 01/N - S01E03 - T.mkv"}
lignes = G.plan(serie, eps, fs, preuves, lambda d: ["N - S01E01 - T.mkv", "N - S01E01 - T.nfo"], lambda p: p in present or p in occupe,
                lambda a, b: True)
dec = {l["abs"]: l["decision"] for l in lignes}
verifier("décisions : prouvé -> prendre ; non prouvé -> laissé ; destination occupée -> refusé ; DVD absent du montage -> laissé",
         dec == {1: "prendre", 2: "laissé", 3: "refusé", 4: "prendre", 5: "laissé", 6: "prendre"}, dec)
l1 = lignes[0]
verifier("épisode 1 : VF déplacée avec son .nfo, lien vers le fichier du DVD dans le montage du conteneur",
         l1["vf"]["dest"] == D + " - Version VF/Season 01/N - S01E01 - T.mkv" and len(l1["vf"]["accompagnants"]) == 1
         and l1["dvd"]["cible"] == G.DEBRID_CONT + "/PACK/Naruto.001.mkv", l1)
verifier("épisode sans VF (S01E04) : pris, rien à garder", lignes[3]["vf"] is None and "absente" in lignes[3]["motif"])
autre_disque = G.plan(serie, eps, fs, preuves, lambda d: [], lambda p: p in present, lambda a, b: False, {1})
verifier("autre disque : refusé (jamais de copie)", autre_disque[0]["decision"] == "refusé", autre_disque)
verifier("choix des épisodes respecté", [l["abs"] for l in autre_disque] == [1])
verifier("image 4:3 progressive acceptée", G.image_ok({"w": 720, "h": 480, "dar": "4:3", "champs": "progressive", "idet": [1, 0, 399]})[0])
verifier("image 16:9 refusée", not G.image_ok({"w": 853, "h": 480, "dar": "16:9", "champs": "progressive", "idet": None})[0])
verifier("image entrelacée refusée", not G.image_ok({"w": 720, "h": 480, "dar": "4:3", "champs": "tt", "idet": [300, 0, 100]})[0])
print("garder-vf-series : %d ok, %d KO" % (ok, ko))
sys.exit(1 if ko else 0)
