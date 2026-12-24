#!/usr/bin/env python3
"""Essais hors Kodi de la logique « épisode suivant » de service.reperes.saut 1.3.0 (resources/lib/suite.py). Aucun accès réseau ni box.
usage : python3 -I scripts/tests/episode-suivant-test.py   (code 0 = tout passe)"""
import os, sys
K = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "plan", "am6b", "kit", "service.reperes.saut", "resources", "lib")
sys.path.insert(0, os.path.abspath(K))
import suite as S

def ep(i, s, e, f=None):
    return {"episodeid": i, "season": s, "episode": e, "file": f or "smb://h/tv/Serie/Season %02d/S%02dE%02d.mkv" % (s, s, e)}

n = 0
def ok(c, m):
    global n
    n += 1
    if not c:
        print("ÉCHEC :", m); sys.exit(1)

lib = [ep(1, 1, 1), ep(2, 1, 2), ep(3, 1, 3), ep(4, 2, 1), ep(5, 2, 2), ep(9, 0, 1)]
ok(S.prochain(lib, lib[0]) == ("ok", lib[1]), "n+1 dans la saison")
ok(S.prochain(lib, lib[2]) == ("ok", lib[3]), "passage à la saison suivante")
ok(S.prochain(lib, lib[4]) == ("fin", None), "dernier épisode")
ok(S.prochain(lib, lib[5])[0] == "ignorer", "spécial ignoré")
trou = [ep(1, 1, 1), ep(3, 1, 3)]
ok(S.prochain(trou, trou[0]) == ("absent", {"season": 1, "episode": 2}), "jamais par-dessus un trou")
anime = [ep(1, 1, 1), ep(2, 2, 27)]
ok(S.prochain(anime, anime[0]) == ("ok", anime[1]), "numérotation continue à la saison suivante")
double = [ep(1, 1, 1, "x/E01E02.mkv"), ep(2, 1, 2, "x/E01E02.mkv"), ep(3, 1, 3, "x/E03.mkv")]
ok(S.prochain(double, double[0]) == ("ok", double[2]), "fichier double sauté")
dup = [ep(1, 1, 1, "smb://h/tv/A/S01E01.mkv"), ep(2, 1, 2, "/var/media/usb/S01E02.mkv"), ep(3, 1, 2, "smb://h/tv/A/S01E02.mkv")]
ok(S.prochain(dup, dup[0]) == ("ok", dup[2]), "doublon : même dossier préféré")
ok(S.offset_generique({"generique_fin": {"debut": 1275, "fin": 1364}}, 1420) == 1275, "repère utilisable")
ok(S.offset_generique({"generique_fin": {"debut": 1275, "post_generique": True}}, 1420) is None, "scène après le générique : pas d'offset")
ok(S.offset_generique({"generique_fin": {"debut": 100}}, 1420) is None, "repère trop tôt ignoré")
R = {"customAutoPlayTime": "true", "autoPlayTimeM": "60", "autoPlayTimeXL": "90"}.get
ok(S.delai_upnext(24 * 60, lambda k: R(k, "")) == 60 and S.delai_upnext(70 * 60, lambda k: R(k, "")) == 90, "durées d'Up Next")
d = S.donnees_upnext({"episodeid": 1}, {"episodeid": 2}, 1275)
ok(d["play_info"] == {"episodeid": 2} and d["notification_offset"] == 1275, "charge utile")
ok(S.decoder('["%s"]' % S.encoder({"episodeid": 7})) == {"episodeid": 7}, "aller-retour base64")
v = S.donnees_upnext({"episodeid": 1}, None)
ok(v["next_episode"] is None and "play_info" not in v and v["current_episode"], "veto")
ok(S.message_fin("absent", {"season": 1, "episode": 3}) == "S01E03 pas encore dans la médiathèque", "message absent")
ok("prochain le 05/01/2027" in S.message_fin("fin", None, {"suite": {"etat": "pas_encore_diffuse", "date": "2027-01-05"}}), "date")
ok(S.message_fin("fin") == "Dernier épisode disponible dans la médiathèque", "fin sans station")
props = {"currentaudiostream": {"index": 0, "language": "jpn", "codec": "flac", "channels": 2},
         "audiostreams": [{"index": 0, "language": "jpn", "codec": "flac", "channels": 2}, {"index": 1, "language": "fre", "codec": "ac3", "channels": 6}],
         "subtitleenabled": True, "currentsubtitle": {"index": 2, "language": "fre", "isforced": False},
         "subtitles": [{"index": 0, "language": "eng"}, {"index": 1, "language": "fre", "isforced": True}, {"index": 2, "language": "fre", "isforced": False}]}
voulu = {"audio": "fre", "audio_codec": "ac3", "audio_canaux": 6, "sous": [True, "fre", True]}
ok(S.plan_pistes(voulu, props) == (1, 1), "VF + forcés FR")
ok(S.plan_pistes({"audio": "jpn", "sous": [False, "", False]}, props) == (None, "off"), "sous-titres coupés")
ok(S.plan_pistes({"audio": "ger", "sous": [True, "fre", False]}, props) == (None, None), "langue absente : rien")
ok(S.meme_choix(S.pistes(props), {"audio": "jpn", "sous": [True, "fre", False]}), "même choix")
ok(S.tmdbh_episode("plugin://plugin.video.themoviedb.helper/?info=play&tmdb_type=tv&tmdb_id=1668&season=1&episode=1") == (1668, 1, 1), "adresse de la fiche")
ok(S.tmdbh_episode("plugin://plugin.video.themoviedb.helper/?info=play&tmdb_type=movie&tmdb_id=1") is None, "film de la fiche")
ok(S.item_episode({"type": "unknown", "file": "plugin://plugin.video.themoviedb.helper/?info=play&tmdb_type=tv&tmdb_id=1&season=2&episode=3"}, ""), "épisode de la fiche reconnu")
ok(not S.item_episode({"type": "movie", "file": "smb://x/film.mkv"}, ""), "film")
print("%d essais OK" % n)
