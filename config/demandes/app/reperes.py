# -*- coding: utf-8 -*-
"""reperes : « Passer l'intro », « Passer le récap », « Épisode / film suivant » (reperes-20261219), module de media-demandes (stdlib seule).

Les repères sont CALCULÉS sur la station par scripts/reperes/reperes-calcul.py (minuteries media-reperes et media-reperes-nouveaux) et
publiés dans /data/reperes.db (instantané en lecture seule, remplacé de façon atomique). Ce module ne calcule jamais rien : il lit
l'instantané (rouvert quand il change) et répond en quelques millisecondes. Seuls les repères au-dessus du seuil de confiance sont publiés.

Routes (jeton porteur DEMANDES_API_TOKEN, comme /api/demandes) :
  GET  /api/reperes?tvdb=&saison=&episode=  | tmdb=&saison=&episode= | tmdb= (film) | radarr= | sonarr_episode= | kodi_episode= |
                    kodi_film= | chemin=<smb://… ou /data/… ou /srv/…>
       -> {trouve, genre, titre, saison, episode, duree, etat, reperes: {intro:{debut,fin,confiance,source}, recap:{…},
           generique_fin:{debut,fin,confiance,source,post_generique}}, seuil, maj}   (secondes ; repère absent = pas de bouton)
  GET  /api/reperes/saison?tvdb=&saison= | tmdb=&saison= | sonarr_serie=&saison= | kodi_serie=&saison=
       -> {episodes:[{saison, episode, episodes, smb, kodi, duree, reperes}], maj}            (cache de la box : une requête par saison)
  POST /api/reperes/signaler {mêmes identifiants (ou chemin), type: intro|recap|generique_fin, motif?}
       -> le repère est retiré tout de suite des réponses ; la station abaisse sa confiance et remet l'épisode en tête de file.
  GET  /api/suite?(mêmes identifiants)
       -> épisode : {genre:"ep", suite:{etat: disponible|pas_encore_diffuse|pas_telecharge|fin, saison, episode, titre, smb, kodi, date, demander}}
          film    : {genre:"film", saga:{etat: dans_mediatheque|streaming|a_demander|fin, tmdb, titre, annee, smb, kodi, demander} | null,
                     suggestions:[3 films présents et non vus, classés avec le profil de goûts (gouts.db)]}
  GET  /api/reperes/etat -> couverture (fichiers, avec repère fiable), date de publication.
Aucune écriture hors /data/reperes-signalements.jsonl (une ligne JSON par signalement, ajout sous verrou)."""
import json, os, re, sqlite3, sys, threading, time, urllib.parse

DATA = os.environ.get("REPERES_DATA", "/data")
BASE = os.path.join(DATA, "reperes.db")
SIGNAL = os.path.join(DATA, "reperes-signalements.jsonl")
RELEVE = os.path.join(DATA, "biblio-releve.json")
GOUTS = os.path.join(DATA, "gouts.db")
STATION = "10.0.0.10"
CTX = {}
_L = threading.Lock()
_C = {"cle": None, "con": None, "maj": None, "seuil": None}
_SIG = {}              # (chemin, type) -> instant du signalement (retrait immédiat, avant le recalcul de la station)
_MEMO = {}
TYPES = ("intro", "recap", "generique_fin")
VERS_STATION = (("smb://%s/media/" % STATION, "/srv/media/library/"), ("smb://%s/trident/series/" % STATION, "/srv/media/trident/Séries/"),
                ("smb://%s/trident/films/" % STATION, "/srv/media/trident/Films/"), ("/data/library/", "/srv/media/library/"),
                ("/data/trident/series/", "/srv/media/trident/Séries/"), ("/data/trident/films/", "/srv/media/trident/Films/"),
                ("/mnt/trident/series/", "/srv/media/trident/Séries/"), ("/mnt/trident/films/", "/srv/media/trident/Films/"))


def init(ctx):
    CTX.update(ctx)
    try:
        with open(SIGNAL, encoding="utf-8") as f:
            for l in f:
                try:
                    s = json.loads(l)
                    _SIG[(s["chemin"], s["type"])] = s.get("quand", 0)
                except (ValueError, KeyError):
                    pass
    except OSError:
        pass


