#!/usr/bin/env python3
"""journal-visionnage.py : journal de visionnage mesuré, côté station (collections-20261219, demande de jmorin).

Pourquoi : Kodi ne garde que la DERNIÈRE lecture de chaque titre (lastplayed, playcount) ; la rétrospective de l'onglet Bilan
serait fausse pour les reprises, les revisionnages et les soirées. À partir du 19/12/2026, ce relevé note chaque séance réelle.

Fonctionnement (minuteur media-journal-visionnage.timer, chaque minute) :
  - UNE requête JSON-RPC de LECTURE par passage, au plus une par minute (XBMC.GetInfoLabels : fichier, position, durée, titre,
    série/saison/épisode, image/son, profil Kodi). Aucune écriture sur la box, aucune commande CEC, aucun scan.
  - Box éteinte ou injoignable : rien n'est lu ni écrit (hors l'état) ; nouvel essai après 3, 5 puis 10 min au plus (une tentative).
  - Temps vu = avancement réel de la position entre deux relevés (pause = 0, saut en avant non compté, plafonné au temps écoulé).
  - Une séance est close quand le titre change, que la lecture s'arrête ou après 5 min sans relevé ; elle est ajoutée (une ligne
    JSON) à config/demandes/data/visionnage/journal-AAAA.jsonl si au moins 60 s ont été vues (bandes-annonces de la séance exclues).
  - État courant : config/demandes/data/visionnage/etat.json, écrit de façon atomique (fichier temporaire unique + fsync + rename).
    Le contrôle d'intégrité de nuit le lit pour s'arrêter pendant une lecture (sans interroger la box).
  - Jamais d'URL de flux dans le journal (les liens AllDebrid contiennent un jeton) : seul le chemin de la bibliothèque est gardé.

usage : python3 -I journal-visionnage.py --simuler    une lecture, affiche ce qui serait noté, n'écrit rien
        python3 -I journal-visionnage.py --appliquer  un passage (minuteur)
        python3 -I journal-visionnage.py --etat       état et 10 dernières séances
        python3 -I journal-visionnage.py --retour     arrête le minuteur (les données restent ; --retour --purger les déplace dans sauvegardes/)
Aucun secret affiché (identifiants Kodi lus dans secrets/, passés dans l'en-tête)."""
import base64, datetime, json, os, re, socket, sys, tempfile, time, urllib.error, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

PILE = "/srv/media-stack"
DOSSIER = PILE + "/config/demandes/data/visionnage"
ETAT = DOSSIER + "/etat.json"
INDEX = DOSSIER + "/index.json"
STATION = "10.0.0.10"
KODI_HOTE = [("smb://%s/media/movies/" % STATION, "/srv/media/library/movies/", "/data/library/movies/"),
             ("smb://%s/media/tv/" % STATION, "/srv/media/library/tv/", "/data/library/tv/"),
             ("smb://%s/trident/films/" % STATION, "/srv/media/trident/Films/", "/data/trident/films/"),
             ("smb://%s/trident/series/" % STATION, "/srv/media/trident/Séries/", "/data/trident/series/")]
EXCLUS = re.compile(r"/seance/|trailers|bande[- ]annonce|-trailer\.|/demos/", re.I)
LABELS = ["Player.Filenameandpath", "Player.Time", "Player.Duration", "VideoPlayer.Title", "VideoPlayer.OriginalTitle", "VideoPlayer.Year",
          "VideoPlayer.TVShowTitle", "VideoPlayer.Season", "VideoPlayer.Episode", "VideoPlayer.DBID", "VideoPlayer.DBTYPE",
          "VideoPlayer.UniqueID(tmdb)", "VideoPlayer.VideoResolution", "VideoPlayer.HdrType", "VideoPlayer.AudioCodec",
          "VideoPlayer.AudioChannels", "System.ProfileName", "Player.PlaySpeed"]
MEDIA_UID, MEDIA_GID = 985, 966
SEUIL_S, TROU_S = 60, 300
ATTENTES = [180, 300, 600]


