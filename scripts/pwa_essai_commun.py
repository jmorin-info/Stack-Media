# -*- coding: utf-8 -*-
"""pwa_essai_commun.py : garde-fous communs des essais de navigateur de la page « Mes demandes » (pwa-qualite-20261223).

RÈGLE : service worker BLOQUÉ, LISTE BLANCHE des lectures qui peuvent atteindre le vrai serveur ; TOUT le reste est simulé ou bloqué :
- toute méthode autre que GET (POST, PUT, DELETE, PATCH) est simulée (seule exception : /w/profil, qui ne pose qu'un cookie) ;
- les GET qui déclenchent une action ou lisent la box côté serveur sont simulés : /w/tv*, /a/tv/*, /w/reprendre, /w/ma-liste (favoris Kodi),
  /w/vus/etat (bibliothèque Kodi), /w/versions (recherche chez les indexeurs), /w/regarder (lien de streaming), /w/mobile/verifier (lecture
  du fichier), /w/nouveautes, /w/quota, /w/assistant*, /w/bande-annonce, /w/ba/ ; /w/options?verifier=1 part sans « verifier » ;
- les fichiers (/w/mobile/f|m|st|hls, /w/flux/) et tout hôte autre que la page et image.tmdb.org sont BLOQUÉS ; une requête vers la box Kodi
  (10.0.0.20, secours 10.0.0.21) ou la TV (10.0.0.30) est bloquée ET comptée comme faute.
Chaque requête est journalisée dans un Journal (reelles, simulees, bloquees, fautes). Un essai doit appeler Journal.controle() à la fin.
Vérification côté serveur : capture_debut() / capture_fin() (tcpdump sur br-media : paquets de media-demandes vers la box ou la TV) et
journaux_serveur(depuis) (lignes POST / PUT / DELETE de media-demandes et transferts de media-porte pendant l'essai)."""
import threading, json, os, re, subprocess, time, urllib.parse, urllib.request

UA_IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
UA_IPAD = "Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
HAUT = {360: 780, 390: 844, 820: 1180, 1180: 820, 1366: 900, 1440: 900}
INTERDITS = ("10.0.0.20", "10.0.0.21", "10.0.0.30")
DATA = "/srv/media-stack/config/demandes/data"

# lectures autorisées vers le vrai serveur (chemins exacts) ; tout ce qui n'est pas ici est simulé ou bloqué
LECTURES = {"/", "/index.html", "/manifest.webmanifest", "/sw.js", "/w/demandes", "/w/mediatheque", "/w/sante", "/w/serie/episodes", "/w/ce-soir", "/w/meme-realisateur", "/w/versions-ici", "/w/ensemble", "/w/mes-disques", "/w/accueil", "/w/notifications", "/w/nuit", "/w/push/etat", "/w/gouts", "/w/gouts/sujets", "/w/meme-saga", "/w/sorties", "/w/vitrine", "/w/vue", "/w/fiche", "/w/chercher", "/w/calendrier",
            "/w/sagas", "/w/bilan", "/w/menage", "/w/options", "/w/fichiers", "/w/collections", "/w/collection", "/w/retro", "/w/integrite",
            "/w/pour-toi", "/w/a-noter", "/w/note", "/w/gardes-supprimes", "/w/vus/notes", "/w/vus/masques", "/w/garder-local/etat",
            "/w/profils", "/w/tv/profil", "/w/recap", "/w/medias/index", "/w/top-maison", "/w/une", "/w/home-cinema", "/w/regarder/versions", "/w/arte", "/w/a-choisir", "/w/retour", "/w/vient-de-sortir", "/w/intel/pourquoi", "/w/intel/suite", "/w/intel/etat", "/w/intel/journal", "/w/facon", "/w/serie/saisons", "/w/foyer/suivis", "/w/foyer/semaine", "/w/mobile/info", "/w/mobile/saison", "/w/mobile/diagnostic", "/w/profil", "/w/seance.json", "/health"}
