#!/usr/bin/env python3
"""trailers-preparer.py (environnement-20261225, audit E9) : prépare au petit matin la bande-annonce des premiers titres de l'accueil de la
page « Mes demandes » (profils parent et enfants), pour qu'elle parte tout de suite dans la journée au lieu de 2 à 15 s.

Passe par la page elle-même, comme un clic : GET /w/vitrine puis GET /w/bande-annonce pour chaque titre retenu (même choix de vidéo que
l'utilisateur, même règle « enfants »). media-trailers garde le fichier 30 h et la correspondance titre -> vidéo 7 jours. Un titre dont la
bande-annonce est déjà prête répond tout de suite (rien n'est retéléchargé) ; un échec retenu par media-trailers répond tout de suite aussi.
Aucune recherche d'indexeur, rien vers la box ; seulement la page (127.0.0.1:8480) et, par elle, media-trailers et YouTube.

  --simuler   lit l'accueil des deux profils, affiche les titres qui seraient préparés ; n'appelle pas /w/bande-annonce
  --appliquer prépare (un titre à la fois, 25 min au plus) ; état dans /var/lib/media-trailers-preparer/etat.json
  --retour    rien à défaire dans les données (le cache de media-trailers se purge seul) : désactive la minuterie
Variables : TP_BASE (adresse de la page), TP_MAX (titres au plus, 40), TP_DUREE_S (1500), TP_ETAT (dossier d'état).
"""
import base64, json, os, subprocess, sys, time, urllib.parse, urllib.request

BASE = os.environ.get("TP_BASE", "http://127.0.0.1:8480")
MAXI = int(os.environ.get("TP_MAX", "40"))
DUREE = int(os.environ.get("TP_DUREE_S", "1500"))
ETAT = os.environ.get("TP_ETAT", "/var/lib/media-trailers-preparer")
# premiers titres de chaque rangée (ceux qu'on voit sans faire défiler), par profil
PART = {"parent": (("pour_toi", 10), ("bientot", 8), ("dispo", 6)), "enfants": (("pour_toi", 6), ("dispo", 4), ("bientot", 2))}


def auth():
    env = {}
    for l in open("/srv/media-stack/secrets/demandes.env", encoding="utf-8"):
        if "=" in l and not l.startswith("#"):
            k, v = l.rstrip("\n").split("=", 1)
            env[k] = v.strip().strip('"')
    return "Basic " + base64.b64encode(("%s:%s" % (env.get("MEDIA_WEB_USER", ""), env.get("MEDIA_WEB_PASSWORD", ""))).encode()).decode()


def get(chemin, delai=180):
    r = urllib.request.Request(BASE + chemin, headers={"Authorization": auth()})
    with urllib.request.urlopen(r, timeout=delai) as h:
        return json.loads(h.read() or b"null")


def titres():
    vus, out = set(), []
    for profil, parts in PART.items():
        v = get("/w/vitrine?profil=" + profil, 120) or {}
        for sec, n in parts:
            for c in (v.get(sec) or [])[:n]:
                k = (c.get("type"), c.get("tmdb"))
                if k[0] in ("movie", "tv") and str(k[1] or "").isdigit() and k not in vus:
                    vus.add(k)
                    out.append({"type": k[0], "tmdb": int(k[1]), "profil": profil, "rangee": sec, "titre": (c.get("titre") or "")[:60]})
    return out[:MAXI]


def ecrire(d):
    os.makedirs(ETAT, exist_ok=True)
    tmp = ETAT + "/etat.json.tmp"
    json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, ETAT + "/etat.json")


def appliquer():
    t0 = time.time()
    liste = titres()
    res = {"pretes": 0, "deja": 0, "echecs": 0, "non_faits": 0}
    temps = []
    for x in liste:
        if time.time() - t0 > DUREE:
            res["non_faits"] += 1
            continue
        t = time.time()
        try:
            r = get("/w/bande-annonce?" + urllib.parse.urlencode({"type": x["type"], "tmdb": x["tmdb"], "profil": x["profil"]}), 200) or {}
            ok = bool(r.get("ok"))
        except Exception as e:
            ok, r = False, {"message": type(e).__name__}
        d = time.time() - t
        temps.append(d)
        res["deja" if ok and d < 1.0 else ("pretes" if ok else "echecs")] += 1
        print("%-5s %-7s %-8s %5.1f s %s%s" % ("ok" if ok else "échec", x["type"], x["tmdb"], d, x["titre"], "" if ok else " : " + str(r.get("message", ""))[:60]), flush=True)
    ecrire(dict(quand=int(time.time()), duree_s=round(time.time() - t0), titres=len(liste), **res))
    print("=> %d titres : %d préparées, %d déjà prêtes, %d échecs, %d non faits (temps maximal) en %d s"
          % (len(liste), res["pretes"], res["deja"], res["echecs"], res["non_faits"], time.time() - t0))
    return 0


def simuler():
    liste = titres()
    for x in liste:
        print("%-7s %-8s %-8s %-8s %s" % (x["type"], x["tmdb"], x["profil"], x["rangee"], x["titre"]))
    print("=> %d titres seraient préparés (au plus %d, %d min au plus) ; simulation : aucune bande-annonce demandée" % (len(liste), MAXI, DUREE // 60))
    return 0


def retour():
    subprocess.run(["systemctl", "disable", "--now", "media-trailers-preparer.timer"], capture_output=True, timeout=30)
    print("minuterie media-trailers-preparer désactivée ; le cache de media-trailers se purge seul (30 h)")
    return 0


if __name__ == "__main__":
    m = sys.argv[1] if len(sys.argv) > 1 else ""
    if m not in ("--simuler", "--appliquer", "--retour"):
        print("usage : trailers-preparer.py --simuler | --appliquer | --retour", file=sys.stderr)
        sys.exit(2)
    sys.exit({"--simuler": simuler, "--appliquer": appliquer, "--retour": retour}[m]())
