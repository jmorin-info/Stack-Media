#!/usr/bin/env python3
"""integrite-biblio.py : contrôle d'intégrité de la bibliothèque, la nuit, à faible priorité (collections-20261219, demande de jmorin).

Ce qui est contrôlé, fichier par fichier (films Radarr, épisodes Sonarr ; SEULEMENT les dossiers Films et Séries : pool WD
/srv/media/library/{movies,tv}, Trident /srv/media/trident/{Films,Séries} ; « Dossier privé 1 », « Photos » et le reste du Trident ne
sont JAMAIS lus) :
  1. lisible : lien AllDebrid cassé (cible absente du montage), lecture brute de 2 Mio en début, milieu et fin (erreur d'E/S),
     ffprobe (conteneur illisible), démultiplexage des 20 dernières secondes (fichier tronqué) ;
  2. durée : durée réelle (ffprobe) comparée à la durée TMDb (Radarr/Sonarr) : mauvaise version, coupe, fichier incomplet ;
  3. langues, selon les règles de jmorin : prise de vues réelles = VO + sous-titres FR ; film français = VF ; animé japonais =
     japonais + sous-titres FR ; dessin animé = MULTi (VF + VO). Pistes lues dans le fichier ; sous-titres intégrés ou externes (.fr.srt…) ;
  4. sous-titres externes FR suspects de désynchronisation (dernier sous-titre après la fin de la vidéo, ou très tôt, ou rapport de
     cadence 25/23,976) : la correction passe par la synchronisation de Bazarr (scripts/bazarr-synchro.py) ;
  5. doublons de versions : plusieurs vidéos pour le même film ou le même épisode dans un dossier, fiche Kodi en double.
  6. (22/12/2026, accord de jmorin) vidéos RÉELLES de Films/ et Séries/ du Trident que ni Radarr ni Sonarr ne gèrent (Films/Tri,
     Documentaires, Animation…, ISO et liens exclus ; clé h:<chemin>) : lisibilité seulement (points 1), sans règle de durée ni de langue ;
     un fichier que ffprobe ouvre mais sans durée ou sans piste vidéo est classé « Fichier illisible » (tous types).
AUCUNE correction automatique : rien n'est supprimé, remplacé ni renommé. Le rapport propose (⬆ Meilleure qualité = audit qualité et ses
plafonds ; Bazarr ; tri manuel des doublons).

Garde-fous de charge : nice 19 + ionice idle (unité), CPU seulement (ffprobe/ffmpeg dans le conteneur media-dovi:1 sans réseau,
--cpus 1, aucun périphérique /dev/dri transmis, aucun -hwaccel : jamais le GPU) ; débit de lecture plafonné (INTEGRITE_DEBIT_MO, 12 Mo/s) ;
fenêtre 01:15 -> INTEGRITE_FIN (05:45) ; PAUSE dès qu'une lecture est en cours sur la box (état du journal de visionnage, relu toutes les
20 s, sans interroger la box) puis reprise ; montage AllDebrid mort = nuit reportée (pas de faux « liens cassés »).
Progression étalée sur plusieurs nuits avec reprise (config/integrite/etat.json, écriture atomique) : d'abord les fichiers jamais vus ou
modifiés, puis les plus anciens contrôles (au-delà de 60 jours).
Rapport : config/demandes/data/integrite/rapport.json (onglet Bilan, « Santé des fichiers ») ; UN seul ntfy récapitulatif par nuit,
seulement s'il y a du nouveau.

usage : python3 -I integrite-biblio.py --simuler [--n N] [--titre MOT]   contrôle N fichiers (3), affiche, n'écrit rien, pas de ntfy
        python3 -I integrite-biblio.py --appliquer                       passe de nuit (minuteur media-integrite.timer)
        python3 -I integrite-biblio.py --rapport                         réécrit le rapport depuis l'état et affiche le résumé
        python3 -I integrite-biblio.py --retour                          arrête le minuteur, met l'état et le rapport de côté
        python3 -I integrite-biblio.py --requalifier --simuler|--appliquer|--retour   recontrôle de jour des seuls fichiers signalés
                                                                         (sante-fichiers-20261224 : nouvelles règles, niveaux « à traiter » / « information »)
"""
import datetime, json, os, re, signal, subprocess, sys, tempfile, time, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc
PILE = "/srv/media-stack"
ETAT = PILE + "/config/integrite/etat.json"
RAPPORT = PILE + "/config/demandes/data/integrite/rapport.json"
VISION = PILE + "/config/demandes/data/visionnage/etat.json"
RELEVE = PILE + "/config/demandes/data/biblio-releve.json"
PISTES = PILE + "/config/demandes/data/pistes-audio.json"
JOURNAL = PILE + "/sauvegardes/integrite/journal.log"
IMAGE = "media-dovi:1"
PUID, PGID = "985", "966"
MEDIA_UID, MEDIA_GID = 985, 966
DEBIT = float(os.environ.get("INTEGRITE_DEBIT_MO", "12")) * 1e6
FIN = os.environ.get("INTEGRITE_FIN", "05:45")
GO_MAX = float(os.environ.get("INTEGRITE_GO_MAX", "25"))      # revue-pm M-16 : plafond de lecture par nuit (Go), quel que soit le débit autorisé
RECONTROLE_J = 60
ECHANTILLON = 2 * 1024 * 1024
RACINES = [("/data/library/movies/", "/srv/media/library/movies/"), ("/data/library/tv/", "/srv/media/library/tv/"),
           ("/data/trident/films/", "/srv/media/trident/Films/"), ("/data/trident/series/", "/srv/media/trident/Séries/")]
# sante-fichiers-20261224 : « .. » seulement comme composant de chemin (remontée de dossier) ; avant, tout « ... » d'un titre
# (« Naruto S04E14 - Ino, Shika, Chô... ») mettait le fichier hors périmètre pour toujours (les 3 fichiers jamais contrôlés).
INTERDITS = re.compile(r"dossier priv|/photos/|\$recycle|system volume|lost\+found|/\.corbeille|(^|/)\.\.(/|$)", re.I)
DEBRID_HOTE, DEBRID_CONT = "/srv/media/debrid/", "/mnt/debrid/"
VIDEO = re.compile(r"\.(mkv|mp4|avi|m2ts|ts|m4v|mov|wmv|mpg|mpeg|divx|webm|iso)$", re.I)
EXTRAS = re.compile(r"(^|[ ._\-\[(])(sample|trailer|bande[- ]annonce|featurette|extras?|bonus|behind the scenes)([ ._\-\])]|$)", re.I)
FR = {"fre", "fra", "fr", "french"}
L2 = {"english": "eng", "french": "fre", "japanese": "jpn", "korean": "kor", "german": "ger", "spanish": "spa", "italian": "ita",
      "chinese": "chi", "mandarin": "chi", "cantonese": "chi", "danish": "dan", "swedish": "swe", "norwegian": "nor", "russian": "rus",
      "portuguese": "por", "hindi": "hin", "dutch": "dut", "polish": "pol", "turkish": "tur", "thai": "tha"}
LNORM = {"fra": "fre", "fr": "fre", "en": "eng", "ja": "jpn", "deu": "ger", "de": "ger", "es": "spa", "it": "ita", "zho": "chi", "ko": "kor",
         "sp": "spa", "unk": "und", "unknown": "und", "mis": "und", "zxx": "und", "": "und"}      # sante-fichiers-20261224 : « sp  », « unk »
