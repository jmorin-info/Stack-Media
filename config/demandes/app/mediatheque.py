# -*- coding: utf-8 -*-
"""mediatheque : vue « Médiathèque » de la page (pwa-suite-20261224, lot 1 du 25/12/2026, barre du bas à cinq entrées).
LECTURE SEULE. Ce que tu as chez toi : films, séries, animés, avec les filtres de data/qualite/mediatheque-filtres.json.
Sources (toutes locales, lues de façon tolérante : un fichier absent, illisible ou un champ d'un autre type donne une liste plus courte,
jamais une erreur) :
  - /data/fonctions/fiches/index.json, titres[] (lot Accueil du 26/12) : sorte, année, durée, genres, image, Dolby Vision, langues, vu, entamé,
    arrivée RÉELLE (nulle pour l'import d'installation), affiche locale ; à défaut (ancien index) : fiches/<cle>.json une par une ;
  - la liste des films et des séries déjà gardée 60 s par le serveur (titres_demandes) pour l'affiche, la langue d'origine,
    le type « anime » des séries et la date d'arrivée ; en cas d'échec : titres sans affiche (monogramme) ;
  - /data/qualite/mediatheque-filtres.json (films : VF, sans perte, IMAX, version longue).
Route : GET /w/mediatheque (identifiants web) -> {ok, maj, titres[{t, id, ti, a, p, an, f[], aj, d, g[], v, en}], n{films, series, animes}}
  f = aussi 4k, dv, fr (piste française), court (moins de 2 h), enf ; d = durée (min) ; g = genres ; v = vu par le profil ; en = épisodes vus
  t = movie|tv, id = tmdb, ti = titre, a = année, p = affiche, an = animé, f = filtres (vf, sans_perte, imax, longue), aj = arrivée (epoch).
Profil Enfants : filtrage CÔTÉ SERVEUR (profil imposé, ou profil enfant du foyer) : seuls les titres marqués enfants passent.
"""
import calendar, json, os, sys, threading, time

E = os.environ
DATA = os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db"))
FONCTIONS = os.path.join(DATA, "fonctions")
FILTRES = os.path.join(DATA, "qualite", "mediatheque-filtres.json")
TTL = 600
CTX = {}
_C = {"cle": None, "t": 0, "v": None}
_V = threading.Lock()


def init(ctx):
    CTX.update(ctx)


def _json(chemin, defaut):
    try:
        with open(chemin, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, type(defaut)) else defaut
    except Exception:
        return defaut


def _mtime(chemin):
    try:
        return os.path.getmtime(chemin)
    except OSError:
        return 0


