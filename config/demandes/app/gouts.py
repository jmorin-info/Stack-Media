# -*- coding: utf-8 -*-
"""gouts : moteur de goûts et suggestions « Pour toi » (18/12/2026). Module de media-demandes (stdlib seule), chargé par serveur.py.

Profil de goûts par profil (« parent », « enfants ») construit à partir de :
  - l'historique Kodi (JSON-RPC, LECTURE SEULE : lastplayed, playcount, resume = taux de complétion, épisodes vus par série, note perso),
  - « Ma liste » (favoris Kodi TMDb Helper), les demandes récentes du pool (Radarr/Sonarr, hors Trident/« Local »),
  - un léger « fond » : la répartition des genres de toute la bibliothèque Kodi (profil parent seulement).
Chaque signal est pondéré (complétion, nombre d'épisodes, note perso) et décroît dans le temps (demi-vie GOUTS_DEMI_VIE jours).
Caractéristiques retenues : genres (FR/EN normalisés), sagas TMDb, réalisateurs et acteurs principaux, mots-clés TMDb, goût « animé » (ja + Animation).
L'historique Kodi est commun aux profils (base partagée) : le profil « enfants » ne garde que les signaux Familial/Animation sans genre adulte.

Calcul (nuit, minuteur media-pour-toi.timer, ou POST /api/pour-toi/calculer) : candidats TMDb via Ombi (aucune clé TMDb personnelle) =
recommandations/similaires des titres vus, autres films des sagas, à venir, au cinéma, populaires, découverte par genre ; séries suivies
(Sonarr calendrier, sinon fiche TMDb) et nouvelles séries. AUCUNE recherche d'indexeur : la disponibilité vient du module dispo
(statuts déjà en base) ; les meilleurs candidats non vérifiés sont seulement confiés à la vérification nocturne de dispo (plafonnée).
Deux listes par profil :
  (a) « Sorties pour toi » : nouveautés et sorties à venir (cinéma FR, vidéo/numérique FR, plateformes FR ; nouveaux épisodes/saisons des séries suivies), avec date ;
  (b) « Recommandé pour toi » : titres sortis ET disponibles (statut dispo « Dispo »), note >= seuil.
Exclut le déjà-vu, le possédé (Kodi, Radarr/Sonarr) et les titres ignorés ; langue prévue selon la règle maison.
Digest ntfy hebdomadaire (media-pour-toi-digest.timer) ; « auto-demande » DÉSACTIVÉE par défaut (gouts-reglages.json).
Aucun secret n'est journalisé."""
import datetime, json, math, os, re, sqlite3, sys, threading, time, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dispo

E = os.environ
CTX = {}
DB = E.get("GOUTS_ETAT", "/data/gouts.db")
REGLAGES = E.get("GOUTS_REGLAGES", "/data/gouts-reglages.json")
PRINCIPAL = "parent"      # v102-foyer : profil principal (foyer.PROTEGES[0]), dont la bibliothèque est celle de Kodi
PROFILS = ("parent", "enfants")      # pwa-suite-20261224 : remplacé au début de chaque calcul par les profils du foyer (foyer.GOUTS)


def _cle_profil(p):
    """pwa-suite-20261224 : clé « Pour toi » du profil de données (un profil enfant autre qu'« enfants » partage les suggestions Enfants)."""
    f = sys.modules.get("foyer")
    if not f:
        return p if p in PROFILS else "parent"
    return f.cle_gouts(f.donnees("enfants" if p == "enfants" else "parent" if p not in f.TOUS else p))
DEFAUTS = {
    "_aide": "Réglages du moteur « Pour toi » (media-demandes, gouts.py). Modifiable à la main ; relu à chaque calcul. Voir GUIDE.md « Pour toi ».",
    "auto_demande": False,          # True = ajoute SEUL en surveillé les sorties à très forte affinité (profil parent)
    "auto_seuil": 85,               # affinité minimale (0-100) pour l'auto-demande
    "auto_max_semaine": 3,          # plafond glissant sur 7 jours
    "note_min": 6.5,                # « Recommandé pour toi » : note TMDb minimale
    "votes_min": 100,               # … et nombre de votes minimal (films)
    "note_min_sorties": 6.0,        # sorties déjà notées (>= votes_min votes) : note minimale
    "affinite_min_reco": 40,
    "affinite_min_sorties": 35,
    "demi_vie_jours": 120,
    "digest_nb": 5,
    "dispo_max_nuit": 40,           # candidats confiés au plus par nuit à la vérification de dispo (limites d'indexeurs)
    "graines_ignorees": ["movie:133701", "movie:10378"],   # titres à ne pas prendre comme goûts (films de test : Tears of Steel, Big Buck Bunny)
}
VERROU = threading.RLock()
CALCUL = threading.Lock()
TTL_FICHE_SORTI, TTL_FICHE_AVENIR, TTL_PLATEF = 4 * 86400, 86400, 86400
MAX_FICHES = int(E.get("GOUTS_MAX_FICHES", "450"))      # fiches TMDb (via Ombi) téléchargées au plus par calcul (le reste vient du cache)
PAUSE = float(E.get("GOUTS_PAUSE", "0.15"))
PUBLIC = E.get("DEMANDES_URL_PUBLIQUE", "http://10.0.0.10:8480").rstrip("/")
PROFIL_FILM, PROFIL_SERIE = E.get("GOUTS_PROFIL_FILM", "2160p Remux VO"), E.get("GOUTS_PROFIL_SERIE", "WEB-DL 2160p VO")

# ---------------------------------------------------------------- genres : normalisation FR/EN (Kodi mélange les deux, les séries ont des genres composés)
_G = {"action": ["Action"], "adventure": ["Aventure"], "aventure": ["Aventure"], "action & adventure": ["Action", "Aventure"], "animation": ["Animation"],
      "anime": ["Animation"], "comedy": ["Comédie"], "comédie": ["Comédie"], "comedie": ["Comédie"], "crime": ["Crime"], "documentary": ["Documentaire"],
      "documentaire": ["Documentaire"], "drama": ["Drame"], "drame": ["Drame"], "family": ["Familial"], "familial": ["Familial"], "kids": ["Familial"],
      "enfants": ["Familial"], "fantasy": ["Fantastique"], "fantastique": ["Fantastique"], "history": ["Histoire"], "histoire": ["Histoire"],
      "horror": ["Horreur"], "horreur": ["Horreur"], "music": ["Musique"], "musique": ["Musique"], "mystery": ["Mystère"], "mystère": ["Mystère"],
      "mystere": ["Mystère"], "romance": ["Romance"], "science fiction": ["Science-Fiction"], "science-fiction": ["Science-Fiction"],
      "sci-fi & fantasy": ["Science-Fiction", "Fantastique"], "science-fiction & fantastique": ["Science-Fiction", "Fantastique"],
      "tv movie": ["Téléfilm"], "téléfilm": ["Téléfilm"], "thriller": ["Thriller"], "war": ["Guerre"], "guerre": ["Guerre"],
      "war & politics": ["Guerre"], "guerre & politique": ["Guerre"], "western": ["Western"], "reality": ["Télé-réalité"], "réalité": ["Télé-réalité"],
      "soap": ["Feuilleton"], "feuilleton": ["Feuilleton"], "talk": ["Talk-show"], "news": ["Information"], "informations": ["Information"]}
GENRE_ID = {"Action": 28, "Aventure": 12, "Animation": 16, "Comédie": 35, "Crime": 80, "Documentaire": 99, "Drame": 18, "Familial": 10751,
            "Fantastique": 14, "Histoire": 36, "Horreur": 27, "Musique": 10402, "Mystère": 9648, "Romance": 10749, "Science-Fiction": 878,
            "Téléfilm": 10770, "Thriller": 53, "Guerre": 10752, "Western": 37}
ADULTES = {"Horreur", "Thriller", "Crime", "Guerre"}
MOTS_ADULTES = {"adult animation", "adult humor", "sex", "sexuality", "nudity", "gore", "erotic", "drugs", "violence"}
ENFANTS_DEFAUT = {"Animation": 0.35, "Familial": 0.35, "Comédie": 0.15, "Aventure": 0.15}
REGLE = {"vo": "VO + sous-titres FR", "fr": "VF (film français)", "anime": "Japonais + sous-titres FR", "dessin_anime": "MULTi (VF + VO)"}
CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯]")


def genres_canon(liste):
    out = []
    for g in liste or []:
        for x in _G.get(str(g).strip().lower(), [str(g).strip()] if g else []):
            if x and x not in out:
                out.append(x)
    return out


def log(m):
    CTX["log"]("gouts : " + m) if CTX.get("log") else print("gouts : " + m, flush=True)


class Erreur(Exception):
    pass


def init(ctx):
    CTX.update(ctx)
    db().close()
    reglages()
    log("module prêt (profils : %s)" % ", ".join(PROFILS))


# ---------------------------------------------------------------- état
def db():
    c = sqlite3.connect(DB, timeout=20)
    c.executescript("""CREATE TABLE IF NOT EXISTS fiche (cle TEXT PRIMARY KEY, maj INTEGER, json TEXT);
        CREATE TABLE IF NOT EXISTS resultat (profil TEXT PRIMARY KEY, maj INTEGER, json TEXT);
        CREATE TABLE IF NOT EXISTS ignore (profil TEXT, cle TEXT, quand INTEGER, PRIMARY KEY (profil, cle));
        CREATE TABLE IF NOT EXISTS ajout (quand INTEGER, cle TEXT, titre TEXT, origine TEXT);
        CREATE TABLE IF NOT EXISTS digest (id TEXT PRIMARY KEY, quand INTEGER, json TEXT);
        CREATE TABLE IF NOT EXISTS journal (quand INTEGER, texte TEXT);""")
    return c


def journaliser(texte):
    with VERROU, db() as c:
        c.execute("INSERT INTO journal VALUES (?,?)", (int(time.time()), texte[:400]))
        c.execute("DELETE FROM journal WHERE quand < ?", (int(time.time()) - 60 * 86400,))
    log(texte[:200])


def reglages():
    try:
        r = json.load(open(REGLAGES, encoding="utf-8"))
        if not isinstance(r, dict):
            raise ValueError
    except FileNotFoundError:
        r = {}
        try:
            with open(REGLAGES, "w", encoding="utf-8") as f:
                json.dump(DEFAUTS, f, ensure_ascii=False, indent=1)
        except OSError:
            pass
    except (OSError, ValueError):
        log("réglages illisibles : valeurs par défaut")
        r = {}
    return dict(DEFAUTS, **{k: v for k, v in r.items() if k in DEFAUTS})


