#!/usr/bin/env python3
"""Lecture dans VLC / Infuse depuis le téléphone (pwa-vlc-20261222) : essais HORS LIGNE de config/demandes/app/vlc.py et des parties de
mobile.py qui servent le fichier original. Aucun service réel : un faux module « options », un serveur HTTP local sur 127.0.0.1 qui appelle
mobile.servir sur un fichier temporaire, un dossier temporaire pour le journal et les liens de streaming. Rien n'est écrit ailleurs.
Couvre une cause d'échec par essai :
  - nom de fichier du lien : ASCII seul (double décodage, apostrophes, « & », « + », « # », accents) ; lecture du lien comme VLC iOS ;
  - jeton : 48 h, expiré -> « lien_expire » (titre retrouvable), abîmé -> « lien_invalide » ;
  - Range : début, fin (index MKV), suffixe, plage invalide (416), HEAD, sans Range, Content-Type / Content-Length / Accept-Ranges ;
  - pause du lecteur plus longue que le délai du serveur : la connexion tient ;
  - liens de streaming /w/flux : gardés après un « redémarrage » (rechargement du fichier), expirés = 410 expliqué, inconnus = 404, HEAD = 302 ;
  - journal : ouverture sans requête de VLC -> « vlc_pas_ouvert » ; lecture puis redémarrage -> « coupure » ; compteurs ; --bilan ;
  - lecture d'essai : fichier présent, absent ; copie « Garder sur le disque » en cours ; .srt français à côté ; conseils de débit ;
  - page : adresse remise à VLC (https de la maison -> http 8480 ; Tailscale gardé), aucune couleur en dur dans le CSS ajouté.
usage : python3 -I pwa-vlc-tests.py [--app <dossier de l'application>]     code de retour : 0 tout vert, 1 au moins un échec."""
import argparse, base64, http.client, json, os, re, shutil, subprocess, sys, tempfile, threading, time, types, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.abspath(os.path.join(ICI, "..", ".."))
A = argparse.ArgumentParser()
A.add_argument("--app", default=os.path.join(PILE, "config", "demandes", "app"))
ARGS = A.parse_args()
D = tempfile.mkdtemp(prefix="pwa-vlc-")
os.environ.update({"MOBILE_DATA": D + "/mobile", "VLC_FLUX_FICHIER": D + "/flux-liens.json", "VLC_RAPATRIEMENT_ETAT": D + "/rapat.json",
                   "DEMANDES_SECRET": "s" * 40, "MOBILE_TOKEN": "t" * 40, "MOBILE_FLUX_URL": "http://127.0.0.1:9"})
sys.path.insert(0, ARGS.app)
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond)
    KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:300] if detail and not cond else ""), flush=True)


# faux module options (chargé avant mobile dans le vrai serveur)
opt = types.ModuleType("options")
opt._FLUX, opt.TTL_FLUX, opt._LOCK = {}, 2400, threading.Lock()
sys.modules["options"] = opt


class Erreur(Exception):
    pass


FILM = {"genre": "movie", "id": 7, "titre": "L'Attaque & + #Titans", "nom": "L'Attaque & + #Titans (2013)", "chemin": "", "taille": 0, "duree_s": 600,
        "langue": "Japanese", "tmdb": 1, "anime": True}
import mobile  # noqa: E402
import vlc  # noqa: E402
mobile.init({"log": lambda m: None, "arr": None, "Erreur": Erreur, "journaliser": lambda *a: None})
RAC = D + "/lib/"
os.makedirs(RAC + "films", exist_ok=True)
mobile.RACINES = (RAC,)
mobile.TRADUCTION = ()
VID = RAC + "films/L'Attaque & + #Titans (2013).mkv"
with open(VID, "wb") as f:
    f.write(os.urandom(3 * 2**20 + 123))
FILM.update(chemin=VID, taille=os.path.getsize(VID))
mobile.resoudre = lambda g, i: dict(FILM) if (g, i) == ("movie", 7) else (_ for _ in ()).throw(mobile.Refus("pas de fichier dans la médiathèque"))

