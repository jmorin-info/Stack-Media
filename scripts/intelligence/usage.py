#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""usage.py : la station apprend de l'usage, par profil, avec des données LOCALES seulement (intelligence-20261224, partie B).
Aucun modèle de langage, aucune boîte noire : des comptes pondérés et une raison en une phrase pour chaque proposition.

  B-4  usage/gouts.json + usage/scores-<profil>.json
       Modèle de goûts par profil : genres, époques, durées, réalisateurs, acteurs, langues, sagas ; ce qui est abandonné en route (lancé,
       arrêté avant la moitié, jamais repris) ; ce qui est revu ; les notes (étoiles) ; Ma liste ; « Pas pour moi ». Chaque signal pèse
       (vu > entamé ; note ; demi-vie de 120 jours) et garde ses PREUVES (les titres qui le portent).
       Scores : films de la médiathèque pas encore vus (pour « À la une » et « Pour toi »), suggestions « Pour toi » déjà calculées par
       la page (rangées à nouveau, raison locale), propositions ARTE (thème rapproché des genres aimés). Pour chaque proposition :
       {score 0-100, raison « Parce que tu as vu … »}. Profil Enfants : seulement des titres adaptés (Familial, ou animation non japonaise,
       sans genre adulte, hors liste d'exclusion), et ses goûts ne viennent que de ses propres signaux.
  B-5  usage/habitudes.json
       Heures et jours de visionnage, appareil (box, téléphone), durée d'une séance ; « ce soir en semaine : un épisode (≈ 45 min) »,
       « le week-end : un film long » ; heures où l'on regarde, apprises, et les tâches lourdes programmées à ces heures (PROPOSITION de
       les décaler, rien n'est déplacé).
  B-6  usage/preferences-lecture.json
       Pistes choisies à la main contre la piste servie par défaut (observations de la box) ; si la règle de langue et l'usage divergent
       de façon répétée (3 fois, sur 2 titres au moins), une PROPOSITION ; la règle ne change jamais seule.

Sources (lecture seule) : data/biblio-releve.json, data/visionnage/journal-*.jsonl, data/notes.db, data/ma-liste.json, data/gouts.db (« Pas
pour moi » et fiches TMDb en cache, résultats « Pour toi »), data/collections/collections.json, data/profils/{profils,regles}.json,
data/enfants-exclusions.json, data/versions/journal.jsonl (lectures sur le téléphone), data/arte/propositions.json,
sauvegardes/pistes-audio/observations.jsonl, systemctl list-timers (heures des tâches).
Attribution d'une séance à un profil : règle de la page (data/profils/regles.json), sinon le profil de la séance, sinon Parent (comme la page
tant que personne ne choisit son profil sur la télé).

