# -*- coding: utf-8 -*-
"""media-stream : lecture de secours en STREAMING depuis AllDebrid (stdlib seule, aucun paquet externe).

GET /stream?tmdb=<id>&type=movie|episode[&s=<saison>&e=<épisode>][&title=&year=]  (jeton porteur, ou ?token=)
  1. métadonnées : lecture ponctuelle de Radarr (film) ou Sonarr (série) : titre, année, langue originale, genres (AUCUNE écriture) ;
  2. recherche des releases dans Prowlarr (C411 d'abord, puis TorrentLeech ; cadence limitée) ;
  3. classement selon les règles de langue/qualité de la maison, puis vérification du CACHE AllDebrid : magnet SANS trackers
     (donc sans passkey ; l'infohash vient du résultat Prowlarr ou du .torrent), « ready » dans la réponse de magnet/upload ;
     un magnet non caché est supprimé aussitôt ; seules les releases DÉJÀ EN CACHE sont retenues ;
  4. choix du fichier vidéo (le plus gros, ou l'épisode exact d'un pack), « unlock » -> URL HTTP directe renvoyée.
Cache des résultats : 24 h (échecs : 30 min). Les magnets AJOUTÉS PAR CE SERVICE sont supprimés après 72 h (jamais ceux de Decypharr :
un hash déjà présent dans le compte est réutilisé tel quel et jamais supprimé).
GET /cache?type=&tmdb=[&s=] (jeton) : résultats déjà résolus, sans recherche (19/12/2026, page 8480 et box).
GET /stream?…&hash=<infohash>[&kind=film|episode|pack] (pwa-versions-20261222) : CETTE release précise (« Choisir la version »), sans recherche.
GET /health (sans jeton). Aucun secret journalisé (ni URL débridée, ni lien Prowlarr)."""
import hashlib, hmac, json, os, re, sqlite3, threading, time, unicodedata
import urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

E = os.environ
RADARR = (E.get("RADARR_URL", "http://radarr:7878"), E.get("RADARR_API_KEY", ""))
SONARR = (E.get("SONARR_URL", "http://sonarr:8989"), E.get("SONARR_API_KEY", ""))
PROWLARR = (E.get("PROWLARR_URL", "http://prowlarr:9696"), E.get("PROWLARR_API_KEY", ""))
AD_BASE = E.get("ALLDEBRID_URL", "https://api.alldebrid.com")
AD_KEY = E.get("ALLDEBRID_API_KEY", "")
TOKEN = E["STREAM_API_TOKEN"]
if len(TOKEN) < 32:   # garde (revue 18/12/2026) : un jeton vide ouvrirait /stream sans authentification (compare_digest("", "") est vrai)
    raise SystemExit("STREAM_API_TOKEN absent ou trop court (32 caractères minimum) : arrêt")
DB = E.get("STREAM_ETAT", "/data/etat.db")
# ordre des indexeurs (C411 puis TorrentLeech) ; identifiants Prowlarr
INDEXEURS = [(int(x.split(":")[0]), x.split(":")[1]) for x in E.get("STREAM_INDEXEURS", "2:C411,1:TorrentLeech").split(",") if x]
TTL_OK, TTL_KO = 24 * 3600, 30 * 60
TTL_URL = int(E.get("STREAM_TTL_URL", "2400"))            # une URL débridée est réutilisée 40 min, puis re-débridée
GARDE_MAGNETS = 72 * 3600
PRISES_HEURE = int(E.get("STREAM_PRISES_HEURE", "4"))      # .torrent téléchargés par heure et par indexeur (le reste du quota est laissé à Radarr/Sonarr)
RES_MAX = int(E.get("STREAM_RES_MAX", "2160"))
GO_FILM = float(E.get("STREAM_MAX_GO_FILM", "35"))          # plafond « qualité max » (stream.env : 100 depuis V3-07, 19/12/2026)
GO_FILM_RAPIDE = float(E.get("STREAM_RAPIDE_GO_FILM", "35"))  # plafond du mode « rapide » (&mode=rapide) et seuil de l'indication
GO_EPISODE = float(E.get("STREAM_MAX_GO_EPISODE", "8"))
GO_PACK = float(E.get("STREAM_MAX_GO_PACK", "120"))
LOT = int(E.get("STREAM_LOT", "4"))                         # releases vérifiées par lot (.torrent téléchargés au plus LOT à la fois)
MAX_LOTS = int(E.get("STREAM_MAX_LOTS", "3"))
PAUSE_PROWLARR = float(E.get("STREAM_PAUSE_PROWLARR", "2.5"))
LIMITE_MAGNETS = 940
VERROU_DB, VERROU_PROW, SEM = threading.Lock(), threading.Lock(), threading.Semaphore(2)
_DERNIER_PROW = [0.0]
_EN_COURS = {}


def log(m):
    print(time.strftime("%Y-%m-%d %H:%M:%S ") + m, flush=True)



# # audit-securite-20261222 (M-7) : limiteur d'essais : table bornée (500 adresses), 10 échecs => 5 min ; le réseau de la maison, la station et le réseau Docker de la pile ne sont jamais limités
_ECHECS = {}
_MAISON = [__import__("ipaddress").ip_network(x) for x in ("10.0.0.0/24", "127.0.0.0/8", "172.31.90.0/24")]


def lim_maison(ip):
    try:
        a = __import__("ipaddress").ip_address(ip)
    except ValueError:
        return False
    return any(a in n for n in _MAISON)


def lim_bloque(ip):
    e = _ECHECS.get(ip)
    return bool(e and e[0] >= 10 and time.time() - e[1] < 300)