STATIQUE = re.compile(r"^/([a-z_]+\.js|apple-touch-icon[\w-]*\.png|icon-[\w-]+\.png|splash/[\dx]+\.png)$")
MEDIAS = re.compile(r"^/w/(recap/ba/\d{1,9}\.mp4|medias/logo/(movie|tv)/\d{1,9}\.png|arte/image/(\d{6}-\d{3}-[A-Z]|RC-\d{6})\.jpg|img/[a-z]+-\d+(-logo|-affiche-(185|342))?\.webp)$")   # pwa-suite-20261224 : bandes-annonces et logos LOCAUX (lecture de fichiers)
BLOQUES = re.compile(r"^/(w/mobile/(f|m|st|hls)/|w/flux/|w/mobile/hls)")


JOURNAUX = []


class Journal:
    def __init__(self):
        JOURNAUX.append(self)
        self.reelles, self.simulees, self.bloquees, self.fautes, self.ecritures_reelles = [], [], [], [], []

    def controle(self):
        """-> liste des écarts (vide = conforme)."""
        e = ["requête vers un hôte interdit : " + x for x in self.fautes]
        e += ["écriture partie vers le vrai serveur : " + x for x in self.ecritures_reelles]
        return e


def _vitrine_cartes(base, n=6):
    try:
        d = json.load(urllib.request.urlopen(urllib.request.Request(base + "/w/vitrine", headers={"X-Essai-Navigateur": "1"}), timeout=20))
    except Exception:
        return []
    out = []
    if not isinstance(d, dict):
        return out
    # pwa-suite-20261224 : /w/vitrine renvoie pour_toi / dispo / bientot (listes de cartes) ; anciennes formes sections / rangees gardées
    listes = [s.get("items") or [] for s in (d.get("sections") or d.get("rangees") or []) if isinstance(s, dict)]
    listes += [d.get(k) or [] for k in ("pour_toi", "dispo", "bientot") if isinstance(d.get(k), list)]
    for l in listes:
        for c in l:
            if isinstance(c, dict) and c.get("tmdb") and c.get("poster") and c not in out:
                out.append(c)
    return out[:n]


ETAT_VU_FILM = {"ok": True, "kodi": True, "connu": True, "attente": [], "terminees": [], "menage": "Rien n'est supprimé (simulé).", "film": {"etat": "nonvu", "pct": 0}}


def etat_vu(q):
    if q.get("type") == "movie":
        return dict(ETAT_VU_FILM, type="movie", tmdb=int(q.get("tmdb") or 0))
    sa = {str(s): {"vus": 2 if s == 1 else 0, "total": 10, "episodes": {str(e): ({"etat": "vu", "pct": 100, "vu_le": "20/12"} if s == 1 and e <= 2 else
          {"etat": "encours", "pct": 40, "reste_min": 25} if s == 1 and e == 3 else {"etat": "nonvu", "pct": 0}) for e in range(1, 30)}} for s in range(0, 12)}
    return {"ok": True, "type": "tv", "tmdb": int(q.get("tmdb") or 0), "kodi": True, "connu": True, "attente": [], "terminees": [], "menage": "Rien n'est supprimé (simulé).",
            "saisons": sa, "serie": {"vus": 2, "total": 62, "prochain": {"s": 1, "e": 3, "titre": "", "pct": 40, "entame": True}}}


VERSIONS = lambda q: {"ok": True, "etat": "pret", "cle": "%s:%s:%s:%s" % (q.get("type"), q.get("tmdb"), q.get("s", 0), q.get("e", 0)), "garder": False,
                      "nb": 3, "nb_cache": 2, "versions": [
                          {"id": "v1", "titre": "4K Remux · Dolby Vision · TrueHD Atmos", "taille": 65e9, "taille_txt": "65,0 Go", "langues": "VF + VO", "cache": "oui",
                           "actuelle": True, "recommandee": True, "debit": "60 Mb/s", "groupe": "ESSAI", "nom": "Essai.2160p.Remux"},
                          {"id": "v2", "titre": "4K WEB · HDR10 · E-AC3", "taille": 18e9, "taille_txt": "18,0 Go", "langues": "VO (anglais)", "cache": "oui",
                           "debit": "20 Mb/s", "groupe": "ESSAI", "nom": "Essai.2160p.WEB"},
                          {"id": "v3", "titre": "1080p BluRay · DTS", "taille": 12e9, "taille_txt": "12,0 Go", "langues": "VF + VO", "cache": "non",
                           "debit": "12 Mb/s", "groupe": "ESSAI", "nom": "Essai.1080p.BluRay"}]}