usage : usage.py --simuler | --appliquer | --retour
"""
import collections, datetime, json, math, os, re, shutil, subprocess, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import intel_commun as C  # noqa: E402

DOSSIER = os.path.join(C.SORTIE, "usage")
DEMI_VIE = 120.0
ADULTES = {"Horreur", "Thriller", "Crime", "Guerre", "Érotique"}
MOTS_ADULTES = {"adult animation", "adult humor", "sitcom", "satire"}
THEMES_ARTE = {"histoire": {"Histoire", "Guerre"}, "nature": {"Documentaire", "Aventure"}, "societe": {"Drame"}, "sciences": {"Science-Fiction"},
               "geopolitique": {"Guerre", "Politique", "Histoire"}, "arts": {"Musique"}}
POIDS_NOTE = {5: 2.0, 4: 1.3, 3: 0.4, 2: -1.0, 1: -2.0}
TACHES_LOURDES = ("integrite", "reperes", "qualite-inventaire", "qualite-audit", "bazarr-synchro-lot", "dv-cm", "sauvegarde", "tests-nuit",
                  "son-animation", "remux-file", "series-montee", "versions-reelles", "arte-file", "trident-hebdo")


def decroissance(jours):
    return 0.5 ** (max(0.0, jours) / DEMI_VIE)


def tranche_duree(m):
    if not m:
        return None
    return "moins de 1 h 30" if m < 90 else "1 h 30 à 2 h" if m < 120 else "2 h à 2 h 30" if m < 150 else "plus de 2 h 30"


def decennie(a):
    try:
        a = int(a)
        return "années %d" % (a // 10 * 10) if a >= 1900 else None
    except (TypeError, ValueError):
        return None


class Donnees:
    def __init__(self):
        self.t = C.maintenant()
        self.profils = C.profils()
        self.regles = (C.lire_json(os.path.join(C.DATA, "profils/regles.json"), {}) or {}).get("regles") or []
        self.releve = C.lire_json(os.path.join(C.DATA, "biblio-releve.json"), {}) or {}
        self.col = (C.lire_json(os.path.join(C.DATA, "collections/collections.json"), {}) or {}).get("films") or {}
        self.journal = []
        d = os.path.join(C.DATA, "visionnage")
        for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if f.startswith("journal-") and f.endswith(".jsonl"):
                self.journal += [x for x in C.lire_jsonl(os.path.join(d, f)) if "ZZ Essai" not in str(x.get("titre")) + str(x.get("serie"))]
        self.notes, self.ignores, self.fiches, self.pour_toi = [], collections.defaultdict(set), {}, {}
        try:
            c = C.sqlite_ro(os.path.join(C.DATA, "notes.db"))
            self.notes = [dict(r) for r in c.execute("select profil, genre, tmdb, etoiles, titre, quand from notes where etoiles > 0")]
            c.close()
        except Exception:
            pass
        try:
            c = C.sqlite_ro(os.path.join(C.DATA, "gouts.db"))
            for r in c.execute("select profil, cle from ignore"):
                self.ignores[r["profil"]].add(r["cle"])
            for r in c.execute("select cle, json from fiche"):
                try:
                    self.fiches[r["cle"]] = json.loads(r["json"])
                except ValueError:
                    pass
            for r in c.execute("select profil, json from resultat"):
                try:
                    self.pour_toi[r["profil"]] = json.loads(r["json"])
                except ValueError:
                    pass
            c.close()
        except Exception:
            pass
        self.ma_liste = C.lire_json(os.path.join(C.DATA, "ma-liste.json"), {}) or {}
        self.exclus = C.lire_json(os.path.join(C.DATA, "enfants-exclusions.json"), {}) or {}
        self.series = {int(s["tmdb"]): s for s in self.releve.get("series") or [] if str(s.get("tmdb") or "").isdigit()}
        self.series_id = {s["id"]: s for s in self.releve.get("series") or []}

    def profil_seance(self, genre, tmdb, defaut=None):
        for r in self.regles:
            if r.get("genre") == genre and str(r.get("tmdb")) == str(tmdb):
                return r.get("vers")
        return defaut if defaut in {p["id"] for p in self.profils} else "parent"

    def fiche(self, genre, tmdb):
        """Caractéristiques d'un titre : collections (films possédés), sinon fiche TMDb en cache."""
        if genre == "movie" and str(tmdb) in self.col:
            f = self.col[str(tmdb)]
            return {"titre": f.get("t"), "genres": f.get("g") or [], "annee": f.get("a"), "duree": f.get("d"), "real": f.get("r") or [],
                    "acteurs": (f.get("ac") or [])[:3], "langue": f.get("l"), "saga": (f.get("s") or {}).get("nom") if isinstance(f.get("s"), dict) else None,
                    "cert": f.get("cert"), "note": f.get("note"), "mots": []}
        f = self.fiches.get("%s:%s" % (genre, tmdb)) or {}
        if not f:
            return None
        return {"titre": f.get("titre"), "genres": f.get("genres") or [], "annee": f.get("annee"), "duree": f.get("duree"), "real": f.get("realisateurs") or [],
                "acteurs": (f.get("acteurs") or [])[:3], "langue": f.get("langue"), "saga": (f.get("saga") or {}).get("nom") if isinstance(f.get("saga"), dict) else None,
                "cert": f.get("certification"), "note": f.get("note"), "mots": f.get("mots") or []}

    def adapte_enfants(self, genre, tmdb, f):
        if str(tmdb) in (self.exclus.get(genre) or {}):
            return False
        if any(m in C.norm(f.get("titre")) for m in self.exclus.get("motifs") or []):
            return False
        g = set(f.get("genres") or [])
        if {str(m).lower() for m in f.get("mots") or []} & MOTS_ADULTES:
            return False
        return ("Familial" in g or ("Animation" in g and f.get("langue") != "ja")) and not (g & ADULTES)


