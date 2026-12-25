#!/usr/bin/env python3
"""pwa-suite-20261224 : essais HORS LIGNE de son_lib (une seule source pour le son) et de son branchement (regarder.py, portail.py).
Cas du constat 2 : VO TrueHD Atmos 7.1 (piste attendue) + VF Dolby Digital Plus en première piste : jamais « compressé », badge « Atmos ».
Usage : python3 -I pwa-son-20261224-tests.py [DOSSIER_APP]"""
import importlib, json, os, sys, tempfile
APP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app")
TMP = tempfile.mkdtemp(prefix="pwa-son-")
os.environ["PISTES_AUDIO"] = os.path.join(TMP, "pistes.json")
sys.path.insert(0, os.path.abspath(APP))
S = importlib.import_module("son_lib")
R = importlib.import_module("regarder")
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


verifier("sans fichier de pistes : rien (repli Radarr)", S.texte(10) == "" and S.badge(10) is None)
F = "smb://x/films/Film (2019) {tmdb-10}/Film (2019) {tmdb-10} [MULTi][Remux-2160p][EAC3 5.1].mkv"
D = {F: {"type": "film", "regle": "vo-stfr", "vo": "eng", "attendue": {"index": 1, "langue": "eng", "codec": "TrueHD Atmos", "famille": "truehd", "canaux": 7.1},
         "pistes": [[0, "fre", "EAC3", 5.1], [1, "eng", "TrueHD Atmos", 7.1], [2, "eng", "AC3", 5.1]]},
     "smb://x/films/Anime {tmdb-11}/a.mkv": {"type": "film", "regle": "dessin-anime", "attendue": {"index": 0, "langue": "fre", "codec": "DTS", "famille": "dca", "canaux": 5.1},
         "pistes": [[0, "fre", "DTS", 5.1], [1, "eng", "DTS-HD MA", 7.1]]},
     "smb://x/films/X {tmdb-12}/x.mkv": {"type": "film", "attendue": {"index": 0, "langue": "eng", "codec": "DTS-X", "famille": "dtshd_ma", "canaux": 7.1}, "pistes": [[0, "eng", "DTS-X", 7.1]]}}
json.dump(D, open(os.environ["PISTES_AUDIO"], "w"))
verifier("VO TrueHD Atmos + VF DD+ : « VO : TrueHD Atmos · sans perte · VF : Dolby Digital Plus 5.1 »", S.texte(10) == "VO : TrueHD Atmos · sans perte · VF : Dolby Digital Plus 5.1")
verifier("jamais « compressé » pour la piste sans perte écoutée", "compressé" not in S.texte(10))
verifier("badge « Atmos »", S.badge(10) == "Atmos")
verifier("ligne courte « son Atmos »", S.court(10) == "son Atmos")
verifier("dessin animé : la VF servie est dite (compressée)", S.texte(11) == "VF : DTS 5.1 · compressé" and S.badge(11) == "")
verifier("DTS:X : sans perte, badge DTS:X", S.texte(12) == "VO : DTS:X · sans perte" and S.badge(12) == "DTS:X")
sys.modules["son_lib"] = S
v = {"audio": "EAC3", "canaux": "5.1", "res_txt": "4K", "hdr_txt": "Dolby Vision", "taille": 60e9}
verifier("regarder.son : la piste servie, pas la première de Radarr", R.son(v, 10).startswith("VO : TrueHD Atmos · sans perte"))
verifier("regarder.resume : « son Atmos »", "son Atmos" in R.resume(v, 10) and "EAC3" not in R.resume(v, 10))
verifier("regarder.son sans mesure : repli Radarr", "EAC3" in R.son(v, 99))
print("son : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
