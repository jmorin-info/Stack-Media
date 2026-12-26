# -*- coding: utf-8 -*-
"""filtre_enfants : filtre COMMUN du profil Enfants, posé à la sortie de toute réponse JSON d'un GET /w/* (pwa-suite-20261224, lot Cohérence ; stdlib seule).
Avant, chaque module filtrait (ou oubliait : /w/demandes, /w/medias/index, /w/serie/saisons, /w/foyer/semaine, /w/intel/journal). Une seule règle :
  1. liste d'exclusion manuelle (portail.exclu) : jamais ;
  2. titre de la médiathèque : la marque « enfants » de sa fiche (fonctions/fiches/index.json) décide ;
  3. titre d'ailleurs : règles de la fiche (options.ok_enfants_complet), gardées en mémoire ; dans le doute, retiré.
garde(h, chemin)  : une demande SUR un titre refusé (?type=&tmdb=) s'arrête avant le module.
filtrer(h, corps) : les titres refusés sont retirés des listes, des tables et des champs. Rien n'est écrit."""
import re, sys, threading, time, urllib.parse

import accueil

MESSAGE = "Ce titre n'est pas dans le profil Enfants."
GENRES = {"movie": "movie", "film": "movie", "films": "movie", "tv": "tv", "serie": "tv", "series": "tv", "show": "tv", "episode": "tv", "saison": "tv", "season": "tv"}
CLE = re.compile(r"(movie|film|tv|serie)[-:|]([1-9]\d{0,8})(?![\d])")
VIDES = {"/w/foyer/semaine": {"ok": True, "semaine": "", "profils": {}}, "/w/foyer/suivis": {"ok": True, "profils": {}}, "/w/intel/journal": {"ok": True, "lignes": []},
         "/w/sante": {"ok": True, "pret": False, "lignes": []},
         "/w/mobile/diagnostic": {"ok": True, "derniers": [], "dernier_echec": None, "bilan_24h": {}},      # pwa-verif-20261226 : titres sans numéro, non filtrables
         "/w/mes-disques": {"ok": False, "refuse": True, "message": "Cet écran est réservé aux adultes."},      # lot « Mes disques » : la route refuse aussi elle-même
         "/w/retour": {"ok": False, "disponible": False}, "/w/a-choisir": {"ok": False, "films": [], "message": "Réservé aux profils adultes."},
         "/w/ensemble": {"ok": False, "message": "Réservé aux profils adultes."}}
# type absent : ces routes ne parlent que d'une série, ou que d'un film
SEUL = {"/w/serie/saisons": "tv", "/w/serie/episodes": "tv", "/w/mobile/saison": "tv", "/w/meme-saga": "movie"}
_MEMO, _V, _IDX = {}, threading.Lock(), {"src": None, "v": {}}


def actif(h):
    """Vrai si la réponse part vers un profil enfant (cookie, identifiant, en-tête X-Profil ou ?profil=)."""
    try:
        if h.profil_impose() == "enfants":
            return True
        f = sys.modules.get("foyer")
        p = f.qui() if f else None
        if p and f.enfant(p):
            return True
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).get("profil", [""])[0]
        return q == "enfants" or bool(f and q and f.connu(q) and f.enfant(q))
    except Exception:
        return True


def _marques():
    d = accueil.lire("fiches/index.json")
    with _V:
        if _IDX["src"] is not d:
            v = {}
            for x in accueil.index_titres():
                m = CLE.fullmatch(str(x.get("cle") or ""))
                if m:
                    v[(GENRES[m.group(1)], int(m.group(2)))] = x.get("enfants") is True
            _IDX.update(src=d, v=v)
        return _IDX["v"]


