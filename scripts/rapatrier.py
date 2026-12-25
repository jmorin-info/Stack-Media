#!/usr/bin/env python3
"""rapatrier.py : « Garder sur le disque » — remplace un lien AllDebrid par une copie locale identique à l'octet (rapatriement-20261219).

Décisions de jmorin (19/12/2026) : cible = le pool /srv/media/library (mergerfs ; une ou plusieurs branches) ; déclenchement UNIQUEMENT à la
demande, titre par titre (bouton 8480, menu Kodi, ou cette commande) ; TOUJOURS la meilleure version : les mises à niveau Radarr/Sonarr ne
sont pas bloquées ; si un titre gardé redevient un lien AllDebrid (nouvelle version), --surveiller remet un ticket en file et la nouvelle
version est rapatriée à son tour (après contrôle de la place). La copie locale remplacée part dans la corbeille habituelle de Radarr/Sonarr.
Qualité : copie à l'octet, jamais de réencodage ni de remux.

Usage (simulation par défaut : rien n'est écrit sans --appliquer)
  rapatrier.py --ajouter film:<radarrId> | episode:<sonarrEpisodeId> | serie:<sonarrSeriesId> [saison]   [--appliquer]
  rapatrier.py --traiter  [--appliquer] [--attendre] [--un] [--debit MO_S] [--source webdav|montage]
                          accepte les demandes neuves (file/ -> a-traiter/, file/ toujours vidé), puis traite UN ticket à la fois sous flock ;
                          --attendre (unité media-rapatriement.service) : attend le verrou au lieu de rendre la main
  rapatrier.py --retour <film:ID | episode:ID | serie:ID[:saison] | mot du titre>   [--appliquer] [--forcer-lien]
                          refait le lien AllDebrid d'origine, remet le chemin Radarr (cas Trident) et la fiche Kodi, copie locale en corbeille ;
                          refusé si le fichier courant n'est plus la copie rapatriée (meilleure version importée depuis) ;
                          --forcer-lien : titre retiré de Radarr/Sonarr, remet quand même le lien si la cible AllDebrid existe
  rapatrier.py --surveiller [--appliquer]    minuterie horaire : nouvelle version redevenue un lien -> ticket ; reprises ; étapes Kodi reportées
  rapatrier.py --reconstruire-registre [--appliquer]   refait registre.json depuis registre-historique.jsonl et l'état réel (lecture Radarr/Sonarr)
  rapatrier.py --etat                        état JSON (file, en cours avec %, attente, registre, derniers résultats) : lecture seule

Journal d'intention : chaque étape risquée (os.replace, PUT Radarr, RefreshMovie, fiche Kodi) est précédée de l'écriture de l'entrée du registre
(etat « bascule », etape, cible d'origine, taille, sha256, chemins avant/après) ; une reprise (--traiter ou --surveiller) termine l'opération
ou la défait. Registre illisible : aucune écriture, alerte ntfy, code 3 ; --reconstruire-registre.
Codes de sortie : 0 fait, 1 refus, 2 usage, 3 registre illisible.

Corrections du 19/12 (2e relecture, N1 à N7, P2) :
- cas Trident, Radarr injoignable après le PUT : la copie n'est JAMAIS retirée tant que Radarr n'a pas été remis sur le chemin d'origine
  ET relu par GET ; sinon l'entrée reste « bascule / put_radarr » (attente_radarr), copie gardée, et la reprise (--traiter ou --surveiller)
  termine ou défait dès que Radarr répond ;
- --retour Trident terminé par une reprise : même état « retour_kodi » que le chemin normal, fiche Kodi rejouée sous les gardes Kodi,
  au plus RAPATRIER_KODI_ESSAIS échecs puis echec_definitif avec alerte ;
- identité d'une copie = contenu (sha256, taille) + id du fichier Radarr/Sonarr, pas le chemin : un renommage met le chemin à jour ;
  « nouvelle_locale » (nouvelle version déjà en vrai fichier) n'est pas un cul-de-sac : une version suivante en lien est remise en file ;
- refus PASSAGERS (cible AllDebrid muette, taille incohérente, WebDAV instable, disque occupé, Radarr/Sonarr injoignable, vérification
  ratée) : l'intention reste, nouvel essai par --surveiller avec un délai croissant, au plus RAPATRIER_PASSAGERS_MAX fois, puis
  « echec_definitif » avec notification ; seuls les refus définitifs (titre absent, place insuffisante…) la retirent ;
- validation d'une demande : toute exception (IncompleteRead, AttributeError…) écarte la demande concernée (rejets/), sans planter.
États visibles (etat.json, « titres ») : demande, en_file, en_cours (pct), sur_le_disque, nouvelle_version_en_cours,
nouvelle_version_locale, echec_a_reessayer, echec_definitif (+ retour_en_cours, rare).

Copie : source = WebDAV local de Decypharr (http://127.0.0.1:8282/webdav/, mesuré 174 Mo/s sans écriture disque le 19/12) sinon le
montage rclone /srv/media/debrid (écrit deux fois sur le disque : cache VFS + copie). Écriture dans « .<nom>.rapatriement.part » du dossier
cible SUR LA BRANCHE mergerfs qui porte le lien, SHA-256 pendant la copie, fsync, relecture du disque après posix_fadvise(DONTNEED) et
comparaison, 5 échantillons comparés à la source, ffprobe avant/après identiques (pistes, codecs, HDR/DV, durée), media:media, droits 0664,
date d'origine, bascule os.replace + fsync du dossier. Débit limité (80 Mo/s), nice 19 / ionice idle, pause tant que la box lit
(Player.GetActivePlayers toutes les 30 s) puis reprise au même octet, points de reprise fsyncés (reprise après coupure), refus si la place
libre de la branche tomberait sous minfreespace + 200 Go, report si le disque est déjà occupé par un autre gros transfert.
Toute anomalie : le lien d'origine reste intact, le .part est supprimé, ticket en échec avec la raison, notification ntfy.

Cas « lien sur le pool » : remplacement en place (même chemin), RefreshMovie/RefreshSeries de contrôle, contrôle d'intégrité forcé.
Cas « film lié depuis le Trident » : copie vers /srv/media/library/movies/<dossier>/, chemin Radarr changé (moveFiles=false), RefreshMovie,
contrôle de movieFile ; Kodi : scan ciblé du nouveau dossier, report vu/reprise/dateadded, VideoLibrary.RemoveMovie de l'ancienne fiche
(KODI-VERROU pris, jamais pendant une lecture, jamais VideoLibrary.Clean) ; ensuite seulement, l'ancien lien part dans la corbeille Radarr.
Cas « série liée depuis le Trident » (titans-disque-20261222) : remplacement EN PLACE sur le Trident, au même chemin (comme le cas pool) :
le chemin Sonarr de la série, les fiches Kodi, l'état vu et les points de reprise ne bougent pas ; aucune écriture vers Kodi. Place :
refus si la place libre du Trident tomberait sous RAPATRIER_MARGE_TRIDENT_GO (300 Go). Retour : lien remis au même chemin, copie dans
<Trident>/.corbeille/sonarr/ (même disque, aucune purge automatique).
Secrets lus dans secrets/*.env, jamais affichés ni passés en argument. Lancer avec python3 -I.
"""
import base64, ctypes, datetime, errno, fcntl, glob, hashlib, json, os, random, re, shutil, signal, socket, subprocess, sys, tempfile, time
import http.client, urllib.error, urllib.parse, urllib.request
try:                                                             # ia-autour-20261225 : la décision est DITE (journal de nuit), jamais devinée
    sys.path.append('/srv/media-stack/scripts/intelligence'); import journal_ecrire as JE
except Exception:                                                # le journal ne doit jamais empêcher la tâche de tourner
    class JE:
        decision = staticmethod(lambda *a, **k: False)

# ---------------------------------------------------------------------------------------------------------------- réglages
E = os.environ.get
PILE = E("RAPATRIER_PILE", "/srv/media-stack")
SECRETS = E("RAPATRIER_SECRETS", PILE + "/secrets")
DONNEES = E("RAPATRIER_DONNEES", PILE + "/config/rapatriement")
POOL = E("RAPATRIER_POOL", "/srv/media/library").rstrip("/")
TRIDENT_FILMS = E("RAPATRIER_TRIDENT_FILMS", "/srv/media/trident/Films").rstrip("/")
TRIDENT_SERIES = E("RAPATRIER_TRIDENT_SERIES", "/srv/media/trident/Séries").rstrip("/")
TRIDENT_RACINE = os.path.dirname(TRIDENT_SERIES)                       # racine du disque Trident (même système de fichiers que Séries)
DEBRID_HOTE = E("RAPATRIER_DEBRID_HOTE", "/srv/media/debrid").rstrip("/") + "/"
DEBRID_CONT = "/mnt/debrid/"
WEBDAV = E("RAPATRIER_WEBDAV", "http://127.0.0.1:8282/webdav/")         # = /mnt/debrid/alldebrid/ (rclone.conf de Decypharr)
RADARR = E("RAPATRIER_RADARR", "http://127.0.0.1:7878/api/v3")
SONARR = E("RAPATRIER_SONARR", "http://127.0.0.1:8989/api/v3")
NTFY = E("RAPATRIER_NTFY", "http://127.0.0.1:2586")
KODI_URLS = [u for u in E("RAPATRIER_KODI_URLS", "").split(",") if u]  # vide = COREELEC_HOST (+ COREELEC_HOST_SECOURS) des secrets
KODI_VERROU = E("RAPATRIER_KODI_VERROU", PILE + "/KODI-VERROU")
INTEGRITE_ETAT = E("RAPATRIER_INTEGRITE_ETAT", PILE + "/config/integrite/etat.json")
SYSTEMCTL = E("RAPATRIER_SYSTEMCTL", "1") == "1"                       # 0 = banc (pas de systemctl is-active)
SONDE = E("RAPATRIER_SONDE", "")                                        # vide = ffprobe du conteneur media-dovi:1 (sans réseau)
STATION = E("KIT_STATION_IP", "10.0.0.10")
APP_DIR = E("RAPATRIER_APP", PILE + "/config/demandes/data/rapatriement")   # créé par la session principale (route /api/garder-local)
MEDIA_UID, MEDIA_GID = int(E("RAPATRIER_UID", "985")), int(E("RAPATRIER_GID", "966"))
DEBIT_MO = float(E("RAPATRIER_DEBIT_MO", "80"))
try:                                                                    # socle-20261224 (constat 5) : seuils partagés
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
    import seuils_espace
    _SEUILS = seuils_espace.lire()
except Exception:
    _SEUILS = {"trident": {"arret_go": 300}, "pool": {"marge_go": 200}}
MARGE = int(float(E("RAPATRIER_MARGE_GO", str(_SEUILS["pool"]["marge_go"]))) * 1e9)
MARGE_TRIDENT = int(float(E("RAPATRIER_MARGE_TRIDENT_GO", str(_SEUILS["trident"]["arret_go"]))) * 1e9)   # place libre gardée sur le Trident (séries rapatriées en place)
MINFREE_DEFAUT = 100 * 1024 ** 3
INTERVALLE_LECTURE = float(E("RAPATRIER_INTERVALLE_LECTURE", "30"))
PAUSE_MAX = float(E("RAPATRIER_PAUSE_MAX_H", "6")) * 3600
POINT = int(float(E("RAPATRIER_POINT_MO", "512")) * 1024 * 1024)       # point de reprise fsyncé tous les N Mio
SEUIL_OCCUPATION = float(E("RAPATRIER_SEUIL_OCCUPATION", "0.5"))       # disque occupé à plus de 50 % = autre gros transfert
PROC_DISKSTATS = E("RAPATRIER_PROC_DISKSTATS", "/proc/diskstats")
DISQUE_FORCE = E("RAPATRIER_DISQUE", "")
TENTATIVES_MAX = 3                     # interruptions réelles (coupure, plantage) ; les reports (lecture, disque occupé) sont comptés à part
KODI_ESSAIS_MAX = int(E("RAPATRIER_KODI_ESSAIS", "5"))
ECHECS_MAX = 3                         # relances automatiques d'une demande en échec sur la même version
PASSAGERS_MAX = int(E("RAPATRIER_PASSAGERS_MAX", "6"))                 # nouveaux essais après un refus passager, puis echec_definitif
PASSAGER_DELAI_S = float(E("RAPATRIER_PASSAGER_DELAI_S", "900"))        # 15 min, 30, 1 h, 2 h, 4 h, 8 h (délai croissant)
PASSAGER_DELAI_MAX_S = float(E("RAPATRIER_PASSAGER_DELAI_MAX_S", str(8 * 3600)))
DIFFEREE_MAX_S = 24 * 3600             # demande 8480 différée (Radarr/Sonarr injoignable) plus de 24 h : écartée avec notification
BLOC = 8 * 1024 * 1024

FILE, ENCOURS, ATTENTE, TERMINES = (DONNEES + d for d in ("/file", "/en-cours", "/attente", "/termines"))
A_TRAITER = DONNEES + "/a-traiter"     # file interne : file/ ne reçoit que les demandes neuves et est vidé aussitôt (unité .path)
REJETS = DONNEES + "/rejets"           # tickets ou demandes illisibles, écartés (jamais laissés dans un dossier surveillé)
DIFFEREES = DONNEES + "/demandes-differees"   # demandes de la page 8480 non résolues (Radarr/Sonarr injoignable) : reprises plus tard
REGISTRE = DONNEES + "/registre.json"
HISTO = DONNEES + "/registre-historique.jsonl"
ETAT_PUB = DONNEES + "/etat.json"
JOURNAL = DONNEES + "/journal.log"
VERROU = DONNEES + "/.verrou"
VERROU_FILE = DONNEES + "/.verrou-file"
VERROU_REG = DONNEES + "/.verrou-registre"
ARR_HOTE = [("/data/library/", POOL + "/"), ("/data/trident/films/", TRIDENT_FILMS + "/"), ("/data/trident/series/", TRIDENT_SERIES + "/")]
SMB = [("smb://%s/media/" % STATION, POOL + "/"), ("smb://%s/trident/films/" % STATION, TRIDENT_FILMS + "/"),
       ("smb://%s/trident/series/" % STATION, TRIDENT_SERIES + "/")]
VIDEO = re.compile(r"\.(mkv|mp4|avi|m2ts|ts|m4v|mov|wmv|mpg|mpeg|webm|iso)$", re.I)
ANNEXES = re.compile(r"\.(nfo|srt|ass|ssa|sub|idx|sup|jpg|jpeg|png|tbn|xml)$", re.I)

APPLIQUER = False
ARRET = {"v": False}
VERROU_TENU = {"v": False}                # ce processus tient le verrou de traitement (aucun autre ne copie ni ne bascule)
COUPURE = set(filter(None, E("RAPATRIER_COUPURE", "").split(",")))   # BANC SEULEMENT : SIGKILL simulé à ce point


class Refus(Exception):
    """Demande impossible ou dangereuse : rien n'a été modifié."""


class Report(Exception):
    """Conditions du moment défavorables (lecture, disque occupé, verrou) : nouvel essai plus tard ; le .part est gardé pour reprise."""


class Echec(Exception):
    """Anomalie pendant le traitement : le lien d'origine est intact, le .part est supprimé."""


class Anomalie(Exception):
    """État inattendu pendant une reprise (fichier en place d'empreinte inconnue) : entrée « a_examiner », rien n'est touché."""


class RegistreIllisible(Exception):
    """registre.json existe mais ne se lit pas : aucune écriture (sinon les autres entrées seraient perdues)."""


class Injoignable(Refus):
    """--retour impossible pour l'instant : Radarr/Sonarr injoignable AVANT toute écriture (rien n'est fait). Ticket de la page :
    « a_reessayer » (nouvel essai automatique) ; ligne de commande : refus clair, code 1."""


class Passager(Exception):
    """Refus ou échec dû à un état TRANSITOIRE (cible AllDebrid muette, taille pas encore rafraîchie, WebDAV instable, disque occupé,
    Radarr/Sonarr injoignable, vérification ratée) : le lien d'origine est intact, l'intention « garder » est gardée, nouvel essai par
    --surveiller avec un délai croissant, au plus PASSAGERS_MAX fois. garder_part : le .part est sain (point fsyncé), il sert à la reprise."""
    def __init__(self, msg, garder_part=False):
        super().__init__(msg)
        self.garder_part = garder_part


def injoignable(x):
    """Erreur réseau qui dit « le service ne répond pas pour l'instant » (et non « réponse invalide ») ?"""
    if isinstance(x, urllib.error.HTTPError):
        return x.code >= 500 or x.code in (408, 429)
    return isinstance(x, (urllib.error.URLError, ConnectionError, TimeoutError, socket.timeout))


RESEAU = (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError, socket.timeout)


class Verrou:
    """flock court sur un fichier dédié (file d'entrée, registre)."""
    def __init__(self, chemin):
        self.chemin = chemin

    def __enter__(self):
        if not APPLIQUER:
            return self
        os.makedirs(os.path.dirname(self.chemin), exist_ok=True)
        self.f = open(self.chemin, "a")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        if APPLIQUER:
            self.f.close()


# ---------------------------------------------------------------------------------------------------------------- outils
def log(m):
    ligne = "%s %s%s" % (time.strftime("%F %T"), "" if APPLIQUER else "[simulation] ", m)
    print(ligne, flush=True)
    if APPLIQUER:
        try:
            os.makedirs(DONNEES, exist_ok=True)
            if os.path.exists(JOURNAL) and os.path.getsize(JOURNAL) > 2 * 1024 * 1024:
                os.replace(JOURNAL, JOURNAL + ".1")
            with open(JOURNAL, "a", encoding="utf-8") as f:
                f.write(ligne + "\n")
        except OSError:
            pass


_SEC = {}


def sec(cle):
    if not _SEC:
        for fic in ("apps.env", "media.env"):
            try:
                for l in open(os.path.join(SECRETS, fic), encoding="utf-8"):
                    l = l.strip()
                    if "=" in l and not l.startswith("#"):
                        k, v = l.split("=", 1)
                        _SEC.setdefault(k.replace("export ", ""), v.strip().strip('"').strip("'"))
            except OSError:
                pass
    return _SEC.get(cle, "")


def lire_json(p, defaut):
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, type(defaut)) else defaut
    except (OSError, ValueError):
        return defaut


