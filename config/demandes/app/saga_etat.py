# -*- coding: utf-8 -*-
"""saga_etat : une saga COMPLÈTE, dans l'ordre, avec l'état de chaque titre en mots (26/12/2026, demande de jmorin ; stdlib seule, LECTURE SEULE).
Servi dans Collections (collec.py, détail d'une saga) et sur la fiche d'un film (memesaga.py, « Dans la même saga »). Affichage seulement :
aucune demande, aucune écriture, aucun appel nouveau vers l'extérieur.

Sources, déjà sur la station :
  - fonctions/sagas/<id>.json (media-fonctions, chaque heure) : tous les volets, ordre de sortie, ordre de l'histoire quand il existe
    (grands univers seulement), possédé ou non, à venir ou non ;
  - ce qui est chez toi : ce fichier, plus la liste des films du gestionnaire déjà gardée 20 s (dispo.titres_arr) ;
  - « En route vers chez toi » : file d'arrivée déjà gardée 5 s (dispo.file_arr), étapes de progression.py (« route » et « import ») ;
  - « Vu » : vues.de(pid), la même donnée que tous les écrans (repli : le fichier de la saga).
Univers étendus (lot F, 30/12/2026) : quand la station a reçu des séries d'un paquet (champs series et ordre_mixte), films et séries sont
mêlés dans l'ordre de sortie ou de l'histoire ; une série porte sa partie (« Saisons 1 à 3 ») et la même règle Enfants que les films.
Mots (cinq, toujours les mêmes) : « Vu », « Chez toi », « En route vers chez toi », « Pas encore sorti », « Pas chez toi ».
En tête : « 3 sur 7 chez toi · 2 vus » et « Prochain à voir » (premier titre chez toi et pas vu, dans l'ordre affiché).
Profil Enfants : seuls les volets marqués « enfants » par la station et hors liste d'exclusion ; le filtre commun repasse à la sortie.
Titres (finitions du 26/12, « The Marvels », « Thor: Love and Thunder » restés en anglais) : le titre français déjà gardé par la page
(cache des fiches de la base de films, en français : « movie:<tmdb> », et des sagas : « saga:movie:<tmdb> ») passe devant celui du fichier
de saga ; lecture seule du cache, UNE requête par saga, gardée 10 min ; aucun appel vers l'extérieur. Rien en cache : le titre du fichier reste
(le relevé de nuit le complète, avec un plafond)."""
import json, re, sqlite3, sys, threading, time

import accueil

d_, l_, t_, n_ = accueil.d_, accueil.l_, accueil.t_, accueil.n_
MOTS = {"vu": "Vu", "chez": "Chez toi", "route": "En route vers chez toi", "avenir": "Pas encore sorti", "absent": "Pas chez toi"}
ID = re.compile(r"(?:saga|univers)-[a-z0-9-]{1,60}")
CLE = re.compile(r"(?:movie|tv):\d{1,9}(?::s\d{1,4}(?:-\d{1,4})?)?(?::e\d{1,5}-\d{1,5})?")      # lot F : clé d'un titre d'univers étendu


def _int(x):
    return x if isinstance(x, int) and not isinstance(x, bool) and 0 < x < 10 ** 9 else 0


def fichier(sid):
    """Saga de la station, ou {} (identifiant refusé, fichier absent ou abîmé)."""
    s = accueil.lire("sagas/%s.json" % sid) if isinstance(sid, str) and ID.fullmatch(sid) else {}
    return s if isinstance(s.get("volets"), dict) and isinstance(s.get("ordre_sortie"), list) else {}


_FR, _FRV, FR_TTL = {}, threading.Lock(), 600


def _titre_lisible(t):
    t = t_(t).strip()
    return t if t and len(t) <= 200 and re.search(r"[A-Za-zÀ-ÿ]", t) else ""


