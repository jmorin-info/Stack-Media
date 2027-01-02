# -*- coding: utf-8 -*-
"""comparer : « ce qui change » entre des fichiers DÉJÀ POSSÉDÉS d'un même titre (lot versions-possedees, v1.0.2). Fonctions PURES, stdlib seule.

Aucune lecture de disque ni de réseau : l'appelant donne des fiches (dicts) déjà mesurées. Rien n'est déduit d'un nom de fichier, sauf
l'édition (cinéma, longue, IMAX), lue comme partout dans la maison (qualite_lib.edition_fine).

Fiche (tous les champs sont facultatifs ; absent ou None = « non mesuré », jamais « identique » ni « meilleur ») :
  id, libelle (court, ex. « IMAX »), nom (nom de fichier ou édition : lu seulement pour l'édition, jamais affiché),
  emplacement (station | disque | debrideur | box), sha256, taille (octets), duree_s, debit (Mb/s),
  hauteur (int), dv ("7-FEL" "7-MEL" "7-?" "8" "5" "aucun"), hdr ("HDR10+" "HDR10" "HLG" "SDR"),
  audio [{format, canaux, langue, objets}]  (format = libellé commercial : « TrueHD Atmos », « DTS-HD Master Audio »...),
  st [{langue, format ("PGS (image)" "SRT (texte)" "ASS (texte)" "VobSub (image)"), force}]  (None = non lu ; [] = lu, aucun).
comparer(fiches) -> {n, etiquettes{id: texte}, change[phrases], identique[champs], non_mesure[phrases], champs{champ: {id: texte}}}"""
import os
import re
import sys

RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
ECART_DEBIT, ECART_DUREE_S, ECART_DUREE_LONG_S = 0.15, 90, 180
LANGUES = {"fre": "français", "eng": "anglais", "jpn": "japonais", "spa": "espagnol", "ita": "italien", "ger": "allemand", "kor": "coréen",
           "rus": "russe", "por": "portugais", "chi": "chinois", "dut": "néerlandais", "hin": "hindi", "ara": "arabe", "tur": "turc"}
CODES = {"fra": "fre", "fr": "fre", "en": "eng", "ja": "jpn", "es": "spa", "it": "ita", "de": "ger", "deu": "ger", "ko": "kor", "ru": "rus",
         "pt": "por", "zh": "chi", "zho": "chi", "nl": "dut", "nld": "dut"}
VIDES = ("", "und", "zxx", "mul", "unknown", "mis")
LIEUX = {"station": "sur la station", "disque": "sur un disque", "debrideur": "chez le débrideur", "box": "sur la box"}


def qualite_lib():
    """qualite_lib.py (scripts/qualite, lecture seule) ou None s'il est introuvable : les fonctions qui en dépendent restent prudentes."""
    d = os.path.join(RACINE, "scripts", "qualite")
    if d not in sys.path:
        sys.path.append(d)
    try:
        import qualite_lib as q
        return q
    except ImportError:
        return None


def nombre(x):
    """Nombre fini strictement positif, sinon None (NaN, inf, texte, bool = non mesuré)."""
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and x not in (float("inf"),) and x > 0 else None


def code(x):
    """Code de langue à 3 lettres : « fr-fr », « fr-ca », « en-us » (vus dans fiche-image.json) comme « fra » ou « fre » ; inconnu = tel quel."""
    c = str(x or "").strip().lower().replace("_", "-").split("-")[0]
    return CODES.get(c, c)


def etiquettes(fiches):
    """id -> libellé, ou A, B, C... (un libellé répété est suivi de sa lettre)."""
    out, vus = {}, {}
    for i, f in enumerate(fiches):
        lib = str(f.get("libelle") or "").strip() or chr(65 + i % 26)
        vus[lib] = vus.get(lib, 0) + 1
        out[f["id"]] = lib if vus[lib] == 1 else "%s (%s)" % (lib, chr(65 + i % 26))
    return out


