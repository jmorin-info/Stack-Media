# -*- coding: utf-8 -*-
"""porte : point d'entrée STABLE de la page « Mes demandes » (8480 HTTP, 8484 HTTPS) — chantier pwa-flux-20261223.

Pourquoi : jusqu'au 22/12/2026, le fichier vidéo lu par VLC / Infuse, la version mobile téléchargée et le flux « Regarder ici » passaient par le
MÊME processus que la page (media-demandes). Chaque redémarrage de la page (mise à jour, 73 fois le 22/12) coupait toutes les lectures en cours.

Ce que fait ce service (conteneur media-porte, rien d'autre) :
  1. il tient les ports publiés 8480 / 8484 (mêmes adresses, même nom Tailscale : `tailscale serve` pointe toujours sur 127.0.0.1:8480) ;
  2. il relaie chaque requête vers media-demandes (http://demandes:8080) SANS rien décider : hôte autorisé, accès sans mot de passe depuis la
     maison, profil Enfants, jetons, liste blanche des chemins restent vérifiés par media-demandes, comme avant ;
     l'adresse réelle du client est transmise dans `X-Porte-Client`, SIGNÉE (HMAC, clé PORTE_SECRET dérivée de DEMANDES_SECRET) : media-demandes
     ne la croit que si la signature est bonne ; tout en-tête `X-Porte-*` venant du client est retiré ;
  3. pour les fichiers (`/w/mobile/f/…` original, `/w/mobile/m/…` version mobile), media-demandes fait tous ses contrôles puis répond
     « sers ce fichier » (chemin, nom, type, SIGNÉS, valables 2 min) au lieu d'envoyer les octets : c'est la porte qui envoie le fichier
     (Range, HEAD, mêmes en-têtes), après avoir re-vérifié la liste blanche (racines, extension, lien résolu, fichier ordinaire, lecture seule) ;
  4. si media-demandes redémarre, la porte ATTEND qu'elle revienne (jusqu'à PORTE_ATTENTE_S, 45 s) au lieu de renvoyer une erreur :
     une lecture en cours continue (les octets viennent d'ici), une reprise VLC (nouvelle requête Range) ou un segment « Regarder ici »
     demandé pendant le redémarrage est servi quelques secondes plus tard.
Aucune écriture (système de fichiers en lecture seule), aucun état partagé, aucun secret affiché. Les URL et les jetons ne sont jamais journalisés.
Retour arrière : plan/GUIDE-EXPLOITATION.md, § « Lectures qui survivent au redémarrage de la page »."""
import hashlib, hmac, http.client, ipaddress, json, os, re, signal, socket, ssl, sys, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

E = os.environ
CLE = E.get("PORTE_SECRET", "").encode()
AMONT = urllib.parse.urlsplit(E.get("PORTE_AMONT", "http://demandes:8080"))
PORT_HTTP = int(E.get("PORTE_PORT", "8080"))
PORT_TLS = int(E.get("PORTE_PORT_TLS", "8443"))
CRT = E.get("TLS_CRT", "/tls/demandes.crt")
KEY = E.get("TLS_KEY", "/tls/demandes.key")
ATTENTE_S = float(E.get("PORTE_ATTENTE_S", "45"))          # media-demandes qui redémarre : 2 à 12 s mesurés
DELAI_AMONT_S = float(E.get("PORTE_DELAI_AMONT_S", "330"))  # réponse de la page (assistant, contrôle avant VLC : 8 s ; relais HLS : 60 s)
PAUSE_S = 600                                               # VLC en pause garde sa connexion (même valeur que media-demandes depuis pwa-vlc-20261222)
RACINES = tuple(x for x in E.get("PORTE_RACINES", "/data/library/,/mnt/debrid/alldebrid/,/mnt/trident/films/,/mnt/trident/series/,/mobile/").split(",") if x)
EXTENSIONS = {".mkv", ".mp4", ".m4v", ".mov", ".avi", ".ts", ".webm", ".wmv", ".m2ts"}
MAX_CORPS = 16 * 1024 * 1024
SAUT = {"connection", "keep-alive", "proxy-connection", "proxy-authenticate", "proxy-authorization", "te", "trailer", "transfer-encoding", "upgrade"}
LOCAUX = [ipaddress.ip_network(x.strip()) for x in E.get("PORTE_RESEAUX_LOCAUX", "10.0.0.0/24,127.0.0.0/8,172.31.90.1/32").split(",") if x.strip()]
OCTETS = re.compile(r"/w/mobile/(?:f|m)/[^/]{1,320}/[^/]{1,320}")
_SEM = threading.BoundedSemaphore(int(E.get("PORTE_LECTURES_MAX", "24")))   # 16 dans media-demandes ; ici aussi les « Regarder ici » ne passent pas
_LOCK = threading.Lock()
TRANSFERTS = {}          # n -> {debut, octets, total, plage} (aucun chemin, aucun jeton)
ETAT = {"n": 0, "attentes": 0, "attente_max_s": 0.0, "servis": 0, "coupes": 0, "demarre": time.time(), "arret": False}


