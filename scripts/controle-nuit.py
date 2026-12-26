#!/usr/bin/env python3
"""controle-nuit.py : contrôle de bout en bout de la pile média, chaque nuit (registre-20261219). LECTURE SEULE.
Appelé par scripts/controle-nuit.sh (modes --simuler | --appliquer | --retour | --installer).

Chaîne contrôlée sans rien déclencher : demande (Ombi, media-demandes) -> recherche (Prowlarr, indexeurs, Radarr/Sonarr) ->
cache AllDebrid (Decypharr, montage debrid, media-stream) -> import (files d'attente Radarr/Sonarr) -> fiche Kodi (file V1-08,
rattrapage) -> lecture possible (lecture de 64 Kio d'un fichier du pool, d'un lien AllDebrid et du Trident ; Samba ; box joignable).
Plus : pages web 200, adresses servies par Tailscale (HTTPS), routes à jeton 401 sans jeton, espace disque, budgets des indexeurs (24 h), unités systemd, conteneurs,
propriétaire des fichiers du Trident.
JAMAIS : aucune demande créée, aucune recherche d'indexeur, aucune lecture lancée sur la box, aucune écriture sur Kodi ou dans les *arr.
Sortie : /var/lib/media-controle/dernier.json (--appliquer) ; un seul message ntfy s'il y a au moins une anomalie (--appliquer) ;
tableau « Tout va bien / À voir » sur Homepage (scripts/homepage-etat.py)."""
import base64, datetime, glob, json, os, random, re, socket, sqlite3, subprocess, sys, time, urllib.error, urllib.request

PILE = "/srv/media-stack"
ETAT = "/var/lib/media-controle"
sys.path.insert(0, PILE + "/scripts/qualite")


def env(f):
    d = {}
    try:
        for l in open(f, encoding="utf-8"):
            if "=" in l and not l.startswith("#"):
                k, v = l.rstrip("\n").split("=", 1)
                d[k] = v
    except OSError:
        pass
    return d


A, DM = env(PILE + "/secrets/apps.env"), env(PILE + "/secrets/demandes.env")
R = []   # (groupe, nom, ok, detail, grave)


def note(groupe, nom, ok, detail="", grave=True):
    R.append({"groupe": groupe, "nom": nom, "ok": bool(ok), "detail": str(detail)[:200], "grave": grave})


def http(url, entetes=None, methode="GET", corps=None, delai=10):
    """-> (code, corps) ; code 0 si injoignable."""
    try:
        r = urllib.request.Request(url, method=methode, headers=entetes or {}, data=corps)
        with urllib.request.urlopen(r, timeout=delai) as f:
            return f.status, f.read(400000)
    except urllib.error.HTTPError as e:
        return e.code, b""
    except (urllib.error.URLError, OSError, ValueError):
        return 0, b""


def jget(url, entetes=None, delai=15):
    c, b = http(url, entetes, delai=delai)
    try:
        return c, json.loads(b) if b else None
    except ValueError:
        return c, None


def sh(*a, delai=20):
    try:
        return subprocess.run(a, capture_output=True, text=True, timeout=delai).stdout
    except Exception:
        return ""


ARR = {"radarr": ("http://127.0.0.1:7878/api/v3", A.get("RADARR_API_KEY", "")), "sonarr": ("http://127.0.0.1:8989/api/v3", A.get("SONARR_API_KEY", "")),
       "prowlarr": ("http://127.0.0.1:9696/api/v1", A.get("PROWLARR_API_KEY", ""))}


def arr(app, chemin):
    base, cle = ARR[app]
    return jget(base + chemin, {"X-Api-Key": cle})