def sec(cle, fichier):
    try:
        for l in open("%s/secrets/%s" % (PILE, fichier), encoding="utf-8"):
            if l.startswith(cle + "="):
                return l.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return ""


def lire_json(p, defaut):
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, type(defaut)) else defaut
    except (OSError, ValueError):
        return defaut


def ecrire_json(p, d):
    """Écriture atomique : fichier temporaire unique dans le même dossier, fsync, rename ; propriétaire media (lu par media-demandes)."""
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".%s." % os.path.basename(p), dir=os.path.dirname(p))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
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


def ajouter_ligne(seance):
    an = time.strftime("%Y", time.localtime(seance["debut"]))
    p = "%s/journal-%s.jsonl" % (DOSSIER, an)
    neuf = not os.path.exists(p)
    fd = os.open(p, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, (json.dumps(seance, ensure_ascii=False) + "\n").encode())
        os.fsync(fd)
    finally:
        os.close(fd)
    if neuf:
        try:
            os.chown(p, MEDIA_UID, MEDIA_GID)
        except OSError:
            pass


def kodi_labels():
    """UNE requête HTTP (lecture). Lève OSError si la box est injoignable."""
    hote = sec("COREELEC_HOST", "media.env")      # adresse principale seule (pas de repli CPL : une sonde par minute, rien si la box est éteinte)
    try:
        return lc.kodi_rpc("XBMC.GetInfoLabels", {"labels": LABELS}, timeout=6, hote=hote) or {}
    except lc.KodiErreur as e:      # lib_commun (22/12/2026) ; erreur Kodi / identifiants : traitée comme « injoignable » (OSError), comme avant
        if isinstance(e, OSError):
            raise
        raise OSError(str(e))


def secondes(t):
    try:
        p = [int(x) for x in str(t or "").split(":")]
    except ValueError:
        return 0
    s = 0
    for x in p:
        s = s * 60 + x
    return s


def hote_de(fichier):
    for k, h, a in KODI_HOTE:
        if fichier.startswith(k):
            return h + fichier[len(k):], a + fichier[len(k):]
    return None, None


def provenance(fichier, hote):
    if fichier.startswith("/var/media") or fichier.startswith("/storage"):
        return "U"
    if hote:
        if hote.startswith("/srv/media/trident/") and not os.path.islink(hote):
            return "H"
        try:
            return "A" if os.path.islink(hote) and os.readlink(hote).startswith("/mnt/debrid/") else "H"
        except OSError:
            return "?"
    return "flux" if re.match(r"(https?|plugin)://", fichier) else "?"


def index():
    """Chemin -> tmdb (Radarr) et dossier de série -> tmdb (Sonarr) ; 2 lectures locales au plus toutes les 6 h."""
    ix = lire_json(INDEX, {})
    if time.time() - ix.get("maj", 0) < 6 * 3600:
        return ix
    films, series = {}, {}
    try:
        for nom, port, chemin in (("RADARR", 7878, "movie"), ("SONARR", 8989, "series")):
            req = urllib.request.Request("http://127.0.0.1:%d/api/v3/%s" % (port, chemin), headers={"X-Api-Key": sec(nom + "_API_KEY", "apps.env")})
            with urllib.request.urlopen(req, timeout=60) as r:
                for t in json.load(r):
                    if chemin == "movie" and (t.get("movieFile") or {}).get("path"):
                        films[t["movieFile"]["path"]] = [t.get("tmdbId"), t.get("title"), t.get("year")]
                    elif chemin == "series" and t.get("path"):
                        series[t["path"].rstrip("/") + "/"] = [t.get("tmdbId"), t.get("title"), t.get("year")]
    except (OSError, ValueError):
        return ix
    ix = {"maj": int(time.time()), "films": films, "series": series}
    ecrire_json(INDEX, ix)
    return ix


