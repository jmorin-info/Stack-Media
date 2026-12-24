#!/usr/bin/env python3
"""reperes-calcul.py : repères « Passer l'intro », « Passer le récap », « Épisode/film suivant » (reperes-20261219, demande de jmorin).

Calcule, côté station, pour chaque épisode et chaque film de la bibliothèque :
  intro {debut, fin}, recap {debut, fin}, generique_fin {debut, fin, post_generique}, avec confiance (0..1) et source ;
les range dans une base de travail (config/reperes/reperes.db) puis PUBLIE un instantané en lecture seule pour media-demandes
(config/demandes/data/reperes.db, fichier temporaire + rename atomique). L'API (config/demandes/app/reperes.py) ne calcule jamais rien.

Sources (voir reperes_lib.py) : chapitres nommés (0,95) ; empreinte audio commune à la saison (consensus de voisins) ; image du générique
de fin (fond noir + texte) ; bornes calées sur les silences. TheIntroDB (base communautaire) : désactivée par défaut (REPERES_TIDB=1 pour
l'activer en témoin ; conditions d'usage non publiées). Sous le seuil de confiance (0,60), rien n'est publié : pas de bouton plutôt qu'un
mauvais saut.

Garde-fous :
  - CPU seulement : ffmpeg dans un conteneur jetable media-dovi:1 (--cpus 1.5, --cpu-shares 2, --blkio-weight 10, nice 19, ionice idle,
    réseau coupé, lecture seule) ; numpy sur l'hôte sous l'unité systemd (Nice=19, IOSchedulingClass=idle, CPUQuota=100 %). Jamais le GPU.
  - Lectures minimales : seules les N premières et dernières minutes (audio), images clés espacées pour le générique de fin des films.
    Empreintes gardées en base : un fichier n'est relu que s'il change (taille/mtime).
  - Liens AllDebrid (/srv/media/debrid) : plafond horaire REPERES_DEBRID_GO_H (défaut 3 Go/h) et débit de lecture plafonné
    (8 Mo/s ; disques locaux 40 Mo/s), octets lus mesurés par fichier et par heure (table debit).
  - Arrêt (pause de 10 min, puis reprise) si une lecture est en cours sur la box (Player.GetActivePlayers, lecture seule).
  - Dossiers privés du Trident jamais lus (seuls Séries et Films sont montés) ; aucune écriture à côté des vidéos (option .edl à part).
  - Un seul calcul à la fois (flock sur /run/lock/media-reperes.lock, rendu par le noyau même en cas d'arrêt brutal) ; SIGTERM -> sortie
    propre (verrous.sigterm) ; reprise d'une nuit sur l'autre (état par fichier en base).

usage :
  reperes-calcul.py --simuler [--nuit|--nouveaux]          plan (ordre, volumes estimés), n'écrit rien et ne lit aucune vidéo
  reperes-calcul.py --appliquer --nuit [--jusqua HH:MM]    passe de nuit (minuterie media-reperes.timer, 00:40 -> 07:15)
  reperes-calcul.py --appliquer --nouveaux                 imports Sonarr/Radarr récents (minuterie media-reperes-nouveaux, 15 min)
  reperes-calcul.py --appliquer --serie ID_SONARR [--saison N] | --film ID_RADARR    à la demande
  reperes-calcul.py --publier                              republie l'instantané (sans calcul)
  reperes-calcul.py --etat                                 couverture, débit, dernières erreurs
  reperes-calcul.py --retour                               coupe les minuteries, met la base de côté (sauvegardes/), retire l'instantané
Aucun secret affiché (clés lues dans secrets/*.env, passées en en-tête)."""
import base64, datetime, fcntl, json, os, re, sqlite3, sys, tempfile, time, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, "/srv/media-stack/scripts")
import numpy as np
import reperes_lib as R
import verrous

PILE = "/srv/media-stack"
DOSSIER = PILE + "/config/reperes"
BASE = DOSSIER + "/reperes.db"
PUBLIE = PILE + "/config/demandes/data/reperes.db"
SIGNALEMENTS = PILE + "/config/demandes/data/reperes-signalements.jsonl"
RELEVE = PILE + "/config/demandes/data/biblio-releve.json"
VERROU = os.environ.get("REPERES_VERROU", "/run/lock/media-reperes.lock")   # variable : mesures en parallèle seulement
STATION = "10.0.0.10"
SEUIL = 0.60
DEBRID_H = float(os.environ.get("REPERES_DEBRID_GO_H", "3")) * 1e9
DEBIT_LOCAL, DEBIT_DEBRID = float(os.environ.get("REPERES_DEBIT_LOCAL", "40e6")), float(os.environ.get("REPERES_DEBIT_DEBRID", "8e6"))
MEDIA_UID, MEDIA_GID = 985, 966
ARR_HOTE = (("/data/trident/series/", "/srv/media/trident/Séries/"), ("/data/trident/films/", "/srv/media/trident/Films/"),
            ("/data/library/", "/srv/media/library/"))
HOTE_SMB = (("/srv/media/library/", "smb://%s/media/" % STATION), ("/srv/media/trident/Séries/", "smb://%s/trident/series/" % STATION),
            ("/srv/media/trident/Films/", "smb://%s/trident/films/" % STATION))
VERSION_ALGO = 3


def log(m):
    print(time.strftime("%H:%M:%S ") + m, flush=True)


def env(fichier):
    d = {}
    try:
        for l in open("%s/secrets/%s" % (PILE, fichier), encoding="utf-8"):
            l = l.strip()
            if l and not l.startswith("#") and "=" in l:
                k, v = l.split("=", 1)
                d[k] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return d


APPS = env("apps.env")
MEDIA = env("media.env")


def arr(app, chemin, params=None, delai=120):
    base, cle = {"sonarr": ("http://127.0.0.1:8989/api/v3", "SONARR_API_KEY"), "radarr": ("http://127.0.0.1:7878/api/v3", "RADARR_API_KEY")}[app]
    url = base + chemin + ("?" + urllib.parse.urlencode(params) if params else "")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"X-Api-Key": APPS[cle]}), timeout=delai) as r:
        return json.load(r)


def kodi(methode, params=None, delai=8):
    auth = "Basic " + base64.b64encode(("%s:%s" % (APPS.get("KODI_WEB_USER", ""), APPS.get("KODI_WEB_PASSWORD", ""))).encode()).decode()
    err = None
    if os.path.exists("/srv/media-stack/config/BOX-ABSENTE"):   # box-absence-20261224 : pause d'absence, aucune requête
        raise RuntimeError("box en pause d'absence : rien envoyé")
    for h in [MEDIA.get("COREELEC_HOST", "10.0.0.20"), "10.0.0.21"]:
        try:
            corps = json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params or {}}).encode()
            r = json.load(urllib.request.urlopen(urllib.request.Request("http://%s:8080/jsonrpc" % h, corps,
                                                                         {"Content-Type": "application/json", "Authorization": auth}), timeout=delai))
            if "error" in r:
                raise RuntimeError(str(r["error"])[:100])
            return r["result"]
        except Exception as e:
            err = e
    raise RuntimeError("Kodi injoignable : %s" % err)


