# -*- coding: utf-8 -*-
"""versions_lib : analyse d'une version (release ou fichier de la médiathèque) pour « Choisir la version » (pwa-versions-20261222).
Fonctions PURES (stdlib, aucun réseau) : utilisées par versions.py (conteneur media-demandes), par scripts/versions-prendre.py
et par les essais hors ligne (scripts/tests/versions/). Règles reprises de la maison, sans les modifier :
  - hiérarchie d'image et de son : scripts/qualite/qualite_lib.py (tier_fichier, dv_annonce, rang_audio) ;
  - règles de langue par type de titre : GUIDE-USAGE § « Règles de langue par type de titre » (media-stream SCORE_LANGUE, qualite_lib.langue_ok) ;
  - ce que la box sait lire : AM6B+ CoreELEC (DV P7 FEL/MEL, P8, P5, HDR10 ; TrueHD Atmos, DTS-HD MA / DTS:X en bitstream vers la barre
    Samsung HW-Q930B par l'eARC de la TV), TV LG C4 (pas de HDR10+ : affiché en HDR10), pas d'AV1 matériel sur le S922X.
Aucun secret ici ; les noms de release sont des DONNÉES (jamais interprétés autrement que par des expressions régulières)."""
import re

# ---------------------------------------------------------------- expressions
RX_DV = re.compile(r"(?<![a-z0-9])(dv|dovi|dolby[ ._-]?vision)(?![a-z0-9])", re.I)
RX_FEL = re.compile(r"(?<![a-z0-9])(fel|dual[ ._-]?layer|full[ ._-]?enhancement)(?![a-z0-9])", re.I)
RX_MEL = re.compile(r"(?<![a-z0-9])(mel|minimal[ ._-]?enhancement)(?![a-z0-9])", re.I)
RX_P7 = re.compile(r"(?<![a-z0-9])(p|profile)[ ._-]?7(\.[0-9])?(?![0-9])", re.I)
RX_P8 = re.compile(r"(?<![a-z0-9])(p|profile)[ ._-]?8(\.[0-9])?(?![0-9])", re.I)
RX_P5 = re.compile(r"(?<![a-z0-9])(p|profile)[ ._-]?5(\.[0-9])?(?![0-9])", re.I)
RX_HYB = re.compile(r"(?<![a-z0-9])hybrid(?![a-z])", re.I)
RX_HDR10P = re.compile(r"hdr10(\+|p(lus)?)(?![a-z0-9])|hdr[ ._-]?10[ ._-]?plus|(?<![a-z0-9])hdr\+", re.I)
RX_HDR = re.compile(r"(?<![a-z0-9])(hdr(10)?|hlg|pq)(?![a-z0-9])", re.I)
RX_REJET = re.compile(r"(?<![a-z0-9])(cam|hdcam|camrip|telesync|hdts|tsrip|telecine|hdtc|dvdscr|screener|r5|workprint|3d|hsbs|h-?sbs|"
                      r"bdmv|iso|br-?disk|bd25|bd50|full[ ._-]?bluray|complete[ ._-]?bluray|upscaled?|ai[ ._-]?upscale)(?![a-z0-9])", re.I)
SERVICES = [("ATVP", "Apple TV+"), ("iT", "iTunes"), ("AMZN", "Amazon"), ("NF", "Netflix"), ("DSNP", "Disney+"), ("HMAX", "Max"), ("MAX", "Max"),
            ("PCOK", "Peacock"), ("PMTP", "Paramount+"), ("HULU", "Hulu"), ("CRAV", "Crave"), ("CR", "Crunchyroll"), ("ADN", "ADN"),
            ("MYCANAL", "Canal+"), ("CANAL", "Canal+"), ("TF1", "TF1+"), ("FRTV", "France TV"), ("ARTE", "Arte"),
            ("NOW", "Now"), ("SKST", "SkyShowtime"), ("STAN", "Stan"), ("MUBI", "MUBI"), ("RKTN", "Rakuten TV"), ("CRIT", "Criterion Channel"),
            ("SHO", "Showtime"), ("STZ", "Starz"), ("AMC", "AMC+"), ("VDL", "Videoland"), ("VIAP", "Viaplay")]   # lot II (C4) : plateforme en clair