# ---------------------------------------------------------------- 1. pages web et routes à jeton
def pages():
    for nom, url in (("Mes demandes 8480", "http://127.0.0.1:8480/health"), ("media-porte 8480 (lectures téléphone)", "http://127.0.0.1:8480/__porte/sante"),   # pwa-flux-20261223
                     ("media-stream 8481", "http://127.0.0.1:8481/health"),
                     ("Bandes-annonces 8485", "http://127.0.0.1:8485/health"), ("Ombi 3579", "http://127.0.0.1:3579/"),
                     ("Homepage 3010", "http://127.0.0.1:3010/"), ("ntfy 2586", "http://127.0.0.1:2586/v1/health"),
                     ("Radarr", "http://127.0.0.1:7878/ping"), ("Sonarr", "http://127.0.0.1:8989/ping"), ("Prowlarr", "http://127.0.0.1:9696/ping"),
                     ("Bazarr", "http://127.0.0.1:6767/"), ("Decypharr", "http://127.0.0.1:8282/")):
        c, _ = http(url, delai=15)
        note("Pages", nom, c == 200, "HTTP %s" % (c or "injoignable"))
    for nom, url, m in (("/api/demandes", "http://127.0.0.1:8480/api/demandes", "GET"), ("/api/options", "http://127.0.0.1:8480/api/options?type=movie&tmdb=1", "GET"),
                        ("/api/telecharger", "http://127.0.0.1:8480/api/telecharger", "POST"),
                        ("media-stream /stream", "http://127.0.0.1:8481/stream?tmdb=1&type=movie", "GET"), ("media-stream /cache", "http://127.0.0.1:8481/cache?tmdb=1&type=movie", "GET")):
        c, _ = http(url, methode=m, corps=b"{}" if m == "POST" else None, entetes={"Content-Type": "application/json"} if m == "POST" else None)
        note("Sécurité", "%s sans jeton" % nom, c == 401, "HTTP %s (attendu 401)" % (c or "injoignable"))