EN = {"eng", "en", "english"}
# sante-fichiers-20261224 : genres TMDb des contenus familiaux (profil Enfants : VF voulue, la VO n'y est qu'un plus)
FAMILLE = {"family", "children", "kids"}
EXCEPTIONS = PILE + "/config/integrite/exceptions.json"   # faux positifs vérifiés à la main : {cle: {cat: raison}}
SEUIL_FIN_ST = 30          # s : dernier sous-titre au-delà de la fin de la vidéo
CAT = {"lien-casse": ("Lien AllDebrid cassé", 1), "illisible": ("Fichier illisible", 1), "tronque": ("Fichier tronqué", 1),
       "duree": ("Durée incohérente avec TMDb", 2), "audio": ("Piste audio manquante", 2), "sous-titres": ("Sous-titres FR manquants", 3),
       "desynchro": ("Sous-titres peut-être désynchronisés", 3), "doublon": ("Doublon de versions", 3)}
ARRET = {"v": False}


def log(m):
    ligne = "%s %s" % (time.strftime("%F %T"), m)
    print(ligne, flush=True)
    if not SIMULER["v"]:
        os.makedirs(os.path.dirname(JOURNAL), exist_ok=True)
        try:        # revue-pm M-16 : rotation du journal (1 Mo, 3 anciens gardés)
            if os.path.getsize(JOURNAL) > 1024 * 1024:
                for i in (2, 1, 0):
                    src = JOURNAL + (".%d" % i if i else "")
                    if os.path.exists(src):
                        os.replace(src, "%s.%d" % (JOURNAL, i + 1))
        except OSError:
            pass
        with open(JOURNAL, "a", encoding="utf-8") as f:
            f.write(ligne + "\n")


SIMULER = {"v": False}


def sec(cle, fichier="apps.env"):
    return lc.env(cle, fichiers=(fichier,))   # lib_commun (audit 22/12, migration progressive)


def lire_json(p, defaut):
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, type(defaut)) else defaut
    except (OSError, ValueError):
        return defaut


def ecrire_json(p, d, media=False):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".%s." % os.path.basename(p), dir=os.path.dirname(p))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        if media:
            try:
                os.chown(tmp, MEDIA_UID, MEDIA_GID)
                os.chown(os.path.dirname(p), MEDIA_UID, MEDIA_GID)
            except OSError:
                pass
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def arr(service, chemin):
    port, cle = (7878, "RADARR_API_KEY") if service == "radarr" else (8989, "SONARR_API_KEY")
    req = urllib.request.Request("http://127.0.0.1:%d/api/v3/%s" % (port, chemin), headers={"X-Api-Key": sec(cle)})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def vers_hote(p):
    for a, h in RACINES:
        if (p or "").startswith(a):
            return h + p[len(a):]
    return None


def admis(hote):
    return bool(hote) and not INTERDITS.search(hote) and any(hote.startswith(h) for _, h in RACINES)


# ---------------------------------------------------------------- charge : débit, fenêtre, lecture en cours sur la box
class Debit:
    def __init__(self):
        self.t0, self.octets, self.total = time.time(), 0, 0

    def compter(self, n):
        self.octets += n
        self.total += n
        attente = self.octets / DEBIT - (time.time() - self.t0)
        if attente > 0:
            time.sleep(min(attente, 30))
        if time.time() - self.t0 > 60:
            self.t0, self.octets = time.time(), 0


def fin_fenetre():
    h, m = (int(x) for x in FIN.split(":"))
    n = datetime.datetime.now()
    f = n.replace(hour=h, minute=m, second=0, microsecond=0)
    if f < n - datetime.timedelta(hours=12):
        f += datetime.timedelta(days=1)
    return f.timestamp()


def lecture_en_cours():
    """Lit l'état du journal de visionnage (mis à jour chaque minute) : aucune requête vers la box d'ici.
    État trop vieux (minuteur arrêté) : on considère qu'on ne sait pas -> prudence = pause si le dernier état connu était une lecture."""
    e = lire_json(VISION, {}).get("lecture") or {}
    if not e:
        return False
    if time.time() - (e.get("maj") or 0) > 3 * 3600:      # journal arrêté depuis longtemps : l'information ne vaut plus rien
        return False
    return bool(e.get("en_cours")) and not e.get("pause")      # 22/12 : une vidéo laissée en pause ne bloque plus la nuit (0 fichier le 22/12)


def attendre_box(fin):
    """Pause tant qu'une lecture est en cours ; False si la fenêtre se termine pendant l'attente."""
    signale = False
    while lecture_en_cours():
        if not signale:
            log("lecture en cours sur la box : contrôle en pause (aucune lecture de fichier)")
            signale = True
        if time.time() > fin or ARRET["v"]:
            return False
        time.sleep(20)
    if signale:
        log("lecture terminée : reprise du contrôle")
    return True


def montage_vivant():
    try:
        return bool(os.listdir(DEBRID_HOTE + "alldebrid/__all__"))
    except OSError:
        return False


# ---------------------------------------------------------------- contrôles d'un fichier
SCRIPT = r'''F="$1"
ffprobe -v error -show_entries format=duration,size,bit_rate,format_name:stream=index,codec_type,codec_name,channels,profile:stream_tags=language,title:stream_disposition=forced,default -of json "$F" 2>/tmp/e || { echo "ERREUR_PROBE"; head -c 300 /tmp/e; exit 0; }
echo "=====FIN"
ffmpeg -nostdin -v error -sseof -20 -i "$F" -t 4 -map 0:v:0? -map 0:a:0? -c copy -f null - 2>&1 | head -c 400
echo "=====CODE $?"
'''


COURANT = {"nom": None}


def tuer_conteneur():
    if COURANT["nom"]:
        subprocess.run(["docker", "rm", "-f", COURANT["nom"]], capture_output=True, timeout=30)


def sonder(chemin_arr):
    COURANT["nom"] = "media-integrite-%d-%d" % (os.getpid(), int(time.time() * 1000) % 100000)
    cmd = ["timeout", "180", "docker", "run", "--rm", "--init", "--name", COURANT["nom"], "--network", "none", "--user", "%s:%s" % (PUID, PGID), "--cap-drop", "ALL",
           "--security-opt", "no-new-privileges", "--read-only", "--tmpfs", "/tmp:size=16m", "--memory", "512m", "--cpus", "1",
           "--cpu-shares", "64", "--blkio-weight", "10", "--pids-limit", "64",
           "-v", "/srv/media/library:/data/library:ro,rslave", "-v", "/srv/media/debrid:/mnt/debrid:ro,rslave",
           "-v", "/srv/media/trident/Films:/data/trident/films:ro", "-v", "/srv/media/trident/Séries:/data/trident/series:ro",
           "--entrypoint", "sh", IMAGE, "-c", SCRIPT, "sh", chemin_arr]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=200)
    except subprocess.TimeoutExpired:
        tuer_conteneur()
        return None, "délai dépassé (lecture bloquée)"
    finally:
        if ARRET["v"]:
            tuer_conteneur()
    COURANT["nom"] = None
    out = p.stdout
    if out.startswith("ERREUR_PROBE") or "=====FIN" not in out:
        return None, (out.replace("ERREUR_PROBE", "").strip() or p.stderr.strip() or "ffprobe sans sortie")[:200]
    tete, _, queue = out.partition("=====FIN")
    try:
        probe = json.loads(tete)
    except ValueError:
        return None, "sortie ffprobe illisible"
    fin_txt = queue.split("=====CODE")[0].strip()
    return probe, fin_txt