EDITIONS = [(r"extended|version[ ._-]?longue|ultimate[ ._-]?(?:cut|edition)|uncut", "Version longue"), (r"director'?s[ ._-]?cut|dc(?![a-z0-9])", "Director's Cut"),
            (r"final[ ._-]?cut", "Final Cut"), (r"unrated", "Non censurée"),
            (r"imax", "IMAX"), (r"theatrical", "Cinéma"), (r"remastered", "Remasterisée"), (r"criterion", "Criterion"), (r"open[ ._-]?matte", "Open Matte")]
LANGUES_NOM = {"fre": "VF", "eng": "anglais", "jpn": "japonais", "spa": "espagnol", "ger": "allemand", "ita": "italien", "kor": "coréen",
               "chi": "chinois", "por": "portugais", "rus": "russe", "dut": "néerlandais", "pol": "polonais", "swe": "suédois", "dan": "danois",
               "nor": "norvégien", "fin": "finnois", "hin": "hindi", "ara": "arabe", "tur": "turc", "cze": "tchèque", "rum": "roumain"}
CODES = {"english": "eng", "french": "fre", "japanese": "jpn", "spanish": "spa", "german": "ger", "italian": "ita", "korean": "kor", "chinese": "chi",
         "portuguese": "por", "russian": "rus", "polish": "pol", "dutch": "dut", "czech": "cze", "romanian": "rum", "swedish": "swe", "danish": "dan",
         "norwegian": "nor", "finnish": "fin", "hindi": "hin", "arabic": "ara", "turkish": "tur", "flemish": "dut", "brazilian": "por"}
ALIAS = {}
for _c, _a in {"fre": "fr fra french vff vfq", "eng": "en english", "spa": "es sp esp spanish", "ger": "de deu german", "ita": "it italian",
               "jpn": "ja jp japanese", "kor": "ko korean", "chi": "zh zho cmn chinese mandarin", "dut": "nl nld dutch", "por": "pt portuguese",
               "rus": "ru russian", "pol": "pl polish", "swe": "sv swedish", "dan": "da danish", "nor": "no nob nno norwegian", "fin": "fi finnish",
               "cze": "cs ces czech", "rum": "ro ron romanian", "hin": "hi hindi", "ara": "ar arabic", "tur": "tr turkish", "und": "unk unknown"}.items():
    for _x in _a.split():
        ALIAS[_x] = _c


def norm_langue(c):
    c = (c or "").strip().lower()
    return ALIAS.get(c, c) if c else "und"


def code_langue(nom):
    n = (nom or "").strip().lower()
    return CODES.get(n) or ALIAS.get(n) or n[:3]


def _mots(nom):
    return " " + re.sub(r"[\[\]()._\-+,]", " ", nom or "") + " "


# pwa-suite-20261224 (lot F, étude source-indexeur A1) : version allégée (HDLight, 4KLight, mHD et variantes) : jamais proposée (règle de jmorin)
RX_LIGHT = re.compile(r"(?<![a-z0-9])(?:ultra[ ._-]?)?(?:hd|4k|uhd|fhd)[ ._-]?light(?![a-z0-9])|(?<![a-z0-9])m[ ._-]?hd(?![a-z0-9])|"
                      r"(?<![a-z0-9])(?:2160|1080|720)p[ ._-]?light(?![a-z0-9])", re.I)


def est_allegee(nom):
    return bool(RX_LIGHT.search(str(nom or "")))


# lot F (A2) : l'étiquette de langue se lit APRÈS le titre et l'année (ou SxxEyy) : « The French Dispatch » en VO n'est pas une VF
RX_REPERE = re.compile(r"(?<![A-Za-z0-9])(?:(?:19|20)\d\d|S\d{1,2}(?:E\d{1,3})?)(?![A-Za-z0-9])")
RX_TECH = re.compile(r"(?i)(?<![a-z0-9])(?:2160p|1080[pi]|720p|480p|4k|uhd|web(?:-?dl|rip)?|blu-?ray|bdrip|remux|hdtv|multi|vostfr|vff|vfq|vf2|vfi|truefrench)(?![a-z0-9])")


def partie_etiquettes(nom):
    """Partie du nom qui suit le titre : après la dernière année ou SxxEyy placée avant la première étiquette technique ; sinon à partir de
    la première étiquette technique ; sinon le nom entier (rien n'est deviné)."""
    n = str(nom or "")
    t = RX_TECH.search(n)
    fin = t.start() if t else len(n)
    rep = [m for m in RX_REPERE.finditer(n) if m.start() < fin]
    if rep:
        return n[rep[-1].end():]
    return n[t.start():] if t else n


