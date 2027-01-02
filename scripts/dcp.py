#!/usr/bin/env python3
"""dcp.py (dcp-20270102) : reconnaissance, contrôle et version de lecture des DCP (Digital Cinema Package, copies de cinéma).

Un DCP est un DOSSIER : ASSETMAP (Interop) ou ASSETMAP.xml (SMPTE), VOLINDEX(.xml), un ou plusieurs PKL (liste des fichiers avec leur taille et
leur empreinte SHA-1 en base64), une ou plusieurs CPL (la composition : titre, bobines, image, son, sous-titres, KeyId si chiffré) et des .mxf
(image JPEG 2000 en XYZ 12 bits, son PCM 24 bits à plusieurs canaux, sous-titres XML Interop ou SMPTE).

Bibliothèque :
  est_dcp(dossier), trouver_dcp(racine)     détection par ASSETMAP + CPL ; jamais dans « Dossier privé 1 » ni « Dossier privé 2 »
  lire_dcp(dossier)                         titre (CPL + nom normalisé DCI), bobines dans l'ordre de la CPL, durée, cadence, canaux, chiffré, norme
  verifier_dcp(dossier)                     tailles et empreintes SHA-1 du PKL -> complet | incomplet | corrompu, avec le détail
  version_de_lecture(dossier, sortie)       .mkv lisible par la box : HEVC Main10 (libx265, crf 12, preset slow), XYZ DCI -> BT.709,
                                            son FLAC sans downmix, sous-titres en SRT, chapitres aux débuts de bobine
  ranger(...)                               original -> <disque>/DCP/<Titre (Année)>/ (+ .nomedia), lecture -> Films/<Titre (Année)>/… [DCP].mkv

Ligne de commande :
  dcp.py --chercher RACINE                                   liste les DCP trouvés (lecture seule)
  dcp.py --lire DOSSIER | --verifier DOSSIER                 métadonnées (JSON) | intégrité (code 0 complet, 3 sinon)
  dcp.py --dcp DOSSIER [--titre T] [--annee AAAA] [--tmdb N] [--disque RACINE] [--cpl ID] [--simuler]
                                                             dit ce qui serait fait (défaut) : rien n'est écrit
  dcp.py --dcp DOSSIER … --appliquer                         construit la version de lecture puis range l'original (même disque seulement)
  dcp.py --retour ID|dernier [--simuler]                     défait un rangement : l'original revient à sa place, la version de lecture est retirée
Règle de la maison : jamais de version allégée, qualité maximale ; l'original n'est ni modifié ni supprimé (seul un .nomedia est posé à côté).
Journal : <MEDIA_STACK_RACINE>/config/dcp/operations.jsonl (DCP_DONNEES pour le changer). Aucun réseau, aucune requête vers Radarr ou Sonarr.
Codes : 0 fait ; 1 erreur ; 2 usage ; 3 refus (chiffré, incomplet, corrompu, 3D…).
Essais : python3 -I scripts/tests/dcp-test.py"""
import base64, datetime, hashlib, json, os, re, shutil, subprocess, sys, tempfile, time, unicodedata
import xml.etree.ElementTree as ET

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import disques as D                      # noqa: E402

FFMPEG = os.environ.get("DCP_FFMPEG", "/usr/bin/ffmpeg")
FFPROBE = os.environ.get("DCP_FFPROBE", "/usr/bin/ffprobe")
RACINE_PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
DONNEES = os.environ.get("DCP_DONNEES", os.path.join(RACINE_PILE, "config", "dcp"))
JOURNAL = os.path.join(DONNEES, "operations.jsonl")
PRIVES = tuple(x.casefold() for x in ("Dossier privé 1", "Dossier privé 2"))        # jamais parcourus, jamais lus
DOSSIER_DCP = "DCP"                                      # à la racine du disque, hors de Films/ et Séries/
DOSSIER_FILMS = "Films"
XML_MAX = 32 * 1024 * 1024
BLOC = 8 * 1024 * 1024
CRF, PRESET = 12, "slow"                                 # visuellement sans perte ; jamais plus haut que 12
# Couleur : X'Y'Z' DCI (gamma 2,6, constante de normalisation 52,37 cd/m², blanc de référence 48 cd/m²) -> XYZ -> RGB linéaire BT.709 (D65)
# -> BT.1886 (puissance 1/2,4, l'écran de la télé rend la même luminance relative que la salle) ; balises BT.709, plage limitée.
DCI_NORME, DCI_BLANC, GAMMA_DCI, GAMMA_SORTIE = 52.37, 48.0, 2.6, 2.4
XYZ_VERS_709 = ((3.2404542, -1.5371385, -0.4985314), (-0.9692660, 1.8760108, 0.0415560), (0.0556434, -0.2040259, 1.0572252))
TYPES_DCI = {"FTR": "long métrage", "TLR": "bande-annonce", "TSR": "teaser", "PRO": "prologue", "TST": "essai", "RTG": "carton de visa",
             "SHR": "court métrage", "ADV": "publicité", "XSN": "transition", "PSA": "annonce", "POL": "consignes", "CLP": "extrait",
             "PRM": "promotion", "STR": "épisode", "EPS": "épisode", "HLT": "temps fort", "EVT": "événement"}
LANGUES = {"FR": "fra", "EN": "eng", "DE": "ger", "ES": "spa", "IT": "ita", "JA": "jpn", "JP": "jpn", "PT": "por", "NL": "dut", "RU": "rus",
           "ZH": "chi", "KO": "kor", "SV": "swe", "DA": "dan", "NO": "nor", "FI": "fin", "PL": "pol", "CS": "cze", "AR": "ara", "HE": "heb",
           "TR": "tur", "EL": "gre", "HU": "hun", "QFC": "fre", "XX": None}
# canaux du son : étiquettes de SMPTE 428-12 / 429-2 -> noms de canaux de ffmpeg (un canal sans haut-parleur va dans une piste à part)
HAUT_PARLEURS = {"L": "FL", "R": "FR", "C": "FC", "LFE": "LFE", "Ls": "SL", "Rs": "SR", "Lss": "SL", "Rss": "SR", "Lrs": "BL", "Rrs": "BR"}
ORDRE_FFMPEG = ("FL", "FR", "FC", "LFE", "BL", "BR", "SL", "SR")
DISPOSITIONS = {frozenset(("FL", "FR")): "stereo", frozenset(("FC",)): "mono", frozenset(("FL", "FR", "FC", "LFE", "SL", "SR")): "5.1(side)",
                frozenset(("FL", "FR", "FC", "LFE", "BL", "BR")): "5.1", frozenset(("FL", "FR", "FC", "LFE", "BL", "BR", "SL", "SR")): "7.1"}
AUTRES_CANAUX = {"HI": "malentendants (HI)", "VIN": "audiodescription (VI-N)", "VI-N": "audiodescription (VI-N)", "Sync": "signal de synchronisation",
                 "DBOX": "mouvement (D-BOX)", "-": "non attribué"}


class Refus(Exception):
    """DCP refusé (chiffré, incomplet, corrompu, 3D, illisible) : phrase pour le propriétaire."""


class Usage(Exception):
    pass