# ---------------------------------------------------------------- valeurs lisibles (None = non mesuré)
def res_txt(f):
    h = nombre(f.get("hauteur"))
    return None if not h else "4K" if h >= 2000 else "1080p" if h >= 1000 else "720p" if h >= 700 else "%dp" % h


def dyn_txt(f):
    """Plage dynamique ; None (non mesuré) si le Dolby Vision n'est pas connu, pour ne pas opposer « HDR10 » à un fichier peut-être DV."""
    dv, hdr = f.get("dv"), f.get("hdr")
    if dv and dv != "aucun":
        return {"7-FEL": "Dolby Vision FEL", "7-MEL": "Dolby Vision MEL", "7-?": "Dolby Vision profil 7", "8": "Dolby Vision profil 8",
                "5": "Dolby Vision profil 5"}.get(str(dv), "Dolby Vision")
    if hdr == "SDR":
        return "image standard (SDR)"
    if dv is None or not hdr:
        return None
    return str(hdr)


def image_txt(f):
    return " ".join(x for x in (res_txt(f), dyn_txt(f)) if x) or None


def canaux_txt(c):
    try:
        c = int(c)
    except (TypeError, ValueError):
        return ""
    return {1: "1.0", 2: "2.0", 6: "5.1", 7: "6.1", 8: "7.1"}.get(c, "%d canaux" % c) if c > 0 else ""


def rang_piste(p):
    q = qualite_lib()
    try:
        return q.rang_audio([str(p.get("format") or "")], False) if q else 0
    except Exception:
        return 0


def meilleure_piste(f):
    L = [p for p in (f.get("audio") or []) if isinstance(p, dict) and p.get("format")]
    return max(L, key=rang_piste) if L else None


NOMS_SON = (("atmos", "truehd", "TrueHD Atmos"), ("atmos", "", "Dolby Digital Plus Atmos"), ("dts:x", "", "DTS:X"), ("imax enhanced", "", "DTS-HD MA (IMAX Enhanced)"),
            ("master audio", "", "DTS-HD MA"), ("dts-hd ma", "", "DTS-HD MA"), ("high resolution", "", "DTS-HD HR"), ("truehd", "", "TrueHD"),
            ("e-ac-3", "", "Dolby Digital Plus"), ("digital plus", "", "Dolby Digital Plus"), ("ac-3", "", "Dolby Digital"), ("dolby digital", "", "Dolby Digital"))


def nom_son(fmt):
    """Libellé court d'un format mesuré (« Dolby TrueHD with Dolby Atmos » -> « TrueHD Atmos ») ; inconnu : le libellé mesuré, tel quel."""
    t = str(fmt or "").lower()
    for a, b, n in NOMS_SON:
        if a in t and b in t:
            return n
    return str(fmt or "")


def son_txt(f):
    p = meilleure_piste(f)
    return (nom_son(p["format"]) + (" " + canaux_txt(p.get("canaux")) if canaux_txt(p.get("canaux")) else "")) if p else None


def langues_audio(f):
    """Ensemble de codes, ou None si les pistes ne sont pas lues."""
    if not isinstance(f.get("audio"), list):
        return None
    return {code(p.get("langue")) for p in f["audio"] if isinstance(p, dict) and code(p.get("langue")) not in VIDES}


def langues_txt(f):
    s = langues_audio(f)
    if s is None:
        return None
    return " + ".join(LANGUES.get(c, c) for c in sorted(s, key=lambda c: (c != "fre", c))) if s else "langue non indiquée"


def nom_st(fmt):
    """« PGS (image) » -> PGS ; « SRT (texte) » -> SRT ; « Timed Text » (vu dans les fiches) -> texte."""
    t = str(fmt or "?").strip()
    return "texte" if t.lower().startswith("timed") else t.split(" ")[0] or "?"


