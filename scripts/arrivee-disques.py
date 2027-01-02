#!/usr/bin/env python3
"""arrivee-disques.py (chantier arrivee-disques-20261225) : range dans la médiathèque les vidéos que jmorin a tirées de SES PROPRES disques et
déposées dans le dossier d'arrivée (/srv/media/library/arrivee-disques). Fichiers mkv, m4v, mp4, seuls ou en dossiers de saison.

Ce que fait un passage, fichier par fichier :
  1. attend que la copie soit finie (rien d'écrit depuis STABLE_S secondes), ignore les fichiers partiels, cachés ou inconnus ;
  2. contrôle le contenu : longueur du conteneur, zones vides, ffprobe (image, son, langues, sous-titres), fin réellement présente ;
  3. reconnaît le film (titre exact + année, ou {tmdb-N}) ou l'épisode (série de Sonarr + saison + épisode) ; au moindre doute, le fichier RESTE
     en place avec une phrase ; jamais de devinette ;
  4. titre déjà présent : rien n'est remplacé. Édition IMAX ou longue absente de la médiathèque : rangée à côté (« <dossier> - Version IMAX »,
     convention de qualite/garder-les-deux.py) ; sinon le fichier attend un choix, avec de quoi comparer les deux copies. Le choix vient de la page
     (« Mes disques », config/demandes/data/arrivee/decisions.json, lecture seule ici) ou de --garder-les-deux : « garder les deux » range la copie à
     côté (« <film ou série> - Version disque »), « laisser de côté » ne touche à rien ; une série gardée à côté reçoit un tvshow.nfo complet
     « <Série> (Version disque) » avec un uniqueid « station » et sans identifiant TMDb/TVDB, et un NFO par épisode : la télé en fait une série à
     part (modèle « Naruto VF », version-disque-20261226) au lieu de fusionner ses épisodes avec la série d'origine ;
  5. contrôle la place, copie (sans réencodage), relit et compare les empreintes, met en place sans jamais écraser, puis retire l'original ;
  6. demande à la télé d'analyser ce seul dossier (file de kodi-biblio-file.py) ;
  7. tient à jour la liste des secondes copies que la page peut proposer (versions-rattacher.py : aucun fichier déplacé).

Ce que le script ne fait PAS : lire, extraire ou déchiffrer un disque ; chercher ou télécharger un fichier ; ordonner une recherche. Radarr et Sonarr
sont lus (GET). Seule exception, coupée par défaut : ARRIVEE_RESCAN=1 leur fait relire LE dossier du titre (RescanMovie / RescanSeries, qui ne
cherchent rien). Un film absent de Radarr est identifié par sa fiche (GET movie/lookup, base de fiches, pas d'indexeur) ; ARRIVEE_FICHES=0 le coupe.

usage : arrivee-disques.py --simuler                                   lecture seule : dit ce qui serait fait
        arrivee-disques.py --appliquer                                 un passage (unité media-arrivee-disques)
        arrivee-disques.py --garder-les-deux ID [--version IMAX|VF|longue|disque] --simuler|--appliquer
                                                                       range à côté un film ou un épisode en attente (ID : celui de arrivee.json)
        arrivee-disques.py --reprendre ID --simuler|--appliquer        traite de nouveau un fichier revenu par --retour
        arrivee-disques.py --retour ID|dernier|tout [--simuler]        remet le fichier à sa place exacte dans le dossier d'arrivée
        arrivee-disques.py --etat
Registre et journaux : config/arrivee/ ; état pour la page : config/demandes/data/fonctions/arrivee.json. Une interruption se reprend au passage
suivant. Essais : python3 -I scripts/tests/arrivee-disques-test.py"""
import fcntl, glob, hashlib, importlib.util, json, os, re, signal, stat, subprocess, sys, tempfile, time, unicodedata, urllib.error, urllib.parse, urllib.request
from xml.sax.saxutils import escape as xml_escape
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc
import disques as registre_disques                      # dcp-20270102 : DCP reconnu par ses noms (est_dcp_noms)
import seuils_espace
import verrous

E = os.environ.get
PILE = E("ARRIVEE_PILE", "/srv/media-stack")
POOL = E("ARRIVEE_POOL", "/srv/media/library").rstrip("/")
TRIDENT_FILMS = E("ARRIVEE_TRIDENT_FILMS", "/srv/media/trident/Films").rstrip("/")
TRIDENT_SERIES = E("ARRIVEE_TRIDENT_SERIES", "/srv/media/trident/Séries").rstrip("/")
ARRIVEE = E("ARRIVEE_DOSSIER", POOL + "/arrivee-disques").rstrip("/")
DONNEES = E("ARRIVEE_DONNEES", PILE + "/config/arrivee")
DATA = E("ARRIVEE_DATA", PILE + "/config/demandes/data")
RADARR = E("ARRIVEE_RADARR", "http://127.0.0.1:7878/api/v3")
SONARR = E("ARRIVEE_SONARR", "http://127.0.0.1:8989/api/v3")
MONTAGES = E("ARRIVEE_MONTAGES", "1") == "1"            # 0 : banc d'essai (dossiers ordinaires à la place des disques)
FICHES = E("ARRIVEE_FICHES", "1") == "1"
RESCAN = E("ARRIVEE_RESCAN", "0") == "1"
STABLE_S = float(E("ARRIVEE_STABLE_S", "300"))
DEBIT = float(E("ARRIVEE_DEBIT_MO", "80")) * 1e6
COUPURE = E("ARRIVEE_COUPURE", "")                      # banc : SIGKILL au point nommé
UID, GID = int(E("ARRIVEE_UID", "985")), int(E("ARRIVEE_GID", "966"))      # compte media (PUID / PGID de la pile)
REGISTRE, JOURNAL, HISTO = DONNEES + "/registre.json", DONNEES + "/journal.log", DONNEES + "/operations.jsonl"
IDENTIFICATION = DONNEES + "/identification.json"        # disques-numerises-20261228 : écrit par arrivee_identifier.py, lu ici
PAGE, FILE_KODI = DATA + "/fonctions/arrivee.json", DATA + "/biblio-file.jsonl"
DECISIONS = DATA + "/arrivee/decisions.json"             # écrit par la page (mes_disques.py), jamais ici
FILMS_POOL = POOL + "/movies"
ARR_HOTE = (("/data/library", POOL), ("/data/trident/films", TRIDENT_FILMS), ("/data/trident/series", TRIDENT_SERIES))
VIDEO = re.compile(r"\.(mkv|m4v|mp4)$", re.I)
TOUTE_VIDEO = re.compile(r"\.(mkv|mp4|m4v|avi|m2ts|ts|mov|wmv|mpg|mpeg|webm|iso)$", re.I)
BRUT = re.compile(r"\.(iso|img|vob|ifo|bup|m2ts|mts|mpls|clpi)$", re.I)
SOUS_TITRES = re.compile(r"\.(srt|ass|ssa|sub|idx|sup)$", re.I)
PARTIEL = re.compile(r"(\.(part|partial|filepart|tmp|temp|crdownload|download|!ut|!qb|aria2|swp|copying)|~)$|^~|^(thumbs\.db|desktop\.ini)$", re.I)
EXTRAS = re.compile(r"(^|[-. _])(trailer|sample|bande[-. ]annonce|featurette|behindthescenes|deleted)([-. _]|$)", re.I)
VERSIONS = ("IMAX", "VF", "longue", "disque")
PROFONDEUR, FICHIERS_MAX, BLOC = 5, 5000, 8 * 1024 * 1024
APPLIQUER = False


class Doute(Exception):
    """Fichier laissé en place : phrase pour jmorin."""


class Choix(Doute):
    """Titre déjà là : le fichier attend une décision (choix : ce que la page peut proposer)."""
    def __init__(self, phrase, choix):
        super().__init__(phrase)
        self.choix = choix


class Refus(Exception):
    """Fichier inutilisable (illisible, tronqué, piégé)."""


class Attente(Exception):
    """Empêchement passager : nouvel essai au prochain passage."""


# ------------------------------------------------------------------------------------------------------------------------------- outils
def log(m):
    lc.journal(("" if APPLIQUER else "[simulation] ") + m, JOURNAL if APPLIQUER else None)


def coupure(point):
    if COUPURE == point:
        os.kill(os.getpid(), signal.SIGKILL)


def go(n):
    return ("%.1f Go" % (n / 1e9) if n >= 1e8 else "%.1f Mo" % (n / 1e6)).replace(".", ",")


def ecrire_json(p, d, media=False):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".arrivee.", dir=os.path.dirname(p))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644 if media else 0o600)
        if media:
            os.chown(tmp, UID, GID)
        os.replace(tmp, p)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def lire_registre():
    """Registre absent = vide ; illisible = arrêt (il porte le retour arrière et les opérations interrompues)."""
    try:
        with open(REGISTRE, encoding="utf-8") as f:
            r = json.load(f)
    except FileNotFoundError:
        r = {}
    for k in ("ops", "mesures", "revenus"):
        r.setdefault(k, {})
    return r


def sauver(reg):
    if APPLIQUER:
        ecrire_json(REGISTRE, reg)