def lecture_en_cours():
    """True si la box lit quelque chose (JSON-RPC en lecture seule) ; box éteinte ou injoignable = pas de lecture."""
    try:
        joueurs = kodi("Player.GetActivePlayers", delai=5)
        # 22/12 : une vidéo laissée EN PAUSE (écran de veille) bloquait la passe de nuit pendant 10 h : seule une lecture
        # réelle (vitesse non nulle) fait attendre ; en pause, les lectures de la station (CPU/réseau légers) continuent.
        for j in joueurs or []:
            try:
                if kodi("Player.GetProperties", {"playerid": j["playerid"], "properties": ["speed"]}, delai=5).get("speed", 1) != 0:
                    return True
            except Exception:
                return True
        return False
    except Exception:
        return False


def hote(p):
    for a, h in ARR_HOTE:
        if p.startswith(a):
            return h + p[len(a):]
    return p


def stat_fichier(p):
    """os.stat ; pour un lien AllDebrid (cible /mnt/debrid/... dans le conteneur) la cible est cherchée sous /srv/media/debrid sur l'hôte."""
    try:
        return os.stat(p)
    except OSError:
        if os.path.islink(p):
            return os.stat(os.readlink(p).replace("/mnt/debrid/", "/srv/media/debrid/", 1))
        raise


def smb(p):
    for h, s in HOTE_SMB:
        if p.startswith(h):
            return s + p[len(h):]
    return None


# ---------------------------------------------------------------- base de travail
def base(c=None):
    if c is None:
        os.makedirs(DOSSIER, mode=0o750, exist_ok=True)
        c = sqlite3.connect(BASE, timeout=60)
        c.execute("PRAGMA journal_mode=WAL")
    c.executescript("""
    CREATE TABLE IF NOT EXISTS fichier (chemin TEXT PRIMARY KEY, genre TEXT, serie TEXT, titre TEXT, saison INTEGER, episode INTEGER,
        episodes TEXT, tvdb INTEGER, tmdb INTEGER, sonarr_serie INTEGER, sonarr_ep TEXT, radarr INTEGER, kodi INTEGER, anime INTEGER,
        taille INTEGER, mtime INTEGER, debrid INTEGER, vu_le INTEGER, ajoute INTEGER, prio INTEGER DEFAULT 5);
    CREATE TABLE IF NOT EXISTS analyse (chemin TEXT PRIMARY KEY, taille INTEGER, mtime INTEGER, duree REAL, info TEXT,
        fp_debut BLOB, db_debut BLOB, zone_debut TEXT, fp_fin BLOB, db_fin BLOB, zone_fin TEXT, image TEXT,
        octets INTEGER DEFAULT 0, secondes REAL DEFAULT 0, etat TEXT, erreur TEXT, essais INTEGER DEFAULT 0, maj INTEGER, algo INTEGER);
    CREATE TABLE IF NOT EXISTS repere (chemin TEXT, type TEXT, debut REAL, fin REAL, confiance REAL, source TEXT, detail TEXT, maj INTEGER,
        PRIMARY KEY (chemin, type));
    CREATE TABLE IF NOT EXISTS signalement (chemin TEXT, type TEXT, quand INTEGER, motif TEXT, origine TEXT);
    CREATE TABLE IF NOT EXISTS debit (heure TEXT PRIMARY KEY, debrid INTEGER DEFAULT 0, local INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS meta (cle TEXT PRIMARY KEY, valeur TEXT);
    CREATE TABLE IF NOT EXISTS journal (quand INTEGER, texte TEXT);
    CREATE INDEX IF NOT EXISTS i_fichier_serie ON fichier(serie, saison, episode);
    """)
    return c


def meta_lire(c, cle, defaut=None):
    r = c.execute("SELECT valeur FROM meta WHERE cle=?", (cle,)).fetchone()
    return json.loads(r[0]) if r else defaut


def meta_ecrire(c, cle, v):
    c.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (cle, json.dumps(v)))


def journaliser(c, texte):
    c.execute("INSERT INTO journal VALUES (?,?)", (int(time.time()), texte[:500]))
    c.commit()
    log(texte)


def compter(c, debrid, octets):
    h = time.strftime("%Y%m%d%H")
    c.execute("INSERT OR IGNORE INTO debit(heure) VALUES (?)", (h,))
    c.execute("UPDATE debit SET %s = %s + ? WHERE heure=?" % (("debrid",) * 2 if debrid else ("local",) * 2), (octets, h))
    c.commit()


def debrid_heure(c):
    r = c.execute("SELECT debrid FROM debit WHERE heure=?", (time.strftime("%Y%m%d%H"),)).fetchone()
    return r[0] if r else 0


