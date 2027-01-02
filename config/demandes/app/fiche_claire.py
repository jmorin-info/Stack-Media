# -*- coding: utf-8 -*-
"""fiche_claire : « Ton fichier » sur la fiche d'un film ou d'un épisode PRÉSENT chez toi (vague 4, 27/12/2026, demande de jmorin).

GET /w/fiche-claire?type=movie&tmdb=N            (auth web, lecture seule)
GET /w/fiche-claire?type=tv&tmdb=N&s=S&e=E
  -> {ok, present, lignes[{cle image|son|langues|st_fr|taille|fel, terme, valeur, note, verifie}], source}
     fel (lot E, 30/12) : film au catalogue public des disques FEL, adultes seulement ; information, jamais une version proposée.
     present=false : pas de fichier chez toi (la page n'affiche rien).

Règle : seulement ce que la station a MESURÉ sur le fichier présent ; jamais le nom du fichier. Une donnée non mesurée vaut « Non vérifié ».
Sources (toutes déjà tenues par d'autres, lues ici sans rien écrire ni rien demander au réseau) :
  - fiche du fichier tenue par le gestionnaire de films / séries (lecture du fichier à son arrivée : définition, plage dynamique, première
    piste audio, langues des pistes, sous-titres intégrés, taille) : options.arr_titre / options.episodes_sonarr (mémoire courte existante) ;
  - /data/qualite/fiche-image.json (lecture complète des fichiers Dolby Vision : profil, couche, toutes les pistes audio, sous-titres
    avec l'indicateur « forcés ») ; prise seulement si la taille du fichier n'a pas changé depuis la lecture ;
  - /data/qualite-fiches.json (profil Dolby Vision lu dans le fichier, par nom de fichier exact et taille) ;
  - /data/pistes-audio.json (toutes les pistes audio mesurées, par fichier exact) ;
  - sous-titres posés à côté du fichier (« nom.fr.srt », « nom.fr.forced.srt ») : lecture du dossier seulement ;
  - /data/home-cinema/chaine-decodage.json (ce que la TV et la barre font d'un format, relevé de la station) : une note courte.
Rien ne cherche, ne compare ni ne propose de version. Aucun réencodage."""
import json, os, re, sys, threading, time, urllib.parse

DATA = os.environ.get("REPERES_DATA", "/data")
FICHE_IMAGE = os.environ.get("FICHE_IMAGE", os.path.join(DATA, "qualite", "fiche-image.json"))
QUALITE_FICHES = os.environ.get("QUALITE_FICHES", os.path.join(DATA, "qualite-fiches.json"))
PISTES = os.environ.get("PISTES_AUDIO", os.path.join(DATA, "pistes-audio.json"))
CHAINE = os.environ.get("CHAINE_DECODAGE", os.path.join(os.environ.get("HOME_CINEMA_DOSSIER", os.path.join(DATA, "home-cinema")), "chaine-decodage.json"))
# chemins du gestionnaire -> montages de la page (mêmes correspondances que options.srt_voisins)
MONTAGES = (("/data/trident/films/", "/mnt/trident/films/"), ("/data/trident/series/", "/mnt/trident/series/"))
NV = "Non vérifié"
_C, _V = {}, threading.Lock()

LANGUES = {"fre": "français", "eng": "anglais", "jpn": "japonais", "spa": "espagnol", "ita": "italien", "ger": "allemand", "kor": "coréen",
           "rus": "russe", "hin": "hindi", "dan": "danois", "swe": "suédois", "nor": "norvégien", "por": "portugais", "chi": "chinois",
           "dut": "néerlandais", "pol": "polonais", "cze": "tchèque", "hun": "hongrois", "tha": "thaï", "ara": "arabe", "tur": "turc",
           "gre": "grec", "heb": "hébreu", "fin": "finnois", "cat": "catalan", "ukr": "ukrainien", "vie": "vietnamien", "ind": "indonésien",
           "tam": "tamoul", "tel": "télougou", "rum": "roumain", "lat": "latin"}
