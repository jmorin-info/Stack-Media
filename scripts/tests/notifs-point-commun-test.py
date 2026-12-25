#!/usr/bin/env python3
"""notifs-point-commun-test.py (ia-autour-20261225, amélioration 1) : « aucun envoi ne contourne le point commun ».

Hors ligne, sans réseau, sans service : recherche STATIQUE des publications ntfy dans le code (scripts/, page config/demandes/app/, outils/),
hors archives et essais. Chaque publication trouvée doit être :
  - le point commun lui-même (scripts/lib_commun.py, ntfy()) ;
  - ou une EXCEPTION CONNUE de la liste ci-dessous, avec sa raison (filet de secours quand lib_commun échoue, conteneur qui ne peut pas
    importer lib_commun mais applique nuit_calme, etc.).
Une publication nouvelle et inconnue fait échouer l'essai. Les exceptions « à corriger » sont dites à chaque passage (ATTENTION), sans rougir.
Puis, avec un faux serveur ntfy local (127.0.0.1, port libre) :
  - rapatrier.notifier() passe par lib_commun.ntfy (politique : « Sur le disque » va au bilan, jamais sur le téléphone) ;
  - le sujet de nuit et le sujet d'essai portent l'en-tête X-UnifiedPush (aucun réveil vers ntfy.sh), le sujet du téléphone non ;
  - une vraie panne (« Échec : stack ») sonne encore sur le sujet du téléphone, sans cet en-tête.
"""
import http.server, json, os, re, sys, threading

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
PILE = os.path.dirname(SCRIPTS)
sys.path.insert(0, SCRIPTS)
sys.dont_write_bytecode = True
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    if cond:
        OK += 1
        print("ok    " + nom)
    else:
        KO += 1
        print("ÉCHEC " + nom + (" : %s" % detail if detail else ""))


# (fichier relatif, fonction ou « - » pour le niveau du fichier) -> (statut, raison). statut : « toléré » ou « à corriger (qui) ».
EXCEPTIONS = {
    ("scripts/lib_commun.py", "ntfy"): ("point commun", "le point d'envoi commun lui-même"),
    ("scripts/bilan-media.sh", "envoyer"): ("toléré", "filet de secours si lib_commun échoue ou si la politique est coupée (notifs-politique.off)"),
    ("scripts/media-notifier.sh", "-"): ("toléré", "filet de secours de TOUTES les unités si Python ou lib_commun échoue ; sinon lib_commun"),
    ("scripts/ssd-usure.sh", "-"): ("toléré", "usure du disque de la station : classe A, sonne de toute façon (règle usure-ssd)"),
    ("scripts/seance-semaine.py", "ntfy"): ("toléré", "tourne dans un conteneur sans lib_commun ; sujet choisi par lib_commun.sujet_externe() dans seance-semaine.sh"),
    ("config/trailers/app/serveur.py", "ntfy"): ("à corriger (jmorin : réglage du conteneur)", "« Bandes-annonces : resolution en echec » part en direct, priorité 4, sans heures calmes (conteneur sans lib_commun)"),
    ("config/demandes/app/serveur.py", "ntfy"): ("toléré", "envoi de la page (conteneur sans lib_commun) ; heures calmes et politique par nuit_calme dans ses appelants"),
}
# Publications de la page qui appellent l'envoi brut SANS nuit_calme : correctif prêt livré à l'agent de la page.
PAGE_SANS_CALME = {
    ("config/demandes/app/sorties.py", "_ntfy"): "plan/ia-autour-20261225/correctifs-page/sorties-heures-calmes.patch",
}
DOSSIERS = ("scripts", "config/demandes/app", "config/trailers/app", "config/stream/app", "outils")   # conteneurs trailers et stream : liens-tailscale-20261225
EXCLUS = re.compile(r"/(archives|tests|__pycache__)/|\.bak|\.orig")