# ------------------------------------------------------------------------------------------------ B-4 signaux et modèle de goûts
def signaux(D):
    """-> {profil: [ {genre, tmdb, titre, poids, quand, nature} ]} ; nature : vu, entamé, abandonné, revu, noté, liste, pas pour moi."""
    S = collections.defaultdict(list)
    t = D.t
    seances = collections.defaultdict(list)
    for x in D.journal:
        if x.get("type") == "movie" and x.get("tmdb"):
            k = ("movie", int(x["tmdb"]))
        elif x.get("type") == "episode" and x.get("tmdb_serie"):
            k = ("tv", int(x["tmdb_serie"]))
        else:
            continue
        seances[k].append(x)
    for (g, tm), L in seances.items():
        pid = D.profil_seance(g, tm, None)
        fin = max((x.get("fin") or x.get("debut") or 0) for x in L)
        termines = [x for x in L if x.get("termine")]
        if g == "movie":
            if len(termines) >= 2:
                S[pid].append({"genre": g, "tmdb": tm, "poids": 1.6, "quand": fin, "nature": "revu"})
            elif termines:
                S[pid].append({"genre": g, "tmdb": tm, "poids": 1.0, "quand": fin, "nature": "vu"})
            else:
                part = max((x.get("vu_s") or 0) / max(1, x.get("duree") or 1) for x in L)
                if part < 0.5 and t - fin > 3 * 86400:
                    S[pid].append({"genre": g, "tmdb": tm, "poids": -0.6, "quand": fin, "nature": "abandonné", "part": round(part, 2)})
                else:
                    S[pid].append({"genre": g, "tmdb": tm, "poids": 0.4, "quand": fin, "nature": "entamé"})
        else:
            n = len({(x.get("s"), x.get("e")) for x in termines})
            S[pid].append({"genre": g, "tmdb": tm, "poids": min(2.0, 0.5 + 0.15 * n), "quand": fin, "nature": "vu", "episodes": n})
    deja = {(s["genre"], s["tmdb"]) for L in S.values() for s in L}
    for f in D.releve.get("films") or []:                  # historique Kodi relevé (avant le journal) : lancés, avec la date
        if not str(f.get("tmdb") or "").isdigit() or not f.get("der"):
            continue
        k = ("movie", int(f["tmdb"]))
        if k in deja:
            continue
        pid = D.profil_seance("movie", k[1], None)
        S[pid].append({"genre": "movie", "tmdb": k[1], "poids": 1.0 if f.get("vu") else 0.4, "quand": C.epoch(f["der"]) or t,
                       "nature": "vu" if f.get("vu") else "entamé"})
    for s in D.releve.get("series") or []:
        if not str(s.get("tmdb") or "").isdigit() or not s.get("vus"):
            continue
        k = ("tv", int(s["tmdb"]))
        if k in deja:
            continue
        pid = D.profil_seance("tv", k[1], None)
        S[pid].append({"genre": "tv", "tmdb": k[1], "poids": min(2.0, 0.5 + 0.15 * s["vus"]), "quand": C.epoch(s.get("der")) or t, "nature": "vu",
                       "episodes": s["vus"]})
    for n in D.notes:
        g = "movie" if n["genre"] in ("movie", "film") else "tv"
        S[n["profil"]].append({"genre": g, "tmdb": int(n["tmdb"]), "poids": POIDS_NOTE.get(int(n["etoiles"]), 0), "quand": n.get("quand") or t,
                               "nature": "noté %d/5" % n["etoiles"], "titre": n.get("titre")})
    for pid, L in D.ma_liste.items():
        for x in L if isinstance(L, list) else []:
            S[pid].append({"genre": "movie" if x.get("type") == "movie" else "tv", "tmdb": int(x["tmdb"]), "poids": 0.5 if x.get("auto") else 0.7,
                           "quand": x.get("ajoute") or t, "nature": "dans Ma liste"})
    for pid, cles in D.ignores.items():
        for cle in cles:
            g, _, tm = cle.partition(":")
            if tm.isdigit():
                S[pid].append({"genre": "movie" if g == "movie" else "tv", "tmdb": int(tm), "poids": -1.2, "quand": t, "nature": "pas pour moi"})
    return S