def _entier(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def _texte(x):
    return x.strip() if isinstance(x, str) else ""


def _epoch(x):
    """« 2026-12-24T10:00:00Z » ou « 2026-12-24 » -> epoch ; autre chose -> 0."""
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return int(x)
    s = _texte(x)
    for fmt, n in (("%Y-%m-%dT%H:%M:%S", 19), ("%Y-%m-%d", 10)):
        try:
            return calendar.timegm(time.strptime(s[:n], fmt))
        except ValueError:
            pass
    return 0


def _affiche(t):
    try:      # lot Accueil (26/12) : affiche locale d'abord (185 px : la grille de la Médiathèque affiche des vignettes)
        import images_loc
        loc = images_loc.affiche("tv" if t.get("tvdbId") and "hasFile" not in t else "movie", t.get("tmdbId"), grande=False)
        if loc:
            return loc
    except Exception:
        pass
    for i in t.get("images") or []:
        if isinstance(i, dict) and i.get("coverType") == "poster" and isinstance(i.get("remoteUrl"), str):
            u = i["remoteUrl"]
            return u.replace("/original/", "/w342/") if "image.tmdb.org" in u else u
    return ""


def _arr(genre):
    """{tmdb: {p, ja, anime, aj}} d'après la liste gardée par le serveur ; {} en cas d'échec."""
    f = CTX.get("titres")
    try:
        liste = f(genre) if f else []
    except Exception:
        liste = []
    out = {}
    for t in liste if isinstance(liste, list) else []:
        if not isinstance(t, dict):
            continue
        tm = _entier(t.get("tmdbId"))
        if not tm:
            continue
        lang = t.get("originalLanguage")
        lang = _texte(lang.get("name")) if isinstance(lang, dict) else ""
        mf = t.get("movieFile") if isinstance(t.get("movieFile"), dict) else {}
        out[tm] = {"p": _affiche(t), "ja": lang == "Japanese", "anime": t.get("seriesType") == "anime",
                   "aj": _epoch(mf.get("dateAdded") or t.get("added"))}
    return out


def _filtres(d):
    f = []
    if d.get("francais") is True:
        f.append("vf")
    if d.get("sans_perte") is True or d.get("francais_sans_perte") is True:
        f.append("sans_perte")
    if d.get("imax") is True:
        f.append("imax")
    if d.get("longue") is True:
        f.append("longue")
    return f


def _nombre(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) < 1e12 else 0


def _depuis_index(L):
    """Index complet (titres[]) : aucune fiche à ouvrir, aucune requête."""
    import images_loc
    filt = _json(FILTRES, {})
    filt = filt.get("films") if isinstance(filt.get("films"), dict) else {}
    arr, out = None, []
    for x in L:
        if not isinstance(x, dict):
            continue
        c, ti = _texte(x.get("cle")), _texte(x.get("titre"))
        genre = "movie" if c.startswith("film-") else "tv" if c.startswith("serie-") else None
        tm = _entier(c.split("-", 1)[1]) if genre else None
        if not tm or not ti:
            continue
        p = images_loc.url(x.get("affiche"))
        if not p:                                      # 3 titres sur 1 170 : l'adresse connue de la station, sinon monogramme
            arr = arr if arr is not None else {"movie": _arr("movie"), "tv": _arr("tv")}
            p = (arr[genre].get(tm) or {}).get("p") or ""
        fd = filt.get(str(tm)) if genre == "movie" and isinstance(filt.get(str(tm)), dict) else {}
        du, im = _nombre(x.get("duree_min")), _nombre(x.get("image"))
        lg = [y for y in x.get("langues") or [] if isinstance(y, str)] if isinstance(x.get("langues"), list) else []
        f = _filtres(dict(fd, francais=False))
        f += ["fr"] if "fre" in lg or fd.get("francais") is True else []
        f += ["4k"] if im >= 4 else []
        f += ["dv"] if x.get("dv") is True else []
        f += ["court"] if genre == "movie" and 0 < du < 120 else []
        f += ["enf"] if x.get("enfants") is True else []
        out.append({"c": c, "t": genre, "id": tm, "ti": ti, "a": int(_nombre(x.get("annee"))) or None, "p": p, "an": x.get("sorte") == "anime",
                    "f": f, "d": int(du), "aj": int(_nombre(x.get("ajoute"))), "e": x.get("enfants") is True,
                    "g": [g for g in x.get("genres") or [] if isinstance(g, str)][:6] if isinstance(x.get("genres"), list) else [],
                    "vu": {k for k, v in x["vu"].items() if v is True} if isinstance(x.get("vu"), dict) else set(),
                    "en": {k: int(_nombre(v)) for k, v in x["entame"].items()} if isinstance(x.get("entame"), dict) else {}})
    return out


def construire():
    idx = _json(os.path.join(FONCTIONS, "fiches", "index.json"), {})
    if isinstance(idx.get("titres"), list) and idx["titres"]:
        try:
            v = _depuis_index(idx["titres"])
            if v:
                return v
        except Exception as e:
            print("médiathèque : index illisible (%s), lecture des fiches" % type(e).__name__, flush=True)
    cles = [c for c in (idx.get("cles") or []) if isinstance(c, str)] if isinstance(idx.get("cles"), list) else []
    filt = _json(FILTRES, {})
    filt = filt.get("films") if isinstance(filt.get("films"), dict) else {}
    arr = {"movie": _arr("movie"), "tv": _arr("tv")}
    titres = []
    for c in cles:
        genre = "movie" if c.startswith("film-") else "tv" if c.startswith("serie-") else None
        tm = _entier(c.split("-", 1)[1]) if genre else None
        if not tm:
            continue
        fi = _json(os.path.join(FONCTIONS, "fiches", os.path.basename(c) + ".json"), {})
        ti = _texte(fi.get("titre"))
        if not ti:
            continue
        a = arr[genre].get(tm, {})
        genres = [g for g in fi.get("genres") or [] if isinstance(g, str)] if isinstance(fi.get("genres"), list) else []
        anime = bool(a.get("anime")) or (bool(a.get("ja")) and "Animation" in genres)
        fd = filt.get(str(tm)) if genre == "movie" and isinstance(filt.get(str(tm)), dict) else {}
        titres.append({"c": c, "t": genre, "id": tm, "ti": ti, "a": _entier(fi.get("annee")), "p": a.get("p") or "", "an": anime,
                       "f": _filtres(fd), "d": _entier(fi.get("duree_min")), "aj": a.get("aj") or _epoch(fd.get("ajoute_le")),
                       "e": fi.get("enfants") is True})
    return titres


def liste(enfants=False, pid="parent"):
    cle = (_mtime(os.path.join(FONCTIONS, "fiches", "index.json")), _mtime(FILTRES))
    with _V:
        if _C["v"] is None or _C["cle"] != cle or time.time() - _C["t"] > TTL:
            _C["v"], _C["cle"], _C["t"] = construire(), cle, time.time()
        v = _C["v"]
    L = sys.modules.get("series_tele")
    v = v + L.pour_mediatheque() if L else v   # lot Télé (26/12) : séries de la télé sans TMDb (relevé local, lisible box éteinte)
    if enfants:
        v = [x for x in v if x["e"]]
    films = [x for x in v if x["t"] == "movie" and not x["an"]]
    V_ = sys.modules.get("vues")
    vu = V_.de(pid) if V_ else None                    # lot Cohérence : même donnée « vu » que la fiche et le Bilan, gestes récents compris
    a_vu = (lambda x: pid in x["vu"]) if vu is None else (lambda x: x["id"] in vu["films"] if x["t"] == "movie" else (vu["series"].get(x["id"]) or {}).get("finie") is True or bool(L) and L.est(x["id"]) and pid in x["vu"])
    series = [x for x in v if x["t"] == "tv" and not x["an"]]
    sortie = [dict({k: x[k] for k in ("t", "id", "ti", "a", "p", "an", "f", "aj")}, **({"d": x["d"], "g": x["g"], "v": a_vu(x), "en": x["en"].get(pid, 0)}
              if "vu" in x else {})) for x in v]       # ce que la page lit (clé, enfants, autres profils : non)
    return {"ok": True, "maj": int(_C["t"]), "titres": sortie,
            "n": {"films": len(films), "series": len(series), "animes": len(v) - len(films) - len(series)}}


def _enfants(h):
    try:
        if h.profil_impose() == "enfants":
            return True
    except Exception:
        pass
    f_ = sys.modules.get("foyer")
    try:
        q = f_.qui() if f_ else None
        return bool(q) and f_.filtre(q) == "enfants"
    except Exception:
        return False


def route(h, meth, chemin):
    if chemin != "/w/mediatheque" or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    try:
        enf, f_ = _enfants(h), sys.modules.get("foyer")
        h.envoyer(200, liste(enf, "enfants" if enf else ((f_.qui() if f_ else None) or "parent")))
    except Exception as e:
        h.envoyer(200, {"ok": False, "titres": [], "n": {}, "message": "Médiathèque illisible pour l'instant (%s)." % type(e).__name__})
    return True