def fiche_lire(cle, ttl):
    with VERROU, db() as c:
        r = c.execute("SELECT maj, json FROM fiche WHERE cle=?", (cle,)).fetchone()
    if not r or (ttl and time.time() - r[0] > ttl):
        return None
    return json.loads(r[1])


def fiche_ecrire(cle, d):
    with VERROU, db() as c:
        c.execute("INSERT OR REPLACE INTO fiche VALUES (?,?,?)", (cle, int(time.time()), json.dumps(d, ensure_ascii=False)))


def ignores(profil):
    with VERROU, db() as c:
        return {r[0] for r in c.execute("SELECT cle FROM ignore WHERE profil=?", (profil,))}


# ---------------------------------------------------------------- dates
def jour(s):
    return dispo.jour(s)


def auj():
    return datetime.date.today()


def court(d):
    return dispo.court(d)


def age_jours(s):
    d = jour(s)
    return max(0, (auj() - d).days) if d else 365


def decroissance(jours, demi_vie):
    return 0.5 ** (jours / float(demi_vie or 120))


# ---------------------------------------------------------------- fiches TMDb (via Ombi), en cache dans gouts.db
_BUDGET = {"n": 0}


def _ombi(chemin, corps=None):
    if _BUDGET["n"] >= MAX_FICHES:
        raise Erreur("budget de fiches atteint")
    _BUDGET["n"] += 1
    time.sleep(PAUSE)
    return dispo.ombi(chemin, corps)


def youtube(det):
    vids = [v for v in ((det.get("videos") or {}).get("results") or []) if v.get("site") == "YouTube" and v.get("key")]
    vids.sort(key=lambda v: (v.get("type") != "Trailer", v.get("iso_639_1") != "fr"))
    return vids[0]["key"] if vids else (det.get("trailer") or None)


def titre_lisible(titre, orig):
    if titre and CJK.search(titre) and orig and not CJK.search(orig):
        return orig, True
    return titre, bool(titre and CJK.search(titre))


def fiche_film(tmdb, cache_seul=False):
    cle = "movie:%d" % tmdb
    f = fiche_lire(cle, 0)
    if f:
        ttl = TTL_FICHE_AVENIR if (jour(f.get("sortie")) or auj()) >= auj() - datetime.timedelta(days=60) else TTL_FICHE_SORTI
        if cache_seul or time.time() - f.get("_maj", 0) < ttl:
            return f
    if cache_seul:
        return None
    try:
        det = _ombi("/api/v2/Search/movie/%d" % tmdb)
    except dispo.Erreur as e:
        if f:
            return f
        raise Erreur(str(e))
    if not det or not det.get("title"):
        raise Erreur("film %d introuvable" % tmdb)
    titre, sans_trad = titre_lisible(det.get("title"), det.get("originalTitle"))
    cr = det.get("credits") or {}
    col = det.get("belongsToCollection") or {}
    f = {"type": "movie", "tmdb": tmdb, "titre": titre, "titre_orig": det.get("originalTitle"), "sans_trad": sans_trad,
         "langue": det.get("originalLanguage") or "", "genres": genres_canon(g.get("name") for g in det.get("genres") or []),
         "poster": dispo.poster_tmdb(det.get("posterPath")), "fanart": dispo.poster_tmdb(det.get("backdropPath"), True),
         "resume": (det.get("overview") or "")[:500], "note": round(det.get("voteAverage") or 0, 1), "votes": det.get("voteCount") or 0,
         "pop": round(det.get("popularity") or 0, 1), "statut_tmdb": det.get("status"), "sortie": (det.get("releaseDate") or "")[:10] or None,
         "imdb": det.get("imdbId"), "adulte": bool(det.get("adult")),
         "saga": {"id": int(col["id"]), "nom": col.get("name")} if col.get("id") else None,
         "realisateurs": [c.get("name") for c in cr.get("crew") or [] if c.get("job") == "Director"][:3],
         "acteurs": [c.get("name") for c in sorted(cr.get("cast") or [], key=lambda c: c.get("order", 99))[:6]],
         "mots": [k.get("name") for k in ((det.get("keywords") or {}).get("keywordsValue") or [])][:25],
         "youtube": youtube(det), "_maj": int(time.time()),
         "pays": list(dict.fromkeys(c.get("origin_country") for c in (det.get("productionCompanies") or [])[:3] if c.get("origin_country"))),    # notes-20261222
         "duree": det.get("runtime") or None}
    f["annee"] = int(f["sortie"][:4]) if f["sortie"] else None
    f.update(dispo.dates_film(det))
    reco = []
    for k in ("recommendations", "similar"):
        for i, r in enumerate(((det.get(k) or {}).get("results") or [])[:20]):
            if r.get("id"):
                reco.append({"tmdb": r["id"], "rang": i, "src": k, "titre": r.get("title"), "sortie": (r.get("release_date") or "")[:10] or None,
                             "langue": r.get("original_language"), "note": round(r.get("vote_average") or 0, 1), "votes": r.get("vote_count") or 0,
                             "pop": round(r.get("popularity") or 0, 1), "genres": [dispo.GENRES_FILM.get(g, "") for g in r.get("genre_ids") or []]})
    f["reco"] = reco
    fiche_ecrire(cle, f)
    return f


def fiche_serie(tmdb, cache_seul=False):
    cle = "tv:%d" % tmdb
    f = fiche_lire(cle, 0)
    if f and (cache_seul or time.time() - f.get("_maj", 0) < TTL_FICHE_AVENIR):
        return f
    if cache_seul:
        return None
    try:
        det = _ombi("/api/v2/Search/tv/moviedb/%d" % tmdb) or {}
    except dispo.Erreur as e:
        if f:
            return f
        raise Erreur(str(e))
    if not det.get("title"):
        raise Erreur("série %d introuvable" % tmdb)
    pays = ((det.get("network") or {}).get("country") or "").upper()
    dm = dispo.lire("meta", cle, 0) or {}
    langue = dm.get("langue") or {"JP": "ja", "FR": "fr", "KR": "ko", "ES": "es", "DE": "de", "IT": "it"}.get(pays, "en")
    eps = []
    for s in det.get("seasonRequests") or []:
        for e in s.get("episodes") or []:
            d = jour(e.get("airDate"))
            if d and s.get("seasonNumber"):
                eps.append((d.isoformat(), s["seasonNumber"], e.get("episodeNumber") or 0))
    eps.sort()
    premiere = jour(det.get("firstAired"))
    imgs = det.get("images") or {}
    titre, sans_trad = titre_lisible(det.get("title"), dm.get("titre_orig"))
    f = {"type": "tv", "tmdb": tmdb, "titre": titre, "titre_orig": dm.get("titre_orig") or det.get("title"), "sans_trad": sans_trad, "langue": langue,
         "genres": genres_canon(g.get("name") for g in det.get("genres") or []), "poster": dm.get("poster") or "",
         "fanart": dm.get("fanart") or dispo.poster_tmdb(det.get("banner"), True), "resume": (det.get("overview") or "")[:500],
         "note": round(float(det.get("rating") or 0), 1), "votes": dm.get("votes") or 0, "pop": 0, "statut_tmdb": det.get("status"),
         "sortie": premiere.isoformat() if premiere else None, "annee": premiere.year if premiere else None, "reseau": (det.get("network") or {}).get("name"),
         "acteurs": [c.get("person") for c in (det.get("cast") or [])[:6] if c.get("person")], "realisateurs": [],
         "mots": [k.get("name") for k in ((det.get("keywords") or {}).get("keywordsValue") or [])][:25], "saga": None, "adulte": False,
         "certification": det.get("certification"), "youtube": det.get("trailer"), "episodes": eps[-80:], "tvdb": det.get("theTvDbId"),
         "_maj": int(time.time()), "pays": [pays] if pays else [], "duree": det.get("runtime") or None}
    if not f["poster"] and imgs.get("original"):
        f["poster"] = dispo.poster_tmdb(imgs["original"]) if str(imgs["original"]).startswith("/") else imgs["original"]
    a = auj().isoformat()
    f["prochain"] = next((d for d, s, e in eps if d >= a), None)
    fiche_ecrire(cle, f)
    return f


def fiche(genre, tmdb, cache_seul=False):
    return fiche_film(tmdb, cache_seul) if genre == "movie" else fiche_serie(tmdb, cache_seul)


def plateformes(genre, tmdb, cache_seul=False):
    """Plateformes de streaming FR (TMDb via Ombi). cache_seul : jamais de requête (affichage)."""
    cle = "plat:%s:%d" % (genre, tmdb)
    f = fiche_lire(cle, 0 if cache_seul else TTL_PLATEF)
    if f is not None:
        return f.get("p", [])
    if cache_seul:
        return []
    time.sleep(PAUSE)
    try:
        r = dispo.ombi("/api/v2/Search/stream/%s/%d" % ("movie" if genre == "movie" else "tv", tmdb)) or []
        p = []
        for x in sorted(r, key=lambda x: x.get("order", 99)):
            n = re.sub(r"\s+(Standard with Ads|with Ads|Basic with Ads|Amazon Channel|Apple TV Channel|Premium)$", "", x.get("streamingProvider") or "", flags=re.I).strip()
            n = re.sub(r"\s*\+$", " Plus", n).strip()
            if n and n.lower() not in {y.lower() for y in p}:
                p.append(n)
        p = p[:4]
    except dispo.Erreur:
        return []
    fiche_ecrire(cle, {"p": p})
    return p


# ---------------------------------------------------------------- signaux (Kodi en lecture seule, favoris, demandes du pool)
def _kodi(m, p=None):
    try:
        return CTX["kodi"](m, p) or {}
    except Exception as e:
        log("Kodi %s : %s" % (m, e))
        return None


