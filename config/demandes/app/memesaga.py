# -*- coding: utf-8 -*-
"""memesaga : « Dans la même saga » sur la fiche d'un film, possédé ou non (pwa-suite-20261224, lot Recherche ; stdlib seule, LECTURE SEULE).
  GET /w/meme-saga?tmdb=   -> {ok, nom, films:[{type, tmdb, titre, annee, poster, etat, etat_txt, ici}]} ; films vide : pas de rayon.
Ordre des sources : fiche de la station (fonctions/sagas) ; collection connue du gestionnaire de films ; fiche de la base de films, gardée 7 jours.
Aucune demande ne part d'ici. grouper(items) garde côte à côte, dans l'ordre de sortie, les résultats de recherche d'une même saga."""
import os, re, sys, time, urllib.parse

import accueil

CTX = {}
CACHE = 7 * 86400
d_, l_, t_, n_ = accueil.d_, accueil.l_, accueil.t_, accueil.n_


def init(ctx):
    CTX.update(ctx)


def _nom(brut, titres):
    """« La Bataille de Gaulle » : début commun des titres français, sinon le nom donné sans « Collection »."""
    brut = re.sub(r"\s*(?:[-–:(]\s*)?(?:Collection|Saga|Anthology|Anthologie)\)?\s*$", "", t_(brut), flags=re.I).strip()
    ts = [t for t in titres if t]
    com = re.sub(r"\s*[:,\-–]*\s*$", "", os.path.commonprefix(ts)) if len(ts) > 1 else ""
    if com and any(len(t) > len(com) and t[len(com)].isalnum() for t in ts):      # coupé au milieu d'un mot
        com = com.rsplit(" ", 1)[0] if " " in com else ""
    com = re.sub(r"\s*(?:[:,\-–]|\b(?:et|la|le|les|l['’]|de|du|des|and|the|of))*\s*$", "", com, flags=re.I)
    return com if len(com) >= 6 else brut or com


def _int(x):
    return x if isinstance(x, int) and not isinstance(x, bool) and 0 < x < 10 ** 9 else 0


def _station(tmdb):
    L = [d_(x) for x in l_(accueil.lire("sagas/par-film.json").get(str(tmdb)))]
    for x in L:
        sid = t_(x.get("saga"))
        s = accueil.lire("sagas/%s.json" % sid) if re.fullmatch(r"[a-z0-9-]{3,60}", sid) else {}
        v = d_(s.get("volets"))
        F = [d_(v.get(str(i))) for i in l_(s.get("ordre_sortie"))]
        F = [{"tmdb": _int(f.get("tmdb")), "titre": t_(f.get("titre")), "annee": f.get("annee"), "sortie": t_(f.get("sortie")), "poster": t_(f.get("affiche")), "enfants": f.get("enfants") is True,
              "vu": d_(f.get("vu")), "la": f.get("possede") is True} for f in F if _int(f.get("tmdb")) and t_(f.get("titre"))]
        if len(F) > 1 and not s.get("univers"):
            S, m = {"nom": t_(s.get("nom")), "films": F}, re.fullmatch(r"saga-([1-9]\d{0,8})", sid)
            if m and not all(f["la"] for f in F):                # un film absent garde parfois son titre anglais et n'a pas de date
                b = {f["tmdb"]: f for f in l_(d_(_complement(int(m.group(1)), S["nom"])).get("films"))}
                for f in F:
                    if not f["la"] and f["tmdb"] in b:
                        f.update(titre=b[f["tmdb"]]["titre"], sortie=f["sortie"] or b[f["tmdb"]]["sortie"], poster=f["poster"] or b[f["tmdb"]]["poster"])
                S["nom"] = _nom(S["nom"], [f["titre"] for f in F])
            return S
    return None