# ---------------------------------------------------------------- analyse d'un nom de release
def analyser(nom, taille=0, duree_min=0, langues_arr=None, qualite_arr=None):
    """nom de release (ou de fichier) -> dict des caractéristiques. langues_arr : liste de noms Radarr/Sonarr (« English », « French »…) ;
    qualite_arr : {'name','source','resolution'} de Radarr/Sonarr (sert seulement de repli)."""
    n = nom or ""
    m = _mots(n)
    lo = n.lower()
    qa = qualite_arr or {}
    # résolution
    if re.search(r"2160p|(?<![a-z0-9])4k(?![a-z0-9])|(?<![a-z0-9])uhd(?![a-z0-9])", lo):
        res = 2160
    elif re.search(r"1080[pi]", lo):
        res = 1080
    elif "720p" in lo:
        res = 720
    elif re.search(r"(576|480)[pi]|(?<![a-z0-9])(sd|dvdrip|xvid)(?![a-z0-9])", lo):
        res = 480
    else:
        res = int(qa.get("resolution") or 0)
    # source
    qn = (qa.get("name") or "").lower()
    if re.search(r"remux", lo) or "remux" in qn:
        src = "remux"
    elif RX_LIGHT.search(lo):
        src = "light"
    elif re.search(r"blu-?ray|bdrip|brrip|(?<![a-z0-9])bd(?![a-z0-9])|(?<![a-z0-9])uhd(?![a-z0-9])", lo) or qn.startswith("bluray"):
        src = "bluray"
    elif re.search(r"web-?rip", lo):
        src = "webrip"
    elif re.search(r"web-?dl|(?<![a-z0-9])web(?![a-z0-9])|webdl|(?<![a-z0-9])(atvp|amzn|nf|dsnp|hmax|it)(?![a-z0-9])", m.lower()) or "web" in qn:
        src = "web"
    elif re.search(r"hdtv|pdtv|tvrip|(?<![a-z0-9])tv(?![a-z0-9])", lo) or qn.startswith(("hdtv", "sdtv")):
        src = "hdtv"
    elif re.search(r"dvd", lo):
        src = "dvd"
    elif qn.startswith("dvd"):
        src = "dvd"
    else:
        src = ""          # source non annoncée : on ne l'invente pas
    # image : Dolby Vision et HDR
    dv = None
    if RX_DV.search(n):
        if RX_FEL.search(n):
            dv = "7-FEL"
        elif RX_MEL.search(n):
            dv = "7-MEL"
        elif RX_P7.search(n):
            dv = "7-?"
        elif re.search(r"(?<![a-z0-9])framestor(?![a-z0-9])", lo) and not RX_HYB.search(n):
            dv = "7-?"
        elif RX_P8.search(n) or RX_HYB.search(n):
            dv = "8"
        elif RX_P5.search(n):
            dv = "5"
        else:
            dv = "dv?"
    elif RX_FEL.search(n) and RX_P7.search(n):
        dv = "7-FEL"
    hdr10p = bool(RX_HDR10P.search(n))
    hdr10 = hdr10p or bool(RX_HDR.search(n)) or (dv is not None and src == "remux")
    hlg = bool(re.search(r"(?<![a-z0-9])hlg(?![a-z0-9])", lo))
    if dv == "dv?":       # même convention que qualite_lib.tier_release : DV sans profil = P8 (remux, ou HDR présent), P5 pour un WEB sans HDR
        dv_eff = "8" if (src == "remux" or hdr10 or res < 2160) else ("5" if src in ("web", "webrip") else "8")
    else:
        dv_eff = dv
    # codec vidéo et profondeur
    if re.search(r"(?<![a-z0-9])av1(?![a-z0-9])", lo):
        vc = "AV1"
    elif re.search(r"(?<![a-z0-9])vp9(?![a-z0-9])", lo):
        vc = "VP9"
    elif re.search(r"(?<![a-z0-9])vp8(?![a-z0-9])", lo):
        vc = "VP8"
    elif re.search(r"x265|h[ ._-]?265|hevc", lo):
        vc = "HEVC"
    elif re.search(r"x264|h[ ._-]?264|(?<![a-z0-9])avc(?![a-z0-9])", lo):
        vc = "AVC"
    elif re.search(r"mpeg-?2|vc-?1", lo):
        vc = "MPEG-2/VC-1"
    else:
        vc = "HEVC" if (res >= 2160 or dv or hdr10) else ""
    bits = 10 if re.search(r"10[ ._-]?bits?|hi10p?", lo) else (10 if (dv or hdr10) else None)
    # audio
    audio = audio_txt(n)
    canaux = ""
    mc = re.search(r"(?<![0-9])([1-9])[ ._]([01])(?![0-9])", re.sub(r"(?i)(?<![a-z0-9])(h|x)[ ._]?26[45]|(?<![0-9])(19|20)\d\d(?![0-9])|10[ ._-]?bits?", " ", n))
    if mc:
        canaux = "%s.%s" % (mc.group(1), mc.group(2))
    # langues (nom) puis langues Radarr/Sonarr
    L = langues_nom(n)
    for x in (langues_arr or []):
        c = code_langue(x)
        if c and c not in ("any", "unk", "ori", "und") and c not in L["audio"]:
            L["audio"].append(c)
    if not L["audio"] and L["vo_probable"]:
        L["audio"].append("vo")
    # groupe, édition, service, audiodescription
    g = re.search(r"-([A-Za-z0-9][A-Za-z0-9_.@]{1,24})(?:\.(?:mkv|mp4|webm|avi|ts|m2ts))?\s*$", n.strip())
    groupe = g.group(1) if g else ""
    if groupe.lower() in ("dl", "rip", "hd", "web", "x264", "x265", "h264", "h265", "hevc", "avc"):
        groupe = ""
    edition = next((lib for rx, lib in EDITIONS if re.search(r"(?<![a-z0-9])(?:%s)(?![a-z0-9])" % rx, lo)), "")
    _tags = partie_etiquettes(n)   # lot II : la plateforme se lit après le titre (« Now You See Me » n'est pas Now)
    service = next((lib for code, lib in SERVICES if re.search(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(code), _tags)), "")
    ad = bool(re.search(r"(?<![A-Za-z0-9])(AD|audiodescription|audio[ ._-]?desc)(?![A-Za-z0-9])", n))
    debit = debit_mbits(taille, duree_min)
    a = {"res": res, "source": src, "dv": dv, "dv_eff": dv_eff, "hdr10p": hdr10p, "hdr10": hdr10, "hlg": hlg, "codec": vc, "bits": bits,
         "audio": audio, "canaux": canaux, "audio_rang": rang_audio(audio), "langues": L, "groupe": groupe, "edition": edition,
         "service": service, "ad": ad, "taille": int(taille or 0), "debit": debit, "rejet": bool(RX_REJET.search(n)),
         "proper": bool(re.search(r"(?<![a-z0-9])(proper|repack|rerip)(?![a-z0-9])", lo))}
    a["tier"] = tier(a)
    a["titre_court"] = titre_court(a)
    return a


