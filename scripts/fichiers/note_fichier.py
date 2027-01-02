#!/usr/bin/env python3
"""note_fichier.py (v102, lot fichiers) : note INFORMATIVE d'un fichier possédé : 0-100, lettre A-E, raisons en clair (image, son, langues,
sous-titres). Fonction pure : elle lit des mesures déjà présentes (entrée de config/qualite/fiche-image.json, et un petit contexte :
nom d'origine, qualité Radarr, langue d'origine), ne lit aucun fichier, ne déclenche RIEN (ni recherche, ni remplacement, ni suppression).

Préférences de la maison, dans l'ordre des points : remux et source d'abord ; vrai Dolby Vision FEL avant l'Atmos ; puis IMAX ; puis version
longue. Un animé au vrai format 4:3 ne perd aucun point de résolution ni de dynamique. Un film français en VF normale est complet.
Une mesure absente, illisible ou NaN est « non mesurée » : elle sort du calcul ET la note est annoncée « partielle » (part mesurée en %,
et « plancher » = note si tout le non mesuré valait zéro). Jamais une fausse bonne nouvelle : sous PART_MINI de mesure, pas de lettre.

TABLE = pondération unique : chaque critère a un maximum de points et une échelle ; tout se règle ici.
"""
import math, re

TABLE = {
    "source":     {"max": 30, "echelle": {"remux": 30, "bluray": 22, "web-dl": 14, "webrip": 10, "autre": 6}},
    "resolution": {"max": 10, "echelle": {2160: 10, 1080: 6, 720: 3, 0: 1}},
    "dynamique":  {"max": 22, "echelle": {"dv-fel": 22, "dv-mel": 17, "dv-p8": 15, "dv-p5": 10, "hdr10+": 11, "hdr10": 9, "sdr": 0}},
    "son":        {"max": 16, "echelle": {"truehd-atmos": 16, "dts-x": 15, "sans-perte": 12, "ddp-atmos": 9, "avec-perte": 5, "stereo": 3}},
    "langues":    {"max": 10, "echelle": {"vo+vf": 10, "vo": 6, "vf-seule": 5}},
    "sous-titres": {"max": 7, "echelle": {"fr-texte": 7, "fr-image": 5, "absent": 0}},
    "edition":    {"max": 5, "echelle": {"imax": 4, "longue": 2}},       # BONUS en points sur 100, hors moyenne : une édition normale n'est ni comptée ni pénalisée
    "format":     {"max": 0},                                           # animé 4:3 d'origine : aucun point perdu (voir resolution/dynamique)
}
LETTRES = ((85, "A"), (70, "B"), (55, "C"), (40, "D"), (0, "E"))
PART_MINI = 50            # en dessous de cette part mesurée (en %), la lettre est « ? »


def _n(v):
    try:
        x = float(v)
        return None if math.isnan(x) or math.isinf(x) else x
    except (TypeError, ValueError):
        return None


_ALIAS = {}
for _c, _a in {"fre": "fr fra fre french vff vfq", "eng": "en eng english", "spa": "es sp esp spa spanish", "ger": "de deu ger german",
               "ita": "it ita italian", "jpn": "ja jp jpn japanese", "kor": "ko kor korean", "chi": "zh zho chi cmn yue chinese mandarin",
               "dut": "nl nld dut dutch", "por": "pt por portuguese", "rus": "ru rus russian", "pol": "pl pol polish",
               "swe": "sv swe swedish", "dan": "da dan danish", "nor": "no nb nn nob nno nor norwegian", "cze": "cs ces cze czech",
               "rum": "ro ron rum romanian", "hin": "hi hin hindi", "ara": "ar ara arabic", "tur": "tr tur turkish"}.items():
    for _x in _a.split():
        _ALIAS[_x] = _c


def norm_langue(c):
    """Code de langue normalisé (convention de qualite_lib : fre, eng, jpn...) : « fr-fr », « fr-CA », « fra », « French » -> fre ;
    « en-US » -> eng ; « zh-hans » -> chi. Vide, « und » ou « zxx » (sans parole) -> None (non mesuré)."""
    c = str(c or "").strip().lower()
    if not c or c in ("und", "unk", "unknown", "zxx", "mis", "mul"):
        return None
    return _ALIAS.get(re.split(r"[-_]", c)[0], re.split(r"[-_]", c)[0])