def refuse(genre, tmdb, *titres):
    P = sys.modules.get("portail")
    if not P or P.exclu(genre, tmdb, *[t for t in titres if isinstance(t, str)]):
        return True
    m = _marques().get((genre, tmdb))
    if m is not None:
        return not m
    k, c = (genre, tmdb), _MEMO.get((genre, tmdb))
    if c and time.time() - c[0] < 21600:
        return c[1]
    try:
        o = sys.modules.get("options")
        r = not (o.ok_enfants_complet(genre, tmdb) if o else P.ok_enfants(genre, tmdb))
    except Exception:
        return True
    if len(_MEMO) > 4000:
        _MEMO.clear()
    _MEMO[k] = (time.time(), r)
    return r


def _nombre(x):
    if isinstance(x, bool):
        return 0
    if isinstance(x, int):
        return x if 0 < x < 10 ** 9 else 0
    return int(x) if isinstance(x, str) and re.fullmatch(r"[1-9]\d{0,8}", x) else 0


def identite(x, defaut=None):
    """(genre, tmdb) du titre que décrit ce dictionnaire ; (genre, 0) si c'est un titre sans numéro ; None si ce n'est pas un titre."""
    for c in ("cle", "id", "key"):
        m = CLE.match(x[c]) if isinstance(x.get(c), str) else None
        if m:
            return GENRES[m.group(1)], int(m.group(2))
    g = next((GENRES[x[c].lower()] for c in ("type", "genre", "media_type", "sorte") if isinstance(x.get(c), str) and x[c].lower() in GENRES), None)
    for c in ("tmdb_serie", "serie_tmdb"):
        if _nombre(x.get(c)):
            return "tv", _nombre(x[c])
    t = _nombre(x.get("tmdb")) or _nombre(x.get("tmdbId"))
    if t:
        return g or defaut or ("tv" if x.get("saison") is not None or x.get("saisons") is not None else "movie"), t
    if g and isinstance(x.get("titre"), str) and x["titre"].strip() and ("tmdb" in x or "tmdbId" in x):
        return g, 0
    return None


def _mauvais(x, defaut=None):
    if isinstance(x, str):
        m = CLE.fullmatch(x)
        return bool(m) and refuse(GENRES[m.group(1)], int(m.group(2)))
    if not isinstance(x, dict):
        return False
    i = identite(x, defaut)
    return bool(i) and (not i[1] or refuse(i[0], i[1], x.get("titre"), x.get("titre_orig")))


def nettoyer(x, defaut=None, n=0):
    if n > 14:
        return None
    if isinstance(x, list):
        return [nettoyer(y, defaut, n + 1) for y in x if not _mauvais(y, defaut)]
    if isinstance(x, dict):
        r = {}
        for k, y in x.items():
            if isinstance(k, str) and CLE.match(k) and _mauvais(CLE.match(k).group(0)):
                continue
            r[k] = None if isinstance(y, dict) and _mauvais(y, defaut) else nettoyer(y, defaut, n + 1)
        return r
    return x


def _refus(genre, tmdb):
    return {"ok": False, "refuse": True, "type": genre, "tmdb": tmdb, "erreur": MESSAGE, "message": MESSAGE}


def garde(h, chemin):
    """Avant tout module : -> True si la demande portait sur un titre refusé (réponse envoyée)."""
    if not chemin.startswith("/w/"):
        return False
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).items()}
    t, g = _nombre(q.get("tmdb")), GENRES.get((q.get("type") or q.get("genre") or "").lower()) or SEUL.get(chemin)
    if not t or not actif(h) or not (refuse(g, t) if g else refuse("movie", t) and refuse("tv", t)):
        return False
    if h.exiger_web():
        h.envoyer(200, _refus(g or "movie", t))
    return True


def filtrer(h, corps):
    chemin = h.path.split("?")[0]
    if not chemin.startswith("/w/") or not isinstance(corps, (dict, list)) or not actif(h):
        return corps
    if chemin in VIDES:
        return VIDES[chemin]
    if isinstance(corps, dict) and corps.get("refuse") is True:
        return corps
    d = SEUL.get(chemin)
    if _mauvais(corps, d):
        i = identite(corps, d)
        return _refus(*i)
    return nettoyer(corps, d)