def publications(rel, texte):
    """[(fonction, ligne)] des publications ntfy d'un fichier (heuristique ; une lecture « json?poll » n'en est pas une)."""
    out, fonction = [], "-"
    lignes = texte.splitlines()
    for i, l in enumerate(lignes):
        g = re.match(r"\s*def (\w+)\(", l) or re.match(r"\s*(?:function\s+)?(\w+)\s*\(\)\s*\{", l)
        if g:
            fonction = g.group(1)
        elif rel.endswith(".py") and re.match(r"\S", l) and not l.startswith(("#", "@", ")")):
            fonction = "-"
        bloc = " ".join(lignes[i:i + 3])
        if rel.endswith(".sh"):
            if re.search(r"\bcurl\b", l) and re.search(r"2586|\$\{?NTFY|\$\{?U\}?/\$\{?NTFY_TOPIC|ntfy", bloc, re.I) and re.search(r"\s(-d|--data|--data-binary)\b", bloc) \
                    and "/json?" not in bloc and not l.lstrip().startswith("#"):
                out.append((fonction, i + 1))
        else:
            if re.search(r"urllib\.request\.Request\(", l) and re.search(r"ntfy|2586", bloc, re.I) and not re.search(r"json\?poll|/json\?|/v1/health", bloc) \
                    and (re.search(r"data=|\.encode\(", bloc)):
                out.append((fonction, i + 1))
            elif re.search(r"\bhttp\(NTFY_URL", l):
                out.append((fonction, i + 1))
    return out