CODES = {"fra": "fre", "fr": "fre", "french": "fre", "français": "fre", "francais": "fre", "en": "eng", "english": "eng", "ja": "jpn",
         "japanese": "jpn", "es": "spa", "spanish": "spa", "it": "ita", "italian": "ita", "de": "ger", "deu": "ger", "german": "ger",
         "ko": "kor", "korean": "kor", "ru": "rus", "russian": "rus", "pt": "por", "portuguese": "por", "zh": "chi", "zho": "chi",
         "chinese": "chi", "nl": "dut", "nld": "dut", "dutch": "dut", "sv": "swe", "swedish": "swe", "da": "dan", "danish": "dan",
         "no": "nor", "nb": "nor", "norwegian": "nor", "pl": "pol", "polish": "pol", "cs": "cze", "ces": "cze", "hu": "hun", "hi": "hin",
         "hindi": "hin", "ar": "ara", "tr": "tur", "el": "gre", "ell": "gre", "he": "heb", "fi": "fin", "ron": "rum", "ro": "rum"}
VIDES = ("", "und", "zxx", "mul", "unknown", "mis")
# familles de son : (nom en mots, sans perte, objets 3D, clé de chaine-decodage.json, rang)
FAM = {"truehd_atmos": ("Dolby Atmos", True, True, "truehd_atmos", 9), "dtsx": ("DTS:X", True, True, "dtsx", 8),
       "truehd": ("Dolby TrueHD", True, False, "truehd", 7), "dtshd_ma": ("DTS-HD Master Audio", True, False, "dtshd_ma", 7),
       "pcm": ("PCM", True, False, "lpcm8", 6), "flac": ("FLAC", True, False, None, 6), "ddp_joc": ("Dolby Atmos", False, True, "ddp_joc", 5),
       "dtshd_hra": ("DTS-HD High Resolution", False, False, "dtshd_hra", 4), "ddp": ("Dolby Digital Plus", False, False, "ddp", 3),
       "dts": ("DTS", False, False, "dts", 3), "ac3": ("Dolby Digital", False, False, "ddp", 2), "aac": ("AAC", False, False, None, 1),
       "mp3": ("MP3", False, False, None, 0), "autre": ("", False, False, None, 0)}


# ---------------------------------------------------------------- lectures (mémoire par date de fichier ; illisible = absent)
def _json(chemin):
    try:
        m = os.stat(chemin).st_mtime
    except OSError:
        return None
    with _V:
        c = _C.get(chemin)
        if c and c[0] == m:
            return c[1]
    try:
        with open(chemin, encoding="utf-8") as f:
            v = json.load(f)
    except (OSError, ValueError):
        v = None
    with _V:
        _C[chemin] = (m, v)
    return v


def _index(chemin, faire):
    """Index construit une fois par version du fichier (mtime)."""
    d = _json(chemin)
    cle = "idx:" + chemin
    with _V:
        c = _C.get(cle)
        if c and c[0] is d:
            return c[1]
    try:
        v = faire(d) if isinstance(d, dict) else {}
    except Exception:
        v = {}
    with _V:
        _C[cle] = (d, v)
    return v


def _idx_fiche_image(d):
    out = {}
    for k, x in (d.get("titres") or {}).items():
        if not isinstance(x, dict):
            continue
        p = str(k).split(":")
        if len(p) == 3 and p[1].isdigit() and p[2].isdigit():
            out[(p[0], int(p[1]))] = (int(p[2]), x)
    return out


def _idx_pistes(d):
    return {os.path.basename(str(k)): v for k, v in d.items() if isinstance(v, dict)}


def fiche_image(service, fid, taille):
    """Lecture complète du fichier (Dolby Vision) si la taille n'a pas changé depuis ; None sinon."""
    x = _index(FICHE_IMAGE, _idx_fiche_image).get((service, fid))
    return x[1] if x and taille and x[0] == taille and isinstance(x[1].get("image"), dict) else None


def qualite_fiche(nom, taille):
    f = ((_json(QUALITE_FICHES) or {}).get("fiches") or {}) if isinstance(_json(QUALITE_FICHES), dict) else {}
    x = f.get(nom) if isinstance(f, dict) else None
    return x if isinstance(x, dict) and (not x.get("taille") or x.get("taille") == taille) else None


def pistes(nom):
    return _index(PISTES, _idx_pistes).get(nom)