def tracer(op, evenement):
    os.makedirs(DONNEES, mode=0o700, exist_ok=True)
    with open(HISTO, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": lc.horodatage(), "ev": evenement, "op": op}, ensure_ascii=False) + "\n")


def lire_decisions():
    """Choix faits dans la page : {identifiant: (garder | laisser, taille)}. Absent, trop gros ou abîmé : aucun choix (tout attend)."""
    try:
        if os.path.islink(DECISIONS) or os.path.getsize(DECISIONS) > 1_000_000:
            return {}
        with open(DECISIONS, encoding="utf-8") as f:
            d = json.load(f)
        d = d.get("fichiers") if isinstance(d, dict) else None
        return {k: (x["choix"], x["taille"]) for k, x in (d if isinstance(d, dict) else {}).items()
                if re.fullmatch(r"[0-9a-f]{10}", k) and isinstance(x, dict) and x.get("choix") in ("garder", "laisser") and type(x.get("taille")) is int}
    except (OSError, ValueError):
        return {}


def decision(rel, st):
    """Relue à chaque fois : un choix annulé avant son tour n'est pas appliqué. La taille lie le choix à CE fichier (un autre du même nom attend)."""
    choix, taille = lire_decisions().get(identifiant(rel), (None, None))
    return choix if taille == st.st_size else None


def dans(p, racine):
    return p == racine or p.startswith(racine + "/")


def hote(c):
    for a, h in ARR_HOTE:
        if dans(c or "", a):
            return h + c[len(a):]
    return None


def chemin_reel(arr):
    """Chemin sur la station d'un chemin Radarr/Sonarr, liens de dossiers suivis (séries du Trident déplacées sur le pool : cible écrite avec
    le chemin des conteneurs). Refuse « .. » et tout ce qui sort de la médiathèque."""
    p = hote((arr or "").rstrip("/"))
    if not p or ".." in arr.split("/"):
        raise Doute("Le dossier de ce titre est hors de la médiathèque : je n'y touche pas.")
    for _ in range(5):
        racine = next(h for _, h in ARR_HOTE if dans(p, h))
        cur, suite = racine, [x for x in p[len(racine):].split("/") if x]
        for i, x in enumerate(suite):
            cur += "/" + x
            if os.path.islink(cur):
                c = os.readlink(cur)
                c = hote(c) or os.path.normpath(os.path.join(os.path.dirname(cur), c))
                p = "/".join([c] + suite[i + 1:])
                break
        else:
            if os.path.realpath(p) != os.path.realpath(racine) + p[len(racine):]:
                break
            return p
        if not any(dans(p, h) for _, h in ARR_HOTE):
            break
    raise Doute("Le dossier de ce titre est hors de la médiathèque : je n'y touche pas.")


def get(base, cle, chemin):
    r = urllib.request.Request(base + chemin, headers={"X-Api-Key": lc.env(cle) or ""})
    try:
        with urllib.request.urlopen(r, timeout=60) as x:
            return json.load(x)
    except urllib.error.HTTPError as ex:
        if ex.code == 404:
            return None
        raise Attente("J'attends que la bibliothèque réponde (%s)." % ("Radarr" if base == RADARR else "Sonarr")) from ex
    except (OSError, ValueError) as ex:
        raise Attente("J'attends que la bibliothèque réponde (%s)." % ("Radarr" if base == RADARR else "Sonarr")) from ex


def radarr(chemin):
    return get(RADARR, "RADARR_API_KEY", chemin)


def sonarr(chemin):
    return get(SONARR, "SONARR_API_KEY", chemin)


_CACHE = {}


def fiches(fn, secours):
    """Lecture de la base de fiches (par Radarr / Sonarr) : son absence n'empêche pas le reste, elle fait seulement attendre."""
    try:
        return fn() or []
    except Attente as ex:
        raise Attente("La base de fiches ne répond pas : je réessaierai tout seul%s." % secours) from ex


def une_fois(cle, fn):
    if cle not in _CACHE:
        _CACHE[cle] = fn()
    return _CACHE[cle]


# ------------------------------------------------------------------------------------------------------------------- dossier d'arrivée
def signature(st):
    return [st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def cle_fichier(st):
    """Clé d'un fichier qui survit à un changement de nom (contrairement à ctime)."""
    return "%d:%d:%d" % (st.st_ino, st.st_size, st.st_mtime_ns)


def lire_identification():
    """disques-numerises-20261228 : avis et contrôles d'arrivee_identifier.py ; None s'il ne tourne pas (absent, abîmé ou vieux de 2 h) :
    la chaîne marche alors exactement comme sans lui."""
    try:
        with open(IDENTIFICATION, encoding="utf-8") as f:
            d = json.load(f)
        return d["fichiers"] if 0 <= time.time() - d["passage"] < 7200 and isinstance(d["fichiers"], dict) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def identifiant(rel):
    return hashlib.sha1(rel.encode("utf-8", "surrogateescape")).hexdigest()[:10]


def dcp_ici(d):
    """dcp-20270102 : le dossier est-il un DCP, d'après ses seuls noms ? (aucun fichier ouvert)"""
    try:
        return registre_disques.est_dcp_noms(os.listdir(d))
    except OSError:
        return False


def parcourir():
    """-> (vidéos [(rel, stat)], autres [(rel, phrase)] refusés, ignorés [rel]). Aucun lien n'est suivi."""
    videos, refuses, ignores, n = [], [], [], 0
    if os.path.realpath(ARRIVEE) != ARRIVEE:
        raise Refus("Le dossier d'arrivée est un lien : arrêt.")
    pile = [("", 0)]
    while pile:
        d, prof = pile.pop()
        try:
            noms = sorted(os.listdir(os.path.join(ARRIVEE, d)))
        except FileNotFoundError:
            continue
        for nom in noms:
            rel, n = os.path.join(d, nom), n + 1
            if n > FICHIERS_MAX:
                refuses.append((rel, "Trop de fichiers dans le dossier d'arrivée : je m'arrête à %d." % FICHIERS_MAX))
                return videos, refuses, ignores
            try:
                st = os.lstat(os.path.join(ARRIVEE, rel))
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(st.st_mode):
                refuses.append((rel, "C'est un raccourci (lien), pas un vrai fichier : je ne le suis pas."))
            elif nom.startswith(".") or PARTIEL.search(nom):
                ignores.append(rel)
            elif any(ord(c) < 32 or 0xD800 <= ord(c) < 0xE000 for c in nom) or "\\" in nom:
                refuses.append((rel, "Le nom contient des caractères interdits : renomme le fichier."))
            elif stat.S_ISDIR(st.st_mode):
                if nom.upper() in ("BDMV", "VIDEO_TS", "CERTIFICATE"):
                    refuses.append((rel, "C'est la structure brute d'un disque : dépose plutôt le fichier mkv ou mp4."))
                elif dcp_ici(os.path.join(ARRIVEE, rel)):       # dcp-20270102 : UN titre, jamais N fichiers inconnus ; on n'y descend pas
                    refuses.append((rel, "C'est un DCP (copie de cinéma) : reconnu comme un seul titre. Il ne se range pas ici : "
                                         "scripts/dcp.py --dcp <dossier> --simuler, puis --appliquer (version de lecture + rangement dans DCP/)."))
                elif prof + 1 < PROFONDEUR:
                    pile.append((rel, prof + 1))
                else:
                    refuses.append((rel, "Dossier trop profond : remonte-le de quelques niveaux."))
            elif not stat.S_ISREG(st.st_mode):
                refuses.append((rel, "Ce n'est pas un fichier ordinaire."))
            elif VIDEO.search(nom):
                videos.append((rel, st))
            elif BRUT.search(nom):
                refuses.append((rel, "Ce format n'est pas pris ici : dépose un fichier mkv, m4v ou mp4."))
            elif not SOUS_TITRES.search(nom):
                ignores.append(rel)
    return sorted(videos, key=lambda x: x[0]), refuses, ignores


def stable(st):
    """Rien d'écrit depuis STABLE_S : la date de changement (ctime) ne peut pas être recopiée depuis l'ordinateur, contrairement à la date du fichier."""
    return time.time() - max(st.st_ctime, min(st.st_mtime, time.time())) >= STABLE_S


def annexes(rel):
    """Sous-titres du même nom que la vidéo : [(rel, suffixe)] ; Attente si l'un d'eux est encore en cours de copie."""
    base, d = os.path.splitext(os.path.basename(rel))[0], os.path.dirname(rel)
    out = []
    for nom in sorted(os.listdir(os.path.join(ARRIVEE, d))):
        if nom.startswith(base + ".") and SOUS_TITRES.search(nom):
            st = os.lstat(os.path.join(ARRIVEE, d, nom))
            if stat.S_ISREG(st.st_mode) and re.fullmatch(r"(\.[\w-]{1,20}){1,4}", nom[len(base):]):
                if not stable(st):
                    raise Attente("Copie des sous-titres en cours.")
                out.append((os.path.join(d, nom), nom[len(base):]))
    return out


# ------------------------------------------------------------------------------------------------------------------------------- mesure
def vint(f, garder=False):
    b = f.read(1)
    if not b or not b[0]:
        raise Refus("Fichier illisible : ce n'est pas un vrai mkv.")
    n = 9 - b[0].bit_length()
    v = int.from_bytes(b + f.read(n - 1), "big")
    if garder:
        return v
    v &= (1 << (7 * n)) - 1
    return None if v == (1 << (7 * n)) - 1 else v


def longueur(p, taille):
    """Longueur annoncée par le conteneur contre longueur du fichier (sans rien décoder), puis recherche de zones jamais écrites."""
    tronque = Refus("Fichier incomplet : la fin manque. Recommence la copie.")
    with open(p, "rb") as f:
        if p.lower().endswith(".mkv"):
            if vint(f, True) != 0x1A45DFA3:
                raise Refus("Fichier illisible : ce n'est pas un vrai mkv.")
            f.seek(vint(f) or 0, 1)
            if vint(f, True) == 0x18538067:
                n = vint(f)
                if n is not None and f.tell() + n > taille:
                    raise tronque
        else:
            pos, vus = 0, set()
            while pos + 8 <= taille:
                f.seek(pos)
                b = f.read(16)
                n, typ = int.from_bytes(b[:4], "big"), b[4:8]
                n = taille - pos if n == 0 else int.from_bytes(b[8:16], "big") if n == 1 else n
                if not re.fullmatch(rb"[A-Za-z0-9 _\-\xa9]{4}", typ) or n < 8:
                    raise tronque if vus else Refus("Fichier illisible : ce n'est pas un vrai mp4.")
                vus.add(typ)
                pos += n
            if pos > taille or b"moov" not in vus:
                raise tronque
        bloc = min(65536, taille // 100)
        for i in range(10) if bloc >= 1024 else ():
            f.seek(int(taille * (0.5 + 0.05 * i)))
            if not any(f.read(bloc)):
                raise Refus("Fichier incomplet : une partie n'a jamais été écrite. Recommence la copie.")


def ffprobe(p, *options, racine=None):
    """ffprobe du conteneur media-dovi:1, sans réseau ni droits, dossier d'arrivée (ou racine) monté en lecture seule (comme rapatrier.py)."""
    racine = racine or ARRIVEE
    if ":" in racine:
        raise Attente("Le contrôle des fichiers ne peut pas démarrer.")
    # audits-20261227 (AUDIT-PERF §6) : --log-driver none : sortie ffprobe lue par le tube, plus recopiée par dockerd sur le NVMe
    cmd = ["docker", "run", "--rm", "--network", "none", "--log-driver", "none", "--user", "%d:%d" % (UID, GID), "--cap-drop", "ALL",
           "--security-opt", "no-new-privileges", "--read-only", "--memory", "512m", "--cpus", "1", "-v", "%s:/sonde:ro" % racine,
           "--entrypoint", "ffprobe", "media-dovi:1", "-v", "error", "-of", "json"] + list(options) + ["/sonde/" + p[len(racine) + 1:]]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=900)
    except (OSError, subprocess.TimeoutExpired) as ex:
        raise Attente("Le contrôle des fichiers ne répond pas pour l'instant.") from ex
    if r.returncode >= 125:
        raise Attente("Le contrôle des fichiers ne peut pas démarrer.")
    if "Permission denied" in r.stderr:
        raise Attente("Je n'ai pas le droit de lire ce fichier : dépose-le par le partage prévu.")
    try:
        return json.loads(r.stdout or "{}"), r.stderr
    except ValueError:
        return {}, r.stderr


SON = (("truehd", "TrueHD"), ("eac3", "EAC3"), ("ac3", "AC3"), ("dts", "DTS"), ("flac", "FLAC"), ("aac", "AAC"), ("opus", "Opus"), ("vorbis", "Vorbis"),
       ("mp3", "MP3"), ("pcm", "PCM"), ("alac", "ALAC"))
CANAUX = {1: "1.0", 2: "2.0", 3: "2.1", 6: "5.1", 7: "6.1", 8: "7.1"}


def nom_son(s):
    c, prof = s.get("codec_name") or "", s.get("profile") or ""
    nom = next((v for k, v in SON if c.startswith(k)), c.upper() or "?")
    if nom == "DTS":
        nom = "DTS-X" if "DTS:X" in prof else "DTS-HD MA" if "HD MA" in prof else "DTS-HD HRA" if "HRA" in prof else "DTS"
    if "Atmos" in prof:
        nom += " Atmos"
    return "%s %s" % (nom, CANAUX.get(s.get("channels"), "%s canaux" % s.get("channels")))


def mesurer(rel, taille):
    p = os.path.join(ARRIVEE, rel)
    if not taille:
        raise Refus("Fichier vide.")
    longueur(p, taille)
    d, err = ffprobe(p, "-show_format", "-show_streams")
    flux, fmt = d.get("streams") or [], d.get("format") or {}
    v = [s for s in flux if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")]
    a = [s for s in flux if s.get("codec_type") == "audio"]
    try:
        duree = float(fmt.get("duration") or 0)
    except ValueError:
        duree = 0
    if not v or not v[0].get("width") or duree <= 0:
        raise Refus("Fichier illisible : aucune image exploitable.")
    if not a:
        raise Refus("Aucune piste son dans ce fichier.")
    fin, err2 = ffprobe(p, "-show_entries", "packet=pts_time", "-read_intervals", "%.3f%%" % max(0, duree - 20))
    temps = [float(x["pts_time"]) for x in fin.get("packets") or [] if re.fullmatch(r"-?[\d.]+", x.get("pts_time") or "")]
    if "ended prematurely" in err + err2 or "partial file" in err + err2 or not temps or max(temps) < duree - max(2, min(15, duree * 0.1)):
        raise Refus("Fichier incomplet : la fin manque. Recommence la copie.")
    v = v[0]
    dv = next((x for x in v.get("side_data_list") or [] if "dv_profile" in x), None)
    hdr = {"smpte2084": "HDR10", "arib-std-b67": "HLG"}.get(v.get("color_transfer"), "")
    if dv:
        hdr = "DV " + hdr if hdr and dv.get("dv_bl_signal_compatibility_id") else "DV"
    langue = lambda s: ((s.get("tags") or {}).get("language") or "und").lower()
    encodeur = " ".join(str(x) for x in list((fmt.get("tags") or {}).values()) + list((v.get("tags") or {}).values()))
    return {"duree_s": int(duree), "largeur": v["width"], "hauteur": v["height"], "affichage": v.get("display_aspect_ratio"), "codec": v.get("codec_name"), "hdr": hdr,
            "makemkv": "makemkv" in encodeur.lower() and not re.search(r"handbrake|x26[45]", encodeur, re.I),
            "son": [{"nom": nom_son(s), "langue": langue(s)} for s in a], "langues": sorted({langue(s) for s in a}),
            "sous_titres": sorted({langue(s) for s in flux if s.get("codec_type") == "subtitle"})}


# ---------------------------------------------------------------------------------------------------------------------- lecture des noms
AN_MAX = time.localtime().tm_year + 1
RX_AN = re.compile(r"(?<!\d)(19\d\d|20\d\d)(?!\d)")
RX_ID = re.compile(r"[{\[](tmdb|tvdb)(?:id)?[-=](\d{1,9})[}\]]", re.I)
RX_SAISON = re.compile(r"(?:^|[\s._-])(?:saison|season|s)[\s._-]*(\d{1,2})(?=$|[\s._\-(\[])", re.I)
RX_EPISODE = re.compile(r"(?<![a-z0-9])s(\d{1,2})[\s._-]*e(\d{1,3})((?:[\s._]?-?[\s._]?e\d{1,3}|-\d{1,3}(?!\d|p))*)(?!\d)", re.I)
RX_X = re.compile(r"(?<![\dx])(\d{1,2})x(\d{2,3})(?![\dx])", re.I)
RX_E_SEUL = re.compile(r"(?:^|[\s._-])(?:e|ep|episode|épisode)[\s._-]*(\d{1,3})(?!\d)", re.I)
RX_VERSION_WEB = re.compile(r"(?<![a-z])(web[-. ]?dl|web[-. ]?rip|web[-. ][xh]\.?26[45]|hdtv)(?![a-z])", re.I)
RX_GENERIQUE = re.compile(r"((title|titre|track|piste)[\s._-]*t?\d*|t\d+|film|movie|video|vidéo|main|feature|[a-z]\d_t\d+)", re.I)
RX_TECHNIQUE = re.compile(r"[\s._\-(\[]+(2160p|1080[pi]|720p|576p|480p|4k|uhd|blu[-. ]?ray|bd|dvd(rip)?|remux|x26[45]|h\.?26[45]|hevc|avc|multi|vff?|vo(stfr)?|"
                          r"french|truefrench|hdr(10)?|dv|dts|truehd|imax|remaster(ed|isé)?|version longue|extended|director'?s cut|unrated)(?=$|[\s._\-)\]]).*$", re.I)


def norme(t):
    t = "".join(c for c in unicodedata.normalize("NFKD", t or "") if not unicodedata.combining(c)).lower().replace("œ", "oe").replace("æ", "ae")
    return " ".join(x for x in re.sub(r"[\W_]+", " ", re.sub(r"['’`]", "", t)).split() if x not in ("and", "et"))


def sans_annee(t):
    m = re.search(r"\s*\((\d{4})\)\s*$", t or "")
    return (t[:m.start()], int(m.group(1))) if m else (t or "", None)


def titres(fiche):
    """Titres exacts d'une fiche, normalisés, sans les titres propres à une seule saison."""
    cle = ("titres", fiche.get("tmdbId"), fiche.get("tvdbId"), fiche.get("title"))
    if cle in _CACHE:
        return _CACHE[cle]
    alt = [a.get("title") for a in fiche.get("alternateTitles") or [] if (a.get("seasonNumber") in (None, -1) and a.get("sceneSeasonNumber") in (None, -1))]
    _CACHE[cle] = {norme(sans_annee(t)[0]) for t in [fiche.get("title"), fiche.get("originalTitle")] + alt if t} - {""}
    return _CACHE[cle]


def couper(texte):
    """« Titre (2010) reste » -> [(titre, année)] : année entre parenthèses, sinon la dernière année plausible qui n'ouvre pas le nom."""
    texte = RX_ID.sub(" ", texte)
    ms = list(re.finditer(r"[(\[](19\d\d|20\d\d)[)\]]", texte)) or [m for m in RX_AN.finditer(texte) if m.start() > 0]
    ms = [m for m in ms if 1900 <= int(m.group(1)) <= AN_MAX]
    if ms:
        return texte[:ms[-1].start()].strip(" ._-(["), int(ms[-1].group(1))
    return RX_TECHNIQUE.sub("", texte).strip(" ._-"), None


def edition(texte):
    if re.search(r"(?<![a-z])imax(?![a-z])", texte, re.I):
        return "IMAX"
    if re.search(r"version[\s._-]longue|(?<![a-z])(extended|director'?s[\s._-]cut|unrated)(?![a-z])", texte, re.I):
        return "longue"
    return None


# ----------------------------------------------------------------------------------------------------------------------- reconnaissance
def id_du_nom(rel, sorte):
    ids = {int(n) for s, n in RX_ID.findall(rel) if s.lower() == sorte}
    if len(ids) > 1:
        raise Doute("Le nom et le dossier donnent deux numéros de fiche différents : garde le bon.")
    return ids.pop() if ids else None


def fiche_film(titre, an):
    """Film de Radarr, sinon fiche de la base (lookup) : titre exact ET année exacte, un seul candidat ; None si rien."""
    t = norme(titre)
    if not t:
        return None
    meme = lambda f: t in titres(f) and an in (f.get("year"), f.get("secondaryYear") or None)
    trouves = [f for f in une_fois("films", lambda: radarr("/movie")) if meme(f)]
    if not trouves and FICHES:
        r = une_fois(("lookup", t, an), lambda: fiches(lambda: radarr("/movie/lookup?term=" + urllib.parse.quote("%s %d" % (titre, an))), ""))
        trouves = [f for f in r if meme(f) and f.get("tmdbId")]
    ids = {f["tmdbId"]: f for f in trouves}
    if len(ids) > 1:
        raise Doute("Plusieurs films s'appellent « %s » (%d) : ajoute {tmdb-NUMÉRO} au nom du fichier." % (titre, an))
    return next(iter(ids.values()), None)


def reconnaitre_film(rel):
    stem, dossiers = os.path.splitext(os.path.basename(rel))[0], [d for d in os.path.dirname(rel).split("/") if d]
    n = id_du_nom(rel, "tmdb")
    if n:
        f = next((x for x in une_fois("films", lambda: radarr("/movie")) if x.get("tmdbId") == n), None)
        if not f and FICHES:
            f = une_fois(("fiche", n), lambda: radarr("/movie/lookup/tmdb?tmdbId=%d" % n))
        if not f or f.get("tmdbId") != n:
            raise Doute("Aucun film ne porte le numéro {tmdb-%d} : vérifie-le." % n)
        return f
    titre, an = couper(stem)
    generique = bool(RX_GENERIQUE.fullmatch(stem.strip()))
    dossier = next(((d,) + couper(d) for d in reversed(dossiers) if couper(d)[1]), None)
    f_nom = fiche_film(titre, an) if an and not generique else None
    f_dos = fiche_film(dossier[1], dossier[2]) if dossier else None
    if f_nom and f_dos and f_nom["tmdbId"] != f_dos["tmdbId"]:
        raise Doute("Le nom du fichier dit « %s », le dossier dit « %s » : garde le bon." % (titre, dossier[1]))
    if f_nom:
        return f_nom
    if f_dos and (generique or (not an and norme(titre) in titres(f_dos))):
        return f_dos
    if f_dos:
        raise Doute("Le dossier annonce « %s », mais le nom du fichier dit autre chose : renomme le fichier « %s (%d) »." % ((dossier[1],) + dossier[1:]))
    if an and not generique:
        raise Doute("Je ne trouve aucun film « %s » sorti en %d : vérifie le titre et l'année." % (titre, an))
    connus = [] if generique else [x for x in une_fois("films", lambda: radarr("/movie")) if norme(titre) in titres(x)]
    if connus:
        raise Doute("Il manque l'année de « %s » (je connais : %s) : renomme le fichier « Titre (année) »." % (
            titre, ", ".join(sorted("%s (%s)" % (x["title"], x["year"]) for x in connus)[:3])))
    raise Doute("Je ne reconnais pas ce titre : renomme le fichier « Titre (année) », ou « Série S01E02 » pour un épisode.")


def saison_du_dossier(dossiers):
    """(saison, titre annoncé par les dossiers) : « Lost/Saison 1 », « Lost - Saison 1 », « Lost S01 »."""
    for i in range(len(dossiers) - 1, -1, -1):
        d = RX_ID.sub(" ", dossiers[i])
        if re.fullmatch(r"\s*(specials?|spéciaux|hors[- ]série)\s*", d, re.I):
            return 0, dossiers[i - 1] if i else ""
        m = RX_SAISON.search(d)
        if m:
            avant = d[:m.start()].strip(" ._-([")
            return int(m.group(1)), avant or (dossiers[i - 1] if i else "")
    return None, dossiers[-1] if dossiers else ""


def lire_episode(rel):
    """None si rien n'évoque un épisode ; sinon (titre du nom, titre du dossier, saison, [épisodes] ou None, suite du nom)."""
    stem, dossiers = os.path.splitext(os.path.basename(rel))[0], [d for d in os.path.dirname(rel).split("/") if d]
    s_dos, t_dos = saison_du_dossier(dossiers)
    m = RX_EPISODE.search(stem)
    if m:
        eps = [int(m.group(2))]
        for tiret, n in re.findall(r"(-?)[\s._]?e?(\d{1,3})", m.group(3), re.I):
            n = int(n)
            if n <= eps[-1] or n - eps[-1] > 10:
                raise Doute("Je ne comprends pas les numéros d'épisode de ce nom : écris « Série S01E02 ».")
            eps += range(eps[-1] + 1, n + 1) if tiret else [n]
        return stem[:m.start()], t_dos, s_dos, int(m.group(1)), eps
    m = RX_X.search(stem)
    if m:
        return stem[:m.start()], t_dos, s_dos, int(m.group(1)), [int(m.group(2))]
    if s_dos is None:
        return None
    m = RX_E_SEUL.search(stem)
    if m:
        return re.sub(r"^[\d\s._-]+$", "", stem[:m.start()]), t_dos, s_dos, s_dos, [int(m.group(1))]
    serie, nom = norme(t_dos), norme(stem)                          # numéro seul : en tête du nom, ou juste après le titre (« 24 - 05 »)
    m = re.match(r"(\d{1,3})(?= |$)", nom[len(serie) + 1:] if serie and nom.startswith(serie + " ") else nom)
    return "", t_dos, s_dos, s_dos, [int(m.group(1))] if m else None


def chercher_serie(texte):
    """Série de Sonarr au titre exact ; None si inconnue ; Doute si plusieurs, ou si une homonyme existe et que l'année manque."""
    titre, an = sans_annee(re.sub(r"[._]", " ", RX_ID.sub(" ", texte)).strip(" -"))
    if not norme(titre):
        return None
    series = une_fois("series", lambda: sonarr("/series"))
    c = [s for s in series if norme(titre) in titres(s) and an in (None, s.get("year"))]
    if not c and an is None and re.search(r"\s(19|20)\d\d$", titre):        # « Serie.2009.S01E01 »
        an, titre = int(titre[-4:]), titre[:-5]
        c = [s for s in series if norme(titre) in titres(s) and s.get("year") == an]
    if len(c) > 1:
        raise Doute("Plusieurs séries s'appellent « %s » : ajoute l'année entre parenthèses." % titre)
    if c and an is None and FICHES:
        tous = une_fois(("serie", norme(titre)), lambda: fiches(
            lambda: sonarr("/series/lookup?term=" + urllib.parse.quote(titre)), ". Tu peux aussi écrire l'année entre parenthèses après le titre"))
        autres = sorted({x.get("year") or 0 for x in tous if x.get("tvdbId") != c[0].get("tvdbId") and norme(sans_annee(x.get("title"))[0]) == norme(titre)} - {0})
        if autres:
            raise Doute("Il existe plusieurs séries « %s » (%s) : ajoute l'année entre parenthèses." % (titre, ", ".join(map(str, sorted(autres + [c[0]["year"]])))))
    return c[0] if c else None


def essayer_serie(texte):
    try:
        return chercher_serie(texte), None
    except (Doute, Attente) as ex:
        return None, ex


def reconnaitre_episode(rel, lu):
    t_nom, t_dos, s_dos, saison, eps = lu
    n = id_du_nom(rel, "tvdb")
    if n:
        serie = next((s for s in une_fois("series", lambda: sonarr("/series")) if s.get("tvdbId") == n), None)
    else:
        (nom, e_nom), (dos, e_dos) = essayer_serie(t_nom), essayer_serie(t_dos)
        if e_nom and dos and norme(re.sub(r"[._]", " ", t_nom)) in titres(dos):      # l'année écrite d'un seul côté lève l'ambiguïté
            nom, e_nom = dos, None
        if e_dos and nom and norme(re.sub(r"[._]", " ", t_dos)) in titres(nom):
            dos, e_dos = nom, None
        if e_nom or e_dos:
            raise e_nom or e_dos
        if nom and dos and nom["id"] != dos["id"]:
            raise Doute("Le nom du fichier dit « %s », le dossier dit « %s » : garde le bon." % (nom["title"], dos["title"]))
        if not nom and norme(t_nom):
            raise Doute("Je ne connais pas la série « %s » : vérifie le titre, ou ajoute d'abord la série à la bibliothèque." % t_nom.strip(" ._-"))
        serie = nom or dos
    if not serie:
        raise Doute("Je ne connais pas cette série%s : vérifie le titre, ou ajoute d'abord la série à la bibliothèque." % (
            " (« %s »)" % t_dos if norme(t_dos) else ""))
    if s_dos is not None and s_dos != saison:
        raise Doute("Le dossier dit saison %d, le fichier dit saison %d : garde le bon." % (s_dos, saison))
    if eps is None:
        raise Doute("Je ne trouve pas le numéro de l'épisode : écris « %s S%02dE01 »." % (serie["title"], saison))
    connus = {(e["seasonNumber"], e["episodeNumber"]): e for e in une_fois(("eps", serie["id"]), lambda: sonarr("/episode?seriesId=%d" % serie["id"]))}
    if any((saison, e) not in connus for e in eps):
        raise Doute("« %s » n'a pas d'épisode %s d'après la bibliothèque : vérifie la numérotation." % (
            serie["title"], ", ".join("S%02dE%02d" % (saison, e) for e in eps if (saison, e) not in connus)))
    return serie, saison, [connus[(saison, e)] for e in eps]


def reconnaitre(rel):
    """-> cible {genre, cle, titre, fiche…}. Aucune écriture."""
    if RX_VERSION_WEB.search(os.path.basename(rel)):
        raise Doute("Le nom annonce un fichier venu du web ou de la télé : ce dossier est réservé à ce que tu tires de tes disques.")
    lu = lire_episode(rel)
    if lu:
        serie, saison, eps = reconnaitre_episode(rel, lu)
        num = "S%02dE%02d" % (saison, eps[0]["episodeNumber"]) + ("-E%02d" % eps[-1]["episodeNumber"] if len(eps) > 1 else "")
        return {"genre": "tv", "cles": ["tv:%d:%d:%d" % (serie["id"], saison, e["episodeNumber"]) for e in eps], "fiche": serie, "saison": saison, "eps": eps,
                "num": num, "titre": "%s %s" % (serie["title"], num), "minutes": sum(e.get("runtime") or serie.get("runtime") or 0 for e in eps)}
    f = reconnaitre_film(rel)
    return {"genre": "movie", "cles": ["movie:%d" % f["tmdbId"]], "fiche": f, "titre": "%s (%s)" % (f["title"], f["year"]), "minutes": f.get("runtime") or 0,
            "edition": edition(rel)}


# ----------------------------------------------------------------------------------------------------------------------- nommage et place
def propre(t, accents=True):
    t = (t or "").replace("&", "and").replace("’", "'")
    if not accents:
        t = "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))
    t = "".join(" " if c in "/\\" else c for c in t if ord(c) >= 32 and c not in '<>:"|?*,')
    return re.sub(r"\s+", " ", t).strip(" .")


def est_remux(m, rel):
    return m["makemkv"] or bool(re.search(r"(?<![a-z])remux(?![a-z])", rel, re.I))


def etiquettes(m, rel, genre):
    """[qualité][plage][son][image], ordre et mots de Radarr / Sonarr. Remux seulement si le nom le dit ou si MakeMKV a signé le fichier."""
    l, h = m["largeur"], m["hauteur"]
    remux = est_remux(m, rel)
    res = "2160p" if l > 2600 or h > 1500 else "1080p" if l > 1300 or h > 800 else "720p" if l > 1100 or h > 650 else ""
    if not res:
        q = "DVD"
    elif remux and res != "720p":
        q = "Remux-" + res if genre == "movie" else "Bluray-%s Remux" % res
    else:
        q = "Bluray-" + res
    c = {"hevc": "HEVC" if remux else "h265", "h264": "AVC" if remux else "h264", "mpeg2video": "MPEG2", "vc1": "VC1", "av1": "AV1"}.get(m["codec"], (m["codec"] or "").upper())
    return q, m["hdr"], m["son"][0]["nom"], c


def nommer(cible, m, rel):
    """-> (dossier vu de Radarr/Sonarr à analyser, sous-dossier, nom sans extension)."""
    f = cible["fiche"]
    q, hdr, son, codec = etiquettes(m, rel, cible["genre"])
    if cible["genre"] == "movie":
        marque = "{tmdb-%d}" % f["tmdbId"]
        base = os.path.basename((f.get("path") or f.get("folder") or "").rstrip("/"))
        if marque not in base or propre(base) != base:
            base = "%s (%s) %s" % (propre(f.get("originalTitle") if (f.get("originalLanguage") or {}).get("name") == "English" else f["title"], False), f["year"], marque)
        dossier = (f.get("path") or "").rstrip("/") if f.get("id") else ""
        ed = {"IMAX": "{edition-IMAX}", "longue": "{edition-Extended}"}.get(cible.get("edition"), "")
        if ed and re.search(r"director'?s[\s._-]cut|unrated", rel, re.I):
            ed = "{edition-Unrated}" if re.search("unrated", rel, re.I) else "{edition-Directors Cut}"
        return dossier or "/data/library/movies/" + base, "", "%s %s[%s]%s[%s][%s]" % (base, ed + " " if ed else "", q, "[%s]" % hdr if hdr else "", son, codec)
    t, an = sans_annee(f["title"])
    prefixe = "%s (%s) - %s" % (propre(t), an or f.get("year"), cible["num"])
    if f.get("seriesType") == "anime" and all(e.get("absoluteEpisodeNumber") for e in cible["eps"]):
        prefixe += " - " + "-".join("%03d" % e["absoluteEpisodeNumber"] for e in (cible["eps"][:1] + cible["eps"][1:][-1:]))
    plage = "[%s]" % hdr if hdr else ""
    suite = "[%s]%s[%s][%s]" % (q, plage, codec, son) if f.get("seriesType") == "anime" else "[%s][%s]%s[%s]" % (q, son, plage, codec)
    titre = propre(" + ".join(e.get("title") or "" for e in cible["eps"])).replace("'", "")[:90].strip(" .")
    nom = "%s - %s %s" % (prefixe, titre, suite) if titre else "%s %s" % (prefixe, suite)
    return f["path"].rstrip("/"), "Specials" if cible["saison"] == 0 else "Season %02d" % cible["saison"], nom if len(nom.encode()) <= 220 else "%s %s" % (prefixe, suite)


def videos_de(d):
    try:
        return [n for n in sorted(os.listdir(d)) if TOUTE_VIDEO.search(n) and not EXTRAS.search(n) and not n.startswith(".")]
    except OSError:
        return []


def episodes_dans(d, saison, eps):
    """Noms des vidéos de ces épisodes sous un dossier de série (SxxEyy dans le nom)."""
    voulus, out = {(saison, e["episodeNumber"]) for e in eps}, []
    for rac, _, noms in os.walk(d):
        for n in noms:
            m = RX_EPISODE.search(n) if TOUTE_VIDEO.search(n) else None
            if m and voulus & {(int(m.group(1)), int(x)) for x in [m.group(2)] + re.findall(r"\d+", m.group(3))}:
                out.append(os.path.join(rac, n))
    return out


def deja_la(cible, dossier_reel):
    """Phrase décrivant ce qui existe déjà, ou "" ; renseigne cible["noms"] (vidéos déjà là) et, pour un film, cible["presentes"] (éditions déjà là)."""
    f = cible["fiche"]
    if cible["genre"] == "tv":
        noms = [os.path.basename(p) for p in episodes_dans(dossier_reel, cible["saison"], cible["eps"])]
        cible["noms"] = set(noms)
        return "Tu as déjà cet épisode dans la médiathèque" if noms or any(e.get("hasFile") or e.get("episodeFileId") for e in cible["eps"]) else ""
    noms, mf = [], f.get("movieFile") or {}
    if f.get("hasFile") or mf:
        noms.append((mf.get("edition") or "") + " " + (mf.get("relativePath") or ""))
    marque = glob.escape("{tmdb-%d}" % f["tmdbId"])
    cible["noms"] = {os.path.basename(mf.get("relativePath") or "")} - {""}
    for d in {dossier_reel} | set(glob.glob("%s/*%s*" % (glob.escape(FILMS_POOL), marque))) | set(glob.glob("%s/*%s*" % (glob.escape(TRIDENT_FILMS), marque))):
        noms += [os.path.basename(d) + " " + n for n in videos_de(d)]
        cible["noms"] |= set(videos_de(d))
    cible["presentes"] = {edition(n) for n in noms}
    if not noms:
        return ""
    q = ((mf.get("quality") or {}).get("quality") or {}).get("name")
    return "Tu as déjà ce film dans la médiathèque" + (" (%s, %s)" % (q, go(mf.get("size") or 0)) if q else "")


def place(d, besoin):
    """Doute si la copie ferait passer le disque sous le seuil d'arrêt partagé (config/seuils-espace.json)."""
    while not os.path.isdir(d):
        d = os.path.dirname(d)
    s = os.statvfs(d)
    libre = s.f_bavail * s.f_frsize
    garde = 1e9 * (seuils_espace.trident_arret_go() if dans(d, os.path.dirname(TRIDENT_SERIES)) else seuils_espace.pool_arret_go("essentiel"))
    if libre - besoin < garde:
        raise Attente("Pas assez de place sur le disque : il faut %s et garder %s libres, il reste %s." % (go(besoin), go(garde), go(libre)))


def x_(t):
    """Texte sûr dans un NFO (échappement XML, caractères de contrôle retirés)."""
    return xml_escape("".join(c for c in str(t) if c in "\n\t" or ord(c) >= 32))


def slug_station(t):
    """Même calcul que slug() de app/series_tele.py (clé « station:<uniqueid> » de la page)."""
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def uniqueid_version(f, version):
    """Identifiant stable de la série gardée à côté : « <slug de la série>-version-<version> » (ex. « lost-version-disque »)."""
    return "%s-version-%s" % (slug_station(f.get("titleSlug") or f.get("title")) or "serie-%s" % (f.get("tvdbId") or f.get("id")), slug_station(version))


def nfo_serie_version(f, version):
    """version-disque-20261226 : tvshow.nfo COMPLET (modèle « Naruto VF 1080p (Intégrale) - Version VF »). La télé en fait une série à part :
    titre « <Série> (Version disque) », uniqueid « station » par défaut, AUCUN identifiant TMDb ni TVDB (ils la feraient fusionner avec la série
    d'origine, qui a les mêmes épisodes). Tout vient de la fiche Sonarr déjà lue (aucune requête de plus) ; rien d'horodaté : même série, même texte."""
    l = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', "<tvshow>", "  <title>%s</title>" % x_("%s (Version %s)" % (f["title"], version))]
    if f.get("originalTitle") and f.get("originalTitle") != f["title"]:
        l.append("  <originaltitle>%s</originaltitle>" % x_(f["originalTitle"]))
    if type(f.get("year")) is int and f["year"] > 0:
        l.append("  <year>%d</year>" % f["year"])
    if re.match(r"\d{4}-\d\d-\d\d", str(f.get("firstAired") or "")):
        l.append("  <premiered>%s</premiered>" % f["firstAired"][:10])
    statut = {"ended": "Ended", "continuing": "Continuing", "upcoming": "Upcoming"}.get(str(f.get("status") or "").lower())
    if statut:
        l.append("  <status>%s</status>" % statut)
    resume = "Version %s : copie tirée de mes disques, gardée à côté de la série." % version
    if (f.get("overview") or "").strip():
        resume += "\n\n" + f["overview"].strip()
    l.append("  <plot>%s</plot>" % x_(resume))
    if f.get("certification"):
        l.append("  <mpaa>%s</mpaa>" % x_(f["certification"]))
    if f.get("network"):
        l.append("  <studio>%s</studio>" % x_(f["network"]))
    l += ["  <genre>%s</genre>" % x_(g) for g in f.get("genres") or [] if g]
    l += ['  <uniqueid type="station" default="true">%s</uniqueid>' % x_(uniqueid_version(f, version)), "</tvshow>", ""]
    return "\n".join(l)


def nfo_episodes(eps):
    """NFO de l'épisode (un bloc par épisode d'un fichier multiple) : sans fiche en ligne, la télé n'ajoute que les épisodes qui ont le leur
    (comme « Naruto VF »). Titre, saison, épisode, date ; aucun identifiant."""
    l = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>']
    for e in eps:
        l += ["<episodedetails>", "  <title>%s</title>" % x_(e.get("title") or "Épisode %d" % e["episodeNumber"]),
              "  <season>%d</season>" % e["seasonNumber"], "  <episode>%d</episode>" % e["episodeNumber"]]
        if re.fullmatch(r"\d{4}-\d\d-\d\d", str(e.get("airDate") or "")):
            l.append("  <aired>%s</aired>" % e["airDate"])
        l.append("</episodedetails>")
    return "\n".join(l + [""])


def preparer(rel, st, cible, m, version=None):
    """Plan complet d'un rangement (aucune écriture)."""
    if cible["minutes"] >= 5 and not 0.6 <= m["duree_s"] / 60 / cible["minutes"] <= 1.7:
        raise Doute("« %s » dure %d minutes, ce fichier en dure %d : c'est peut-être un bonus, ou un autre titre." % (cible["titre"], cible["minutes"], round(m["duree_s"] / 60)))
    arr, sous, nom = nommer(cible, m, rel)
    reel = chemin_reel(arr)
    present = deja_la(cible, reel)
    if present:
        tv = cible["genre"] == "tv"
        voulue = version or (cible.get("edition") if not tv and cible.get("edition") not in cible["presentes"] else None)
        arr = "%s - Version %s" % (re.sub(r" - Version \w+$", "", arr if tv else "/data/library/movies/" + os.path.basename(arr)), voulue or "disque")
        reel = chemin_reel(arr)
        prise = bool(episodes_dans(reel, cible["saison"], cible["eps"])) if tv else os.path.lexists(reel)
        if prise and voulue:
            raise Choix("Une version « %s » de ce%s est déjà gardée à côté : je n'ai rien remplacé." % (voulue, "t épisode" if tv else " film"), ["retirer"])
        if prise:
            raise Choix(present + ", et une seconde copie gardée à côté : je n'ai rien remplacé. Laisse ce fichier de côté, ou retire-le du dossier d'arrivée.", ["retirer"])
        if not voulue:
            raise Choix(present + " : je n'ai rien remplacé. Choisis : garder les deux, ou laisser ce fichier de côté.", ["garder-les-deux", "retirer"])
        version = voulue
    elif version:
        version = None                                              # rien en place : rangement normal
    d_src = os.path.dirname(os.path.join(ARRIVEE, rel))
    if os.path.realpath(d_src) != d_src:
        raise Refus("Ce fichier passe par un raccourci (lien) : je ne le suis pas.")
    ajouts = annexes(rel)
    d_reel, d_arr = os.path.join(reel, sous).rstrip("/"), "/".join(x for x in (arr, sous) if x)
    ext = os.path.splitext(rel)[1].lower()
    if version and nom + ext in cible["noms"]:                      # la page et la télé distinguent deux copies par le nom du fichier
        nom += " (%s)" % version
    fichiers = []
    for r, suffixe in [(rel, ext)] + ajouts:
        s = os.lstat(os.path.join(ARRIVEE, r))
        fichiers.append({"rel": r, "dst": "%s/%s%s" % (d_reel, nom, suffixe), "sig": signature(s), "taille": s.st_size, "mtime_ns": s.st_mtime_ns,
                         "atime_ns": s.st_atime_ns, "mode": stat.S_IMODE(s.st_mode), "uid": s.st_uid, "gid": s.st_gid})
    if fichiers[0]["sig"] != signature(st):
        raise Attente("Copie en cours : le fichier change encore.")
    for x in fichiers:
        if os.path.lexists(x["dst"]):
            raise Doute("Un fichier porte déjà ce nom dans la médiathèque : je n'ai rien remplacé.")
        if len(os.path.basename(x["dst"]).encode()) > 235:
            raise Doute("Le nom serait trop long : raccourcis le nom du fichier.")
    place(d_reel, sum(x["taille"] for x in fichiers))
    f = cible["fiche"]
    nfo = None
    if cible["genre"] == "movie" and (version or not f.get("id")):   # Radarr n'écrira pas le NFO : même forme que les siens (adresse des fiches)
        nfo = {"dst": "%s/%s.nfo" % (d_reel, nom), "texte": "https://www.themoviedb.org/movie/%d%s" % (
            f["tmdbId"], "\nhttps://www.imdb.com/title/%s" % f["imdbId"] if re.fullmatch(r"tt\d+", f.get("imdbId") or "") else "")}
    nfo_ep = None
    if cible["genre"] == "tv" and version:      # version-disque-20261226 : série À PART pour la télé (modèle « Naruto VF »), plus l'adresse TMDb qui la fusionnait
        nfo = {"dst": reel + "/tvshow.nfo", "texte": nfo_serie_version(f, version)}
        nfo_ep = {"dst": "%s/%s.nfo" % (d_reel, nom), "texte": nfo_episodes(cible["eps"])}
        if os.path.lexists(nfo_ep["dst"]):
            raise Doute("Un fichier porte déjà ce nom dans la médiathèque : je n'ai rien remplacé.")
    return {"id": time.strftime("%Y%m%d-%H%M%S-") + identifiant(rel), "etat": "copie", "genre": cible["genre"], "titre": cible["titre"], "version": version,
            "tmdb": f.get("tmdbId"), "arr_id": None if version else f.get("id"), "quand": lc.horodatage(), "mesure": m, "fichiers": fichiers, "nfo": nfo, "nfo_ep": nfo_ep,
            "dossier_arr": arr, "video_arr": "%s/%s%s" % (d_arr, nom, ext), "dossiers_crees": [], "dossiers_retires": []}


# ------------------------------------------------------------------------------------------------------------------- écriture et reprise
def fsync_dossier(d):
    fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def empreinte(p):
    h = hashlib.sha256()
    fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb", buffering=0) as f:
        os.fsync(fd) if APPLIQUER else None
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)          # relire le disque, pas la mémoire
        while b := f.read(BLOC):
            h.update(b)
    return h.hexdigest()


def partie(op, x):
    return "%s/.%s.%s.arrivee" % (os.path.dirname(x["dst"]), op["id"], hashlib.sha1(os.path.basename(x["dst"]).encode()).hexdigest()[:8])


def creer_dossiers(d, crees):
    """Dossiers manquants, un par un, au compte media (0775) ; notés AVANT création pour le retour et la reprise."""
    manque = []
    while not os.path.lexists(d):
        manque.append(d)
        d = os.path.dirname(d)
    for x in reversed(manque):
        crees.append(x)
        os.mkdir(x, 0o775)
        droits(x, 0o775)


def droits(p, mode, uid=None, gid=None):
    try:
        os.chown(p, UID if uid is None else uid, GID if gid is None else gid, follow_symlinks=False)
        os.chmod(p, mode)
    except OSError:
        if not dans(p, os.path.dirname(TRIDENT_SERIES)):            # Trident (NTFS) : propriétaire et droits viennent du montage
            raise


def copier(src, dst, sig=None):
    """Copie à l'octet vers un fichier neuf, empreinte calculée au passage, puis relecture du disque. -> empreinte."""
    h, t0, n = hashlib.sha256(), time.monotonic(), 0
    fs = os.open(src, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fs, "rb", buffering=0) as a:
        if sig and signature(os.fstat(fs)) != sig:
            raise Attente("Copie en cours : le fichier change encore.")
        fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb", buffering=0) as b:
            while bloc := a.read(BLOC):
                vue = memoryview(bloc)
                while vue:
                    vue = vue[b.write(vue):]
                h.update(bloc)
                n += len(bloc)
                coupure("pendant-copie")
                retard = n / DEBIT - (time.monotonic() - t0)
                if retard > 0:
                    time.sleep(retard)
            os.fsync(fd)
        if sig and signature(os.fstat(fs)) != sig:
            raise Attente("Copie en cours : le fichier a changé pendant que je le lisais.")
    if empreinte(dst) != h.hexdigest():
        raise OSError("la copie relue ne correspond pas à l'original")
    return h.hexdigest()


def poser(part, dst):
    """Donne son nom définitif sans jamais écraser (lien dur puis retrait de l'ancien nom ; renommage si le disque n'a pas de liens durs)."""
    try:
        os.link(part, dst, follow_symlinks=False)
        os.unlink(part)
    except FileExistsError:
        raise
    except OSError:
        if os.path.lexists(dst):
            raise FileExistsError(dst)
        os.rename(part, dst)


def defaire(op):
    """Annule un rangement inachevé : seulement les fichiers provisoires de cette opération et les dossiers vides qu'elle a créés."""
    for x in op["fichiers"]:
        if os.path.lexists(partie(op, x)):
            os.unlink(partie(op, x))
    for d in reversed(op["dossiers_crees"]):
        try:
            os.rmdir(d)
        except OSError:
            pass


def ranger(reg, op):
    """copie -> verifie -> en-place -> fini, chaque étape enregistrée avant la suivante."""
    reg["ops"][op["id"]] = op
    try:
        d = os.path.dirname(op["fichiers"][0]["dst"])
        sauver(reg)
        creer_dossiers(d, _Noter(reg, op["dossiers_crees"]))
        for x in op["fichiers"]:
            p = partie(op, x)
            x["sha256"] = copier(os.path.join(ARRIVEE, x["rel"]), p, x["sig"])
            droits(p, 0o664)
            os.utime(p, ns=(x["atime_ns"], x["mtime_ns"]))
        op["etat"] = "verifie"
        sauver(reg)
    except BaseException as ex:
        defaire(op)
        del reg["ops"][op["id"]]
        sauver(reg)
        if isinstance(ex, OSError):
            log("copie abandonnée (%s) : %s" % (op["titre"], ex))
            raise Attente("Le disque est plein : j'ai annulé la copie, ton fichier est intact." if ex.errno == 28 else
                          "La copie a échoué : je l'ai annulée, ton fichier est intact. Je réessaierai.") from ex
        raise
    coupure("verifie")
    terminer(reg, op)


class _Noter(list):
    """Liste de dossiers créés qui enregistre le registre à chaque ajout (création suivante couverte par la reprise)."""
    def __init__(self, reg, cible):
        super().__init__()
        self.reg, self.cible = reg, cible

    def append(self, d):
        self.cible.append(d)
        sauver(self.reg)


def meme_fichier(p, x):
    """Le fichier posé est-il exactement celui que l'on a copié ? (taille puis empreinte)"""
    return os.path.isfile(p) and not os.path.islink(p) and os.lstat(p).st_size == x["taille"] and empreinte(p) == x["sha256"]


def terminer(reg, op):
    """Reprenable à tout moment : mise en place, NFO, retrait des originaux, file de la télé."""
    if op["etat"] == "verifie":
        for x in op["fichiers"]:
            p = partie(op, x)
            if os.path.lexists(p) and os.path.lexists(x["dst"]) and os.path.samefile(p, x["dst"]):
                os.unlink(p)                                        # coupure entre le lien et le retrait
            elif os.path.lexists(p):
                try:
                    poser(p, x["dst"])
                except FileExistsError:
                    return bloquer(reg, op, "un autre fichier a pris ce nom dans la médiathèque")
            elif not meme_fichier(x["dst"], x):
                return bloquer(reg, op, "la copie vérifiée a disparu")
            coupure("mise-en-place")
        for n in (op["nfo"], op.get("nfo_ep")):                     # nfo_ep : version-disque-20261226 (absent des rangements d'avant)
            if n and not os.path.lexists(n["dst"]):
                with open(n["dst"], "x", encoding="utf-8") as f:
                    f.write(n["texte"])
                droits(n["dst"], 0o664)
        fsync_dossier(os.path.dirname(op["fichiers"][0]["dst"]))
        op["etat"] = "en-place"
        sauver(reg)
    coupure("en-place")
    if op["etat"] == "en-place":
        for x in op["fichiers"]:                                    # l'original ne part que si la copie est là et s'il n'a pas changé depuis
            src = os.path.join(ARRIVEE, x["rel"])
            if not os.path.lexists(src):
                continue
            if signature(os.lstat(src)) != x["sig"] or not os.path.isfile(x["dst"]) or os.lstat(x["dst"]).st_size != x["taille"]:
                op["reste"] = "L'original a changé après la copie : je l'ai laissé dans le dossier d'arrivée."
                continue
            os.unlink(src)
            coupure("retrait")
        d = os.path.dirname(op["fichiers"][0]["rel"])
        while d:                                                    # dossiers de saison vidés par ce rangement
            p = os.path.join(ARRIVEE, d)
            try:
                s = os.lstat(p)
                os.rmdir(p)
                op["dossiers_retires"].append({"rel": d, "mode": stat.S_IMODE(s.st_mode), "uid": s.st_uid, "gid": s.st_gid})
            except OSError:
                break
            d = os.path.dirname(d)
        op["etat"] = "fini"
        sauver(reg)
        tele(op, [op["video_arr"]], [])
        rescan(op)
        tracer(op, "range")
        log("rangé : %s -> %s" % (op["titre"], op["fichiers"][0]["dst"]))


def bloquer(reg, op, raison):
    op.update(etat="a-verifier", raison=raison)
    sauver(reg)
    log("À VÉRIFIER : %s : %s (rien n'a été supprimé)" % (op["titre"], raison))


def tele(op, nouveaux, anciens):
    """Une ligne dans la file existante (chemins Radarr/Sonarr) : kodi-biblio-file.py n'analysera que ce dossier."""
    neuf = not os.path.exists(FILE_KODI)
    with open(FILE_KODI, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": int(time.time()), "genre": op["genre"], "ev": "Arrivee", "tmdb": op["tmdb"], "dossier": op["dossier_arr"],
                            "nouveaux": nouveaux, "anciens": anciens, "upgrade": False}, ensure_ascii=False) + "\n")
    if neuf:
        os.chown(FILE_KODI, UID, GID)                               # la page (compte media) doit pouvoir y ajouter ses lignes


