#!/usr/bin/env python3
"""Banc de rapatrier.py, HORS PRODUCTION (rapatriement-20261219).

Tout est faux et local : Radarr, Sonarr, Kodi (JSON-RPC), WebDAV de Decypharr et ntfy sont des serveurs HTTP de ce banc (127.0.0.1,
ports libres) ; le « montage AllDebrid », le pool, le Trident, la corbeille, le registre, l'état d'intégrité et KODI-VERROU sont des
dossiers sous un répertoire de travail jetable ; ffprobe est remplacé par une fausse sonde (lit l'en-tête du faux fichier vidéo).
Le scénario « deux branches » monte un VRAI mergerfs sur deux tmpfs (démontés à la fin). Aucune requête vers la box, Radarr, Sonarr,
Decypharr ni ntfy réels ; aucun secret lu (faux secrets/*.env du banc).

usage : python3 -I banc.py <dossier_de_travail_vide> [scenario ...]
"""
import base64, fcntl, hashlib, http.server, json, os, re, shutil, signal, subprocess, sys, threading, time, urllib.parse
import tempfile as _tf
os.environ.setdefault("MEDIA_DECISIONS_DITES", _tf.mkdtemp(prefix="dites-essai-"))   # environnement-20261225 : décisions « dites » des essais hors des vrais journaux (le 25/12, Digger et « Serie S08E08 » y étaient écrits)

SCRIPT = os.environ.get("BANC_SCRIPT") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "rapatrier.py")   # BANC_SCRIPT : copie à éprouver
STATION = "10.0.0.10"
MO = 1024 * 1024
RESULTATS = []


def ok(nom, cond, detail=""):
    RESULTATS.append((nom, bool(cond), detail))
    print(("  OK   " if cond else "  ÉCHEC ") + nom + (" — " + str(detail)[:300] if detail and not cond else ""), flush=True)
    return cond


# ------------------------------------------------------------------------------------------------ faux serveurs
class Etat:
    def __init__(self, racine, pool):
        self.racine, self.pool = racine, pool
        self.films, self.series, self.episodes, self.efichiers = {}, {}, {}, {}
        self.kodi_films, self.kodi_appels, self.ntfy = {}, [], []
        self.lecture = False
        self.radarr_refuse = False
        self.scan_vide = False
        self.panne = False                # faux Radarr/Sonarr : 503 sur tout (service tombé)
        self.panne_apres_put = False      # … à partir du premier PUT d'un film vers le pool (N1)
        self.piege_incomplet = False      # GET /movie?tmdbId= : réponse tronquée (http.client.IncompleteRead) (P2)
        self.piege_series = False         # GET /series : JSON inattendu (liste de chaînes -> AttributeError) (P2)
        self.commandes = []
        self.ecritures_arr = []
        self.verrou = threading.Lock()
        self.prochain = 1000

    def nid(self):
        self.prochain += 1
        return self.prochain

    def hote(self, c):
        for a, h in (("/data/library/", self.pool + "/"), ("/data/trident/films/", self.racine + "/trident/Films/"),
                     ("/data/trident/series/", self.racine + "/trident/Séries/")):
            if c.startswith(a):
                return h + c[len(a):]
        return None

    def conteneur(self, h):
        for a, b in (("/data/library/", self.pool + "/"), ("/data/trident/films/", self.racine + "/trident/Films/")):
            if h.startswith(b):
                return a + h[len(b):]
        return None

    def smb_hote(self, s):
        for a, b in (("smb://%s/media/" % STATION, self.pool + "/"), ("smb://%s/trident/films/" % STATION, self.racine + "/trident/Films/"),
                     ("smb://%s/trident/series/" % STATION, self.racine + "/trident/Séries/")):
            if s.startswith(a):
                return b + s[len(a):]
        return None

    def hote_smb(self, h):
        for a, b in (("smb://%s/media/" % STATION, self.pool + "/"), ("smb://%s/trident/films/" % STATION, self.racine + "/trident/Films/")):
            if h.startswith(b):
                return a + h[len(b):]
        return None


RACINE_BANC = {}


def taille(h):
    """Taille vue par un conteneur : un lien /mnt/debrid/... est suivi dans le faux montage du banc."""
    try:
        if h and os.path.islink(h) and os.readlink(h).startswith("/mnt/debrid/"):
            return os.stat(RACINE_BANC["r"] + "/debrid/" + os.readlink(h)[len("/mnt/debrid/"):]).st_size
        return os.stat(h).st_size
    except (OSError, TypeError):
        return None


class ServeurBanc(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError)):     # client tué exprès (coupures) : sans intérêt
            super().handle_error(request, client_address)