def favoris():
    r = _kodi("Favourites.GetFavourites", {"properties": ["path", "windowparameter"]})
    out = []
    for f in (r or {}).get("favourites") or []:
        texte = " ".join(str(f.get(k, "")) for k in ("path", "windowparameter"))
        m = re.search(r"plugin://plugin\.video\.themoviedb\.helper/[^\"'\s)]+", texte)
        if not m:
            continue
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(m.group(0)).query)
        t, g = (q.get("tmdb_id") or [""])[0], (q.get("tmdb_type") or [""])[0]
        if t.isdigit() and g in ("movie", "tv"):
            out.append((g, int(t), f.get("title") or ""))
    # « Ma liste » de la page web 8480 (19/12/2026, data/ma-liste.json, profil parent) : même poids que les favoris Kodi
    try:
        with open(os.path.join(os.path.dirname(DB), "ma-liste.json"), encoding="utf-8") as fh:
            web = json.load(fh).get("parent") or []
        deja = {(g, t) for g, t, _ in out}
        out += [(x["type"], int(x["tmdb"]), ((dispo.lire("meta", "%s:%d" % (x["type"], int(x["tmdb"])), 0) or {}).get("titre") or "")) for x in web if x.get("type") in ("movie", "tv") and (x["type"], int(x["tmdb"])) not in deja]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return out


def historique():
    """-> (signaux {cle: dict}, vus {cle}, possedes {cle}, genres_bib {genre: n}, kodi_ok)"""
    sig, vus, poss, gbib = {}, set(), set(), {}
    ok = True
    r = _kodi("VideoLibrary.GetMovies", {"properties": ["uniqueid", "playcount", "lastplayed", "resume", "genre", "userrating"]})
    if r is None:
        ok = False
    for x in (r or {}).get("movies") or []:
        t = str((x.get("uniqueid") or {}).get("tmdb") or "")
        for g in genres_canon(x.get("genre")):
            gbib[g] = gbib.get(g, 0) + 1
        if not t.isdigit():
            continue
        cle = "movie:" + t
        poss.add(cle)
        res = x.get("resume") or {}
        if not (x.get("playcount") or x.get("lastplayed")):
            continue
        vus.add(cle)
        if x.get("playcount"):
            comp, raison = 1.0, "vu"
        elif res.get("total"):
            comp, raison = min(1.0, res.get("position", 0) / res["total"]), "commencé"
        else:
            comp, raison = 0.0, "lancé"
        poids = 0.35 + 0.65 * comp if raison != "lancé" else 0.2      # « lancé » = arrêté avant 5 % (essai, bande-annonce) : signal faible
        if x.get("userrating"):
            poids *= 0.5 + x["userrating"] / 10.0
        sig[cle] = {"cle": cle, "type": "movie", "tmdb": int(t), "titre": x.get("label"), "poids": poids, "date": x.get("lastplayed"),
                    "raison": "%s (%d %%)" % (raison, round(comp * 100)) if raison == "commencé" else raison}
    sh = _kodi("VideoLibrary.GetTVShows", {"properties": ["uniqueid", "genre", "watchedepisodes", "episode", "lastplayed"]})
    ids = {}
    for s in (sh or {}).get("tvshows") or []:
        t = str((s.get("uniqueid") or {}).get("tmdb") or "")
        if t.isdigit():
            ids[s["tvshowid"]] = (int(t), s.get("label"), s.get("episode") or 0)
            poss.add("tv:" + t)
    ep = _kodi("VideoLibrary.GetEpisodes", {"properties": ["tvshowid", "playcount", "lastplayed", "resume"],
                                           "filter": {"field": "lastplayed", "operator": "greaterthan", "value": "2000-01-01"}})
    par_serie = {}
    for e in (ep or {}).get("episodes") or []:
        d = par_serie.setdefault(e.get("tvshowid"), {"vus": 0, "entames": 0, "date": ""})
        d["entames"] += 1
        res = e.get("resume") or {}
        if e.get("playcount") or (res.get("total") and res.get("position", 0) / res["total"] > 0.85):
            d["vus"] += 1
        d["date"] = max(d["date"], e.get("lastplayed") or "")
    for sid, d in par_serie.items():
        if sid not in ids:
            continue
        t, nom, _ = ids[sid]
        cle = "tv:%d" % t
        vus.add(cle)
        sig[cle] = {"cle": cle, "type": "tv", "tmdb": t, "titre": nom, "poids": min(1.6, 0.4 + 0.2 * d["vus"] + 0.08 * (d["entames"] - d["vus"])),
                    "date": d["date"], "raison": "%d épisode(s) vu(s)" % d["vus"] if d["vus"] else "%d épisode(s) commencé(s)" % d["entames"], "suivie": True}
    for g, t, nom in favoris():
        cle = "%s:%d" % (g, t)
        e = sig.setdefault(cle, {"cle": cle, "type": g, "tmdb": t, "titre": nom, "poids": 0, "date": None, "raison": ""})
        e["poids"] += 1.2
        e["raison"] = (e["raison"] + " + " if e["raison"] else "") + "Ma liste"
        e["favori"] = True
        if g == "tv":
            e["suivie"] = True
    return sig, vus, poss, gbib, ok


def demandes_pool():
    """Titres ajoutés au pool AllDebrid (Radarr/Sonarr, hors Trident / profil Local) depuis 120 jours : demandes TV, Ombi, Ma liste."""
    out = []
    for genre in ("movie", "tv"):
        try:
            titres = dispo.titres_arr(genre)
        except Exception:
            titres = []
        racine = "/data/library/movies/" if genre == "movie" else "/data/library/tv/"
        for t in titres:
            if not t.get("tmdbId") or not (str(t.get("path") or "") + "/").startswith(racine):
                continue
            out.append({"cle": "%s:%d" % (genre, t["tmdbId"]), "type": genre, "tmdb": t["tmdbId"], "titre": t.get("title"), "date": t.get("added"),
                        "surveille": bool(t.get("monitored"))})
    return out


def possedes_arr():
    """{cle: titre Radarr/Sonarr} (tout : pool et Trident)."""
    out = {}
    for genre in ("movie", "tv"):
        try:
            for t in dispo.titres_arr(genre):
                if t.get("tmdbId"):
                    out["%s:%d" % (genre, t["tmdbId"])] = t
        except Exception:
            pass
    return out


def est_enfant(f):
    """Familial, ou animation non japonaise, sans genre adulte. (Ombi n'expose pas la classification FR : null partout, vérifié le 18/12/2026.)"""
    g = set(f.get("genres") or [])
    if {str(m).lower() for m in f.get("mots") or []} & MOTS_ADULTES:
        return False                        # animation pour adultes (Les Simpson, South Park…) : mots-clés TMDb
    return ("Familial" in g or ("Animation" in g and f.get("langue") != "ja")) and not (g & ADULTES) and not f.get("adulte")


def est_anime(f):
    return f.get("langue") == "ja" and "Animation" in (f.get("genres") or [])


