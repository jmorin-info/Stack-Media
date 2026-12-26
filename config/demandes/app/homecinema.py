"""pwa-suite-20261224 : « Ma chaîne home cinéma » et ligne « Son » des Détails (données du chantier home-cinema-v1-20261224, lecture seule).

GET /w/home-cinema  (auth web) -> chaîne (TV, lecteur, barre), formats décodés en phrases simples, titres en DTS sans perte, Dolby Vision perdu,
                                  et l'index {« titre (année) » normalisé : codec} pour la ligne « Son » d'une fiche.
Sources : /data/home-cinema/chaine-decodage.json, exposition-dts.json, dv-perdu.json (écrits chaque matin à 07:05 par home-cinema-releve.py).
Fichier absent ou illisible : la carte et la ligne ne s'affichent pas (rien d'alarmant, aucune erreur visible).
"""
import json, os, re, sys, threading, time, unicodedata

DOSSIER = os.environ.get("HOME_CINEMA_DOSSIER", "/data/home-cinema")
# fiche image par fichier (chantier dv-cm-20261224, plan/DV-CM-20261224.md § 6) : config/qualite/fiche-image.json n'est pas monté dans le
# conteneur ; lue ici si une copie est posée dans les données de la page (/data/qualite/fiche-image.json), sinon la ligne vient des badges.
FICHE_IMAGE = os.environ.get("FICHE_IMAGE", "/data/qualite/fiche-image.json")
_C = {"m": None, "v": None}
_V = threading.Lock()
CODECS = {"DTS-X": "dtsx", "DTS:X": "dtsx", "DTS-HD MA": "dtshd_ma", "DTS-HD HRA": "dtshd_hra", "DTS": "dts", "DTS-ES": "dts"}