def faire_serveurs(E):
    class Arr(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def rep(self, code, d):
            b = json.dumps(d).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def corps(self):
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"null")

        def film(self, m):
            d = dict(m)
            f = m.get("movieFile")
            d["hasFile"] = bool(f)
            return d

        def do_GET(self):
            with E.verrou:
                if E.panne:
                    return self.rep(503, {})
                u = urllib.parse.urlparse(self.path)
                q = dict(urllib.parse.parse_qsl(u.query))
                p = u.path
                if E.piege_incomplet and p == "/radarr/api/v3/movie" and "tmdbId" in q:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", "500")
                    self.end_headers()
                    self.wfile.write(b'[{"id": 12')
                    self.close_connection = True
                    return
                if E.piege_series and p == "/sonarr/api/v3/series":
                    return self.rep(200, ["piege", "piege"])
                if p.startswith("/radarr/api/v3"):
                    p = p[len("/radarr/api/v3"):]
                    m = re.fullmatch(r"/movie/(\d+)", p)
                    if m:
                        f = E.films.get(int(m.group(1)))
                        return self.rep(200, self.film(f)) if f else self.rep(404, {})
                    if p == "/movie":
                        return self.rep(200, [self.film(f) for f in E.films.values() if "tmdbId" not in q or f["tmdbId"] == int(q["tmdbId"])])
                    if re.fullmatch(r"/command/\d+", p):
                        return self.rep(200, {"id": int(p.split("/")[-1]), "status": "completed"})
                if p.startswith("/sonarr/api/v3"):
                    p = p[len("/sonarr/api/v3"):]
                    m = re.fullmatch(r"/(series|episode|episodefile)/(\d+)", p)
                    if m:
                        d = {"series": E.series, "episode": E.episodes, "episodefile": E.efichiers}[m.group(1)].get(int(m.group(2)))
                        return self.rep(200, d) if d else self.rep(404, {})
                    if p == "/series":
                        return self.rep(200, list(E.series.values()))
                    if p in ("/episode", "/episodefile"):
                        src = E.episodes if p == "/episode" else E.efichiers
                        return self.rep(200, [x for x in src.values() if x["seriesId"] == int(q["seriesId"])])
                    if re.fullmatch(r"/command/\d+", p):
                        return self.rep(200, {"id": int(p.split("/")[-1]), "status": "completed"})
                return self.rep(404, {})

        def do_PUT(self):
            with E.verrou:
                if E.panne:
                    return self.rep(503, {})
                u = urllib.parse.urlparse(self.path)
                m = re.fullmatch(r"/radarr/api/v3/movie/(\d+)", u.path)
                if not m:
                    return self.rep(404, {})
                c = self.corps()
                E.ecritures_arr.append(("PUT", self.path, c.get("path")))
                assert "moveFiles=false" in u.query
                E.films[int(m.group(1))]["path"] = c["path"]
                if E.panne_apres_put and c["path"].startswith("/data/library/"):
                    E.panne = True            # le PUT est passé, puis Radarr tombe (N1)
                return self.rep(202, self.film(E.films[int(m.group(1))]))

        def do_POST(self):
            with E.verrou:
                c = self.corps()
                if E.panne:
                    return self.rep(503, {})
                E.ecritures_arr.append(("POST", self.path, c.get("name")))
                E.commandes.append(c)
                if c.get("name") == "RefreshMovie":
                    for i in c["movieIds"]:
                        rafraichir_film(E, E.films[i])
                elif c.get("name") == "RefreshSeries":
                    for f in [x for x in E.efichiers.values() if x["seriesId"] == c["seriesId"]]:
                        t = taille(E.hote(f["path"]))
                        if t is None:
                            E.efichiers.pop(f["id"])
                            for e in E.episodes.values():
                                if e.get("episodeFileId") == f["id"]:
                                    e["episodeFileId"], e["hasFile"] = 0, False
                        else:
                            f["size"] = t
                return self.rep(201, {"id": E.nid(), "status": "queued"})

    class Kodi(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            r = json.loads(self.rfile.read(n))
            m, p = r["method"], r.get("params") or {}
            with E.verrou:
                E.kodi_appels.append((m, p, E.lecture))
                res = kodi_rpc(E, m, p)
            b = json.dumps({"jsonrpc": "2.0", "id": r.get("id"), **res}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

    class Dav(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def chemin(self):
            p = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
            if not p.startswith("/webdav/"):
                return None
            return E.racine + "/debrid/alldebrid/" + p[len("/webdav/"):]

        def do_HEAD(self):
            f = self.chemin()
            if not f or not os.path.isfile(f):
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(os.path.getsize(f)))
            self.end_headers()

        def do_GET(self):
            f = self.chemin()
            if not f or not os.path.isfile(f):
                self.send_response(404)
                self.end_headers()
                return
            tot = os.path.getsize(f)
            m = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
            a, b = (int(m.group(1)), int(m.group(2)) if m.group(2) else tot - 1) if m else (0, tot - 1)
            self.send_response(206 if m else 200)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(b - a + 1))
            if m:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (a, b, tot))
            self.end_headers()
            try:
                with open(f, "rb") as h:
                    h.seek(a)
                    reste = b - a + 1
                    while reste:
                        x = h.read(min(1 << 20, reste))
                        if not x:
                            break
                        self.wfile.write(x)
                        reste -= len(x)
            except (BrokenPipeError, ConnectionResetError):
                pass

    class Ntfy(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            corps = self.rfile.read(n).decode()
            t = self.headers.get("Title") or ""
            m = re.match(r"=\?UTF-8\?B\?(.*)\?=", t)
            E.ntfy.append((base64.b64decode(m.group(1)).decode() if m else t, corps, self.headers.get("Authorization", "")[:7]))
            self.send_response(200)
            self.end_headers()

    serveurs = {}
    for nom, cls in (("arr", Arr), ("kodi", Kodi), ("dav", Dav), ("ntfy", Ntfy)):
        s = ServeurBanc(("127.0.0.1", 0), cls)
        s.daemon_threads = True
        threading.Thread(target=s.serve_forever, daemon=True).start()
        serveurs[nom] = s
    return serveurs


def rafraichir_film(E, m):
    dossier = E.hote(m["path"])
    vids = sorted(f for f in os.listdir(dossier) if f.endswith(".mkv")) if os.path.isdir(dossier) else []
    f = m.get("movieFile")
    if f and (os.path.dirname(E.hote(f["path"])) != dossier.rstrip("/") or taille(E.hote(f["path"])) is None):
        m["movieFile"] = None
        f = None
    if not f and vids and not (E.radarr_refuse and m["path"].startswith("/data/library/")):
        h = os.path.join(dossier, vids[0])
        m["movieFile"] = {"id": E.nid(), "path": E.conteneur(h), "size": taille(h), "relativePath": vids[0]}


def kodi_rpc(E, m, p):
    if m == "JSONRPC.Ping":
        return {"result": "pong"}
    if m == "Player.GetActivePlayers":
        return {"result": [{"playerid": 1, "type": "video"}] if E.lecture else []}
    if m == "XBMC.GetInfoBooleans":
        return {"result": {"Library.IsScanningVideo": False}}
    if m == "Favourites.GetFavourites":
        return {"result": {"favourites": []}}
    if m == "VideoLibrary.GetMovies":
        nom = ((p.get("filter") or {}).get("value"))
        films = [dict(f) for f in E.kodi_films.values() if not nom or f["file"].rsplit("/", 1)[-1] == nom]
        return {"result": {"movies": films}}
    if m == "VideoLibrary.Scan":
        d = E.smb_hote(p["directory"])
        if E.scan_vide:
            return {"result": "OK"}
        for f in sorted(os.listdir(d)):
            if f.endswith(".mkv"):
                s = E.hote_smb(os.path.join(d, f))
                if not any(x["file"] == s for x in E.kodi_films.values()):
                    i = E.nid()
                    E.kodi_films[i] = {"movieid": i, "file": s, "title": f, "playcount": 0, "resume": {"position": 0, "total": 0},
                                       "lastplayed": "", "dateadded": time.strftime("%Y-%m-%d %H:%M:%S"), "userrating": 0, "tag": []}
        return {"result": "OK"}
    if m == "VideoLibrary.SetMovieDetails":
        f = E.kodi_films[p["movieid"]]
        f.update({k: v for k, v in p.items() if k != "movieid"})
        return {"result": "OK"}
    if m == "VideoLibrary.RemoveMovie":
        E.kodi_films.pop(p["movieid"], None)
        return {"result": "OK"}
    if m == "Files.GetFileDetails":
        h = E.smb_hote(p["file"])
        return {"result": {"filedetails": {"file": p["file"], "size": taille(h) or 0}}}
    return {"error": {"code": -32601, "message": "méthode inconnue (banc)"}}


# ------------------------------------------------------------------------------------------------ mise en place
SONDE = r'''#!/usr/bin/python3
import json, os, sys
p = sys.argv[1]
t = open(p, "rb").read(64).decode("ascii", "replace")
d = dict(x.split("=", 1) for x in t.split()[1:] if "=" in x)
codec = d.get("codec", "?")
if p.endswith(".part") and os.path.exists(os.environ["BANC_RACINE"] + "/sonde-differente"):
    codec = "h264"
print(json.dumps({"format": {"filename": p, "format_name": "matroska,webm", "duration": d.get("dur", "0"), "size": str(os.path.getsize(p))},
                  "streams": [{"index": 0, "codec_type": "video", "codec_name": codec, "width": 3840, "height": 2160, "color_transfer": "smpte2084",
                               "side_data_list": [{"dv_profile": int(d.get("dv", 8))}]},
                              {"index": 1, "codec_type": "audio", "codec_name": "truehd", "channel_layout": "7.1", "tags": {"language": "fre"}}]}))
'''


def fichier_video(chemin, mo, graine):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    entete = ("FAUXMKV codec=hevc dv=8 dur=%d " % (1000 + graine)).ljust(64).encode()
    h = hashlib.sha256()
    with open(chemin, "wb") as f:
        f.write(entete)
        h.update(entete)
        bloc = hashlib.sha512(str(graine).encode()).digest() * (MO // 64)
        for i in range(mo):
            b = bloc[i % 7:] + bloc[:i % 7]
            f.write(b)
            h.update(b)
    os.chown(chemin, 985, 966)
    os.chmod(chemin, 0o664)
    os.utime(chemin, (1700000000 + graine, 1700000000 + graine))
    return h.hexdigest()


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def lier(lien, cible_conteneur):
    os.makedirs(os.path.dirname(lien), exist_ok=True)
    os.symlink(cible_conteneur, lien)
    os.lchown(lien, 985, 966)


class Banc:
    def __init__(self, racine, pool=None):
        self.r = racine
        os.makedirs(racine)
        for d in ("pool/movies", "pool/tv", "pool/.corbeille/radarr", "pool/.corbeille/sonarr", "debrid/alldebrid/__all__", "trident/Films",
                  "trident/Séries", "secrets", "integrite", "donnees"):
            os.makedirs(os.path.join(racine, d), exist_ok=True)
        self.pool = pool or racine + "/pool"
        open(racine + "/secrets/apps.env", "w").write("RADARR_API_KEY=banc\nSONARR_API_KEY=banc\nKODI_WEB_USER=banc\nKODI_WEB_PASSWORD=banc\n"
                                                    "NTFY_TOKEN=banc\nNTFY_TOPIC=media\n")
        open(racine + "/secrets/media.env", "w").write("COREELEC_HOST=127.0.0.9\n")
        open(racine + "/sonde.py", "w").write(SONDE)
        os.chmod(racine + "/sonde.py", 0o755)
        self.E = Etat(racine, self.pool)
        RACINE_BANC["r"] = racine
        self.S = faire_serveurs(self.E)
        self.env = dict(os.environ, RAPATRIER_PILE=racine, RAPATRIER_SECRETS=racine + "/secrets", RAPATRIER_DONNEES=racine + "/donnees",
                        RAPATRIER_POOL=self.pool, RAPATRIER_TRIDENT_FILMS=racine + "/trident/Films", RAPATRIER_TRIDENT_SERIES=racine + "/trident/Séries",
                        RAPATRIER_DEBRID_HOTE=racine + "/debrid", RAPATRIER_WEBDAV="http://127.0.0.1:%d/webdav/" % self.S["dav"].server_port,
                        RAPATRIER_RADARR="http://127.0.0.1:%d/radarr/api/v3" % self.S["arr"].server_port,
                        RAPATRIER_SONARR="http://127.0.0.1:%d/sonarr/api/v3" % self.S["arr"].server_port,
                        RAPATRIER_NTFY="http://127.0.0.1:%d" % self.S["ntfy"].server_port,
                        RAPATRIER_KODI_URLS="http://127.0.0.1:%d/jsonrpc" % self.S["kodi"].server_port,
                        RAPATRIER_KODI_VERROU=racine + "/KODI-VERROU", RAPATRIER_INTEGRITE_ETAT=racine + "/integrite/etat.json",
                        RAPATRIER_SYSTEMCTL="0", RAPATRIER_SONDE=racine + "/sonde.py", RAPATRIER_APP=racine + "/app-rapatriement",
                        RAPATRIER_MARGE_GO="0.01", RAPATRIER_MARGE_TRIDENT_GO="0.01", RAPATRIER_INTERVALLE_LECTURE="0.5", RAPATRIER_POINT_MO="4", RAPATRIER_DISQUE="banc-aucun",
                        RAPATRIER_DEBIT_MO="40", BANC_RACINE=racine)
        self.E.racine = racine

    def fin(self):
        for s in self.S.values():
            s.shutdown()

    def lancer(self, *args, env=None, attendre=True):
        e = dict(self.env, **(env or {}))
        cmd = [sys.executable, "-I", SCRIPT] + list(args)
        if not attendre:
            return subprocess.Popen(cmd, env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        p = subprocess.run(cmd, env=e, capture_output=True, text=True, timeout=600)
        self.rc = p.returncode
        return p.stdout + p.stderr

    # ----- données
    def episode(self, serie_id, ep_id, fic_id, s, e, mo, graine, tv_racine="pool/tv", nom_serie="Serie (2005) {tvdb-73762}"):
        cible_rel = "__all__/Serie.S%02dE%02d.v%d/Serie.S%02dE%02d.v%d.mkv" % (s, e, graine, s, e, graine)
        sha_src = fichier_video(self.r + "/debrid/alldebrid/" + cible_rel, mo, graine)
        base = "/data/library/tv/" if tv_racine == "pool/tv" else "/data/trident/series/"
        lien = "%s/%s/%s/Season %02d/Serie - S%02dE%02d [WEBDL-1080p].mkv" % (self.r, tv_racine, nom_serie, s, s, e)
        if tv_racine == "pool/tv" and self.pool != self.r + "/pool":
            lien = lien.replace(self.r + "/pool", self.pool)
        lier(lien, "/mnt/debrid/alldebrid/" + cible_rel)
        cont = base + lien.split("/tv/", 1)[1] if tv_racine == "pool/tv" else base + lien.split("/Séries/", 1)[1]
        self.E.series.setdefault(serie_id, {"id": serie_id, "title": "Serie", "path": base + nom_serie, "tvdbId": 73762, "tmdbId": 1416})
        self.E.episodes[ep_id] = {"id": ep_id, "seriesId": serie_id, "seasonNumber": s, "episodeNumber": e, "episodeFileId": fic_id, "hasFile": True}
        self.E.efichiers[fic_id] = {"id": fic_id, "seriesId": serie_id, "seasonNumber": s, "path": cont, "size": mo * MO + 64,
                                     "relativePath": cont.split(nom_serie + "/", 1)[1]}
        return lien, "/mnt/debrid/alldebrid/" + cible_rel, sha_src

    def film_trident(self, mid, fic_id, mo, graine, kodi_id=None):
        dossier = "Film Test (2020) {tmdb-555}"
        cible_rel = "__all__/Film.Test.2020.REMUX/Film.Test.2020.REMUX.mkv"
        sha_src = fichier_video(self.r + "/debrid/alldebrid/" + cible_rel, mo, graine)
        lien = "%s/trident/Films/%s/%s [Remux-2160p].mkv" % (self.r, dossier, dossier)
        lier(lien, "/mnt/debrid/alldebrid/" + cible_rel)
        open("%s/trident/Films/%s/%s [Remux-2160p].nfo" % (self.r, dossier, dossier), "w").write("<movie><title>Film Test</title></movie>")
        self.E.films[mid] = {"id": mid, "title": "Film Test", "year": 2020, "tmdbId": 555, "path": "/data/trident/films/" + dossier,
                             "movieFile": {"id": fic_id, "path": "/data/trident/films/%s/%s [Remux-2160p].mkv" % (dossier, dossier), "size": mo * MO + 64}}
        if kodi_id:
            self.E.kodi_films[kodi_id] = {"movieid": kodi_id, "file": "smb://%s/trident/films/%s/%s [Remux-2160p].mkv" % (STATION, dossier, dossier),
                                          "title": "Film Test", "playcount": 2, "resume": {"position": 1234.0, "total": 7000.0},
                                          "lastplayed": "2026-12-01 21:00:00", "dateadded": "2025-03-04 05:06:07", "userrating": 8, "tag": ["Ma liste"]}
        return lien, "/mnt/debrid/alldebrid/" + cible_rel, sha_src

    def registre(self):
        try:
            return json.load(open(self.r + "/donnees/registre.json"))
        except OSError:
            return {}

    def tickets(self, d):
        out = []
        for f in sorted(os.listdir(self.r + "/donnees/" + d)) if os.path.isdir(self.r + "/donnees/" + d) else []:
            if f.startswith(".") or not f.endswith(".json"):
                continue
            try:
                t = json.load(open(self.r + "/donnees/" + d + "/" + f))
            except ValueError:
                continue
            if isinstance(t, dict) and t.get("cle"):
                out.append(t)
        return out

    def parts(self, racine=None):
        out = []
        for dp, dn, fn in os.walk(racine or self.pool):
            out += [os.path.join(dp, f) for f in fn if f.endswith(".rapatriement.part")]
        return out


# ------------------------------------------------------------------------------------------------ scénarios
def sc_pool_episode(base):
    print("\n== Épisode lié sur le pool : remplacement en place, retour, mise à niveau puis surveiller ==")
    B = Banc(base + "/pool-episode")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 30, 1)
        json.dump({"res": {"e:4599": {"t": 1, "taille": 30 * MO + 64}, "e:1": {"t": 1}}}, open(B.r + "/integrite/etat.json", "w"))
        lst = os.lstat(lien)
        sortie = B.lancer("--ajouter", "episode:7058")
        ok("ajouter en simulation n'écrit rien", "SIMULATION" in sortie and not B.tickets("file"), sortie)
        sortie = B.lancer("--ajouter", "episode:7058", "--appliquer")
        ok("ajouter dépose un ticket", len(B.tickets("file")) == 1, sortie)
        sortie = B.lancer("--traiter")
        ok("traiter en simulation : aucune écriture", os.path.islink(lien) and len(B.tickets("file")) == 1 and not B.E.ecritures_arr, sortie)
        sortie = B.lancer("--traiter", "--appliquer")
        ok("rapatriement terminé", B.tickets("termines") and B.tickets("termines")[-1]["etat"] == "termine", sortie[-1500:])
        ok("le chemin est un vrai fichier", os.path.isfile(lien) and not os.path.islink(lien))
        ok("empreinte identique à la source", sha(lien) == sha_src)
        st = os.stat(lien)
        ok("media:media, 0664, date d'origine", (st.st_uid, st.st_gid, st.st_mode & 0o777) == (985, 966, 0o664)
           and int(st.st_mtime) == int(os.stat(B.r + "/debrid/alldebrid/" + cible[len("/mnt/debrid/alldebrid/"):]).st_mtime))
        ok("aucun .part restant", not B.parts())
        ok("Sonarr : RefreshSeries de contrôle seulement", [c.get("name") for c in B.E.commandes] == ["RefreshSeries"], B.E.ecritures_arr)
        ok("Sonarr inchangé (même id, chemin, taille)", B.E.efichiers[4599]["size"] == 30 * MO + 64)
        reg = B.registre().get("episode:7058") or {}
        ok("registre complet", reg.get("sha256") == sha_src and reg.get("cible_origine") == cible and reg.get("etat") == "sur_le_disque"
           and reg["ids"].get("sonarr_episode_id") == 7058 and reg["ids"].get("tvdb_id") == 73762, reg)
        integ = json.load(open(B.r + "/integrite/etat.json"))
        ok("intégrité forcée (clé e:4599 retirée, autres gardées)", "e:4599" not in integ["res"] and "e:1" in integ["res"])
        ok("Kodi voit le fichier (Files.GetFileDetails)", (reg.get("kodi") or {}).get("controle") == "ok", reg.get("kodi"))
        ok("aucune écriture Kodi", not [a for a in B.E.kodi_appels if a[0].startswith(("VideoLibrary.Set", "VideoLibrary.Remove", "VideoLibrary.Scan", "VideoLibrary.Clean"))])
        ok("ntfy de fin envoyé", any(t.startswith("Sur le disque") for t, c, a in B.E.ntfy), B.E.ntfy)
        e = json.loads(B.lancer("--etat"))
        ok("--etat : JSON lisible avec le registre", e["registre"] and e["registre"][0]["cle"] == "episode:7058" and e["termines"])
        ok("état publié (etat.json)", os.path.exists(B.r + "/donnees/etat.json"))
        # retour
        sortie = B.lancer("--retour", "episode:7058")
        ok("retour en simulation n'écrit rien", os.path.isfile(lien) and not os.path.islink(lien), sortie)
        sortie = B.lancer("--retour", "episode:7058", "--appliquer")
        ok("retour : lien identique", os.path.islink(lien) and os.readlink(lien) == cible, sortie)
        ok("retour : date du lien d'origine", int(os.lstat(lien).st_mtime) == int(lst.st_mtime))
        corb = B.r + "/pool/.corbeille/sonarr/Serie (2005) {tvdb-73762}/Season 08/" + os.path.basename(lien)
        ok("retour : copie locale dans la corbeille Sonarr", os.path.isfile(corb) and sha(corb) == sha_src, corb)
        ok("retour : Sonarr inchangé", B.E.efichiers.get(4599, {}).get("path", "").endswith(os.path.basename(lien)))
        ok("retour : titre retiré du registre", "episode:7058" not in B.registre())
        # nouvelle demande puis mise à niveau Sonarr (nouvelle release = nouveau lien) puis --surveiller
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        ok("re-rapatriement après retour", os.path.isfile(lien) and not os.path.islink(lien))
        corb2 = B.r + "/pool/.corbeille/sonarr/upgrade.mkv"
        os.rename(lien, corb2)                                  # ce que fait Sonarr : ancien fichier en corbeille
        _, cible2, sha2 = B.episode(79, 7058, 4700, 8, 8, 31, 2)
        B.E.efichiers.pop(4599, None)
        lien2 = [p for p in [os.path.join(os.path.dirname(lien), f) for f in os.listdir(os.path.dirname(lien))] if os.path.islink(p)][0]
        sortie = B.lancer("--surveiller")
        ok("surveiller en simulation : pas de ticket", not B.tickets("file"), sortie)
        sortie = B.lancer("--surveiller", "--appliquer")
        tk = B.tickets("file")
        ok("surveiller : nouvelle version remise en file", len(tk) == 1 and tk[0]["origine"] == "surveiller", sortie)
        sortie = B.lancer("--surveiller", "--appliquer")
        ok("surveiller : pas de doublon de ticket (file/ + file interne a-traiter/)", len(B.tickets("file")) + len(B.tickets("a-traiter")) == 1,
           (B.tickets("file"), B.tickets("a-traiter")))
        sortie = B.lancer("--traiter", "--appliquer")
        reg = B.registre().get("episode:7058") or {}
        ok("nouvelle version rapatriée et registre à jour", os.path.isfile(lien2) and not os.path.islink(lien2) and sha(lien2) == sha2
           and reg.get("cible_origine") == cible2 and reg.get("fichier_id") == 4700, sortie[-800:])
    finally:
        B.fin()


def sc_coupure(base):
    print("\n== Coupure au milieu (kill -9), puis reprise au point fsyncé ==")
    B = Banc(base + "/coupure")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 40, 3)
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        p = B.lancer("--traiter", "--appliquer", "--debit", "4", attendre=False)
        t0 = time.time()
        while time.time() - t0 < 60:
            en = B.tickets("en-cours")
            if en and (en[0].get("pct") or 0) > 30 and (en[0].get("copie") or {}).get("point"):
                break
            time.sleep(0.2)
        os.kill(p.pid, signal.SIGKILL)
        p.wait()
        en = B.tickets("en-cours")
        ok("après coupure : lien intact", os.path.islink(lien) and os.readlink(lien) == cible)
        ok("après coupure : ticket resté en cours avec point de reprise", en and en[0]["copie"]["point"] > 0, en and en[0].get("copie"))
        ok("après coupure : .part caché présent", len(B.parts()) == 1)
        sortie = B.lancer("--traiter", "--appliquer")
        ok("reprise annoncée au point fsyncé", "reprise de la copie" in sortie, sortie[-1200:])
        ok("reprise : fichier complet et identique", os.path.isfile(lien) and not os.path.islink(lien) and sha(lien) == sha_src)
        ok("reprise : aucun .part restant", not B.parts())
    finally:
        B.fin()


def sc_place(base):
    print("\n== Place insuffisante ==")
    B = Banc(base + "/place")
    try:
        lien, cible, _ = B.episode(79, 7058, 4599, 8, 8, 8, 4)
        B.lancer("--ajouter", "episode:7058", "--appliquer", env={"RAPATRIER_MARGE_GO": "0"})
        sortie = B.lancer("--traiter", "--appliquer", env={"RAPATRIER_MARGE_GO": "1000000"})
        t = B.tickets("termines")
        ok("refus pour place insuffisante", t and t[-1]["etat"] == "refuse" and "place insuffisante" in t[-1]["message"], sortie[-600:])
        ok("lien intact, aucun .part", os.path.islink(lien) and not B.parts())
        ok("ntfy de refus", any("Refusé" in c for t_, c, a in B.E.ntfy), B.E.ntfy)
        sortie = B.lancer("--ajouter", "serie:79", "--appliquer", env={"RAPATRIER_MARGE_GO": "1000000"})
        ok("série refusée d'avance si elle ne tient pas", "place insuffisante" in sortie and not B.tickets("file"), sortie)
    finally:
        B.fin()


def sc_lecture(base):
    print("\n== Lecture qui démarre pendant la copie : pause puis reprise ; lecture au démarrage : report ==")
    B = Banc(base + "/lecture")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 24, 5)
        B.E.lecture = True
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        sortie = B.lancer("--traiter", "--appliquer")
        a = B.tickets("attente")
        ok("box en lecture au démarrage : ticket reporté", a and "box lit" in a[0]["message"], sortie[-500:])
        ok("rien de copié", os.path.islink(lien) and not B.parts())
        B.E.lecture = False
        sortie = B.lancer("--surveiller", "--appliquer")
        ok("attente non échue : reste en attente", B.tickets("attente") and not B.tickets("file"))
        f = B.tickets("attente")[0]
        path = B.r + "/donnees/attente/" + os.listdir(B.r + "/donnees/attente")[0]
        f["reessayer_apres"] = 0
        json.dump(f, open(path, "w"))
        B.lancer("--surveiller", "--appliquer")
        ok("attente échue : file interne (a-traiter) + réveil de l'unité path", B.tickets("a-traiter") and not B.tickets("attente")
           and any(f.endswith("-reveil.json") for f in os.listdir(B.r + "/donnees/file")))
        ok("compteur de reports séparé des interruptions", B.tickets("a-traiter")[0].get("reports") == 1
           and B.tickets("a-traiter")[0].get("interruptions") == 0, B.tickets("a-traiter"))
        p = B.lancer("--traiter", "--appliquer", "--debit", "4", attendre=False)
        t0 = time.time()
        while time.time() - t0 < 30 and not ((B.tickets("en-cours") or [{}])[0].get("pct") or 0) > 5:
            time.sleep(0.1)
        B.E.lecture = True
        time.sleep(2.0)
        n_pendant = len([x for x in B.E.kodi_appels if x[0] == "Player.GetActivePlayers" and x[2]])
        en = B.tickets("en-cours")
        pct1 = en[0].get("pct") if en else None
        time.sleep(2.0)
        en = B.tickets("en-cours")
        pct2 = en[0].get("pct") if en else None
        B.E.lecture = False
        sortie = p.communicate(timeout=120)[0]
        ok("pause annoncée pendant la lecture", "copie en pause" in sortie and "reprise de la copie à" in sortie, sortie[-800:])
        ok("aucune progression pendant la pause", pct1 is not None and pct1 == pct2 and n_pendant >= 2, (pct1, pct2, n_pendant))
        ok("copie terminée et identique après la pause", os.path.isfile(lien) and not os.path.islink(lien) and sha(lien) == sha_src)
    finally:
        B.fin()


def sc_source_change(base):
    print("\n== Source qui change de taille pendant la copie ==")
    B = Banc(base + "/source")
    try:
        lien, cible, _ = B.episode(79, 7058, 4599, 8, 8, 24, 6)
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        p = B.lancer("--traiter", "--appliquer", "--debit", "4", attendre=False)
        time.sleep(2.0)
        with open(B.r + "/debrid/alldebrid/" + cible[len("/mnt/debrid/alldebrid/"):], "ab") as f:
            f.write(b"x" * MO)
        sortie = p.communicate(timeout=120)[0]
        t = B.tickets("termines")
        ok("échec « la source a changé de taille »", t and t[-1]["etat"] == "echec" and "taille" in t[-1]["message"], sortie[-600:])
        ok("lien intact, .part supprimé", os.path.islink(lien) and os.readlink(lien) == cible and not B.parts())
        ok("ntfy d'échec", any("Échec" in c for t_, c, a in B.E.ntfy))
    finally:
        B.fin()


def sc_ffprobe(base):
    print("\n== ffprobe différent après copie ==")
    B = Banc(base + "/ffprobe")
    try:
        lien, cible, _ = B.episode(79, 7058, 4599, 8, 8, 8, 7)
        open(B.r + "/sonde-differente", "w").close()
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        sortie = B.lancer("--traiter", "--appliquer")
        t = B.tickets("attente")
        ok("« ffprobe différent » : échec à réessayer (ticket en attente, plus d'échec sec depuis N7)", t and t[-1]["etat"] == "a_reessayer"
           and "ffprobe" in t[-1]["message"], sortie[-600:])
        ok("lien intact, .part supprimé", os.path.islink(lien) and not B.parts())
        ok("aucune écriture Sonarr", not B.E.ecritures_arr)
    finally:
        B.fin()


def sc_disque_occupe(base):
    print("\n== Disque déjà occupé par un autre gros transfert ==")
    B = Banc(base + "/occupe")
    try:
        lien, cible, _ = B.episode(79, 7058, 4599, 8, 8, 8, 8)
        ds = B.r + "/diskstats"
        arret = {"v": False}
        def tourner():
            t = 0
            while not arret["v"]:
                t += 200
                open(ds + ".tmp", "w").write("   8      32 faux 1 0 0 0 0 0 0 0 0 %d 0 0 0 0 0 0\n" % t)
                os.replace(ds + ".tmp", ds)
                time.sleep(0.2)
        th = threading.Thread(target=tourner, daemon=True)
        th.start()
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        sortie = B.lancer("--traiter", "--appliquer", env={"RAPATRIER_DISQUE": "faux", "RAPATRIER_PROC_DISKSTATS": ds})
        arret["v"] = True
        a = B.tickets("attente")
        ok("disque occupé : ticket reporté, rien copié", a and "occupé" in a[0]["message"] and os.path.islink(lien) and not B.parts(), sortie[-500:])
    finally:
        B.fin()