def identifier(L):
    """Clé de séance et description (sans URL de flux)."""
    f = L.get("Player.Filenameandpath") or ""
    hote, arr = hote_de(f)
    serie = L.get("VideoPlayer.TVShowTitle") or ""
    s, e = L.get("VideoPlayer.Season") or "", L.get("VideoPlayer.Episode") or ""
    d = {"titre": L.get("VideoPlayer.Title") or "", "annee": L.get("VideoPlayer.Year") or "", "serie": serie,
         "s": int(s) if s.isdigit() else None, "e": int(e) if e.isdigit() else None,
         "type": "episode" if serie else ("movie" if (L.get("VideoPlayer.DBTYPE") == "movie" or arr or L.get("VideoPlayer.Year")) else "autre"),
         "tmdb": int(L["VideoPlayer.UniqueID(tmdb)"]) if str(L.get("VideoPlayer.UniqueID(tmdb)") or "").isdigit() else None,
         "fichier": arr or ("/var/media/…" if f.startswith("/var/media") else ""), "prov": provenance(f, hote),
         "profil": L.get("System.ProfileName") or "",
         "q": {"res": L.get("VideoPlayer.VideoResolution") or "", "hdr": (L.get("VideoPlayer.HdrType") or "").lower(),
               "audio": (L.get("VideoPlayer.AudioCodec") or "").lower(), "canaux": L.get("VideoPlayer.AudioChannels") or ""}}
    cle = arr or "%s|%s|%s|%s|%s" % (d["titre"], d["annee"], serie, s, e)
    return cle, d


def resoudre(d):
    if d.get("tmdb") and d["type"] == "movie":
        return d
    ix = index()
    if d["type"] == "movie" and d.get("fichier") in ix.get("films", {}):
        d["tmdb"] = ix["films"][d["fichier"]][0]
    elif d["type"] == "episode" and d.get("fichier"):
        for dossier, v in ix.get("series", {}).items():
            if d["fichier"].startswith(dossier):
                d["tmdb_serie"] = v[0]
                break
    return d


def clore(etat, simuler=False, sortie=print):
    s = etat.get("session")
    etat["session"] = None
    if not s or s.get("vu_s", 0) < SEUIL_S:
        return None
    duree = s.get("duree") or 0
    ligne = dict(s["d"], debut=int(s["debut"]), fin=int(s["dernier"]), vu_s=int(s["vu_s"]), pos_fin=int(s["pos"]), duree=int(duree),
                 termine=bool(duree and (s["pos"] >= 0.9 * duree or duree - s["pos"] < 480)), v=1)
    ligne = resoudre(ligne)
    if simuler:
        sortie("séance qui serait notée : " + json.dumps(ligne, ensure_ascii=False))
    else:
        ajouter_ligne(ligne)
    return ligne