# ---------------------------------------------------------------- 1. nom du lien, lecture comme VLC iOS
print("1. nom de fichier du lien et lecture par VLC iOS")
for nom in ("L'Attaque des Titans - S01E01 - À l'assaut.mkv", "Fast & Furious 7 (2015).mkv", "C++ #1 50% ?.mp4", "Dune : Deuxième partie (2024).mkv", "....mkv"):
    n = vlc.nom_url(nom)
    verif("nom ASCII sûr : %s -> %s" % (nom, n), re.fullmatch(r"[A-Za-z0-9-]+\.[A-Za-z0-9]+", n) and n.endswith(os.path.splitext(nom)[1]), n)
jet = mobile.jeton("movie", 7)
chemin = "/w/mobile/f/%s/%s" % (jet, vlc.nom_url(FILM["nom"] + ".mkv"))
for base in ("https://station.exemple.ts.net:8484", "http://10.0.0.10:8480"):
    externe = "vlc-x-callback://x-callback-url/stream?url=" + urllib.parse.quote(base + chemin, safe="-_.!~*'()")
    q = externe.split("?", 1)[1]
    val = [c.split("=")[1] for c in q.split("&") if c.split("=")[0] == "url"][0]       # VLC iOS : composants[1] puis removingPercentEncoding
    une = urllib.parse.unquote(val)
    deux = urllib.parse.unquote(une)
    verif("VLC iOS lit l'adresse (un décodage) : " + base, une == base + chemin)
    verif("adresse intacte même décodée deux fois : " + base, deux == une)
    verif("adresse valable pour URL(string:) (aucun espace ni caractère hors ASCII)", not re.search(r"[\s\"<>\\^`{|}]|[^\x21-\x7e]", une))
verif("le serveur reconnaît le chemin", re.fullmatch(r"/w/mobile/f/([A-Za-z0-9_\-]{10,300}\.[0-9a-f]{32})/([^/]{1,300})", chemin))

# ---------------------------------------------------------------- 2. jetons
print("2. jetons")
verif("validité 48 h", mobile.VALIDITE_LIEN == 48 * 3600)
verif("jeton neuf accepté", mobile.lire_jeton(jet) == ("movie", 7))
p = base64.urlsafe_b64encode(json.dumps({"g": "movie", "i": 7, "x": int(time.time()) - 5}, separators=(",", ":")).encode()).decode().rstrip("=")
vieux = "%s.%s" % (p, mobile.signer(p))
try:
    mobile.lire_jeton(vieux)
    verif("jeton expiré refusé", False)
except mobile.Refus:
    verif("jeton expiré refusé", True)
verif("jeton expiré reconnu comme « lien_expire » (titre retrouvable)", vlc.etat_jeton(vieux)[:2] == ("lien_expire", "movie"))
verif("jeton abîmé reconnu comme « lien_invalide »", vlc.etat_jeton(jet[:-1] + ("0" if jet[-1] != "0" else "1"))[0] == "lien_invalide")
verif(".m2ts accepté", ".m2ts" in mobile.EXTENSIONS and mobile.MIME.get(".m2ts") == "video/mp2t")


# ---------------------------------------------------------------- 3. Range, HEAD, pause (serveur local appelant mobile.servir)
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 2          # le vrai serveur : 30 s ; servir() doit le relever pour un lecteur en pause

    def log_message(self, *a):
        pass

    def envoyer(self, code, corps, *a, **k):
        b = json.dumps(corps).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(b)

    def do_GET(self):
        mobile.servir(self, VID, "x.mkv", False, "video/x-matroska")

    do_HEAD = do_GET


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]
T = FILM["taille"]


def req(meth="GET", rng=None, lire=True):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
    c.request(meth, "/f", headers=dict({"User-Agent": "VLC/3.0.21 LibVLC/3.0.21"}, **({"Range": rng} if rng else {})))
    r = c.getresponse()
    b = r.read() if lire and meth != "HEAD" else b""
    c.close()
    return r, b