def lim_echec(ip):
    now = time.time()
    if len(_ECHECS) >= 500:
        for k in [k for k, v in list(_ECHECS.items()) if now - v[1] > 300]:
            _ECHECS.pop(k, None)
        while len(_ECHECS) >= 500:
            _ECHECS.pop(min(_ECHECS, key=lambda k: _ECHECS[k][1]), None)
    n, t = _ECHECS.get(ip, (0, 0))
    _ECHECS[ip] = ((n if now - t <= 300 else 0) + 1, now)

class Erreur(Exception):
    def __init__(self, msg, code=502):
        super().__init__(msg)
        self.code = code


# ---------------------------------------------------------------- état (cache, magnets ajoutés par nous)
def db():
    c = sqlite3.connect(DB, timeout=10)
    c.execute("CREATE TABLE IF NOT EXISTS resolu (cle TEXT PRIMARY KEY, quand INTEGER, ok INTEGER, json TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS magnets (id INTEGER PRIMARY KEY, hash TEXT, quand INTEGER)")
    c.execute("CREATE TABLE IF NOT EXISTS prises (indexeur INTEGER, quand INTEGER)")
    c.execute("CREATE TABLE IF NOT EXISTS journal (quand INTEGER, cle TEXT, resultat TEXT)")
    return c


def cache_lire(cle):
    with VERROU_DB, db() as c:
        r = c.execute("SELECT quand, ok, json FROM resolu WHERE cle=?", (cle,)).fetchone()
    if not r:
        return None
    if time.time() - r[0] > (TTL_OK if r[1] else TTL_KO):
        return None
    return {"quand": r[0], "ok": bool(r[1]), "d": json.loads(r[2])}


def cache_ecrire(cle, ok, d, ttl=None):
    q = int(time.time()) - ((TTL_OK if ok else TTL_KO) - ttl if ttl else 0)    # ttl : durée de validité plus courte que la normale
    with VERROU_DB, db() as c:
        c.execute("INSERT OR REPLACE INTO resolu VALUES (?,?,?,?)", (cle, q, int(ok), json.dumps(d, ensure_ascii=False)))
        c.execute("DELETE FROM resolu WHERE quand < ?", (int(time.time()) - 3 * TTL_OK,))


def cache_oublier(cle):
    with VERROU_DB, db() as c:
        c.execute("DELETE FROM resolu WHERE cle=?", (cle,))


def prises_recentes(idx):
    with VERROU_DB, db() as c:
        c.execute("DELETE FROM prises WHERE quand < ?", (int(time.time()) - 3600,))
        return c.execute("SELECT COUNT(*) FROM prises WHERE indexeur=?", (idx,)).fetchone()[0]


def prise_notee(idx):
    with VERROU_DB, db() as c:
        c.execute("INSERT INTO prises VALUES (?,?)", (idx, int(time.time())))


def magnet_note(id_, h):
    with VERROU_DB, db() as c:
        c.execute("INSERT OR REPLACE INTO magnets VALUES (?,?,?)", (int(id_), h, int(time.time())))


def journaliser(cle, resultat):
    with VERROU_DB, db() as c:
        c.execute("INSERT INTO journal VALUES (?,?,?)", (int(time.time()), cle, resultat[:300]))
        c.execute("DELETE FROM journal WHERE quand < ?", (int(time.time()) - 30 * 86400,))
    log("%s -> %s" % (cle, resultat[:200]))


# ---------------------------------------------------------------- HTTP
def http_json(url, entetes=None, donnees=None, delai=30):
    d = None if donnees is None else urllib.parse.urlencode(donnees, doseq=True).encode()
    r = urllib.request.Request(url, data=d, headers=entetes or {})
    try:
        with urllib.request.urlopen(r, timeout=delai) as f:
            return json.loads(f.read() or b"null")
    except urllib.error.HTTPError as e:
        raise Erreur("HTTP %s (%s)" % (e.code, urllib.parse.urlsplit(url).netloc), 502)
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise Erreur("service injoignable (%s)" % urllib.parse.urlsplit(url).netloc)


def arr(genre, chemin):
    base, cle = RADARR if genre == "movie" else SONARR
    return http_json(base + "/api/v3/" + chemin, {"X-Api-Key": cle, "Accept": "application/json"})


# ---------------------------------------------------------------- AllDebrid
def ad(chemin, donnees=None):
    d = http_json(AD_BASE + chemin, {"Authorization": "Bearer " + AD_KEY}, donnees or {}, 40)
    if not isinstance(d, dict) or d.get("status") != "success":
        e = (d or {}).get("error") or {}
        raise Erreur("AllDebrid : %s" % (e.get("code") or "réponse inattendue"))
    return d.get("data") or {}


def ad_magnets():
    return ad("/v4.1/magnet/status").get("magnets") or []


def ad_supprimer(id_):
    try:
        ad("/v4/magnet/delete", {"id": id_})
    except Erreur as e:
        log("suppression magnet %s : %s" % (id_, e))


def hashes_pris_par_arr(depuis):
    """Hash des releases prises (« grabbed ») par Radarr ou Sonarr depuis `depuis` : ces magnets servent à la médiathèque, on n'y touche jamais.
    Lève Erreur si Radarr/Sonarr ne répondent pas (alors aucun nettoyage)."""
    iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(depuis - 3600))
    pris = set()
    for g in ("movie", "tv"):
        for h in arr(g, "history/since?date=%s&eventType=1" % urllib.parse.quote(iso)) or []:
            if h.get("downloadId"):
                pris.add(h["downloadId"].lower())
    return pris