def log(m):
    if CTX.get("log"):
        CTX["log"]("reperes : %s" % m)


def con():
    """Connexion en lecture seule à l'instantané, rouverte quand le fichier a été remplacé."""
    try:
        st = os.stat(BASE)
    except OSError:
        return None
    cle = (st.st_ino, st.st_mtime_ns)
    with _L:
        if _C["cle"] != cle:
            # revue-pm M-10 : l'ancienne connexion n'est PAS fermée (un autre fil peut encore s'en servir : ProgrammingError) ; le ramasse-miettes la ferme
            c = sqlite3.connect("file:%s?mode=ro&immutable=1" % BASE, uri=True, check_same_thread=False)
            m = dict(c.execute("SELECT cle, valeur FROM meta").fetchall())
            _C.update(cle=cle, con=c, maj=int(m.get("maj", 0)), seuil=float(m.get("seuil", 0.6)))
        return _C["con"]


COLS = ("chemin", "smb", "genre", "serie", "titre", "tvdb", "tmdb", "saison", "episode", "episodes", "sonarr_serie", "sonarr_ep", "radarr", "kodi",
        "duree", "etat", "json")


def _lignes(c, ou, params):
    with _L:
        return [dict(zip(COLS, r)) for r in c.execute("SELECT %s FROM r WHERE %s" % (",".join(COLS), ou), params).fetchall()]


def _entier(q, k):
    v = (q.get(k) or [""])[0]
    return int(v) if v.isdigit() else None


def chercher(c, q):
    """Fichier visé par les paramètres -> dict ou None (erreur de paramètres : ValueError)."""
    ch = (q.get("chemin") or [""])[0]
    if ch:
        ch = urllib.parse.unquote(ch) if "%" in ch else ch
        for a, b in VERS_STATION:
            if ch.startswith(a):
                ch = b + ch[len(a):]
                break
        r = _lignes(c, "chemin=?", (ch,))
        return r[0] if r else None
    s, e = _entier(q, "saison"), _entier(q, "episode")
    for k, ou in (("kodi_episode", "genre='ep' AND kodi=?"), ("kodi_film", "genre='film' AND kodi=?"), ("radarr", "radarr=?")):
        v = _entier(q, k)
        if v is not None:
            r = _lignes(c, ou, (v,))
            return r[0] if r else None
    v = _entier(q, "sonarr_episode")
    if v is not None:
        r = _lignes(c, "sonarr_ep LIKE ?", ("%%%d%%" % v,))
        r = [x for x in r if v in json.loads(x["sonarr_ep"] or "[]")]
        return r[0] if r else None
    for k in ("tvdb", "tmdb"):
        v = _entier(q, k)
        if v is None:
            continue
        if s is not None and e is not None:
            r = _lignes(c, "%s=? AND genre='ep' AND saison=?" % k, (v, s))
            r = [x for x in r if e in json.loads(x["episodes"] or "[]")]
            return r[0] if r else None
        if k == "tmdb":
            r = _lignes(c, "tmdb=? AND genre='film'", (v,))
            return r[0] if r else None
    raise ValueError("identifiant manquant : tvdb/tmdb + saison + episode, tmdb (film), radarr, sonarr_episode, kodi_episode, kodi_film ou chemin")


def reperes_de(x):
    reps = json.loads(x.get("json") or "{}")
    for t in list(reps):
        if (x["chemin"], t) in _SIG:
            del reps[t]          # signalé depuis la box : retiré tout de suite
    return reps


def vue(x):
    return {"trouve": True, "genre": x["genre"], "titre": x["titre"], "saison": x["saison"], "episode": x["episode"],
            "episodes": json.loads(x["episodes"] or "null"), "smb": x["smb"], "kodi": x["kodi"], "duree": x["duree"], "etat": x["etat"],
            "reperes": reperes_de(x)}