def ecrire_json(p, d, mode=0o644, media=False, compact=False):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".%s." % os.path.basename(p), dir=os.path.dirname(p))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            if compact:
                json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
            else:
                json.dump(d, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        if media:
            try:
                os.chown(tmp, MEDIA_UID, MEDIA_GID)
            except OSError:
                pass
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def fsync_dossier(d):
    fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def coupure(point):
    """Banc : coupure brutale (SIGKILL) au point nommé, pour prouver la reprise ; RAPATRIER_COUPURE vide en production."""
    if point in COUPURE:
        os.kill(os.getpid(), signal.SIGKILL)


def go(n):
    return "%.2f Go" % (n / 1e9)


def hote(c):
    for a, h in ARR_HOTE:
        if (c or "").startswith(a):
            return h + c[len(a):]
    return None


def arr_chemin(h):
    for a, b in ARR_HOTE:
        if (h or "").startswith(b):
            return a + h[len(b):]
    return None


def cible_hote(cible):
    return DEBRID_HOTE + cible[len(DEBRID_CONT):] if cible.startswith(DEBRID_CONT) else None


def cible_webdav(cible):
    p = DEBRID_CONT + "alldebrid/"
    return WEBDAV + urllib.parse.quote(cible[len(p):]) if cible.startswith(p) else None


def smb(h):
    for s, b in SMB:
        if h.startswith(b):
            return s + h[len(b):]
    return None


def est_lien_debrid(h):
    return os.path.islink(h) and os.readlink(h).startswith(DEBRID_CONT)


# ---------------------------------------------------------------------------------------------------------------- Radarr / Sonarr
def api(base, cle, methode, chemin, corps=None, delai=120):
    if methode != "GET" and not APPLIQUER:
        raise RuntimeError("écriture %s %s refusée en simulation" % (methode, chemin))
    req = urllib.request.Request(base + chemin, method=methode, data=None if corps is None else json.dumps(corps).encode(),
                                 headers={"X-Api-Key": sec(cle), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=delai) as r:
        b = r.read()
    return json.loads(b) if b else None


def radarr(m, c, corps=None):
    return api(RADARR, "RADARR_API_KEY", m, c, corps)


def sonarr(m, c, corps=None):
    return api(SONARR, "SONARR_API_KEY", m, c, corps)


def commande(service, corps, delai=900):
    """Lance une commande Radarr/Sonarr et attend sa fin. -> statut final."""
    f = radarr if service == "radarr" else sonarr
    c = f("POST", "/command", corps)
    t0 = time.time()
    while time.time() - t0 < delai:
        time.sleep(2)
        st = f("GET", "/command/%d" % c["id"]).get("status")
        if st in ("completed", "failed", "aborted", "cancelled", "orphaned"):
            return st
    return "délai dépassé"


def ids_de(item):
    return {k: item.get(k) for k in ("radarr_id", "tmdb_id", "sonarr_episode_id", "sonarr_serie_id", "tvdb_id", "saison", "episode") if item.get(k) is not None}


class TitreAbsent(Refus):
    """Le titre n'existe plus dans Radarr/Sonarr (HTTP 404)."""


def resoudre(cle):
    """cle 'film:ID' | 'episode:ID' -> dict de l'élément tel que Radarr/Sonarr le voient (lecture seule). TitreAbsent si 404."""
    try:
        return _resoudre(cle)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise TitreAbsent("%s n'existe plus dans %s (titre supprimé ?)" % (cle, "Radarr" if cle.startswith("film:") else "Sonarr"))
        raise


def _resoudre(cle):
    genre, ident = cle.split(":", 1)
    ident = int(ident)
    if genre == "film":
        m = radarr("GET", "/movie/%d" % ident)
        f = m.get("movieFile") or {}
        return {"cle": cle, "type": "film", "radarr_id": m["id"], "tmdb_id": m.get("tmdbId"), "titre": "%s (%s)" % (m.get("title"), m.get("year")),
                "dossier_arr": m.get("path"), "fichier_id": f.get("id"), "chemin_arr": f.get("path"), "taille_arr": f.get("size"), "brut": m}
    if genre == "episode":
        e = sonarr("GET", "/episode/%d" % ident)
        s = sonarr("GET", "/series/%d" % e["seriesId"])
        f = sonarr("GET", "/episodefile/%d" % e["episodeFileId"]) if e.get("episodeFileId") else {}
        return {"cle": cle, "type": "episode", "sonarr_episode_id": e["id"], "sonarr_serie_id": s["id"], "tvdb_id": s.get("tvdbId"),
                "tmdb_id": s.get("tmdbId"), "saison": e.get("seasonNumber"), "episode": e.get("episodeNumber"),
                "titre": "%s S%02dE%02d" % (s.get("title"), e.get("seasonNumber") or 0, e.get("episodeNumber") or 0),
                "dossier_arr": s.get("path"), "fichier_id": f.get("id"), "chemin_arr": f.get("path"), "taille_arr": f.get("size")}
    raise Refus("clé inconnue : %s" % cle)


def episodes_serie(serie_id, saison=None):
    s = sonarr("GET", "/series/%d" % serie_id)
    eps = [e for e in sonarr("GET", "/episode?seriesId=%d" % serie_id) if e.get("episodeFileId") and e.get("seasonNumber", 0) > 0]
    if saison is not None:
        eps = [e for e in eps if e["seasonNumber"] == saison]
    fichiers = {f["id"]: f for f in sonarr("GET", "/episodefile?seriesId=%d" % serie_id)}
    return s, [(e, fichiers.get(e["episodeFileId"])) for e in sorted(eps, key=lambda e: (e["seasonNumber"], e["episodeNumber"]))]


# ---------------------------------------------------------------------------------------------------------------- mergerfs
def branches():
    """Branches RW du pool (xattr de mergerfs) ; un dossier ordinaire (banc) = une seule branche, lui-même."""
    try:
        brut = os.getxattr(POOL + "/.mergerfs", "user.mergerfs.branches").decode()
    except OSError:
        return [POOL]
    out = []
    for b in brut.split(":"):
        chemin, _, mode = b.partition("=")
        if chemin and (mode or "RW").upper().startswith("RW"):
            out.append(chemin.rstrip("/"))
    return out or [POOL]


def minfreespace():
    try:
        return int(os.getxattr(POOL + "/.mergerfs", "user.mergerfs.minfreespace").decode())
    except (OSError, ValueError):
        return MINFREE_DEFAUT if POOL == "/srv/media/library" else 0


def libre(chemin):
    st = os.statvfs(chemin)
    return st.f_bavail * st.f_frsize


def rel_pool(h):
    return h[len(POOL) + 1:] if h.startswith(POOL + "/") else None


def trident_vers_pool(h):
    """socle-20261224 (constat 4) : fichier d'une série du Trident dont un dossier parent est un LIEN vers le pool (déplacement vers le WD du 24/12 :
    /srv/media/trident/Séries/<série> -> /data/library/trident-series/<série>). -> chemin réel du fichier SUR LE POOL, ou None s'il est
    vraiment sur le Trident. La cible peut être écrite avec le chemin des conteneurs (/data/library/…) ou celui de l'hôte."""
    if not (h or "").startswith(TRIDENT_SERIES + "/"):
        return None
    parts = h[len(TRIDENT_SERIES) + 1:].split("/")
    cur = TRIDENT_SERIES
    for i, part in enumerate(parts[:-1]):
        cur = os.path.join(cur, part)
        if os.path.islink(cur):
            c = os.readlink(cur)
            c = hote(c) or c
            p = os.path.join(c, *parts[i + 1:])
            return p if rel_pool(p) else None
    return None


def branche_de(rel):
    """Branche du pool qui porte déjà `rel` (la première) ; None si aucune."""
    avec = [b for b in branches() if os.path.lexists(os.path.join(b, rel))]
    return avec[0] if avec else None


def seuil_branche():
    return minfreespace() + MARGE


def disque_de(chemin):
    """Nom du disque (diskstats) qui porte `chemin` : sdc pour sdc1 ; None si inconnu (tmpfs, fuse)."""
    if DISQUE_FORCE:
        return DISQUE_FORCE
    try:
        st = os.stat(chemin)
        p = os.path.realpath("/sys/dev/block/%d:%d" % (os.major(st.st_dev), os.minor(st.st_dev)))
        if os.path.exists(p + "/partition"):
            p = os.path.dirname(p)
        return os.path.basename(p)
    except OSError:
        return None


def occupation(disque, duree=3.0):
    """Part du temps où le disque est occupé (io_ticks de /proc/diskstats) sur `duree` secondes ; None si illisible."""
    def ticks():
        for l in open(PROC_DISKSTATS):
            p = l.split()
            if len(p) > 12 and p[2] == disque:
                return int(p[12])
        return None
    try:
        a = ticks()
        if a is None:
            return None
        time.sleep(duree)
        b = ticks()
    except OSError:
        return None
    if b is None:
        return None
    return max(0.0, (b - a) / (duree * 1000.0))


# ---------------------------------------------------------------------------------------------------------------- Kodi (box)
def kodi_urls():
    if KODI_URLS:
        return KODI_URLS
    if os.path.exists(PILE + "/config/BOX-ABSENTE"):   # box-absence-20261224 : pause d'absence, aucune requête (= box injoignable)
        return []
    return ["http://%s:8080/jsonrpc" % h for h in (sec("COREELEC_HOST"), sec("COREELEC_HOST_SECOURS")) if h]


def kodi(methode, params=None, delai=30, url=None, ecriture=False):
    if ecriture and not APPLIQUER:
        raise RuntimeError("écriture Kodi %s refusée en simulation" % methode)
    auth = base64.b64encode(("%s:%s" % (sec("KODI_WEB_USER"), sec("KODI_WEB_PASSWORD"))).encode()).decode()
    derniere = None
    for u in ([url] if url else kodi_urls()):
        try:
            req = urllib.request.Request(u, json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params or {}}).encode(),
                                         {"Content-Type": "application/json", "Authorization": "Basic " + auth})
            rep = json.load(urllib.request.urlopen(req, timeout=delai))
            if "error" in rep:
                raise RuntimeError("%s : %s" % (methode, json.dumps(rep["error"])[:200]))
            return rep.get("result")
        except (OSError, ValueError) as e:
            derniere = e
            continue
    raise ConnectionError("Kodi injoignable (%s)" % type(derniere).__name__)


def lecture_en_cours():
    """True si la box lit quelque chose ; False sinon ou si elle est injoignable (éteinte)."""
    try:
        return bool(kodi("Player.GetActivePlayers", delai=8))
    except ConnectionError:
        return False
    except Exception:
        return True          # réponse anormale : prudence


class VerrouKodi:
    """KODI-VERROU (protocole de la pile) : pris en O_EXCL, rendu à la sortie ; tenu par un autre = Report."""
    def __enter__(self):
        if not APPLIQUER:
            return self
        if os.path.exists(KODI_VERROU):
            try:
                sys.path.insert(0, PILE + "/scripts")
                sys.dont_write_bytecode = True                     # pas de __pycache__ laissé dans scripts/
                import verrous
                verrous.surveiller(KODI_VERROU, journal=log)       # retire un verrou PÉRIMÉ (pid mort) avec alerte
            except Exception:
                pass
        try:   # notre propre verrou laissé par une coupure (kill -9) : pid mort -> retiré
            porteur = open(KODI_VERROU, encoding="utf-8", errors="replace").read(200)
            m = re.match(r"rapatriement .* pid (\d+)", porteur)
            if m and not os.path.exists("/proc/%s" % m.group(1)):
                os.remove(KODI_VERROU)
                log("  KODI-VERROU périmé du rapatriement (pid %s mort) retiré" % m.group(1))
        except OSError:
            pass
        try:
            fd = os.open(KODI_VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o664)
        except FileExistsError:
            porteur = open(KODI_VERROU, encoding="utf-8", errors="replace").read(80).strip()
            raise Report("KODI-VERROU tenu (%s)" % porteur)
        os.write(fd, ("rapatriement %s pid %d\n" % (time.strftime("%F %T"), os.getpid())).encode())
        os.close(fd)
        self.pris = True
        return self

    def __exit__(self, *a):
        if APPLIQUER and getattr(self, "pris", False):
            try:
                if open(KODI_VERROU, encoding="utf-8").read().startswith("rapatriement") and \
                        ("pid %d" % os.getpid()) in open(KODI_VERROU, encoding="utf-8").read():
                    os.remove(KODI_VERROU)
            except OSError:
                pass


PROPS_FILM = ["file", "title", "playcount", "resume", "lastplayed", "dateadded", "userrating", "tag"]


def kodi_film_par_fichier(chemin_smb):
    nom = chemin_smb.rsplit("/", 1)[-1]
    r = kodi("VideoLibrary.GetMovies", {"properties": PROPS_FILM, "filter": {"field": "filename", "operator": "is", "value": nom}}) or {}
    return [m for m in r.get("movies") or [] if m.get("file") == chemin_smb]


def kodi_ecrire(methode, params):
    if lecture_en_cours():
        raise Report("lecture démarrée sur la box : écriture Kodi reportée")
    return kodi(methode, params, delai=60, ecriture=True)


def kodi_attendre_scan(t0, max_s=900):
    time.sleep(1)
    while (kodi("XBMC.GetInfoBooleans", {"booleans": ["Library.IsScanningVideo"]}) or {}).get("Library.IsScanningVideo"):
        if time.time() - t0 > max_s:
            raise Echec("scan Kodi trop long")
        time.sleep(2)


def kodi_basculer(ancien_hote, nouveau_hote, jalon=None):
    """Fiche Kodi : ajoute la fiche du nouveau chemin (scan ciblé du dossier), reporte vu/reprise/date d'ajout, retire l'ancienne fiche.
    -> dict (résultat). Report si verrou tenu, lecture en cours ou box injoignable ; jamais VideoLibrary.Clean.
    Rejouable : une fiche nouvelle déjà créée n'est pas rescannée ; l'état est reporté (maximum) tant que l'ancienne fiche existe, et
    l'ancienne n'est retirée qu'après ce report. jalon(etape) est appelé avant chaque écriture (journal d'intention)."""
    jalon = jalon or (lambda *_: None)
    anciens_hote = [x for x in (ancien_hote if isinstance(ancien_hote, list) else [ancien_hote]) if x and x != nouveau_hote]
    a_smbs, n_smb = [smb(x) for x in anciens_hote], smb(nouveau_hote)
    if not anciens_hote or not all(a_smbs) or not n_smb:
        raise Echec("chemin hors des partages Samba connus")
    try:
        kodi("JSONRPC.Ping", delai=8)
    except ConnectionError:
        raise Report("box injoignable : fiche Kodi à basculer plus tard")
    if lecture_en_cours():
        raise Report("lecture en cours sur la box : fiche Kodi à basculer plus tard")
    anciennes = []                               # plusieurs anciens chemins possibles (copie renommée par Radarr après la fiche)
    for a_smb in a_smbs:
        anciennes += [m for m in kodi_film_par_fichier(a_smb) if m["movieid"] not in {x["movieid"] for x in anciennes}]
    deja = kodi_film_par_fichier(n_smb)
    res = {"ancienne": [m["movieid"] for m in anciennes], "nouvelle": None, "reporte": {}, "favoris": []}
    try:
        fav = (kodi("Favourites.GetFavourites", {"properties": ["path", "windowparameter"]}) or {}).get("favourites") or []
        ids = {"videodb://movies/titles/%d" % i for i in res["ancienne"]}
        res["favoris"] = [f.get("title") for f in fav if any(a in json.dumps(f, ensure_ascii=False) for a in a_smbs) or any(i in json.dumps(f) for i in ids)]
    except Exception:
        pass
    if not APPLIQUER:
        res["simulation"] = "scan de %s, report de l'état de %s, retrait de %s" % (n_smb.rsplit("/", 2)[0] + "/", res["ancienne"], res["ancienne"])
        return res
    with VerrouKodi():
        jalon("en_cours")
        if not deja:
            kodi_ecrire("VideoLibrary.Scan", {"directory": n_smb.rsplit("/", 1)[0] + "/", "showdialogs": False})
            kodi_attendre_scan(time.time())
            deja = kodi_film_par_fichier(n_smb)
        if not deja:
            raise Echec("le scan Kodi n'a pas créé la fiche du nouveau fichier (ancienne fiche gardée)")
        nouvelle = deja[0]
        res["nouvelle"] = nouvelle["movieid"]
        if anciennes:
            a = max(anciennes, key=lambda m: ((m.get("playcount") or 0), m.get("lastplayed") or ""))
            p = {"movieid": nouvelle["movieid"]}
            if (a.get("playcount") or 0) > (nouvelle.get("playcount") or 0):
                p["playcount"] = a["playcount"]
            if a.get("lastplayed") and a["lastplayed"] > (nouvelle.get("lastplayed") or ""):
                p["lastplayed"] = a["lastplayed"]
            if ((a.get("resume") or {}).get("position") or 0) > 0:
                p["resume"] = {"position": a["resume"]["position"], "total": a["resume"].get("total") or 0}
            if a.get("userrating"):
                p["userrating"] = a["userrating"]
            if a.get("tag"):
                p["tag"] = sorted(set(a["tag"]) | set(nouvelle.get("tag") or []))
            if a.get("dateadded"):
                p["dateadded"] = a["dateadded"]
            try:
                kodi_ecrire("VideoLibrary.SetMovieDetails", p)
            except RuntimeError as e:
                if "dateadded" not in p:
                    raise
                log("  Kodi refuse dateadded (%s) : report sans la date d'ajout" % str(e)[:80])
                p.pop("dateadded")
                kodi_ecrire("VideoLibrary.SetMovieDetails", p)
                res["dateadded"] = "non reporté (refusé par Kodi)"
            res["reporte"] = {k: v for k, v in p.items() if k != "movieid"}
            jalon("etat_reporte")
            for m in anciennes:
                if m["movieid"] != nouvelle["movieid"]:
                    kodi_ecrire("VideoLibrary.RemoveMovie", {"movieid": m["movieid"]})
    return res


# ---------------------------------------------------------------------------------------------------------------- sonde ffprobe
def sonder(chemin_hote, url=None):
    """Signature ffprobe complète (format + flux) d'un fichier vu de la station ; nom de fichier retiré. Lève Echec si illisible.
    url (WebDAV local de Decypharr) : ffprobe lit la source par HTTP, sans passer par le montage rclone (dont la lecture anticipée
    remplirait ~300 Mo de cache) ; mesuré le 19/12 : signature identique à celle du fichier local, 0,7 s."""
    if SONDE:
        p = subprocess.run([SONDE, chemin_hote], capture_output=True, text=True, timeout=300)
    elif url:
        cmd = ["docker", "run", "--rm", "--network", "host", "--user", "%d:%d" % (MEDIA_UID, MEDIA_GID), "--cap-drop", "ALL",
               "--security-opt", "no-new-privileges", "--read-only", "--memory", "512m", "--cpus", "1",
               "--entrypoint", "ffprobe", "media-dovi:1", "-v", "error", "-show_format", "-show_streams", "-of", "json", url]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    else:
        if chemin_hote.startswith(DEBRID_HOTE):
            vol, cont = ["-v", "%s:%s:ro,rslave" % (DEBRID_HOTE.rstrip("/"), DEBRID_CONT.rstrip("/"))], DEBRID_CONT + chemin_hote[len(DEBRID_HOTE):]
        else:
            racine = next((b for b in branches() + [POOL, TRIDENT_FILMS, TRIDENT_SERIES] if chemin_hote.startswith(b + "/")), None)
            if not racine or ":" in racine or "," in racine:
                raise Echec("ffprobe : chemin hors des racines connues")
            vol, cont = ["-v", "%s:/sonde:ro" % racine], "/sonde/" + chemin_hote[len(racine) + 1:]
        cmd = ["docker", "run", "--rm", "--network", "none", "--user", "%d:%d" % (MEDIA_UID, MEDIA_GID), "--cap-drop", "ALL",
               "--security-opt", "no-new-privileges", "--read-only", "--memory", "512m", "--cpus", "1", "--blkio-weight", "10"] + vol + \
              ["--entrypoint", "ffprobe", "media-dovi:1", "-v", "error", "-show_format", "-show_streams", "-of", "json", cont]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    try:
        d = json.loads(p.stdout)
        d.get("format", {}).pop("filename", None)
        if not d.get("streams"):
            raise ValueError
        return d
    except ValueError:
        raise Passager("ffprobe illisible (%s)" % (p.stderr or p.stdout or "sortie vide").strip()[:120])


def resume_sonde(d):
    out = {"duree": (d.get("format") or {}).get("duration"), "pistes": []}
    for s in d.get("streams", []):
        x = [s.get("codec_type", "?")[0], s.get("codec_name"), (s.get("tags") or {}).get("language") or (s.get("tags") or {}).get("LANGUAGE")]
        if s.get("codec_type") == "video":
            dv = [sd for sd in s.get("side_data_list") or [] if "dv_profile" in sd]
            x += ["%sx%s" % (s.get("width"), s.get("height")), s.get("color_transfer"), "DV%s" % dv[0]["dv_profile"] if dv else ""]
        elif s.get("codec_type") == "audio":
            x += [s.get("channel_layout") or s.get("channels"), s.get("profile")]
        out["pistes"].append(" ".join(str(v) for v in x if v))
    return out


# ---------------------------------------------------------------------------------------------------------------- source
class Source:
    """Lecture séquentielle à partir d'un octet donné : WebDAV de Decypharr (Range) ou montage rclone."""
    def __init__(self, cible, choix=None):
        self.cible, self.hote, self.url = cible, cible_hote(cible), cible_webdav(cible)
        self.mode = None
        if choix in (None, "webdav") and self.url:
            try:
                self.taille_webdav()
                self.mode = "webdav"
            except Exception as e:
                if choix == "webdav":
                    raise Passager("WebDAV de Decypharr inaccessible (%s)" % type(e).__name__)
                log("  WebDAV de Decypharr inaccessible (%s) : lecture par le montage (double écriture du cache)" % type(e).__name__)
        if not self.mode:
            if not self.hote or not os.path.exists(self.hote):
                raise Passager("cible AllDebrid introuvable sur le montage (et WebDAV muet)")
            self.mode = "montage"
        self.f = None

    def taille_webdav(self):
        with urllib.request.urlopen(urllib.request.Request(self.url, method="HEAD"), timeout=60) as r:
            if r.status != 200 or r.headers.get("Accept-Ranges") != "bytes":
                raise OSError("HEAD %s" % r.status)
            return int(r.headers["Content-Length"])

    def taille(self):
        return self.taille_webdav() if self.mode == "webdav" else os.stat(self.hote).st_size

    def ouvrir(self, off, attendu):
        self.fermer()
        if self.mode == "webdav":
            r = urllib.request.urlopen(urllib.request.Request(self.url, headers={"Range": "bytes=%d-" % off}), timeout=120)
            total = None
            if r.status == 206:
                m = re.match(r"bytes (\d+)-(\d+)/(\d+)", r.headers.get("Content-Range", ""))
                if not m or int(m.group(1)) != off:
                    r.close()
                    raise Passager("réponse WebDAV incohérente (Content-Range)", garder_part=True)
                total = int(m.group(3))
            elif r.status == 200 and off == 0:
                total = int(r.headers.get("Content-Length") or -1)
            else:
                r.close()
                raise Passager("le WebDAV ne reprend pas à l'octet %d (HTTP %d)" % (off, r.status), garder_part=True)
            if total != attendu:
                r.close()
                raise Echec("la source a changé de taille (%d au lieu de %d)" % (total, attendu))
            self.f = r
        else:
            f = open(self.hote, "rb")
            if os.fstat(f.fileno()).st_size != attendu:
                f.close()
                raise Echec("la source a changé de taille")
            f.seek(off)
            self.f = f

    def lire(self, n):
        return self.f.read(n)

    def morceau(self, off, n):
        if self.mode == "webdav":
            with urllib.request.urlopen(urllib.request.Request(self.url, headers={"Range": "bytes=%d-%d" % (off, off + n - 1)}), timeout=120) as r:
                return r.read()
        with open(self.hote, "rb") as f:
            f.seek(off)
            return f.read(n)

    def fermer(self):
        if self.f:
            try:
                self.f.close()
            except Exception:
                pass
            self.f = None


class Debit:
    def __init__(self, mo_s):
        self.limite = mo_s * 1e6
        self.t0, self.n = time.monotonic(), 0

    def compter(self, n):
        self.n += n
        attente = self.n / self.limite - (time.monotonic() - self.t0)
        if attente > 0:
            time.sleep(attente)
        if time.monotonic() - self.t0 > 20:
            self.t0, self.n = time.monotonic(), 0

    def remise(self):
        self.t0, self.n = time.monotonic(), 0


def priorite_basse():
    try:
        os.nice(19 - os.nice(0))
    except OSError:
        pass
    try:   # ioprio_set(IOPRIO_WHO_PROCESS, 0, IOPRIO_CLASS_IDLE << 13)
        ctypes.CDLL(None, use_errno=True).syscall(251 if os.uname().machine == "x86_64" else 30, 1, 0, 3 << 13)
    except Exception:
        pass


