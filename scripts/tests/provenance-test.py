#!/usr/bin/env python3
"""Essai de scripts/fichiers/provenance.py : données fabriquées, hors ligne."""
import importlib.util, os, sys
RACINE = os.environ.get("MEDIA_STACK_RACINE", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
s = importlib.util.spec_from_file_location("prov", RACINE + "/scripts/fichiers/provenance.py"); P = importlib.util.module_from_spec(s); s.loader.exec_module(P)
ok = ko = 0
def verif(nom, c, info=""):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print("ÉCHEC", nom, info)

mf = {"id": 7, "dateAdded": "2026-12-13T10:00:00Z", "releaseGroup": None, "path": "/data/library/films/X/X.mkv",
      "quality": {"quality": {"name": "Bluray-2160p", "source": "bluray", "modifier": "remux"}}}
h = [{"eventType": "grabbed", "date": "2026-12-12T10:00:00Z", "indexer": "NomIndexeurSecret", "sourceTitle": "Film.2020.UHD.BluRay.REMUX.DV-TEAMX", "data": {"indexer": "NomIndexeurSecret"}},
     {"eventType": "downloadFolderImported", "date": "2026-12-13T09:59:00Z", "sourceTitle": "Film.2020.UHD.BluRay.REMUX.DV-TEAMX", "data": {"fileId": 7}}]
r = P.provenance(mf, h, {"provenance": "Trident"})
verif("source remux", r["source"]["code"] == "remux", r)
verif("équipe lue dans le nom importé", r["equipe"] == "TEAMX", r)
verif("date d'arrivée lisible", r["arrivee"]["lisible"] == "13 décembre 2026", r)
verif("lieu station", r["lieu"]["code"] == "station")
verif("nom d'indexeur jamais affiché", "Indexeur" not in str(r) and "indexer" not in str(r).lower(), r)
verif("import d'un autre fichier ignoré", P.provenance(dict(mf, id=8, releaseGroup=None), h[1:], None)["equipe"] is None)
verif("groupe Radarr prioritaire", P.provenance(dict(mf, releaseGroup="AUTRE"), h, None)["equipe"] == "AUTRE")
verif("distant", P.provenance({}, None, {"provenance": "débrideur"})["lieu"]["code"] == "distant")
verif("box", P.provenance({"path": "/var/media/usb1/x.mkv"}, None, None)["lieu"]["code"] == "box")
vide = P.provenance(None, None, None)
verif("rien de connu : champs null, lieu inconnu", vide["source"] is None and vide["equipe"] is None and vide["arrivee"] is None and vide["lieu"]["code"] == "inconnu", vide)
verif("qualité inconnue : pas de source inventée", P.provenance({"quality": {"quality": {"name": "Unknown", "source": "unknown", "modifier": "none"}}}, None, None)["source"] is None)
verif("chemin absent de la station : lieu inconnu", P.provenance({"path": "/data/library/n-existe-pas/x.mkv"}, None, None, P.lien_distant_hote)["lieu"]["code"] == "inconnu")
verif("WEB", P.source_de("Film.1080p.WEB-DL.DDP5.1-GRP")[0] == "web-dl" and P.equipe_de("Film.1080p.WEB-DL-GRP.mkv") == "GRP")

import time
os.environ["TZ"] = "UTC"; time.tzset()     # conteneur en UTC : le résultat ne doit pas en dépendre
verif("dateAdded UTC converti en heure locale", P.date_locale("2026-12-13T23:30:00Z") == "2026-12-14" and P.date_locale("2026-12-13T12:00:00.1234567Z") == "2026-12-13" and P.date_locale("n'importe quoi") is None)
verif("arrivée en date locale", P.provenance({"id": 1, "dateAdded": "2026-12-13T23:30:00Z"}, None, None)["arrivee"]["lisible"] == "14 décembre 2026")
verif("« usb » dans un titre n'est pas la box", P.lieu_de("/srv/media/Film usb edition/x.mkv") == "inconnu" and P.lieu_de("/var/media/usb1/x.mkv") == "box" and P.lieu_de("/var/mediaX/x.mkv") == "inconnu")
verif("nom sans équipe : rien", P.equipe_de("Spider-Man.2002.1080p.x264") is None and P.equipe_de("Film.2020.1080p.WEB-DL") is None and P.equipe_de("Film.2020.x264-GRP.mkv") == "GRP")
sans = {"eventType": "downloadFolderImported", "date": "2026-12-13T09:59:00Z", "sourceTitle": "Autre.Film.2020.REMUX-AUTRE", "data": {}}
rr = P.provenance({"id": 7}, [sans], None)
verif("historique sans fileId : jamais attribué", rr["equipe"] is None and rr["source"] is None and rr["arrivee"] is None, rr)
os.environ["FICHIERS_FUSEAU"] = "Nulle/Part"
try:
    P.date_locale("2026-12-13T23:30:00Z"); levee = False
except P.FuseauIndisponible:
    levee = True
rz = P.provenance({"id": 1, "dateAdded": "2026-12-13T23:30:00Z"}, None, None)
verif("fuseau indisponible : dit, jamais une date fausse", levee and rz["arrivee"] is None and "fuseau" in rz["avertissement"] and "fuseau" in rz["phrase"], rz)
os.environ["FICHIERS_FUSEAU"] = "Asia/Tokyo"
verif("fuseau réglable", P.date_locale("2026-12-13T16:00:00Z") == "2026-12-14")
print("provenance-test : %d ok, %d échec(s)" % (ok, ko)); sys.exit(1 if ko else 0)
