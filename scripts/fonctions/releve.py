#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""releve.py : relevé LOCAL de Radarr et Sonarr pour les fonctions de la page (chantier fonctions-20261225).

Lit, sur la station seulement (127.0.0.1), sans rien écrire chez eux :
  Radarr : /movie (titres, dates salle / numérique / physique, fichier présent, suivi), /collection (volets de chaque saga) ;
  Sonarr : /series (titres, réseau, statut, durée, classification), /calendar de J-30 à J+120 (épisodes suivis ou non),
           /episode?seriesId= pour les seules séries qui ont un épisode à venir (fin de saison), 40 au plus ;
  Radarr et Sonarr : /history/since (imports et suppressions de fichiers seulement, 35 jours, relus en incrémental) pour « Nouveau chez toi ».
Aucune recherche, aucun indexeur, aucune requête vers Internet. Clés lues dans secrets/apps.env, jamais affichées.
Écrit /var/lib/media-fonctions/releve.json (champs réduits). Si un service ne répond pas, sa partie précédente est gardée (avec sa date).

usage : releve.py --simuler | --appliquer | --retour
"""
import datetime, json, os, re, sqlite3, sys, time, urllib.parse, urllib.request

sys.dont_write_bytecode = True
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
sys.path.insert(0, os.path.dirname(ICI))
import fonctions_commun as F  # noqa: E402

RADARR, SONARR = "http://127.0.0.1:7878/api/v3/", "http://127.0.0.1:8989/api/v3/"
AVANT, APRES = 30, 120
EPISODES_MAX = 40
ROLES_MAX = int(os.environ.get("FONCTIONS_ROLES_MAX", "400"))   # rôles de la distribution : fiches lues au plus par passage (gardées ensuite)
ROLES = os.path.join(F.ETAT, "roles.json")


def cle(nom):
    import lib_commun as lc
    return lc.env(nom, fichiers=("apps.env",))


def api(base, cle_nom, chemin, delai=60):
    r = urllib.request.Request(base + chemin, headers={"X-Api-Key": cle(cle_nom), "Accept": "application/json"})
    with urllib.request.urlopen(r, timeout=delai) as f:
        return json.load(f)


def img(images, typ="poster"):
    for i in images or []:
        if i.get("coverType") == typ and i.get("remoteUrl"):
            return F.affiche(i["remoteUrl"], "w342")
    return None


def minutes(t):
    """« 1:53:41 » -> 114 ; None si la durée n'est pas mesurée ou trop courte pour un film (même règle que la fiche de la page : plus de 20 min)."""
    m = re.match(r"(\d+):(\d+):(\d+)", str(t or ""))
    n = int(m.group(1)) * 60 + int(m.group(2)) if m else 0
    return n + (int(m.group(3)) >= 30) if n > 20 else None


def acteurs_series():
    """{id Sonarr: [[nom, rôle]]} (10 au plus) : distribution que Sonarr garde mais que son API ne donne pas ; base lue seule, {} si illisible."""
    out = {}
    try:
        c = F.sqlite_ro(os.path.join(F.RACINE, "config/sonarr/sonarr.db"))
        for i, a in c.execute("select Id, Actors from Series"):
            try:
                L = [[x["name"], x.get("character") or None] for x in json.loads(a or "[]") if isinstance(x, dict) and x.get("name")][:10]
            except ValueError:
                L = []
            if L:
                out[i] = L
        c.close()
    except sqlite3.Error:
        pass
    return out