def collections():
    """{tmdb: collection} des collections connues du gestionnaire de films (gardé 1 h)."""
    def f():
        P, r = CTX["portail"], {}
        for c in l_(CTX["arr"]("movie", "collection")):
            c = d_(c)
            F = []
            for m in l_(c.get("movies")):
                m = d_(m)
                if _int(m.get("tmdbId")) and t_(m.get("title")):
                    af = next((t_(d_(i).get("remoteUrl")) for i in l_(m.get("images")) if d_(i).get("coverType") == "poster"), "")
                    F.append({"tmdb": m["tmdbId"], "titre": t_(m["title"]), "annee": m.get("year"), "sortie": "", "poster": af.replace("/t/p/original/", "/t/p/w342/"),
                              "enfants": P.pour_enfants([g for g in l_(m.get("genres")) if isinstance(g, str)], t_(m.get("certification"))), "statut": t_(m.get("status")), "vu": {}})
            if len(F) > 1:
                k = {"nom": _nom(c.get("title"), [x["titre"] for x in F]), "films": F, "id": c.get("tmdbId")}
                for x in F:
                    r.setdefault(x["tmdb"], k)
        return r
    return CTX["portail"].memo("collections-films", 3600, f)


def _films_base(sid, nom=""):
    """Films d'une collection dans la base de films : titres français et dates."""
    r, F = d_(CTX["dispo"].ombi("/api/v2/Search/movie/collection/%d" % sid)), []
    for m in map(d_, l_(r.get("collection"))):
        i = int(m["id"]) if str(m.get("id") or "").isdigit() else 0
        so, p = t_(m.get("releaseDate"))[:10], t_(m.get("posterPath"))
        if i and t_(m.get("title")):
            F.append({"tmdb": i, "titre": t_(m["title"]), "annee": int(so[:4]) if so[:4].isdigit() and int(so[:4]) > 1800 else None, "sortie": so if so[:4] > "1800" else "",
                      "poster": "https://image.tmdb.org/t/p/w342" + p if p.startswith("/") else "", "enfants": None, "vu": {}})
    return {"nom": _nom(r.get("name") or nom, [x["titre"] for x in F]), "films": F if len(F) > 1 else []}


def _complement(sid, nom):
    """Titres français et dates d'une collection : un appel, gardé 7 jours ; {} si la base de films ne répond pas."""
    cle = "saga:collection:%d" % sid
    try:
        v = CTX["dispo"].lire("meta", cle, CACHE)
        if not isinstance(v, dict):
            v = _films_base(sid, nom)
            CTX["dispo"].ecrire("meta", cle, v)
        return v
    except Exception as e:
        print("memesaga : %s" % type(e).__name__, flush=True)
        return {}


def _gestionnaire(tmdb):
    """Collection connue du gestionnaire de films, complétée."""
    c = collections().get(tmdb)
    v = _complement(c["id"], c["nom"]) if c and _int(c.get("id")) else {}
    if not any(d_(x).get("tmdb") == tmdb for x in l_(v.get("films"))):
        return c
    enf = {x["tmdb"]: x["enfants"] for x in c["films"]}
    return {"nom": v["nom"], "films": [dict(x, enfants=enf.get(x["tmdb"])) for x in v["films"]]}


def _base(tmdb):
    dispo, cle = CTX["dispo"], "saga:movie:%d" % tmdb
    c = dispo.lire("meta", cle, CACHE)
    if isinstance(c, dict):
        return c if c.get("films") else None
    b = d_(d_(dispo.ombi("/api/v2/Search/movie/%d" % tmdb)).get("belongsToCollection"))
    v = _films_base(b["id"], b.get("name")) if _int(b.get("id")) else {"nom": "", "films": []}
    for i in {tmdb} | {x["tmdb"] for x in v["films"]}:           # tous les films de la saga profitent du même appel
        dispo.ecrire("meta", "saga:movie:%d" % i, v)
    return v if v["films"] else None


def _sortie(f):
    """Date de sortie connue (jour), sans appel : la fiche déjà gardée complète l'année."""
    s = t_(f.get("sortie"))[:10]
    if not s:
        try:
            s = t_(d_(CTX["dispo"].lire("meta", "movie:%d" % f["tmdb"], 0)).get("sortie"))[:10]
        except Exception:
            s = ""
    return s if re.fullmatch(r"(?:18|19|20)\d\d-\d\d-\d\d", s) else ""