def audio_txt(nom):
    n = (nom or "").lower().replace("_", " ")
    atmos = "atmos" in n
    if re.search(r"dts[ ._:-]?x(?![a-z0-9])", n):
        return "DTS:X"
    if "truehd" in n or "true-hd" in n or re.search(r"(?<![a-z0-9])mlp(?![a-z0-9])", n):
        return "TrueHD Atmos" if atmos else "TrueHD"
    if re.search(r"dts[ ._-]?hd[ ._-]?ma|dts[ ._-]?hdma|dts[ ._-]?ma(?![a-z0-9])", n):
        return "DTS-HD MA"
    if re.search(r"dts[ ._-]?hd", n):
        return "DTS-HD"
    if re.search(r"e-?ac-?3|ddp|dd\+|(?<![a-z0-9])dd[ ._]?p[ ._]?[257]", n):
        return "DD+ Atmos" if atmos else "DD+"
    if re.search(r"(?<![a-z0-9])dts(?![a-z0-9])", n):
        return "DTS"
    if re.search(r"(?<![a-z0-9])(ac-?3|dd[ ._]?[257][ ._]?[01]|dd)(?![a-z0-9])", n):
        return "Dolby Digital"
    if re.search(r"(?<![a-z0-9])flac(?![a-z0-9])", n):
        return "FLAC"
    if re.search(r"(?<![a-z0-9])(l?pcm)(?![a-z0-9])", n):
        return "PCM"
    if re.search(r"(?<![a-z0-9])opus(?![a-z0-9])", n):
        return "Opus"
    if re.search(r"(?<![a-z0-9])aac(?![a-z0-9])", n):
        return "AAC"
    if re.search(r"(?<![a-z0-9])vorbis(?![a-z0-9])", n):
        return "Vorbis"
    return "DD+ Atmos" if atmos else ""