def sc_trident(base):
    print("\n== Film lié depuis le Trident : copie vers le pool, Radarr, Kodi (verrou tenu puis libre), retour ==")
    B = Banc(base + "/trident")
    try:
        lien, cible, sha_src = B.film_trident(2, 300, 20, 9, kodi_id=50)
        dossier = os.path.basename(os.path.dirname(lien))
        dest = B.r + "/pool/movies/%s/%s" % (dossier, os.path.basename(lien))
        # verrou Kodi tenu par une autre tâche (pid vivant : ce banc)
        open(B.r + "/KODI-VERROU", "w").write("autre-tache 2026-12-19 pid %d\n" % os.getpid())
        B.lancer("--ajouter", "film:2", "--appliquer")
        sortie = B.lancer("--traiter", "--appliquer")
        reg = B.registre().get("film:2") or {}
        ok("copie vers le pool vérifiée", os.path.isfile(dest) and not os.path.islink(dest) and sha(dest) == sha_src, sortie[-1500:])
        ok("Radarr : chemin changé (moveFiles=false) et movieFile = vrai fichier", B.E.films[2]["path"].startswith("/data/library/movies/")
           and B.E.films[2]["movieFile"]["path"] == "/data/library/movies/%s/%s" % (dossier, os.path.basename(lien)), B.E.films[2])
        ok("annexe .nfo copiée", os.path.exists(os.path.dirname(dest) + "/" + dossier + " [Remux-2160p].nfo"))
        ok("verrou tenu : étape Kodi reportée, ancien lien gardé", (reg.get("kodi") or {}).get("etape") == "a_faire" and os.path.islink(lien), reg.get("kodi"))
        ok("verrou d'autrui respecté (inchangé)", open(B.r + "/KODI-VERROU").read().startswith("autre-tache"))
        ok("aucune écriture Kodi tant que le verrou est tenu", not [a for a in B.E.kodi_appels if a[0] in ("VideoLibrary.Scan", "VideoLibrary.SetMovieDetails", "VideoLibrary.RemoveMovie")])
        os.unlink(B.r + "/KODI-VERROU")
        B.E.lecture = True
        B.lancer("--surveiller", "--appliquer")
        reg = B.registre().get("film:2") or {}
        ok("lecture en cours : étape Kodi encore reportée", (reg.get("kodi") or {}).get("etape") == "a_faire" and 50 in B.E.kodi_films)
        B.E.lecture = False
        sortie = B.lancer("--surveiller", "--appliquer")
        reg = B.registre().get("film:2") or {}
        nouv = [f for f in B.E.kodi_films.values() if f["file"].startswith("smb://%s/media/movies/" % STATION)]
        ok("Kodi : nouvelle fiche créée par scan ciblé, ancienne retirée", nouv and 50 not in B.E.kodi_films, (sortie[-800:], B.E.kodi_films))
        ok("Kodi : vu, reprise, dernière lecture, date d'ajout, note, étiquettes reportés", nouv and nouv[0]["playcount"] == 2 and nouv[0]["resume"]["position"] == 1234.0
           and nouv[0]["dateadded"] == "2025-03-04 05:06:07" and nouv[0]["lastplayed"] == "2026-12-01 21:00:00" and nouv[0]["tag"] == ["Ma liste"], nouv)
        scans = [a for a in B.E.kodi_appels if a[0] == "VideoLibrary.Scan"]
        ok("scan ciblé du seul dossier du film", len(scans) == 1 and scans[0][1]["directory"].endswith("/media/movies/%s/" % dossier), scans)
        ok("jamais VideoLibrary.Clean", not [a for a in B.E.kodi_appels if a[0] == "VideoLibrary.Clean"])
        ok("aucune écriture Kodi pendant une lecture", not [a for a in B.E.kodi_appels if a[2] and a[0] in ("VideoLibrary.Scan", "VideoLibrary.SetMovieDetails", "VideoLibrary.RemoveMovie")])
        ok("KODI-VERROU rendu", not os.path.exists(B.r + "/KODI-VERROU"))
        corb = B.r + "/pool/.corbeille/radarr/%s/%s" % (dossier, os.path.basename(lien))
        ok("ancien lien du Trident dans la corbeille Radarr (avec l'annexe)", not os.path.lexists(lien) and os.path.islink(corb) and os.readlink(corb) == cible
           and os.path.exists(os.path.dirname(corb) + "/" + dossier + " [Remux-2160p].nfo"))
        # retour
        sortie = B.lancer("--retour", "Film Test", "--appliquer")
        ok("retour : lien remis sur le Trident", os.path.islink(lien) and os.readlink(lien) == cible, sortie[-800:])
        ok("retour : Radarr remis sur le dossier du Trident", B.E.films[2]["path"] == "/data/trident/films/" + dossier
           and B.E.films[2]["movieFile"]["path"].startswith("/data/trident/films/"), B.E.films[2])
        k = [f for f in B.E.kodi_films.values()]
        ok("retour : fiche Kodi sur le Trident avec l'état reporté", len(k) == 1 and "/trident/films/" in k[0]["file"] and k[0]["playcount"] == 2
           and k[0]["dateadded"] == "2025-03-04 05:06:07", k)
        ok("retour : copie locale dans la corbeille Radarr, dossier du pool retiré", not os.path.exists(dest) and not os.path.exists(os.path.dirname(dest))
           and any(f.endswith(".mkv") and os.path.isfile(os.path.join(B.r + "/pool/.corbeille/radarr", dossier, f)) and not os.path.islink(os.path.join(B.r + "/pool/.corbeille/radarr", dossier, f))
                   for f in os.listdir(B.r + "/pool/.corbeille/radarr/" + dossier)))
        ok("retour : registre vide", not B.registre())
    finally:
        B.fin()


def sc_series_trident(base):
    print("\n== Série liée depuis le Trident : remplacement EN PLACE sur le Trident (titans-disque-20261222), retour, marge ==")
    B = Banc(base + "/serie-trident")
    try:
        lien, cible, sha_src = B.episode(90, 9001, 9100, 2, 3, 4, 10, tv_racine="trident/Séries", nom_serie="Autre Serie")
        lien2, cible2, sha2 = B.episode(90, 9002, 9101, 2, 4, 4, 11, tv_racine="trident/Séries", nom_serie="Autre Serie")
        lien3, cible3, sha3 = B.episode(90, 9003, 9102, 2, 5, 4, 12, tv_racine="trident/Séries", nom_serie="Autre Serie")
        nfo = os.path.join(os.path.dirname(lien), "Serie - S02E03.nfo")
        open(nfo, "w").write("<episodedetails/>")
        lst = os.lstat(lien)
        sortie = B.lancer("--ajouter", "episode:9001")
        ok("Trident : simulation annonce le cas trident-serie au même chemin", "SIMULATION" in sortie and "trident-serie" in sortie
           and lien in sortie and not B.tickets("file"), sortie)
        sortie = B.lancer("--ajouter", "episode:9001", "--appliquer")
        ok("Trident : ticket déposé", len(B.tickets("file")) == 1, sortie)
        sortie = B.lancer("--traiter", "--appliquer")
        ok("Trident : rapatriement terminé", B.tickets("termines") and B.tickets("termines")[-1]["etat"] == "termine", sortie[-1500:])
        ok("Trident : même chemin, vrai fichier, empreinte identique", os.path.isfile(lien) and not os.path.islink(lien) and sha(lien) == sha_src)
        st = os.stat(lien)
        ok("Trident : media:media, 0664", (st.st_uid, st.st_gid, st.st_mode & 0o777) == (985, 966, 0o664))
        ok("Trident : rien écrit sur le pool, aucun .part", not B.parts() and not B.parts(B.r + "/trident")
           and not os.listdir(B.r + "/pool/tv"), (B.parts(B.r + "/trident"), os.listdir(B.r + "/pool/tv")))
        ok("Trident : annexe .nfo intacte", open(nfo).read() == "<episodedetails/>")
        ok("Trident : Sonarr inchangé (chemin de série, fichier, taille), RefreshSeries seul", B.E.series[90]["path"] == "/data/trident/series/Autre Serie"
           and B.E.efichiers[9100]["size"] == 4 * MO + 64 and [c.get("name") for c in B.E.commandes] == ["RefreshSeries"]
           and not [w for w in B.E.ecritures_arr if w[0] != "POST"], (list(B.E.commandes), list(B.E.ecritures_arr)))
        ok("Trident : aucune écriture Kodi", not [a for a in B.E.kodi_appels if not a[0].startswith(("Player.", "Files.", "JSONRPC.", "XBMC.GetInfo"))],
           B.E.kodi_appels)
        reg = B.registre().get("episode:9001") or {}
        ok("Trident : registre (cas trident-serie, chemin = lien d'origine)", reg.get("etat") == "sur_le_disque" and reg.get("cas") == "trident-serie"
           and reg.get("chemin") == lien and reg.get("sha256") == sha_src and reg.get("cible_origine") == cible, reg)
        sortie = B.lancer("--surveiller", "--appliquer")
        ok("Trident : surveiller laisse la copie telle quelle", (B.registre().get("episode:9001") or {}).get("etat") == "sur_le_disque"
           and not B.tickets("file"), sortie[-600:])
        sortie = B.lancer("--retour", "episode:9001", "--appliquer")
        corb = B.r + "/trident/.corbeille/sonarr/Autre Serie/Season 02/" + os.path.basename(lien)
        ok("Trident : retour = lien d'origine au même chemin, date d'origine", os.path.islink(lien) and os.readlink(lien) == cible
           and int(os.lstat(lien).st_mtime) == int(lst.st_mtime), sortie)
        ok("Trident : retour = copie dans la corbeille du Trident (même disque)", os.path.isfile(corb) and sha(corb) == sha_src, corb)
        ok("Trident : retour = titre retiré du registre", "episode:9001" not in B.registre())
        # série entière avec la marge : seuls les épisodes qui tiennent sont déposés, dans l'ordre
        libre = os.statvfs(B.r + "/trident").f_bavail * os.statvfs(B.r + "/trident").f_frsize
        marge = "%.9f" % ((libre - int(2.5 * (4 * MO + 64))) / 1e9)
        sortie = B.lancer("--ajouter", "serie:90", "--appliquer", env={"RAPATRIER_MARGE_TRIDENT_GO": marge})
        cles = sorted(t["cle"] for t in B.tickets("file"))
        ok("Trident : série entière, dépôt dans l'ordre jusqu'à la marge", cles == ["episode:9001", "episode:9002"]
           and "NON déposés" in sortie, (cles, sortie))
        sortie = B.lancer("--traiter", "--appliquer")
        ok("Trident : série traitée", all(os.path.isfile(x) and not os.path.islink(x) for x in (lien, lien2)) and os.path.islink(lien3)
           and sha(lien2) == sha2, sortie[-800:])
        l10, _, _ = B.episode(91, 9010, 9110, 1, 1, 4, 13, tv_racine="trident/Séries", nom_serie="Grosse Serie")
        trop = {"RAPATRIER_MARGE_TRIDENT_GO": "%.3f" % (libre / 1e9 + 1)}
        sortie = B.lancer("--ajouter", "episode:9010", "--appliquer", env=trop)
        ok("Trident : épisode refusé si la marge n'est pas gardée (lien intact, aucun ticket)", "place insuffisante sur le Trident" in sortie
           and os.path.islink(l10) and not [t for t in B.tickets("file") if t["cle"] == "episode:9010"], sortie)
        with open(B.r + "/donnees/file/y.json", "w") as f:
            f.write(json.dumps({"cle": "episode:9010", "action": "garder", "id": "2", "cree": 1, "etat": "en_file"}))
        os.rename(B.r + "/donnees/file/y.json", B.r + "/donnees/file/20261222-000000-0002-episode-9010.json")
        B.lancer("--traiter", "--appliquer", env=trop)
        t = [x for x in B.tickets("termines") if x["cle"] == "episode:9010"]
        ok("Trident : ticket déposé quand même -> refus de place clair, lien intact", t and t[-1]["etat"] == "refuse"
           and "place insuffisante" in t[-1]["message"] and os.path.islink(l10), t and t[-1])
    finally:
        B.fin()


def sc_serie_trident_liee(base):
    print("\n== Série du Trident devenue un LIEN de dossier vers le pool (déplacement WD du 24/12, socle-20261224) ==")
    B = Banc(base + "/serie-trident-liee")
    try:
        lien, cible, sha_src = B.episode(92, 9201, 9301, 1, 1, 4, 21, tv_racine="trident/Séries", nom_serie="Serie Liee")
        ser = B.r + "/trident/Séries/Serie Liee"
        reel = B.r + "/pool/trident-series/Serie Liee"
        os.makedirs(os.path.dirname(reel), exist_ok=True)
        os.rename(ser, reel)
        os.symlink(reel, ser)                       # sur la station, la cible est /data/library/trident-series/<série> (lien hôte /data/library)
        reel_f = reel + lien[len(ser):]
        sortie = B.lancer("--ajouter", "episode:9201")
        ok("lien de dossier : la simulation vise le pool (cas trident-serie, destination sur le pool)", "SIMULATION" in sortie and "trident-serie" in sortie
           and "/pool/trident-series/Serie Liee/" in sortie, sortie[-800:])
        libre = os.statvfs(B.r + "/pool").f_bavail * os.statvfs(B.r + "/pool").f_frsize
        sortie = B.lancer("--ajouter", "episode:9201", "--appliquer", env={"RAPATRIER_MARGE_TRIDENT_GO": "%.3f" % (libre / 1e9 + 1)})
        ok("lien de dossier : la marge du Trident ne bloque pas (on écrit sur le pool)", len(B.tickets("file")) == 1 and "Trident" not in sortie.split("place insuffisante")[-1][:40]
           if "place insuffisante" in sortie else len(B.tickets("file")) == 1, sortie[-600:])
        sortie = B.lancer("--traiter", "--appliquer")
        ok("lien de dossier : rapatriement terminé, vrai fichier vu par le chemin du Trident", os.path.isfile(lien) and not os.path.islink(lien)
           and sha(lien) == sha_src and os.path.isfile(reel_f) and not os.path.islink(reel_f), sortie[-1200:])
        ok("lien de dossier : le dossier de série reste un lien, rien d'écrit sous trident/ hors du lien", os.path.islink(ser)
           and not os.path.exists(B.r + "/trident/.corbeille") and not B.parts(B.r + "/trident") and not B.parts(B.r + "/pool"))
        ok("lien de dossier : Sonarr inchangé (chemin de série)", B.E.series[92]["path"] == "/data/trident/series/Serie Liee")
        reg = B.registre().get("episode:9201") or {}
        ok("lien de dossier : registre (cas trident-serie, chemin = chemin du Trident)", reg.get("cas") == "trident-serie" and reg.get("chemin") == lien, reg)
        sortie = B.lancer("--retour", "episode:9201", "--appliquer")
        corb = B.r + "/pool/.corbeille/sonarr/Serie Liee/Season 01/" + os.path.basename(lien)
        ok("lien de dossier : retour = lien AllDebrid remis, copie dans la corbeille du POOL (même disque que le fichier)", os.path.islink(lien)
           and os.readlink(lien) == cible and os.path.isfile(corb) and sha(corb) == sha_src and not os.path.exists(B.r + "/trident/.corbeille"), sortie[-800:])
        B.lancer("--ajouter", "serie:92", "--appliquer", env={"RAPATRIER_MARGE_TRIDENT_GO": "%.3f" % (libre / 1e9 + 1)})
        ok("lien de dossier : série entière comptée sur la place du pool, pas refusée par la marge du Trident",
           [t["cle"] for t in B.tickets("file")] == ["episode:9201"], [t["cle"] for t in B.tickets("file")])
    finally:
        B.fin()


def sc_serie_et_app(base):
    print("\n== Série entière (éclatée en épisodes) et demande déposée par la page 8480 ==")
    B = Banc(base + "/serie")
    try:
        l1, _, s1 = B.episode(79, 1, 11, 1, 1, 4, 11)
        l2, _, s2 = B.episode(79, 2, 12, 1, 2, 4, 12)
        l3, _, s3 = B.episode(79, 3, 13, 2, 1, 4, 13)
        os.makedirs(B.r + "/app-rapatriement/demandes")
        for n, d in (("d1", {"type": "tv", "tvdb": 73762, "saison": 1, "origine": "8480"}), ("d2", {"cle": "film:1; rm -rf /", "action": "garder"})):
            with open(B.r + "/app-rapatriement/demandes/%s.json" % n, "w") as f:
                json.dump(d, f)
        sortie = B.lancer("--traiter", "--appliquer")
        ok("demande 8480 (saison 1) : 2 épisodes rapatriés, saison 2 non touchée", os.path.isfile(l1) and not os.path.islink(l1) and os.path.isfile(l2)
           and not os.path.islink(l2) and os.path.islink(l3) and sha(l1) == s1 and sha(l2) == s2, sortie[-1500:])
        ok("demande invalide ignorée, dossier de demandes vidé", not os.listdir(B.r + "/app-rapatriement/demandes"))
        ok("une seule notification pour la saison", len([t for t, c, a in B.E.ntfy if t.startswith("Sur le disque")]) == 1, B.E.ntfy)
        ok("état publié pour l'appli", os.path.exists(B.r + "/app-rapatriement/etat.json") and json.load(open(B.r + "/app-rapatriement/etat.json"))["registre"])
        sortie = B.lancer("--retour", "serie:79:1", "--appliquer")
        ok("retour d'une saison entière", os.path.islink(l1) and os.path.islink(l2) and not B.registre(), sortie[-600:])
    finally:
        B.fin()