def log(m):
    print(time.strftime("%Y-%m-%d %H:%M:%S ") + m, flush=True)


def signer(*morceaux):
    return hmac.new(CLE, "|".join(str(x) for x in morceaux).encode(), hashlib.sha256).hexdigest()[:32]


def en_tete_client(ip, tls):
    t = int(time.time())
    return "%s;%d;%d;%s" % (ip, 1 if tls else 0, t, signer("client", ip, 1 if tls else 0, t))


def fichier_signe(h):
    """En-têtes « sers ce fichier » de media-demandes -> (chemin, nom, type, pièce jointe) ou None. Signature et fraîcheur (2 min) vérifiées."""
    try:
        ch = urllib.parse.unquote(h["X-Porte-Fichier"])
        nom = urllib.parse.unquote(h.get("X-Porte-Nom") or "video")
        typ = h.get("X-Porte-Type") or "application/octet-stream"
        att = h.get("X-Porte-Attache") == "1"
        t = int(h.get("X-Porte-T") or 0)
        sig = h.get("X-Porte-Sig") or ""
    except (KeyError, ValueError, TypeError):
        return None
    if not CLE or abs(time.time() - t) > 120 or not hmac.compare_digest(sig.encode(), signer("fichier", ch, nom, typ, 1 if att else 0, t).encode()):
        return None
    return ch, nom, typ, att


def chemin_sur(p):
    """Re-contrôle local (défense en profondeur) : racines autorisées, extension vidéo, lien résolu dans les racines, fichier ordinaire."""
    if not isinstance(p, str) or not p or "\x00" in p or len(p) > 1000 or ".." in p.split("/") or os.path.normpath(p) != p or not p.startswith(RACINES):
        return None
    if os.path.splitext(p)[1].lower() not in EXTENSIONS:
        return None
    r = os.path.realpath(p)
    if not r.startswith(RACINES) or os.path.splitext(r)[1].lower() not in EXTENSIONS or not os.path.isfile(r):
        return None
    return r