VERIFIER = {"ok": True, "possible": True, "taille_txt": "12,0 Go", "debit_fichier": "12 Mb/s", "debit_client": "~80 Mb/s", "lien": "vlc-x-callback://x-callback-url/stream?url=about%3Ablank",
            "infuse": "infuse://x-callback-url/play?url=about%3Ablank", "message": "Simulé (essai pwa-qualite) : rien n'est lu."}


def faux_corps(p, q, meth, cartes):
    """Réponse simulée plausible pour une route non autorisée."""
    if p == "/w/vus/etat":
        return etat_vu(q)
    if p == "/w/ma-liste":
        return {"items": [dict(c, source="web", dans_liste=True, ajoute=int(time.time())) for c in cartes[:4]], "maj": int(time.time())}
    if p == "/w/reprendre":
        return {"items": [], "kodi": True}
    if p in ("/w/tv/etat", "/w/tv/riche"):
        return {"ok": True, "joignable": True, "lecture": None, "kodi": True}
    if p == "/w/tv/lg":
        return {"ok": True, "etat": "eteinte", "message": "Simulé."}
    if p == "/w/versions" and meth == "GET":
        return VERSIONS(q)
    if p == "/w/mobile/verifier":
        return VERIFIER
    if p == "/w/regarder":
        return {"ok": False, "message": "Simulé (essai pwa-qualite) : aucun lien de streaming n'est créé."}
    if p == "/w/noter":
        return {"ok": True, "message": "Simulé.", "note": {"etoiles": 4}}
    if p.startswith("/w/assistant"):
        return {"ok": True, "texte": "Réponse simulée (essai).", "reponse": "Réponse simulée (essai).", "items": []}
    if p in ("/w/nouveautes", "/w/quota"):
        return {}
    return {"ok": True, "message": "Simulé (essai pwa-qualite).", "items": []}


def installer(contexte, journal, base="http://127.0.0.1:8480", lent=None, panne=None):
    """Pose l'aiguilleur sur TOUT le contexte. lent : {chemin: ms} (délai simulé) ; panne : {chemin: code} ou {'*': code} (erreur simulée)."""
    hote = urllib.parse.urlsplit(base).netloc
    cartes = _vitrine_cartes(base)

    def h(route):
        rq = route.request
        u = urllib.parse.urlsplit(rq.url)
        p, meth = u.path, rq.method
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if u.hostname in INTERDITS:
            journal.fautes.append(meth + " " + rq.url[:120])
            return route.abort()
        if u.netloc != hote:
            if u.hostname in ("image.tmdb.org", "artworks.thetvdb.com") and meth == "GET":   # images publiques (affiches) : lecture seule
                return route.continue_()
            journal.bloquees.append(meth + " " + rq.url[:120])
            return route.abort()
        if BLOQUES.match(p):
            journal.bloquees.append(meth + " " + p)
            return route.abort()
        if panne and (p in panne or ("*" in panne and p.startswith("/w/"))):
            journal.simulees.append("PANNE " + meth + " " + p)
            if (panne.get(p) or panne.get("*")) == "horsligne":
                return route.abort("internetdisconnected")
            return route.fulfill(status=int(panne.get(p) or panne.get("*")), content_type="application/json", body=json.dumps({"ok": False, "erreur": "simulée"}))
        if lent and p in lent:
            time.sleep(lent[p] / 1000.0)
        autorise = meth == "GET" and (p in LECTURES or STATIQUE.match(p) or MEDIAS.match(p))
        if p == "/w/profil":
            autorise = True     # ne pose qu'un cookie de profil
        if autorise:
            if p == "/w/options" and q.get("verifier") == "1":   # vérification de disponibilité (indexeurs) : retirée
                q.pop("verifier")
                journal.reelles.append("GET " + p + " (sans verifier)")
                return route.continue_(url=urllib.parse.urlunsplit((u.scheme, u.netloc, p, urllib.parse.urlencode(q), "")))
            journal.reelles.append(meth + " " + p)
            return route.continue_()
        journal.simulees.append(meth + " " + p)
        if meth == "GET" and p.startswith("/w/ba/"):
            return route.fulfill(status=404, body="")
        return route.fulfill(status=200, content_type="application/json", body=json.dumps(faux_corps(p, q, meth, cartes)))

    contexte.route("**/*", h)

    def surveiller(rq):   # filet : si une écriture passait malgré tout (aiguilleur contourné), elle serait vue ici
        u = urllib.parse.urlsplit(rq.url)
        if u.hostname in INTERDITS and not any(rq.url[:60] in f for f in journal.fautes):
            journal.fautes.append("(vue) " + rq.method + " " + rq.url[:120])
    contexte.on("request", surveiller)
    return cartes