def saison(c, q):
    s = _entier(q, "saison")
    if s is None:
        raise ValueError("saison manquante")
    for k, col in (("tvdb", "tvdb"), ("tmdb", "tmdb"), ("sonarr_serie", "sonarr_serie")):
        v = _entier(q, k)
        if v is not None:
            return _lignes(c, "%s=? AND genre='ep' AND saison=?" % col, (v, s))
    v = _entier(q, "kodi_serie")
    if v is not None:
        r = _lignes(c, "genre='ep' AND kodi=?", (_entier(q, "kodi_episode") or -1,))
        if not r:
            return _lignes(c, "serie=? AND saison=?", ("kodi:%d" % v, s))
        return _lignes(c, "serie=? AND saison=?", (r[0]["serie"], s))
    raise ValueError("série manquante : tvdb, tmdb, sonarr_serie ou kodi_serie")


def signaler(c, corps):
    typ = corps.get("type")
    if typ not in TYPES:
        return 400, {"ok": False, "message": "type attendu : intro, recap ou generique_fin"}
    q = {k: [str(v)] for k, v in corps.items() if k != "type" and v is not None}
    try:
        x = chercher(c, q)
    except ValueError as e:
        return 400, {"ok": False, "message": str(e)}
    if not x:
        return 404, {"ok": False, "message": "fichier inconnu"}
    ligne = {"quand": int(time.time()), "chemin": x["chemin"], "type": typ, "motif": str(corps.get("motif") or "")[:200],
             "origine": str(corps.get("origine") or "box")[:20]}
    with _L:
        with open(SIGNAL, "a", encoding="utf-8") as f:
            f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
        _SIG[(x["chemin"], typ)] = ligne["quand"]
    log("signalé %s %s (%s)" % (typ, x["titre"], ligne["origine"]))
    return 200, {"ok": True, "message": "Merci : ce repère n'est plus proposé ; il sera recalculé cette nuit."}


# ---------------------------------------------------------------- « suite »
def memo(cle, ttl, f):
    with _L:
        v = _MEMO.get(cle)
    if v and time.time() - v[0] < ttl:
        return v[1]
    r = f()
    with _L:
        _MEMO[cle] = (time.time(), r)
    return r


def suite_episode(c, x):
    cles = []
    sid = x.get("sonarr_serie")
    if sid and CTX.get("arr"):
        eps = memo("eps:%d" % sid, 60, lambda: CTX["arr"]("tv", "episode?seriesId=%d" % sid))
        serie = memo("serie:%d" % sid, 600, lambda: CTX["arr"]("tv", "series/%d" % sid))
        eps = sorted([e for e in eps if e.get("seasonNumber", 0) > 0], key=lambda e: (e["seasonNumber"], e["episodeNumber"]))
        der = max(json.loads(x["episodes"] or "[0]") or [0])   # revue-pm M-11 : « [] » donnait ValueError
        apres = [e for e in eps if (e["seasonNumber"], e["episodeNumber"]) > (x["saison"], der)]
        if not apres:
            return {"etat": "fin", "message": "Dernier épisode connu" + (" : série terminée" if serie.get("status") == "ended" else "")}
        e = apres[0]
        base = {"saison": e["seasonNumber"], "episode": e["episodeNumber"], "titre": e.get("title"), "date": e.get("airDateUtc")}
        if e.get("hasFile"):
            r = _lignes(c, "sonarr_serie=? AND saison=? AND genre='ep'", (sid, e["seasonNumber"]))
            r = [y for y in r if e["episodeNumber"] in json.loads(y["episodes"] or "[]")]
            if r:
                base.update(smb=r[0]["smb"], kodi=r[0]["kodi"], reperes=reperes_de(r[0]))
            return dict(base, etat="disponible")
        diff = e.get("airDateUtc")
        if not diff or diff > time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()):
            return dict(base, etat="pas_encore_diffuse", message="Pas encore diffusé" + (" (prévu le %s)" % diff[:10] if diff else ""))
        return dict(base, etat="pas_telecharge", message="Diffusé, pas encore dans la médiathèque",
                    demander={"route": "POST /api/telecharger", "corps": {"type": "tv", "tmdb": serie.get("tmdbId"), "saison": e["seasonNumber"],
                                                                          "episode": e["episodeNumber"]}})
    # série connue de Kodi seulement : ordre des fichiers de l'instantané
    r = sorted(_lignes(c, "serie=? AND genre='ep'", (x["serie"],)), key=lambda y: (y["saison"] or 0, y["episode"] or 0))
    r = [y for y in r if (y["saison"] or 0) > 0 and ((y["saison"], y["episode"]) > (x["saison"], x["episode"]))]
    if not r:
        return {"etat": "fin", "message": "Dernier épisode de la médiathèque"}
    return {"etat": "disponible", "saison": r[0]["saison"], "episode": r[0]["episode"], "smb": r[0]["smb"], "kodi": r[0]["kodi"], "reperes": reperes_de(r[0])}