# ---------------------------------------------------------------------------------------------------------------- tickets
def nom_ticket(t):
    return "%s-%s.json" % (t["id"], re.sub(r"[^a-z0-9]+", "-", t["cle"].lower()))


def nouveau_ticket(cle, action="garder", origine="commande", raison="", groupe=None):
    t = {"id": time.strftime("%Y%m%d-%H%M%S-") + "%04d" % random.randint(0, 9999), "cle": cle, "action": action, "origine": origine,
         "raison": raison, "groupe": groupe, "cree": int(time.time()), "etat": "en_file", "message": "En file d'attente.",
         "interruptions": 0, "reports": 0, "demarrages": 0}
    return t


def deposer(t, dossier=FILE):
    ecrire_json(os.path.join(dossier, nom_ticket(t)), t, mode=0o640, media=True)


def reveiller():
    """Marqueur vide dans file/ : déclenche l'unité .path, qui vide file/ et traite a-traiter/ (tickets internes jamais posés dans file/)."""
    if APPLIQUER:
        ecrire_json(os.path.join(FILE, "%s-reveil.json" % time.strftime("%Y%m%d-%H%M%S")), {"reveil": True}, mode=0o640, media=True)


def tickets(dossier):
    out = []
    for f in sorted(glob.glob(dossier + "/*.json")):
        t = lire_json(f, {})
        if t.get("cle"):
            t["_f"] = f
            out.append(t)
    return out


def deplacer(t, dossier, **maj):
    t.update(maj)
    t["maj"] = int(time.time())
    ancien = t.pop("_f", None)
    nf = os.path.join(dossier, nom_ticket(t))
    ecrire_json(nf, t, mode=0o640, media=True)
    if ancien and os.path.abspath(ancien) != os.path.abspath(nf):
        try:
            os.unlink(ancien)
        except OSError:
            pass
    t["_f"] = nf
    return t


def en_attente_pour(cle, action=None, sauf=None):
    for d in (FILE, A_TRAITER, ENCOURS, ATTENTE):
        for t in tickets(d):
            if t["cle"] == cle and (action is None or t.get("action", "garder") == action) and \
                    not (sauf and os.path.abspath(t["_f"]) == os.path.abspath(sauf)):
                return t
    return None


def relance_explicite(ex, t):
    """Nouvelle demande explicite « garder » (page 8480, menu Kodi, --ajouter) alors que le ticket existant `ex` attend un nouvel essai
    après une cause passagère : relance immédiate, compteurs remis à zéro (comme le bouton « Réessayer »). -> True si relancé.
    Le ticket passe d'attente/ à a-traiter/ par os.rename (un seul déplacement possible), puis son contenu est réécrit ; le .part
    gardé et le point de reprise sont conservés (la copie reprend où elle s'était arrêtée)."""
    if not APPLIQUER or t.get("action", "garder") != "garder" or ex.get("action", "garder") != "garder" or ex.get("etat") != "a_reessayer" \
            or t.get("origine") == "surveiller" or os.path.dirname(os.path.abspath(ex["_f"])) != os.path.abspath(ATTENTE):
        return False
    nf = os.path.join(A_TRAITER, os.path.basename(ex["_f"]))
    try:
        os.rename(ex["_f"], nf)
    except FileNotFoundError:
        return False                             # déjà repris par --surveiller (échéance) : il est en file
    ex["_f"] = nf
    for k in ("reessayer_apres", "delai_s"):
        ex.pop(k, None)
    deplacer(ex, A_TRAITER, etat="en_file", message="Nouvel essai demandé (compteurs remis à zéro).", passagers=0,
             relance=int(time.time()), origine_relance=t.get("origine"))
    def fn(reg):
        e = reg.get(ex["cle"])
        if e and e.get("etat") in ("demande", "echec_definitif", "a_rapatrier"):
            e.pop("passager", None)
            if e.get("etat") == "echec_definitif":
                e["etat"] = "demande"
            e.update(relance=int(time.time()), message="nouvel essai demandé : en file")
    try:
        maj_registre(fn, "relance")
    except RegistreIllisible:
        log("registre illisible : compteur passager de %s non remis à zéro au registre" % ex["cle"])
    log("demande %s %s : nouvel essai immédiat (attente d'un nouvel essai passager interrompue, compteurs remis à zéro)"
        % (ex["cle"], t.get("origine")))
    return True


RX_CLE = re.compile(r"^(film|episode|serie):(\d{1,9})(?::(\d{1,3}))?$")
RX_ID = re.compile(r"^\d{8}-\d{6}-\d{4}$")


def ticket_propre(d):
    """Ticket lu dans file/ (dossier media:media 0770 : DONNÉES non fiables) -> ticket reconstruit champ par champ, ou None.
    Les champs internes (plan, copie : chemins à écrire ou supprimer) ne sont JAMAIS repris d'un ticket de file/."""
    if not isinstance(d, dict) or not isinstance(d.get("cle"), str) or not RX_CLE.match(d["cle"]):
        return None
    action = d.get("action", "garder")
    if action not in ("garder", "retour"):
        return None
    origine = d.get("origine") if d.get("origine") in ("8480", "kodi", "commande", "surveiller") else "commande"
    groupe = d.get("groupe") if isinstance(d.get("groupe"), str) and RX_CLE.match(d["groupe"]) else None
    t = nouveau_ticket(d["cle"], action, origine, str(d.get("raison") or "")[:300], groupe)
    if isinstance(d.get("id"), str) and RX_ID.match(d["id"]):
        t["id"] = d["id"]
    for k in ("cree", "interruptions", "reports", "demarrages", "passagers"):
        if isinstance(d.get(k), int) and 0 <= d[k] < 2 ** 40:
            t[k] = d[k]
    if isinstance(d.get("titre"), str):
        t["titre"] = d["titre"][:200]
    if isinstance(d.get("ids"), dict):
        t["ids"] = {k: v for k, v in d["ids"].items() if k in ("radarr_id", "tmdb_id", "sonarr_episode_id", "sonarr_serie_id", "tvdb_id", "saison", "episode")
                    and isinstance(v, int)}
    return t


def valider_ticket_externe(d):
    """Ticket déposé par la page 8480 / le menu Kodi : DONNÉES non fiables -> ticket propre ou None. Formes admises :
    {"cle": "film:12" | "episode:7058" | "serie:79" | "serie:79:8", "action": "garder"|"retour"} ou
    {"type": "movie", "tmdb": N} / {"type": "tv", "tvdb"|"tmdb": N, "saison"?: n, "episode"?: n}, + "action", "origine".
    Radarr/Sonarr injoignable : l'exception remonte (la demande est différée, pas perdue)."""
    if not isinstance(d, dict):
        return None
    action = d.get("action") if d.get("action") in ("garder", "retour") else "garder"
    origine = d.get("origine") if d.get("origine") in ("8480", "kodi", "commande") else "8480"
    cle = d.get("cle")
    if isinstance(cle, str) and RX_CLE.match(cle):
        return nouveau_ticket(cle, action, origine)
    def ent(k):
        v = d.get(k)
        try:
            v = int(v)
            return v if 0 <= v < 10 ** 9 else None
        except (TypeError, ValueError):
            return None
    if d.get("type") == "movie" and ent("tmdb"):
        ms = radarr("GET", "/movie?tmdbId=%d" % ent("tmdb")) or []
        return nouveau_ticket("film:%d" % ms[0]["id"], action, origine) if ms else None
    if d.get("type") == "tv" and (ent("tvdb") or ent("tmdb")):
        ss = [s for s in sonarr("GET", "/series") if (ent("tvdb") and s.get("tvdbId") == ent("tvdb")) or (ent("tmdb") and s.get("tmdbId") == ent("tmdb"))]
        if not ss:
            return None
        s = ss[0]
        if ent("saison") is not None and ent("episode"):
            eps = [e for e in sonarr("GET", "/episode?seriesId=%d" % s["id"]) if e["seasonNumber"] == ent("saison") and e["episodeNumber"] == ent("episode")]
            return nouveau_ticket("episode:%d" % eps[0]["id"], action, origine) if eps else None
        return nouveau_ticket("serie:%d" % s["id"] + (":%d" % ent("saison") if ent("saison") is not None else ""), action, origine)
    return None


