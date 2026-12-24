#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""seance-semaine.py : « Séance de la semaine » (19/12/2026) — bandes-annonces des sorties, comme au cinéma, une fois par semaine.

Lancé par scripts/seance-semaine.sh dans un conteneur jetable de l'image media-trailers:actuel (yt-dlp épinglé, ffmpeg/ffprobe, node),
utilisateur media (985:966), système de fichiers en lecture seule. Montages :
  /app        config/trailers/app (lecture seule)  : fonctions de recherche YouTube du service media-trailers (rechercher, norm, EXCLUS)
  /gouts.db   config/demandes/data/gouts.db (lecture seule) : sorties « Pour toi », fiches TMDb (dates FR), profil de goûts, titres ignorés
  /seance     /srv/media/library/seance (écriture)  : dossier du pool exposé par Samba (smb://10.0.0.10/media/seance/), HORS des sources Kodi
Modes : --simuler (choix + sondage des formats, rien n'est écrit), --appliquer [--forcer], --retour (annule la dernière séance appliquée).

Choix des titres : films qui sortent au cinéma EN FRANCE de la semaine (mercredi) à +5 semaines (date cin_fr des fiches TMDb), sorties
« Pour toi » de gouts.py (affinité), nouvelles séries / saisons des grandes plateformes. Tri : affinité (gouts) + bonus « sort cette
semaine » + bonus « grosse sortie » (popularité TMDb). Jamais deux fois le même titre (historique.json). Au plus 2 séries.
Version : VOSTFR d'abord ; VF pour les films français (et en second choix pour l'animation) ; sinon VO officielle.
Qualité : meilleure vidéo RÉELLE lisible en matériel par l'AM6B+ (S922X-J : VP9 jusqu'en 2160p 10 bits/HDR, H.264 ; AV1 NON décodé,
« av1_unsupport » relevé dans /sys/class/amstream/vcodec_profile le 19/12) ; meilleur audio (débit, piste d'origine, hors « drc »).
Contrôle ffprobe de chaque fichier (résolution, codec, HDR, durée) noté dans le manifeste. Aucun indexeur, aucun Radarr/Sonarr, aucun Kodi.
"""
from fractions import Fraction
import datetime, glob, json, math, os, re, shutil, sqlite3, subprocess, sys, time, unicodedata, urllib.request, base64

sys.path.insert(0, "/app")
try:
    import serveur as ST          # media-trailers : rechercher(), EXCLUS, norm()
except Exception as e:            # noqa
    sys.exit("module media-trailers introuvable : %s" % e)

RACINE = os.environ.get("SEANCE_DIR", "/seance")
GOUTS = os.environ.get("SEANCE_GOUTS", "/gouts.db")
SMB = os.environ.get("SEANCE_SMB", "smb://10.0.0.10/media/seance")
WEB = os.environ.get("SEANCE_WEB", "http://10.0.0.10:8480/w/seance")
NB = int(os.environ.get("SEANCE_NB", "5"))                 # bandes-annonces visées (4 au minimum si possible)
NB_MIN = 4
MAX_SERIES = 2
# revue-pm I-2 : plafond des SEMAINES (3 semaines gardées x 6 bandes-annonces 4K sans perte x ~1,3 Go = environ 24 Go). Le dossier seance/ entier a un budget de 40 Go :
# semaines 24 + clips de démonstration Dolby (clips/, 7,6 Go mesurés) + sources brutes transitoires de .travail (8 Go au plus, purgées après usage). Au-delà : alerte ntfy.
PLAFOND = int(float(os.environ.get("SEANCE_PLAFOND_GO", "24")) * 1024 ** 3)
TOTAL_GO = float(os.environ.get("SEANCE_TOTAL_GO", "40"))
# revue-pm I-6 : « medium » mesuré le 19/12 sur 20 s de 4K SDR (CRF 14, mêmes réglages) : slow 237 s / 150,6 Mo / SSIM 0,98095 ; medium 82 s / 127,2 Mo / SSIM 0,98116
# (qualité équivalente, 2,9 fois plus rapide, fichier plus petit). Une bande-annonce de 152 s passe d'environ 29 min à environ 10 min.
PRESET_X265 = os.environ.get("SEANCE_X265_PRESET", "medium")
MAX_REENC = int(os.environ.get("SEANCE_MAX_REENCODAGES", "2"))     # revue-pm I-6 : au plus N réencodages de fréquence par passage (les autres titres gardent leur fréquence)
DELAI_REENC = int(os.environ.get("SEANCE_DELAI_REENC", "2400"))     # secondes par réencodage ; dépassé = titre gardé tel quel
GARDE_JOURS = 21
PRIORITE_4K = os.environ.get("SEANCE_PRIORITE_4K", "1") == "1"   # 19/12 : qualité d abord (une VO 2160p passe devant une VOSTFR <= 1080p)
PLATEFORMES = re.compile(r"netflix|disney|prime video|amazon|apple tv|hbo|max\b|canal|paramount|peacock|hulu|fx\b|amc|showtime|starz|ocs|france ?tv|arte|m6|tf1", re.I)
OFFICIELS = re.compile(r"france|\bfr\b|officiel|official|pictures|studios?\b|films?\b|entertainment|netflix|prime video|disney|marvel|pixar|warner|sony|universal|"
                       r"paramount|gaumont|path[ée]|studiocanal|metropolitan|\bsnd\b|le pacte|diaphana|wild bunch|apollo|haut et court|memento|ad vitam|"
                       r"apple tv|canal|hbo|a24|neon|lionsgate|searchlight|focus features|dreamworks|illumination|crunchyroll|toho|wbd|20th century", re.I)
AGREGATEURS = re.compile(r"filmsactu|myst movies|one media|kinocheck|trailerspot|trailer spot|clips and trailers|movieclips|fandango|ign\b|screen ?rant|"
                         r"teaser ?pro|fan|concept|smart trailer|ai\b|aucin[ée]|cin[ée]series|bandes annonces", re.I)
VOST = re.compile(r"vostfr|\bvost\b|vost\)|sous.?titr|subtitled|\bvo st", re.I)
VF = re.compile(r"\bvf\b|\bvff\b|\(vf\)|version fran|en fran[cç]ais|doublage", re.I)
def heq(x):
    """Hauteur « équivalente 16:9 » : un 3840x1608 (2.39:1) compte comme 2160p, comme YouTube l'affiche."""
    return max(x.get("height") or 0, int(round((x.get("width") or 0) * 9 / 16)))


CODECS_OK = ("vp09", "vp9", "avc1", "avc", "hev1", "hvc1", "h264", "hevc")     # jamais av01 (S922X : pas de décodage matériel AV1)


def log(m):
    print(time.strftime("%H:%M:%S ") + m, flush=True)


def lire_json(f, d):
    try:
        with open(f, encoding="utf-8") as h:
            return json.load(h)
    except (OSError, ValueError):
        return d


def ecrire_json(f, d):
    t = f + ".tmp"
    with open(t, "w", encoding="utf-8") as h:
        json.dump(d, h, ensure_ascii=False, indent=1)
    os.chmod(t, 0o644)
    os.replace(t, f)


def jour(s):
    try:
        return datetime.date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


def mercredi(d=None):
    d = d or datetime.date.today()
    return d - datetime.timedelta(days=(d.weekday() - 2) % 7)


def id_semaine(m):
    y, w, _ = m.isocalendar()
    return "%d-S%02d" % (y, w)


def slug(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:48] or "titre"


def court(d):
    mois = ["", "janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
    return "%d %s" % (d.day, mois[d.month])


# ------------------------------------------------------------------ candidats (gouts.db en lecture seule)
def candidats(m):
    c = sqlite3.connect("file:%s?mode=ro" % GOUTS, uri=True, timeout=20)
    res = {}
    for p, j in c.execute("SELECT profil, json FROM resultat"):
        res[p] = json.loads(j)
    ign = {r[0] for r in c.execute("SELECT cle FROM ignore WHERE profil='parent'")}
    fiches = {}
    for cle, j in c.execute("SELECT cle, json FROM fiche WHERE cle LIKE 'movie:%' OR cle LIKE 'tv:%'"):
        try:
            fiches[cle] = json.loads(j)
        except ValueError:
            pass
    c.close()
    J = res.get("parent") or {}
    gpref = {g: pct for g, pct in (J.get("profil") or {}).get("genres") or []}
    sorties = {x["cle"]: x for x in J.get("sorties") or []}
    fin_films, fin_series = m + datetime.timedelta(days=34), m + datetime.timedelta(days=27)
    C = {}

    def estimer(f):
        gs = [g for g in f.get("genres") or [] if g]
        return min(60, int(sum(gpref.get(g, 0) for g in gs) * 0.9)) if gs else 10

    def ajouter(cle, f, ev, aff, raisons, suivie=False):
        if cle in ign or f.get("adulte"):
            return
        old = C.get(cle)
        if old and old["affinite"] >= aff:
            return
        C[cle] = {"cle": cle, "type": f.get("type") or cle.split(":")[0], "tmdb": int(cle.split(":")[1]), "fiche": f, "ev": ev,
                  "affinite": aff, "raisons": raisons, "suivie": suivie}

    # 1) films au cinéma en France (date FR de la fiche TMDb), cette semaine -> +5 semaines
    for cle, f in fiches.items():
        if not cle.startswith("movie:"):
            continue
        d = jour(f.get("cin_fr"))
        if not d or not (m <= d <= fin_films):
            continue
        x = sorties.get(cle)
        ajouter(cle, f, {"quoi": "cinema", "date": d.isoformat(), "texte": ("Au cinéma depuis le %s" if d <= datetime.date.today() else "Au cinéma le %s") % court(d)},
                x["affinite"] if x else estimer(f), (x or {}).get("raisons") or [])
    # 2) sorties « Pour toi » (gouts) : cinéma (date FR ou monde), nouvelles séries, nouvelles saisons
    for cle, x in sorties.items():
        ev = x.get("evenement") or {}
        d = jour(ev.get("date"))
        f = fiches.get(cle)
        if not d or not f:
            continue
        if x["type"] == "movie" and ev.get("quoi") == "cinema" and m <= d <= fin_films and f.get("cin_fr"):
            ajouter(cle, f, ev, x["affinite"], x.get("raisons") or [])
        elif x["type"] == "tv" and ev.get("quoi") in ("serie", "saison") and m - datetime.timedelta(days=7) <= d <= fin_series:
            ajouter(cle, f, ev, x["affinite"], x.get("raisons") or [], bool(x.get("suivi")))
    # 3) nouvelles séries des grandes plateformes (fiches TMDb), même sans affinité calculée
    for cle, f in fiches.items():
        if not cle.startswith("tv:") or cle in C:
            continue
        d = jour(f.get("sortie"))
        if not d or not (m - datetime.timedelta(days=3) <= d <= fin_series) or not PLATEFORMES.search(f.get("reseau") or ""):
            continue
        if (f.get("langue") or "en") not in ("en", "fr", "ja", "ko", "es"):
            continue
        ajouter(cle, f, {"quoi": "serie", "date": d.isoformat(), "texte": ("Nouvelle série le %s" if d > datetime.date.today() else "Nouvelle série depuis le %s") % court(d)},
                estimer(f), [])
    return list(C.values())


def score(c, m):
    f, d = c["fiche"], jour(c["ev"]["date"])
    s = float(c["affinite"])
    if d and m <= d <= m + datetime.timedelta(days=6):
        s += 20                                   # sort cette semaine
    elif d and d <= m + datetime.timedelta(days=13):
        s += 10
    if c["type"] == "movie":
        s += min(20.0, 6 * math.log10((f.get("pop") or 0) + 1))      # grosse sortie
        if (f.get("votes") or 0) >= 50 and f.get("note"):
            s += (f["note"] - 6.5) * 4
    else:
        s += 12 if PLATEFORMES.search(f.get("reseau") or "") else 0
        s += 10 if c["suivie"] else 0
        s -= 8 if not f.get("youtube") and not c["suivie"] else 0
    return round(s, 1)


# ------------------------------------------------------------------ choix de la vidéo YouTube
def ordre_versions(f):
    if (f.get("langue") or "") == "fr":
        return ["vf", "vo"]
    if "Animation" in (f.get("genres") or []):
        return ["vost", "vf", "vo"]
    return ["vost", "vo"]


def classe(titre, f):
    if VOST.search(titre):
        return "vost"
    if VF.search(titre) or (f.get("langue") == "fr"):
        return "vf"
    return "vo"


def correspond(titre, f):
    nt = " " + ST.norm(titre) + " "
    for t in (f.get("titre"), f.get("titre_orig")):
        mots = [x for x in ST.norm(t or "").split() if len(x) > 1] or ST.norm(t or "").split()
        if mots and sum(1 for x in mots if " " + x + " " in nt) >= max(1, math.ceil(len(mots) * 0.8)):
            return True
    return False


def noter(e, f, c):
    t, ch = e.get("title") or "", e.get("channel") or e.get("uploader") or ""
    d = e.get("duration") or 0
    if not e.get("id") or (d and not 40 <= d <= 330) or ST.EXCLUS.search(t) or not correspond(t, f):
        return None
    s = 1
    if re.search(r"bande.?annonce|trailer", t, re.I): s += 3
    if re.search(r"officiel|official", t, re.I): s += 2
    if re.search(r"finale|final trailer", t, re.I): s += 1
    if re.search(r"teaser", t, re.I) and not re.search(r"bande.?annonce|trailer", t, re.I): s -= 2
    if re.search(r"extended|super|compilation|all trailers|toutes les", t, re.I): s -= 4
    if re.search(r"\b(19|20)\d\d\b", t) and f.get("annee") and not re.search(r"\b(%d|%d|%d)\b" % (f["annee"] - 1, f["annee"], f["annee"] + 1), t): s -= 5
    if OFFICIELS.search(ch) and not AGREGATEURS.search(ch): s += 4
    elif AGREGATEURS.search(ch): s -= 3
    if c["type"] == "tv" and not re.search(r"(?i)s[ée]rie|series|season|saison|show|episode|épisode|\bS\d", t):
        s -= 3                                     # série : une bande-annonce qui ne dit pas « série/saison » est souvent celle d'un FILM homonyme
    if c["type"] == "tv" and c["ev"].get("saison"):
        n = c["ev"]["saison"]
        s += 3 if re.search(r"(saison|season|s)\s*0?%d\b" % n, t, re.I) else -2
    return s


def requetes(c, version):
    f = c["fiche"]
    titre, orig = f.get("titre") or "", f.get("titre_orig") or f.get("titre") or ""
    suite = ""
    if c["type"] == "tv":
        suite = " saison %d" % c["ev"]["saison"] if c["ev"].get("saison") else " série"
    if version == "vost":
        return ["%s%s bande-annonce VOSTFR" % (titre, suite)]
    if version == "vf":
        return ["%s%s bande-annonce VF" % (titre, suite) if f.get("langue") != "fr" else "%s%s bande-annonce officielle" % (titre, suite)]
    return ["%s%s official trailer" % (orig, (" season %d" % c["ev"]["saison"]) if c["ev"].get("saison") else (" series" if c["type"] == "tv" else ""))]


def ytdlp(args, timeout=120):
    return subprocess.run(["yt-dlp", "--no-warnings", "--no-playlist", "--socket-timeout", "20"] + args, capture_output=True, text=True, timeout=timeout,
                          env=dict(os.environ, HOME="/tmp", XDG_CACHE_HOME="/tmp/ytcache"))


def sonder(vid):
    """Formats réels de la vidéo -> (info, meilleure vidéo, meilleur audio) ou (None, None, None)."""
    for client in (None, "tv", "web_safari", "mweb"):
        a = ["-J", "https://www.youtube.com/watch?v=" + vid] + (["--extractor-args", "youtube:player_client=" + client] if client else [])
        try:
            p = ytdlp(a, 90)
        except subprocess.TimeoutExpired:
            continue
        if p.returncode != 0 or not p.stdout:
            if re.search(r"private|unavailable|removed|copyright|age", p.stderr or "", re.I):
                return None, None, None
            continue
        info = json.loads(p.stdout)
        fm = info.get("formats") or []
        vids = [x for x in fm if (x.get("vcodec") or "none") != "none" and str(x.get("vcodec")).lower().startswith(CODECS_OK)
                and heq(x) <= 2160 and "premium" not in (x.get("format_note") or "").lower() and x.get("protocol") in ("https", "m3u8_native", "m3u8")]
        auds = [x for x in fm if (x.get("vcodec") or "none") == "none" and (x.get("acodec") or "none") != "none" and "drc" not in str(x.get("format_id"))
                and x.get("protocol") == "https"]
        if not vids:
            continue
        # vidéo : hauteur, HDR, puis débit (HLS 1080p H.264 ~3,2 Mbit/s > DASH ~1,4 Mbit/s) ; https préféré à débit égal
        v = max(vids, key=lambda x: (heq(x), (x.get("dynamic_range") or "SDR") != "SDR", x.get("tbr") or x.get("vbr") or 0, x.get("protocol") == "https"))
        # audio : piste d'origine (pas un doublage auto), puis débit
        a_ = max(auds, key=lambda x: ("original" in (x.get("format_note") or "").lower() or "default" in (x.get("format_note") or "").lower(),
                                     x.get("abr") or x.get("tbr") or 0)) if auds else None
        info["_client"] = client
        return info, v, a_
    return None, None, None


def choisir_video(c):
    """-> dict (vid, version, titre, chaîne, client, format vidéo/audio, hauteur) ou None."""
    f = c["fiche"]
    vus, pool, meilleurs = set(), [], []
    for rang, version in enumerate(ordre_versions(f)):
        for q in requetes(c, version):
            for e in ST.rechercher(q, 10):
                if e.get("id") in vus:
                    continue
                vus.add(e.get("id"))
                s = noter(e, f, c)
                if s is not None:
                    pool.append((s, classe(e.get("title") or "", f), e))
        if version == "vo" and c["type"] == "tv" and f.get("youtube") and f["youtube"] not in vus:
            # bande-annonce de référence de la fiche TMDb (choisie par TMDb pour CE titre : évite le film homonyme d'une série)
            vus.add(f["youtube"])
            pool.append((12, "vf" if f.get("langue") == "fr" else "vo", {"id": f["youtube"], "title": "Bande-annonce de référence TMDb", "channel": "TMDb"}))
        # tous les résultats déjà vus sont classés : une VOSTFR trouvée par la recherche VF compte comme VOSTFR, etc.
        ok = lambda cl: cl == version or (version == "vo" and (cl == "vo" or f.get("langue") == "fr"))
        bons = sorted([x for x in pool if ok(x[1])], key=lambda x: -x[0])
        bons = [x for x in bons if x[0] >= 5][:3]
        if not bons:
            continue
        sondes = []
        for s, cl, e in bons:
            info, v, a_ = sonder(e["id"])
            if not v:
                continue
            sondes.append({"vid": e["id"], "score": s, "version": {"vost": "VOSTFR", "vf": "VF", "vo": "VO"}[version], "titre_video": (e.get("title") or "")[:120],
                           "chaine": e.get("channel") or e.get("uploader") or "", "client": info.get("_client"), "v": v, "a": a_,
                           "hauteur": heq(v), "hdr": (v.get("dynamic_range") or "SDR") != "SDR", "duree": info.get("duration") or e.get("duration") or 0,
                           "taille_estimee": int((v.get("filesize") or v.get("filesize_approx") or (v.get("tbr") or 3000) * 125 * (info.get("duration") or 150))
                                                 + ((a_ or {}).get("filesize") or 3_000_000))})
        if not sondes:
            continue
        top = max(x["score"] for x in sondes)
        choix = max([x for x in sondes if x["score"] >= top - 3], key=lambda x: (min(x["hauteur"], 2160), x["hdr"], x["score"]))
        meilleurs.append(choix)
        if not PRIORITE_4K or choix["hauteur"] >= 2160 or rang == len(ordre_versions(f)) - 1:
            break
    if not meilleurs:
        return None
    if PRIORITE_4K:
        q4 = [x for x in meilleurs if x["hauteur"] >= 2160]
        return q4[0] if q4 else meilleurs[0]
    return meilleurs[0]


# ------------------------------------------------------------------ téléchargement et contrôle
def telecharger(ch, dest_sans_ext, tmp):
    fid = "%s+%s" % (ch["v"]["format_id"], ch["a"]["format_id"]) if ch["a"] else ch["v"]["format_id"]
    base = os.path.join(tmp, os.path.basename(dest_sans_ext))
    derniere = ""
    essais = [(c, fid) for c in [ch.get("client")] + [x for x in (None, "tv", "web_safari") if x != ch.get("client")]]
    # repli : format générique (meilleure vidéo hors AV1 + meilleur audio) si l'identifiant sondé n'est plus proposé à ce client
    essais += [(c, "bv*[vcodec!^=av01][height<=2160]+ba/b[vcodec!^=av01]") for c in (None, "tv")]
    for client, fid in essais:
        for g in glob.glob(base + ".*"):
            os.remove(g)
        a = ["-f", fid, "--merge-output-format", "webm/mp4/mkv", "-N", "4", "--no-part", "--max-filesize", "900M", "-o", base + ".%(ext)s",
             "--postprocessor-args", "Merger+ffmpeg:-c copy", "https://www.youtube.com/watch?v=" + ch["vid"]]
        if client:
            a[0:0] = ["--extractor-args", "youtube:player_client=" + client]
        try:
            p = ytdlp(a, 900)
        except subprocess.TimeoutExpired:
            derniere = "délai dépassé"; continue
        sortis = [g for g in glob.glob(base + ".*") if not g.endswith((".part", ".ytdl", ".temp")) and not re.search(r"\.f\d+[-\w]*\.\w+$", g)]
        if p.returncode == 0 and sortis:
            ext = os.path.splitext(sortis[0])[1]
            final = dest_sans_ext + ext
            shutil.move(sortis[0], final)
            os.chmod(final, 0o644)
            return final
        derniere = ((p.stderr or "").strip().splitlines() or ["échec"])[-1][:200]
        log("   yt-dlp client=%s : %s" % (client or "défaut", derniere))
    raise RuntimeError(derniere or "échec")


def ffprobe(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration,size,bit_rate:stream=codec_type,codec_name,profile,width,height,pix_fmt,"
                        "color_transfer,color_primaries,avg_frame_rate,channels,channel_layout,sample_rate,bit_rate:stream_tags=language", "-of", "json", p],
                       capture_output=True, text=True, timeout=60)
    d = json.loads(r.stdout or "{}")
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), {})
    tr = v.get("color_transfer") or ""
    hdr = "HDR10" if tr == "smpte2084" else ("HLG" if tr == "arib-std-b67" else "SDR")
    h = int(v.get("height") or 0)
    w = int(v.get("width") or 0)
    # « 2160p » = image UHD (largeur 3840, même en 2.39:1 où la hauteur est ~1600)
    reso = "2160p" if w >= 3800 or h >= 2100 else "1440p" if w >= 2500 or h >= 1400 else "1080p" if w >= 1900 or h >= 1060 else "720p" if w >= 1260 or h >= 700 else "%dp" % h
    try:
        fps = round(float(Fraction(v.get("avg_frame_rate") or "0")), 3)   # revue-pm M-7 : plus d'eval() sur la sortie de ffprobe
    except (ZeroDivisionError, ValueError):
        fps = 0
    return {"resolution": reso, "largeur": w, "hauteur": h, "video": v.get("codec_name"), "profil_video": v.get("profile"), "pix_fmt": v.get("pix_fmt"),
            "hdr": hdr, "ips": fps, "audio": a.get("codec_name"), "canaux": a.get("channels"), "audio_hz": int(a.get("sample_rate") or 0),
            "duree_s": round(float((d.get("format") or {}).get("duration") or 0), 1), "taille": int((d.get("format") or {}).get("size") or os.path.getsize(p)),
            "debit_kbps": int(int((d.get("format") or {}).get("bit_rate") or 0) / 1000)}