# ---------------------------------------------------------------- profils
def vus_communs(profil="parent", entames=False):
    """{"movie:<tmdb>" | "tv:<tmdb>"} vraiment vus par ce profil (data/fonctions/vus/<profil>.json, calcul de la station) ; None si le fichier manque."""
    try:
        with open(os.path.join(os.path.dirname(DB), "fonctions", "vus", "%s.json" % profil), encoding="utf-8") as f:
            d = json.load(f)
        vus = {"movie:%s" % x.get("tmdb") for x in d["films"]} | {"tv:%s" % x.get("tmdb") for x in d["series"] if x.get("vus")}
        if not entames:      # « regardé » (verbe) ne se dit que d'un titre vu ; les séries entamées servent seulement à ne pas les reproposer
            return vus
        return vus | {"tv:%s" % e.get("tmdb") for e in d.get("entames") or [] if isinstance(e, dict) and e.get("genre") == "tv" and e.get("tmdb")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def vus_profil(p, vus_kodi, principal):
    """v102-foyer : ce que CE profil a vu. Le profil principal garde l'union (Kodi est sa bibliothèque : rien de perdu) ; un autre profil n'a que ses
    propres « vus » : les vus de Kodi ne lui sont PAS attribués. Fichier des vus absent ou illisible : repli sur Kodi, signalé, jamais présenté comme une mesure.
    -> (ensemble, mesure)"""
    vc = vus_communs(p, entames=True)      # + séries entamées par CE profil (absentes de series[] parfois)
    if vc is None:
        return set(vus_kodi), False
    return (set(vus_kodi) | vc if principal else vc), True


def verbe(s, vus):
    """Ce qu'on peut dire d'un titre non noté (pwa-verif-20261226) : « regardé » seulement s'il est vu ; None : rien de vrai à dire."""
    r = s.get("raison") or ""
    if s.get("cle") in vus if vus is not None else re.match(r"vu\b|\d+ épisode\(s\) vu", r):
        return "regardé"
    if "commencé" in r:
        return "commencé"
    return "mis dans ta liste" if s.get("favori") else "demandé" if "demandé" in r else None


def construire_profils(R):
    sig, vus, poss, gbib, kodi_ok = historique()
    for d in demandes_pool():
        e = sig.setdefault(d["cle"], dict(d, poids=0, raison=""))
        e["poids"] += 0.7
        e["date"] = max(str(e.get("date") or ""), str(d.get("date") or "")) or None
        e["raison"] = (e["raison"] + " + " if e["raison"] else "") + "demandé"
        e["demande"] = True
        if d["type"] == "tv" and d.get("surveille"):
            e["suivie"] = True
    for cle in R.get("graines_ignorees") or []:
        sig.pop(cle, None)
    graines = []
    for cle, s in sig.items():
        try:
            f = fiche(s["type"], s["tmdb"])
        except Erreur as e:
            log("graine %s : %s" % (cle, e))
            continue
        age = age_jours(s.get("date")) if not s.get("favori") else 0
        s["poids_final"] = min(2.0, s["poids"]) * decroissance(age, R["demi_vie_jours"])
        s["fiche"] = f
        graines.append(s)
    # notes-20261222 : notes personnelles (Je n'aime pas / J'aime / J'adore) : elles pèsent sur les genres, réalisateurs, acteurs, langues et pays,
    # en plus de l'historique. Un titre noté sans avoir été regardé ici (vu ailleurs) devient une graine.
    NO = sys.modules.get("notes")
    notes_p = {p: (NO.toutes(p) if NO else {}) for p in PROFILS}
    deja = {g["cle"] for g in graines}
    for p in PROFILS:
        for (gt, tm), n in notes_p[p].items():
            cle = "%s:%d" % (gt, tm)
            if cle in deja:
                continue
            try:
                f = fiche(gt, tm)
            except Erreur as e:
                log("graine notée %s : %s" % (cle, e))
                continue
            deja.add(cle)
            graines.append({"cle": cle, "type": gt, "tmdb": tm, "titre": f.get("titre"), "poids": 1.0, "poids_final": 1.0, "date": None, "raison": "noté", "fiche": f})
    profils = {}
    COEF_NOTE = {3: 0.8, 4: 1.4, 5: 2.0}
    for p in PROFILS:
        vus_c = vus_communs(p)      # v102-foyer : « regardé » selon les vus de CE profil (None : repli sur la raison du titre, comme avant)
        P = {"genres": {}, "personnes": {}, "sagas": {}, "mots": {}, "anime": 0.0, "graines": [], "masse": 0.0,
             "rejets": {"genres": {}, "personnes": {}, "langues": {}, "pays": {}}, "langues": {}, "pays": {}, "verbes": {}}
        for s in graines:
            f = s["fiche"]
            enfant = est_enfant(f)
            if p == "enfants" and not enfant:
                continue
            if p not in ("parent", "enfants") and (s["type"], s["tmdb"]) not in notes_p[p]:
                continue      # pwa-suite-20261224 : l'historique de la TV et les demandes d'avant sont à Parent ; un autre profil part de ses notes
            w = s["poids_final"] * (0.5 if (p == "parent" and enfant and not s.get("favori")) else 1.0)
            etoiles = (notes_p[p].get((s["type"], s["tmdb"])) or {}).get("etoiles", 0)
            if etoiles and etoiles <= 2:
                # « Je n'aime pas » : le titre ne nourrit plus les goûts ; ses genres, personnes, langue et pays pèsent en négatif (jamais de suppression)
                rj, pj = P["rejets"], (1.5 if etoiles == 1 else 1.0)
                gs = f.get("genres") or []
                for g in gs:
                    rj["genres"][g] = rj["genres"].get(g, 0) + pj / math.sqrt(max(1, len(gs)))
                for n in f.get("realisateurs") or []:
                    rj["personnes"][n] = rj["personnes"].get(n, 0) + 1.5 * pj
                for n in (f.get("acteurs") or [])[:5]:
                    rj["personnes"][n] = rj["personnes"].get(n, 0) + 0.6 * pj
                if f.get("langue"):
                    rj["langues"][f["langue"]] = rj["langues"].get(f["langue"], 0) + pj
                for n in f.get("pays") or []:
                    rj["pays"][n] = rj["pays"].get(n, 0) + pj
                continue
            if not etoiles and verbe(s, vus_c):
                P["verbes"].setdefault(f.get("titre"), verbe(s, vus_c))   # pwa-suite-20261224 (cohérence, constat 4) : demandé ou mis dans la liste n'est pas « regardé »
            if etoiles:
                w = max(w, 0.8) * COEF_NOTE.get(etoiles, 1.0)
                P["verbes"][f.get("titre")] = "adoré" if etoiles == 5 else "aimé" if etoiles == 4 else "regardé"
                if etoiles >= 4:
                    if f.get("langue"):
                        P["langues"][f["langue"]] = P["langues"].get(f["langue"], 0) + w
                    for n in f.get("pays") or []:
                        P["pays"][n] = P["pays"].get(n, 0) + w
            if w <= 0.01:
                continue
            P["masse"] += w
            gs = f.get("genres") or []
            for g in gs:
                P["genres"][g] = P["genres"].get(g, 0) + w / math.sqrt(len(gs))
            for n in f.get("realisateurs") or []:
                P["personnes"][n] = P["personnes"].get(n, 0) + 1.5 * w
            for n in (f.get("acteurs") or [])[:5]:
                P["personnes"][n] = P["personnes"].get(n, 0) + w
            if f.get("saga"):
                P["sagas"][str(f["saga"]["id"])] = P["sagas"].get(str(f["saga"]["id"]), 0) + w
            for k in f.get("mots") or []:
                P["mots"][k] = P["mots"].get(k, 0) + w
            if est_anime(f):
                P["anime"] += w
            P["graines"].append({"cle": s["cle"], "titre": f.get("titre"), "poids": round(w, 2), "raison": s.get("raison"), "suivie": bool(s.get("suivie")),
                                 "type": s["type"], "tmdb": s["tmdb"]})
        # fond : genres de la bibliothèque (parent) ou défaut enfants, 15 à 35 % de la masse
        if p == "parent" and gbib:
            tot = float(sum(gbib.values()))
            fond = 0.15 * max(P["masse"], 1.0)
            for g, n in gbib.items():
                P["genres"][g] = P["genres"].get(g, 0) + fond * n / tot
        elif p == "enfants":
            fond = 0.35 * max(P["masse"], 1.0)
            for g, v in ENFANTS_DEFAUT.items():
                P["genres"][g] = P["genres"].get(g, 0) + fond * v
        tot = sum(P["genres"].values()) or 1.0
        P["genres"] = {g: v / tot for g, v in P["genres"].items()}
        P["anime"] = P["anime"] / P["masse"] if P["masse"] else 0.0
        for nom_ in ("langues", "pays"):
            tl = sum(P[nom_].values()) or 1.0
            P[nom_] = {k: v / tl for k, v in P[nom_].items()}
        P["graines"].sort(key=lambda x: -x["poids"])
        profils[p] = P
    return profils, graines, vus, poss, kodi_ok


def resume_profil(P):
    top = lambda d, n: [k for k, _ in sorted(d.items(), key=lambda kv: -kv[1])[:n]]
    return {"genres": [(g, round(v * 100)) for g, v in sorted(P["genres"].items(), key=lambda kv: -kv[1])[:6]], "sagas": len(P["sagas"]),
            "personnes": top(P["personnes"], 6), "mots": top(P["mots"], 8), "anime_pct": round(P["anime"] * 100),
            "graines": [(g["titre"], g["poids"], g["raison"]) for g in P["graines"][:15]], "nb_graines": len(P["graines"])}


# ---------------------------------------------------------------- affinité
def affinite(P, f, liens):
    """-> (0..100, raisons)"""
    gs = [g for g in (f.get("genres") or []) if g]
    if not gs:
        return 0, []
    vals = sorted(P["genres"].values(), reverse=True)
    meilleur = sum(vals[:len(gs)]) or 1.0
    g_sc = min(1.0, sum(P["genres"].get(g, 0) for g in gs) / meilleur)
    raisons = []
    saga = 1.0 if f.get("saga") and str(f["saga"]["id"]) in P["sagas"] else 0.0
    if saga:
        raisons.append("Saga « %s »" % (re.sub(r"\s*[-–:]\s*(la )?saga$", "", str(f["saga"]["nom"]), flags=re.I) or f["saga"]["nom"]))   # vague3-audit : « Saga « Jumanji - Saga » »
    reco = min(1.0, sum(v for _, v in liens))
    if liens:
        meilleurs = sorted(liens, key=lambda kv: -kv[1])[:2]
        verbes = P.get("verbes") or {}
        aimes = [t for t, _ in meilleurs if verbes.get(t) in ("adoré", "aimé")]
        if aimes:      # notes-20261222 : « Parce que tu as adoré Arrival » passe avant « regardé »
            raisons.append("Parce que tu as %s « %s »" % (verbes[aimes[0]], aimes[0]))
        else:   # pwa-suite-20261224 : la raison n'est écrite que si elle est vraie (vu = vu ; seulement demandé = « demandé »)
            v0 = next((verbes[t] for t, _ in meilleurs if verbes.get(t)), None)
            memes = [t for t, _ in meilleurs if verbes.get(t) == v0]
            if v0:
                raisons.append("Parce que tu as %s %s" % (v0, " et ".join("« %s »" % t for t in memes)))
    p_sc, qui = 0.0, []
    for n in (f.get("realisateurs") or []):
        if n in P["personnes"]:
            p_sc += P["personnes"][n]
            qui.append(("Réalisé par %s" % n, P["personnes"][n] * 2))
    for n in (f.get("acteurs") or [])[:5]:
        if n in P["personnes"]:
            p_sc += 0.6 * P["personnes"][n]
            qui.append(("Avec %s" % n, P["personnes"][n]))
    p_sc = min(1.0, p_sc / 1.5)
    if qui:
        raisons.append(sorted(qui, key=lambda x: -x[1])[0][0])
    m_sc = min(1.0, sum(P["mots"].get(k, 0) for k in f.get("mots") or []) / 3.0)
    if f.get("votes", 0) >= 50 and f.get("note"):
        q_sc = max(0.0, min(1.0, (f["note"] - 5.5) / 3.0))
    else:
        q_sc = max(0.0, min(1.0, math.log10((f.get("pop") or 0) + 1) / 3.0))
    a = 0.32 * g_sc + 0.22 * saga + 0.16 * reco + 0.10 * p_sc + 0.10 * m_sc + 0.10 * q_sc
    # notes-20261222 : langue et pays aimés (bonus), genres / personnes / langue / pays rejetés (malus)
    lg_ = (P.get("langues") or {}).get(f.get("langue"), 0.0) if f.get("langue") else 0.0
    pa_ = max([(P.get("pays") or {}).get(x, 0.0) for x in f.get("pays") or []] or [0.0])
    a *= 1.0 + 0.25 * min(1.0, lg_ * 2) + 0.15 * min(1.0, pa_ * 2)
    rj = P.get("rejets") or {}
    if rj:
        pen = sum(min(1.5, rj["genres"].get(g, 0)) for g in gs) / max(1, len(gs)) * 0.25
        pen += 0.12 * min(2.0, sum(rj["personnes"].get(n, 0) for n in list(f.get("realisateurs") or []) + list(f.get("acteurs") or [])[:5]))
        pen += 0.10 * min(1.5, rj["langues"].get(f.get("langue"), 0)) + 0.08 * min(1.5, max([rj["pays"].get(x, 0) for x in f.get("pays") or []] or [0]))
        a *= max(0.25, 1.0 - min(0.75, pen))
    if est_anime(f):
        a *= 0.5 + min(1.0, P["anime"] * 3)
    if f.get("sans_trad"):
        a *= 0.7
    top_g = [g for g in gs if P["genres"].get(g, 0) >= 0.08][:2]
    if top_g and not saga:
        raisons.append(" · ".join(top_g))
    return int(round(min(0.99, a) * 100)), raisons[:3]


def langue_prevue(f, profil):
    cat = dispo.categorie(f)
    if profil == "enfants":
        return "VF" if cat == "fr" else "MULTi / VF"
    return REGLE.get(cat, "VO + sous-titres FR")


# ---------------------------------------------------------------- événements de sortie
def evenement_film(f):
    a = auj()
    if f.get("annee") and f["annee"] < a.year - 1:
        return None                         # ressortie vidéo d'un film ancien : pas une « sortie »
    cin = jour(f.get("cin_fr")) or jour(f.get("cin_monde")) or jour(f.get("sortie"))
    vid = jour(f.get("vid_fr")) or jour(f.get("vid_monde"))
    fr = bool(f.get("cin_fr") or f.get("vid_fr"))
    mo = sys.modules.get("monde")   # pwa-suite-20261224 : date mondiale d'abord (« Sorti le 12/12 aux États-Unis · en France le 08/01 »)
    mp = mo.phrase(f.get("tmdb") or f.get("id"), a) if mo else ""
    if mp and (cin and cin >= a - datetime.timedelta(days=28) or vid and a - datetime.timedelta(days=21) <= vid <= a + datetime.timedelta(days=150)):
        return {"quoi": "video" if vid and vid <= a else "cinema", "date": (vid if vid and vid <= a else cin or vid).isoformat(), "texte": mp}
    if cin and cin > a:
        return {"quoi": "cinema", "date": cin.isoformat(), "texte": "Au cinéma le %s" % court(cin) + ("" if fr else " (date hors France)")}
    if cin and cin >= a - datetime.timedelta(days=28) and not (vid and vid <= a):
        t = "Au cinéma depuis le %s" % court(cin)
        if vid and vid > a:
            t += ", en vidéo le %s" % court(vid)
        return {"quoi": "cinema", "date": cin.isoformat(), "texte": t}
    if vid and a - datetime.timedelta(days=21) <= vid <= a + datetime.timedelta(days=150):
        return {"quoi": "video", "date": vid.isoformat(), "texte": ("En vidéo le %s" if vid > a else "Sorti en vidéo le %s") % court(vid)}
    return None


def evenement_serie(f, cal=None):
    """cal = prochain épisode Sonarr (date, saison, épisode) si connu."""
    a = auj()
    eps = [tuple(x) for x in (f.get("episodes") or [])]
    if cal:
        eps = [cal] + eps
    bas, haut = (a - datetime.timedelta(days=7)).isoformat(), (a + datetime.timedelta(days=60)).isoformat()
    proches = sorted({x for x in eps if bas <= x[0] <= haut})
    if not proches:
        p = jour(f.get("sortie"))
        if p and a - datetime.timedelta(days=30) <= p <= a + datetime.timedelta(days=150):
            return {"quoi": "serie", "date": p.isoformat(), "texte": ("Nouvelle série le %s" if p > a else "Nouvelle série depuis le %s") % court(p)}
        return None
    futur = [x for x in proches if x[0] >= a.isoformat()]
    d, s, e = (futur or proches)[0]
    dd = jour(d)
    if e == 1:
        return {"quoi": "saison", "date": d, "texte": ("Saison %d le %s" if dd >= a else "Saison %d depuis le %s") % (s, court(dd)), "saison": s}
    return {"quoi": "episode", "date": d, "texte": ("Épisode S%d · É%d le %s" if dd >= a else "Nouvel épisode S%d · É%d (%s)") % (s, e, court(dd)), "saison": s}


# ---------------------------------------------------------------- candidats
def candidats(profils, graines, R):
    """-> {cle: {"type","tmdb","liens":{profil:[(titre_graine, valeur)]},"sources":set}}"""
    C = {}

    def ajouter(genre, tmdb, source, profil=None, lien=None):
        if not tmdb:
            return
        c = C.setdefault("%s:%d" % (genre, tmdb), {"type": genre, "tmdb": int(tmdb), "liens": {p: [] for p in PROFILS}, "sources": set()})
        c["sources"].add(source)
        if lien and profil:
            c["liens"][profil].append(lien)

    poids_p = {p: {g["cle"]: g["poids"] for g in profils[p]["graines"]} for p in PROFILS}
    sagas = {}
    for s in graines:
        f = s["fiche"]
        for p in PROFILS:
            w = poids_p[p].get(s["cle"])
            if not w:
                continue
            for r in f.get("reco") or []:
                v = min(1.0, w) * (1.0 / (1 + r["rang"] / 4.0)) * (1.2 if r["src"] == "recommendations" else 0.8) * 0.5
                ajouter("movie", r["tmdb"], "reco", p, (f.get("titre"), v))
        if f.get("saga"):
            sagas[f["saga"]["id"]] = f["saga"]["nom"]
    for sid in list(sagas)[:20]:
        try:
            col = dispo.ombi("/api/v2/Search/movie/collection/%d" % sid) or {}
            for x in col.get("collection") or []:
                ajouter("movie", x.get("id"), "saga")
        except dispo.Erreur as e:
            log("saga %s : %s" % (sid, e))
    for ch, src in (("/api/v2/Search/movie/upcoming/0/100", "avenir"), ("/api/v2/Search/movie/nowplaying/0/60", "cinema"),
                    ("/api/v2/Search/movie/popular/0/60", "populaire"), ("/api/v2/Search/movie/toprated/0/40", "classique"),
                    ("/api/v2/Search/tv/popular/0/60", "populaire"), ("/api/v2/Search/tv/trending/0/40", "tendance"),
                    ("/api/v2/Search/tv/anticipated/0/40", "avenir")):
        for x in dispo.ombi_liste(ch):
            ajouter("tv" if "/tv/" in ch else "movie", x.get("id"), src)
    for p in PROFILS:
        top = [g for g, _ in sorted(profils[p]["genres"].items(), key=lambda kv: -kv[1]) if g in GENRE_ID][:3]
        if p == "enfants":
            top = ["Familial", "Animation"]
        for g in top:
            try:
                for x in dispo.ombi("/api/v2/Search/advancedSearch/movie/0/40", {"type": "movie", "genreIds": [GENRE_ID[g]]}) or []:
                    ajouter("movie", x.get("id"), "genre")
            except dispo.Erreur:
                pass
    for s in graines:                       # séries suivies (nouveaux épisodes / saisons)
        if s["type"] == "tv" and s.get("suivie"):
            ajouter("tv", s["tmdb"], "suivie")
    return C


def calendrier_sonarr():
    """{tmdb: (date, saison, épisode)} : prochain épisode (ou le plus récent de la semaine passée) des séries de Sonarr."""
    a = auj()
    out = {}
    try:
        cal = CTX["arr"]("tv", "calendar?start=%s&end=%s&includeSeries=true&unmonitored=true" % (a - datetime.timedelta(days=7), a + datetime.timedelta(days=60))) or []
    except Exception as e:
        log("calendrier Sonarr : %s" % e)
        return out
    for c in sorted(cal, key=lambda c: c.get("airDateUtc") or ""):
        t = (c.get("series") or {}).get("tmdbId")
        d = (c.get("airDate") or c.get("airDateUtc") or "")[:10]
        if not t or not d or not c.get("seasonNumber"):
            continue
        prev = out.get(t)
        if prev is None or (prev[0] < a.isoformat() <= d):
            out[t] = (d, c["seasonNumber"], c.get("episodeNumber") or 0)
    return out


# ---------------------------------------------------------------- calcul
def calculer(raison="manuel"):
    if not CALCUL.acquire(blocking=False):
        return {"ok": False, "message": "calcul déjà en cours"}
    t0 = time.time()
    _BUDGET["n"] = 0
    global PROFILS
    if sys.modules.get("foyer"):
        PROFILS = tuple(sys.modules["foyer"].GOUTS)      # pwa-suite-20261224 : figé pour tout le calcul
    try:
        R = reglages()
        profils, graines, vus, poss_kodi, kodi_ok = construire_profils(R)
        C = candidats(profils, graines, R)
        cal = calendrier_sonarr()
        arr = possedes_arr()
        suivies = {s["cle"] for s in graines if s["type"] == "tv" and s.get("suivie")}
        vus_pp = {}      # v102-foyer : « déjà vu » par profil (jamais l'union : ce que le principal a vu resterait caché aux autres)
        for p in PROFILS:
            vus_pp[p], mesure = vus_profil(p, vus, p == (sys.modules["foyer"].PROTEGES[0] if sys.modules.get("foyer") else PRINCIPAL))
            if not mesure:
                log("vus de %s non mesurés, repli Kodi" % p)
        # fiches : les candidats liés aux graines et les sagas d'abord, puis le reste (budget)
        ordre = sorted(C.items(), key=lambda kv: (-(sum(v for p in PROFILS for _, v in kv[1]["liens"][p])), "saga" not in kv[1]["sources"],
                                                    "suivie" not in kv[1]["sources"], not (kv[1]["sources"] & {"avenir", "cinema"}), "genre" not in kv[1]["sources"]))
        fiches, sans = {}, 0
        for cle, c in ordre:
            if all(cle in vus_pp[p] for p in PROFILS) and cle not in suivies:
                continue
            try:
                fiches[cle] = fiche(c["type"], c["tmdb"])
            except Erreur:
                f = fiche(c["type"], c["tmdb"], cache_seul=True)
                if f:
                    fiches[cle] = f
                else:
                    sans += 1
        resultats = {}
        a = auj()
        for p in PROFILS:
            P = profils[p]
            ign = ignores(p)
            sorties, recos = [], []
            for cle, f in fiches.items():
                c = C[cle]
                genre = c["type"]
                if cle in ign or f.get("adulte"):
                    continue
                if p == "enfants" and not est_enfant(f):
                    continue
                aff, raisons = affinite(P, f, c["liens"][p])
                suivie = cle in suivies and (p == "parent" or est_enfant(f))
                deja_vu = cle in vus_pp[p] and not suivie
                t_arr = arr.get(cle)
                possede = (cle in poss_kodi or t_arr is not None) and not suivie
                if deja_vu:
                    continue
                base = {"cle": cle, "type": genre, "tmdb": f["tmdb"], "titre": f.get("titre"), "annee": f.get("annee"), "affinite": aff,
                        "raisons": raisons, "langue_prevue": langue_prevue(f, p)}
                # (a) sorties
                ev = evenement_film(f) if genre == "movie" else evenement_serie(f, cal.get(f["tmdb"]))
                if ev and not possede:
                    seuil = R["affinite_min_sorties"] - (10 if p == "enfants" else 0)      # enfants : peu d'historique propre, profil surtout « de fond »
                    if suivie:
                        aff = max(aff, 90)
                        base.update(affinite=aff, raisons=["Tu suis cette série"] + raisons[:2])
                        etat_s = "surveille" if (t_arr and t_arr.get("monitored") and str(t_arr.get("path", "")).startswith("/data/library/tv/")) else \
                            ("trident" if t_arr else "absente")
                        base["suivi"] = etat_s
                    note_ok = not (f.get("votes", 0) >= R["votes_min"] and f.get("note", 0) < R["note_min_sorties"])
                    if ev["date"] >= (a - datetime.timedelta(days=28)).isoformat() and (suivie or (aff >= seuil and note_ok)):
                        if not (genre == "tv" and not suivie and ev["quoi"] not in ("serie",)):
                            sorties.append(dict(base, evenement=ev))
                            continue
                # (b) recommandés : sortis, note, pas possédés
                if possede or suivie or ev and ev["quoi"] in ("cinema",) and ev["date"] > a.isoformat():
                    continue
                if not dispo.doit_chercher(genre, f) if genre == "movie" else not (jour(f.get("sortie")) and jour(f["sortie"]) <= a):
                    continue
                if f.get("note", 0) < R["note_min"] or (genre == "movie" and f.get("votes", 0) < R["votes_min"]):
                    continue
                if aff < R["affinite_min_reco"] - (10 if p == "enfants" else 0):
                    continue
                recos.append(base)
            sorties.sort(key=lambda x: (-x["affinite"], x["evenement"]["date"]))
            recos.sort(key=lambda x: -x["affinite"])
            resultats[p] = {"maj": int(time.time()), "sorties": sorties[:80], "recommandes": recos[:120], "profil": resume_profil(P)}
        # vérification de disponibilité confiée à dispo (nuit 03:10, limites d'indexeurs de dispo) : meilleurs recommandés non vérifiés
        n_suivi = 0
        for p in PROFILS:
            for x in resultats[p]["recommandes"]:
                if n_suivi >= R["dispo_max_nuit"]:
                    break
                if dispo.lire_verif(x["cle"]) is None:
                    confier_dispo(x["cle"])
                    n_suivi += 1
        vus_p = set()                       # plateformes FR des premiers titres de chaque liste (pré-chargées : l'affichage ne fait aucune requête)
        for p in PROFILS:
            for x in resultats[p]["sorties"][:30] + resultats[p]["recommandes"][:40]:
                if x["cle"] not in vus_p:
                    vus_p.add(x["cle"])
                    plateformes(x["type"], x["tmdb"])
        with VERROU, db() as cdb:
            for p, r in resultats.items():
                cdb.execute("INSERT OR REPLACE INTO resultat VALUES (?,?,?)", (p, r["maj"], json.dumps(r, ensure_ascii=False)))
        _SERVI.clear()
        auto = auto_demande(R) if R.get("auto_demande") else "désactivée"
        bilan = "calcul (%s) : %d graines, %d candidats, %d fiches (%d téléchargées, %d sans fiche), parent %d sorties / %d recommandés, enfants %d / %d, %d confiés à dispo, auto-demande : %s, Kodi %s, %d s" % (
            raison, len(graines), len(C), len(fiches), _BUDGET["n"], sans, len(resultats["parent"]["sorties"]), len(resultats["parent"]["recommandes"]),
            len(resultats["enfants"]["sorties"]), len(resultats["enfants"]["recommandes"]), n_suivi, auto, "OK" if kodi_ok else "injoignable", time.time() - t0)
        journaliser(bilan)
        return {"ok": True, "message": bilan}
    except Exception as e:
        journaliser("calcul (%s) : échec %s" % (raison, e if isinstance(e, (Erreur, dispo.Erreur)) else type(e).__name__ + " " + str(e)[:120]))
        raise
    finally:
        CALCUL.release()


def confier_dispo(cle):
    """Ajoute le titre à la vérification nocturne de dispo (table suivi), sans changer la source d'un titre déjà suivi (accueil, api…)."""
    with dispo.VERROU, dispo.db() as c:
        if c.execute("UPDATE suivi SET vu=? WHERE cle=?", (int(time.time()), cle)).rowcount == 0:
            c.execute("INSERT INTO suivi VALUES (?,?,?)", (cle, int(time.time()), "gouts"))


# ---------------------------------------------------------------- service (lecture des résultats, statut de dispo à l'instant)
_SERVI = {}


def statut_item(x, f):
    genre, tmdb = x["type"], x["tmdb"]
    m = dispo.lire("meta", x["cle"], 0) or f
    try:
        loc = dispo.local(genre, tmdb)
        vf = dispo.lire_verif(x["cle"]) if not loc and dispo.doit_chercher(genre, m) else None
        return dispo.composer(genre, tmdb, m, loc, vf)
    except Exception:
        return {"code": "inconnu", "badge": "", "detail": ""}


def pourquoi(x, f, profil):
    """Une ligne qui explique la suggestion (notes-20261222) : « Parce que tu as adoré Arrival », sinon la meilleure raison du calcul, sinon les genres aimés."""
    r = [str(y) for y in (x.get("raisons") or []) if y]
    r.sort(key=lambda y: 0 if y.startswith("Parce que tu as adoré") else 1 if y.startswith("Parce que tu as aimé") else 2 if y.startswith(("Parce que", "Tu suis")) else 3)
    if r:
        return r[0]
    gs = [g for g in (f.get("genres") or [])][:2]
    if gs:
        return "Dans tes genres : " + " · ".join(gs)
    return "Bien noté (%s)" % f.get("note") if f.get("note") else "Sélection du moment"


def item_complet(x, profil, avec_plateformes):
    f = fiche(x["type"], x["tmdb"], cache_seul=True) or {}
    s = statut_item(x, f)
    it = {"type": x["type"], "tmdb": x["tmdb"], "titre": x["titre"], "annee": x.get("annee"), "poster": f.get("poster"), "fanart": f.get("fanart"),
          "resume": f.get("resume"), "note": f.get("note"), "votes": f.get("votes"), "genres": f.get("genres"), "langue": f.get("langue"), "pop": f.get("pop"),
          "sortie": f.get("sortie"), "statut": s, "affinite": x["affinite"], "raisons": x.get("raisons", []), "langue_prevue": x.get("langue_prevue"),
          "evenement": x.get("evenement"), "suivi": x.get("suivi"), "bande_annonce": {"youtube": f.get("youtube")} if f.get("youtube") else None,
          "pourquoi": pourquoi(x, f, profil), "duree": f.get("duree")}
    if avec_plateformes:
        it["plateformes"] = plateformes(x["type"], x["tmdb"], cache_seul=True)
    code = s.get("code")
    if x.get("suivi") == "surveille" or code in ("encours",):
        it["action"] = None
    elif x.get("suivi") == "trident":
        it["action"] = None
    elif code == "dispo":
        it["action"] = "demander"
    elif code == "bib":
        it["action"] = None
    else:
        it["action"] = "prevenir"
    return it


def _exclu_enfants(x):
    p = sys.modules.get("portail")
    if p is None or not hasattr(p, "exclu"):
        return False
    try:
        return p.exclu(x["type"], x["tmdb"], x.get("titre"))
    except Exception:
        return False


def pour_toi(profil="parent", section="tout", genre_type="all", limite=20):
    profil = _cle_profil(profil)
    limite = max(1, min(int(limite or 20), 80))
    cle_s = (profil, section, genre_type, limite)
    c = _SERVI.get(cle_s)
    if c and time.time() - c[0] < 60:
        return c[1]
    with VERROU, db() as cdb:
        r = cdb.execute("SELECT json FROM resultat WHERE profil=?", (profil,)).fetchone()
    if not r:
        if not CALCUL.locked():
            threading.Thread(target=calculer, args=("premier appel",), daemon=True).start()
        return {"profil": profil, "maj": None, "message": "calcul en cours, réessayer dans quelques minutes", "sorties": [], "recommandes": []}
    res = json.loads(r[0])
    ign = ignores(profil)
    if sys.modules.get("notes"):      # notes-20261222 : « Je n'aime pas » = ne plus proposer (aucune suppression)
        ign = set(ign) | sys.modules["notes"].rejetes(profil)
    out = {"profil": profil, "maj": res["maj"], "resume_profil": res.get("profil")}
    for sec in ("sorties", "recommandes"):
        if section not in ("tout", sec):
            continue
        items = []
        for x in res[sec]:
            if len(items) >= limite:
                break
            if x["cle"] in ign or (genre_type not in ("all", "") and x["type"] != genre_type):
                continue
            if profil == "enfants" and _exclu_enfants(x):
                continue                                # liste d'exclusion manuelle (data/enfants-exclusions.json, via portail)
            it = item_complet(x, profil, len(items) < 30)
            code = it["statut"].get("code")
            if sec == "recommandes" and code != "dispo":
                continue                                # « Recommandé » = sorti ET disponible (dispo)
            if sec == "sorties" and code in ("bib", "encours") and not x.get("suivi"):
                continue                                # demandé ou arrivé entre-temps
            items.append(it)
        out[sec] = items
    if section in ("sorties", "recommandes"):
        out["items"] = out[section]                     # format des rangées Kodi (plugin.video.mes.suggestions)
    _SERVI[cle_s] = (time.time(), out)
    return out


# ---------------------------------------------------------------- actions : Me prévenir / Demander / Ignorer
def profil_id(genre, nom):
    for p in CTX["arr"](genre, "qualityprofile") or []:
        if p.get("name", "").strip().lower() == nom.lower():
            return p["id"]
    raise Erreur("profil « %s » introuvable" % nom)


def ajouter_arr(genre, tmdb, action, origine):
    """Me prévenir (= surveillé, recherche seulement si déjà sorti) / Demander (= surveillé + recherche). Une recherche au plus par titre.
    -> (ok, message). Pool AllDebrid uniquement ; le profil anime/animation est corrigé ensuite par le webhook (profil_auto)."""
    f = fiche(genre, tmdb, cache_seul=True) or {}
    try:
        if genre == "movie":
            t = CTX["arr"]("movie", "movie/lookup/tmdb?tmdbId=%d" % tmdb)
            t = t[0] if isinstance(t, list) and t else t
            if not t or not t.get("title"):
                return False, "Film introuvable dans la médiathèque."
            if t.get("id"):
                return True, "« %s » est déjà dans la médiathèque (%s)." % (t["title"], "surveillé" if t.get("monitored") else "non surveillé")
            sorti = dispo.doit_chercher("movie", f) if f else True
            t.update({"qualityProfileId": profil_id("movie", PROFIL_FILM), "rootFolderPath": "/data/library/movies", "monitored": True,
                      "minimumAvailability": "released", "addOptions": {"searchForMovie": bool(sorti), "monitor": "movieOnly"}})
            CTX["arr"]("movie", "movie", "POST", t)
            nom = "%s (%s)" % (t["title"], t.get("year") or "?")
        else:
            t = CTX["arr"]("tv", "series/lookup?term=%s" % urllib.parse.quote("tmdb:%d" % tmdb)) or []
            t = t[0] if t else None
            if not t:
                return False, "Série introuvable dans la médiathèque."
            if t.get("id"):
                return True, "« %s » est déjà dans la médiathèque (%s)." % (t["title"], "surveillée" if t.get("monitored") else "non surveillée")
            premiere = jour(f.get("sortie")) if f else None
            sortie = bool(premiere and premiere <= auj())
            mode = "future" if action == "prevenir" and sortie else "all"
            t.update({"qualityProfileId": profil_id("tv", PROFIL_SERIE), "rootFolderPath": "/data/library/tv", "monitored": True, "seasonFolder": True,
                      "addOptions": {"monitor": mode, "searchForMissingEpisodes": action == "demander" and sortie, "searchForCutoffUnmetEpisodes": False}})
            CTX["arr"]("tv", "series", "POST", t)
            nom = "%s (%s)" % (t["title"], t.get("year") or "?")
    except Exception as e:
        log("demande : échec %s" % (str(e)[:160]))
        return False, "La demande n'est pas partie. Rien n'a été enregistré."
    with VERROU, db() as c:
        c.execute("INSERT INTO ajout VALUES (?,?,?,?)", (int(time.time()), "%s:%d" % (genre, tmdb), nom, origine))
    _SERVI.clear()
    journaliser("%s (%s) : %s:%d %s" % (action, origine, genre, tmdb, nom))
    if action == "demander":
        return True, "« %s » est demandé : recherche lancée, notification ntfy à l'arrivée." % nom
    return True, "« %s » est surveillé : téléchargement automatique dès sa sortie, notification ntfy à l'arrivée." % nom


def _dp_ign(p):
    f = sys.modules.get("foyer")
    if not f:
        return p if p in PROFILS else "parent"
    return f.donnees("enfants" if p == "enfants" else "parent") if p in ("parent", "enfants") or p not in f.TOUS else p


def ignorer(profil, genre, tmdb):
    with VERROU, db() as c:
        c.execute("INSERT OR REPLACE INTO ignore VALUES (?,?,?)", (_dp_ign(profil), "%s:%d" % (genre, tmdb), int(time.time())))
    _SERVI.clear()
    return True, "Ce titre ne sera plus proposé."


def auto_demande(R):
    with VERROU, db() as c:
        n = c.execute("SELECT COUNT(*) FROM ajout WHERE origine='auto' AND quand > ?", (int(time.time()) - 7 * 86400,)).fetchone()[0]
    reste = int(R["auto_max_semaine"]) - n
    faits = []
    if reste <= 0:
        return "plafond atteint (%d/7 j)" % n
    for it in pour_toi("parent", "sorties", "all", 40).get("sorties", []):
        if reste <= 0:
            break
        if it["affinite"] < R["auto_seuil"] or it.get("action") != "prevenir" or it.get("suivi"):
            continue
        ok, msg = ajouter_arr(it["type"], it["tmdb"], "prevenir", "auto")
        if ok and "déjà" not in msg:
            reste -= 1
            faits.append(it["titre"])
    if faits and CTX.get("ntfy"):
        CTX["ntfy"]("Ajouté pour toi", "Surveillé automatiquement (forte affinité) : %s." % ", ".join(faits), ["sparkles"], clic=PUBLIC + "/")
    return "%d ajout(s)" % len(faits)


# ---------------------------------------------------------------- digest ntfy hebdomadaire
def digest(simuler=False):
    R = reglages()
    a = auj()
    lot = pour_toi("parent", "sorties", "all", 60).get("sorties", [])
    lot = [x for x in lot if x.get("action") in ("prevenir", "demander") or x.get("suivi") == "surveille"]
    semaine = [x for x in lot if (a - datetime.timedelta(days=2)).isoformat() <= x["evenement"]["date"] <= (a + datetime.timedelta(days=7)).isoformat()]
    suite = [x for x in lot if x not in semaine and x["evenement"]["date"] > a.isoformat() and x["evenement"]["date"] <= (a + datetime.timedelta(days=45)).isoformat()]
    choix, n_ep = [], 0
    for x in sorted(semaine, key=lambda x: -x["affinite"]) + sorted(suite, key=lambda x: (-x["affinite"], x["evenement"]["date"])):
        if len(choix) >= int(R["digest_nb"]):
            break
        if x.get("suivi"):                  # épisodes des séries suivies : 2 au plus, pour laisser la place aux nouveautés
            if n_ep >= 2:
                continue
            n_ep += 1
        choix.append(x)
    if not choix:
        return {"ok": True, "envoye": False, "message": "aucune sortie pour toi cette semaine"}
    n_sem = len([x for x in choix if x in semaine])
    titre = ("%d sortie%s pour toi cette semaine" % (n_sem, "s" if n_sem > 1 else "")) if n_sem else "%d sorties à venir pour toi" % len(choix)
    corps = corps_digest(choix)
    did = "%s-%s" % (time.strftime("%Y%m%d%H%M"), os.urandom(3).hex())
    items = [{"type": x["type"], "tmdb": x["tmdb"], "titre": x["titre"], "texte": x["evenement"]["texte"], "action": x.get("action"),
              "poster": x.get("poster"), "langue_prevue": x.get("langue_prevue"), "raisons": x.get("raisons"), "youtube": (x.get("bande_annonce") or {}).get("youtube"),
              "suivi": x.get("suivi")} for x in choix]
    if simuler:
        return {"ok": True, "envoye": False, "titre": titre, "message": corps, "items": [i["titre"] for i in items]}
    with VERROU, db() as c:
        c.execute("INSERT INTO digest VALUES (?,?,?)", (did, int(time.time()), json.dumps(items, ensure_ascii=False)))
        c.execute("DELETE FROM digest WHERE quand < ?", (int(time.time()) - 30 * 86400,))
    nonce = os.urandom(8).hex()
    lien = lambda act: "%s/a/%s/%s" % (PUBLIC, act, CTX["fabriquer"]("digest", did, titre, nonce, act))
    actions = [{"action": "view", "label": "Choisir", "url": lien("pour-toi")}]
    if any(i["action"] == "prevenir" for i in items):
        actions.append({"action": "http", "label": "Me prévenir (tout)", "url": lien("pour-toi-tout"), "method": "POST", "clear": True})
    actions.append({"action": "view", "label": "Calendrier", "url": PUBLIC + "/#calendrier"})
    poster = next((i["poster"] for i in items if i.get("poster")), "")
    CTX["ntfy"](titre, corps, ["popcorn"], poster, actions, 3, lien("pour-toi"))
    journaliser("digest envoyé : %s (%s)" % (titre, ", ".join(i["titre"] for i in items)))
    return {"ok": True, "envoye": True, "titre": titre, "items": [i["titre"] for i in items]}


JOURS_SEM = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]


