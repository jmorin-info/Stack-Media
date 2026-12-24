"""mobile_lib.py : outils communs du chantier « Sur ce téléphone » (pwa-20261222, lot 4).

Utilisé DANS les conteneurs media-mobile-flux (remux HLS) et media-mobile-conv (version mobile) : image media-dovi:1 (ffmpeg 8, python 3.13).
Aucune dépendance hors bibliothèque standard. Aucun secret ici.

Règle d'accès (jamais de chemin libre) : le chemin d'un fichier ne vient QUE de Radarr/Sonarr (identifiant) côté media-demandes ;
ici il est re-contrôlé : forme normalisée, racines autorisées (bibliothèque, montage AllDebrid, Trident Films/Séries), résolution des liens
symboliques puis nouveau contrôle de la racine, extension vidéo. Tout le reste est refusé."""
import json, os, re, subprocess

# Racines AUTORISÉES (chemins vus dans les conteneurs ; le Trident n'est monté que pour Films et Séries : « Dossier privé 1 »,
# « Dossier privé 2 », « Dossier privé 3 » n'existent pas dans ces conteneurs).
RACINES = ("/data/library/", "/mnt/debrid/alldebrid/", "/mnt/trident/films/", "/mnt/trident/series/")
EXTENSIONS = {".mkv", ".mp4", ".m4v", ".mov", ".avi", ".ts", ".webm", ".wmv"}
TRADUCTION = (("/data/trident/films/", "/mnt/trident/films/"), ("/data/trident/series/", "/mnt/trident/series/"))   # chemins Radarr/Sonarr -> montage
SOUS_TEXTE = {"subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text"}
LANGUES = {   # nom Radarr/Sonarr de la langue originale -> codes ISO 639 des pistes
    "english": {"eng", "en"}, "french": {"fre", "fra", "fr"}, "japanese": {"jpn", "ja"}, "korean": {"kor", "ko"},
    "spanish": {"spa", "es"}, "german": {"ger", "deu", "de"}, "italian": {"ita", "it"}, "chinese": {"chi", "zho", "zh"},
    "portuguese": {"por", "pt"}, "russian": {"rus", "ru"}, "hindi": {"hin", "hi"}, "danish": {"dan", "da"},
    "swedish": {"swe", "sv"}, "norwegian": {"nor", "no", "nob"}, "dutch": {"dut", "nld", "nl"}, "polish": {"pol", "pl"},
    "turkish": {"tur", "tr"}, "thai": {"tha", "th"}, "arabic": {"ara", "ar"}, "hebrew": {"heb", "he"}, "finnish": {"fin", "fi"},
}
FR, EN = LANGUES["french"], LANGUES["english"]


class Refus(Exception):
    pass


def chemin_sur(p):
    """Chemin renvoyé par Radarr/Sonarr -> chemin RÉEL contrôlé, ou Refus."""
    if not isinstance(p, str) or not p or "\x00" in p or len(p) > 1000:
        raise Refus("chemin invalide")
    for a, b in TRADUCTION:
        if p.startswith(a):
            p = b + p[len(a):]
    if ".." in p.split("/") or os.path.normpath(p) != p:
        raise Refus("chemin non normalisé")
    if not p.startswith(RACINES):
        raise Refus("hors bibliothèque")
    if os.path.splitext(p)[1].lower() not in EXTENSIONS:
        raise Refus("extension non autorisée")
    r = os.path.realpath(p)
    if not r.startswith(RACINES):
        raise Refus("lien hors bibliothèque")
    if os.path.splitext(r)[1].lower() not in EXTENSIONS or not os.path.isfile(r):
        raise Refus("fichier introuvable")
    return r


def langue_codes(nom):
    return LANGUES.get((nom or "").strip().lower())


def _tag(s, k):
    return ((s.get("tags") or {}).get(k) or "").strip()


def _lang(s):
    return _tag(s, "language").lower()


def sonde(chemin, delai=180):
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", chemin],
                       capture_output=True, timeout=delai)
    if r.returncode != 0:
        raise Refus("lecture du fichier impossible")
    return json.loads(r.stdout or b"{}")


def dv_profil(s):
    for sd in s.get("side_data_list") or []:
        if "DOVI" in str(sd.get("side_data_type", "")).upper():
            return sd.get("dv_profile")
    return None