# ------------------------------------------------------------------------------------------------------------------------------- XML
def _loc(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _ns(tag):
    return tag[1:].split("}", 1)[0] if isinstance(tag, str) and tag.startswith("{") else ""


def _enfant(e, nom):
    for x in e:
        if _loc(x.tag) == nom:
            return x
    return None


def _texte(e, nom, defaut=None):
    x = _enfant(e, nom) if e is not None else None
    return x.text.strip() if x is not None and x.text and x.text.strip() else defaut


def _uuid(t):
    return re.sub(r"^urn:uuid:", "", (t or "").strip().lower())


def _lire_xml(p):
    """Racine d'un XML de DCP, ou None (absent, trop gros, illisible). ElementTree ne résout aucune entité externe."""
    try:
        if os.path.getsize(p) > XML_MAX:
            return None
        return ET.parse(p).getroot()
    except (OSError, ET.ParseError, ValueError):
        return None


def _prive(chemin):
    return any(unicodedata.normalize("NFC", p).casefold() in PRIVES for p in os.path.abspath(chemin).split(os.sep))


def _fraction(t, defaut=(24, 1)):
    try:
        a = [int(x) for x in (t or "").split()]
        return (a[0], a[1]) if len(a) == 2 and a[0] > 0 and a[1] > 0 else defaut
    except ValueError:
        return defaut


# ------------------------------------------------------------------------------------------------------------------------------- détection
def assetmap_de(dossier):
    for n in ("ASSETMAP.xml", "ASSETMAP"):
        p = os.path.join(dossier, n)
        if os.path.isfile(p) and not os.path.islink(p):
            return p
    try:                                                 # casse différente (disque NTFS ou exFAT copié depuis un autre système)
        for n in os.listdir(dossier):
            if n.lower() in ("assetmap", "assetmap.xml") and os.path.isfile(os.path.join(dossier, n)):
                return os.path.join(dossier, n)
    except OSError:
        pass
    return None


def lire_assetmap(dossier):
    """-> {"standard", "fichier", "assets": {id: {"chemin" (relatif), "pkl" (bool)}}} ou None."""
    p = assetmap_de(dossier)
    r = _lire_xml(p) if p else None
    if r is None or _loc(r.tag) != "AssetMap":
        return None
    standard = "SMPTE" if "smpte-ra.org" in _ns(r.tag) else "Interop"
    assets = {}
    liste = _enfant(r, "AssetList")
    for a in (liste if liste is not None else []):
        if _loc(a.tag) != "Asset":
            continue
        chemin = None
        cl = _enfant(a, "ChunkList")
        ch = _enfant(cl, "Chunk") if cl is not None else None
        if ch is not None:
            chemin = _texte(ch, "Path")
        if chemin:
            chemin = chemin.replace("\\", "/").lstrip("/")
            if chemin.startswith("file:///"):
                chemin = chemin[8:]
        assets[_uuid(_texte(a, "Id"))] = {"chemin": chemin, "pkl": (_texte(a, "PackingList", "") or "").lower() == "true"}
    return {"standard": standard, "fichier": os.path.basename(p), "assets": assets}


def _chemin_sur(dossier, rel):
    """Chemin d'un élément du DCP, jamais hors du dossier."""
    if not rel:
        return None
    p = os.path.normpath(os.path.join(dossier, rel))
    return p if p.startswith(os.path.normpath(dossier) + os.sep) else None


def _cpls(dossier, am):
    out = []
    for i, a in am["assets"].items():
        p = _chemin_sur(dossier, a["chemin"])
        if p and p.lower().endswith(".xml") and not a["pkl"] and os.path.isfile(p):
            r = _lire_xml(p)
            if r is not None and _loc(r.tag) == "CompositionPlaylist":
                out.append((i, p, r))
    return out


def est_dcp(dossier):
    """Vrai si le dossier porte un ASSETMAP lisible qui désigne au moins une CPL présente. Jamais dans un dossier privé."""
    try:
        if _prive(dossier) or not os.path.isdir(dossier) or os.path.islink(dossier):
            return False
        am = lire_assetmap(dossier)
        return bool(am and _cpls(dossier, am))
    except OSError:
        return False


def trouver_dcp(racine):
    """-> liste triée des dossiers DCP sous racine. Aucun lien suivi ; « Dossier privé 1 », « Dossier privé 2 » et dossiers cachés jamais
    ouverts ; on ne descend pas dans un DCP."""
    out = []
    if _prive(racine):
        return out
    for base, dossiers, fichiers in os.walk(racine, followlinks=False):
        dossiers[:] = sorted(x for x in dossiers if not x.startswith(".") and unicodedata.normalize("NFC", x).casefold() not in PRIVES
                             and not os.path.islink(os.path.join(base, x)))
        if D.est_dcp_noms(fichiers) and est_dcp(base):
            out.append(base)
            dossiers[:] = []
    return sorted(out)


# ------------------------------------------------------------------------------------------------------------------------------- nom DCI
RX_TYPE = re.compile(r"^(%s)(?:-(.+))?$" % "|".join(TYPES_DCI), re.I)
RX_LANGUE = re.compile(r"^([A-Z]{2,3})(?:-([A-Za-z]{2,3}))?(?:-([A-Za-z]{2,4}))?$")
RX_AUDIO = re.compile(r"^(10|20|51|71|MOS|ATMOS|IAB|AURO\w*|DTSX)(?:-(.+))?$", re.I)


def nom_dci(nom):
    """Nom normalisé de la convention DCI (Digital Cinema Naming Convention) -> dict, ou None s'il n'en a pas la forme.
    TITRE_FTR-2_F_FR-XX_FR-12_51_2K_ST_20270102_LAB_SMPTE_OV -> titre, type, version, aspect, langue audio / sous-titres, territoire, format
    audio, résolution, studio, date, labo, norme, paquet. Lecture par la forme des champs : un champ absent ne décale pas les suivants."""
    parts = [p for p in (nom or "").strip().split("_") if p]
    if len(parts) < 3:
        return None
    out = {"titre_brut": parts[0], "type": None, "type_mots": [], "aspect": None, "langue_audio": None, "langue_sous_titres": None,
           "territoire": None, "format_audio": None, "resolution": None, "date": None, "norme": None, "paquet": None, "relief_3d": False, "hfr": None}
    reste = parts[1:]
    i = 0
    m = RX_TYPE.match(reste[0]) if reste else None
    if not m:
        return None
    out["type"] = m.group(1).upper()
    out["type_mots"] = (m.group(2) or "").split("-") if m.group(2) else []
    out["relief_3d"] = any(x.upper() == "3D" for x in out["type_mots"])
    out["hfr"] = next((int(x) for x in out["type_mots"] if x.isdigit() and int(x) in (48, 50, 60, 96, 120)), None)
    i = 1
    if i < len(reste) and re.fullmatch(r"[FSC](?:-\d+)?", reste[i], re.I):
        out["aspect"] = {"F": "flat (1,85)", "S": "scope (2,39)", "C": "plein cadre (1,90)"}[reste[i][0].upper()]
        i += 1
    if i < len(reste) and RX_LANGUE.match(reste[i]) and not RX_AUDIO.match(reste[i]):
        lm = RX_LANGUE.match(reste[i])
        out["langue_audio"] = lm.group(1).upper()
        st = (lm.group(2) or "").upper()
        out["langue_sous_titres"] = None if st in ("", "XX") else st
        i += 1
    if i < len(reste) and re.fullmatch(r"[A-Z]{2}(?:-[A-Za-z0-9+]{1,6})*", reste[i]) and not RX_AUDIO.match(reste[i]) \
            and not re.fullmatch(r"[24]K", reste[i], re.I):
        out["territoire"] = reste[i]
        i += 1
    for x in reste[i:]:
        if out["format_audio"] is None and RX_AUDIO.match(x):
            out["format_audio"] = x
        elif out["resolution"] is None and re.fullmatch(r"[248]K", x, re.I):
            out["resolution"] = x.upper()
        elif out["date"] is None and re.fullmatch(r"(19|20)\d{6}", x):
            out["date"] = "%s-%s-%s" % (x[:4], x[4:6], x[6:])
        elif out["norme"] is None and re.fullmatch(r"(IOP|SMPTE)(?:-\w+)*", x, re.I):
            out["norme"] = x.upper()
            out["relief_3d"] = out["relief_3d"] or "3D" in x.upper()
        elif re.fullmatch(r"OV|VF", x, re.I):
            out["paquet"] = x.upper()
    return out


def titre_lisible(brut):
    """« LeDernierPhare » -> « Le Dernier Phare » ; « TITRE » -> « Titre » (un nom DCI est souvent abrégé : --titre le corrige)."""
    t = re.sub(r"(?<=[a-zà-ÿ])(?=[A-Z])", " ", brut.replace("-", " "))
    if t.isupper():
        t = t.capitalize()
    return re.sub(r"\s+", " ", t).strip()


def _annee(*textes):
    for t in textes:
        m = re.search(r"\((19\d\d|20\d\d)\)", t or "")
        if m:
            return int(m.group(1))
    return None


# ------------------------------------------------------------------------------------------------------------------------------- CPL et PKL
def _actif(e, cadence_cpl):
    if e is None:
        return None
    cad = _fraction(_texte(e, "EditRate"), cadence_cpl)
    intr = int(_texte(e, "IntrinsicDuration", "0") or 0)
    entree = int(_texte(e, "EntryPoint", "0") or 0)
    duree = int(_texte(e, "Duration", "0") or 0) or max(0, intr - entree)
    return {"id": _uuid(_texte(e, "Id")), "cadence": list(cad), "entree": entree, "duree": duree, "intrinseque": intr,
            "cle": _uuid(_texte(e, "KeyId")) or None, "empreinte": _texte(e, "Hash"), "langue": _texte(e, "Language"),
            "ips": list(_fraction(_texte(e, "FrameRate"), cad)), "aspect": _texte(e, "ScreenAspectRatio")}


def lire_cpl(p, r=None):
    r = r if r is not None else _lire_xml(p)
    if r is None or _loc(r.tag) != "CompositionPlaylist":
        return None
    bobines, chiffre, relief, sans_empreinte = [], False, False, False
    rl = _enfant(r, "ReelList")
    for n, reel in enumerate([x for x in (rl if rl is not None else []) if _loc(x.tag) == "Reel"], 1):
        al = _enfant(reel, "AssetList")
        elems = {}
        for a in (al if al is not None else []):
            elems.setdefault(_loc(a.tag), a)
        img = elems.get("MainPicture")
        if img is None and elems.get("MainStereoscopicPicture") is not None:
            img, relief = elems["MainStereoscopicPicture"], True
        b = {"numero": n, "id": _uuid(_texte(reel, "Id")), "image": _actif(img, (24, 1)), "son": None, "sous_titres": None}
        cad = tuple(b["image"]["cadence"]) if b["image"] else (24, 1)
        b["son"] = _actif(elems.get("MainSound"), cad)
        b["sous_titres"] = _actif(elems.get("MainSubtitle") if elems.get("MainSubtitle") is not None else elems.get("ClosedCaption"), cad)
        for x in (b["image"], b["son"], b["sous_titres"]):
            if x:
                chiffre = chiffre or bool(x["cle"])
                sans_empreinte = sans_empreinte or not x["empreinte"]
        bobines.append(b)
    config_son = next((x.text.strip() for x in r.iter() if _loc(x.tag) == "MainSoundConfiguration" and x.text), None)
    return {"id": _uuid(_texte(r, "Id")), "fichier": p, "titre": _texte(r, "ContentTitleText", ""), "genre": _texte(r, "ContentKind"),
            "emis_le": _texte(r, "IssueDate"), "standard": "SMPTE" if "smpte-ra.org" in _ns(r.tag) else "Interop", "bobines": bobines,
            "chiffre": chiffre, "relief_3d": relief, "empreintes_cpl_absentes": sans_empreinte, "config_son": config_son}


def lire_pkl(p):
    r = _lire_xml(p)
    if r is None or _loc(r.tag) != "PackingList":
        return None
    assets = {}
    al = _enfant(r, "AssetList")
    for a in (al if al is not None else []):
        if _loc(a.tag) != "Asset":
            continue
        try:
            taille = int(_texte(a, "Size", "-1"))
        except ValueError:
            taille = -1
        assets[_uuid(_texte(a, "Id"))] = {"empreinte": _texte(a, "Hash"), "taille": taille, "type": _texte(a, "Type"),
                                          "nom": _texte(a, "OriginalFileName")}
    return {"id": _uuid(_texte(r, "Id")), "fichier": p, "assets": assets}


def _sonder(p):
    """ffprobe d'un .mxf : (largeur, hauteur, canaux, échantillonnage) ; None pour ce qu'il ne dit pas (fichier chiffré, faux ou illisible)."""
    try:
        r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "stream=codec_type,width,height,channels,sample_rate,pix_fmt",
                            "-of", "json", p], capture_output=True, text=True, timeout=60)
        s = json.loads(r.stdout or "{}").get("streams") or []
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}
    v = next((x for x in s if x.get("codec_type") == "video"), {})
    a = next((x for x in s if x.get("codec_type") == "audio"), {})
    return {"largeur": v.get("width"), "hauteur": v.get("height"), "pix_fmt": v.get("pix_fmt"), "canaux": a.get("channels"),
            "echantillonnage": int(a["sample_rate"]) if a.get("sample_rate") else None}


