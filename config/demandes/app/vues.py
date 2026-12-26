# -*- coding: utf-8 -*-
"""vues : ce qu'un profil a vu, la même donnée pour tous les écrans (pwa-suite-20261224, lot Cohérence ; contrat plan/coherence-20261225/CONTRAT-VUS.md).

Lit /data/fonctions/vus/<profil>.json (calculé par la station) et superpose les gestes plus récents que le calcul : marques de la page (vus.db pour
le titulaire, data/profils/vus-<id>.json pour les autres), « Déjà vu » en lot, séances du journal (finies ou non). N'écrit rien.
« Reprendre » (pwa-verif-20261226) : une seule règle, regle_reprise.py, la même que la station ; accueil, une, fiche, télécommande, « La suite est
prête » et assistant lisent cartes(pid) ou prochain(V, tmdb).
de(pid) -> None (fichier absent ou d'un autre type : chaque écran garde alors son ancien calcul) ou
  {maj, totaux, films {tmdb: ligne}, series {tmdb: ligne + "vus_ep" {(s, e): ligne}},
   entames {("movie", tmdb) | ("tv", tmdb, s, e): position} ou None (calcul de la station plus ancien que la règle), touches {tmdb des séries changées depuis}}."""
import os, sqlite3, sys, time

import accueil
import regle_reprise

d_, l_, t_, n_ = accueil.d_, accueil.l_, accueil.t_, accueil.n_