print("3. requêtes de VLC (Range, HEAD, pause)")
r, b = req(rng="bytes=0-")
verif("bytes=0- : 206, Content-Range complet", r.status == 206 and r.getheader("Content-Range") == "bytes 0-%d/%d" % (T - 1, T) and len(b) == T)
verif("en-têtes : Content-Type, Content-Length, Accept-Ranges", r.getheader("Content-Type") == "video/x-matroska" and r.getheader("Content-Length") == str(T)
      and r.getheader("Accept-Ranges") == "bytes")
r, b = req(rng="bytes=%d-" % (T - 65536))
verif("fin du fichier (index MKV) : 206, 64 Kio", r.status == 206 and len(b) == 65536)
r, b = req(rng="bytes=-1000")
verif("suffixe bytes=-1000", r.status == 206 and len(b) == 1000)
r, b = req(rng="bytes=%d-" % (T + 10))
verif("plage hors fichier : 416 avec Content-Range */taille", r.status == 416 and r.getheader("Content-Range") == "bytes */%d" % T)
r, b = req("HEAD")
verif("HEAD : 200 + Content-Length, sans corps", r.status == 200 and r.getheader("Content-Length") == str(T) and b == b"")
r, b = req()
verif("sans Range : 200, fichier entier", r.status == 200 and len(b) == T)
c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
c.request("GET", "/f", headers={"Range": "bytes=0-"})
r = c.getresponse()
x = r.read(65536)
time.sleep(4)          # pause du lecteur : 2x le délai du gestionnaire
try:
    reste = r.read()
    verif("pause plus longue que le délai du serveur : la lecture reprend sans coupure", len(x) + len(reste) == T, len(x) + len(reste))
except OSError as e:
    verif("pause plus longue que le délai du serveur : la lecture reprend sans coupure", False, e)
c.close()
# fichier remplacé pendant la lecture (« Garder sur le disque » : copie dans .part puis os.replace, octet pour octet)
contenu = open(VID, "rb").read()
c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
c.request("GET", "/f", headers={"Range": "bytes=0-"})
r = c.getresponse()
x = r.read(1 << 20)
with open(VID + ".part", "wb") as f:
    f.write(contenu)
os.replace(VID + ".part", VID)          # le lien du débrideur devient un vrai fichier, comme rapatrier.py
reste = r.read()
c.close()
verif("fichier remplacé pendant la lecture : la lecture en cours continue jusqu'au bout", x + reste == contenu)
r, b = req(rng="bytes=%d-" % (T - 65536))
verif("fichier remplacé : la requête suivante de VLC lit la nouvelle copie", r.status == 206 and b == contenu[-65536:])

# ---------------------------------------------------------------- 4. liens de streaming /w/flux
print("4. liens de streaming /w/flux")
verif("persistance branchée sur options (3 h)", isinstance(opt._FLUX, vlc.FluxPersistant) and opt.TTL_FLUX == 3 * 3600 and opt.flux is vlc.flux)
vlc._DESACTIVE_JUSQUA[0] = time.time() + 3600      # pas de résolution réseau ici
opt._FLUX["a" * 24] = ("https://exemple.invalid/f.mkv", time.time() + 3600)
opt._FLUX["b" * 24] = ("https://exemple.invalid/g.mkv", time.time() - 60)
verif("fichier des liens en 600", oct(os.stat(D + "/flux-liens.json").st_mode & 0o777) == "0o600")
recharge = vlc.charger_flux()            # = redémarrage de media-demandes
verif("lien encore là après un redémarrage", recharge.get("a" * 24, (None,))[0] == "https://exemple.invalid/f.mkv")
opt._FLUX.pop("b" * 24, None)
verif("lien expiré gardé 24 h (pour dire « expiré »)", "b" * 24 in opt._FLUX)


class FauxH:
    def __init__(self, meth="GET", ua="VLC/3.0.21 LibVLC/3.0.21", host="station.exemple.ts.net:8484"):
        self.command, self.headers, self.client_address, self.sortie, self.path = meth, {"User-Agent": ua, "Host": host}, ("172.18.0.1", 1), [], "/w/flux/x"

    def envoyer(self, code, corps, *a, **k):
        self.sortie.append((code, corps))

    def send_response(self, code):
        self.sortie.append((code, None))

    def send_header(self, k, v):
        self.sortie.append((k, v))

    def end_headers(self):
        pass