def sc_deux_branches(base):
    print("\n== Deux branches mergerfs réelles (tmpfs) : même branche si possible, sinon bascule contrôlée ==")
    r = base + "/branches"
    os.makedirs(r)
    A, Bb, P = r + "/brA", r + "/brB", r + "/pool"
    for d in (A, Bb, P):
        os.makedirs(d)
    subprocess.run(["mount", "-t", "tmpfs", "-o", "size=96m", "tmpfs", A], check=True)
    subprocess.run(["mount", "-t", "tmpfs", "-o", "size=400m", "tmpfs", Bb], check=True)
    subprocess.run(["mergerfs", "-o", "category.create=epff,minfreespace=8M,cache.files=off,allow_other", "%s:%s" % (A, Bb), P], check=True)
    B = None
    try:
        B = Banc(r + "/banc", pool=P)
        for d in ("movies", "tv"):
            os.makedirs(P + "/" + d, exist_ok=True)
        lien1, c1, s1 = B.episode(79, 7058, 4599, 1, 1, 30, 14)
        ok("le lien 1 est sur la branche A", os.path.islink(A + "/" + os.path.relpath(lien1, P)))
        B.env["RAPATRIER_MARGE_GO"] = "0.02"
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        sortie = B.lancer("--traiter", "--appliquer")
        ok("branche A assez grande : copie et os.replace sur A", os.path.isfile(A + "/" + os.path.relpath(lien1, P)) and
           not os.path.islink(A + "/" + os.path.relpath(lien1, P)) and sha(lien1) == s1, sortie[-1200:])
        # A n'a plus assez de place pour 40 Mio + 8 Mio + 20 Mo : contrôle explicite sur B
        lien2, c2, s2 = B.episode(79, 7059, 4600, 1, 2, 40, 15)
        rel2 = os.path.relpath(lien2, P)
        ok("le lien 2 est sur la branche A", os.path.islink(A + "/" + rel2))
        B.lancer("--ajouter", "episode:7059", "--appliquer")
        sortie = B.lancer("--traiter", "--appliquer")
        ok("A trop pleine : copie sur B, lien retiré de A, le pool montre le fichier", os.path.isfile(Bb + "/" + rel2) and not os.path.lexists(A + "/" + rel2)
           and os.path.isfile(lien2) and not os.path.islink(lien2) and sha(lien2) == s2, sortie[-1200:])
        ok("registre : branche B notée", (B.registre().get("episode:7059") or {}).get("branche") == Bb)
        sortie = B.lancer("--retour", "episode:7059", "--appliquer")
        ok("retour sur B : lien identique au chemin du pool", os.path.islink(lien2) and os.readlink(lien2) == c2, sortie[-600:])
        # place : aucune branche ne peut recevoir 300 Mio
        lien3, c3, _ = B.episode(79, 7060, 4601, 1, 3, 300, 16)
        B.lancer("--ajouter", "episode:7060", "--appliquer", env={"RAPATRIER_MARGE_GO": "0"})
        sortie = B.lancer("--traiter", "--appliquer", env={"RAPATRIER_MARGE_GO": "0.1"})
        t = B.tickets("termines")
        ok("aucune branche assez grande : refus", t[-1]["etat"] == "refuse" and "place insuffisante" in t[-1]["message"] and os.path.islink(lien3), t[-1]["message"])
    finally:
        if B:
            B.fin()
        subprocess.run(["umount", P])
        subprocess.run(["umount", A])
        subprocess.run(["umount", Bb])


def sc_trident_refus(base):
    print("\n== Film du Trident : Radarr ne reprend pas la copie -> retour arrière complet ==")
    B = Banc(base + "/trident-refus")
    try:
        lien, cible, _ = B.film_trident(2, 300, 6, 17, kodi_id=50)
        dossier = os.path.basename(os.path.dirname(lien))
        B.E.radarr_refuse = True
        B.lancer("--ajouter", "film:2", "--appliquer")
        sortie = B.lancer("--traiter", "--appliquer")
        t = B.tickets("termines")
        ok("échec annoncé", t and t[-1]["etat"] == "echec" and "Radarr" in t[-1]["message"], sortie[-800:])
        ok("Radarr remis sur le Trident, movieFile = lien d'origine", B.E.films[2]["path"] == "/data/trident/films/" + dossier
           and (B.E.films[2].get("movieFile") or {}).get("path", "").startswith("/data/trident/films/"), B.E.films[2])
        ok("copie et dossier du pool retirés, lien intact", not os.path.exists(B.r + "/pool/movies/" + dossier) and os.path.islink(lien) and os.readlink(lien) == cible)
        reg = B.registre()
        ok("fiche Kodi intacte ; registre : seule l'intention reste (demande, cible en échec : pas de relance sur la même version)",
           50 in B.E.kodi_films and list(reg) == ["film:2"] and reg["film:2"]["etat"] == "demande" and reg["film:2"].get("cible_echec") == cible
           and not [a for a in B.E.kodi_appels if a[0].startswith("VideoLibrary.S")], reg)
        B.lancer("--surveiller", "--appliquer")
        ok("--surveiller ne relance pas la même version en échec", not B.tickets("file") and not B.tickets("a-traiter"))
    finally:
        B.fin()


# ------------------------------------------------------------------------------------------------ corrections du 19/12 (relecture adverse A1-A13, unité path)
def attendre(cond, t=60, pas=0.05):
    t0 = time.time()
    while time.time() - t0 < t:
        if cond():
            return True
        time.sleep(pas)
    return False


def slug(x):
    return re.sub(r"[^a-z0-9]+", "-", x.lower()).strip("-")


def verifier_trident_fini(B, nom, lien, cible, sha_src, dest, kodi_id=50):
    reg = B.registre().get("film:12") or {}
    ok("%s : copie en place, identique" % nom, os.path.isfile(dest) and not os.path.islink(dest) and sha(dest) == sha_src)
    ok("%s : Radarr sur le pool, movieFile = la copie" % nom, B.E.films[12]["path"].startswith("/data/library/movies/")
       and (B.E.films[12].get("movieFile") or {}).get("path", "").endswith(os.path.basename(dest)), B.E.films[12])
    ok("%s : registre sur_le_disque, fiche Kodi faite" % nom, reg.get("etat") == "sur_le_disque" and (reg.get("kodi") or {}).get("etape") == "fait", reg)
    kf = list(B.E.kodi_films.values())
    ok("%s : une seule fiche Kodi, sur le pool, état vu reporté" % nom, len(kf) == 1 and "/media/movies/" in kf[0]["file"] and kf[0]["playcount"] == 2
       and kf[0]["resume"]["position"] == 1234.0, kf)
    ok("%s : ancien lien du Trident en corbeille, rien d'orphelin" % nom, not os.path.lexists(lien) and not B.parts(B.pool)
       and not os.path.exists(B.r + "/KODI-VERROU") and os.path.islink(reg.get("lien_corbeille") or "/x"), reg.get("lien_corbeille"))


def sc_coupures_pool(base):
    print("\n== Coupure (SIGKILL) à chaque étape de la bascule d'un épisode du pool, puis reprise (journal d'intention) ==")
    for point in ("bascule:avant_replace", "apres_replace", "bascule:remplace", "rapatrie"):
        B = Banc(base + "/coupure-pool-" + slug(point))
        try:
            lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 6, 21)
            B.lancer("--ajouter", "episode:7058", "--appliquer")
            sortie = B.lancer("--traiter", "--appliquer", env={"RAPATRIER_COUPURE": point})
            reg = B.registre().get("episode:7058") or {}
            ok("[pool %s] coupure : process tué, état noté au registre avant l'étape" % point, B.rc == -9 and reg.get("etat") in ("bascule", "sur_le_disque")
               and reg.get("cible_origine") == cible and reg.get("sha256") == sha_src, (B.rc, reg.get("etat"), reg.get("etape")))
            ok("[pool %s] le chemin n'est jamais vide" % point, os.path.lexists(lien))
            sortie = B.lancer("--traiter", "--appliquer")
            reg = B.registre().get("episode:7058") or {}
            ok("[pool %s] reprise : vrai fichier identique, registre complet" % point, os.path.isfile(lien) and not os.path.islink(lien)
               and sha(lien) == sha_src and reg.get("etat") == "sur_le_disque" and reg.get("fichier_id") == 4599 and not B.parts(), sortie[-900:])
            sortie = B.lancer("--retour", "episode:7058", "--appliquer")
            ok("[pool %s] --retour possible après la reprise" % point, os.path.islink(lien) and os.readlink(lien) == cible and not B.registre(), sortie[-400:])
        finally:
            B.fin()


def sc_a1(base):
    print("\n== A1 : SIGKILL venu de l'extérieur pendant RefreshSeries (après os.replace) ==")
    B = Banc(base + "/a1")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 12, 1)
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        p = B.lancer("--traiter", "--appliquer", attendre=False)
        attendre(lambda: any((x.get("pct") or 0) >= 100 for x in B.tickets("en-cours")))
        B.E.verrou.acquire()
        try:
            attendre(lambda: os.path.isfile(lien) and not os.path.islink(lien), 30)
            time.sleep(1)
            os.kill(p.pid, signal.SIGKILL)
            p.wait()
        finally:
            B.E.verrou.release()
        reg = B.registre().get("episode:7058") or {}
        ok("A1 après coupure : entrée « bascule / remplace » au registre", reg.get("etat") == "bascule" and reg.get("etape") == "remplace", reg.get("etape"))
        sortie = B.lancer("--traiter", "--appliquer")
        ok("A1 reprise : registre écrit", (B.registre().get("episode:7058") or {}).get("etat") == "sur_le_disque", sortie[-600:])
        sortie = B.lancer("--retour", "episode:7058", "--appliquer")
        ok("A1 --retour possible après coupure", os.path.islink(lien) and os.readlink(lien) == cible, sortie[-300:])
    finally:
        B.fin()


def sc_coupures_trident(base):
    print("\n== Coupure (SIGKILL) à chaque étape du cas Trident (os.replace, PUT Radarr, RefreshMovie, fiche Kodi, corbeille), puis reprise ==")
    for point in ("bascule:avant_replace", "apres_replace", "bascule:copie_en_place", "bascule:put_radarr", "apres_put", "rapatrie",
                  "kodi:en_cours", "kodi:etat_reporte", "ancien_lien:corbeille"):
        B = Banc(base + "/coupure-trident-" + slug(point))
        try:
            lien, cible, sha_src = B.film_trident(12, 900, 6, 3, kodi_id=50)
            dossier = os.path.basename(os.path.dirname(lien))
            dest = B.pool + "/movies/%s/%s" % (dossier, os.path.basename(lien))
            B.lancer("--ajouter", "film:12", "--appliquer")
            B.lancer("--traiter", "--appliquer", env={"RAPATRIER_COUPURE": point})
            reg = B.registre().get("film:12") or {}
            ok("[trident %s] coupure : état noté au registre" % point, B.rc == -9 and reg.get("etat") in ("bascule", "sur_le_disque")
               and reg.get("dossier_radarr_origine") == "/data/trident/films/" + dossier, (B.rc, reg.get("etat"), reg.get("etape")))
            sortie = B.lancer("--traiter", "--appliquer")
            sortie += B.lancer("--surveiller", "--appliquer")
            verifier_trident_fini(B, "[trident %s] reprise" % point, lien, cible, sha_src, dest)
            sortie = B.lancer("--retour", "film:12", "--appliquer")
            kf = list(B.E.kodi_films.values())
            ok("[trident %s] retour complet ensuite" % point, os.path.islink(lien) and os.readlink(lien) == cible and B.E.films[12]["path"] == "/data/trident/films/" + dossier
               and len(kf) == 1 and "/trident/films/" in kf[0]["file"] and kf[0]["playcount"] == 2 and not B.registre(), sortie[-600:])
        finally:
            B.fin()


def sc_a2_a3_a4(base):
    print("\n== A2, A3, A4 : coupures venues de l'extérieur (Arr bloqués, RefreshMovie lent, SetMovieDetails lent) ==")
    orig_raf, orig_rpc = rafraichir_film, kodi_rpc
    g = globals()
    # A2 : bloque Radarr dès que la copie est à 100 % -> kill autour du PUT
    B = Banc(base + "/a2")
    try:
        lien, cible, sha_src = B.film_trident(12, 900, 12, 3, kodi_id=50)
        dest = B.pool + "/movies/Film Test (2020) {tmdb-555}/" + os.path.basename(lien)
        B.lancer("--ajouter", "film:12", "--appliquer")
        p = B.lancer("--traiter", "--appliquer", attendre=False)
        attendre(lambda: any((x.get("pct") or 0) >= 100 for x in B.tickets("en-cours")))
        B.E.verrou.acquire()
        try:
            attendre(lambda: os.path.isfile(dest), 30)
            time.sleep(1)
            os.kill(p.pid, signal.SIGKILL)
            p.wait()
        finally:
            B.E.verrou.release()
        reg = B.registre().get("film:12") or {}
        ok("A2 coupure autour du PUT : journal « put_radarr » au registre", reg.get("etat") == "bascule" and reg.get("etape") == "put_radarr", reg.get("etape"))
        B.lancer("--traiter", "--appliquer")
        B.lancer("--surveiller", "--appliquer")
        verifier_trident_fini(B, "A2 reprise", lien, cible, sha_src, dest)
    finally:
        B.fin()
    # A3 : kill pendant RefreshMovie (après le PUT)
    B = Banc(base + "/a3")
    try:
        lien, cible, sha_src = B.film_trident(12, 900, 12, 3, kodi_id=50)
        dest = B.pool + "/movies/Film Test (2020) {tmdb-555}/" + os.path.basename(lien)
        B.lancer("--ajouter", "film:12", "--appliquer")
        lent = {"v": True}
        def raf(E, m):
            if lent["v"]:
                E.verrou.release()
                time.sleep(8)
                E.verrou.acquire()
            return orig_raf(E, m)
        g["rafraichir_film"] = raf
        p = B.lancer("--traiter", "--appliquer", attendre=False)
        attendre(lambda: B.E.films[12]["path"].startswith("/data/library"), 60)
        time.sleep(0.5)
        os.kill(p.pid, signal.SIGKILL)
        p.wait()
        lent["v"] = False
        time.sleep(9)
        ok("A3 coupure pendant RefreshMovie : registre en « put_radarr »", (B.registre().get("film:12") or {}).get("etape") == "put_radarr")
        B.lancer("--traiter", "--appliquer")
        B.lancer("--surveiller", "--appliquer")
        verifier_trident_fini(B, "A3 reprise", lien, cible, sha_src, dest)
    finally:
        g["rafraichir_film"] = orig_raf
        B.fin()
    # A4 : kill pendant SetMovieDetails (après le scan, avant RemoveMovie)
    B = Banc(base + "/a4")
    try:
        lien, cible, sha_src = B.film_trident(12, 900, 12, 3, kodi_id=50)
        dest = B.pool + "/movies/Film Test (2020) {tmdb-555}/" + os.path.basename(lien)
        B.lancer("--ajouter", "film:12", "--appliquer")
        lent = {"v": True}
        def rpc(E, m, p_):
            if m == "VideoLibrary.SetMovieDetails" and lent["v"]:
                E.verrou.release()
                time.sleep(8)
                E.verrou.acquire()
            return orig_rpc(E, m, p_)
        g["kodi_rpc"] = rpc
        p = B.lancer("--traiter", "--appliquer", attendre=False)
        attendre(lambda: any(a[0] == "VideoLibrary.SetMovieDetails" for a in B.E.kodi_appels), 120)
        time.sleep(0.5)
        os.kill(p.pid, signal.SIGKILL)
        p.wait()
        lent["v"] = False
        time.sleep(9)
        reg = B.registre().get("film:12") or {}
        ok("A4 coupure pendant SetMovieDetails : registre écrit, étape Kodi « en_cours » notée", reg.get("etat") == "sur_le_disque"
           and (reg.get("kodi") or {}).get("etape") == "en_cours", reg.get("kodi"))
        B.lancer("--traiter", "--appliquer")
        B.lancer("--surveiller", "--appliquer")
        verifier_trident_fini(B, "A4 reprise", lien, cible, sha_src, dest)
    finally:
        g["kodi_rpc"] = orig_rpc
        B.fin()


def sc_orphelin_bascule(base):
    print("\n== Opération interrompue sans ticket (ticket perdu) : --surveiller la termine ==")
    B = Banc(base + "/orphelin-bascule")
    try:
        lien, cible, sha_src = B.film_trident(12, 900, 6, 3, kodi_id=50)
        dest = B.pool + "/movies/Film Test (2020) {tmdb-555}/" + os.path.basename(lien)
        B.lancer("--ajouter", "film:12", "--appliquer")
        B.lancer("--traiter", "--appliquer", env={"RAPATRIER_COUPURE": "apres_put"})
        for f in os.listdir(B.r + "/donnees/en-cours"):
            os.unlink(B.r + "/donnees/en-cours/" + f)
        sortie = B.lancer("--surveiller", "--appliquer")
        sortie += B.lancer("--surveiller", "--appliquer")
        verifier_trident_fini(B, "orphelin : --surveiller", lien, cible, sha_src, dest)
    finally:
        B.fin()


def sc_coupures_retour(base):
    print("\n== Coupure pendant un --retour (pool et Trident) : le --retour suivant le termine ==")
    for cas, point in (("pool", "retour_en_cours"), ("pool", "retour_lien_remis"), ("trident", "retour_en_cours"), ("trident", "retour_put")):
        B = Banc(base + "/coupure-retour-%s-%s" % (cas, slug(point)))
        try:
            if cas == "pool":
                lien, cible, _ = B.episode(79, 7058, 4599, 8, 8, 4, 22)
                cle = "episode:7058"
            else:
                lien, cible, _ = B.film_trident(12, 900, 4, 3, kodi_id=50)
                cle = "film:12"
            B.lancer("--ajouter", cle, "--appliquer")
            B.lancer("--traiter", "--appliquer")
            B.lancer("--surveiller", "--appliquer")
            B.lancer("--retour", cle, "--appliquer", env={"RAPATRIER_COUPURE": point})
            ok("[retour %s %s] coupure : registre « retour_en_cours »" % (cas, point), B.rc == -9 and (B.registre().get(cle) or {}).get("etat") == "retour_en_cours")
            sortie = B.lancer("--retour", cle, "--appliquer")
            fini = os.path.islink(lien) and os.readlink(lien) == cible and not B.registre()
            if cas == "trident":
                kf = list(B.E.kodi_films.values())
                fini = fini and B.E.films[12]["path"].startswith("/data/trident/") and len(kf) == 1 and "/trident/films/" in kf[0]["file"] \
                    and not os.path.exists(B.pool + "/movies/Film Test (2020) {tmdb-555}")
            ok("[retour %s %s] le --retour suivant termine (lien d'origine, registre vide)" % (cas, point), fini, sortie[-600:])
        finally:
            B.fin()


