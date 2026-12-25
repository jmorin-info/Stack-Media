#!/usr/bin/env python3
"""Essai hors ligne (qualite-lot-20261225) : bazarr-series-vo.py (choix et ordre des épisodes en VO sans sous-titre français, relances,
épisodes à sous-titre recalé écartés, file prioritaire respectée, rythme 30 par jour, minuterie hors 17:00-23:00 et hors nuit).
Aucun réseau : fonctions pures seulement, faux épisodes Sonarr / Bazarr, dossier d'état temporaire."""
import importlib.util, json, os, re, sys, tempfile
PILE = "/srv/media-stack"
os.environ["BAZARR_SERIES_VO_ETAT"] = tempfile.mkdtemp(prefix="bazarr-series-vo-")
sys.path.insert(0, PILE + "/scripts")
sp = importlib.util.spec_from_file_location("bsv", PILE + "/scripts/bazarr-series-vo.py"); B = importlib.util.module_from_spec(sp); sp.loader.exec_module(B)
ok = ko = 0


def verifier(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("  ok  " if c else "  KO  ") + nom + ("" if c else "   %s" % (detail,)))


def serie(i, orig="Japanese", tmdb=None):
    return {"id": i, "title": "S%d" % i, "tmdbId": tmdb or 100 + i, "originalLanguage": {"name": orig}}


def ep(eid, s=1, e=1):
    return {"id": eid, "seasonNumber": s, "episodeNumber": e}


def fic(path, audio="jpn"):
    return {"path": path, "mediaInfo": {"audioLanguages": audio}}


FR_EXT = {"code2": "fr", "forced": False, "path": "/x.fr.srt"}
FR_INT = {"code2": "fr", "forced": False, "path": None}
SER = [serie(1), serie(2, "French"), serie(3, tmdb=555)]
EPS = {1: [(ep(11, 1, 2), fic("/data/trident/series/A/a2.mkv")), (ep(10, 1, 1), fic("/data/trident/series/A/a1.mkv")),
           (ep(12, 1, 3), fic("/data/trident/series/A/a3.mkv", "fre")), (ep(13, 1, 4), fic("/data/trident/series/A/a4.mkv")),
           (ep(14, 1, 5), fic("/data/trident/series/A/a5.mkv")), (ep(15, 1, 6), None), (ep(16, 1, 7), fic("/data/trident/series/A/a7.mkv")),
           (ep(17, 1, 8), fic("/data/trident/series/A/a8.mkv")), (ep(18, 1, 9), fic("/data/trident/series/A/a9.mkv", "und"))],
       2: [(ep(20), fic("/data/trident/series/F/f1.mkv", "fre"))],
       3: [(ep(30), fic("/data/trident/series/B/b1.mkv"))]}
BZ = {10: {"subtitles": []}, 11: {"subtitles": []}, 12: {"subtitles": []}, 13: {"subtitles": [FR_EXT]}, 14: {"subtitles": [FR_INT]},
      16: {"subtitles": []}, 17: {"subtitles": []}, 18: {"subtitles": []}, 20: {"subtitles": []}, 30: {"subtitles": []}}
journal = [json.dumps({"lot": "shippuden-st-fr-20261225", "action": "ecrit", "cible": "/srv/media/trident/Séries/A/a7.mkv"}), "pas du json",
           json.dumps({"lot": "naruto-dvd", "action": "ecrit", "cible": "/var/tmp/dvd-8.wav", "sortie": "/srv/media/trident/Séries/A/a8.fr.srt"})]
rec = B.recales(journal)
verifier("journal du recalage : chemin hôte traduit en chemin Sonarr ; vidéo retrouvée par le .srt posé quand la cible est un .wav", {"/data/trident/series/A/a7.mkv", "/data/trident/series/A/a8"} <= rec, rec)
T = 2e9
etat = {"episodes": {"11": {"t": T - 86400, "essais": 1}}}
prio = {"18": T - 3600}
rangs = B.rangs_series({"titres": [{"cle": "serie-555"}]}, {})
c, cpt = B.candidats(SER, EPS, BZ, etat, rangs, maintenant=T, recale=rec, prio=prio)
ids = [x["eid"] for x in c]
verifier("série française et VF seule : écartées", 20 not in ids and 12 not in ids and cpt["vf_seule"] == 1, (ids, cpt))
verifier("sous-titre français externe OU intégré : jamais recherché (rien d'écrasé ni doublé)", 13 not in ids and 14 not in ids and cpt["avec_fr"] == 2, cpt)
verifier("épisode sans fichier : écarté", 15 not in ids, ids)
verifier("épisodes à sous-titre recalé (par la vidéo ou par le .srt) : écartés et comptés", 16 not in ids and 17 not in ids and cpt["recale"] == 2, cpt)
verifier("épisode cherché par la file prioritaire il y a moins de 14 jours : laissé", 18 not in ids and cpt["prio"] == 1, cpt)
verifier("épisode cherché par cette file il y a moins de 14 jours : en attente", 11 not in ids and cpt["attente"] == 1, cpt)
verifier("ordre : série bientôt regardée d'abord, puis saisons et épisodes dans l'ordre", ids == [30, 10], ids)
c2, cpt2 = B.candidats(SER, EPS, BZ, {"episodes": {"10": {"t": T - 20 * 86400, "essais": 3}}}, rangs, maintenant=T, recale=rec, prio={})
verifier("trois essais sans résultat : abandonné", 10 not in [x["eid"] for x in c2] and cpt2["abandon"] == 1, cpt2)
verifier("rythme : 30 recherches par jour (accord du 25/12)", B.PAR_PASSAGE * B.PASSAGES_JOUR == 30, (B.PAR_PASSAGE, B.PASSAGES_JOUR))
heures = re.findall(r"OnCalendar=\*-\*-\* (\d\d):(\d\d)", open(PILE + "/scripts/media-bazarr-series-vo.timer", encoding="utf-8").read())
verifier("minuterie : %d passages, hors 17:00-23:00 et hors nuit (07:00-17:00)" % len(heures),
         len(heures) == B.PASSAGES_JOUR and all(7 <= int(h) < 17 for h, _ in heures), heures)
svc = open(PILE + "/scripts/media-bazarr-series-vo.service", encoding="utf-8").read()
verifier("service : --appliquer sans autre nombre (PAR_PASSAGE)", "bazarr-series-vo.py --appliquer\n" in svc, svc)
B.sauver({"episodes": {"1": {"res": "trouve"}}, "passages": []})
verifier("état : écrit puis relu", B.charger()["episodes"]["1"]["res"] == "trouve")
print("bazarr-series-vo : %d ok, %d KO" % (ok, ko))
sys.exit(1 if ko else 0)
