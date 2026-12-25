#!/usr/bin/env python3
"""Robustesse du serveur de la page « Mes demandes » (config/demandes/app/serveur.py) : essais HORS LIGNE (pwa-bugs-20261222).

Lance une copie du serveur dans un espace réseau PRIVÉ (unshare -n, boucle locale seule) avec une base temporaire et de FAUX services
(Radarr, Sonarr, Ombi, Prowlarr, stream, bandes-annonces, mobile-flux sur un faux serveur local ; Kodi : faux Kodi local ou absent ;
modèle local : socket absent). Aucune requête ne peut joindre la vraie pile, la box (10.0.0.20) ni Internet ; rien n'est écrit hors du
dossier temporaire. Vérifie :
  1. chaque route GET (/w/*, /a/*, /api/* avec un faux jeton) avec paramètres manquants, vides, mal formés, très longs, identifiants
     inexistants, caractères spéciaux : jamais de 500, jamais de trace Python dans la réponse, réponse en moins de 20 s ;
  2. chaque route POST avec corps absent, vide, non JSON, de mauvais type, actions inconnues ou incomplètes : idem ;
  3. client qui coupe la connexion avant la réponse (lecteur vidéo, onglet fermé) : pas de trace dans le journal du serveur ;
  4. 40 requêtes simultanées : toutes servies ;
  5. dépendances en panne : faux Radarr/Sonarr qui renvoient 500 ou du HTML, puis services absents : réponses JSON claires, en temps borné ;
  6. profil Enfants (cookie signé) : routes réservées refusées, y compris par URL directe.
usage : python3 -I pwa-routes-tests.py [--app <dossier de l'application>]   (root : unshare ; sinon lancer déjà dans un espace réseau privé)
code de retour : 0 tout vert, 1 au moins un échec."""
import argparse, base64, hashlib, hmac, http.client, json, os, shutil, signal, socket, subprocess, sys, tempfile, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.abspath(os.path.join(ICI, "..", ".."))
A = argparse.ArgumentParser()
A.add_argument("--app", default=os.path.join(PILE, "config", "demandes", "app"))
ARGS = A.parse_args()


def isole():
    """Vrai si aucune interface autre que la boucle locale n'existe (espace réseau privé)."""
    try:
        return [n for _, n in socket.if_nameindex() if n != "lo"] == []
    except OSError:
        return False


if not isole():
    if os.environ.get("PWA_ROUTES_ISOLE"):
        sys.exit("espace réseau privé introuvable : arrêt (aucun essai lancé)")
    cmd = ["unshare", "--net", "--", "/bin/sh", "-c", 'ip link set lo up && exec "$@"', "sh", sys.executable, "-I", os.path.abspath(__file__), "--app", ARGS.app]
    os.execvpe("unshare", cmd, dict(os.environ, PWA_ROUTES_ISOLE="1"))

subprocess.run(["ip", "link", "set", "lo", "up"], capture_output=True)
PORT_SRV, PORT_ARR, PORT_KODI = 8080, 18101, 18102
JETON_API = "j" * 40
SECRET = "s" * 40
WH = ("webhook", "w" * 20)
D = tempfile.mkdtemp(prefix="pwa-routes-")
OK = KO = 0
ECHECS = []


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond)
    KO += not cond
    if not cond:
        ECHECS.append(nom)
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:400] if detail and not cond else ""), flush=True)


# ---------------------------------------------------------------- faux services (Radarr, Sonarr, Ombi, Prowlarr, stream, bandes-annonces, mobile-flux)
MODE = {"arr": "ok"}     # ok | 500 | html | lent


