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
INTERDITS = re.compile(r"dossier priv|/photos/|\$recycle|system volume|lost\+found|/\.corbeille|\.\.", re.I)
DEBRID_HOTE, DEBRID_CONT = "/srv/media/debrid/", "/mnt/debrid/"
VIDEO = re.compile(r"\.(mkv|mp4|avi|m2ts|ts|m4v|mov|wmv|mpg|mpeg|divx|webm|iso)$", re.I)
EXTRAS = re.compile(r"(^|[ ._\-\[(])(sample|trailer|bande[- ]annonce|featurette|extras?|bonus|behind the scenes)([ ._\-\])]|$)", re.I)
FR = {"fre", "fra", "fr", "french"}
L2 = {"english": "eng", "french": "fre", "japanese": "jpn", "korean": "kor", "german": "ger", "spanish": "spa", "italian": "ita",
      "chinese": "chi", "mandarin": "chi", "cantonese": "chi", "danish": "dan", "swedish": "swe", "norwegian": "nor", "russian": "rus",
      "portuguese": "por", "hindi": "hin", "dutch": "dut", "polish": "pol", "turkish": "tur", "thai": "tha"}
LNORM = {"fra": "fre", "fr": "fre", "en": "eng", "ja": "jpn", "deu": "ger", "de": "ger", "es": "spa", "it": "ita", "zho": "chi", "ko": "kor"}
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
    l = str(((x.get("tags") or {}).get("language")) or "und").lower()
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


def sous_titres_externes(hote):
    d, base = os.path.dirname(hote), os.path.splitext(os.path.basename(hote))[0]
    out = []
    try:
        for n in os.listdir(d):
            if n.startswith(base) and n != os.path.basename(hote) and re.search(r"\.(srt|ass|ssa|sub|sup|vtt)$", n, re.I):
                parts = n[len(base):].lower().split(".")
                out.append({"nom": n, "fr": bool(set(parts) & FR or any(p.startswith("fr") for p in parts if len(p) <= 6)),
                            "force": "forced" in parts or "force" in parts})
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


