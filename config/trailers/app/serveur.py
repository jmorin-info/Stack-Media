#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""media-trailers : résolveur de bandes-annonces YouTube pour Kodi (14/12/2026). Bibliothèque standard + yt-dlp (CLI) + ffmpeg.

GET /trailer?k=<jeton>&tmdb=<id>&type=movie|tv[&yt=<videoId>][&lang=fr]   -> 302 vers /v/<id>.mp4?e=<expiration>&s=<signature>
GET /v/<id>.mp4?e=&s=      fichier mp4 progressif (H.264 <= 1080p + AAC), Range géré, URL signée (HMAC) et expirante
GET /health                 « ok » sans authentification (sonde du conteneur)
GET /status?k=<jeton>       état JSON (version yt-dlp, échecs consécutifs, cache)

Choix du film/série : si Kodi (TMDb Helper) fournit une vidéo en français (lang=fr), elle est prise telle quelle. Sinon, titre et année sont
demandés à Radarr (films) ou Sonarr (séries), puis recherche YouTube « <titre> <année> bande-annonce officielle VF » (VF officielle d'abord),
puis VO (« official trailer ») ; à défaut, l'identifiant fourni par Kodi. Résolution = téléchargement yt-dlp (vidéo H.264 + audio AAC) puis
assemblage ffmpeg sans ré-encodage, mis en cache 6 h sur le disque (plafond de taille) : le flux servi à la box est donc local, sans lien
googlevideo lié à l'adresse IP de la station.
Anti-bot YouTube (« Sign in to confirm you're not a bot ») : plusieurs clients yt-dlp essayés à la suite. Après 3 échecs consécutifs : ntfy.
Secrets (jeton, clé de signature, clés Radarr/Sonarr, jeton ntfy) : variables d'environnement, jamais journalisés.
environnement-20261225 (audit E9 : 2 à 15 s, 502 par moments) :
  - correspondance titre -> vidéo gardée 7 jours (MAP_TTL ; avant 6 h comme les fichiers) : plus de nouvelle recherche YouTube chaque soir ;
  - fichiers gardés 30 h (CACHE_TTL) et 3 Go (CACHE_MAX_MB) : les titres de l'accueil préparés au petit matin (scripts/trailers-preparer.py,
    media-trailers-preparer.timer) sont encore là le soir ;
  - échec retenu (data/echecs.json) : par vidéo et par titre ; 24 h pour une cause définitive (vidéo privée, retirée, indisponible ici) ou un
    second échec de suite ; 30 min pour un premier échec passager (403 et « format indisponible » sur les six clients : refus en rafale de
    YouTube, la même vidéo passe en général dans l'heure, constaté le 25/12 sur les 7 échecs de 10:45-10:49). Pendant ce temps : réponse
    immédiate (502, la page propose alors le lien YouTube) au lieu de six clients essayés à la suite.
"""
import hashlib, hmac, http.server, json, os, re, socketserver, subprocess, sys, threading, time, unicodedata, urllib.parse, urllib.request

PORT = int(os.environ.get("PORT", "8080"))
TOKEN = os.environ.get("TRAILERS_TOKEN", "")
SIGNKEY = os.environ.get("TRAILERS_SIGNKEY", "").encode()
CACHE = os.environ.get("CACHE_DIR", "/cache")
DATA = os.environ.get("DATA_DIR", "/data")
TTL = int(os.environ.get("CACHE_TTL", str(30 * 3600)))                # environnement-20261225 : 6 h -> 30 h (préparation du matin)
CACHE_MAX = int(os.environ.get("CACHE_MAX_MB", "3000")) * 1024 * 1024    # environnement-20261225 : 800 -> 3000 Mo (~80 bandes-annonces)
MAP_TTL = int(os.environ.get("MAP_TTL", str(7 * 86400)))                # environnement-20261225 : correspondance titre -> vidéo, 7 jours
ECHEC_COURT, ECHEC_LONG = 1800, 86400                                    # environnement-20261225 : échec passager 30 min, définitif ou répété 24 h
RADARR = os.environ.get("RADARR_URL", "http://radarr:7878"); RADARR_KEY = os.environ.get("RADARR_API_KEY", "")
SONARR = os.environ.get("SONARR_URL", "http://sonarr:8989"); SONARR_KEY = os.environ.get("SONARR_API_KEY", "")
NTFY_URL = os.environ.get("NTFY_URL", "http://ntfy:8080"); NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "media"); NTFY_TOKEN = os.environ.get("NTFY_TOKEN", "")
SEUIL_ALERTE = 3
CLIENTS = [None, "tv", "web_safari", "ios", "android_vr", "mweb"]   # None = défaut de yt-dlp ; les autres sont essayés si « not a bot »/échec
FORMAT = "bv*[vcodec^=avc1][height<=1080]+ba[ext=m4a]/b[ext=mp4][height<=1080]/bv*[height<=1080]+ba/b[height<=1080]"
EXCLUS = re.compile(r"r[ée]action|parodie|parody|fan.?made|fan.?trailer|analyse|explication|review|critique|\bavis\b|breakdown|recap|r[ée]sum[ée]|easter egg|"
                    r"gameplay|\bost\b|soundtrack|teaser reaction|concept|fanmade|what if|ending explained|theor", re.I)
SEM = threading.Semaphore(2)
VERROUS, VERROU_G = {}, threading.Lock()
ETAT_F = os.path.join(DATA, "etat.json")
MAP_F = os.path.join(DATA, "map.json")
ECHECS_F = os.path.join(DATA, "echecs.json")
DEFINITIF = re.compile(r"private video|video unavailable|removed|not available in your country|copyright|aucune bande-annonce", re.I)
ECHECS_AUTH = {}


def log(m):
    print(time.strftime("%Y-%m-%d %H:%M:%S ") + m, flush=True)


def lire_json(f, defaut):
    try:
        with open(f, encoding="utf-8") as h:
            return json.load(h)
    except (OSError, ValueError):
        return defaut


_ECRITURE = threading.Lock()


def ecrire_json(f, d):
    """REVUE-CODE M-5 (registre-20261219) : fichier temporaire unique et verrou (deux /trailer simultanés écrasaient le même .tmp)."""
    import tempfile
    with _ECRITURE:
        fd, t = tempfile.mkstemp(prefix=os.path.basename(f) + ".", suffix=".tmp", dir=os.path.dirname(f) or ".")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as h:
                json.dump(d, h, ensure_ascii=False)
            os.chmod(t, 0o644)
            os.replace(t, f)
        except BaseException:
            try:
                os.unlink(t)
            except OSError:
                pass
            raise


def ntfy(titre, msg, prio=4):
    if not NTFY_TOKEN:
        return
    try:
        r = urllib.request.Request("%s/%s" % (NTFY_URL, NTFY_TOPIC), data=msg.encode(),
                                   headers={"Authorization": "Bearer " + NTFY_TOKEN, "Title": titre,
                                            "Priority": str(prio), "Tags": "movie_camera,warning"})
        urllib.request.urlopen(r, timeout=10).read()
    except Exception as e:  # noqa
        log("ntfy : échec (%s)" % e)


def enregistrer_resultat(ok, detail=""):
    with VERROU_G:
        e = lire_json(ETAT_F, {})
        if ok:
            e.update(echecs=0, dernier_ok=int(time.time()), alerte=False)
        else:
            e["echecs"] = e.get("echecs", 0) + 1
            e["dernier_echec"] = int(time.time()); e["dernier_detail"] = detail[:300]
            if e["echecs"] >= SEUIL_ALERTE and not e.get("alerte"):
                e["alerte"] = True
                ntfy("Bandes-annonces : resolution en echec",
                     "media-trailers : %d echecs consecutifs (derniere cause : %s). yt-dlp est mis a jour chaque semaine (media-trailers-maj.timer) ; "
                     "voir CONFIG-APPLIQUEE.md s. 25." % (e["echecs"], detail[:160]))
        ecrire_json(ETAT_F, e)


# ------------------------------------------------------------------ échecs retenus (environnement-20261225)
def echec_retenu(cle):
    """Cause retenue pour `cle` (« vid:<id> » ou « titre:<type>.<tmdb> ») si l'échec court encore, sinon None."""
    e = lire_json(ECHECS_F, {}).get(cle)
    return e["cause"] if e and time.time() < e.get("jusqua", 0) else None


def retenir_echec(cle, cause):
    """Premier échec passager : 30 min ; cause définitive, ou nouvel échec dans les 24 h qui suivent un échec : 24 h."""
    with VERROU_G:
        d = lire_json(ECHECS_F, {})
        avant = d.get(cle)
        repete = bool(avant) and time.time() - avant.get("t", 0) < ECHEC_LONG
        duree = ECHEC_LONG if (DEFINITIF.search(cause or "") or repete) else ECHEC_COURT
        d[cle] = {"t": time.time(), "jusqua": time.time() + duree, "cause": (cause or "")[:160], "fois": (avant or {}).get("fois", 0) + 1 if repete else 1}
        d = {k: v for k, v in d.items() if time.time() - v.get("t", 0) < 2 * ECHEC_LONG}
        ecrire_json(ECHECS_F, d)
    return duree


def oublier_echec(cle):
    with VERROU_G:
        d = lire_json(ECHECS_F, {})
        if d.pop(cle, None) is not None:
            ecrire_json(ECHECS_F, d)


# ------------------------------------------------------------------ signatures
def signer(vid, exp):
    return hmac.new(SIGNKEY, ("%s.%d" % (vid, exp)).encode(), hashlib.sha256).hexdigest()[:32]


def jeton_ok(k):
    return bool(TOKEN) and hmac.compare_digest((k or "").encode(), TOKEN.encode())


# ------------------------------------------------------------------ métadonnées (Radarr / Sonarr)
def api(base, cle, chemin):
    r = urllib.request.Request(base + chemin, headers={"X-Api-Key": cle})
    return json.load(urllib.request.urlopen(r, timeout=20))


def metadonnees(tmdb, typ):
    """(titre, titre original, année) ou None."""
    try:
        if typ == "tv":
            d = api(SONARR, SONARR_KEY, "/api/v3/series/lookup?term=" + urllib.parse.quote("tmdb:%s" % tmdb))
            d = d[0] if d else None
            return (d["title"], d.get("originalTitle") or d["title"], d.get("year")) if d else None
        d = api(RADARR, RADARR_KEY, "/api/v3/movie/lookup/tmdb?tmdbId=%s" % tmdb)
        return (d["title"], d.get("originalTitle") or d["title"], d.get("year")) if d else None
    except Exception as e:  # noqa
        log("métadonnées %s/%s : %s" % (typ, tmdb, type(e).__name__))
        return None


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


# ------------------------------------------------------------------ yt-dlp
def ytdlp(args, timeout=90):
    p = subprocess.run(["yt-dlp", "--no-warnings", "--no-playlist", "--socket-timeout", "20"] + args, capture_output=True, text=True, timeout=timeout,
                       env=dict(os.environ, HOME="/tmp", XDG_CACHE_HOME=os.path.join(DATA, "ytcache")))
    return p.returncode, p.stdout, p.stderr


def rechercher(requete, n=8):
    try:
        rc, out, err = ytdlp(["--flat-playlist", "-J", "--playlist-end", str(n), "ytsearch%d:%s" % (n, requete)], 60)
        return json.loads(out).get("entries") or [] if rc == 0 and out else []
    except Exception as e:  # noqa
        log("recherche : %s" % type(e).__name__)
        return []


def choisir(entrees, titre, titre_orig, annee, vf):
    """Meilleure entrée de recherche : durée 40-330 s, titre reconnu, pas de réaction/analyse ; VF d'abord si vf."""
    mots = [m for m in norm(titre).split() if len(m) > 1] or norm(titre).split()
    mots_o = [m for m in norm(titre_orig).split() if len(m) > 1]
    best, bs = None, 0
    for e in entrees:
        t = e.get("title") or ""
        nt = " " + norm(t) + " "
        d = e.get("duration") or 0
        if not e.get("id") or (d and not 40 <= d <= 330) or EXCLUS.search(t):
            continue
        ok = sum(1 for m in mots if " " + m + " " in nt) >= max(1, int(len(mots) * 0.6)) or \
            (mots_o and sum(1 for m in mots_o if " " + m + " " in nt) >= max(1, int(len(mots_o) * 0.6)))
        if not ok:
            continue
        s = 1
        if re.search(r"bande.?annonce|trailer|teaser", t, re.I): s += 2
        if re.search(r"officiel|official", t, re.I): s += 2
        if annee and str(annee) in t: s += 1
        if vf:
            if re.search(r"\bvf\b|fran[cç]ais|\bfr\b|version fran", t, re.I): s += 4
            if re.search(r"vostfr|vost\b|sous.?titr|\bvo\b|english", t, re.I): s -= 6   # V2-09 (B3-23) : une VOST n'est jamais retenue comme VF
        else:
            if re.search(r"vostfr|sous.?titr", t, re.I): s += 2
        if re.search(r"trilogie|saga|coffret|int[ée]grale|collection", t, re.I): s -= 3
        if re.search(r"teaser", t, re.I) and not re.search(r"bande.?annonce|trailer", t, re.I): s -= 1
        if s > bs:
            best, bs = e, s
    return best, bs


def trouver_video(tmdb, typ, yt, lang, ignorer_cache=False):
    """Identifiant YouTube retenu (ou None). Journalise le raisonnement sans secret."""
    cle = "%s.%s" % (typ, tmdb)
    cache = lire_json(MAP_F, {})
    c = cache.get(cle)
    if c and not ignorer_cache and time.time() - c["t"] < MAP_TTL and c.get("yt"):
        return c["yt"]
    choix = None
    if yt and lang == "fr":
        choix = yt                                    # TMDb Helper a déjà trouvé une bande-annonce française
    elif tmdb:
        m = metadonnees(tmdb, typ)
        if m:
            titre, orig, annee = m
            suffixe = "série " if typ == "tv" else ""
            e, s = choisir(rechercher(("%s %s%s bande-annonce officielle VF" % (titre, suffixe, annee or "")).replace("  ", " ")), titre, orig, annee, True)
            if e and not re.search(r"vostfr|vost\b|sous.?titr", e.get("title", ""), re.I) and (s >= 7 or re.search(r"\bvf\b|fran[cç]ais", e.get("title", ""), re.I)):
                choix = e["id"]; log("%s %s : VF « %s » (score %d)" % (typ, tmdb, e.get("title", "")[:70], s))
            elif yt:
                choix = yt                            # pas de VF trouvée : la bande-annonce choisie par TMDb Helper (VO officielle)
            else:
                e, s = choisir(rechercher(("%s %s%s official trailer" % (orig, suffixe, annee or "")).replace("  ", " ")), titre, orig, annee, False)
                choix = e["id"] if e else None
                if e:
                    log("%s %s : VO « %s » (score %d)" % (typ, tmdb, e.get("title", "")[:70], s))
        else:
            choix = yt
    else:
        choix = yt
    if choix:
        cache[cle] = {"yt": choix, "t": time.time()}
        cache = {k: v for k, v in cache.items() if time.time() - v["t"] < MAP_TTL}
        ecrire_json(MAP_F, cache)
    return choix


def fichier_cache(vid):
    return os.path.join(CACHE, vid + ".mp4")


def purger():
    fichiers = []
    for n in os.listdir(CACHE):
        p = os.path.join(CACHE, n)
        try:
            st = os.stat(p)
        except OSError:
            continue
        if time.time() - st.st_mtime > TTL or n.endswith((".part", ".ytdl", ".temp.mp4")) and time.time() - st.st_mtime > 900:
            try: os.remove(p)
            except OSError: pass
        else:
            fichiers.append((st.st_mtime, st.st_size, p))
    total = sum(f[1] for f in fichiers)
    for mt, sz, p in sorted(fichiers):
        if total <= CACHE_MAX:
            break
        try: os.remove(p); total -= sz
        except OSError: pass


def telecharger(vid):
    """Télécharge + assemble. Renvoie le chemin du mp4 ou lève RuntimeError(cause)."""
    dest = fichier_cache(vid)
    if os.path.exists(dest) and time.time() - os.stat(dest).st_mtime < TTL:
        return dest
    r = echec_retenu("vid:" + vid)
    if r:
        raise RuntimeError("échec retenu : " + r)
    with VERROU_G:
        v = VERROUS.setdefault(vid, threading.Lock())
    with v, SEM:
        if os.path.exists(dest) and time.time() - os.stat(dest).st_mtime < TTL:
            return dest
        derniere = ""
        for client in CLIENTS:
            args = ["-f", FORMAT, "-S", "res:1080,proto:https,vcodec:avc1", "-N", "4", "--merge-output-format", "mp4", "--max-filesize", "150M", "--match-filter", "duration<=400", "--no-part",
                    "--postprocessor-args", "Merger+ffmpeg:-c copy -movflags +faststart", "-o", os.path.join(CACHE, vid + ".%(ext)s")]
            if client:
                args += ["--extractor-args", "youtube:player_client=" + client]
            try:
                rc, out, err = ytdlp(args + ["https://www.youtube.com/watch?v=" + vid], 240)
            except subprocess.TimeoutExpired:
                derniere = "délai dépassé (client %s)" % (client or "défaut"); continue
            if rc == 0 and os.path.exists(dest):
                os.utime(dest, None)
                return dest
            derniere = ((err.strip().splitlines() or ["échec"])[-1])[:200]
            log("yt-dlp %s client=%s : %s" % (vid, client or "défaut", derniere))
            if re.search(r"private video|video unavailable|removed|not available in your country|copyright", derniere, re.I):
                break                       # inutile d'insister : la vidéo elle-même est indisponible
        d = retenir_echec("vid:" + vid, derniere)
        log("yt-dlp %s : échec retenu %d min" % (vid, d // 60))
        raise RuntimeError(derniere or "échec inconnu")


# ------------------------------------------------------------------ serveur HTTP
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "media-trailers"
    timeout = 30      # audit-securite 22/12/2026 : une connexion muette ne garde plus un fil indéfiniment

    def send_response(self, code, message=None):
        """audit-securite 22/12/2026 : en-têtes de sécurité sur toute réponse."""
        super().send_response(code, message)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'; base-uri 'none'; object-src 'none'")

    def log_message(self, f, *a):   # journal sans la requête (elle contient le jeton) : méthode, chemin sans paramètres, code
        try:
            log("%s %s %s" % (self.command, self.path.split("?")[0], a[1] if len(a) > 1 else ""))
        except Exception:  # noqa
            pass

    def rep(self, code, corps=b"", ctype="text/plain; charset=utf-8", extra=None):
        if isinstance(corps, str):
            corps = corps.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corps)

    do_HEAD = lambda self: self.do_GET()  # noqa

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        ip = self.client_address[0]
        try:
            if u.path == "/health":
                return self.rep(200, "ok")
            if u.path.startswith("/v/"):
                return self.servir(u.path, q)
            if u.path in ("/trailer", "/status"):
                if ECHECS_AUTH.get(ip, (0, 0))[0] >= 10 and time.time() - ECHECS_AUTH[ip][1] < 300:
                    return self.rep(429, "trop d'essais")
                if not jeton_ok(q.get("k")):
                    if len(ECHECS_AUTH) >= 500:   # audit-securite-20261222 : table bornée (purge des entrées de plus de 5 min)
                        for k in [k for k, v in list(ECHECS_AUTH.items()) if time.time() - v[1] > 300]: ECHECS_AUTH.pop(k, None)
                        while len(ECHECS_AUTH) >= 500: ECHECS_AUTH.pop(min(ECHECS_AUTH, key=lambda k: ECHECS_AUTH[k][1]), None)
                    n, _ = ECHECS_AUTH.get(ip, (0, 0)); ECHECS_AUTH[ip] = (n + 1, time.time())
                    return self.rep(403, "jeton invalide")
                ECHECS_AUTH.pop(ip, None)
                return self.statut() if u.path == "/status" else self.trailer(q)
            return self.rep(404, "inconnu")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa
            log("erreur : %s %s" % (type(e).__name__, str(e)[:120]))
            try: self.rep(500, "erreur interne")
            except Exception: pass

    def statut(self):
        e = lire_json(ETAT_F, {})
        n = [f for f in os.listdir(CACHE) if f.endswith(".mp4")]
        v = subprocess.run(["yt-dlp", "--version"], capture_output=True, text=True).stdout.strip()
        ec = lire_json(ECHECS_F, {})
        e.update(ytdlp=v, en_cache=len(n), echecs_retenus=sum(1 for x in ec.values() if time.time() < x.get("jusqua", 0)))
        return self.rep(200, json.dumps(e), "application/json")

    def trailer(self, q):
        typ = "tv" if q.get("type") in ("tv", "show", "series") else "movie"
        tmdb = re.sub(r"\D", "", q.get("tmdb", ""))[:10]
        yt = q.get("yt", "")
        yt = yt if re.fullmatch(r"[A-Za-z0-9_-]{11}", yt) else ""
        if not (yt or tmdb):
            return self.rep(400, "tmdb ou yt requis")
        cle_t = "titre:%s.%s" % (typ, tmdb or yt)
        r = echec_retenu(cle_t)
        if r:                                         # environnement-20261225 : réponse immédiate, la page propose le lien YouTube
            log("%s %s : échec retenu (%s)" % (typ, tmdb or yt, r[:60]))
            return self.rep(404 if DEFINITIF.search(r) and "aucune bande-annonce" in r else 502, "résolution impossible (échec récent)")
        purger()
        vid = trouver_video(tmdb, typ, yt, (q.get("lang") or "").lower()[:2])
        if not vid:
            enregistrer_resultat(False, "aucune bande-annonce trouvée (%s %s)" % (typ, tmdb))
            retenir_echec(cle_t, "aucune bande-annonce trouvée")
            return self.rep(404, "aucune bande-annonce")
        try:
            try:
                telecharger(vid)
            except RuntimeError:
                if not tmdb and not yt:
                    raise
                # choix rejeté (trop long, indisponible, bloqué) : repli sur l'identifiant fourni par Kodi, puis sur une recherche « official trailer »
                if yt and vid != yt:
                    log("%s %s : choix rejeté, repli sur l'identifiant fourni" % (typ, tmdb)); vid = yt
                else:
                    m = metadonnees(tmdb, typ) if tmdb else None
                    e, _s = choisir(rechercher("%s %s official trailer" % (m[1], m[2] or "")), m[0], m[1], m[2], False) if m else (None, 0)
                    if not e or e["id"] == vid:
                        raise
                    log("%s %s : repli sur « %s »" % (typ, tmdb, e.get("title", "")[:60])); vid = e["id"]
                try:
                    telecharger(vid)
                except RuntimeError:
                    if not (yt and vid == yt and tmdb):
                        raise
                    m = metadonnees(tmdb, typ)
                    e, _s = choisir(rechercher("%s %s official trailer" % (m[1], m[2] or "")), m[0], m[1], m[2], False) if m else (None, 0)
                    if not e or e["id"] == vid:
                        raise
                    log("%s %s : identifiant fourni rejeté, repli sur « %s »" % (typ, tmdb, e.get("title", "")[:60])); vid = e["id"]
                    telecharger(vid)
                c = lire_json(MAP_F, {}); c["%s.%s" % (typ, tmdb)] = {"yt": vid, "t": time.time()}; ecrire_json(MAP_F, c)
        except Exception as e:  # noqa
            if not str(e).startswith("échec retenu"):
                enregistrer_resultat(False, str(e))
            retenir_echec(cle_t, str(e))
            # le choix mémorisé est invalidé : le prochain essai peut retenir une autre vidéo
            c = lire_json(MAP_F, {}); c.pop("%s.%s" % (typ, tmdb), None); ecrire_json(MAP_F, c)
            return self.rep(502, "résolution impossible")
        enregistrer_resultat(True)
        oublier_echec(cle_t)
        exp = int(time.time()) + 3600
        self.rep(302, "", extra={"Location": "/v/%s.mp4?e=%d&s=%s" % (vid, exp, signer(vid, exp))})

    def servir(self, chemin, q):
        m = re.fullmatch(r"/v/([A-Za-z0-9_-]{11})\.mp4", chemin)
        try:
            exp = int(q.get("e", "0"))
        except ValueError:
            exp = 0
        if not m or exp < time.time() or not hmac.compare_digest(q.get("s", ""), signer(m.group(1), exp)):
            return self.rep(404, "lien invalide ou expiré")   # V2-09 (B2-04) : 404, plus de 403 dans kodi.log
        p = fichier_cache(m.group(1))
        try:
            taille = os.path.getsize(p)
        except OSError:
            return self.rep(404, "absent du cache")
        deb, fin, code = 0, taille - 1, 200
        r = self.headers.get("Range", "")
        mm = re.fullmatch(r"bytes=(\d*)-(\d*)", r.strip())
        if mm and (mm.group(1) or mm.group(2)):
            if mm.group(1):
                deb = int(mm.group(1)); fin = int(mm.group(2)) if mm.group(2) else taille - 1
            else:
                deb = max(0, taille - int(mm.group(2)))
            fin = min(fin, taille - 1)
            if deb > fin:
                return self.rep(416, "", extra={"Content-Range": "bytes */%d" % taille})
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", "video/mp4"); self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(fin - deb + 1)); self.send_header("Cache-Control", "no-store")
        if code == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (deb, fin, taille))
        self.end_headers()
        if self.command == "HEAD":
            return
        self.connection.settimeout(300)     # audit-securite 22/12/2026 : 30 s pour l'en-tête de requête, mais une lecture en pause (Kodi) ne coupe pas le flux avant 5 min
        with open(p, "rb") as f:
            f.seek(deb); reste = fin - deb + 1
            while reste > 0:
                b = f.read(min(262144, reste))
                if not b:
                    break
                self.wfile.write(b); reste -= len(b)


class Serveur(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):   # coupures de connexion du lecteur (saut, arrêt) : sans trace
        if not isinstance(sys.exc_info()[1], (ConnectionError, BrokenPipeError, TimeoutError)):
            log("erreur de connexion : %s" % type(sys.exc_info()[1]).__name__)
    allow_reuse_address = True


if __name__ == "__main__":
    if not TOKEN or not SIGNKEY:
        sys.exit("TRAILERS_TOKEN et TRAILERS_SIGNKEY requis")
    os.makedirs(CACHE, exist_ok=True); os.makedirs(DATA, exist_ok=True)
    log("media-trailers démarré (port %d, cache %s, TTL %d s)" % (PORT, CACHE, TTL))
    Serveur(("0.0.0.0", PORT), H).serve_forever()
