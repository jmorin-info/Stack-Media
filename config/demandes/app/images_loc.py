# -*- coding: utf-8 -*-
"""images_loc.py (pwa-suite-20261224, lot Accueil du 26/12) : images LOCALES de la médiathèque, en lecture seule.

Les images en paysage, les logos des titres et les affiches (185 et 342 px) sont fabriqués par la station sous /data/fonctions/images/
et décrits par /data/fonctions/images.json (contrat : plan/fonctions-20261225/FONCTIONS-DONNEES.md). Ce module :
  - sert GET /w/img/<nom> : SEULS les noms « [a-z]+-<chiffres>(-logo|-affiche-185|-affiche-342).webp » sont acceptés (aucun autre caractère,
    donc aucune traversée de chemin), fichier ordinaire du dossier d'images uniquement (jamais un lien), image/webp, cache long avec
    validation (ETag + If-None-Match -> 304) ;
  - réécrit les URL de images.json (« /data/fonctions/images/x.webp ») vers cette route, et donne à la page, pour un titre :
    paysage, logo, logo_clair, couleur, affiche petite et grande. Tout champ absent, nul ou d'un autre type donne une valeur neutre.
Aucune écriture, aucune requête sortante."""
import json, os, re, stat, threading

DOSSIER = os.environ.get("FONCTIONS_DOSSIER", "/data/fonctions")
ROUTE = "/w/img/"
NOM = re.compile(r"[a-z]+-\d+(-logo|-affiche-(185|342))?\.webp")
CACHE = "public, max-age=2592000, must-revalidate"     # 30 jours, puis validation par ETag (les fichiers sont refaits sur place par la station)
_VERROU = threading.Lock()
_MEMO = {"m": None, "d": {}}
CTX = {}


def init(ctx):
    CTX.update(ctx or {})


def url(u):
    """URL de images.json (ou nom de fichier) -> URL servie par la page, ou "" si ce n'est pas un nom d'image admis."""
    if not isinstance(u, str) or not u:
        return ""
    nom = u.rsplit("/", 1)[-1]
    return ROUTE + nom if NOM.fullmatch(nom) else ""


def _titres():
    """titres de images.json, relus quand le fichier change ; fichier absent ou illisible : {}."""
    f = os.path.join(DOSSIER, "images.json")
    try:
        m = os.stat(f).st_mtime_ns
    except OSError:
        return {}
    with _VERROU:
        if _MEMO["m"] != m:
            try:
                with open(f, encoding="utf-8") as fh:
                    d = json.load(fh)
                t = d.get("titres") if isinstance(d, dict) else None
                _MEMO.update(m=m, d=t if isinstance(t, dict) else {})
            except (OSError, ValueError):
                _MEMO.update(m=m, d={})
        return _MEMO["d"]


def cle(genre, tmdb):
    try:
        return "%s-%d" % ("film" if genre in ("movie", "film") else "serie", int(tmdb))
    except (TypeError, ValueError):
        return ""


def titre(genre, tmdb):
    """-> {paysage, logo, logo_clair (nombre ou None), couleur, affiche, affiche_g, l, h} ; champs vides quand l'image n'existe pas."""
    x = _titres().get(cle(genre, tmdb))
    x = x if isinstance(x, dict) else {}
    a = x.get("affiche") if isinstance(x.get("affiche"), dict) else {}
    lc = x.get("logo_clair")
    nb = lambda v: v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0
    c = x.get("couleur_dominante")
    return {"paysage": url(x.get("paysage")), "logo": url(x.get("logo")),
            "logo_clair": float(lc) if isinstance(lc, (int, float)) and not isinstance(lc, bool) else None,
            "couleur": c if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c) else "",
            "affiche": url(a.get("petite")), "affiche_g": url(a.get("grande")), "l": nb(x.get("largeur")), "h": nb(x.get("hauteur"))}


def affiche(genre, tmdb, grande=True):
    """Affiche locale (342 px par défaut, 185 px sinon), ou "" : l'appelant garde alors son repli."""
    t = titre(genre, tmdb)
    return (t["affiche_g"] or t["affiche"]) if grande else (t["affiche"] or t["affiche_g"])


_TIERS = ("http://", "https://")


def localiser(corps, _p=0):
    """Réponse JSON d'une route de la page : partout où une carte (type movie|tv + tmdb) porte une affiche ou une image de fond venue d'un
    site tiers et que la station a l'image LOCALE, l'adresse est remplacée. Sans image locale : l'adresse d'origine reste (repli).
    L'objet reçu n'est JAMAIS modifié (il peut être gardé en mémoire et servi aussi à la box, qui a besoin des adresses complètes) : seules
    les branches changées sont recopiées. Ne lève jamais : toute forme inattendue est rendue telle quelle."""
    try:
        if _p > 7:
            return corps
        if isinstance(corps, list):
            neuf = None
            for n, x in enumerate(corps):
                if isinstance(x, (dict, list)):
                    y = localiser(x, _p + 1)
                    if y is not x:
                        neuf = neuf or list(corps)
                        neuf[n] = y
            return neuf or corps
        if isinstance(corps, dict):
            neuf = None
            g, tm = corps.get("type") or corps.get("genre"), corps.get("tmdb")
            if g in ("movie", "tv", "film", "serie") and isinstance(tm, (int, str)) and not isinstance(tm, bool) and str(tm).isdigit():
                t = None
                for k, champ in (("poster", "affiche_g"), ("affiche", "affiche_g"), ("fond", "paysage"), ("fanart", "paysage"), ("backdrop", "paysage")):
                    v = corps.get(k)
                    if isinstance(v, str) and v.startswith(_TIERS):
                        t = t or titre("tv" if g in ("tv", "serie") else "movie", tm)
                        loc = t[champ] or (t["affiche"] if champ == "affiche_g" else "")
                        if loc:
                            neuf = neuf or dict(corps)
                            neuf[k] = loc
            for k, x in corps.items():
                if isinstance(x, (dict, list)):
                    y = localiser(x, _p + 1)
                    if y is not x:
                        neuf = neuf or dict(corps)
                        neuf[k] = y
            return neuf or corps
    except Exception:
        pass
    return corps


def route(h, meth, chemin):
    if not chemin.startswith(ROUTE):
        return False
    if meth not in ("GET", "HEAD"):
        h.envoyer(405, {"erreur": "méthode"})
        return True
    nom = chemin[len(ROUTE):]
    if not NOM.fullmatch(nom):
        h.envoyer(404, {"erreur": "inconnu"})
        return True
    if not h.exiger_web():
        return True
    f = os.path.join(DOSSIER, "images", nom)
    try:
        st = os.lstat(f)
        if not stat.S_ISREG(st.st_mode):          # ni lien, ni dossier
            raise OSError("pas un fichier ordinaire")
        etag = '"%x-%x"' % (st.st_mtime_ns, st.st_size)
        if (h.headers.get("If-None-Match") or "") == etag:
            h.send_response(304)
            h.send_header("ETag", etag)
            h.send_header("Cache-Control", CACHE)
            h.send_header("Connection", "close")
            h.end_headers()
            return True
        with open(f, "rb") as fh:
            b = fh.read()
    except OSError:
        h.envoyer(404, {"erreur": "inconnu"})
        return True
    try:
        h._envoyer_octets(200, b, "image/webp", CACHE, etag, False)
    except OSError:
        h.close_connection = True
        h._coupe = True
    return True