def _choisir_cpl(cpls, voulue=None):
    if voulue:
        c = [x for x in cpls if x["id"] == _uuid(voulue)]
        if not c:
            raise Refus("CPL %s absente de ce DCP" % voulue)
        return c[0]
    duree = lambda c: sum((b["image"] or {}).get("duree", 0) for b in c["bobines"])
    ftr = [c for c in cpls if (c["genre"] or "").lower() == "feature" or ((nom_dci(c["titre"]) or {}).get("type") == "FTR")]
    return max(ftr or cpls, key=duree)


def lire_dcp(dossier, cpl=None, sonder=True):
    """Métadonnées d'un DCP (lecture seule). Refus s'il n'en est pas un ou s'il est dans un dossier privé."""
    if _prive(dossier):
        raise Refus("dossier privé : jamais lu")
    am = lire_assetmap(dossier)
    if not am:
        raise Refus("pas de DCP ici (ASSETMAP absent ou illisible)")
    cpls = [lire_cpl(p, r) for _, p, r in _cpls(dossier, am)]
    cpls = [c for c in cpls if c]
    if not cpls:
        raise Refus("pas de DCP ici (aucune CPL)")
    c = _choisir_cpl(cpls, cpl)
    dci = nom_dci(c["titre"]) or nom_dci(os.path.basename(os.path.normpath(dossier)))
    titre = titre_lisible(dci["titre_brut"]) if dci else re.sub(r"\s*\((19|20)\d\d\)\s*$", "", c["titre"]).strip() or c["titre"]
    images = sum((b["image"] or {}).get("duree", 0) for b in c["bobines"])
    cad = tuple(c["bobines"][0]["image"]["ips"]) if c["bobines"] and c["bobines"][0]["image"] else (24, 1)
    ips = cad[0] / cad[1]

    def fichier(actif):
        if not actif:
            return None
        a = am["assets"].get(actif["id"])
        return _chemin_sur(dossier, a["chemin"]) if a else None
    for b in c["bobines"]:
        for k in ("image", "son", "sous_titres"):
            if b[k]:
                b[k]["fichier"] = fichier(b[k])
    info = {}
    if sonder and not c["chiffre"] and c["bobines"]:
        b0 = c["bobines"][0]
        if b0["image"] and b0["image"].get("fichier") and os.path.isfile(b0["image"]["fichier"]):
            info.update({k: v for k, v in _sonder(b0["image"]["fichier"]).items() if k in ("largeur", "hauteur", "pix_fmt")})
        if b0["son"] and b0["son"].get("fichier") and os.path.isfile(b0["son"]["fichier"]):
            info.update({k: v for k, v in _sonder(b0["son"]["fichier"]).items() if k in ("canaux", "echantillonnage")})
    canaux = info.get("canaux")
    if canaux is None and c["config_son"] and "/" in c["config_son"]:
        canaux = len(c["config_son"].split("/", 1)[1].split(","))
    larg = info.get("largeur")
    resolution = ("4K" if larg > 2048 else "2K") if larg else (dci or {}).get("resolution")
    langue_st = (dci or {}).get("langue_sous_titres") or next((b["sous_titres"]["langue"] for b in c["bobines"] if b["sous_titres"]
                                                                and b["sous_titres"].get("langue")), None)
    return {"dossier": os.path.abspath(dossier), "standard": c["standard"], "assetmap": am["fichier"], "cpl": c["id"],
            "cpls": [{"id": x["id"], "titre": x["titre"]} for x in cpls], "titre_cpl": c["titre"], "nom_dci": dci, "titre": titre,
            "annee": _annee(os.path.basename(os.path.normpath(dossier)), c["titre"]),
            "type": (dci or {}).get("type") or (c["genre"] or "").lower() or None, "langue_audio": (dci or {}).get("langue_audio"),
            "langue_sous_titres": langue_st, "format_audio": (dci or {}).get("format_audio"), "resolution": resolution,
            "largeur": larg, "hauteur": info.get("hauteur"), "bobines": c["bobines"], "images": images,
            "duree_s": round(images / ips, 3) if ips else None, "ips": round(ips, 3), "cadence": "%d/%d" % cad, "canaux": canaux,
            "echantillonnage": info.get("echantillonnage"), "config_son": c["config_son"], "chiffre": c["chiffre"],
            "empreintes_cpl_absentes": c["empreintes_cpl_absentes"], "relief_3d": c["relief_3d"] or bool((dci or {}).get("relief_3d")),
            "hfr": ips > 30.5, "sous_titres": any(b["sous_titres"] for b in c["bobines"])}