def rescan(op):
    """Option coupée par défaut : Radarr/Sonarr relisent le dossier du titre. Commande de lecture de dossier, pas une recherche.
    garder-les-deux-rescan-20261229 : RescanMovie ne connaît que « movieId » (un entier) ; avec « movieIds », Radarr relisait tous ses films."""
    if not RESCAN or not op["arr_id"]:
        return
    base, cle, corps = (RADARR, "RADARR_API_KEY", {"name": "RescanMovie", "movieId": op["arr_id"]}) if op["genre"] == "movie" else \
                       (SONARR, "SONARR_API_KEY", {"name": "RescanSeries", "seriesId": op["arr_id"]})
    try:
        urllib.request.urlopen(urllib.request.Request(base + "/command", json.dumps(corps).encode(), {"X-Api-Key": lc.env(cle) or "",
                                                                                                     "Content-Type": "application/json"}), timeout=60).close()
    except OSError as ex:
        log("relecture du dossier non demandée (%s) : %s" % (type(ex).__name__, op["titre"]))


def reprendre_interrompus(reg):
    for op in list(reg["ops"].values()):
        if op["etat"] == "copie":
            log("reprise : copie interrompue annulée (%s)" % op["titre"])
            defaire(op)
            del reg["ops"][op["id"]]
            sauver(reg)
        elif op["etat"] in ("verifie", "en-place"):
            log("reprise : %s" % op["titre"])
            terminer(reg, op)
        elif op["etat"] == "retour":
            log("reprise du retour : %s" % op["titre"])
            retourner(reg, op)


