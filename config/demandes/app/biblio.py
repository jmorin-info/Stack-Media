# -*- coding: utf-8 -*-
"""biblio : statistiques de visionnage, « Vu, à supprimer ? », séries en pause, santé (19/12/2026, chantier sorties-20261219, validé par jmorin :
« ok pour toutes tes propositions »). Module de media-demandes (stdlib seule), chargé par portail.init. Profil Enfants : rien de tout cela.

Kodi : LECTURE seule (JSON-RPC), un relevé par nuit à 03:20 (et au démarrage si le relevé a plus de 26 h), jamais pendant une lecture ;
la page ne lit que data/biblio-releve.json. Aucune écriture sur la box : après une suppression, les fiches Kodi sont retirées par la file
existante media-kodi-biblio (ligne « Delete » dans data/biblio-file.jsonl, fichiers disparus = retrait ciblé, jamais de Clean).

Suppression (« Vu, à supprimer ? ») : uniquement sur appui explicite, titre par titre (ou sélection + confirmation), revalidée côté serveur :
  - le titre doit figurer dans la proposition du moment (vu, terminé depuis N jours, non gardé) ;
  - Radarr/Sonarr DELETE avec deleteFiles=true : les fichiers vont dans la CORBEILLE de l'Arr (corbeille.JOURS = 14 jours depuis le 25/12, /data/library/.corbeille/*),
    jamais de suppression directe de fichier ici ;
  - chemins admis : pool WD (/data/library/movies|tv) ; Trident (/data/trident/films|series) seulement si le réglage « trident » est activé ;
    jamais « Dossier privé 1 », « Photos », disque USB, chemin avec « .. ».
« Garder » mémorise le choix (data/biblio-choix.json) : plus jamais reproposé.
Séries en pause : série commencée, sans lecture depuis 60 j -> « Reprendre » (masque 14 j), « Plus tard » (30 j), « Arrêter le suivi »
(Sonarr monitored=false, rien supprimé, « Reprendre le suivi » remet monitored=true). Jamais automatique.
Réglages : data/biblio-reglages.json (jours_film, jours_serie, jours_abandon, trident)."""
import datetime, json, os, re, sys, threading, time
try:   # pwa-suite-20261224 : délai de la corbeille (14 jours), lu à un seul endroit (corbeille.py)
    import corbeille
except ImportError:   # module chargé par son chemin (essais) : corbeille.py est à côté
    import importlib.util as _iu, os as _os
    _sp = _iu.spec_from_file_location("corbeille", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "corbeille.py"))
    corbeille = _iu.module_from_spec(_sp)
    _sp.loader.exec_module(corbeille)

E = os.environ
CTX = {}
DATA = os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db"))
RELEVE = os.path.join(DATA, "biblio-releve.json")
CHOIX = os.path.join(DATA, "biblio-choix.json")
REGLAGES = os.path.join(DATA, "biblio-reglages.json")
FILE_BIBLIO = os.path.join(DATA, "biblio-file.jsonl")
DEFAUTS = {"jours_film": 30, "jours_serie": 30, "jours_abandon": 60, "trident": False}
HEURE_RELEVE = E.get("BIBLIO_HEURE_RELEVE", "03:20")
STATION = "10.0.0.10"
KODI_ARR = [("smb://%s/media/movies/" % STATION, "/data/library/movies/"), ("smb://%s/media/tv/" % STATION, "/data/library/tv/"),
            ("smb://%s/trident/films/" % STATION, "/data/trident/films/"), ("smb://%s/trident/series/" % STATION, "/data/trident/series/")]
INTERDITS = re.compile(r"dossier priv|/var/media|\.\.|/\.corbeille", re.I)
_VERROU, _CHOIX_V = threading.Lock(), threading.Lock()


def init(ctx):
    CTX.update(ctx)
    if E.get("BIBLIO_FOND", "1") == "1":
        threading.Thread(target=fond, daemon=True, name="biblio-releve").start()


def log(m):
    CTX["log"]("biblio : " + m)


def _lire(p, defaut):
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, type(defaut)) else defaut
    except (OSError, ValueError):
        return defaut


