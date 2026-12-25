#!/usr/bin/env python3
"""Rouge fabriqué, de bout en bout (fiabilite-disques-20261223, audit du 23/12 M7 : « un test rouge à 05:30 part sur le sujet de nuit sans
abonnement ; tout repose sur la reprise par le bilan du matin, jamais éprouvée avec un vrai rouge »).

Chaîne réelle, éléments factices seulement aux deux bouts :
  tout-lancer.py (vraie fonction lancer, avec une série qui échoue exprès et une qui passe)
  -> lib_commun.ntfy (vraie fonction) -> faux serveur ntfy local (HTTP sur 127.0.0.1, port libre, sujet stocké en mémoire)
  -> bilan-matin.py (vraies fonctions ntfy_messages, sante, composer) qui relit ce serveur et l'état des tests.
Vérifie : code 3 du lanceur, dernier.json avec le rouge, message publié sur le sujet de nuit pendant les heures calmes (pas sur le
téléphone), et le bilan du matin qui le reprend : point à regarder « tests en rouge (faux-rouge) » + « message de la nuit repris ».
Puis la même chose en journée : message sur le sujet habituel. Aucun service réel, rien écrit hors d'un dossier temporaire."""
import base64, datetime, http.server, importlib.util, json, os, re, socketserver, sys, tempfile, threading, time, types

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
sys.path.insert(0, SCRIPTS)
sys.dont_write_bytecode = True
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    if cond:
        OK += 1
        print("ok    " + nom)
    else:
        KO += 1
        print("ÉCHEC " + nom)


# ---------------------------------------------------------------- faux ntfy
MESSAGES = []


def dec(v):
    m = re.fullmatch(r"=\?UTF-8\?B\?(.*)\?=", v or "")
    return base64.b64decode(m.group(1)).decode() if m else (v or "")


class Ntfy(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        corps = self.rfile.read(n).decode("utf-8", "replace")
        parts = self.path.strip("/").split("/")
        if self.headers.get("Content-Type", "").startswith("application/json"):
            j = json.loads(corps)
            m = {"topic": j.get("topic"), "title": j.get("title"), "message": j.get("message"), "priority": j.get("priority"), "tags": j.get("tags") or []}
        else:
            m = {"topic": parts[0], "title": dec(self.headers.get("Title")), "message": corps, "priority": int(self.headers.get("Priority") or 3),
                 "tags": [t for t in dec(self.headers.get("Tags")).split(",") if t]}
        m.update({"event": "message", "id": "m%d" % len(MESSAGES), "time": int(time.time()), "sequence_id": parts[1] if len(parts) > 1 else None})
        MESSAGES.append(m)
        self.send_response(200); self.end_headers(); self.wfile.write(b"{}")

    def do_GET(self):
        sujets = self.path.strip("/").split("/")[0].split(",")
        lignes = "".join(json.dumps(m) + "\n" for m in MESSAGES if m["topic"] in sujets)
        self.send_response(200); self.end_headers(); self.wfile.write(lignes.encode())


srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Ntfy)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d" % srv.server_address[1]

# ---------------------------------------------------------------- vraies bibliothèques, branchées sur le faux ntfy
import lib_commun as lc
import nuit_calme
lc.FICHIERS_ENV = []                    # aucun vrai secret lu
os.environ["NTFY_TOKEN"], os.environ["NTFY_TOPIC"], os.environ["NUIT_CALME"] = "jeton-factice", "media", "1"
lc.NTFY_URL = URL + "/"


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


tmp = tempfile.mkdtemp(prefix="rouge-bout-en-bout-")
tl = charger("tout_lancer", os.path.join(ICI, "tout-lancer.py"))
tl.ETAT, tl.TRAVAIL, tl.RAPPORTS = tmp + "/etat", tmp + "/travail", tmp + "/rapports"
tl.secrets_reels = lambda: set()
tl.SERIES = [("faux-vert", [sys.executable, "-I", "-c", "print('ok')"], 30, False, "nuit"),
             ("faux-rouge", [sys.executable, "-I", "-c", "import sys; print('rouge fabriqué exprès'); sys.exit(1)"], 30, False, "nuit")]