def sc_a5_a6(base):
    print("\n== A5 deux --traiter simultanés ; A6 tickets illisibles dans file/ ==")
    B = Banc(base + "/a5")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 12, 1)
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        p1 = B.lancer("--traiter", "--appliquer", attendre=False)
        attendre(lambda: B.tickets("en-cours"), 20)
        s2 = B.lancer("--traiter", "--appliquer")
        ok("A5 sans --attendre : le second rend la main sans rien faire", "rien d'autre fait" in s2 and B.rc == 0, s2)
        open(B.r + "/donnees/file/20261219-000000-0042-episode-7058.json", "w").write(json.dumps({"cle": "episode:7058", "origine": "8480"}))  # doublon
        p3 = B.lancer("--traiter", "--appliquer", "--attendre", attendre=False)
        ok("A5 avec --attendre : file/ vidée tout de suite, puis attente du verrou", attendre(lambda: not B.tickets("file"), 10) and p3.poll() is None)
        p1.communicate(timeout=120)
        o3 = p3.communicate(timeout=120)[0]
        ok("A5 résultat correct, doublon retiré", os.path.isfile(lien) and sha(lien) == sha_src and not B.parts() and "doublon" in open(B.r + "/donnees/journal.log").read(), o3[-400:])
    finally:
        B.fin()
    B = Banc(base + "/a6")
    try:
        B.episode(79, 7058, 4599, 8, 8, 4, 1)
        f = B.r + "/donnees/file"
        os.makedirs(f, exist_ok=True)
        open(f + "/20261219-000000-0001-episode-7058.json", "w").write('{"cle": "episode:70')
        open(f + "/20261219-000000-0002-x.json", "w").write('[1,2]')
        open(f + "/notes.txt", "w").write("x")
        open(f + "/20261219-000000-0003-y.json", "w").write(json.dumps({"cle": "episode:7058", "plan": {"part": "/etc/passwd"}, "copie": {"part": "/etc/passwd"}}))
        s = B.lancer("--traiter", "--appliquer")
        ok("A6 file/ vide après --traiter (sinon l'unité path boucle)", not os.listdir(f), os.listdir(f))
        ok("A6 illisibles mis de côté dans rejets/ (3) et signalés", len(os.listdir(B.r + "/donnees/rejets")) == 3
           and any("écartée" in t for t, c, a in B.E.ntfy), os.listdir(B.r + "/donnees/rejets"))
        t = B.tickets("termines")
        ok("A6 ticket valide de file/ reconstruit sans ses champs internes (plan, copie)", t and "plan" not in t[-1] or (t[-1].get("plan") or {}).get("part") != "/etc/passwd",
           t and t[-1].get("plan"))
    finally:
        B.fin()


def sc_a7(base):
    print("\n== A7 registre illisible : refus d'écrire, alerte, code 3, puis --reconstruire-registre ==")
    B = Banc(base + "/a7")
    try:
        l1, c1, s1 = B.episode(79, 7058, 4599, 8, 8, 4, 1)
        l2, c2, s2 = B.episode(79, 7059, 4600, 8, 9, 4, 2)
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        r = open(B.r + "/donnees/registre.json").read()
        open(B.r + "/donnees/registre.json", "w").write(r[:-5])
        brut = open(B.r + "/donnees/registre.json").read()
        B.lancer("--ajouter", "episode:7059", "--appliquer")
        s = B.lancer("--traiter", "--appliquer")
        ok("A7 --traiter refuse : code 3, registre non réécrit, alerte ntfy", B.rc == 3 and open(B.r + "/donnees/registre.json").read() == brut
           and any("registre illisible" in t for t, c, a in B.E.ntfy), (B.rc, s[-300:]))
        ok("A7 file/ vidée quand même (l'unité path ne boucle pas), lien 7059 intact", not B.tickets("file") and B.tickets("a-traiter") and os.path.islink(l2))
        s = B.lancer("--surveiller", "--appliquer")
        ok("A7 --surveiller refuse aussi (code 3)", B.rc == 3 and open(B.r + "/donnees/registre.json").read() == brut)
        s = B.lancer("--reconstruire-registre")
        ok("A7 reconstruction en simulation : rien d'écrit, entrées annoncées", "episode:7058" in s and "episode:7059" in s
           and open(B.r + "/donnees/registre.json").read() == brut, s[-600:])
        s = B.lancer("--reconstruire-registre", "--appliquer")
        reg = B.registre()
        ok("A7 reconstruction : 7058 sur le disque (cible d'origine retrouvée), 7059 demandé, ancien fichier gardé",
           (reg.get("episode:7058") or {}).get("etat") == "sur_le_disque" and reg["episode:7058"].get("cible_origine") == c1
           and (reg.get("episode:7059") or {}).get("etat") == "demande" and any(f.startswith("registre.json.illisible-") for f in os.listdir(B.r + "/donnees")), s[-600:])
        s = B.lancer("--traiter", "--appliquer")
        ok("A7 traitement repris ensuite", os.path.isfile(l2) and not os.path.islink(l2) and sha(l2) == s2 and set(B.registre()) == {"episode:7058", "episode:7059"}, s[-400:])
        s = B.lancer("--retour", "episode:7058", "--appliquer")
        ok("A7 --retour de 7058 possible après reconstruction", os.path.islink(l1) and os.readlink(l1) == c1, s[-300:])
    finally:
        B.fin()


def sc_a8(base):
    print("\n== A8 vrai fichier déjà en place ; titre supprimé avant traitement ; --retour d'un titre supprimé (+ --forcer-lien) ==")
    B = Banc(base + "/a8")
    try:
        l1, c1, s1 = B.episode(79, 7058, 4599, 8, 8, 4, 1)
        os.unlink(l1)
        open(l1, "wb").write(b"x" * 100)
        s = B.lancer("--ajouter", "episode:7058", "--appliquer")
        ok("A8 vrai fichier : refus clair", "déjà un vrai fichier" in s, s)
        lien, cible, sh = B.film_trident(12, 900, 6, 3, kodi_id=50)
        B.lancer("--ajouter", "film:12", "--appliquer")
        del B.E.films[12]
        s = B.lancer("--traiter", "--appliquer")
        t = B.tickets("termines")[-1]
        ok("A8 film supprimé avant traitement : refus clair, lien intact, intention retirée", t["etat"] == "refuse" and "n'existe plus" in t["message"]
           and os.path.islink(lien) and not B.parts(B.pool) and "film:12" not in B.registre(), t["message"])
        l3, c3, s3 = B.episode(80, 8000, 8001, 1, 1, 4, 5, nom_serie="Autre (2010) {tvdb-1}")
        B.lancer("--ajouter", "episode:8000", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        del B.E.episodes[8000]
        s = B.lancer("--retour", "episode:8000", "--appliquer")
        ok("A8 --retour d'un titre supprimé : refus clair, pas de trace Python, copie gardée", "Traceback" not in s and "n'est plus dans Sonarr" in s
           and "--forcer-lien" in s and B.rc == 1 and os.path.isfile(l3) and not os.path.islink(l3), s[-400:])
        s = B.lancer("--retour", "episode:8000", "--appliquer", "--forcer-lien")
        corb = B.pool + "/.corbeille/sonarr/Autre (2010) {tvdb-1}/Season 01/" + os.path.basename(l3)
        ok("A8 --forcer-lien : lien AllDebrid remis, copie en corbeille, registre vidé", os.path.islink(l3) and os.readlink(l3) == c3
           and os.path.isfile(corb) and sha(corb) == s3 and "episode:8000" not in B.registre() and "Traceback" not in s, s[-400:])
    finally:
        B.fin()


def sc_a9(base):
    print("\n== A9 mise à niveau Sonarr pendant la PREMIÈRE copie : la demande n'est pas perdue ==")
    B = Banc(base + "/a9")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 20, 1)
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        p = B.lancer("--traiter", "--appliquer", "--debit", "4", attendre=False)
        attendre(lambda: any((x.get("pct") or 0) > 20 for x in B.tickets("en-cours")))
        reg = B.registre().get("episode:7058") or {}
        ok("A9 intention inscrite au registre dès l'acceptation (« demande »)", reg.get("etat") == "demande", reg)
        with B.E.verrou:
            os.rename(lien, B.pool + "/.corbeille/sonarr/ancien.mkv")
            _, cible2, sha2 = B.episode(79, 7058, 4700, 8, 8, 21, 2)
            B.E.efichiers.pop(4599, None)
        p.communicate()
        t = B.tickets("termines")[-1]
        reg = B.registre().get("episode:7058") or {}
        ok("A9 ticket en échec, aucun .part, nouveau lien intact, demande gardée (cible en échec = ancienne)", t["etat"] == "echec" and not B.parts()
           and os.path.islink(lien) and reg.get("etat") == "demande" and reg.get("cible_echec") == cible, (t["message"], reg))
        B.lancer("--surveiller", "--appliquer")
        tk = B.tickets("file")
        ok("A9 --surveiller remet la nouvelle version en file", len(tk) == 1 and tk[0]["origine"] == "surveiller", tk)
        s = B.lancer("--traiter", "--appliquer")
        reg = B.registre().get("episode:7058") or {}
        ok("A9 nouvelle version rapatriée, registre à jour", os.path.isfile(lien) and not os.path.islink(lien) and sha(lien) == sha2
           and reg.get("etat") == "sur_le_disque" and reg.get("cible_origine") == cible2, s[-500:])
    finally:
        B.fin()


def sc_a10_a11(base):
    print("\n== A10 --retour avec cible AllDebrid disparue ; A11 noms avec caractères spéciaux ==")
    B = Banc(base + "/a10")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 4, 1)
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        os.unlink(B.r + "/debrid/alldebrid/" + cible[len("/mnt/debrid/alldebrid/"):])
        s = B.lancer("--retour", "episode:7058", "--appliquer")
        ok("A10 refus, copie gardée, registre intact", "refusé" in s and os.path.isfile(lien) and sha(lien) == sha_src
           and (B.registre().get("episode:7058") or {}).get("etat") == "sur_le_disque", s)
    finally:
        B.fin()
    B = Banc(base + "/a11")
    try:
        nom = "L'Été à Noël – #1 50% ? (2020) {tvdb-9}"
        lien, cible, sha_src = B.episode(81, 9100, 9101, 1, 1, 4, 7, nom_serie=nom)
        src = B.r + "/debrid/alldebrid/" + cible[len("/mnt/debrid/alldebrid/"):]
        nouv = os.path.dirname(src) + "/L'Été #1 50% ?.mkv"
        os.rename(src, nouv)
        os.unlink(lien)
        lier(lien, "/mnt/debrid/alldebrid/" + nouv[len(B.r + "/debrid/alldebrid/"):])
        cible = os.readlink(lien)
        B.lancer("--ajouter", "episode:9100", "--appliquer")
        s = B.lancer("--traiter", "--appliquer")
        ok("A11 copie par WebDAV avec caractères spéciaux", os.path.isfile(lien) and sha(lien) == sha_src and "source : WebDAV" in s, s[-600:])
        s = B.lancer("--retour", "episode:9100", "--appliquer")
        ok("A11 retour", os.path.islink(lien) and os.readlink(lien) == cible, s[-300:])
    finally:
        B.fin()


def sc_a12(base):
    print("\n== A12 disque plein en cours de copie (pool sur tmpfs de 64 Mo) ==")
    pool = base + "/a12-pool"
    os.makedirs(pool)
    subprocess.run(["mount", "-t", "tmpfs", "-o", "size=64m", "tmpfs", pool], check=True)
    try:
        for d in ("movies", "tv", ".corbeille/radarr", ".corbeille/sonarr"):
            os.makedirs(pool + "/" + d, exist_ok=True)
        B = Banc(base + "/a12", pool=pool)
        try:
            lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 30, 1)
            B.lancer("--ajouter", "episode:7058", "--appliquer", env={"RAPATRIER_MARGE_GO": "0"})
            p = B.lancer("--traiter", "--appliquer", "--debit", "6", attendre=False, env={"RAPATRIER_MARGE_GO": "0"})
            attendre(lambda: any((x.get("pct") or 0) > 10 for x in B.tickets("en-cours")))
            subprocess.run(["dd", "if=/dev/zero", "of=" + pool + "/remplissage", "bs=1M", "count=60"], capture_output=True)
            o = p.communicate(timeout=120)[0]
            t = B.tickets("termines")
            ok("A12 lien intact, .part supprimé, échec noté", os.path.islink(lien) and os.readlink(lien) == cible and not B.parts()
               and t and t[-1]["etat"] == "echec", o[-500:])
        finally:
            B.fin()
    finally:
        subprocess.run(["umount", pool])
        os.rmdir(pool)


def sc_a13(base):
    print("\n== A13 meilleure version importée en VRAI fichier : --retour refusé (jamais de version plus ancienne) ==")
    B = Banc(base + "/a13")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 4, 1)
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        d = os.path.dirname(lien)
        os.rename(lien, B.pool + "/.corbeille/sonarr/old.mkv")
        nv = d + "/Serie - S08E08 [Bluray-2160p].mkv"
        fichier_video(nv, 5, 9)
        sha_nv = sha(nv)
        B.E.efichiers.pop(4599)
        B.E.efichiers[4700] = {"id": 4700, "seriesId": 79, "seasonNumber": 8, "path": B.E.conteneur(nv), "size": os.path.getsize(nv)}
        B.E.episodes[7058]["episodeFileId"] = 4700
        B.lancer("--surveiller", "--appliquer")
        reg = B.registre().get("episode:7058") or {}
        ok("A13 --surveiller : entrée « nouvelle_locale » (pas de recopie du chemin sur l'ancienne identité)", reg.get("etat") == "nouvelle_locale"
           and reg.get("cible_origine") == cible, reg.get("etat"))
        s = B.lancer("--retour", "episode:7058", "--appliquer")
        ok("A13 --retour refusé avec explication, meilleure version intacte, rien mis en corbeille", B.rc == 1 and "Retour au streaming impossible" in s
           and os.path.isfile(nv) and not os.path.islink(nv) and sha(nv) == sha_nv
           and not os.path.exists(B.pool + "/.corbeille/sonarr/Serie (2005) {tvdb-73762}"), s[-400:])
        # même fichier réimporté sous un autre id (rescan) : l'empreinte tranche, le retour reste possible
        B2 = Banc(base + "/a13b")
        try:
            lien2, cible2, sha2 = B2.episode(79, 7058, 4599, 8, 8, 4, 3)
            B2.lancer("--ajouter", "episode:7058", "--appliquer")
            B2.lancer("--traiter", "--appliquer")
            f = B2.E.efichiers.pop(4599)
            B2.E.efichiers[4800] = dict(f, id=4800)
            B2.E.episodes[7058]["episodeFileId"] = 4800
            s = B2.lancer("--retour", "episode:7058", "--appliquer")
            ok("A13 même copie réimportée (autre id, même sha256) : retour accepté", os.path.islink(lien2) and os.readlink(lien2) == cible2, s[-300:])
        finally:
            B2.fin()
    finally:
        B.fin()


def sc_mineurs(base):
    print("\n== Mineurs : reports séparés des interruptions, --traiter en simulation sans boucle, demande annulée par un retour ==")
    B = Banc(base + "/mineurs")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 30, 1)
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        B.E.lecture = True
        for i in range(3):
            B.lancer("--traiter", "--appliquer")
            for f in os.listdir(B.r + "/donnees/attente"):
                p = B.r + "/donnees/attente/" + f
                t = json.load(open(p))
                t["reessayer_apres"] = 0
                json.dump(t, open(p, "w"))
            B.lancer("--surveiller", "--appliquer")
        B.E.lecture = False
        t = B.tickets("a-traiter")
        ok("3 reports « la box lit » comptés à part (reports=3, interruptions=0)", t and t[0].get("reports") == 3 and t[0].get("interruptions") == 0, t)
        p = B.lancer("--traiter", "--appliquer", "--debit", "4", attendre=False)
        attendre(lambda: (B.tickets("en-cours") or [{}])[0].get("copie", {}).get("point"), 60)
        os.kill(p.pid, signal.SIGKILL)
        p.wait()
        try:
            r = subprocess.run([sys.executable, "-I", SCRIPT, "--traiter"], env=B.env, capture_output=True, text=True, timeout=30)
            ok("--traiter en simulation avec un ticket interrompu : se termine, n'écrit rien", r.returncode == 0 and B.tickets("en-cours"), r.stdout[-300:])
        except subprocess.TimeoutExpired:
            ok("--traiter en simulation avec un ticket interrompu : se termine", False, "boucle infinie")
        s = B.lancer("--traiter", "--appliquer")
        ok("après 3 reports + 1 coupure : reprise (pas d'abandon), copie identique", os.path.isfile(lien) and not os.path.islink(lien) and sha(lien) == sha_src
           and B.tickets("termines")[-1]["etat"] == "termine", s[-500:])
        l2, c2, _ = B.episode(79, 7059, 4600, 8, 9, 4, 2)
        B.lancer("--ajouter", "episode:7059", "--appliquer")
        B.lancer("--surveiller", "--appliquer")           # accepte la demande (file interne + intention), sans traiter
        ok("demande acceptée : intention au registre", (B.registre().get("episode:7059") or {}).get("etat") == "demande")
        s = B.lancer("--retour", "episode:7059", "--appliquer")
        ok("--retour d'un titre seulement demandé : demande annulée, ticket annulé, lien intact", "episode:7059" not in B.registre()
           and not B.tickets("a-traiter") and os.path.islink(l2), s[-300:])
    finally:
        B.fin()