def nouveau_contexte(nav, moteur, largeur, theme="sombre", journal=None, base="http://127.0.0.1:8480", profil="parent", **kw_aig):
    hauteur = HAUT.get(largeur, 900)
    kw = dict(viewport={"width": largeur, "height": hauteur}, locale="fr-FR", timezone_id="Europe/Paris")
    if largeur < 700:
        kw.update(device_scale_factor=2 if moteur == "webkit" else 3, user_agent=UA_IOS, has_touch=True)
        if moteur == "chromium":
            kw["is_mobile"] = True
    elif largeur < 1300:
        kw.update(has_touch=True, user_agent=UA_IPAD, device_scale_factor=2)
    # pwa-qualite-20261223 : X-Essai-Navigateur : pour ces requêtes, l'ouverture d'une fiche ne lance aucune vérification d'indexeur
    # et ne marque pas le titre « vu récemment » (les lectures Kodi du serveur restent, comme pour toute page affichée)
    # accept_downloads=False : un téléchargement éventuel est annulé tout de suite (Playwright n'intercepte pas les téléchargements)
    c = nav.new_context(service_workers="block", accept_downloads=False, extra_http_headers={"X-Essai-Navigateur": "1"}, **kw)
    # 23/12 11:11 : un toucher sur « Fichier original dans Safari » (lien <a download>) a été servi pour de vrai (l'aiguilleur ne voit pas les
    # téléchargements) et a écrit une ligne « lecture » dans le journal de VLC (retirée). Désormais : tout lien vers un fichier, un flux ou un
    # schéma d'application est arrêté dans la page, avant le navigateur, et noté dans window.__liensArretes.
    c.add_init_script("""(()=>{window.__liensArretes=[];const R=/^\\/(w\\/mobile\\/(f|m|st|hls)\\/|w\\/flux\\/|w\\/mobile\\/hls)/;
      const arreter=(ev)=>{const a=ev.target&&ev.target.closest&&ev.target.closest('a[href]');if(!a)return;let u;try{u=new URL(a.getAttribute('href'),location.href)}catch(e){return}
        if(u.origin!==location.origin||R.test(u.pathname)||a.hasAttribute('download')){ev.preventDefault();window.__liensArretes.push(a.getAttribute('href').slice(0,80))}};
      addEventListener('click',arreter,true);addEventListener('auxclick',arreter,true)})()""")
    c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil');"
                      "localStorage.setItem('profil','%s');localStorage.setItem('qui','%s');localStorage.setItem('theme','%s');localStorage.removeItem('filtres')}catch(e){}" % (profil, profil, theme))   # pwa-suite-20261224 : profil du foyer choisi (sinon « Qui regarde ? » couvre la page)
    # confirm / alert / prompt : refusés automatiquement (un « Annuler » ne déclenche rien) ; window.open et schémas d'applis neutralisés
    c.add_init_script("window.confirm=()=>false;window.alert=()=>{};window.prompt=()=>null;window.open=()=>null;"
                      "window.__navs=[];try{const d=Object.getOwnPropertyDescriptor(Location.prototype,'href');}catch(e){}")
    j = journal if journal is not None else Journal()
    installer(c, j, base, **kw_aig)
    return c, j


def verifier_simulation(pg):
    """Arrêt immédiat si le service worker contrôle la page (il contournerait l'aiguilleur)."""
    if pg.evaluate("()=>!!(navigator.serviceWorker&&navigator.serviceWorker.controller)"):
        raise SystemExit("ARRÊT : un service worker contrôle la page : simulation non garantie")


