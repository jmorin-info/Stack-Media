"""mobile : bloc « Sur ce téléphone » de la fiche (22/12/2026, chantier pwa-20261222, lot 4).

Trois choix pour un film ou un épisode DÉJÀ dans la médiathèque :
  1. « Regarder ici » : remux HLS à la volée (conteneur media-mobile-flux, CPU seulement) lu par Safari ;
  2. « Ouvrir dans VLC / Infuse » : lien vers le fichier ORIGINAL (requêtes Range, lecture seule) ;
  3. « Télécharger sur le téléphone » : l'original (pièce jointe) ou une « version mobile » MP4 1080p convertie à la demande
     (file d'attente traitée par media-mobile-worker.service, dossier /srv/media/mobile, purge à 7 jours, quota 100 Go).

Routes (toutes sous /w/, mêmes contrôles que le reste de la page : hôte autorisé, accès web, profil Enfants imposé par cookie) :
  GET  /w/mobile/info?type=movie|ep&id=<identifiant Radarr (film) | Sonarr (épisode)>
  GET  /w/mobile/f/<jeton>/<nom>      fichier original (Range ; ?dl=1 = pièce jointe) ; jeton signé HMAC, valable 12 h, lié à (genre, identifiant)
  GET  /w/mobile/m/<travail>/<nom>    version mobile prête (Range ; pièce jointe par défaut)
  GET  /w/mobile/hls/<flux>/<fichier> playlists et segments du flux en cours (relais vers media-mobile-flux)
  POST /w/mobile/hls | /w/mobile/hls/arret | /w/mobile/convertir | /w/mobile/annuler | /w/mobile/supprimer
  GET  /w/mobile/saison?ids=<épisodes Sonarr> | POST /w/mobile/saison {ids} : état et conversion d'une saison entière (pwa-telechargement-20261222)
SÉCURITÉ : le chemin d'un fichier ne vient JAMAIS du client. Seul un identifiant numérique Radarr/Sonarr est accepté ; le chemin vient de
Radarr/Sonarr, est normalisé, résolu (liens symboliques compris) puis comparé à une liste blanche de racines (mobile_lib.RACINES : bibliothèque,
montage AllDebrid, Trident Films et Séries). Les dossiers privés du Trident ne sont pas montés dans le conteneur. Jamais d'écriture.
Aucune interaction avec Kodi : ni état « vu », ni point de reprise."""
import base64, hashlib, hmac, http.client, json, os, re, secrets, sys, threading, time, unicodedata, urllib.parse

E = os.environ
CTX = {}
FLUX = E.get("MOBILE_FLUX_URL", "http://mobile-flux:8080")
JETON = E.get("MOBILE_TOKEN", "")
SECRET = E.get("DEMANDES_SECRET", "").encode()
DATA = E.get("MOBILE_DATA", "/data/mobile")   # pwa-bugs-20261222 : variable d'essai (scripts/tests/pwa-routes-tests.py) ; défaut inchangé
SORTIE = "/mobile"
VALIDITE_LIEN = 48 * 3600   # pwa-vlc-20261222 : 12 h -> 48 h (fiche restée ouverte, reprise dans VLC le lendemain) ; le lien est de toute façon refait à chaque toucher de « VLC »
QUOTA = 100 * 10 ** 9
# pwa-suite-20261224 (décision de jmorin : « jamais de version allégée, toujours l'original ») : conversion (version allégée, saison, flux
# « Regarder ici » à la volée) rendue inatteignable depuis la page ; le code reste en place. Retour arrière : SANS_CONVERSION = False.
SANS_CONVERSION = E.get("MOBILE_SANS_CONVERSION", "1") == "1"
FILE_MAX = 40   # pwa-telechargement-20261222 : 8 -> 40 pour « Télécharger la saison » (une saison = jusqu'à 25-30 épisodes ; le quota de 100 Go reste la vraie limite)
SAISON_MAX = 60
RACINES = ("/data/library/", "/mnt/debrid/alldebrid/", "/mnt/trident/films/", "/mnt/trident/series/")
EXTENSIONS = {".mkv", ".mp4", ".m4v", ".mov", ".avi", ".ts", ".webm", ".wmv", ".m2ts"}   # pwa-vlc-20261222 : .m2ts (2 films refusés : « extension non autorisée »)
TRADUCTION = (("/data/trident/films/", "/mnt/trident/films/"), ("/data/trident/series/", "/mnt/trident/series/"))
MIME = {".mkv": "video/x-matroska", ".mp4": "video/mp4", ".m4v": "video/x-m4v", ".mov": "video/quicktime", ".avi": "video/x-msvideo",
        ".ts": "video/mp2t", ".webm": "video/webm", ".wmv": "video/x-ms-wmv", ".m2ts": "video/mp2t"}   # pwa-vlc-20261222
_SEM = threading.BoundedSemaphore(16)   # pwa-vlc-20261222 : 6 -> 16 (Infuse ouvre plusieurs connexions ; une lecture en pause en garde une)
_SONDES = {}
_LOCK = threading.Lock()


class Refus(Exception):
    pass


def init(ctx):
    CTX.update(ctx)
    import vlc   # pwa-vlc-20261222 : contrôle avant VLC, journal des essais, liens de streaming persistants (vlc.py)
    vlc.init(ctx)
    for d in (DATA + "/file", DATA + "/etat"):
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass


def log(m):
    CTX.get("log", print)("mobile : " + m)


# ---------------------------------------------------------------- chemins : liste blanche (identique à mobile_lib.chemin_sur, re-contrôlée ici)
def chemin_sur(p):
    if not isinstance(p, str) or not p or "\x00" in p or len(p) > 1000:
        raise Refus("chemin invalide")
    for a, b in TRADUCTION:
        if p.startswith(a):
            p = b + p[len(a):]
    if ".." in p.split("/") or os.path.normpath(p) != p or not p.startswith(RACINES):
        raise Refus("hors bibliothèque")
    if os.path.splitext(p)[1].lower() not in EXTENSIONS:
        raise Refus("extension non autorisée")
    r = os.path.realpath(p)
    if not r.startswith(RACINES) or os.path.splitext(r)[1].lower() not in EXTENSIONS or not os.path.isfile(r):
        raise Refus("fichier introuvable")
    return r


def entier(v):
    s = str(v if v is not None else "")
    if not re.fullmatch(r"[0-9]{1,9}", s):
        raise Refus("identifiant invalide")
    return int(s)


def nom_propre(titre):
    t = re.sub(r'[\x00-\x1f/\\:*?"<>|]', " ", titre or "")
    return re.sub(r"\s+", " ", t).strip(" .")[:150] or "video"


def taille_txt(n):
    n = float(n or 0)
    return ("%.1f Go" % (n / 1e9)).replace(".", ",") if n >= 1e9 else ("%d Mo" % round(n / 1e6) if n else "")


