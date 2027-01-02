# -*- coding: utf-8 -*-
"""bandes_annonces.py : choix de bandes-annonces DÉJÀ présentes sur la station, assorties au film (v1.0.2, lot seance-preparer).

choisir(film, candidats, contexte=None, nb=4, graine=None, adultes=None) -> {"bandes": [éléments du manifeste, ordre de passage], "repli": bool, "raisons": {cle: [..]}, "ecartees": {cle: motif}}
  film       {"type", "tmdb", "titre", "genres": [...], "saga": id|None, "profil"}
  candidats  éléments au format de seance.json (cle, type, tmdb_id, titre, genres, chemin_smb, hdr, score, option « saga », « age_min »).
             Une bande ne compte que si present is True (ou si contexte["existe"](x) répond vrai) : aucune recherche, aucun téléchargement.
  contexte   {"liste_suivi": ["type:tmdb" ou {type, tmdb}], "gouts": {"genres": {genre: %} ou [[genre, %]], "sagas": [id] facultatif},
              "recentes": ["type:tmdb" ou cle], "age_public": âge du plus jeune ou None, "hebdo": choix hebdomadaire actuel (repli), "existe": fonction(x) -> bool}
Les identifiants se comparent en « type:tmdb » (jamais l'identifiant nu : film 11 et série 11 sont deux titres). Profil non adulte connu (adultes) : 0 bande.
Âge du public inconnu : règle prudente (comme 12 ans : genres sensibles écartés quand l'âge de la bande n'est pas connu). Le repli hebdomadaire subit les MÊMES
filtres (film lancé, récentes, âge, fichier présent) : mieux vaut zéro bande qu'une bande inadaptée. Aucune assortie et repli vide : les bandes valides non assorties plutôt que zéro. Film sans genre ni saga : on classe sur liste, goûts et score
parmi les candidates avant tout repli. Nombre : 1 à 6 (réglage « nombre » de l'add-on), 4 par défaut. Ordre comme au cinéma : SDR d'abord (pas de bascule
HDMI), puis du moins au plus attendu. Graine fixe = résultat reproductible."""
import glob
import importlib.util
import json
import math
import os
import random
import re
import unicodedata

ICI = os.path.dirname(os.path.abspath(__file__))
NB_DEFAUT, NB_MAX, NB_MIN = 4, 6, 2
AGE_PRUDENT = 12
SENSIBLES = {"horreur", "horror", "thriller", "crime", "guerre", "war"}      # genres sans âge connu : réservés aux 16 ans et plus
_PROFIL = []


def profil_mod():
    if not _PROFIL:
        sp = importlib.util.spec_from_file_location("seance_profil", os.path.join(ICI, "profil.py"))
        m = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(m)
        _PROFIL.append(m)
    return _PROFIL[0]


def candidats_station(racine):
    """Bandes-annonces gardées sur la station : tous les <racine>/AAAA-Sxx/seance.json (3 semaines gardées ; le seance.json courant n'en liste qu'une partie).
    « present » = le fichier existe vraiment ; une même bande vue à plusieurs semaines compte une fois (la plus récente). Lecture seule."""
    vus, out = set(), []
    for f in sorted(glob.glob(os.path.join(racine, "????-S??", "seance.json")), reverse=True):
        try:
            with open(f, encoding="utf-8") as h:
                m = json.load(h)
        except (OSError, ValueError):
            continue
        for x in (m.get("items") or []) if isinstance(m, dict) else []:
            cle = x.get("cle")
            fic = os.path.join(os.path.dirname(f), str(x.get("fichier") or "-"))
            if not cle or cle in vus or not os.path.isfile(fic):
                continue
            vus.add(cle)
            out.append(dict(x, present=True))
    return out


def gouts_genres(g):
    """Genres aimés : dict {genre: %} ou liste de paires [genre, %] (forme de gouts.db : profil.genres)."""
    if isinstance(g, dict):
        return g
    try:
        return {a: b for a, b in g or []}
    except (TypeError, ValueError):
        return {}


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def cles(x):
    """Identifiants d'un titre : « cle » du manifeste et « type:tmdb » (jamais l'id nu)."""
    t = x.get("tmdb_id", x.get("tmdb"))
    return {c for c in (x.get("cle"), "%s:%s" % (x.get("type"), t) if x.get("type") and t not in (None, "") else None) if c}


def est_le_film(x, film):
    a, b = cles(x), cles(film)
    if a and b:
        return bool(a & b)
    return bool(norm(film.get("titre"))) and norm(x.get("titre")) == norm(film.get("titre"))      # sans identifiant des deux côtés


def genres(x):
    return {norm(g) for g in x.get("genres") or [] if g}