h = FauxH()
vlc.flux(h, "a" * 24)
verif("GET : 302 vers le débrideur", h.sortie[0] == (302, None) and ("Location", "https://exemple.invalid/f.mkv") in h.sortie)
h = FauxH("HEAD", ua="Infuse/7.8")
vlc.flux(h, "a" * 24)
verif("HEAD (Infuse) : 302 aussi", h.sortie[0] == (302, None))
h = FauxH()
vlc.flux(h, "b" * 24)
verif("lien expiré : 410 expliqué", h.sortie[0][0] == 410 and "expiré" in h.sortie[0][1]["erreur"])
h = FauxH()
vlc.flux(h, "c" * 24)
verif("lien inconnu : 404 expliqué", h.sortie[0][0] == 404 and "Relance" in h.sortie[0][1]["erreur"])
vlc._RESOLU["a" * 24] = (410, None, time.time())
h = FauxH()
vlc.flux(h, "a" * 24)
verif("débrideur qui refuse le lien : 502 expliqué", h.sortie[0][0] == 502)
vlc._RESOLU["a" * 24] = (206, "https://cdn.exemple.invalid/f.mkv", time.time())
h = FauxH()
vlc.flux(h, "a" * 24)
verif("redirection résolue côté station : 302 vers l'adresse finale", ("Location", "https://cdn.exemple.invalid/f.mkv") in h.sortie)

# ---------------------------------------------------------------- 5. journal et diagnostic
print("5. journal et diagnostic")
t0 = time.time()
evs = [{"t": t0 - 7200, "ev": "demarrage", "cause": "ok"},
       {"t": t0 - 3600, "ev": "ouverture", "cause": "ok", "titre": "Dune", "cle": "movie:1", "app": "VLC"},
       {"t": t0 - 3000, "ev": "ouverture", "cause": "ok", "titre": "Titans", "cle": "ep:2", "app": "VLC"},
       {"t": t0 - 2990, "ev": "lecture", "cause": "ok", "titre": "Titans", "cle": "ep:2", "app": "VLC"},
       {"t": t0 - 1000, "ev": "demarrage", "cause": "ok"},
       {"t": t0 - 999, "ev": "coupure", "cause": "coupure", "titre": "Titans", "cle": "ep:2", "app": "VLC"},      # pwa-verif-20261226 : envoi encore ouvert au redémarrage
       {"t": t0 - 500, "ev": "refus", "cause": "lien_expire", "titre": "Fury", "app": "VLC"},
       {"t": t0 - 400, "ev": "flux", "cause": "lien_streaming_perdu", "app": "VLC"},
       {"t": t0 - 300, "ev": "mesure", "cause": "trop_lourd", "titre": "Dune", "mesure": 12.0, "debit": 61},
       {"t": t0 - 30, "ev": "ouverture", "cause": "ok", "titre": "Récent", "cle": "movie:3", "app": "VLC"},
       {"t": t0 - 20, "ev": "refus", "cause": "lien_invalide", "titre": "essai d'un agent", "acces": "station"}]
a = vlc.analyser(evs, t0)
causes = [e["cause"] for e in a]
verif("ouverture sans requête de VLC -> vlc_pas_ouvert", causes[0] == "vlc_pas_ouvert", causes)
verif("envoi ouvert au redémarrage -> coupure, une seule fois", causes.count("coupure") == 1 and "ok" not in causes, causes)
verif("lecture puis redémarrage, transfert gardé par la porte -> pas de coupure", [e["cause"] for e in vlc.analyser([e for e in evs if e["ev"] in ("lecture", "demarrage")], t0)] == ["ok"])
verif("ouverture de moins de 2 min : pas encore jugée", not any(e.get("titre") == "Récent" for e in a))
verif("requêtes de la station elle-même (essais) ignorées", not any(e.get("acces") == "station" for e in a))
b = vlc.bilan(evs, t0 - 86400)
verif("compteurs par cause", b["par_cause"] == {"vlc_pas_ouvert": 1, "coupure": 1, "lien_expire": 1, "lien_streaming_perdu": 1} and b["mesures"] == 1 and b["redemarrages"] == 2, b)
verif("phrase en clair pour chaque cause", all(vlc.en_clair(e)["phrase"] for e in a))
with open(vlc.JOURNAL, "w") as f:
    for e in evs:
        f.write(json.dumps(e) + "\n")