def titres_fr(ids):
    """{tmdb: titre français} pour ces films, d'après le cache de la page (lecture seule, une requête) ; {} si le cache n'est pas lisible."""
    ids = sorted({i for i in (_int(int(x)) if isinstance(x, str) and x.isdigit() and len(x) < 10 else _int(x) for x in ids) if i})
    if not ids:
        return {}
    k = tuple(ids)
    with _FRV:
        c = _FR.get(k)
        if c and time.time() - c[0] < FR_TTL:
            return c[1]
    D, out = sys.modules.get("dispo"), {}
    chemin = getattr(D, "DB", "") if D else ""
    if chemin:
        try:
            cx = sqlite3.connect("file:%s?mode=ro" % chemin, uri=True, timeout=5)
            try:
                cles = ["movie:%d" % i for i in ids] + ["saga:movie:%d" % i for i in ids]
                L = []
                for n in range(0, len(cles), 400):
                    q = cles[n:n + 400]
                    L += cx.execute("SELECT cle, json FROM meta WHERE cle IN (%s)" % ",".join("?" * len(q)), q).fetchall()
            finally:
                cx.close()
            voulus, sagas = set(ids), {}
            for cle, js in L:
                try:
                    v = json.loads(js)
                except (TypeError, ValueError):
                    continue
                if cle.startswith("saga:"):
                    for f in l_(d_(v).get("films")):
                        i, t = _int(d_(f).get("tmdb")), _titre_lisible(d_(f).get("titre"))
                        if i in voulus and t:
                            sagas.setdefault(i, t)
                else:
                    i, t = _int(d_(v).get("tmdb")) or _int(int(cle.split(":")[1])), _titre_lisible(d_(v).get("titre"))
                    if i in voulus and t:
                        out[i] = t                                   # la fiche du film d'abord
            for i, t in sagas.items():
                out.setdefault(i, t)
        except (sqlite3.Error, OSError, ValueError):
            out = {}
    with _FRV:
        if len(_FR) > 300:
            _FR.clear()
        _FR[k] = (time.time(), out)
    return out


def de_film(tmdb):
    """Identifiant de la saga d'un film d'après sagas/par-film.json : la saga du film d'abord, un grand univers seulement s'il n'y a qu'elle."""
    L = [t_(d_(x).get("saga")) for x in l_(accueil.lire("sagas/par-film.json").get(str(tmdb)))]
    L = [s for s in L if ID.fullmatch(s)]
    return next((s for s in L if s.startswith("saga-")), L[0] if L else "")


# ---------------------------------------------------------------- ce qui se passe maintenant (lectures déjà gardées)
def _radarr():
    """{tmdb: (id du gestionnaire, a un fichier)} ; {} si la liste n'est pas lisible."""
    D = sys.modules.get("dispo")
    try:
        return {x["tmdbId"]: (x.get("id"), bool(x.get("hasFile"))) for x in D.titres_arr("movie") if isinstance(x, dict) and _int(x.get("tmdbId"))}
    except Exception:
        return {}


def _en_route(R):
    """tmdb des films qui arrivent (étape « route » ou « import » de progression.py) ; vide si la file ou la progression manque."""
    D, P = sys.modules.get("dispo"), sys.modules.get("progression")
    if not R or not D or not P:
        return set()
    try:
        F = D.file_arr("movie")
        par = {v[0]: t for t, v in R.items() if v[0] is not None}
        return {par[q["movieId"]] for q in (F if isinstance(F, list) else []) if isinstance(q, dict) and q.get("movieId") in par and P.etape(q) in ("route", "import")}
    except Exception:
        return set()


def _vus(pid, S):
    V = sys.modules.get("vues")
    try:
        v = V.de(pid) if V else None
    except Exception:
        v = None
    if v:
        return set(v["films"])
    return {_int(f.get("tmdb")) for f in map(d_, d_(S.get("volets")).values()) if d_(f.get("vu")).get(pid) is True}


def maintenant(pid, S):
    """(vus, chez le gestionnaire, en route) pour un profil."""
    R = _radarr()
    return _vus(pid, S), {t for t, v in R.items() if v[1]}, _en_route(R)


def _exclu():
    P = sys.modules.get("portail")
    return (lambda i, t: P.exclu("movie", i, t)) if P and hasattr(P, "exclu") else None


def resumes(sids, pid, enfants=False):
    """{id: « 3 sur 7 chez toi · 2 vus »} pour la vue d'ensemble de Collections : les lectures (vus, gestionnaire, file) une seule fois."""
    out = {}
    try:
        R = _radarr()
        chez, route, V = {t for t, v in R.items() if v[1]}, _en_route(R), sys.modules.get("vues")
        try:
            v = V.de(pid) if V else None
        except Exception:
            v = None
        ex = _exclu()
        for sid in sids:
            S = fichier(sid)
            if S:
                r = composer(S, pid, enfants, set(v["films"]) if v else _vus(pid, S), chez, route, exclu=ex)
                if len(r["films"]) >= 2:
                    out[sid] = r["resume"]
    except Exception as e:
        print("saga_etat : %s" % type(e).__name__, flush=True)
    return out