def _gouts():
    """Profil de goûts (gouts.db, calculé par gouts.py) et fiches en cache : genres pondérés. Lecture seule."""
    def f():
        prof, fiches = {}, {}
        try:
            g = sqlite3.connect("file:%s?mode=ro" % GOUTS, uri=True)
            r = g.execute("SELECT json FROM resultat WHERE profil='parent'").fetchone()
            if r:
                prof = {n: v / 100.0 for n, v in (json.loads(r[0]).get("profil") or {}).get("genres") or []}
            for cle, j in g.execute("SELECT cle, json FROM fiche WHERE cle LIKE 'movie:%'"):
                d = json.loads(j)
                fiches[cle[6:]] = {"genres": d.get("genres") or [], "note": d.get("note") or 0, "saga": (d.get("saga") or {}).get("id")}
            g.close()
        except sqlite3.Error:
            pass
        return prof, fiches
    return memo("gouts", 600, f)


def suggestions(x, exclure, n=3):
    try:
        rel = memo("releve", 300, lambda: json.load(open(RELEVE, encoding="utf-8")))
    except (OSError, ValueError):
        return []
    prof, fiches = _gouts()
    cur = fiches.get(str(x["tmdb"]), {})
    g0 = set(cur.get("genres") or [])
    sc = []
    for f in rel.get("films") or []:
        t = str(f.get("tmdb"))
        if f.get("vu") or t in exclure:
            continue
        gs = set(f.get("genres") or fiches.get(t, {}).get("genres") or [])
        if not gs:
            continue
        jac = len(gs & g0) / float(len(gs | g0)) if g0 else 0.0
        aff = min(1.0, sum(prof.get(gg, 0) for gg in gs) / 0.4) if prof else 0.0
        note = max(0.0, min(1.0, ((fiches.get(t, {}).get("note") or 6) - 5.5) / 3.0))
        sc.append((0.5 * jac + 0.3 * aff + 0.2 * note, f))
    sc.sort(key=lambda s: -s[0])
    out = []
    c = con()
    for s, f in sc[:n]:
        r = _lignes(c, "tmdb=? AND genre='film'", (int(f["tmdb"]),)) if c else []
        out.append({"tmdb": int(f["tmdb"]), "titre": f.get("titre"), "annee": f.get("annee"), "score": round(s, 2),
                    "smb": r[0]["smb"] if r else None, "kodi": r[0]["kodi"] if r else None})
    return out