def modele(D, sig):
    """-> {dimension: {valeur: {poids, preuves[]}}} pour un profil."""
    M = collections.defaultdict(lambda: collections.defaultdict(lambda: {"poids": 0.0, "preuves": []}))
    abandons, revus = [], []
    for s in sig:
        f = D.fiche(s["genre"], s["tmdb"])
        if not f:
            continue
        s["titre"] = s.get("titre") or f.get("titre")
        w = s["poids"] * decroissance((D.t - (s["quand"] or D.t)) / 86400)
        dims = {"genres": f.get("genres") or [], "epoques": [decennie(f.get("annee"))], "durees": [tranche_duree(f.get("duree"))] if s["genre"] == "movie" else [],
                "realisateurs": (f.get("real") or [])[:2], "acteurs": f.get("acteurs") or [], "langues": [f.get("langue")], "sagas": [f.get("saga")],
                "formats": ["série" if s["genre"] == "tv" else "film"]}
        for dim, vals in dims.items():
            for v in vals:
                if not v:
                    continue
                e = M[dim][v]
                e["poids"] += w
                if s["titre"] and len(e["preuves"]) < 6 and s["titre"] not in [p["titre"] for p in e["preuves"]]:
                    e["preuves"].append({"titre": s["titre"], "nature": s["nature"], "poids": round(w, 2)})
        if s["nature"] == "abandonné":
            abandons.append({"titre": s["titre"], "part_vue": s.get("part")})
        if s["nature"] == "revu":
            revus.append(s["titre"])
    out = {}
    for dim, vals in M.items():
        L = sorted(({"valeur": v, "poids": round(e["poids"], 2), "preuves": e["preuves"]} for v, e in vals.items()), key=lambda x: -x["poids"])
        out[dim] = [x for x in L if abs(x["poids"]) >= 0.05][:12]
    return out, abandons, revus


def _verbe(nature):
    return {"vu": "vu", "revu": "revu", "entamé": "commencé", "dans Ma liste": "mis dans Ma liste"}.get(nature, "aimé" if nature.startswith("noté") else nature)