TRAVAIL = os.path.join(RACINE, ".travail")
IPS_SEANCE = 23.976
MIN_DEBIT_1080 = int(os.environ.get("SEANCE_MIN_DEBIT_1080_KBPS", "40000"))    # 20/12 : 2160p obligatoire ; un 1080p ne passe que s il est « home-cinéma » (> 40 Mbit/s, Blu-ray)


def reencoder_frequence(p, pr, sortie):
    """SEUL réencodage admis (19/12, retour de jmorin : « la qualité vidéo est pas folle ») : fréquence != 23,976 sur une source SDR.
    Image : MÊME définition (jamais d'agrandissement), filtre fps (24 -> 23,976 : une image retirée toutes les ~42 s, son synchrone),
    x265 10 bits preset medium (mesuré équivalent à slow) CRF 14 (quasi sans perte), CPU seulement (conteneur limité à 8 cœurs, nice 19, ionice idle).
    Son : TOUTES les pistes copiées telles quelles (DTS-HD MA, TrueHD, AC3…). Une source HDR n'est jamais réencodée (gardée telle quelle)."""
    t0 = time.time()
    tmp = sortie + ".part.mkv"
    cmd = ["nice", "-n", "19", "ionice", "-c", "3", "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", p,
           "-map", "0:v:0", "-map", "0:a?", "-vf", "fps=24000/1001,format=yuv420p10le", "-c:v", "libx265", "-preset", PRESET_X265, "-crf", "14",
           "-x265-params", "log-level=error:pools=8:frame-threads=2:aq-mode=3:colorprim=bt709:transfer=bt709:colormatrix=bt709:range=limited",
           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-tag:v", "hvc1", "-c:a", "copy", "-f", "matroska", tmp]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=DELAI_REENC)
    except subprocess.TimeoutExpired:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise RuntimeError("délai de %d s dépassé" % DELAI_REENC)
    err = "\n".join(l for l in (r.stderr or "").splitlines() if "set_mempolicy" not in l)
    if r.returncode != 0 or not os.path.exists(tmp):
        if os.path.exists(tmp):
            os.remove(tmp)
        raise RuntimeError("ffmpeg : %s" % (err.strip().splitlines() or ["échec"])[-1][:200])
    os.replace(tmp, sortie)
    os.chmod(sortie, 0o644)
    if os.path.abspath(p) != os.path.abspath(sortie):
        os.remove(p)
    log("   fréquence ramenée à 23,976 en %.0f s (image quasi sans perte, son copié)" % (time.time() - t0))
    return sortie


def ffprobe_audio(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name,profile,channels:stream_tags=language",
                        "-of", "json", p], capture_output=True, text=True, timeout=60)
    return [{"codec": a.get("codec_name"), "profil": a.get("profile"), "canaux": a.get("channels"), "langue": (a.get("tags") or {}).get("language")}
            for a in json.loads(r.stdout or "{}").get("streams", [])]