def _source(nom, qualite, signaux):
    t = ("%s %s" % (nom or "", qualite or "")).lower()
    if not t.strip():
        return None
    if "remux" in t:
        return "remux" if "faux-remux" not in signaux else "bluray"
    if re.search(r"blu-?ray|bdrip|brrip|bdmv", t):
        return "bluray"
    if re.search(r"web-?dl|(?<![a-z0-9])(?:amzn|dsnp|atvp|hmax|nf)(?![a-z0-9])", t):
        return "web-dl"
    if "webrip" in t:
        return "webrip"
    return "autre"


def _dynamique(fiche, ctx):
    img = fiche.get("image") or {}
    p, couche = str(fiche.get("profil") or ""), fiche.get("couche")
    if p == "aucun":
        p = ""
    if p or (fiche.get("categorie") == "dv" and p != "aucun"):
        if p.startswith("7"):
            return "dv-fel" if couche == "FEL" else ("dv-mel" if couche == "MEL" else None)   # couche inconnue : non mesuré
        return "dv-p5" if p.startswith("5") else ("dv-p8" if p.startswith("8") else None)
    if img.get("hdr10plus"):
        return "hdr10+"
    if img.get("transfert") in ("PQ", "HLG") or "HDR" in str(img.get("hdr_format") or ""):
        return "hdr10"
    if img.get("transfert") == "SDR" or ctx.get("hdr") == "SDR":
        return "sdr"
    return None


def _son(audio, langue_vo):
    """Meilleure piste de la langue d'origine (à défaut, toutes) -> clé de l'échelle."""
    pistes = [a for a in audio if not langue_vo or norm_langue(a.get("langue")) == langue_vo] or audio
    def cle(a):
        f = str(a.get("format") or "").lower()
        if "truehd" in f and a.get("objets"): return "truehd-atmos", 6
        if "dts:x" in f or ("dts" in f and a.get("objets")): return "dts-x", 5
        if a.get("sans_perte"): return "sans-perte", 4
        if a.get("objets"): return "ddp-atmos", 3
        return ("stereo", 1) if (_n(a.get("canaux")) or 6) <= 2 else ("avec-perte", 2)
    return max((cle(a) for a in pistes), key=lambda c: c[1])[0] if pistes else None