def passage(simuler=False):
    etat = lire_json(ETAT, {})
    t = time.time()
    if not simuler:
        if t < etat.get("prochain_essai", 0):
            return 0
        if t - etat.get("dernier_essai", 0) < 55:
            return 0
    precedent = etat.get("dernier_essai", 0)
    etat["dernier_essai"] = int(t)
    try:
        L = kodi_labels()
    except (OSError, ValueError, socket.timeout, urllib.error.URLError):
        n = min(etat.get("echecs", 0), len(ATTENTES) - 1)
        etat["echecs"] = etat.get("echecs", 0) + 1
        etat["prochain_essai"] = int(t + ATTENTES[n])
        etat.setdefault("hors_ligne_depuis", int(t))
        etat["lecture"] = {"en_cours": False, "maj": int(t), "box": "injoignable"}
        if etat.get("session"):
            clore(etat, simuler)
        if simuler:
            print("box injoignable : rien à noter (prochain essai dans %d s)" % ATTENTES[n])
            return 0
        ecrire_json(ETAT, etat)
        return 0
    etat.pop("hors_ligne_depuis", None)
    etat["echecs"], etat["prochain_essai"] = 0, 0
    f = L.get("Player.Filenameandpath") or ""
    duree = secondes(L.get("Player.Duration"))
    video = bool(f) and duree > 0 and bool(L.get("VideoPlayer.VideoResolution") or L.get("VideoPlayer.Title"))
    # 22/12 : « pause » = vidéo chargée mais vitesse 0 (laissée en pause) ; les tâches de fond de la station n'attendent plus pour une pause
    pause = bool(video) and L.get("Player.PlaySpeed") in ("0", "0.0", "0.00", "0.000000")
    etat["lecture"] = {"en_cours": video, "pause": pause, "maj": int(t), "box": "allumée"}
    s = etat.get("session")
    if s and t - s.get("dernier", 0) > TROU_S:
        clore(etat, simuler)
        s = None
    if not video or EXCLUS.search(f):
        if s:
            clore(etat, simuler)
        if simuler:
            print("aucune lecture vidéo en cours" if not video else "lecture exclue (bande-annonce / séance)")
            return 0
        ecrire_json(ETAT, etat)
        return 0
    pos = secondes(L.get("Player.Time"))
    cle, d = identifier(L)
    if s and s.get("cle") != cle:
        clore(etat, simuler)
        s = None
    if not s:
        # début de séance : on crédite la position déjà atteinte, plafonnée au temps écoulé depuis le dernier relevé
        # (à ce moment-là, rien n'était lu ou la box était éteinte)
        credit = min(pos, max(0, t - precedent)) if precedent else 0
        etat["session"] = {"cle": cle, "d": d, "debut": t - credit, "dernier": t, "pos": pos, "duree": duree, "vu_s": credit}
    else:
        mur = t - s["dernier"]
        avance = pos - s["pos"]
        if 0 < avance <= mur * 1.5 + 5:
            s["vu_s"] += min(avance, mur)
        s.update(dernier=t, pos=pos, duree=duree or s.get("duree"))
        s["d"]["q"] = d["q"]
    if simuler:
        print("lecture en cours : %s · position %d s / %d s · séance %s" % (d["serie"] + " S%sE%s" % (d["s"], d["e"]) if d["serie"] else d["titre"],
                                                                         pos, duree, "nouvelle" if not s else "en cours (%d s vues)" % s["vu_s"]))
        return 0
    ecrire_json(ETAT, etat)
    return 0


def afficher_etat():
    e = lire_json(ETAT, {})
    print(json.dumps({k: v for k, v in e.items() if k != "session"}, ensure_ascii=False))
    if e.get("session"):
        s = e["session"]
        print("séance ouverte : %s, %d s vues" % (s["d"].get("serie") or s["d"].get("titre"), s["vu_s"]))
    lignes = []
    for n in sorted(os.listdir(DOSSIER)) if os.path.isdir(DOSSIER) else []:
        if n.startswith("journal-") and n.endswith(".jsonl"):
            lignes += open(os.path.join(DOSSIER, n), encoding="utf-8").read().splitlines()
    print("%d séance(s) au journal" % len(lignes))
    for l in lignes[-10:]:
        x = json.loads(l)
        print("  %s  %-40s %4d min vues%s" % (datetime.datetime.fromtimestamp(x["debut"]).strftime("%d/%m %H:%M"),
                                              (x.get("serie") + " S%sE%s" % (x.get("s"), x.get("e")) if x.get("serie") else x.get("titre"))[:40],
                                              x["vu_s"] // 60, " (terminé)" if x.get("termine") else ""))
    return 0


def retour(purger):
    os.system("systemctl disable --now media-journal-visionnage.timer")
    if purger and os.path.isdir(DOSSIER):
        dest = "%s/sauvegardes/collections-20261219/visionnage-retire-%s" % (PILE, time.strftime("%Y%m%d-%H%M%S"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        os.rename(DOSSIER, dest)
        print("données déplacées dans", dest)
    print("minuteur arrêté ; réactiver : systemctl enable --now media-journal-visionnage.timer")
    return 0


def main(a):
    if "--simuler" in a:
        return passage(simuler=True)
    if "--appliquer" in a:
        return passage()
    if "--etat" in a:
        return afficher_etat()
    if "--retour" in a:
        return retour("--purger" in a)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