trouves = {}
for d in DOSSIERS:
    for racine, _, fichiers in os.walk(os.path.join(PILE, d)):
        for f in fichiers:
            p = os.path.join(racine, f)
            rel = os.path.relpath(p, PILE)
            if not f.endswith((".py", ".sh")) or EXCLUS.search("/" + rel):
                continue
            try:
                t = open(p, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            for fn, n in publications(rel, t):
                trouves.setdefault((rel, fn), []).append(n)

inconnues = {k: v for k, v in trouves.items() if k not in EXCEPTIONS}
print("Publications ntfy trouvées : %d endroit(s)" % len(trouves))
for k, v in sorted(trouves.items()):
    st = EXCEPTIONS.get(k, ("INCONNUE", "envoi direct hors du point commun"))
    print("  %-45s %-10s lignes %-12s %s : %s" % (k[0], k[1], ",".join(map(str, v)), st[0], st[1]))
verifier("le point commun est trouvé (l'heuristique voit bien les publications)", ("scripts/lib_commun.py", "ntfy") in trouves)
verifier("aucune publication directe inconnue (toute nouvelle doit passer par lib_commun.ntfy)", not inconnues, sorted(inconnues))
verifier("rapatrier.py ne publie plus en direct (notifier passe par lib_commun)", not any(k[0] == "scripts/rapatrier.py" for k in trouves))
src_r = open(os.path.join(SCRIPTS, "rapatrier.py"), encoding="utf-8").read()
verifier("rapatrier.notifier appelle lib_commun.ntfy", re.search(r"def notifier\(.*?\n(?:.*\n){0,25}?.*lib_commun\.ntfy\(", src_r) is not None)
for k, v in sorted(EXCEPTIONS.items()):
    if v[0].startswith("à corriger") and k in trouves:
        print("ATTENTION  %s (%s) : %s -> %s" % (k[0], k[1], v[1], v[0]))
# liens-tailscale-20261225 : les deux anciens envois directs passent par le point commun, et leurs titres sont classés hors du téléphone
import lib_commun as _lc
for _f, _t in (("garde-devnull.sh", "Réparé : /dev/null"), ("v1-13-noms-decypharr.sh", "Contrôle V1-13 (72 h)"), ("arr-ntfy-nuit.py", "Prowlarr - Health Check Failure"),
               ("retrait-unite-echue.sh", "media-essai-factice retirée")):
    _r = _lc.regle_de(_t)
    verifier("%s : « %s » jamais sur le téléphone, de jour comme de nuit" % (_f, _t), _r and set(_r[2:]) <= {"bilan", "journal"}, _r)
for _f in ("garde-devnull.sh", "v1-13-noms-decypharr.sh"):
    _s = open(os.path.join(SCRIPTS, _f), encoding="utf-8").read()
    verifier("%s passe par lib_commun, aucun envoi direct" % _f, "lib_commun.py" in _s and "2586" not in _s and "NTFY_TOKEN" not in _s)
verifier("Prowlarr suivi par la bascule des sujets (arr-ntfy-nuit.py)", '"PROWLARR_API_KEY"' in open(os.path.join(SCRIPTS, "arr-ntfy-nuit.py"), encoding="utf-8").read())
# Page : envoi brut sans nuit_calme
for (rel, fn), patch in PAGE_SANS_CALME.items():
    t = open(os.path.join(PILE, rel), encoding="utf-8").read()
    g = re.search(r"\ndef %s\(.*?(?=\ndef |\Z)" % fn, t, re.S)
    corps = g.group(0) if g else ""
    if "nuit_calme" in corps or "sujet_page" in corps:
        verifier("%s %s applique les heures calmes (correctif posé)" % (rel, fn), True)
    else:
        print("ATTENTION  %s (%s) : envoi sans heures calmes ; correctif prêt : %s (agent de la page)" % (rel, fn, patch))
        verifier("correctif prêt présent pour %s" % rel, os.path.exists(os.path.join(PILE, patch)))

# ---------------------------------------------------------------- essais avec un faux serveur ntfy local
RECUS = []


class Faux(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        corps = self.rfile.read(n).decode("utf-8", "replace")
        sujet = self.path.strip("/").split("/")[0]
        if self.headers.get("Content-Type") == "application/json":
            try:
                sujet = json.loads(corps).get("topic") or sujet
            except ValueError:
                pass
        RECUS.append({"sujet": sujet, "up": self.headers.get("X-UnifiedPush"), "titre": self.headers.get("Title") or "", "prio": self.headers.get("Priority")})
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def do_GET(self):                                  # lectures des récents (doublons) : rien
        self.send_response(200)
        self.end_headers()


srv = http.server.HTTPServer(("127.0.0.1", 0), Faux)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/" % srv.server_port
os.environ["NOTIFS_POLITIQUE"] = "force"              # politique appliquée contre ce faux serveur
os.environ["NUIT_CALME"] = "0"                        # journée : résultat indépendant de l'heure du passage
import lib_commun as lc

lc.en_essai = lambda titre="": ""                     # le banc d'essai serait sinon détourné vers media-essai (on veut voir la vraie décision)
lc.sujets_adresses = lambda fiche=None, titre=None, sujet_commun=None: {sujet_commun or "media"}
lc._recents = lambda *a, **k: []
import importlib.util
spec = importlib.util.spec_from_file_location("rapatrier_essai", os.path.join(SCRIPTS, "rapatrier.py"))
R = importlib.util.module_from_spec(spec)
sys.argv = [os.path.join(SCRIPTS, "rapatrier.py")]
spec.loader.exec_module(R)
R.APPLIQUER, R.NTFY = True, URL.rstrip("/")
R.sec = lambda cle: {"NTFY_TOKEN": "faux-jeton", "NTFY_TOPIC": "media"}.get(cle, "")
R.log = lambda *a: None
R.notifier("Sur le disque : Film d'essai (2020)", "Copie identique à l'octet.", 3, "floppy_disk")
verifier("« Sur le disque » (rapatrier) : sujet du bilan, pas le téléphone", [x["sujet"] for x in RECUS] == [lc.SUJET_BILAN], RECUS)
verifier("« Sur le disque » : en-tête sans réveil (aucun appel vers ntfy.sh)", RECUS and RECUS[-1]["up"] == "1", RECUS)
RECUS.clear()
R.notifier("Garder sur le disque : Radarr injoignable", "La copie est gardée.", 4, "warning")
verifier("« Garder sur le disque » en échec : bilan aussi (classe B de la politique), jamais une sonnerie", [x["sujet"] for x in RECUS] == [lc.SUJET_BILAN], RECUS)
RECUS.clear()
lc.ntfy("Échec : stack", "La pile est arrêtée.", priorite=4, url=URL, jeton="faux-jeton", regrouper=False)
verifier("vraie panne (« Échec : stack ») : sujet du téléphone, priorité haute, réveil gardé", RECUS and RECUS[-1]["sujet"] == "media" and RECUS[-1]["up"] is None
         and int(RECUS[-1]["prio"] or 0) >= 4, RECUS)
RECUS.clear()
lc.ntfy("Essai quelconque", "x", url=URL, jeton="faux-jeton", topic=lc.SUJET_ESSAI, regrouper=False)
verifier("sujet d'essai : sans réveil", RECUS and RECUS[-1]["up"] == "1", RECUS)
RECUS.clear()
lc.ntfy("Un titre inconnu", "x", url=URL, jeton="faux-jeton", topic=lc.SUJET_BILAN, regrouper=False, categorie=None)
lc.ntfy("Un titre inconnu", "x", url=URL, jeton="faux-jeton", topic=lc.SUJET_BILAN, regrouper=False, categorie="nuit")
verifier("sujet de nuit : sans réveil par les deux chemins de publication (JSON et en-têtes)", len(RECUS) == 2 and all(x["up"] == "1" for x in RECUS), RECUS)
verifier("entetes_sans_reveil : rien pour les sujets du téléphone", lc.entetes_sans_reveil("media") == {} and lc.entetes_sans_reveil("media-parent") == {})
srv.shutdown()
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