# --------------------------------------------------------------------------------------------------------------------------------- retour
def controle_retour(op):
    """Phrase d'empêchement, ou "" ; un fichier déjà revenu (retour interrompu) est accepté."""
    if not os.path.isdir(ARRIVEE) or os.path.islink(ARRIVEE):
        return "le dossier d'arrivée est absent"
    for x in op["fichiers"]:
        src = os.path.join(ARRIVEE, x["rel"])
        if os.path.lexists(src):
            if op["etat"] == "retour" and meme_fichier(src, x):
                continue
            return "un fichier occupe déjà sa place dans le dossier d'arrivée (%s)" % x["rel"]
        if not meme_fichier(x["dst"], x):
            return "le fichier de la médiathèque a été déplacé ou changé depuis (%s)" % os.path.basename(x["dst"])
        d = os.path.dirname(src)
        while not os.path.lexists(d):
            d = os.path.dirname(d)
        if os.path.realpath(d) != os.path.realpath(ARRIVEE) + d[len(ARRIVEE):] or not os.path.isdir(d):
            return "le dossier d'arrivée a changé (%s)" % d
    return ""


def retourner(reg, op):
    op["etat"] = "retour"
    sauver(reg)
    for d in reversed(op["dossiers_retires"]):
        p = os.path.join(ARRIVEE, d["rel"])
        if not os.path.isdir(p):
            os.mkdir(p)
            droits(p, d["mode"], d["uid"], d["gid"])
    for x in op["fichiers"]:
        src, tmp = os.path.join(ARRIVEE, x["rel"]), os.path.join(ARRIVEE, os.path.dirname(x["rel"]), ".%s.retour" % op["id"])
        if not os.path.lexists(src):
            creer_dossiers(os.path.dirname(src), [])
            if not meme_fichier(x["dst"], x):
                return bloquer(reg, op, "le fichier de la médiathèque a changé pendant le retour")
            if os.path.lexists(tmp):
                os.unlink(tmp)
            try:
                os.link(x["dst"], tmp, follow_symlinks=False)       # même disque : aucune copie
            except OSError:
                if copier(x["dst"], tmp) != x["sha256"]:
                    raise OSError("copie de retour différente")
            os.rename(tmp, src)
            fsync_dossier(os.path.dirname(src))
        coupure("retour")
        droits(src, x["mode"], x["uid"], x["gid"])
        os.utime(src, ns=(x["atime_ns"], x["mtime_ns"]))
        if os.path.lexists(x["dst"]):
            os.unlink(x["dst"])
    n = op["nfo"]
    if n and any(o is not op and o["etat"] == "fini" and (o["nfo"] or {}).get("dst") == n["dst"] for o in reg["ops"].values()):
        n = None                                                    # fiche de série partagée avec d'autres épisodes gardés à côté
    for n in (n, op.get("nfo_ep")):                                 # le NFO d'épisode n'appartient qu'à ce rangement
        if n and os.path.isfile(n["dst"]) and open(n["dst"], encoding="utf-8").read() == n["texte"]:
            os.unlink(n["dst"])
    for d in reversed(op["dossiers_crees"]):
        try:
            os.rmdir(d)
        except OSError:                                             # d'autres rangements y vivent : c'est leur retour qui le retirera
            autre = next((o for o in reg["ops"].values() if o is not op and o["etat"] == "fini" and dans(o["fichiers"][0]["dst"], d)), None)
            if autre and d not in autre["dossiers_crees"]:
                autre["dossiers_crees"] = sorted(autre["dossiers_crees"] + [d])
    x = op["fichiers"][0]
    reg["revenus"][x["rel"]] = [x["taille"], x["mtime_ns"]]         # sinon le prochain passage le rangerait aussitôt
    op.update(etat="revenu", revenu=lc.horodatage())
    sauver(reg)
    tele(op, [], [op["video_arr"]])
    rescan(op)
    tracer(op, "retour")
    log("revenu dans le dossier d'arrivée : %s" % x["rel"])