class Faux(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def rep(self, code, corps, type_="application/json"):
        b = corps if isinstance(corps, bytes) else json.dumps(corps).encode()
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def reponse(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n:
            self.rfile.read(n)
        m = MODE["arr"]
        if m == "500":
            return self.rep(500, {"message": "panne simulée"})
        if m == "html":
            return self.rep(200, b"<html><body>Bad gateway</body></html>", "text/html")
        if m == "lent":
            time.sleep(45)
        p = urllib.parse.urlsplit(self.path).path.rstrip("/")
        if p.endswith("/queue") or p.endswith("/queue/details"):
            return self.rep(200, {"records": [], "totalRecords": 0} if p.endswith("/queue") else [])
        if p.split("/")[-1].isdigit():
            return self.rep(404, {"message": "NotFound"})
        if p.endswith("/system/status"):
            return self.rep(200, {"version": "0"})
        if self.command == "GET":
            return self.rep(200, [])
        return self.rep(200, {})

    do_GET = do_POST = do_PUT = do_DELETE = reponse


def demarrer_faux():
    s = ThreadingHTTPServer(("127.0.0.1", PORT_ARR), Faux)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


# ---------------------------------------------------------------- serveur à l'essai
def environnement(kodi=True):
    data = os.path.join(D, "data")
    for sous in ("", "mobile", "rapatriement", "library/movies", "library/tv", "seance"):
        os.makedirs(os.path.join(data, sous), exist_ok=True)
    faux = "http://127.0.0.1:%d" % PORT_ARR
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "TZ")}
    env.update({
        "DEMANDES_SECRET": SECRET, "DEMANDES_API_TOKEN": JETON_API, "DEMANDES_WEBHOOK_USER": WH[0], "DEMANDES_WEBHOOK_PASSWORD": WH[1],
        "MEDIA_WEB_USER": "essai", "MEDIA_WEB_PASSWORD": "essai-mdp", "DEMANDES_ETAT": os.path.join(data, "etat.db"),
        "DISPO_ETAT": os.path.join(data, "dispo.db"), "DISPO_SOURCES_ACCUEIL": os.path.join(data, "sources-accueil.json"),
        "GOUTS_ETAT": os.path.join(data, "gouts.db"), "GOUTS_REGLAGES": os.path.join(data, "gouts-reglages.json"),
        "GARDER_DIR": os.path.join(data, "rapatriement"), "REPERES_DATA": data, "NOTES_DB": os.path.join(data, "notes.db"),
        "MOBILE_DATA": os.path.join(data, "mobile"), "SEANCE_DIR": os.path.join(data, "seance"), "BIBLIOTHEQUE": os.path.join(data, "library"),
        "RADARR_URL": faux, "RADARR_API_KEY": "x", "SONARR_URL": faux, "SONARR_API_KEY": "x", "OMBI_URL": faux, "PROWLARR_URL": faux,
        "PROWLARR_API_KEY": "x", "STREAM_URL": faux, "STREAM_API_TOKEN": "x", "TRAILERS_URL": faux, "TRAILERS_TOKEN": "x",
        "MOBILE_FLUX_URL": faux, "MOBILE_TOKEN": "x", "NTFY_URL": faux, "ALLDEBRID_URL": faux, "ALLDEBRID_API_KEY": "x",
        "KODI_HOTES": "127.0.0.1" if kodi else "127.0.0.2", "KODI_PORT": str(PORT_KODI),
        "ASSISTANT_SOCK": os.path.join(D, "relais-absent.sock"), "ASSISTANT_CA_CRT": os.path.join(D, "absent.crt"),
        "TLS_CRT": os.path.join(D, "absent.crt"), "TLS_KEY": os.path.join(D, "absent.key"),
        "BIBLIO_FOND": "0", "SORTIES_FOND": "0", "DISPO_NUIT": "99:99", "DISPO_RECH_FOND": "0", "PYTHONDONTWRITEBYTECODE": "1",
    })
    return env


class Serveur:
    def __init__(self, kodi=True):
        self.journal = os.path.join(D, "serveur-%d.log" % int(time.time() * 1000))
        self.f = open(self.journal, "w")
        self.p = subprocess.Popen([sys.executable, "-I", os.path.join(ARGS.app, "serveur.py")], env=environnement(kodi), stdout=self.f,
                                  stderr=subprocess.STDOUT, cwd=D)
        for _ in range(200):
            try:
                socket.create_connection(("127.0.0.1", PORT_SRV), timeout=0.2).close()
                return
            except OSError:
                if self.p.poll() is not None:
                    break
                time.sleep(0.1)
        raise SystemExit("le serveur à l'essai n'a pas démarré :\n" + open(self.journal).read()[-3000:])

    def lire_journal(self):
        self.f.flush()
        return open(self.journal, encoding="utf-8", errors="replace").read()

    def arreter(self):
        self.p.send_signal(signal.SIGTERM)
        try:
            self.p.wait(5)
        except subprocess.TimeoutExpired:
            self.p.kill()
        self.f.close()