def lire_echantillons(hote, taille, debit):
    """Lecture brute (sans décodage) de 2 Mio en début, milieu et fin. -> None ou texte d'erreur."""
    try:
        fd = os.open(hote, os.O_RDONLY)
    except OSError as e:
        return "ouverture impossible (%s)" % (e.strerror or type(e).__name__)
    try:
        for nom, pos in (("début", 0), ("milieu", max(0, taille // 2 - ECHANTILLON // 2)), ("fin", max(0, taille - ECHANTILLON))):
            lu, reste = 0, min(ECHANTILLON, max(0, taille - pos))
            while reste > 0:
                b = os.pread(fd, min(reste, 512 * 1024), pos + lu)
                if not b:
                    return "lecture impossible en %s : fin de fichier prématurée" % nom
                lu += len(b)
                reste -= len(b)
                debit.compter(len(b))
    except OSError as e:
        return "erreur de lecture (%s)" % (e.strerror or type(e).__name__)
    finally:
        os.close(fd)
    return None


def langue(x):
    l = str(((x.get("tags") or {}).get("language")) or "und").strip().lower()
    return LNORM.get(l, l)


def regle_titre(t):
    """Règle de langue de la maison : (règle, langue VO 3 lettres)."""
    vo = L2.get(((t.get("originalLanguage") or {}).get("name") or "").lower(), "")
    g = {x.lower() for x in t.get("genres") or []}
    anim = "animation" in g or t.get("seriesType") == "anime"
    if anim and (vo == "jpn" or t.get("seriesType") == "anime"):
        return "anime", "jpn"
    if anim:
        return "dessin-anime", vo or "eng"
    if vo == "fre":
        return "francais", "fre"
    return "vo", vo


# (24/12, sante-fichiers) sous-titres TEXTE intégrés sans étiquette de langue : langue reconnue par le contenu (court échantillon de la
# piste, mots les plus fréquents de chaque langue, hors ligne). Pistes image (PGS, VobSub, DVB) : non lues, restent « inconnue ».
ST_TEXTE = {"subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text"}
MOTS = {
    "eng": set("the you to and is it that of what i a in this me my we be have don't i'm it's your are not was for he with on do know can".split()),
    "fre": set("le la les de des et est je tu vous il que qui pas ne un une ce c'est on mais pour avec dans du au j'ai suis n'est moi toi".split()),
    "spa": set("el la los las de que y es no en un una por con para lo se qué estoy tú yo pero muy".split()),
    "ger": set("der die das und ist ich du nicht ein eine zu es was wir sie mit auf den dem ja mir".split()),
}


def langue_texte(txt):
    """Langue d'un extrait de sous-titres (texte brut ou SRT/ASS) -> code 3 lettres ou None si trop court ou indécis."""
    txt = re.sub(r"\{[^}]*\}|<[^>]+>|\\N", " ", txt or "")
    txt = re.sub(r"^\d+$|^\d\d:\d\d:\d\d[,.]\d+ --> .*$|^Dialogue:[^,]*(,[^,]*){8},", " ", txt, flags=re.M)
    mots = re.findall(r"[a-zà-ÿ']+", txt.lower().replace("\u2019", "'"))
    if len(mots) < 30:
        return None
    score = {l: sum(1 for m in mots if m in s) for l, s in MOTS.items()}
    l1, l2 = sorted(score, key=score.get, reverse=True)[:2]
    if score[l1] < 0.12 * len(mots) or score[l1] < 2 * max(score[l2], 1):
        return None
    return l1


ECHANTILLON_ST = r'''F="$1"; I="$2"
ffmpeg -nostdin -v error -ss 60 -i "$F" -t 420 -map 0:$I -c:s srt -f srt - 2>/dev/null | head -c 20000
'''


def deviner_st(chemin_arr, probe):
    """Ajoute « _langue_devinee » aux pistes de sous-titres texte sans étiquette (court échantillon lu dans le même conteneur sans réseau)."""
    for s in probe.get("streams") or []:
        if s.get("codec_type") != "subtitle" or langue(s) not in ("und", "") or str(s.get("codec_name") or "").lower() not in ST_TEXTE:
            continue
        cmd = ["timeout", "120", "docker", "run", "--rm", "--network", "none", "--user", "%s:%s" % (PUID, PGID), "--cap-drop", "ALL",
               "--security-opt", "no-new-privileges", "--read-only", "--tmpfs", "/tmp:size=16m", "--memory", "256m", "--cpus", "1",
               "--cpu-shares", "64", "--blkio-weight", "10", "--pids-limit", "64",
               "-v", "/srv/media/library:/data/library:ro,rslave", "-v", "/srv/media/debrid:/mnt/debrid:ro,rslave",
               "-v", "/srv/media/trident/Films:/data/trident/films:ro", "-v", "/srv/media/trident/Séries:/data/trident/series:ro",
               "--entrypoint", "sh", IMAGE, "-c", ECHANTILLON_ST, "sh", chemin_arr, str(s.get("index"))]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=140, errors="replace")
            l = langue_texte(p.stdout)
        except subprocess.TimeoutExpired:
            l = None
        if l:
            s["_langue_devinee"] = l


def sous_titres_externes(hote):
    d, base = os.path.dirname(hote), os.path.splitext(os.path.basename(hote))[0]
    out = []
    try:
        for n in os.listdir(d):
            if n.startswith(base) and n != os.path.basename(hote) and re.search(r"\.(srt|ass|ssa|sub|sup|vtt)$", n, re.I):
                parts = n[len(base):].lower().split(".")
                out.append({"nom": n, "fr": bool(set(parts) & FR or any(p.startswith("fr") for p in parts if len(p) <= 6)),
                            "en": bool(set(parts) & EN), "force": "forced" in parts or "force" in parts,
                            "genere": "ia" in parts})          # (24/12) <vidéo>.ia.fr.srt : sous-titres générés (sous-titres-ia-20261224)
    except OSError:
        pass
    return out


def fin_srt(chemin):
    """Instant de fin du dernier sous-titre (s) d'un .srt, ou None."""
    try:
        with open(chemin, "rb") as f:
            f.seek(0, 2)
            n = f.tell()
            f.seek(max(0, n - 65536))
            txt = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    m = re.findall(r"(\d+):(\d\d):(\d\d)[,.](\d+)\s*-->\s*(\d+):(\d\d):(\d\d)[,.](\d+)", txt)
    if not m:
        return None
    h, mi, s, ms = m[-1][4:]
    return int(h) * 3600 + int(mi) * 60 + int(s) + int(ms[:3].ljust(3, "0")) / 1000


def hm(sec_):
    sec_ = int(sec_ or 0)
    return "%d h %02d" % (sec_ // 3600, sec_ % 3600 // 60) if sec_ >= 3600 else "%d min" % (sec_ // 60)


def hms(sec_):
    """(24/12) 1:42:05 / 41:32 : la minute entière de hm() cachait des écarts de 30 s à 1 min 59."""
    sec_ = int(sec_ or 0)
    return "%d:%02d:%02d" % (sec_ // 3600, sec_ % 3600 // 60, sec_ % 60) if sec_ >= 3600 else "%d:%02d" % (sec_ // 60, sec_ % 60)


def controler(x, debit):
    """x : {cle, type, chemin (Arr), taille, titre, titre_arr (dict Radarr/Sonarr), runtime_min}. -> liste de problèmes [{cat, texte, proposition}]."""
    hote = vers_hote(x["chemin"])
    if not admis(hote):
        return [], "hors périmètre"
    # 1a. lien AllDebrid
    try:
        lien = os.path.islink(hote)
        cible = os.readlink(hote) if lien else None
    except OSError as e:
        return [{"cat": "illisible", "texte": "fichier inaccessible (%s)" % (e.strerror or type(e).__name__)}], None
    reel = hote
    if lien and cible.startswith(DEBRID_CONT):
        reel = DEBRID_HOTE + cible[len(DEBRID_CONT):]          # la cible est un chemin du conteneur : sa place sur la station
        if not os.path.exists(reel):
            return [{"cat": "lien-casse", "texte": "le lien pointe vers un fichier qui n'existe plus chez AllDebrid",
                     "proposition": "⬆ Meilleure qualité (ou Relancer) depuis la fiche : l'audit qualité retrouvera une version en cache"}], None
    elif lien and not os.path.exists(hote):
        return [{"cat": "lien-casse", "texte": "lien symbolique cassé (%s)" % cible[:80]}], None
    try:
        taille = os.stat(reel).st_size
    except OSError as e:
        return [{"cat": "illisible", "texte": "fichier inaccessible (%s)" % (e.strerror or type(e).__name__)}], None
    # 1b. lecture brute
    err = lire_echantillons(reel, taille, debit)
    if err:
        return [{"cat": "illisible", "texte": err, "proposition": "fichier hors Radarr/Sonarr : à remplacer à la main" if x["type"] == "hors"
                 else "⬆ Meilleure qualité depuis la fiche (remplacement par l'audit qualité, dans ses plafonds)"}], None
    # 1c. ffprobe + fin du fichier
    probe, fin_txt = sonder(x["chemin"])
    if probe is None:
        return [{"cat": "illisible", "texte": "conteneur illisible : %s" % fin_txt[:160],
                 "proposition": "fichier hors Radarr/Sonarr : à remplacer à la main" if x["type"] == "hors" else "⬆ Meilleure qualité depuis la fiche"}], None
    fmt = probe.get("format") or {}
    br = float(fmt.get("bit_rate") or 0) if str(fmt.get("bit_rate") or "").replace(".", "").isdigit() else 0
    debit.compter(int(br / 8 * 6) if br else 8 * 1024 * 1024)
    if x["type"] != "hors":
        deviner_st(x["chemin"], probe)
    return analyser(x, probe, fin_txt, taille, hote)


def entendues_de(x, taille):
    """Langues ENTENDUES (écoute de confiance haute, fichier inchangé) des pistes audio : {n° de piste audio : langue} ; {} sinon."""
    if "etat" not in ENTENDUES:
        try:
            import langues_entendues as LE
            ENTENDUES["mod"], ENTENDUES["etat"] = LE, LE.charger()
        except Exception:
            ENTENDUES["mod"], ENTENDUES["etat"] = None, {}
    if not ENTENDUES["mod"]:
        return {}
    try:
        return ENTENDUES["mod"].pistes_hautes(ENTENDUES["etat"], x["chemin"], taille)
    except Exception:
        return {}


ENTENDUES = {}


def analyser(x, probe, fin_txt, taille, hote, entendues=None):
    """Partie sans lecture vidéo du contrôle (sante-fichiers-20261224) : durée, langues, sous-titres à partir de la sortie de ffprobe.
    Chaque problème porte un niveau : « a-traiter » (le foyer ne peut pas regarder correctement) ou « info » (écart à l'idéal,
    repli admis par la règle, version longue…). -> (problèmes, info)."""
    pb = []
    fmt = probe.get("format") or {}
    try:
        duree = float(fmt.get("duration") or 0)
    except ValueError:
        duree = 0
    st = probe.get("streams") or []
    prop_rempl = "fichier hors Radarr/Sonarr : à remplacer à la main" if x["type"] == "hors" else "⬆ Meilleure qualité depuis la fiche"
    # 1d. (22/12) ffprobe a répondu mais le fichier n'a pas d'image ou pas de durée : illisible en pratique
    if not any(s.get("codec_type") == "video" for s in st) or duree <= 0:
        return [{"cat": "illisible", "texte": "aucune piste vidéo" if duree > 0 else "durée nulle ou inconnue",
                 "proposition": "fichier hors Radarr/Sonarr : à remplacer à la main (rien n'est fait automatiquement)" if x["type"] == "hors"
                 else "⬆ Meilleure qualité depuis la fiche"}], None
    # (24/12) « minuscule » : un fichier de moins de 10 Mo n'est tronqué que s'il prétend durer ; un bonus de 2 min de 4 Mo
    # (Extras de Breaking Bad, logo de la restauration Star Wars) est entier. Les films et épisodes gérés restent signalés.
    if taille < 10 * 1024 * 1024 and (x["type"] != "hors" or duree >= 300):
        pb.append({"cat": "tronque", "texte": "fichier minuscule (%d Ko pour %s)" % (taille // 1024, hm(duree)), "proposition": prop_rempl})
    if fin_txt and re.search(r"invalid data|error|corrupt|truncat|moov atom not found|end of file", fin_txt, re.I) and not re.search(r"non monotonous|timestamps are unset", fin_txt, re.I):
        pb.append({"cat": "tronque", "texte": "les dernières secondes ne se lisent pas (%s)" % fin_txt.splitlines()[0][:120], "proposition": prop_rempl})
    if x["type"] == "hors":      # (22/12) fichier non géré par Radarr/Sonarr : lisibilité seulement (lecture brute, ffprobe, fin du fichier), pas de règle de durée ni de langue
        return pb, {"duree": round(duree), "audio": [], "st_fr": False, "regle": "hors", "langue_connue": False}
    # 2. durée
    rt = (x.get("runtime_min") or 0) * 60
    if duree and rt >= 20 * 60:
        ecart = duree - rt
        if x["type"] == "movie" and abs(ecart) > max(15 * 60, 0.15 * rt):
            if ecart > 0:      # (24/12) plus long que TMDb : version longue, director's cut, film complet face à un montage court ; jamais « tronqué »
                pb.append({"cat": "duree", "niveau": "info", "gravite": 3, "texte": "fichier de %s, TMDb annonce %s (version longue ou fiche TMDb du montage court)" % (hm(duree), hm(rt)),
                           "proposition": "rien à faire si c'est la version longue voulue"})
            else:
                pb.append({"cat": "duree", "texte": "fichier de %s, TMDb annonce %s (coupe, autre version ou fichier incomplet)" % (hm(duree), hm(rt)),
                           "proposition": "vérifier la version ; ⬆ Meilleure qualité si c'est une mauvaise version"})
        elif x["type"] == "episode" and duree < 0.5 * rt:
            pb.append({"cat": "duree", "texte": "épisode de %s pour %s attendues" % (hm(duree), hm(rt)), "proposition": "rechercher l'épisode dans Sonarr"})
    # 3. langues
    t = x["arr"]
    regle, vo = regle_titre(t)
    famille = bool({g.lower() for g in t.get("genres") or []} & FAMILLE)
    pistes_a = [s for s in st if s.get("codec_type") == "audio"]
    ent = entendues if entendues is not None else entendues_de(x, taille)
    audio = []
    for i, s in enumerate(pistes_a):
        l = langue(s)
        if l in ("und", "") and ent.get(i):
            l = ent[i]                  # (24/12) piste sans étiquette écoutée (confiance haute) : sa vraie langue
        if l == "qaa" and vo:
            l = vo                      # (24/12) « qaa » = version originale (convention DVB / disques français)
        audio.append(l)
    soust = [s for s in st if s.get("codec_type") == "subtitle"]
    plein = lambda s: not (s.get("disposition") or {}).get("forced") and "forc" not in str((s.get("tags") or {}).get("title") or "").lower()
    lst = lambda s: s.get("_langue_devinee") if langue(s) in ("und", "") and s.get("_langue_devinee") else langue(s)
    st_fr = any(lst(s) in FR and plein(s) for s in soust)
    st_en = any(lst(s) == "eng" and plein(s) for s in soust)
    st_devinees = sorted({s["_langue_devinee"] for s in soust if s.get("_langue_devinee") and langue(s) in ("und", "")})
    ext = sous_titres_externes(hote)
    st_fr_vrai = st_fr or any(e["fr"] and not e["force"] and not e.get("genere") for e in ext)
    st_fr_genere = not st_fr_vrai and any(e["fr"] and not e["force"] and e.get("genere") for e in ext)
    st_fr = st_fr_vrai or st_fr_genere
    st_en = st_en or any(e.get("en") and not e["force"] for e in ext)
    connues = [a for a in audio if a not in ("und", "")]
    sans_langue = len(connues) < len(audio)
    nom = os.path.basename(x["chemin"] or "")
    if not connues:      # pistes sans langue (vieux fichiers) : on s'en tient aux repères du nom, sinon on ne conclut rien
        if re.search(r"\bmulti\b", nom, re.I):
            connues = ["fre"] + ([vo] if vo and vo != "fre" else [])
        elif re.search(r"\b(vff|vfq|vf2?|truefrench|french)\b", nom, re.I) and not re.search(r"vostfr|subfrench", nom, re.I):
            connues = ["fre"]
        elif re.search(r"\b(vostfr|subfrench)\b", nom, re.I):
            connues = [vo or "eng"]
            st_fr = True
        sans_langue = False
    vf = "fre" in connues
    pistes_txt = ", ".join(sorted(set(connues))) + (" + piste sans langue" if sans_langue else "")
    if connues:
        # (24/12) règle de la maison avec ses replis : VO + ST FR, sinon ST EN, sinon VF ; film français = VF ; animé = japonais + ST FR
        # (Enfants : VF) ; dessin animé = MULTi. « À traiter » seulement quand aucune piste n'est comprise par le foyer (pas de VF là où
        # elle est indispensable, ni VO ni VF) ; une VF présente à la place de la VO est un repli admis -> information.
        a = None
        if regle == "francais" and not vf:
            a = ("a-traiter", 1, "VF absente d'un film français (pistes : %s)" % pistes_txt)
        elif regle == "dessin-anime":
            if not vf:
                a = ("a-traiter", 1, "VF absente d'un dessin animé : pas regardable par le profil Enfants (pistes : %s)" % pistes_txt)
            elif vo and vo != "fre" and vo not in connues:
                a = ("info", 3, "MULTi incomplet : VF seule, VO absente%s (pistes : %s)" % (" ou sur la piste sans langue" if sans_langue else "", pistes_txt))
        elif regle == "anime" and "jpn" not in connues:
            if vf:
                a = ("info", 3, "japonais absent, VF présente (repli admis%s) (pistes : %s)" % (" ; VF voulue pour le profil Enfants" if famille else "", pistes_txt))
            elif sans_langue:
                a = ("info", 3, "japonais non confirmé : piste sans langue (pistes : %s)" % pistes_txt)
            else:
                a = ("a-traiter", 2, "ni japonais ni VF (pistes : %s)" % pistes_txt)
        elif regle == "vo" and vo and vo not in connues:
            if vf:
                a = ("info", 3, "VO (%s) absente, VF seule (repli admis par la règle) (pistes : %s)" % (vo, pistes_txt))
            elif sans_langue:
                a = ("info", 3, "VO (%s) non confirmée : piste sans langue (pistes : %s)" % (vo, pistes_txt))
            else:
                a = ("a-traiter", 2, "ni VO (%s) ni VF (pistes : %s)" % (vo, pistes_txt))
        if a:
            pb.append({"cat": "audio", "niveau": a[0], "gravite": a[1], "texte": a[2],
                       "proposition": "⬆ Meilleure qualité depuis la fiche : l'audit qualité cherche une version MULTi/VOSTFR dans ses plafonds"
                       if a[0] == "a-traiter" else "rien d'urgent ; une version MULTi viendra avec une mise à niveau"})
    # Sous-titres FR : indispensables seulement quand le foyer écoute une langue étrangère SANS VF à côté
    if connues and regle in ("vo", "anime") and not st_fr and (not vf or (vo and vo != "fre" and vo in connues)):
        if t.get("bazarr_vide"):
            pb.append({"cat": "sous-titres", "niveau": "info", "gravite": 3,
                       "texte": "pas de sous-titres français : Bazarr est réglé sur « %s » pour ce titre (décision déjà prise)" % t["bazarr_vide"],
                       "proposition": "rien à faire, sauf si le réglage Bazarr du titre est à revoir"})
        elif any(p["cat"] == "audio" and p.get("niveau") == "a-traiter" for p in pb):
            pb.append({"cat": "sous-titres", "niveau": "info", "gravite": 3, "texte": "pas de sous-titres français ; c'est le fichier lui-même qui est à remplacer (voir piste audio)",
                       "proposition": "⬆ Meilleure qualité depuis la fiche"})
        elif not vf and not st_en:
            pb.append({"cat": "sous-titres", "niveau": "a-traiter", "gravite": 2, "texte": "ni VF ni sous-titres français ou anglais (pistes : %s)" % pistes_txt,
                       "proposition": "Bazarr : Rechercher les sous-titres du titre (ou attendre sa recherche automatique)"})
        else:
            pb.append({"cat": "sous-titres", "niveau": "info", "gravite": 3,
                       "texte": "pas de sous-titres français ; %s (repli admis par la règle)" % ("VF présente" if vf else "sous-titres anglais présents"),
                       "proposition": "Bazarr les ajoutera s'il en trouve (recherche automatique)"})
    # 4. sous-titres externes FR suspects : dernier sous-titre au-delà de la fin de la vidéo, ou arrêt très tôt. Mesuré le 24/12 sur
    #    30 cas tirés au sort (calage sur la parole de la piste audio) : 22 vraiment décalés (21 sous-titres à 25 i/s sur une vidéo à
    #    23,976 i/s), 6 d'une autre version, 2 justes (déjà corrigés) : la mesure est fiable, le seuil est gardé.
    # Sous-titre décalé d'un fichier en VF sans VO : le foyer écoute la VF, le sous-titre ne sert pas -> information.
    st_utile = not vf or bool(vo and vo != "fre" and vo in connues)
    for e in ext:
        if e["fr"] and not e["force"] and e["nom"].lower().endswith(".srt") and duree > 600:
            f_ = fin_srt(os.path.join(os.path.dirname(hote), e["nom"]))
            if f_ is None:
                continue
            r = f_ / duree
            if f_ > duree + SEUIL_FIN_ST:
                pb.append({"cat": "desynchro", "fichier_st": e["nom"], **({} if st_utile else {"niveau": "info", "gravite": 3}),
                           "texte": "%s : dernier sous-titre à %s pour une vidéo de %s%s" % (
                    e["nom"][-40:], hms(f_), hms(duree), " (écart de cadence 25/23,976 i/s ?)" if 1.035 < r < 1.05 else " (décalage ou autre version)"),
                    "proposition": "Bazarr : Synchroniser ce sous-titre (corrige l'écart de cadence), sinon en rechercher un autre"})
            elif r < 0.6 and duree > 3600:
                pb.append({"cat": "desynchro", "fichier_st": e["nom"], **({} if st_utile else {"niveau": "info", "gravite": 3}),
                           "texte": "%s : s'arrête à %d %% de la vidéo (sous-titre d'un seul CD ou d'une autre version)" % (e["nom"][-40:], 100 * r),
                           "proposition": "Bazarr : rechercher un autre sous-titre (la synchronisation ne comble pas la partie manquante)"})
    if st_fr_genere and connues and regle in ("vo", "anime") and (not vf or (vo and vo != "fre" and vo in connues)):
        pb.append({"cat": "sous-titres", "niveau": "info", "gravite": 3, "genere": True,
                   "texte": "français généré : seuls des sous-titres produits par reconnaissance de la parole (.ia.fr.srt), pas de vrai sous-titre français",
                   "proposition": "Bazarr continue de chercher un vrai sous-titre français"})
    info = {"duree": round(duree), "audio": audio, "st_fr": st_fr, "st_en": st_en, "regle": regle, "langue_connue": bool(connues),
            "st_fr_genere": st_fr_genere, "st_devinees": st_devinees}
    return pb, info


# ---------------------------------------------------------------- inventaire (Radarr + Sonarr, lecture locale)
def profils_bazarr():
    """(sante-fichiers-20261224) Profils de langue Bazarr VIDES (« Rien à chercher : ST FR incrustés ou animé en VF », « Série en VF ») :
    -> ({id Radarr : nom}, {id série Sonarr : nom}). Décision déjà prise titre par titre : les sous-titres FR n'y sont pas attendus.
    Lecture seule de l'API locale ; en cas d'échec, rien (le contrôle garde alors sa règle générale)."""
    try:
        cle = sec("BAZARR_API_KEY")
        g = lambda c: json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:6767/api/" + c, headers={"X-API-KEY": cle}), timeout=120))
        vides = {p["profileId"]: p["name"] for p in g("system/languages/profiles") if not p.get("items")}
        films = {m["radarrId"]: vides[m["profileId"]] for m in g("movies?start=0&length=-1").get("data") or [] if m.get("profileId") in vides}
        series = {s["sonarrSeriesId"]: vides[s["profileId"]] for s in g("series?start=0&length=-1").get("data") or [] if s.get("profileId") in vides}
        return films, series
    except Exception as e:
        log("profils Bazarr illisibles (%s) : règle générale des sous-titres" % type(e).__name__)
        return {}, {}


def inventaire():
    items = []
    bz_films, bz_series = profils_bazarr()
    for t in arr("radarr", "movie"):
        f = t.get("movieFile") or {}
        if t.get("hasFile") and f.get("path"):
            items.append({"cle": "m:%d" % f["id"], "type": "movie", "tmdb": t.get("tmdbId"), "titre": "%s (%s)" % (t.get("title"), t.get("year")),
                          "chemin": f["path"], "taille": f.get("size") or 0, "runtime_min": t.get("runtime") or 0,
                          "arr": dict({k: t.get(k) for k in ("originalLanguage", "genres")}, bazarr_vide=bz_films.get(t.get("id"))), "dossier": t.get("path")})
    for s in arr("sonarr", "series"):
        if not (s.get("statistics") or {}).get("episodeFileCount"):
            continue
        a = dict({k: s.get(k) for k in ("originalLanguage", "genres", "seriesType")}, bazarr_vide=bz_series.get(s.get("id")))
        try:
            fichiers = arr("sonarr", "episodefile?seriesId=%d" % s["id"])
        except Exception as e:      # revue-pm M-16 : une série en erreur ne fait plus échouer toute la nuit
            log("inventaire : série %s ignorée (%s)" % (s.get("title"), type(e).__name__))
            continue
        for f in fichiers:
            m = re.search(r"S(\d+)E(\d+)", f.get("relativePath") or "", re.I)
            items.append({"cle": "e:%d" % f["id"], "type": "episode", "tmdb": s.get("tmdbId"),
                          "titre": "%s %s" % (s.get("title"), ("S%02dE%02d" % (int(m.group(1)), int(m.group(2)))) if m else os.path.basename(f.get("path") or "")),
                          "chemin": f.get("path"), "taille": f.get("size") or 0, "runtime_min": s.get("runtime") or 0, "arr": a, "dossier": s.get("path")})
    # (22/12) vidéos réelles du Trident que ni Radarr ni Sonarr ne gèrent (Films/Tri, Documentaires, One Piece Kaï…) : lisibilité seulement
    geres = {vers_hote(x["chemin"]) for x in items}
    for cont, hote in RACINES[2:]:
        for rac, dirs, fs in os.walk(hote):
            dirs[:] = [d for d in dirs if not d.startswith(".") and not INTERDITS.search(os.path.join(rac, d) + "/")]
            for n in fs:
                p = os.path.join(rac, n)
                if n.startswith("._") or not VIDEO.search(n) or n.lower().endswith(".iso") or p in geres or not admis(p) or os.path.islink(p):
                    continue
                try:
                    taille = os.path.getsize(p)
                except OSError:
                    continue
                items.append({"cle": "h:" + p[len("/srv/media/trident/"):], "type": "hors", "tmdb": None, "titre": p[len("/srv/media/trident/"):],
                              "chemin": cont + p[len(hote):], "taille": taille, "runtime_min": 0, "arr": {}, "dossier": None})
    return items


def doublons(items):
    """Plusieurs vidéos du même film (dossier) ou du même épisode (SxxEyy) ; fiches Kodi en double. Listage de dossiers seulement."""
    pb = {}
    vus = set()
    for x in items:
        d = vers_hote(x["dossier"] or "")
        if not admis(d) or d in vus:
            continue
        vus.add(d)
        try:
            if x["type"] == "movie":
                v = [n for n in os.listdir(d) if VIDEO.search(n) and not EXTRAS.search(n)]
                if len(v) > 1:
                    pb[x["cle"]] = {"cat": "doublon", "texte": "%d vidéos dans le dossier du film : %s" % (len(v), " | ".join(sorted(v))[:300]),
                                    "proposition": "garder une seule version (à la main : rien n'est supprimé automatiquement)"}
            else:
                ep = {}
                for rac, dirs, fs in os.walk(d):
                    dirs[:] = [z for z in dirs if not EXTRAS.search(z) and not INTERDITS.search(os.path.join(rac, z))]
                    for n in fs:
                        m = re.search(r"S(\d+)E(\d+)", n, re.I)
                        if m and VIDEO.search(n) and not EXTRAS.search(n):
                            ep.setdefault((int(m.group(1)), int(m.group(2))), []).append(n)
                for (s_, e_), noms in sorted(ep.items()):
                    if len(noms) > 1:
                        cle = next((y["cle"] for y in items if y["type"] == "episode" and y["dossier"] == x["dossier"]
                                    and re.search(r"S0*%dE0*%d\b" % (s_, e_), y["chemin"] or "", re.I)), "d:%s:%d:%d" % (x["tmdb"], s_, e_))
                        pb[cle] = {"cat": "doublon", "titre": "%s S%02dE%02d" % (x["titre"].split(" S")[0], s_, e_),
                                   "texte": "%d fichiers pour le même épisode : %s" % (len(noms), " | ".join(sorted(noms))[:300]),
                                   "proposition": "garder une seule version (à la main)"}
        except OSError:
            continue
    c = {}
    for f in lire_json(RELEVE, {}).get("films") or []:
        if str(f.get("tmdb") or "").isdigit():
            c.setdefault(f["tmdb"], []).append(f)
    for tm, l in c.items():
        if len(l) > 1:
            pb["k:%s" % tm] = {"cat": "doublon", "titre": "%s (%s)" % (l[0].get("titre"), l[0].get("annee")), "tmdb": int(tm), "type": "movie",
                               "texte": "%d fiches Kodi pour le même film" % len(l), "proposition": "signaler à l'agent de la box (retrait ciblé d'une fiche)"}
    return pb


# ---------------------------------------------------------------- rapport et ntfy
def rapport(etat, items=None):
    idx = {x["cle"]: x for x in items or []}
    probl, compte = [], {}
    for cle, r in etat.get("res", {}).items():
        for p in r.get("pb") or []:
            probl.append(dict(p, cle=cle, titre=r.get("titre"), type=r.get("type"), tmdb=r.get("tmdb"), fichier=r.get("fichier"),
                              depuis=p.get("depuis") or r.get("date"), nouveau=p.get("depuis", "") >= (etat.get("derniere_nuit") or {}).get("debut_txt", "9")))
    for cle, p in (etat.get("doublons") or {}).items():
        x = idx.get(cle) or {}
        probl.append(dict(p, cle=cle, titre=p.get("titre") or x.get("titre"), type=p.get("type") or x.get("type"), tmdb=p.get("tmdb") or x.get("tmdb"),
                          depuis=p.get("depuis"), nouveau=p.get("depuis", "") >= (etat.get("derniere_nuit") or {}).get("debut_txt", "9")))
    exc = lire_json(EXCEPTIONS, {})
    info = {}
    for p in probl:
        # sante-fichiers-20261224 : niveau « a-traiter » (le foyer ne peut pas regarder correctement) ou « info » (écart à l'idéal,
        # repli admis, faux positif vérifié). Les anciens résultats sans niveau restent « a-traiter » (rien n'est caché par défaut).
        raison = (exc.get(p["cle"]) or {}).get(p["cat"]) if isinstance(exc.get(p["cle"]), dict) else None
        if raison:
            p["niveau"], p["gravite"], p["verifie"] = "info", 3, raison
        p.setdefault("niveau", "a-traiter")
        p["cat_txt"] = CAT.get(p["cat"], (p["cat"], 3))[0]
        p["gravite"] = p.get("gravite") or CAT.get(p["cat"], (p["cat"], 3))[1]
        (compte if p["niveau"] == "a-traiter" else info)[p["cat"]] = (compte if p["niveau"] == "a-traiter" else info).get(p["cat"], 0) + 1
    probl.sort(key=lambda p: (p["niveau"] != "a-traiter", p["gravite"], not p["nouveau"], p.get("titre") or ""))
    total = etat.get("total") or len(idx) or 0
    faits = sum(1 for r in etat.get("res", {}).values() if time.time() - r.get("t", 0) < RECONTROLE_J * 86400)
    n_a = sum(compte.values())
    return {"maj": int(time.time()), "v": 2,
            "progression": {"controles": faits, "total": total, "pct": round(100 * faits / total) if total else 0, "cycle_debut": etat.get("cycle_debut"),
                            "derniere_nuit": etat.get("derniere_nuit"), "nuits": (etat.get("nuits") or [])[-7:]},
            # n = à traiter (le chiffre affiché) ; n_info = écarts sans conséquence pour le foyer (repli admis, version longue, vérifiés)
            "compteurs": [{"cat": k, "txt": CAT[k][0], "n": compte.get(k, 0), "n_info": info.get(k, 0)} for k in CAT],
            "problemes": probl[:400], "n_problemes": n_a, "n_a_traiter": n_a, "n_information": sum(info.values()), "n_signalements": len(probl),
            "par_gravite": {str(g): sum(1 for p in probl if p["niveau"] == "a-traiter" and p["gravite"] == g) for g in (1, 2, 3)},
            "regles": "Prise de vues réelles : VO + sous-titres FR · film français : VF · animé japonais : japonais + sous-titres FR · dessin animé : MULTi",
            "garde_fous": "Rien n'est supprimé ni remplacé automatiquement. Contrôle la nuit (01:15-%s), faible priorité, CPU seulement, débit plafonné à %d Mo/s, en pause pendant une lecture sur la box. Dossiers Films et Séries seulement." % (FIN, DEBIT / 1e6)}


def ntfy(titre, message):
    # bilan-matin-20261223 : heures calmes -> sujet media-nuit (repris par le bilan du matin)
    try:
        import nuit_calme; sujet = nuit_calme.sujet()
    except Exception:
        sujet = None
    ok = lc.ntfy(titre, message, priorite=3, tags=["mag"], clic="http://10.0.0.10:8480/#bilan", timeout=20, categorie="probleme", topic=sujet)
    if not ok and sec("NTFY_TOKEN"):
        log("ntfy : échec")
    return ok


# ---------------------------------------------------------------- passes
def st_change(r):
    """(sante-fichiers-20261224) Un sous-titre est arrivé ou a été resynchronisé (Bazarr) depuis le dernier contrôle d'un fichier signalé
    pour ses sous-titres : on le recontrôle sans attendre 60 jours. Listage du dossier seulement."""
    if not any(p.get("cat") in ("sous-titres", "desynchro") for p in r.get("pb") or []):
        return False
    h = vers_hote(r.get("chemin") or "")
    if not admis(h):
        return False
    base = os.path.splitext(os.path.basename(h))[0]
    try:
        with os.scandir(os.path.dirname(h)) as it:
            return any(e.name.startswith(base) and re.search(r"\.(srt|ass|ssa|sub|sup|vtt)$", e.name, re.I) and e.stat().st_mtime > r.get("t", 0)
                       for e in it)
    except OSError:
        return False


def a_faire(items, etat):
    res = etat.get("res", {})
    neufs, vieux = [], []
    for x in items:
        r = res.get(x["cle"])
        if not r or r.get("taille") != x["taille"] or r.get("chemin") != x["chemin"] or st_change(r):
            neufs.append(x)
        elif time.time() - r.get("t", 0) > RECONTROLE_J * 86400:
            vieux.append((r.get("t", 0), x))
    # films d'abord (plus gros enjeux), puis épisodes ; les plus anciens contrôles ensuite
    neufs.sort(key=lambda x: (x["type"] != "movie", x["cle"]))
    return neufs + [x for _, x in sorted(vieux, key=lambda v: v[0])]


def passe(simuler=False, n_max=None, filtre=None, cles_requalif=None):
    """cles_requalif (sante-fichiers-20261224) : recontrôle de jour des seuls fichiers signalés, avec les mêmes garde-fous de charge
    (débit, pause pendant une lecture sur la box) mais sans fenêtre de nuit ; ne touche pas au récapitulatif « dernière nuit », aucun ntfy."""
    SIMULER["v"] = simuler
    requalif = cles_requalif is not None
    fin = fin_fenetre() if not (simuler or requalif) else time.time() + (1800 if simuler else 8 * 3600)
    if not montage_vivant():
        log("montage AllDebrid illisible : contrôle reporté (pas de faux « liens cassés »)")
        return 0
    etat = lire_json(ETAT, {})
    etat.setdefault("res", {})
    items = inventaire()
    if filtre:
        items = [x for x in items if filtre.lower() in x["titre"].lower()]
    etat["total"] = len(items)
    cles = {x["cle"] for x in items}
    for k in [k for k in etat["res"] if k not in cles]:          # fichier remplacé ou retiré : son ancien résultat n'a plus d'objet
        etat["res"].pop(k)
    liste = a_faire(items, etat) if not requalif else [x for x in items if x["cle"] in cles_requalif]
    if not etat.get("cycle_debut") or not liste:
        etat["cycle_debut"] = time.strftime("%Y-%m-%d")
    if n_max:
        liste = liste[:n_max]
    debut = time.time()
    debut_txt = time.strftime("%Y-%m-%d %H:%M")
    if not simuler and not requalif:
        etat["derniere_nuit"] = {"debut": int(debut), "debut_txt": debut_txt, "fichiers": 0, "go_lus": 0, "arret": "en cours"}
    debit = Debit()
    n, nouveaux, arret = 0, [], "tout contrôlé"
    log("%d fichiers dans la bibliothèque, %d à contrôler%s" % (len(items), len(liste), " (simulation)" if simuler else ""))
    for x in liste:
        if ARRET["v"]:
            arret = "arrêt demandé (SIGTERM)"
            break
        if time.time() > fin:
            arret = "fin de la fenêtre de nuit (%s)" % FIN if not requalif else "délai du recontrôle dépassé"
            break
        if debit.total > GO_MAX * 1e9:
            arret = "plafond de volume de la nuit atteint (%.0f Go)" % GO_MAX
            break
        if not attendre_box(fin):
            arret = "lecture en cours sur la box jusqu'à la fin de la fenêtre"
            break
        t0 = time.time()
        try:
            pb, info = controler(x, debit)
        except Exception as e:
            log("%s : contrôle impossible (%s)" % (x["titre"], type(e).__name__))
            continue
        if info == "hors périmètre":
            continue
        anc_pb = (etat["res"].get(x["cle"]) or {}).get("pb") or []
        ancien = {p["cat"] + p["texte"][:40]: p.get("depuis") for p in anc_pb}
        par_cat = {}
        for p in anc_pb:
            par_cat.setdefault(p["cat"], p.get("depuis"))
        for p in pb:
            # (24/12) texte reformulé par une nouvelle règle : même catégorie = même problème (pas de faux « nouveau »)
            p["depuis"] = ancien.get(p["cat"] + p["texte"][:40]) or par_cat.get(p["cat"]) or debut_txt
            if p["depuis"] == debut_txt and p.get("niveau", "a-traiter") == "a-traiter":
                nouveaux.append((x["titre"], p))
        n += 1
        if simuler:
            log("%-50s %4.1f s  %s%s" % (x["titre"][:50], time.time() - t0, "OK" if not pb else "; ".join("%s%s : %s" % ("" if p.get("niveau", "a-traiter") == "a-traiter" else "(info) ", CAT[p["cat"]][0], p["texte"]) for p in pb),
                                         "" if not isinstance(info, dict) else "  [%s, audio %s, ST FR %s]" % (info["regle"], ",".join(info["audio"]) or "-", ("généré" if info.get("st_fr_genere") else "oui") if info["st_fr"] else "non")))
            continue
        etat["res"][x["cle"]] = {"t": int(time.time()), "date": time.strftime("%Y-%m-%d"), "taille": x["taille"], "chemin": x["chemin"], "titre": x["titre"],
                                 "type": x["type"], "tmdb": x["tmdb"], "fichier": os.path.basename(x["chemin"] or "")[-90:], "pb": pb}
        if not requalif:
            etat["derniere_nuit"].update(fichiers=n, go_lus=round(debit.total / 1e9, 2))
        if n % 10 == 0:
            ecrire_json(ETAT, etat)
    # doublons : une passe de listage de dossiers par nuit (pas de lecture de fichier)
    if not simuler and not requalif and not ARRET["v"]:
        anciens = etat.get("doublons") or {}
        db = doublons(items)
        for k, p in db.items():
            p["depuis"] = (anciens.get(k) or {}).get("depuis") or debut_txt
            if p["depuis"] == debut_txt:
                nouveaux.append((p.get("titre") or k, p))
        etat["doublons"] = db
    if simuler:
        log("simulation : %d fichier(s) contrôlé(s), %.0f Mo lus, rien d'écrit" % (n, debit.total / 1e6))
        return 0
    if requalif:
        ecrire_json(ETAT, etat)
        r = rapport(etat, items)
        ecrire_json(RAPPORT, r, media=True)
        log("recontrôle : %d fichiers, %.1f Go lus, %d min, %s ; à traiter %d, information %d" % (
            n, debit.total / 1e9, (time.time() - debut) / 60, arret, r["n_a_traiter"], r["n_information"]))
        return 0
    etat["derniere_nuit"].update(fichiers=n, go_lus=round(debit.total / 1e9, 2), duree_min=round((time.time() - debut) / 60), arret=arret,
                                 nouveaux=len(nouveaux))
    etat.setdefault("nuits", []).append(dict(etat["derniere_nuit"]))
    etat["nuits"] = etat["nuits"][-30:]
    ecrire_json(ETAT, etat)
    r = rapport(etat, items)
    ecrire_json(RAPPORT, r, media=True)
    log("nuit : %d fichiers contrôlés, %.1f Go lus, %d min, %s ; %d nouveau(x) problème(s) ; progression %d/%d" % (
        n, debit.total / 1e9, (time.time() - debut) / 60, arret, len(nouveaux), r["progression"]["controles"], r["progression"]["total"]))
    if nouveaux and os.environ.get("INTEGRITE_NTFY", "1") != "0":
        par = {}
        for _, p in nouveaux:
            par[CAT[p["cat"]][0]] = par.get(CAT[p["cat"]][0], 0) + 1
        ex = "; ".join("%s (%s)" % (t, CAT[p["cat"]][0].lower()) for t, p in nouveaux[:4])
        ntfy("Santé des fichiers : %d nouveau%s" % (len(nouveaux), "x" if len(nouveaux) > 1 else ""),
             "%s. Ex. : %s. Rien n'a été modifié : détail et propositions dans Mes demandes > Bilan." % (", ".join("%s : %d" % kv for kv in par.items()), ex))
    return 0


SAUV_REQ = "/var/lib/autre-service/sauvegardes/sante-fichiers-20261224/requalifier"


def requalifier(a):
    """(sante-fichiers-20261224) Recontrôle de jour, avec les règles du jour, des seuls fichiers SIGNALÉS (mêmes lectures que la nuit).
    --requalifier --simuler [--n N] : N fichiers signalés (10), affiche l'ancien et le nouveau verdict, n'écrit rien ;
    --requalifier --appliquer        : tous les fichiers signalés (--cat C : ceux de la catégorie C ; --niveau a-traiter|info) ; copie d'avant de l'état et du rapport ;
    --requalifier --retour           : remet l'état et le rapport de la dernière copie d'avant."""
    if "--retour" in a:
        copies = sorted(os.listdir(SAUV_REQ)) if os.path.isdir(SAUV_REQ) else []
        if not copies:
            print("aucune copie d'avant dans", SAUV_REQ)
            return 1
        d = os.path.join(SAUV_REQ, copies[-1])
        for src, dst in (("etat.json", ETAT), ("rapport.json", RAPPORT)):
            if os.path.exists(os.path.join(d, src)):
                ecrire_json(dst, lire_json(os.path.join(d, src), {}), media=dst == RAPPORT)
        print("état et rapport remis depuis", d)
        return 0
    etat = lire_json(ETAT, {})
    cat = a[a.index("--cat") + 1] if "--cat" in a else None      # --cat sous-titres : seulement les fichiers signalés dans cette catégorie
    niv = a[a.index("--niveau") + 1] if "--niveau" in a else None  # --niveau a-traiter : seulement les signalements de ce niveau
    cles = [k for k, r in (etat.get("res") or {}).items() if r.get("pb") and any((not cat or p.get("cat") == cat) and (not niv or p.get("niveau", "a-traiter") == niv)
                                                                               for p in r["pb"])]
    if "--appliquer" in a:
        d = os.path.join(SAUV_REQ, time.strftime("%Y%m%d-%H%M%S"))
        os.makedirs(d, exist_ok=True)
        for src in (ETAT, RAPPORT):
            if os.path.exists(src):
                with open(src, "rb") as f, open(os.path.join(d, os.path.basename(src)), "wb") as g:
                    g.write(f.read())
        log("recontrôle de %d fichiers signalés ; copie d'avant : %s" % (len(cles), d))
        try:
            os.nice(19)
        except OSError:
            pass
        return passe(False, None, None, set(cles))
    if "--simuler" in a:
        n = int(a[a.index("--n") + 1]) if "--n" in a else 10
        anciens = {k: etat["res"][k]["pb"] for k in cles[:n]}
        for k, v in anciens.items():
            print("%s avant : %s" % (k, " ; ".join("%s : %s" % (p["cat"], p["texte"][:90]) for p in v)))
        return passe(True, n, None, set(cles[:n]))
    print(requalifier.__doc__)
    return 2


def main(a):
    def sur_sigterm(*_):
        ARRET["v"] = True
        tuer_conteneur()                     # REVUE-CODE I-7 : pas de conteneur orphelin après un arrêt de l'unité
    signal.signal(signal.SIGTERM, sur_sigterm)
    if "--requalifier" in a:
        return requalifier(a)
    if "--simuler" in a:
        n = int(a[a.index("--n") + 1]) if "--n" in a else 3
        filtre = a[a.index("--titre") + 1] if "--titre" in a else None
        return passe(True, n, filtre)
    if "--appliquer" in a:
        try:
            os.nice(19)
        except OSError:
            pass
        return passe(False)
    if "--rapport" in a:
        etat = lire_json(ETAT, {})
        r = rapport(etat)
        if etat:
            ecrire_json(RAPPORT, r, media=True)
        print(json.dumps({"progression": r["progression"], "compteurs": r["compteurs"]}, ensure_ascii=False, indent=1))
        return 0
    if "--retour" in a:
        os.system("systemctl disable --now media-integrite.timer")
        dest = "%s/sauvegardes/collections-20261219/integrite-retire-%s" % (PILE, time.strftime("%Y%m%d-%H%M%S"))
        os.makedirs(dest, exist_ok=True)
        for p in (ETAT, RAPPORT):
            if os.path.exists(p):
                os.replace(p, os.path.join(dest, os.path.basename(p)))
        print("minuteur arrêté ; état et rapport mis de côté dans", dest)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