def nettoyer_magnets():
    """Supprime UNIQUEMENT les magnets ajoutés par ce service il y a plus de 72 h, sauf si Radarr/Sonarr ont pris la même release
    depuis (le magnet appartient alors à la médiathèque : il quitte simplement notre liste)."""
    with VERROU_DB, db() as c:
        vieux = c.execute("SELECT id, hash, quand FROM magnets WHERE quand < ?", (int(time.time()) - GARDE_MAGNETS,)).fetchall()
    if not vieux:
        return
    pris = hashes_pris_par_arr(min(v[2] for v in vieux))
    for id_, h, _ in vieux:
        if h.lower() in pris:
            log("magnet %s… repris par la médiathèque : conservé" % h[:8])
        else:
            ad_supprimer(id_)
            log("magnet de secours expiré supprimé (%s…)" % h[:8])
        with VERROU_DB, db() as c:
            c.execute("DELETE FROM magnets WHERE id=?", (id_,))


# ---------------------------------------------------------------- bencode (infohash d'un .torrent)
def _bdec(b, i=0):
    c = b[i:i + 1]
    if c == b"i":
        j = b.index(b"e", i)
        return int(b[i + 1:j]), j + 1
    if c == b"l":
        i += 1
        r = []
        while b[i:i + 1] != b"e":
            v, i = _bdec(b, i)
            r.append(v)
        return r, i + 1
    if c == b"d":
        i += 1
        r = {}
        while b[i:i + 1] != b"e":
            k, i = _bdec(b, i)
            v, i = _bdec(b, i)
            r[k] = v
        return r, i + 1
    j = b.index(b":", i)
    n = int(b[i:j])
    return b[j + 1:j + 1 + n], j + 1 + n


def infohash_torrent(b):
    if b[:1] != b"d":
        raise ValueError("pas un .torrent")
    i = 1
    while b[i:i + 1] != b"e":
        k, i = _bdec(b, i)
        debut = i
        _, i = _bdec(b, i)
        if k == b"info":
            return hashlib.sha1(b[debut:i]).hexdigest()
    raise ValueError("pas de dictionnaire info")


# ---------------------------------------------------------------- normalisation des titres
def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def titres_de(meta):
    vus, res = set(), []
    for t in [meta.get("title"), meta.get("originalTitle")] + [a.get("title") for a in (meta.get("alternateTitles") or [])[:12]]:
        n = norm(t or "")
        if len(n) >= 2 and n not in vus:
            vus.add(n)
            res.append(n)
    return res


# ---------------------------------------------------------------- règles de langue et de qualité (mêmes principes que les profils Recyclarr)
def categorie(meta):
    genres = {str(g).lower() for g in (meta.get("genres") or [])}
    langue = ((meta.get("originalLanguage") or {}).get("name") or "").strip().lower()
    if langue == "french":
        return "fr"
    if genres & {"animation", "anime"}:
        return "anime" if langue == "japanese" else "dessin_anime"
    return "vo"


def langue_release(nom):
    n = " " + norm(nom) + " "
    if re.search(r" multi(?! subs?) ", n) or " multi " in n:
        return "multi"
    if re.search(r" (vostfr|subfrench|vost|stfr|st fr|sub fr|subfr) ", n):
        return "vostfr"
    if re.search(r" (vff|vf2|vfi|vfq|vqf|vf|truefrench|french|fr) ", n):
        return "vf"
    return "vo"


SCORE_LANGUE = {   # (catégorie, langue) -> score ; VF seule = dernier recours (-300)
    "vo": {"multi": 500, "vostfr": 500, "vo": 0, "vf": -300},
    "anime": {"multi": 500, "vostfr": 500, "vo": 0, "vf": -300},
    "dessin_anime": {"multi": 1500, "vostfr": 0, "vo": 0, "vf": -300},
    "fr": {"multi": 0, "vostfr": 0, "vo": 0, "vf": 0},
}
REJET = re.compile(r"\b(cam|hdcam|camrip|telesync|hdts|tsrip|telecine|hdtc|dvdscr|scr|screener|r5|workprint|av1|3d|hsbs|h-?sbs|bdmv|"
                   r"upscaled?|ai[ .-]?upscale|sample|trailer|extras?|bd25|bd50|full[ .-]?bluray|complete[ .-]?bluray|br-?disk|iso)\b", re.I)


def analyse(nom):
    n = nom.lower()
    res = 2160 if re.search(r"2160p|\b4k\b|\buhd\b", n) else 1080 if re.search(r"1080[pi]", n) else 720 if "720p" in n else 480
    if re.search(r"remux", n):
        src = "remux"
    elif re.search(r"blu-?ray|bdrip|brrip|\bbd\b|uhd", n):
        src = "bluray"
    elif re.search(r"hdtv|pdtv|tvrip", n):
        src = "hdtv"
    elif re.search(r"dvd", n):
        src = "dvd"
    else:
        src = "web"
    tier = {("remux", 2160): 90, ("bluray", 2160): 85, ("web", 2160): 80, ("hdtv", 2160): 45,
            ("remux", 1080): 70, ("bluray", 1080): 65, ("web", 1080): 60, ("hdtv", 1080): 40,
            ("bluray", 720): 35, ("web", 720): 34, ("hdtv", 720): 20, ("remux", 720): 35}.get((src, res), 10 if src == "dvd" else 12)
    tech = 0
    if re.search(r"atmos|truehd|dts[ .-]?(hd|x)", n):
        tech += 5
    if re.search(r"\bdv\b|dolby[ .]?vision|dovi", n):
        tech += 3
    if re.search(r"hdr", n):
        tech += 2
    return {"res": res, "src": src, "tier": tier, "tech": tech}