def corps_digest(choix):
    """Digest lisible (19/12/2026) : regroupé (Tes séries / Au cinéma / En vidéo / Nouvelles séries), jour de la semaine, raison courte."""
    a = auj()

    def quand(iso):
        d = jour(iso)
        if not d:
            return ""
        if d == a:
            return "aujourd'hui"
        if d == a + datetime.timedelta(days=1):
            return "demain"
        return ("%s %s" % (JOURS_SEM[d.weekday()], court(d))) if d >= a else "depuis le %s" % court(d)
    groupes = {"Tes séries": [], "Au cinéma": [], "En vidéo": [], "Nouvelles séries": []}
    for x in choix:
        ev = x["evenement"]
        hors_fr = " (date hors France)" if "hors France" in ev.get("texte", "") else ""
        raison = next((r for r in x.get("raisons") or [] if str(r).startswith(("Parce que", "Saga", "Réalisé", "Avec"))), "")
        raison = (" · " + " ".join(raison.replace("Parce que tu as regardé", "tu as vu").split())) if raison and not x.get("suivi") else ""
        if x.get("suivi") or ev.get("quoi") == "episode":
            ep = re.search(r"S\d+(?:E| · É)\d+", ev.get("texte", ""))   # vague 3 lot 12 : les deux écritures
            quoi = ep.group(0) if ep else ("saison %s" % ev["saison"]) if ev.get("saison") else "nouvel épisode"
            groupes["Tes séries"].append("• %s %s, %s" % (x["titre"], quoi, quand(ev["date"])))
        elif x["type"] == "tv":
            groupes["Nouvelles séries"].append("• %s, %s%s" % (x["titre"], quand(ev["date"]), raison))
        elif "cin" in ev.get("quoi", "") or ev.get("texte", "").startswith("Au cinéma"):
            groupes["Au cinéma"].append("• %s, %s%s%s" % (x["titre"], quand(ev["date"]), hors_fr, raison))
        else:
            groupes["En vidéo"].append("• %s, %s%s%s" % (x["titre"], quand(ev["date"]), hors_fr, raison))
    blocs = ["%s\n%s" % (k, "\n".join(v)) for k, v in groupes.items() if v]
    return "\n\n".join(blocs) + "\n\nChoisir : bande-annonce, « Me prévenir » ou « Demander » titre par titre."