def score_titre(D, mod, genre, tmdb, f):
    """-> (score 0-99, raison, détail). Chaque dimension est ramenée à [-1, 1] (poids / plus fort poids de la dimension) ; les genres comptent
    en MOYENNE sur les genres du titre (un film familial n'hérite pas du goût « aventure » d'une série d'action) ; une seule personne (la
    meilleure) compte par titre. Score = 50 + 25 × somme, + note TMDb, borné à 0-99. Raison = la preuve la plus précise et la plus forte
    (réalisateur, saga, acteur avant genre)."""
    idx, maxi = {}, {}
    for dim, L in mod.items():
        idx[dim] = {x["valeur"]: x for x in L}
        maxi[dim] = max([abs(x["poids"]) for x in L] or [1.0]) or 1.0
    contribs = []

    def un(dim, vals, coef, moyenne=False):
        trouves = []
        for v in vals:
            e = (idx.get(dim) or {}).get(v)
            trouves.append((coef * (e["poids"] / maxi[dim]), dim, v, e) if e else (0.0, dim, v, None))
        trouves = [x for x in trouves if x[3]] if not moyenne else trouves
        if not trouves:
            return
        if moyenne:
            m = sum(x[0] for x in trouves) / len(trouves)
            best = max((x for x in trouves if x[3]), key=lambda x: x[0], default=None)
            if best:
                contribs.append((m, dim, best[2], best[3]))
        else:
            contribs.append(max(trouves, key=lambda x: abs(x[0])))

    un("realisateurs", (f.get("real") or [])[:2], 1.2)
    un("sagas", [f.get("saga")] if f.get("saga") else [], 1.2)
    un("acteurs", f.get("acteurs") or [], 0.6)
    un("genres", f.get("genres") or [], 1.0, moyenne=True)
    un("epoques", [decennie(f.get("annee"))], 0.3)
    if genre == "movie":
        un("durees", [tranche_duree(f.get("duree"))], 0.3)
    un("langues", [f.get("langue")], 0.2)
    total = sum(c[0] for c in contribs)
    note = (float(f["note"]) - 6.5) * 4 if f.get("note") else 0.0
    score = int(max(0, min(99, round(50 + 25 * total + note))))
    ordre = {"realisateurs": 0, "sagas": 0, "acteurs": 1, "genres": 2, "durees": 3, "epoques": 3, "langues": 4}
    positifs = sorted([c for c in contribs if c[0] > 0.15 and c[3] and c[3]["preuves"]], key=lambda c: (ordre[c[1]], -c[0]))
    raison = None
    if positifs:
        c, dim, v, e = positifs[0]
        preuves = sorted([x for x in e["preuves"] if C.norm(x["titre"]) != C.norm(f.get("titre"))], key=lambda p: -p["poids"]) or e["preuves"]
        p = preuves[0]
        lien = {"realisateurs": "même réalisateur : %s" % v, "sagas": "même saga", "acteurs": "avec %s" % v, "genres": v.lower(),
                "epoques": v, "durees": "durée %s" % v, "langues": "même langue"}[dim]
        raison = "Parce que tu as %s « %s » (%s)." % (_verbe(p["nature"]), p["titre"], lien)
    neg = [c for c in contribs if c[0] < -0.2 and c[3] and c[3]["preuves"]]
    if neg and score < 45:
        c, dim, v, e = min(neg)
        p = e["preuves"][0]
        raison = "Moins pour toi : %s, comme « %s » (%s)." % (v, p["titre"], p["nature"])
    return score, raison, [{"dim": d, "valeur": v, "apport": round(c, 2)} for c, d, v, _ in sorted(contribs, key=lambda c: -abs(c[0]))[:4]]