def radarr():
    films = []
    for m in api(RADARR, "RADARR_API_KEY", "movie"):
        films.append({"id": m.get("id"), "tmdb": m.get("tmdbId"), "titre": m.get("title"), "titre_orig": m.get("originalTitle"), "annee": m.get("year"),
                      "statut": m.get("status"), "suivi": m.get("monitored"), "fichier": bool(m.get("hasFile")),
                      "salle": (m.get("inCinemas") or "")[:10] or None, "numerique": (m.get("digitalRelease") or "")[:10] or None,
                      "physique": (m.get("physicalRelease") or "")[:10] or None, "duree": m.get("runtime"), "genres": m.get("genres") or [],
                      "cert": m.get("certification"), "langue": (m.get("originalLanguage") or {}).get("name"), "affiche": img(m.get("images")),
                      "ajoute": (m.get("added") or "")[:10], "collection": (m.get("collection") or {}).get("tmdbId"),
                      # chantiers-fond-20261225 : définition MESURÉE par Radarr (lecture du fichier), même quand sa « qualité » est Unknown
                      "res": ((m.get("movieFile") or {}).get("mediaInfo") or {}).get("resolution") or None,
                      # fiches-completes-20261228 : durée MESURÉE du fichier (la même que la fiche de la page)
                      "duree_fichier": minutes(((m.get("movieFile") or {}).get("mediaInfo") or {}).get("runTime"))})
    cols = []
    for c in api(RADARR, "RADARR_API_KEY", "collection"):
        cols.append({"tmdb": c.get("tmdbId"), "titre": c.get("title"),
                     "films": [{"tmdb": x.get("tmdbId"), "titre": x.get("title"), "tri": x.get("sortTitle"), "annee": x.get("year"),
                                "statut": x.get("status"), "duree": x.get("runtime"), "genres": x.get("genres") or [],
                                "exclu": bool(x.get("isExcluded")), "affiche": img(x.get("images"))} for x in c.get("movies") or []]})
    return {"films": films, "collections": cols}


def sonarr():
    a, acteurs = F.aujourdhui(), acteurs_series()
    series = []
    for s in api(SONARR, "SONARR_API_KEY", "series"):
        series.append({"id": s["id"], "tmdb": s.get("tmdbId"), "tvdb": s.get("tvdbId"), "titre": s.get("title"), "annee": s.get("year"),
                       "reseau": s.get("network"), "statut": s.get("status"), "suivi": s.get("monitored"), "duree": s.get("runtime"),
                       "cert": s.get("certification"), "genres": s.get("genres") or [], "langue": (s.get("originalLanguage") or {}).get("name"),
                       "affiche": img(s.get("images")), "episodes_fichiers": (s.get("statistics") or {}).get("episodeFileCount"),
                       "ajoute": (s.get("added") or "")[:10], "type": s.get("seriesType"),
                       "acteurs": acteurs.get(s["id"]) or []})      # type : « anime » range la série parmi les animés
    q = urllib.parse.urlencode({"start": (a - datetime.timedelta(days=AVANT)).isoformat(), "end": (a + datetime.timedelta(days=APRES)).isoformat(),
                                "unmonitored": "true", "includeSeries": "false"})
    cal = [{"serie": e.get("seriesId"), "s": e.get("seasonNumber"), "e": e.get("episodeNumber"), "titre": e.get("title"),
            "utc": e.get("airDateUtc"), "date": e.get("airDate"), "fichier": bool(e.get("hasFile")), "suivi": e.get("monitored"),
            "fin": e.get("finaleType")} for e in api(SONARR, "SONARR_API_KEY", "calendar?" + q)]
    a_venir = sorted({e["serie"] for e in cal if (e["date"] or "") >= a.isoformat()})[:EPISODES_MAX]
    saisons = {}
    for sid in a_venir:
        try:
            eps = api(SONARR, "SONARR_API_KEY", "episode?seriesId=%d" % sid)
        except Exception:
            continue
        par = {}
        for e in eps:
            if e.get("seasonNumber"):
                x = par.setdefault(str(e["seasonNumber"]), {"n": 0, "derniere": None, "fin": None, "dernier_e": 0})
                x["n"] += 1
                if (e.get("episodeNumber") or 0) >= x["dernier_e"]:
                    x["dernier_e"], x["derniere"] = e.get("episodeNumber") or 0, e.get("airDate")
                if e.get("finaleType") in ("season", "series"):
                    x["fin"] = e.get("airDate")
        saisons[str(sid)] = par
    return {"series": series, "calendrier": cal, "saisons": saisons}