def suite_film(c, x):
    saga = None
    exclure = {str(x["tmdb"])}
    try:
        films = memo("films", 300, lambda: CTX["arr"]("movie", "movie"))
        m = next((f for f in films if f.get("id") == x["radarr"] or f.get("tmdbId") == x["tmdb"]), None)
        col = (m or {}).get("collection") or {}
        if col.get("tmdbId"):
            cols = memo("collections", 600, lambda: CTX["arr"]("movie", "collection"))
            k = next((k for k in cols if k.get("tmdbId") == col["tmdbId"]), None)
            parts = sorted((k or {}).get("movies") or [], key=lambda p: (p.get("year") or 9999, p.get("tmdbId")))
            exclure |= {str(p.get("tmdbId")) for p in parts}
            idx = next((i for i, p in enumerate(parts) if p.get("tmdbId") == x["tmdb"]), None)
            if idx is not None and idx + 1 < len(parts):
                p = parts[idx + 1]
                saga = {"collection": col.get("title"), "tmdb": p["tmdbId"], "titre": p.get("title"), "annee": p.get("year")}
                f = next((f for f in films if f.get("tmdbId") == p["tmdbId"] and f.get("hasFile")), None)
                r = _lignes(c, "tmdb=? AND genre='film'", (p["tmdbId"],)) if f else []
                if f:
                    saga.update(etat="dans_mediatheque", smb=r[0]["smb"] if r else None, kodi=r[0]["kodi"] if r else None)
                else:
                    st = None
                    try:
                        st = CTX["dispo"].statut_cache("movie", int(p["tmdbId"])) if CTX.get("dispo") else None
                    except Exception:
                        st = None
                    code = (st or {}).get("code")
                    saga.update(etat="streaming" if code == "dispo" else ("bientot" if code in ("bientot", "cinema") else "a_demander"),
                                message=(st or {}).get("detail") or "", demander={"route": "POST /api/telecharger", "corps": {"type": "movie", "tmdb": p["tmdbId"]}})
            elif idx is not None:
                saga = {"collection": col.get("title"), "etat": "fin", "message": "Dernier film de la saga"}
    except Exception as e:
        log("suite film : %r" % (e,))
    return {"genre": "film", "saga": saga, "suggestions": suggestions(x, exclure)}


# ---------------------------------------------------------------- routes
def route(h, meth, chemin):
    if not (chemin == "/api/reperes" or chemin.startswith("/api/reperes/") or chemin == "/api/suite"):
        return False
    if not h.autorise_api():
        h.envoyer(401, {"erreur": "non autorisé"})
        return True
    c = con()
    if c is None:
        h.envoyer(200, {"trouve": False, "reperes": {}, "message": "aucun repère publié pour l'instant"})
        return True
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query)
    try:
        if meth == "GET" and chemin == "/api/reperes/etat":
            with _L:
                m = dict(c.execute("SELECT cle, valeur FROM meta").fetchall())
            h.envoyer(200, {"maj": int(m.get("maj", 0)), "seuil": float(m.get("seuil", 0.6)), "compte": json.loads(m.get("compte", "{}")),
                            "signalements": len(_SIG)})
        elif meth == "GET" and chemin == "/api/reperes":
            x = chercher(c, q)
            h.envoyer(200, dict(vue(x), seuil=_C["seuil"], maj=_C["maj"]) if x else {"trouve": False, "reperes": {}, "maj": _C["maj"]})
        elif meth == "GET" and chemin == "/api/reperes/saison":
            r = sorted(saison(c, q), key=lambda y: (y["episode"] or 0))
            h.envoyer(200, {"episodes": [{k: v for k, v in vue(y).items() if k != "trouve"} for y in r], "seuil": _C["seuil"], "maj": _C["maj"]})
        elif meth == "POST" and chemin == "/api/reperes/signaler":
            code, corps = signaler(c, h.corps_json() or {})
            h.envoyer(code, corps)
        elif meth == "GET" and chemin == "/api/suite":
            x = chercher(c, q)
            if not x:
                h.envoyer(200, {"trouve": False})
            elif x["genre"] == "ep":
                h.envoyer(200, {"trouve": True, "genre": "ep", "suite": suite_episode(c, x)})
            else:
                r = dict(suite_film(c, x), trouve=True)
                if "enfants" in q.get("profil", []) and sys.modules.get("tv"):      # revue-pm M-2 : profil Enfants = titres familiaux seulement (saga et suggestions)
                    ok = lambda t: sys.modules["tv"].titre_ok_enfants("movie", int(t))
                    if (r.get("saga") or {}).get("tmdb") and not ok(r["saga"]["tmdb"]):
                        r["saga"] = None
                    r["suggestions"] = [s for s in r.get("suggestions") or [] if ok(s["tmdb"])]
                h.envoyer(200, r)
        else:
            h.envoyer(404, {"erreur": "inconnu"})
    except ValueError as e:
        h.envoyer(400, {"erreur": str(e)})
    return True