bm = charger("bilan_matin", os.path.join(SCRIPTS, "bilan-matin.py"))
bm.NTFY_LOCAL = URL
lire_vrai = bm.lire_json
bm.lire_json = lambda f: lire_vrai(tl.ETAT + "/dernier.json") if f == "/var/lib/media-tests-nuit/dernier.json" else lire_vrai(f)

# ---------------------------------------------------------------- 1. passage de 05:30 (heures calmes)
nuit_calme.heures_calmes = lambda maintenant=None: True
debut = time.time() - 1
code = tl.lancer(False)
verifier("lanceur : code 3 (rouge)", code == 3)
d = json.load(open(tl.ETAT + "/dernier.json"))
verifier("dernier.json : le rouge est noté", d["rouges"] == ["faux-rouge"] and d["total"] == 2)
verifier("rapport écrit", any(f.endswith(".md") for f in os.listdir(tl.RAPPORTS)))
nuit = [m for m in MESSAGES if m["topic"] == nuit_calme.SUJET_NUIT]
verifier("message publié sur le sujet de nuit (pas sur le téléphone)", len(nuit) == 1 and not [m for m in MESSAGES if m["topic"] == "media"])
verifier("message : titre et série rouge", nuit and nuit[0]["title"].startswith("Tests de la nuit") and "faux-rouge" in nuit[0]["message"])
# bilan du matin : vraie lecture du (faux) ntfy, vraie lecture de l'état des tests, vraie composition
msgs = bm.ntfy_messages(debut, time.time() + 1)
verifier("bilan : relit le message de la nuit", len(msgs) == 1)
s = bm.sante(debut, time.time())
verifier("bilan : santé voit le rouge", s["tests"] and s["tests"][1] == 1 and s["tests"][2] == ["faux-rouge"])
# environnement-20261225 : la composition se fait sur une santé NEUTRE (seule la partie « tests » vient de la vraie lecture ci-dessus) ;
# sinon un vrai point de la station (unité media-* en échec, disque, sauvegarde…) passe devant le rouge fabriqué et l'essai rougit à tort
# (fausse alerte du 25/12 05:31 : media-greys-retrait était en échec de 04:02 à 06:10).
NEUTRE = {"sauvegarde_age_h": 1.0, "test_sauvegarde": "ok", "restaurations": [], "pool": (50, 1000.0), "trident": (50, 1000.0),
          "disques_veille": None, "controle": None, "preuve": None, "garde_espace": None, "liens_veille": None, "plafond_nuit": None,
          "box_absence": [], "unites_ko": [], "dv_perdu": None, "regles_qualite": None, "superviseur": None, "son_animation": None, "rattrapage": None,
          "erreurs_unites": None, "sonarr_memoire": None}
verifier("bilan : santé neutre complète (aucune clé nouvelle de sante() oubliée)", not (set(s) - set(NEUTRE) - {"tests"}))
b = bm.composer({"debut": debut, "fin": time.time(), "erreurs": [], "messages": msgs, "arr": None, "langue": {}, "sante": dict(NEUTRE, tests=s["tests"])})
verifier("bilan : « tests 1/2 » dans la ligne de santé", "tests 1/2" in b["texte"])
verifier("bilan : le point à regarder cite le test rouge", "tests en rouge (faux-rouge)" in (b["action"] or "") and "1 point à regarder" in b["titre"])
verifier("bilan : message de la nuit repris", "message de la nuit repris" in b["texte"])

# ---------------------------------------------------------------- 2. même rouge en journée : sujet habituel ; puis retour au vert
MESSAGES.clear()
nuit_calme.heures_calmes = lambda maintenant=None: False
verifier("journée : code 3", tl.lancer(False) == 3)
verifier("journée : sujet habituel", [m["topic"] for m in MESSAGES] == ["media"])
MESSAGES.clear()
tl.SERIES = tl.SERIES[:1]
verifier("retour au vert : code 0", tl.lancer(False) == 0)
verifier("retour au vert : un message « retour au vert »", len(MESSAGES) == 1 and "retour au vert" in MESSAGES[0]["title"].lower())

srv.shutdown()
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