def correspond(nom, meta, genre, s, e):
    """La release est-elle bien CE titre (et cette année / cette saison / cet épisode) ? -> (ok, kind) ; kind 'film'|'episode'|'pack'."""
    n = " " + norm(nom) + " "
    titres = titres_de(meta)
    if not any(n.startswith(" " + t + " ") or (" " + t + " ") in n[:len(t) + 40] for t in titres):
        return False, None
    if genre == "movie":
        an = meta.get("year")
        if an and not re.search(r"\b(%d|%d|%d)\b" % (an - 1, an, an + 1), nom):
            return False, None
        if re.search(r"\bs\d{1,2}e\d{1,3}\b", nom, re.I):
            return False, None
        return True, "film"
    # série : S01E01 exact, ou pack de la saison, ou intégrale
    ep = re.search(r"\bs(\d{1,2})[ ._-]?e(\d{1,3})(?:[ ._-]?e?(\d{1,3}))?\b", nom, re.I)
    if ep:
        if int(ep.group(1)) != s:
            return False, None
        a, b = int(ep.group(2)), int(ep.group(3) or ep.group(2))
        return (a <= e <= max(a, b)), "episode"
    m = re.search(r"\bs(\d{1,2})(?:[ ._-]?(?:-|à|a|to)[ ._-]?s?(\d{1,2}))?\b", nom, re.I)
    if m:
        d, f = int(m.group(1)), int(m.group(2) or m.group(1))
        return (d <= s <= f), "pack"
    if re.search(r"saison[ ._]?0*%d\b|season[ ._]?0*%d\b" % (s, s), nom, re.I):
        return True, "pack"
    if re.search(r"int[eé]grale|complete[ ._]series|complete[ ._]serie", nom, re.I):
        return True, "pack"
    return False, None


def candidats(releases, meta, genre, s, e, go_film=None):
    go_film = GO_FILM if go_film is None else go_film
    cat = categorie(meta)
    res = []
    vus = set()
    for r in releases:
        nom = r.get("title") or ""
        if REJET.search(nom):
            continue
        ok, kind = correspond(nom, meta, genre, s, e)
        if not ok:
            continue
        a = analyse(nom)
        if a["res"] > RES_MAX:
            continue
        go = (r.get("size") or 0) / 1e9
        if kind == "film" and go > go_film or kind == "episode" and go > GO_EPISODE or kind == "pack" and go > GO_PACK:
            continue
        lg = langue_release(nom)
        h = (r.get("infoHash") or "").lower()
        cle = h or r.get("guid") or nom
        if cle in vus:
            continue
        vus.add(cle)
        sc = SCORE_LANGUE[cat][lg] + a["tech"]
        # VF seule d'un titre étranger : en dernier recours (après tout ce qui contient la VO)
        dernier = 1 if (lg == "vf" and cat != "fr") else 0
        # un épisode isolé passe avant un pack à qualité égale (moins de risque de mauvais fichier)
        res.append({"r": r, "nom": nom, "kind": kind, "lang": lg, "tier": a["tier"], "score": sc, "go": go, "hash": h,
                    "cle": (-dernier, a["tier"], sc, 1 if kind != "pack" else 0, r.get("seeders") or 0)})
    res.sort(key=lambda x: x["cle"], reverse=True)
    return res


# ---------------------------------------------------------------- Prowlarr
def prowlarr_chercher(requete, idx, cats):
    with VERROU_PROW:                     # cadence : une recherche toutes les PAUSE_PROWLARR secondes au plus (trackers privés)
        a = time.time() - _DERNIER_PROW[0]
        if a < PAUSE_PROWLARR:
            time.sleep(PAUSE_PROWLARR - a)
        try:
            q = urllib.parse.urlencode({"query": requete, "type": "search", "limit": 100, "categories": cats, "indexerIds": idx})
            return http_json(PROWLARR[0] + "/api/v1/search?" + q, {"X-Api-Key": PROWLARR[1]}, None, 120) or []
        finally:
            _DERNIER_PROW[0] = time.time()


class LimitePrises(Exception):
    pass


def hash_depuis_torrent(r):
    """Télécharge le .torrent par Prowlarr (une « prise » sur le tracker) et en tire l'infohash. Le passkey ne sort jamais d'ici."""
    idx = r.get("indexerId")
    if prises_recentes(idx) >= PRISES_HEURE:
        raise LimitePrises("quota de %d prises/heure atteint" % PRISES_HEURE)
    u = r.get("downloadUrl") or ""
    p = urllib.parse.urlsplit(u)
    url = PROWLARR[0] + p.path + ("?" + p.query if p.query else "")
    req = urllib.request.Request(url, headers={"X-Api-Key": PROWLARR[1]})
    with VERROU_PROW:
        a = time.time() - _DERNIER_PROW[0]
        if a < 1.0:
            time.sleep(1.0 - a)
        try:
            with urllib.request.urlopen(req, timeout=60) as f:
                b = f.read(8_000_000)
        except urllib.error.HTTPError as ex:
            if ex.code == 429:
                raise LimitePrises("limite de prises de l'indexeur atteinte (Prowlarr 429)")
            raise Erreur("téléchargement .torrent : HTTP %s" % ex.code)
        finally:
            _DERNIER_PROW[0] = time.time()
    prise_notee(idx)
    return infohash_torrent(b)


# ---------------------------------------------------------------- choix du fichier dans un magnet
EXT_VIDEO = (".mkv", ".mp4", ".avi", ".m4v", ".ts", ".mov", ".wmv", ".webm")


def aplatir(noeuds, chemin=""):
    for n in noeuds or []:
        nom = n.get("n", "")
        if "e" in n:
            yield from aplatir(n["e"], chemin + nom + "/")
        else:
            yield {"nom": nom, "chemin": chemin + nom, "taille": n.get("s") or 0, "lien": n.get("l")}


