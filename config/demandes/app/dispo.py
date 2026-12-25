# -*- coding: utf-8 -*-
"""dispo : disponibilité et suggestions (14/12/2026). Module de media-demandes (stdlib seule), chargé par serveur.py.

Pour un titre TMDb (film ou série) : « Dans ta médiathèque » | « Demandé / en cours (N %) » | « Disponible maintenant » |
« Sorti mais pas encore disponible » | « Au cinéma depuis le … » | « Pas encore sorti — sortie le … ».

Sources (aucune clé TMDb personnelle n'est nécessaire) :
  - TMDb via Ombi (v2 : fiches, release_dates par pays, recommandations, listes populaires), Sonarr (lookup : langue, prochaine diffusion) ;
  - médiathèque : Radarr/Sonarr (fichier, file d'attente) et bibliothèque Kodi (identifiant TMDb) ;
  - « disponible » = au moins une release CONFORME (mêmes règles de langue/qualité que le service de lecture de secours media-stream) trouvée par
    Prowlarr sur C411 ET déjà en cache AllDebrid (magnet sans tracker : le magnet de test est supprimé aussitôt, jamais ceux de Decypharr).
Limites d'indexeurs : C411 = recherches seulement (l'infohash est dans le résultat : AUCUN téléchargement de .torrent) ; TorrentLeech (pas d'infohash)
n'est interrogé qu'à la demande (fiche ouverte) avec au plus DISPO_PRISES_HEURE .torrent par heure et 3 par titre ; une recherche toutes
les DISPO_PAUSE secondes au plus, DISPO_RECH_HEURE par heure au plus ; une seule file d'attente. Résultats gardés 12 à 24 h ; pré-calcul nocturne.
Aucun secret n'est journalisé."""
import datetime, hashlib, json, os, queue, re, sqlite3, threading, time, unicodedata
import urllib.error, urllib.parse, urllib.request
import monde   # pwa-suite-20261224 : dates de sortie mondiales (/data/sorties/monde.json)
import versions_lib   # pwa-suite-20261224 (lot F) : versions allégées écartées, étiquette de langue lue après le titre

