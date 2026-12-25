#!/usr/bin/env python3
"""pwa-suite-20261224 : dispo.doit_chercher ne se fie plus au seul calendrier (essais HORS LIGNE, aucune requête).
Cas : relevé réel présent (vérifié même si la sortie vidéo est lointaine), relevé CAM / TELESYNC (écarté : retombe sur le calendrier),
relevé sans version, pas de relevé (calendrier d'avant), sortie vidéo française passée, série inchangée.
Usage : python3 -I pwa-dispo-reelles-20261224-tests.py [DOSSIER_APP]"""
import datetime, importlib, json, os, sys, tempfile
APP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app")
TMP = tempfile.mkdtemp(prefix="pwa-dispo-")
os.environ["VERSIONS_REELLES"] = os.path.join(TMP, "reelles.json")
os.environ.setdefault("DEMANDES_ETAT", os.path.join(TMP, "etat.db"))
sys.path.insert(0, os.path.abspath(APP))
D = importlib.import_module("dispo")
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


a = D.aujourdhui()
loin = (a + datetime.timedelta(days=120)).isoformat()
recent = (a - datetime.timedelta(days=10)).isoformat()
passe = (a - datetime.timedelta(days=3)).isoformat()
json.dump({"films": {"1": {"meilleure": {"texte": "2160p WEB-DL DV DDP Atmos"}},
                     "2": {"meilleure": {"texte": "Film 2026 HDCAM x264"}, "meilleure_fr": {"texte": "TELESYNC FRENCH"}},
                     "3": {"meilleure": {}, "meilleure_fr": {}}}}, open(os.environ["VERSIONS_REELLES"], "w"))
verifier("relevé réel : vérifié malgré une sortie vidéo dans 4 mois", D.doit_chercher("movie", {"tmdb": 1, "cin_fr": recent, "vid_monde": loin}))
verifier("CAM / TELESYNC : écarté, le calendrier décide (non)", not D.doit_chercher("movie", {"tmdb": 2, "cin_fr": recent, "vid_monde": loin}))
verifier("relevé vide : calendrier (non)", not D.doit_chercher("movie", {"tmdb": 3, "cin_fr": recent, "vid_monde": loin}))
verifier("sans relevé : calendrier d'avant (non)", not D.doit_chercher("movie", {"tmdb": 4, "cin_fr": recent, "vid_monde": loin}))
verifier("sortie vidéo française passée : oui", D.doit_chercher("movie", {"tmdb": 5, "cin_fr": recent, "vid_fr": passe, "vid_monde": loin}))
verifier("sortie vidéo mondiale passée : oui (comme avant)", D.doit_chercher("movie", {"tmdb": 6, "vid_monde": passe}))
verifier("sans identifiant : calendrier", not D.doit_chercher("movie", {"cin_fr": recent, "vid_monde": loin}))
verifier("série : inchangé", D.doit_chercher("tv", {"sortie": passe}) and not D.doit_chercher("tv", {"sortie": loin}))
os.remove(os.environ["VERSIONS_REELLES"])
verifier("relevé disparu : pas d'erreur, calendrier", not D.doit_chercher("movie", {"tmdb": 9, "cin_fr": recent, "vid_monde": loin}))
print("dispo-reelles : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