def _i(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def _actions(depuis):
    """Gestes du titulaire plus récents que le calcul (lecture seule de la file d'actions)."""
    V = sys.modules.get("vus")
    if not V or not os.path.isfile(V.DB):
        return []
    try:
        c = sqlite3.connect("file:%s?mode=ro" % V.DB, uri=True, timeout=5)
        try:
            L = c.execute("SELECT id, quand, genre, tmdb, portee, saison, episode, action, etat, ref FROM actions WHERE quand > ? AND etat IN ('attente', 'faite') ORDER BY id", (depuis,)).fetchall()
        finally:
            c.close()
    except sqlite3.Error:
        return []
    annulees = {x[9] for x in L if x[7] == "restaurer"}
    return [{"quand": x[1], "genre": x[2], "tmdb": x[3], "portee": x[4], "s": x[5], "e": x[6], "vu": x[7] == "vu", "action": x[7]} for x in L if x[7] in ("vu", "nonvu", "debut") and x[0] not in annulees]


def presents(tmdb):
    """[(s, e)] chez toi, hors épisodes spéciaux, d'après le relevé par saison."""
    S = sys.modules.get("serie")
    try:
        s = S._serie_du_releve(tmdb)[0] if S else None
        return [(x["n"], e) for x in S.vue_releve(s)["saisons"] for e in x["episodes_presents"]] if s else []
    except Exception:
        return []


def _connus(tmdb):
    """{(s, e): "la" | "a_venir" | "absent"} des épisodes connus de la série, d'après le relevé par saison ; {} s'il manque."""
    S, out = sys.modules.get("serie"), {}
    try:
        for sa in l_(d_(S._serie_du_releve(tmdb)[0]).get("saisons")) if S else []:
            for e in l_(d_(sa).get("episodes")):
                if _i(sa.get("saison")) is not None and _i(d_(e).get("e")) is not None:
                    out[(sa["saison"], e["e"])] = "la" if e.get("etat") in ("au_niveau", "dessous") else "a_venir" if e.get("etat") == "a_venir" else "absent"
    except Exception:
        return {}
    return out


def _pret(tmdb, s, e):
    """L'épisode a-t-il de quoi être lu en français (piste ou sous-titres) ? Même critère que la station (reprises.py)."""
    S = sys.modules.get("serie")
    try:
        x = next(e_ for sa in S._serie_du_releve(tmdb)[0]["saisons"] if sa.get("saison") == s for e_ in sa["episodes"] if e_.get("e") == e)
        return bool(x.get("st_fr") or "fre" in l_(x.get("langues")))
    except Exception:
        return False


def _choix(V, tmdb):
    """Épisode à regarder, rejoué avec la règle commune (regle_reprise.choisir) sur les gestes et séances arrivés depuis le calcul."""
    ve = d_(V["series"].get(tmdb)).get("vus_ep") or {}
    vus = {k: n_(x.get("quand")) for k, x in ve.items()}
    lect = max((n_(x.get("quand")) or 0 for k, x in ve.items() if k[0] > 0 and x.get("origine") in ("journal", "tele")), default=0) or None
    ents = {k[2:]: en for k, en in (V["entames"] or {}).items() if k[:2] == ("tv", tmdb)}
    p = regle_reprise.choisir(vus, ents, _connus(tmdb), lect)
    return dict(p, date=None, libelle=regle_reprise.libelle(p, duree(p.get("reste_min")))) if p else None


def duree(m):
    m = int(n_(m) or 0)
    return "" if not m else "%d min" % m if m < 60 else "%d h %02d" % (m // 60, m % 60)


def prochain(V, tmdb):
    """Épisode à regarder d'une série : celui de la station, rejoué ici si un geste ou une séance est arrivé depuis, ou si la série est seulement commencée."""
    s = V["series"].get(tmdb)
    if s and tmdb not in V["touches"]:
        return d_(s.get("prochain")) or None
    return _choix(V, tmdb) if s or any(k[:2] == ("tv", tmdb) for k in V["entames"] or ()) else None


def film_entame(V, tmdb):
    """Position gardée d'un film si elle compte (règle commune), sinon None."""
    en, f = (V["entames"] or {}).get(("movie", tmdb)), V["films"].get(tmdb)
    return en if regle_reprise.entame_compte(en, f is not None, n_(d_(f).get("quand"))) else None


def de(pid):
    b = d_(accueil.lire("vus/%s.json" % pid)) if t_(pid).replace("-", "").isalnum() else {}
    maj = n_(b.get("maj"))
    if not maj or not isinstance(b.get("series"), list) or not isinstance(b.get("films"), list):
        return None
    films = {f["tmdb"]: dict(f) for f in map(d_, b["films"]) if _i(f.get("tmdb"))}
    series = {}
    for x in map(d_, b["series"]):
        k = _i(x.get("tmdb")) or t_(x.get("cle"))
        if k:
            series[k] = dict(x, vus_ep={(e["s"], e["e"]): dict(e) for e in map(d_, l_(x.get("episodes"))) if _i(e.get("s")) is not None and _i(e.get("e")) is not None})
    touchees = set()
    ents = None if not isinstance(b.get("entames"), list) else {
        ("movie", x["tmdb"]) if x.get("genre") == "movie" else ("tv", x["tmdb"], x["s"], x["e"]): x for x in map(d_, b["entames"])
        if _i(x.get("tmdb")) and n_(x.get("pct")) is not None and n_(x.get("t")) and (x.get("genre") == "movie" or _i(x.get("s")) is not None and _i(x.get("e")) is not None)}

    def oublier(t, L=None, quand=0):                            # « non vu » et « Reprendre du début » : la position d'avant le geste ne compte plus
        for k in [k for k, en in (ents or {}).items() if k[1] == t and (L is None if k[0] == "movie" else L is not None and k[2:] in L) and en["t"] <= quand]:
            del ents[k]

    def film(t, vu, quand, origine="marque"):
        if vu:
            films.setdefault(t, {"cle": "film-%d" % t, "tmdb": t, "titre": "", "quand": quand, "origine": origine, "temps_s": 0})
        else:
            films.pop(t, None)
            oublier(t, None, quand)

    def episodes(t, L, vu, quand, origine="marque"):
        s = series.setdefault(t, {"cle": "serie-%d" % t, "tmdb": t, "titre": "", "temps_s": 0, "presents": len(presents(t)), "vus_ep": {}, "prochain": None})
        for k in L:
            if vu:
                x = s["vus_ep"].setdefault(k, {"s": k[0], "e": k[1], "quand": quand, "origine": origine, "temps_s": 0})
                if origine == "journal":                        # revu depuis le calcul : la date suit
                    x.update(quand=max(quand, n_(x.get("quand")) or 0), origine=origine)
            else:
                s["vus_ep"].pop(k, None)
        if not vu:
            oublier(t, L, quand)
        touchees.add(t)
    F, R = sys.modules.get("foyer"), sys.modules.get("retro")
    try:                                                        # séances terminées depuis le calcul
        J = [x for x in R.journal() if (n_(x.get("fin")) or n_(x.get("debut")) or 0) > maj and x.get("origine") != "marquage"] if R else []
        for x in (F.attribuer_journal(J) if F and J else []):
            t = _i(x.get("tmdb_serie")) or _i(x.get("tmdb"))
            if x.get("qui") != pid or not t:
                continue
            ep = x.get("type") == "episode" and _i(x.get("s")) is not None and _i(x.get("e")) is not None
            q, du, po = int(n_(x.get("fin")) or x["debut"]), n_(x.get("duree")) or 0, n_(x.get("pos_fin")) or 0
            if ents is not None and (ep or x.get("type") == "movie"):      # la position la plus récente du titre gagne ; une séance finie l'efface
                k = ("tv", t, x["s"], x["e"]) if ep else ("movie", t)
                if d_(ents.get(k)).get("t", 0) <= q:
                    ents[k] = {"pct": 100 if x.get("termine") or not du else int(100 * po / du), "t": q, "pos": int(po), "duree": int(du), "reste_min": max(1, round((du - po) / 60))}
                    if ep:
                        touchees.add(t)
            if not x.get("termine"):
                continue
            if x.get("type") == "movie":
                film(t, True, x["debut"], "journal")
            elif ep:
                episodes(t, [(x["s"], x["e"])], True, x["debut"], "journal")
    except Exception as e:
        print("vues (journal) : %s" % type(e).__name__, flush=True)
    if pid == "parent":
        for g in _actions(maj):
            if g["genre"] == "movie":
                if g["action"] == "debut":
                    oublier(g["tmdb"], None, g["quand"])
                else:
                    film(g["tmdb"], g["vu"], g["quand"])
            else:
                L = [(g["s"], g["e"])] if g["portee"] == "episode" else [k for k in presents(g["tmdb"]) + list(d_(series.get(g["tmdb"])).get("vus_ep") or ()) if g["portee"] == "serie" or k[0] == g["s"]]
                if g["action"] == "debut":
                    oublier(g["tmdb"], L, g["quand"])
                    touchees.add(g["tmdb"])
                else:
                    episodes(g["tmdb"], L, g["vu"], g["quand"])
    elif F:
        try:
            q = os.stat(F.chemin("vus-%s.json" % pid)).st_mtime
            if q > maj:
                for k, v in d_(F.marques(pid)).items():
                    p = k.split(":")
                    if p[0] == "movie":
                        film(int(p[1]), v == "vu", int(q))
                    elif len(p) == 4:
                        episodes(int(p[1]), [(int(p[2]), int(p[3]))], v == "vu", int(q))
        except (OSError, ValueError, IndexError):
            pass
    D = sys.modules.get("dejavu")
    for g in (D._gestes(pid, maj) if D else []):
        if g["quand"] > maj:
            for t in l_(g.get("films")):
                if _i(t):
                    film(t, g.get("action") == "vu", g["quand"])
    V = {"maj": maj, "films": films, "series": series, "entames": ents, "touches": touchees}
    for t in touchees & set(series):
        s, P = series[t], presents(t)
        s["vus"] = len(s["vus_ep"])
        s["vus_presents"] = len([k for k in P if k in s["vus_ep"]]) if P else s["vus"]
        s["presents"] = len(P) or _i(s.get("presents")) or 0
        s["finie"] = bool(s["presents"]) and s["vus_presents"] >= s["presents"]
        if s["vus_ep"]:
            m = max(s["vus_ep"])
            s["dernier_vu"], s["quand"] = {"s": m[0], "e": m[1]}, max((n_(e.get("quand")) or 0 for e in s["vus_ep"].values()), default=0) or None
            s["prochain"] = _choix(V, t)
        else:
            del series[t]
    T = {k: n_(v) or 0 for k, v in d_(b.get("totaux")).items()}
    T.update(films_vus=len(films), episodes_vus=sum(len(s["vus_ep"]) for s in series.values()))
    return dict(V, totaux=T)


def suivant(tmdb, pid):
    """Épisode suivant pour la fiche ; False : pas de donnée (ancien calcul), None : rien ne suit."""
    L = sys.modules.get("series_tele")
    if L and L.est(tmdb):   # lot Télé (26/12) : série sans TMDb
        return L.suivant(tmdb, pid)
    V = de(pid)
    if V is None:
        return False
    p = d_(prochain(V, tmdb))
    if _i(p.get("s")) is None or _i(p.get("e")) is None:
        return None
    et = p.get("etat")
    return {"s": p["s"], "e": p["e"], "entame": et == "reprendre", "pret": et in ("reprendre", "chez_toi"), "a_venir": et == "a_venir", "etat": t_(et), "libelle": t_(p.get("libelle")),
            "pct": int(n_(p.get("pct")) or 0) if et == "reprendre" else 0, "non_vus": _i(p.get("non_vus")) or 0}


def cartes(pid, L):
    """Cartes de reprises.json du profil, remises d'accord avec la donnée commune : tout écran « Reprendre » part d'ici. L : liste de la station."""
    V = de(pid)
    if V is None or V["entames"] is None:                       # calcul de la station absent, ou plus ancien que la règle : ses cartes telles quelles
        return L
    jour = lambda t: time.strftime("%Y-%m-%d", time.localtime(t))
    index = {t_(x.get("cle")): x for x in map(d_, l_(accueil.lire("fiches/index.json").get("titres")))}
    out, ici = [], set()
    for c in map(d_, L):
        g, t = accueil.genre_de(c), accueil.tmdb_de(c)
        ici.add((g, t))
        out.append((g, t, dict(c)))
    neufs = {("tv", t) for t in V["touches"]} | {k[:2] for k, en in V["entames"].items() if en["t"] > V["maj"]}      # changés depuis le calcul, sans carte
    for g, t in sorted(neufs - ici, key=str):
        x = index.get("%s-%s" % ("film" if g == "movie" else "serie", t))
        if x:
            out.append((g, t, {"cle": x["cle"], "genre": g, "tmdb": t, "titre": x.get("titre"), "annee": x.get("annee"), "affiche_distante": "", "enfants": x.get("enfants") is True, "type": None}))
    fin = []
    for g, t, c in out:
        if g == "movie":
            en, se = film_entame(V, t), None
            if not en:
                continue
        else:
            p = d_(prochain(V, t))
            se = "S%02dE%02d" % (p["s"], p["e"]) if p else None
            en = V["entames"].get(("tv", t, p["s"], p["e"])) or {"pct": p.get("pct"), "reste_min": p.get("reste_min"), "t": 0} if p.get("etat") == "reprendre" else None
        if en:
            c.update(type="reprendre", episode=se, pct=en["pct"], reste_min=en.get("reste_min"), pret=None, manques=[], quand=jour(en["t"]) if en["t"] else c.get("quand"),
                     phrase="Reprendre%s%s." % (" " + "S%d É%d" % (p["s"], p["e"]) if se else "", ", reste " + duree(en["reste_min"]) if en.get("reste_min") else ""))
        elif p.get("etat") == "chez_toi":
            if c.get("type") != "suite" or c.get("episode") != se or (c.get("non_vus") or 0) != (p.get("non_vus") or 0):
                ok, s = _pret(t, p["s"], p["e"]), d_(V["series"].get(t))
                c.update(type="suite", episode=se, pct=0, reste_min=None, pret=ok, manques=[] if ok else ["il manque les sous-titres français"], non_vus=p.get("non_vus") or 0,
                         phrase=t_(p.get("libelle")) + ".", quand=jour(s["quand"]) if n_(s.get("quand")) else c.get("quand"))
        else:
            c.update(type="a_jour", episode=None, pct=None, reste_min=None, pret=False, manques=[], phrase=(t_(p.get("libelle")) or "Tu es à jour de ce qui est chez toi") + ".")
        fin.append(c)
    rang = {"reprendre": 0, "suite": 1}
    fin.sort(key=lambda c: t_(c.get("quand")), reverse=True)
    fin.sort(key=lambda c: rang.get(c.get("type"), 2))
    return fin


def fiche(out, genre, tmdb, pid):
    """État « vu » d'une fiche (vus.etat_profil) remis d'accord avec la donnée commune ; sans la télé, la station suffit à l'afficher."""
    L, V = sys.modules.get("series_tele"), de(pid)
    if V is None or L and L.est(tmdb):   # lot Télé (26/12) : série sans TMDb, l'état de la télé fait foi
        return out
    auj = time.strftime("%Y-%m-%d", time.localtime(V["maj"]))
    jm = lambda q: time.strftime("%d/%m", time.localtime(q)) if q else ""

    def accorder(x, v, en=None, compte=False):
        recent = t_(x.pop("lu", "")) > auj                      # lu sur la télé depuis le calcul : la télé a raison
        if compte and x.get("etat") != "encours":               # commencé d'après la donnée commune (profil sans état propre sur la télé)
            x.update(etat="encours", pct=en["pct"], reste_min=en.get("reste_min"), vu_le=jm(en["t"]))
        elif V["entames"] is not None and x.get("etat") == "encours" and not compte and v is not None:      # déjà vu, revisionnage non prouvé : vu
            x.update(etat="vu", pct=100, vu_le=jm(n_(v.get("quand"))))
            x.pop("reste_min", None)
        if v is not None and x.get("etat") == "nonvu":
            x.update(etat="vu", pct=100, vu_le=jm(n_(v.get("quand"))))
        elif v is None and not recent:
            x["deja_vu"] = False
            if x.get("etat") == "vu":
                x.update(etat="nonvu", pct=0)
                x.pop("vu_le", None)
        elif v is not None:
            x["deja_vu"] = True
        return x
    if genre == "movie":
        v = V["films"].get(tmdb)
        if "film" in out:
            accorder(out["film"], v, film_entame(V, tmdb), bool(film_entame(V, tmdb)))
        elif out.get("kodi") is False and v is not None:
            out.update(connu=True, film={"etat": "vu", "pct": 100, "vu_le": jm(n_(v.get("quand")))})
        return out
    s = d_(V["series"].get(tmdb))
    ve = s.get("vus_ep") or {}
    if out.get("kodi") is False and not out.get("saisons"):
        P = presents(tmdb)
        if not P:
            return out
        out.update(connu=True, saisons={})
        for a, b in P:
            out["saisons"].setdefault(str(a), {"episodes": {}})["episodes"][str(b)] = {"etat": "nonvu", "pct": 0, "titre": ""}
    if not out.get("saisons"):
        return out
    p = suivant(tmdb, pid)
    lect = max((n_(x.get("quand")) or 0 for k, x in ve.items() if k[0] > 0 and x.get("origine") in ("journal", "tele")), default=0) or None
    for a, S in out["saisons"].items():
        for b, x in S["episodes"].items():
            k = (int(a), int(b))
            en, v = (V["entames"] or {}).get(("tv", tmdb) + k), ve.get(k)
            accorder(x, v, en, regle_reprise.entame_compte(en, v is not None, n_(d_(v).get("quand")), lect))
        S["vus"], S["total"] = sum(1 for x in S["episodes"].values() if x["etat"] == "vu" or x.get("deja_vu")), len(S["episodes"])
    R = [S for a, S in out["saisons"].items() if int(a) > 0]
    ser = d_(out.get("serie"))
    k = d_(ser.get("prochain"))
    ser.update(vus=sum(S["vus"] for S in R), total=sum(S["total"] for S in R))
    if V["entames"] is not None or not k.get("entame") or (k.get("s"), k.get("e")) in ve:      # règle commune ; calcul plus ancien : un épisode commencé et non vu reste
        ser["prochain"] = {"s": p["s"], "e": p["e"], "pct": p["pct"], "entame": p["entame"], "titre": d_(d_(out["saisons"].get(str(p["s"]))).get("episodes")).get(str(p["e"]), {}).get("titre", "")} if p and p["pret"] else None
    if p:
        ser["suite"] = p["libelle"]
    out["serie"] = ser
    return out
