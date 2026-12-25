#!/usr/bin/env python3
"""liens-telephone-test.py (liens-tailscale-20261225) : aucun lien envoyé sur le téléphone par les scripts de la station ne garde l'adresse
de la maison (http://10.0.0.10:<port>, muette par Tailscale). Hors ligne : faux serveur ntfy local, rien n'est publié pour de vrai."""
import http.server, json, os, re, sys, threading

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
sys.dont_write_bytecode = True
import lib_commun as lc

OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = OK + bool(cond), KO + (not cond)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond else " : %s" % (detail,)))


NOM = lc.PWA_PUBLIC.rsplit(":", 1)[0]
verifier("page 8480 -> 8484 en HTTPS, ancre gardée", lc.lien_public("http://10.0.0.10:8480/#bilan") == NOM + ":8484/#bilan")
verifier("tableau 3010", lc.lien_public("http://10.0.0.10:3010/") == lc.lien_public("http://10.0.0.10:3010") == NOM + ":3010/")
for p in lc.PORTS_TAILSCALE:
    verifier("service %s : même port en HTTPS" % p, lc.lien_public("http://10.0.0.10:%s/a?b=1#c" % p) == "%s:%s/a?b=1#c" % (NOM, p))
for u in ("http://10.0.0.20:8080/", "http://10.0.0.10:8485/health", "http://10.0.0.10:78780/", "https://image.tmdb.org/x", NOM + ":8484/", ""):
    verifier("laissé tel quel : %s" % (u or "(vide)"), lc.lien_public(u) == u, lc.lien_public(u))
verifier("None -> vide", lc.lien_public(None) == "")
js = open(os.path.join(os.path.dirname(SCRIPTS), "config/homepage/custom.js"), encoding="utf-8").read()
ports_js = set(re.findall(r"(\d+): \d+", re.search(r"PORTS = \{(.*?)\}", js).group(1))) - {"8480", "8484", "3010"}
verifier("même liste de ports que le tableau (custom.js)", ports_js == set(lc.PORTS_TAILSCALE), ports_js ^ set(lc.PORTS_TAILSCALE))

RECUS = []


class Faux(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        corps = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8", "replace")
        j = json.loads(corps) if self.headers.get("Content-Type") == "application/json" else {}
        RECUS.append("%s %s" % (j.get("click") or self.headers.get("Click") or "", self.headers.get("Actions") or ""))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")


srv = http.server.HTTPServer(("127.0.0.1", 0), Faux)
threading.Thread(target=srv.serve_forever, daemon=True).start()
U = "http://127.0.0.1:%d/" % srv.server_port
lc.ntfy("Titre que rien ne reconnaît", "x", clic="http://10.0.0.10:8480/#a", url=U, jeton="faux", topic="media-essai", regrouper=False)
lc.ntfy("Santé des fichiers : 1", "x", clic="http://10.0.0.10:7878/", url=U, jeton="faux", topic="media-essai", regrouper=False, categorie="probleme")
srv.shutdown()
verifier("deux voies d'envoi (JSON et en-têtes) : lien présent et sans adresse de la maison",
         len(RECUS) == 2 and all(NOM in x and "10.0.0.10" not in x for x in RECUS), RECUS)
sh = open(SCRIPTS + "/seance-semaine.sh", encoding="utf-8").read()
verifier("séance de la semaine : adresse Tailscale donnée au conteneur", 'SEANCE_WEB="${SEANCE_WEB:-%s:8484/w/seance}"' % NOM in sh)
r = open(SCRIPTS + "/ntfy-relier.py", encoding="utf-8").read()
verifier("connexions des gestionnaires (ntfy-relier.py) : aucun lien de la maison", 'lien="http://10.0.0.10' not in r)
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
