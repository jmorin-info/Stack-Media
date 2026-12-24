#!/usr/bin/env python3
"""Répare dans la bibliothèque Kodi les illustrations dont l'adresse http(s) contient un espace non encodé.

Kodi refuse ces adresses (« URL using bad/illegal format »), retente à chaque affichage et remplit kodi.log, alors que l'image
existe une fois l'adresse encodée (cas des « seasonthumb » de fanart.tv : « Greys Anatomy (10).jpg »). Le script encode
l'adresse, vérifie que l'image répond (HEAD 200, type image), puis la réécrit par VideoLibrary.Set*Details. Rien n'est supprimé.

  kodi-art-reparer.py --simuler | --appliquer
Garde-fous : KODI-VERROU respecté et pris pendant l'écriture, aucune écriture pendant une lecture, Kodi injoignable = report
sans erreur, image introuvable une fois encodée = adresse laissée telle quelle et signalée. Les valeurs d'origine sont
journalisées dans /srv/media-stack/sauvegardes/kodi-art-reparer/ avant écriture."""
import base64, json, os, sys, time, urllib.parse, urllib.request

PILE = "/srv/media-stack"; VERROU = PILE + "/KODI-VERROU"; JOURNAL = PILE + "/sauvegardes/kodi-art-reparer"


def env(f, k):
    for l in open(f"{PILE}/secrets/{f}"):
        if l.startswith(k + "="):
            return l.split("=", 1)[1].strip().strip("\"'")
    sys.exit("secret manquant : " + k)


import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); import lib_commun as lc
def rpc(methode, params=None, delai=120):
    return lc.kodi_rpc(methode, params, timeout=delai)      # lib_commun.kodi_rpc (22/12/2026) : repli CPL, liste noire, erreurs claires


def brute(v):
    return urllib.parse.unquote(v[len("image://"):].rstrip("/")) if v.startswith("image://") else v


def encodee(u):
    p = urllib.parse.urlsplit(u)
    return urllib.parse.urlunsplit((p.scheme, p.netloc, urllib.parse.quote(p.path, safe="/()"), urllib.parse.quote(p.query, safe="=&"), ""))


def repond(u, cache={}):
    if u not in cache:
        try:
            r = urllib.request.urlopen(urllib.request.Request(u, method="HEAD", headers={"User-Agent": "Mozilla/5.0"}), timeout=20)
            cache[u] = r.status == 200 and (r.headers.get("Content-Type") or "").startswith("image/")
        except Exception:
            cache[u] = False
    return cache[u]


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("--simuler", "--appliquer"):
        print("usage : kodi-art-reparer.py --simuler | --appliquer", file=sys.stderr); return 2
    appliquer = sys.argv[1] == "--appliquer"
    if appliquer and os.path.exists(VERROU):
        print("KODI-VERROU présent : reporté"); return 0
    try:
        rpc("JSONRPC.Ping", delai=8)
    except Exception as e:
        print(f"Kodi injoignable ({type(e).__name__}) : reporté"); return 0
    cibles = []   # (méthode, clé d'identifiant, identifiant, libellé, type d'art, valeur d'origine)
    for m in rpc("VideoLibrary.GetMovies", {"properties": ["title", "art"]}, 180).get("movies", []):
        cibles += [("VideoLibrary.SetMovieDetails", "movieid", m["movieid"], m["title"], k, v) for k, v in m["art"].items() if not k.startswith("set.")]
    for t in rpc("VideoLibrary.GetTVShows", {"properties": ["title", "art"]}).get("tvshows", []):
        cibles += [("VideoLibrary.SetTVShowDetails", "tvshowid", t["tvshowid"], t["title"], k, v) for k, v in t["art"].items()]
        for s in rpc("VideoLibrary.GetSeasons", {"tvshowid": t["tvshowid"], "properties": ["season", "art"]}, 60).get("seasons", []):
            cibles += [("VideoLibrary.SetSeasonDetails", "seasonid", s["seasonid"], "%s S%02d" % (t["title"], s["season"]), k, v)
                       for k, v in s["art"].items() if not k.startswith("tvshow.")]
    a_faire, introuvables = [], []
    for meth, cle, ident, lib, k, v in cibles:
        u = brute(v)
        if not u.startswith(("http://", "https://")) or " " not in u:
            continue
        e = encodee(u)
        (a_faire if repond(e) else introuvables).append((meth, cle, ident, lib, k, v, e))
    print(f"{len(cibles)} illustrations examinées ; {len(a_faire)} à réparer ; {len(introuvables)} dont l'image reste introuvable")
    for x in introuvables:
        print(f"  introuvable, laissée : {x[3]} [{x[4]}] {brute(x[5])}")
    for x in a_faire:
        print(f"  {'RÉPARÉE' if appliquer else 'à réparer'} : {x[3]} [{x[4]}] … {x[6].rsplit('/', 1)[1]}")
    if not appliquer or not a_faire:
        return 0
    if rpc("Player.GetActivePlayers"):
        print("lecture en cours : rien n'est écrit, à relancer plus tard"); return 0
    os.makedirs(JOURNAL, exist_ok=True)
    json.dump([{"methode": x[0], x[1]: x[2], "libelle": x[3], "art": x[4], "avant": x[5], "apres": x[6]} for x in a_faire],
              open(f"{JOURNAL}/{time.strftime('%Y%m%d-%H%M%S')}.json", "w"), ensure_ascii=False, indent=1)
    open(VERROU, "w").write("kodi-art-reparer %s\n" % time.strftime("%F %T"))
    try:
        for meth, cle, ident, lib, k, v, e in a_faire:
            rpc(meth, {cle: ident, "art": {k: e}}, 30)
    finally:
        try:
            os.unlink(VERROU)
        except OSError:
            pass
    print(f"terminé : {len(a_faire)} adresse(s) réparée(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