def st_fr(f):
    """-> (formats des sous-titres français complets, forcés ?) ou None si non lu."""
    if not isinstance(f.get("st"), list):
        return None
    S = [s for s in f["st"] if isinstance(s, dict) and code(s.get("langue")) == "fre"]
    return sorted({nom_st(s.get("format")) for s in S if not s.get("force")}), any(s.get("force") for s in S)


def st_txt(f):
    r = st_fr(f)
    if r is None:
        return None
    complets, forces = r
    if complets:
        return "français " + " + ".join(complets) + (" (et forcés)" if forces else "")
    return "français forcés seulement" if forces else "pas de sous-titres français"


def duree_txt(s):
    s = int(s)
    return "%d h %02d" % (s // 3600, s % 3600 // 60) if s >= 3600 else "%d min" % (s // 60)


RX_ANNEE = re.compile(r"[ ._(\[]((?:19|20)\d\d)(?=[ ._)\]-])")
RX_DIRECTOR = re.compile(r"director'?s?[ ._-]?cut", re.I)


def annee_nom(nom):
    """Année lue dans un NOM de fichier (« (2014) » d'abord), sinon None."""
    t = os.path.basename(str(nom or "").replace("\\", "/"))
    m = re.search(r"\(((?:19|20)\d\d)\)", t) or RX_ANNEE.search(t[1:] if t else "")
    return int(m.group(1)) if m else None


def sans_titre(nom, titre):
    """Nom de fichier (jamais les dossiers) sans le titre donné par l'appelant ; sans titre : le nom entier, rien n'est deviné."""
    t = os.path.basename(str(nom or "").replace("\\", "/"))
    mots = re.findall(r"\w+", str(titre or ""))
    if mots:
        t = re.sub(r"(?<!\w)" + r"[ ._'-]*".join(re.escape(x) for x in mots) + r"(?!\w)", " ", t, flags=re.I)
    return t


def apres_annee(t):
    m = re.search(r"\(((?:19|20)\d\d)\)", t) or RX_ANNEE.search(t[1:] if t else "")
    return t[(m.end() if m.re is not RX_ANNEE else m.end() + 1):] if m else t


def texte_edition(f):
    """Texte où chercher l'édition : l'édition donnée par le gestionnaire (f["edition"]) ; sinon le NOM du fichier (jamais les dossiers), dont on
    ne retire que le titre passé par l'appelant (f["titre"]). Sans titre, tout le nom est lu (« Film.IMAX.2010 ») : voir edition_incertaine.
    « Director.Cut » devient « Directors Cut »."""
    ed = str(f.get("edition") or "").strip()
    t = ed or sans_titre(f.get("nom"), f.get("titre"))
    return RX_DIRECTOR.sub("directors cut", t).strip()


def edition_incertaine(f):
    """Vrai si l'édition lue pourrait appartenir au TITRE : ni édition du gestionnaire, ni titre fourni, et le mot d'édition se trouve avant l'année
    (« Uncut.Gems.2019 », « Final.Cut.2004 »). Avec le titre, ou quand le mot suit l'année, la lecture est sûre."""
    if str(f.get("edition") or "").strip() or f.get("titre"):
        return False
    q = qualite_lib()
    t = texte_edition(f)
    try:
        return bool(q and t and q.edition_fine(t) != q.edition_fine(RX_DIRECTOR.sub("directors cut", apres_annee(t))))
    except Exception:
        return False


def edition_fine(f):
    """Édition fine (qualite_lib.edition_fine) ou None si rien n'est lisible (sans nom ni libellé : jamais « cinéma » par défaut)."""
    q, t = qualite_lib(), texte_edition(f)
    try:
        return q.edition_fine(t) if q and t else None
    except Exception:
        return None


def edition_txt(fine, incertaine=False):
    if not fine:
        return None
    t = _edition_txt(fine)
    return t + " (incertaine : le titre n'est pas connu)" if incertaine else t


def _edition_txt(fine):
    base, _, mots = fine.partition(":")
    nom = {"cinema": "cinéma", "imax": "IMAX", "longue": "longue", "imax+longue": "IMAX longue", "open-matte": "open matte", "autre": "autre montage"}.get(base, base)
    mots = [{"directors": "Director's Cut", "extended": "Extended", "unrated": "non censurée", "uncut": "Uncut", "tvcut": "version TV"}.get(m, m) for m in mots.split("+") if m]
    return nom + (" (%s)" % ", ".join(mots) if mots else "")


def debit_txt(f):
    d = nombre(f.get("debit"))
    return "%d Mb/s" % round(d) if d else None


def duree_val(f):
    return nombre(f.get("duree_s"))


def lieu_txt(f):
    return LIEUX.get(str(f.get("emplacement") or ""))


# ---------------------------------------------------------------- comparaison
def comparer(fiches):
    """Compare deux fichiers ou plus. Un champ est « identique » seulement si TOUS sont mesurés et égaux ; un écart ne se dit qu'entre fichiers
    mesurés ; un champ non mesuré quelque part est listé dans « non_mesure » (jamais présenté comme pareil)."""
    L = [f for f in (fiches or []) if isinstance(f, dict) and f.get("id")]
    r = {"n": len(L), "etiquettes": etiquettes(L), "change": [], "identique": [], "non_mesure": [], "champs": {}}
    if len(L) < 2:
        return r
    E = r["etiquettes"]

    def champ(nom, val, differe=None, phrase=None, complet=None):
        v = {f["id"]: val(f) for f in L}
        connus = {k: x for k, x in v.items() if x}
        r["champs"][nom] = connus
        manque = [E[k] for k, x in v.items() if not x]
        if manque:
            r["non_mesure"].append("%s : non mesuré pour %s" % (nom, ", ".join(manque)))
        if complet:
            part = [E[f["id"]] for f in L if v[f["id"]] and not complet(f)]
            if part:
                r["non_mesure"].append("%s : une partie n'est pas mesurée pour %s (HDR / Dolby Vision ou définition)" % (nom, ", ".join(part)))
                manque = manque + part
        if len(connus) < 2:
            return
        if (differe() if differe else len(set(connus.values())) > 1):
            r["change"].append(phrase(connus) if phrase else "%s : %s" % (nom, ", ".join("%s %s" % (E[k], x) for k, x in connus.items())))
        elif not manque:
            r["identique"].append(nom)

    champ("Image", image_txt, complet=lambda f: bool(res_txt(f) and dyn_txt(f)), differe=lambda: len({res_txt(f) for f in L if res_txt(f)}) > 1 or len({dyn_txt(f) for f in L if dyn_txt(f)}) > 1)
    champ("Son", son_txt)
    champ("Langues", langues_txt)
    champ("Sous-titres", st_txt)

    def debit_differe():
        d = [nombre(f.get("debit")) for f in L if debit_txt(f)]
        return len(d) > 1 and (max(d) - min(d)) / max(d) >= ECART_DEBIT
    champ("Débit", debit_txt, differe=debit_differe)

    D = [duree_val(f) for f in L if duree_val(f)]
    ecart = (max(D) - min(D)) if len(D) > 1 else 0
    champ("Durée", lambda f: duree_txt(duree_val(f)) if duree_val(f) else None, differe=lambda: ecart >= ECART_DUREE_S,
          phrase=lambda c: "Durée : %s%s" % (", ".join("%s %s" % (E[k], x) for k, x in c.items()),
                                              " (%d min d'écart : autre montage, ou fichier incomplet ?)" % round(ecart / 60) if ecart >= ECART_DUREE_LONG_S else ""))
    champ("Édition", lambda f: edition_txt(edition_fine(f), edition_incertaine(f)))
    champ("Emplacement", lieu_txt)
    r["change"] = r["change"][:8]
    return r
