#!/usr/bin/env python3
"""trailers-echecs-test.py (environnement-20261225) : échecs retenus et correspondance de 7 jours de media-trailers (config/trailers/app/serveur.py),
hors ligne : yt-dlp et Radarr/Sonarr remplacés, dossiers temporaires. Aucun appel réseau, aucun conteneur touché."""
import importlib.util, json, os, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
N, ECHECS = [0], []


def verifier(nom, ok):
    N[0] += 1
    print(("ok    " if ok else "ÉCHEC ") + nom)
    if not ok:
        ECHECS.append(nom)


with tempfile.TemporaryDirectory() as t:
    os.environ.update(DATA_DIR=t + "/data", CACHE_DIR=t + "/cache", TRAILERS_TOKEN="x", TRAILERS_SIGNKEY="y", NTFY_TOKEN="")
    os.makedirs(t + "/data"); os.makedirs(t + "/cache")
    sp = importlib.util.spec_from_file_location("trailers_srv", os.path.join(os.path.dirname(ICI), "..", "config", "trailers", "app", "serveur.py"))
    S = importlib.util.module_from_spec(sp); sp.loader.exec_module(S)
    S.log = lambda m: None
    appels = []
    sortie = {"err": "ERROR: unable to download video data: HTTP Error 403: Forbidden"}

    def faux_ytdlp(args, timeout=90):
        appels.append(args[-1])
        return 1, "", sortie["err"]
    S.ytdlp = faux_ytdlp

    verifier("réglages : fichiers 30 h, 3 Go, correspondance 7 jours", S.TTL == 30 * 3600 and S.CACHE_MAX == 3000 * 1024 * 1024 and S.MAP_TTL == 7 * 86400)
    # 1. échec passager : six clients essayés une fois, puis retenu 30 min (aucun nouvel appel)
    try:
        S.telecharger("AAAAAAAAAAA")
    except RuntimeError:
        pass
    n1 = len(appels)
    verifier("échec passager : les six clients essayés", n1 == len(S.CLIENTS))
    e = json.load(open(S.ECHECS_F))["vid:AAAAAAAAAAA"]
    verifier("échec passager : retenu 30 min", abs(e["jusqua"] - e["t"] - S.ECHEC_COURT) < 2)
    t0 = time.time()
    try:
        S.telecharger("AAAAAAAAAAA"); r = None
    except RuntimeError as x:
        r = str(x)
    verifier("échec retenu : réponse immédiate, aucun appel à yt-dlp", len(appels) == n1 and r.startswith("échec retenu") and time.time() - t0 < 0.5)
    # 2. second échec dans les 24 h (après la fin des 30 min) : 24 h
    d = json.load(open(S.ECHECS_F)); d["vid:AAAAAAAAAAA"]["jusqua"] = time.time() - 1; json.dump(d, open(S.ECHECS_F, "w"))
    try:
        S.telecharger("AAAAAAAAAAA")
    except RuntimeError:
        pass
    e = json.load(open(S.ECHECS_F))["vid:AAAAAAAAAAA"]
    verifier("second échec de suite : retenu 24 h", abs(e["jusqua"] - e["t"] - S.ECHEC_LONG) < 2 and e["fois"] == 2)
    # 3. cause définitive : 24 h dès le premier échec, un seul client essayé
    sortie["err"] = "ERROR: [youtube] BBBBBBBBBBB: Private video. Sign in if you've been granted access"
    n0 = len(appels)
    try:
        S.telecharger("BBBBBBBBBBB")
    except RuntimeError:
        pass
    e = json.load(open(S.ECHECS_F))["vid:BBBBBBBBBBB"]
    verifier("vidéo privée : un seul client, retenu 24 h", len(appels) - n0 == 1 and abs(e["jusqua"] - e["t"] - S.ECHEC_LONG) < 2)
    # 4. titre : clé titre retenue, oubliée après un succès
    S.retenir_echec("titre:movie.42", "HTTP Error 403")
    verifier("titre retenu", S.echec_retenu("titre:movie.42") is not None)
    S.oublier_echec("titre:movie.42")
    verifier("titre oublié après un succès", S.echec_retenu("titre:movie.42") is None)
    # 5. correspondance titre -> vidéo : encore servie à 3 jours, plus à 8 jours
    json.dump({"movie.7": {"yt": "CCCCCCCCCCC", "t": time.time() - 3 * 86400}, "movie.8": {"yt": "DDDDDDDDDDD", "t": time.time() - 8 * 86400}}, open(S.MAP_F, "w"))
    S.metadonnees = lambda tmdb, typ: None
    verifier("correspondance de 3 jours gardée", S.trouver_video("7", "movie", "", "") == "CCCCCCCCCCC")
    verifier("correspondance de 8 jours oubliée", not S.trouver_video("8", "movie", "", ""))
    # 6. purge : un fichier de 10 h reste (avant : 6 h)
    f = os.path.join(t, "cache", "EEEEEEEEEEE.mp4"); open(f, "wb").write(b"x"); os.utime(f, (time.time() - 10 * 3600,) * 2)
    S.purger()
    verifier("fichier de 10 h gardé (préparé le matin, lu le soir)", os.path.exists(f))

print("=> %d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