# ---------------------------------------------------------------- composition [pur]
def _nb(n, un, plusieurs):
    return "%d %s" % (n, un if n == 1 else plusieurs)


def composer(S, pid, enfants=False, vus=(), chez=(), route=(), auj=None, exclu=None, ici=0, fr=None, fel=None):
    """Saga de la station -> {nom, univers, total, chez, vus, a_venir, resume, a_histoire, films[...], histoire[tmdb]|None, prochain{sortie, histoire}}.
    films : ordre de sortie, chacun {type, tmdb, titre, annee, poster, mot_cle, mot, rang, ici, fel (lot E : « Vrai FEL : disque du … », adultes,
    film au catalogue seulement)}. Rien d'inventé : un volet sans numéro ou sans titre est sauté."""
    auj = auj or time.strftime("%Y-%m-%d")
    V = d_(S.get("volets"))
    vus, chez, route = set(vus), set(chez), set(route)
    films = {}
    for i in l_(S.get("ordre_sortie")):
        f = d_(V.get(str(i)))
        i, titre = _int(i) or _int(f.get("tmdb")), t_(f.get("titre"))
        titre = (fr or {}).get(i) or titre                    # finitions 26/12 : titre français du cache d'abord
        if not i or not titre or i in films:
            continue
        if enfants and (f.get("enfants") is not True or (exclu and (exclu(i, titre) or exclu(i, t_(f.get("titre")))))):
            continue
        a = n_(f.get("annee"))
        a = int(a) if a and 1870 < a < 2200 else None
        so = t_(f.get("date")) or t_(f.get("sortie"))
        la = f.get("possede") is True or i in chez
        vu = i in vus
        av = f.get("a_venir") is True or ("a_venir" not in f and (so[:10] > auj if re.fullmatch(r"\d{4}-\d\d-\d\d.*", so) else bool(a and a > int(auj[:4]))))
        e = mot(vu, la, i in route, av)
        films[i] = {"type": "movie", "tmdb": i, "titre": titre, "annee": a, "poster": accueil.affiche_de(f), "mot_cle": e, "mot": MOTS[e], "ici": i == ici, "_la": la, "_vu": vu}
        fd = None if enfants else (fel or {}).get(str(i))
        if isinstance(fd, str):                  # lot E (30/12) : « Vrai FEL », information seulement ; jamais pour Enfants
            films[i]["fel"] = _fel_ligne(fd)
    M, SE = d_(S.get("ordre_mixte")), d_(S.get("series"))
    if SE and l_(M.get("sortie")):               # lot F (30/12) : univers étendu, films et séries mêlés (paquets de la station)
        par = {"movie:%d" % i: f for i, f in films.items()}
        for c, x in SE.items():
            x = d_(x)
            i, titre = _int(x.get("tmdb")), t_(x.get("titre"))
            if not CLE.fullmatch(str(c)) or not str(c).startswith("tv:") or not i or not titre or c in par:
                continue
            if enfants and (x.get("enfants") is not True or (exclu and exclu(i, titre))):
                continue
            a = n_(x.get("annee"))
            la, vu = x.get("possede") is True, d_(x.get("vu")).get(pid) is True
            e = mot(vu, la, False, bool(a and a > int(auj[:4])))
            par[c] = {"type": "tv", "cle": c, "tmdb": i, "titre": titre, "annee": int(a) if a and 1870 < a < 2200 else None, "partie": t_(x.get("partie")),
                      "poster": accueil.affiche_de(x), "mot_cle": e, "mot": MOTS[e], "ici": False, "_la": la, "_vu": vu}
        ordre = [c for c in dict.fromkeys(t_(k) for k in l_(M.get("sortie"))) if c in par]
        ordre += [c for c in par if c not in ordre]
        for c in ordre:
            par[c].setdefault("cle", c)
        hist = [t_(k) for k in l_(M.get("histoire"))] if M.get("histoire") else l_(S.get("ordre_histoire"))
        return entete([par[c] for c in ordre], hist, t_(S.get("nom")), S.get("univers") is True)
    return entete([films[i] for i in films], l_(S.get("ordre_histoire")), t_(S.get("nom")), S.get("univers") is True)