def chaine():
    d = _json(CHAINE)
    return d if isinstance(d, dict) else {}


def srt_voisins(chemin):
    """[(langue, forcés, malentendants)] des sous-titres posés à côté du fichier, ou None si le dossier n'est pas lisible."""
    h = str(chemin or "")
    if not h:
        return None
    for a, b in MONTAGES:
        if h.startswith(a):
            h = b + h[len(a):]
    d, base = os.path.split(h)
    racine = os.path.splitext(base)[0]
    try:
        noms = os.listdir(d)
    except OSError:
        return None
    out = []
    for n in noms:
        if not n.startswith(racine + ".") or not re.search(r"\.(srt|ass|ssa|sup|sub)$", n, re.I):
            continue
        parts = [x for x in n[len(racine) + 1:].lower().split(".")[:-1] if x]
        lg = next((code(x) for x in parts if code(x) in LANGUES), "")
        if lg:
            out.append((lg, any(x in ("forced", "force", "forces") for x in parts), any(x in ("hi", "sdh", "cc") for x in parts)))
    return out


# ---------------------------------------------------------------- mots [purs]
def code(x):
    x = str(x or "").strip().lower()
    x = CODES.get(x, x)
    return "" if x in VIDES else x


def codes(liste):
    return [c for c in dict.fromkeys(code(x) for x in liste or []) if c]


def nom_langue(c):
    return LANGUES.get(c, c)


def famille(t):
    t = str(t or "").lower()
    if "atmos" in t and "truehd" in t:
        return "truehd_atmos"
    if re.search(r"dts[-: ]?x\b|dts:x", t):
        return "dtsx"
    if "truehd" in t:
        return "truehd"
    if re.search(r"dts[- ]?hd ma|master audio", t):
        return "dtshd_ma"
    if re.search(r"dts[- ]?hd hra|high resolution", t):
        return "dtshd_hra"
    if "atmos" in t and re.search(r"e-?ac-?3|eac3|dd\+|ddp|digital plus", t):
        return "ddp_joc"
    if re.search(r"e-?ac-?3|eac3|dd\+|ddp|digital plus", t):
        return "ddp"
    if re.search(r"\bdts", t):
        return "dts"
    if re.search(r"\bac-?3\b|dolby digital", t):
        return "ac3"
    if "flac" in t:
        return "flac"
    if "pcm" in t:
        return "pcm"
    if "aac" in t:
        return "aac"
    if "mp3" in t or "mpeg audio" in t:
        return "mp3"
    return "autre" if t.strip() else ""


def canaux(c):
    """8 -> « 7.1 », 6 -> « 5.1 », 7.1 -> « 7.1 », 2 -> « stéréo », 1 -> « mono » ; illisible -> ""."""
    try:
        f = float(c)
    except (TypeError, ValueError):
        return ""
    if f <= 0 or f > 24:
        return ""
    if f == int(f) and f >= 3:
        n = int(f)
        f = {8: 7.1, 7: 6.1, 6: 5.1, 3: 2.1}.get(n, f)
    if f in (1, 1.0):
        return "mono"
    if f in (2, 2.0):
        return "stéréo"
    return ("%.1f" % f)


def piste_txt(fam, can):
    """(famille, canaux) -> « Dolby Atmos 7.1, sans perte » ; famille inconnue -> ""."""
    if not fam or fam not in FAM:
        return ""
    nom, sp, obj, _, _ = FAM[fam]
    if fam == "autre":
        return ""
    t = (nom + " " + canaux(can)).strip()
    if fam == "truehd_atmos":
        t += " (TrueHD)"
    elif fam == "ddp_joc":
        t += " (Dolby Digital Plus)"
    return t + (", sans perte" if sp else "")


def rang(p):
    try:
        c = float(p.get("can") or 0)
    except (TypeError, ValueError):
        c = 0.0
    return (FAM.get(p["fam"], FAM["autre"])[4], c)


def taille_txt(o):
    try:
        o = float(o or 0)
    except (TypeError, ValueError):
        return ""
    if o <= 0:
        return ""
    if o >= 1e12:
        return ("%.2f To" % (o / 1e12)).replace(".", ",")
    if o >= 10e9:
        return "%d Go" % round(o / 1e9)
    if o >= 1e9:
        return ("%.1f Go" % (o / 1e9)).replace(".", ",").replace(",0 ", " ")
    return "%d Mo" % max(1, round(o / 1e6))