def qualite_ok(pr):
    """Seuil (19/12) : 2160p natif, ou 1080p home-cinéma (>= 40 Mbit/s) ; jamais d'AV1 ; 20 s à 6 min 40."""
    if not pr["video"] or str(pr["video"]).lower() == "av1" or not 20 <= pr["duree_s"] <= 400:
        return False, "fichier invalide (%s, %s s)" % (pr["video"], pr["duree_s"])
    if pr["largeur"] >= 3800:
        return True, ""
    if pr["largeur"] >= 1900 and pr["debit_kbps"] >= MIN_DEBIT_1080:
        return True, ""
    return False, "qualité insuffisante (%dx%d, %d kbit/s)" % (pr["largeur"], pr["hauteur"], pr["debit_kbps"])


def possede(c):
    """Film déjà dans la bibliothèque (Radarr, fichier présent) : pas de bande-annonce (retour de jmorin le 19/12)."""
    if c["type"] != "movie" or not os.environ.get("RADARR_API_KEY"):
        return False
    try:
        r = urllib.request.Request("%s/api/v3/movie?tmdbId=%d" % (os.environ.get("RADARR_URL", "http://radarr:7878"), c["tmdb"]),
                                   headers={"X-Api-Key": os.environ["RADARR_API_KEY"]})
        return any(x.get("hasFile") for x in json.load(urllib.request.urlopen(r, timeout=15)))
    except Exception:
        return False