def sc_kodi_echec(base):
    print("\n== Étape Kodi en échec (le scan ne crée pas la fiche) : retentée par --surveiller, au plus N fois ==")
    B = Banc(base + "/kodi-echec")
    try:
        lien, cible, sha_src = B.film_trident(12, 900, 4, 3, kodi_id=50)
        dest = B.pool + "/movies/Film Test (2020) {tmdb-555}/" + os.path.basename(lien)
        B.E.scan_vide = True
        B.lancer("--ajouter", "film:12", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        k = (B.registre().get("film:12") or {}).get("kodi") or {}
        ok("Kodi : échec 1 noté, ancienne fiche et ancien lien gardés", k.get("etape") == "echec" and k.get("essais") == 1 and 50 in B.E.kodi_films and os.path.islink(lien), k)
        B.lancer("--surveiller", "--appliquer")
        k = (B.registre().get("film:12") or {}).get("kodi") or {}
        ok("Kodi : --surveiller retente (essai 2)", k.get("etape") == "echec" and k.get("essais") == 2, k)
        B.E.scan_vide = False
        B.lancer("--surveiller", "--appliquer")
        verifier_trident_fini(B, "Kodi retenté avec succès", lien, cible, sha_src, dest)
    finally:
        B.fin()
    B = Banc(base + "/kodi-echec-max")
    try:
        lien, cible, sha_src = B.film_trident(12, 900, 4, 3, kodi_id=50)
        B.E.scan_vide = True
        B.env["RAPATRIER_KODI_ESSAIS"] = "2"
        B.lancer("--ajouter", "film:12", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        B.lancer("--surveiller", "--appliquer")
        n = len([a for a in B.E.kodi_appels if a[0] == "VideoLibrary.Scan"])
        B.lancer("--surveiller", "--appliquer")
        k = (B.registre().get("film:12") or {}).get("kodi") or {}
        ok("Kodi : après le maximum, « echec_definitif », alerte, plus de nouvel essai", k.get("etape") == "echec_definitif"
           and len([a for a in B.E.kodi_appels if a[0] == "VideoLibrary.Scan"]) == n and any("fiche Kodi" in t for t, c, a in B.E.ntfy), k)
    finally:
        B.fin()


def sc_integrite_course(base):
    print("\n== forcer_integrite : un contrôle de nuit qui réécrit un résultat ANTÉRIEUR au forçage est détecté et le forçage refait ==")
    B = Banc(base + "/integrite")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 4, 1)
        json.dump({"res": {"e:4599": {"t": 1, "taille": 1}}}, open(B.r + "/integrite/etat.json", "w"))
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        reg = B.registre()["episode:7058"]
        ok("clé retirée et heure du forçage notée", "e:4599" not in json.load(open(B.r + "/integrite/etat.json"))["res"] and reg.get("integrite") == "forcee"
           and reg.get("integrite_t"))
        json.dump({"res": {"e:4599": {"t": 1, "taille": 1}}}, open(B.r + "/integrite/etat.json", "w"))     # integrite-biblio réécrit son ancien état
        B.lancer("--surveiller", "--appliquer")
        ok("--surveiller refait le forçage (course perdue détectée)", "e:4599" not in json.load(open(B.r + "/integrite/etat.json"))["res"])
        json.dump({"res": {"e:4599": {"t": int(time.time()) + 10, "taille": 1}}}, open(B.r + "/integrite/etat.json", "w"))   # vrai contrôle postérieur
        B.lancer("--surveiller", "--appliquer")
        ok("un résultat postérieur au forçage est gardé", "e:4599" in json.load(open(B.r + "/integrite/etat.json"))["res"])
    finally:
        B.fin()


def sc_unite_path(base):
    print("\n== Unité .path RÉELLE (systemd-run transitoire, retirée à la fin) : jamais arrêtée par un ticket resté dans file/ ==")
    if not shutil.which("systemd-run"):
        ok("systemd-run disponible", False)
        return
    B = Banc(base + "/unite-path")
    nom = "banc-rapatriement-%d" % os.getpid()
    f = B.r + "/donnees/file"
    os.makedirs(f, exist_ok=True)
    def show(u, prop):
        return subprocess.run(["systemctl", "show", "-p", prop, "--value", u], capture_output=True, text=True).stdout.strip()
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 4, 31)
        env = ["--setenv=%s=%s" % (k, v) for k, v in B.env.items() if k.startswith(("RAPATRIER_", "BANC_", "MEDIA_DECISIONS_DITES"))]   # environnement-20261225 : l'unité transitoire écrit aussi ses décisions dans le dossier d'essai
        r = subprocess.run(["systemd-run", "--unit=" + nom, "--path-property=DirectoryNotEmpty=" + f, "--property=TimeoutStartSec=300",
                            "--property=TimeoutStopSec=20"] + env + [sys.executable, "-I", os.path.abspath(SCRIPT), "--traiter", "--appliquer", "--attendre"],
                           capture_output=True, text=True)
        ok("unité path transitoire créée", r.returncode == 0 and show(nom + ".path", "ActiveState") == "active", r.stderr[-300:])
        # 1) tickets illisibles et fichier non .json
        open(f + "/20261219-000000-0001-episode-7058.json", "w").write('{"cle": "episode:70')
        open(f + "/20261219-000000-0002-x.json", "w").write("[1,2]")
        open(f + "/notes.txt", "w").write("x")
        attendre(lambda: not os.listdir(f) and show(nom + ".service", "ActiveState") == "inactive", 30, 0.2)
        time.sleep(3)
        ok("illisibles : file/ vidée, path toujours active (pas de start-limit-hit)", not os.listdir(f) and show(nom + ".path", "ActiveState") == "active"
           and show(nom + ".path", "Result") == "success" and len(os.listdir(B.r + "/donnees/rejets")) == 3,
           (os.listdir(f), show(nom + ".path", "ActiveState"), show(nom + ".path", "Result")))
        # 2) verrou de traitement tenu (comme par --surveiller ou un --retour) pendant qu'une demande arrive
        v = open(B.r + "/donnees/.verrou", "a")
        fcntl.flock(v, fcntl.LOCK_EX)
        try:
            B.lancer("--ajouter", "episode:7058", "--appliquer")
            attendre(lambda: not os.listdir(f), 20, 0.2)
            time.sleep(6)
            ok("verrou tenu : file/ vidée vers a-traiter/, service en attente du verrou, path active", not os.listdir(f) and B.tickets("a-traiter")
               and show(nom + ".service", "ActiveState") in ("activating", "active") and show(nom + ".path", "ActiveState") == "active",
               (os.listdir(f), show(nom + ".service", "ActiveState"), show(nom + ".path", "ActiveState")))
        finally:
            fcntl.flock(v, fcntl.LOCK_UN)
            v.close()
        attendre(lambda: show(nom + ".service", "ActiveState") == "inactive" and os.path.isfile(lien) and not os.path.islink(lien), 120, 0.3)
        ok("verrou rendu : la demande est traitée par le service déjà lancé", os.path.isfile(lien) and not os.path.islink(lien) and sha(lien) == sha_src)
        # 3) fichier caché (écriture atomique .tmp en cours) : ignoré par DirectoryNotEmpty, pas de boucle
        open(f + "/.demande.json.tmp", "w").write("{")
        time.sleep(10)
        ok("fichier caché en cours d'écriture : aucune relance en boucle, path active", show(nom + ".path", "ActiveState") == "active"
           and show(nom + ".path", "Result") == "success", (show(nom + ".path", "ActiveState"), show(nom + ".path", "Result")))
        os.unlink(f + "/.demande.json.tmp")
    finally:
        subprocess.run(["systemctl", "stop", nom + ".path", nom + ".service"], capture_output=True)
        subprocess.run(["systemctl", "reset-failed", nom + ".path", nom + ".service"], capture_output=True)
        reste = subprocess.run(["systemctl", "list-units", "--all", "--no-legend", nom + "*"], capture_output=True, text=True).stdout.strip()
        ok("unités transitoires retirées", not reste, reste)
        B.fin()


# ------------------------------------------------------------------------------------------------ corrections 2 du 19/12 (N1, N3, N4, N5, N6, N7, P2)
DOSSIER_FT = "Film Test (2020) {tmdb-555}"


def echeance(B, cle=None):
    """Banc : les tickets en attente (report ou nouvel essai passager) deviennent dus tout de suite (au lieu d'attendre le délai)."""
    d = B.r + "/donnees/attente"
    for f in os.listdir(d) if os.path.isdir(d) else []:
        p = d + "/" + f
        t = json.load(open(p))
        if cle is None or t.get("cle") == cle:
            t["reessayer_apres"] = 0
            json.dump(t, open(p, "w"))


def ntfy_titres(B, mot):
    return [t for t, c, a in B.E.ntfy if mot in t]


def sc_n1(base):
    print("\n== N1 Trident : Radarr injoignable juste après le PUT — copie GARDÉE, entrée en bascule, --surveiller finit ou défait ==")
    # A) Radarr revient et reprend la copie : --surveiller termine
    B = Banc(base + "/n1-finir")
    try:
        lien, cible, sha_src = B.film_trident(12, 900, 8, 3, kodi_id=50)
        dest = B.pool + "/movies/%s/%s" % (DOSSIER_FT, os.path.basename(lien))
        B.E.panne_apres_put = True
        B.lancer("--ajouter", "film:12", "--appliquer")
        s = B.lancer("--traiter", "--appliquer")
        reg = B.registre().get("film:12") or {}
        att = B.tickets("attente")
        ok("N1 Radarr tombé après le PUT : copie GARDÉE sur le pool (identique), lien du Trident intact", os.path.isfile(dest) and sha(dest) == sha_src
           and os.path.islink(lien) and os.readlink(lien) == cible, s[-900:])
        ok("N1 Radarr pointe le pool ET la copie est là (jamais un dossier vide)", B.E.films[12]["path"].startswith("/data/library/") and os.path.isfile(dest))
        ok("N1 registre : « bascule », étape exacte put_radarr, attente_radarr notée", reg.get("etat") == "bascule" and reg.get("etape") == "put_radarr"
           and (reg.get("attente_radarr") or {}).get("essais") == 1, (reg.get("etat"), reg.get("etape"), reg.get("attente_radarr")))
        ok("N1 ticket en attente, message exact (copie gardée, rien retiré), jamais « chemin du Trident remis »", att and att[0]["etat"] == "attente"
           and "copie est GARDÉE" in att[0]["message"] and "put_radarr" in att[0]["message"] and "chemin du Trident remis" not in att[0]["message"]
           and not B.tickets("termines"), att and att[0]["message"])
        n = ntfy_titres(B, "Radarr injoignable")
        ok("N1 une notification exacte « Radarr injoignable » (copie gardée, étape put_radarr)", len(n) == 1 and any(
           "copie est GARDÉE" in c and "put_radarr" in c for t, c, a in B.E.ntfy if "Radarr injoignable" in t) and not ntfy_titres(B, "Sur le disque"), B.E.ntfy)
        ok("N1 fiche Kodi du Trident intacte", 50 in B.E.kodi_films and len(B.E.kodi_films) == 1)
        s = B.lancer("--surveiller", "--appliquer")
        reg = B.registre().get("film:12") or {}
        ok("N1 --surveiller pendant la panne : rien retiré, toujours « bascule », pas de seconde alerte", reg.get("etat") == "bascule" and os.path.isfile(dest)
           and len(ntfy_titres(B, "Radarr injoignable")) == 1, s[-500:])
        B.E.panne = B.E.panne_apres_put = False
        s = B.lancer("--surveiller", "--appliquer")
        verifier_trident_fini(B, "N1 Radarr revenu : --surveiller termine", lien, cible, sha_src, dest)
        t = B.tickets("termines")
        ok("N1 ticket fermé « termine » et notification « Sur le disque »", t and t[-1]["etat"] == "termine" and not B.tickets("attente")
           and ntfy_titres(B, "Sur le disque"), (t and t[-1]["etat"], s[-600:]))
        ok("N1 plus d'attente_radarr ni de message de panne au registre", "attente_radarr" not in (B.registre().get("film:12") or {}))
    finally:
        B.fin()
    # B) Radarr revient mais ne reprend pas la copie : --surveiller défait (chemin remis ET relu, puis seulement copie retirée)
    B = Banc(base + "/n1-defaire")
    try:
        lien, cible, sha_src = B.film_trident(12, 900, 8, 3, kodi_id=50)
        dest = B.pool + "/movies/%s/%s" % (DOSSIER_FT, os.path.basename(lien))
        B.E.panne_apres_put = True
        B.lancer("--ajouter", "film:12", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        ok("N1-B préalable : copie gardée, bascule", os.path.isfile(dest) and (B.registre().get("film:12") or {}).get("etat") == "bascule")
        B.E.panne = B.E.panne_apres_put = False
        B.E.radarr_refuse = True
        s = B.lancer("--surveiller", "--appliquer")
        reg = B.registre()
        t = B.tickets("termines")
        ok("N1-B Radarr remis sur le Trident (relu), movieFile = lien d'origine", B.E.films[12]["path"] == "/data/trident/films/" + DOSSIER_FT
           and (B.E.films[12].get("movieFile") or {}).get("path", "").startswith("/data/trident/films/"), B.E.films[12])
        ok("N1-B copie retirée seulement après, lien du Trident intact", not os.path.exists(os.path.dirname(dest)) and os.path.islink(lien)
           and os.readlink(lien) == cible, s[-600:])
        ok("N1-B message exact « chemin du Trident remis et vérifié », ticket fermé en échec, demande gardée (cible en échec)",
           t and t[-1]["etat"] == "echec" and "remis et vérifié" in t[-1]["message"] and (reg.get("film:12") or {}).get("etat") == "demande"
           and reg["film:12"].get("cible_echec") == cible and 50 in B.E.kodi_films, (t and t[-1].get("message"), reg))
    finally:
        B.fin()


def sc_n3(base):
    print("\n== N3 --retour Trident coupé, terminé par --surveiller : rebascule Kodi gardée (« retour_kodi »), gardes, essais, echec_definitif ==")
    for variante in ("reussite", "max"):
        B = Banc(base + "/n3-" + variante)
        try:
            lien, cible, sha_src = B.film_trident(12, 900, 6, 3, kodi_id=50)
            B.lancer("--ajouter", "film:12", "--appliquer")
            B.lancer("--traiter", "--appliquer")
            reg = B.registre().get("film:12") or {}
            ok("N3 [%s] préalable : rapatrié, fiche Kodi sur le pool" % variante, reg.get("etat") == "sur_le_disque" and (reg.get("kodi") or {}).get("etape") == "fait")
            B.lancer("--retour", "film:12", "--appliquer", env={"RAPATRIER_COUPURE": "retour_put"})
            ok("N3 [%s] coupure pendant le --retour : « retour_en_cours »" % variante, B.rc == -9 and (B.registre().get("film:12") or {}).get("etat") == "retour_en_cours")
            if variante == "reussite":
                s = B.lancer("--surveiller", "--appliquer", env={"RAPATRIER_KODI_URLS": "http://127.0.0.1:1/jsonrpc"})
                reg = B.registre().get("film:12") or {}
                ok("N3 box éteinte : retour terminé (lien, Radarr) et rebascule Kodi CONSERVÉE (« retour_kodi », même état que le chemin normal)",
                   os.path.islink(lien) and os.readlink(lien) == cible and B.E.films[12]["path"] == "/data/trident/films/" + DOSSIER_FT
                   and reg.get("etat") == "retour_kodi" and (reg.get("kodi_retour") or {}).get("etape") == "a_faire", (reg.get("etat"), reg.get("kodi_retour"), s[-500:]))
                B.E.lecture = True
                B.lancer("--surveiller", "--appliquer")
                ok("N3 lecture en cours : rebascule reportée, aucune écriture Kodi pendant la lecture, essais non comptés",
                   (B.registre().get("film:12") or {}).get("etat") == "retour_kodi" and (B.registre()["film:12"].get("kodi_retour") or {}).get("essais", 0) == 0
                   and not [a for a in B.E.kodi_appels if a[2] and a[0] in ("VideoLibrary.Scan", "VideoLibrary.SetMovieDetails", "VideoLibrary.RemoveMovie")])
                B.E.lecture = False
                open(B.r + "/KODI-VERROU", "w").write("autre-tache pid %d\n" % os.getpid())
                B.lancer("--surveiller", "--appliquer")
                ok("N3 KODI-VERROU tenu par une autre tâche : reporté, verrou respecté", (B.registre().get("film:12") or {}).get("etat") == "retour_kodi"
                   and open(B.r + "/KODI-VERROU").read().startswith("autre-tache"))
                os.unlink(B.r + "/KODI-VERROU")
                s = B.lancer("--surveiller", "--appliquer")
                kf = list(B.E.kodi_films.values())
                ok("N3 box disponible : fiche Kodi rebasculée sur le Trident avec l'état vu, une seule fiche, registre vide", len(kf) == 1
                   and "/trident/films/" in kf[0]["file"] and kf[0]["playcount"] == 2 and kf[0]["resume"]["position"] == 1234.0 and not B.registre(), (kf, s[-400:]))
                # chemin normal (sans coupure) avec la box éteinte : même état « retour_kodi »
                B.lancer("--ajouter", "film:12", "--appliquer")
                B.lancer("--traiter", "--appliquer")
                B.lancer("--retour", "film:12", "--appliquer", env={"RAPATRIER_KODI_URLS": "http://127.0.0.1:1/jsonrpc"})
                reg = B.registre().get("film:12") or {}
                ok("N3 chemin normal, box éteinte : même état « retour_kodi » (a_faire)", reg.get("etat") == "retour_kodi"
                   and (reg.get("kodi_retour") or {}).get("etape") == "a_faire", reg.get("kodi_retour"))
            else:
                B.E.scan_vide = True
                B.env["RAPATRIER_KODI_ESSAIS"] = "2"
                B.lancer("--surveiller", "--appliquer")
                k = (B.registre().get("film:12") or {}).get("kodi_retour") or {}
                ok("N3 [max] scan sans fiche : échec 1/2 compté", (B.registre().get("film:12") or {}).get("etat") == "retour_kodi" and k.get("etape") == "echec"
                   and k.get("essais") == 1, k)
                B.lancer("--surveiller", "--appliquer")
                k = (B.registre().get("film:12") or {}).get("kodi_retour") or {}
                n = len([a for a in B.E.kodi_appels if a[0] == "VideoLibrary.Scan"])
                B.lancer("--surveiller", "--appliquer")
                ok("N3 [max] au maximum : echec_definitif, alerte ntfy, plus aucun essai", k.get("etape") == "echec_definitif" and k.get("essais") == 2
                   and ntfy_titres(B, "fiche Kodi à revoir (retour)") and len([a for a in B.E.kodi_appels if a[0] == "VideoLibrary.Scan"]) == n, k)
        finally:
            B.fin()


def sc_n4(base):
    print("\n== N4 nouvelle version importée en vrai fichier (« nouvelle_locale ») puis version suivante en lien AllDebrid : remise en file ==")
    B = Banc(base + "/n4")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 4, 1)
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        d = os.path.dirname(lien)
        os.rename(lien, B.pool + "/.corbeille/sonarr/old.mkv")
        nv = d + "/Serie - S08E08 [Bluray-1080p].mkv"
        fichier_video(nv, 5, 9)
        B.E.efichiers.pop(4599)
        B.E.efichiers[4700] = {"id": 4700, "seriesId": 79, "seasonNumber": 8, "path": B.E.conteneur(nv), "size": os.path.getsize(nv)}
        B.E.episodes[7058]["episodeFileId"] = 4700
        B.lancer("--surveiller", "--appliquer")
        reg = B.registre().get("episode:7058") or {}
        ok("N4 contenu vraiment changé : « nouvelle_locale » (nouvelle version déjà locale), message clair", reg.get("etat") == "nouvelle_locale"
           and "rien à faire" in (reg.get("message") or "") and "Retour au streaming impossible" in reg.get("message", ""), reg.get("message"))
        e = json.loads(B.lancer("--etat"))
        v = [x for x in e["titres"] if x["cle"] == "episode:7058"]
        ok("N4 état visible « nouvelle_version_locale », pas de retour proposé", v and v[0]["etat"] == "nouvelle_version_locale" and not v[0]["peut_revenir"], v)
        s = B.lancer("--retour", "episode:7058", "--appliquer")
        ok("N4 --retour impossible avec explication, Bluray intact", B.rc == 1 and "Retour au streaming impossible" in s and os.path.isfile(nv), s[-300:])
        n = len(B.E.ntfy)
        B.lancer("--surveiller", "--appliquer")
        ok("N4 passage suivant : rien de plus (pas de nouvelle notification)", len(B.E.ntfy) == n and (B.registre().get("episode:7058") or {}).get("etat") == "nouvelle_locale")
        # Sonarr met encore à niveau : Remux en lien AllDebrid (le Bluray part dans sa corbeille)
        os.rename(nv, B.pool + "/.corbeille/sonarr/bluray.mkv")
        B.E.efichiers.pop(4700)
        lien3, cible3, sha3 = B.episode(79, 7058, 4800, 8, 8, 6, 3)
        B.lancer("--surveiller", "--appliquer")
        tk = B.tickets("file") + B.tickets("a-traiter")
        reg = B.registre().get("episode:7058") or {}
        ok("N4 pas de cul-de-sac : la version suivante en lien est remise en file (« a_rapatrier »)", len(tk) == 1 and reg.get("etat") == "a_rapatrier", (tk, reg.get("etat")))
        e = json.loads(B.lancer("--etat"))
        v = [x for x in e["titres"] if x["cle"] == "episode:7058"]
        ok("N4 état visible « nouvelle_version_en_cours »", v and v[0]["etat"] == "nouvelle_version_en_cours", v)
        s = B.lancer("--traiter", "--appliquer")
        reg = B.registre().get("episode:7058") or {}
        ok("N4 nouvelle version rapatriée à l'octet, registre à jour", os.path.isfile(lien3) and not os.path.islink(lien3) and sha(lien3) == sha3
           and reg.get("etat") == "sur_le_disque" and reg.get("cible_origine") == cible3 and reg.get("fichier_id") == 4800, s[-500:])
    finally:
        B.fin()