def date_fr(t):
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)", str(t or ""))
    return "%s/%s" % (m.group(3), m.group(2)) if m else ""


def definition(larg, haut):
    if larg >= 3200 or haut >= 1800:
        return "4K"
    if larg >= 1800 or haut >= 1000:
        return "Full HD 1080p"
    if larg >= 1200 or haut >= 700:
        return "HD 720p"
    return "Définition standard" if (larg or haut) else ""


# ---------------------------------------------------------------- calcul [pur] : tout arrive en paramètres
def calcul(fichier, fi=None, qf=None, pa=None, srt=None, ch=None):
    """fichier : fiche du gestionnaire ({size, mediaInfo{…}}) ; fi : fiche-image (lecture complète) ; qf : qualite-fiches ; pa : pistes-audio ;
    srt : sous-titres à côté (liste, ou None si non lisible) ; ch : chaine-decodage. -> {lignes, source}."""
    f = fichier if isinstance(fichier, dict) else {}
    mi = f.get("mediaInfo") if isinstance(f.get("mediaInfo"), dict) else {}
    img = fi.get("image") if isinstance(fi, dict) and isinstance(fi.get("image"), dict) else None
    ch = ch if isinstance(ch, dict) else {}
    sources = []

    # ---- image
    larg = haut = 0
    try:
        larg, haut = [int(x) for x in str(mi.get("resolution") or "").lower().split("x")]
    except ValueError:
        larg = haut = 0
    if img and isinstance(img.get("res"), int) and not isinstance(img.get("res"), bool) and img["res"] > 0 and not (larg or haut):
        haut = img["res"]
    df = definition(larg, haut)
    dyn, note_i = "", ""
    tv = str(((ch.get("image") or {}).get("tv")) or "") if isinstance(ch.get("image"), dict) else ""
    fel_ok = (ch.get("image") or {}).get("fel_traitee") if isinstance(ch.get("image"), dict) else None
    prof = ""
    if img:
        p, c = str((fi or {}).get("profil") or ""), str((fi or {}).get("couche") or "")
        if p and p != "aucun":
            prof = p + (" " + c if c in ("FEL", "MEL") else "")
        elif p == "aucun":
            prof = "-"
    if not prof and isinstance(qf, dict) and qf.get("dv"):
        prof = {"7-FEL": "7 FEL", "7-MEL": "7 MEL", "8": "8", "5": "5"}.get(str(qf["dv"]), "")
    drt = str(mi.get("videoDynamicRangeType") or "").upper()
    hf = str((img or {}).get("hdr_format") or "")
    est_dv = (prof not in ("", "-")) or "DOLBY VISION" in hf.upper() or bool(re.search(r"\bDV\b|DOVI", drt))
    hdr10p = bool((img or {}).get("hdr10plus")) or "HDR10PLUS" in drt.replace("+", "PLUS")
    if est_dv and prof != "-":
        dyn = "Dolby Vision" + (" profil " + prof if prof else " (profil non vérifié)")
        if "dolby vision" in tv.lower():
            note_i = "Ta TV l'affiche en Dolby Vision"
            if prof.endswith("FEL") and fel_ok is not True:
                note_i += " ; la couche complète (FEL) : prise en compte par la box à vérifier"
    elif hdr10p:
        dyn = "HDR10+"
        if re.search(r"pas de hdr10\+", tv, re.I):
            note_i = "Ta TV l'affiche en HDR10 (elle ne lit pas le HDR10+)"
    elif "HDR" in drt or "2086" in hf or "HLG" in drt:
        dyn = "HLG" if "HLG" in drt else "HDR10"
        if re.search(r"\b%s\b" % dyn, tv):
            note_i = "Ta TV l'affiche en %s" % dyn
    elif mi and (larg or haut):
        dyn = "image standard (SDR)"
    mesure_image = bool(df)
    if mesure_image:
        v = " · ".join(x for x in (df, dyn) if x)
        l_image = {"cle": "image", "terme": "Image", "valeur": v, "note": note_i, "verifie": True}
    else:
        l_image = {"cle": "image", "terme": "Image", "valeur": NV, "note": "", "verifie": False}

    # ---- pistes audio mesurées : lecture complète, sinon pistes-audio, sinon première piste du gestionnaire
    P = []
    if img and isinstance(img.get("audio"), list):
        for a in img["audio"]:
            if isinstance(a, dict):
                P.append({"fam": famille("%s %s" % (a.get("format") or "", a.get("titre") or "")), "can": a.get("canaux"), "lg": code(a.get("langue"))})
        if P:
            sources.append("pistes")
    if not P and isinstance(pa, dict) and isinstance(pa.get("pistes"), list):
        for a in pa["pistes"]:
            if isinstance(a, (list, tuple)) and len(a) >= 3:
                P.append({"fam": famille(a[2]), "can": a[3] if len(a) > 3 else None, "lg": code(a[1])})
        if P:
            sources.append("pistes")
    langues = codes(p["lg"] for p in P)
    if not langues and isinstance(pa, dict) and isinstance(pa.get("langues"), list):
        langues = codes(pa["langues"])
    if not langues:
        langues = codes(str(mi.get("audioLanguages") or "").split("/"))
    if not P and mi.get("audioCodec"):
        P.append({"fam": famille("%s %s" % (mi.get("audioCodec") or "", mi.get("audioAdditionalFeatures") or "")), "can": mi.get("audioChannels"),
                  "lg": langues[0] if len(langues) == 1 else "", "premiere": True})
    P = [p for p in P if p["fam"]]

    # ---- son : la meilleure piste de chaque langue (deux au plus), formats identiques regroupés
    l_son = {"cle": "son", "terme": "Son", "valeur": NV, "note": "", "verifie": False}
    if P:
        par_lg = {}
        for p in P:
            k = p["lg"] or "?"
            if k not in par_lg or rang(p) > rang(par_lg[k]):
                par_lg[k] = p
        ordre = sorted(par_lg.values(), key=lambda p: rang(p), reverse=True)
        groupes = []
        for p in ordre:
            t = piste_txt(p["fam"], p["can"])
            if not t:
                continue
            g = next((g for g in groupes if g[0] == t), None)
            if g:
                g[1].append(p["lg"])
            else:
                groupes.append([t, [p["lg"]], p])
        groupes = groupes[:2]
        if groupes:
            multi = len([k for k in par_lg if k != "?"]) > 1
            val = " · ".join(g[0] + ((" (%s)" % ", ".join(nom_langue(x) for x in g[1] if x)) if multi and any(g[1]) else "") for g in groupes)
            if P[0].get("premiere"):
                val += " (piste principale)"
            fm = ch.get("formats") if isinstance(ch.get("formats"), dict) else {}
            k = FAM[groupes[0][2]["fam"]][3]
            x = fm.get(k) if k else None
            note = ""
            if isinstance(x, dict):
                if x.get("tv_relaie") is True and x.get("barre_decode") is True:
                    note = "Ta TV le passe tel quel à ta barre de son, qui le décode"
                elif x.get("tv_relaie") is True:
                    note = "Ta TV le passe à ta barre de son ; décodage par la barre à vérifier"
                elif x.get("tv_relaie") is False:
                    note = "Ta TV ne le transmet pas : la box envoie une autre piste"
            l_son = {"cle": "son", "terme": "Son", "valeur": val, "note": note, "verifie": True}

    # ---- langues
    if langues:
        noms = [nom_langue(x) for x in sorted(langues, key=lambda x: x != "fre")]
        v = (", ".join(noms[:-1]) + " et " + noms[-1]) if len(noms) > 1 else noms[0]
        v = v[:1].upper() + v[1:]
        if len(noms) > 4:
            v = ", ".join(noms[:4]) + " et %d autre%s" % (len(noms) - 4, "s" if len(noms) > 5 else "")
            v = v[:1].upper() + v[1:]
        l_lg = {"cle": "langues", "terme": "Langues audio", "valeur": v, "note": "", "verifie": True}
    else:
        l_lg = {"cle": "langues", "terme": "Langues audio", "valeur": NV, "note": "", "verifie": False}

    # ---- sous-titres français : intégrés (avec ou sans l'indicateur « forcés ») et posés à côté
    forces = complets = inconnus = None
    integres_connus = False
    if img and isinstance(img.get("sous_titres"), list):
        integres_connus = True
        for s in img["sous_titres"]:
            if isinstance(s, dict) and code(s.get("langue")) == "fre":
                if s.get("force") is True or re.search(r"forc", str(s.get("titre") or ""), re.I):
                    forces = True
                else:
                    complets = True
    elif mi:
        integres_connus = "subtitles" in mi or bool(mi.get("audioCodec") or mi.get("resolution"))
        if "fre" in codes(str(mi.get("subtitles") or "").split("/")):
            inconnus = True
    ext = srt
    if isinstance(ext, list):
        for lg, fo, _hi in ext:
            if lg == "fre":
                if fo:
                    forces = True
                else:
                    complets = True
    a_cote = isinstance(ext, list) and any(lg == "fre" for lg, _f, _h in ext)
    if forces and complets:
        st = "Oui : forcés et complets"
    elif complets:
        st = "Oui : complets" + (" (forcés : non vérifié)" if inconnus else "")
    elif forces:
        st = "Forcés seulement, pas de complets" if (integres_connus and isinstance(ext, list) and not inconnus) else "Oui : forcés (complets : non vérifié)"
    elif inconnus:
        st = "Oui (forcés ou complets : non vérifié)"
    elif integres_connus and isinstance(ext, list):
        st = "Non"
    else:
        st = NV
    ou = []
    if forces or complets or inconnus:
        if (img and any(isinstance(s, dict) and code(s.get("langue")) == "fre" for s in img.get("sous_titres") or [])) or inconnus:
            ou.append("dans le fichier")
        if a_cote:
            ou.append("dans un fichier à part")
    ou = " et ".join(ou)
    l_st = {"cle": "st_fr", "terme": "Sous-titres français", "valeur": st, "note": ou[:1].upper() + ou[1:], "verifie": st != NV}

    # ---- taille
    tt = taille_txt(f.get("size"))
    l_t = {"cle": "taille", "terme": "Taille", "valeur": tt or NV, "note": "", "verifie": bool(tt)}

    # ---- d'où ça vient (derrière le (i))
    src = []
    if img:
        src.append("Image, pistes audio et sous-titres intégrés : lus dans le fichier%s." % (" le " + date_fr(fi.get("date")) if date_fr((fi or {}).get("date")) else ""))
    else:
        if mi:
            src.append("Image, langues et sous-titres intégrés : lus dans le fichier à son arrivée.")
        if "pistes" in sources:
            src.append("Pistes audio : mesurées par la station.")
        elif P and P[0].get("premiere"):
            src.append("Son : seule la piste principale a été lue.")
    if isinstance(qf, dict) and qf.get("dv") and not img:
        src.append("Profil Dolby Vision : lu dans le fichier%s." % (" le " + date_fr(qf.get("date")) if date_fr(qf.get("date")) else ""))
    if isinstance(ext, list):
        src.append("Sous-titres à part : dossier du fichier vérifié à l'ouverture de la fiche.")
    if l_image["note"] or l_son["note"]:
        src.append("Ce que font ta TV et ta barre de son : relevé de ta chaîne home cinéma%s." % (" du " + date_fr(ch.get("maj")) if date_fr(ch.get("maj")) else ""))
    src.append("Rien n'est déduit du nom du fichier : « Non vérifié » quand la station ne l'a pas mesuré.")
    return {"lignes": [l_image, l_son, l_lg, l_st, l_t], "source": " ".join(src)}