def scores_profil(D, pid, enfant, mod, sig):
    vus = {(s["genre"], s["tmdb"]) for s in sig if s["nature"] != "dans Ma liste"}        # vu, entamé, noté, pas pour moi : déjà connu
    ign = {(s["genre"], s["tmdb"]) for s in sig if s["nature"] == "pas pour moi"}
    biblio = []
    releve_vus = {int(f["tmdb"]) for f in D.releve.get("films") or [] if str(f.get("tmdb") or "").isdigit() and f.get("der")}
    for tm, _ in D.col.items():
        if not tm.isdigit():
            continue
        k = ("movie", int(tm))
        if k in vus or k in ign or int(tm) in releve_vus:
            continue
        f = D.fiche("movie", tm)
        if enfant and not D.adapte_enfants("movie", tm, f):
            continue
        s, r, det = score_titre(D, mod, "movie", tm, f)
        if r:
            biblio.append({"cle": "film-%s" % tm, "tmdb": int(tm), "titre": f.get("titre"), "annee": f.get("annee"), "duree_min": f.get("duree"),
                           "score": s, "raison": r, "detail": det})
    biblio.sort(key=lambda x: -x["score"])
    pt = []
    for x in (D.pour_toi.get(pid) or {}).get("recommandes") or []:
        g = x.get("type") or "movie"
        f = D.fiche(g, x.get("tmdb")) or {"titre": x.get("titre"), "genres": []}
        if enfant and not D.adapte_enfants(g, x.get("tmdb"), f):
            continue
        if (g, x.get("tmdb")) in vus:
            continue
        s, r, det = score_titre(D, mod, g, x.get("tmdb"), f)
        pt.append({"cle": "%s-%s" % ("film" if g == "movie" else "serie", x.get("tmdb")), "tmdb": x.get("tmdb"), "titre": x.get("titre"),
                   "score": int(round((s + (x.get("affinite") or 0)) / 2)), "score_local": s, "affinite_page": x.get("affinite"),
                   "raison": r or ((x.get("raisons") or [None])[0]), "detail": det})
    pt.sort(key=lambda x: -x["score"])
    arte = []
    pr = C.lire_json(os.path.join(C.DATA, "arte/propositions.json"), {}) or {}
    genres_aimes = {x["valeur"]: x for x in mod.get("genres") or [] if x["poids"] > 0}
    for rayon in ("pour_toi", "nouveautes", "bientot"):
        for x in ((pr.get("profils") or {}).get(pid) or {}).get(rayon) or []:
            r = None
            for th, gs in THEMES_ARTE.items():
                if any(th in (y or "").lower() for y in x.get("raisons") or []) or th == x.get("theme"):
                    commun = [g for g in gs if g in genres_aimes]
                    if commun and genres_aimes[commun[0]]["preuves"]:
                        r = "Parce que tu as %s « %s » (%s)." % (_verbe(genres_aimes[commun[0]]["preuves"][0]["nature"]),
                                                                  genres_aimes[commun[0]]["preuves"][0]["titre"], commun[0].lower())
            arte.append({"id": x.get("id"), "rayon": rayon, "score_arte": x.get("score"), "raison": r or (C.et(x.get("raisons") or [], 2) + ".")})
    return {"bibliotheque": biblio[:200], "pour_toi": pt[:30], "arte": arte[:40]}