def rang_audio(a):
    """Même échelle que qualite_lib.rang_audio : TrueHD Atmos 6 > DTS:X 5 > TrueHD 4 > DTS-HD MA = PCM = FLAC 3 > DD+ Atmos 2 > reste 1.
    vague1-20261226 : PCM et FLAC sans perte = 3 comme à la station (avant : 1) ; parité vérifiée par scripts/tests/versions/parite-echelle-test.py.
    « DTS-HD » sans MA reste 1 : audio_txt y range aussi le DTS-HD HRA (avec perte), qu'on ne sait pas distinguer ici. DTS:X reste 5
    (le secours « barre sans DTS » de la station, endormi, n'est pas lisible depuis le conteneur)."""
    return {"TrueHD Atmos": 6, "DTS:X": 5, "TrueHD": 4, "DTS-HD MA": 3, "PCM": 3, "FLAC": 3, "DD+ Atmos": 2}.get(a, 1 if a else 0)


def langues_nom(nom):
    """Langues audio et sous-titres annoncés par le nom. -> {audio:[codes], multi, vf_type, vostfr, st_fr, vo_probable}"""
    m = _mots(partie_etiquettes(nom))   # lot F (A2) : le titre n'est jamais lu comme une langue
    up = m.upper()
    audio, vf = [], None
    multi = bool(re.search(r" MULTI(?! ?SUBS?)", up))
    vostfr = bool(re.search(r" (VOSTFR|SUBFRENCH|VOST|STFR|SUBFR|FASTSUB|FANSUB|SUBFORCED) ", up) or re.search(r" FRENCH SUBS? ", up))   # lot II (A4, A6)
    muet = bool(re.search(r" MUET ", up))   # lot II (A8) : film muet : aucune piste de langue à exiger
    for t, lib in (("VFF", "VFF"), ("TRUEFRENCH", "VFF"), ("VFQ", "VFQ"), ("VQF", "VFQ"), ("VF2", "VF2"), ("VFI", "VFI"), ("VOF", "VOF"), ("VOQ", "VOQ"), ("VFB", "VFB"), ("VF", "VF")):
        if re.search(r" %s " % t, up):
            vf = vf or lib
    if not vf and re.search(r" FRENCH (?!SUBS? )", up) and not vostfr:
        vf = "VF"
    if vf or multi:
        audio.append("fre")
    if vostfr and "fre" in audio and not multi and vf not in ("VOF", "VOQ"):
        audio.remove("fre")
    if re.search(r" (JAP|JAPANESE|JPN) ", up):
        audio.append("jpn")
    if re.search(r" (ENG|ENGLISH|VO) ", up):
        audio.append("eng" if " VO " not in up else "vo")
    if re.search(r" (ITA|ITALIAN) ", up):
        audio.append("ita")
    if re.search(r" (GER|GERMAN) ", up):
        audio.append("ger")
    vo_probable = multi or vostfr or not vf
    return {"audio": audio, "multi": multi, "vf_type": vf, "vostfr": vostfr, "st_fr": True if vostfr else None, "vo_probable": vo_probable, "muet": muet}


def debit_mbits(taille, duree_min):
    try:
        t, d = float(taille or 0), float(duree_min or 0)
    except (TypeError, ValueError):
        return None
    if t <= 0 or d <= 0:
        return None
    return round(t * 8 / (d * 60) / 1e6, 1)


# vague1-20261226 : COPIE EXACTE de scripts/qualite/qualite_lib.tier_fichier (le conteneur media-demandes ne voit que config/demandes/app,
# il ne peut pas l'importer). L'ancienne table d'ici avait dérivé (remux P5 62 contre 72, P7 sans précision 88 contre 92, encode Blu-ray DV
# 52 contre 61...). Toute modification de l'une se reporte dans l'autre : scripts/tests/versions/parite-echelle-test.py compare les deux.
def tier_fichier(hauteur, qualite, dv, hdr):
    q = (qualite or '').lower()
    remux, web, blu = 'remux' in q, ('web' in q), q.startswith('bluray')
    dvp = dv if dv else 'aucun'
    if hauteur >= 2000 or '2160' in q:
        if remux:
            if dvp == '7-FEL': return 100.0
            if dvp == '7-?': return 92.0
            if dvp == '7-MEL': return 90.0
            if dvp == '8': return 80.0
            if dvp.startswith('autre') or dvp == '?': return 78.0
            if dvp == '5': return 72.0
            return 70.0 if hdr in ('HDR10', 'HLG') else 65.0
        src = 1.0 if blu else (0.5 if 'webrip' not in q else 0.0)
        if dvp == '5': return 56.0 + src
        if dvp not in ('aucun',): return 60.0 + src
        return (48.0 if hdr in ('HDR10', 'HLG') else 42.0) + src
    if hauteur >= 1000 or '1080' in q:
        return 40.0 if remux else (30.0 if blu else 25.0)
    if hauteur >= 700 or '720' in q:
        return 15.0
    return 5.0 if (hauteur or q not in ('', 'unknown')) else 0.0