def norm(t):
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _lire(n):
    try:
        with open(os.path.join(DOSSIER, n), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def phrase(cle, f):
    """[pur] Ce que la chaîne fait d'un format, en français simple."""
    if not f:
        return ""
    nom = {"dtsx": "DTS:X", "dtshd_ma": "DTS-HD Master Audio (sans perte)", "dtshd_hra": "DTS-HD High Resolution", "dts": "DTS (avec perte)",
           "truehd_atmos": "Dolby Atmos (TrueHD, sans perte)", "truehd": "Dolby TrueHD (sans perte)", "ddp_joc": "Dolby Atmos (Dolby Digital Plus)",
           "ddp": "Dolby Digital", "lpcm8": "PCM 8 canaux"}.get(cle, f.get("nom") or cle)
    if f.get("tv_relaie") is True and f.get("barre_decode") is True:
        return "%s : transmis tel quel par la TV, décodé par la barre de son" % nom
    if f.get("tv_relaie") is True:
        return "%s : transmis tel quel par la TV, à vérifier à l'afficheur de la barre" % nom
    if f.get("tv_relaie") is False:
        return "%s : la TV ne le transmet pas (la box envoie une autre piste)" % nom
    return "%s : à vérifier" % nom


def images_films(chemin=None):
    """{tmdb (texte) : {"court", "phrase", "alertes": [texte]}} des films, entrée la plus récente par film ; {} sans fichier."""
    try:
        with open(chemin or FICHE_IMAGE, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for x in (d.get("titres") or {}).values():
        t = str(x.get("tmdb_id") or "")
        if x.get("service") != "radarr" or not t.isdigit() or not x.get("court"):
            continue
        if t in out and str(out[t]["_d"]) >= str(x.get("date") or ""):
            continue
        ch = x.get("chaine") if isinstance(x.get("chaine"), dict) else {}
        out[t] = {"court": x.get("court"), "phrase": x.get("phrase") or "", "_d": x.get("date") or "",
                  "chaine": ch.get("phrase") or "", "son_vo": x.get("son_vo") or "",
                  "alertes": [y.get("texte") for y in x.get("signalements") or [] if y.get("gravite") == "a-regarder" and y.get("texte")][:2]}
    for v in out.values():
        v.pop("_d", None)
    return out


def reglages_dv():
    """pwa-suite-20261224 : « Ta chaîne d'image » (reglages-dv.json, résumé daté de la sauvegarde de la box ; la box n'est jamais interrogée)."""
    d = _lire("reglages-dv.json")
    if not isinstance(d, dict) or not d.get("reglages"):
        return None
    return {k: d.get(k) for k in ("releve_du", "mention", "build", "lignee", "phrase", "conforme", "conseils")} | {
        "reglages": [{k: r.get(k) for k in ("cle", "libelle", "valeur", "ecart")} for r in d["reglages"] if isinstance(r, dict)]}


def donnees():
    noms = ("chaine-decodage.json", "exposition-dts.json", "dv-perdu.json")
    try:
        m = tuple(os.stat(os.path.join(DOSSIER, n)).st_mtime for n in noms)
    except OSError:
        m = None
    try:
        m = (m, os.stat(FICHE_IMAGE).st_mtime)
    except OSError:
        m = (m, None)
    try:
        m = (m, os.stat(os.path.join(DOSSIER, "reglages-dv.json")).st_mtime)
    except OSError:
        m = (m, None)
    with _V:
        if _C["v"] is not None and _C["m"] == m:
            return _C["v"]
    ch, ex, dv = (_lire(n) for n in noms)
    images = images_films()
    if not ch:
        v = {"ok": False, "images": images, "dvreg": reglages_dv()}
    else:
        fm = ch.get("formats") or {}
        films = {}
        for x in ((ex or {}).get("films") or {}).get("liste") or []:
            films[norm(x.get("titre"))] = x.get("codec")
        for x in ((ex or {}).get("films") or {}).get("liste_dts_avec_perte") or []:
            films.setdefault(norm(x.get("titre")), x.get("codec"))
        pc = ((ex or {}).get("films") or {}).get("par_codec") or {}
        v = {"ok": True, "chaine": ch.get("chaine") or {}, "maj": ch.get("maj"),
             "formats": [{"cle": k, "nom": f.get("nom"), "phrase": phrase(k, f), "decode": f.get("barre_decode") is True,
                          "vu_afficheur": f.get("vu_afficheur") is True} for k, f in fm.items()],
             "dts": {"sans_perte": ((ex or {}).get("films") or {}).get("exposes"), "par_codec": pc,
                     "avec_perte": ((ex or {}).get("films") or {}).get("dts_avec_perte"),
                     "series": [x.get("serie") for x in ((ex or {}).get("series") or {}).get("liste") or []]},
             "dv": (dv or {}).get("compte") or {}, "quand": (ex or {}).get("quand"),
             "films": films, "images": images, "dvreg": reglages_dv(), "sons": {c: phrase(CODECS[c], fm.get(CODECS[c])) for c in CODECS if fm.get(CODECS[c])}}
    with _V:
        _C.update(m=m, v=v)
    return v


def pour_enfants(v):
    """Profil Enfants (pwa-verif-20261226) : seulement les titres marqués « enfants » (les films sont rangés par nom, le filtre commun ne les reconnaît pas)."""
    A = sys.modules.get("accueil")
    L = [x for x in (A.index_titres() if A else []) if isinstance(x, dict) and x.get("enfants") is True and str(x.get("cle") or "").startswith("film-")]
    ids, noms = {x["cle"][5:] for x in L}, {norm("%s (%s)" % (x.get("titre"), x.get("annee"))) for x in L}
    return dict(v, films={k: c for k, c in (v.get("films") or {}).items() if k in noms}, images={k: c for k, c in (v.get("images") or {}).items() if k in ids},
                dts=dict(v.get("dts") or {}, series=[]))


def route(h, meth, chemin):
    if chemin != "/w/home-cinema" or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    fe, v = sys.modules.get("filtre_enfants"), donnees()
    h.envoyer(200, pour_enfants(v) if (fe.actif(h) if fe else h.profil_impose() == "enfants") else v)
    return True