# ---------------------------------------------------------------- catalogue (Sonarr, Radarr, Kodi en lecture seule)
def catalogue(c, avec_kodi=True):
    vus = set()
    maint = int(time.time())
    releve = {}
    try:
        rel = json.load(open(RELEVE, encoding="utf-8"))
        for s in rel.get("series") or []:
            releve[str(s.get("tmdb"))] = s
    except (OSError, ValueError):
        rel = {}
    for s in arr("sonarr", "/series"):
        fichiers = arr("sonarr", "/episodefile", {"seriesId": s["id"]})
        eps = arr("sonarr", "/episode", {"seriesId": s["id"]})
        par_fichier = {}
        for e in eps:
            if e.get("episodeFileId"):
                par_fichier.setdefault(e["episodeFileId"], []).append(e)
        r = releve.get(str(s.get("tmdbId")))
        en_cours = bool(r and 0 < (r.get("vus") or 0) < (r.get("total") or 0))
        for f in fichiers:
            p = hote(f["path"])
            if not (p.startswith("/srv/media/library/") or p.startswith("/srv/media/trident/Séries/")):
                continue
            le = sorted(par_fichier.get(f["id"], []), key=lambda e: e["episodeNumber"])
            if not le:
                continue
            try:
                st = stat_fichier(p)
            except OSError:
                continue
            ajoute = int(datetime.datetime.fromisoformat(f["dateAdded"].replace("Z", "+00:00")).timestamp()) if f.get("dateAdded") else 0
            prio = 1 if maint - ajoute < 7 * 86400 else (2 if en_cours else 5)
            c.execute("""INSERT INTO fichier (chemin, genre, serie, titre, saison, episode, episodes, tvdb, tmdb, sonarr_serie, sonarr_ep, anime,
                         taille, mtime, debrid, ajoute, prio) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                         ON CONFLICT(chemin) DO UPDATE SET serie=excluded.serie, titre=excluded.titre, saison=excluded.saison, episode=excluded.episode,
                         episodes=excluded.episodes, tvdb=excluded.tvdb, tmdb=excluded.tmdb, sonarr_serie=excluded.sonarr_serie,
                         sonarr_ep=excluded.sonarr_ep, anime=excluded.anime, taille=excluded.taille, mtime=excluded.mtime,
                         debrid=excluded.debrid, ajoute=excluded.ajoute, prio=MIN(fichier.prio, excluded.prio)""",
                      (p, "ep", "sonarr:%d" % s["id"], s["title"], f["seasonNumber"], le[0]["episodeNumber"],
                       json.dumps([e["episodeNumber"] for e in le]), s.get("tvdbId"), s.get("tmdbId"), s["id"],
                       json.dumps([e["id"] for e in le]), 1 if s.get("seriesType") == "anime" else 0, st.st_size, int(st.st_mtime),
                       1 if R.est_debrid(p) else 0, ajoute, prio))
            vus.add(p)
    for m in arr("radarr", "/movie"):
        mf = m.get("movieFile") if m.get("hasFile") else None
        if not mf:
            continue
        p = hote(mf["path"])
        if not (p.startswith("/srv/media/library/") or p.startswith("/srv/media/trident/Films/")):
            continue
        try:
            st = stat_fichier(p)
        except OSError:
            continue
        ajoute = int(datetime.datetime.fromisoformat(mf["dateAdded"].replace("Z", "+00:00")).timestamp()) if mf.get("dateAdded") else 0
        c.execute("""INSERT INTO fichier (chemin, genre, serie, titre, tmdb, radarr, taille, mtime, debrid, ajoute, prio) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                     ON CONFLICT(chemin) DO UPDATE SET titre=excluded.titre, tmdb=excluded.tmdb, radarr=excluded.radarr, taille=excluded.taille,
                     mtime=excluded.mtime, debrid=excluded.debrid, ajoute=excluded.ajoute, prio=MIN(fichier.prio, excluded.prio)""",
                  (p, "film", "film:%d" % m["id"], "%s (%s)" % (m["title"], m.get("year")), m.get("tmdbId"), m["id"], st.st_size, int(st.st_mtime),
                   1 if R.est_debrid(p) else 0, ajoute, 1 if maint - ajoute < 7 * 86400 else 6))
        vus.add(p)
    if avec_kodi and not lecture_en_cours():
        try:
            index_kodi(c, vus)
        except Exception as e:
            log("index Kodi non relu (%s) : identifiants Kodi de la veille conservés" % str(e)[:80])
    # fichiers disparus : retirés du catalogue (les empreintes restent, elles servent si le fichier revient)
    # 22/12 : le Trident débranché (USB, 20/12 17:06) faisait « disparaître » ~4 000 fichiers et effaçait 1 485 repères.
    # On ne retire que des fichiers réellement disparus d'un volume en place : si plus de 5 % du catalogue manque d'un coup
    # (ou plus de 40 fichiers), c'est un volume absent : rien n'est supprimé.
    manquants = [p for (p,) in c.execute("SELECT chemin FROM fichier").fetchall()
                 if p not in vus and not p.startswith("kodi:") and not os.path.exists(p)]
    total = c.execute("SELECT COUNT(*) FROM fichier").fetchone()[0] or 1
    if len(manquants) > 40 and len(manquants) > 0.05 * total:
        log("%d fichier(s) sur %d introuvables d'un coup (volume débranché ?) : catalogue et repères conservés" % (len(manquants), total))
        manquants = []
    for p in manquants:
        c.execute("DELETE FROM fichier WHERE chemin=?", (p,))
        c.execute("DELETE FROM repere WHERE chemin=?", (p,))
    c.commit()


def index_kodi(c, vus):
    """Identifiants Kodi (episodeid, movieid) par chemin, et épisodes connus de Kodi seulement (séries hors Sonarr : Naruto, One Piece Kaï…)."""
    loc = [("smb://%s/media/" % STATION, "/srv/media/library/"), ("smb://%s/trident/series/" % STATION, "/srv/media/trident/Séries/"),
           ("smb://%s/trident/films/" % STATION, "/srv/media/trident/Films/")]

    def local(f):
        for k, h in loc:
            if f.startswith(k):
                return urllib.parse.unquote(h + f[len(k):]) if "%" in f[len(k):] and not os.path.exists(h + f[len(k):]) else h + f[len(k):]
        return None
    shows = {s["tvshowid"]: s for s in kodi("VideoLibrary.GetTVShows", {"properties": ["title", "uniqueid"]}, 60).get("tvshows") or []}
    eps = kodi("VideoLibrary.GetEpisodes", {"properties": ["file", "season", "episode", "tvshowid"]}, 120).get("episodes") or []
    films = kodi("VideoLibrary.GetMovies", {"properties": ["file"]}, 120).get("movies") or []
    n = 0
    for e in eps:
        p = local(e.get("file") or "")
        if not p:
            continue
        if p in vus:
            c.execute("UPDATE fichier SET kodi=? WHERE chemin=?", (e["episodeid"], p))
        elif os.path.isfile(p) and p.startswith("/srv/media/trident/Séries/"):
            sh = shows.get(e["tvshowid"]) or {}
            uid = sh.get("uniqueid") or {}
            st = stat_fichier(p)
            c.execute("""INSERT INTO fichier (chemin, genre, serie, titre, saison, episode, episodes, tvdb, tmdb, kodi, taille, mtime, debrid, prio)
                         VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0,7) ON CONFLICT(chemin) DO UPDATE SET kodi=excluded.kodi, saison=excluded.saison,
                         episode=excluded.episode, taille=excluded.taille, mtime=excluded.mtime""",
                      (p, "ep", "kodi:%d" % e["tvshowid"], sh.get("title"), e["season"], e["episode"], json.dumps([e["episode"]]),
                       int(uid["tvdb"]) if str(uid.get("tvdb", "")).isdigit() else None, int(uid["tmdb"]) if str(uid.get("tmdb", "")).isdigit() else None,
                       e["episodeid"], st.st_size, int(st.st_mtime)))
            vus.add(p)
        n += 1
    for m in films:
        p = local(m.get("file") or "")
        if p in vus:
            c.execute("UPDATE fichier SET kodi=? WHERE chemin=?", (m["movieid"], p))
    meta_ecrire(c, "kodi_index", {"maj": int(time.time()), "episodes": len(eps), "films": len(films)})
    c.commit()