NOM_QUALITE = {"remux": "Remux", "bluray": "Bluray", "light": "Bluray", "web": "WEBDL", "webrip": "WEBRip", "hdtv": "HDTV", "dvd": "DVD"}


def qualite_radarr(a):
    """Nom de qualité à la Radarr (Remux-2160p, Bluray-1080p, WEBDL-2160p, WEBRip-720p, HDTV-1080p, DVD) déduit de l'analyse ; '' si source inconnue."""
    src, res = NOM_QUALITE.get(a.get("source") or ""), a.get("res") or 0
    if not src:
        return ""
    return src if src == "DVD" or not res else "%s-%dp" % (src, res)


def tier(a):
    """Rang d'image : échelle de qualite_lib.tier_fichier (100 = remux 4K DV FEL … 5 = SD). Une version allégée (« light ») est rangée un
    demi-palier sous l'encode Blu-ray, comme un fichier allégé possédé à la station (qualite_lib.etat_film, erreurs-optimisation-20261225 F2)."""
    hdr = "HDR10" if a.get("hdr10") else ("HLG" if a.get("hlg") else "SDR")
    t = tier_fichier(a.get("res") or 0, qualite_radarr(a), a.get("dv_eff") or "aucun", hdr)
    return t - 0.5 if a.get("source") == "light" and t > 0 else t


# ---------------------------------------------------------------- libellés
def res_txt(res):
    return "4K" if res >= 2160 else "1080p" if res >= 1080 else "720p" if res >= 720 else "SD" if res else ""


SOURCE_TXT = {"remux": "Remux", "bluray": "Blu-ray", "light": "Light", "web": "WEB", "webrip": "WEBRip", "hdtv": "TV", "dvd": "DVD"}
SOURCE_LONG = {"remux": "Remux (copie intégrale du disque, sans recompression)", "bluray": "Blu-ray réencodé", "light": "Encodage léger (taille réduite)",
               "web": "WEB-DL (fichier d'une plateforme, sans réencodage)", "webrip": "WEBRip (capture d'une plateforme, réencodée)", "hdtv": "Enregistrement TV",
               "dvd": "DVD"}


def hdr_txt(a):
    dv = a.get("dv")
    if dv:
        return {"7-FEL": "Dolby Vision FEL", "7-MEL": "Dolby Vision MEL", "7-?": "Dolby Vision P7", "8": "Dolby Vision P8", "5": "Dolby Vision P5"}.get(dv, "Dolby Vision")
    if a.get("hdr10p"):
        return "HDR10+"
    if a.get("hdr10"):
        return "HDR10"
    if a.get("hlg"):
        return "HLG"
    return ""


def titre_court(a):
    r = res_txt(a["res"])
    s = SOURCE_TXT.get(a["source"], "")
    tete = " ".join(x for x in (r, s) if x) or "Version"
    return " · ".join(x for x in (tete, hdr_txt(a), a.get("audio") or "") if x)


def taille_txt(o):
    try:
        o = float(o or 0)
    except (TypeError, ValueError):
        return ""
    if o <= 0:
        return ""
    return ("%.1f Go" % (o / 1e9)).replace(".", ",") if o >= 1e9 else "%d Mo" % max(1, round(o / 1e6))


