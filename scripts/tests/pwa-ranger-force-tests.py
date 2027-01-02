#!/usr/bin/env python3
"""bouton-ranger-20270102 : « Ranger quand même », partie page (ranger_force.py, ranger_force.js, POST /w/ranger-force). HORS RÉSEAU : copie de
l'application dans un espace réseau privé, faux Radarr local, dossier temporaire, titres inventés.
Option --navigateur DOSSIER (à lancer avec un Python qui a playwright) : touche le bouton dans Chromium (390 px) et garde les captures."""
import hashlib, hmac, http.client, http.server, json, os, re, shutil, signal, socket, subprocess, sys, tempfile, threading, time
RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP = os.path.join(RACINE, "config", "demandes", "app")
if not os.environ.get("PWA_RANGER_ISOLE"):
    os.execvpe("unshare", ["unshare", "--net", "--", "/bin/sh", "-c", 'ip link set lo up && exec "$@"', "sh", sys.executable, "-I",
                           os.path.abspath(__file__)] + sys.argv[1:], dict(os.environ, PWA_RANGER_ISOLE="1"))
if [n for _, n in socket.if_nameindex() if n != "lo"]:
    sys.exit("espace réseau privé introuvable : arrêt (aucun essai lancé)")
NAV = sys.argv[sys.argv.index("--navigateur") + 1] if "--navigateur" in sys.argv else None
OK = KO = 0
SECRET, D = "s" * 40, tempfile.mkdtemp(prefix="pwa-ranger-")
DATA, RF = D + "/data", D + "/data/ranger-force"
DEM, ETA = RF + "/demandes", RF + "/etats"
CLE, CLE2 = "a" * 24, "b" * 24
ELEMENT = "Phare.des.Brumes.2031.2160p.DCP.SDR-X"
sys.path.insert(0, APP)
import ranger_force
RF_L = ranger_force.lisible


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:500]) if detail != "" and not cond else ""), flush=True)
    OK, KO = OK + bool(cond), KO + (not cond)


def film(i, titre, **p):
    return dict({"id": i, "title": titre, "originalTitle": titre, "year": 2031, "tmdbId": 9000 + i, "hasFile": False, "monitored": True, "isAvailable": False,
                 "path": D + "/data/library/movies/" + titre, "added": "2026-01-01T10:00:00Z", "images": [], "genres": [], "overview": "Essai."}, **p)


class Radarr(http.server.BaseHTTPRequestHandler):
    films = [film(1, "Phare des Brumes"), film(2, "Ombres sur Valrance"), film(3, "Ancien Oublié")]

    def do_GET(self):
        c = self.path.split("?")[0]
        v = self.films if c.endswith("/movie") else {"records": [], "totalRecords": 0} if c.endswith("/queue") else []
        if "/sonarr/" in c and c.endswith("/movie"):
            v = []
        b = json.dumps(v).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


def req(meth, chemin, corps=None, entetes=None):
    h = {"Host": "127.0.0.1:8080", "X-Requested-With": "demandes", "Content-Type": "application/json"}
    h.update(entetes or {})
    c = http.client.HTTPConnection("127.0.0.1", 8080, timeout=30)
    try:
        c.request(meth, chemin, body=None if corps is None else json.dumps(corps).encode(), headers=h)
        r = c.getresponse()
        t = r.read().decode("utf-8", "replace")
        try:
            return r.status, json.loads(t)
        except ValueError:
            return r.status, {"brut": t}
    finally:
        c.close()


def post(cle, entetes=None, **plus):
    return req("POST", "/w/ranger-force", dict({"cle": cle}, **plus), entetes)


def demandes(entetes=None):
    time.sleep(2.2)
    r = req("GET", "/w/demandes", entetes=entetes)[1]
    L = r if isinstance(r, list) else r.get("demandes") or []
    return {x.get("titre"): x for x in L}


def fich():
    return sorted(os.listdir(DEM))


def etat(ident, et, cle=CLE, maj=None, **p):
    with open("%s/%s.json" % (ETA, ident), "w") as f:
        json.dump(dict({"id": ident, "cle": cle, "etat": et, "raison": "", "maj": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(maj))}, **p), f)