def faire_retour(reg, quoi):
    ops = sorted((o for o in reg["ops"].values() if o["etat"] in ("fini", "retour")), key=lambda o: (o["quand"], o["id"]), reverse=True)
    ops = ops[:1] if quoi == "dernier" else ops if quoi == "tout" else [o for o in ops if o["id"] == quoi]
    if not ops:
        log("retour : rien à défaire (%s)" % quoi)
        return 1
    ko = 0
    for op in ops:
        empeche = controle_retour(op)
        if empeche:
            log("RETOUR REFUSÉ : %s : %s" % (op["titre"], empeche))
            ko = 1
        elif APPLIQUER:
            retourner(reg, op)
        else:
            log("reviendrait : %s -> %s" % (op["fichiers"][0]["dst"], op["fichiers"][0]["rel"]))
    return ko


# ------------------------------------------------------------------------------------------------------------------------- état et passage
def fiche_page(rel, taille, phrase, m=None, titre=None, **plus):
    rel_propre = rel.encode("utf-8", "replace").decode()            # nom mal codé : affichable quand même
    d = {"id": identifiant(rel), "fichier": rel_propre, "titre": titre, "taille": taille, "phrase": phrase}
    if m:
        d["mesure"] = resume(m)
    return dict(d, **plus)


def resume(m):
    return {"image": "%d x %d%s" % (m["largeur"], m["hauteur"], ", " + m["hdr"] if m["hdr"] else ""), "duree_min": round(m["duree_s"] / 60),
            "son": ["%s (%s)" % (s["nom"], lc.LANGUES_CODES.get(s["langue"], s["langue"] if s["langue"] != "und" else "langue non indiquée")) for s in m["son"]],
            "langues": m["langues"], "sous_titres": m["sous_titres"]}