# ------------------------------------------------------------------------------------------------------------------------------- intégrité
def sha1_b64(p):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for bloc in iter(lambda: f.read(BLOC), b""):
            h.update(bloc)
    return base64.b64encode(h.digest()).decode()


def verifier_dcp(dossier, empreintes=True):
    """Contrôle d'intégrité : chaque fichier de chaque PKL est présent, de la taille dite, avec l'empreinte SHA-1 (base64) dite ; chaque élément
    de la CPL choisie est dans un PKL. -> {"etat": complet|incomplet|corrompu, "details": [...], "verifies": n, "manquants", "corrompus"}."""
    if _prive(dossier):
        raise Refus("dossier privé : jamais lu")
    am = lire_assetmap(dossier)
    if not am:
        return {"etat": "incomplet", "details": ["ASSETMAP absent ou illisible"], "verifies": 0, "manquants": ["ASSETMAP"], "corrompus": []}
    manquants, corrompus, details, verifies, connus = [], [], [], 0, set()
    pkls = []
    for i, a in am["assets"].items():
        p = _chemin_sur(dossier, a["chemin"])
        if a["pkl"]:
            pk = lire_pkl(p) if p and os.path.isfile(p) else None
            if pk is None:
                manquants.append(a["chemin"] or i)
                details.append("PKL absent ou illisible : %s" % (a["chemin"] or i))
            else:
                pkls.append(pk)
    if not pkls:
        details.append("aucun PKL lisible")
    for pk in pkls:
        for i, x in pk["assets"].items():
            connus.add(i)
            a = am["assets"].get(i)
            p = _chemin_sur(dossier, a["chemin"]) if a else None
            nom = (a or {}).get("chemin") or x["nom"] or i
            if not p or not os.path.isfile(p):
                manquants.append(nom)
                details.append("manquant : %s" % nom)
                continue
            t = os.path.getsize(p)
            if x["taille"] >= 0 and t != x["taille"]:
                corrompus.append(nom)
                details.append("taille fausse : %s (%d octets, %d attendus)" % (nom, t, x["taille"]))
                continue
            if empreintes and x["empreinte"]:
                e = sha1_b64(p)
                if e != x["empreinte"]:
                    corrompus.append(nom)
                    details.append("empreinte fausse : %s" % nom)
                    continue
            verifies += 1
    try:
        cpls = [lire_cpl(p, r) for _, p, r in _cpls(dossier, am)]
        for c in [x for x in cpls if x]:
            for b in c["bobines"]:
                for k in ("image", "son", "sous_titres"):
                    if b[k] and b[k]["id"] not in connus:
                        manquants.append(b[k]["id"])
                        details.append("bobine %d : %s absent des PKL de ce dossier (version VF sans sa version d'origine ?)" % (b["numero"], k))
    except OSError:
        pass
    etat = "corrompu" if corrompus else ("incomplet" if manquants or not pkls else "complet")
    return {"etat": etat, "details": details, "verifies": verifies, "manquants": sorted(set(manquants)), "corrompus": sorted(set(corrompus))}


# ------------------------------------------------------------------------------------------------------------------------------- sous-titres
RX_TEMPS = re.compile(r"^(\d+):(\d\d):(\d\d)[:.](\d+)$")


def _temps(t, tic, editrate_tc=None):
    """Temps de sous-titre DCP -> secondes. Interop : HH:MM:SS:TTT en tics de 4 ms (250 par seconde) ou HH:MM:SS.mmm ;
    SMPTE : HH:MM:SS:FF en images de TimeCodeRate."""
    m = RX_TEMPS.match((t or "").strip())
    if not m:
        return None
    h, mi, s, f = (int(x) for x in m.groups())
    base = h * 3600 + mi * 60 + s
    if "." in t:
        return base + f / (10 ** len(m.group(4)))
    return base + f / (editrate_tc or tic)


def _xml_sous_titres(p):
    """XML des sous-titres : fichier XML (Interop) ou XML enveloppé dans un .mxf (SMPTE 428-7). Chiffré : rien."""
    with open(p, "rb") as f:
        brut = f.read(XML_MAX)
    if brut[:4] == b"\x06\x0e\x2b\x34":
        a = brut.find(b"<?xml")
        b = brut.find(b"</SubtitleReel>")
        if b < 0:
            return None
        if a < 0 or a > b:
            a = brut.find(b"<SubtitleReel")
        brut = brut[a:b + len(b"</SubtitleReel>")]
    try:
        return ET.fromstring(brut)
    except ET.ParseError:
        return None


def _texte_st(e):
    """Texte d'un <Text> avec l'italique (<Font Italic="yes">) rendu en <i> pour le SRT."""
    morceaux = [e.text or ""]
    for x in e:
        t = _texte_st(x)
        if _loc(x.tag) == "Font" and (x.get("Italic") or "").lower() == "yes" and t.strip():
            t = "<i>%s</i>" % t
        morceaux.append(t + (x.tail or ""))
    return "".join(morceaux)


def sous_titres_bobine(p, decalage_s, entree_s):
    """-> [(debut, fin, texte)] en secondes du film. Images de sous-titres (PNG) ignorées (pas de SRT possible)."""
    r = _xml_sous_titres(p)
    if r is None:
        return []
    smpte = _loc(r.tag) == "SubtitleReel"
    tcr = int((_texte(r, "TimeCodeRate", "24") or "24").split()[0]) if smpte else None
    depart = _temps(_texte(r, "StartTime", "00:00:00:00"), 250, tcr) if smpte else 0
    out = []
    for s in r.iter():
        if _loc(s.tag) != "Subtitle":
            continue
        a, b = _temps(s.get("TimeIn"), 250, tcr), _temps(s.get("TimeOut"), 250, tcr)
        textes = [x for x in s.iter() if _loc(x.tag) == "Text"]
        if a is None or b is None or not textes:
            continue
        def pos(x):
            v = float(x.get("VPosition") or x.get("Vposition") or 0)
            bas = (x.get("VAlign") or x.get("Valign") or "bottom").lower() == "bottom"
            return -v if bas else v
        lignes = [re.sub(r"\s+", " ", _texte_st(x)).strip() for x in sorted(textes, key=pos)]
        lignes = [x for x in lignes if x]
        a, b = a - depart - entree_s + decalage_s, b - depart - entree_s + decalage_s
        if lignes and b > 0 and b > a:
            out.append((max(0.0, a), b, "\n".join(lignes)))
    return out