# ------------------------------------------------------------------------------------------------ B-5 habitudes
def habitudes(D):
    t = D.t
    par = collections.defaultdict(list)
    for x in D.journal:
        if not x.get("debut"):
            continue
        g, tm = ("movie", x.get("tmdb")) if x.get("type") == "movie" else ("tv", x.get("tmdb_serie"))
        pid = D.profil_seance(g, tm, None)
        par[pid].append({"debut": x["debut"], "min": (x.get("vu_s") or 0) / 60, "type": x.get("type"), "appareil": "box"})
    for x in C.lire_jsonl(os.path.join(C.DATA, "versions/journal.jsonl")):
        if x.get("action") == "regarder" and x.get("quand"):
            par[x.get("profil") or "parent"].append({"debut": C.epoch(x["quand"]), "min": None, "type": "film" if str(x.get("cible", "")).startswith("movie") else "episode",
                                                     "appareil": "téléphone" if x.get("ou") == "telephone" else (x.get("ou") or "?")})
    out = {}
    heures_tous = collections.Counter()
    for pid, L in par.items():
        h, j = collections.Counter(), collections.Counter()
        app = collections.Counter(x["appareil"] for x in L)
        soirs_semaine, weekend = [], []
        jours_distincts = set()
        for x in L:
            d = datetime.datetime.fromtimestamp(x["debut"])
            jours_distincts.add(d.date())
            h[d.hour] += 1
            heures_tous[d.hour] += 1
            j[d.weekday()] += 1
            if x["min"]:
                (weekend if d.weekday() >= 5 else soirs_semaine).append(x["min"])
        n = len(L)
        conf = "faible" if len(jours_distincts) < 7 else "moyenne" if len(jours_distincts) < 21 else "bonne"
        med = lambda v: sorted(v)[len(v) // 2] if v else None
        creneaux = [hh for hh, c in h.items() if c >= max(2, 0.1 * n)]
        out[pid] = {"seances": n, "jours_observes": len(jours_distincts), "confiance": conf,
                    "heures": [h.get(i, 0) for i in range(24)], "jours": [j.get(i, 0) for i in range(7)], "appareils": dict(app),
                    "duree_seance_min": {"semaine": med(soirs_semaine), "week_end": med(weekend)},
                    "heures_habituelles": sorted(creneaux),
                    "conseil": ("En semaine le soir : un épisode (≈ %d min) ; le week-end : %s." % (med(soirs_semaine) or 45,
                                "un film long" if (med(weekend) or 0) >= 80 or not weekend else "un épisode ou un film court"))}
    # tâches lourdes programmées aux heures où l'on regarde (apprises)
    regard = sorted(hh for hh, c in heures_tous.items() if c >= 2)
    conflits = []
    sortie = ""
    if not os.environ.get("INTEL_SANS_SYSTEMD"):
        try:
            sortie = subprocess.run(["systemctl", "list-timers", "--all", "--plain", "--no-legend"], capture_output=True, text=True, timeout=20).stdout
        except (OSError, subprocess.SubprocessError):
            sortie = ""
    for l in sortie.splitlines():
        m = re.search(r"\s(\d\d):(\d\d):\d\d \S+\s.*?(media-[\w-]+)\.timer", l)
        if not m:
            continue
        hh, nom = int(m.group(1)), m.group(3).replace("media-", "")
        if nom in TACHES_LOURDES and hh in regard:
            conflits.append({"tache": "media-" + nom, "heure": "%02d:%s" % (hh, m.group(2)),
                             "proposition": "décaler media-%s hors de %02dh (heure où l'on regarde d'après le journal)" % (nom, hh)})
    return {"maj": int(t), "profils": out, "heures_de_regard": regard, "taches_lourdes_aux_heures_de_regard": conflits,
            "etat": "PROPOSITION : aucune tâche n'est déplacée ; la page peut lire « conseil » et « duree_seance_min » pour « Ce soir »."}


# ------------------------------------------------------------------------------------------------ B-6 préférences de lecture
def preferences_lecture():
    obs = C.lire_jsonl(os.path.join(C.RACINE, "sauvegardes/pistes-audio/observations.jsonl"))
    reelles = [o for o in obs if "TEST" not in str(o.get("fichier")) and "ZZ Essai" not in str(o.get("fichier"))]
    ecarts = collections.defaultdict(list)
    for o in reelles:
        ch, at = o.get("choisie") or {}, o.get("attendue") or {}
        if not at or not ch:
            continue
        if ch.get("langue") != at.get("langue") or o.get("bascule"):
            ecarts[(o.get("regle"), at.get("langue"), ch.get("langue"))].append(o.get("titre"))
    props = []
    for (regle, attendue, choisie), titres in ecarts.items():
        if len(titres) >= 3 and len(set(titres)) >= 2:
            props.append({"regle": regle, "servie": attendue, "choisie": choisie, "fois": len(titres), "titres": sorted(set(titres))[:6],
                          "proposition": "La règle « %s » sert %s, mais %s a été choisi à la main %d fois (%s) : changer la règle ? (rien n'est changé seul)" % (
                              regle, attendue, choisie, len(titres), C.et(sorted(set(titres)), 3))})
    return {"maj": int(C.maintenant()), "observations": len(obs), "observations_reelles": len(reelles),
            "ecarts": [{"regle": k[0], "servie": k[1], "choisie": k[2], "fois": len(v)} for k, v in ecarts.items()], "propositions": props,
            "note": "observations de la box (pistes-audio.py --observer) : en pause pendant l'absence ; les essais « ZZ Essai » sont écartés."}


def calculer():
    D = Donnees()
    S = signaux(D)
    gouts, scores = {}, {}
    for p in D.profils:
        pid, enfant = p["id"], bool(p.get("enfant"))
        sig = S.get(pid, [])
        mod, ab, rv = modele(D, sig)
        n_sig = len(sig)
        gouts[pid] = {"nom": p.get("nom"), "enfant": enfant, "signaux": n_sig,
                      "confiance": "aucune" if n_sig == 0 else "faible" if n_sig < 10 else "moyenne" if n_sig < 40 else "bonne",
                      "dimensions": mod, "abandons": ab, "revus": rv,
                      "resume": ("Goûts appris sur %d signaux : %s." % (n_sig, C.et([x["valeur"] for x in (mod.get("genres") or [])[:3] if x["poids"] > 0])) if n_sig else
                                 "Pas encore assez de visionnages pour ce profil : les propositions viennent des réglages de la page.")}
        scores[pid] = scores_profil(D, pid, enfant, mod, sig) if n_sig else {"bibliotheque": [], "pour_toi": [], "arte": []}
    return {"gouts": gouts, "scores": scores, "habitudes": habitudes(D), "lecture": preferences_lecture()}


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour"):
        print("usage : usage.py --simuler | --appliquer | --retour", file=sys.stderr)
        return 2
    if a[0] == "--retour":
        if os.path.isdir(DOSSIER):
            dest = "/var/lib/autre-service/sauvegardes/intelligence-20261224/retour/usage-%s" % time.strftime("%Y%m%d-%H%M%S")
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(DOSSIER, dest)
            print("mis de côté dans", dest)
        return 0
    R = calculer()
    t = int(C.maintenant())
    for pid, g in R["gouts"].items():
        print("B-4 %s : %s (confiance %s) ; abandons %d, revus %d" % (pid, g["resume"], g["confiance"], len(g["abandons"]), len(g["revus"])))
        for x in R["scores"][pid]["bibliotheque"][:4]:
            print("     %3d %s — %s" % (x["score"], x["titre"], x["raison"]))
        for x in R["scores"][pid]["pour_toi"][:2]:
            print("     pour toi %3d %s — %s" % (x["score"], x["titre"], x["raison"]))
    h = R["habitudes"]
    for pid, x in h["profils"].items():
        print("B-5 %s : %d séances sur %d jours (confiance %s) ; heures %s ; %s ; appareils %s" % (pid, x["seances"], x["jours_observes"], x["confiance"],
              x["heures_habituelles"], x["conseil"], x["appareils"]))
    print("    tâches lourdes aux heures de regard : %s" % ([c["tache"] + " " + c["heure"] for c in h["taches_lourdes_aux_heures_de_regard"]] or "aucune"))
    l = R["lecture"]
    print("B-6 observations %d (réelles %d), écarts %d, propositions %d" % (l["observations"], l["observations_reelles"], len(l["ecarts"]), len(l["propositions"])))
    if a[0] == "--appliquer":
        C.ecrire_json(os.path.join(DOSSIER, "gouts.json"), {"maj": t, "forme": "profils{id: {signaux, confiance, resume, dimensions{genres|epoques|durees|realisateurs|acteurs|langues|sagas|formats: "
                                                           "[{valeur, poids, preuves[{titre, nature, poids}]}]}, abandons[], revus[]}}", "profils": R["gouts"]})
        for pid, sc in R["scores"].items():
            C.ecrire_json(os.path.join(DOSSIER, "scores-%s.json" % pid), dict({"maj": t, "profil": pid,
                          "forme": "bibliotheque|pour_toi[{cle, tmdb, titre, score 0-100, raison, detail[{dim, valeur, apport}]}] ; arte[{id, rayon, score_arte, raison}]"}, **sc))
        C.ecrire_json(os.path.join(DOSSIER, "habitudes.json"), R["habitudes"])
        C.ecrire_json(os.path.join(DOSSIER, "preferences-lecture.json"), R["lecture"])
        print("écrit :", DOSSIER)
    else:
        print("(simulation : rien écrit)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