def taille_dossier(p):
    return sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(p) for f in fs)


def semaines():
    return sorted(d for d in os.listdir(RACINE) if re.fullmatch(r"\d{4}-S\d\d", d) and os.path.isdir(os.path.join(RACINE, d)))


def purger_sources_utilisees(items, sources):
    """revue-pm I-2 : une source brute (~1,3 Go) n'a plus d'usage une fois la séance publiée : fichier et entrée de sources.json retirés (les non utilisées partent à 7 jours)."""
    f = os.path.join(TRAVAIL, "sources.json")
    for x in items:
        src = sources.get(x["cle"])
        if not src:
            continue
        fp = os.path.join(TRAVAIL, "sources", src["fichier"])
        try:
            if os.path.isfile(fp):
                tai = os.path.getsize(fp)
                os.remove(fp)
                log("source brute purgée après usage : %s (%.1f Go)" % (src["fichier"], tai / 1024 ** 3))
        except OSError as e:
            log("source brute non purgée (%s)" % type(e).__name__)
        sources.pop(x["cle"], None)
    try:
        ecrire_json(f, sources)
    except OSError:
        pass


def purger(courante, simuler):
    m = mercredi()
    for s in semaines():
        man = lire_json(os.path.join(RACINE, s, "seance.json"), {})
        d = jour(man.get("mercredi")) or m
        if s != courante and (m - d).days > GARDE_JOURS:
            log("purge : %s (%d jours)" % (s, (m - d).days))
            if not simuler:
                shutil.rmtree(os.path.join(RACINE, s), ignore_errors=True)
    tot = sum(taille_dossier(os.path.join(RACINE, s)) for s in semaines())
    for s in semaines():
        if tot <= PLAFOND or s == courante:
            break
        t = taille_dossier(os.path.join(RACINE, s))
        log("purge (plafond %.1f Go) : %s" % (PLAFOND / 1024 ** 3, s))
        if not simuler:
            shutil.rmtree(os.path.join(RACINE, s), ignore_errors=True)
        tot -= t
    # 19/12/2026 (résilience) : sources 4K du dossier .travail (≈ 1 Go par titre) jamais purgées jusque-là ; au-delà de GARDE_JOURS elles ne servent plus
    # (la semaine suivante recalcule ses candidats). Un fichier absent est simplement retéléchargé (voir « sources »), jamais d'erreur.
    src = os.path.join(TRAVAIL, "sources")
    GARDE_SOURCES = 7        # revue-pm I-2 : jours (la semaine suivante recalcule ses candidats)
    if os.path.isdir(src):
        for f in os.listdir(src):
            fp = os.path.join(src, f)
            try:
                if os.path.isfile(fp) and time.time() - os.path.getmtime(fp) > GARDE_SOURCES * 86400:
                    log("purge sources : %s (%.1f Go)" % (f, os.path.getsize(fp) / 1024 ** 3))
                    if not simuler:
                        os.remove(fp)
            except OSError:
                pass
    return tot