def srt(entrees):
    def hms(t):
        ms = int(round(t * 1000))
        return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)
    return "".join("%d\n%s --> %s\n%s\n\n" % (i, hms(a), hms(b), t) for i, (a, b, t) in enumerate(sorted(entrees), 1))


# ------------------------------------------------------------------------------------------------------------------------------- couleur
def table_decodage():
    """12 bits X'Y'Z' -> XYZ relatif au blanc de référence (48 cd/m² = 1,0), en float32 (4096 valeurs exactes)."""
    import numpy as np
    return (np.arange(4096, dtype=np.float64) / 4095.0) ** GAMMA_DCI * (DCI_NORME / DCI_BLANC)


def xyz_vers_709(trame, table=None, matrice=None):
    """Une image xyz12le (uint16, 12 bits dans les bits de poids fort) -> rgb48le BT.709 / BT.1886 (uint16). Hors gamut : écrêté."""
    import numpy as np
    table = table_decodage().astype(np.float32) if table is None else table
    matrice = np.array(XYZ_VERS_709, dtype=np.float32) if matrice is None else matrice
    v = np.frombuffer(trame, dtype="<u2") >> 4
    lin = table[v].reshape(-1, 3) @ matrice.T
    np.clip(lin, 0.0, 1.0, out=lin)
    np.power(lin, 1.0 / GAMMA_SORTIE, out=lin)
    return (lin * 65535.0 + 0.5).astype("<u2").tobytes()


def _convertisseur(largeur, hauteur, entree, sortie):
    """Lit des images xyz12le sur `entree`, écrit du rgb48le sur `sortie` (processus à part : ffmpeg ne connaît pas la conversion DCI exacte)."""
    import numpy as np
    t = largeur * hauteur * 6
    table, matrice = table_decodage().astype(np.float32), np.array(XYZ_VERS_709, dtype=np.float32)
    n = 0
    while True:
        b = entree.read(t)
        if not b:
            break
        if len(b) != t:
            raise Refus("image incomplète à la sortie du décodeur (%d octets sur %d)" % (len(b), t))
        sortie.write(xyz_vers_709(b, table, matrice))
        n += 1
    sortie.flush()
    return n


# ------------------------------------------------------------------------------------------------------------------------------- son
def disposition_son(canaux, config=None):
    """-> (canaux du haut-parleur principal [(index, nom ffmpeg)], disposition ffmpeg, autres canaux [(index, libellé)]). Jamais de downmix :
    chaque canal va dans la piste principale (s'il a un haut-parleur) ou dans une piste à part."""
    etiquettes = None
    if config and "/" in config:
        etiquettes = [x.strip() for x in config.split("/", 1)[1].split(",")]
    if not etiquettes or len(etiquettes) != canaux:
        base = {1: ["C"], 2: ["L", "R"], 6: ["L", "R", "C", "LFE", "Ls", "Rs"]}.get(canaux)
        if base is None and canaux > 6:
            base = ["L", "R", "C", "LFE", "Ls", "Rs", "HI", "VIN"][:canaux] + ["-"] * max(0, canaux - 8)
        etiquettes = base or ["canal %d" % (i + 1) for i in range(canaux)]
    principal, autres, vus = [], [], set()
    for i, e in enumerate(etiquettes):
        n = HAUT_PARLEURS.get(e)
        if n and n not in vus:
            principal.append((i, n))
            vus.add(n)
        else:
            autres.append((i, AUTRES_CANAUX.get(e, e if e.startswith("canal") else "canal %d (%s)" % (i + 1, e))))
    dispo = DISPOSITIONS.get(frozenset(vus))
    if principal and not dispo:                          # disposition inconnue de ffmpeg : les canaux à part, sans rien mélanger
        autres = sorted(autres + [(i, "canal %d (%s)" % (i + 1, n)) for i, n in principal])
        principal = []
    principal.sort(key=lambda x: ORDRE_FFMPEG.index(x[1]))
    return principal, dispo, autres


# ------------------------------------------------------------------------------------------------------------------------------- version de lecture
def controler_lisible(l, v=None):
    """Refus clair d'un DCP qu'on ne sait pas rendre lisible. v : résultat de verifier_dcp (calculé sinon)."""
    if l["chiffre"]:
        raise Refus("chiffré : clé KDM nécessaire, impossible de le lire")
    if l["relief_3d"]:
        raise Refus("3D (relief) : pas de version de lecture (la box ne lit pas le relief ; une seule vue serait une version allégée)")
    if not l["bobines"] or not all(b["image"] and b["image"].get("fichier") for b in l["bobines"]):
        raise Refus("incomplet : une bobine sans image")
    v = v or verifier_dcp(l["dossier"])
    if v["etat"] != "complet":
        raise Refus("%s : %s" % (v["etat"], " ; ".join(v["details"][:5])))
    if not l.get("largeur") or not l.get("hauteur"):
        raise Refus("image illisible par ffmpeg (JPEG 2000 attendu)")
    return v