def note_fichier(fiche, ctx=None):
    """fiche : entrée de fiche-image.json (ou None) ; ctx : {nom, qualite, hauteur, hdr, langue_vo (« fre », « fr-FR », « French »... : normalisée ; à défaut image.son_vo.langue), version_hdr_connue (SDR pénalisé seulement si vrai), anime_43 (vrai 4:3 d'origine, fichier 4:3),
    edition}. -> {note, lettre, partielle, mesure_pct, plancher, raisons: [{axe, points, max, texte}], non_mesure: [axes]}."""
    fiche, ctx = fiche or {}, ctx or {}
    img = fiche.get("image") or {}
    signaux = {s.get("code") for s in fiche.get("signalements") or [] if isinstance(s, dict)}
    nom = fiche.get("nom_origine") or ctx.get("nom") or str(fiche.get("chemin") or "").rsplit("/", 1)[-1]
    vo = norm_langue(ctx.get("langue_vo")) or norm_langue((img.get("son_vo") or {}).get("langue"))    # sinon : langues non mesurées
    anime43 = bool(ctx.get("anime_43"))
    crit = []          # (axe, points | None, max, texte)

    def ajouter(axe, cle, texte, echelle_cle=None):
        e = TABLE[axe]
        crit.append((axe, None if cle is None else min(e["echelle"][cle], e["max"]), e["max"], texte))

    s = _source(nom, ctx.get("qualite"), signaux)
    ajouter("source", s, {"remux": "remux : le disque tel quel", "bluray": "encodage depuis un Blu-ray" + (" (signalé faux remux)" if "faux-remux" in signaux else ""),
                          "web-dl": "source WEB", "webrip": "source WEB enregistrée", "autre": "source peu précise", None: "source non mesurée"}[s])
    h = _n(img.get("res")) or _n(ctx.get("hauteur"))
    dyn = _dynamique(fiche, ctx)
    if anime43:
        ajouter("resolution", 2160, "animé au vrai format 4:3 : pas de perte pour la résolution")
        ajouter("dynamique", "dv-fel", "animé au vrai format 4:3 : pas de perte pour la dynamique")
    else:
        hk = None if h is None else (2160 if h >= 2000 else 1080 if h >= 1000 else 720 if h >= 700 else 0)
        ajouter("resolution", hk, "image en %s" % ({2160: "4K", 1080: "1080p", 720: "720p", 0: "définition standard"}[hk] if hk is not None else "résolution non mesurée"))
        if dyn == "sdr" and not ctx.get("version_hdr_connue"):
            crit.append(("dynamique", 0, 0, "image SDR : pas un défaut du fichier (aucune version HDR connue), dynamique non comptée"))
        else:
            ajouter("dynamique", dyn, {"dv-fel": "vrai Dolby Vision FEL", "dv-mel": "Dolby Vision MEL (couche minime)", "dv-p8": "Dolby Vision profil 8",
                                       "dv-p5": "Dolby Vision profil 5", "hdr10+": "HDR10+", "hdr10": "HDR10", "sdr": "image SDR",
                                       None: "dynamique non mesurée"}[dyn])
    audio = img.get("audio") if isinstance(img.get("audio"), list) else None
    son = _son(audio, vo) if audio is not None else None
    ajouter("son", son, {"truehd-atmos": "son TrueHD Atmos", "dts-x": "son DTS:X", "sans-perte": "son sans perte", "ddp-atmos": "son DD+ Atmos",
                         "avec-perte": "son avec perte", "stereo": "son stéréo", None: "son non mesuré"}[son])
    langs = {norm_langue(a.get("langue")) for a in audio or []} - {None}
    if not langs or not vo:
        lg = None                                   # pas de piste lue ou langue d'origine inconnue : non mesuré, jamais « VO seule » par défaut
    elif vo == "fre":
        lg = "vo+vf" if "fre" in langs else None   # film français : sa VO est sa VF, la VF normale est complète
    else:
        fr, autre = "fre" in langs, bool(langs - {"fre"})
        lg = "vo+vf" if fr and autre else ("vf-seule" if fr else "vo")
    ajouter("langues", lg, {"vo+vf": "VO et VF présentes", "vo": "VO seule, sans VF", "vf-seule": "VF seule, VO absente",
                            None: "langues non mesurées" + ("" if vo else " (langue d'origine inconnue)")}[lg])
    sts = img.get("sous_titres") if isinstance(img.get("sous_titres"), list) else None
    if sts is None:
        ajouter("sous-titres", None, "sous-titres non mesurés")
    else:
        fr = [t for t in sts if norm_langue(t.get("langue")) == "fre"]
        if vo == "fre" and not fr:
            crit.append(("sous-titres", 0, 0, "film français : sous-titres français non exigés"))
        else:
            k = "fr-texte" if any(not t.get("image") for t in fr) else ("fr-image" if fr else "absent")
            ajouter("sous-titres", k, {"fr-texte": "sous-titres français en texte", "fr-image": "sous-titres français en image (PGS)",
                                       "absent": "pas de sous-titres français"}[k])
    ed = ctx.get("edition") or ""
    tn = ("%s %s" % (nom or "", ed)).lower()
    if re.search(r"(?<![a-z])imax(?![a-z])(?![ ._-]*enhanced)", tn):
        ajouter("edition", "imax", "édition IMAX")
    elif re.search(r"extended|director'?s?[ ._-]?cut|version[ ._-]?longue|unrated|uncut|integrale|intégrale", tn):
        ajouter("edition", "longue", "version longue")
    base = [c for c in crit if c[0] != "edition" and c[2] > 0]
    mesures = [c for c in base if c[1] is not None]
    bonus = sum(c[1] for c in crit if c[0] == "edition" and c[1] is not None)
    total_max, mx, pts = sum(c[2] for c in base), sum(c[2] for c in mesures), sum(c[1] for c in mesures)
    non = [c[0] for c in crit if c[1] is None]
    part = round(100 * mx / max(1, total_max))
    note = round(min(100, 100 * pts / mx + bonus)) if mx else None
    plancher = round(min(100, 100 * pts / total_max + bonus)) if total_max else None
    lettre = next((l for s_, l in LETTRES if note >= s_), "E") if (note is not None and part >= PART_MINI) else "?"
    return {"note": note, "lettre": lettre, "partielle": bool(non), "mesure_pct": part, "plancher": plancher,
            "raisons": [{"axe": a, "points": p, "max": m, "texte": t} for a, p, m, t in crit],
            "non_mesure": non, "informatif": True}