def langues_txt(L, orig=""):
    """-> texte court : « VF + VO », « VO + ST FR », « VF seule », « VO (anglais) »…"""
    if L.get("muet") and not L.get("audio"):
        return "Film muet"
    au = [x for x in L.get("audio", []) if x not in ("und",)]
    vf = "fre" in au
    autres = [x for x in au if x not in ("fre",)]
    vo_nom = LANGUES_NOM.get(orig, "") if orig and orig != "fre" else ""
    if L.get("multi") or (vf and autres):
        t = "VF + VO"
        if L.get("vf_type") in ("VFQ", "VF2", "VFI", "VFB"):
            t += " (%s)" % L["vf_type"]
        return t
    if L.get("vostfr"):
        return "VO + ST FR"
    if vf:
        return "VF" if orig == "fre" else ("VF seule" if orig else "VF")
    if autres:
        nm = [LANGUES_NOM.get(x, x) for x in autres if x != "vo"]
        return "VO" + (" (%s)" % ", ".join(nm[:2]) if nm else (" (%s)" % vo_nom if vo_nom else ""))
    return "langue non indiquée"


# ---------------------------------------------------------------- règles de langue de la maison
def categorie(orig, genres):
    """orig : code langue originale (fre, eng, jpn…) ; genres : liste de noms (anglais Radarr/Sonarr ou français)."""
    g = {x.lower() for x in (genres or [])}
    anim = "animation" in g or "anime" in g
    if orig == "fre":
        return "fr"
    if anim and orig == "jpn":
        return "anime"
    if anim:
        return "dessin_anime"
    return "vo"


def langue_regle(a, orig, genres):
    """-> (niveau, texte). niveau : 'conforme' | 'acceptable' | 'hors' (hors des règles de jmorin pour ce type de titre)."""
    cat = categorie(orig, genres)
    L = a["langues"]
    au = set(L.get("audio") or [])
    vf = "fre" in au
    vo = bool(L.get("multi") or L.get("vostfr") or (orig and orig in au) or (au - {"fre"}) or not vf)
    if cat == "fr":
        if vf or not au:
            return "conforme", "Film français : en français, comme prévu"
        return "hors", "Film français sans piste française annoncée"
    if cat == "anime":
        if L.get("multi") or L.get("vostfr"):
            return "conforme", "Japonais avec sous-titres FR (ou VF en plus) : conforme à tes règles"
        if vo:
            return "acceptable", "Japonais seul : sous-titres français ajoutés ensuite tout seuls"
        return "hors", "VF seule : dernier recours pour un animé japonais"
    if cat == "dessin_anime":
        if L.get("multi") or (vf and vo):
            return "conforme", "VF + VO : ce que tu préfères pour un dessin animé"
        if vo:
            return "acceptable", "VO seule : pas de VF pour les enfants"
        return "hors", "VF seule : la VO manque"
    if L.get("multi") or L.get("vostfr"):
        return "conforme", "VO avec sous-titres FR possibles : conforme à tes règles"
    if vo:
        return "conforme", "VO : sous-titres français ajoutés tout seuls s'ils manquent"
    return "hors", "VF seule : dernier recours pour un titre étranger"


# ---------------------------------------------------------------- ce que la box et la TV savent lire
SEUIL_DEBIT_INFO, SEUIL_DEBIT_ATTENTION = 50.0, 80.0