HIST_JOURS = 35                    # historique gardé (pour « Nouveau chez toi » sur 30 jours)
HIST_TYPES = {"radarr": ((3, "import"), (6, "suppr")), "sonarr": ((3, "import"), (5, "suppr"))}
CF_UTILES = ("DV", "HDR", "Remux", "VF", "French", "Original")


def _hist_ligne(x, genre):
    """Ligne réduite d'un événement d'historique : aucun chemin, seulement le nom du fichier (ou de la version)."""
    ep = x.get("episode") or {}
    d = x.get("data") or {}
    nom = os.path.basename(str(x.get("sourceTitle") or "").replace("\\", "/"))
    try:
        t = int(datetime.datetime.fromisoformat(str(x.get("date")).replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None
    return {"h": x.get("id"), "t": t, "item": x.get("movieId") if genre == "radarr" else x.get("episodeId"), "serie": x.get("seriesId"),
            "s": ep.get("seasonNumber"), "e": ep.get("episodeNumber"), "nom": nom[:200],
            "qualite": ((x.get("quality") or {}).get("quality") or {}).get("name"), "res": ((x.get("quality") or {}).get("quality") or {}).get("resolution"),
            "langues": [l.get("name") for l in x.get("languages") or [] if l.get("name")],
            "cf": [c.get("name") for c in x.get("customFormats") or [] if any(k in (c.get("name") or "") for k in CF_UTILES)][:8],
            "client": bool(d.get("downloadClient") or d.get("downloadClientName")), "raison": d.get("reason")}


def historique(prec):
    """Imports et suppressions de fichiers des HIST_JOURS derniers jours (Radarr /history/since, Sonarr /history/since avec l'épisode),
    relus en incrémental depuis la veille du dernier passage ; sert à « Nouveau chez toi » (vraies arrivées et montées de qualité)."""
    prec = prec or {}
    out = {"quand": int(F.maintenant())}
    for genre, base, cle_nom in (("radarr", RADARR, "RADARR_API_KEY"), ("sonarr", SONARR, "SONARR_API_KEY")):
        vieux = {(x["ev"], x["h"]): x for x in prec.get(genre) or [] if isinstance(x, dict) and x.get("h") is not None}
        dernier = prec.get("quand") or 0
        depuis = max(F.maintenant() - HIST_JOURS * 86400, (dernier - 3600) if dernier else 0)     # recouvrement d'une heure
        depuis = datetime.datetime.fromtimestamp(depuis, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for code, ev in HIST_TYPES[genre]:
            q = "history/since?date=%s&eventType=%d%s" % (depuis, code, "&includeEpisode=true" if genre == "sonarr" else "")
            for x in api(base, cle_nom, q):
                l = _hist_ligne(x, genre)
                if l:
                    l["ev"] = ev
                    vieux[(ev, l["h"])] = l
        borne = F.maintenant() - HIST_JOURS * 86400
        out[genre] = sorted((x for x in vieux.values() if x["t"] >= borne), key=lambda x: (x["t"], x["h"]))
    return out


def roles(films, simuler):
    """Rôles de la distribution (Radarr /credit, local) des films possédés, gardés dans roles.json ; ROLES_MAX nouvelles fiches par passage ;
    une distribution vide est relue à chaque passage (fiches-completes-20261228 : avant, un vide restait pour toujours)."""
    cache = F.lire_json(ROLES, {}) or {}
    n = 0
    for f in films:
        if not f.get("fichier") or not f.get("id") or cache.get(str(f["tmdb"])) or n >= ROLES_MAX:
            continue
        try:
            cr = api(RADARR, "RADARR_API_KEY", "credit?movieId=%d" % f["id"], delai=20)
        except Exception:
            break
        n += 1
        cast = sorted([c for c in cr if c.get("type") == "cast"], key=lambda c: c.get("order", 999))[:10]
        cache[str(f["tmdb"])] = [[c.get("personName"), c.get("character") or None] for c in cast]
    if not simuler and n:
        tmp = ROLES + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(cache, fh, ensure_ascii=False)
        os.replace(tmp, ROLES)
    return n, len(cache)


def relais_classifications(out):
    """Relais v102 (lot foyer) : la page ne voit pas /var/lib/media-fonctions, seulement /data. Écrit SORTIE/classifications-series.json.
    Isolé : un échec est dit sur stderr et ne change ni le code de sortie ni la suite de l'unité. -> True si écrit."""
    try:
        s = out.get("sonarr") or {}
        if not s.get("series") or out.get("sonarr_erreur"):
            return False
        n = F.ecrire_json(os.path.join(F.SORTIE, "classifications-series.json"), {"maj": out.get("sonarr_quand"),
            "series": [{"tmdb": x.get("tmdb"), "cert": x.get("cert")} for x in s["series"]]})
        print("écrit : classifications-series.json", n, "octets")
        return True
    except Exception as e:
        print("relais des classifications : échec (%s), relevé non touché" % type(e).__name__, file=sys.stderr)
        return False


def main(a):
    mode = a[0] if a else ""
    if mode not in ("--simuler", "--appliquer", "--retour"):
        print("usage : releve.py --simuler | --appliquer | --retour", file=sys.stderr)
        return 2
    if mode == "--retour":
        if os.path.exists(F.RELEVE):
            os.replace(F.RELEVE, F.RELEVE + ".retour")
            print("relevé mis de côté :", F.RELEVE + ".retour")
        return 0
    out = dict(F.lire_json(F.RELEVE, {}) or {})
    t0 = time.time()
    for nom, fn in (("radarr", radarr), ("sonarr", sonarr)):
        t = time.time()
        try:
            out[nom] = fn()
            out[nom + "_quand"] = int(F.maintenant())
            out[nom + "_erreur"] = None
            print("%s : lu en %.1f s" % (nom, time.time() - t))
        except Exception as e:
            out[nom + "_erreur"] = type(e).__name__
            print("%s : illisible (%s), relevé précédent gardé (%s)" % (nom, type(e).__name__, out.get(nom + "_quand")))
    if out.get("radarr") and not out.get("radarr_erreur"):
        t = time.time()
        n, tot = roles(out["radarr"]["films"], mode != "--appliquer")
        print("rôles : %d fiches lues (%d gardées), %.1f s" % (n, tot, time.time() - t))
    t = time.time()
    try:                                # fonctions-20261225 point 2 : historique des imports (le précédent est gardé si illisible)
        out["historique"] = historique(out.get("historique"))
        out["historique_erreur"] = None
        h = out["historique"]
        print("historique : %d événements films, %d épisodes, %.1f s" % (len(h["radarr"]), len(h["sonarr"]), time.time() - t))
    except Exception as e:
        out["historique_erreur"] = type(e).__name__
        print("historique : illisible (%s), précédent gardé" % type(e).__name__)
    out["duree_s"] = round(time.time() - t0, 2)
    r, s = out.get("radarr") or {}, out.get("sonarr") or {}
    print("films %d, sagas %d, séries %d, épisodes au calendrier %d, séries lues en entier %d, %.1f s" % (
        len(r.get("films") or []), len(r.get("collections") or []), len(s.get("series") or []), len(s.get("calendrier") or []),
        len(s.get("saisons") or {}), out["duree_s"]))
    if mode == "--appliquer":
        os.makedirs(F.ETAT, mode=0o750, exist_ok=True)
        tmp = F.RELEVE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False)
        os.replace(tmp, F.RELEVE)
        print("écrit :", F.RELEVE, os.path.getsize(F.RELEVE), "octets")
        relais_classifications(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