def plan_lecture(l, sortie, dossier_travail):
    """Commandes et fichiers annexes de la version de lecture (rien n'est lancé)."""
    bobines = l["bobines"]
    n = len(bobines)
    ips_n, ips_d = bobines[0]["image"]["ips"]
    dec = [FFMPEG, "-nostdin", "-v", "error"]
    filtres = []
    for i, b in enumerate(bobines):
        dec += ["-i", b["image"]["fichier"]]
        filtres.append("[%d:v:0]trim=start_frame=%d:end_frame=%d,setpts=PTS-STARTPTS[v%d]" % (i, b["image"]["entree"], b["image"]["entree"] + b["image"]["duree"], i))
    filtres.append("".join("[v%d]" % i for i in range(n)) + "concat=n=%d:v=1:a=0[v]" % n)
    dec += ["-filter_complex", ";".join(filtres), "-map", "[v]", "-f", "rawvideo", "-pix_fmt", "xyz12le", "-"]
    enc = [FFMPEG, "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb48le", "-s", "%dx%d" % (l["largeur"], l["hauteur"]),
           "-framerate", "%d/%d" % (ips_n, ips_d), "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "rgb", "-i", "-"]
    entrees = 1
    fc = ["[0:v]zscale=m=709:r=limited:p=709:t=709:d=error_diffusion,format=yuv420p10le[vout]"]
    maps = ["-map", "[vout]"]
    codecs = ["-c:v", "libx265", "-preset", PRESET, "-crf", str(CRF), "-profile:v", "main10", "-pix_fmt", "yuv420p10le",
              "-x265-params", "colorprim=bt709:transfer=bt709:colormatrix=bt709:range=limited:log-level=error",
              "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv"]
    langue = LANGUES.get((l.get("langue_audio") or "").upper()) or "und"
    pistes_son = []
    if all(b["son"] and b["son"].get("fichier") for b in bobines) and l.get("canaux"):
        premier = entrees
        for b in bobines:
            enc += ["-i", b["son"]["fichier"]]
            entrees += 1
        parts = []
        for i, b in enumerate(bobines):
            cn, cd = b["son"]["cadence"]
            parts.append("[%d:a:0]atrim=start=%.6f:duration=%.6f,asetpts=PTS-STARTPTS[a%d]" % (premier + i, b["son"]["entree"] * cd / cn, b["son"]["duree"] * cd / cn, i))
        parts.append("".join("[a%d]" % i for i in range(n)) + "concat=n=%d:v=0:a=1[son]" % n)
        principal, dispo, autres = disposition_son(l["canaux"], l.get("config_son"))
        sorties = (["p"] if principal else []) + ["x%d" % k for k in range(len(autres))]
        parts.append("[son]asplit=%d%s" % (len(sorties), "".join("[s%s]" % s for s in sorties)) if len(sorties) > 1 else "[son]anull[s%s]" % sorties[0])
        if principal:
            parts.append("[sp]pan=%s|%s[ap]" % (dispo, "|".join("%s=c%d" % (nom, i) for i, nom in principal)))
            pistes_son.append({"nom": "[ap]", "titre": "%s %s (DCP, %d canaux)" % (l.get("format_audio") or "", dispo, len(principal)), "canaux": len(principal),
                               "disposition": dispo, "defaut": True})
        for k, (i, libelle) in enumerate(autres):
            parts.append("[sx%d]pan=mono|c0=c%d[ax%d]" % (k, i, k))
            pistes_son.append({"nom": "[ax%d]" % k, "titre": "DCP : %s" % libelle, "canaux": 1, "disposition": "mono", "defaut": not principal and k == 0})
        fc += parts
    sous_titres = []
    decalage = 0.0
    for b in bobines:
        st = b.get("sous_titres")
        if st and st.get("fichier") and os.path.isfile(st["fichier"]):
            cn, cd = st["cadence"]
            sous_titres += sous_titres_bobine(st["fichier"], decalage, st["entree"] * cd / cn)
        decalage += b["image"]["duree"] * ips_d / ips_n
    annexes = {}
    chap = [";FFMETADATA1", "title=%s" % _meta(l.get("titre_final") or l["titre"])]
    debut = 0
    for b in bobines:
        chap += ["[CHAPTER]", "TIMEBASE=%d/%d" % (ips_d, ips_n), "START=%d" % debut, "END=%d" % (debut + b["image"]["duree"]), "title=Bobine %d" % b["numero"]]
        debut += b["image"]["duree"]
    annexes[os.path.join(dossier_travail, "chapitres.txt")] = "\n".join(chap) + "\n"
    enc += ["-f", "ffmetadata", "-i", os.path.join(dossier_travail, "chapitres.txt")]
    i_meta = entrees
    entrees += 1
    i_st = None
    if sous_titres:
        annexes[os.path.join(dossier_travail, "sous-titres.srt")] = srt(sous_titres)
        enc += ["-f", "srt", "-i", os.path.join(dossier_travail, "sous-titres.srt")]
        i_st = entrees
        entrees += 1
    enc += ["-filter_complex", ";".join(fc)] + maps
    for p in pistes_son:
        enc += ["-map", p["nom"]]
    if i_st is not None:
        enc += ["-map", "%d:s:0" % i_st]
    enc += ["-map_metadata", str(i_meta), "-map_chapters", str(i_meta)] + codecs
    for k, p in enumerate(pistes_son):
        enc += ["-c:a:%d" % k, "flac", "-compression_level:a:%d" % k, "8", "-sample_fmt:a:%d" % k, "s32", "-bits_per_raw_sample:a:%d" % k, "24",
                "-metadata:s:a:%d" % k, "language=%s" % langue, "-metadata:s:a:%d" % k, "title=%s" % p["titre"].strip(),
                "-disposition:a:%d" % k, "default" if p["defaut"] else "0"]
    if i_st is not None:
        lst = LANGUES.get((l.get("langue_sous_titres") or "").upper()[:3]) or "und"
        enc += ["-c:s", "srt", "-metadata:s:s:0", "language=%s" % lst, "-metadata:s:s:0", "title=DCP", "-disposition:s:0", "0"]
    enc += ["-metadata", "comment=Version de lecture du DCP %s (CPL %s), dcp.py" % (os.path.basename(l["dossier"]), l["cpl"]), sortie]
    return {"decodage": dec, "codage": enc, "annexes": annexes, "pistes_son": pistes_son, "sous_titres": len(sous_titres), "chapitres": n,
            "images": l["images"]}


def _meta(t):
    return re.sub(r"([=;#\\\n])", r"\\\1", t or "")


def controler_sortie(p, l, pistes):
    """Relit la version de lecture : HEVC Main10 10 bits BT.709, son FLAC complet, durée à une image près, un chapitre par bobine."""
    r = subprocess.run([FFPROBE, "-v", "error", "-count_packets", "-show_entries",
                        "stream=codec_name,profile,pix_fmt,color_primaries,color_transfer,color_space,channels,nb_read_packets,codec_type"
                        ":format=duration", "-show_chapters", "-of", "json", p], capture_output=True, text=True, timeout=600)
    j = json.loads(r.stdout or "{}")
    s = j.get("streams") or []
    v = [x for x in s if x.get("codec_type") == "video"]
    a = [x for x in s if x.get("codec_type") == "audio"]
    defauts = []
    if len(v) != 1 or v[0].get("codec_name") != "hevc" or v[0].get("pix_fmt") != "yuv420p10le" or "Main 10" not in (v[0].get("profile") or ""):
        defauts.append("image : HEVC Main10 10 bits attendu")
    elif (v[0].get("color_primaries"), v[0].get("color_transfer"), v[0].get("color_space")) != ("bt709",) * 3:
        defauts.append("image : balises BT.709 absentes")
    elif abs(int(v[0].get("nb_read_packets") or 0) - l["images"]) > 1:
        defauts.append("durée : %s images au lieu de %d" % (v[0].get("nb_read_packets"), l["images"]))
    if len(a) != len(pistes) or any(x.get("codec_name") != "flac" or int(x.get("channels") or 0) != p["canaux"] for x, p in zip(a, pistes)):
        defauts.append("son : pistes FLAC incomplètes")
    if len(j.get("chapters") or []) != len(l["bobines"]):
        defauts.append("chapitres : %d au lieu de %d" % (len(j.get("chapters") or []), len(l["bobines"])))
    return defauts


def version_de_lecture(dossier, sortie, simuler=True, cpl=None, titre=None, dire=print):
    """Construit `sortie` (.mkv) depuis le DCP, sans toucher à l'original. simuler=True : dit ce qui serait fait. -> plan (dict)."""
    l = lire_dcp(dossier, cpl)
    if titre:
        l["titre_final"] = titre
    v = controler_lisible(l)
    sortie = os.path.abspath(sortie)
    if os.path.normpath(sortie).startswith(os.path.normpath(l["dossier"]) + os.sep):
        raise Refus("la version de lecture ne s'écrit jamais dans le dossier du DCP")
    if os.path.lexists(sortie):
        raise Refus("%s existe déjà : jamais écrasé" % sortie)
    travail = tempfile.mkdtemp(prefix="dcp-") if not simuler else "/tmp/dcp-XXXX"
    partiel = os.path.join(os.path.dirname(sortie), "." + os.path.basename(sortie) + ".partiel.mkv")
    plan = plan_lecture(l, partiel, travail)
    plan.update(verification=v, lecture=l, sortie=sortie)
    resume = "%s : %d bobine(s), %d images (%.1f s) à %s i/s, %dx%d, son %s canaux -> %d piste(s) FLAC, %d sous-titre(s), %d chapitre(s)" % (
        l["titre"], len(l["bobines"]), l["images"], l["duree_s"] or 0, l["cadence"], l["largeur"], l["hauteur"], l.get("canaux") or "aucun",
        len(plan["pistes_son"]), plan["sous_titres"], plan["chapitres"])
    if simuler:
        dire("[simulation] construirait %s" % sortie)
        dire("[simulation] " + resume)
        dire("[simulation] HEVC Main10 libx265 crf %d preset %s, XYZ DCI (gamma 2,6) -> BT.709 ; l'original n'est pas touché" % (CRF, PRESET))
        return plan
    try:
        for p, contenu in plan["annexes"].items():
            with open(p, "w", encoding="utf-8") as f:
                f.write(contenu)
        os.makedirs(os.path.dirname(sortie), exist_ok=True)
        if os.path.lexists(partiel):
            os.unlink(partiel)                           # reste d'un passage interrompu (le nôtre : nom caché .partiel)
        p1 = subprocess.Popen(plan["decodage"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        p2 = subprocess.Popen(plan["codage"], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            n = _convertisseur(l["largeur"], l["hauteur"], p1.stdout, p2.stdin)
        finally:
            p2.stdin.close()
            e2 = p2.stderr.read()
            p2.wait()
            e1 = p1.stderr.read()
            p1.wait()
        if p1.returncode or p2.returncode:
            raise Refus("ffmpeg a échoué : %s" % (e1 or e2).decode("utf-8", "replace").strip()[-400:])
        if abs(n - l["images"]) > 1:
            raise Refus("décodage : %d images au lieu de %d" % (n, l["images"]))
        defauts = controler_sortie(partiel, l, plan["pistes_son"])
        if defauts:
            raise Refus("version de lecture refusée : " + " ; ".join(defauts))
        if os.path.lexists(sortie):
            raise Refus("%s est apparu pendant le travail : jamais écrasé" % sortie)
        os.rename(partiel, sortie)
        dire("construit : %s (%s)" % (sortie, resume))
    except BaseException:
        if os.path.lexists(partiel):
            os.unlink(partiel)
        raise
    finally:
        shutil.rmtree(travail, ignore_errors=True)
    return plan


# ------------------------------------------------------------------------------------------------------------------------------- rangement
def nom_sur(t):
    """Nom admis par NTFS et exFAT (règle de rangement-normalise, § 5, version courte)."""
    t = unicodedata.normalize("NFC", t).replace("’", "'")
    t = re.sub(r"\s*:\s+", " - ", t).replace(":", "-")
    t = re.sub(r"[/\\*]", "-", t)
    t = re.sub(r'[<>|"?\x00-\x1f\x7f]', "", t)
    return re.sub(r"\s+", " ", t).strip(" .")


def _journal(op):
    os.makedirs(DONNEES, exist_ok=True)
    with open(JOURNAL, "a", encoding="utf-8") as f:
        f.write(json.dumps(op, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def lire_journal():
    ops = {}
    try:
        with open(JOURNAL, encoding="utf-8") as f:
            for ligne in f:
                try:
                    o = json.loads(ligne)
                except ValueError:
                    continue
                ops.setdefault(o["id"], {}).update(o)
    except OSError:
        pass
    return ops


def _ecrire_copies(fn):
    """Modifie l'index des copies (disques.COPIES) en place, de façon atomique. Le format version 1 admet des champs en plus."""
    try:
        with open(D.COPIES, encoding="utf-8") as f:
            brut = json.load(f)
    except FileNotFoundError:
        brut = {"version": 1, "copies": []}
    if not isinstance(brut, dict) or brut.get("version") != 1 or not isinstance(brut.get("copies"), list):
        raise Refus("index des copies d'une autre forme : rien n'y est écrit")
    brut["copies"] = fn(brut["copies"])
    os.makedirs(os.path.dirname(D.COPIES), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".copies.", dir=os.path.dirname(D.COPIES))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(brut, f, ensure_ascii=False, indent=1)
    os.replace(tmp, D.COPIES)


def _taille(d):
    return sum(os.lstat(os.path.join(b, f)).st_size for b, _, fs in os.walk(d) for f in fs)


def preparer_rangement(dossier, disque=None, titre=None, annee=None, tmdb=None, cpl=None):
    l = lire_dcp(dossier, cpl)
    v = controler_lisible(l)
    titre = titre or l["titre"]
    annee = annee or l["annee"]
    if not annee:
        raise Refus("année inconnue : donne --annee AAAA (le nom « Titre (Année) » la demande ; rien n'est deviné)")
    nom = nom_sur("%s (%d)" % (titre, int(annee)))
    registre = D.lire()
    d_reg = (D.par_chemin(registre, l["dossier"]) or {}).get("disque") if registre.get("disques") else None
    if disque and d_reg and os.path.normpath(d_reg.get("montage") or "") != os.path.normpath(os.path.abspath(disque)):
        d_reg = (D.par_chemin(registre, os.path.abspath(disque)) or {}).get("disque")
    racine = os.path.abspath(disque) if disque else (d_reg or {}).get("montage")
    if not racine:
        raise Refus("disque inconnu : donne --disque RACINE (racine du disque qui porte le DCP)")
    src = os.path.normpath(l["dossier"])
    if not src.startswith(os.path.normpath(racine) + os.sep):
        raise Refus("le DCP n'est pas sur ce disque (%s)" % racine)
    dst = os.path.join(racine, DOSSIER_DCP, nom)
    mkv = os.path.join(racine, DOSSIER_FILMS, nom, nom + " [DCP].mkv")
    dev = os.stat(racine).st_dev
    for p in (src, os.path.join(racine, DOSSIER_DCP), os.path.join(racine, DOSSIER_FILMS)):
        if os.path.exists(p) and os.stat(p).st_dev != dev:
            raise Refus("%s n'est pas sur le même disque : jamais de copie puis suppression" % p)
    if os.path.normpath(src) != os.path.normpath(dst) and os.path.lexists(dst):
        raise Refus("%s existe déjà : rien n'est fusionné ni écrasé" % dst)
    if os.path.lexists(mkv):
        raise Refus("%s existe déjà : jamais écrasé" % mkv)
    taille = _taille(src)
    libre = shutil.disk_usage(racine).free
    if libre < taille // 2 + (1 << 30):
        raise Refus("place insuffisante sur le disque : %.1f Go libres, il en faut environ %.1f" % (libre / 1e9, (taille // 2 + (1 << 30)) / 1e9))
    return {"lecture": l, "verification": v, "titre": "%s (%d)" % (titre, int(annee)), "nom": nom, "racine": racine, "src": src, "dst": dst,
            "mkv": mkv, "taille": taille, "disque_id": (d_reg or {}).get("id") if d_reg and d_reg.get("montage") and
            os.path.normpath(d_reg["montage"]) == os.path.normpath(racine) else None, "tmdb": tmdb}


def _cle_titre(cpl_id, role):
    """Deux empreintes distinctes : la version de lecture n'est JAMAIS une copie de l'original (suppression_sure ne doit pas les confondre)."""
    return "empreinte:" + hashlib.sha256(("dcp-%s:%s" % (role, cpl_id)).encode()).hexdigest()[:32]


def ranger(dossier, appliquer=False, dire=print, **k):
    """Version de lecture puis rangement de l'original (même disque, os.rename), avec .nomedia et lien dans l'index des copies."""
    r = preparer_rangement(dossier, **k)
    l = r["lecture"]
    rel = lambda p: os.path.relpath(p, r["racine"])
    if not appliquer:
        version_de_lecture(dossier, r["mkv"], simuler=True, cpl=k.get("cpl"), titre=r["titre"], dire=dire)
        dire("[simulation] rangerait l'original : %s -> %s (même disque, renommage) + .nomedia" % (rel(r["src"]), rel(r["dst"])))
        dire("[simulation] lierait les deux dans l'index des copies (%s)" % ("disque " + D.masquer(r["disque_id"]) if r["disque_id"]
                                                                              else "disque absent du registre : lien proposé, rien écrit"))
        return r
    op = {"id": time.strftime("%Y%m%d-%H%M%S") + "-" + l["cpl"][:8], "debut": int(time.time()), "etat": "en-cours", "src": r["src"],
          "dst": r["dst"], "mkv": r["mkv"], "racine": r["racine"], "cpl": l["cpl"], "crees": [], "copies": []}
    for d in (os.path.dirname(r["mkv"]), os.path.join(r["racine"], DOSSIER_DCP)):
        if not os.path.isdir(d):
            op["crees"].append(d)
    _journal(op)
    version_de_lecture(dossier, r["mkv"], simuler=False, cpl=k.get("cpl"), titre=r["titre"], dire=dire)
    st = os.stat(r["mkv"])
    op.update(mkv_taille=st.st_size, mkv_mtime=st.st_mtime_ns)
    _journal(op)
    os.makedirs(os.path.join(r["racine"], DOSSIER_DCP), exist_ok=True)
    if os.path.normpath(r["src"]) != os.path.normpath(r["dst"]):
        if os.stat(r["src"]).st_dev != os.stat(os.path.dirname(r["dst"])).st_dev:
            raise Refus("destination sur un autre disque : rien n'a bougé")
        os.rename(r["src"], r["dst"])
        op["deplace"] = True
    for p in (os.path.join(r["dst"], ".nomedia"), os.path.join(r["racine"], DOSSIER_DCP, ".nomedia")):
        if not os.path.exists(p):
            open(p, "w").close()
            op["crees"].append(p)
    _journal(op)
    if r["disque_id"]:
        jour = datetime.date.today().isoformat()
        lien = {"cpl": l["cpl"], "operation": op["id"]}
        orig = dict({"titre": _cle_titre(l["cpl"], "original"), "disque": r["disque_id"], "chemin": rel(r["dst"]), "taille_octets": r["taille"],
                     "vu_le": jour, "dcp": dict(lien, role="original", lecture=rel(r["mkv"]))}, **({"tmdb": int(r["tmdb"])} if r["tmdb"] else {}))
        lect = dict({"titre": _cle_titre(l["cpl"], "lecture"), "disque": r["disque_id"], "chemin": rel(r["mkv"]), "taille_octets": st.st_size,
                     "vu_le": jour, "dcp": dict(lien, role="lecture", original=rel(r["dst"]))}, **({"tmdb": int(r["tmdb"])} if r["tmdb"] else {}))
        _ecrire_copies(lambda cs: [c for c in cs if (c.get("dcp") or {}).get("cpl") != l["cpl"]] + [orig, lect])
        op["copies"] = [orig["titre"], lect["titre"]]
        dire("lié dans l'index des copies : %s <-> %s" % (rel(r["dst"]), rel(r["mkv"])))
    else:
        dire("disque absent du registre : lien à poser dans l'index des copies (proposé) : %s <-> %s" % (rel(r["dst"]), rel(r["mkv"])))
    op.update(etat="fait", fin=int(time.time()))
    _journal(op)
    dire("rangé : %s -> %s ; lecture : %s ; retour : dcp.py --retour %s" % (rel(r["src"]), rel(r["dst"]), rel(r["mkv"]), op["id"]))
    return dict(r, operation=op["id"])


def retour(quoi, appliquer=True, dire=print):
    ops = lire_journal()
    faits = sorted((o for o in ops.values() if o.get("etat") in ("fait", "en-cours")), key=lambda o: o["debut"])
    op = faits[-1] if quoi == "dernier" and faits else ops.get(quoi)
    if not op or op.get("etat") not in ("fait", "en-cours"):
        raise Usage("aucune opération à défaire : %s" % quoi)
    pre = "" if appliquer else "[simulation] "
    if op.get("deplace") or (os.path.isdir(op["dst"]) and not os.path.lexists(op["src"])):
        if os.path.lexists(op["src"]):
            raise Refus("%s existe de nouveau : rien n'est écrasé" % op["src"])
        dire(pre + "remet l'original : %s -> %s" % (op["dst"], op["src"]))
    for p in [x for x in op.get("crees", []) if x.endswith(".nomedia")]:
        dire(pre + "retire %s" % p)
    if os.path.isfile(op["mkv"]):
        st = os.stat(op["mkv"])
        if (st.st_size, st.st_mtime_ns) == (op.get("mkv_taille"), op.get("mkv_mtime")):
            dire(pre + "retire la version de lecture %s (refaite à volonté depuis l'original)" % op["mkv"])
        else:
            dire("la version de lecture a changé depuis le rangement : laissée en place (%s)" % op["mkv"])
    if not appliquer:
        return op
    for p in [x for x in op.get("crees", []) if x.endswith(".nomedia")]:
        if os.path.isfile(p) and os.path.getsize(p) == 0:
            os.unlink(p)
    if os.path.isdir(op["dst"]) and not os.path.lexists(op["src"]) and os.path.normpath(op["dst"]) != os.path.normpath(op["src"]):
        os.makedirs(os.path.dirname(op["src"]), exist_ok=True)
        os.rename(op["dst"], op["src"])
    if os.path.isfile(op["mkv"]):
        st = os.stat(op["mkv"])
        if (st.st_size, st.st_mtime_ns) == (op.get("mkv_taille"), op.get("mkv_mtime")):
            os.unlink(op["mkv"])
    for d in sorted([x for x in op.get("crees", []) if not x.endswith(".nomedia")], key=len, reverse=True):
        try:
            os.rmdir(d)                                  # seulement vide, et seulement s'il a été créé par ce rangement
        except OSError:
            pass
    if op.get("copies"):
        _ecrire_copies(lambda cs: [c for c in cs if (c.get("dcp") or {}).get("operation") != op["id"]])
    _journal({"id": op["id"], "etat": "retour", "retour_le": int(time.time())})
    dire("retour fait : %s" % op["id"])
    return op


# ------------------------------------------------------------------------------------------------------------------------------- ligne de commande
def _valeur(a, i):
    if i + 1 >= len(a):
        raise Usage("%s attend une valeur" % a[i])
    return a[i + 1]


def main(a):
    opts, mode, i = {}, "simuler", 0
    while i < len(a):
        x = a[i]
        if x == "--simuler":
            mode = "simuler" if mode != "retour" else mode
            opts["simuler"] = True
        elif x == "--appliquer":
            mode = "appliquer"
        elif x in ("--chercher", "--lire", "--verifier", "--dcp", "--titre", "--annee", "--tmdb", "--disque", "--cpl", "--retour"):
            opts[x[2:]] = _valeur(a, i)
            i += 1
        else:
            raise Usage("argument inconnu : %s" % x)
        i += 1
    if "retour" in opts:
        retour(opts["retour"], appliquer=not opts.get("simuler"))
        return 0
    if mode == "appliquer" and opts.get("simuler"):
        raise Usage("--simuler et --appliquer ensemble")
    if "chercher" in opts:
        for d in trouver_dcp(opts["chercher"]):
            try:
                l = lire_dcp(d, sonder=False)
                print("%s\t%s\t%s\t%d bobine(s)%s" % (d, l["titre"], l["standard"], len(l["bobines"]), "\tchiffré" if l["chiffre"] else ""))
            except Refus as e:
                print("%s\t(illisible : %s)" % (d, e))
        return 0
    if "lire" in opts:
        print(json.dumps(lire_dcp(opts["lire"]), ensure_ascii=False, indent=1))
        return 0
    if "verifier" in opts:
        v = verifier_dcp(opts["verifier"])
        print("%s (%d fichier(s) vérifié(s))" % (v["etat"], v["verifies"]))
        for d in v["details"]:
            print("  " + d)
        return 0 if v["etat"] == "complet" else 3
    if "dcp" not in opts:
        raise Usage("--dcp DOSSIER, --chercher, --lire, --verifier ou --retour attendu")
    annee = opts.get("annee")
    if annee is not None and not re.fullmatch(r"(19|20)\d\d", annee):
        raise Usage("--annee AAAA attendu")
    if opts.get("tmdb") is not None and not opts["tmdb"].isdigit():
        raise Usage("--tmdb N attendu")
    ranger(opts["dcp"], appliquer=(mode == "appliquer"), disque=opts.get("disque"), titre=opts.get("titre"),
           annee=int(annee) if annee else None, tmdb=opts.get("tmdb"), cpl=opts.get("cpl"))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Usage as e:
        print("usage : %s" % e, file=sys.stderr)
        sys.exit(2)
    except Refus as e:
        print("refusé : %s" % e, file=sys.stderr)
        sys.exit(3)