E = os.environ
CTX = {}
OMBI = E.get("OMBI_URL", "http://ombi:3579")
OMBI_ID = (E.get("MEDIA_WEB_USER", ""), E.get("MEDIA_WEB_PASSWORD", ""))
PROW = (E.get("PROWLARR_URL", "http://prowlarr:9696"), E.get("PROWLARR_API_KEY", ""))
AD_BASE, AD_KEY = E.get("ALLDEBRID_URL", "https://api.alldebrid.com"), E.get("ALLDEBRID_API_KEY", "")
DB = E.get("DISPO_ETAT", "/data/dispo.db")
SOURCES_ACCUEIL = E.get("DISPO_SOURCES_ACCUEIL", "/data/sources-accueil.json")
IDX_C411, IDX_TL = 2, 1
PAUSE = float(E.get("DISPO_PAUSE", "3.5"))
RECH_HEURE = int(E.get("DISPO_RECH_HEURE", "90"))
# 18/12/2026 (indexeurs-debit) : la passe de nuit (tâche de fond) s'arrête à 60 recherches/h : 30/h restent réservées aux demandes interactives
RECH_FOND = min(RECH_HEURE, int(E.get("DISPO_RECH_FOND", "60")))
PRISES_HEURE = int(E.get("DISPO_PRISES_HEURE", "2"))
TTL_META, TTL_OK, TTL_KO, TTL_RECO = 12 * 3600, 24 * 3600, 12 * 3600, 3 * 86400
NUIT_HEURE = E.get("DISPO_NUIT", "03:10")
NUIT_MAX = int(E.get("DISPO_NUIT_MAX", "220"))
JOURS_CINEMA_AVANT_RECHERCHE = 45
RES_MAX, GO_FILM, GO_EPISODE, GO_PACK = 2160, 35.0, 8.0, 120.0
VERROU = threading.RLock()
VERROU_PROW = threading.Lock()
_DERNIERE = [0.0]
MOIS = ["", "janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
MOIS_LONG = ["", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
LANGUES = {"fr": "French", "ja": "Japanese", "en": "English", "ko": "Korean", "de": "German", "es": "Spanish", "it": "Italian"}
GENRES_FILM = {28: "Action", 12: "Aventure", 16: "Animation", 35: "Comédie", 80: "Crime", 99: "Documentaire", 18: "Drame", 10751: "Familial", 14: "Fantastique",
               36: "Histoire", 27: "Horreur", 10402: "Musique", 9648: "Mystère", 10749: "Romance", 878: "Science-Fiction", 10770: "Téléfilm", 53: "Thriller",
               10752: "Guerre", 37: "Western"}


def log(m):
    CTX["log"]("dispo : " + m) if CTX.get("log") else print("dispo : " + m, flush=True)


def init(ctx):
    CTX.update(ctx)
    db().close()
    threading.Thread(target=travailleur, daemon=True, name="dispo-file").start()
    threading.Thread(target=planificateur, daemon=True, name="dispo-nuit").start()
    log("module prêt (nuit à %s)" % NUIT_HEURE)


class Erreur(Exception):
    pass


# ---------------------------------------------------------------- état
def db():
    c = sqlite3.connect(DB, timeout=20)
    c.executescript("""CREATE TABLE IF NOT EXISTS meta (cle TEXT PRIMARY KEY, maj INTEGER, json TEXT);
        CREATE TABLE IF NOT EXISTS verif (cle TEXT PRIMARY KEY, maj INTEGER, ok INTEGER, json TEXT);
        CREATE TABLE IF NOT EXISTS suivi (cle TEXT PRIMARY KEY, vu INTEGER, source TEXT);
        CREATE TABLE IF NOT EXISTS actes (quand INTEGER, genre TEXT);
        CREATE TABLE IF NOT EXISTS listes (nom TEXT PRIMARY KEY, maj INTEGER, json TEXT);
        CREATE TABLE IF NOT EXISTS journal (quand INTEGER, cle TEXT, texte TEXT);""")
    return c


def lire(table, cle, ttl):
    with VERROU, db() as c:
        r = c.execute("SELECT maj, json FROM %s WHERE cle=?" % table, (cle,)).fetchone() if table != "listes" else \
            c.execute("SELECT maj, json FROM listes WHERE nom=?", (cle,)).fetchone()
    if not r or (ttl and time.time() - r[0] > ttl):
        return None
    return json.loads(r[1])


def ecrire(table, cle, d, ok=None):
    with VERROU, db() as c:
        if table == "verif":
            c.execute("INSERT OR REPLACE INTO verif VALUES (?,?,?,?)", (cle, int(time.time()), int(bool(ok)), json.dumps(d, ensure_ascii=False)))
        elif table == "listes":
            c.execute("INSERT OR REPLACE INTO listes VALUES (?,?,?)", (cle, int(time.time()), json.dumps(d, ensure_ascii=False)))
        else:
            c.execute("INSERT OR REPLACE INTO %s VALUES (?,?,?)" % table, (cle, int(time.time()), json.dumps(d, ensure_ascii=False)))


def lire_verif(cle):
    with VERROU, db() as c:
        r = c.execute("SELECT maj, ok, json FROM verif WHERE cle=?", (cle,)).fetchone()
    if not r:
        return None
    d = json.loads(r[2])
    d.update(ok=bool(r[1]), maj=r[0])
    return d


def noter_vu(cle, source="api"):
    with VERROU, db() as c:
        c.execute("INSERT OR REPLACE INTO suivi VALUES (?,?,?)", (cle, int(time.time()), source))


def journaliser(cle, texte):
    with VERROU, db() as c:
        c.execute("INSERT INTO journal VALUES (?,?,?)", (int(time.time()), cle, texte[:300]))
        c.execute("DELETE FROM journal WHERE quand < ?", (int(time.time()) - 30 * 86400,))
    log("%s : %s" % (cle, texte[:160]))


def actes_recents(genre):
    with VERROU, db() as c:
        c.execute("DELETE FROM actes WHERE quand < ?", (int(time.time()) - 3600,))
        return c.execute("SELECT COUNT(*) FROM actes WHERE genre=?", (genre,)).fetchone()[0]


def acte(genre):
    with VERROU, db() as c:
        c.execute("INSERT INTO actes VALUES (?,?)", (int(time.time()), genre))


# ---------------------------------------------------------------- HTTP
def http_json(url, entetes=None, donnees=None, delai=30, json_corps=None):
    d = None
    h = dict(entetes or {})
    if donnees is not None:
        d = urllib.parse.urlencode(donnees, doseq=True).encode()
    elif json_corps is not None:
        d = json.dumps(json_corps).encode()
        h["Content-Type"] = "application/json"
    r = urllib.request.Request(url, data=d, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=delai) as f:
            return json.loads(f.read() or b"null")
    except urllib.error.HTTPError as e:
        raise Erreur("HTTP %s (%s)" % (e.code, urllib.parse.urlsplit(url).netloc))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise Erreur("service injoignable (%s)" % urllib.parse.urlsplit(url).netloc)


_OMBI = {"jeton": None, "t": 0}
_LISTES_MEM = {}


def ombi(chemin, corps=None, essai=True):
    if not _OMBI["jeton"] or time.time() - _OMBI["t"] > 6 * 3600:
        r = http_json(OMBI + "/api/v1/token", json_corps={"username": OMBI_ID[0], "password": OMBI_ID[1], "rememberMe": False})
        _OMBI.update(jeton=(r or {}).get("access_token"), t=time.time())
    try:
        return http_json(OMBI + chemin, {"Authorization": "Bearer " + (_OMBI["jeton"] or "")}, json_corps=corps, delai=60)
    except Erreur as e:
        if essai and "HTTP 401" in str(e):
            _OMBI["jeton"] = None
            return ombi(chemin, corps, False)
        raise


def ombi_liste(chemin, ttl=6 * 3600):
    c = _LISTES_MEM.get(chemin)
    if c and time.time() - c[0] < ttl:
        return c[1]
    try:
        v = ombi(chemin) or []
    except Erreur as e:
        log("Ombi %s : %s" % (chemin.split("/")[-3:], e))
        return c[1] if c else []
    _LISTES_MEM[chemin] = (time.time(), v)
    return v


# ---------------------------------------------------------------- dates
def jour(s):
    try:
        return datetime.date.fromisoformat((s or "")[:10]) if s else None
    except ValueError:
        return None


def aujourdhui():
    return datetime.date.today()


def court(d):
    return "%d %s" % (d.day, MOIS[d.month]) + (" %d" % d.year if d.year != aujourdhui().year else "")


def long_fr(d):
    return "%d %s %d" % (d.day, MOIS_LONG[d.month], d.year)


def iso(d):
    return d.isoformat() if d else None


def dates_film(det):
    fr_c, fr_v, m_c, m_v = [], [], [], []
    for pays in (det.get("releaseDates") or {}).get("results") or []:
        fr = pays.get("isoCode") == "FR"
        for r in pays.get("releaseDate") or []:
            d, t = jour(r.get("releaseDate")), r.get("type")
            if not d:
                continue
            if t in (2, 3):
                m_c.append(d)
                fr and fr_c.append(d)
            elif t in (4, 5):
                m_v.append(d)
                fr and fr_v.append(d)
    dn = jour(det.get("digitalReleaseDate"))
    if dn:
        m_v.append(dn)
    mn = lambda l: iso(min(l)) if l else None
    return {"cin_fr": mn(fr_c), "cin_monde": mn(m_c), "vid_fr": mn(fr_v), "vid_monde": mn(m_v)}


def poster_tmdb(p, large=False):
    return ("https://image.tmdb.org/t/p/%s%s" % ("w780" if large else "w500", p)) if p else ""


def meta_film(tmdb, forcer=False):
    cle = "movie:%d" % tmdb
    c = None if forcer else lire("meta", cle, TTL_META)
    if c:
        return c
    det = ombi("/api/v2/Search/movie/%d" % tmdb)
    if not det or not det.get("title"):
        raise Erreur("film %d introuvable" % tmdb)
    m = {"type": "movie", "tmdb": tmdb, "titre": det.get("title"), "titre_orig": det.get("originalTitle"), "langue": det.get("originalLanguage") or "",
         "genres": [g.get("name") for g in det.get("genres") or []], "poster": poster_tmdb(det.get("posterPath")),
         "fanart": poster_tmdb(det.get("backdropPath"), True), "resume": (det.get("overview") or "")[:500], "note": round(det.get("voteAverage") or 0, 1),
         "votes": det.get("voteCount") or 0, "pop": round(det.get("popularity") or 0, 1), "statut_tmdb": det.get("status"),
         "sortie": (det.get("releaseDate") or "")[:10] or None, "imdb": det.get("imdbId")}
    m["annee"] = int(m["sortie"][:4]) if m["sortie"] else None
    m.update(dates_film(det))
    ecrire("meta", cle, m)
    rec = []
    for k in ("recommendations", "similar"):
        for i, r in enumerate(((det.get(k) or {}).get("results") or [])[:20]):
            rec.append({"tmdb": r.get("id"), "titre": r.get("title"), "sortie": r.get("release_date"), "langue": r.get("original_language"),
                        "note": round(r.get("vote_average") or 0, 1), "votes": r.get("vote_count") or 0, "pop": round(r.get("popularity") or 0, 1),
                        "genres": [GENRES_FILM.get(g, "") for g in r.get("genre_ids") or []], "poster": poster_tmdb(r.get("poster_path")),
                        "fanart": poster_tmdb(r.get("backdrop_path"), True), "resume": (r.get("overview") or "")[:400], "rang": i, "src": k})
    ecrire("meta", "reco:" + cle, rec)
    return m


def meta_serie(tmdb, forcer=False):
    cle = "tv:%d" % tmdb
    c = None if forcer else lire("meta", cle, TTL_META)
    if c:
        return c
    try:
        det = ombi("/api/v2/Search/tv/moviedb/%d" % tmdb) or {}
    except Erreur:
        det = {}
    try:
        s = CTX["arr"]("tv", "series/lookup?term=tmdb:%d" % tmdb) or []
        s = s[0] if s else {}
    except CTX["Erreur"]:
        s = {}
    if not det.get("title") and not s.get("title"):
        raise Erreur("série %d introuvable" % tmdb)
    langue = ((s.get("originalLanguage") or {}).get("name") or "").strip()
    inv = {v: k for k, v in LANGUES.items()}
    r = s.get("ratings") or {}
    premiere = jour(det.get("firstAired")) or jour(s.get("firstAired"))
    derniere = jour(s.get("lastAired"))
    m = {"type": "tv", "tmdb": tmdb, "titre": det.get("title") or s.get("title"), "titre_orig": s.get("title") or det.get("title"), "langue": inv.get(langue, langue.lower()[:2]),
         "genres": [g.get("name") for g in det.get("genres") or []] or [g for g in s.get("genres") or []], "poster": "", "fanart": "",
         "resume": (det.get("overview") or s.get("overview") or "")[:500], "note": round(float(r.get("value") or det.get("rating") or 0), 1) if (r or det.get("rating")) else 0,
         "votes": r.get("votes") or 0, "pop": 0, "statut_tmdb": det.get("status") or s.get("status"), "sortie": iso(premiere), "annee": s.get("year") or (premiere.year if premiere else None),
         "prochain": iso(jour(s.get("nextAiring"))), "derniere": iso(derniere), "tvdb": s.get("tvdbId"), "langue_nom": langue}
    if s:
        m["poster"], m["fanart"] = CTX["affiche"](s), CTX["affiche"](s, True)
    ecrire("meta", cle, m)
    return m


def meta(genre, tmdb, forcer=False):
    return meta_film(tmdb, forcer) if genre == "movie" else meta_serie(tmdb, forcer)


# ---------------------------------------------------------------- règles de langue et de qualité (copie des règles de media-stream)
def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower().replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def categorie(m):
    genres = {str(g).lower() for g in (m.get("genres") or [])}
    langue = (m.get("langue") or "").lower()
    if langue in ("fr", "french"):
        return "fr"
    if genres & {"animation", "anime"}:
        return "anime" if langue in ("ja", "japanese") else "dessin_anime"
    return "vo"


def langue_release(nom):
    n = " " + norm(versions_lib.partie_etiquettes(nom)) + " "   # lot F (A2) : « The French Dispatch » en VO n'est pas une VF
    if " multi " in n:
        return "multi"
    if re.search(r" (vostfr|subfrench|vost|stfr|st fr|sub fr|subfr|fastsub|fansub|french subs?) ", n):   # lot II (A4, A6)
        return "vostfr"
    if re.search(r" (vff|vf2|vfi|vfq|vqf|vof|voq|vfb|vf|truefrench|french|fr) ", n):   # lot II (A5)
        return "vf"
    return "vo"


SCORE_LANGUE = {"vo": {"multi": 500, "vostfr": 500, "vo": 0, "vf": -300}, "anime": {"multi": 500, "vostfr": 500, "vo": 0, "vf": -300},
                "dessin_anime": {"multi": 1500, "vostfr": 0, "vo": 0, "vf": -300}, "fr": {"multi": 0, "vostfr": 0, "vo": 0, "vf": 0}}
REJET = re.compile(r"\b(cam|hdcam|camrip|telesync|hdts|tsrip|telecine|hdtc|dvdscr|scr|screener|r5|workprint|av1|3d|hsbs|h-?sbs|bdmv|"
                   r"upscaled?|ai[ .-]?upscale|sample|trailer|extras?|bd25|bd50|full[ .-]?bluray|complete[ .-]?bluray|br-?disk|iso)\b", re.I)


def analyse(nom):
    n = nom.lower()
    res = 2160 if re.search(r"2160p|\b4k\b|\buhd\b", n) else 1080 if re.search(r"1080[pi]", n) else 720 if "720p" in n else 480
    src = "remux" if "remux" in n else "bluray" if re.search(r"blu-?ray|bdrip|brrip|\bbd\b|uhd", n) else "hdtv" if re.search(r"hdtv|pdtv|tvrip", n) else "dvd" if "dvd" in n else "web"
    tier = {("remux", 2160): 90, ("bluray", 2160): 85, ("web", 2160): 80, ("hdtv", 2160): 45, ("remux", 1080): 70, ("bluray", 1080): 65, ("web", 1080): 60,
            ("hdtv", 1080): 40, ("bluray", 720): 35, ("web", 720): 34, ("hdtv", 720): 20, ("remux", 720): 35}.get((src, res), 10 if src == "dvd" else 12)
    return {"res": res, "tier": tier}


def titres_de(m):
    vus, res = set(), []
    for t in [m.get("titre"), m.get("titre_orig")] + list(m.get("alternes") or []):
        n = norm(t or "")
        if len(n) >= 2 and n not in vus:
            vus.add(n)
            res.append(n)
    return res


def correspond(nom, m, genre, s, e):
    n = " " + norm(nom) + " "
    if not any(n.startswith(" " + t + " ") or (" " + t + " ") in n[:len(t) + 40] for t in titres_de(m)):
        return False, None
    if genre == "movie":
        an = m.get("annee")
        if an and not re.search(r"\b(%d|%d|%d)\b" % (an - 1, an, an + 1), nom):
            return False, None
        return (False, None) if re.search(r"\bs\d{1,2}e\d{1,3}\b", nom, re.I) else (True, "film")
    ep = re.search(r"\bs(\d{1,2})[ ._-]?e(\d{1,3})(?:[ ._-]?e?(\d{1,3}))?\b", nom, re.I)
    if ep:
        if int(ep.group(1)) != s:
            return False, None
        a, b = int(ep.group(2)), int(ep.group(3) or ep.group(2))
        return (a <= e <= max(a, b)), "episode"
    mm = re.search(r"\bs(\d{1,2})(?:[ ._-]?(?:-|à|a|to)[ ._-]?s?(\d{1,2}))?\b", nom, re.I)
    if mm:
        d, f = int(mm.group(1)), int(mm.group(2) or mm.group(1))
        return (d <= s <= f), "pack"
    if re.search(r"saison[ ._]?0*%d\b|season[ ._]?0*%d\b|int[eé]grale|complete[ ._]series" % (s, s), nom, re.I):
        return True, "pack"
    return False, None


def candidats(releases, m, genre, s, e):
    cat, res, vus = categorie(m), [], set()
    for r in releases:
        nom = r.get("title") or ""
        if REJET.search(nom) or versions_lib.est_allegee(nom):   # lot F (A1) : jamais de version allégée (règle de jmorin)
            continue
        ok, kind = correspond(nom, m, genre, s, e)
        if not ok:
            continue
        a = analyse(nom)
        go = (r.get("size") or 0) / 1e9
        if a["res"] > RES_MAX or kind == "film" and go > GO_FILM or kind == "episode" and go > GO_EPISODE or kind == "pack" and go > GO_PACK:
            continue
        lg = langue_release(nom)
        h = (r.get("infoHash") or "").lower()
        cle = h or r.get("guid") or nom
        if cle in vus:
            continue
        vus.add(cle)
        dernier = 1 if (lg == "vf" and cat != "fr") else 0
        # lot II (A3) : à langue égale, les MULTi se départagent par le doublage : VF2, puis VFF, puis VFQ (puis le reste)
        dbl = {"VF2": 3, "VFF": 2, "VFQ": 1}.get(versions_lib.langues_nom(nom).get("vf_type") or "", 0) if lg in ("multi", "vf") else 0
        res.append({"r": r, "nom": nom, "kind": kind, "lang": lg, "hash": h, "tier": a["tier"],
                    "cle": (-dernier, a["tier"], SCORE_LANGUE[cat][lg], dbl, 1 if kind != "pack" else 0, r.get("seeders") or 0)})
    res.sort(key=lambda x: x["cle"], reverse=True)
    return res


# ---------------------------------------------------------------- Prowlarr, AllDebrid
_FOND = threading.local()      # tâche de fond (nuit) : attend qu'une place se libère au lieu d'échouer quand le plafond horaire est atteint


def prowlarr_chercher(requete, idx, cats):
    fond = getattr(_FOND, "oui", False)
    for _ in range(100):
        if actes_recents("recherche") < (RECH_FOND if fond else RECH_HEURE):
            break
        if not fond:
            raise Erreur("plafond de %d recherches/heure atteint" % RECH_HEURE)
        time.sleep(60)
    with VERROU_PROW:
        a = time.time() - _DERNIERE[0]
        if a < PAUSE:
            time.sleep(PAUSE - a)
        try:
            q = urllib.parse.urlencode({"query": requete, "type": "search", "limit": 100, "categories": cats, "indexerIds": idx})
            acte("recherche")
            return http_json(PROW[0] + "/api/v1/search?" + q, {"X-Api-Key": PROW[1]}, None, 120) or []
        finally:
            _DERNIERE[0] = time.time()


def ad(chemin, donnees=None):
    d = http_json(AD_BASE + chemin, {"Authorization": "Bearer " + AD_KEY}, donnees or {}, 40)
    if not isinstance(d, dict) or d.get("status") != "success":
        raise Erreur("AllDebrid : %s" % (((d or {}).get("error") or {}).get("code") or "réponse inattendue"))
    return d.get("data") or {}


_AD = {"t": 0, "m": []}


def ad_compte():
    if time.time() - _AD["t"] > 600:
        _AD.update(t=time.time(), m=ad("/v4.1/magnet/status").get("magnets") or [])
    return _AD["m"]


def ad_prets(hashes):
    """-> ensemble des hash déjà en cache AllDebrid. Un magnet ajouté pour le test est TOUJOURS supprimé ; ceux déjà présents au compte ne sont jamais touchés."""
    compte = ad_compte()
    if len(compte) >= 940:
        raise Erreur("compte AllDebrid presque plein : vérification suspendue")
    deja = {(m.get("hash") or "").lower(): m for m in compte}
    prets = {h for h in hashes if h in deja and deja[h].get("statusCode") == 4}
    neufs = [h for h in hashes if h not in deja]
    if neufs:
        rep = ad("/v4/magnet/upload", {"magnets[]": ["magnet:?xt=urn:btih:" + h for h in neufs]})
        for m in rep.get("magnets") or []:
            h = (m.get("hash") or "").lower()
            if m.get("id"):
                if m.get("ready"):
                    prets.add(h)
                try:
                    ad("/v4/magnet/delete", {"id": m["id"]})
                except Erreur as e:
                    log("suppression du magnet de test : %s" % e)
    return prets


def _bdec(b, i=0):
    c = b[i:i + 1]
    if c == b"i":
        j = b.index(b"e", i)
        return int(b[i + 1:j]), j + 1
    if c == b"l":
        i += 1
        out = []
        while b[i:i + 1] != b"e":
            v, i = _bdec(b, i)
            out.append(v)
        return out, i + 1
    if c == b"d":
        i += 1
        out = {}
        while b[i:i + 1] != b"e":
            k, i = _bdec(b, i)
            v, i = _bdec(b, i)
            out[k] = v
        return out, i + 1
    j = b.index(b":", i)
    n = int(b[i:j])
    return b[j + 1:j + 1 + n], j + 1 + n


def infohash_torrent(b):
    i = b.index(b"4:info") + 6
    _, fin = _bdec(b, i)
    return hashlib.sha1(b[i:fin]).hexdigest()


def hash_depuis_torrent(r):
    """TorrentLeech seulement (pas d'infohash dans la recherche) : une « prise » sur le tracker, plafonnée par heure."""
    if actes_recents("prise") >= PRISES_HEURE:
        raise Erreur("plafond de %d prises/heure atteint" % PRISES_HEURE)
    p = urllib.parse.urlsplit(r.get("downloadUrl") or "")
    req = urllib.request.Request(PROW[0] + p.path + ("?" + p.query if p.query else ""), headers={"X-Api-Key": PROW[1]})
    with VERROU_PROW:
        a = time.time() - _DERNIERE[0]
        if a < 1.5:
            time.sleep(1.5 - a)
        try:
            acte("prise")
            with urllib.request.urlopen(req, timeout=60) as f:
                b = f.read(8_000_000)
        except urllib.error.HTTPError as ex:
            raise Erreur("téléchargement .torrent : HTTP %s" % ex.code)
        finally:
            _DERNIERE[0] = time.time()
    return infohash_torrent(b)


def requetes(m, genre):
    noms = [m.get("titre") or ""]
    if m.get("titre_orig") and norm(m["titre_orig"]) != norm(noms[0]):
        noms.append(m["titre_orig"])
    if genre == "movie":
        return [("%s %s" % (t, m.get("annee") or "")).strip() for t in noms]
    return ["%s S01" % t for t in noms]


def verifier(genre, tmdb, m, approfondi=False):
    """Cherche une release conforme en cache AllDebrid. -> dict {ok, release, langue, indexeur, nb, approfondi}"""
    cats = "2000" if genre == "movie" else "5000"
    reqs = requetes(m, genre)
    nb, essayes = 0, set()

    def passe(idx, nom_idx):
        nonlocal nb
        pool = []
        for q in reqs:
            rel = prowlarr_chercher(q, idx, cats)
            nb += len(rel)
            pool += rel
            c = candidats(pool, m, genre, 1, 1)
            if c and any(x["lang"] != "vf" for x in c):
                break
        cands = candidats(pool, m, genre, 1, 1)
        if idx == IDX_TL:
            cands = cands[:3]
            for x in cands:
                if not x["hash"]:
                    try:
                        x["hash"] = hash_depuis_torrent(x["r"])
                    except (Erreur, ValueError) as e:
                        log("TorrentLeech : %s" % e)
                        break
        cands = [x for x in cands if x["hash"] and x["hash"] not in essayes]
        for debut in range(0, min(len(cands), 12), 6):
            lot = cands[debut:debut + 6]
            essayes.update(x["hash"] for x in lot)
            prets = ad_prets([x["hash"] for x in lot])
            ok_lot = [x for x in lot if x["hash"] in prets]      # déjà classés par les règles de la maison (meilleure d'abord)
            if ok_lot:
                x = ok_lot[0]
                # 19/12/2026 (portails) : taille et autres versions prêtes du même lot, pour le choix « Regarder / Télécharger » (aucune requête en plus)
                return {"ok": True, "release": x["nom"][:120], "langue": x["lang"], "indexeur": nom_idx, "nb": nb, "approfondi": approfondi,
                        "allegees_ecartees": sum(1 for r in pool if versions_lib.est_allegee(r.get("title"))),
                        "taille": x["r"].get("size") or 0,
                        "options": [{"release": y["nom"][:160], "taille": y["r"].get("size") or 0, "langue": y["lang"]} for y in ok_lot[:3]]}
        return None

    r = passe(IDX_C411, "C411")
    if r is None and approfondi:
        r = passe(IDX_TL, "TorrentLeech")
    return r or {"ok": False, "nb": nb, "approfondi": approfondi, "langue": None, "release": None, "indexeur": None}


# ---------------------------------------------------------------- médiathèque, demandes
_C = {}


def memo(cle, ttl, f):
    c = _C.get(cle)
    if c and time.time() - c[0] < ttl:
        return c[1]
    try:
        v = f()
    except Exception as e:
        v = c[1] if c else None
        if not c:
            _C[cle] = (time.time() - ttl + 60, None)    # nouvel essai dans 60 s
        log("%s : %s" % (cle, e))
        return v
    _C[cle] = (time.time(), v)
    return v


def titres_arr(genre):
    return memo("arr:" + genre, 20, lambda: CTX["liste_titres"](genre)) or []


def file_arr(genre):
    return memo("file:" + genre, 5, lambda: CTX["file_attente"](genre)) or []


def kodi_tmdb(genre):
    def f():
        if genre == "movie":
            r = CTX["kodi"]("VideoLibrary.GetMovies", {"properties": ["uniqueid"]}).get("movies", [])
        else:
            r = CTX["kodi"]("VideoLibrary.GetTVShows", {"properties": ["uniqueid"]}).get("tvshows", [])
        return {str((x.get("uniqueid") or {}).get("tmdb")) for x in r if (x.get("uniqueid") or {}).get("tmdb")}
    return memo("kodi:" + genre, 300, f) or set()


def episodes_txt(t):
    """Audit E4 : « 49 épisodes sur 293 » : le dénominateur compte TOUS les épisodes des saisons (hors spéciaux), pas seulement les suivis."""
    st = t.get("statistics") or {}
    n = st.get("episodeFileCount") or 0
    tot = sum(((x.get("statistics") or {}).get("totalEpisodeCount") or 0) for x in t.get("seasons") or [] if (x.get("seasonNumber") or 0) > 0)
    if not t.get("seasons"):
        tot = st.get("totalEpisodeCount") or 0
    tot = max(tot, n)
    if not tot:
        return "%d épisode%s" % (n, "s" if n > 1 else "")
    return ("%d épisodes sur %d" % (n, tot)) if n < tot else ("les %d épisodes" % tot if tot > 1 else "1 épisode")


def local(genre, tmdb):
    """-> dict {code: 'bib'|'encours', ...} ou None."""
    t = next((x for x in titres_arr(genre) if x.get("tmdbId") == tmdb), None)
    if t:
        stats = t.get("statistics") or {}
        a_fichier = t.get("hasFile") if genre == "movie" else (stats.get("episodeFileCount") or 0) > 0
        if a_fichier:
            det = ""
            if genre == "tv" and stats.get("episodeCount"):
                det = episodes_txt(t)   # audit E4
            return {"code": "bib", "detail": det}
        code, texte, p = CTX["etat_titre"](genre, t, file_arr(genre), [], time.time())
        if code in ("disponible", "partiel"):
            return {"code": "bib", "detail": ""}
        if code != "pause":
            return {"code": "encours", "sous": code, "texte": texte, "pct": p, "surveille": bool(t.get("monitored"))}
    if str(tmdb) in kodi_tmdb(genre):
        return {"code": "bib", "detail": ""}
    return None


# ---------------------------------------------------------------- décision et composition du statut
# pwa-suite-20261224 (demande du coordinateur) : le calendrier ne suffit plus. Le relevé des versions RÉELLES (agent de qualité, copie
# /data/qualite/versions-reelles.json) prime : un film dont une vraie version existe (jamais CAM, TELESYNC ou screener : REJET) est vérifié
# même si TMDb annonce une sortie vidéo plus tard. Sans relevé : règles du calendrier, plus la sortie vidéo française. Le coût reste celui de
# la file de vérification (plafonds et délais de dispo.py, budget commun) : rien de plus n'est lancé d'office.
REELLES = os.environ.get("VERSIONS_REELLES", "/data/qualite/versions-reelles.json")
_REEL = {"m": None, "v": {}}


def version_reelle(tmdb):
    """-> True si le relevé dit qu'une vraie version existe (CAM / TELESYNC exclus), False s'il dit le contraire, None sans relevé."""
    try:
        mt = os.stat(REELLES).st_mtime
        if _REEL["m"] != mt:
            with open(REELLES, encoding="utf-8") as f:
                _REEL.update(m=mt, v=(json.load(f) or {}).get("films") or {})
    except (OSError, ValueError, AttributeError):
        return None
    x = _REEL["v"].get(str(tmdb))
    if not isinstance(x, dict):
        return None
    t = ((x.get("meilleure") or {}).get("texte") or "") + " " + ((x.get("meilleure_fr") or {}).get("texte") or "")
    if not t.strip():
        return False
    return not REJET.search(t.lower().replace(".", " "))


def doit_chercher(genre, m):
    a = aujourdhui()
    if genre == "movie":
        r = version_reelle(m.get("tmdb") or m.get("id")) if (m.get("tmdb") or m.get("id")) else None
        if r:
            return True
        if jour(m.get("vid_fr")) and jour(m.get("vid_fr")) <= a:
            return True
        # pwa-suite-20261224 : la date qui compte est la première date MONDIALE (souvent les États-Unis), plus la seule date française.
        # « peut_exister » (station) remplace le délai compté depuis la salle française ; sans lui : délai depuis la première salle mondiale.
        pe = monde.peut_exister(m.get("tmdb") or m.get("id"))
        if pe:
            return pe <= a
        salles = [x for x in (jour(m.get("cin_fr")), jour(m.get("cin_monde")), jour(m.get("sortie"))) if x]
        cin = min(salles) if salles else None
        vid = jour(m.get("vid_monde"))
        if vid and vid <= a:
            return True
        if cin and cin <= a - datetime.timedelta(days=JOURS_CINEMA_AVANT_RECHERCHE):
            return True
        return not cin and m.get("statut_tmdb") == "Released"
    p = jour(m.get("sortie"))
    return bool(p and p <= a)


def composer(genre, tmdb, m, loc, vf):
    """Statut final (code, badge court, détail, pct, date). vf = résultat de vérification (ou None = pas encore vérifié)."""
    a = aujourdhui()
    base = {"type": genre, "tmdb": tmdb, "titre": m.get("titre"), "annee": m.get("annee"), "pct": 0, "date": None, "date_fr": "", "langue": None, "verifie": None}
    if loc and loc["code"] == "bib":
        det = "Dans ta médiathèque" + (" (%s)" % loc["detail"] if loc.get("detail") else "")
        if genre == "tv" and jour(m.get("prochain")) and jour(m["prochain"]) >= a:
            det += " · prochain épisode le %s" % court(jour(m["prochain"]))
        return dict(base, code="bib", badge="Dans ta médiathèque", detail=det)
    sortie = None
    if genre == "movie":
        cin = jour(m.get("cin_fr")) or jour(m.get("cin_monde")) or jour(m.get("sortie"))
        vid = jour(m.get("vid_fr")) or jour(m.get("vid_monde"))
        sortie = cin or vid
        mp = monde.phrase(tmdb, a)   # pwa-suite-20261224 : « Sorti le 12/12 aux États-Unis · en France le 08/01 »
        if mp:
            base["sortie_monde"] = mp
            pe = monde.peut_exister(tmdb)
            if pe and pe > a:
                sortie = pe
    else:
        cin, vid, sortie = None, None, jour(m.get("sortie"))
    if loc and loc["code"] == "encours":
        pct = int(loc.get("pct") or 0)
        if loc["sous"] == "telechargement":
            return dict(base, code="encours", badge="%d %%" % pct, pct=pct, detail="Demandé : %s" % loc["texte"])
        if not doit_chercher(genre, m) and sortie and sortie > a:
            return dict(base, code="encours", badge="Demandé", date=iso(sortie), date_fr=long_fr(sortie),
                        detail="Demandé et surveillé : récupération automatique à la sortie (%s)" % long_fr(sortie))
        return dict(base, code="encours", badge="Demandé", pct=pct, detail="Demandé : %s" % loc["texte"])
    # titre pas encore sorti
    if not doit_chercher(genre, m):
        if genre == "movie" and cin and cin <= a:
            det = "Au cinéma depuis le %s" % long_fr(cin)
            vid_txt = long_fr(vid) if vid and vid > a else None
            det += " (sortie vidéo prévue le %s)" % vid_txt if vid_txt else " (sortie vidéo : date inconnue)"
            if base.get("sortie_monde"):
                det = base["sortie_monde"] + " · au cinéma, pas encore de bonne version"
            return dict(base, code="cinema", badge="Au cinéma", date=iso(vid if vid and vid > a else cin), date_fr=long_fr(vid) if vid and vid > a else "", detail=det)
        if sortie:
            return dict(base, code="bientot", badge="Bientôt · %s" % court(sortie), date=iso(sortie), date_fr=long_fr(sortie),
                        detail=(base["sortie_monde"] + " · bonne version attendue vers le %s" % long_fr(sortie)) if base.get("sortie_monde")
                        else "Pas encore sorti — sortie le %s" % long_fr(sortie))
        return dict(base, code="bientot", badge="Bientôt", detail="Pas encore sorti — date inconnue")
    # sorti : disponible ou non
    if vf is None:
        return dict(base, code="verif", badge="…", detail="Vérification de la disponibilité en cours")
    ver = datetime.datetime.fromtimestamp(vf["maj"]).strftime("%d/%m %H:%M") if vf.get("maj") else None
    if vf.get("ok"):
        lg = {"multi": "VO + VF", "vostfr": "VO sous-titrée", "vo": "VO", "vf": "VF seule"}.get(vf.get("langue"), "")
        det = "Trouvable tout de suite" + (" (%s)" % lg if lg else "")   # pwa-suite-20261224 (cohérence, constat 19) : « disponible » = chez toi
        return dict(base, code="dispo", badge="Trouvable", detail=det, langue=vf.get("langue"), verifie=vf.get("maj"), release=vf.get("release"), indexeur=vf.get("indexeur"),
                    taille=vf.get("taille"), options=vf.get("options"))
    extra = ""
    if genre == "movie" and cin and cin <= a and not (jour(m.get("vid_monde")) and jour(m["vid_monde"]) <= a):
        extra = " (au cinéma depuis le %s)" % long_fr(cin)
    if base.get("sortie_monde"):
        extra = " · " + base["sortie_monde"]
    return dict(base, code="indispo", badge="Pas encore dispo", detail="Sorti mais pas encore disponible (VF/VO)%s" % extra, verifie=vf.get("maj"))


# ---------------------------------------------------------------- file d'attente de vérification
FILE = queue.PriorityQueue()
_ATTENTE, _N = {}, [0]


def demander(genre, tmdb, prio=5, approfondi=False, forcer=False):
    cle = "%s:%d" % (genre, tmdb)
    with VERROU:
        ev = _ATTENTE.get(cle)
        if ev:
            return ev
        ev = threading.Event()
        _ATTENTE[cle] = ev
        _N[0] += 1
        FILE.put((prio, _N[0], genre, tmdb, approfondi, forcer))
    return ev


# pwa-qualite-20261223 : les vérifications de FOND (priorité >= 8 : passe de la nuit, sorties.py) passent par le budget commun des indexeurs
# (qualite_lib.budget_requetes(2, fond=True), calculé sur la station par scripts/demandes-hote-etat.py, minuterie chaque minute, dans
# /data/hote-etat.json). Budget épuisé, illisible ou périmé (plus de 10 min) : l'élément de fond est remis en file et la file reste libre ;
# une vérification demandée par jmorin (fiche ouverte : priorité 1 ou 4 ; TV : 6) passe toujours devant et n'est jamais freinée ici.
HOTE_ETAT = "/data/hote-etat.json"
_BUDGET = {"t": 0, "ok": False, "log": 0}


def budget_fond_ok():
    if time.time() - _BUDGET["t"] < 30:
        return _BUDGET["ok"]
    try:
        with open(HOTE_ETAT, encoding="utf-8") as f:
            e = json.load(f)
        ok = bool(e.get("budget_fond_ok")) and time.time() - float(e.get("maj") or 0) < 600
        raison = e.get("budget_detail") if not ok else ""
    except (OSError, ValueError, TypeError):
        ok, raison = False, "état de la station illisible"
    _BUDGET.update(t=time.time(), ok=ok)
    if not ok and time.time() - _BUDGET["log"] > 3600:
        _BUDGET["log"] = time.time()
        log("vérifications de fond en attente : budget des indexeurs (%s)" % (raison or "état périmé"))
    return ok


def travailleur():
    while True:
        prio, n, genre, tmdb, appro, forcer = FILE.get()
        cle = "%s:%d" % (genre, tmdb)
        if prio >= 8 and not budget_fond_ok():   # pwa-qualite-20261223 : remis en file, la file reste libre pour les demandes de jmorin
            FILE.put((prio, n, genre, tmdb, appro, forcer))
            time.sleep(5)
            continue
        _FOND.oui = prio >= 8
        try:
            rafraichir(genre, tmdb, appro, forcer)
        except Exception as e:
            journaliser(cle, "échec : %s" % (e if isinstance(e, Erreur) else type(e).__name__))
        finally:
            with VERROU:
                ev = _ATTENTE.pop(cle, None)
            ev and ev.set()


def rafraichir(genre, tmdb, approfondi=False, forcer=False):
    cle = "%s:%d" % (genre, tmdb)
    m = meta(genre, tmdb, forcer)
    if not doit_chercher(genre, m):
        return
    v = lire_verif(cle)
    ttl = TTL_OK if (v and v["ok"]) else TTL_KO
    if v and not forcer and time.time() - v["maj"] < ttl and (v["ok"] or not approfondi or v.get("approfondi")):
        return
    r = verifier(genre, tmdb, m, approfondi)
    ecrire("verif", cle, r, r["ok"])
    journaliser(cle, "%s%s" % ("OK " + (r.get("release") or "")[:80] + " [%s %s]" % (r.get("indexeur"), r.get("langue")) if r["ok"] else "KO (%d résultats)" % r.get("nb", 0),
                               " (approfondi)" if approfondi else ""))


# ---------------------------------------------------------------- API : statut
_ESSAI = threading.local()   # pwa-qualite-20261223 : posé par serveur.py pour une requête d'essai de navigateur (X-Essai-Navigateur: 1)


def statut(genre, tmdb, attendre=0, approfondi=False, forcer=False, enregistrer=True):
    """Statut d'un titre. attendre = secondes d'attente d'une vérification (0 = réponse immédiate, éventuellement code « verif »)."""
    cle = "%s:%d" % (genre, tmdb)
    if getattr(_ESSAI, "oui", False):   # pwa-qualite-20261223 : essai : ni vérification d'indexeur mise en file, ni « vu récemment »
        enregistrer, attendre = False, 0
    if enregistrer:
        noter_vu(cle)
    m = meta(genre, tmdb)
    loc = local(genre, tmdb)
    vf = None
    if not loc and doit_chercher(genre, m):
        vf = lire_verif(cle)
        ttl = TTL_OK if (vf and vf["ok"]) else TTL_KO
        perime = (not vf) or time.time() - vf["maj"] > ttl or (approfondi and not vf["ok"] and not vf.get("approfondi")) or forcer
        if perime and not getattr(_ESSAI, "oui", False):
            ev = demander(genre, tmdb, 1 if attendre else 4, approfondi, forcer)
            if attendre:
                ev.wait(attendre)
                vf = lire_verif(cle) if ev.is_set() else vf
    return composer(genre, tmdb, m, loc, vf)


def statut_cache(genre, tmdb):
    """Sans aucune requête externe lente : méta et vérification déjà en base (sinon None)."""
    m = lire("meta", "%s:%d" % (genre, tmdb), 0)
    if not m:
        return None
    loc = local(genre, tmdb)
    vf = lire_verif("%s:%d" % (genre, tmdb)) if not loc and doit_chercher(genre, m) else None
    return composer(genre, tmdb, m, loc, vf)


def badges():
    """Carte compacte {type:tmdb: [code, badge, detail, pct]} de tous les titres connus (pour les propriétés de la fenêtre d'accueil)."""
    with VERROU, db() as c:
        cles = [r[0] for r in c.execute("SELECT cle FROM suivi WHERE vu > ?", (int(time.time()) - 14 * 86400,))]
    sortie = {}
    for cle in cles:
        genre, _, n = cle.partition(":")
        try:
            s = statut_cache(genre, int(n))
        except Exception:
            s = None
        if s and s["code"] != "verif":
            sortie[cle] = [s["code"], s["badge"], s["detail"], s.get("pct", 0)]
    return sortie


# ---------------------------------------------------------------- suggestions
def sources_listes():
    """Candidats bruts (films et séries) : listes TMDb d'Ombi + animation + éventuels chemins de l'accueil."""
    films, series = {}, {}
    L = ["/api/v2/Search/movie/popular/0/60", "/api/v2/Search/movie/toprated/0/40", "/api/v2/Search/movie/nowplaying/0/20", "/api/v2/Search/movie/upcoming/0/40"]
    for ch in L:
        for x in ombi_liste(ch):
            if x.get("id"):
                films.setdefault(x["id"], x)
    try:
        for x in ombi("/api/v2/Search/advancedSearch/movie/0/40", {"type": "movie", "genreIds": [16]}) or []:
            if x.get("id"):
                films.setdefault(x["id"], x)
    except Erreur:
        pass
    for ch in ["/api/v2/Search/tv/trending/0/40", "/api/v2/Search/tv/popular/0/40", "/api/v2/Search/tv/anticipated/0/30"]:
        for x in ombi_liste(ch):
            if x.get("id"):
                series.setdefault(x["id"], x)
    return films, series


def sources_accueil():
    """Titres des rangées TMDb Helper de l'accueil : chemins listés dans sources-accueil.json (modifiable par l'agent accueil), lus via Kodi."""
    try:
        chemins = json.load(open(SOURCES_ACCUEIL, encoding="utf-8"))
    except (OSError, ValueError):
        return []
    ids = []
    for p in chemins if isinstance(chemins, list) else []:
        try:
            r = CTX["kodi"]("Files.GetDirectory", {"directory": p, "media": "video", "properties": ["uniqueid"], "limits": {"start": 0, "end": 40}})
        except Exception as e:
            log("rangée %s : %s" % (p[:60], e))
            continue
        tv = "tmdb_type=tv" in p
        for f in (r or {}).get("files", []):
            t = (f.get("uniqueid") or {}).get("tmdb")
            if t and str(t).isdigit():
                ids.append(("tv" if (tv or f.get("type") in ("tvshow", "episode")) else "movie", int(t)))
    return ids


def gouts():
    """(films vus récemment [tmdb], vus [tmdb], genres préférés [noms]) d'après Kodi, sinon d'après Radarr."""
    def f():
        vus, recents, genres = set(), [], {}
        try:
            r = CTX["kodi"]("VideoLibrary.GetMovies", {"properties": ["uniqueid", "playcount", "lastplayed", "genre", "dateadded"],
                                                       "sort": {"method": "lastplayed", "order": "descending"}, "limits": {"start": 0, "end": 80}}).get("movies", [])
            for x in r:
                t = (x.get("uniqueid") or {}).get("tmdb")
                if not t:
                    continue
                if x.get("playcount"):
                    vus.add(int(t))
                    recents.append(int(t))
                    for g in x.get("genre") or []:
                        genres[g] = genres.get(g, 0) + 1
            sh = CTX["kodi"]("VideoLibrary.GetTVShows", {"properties": ["uniqueid", "playcount", "genre", "watchedepisodes"]}).get("tvshows", [])
            for x in sh:
                if x.get("watchedepisodes"):
                    for g in x.get("genre") or []:
                        genres[g] = genres.get(g, 0) + 1
        except Exception as e:
            log("goûts Kodi : %s" % e)
        if len(recents) < 3:       # peu d'historique : on prend les derniers films de Radarr comme goûts
            for t in sorted(titres_arr("movie"), key=lambda x: x.get("added", ""), reverse=True)[:8]:
                if t.get("tmdbId") and t["tmdbId"] not in recents:
                    recents.append(t["tmdbId"])
                for g in t.get("genres") or []:
                    genres[g] = genres.get(g, 0) + 1
        top = [g for g, _ in sorted(genres.items(), key=lambda kv: -kv[1])[:4]]
        return recents[:8], vus, top
    return memo("gouts", 3600, f) or ([], set(), [])


NORM_GENRE = {"science fiction": "science-fiction", "sci-fi & fantasy": "science-fiction", "action & adventure": "action", "comedy": "comédie", "adventure": "aventure"}


def ng(g):
    g = (g or "").lower()
    return NORM_GENRE.get(g, g)


def recalculer_listes():
    """Pré-calcul (nuit) : candidats films/séries avec leurs notes, et « recommandés » à partir des goûts. Résultat : tables listes."""
    films, series = sources_listes()
    pool = {}
    for tid, x in films.items():
        pool["movie:%d" % tid] = tid
    for tid in series:
        pool["tv:%d" % tid] = tid
    recents, vus, genres_pref = gouts()
    reco = {}
    for seed in recents:
        try:
            meta_film(seed)
        except Erreur:
            continue
        for r in lire("meta", "reco:movie:%d" % seed, 0) or []:
            if r["tmdb"] and r["tmdb"] not in vus:
                e = reco.setdefault(r["tmdb"], dict(r, score=0.0))
                e["score"] += 1.0 / (1 + r["rang"]) + (0.3 if r["src"] == "recommendations" else 0)
    ordre = sorted(reco.values(), key=lambda e: -e["score"])[:80]
    ecrire("listes", "recommandes", {"items": ordre, "genres": genres_pref, "seeds": recents})
    cle_reco = ["movie:%d" % e["tmdb"] for e in ordre]
    ecrire("listes", "pool", {"cles": list(pool), "reco": cle_reco})
    return pool, cle_reco


def noter_pool(pool, source):
    for cle in pool:
        with VERROU, db() as c:
            if not c.execute("SELECT 1 FROM suivi WHERE cle=?", (cle,)).fetchone():
                c.execute("INSERT INTO suivi VALUES (?,?,?)", (cle, int(time.time()), source))


# pwa-suite-20261224 : passe de nuit plus sobre (≈ 350 vérifications et ≈ 600 recherches C411 par nuit, plan/OPTIMISATION-20261223.md § 4),
# sans changer ce que voit jmorin sur une fiche : une fiche ouverte revérifie toujours un résultat de plus de 24 h (TTL_OK / TTL_KO,
# inchangés). Seule la PRÉ-vérification de nuit (pastilles des rangées) est espacée là où la disponibilité ne bouge presque plus :
#   - titre sorti depuis plus de NUIT_RECENT_J jours : « disponible » revu tous les NUIT_OK_VIEUX_J jours, « pas disponible » tous les NUIT_KO_VIEUX_J ;
#   - titre récent : « disponible » revu tous les NUIT_OK_RECENT_J jours ; « pas disponible » (ce qui peut arriver d'un jour à l'autre) chaque nuit ;
#   - jamais vérifié : cette nuit. Titres déjà chez toi ou demandés : plus vérifiés du tout (la fiche le dit sans indexeur).
NUIT_RECENT_J = int(E.get("DISPO_NUIT_RECENT_J", "120"))
NUIT_OK_VIEUX_J = int(E.get("DISPO_NUIT_OK_VIEUX_J", "14"))
NUIT_KO_VIEUX_J = int(E.get("DISPO_NUIT_KO_VIEUX_J", "7"))
NUIT_OK_RECENT_J = int(E.get("DISPO_NUIT_OK_RECENT_J", "2"))


def delai_nuit(m, v):
    """-> secondes après lesquelles la passe de nuit revérifie ce titre (une heure de marge : la passe dure jusqu'à 6 h)."""
    ttl = (TTL_OK if v["ok"] else TTL_KO) - 3600
    d = None
    for k in ("vid_monde", "cin_fr", "cin_monde", "sortie"):
        d = jour(m.get(k))
        if d:
            break
    if d and (aujourdhui() - d).days > NUIT_RECENT_J:
        jours = NUIT_OK_VIEUX_J if v["ok"] else NUIT_KO_VIEUX_J
    else:
        jours = NUIT_OK_RECENT_J if v["ok"] else 0
    return max(ttl, jours * 86400 - 3600)


def nuit(force_max=None):
    t0 = time.time()
    pool, cle_reco = recalculer_listes()
    harvest = sources_accueil()
    noter_pool(list(pool) + cle_reco, "liste")
    noter_pool(["%s:%d" % (g, t) for g, t in harvest], "accueil")
    with VERROU, db() as c:
        cles = [r[0] for r in c.execute("SELECT cle FROM suivi WHERE vu > ? ORDER BY vu DESC", (int(time.time()) - 14 * 86400,))]
    # priorité : titres de l'accueil / vus récemment d'abord, puis recommandations, puis listes
    ordre = list(dict.fromkeys(["%s:%d" % x for x in harvest] + cle_reco + cles))
    maxi = force_max or NUIT_MAX
    n_verif = 0
    evs = []
    for cle in ordre:
        genre, _, n = cle.partition(":")
        if genre not in ("movie", "tv") or not n.isdigit():
            continue
        tmdb = int(n)
        try:
            m = meta(genre, tmdb)
        except Erreur:
            continue
        if doit_chercher(genre, m):
            v = lire_verif(cle)
            if v and time.time() - v["maj"] < delai_nuit(m, v):   # pwa-suite-20261224 : délai selon l'âge du titre (voir delai_nuit)
                continue
            if n_verif >= maxi:
                continue
            try:
                if local(genre, tmdb):   # pwa-suite-20261224 : déjà chez toi ou demandé : la fiche le dit sans indexeur
                    continue
            except Exception:
                pass
            n_verif += 1
            evs.append(demander(genre, tmdb, 9))
    for ev in evs:
        ev.wait(3600)
    journaliser("nuit", "terminé : %d titres suivis, %d vérifications en %d s" % (len(ordre), n_verif, time.time() - t0))
    return {"suivis": len(ordre), "verifies": n_verif}


def planificateur():
    dernier = None
    while True:
        time.sleep(60)
        try:
            h = datetime.datetime.now()
            if h.strftime("%H:%M") >= NUIT_HEURE and dernier != h.date() and h.hour < 12:
                dernier = h.date()
                nuit()
        except Exception as e:
            log("planificateur : %s" % (e if isinstance(e, Erreur) else type(e).__name__))


def item_sortie(x, s):
    return {"type": x.get("type"), "tmdb": x.get("tmdb"), "titre": x.get("titre"), "annee": x.get("annee"), "poster": x.get("poster"), "fanart": x.get("fanart"),
            "resume": x.get("resume"), "note": x.get("note"), "votes": x.get("votes"), "genres": x.get("genres"), "langue": x.get("langue"), "pop": x.get("pop"),
            "sortie": x.get("sortie"), "statut": s}


def suggestions(source, genre_type="all", langue="", genre="", note_min=6.5, votes_min=300, limite=40):
    """source : disponibles | bientot | recommandes | cinema. Calcul à partir des statuts DÉJÀ en base (aucune recherche d'indexeur à l'affichage)."""
    note_min, votes_min, limite = float(note_min), int(votes_min), max(1, min(int(limite), 100))
    pool = lire("listes", "pool", 0) or {"cles": [], "reco": []}
    reco = lire("listes", "recommandes", 0) or {"items": [], "genres": []}
    gpref = {ng(g) for g in reco.get("genres") or []}
    cles = list(pool["cles"])
    if source == "recommandes":
        cles = ["movie:%d" % e["tmdb"] for e in reco.get("items", [])] + [c for c in cles if c.startswith("tv:")]
    with VERROU, db() as c:
        cles += [r[0] for r in c.execute("SELECT cle FROM suivi WHERE source IN ('accueil','api') AND vu > ?", (int(time.time()) - 14 * 86400,))]
    sortie, vus = [], set()
    recents, deja_vus, _ = gouts()
    for cle in dict.fromkeys(cles):
        g, _, n = cle.partition(":")
        if (genre_type not in ("all", "") and g != genre_type) or not n.isdigit():
            continue
        m = lire("meta", cle, 0)
        if not m:
            continue
        s = statut_cache(g, int(n))
        if not s or s["code"] in ("bib", "encours", "verif"):
            continue
        if m.get("note", 0) < note_min or (m.get("votes", 0) < votes_min and g == "movie"):
            continue
        if langue == "fr" and m.get("langue") != "fr" or langue == "vo" and m.get("langue") == "fr":
            continue
        if genre and ng(genre) not in {ng(x) for x in m.get("genres") or []}:
            continue
        if source == "disponibles" and s["code"] != "dispo":
            continue
        if source == "bientot" and s["code"] not in ("bientot", "cinema"):
            continue
        if source == "cinema" and s["code"] != "cinema":
            continue
        if source == "recommandes":
            if s["code"] in ("bientot", "cinema") or int(n) in deja_vus:
                continue
            bonus = 0.5 if gpref & {ng(x) for x in m.get("genres") or []} else 0
        else:
            bonus = 0
        sortie.append((bonus, m, s))
    if source == "bientot":
        sortie.sort(key=lambda t: (t[2].get("date") or "9999", -(t[1].get("pop") or 0)))
    elif source == "recommandes":
        rang = {"movie:%d" % e["tmdb"]: i for i, e in enumerate(reco.get("items", []))}
        sortie.sort(key=lambda t: (-t[0], rang.get("%s:%s" % (t[1]["type"], t[1]["tmdb"]), 999)))
    else:
        sortie.sort(key=lambda t: -((t[1].get("pop") or 0) + 4 * (t[1].get("note") or 0)))
    return [item_sortie(m, s) for _, m, s in sortie[:limite]]


def etat():
    with VERROU, db() as c:
        n = {t: c.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0] for t in ("meta", "verif", "suivi")}
        ok = c.execute("SELECT COUNT(*) FROM verif WHERE ok=1").fetchone()[0]
    return {"meta": n["meta"], "verifications": n["verif"], "dispo": ok, "suivis": n["suivi"], "file": FILE.qsize(), "recherches_heure": actes_recents("recherche"),
            "prises_heure": actes_recents("prise"), "nuit": NUIT_HEURE}