def nombre_ok(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and not math.isnan(v)


def age_ok(x, age):
    """Bande adaptée au public ? Âge connu : comparé. Inconnu : prudence (genres sensibles réservés aux 16+, rien sous 10 ans).
    Âge du public inconnu : on raisonne comme pour AGE_PRUDENT ans."""
    if not nombre_ok(age):
        age = AGE_PRUDENT
    m = x.get("age_min")
    if nombre_ok(m):
        return m <= age
    if age >= 16:
        return True
    return age >= 10 and not (genres(x) & SENSIBLES)


def pertinence(x, film, ctx):
    """-> (score, raisons) : genre commun, saga, liste de suivi, goûts ; le score hebdomadaire ne sert que de départage léger."""
    s, r = 0.0, []
    commun = genres(x) & genres(film)
    if commun:
        s += 10 * len(commun)
        r.append("même genre : " + ", ".join(sorted(commun)))
    saga = film.get("saga")
    if saga is not None and x.get("saga") == saga:
        s += 25
        r.append("même saga")
    suivi = {("%s:%s" % (c.get("type"), c.get("tmdb")) if isinstance(c, dict) else str(c)) for c in ctx.get("liste_suivi") or []}   # ma-liste.json : {type, tmdb}
    if cles(x) & suivi:
        s += 15
        r.append("dans ta liste")
    g = gouts_genres((ctx.get("gouts") or {}).get("genres"))
    gout = sum(float(v) for k, v in g.items() if norm(k) in genres(x) and nombre_ok(v))
    if gout:
        s += min(20.0, gout * 0.2)
        r.append("dans tes goûts")
    sagas = (ctx.get("gouts") or {}).get("sagas")
    if x.get("saga") is not None and isinstance(sagas, (list, set, tuple)) and x["saga"] in sagas:
        s += 8
        r.append("saga que tu suis")
    sc = x.get("score")
    if nombre_ok(sc):
        s += min(5.0, max(0.0, sc) / 20.0)
    return s, r


def mode(x):
    return 0 if (x.get("hdr") or "SDR") == "SDR" else 1


def ident(x):
    return x.get("cle") or "%s:%s" % (x.get("type"), x.get("tmdb_id"))


def filtrer(liste, film, ctx):
    """-> (retenues, {cle: motif}). Mêmes filtres pour les candidates et pour le repli hebdomadaire."""
    recentes = {str(c) for c in ctx.get("recentes") or []}
    existe, ecartees, ok, vus = ctx.get("existe"), {}, [], set()
    for x in liste or []:
        motif = None
        try:
            present = x.get("present") is True or (callable(existe) and existe(x) is True)
        except Exception:  # noqa: BLE001
            present = False
        if not present or not x.get("chemin_smb"):
            motif = "absente de la station (ou présence non vérifiée)"
        elif est_le_film(x, film):
            motif = "c'est le film lancé"
        elif cles(x) & recentes:
            motif = "vue récemment"
        elif not age_ok(x, ctx.get("age_public")):
            motif = "pas adaptée à l'âge du public"
        elif ident(x) in vus:
            motif = "doublon"
        if motif:
            ecartees[ident(x)] = motif
            continue
        vus.add(ident(x))
        ok.append(x)
    return ok, ecartees


def choisir(film, candidats, contexte=None, nb=4, graine=None, adultes=None):
    ctx, film = contexte or {}, film or {}
    if not profil_mod().profil_adulte(film.get("profil"), adultes):
        return {"bandes": [], "repli": False, "raisons": {}, "ecartees": {}, "motif": "profil non adulte connu : pas de bande-annonce"}
    nb = int(nb) if nombre_ok(nb) else NB_DEFAUT
    nb = max(1, min(NB_MAX, nb))
    rng = random.Random(graine)
    ok, ecartees = filtrer(candidats, film, ctx)
    notes = {id(x): (lambda sr: (sr[0] + rng.uniform(0, 0.5), sr[1]))(pertinence(x, film, ctx)) for x in ok}
    rang = sorted(ok, key=lambda x: -notes[id(x)][0])
    assortis = [x for x in rang if notes[id(x)][1]]
    if not genres(film) and film.get("saga") is None:
        assortis = rang                       # film sans genre : liste, goûts et score départagent les candidates avant tout repli
    need = min(NB_MIN, nb)
    if len(assortis) < need:
        reste = [x for x in rang if x not in assortis]
        if assortis and len(assortis) + len(reste) >= need:
            assortis += reste[:need - len(assortis)]
        else:
            heb, ec2 = filtrer(ctx.get("hebdo"), film, ctx)
            if heb or not rang:
                return {"bandes": heb[:nb], "repli": True, "raisons": {}, "ecartees": dict(ecartees, **ec2)}
            assortis = rang                   # rien d'assorti ni de repli valable (film de genre sensible, par ex.) : les bandes valides plutôt que zéro
    pris = assortis[:nb]
    pris.sort(key=lambda x: (mode(x), notes[id(x)][0]))
    return {"bandes": pris, "repli": False, "raisons": {ident(x): notes[id(x)][1] or ["complète la séance"] for x in pris}, "ecartees": ecartees}