def local(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(a in n for n in LOCAUX)


class Amont(Exception):
    pass


class H(BaseHTTPRequestHandler):
    server_version = "media-porte"
    protocol_version = "HTTP/1.1"
    timeout = 30

    def log_message(self, *a):
        pass        # la page journalise déjà chaque requête ; ici : transferts de fichiers, attentes et erreurs seulement

    def tls(self):
        return isinstance(self.connection, ssl.SSLSocket)

    # ------------------------------------------------------------ réponses simples
    def simple(self, code, corps, type_="application/json; charset=utf-8"):
        b = corps if isinstance(corps, bytes) else json.dumps(corps, ensure_ascii=False).encode()
        try:
            self.send_response(code)
            self.send_header("Content-Type", type_)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(b)
        except OSError:
            pass
        self.close_connection = True

    def indisponible(self):
        page = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Mes demandes</title>"
                "<p style='font:16px system-ui;padding:24px'>La page redémarre (mise à jour). Réessaie dans quelques secondes.</p>")
        if (self.headers.get("Accept") or "").startswith("text/html"):
            return self.simple(503, page.encode(), "text/html; charset=utf-8")
        return self.simple(503, {"ok": False, "message": "La page redémarre : réessaie dans quelques secondes."})

    # ------------------------------------------------------------ routes propres à la porte
    def interne(self):
        p = self.path.split("?")[0]
        if p == "/__porte/sante":
            self.simple(200, {"ok": True})
            return True
        if p == "/__porte/etat":
            if not local(self.client_address[0]):
                self.simple(404, {"erreur": "inconnu"})
                return True
            with _LOCK:
                tr = [{"depuis_s": int(time.time() - v["debut"]), "envoye_mo": round(v["octets"] / 1e6, 1), "plage_mo": round(v["total"] / 1e6, 1)}
                      for v in TRANSFERTS.values()]
                e = dict(ETAT)
            self.simple(200, {"ok": True, "transferts": tr, "en_cours": len(tr), "servis": e["servis"], "coupes": e["coupes"],
                              "attentes_page": e["attentes"], "attente_max_s": round(e["attente_max_s"], 1), "depuis_s": int(time.time() - e["demarre"])})
            return True
        return False

    def do_GET(self):
        if not self.interne():
            self.relayer()

    def do_HEAD(self):
        self.relayer()

    def do_POST(self):
        self.relayer()

    def do_PUT(self):
        self.relayer()

    def do_DELETE(self):
        self.relayer()

    def do_OPTIONS(self):
        self.relayer()

    # ------------------------------------------------------------ relais vers media-demandes
    def lire_corps(self):
        if self.headers.get("Transfer-Encoding"):
            raise ValueError("chunked")
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0 or n > MAX_CORPS:
            raise ValueError("longueur")
        return self.rfile.read(n) if n else None

    def entetes_amont(self, octets):
        h = []
        for k, v in self.headers.items():
            kl = k.lower()
            if kl in SAUT or kl.startswith("x-porte-"):
                continue
            h.append((k, v))
        h.append(("X-Porte-Client", en_tete_client(self.client_address[0], self.tls())))
        if octets:
            h.append(("X-Porte-Octets", "1"))
        h.append(("Connection", "close"))
        return h

    def appeler(self, corps, octets):
        """Envoie la requête à media-demandes ; attend si elle redémarre (connexion refusée, nom inconnu, coupure avant toute réponse)."""
        debut = time.time()
        idempotent = self.command in ("GET", "HEAD", "OPTIONS")
        entetes = self.entetes_amont(octets)
        attendu = False
        while True:
            c = http.client.HTTPConnection(AMONT.hostname, AMONT.port or 80, timeout=DELAI_AMONT_S)
            envoye = False
            try:
                c.connect()
                c.sock.settimeout(DELAI_AMONT_S)
                c.putrequest(self.command, self.path, skip_host=True, skip_accept_encoding=True)
                for k, v in entetes:
                    c.putheader(k, v)
                if corps is not None and not any(k.lower() == "content-length" for k, _ in entetes):
                    c.putheader("Content-Length", str(len(corps)))
                c.endheaders(corps)
                envoye = True
                r = c.getresponse()
                if attendu:
                    d = time.time() - debut
                    with _LOCK:
                        ETAT["attentes"] += 1
                        ETAT["attente_max_s"] = max(ETAT["attente_max_s"], d)
                    log("page de retour après %.1f s d'attente (%s %s)" % (d, self.command, self.path.split("/")[1][:12] if "/" in self.path else ""))
                return c, r
            except (ConnectionRefusedError, socket.gaierror, ConnectionResetError, BrokenPipeError, http.client.RemoteDisconnected,
                    http.client.BadStatusLine, socket.timeout, OSError) as e:
                c.close()
                lent = isinstance(e, socket.timeout) and envoye
                if lent or (envoye and not idempotent and not isinstance(e, (ConnectionRefusedError, socket.gaierror))):
                    raise Amont(type(e).__name__)      # requête peut-être traitée (POST) ou page muette : pas de second envoi
                if time.time() - debut > ATTENTE_S or ETAT["arret"]:
                    raise Amont("page absente depuis %d s" % ATTENTE_S)
                attendu = True
                time.sleep(0.3)

    def relayer(self):
        if self.path.startswith("/__porte/"):
            return self.simple(404, {"erreur": "inconnu"})
        try:
            corps = self.lire_corps()
        except ValueError:
            return self.simple(400, {"ok": False, "message": "corps refusé"})
        chemin = self.path.split("?")[0]
        octets = self.command in ("GET", "HEAD") and bool(OCTETS.fullmatch(chemin))
        try:
            c, r = self.appeler(corps, octets)
        except Amont as e:
            log("page injoignable (%s) : %s" % (e, self.command))
            return self.indisponible()
        try:
            if octets and r.status == 200 and r.getheader("X-Porte-Fichier"):
                f = fichier_signe(r.headers)
                r.read()
                c.close()
                if not f:
                    log("réponse « fichier » refusée (signature ou date)")
                    return self.simple(502, {"ok": False, "message": "service indisponible pour l'instant"})
                return self.servir(*f)
            self.recopier(r)
        finally:
            c.close()

    def recopier(self, r):
        try:
            self.send_response_only(r.status, r.reason)
            for k, v in r.getheaders():
                kl = k.lower()
                if kl in SAUT or kl.startswith("x-porte-"):
                    continue
                self.send_header(k, v)
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command == "HEAD" or r.status in (204, 304):
                return
            while True:
                b = r.read1(65536) if hasattr(r, "read1") else r.read(65536)
                if not b:
                    break
                self.wfile.write(b)
        except (OSError, http.client.HTTPException):
            pass        # client parti, ou page coupée au milieu d'une réponse (rare : réponses courtes)
        self.close_connection = True

    # ------------------------------------------------------------ fichiers (après accord signé de media-demandes)
    def servir(self, chemin, nom, typ, attache):
        reel = chemin_sur(chemin)
        if not reel:
            log("fichier refusé par le contrôle local")
            return self.simple(403, {"ok": False, "message": "fichier introuvable"})
        if not _SEM.acquire(timeout=10):
            return self.simple(503, {"erreur": "trop de lectures simultanées"})
        n = None
        envoye = 0
        try:
            try:
                self.connection.settimeout(PAUSE_S)
            except OSError:
                pass
            taille = os.path.getsize(reel)
            debut, fin, code = 0, taille - 1, 200
            rg = self.headers.get("Range")
            if rg:
                m = re.fullmatch(r"bytes=(\d*)-(\d*)", rg.strip())
                if not m or (not m.group(1) and not m.group(2)):
                    return self.simple(416, {"erreur": "plage invalide"})
                if m.group(1):
                    debut = int(m.group(1))
                    fin = int(m.group(2)) if m.group(2) else taille - 1
                else:
                    debut = max(0, taille - int(m.group(2)))
                fin = min(fin, taille - 1)
                if debut > fin or debut >= taille:
                    self.send_response(416)
                    self.send_header("Content-Range", "bytes */%d" % taille)
                    self.send_header("Content-Length", "0")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    return
                code = 206
            asc = re.sub(r'[^A-Za-z0-9._ ()\-]', "_", nom.encode("ascii", "ignore").decode() or "video").replace('"', "")
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(fin - debut + 1))
            if code == 206:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (debut, fin, taille))
            self.send_header("Content-Disposition", "%s; filename=\"%s\"; filename*=UTF-8''%s" % ("attachment" if attache else "inline", asc, urllib.parse.quote(nom, safe="")))
            self.send_header("Cache-Control", "private, no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command == "HEAD":
                return
            with _LOCK:
                ETAT["n"] += 1
                n = ETAT["n"]
                TRANSFERTS[n] = {"debut": time.time(), "octets": 0, "total": fin - debut + 1}
            with open(reel, "rb") as fh:
                fh.seek(debut)
                reste = fin - debut + 1
                while reste > 0:
                    b = fh.read(min(262144, reste))
                    if not b:
                        break
                    self.wfile.write(b)
                    reste -= len(b)
                    envoye += len(b)
                    TRANSFERTS[n]["octets"] = envoye
            with _LOCK:
                ETAT["servis"] += 1
        except (BrokenPipeError, ConnectionResetError, TimeoutError, socket.timeout, ssl.SSLError, OSError):
            with _LOCK:
                ETAT["coupes"] += 1        # le lecteur a fermé (saut, pause longue, fin d'écoute) : normal pour VLC
        finally:
            if n is not None:
                with _LOCK:
                    t = TRANSFERTS.pop(n, None)
                if t and envoye >= 50 * 1024 * 1024:
                    log("fichier : %d Mo envoyés en %d s" % (envoye // 1000000, time.time() - t["debut"]))
            _SEM.release()
            self.close_connection = True


class Serveur(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64
    contexte = None

    def get_request(self):
        s, a = super().get_request()
        s.settimeout(30)
        if self.contexte is not None:      # poignée de main TLS dans le fil de la requête : un client lent ne bloque pas les autres
            return self.contexte.wrap_socket(s, server_side=True, do_handshake_on_connect=False), a
        return s, a

    def handle_error(self, request, client_address):
        pass


def demarrer_tls():
    if not (os.path.exists(CRT) and os.path.exists(KEY)):
        log("HTTPS : certificat absent, port %d non ouvert" % PORT_TLS)
        return None
    try:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(CRT, KEY)
        s = Serveur(("0.0.0.0", PORT_TLS), H)
        s.contexte = ctx
    except (OSError, ssl.SSLError) as e:
        log("HTTPS : démarrage impossible (%s)" % type(e).__name__)
        return None
    threading.Thread(target=s.serve_forever, daemon=True, name="https").start()
    return s


def main():
    if not CLE:
        log("PORTE_SECRET absent : les réponses « fichier » seront refusées et la page ne reconnaîtra pas l'adresse des clients")
    serveurs = [Serveur(("0.0.0.0", PORT_HTTP), H)]
    t = demarrer_tls()
    if t:
        serveurs.append(t)

    def arreter(*_):
        # arrêt propre : plus de nouvelles connexions ; les transferts en cours ont jusqu'à PORTE_ARRET_S pour finir (compose : stop_grace_period)
        ETAT["arret"] = True
        for s in serveurs:
            try:
                s.socket.close()
            except OSError:
                pass
        fin = time.time() + float(E.get("PORTE_ARRET_S", "20"))
        while time.time() < fin and TRANSFERTS:
            time.sleep(0.5)
        log("arrêt (%d transfert(s) encore en cours)" % len(TRANSFERTS))
        os._exit(0)
    signal.signal(signal.SIGTERM, arreter)
    signal.signal(signal.SIGINT, arreter)
    log("media-porte prête (HTTP %d%s) -> %s://%s:%s" % (PORT_HTTP, ", HTTPS %d" % PORT_TLS if t else "", AMONT.scheme, AMONT.hostname, AMONT.port or 80))
    try:
        serveurs[0].serve_forever()
    except OSError:
        while True:
            time.sleep(3600)


if __name__ == "__main__":
    main()
