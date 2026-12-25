"""pwa-suite-20261224 : dates de sortie MONDIALES et « Vient de sortir » (fichiers préparés par la station sous /data/sorties/).

monde.json      : par film, première date mondiale (salle, numérique, physique, télé) avec le pays, dates US et françaises,
                  et « peut_exister » (date à partir de laquelle une bonne version peut exister).
nouveautes.json : ce qui est réellement paru (qualité annoncée, en français ou non, prenable ou non, pourquoi ça le concerne).

Fonctions : film(tmdb), peut_exister(tmdb) -> date | None, phrase(tmdb) -> « Sorti le 12/12 aux États-Unis · en France le 08/01 »,
nouveautes() -> liste (sans aucun nom d'indexeur). Fichier absent ou illisible : rien (None, "" ou []).
"""
import datetime, json, os

DOSSIER = os.environ.get("SORTIES_DONNEES", "/data/sorties")
_C = {}

# préposition devant le nom du pays (« aux États-Unis », « au Japon », « en France ») ; défaut : « en »
AUX = {"US", "NL", "PH", "AE"}
AU = {"JP", "CA", "GB", "BR", "MX", "PT", "DK", "LU", "MA", "CL", "PE", "VN", "KR", "TW", "QA", "NZ"}


def _lire(nom):
    p = os.path.join(DOSSIER, nom)
    try:
        m = os.stat(p).st_mtime
    except OSError:
        _C.pop(nom, None)
        return None
    c = _C.get(nom)
    if c and c[0] == m:
        return c[1]
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = None
    _C[nom] = (m, d)
    return d


def _jour(s):
    try:
        return datetime.date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def film(tmdb):
    d = _lire("monde.json")
    if not isinstance(d, dict):
        return None
    try:
        t = int(tmdb)
    except (TypeError, ValueError):
        return None
    idx = _C.get("monde-idx")
    if not idx or idx[0] is not d:
        idx = (d, {int(f["tmdb"]): f for f in d.get("films") or [] if isinstance(f, dict) and str(f.get("tmdb", "")).isdigit()})
        _C["monde-idx"] = idx
    return idx[1].get(t)


JOURS_SALLE = 45   # même délai qu'avant (dispo.JOURS_CINEMA_AVANT_RECHERCHE), mais compté depuis la première salle MONDIALE


def peut_exister(tmdb):
    """Date à partir de laquelle une bonne version peut exister : « peut_exister » de la station ; à défaut la première sortie numérique ou
    physique mondiale ; à défaut la première salle mondiale + 45 jours. None sans données pour ce film."""
    f = film(tmdb)
    if not f:
        return None
    j = _jour((f.get("peut_exister") or {}).get("date"))
    if j:
        return j
    v = [x for x in (_jour((f.get(k) or {}).get("date")) for k in ("numerique", "physique")) if x]
    if v:
        return min(v)
    c = _jour((f.get("salle") or {}).get("date"))
    return c + datetime.timedelta(days=JOURS_SALLE) if c else None


def premiere(f):
    """Première sortie (salle, numérique ou physique) dans le monde : (date, code pays, nom du pays) ou None."""
    l = []
    for k in ("salle", "numerique", "physique"):
        x = f.get(k) or {}
        j = _jour(x.get("date"))
        if j:
            l.append((j, x.get("pays") or "", x.get("pays_nom") or ""))
    return min(l) if l else None


def lieu(code, nom):
    if code == "FR" or nom == "France":
        return "en France"
    if not nom:
        return ""
    return ("aux " if code in AUX else "au " if code in AU else "en ") + nom


def _court(j):
    return j.strftime("%d/%m") + ("" if j.year == datetime.date.today().year else "/%d" % j.year)


def phrase(tmdb, auj=None):
    """« Sorti le 12/12 aux États-Unis · en France le 08/01 » ; une seule date si la première sortie est française ; "" sans données."""
    f = film(tmdb)
    if not f:
        return ""
    p = premiere(f)
    if not p:
        return ""
    a = auj or datetime.date.today()
    j, code, nom = p
    t = ("Sorti le %s" if j <= a else "Sort le %s") % _court(j)
    ou = lieu(code, nom)
    if ou:
        t += " " + ou
    if ou != "en France":
        fr = [x for x in (_jour((f.get("fr") or {}).get(k)) for k in ("salle", "numerique", "physique")) if x]
        if fr and min(fr) == j:
            t += " · le même jour en France"
        elif fr:
            t += " · en France le %s" % _court(min(fr))
        else:
            t += " · en France : date inconnue"
    return t


def nouveautes():
    d = _lire("nouveautes.json")
    if not isinstance(d, dict):
        return []
    r = []
    for e in d.get("elements") or []:
        if not isinstance(e, dict) or not e.get("titre"):
            continue
        r.append({k: e.get(k) for k in ("cle", "genre", "tmdb", "tvdb", "titre", "annee", "saison", "episodes", "saison_complete", "paru",
                                          "quand", "taille_go", "qualite", "palier", "francais", "prenable", "pourquoi", "action")})
    return r


ORDRE = {"attendu": 0, "ma-liste": 1, "saga": 2, "suivi": 2}


def vue_nouveautes():
    """« Vient de sortir » : d'abord ce qu'il attend (attendu, Ma liste, saga, série suivie), puis le reste (goûts) ; plus récent d'abord."""
    l = nouveautes()
    l.sort(key=lambda e: str(e.get("quand") or ""), reverse=True)
    l.sort(key=lambda e: min([ORDRE.get(str(p), 5) for p in (e.get("pourquoi") or [])] or [5]))
    return {"ok": True, "elements": l}


def route(h, meth, chemin):
    if chemin != "/w/vient-de-sortir":
        return False
    if not h.exiger_web():
        return True
    if meth != "GET":
        h.envoyer(405, {"erreur": "méthode"})
        return True
    if h.profil_impose() == "enfants":
        h.envoyer(200, {"ok": True, "elements": []})
        return True
    h.envoyer(200, vue_nouveautes())
    return True