def req(meth, chemin, corps=None, entetes=None, delai=25, brut=None):
    """-> (statut, texte, durée). corps : objet JSON ; brut : octets envoyés tels quels."""
    h = {"Host": "127.0.0.1:8080", "X-Requested-With": "demandes", "Content-Type": "application/json"}
    h.update(entetes or {})
    b = brut if brut is not None else (json.dumps(corps).encode() if corps is not None else None)
    t = time.time()
    c = http.client.HTTPConnection("127.0.0.1", PORT_SRV, timeout=delai)
    try:
        c.request(meth, chemin, body=b, headers=h)
        r = c.getresponse()
        d = r.read()
        if r.getheader("Content-Encoding") == "gzip":
            import gzip
            d = gzip.decompress(d)
        return r.status, d.decode("utf-8", "replace"), time.time() - t
    except (OSError, http.client.HTTPException) as e:
        return -1, "%s: %s" % (type(e).__name__, e), time.time() - t
    finally:
        c.close()


def propre(nom, st, txt, duree, max_s=20):
    verif(nom, st not in (-1, 500) and "Traceback" not in txt and duree < max_s, "statut %s en %.1f s : %s" % (st, duree, txt[:200]))


BEARER = {"Authorization": "Bearer " + JETON_API}
ROUTES_GET = ["/w/vue", "/w/vitrine", "/w/fiche", "/w/chercher", "/w/bande-annonce", "/w/calendrier", "/w/reprendre", "/w/ma-liste", "/w/sagas",
              "/w/bilan", "/w/menage", "/w/demandes", "/w/profil", "/w/options", "/w/fichiers", "/w/regarder", "/w/note", "/w/a-noter",
              "/w/gardes-supprimes", "/w/mobile/info", "/w/mobile/saison", "/w/tv/etat", "/w/nouveautes", "/w/quota", "/w/assistant/etat",
              "/w/garder-local/etat", "/w/collections", "/w/collection", "/w/retro", "/w/integrite", "/w/pour-toi", "/w/seance", "/w/seance.json",
              "/w/tv/riche", "/w/tv/rc", "/w/ba/xxxxxxxxxxx.mp4", "/w/ba/../../etc/passwd", "/w/flux/abcdefghijklmnopqrstuvwxyz",
              "/w/mobile/f/abcdefghijk.0123456789abcdef0123456789abcdef/x.mkv", "/w/mobile/m/0123456789abcdef0123456789abcdef/x.mp4",
              "/w/mobile/hls/0123456789abcdef0123456789abcdef/index.m3u8", "/w/seance/v/2026-S52/01-x.mp4", "/w/inconnue",
              "/a/tv/abc.0123456789abcdef0123456789abcdef", "/a/garder/abc.def", "/a/supprimer/%00", "/a/pour-toi/abc", "/a/inconnu",
              "/", "/index.html", "/sw.js", "/manifest.webmanifest", "/options.js", "/mobile.js", "/tv.js", "/notes.js", "/icon-maskable-512.png",
              "/splash/1170x2532.png", "/apple-touch-icon-precomposed.png", "/health"]
ROUTES_API = ["/api/demandes", "/api/ma-liste", "/api/dispo", "/api/dispo/badges", "/api/dispo/etat", "/api/suggestions", "/api/chemin",
              "/api/options", "/api/fichiers", "/api/notes", "/api/statut", "/api/reperes", "/api/reperes/saison", "/api/reperes/etat", "/api/suite",
              "/api/garder-local/etat", "/api/collections", "/api/pour-toi", "/api/pour-toi/etat", "/api/sorties-ma-liste", "/api/seance",
              "/api/qualite/fiche"]
REQUETES = ["", "?type=&tmdb=&id=&q=&profil=&saison=&s=&e=&ids=", "?type=movie&tmdb=abc&id=abc&saison=x&s=x&e=x&ids=a,b,%2C&q=%00",
            "?type=movie&tmdb=999999999&id=999999999&saison=99&s=99&e=99&ids=movie:999999999,tv:999999999:1:1&q=zzzqqxw&eid=999999999",
            "?type=tv&tmdb=-1&id=-1&saison=-1&s=-1&e=-1&ids=-1", "?type=%27%22%3Cb%3E&tmdb=1e9&id=1.5&q=" + "a" * 5000,
            "?type=movie&tmdb=438631&tmdb=2&profil=enfants&profil=parent", "?q=%F0%9F%8E%AC%C3%A9%27%22%3Cscript%3E%25&type=tv&tmdb=1396&saison=1",
            "?q=%E9%ZZ&type=movie&tmdb=%FF", "?ids=" + ",".join("movie:%d" % i for i in range(400)), "?type=episode&tmdb=1&s=1&e=1&source=x&limite=-5&note=abc&votes=x"]
