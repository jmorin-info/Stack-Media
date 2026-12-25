#!/usr/bin/env python3
"""Essai hors ligne (coherence-20261225) : bazarr-films-vo.py (choix et ordre des films en VO sans .srt français, relances, ligne du bilan).
Aucun réseau : fonctions pures seulement, faux films Radarr / Bazarr."""
import importlib.util, os, sys, tempfile
os.environ.setdefault("MEDIA_DECISIONS_DITES", tempfile.mkdtemp(prefix="dites-essai-"))   # environnement-20261225 : décisions « dites » des essais hors des vrais journaux (le 25/12, Digger et « Serie S08E08 » y étaient écrits)
PILE = "/srv/media-stack"
os.environ["BAZARR_VO_ETAT"] = tempfile.mkdtemp(prefix="bazarr-vo-")
sys.path.insert(0, PILE + "/scripts")
sp = importlib.util.spec_from_file_location("bvo", PILE + "/scripts/bazarr-films-vo.py"); B = importlib.util.module_from_spec(sp); sp.loader.exec_module(B)
import lib_commun as LC  # noqa: E402
ok = ko = 0


def verifier(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("  ok  " if c else "  KO  ") + nom + ("" if c else "   %s" % (detail,)))


def film(i, orig="English", audio="eng/fre", tmdb=None, ajoute="2026-12-01"):
    return {"id": i, "title": "F%d" % i, "year": 2020, "hasFile": True, "tmdbId": tmdb or 1000 + i, "added": ajoute,
            "originalLanguage": {"name": orig}, "movieFile": {"mediaInfo": {"audioLanguages": audio}}}


def bz(i, subs=()):
    return {"radarrId": i, "subtitles": list(subs)}

FR_EXT = {"code2": "fr", "forced": False, "path": "/x.fr.srt"}
FR_INT = {"code2": "fr", "forced": False, "path": None}
FR_FORCE = {"code2": "fr", "forced": True, "path": "/x.fr.forced.srt"}
R = [film(1), film(2, audio="und"), film(3, audio="fre"), film(4, orig="French", audio="fre"), film(5), film(6), film(7, orig="Spanish", audio="fre/eng/spa"),
     film(8, orig="German", audio="deu/fre"), film(9, ajoute="2026-12-20"), film(10, tmdb=555), film(11, tmdb=777)]
Z = [bz(1), bz(2), bz(3), bz(4), bz(5, [FR_EXT]), bz(6, [FR_INT, FR_FORCE]), bz(7), bz(8), bz(9), bz(10), bz(11)]
rangs = B.rangs_priorite({"titres": [{"cle": "serie-555"}, {"cle": "film-777"}]}, {"parent": [{"type": "movie", "tmdb": 555}, {"type": "tv", "tmdb": 777}]})
c, cpt = B.candidats(R, Z, {"films": {}}, rangs, maintenant=1e9)
ids = [x["id"] for x in c]
verifier("VF seule (« fre ») et film français : écartés", 3 not in ids and 4 not in ids, ids)
verifier("audio non étiquetée (« und ») : retenue", 2 in ids, ids)
verifier("codes à trois lettres et variantes (spa, deu) : VO reconnue", 7 in ids and 8 in ids, ids)
verifier(".srt français externe : jamais recherché (rien d'écrasé)", 5 not in ids and cpt["avec_srt"] == 1, cpt)
verifier("piste française intégrée ou .srt forcé seul : recherché (le téléphone ne s'en sert pas)", 6 in ids, ids)
verifier("ordre : bientôt regardé, puis Ma liste, puis le reste (ajouts récents d'abord)", ids[:3] == [11, 10, 9], ids)
etat = {"films": {"1": {"t": 1e9 - 86400, "essais": 1}, "2": {"t": 1e9 - 20 * 86400, "essais": 1}, "6": {"t": 1, "essais": 3}}}
c, cpt = B.candidats(R, Z, etat, {}, maintenant=1e9)
ids = [x["id"] for x in c]
verifier("sans résultat il y a 1 jour : pas relancé avant 14 jours", 1 not in ids and cpt["attente"] == 1, cpt)
verifier("sans résultat il y a 20 jours : relancé, après les jamais cherchés", 2 in ids and ids.index(2) > ids.index(7), ids)
verifier("3 essais sans résultat : abandonné", 6 not in ids and cpt["abandon"] == 1, cpt)
verifier("rythme : 15 par passage, 60 s d'écart, deux passages par jour", B.PAR_PASSAGE == 15 and B.PAUSE == 60)
d = LC.regle_de("Sous-titres français ajoutés : 12", "F1, F2")
verifier("bilan : classe B, au bilan", d and d[1] == "B" and d[2] == "bilan", d)
verifier("bilan : « Sous-titres français ajoutés : N »", LC.ligne_bilan("Sous-titres français ajoutés : 12", "F1") == "Sous-titres français ajoutés : 12",
         LC.ligne_bilan("Sous-titres français ajoutés : 12", "F1"))
src = open(PILE + "/scripts/bazarr-films-vo.py").read()
verifier("aucune génération de sous-titres ni écriture de fichier vidéo dans le script", "whisper" not in src.lower() and "ffmpeg" not in src and "/api/movies/subtitles?" in src)
print("bazarr-films-vo : %d vérifications, %d échec(s)" % (ok + ko, ko))
sys.exit(1 if ko else 0)