def digest_items(did):
    with VERROU, db() as c:
        r = c.execute("SELECT json FROM digest WHERE id=?", (did,)).fetchone()
    return json.loads(r[0]) if r else None


# ---------------------------------------------------------------- HTTP (appelé par serveur.py : return True si la requête est traitée)
def _esc(s):
    return str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


PAGE_DIGEST = """<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark light"><title>Pour toi</title>
<style>:root{--f:#121826;--c:#1c2436;--t:#e8ecf4;--d:#9aa6bd;--a:#f5c518}@media(prefers-color-scheme:light){:root{--f:#f4f6fa;--c:#fff;--t:#141a26;--d:#5b6478}}
body{margin:0;background:var(--f);color:var(--t);font:15px/1.4 system-ui,sans-serif}main{max-width:40em;margin:0 auto;padding:16px}
.c{display:flex;gap:12px;background:var(--c);border-radius:12px;padding:10px;margin:10px 0}.c img{width:84px;height:126px;object-fit:cover;border-radius:8px;flex:none}
.d{color:var(--d);font-size:13px}button{background:var(--a);color:#111;border:0;border-radius:8px;padding:8px 12px;font-weight:600;margin:6px 6px 0 0}
a{color:var(--a)}.ok{color:#5fd38d}</style><main><h2>%s</h2>%s<p class="d">Langue prévue selon la règle maison. Rien n'est téléchargé avant la sortie.</p></main></html>"""