def choisir_fichier(fichiers, genre, s, e, kind):
    vids = [f for f in fichiers if f["nom"].lower().endswith(EXT_VIDEO) and f.get("lien")
            and not re.search(r"\b(sample|trailer|extras?|featurette)\b", f["chemin"], re.I)]
    if genre == "movie":
        return max(vids, key=lambda f: f["taille"]) if vids else None
    pat = re.compile(r"(?<![0-9a-z])s0*%d[ ._-]?e0*%d(?![0-9])|(?<![0-9a-z])0*%dx0*%d(?![0-9])" % (s, e, s, e), re.I)
    sel = [f for f in vids if pat.search(f["chemin"])]
    if not sel and kind == "episode":
        sel = vids if len(vids) == 1 else []
    return max(sel, key=lambda f: f["taille"]) if sel else None


# ---------------------------------------------------------------- résolution
def verifier_cache(lot, deja):
    """lot : candidats avec hash. Renvoie {hash: {"id":..., "pret":bool, "notre":bool}}. Un magnet non prêt est supprimé aussitôt."""
    sortie = {}
    a_envoyer = []
    for c in lot:
        h = c["hash"]
        if h in deja:
            m = deja[h]
            sortie[h] = {"id": m["id"], "pret": m["statusCode"] == 4, "notre": False}
        else:
            a_envoyer.append(h)
    if a_envoyer:
        rep = ad("/v4/magnet/upload", {"magnets[]": ["magnet:?xt=urn:btih:" + h for h in a_envoyer]})
        for m in rep.get("magnets") or []:
            h = (m.get("hash") or "").lower()
            if m.get("error") or not m.get("id"):
                continue
            if m.get("ready"):
                sortie[h] = {"id": m["id"], "pret": True, "notre": True}
                magnet_note(m["id"], h)
            else:
                ad_supprimer(m["id"])          # non caché : jamais conservé (pas de téléchargement côté serveur AllDebrid)
                sortie[h] = {"id": None, "pret": False, "notre": False}
    return sortie


def debrider(magnet_id, genre, s, e, kind, go_film=None, sans_plafond=False):
    go_film = GO_FILM if go_film is None else go_film
    d = ad("/v4/magnet/files", {"id[]": [magnet_id]})
    ms = d.get("magnets") or []
    if not ms or ms[0].get("error"):
        return None
    fichiers = list(aplatir(ms[0].get("files")))
    f = choisir_fichier(fichiers, genre, s, e, kind)
    if not f:
        return None
    if not sans_plafond and (genre == "movie" and f["taille"] > go_film * 1.2e9 or genre != "movie" and f["taille"] > GO_EPISODE * 1.5e9):
        return None   # pwa-versions-20261222 : une version CHOISIE à la main (?hash=) n'a pas de plafond de taille
    u = ad("/v4/link/unlock", {"link": f["lien"]})
    if not u.get("link"):
        return None
    if u.get("delayed"):
        return None
    return {"url": u["link"], "fichier": u.get("filename") or f["nom"], "taille": u.get("filesize") or f["taille"], "lien": f["lien"]}


def metadonnees(genre, tmdb, titre, annee):
    try:
        if genre == "movie":
            m = arr("movie", "movie/lookup/tmdb?tmdbId=%d" % tmdb)
            if isinstance(m, list):
                m = m[0] if m else {}
        else:
            m = arr("tv", "series/lookup?term=tmdb:%d" % tmdb)
            m = (m[0] if isinstance(m, list) and m else m) or {}
    except Erreur as ex:
        log("métadonnées indisponibles (%s) : repli sur le titre fourni" % ex)
        m = {}
    if not m.get("title") and titre:
        m = dict(m, title=titre, year=annee or m.get("year"))
    if not m.get("title"):
        raise Erreur("titre TMDb %d introuvable (Radarr/Sonarr injoignables et aucun titre fourni)" % tmdb, 404)
    if not m.get("year") and annee:
        m["year"] = annee
    if titre and norm(titre) not in titres_de(m):      # titre localisé donné par Kodi : ajouté aux titres reconnus et recherchés
        m["alternateTitles"] = [{"title": titre}] + list(m.get("alternateTitles") or [])
        m["titre_kodi"] = titre
    return m


def requetes(meta, genre, s, e):
    t1 = meta.get("title") or ""
    t2 = meta.get("originalTitle") or meta.get("title") or ""
    noms = [t1] + ([t2] if norm(t2) != norm(t1) else [])
    tk = meta.get("titre_kodi")
    if tk and norm(tk) not in {norm(x) for x in noms}:
        noms.append(tk)
    an = meta.get("year")
    res = []
    for t in noms:
        if genre == "movie":
            res.append(("%s %s" % (t, an or "")).strip())
        else:
            res.append("%s S%02dE%02d" % (t, s, e))
    if genre != "movie":
        res.append("%s S%02d" % (noms[-1], s))
    return res