# ---------------------------------------------------------------- 2. chaîne demande -> recherche -> cache -> import -> Kodi -> lecture
def chaine():
    # recherche : indexeurs Prowlarr actifs, pas désactivés pour échecs
    c, idx = arr("prowlarr", "/indexer")
    _, st = arr("prowlarr", "/indexerstatus")
    if c == 200 and isinstance(idx, list):
        actifs = [i["name"] for i in idx if i.get("enable")]
        coupes = {s.get("indexerId"): s.get("disabledTill") for s in st or []}
        hs = [i["name"] for i in idx if i.get("id") in coupes]
        note("Chaîne", "Indexeurs (Prowlarr)", len(actifs) >= 2 and not hs, "%d actifs%s" % (len(actifs), (" ; en pause pour échecs : " + ", ".join(hs)) if hs else ""))
    else:
        note("Chaîne", "Indexeurs (Prowlarr)", False, "API injoignable")
    for app in ("radarr", "sonarr"):
        c, h = arr(app, "/health")
        if c != 200:
            note("Chaîne", "Santé %s" % app.capitalize(), False, "API injoignable")
            continue
        err = [x.get("source") + " : " + (x.get("message") or "")[:80] for x in h or [] if x.get("type") == "error"]
        warn = [x.get("source") for x in h or [] if x.get("type") == "warning"]
        note("Chaîne", "Santé %s" % app.capitalize(), not err, "; ".join(err) or ("avertissements : " + ", ".join(warn) if warn else "aucune alerte"), grave=True)
        # import : éléments bloqués dans la file depuis plus de 6 h
        c, q = arr(app, "/queue?pageSize=200")
        bloques = []
        for r in (q or {}).get("records", []) if c == 200 else []:
            if r.get("trackedDownloadState") in ("importBlocked", "importFailed", "failedPending") or r.get("trackedDownloadStatus") == "error":
                ajout = r.get("added") or ""
                if ajout and ajout < (datetime.datetime.utcnow() - datetime.timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M"):
                    bloques.append((r.get("title") or "?")[:50])
        note("Chaîne", "Imports %s" % app.capitalize(), not bloques, ("bloqués > 6 h : " + ", ".join(bloques[:4])) if bloques else "rien de bloqué")
    # cache AllDebrid : montage, Decypharr, media-stream
    mnt = "/srv/media/debrid"
    try:
        ok = os.path.ismount(mnt) or bool(os.listdir(mnt))
        n = len(os.listdir(mnt))
    except OSError as e:
        ok, n = False, type(e).__name__
    note("Chaîne", "Montage AllDebrid", ok, "%s entrées à la racine" % n if ok else "absent ou illisible (%s)" % n)
    tok = DM.get("STREAM_API_TOKEN", "")
    c, d = jget("http://127.0.0.1:8481/health")
    note("Chaîne", "media-stream (lecture de secours)", c == 200, "HTTP %s" % (c or "injoignable"))
    # dispo : vérifications de la nuit (aucune recherche ici : simple lecture de l'état)
    c, d = jget("http://127.0.0.1:8480/api/dispo/etat", {"Authorization": "Bearer " + DM.get("DEMANDES_API_TOKEN", "")})
    note("Chaîne", "Vérifications de disponibilité", c == 200 and (d or {}).get("verifications", 0) > 0,
         "%s vérifications en base, %s titres disponibles, %s req/h" % ((d or {}).get("verifications"), (d or {}).get("dispo"), (d or {}).get("recherches_heure")) if c == 200 else "API injoignable", grave=False)
    # fiche Kodi : file V1-08 en souffrance, rattrapage
    vieux = []
    for f in (PILE + "/config/demandes/data/biblio-file.jsonl", PILE + "/config/demandes/data/biblio-signalements.jsonl"):
        try:
            if os.path.getsize(f) > 0 and time.time() - os.path.getmtime(f) > 6 * 3600:
                vieux.append(os.path.basename(f))
        except OSError:
            pass
    note("Chaîne", "File de la bibliothèque Kodi (V1-08)", not vieux, ("non traitée depuis > 6 h : " + ", ".join(vieux)) if vieux else "à jour")
    # echecs-unites-20261222 : le rapport du script (sauvegardes/kodi-rattrapage/AAAAMMJJ.json, une ligne par passage) d'abord ; depuis
    # 10-journal-sobre.conf (LogLevelMax=notice) le journal ne garde plus ses lignes d'information : il ne servait plus qu'un passage périmé.
    dernier = None
    for f in sorted(glob.glob(PILE + "/sauvegardes/kodi-rattrapage/*.json"))[-2:]:
        try:
            for l in open(f, encoding="utf-8"):
                if l.strip():
                    dernier = json.loads(l)
        except (OSError, ValueError):
            pass
    try:
        age = time.time() - time.mktime(time.strptime(dernier["date"], "%Y-%m-%d %H:%M:%S")) if dernier else None
    except (KeyError, TypeError, ValueError):
        age = None
    if age is not None and age < 36 * 3600:
        manq = dernier.get("manquants") or []
        note("Chaîne", "Rattrapage Kodi (06:10)", not manq, "%d imports Arr en %g h ; %d absents de Kodi%s (passage du %s)" % (
            dernier.get("imports", 0), dernier.get("heures", 24), len(manq),
            (" : " + ", ".join(str(x.get("titre", "?")) for x in manq[:3])) if manq else "", dernier["date"][5:16]), grave=False)
    else:
        r = sh("journalctl", "-u", "media-kodi-rattrapage", "--since", "36 hours ago", "--no-pager", "-o", "cat")
        lignes = [l for l in r.splitlines() if "absent" in l.lower() and not l.startswith(("Finished", "Starting"))]
        m = re.search(r"(\d+) absents?", lignes[-1]) if lignes else None
        note("Chaîne", "Rattrapage Kodi (06:10)", not (m and int(m.group(1)) > 0), (lignes[-1][:150] if lignes else "pas de passage relevé sur 36 h"), grave=False)
    # lecture possible : 64 Kio d'un fichier réel (pool, lien AllDebrid, Trident)
    def lire_un(motif, nom):
        fs = [f for f in glob.glob(motif) if os.path.splitext(f)[1].lower() in (".mkv", ".mp4", ".avi", ".m4v", ".webm")]
        if not fs:
            note("Lecture", nom, False, "aucun fichier trouvé")
            return
        f = random.choice(fs)
        if os.path.islink(f):   # liens AllDebrid : cible écrite avec le chemin des conteneurs (/mnt/debrid) -> /srv/media/debrid sur l'hôte
            c = os.readlink(f)
            f = "/srv/media/debrid" + c[len("/mnt/debrid"):] if c.startswith("/mnt/debrid") else f
            nom += " (lien AllDebrid)"
        t0 = time.time()
        try:
            with open(f, "rb") as x:
                n = len(x.read(65536))
            note("Lecture", nom, n > 0, "64 Kio lus en %.1f s" % (time.time() - t0))
        except OSError as e:
            note("Lecture", nom, False, "%s sur %s" % (type(e).__name__, os.path.basename(os.path.dirname(f))[:60]))
    lire_un("/srv/media/library/movies/*/*", "Fichier du pool ou lien AllDebrid (films)")
    lire_un("/srv/media/library/tv/*/*/*", "Épisode de la médiathèque")
    lire_un("/srv/media/trident/Films/*/*", "Fichier du Trident")
    s = socket.socket()
    s.settimeout(5)
    try:
        s.connect(("10.0.0.10", 445))
        note("Lecture", "Partage Samba (445)", True, "port ouvert")
    except OSError:
        note("Lecture", "Partage Samba (445)", False, "port fermé")
    finally:
        s.close()
    # box : joignable en lecture seule (JSONRPC.Ping), jamais de commande
    auth = "Basic " + base64.b64encode(("%s:%s" % (DM.get("KODI_USER", ""), DM.get("KODI_PASSWORD", ""))).encode()).decode()
    c, b = http("http://10.0.0.20:8080/jsonrpc", {"Content-Type": "application/json", "Authorization": auth}, "POST",
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "JSONRPC.Ping"}).encode(), delai=6)
    note("Lecture", "Box Kodi joignable", c == 200 and b"pong" in b, "répond" if c == 200 else "injoignable (Wi-Fi, ou box en panne)", grave=False)