def page_digest(h, did, items, msg=""):
    blocs = []
    for i, x in enumerate(items):
        boutons = ""
        if x.get("action") in ("prevenir", "demander"):
            boutons = '<form method="post"><input type="hidden" name="i" value="%d"><button name="a" value="%s">%s</button></form>' % (
                i, x["action"], "Me prévenir" if x["action"] == "prevenir" else "Demander")
        elif x.get("suivi") == "surveille":
            boutons = '<span class="ok">Déjà surveillé</span>'
        ba = ' · <a href="https://www.youtube.com/watch?v=%s" target="_blank" rel="noopener">Bande-annonce</a>' % _esc(x["youtube"]) if x.get("youtube") else ""
        blocs.append('<div class="c">%s<div><b>%s</b><div class="d">%s · %s</div><div class="d">%s%s</div>%s</div></div>' % (
            '<img src="%s" alt="">' % _esc(x["poster"]) if x.get("poster") else "", _esc(x["titre"]), _esc(x["texte"]), _esc(x.get("langue_prevue")),
            _esc(" · ".join(x.get("raisons") or [])), ba, boutons))
    entete = '<p class="ok">%s</p>' % _esc(msg) if msg else ""
    h.envoyer(200, PAGE_DIGEST % ("Sorties pour toi", entete + "".join(blocs)), "text/html")