def _ecrire(p, d):
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def reglages():
    r = dict(DEFAUTS)
    r.update({k: v for k, v in _lire(REGLAGES, {}).items() if k in DEFAUTS})
    return r


def choix():
    c = _lire(CHOIX, {})
    for k in ("garder", "masque", "arrete"):
        c.setdefault(k, {})
    return c


def jour(s):
    try:
        return datetime.datetime.strptime(str(s)[:10], "%Y-%m-%d").date() if s else None
    except ValueError:
        return None


MOIS = ["", "janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def court(d):
    return "%d %s" % (d.day, MOIS[d.month]) + (" %d" % d.year if d.year != datetime.date.today().year else "")


# ---------------------------------------------------------------- relevé Kodi (lecture seule, de nuit)
def chemin_arr(f):
    for k, a in KODI_ARR:
        if (f or "").startswith(k):
            return a + f[len(k):]
    return None


def provenance(f):
    """A = lien AllDebrid (streaming), H = fichier réel (pool WD ou Trident), U = disque USB de la box, ? = inconnu."""
    if (f or "").startswith("/var/media") or "usb" in (f or "").lower():
        return "U"
    p = chemin_arr(f)
    if not p:
        return "?"
    if p.startswith("/data/trident/"):
        return "H"
    try:
        return "A" if os.path.islink(p) and os.readlink(p).startswith("/mnt/debrid/") else "H"
    except OSError:
        return "?"


def _qualite(sd):
    v = ((sd or {}).get("video") or [{}])[0] or {}
    au = " ".join(str(a.get("codec") or "") for a in (sd or {}).get("audio") or [])
    return {"k4": (v.get("height") or 0) >= 1600 or (v.get("width") or 0) >= 3200, "dv": "dolbyvision" in str(v.get("hdrtype") or "").lower(),
            "atmos": "atmos" in au.lower(), "dtsx": bool(re.search(r"dts[^ ]*x\b|dtsx", au.lower()))}


def releve(forcer=False):
    """Un relevé complet (3 lectures JSON-RPC). Refusé pendant une lecture."""
    kodi = CTX["kodi"]
    if not forcer and kodi("Player.GetActivePlayers"):
        raise RuntimeError("lecture en cours")
    films = (kodi("VideoLibrary.GetMovies", {"properties": ["uniqueid", "playcount", "lastplayed", "runtime", "genre", "streamdetails", "file", "title", "year"]}) or {}).get("movies") or []
    shows = (kodi("VideoLibrary.GetTVShows", {"properties": ["uniqueid", "watchedepisodes", "episode", "lastplayed", "genre", "title", "file"]}) or {}).get("tvshows") or []
    eps = (kodi("VideoLibrary.GetEpisodes", {"properties": ["tvshowid", "playcount", "lastplayed", "runtime", "streamdetails", "file", "season", "episode"],
                                            "filter": {"field": "lastplayed", "operator": "greaterthan", "value": "2000-01-01"}}) or {}).get("episodes") or []
    r = {"maj": int(time.time()), "films": [], "series": [], "episodes": []}
    for x in films:
        r["films"].append({"tmdb": str((x.get("uniqueid") or {}).get("tmdb") or ""), "titre": x.get("title") or x.get("label"), "annee": x.get("year"),
                           "vu": x.get("playcount") or 0, "der": (x.get("lastplayed") or "")[:10], "min": int((x.get("runtime") or 0) / 60),
                           "genres": x.get("genre") or [], "prov": provenance(x.get("file")), "q": _qualite(x.get("streamdetails"))})
    for s in shows:
        r["series"].append({"id": s.get("tvshowid"), "tmdb": str((s.get("uniqueid") or {}).get("tmdb") or ""), "titre": s.get("title") or s.get("label"),
                            "vus": s.get("watchedepisodes") or 0, "total": s.get("episode") or 0, "der": (s.get("lastplayed") or "")[:10], "genres": s.get("genre") or []})
    for e in eps:
        r["episodes"].append({"s": e.get("tvshowid"), "vu": e.get("playcount") or 0, "der": (e.get("lastplayed") or "")[:10], "min": int((e.get("runtime") or 0) / 60),
                              "se": e.get("season"), "ep": e.get("episode"), "prov": provenance(e.get("file")), "q": _qualite(e.get("streamdetails"))})
    _ecrire(RELEVE, r)
    CTX["portail"]._MEMO.pop("bilan", None)
    return r


def fond():
    time.sleep(240)
    while True:
        try:
            r = _lire(RELEVE, {})
            if time.time() - (r.get("maj") or 0) > 26 * 3600 or time.strftime("%H:%M") == HEURE_RELEVE:
                with _VERROU:
                    r = releve()
                log("relevé Kodi : %d films, %d séries, %d épisodes lus" % (len(r["films"]), len(r["series"]), len(r["episodes"])))
                time.sleep(61)
        except Exception as e:
            log("relevé Kodi reporté : %s" % (e if isinstance(e, (RuntimeError, CTX["Erreur"])) else type(e).__name__))
            time.sleep(1800)       # box éteinte ou lecture en cours : nouvel essai dans 30 min
        time.sleep(50)


# ---------------------------------------------------------------- statistiques
def _vues(qui):
    """Donnée commune « vu » du profil (vues.de) ; None : ancien calcul."""
    V = sys.modules.get("vues")
    try:
        return V.de(qui) if V and qui else None
    except Exception as e:
        print("bilan (vus) : %s" % type(e).__name__, flush=True)
        return None


def stats(qui=None):
    """Chiffres du Bilan. qui : profil de données (chaque adulte voit les siens, lot Cohérence 1.5) ; None : toute la maison."""
    r = _lire(RELEVE, {})
    V = _vues(qui)
    if not r.get("maj") and not V:
        return {"pret": False}
    fy = sys.modules.get("foyer")
    if qui is not None and fy:      # relevé de la télé : à son propriétaire (règles du foyer, sinon Parent)
        num = lambda v: int(v) if str(v or "").isdigit() else 0
        a_lui = {s["id"]: fy.proprietaire_defaut("tv", num(s.get("tmdb"))) == qui for s in r.get("series") or []}
        r = dict(r, films=[x for x in r.get("films") or [] if x.get("vu") and fy.proprietaire_defaut("movie", num(x.get("tmdb"))) == qui],
                 episodes=[e for e in r.get("episodes") or [] if a_lui.get(e.get("s"), qui == "parent")])
    a = datetime.date.today()
    lundi = a - datetime.timedelta(days=a.weekday())
    semaines = [{"debut": (lundi - datetime.timedelta(weeks=i)).isoformat(), "libelle": court(lundi - datetime.timedelta(weeks=i)), "films": 0, "episodes": 0, "heures": 0.0}
                for i in range(11, -1, -1)]
    idx = {s["debut"]: s for s in semaines}
    genres_series = {s["id"]: s.get("genres") or [] for s in r.get("series") or []}
    genres, parts, total_min, n90 = {}, {"k4": 0, "dv": 0, "atmos": 0, "dtsx": 0, "A": 0, "H": 0, "U": 0}, 0, 0
    vus = [("film", x, x.get("genres") or []) for x in r.get("films") or [] if x.get("vu")] + \
          [("episode", e, genres_series.get(e["s"]) or []) for e in r.get("episodes") or [] if e.get("vu")]
    for genre, x, gs in vus:
        total_min += (x.get("min") or 0) * max(1, x.get("vu") or 1)
        d = jour(x.get("der"))
        if not d:
            continue
        lu = (d - datetime.timedelta(days=d.weekday())).isoformat()
        if lu in idx:
            idx[lu]["films" if genre == "film" else "episodes"] += 1
            idx[lu]["heures"] += (x.get("min") or 0) / 60
        if (a - d).days <= 365:
            g_ = sys.modules.get("gouts")
            gs = g_.genres_canon(gs) if g_ and hasattr(g_, "genres_canon") else gs      # noms FR uniques (Kodi mélange FR et EN)
            for g in gs:
                genres[g] = genres.get(g, 0) + (3 if genre == "film" else 1)
        if (a - d).days <= 90:
            n90 += 1
            for k, v in (x.get("q") or {}).items():
                parts[k] += 1 if v else 0
            parts[x.get("prov") if x.get("prov") in ("A", "H", "U") else "H"] += 0 if x.get("prov") == "?" else 1
    # pwa-suite-20261224 (cohérence, constat 9) : UNE source pour les comptes de visionnage, celle du Bilan annuel et du récap
    # (retro.evenements : journal mesuré de la station + relevé Kodi reconstitué, sans doublon). Le relevé seul comptait chaque titre
    # une fois, à sa dernière date, et s'arrête quand la box est en pause.
    rt = sys.modules.get("retro")
    source = "releve"
    if rt and hasattr(rt, "evenements"):
        try:
            neuf = {k: {"films": 0, "episodes": 0, "heures": 0.0} for k in idx}
            evs = [e for e in rt.evenements()[0] if qui is None or (e.get("qui") or "parent") == qui]
            for e in evs:
                lu = (e["date"] - datetime.timedelta(days=e["date"].weekday())).isoformat()
                if lu in neuf and not e.get("marque"):
                    neuf[lu]["films" if e["type"] == "movie" else "episodes"] += 1 if e.get("compte", True) else 0
                    neuf[lu]["heures"] += (e.get("min") or 0) / 60
            for k, v in neuf.items():
                idx[k].update(v)
            source = "journal"
        except Exception as x:
            try:
                log("bilan : semaines depuis le relevé seul (%s)" % type(x).__name__)
            except Exception:
                pass
    tot = None
    if source == "journal":   # audit E8 : mêmes événements pour les totaux et les semaines (plus de 42 contre 64)
        try:
            # lot Cohérence (1.3) : l'UNION sans doublon du journal et du relevé (un épisode vu deux fois compte une fois), plus jamais le plus grand des deux
            nom_id = {str(s.get("titre") or "").lower(): str(s.get("tmdb") or "") for s in r.get("series") or []}
            ser = {s["id"]: str(s.get("tmdb") or s.get("titre") or "") for s in r.get("series") or []}
            fvus, evus, der = set(), {}, {}
            for i, e in enumerate(evs):
                if e["type"] == "movie":
                    fvus.add(str(e.get("tmdb") or e.get("titre") or i))
                elif e["type"] == "episode":
                    k = str(e.get("serie_tmdb") or nom_id.get(str(e.get("serie") or "").lower()) or e.get("serie") or "")
                    evus.setdefault(k, set()).add(tuple(e["se"]) if e.get("se") and e["se"][1] is not None else ("?", i))
                    der[k] = max(der.get(k, ""), e["date"].isoformat())
            for x in r.get("films") or []:
                if x.get("vu"):
                    fvus.add(str(x.get("tmdb") or x.get("titre")))
            for e in r.get("episodes") or []:
                if e.get("vu") and e.get("ep") is not None:
                    k = ser.get(e["s"], "")
                    evus.setdefault(k, set()).add((e.get("se"), e["ep"]))
                    der[k] = max(der.get(k, ""), str(e.get("der") or "")[:10])
            tot = {"films": len(fvus), "episodes": sum(len(v) for v in evus.values()), "heures": sum((e.get("min") or 0) for e in evs) / 60}
        except Exception:
            tot = None
    for s in semaines:
        s["heures"] = round(s["heures"], 1)
    if tot:                                   # séries en cours : mêmes épisodes vus que le total
        r = dict(r, series=[dict(s, vus=min(len(evus.get(ser[s["id"]], ())), s["total"]), der=der.get(ser[s["id"]]) or s.get("der")) for s in r.get("series") or []])
    enc = sorted([s for s in r.get("series") or [] if 0 < s["vus"] < s["total"]], key=lambda s: s.get("der") or "", reverse=True)
    tg = sum(genres.values()) or 1
    fv, evv = sum(1 for x in r.get("films") or [] if x.get("vu")), sum(1 for e in r.get("episodes") or [] if e.get("vu"))
    ht = round(total_min / 60)
    if tot:
        fv, evv, ht = tot["films"], tot["episodes"], round(tot["heures"])
    ht = max(ht, round(sum(s["heures"] for s in semaines)))
    ec = [{"titre": s["titre"], "tmdb": int(s["tmdb"]) if s["tmdb"].isdigit() else 0, "vus": s["vus"], "total": s["total"], "reste": s["total"] - s["vus"],
           "der": court(jour(s["der"])) if jour(s["der"]) else ""} for s in enc[:12]]
    fm = em = 0
    if V:                                     # contrat « vus » : la donnée commune fait foi pour les totaux et les séries en cours
        T = V["totaux"]
        fv, evv, ht = T["films_vus"], T["episodes_vus"], round((T.get("temps_s") or 0) / 3600)
        if source == "journal" and hasattr(rt, "separer"):      # « marqués » : geste ou note, sans séance (même règle que la rétrospective)
            mq = rt.separer(evs)[1]
            fm, em = (sum(1 for e in evs if e["type"] == t and mq(e)) for t in ("movie", "episode"))
        L = sorted((s for s in V["series"].values() if not s.get("finie") and s.get("presents")), key=lambda s: -(s.get("quand") or 0))
        ec = [{"titre": s.get("titre") or "", "tmdb": s.get("tmdb") or 0, "vus": s.get("vus_presents") or 0, "total": s["presents"], "reste": s["presents"] - (s.get("vus_presents") or 0),
               "der": court(datetime.date.fromtimestamp(s["quand"])) if s.get("quand") else "", "suite": (s.get("prochain") or {}).get("libelle") or ""} for s in L[:12]]
    return {"pret": True, "maj": V["maj"] if V else r["maj"], "heures_total": ht, "films_vus": fv,
            "episodes_vus": evv, "films_marques": fm, "episodes_marques": em, "semaines": semaines,
            "heures_12s": round(sum(s["heures"] for s in semaines), 1), "source_semaines": source,
            "genres": [{"nom": g, "pct": round(100 * n / tg)} for g, n in sorted(genres.items(), key=lambda kv: -kv[1])[:8]],
            "parts": {k: (round(100 * v / n90) if n90 else 0) for k, v in parts.items()}, "n90": n90,
            "en_cours": ec}


# ---------------------------------------------------------------- séries en pause (abandonnées ?)
def series_pause():
    r, c, R = _lire(RELEVE, {}), choix(), reglages()
    a = datetime.date.today()
    son = {t.get("tmdbId"): t for t in CTX["dispo"].titres_arr("tv")}
    eps = {}
    for e in r.get("episodes") or []:
        if e.get("vu"):
            k = eps.setdefault(e["s"], (0, 0))
            eps[e["s"]] = max(k, (e.get("se") or 0, e.get("ep") or 0))
    sortie, arretees = [], []
    V = _vues("parent")
    for s in r.get("series") or []:
        v = V["series"].get(int(s["tmdb"]) if str(s["tmdb"]).isdigit() else 0) if V else None
        if v:                                 # mêmes comptes que la fiche
            s = dict(s, vus=v.get("vus_presents") or 0, total=v.get("presents") or s["total"], der=datetime.date.fromtimestamp(v["quand"]).isoformat() if v.get("quand") else s.get("der"))
        tmdb = int(s["tmdb"]) if str(s["tmdb"]).isdigit() else 0
        cle = "tv:%d" % tmdb
        t = son.get(tmdb)
        if cle in c["arrete"]:
            arretees.append({"type": "tv", "tmdb": tmdb, "titre": s["titre"], "depuis": court(datetime.date.fromtimestamp(c["arrete"][cle]["quand"])),
                             "suivi": bool(t and t.get("monitored"))})
            continue
        d = jour(s.get("der"))
        if not tmdb or not d or not (0 < s["vus"] < s["total"]) or (a - d).days < R["jours_abandon"]:
            continue
        if c["masque"].get(cle, 0) > time.time() or not (t and t.get("monitored")):
            continue
        se, ep = eps.get(s["id"], (0, 0))
        sortie.append({"type": "tv", "tmdb": tmdb, "titre": s["titre"], "vus": s["vus"], "total": s["total"], "der": court(d), "jours": (a - d).days,
                       "dernier": "S%02dE%02d" % (se, ep) if se or ep else "", "poster": CTX["portail"]._affiche_arr(t) if t else ""})
    sortie.sort(key=lambda x: -x["jours"])
    return sortie, arretees


# ---------------------------------------------------------------- « Vu, à supprimer ? »
def _admis(chemin, R):
    p = os.path.normpath(chemin or "") + "/"
    if not chemin or INTERDITS.search(chemin):
        return False
    if p.startswith("/data/library/movies/") or p.startswith("/data/library/tv/"):
        return True
    return bool(R["trident"]) and (p.startswith("/data/trident/films/") or p.startswith("/data/trident/series/"))


def _prov_arr(genre, t):
    p = (t.get("movieFile") or {}).get("path") if genre == "movie" else None
    if (t.get("path") or "").startswith("/data/trident/"):
        return "H"
    if genre == "movie":
        try:
            return "A" if p and os.path.islink(p) else "H"
        except OSError:
            return "?"
    try:                    # série : 1er fichier d'épisode présent dans le dossier
        for rac, _, fs in os.walk(t.get("path") or "/nonexistent"):
            for f in fs:
                if re.search(r"\.(mkv|mp4|avi|m2ts|ts)$", f, re.I):
                    return "A" if os.path.islink(os.path.join(rac, f)) else "H"
    except OSError:
        pass
    return "?"


def menage():
    """Propositions (rien n'est supprimé ici)."""
    r, c, R = _lire(RELEVE, {}), choix(), reglages()
    a = datetime.date.today()
    dispo, P = CTX["dispo"], CTX["portail"]
    rad = {t.get("tmdbId"): t for t in dispo.titres_arr("movie")}
    son = {t.get("tmdbId"): t for t in dispo.titres_arr("tv")}
    sortie = []
    for x in r.get("films") or []:
        tmdb = int(x["tmdb"]) if str(x["tmdb"]).isdigit() else 0
        t = rad.get(tmdb)
        d = jour(x.get("der"))
        if not (tmdb and t and t.get("hasFile") and x.get("vu") and d) or (a - d).days < R["jours_film"] or ("movie:%d" % tmdb) in c["garder"]:
            continue
        if not _admis(t.get("path"), R) or not _admis((t.get("movieFile") or {}).get("path"), R):
            continue
        sortie.append({"type": "movie", "tmdb": tmdb, "id": t["id"], "titre": P._titre_fr("movie", tmdb, t.get("title") or x["titre"]), "annee": t.get("year"),
                       "vu_le": court(d), "jours": (a - d).days, "go": round(((t.get("movieFile") or {}).get("size") or t.get("sizeOnDisk") or 0) / 1e9, 1),
                       "prov": _prov_arr("movie", t), "trident": (t.get("path") or "").startswith("/data/trident/"), "poster": P._affiche_arr(t)})
    for s in r.get("series") or []:
        tmdb = int(s["tmdb"]) if str(s["tmdb"]).isdigit() else 0
        t = son.get(tmdb)
        d = jour(s.get("der"))
        st = (t or {}).get("statistics") or {}
        if not (tmdb and t and d and s["total"] and s["vus"] >= s["total"]) or (a - d).days < R["jours_serie"] or ("tv:%d" % tmdb) in c["garder"]:
            continue
        if t.get("status") != "ended" or (st.get("episodeFileCount") or 0) < (st.get("episodeCount") or 1) or not _admis(t.get("path"), R):
            continue
        sortie.append({"type": "tv", "tmdb": tmdb, "id": t["id"], "titre": P._titre_fr("tv", tmdb, t.get("title") or s["titre"]), "annee": t.get("year"),
                       "vu_le": court(d), "jours": (a - d).days, "go": round((st.get("sizeOnDisk") or 0) / 1e9, 1), "episodes": st.get("episodeFileCount") or 0,
                       "prov": _prov_arr("tv", t), "trident": (t.get("path") or "").startswith("/data/trident/"), "poster": P._affiche_arr(t)})
    # priorité : liens AllDebrid (emplacements), puis les plus anciens, puis les plus gros
    sortie.sort(key=lambda x: (0 if x["prov"] == "A" else 1, -x["jours"], -x["go"]))
    return {"items": sortie, "reglages": R, "go_total": round(sum(x["go"] for x in sortie), 1), "n_alldebrid": sum(1 for x in sortie if x["prov"] == "A"),
            "releve": r.get("maj")}


def _supprimer(genre, t, source):
    """Suppression par l'Arr (corbeille corbeille.JOURS) + ligne « Delete » pour la file Kodi. Aucun fichier supprimé directement."""
    principal = sys.modules.get("__main__")
    arr = CTX["arr"]
    fichiers = principal.fichiers_titre(genre, t) if principal and hasattr(principal, "fichiers_titre") else []
    for q in (arr(genre, "queue?pageSize=500") or {}).get("records", []):
        if q.get("movieId" if genre == "movie" else "seriesId") == t["id"]:
            try:
                arr(genre, "queue/%d?removeFromClient=true&blocklist=false" % q["id"], "DELETE")
            except CTX["Erreur"]:
                pass
    if genre == "movie":
        arr("movie", "movie/%d?deleteFiles=true&addImportExclusion=false" % t["id"], "DELETE")
    else:
        arr("tv", "series/%d?deleteFiles=true&addImportListExclusion=false" % t["id"], "DELETE")
    if fichiers:
        with open(FILE_BIBLIO, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": int(time.time()), "genre": genre, "ev": "Delete", "tmdb": t.get("tmdbId"), "dossier": t.get("path"),
                                "nouveaux": [], "anciens": fichiers, "upgrade": False}, ensure_ascii=False) + "\n")
    CTX["journaliser"](source, genre, "%s (%s)" % (t.get("title"), t.get("year")), "supprimé (corbeille %s %d j)" % ("Radarr" if genre == "movie" else "Sonarr", corbeille.JOURS))
    try:      # notes-20261222 : journal des suppressions (« Supprimé le JJ/MM », « Le remettre »)
        sys.modules["notes"].enregistrer_suppression(genre, t.get("tmdbId"), t.get("title"), t.get("year"), CTX["portail"]._affiche_arr(t), source)
    except Exception:
        pass
    CTX["vider_cache"]()


