#!/usr/bin/env python3
"""Ombi (Médiathèque) : filtre des demandes du compte « enfants » (18/12/2026, chantier portails). Idempotent, aucun secret affiché.
  --simuler   : liste les demandes « enfants » en attente et ce qui serait refusé (aucune écriture)
  --appliquer : refuse automatiquement (avec un motif en français) les demandes « enfants » hors animation / familial ;
                les autres restent EN ATTENTE : c'est parent qui approuve (Ombi > Demandes, notification ntfy « demande de enfants »)
  --retour    : arrête et désactive le minuteur media-ombi-enfants.timer (les refus déjà faits se rattrapent dans Ombi :
                Demandes > le titre > Approuver)
Règle (Ombi n'a ni filtre par compte ni classification d'âge exploitable : certification vide dans ses fiches) :
  accepté pour approbation si genre TMDb Animation (16), Familial (10751) ou Kids (10762), sans genre Horreur (27),
  sans mot-clé TMDb « adult animation » (161919), titre non « adult », titre absent de la liste d'exclusion manuelle
  config/demandes/data/enfants-exclusions.json (identifiants TMDb + morceaux de titre, partagée avec la page 8480 ; finitions 18/12/2026).
  Sinon : refus automatique.
Lancé toutes les 5 minutes par media-ombi-enfants.timer (lecture locale d'Ombi en 127.0.0.1, aucun indexeur sollicité)."""
import json, os, re, subprocess, sys, unicodedata, urllib.request, urllib.error
import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

PILE = "/srv/media-stack"
OMBI = "http://127.0.0.1:3579"
ENFANT = "enfants"
GENRES_OK = {16, 10751, 10762}
GENRES_NON = {27}
MOTS_CLES_NON = {161919}
EXCLUSIONS = PILE + "/config/demandes/data/enfants-exclusions.json"
MOTIF = "Réservé aux dessins animés et aux films familiaux (filtre automatique du compte Enfants). Demande à refaire avec parent si besoin."


def lire_env(chemin):
    return lc.lire_env(chemin)   # lib_commun (audit 22/12, migration progressive)


def http(chemin, methode="GET", corps=None, jeton=None):
    h = {"Content-Type": "application/json", "Accept": "application/json"}
    if jeton: h["Authorization"] = "Bearer " + jeton
    r = urllib.request.Request(OMBI + chemin, method=methode, data=None if corps is None else json.dumps(corps).encode(), headers=h)
    try:
        with urllib.request.urlopen(r, timeout=60) as f:
            t = f.read()
            return f.status, (json.loads(t) if t[:1] in (b"[", b"{") else None)
    except urllib.error.HTTPError as e:
        return e.code, None


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def exclusions():
    try:
        d = json.load(open(EXCLUSIONS, encoding="utf-8"))
    except (OSError, ValueError) as e:
        print("liste d'exclusion illisible (%s) : ignorée" % type(e).__name__, file=sys.stderr); return {}
    ids = lambda v: {int(k) for k in (v.keys() if isinstance(v, dict) else v or []) if str(k).isdigit()}
    return {"movie": ids(d.get("movie")), "tv": ids(d.get("tv")), "motifs": [norm(m) for m in d.get("motifs") or [] if isinstance(m, str) and norm(m)]}


def exclu(ex, genre, tmdb, *titres):
    try:
        if int(tmdb) in ex.get(genre, set()): return True
    except (TypeError, ValueError):
        pass
    return any(any(" %s " % m in " %s " % norm(t) for m in ex.get("motifs", [])) for t in titres if t)


def verdict(fiche, genre=None, tmdb=None, ex=None):
    """-> (accepté pour approbation ?, raison courte)"""
    if ex and exclu(ex, genre, tmdb, fiche.get("title"), fiche.get("originalTitle"), fiche.get("originalName"), fiche.get("name")):
        return False, "liste d'exclusion du profil Enfants"
    genres = {g.get("id") for g in fiche.get("genres") or []}
    mots = {k.get("id") for k in ((fiche.get("keywords") or {}).get("keywordsValue") or [])}
    if fiche.get("adult"): return False, "titre adulte"
    if genres & GENRES_NON: return False, "genre Horreur"
    if mots & MOTS_CLES_NON: return False, "animation pour adultes"
    if not genres & GENRES_OK: return False, "ni animation ni familial"
    return True, "animation / familial : en attente de parent"


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("--simuler", "--appliquer", "--retour"):
        print("usage : ombi-enfants.py --simuler|--appliquer|--retour", file=sys.stderr); return 2
    if sys.argv[1] == "--retour":
        subprocess.run(["systemctl", "disable", "--now", "media-ombi-enfants.timer"], check=False)
        print("minuteur media-ombi-enfants.timer arrêté et désactivé ; plus aucun refus automatique"); return 0
    simul = sys.argv[1] == "--simuler"
    env = lire_env(PILE + "/secrets/apps.env")
    st, r = http("/api/v1/token", "POST", {"username": env["MEDIA_WEB_USER"], "password": env["MEDIA_WEB_PASSWORD"], "rememberMe": False})
    if st != 200: print("connexion à Ombi impossible (HTTP %s)" % st, file=sys.stderr); return 1
    jt = r["access_token"]
    ex = exclusions()
    a_voir = []
    st, films = http("/api/v1/Request/movie", jeton=jt)
    for d in films or []:
        if ((d.get("requestedUser") or {}).get("userName") or "").lower() == ENFANT and not d.get("approved") and not d.get("denied") and not d.get("available"):
            a_voir.append(("movie", d["id"], d.get("theMovieDbId"), d.get("title")))
    st, series = http("/api/v1/Request/tv", jeton=jt)
    for p in series or []:
        for c in p.get("childRequests") or []:
            if ((c.get("requestedUser") or {}).get("userName") or "").lower() == ENFANT and not c.get("approved") and not c.get("denied") and not c.get("available"):
                a_voir.append(("tv", c["id"], p.get("externalProviderId"), p.get("title")))
    if not a_voir:
        print("aucune demande « %s » en attente" % ENFANT); return 0
    for genre, rid, tmdb, titre in a_voir:
        if exclu(ex, genre, tmdb, titre):
            ok, raison = False, "liste d'exclusion du profil Enfants"
        else:
            st, fiche = http("/api/v2/Search/%s/%s" % (genre, tmdb), jeton=jt)
            if st != 200 or not fiche:
                print("%s « %s » : fiche TMDb illisible (HTTP %s), laissée à parent" % (genre, titre, st)); continue
            ok, raison = verdict(fiche, genre, tmdb, ex)
        if ok:
            print("%s « %s » : %s" % (genre, titre, raison)); continue
        if simul:
            print("%s « %s » : serait REFUSÉ (%s)" % (genre, titre, raison)); continue
        corps = {"id": rid, "reason": MOTIF}
        if genre == "movie": corps["is4K"] = False
        st, rep = http("/api/v1/Request/%s/deny" % genre, "PUT", corps, jt)
        succes = st == 200 and (not isinstance(rep, dict) or not rep.get("isError"))
        print("%s « %s » : REFUSÉ automatiquement (%s)%s" % (genre, titre, raison, "" if succes else " : ÉCHEC HTTP %s %s" % (st, str(rep)[:120])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