def _form(h):
    n = int(h.headers.get("Content-Length") or 0)
    if n < 0 or n > 4096:      # revue-code 29/12 (constat 19) : rfile.read(-1) lirait jusqu'à la fin du flux (fil bloqué)
        raise ValueError
    return {k: v[0] for k, v in urllib.parse.parse_qs((h.rfile.read(n) if n else b"").decode()).items()}


def _csrf_ok(h):
    host = h.headers.get("Host", "")
    org = h.headers.get("Origin")
    return h.headers.get("X-Requested-With") == "demandes" and "json" in h.headers.get("Content-Type", "") and not (org and org.split("//", 1)[-1] != host) and h.origine_ok()   # audit-securite 22/12/2026 : liste blanche + Sec-Fetch-Site


def route(h, methode, chemin):
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query)
    un = lambda k, d="": (q.get(k) or [d])[0]
    # API Kodi / scripts (jeton porteur) et page web (identifiant/mot de passe)
    if chemin in ("/api/pour-toi", "/w/pour-toi") and methode == "GET":
        if chemin.startswith("/api/") and not h.autorise_api():
            h.envoyer(401, {"erreur": "non autorisé"}); return True
        if chemin.startswith("/w/") and not h.exiger_web():
            return True
        sec = un("section", "tout")
        if sec not in ("tout", "sorties", "recommandes"):
            h.envoyer(400, {"erreur": "section : tout | sorties | recommandes"}); return True
        h.envoyer(200, pour_toi(un("profil", "parent"), sec, un("type", "all"), un("limite", "20")))
        return True
    if chemin in ("/api/pour-toi/action", "/w/pour-toi/action") and methode == "POST":
        if chemin.startswith("/api/") and not h.autorise_api():
            h.envoyer(401, {"erreur": "non autorisé"}); return True
        if chemin.startswith("/w/"):
            if not h.exiger_web():
                return True
            if not _csrf_ok(h):
                h.envoyer(403, {"ok": False, "message": "requête refusée"}); return True
        c = h.corps_json()
        genre, act = c.get("type"), c.get("action")
        if genre not in ("movie", "tv") or not str(c.get("tmdb", "")).isdigit() or act not in ("prevenir", "demander", "ignorer"):
            h.envoyer(400, {"ok": False, "message": "requête invalide (type, tmdb, action=prevenir|demander|ignorer)"}); return True
        if act == "ignorer":
            ok, msg = ignorer(c.get("profil", "parent"), genre, int(c["tmdb"]))
        elif c.get("profil") == "enfants":
            # finitions 18/12/2026 : profil Enfants = mêmes garde-fous que POST /w/action (portail.ajouter : animation / familial,
            # liste d'exclusion, profil « Animation MULTi », étiquette « enfants ») ; refus si le module portail n'est pas chargé
            p = sys.modules.get("portail")
            if p is None or not hasattr(p, "ajouter"):
                ok, msg = False, "Profil Enfants : demande impossible ici."
            else:
                try:
                    ok, msg = p.ajouter(genre, int(c["tmdb"]), act, "enfants")
                except Exception as e:
                    log("demande (enfants) : échec %s" % (str(e)[:160]))
                    ok, msg = False, "La demande n'est pas partie. Rien n'a été enregistré."
        else:
            ok, msg = ajouter_arr(genre, int(c["tmdb"]), act, "web" if chemin.startswith("/w/") else "api")
        h.envoyer(200, {"ok": ok, "message": msg}); return True
    if chemin == "/api/pour-toi/etat" and methode == "GET":
        if not h.autorise_api():
            h.envoyer(401, {"erreur": "non autorisé"}); return True
        h.envoyer(200, etat()); return True
    if chemin == "/api/pour-toi/calculer" and methode == "POST":
        if not h.autorise_api():
            h.envoyer(401, {"erreur": "non autorisé"}); return True
        c = h.corps_json()
        if c.get("attendre"):
            h.envoyer(200, calculer(c.get("raison") or "api")); return True
        threading.Thread(target=calculer, args=(c.get("raison") or "api",), daemon=True).start()
        h.envoyer(200, {"ok": True, "message": "calcul lancé en arrière-plan"}); return True
    if chemin == "/api/pour-toi/digest" and methode == "POST":
        if not h.autorise_api():
            h.envoyer(401, {"erreur": "non autorisé"}); return True
        h.envoyer(200, digest(bool(h.corps_json().get("simuler")))); return True
    m = re.fullmatch(r"/a/(pour-toi|pour-toi-tout)/([A-Za-z0-9_.\-]+)", h.path)
    if m:
        act = m.group(1)
        d, err = CTX["verifier"](act, m.group(2))
        if err:
            h.page(403, "Lien refusé", err); return True
        items = digest_items(d["i"])
        if items is None:
            h.page(410, "Lien expiré", "Cette sélection n'existe plus."); return True
        if methode == "GET":
            if act == "pour-toi-tout":
                h.page(200, "Me prévenir de tout ?", "%d titre(s)" % len(items), '<form method="post"><button style="font-size:1.2em;padding:.6em 1.2em">Me prévenir</button></form>')
                return True
            page_digest(h, d["i"], items); return True
        if act == "pour-toi-tout":
            if not CTX["consommer"](d["n"] + ":tout", act):
                h.page(409, "Déjà fait", "Ce choix a déjà été fait."); return True
            res = [ajouter_arr(x["type"], x["tmdb"], "prevenir", "ntfy")[1] for x in items if x.get("action") == "prevenir"]
            h.page(200, "C'est noté", "<br>".join(_esc(r) for r in res) or "Rien à faire."); return True
        f = _form(h)
        i = int(f.get("i", "-1")) if str(f.get("i", "")).lstrip("-").isdigit() else -1
        if not (0 <= i < len(items)) or f.get("a") not in ("prevenir", "demander"):
            h.page(400, "Requête invalide", ""); return True
        if not CTX["consommer"]("%s:%d" % (d["n"], i), act):
            page_digest(h, d["i"], items, "Déjà fait pour « %s »." % items[i]["titre"]); return True
        ok, msg = ajouter_arr(items[i]["type"], items[i]["tmdb"], f["a"], "ntfy")
        page_digest(h, d["i"], items, msg); return True
    return False


def etat():
    with VERROU, db() as c:
        res = {p: (m, len(json.loads(j)["sorties"]), len(json.loads(j)["recommandes"])) for p, m, j in c.execute("SELECT profil, maj, json FROM resultat")}
        dern = c.execute("SELECT quand, texte FROM journal ORDER BY quand DESC LIMIT 5").fetchall()
        n_aj = c.execute("SELECT COUNT(*) FROM ajout WHERE quand > ?", (int(time.time()) - 7 * 86400,)).fetchone()[0]
    return {"resultats": {p: {"maj": v[0], "sorties": v[1], "recommandes": v[2]} for p, v in res.items()}, "ajouts_7j": n_aj, "journal": dern,
            "reglages": {k: v for k, v in reglages().items() if not k.startswith("_")}}


# ---------------------------------------------------------------- ligne de commande (minuteurs : docker exec media-demandes python3 -I /app/gouts.py --calculer|--digest)
def _cli():
    import argparse
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--calculer", action="store_true")
    g.add_argument("--digest", action="store_true")
    g.add_argument("--etat", action="store_true")
    ap.add_argument("--simuler", action="store_true", help="digest : affiche sans envoyer")
    a = ap.parse_args()
    jeton = E.get("DEMANDES_API_TOKEN", "")
    if a.etat:
        chemin, corps, meth = "/api/pour-toi?section=tout&limite=5", None, "GET"
    elif a.calculer:
        chemin, corps, meth = "/api/pour-toi/calculer", {"attendre": True, "raison": "minuteur"}, "POST"
    else:
        chemin, corps, meth = "/api/pour-toi/digest", {"simuler": a.simuler}, "POST"
    r = urllib.request.Request("http://127.0.0.1:8080" + chemin, method=meth, headers={"Authorization": "Bearer " + jeton, "Content-Type": "application/json"},
                               data=json.dumps(corps).encode() if corps is not None else None)
    with urllib.request.urlopen(r, timeout=3600) as f:
        d = json.loads(f.read())
    if a.etat:
        d = {"maj": d.get("maj"), "sorties": [x["titre"] for x in d.get("sorties", [])], "recommandes": [x["titre"] for x in d.get("recommandes", [])]}
    print(json.dumps(d, ensure_ascii=False, indent=1))
    return 0 if d.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(_cli())