def duree_txt(s):
    s = int(s or 0)
    return ("%d h %02d" % (s // 3600, s % 3600 // 60)) if s >= 3600 else ("%d min" % (s // 60))


# ---------------------------------------------------------------- résolution Radarr / Sonarr -> fichier
def resoudre(genre, ident):
    """-> dict {genre, id, chemin, titre, nom, langue, tmdb, taille, duree_s} ou Refus. Aucun chemin ne vient du client."""
    try:
        return _resoudre(genre, ident)
    except CTX["Erreur"]:
        raise Refus("introuvable dans Radarr/Sonarr")


def _resoudre(genre, ident):
    arr = CTX["arr"]
    if genre == "movie":
        t = arr("movie", "movie/%d" % ident)
        f = (t or {}).get("movieFile") or {}
        if not t or not f.get("path"):
            raise Refus("pas de fichier dans la médiathèque")
        nom = "%s (%s)" % (t.get("title") or "film", t.get("year") or "")
        return {"genre": "movie", "id": ident, "chemin": f["path"], "titre": t.get("title") or "", "nom": nom_propre(nom.replace(" ()", "")),
                "langue": ((t.get("originalLanguage") or {}).get("name") or ""), "tmdb": t.get("tmdbId") or 0, "taille": int(f.get("size") or 0),
                "duree_s": _duree_info(f, t),
                "anime": "anim" in " ".join(t.get("genres") or []).lower()}
    L = sys.modules.get("series_tele")
    if genre == "ep" and L and L.est(ident):   # lot Télé (26/12) : épisode d'une série sans TMDb
        r = L.fichier(ident)
        if not r:
            raise Refus("pas de fichier dans la médiathèque")
        return r
    if genre == "ep":
        e = arr("tv", "episode/%d" % ident)
        if not e or not e.get("episodeFileId"):
            raise Refus("pas de fichier dans la médiathèque")
        s = arr("tv", "series/%d" % e["seriesId"])
        f = arr("tv", "episodefile/%d" % e["episodeFileId"])
        if not s or not f or not f.get("path"):
            raise Refus("pas de fichier dans la médiathèque")
        nom = "%s - S%02dE%02d - %s" % (s.get("title") or "serie", e.get("seasonNumber") or 0, e.get("episodeNumber") or 0, e.get("title") or "")
        return {"genre": "ep", "id": ident, "s": e.get("seasonNumber"), "e": e.get("episodeNumber"), "chemin": f["path"], "titre": "%s S%02dE%02d" % (s.get("title") or "", e.get("seasonNumber") or 0, e.get("episodeNumber") or 0),
                "nom": nom_propre(nom.rstrip(" -")), "langue": ((s.get("originalLanguage") or {}).get("name") or ""), "tmdb": s.get("tmdbId") or 0,
                "taille": int(f.get("size") or 0), "duree_s": _duree_info(f, e), "anime": "anim" in " ".join(s.get("genres") or []).lower()}
    if genre == "mv":   # pwa-suite-20261224 (lot E) : version gardée à côté (versions-gardees.json) ; le chemin vient du fichier de la station
        g = sys.modules.get("gardees")
        x = g.par_ident(ident) if g else None
        if not x:
            raise Refus("version introuvable")
        tmdb = ident // 100
        t = arr("movie", "movie/%d" % int(x.get("radarr_id") or 0)) if x.get("radarr_id") else None
        if not t or t.get("tmdbId") != tmdb:
            raise Refus("version introuvable")
        nom = "%s (%s) - %s" % (t.get("title") or "film", t.get("year") or "", x.get("version") or "autre")
        try:
            taille = os.path.getsize(chemin_sur(x["fichier"]))
        except (OSError, Refus):
            taille = int(float(x.get("taille_go") or 0) * 1e9)
        return {"genre": "mv", "id": ident, "chemin": x["fichier"], "titre": "%s (%s)" % (t.get("title") or "", x.get("libelle") or ""),
                "nom": nom_propre(nom), "langue": ((t.get("originalLanguage") or {}).get("name") or ""), "tmdb": tmdb, "taille": taille,
                "duree_s": int(t.get("runtime") or 0) * 60, "anime": "anim" in " ".join(t.get("genres") or []).lower(), "version": x["id"]}
    if genre == "ev":   # lot Versions (26/12) : épisode d'un dossier voisin « - Version <…> » : numéro Sonarr de l'épisode * 100 + rang du dossier
        e = arr("tv", "episode/%d" % (ident // 100))
        s = arr("tv", "series/%d" % e["seriesId"]) if e else None
        vi = sys.modules.get("versions_ici")
        x = vi.fichier_episode(s.get("tmdbId"), ident % 100, e.get("seasonNumber"), e.get("episodeNumber")) if s and vi else None
        if not x:
            raise Refus("version introuvable")
        code = "S%02dE%02d" % (e.get("seasonNumber") or 0, e.get("episodeNumber") or 0)
        try:
            taille = os.path.getsize(chemin_sur(x[0]))
        except OSError:
            taille = 0
        return {"genre": "ev", "id": ident, "chemin": x[0], "titre": "%s %s (%s)" % (s.get("title") or "", code, x[1]), "nom": nom_propre("%s - %s - %s" % (s.get("title") or "serie", code, x[1])),
                "langue": ((s.get("originalLanguage") or {}).get("name") or ""), "tmdb": s.get("tmdbId") or 0, "taille": taille, "duree_s": int(e.get("runtime") or s.get("runtime") or 0) * 60,
                "anime": "anim" in " ".join(s.get("genres") or []).lower()}
    raise Refus("type inconnu")


def resoudre_choisi(h, genre, ident):
    """Lot Versions : le fichier retenu pour ce profil quand le titre a plusieurs versions CHEZ SOI -> (genre, ident, r) ; sinon le fichier demandé."""
    r = resoudre(genre, ident)
    vi = sys.modules.get("versions_ici")
    if vi and genre in ("movie", "ep"):
        try:
            c = vi.a_lire("movie" if genre == "movie" else "tv", r["tmdb"], r.get("s"), r.get("e"), h.profil_impose() == "enfants")
            if c and c["n"] is not None:
                g, i = ("mv", r["tmdb"] * 100 + c["n"]) if genre == "movie" else ("ev", ident * 100 + c["n"])
                return g, i, resoudre(g, i)
        except Exception as x:
            log("versions_ici : %s" % type(x).__name__)
    return genre, ident, r


def _duree_info(f, t):
    rt = (f.get("mediaInfo") or {}).get("runTime") or ""
    try:
        p = [float(x) for x in rt.split(":")][-3:]   # « 1:23:45 » ou « 24:12 » (mm:ss : avant le 22/12, lu comme 24 h 12)
        v = int(sum(x * 60 ** i for i, x in enumerate(reversed(p))))
        if v:
            return v
    except ValueError:
        pass
    return int(t.get("runtime") or 0) * 60


def _enfants(h):
    fe = sys.modules.get("filtre_enfants")      # pwa-verif-20261226 : cookie, identifiant, en-tête X-Profil ou ?profil=
    return fe.actif(h) if fe else h.profil_impose() == "enfants"


def verifie_profil(h, r):
    """Profil Enfants imposé (cookie) : seulement les titres autorisés pour ce profil, comme la fiche."""
    if _enfants(h):
        o = sys.modules["options"]
        if not r.get("tmdb") or not o.ok_enfants_complet("movie" if r["genre"] in ("movie", "mv") else "tv", r["tmdb"]):
            raise Refus("Profil Enfants : titre réservé au profil Parent.")


# ---------------------------------------------------------------- jetons du fichier original
def signer(payload):
    return hmac.new(SECRET, b"mobile|" + payload.encode(), hashlib.sha256).hexdigest()[:32]


def jeton(genre, ident):
    p = base64.urlsafe_b64encode(json.dumps({"g": genre, "i": ident, "x": int(time.time()) + VALIDITE_LIEN}, separators=(",", ":")).encode()).decode().rstrip("=")
    return "%s.%s" % (p, signer(p))


def lire_jeton(t):
    try:
        p, s = t.rsplit(".", 1)
        if not hmac.compare_digest(s.encode(), signer(p).encode()):
            raise ValueError
        d = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
        if d["g"] not in ("movie", "ep", "mv", "ev") or not isinstance(d["i"], int) or d["x"] < time.time():
            raise ValueError
        return d["g"], d["i"]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Refus("lien invalide ou expiré")


# ---------------------------------------------------------------- media-mobile-flux
def appel_flux(chemin, corps=None, delai=120):
    u = urllib.parse.urlsplit(FLUX)
    c = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=delai)
    try:
        c.request("POST" if corps is not None else "GET", chemin, body=json.dumps(corps).encode() if corps is not None else None,
                  headers={"X-Mobile-Token": JETON, "Content-Type": "application/json"})
        r = c.getresponse()
        return r.status, r.getheader("Content-Type") or "", r.read()
    finally:
        c.close()


def sonde(r):
    cle = (r["chemin"], r["taille"])
    with _LOCK:
        v = _SONDES.get(cle)
    if v and time.time() - v[0] < 6 * 3600:
        return v[1]
    try:
        st, _, b = appel_flux("/sonde", {"chemin": r["chemin"], "langue": r["langue"]}, 90)
        d = json.loads(b or b"{}") if st == 200 else {}
    except (OSError, ValueError):
        d = {}
    res = d.get("details") if d.get("ok") else None
    if res is None and d.get("message"):
        res = {"lisible": False, "raison": d["message"]}
    if res is not None:
        with _LOCK:
            _SONDES[cle] = (time.time(), res)
            for k in [k for k, x in _SONDES.items() if time.time() - x[0] > 6 * 3600]:
                _SONDES.pop(k, None)
    return res


# ---------------------------------------------------------------- travaux de conversion (tickets lus par media-mobile-worker)
def etat_travail(ident):
    try:
        return json.load(open("%s/etat/%s.json" % (DATA, ident), encoding="utf-8"))
    except (OSError, ValueError):
        return None


def travaux():
    out = []
    try:
        for f in os.listdir(DATA + "/etat"):
            m = re.fullmatch(r"([0-9a-f]{32})\.json", f)
            if m:
                e = etat_travail(m.group(1))
                if e:
                    e["id"] = m.group(1)
                    out.append(e)
    except OSError:
        pass
    return out


def vue_travail(e):
    d = {"id": e["id"], "etat": e.get("etat"), "pct": e.get("pct") or 0, "reste_s": e.get("reste_s"), "message": e.get("message") or ""}
    if e.get("etat") == "pret":
        d["taille_txt"] = taille_txt(e.get("taille"))
        d["lien"] = "/w/mobile/m/%s/%s.mp4" % (e["id"], urllib.parse.quote(e.get("nom") or "video", safe=""))
        d["expire_jours"] = max(0, int(((e.get("expire") or time.time() + 7 * 86400) - time.time()) // 86400))
        d["duree_conv_s"] = e.get("duree_conv_s")
    return d


def travail_de(genre, ident):
    cand = [e for e in travaux() if e.get("genre") == genre and e.get("ref") == ident and e.get("etat") in ("attente", "en_cours", "pret")]
    return max(cand, key=lambda e: e.get("cree", 0)) if cand else None


def utilise():
    n = 0
    try:
        for f in os.listdir(SORTIE):
            if f.endswith(".mp4"):
                n += os.path.getsize(os.path.join(SORTIE, f))
    except OSError:
        pass
    return n


def estimation(r, s):
    """Taille de la version mobile : H.264 1080p CRF 23 (maxrate 9M), + AAC stéréo 160 kb/s (~165 kb/s mesurés).
    Lot 8 (22/12/2026) : recalé sur les versions réellement produites (ffprobe des MP4 de /srv/media/mobile) :
      Breaking Bad S01E01 (prise de vues réelle, 1080p, 58 min) : vidéo 4,77 Mb/s -> 2,16 Go (ancienne estimation 1,8 Go) ;
      L'Attaque des Titans S01E01 / E02 (animé, 1080p, 25 min) : vidéo 2,65 et 2,90 Mb/s -> 542 et 557 Mo (ancienne : 339 et 319 Mo).
    D'où 4,9 Mb/s (prise de vues réelle) et 2,8 Mb/s (animé) à 1080p ; source plus petite : débit ~ hauteur^1,5 (jamais agrandie).
    Estimation : l'encodage réel varie selon le contenu (grain, action)."""
    d = (s or {}).get("duree_s") or r["duree_s"]
    m = re.search(r"x(\d+)", (s or {}).get("video") or "")
    h = min(int(m.group(1)), 1080) if m else 1080
    debit = (2.8e6 if r.get("anime") else 4.9e6) * (h / 1080.0) ** 1.5 + 165e3
    est = d * debit / 8
    return int(min(est, r["taille"] * 1.5)) if r["taille"] else int(est)


# ---------------------------------------------------------------- vues
def info(h, genre, ident):
    voulu = (genre, ident)
    genre, ident, r = resoudre_choisi(h, genre, ident)
    verifie_profil(h, r)
    chemin_sur(r["chemin"])           # refus immédiat si hors liste blanche
    s = sonde(r)
    ici = {"etat": "verification"} if s is None else {"etat": "ok" if s.get("lisible") else "non", "raison": s.get("raison") or "", "note": s.get("note") or "",
                                                       "choix": s.get("choix") or "", "debit_mbps": round((s.get("debit_bps") or 0) / 1e6), "sous_titres": bool(s.get("sous_titres")),
                                                       "video": s.get("video") or ""}   # pwa-flux-20261223 : codec, pour lire l'ORIGINAL directement dans Safari (MP4 H.264 / HEVC)
    ext = os.path.splitext(r["chemin"])[1].lower()
    est = estimation(r, s)
    tr = travail_de(genre, ident)
    mob_possible = s is None or "Dolby Vision profil 5" not in (s.get("raison") or "")
    mob = {"possible": mob_possible, "taille_est": est, "taille_est_txt": "~" + taille_txt(est), "travail": vue_travail(tr) if tr else None,
           "file": len([e for e in travaux() if e.get("etat") in ("attente", "en_cours")]),
           "quota_plein": utilise() + est > QUOTA,
           "conv_min": max(1, round(((s or {}).get("duree_s") or r["duree_s"]) / 4 / 60))}   # mesuré le 22/12 : ~4 fois le temps réel (1080p, CPU, 8 cœurs)
    return {"ok": True, "genre": voulu[0], "id": voulu[1], "titre": r["titre"], "nom": r["nom"], "duree_txt": duree_txt((s or {}).get("duree_s") or r["duree_s"]),
            "ici": ici, "original": {"taille": r["taille"], "taille_txt": taille_txt(r["taille"]), "ext": ext.lstrip("."),
                                     "debit_mbps": sys.modules["vlc"].debit_fichier(r, s),   # pwa-vlc-20261222 : poids et débit sur la ligne VLC
                                     "lien": "/w/mobile/f/%s/%s" % (jeton(genre, ident), sys.modules["vlc"].nom_url(r["nom"] + ext))},   # pwa-vlc-20261222 : nom ASCII (double décodage, apostrophes, « & »)
            "mobile": mob, **_srt_voyage(r, genre, ident)}


def _srt_voyage(r, genre, ident):
    """pwa-suite-20261224 (lot C) : pour « Pour le voyage » : le .srt français de même nom (s'il est posé à côté du fichier) et si la règle
    de la maison veut des sous-titres (piste servie hors VF). Même calcul que /w/mobile/verifier, sans test de lecture."""
    out = {"srt": "", "st_fr_voulus": False}
    try:
        v = sys.modules["vlc"]
        if v.srt_fr(r["chemin"]):
            out["srt"] = "/w/mobile/st/%s/%s" % (jeton(genre, ident), v.nom_url(r["nom"] + ".fr.srt"))
        sl = sys.modules.get("son_lib")
        p = sl.piste(r.get("tmdb")) if sl and r.get("genre") == "movie" else None
        out["st_fr_voulus"] = (p["langue"] != "fre") if p else (r.get("langue") or "") not in ("French", "")
    except Exception:
        pass
    return out


def en_tete_nom(nom):
    ascii_ = re.sub(r'[^A-Za-z0-9._ ()\-]', "_", unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode() or "video")   # « Deuxième » -> « Deuxieme »
    return "filename=\"%s\"; filename*=UTF-8''%s" % (ascii_.replace('"', ""), urllib.parse.quote(nom, safe=""))


def servir(h, reel, nom_fichier, attachment, mime):
    """Fichier en LECTURE SEULE avec requêtes Range (une plage), HEAD compris."""
    if getattr(h, "_porte_octets", False):   # pwa-flux-20261223 : tous les contrôles sont faits ; media-porte envoie les octets (survit au redémarrage de la page)
        return confier_porte(h, reel, nom_fichier, attachment, mime)
    if not _SEM.acquire(timeout=10):   # pwa-vlc-20261222 : 3 -> 10 s
        sys.modules["vlc"].occupe(h, nom_fichier)
        return h.envoyer(503, {"erreur": "trop de lectures simultanées"})
    envoi = None
    try:
        try:
            h.connection.settimeout(600)   # pwa-vlc-20261222 : VLC en pause n'avale plus rien ; avant, 30 s puis coupure (essai : pause de 50 s = connexion perdue)
        except (AttributeError, OSError):
            pass
        taille = os.path.getsize(reel)
        debut, fin, code = 0, taille - 1, 200
        rg = h.headers.get("Range")
        if rg:
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", rg.strip())
            if not m or (not m.group(1) and not m.group(2)):
                return h.envoyer(416, {"erreur": "plage invalide"})
            if m.group(1):
                debut = int(m.group(1))
                fin = int(m.group(2)) if m.group(2) else taille - 1
            else:
                debut = max(0, taille - int(m.group(2)))
            fin = min(fin, taille - 1)
            if debut > fin or debut >= taille:
                h.send_response(416)
                h.send_header("Content-Range", "bytes */%d" % taille)
                h.send_header("Content-Length", "0")
                h.send_header("Connection", "close")
                h.end_headers()
                return
            code = 206
        h.send_response(code)
        h.send_header("Content-Type", mime)
        h.send_header("Accept-Ranges", "bytes")
        h.send_header("Content-Length", str(fin - debut + 1))
        if code == 206:
            h.send_header("Content-Range", "bytes %d-%d/%d" % (debut, fin, taille))
        h.send_header("Content-Disposition", "%s; %s" % ("attachment" if attachment else "inline", en_tete_nom(nom_fichier)))
        h.send_header("Cache-Control", "private, no-store")
        h.send_header("Connection", "close")
        h.end_headers()
        if h.command == "HEAD":
            return
        envoi = sys.modules["vlc"].envoi_debut(h, nom_fichier)   # pwa-verif-20261226 : envoi direct, coupé si la page redémarre pendant ce temps
        with open(reel, "rb") as f:
            f.seek(debut)
            reste = fin - debut + 1
            while reste > 0:
                b = f.read(min(262144, reste))
                if not b:
                    break
                h.wfile.write(b)
                reste -= len(b)
    except (BrokenPipeError, ConnectionResetError, TimeoutError):
        pass
    finally:
        _SEM.release()
        if envoi:
            sys.modules["vlc"].envoi_fin(envoi)


# pwa-flux-20261223:debut — « sers ce fichier » à media-porte (en-têtes signés, valables 2 min ; aucun octet envoyé ici)
def confier_porte(h, reel, nom_fichier, attachment, mime):
    t = int(time.time())
    srv = sys.modules.get("serveur") if hasattr(sys.modules.get("serveur"), "porte_signer") else sys.modules["__main__"]
    sig = srv.porte_signer("fichier", reel, nom_fichier, mime, 1 if attachment else 0, t)
    h.send_response(200)
    h.send_header("X-Porte-Fichier", urllib.parse.quote(reel, safe="/"))
    h.send_header("X-Porte-Nom", urllib.parse.quote(nom_fichier, safe=""))
    h.send_header("X-Porte-Type", mime)
    h.send_header("X-Porte-Attache", "1" if attachment else "0")
    h.send_header("X-Porte-T", str(t))
    h.send_header("X-Porte-Sig", sig)
    h.send_header("Content-Length", "0")
    h.send_header("Cache-Control", "no-store")
    h.send_header("Connection", "close")
    h.end_headers()
# pwa-flux-20261223:fin


def relais_hls(h, flux, fichier):
    try:
        st, ct, b = appel_flux("/hls/%s/%s" % (flux, fichier), None, 60)
    except OSError:
        return h.envoyer(502, {"erreur": "flux indisponible"})
    h.send_response(st)
    h.send_header("Content-Type", ct or "application/octet-stream")
    h.send_header("Content-Length", str(len(b)))
    h.send_header("Cache-Control", "no-store")
    h.send_header("Connection", "close")
    h.end_headers()
    if h.command != "HEAD":
        try:
            h.wfile.write(b)
        except (BrokenPipeError, ConnectionResetError):
            pass


# pwa-flux-20261223:debut — arrêt ciblé du flux « Regarder ici »
# Cause de la « vidéo noire » du 22/12 19:57 : l'arrêt envoyé à la fermeture d'une fiche ne disait pas QUEL flux arrêter ; media-mobile-flux arrêtait
# le flux courant. Une fiche fermée ailleurs (autre onglet, autre appareil, ou ancienne fiche dont le flux venait d'être remplacé) coupait donc la
# lecture qui venait d'être relancée (flux ac59… démarré à 19:57:19, « arrêté (demande) » à 19:57:22, 19 requêtes 404 du lecteur ensuite).
# Désormais : identifiant obligatoire ; arrêt seulement si c'est bien le flux en cours (contrôle ici ET dans media-mobile-flux).
def arreter_hls(flux):
    if not isinstance(flux, str) or not re.fullmatch(r"[0-9a-f]{32}", flux):
        log("arrêt de flux sans identifiant ignoré (ancienne page) : arrêt automatique 2 min après la dernière requête")
        return {"ok": True, "arrete": False, "raison": "sans identifiant"}
    try:
        st, _, b = appel_flux("/etat", None, 10)
        courant = (json.loads(b or b"{}") or {}).get("id") if st == 200 else None
        if courant != flux:
            log("arrêt d'un flux déjà remplacé : ignoré (le flux en cours continue)")
            return {"ok": True, "arrete": False, "raison": "remplacé"}
        st, _, b = appel_flux("/arreter", {"id": flux}, 20)
        return {"ok": True, "arrete": bool((json.loads(b or b"{}") or {}).get("arrete"))}
    except (OSError, ValueError):
        return {"ok": True, "arrete": False, "raison": "service injoignable"}
# pwa-flux-20261223:fin


# ---------------------------------------------------------------- actions
def demarrer_hls(h, genre, ident):
    r = resoudre(genre, ident)
    verifie_profil(h, r)
    chemin_sur(r["chemin"])
    st, _, b = appel_flux("/demarrer", {"chemin": r["chemin"], "langue": r["langue"], "titre": r["titre"]}, 150)
    d = json.loads(b or b"{}")
    if st != 200 or not d.get("ok"):
        return {"ok": False, "message": d.get("message") or "Lecture ici impossible pour l'instant."}
    log("lecture ici : %s" % r["titre"][:60])
    return {"ok": True, "flux": d["id"], "lien": "/w/mobile/hls/%s/master.m3u8" % d["id"], "choix": (d.get("details") or {}).get("choix"),
            "note": (d.get("details") or {}).get("note") or ""}


def convertir(h, genre, ident, sonder=True):
    r = resoudre(genre, ident)
    verifie_profil(h, r)
    chemin_sur(r["chemin"])
    deja = travail_de(genre, ident)
    if deja:
        return {"ok": True, "travail": vue_travail(deja), "message": "Déjà demandée."}
    s = sonde(r) if sonder else None   # saison entière : pas de sonde (jusqu'à 90 s par fichier) ; le worker refuse lui-même un fichier impossible
    if s is not None and "Dolby Vision profil 5" in (s.get("raison") or ""):
        return {"ok": False, "message": "Conversion impossible (Dolby Vision profil 5). Utilise VLC ou Infuse."}
    actifs = [e for e in travaux() if e.get("etat") in ("attente", "en_cours")]
    if len(actifs) >= FILE_MAX:
        return {"ok": False, "message": "La file est pleine (%d conversions). Réessaie plus tard." % FILE_MAX}
    est = estimation(r, s)
    if utilise() + est > QUOTA:
        return {"ok": False, "message": "Le dossier des versions mobiles est plein (100 Go). Supprime une version ou attends la purge."}
    ident_t = secrets.token_hex(16)
    nom = r["nom"] + " (mobile)"
    maintenant = int(time.time())
    ticket = {"id": ident_t, "chemin": r["chemin"], "langue": r["langue"], "titre": r["titre"], "nom": nom, "genre": genre, "ref": ident,
              "tmdb": r["tmdb"], "estime": est, "cree": maintenant, "anime": bool(r.get("anime"))}
    etat = {"etat": "attente", "genre": genre, "ref": ident, "titre": r["titre"], "nom": nom, "cree": maintenant, "estime": est, "pct": 0,
            "message": "En attente de conversion"}
    for rep, d in (("etat", etat), ("file", ticket)):        # l'état d'abord : la PWA le voit tout de suite
        p = "%s/%s/%s.json" % (DATA, rep, ident_t)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(p + ".tmp", p)
    CTX["journaliser"]("web", "tv" if genre == "ep" else "movie", r["titre"], "version mobile demandée (~%s)" % taille_txt(est))
    return {"ok": True, "travail": vue_travail(dict(etat, id=ident_t)), "message": "Conversion en file d'attente."}


def ids_saison(v):
    """Liste d'identifiants Sonarr d'épisodes (nombres seulement ; le chemin vient toujours de Sonarr)."""
    if isinstance(v, str):
        v = [x for x in v.split(",") if x]
    if not isinstance(v, list) or not v or len(v) > SAISON_MAX:
        raise Refus("liste d'épisodes invalide")
    return list(dict.fromkeys(entier(x) for x in v))


def saison_info(h, ids):
    """pwa-telechargement-20261222 : état « Sur ce téléphone » d'une saison (tailles estimées sans sonde, travaux en cours ou prêts)."""
    eps, total_orig, total_est = [], 0, 0
    for i in ids:
        try:
            g, i2, r = resoudre_choisi(h, "ep", i)
            verifie_profil(h, r)
            chemin_sur(r["chemin"])
        except Refus as e:
            eps.append({"id": i, "ok": False, "message": str(e)})
            continue
        est = estimation(r, None)
        tr = travail_de("ep", i)
        total_orig += r["taille"]
        total_est += est
        ext = os.path.splitext(r["chemin"])[1].lower()   # pwa-flux-20261223 : l'ORIGINAL d'abord (lien du fichier, nom, format) ; version allégée seulement en second choix
        eps.append({"id": i, "ok": True, "taille_est": est, "taille_txt": taille_txt(r["taille"]), "travail": vue_travail(tr) if tr else None,
                    "taille": r["taille"], "ext": ext.lstrip("."), "nom": r["nom"],
                    "lien": "/w/mobile/f/%s/%s" % (jeton(g, i2), sys.modules["vlc"].nom_url(r["nom"] + ext))})
    ok = [e for e in eps if e.get("ok")]
    return {"ok": True, "episodes": eps, "nb": len(ok), "original_txt": taille_txt(total_orig), "mobile_est_txt": "~" + taille_txt(total_est),
            "prets": sum(1 for e in ok if (e["travail"] or {}).get("etat") == "pret"),
            "en_file": sum(1 for e in ok if (e["travail"] or {}).get("etat") in ("attente", "en_cours")),
            "quota_plein": utilise() + sum(e["taille_est"] for e in ok if not e["travail"]) > QUOTA}


def convertir_saison(h, ids):
    n, deja, refus = 0, 0, []
    for i in ids:
        try:
            r = convertir(h, "ep", i, sonder=False)
        except Refus as e:
            refus.append(str(e))
            continue
        if not r.get("ok"):
            refus.append(r.get("message") or "")
            if "pleine" in (r.get("message") or "") or "plein" in (r.get("message") or ""):
                break
        elif r.get("message") == "Déjà demandée.":
            deja += 1
        else:
            n += 1
    if not n and not deja:
        return {"ok": False, "message": refus[0] if refus else "Aucun épisode à convertir."}
    m = "%d épisode%s en file d'attente" % (n, "s" if n > 1 else "") + (" (%d déjà demandé%s)" % (deja, "s" if deja > 1 else "") if deja else "") + "."
    if n + deja >= 3:
        m += " Plusieurs conversions : la station les fait cette nuit à partir de 23 h, une notification arrive pour chaque épisode prêt."
    if refus:
        m += " %d refusé%s : %s" % (len(refus), "s" if len(refus) > 1 else "", refus[0])
    return {"ok": True, "message": m, "ajoutes": n}


def marquer(ident_t, suffixe):
    if not re.fullmatch(r"[0-9a-f]{32}", ident_t or "") or not etat_travail(ident_t):
        return False
    open("%s/file/%s.%s" % (DATA, ident_t, suffixe), "w").close()
    return True


def csrf(h):
    t = sys.modules["tv"]
    return t.csrf_ok(h)


def route(h, meth, chemin):
    """-> True si traité."""
    if not chemin.startswith("/w/mobile/"):
        return False
    if meth in ("GET", "HEAD"):
        if not h.exiger_web():
            return True
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).items()}
        try:
            if sys.modules["vlc"].route(h, meth, chemin, q):   # pwa-vlc-20261222 : /w/mobile/verifier, /w/mobile/diagnostic, /w/mobile/st/*
                return True
            if chemin == "/w/mobile/saison":   # pwa-telechargement-20261222
                h.envoyer(200, saison_info(h, ids_saison(q.get("ids", ""))))
                return True
            if chemin == "/w/mobile/info":
                genre = {"movie": "movie", "ep": "ep", "mv": "mv", "ev": "ev"}.get(q.get("type"))   # lot E : « mv » = version gardée (info et fichier original seulement)
                if not genre:
                    raise Refus("type inconnu")
                h.envoyer(200, info(h, genre, entier(q.get("id"))))
                return True
            m = re.fullmatch(r"/w/mobile/f/([A-Za-z0-9_\-]{10,300}\.[0-9a-f]{32})/([^/]{1,300})", chemin)
            if m:
                try:   # pwa-vlc-20261222 : refus journalisés avec leur cause (lien expiré, fichier absent, format, profil)
                    genre, ident = lire_jeton(m.group(1))
                    r = resoudre(genre, ident)
                    verifie_profil(h, r)
                    reel = chemin_sur(r["chemin"])
                except Refus as e:
                    sys.modules["vlc"].refus_fichier(h, m.group(1), str(e))
                    raise
                ext = os.path.splitext(reel)[1].lower()
                sys.modules["vlc"].lecture(h, r, m.group(1), 206 if h.headers.get("Range") else 200)
                servir(h, reel, r["nom"] + ext, q.get("dl") == "1", MIME.get(ext, "application/octet-stream"))
                return True
            m = re.fullmatch(r"/w/mobile/m/([0-9a-f]{32})/([^/]{1,300})", chemin)
            if m:
                e = etat_travail(m.group(1))
                fic = "%s/%s.mp4" % (SORTIE, m.group(1))
                if not e or e.get("etat") != "pret" or not os.path.isfile(fic):
                    return h.envoyer(404, {"erreur": "version introuvable ou expirée"}) or True
                servir(h, fic, (e.get("nom") or "video") + ".mp4", q.get("dl", "1") == "1", "video/mp4")
                return True
            m = re.fullmatch(r"/w/mobile/hls/([0-9a-f]{32})/([A-Za-z0-9_.]{1,60})", chemin)
            if m:
                relais_hls(h, m.group(1), m.group(2))
                return True
            h.envoyer(404, {"erreur": "inconnu"})
        except Refus as e:
            h.envoyer(403 if chemin not in ("/w/mobile/info", "/w/mobile/saison") else 200, {"ok": False, "message": str(e)})
        except (OSError, CTX["Erreur"]) as e:
            log("%s : %s" % (chemin.split("/")[3] if chemin.count("/") > 2 else chemin, type(e).__name__))
            h.envoyer(502, {"ok": False, "message": "service indisponible pour l'instant"})
        return True
    if meth != "POST":
        return False
    if not h.exiger_web():
        return True
    if not csrf(h):
        h.envoyer(403, {"ok": False, "message": "requête refusée"})
        return True
    try:
        if sys.modules["vlc"].route(h, "POST", chemin, {}):   # pwa-vlc-20261222 : POST /w/mobile/essai (journal : ouverture de VLC, débit mesuré)
            return True
        c = h.corps_json() or {}
        if SANS_CONVERSION and chemin in ("/w/mobile/hls", "/w/mobile/convertir", "/w/mobile/saison"):
            h.envoyer(200, {"ok": False, "message": "Plus de version allégée ni de conversion : toujours le fichier original (VLC ou Infuse)."})
            return True
        if chemin in ("/w/mobile/hls", "/w/mobile/convertir"):
            genre = {"movie": "movie", "ep": "ep"}.get(c.get("type"))
            if not genre:
                raise Refus("type inconnu")
            ident = entier(c.get("id"))
            h.envoyer(200, demarrer_hls(h, genre, ident) if chemin == "/w/mobile/hls" else convertir(h, genre, ident))
        elif chemin == "/w/mobile/saison":   # pwa-telechargement-20261222 : toute la saison en version mobile
            h.envoyer(200, convertir_saison(h, ids_saison(c.get("ids"))))
        elif chemin == "/w/mobile/hls/arret":
            h.envoyer(200, arreter_hls(c.get("flux")))   # pwa-flux-20261223 : n'arrête QUE le flux de cette page (avant : le flux en cours, quel qu'il soit)
        elif chemin in ("/w/mobile/annuler", "/w/mobile/supprimer"):
            if _enfants(h):
                raise Refus("Profil Enfants : action réservée au profil Parent.")
            ok = marquer(str(c.get("travail") or ""), "annule" if chemin.endswith("annuler") else "supprimer")
            h.envoyer(200, {"ok": ok, "message": "Fait." if ok else "Introuvable."})
        else:
            h.envoyer(404, {"erreur": "inconnu"})
    except Refus as e:
        h.envoyer(200, {"ok": False, "message": str(e)})
    except (OSError, ValueError, CTX["Erreur"]) as e:
        log("POST %s : %s" % (chemin, type(e).__name__))
        h.envoyer(502, {"ok": False, "message": "service indisponible pour l'instant"})
    return True