ROUTES_POST = ["/w/action", "/w/noter", "/w/tv", "/w/tv/ia", "/w/tv/rc", "/w/assistant", "/w/assistant/chauffe", "/w/mobile/convertir",
               "/w/mobile/annuler", "/w/mobile/supprimer", "/w/mobile/hls", "/w/mobile/hls/arret", "/w/mobile/saison", "/w/garder-local",
               "/w/pour-toi/action", "/w/profil", "/w/inconnue", "/a/garder/abc.def", "/a/tv/abc.0123456789abcdef0123456789abcdef", "/a/pour-toi/abc"]
POST_API = ["/api/ma-liste", "/api/dispo/lot", "/api/dispo/suivre", "/api/supprimer", "/api/relancer", "/api/annuler", "/api/ameliorer",
            "/api/biblio/signaler", "/api/telecharger", "/api/noter", "/api/garder-local", "/api/reperes/signaler", "/api/tv/demande",
            "/api/pour-toi/action", "/api/assistant"]
ACTIONS = ["demander", "prevenir", "ignorer", "liste_ajouter", "liste_retirer", "liste_auto", "relancer", "annuler", "supprimer", "garder",
           "ameliorer", "telecharger", "menage_garder", "menage_supprimer", "menage_reglage", "pause_reprendre", "pause_arreter", "lire",
           "pause", "volume", "inconnue"]
CORPS = [None, b"", b"null", b"[]", b'"x"', b"{mauvais", b"\xff\xfe", {}, {"action": None}, {"type": "movie", "tmdb": "abc", "id": "x", "action": "x"},
         {"type": ["movie"], "tmdb": {"a": 1}, "id": [], "ids": "x", "texte": 5, "niveau": [], "travail": {}, "items": "x", "profil": ["enfants"]},
         {"type": "movie", "tmdb": 999999999, "id": 999999999, "texte": "a" * 20000, "ids": list(range(500)), "travail": "../../x"}]


def balayage(prefixe=""):
    print(prefixe + "routes GET (paramètres manquants, vides, mal formés, inexistants)")
    for r in ROUTES_GET:
        for q in REQUETES:
            st, txt, d = req("GET", r + q)
            propre("GET %s%s" % (r, q[:50]), st, txt, d)
    for r in ROUTES_API:
        for q in REQUETES:
            st, txt, d = req("GET", r + q, entetes=BEARER)
            propre("GET %s%s (jeton)" % (r, q[:50]), st, txt, d)
    print(prefixe + "routes POST (corps absents, vides, non JSON, mal typés ; actions incomplètes)")
    for r in ROUTES_POST + POST_API:
        ent = BEARER if r.startswith("/api/") else {}
        for c in CORPS:
            st, txt, d = req("POST", r, corps=None if isinstance(c, bytes) else c, brut=c if isinstance(c, bytes) else None, entetes=ent)
            propre("POST %s %s" % (r, repr(c)[:40]), st, txt, d)
    for a in ACTIONS:
        for c in ({"action": a}, {"action": a, "type": "movie", "tmdb": 999999999, "id": 999999999, "profil": "parent"},
                  {"action": a, "type": "tv", "tmdb": "1", "id": "1", "saison": "x", "episode": "y", "actif": "oui"}):
            st, txt, d = req("POST", "/w/action", corps=c)
            propre("POST /w/action %s" % json.dumps(c)[:70], st, txt, d)
    for cl in ("-1", "99999999", "abc"):
        st, txt, d = req("POST", "/w/action", brut=b"{}", entetes={"Content-Length": cl})
        propre("POST /w/action Content-Length %s" % cl, st, txt, d)
    st, txt, d = req("POST", "/webhook/radarr", brut=b"{mauvais", entetes={"Authorization": "Basic " + base64.b64encode(("%s:%s" % WH).encode()).decode()})
    propre("POST /webhook/radarr corps non JSON", st, txt, d)
    gros = json.dumps({"eventType": "Test", "bourrage": "x" * 200000}).encode()      # saison entière : le message dépasse 64 Ko
    st, txt, d = req("POST", "/webhook/sonarr", brut=gros, entetes={"Content-Type": "application/json", "Authorization": "Basic " + base64.b64encode(("%s:%s" % WH).encode()).decode()})
    verif("webhook : message de 200 Ko accepté avec le jeton", st == 200 and "test ok" in txt, txt[:200])
    st, txt, d = req("POST", "/webhook/sonarr", brut=gros, entetes={"Content-Type": "application/json"})
    verif("webhook : message de 200 Ko refusé sans le jeton", st == 401, txt[:200])
    st, txt, d = req("HEAD", "/w/mobile/f/abc/x.mkv")
    propre("HEAD /w/mobile/f/ inexistant", st, txt, d)
    st, txt, d = req("GET", "/w/vue", entetes={"Host": "pirate.example"})
    verif("Host inconnu : 421", st == 421, st)