def ntfy(titre, msg, clic):
    tok, topic = os.environ.get("NTFY_TOKEN", ""), os.environ.get("NTFY_TOPIC", "media")
    if not tok:
        return "pas de jeton ntfy"
    enc = lambda s: "=?UTF-8?B?%s?=" % base64.b64encode(s.encode()).decode()
    try:
        r = urllib.request.Request("%s/%s" % (os.environ.get("NTFY_URL", "http://ntfy:8080"), topic), data=msg.encode(),
                                   headers={"Authorization": "Bearer " + tok, "Title": enc(titre), "Tags": "clapper,popcorn", "Click": clic, "Priority": "3"})
        urllib.request.urlopen(r, timeout=15).read()
        return "envoyée"
    except Exception as e:  # noqa
        return "échec (%s)" % type(e).__name__


# ------------------------------------------------------------------ séance
def classer(cs, hist):
    return [c for c in cs if c["cle"] not in hist and not possede(c)]


def mode_candidats():
    """Étape 1 : liste ordonnée par les goûts (pour seance-sources.py, côté station)."""
    m = mercredi()
    hist = lire_json(os.path.join(RACINE, "historique.json"), {})
    sem = id_semaine(m)
    hist = {k: v for k, v in hist.items() if v.get("semaine") != sem}
    cs = candidats(m)
    for c in cs:
        c["score"] = score(c, m)
    cs = classer(sorted(cs, key=lambda c: -c["score"]), hist)
    os.makedirs(TRAVAIL, exist_ok=True)
    ecrire_json(os.path.join(TRAVAIL, "candidats.json"), {"semaine": sem, "candidats": [
        {"cle": c["cle"], "type": c["type"], "tmdb": c["tmdb"], "titre": c["fiche"].get("titre"), "titre_orig": c["fiche"].get("titre_orig"),
         "annee": c["fiche"].get("annee"), "score": c["score"], "evenement": c["ev"]["texte"]} for c in cs[:20]]})
    log("candidats : %s" % " | ".join("%s %.0f" % (c["fiche"].get("titre"), c["score"]) for c in cs[:12]))
    return 0


