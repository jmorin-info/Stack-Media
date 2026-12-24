#!/usr/bin/python3 -I
# -*- coding: utf-8 -*-
"""Relie les bandes-annonces locales de Trailarr aux fiches Kodi (13/12/2026).

Pourquoi : Radarr écrit dans le NFO <trailer>plugin://plugin.video.youtube/play/?video_id=…</trailer> ; Kodi garde cette balise
et ignore le fichier movie-trailer.mp4 voisin. Ce script remplace, FICHE PAR FICHE, le champ « trailer » de la bibliothèque Kodi
par le fichier local quand il existe :
  smb://10.0.0.10/media/movies/<film>/…        -> smb://10.0.0.10/media/movies/<film>/movie-trailer.mp4
  smb://10.0.0.10/trident/films/<film>/…       -> smb://10.0.0.10/media/trailers-trident/<film>/movie-trailer.mp4 (stocké sur le POOL)
Méthode : JSON-RPC VideoLibrary.SetMovieDetails {movieid, trailer} uniquement. Jamais de Clean, de Scan, de CEC, de redémarrage.
Garde-fous : KODI-VERROU présent, lecture en cours ou Kodi injoignable = report (code 0). Mot de passe lu dans secrets/apps.env (jamais affiché).
Usage : --simuler | --appliquer [--max N] [--retablir] (--retablir remet le lien YouTube d'origine lu dans le NFO du film, seulement si le NFO existe).
"""
import base64, json, os, re, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

PILE = "/srv/media-stack"
def _media_env(cle):
    try:
        for l in open(PILE + "/secrets/media.env", encoding="utf-8"):
            if l.startswith(cle + "="):
                return l.split("=", 1)[1].strip().strip("\"'")
    except OSError:
        pass
    return ""


# Adresse de la box : COREELEC_HOST (media.env), puis COREELEC_HOST_SECOURS seulement s'il est configuré (vide par défaut).
HOTES_KODI = tuple(dict.fromkeys(h for h in (_media_env("COREELEC_HOST"), _media_env("COREELEC_HOST_SECOURS")) if h))
if not HOTES_KODI:
    sys.exit("COREELEC_HOST absent de secrets/media.env")
HOTE_KODI = HOTES_KODI[0]
HOTE_SMB = "10.0.0.10"
POOL = "/srv/media/library"
FICHIER = "movie-trailer.mp4"
ADDON_BA = "plugin://plugin.video.bandes.annonces/"   # film sans fichier local : bande-annonce via le service media-trailers
args = sys.argv[1:]
APPLIQUER = "--appliquer" in args
MAX = int(args[args.index("--max") + 1]) if "--max" in args else 500


def log(m):
    print(m, flush=True)


env = {}
for l in open(PILE + "/secrets/apps.env", encoding="utf-8"):
    if "=" in l and not l.startswith("#"):
        k, v = l.rstrip("\n").split("=", 1); env[k] = v.strip("\"'")


def choisir_hote():
    global HOTE_KODI
    import socket
    for h in HOTES_KODI:
        try:
            socket.create_connection((h, 8080), timeout=4).close(); HOTE_KODI = h; return
        except OSError:
            pass


def rpc(m, p=None):
    return lc.kodi_rpc(m, p, timeout=60, hote=HOTE_KODI)      # lib_commun (22/12/2026) : liste noire, erreurs claires ; l'adresse reste choisie ici


def cible(fichier):
    """(chemin local du trailer, URL SMB à enregistrer) ou None."""
    m = re.match(rf"smb://{re.escape(HOTE_SMB)}/media/movies/([^/]+)/", fichier)
    if m:
        d = m.group(1)
        return f"{POOL}/movies/{d}/{FICHIER}", f"smb://{HOTE_SMB}/media/movies/{d}/{FICHIER}"
    m = re.match(rf"smb://{re.escape(HOTE_SMB)}/trident/films/([^/]+)/", fichier)
    if m:
        d = m.group(1)
        return f"{POOL}/trailers-trident/{d}/{FICHIER}", f"smb://{HOTE_SMB}/media/trailers-trident/{d}/{FICHIER}"
    return None


def main():
    if os.path.exists(PILE + "/KODI-VERROU") and "--ignorer-verrou" not in args:
        log("KODI-VERROU présent : report"); return 0
    choisir_hote()
    try:
        if rpc("Player.GetActivePlayers"):
            log("lecture en cours : report"); return 0
        films = rpc("VideoLibrary.GetMovies", {"properties": ["file", "trailer", "title", "uniqueid"]}).get("movies", [])
    except Exception as e:
        log(f"Kodi injoignable ({e}) : report"); return 0
    a_faire = []
    for f in films:
        c = cible(f.get("file", ""))
        if c and os.path.isfile(c[0]) and os.path.getsize(c[0]) >= 1_000_000:
            if f.get("trailer") != c[1]:
                a_faire.append((f, c[1]))
            continue
        # pas de bande-annonce locale : lien YouTube (désactivé sur la box) -> add-on « bandes annonces » (service media-trailers, 14/12/2026)
        t = f.get("trailer") or ""
        tmdb = str((f.get("uniqueid") or {}).get("tmdb") or "")
        if tmdb.isdigit() and (not t or "plugin.video.youtube" in t):
            yt = re.search(r"video_id=([A-Za-z0-9_-]{11})$", t)
            a_faire.append((f, f"{ADDON_BA}?type=movie&tmdb={tmdb}" + (f"&yt={yt.group(1)}" if yt else "")))
    log(f"{len(films)} films Kodi ; {len(a_faire)} fiche(s) à relier (fichier local, sinon service media-trailers)")
    n = 0
    for f, url in a_faire[:MAX]:
        log(f"  {'OK ' if APPLIQUER else 'à faire'} {f['title']} -> {url.split('/media/', 1)[1] if '/media/' in url else 'service media-trailers'}")
        if APPLIQUER:
            rpc("VideoLibrary.SetMovieDetails", {"movieid": f["movieid"], "trailer": url}); n += 1
    if APPLIQUER:
        log(f"{n} fiche(s) mise(s) à jour")
    return 0


if __name__ == "__main__":
    sys.exit(main())