# ---------------------------------------------------------------- nouveaux imports (historique Sonarr/Radarr, sans webhook)
def nouveaux(c):
    depuis = meta_lire(c, "historique_depuis") or (datetime.datetime.utcnow() - datetime.timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    maint = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    series, films = set(), set()
    for app, ens, cle in (("sonarr", series, "seriesId"), ("radarr", films, "movieId")):
        try:
            for h in arr(app, "/history/since", {"date": depuis, "eventType": 3}):   # 3 = downloadFolderImported
                ens.add(h.get(cle))
        except Exception as e:
            log("historique %s illisible : %s" % (app, str(e)[:80]))
    meta_ecrire(c, "historique_depuis", maint)
    c.commit()
    return {x for x in series if x}, {x for x in films if x}


# ---------------------------------------------------------------- signalements (POST /api/reperes/signaler)
def lire_signalements(c):
    pos = meta_lire(c, "signalements_pos", 0)
    try:
        taille = os.path.getsize(SIGNALEMENTS)
    except OSError:
        return 0
    if taille < pos:
        pos = 0
    n = 0
    with open(SIGNALEMENTS, encoding="utf-8") as f:
        f.seek(pos)
        for l in f:
            try:
                s = json.loads(l)
            except ValueError:
                continue
            p, typ = s.get("chemin"), s.get("type")
            if not p or typ not in ("intro", "recap", "generique_fin"):
                continue
            c.execute("INSERT INTO signalement VALUES (?,?,?,?,?)", (p, typ, int(s.get("quand") or time.time()), (s.get("motif") or "")[:200], s.get("origine") or "box"))
            c.execute("UPDATE fichier SET prio=0 WHERE chemin=?", (p,))
            c.execute("UPDATE analyse SET etat='a_refaire' WHERE chemin=?", (p,))
            n += 1
        meta_ecrire(c, "signalements_pos", f.tell())
    c.commit()
    if n:
        log("%d signalement(s) repris : épisodes remis en tête de file" % n)
    return n


# ---------------------------------------------------------------- lecture d'un fichier
class Arret(Exception):
    pass


class Budget:
    def __init__(self, c, jusqua=None, max_fichiers=None, attendre=True):
        self.c, self.jusqua, self.max_fichiers, self.n, self.attendre = c, jusqua, max_fichiers, 0, attendre
        self.derniere_verif = 0

    def avant_lecture(self, debrid):
        if self.jusqua and time.time() > self.jusqua:
            raise Arret("heure de fin atteinte")
        if self.max_fichiers is not None and self.n >= self.max_fichiers:
            raise Arret("nombre de fichiers atteint")
        while debrid and debrid_heure(self.c) >= DEBRID_H:
            # 22/12 : en passe de nuit, on attend que la fenêtre glissante d'une heure se libère au lieu d'arrêter toute la passe
            if not self.attendre or (self.jusqua and time.time() + 600 > self.jusqua):
                raise Arret("plafond horaire AllDebrid atteint (%.1f Go)" % (DEBRID_H / 1e9))
            log("plafond horaire AllDebrid atteint (%.1f Go) : pause de 5 min" % (DEBRID_H / 1e9))
            time.sleep(300)
        if time.time() - self.derniere_verif > 60:
            while lecture_en_cours():
                if not self.attendre:
                    raise Arret("lecture en cours sur la box : reporté au prochain passage")
                if self.jusqua and time.time() + 600 > self.jusqua:
                    raise Arret("lecture en cours sur la box jusqu'à l'heure de fin")
                log("lecture en cours sur la box : pause de 10 min")
                time.sleep(600)
            self.derniere_verif = time.time()


def zones(duree, genre, anime, debrid=False):
    if genre == "film":
        return None, None
    # AllDebrid : fenêtres réduites (300 s au début, 240 s à la fin) pour économiser la bande passante (octets lus ~ proportionnels)
    d = min(300.0 if debrid else 480.0, duree * (0.4 if duree < 1800 else 0.3))
    f = min(240.0 if debrid else 360.0, duree * 0.25)
    return (0.0, d), (max(0.0, duree - f), f)


def analyser_fichier(c, f, budget, avec_audio=True):
    """Lit ce qui manque pour un fichier (info, empreintes début/fin, image de fin) et le garde en base. -> ligne analyse."""
    p = f["chemin"]
    a = c.execute("SELECT * FROM analyse WHERE chemin=?", (p,)).fetchone()
    cols = [d[0] for d in c.execute("SELECT * FROM analyse LIMIT 0").description]
    a = dict(zip(cols, a)) if a else None
    if a and (a["taille"] != f["taille"] or a["mtime"] != f["mtime"] or (a["algo"] or 0) < VERSION_ALGO):
        c.execute("DELETE FROM analyse WHERE chemin=?", (p,))
        a = None
    if a and a["etat"] == "echec" and (a["essais"] or 0) >= 3:
        return a
    debrid = bool(f["debrid"])
    t0, octets = time.time(), 0
    try:
        if not a or not a["info"]:
            budget.avant_lecture(debrid)
            i = R.info(p)
            c.execute("""INSERT OR REPLACE INTO analyse (chemin, taille, mtime, duree, info, etat, maj, algo) VALUES (?,?,?,?,?,?,?,?)""",
                      (p, f["taille"], f["mtime"], i["duree"], json.dumps(i), "info", int(time.time()), VERSION_ALGO))
            c.commit()
            a = {"chemin": p, "duree": i["duree"], "info": json.dumps(i), "fp_debut": None, "fp_fin": None, "image": None, "octets": 0, "secondes": 0, "essais": 0}
        i = json.loads(a["info"])
        duree = a["duree"]
        if duree < 120 or not i.get("audio"):
            c.execute("UPDATE analyse SET etat='ignore', erreur=? WHERE chemin=?", ("trop court ou sans audio", p))
            c.commit()
            return a
        zd, zf = zones(duree, f["genre"], f.get("anime"), debrid)
        plafond = DEBIT_DEBRID if debrid else DEBIT_LOCAL
        if avec_audio and zd and a.get("fp_debut") is None:
            budget.avant_lecture(debrid)
            pcm, o = R.audio(p, zd[0], zd[1], plafond)
            octets += o
            compter(c, debrid, o)
            fp, db, _ = R.empreinte(pcm)
            c.execute("UPDATE analyse SET fp_debut=?, db_debut=?, zone_debut=? WHERE chemin=?", (fp.tobytes(), db.tobytes(), json.dumps(zd), p))
            a["fp_debut"] = fp.tobytes()
        if avec_audio and zf and a.get("fp_fin") is None:
            budget.avant_lecture(debrid)
            pcm, o = R.audio(p, zf[0], zf[1], plafond)
            octets += o
            compter(c, debrid, o)
            fp, db, _ = R.empreinte(pcm)
            c.execute("UPDATE analyse SET fp_fin=?, db_fin=?, zone_fin=? WHERE chemin=?", (fp.tobytes(), db.tobytes(), json.dumps(zf), p))
            a["fp_fin"] = fp.tobytes()
        if f["genre"] == "film" and a.get("image") is None:
            ch = R.reperes_chapitres(i.get("chapitres"), duree)
            g = ch.get("generique_fin")
            # chapitre « générique » connu : seules ses images sont relues (drapeau scène post-générique) ; sinon les 15 dernières minutes
            fen = min(900.0, max(150.0, duree - g["debut"] + 30.0)) if g else 900.0
            budget.avant_lecture(debrid)
            res, o, det = R.generique_image(p, duree, fenetre=fen)
            octets += o
            compter(c, debrid, o)
            c.execute("UPDATE analyse SET image=? WHERE chemin=?", (json.dumps({"res": res, "detail": det}), p))
            a["image"] = "x"
        sec = time.time() - t0
        c.execute("UPDATE analyse SET octets=octets+?, secondes=secondes+?, etat='lu', erreur=NULL, maj=? WHERE chemin=?", (octets, sec, int(time.time()), p))
        c.commit()
        budget.n += 1
        if octets:
            log("lu %s : %.0f Mo en %.1f s%s" % (os.path.basename(p)[:70], octets / 1e6, sec, " (AllDebrid)" if debrid else ""))
    except R.LectureErreur as e:
        c.execute("INSERT OR IGNORE INTO analyse (chemin, taille, mtime, algo) VALUES (?,?,?,?)", (p, f["taille"], f["mtime"], VERSION_ALGO))
        c.execute("UPDATE analyse SET etat='echec', erreur=?, essais=COALESCE(essais,0)+1, maj=? WHERE chemin=?", (str(e)[:300], int(time.time()), p))
        c.commit()
        log("échec %s : %s" % (os.path.basename(p)[:60], str(e)[:120]))
    r = c.execute("SELECT * FROM analyse WHERE chemin=?", (p,)).fetchone()
    return dict(zip(cols, r)) if r else None


def emp(a, zone):
    fp = a.get("fp_" + zone)
    if fp is None:
        return None
    fp = np.frombuffer(fp, np.uint32)
    db = np.frombuffer(a["db_" + zone], np.uint8)
    v = db > 30
    if len(v):
        v = v.copy()
        v[0] = False
    return fp, db, v, json.loads(a["zone_" + zone])


# ---------------------------------------------------------------- repères d'une saison
def calculer_groupe(c, fichiers, voisins_ext=()):
    """fichiers : épisodes d'une saison (dicts fichier) dans l'ordre ; voisins_ext : épisodes d'autres saisons (saison d'un épisode)."""
    cols = [d[0] for d in c.execute("SELECT * FROM analyse LIMIT 0").description]
    A = {}
    for f in list(fichiers) + list(voisins_ext):
        r = c.execute("SELECT * FROM analyse WHERE chemin=?", (f["chemin"],)).fetchone()
        if r:
            A[f["chemin"]] = dict(zip(cols, r))
    ordre = [f["chemin"] for f in fichiers]
    ext = [f["chemin"] for f in voisins_ext]
    sortie = {}
    for idx, p in enumerate(ordre):
        a = A.get(p)
        if not a or not a.get("info"):
            continue
        i = json.loads(a["info"])
        duree = a["duree"]
        res = {}
        # 1. chapitres
        ch = R.reperes_chapitres(i.get("chapitres"), duree)
        res.update({k: v for k, v in ch.items() if k in ("intro", "recap", "generique_fin")})
        # voisins : 2 avant, 2 après dans la saison (sans doublon du même épisode), sinon les autres saisons
        vois = [ordre[j] for j in (idx - 1, idx + 1, idx - 2, idx + 2) if 0 <= j < len(ordre)] or ext[:3]
        # 2. intro par empreinte
        Ea = emp(a, "debut")
        cand, nv = [], 0
        if Ea is not None:
            for q in vois:
                Eb = emp(A.get(q) or {}, "debut")
                if Eb is None:
                    continue
                nv += 1
                m = R.aligner(Ea[:3], Eb[:3])
                if not m or m["duree"] > 0.8 * (Ea[3][1]):     # même épisode en double : ignoré
                    continue
                cand.append((Ea[3][0] + m["a0"], Ea[3][0] + m["a1"], m["ber"]))
        cs = R.consensus(cand)
        if cs and "intro" not in res:
            deb, fin, nacc, ber = cs
            deb, fin = R.affiner_silence(Ea[1], deb, fin, Ea[3][0])
            chap = _chapitre_proche(i.get("chapitres"), deb, fin)
            if chap:
                deb, fin = chap
            conf = R.confiance_audio(nacc, nv, ber, fin - deb, "intro") + (0.05 if chap else 0)
            res["intro"] = {"debut": round(max(0.0, deb), 2), "fin": round(fin, 2), "confiance": round(min(0.97, conf), 2), "source": "audio",
                            "detail": {"voisins": nv, "accords": nacc, "ber": round(ber, 3), "chapitre": bool(chap)}}
        # 2 bis. récap : extraits du (des) épisode(s) précédent(s) avant l'intro (empreintes déjà en base, aucune lecture de plus)
        if Ea is not None and "recap" not in res and idx > 0:
            rc = _recap(Ea, res.get("intro"), [A.get(ordre[j]) for j in (idx - 1, idx - 2) if j >= 0])
            if rc:
                res["recap"] = rc
        # 3. générique de fin par empreinte (+ image si rien)
        Ef = emp(a, "fin")
        cand, nv = [], 0
        if Ef is not None:
            for q in vois:
                Eb = emp(A.get(q) or {}, "fin")
                if Eb is None:
                    continue
                nv += 1
                m = R.aligner(Ef[:3], Eb[:3], min_s=12.0)
                if not m or m["duree"] > 0.8 * Ef[3][1]:
                    continue
                cand.append((Ef[3][0] + m["a0"], Ef[3][0] + m["a1"], m["ber"]))
        cs = R.consensus(cand, tol=3.0)
        if cs and "generique_fin" not in res:
            deb, fin, nacc, ber = cs
            deb, fin = R.affiner_silence(Ef[1], deb, fin, Ef[3][0])
            conf = R.confiance_audio(nacc, nv, ber, fin - deb, "generique_fin")
            if fin - deb < 20 and duree - fin > 30:
                conf -= 0.15                              # jingle court loin de la fin : peu probable
            post = duree - fin > 20
            res["generique_fin"] = {"debut": round(deb, 2), "fin": round(fin, 2), "confiance": round(max(0, conf), 2), "source": "audio",
                                    "post_generique": post, "detail": {"voisins": nv, "accords": nacc, "ber": round(ber, 3), "apres_s": round(duree - fin)}}
        if a.get("image"):
            im = json.loads(a["image"]).get("res")
            if im and ("generique_fin" not in res or res["generique_fin"]["confiance"] < im["confiance"]):
                res["generique_fin"] = dict(im, detail={"image": True})
        sortie[p] = res
    _coherence(sortie)
    for p, res in sortie.items():
        _ecrire(c, p, res)
    c.commit()


def _coherence(sortie, bas=0.8, haut=1.3, malus=0.4):
    """Cohérence de saison : un repère audio dont la durée s'écarte de la médiane des repères sûrs de la saison (opening tronqué, générique
    partiel, épisode à version différente) perd 0,4 de confiance : il tombe sous le seuil et n'est pas publié (pas de bouton plutôt qu'un saut faux)."""
    for typ in ("intro", "generique_fin"):
        sures = [r[typ]["fin"] - r[typ]["debut"] for r in sortie.values() if typ in r and r[typ]["source"] == "audio" and r[typ]["confiance"] >= 0.85]
        if len(sures) < 3:
            continue
        med = float(np.median(sures))
        for r in sortie.values():
            x = r.get(typ)
            if x and x["source"] == "audio":
                d = x["fin"] - x["debut"]
                if d < bas * med or d > haut * med:
                    x["confiance"] = round(max(0.0, x["confiance"] - malus), 2)
                    x.setdefault("detail", {})["incoherent"] = round(med)


def _chapitre_proche(chap, deb, fin, tol=3.0):
    """Chapitres sans nom (« Chapter 02 », « (02)00:00:55 ») dont les bornes encadrent la détection audio : bornes exactes du chapitre."""
    if not chap:
        return None
    bords = sorted({round(x["debut"], 2) for x in chap} | {round(x["fin"], 2) for x in chap})
    d = min(bords, key=lambda b: abs(b - deb))
    f = min(bords, key=lambda b: abs(b - fin))
    if abs(d - deb) <= tol and abs(f - fin) <= tol and f > d:
        return d, f
    return None


def _recap(Ea, intro, precedents):
    """Récap « Précédemment » : au moins deux extraits (>= 2,5 s) du ou des épisodes précédents, avant l'intro, dans les 3 premières minutes."""
    fp, db, v, z = Ea
    limite = (intro["debut"] if intro else 180.0) - z[0]
    limite = min(limite, 180.0)
    n = int(limite * R.FPS_EMP)
    if n < 100:
        return None
    morceaux = []
    for a in precedents:
        if not a:
            continue
        for zone in ("debut", "fin"):
            Eb = emp(a, zone)
            if Eb is None:
                continue
            va = v[:n].copy()
            for _ in range(5):
                m = R.aligner((fp[:n], db[:n], va), Eb[:3], min_s=2.5, seuil=0.27)
                if not m:
                    break
                morceaux.append((m["a0"], m["a1"], m["ber"]))
                va[int(m["a0"] * R.FPS_EMP):int(m["a1"] * R.FPS_EMP) + 1] = False
    if len(morceaux) < 2:
        return None
    morceaux.sort()
    deb, fin = morceaux[0][0], max(m[1] for m in morceaux)
    if deb > 30 or fin - deb < 10:
        return None
    total = sum(m[1] - m[0] for m in morceaux)
    conf = min(0.85, 0.5 + 0.08 * len(morceaux) + (0.1 if total / (fin - deb) > 0.5 else 0))
    deb = 0.0 if deb < 4 else deb
    return {"debut": round(z[0] + deb, 2), "fin": round(z[0] + fin, 2), "confiance": round(conf, 2), "source": "audio-recap",
            "detail": {"extraits": len(morceaux), "couvert_s": round(total, 1)}}


def _ecrire(c, p, res):
    for typ in ("intro", "recap", "generique_fin"):
        r = res.get(typ)
        if not r:
            c.execute("DELETE FROM repere WHERE chemin=? AND type=?", (p, typ))
            continue
        det = dict(r.get("detail") or {})
        if typ == "generique_fin":
            det["post_generique"] = bool(r.get("post_generique"))
        c.execute("INSERT OR REPLACE INTO repere VALUES (?,?,?,?,?,?,?,?)", (p, typ, r["debut"], r["fin"], r["confiance"], r["source"],
                                                                             json.dumps(det), int(time.time())))


def calculer_film(c, f):
    r = c.execute("SELECT info, duree, image FROM analyse WHERE chemin=?", (f["chemin"],)).fetchone()
    if not r or not r[0]:
        return
    i, duree = json.loads(r[0]), r[1]
    res = {k: v for k, v in R.reperes_chapitres(i.get("chapitres"), duree).items() if k == "generique_fin"}
    im = (json.loads(r[2]).get("res") if r[2] else None)
    if "generique_fin" not in res and im:
        res["generique_fin"] = dict(im, detail={"image": True, "post_debut": im.get("post_debut")})
    elif "generique_fin" in res and im:
        # bornes du chapitre (fiables), drapeau « scène post-générique probable » lu sur les images du défilement
        res["generique_fin"]["post_generique"] = bool(im.get("post_generique"))
        if im.get("post_generique"):
            res["generique_fin"]["detail"] = dict(res["generique_fin"].get("detail") or {}, post_debut=im.get("post_debut"))
    _ecrire(c, f["chemin"], res)
    c.commit()


# ---------------------------------------------------------------- file de travail
def fichiers_de(c, ou, params=()):
    cols = [d[0] for d in c.execute("SELECT * FROM fichier LIMIT 0").description]
    return [dict(zip(cols, r)) for r in c.execute("SELECT * FROM fichier WHERE " + ou, params).fetchall()]


def a_faire(c, f):
    r = c.execute("SELECT etat, taille, mtime, algo, essais FROM analyse WHERE chemin=?", (f["chemin"],)).fetchone()
    if not r:
        return True
    etat, taille, mtime, algo, essais = r
    if taille != f["taille"] or mtime != f["mtime"] or (algo or 0) < VERSION_ALGO or etat == "a_refaire":
        return True
    if etat == "echec":
        return (essais or 0) < 3
    return etat in ("info",)


def traiter_saison(c, serie, saison, budget):
    eps = sorted(fichiers_de(c, "serie=? AND saison=? AND genre='ep'", (serie, saison)), key=lambda f: (f["episode"] or 0, f["chemin"]))
    if not eps:
        return 0
    ext = []
    if len(eps) == 1:   # saison d'un seul épisode : on compare avec les saisons voisines (même générique le plus souvent)
        autres = fichiers_de(c, "serie=? AND saison!=? AND saison>0 AND genre='ep'", (serie, saison))
        autres.sort(key=lambda f: (abs((f["saison"] or 0) - saison), f["episode"] or 0))
        ext = autres[:3]
    lus = 0
    for f in eps + ext:
        if a_faire(c, f):
            analyser_fichier(c, f, budget)
            lus += 1
    calculer_groupe(c, eps, ext)
    c.execute("UPDATE analyse SET etat='fait' WHERE chemin IN (%s) AND etat IN ('lu','a_refaire')" % ",".join("?" * len(eps)), [f["chemin"] for f in eps])
    c.commit()
    return lus


def traiter_film(c, f, budget):
    if a_faire(c, f):
        analyser_fichier(c, f, budget)
    calculer_film(c, f)
    c.execute("UPDATE analyse SET etat='fait' WHERE chemin=? AND etat IN ('lu','a_refaire')", (f["chemin"],))
    c.commit()


def nom_serie(dossier):
    """Nom de dossier de série normalisé (sans année ni {tvdb-…}) : le Trident et la médiathèque nomment la même série différemment."""
    return re.sub(r"\s*(\(\d{4}\)|\{[^}]*\})", "", dossier).strip().lower()


def series_regardees(jours=60):
    """-> [(dossier de la série sur l'hôte, plus petite saison regardée)] d'après le journal de visionnage (épisodes avec fichier)."""
    chemin = PILE + "/config/demandes/data/visionnage/journal-2026.jsonl"
    seuil, res = time.time() - jours * 86400, {}
    try:
        for l in open(chemin, encoding="utf-8"):
            try:
                d = json.loads(l)
            except ValueError:
                continue
            f = d.get("fichier") or ""
            if d.get("type") != "episode" or (d.get("debut") or 0) < seuil or not f:
                continue
            h = hote(f).replace("/srv/media/trident/series/", "/srv/media/trident/Séries/", 1)
            morceaux = h.split("/")
            n = 6
            if len(morceaux) <= n:
                continue
            dossier = nom_serie(morceaux[n - 1])
            res[dossier] = min(res.get(dossier, 99), d.get("s") or 1)
    except OSError:
        return {}
    return res


def plan(c, mode):
    """-> liste ordonnée de tâches ('saison', serie, saison) / ('film', chemin)."""
    taches, vu = [], set()
    if mode == "nouveaux":
        series, films = nouveaux(c)
        for sid in series:
            for (serie, saison) in c.execute("SELECT DISTINCT serie, saison FROM fichier WHERE sonarr_serie=? AND ajoute>?", (sid, time.time() - 3 * 86400)):
                taches.append(("saison", serie, saison))
        for mid in films:
            for (p,) in c.execute("SELECT chemin FROM fichier WHERE radarr=?", (mid,)):
                taches.append(("film", p))
        return taches
    rows = c.execute("""SELECT f.genre, f.serie, f.saison, f.chemin, MIN(f.prio), MAX(f.debrid), MAX(f.ajoute)
                        FROM fichier f GROUP BY CASE WHEN f.genre='film' THEN f.chemin ELSE f.serie || '|' || f.saison END
                        ORDER BY MIN(f.prio), MAX(f.debrid), MAX(f.ajoute) DESC""").fetchall()
    # 22/12 : d'abord les séries réellement regardées (journal de visionnage, 60 jours), saison regardée et suivantes
    vues = series_regardees()
    if vues:
        def rang(r):
            m = r[3].split("/")
            smin = vues.get(nom_serie(m[5])) if len(m) > 6 and r[0] != "film" else None
            if smin is None or (r[2] or 0) < smin:
                return 2
            return 0 if (r[2] or 0) == smin else 1      # la saison regardée d'abord, puis les suivantes
        rows.sort(key=rang)       # tri stable : l'ordre ci-dessus est conservé à l'intérieur de chaque groupe
    for genre, serie, saison, chemin, prio, debrid, ajoute in rows:
        if genre == "film":
            f = fichiers_de(c, "chemin=?", (chemin,))[0]
            if a_faire(c, f):
                taches.append(("film", chemin))
        else:
            eps = fichiers_de(c, "serie=? AND saison=? AND genre='ep'", (serie, saison))
            if any(a_faire(c, f) for f in eps):
                taches.append(("saison", serie, saison))
    return taches


def executer(c, taches, budget):
    faits = 0
    try:
        for t in taches:
            if t[0] == "saison":
                n = traiter_saison(c, t[1], t[2], budget)
                if n:
                    log("saison %s S%02d : %d fichier(s) lus" % (t[1], t[2] or 0, n))
            else:
                f = fichiers_de(c, "chemin=?", (t[1],))
                if f:
                    traiter_film(c, f[0], budget)
            faits += 1
            if faits % 10 == 0:
                publier(c)
    except Arret as e:
        journaliser(c, "arrêt : %s (%d tâche(s) faites sur %d ; reprise au prochain passage)" % (e, faits, len(taches)))
    return faits


# ---------------------------------------------------------------- publication de l'instantané (lecture seule pour media-demandes)
def publier(c):
    sig = {}
    for p, typ, n, der in c.execute("SELECT chemin, type, COUNT(*), MAX(quand) FROM signalement GROUP BY chemin, type"):
        sig[(p, typ)] = (n, der)
    os.makedirs(os.path.dirname(PUBLIE), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".reperes.", suffix=".db", dir=os.path.dirname(PUBLIE))
    os.close(fd)
    try:
        d = sqlite3.connect(tmp)
        d.executescript("""CREATE TABLE r (chemin TEXT PRIMARY KEY, smb TEXT, genre TEXT, serie TEXT, titre TEXT, tvdb INTEGER, tmdb INTEGER,
                           saison INTEGER, episode INTEGER, episodes TEXT, sonarr_serie INTEGER, sonarr_ep TEXT, radarr INTEGER, kodi INTEGER,
                           duree REAL, etat TEXT, json TEXT);
                           CREATE TABLE meta (cle TEXT PRIMARY KEY, valeur TEXT);""")
        n, avec = 0, 0
        for f in fichiers_de(c, "1=1"):
            a = c.execute("SELECT duree, etat FROM analyse WHERE chemin=?", (f["chemin"],)).fetchone()
            reps = {}
            for typ, deb, fin, conf, src, det, maj in c.execute("SELECT type, debut, fin, confiance, source, detail, maj FROM repere WHERE chemin=?", (f["chemin"],)):
                det = json.loads(det or "{}")
                s = sig.get((f["chemin"], typ))
                if s and s[1] >= maj - 1:          # signalé après (ou pendant) ce calcul : confiance abaissée
                    conf = round(conf - 0.3 * s[0], 2)
                if conf < SEUIL:
                    continue
                r = {"debut": deb, "fin": fin, "confiance": conf, "source": src}
                if typ == "generique_fin":
                    r["post_generique"] = bool(det.get("post_generique"))
                reps[typ] = r
            if reps:
                avec += 1
            d.execute("INSERT INTO r VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (f["chemin"], smb(f["chemin"]), f["genre"], f["serie"], f["titre"], f["tvdb"], f["tmdb"], f["saison"], f["episode"], f["episodes"],
                       f["sonarr_serie"], f["sonarr_ep"], f["radarr"], f["kodi"], a[0] if a else None, a[1] if a else "a_faire", json.dumps(reps)))
            n += 1
        d.executescript("""CREATE INDEX i_tvdb ON r(tvdb, saison, episode); CREATE INDEX i_tmdb ON r(tmdb, saison, episode);
                           CREATE INDEX i_smb ON r(smb); CREATE INDEX i_kodi ON r(genre, kodi); CREATE INDEX i_radarr ON r(radarr);
                           CREATE INDEX i_serie ON r(serie, saison);""")
        d.execute("INSERT INTO meta VALUES ('maj', ?)", (str(int(time.time())),))
        d.execute("INSERT INTO meta VALUES ('seuil', ?)", (str(SEUIL),))
        d.execute("INSERT INTO meta VALUES ('compte', ?)", (json.dumps({"fichiers": n, "avec_repere": avec}),))
        d.commit()
        d.close()
        os.chmod(tmp, 0o644)
        try:
            os.chown(tmp, MEDIA_UID, MEDIA_GID)
        except OSError:
            pass
        os.replace(tmp, PUBLIE)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return n, avec