def ecarter(f, raison):
    """Fichier illisible ou invalide d'un dossier surveillé -> rejets/ (jamais laissé sur place : l'unité .path tournerait en boucle)."""
    os.makedirs(REJETS, mode=0o750, exist_ok=True)
    dst = os.path.join(REJETS, "%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), os.path.basename(f).lstrip(".")[:120] or "sans-nom"))
    try:
        os.rename(f, dst)
    except OSError:
        try:
            if os.path.isdir(f) and not os.path.islink(f):
                shutil.rmtree(f)
            else:
                os.unlink(f)
        except OSError as e:
            log("ATTENTION : impossible d'écarter %s (%s)" % (f, type(e).__name__))
            return
    log("demande écartée (%s) : %s -> %s" % (raison, os.path.basename(f), dst))
    ECARTES.append(os.path.basename(f))


ECARTES = []
VIEUX_CACHE_S = 600        # fichier caché (.tmp d'écriture atomique) oublié plus de 10 min : écarté aussi


def lire_petit_json(f, max_octets):
    if os.path.islink(f) or not os.path.isfile(f):
        raise ValueError("pas un fichier ordinaire")
    if os.path.getsize(f) > max_octets:
        raise ValueError("trop gros")
    with open(f, encoding="utf-8") as h:
        return json.load(h)


def accepter_un(t, origine_f):
    """Ticket valide -> a-traiter/ (intention inscrite au registre pour « garder ») ; doublon -> supprimé."""
    ex = en_attente_pour(t["cle"], t.get("action", "garder"), sauf=origine_f)
    if ex and relance_explicite(ex, t):
        os.unlink(origine_f)
        return
    if ex:
        log("demande %s : %s %s déjà en file (%s), doublon retiré" % (os.path.basename(origine_f), t.get("action"), t["cle"], ex.get("etat")))
        os.unlink(origine_f)
        return
    try:
        inscrire_demande(t)
    except RegistreIllisible:
        log("registre illisible : intention de %s non inscrite (le ticket est gardé)" % t["cle"])
    t.setdefault("accepte", int(time.time()))
    ecrire_json(os.path.join(A_TRAITER, nom_ticket(t)), t, mode=0o640, media=True)
    os.unlink(origine_f)
    log("demande acceptée : %s %s (%s)" % (t.get("action"), t["cle"], t.get("origine")))


def accepter():
    """Vide file/ (et les demandes de la page 8480) vers la file interne a-traiter/, sous un verrou COURT (indépendant du verrou de
    traitement) : à la sortie, les dossiers surveillés par l'unité .path ne contiennent plus que des fichiers cachés en cours d'écriture.
    Ticket illisible ou invalide -> rejets/ ; Radarr/Sonarr injoignable -> demandes-differees/."""
    if not APPLIQUER:
        return
    del ECARTES[:]
    app = APP_DIR + "/demandes"
    with Verrou(VERROU_FILE):
        for d in (DIFFEREES, app, FILE):
            if not os.path.isdir(d):
                continue
            for nom in sorted(os.listdir(d))[:2000]:
                f = os.path.join(d, nom)
                try:
                    accepter_fichier(d, nom, f)
                except Exception as e:           # filet : AUCUNE exception ne laisse une demande dans un dossier surveillé
                    try:
                        if os.path.lexists(f):
                            ecarter(f, "erreur inattendue %s" % type(e).__name__)
                    except Exception:
                        log("ATTENTION : %s n'a pas pu être écarté (%s)" % (nom, type(e).__name__))
    if ECARTES:
        notifier("Garder sur le disque : demande écartée", "%d demande(s) illisible(s) mise(s) de côté dans config/rapatriement/rejets : %s"
                 % (len(ECARTES), ", ".join(ECARTES)[:300]), 3, "warning")


def accepter_fichier(d, nom, f):
    """Un fichier d'un dossier d'entrée (file/, demandes de la page 8480, demandes-differees/). Ne laisse jamais une demande sur place :
    acceptée (a-traiter/), écartée (rejets/, notifiée) ou différée (Radarr/Sonarr injoignable seulement)."""
    if nom.startswith("."):
        if time.time() - os.lstat(f).st_mtime > VIEUX_CACHE_S and d != DIFFEREES:
            ecarter(f, "fichier caché oublié")
        return
    try:
        if not nom.endswith(".json"):
            raise ValueError("pas un .json")
        brut = lire_petit_json(f, 65536 if d == FILE else 4096)
    except (OSError, ValueError) as e:
        ecarter(f, "illisible : %s" % (str(e)[:60] or type(e).__name__))
        return
    if d == FILE and isinstance(brut, dict) and brut.get("reveil") is True:
        os.unlink(f)                     # marqueur de réveil : son rôle (déclencher l'unité) est rempli
        return
    try:
        t = ticket_propre(brut) if d == FILE else valider_ticket_externe(brut)
    except Exception as e:
        if not injoignable(e):
            # réponse tronquée (http.client.IncompleteRead), JSON inattendu (AttributeError, KeyError, TypeError, IndexError…) :
            # la demande est écartée, notifiée, et le traitement continue (jamais de trace Python, jamais de relance en boucle)
            ecarter(f, "validation impossible (%s)" % type(e).__name__)
            return
        if d == DIFFEREES:
            if time.time() - os.lstat(f).st_mtime > DIFFEREE_MAX_S:
                ecarter(f, "différée depuis plus de 24 h (Radarr/Sonarr toujours injoignable)")
            return
        os.makedirs(DIFFEREES, mode=0o750, exist_ok=True)
        dst = os.path.join(DIFFEREES, nom)
        os.rename(f, dst)
        os.utime(dst, None)              # l'âge de la différée part de maintenant
        log("demande %s différée : Radarr/Sonarr injoignable (%s)" % (nom, type(e).__name__))
        return
    if t is None:
        ecarter(f, "forme invalide ou titre inconnu")
        return
    accepter_un(t, f)


def relever_demandes_app():
    """Compatibilité : les demandes de la page 8480 sont relevées par accepter()."""
    accepter()


# ---------------------------------------------------------------------------------------------------------------- registre
def registre():
    """registre.json -> dict. Absent = vide ; présent mais illisible (tronqué, édité à la main…) = RegistreIllisible : on ne l'écrase
    JAMAIS (il porte les cibles AllDebrid d'origine nécessaires aux retours) ; --reconstruire-registre le refait."""
    try:
        with open(REGISTRE, encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise RegistreIllisible("registre illisible (%s) : %s" % (type(e).__name__, REGISTRE))
    if not isinstance(d, dict) or not all(isinstance(v, dict) for v in d.values()):
        raise RegistreIllisible("registre de forme inattendue : %s" % REGISTRE)
    return d


def registre_ou_vide():
    """Lecture tolérante pour l'affichage seulement (--etat, etat.json) : jamais pour une écriture."""
    try:
        return registre(), False
    except RegistreIllisible:
        return {}, True


def maj_registre(fn, evenement=None):
    """Lecture-modification-écriture du registre sous verrou court, avec trace de chaque entrée changée dans registre-historique.jsonl
    (base de --reconstruire-registre). fn(reg) modifie reg en place. Rien n'est écrit en simulation ni si le registre est illisible."""
    with Verrou(VERROU_REG):
        reg = registre()
        avant = json.dumps(reg, sort_keys=True, ensure_ascii=False)
        ancien = json.loads(avant)
        r = fn(reg)
        if not APPLIQUER or json.dumps(reg, sort_keys=True, ensure_ascii=False) == avant:
            return r
        ecrire_json(REGISTRE, reg)
        fsync_dossier(os.path.dirname(REGISTRE))
        for c in sorted(set(ancien) | set(reg)):
            if ancien.get(c) != reg.get(c):
                historiser(reg[c] if c in reg else {"cle": c}, evenement or ((reg.get(c) or {}).get("etat") if c in reg else "retire"))
                e = reg.get(c) or {}
                if e.get("etat") == "sur_le_disque" and (ancien.get(c) or {}).get("etat") != "sur_le_disque" and (e.get("ids") or {}).get("tmdb_id"):
                    JE.decision("rapatriement", "sur_disque", "demande", "tu as demandé à le garder sur le disque",
                                "%s-%s" % ("film" if e.get("type") == "film" else "serie", e["ids"]["tmdb_id"]), titre=e.get("titre"),
                                go=round((e.get("taille") or 0) / 1e9, 2), disque=True, saison=e["ids"].get("saison"), episode=e["ids"].get("episode"))
        return r


def poser_entree(entree, evenement=None):
    """Écrit (remplace) une entrée du registre AVANT l'étape qu'elle annonce (journal d'intention)."""
    def fn(reg):
        reg[entree["cle"]] = {k: v for k, v in entree.items() if not k.startswith("_")}
    maj_registre(fn, evenement)
    coupure(evenement)


def retirer_entree(cle, evenement="retire"):
    maj_registre(lambda reg: reg.pop(cle, None), evenement)


def ecrire_registre(r):
    """Compatibilité : remplace tout le registre (sous verrou, avec historique)."""
    def fn(reg):
        reg.clear()
        reg.update(r)
    maj_registre(fn)


def historiser(entree, evenement):
    if APPLIQUER:
        with open(HISTO, "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(entree, evenement=evenement, date_evenement=time.strftime("%F %T")), ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())


def inscrire_demande(t, remise_a_zero=True):
    """Intention « garder » inscrite au registre dès l'acceptation du ticket (etat « demande ») : si la première copie échoue parce qu'une
    mise à niveau a changé le lien, --surveiller relance sur la nouvelle version au lieu de perdre la demande."""
    if t.get("action", "garder") != "garder" or not t["cle"].startswith(("film:", "episode:")):
        return
    def fn(reg):
        e = reg.get(t["cle"])
        if e and e.get("etat") != "orphelin":
            if remise_a_zero and e.get("etat") in ("demande", "echec_definitif") and t.get("origine") != "surveiller" and \
                    (e.get("cible_echec") or e.get("passager") or e.get("etat") == "echec_definitif"):
                # nouvelle demande explicite (bouton « Réessayer », --ajouter) : les compteurs repartent de zéro
                e.update(etat="demande", relance=int(time.time()), message="nouvelle demande")
                e.pop("passager", None)
            return
        reg[t["cle"]] = {"cle": t["cle"], "type": "film" if t["cle"].startswith("film:") else "episode", "titre": t.get("titre") or t["cle"],
                         "ids": t.get("ids") or {}, "etat": "demande", "date_demande": time.strftime("%F %T"), "origine": t.get("origine"),
                         "echecs": 0, "message": "demande acceptée, en file"}
    maj_registre(fn)


def integrite_actif():
    return SYSTEMCTL and subprocess.run(["systemctl", "is-active", "--quiet", "media-integrite.service"]).returncode == 0


def forcer_integrite(fichier_id, typ, entree=None):
    """Retire la clé du fichier de config/integrite/etat.json (m:<movieFileId> / e:<episodeFileId>) : il sera relu à la prochaine nuit.
    -> 'forcee' | 'a_forcer' (contrôle en cours : on réessaiera) | 'a_verifier' (le contrôle a démarré pendant l'écriture) | 'sans_objet'.
    integrite-biblio n'a pas de verrou commun (il lit l'état au début et le réécrit en fin de nuit) : l'heure du forçage est notée dans
    l'entrée (integrite_t) et --surveiller refait le forçage si un résultat ANTÉRIEUR au forçage réapparaît (course perdue)."""
    if not fichier_id:
        return "sans_objet"
    cle = ("m:%d" if typ == "film" else "e:%d") % fichier_id
    if integrite_actif():
        return "a_forcer"
    etat = lire_json(INTEGRITE_ETAT, {})
    if entree is not None and APPLIQUER:
        entree["integrite_t"] = int(time.time())
    if cle not in (etat.get("res") or {}):
        return "forcee"
    if APPLIQUER:
        etat["res"].pop(cle)
        ecrire_json(INTEGRITE_ETAT, etat, compact=True)
    if integrite_actif():
        return "a_verifier"
    return "forcee"


def integrite_a_refaire(e):
    """Vrai si le forçage doit être refait : en attente, ou résultat antérieur au forçage réécrit par une nuit en cours (course)."""
    if e.get("integrite") in ("a_forcer", "a_verifier"):
        return True
    if e.get("integrite") != "forcee" or not e.get("integrite_t") or not e.get("fichier_id"):
        return False
    r = (lire_json(INTEGRITE_ETAT, {}).get("res") or {}).get(("m:%d" if e["type"] == "film" else "e:%d") % e["fichier_id"])
    return bool(r) and r.get("t", 0) < e["integrite_t"]


def corbeille(service, branche, sous_dossier, nom):
    """Chemin libre dans la corbeille Radarr/Sonarr (.corbeille/<service>/<sous_dossier>/<nom>) SUR la branche donnée."""
    d = os.path.join(branche, ".corbeille", service, sous_dossier)
    creer_dossiers(branche, os.path.join(".corbeille", service, sous_dossier))
    p = os.path.join(d, nom)
    if os.path.lexists(p):
        p = os.path.join(d, "%s.rapatriement-%s" % (nom, time.strftime("%Y%m%d-%H%M%S")))
    return p


def creer_dossiers(branche, rel):
    """Crée branche/rel (et ses parents) avec media:media 0775 ; les dossiers existants ne sont pas modifiés."""
    cur = branche
    for part in [p for p in rel.split("/") if p]:
        cur = os.path.join(cur, part)
        if not os.path.isdir(cur):
            os.mkdir(cur, 0o775)
            os.chown(cur, MEDIA_UID, MEDIA_GID)
            os.chmod(cur, 0o775)
    return cur


def sous_dossier_corbeille(item, chemin_hote):
    """Radarr : <dossier du film> ; Sonarr : <dossier de la série>/<dossier de saison>."""
    if item["type"] == "film":
        return os.path.basename(os.path.dirname(chemin_hote))
    serie = os.path.basename((item.get("dossier_arr") or "").rstrip("/"))
    return os.path.join(serie, os.path.basename(os.path.dirname(chemin_hote)))


# ---------------------------------------------------------------------------------------------------------------- copie sûre
def etat_encours(t, **maj):
    t.update(maj)
    if APPLIQUER and t.get("_f"):
        t["maj"] = int(time.time())
        f = t.pop("_f")
        ecrire_json(f, t, mode=0o640, media=True)
        t["_f"] = f
        publier_etat()


def copier(t, src, part, taille, debit_mo):
    """Copie src -> part avec SHA-256, débit limité, pauses pendant une lecture, points de reprise. -> sha256 (hex) du flux."""
    h = hashlib.sha256()
    reprise = t.get("copie") or {}
    off = 0
    if reprise.get("part") == part and reprise.get("taille") == taille and reprise.get("cible") == src.cible and os.path.exists(part) \
            and os.path.getsize(part) >= reprise.get("point", 0) > 0:
        off = reprise["point"]
        log("  reprise de la copie à %s / %s (point fsyncé) : relecture de la partie déjà écrite" % (go(off), go(taille)))
        with open(part, "r+b") as f:
            f.truncate(off)
            os.fsync(f.fileno())
            os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            reste, d = off, Debit(debit_mo * 2)
            while reste:
                b = f.read(min(BLOC, reste))
                if not b:
                    raise Passager("partie déjà copiée illisible : la copie sera refaite")
                h.update(b)
                reste -= len(b)
                d.compter(len(b))
    else:
        for p in {part, reprise.get("part") or part}:
            if os.path.lexists(p):
                os.unlink(p)
    bloc = max(256 * 1024, min(BLOC, int(debit_mo * 1e6 / 8)))     # ~1/8 s de copie par lecture : pauses et arrêts réactifs
    fd = os.open(part, os.O_WRONLY | os.O_CREAT, 0o640)
    try:
        os.fchown(fd, MEDIA_UID, MEDIA_GID)
        os.lseek(fd, off, os.SEEK_SET)
        debit = Debit(debit_mo)
        dernier_point, derniere_verif, derniere_pub, erreurs = off, time.monotonic(), 0, 0
        t0, octets0 = time.monotonic(), off

        def point():
            os.fsync(fd)
            etat_encours(t, copie={"part": part, "taille": taille, "cible": src.cible, "point": off, "source": src.mode},
                         octets=off, total=taille, pct=round(100.0 * off / taille, 1) if taille else 100.0)

        src.ouvrir(off, taille)
        while off < taille:
            if ARRET["v"]:
                point()
                raise Report("arrêt demandé (SIGTERM) : reprise au prochain passage à %s" % go(off))
            if time.monotonic() - derniere_verif >= INTERVALLE_LECTURE:
                derniere_verif = time.monotonic()
                if src.taille() != taille:
                    raise Echec("la source a changé de taille pendant la copie")
                if lecture_en_cours():
                    point()
                    src.fermer()
                    log("  lecture en cours sur la box : copie en pause à %s" % go(off))
                    etat_encours(t, message="En pause : la box lit quelque chose (reprise automatique).")
                    debut_pause = time.monotonic()
                    while lecture_en_cours():
                        if ARRET["v"] or time.monotonic() - debut_pause > PAUSE_MAX:
                            raise Report("box en lecture depuis longtemps : reprise au prochain passage à %s" % go(off))
                        time.sleep(INTERVALLE_LECTURE)
                    log("  lecture terminée : reprise de la copie à %s" % go(off))
                    etat_encours(t, message="Copie en cours.")
                    src.ouvrir(off, taille)
                    debit.remise()
            try:
                if src.f is None:
                    raise OSError("source fermée")
                b = src.lire(min(bloc, taille - off))
            except (OSError, urllib.error.URLError) as e:
                b = None
                err = e
            if not b:
                if b is not None and off < taille:
                    err = OSError("fin de flux prématurée")
                erreurs += 1
                if erreurs > 5:
                    point()
                    raise Passager("source AllDebrid illisible après 5 reprises (%s) : copie gardée au dernier point (%s)"
                                   % (type(err).__name__, go(off)), garder_part=True)
                log("  source interrompue à %s (%s) : nouvel essai %d/5" % (go(off), type(err).__name__, erreurs))
                time.sleep(min(60, 5 * 2 ** (erreurs - 1)))
                try:
                    src.ouvrir(off, taille)
                except (OSError, urllib.error.URLError) as e:
                    err = e
                    src.fermer()
                continue
            mv = memoryview(b)
            while mv:
                n = os.write(fd, mv)
                mv = mv[n:]
            h.update(b)
            off += len(b)
            debit.compter(len(b))
            if off - dernier_point >= POINT:
                dernier_point = off
                point()
            elif time.monotonic() - derniere_pub > 10:
                derniere_pub = time.monotonic()
                etat_encours(t, octets=off, total=taille, pct=round(100.0 * off / taille, 1))
        if src.lire(1):
            raise Echec("la source est plus longue qu'annoncé")
        src.fermer()
        os.fsync(fd)
        duree = time.monotonic() - t0
        t["debit_copie_mo_s"] = round((off - octets0) / max(duree, 0.001) / 1e6, 1)
    finally:
        os.close(fd)
    return h.hexdigest()


def relire(part, debit_mo):
    h = hashlib.sha256()
    with open(part, "rb") as f:
        os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        d = Debit(debit_mo)
        while True:
            b = f.read(BLOC)
            if not b:
                break
            h.update(b)
            d.compter(len(b))
        os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
    return h.hexdigest()


def echantillons(src, part, taille, n=1024 * 1024):
    pos = sorted({0, max(0, taille - n)} | {random.randrange(0, max(1, taille - n)) for _ in range(3)})
    with open(part, "rb") as f:
        for p in pos:
            f.seek(p)
            if f.read(n) != src.morceau(p, min(n, taille - p)):
                raise Passager("échantillon différent de la source à l'octet %d : copie retirée, elle sera refaite" % p)
    return len(pos)


# ---------------------------------------------------------------------------------------------------------------- traitement d'un titre
def preparer(item):
    """Analyse (lecture seule) -> plan : cas, chemins, branche, place. Lève Refus si impossible."""
    if not item.get("chemin_arr"):
        raise Refus("« %s » n'a pas de fichier dans %s" % (item["titre"], "Radarr" if item["type"] == "film" else "Sonarr"))
    h = hote(item["chemin_arr"])
    if not h or not os.path.lexists(h):
        raise Refus("fichier introuvable sur la station (%s)" % item["chemin_arr"])
    if not os.path.islink(h):
        raise Refus("« %s » est déjà un vrai fichier sur le disque : rien à rapatrier" % item["titre"])
    cible = os.readlink(h)
    if not cible.startswith(DEBRID_CONT):
        raise Refus("le lien ne vise pas AllDebrid (%s)" % cible[:60])
    if h.startswith(TRIDENT_SERIES + "/") and item["type"] != "episode":
        raise Refus("emplacement non pris en charge (%s)" % h)
    plan = {"lien": h, "cible": cible, "nom": os.path.basename(h), "lien_mtime": os.lstat(h).st_mtime}
    br = branches()
    if h.startswith(TRIDENT_SERIES + "/"):
        # série du Trident : remplacement en place (même chemin Sonarr et Kodi), le Trident joue le rôle d'une branche unique
        plan.update(cas="trident-serie", rel=h[len(TRIDENT_RACINE) + 1:], branche_lien=TRIDENT_RACINE)
        reel = trident_vers_pool(h)
        if reel:
            # socle-20261224 : dossier de série devenu un lien vers le pool : on copie et on vérifie la place SUR LE POOL (là où le fichier
            # sera écrit), sur la branche qui porte le lien ; chemins Sonarr et Kodi inchangés (chemin = lien du Trident)
            b = branche_de(rel_pool(reel))
            if not b:
                raise Refus("lien introuvable sur les branches du pool (%s)" % reel)
            plan.update(rel=rel_pool(reel), branche_lien=b, sur_pool=True)
    elif h.startswith(POOL + "/"):
        rel = rel_pool(h)
        avec = [b for b in br if os.path.lexists(os.path.join(b, rel))]
        if not avec:
            raise Refus("lien introuvable sur les branches du pool")
        plan.update(cas="pool", rel=rel, branche_lien=avec[0])
    elif h.startswith(TRIDENT_FILMS + "/") and item["type"] == "film":
        dossier = os.path.basename(os.path.dirname(h))
        rel = "movies/%s/%s" % (dossier, plan["nom"])
        if os.path.lexists(os.path.join(POOL, rel)):
            raise Refus("un fichier du même nom existe déjà sur le pool (%s)" % rel)
        voisins = [f for f in os.listdir(os.path.dirname(h)) if VIDEO.search(f) and f != plan["nom"]
                   and not re.search(r"(trailer|sample|bande-annonce)", f, re.I)]
        if voisins:
            raise Refus("le dossier du Trident contient d'autres vidéos (%s) : à trier d'abord" % ", ".join(voisins)[:120])
        plan.update(cas="trident-film", rel=rel, dossier_trident=os.path.dirname(h), dossier_pool=os.path.join(POOL, "movies", dossier),
                    branche_lien=None)
    else:
        raise Refus("emplacement non pris en charge (%s)" % h)
    try:
        st_cible = os.stat(cible_hote(cible))     # le lien vise /mnt/debrid (chemin des conteneurs) : lu ici sous /srv/media/debrid
        taille = st_cible.st_size
    except OSError:
        raise Passager("la cible AllDebrid ne répond pas (montage qui redémarre ou entrée momentanément absente)")
    if item.get("taille_arr") and item["taille_arr"] != taille:
        raise Passager("taille incohérente : %s annoncés par Radarr/Sonarr, %s sur le montage (Radarr/Sonarr pas encore rafraîchi ?)"
                       % (item["taille_arr"], taille))
    plan["taille"] = taille
    plan["src_stat"] = (st_cible.st_atime_ns, st_cible.st_mtime_ns)
    # choix de la branche : celle du lien (bascule atomique) ; sinon, contrôle explicite sur une autre branche
    seuil = seuil_branche()
    def assez(b):
        return libre(b) - taille >= seuil
    if plan["cas"] == "trident-serie" and plan.get("sur_pool"):
        if not assez(plan["branche_lien"]):
            raise Refus("place insuffisante sur le pool (série du Trident déplacée vers le WD) : %s à copier, %s libres sur la branche %s (seuil minfreespace + marge = %s)"
                        % (go(taille), go(libre(plan["branche_lien"])), plan["branche_lien"], go(seuil)))
        plan["branche"] = plan["branche_lien"]
    elif plan["cas"] == "trident-serie":
        if libre(TRIDENT_RACINE) - taille < MARGE_TRIDENT:
            raise Refus("place insuffisante sur le Trident : %s à copier, %s libres (marge gardée : %s)"
                        % (go(taille), go(libre(TRIDENT_RACINE)), go(MARGE_TRIDENT)))
        plan["branche"] = TRIDENT_RACINE
    elif plan["cas"] == "pool":
        if assez(plan["branche_lien"]):
            plan["branche"] = plan["branche_lien"]
        else:
            autres = sorted([b for b in br if b != plan["branche_lien"] and assez(b)], key=libre, reverse=True)
            if not autres:
                raise Refus("place insuffisante : %s à copier, %s libres sur la branche %s (seuil minfreespace + marge = %s)"
                            % (go(taille), go(libre(plan["branche_lien"])), plan["branche_lien"], go(seuil)))
            plan["branche"] = autres[0]
    else:
        rel_d = os.path.dirname(plan["rel"])
        existants = [b for b in br if os.path.isdir(os.path.join(b, rel_d)) and assez(b)]
        candidates = existants or sorted([b for b in br if assez(b)], key=libre, reverse=True)
        if not candidates:
            raise Refus("place insuffisante : %s à copier ; aucune branche du pool ne garde minfreespace + marge (%s)" % (go(taille), go(seuil)))
        plan["branche"] = candidates[0]
    plan["dest"] = os.path.join(plan["branche"], plan["rel"])
    plan["part"] = os.path.join(os.path.dirname(plan["dest"]), ".%s.rapatriement.part" % plan["nom"])
    plan["libre_avant"] = libre(plan["branche"])
    return plan


def verifier_conditions(plan):
    """Avant de lire : box au repos et disque libre de tout autre gros transfert. Lève Report sinon."""
    if lecture_en_cours():
        raise Report("la box lit quelque chose : démarrage reporté")
    disque = disque_de(plan["branche"])
    if disque:
        occ = occupation(disque)
        if occ is not None and occ > SEUIL_OCCUPATION:
            raise Passager("disque %s déjà occupé à %d %% par un autre transfert : démarrage reporté" % (disque, round(occ * 100)))


def arr_controle(item):
    """RefreshMovie / RefreshSeries puis relecture du fichier : -> (statut, fichier) ; aucune autre écriture."""
    if item["type"] == "film":
        st = commande("radarr", {"name": "RefreshMovie", "movieIds": [item["radarr_id"]]})
        f = radarr("GET", "/movie/%d" % item["radarr_id"]).get("movieFile") or {}
    else:
        st = commande("sonarr", {"name": "RefreshSeries", "seriesId": item["sonarr_serie_id"]})
        e = sonarr("GET", "/episode/%d" % item["sonarr_episode_id"])
        f = sonarr("GET", "/episodefile/%d" % e["episodeFileId"]) if e.get("episodeFileId") else {}
    return st, f


def annexes(dossier):
    try:
        return [f for f in os.listdir(dossier) if ANNEXES.search(f) and os.path.isfile(os.path.join(dossier, f))
                and os.path.getsize(os.path.join(dossier, f)) < 100 * 1024 * 1024]
    except OSError:
        return []


def garder(t, debit_mo, choix_source):
    """Traite un ticket « garder » (film ou épisode). -> (etat, message).
    Si le registre porte une opération interrompue (etat « bascule »), elle est reprise : terminée, ou défaite si on ne peut pas la terminer."""
    e0 = registre().get(t["cle"]) or {}
    try:
        item = resoudre(t["cle"])
    except TitreAbsent:
        raise
    except RESEAU as x:
        service = "Radarr" if t["cle"].startswith("film:") else "Sonarr"
        if e0.get("etat") == "bascule":           # opération à moitié faite : jamais abandonnée, reprise dès que le service répond
            raise Report("%s injoignable (%s) : l'opération interrompue (étape %s) reste notée, reprise au prochain passage"
                         % (service, type(x).__name__, e0.get("etape")))
        raise Passager("%s injoignable (%s)" % (service, type(x).__name__))
    t["titre"], t["ids"] = item["titre"], ids_de(item)
    try:
        h_vu = hote(item.get("chemin_arr") or "")
        t["cible_vue"] = os.readlink(h_vu) if h_vu and os.path.islink(h_vu) else None
    except OSError:
        t["cible_vue"] = None
    if e0.get("etat") == "bascule":
        log("%s « %s » : opération interrompue à l'étape « %s » : reprise" % (t["cle"], item["titre"], e0.get("etape")))
        if not APPLIQUER:
            return "simule", "SIMULATION : reprise de l'étape « %s » (journal d'intention)" % e0.get("etape")
        return reprendre(e0, item)
    if e0.get("etat") == "sur_le_disque" and identite(e0, item)[0] == "copie":
        return "termine", "« %s » est déjà sur le disque (copie rapatriée en place)" % item["titre"]
    plan = preparer(item)
    log("%s « %s » : %s, %s, lien sur %s -> %s (branche %s, %s libres)" % (t["cle"], item["titre"], plan["cas"], go(plan["taille"]),
        plan.get("branche_lien") or plan.get("dossier_trident"), plan["dest"], plan["branche"], go(plan["libre_avant"])))
    verifier_conditions(plan)
    src = Source(plan["cible"], choix_source)
    log("  source : %s" % ("WebDAV local de Decypharr (sans cache rclone)" if src.mode == "webdav" else "montage rclone (écrit aussi dans le cache VFS)"))
    if src.taille() != plan["taille"]:
        raise Passager("taille de la source différente selon le WebDAV et le montage")
    if not APPLIQUER:
        return "simule", "SIMULATION : %s, %s depuis %s vers %s (branche %s, libre après : %s), durée estimée %d min à %d Mo/s." % (
            plan["cas"], go(plan["taille"]), src.mode, plan["dest"], plan["branche"], go(plan["libre_avant"] - plan["taille"]),
            plan["taille"] / (debit_mo * 1e6) / 60 * 2 + 1, debit_mo)
    inscrire_demande(dict(t, action="garder"), remise_a_zero=False)
    priorite_basse()
    etat_encours(t, etat="en_cours", message="Copie en cours.", plan={k: v for k, v in plan.items() if k != "src_stat"}, source=src.mode,
                 octets=0, total=plan["taille"], pct=0.0)
    sonde_avant = sonder(cible_hote(plan["cible"]), src.url if src.mode == "webdav" else None)
    if plan["cas"] == "trident-film" or plan["branche"] != plan.get("branche_lien"):
        creer_dossiers(plan["branche"], os.path.dirname(plan["rel"]))
    try:
        t0 = time.time()
        sha_flux = copier(t, src, plan["part"], plan["taille"], debit_mo)
        if os.path.getsize(plan["part"]) != plan["taille"]:
            raise Passager("taille copiée différente de la taille annoncée : copie retirée, elle sera refaite")
        etat_encours(t, message="Vérification (relecture du disque).", pct=100.0)
        sha_disque = relire(plan["part"], debit_mo * 2)
        if sha_disque != sha_flux:
            raise Passager("empreinte relue sur le disque différente de l'empreinte copiée : copie retirée, elle sera refaite")
        n_ech = echantillons(src, plan["part"], plan["taille"])
        sonde_apres = sonder(plan["part"])
        if sonde_apres != sonde_avant:
            raise Passager("ffprobe différent avant/après (pistes, codecs, HDR/DV ou durée) : copie retirée, elle sera refaite")
        if src.taille() != plan["taille"] or not os.path.islink(plan["lien"]) or os.readlink(plan["lien"]) != plan["cible"]:
            raise Echec("le lien ou la source a changé pendant la copie (nouvelle version ?) : la demande est gardée, "
                        "--surveiller relancera sur la nouvelle version")
        os.chown(plan["part"], MEDIA_UID, MEDIA_GID)
        os.chmod(plan["part"], 0o664)
        os.utime(plan["part"], ns=plan["src_stat"])
        log("  copie vérifiée : sha256 %s…, %d échantillons identiques à la source, ffprobe identique (%s), %.1f Mo/s"
            % (sha_flux[:16], n_ech, "; ".join(resume_sonde(sonde_avant)["pistes"])[:160], t.get("debit_copie_mo_s", 0)))
    except BaseException as e:
        src.fermer()
        garder_part = isinstance(e, Report) or (isinstance(e, Passager) and e.garder_part)
        if not garder_part:
            t.pop("copie", None)                         # .part retiré : pas de reprise à un point qui n'existe plus
        if not garder_part and os.path.lexists(plan["part"]):
            os.unlink(plan["part"])
            if plan["cas"] == "trident-film":
                try:
                    os.rmdir(os.path.dirname(plan["dest"]))      # dossier créé pour la copie, resté vide
                except OSError:
                    pass
        raise
    src.fermer()
    p = {k: v for k, v in plan.items() if k != "src_stat"}
    entree = {"cle": t["cle"], "type": item["type"], "titre": item["titre"], "ids": ids_de(item),
              "cas": plan["cas"], "chemin": plan["lien"] if plan["cas"] == "trident-serie" else os.path.join(POOL, plan["rel"]),
              "branche": plan["branche"],
              "cible_origine": plan["cible"], "lien_origine": plan["lien"], "lien_mtime": plan["lien_mtime"], "taille": plan["taille"],
              "sha256": sha_flux, "ffprobe": resume_sonde(sonde_avant), "source": src.mode, "date": time.strftime("%F %T"),
              "duree_s": round(time.time() - t0), "debit_mo_s": t.get("debit_copie_mo_s"),
              "fichier_id_origine": item.get("fichier_id"), "chemin_arr_origine": item.get("chemin_arr"),
              "etat": "bascule", "etape": "avant_replace", "plan": p, "debut_bascule": time.strftime("%F %T"),
              "precedent": {k: v for k, v in e0.items() if k not in ("plan",)} if e0 and e0.get("etat") in ("demande", "a_rapatrier") else None}
    if plan["cas"] == "trident-film":
        entree["dossier_radarr_origine"] = item["brut"]["path"]
    poser_entree(entree, "bascule:avant_replace")          # journal d'intention AVANT os.replace
    return poursuivre(entree, item, verifie=True)


# ---------------------------------------------------------------------------------------------------------------- journal d'intention / reprise
def jalon(entree, etape, **maj):
    entree.update(etape=etape, **maj)
    poser_entree(entree, "bascule:%s" % etape)


def lien_inchange(chemin, cible):
    try:
        return os.path.islink(chemin) and os.readlink(chemin) == cible
    except OSError:
        return False


def vrai_fichier(h, taille):
    try:
        return os.path.isfile(h) and not os.path.islink(h) and os.stat(h).st_size == taille
    except OSError:
        return False


def sha_fichier(h):
    return relire(h, DEBIT_MO * 2)


def revenir_demande(entree, msg, echec=True):
    """Opération défaite (lien d'origine intact) : l'entrée redevient l'intention (« demande » ou « a_rapatrier ») avec la cible en échec,
    pour que --surveiller relance sur une NOUVELLE version (jamais en boucle sur la même)."""
    prec = entree.get("precedent") or {}
    base = dict(prec) if prec.get("etat") == "a_rapatrier" else {
        "cle": entree["cle"], "type": entree["type"], "titre": entree["titre"], "ids": entree.get("ids") or {}, "etat": "demande",
        "date_demande": prec.get("date_demande") or entree.get("date"), "origine": prec.get("origine")}
    base.update(message=msg[:300], dernier_essai=int(time.time()))
    if echec:
        base.update(cible_echec=entree.get("cible_origine"), echecs=int(prec.get("echecs") or 0) + 1)
    def fn(reg):
        reg[entree["cle"]] = base
    maj_registre(fn, "defait")


def poursuivre(entree, item, verifie=False):
    """Machine à états de la bascule, rejouable depuis n'importe quelle étape notée au registre."""
    try:
        if entree["cas"] in ("pool", "trident-serie"):          # trident-serie : remplacement en place, même logique que le pool
            return poursuivre_pool(entree, item, verifie)
        return poursuivre_trident(entree, item, verifie)
    except Anomalie as e:
        entree.update(etat="a_examiner", message=str(e)[:300])
        entree.pop("_defait", None)
        poser_entree(entree, "a_examiner")
        notifier("Garder sur le disque : à examiner", "%s : %s" % (entree["titre"], str(e)[:400]), 4, "warning")
        raise Echec(str(e))
    except (Echec, Refus) as e:
        revenir_demande(entree, str(e))
        raise
    except Report as e:
        if (registre().get(entree["cle"]) or {}).get("etat") == "bascule" and entree.get("_defait"):
            revenir_demande(entree, str(e), echec=False)
        raise


def reprendre(entree, item=None):
    """Reprise d'une opération interrompue (coupure, exception) : terminer si possible, sinon défaire. -> (etat, message)."""
    if item is None:
        item = resoudre(entree["cle"])
    log("  reprise de %s à l'étape « %s »" % (entree["cle"], entree.get("etape")))
    r = poursuivre(entree, item, verifie=False)
    return r[0], "reprise après interruption : " + r[1]


def retirer_part(p):
    if os.path.lexists(p["part"]):
        os.unlink(p["part"])


def poursuivre_pool(entree, item, verifie):
    p = entree["plan"]
    lien_b = os.path.join(p["branche_lien"], p["rel"])
    if entree["etape"] == "avant_replace":
        if os.path.lexists(p["part"]):
            if not lien_inchange(lien_b, entree["cible_origine"]):
                retirer_part(p)
                raise Echec("le lien a changé avant la bascule (nouvelle version ?) : copie retirée, lien actuel intact ; la demande est gardée")
            if not verifie and not (vrai_fichier(p["part"], entree["taille"]) and sha_fichier(p["part"]) == entree["sha256"]):
                retirer_part(p)
                entree["_defait"] = True
                raise Report("copie interrompue avant la bascule et incomplète : retirée, elle sera refaite")
            bascule_pool(p, entree)
        elif vrai_fichier(p["dest"], entree["taille"]):
            if not verifie and sha_fichier(p["dest"]) != entree["sha256"]:
                raise Anomalie("après coupure, le fichier en place n'a pas l'empreinte attendue : à examiner à la main (%s)" % p["dest"])
            bascule_pool(p, entree)                          # autre branche : finit de retirer le lien et vérifie la vue du pool
        else:
            entree["_defait"] = True
            raise Report("copie interrompue avant la bascule (rien de basculé, lien intact) : elle sera refaite")
        jalon(entree, "remplace")
    st, f = "non fait", {}
    try:
        st, f = arr_controle(item)
    except Exception as e:
        st, f = "non fait (%s)" % type(e).__name__, {"id": item["fichier_id"], "path": item["chemin_arr"], "size": entree["taille"]}
        entree["avertissement"] = "rafraîchissement de contrôle impossible : %s" % st
    if f.get("id") != entree.get("fichier_id_origine") or f.get("path") != entree.get("chemin_arr_origine") or f.get("size") != entree["taille"]:
        log("  ATTENTION : après %s, %s a changé l'enregistrement du fichier (%s)" % ("RefreshMovie" if item["type"] == "film" else "RefreshSeries",
            "Radarr" if item["type"] == "film" else "Sonarr", json.dumps({k: f.get(k) for k in ("id", "path", "size")}, ensure_ascii=False)[:200]))
        entree["avertissement"] = "enregistrement du fichier modifié par le rafraîchissement de contrôle"
    entree["fichier_id"] = f.get("id")
    entree["chemin_arr"] = f.get("path")
    entree["integrite"] = forcer_integrite(f.get("id"), item["type"], entree)
    entree["kodi"] = kodi_voit(entree["chemin"])
    entree.update(etat="sur_le_disque", etape=None, plan=None, precedent=None, fin_bascule=time.strftime("%F %T"))
    entree.pop("_defait", None)
    poser_entree(entree, "rapatrie")
    msg = "Sur le disque : %s (%s, %s s, %s Mo/s), même chemin ; %s %s." % (item["titre"], go(entree["taille"]), entree.get("duree_s"),
          entree.get("debit_mo_s"), "RefreshMovie" if item["type"] == "film" else "RefreshSeries", st)
    return "termine", msg


def bascule_pool(plan, entree):
    """Remplacement du lien par le fichier (rejouable). Même branche : os.replace atomique. Autre branche (manque de place) : contrôle explicite."""
    if os.path.lexists(plan["part"]):
        os.replace(plan["part"], plan["dest"])
        fsync_dossier(os.path.dirname(plan["dest"]))
        log("  bascule (os.replace) sur la branche %s" % plan["branche"])
        coupure("apres_replace")
    if plan["branche"] == plan["branche_lien"]:
        return
    lien_a = os.path.join(plan["branche_lien"], plan["rel"])
    if os.path.islink(lien_a):
        os.unlink(lien_a)
        fsync_dossier(os.path.dirname(lien_a))
    vu = os.path.join(POOL, plan["rel"])
    ok = False
    for _ in range(20):                          # caches d'attributs de mergerfs (1 s par défaut) : on laisse le temps
        ok = os.path.lexists(vu) and not os.path.islink(vu) and os.stat(vu).st_size == plan["taille"]
        if ok:
            break
        time.sleep(0.5)
    if not ok:
        if not os.path.lexists(lien_a):
            os.symlink(plan["cible"], lien_a)
            os.lchown(lien_a, MEDIA_UID, MEDIA_GID)
        os.unlink(plan["dest"])
        raise Echec("bascule sur une autre branche non vérifiée : lien remis en place")
    entree["branche_lien_origine"] = plan["branche_lien"]
    log("  bascule contrôlée sur une autre branche (%s -> %s) : le pool montre bien le fichier" % (plan["branche_lien"], plan["branche"]))


def retirer_copie_trident(p):
    """Défait la copie du cas Trident : fichier et annexes copiés retirés du pool, dossier retiré s'il est vide. Le Trident n'est pas touché."""
    retirer_part(p)
    d = os.path.dirname(p["dest"])
    if os.path.lexists(p["dest"]) and not os.path.islink(p["dest"]):
        os.unlink(p["dest"])
    for a in annexes(p["dossier_trident"]):
        try:
            os.unlink(os.path.join(d, a))
        except OSError:
            pass
    try:
        os.rmdir(d)
    except OSError:
        pass


def poursuivre_trident(entree, item, verifie):
    p = entree["plan"]
    if entree["etape"] == "avant_replace":
        if os.path.lexists(p["part"]):
            if not lien_inchange(p["lien"], entree["cible_origine"]):
                retirer_copie_trident(p)
                raise Echec("le lien du Trident a changé avant la bascule (nouvelle version ?) : copie retirée ; la demande est gardée")
            if not verifie and not (vrai_fichier(p["part"], entree["taille"]) and sha_fichier(p["part"]) == entree["sha256"]):
                retirer_copie_trident(p)
                entree["_defait"] = True
                raise Report("copie interrompue avant la bascule et incomplète : retirée, elle sera refaite")
            os.replace(p["part"], p["dest"])
            fsync_dossier(os.path.dirname(p["dest"]))
            coupure("apres_replace")
        elif not vrai_fichier(p["dest"], entree["taille"]) or (not verifie and sha_fichier(p["dest"]) != entree["sha256"]):
            retirer_copie_trident(p)
            entree["_defait"] = True
            raise Report("copie interrompue avant la bascule : retirée (lien du Trident intact), elle sera refaite")
        jalon(entree, "copie_en_place")
    if entree["etape"] == "copie_en_place":
        if not lien_inchange(p["lien"], entree["cible_origine"]):
            retirer_copie_trident(p)
            raise Echec("le lien du Trident a changé (nouvelle version ?) : copie retirée ; la demande est gardée")
        for a in annexes(p["dossier_trident"]):
            d = os.path.join(os.path.dirname(p["dest"]), a)
            if not os.path.exists(d):
                shutil.copy2(os.path.join(p["dossier_trident"], a), d)
                os.chown(d, MEDIA_UID, MEDIA_GID)
        jalon(entree, "put_radarr")                          # journal AVANT le PUT Radarr
    if entree["etape"] == "put_radarr":
        bascule_radarr_trident(item, p, entree)              # rejouable : PUT vers le pool, RefreshMovie, contrôle ; sinon tout est défait
        entree.update(etat="sur_le_disque", etape=None, plan=None, precedent=None, fin_bascule=time.strftime("%F %T"),
                      kodi={"etape": "a_faire", "ancien": p["lien"], "nouveau": entree["chemin"], "essais": 0},
                      integrite="nouveau fichier (contrôlé à la prochaine nuit)")
        entree.pop("_defait", None)
        entree.pop("message", None)
        poser_entree(entree, "rapatrie")
    etape_kodi_trident(entree)
    return "termine", "Sur le disque : %s (%s) déplacé du Trident vers le pool ; Radarr à jour ; fiche Kodi : %s." % (
        item["titre"], go(entree["taille"]), entree["kodi"].get("message", entree["kodi"]["etape"]))


def bascule_radarr_trident(item, plan, entree):
    """Cas Trident (rejouable) : chemin Radarr changé (moveFiles=false), RefreshMovie, contrôle de movieFile.
    Si Radarr ne reprend pas la copie : le chemin du Trident est remis ET relu par GET ; seulement alors la copie est retirée (Echec).
    Si Radarr ne répond pas (ou si le chemin relu n'est pas celui d'origine) : la copie est GARDÉE (Radarr pointe peut-être déjà
    dessus), l'entrée reste « bascule / put_radarr » avec attente_radarr, et Report : la reprise (--traiter ou --surveiller) terminera
    ou défera dès que Radarr répondra. Jamais de copie retirée sous un Radarr qui pourrait pointer dessus."""
    nouveau = arr_chemin(plan["dossier_pool"])
    attendu = arr_chemin(os.path.join(plan["dossier_pool"], plan["nom"]))
    try:
        film = radarr("GET", "/movie/%d" % item["radarr_id"])
        if film.get("path") != nouveau:
            radarr("PUT", "/movie/%d?moveFiles=false" % item["radarr_id"], dict(film, path=nouveau))
            coupure("apres_put")
        st, f = arr_controle(item)
    except Exception as e:
        st, f = "erreur %s" % type(e).__name__, {}
    if f.get("path") == attendu and os.path.isfile(hote(f["path"]) or "/nonexistent") and not os.path.islink(hote(f["path"])):
        entree["fichier_id"] = f.get("id")
        entree["chemin_arr"] = f.get("path")
        entree.pop("attente_radarr", None)
        log("  Radarr : chemin %s -> %s, movieFile %s (RefreshMovie %s)" % (entree["dossier_radarr_origine"], nouveau, f.get("id"), st))
        return
    log("  Radarr ne pointe pas le vrai fichier (%s, RefreshMovie %s) : retour au chemin du Trident" % (f.get("path") or "aucun fichier", st))
    remis, detail = remettre_chemin_radarr(item, entree["dossier_radarr_origine"])
    if remis:
        retirer_copie_trident(plan)
        entree.pop("attente_radarr", None)
        raise Echec("Radarr n'a pas repris le fichier copié (RefreshMovie %s) : chemin du Trident remis et vérifié par Radarr (%s), "
                    "copie retirée du pool ; lien du Trident intact" % (st, detail))
    a = entree.get("attente_radarr") or {}
    premiere = not a
    a = {"depuis": a.get("depuis") or time.strftime("%F %T"), "essais": int(a.get("essais") or 0) + 1,
         "raison": "RefreshMovie %s ; remise du chemin d'origine : %s" % (st, detail)}
    entree["attente_radarr"] = a
    msg = ("Radarr ne répond pas après le changement de chemin de « %s » (%s). La copie est GARDÉE sur le pool (%s) : Radarr pointe "
           "peut-être déjà dessus. Rien n'est retiré ; l'opération reste en cours (étape put_radarr, essai %d) et sera terminée, ou défaite "
           "proprement, dès que Radarr répondra (--surveiller, toutes les heures). Chemin d'origine à remettre si besoin : %s"
           % (entree["titre"], a["raison"], plan["dest"], a["essais"], entree["dossier_radarr_origine"]))
    entree["message"] = msg[:600]
    poser_entree(entree, "bascule:put_radarr_attente")
    log("  " + msg)
    if premiere:
        notifier("Garder sur le disque : Radarr injoignable", msg[:900], 4, "warning")
    raise Report(msg)


def remettre_chemin_radarr(item, origine):
    """Remet le chemin d'origine du film dans Radarr puis le RELIT par GET. -> (True, détail) seulement si le GET relit `origine`."""
    try:
        film = radarr("GET", "/movie/%d" % item["radarr_id"])
        if film.get("path") != origine:
            radarr("PUT", "/movie/%d?moveFiles=false" % item["radarr_id"], dict(film, path=origine))
        relu = radarr("GET", "/movie/%d" % item["radarr_id"]).get("path")
    except Exception as e:
        return False, "Radarr injoignable (%s)" % type(e).__name__
    if relu != origine:
        return False, "chemin relu %s au lieu de %s" % (relu, origine)
    try:
        st = commande("radarr", {"name": "RefreshMovie", "movieIds": [item["radarr_id"]]})
    except Exception as e:
        st = "non fait (%s) : Radarr retrouvera le lien au prochain rafraîchissement" % type(e).__name__
    return True, "chemin relu par GET, RefreshMovie %s" % st


def kodi_en_attente(e):
    return e.get("cas") == "trident-film" and e.get("etat") == "sur_le_disque" and \
        (e.get("kodi") or {}).get("etape") in ("a_faire", "en_cours", "etat_reporte", "echec")


def etape_kodi_trident(entree):
    """Fiche Kodi puis ancien lien du Trident en corbeille ; chaque sous-étape est notée au registre AVANT l'écriture Kodi (en_cours,
    etat_reporte) ; reportée (--surveiller) si verrou, lecture ou box éteinte ; un échec est retenté jusqu'à KODI_ESSAIS_MAX fois."""
    k = entree["kodi"]
    def jalon_k(et):
        k["etape"] = et
        poser_entree(entree, "kodi:%s" % et)
    try:
        r = kodi_basculer(k["ancien"], k["nouveau"], jalon=jalon_k)
    except Report as e:
        if k.get("etape") not in ("en_cours", "etat_reporte"):
            k["etape"] = "a_faire"
        k["message"] = "à faire plus tard (%s)" % e
        log("  Kodi : %s" % k["message"])
        poser_entree(entree, "kodi:report")
        return
    except Exception as e:
        k["essais"] = int(k.get("essais") or 0) + 1
        fin = k["essais"] >= KODI_ESSAIS_MAX
        k.update(etape="echec_definitif" if fin else "echec",
                 message="échec %d/%d (%s) : ancienne fiche gardée%s" % (k["essais"], KODI_ESSAIS_MAX, str(e)[:120],
                                                                         ", à revoir à la main" if fin else ", nouvel essai par --surveiller"))
        log("  Kodi : %s" % k["message"])
        poser_entree(entree, "kodi:echec")
        if fin:
            notifier("Garder sur le disque : fiche Kodi à revoir", "%s : %s" % (entree["titre"], k["message"]), 4, "warning")
        return
    k.update(etape="fait", message="nouvelle fiche %s, état reporté %s, ancienne(s) %s retirée(s)" % (r.get("nouvelle"), r.get("reporte"), r.get("ancienne")),
             resultat=r)
    if r.get("favoris"):
        k["message"] += " ; favoris à refaire : %s" % ", ".join(r["favoris"])
    log("  Kodi : %s" % k["message"])
    poser_entree(entree, "kodi:fait")
    ancien_lien_corbeille(entree)


def ancien_lien_corbeille(entree):
    """Cas Trident, après la fiche Kodi : l'ancien lien (et ses annexes) part dans la corbeille Radarr, seulement maintenant (l'ancienne
    fiche restait lisible jusque-là). Rejouable : la place en corbeille est notée au registre avant de retirer l'original."""
    ancien = entree["lien_origine"]
    if not (os.path.lexists(ancien) and os.path.islink(ancien)):
        return
    dossier = os.path.basename(os.path.dirname(ancien))
    dst = entree.get("lien_corbeille")
    if not (dst and os.path.islink(dst) and os.readlink(dst) == os.readlink(ancien)):
        dst = corbeille("radarr", entree["branche"], dossier, os.path.basename(ancien))
        os.symlink(os.readlink(ancien), dst)
        os.lchown(dst, MEDIA_UID, MEDIA_GID)
        entree["lien_corbeille"] = dst
        poser_entree(entree, "ancien_lien:corbeille")       # noté avant de retirer l'original : le retour sait le retrouver
    os.unlink(ancien)
    for a in annexes(os.path.dirname(ancien)):
        s = os.path.join(os.path.dirname(ancien), a)
        d = corbeille("radarr", entree["branche"], dossier, a)
        shutil.copy2(s, d)
        os.unlink(s)
    log("  ancien lien du Trident -> corbeille Radarr (%s)" % dst)
    poser_entree(entree, "ancien_lien:retire")


def identite(e, item, profond=False):
    """Le fichier courant de Radarr/Sonarr est-il la copie rapatriée de l'entrée ? -> (verdict, chemin hôte).
    L'IDENTITÉ d'une copie est son contenu (taille, sha256) et l'id du fichier chez Radarr/Sonarr, PAS son chemin : Radarr (renameMovies)
    et Sonarr (renameEpisodes) renomment les fichiers en production.
    'copie' : vrai fichier de même taille et (même id de fichier, ou même sha256) — le chemin peut avoir changé (renommage) ;
    'lien' : lien AllDebrid (nouvelle version en streaming, ou retour) ; 'autre' : vrai fichier au contenu différent (nouvelle version
    importée directement sur le disque) ; 'absent'. profond : sha256 relu même si l'id est identique (--retour)."""
    h = hote(item.get("chemin_arr") or "")
    if not h or not os.path.lexists(h):
        return "absent", h
    if est_lien_debrid(h):
        return "lien", h
    if os.path.islink(h) or not vrai_fichier(h, e.get("taille")):
        return "autre", h
    meme_id = bool(e.get("fichier_id")) and item.get("fichier_id") == e.get("fichier_id")
    if meme_id and not profond:
        return "copie", h
    if e.get("sha256"):
        return ("copie" if sha_fichier(h) == e["sha256"] else "autre"), h
    return ("copie" if meme_id or h == e.get("chemin") else "autre"), h


ETATS_LOCALE = ("nouvelle_locale", "remplace")          # « remplace » : ancien nom (registres d'avant le 19/12 soir), même sens


def message_locale(e, item):
    return ("une nouvelle version a été importée directement en vrai fichier sur le disque (%s, %s) à la place de la copie rapatriée le %s : "
            "le titre est déjà sur le disque, rien à faire. Retour au streaming impossible par l'outil : il remettrait le lien AllDebrid de "
            "l'ancienne version (moins bonne) ; pour libérer la place, passer par %s."
            % (item.get("chemin_arr"), go(item.get("taille_arr") or 0), e.get("date"), "Radarr" if e.get("type") == "film" else "Sonarr"))


def kodi_voit(h):
    """Lecture seule : Files.GetFileDetails du fichier par Samba (la box le voit-elle ?)."""
    try:
        if lecture_en_cours():
            return {"controle": "non fait (lecture en cours)"}
        r = kodi("Files.GetFileDetails", {"file": smb(h), "media": "video", "properties": ["size", "mimetype"]}, delai=30) or {}
        d = r.get("filedetails") or {}
        return {"controle": "ok" if int(d.get("size") or 0) == os.stat(h).st_size else "taille différente", "taille": d.get("size")}
    except ConnectionError:
        return {"controle": "box injoignable"}
    except Exception as e:
        return {"controle": "erreur %s" % str(e)[:80]}


# ---------------------------------------------------------------------------------------------------------------- retour
class RefusRemplace(Refus):
    """Le fichier courant n'est plus la copie rapatriée (meilleure version importée depuis) : retour refusé."""


def sous_dossier_corbeille_chemin(typ, local):
    """Radarr : <dossier du film> ; Sonarr : <dossier de la série>/<dossier de saison> (déduits du chemin, sans Radarr/Sonarr)."""
    if typ == "film":
        return os.path.basename(os.path.dirname(local))
    return os.path.join(os.path.basename(os.path.dirname(os.path.dirname(local))), os.path.basename(os.path.dirname(local)))


def retour_entree(entree, forcer_lien=False):
    """Remet le lien AllDebrid d'origine. -> message. Refus si la cible n'existe plus chez AllDebrid, si le fichier courant n'est plus la
    copie rapatriée (jamais de retour vers une version plus ancienne), ou si le titre a quitté Radarr/Sonarr (sauf forcer_lien).
    Rejouable : l'entrée passe « retour_en_cours » avant la première écriture ; une reprise termine le retour."""
    cle = entree["cle"]
    if entree.get("etat") == "bascule":
        raise Refus("rapatriement de « %s » interrompu (étape %s) : il sera repris par le prochain passage (--traiter ou --surveiller), "
                    "retour possible ensuite" % (entree["titre"], entree.get("etape")))
    if entree.get("etat") == "a_examiner":
        raise Refus("« %s » est à examiner à la main : %s" % (entree["titre"], entree.get("message", "")))
    if entree.get("etat") in ETATS_LOCALE:
        raise RefusRemplace(entree.get("message") or "une nouvelle version est déjà en vrai fichier sur le disque : rien à faire, retour impossible")
    reprise = entree.get("etat") == "retour_en_cours"
    sans_arr = False
    try:
        item = resoudre(cle)
    except TitreAbsent:
        service = "Radarr" if entree["type"] == "film" else "Sonarr"
        if not forcer_lien:
            raise Refus("« %s » n'est plus dans %s (titre supprimé) : retour par l'outil impossible sans lui ; la copie locale reste en place "
                        "(%s). Pour remettre quand même le lien AllDebrid d'origine, si sa cible existe encore : "
                        "rapatrier.py --retour %s --forcer-lien --appliquer" % (entree["titre"], service, entree["chemin"], cle))
        sans_arr = True
        item = {"cle": cle, "type": entree["type"], "titre": entree["titre"], "chemin_arr": arr_chemin(entree["chemin"]),
                "fichier_id": entree.get("fichier_id"), "radarr_id": (entree.get("ids") or {}).get("radarr_id"), "dossier_arr": None}
    cible = entree["cible_origine"]
    ch = cible_hote(cible)
    try:
        ok = ch and os.stat(ch).st_size == entree["taille"]
    except OSError:
        ok = False
    if ok and cible_webdav(cible):
        try:
            ok = Source(cible, "webdav").taille() == entree["taille"]
        except Exception:
            ok = os.path.exists(ch)
    if not ok:
        raise Refus("l'entrée AllDebrid d'origine n'existe plus (ou a changé de taille) : retour impossible, la copie locale est gardée")
    local = entree["chemin"]
    verdict, h = identite(entree, item if not reprise else dict(item, chemin_arr=arr_chemin(local)), profond=not reprise)
    if verdict == "copie" and h != local:
        log("  %s : la copie a été renommée par %s (%s -> %s) : retour sur le chemin actuel" % (
            cle, "Radarr" if entree["type"] == "film" else "Sonarr", os.path.basename(local), os.path.basename(h)))
        entree["chemin"] = local = h
    if reprise and verdict == "lien" and os.readlink(h) == cible:
        pass                                               # retour interrompu après la remise du lien : on le termine
    elif verdict == "lien":
        quoi = "le lien AllDebrid d'origine est déjà en place" if os.readlink(h) == cible else \
            "le fichier actuel est une nouvelle version en streaming (mise à niveau)"
        if not APPLIQUER:
            return "SIMULATION : %s : rien à défaire, le titre serait seulement retiré du registre." % quoi
        entree["_retire"] = True
        return "%s : rien à défaire, titre retiré du registre." % quoi
    elif verdict != "copie" and not (reprise and verdict == "absent"):
        raise RefusRemplace("« %s » : %s" % (entree["titre"], message_locale(entree, item)))
    service = "radarr" if entree["type"] == "film" else "sonarr"
    if not APPLIQUER:
        return "SIMULATION : lien %s -> %s, copie locale en corbeille %s%s%s." % (entree["lien_origine"], cible, service.capitalize(),
               ", chemin Radarr remis sur le Trident et fiche Kodi rebasculée" if entree["cas"] == "trident-film" else "",
               " (titre absent de %s : sans rafraîchissement)" % service.capitalize() if sans_arr else "")
    if not reprise:
        poser_entree(dict(entree, etat="retour_en_cours", debut_retour=time.strftime("%F %T")), "retour_en_cours")
    if entree["cas"] == "trident-serie":
        if not local.startswith(TRIDENT_SERIES + "/") or not os.path.lexists(local):
            raise Refus("copie locale introuvable sur le Trident (%s)" % local)
        branche, local_b = TRIDENT_RACINE, local          # corbeille sur le Trident : même disque, lien physique possible
        reel = trident_vers_pool(local)
        if reel:                                          # socle-20261224 : série déplacée vers le pool : corbeille sur la branche du pool
            branche = branche_de(rel_pool(reel))
            if not branche:
                raise Refus("copie locale introuvable sur les branches du pool (%s)" % reel)
            local_b = os.path.join(branche, rel_pool(reel))
    else:
        br = [b for b in branches() if os.path.lexists(os.path.join(b, rel_pool(local)))]
        if not br:
            raise Refus("copie locale introuvable sur les branches du pool")
        branche = br[0]
        local_b = os.path.join(branche, rel_pool(local))
    if entree["cas"] in ("pool", "trident-serie"):
        if not os.path.islink(local_b):
            tmp = os.path.join(os.path.dirname(local_b), ".%s.rapatriement.lien" % os.path.basename(local_b))
            if os.path.lexists(tmp):
                os.unlink(tmp)
            os.symlink(cible, tmp)
            os.lchown(tmp, MEDIA_UID, MEDIA_GID)
            try:
                os.utime(tmp, (entree.get("lien_mtime"),) * 2, follow_symlinks=False)
            except (OSError, TypeError):
                pass
            dst = corbeille(service, branche, sous_dossier_corbeille_chemin(entree["type"], local), os.path.basename(local))
            os.link(local_b, dst)                    # la copie existe désormais aussi dans la corbeille (même branche)
            os.utime(dst, None)                      # date du jour : purge de la corbeille dans 14 jours (30 avant le 25/12) comme les autres
            os.replace(tmp, local_b)                 # atomique : le chemin passe du fichier au lien, jamais vide
            fsync_dossier(os.path.dirname(local_b))
            coupure("retour_lien_remis")
            entree["copie_corbeille"] = dst
        if sans_arr:
            return "lien AllDebrid remis (%s), copie locale en corbeille ; titre absent de %s : aucun rafraîchissement" % (os.readlink(local), service.capitalize())
        st, f = arr_controle(item)
        integ = forcer_integrite(f.get("id"), item["type"])
        return "lien AllDebrid remis (%s), copie locale en corbeille %s ; %s %s, fichier %s %s ; intégrité %s" % (
            os.readlink(local), entree.get("copie_corbeille", "(déjà faite)"), "RefreshMovie" if service == "radarr" else "RefreshSeries", st,
            f.get("id"), go(f.get("size") or 0), integ)
    # cas Trident : lien remis sur le Trident, Radarr remis sur le dossier d'origine, fiche Kodi rebasculée, copie en corbeille
    ancien = entree["lien_origine"]
    os.makedirs(os.path.dirname(ancien), exist_ok=True)
    if not os.path.lexists(ancien):
        os.symlink(cible, ancien)
        try:
            os.lchown(ancien, MEDIA_UID, MEDIA_GID)
        except OSError:
            pass
    dossier_pool = os.path.dirname(local)
    for a in annexes(dossier_pool):
        d = os.path.join(os.path.dirname(ancien), a)
        if not os.path.exists(d):
            shutil.copy2(os.path.join(dossier_pool, a), d)
    lc = entree.get("lien_corbeille")
    if lc and os.path.lexists(lc):
        os.unlink(lc)
    st = "non fait (titre absent de Radarr)"
    if not sans_arr:
        film = radarr("GET", "/movie/%d" % item["radarr_id"])
        if film.get("path") != entree["dossier_radarr_origine"]:
            radarr("PUT", "/movie/%d?moveFiles=false" % item["radarr_id"], dict(film, path=entree["dossier_radarr_origine"]))
            coupure("retour_put")
        st, f = arr_controle(item)
        if f.get("path") != arr_chemin(ancien):
            raise Echec("Radarr ne pointe pas le lien remis (%s) : à revoir à la main ; relancer --retour %s --appliquer termine le retour"
                        % (f.get("path"), cle))
    # la fiche Kodi du pool peut porter un autre nom que la copie actuelle (Radarr a renommé la copie après la fiche, rebascule pas
    # encore faite) : tous les chemins connus sont cherchés, l'état vu est reporté depuis la fiche trouvée
    connus = [local]
    kk = entree.get("kodi") or {}
    for x in [kk.get("nouveau")] + (kk.get("ancien") if isinstance(kk.get("ancien"), list) else [kk.get("ancien")]):
        if isinstance(x, str) and x and x != ancien and x not in connus and rel_pool(x):
            connus.append(x)
    k = dict(entree.get("kodi_retour") or {}, ancien=connus if len(connus) > 1 else local, nouveau=ancien)
    k.setdefault("etape", "a_faire")
    k.setdefault("essais", 0)
    entree["kodi_retour"] = k
    etape_kodi_retour(entree)
    d = os.path.basename(dossier_pool)
    if os.path.lexists(local_b) and not os.path.islink(local_b):
        dst = corbeille("radarr", branche, d, os.path.basename(local))
        os.rename(local_b, dst)
        os.utime(dst, None)
    for a in annexes(os.path.join(branche, rel_pool(dossier_pool))):
        os.rename(os.path.join(branche, rel_pool(dossier_pool), a), corbeille("radarr", branche, d, a))
    try:
        os.rmdir(os.path.join(branche, rel_pool(dossier_pool)))
    except OSError:
        pass
    return "lien remis sur le Trident, Radarr remis sur %s (RefreshMovie %s), copie locale en corbeille ; fiche Kodi : %s" % (
        entree["dossier_radarr_origine"], st, "rebasculée sur le Trident" if k["etape"] == "fait" else k.get("message") or k["etape"])


def etape_kodi_retour(entree):
    """Retour Trident : fiche Kodi rebasculée du pool vers le Trident (scan ciblé, état vu reporté, fiche du pool retirée), sous les mêmes
    gardes que l'aller (KODI-VERROU, jamais pendant une lecture, box injoignable = plus tard). Report : sans compter ; autre échec :
    compté, au plus KODI_ESSAIS_MAX, puis echec_definitif avec alerte. Modifie entree['kodi_retour'] (pas le registre)."""
    k = entree["kodi_retour"]
    if k.get("etape") in ("fait", "echec_definitif"):
        return
    try:
        r = kodi_basculer(k["ancien"], k["nouveau"])
    except Report as e:
        k.update(etape="a_faire" if k.get("etape") != "echec" else "echec", message="à rebasculer plus tard (%s)" % e)
        log("  Kodi (retour) : %s" % k["message"])
        return
    except Exception as e:
        k["essais"] = int(k.get("essais") or 0) + 1
        fin = k["essais"] >= KODI_ESSAIS_MAX
        k.update(etape="echec_definitif" if fin else "echec",
                 message="échec %d/%d (%s)%s" % (k["essais"], KODI_ESSAIS_MAX, str(e)[:120] or type(e).__name__,
                                                ", à revoir à la main" if fin else ", nouvel essai par --surveiller"))
        log("  Kodi (retour) : %s" % k["message"])
        if fin:
            notifier("Garder sur le disque : fiche Kodi à revoir (retour)", "%s : fiche Kodi non rebasculée sur le Trident : %s"
                     % (entree["titre"], k["message"]), 4, "warning")
        return
    if not APPLIQUER:
        k["message"] = "simulation : %s" % r.get("simulation")
        return
    k.update(etape="fait", resultat=r, message="fiche rebasculée sur le Trident (nouvelle fiche %s, état reporté %s)" % (r.get("nouvelle"), r.get("reporte")))
    log("  Kodi (retour) : %s" % k["message"])


def finir_retour(cle, entree, evenement="retour"):
    """Fin d'un --retour (chemin normal OU reprise par --surveiller) : entrée retirée, sauf si la fiche Kodi du Trident reste à rebasculer :
    elle passe alors « retour_kodi » (même état, mêmes essais, même alerte dans les deux chemins)."""
    def fn(reg):
        sortie = reg.pop(cle, None) or entree
        k = entree.get("kodi_retour") or {}
        if k.get("etape") in ("a_faire", "echec", "echec_definitif"):
            reg[cle] = dict(sortie, etat="retour_kodi", kodi_retour=k, plan=None,
                            message="retour au streaming fait ; fiche Kodi à rebasculer sur le Trident (%s)" % (k.get("message") or k["etape"]))
    maj_registre(fn, evenement)


def entrees_pour(spec):
    reg = {c: e for c, e in registre().items() if e.get("etat") != "retour_kodi"}
    m = RX_CLE.match(spec)
    if m and m.group(1) in ("film", "episode"):
        return [reg[spec]] if spec in reg else []
    if m:
        sid, s = int(m.group(2)), m.group(3)
        return [e for e in reg.values() if e["type"] == "episode" and (e.get("ids") or {}).get("sonarr_serie_id") == sid
                and (s is None or (e.get("ids") or {}).get("saison") == int(s))]
    mot = spec.lower()
    return [e for e in reg.values() if mot in (e.get("titre") or "").lower()]


RX_PART = re.compile(r"^\..+\.rapatriement\.part$")


def parts_de(t):
    return {p for p in ((t.get("plan") or {}).get("part"), (t.get("copie") or {}).get("part")) if isinstance(p, str) and p}


def retirer_part_ticket(t):
    """.part gardé par un ticket interne en attente (report de lecture, passager avec garder_part) -> retiré. Seulement sous le verrou de
    traitement (seul son détenteur écrit des .part : aucun autre processus n'est en train de copier) et si aucun ticket d'en-cours/
    (copie interrompue à reprendre) ne l'utilise. Le chemin doit être un .<nom>.rapatriement.part ordinaire sous une branche du pool.
    -> True si un .part a été retiré."""
    if not APPLIQUER or not parts_de(t):
        return False
    if not VERROU_TENU["v"]:
        log("  %s : copie partielle gardée (verrou de traitement non tenu)" % t["cle"])
        return False
    en_cours = set()
    for x in tickets(ENCOURS):
        en_cours |= parts_de(x)
    racines = [r.rstrip("/") + "/" for r in branches() + [POOL, TRIDENT_SERIES]]
    fait = False
    for p in parts_de(t):
        if p in en_cours or not os.path.lexists(p) or os.path.islink(p) or not os.path.isfile(p) or not RX_PART.match(os.path.basename(p)):
            continue
        reel = os.path.realpath(os.path.dirname(p)) + "/"
        if not any(reel.startswith(os.path.realpath(r) + "/") or reel == os.path.realpath(r) + "/" for r in racines):
            log("  %s : copie partielle hors du pool, laissée : %s" % (t["cle"], p))
            continue
        os.unlink(p)
        fait = True
        log("  %s : copie partielle supprimée (%s)" % (t["cle"], os.path.basename(p)))
        if (t.get("plan") or {}).get("cas") == "trident-film":
            try:
                os.rmdir(os.path.dirname(p))                 # dossier créé pour la copie, resté vide
            except OSError:
                pass
    return fait


def annuler_tickets_garder(cle):
    """Tickets « garder » de `cle` encore en file ou en attente -> fermés « annule » ; le .part gardé d'un ticket interne en attente est
    retiré (retirer_part_ticket). -> nombre de copies partielles supprimées. Les tickets de file/ (données non fiables) ne désignent
    jamais un fichier à supprimer."""
    n = 0
    if not APPLIQUER:
        return n
    for d in (FILE, A_TRAITER, ATTENTE):
        for t in tickets(d):
            if t["cle"] == cle and t.get("action", "garder") == "garder":
                retire = d != FILE and retirer_part_ticket(t)
                n += retire
                t.pop("copie", None)
                deplacer(t, TERMINES, etat="annule", message="Annulé : retour au streaming demandé%s." % (
                    " (copie partielle supprimée)" if retire else ""), fin=int(time.time()))
    return n


def faire_retour(spec, forcer_lien=False):
    entrees = entrees_pour(spec)
    if not entrees:
        raise Refus("aucun titre gardé sur le disque ne correspond à « %s »" % spec)
    if not RX_CLE.match(spec) and len({e["titre"].split(" S")[0] for e in entrees}) > 1:
        raise Refus("« %s » désigne plusieurs titres : %s" % (spec, ", ".join(sorted({e['titre'] for e in entrees}))[:300]))
    msgs, refus, injoignables = [], [], 0
    for e in entrees:
        if e.get("etat") in ("demande", "echec_definitif"):
            n_parts = annuler_tickets_garder(e["cle"])
            m = "demande annulée, copie partielle supprimée" if n_parts else "demande annulée (rien n'avait encore été copié)"
            if APPLIQUER:
                retirer_entree(e["cle"], "demande_annulee")
            msgs.append("%s : %s" % (e["titre"], m))
            log("retour %s : %s" % (e["cle"], m))
            continue
        # les tickets « garder » ne sont annulés qu'APRÈS un retour accepté : un refus (bascule en cours, Radarr injoignable…) ne ferme
        # rien (la reprise d'une bascule termine le rapatriement et ferme elle-même son ticket)
        try:
            try:
                m = retour_entree(e, forcer_lien)
            except RESEAU as x:
                service = "Radarr" if e["type"] == "film" else "Sonarr"
                en_cours = APPLIQUER and (registre_ou_vide()[0].get(e["cle"]) or {}).get("etat") == "retour_en_cours"
                if en_cours:
                    raise Injoignable("%s injoignable (%s) pendant le retour : le retour est commencé et noté, il sera terminé "
                                      "automatiquement (--surveiller) ; réessayer plus tard est aussi possible" % (service, type(x).__name__))
                raise Injoignable("%s injoignable (%s), réessayer plus tard : rien n'a été modifié" % (service, type(x).__name__))
        except Injoignable as x:
            injoignables += 1
            refus.append("%s : refusé : %s" % (e["titre"], x))
            log("retour %s refusé : %s" % (e["cle"], x))
            continue
        except RefusRemplace as x:
            if APPLIQUER and e.get("etat") not in ETATS_LOCALE:
                def fn(reg, cle=e["cle"], msg=str(x)):
                    if cle in reg:
                        reg[cle].update(etat="nouvelle_locale", message=msg[:600])
                maj_registre(fn, "nouvelle_locale")
            refus.append("%s : refusé : %s" % (e["titre"], x))
            log("retour %s refusé : %s" % (e["cle"], x))
            continue
        except Refus as x:
            refus.append("%s : refusé : %s" % (e["titre"], x))
            log("retour %s refusé : %s" % (e["cle"], x))
            continue
        n_parts = annuler_tickets_garder(e["cle"])
        if n_parts:
            m += " ; demande en attente annulée, copie partielle supprimée"
        msgs.append("%s : %s" % (e["titre"], m))
        log("retour %s : %s" % (e["cle"], m))
        if APPLIQUER:
            finir_retour(e["cle"], e)
    if refus and not msgs:
        raise (Injoignable if injoignables == len(refus) else Refus)(" ; ".join(refus))
    return msgs + refus


# ---------------------------------------------------------------------------------------------------------------- ajouter / traiter / surveiller
def ajouter(spec, saison=None, origine="commande", raison=""):
    m = RX_CLE.match(spec)
    if not m:
        raise Refus("format : film:<radarrId> | episode:<sonarrEpisodeId> | serie:<sonarrSeriesId> [saison]")
    if m.group(3) is not None:
        saison = int(m.group(3))
    genre, ident = m.group(1), int(m.group(2))
    if genre in ("film", "episode"):
        cle = "%s:%d" % (genre, ident)
        ex = en_attente_pour(cle)
        if ex and relance_explicite(ex, {"cle": cle, "action": "garder", "origine": origine}):
            reveiller()
            return [ex], "nouvel essai immédiat de « %s » (compteurs remis à zéro)" % (ex.get("titre") or cle)
        if ex:
            return [], "déjà en file (%s)" % ex.get("etat")
        item = resoudre(cle)
        try:
            plan = preparer(item)
            quoi = "%s, %s (%s)" % (go(plan["taille"]), plan["cas"], plan["dest"])
        except Passager as x:                    # état passager : la demande est gardée, le traitement réessaiera
            quoi = "pas faisable tout de suite (%s) : nouvel essai automatique" % x
        t = nouveau_ticket(cle, origine=origine, raison=raison)
        t["titre"], t["ids"] = item["titre"], ids_de(item)
        if APPLIQUER:
            deposer(t)
        return [t], "%s « %s » : %s" % ("ticket déposé" if APPLIQUER else "SIMULATION", item["titre"], quoi)
    s, eps = episodes_serie(ident, saison)
    groupe = "serie:%d%s" % (ident, ":%d" % saison if saison is not None else "")
    trident = (s.get("path") or "").startswith("/data/trident/series/")   # remplacement en place sur le Trident (cas trident-serie)
    if trident and trident_vers_pool(os.path.join(hote(s["path"]) or "", "x")):
        trident = False                  # socle-20261224 : dossier de série devenu un lien vers le pool : place comptée sur le pool
    a_faire, total, deja = [], 0, 0
    for e, f in eps:
        h = hote((f or {}).get("path") or "")
        if not h or not os.path.lexists(h):
            continue
        if not est_lien_debrid(h):
            deja += 1
            continue
        cle = "episode:%d" % e["id"]
        if en_attente_pour(cle):
            continue
        a_faire.append((cle, "%s S%02dE%02d" % (s["title"], e["seasonNumber"], e["episodeNumber"]),
                        {"sonarr_episode_id": e["id"], "sonarr_serie_id": s["id"], "tvdb_id": s.get("tvdbId"), "tmdb_id": s.get("tmdbId"),
                         "saison": e["seasonNumber"], "episode": e["episodeNumber"]}))
        total += f.get("size") or 0
    if not a_faire:
        return [], "« %s »%s : rien à rapatrier (%d épisodes déjà sur le disque)" % (s["title"], " saison %d" % saison if saison is not None else "", deja)
    reste = ""
    if trident:
        # Trident : on dépose dans l'ordre (saison, épisode) tant que la marge est gardée ; le reste est signalé, pas refusé en bloc
        place, cumul, garde = max(0, libre(TRIDENT_RACINE) - MARGE_TRIDENT), 0, []
        tailles = {"episode:%d" % e["id"]: (f or {}).get("size") or 0 for e, f in eps}
        for x in a_faire:
            if cumul + tailles[x[0]] > place:
                break
            cumul += tailles[x[0]]
            garde.append(x)
        if len(garde) < len(a_faire):
            reste = " ; %d épisodes NON déposés (marge de %s sur le Trident), à partir de %s" % (len(a_faire) - len(garde), go(MARGE_TRIDENT),
                    a_faire[len(garde)][1])
        if not garde:
            raise Refus("place insuffisante sur le Trident pour « %s » : %s libres, marge gardée %s" % (s["title"], go(libre(TRIDENT_RACINE)), go(MARGE_TRIDENT)))
        a_faire, total = garde, cumul
    br = branches()
    place = sum(max(0, libre(b) - seuil_branche()) for b in br)
    if not trident and total > place:
        raise Refus("place insuffisante pour « %s » : %s à copier, %s utilisables (minfreespace + marge de %s gardés)" % (
            s["title"], go(total), go(place), go(MARGE)))
    out = []
    for i, (cle, titre, ids) in enumerate(a_faire):
        t = nouveau_ticket(cle, origine=origine, raison=raison, groupe=groupe)
        t["id"] = t["id"][:16] + "%04d" % (i % 10000)     # ordre (saison, épisode) gardé dans la file (titans-disque-20261222)
        t["titre"], t["ids"] = titre, ids
        if APPLIQUER:
            deposer(t)
            time.sleep(0.001)
        out.append(t)
    return out, "%s « %s »%s : %d épisodes, %s (%d déjà sur le disque)%s" % ("tickets déposés" if APPLIQUER else "SIMULATION", s["title"],
           " saison %d" % saison if saison is not None else "", len(out), go(total), deja, reste)


def notifier(titre, message, prio=3, tags="floppy_disk"):
    """ia-autour-20261225 : envoi par le point commun lib_commun.ntfy (politique des notifications : « Sur le disque », « Garder sur le
    disque », « Retour au streaming » vont au bilan du matin ou au journal, jamais sur le téléphone ; heures calmes ; essais sur media-essai).
    Avant, un envoi direct sonnait le jour (audit du 25/12 : 24/12 à 15:48 et 22:56). Bibliothèque absente : rien n'est envoyé (journal)."""
    if not APPLIQUER:
        return
    jeton = sec("NTFY_TOKEN")
    if not jeton:
        return
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import lib_commun
    except Exception as e:
        log("ntfy : bibliothèque commune absente (%s), rien envoyé : %s" % (type(e).__name__, titre))
        return
    if not lib_commun.ntfy(titre, message, priorite=prio, tags=[t for t in tags.split(",") if t], url=NTFY.rstrip("/") + "/",
                           timeout=20, jeton=jeton, regrouper=False):
        log("ntfy : échec de l'envoi")


def notifier_fin(t):
    """Une notification par titre ; pour une série (groupe), une seule à la fin du groupe (+ chaque échec)."""
    ok = t["etat"] == "termine"
    if t["cle"].startswith("serie:") and t.get("action") != "retour" and ok:
        return                                   # demande de série éclatée : les épisodes notifieront à la fin du groupe
    if t.get("groupe"):
        if not ok:
            notifier("Garder sur le disque : échec", "%s : %s" % (t.get("titre"), t["message"]), 3, "warning")
        restants = [x for d in (FILE, A_TRAITER, ENCOURS, ATTENTE) for x in tickets(d) if x.get("groupe") == t["groupe"]]
        if restants:
            return
        fin = [x for x in tickets(TERMINES) if x.get("groupe") == t["groupe"] and x.get("cree", 0) >= t.get("cree", 0) - 86400 * 7]
        n_ok = sum(1 for x in fin if x["etat"] == "termine")
        notifier("Sur le disque : %s" % t.get("titre", "").rsplit(" S", 1)[0],
                 "%d épisode(s) rapatrié(s), %d en échec ou refusé(s)." % (n_ok, len(fin) - n_ok), 3, "floppy_disk")
        return
    if t.get("action") == "retour":
        notifier("Retour au streaming : %s" % t.get("titre", t["cle"]), t["message"][:500], 3, "leftwards_arrow_with_hook")
    elif ok:
        notifier("Sur le disque : %s" % t.get("titre", t["cle"]), t["message"][:500], 3, "floppy_disk")
    else:
        quoi = {"refuse": "Refusé", "echec_definitif": "Échec définitif"}.get(t["etat"], "Échec")
        notifier("Garder sur le disque : %s" % t.get("titre", t["cle"]), "%s : %s" % (quoi, t["message"][:480]),
                 4 if t["etat"] in ("echec", "echec_definitif") else 3, "warning")


def apres_ticket(t, etat, msg):
    """Registre après un ticket « garder » terminé :
    refus (DÉFINITIF : titre absent, place insuffisante, déjà un vrai fichier…) -> l'intention « demande » est retirée ;
    échec -> la demande est gardée avec la cible en échec (relance par --surveiller sur une NOUVELLE version) ;
    echec_definitif (refus passager répété PASSAGERS_MAX fois) -> entrée « echec_definitif » (intention gardée, relance sur une nouvelle
    version ou nouvelle demande explicite) ; une entrée « a_rapatrier » note l'essai."""
    if t.get("action", "garder") != "garder" or not t["cle"].startswith(("film:", "episode:")) or etat not in ("refuse", "echec", "echec_definitif"):
        return
    cible = (t.get("plan") or {}).get("cible") or t.get("cible_vue")
    def fn(reg):
        e = reg.get(t["cle"])
        if not e:
            return
        if e.get("etat") in ("demande", "echec_definitif"):
            if etat == "refuse":
                reg.pop(t["cle"])
            elif etat == "echec_definitif":
                e.update(etat="echec_definitif", cible_echec=cible or e.get("cible_echec"), dernier_essai=int(time.time()), message=msg[:400])
                e.pop("passager", None)
            elif not e.get("dernier_essai") or e.get("dernier_essai", 0) < t.get("debut", 0):     # pas déjà noté par revenir_demande
                e.update(cible_echec=cible or e.get("cible_echec"), echecs=int(e.get("echecs") or 0) + 1, dernier_essai=int(time.time()),
                         message=msg[:300])
                e.pop("passager", None)
            else:
                e["message"] = msg[:300]
                e.pop("passager", None)
        elif e.get("etat") == "a_rapatrier":
            e.update(dernier_essai=int(time.time()), message="nouvelle version : %s" % msg[:280])
            e.pop("passager", None)
            if etat == "echec_definitif":
                e.update(cible_echec=cible, echec_definitif=True)
    maj_registre(fn, "apres_ticket")


def delai_passager(n):
    """Délai avant le n-ième nouvel essai après un refus passager : 15 min, 30 min, 1 h, 2 h, 4 h, 8 h (réglages par défaut)."""
    return min(PASSAGER_DELAI_MAX_S, PASSAGER_DELAI_S * 2 ** (max(1, n) - 1))


def noter_passager(t, n, delai, msg):
    """L'essai passager est noté dans l'entrée du registre (intention gardée) : --surveiller sait relancer même si le ticket est perdu."""
    def fn(reg):
        e = reg.get(t["cle"])
        if e and e.get("etat") in ("demande", "a_rapatrier", "echec_definitif"):
            if e.get("etat") == "echec_definitif":
                e["etat"] = "demande"
            e["passager"] = {"essais": n, "max": PASSAGERS_MAX, "prochain": int(time.time() + delai), "raison": msg[:300]}
            e["message"] = "échec à réessayer (%d/%d) : %s" % (n, PASSAGERS_MAX, msg[:260])
    maj_registre(fn, "passager")


def passagers_registre(cle):
    try:
        return int(((registre().get(cle) or {}).get("passager") or {}).get("essais") or 0)
    except RegistreIllisible:
        return 0


def un_ticket(t, debit_mo, choix_source, forcer_lien=False):
    """Traite un ticket déjà placé dans en-cours/. Range le ticket (termines/ ou attente/) et notifie."""
    injoignable_retour = False
    try:
        if t["cle"].startswith("serie:"):
            m = RX_CLE.match(t["cle"])
            if t.get("action") == "retour":
                msgs = faire_retour(t["cle"])
                etat, msg = "termine", " ; ".join(msgs)
            else:
                ts, msg = ajouter("serie:%s" % m.group(2), int(m.group(3)) if m.group(3) else None, origine=t.get("origine", "8480"))
                etat, msg = ("termine" if ts else "refuse"), "demande éclatée en épisodes : " + msg
        elif t.get("action") == "retour":
            msgs = faire_retour(t["cle"], forcer_lien)
            etat, msg = "termine", " ; ".join(msgs)
        else:
            etat, msg = garder(t, debit_mo, choix_source)
    except RegistreIllisible:
        raise
    except Report as e:
        etat, msg = "attente", str(e)
    except Passager as e:
        etat, msg = "a_reessayer", str(e)
    except Injoignable as e:                         # retour : Radarr/Sonarr injoignable, nouvel essai automatique
        etat, msg, injoignable_retour = "a_reessayer", str(e), True
    except Refus as e:
        etat, msg = "refuse", str(e)
    except Echec as e:
        etat, msg = "echec", str(e)
    except (RESEAU + (subprocess.TimeoutExpired,)) as e:
        etat, msg = "a_reessayer", "service injoignable ou trop lent (%s)" % type(e).__name__
    except Exception as e:
        etat, msg = "echec", "erreur interne %s : %s" % (type(e).__name__, str(e)[:160])
        import traceback
        log(traceback.format_exc()[-1500:])
    if etat == "a_reessayer" and not t["cle"].startswith(("film:", "episode:")):
        etat = "echec"                               # séries éclatées : pas de relance automatique
    if etat == "a_reessayer" and t.get("action") == "retour" and not injoignable_retour:
        etat = "echec"                               # retours : relance automatique seulement si Radarr/Sonarr était injoignable
    if etat == "a_reessayer" and (registre_ou_vide()[0].get(t["cle"]) or {}).get("etat") == "bascule":
        etat = "attente"                             # opération à moitié faite : jamais abandonnée (reprise sans limite)
    log("%s %s : %s : %s" % (t["cle"], t.get("titre", ""), etat, msg))
    if not APPLIQUER:
        print(json.dumps({"cle": t["cle"], "etat": etat, "message": msg}, ensure_ascii=False))
        return etat
    if etat == "a_reessayer":
        n = max(int(t.get("passagers") or 0), passagers_registre(t["cle"])) + 1
        if n > PASSAGERS_MAX:
            etat, msg = "echec_definitif", "échec définitif après %d essais espacés (cause passagère persistante) : %s" % (PASSAGERS_MAX, msg)
            log("%s : %s" % (t["cle"], msg))
        else:
            delai = delai_passager(n)
            msg2 = "%s — nouvel essai %d/%d vers %s" % (msg, n, PASSAGERS_MAX, time.strftime("%H:%M", time.localtime(time.time() + delai)))
            noter_passager(t, n, delai, msg)
            deplacer(t, ATTENTE, etat="a_reessayer", message=msg2, reessayer_apres=int(time.time() + delai), passagers=n, delai_s=int(delai))
            publier_etat()
            return "a_reessayer"
    if etat == "attente":
        deplacer(t, ATTENTE, etat="attente", message=msg, reessayer_apres=int(time.time()) + 1800, reports=int(t.get("reports") or 0) + 1)
    else:
        if etat != "termine" and (t.get("plan") or {}).get("part") and os.path.lexists(t["plan"]["part"]) and \
                (registre_ou_vide()[0].get(t["cle"]) or {}).get("etat") != "bascule":
            try:
                os.unlink(t["plan"]["part"])
            except OSError:
                pass
        apres_ticket(t, etat, msg)
        t.pop("copie", None)
        deplacer(t, TERMINES, etat=etat, message=msg, fin=int(time.time()), pct=100.0 if etat == "termine" else t.get("pct"))
        notifier_fin(t)
    publier_etat()
    return etat


def traiter(debit_mo, choix_source, un_seul=False):
    """Accepte les demandes neuves puis traite la file interne, un ticket à la fois. Ne rend la main (hors arrêt) qu'avec file/ et
    a-traiter/ vides : l'unité .path ne voit jamais un dossier plein après la fin du service."""
    n = 0
    while not ARRET["v"]:
        accepter()
        reprise = tickets(ENCOURS)
        if reprise:
            t = reprise[0]
            if not APPLIQUER:
                log("ticket interrompu à reprendre : %s (%d interruption(s)) — simulation, rien n'est repris" % (t["cle"], t.get("interruptions", 0)))
                un_ticket(t, debit_mo, choix_source)
                n += 1
                break
            t["interruptions"] = int(t.get("interruptions") or t.get("tentatives") or 0) + 1
            if t["interruptions"] > TENTATIVES_MAX:
                part = (t.get("plan") or {}).get("part")
                en_bascule = (registre_ou_vide()[0].get(t["cle"]) or {}).get("etat") == "bascule"
                if part and os.path.lexists(part) and not en_bascule:
                    os.unlink(part)
                deplacer(t, TERMINES, etat="echec", message="abandon après %d interruptions (coupure ou plantage pendant le traitement)%s"
                         % (TENTATIVES_MAX, " ; l'opération notée au registre sera reprise par --surveiller" if en_bascule else ""),
                         fin=int(time.time()))
                apres_ticket(t, "echec", "abandon après %d interruptions" % TENTATIVES_MAX)
                notifier_fin(t)
                continue
            log("reprise du ticket interrompu %s (interruption %d/%d)" % (t["cle"], t["interruptions"], TENTATIVES_MAX))
        else:
            file_ = tickets(A_TRAITER) + ([] if APPLIQUER else [x for x in tickets(FILE)])
            if not file_:
                break
            t = file_[0]
            if APPLIQUER:
                t = deplacer(t, ENCOURS, etat="en_cours", message="Démarrage.", debut=int(time.time()), demarrages=int(t.get("demarrages") or 0) + 1)
        un_ticket(t, debit_mo, choix_source)
        n += 1
        if un_seul or not APPLIQUER:
            break
    return n


def deposer_upgrade(cle, item, raison, passagers=0):
    t = nouveau_ticket(cle, origine="surveiller", raison=raison)
    t["titre"], t["ids"] = item["titre"], ids_de(item)
    t["passagers"] = passagers
    if APPLIQUER:
        deposer(t)
    return t


def fermer_tickets(cle, etat, msg):
    """Tickets « garder » de `cle` restés en attente ou en file interne, rendus inutiles par une reprise faite par --surveiller :
    fermés avec le résultat (-> liste, pour la notification de fin)."""
    fermes = []
    if not APPLIQUER:
        return fermes
    for d in (ATTENTE, A_TRAITER):
        for t in tickets(d):
            if t["cle"] == cle and t.get("action", "garder") == "garder":
                t.pop("copie", None)
                deplacer(t, TERMINES, etat=etat, message=msg, fin=int(time.time()), pct=100.0 if etat == "termine" else t.get("pct"))
                fermes.append(t)
    return fermes


def ticket_en_cours(cle):
    """Un ticket de `cle` est-il dans en-cours/ (traitement en cours, ou interrompu : --traiter le reprend) ?"""
    return any(t["cle"] == cle for t in tickets(ENCOURS))


def verdict_surveille(e, item):
    """identite() avec mémoire : un fichier courant déjà jugé (même id, même chemin, même taille) n'est pas relu (sha256 d'un remux :
    ~8 min) à chaque passage horaire."""
    h = hote(item.get("chemin_arr") or "")
    fc = e.get("fichier_courant") or {}
    if fc.get("verdict") in ("copie", "autre") and fc.get("id") == item.get("fichier_id") and fc.get("chemin") == item.get("chemin_arr") \
            and fc.get("taille") == item.get("taille_arr") and h and os.path.isfile(h) and not os.path.islink(h):
        return fc["verdict"], h
    return identite(e, item)


def maj_entree(cle, evenement=None, **maj):
    def fn(reg):
        if cle in reg:
            reg[cle].update(maj)
            for k, v in list(reg[cle].items()):
                if v is None and k in ("passager", "cible_echec", "echec_definitif", "attente_radarr"):
                    reg[cle].pop(k)
    maj_registre(fn, evenement)


def surveiller_entree(cle, e):
    """Une entrée du registre (sous le verrou de traitement). Modifie le registre par maj_registre."""
    etat = e.get("etat")
    if etat == "retour_kodi":
        k = e.get("kodi_retour") or {}
        if k.get("etape") == "echec_definitif":
            return
        if not APPLIQUER:
            log("%s : fiche Kodi à rebasculer sur le Trident (simulation)" % cle)
            return
        if k.get("etape") != "fait":
            etape_kodi_retour(e)
        if k.get("etape") == "fait":
            retirer_entree(cle, "retour")
            log("%s : fiche Kodi rebasculée sur le Trident, retour terminé" % cle)
        else:
            maj_entree(cle, "retour_kodi", kodi_retour=k, message="retour au streaming fait ; fiche Kodi à rebasculer sur le Trident (%s)"
                       % (k.get("message") or k.get("etape")))
        return
    if etat in ("orphelin", "a_examiner"):
        return
    if etat in ("bascule", "retour_en_cours"):
        if ticket_en_cours(cle) or (etat == "retour_en_cours" and en_attente_pour(cle, "retour")):
            return                               # --traiter (ou le ticket de retour) s'en charge
        if not APPLIQUER:
            log("%s : opération interrompue (%s, étape %s) à reprendre (simulation)" % (cle, etat, e.get("etape")))
            return
        try:
            if etat == "bascule":
                r = reprendre(e)
                log("%s : %s : %s" % (cle, r[0], r[1]))
                fermes = fermer_tickets(cle, r[0], r[1])
                for t in fermes:
                    notifier_fin(t)
                if not fermes:
                    notifier("Garder sur le disque : reprise", "%s : %s" % (e["titre"], r[1][:400]), 3, "floppy_disk")
            else:
                m = retour_entree(e)
                finir_retour(cle, e)
                log("%s : retour interrompu terminé : %s" % (cle, m))
        except Report as x:
            log("%s : reprise reportée (%s)" % (cle, str(x)[:300]))
        except RESEAU as x:
            log("%s : reprise reportée : Radarr/Sonarr injoignable (%s), l'opération reste notée" % (cle, type(x).__name__))
        except (Refus, Echec) as x:
            log("%s : reprise : %s" % (cle, x))
            if etat == "bascule":
                for t in fermer_tickets(cle, "echec", str(x)):
                    notifier_fin(t)
        return
    try:
        item = resoudre(cle)
    except TitreAbsent:
        if etat in ("demande", "echec_definitif"):
            retirer_entree(cle, "demande_titre_absent")
            log("%s : titre retiré de Radarr/Sonarr : demande abandonnée" % cle)
            notifier("Garder sur le disque : demande abandonnée", "%s : titre retiré de %s" % (e.get("titre") or cle,
                     "Radarr" if e.get("type") == "film" else "Sonarr"), 3, "warning")
            return
        maj_entree(cle, "orphelin", etat="orphelin", message="titre retiré de %s" % ("Radarr" if e["type"] == "film" else "Sonarr"))
        log("%s %s : titre retiré de Radarr/Sonarr (orphelin)" % (cle, e.get("titre")))
        return
    except Exception as x:
        log("%s : lecture impossible (%s)" % (cle, type(x).__name__))
        return
    h = hote(item.get("chemin_arr") or "")
    lien = bool(h) and est_lien_debrid(h)
    cible_cour = os.readlink(h) if lien else None
    if etat in ("demande", "echec_definitif"):
        if en_attente_pour(cle, "garder") or not h or not os.path.lexists(h):
            return
        if not lien:
            if os.path.isfile(h) and not os.path.islink(h):
                retirer_entree(cle, "demande_sans_objet")
                log("%s : le titre est déjà un vrai fichier : demande sans objet, retirée" % cle)
            return
        ce, p, n = e.get("cible_echec"), e.get("passager") or {}, 0
        if etat == "echec_definitif":
            if not ce or cible_cour == ce:
                return                           # même version : seule une nouvelle demande explicite relance (bouton « Réessayer »)
            raison = "nouvelle version après un échec définitif"
        elif p:
            if time.time() < p.get("prochain", 0):
                return                           # délai croissant pas encore écoulé
            n = int(p.get("essais") or 0)
            raison = "nouvel essai après une cause passagère (%d/%d : %s)" % (n, PASSAGERS_MAX, (p.get("raison") or "")[:120])
        elif ce:
            if cible_cour == ce:
                return                           # même version que l'échec : pas de relance automatique (bouton « Réessayer »)
            raison = "nouvelle version après l'échec de la précédente"
        else:                                    # ticket perdu ou échec sans cible connue : relance bornée (20 h, ECHECS_MAX fois)
            if int(e.get("echecs") or 0) >= ECHECS_MAX or (e.get("dernier_essai") and time.time() - e["dernier_essai"] < 20 * 3600):
                return
            raison = "relance de la demande"
        log("%s « %s » : demande gardée, %s : remise en file" % (cle, item["titre"], raison))
        deposer_upgrade(cle, item, "demande « garder » : %s" % raison, passagers=n)
        nouvelle = bool(ce) and cible_cour != ce
        maj_entree(cle, "relance", etat="demande", dernier_essai=int(time.time()), message="remise en file (%s)" % raison,
                   **({"passager": None, "cible_echec": None} if nouvelle else {}))
        return
    if lien:
        if en_attente_pour(cle, "garder"):
            return
        p = e.get("passager") or {}
        if etat == "a_rapatrier":
            if e.get("echec_definitif") and cible_cour == e.get("cible_echec"):
                return                           # cette nouvelle version a déjà échoué définitivement : bouton « Réessayer »
            if p and time.time() < p.get("prochain", 0):
                return
            if not p and time.time() - e.get("dernier_essai", 0) < 20 * 3600:
                return
        log("%s « %s » : nouvelle version en lien AllDebrid (%s) : remise en file" % (cle, item["titre"], cible_cour[-70:]))
        deposer_upgrade(cle, item, "nouvelle version (mise à niveau Radarr/Sonarr) redevenue un lien AllDebrid",
                        passagers=int(p.get("essais") or 0) if etat == "a_rapatrier" else 0)
        autre = cible_cour != e.get("cible_echec")
        maj_entree(cle, "a_rapatrier", etat="a_rapatrier", dernier_essai=int(time.time()), message="nouvelle version à rapatrier",
                   **({"passager": None, "cible_echec": None, "echec_definitif": None} if (autre or etat != "a_rapatrier") else {}))
        return
    if etat not in ("sur_le_disque", "a_rapatrier") + ETATS_LOCALE:
        return
    verdict, h = verdict_surveille(e, item)
    if verdict == "absent":
        return
    fc = {"id": item.get("fichier_id"), "chemin": item.get("chemin_arr"), "taille": item.get("taille_arr"), "verdict": verdict}
    if verdict == "autre":
        if etat == "nouvelle_locale" and (e.get("fichier_courant") or {}) == fc:
            return
        msg = message_locale(e, item)
        maj_entree(cle, "nouvelle_locale", etat="nouvelle_locale", message=msg[:600], fichier_courant=fc, passager=None, echec_definitif=None)
        log("%s : %s" % (cle, msg))
        if etat not in ETATS_LOCALE:
            notifier("Garder sur le disque : nouvelle version déjà sur le disque", "%s : %s" % (e.get("titre") or cle, msg[:500]), 2, "floppy_disk")
        return
    # verdict « copie » : même contenu (id ou sha256) ; un renommage met seulement le chemin à jour
    maj = {}
    if h != e.get("chemin"):
        log("%s : la copie rapatriée a été renommée par %s : %s -> %s (même contenu) ; chemin mis à jour au registre" % (
            cle, "Radarr" if e["type"] == "film" else "Sonarr", os.path.basename(e.get("chemin") or ""), os.path.basename(h)))
        maj.update(chemin=h, chemin_arr=item.get("chemin_arr"))
        k = e.get("kodi") or {}
        if e.get("cas") == "trident-film" and k and k.get("etape") != "fait" and k.get("nouveau") != h:
            maj["kodi"] = dict(k, nouveau=h)
        elif e.get("cas") == "trident-film" and k.get("etape") == "fait" and k.get("nouveau") and k["nouveau"] != h:
            # renommage APRÈS la bascule de la fiche Kodi : la fiche pointe l'ancien nom (fichier disparu). Elle est rebasculée sur le
            # nouveau nom (scan ciblé, état vu reporté, ancienne fiche retirée), sous les mêmes gardes ; le registre suit (kodi.nouveau)
            maj["kodi"] = {"etape": "a_faire", "ancien": k["nouveau"], "nouveau": h, "essais": 0, "renommage": time.strftime("%F %T"),
                           "message": "copie renommée par Radarr : fiche Kodi à rebasculer sur le nouveau nom"}
    if item.get("fichier_id") and item["fichier_id"] != e.get("fichier_id"):
        maj["fichier_id"] = item["fichier_id"]
    if etat != "sur_le_disque":
        maj.update(etat="sur_le_disque", message="la copie rapatriée est de nouveau le fichier courant")
    if (e.get("fichier_courant") or {}) != fc:
        maj["fichier_courant"] = fc
    if maj:
        maj_entree(cle, "renomme" if "chemin" in maj else "copie", **maj)
        e.update(maj)
    if e.get("etat") != "sur_le_disque":
        return
    if kodi_en_attente(e):
        if APPLIQUER:
            etape_kodi_trident(e)
        else:
            log("%s : fiche Kodi à basculer (simulation)" % cle)
    elif e.get("cas") == "trident-film" and (e.get("kodi") or {}).get("etape") == "fait" and os.path.islink(e.get("lien_origine") or ""):
        if APPLIQUER:
            ancien_lien_corbeille(e)                 # coupure entre la fiche Kodi et la mise en corbeille de l'ancien lien
        else:
            log("%s : ancien lien du Trident à mettre en corbeille (simulation)" % cle)
    if integrite_a_refaire(e):
        r = forcer_integrite(e.get("fichier_id"), e["type"], e)
        if APPLIQUER:
            maj_entree(cle, None, integrite=r, integrite_t=e.get("integrite_t"))


def surveiller():
    """Minuterie horaire : (0) demandes neuves acceptées ; (1) opérations interrompues reprises (journal d'intention) ; (2) titre gardé
    redevenu un lien AllDebrid (nouvelle version) -> ticket ; demande en échec -> relance sur une nouvelle version ; (3) étapes reportées
    (fiche Kodi, intégrité) ; (4) tickets en attente arrivés à échéance -> file interne + réveil de l'unité. Rien d'autre d'automatique."""
    accepter()
    reg = registre()
    for cle, e in sorted(reg.items()):
        try:
            surveiller_entree(cle, e)
        except RegistreIllisible:
            raise
        except Exception as x:
            log("%s : surveillance impossible (%s : %s)" % (cle, type(x).__name__, str(x)[:120]))
    dus = 0
    for t in tickets(ATTENTE):
        if time.time() >= t.get("reessayer_apres", 0):
            log("%s : nouvel essai (%s)" % (t["cle"], t.get("message", "")[:80]))
            if APPLIQUER:
                deplacer(t, A_TRAITER, etat="en_file", message="Nouvel essai.")
                dus += 1
    if APPLIQUER and tickets(A_TRAITER) and not [f for f in os.listdir(FILE) if not f.startswith(".")]:
        reveiller()                              # file interne non vide et rien dans file/ : l'unité .path est réveillée
    publier_etat()


# ---------------------------------------------------------------------------------------------------------------- état
def etat_json():
    def net(t):
        return {k: t.get(k) for k in ("id", "cle", "ids", "titre", "action", "origine", "groupe", "etat", "message", "pct", "octets", "total", "cree",
                                      "maj", "fin", "reessayer_apres", "source", "reports", "interruptions", "passagers")}
    reg, illisible = registre_ou_vide()
    actifs = {"file": tickets(FILE), "a_traiter": tickets(A_TRAITER), "en_cours": tickets(ENCOURS), "attente": tickets(ATTENTE)}
    return {"maj": int(time.time()), "registre_illisible": illisible, "titres": titres_visibles(reg, actifs),
            "file": [net(t) for t in tickets(FILE) + tickets(A_TRAITER)], "en_cours": [net(t) for t in tickets(ENCOURS)],
            "attente": [net(t) for t in tickets(ATTENTE)],
            "termines": [net(t) for t in sorted(tickets(TERMINES), key=lambda x: x.get("fin", 0), reverse=True)[:50]],
            "registre": [{"cle": c, "titre": e.get("titre"), "type": e.get("type"), "ids": e.get("ids") or {}, "etat": e.get("etat"),
                          "taille": e.get("taille"), "date": e.get("date") or e.get("date_demande"), "chemin": e.get("chemin"), "cas": e.get("cas"),
                          "kodi": (e.get("kodi") or {}).get("etape"), "etape": e.get("etape"), "message": e.get("message"),
                          "peut_revenir": e.get("etat") == "sur_le_disque", "passager": e.get("passager"),
                          "kodi_retour": (e.get("kodi_retour") or {}).get("etape"), "attente_radarr": e.get("attente_radarr")}
                         for c, e in sorted(reg.items(), key=lambda x: x[1].get("titre") or x[0])],
            "place": [{"branche": b, "libre": libre(b), "seuil": seuil_branche()} for b in branches()]}


LIBELLES = {"demande": "Demandé", "en_file": "En file", "en_cours": "En cours", "sur_le_disque": "Sur le disque",
            "nouvelle_version_en_cours": "Nouvelle version en cours", "nouvelle_version_locale": "Nouvelle version déjà locale",
            "echec_a_reessayer": "Échec, nouvel essai prévu", "echec_definitif": "Échec définitif", "retour_en_cours": "Retour au streaming en cours"}


def titres_visibles(reg, actifs):
    """Vue « un titre = un état » pour la page 8480 et le menu Kodi (spécification d'interface, § états visibles) :
    demande, en_file, en_cours (pct), sur_le_disque, nouvelle_version_en_cours, nouvelle_version_locale, echec_a_reessayer,
    echec_definitif (+ retour_en_cours, rare). Le registre fait foi ; un ticket actif précise (file, %, prochain essai)."""
    tk = {}
    for ou in ("file", "a_traiter", "attente", "en_cours"):          # en_cours en dernier : il l'emporte
        for t in actifs[ou]:
            if t.get("action", "garder") == "garder" and t["cle"].startswith(("film:", "episode:")):
                tk[t["cle"]] = (ou, t)
    out = []
    for cle in sorted(set(reg) | set(tk)):
        e = reg.get(cle) or {}
        ou, t = tk.get(cle, (None, {}))
        etat = e.get("etat")
        v = {"cle": cle, "titre": e.get("titre") or t.get("titre") or cle, "type": e.get("type") or ("film" if cle.startswith("film:") else "episode"),
             "ids": e.get("ids") or t.get("ids") or {}, "pct": None, "prochain_essai": None, "message": e.get("message") or t.get("message"),
             "etat_registre": etat, "peut_revenir": etat == "sur_le_disque"}
        nv = etat == "a_rapatrier"
        if etat == "sur_le_disque":
            vis = "sur_le_disque"
        elif etat in ETATS_LOCALE:
            vis = "nouvelle_version_locale"
        elif etat == "bascule":
            vis, v["pct"] = ("nouvelle_version_en_cours" if (e.get("precedent") or {}).get("etat") == "a_rapatrier" else "en_cours"), 100.0
        elif etat in ("retour_en_cours", "retour_kodi"):
            vis = "retour_en_cours"
        elif etat == "echec_definitif" or (nv and e.get("echec_definitif") and not t) or etat == "a_examiner":
            vis = "echec_definitif"
        elif etat == "orphelin":
            vis = "sur_le_disque"
        elif ou == "en_cours":
            vis, v["pct"] = ("nouvelle_version_en_cours" if nv else "en_cours"), t.get("pct")
            v["message"] = t.get("message") or v["message"]
        elif ou == "attente" and t.get("etat") == "a_reessayer":
            vis, v["prochain_essai"] = "echec_a_reessayer", t.get("reessayer_apres")
            v["message"] = t.get("message") or v["message"]
        elif (e.get("passager") or {}) and not t:
            vis, v["prochain_essai"] = "echec_a_reessayer", e["passager"].get("prochain")
        elif nv:
            vis = "nouvelle_version_en_cours"
        elif ou in ("a_traiter", "attente"):
            vis = "en_file"
            v["message"] = t.get("message") or v["message"]
        else:
            vis = "demande"                      # déposée (file/), ou intention sans ticket actif
        v["etat"], v["libelle"] = vis, LIBELLES[vis]
        out.append(v)
    return sorted(out, key=lambda x: x["titre"])


def publier_etat():
    if not APPLIQUER:
        return
    d = etat_json()
    ecrire_json(ETAT_PUB, d)
    if os.path.isdir(APP_DIR):
        ecrire_json(APP_DIR + "/etat.json", d, media=True)


def nettoyer_tickets():
    """Historique : 300 derniers tickets terminés, 100 derniers rejets."""
    t = sorted(glob.glob(TERMINES + "/*.json"))
    for f in t[:-300]:
        os.unlink(f)
    r = sorted(glob.glob(REJETS + "/*"))
    for f in r[:-100]:
        try:
            os.unlink(f)
        except OSError:
            pass


# ---------------------------------------------------------------------------------------------------------------- reconstruction du registre
FIN_DE_VIE = ("retire", "retour", "demande_annulee", "demande_sans_objet", "demande_titre_absent")


def reconstruire_registre(forcer=False):
    """Refait registre.json depuis registre-historique.jsonl (dernier instantané de chaque titre) puis le confronte à l'état réel
    (liens et fichiers du pool, Radarr/Sonarr en lecture seule). L'ancien fichier est gardé (registre.json.illisible-<date>). -> code."""
    try:
        registre()
        lisible = True
    except RegistreIllisible:
        lisible = False
    if lisible and not forcer:
        print("registre lisible : rien à reconstruire (--forcer pour le refaire quand même depuis l'historique)")
        if APPLIQUER:
            return 0
    dern, mauvaises, lues = {}, 0, 0
    try:
        with open(HISTO, encoding="utf-8") as f:
            for l in f:
                lues += 1
                try:
                    ev = json.loads(l)
                except ValueError:
                    mauvaises += 1
                    continue
                if isinstance(ev, dict) and isinstance(ev.get("cle"), str) and RX_CLE.match(ev["cle"]):
                    dern[ev["cle"]] = ev
    except FileNotFoundError:
        pass
    reg, rapport = {}, []
    for cle, ev in sorted(dern.items()):
        evn = ev.get("evenement")
        e = {k: v for k, v in ev.items() if k not in ("evenement", "date_evenement")}
        if evn in FIN_DE_VIE or not e.get("etat"):
            rapport.append("%-16s non repris (dernier événement : %s)" % (cle, evn))
            continue
        etat = e["etat"]
        if etat in ("demande", "echec_definitif", "bascule", "retour_en_cours", "a_examiner", "retour_kodi", "orphelin"):
            reg[cle] = e
            rapport.append("%-16s repris tel quel : %s%s" % (cle, etat, " (reprise par le prochain passage)" if etat in ("bascule", "retour_en_cours") else ""))
            continue
        try:
            item = resoudre(cle)
        except TitreAbsent:
            e.update(etat="orphelin", message="titre retiré de Radarr/Sonarr")
            reg[cle] = e
            rapport.append("%-16s orphelin (absent de Radarr/Sonarr)" % cle)
            continue
        except Exception as x:
            reg[cle] = e
            rapport.append("%-16s repris SANS contrôle (Radarr/Sonarr injoignable : %s)" % (cle, type(x).__name__))
            continue
        verdict, h = identite(e, item)
        if verdict == "copie":
            if h != e.get("chemin"):
                e.update(chemin=h, chemin_arr=item.get("chemin_arr"))      # renommée par Radarr/Sonarr : même contenu
            if item.get("fichier_id"):
                e["fichier_id"] = item["fichier_id"]
            e["etat"] = "sur_le_disque"
            reg[cle] = e
            rapport.append("%-16s %s : copie en place (%s, %s)" % (cle, e["etat"], h, go(e.get("taille") or 0)))
        elif verdict == "lien":
            if os.readlink(h) == e.get("cible_origine"):
                rapport.append("%-16s non repris : le lien AllDebrid d'origine est en place (titre revenu au streaming)" % cle)
                continue
            e.update(etat="a_rapatrier", message="nouvelle version à rapatrier (reconstruction)")
            reg[cle] = e
            rapport.append("%-16s a_rapatrier : nouvelle version en lien AllDebrid" % cle)
        elif verdict == "autre":
            e.update(etat="nouvelle_locale", message=message_locale(e, item)[:600])
            reg[cle] = e
            rapport.append("%-16s nouvelle_locale : nouvelle version déjà en vrai fichier" % cle)
        else:
            e["message"] = "fichier introuvable lors de la reconstruction"
            reg[cle] = e
            rapport.append("%-16s gardé, fichier introuvable : à examiner" % cle)
    for d in (FILE, A_TRAITER, ENCOURS, ATTENTE):
        for t in tickets(d):
            if t.get("action", "garder") == "garder" and t["cle"].startswith(("film:", "episode:")) and t["cle"] not in reg:
                reg[t["cle"]] = {"cle": t["cle"], "type": "film" if t["cle"].startswith("film:") else "episode", "titre": t.get("titre") or t["cle"],
                                 "ids": t.get("ids") or {}, "etat": "demande", "date_demande": time.strftime("%F %T"), "echecs": 0,
                                 "message": "demande reprise d'un ticket actif (reconstruction)"}
                rapport.append("%-16s demande (ticket actif dans %s)" % (t["cle"], os.path.basename(d)))
    print("reconstruction du registre : %d ligne(s) d'historique lues (%d illisible(s)), %d titre(s) connus, %d entrée(s) reconstruites :" % (
        lues, mauvaises, len(dern), len(reg)))
    for l in rapport:
        print("  " + l)
    if not APPLIQUER:
        print("SIMULATION : rien n'est écrit (ajouter --appliquer)")
        return 0
    with Verrou(VERROU_REG):
        if os.path.exists(REGISTRE):
            garde = REGISTRE + (".illisible-" if not lisible else ".avant-reconstruction-") + time.strftime("%Y%m%d-%H%M%S")
            shutil.copy2(REGISTRE, garde)
            print("ancien registre gardé : %s" % garde)
        ecrire_json(REGISTRE, reg)
        fsync_dossier(os.path.dirname(REGISTRE))
        for c, e in sorted(reg.items()):
            historiser(e, "reconstruit")
    log("registre reconstruit : %d entrée(s)" % len(reg))
    return 0


def alerte_registre(e):
    log("ALERTE : %s ; aucune écriture tant qu'il n'est pas réparé (rapatrier.py --reconstruire-registre)" % e)
    notifier("Garder sur le disque : registre illisible", "%s. Aucune écriture tant qu'il n'est pas réparé : "
             "python3 -I /srv/media-stack/scripts/rapatrier.py --reconstruire-registre (simulation) puis --appliquer." % e, 5, "rotating_light")
    print("ERREUR : %s" % e)
    return 3


# ---------------------------------------------------------------------------------------------------------------- main
COMMANDES = ("--ajouter", "--traiter", "--retour", "--surveiller", "--etat", "--reconstruire-registre")


def main(a):
    global APPLIQUER
    if not a or a[0] not in COMMANDES:
        print(__doc__)
        return 2
    APPLIQUER = "--appliquer" in a
    signal.signal(signal.SIGTERM, lambda *_: ARRET.__setitem__("v", True))
    if a[0] == "--etat":
        print(json.dumps(etat_json(), ensure_ascii=False, indent=1))
        return 0
    if APPLIQUER:
        for d in (DONNEES, A_TRAITER, ENCOURS, ATTENTE, TERMINES):
            os.makedirs(d, mode=0o755, exist_ok=True)
        for d in (REJETS, DIFFEREES):
            os.makedirs(d, mode=0o750, exist_ok=True)
        if not os.path.isdir(FILE):
            os.makedirs(FILE, mode=0o770)
            os.chown(FILE, MEDIA_UID, MEDIA_GID)
    def val(opt, defaut):
        return a[a.index(opt) + 1] if opt in a and a.index(opt) + 1 < len(a) else defaut
    debit = float(val("--debit", DEBIT_MO))
    choix = val("--source", None)
    if choix not in (None, "webdav", "montage"):
        print("--source : webdav ou montage")
        return 2
    try:
        if a[0] == "--ajouter":
            if len(a) < 2:
                print("--ajouter film:<id> | episode:<id> | serie:<id> [saison]")
                return 2
            saison = int(a[2]) if len(a) > 2 and a[2].isdigit() else None
            try:
                ts, msg = ajouter(a[1], saison)
            except Refus as e:
                print("refusé : %s" % e)
                return 1
            print(msg)
            publier_etat()
            return 0
        if a[0] == "--traiter":
            accepter()                           # file/ vidé AVANT toute attente de verrou : l'unité .path ne boucle jamais
        verrou = open(VERROU if APPLIQUER else os.devnull, "w")
        try:
            if APPLIQUER:
                fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
                VERROU_TENU["v"] = True
        except BlockingIOError:
            if a[0] in ("--traiter", "--reconstruire-registre") and ("--attendre" in a or a[0] == "--reconstruire-registre"):
                log("un autre traitement de rapatriement tient le verrou : attente")
                fcntl.flock(verrou, fcntl.LOCK_EX)
                VERROU_TENU["v"] = True
            elif a[0] == "--retour" and len(a) > 1 and RX_CLE.match(a[1]):
                t = nouveau_ticket(a[1], action="retour")
                deposer(t)
                print("un rapatriement est en cours : retour mis en file (%s)" % nom_ticket(t))
                return 0
            else:
                print("un autre traitement de rapatriement est en cours : les demandes neuves sont acceptées (file interne) et seront traitées "
                      "par lui ou au prochain passage ; rien d'autre fait")
                return 0
        if a[0] == "--reconstruire-registre":
            return reconstruire_registre("--forcer" in a)
        registre()                                   # registre illisible : on s'arrête ici (file/ déjà vidé), alerte, code 3
        if a[0] == "--traiter":
            n = traiter(debit, choix, "--un" in a)
            if APPLIQUER:
                nettoyer_tickets()
                publier_etat()
            print("%d ticket(s) traité(s)" % n)
        elif a[0] == "--surveiller":
            surveiller()
        elif a[0] == "--retour":
            if len(a) < 2 or a[1].startswith("--"):
                print("--retour <film:ID | episode:ID | serie:ID[:saison] | mot du titre>")
                return 2
            try:
                for m in faire_retour(a[1], "--forcer-lien" in a):
                    print(m)
            except (Refus, Echec) as e:
                print("refusé : %s" % e)
                return 1
            publier_etat()
        return 0
    except RegistreIllisible as e:
        return alerte_registre(e)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