# ------------------------------------------------------------------ preuves côté serveur
# Méthodes JSON-RPC de Kodi en LECTURE (le serveur lit la bibliothèque pour afficher une fiche, comme pour toute page affichée)
LECTURE_KODI = re.compile(r"^(VideoLibrary\.Get|Player\.Get|Application\.GetProperties|Files\.GetDirectory|Favourites\.GetFavourites|"
                          r"JSONRPC\.(Ping|Version)|XBMC\.GetInfo|GUI\.GetProperties|Addons\.Get|Profiles\.GetCurrentProfile)")
# pwa-design-20261223b : Profiles.GetCurrentProfile (nom du profil Kodi actif) est une lecture, déjà dans LECTURE_SEULE de tv.py et
# telecommande.py ; l'onglet TV de la page l'appelle avec Player.GetActivePlayers (garde du 23/12 21:53, faux « hors lecture »).


def capture_debut(fichier):
    """tcpdump sur br-media : paquets de media-demandes (et de media-porte) vers la box ou la TV. Seuls l'heure, la destination et la méthode
    JSON-RPC sont gardés (jamais le contenu : la requête porte l'en-tête d'authentification de Kodi)."""
    ips = []
    for nom in ("media-demandes", "media-porte"):
        try:
            ips.append(subprocess.run(["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", nom],
                                      capture_output=True, text=True, timeout=10).stdout.strip())
        except Exception:
            pass
    ips = [x for x in ips if x]
    filtre = "(%s) and (%s)" % (" or ".join("src host " + x for x in ips), " or ".join("dst host " + x for x in INTERDITS))
    try:
        proc = subprocess.Popen(["tcpdump", "-i", "br-media", "-nn", "-l", "-A", "-s", "0", filtre], stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, errors="replace")
    except Exception:
        return None
    sortie = open(fichier, "w")
    proc._pq = {"paquets": 0, "lignes": [], "sortie": sortie}

    def lire():
        dst, heure = "", ""
        for ligne in proc.stdout:
            m = re.match(r"^(\d\d:\d\d:\d\d)\.\d+ IP [\d.]+ > ([\d.]+)\.\d+:", ligne)
            if m:
                heure, dst = m.group(1), m.group(2)
                proc._pq["paquets"] += 1
                if dst == "10.0.0.30":   # TV LG : tout paquet compte
                    x = "%s %s TV" % (heure, dst); proc._pq["lignes"].append(x); sortie.write(x + "\n"); sortie.flush()
                continue
            # première méthode « Espace.Méthode » de la requête (« method » sert aussi au tri : {"sort": {"method": "lastplayed"}})
            for meth in re.findall(r'"method"\s*:\s*"([A-Za-z]+\.[A-Za-z]+)"', ligne)[:1]:
                x = "%s %s %s" % (heure, dst, meth); proc._pq["lignes"].append(x); sortie.write(x + "\n"); sortie.flush()
    threading.Thread(target=lire, daemon=True).start()
    return proc