# ---------------------------------------------------------------- 3. environnement
def environnement():
    # socle-20261224 (constat 5) : seuils lus dans config/seuils-espace.json. Pool : alerte sous 10 % libres (inchangé : 90 % utilisés).
    # Trident : avant « 99 % utilisés » (environ 220 Go, APRÈS tous les arrêts des tâches) ; maintenant anomalie sous arret_go (300 Go : les
    # tâches qui écrivent sur le Trident sont arrêtées) et « à voir » sous alerte_go (400 Go : avant les arrêts).
    sys.path.insert(0, PILE + "/scripts")
    import seuils_espace
    S = seuils_espace.lire()
    for nom, chemin, seuil in (("Pool (médiathèque)", "/srv/media/library", 100 - S["pool"]["alerte_libre_pct"]), ("Trident", "/srv/media/trident", None), ("Système /", "/", 90)):
        try:
            st = os.statvfs(chemin)
            pc = 100 - st.f_bavail * 100 / st.f_blocks
            libre = st.f_bavail * st.f_frsize / 1e9
            if seuil is None:
                arret, alerte = S["trident"]["arret_go"], S["trident"]["alerte_go"]
                det = "%.0f %% utilisés, %.0f Go libres (alerte %d Go, arrêt des tâches %d Go)" % (pc, libre, alerte, arret)
                if libre < arret:
                    note("Environnement", "Espace %s" % nom, False, det + " : tâches d'écriture arrêtées")
                else:
                    note("Environnement", "Espace %s" % nom, libre >= alerte, det, grave=False)   # sous l alerte : « à voir »
            else:
                note("Environnement", "Espace %s" % nom, pc < seuil, "%.0f %% utilisés, %.0f Go libres (seuil %d %%)" % (pc, libre, seuil))
        except OSError:
            note("Environnement", "Espace %s" % nom, False, "non monté")
    ko = sh("systemctl", "list-units", "media-*", "prive-*", "--state=failed", "--no-legend", "--plain").split()
    ko = [u for u in ko if u.endswith((".service", ".timer", ".mount", ".path"))]
    note("Environnement", "Unités systemd media-*", not ko, ", ".join(ko) or "aucune en échec")
    lignes = sh("docker", "ps", "-a", "--filter", "name=media-", "--format", "{{.Names}}|{{.Status}}").splitlines()
    mal = [l.split("|")[0] + " (" + l.split("|")[1][:30] + ")" for l in lignes if "|" in l and ("unhealthy" in l or "Restarting" in l or "Exited" in l)]
    note("Environnement", "Conteneurs", bool(lignes) and not mal, ", ".join(mal) or "%d en marche" % len(lignes))
    # Trident rebranché (ou remonté) APRÈS le démarrage des conteneurs : leur bind (rprivate) reste sur l'ancien dossier vide ou le montage mort.
    # Hôte non vide mais conteneur vide = radarr sonarr bazarr samba demandes à recréer (résilience-20261219).
    if os.path.ismount("/srv/media/trident"):
        try:
            hote = len(os.listdir("/srv/media/trident/Films"))
        except OSError:
            hote = -1
        cont = sh("docker", "exec", "media-radarr", "sh", "-c", "ls -A /data/trident/films 2>&1 | wc -l").strip()
        ok_t = hote >= 0 and cont.isdigit() and (int(cont) > 0 or hote == 0)
        note("Environnement", "Conteneurs voient le Trident", ok_t,
             "radarr voit %s entrée(s) pour %s sur l'hôte : recréer radarr sonarr bazarr samba demandes (docker compose -p media up -d --force-recreate radarr sonarr bazarr samba demandes)" % (cont, hote) if not ok_t else "vu par radarr (%s entrées)" % cont)
    n = sh("find", "/srv/media/trident/Séries", "/srv/media/trident/Films", "-maxdepth", "4", "!", "-user", "media", "-print", delai=120).count("\n")
    note("Environnement", "Fichiers du Trident appartenant à media", n == 0, "%d entrée(s) d'un autre propriétaire (Sonarr/Radarr ne pourront pas les modifier)" % n if n else "tous à media", grave=False)
    # verrous (REVUE-CODE I-5) : tenus depuis plus de 60 min ou périmés
    sys.path.insert(0, PILE + "/scripts")
    import verrous
    for v in ("KODI-VERROU", "DEMANDES-VERROU"):
        e = verrous.examiner(PILE + "/" + v)
        note("Environnement", v, not e or (not e["perime"] and e["age_s"] < 3600),
             "libre" if not e else "%s depuis %d min%s" % (e["texte"][:60], e["age_s"] // 60, " (PÉRIMÉ)" if e["perime"] else ""))
    # budgets : requêtes Prowlarr par heure et par indexeur privé sur 24 h
    try:
        import qualite_lib as q
        con = sqlite3.connect("file:%s?mode=ro" % q.PROWLARR_DB, uri=True, timeout=10)
        rows = con.execute("SELECT IndexerId, strftime('%Y-%m-%d %H', Date), count(*) FROM History WHERE EventType IN (2, 3) "
                           "AND Date > strftime('%Y-%m-%d %H:%M:%S', 'now', '-24 hours') GROUP BY 1, 2").fetchall()
        con.close()
        pire = {}
        for i, h, nb in rows:
            if i in q.INDEXEURS_LIMITES:
                n_ = q.INDEXEURS_LIMITES[i]
                if nb > pire.get(n_, (0, ""))[0]:
                    pire[n_] = (nb, h)
        depasse = {k: v for k, v in pire.items() if v[0] > q.BUDGET_INTERACTIF}
        note("Environnement", "Budgets des indexeurs (24 h)", not depasse,
             "pire heure : " + ", ".join("%s %d req (%sh UTC)" % (k, v[0], v[1][-2:]) for k, v in sorted(pire.items())) + " ; plafonds fond %d, total %d" % (q.BUDGET_FOND, q.BUDGET_INTERACTIF))
    except Exception as e:
        note("Environnement", "Budgets des indexeurs (24 h)", False, "lecture impossible (%s)" % type(e).__name__, grave=False)
    notifications_refusees()


SEUIL_429 = 5           # environnement-20261225 (audit F8) : au-delà, « à voir » (jamais une anomalie : le message reste dans ntfy local)


def notifications_refusees(texte=None):
    """environnement-20261225 (audit F8) : refus « HTTP 429 Too Many Requests » du relais public des notifications vers l'iPhone sur 24 h,
    comptés dans le journal du conteneur media-ntfy (lecture seule). « à voir » au-delà de SEUIL_429 ; `texte` : essai hors ligne."""
    if texte is None:
        o = subprocess.run(["docker", "logs", "--since", "24h", "media-ntfy"], capture_output=True, text=True, timeout=60)
        if o.returncode != 0:
            note("Environnement", "Notifications refusées par le relais (24 h)", False, "journal de media-ntfy illisible", grave=False)
            return None
        texte = o.stdout + o.stderr
    lignes = [l for l in texte.splitlines() if "429 Too Many Requests" in l]
    n = len(lignes)
    der = lignes[-1][:16] if lignes else ""
    note("Environnement", "Notifications refusées par le relais (24 h)", n <= SEUIL_429,
         ("%d refus 429 (dernier %s) : moins de messages par jour, ou regrouper davantage" % (n, der)) if n else "aucun refus 429",
         grave=False)
    return n


# ---------------------------------------------------------------- 3 bis. adresses servies par Tailscale (liens-tailscale-20261225)
PORTS_DU_TELEPHONE = {"8484": "la page", "3010": "le tableau", "2586": "les notifications"}   # liens envoyés sur le téléphone : toujours servis


def _tailscale(*a):
    """-> (code, sortie) de « tailscale … » (lecture seule) ; code 127 si le programme manque."""
    try:
        o = subprocess.run(["tailscale"] + list(a), capture_output=True, text=True, timeout=20)
        return o.returncode, o.stdout
    except FileNotFoundError:
        return 127, ""
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def _sonder_adresse(schema, hote, port, ip, chemin):
    """-> code HTTP (0 : aucune réponse ou certificat refusé). Le nom est donné à curl (--resolve) : la station ne résout pas son propre nom."""
    o = sh("curl", "-s", "-o", "/dev/null", "-m", "8", "-w", "%{http_code}", "--resolve", "%s:%s:%s" % (hote, port, ip),
           "%s://%s:%s%s" % (schema, hote, port, chemin), delai=15).strip()
    return int(o) if o.isdigit() else 0


def adresses_tailscale(tailscale=_tailscale, sonder=_sonder_adresse, service=None, attente=3):
    """Chaque adresse de « tailscale serve status » répond-elle (HTTPS, certificat valide) ? Réponse 1xx à 4xx = le service est là ;
    0 ou 5xx, deux fois de suite = lien cassé. Tailscale arrêté exprès (« tailscale down », service arrêté) ou absent : rien n'est signalé."""
    nom = "Adresses par Tailscale"
    c, t = tailscale("status", "--json")
    try:
        etat = json.loads(t).get("BackendState") if t.strip() else None
    except ValueError:
        etat = None
    if c == 127:
        return note("Tailscale", nom, True, "Tailscale absent de cette machine : non vérifié", grave=False)
    if etat != "Running":
        actif = (service or (lambda: sh("systemctl", "is-active", "tailscaled").strip()))()
        if etat == "Stopped" or (not etat and actif == "inactive"):
            return note("Tailscale", nom, True, "Tailscale arrêté volontairement : non vérifié", grave=False)
        return note("Tailscale", nom, False, "Tailscale ne tourne pas normalement (%s, service %s) : liens du téléphone muets dehors" % (etat or "état illisible", actif or "?"))
    ip = tailscale("ip", "-4")[1].split()
    try:
        d = json.loads(tailscale("serve", "status", "--json")[1] or "{}")
    except ValueError:
        d = {}
    cibles = []
    for hp, w in (d.get("Web") or {}).items():
        hote, _, port = hp.rpartition(":")
        tcp = (d.get("TCP") or {}).get(port) or {}
        chemins = sorted((w or {}).get("Handlers") or {"/": {}})
        cibles.append(("http" if tcp.get("HTTP") and not tcp.get("HTTPS") else "https", hote, port, "/" if "/" in chemins else chemins[0]))
    if not ip or not cibles:
        return note("Tailscale", nom, False, "aucune adresse servie : liens du téléphone muets dehors")
    from concurrent.futures import ThreadPoolExecutor

    def bonne(c):
        return 0 < sonder(c[0], c[1], c[2], ip[0], c[3]) < 500
    with ThreadPoolExecutor(5) as ex:
        ko = [c for c, ok in zip(cibles, ex.map(bonne, cibles)) if not ok]
    if ko:                                             # deuxième essai : un service qui redémarre n'est pas un lien cassé
        time.sleep(attente)
        ko = [c for c in ko if not bonne(c)]
    manque = ["%s (port %s)" % (q, p) for p, q in PORTS_DU_TELEPHONE.items() if not any(c[0] == "https" and c[2] == p for c in cibles)]
    pb = (["sans réponse : port " + ", ".join(sorted((c[2] for c in ko), key=int))] if ko else []) + (["plus servis : " + ", ".join(manque)] if manque else [])
    note("Tailscale", nom, not pb, " ; ".join(pb) or "%d adresses répondent" % len(cibles))


# ---------------------------------------------------------------- 4. cohérence station <-> dépôt (audit de cohérence 22/12/2026)
def coherence():
    """Écarts qui reviennent d'eux-mêmes si on n'y prend garde : unités /etc différentes du dépôt, minuterie à date fixe échue, fichiers suivis oubliés."""
    # a. fichiers d'unité media-* de /etc/systemd/system identiques à ceux de scripts/ (unités et drop-ins .d)
    etc, rep = "/etc/systemd/system", PILE + "/scripts"
    ecarts = []
    for f in sorted(glob.glob(etc + "/media-*.*") + glob.glob(etc + "/media-*.d/*") + glob.glob(etc + "/media.slice")):
        if os.path.islink(f) or not os.path.isfile(f) or not f.endswith((".service", ".timer", ".path", ".mount", ".socket", ".conf", ".slice")):
            continue
        rel = os.path.relpath(f, etc)
        g = os.path.join(rep, rel)
        try:
            if open(f, "rb").read() != open(g, "rb").read():
                ecarts.append(rel + " (différent)")
        except OSError:
            ecarts.append(rel + " (absent de scripts/)")
    for g in sorted(glob.glob(rep + "/media-*.service") + glob.glob(rep + "/media-*.timer") + glob.glob(rep + "/media-*.path")):
        if not os.path.exists(os.path.join(etc, os.path.basename(g))):
            ecarts.append(os.path.basename(g) + " (non installée)")
    note("Cohérence", "Unités /etc/systemd/system = scripts/", not ecarts, ("; ".join(ecarts[:6]) + (" … +%d" % (len(ecarts) - 6) if len(ecarts) > 6 else "")) if ecarts else "identiques")
    # b. minuterie à date fixe (OnCalendar=AAAA-MM-JJ …, sans joker) dont TOUTES les dates sont passées et qui est encore active
    echues = []
    for t in sorted(glob.glob(etc + "/media-*.timer")):
        dates = []
        for l in open(t, encoding="utf-8", errors="replace"):
            m = re.match(r"\s*OnCalendar\s*=\s*(\d{4}-\d\d-\d\d)(?:[ T](\d\d:\d\d(?::\d\d)?))?\s*$", l)
            if m:
                dates.append(datetime.datetime.strptime(m.group(1) + " " + (m.group(2) or "00:00:00")[:8].ljust(8, "0")[:5], "%Y-%m-%d %H:%M"))
        if dates and max(dates) < datetime.datetime.now() and sh("systemctl", "is-enabled", os.path.basename(t)).strip() == "enabled":
            echues.append("%s (dernière date %s)" % (os.path.basename(t), max(dates).strftime("%d/%m %H:%M")))
    note("Cohérence", "Minuteries à date fixe échues", not echues, ", ".join(echues) + " : à désactiver et archiver" if echues else "aucune")
    liens_compat()
    # c. fichiers suivis par git, modifiés depuis plus de 48 h et jamais commités (signalé, pas bloquant)
    env_git = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    try:
        out = subprocess.run(["git", "-C", PILE, "status", "--porcelain", "-uno"], capture_output=True, text=True, timeout=60, env=env_git).stdout
    except Exception:
        out = None
    if out is None:
        note("Cohérence", "Fichiers suivis modifiés depuis > 48 h sans commit", False, "git status impossible", grave=False)
    else:
        vieux = []
        for l in out.splitlines():
            chemin = l[3:].strip().strip('"')
            try:
                if time.time() - os.path.getmtime(os.path.join(PILE, chemin)) > 48 * 3600:
                    vieux.append(chemin)
            except OSError:
                pass
        note("Cohérence", "Fichiers suivis modifiés depuis > 48 h sans commit", not vieux,
             "%d fichier(s) : %s%s" % (len(vieux), ", ".join(vieux[:4]), " …" if len(vieux) > 4 else "") if vieux else "aucun", grave=False)


LIENS_COMPAT = (("/data/library", "/srv/media/library"), (PILE + "/config/samba/library", "/srv-media"))
TMPFILES_COMPAT = ("/etc/tmpfiles.d/media-liens-compat.conf", PILE + "/scripts/media-liens-compat.tmpfiles.conf")


def liens_compat(series=None):
    """socle-20261224 (constat 3) : liens de compatibilité du déplacement vers le WD présents, déclarés (tmpfiles.d identique au dépôt),
    et séries du Trident devenues des liens qui se résolvent vue de l'hôte. Lecture seule (readlink, stat ; aucun contenu de dossier lu)."""
    pb = []
    for l, cible in LIENS_COMPAT:
        try:
            c = os.readlink(l)
        except OSError:
            c = None
        if c != cible:
            pb.append("%s %s" % (l, "absent" if c is None else "-> %s (attendu %s)" % (c, cible)))
    inst, rep = TMPFILES_COMPAT
    try:
        if open(inst, "rb").read() != open(rep, "rb").read():
            pb.append("%s différent du dépôt" % inst)
    except OSError:
        pb.append("%s non installé (scripts/liens-compat.sh --appliquer)" % inst)
    racine = series or "/srv/media/trident/Séries"
    n, morts = 0, []
    if os.path.ismount("/srv/media/trident") or series:
        try:
            noms = os.listdir(racine)
        except OSError:
            noms = []
        for nom in noms:
            p = os.path.join(racine, nom)
            if os.path.islink(p):
                n += 1
                if not os.path.isdir(p):
                    morts.append(nom)
    if morts:
        pb.append("lien(s) de série mort(s) vu(s) de l'hôte : " + ", ".join(sorted(morts)[:4]))
    note("Cohérence", "Liens de compatibilité (déplacement WD)", not pb,
         "; ".join(pb)[:200] if pb else "/data/library et samba/library présents et déclarés ; %d série(s) du Trident en lien, toutes résolues" % n)


def lecture_telephone():
    """pwa-vlc-20261222 : échecs de lecture sur le téléphone (VLC, Infuse, liens de streaming) des dernières 24 h, par cause, d'après le
    journal de config/demandes/app/vlc.py (lecture seule). « À voir » (jamais grave) dès qu'il y a un échec : la cause est dite en clair."""
    j = PILE + "/config/demandes/data/mobile/lectures.jsonl"
    if not os.path.exists(j):
        note("Téléphone", "Lecture VLC / Infuse (24 h)", True, "aucun essai noté", grave=False)
        return
    o = subprocess.run(["/usr/bin/python3", "-I", PILE + "/config/demandes/app/vlc.py", "--bilan", j, "24"], capture_output=True, text=True, timeout=60)
    b = json.loads(o.stdout)
    note("Téléphone", "Lecture VLC / Infuse (24 h)", b["echecs"] == 0, "%d lecture(s) reçue(s), %d échec(s)%s ; redémarrages de la page : %d" % (
        b["lectures_ok"], b["echecs"], " (" + b["resume"] + ")" if b.get("resume") else "", b["redemarrages"]), grave=False)


def calendrier():
    """bilan-matin-20261223 : collision nouvelle entre minuteries (scripts/calendrier-automatismes.py --verifier, lecture seule) : « à voir »."""
    try:
        o = subprocess.run(["/usr/bin/python3", "-I", PILE + "/scripts/calendrier-automatismes.py", "--verifier", "--json"], capture_output=True, text=True, timeout=120)
        d = json.loads(o.stdout.strip().splitlines()[-1])
    except Exception as e:
        note("Cohérence", "Calendrier des minuteries", False, "vérification impossible (%s)" % type(e).__name__, grave=False)
        return
    r = d.get("retards") or []         # automatismes-20261226 : une minuterie arrêtée ou bloquée ne produit aucun échec, donc aucune alerte
    note("Cohérence", "Minuteries en retard", not r, "; ".join(r[:4]) if r else "aucune")
    n = d.get("nouvelles") or []
    note("Cohérence", "Calendrier des minuteries", not n, ("%d collision(s) nouvelle(s) : %s ; voir plan/CALENDRIER-AUTOMATISMES-20261223.md" % (len(n), "; ".join(n[:3])))
         if n else "%d collision(s) connue(s), aucune nouvelle (référence du %s)" % (d.get("total", 0), d.get("reference") or "—"), grave=False)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "--simuler"
    t0 = time.time()
    for f in (pages, chaine, environnement, adresses_tailscale, coherence, lecture_telephone, calendrier):   # lecture_telephone : pwa-vlc-20261222 ; calendrier : bilan-matin-20261223
        try:
            f()
        except Exception as e:
            note("Contrôle", f.__name__, False, "erreur interne du contrôle (%s)" % type(e).__name__)
    anomalies = [r for r in R if not r["ok"] and r["grave"]]
    avoir = [r for r in R if not r["ok"] and not r["grave"]]
    res = {"quand": int(time.time()), "quand_fr": time.strftime("%d/%m/%Y %H:%M"), "duree_s": round(time.time() - t0, 1),
           "total": len(R), "anomalies": len(anomalies), "a_voir": len(avoir), "controles": R}
    for r in R:
        print("%s  %-14s %-45s %s" % ("OK " if r["ok"] else ("KO " if r["grave"] else "VOIR"), r["groupe"], r["nom"], r["detail"]))
    print("=> %d contrôles, %d anomalie(s), %d à voir, %.0f s" % (len(R), len(anomalies), len(avoir), res["duree_s"]))
    if mode != "--appliquer":
        print("(simulation : rien écrit, aucune notification)")
        return 0
    os.makedirs(ETAT, exist_ok=True)
    tmp = ETAT + "/dernier.json.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ETAT + "/dernier.json")
    if anomalies:
        msg = "\n".join("• %s : %s" % (r["nom"], r["detail"]) for r in anomalies[:8]) + ("\n… et %d autre(s)" % (len(anomalies) - 8) if len(anomalies) > 8 else "")
        # 2e passe homepage-ntfy-20261222 : lib_commun.ntfy (titre harmonisé, priorité 4 = anomalie grave, lien vers la tuile Santé de Homepage)
        sys.path.insert(0, PILE + "/scripts")
        import lib_commun as lc
        # bilan-matin-20261223 : la nuit, seule une panne qui empêche de regarder (pages, chaîne, lecture, sécurité, espace disque, conteneurs)
        # est poussée ; le reste (unités, cohérence, verrous, budgets) part sur le sujet media-nuit et revient dans le bilan du matin (07:30).
        urgent = any(r["groupe"] in ("Pages", "Chaîne", "Lecture", "Sécurité") or r["nom"].startswith(("Espace", "Conteneurs")) for r in anomalies)
        try:
            import nuit_calme
            sujet = nuit_calme.sujet(urgent)
        except Exception:
            sujet = None
        ok = lc.ntfy("Contrôle de la nuit : %d point(s) à voir" % len(anomalies), msg, 4, topic=sujet)
        print("ntfy :", "envoyé" if ok else "échec de l'envoi")
    sh("/usr/bin/python3", "-I", PILE + "/scripts/homepage-etat.py", "--appliquer")
    return 0


if __name__ == "__main__":
    sys.exit(main())