def publier(reg, etat, incident=""):
    ops = sorted(reg["ops"].values(), key=lambda o: o["quand"], reverse=True)
    ranges = [{"id": o["id"], "genre": o["genre"], "tmdb": o["tmdb"], "fichier": o["fichiers"][0]["rel"], "titre": o["titre"], "taille": o["fichiers"][0]["taille"], "quand": o["quand"],
               "version": o["version"], "mesure": resume(o["mesure"]), "chemin": o["video_arr"],
               "phrase": o.get("reste") or ("Rangé à côté de ta copie actuelle." if o["version"] == "disque" else "Rangé à côté de ta version actuelle (version %s)." % o["version"] if o["version"] else "Rangé dans la médiathèque.") + (
                   " À savoir : %s." % " ; ".join(o["mesure"]["a_savoir"]) if o["mesure"].get("a_savoir") else "")}
              for o in ops if o["etat"] == "fini"][:50]
    bloques = [fiche_page(o["fichiers"][0]["rel"], o["fichiers"][0]["taille"], "Rangement à vérifier : %s. Rien n'a été supprimé." % o["raison"], o["mesure"], o["titre"])
               for o in ops if o["etat"] == "a-verifier"]
    d = {"genere": time.strftime("%Y-%m-%dT%H:%M:%S"), "dossier": ARRIVEE, "incident": incident, "recus": etat["recus"], "ranges": ranges,
         "a_preciser": etat["a_preciser"] + bloques, "refuses": etat["refuses"], "ignores": etat["ignores"]}
    d["compte"] = {k: len(d[k]) for k in ("recus", "ranges", "a_preciser", "refuses", "ignores")}
    if APPLIQUER:
        ecrire_json(PAGE, d, media=True)
    return d