def mode_affichage(pr):
    return (pr.get("hdr") != "SDR", 0 if abs((pr.get("ips") or 0) - IPS_SEANCE) < 0.01 else 1)


def composer(simuler, forcer):
    """Compose dans .travail/<sem>.nouveau/ puis bascule d'un coup (I-6) : le manifeste ne cite jamais un fichier absent."""
    m = mercredi()
    sem = id_semaine(m)
    final = os.path.join(RACINE, sem)
    neuf = os.path.join(TRAVAIL, sem + ".nouveau")
    hist_f = os.path.join(RACINE, "historique.json")
    hist = lire_json(hist_f, {})
    if os.path.exists(os.path.join(final, "seance.json")) and not forcer:
        log("séance %s déjà composée : rien à faire (--forcer pour la refaire)" % sem)
        return 0
    hist = {k: v for k, v in hist.items() if v.get("semaine") != sem}
    log("séance %s (mercredi %s), plafond %.1f Go, %s" % (sem, m.isoformat(), PLAFOND / 1024 ** 3, "SIMULATION" if simuler else "APPLICATION"))
    cs = candidats(m)
    for c in cs:
        c["score"] = score(c, m)
    cs = classer(sorted(cs, key=lambda c: -c["score"]), hist)
    log("%d candidats (hors déjà présentés et déjà en bibliothèque) ; tête : %s" % (len(cs), " | ".join("%s %.0f" % (c["fiche"].get("titre"), c["score"]) for c in cs[:10])))
    sources = lire_json(os.path.join(TRAVAIL, "sources.json"), {})
    if not simuler:
        shutil.rmtree(neuf, ignore_errors=True)
        os.makedirs(neuf); os.chmod(neuf, 0o755)
        tmp = os.path.join(neuf, ".tmp"); os.makedirs(tmp)
    total_avant = sum(taille_dossier(os.path.join(RACINE, x)) for x in semaines() if x != sem)
    budget = max(0, PLAFOND - total_avant)
    items, n_series, refus, n_reenc = [], 0, [], 0
    for c in cs:
        if len(items) >= NB:
            break
        if c["type"] == "tv" and n_series >= MAX_SERIES:
            continue
        f = c["fiche"]
        log("-> %s (%s, %s, score %.0f, affinité %d)" % (f.get("titre"), c["type"], c["ev"]["texte"], c["score"], c["affinite"]))
        it = {"cle": c["cle"], "type": c["type"], "tmdb_id": c["tmdb"], "titre": f.get("titre"), "titre_original": f.get("titre_orig"),
              "annee": f.get("annee"), "date_sortie_fr": c["ev"]["date"], "evenement": c["ev"]["texte"], "genres": f.get("genres") or [],
              "reseau": f.get("reseau") if c["type"] == "tv" else None, "affinite": c["affinite"], "raisons": c["raisons"][:2], "score": c["score"],
              "affiche": f.get("poster"), "fond": f.get("fanart"), "resume": (f.get("resume") or "")[:400]}
        nom = "x-" + slug(f.get("titre"))
        src = sources.get(c["cle"])
        p = None
        if src and os.path.exists(os.path.join(TRAVAIL, "sources", src["fichier"])):
            ps = os.path.join(TRAVAIL, "sources", src["fichier"])
            pr = ffprobe(ps)
            ok, pourquoi = qualite_ok(pr)
            log("   The Digital Theater : %s (%s %dx%d %s %.0f i/s, %d kbit/s) %s" % (src["ligne"]["nom"], pr["video"], pr["largeur"], pr["hauteur"], pr["hdr"],
                                                                                  pr["ips"], pr["debit_kbps"], "ok" if ok else "REFUS : " + pourquoi))
            if ok:
                it.update(version="VO", provenance=src["provenance"], titre_video=src["ligne"]["nom"], chaine="The Digital Theater")
                if simuler:
                    p = ps
                else:
                    p = os.path.join(neuf, nom + os.path.splitext(ps)[1])
                    shutil.copy2(ps, p)
        if not p:
            try:
                ch = choisir_video(c)
            except Exception as e:  # noqa
                log("   recherche en échec : %s" % e); ch = None
            if not ch or ch["hauteur"] < 2160:
                why = "pas de source haute qualité (The Digital Theater absent, YouTube %s)" % ("%dp seulement" % ch["hauteur"] if ch else "sans résultat")
                log("   ÉCARTÉ : " + why); refus.append({"titre": f.get("titre"), "raison": why}); continue
            log("   YouTube %s « %s » [%s] %dp%s %s+%s" % (ch["version"], ch["titre_video"][:60], ch["chaine"], ch["hauteur"], " HDR" if ch["hdr"] else "",
                                                       ch["v"].get("vcodec"), (ch["a"] or {}).get("acodec")))
            it.update(version=ch["version"], provenance="YouTube %s (chaîne %s)" % (ch["vid"], ch["chaine"]), titre_video=ch["titre_video"], chaine=ch["chaine"],
                      youtube=ch["vid"])
            if simuler:
                it.update(resolution_annoncee="%dp" % ch["hauteur"]); items.append(it); n_series += c["type"] == "tv"; continue
            try:
                p = telecharger(ch, os.path.join(neuf, nom), tmp)
            except Exception as e:  # noqa
                log("   téléchargement en échec : %s" % e); refus.append({"titre": f.get("titre"), "raison": "téléchargement YouTube en échec"}); continue
        pr = ffprobe(p)
        ok, pourquoi = qualite_ok(pr)
        if not ok:
            log("   ÉCARTÉ : " + pourquoi); refus.append({"titre": f.get("titre"), "raison": pourquoi})
            if not simuler and p.startswith(neuf):
                os.remove(p)
            continue
        source = {k: pr[k] for k in ("resolution", "largeur", "hauteur", "video", "hdr", "ips", "debit_kbps")}
        if not simuler and abs(pr["ips"] - IPS_SEANCE) >= 0.01 and pr["hdr"] == "SDR" and n_reenc >= MAX_REENC:
            log("   réencodage de fréquence NON fait (plafond de %d par passage) : gardé à %.3f i/s" % (MAX_REENC, pr["ips"]))
        elif not simuler and abs(pr["ips"] - IPS_SEANCE) >= 0.01 and pr["hdr"] == "SDR":
            n_reenc += 1
            try:
                p = reencoder_frequence(p, pr, os.path.join(neuf, nom + ".23976.mkv"))
                pr = ffprobe(p)
            except Exception as e:  # noqa
                log("   réencodage de fréquence en échec (%s) : gardé tel quel" % e)
        if pr["taille"] > budget:
            log("   ÉCARTÉ : plafond de taille"); refus.append({"titre": f.get("titre"), "raison": "plafond de taille"})
            if not simuler and p.startswith(neuf):
                os.remove(p)
            continue
        budget -= pr["taille"]
        it.update(pr, source=source, pistes_audio=ffprobe_audio(p), _chemin=p)
        log("   retenu : %s %dx%d %s %s %.3f i/s, %d kbit/s, %s %s can., %.0f s, %.0f Mo" % (pr["resolution"], pr["largeur"], pr["hauteur"], pr["video"], pr["hdr"],
                                                                                         pr["ips"], pr["debit_kbps"], pr["audio"], pr["canaux"], pr["duree_s"], pr["taille"] / 1e6))
        items.append(it); n_series += c["type"] == "tv"
    # ordre de passage : regroupé par mode d'affichage (SDR 23,976 d'abord, puis le reste), goûts à l'intérieur de chaque groupe
    items.sort(key=lambda x: (mode_affichage(x), -x["score"]))
    for i, x in enumerate(items, 1):
        x["rang"] = i
        if not simuler:
            ext = os.path.splitext(x["_chemin"])[1]
            fn = "%02d-%s%s" % (i, slug(x["titre"]), ext)
            os.replace(x["_chemin"], os.path.join(neuf, fn))
            x.update(fichier=fn, chemin_smb="%s/%s/%s" % (SMB, sem, fn), chemin_station="/srv/media/library/seance/%s/%s" % (sem, fn))
        x.pop("_chemin", None)
    n4k = sum(1 for x in items if (x.get("resolution") or x.get("resolution_annoncee")) == "2160p")
    modes = []
    for x in items:
        ips = x.get("ips") or 0
        md = "%s %s %.3f" % (x.get("resolution", "?"), x.get("hdr", "?"), IPS_SEANCE if abs(ips - IPS_SEANCE) < 0.01 else ips)   # 23,979 et 23,976 = même mode HDMI
        if not modes or modes[-1] != md:
            modes.append(md)
    man = {"version": 2, "semaine": sem, "mercredi": m.isoformat(), "genere_le": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "titre": "La séance de la semaine", "nb": len(items), "nb_4k": n4k, "total_octets": sum(x.get("taille", 0) for x in items),
           "modes_affichage": modes, "ecartes": refus,
           "regles": {"priorite": "qualité d'abord (The Digital Theater 4K son sans perte, puis YouTube 2160p natif seulement), à qualité égale VOSTFR puis VO",
                      "reencodage": "jamais d'agrandissement ; seule une fréquence SDR != 23,976 est réencodée (x265 CRF 14, son copié)",
                      "codecs": "jamais AV1 (S922X)"},
           "items": items}
    if simuler:
        log("SIMULATION : %d retenue(s), %d écartée(s). Rien n'a été écrit." % (len(items), len(refus)))
        print(json.dumps(man, ensure_ascii=False, indent=1))
        return 0
    shutil.rmtree(tmp, ignore_errors=True)
    if not items:
        shutil.rmtree(neuf, ignore_errors=True)
        log("aucune bande-annonce de qualité suffisante : séance non publiée (le manifeste courant est conservé)")
        return 1
    ecrire_json(os.path.join(neuf, "seance.json"), man)
    # bascule : ancien dossier de côté, nouveau à sa place, manifeste courant réécrit, puis suppression de l'ancien
    courant = os.path.join(RACINE, "seance.json")
    ancien_man = lire_json(courant, None)
    if ancien_man and ancien_man.get("semaine") != sem:
        ecrire_json(os.path.join(RACINE, ".precedent.json"), ancien_man)
    vieux = os.path.join(TRAVAIL, sem + ".ancien")
    shutil.rmtree(vieux, ignore_errors=True)
    if os.path.isdir(final):
        shutil.move(final, vieux)
    shutil.move(neuf, final)
    ecrire_json(courant, man)
    shutil.rmtree(vieux, ignore_errors=True)
    for x in items:
        hist[x["cle"]] = {"semaine": sem, "titre": x["titre"]}
    ecrire_json(hist_f, hist)
    purger_sources_utilisees(items, sources)
    tot = purger(sem, False)
    gros = taille_dossier(RACINE) / 1024 ** 3
    log("dossier seance/ entier : %.1f Go (budget %.0f Go : semaines %.0f + clips + sources transitoires)" % (gros, TOTAL_GO, PLAFOND / 1024 ** 3))
    if gros > TOTAL_GO:
        log("ALERTE budget : %s" % ntfy("Séance : dossier trop gros", "Le dossier seance/ pèse %.1f Go (budget %.0f Go) : voir clips/ et .travail/." % (gros, TOTAL_GO), WEB))
    log("séance %s publiée : %d bandes-annonces (%d en 2160p), %.2f Go ; dossier séance %.2f Go ; modes : %s" % (
        sem, len(items), n4k, man["total_octets"] / 1024 ** 3, tot / 1024 ** 3, " -> ".join(modes)))
    msg = "\n".join("• %s — %s (%s, %s %s)" % (x["titre"], x["evenement"], x["version"], x.get("resolution", "?"), x.get("hdr", "")) for x in items)
    if os.environ.get("SEANCE_NTFY", "1") != "1":
        log("ntfy : désactivée (SEANCE_NTFY=0)")
    else:
        log("ntfy : " + ntfy("La séance de la semaine est prête", msg + "\n\nElle passera avant le prochain film sur la télé (Kodi), ou ici : " + WEB, WEB))
    return 0


