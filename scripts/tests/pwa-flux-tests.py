#!/usr/bin/env python3
"""Lectures qui survivent au redémarrage de la page, et arrêt ciblé de « Regarder ici » (pwa-flux-20261223) : essais HORS LIGNE.

Aucun service réel : la VRAIE porte (config/porte/app/porte.py, lancée en sous-processus sur 127.0.0.1) devant une FAUSSE page qui utilise le VRAI
code de config/demandes/app (bloc pwa-flux-20261223 de serveur.py, mobile.confier_porte, mobile.servir, mobile.arreter_hls), un faux
media-mobile-flux, et le vrai gestionnaire HTTP de scripts/mobile/mobile_flux.py sur un faux flux (processus « sleep »). Fichiers temporaires.
Couvre :
  - adresse du client transmise signée ; en-tête forgé par le client retiré ; signature fausse ou périmée ignorée par la page ;
  - fichier servi par la porte : Range (début, fin, suffixe), HEAD, sans Range, 416, en-têtes ; réponse « fichier » forgée (502) ;
    chemin hors des racines ou extension interdite (403) ;
  - TRANSFERT QUI SURVIT à l'arrêt puis au redémarrage de la page (empreinte SHA-256 identique) ;
  - requête pendant que la page redémarre : attendue puis servie ; page absente trop longtemps : 503 expliqué ;
  - reprise après coupure du lecteur (Wi-Fi -> 4G) : même lien, Range de reprise, 206 et octets justes ;
  - POST relayé avec son corps ; /__porte/etat (transferts en cours) ; HTTPS de la porte (certificat d'essai) ;
  - « Regarder ici » : arrêt sans identifiant ignoré, arrêt d'un flux remplacé ignoré, arrêt du bon flux transmis avec son identifiant ;
    mobile_flux : /arreter avec un autre identifiant ne coupe pas le flux en cours ; EXT-X-START ajouté aux listes ;
  - page : mobile.js envoie l'identifiant du flux ; cache du service worker incrémenté.
usage : python3 -I pwa-flux-tests.py      code de retour : 0 tout vert, 1 au moins un échec."""
import hashlib, hmac, http.client, ipaddress, json, os, shutil, signal, socket, ssl, subprocess, sys, tempfile, threading, time, types, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.abspath(os.path.join(ICI, "..", ".."))
APP = os.path.join(PILE, "config", "demandes", "app")
PORTE = os.path.join(PILE, "config", "porte", "app", "porte.py")
FLUXPY = os.path.join(PILE, "scripts", "mobile")
D = tempfile.mkdtemp(prefix="pwa-flux-")
SECRET = "s" * 40
os.environ.update({"MOBILE_DATA": D + "/mobile", "VLC_FLUX_FICHIER": D + "/flux-liens.json", "VLC_RAPATRIEMENT_ETAT": D + "/rapat.json",
                   "DEMANDES_SECRET": SECRET, "MOBILE_TOKEN": "t" * 40})
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond)
    KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:300] if detail and not cond else ""), flush=True)


def port_libre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


# ------------------------------------------------------------------ vrai code de la page : bloc pwa-flux-20261223 de serveur.py
src = open(os.path.join(APP, "serveur.py"), encoding="utf-8").read()
bloc = src[src.index("# pwa-flux-20261223:debut"):src.index("# pwa-flux-20261223:fin")]
JOURNAL = []
srv = types.ModuleType("serveur")
srv.__dict__.update({"hmac": hmac, "hashlib": hashlib, "ipaddress": ipaddress, "time": time, "threading": threading,
                     "SECRET": SECRET.encode(), "log": lambda m: JOURNAL.append(m)})
exec(bloc, srv.__dict__)
sys.modules["serveur"] = srv
CLE_PORTE = srv.PORTE_CLE.decode()
opt = types.ModuleType("options")
opt._FLUX, opt.TTL_FLUX, opt._LOCK = {}, 2400, threading.Lock()
sys.modules["options"] = opt
sys.path.insert(0, APP)
import mobile   # noqa: E402
mobile.CTX.update({"log": lambda m: JOURNAL.append(m), "Erreur": RuntimeError})

# ------------------------------------------------------------------ fichiers d'essai
RAC = D + "/racine/"
os.makedirs(RAC + "films")
GROS = RAC + "films/Gros film (2024).mkv"
with open(GROS, "wb") as f:
    bloc_ = os.urandom(1 << 20)
    for i in range(96):           # 96 Mo
        f.write(bloc_[i:] + bloc_[:i])