def coupures(srv):
    print("client qui coupe la connexion avant la réponse")
    avant = srv.lire_journal().count("Traceback")
    for chemin in ("/w/tv/etat", "/", "/w/vue?profil=parent", "/w/nouveautes", "/options.js"):
        for _ in range(3):
            s = socket.create_connection(("127.0.0.1", PORT_SRV))
            s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")   # RST à la fermeture
            s.sendall(("GET %s HTTP/1.1\r\nHost: 127.0.0.1:8080\r\nAccept-Encoding: identity\r\n\r\n" % chemin).encode())
            s.close()
    time.sleep(3)
    j = srv.lire_journal()
    verif("aucune trace Python après des déconnexions (BrokenPipe, ConnectionReset)", j.count("Traceback") == avant, j[-1500:])


def simultanees():
    print("40 requêtes simultanées")
    res = []
    def un(i):
        res.append(req("GET", ["/w/vue?profil=parent", "/w/vitrine?profil=parent", "/", "/w/ma-liste?profil=parent", "/w/calendrier?profil=parent"][i % 5]))
    th = [threading.Thread(target=un, args=(i,)) for i in range(40)]
    [t.start() for t in th]
    [t.join(60) for t in th]
    verif("40 réponses, aucune en erreur", len(res) == 40 and all(st in (200, 304) for st, _, _ in res), [(s, round(d, 1)) for s, _, d in res if s not in (200, 304)][:10])


def pannes():
    print("dépendances en panne (faux Radarr/Sonarr/Ombi : 500, puis HTML)")
    for m in ("500", "html"):
        MODE["arr"] = m
        for chemin in ("/w/vue?profil=parent", "/w/fiche?type=movie&tmdb=438631&profil=parent", "/w/chercher?profil=parent&q=dune",
                       "/w/options?type=movie&tmdb=438631&profil=parent", "/w/regarder?type=movie&tmdb=438631&profil=parent",
                       "/w/mobile/info?type=movie&id=1", "/w/ma-liste?profil=parent", "/w/calendrier?profil=parent", "/w/bilan?profil=parent"):
            st, txt, d = req("GET", chemin)
            propre("[%s] GET %s" % (m, chemin), st, txt, d)
            if st >= 400:
                try:
                    json.loads(txt)
                    ok = True
                except ValueError:
                    ok = False
                verif("[%s] %s : erreur en JSON lisible par la page" % (m, chemin), ok, txt[:120])
        st, txt, d = req("POST", "/w/action", corps={"action": "demander", "type": "movie", "tmdb": 438631, "profil": "parent"})
        propre("[%s] POST /w/action demander" % m, st, txt, d)
    MODE["arr"] = "ok"
    print("modèle local injoignable (socket absent)")
    st, txt, d = req("POST", "/w/assistant", corps={"texte": "un film de science-fiction", "profil": "parent"})
    propre("POST /w/assistant sans modèle", st, txt, d)
    verif("assistant sans modèle : message clair", st != 200 or '"message"' in txt or '"reponse"' in txt or '"texte"' in txt, txt[:200])