def resoudre(genre, tmdb, s, e, titre="", annee=0, mode="qualite"):
    go_film = GO_FILM_RAPIDE if mode == "rapide" else GO_FILM
    cle = "%s:%d:%d:%d" % (genre, tmdb, s, e) + (":rapide" if mode == "rapide" else "")
    t0 = time.time()
    c = cache_lire(cle)
    if c:
        if not c["ok"]:
            raise Erreur(c["d"].get("erreur", "aucune source en cache"), 404)
        d = c["d"]
        if time.time() - d.get("debride_le", 0) < TTL_URL and d.get("url"):
            return dict(d, cache_resultat=True)
        try:   # liens périmés : nouveau « unlock » du même fichier
            u = ad("/v4/link/unlock", {"link": d["lien"]})
            if u.get("link"):
                d = dict(d, url=u["link"], debride_le=time.time())
                cache_ecrire(cle, True, d)
                return dict(d, cache_resultat=True)
        except Erreur:
            pass
        cache_oublier(cle)
    meta = metadonnees(genre, tmdb, titre, annee)
    reqs = requetes(meta, genre, s, e)
    cats = "2000" if genre == "movie" else "5000"
    comptes = ad_magnets()
    if len(comptes) >= LIMITE_MAGNETS:
        raise Erreur("compte AllDebrid presque plein (%d magnets) : lecture de secours suspendue" % len(comptes), 503)
    deja = {(m.get("hash") or "").lower(): m for m in comptes if m.get("statusCode") == 4}
    essayes, vus, nb_releases, limite = set(), set(), 0, []
    for idx, nom_idx in INDEXEURS:
        pool = []
        for q in reqs:
            try:
                rel = prowlarr_chercher(q, idx, cats)
            except Erreur as ex:
                log("Prowlarr %s : %s" % (nom_idx, ex))
                break
            nb_releases += len(rel)
            pool += rel
            cands = candidats(pool, meta, genre, s, e, go_film)
            if cands and any(x["lang"] != "vf" for x in cands):
                break                          # des candidats avec la VO : inutile de multiplier les recherches (limite trackers)
        cands = [x for x in candidats(pool, meta, genre, s, e, go_film) if (x["hash"] or x["r"].get("downloadUrl"))]
        i = 0
        for _ in range(MAX_LOTS):
            lot = []
            while i < len(cands) and len(lot) < LOT:
                x = cands[i]
                i += 1
                if not x["hash"]:
                    try:
                        x["hash"] = hash_depuis_torrent(x["r"])
                    except LimitePrises as ex:
                        log("%s : %s" % (nom_idx, ex))
                        limite.append(nom_idx)
                        i = len(cands)           # on n'insiste pas auprès de ce tracker
                        break
                    except Exception as ex:
                        log("torrent illisible (%s)" % (ex if isinstance(ex, Erreur) else type(ex).__name__))
                        continue
                if x["hash"] in essayes:
                    continue
                essayes.add(x["hash"])
                lot.append(x)
            if not lot:
                break
            etat = verifier_cache(lot, deja)
            for x in lot:     # ordre de classement conservé
                m = etat.get(x["hash"])
                if not m or not m["pret"]:
                    continue
                try:
                    f = debrider(m["id"], genre, s, e, x["kind"], go_film)
                except Erreur as ex:
                    log("débridage : %s" % ex)
                    f = None
                if f:
                    d = {"ok": True, "url": f["url"], "lien": f["lien"], "fichier": f["fichier"], "taille": f["taille"],
                         "release": x["nom"], "indexeur": nom_idx, "langue": x["lang"], "categorie": categorie(meta),
                         "titre": meta.get("title"), "annee": meta.get("year"), "hash": x["hash"], "debride_le": time.time(),
                         "dans_compte": not m["notre"], "sous_titres": []}
                    cache_ecrire(cle, True, d)
                    journaliser(cle, "OK %s [%s %s] en %.1f s" % (x["nom"][:90], nom_idx, x["lang"], time.time() - t0))
                    return d
                if m["notre"]:
                    ad_supprimer(m["id"])
                    with VERROU_DB, db() as c2:
                        c2.execute("DELETE FROM magnets WHERE id=?", (m["id"],))
    msg = "aucune release en cache AllDebrid (%d résultats Prowlarr examinés)" % nb_releases
    if limite:
        msg += " ; quota de prises atteint sur %s (nouvel essai possible dans l'heure)" % ", ".join(sorted(set(limite)))
    cache_ecrire(cle, False, {"erreur": msg}, 300 if limite else None)
    journaliser(cle, "KO " + msg)
    raise Erreur(msg, 404)


def resoudre_hash(genre, tmdb, s, e, h, kind):
    """pwa-versions-20261222 : « Regarder cette version » : la release CHOISIE (infohash) au lieu de la meilleure. Aucune recherche Prowlarr.
    Même hygiène que resoudre() : magnet sans tracker, magnet non prêt supprimé aussitôt, magnets ajoutés suivis et supprimés après 72 h,
    ceux du compte (Decypharr) réutilisés et jamais supprimés. Cache sous la clé « hash:… » (jamais listé par /cache)."""
    cle = "hash:%s:%d:%d:%d:%s" % (genre, tmdb, s, e, h)
    c = cache_lire(cle)
    if c and c["ok"]:
        d = c["d"]
        if time.time() - d.get("debride_le", 0) < TTL_URL and d.get("url"):
            return dict(d, cache_resultat=True)
        try:
            u = ad("/v4/link/unlock", {"link": d["lien"]})
            if u.get("link"):
                d = dict(d, url=u["link"], debride_le=time.time())
                cache_ecrire(cle, True, d)
                return dict(d, cache_resultat=True)
        except Erreur:
            pass
        cache_oublier(cle)
    comptes = ad_magnets()
    if len(comptes) >= LIMITE_MAGNETS:
        raise Erreur("compte AllDebrid presque plein (%d magnets) : lecture suspendue" % len(comptes), 503)
    deja = {(m.get("hash") or "").lower(): m for m in comptes if m.get("statusCode") == 4}
    etat = verifier_cache([{"hash": h}], deja)
    m = etat.get(h)
    if not m or not m["pret"]:
        journaliser(cle, "KO version choisie pas en cache")
        raise Erreur("cette version n'est pas en cache chez le débrideur", 404)
    f = debrider(m["id"], genre, s, e, kind if kind in ("film", "episode", "pack") else ("film" if genre == "movie" else "pack"), sans_plafond=True)
    if not f:
        if m["notre"]:
            ad_supprimer(m["id"])
            with VERROU_DB, db() as c2:
                c2.execute("DELETE FROM magnets WHERE id=?", (m["id"],))
        raise Erreur("fichier vidéo introuvable dans cette version", 404)
    d = {"ok": True, "url": f["url"], "lien": f["lien"], "fichier": f["fichier"], "taille": f["taille"], "release": f["fichier"], "indexeur": "",
         "langue": langue_release(f["fichier"]), "hash": h, "debride_le": time.time(), "dans_compte": not m["notre"], "sous_titres": [], "choisie": True}
    cache_ecrire(cle, True, d)
    journaliser(cle, "OK version choisie %s" % f["fichier"][:90])
    return d