def retour():
    courant = os.path.join(RACINE, "seance.json")
    man = lire_json(courant, None)
    if not man:
        log("aucune séance publiée : rien à annuler"); return 0
    sem = man["semaine"]
    hist_f = os.path.join(RACINE, "historique.json")
    hist = {k: v for k, v in lire_json(hist_f, {}).items() if v.get("semaine") != sem}
    ecrire_json(hist_f, hist)
    shutil.rmtree(os.path.join(RACINE, sem), ignore_errors=True)
    prec = lire_json(os.path.join(RACINE, ".precedent.json"), None)
    if prec and prec.get("semaine") != sem and os.path.isdir(os.path.join(RACINE, prec["semaine"])):
        ecrire_json(courant, prec); log("séance %s retirée ; séance %s remise comme courante" % (sem, prec["semaine"]))
    else:
        os.remove(courant); log("séance %s retirée ; plus de séance courante" % sem)
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour", "--candidats"):
        sys.exit("usage : seance-semaine.py --candidats | --simuler | --appliquer [--forcer] | --retour")
    if not os.path.isdir(RACINE):
        sys.exit("dossier %s absent" % RACINE)
    if a[0] == "--retour":
        sys.exit(retour())
    if a[0] == "--candidats":
        sys.exit(mode_candidats())
    sys.exit(composer(a[0] == "--simuler", "--forcer" in a))