def capture_fin(proc, fichier):
    """-> {"paquets": n, "appels": ["HH:MM:SS ip méthode", …], "hors_lecture": [appels qui ne sont pas des lectures, ou vers la TV]}"""
    if proc is None:
        return None
    time.sleep(1)
    proc.terminate()
    try:
        proc.wait(5)
    except Exception:
        proc.kill()
    time.sleep(0.5)
    d = proc._pq
    d["sortie"].close()
    appels = list(d["lignes"])
    hors = [x for x in appels if x.endswith(" TV") or not LECTURE_KODI.match(x.split(" ", 2)[2])]
    # pwa-suite-20261224 : la notification « Disponible » affichée sur la box (GUI.ShowNotification) suit un webhook de Radarr / Sonarr (une
    # vraie arrivée, pas l'essai) : expliquée si le serveur a reçu un webhook dans les 10 s qui précèdent.
    expliques = []
    if any(x.endswith(" GUI.ShowNotification") for x in hors):
        try:
            r = subprocess.run(["docker", "logs", "--since", "2h", "media-demandes"], capture_output=True, text=True, timeout=30)
            hooks = [time.mktime(time.strptime(l[:19], "%Y-%m-%d %H:%M:%S")) for l in (r.stdout + r.stderr).splitlines()
                     if re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d POST /webhook ", l)]
            jour = time.strftime("%Y-%m-%d ")
            for x in hors:
                if x.endswith(" GUI.ShowNotification"):
                    t = time.mktime(time.strptime(jour + x.split(" ", 1)[0][:8], "%Y-%m-%d %H:%M:%S"))
                    if any(0 <= t - h <= 10 for h in hooks):
                        expliques.append(x)
        except Exception:
            expliques = []
    hors = [x for x in hors if x not in expliques]
    return {"paquets": d["paquets"], "appels": appels[:200], "methodes": sorted(set(x.split(" ", 2)[2] for x in appels)), "hors_lecture": hors,
            "notifications_arrivee": expliques}


def journaux_serveur(depuis):
    """Lignes d'écriture vues par le serveur depuis l'instant `depuis` (epoch) : POST/PUT/DELETE de media-demandes (hors webhooks Radarr/Sonarr
    et /api de la TV), transferts de fichiers de media-porte, nouvelles lignes des journaux d'écriture (notes, vus, TV LG, IA TV)."""
    t = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(depuis))
    out = {}
    try:
        d = subprocess.run(["docker", "logs", "--since", t, "media-demandes"], capture_output=True, text=True, timeout=30)
        lignes = (d.stdout + d.stderr).splitlines()
        out["demandes_ecritures"] = [x for x in lignes if re.search(r" (POST|PUT|DELETE|PATCH) /(w|a)\b", x) and "/w/profil" not in x]
        out["demandes_post_tous"] = [x for x in lignes if re.search(r" (POST|PUT|DELETE|PATCH) ", x)]
        out["demandes_get_w"] = sum(1 for x in lignes if " GET /w " in x)
        out["essai_get_w"] = sum(1 for j in JOURNAUX for x in j.reelles if x.startswith("GET /w/"))   # même nombre = aucun autre client pendant l'essai
        # le journal du serveur n'écrit que « POST /w » : les POST /w/profil de l'essai (cookie de profil, rien d'enregistré) sont décomptés ;
        # le reste (autre client, ou écriture passée malgré l'aiguilleur) est signalé
        out["essai_post_profil"] = sum(1 for j in JOURNAUX for x in j.reelles if x.startswith("POST /w/profil"))
        # pwa-suite-20261224 : le serveur marque « autre-client » une écriture qui n'a pas l'en-tête des essais (toutes les requêtes de l'essai
        # le portent) : jmorin qui se sert de la page pendant l'essai. Elles sont listées à part, pas comptées comme écriture de l'essai.
        out["autres_clients"] = [x for x in out["demandes_ecritures"] if x.rstrip().endswith(" autre-client")]
        propres = [x for x in out["demandes_ecritures"] if not x.rstrip().endswith(" autre-client")]
        out["ecritures_non_expliquees"] = max(0, len(propres) - out["essai_post_profil"])
    except Exception as e:
        out["erreur_demandes"] = str(e)
    try:
        d = subprocess.run(["docker", "logs", "--since", t, "media-porte"], capture_output=True, text=True, timeout=30)
        out["porte_fichiers"] = [x for x in (d.stdout + d.stderr).splitlines() if "fichier" in x]
    except Exception as e:
        out["erreur_porte"] = str(e)
    modifies = []
    for racine, _, fichiers in os.walk(DATA):
        for f in fichiers:
            ch = os.path.join(racine, f)
            if any(k in ch for k in ("/ma-liste.json", "/notes.db", "/vus.db", "/vus-signal", "/tv-lg/demandes", "/ia-tv.log", "/versions/journal",
                                     "/rapatriement/demandes", "/mobile/file", "/mobile/lectures", "/versions/file", "/tv-lg/demandes")):   # pas les états publiés par la station
                try:
                    if os.path.getmtime(ch) >= depuis:
                        modifies.append(ch.replace(DATA + "/", ""))
                except OSError:
                    pass
    out["donnees_modifiees"] = sorted(modifies)
    if modifies and out.get("autres_clients") and not out.get("ecritures_non_expliquees"):
        # pwa-suite-20261224 : écritures d'un autre client seulement (marquées par le serveur) : les fichiers changés sont les siens
        out["donnees_autre_client"], out["donnees_modifiees"] = out["donnees_modifiees"], []
    return out