def _fel_ligne(day):
    S_ = sys.modules.get("sorties")
    return S_.fel_ligne(day) if S_ and hasattr(S_, "fel_ligne") else "Existe en vrai FEL"


def _fel_table(enfants):
    S_ = sys.modules.get("sorties")
    try:
        return None if enfants or not S_ or not hasattr(S_, "fel_table") else S_.fel_table()
    except Exception:
        return None


def mot(vu, la, route, avenir):
    """Clé de l'état d'un titre : vu, puis chez toi, puis en route, puis pas encore sorti, sinon pas chez toi."""
    return "vu" if vu else "chez" if la else "route" if route else "avenir" if avenir else "absent"


def _cle(f):
    return f.get("cle") or "movie:%d" % f["tmdb"]


def _cle_h(x):
    """Entrée d'un ordre de l'histoire : numéro de film (forme d'avant) ou clé « movie:N » / « tv:N… » (lot F)."""
    i = _int(x) if not isinstance(x, str) else (_int(int(x)) if x.isdigit() and len(x) < 10 else 0)
    return "movie:%d" % i if i else (x if isinstance(x, str) and CLE.fullmatch(x) else "")


def entete(L, ordre_histoire=None, nom="", univers=False):
    """Titres dans l'ordre de sortie (chacun avec _la et _vu) -> réponse complète : rang, résumé « 3 sur 7 chez toi · 2 vus », prochain à voir
    dans chaque ordre, ordre de l'histoire (numéros) seulement s'il existe et diffère. Les clés _la et _vu sont retirées.
    Lot F : un titre peut être une série (type tv, clé « tv:N… ») ; l'ordre de l'histoire est alors donné en clés, sinon en numéros comme avant."""
    films = {_cle(f): f for f in L}
    sortie = list(films)
    mixte = any(f.get("type") == "tv" for f in L)
    hist = list(dict.fromkeys(k for k in (_cle_h(x) for x in l_(ordre_histoire)) if k in films))
    hist = hist + [k for k in sortie if k not in hist] if len(hist) >= 2 else None
    if hist == sortie:
        hist = None

    def prochain(ordre):
        p = next((films[k] for k in ordre if films[k]["_la"] and not films[k]["_vu"]), None)
        return {"type": p.get("type") or "movie", "tmdb": p["tmdb"], "titre": p["titre"]} if p else None
    n_la = sum(1 for f in L if f["_la"])
    n_vu = sum(1 for f in L if f["_vu"])
    n_av = sum(1 for f in L if f.get("mot_cle") == "avenir")
    total = len(L) - n_av
    res = "%d sur %d chez toi · %s" % (n_la, total, "aucun vu" if not n_vu else _nb(n_vu, "vu", "vus"))
    if n_av:
        res += " · %d à venir" % n_av
    r = {"nom": nom, "univers": univers, "total": total, "chez": n_la, "vus": n_vu, "a_venir": n_av, "resume": res, "a_histoire": bool(hist),
         "histoire": (hist if mixte else [int(k[6:]) for k in hist]) if hist else None, "mixte": mixte,
         "prochain": {"sortie": prochain(sortie), "histoire": prochain(hist) if hist else None}}
    for k, f in enumerate(L):
        f["rang"] = k + 1
        f.pop("_la", None)
        f.pop("_vu", None)
    r["films"] = L
    return r


def vue(sid, pid, enfants=False, ici=0):
    """Saga complète d'après la station, ou None (pas de saga, moins de deux volets, fichier abîmé). Ne lève jamais."""
    try:
        S = fichier(sid)
        if not S:
            return None
        vus, chez, route = maintenant(pid, S)
        fr = titres_fr(list(d_(S.get("volets")).keys()) + l_(S.get("ordre_sortie")))
        r = composer(S, pid, enfants, vus, chez, route, exclu=_exclu(), ici=ici, fr=fr, fel=_fel_table(enfants))
        if len(r["films"]) < 2 or (ici and not any(f["ici"] for f in r["films"])):
            return None
        r["id"] = sid
        return r
    except Exception as e:
        print("saga_etat : %s" % type(e).__name__, flush=True)
        return None