sortie = subprocess.run([sys.executable, "-I", os.path.join(ARGS.app, "vlc.py"), "--bilan", vlc.JOURNAL, "24"], capture_output=True, text=True, timeout=30)
try:
    js = json.loads(sortie.stdout)
    verif("--bilan (contrôle de nuit) : JSON", js["echecs"] == 4 and "vlc_pas_ouvert" in js["phrases"], js)
except ValueError:
    verif("--bilan (contrôle de nuit) : JSON", False, sortie.stdout + sortie.stderr)
d = vlc.diagnostic()
verif("diagnostic : dernier échec en clair", d["ok"] and d["dernier_echec"] and d["dernier_echec"]["phrase"])
vlc.journal("refus", "lien_expire", "x" * 500)
verif("journal : titre borné, aucun jeton ni chemin", len(vlc.lire_journal()[-1]["titre"]) <= 120)

# ---------------------------------------------------------------- 6. contrôle avant VLC
print("6. contrôle avant d'ouvrir VLC")
verif("lecture d'essai : fichier présent", vlc.essai_lecture(VID, T)[0])
verif("lecture d'essai : fichier absent -> échec", not vlc.essai_lecture(D + "/absent.mkv", 10)[0])
json.dump({"en_cours": [{"cle": "film:7", "pct": 42.0}], "titres": []}, open(D + "/rapat.json", "w"))
verif("copie « Garder sur le disque » en cours repérée", (vlc.copie_en_cours("movie", 7) or {}).get("pct") == 42.0)
verif("pas de copie pour un autre titre", vlc.copie_en_cours("ep", 7) is None)
verif("pas de .srt : rien proposé", vlc.srt_fr(VID) is None)
open(os.path.splitext(VID)[0] + ".fr.srt", "w").write("1\n00:00:01,000 --> 00:00:02,000\nBonjour\n")
verif(".srt français à côté trouvé", (vlc.srt_fr(VID) or "").endswith(".fr.srt"))
verif("débit : 3 Mb/s passe en 4G, 61 Mb/s = Wi-Fi conseillé", vlc.debit_conseil(3)[0] == "leger" and vlc.debit_conseil(61)[0] == "tres_lourd")


class HV(FauxH):
    def profil_impose(self):
        return None


mobile.travail_de = lambda g, i: None
v = vlc.verifier(HV(), "movie", 7)
verif("verifier : prêt, lien neuf avec nom ASCII", v["ok"] and v["niveau"] == "ok" and re.fullmatch(r"/w/mobile/f/[A-Za-z0-9_\-]+\.[0-9a-f]{32}/[A-Za-z0-9-]+\.mkv", v["lien"]), v)
verif("verifier : copie et sous-titres signalés", v.get("copie") and v.get("srt"))
verif("verifier : débit du fichier calculé", v["debit_mbps"] == round(T * 8 / 600 / 1e6))
v = vlc.verifier(HV(), "ep", 9)
verif("verifier : titre sans fichier -> impossible, cause en clair", not v["ok"] and v["cause"] == "plus_dans_mediatheque" and v["message"])
os.remove(VID)
v = vlc.verifier(HV(), "movie", 7)
verif("verifier : fichier disparu (lien du débrideur cassé) -> source_absente", v["cause"] == "source_absente" and v["niveau"] == "impossible", v)

