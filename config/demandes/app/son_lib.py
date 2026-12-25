"""pwa-suite-20261224 (cohérence, constat 2) : UNE seule source pour le son d'un film, partout (badge, une, fiche, « Versions et qualité »).

Source : /data/pistes-audio.json (mesure des pistes de chaque fichier ; « attendue » = la piste réellement servie selon les règles de langue
du foyer : VO pour la prise de vues réelles, VF pour les dessins animés…). Radarr ne décrit que la PREMIÈRE piste (souvent la VF) : il ne
sert plus qu'en repli, quand le film n'a pas été mesuré.

Fonctions : piste(tmdb) -> {"vo": {...}, "vf": {...} | None, "regle"} ou None ; texte(tmdb) -> « VO : TrueHD Atmos 7.1 · sans perte · VF : DTS 5.1 » ;
court(tmdb) -> « son Atmos » ; badge(tmdb) -> "Atmos" | "DTS:X" | "" | None (None = pas mesuré).
"""
import json, os, re

PISTES = os.environ.get("PISTES_AUDIO", "/data/pistes-audio.json")
_C = {"m": None, "idx": {}}
TMDB = re.compile(r"\{tmdb-(\d+)\}")
SANS_PERTE = {"truehd", "dtshd_ma", "flac", "pcm", "alac"}
NOMS = {"AC3": "Dolby Digital", "EAC3": "Dolby Digital Plus", "EAC3 Atmos": "Dolby Digital Plus Atmos", "DTS-X": "DTS:X", "DTS-HD MA": "DTS-HD MA",
        "DTS-HD HRA": "DTS-HD HRA", "DTS-ES": "DTS-ES", "HE-AAC": "AAC", "WMA": "WMA"}


def _index():
    try:
        m = os.stat(PISTES).st_mtime
    except OSError:
        _C.update(m=None, idx={})
        return {}
    if _C["m"] == m:
        return _C["idx"]
    idx = {}
    try:
        with open(PISTES, encoding="utf-8") as f:
            d = json.load(f)
        for k, v in (d.items() if isinstance(d, dict) else []):
            t = TMDB.search(k)
            if t and isinstance(v, dict) and v.get("type") == "film" and (v.get("attendue") or {}).get("codec"):
                idx.setdefault(int(t.group(1)), v)
    except (OSError, ValueError):
        idx = {}
    _C.update(m=m, idx=idx)
    return idx


def _canaux(c):
    try:
        c = float(c)
    except (TypeError, ValueError):
        return ""
    return ("%.1f" % c) if c else ""


def _piste_txt(codec, canaux, famille):
    nom = NOMS.get(codec, codec or "")
    spatial = "Atmos" in nom or "DTS:X" in nom
    sp = (famille in SANS_PERTE) or codec == "DTS-X"
    return (nom + ("" if spatial or not _canaux(canaux) else " " + _canaux(canaux))).strip(), sp


def piste(tmdb):
    try:
        v = _index().get(int(tmdb))
    except (TypeError, ValueError):
        return None
    if not v:
        return None
    a = v["attendue"]
    t, sp = _piste_txt(a.get("codec"), a.get("canaux"), a.get("famille"))
    r = {"regle": v.get("regle"), "langue": a.get("langue"), "vo": {"texte": t, "sans_perte": sp, "codec": a.get("codec"), "langue": a.get("langue")}, "vf": None}
    if a.get("langue") != "fre":
        fr = [p for p in v.get("pistes") or [] if len(p) >= 4 and p[1] == "fre"]
        if fr:
            def poids(p):
                fam = "dtshd_ma" if "DTS-HD MA" in str(p[2]) else "truehd" if "TrueHD" in str(p[2]) else ""
                return (fam in SANS_PERTE, "Atmos" in str(p[2]) or "DTS-X" in str(p[2]), float(p[3] or 0))
            p = max(fr, key=poids)
            tf, spf = _piste_txt(p[2], p[3], "truehd" if "TrueHD" in str(p[2]) else "dtshd_ma" if "DTS-HD MA" in str(p[2]) else "")
            r["vf"] = {"texte": tf, "sans_perte": spf}
    return r


def texte(tmdb):
    """« VO : TrueHD Atmos · sans perte · VF : DTS 5.1 » (VO = la piste réellement écoutée) ; "" si pas mesuré."""
    p = piste(tmdb)
    if not p:
        return ""
    vo = p["vo"]
    etiquette = "VF" if p["langue"] == "fre" else "VO"
    t = "%s : %s · %s" % (etiquette, vo["texte"], "sans perte" if vo["sans_perte"] else "compressé")
    if p["vf"]:
        t += " · VF : %s" % p["vf"]["texte"]
    return t


NOMS_LANGUE = {"fre": "VF", "eng": "anglais", "jpn": "japonais", "spa": "espagnol", "ger": "allemand", "ita": "italien", "kor": "coréen"}


def langues(tmdb):
    """Audit E3 : les langues du fichier d'après les pistes MESURÉES (une seule source, la même que la ligne Son) ; "" si pas mesuré."""
    try:
        v = _index().get(int(tmdb))
    except (TypeError, ValueError):
        return ""
    if not v:
        return ""
    L = []
    for p in v.get("pistes") or []:
        if len(p) >= 2 and p[1] and p[1] not in ("und", "zxx") and p[1] not in L:
            L.append(p[1])
    if not L:
        return ""
    autres = [x for x in L if x != "fre"]
    if "fre" in L and not autres:
        regle = str(v.get("regle") or "")
        return "VF seule" + (" : la VO manque" if regle.startswith("vo") else "")
    vo = ", ".join(NOMS_LANGUE.get(x, x) for x in autres[:2])
    return ("VF + VO (%s)" % vo) if "fre" in L else ("VO (%s)" % vo)


def badge(tmdb):
    p = piste(tmdb)
    if not p:
        return None
    c = p["vo"]["codec"] or ""
    return "Atmos" if "Atmos" in c else "DTS:X" if c == "DTS-X" else ""


def court(tmdb):
    p = piste(tmdb)
    if not p:
        return ""
    b = badge(tmdb)
    return "son " + (b or re.sub(r" \d\.\d$", "", p["vo"]["texte"]))