def sc_n5(base):
    print("\n== N5 renommage par Sonarr / Radarr (même contenu) : le chemin est mis à jour, jamais « nouvelle_locale » ; retour possible ==")
    B = Banc(base + "/n5")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 4, 2)
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        nn = os.path.dirname(lien) + "/Serie - S08E08 - Le Vrai Titre [WEBDL-1080p].mkv"
        os.rename(lien, nn)
        B.E.efichiers[4599]["path"] = B.E.conteneur(nn)
        s = B.lancer("--surveiller", "--appliquer")
        reg = B.registre().get("episode:7058") or {}
        ok("N5 renommage (même id) : toujours « sur_le_disque », chemin mis à jour au registre", reg.get("etat") == "sur_le_disque" and reg.get("chemin") == nn
           and "renommée" in s, (reg.get("etat"), reg.get("chemin"), s[-300:]))
        # réimport sous un autre id ET nouveau nom (même contenu) : le sha256 tranche
        nn2 = os.path.dirname(lien) + "/Serie - S08E08 - Le Vrai Titre [HDTV-1080p].mkv"
        os.rename(nn, nn2)
        f = B.E.efichiers.pop(4599)
        B.E.efichiers[4650] = dict(f, id=4650, path=B.E.conteneur(nn2))
        B.E.episodes[7058]["episodeFileId"] = 4650
        B.lancer("--surveiller", "--appliquer")
        reg = B.registre().get("episode:7058") or {}
        ok("N5 autre id + autre nom, même sha256 : « sur_le_disque », id et chemin à jour", reg.get("etat") == "sur_le_disque" and reg.get("chemin") == nn2
           and reg.get("fichier_id") == 4650, (reg.get("etat"), reg.get("chemin"), reg.get("fichier_id")))
        s = B.lancer("--retour", "episode:7058", "--appliquer")
        corb = B.pool + "/.corbeille/sonarr/Serie (2005) {tvdb-73762}/Season 08/" + os.path.basename(nn2)
        ok("N5 --retour après renommage : lien d'origine remis au chemin actuel, copie en corbeille, registre vide", os.path.islink(nn2)
           and os.readlink(nn2) == cible and os.path.isfile(corb) and sha(corb) == sha_src and not B.registre(), s[-400:])
    finally:
        B.fin()
    B = Banc(base + "/n5-trident")
    try:
        lien, cible, sha_src = B.film_trident(12, 900, 4, 3, kodi_id=50)
        B.lancer("--ajouter", "film:12", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        dest = B.pool + "/movies/%s/%s" % (DOSSIER_FT, os.path.basename(lien))
        nn = os.path.dirname(dest) + "/Film Test (2020) [Remux-2160p][TrueHD 7.1].mkv"
        os.rename(dest, nn)
        B.E.films[12]["movieFile"]["path"] = B.E.conteneur(nn)
        B.lancer("--surveiller", "--appliquer")
        reg = B.registre().get("film:12") or {}
        ok("N5 Radarr renomme la copie (cas Trident) : « sur_le_disque », chemin à jour", reg.get("etat") == "sur_le_disque" and reg.get("chemin") == nn, reg.get("chemin"))
        s = B.lancer("--retour", "film:12", "--appliquer")
        ok("N5 --retour Trident après renommage : lien sur le Trident, Radarr remis, copie en corbeille", os.path.islink(lien) and os.readlink(lien) == cible
           and B.E.films[12]["path"] == "/data/trident/films/" + DOSSIER_FT and not os.path.exists(nn)
           and ("film:12" not in B.registre() or (B.registre().get("film:12") or {}).get("etat") == "retour_kodi"), s[-500:])
    finally:
        B.fin()


def sc_n6(base):
    print("\n== N6 refus passagers : intention gardée, nouvel essai par --surveiller, délai croissant, maximum puis échec définitif ==")
    B = Banc(base + "/n6")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 4, 1)
        src = B.r + "/debrid/alldebrid/" + cible[len("/mnt/debrid/alldebrid/"):]
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        os.rename(src, src + ".cache")                       # montage AllDebrid qui redémarre
        s = B.lancer("--traiter", "--appliquer")
        att = B.tickets("attente")
        reg = B.registre().get("episode:7058") or {}
        ok("N6 cible AllDebrid muette : « échec à réessayer », pas de refus, intention gardée, lien intact", att and att[0]["etat"] == "a_reessayer"
           and "ne répond pas" in att[0]["message"] and reg.get("etat") == "demande" and (reg.get("passager") or {}).get("essais") == 1
           and os.path.islink(lien) and not B.tickets("termines") and not ntfy_titres(B, "Garder sur le disque :"), (att, reg, s[-400:]))
        e = json.loads(B.lancer("--etat"))
        v = [x for x in e["titres"] if x["cle"] == "episode:7058"]
        ok("N6 état visible « echec_a_reessayer » avec l'heure du prochain essai", v and v[0]["etat"] == "echec_a_reessayer" and v[0]["prochain_essai"], v)
        B.lancer("--surveiller", "--appliquer")
        ok("N6 délai pas écoulé : --surveiller attend", B.tickets("attente") and not B.tickets("a-traiter"))
        os.rename(src + ".cache", src)
        echeance(B)
        B.lancer("--surveiller", "--appliquer")
        ok("N6 délai écoulé : --surveiller remet le titre en file interne", B.tickets("a-traiter") and not B.tickets("attente"))
        s = B.lancer("--traiter", "--appliquer")
        reg = B.registre().get("episode:7058") or {}
        ok("N6 nouvel essai réussi : copie identique, registre sans trace du passager", os.path.isfile(lien) and not os.path.islink(lien) and sha(lien) == sha_src
           and reg.get("etat") == "sur_le_disque" and "passager" not in reg, s[-400:])
    finally:
        B.fin()
    # taille incohérente (Sonarr pas encore rafraîchi) : passager aussi ; ticket perdu : --surveiller relance depuis le registre
    B = Banc(base + "/n6-taille")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 4, 4)
        B.E.efichiers[4599]["size"] = 123
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        reg = B.registre().get("episode:7058") or {}
        ok("N6 taille incohérente : passager (intention gardée)", reg.get("etat") == "demande" and (reg.get("passager") or {}).get("essais") == 1
           and "taille incohérente" in reg.get("message", ""), reg)
        B.E.efichiers[4599]["size"] = 4 * MO + 64
        for f in os.listdir(B.r + "/donnees/attente"):
            os.unlink(B.r + "/donnees/attente/" + f)      # ticket perdu
        r = json.load(open(B.r + "/donnees/registre.json"))
        r["episode:7058"]["passager"]["prochain"] = 0
        json.dump(r, open(B.r + "/donnees/registre.json", "w"))
        B.lancer("--surveiller", "--appliquer")
        tk = B.tickets("file") + B.tickets("a-traiter")
        ok("N6 ticket perdu : --surveiller relance depuis le registre, compteur gardé", len(tk) == 1 and tk[0].get("passagers") == 1, tk)
        B.lancer("--traiter", "--appliquer")
        ok("N6 rapatrié ensuite", os.path.isfile(lien) and not os.path.islink(lien) and sha(lien) == sha_src)
    finally:
        B.fin()
    # délai croissant, maximum, échec définitif notifié, puis relance seulement sur une nouvelle version
    B = Banc(base + "/n6-max")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 4, 5)
        src = B.r + "/debrid/alldebrid/" + cible[len("/mnt/debrid/alldebrid/"):]
        B.env.update(RAPATRIER_PASSAGERS_MAX="3", RAPATRIER_PASSAGER_DELAI_S="100", RAPATRIER_PASSAGER_DELAI_MAX_S="300")
        os.rename(src, src + ".cache")
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        delais = []
        for i in range(4):
            B.lancer("--traiter", "--appliquer")
            att = B.tickets("attente")
            if att:
                delais.append(att[0].get("delai_s"))
                echeance(B)
                B.lancer("--surveiller", "--appliquer")
        ok("N6 délai croissant plafonné (100 s, 200 s, 300 s)", delais == [100, 200, 300], delais)
        t = B.tickets("termines")
        reg = B.registre().get("episode:7058") or {}
        ok("N6 au-delà du maximum : « echec_definitif » (ticket et registre), intention gardée, lien intact", t and t[-1]["etat"] == "echec_definitif"
           and reg.get("etat") == "echec_definitif" and reg.get("cible_echec") == cible and os.path.islink(lien), (t and t[-1], reg))
        ok("N6 échec définitif notifié", any("Échec définitif" in c for tt, c, a in B.E.ntfy), B.E.ntfy)
        e = json.loads(B.lancer("--etat"))
        v = [x for x in e["titres"] if x["cle"] == "episode:7058"]
        ok("N6 état visible « echec_definitif »", v and v[0]["etat"] == "echec_definitif", v)
        B.lancer("--surveiller", "--appliquer")
        ok("N6 même version : pas de relance automatique après l'échec définitif", not B.tickets("file") and not B.tickets("a-traiter"))
        os.unlink(lien)                                    # Sonarr importe une nouvelle version (nouveau lien)
        lien2, cible2, sha2 = B.episode(79, 7058, 4599, 8, 8, 5, 6)
        B.lancer("--surveiller", "--appliquer")
        ok("N6 nouvelle version : relance (intention « demande » à nouveau)", (B.tickets("file") or B.tickets("a-traiter"))
           and (B.registre().get("episode:7058") or {}).get("etat") == "demande")
        B.lancer("--traiter", "--appliquer")
        ok("N6 nouvelle version rapatriée", os.path.isfile(lien2) and not os.path.islink(lien2) and sha(lien2) == sha2)
    finally:
        B.fin()
    # refus DÉFINITIF : place insuffisante même après la marge -> intention retirée, notification
    B = Banc(base + "/n6-definitif")
    try:
        lien, cible, _ = B.episode(79, 7058, 4599, 8, 8, 4, 7)
        B.lancer("--ajouter", "episode:7058", "--appliquer", env={"RAPATRIER_MARGE_GO": "0"})
        B.lancer("--traiter", "--appliquer", env={"RAPATRIER_MARGE_GO": "1000000"})
        t = B.tickets("termines")
        ok("N6 place insuffisante : refus définitif, intention retirée, notification « Refusé »", t and t[-1]["etat"] == "refuse"
           and "episode:7058" not in B.registre() and any("Refusé" in c for tt, c, a in B.E.ntfy), (t and t[-1], B.registre()))
    finally:
        B.fin()


def sc_n7(base):
    print("\n== N7 vérification ratée (ffprobe différent) sur la même version : nouvel essai automatique, puis réussite ==")
    B = Banc(base + "/n7")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 4, 1)
        open(B.r + "/sonde-differente", "w").close()
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        att = B.tickets("attente")
        reg = B.registre().get("episode:7058") or {}
        ok("N7 échec passager : ticket « a_reessayer », .part retiré, lien intact, intention gardée", att and att[0]["etat"] == "a_reessayer"
           and not B.parts() and os.path.islink(lien) and reg.get("etat") == "demande" and reg.get("passager"), (att, reg))
        os.unlink(B.r + "/sonde-differente")
        echeance(B)
        B.lancer("--surveiller", "--appliquer")
        ok("N7 --surveiller relance la même version (cause passagère)", B.tickets("a-traiter"))
        s = B.lancer("--traiter", "--appliquer")
        ok("N7 relance réussie, copie identique", os.path.isfile(lien) and not os.path.islink(lien) and sha(lien) == sha_src
           and (B.registre().get("episode:7058") or {}).get("etat") == "sur_le_disque", s[-400:])
    finally:
        B.fin()