# ---------------------------------------------------------------- lecture du fichier présent
def O():
    return sys.modules.get("options")


def fichier_film(tmdb):
    o = O()
    t = o.arr_titre("movie", tmdb) if o else None
    f = (t or {}).get("movieFile")
    if not t or not t.get("hasFile") or not isinstance(f, dict):
        return None
    return "radarr", f, f.get("path") or os.path.join(t.get("path") or "", f.get("relativePath") or "")


def fichier_episode(tmdb, s, e):
    o = O()
    t = o.arr_titre("tv", tmdb) if o else None
    if not t:
        return None
    eps, fic = o.episodes_sonarr(t["id"])
    ep = next((x for x in eps or [] if x.get("seasonNumber") == s and x.get("episodeNumber") == e), None)
    f = (fic or {}).get(ep.get("episodeFileId")) if ep and ep.get("hasFile") else None
    if not isinstance(f, dict):
        return None
    return "sonarr", f, f.get("path") or os.path.join(t.get("path") or "", f.get("relativePath") or "")


def ligne_fel(day):
    """[pur] Lot E (30/12/2026) : ligne d'INFORMATION « Vrai FEL » (le film existe sur un disque Dolby Vision FEL, catalogue public relu la
    nuit par la station). Ni lien, ni bouton, ni recherche ; ne dit rien du fichier présent. None si le film n'est pas au catalogue."""
    if not isinstance(day, str):
        return None
    S_ = sys.modules.get("sorties")
    txt = S_.fel_ligne(day) if S_ and hasattr(S_, "fel_ligne") else "Existe en vrai FEL"
    return {"cle": "fel", "terme": "Vrai FEL", "valeur": txt.replace("Vrai FEL : ", "") if day else "Existe sur disque",
            "note": "Information seulement : ce film existe sur un disque Dolby Vision complet (FEL).", "verifie": True}