PETIT = RAC + "films/Petit.mp4"
with open(PETIT, "wb") as f:
    f.write(os.urandom(300000))
os.makedirs(D + "/dehors")
DEHORS = D + "/dehors/x.mkv"
open(DEHORS, "wb").write(b"x" * 1000)
INTERDIT = RAC + "films/notes.txt"
open(INTERDIT, "w").write("x")


def sha(p, debut=0, n=None):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        f.seek(debut)
        h.update(f.read() if n is None else f.read(n))
    return h.hexdigest()


# ------------------------------------------------------------------ fausse page (vrai code pwa-flux)
class Page(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def parse_request(self):
        ok = super().parse_request()
        if ok:
            srv.porte_client(self)
        return ok

    def envoyer(self, code, corps):
        b = json.dumps(corps).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Set-Cookie", "a=1")
        self.send_header("Set-Cookie", "b=2")
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(b)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/w/ip":
            return self.envoyer(200, {"ip": self.client_address[0], "porte": getattr(self, "_porte", False),
                                      "entete": self.headers.get("X-Porte-Client"), "hote": self.headers.get("Host")})
        if p.startswith("/w/mobile/f/"):
            nom = urllib.parse.unquote(p.rsplit("/", 1)[1])
            cible = {"gros.mkv": GROS, "petit.mp4": PETIT, "dehors.mkv": DEHORS, "notes.mkv": INTERDIT}.get(nom)
            if not cible:
                return self.envoyer(403, {"ok": False, "message": "lien invalide ou expiré"})
            return mobile.servir(self, cible, "Gros film (2024) é.mkv", "dl=1" in self.path, "video/x-matroska")
        if p.startswith("/w/mobile/m/forge/"):
            self.send_response(200)
            for k, v in (("X-Porte-Fichier", urllib.parse.quote(GROS)), ("X-Porte-Nom", "x"), ("X-Porte-Type", "video/mp4"), ("X-Porte-Attache", "0"),
                         ("X-Porte-T", str(int(time.time()))), ("X-Porte-Sig", "0" * 32), ("Content-Length", "0"), ("Connection", "close")):
                self.send_header(k, v)
            self.end_headers()
            return
        if p == "/w/lent":
            time.sleep(1)
            return self.envoyer(200, {"ok": True})
        return self.envoyer(404, {"erreur": "inconnu"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        b = self.rfile.read(n)
        return self.envoyer(200, {"recu": b.decode(), "ip": self.client_address[0]})


class PageServeur:
    def __init__(self, port):
        self.port = port
        self.s = None

    def demarrer(self):
        ThreadingHTTPServer.allow_reuse_address = True
        self.s = ThreadingHTTPServer(("127.0.0.1", self.port), Page)
        self.s.daemon_threads = True
        threading.Thread(target=self.s.serve_forever, daemon=True).start()

    def arreter(self):
        self.s.shutdown()
        self.s.server_close()


P_PAGE, P_PORTE, P_TLS = port_libre(), port_libre(), port_libre()
page = PageServeur(P_PAGE)
page.demarrer()
subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=127.0.0.1",
                "-keyout", D + "/k.pem", "-out", D + "/c.pem"], capture_output=True)
env = dict(os.environ, PORTE_AMONT="http://127.0.0.1:%d" % P_PAGE, PORTE_PORT=str(P_PORTE), PORTE_PORT_TLS=str(P_TLS), PORTE_SECRET=CLE_PORTE,
           PORTE_RACINES=RAC, PORTE_ATTENTE_S="6", PORTE_RESEAUX_LOCAUX="127.0.0.0/8", TLS_CRT=D + "/c.pem", TLS_KEY=D + "/k.pem")
porte = subprocess.Popen([sys.executable, "-I", PORTE], env=env, stdout=open(D + "/porte.log", "w"), stderr=subprocess.STDOUT)
for _ in range(50):
    try:
        socket.create_connection(("127.0.0.1", P_PORTE), 0.2).close()
        break
    except OSError:
        time.sleep(0.1)


def req(meth, chemin, entetes=None, corps=None, port=None, tls=False, lire=True):
    c = (http.client.HTTPSConnection("127.0.0.1", port or P_TLS, timeout=30, context=ssl._create_unverified_context()) if tls
         else http.client.HTTPConnection("127.0.0.1", port or P_PORTE, timeout=30))
    h = {"Host": "10.0.0.10:8480"}
    h.update(entetes or {})
    c.request(meth, chemin, body=corps, headers=h)
    r = c.getresponse()
    b = r.read() if lire else None
    return r, b, c


try:
    print("Adresse du client et en-têtes")
    r, b, _ = req("GET", "/w/ip")
    d = json.loads(b)
    verif("page relayée (200)", r.status == 200, r.status)
    verif("adresse réelle transmise et reconnue (signée)", d["ip"] == "127.0.0.1" and d["porte"] is True, d)
    verif("Host transmis tel quel", d["hote"] == "10.0.0.10:8480", d)
    verif("plusieurs Set-Cookie recopiés", len(r.headers.get_all("Set-Cookie") or []) == 2, r.headers.get_all("Set-Cookie"))
    verif("aucun en-tête X-Porte-* renvoyé au client", not any(k.lower().startswith("x-porte") for k in r.headers.keys()))
    r, b, _ = req("GET", "/w/ip", {"X-Porte-Client": "10.0.0.5;0;%d;%s" % (time.time(), "0" * 32)})
    d = json.loads(b)
    verif("en-tête forgé par le client : retiré par la porte", d["ip"] == "127.0.0.1" and d["porte"] is True, d)
    # directement sur la page (sans la porte) : signature fausse / périmée / correcte
    c = http.client.HTTPConnection("127.0.0.1", P_PAGE, timeout=10)
    c.request("GET", "/w/ip", headers={"X-Porte-Client": "10.0.0.5;0;%d;%s" % (time.time(), "0" * 32)})
    d = json.loads(c.getresponse().read())
    verif("page : signature fausse ignorée (adresse TCP gardée)", d["ip"] == "127.0.0.1" and d["porte"] is False and d["entete"] is None, d)
    t = int(time.time()) - 600
    c = http.client.HTTPConnection("127.0.0.1", P_PAGE, timeout=10)
    c.request("GET", "/w/ip", headers={"X-Porte-Client": "10.0.0.5;0;%d;%s" % (t, srv.porte_signer("client", "10.0.0.5", "0", t))})
    d = json.loads(c.getresponse().read())
    verif("page : signature périmée (10 min) ignorée", d["porte"] is False, d)
    t = int(time.time())
    c = http.client.HTTPConnection("127.0.0.1", P_PAGE, timeout=10)
    c.request("GET", "/w/ip", headers={"X-Porte-Client": "10.0.0.5;0;%d;%s" % (t, srv.porte_signer("client", "10.0.0.5", "0", t))})
    d = json.loads(c.getresponse().read())
    verif("page : signature correcte acceptée", d["ip"] == "10.0.0.5" and d["porte"] is True, d)
    r, b, _ = req("POST", "/w/echo", {"Content-Type": "application/json"}, b'{"x":"\xc3\xa9"}')
    verif("POST relayé avec son corps", r.status == 200 and json.loads(b)["recu"] == '{"x":"é"}', b[:200])
    r, b, _ = req("GET", "/__porte/sante")
    verif("/__porte/sante", r.status == 200)

    print("Fichier servi par la porte")
    taille = os.path.getsize(GROS)
    r, b, _ = req("GET", "/w/mobile/f/jeton.x/gros.mkv", {"Range": "bytes=0-1048575"})
    verif("Range début : 206 + Content-Range + octets justes", r.status == 206 and r.getheader("Content-Range") == "bytes 0-1048575/%d" % taille
          and hashlib.sha256(b).hexdigest() == sha(GROS, 0, 1048576), (r.status, r.getheader("Content-Range")))
    verif("en-têtes : type, Accept-Ranges, longueur, nom", r.getheader("Content-Type") == "video/x-matroska" and r.getheader("Accept-Ranges") == "bytes"
          and r.getheader("Content-Length") == "1048576" and "inline" in r.getheader("Content-Disposition", "") and "%C3%A9" in r.getheader("Content-Disposition", ""),
          dict(r.getheaders()))
    r, b, _ = req("GET", "/w/mobile/f/jeton.x/gros.mkv", {"Range": "bytes=-2000000"})
    verif("Range fin (index MKV)", r.status == 206 and hashlib.sha256(b).hexdigest() == sha(GROS, taille - 2000000), r.status)
    r, b, _ = req("GET", "/w/mobile/f/jeton.x/gros.mkv", {"Range": "bytes=%d-" % (taille - 10)})
    verif("Range ouvert jusqu'à la fin", r.status == 206 and len(b) == 10)
    r, b, _ = req("HEAD", "/w/mobile/f/jeton.x/gros.mkv")
    verif("HEAD : 200, longueur, aucun corps", r.status == 200 and r.getheader("Content-Length") == str(taille) and b == b"", r.status)
    r, b, _ = req("GET", "/w/mobile/f/jeton.x/petit.mp4?dl=1")
    verif("sans Range : 200 complet, pièce jointe", r.status == 200 and hashlib.sha256(b).hexdigest() == sha(PETIT) and "attachment" in r.getheader("Content-Disposition", ""))
    r, b, _ = req("GET", "/w/mobile/f/jeton.x/gros.mkv", {"Range": "bytes=%d-" % (taille + 5)})
    verif("plage hors fichier : 416", r.status == 416 and r.getheader("Content-Range") == "bytes */%d" % taille, r.status)
    r, b, _ = req("GET", "/w/mobile/f/jeton.x/inconnu.mkv")
    verif("refus de la page relayé (403)", r.status == 403, r.status)
    r, b, _ = req("GET", "/w/mobile/f/jeton.x/dehors.mkv")
    verif("chemin hors des racines : 403 par la porte", r.status == 403, r.status)
    r, b, _ = req("GET", "/w/mobile/f/jeton.x/notes.mkv")
    verif("extension interdite : 403 par la porte", r.status == 403, r.status)
    r, b, _ = req("GET", "/w/mobile/m/forge/x.mp4")
    verif("réponse « fichier » à signature fausse : 502", r.status == 502, r.status)
    r, b, _ = req("GET", "/w/mobile/f/jeton.x/petit.mp4", tls=True)
    verif("HTTPS de la porte : fichier servi", r.status == 200 and hashlib.sha256(b).hexdigest() == sha(PETIT), r.status)
    r, b, _ = req("GET", "/w/ip", tls=True)
    verif("HTTPS de la porte : page relayée", r.status == 200 and json.loads(b)["porte"] is True)

    print("Transfert qui survit au redémarrage de la page")
    r, _, c = req("GET", "/w/mobile/f/jeton.x/gros.mkv?mesure=1", {"Range": "bytes=0-"}, lire=False)
    h = hashlib.sha256()
    recu = 0
    arretee = relancee = False
    t0 = time.time()
    etat_pendant = None
    while True:
        x = r.read(1 << 20)
        if not x:
            break
        h.update(x)
        recu += len(x)
        time.sleep(0.06)                      # lecteur lent (~16 Mo/s : ~6 s pour 96 Mo)
        if recu >= 8 << 20 and not arretee:
            page.arreter()
            arretee = True
            t_arret = time.time()
            rr, bb, _ = req("GET", "/__porte/etat")
            etat_pendant = json.loads(bb)
        if arretee and not relancee and time.time() - t_arret > 2:
            page.demarrer()
            relancee = True
    verif("page arrêtée puis relancée pendant le transfert", arretee and relancee)
    verif("transfert complet malgré l'arrêt de la page (%d Mo, SHA-256 identique)" % (recu >> 20), recu == taille and h.hexdigest() == sha(GROS), (recu, taille))
    verif("/__porte/etat : 1 transfert en cours pendant l'arrêt", etat_pendant and etat_pendant["en_cours"] == 1, etat_pendant)

    print("Requête pendant le redémarrage de la page")
    page.arreter()
    threading.Timer(2.0, page.demarrer).start()
    t0 = time.time()
    r, b, _ = req("GET", "/w/mobile/f/jeton.x/gros.mkv", {"Range": "bytes=1000-2000"})
    d = time.time() - t0
    verif("reprise VLC demandée pendant le redémarrage : attendue puis servie (%.1f s)" % d, r.status == 206 and len(b) == 1001 and 1.5 < d < 6, (r.status, d))
    page.arreter()
    t0 = time.time()
    r, b, _ = req("GET", "/w/ip", {"Accept": "text/html"})
    d = time.time() - t0
    verif("page absente plus de 6 s : 503 expliqué", r.status == 503 and "redémarre" in b.decode() and 5 < d < 10, (r.status, d))
    page.demarrer()

    print("Reprise après coupure du lecteur (Wi-Fi -> 4G) : même lien")
    so = socket.create_connection(("127.0.0.1", P_PORTE), 10)
    so.sendall(b"GET /w/mobile/f/jeton.x/gros.mkv?mesure=1 HTTP/1.1\r\nHost: 10.0.0.10:8480\r\nRange: bytes=0-\r\n\r\n")
    brut = b""
    while b"\r\n\r\n" not in brut:
        brut += so.recv(65536)
    morceau = brut.split(b"\r\n\r\n", 1)[1]
    while len(morceau) < 5 << 20:
        morceau += so.recv(1 << 20)
    so.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")
    so.close()                                  # coupure brutale (RST), comme un téléphone qui change de réseau
    time.sleep(1)
    r, b, _ = req("GET", "/w/mobile/f/jeton.x/gros.mkv?mesure=1", {"Range": "bytes=%d-" % len(morceau)})
    total = morceau + b
    verif("reprise : 206, Content-Range depuis l'octet reçu, fichier identique", r.status == 206 and r.getheader("Content-Range", "").startswith("bytes %d-" % len(morceau))
          and hashlib.sha256(total).hexdigest() == sha(GROS), (r.status, r.getheader("Content-Range")))
    time.sleep(0.5)
    r, b, _ = req("GET", "/__porte/etat")
    e = json.loads(b)
    verif("/__porte/etat : aucun transfert restant, coupure comptée", e["en_cours"] == 0 and e["coupes"] >= 1, e)

    print("« Regarder ici » : arrêt ciblé")
    APPELS = []
    COURANT = {"id": "a" * 32}

    class FauxFlux(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def rep(self, d):
            b = json.dumps(d).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            APPELS.append(("GET", self.path, None))
            self.rep({"actif": True, "id": COURANT["id"]})

        def do_POST(self):
            c = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            APPELS.append(("POST", self.path, c))
            self.rep({"ok": True, "arrete": c.get("id") == COURANT["id"]})
    ff = ThreadingHTTPServer(("127.0.0.1", 0), FauxFlux)
    threading.Thread(target=ff.serve_forever, daemon=True).start()
    mobile.FLUX = "http://127.0.0.1:%d" % ff.server_address[1]
    d = mobile.arreter_hls(None)
    verif("arrêt sans identifiant (ancienne page) : ignoré, rien envoyé", d["arrete"] is False and not any(a[0] == "POST" for a in APPELS), (d, APPELS))
    APPELS.clear()
    d = mobile.arreter_hls("b" * 32)
    verif("arrêt d'un flux déjà remplacé : ignoré (cas de 19:57:22)", d["arrete"] is False and not any(a[0] == "POST" for a in APPELS), (d, APPELS))
    APPELS.clear()
    d = mobile.arreter_hls("a" * 32)
    verif("arrêt du flux de la page : transmis avec son identifiant", d["arrete"] is True and ("POST", "/arreter", {"id": "a" * 32}) in APPELS, (d, APPELS))
    verif("identifiant invalide refusé", mobile.arreter_hls("../x")["arrete"] is False)
    ff.shutdown()

    print("mobile_flux : arrêt ciblé, EXT-X-START")
    sys.path.insert(0, FLUXPY)
    os.environ["MOBILE_TOKEN"] = "t" * 40
    import mobile_flux as mf   # noqa: E402
    dossier = D + "/flux"
    os.makedirs(dossier)
    open(dossier + "/p0.m3u8", "w").write("#EXTM3U\n#EXT-X-VERSION:7\n#EXT-X-TARGETDURATION:6\n#EXT-X-PLAYLIST-TYPE:EVENT\n")
    proc = subprocess.Popen(["sleep", "60"])
    mf.FLUX["courant"] = {"id": "c" * 32, "proc": proc, "dossier": dossier, "derniere": time.time(), "chemin": "/x", "demande_seg": 0,
                          "pause": False, "debut": time.time(), "titre": "x", "master": None}
    fs = ThreadingHTTPServer(("127.0.0.1", 0), mf.H)
    threading.Thread(target=fs.serve_forever, daemon=True).start()

    def appel(meth, chemin, corps=None):
        c = http.client.HTTPConnection("127.0.0.1", fs.server_address[1], timeout=10)
        c.request(meth, chemin, body=json.dumps(corps).encode() if corps is not None else None, headers={"X-Mobile-Token": "t" * 40})
        r = c.getresponse()
        return r.status, r.read()
    st, b = appel("GET", "/hls/%s/p0.m3u8" % ("c" * 32))
    verif("liste servie avec EXT-X-START:TIME-OFFSET=0 (Safari commence au début)", st == 200 and b.startswith(b"#EXTM3U\n#EXT-X-START:TIME-OFFSET=0"), b[:80])
    st, b = appel("POST", "/arreter", {"id": "d" * 32})
    verif("/arreter avec un autre identifiant : flux en cours intact", json.loads(b)["arrete"] is False and mf.FLUX.get("courant") and proc.poll() is None, b)
    st, b = appel("POST", "/arreter", {"id": "c" * 32})
    verif("/arreter avec le bon identifiant : flux arrêté", json.loads(b)["arrete"] is True and not mf.FLUX.get("courant"), b)
    verif("délai d'inactivité du flux : 10 min (pause de 2 min tenue)", mf.SANS_REQUETE_S == 600, mf.SANS_REQUETE_S)
    verif("HEVC à en-tête vide (WEB-DL, 23 octets) : Regarder ici non proposé", mf.hevc_sans_entete({"codec_name": "hevc", "extradata_size": 23})
          and not mf.hevc_sans_entete({"codec_name": "hevc", "extradata_size": 2484}) and not mf.hevc_sans_entete({"codec_name": "h264", "extradata_size": 0}))
    fs.shutdown()
    proc.kill()

    print("Page")
    js = open(os.path.join(APP, "mobile.js"), encoding="utf-8").read()
    verif("mobile.js : l'arrêt envoie l'identifiant du flux", "body:JSON.stringify({flux:fluxId})" in js and 'hls/arret",{method:"POST",credentials:"same-origin",keepalive:true,headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:"{}"' not in js)
    # règle de jmorin (23/12) : jamais de version allégée par défaut, l'original en pleine qualité d'abord
    verif("original d'abord : plus de recommandation automatique de la version allégée", "recoMobile" not in js and "reco?" not in js)
    # pwa-design-20261223b (audit produit, point 4) : un seul « Regarder » (l'original, dans VLC) au premier niveau
    verif("« Regarder » (original, VLC) et « Télécharger » (original) en rangée du haut", 'data-t="vlc">${ic("play")} Regarder' in js and "Télécharger dans VLC (${esc(o.taille_txt" in js)
    verif("version allégée jamais présélectionnée (aucun bouton principal)", 'Télécharger la version allégée (${esc(T.taille_txt||"")})`)}' in js and 'class="prim" data-t="convertir"' not in js
          and 'class="prim" data-ts' not in js)
    verif("version allégée rangée sous « Autres choix »", js.index("Version allégée (qualité réduite)") > js.index('<details class="plus"${ouvert?" open":""}>'))
    verif("saison : fichiers originaux d'abord, version allégée sous « Autres choix »", js.index("Télécharger la saison en pleine qualité") < js.index("Autres choix : version allégée de la saison"))
    verif("« Regarder ici » lit l'original si Safari le peut (MP4 H.264/HEVC)", 'data-t="ici-orig"' in js and "directSafari" in js)
    vl = open(os.path.join(APP, "vlc.py"), encoding="utf-8").read()
    verif("plus aucun conseil « prends la version mobile » (page et contrôle)", "prends la version mobile" not in js + vl and "la version mobile (MP4 1080p" not in vl
          and "Mieux : la version mobile" not in js)
    verif("conseil neutre pour un fichier lourd", "télécharge-le dans VLC pour le regarder hors connexion" in js and "télécharge-le dans VLC pour le regarder hors connexion" in vl)
    sw = open(os.path.join(APP, "sw.js"), encoding="utf-8").read()
    verif("sw.js : cache incrémenté (v21 ou plus)", any('CACHE = "demandes-v%d"' % n in sw for n in range(21, 99)))
    verif("serveur.py : arrêt propre sur SIGTERM", "signal.signal(signal.SIGTERM, arret_propre)" in src)
finally:
    porte.send_signal(signal.SIGTERM)
    try:
        porte.wait(30)
    except subprocess.TimeoutExpired:
        porte.kill()
    journal = open(D + "/porte.log").read()
    verif("porte : arrêt propre sur SIGTERM", "arrêt (" in journal, journal[-300:])
    shutil.rmtree(D, ignore_errors=True)

print("\n%d vérifications, %d en échec" % (OK + KO, KO))
sys.exit(1 if KO else 0)