def supprimer(genre, tmdb):
    with _VERROU:
        prop = next((x for x in menage()["items"] if x["type"] == genre and x["tmdb"] == tmdb), None)
        if not prop:
            return False, "Ce titre n'est pas (ou plus) dans la liste « Vu, à supprimer ? » : rien n'a été supprimé."
        t = next((x for x in CTX["dispo"].titres_arr(genre) if x.get("id") == prop["id"]), None)
        if not t or not _admis(t.get("path"), reglages()):
            return False, "Chemin non admis : rien n'a été supprimé."
        if (t.get("path") or "").startswith("/data/trident/"):   # REVUE-CODE M-4 (registre-20261219)
            return False, ("« %s » est sur le disque Trident : sa corbeille est sur un autre disque (copie complète puis effacement "
                           "définitif à 30 jours). Rien n'a été supprimé ; à faire à la main si tu le veux vraiment." % prop["titre"])
        _supprimer(genre, t, "web-menage")
    CTX["portail"]._MEMO.pop("menage", None)
    return True, "« %s » supprimé de %s (fichiers dans la corbeille %s). Sa fiche sera retirée de la box à la prochaine minute calme." % (
        prop["titre"], "la médiathèque", corbeille.phrase())


# ---------------------------------------------------------------- actions (POST /w/action) : -> dict ou None
ACTIONS = {"menage_garder", "menage_supprimer", "pause_reprendre", "pause_plus_tard", "pause_arreter", "pause_resuivre", "menage_reglage"}