def fel_de(tmdb, adulte):
    """Date du disque FEL (« » si inconnue) ou None ; toujours None pour Enfants."""
    S_ = sys.modules.get("sorties")
    if not adulte or not S_ or not hasattr(S_, "fel_table"):
        return None
    try:
        return S_.fel_table().get(str(int(tmdb)))
    except Exception:
        return None


def vue(genre, tmdb, s=None, e=None, technique=True, fel=None):
    r = fichier_film(tmdb) if genre == "movie" else fichier_episode(tmdb, s, e)
    if not r:
        return {"ok": True, "present": False, "lignes": []}
    service, f, chemin = r
    taille = f.get("size") if isinstance(f.get("size"), int) else 0
    nom = os.path.basename(chemin or "") or os.path.basename(str(f.get("relativePath") or ""))
    fid = f.get("id") if isinstance(f.get("id"), int) else -1
    out = calcul(f, fiche_image(service, fid, taille), qualite_fiche(nom, taille), pistes(nom), srt_voisins(chemin), chaine())
    lf = ligne_fel(fel) if genre == "movie" else None
    if lf and isinstance(out.get("lignes"), list):
        out["lignes"].append(lf)
    out.update(ok=True, present=True)
    if genre == "movie" and technique:      # v102-qualite : « Note du fichier » et « Arrivée » (profil Enfants : rien de technique)
        try:
            import v102_fichier
            out["lignes"] = list(out.get("lignes") or []) + v102_fichier.lignes(O().arr_titre("movie", tmdb), f, chemin, fiche_image(service, fid, taille))
        except Exception:
            pass
    return out