def _annee(f):
    a = n_(f.get("annee")) or 0
    return int(a) if 1870 < a < 2200 else None


def saga(tmdb, pid, enfants):
    S = None
    for src in (_station, _gestionnaire, _base):
        try:
            S = src(tmdb)
        except Exception as e:                                   # une source en panne : la suivante, jamais d'erreur à l'écran
            print("memesaga : %s" % type(e).__name__, flush=True)
            S = None
        if S:
            break
    if not S:
        return {"ok": True, "nom": "", "films": []}
    P, auj, out = CTX["portail"], time.strftime("%Y-%m-%d"), []
    vus = {x.get("cle") for x in accueil.index_titres() if d_(x.get("vu")).get(pid) is True}
    V = sys.modules.get("vues")
    V = V.de(pid) if V else None
    a_vu = (lambda f, i: i in V["films"]) if V else (lambda f, i: f.get("vu", {}).get(pid) is True or "film-%d" % i in vus)
    for f in sorted(S["films"], key=lambda f: (_sortie(f) or "%s-99" % (_annee(f) or 9999))):
        i, so, an = f["tmdb"], _sortie(f), _annee(f)
        if enfants and (f.get("enfants") is False or P.exclu("movie", i, f["titre"]) or f.get("enfants") is None and not P.ok_enfants("movie", i, f["titre"])):
            continue
        try:
            loc = CTX["dispo"].local("movie", i)
        except Exception:
            loc = None
        if a_vu(f, i):
            e, t = "vu", "Vu"
        elif loc and loc.get("code") == "bib":
            e, t = "bib", "Chez toi"
        elif loc:
            e, t = "encours", "Demandé"
        elif so > auj:
            j = P.jour(so)
            e, t = "avenir", "Sort le " + ("1er" + P.court(j)[1:] if j.day == 1 else P.court(j))
        elif not so and (not an or an > int(auj[:4])):
            e, t = "avenir", "Sort en %d" % an if an else "Annoncé"
        else:
            e, t = "absent", "À demander"
        out.append({"type": "movie", "tmdb": i, "titre": f["titre"], "annee": an, "poster": f["poster"] if f["poster"].startswith("https://") else "", "etat": e, "etat_txt": t, "ici": i == tmdb})
    if len(out) < 2 or not any(x["ici"] for x in out):
        out = []
    return {"ok": True, "nom": S["nom"] if out else "", "films": out}


def grouper(items):
    """Résultats de recherche : les films d'une même saga se suivent, dans l'ordre de sortie, à la place du premier trouvé."""
    try:
        C, G = collections(), {}
        for x in items:
            c = C.get(x.get("tmdb")) if x.get("type") == "movie" else None
            if c:
                G.setdefault(id(c), []).append(x)
        G = {k: v for k, v in G.items() if len(v) > 1}
        if not G:
            return items
        out, faits = [], set()
        for x in items:
            k = id(C.get(x.get("tmdb"))) if x.get("type") == "movie" and x.get("tmdb") in C else None
            if k not in G:
                out.append(x)
            elif k not in faits:
                faits.add(k)
                out += sorted(G[k], key=lambda y: (_sortie(y) or "%s-99" % (_annee(y) or 9999)))
        return out
    except Exception:
        return items


def route(h, meth, chemin):
    if chemin != "/w/meme-saga" or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(h.path).query))
    if not re.fullmatch(r"[1-9]\d{0,8}", q.get("tmdb", "")):
        h.envoyer(400, {"ok": False, "message": "Cette demande n'a pas été comprise."})
        return True
    f_ = sys.modules.get("foyer")
    pid = t_(f_.qui() if f_ else "") or "parent"
    enf = h.profil_impose() == "enfants" or bool(f_ and f_.enfant(pid)) or q.get("profil") == "enfants"
    try:
        r = saga(int(q["tmdb"]), pid, enf)
    except Exception as e:
        print("memesaga : %s" % type(e).__name__, flush=True)
        r = {"ok": True, "nom": "", "films": []}
    h.envoyer(200, r)
    return True