def action(c, profil):
    a = c.get("action")
    if a not in ACTIONS:
        return None
    if profil == "enfants":
        return {"ok": False, "refuse": True, "message": "Profil Enfants : fonction réservée au profil Parent."}
    if a == "menage_reglage":
        R = reglages()
        for k in ("jours_film", "jours_serie", "jours_abandon"):
            if str(c.get(k, "")).isdigit() and 7 <= int(c[k]) <= 3650:
                R[k] = int(c[k])
        if "trident" in c:
            R["trident"] = bool(c["trident"])
        _ecrire(REGLAGES, R)
        return {"ok": True, "message": "Réglage enregistré." + (" Les films et séries du Trident (fichiers réels) seront aussi proposés." if R["trident"] else "")}
    genre = c.get("type")
    if genre not in ("movie", "tv") or not str(c.get("tmdb", "")).isdigit():
        return {"ok": False, "message": "Cette demande n'a pas été comprise."}
    tmdb, cle = int(c["tmdb"]), "%s:%s" % (genre, c["tmdb"])
    if a == "menage_supprimer":
        if c.get("confirme") is not True:
            return {"ok": False, "refuse": True, "message": "Confirmation manquante : rien n'a été supprimé."}
        try:
            ok, msg = supprimer(genre, tmdb)
        except Exception as e:
            log("ménage, suppression %s %s : %s" % (genre, tmdb, e if isinstance(e, CTX["Erreur"]) else type(e).__name__))
            ok, msg = False, "La médiathèque ne répond pas : rien n'a été supprimé."
        return {"ok": ok, "refuse": not ok, "message": msg}
    with _CHOIX_V:
        ch = choix()
        if a == "menage_garder":
            ch["garder"][cle] = int(time.time())
            msg = "Protégé du ménage : ce titre ne sera plus proposé à la suppression."   # pwa-bugs-20261222 : vocabulaire du lot 7
        elif a in ("pause_reprendre", "pause_plus_tard"):
            ch["masque"][cle] = int(time.time() + (14 if a == "pause_reprendre" else 30) * 86400)
            msg = "Bon visionnage : la série est à reprendre sur la télé." if a == "pause_reprendre" else "D'accord, rappel dans 30 jours."
        elif a in ("pause_arreter", "pause_resuivre"):
            t = next((x for x in CTX["dispo"].titres_arr("tv") if x.get("tmdbId") == tmdb), None)
            if not t:
                return {"ok": False, "message": "Série introuvable dans la médiathèque."}
            s = CTX["arr"]("tv", "series/%d" % t["id"])
            s["monitored"] = a == "pause_resuivre"
            CTX["arr"]("tv", "series/%d" % t["id"], "PUT", s)
            if a == "pause_arreter":
                ch["arrete"][cle] = {"quand": int(time.time()), "id": t["id"]}
                msg = "Suivi arrêté : plus aucun nouvel épisode ne sera téléchargé. Rien n'a été supprimé (« Reprendre le suivi » pour revenir)."
            else:
                ch["arrete"].pop(cle, None)
                msg = "Suivi repris : les nouveaux épisodes seront de nouveau téléchargés."
            CTX["journaliser"]("web-pause", "tv", t.get("title") or cle, "suivi arrêté" if a == "pause_arreter" else "suivi repris")
            CTX["vider_cache"]()
        _ecrire(CHOIX, ch)
    CTX["portail"]._MEMO.pop("bilan", None)
    CTX["portail"]._MEMO.pop("menage", None)
    return {"ok": True, "message": msg}


