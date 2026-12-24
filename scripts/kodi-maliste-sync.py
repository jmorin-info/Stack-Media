#!/usr/bin/env python3
"""« Ma liste » : les favoris Kodi deviennent des demandes Radarr / Sonarr (téléchargement à la sortie).

Usage sur la TV : appui long sur n'importe quelle affiche (bibliothèque ou TMDb) > « Ajouter aux favoris ».
La rangée « Ma liste » de l'accueil affiche les favoris. Ce script (minuteur toutes les 30 min) lit les favoris
de Kodi (JSON-RPC Favourites.GetFavourites, lecture seule) et, pour chaque titre TMDb (plugin TMDb Helper)
qui n'est pas encore dans Radarr / Sonarr, l'ajoute SURVEILLÉ :
  - film : profil « 2160p Remux VO », racine /data/library/movies, disponibilité minimale « released » :
    Radarr le cherche et le télécharge dès qu'il est sorti (cinéma : à la sortie des premières versions) ;
  - série : profil « WEB-DL 2160p VO », racine /data/library/tv, toutes saisons surveillées.
Les titres déjà dans la bibliothèque Kodi / dans Radarr / Sonarr sont ignorés. Aucun écrit sur la box.
État : /srv/media-stack/config/maliste-etat.json (titres déjà traités, pour ne pas redemander après une suppression).

  kodi-maliste-sync.py --simuler | --appliquer
"""
import argparse, base64, json, os, re, sys, time, urllib.parse as up, urllib.request, urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

PILE = "/srv/media-stack"
ETAT = PILE + "/config/maliste-etat.json"
HOTES = []


def env(fichier, cle):
    for l in open(f"{PILE}/secrets/{fichier}"):
        if l.startswith(cle + "="):
            return l.split("=", 1)[1].strip()
    sys.exit("secret manquant : " + cle)


def env_facultatif(fichier, cle):
    """Lecture tolérante (clé absente = chaîne vide), pour les réglages facultatifs."""
    try:
        for l in open(f"{PILE}/secrets/{fichier}", encoding="utf-8"):
            if l.startswith(cle + "="):
                return l.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


# Adresse de la box : une seule source, COREELEC_HOST (media.env) ; secours facultatif COREELEC_HOST_SECOURS, vide par défaut
# (les identifiants web de Kodi partent en Basic Auth : jamais vers une adresse qui n'est pas configurée).
for h in (env("media.env", "COREELEC_HOST"), env_facultatif("media.env", "COREELEC_HOST_SECOURS")):
    if h and h not in HOTES:
        HOTES.append(h)
AUTH = "Basic " + base64.b64encode((env("apps.env", "KODI_WEB_USER") + ":" + env("apps.env", "KODI_WEB_PASSWORD")).encode()).decode()
HOTE_OK = None   # hôte qui a répondu au Ping (choisi une fois par exécution)


def _rpc(h, m, p, timeout):
    return lc.kodi_rpc(m, p, timeout=timeout, hote=h, brut=True)      # lib_commun (22/12/2026) : réponse entière (dict), liste noire, erreurs claires


def kodi(m, p=None):
    """Box éteinte : un Ping court (5 s par hôte) évite d'attendre le délai complet de chaque appel."""
    global HOTE_OK
    if HOTE_OK is None:
        for h in HOTES:
            try:
                if _rpc(h, "JSONRPC.Ping", None, 5).get("result") == "pong":
                    HOTE_OK = h
                    break
            except (OSError, ValueError, lc.KodiErreur):
                continue
        else:
            return None
    try:
        return _rpc(HOTE_OK, m, p, 10)
    except (OSError, ValueError, lc.KodiErreur):
        return None