def enfants():
    print("profil Enfants (cookie signé) : routes réservées")
    ck = {"Cookie": "dprofil=enfants." + hmac.new(SECRET.encode(), b"profil|enfants", hashlib.sha256).hexdigest()[:32]}
    st, txt, _ = req("GET", "/w/profil", entetes=ck)
    verif("cookie reconnu : profil enfants", '"enfants"' in txt, txt)
    for chemin in ("/w/bilan?profil=parent", "/w/menage?profil=parent"):
        st, txt, _ = req("GET", chemin, entetes=ck)
        verif("Enfants : %s vide ou refusé" % chemin, st >= 400 or '"absent": true' in txt or '"absent":true' in txt, txt[:200])
    for c in ({"action": "supprimer", "type": "movie", "id": 1, "profil": "parent"}, {"action": "annuler", "type": "movie", "id": 1, "profil": "parent"},
              {"action": "menage_supprimer", "type": "movie", "tmdb": 1, "confirme": True, "profil": "parent"},
              {"action": "garder", "type": "movie", "id": 1, "profil": "parent"}, {"action": "ameliorer", "type": "movie", "id": 1, "profil": "parent"}):
        st, txt, _ = req("POST", "/w/action", corps=c, entetes=ck)
        verif("Enfants : action %s refusée" % c["action"], st >= 400 or '"ok": false' in txt or '"ok":false' in txt, txt[:200])
    st, txt, _ = req("GET", "/w/fiche?type=movie&tmdb=680&profil=parent", entetes=ck)
    verif("Enfants : fiche d'un titre non vérifié familial par lien direct refusée", '"erreur"' in txt and "Enfants" in txt, txt[:200])
    st, txt, _ = req("GET", "/w/bande-annonce?type=movie&tmdb=680&profil=parent", entetes=ck)
    verif("Enfants : bande-annonce par lien direct refusée", "http" not in txt and ('"refuse": true' in txt or ('"url": null' in txt and "Parent" in txt)), txt[:200])
    st, txt, _ = req("POST", "/w/action", corps={"action": "garder", "type": "movie", "id": 1, "profil": "parent"}, entetes=ck)
    verif("Enfants : « Protéger du ménage » refusé avant toute recherche du titre", "Profil Enfants" in txt, txt[:200])
    for chemin, c in (("/w/mobile/supprimer", {"travail": "0" * 32}), ("/w/garder-local", {"type": "movie", "tmdb": 1, "action": "garder", "profil": "parent"})):
        st, txt, _ = req("POST", chemin, corps=c, entetes=ck)
        verif("Enfants : %s refusé" % chemin, st >= 400 or '"ok": false' in txt or '"ok":false' in txt, txt[:200])


def main():
    faux = demarrer_faux()
    fk = None
    try:
        import importlib.util
        sp = importlib.util.spec_from_file_location("fk", os.path.join(ICI, "faux-kodi-telecommande.py"))
        fk = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(fk)
        fk.demarrer(PORT_KODI)
    except Exception as e:
        print("faux Kodi indisponible (%s) : Kodi absent pour tous les essais" % e)
    srv = Serveur(kodi=fk is not None)
    try:
        balayage()
        coupures(srv)
        simultanees()
        pannes()
        enfants()
        j = srv.lire_journal()
        verif("journal du serveur : aucune trace Python", "Traceback" not in j, j[j.find("Traceback") - 300:j.find("Traceback") + 1200] if "Traceback" in j else "")
        verif("journal du serveur : aucune « erreur interne »", "GET erreur" not in j and "POST erreur" not in j and "HEAD erreur" not in j,
              "\n".join(l for l in j.splitlines() if " erreur :" in l)[:1500])
    finally:
        srv.arreter()
    print("services absents (Radarr, Sonarr, Ombi… et Kodi injoignables)")
    faux.shutdown()
    faux.server_close()
    srv = Serveur(kodi=False)
    try:
        for chemin in ("/w/vue?profil=parent", "/w/vitrine?profil=parent", "/w/fiche?type=movie&tmdb=438631&profil=parent", "/w/chercher?profil=parent&q=dune",
                       "/w/options?type=movie&tmdb=438631&profil=parent", "/w/tv/etat", "/w/reprendre?profil=parent", "/w/mobile/info?type=movie&id=1"):
            st, txt, d = req("GET", chemin)
            propre("[absents] GET %s" % chemin, st, txt, d)
        st, txt, d = req("POST", "/w/tv", corps={"action": "pause"})
        propre("[absents] POST /w/tv pause (Kodi injoignable)", st, txt, d)
        j = srv.lire_journal()
        verif("[absents] journal : aucune trace Python", "Traceback" not in j, j[j.find("Traceback") - 300:j.find("Traceback") + 1200] if "Traceback" in j else "")
    finally:
        srv.arreter()
    if KO and os.environ.get("PWA_ROUTES_GARDER"):
        print("journaux gardés dans", D)
    else:
        shutil.rmtree(D, ignore_errors=True)
    print("\n%d vérifications, %d échec(s)%s" % (OK + KO, KO, (" : " + " | ".join(ECHECS[:20])) if KO else ""))
    return 1 if KO else 0


if __name__ == "__main__":
    sys.exit(main())