# ---------------------------------------------------------------- santé (résumé discret, détail dans Homepage)
def sante():
    def f():
        n, txt = 0, []
        for genre, nom in (("movie", "films"), ("tv", "séries")):   # lot « erreurs et mots » : pas de nom d'outil dans le texte
            try:
                h = [x for x in CTX["arr"](genre, "health") or [] if x.get("type") in ("warning", "error")]
            except Exception:
                h = [{"message": "injoignable"}]
            if h:
                n += len(h)
                txt.append("%s : %d" % (nom, len(h)))
        return {"alertes": n, "texte": "Tout va bien" if not n else "%d alerte%s (%s)" % (n, "s" if n > 1 else "", ", ".join(txt))}
    return CTX["portail"].memo("sante", 600, f)


def bilan(profil):
    if profil == "enfants":
        return {"absent": True}
    fy = sys.modules.get("foyer")
    qui = fy.donnees(profil) if fy else "parent"
    if fy and not fy.qui() and qui != profil and fy.connu(profil) and not fy.enfant(profil):
        qui = profil                          # ?profil=camille SANS en-tête seulement : la page envoie ?profil=parent pour tout adulte, l'en-tête X-Profil fait foi
    def f():
        pause, arretees = series_pause()
        return {"stats": stats(qui), "pause": pause, "arretees": arretees, "sante": sante(), "maj": int(time.time())}
    return CTX["portail"].memo("bilan:" + qui, 120, f)          # lot Cohérence (1.5) : un cache PAR profil


def menage_page(profil):
    if profil == "enfants":
        return {"absent": True, "items": []}
    return CTX["portail"].memo("menage", 120, menage)