def video_principale(flux):
    vs = [s for s in flux if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")]
    if not vs:
        return None
    return vs[0]


def est_hdr(v):
    return (v.get("color_transfer") or "") in ("smpte2084", "arib-std-b67")


def lisible_hls(v):
    """-> (ok, raison, note). Seuls HEVC et H.264 sont copiés ; Safari refuse le reste (DV profil 5 : couleurs fausses sans la couche DV)."""
    if not v:
        return False, "aucune piste vidéo", ""
    codec, pix = v.get("codec_name"), v.get("pix_fmt") or ""
    dv = dv_profil(v)
    if codec not in ("hevc", "h264"):
        return False, "vidéo %s non lisible par Safari" % (codec or "inconnue"), ""
    if dv == 5:
        return False, "Dolby Vision profil 5 (couleurs fausses sans la couche DV)", ""
    if codec == "h264" and pix not in ("yuv420p", "yuvj420p"):
        return False, "H.264 10 bits non lisible par l'iPhone", ""
    if codec == "hevc" and pix not in ("yuv420p", "yuv420p10le"):
        return False, "HEVC %s non lisible par l'iPhone" % pix, ""
    if int(v.get("interlaced") or 0) or (v.get("field_order") or "progressive") not in ("progressive", "unknown"):
        return False, "vidéo entrelacée", ""
    note = ""
    if dv:
        note = "Dolby Vision profil %s : la couche DV est retirée, l'image s'affiche en HDR10 (ou en SDR selon l'iPhone)." % dv
    elif est_hdr(v):
        note = "HDR copié tel quel : HDR10 ou SDR selon l'iPhone."
    return True, "", note


def choisir_pistes(flux, langue_orig, dossier_fichier=None, nom_base=""):
    """Règles de langue de jmorin (13/12/2026) : prise de vues réelle étrangère = VO + sous-titres FR (sinon EN) ; film ou série français = français,
    sans sous-titres ; animé japonais = japonais + sous-titres FR (sinon EN) ; sinon VF. -> dict audio / sous_titre (+ explication)."""
    audios = [s for s in flux if s.get("codec_type") == "audio"]
    subs = [s for s in flux if s.get("codec_type") == "subtitle"]
    orig = langue_codes(langue_orig)

    def rang(s):
        t = (_tag(s, "title") or "").lower()
        mauvais = any(m in t for m in ("commentary", "commentaire", "audio description", "descriptive", "description audio"))
        codec = {"truehd": 6, "dts": 5, "eac3": 4, "ac3": 3, "aac": 2}.get(s.get("codec_name"), 1)
        return (not mauvais, int(s.get("channels") or 0), codec)

    def audio_de(codes):
        c = [s for s in audios if _lang(s) in codes]
        return max(c, key=rang) if c else None
    a = None
    explication = ""
    if orig and not (orig & FR):
        a = audio_de(orig)
        if a:
            explication = "VO (%s)" % (langue_orig or "").strip()
    elif orig:
        a = audio_de(FR)
        explication = "français"
    if a is None:
        a = audio_de(FR)
        explication = "VF (VO absente)" if a else ""
    if a is None and audios:
        a = next((s for s in audios if (s.get("disposition") or {}).get("default")), audios[0])
        explication = "piste par défaut"
    st = None
    if a is not None and _lang(a) not in FR:
        def texte(s):
            return (s.get("codec_name") in SOUS_TEXTE)

        def cherche(codes):
            c = [s for s in subs if _lang(s) in codes and texte(s)]
            plein = [s for s in c if "forced" not in _tag(s, "title").lower() and "forcé" not in _tag(s, "title").lower()
                     and "sdh" not in _tag(s, "title").lower()] or [s for s in c if "forced" not in _tag(s, "title").lower()]
            return plein[0] if plein else None
        st = cherche(FR)
        sidecar = None
        if st is None and dossier_fichier:
            sidecar = sous_titre_externe(dossier_fichier, nom_base)
        if st is None and sidecar is None:
            st = cherche(EN)
        if st is None and sidecar:
            return {"audio": a, "sous_titre": None, "sous_titre_externe": sidecar, "explication": explication + " + sous-titres FR"}
        if st is not None:
            explication += " + sous-titres %s" % ("FR" if _lang(st) in FR else "EN")
    return {"audio": a, "sous_titre": st, "sous_titre_externe": None, "explication": explication}


def sous_titre_externe(dossier, nom_base):
    """Sous-titre français à côté du fichier (Bazarr : « Film.fr.srt »). Dossier du FICHIER RÉEL ou de l'entrée de bibliothèque."""
    try:
        base = os.path.splitext(nom_base)[0].lower()
        for f in sorted(os.listdir(dossier)):
            l = f.lower()
            if l.startswith(base) and l.endswith(".srt") and re.search(r"\.(fr|fre|fra|french)(\.|$)", l[len(base):]) and "forced" not in l:
                p = os.path.join(dossier, f)
                if os.path.isfile(p) and os.path.getsize(p) < 5_000_000:
                    return p
    except OSError:
        pass
    return None


def index_relatif(flux, s):
    """Numéro de la piste parmi celles de son type (pour -map 0:a:N)."""
    t = s.get("codec_type")
    return [x for x in flux if x.get("codec_type") == t].index(s)


def duree_s(info):
    try:
        return float((info.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        return 0.0


def estimation_mobile(duree, taille_source, hauteur=1080, anime=False):
    """Taille estimée de la version mobile (octets) : H.264 1080p CRF 23 (~4 Mb/s en prises de vues réelles, ~1,6 Mb/s en dessin animé) + AAC 160 kb/s."""
    debit = (1.6e6 if anime else 4.0e6) * (min(hauteur or 1080, 1080) / 1080.0) ** 1.2 + 160e3
    est = duree * debit / 8.0
    if taille_source:
        est = min(est, taille_source * 0.9)
    return int(est)


def nom_propre(titre, suffixe=""):
    t = re.sub(r'[\x00-\x1f/\\:*?"<>|]', " ", titre or "")
    t = re.sub(r"\s+", " ", t).strip(" .")[:150] or "video"
    return t + suffixe