def resoudre_unique(genre, tmdb, s, e, titre, annee, mode="qualite"):
    cle = (genre, tmdb, s, e, mode)
    with VERROU_DB:
        ev = _EN_COURS.get(cle)
        if ev is None:
            _EN_COURS[cle] = ev = {"fin": threading.Event(), "res": None}
            premier = True
        else:
            premier = False
    if not premier:                          # même demande déjà en cours : on attend son résultat
        ev["fin"].wait(240)
        if ev["res"] is None:
            raise Erreur("délai dépassé", 504)
        if isinstance(ev["res"], Erreur):
            raise ev["res"]
        return ev["res"]
    try:
        with SEM:
            r = resoudre(genre, tmdb, s, e, titre, annee, mode)
        ev["res"] = r
        return r
    except Erreur as ex:
        ev["res"] = ex
        raise
    finally:
        ev["fin"].set()
        with VERROU_DB:
            _EN_COURS.pop(cle, None)


# ---------------------------------------------------------------- serveur
class H(BaseHTTPRequestHandler):
    server_version = "media-stream"
    protocol_version = "HTTP/1.1"
    timeout = 30      # audit-securite 22/12/2026 : une connexion muette ne garde plus un fil indéfiniment (conteneur à 128 Mo)

    def send_response(self, code, message=None):
        """audit-securite 22/12/2026 : en-têtes de sécurité sur toute réponse."""
        super().send_response(code, message)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'; base-uri 'none'; object-src 'none'")

    def log_message(self, f, *a):
        pass

    def rep(self, code, corps, extra=None):
        b = json.dumps(corps, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def autorise(self, q):
        # audit-securite-20261222 (M-7) : limiteur d'essais (M-7) : hors réseau de la maison / station, 10 jetons faux par adresse => refus 5 min
        ip = self.client_address[0]
        a = self.headers.get("Authorization", "")
        t = a[7:] if a.startswith("Bearer ") else (q.get("token") or [""])[0]
        maison = lim_maison(ip)
        if not maison and lim_bloque(ip):
            return False
        ok = hmac.compare_digest(t.encode(), TOKEN.encode())
        if not maison:
            if ok:
                _ECHECS.pop(ip, None)
            else:
                lim_echec(ip)
        return ok

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path == "/health":
            return self.rep(200, {"ok": True})
        if u.path in ("/", "/index.html"):        # 19/12/2026 (portails) : page d'accueil explicative, mêmes couleurs que 8480 et Ombi (aucune donnée)
            b = ACCUEIL.replace("{{HOTE}}", (lambda h: h if re.fullmatch(r"[A-Za-z0-9.\-]{1,80}", h) else "10.0.0.10")((self.headers.get("Host") or "10.0.0.10").split(":")[0])).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            return self.wfile.write(b)
        if u.path == "/cache":      # 19/12/2026 (portails) : résultats DÉJÀ résolus, sans aucune recherche ni « unlock » (jamais d'URL)
            if not self.autorise(q):
                return self.rep(401, {"ok": False, "erreur": "jeton refusé"})
            return self.rep(200, cache_public(q))
        if u.path == "/secours/index":   # 20/12/2026 (mode secours) : index fiches Kodi -> magnets AllDebrid, tiré par la box quand le PC est allumé
            if not self.autorise(q):                  # (écrit par scripts/secours-index.py ; ne contient ni clé ni lien débridé)
                return self.rep(401, {"ok": False, "erreur": "jeton refusé"})
            try:
                with open(os.path.join(os.path.dirname(DB), "secours-index.json"), "rb") as f:
                    b = f.read()
            except OSError:
                return self.rep(404, {"ok": False, "erreur": "index absent"})
            etag = '"%s"' % hashlib.sha256(b).hexdigest()[:32]
            if self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return self.wfile.write(b)
        if u.path != "/stream":
            return self.rep(404, {"ok": False, "erreur": "inconnu"})
        if not self.autorise(q):
            return self.rep(401, {"ok": False, "erreur": "jeton refusé"})
        try:
            genre = {"movie": "movie", "film": "movie", "episode": "tv", "tv": "tv"}[(q.get("type") or [""])[0]]
            tmdb = int((q.get("tmdb") or [""])[0])
            s = int((q.get("s") or ["0"])[0] or 0)
            e = int((q.get("e") or ["0"])[0] or 0)
            annee = int((q.get("year") or ["0"])[0] or 0)
            if genre == "tv" and (s < 0 or e < 1):
                raise ValueError
            mode = {"": "qualite", "qualite": "qualite", "max": "qualite", "rapide": "rapide"}[(q.get("mode") or [""])[0].lower()]
        except (KeyError, ValueError):
            return self.rep(400, {"ok": False, "erreur": "paramètres : tmdb, type=movie|episode, s et e pour un épisode, mode=qualite|rapide"})
        titre = (q.get("title") or [""])[0][:120]
        h = (q.get("hash") or [""])[0].lower()   # pwa-versions-20261222 : version choisie (infohash, 40 caractères hexadécimaux)
        if h and not re.fullmatch(r"[0-9a-f]{40}", h):
            return self.rep(400, {"ok": False, "erreur": "paramètre hash invalide"})
        try:
            if h:
                with SEM:
                    d = resoudre_hash(genre, tmdb, s, e, h, (q.get("kind") or [""])[0])
            else:
                d = resoudre_unique(genre, tmdb, s, e, titre, annee, mode)
        except Erreur as ex:
            return self.rep(ex.code, {"ok": False, "erreur": str(ex)})
        except Exception as ex:                   # jamais de trace complète (peut contenir des URL)
            log("erreur interne : %s" % type(ex).__name__)
            return self.rep(500, {"ok": False, "erreur": "erreur interne"})
        if (q.get("redirect") or [""])[0] == "1":
            return self.rep(302, {"ok": True}, {"Location": d["url"]})
        return self.rep(200, dict({k: v for k, v in d.items() if k != "lien"}, **indication(d, mode)))


ACCUEIL = """<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Lecture en streaming</title><meta name="theme-color" content="#000000"><style>
body{margin:0;background:#000;color:#f1ede4;font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;display:flex;min-height:100vh;align-items:center;justify-content:center;padding:16px;box-sizing:border-box}
main{max-width:520px;background:#0d0d0f;border:1px solid #26262a;border-radius:16px;padding:22px}
h1{font-size:1.25rem;font-weight:400;letter-spacing:.02em;margin:0 0 8px}p{color:#aaa598;font-weight:300;margin:8px 0}.pv{display:inline-block;min-width:20px;text-align:center;border-radius:6px;background:#2a1a08;border:1px solid #b86a1c;color:#ffb25e;font-weight:800;font-size:.75rem;padding:2px 5px}
a.b{display:inline-block;margin-top:12px;background:#D4A54A;color:#15100a;font-weight:650;text-decoration:none;padding:11px 16px;border-radius:10px}</style></head>
<body><main><h1>Lecture en streaming <span class="pv">A</span></h1>
<p>Ce service lit les films et épisodes directement depuis AllDebrid, sans les télécharger : il choisit la meilleure version en cache
(Dolby Vision FEL &gt; MEL &gt; P8 &gt; HDR10, TrueHD Atmos / DTS:X, règles de langue de la maison).</p>
<p>Il n'a pas d'interface à lui : on l'utilise depuis la télé (« Lire » dans Kodi) ou depuis la page « Mes demandes » (bouton « Regarder maintenant » d'une fiche).</p>
<a class="b" href="http://{{HOTE}}:8480/">Ouvrir « Mes demandes »</a></main></body></html>"""


def cache_public(q):
    """GET /cache?type=movie|tv&tmdb=<id>[&s=<saison>] -> {ok, items:[{s, e, mode, release, taille, go, langue, qualite, quand}]}.
    Lecture seule de la table « resolu » (résultats positifs encore valides) : ni Prowlarr, ni AllDebrid, ni lien débridé."""
    try:
        genre = {"movie": "movie", "film": "movie", "tv": "tv", "episode": "tv"}[(q.get("type") or [""])[0]]
        tmdb = int((q.get("tmdb") or [""])[0])
        s = (q.get("s") or [""])[0]
    except (KeyError, ValueError):
        return {"ok": False, "erreur": "paramètres : type, tmdb[, s]"}
    motif = "%s:%d:%s" % (genre, tmdb, ("%d:" % int(s)) if s.isdigit() else "")
    with VERROU_DB, db() as c:
        lignes = c.execute("SELECT cle, quand, json FROM resolu WHERE ok=1 AND cle LIKE ?", (motif + "%",)).fetchall()
    items = []
    for cle, quand, j in lignes:
        if time.time() - quand > TTL_OK:
            continue
        p = cle.split(":")
        d = json.loads(j)
        ind = indication(d, "rapide" if cle.endswith(":rapide") else "qualite")
        items.append({"s": int(p[2]), "e": int(p[3]), "mode": ind["mode"], "release": d.get("release") or d.get("fichier"), "taille": d.get("taille"),
                      "go": ind["go"], "qualite": ind["qualite"], "langue": d.get("langue"), "sous_titres": d.get("sous_titres"), "quand": quand})
    return {"ok": True, "items": items}


def indication(d, mode):
    """V3-07 (B2-24) : « rapide » ou « qualité max » pour l'interface (calculé à la réponse, donc aussi pour un résultat en cache).
    Lourd = fichier de plus de STREAM_RAPIDE_GO_FILM Go : meilleure qualité, mais démarrage et avance rapide plus lents (Wi-Fi de la box)."""
    go = (d.get("taille") or 0) / 1e9
    a = analyse(d.get("release") or d.get("fichier") or "")
    q = "%dp %s" % (a["res"], {"remux": "Remux", "bluray": "Blu-ray", "web": "WEB", "hdtv": "HDTV", "dvd": "DVD"}[a["src"]])
    lourd = go > GO_FILM_RAPIDE
    return {"mode": mode, "go": round(go, 1), "qualite": q, "profil": "qualite_max" if lourd else "rapide",
            "indication": ("Qualité max · %s · %.0f Go (démarrage plus lent)" if lourd else "Démarrage rapide · %s · %.0f Go") % (q, go),
            "alternative_rapide": lourd and mode != "rapide"}


def entretien():
    while True:
        try:
            nettoyer_magnets()
        except Exception as ex:
            log("entretien : %s" % type(ex).__name__)
        time.sleep(3600)


if __name__ == "__main__":
    db().close()
    threading.Thread(target=entretien, daemon=True).start()
    log("media-stream démarré (indexeurs : %s)" % ", ".join(n for _, n in INDEXEURS))
    ThreadingHTTPServer(("0.0.0.0", 8080), H).serve_forever()