def compat_box(a):
    """-> {niveau: ok|info|attention|non, notes: [textes courts], court: texte du premier niveau}"""
    notes, niv = [], 0      # 0 ok, 1 info, 2 attention, 3 non
    lo = a
    if lo.get("rejet"):
        notes.append("Format refusé par la maison (3D, image disque ISO/BDMV, caméra ou version gonflée)")
        niv = 3
    if lo.get("codec") == "AV1":
        notes.append("AV1 : la box (processeur S922X) ne le décode pas, lecture impossible ou saccadée")
        niv = 3
    if lo.get("codec") == "AVC" and lo.get("bits") == 10 and not lo.get("dv") and not lo.get("hdr10"):
        notes.append("H.264 10 bits : décodé sans aide matérielle, saccades possibles")
        niv = max(niv, 2)
    d = lo.get("debit")
    if not _fini(d):
        d = None        # NaN, infini, texte : non mesuré (un débit infini faisait planter le « %d »)
    if d and d >= SEUIL_DEBIT_ATTENTION:
        notes.append("Débit très élevé (%d Mb/s) : en streaming, démarrage lent et coupures possibles sur le Wi-Fi de la box" % d)
        niv = max(niv, 2)
    elif d and d >= SEUIL_DEBIT_INFO:
        notes.append("Débit élevé (%d Mb/s) : démarrage un peu plus lent en streaming" % d)
        niv = max(niv, 1)
    dv = lo.get("dv")
    if dv == "7-FEL":
        notes.append("Dolby Vision FEL : lu par la box (CoreELEC), affiché en Dolby Vision par la TV")
    elif dv == "5":
        notes.append("Dolby Vision P5 : bien lu par la box et la TV ; sur iPhone, « Regarder ici » n'est pas proposé")
        niv = max(niv, 1)
    elif dv == "dv?":
        notes.append("Dolby Vision sans profil annoncé : vérifié à l'arrivée (profil réel lu dans le fichier)")
        niv = max(niv, 1)
    if lo.get("hdr10p") and not dv:
        notes.append("HDR10+ : la TV LG ne le gère pas, l'image s'affiche en HDR10")
        niv = max(niv, 1)
    au = lo.get("audio")
    if au == "DTS:X":
        notes.append("DTS:X : transmis tel quel à la barre Samsung, qui le décode")
    elif au in ("FLAC", "PCM"):
        notes.append("%s : son décodé par la box (16 bits), sans perte audible" % au)
        niv = max(niv, 1)
    elif au in ("Opus", "Vorbis"):
        notes.append("Son %s : stéréo décodé par la box (pas de son multicanal)" % au)
        niv = max(niv, 1)
    court = {0: "Lu parfaitement par la box", 1: "Lu par la box (détail ci-dessous)", 2: "Lecture délicate sur la box", 3: "Pas lisible par la box"}[niv]
    return {"niveau": ["ok", "info", "attention", "non"][niv], "notes": notes, "court": court}


# ---------------------------------------------------------------- classement, recommandation
def _fini(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and x not in (float("inf"), float("-inf"))


def cle_qualite(v):
    """(tier, rang son, score, taille) ; une valeur absente, NaN ou infinie compte 0 (non mesuré : un NaN rendait le choix dépendant de l'ordre)."""
    return tuple(v.get(k) if _fini(v.get(k)) else 0 for k in ("tier", "audio_rang", "score", "taille"))


def recommander(versions):
    """Ce que la maison prendrait : lisible tout de suite (en cache ou déjà là), règles de langue respectées, lisible par la box, puis
    la meilleure image, le meilleur son, le score de la maison. -> id de la version recommandée, ou None."""
    def ok(v):
        return v.get("cache") in ("oui", "local") and v.get("langue_niveau") != "hors" and (v.get("compat") or {}).get("niveau") != "non"
    cands = [v for v in versions if ok(v)]
    if not cands:
        return None
    pref = [v for v in cands if v.get("langue_niveau") == "conforme"] or cands
    return max(pref, key=cle_qualite)["id"]


def trier(versions, ordre="recommandee"):
    if ordre == "taille":
        return sorted(versions, key=lambda v: -(v.get("taille") or 0))
    if ordre == "qualite":
        return sorted(versions, key=lambda v: tuple(-x for x in cle_qualite(v)))
    rang_cache = {"local": 0, "oui": 0, "inconnu": 1, "non": 2}
    rang_lang = {"conforme": 0, "acceptable": 1, "hors": 2}
    return sorted(versions, key=lambda v: (not v.get("recommandee"), not v.get("actuelle"), rang_cache.get(v.get("cache"), 1),
                                           rang_lang.get(v.get("langue_niveau"), 1), tuple(-x for x in cle_qualite(v))))


# lot « erreurs et mots » (G4) : phrases simples, sans jargon
REJETS_FR = [(r"not enough seeders", "Trop rare pour arriver vite."), (r"is not wanted in profile", "Pas dans la qualité voulue."),
             (r"below .*minimum", "Moins bien notée que les autres."), (r"not an upgrade|existing file", "Pas meilleure que la tienne."),
             (r"larger than|maximum size", "Trop grosse pour la maison."), (r"smaller than|minimum size", "Trop petite pour être de bonne qualité."),
             (r"ignored terms|must not contain", "Écartée par les règles de la maison."), (r"blocklist", "Déjà essayée, elle n'a pas marché."),
             (r"already in queue|in queue", "Déjà en route."), (r"unknown movie|unknown series|wrong", "Titre mal reconnu."),
             (r"language", "Pas dans une langue de la maison.")]


def rejets_fr(rejections):
    out = []
    for r in rejections or []:
        t = next((lib for rx, lib in REJETS_FR if re.search(rx, r or "", re.I)), None)
        if t and t not in out:
            out.append(t)
    return out[:4]