# ---------------------------------------------------------------- état
def etat(c):
    tot = dict(c.execute("SELECT genre, COUNT(*) FROM fichier GROUP BY genre").fetchall())
    print("Catalogue : %d épisodes, %d films" % (tot.get("ep", 0), tot.get("film", 0)))
    for g in ("ep", "film"):
        lus = c.execute("SELECT COUNT(*), SUM(a.octets), SUM(a.secondes) FROM analyse a JOIN fichier f USING(chemin) WHERE f.genre=? AND a.etat IN ('fait','lu','ignore')", (g,)).fetchone()
        print("  %s analysés : %d (%.1f Go lus, %.0f s)" % (g, lus[0], (lus[1] or 0) / 1e9, lus[2] or 0))
        for typ in ("intro", "recap", "generique_fin"):
            n = c.execute("SELECT COUNT(*) FROM repere r JOIN fichier f USING(chemin) WHERE f.genre=? AND r.type=? AND r.confiance>=?", (g, typ, SEUIL)).fetchone()[0]
            if n or g == "ep" or typ == "generique_fin":
                print("    %-14s fiables : %d" % (typ, n))
    ech = c.execute("SELECT COUNT(*) FROM analyse WHERE etat='echec'").fetchone()[0]
    print("Échecs de lecture : %d" % ech)
    for h, de, lo in c.execute("SELECT heure, debrid, local FROM debit ORDER BY heure DESC LIMIT 6"):
        print("  débit %s : AllDebrid %.2f Go, local %.2f Go" % (h, de / 1e9, lo / 1e9))
    for q, t in c.execute("SELECT quand, texte FROM journal ORDER BY quand DESC LIMIT 5"):
        print("  %s %s" % (time.strftime("%d/%m %H:%M", time.localtime(q)), t))


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--etat", "--retour", "--publier"):
        print(__doc__)
        return 2
    if a[0] == "--retour":
        import subprocess
        for u in ("media-reperes.timer", "media-reperes-nouveaux.timer"):
            subprocess.run(["systemctl", "disable", "--now", u], capture_output=True)
        dest = PILE + "/sauvegardes/reperes-retour-" + time.strftime("%Y%m%d-%H%M%S")
        os.makedirs(dest, exist_ok=True)
        for p in (BASE, BASE + "-wal", BASE + "-shm", PUBLIE):
            if os.path.exists(p):
                os.rename(p, os.path.join(dest, os.path.basename(p)))
        print("minuteries coupées ; base et instantané mis de côté dans %s (l'API répond « aucun repère »)" % dest)
        return 0
    verrous.sigterm()
    os.makedirs(os.path.dirname(VERROU), exist_ok=True)
    lk = open(VERROU, "w")
    try:
        fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("un autre calcul de repères est en cours : rien à faire")
        return 0
    lk.write("reperes-calcul pid %d\n" % os.getpid())
    lk.flush()
    c = base() if a[0] != "--simuler" else None
    if a[0] == "--etat":
        etat(c)
        return 0
    if a[0] == "--publier":
        print("publié : %d fichiers, %d avec au moins un repère fiable" % publier(c))
        return 0
    jusqua = None
    if "--jusqua" in a:
        h, m = map(int, a[a.index("--jusqua") + 1].split(":"))
        fin = datetime.datetime.now().replace(hour=h, minute=m, second=0)
        if fin < datetime.datetime.now():
            fin += datetime.timedelta(days=1)
        jusqua = fin.timestamp()
    maxf = int(a[a.index("--max-fichiers") + 1]) if "--max-fichiers" in a else None
    mode = "nouveaux" if "--nouveaux" in a else "nuit"
    simuler = a[0] == "--simuler"
    if simuler:
        c = sqlite3.connect(":memory:")       # simulation : copie en mémoire, aucune écriture dans la base réelle
        if os.path.exists(BASE):
            src = sqlite3.connect("file:%s?mode=ro" % BASE, uri=True)
            src.backup(c)
            src.close()
        base(c)
    if not simuler:
        lire_signalements(c)
    t0 = time.time()
    if "--serie" in a:
        sid = int(a[a.index("--serie") + 1])
        catalogue(c, avec_kodi=False) if not c.execute("SELECT 1 FROM fichier WHERE sonarr_serie=?", (sid,)).fetchone() else None
        saisons = [int(a[a.index("--saison") + 1])] if "--saison" in a else [s for (s,) in c.execute("SELECT DISTINCT saison FROM fichier WHERE sonarr_serie=? ORDER BY saison", (sid,))]
        taches = [("saison", "sonarr:%d" % sid, s) for s in saisons]
    elif "--film" in a:
        fid = int(a[a.index("--film") + 1])
        catalogue(c, avec_kodi=False) if not c.execute("SELECT 1 FROM fichier WHERE radarr=?", (fid,)).fetchone() else None
        taches = [("film", p) for (p,) in c.execute("SELECT chemin FROM fichier WHERE radarr=?", (fid,))]
    else:
        catalogue(c, avec_kodi=(mode == "nuit"))
        taches = plan(c, mode)
    if simuler:
        nb_f = sum(1 for t in taches if t[0] == "film")
        print("Simulation (%s) : %d tâche(s) : %d saison(s), %d film(s) ; rien n'est lu ni écrit." % (mode, len(taches), len(taches) - nb_f, nb_f))
        for t in taches[:25]:
            print("  ", t)
        return 0
    if mode == "nouveaux" and not taches:
        return 0
    budget = Budget(c, jusqua, maxf if maxf is not None else (40 if mode == "nouveaux" else None), attendre=(mode == "nuit" and "--serie" not in a and "--film" not in a))
    faits = executer(c, taches, budget)
    n, avec = publier(c)
    journaliser(c, "passage %s : %d tâche(s) sur %d, %d fichier(s) lus, %.0f s ; publié %d fichiers dont %d avec repère fiable"
                % (mode, faits, len(taches), budget.n, time.time() - t0, n, avec))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
