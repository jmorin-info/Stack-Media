# -*- coding: utf-8 -*-
"""vues : ce qu'un profil a vu, la même donnée pour tous les écrans (pwa-suite-20261224, lot Cohérence ; contrat plan/coherence-20261225/CONTRAT-VUS.md).

Lit /data/fonctions/vus/<profil>.json (calculé par la station) et superpose les gestes plus récents que le calcul : marques de la page (vus.db pour
le titulaire, data/profils/vus-<id>.json pour les autres), « Déjà vu » en lot, séances terminées du journal. N'écrit rien.
de(pid) -> None (fichier absent ou d'un autre type : chaque écran garde alors son ancien calcul) ou
  {maj, totaux, films {tmdb: ligne}, series {tmdb: ligne + "vus_ep" {(s, e): ligne}}}."""
import os, sqlite3, sys, time

import accueil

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
    return [{"quand": x[1], "genre": x[2], "tmdb": x[3], "portee": x[4], "s": x[5], "e": x[6], "vu": x[7] == "vu"} for x in L if x[7] in ("vu", "nonvu") and x[0] not in annulees]


def presents(tmdb):
    """[(s, e)] chez toi, hors épisodes spéciaux, d'après le relevé par saison."""
    S = sys.modules.get("serie")
    try:
        s = S._serie_du_releve(tmdb)[0] if S else None
        return [(x["n"], e) for x in S.vue_releve(s)["saisons"] for e in x["episodes_presents"]] if s else []
    except Exception:
        return []


def _suite(tmdb, vus_ep):
    """Épisode suivant après un geste (même règle que la station : celui qui suit le dernier vu)."""
    S = sys.modules.get("serie")
    try:
        r = S._serie_du_releve(tmdb)[0]
        sv = S.suivant(S.vue_releve(r)["saisons"], [max(vus_ep) + (True,)]) if r and vus_ep else None
    except Exception:
        sv = None
    if not sv:
        return None
    nom = "S%d É%d" % (sv["s"], sv["e"])
    et = "chez_toi" if sv["pret"] else "a_venir" if sv.get("a_venir") else "pas_chez_toi"
    return {"s": sv["s"], "e": sv["e"], "etat": et, "date": None, "libelle": ("Suite pas encore chez toi : " if et == "pas_chez_toi" else "Prochain épisode : ") + nom}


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

    def film(t, vu, quand, origine="marque"):
        if vu:
            films.setdefault(t, {"cle": "film-%d" % t, "tmdb": t, "titre": "", "quand": quand, "origine": origine, "temps_s": 0})
        else:
            films.pop(t, None)

    def episodes(t, L, vu, quand, origine="marque"):
        s = series.setdefault(t, {"cle": "serie-%d" % t, "tmdb": t, "titre": "", "temps_s": 0, "presents": len(presents(t)), "vus_ep": {}, "prochain": None})
        for k in L:
            if vu:
                s["vus_ep"].setdefault(k, {"s": k[0], "e": k[1], "quand": quand, "origine": origine, "temps_s": 0})
            else:
                s["vus_ep"].pop(k, None)
        touchees.add(t)
    F, R = sys.modules.get("foyer"), sys.modules.get("retro")
    try:                                                        # séances terminées depuis le calcul
        J = [x for x in R.journal() if (n_(x.get("fin")) or n_(x.get("debut")) or 0) > maj and x.get("termine") and x.get("origine") != "marquage"] if R else []
        for x in (F.attribuer_journal(J) if F and J else []):
            t = _i(x.get("tmdb_serie")) or _i(x.get("tmdb"))
            if x.get("qui") != pid or not t:
                continue
            if x.get("type") == "movie":
                film(t, True, x["debut"], "journal")
            elif x.get("type") == "episode" and _i(x.get("s")) is not None and _i(x.get("e")) is not None:
                episodes(t, [(x["s"], x["e"])], True, x["debut"], "journal")
    except Exception as e:
        print("vues (journal) : %s" % type(e).__name__, flush=True)
    if pid == "parent":
        for g in _actions(maj):
            if g["genre"] == "movie":
                film(g["tmdb"], g["vu"], g["quand"])
            else:
                L = [(g["s"], g["e"])] if g["portee"] == "episode" else [k for k in presents(g["tmdb"]) + list(d_(series.get(g["tmdb"])).get("vus_ep") or ()) if g["portee"] == "serie" or k[0] == g["s"]]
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
    for t in touchees:
        s, P = series[t], presents(t)
        s["vus"] = len(s["vus_ep"])
        s["vus_presents"] = len([k for k in P if k in s["vus_ep"]]) if P else s["vus"]
        s["presents"] = len(P) or _i(s.get("presents")) or 0
        s["finie"] = bool(s["presents"]) and s["vus_presents"] >= s["presents"]
        s["prochain"] = _suite(t, s["vus_ep"])
        if s["vus_ep"]:
            m = max(s["vus_ep"])
            s["dernier_vu"], s["quand"] = {"s": m[0], "e": m[1]}, max((n_(e.get("quand")) or 0 for e in s["vus_ep"].values()), default=0) or None
        else:
            del series[t]
    T = {k: n_(v) or 0 for k, v in d_(b.get("totaux")).items()}
    T.update(films_vus=len(films), episodes_vus=sum(len(s["vus_ep"]) for s in series.values()))
    return {"maj": maj, "totaux": T, "films": films, "series": series}


def suivant(tmdb, pid):
    """Épisode suivant pour la fiche ; False : pas de donnée (ancien calcul), None : rien ne suit."""
    V = de(pid)
    if V is None:
        return False
    p = d_(d_(V["series"].get(tmdb)).get("prochain"))
    if _i(p.get("s")) is None or _i(p.get("e")) is None:
        return None
    et = p.get("etat")
    return {"s": p["s"], "e": p["e"], "entame": et == "reprendre", "pret": et in ("reprendre", "chez_toi"), "a_venir": et == "a_venir", "etat": t_(et), "libelle": t_(p.get("libelle"))}


def fiche(out, genre, tmdb, pid):
    """État « vu » d'une fiche (vus.etat_profil) remis d'accord avec la donnée commune ; sans la télé, la station suffit à l'afficher."""
    V = de(pid)
    if V is None:
        return out
    auj = time.strftime("%Y-%m-%d", time.localtime(V["maj"]))
    jm = lambda q: time.strftime("%d/%m", time.localtime(q)) if q else ""

    def accorder(x, v):
        recent = t_(x.pop("lu", "")) > auj                      # lu sur la télé depuis le calcul : la télé a raison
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
            accorder(out["film"], v)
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
    for a, S in out["saisons"].items():
        for b, x in S["episodes"].items():
            accorder(x, ve.get((int(a), int(b))))
        S["vus"], S["total"] = sum(1 for x in S["episodes"].values() if x["etat"] == "vu" or x.get("deja_vu")), len(S["episodes"])
    R = [S for a, S in out["saisons"].items() if int(a) > 0]
    p, ser = suivant(tmdb, pid), d_(out.get("serie"))
    k = d_(ser.get("prochain"))
    ser.update(vus=sum(S["vus"] for S in R), total=sum(S["total"] for S in R))
    if not k.get("entame"):                                     # un épisode commencé sur la télé reste « Reprendre »
        ser["prochain"] = {"s": p["s"], "e": p["e"], "pct": 0, "entame": False, "titre": d_(d_(out["saisons"].get(str(p["s"]))).get("episodes")).get(str(p["e"]), {}).get("titre", "")} if p and p["pret"] else None
    if p:
        ser["suite"] = p["libelle"]
    out["serie"] = ser
    return out