P = None
try:
    for s in ("mobile", "rapatriement", "library/movies", "library/tv", "seance"):
        os.makedirs(os.path.join(DATA, s))
    shutil.copytree(APP, D + "/app", ignore=shutil.ignore_patterns("__pycache__"))
    S = http.server.ThreadingHTTPServer(("127.0.0.1", 7000), Radarr)
    threading.Thread(target=S.serve_forever, daemon=True).start()
    ferme = "http://127.0.0.1:9"
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "TZ")}
    env.update({"DEMANDES_SECRET": SECRET, "DEMANDES_API_TOKEN": "j" * 40, "DEMANDES_WEBHOOK_USER": "webhook", "DEMANDES_WEBHOOK_PASSWORD": "w" * 20,
                "MEDIA_WEB_USER": "essai", "MEDIA_WEB_PASSWORD": "essai-mdp", "DEMANDES_ETAT": DATA + "/etat.db", "DISPO_ETAT": DATA + "/dispo.db",
                "DISPO_SOURCES_ACCUEIL": DATA + "/sources-accueil.json", "GOUTS_ETAT": DATA + "/gouts.db", "GOUTS_REGLAGES": DATA + "/gouts-reglages.json",
                "GARDER_DIR": DATA + "/rapatriement", "REPERES_DATA": DATA, "NOTES_DB": DATA + "/notes.db", "MOBILE_DATA": DATA + "/mobile",
                "SEANCE_DIR": DATA + "/seance", "BIBLIOTHEQUE": DATA + "/library", "ARTE_DONNEES": DATA + "/arte",
                "RADARR_URL": "http://127.0.0.1:7000", "RADARR_API_KEY": "x", "SONARR_URL": "http://127.0.0.1:7000/sonarr", "SONARR_API_KEY": "x",
                "OMBI_URL": ferme, "PROWLARR_URL": ferme, "PROWLARR_API_KEY": "x", "STREAM_URL": ferme, "STREAM_API_TOKEN": "x", "TRAILERS_URL": ferme,
                "TRAILERS_TOKEN": "x", "MOBILE_FLUX_URL": ferme, "MOBILE_TOKEN": "x", "NTFY_URL": ferme, "ALLDEBRID_URL": ferme, "ALLDEBRID_API_KEY": "x",
                "KODI_HOTES": "127.0.0.2", "KODI_PORT": "9", "ASSISTANT_SOCK": D + "/absent.sock", "ASSISTANT_CA_CRT": D + "/absent.crt",
                "TLS_CRT": D + "/absent.crt", "TLS_KEY": D + "/absent.key", "BIBLIO_FOND": "0", "SORTIES_FOND": "0", "DISPO_NUIT": "99:99",
                "DISPO_RECH_FOND": "0", "PYTHONDONTWRITEBYTECODE": "1", "DEMANDES_RANGER_FORCE": RF})
    jf = open(D + "/serveur.log", "w")
    P = subprocess.Popen([sys.executable, "-I", D + "/app/serveur.py"], env=env, stdout=jf, stderr=subprocess.STDOUT, cwd=D)
    for _ in range(300):
        try:
            socket.create_connection(("127.0.0.1", 8080), timeout=0.2).close()
            break
        except OSError:
            if P.poll() is not None:
                raise SystemExit("serveur à l'essai non démarré :\n" + open(D + "/serveur.log").read()[-3000:])
            time.sleep(0.1)

    print("Unité pas installée")
    st, r = post(CLE)
    verifier("POST refusé, rien créé", st == 200 and r.get("ok") is False and not os.path.exists(RF), (st, r))
    verifier("films anciens absents des demandes, comme avant", demandes() == {}, demandes())

    print("Unité installée")
    os.makedirs(DEM)
    os.makedirs(ETA)
    with open(RF + "/propositions.json", "w") as f:
        json.dump({"genere": "x", "films": [{"cle": CLE, "radarr_id": 1, "titre": "Phare des Brumes", "element": ELEMENT, "motifs": ["sortie", "source"]},
                                            {"cle": CLE2, "radarr_id": 2, "titre": "Ombres sur Valrance", "element": "Ombres.2031.1080p-Y", "motifs": ["sortie"]}]}, f)
    L = demandes()
    i = (L.get("Phare des Brumes") or {}).get("ranger_force") or {}
    verifier("fichier décrit en mots, jamais par son nom", RF_L("Film.2026.2160p.DCP.SDR.AC3.H265-GRP") == "4K · copie numérique de cinéma" and RF_L("Film 2026 MULTi 1080p WEB-DL HDTS-GRP") == "1080p · copie d'écran de cinéma · version web · plusieurs langues"
             and RF_L("Camille.2031-X") == RF_L("") == "son nom ne dit rien de la qualité" and "element" not in i, (i, RF_L("Film 2026 MULTi 1080p WEB-DL HDTS-GRP")))
    verifier("demande : bouton, fichier et motifs", i.get("bouton") is True and i.get("fichier") == RF_L(ELEMENT) and i.get("motifs") == ["sortie", "source"], L)
    verifier("film sans proposition : toujours absent", "Ancien Oublié" not in L)
    cookie = {"Cookie": "dprofil=enfants." + hmac.new(SECRET.encode(), b"profil|enfants", hashlib.sha256).hexdigest()[:32]}
    verifier("profil Enfants : aucune trace dans ses demandes", ELEMENT not in json.dumps(demandes(cookie)))
    for nom, a, k in (("cookie Enfants", cookie, {}), ("X-Profil Enfants", {"X-Profil": "enfants"}, {}), ("corps Enfants", None, {"profil": "enfants"})):
        st, r = post(CLE, a, **k)
        verifier(nom + " : refusé, rien d'écrit", r.get("ok") is False and not fich(), (st, r))
    verifier("sans X-Requested-With : 403", post(CLE, {"X-Requested-With": ""})[0] == 403 and not fich())
    verifier("Origin étrangère : 403", post(CLE, {"Origin": "http://exemple.invalid"})[0] == 403 and not fich())
    for m in ("../../etc", "", None, 12, ["a"], "A" * 24):
        verifier("clé mal formée %r : 400" % (m,), post(m)[0] == 400 and not fich())
    verifier("clé inconnue : refusée", post("c" * 24)[1].get("refuse") is True and not fich())
    st, r = post(CLE)
    F = fich()
    doc = json.load(open(DEM + "/" + F[0])) if len(F) == 1 else {}
    verifier("appui : UNE demande {id, cle}", r.get("ok") is True and doc == {"id": F[0][:-5] if F else "", "cle": CLE}, (r, F, doc))
    verifier("appui : réponse sans bouton, « Rangement demandé »", r.get("ranger", {}).get("bouton") is False and r["ranger"]["libelle"] == "Rangement demandé", r)
    verifier("deuxième appui : déjà demandé, rien d'écrit", post(CLE)[1].get("deja") is True and fich() == F)
    ident = F[0][:-5]
    os.unlink(DEM + "/" + F[0])
    etat(ident, "en_cours")
    verifier("en cours : pas de bouton", demandes()["Phare des Brumes"]["ranger_force"]["bouton"] is False)
    etat(ident, "en_cours", maj=time.time() - 3600)
    verifier("en cours depuis une heure : nouvel essai possible", demandes()["Phare des Brumes"]["ranger_force"]["bouton"] is True)
    etat(ident, "refus", raison="Ce fichier n'est pas reconnu comme ce film.")
    i = demandes()["Phare des Brumes"]["ranger_force"]
    verifier("refus : raison dite, nouvel essai possible", i["bouton"] is True and "pas reconnu" in i["raison"], i)
    os.unlink("%s/%s.json" % (ETA, ident))

    page = req("GET", "/")[1].get("brut", "")
    m = re.search(r'paquet_suite\.js\?v=[0-9a-f]+', page)
    verifier("ranger_force.js servi dans le second paquet", m and "rangerHtml=function" in req("GET", "/" + m.group(0))[1].get("brut", ""))
    js = open(APP + "/ranger_force.js", encoding="utf-8").read()
    verifier("tutoiement, aucune boîte du navigateur", not re.search(r"\b(vous|votre|vos)\b|(?<![\w.])(alert|confirm|prompt)\(", js, re.I))

    if NAV:
        from playwright.sync_api import sync_playwright
        os.makedirs(NAV, exist_ok=True)
        with sync_playwright() as pw:
            b = pw.chromium.launch(args=["--no-sandbox"])
            for theme in ("dark", "light"):
                for x in fich():
                    os.unlink(DEM + "/" + x)
                time.sleep(2.2)
                pg = b.new_page(viewport={"width": 390, "height": 844}, color_scheme=theme, service_workers="block")
                errs = []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                pg.goto("http://127.0.0.1:8080/#demandes")
                pg.wait_for_timeout(3000)
                if pg.get_by_text("Qui regarde").is_visible():
                    pg.mouse.click(141, 410)
                    pg.wait_for_timeout(1500)
                    pg.goto("http://127.0.0.1:8080/?r=1#demandes")
                    pg.wait_for_timeout(4000)
                pg.screenshot(path="%s/%s-0-liste.png" % (NAV, theme))
                # ranger-dans-fiche-20270102 : même bloc dans la fiche du film (/w/fiche simulée : pas de TMDb hors ligne), une seule fois ; rien sur un autre film
                for tm, nb in ((9001, 1), (9003, 0)):
                    pg.route("**/w/fiche?*", lambda ro, rq, tm=tm: ro.fulfill(json={"type": "movie", "tmdb": tm, "titre": "Phare des Brumes", "annee": 2031, "code": "cinema", "badge": "Au cinéma",
                                                                         "resume": "Un gardien de phare voit revenir un navire perdu.", "sorties": {}, "qualite": []}))
                    pg.evaluate("tm=>ouvrirFiche({type:'movie',tmdb:tm,titre:'Phare des Brumes'})", tm)
                    pg.wait_for_timeout(1800)
                    n = pg.locator("#fiche [data-rf-b]")
                    verifier("navigateur %s : fiche du film %d : %d bouton" % (theme, tm, nb), n.count() == nb, n.count())
                    if nb:
                        pg.screenshot(path="%s/%s-3-fiche.png" % (NAV, theme))
                        q = n.bounding_box()
                        verifier("navigateur %s : fiche : bouton visible sans défiler, 44 px" % theme, q and q["height"] >= 44 and q["y"] + q["height"] < 844, q)
                        n.click()
                        pg.locator(".d-conf-ok").click(timeout=8000)
                        pg.locator("#fiche >> text=Rangement demandé").first.wait_for(timeout=8000)
                        pg.screenshot(path="%s/%s-4-fiche-demande.png" % (NAV, theme))
                        verifier("navigateur %s : fiche : une demande déposée, plus de bouton" % theme, len(fich()) == 1 and n.count() == 0)
                    pg.unroute("**/w/fiche?*")
                    pg.evaluate("document.querySelector('#fiche').close()")
                for x in fich():
                    os.unlink(DEM + "/" + x)
                time.sleep(2.2)
                pg.goto("http://127.0.0.1:8080/?r=2#demandes")
                pg.wait_for_timeout(3000)
                pg.locator('[data-dem-ouvrir][aria-label*="Phare"]').first.click(timeout=8000)
                pg.wait_for_timeout(1500)
                pg.screenshot(path="%s/%s-1-feuille.png" % (NAV, theme))
                bt = pg.locator("[data-rf-b]")
                bt.wait_for(state="visible", timeout=8000)
                pg.wait_for_timeout(500)
                pg.screenshot(path="%s/%s-1-feuille.png" % (NAV, theme))
                h = bt.bounding_box()["height"]
                verifier("navigateur %s : bouton touchable (%d px)" % (theme, h), h >= 44)
                verifier("navigateur %s : rien ne déborde" % theme, pg.evaluate("document.querySelector('.d-dem-feuille').scrollWidth<=document.querySelector('.d-dem-feuille').clientWidth+1"))
                bt.click()
                pg.locator(".d-conf-ok").click(timeout=8000) if not fich() else None
                pg.locator("text=Rangement demandé").first.wait_for(timeout=8000)
                pg.wait_for_timeout(400)
                pg.screenshot(path="%s/%s-2-demande.png" % (NAV, theme))
                verifier("navigateur %s : une demande déposée, plus de bouton" % theme, len(fich()) == 1 and pg.locator("[data-rf-b]").count() == 0)
                verifier("navigateur %s : aucune erreur de script" % theme, not errs, errs)
                pg.close()
            b.close()
    jf.flush()
    verifier("journal du serveur : aucune trace Python", "Traceback" not in open(D + "/serveur.log").read(), open(D + "/serveur.log").read()[-1500:])
finally:
    if P:
        P.send_signal(signal.SIGTERM)
        try:
            P.wait(5)
        except subprocess.TimeoutExpired:
            P.kill()
    shutil.rmtree(D, ignore_errors=True)
print("\n%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