def controler(x, debit):
    """x : {cle, type, chemin (Arr), taille, titre, titre_arr (dict Radarr/Sonarr), runtime_min}. -> liste de problèmes [{cat, texte, proposition}]."""
    pb = []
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
    if taille < 10 * 1024 * 1024:
        pb.append({"cat": "tronque", "texte": "fichier minuscule (%d Ko)" % (taille // 1024)})
    # 1b. lecture brute
    err = lire_echantillons(reel, taille, debit)
    if err:
        return pb + [{"cat": "illisible", "texte": err, "proposition": "fichier hors Radarr/Sonarr : à remplacer à la main" if x["type"] == "hors"
                      else "⬆ Meilleure qualité depuis la fiche (remplacement par l'audit qualité, dans ses plafonds)"}], None
    # 1c. ffprobe + fin du fichier
    probe, fin_txt = sonder(x["chemin"])
    if probe is None:
        return pb + [{"cat": "illisible", "texte": "conteneur illisible : %s" % fin_txt[:160],
                      "proposition": "fichier hors Radarr/Sonarr : à remplacer à la main" if x["type"] == "hors" else "⬆ Meilleure qualité depuis la fiche"}], None
    fmt = probe.get("format") or {}
    try:
        duree = float(fmt.get("duration") or 0)
    except ValueError:
        duree = 0
    st = probe.get("streams") or []
    # 1d. (22/12) ffprobe a répondu mais le fichier n'a pas d'image ou pas de durée : illisible en pratique
    if not any(s.get("codec_type") == "video" for s in st) or duree <= 0:
        return pb + [{"cat": "illisible", "texte": "aucune piste vidéo" if duree > 0 else "durée nulle ou inconnue",
                      "proposition": "fichier hors Radarr/Sonarr : à remplacer à la main (rien n'est fait automatiquement)" if x["type"] == "hors"
                      else "⬆ Meilleure qualité depuis la fiche"}], None
    br = float(fmt.get("bit_rate") or 0) if str(fmt.get("bit_rate") or "").replace(".", "").isdigit() else 0
    debit.compter(int(br / 8 * 6) if br else 8 * 1024 * 1024)
    if fin_txt and re.search(r"invalid data|error|corrupt|truncat|moov atom not found|end of file", fin_txt, re.I) and not re.search(r"non monotonous|timestamps are unset", fin_txt, re.I):
        pb.append({"cat": "tronque", "texte": "les dernières secondes ne se lisent pas (%s)" % fin_txt.splitlines()[0][:120],
                   "proposition": "fichier hors Radarr/Sonarr : à remplacer à la main" if x["type"] == "hors" else "⬆ Meilleure qualité depuis la fiche"})
    if x["type"] == "hors":      # (22/12) fichier non géré par Radarr/Sonarr : lisibilité seulement (lecture brute, ffprobe, fin du fichier), pas de règle de durée ni de langue
        return pb, {"duree": round(duree), "audio": [], "st_fr": False, "regle": "hors", "langue_connue": False}
    # 2. durée
    rt = (x.get("runtime_min") or 0) * 60
    if duree and rt >= 20 * 60:
        ecart = duree - rt
        if x["type"] == "movie" and abs(ecart) > max(15 * 60, 0.15 * rt):
            pb.append({"cat": "duree", "texte": "fichier de %s, TMDb annonce %s (%s)" % (hm(duree), hm(rt), "version plus longue ou bonus ?" if ecart > 0 else "coupe, autre version ou fichier incomplet"),
                       "proposition": "vérifier la version ; ⬆ Meilleure qualité si c'est une mauvaise version"})
        elif x["type"] == "episode" and duree < 0.5 * rt:
            pb.append({"cat": "duree", "texte": "épisode de %s pour %s attendues" % (hm(duree), hm(rt)), "proposition": "rechercher l'épisode dans Sonarr"})
    # 3. langues
    t = x["arr"]
    regle, vo = regle_titre(t)
    audio = [langue(s) for s in st if s.get("codec_type") == "audio"]
    soust = [s for s in st if s.get("codec_type") == "subtitle"]
    st_fr = any(langue(s) in FR and not (s.get("disposition") or {}).get("forced") and "forc" not in str((s.get("tags") or {}).get("title") or "").lower() for s in soust)
    ext = sous_titres_externes(hote)
    st_fr = st_fr or any(e["fr"] and not e["force"] for e in ext)
    connues = [a for a in audio if a not in ("und", "")]
    nom = os.path.basename(x["chemin"] or "")
    if not connues:      # pistes sans langue (vieux fichiers) : on s'en tient aux repères du nom, sinon on ne conclut rien
        if re.search(r"\bmulti\b", nom, re.I):
            connues = ["fre"] + ([vo] if vo and vo != "fre" else [])
        elif re.search(r"\b(vff|vfq|vf2?|truefrench|french)\b", nom, re.I) and not re.search(r"vostfr|subfrench", nom, re.I):
            connues = ["fre"]
        elif re.search(r"\b(vostfr|subfrench)\b", nom, re.I):
            connues = [vo or "eng"]
            st_fr = True
    if connues:
        manque = []
        if regle == "francais" and "fre" not in connues:
            manque.append("VF")
        elif regle == "dessin-anime" and ("fre" not in connues or (vo and vo != "fre" and vo not in connues)):
            manque.append("MULTi : %s" % " et ".join(n for n, ok in (("VF", "fre" in connues), ("VO", vo in connues or vo == "fre")) if not ok))
        elif regle == "anime" and "jpn" not in connues:
            manque.append("japonais")
        elif regle == "vo" and vo and vo not in connues:
            manque.append("VO (%s)" % vo)
        if manque:
            pb.append({"cat": "audio", "texte": "%s absente (pistes : %s)" % (", ".join(manque), ", ".join(sorted(set(connues)))),
                       "proposition": "⬆ Meilleure qualité depuis la fiche : l'audit qualité cherche une version MULTi/VOSTFR dans ses plafonds"})
    besoin_st = bool(connues) and regle in ("vo", "anime") and ("fre" not in connues or (vo and vo in connues))
    if besoin_st and not st_fr and regle != "francais":
        pb.append({"cat": "sous-titres", "texte": "aucun sous-titre français complet (intégré ou .fr.srt)",
                   "proposition": "Bazarr : Rechercher les sous-titres du titre (ou attendre sa recherche automatique)"})
    # 4. sous-titres externes FR suspects
    for e in ext:
        if e["fr"] and not e["force"] and e["nom"].lower().endswith(".srt") and duree > 600:
            f_ = fin_srt(os.path.join(os.path.dirname(hote), e["nom"]))
            if f_ is None:
                continue
            r = f_ / duree
            if f_ > duree + 30:
                pb.append({"cat": "desynchro", "texte": "%s : dernier sous-titre à %s pour une vidéo de %s%s" % (
                    e["nom"][-40:], hm(f_), hm(duree), " (écart de cadence 25/23,976 i/s ?)" if 1.035 < r < 1.05 else " (décalage ou autre version)"),
                    "proposition": "Bazarr : Synchroniser ce sous-titre (synchronisation automatique activée pour les prochains téléchargements)"})
            elif r < 0.6 and duree > 3600:
                pb.append({"cat": "desynchro", "texte": "%s : s'arrête à %d %% de la vidéo (autre version ?)" % (e["nom"][-40:], 100 * r),
                           "proposition": "Bazarr : rechercher un autre sous-titre ou Synchroniser"})
    info = {"duree": round(duree), "audio": audio, "st_fr": st_fr, "regle": regle, "langue_connue": bool(connues)}
    return pb, info


# ---------------------------------------------------------------- inventaire (Radarr + Sonarr, lecture locale)
def inventaire():
    items = []
    for t in arr("radarr", "movie"):
        f = t.get("movieFile") or {}
        if t.get("hasFile") and f.get("path"):
            items.append({"cle": "m:%d" % f["id"], "type": "movie", "tmdb": t.get("tmdbId"), "titre": "%s (%s)" % (t.get("title"), t.get("year")),
                          "chemin": f["path"], "taille": f.get("size") or 0, "runtime_min": t.get("runtime") or 0,
                          "arr": {k: t.get(k) for k in ("originalLanguage", "genres")}, "dossier": t.get("path")})
    for s in arr("sonarr", "series"):
        if not (s.get("statistics") or {}).get("episodeFileCount"):
            continue
        a = {k: s.get(k) for k in ("originalLanguage", "genres", "seriesType")}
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
    for p in probl:
        compte[p["cat"]] = compte.get(p["cat"], 0) + 1
        p["cat_txt"], p["gravite"] = CAT.get(p["cat"], (p["cat"], 3))
    probl.sort(key=lambda p: (p["gravite"], not p["nouveau"], p.get("titre") or ""))
    total = etat.get("total") or len(idx) or 0
    faits = sum(1 for r in etat.get("res", {}).values() if time.time() - r.get("t", 0) < RECONTROLE_J * 86400)
    return {"maj": int(time.time()), "v": 1,
            "progression": {"controles": faits, "total": total, "pct": round(100 * faits / total) if total else 0, "cycle_debut": etat.get("cycle_debut"),
                            "derniere_nuit": etat.get("derniere_nuit"), "nuits": (etat.get("nuits") or [])[-7:]},
            "compteurs": [{"cat": k, "txt": CAT[k][0], "n": compte.get(k, 0)} for k in CAT],
            "problemes": probl[:400], "n_problemes": len(probl),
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
def a_faire(items, etat):
    res = etat.get("res", {})
    neufs, vieux = [], []
    for x in items:
        r = res.get(x["cle"])
        if not r or r.get("taille") != x["taille"] or r.get("chemin") != x["chemin"]:
            neufs.append(x)
        elif time.time() - r.get("t", 0) > RECONTROLE_J * 86400:
            vieux.append((r.get("t", 0), x))
    # films d'abord (plus gros enjeux), puis épisodes ; les plus anciens contrôles ensuite
    neufs.sort(key=lambda x: (x["type"] != "movie", x["cle"]))
    return neufs + [x for _, x in sorted(vieux, key=lambda v: v[0])]


def passe(simuler=False, n_max=None, filtre=None):
    SIMULER["v"] = simuler
    fin = fin_fenetre() if not simuler else time.time() + 1800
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
    liste = a_faire(items, etat)
    if not etat.get("cycle_debut") or not liste:
        etat["cycle_debut"] = time.strftime("%Y-%m-%d")
    if n_max:
        liste = liste[:n_max]
    debut = time.time()
    debut_txt = time.strftime("%Y-%m-%d %H:%M")
    if not simuler:
        etat["derniere_nuit"] = {"debut": int(debut), "debut_txt": debut_txt, "fichiers": 0, "go_lus": 0, "arret": "en cours"}
    debit = Debit()
    n, nouveaux, arret = 0, [], "tout contrôlé"
    log("%d fichiers dans la bibliothèque, %d à contrôler%s" % (len(items), len(liste), " (simulation)" if simuler else ""))
    for x in liste:
        if ARRET["v"]:
            arret = "arrêt demandé (SIGTERM)"
            break
        if time.time() > fin:
            arret = "fin de la fenêtre de nuit (%s)" % FIN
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
        ancien = {p["cat"] + p["texte"][:40]: p.get("depuis") for p in (etat["res"].get(x["cle"]) or {}).get("pb") or []}
        for p in pb:
            p["depuis"] = ancien.get(p["cat"] + p["texte"][:40]) or debut_txt
            if p["depuis"] == debut_txt:
                nouveaux.append((x["titre"], p))
        n += 1
        if simuler:
            log("%-50s %4.1f s  %s%s" % (x["titre"][:50], time.time() - t0, "OK" if not pb else "; ".join("%s : %s" % (CAT[p["cat"]][0], p["texte"]) for p in pb),
                                         "" if not isinstance(info, dict) else "  [%s, audio %s, ST FR %s]" % (info["regle"], ",".join(info["audio"]) or "-", "oui" if info["st_fr"] else "non")))
            continue
        etat["res"][x["cle"]] = {"t": int(time.time()), "date": time.strftime("%Y-%m-%d"), "taille": x["taille"], "chemin": x["chemin"], "titre": x["titre"],
                                 "type": x["type"], "tmdb": x["tmdb"], "fichier": os.path.basename(x["chemin"] or "")[-90:], "pb": pb}
        etat["derniere_nuit"].update(fichiers=n, go_lus=round(debit.total / 1e9, 2))
        if n % 10 == 0:
            ecrire_json(ETAT, etat)
    # doublons : une passe de listage de dossiers par nuit (pas de lecture de fichier)
    if not simuler and not ARRET["v"]:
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


def main(a):
    def sur_sigterm(*_):
        ARRET["v"] = True
        tuer_conteneur()                     # REVUE-CODE I-7 : pas de conteneur orphelin après un arrêt de l'unité
    signal.signal(signal.SIGTERM, sur_sigterm)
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