# ---------------------------------------------------------------- 7. page
print("7. page (mobile.js)")
js = open(os.path.join(ARGS.app, "mobile.js"), encoding="utf-8").read()
m = re.search(r"const absVlc=(p=>\{.*?\});", js)
verif("absVlc présent", m)
if m and shutil.which("node"):
    prog = "const f=%s;const L=[%s];console.log(JSON.stringify(L.map(l=>{globalThis.location=l;return f('/w/mobile/f/x')})))" % (
        m.group(1).replace("location", "globalThis.location"),
        ",".join(json.dumps(x) for x in ({"protocol": "https:", "hostname": "10.0.0.10", "origin": "https://10.0.0.10:8484"},
                                         {"protocol": "https:", "hostname": "station.exemple.ts.net", "origin": "https://station.exemple.ts.net:8484"},
                                         {"protocol": "http:", "hostname": "10.0.0.10", "origin": "http://10.0.0.10:8480"},
                                         {"protocol": "http:", "hostname": "station.exemple.ts.net", "origin": "http://station.exemple.ts.net:8480"})))
    o = subprocess.run(["node", "-e", prog], capture_output=True, text=True, timeout=30)
    try:
        r = json.loads(o.stdout)
        verif("https de la maison -> http://10.0.0.10:8480 pour VLC", r[0] == "http://10.0.0.10:8480/w/mobile/f/x", r)
        verif("Tailscale https gardé (jamais l'adresse de la maison)", r[1] == "https://station.exemple.ts.net:8484/w/mobile/f/x", r)
        verif("http gardé tel quel", r[2] == "http://10.0.0.10:8480/w/mobile/f/x" and r[3] == "http://station.exemple.ts.net:8480/w/mobile/f/x", r)
    except ValueError:
        verif("absVlc évalué par node", False, o.stderr)
bloc = js[js.find("/* pwa-vlc-20261222 : résultat du contrôle"):js.find("`;", js.find("/* pwa-vlc-20261222 : résultat du contrôle"))]
verif("CSS ajouté : jetons de couleur seulement (aucune couleur en dur)", bloc and not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", bloc), bloc[:200])
verif("repli « Autres choix » sans calque qui avale les touchers (.plus::after neutralisé)", "details.plus::after{content:none}" in js)
verif("le contrôle précède l'ouverture : plus de lien vlc-x-callback direct dans les boutons VLC", 'data-t="vlc"' in js and "vlc-x-callback://x-callback-url/stream?url=${encodeURIComponent(absu" not in js)

# ---------------------------------------------------------------- 8. vue « Gardés » : une carte par série
print("8. vue « Gardés » (séries regroupées) et couleurs de versions.js")
os.environ["NOTES_DB"] = D + "/notes.db"
import notes  # noqa: E402
reg = [{"type": "episode", "etat": "sur_le_disque", "ids": {"tmdb_id": 1429, "saison": 1 + (k >= 25), "episode": k % 25 + 1, "sonarr_episode_id": 100 + k}} for k in range(30)]
reg.append(dict(reg[0]))   # doublon (recopie d'une meilleure version) : compté une fois
etat = {"registre": reg, "en_cours": [{"cle": "episode:999", "ids": {"tmdb_id": 1429}}], "file": [{"cle": "episode:998", "ids": {"tmdb_id": 1429}}]}
sg = notes._series_gardees(etat)
ta = {"seasons": [{"seasonNumber": 0, "statistics": {"episodeFileCount": 3}}] + [{"seasonNumber": n, "statistics": {"episodeFileCount": c}} for n, c in ((1, 25), (2, 12), (3, 22), (4, 30))]}
rs = notes._resume_serie(sg[1429], ta)
verif("30 épisodes copiés = une seule carte « 30 épisodes sur 89 · copie en cours »", rs["episodes"] == 30 and rs["episodes_total"] == 89 and rs["raison"].startswith("30 épisodes sur 89") and "copie en cours" in rs["raison"], rs["raison"])
verif("détail par saison (spéciaux exclus)", [(x["n"], x["gardes"], x["total"]) for x in rs["saisons"]] == [(1, 25, 25), (2, 5, 12), (3, 0, 22), (4, 0, 30)], rs["saisons"])
vj = open(os.path.join(ARGS.app, "versions.js"), encoding="utf-8").read()
verif("versions.js : plus de couleur de texte en dur (#000, #0b1a10)", "color:#000" not in vj and "#0b1a10" not in vj)

srv.shutdown()
shutil.rmtree(D, ignore_errors=True)
print("\n%d vérifications, %d en échec" % (OK + KO, KO))
sys.exit(1 if KO else 0)