def sc_m2(base):
    print("\n== M2 défauts mineurs (relecture 3) : .part d'un ticket annulé, retour pendant une bascule, Radarr injoignable au retour, "
          "nouveau clic pendant l'attente passagère, renommage Radarr après la fiche Kodi ==")
    # 1) --retour d'une demande dont le ticket attend avec un .part gardé (copie mise en pause par une lecture, puis report)
    B = Banc(base + "/m2-part")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 20, 1)
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        p = B.lancer("--traiter", "--appliquer", "--debit", "4", env={"RAPATRIER_PAUSE_MAX_H": "0.0003"}, attendre=False)
        attendre(lambda: any((x.get("pct") or 0) > 15 for x in B.tickets("en-cours")), 60)
        B.E.lecture = True
        p.communicate(timeout=120)
        B.E.lecture = False
        parts = B.parts()
        ok("M2-1 préalable : ticket en attente avec un .part gardé", B.tickets("attente") and parts and os.path.getsize(parts[0]) > 0, (B.tickets("attente"), parts))
        # ticket forgé dans file/ qui désigne un « .part » hors de la file interne : jamais supprimé
        leurre = B.r + "/leurre/.x.rapatriement.part"
        os.makedirs(os.path.dirname(leurre))
        open(leurre, "w").write("x")
        s = B.lancer("--retour", "episode:7058", "--appliquer")
        t = B.tickets("termines")
        ok("M2-1 --retour : « demande annulée, copie partielle supprimée », plus aucun .part, registre vide, lien intact",
           B.rc == 0 and "demande annulée, copie partielle supprimée" in s and not B.parts() and not B.registre() and os.path.islink(lien)
           and os.readlink(lien) == cible, (s[-400:], B.parts()))
        ok("M2-1 ticket fermé « annule » avec la mention de la copie partielle", t and t[-1]["etat"] == "annule" and "copie partielle supprimée" in t[-1]["message"]
           and not B.tickets("attente"), t and t[-1])
        B.lancer("--surveiller", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        ok("M2-1 après --surveiller et --traiter : rien ne revient (pas de .part, pas de ticket, lien intact)", not B.parts() and not B.tickets("attente")
           and not B.tickets("a-traiter") and os.path.islink(lien) and os.path.isfile(leurre))
        # même chose par la page (ticket de retour) : le .part est retiré aussi ; un ticket forgé de file/ ne fait rien supprimer
        B.lancer("--ajouter", "episode:7058", "--appliquer")
        p = B.lancer("--traiter", "--appliquer", "--debit", "4", env={"RAPATRIER_PAUSE_MAX_H": "0.0003"}, attendre=False)
        attendre(lambda: any((x.get("pct") or 0) > 15 for x in B.tickets("en-cours")), 60)
        B.E.lecture = True
        p.communicate(timeout=120)
        B.E.lecture = False
        ok("M2-1 préalable (page) : .part gardé", B.parts() and B.tickets("attente"))
        json.dump({"cle": "episode:7058", "action": "garder", "plan": {"part": leurre}, "copie": {"part": leurre}},
                  open(B.r + "/donnees/file/20261219-120000-0001-episode-7058.json", "w"))
        json.dump({"cle": "episode:7058", "action": "retour", "origine": "8480"}, open(B.r + "/donnees/file/20261219-120001-0002-episode-7058.json", "w"))
        s = B.lancer("--traiter", "--appliquer")
        t = [x for x in B.tickets("termines") if x.get("action") == "retour"]
        ok("M2-1 retour par la page : ticket « termine », copie partielle supprimée, leurre hors file intact", t and t[-1]["etat"] == "termine"
           and "copie partielle supprimée" in t[-1]["message"] and not B.parts() and os.path.isfile(leurre) and os.path.islink(lien), (t and t[-1], s[-400:]))
    finally:
        B.fin()
    # 2) --retour pendant une bascule Trident en attente de Radarr : refus AVANT toute annulation, la reprise termine et ferme le ticket
    B = Banc(base + "/m2-bascule")
    try:
        lien, cible, sha_src = B.film_trident(12, 900, 6, 3, kodi_id=50)
        dest = B.pool + "/movies/%s/%s" % (DOSSIER_FT, os.path.basename(lien))
        B.E.panne_apres_put = True
        B.lancer("--ajouter", "film:12", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        ok("M2-2 préalable : bascule en attente de Radarr, ticket en attente", (B.registre().get("film:12") or {}).get("etat") == "bascule" and B.tickets("attente"))
        s = B.lancer("--retour", "film:12", "--appliquer")
        ok("M2-2 --retour refusé (code 1, « interrompu… repris »), ticket « garder » toujours en attente, aucun ticket « annule »",
           B.rc == 1 and "interrompu" in s and B.tickets("attente") and not [x for x in B.tickets("termines") if x["etat"] == "annule"]
           and os.path.isfile(dest) and "Traceback" not in s, s[-400:])
        B.E.panne = B.E.panne_apres_put = False
        B.lancer("--surveiller", "--appliquer")
        t = B.tickets("termines")
        ok("M2-2 Radarr revenu : la reprise termine, ticket fermé « termine » (jamais « Annulé »)", (B.registre().get("film:12") or {}).get("etat") == "sur_le_disque"
           and t and all(x["etat"] == "termine" for x in t) and not B.tickets("attente"), [(x["etat"], x["message"][:80]) for x in t])
    finally:
        B.fin()
    # 3) --retour d'un film du Trident avec Radarr injoignable : refus clair (code 1), ticket de la page en « a_reessayer », puis réussite
    B = Banc(base + "/m2-injoignable")
    try:
        lien, cible, sha_src = B.film_trident(12, 900, 6, 3, kodi_id=50)
        B.lancer("--ajouter", "film:12", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        dest = (B.registre().get("film:12") or {}).get("chemin")
        B.E.panne = True
        s = B.lancer("--retour", "film:12", "--appliquer")
        ok("M2-3 ligne de commande : « Radarr injoignable…, réessayer plus tard », code 1, pas de trace Python, rien modifié",
           B.rc == 1 and "Radarr injoignable" in s and "réessayer plus tard" in s and "Traceback" not in s
           and (B.registre().get("film:12") or {}).get("etat") == "sur_le_disque" and os.path.isfile(dest or ""), s[-400:])
        json.dump({"cle": "film:12", "action": "retour", "origine": "8480"}, open(B.r + "/donnees/file/20261219-120000-0003-film-12.json", "w"))
        s = B.lancer("--traiter", "--appliquer")
        att = B.tickets("attente")
        ok("M2-3 ticket de la page : « a_reessayer » (nouvel essai automatique), pas d'échec, copie gardée", att and att[0]["etat"] == "a_reessayer"
           and att[0].get("action") == "retour" and "Radarr injoignable" in att[0]["message"]
           and not [x for x in B.tickets("termines") if x.get("action") == "retour"]
           and os.path.isfile(dest), (att, s[-400:]))
        B.E.panne = False
        echeance(B)
        B.lancer("--surveiller", "--appliquer")
        B.lancer("--traiter", "--appliquer")
        t = [x for x in B.tickets("termines") if x.get("action") == "retour"]
        tri = [v for v in B.E.kodi_films.values() if "/trident/films/" in v["file"]]
        ok("M2-3 Radarr revenu : retour fait par le nouvel essai (lien, Radarr, fiche Kodi avec l'état vu), ticket « termine »",
           t and t[-1]["etat"] == "termine" and os.readlink(lien) == cible and B.E.films[12]["path"] == "/data/trident/films/" + DOSSIER_FT
           and tri and tri[0]["playcount"] == 2 and not B.registre(), (t and t[-1], B.registre()))
    finally:
        B.fin()
    # 4) nouveau clic « Garder » pendant l'attente d'un nouvel essai passager : relance immédiate, compteurs à zéro
    for voie in ("ajouter", "page"):
        B = Banc(base + "/m2-clic-" + voie)
        try:
            lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 4, 1)
            src = B.r + "/debrid/alldebrid/" + cible[len("/mnt/debrid/alldebrid/"):]
            B.lancer("--ajouter", "episode:7058", "--appliquer")
            os.rename(src, src + ".cache")
            B.lancer("--traiter", "--appliquer")
            os.rename(src + ".cache", src)
            ok("M2-4 [%s] préalable : attente d'un nouvel essai passager (1/6)" % voie, B.tickets("attente") and B.tickets("attente")[0]["etat"] == "a_reessayer"
               and ((B.registre().get("episode:7058") or {}).get("passager") or {}).get("essais") == 1)
            if voie == "ajouter":
                s = B.lancer("--ajouter", "episode:7058", "--appliquer")
                tk = B.tickets("a-traiter")
                ok("M2-4 [ajouter] « nouvel essai immédiat », ticket en file interne avec compteurs à zéro, registre sans passager, réveil posé",
                   "nouvel essai immédiat" in s and len(tk) == 1 and tk[0].get("passagers") == 0 and not B.tickets("attente")
                   and "passager" not in (B.registre().get("episode:7058") or {})
                   and any(f.endswith("-reveil.json") for f in os.listdir(B.r + "/donnees/file")), (s[-300:], tk))
                s = B.lancer("--traiter", "--appliquer")
            else:
                json.dump({"cle": "episode:7058", "action": "garder", "origine": "8480"}, open(B.r + "/donnees/file/20261219-120000-0004-episode-7058.json", "w"))
                s = B.lancer("--traiter", "--appliquer")
            ok("M2-4 [%s] rapatrié tout de suite, sans attendre l'échéance" % voie, os.path.isfile(lien) and not os.path.islink(lien) and sha(lien) == sha_src
               and (B.registre().get("episode:7058") or {}).get("etat") == "sur_le_disque" and not B.tickets("attente"), s[-400:])
        finally:
            B.fin()
    # 5) Radarr renomme la copie du pool APRÈS la bascule de la fiche Kodi (cas Trident), puis --retour
    for variante in ("box-libre", "lecture"):
        B = Banc(base + "/m2-renomme-" + variante)
        try:
            lien, cible, sha_src = B.film_trident(12, 900, 6, 3, kodi_id=50)
            B.lancer("--ajouter", "film:12", "--appliquer")
            B.lancer("--traiter", "--appliquer")
            reg = B.registre()["film:12"]
            ok("M2-5 [%s] préalable : fiche Kodi basculée sur le pool" % variante, (reg.get("kodi") or {}).get("etape") == "fait")
            nn = os.path.dirname(reg["chemin"]) + "/Film Test (2020) {tmdb-555} [Remux-2160p][DV].mkv"
            os.rename(reg["chemin"], nn)
            B.E.films[12]["movieFile"]["path"] = B.E.conteneur(nn)
            B.E.lecture = variante == "lecture"
            s = B.lancer("--surveiller", "--appliquer")
            reg = B.registre()["film:12"]
            k = reg.get("kodi") or {}
            if variante == "box-libre":
                kf = list(B.E.kodi_films.values())
                ok("M2-5 [box-libre] registre : kodi.nouveau = nouveau nom ; fiche Kodi rebasculée sur le nouveau nom avec l'état vu, une seule fiche",
                   k.get("nouveau") == nn and k.get("etape") == "fait" and reg.get("chemin") == nn and len(kf) == 1
                   and kf[0]["file"].endswith("[Remux-2160p][DV].mkv") and kf[0]["playcount"] == 2, (k, kf, s[-400:]))
            else:
                ok("M2-5 [lecture] registre : kodi.nouveau = nouveau nom, rebascule reportée (aucune écriture Kodi pendant la lecture)",
                   k.get("nouveau") == nn and k.get("etape") == "a_faire" and not [a for a in B.E.kodi_appels if a[2] and a[0] in
                   ("VideoLibrary.Scan", "VideoLibrary.SetMovieDetails", "VideoLibrary.RemoveMovie")], (k, s[-400:]))
                B.E.lecture = False
            s = B.lancer("--retour", "film:12", "--appliquer")
            kf = list(B.E.kodi_films.values())
            ok("M2-5 [%s] --retour : une seule fiche Kodi, sur le Trident, avec l'état vu (playcount 2, reprise)" % variante, B.rc == 0 and len(kf) == 1
               and "/trident/films/" in kf[0]["file"] and kf[0]["playcount"] == 2 and kf[0]["resume"]["position"] == 1234.0
               and os.readlink(lien) == cible and not B.registre(), ([(v["file"][-50:], v["playcount"]) for v in kf], s[-400:]))
        finally:
            B.fin()


def proprietes_unite_service():
    """StartLimitIntervalSec / StartLimitBurst lus dans la VRAIE unité scripts/media-rapatriement.service (ce que l'on prouve)."""
    props, section = [], None
    for l in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "media-rapatriement.service"), encoding="utf-8"):
        l = l.strip()
        if l.startswith("["):
            section = l
        elif section == "[Unit]" and l.startswith(("StartLimitIntervalSec=", "StartLimitBurst=")):
            props.append(l)
    return props


def sc_p2(base):
    print("\n== P2 rafale de 20 demandes + tickets piégés : --traiter en un passage ; unité .path RÉELLE avec la limite de l'unité livrée ==")
    # a) un seul --traiter traite toute la file ; toute exception de validation écarte la demande concernée
    B = Banc(base + "/p2-file")
    try:
        lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 4, 1)
        f, app = B.r + "/donnees/file", B.r + "/app-rapatriement/demandes"
        os.makedirs(f, exist_ok=True)
        os.makedirs(app)
        for i in range(20):
            json.dump({"cle": "episode:%d" % (9000 + i), "action": "garder", "origine": "8480"}, open(f + "/20261219-120000-%04d-e.json" % i, "w"))
        json.dump({"cle": "episode:7058", "origine": "8480"}, open(f + "/20261219-120001-0000-e.json", "w"))
        open(f + "/20261219-120002-0000-tronque.json", "w").write('{"cle": "epi')
        json.dump({"type": "movie", "tmdb": 555}, open(app + "/incomplet.json", "w"))
        json.dump({"type": "tv", "tvdb": 73762, "saison": 8}, open(app + "/attribut.json", "w"))
        B.E.piege_incomplet = B.E.piege_series = True
        s = B.lancer("--traiter", "--appliquer")
        t = B.tickets("termines")
        ok("P2 un seul --traiter : 21 tickets traités en un passage (20 refus + 1 rapatriement), code 0, pas de trace Python",
           "21 ticket(s) traité(s)" in s and B.rc == 0 and "Traceback" not in s and len(t) == 21 and os.path.isfile(lien) and not os.path.islink(lien), s[-500:])
        rej = os.listdir(B.r + "/donnees/rejets")
        ok("P2 IncompleteRead et AttributeError : demandes écartées dans rejets/ (pas de plantage, rien laissé dans les dossiers surveillés)",
           not os.listdir(f) and not os.listdir(app) and any("incomplet" in x for x in rej) and any("attribut" in x for x in rej)
           and "IncompleteRead" in open(B.r + "/donnees/journal.log").read() and "AttributeError" in open(B.r + "/donnees/journal.log").read(), rej)
        ok("P2 rejet notifié", any("écartée" in tt for tt, c, a in B.E.ntfy))
    finally:
        B.fin()
    # b) unité .path réelle (systemd-run), réglages de démarrage pris dans l'unité livrée ; contre-épreuve avec la limite par défaut
    if not shutil.which("systemd-run"):
        ok("systemd-run disponible", False)
        return
    props = proprietes_unite_service()
    def _val(k):
        for x in props:
            if x.startswith(k + "="):
                try:
                    return int(x.split("=", 1)[1])
                except ValueError:
                    return None
        return None
    iv, br = _val("StartLimitIntervalSec"), _val("StartLimitBurst")
    ok("P2 l'unité livrée laisse passer une rafale (limite absente, ou au moins 30 démarrages) et borne une boucle de plantage",
       iv == 0 or (br is not None and br >= 30 and iv is not None and 0 < iv <= 600), props)
    def show(u, prop):
        return subprocess.run(["systemctl", "show", "-p", prop, "--value", u], capture_output=True, text=True).stdout.strip()
    for variante, proprietes in (("livree", props), ("contre-epreuve", [])):
        B = Banc(base + "/p2-unite-" + variante)
        nom = "banc-rapatriement-p2-%s-%d" % (variante, os.getpid())
        f, app = B.r + "/donnees/file", B.r + "/app-rapatriement/demandes"
        os.makedirs(f, exist_ok=True)
        os.makedirs(app)
        try:
            lien, cible, sha_src = B.episode(79, 7058, 4599, 8, 8, 4, 31)
            env = ["--setenv=%s=%s" % (k, v) for k, v in B.env.items() if k.startswith(("RAPATRIER_", "BANC_", "MEDIA_DECISIONS_DITES"))]   # environnement-20261225 : l'unité transitoire écrit aussi ses décisions dans le dossier d'essai
            r = subprocess.run(["systemd-run", "--unit=" + nom, "--path-property=DirectoryNotEmpty=" + f, "--path-property=DirectoryNotEmpty=" + app,
                                "--property=TimeoutStartSec=300", "--property=TimeoutStopSec=20"] + ["--property=" + p for p in proprietes] + env
                               + [sys.executable, "-I", os.path.abspath(SCRIPT), "--traiter", "--appliquer", "--attendre"], capture_output=True, text=True)
            ok("P2 [%s] unité path transitoire créée" % variante, r.returncode == 0 and show(nom + ".path", "ActiveState") == "active", r.stderr[-300:])
            B.E.piege_incomplet = B.E.piege_series = True
            for i in range(20):                           # 20 clics « Garder sur le disque » en 5 s, chacun refusé vite, + pièges
                json.dump({"cle": "episode:%d" % (9100 + i), "action": "garder", "origine": "8480"}, open(f + "/.t", "w"))
                os.rename(f + "/.t", f + "/20261219-130000-%04d-e.json" % i)
                if i == 5:
                    open(f + "/20261219-130001-0000-tronque.json", "w").write('{"cle"')
                if i == 10:
                    json.dump({"type": "movie", "tmdb": 555}, open(app + "/.d", "w"))
                    os.rename(app + "/.d", app + "/incomplet.json")
                if i == 15:
                    json.dump({"type": "tv", "tvdb": 73762}, open(app + "/.d", "w"))
                    os.rename(app + "/.d", app + "/attribut.json")
                time.sleep(0.25)
            attendre(lambda: show(nom + ".service", "ActiveState") in ("inactive", "failed") and not os.listdir(f), 60 if variante == "livree" else 20, 0.2)
            time.sleep(3)
            etat = (show(nom + ".path", "ActiveState"), show(nom + ".path", "Result"), show(nom + ".service", "Result"))
            lancements = subprocess.run(["journalctl", "--no-pager", "-o", "cat", "-u", nom + ".service"], capture_output=True, text=True).stdout.count("ticket(s) traité(s)")
            if variante == "livree":
                ok("P2 [livrée] après la rafale : path active/success, service sans start-limit-hit", etat == ("active", "success", "success"), (etat, lancements))
                ok("P2 [livrée] la rafale a bien relancé le service plus de 5 fois (la limite par défaut aurait sauté)", lancements > 5, lancements)
                ok("P2 [livrée] file/ et demandes/ vides, 20 refus rangés, pièges dans rejets/", not os.listdir(f) and not os.listdir(app)
                   and len([t for t in B.tickets("termines") if t["etat"] == "refuse"]) == 20 and len(os.listdir(B.r + "/donnees/rejets")) == 3,
                   (os.listdir(f), os.listdir(app), len(B.tickets("termines")), os.listdir(B.r + "/donnees/rejets")))
                B.E.piege_incomplet = B.E.piege_series = False
                B.lancer("--ajouter", "episode:7058", "--appliquer")
                attendre(lambda: os.path.isfile(lien) and not os.path.islink(lien), 60, 0.2)
                ok("P2 [livrée] demande suivante traitée par l'unité", os.path.isfile(lien) and not os.path.islink(lien) and sha(lien) == sha_src)
            else:
                ok("P2 [contre-épreuve, limite systemd par défaut] la même rafale fait échouer l'unité path (start-limit-hit)",
                   etat[0] == "failed" or "start-limit" in etat[1] or "start-limit" in etat[2], (etat, lancements))
        finally:
            subprocess.run(["systemctl", "stop", nom + ".path", nom + ".service"], capture_output=True)
            subprocess.run(["systemctl", "reset-failed", nom + ".path", nom + ".service"], capture_output=True)
            reste = subprocess.run(["systemctl", "list-units", "--all", "--no-legend", nom + "*"], capture_output=True, text=True).stdout.strip()
            ok("P2 [%s] unités transitoires retirées" % variante, not reste, reste)
            B.fin()


SCENARIOS = {"trident-refus": sc_trident_refus, "pool": sc_pool_episode, "coupure": sc_coupure, "place": sc_place, "lecture": sc_lecture, "source": sc_source_change,
             "ffprobe": sc_ffprobe, "occupe": sc_disque_occupe, "trident": sc_trident, "serie-trident": sc_series_trident, "serie-trident-liee": sc_serie_trident_liee,
             "serie": sc_serie_et_app, "branches": sc_deux_branches,
             "coupures-pool": sc_coupures_pool, "a1": sc_a1, "coupures-trident": sc_coupures_trident, "a2-a3-a4": sc_a2_a3_a4,
             "orphelin-bascule": sc_orphelin_bascule, "coupures-retour": sc_coupures_retour, "a5-a6": sc_a5_a6, "a7": sc_a7, "a8": sc_a8,
             "a9": sc_a9, "a10-a11": sc_a10_a11, "a12": sc_a12, "a13": sc_a13, "mineurs": sc_mineurs, "kodi-echec": sc_kodi_echec,
             "integrite": sc_integrite_course, "unite-path": sc_unite_path,
             "n1": sc_n1, "n3": sc_n3, "n4": sc_n4, "n5": sc_n5, "n6": sc_n6, "n7": sc_n7, "p2": sc_p2, "m2": sc_m2}


def main(a):
    if not a:
        print(__doc__)
        return 2
    base = os.path.abspath(a[0])
    if os.path.exists(base) and os.listdir(base):
        print("le dossier de travail doit être vide ou absent")
        return 2
    os.makedirs(base, exist_ok=True)
    for n in (a[1:] or list(SCENARIOS)):
        try:
            SCENARIOS[n](base)
        except Exception as e:
            import traceback
            traceback.print_exc()
            ok("scénario %s sans exception" % n, False, "%s %s" % (type(e).__name__, e))
    n_ok = sum(1 for _, c, _ in RESULTATS if c)
    print("\nBILAN : %d/%d contrôles réussis" % (n_ok, len(RESULTATS)))
    for nom, c, d in RESULTATS:
        if not c:
            print("  ÉCHEC : %s %s" % (nom, str(d)[:400]))
    return 0 if n_ok == len(RESULTATS) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