def _entier(x, lo, hi):
    try:
        n = int(str(x))
    except (TypeError, ValueError):
        return None
    return n if lo <= n <= hi else None


def route(h, meth, chemin):
    if chemin != "/w/fiche-claire" or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).items()}
    g, tmdb = q.get("type"), _entier(q.get("tmdb"), 1, 999999999)
    s, e = _entier(q.get("s"), 0, 999), _entier(q.get("e"), 0, 9999)
    if g not in ("movie", "tv") or not tmdb or (g == "tv" and (s is None or e is None)):
        h.envoyer(400, {"ok": False, "message": "type=movie&tmdb=N ou type=tv&tmdb=N&s=S&e=E"})
        return True
    try:
        fe = sys.modules.get("filtre_enfants")      # cookie, identifiant, X-Profil ou ?profil= : même garde que le reste de la page
        try:
            enf = h.profil_impose() == "enfants" or bool(fe and fe.actif(h))
        except Exception:
            enf = True
        h.envoyer(200, vue(g, tmdb, s, e, not enf, fel=fel_de(tmdb, not enf) if g == "movie" else None))
    except Exception as x:
        try:
            O().log("fiche-claire : %s" % x)
        except Exception:
            pass
        h.envoyer(200, {"ok": False, "present": False, "lignes": []})
    return True