def arr(port, cle, methode, chemin, corps=None):
    r = urllib.request.Request(f"http://127.0.0.1:{port}/api/v3{chemin}", method=methode,
                               data=None if corps is None else json.dumps(corps).encode(),
                               headers={"X-Api-Key": cle, "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=60) as f:
        t = f.read().decode()
        return json.loads(t) if t else None


def profil(port, cle, nom):
    for p in arr(port, cle, "GET", "/qualityprofile"):
        if p["name"].strip().lower() == nom.lower():
            return p["id"]
    raise RuntimeError("profil introuvable : " + nom)


def favoris_tmdb():
    r = kodi("Favourites.GetFavourites", {"properties": ["path", "window", "windowparameter"]})
    if not r or "result" not in r:
        return None
    out = []
    for f in r["result"].get("favourites") or []:
        texte = " ".join(str(f.get(k, "")) for k in ("path", "windowparameter"))
        if "themoviedb.helper" not in texte:
            continue
        q = up.parse_qs(up.urlparse(re.search(r"plugin://[^\"'\s)]+", texte).group(0)).query) if re.search(r"plugin://[^\"'\s)]+", texte) else {}
        tid = (q.get("tmdb_id") or [""])[0]
        typ = (q.get("tmdb_type") or [""])[0]
        if tid.isdigit() and typ in ("movie", "tv"):
            out.append((typ, tid, f.get("title", "?")))
    return out


def main():
    ap = argparse.ArgumentParser(); g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--simuler", action="store_true"); g.add_argument("--appliquer", action="store_true")
    a = ap.parse_args()
    fav = favoris_tmdb()
    if fav is None:
        print("Kodi injoignable : rien à faire"); return 0
    etat = json.load(open(ETAT)) if os.path.exists(ETAT) else {}
    rk, sk = env("apps.env", "RADARR_API_KEY"), env("apps.env", "SONARR_API_KEY")
    print(f"{len(fav)} favori(s) TMDb")
    codes = 0
    for typ, tid, titre in fav:
        cle = f"{typ}:{tid}"
        if cle in etat:
            continue
        try:
            if typ == "movie":
                t = arr(7878, rk, "GET", f"/movie/lookup/tmdb?tmdbId={tid}")
                t = t[0] if isinstance(t, list) and t else t
                if not t:
                    raise RuntimeError("introuvable")
                if t.get("id"):
                    etat[cle] = {"titre": titre, "etat": "déjà dans Radarr", "date": time.strftime("%F")}; print("  déjà là :", titre); continue
                print("  film à demander :", t.get("title"), t.get("year"), "sortie", t.get("digitalRelease") or t.get("inCinemas") or "?")
                if a.appliquer:
                    t.update({"qualityProfileId": profil(7878, rk, "2160p Remux VO"), "rootFolderPath": "/data/library/movies", "monitored": True,
                              "minimumAvailability": "released", "addOptions": {"searchForMovie": True, "monitor": "movieOnly"}})
                    arr(7878, rk, "POST", "/movie", t)
            else:
                t = arr(8989, sk, "GET", f"/series/lookup?term={up.quote('tmdb:' + tid)}")
                t = t[0] if t else None
                if not t:
                    raise RuntimeError("introuvable")
                if t.get("id"):
                    etat[cle] = {"titre": titre, "etat": "déjà dans Sonarr", "date": time.strftime("%F")}; print("  déjà là :", titre); continue
                print("  série à demander :", t.get("title"), t.get("year"))
                if a.appliquer:
                    t.update({"qualityProfileId": profil(8989, sk, "WEB-DL 2160p VO"), "rootFolderPath": "/data/library/tv", "monitored": True, "seasonFolder": True,
                              "addOptions": {"monitor": "all", "searchForMissingEpisodes": True, "searchForCutoffUnmetEpisodes": False}})
                    arr(8989, sk, "POST", "/series", t)
            if a.appliquer:
                etat[cle] = {"titre": titre, "etat": "demandé", "date": time.strftime("%F")}
        except Exception as e:
            codes = 1; print(f"  ÉCHEC {titre} ({cle}) : {e}")
    if a.appliquer:
        os.makedirs(os.path.dirname(ETAT), exist_ok=True)
        json.dump(etat, open(ETAT, "w"), ensure_ascii=False, indent=1)
    return codes


if __name__ == "__main__":
    sys.exit(main())
