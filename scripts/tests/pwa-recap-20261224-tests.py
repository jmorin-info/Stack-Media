#!/usr/bin/env python3
"""Essais HORS LIGNE du récap (chantier pwa-suite-20261224) : index des bandes-annonces locales, service par plages (Range),
profil de spectateur, écrans sans mesure retirés. Aucun réseau ; fichiers dans un dossier temporaire.
Usage : python3 -I pwa-recap-20261224-tests.py [DOSSIER_APP]"""
import importlib, io, os, sys, tempfile

APP = sys.argv[1] if len(sys.argv) > 1 else "/srv/media-stack/config/demandes/app"
TMP = tempfile.mkdtemp(prefix="recap-essai-")
os.environ["BIBLIOTHEQUE"] = TMP
os.makedirs(os.path.join(TMP, "trailers-trident", "Dune (2021) {tmdb-438631}"))
os.makedirs(os.path.join(TMP, "movies", "Sans BA (2020) {tmdb-5}"))
CONTENU = bytes(range(256)) * 40
open(os.path.join(TMP, "trailers-trident", "Dune (2021) {tmdb-438631}", "movie-trailer.mp4"), "wb").write(CONTENU)
sys.path.insert(0, os.path.abspath(APP))
recap = importlib.import_module("recap")
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    if cond:
        OK += 1
    else:
        KO += 1
        print("ÉCHEC :", nom)


verifier("index : bande-annonce trouvée", recap.index_ba() == {438631: os.path.join(TMP, "trailers-trident", "Dune (2021) {tmdb-438631}", "movie-trailer.mp4")})
verifier("url seulement si le fichier existe", recap.ba_url(438631) == "/w/recap/ba/438631.mp4" and recap.ba_url(5) is None and recap.ba_url("x") is None)


class H:
    def __init__(self, rng=None, cmd="GET"):
        self.headers = {"Range": rng} if rng else {}
        self.command, self.wfile, self.code, self.ent = cmd, io.BytesIO(), None, {}
    def send_response(self, c): self.code = c
    def send_header(self, k, v): self.ent[k] = v
    def end_headers(self): pass
    def envoyer(self, c, corps): self.code = c


f = recap.index_ba()[438631]
h = H(); recap.servir(h, f)
verifier("200 entier", h.code == 200 and h.wfile.getvalue() == CONTENU and h.ent["Accept-Ranges"] == "bytes")
h = H("bytes=10-19"); recap.servir(h, f)
verifier("206 plage", h.code == 206 and h.wfile.getvalue() == CONTENU[10:20] and h.ent["Content-Range"] == "bytes 10-19/%d" % len(CONTENU))
h = H("bytes=-16"); recap.servir(h, f)
verifier("206 suffixe", h.code == 206 and h.wfile.getvalue() == CONTENU[-16:])
h = H("bytes=999999-"); recap.servir(h, f)
verifier("416 hors fichier", h.code == 416)
h = H("bytes=0-", "HEAD"); recap.servir(h, f)
verifier("HEAD sans corps", h.code == 206 and h.wfile.getvalue() == b"")
verifier("spectateur : rien sans heures", recap.profil_spectateur({"heures": 0}) is None)
p = recap.profil_spectateur({"heures": 26, "n_films": 0, "n_episodes": 55, "parts": {"k4": 55}, "genres": [{"nom": "Drame"}]})
verifier("spectateur : séries", p["titre"] == "Marathonien des séries" and "4K" in p["texte"] and "drame" in p["texte"])
verifier("spectateur : films", recap.profil_spectateur({"heures": 9, "n_films": 4, "n_episodes": 2})["titre"] == "Cinéphile du salon")
print("récap : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