def francais(noms, base):
    """Sous-titres français rangés à côté de la vidéo « base » (fichier .fr.srt)."""
    return any(n.startswith(base + ".") and SOUS_TITRES.search(n) and re.search(r"\.(fr|fre|fra|french)(?=\.)", n[len(base):], re.I) for n in noms)


def rapport(texte):
    a, _, b = (texte or "").partition(":")
    return round(int(a) / int(b), 3) if a.isdigit() and b.isdigit() and int(b) else None


def faits_nouvelle(rel, st, c, m):
    d = os.path.dirname(os.path.join(ARRIVEE, rel))
    return {"largeur": m["largeur"], "hauteur": m["hauteur"], "rapport": rapport(m.get("affichage")) or (round(m["largeur"] / m["hauteur"], 3) if m["hauteur"] >= 700 else None),
            "plage": m["hdr"], "remux": est_remux(m, rel), "son": m["son"], "langues": m["langues"], "sous_titres": m["sous_titres"],
            "sous_titres_fr": bool({"fre", "fra"} & set(m["sous_titres"])) or francais(os.listdir(d), os.path.splitext(os.path.basename(rel))[0]),
            "taille": st.st_size, "duree_s": m["duree_s"], "edition": c.get("edition")}


def faits_actuelle(c):
    """Ce que Radarr ou Sonarr ont mesuré du fichier en place ; None s'il n'est pas connu d'eux (rien n'est deviné)."""
    if c["genre"] == "movie":
        x = c["fiche"].get("movieFile") or {}
    else:
        L = une_fois(("fichiers", c["fiche"]["id"], c["saison"]), lambda: sonarr("/episode?seriesId=%d&seasonNumber=%d&includeEpisodeFile=true" % (c["fiche"]["id"], c["saison"]))) or []
        n = {e["episodeNumber"] for e in c["eps"]}
        x = next((e["episodeFile"] for e in L if e.get("seasonNumber") == c["saison"] and e.get("episodeNumber") in n and e.get("episodeFile")), {})
    mi = x.get("mediaInfo") or {}
    t = re.fullmatch(r"(\d+)x(\d+)", mi.get("resolution") or "")
    if not t:
        return None
    l, h = int(t.group(1)), int(t.group(2))
    langues = [y for y in (mi.get("audioLanguages") or "").split("/") if y]
    pistes = mi.get("audioStreams") or [{"codec": mi.get("audioCodec"), "channels": mi.get("audioChannels"), "language": (langues or ["und"])[0]}]
    canaux = lambda n: "%.1f" % float(n) if n else ""
    st, noms, duree = {y for y in (mi.get("subtitles") or "").split("/") if y}, [], 0
    try:
        noms = os.listdir(os.path.dirname(chemin_reel(x["path"])))
    except (OSError, KeyError, Doute):
        pass
    for y in (mi.get("runTime") or "").split(":"):
        duree = duree * 60 + (float(y) if re.fullmatch(r"[\d.]+", y) else 0)
    q = (x.get("quality") or {}).get("quality") or {}
    return {"largeur": l, "hauteur": h, "rapport": round(l / h, 3) if h >= 700 or l not in (352, 480, 544, 704, 720) else None,      # DVD : pixels pas carrés
            "plage": (mi.get("videoDynamicRangeType") or "").replace("HDR10Plus", "HDR10+"),
            "remux": q.get("modifier") == "remux" or "remux" in (q.get("name") or "").lower() or "raw" in (q.get("source") or "").lower(),
            "son": [{"nom": ("%s %s" % (p.get("codec") or "?", canaux(p.get("channels")))).strip(), "langue": p.get("language") or "und"} for p in pistes],
            "langues": sorted(set(langues)), "sous_titres": sorted(st),
            "sous_titres_fr": bool({"fre", "fra"} & st) or francais(noms, os.path.splitext(os.path.basename(x.get("path") or ""))[0]),
            "taille": x.get("size") or 0, "duree_s": int(duree), "edition": edition((x.get("edition") or "") + " " + os.path.basename(x.get("relativePath") or ""))}


def format_origine(c):
    """Format d'image d'origine d'un animé (config/qualite/animes-format-origine.json), seulement s'il est établi."""
    if c["genre"] != "tv":
        return None
    try:
        sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "qualite"))
        import image_origine
        f = image_origine.origine_sure(c["fiche"]["id"], c["eps"][0].get("absoluteEpisodeNumber"))["format"]      # sans numéro absolu, ne rien affirmer
        return f if f in ("4:3", "16:9") else None
    except Exception:
        return None


def comparer(rel, st, c, m):
    """Les deux copies côte à côte, en faits bruts : la page les met en mots et conseille."""
    f = c["fiche"]
    try:
        actuelle = faits_actuelle(c)
    except (Attente, TypeError, ValueError) as ex:
        log("copie actuelle non lue (%s) : %s" % (type(ex).__name__, c["titre"]))
        actuelle = None
    return {"actuelle": actuelle, "nouvelle": faits_nouvelle(rel, st, c, m), "anime": f.get("seriesType") == "anime" or "Animation" in (f.get("genres") or []),
            "origine": format_origine(c)}


def titre_page(c):
    """Ce que la page doit savoir du titre pour regrouper une saison et ouvrir la fiche."""
    f = c["fiche"]
    d = {"genre": c["genre"], "tmdb": f.get("tmdbId")}
    return dict(d, serie=f["title"], arr=f["id"], saison=c["saison"], num=c["num"]) if c["genre"] == "tv" else d


def rattacher(reg):
    """Liste des secondes copies pour « Tes versions » (versions-rattacher.py). Un ennui ici n'empêche jamais un rangement."""
    try:
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "versions-rattacher.py")
        spec = importlib.util.spec_from_file_location("versions_rattacher", p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m.passer(sys.modules[__name__], reg)
    except Exception as ex:
        log("liste des secondes copies non refaite (%s : %s)" % (type(ex).__name__, str(ex)[:200]))


def mesure_gardee(reg, rel, st):
    """Mesure du fichier, gardée tant qu'il ne change pas (un refus aussi) : pas de nouvelle sonde à chaque passage."""
    c = reg["mesures"].get(rel)
    if not c or c["sig"] != signature(st):
        try:
            c = {"sig": signature(st), "mesure": mesurer(rel, st.st_size)}
        except Refus as ex:
            c = {"sig": signature(st), "refus": str(ex)}
        except OSError as ex:
            raise Attente("Le fichier ne se lit pas pour l'instant : je réessaierai.") from ex
        reg["mesures"][rel] = c
    if "refus" in c:
        raise Refus(c["refus"])
    return c["mesure"]


def voulue(rel, st, garder, version):
    """Version demandée pour ce fichier : celle de la commande, sinon « disque » si la page a dit « garder les deux » (même voie)."""
    return version if identifiant(rel) == garder else "disque" if decision(rel, st) == "garder" else None


def passage(reg, garder=None, version=None, reprendre=None):
    videos, refuses, ignores = parcourir()
    etat = {"recus": [], "a_preciser": [], "refuses": [fiche_page(r, 0, p) for r, p in refuses], "ignores": [x.encode("utf-8", "replace").decode() for x in ignores[:200]]}
    reg["mesures"] = {r: c for r, c in reg["mesures"].items() if r in {v[0] for v in videos}}
    reg["revenus"] = {r: s for r, s in reg["revenus"].items() if any(r == v and s == [st.st_size, st.st_mtime_ns] and identifiant(r) != reprendre for v, st in videos)}
    cibles, qui = {}, {}
    for rel, _ in videos:                                           # reconnaissance de tout le lot d'abord : deux fichiers pour un même titre se voient
        try:
            cibles[rel] = reconnaitre(rel)
            for c in cibles[rel]["cles"]:
                qui.setdefault(c, []).append(rel)
        except (Doute, Attente) as ex:
            cibles[rel] = ex
    a_faire, avis = [], lire_identification()
    for rel, st in videos:
        vu = (avis or {}).get(cle_fichier(st)) or {}
        c = cibles[rel]
        titre, m = (c["titre"] if isinstance(c, dict) else None), None
        plus = titre_page(c) if isinstance(c, dict) else {}
        ident = identifiant(rel)
        try:
            if not stable(st):
                raise Attente("Copie en cours : j'attends qu'elle soit finie.")
            m = mesure_gardee(reg, rel, st)
            if avis is not None and not vu.get("controle_fait") and rel not in reg["revenus"]:
                raise Attente("Contrôle du fichier en cours : rangement au prochain passage.")
            if isinstance(c, Doute) and vu.get("phrase") and vu.get("rel") == rel and rel not in reg["revenus"]:
                raise Doute(vu["phrase"])
            if isinstance(c, Exception):
                raise c
            if rel in reg["revenus"]:
                raise Doute("Revenu ici à ta demande : je n'y touche plus sans ton accord.")
            memes = sorted({r for k in c["cles"] for r in qui[k]} - {rel})
            if memes:
                raise Doute("Plusieurs fichiers correspondent à « %s » (%s) : garde le bon." % (titre, ", ".join(os.path.basename(x) for x in memes[:3])))
            if ident != garder and decision(rel, st) == "laisser":
                raise Choix("Tu l'as laissé de côté : ce fichier reste dans le dossier d'arrivée, rien n'a changé.", ["garder-les-deux", "retirer"])
            preparer(rel, st, c, m, voulue(rel, st, garder, version))
            if vu.get("controle"):
                m = dict(m, a_savoir=vu["controle"])
            a_faire.append((rel, st, c, m))
            etat["recus"].append(fiche_page(rel, st.st_size, "Contrôlé, prêt à être rangé.", m, titre, **plus))
        except Attente as ex:
            etat["recus"].append(fiche_page(rel, st.st_size, str(ex), m, titre, **plus))
        except Doute as ex:
            if isinstance(ex, Choix):
                plus = dict(plus, choix=ex.choix, comparaison=comparer(rel, st, c, m))
            etat["a_preciser"].append(fiche_page(rel, st.st_size, str(ex), m, titre, **plus))
        except Refus as ex:
            etat["refuses"].append(fiche_page(rel, st.st_size, str(ex), m, titre))
    sauver(reg)
    if garder and garder not in {identifiant(v[0]) for v in videos}:
        log("aucun fichier en attente ne porte l'identifiant %s" % garder)
        return etat, 1
    publier(reg, etat)
    for rel, st, c, m in a_faire:
        ici = next(x for x in etat["recus"] if x["fichier"] == rel)
        try:
            if identifiant(rel) != garder and decision(rel, st) == "laisser":
                raise Doute("Tu l'as laissé de côté : ce fichier reste dans le dossier d'arrivée, rien n'a changé.")
            op = preparer(rel, st, c, m, voulue(rel, st, garder, version))      # place et présence relues juste avant
            if not APPLIQUER:
                log("rangerait : %s -> %s (%s)" % (rel, op["fichiers"][0]["dst"], go(op["fichiers"][0]["taille"])))
                continue
            ici["phrase"] = "Rangement en cours."
            publier(reg, etat)
            ranger(reg, op)
            etat["recus"].remove(ici)
        except (Attente, FileNotFoundError) as ex:
            ici["phrase"] = str(ex) if isinstance(ex, Attente) else "Le fichier a disparu du dossier d'arrivée."
        except Doute as ex:
            etat["recus"].remove(ici)
            etat["a_preciser"].append(dict(ici, phrase=str(ex), **({"choix": ex.choix, "comparaison": comparer(rel, st, c, m)} if isinstance(ex, Choix) else {})))
        publier(reg, etat)
    return etat, 0


def montages_ok():
    return not MONTAGES or (os.path.ismount(POOL) and os.path.ismount(os.path.dirname(TRIDENT_SERIES)))


def valeur(a, option):
    i = a.index(option) + 1 if option in a else 0
    if option in a and (i >= len(a) or a[i].startswith("--")):
        print("valeur manquante après %s" % option)
        sys.exit(2)
    return a[i] if i else None


def main(a):
    global APPLIQUER
    verrous.sigterm()
    if "--etat" in a:
        r = lire_registre()
        for o in sorted(r["ops"].values(), key=lambda o: o["quand"]):
            print("%s  %-10s  %s -> %s" % (o["id"], o["etat"], o["titre"], o["fichiers"][0]["dst"]))
        return 0
    retour, garder, reprendre, version = (valeur(a, x) for x in ("--retour", "--garder-les-deux", "--reprendre", "--version"))
    connus = {"--simuler", "--appliquer", "--retour", "--garder-les-deux", "--reprendre", "--version", retour, garder, reprendre, version}
    if set(a) - connus or ("--simuler" in a) == ("--appliquer" in a) and not (retour and "--appliquer" not in a) or version and not garder:
        print(__doc__)
        return 2
    version = version or ("disque" if garder else None)
    if version and version not in VERSIONS:
        print("version inconnue : %s (choix : %s)" % (version, ", ".join(VERSIONS)))
        return 2
    APPLIQUER = "--simuler" not in a
    if not montages_ok():
        log("disque absent : rien n'est fait")
        return 0
    verrou = None
    if APPLIQUER:
        os.makedirs(DONNEES, mode=0o700, exist_ok=True)
        verrou = open(DONNEES + "/.verrou", "a")
        try:
            fcntl.flock(verrou, fcntl.LOCK_EX | (0 if retour or garder or reprendre else fcntl.LOCK_NB))
        except BlockingIOError:
            print("un rangement est déjà en cours")
            return 0
    try:
        reg = lire_registre()
    except (OSError, ValueError) as ex:
        print("registre illisible (%s) : arrêt, rien n'est fait : %s" % (ex, REGISTRE), file=sys.stderr)
        return 1
    if APPLIQUER:
        reprendre_interrompus(reg)
    if retour:
        code = faire_retour(reg, retour)
        if APPLIQUER:                                               # la page voit le retour tout de suite ; aucun rangement ici
            try:
                avant = json.load(open(PAGE, encoding="utf-8"))
            except (OSError, ValueError):
                avant = {}
            etat = {k: [x for x in avant.get(k) or [] if k == "ignores" or x["fichier"] not in reg["revenus"]
                        and not x["phrase"].startswith("Rangement à vérifier")] for k in ("recus", "a_preciser", "refuses", "ignores")}
            etat["a_preciser"] += [fiche_page(r, s[0], "Revenu ici à ta demande : je n'y touche plus sans ton accord.") for r, s in reg["revenus"].items()]
            publier(reg, etat)
            rattacher(reg)
        return code
    if not os.path.isdir(ARRIVEE):
        log("dossier d'arrivée absent (%s) : rien à ranger" % ARRIVEE)
    try:
        etat, code = passage(reg, garder, version, reprendre)
    except Refus as ex:
        log(str(ex))
        publier(reg, {"recus": [], "a_preciser": [], "refuses": [], "ignores": []}, str(ex))
        return 1
    d = publier(reg, etat)
    if APPLIQUER:
        rattacher(reg)
    for k, nom in (("recus", "reçu"), ("a_preciser", "à préciser"), ("refuses", "refusé")):
        for x in d[k]:
            print("%s [%s] : %s : %s" % (nom, x["id"], x["fichier"], x["phrase"]))
    print("bilan : " + ", ".join("%s %d" % (k.replace("_", " "), v) for k, v in d["compte"].items()))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
