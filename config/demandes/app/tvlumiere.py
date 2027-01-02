# -*- coding: utf-8 -*-
"""tvlumiere (atmos-tv-20270102) : « Lumière du film » et « sons dans la pièce » pour le panneau « Infos techniques » de la box (stdlib seule).
  GET /api/tv/lumiere-atmos?tmdb=<entier>          (jeton porteur DEMANDES_API_TOKEN, lecture seule)
     -> 404 {"erreur"} si rien n'est calculé ; sinon {lumiere: {...}|null, atmos: {...}|null}
        lumiere : {pointe_max, moyenne_film, duree_s, debut_s, pas_s (10), pointe[], moyenne[] (par tranche de 10 s, nits entiers ou null),
                   parts: [{t, moyenne, pointe} x 8], plus_claire: {t, pointe}}
        atmos   : {objets, duree_s, tranche_s}
  GET /api/tv/atmos?tmdb=<entier>&t=<entier>       -> {t0, par_seconde: [[actifs, hauts, gauche, droite, ecran, fond], ...]} pour la tranche de 30 s contenant t
Tout passe par lumiere_atmos_contrat.py (copie de scripts/qualite/, identique) : le film se désigne par son tmdb, jamais par un chemin ;
fichiers ouverts sans suivre de lien, tailles bornées, erreurs en 404 propre. Aucune écriture. Le profil Enfants est à la charge de l'add-on
(il n'appelle pas ces routes dans ce profil). Sorties : /data/qualite/lumiere-atmos (LUMIERE_ATMOS_RACINE pour les essais)."""
import json, os, urllib.parse

import lumiere_atmos_contrat as C

RACINE = os.environ.get("LUMIERE_ATMOS_RACINE", "/data/qualite/lumiere-atmos")
PAS = 10          # secondes par point envoyé à la box
PARTS = 8         # « par huitième du film »
HAUT, BAS = 150, 100   # x, y, z : 0 à 250 (x gauche->droite, y écran->fond, z sol->plafond)


def _nit(v):
    return None if v is None else int(round(v))


def _tranches(l, pas):
    """Regroupe les points de 1 s en points de `pas` s : pointe = max, moyenne = moyenne des valeurs lisibles (None si aucune)."""
    p, m = [], []
    for i in range(0, len(l["pointe"]), pas):
        a = [x for x in l["pointe"][i:i + pas] if x is not None]
        b = [x for x in l["moyenne"][i:i + pas] if x is not None]
        p.append(_nit(max(a)) if a else None)
        m.append(_nit(sum(b) / len(b)) if b else None)
    return p, m


def resume_lumiere(l):
    pas_src = float(l["pas_s"])
    debut = float(l.get("debut_s") or 0)
    pointe, moyenne = l["pointe"], l["moyenne"]
    pas = max(1, int(round(PAS / pas_src)))
    p, m = _tranches(l, pas)
    n = len(pointe)
    parts = []
    for k in range(PARTS if n >= PARTS else 0):
        a, b = k * n // PARTS, (k + 1) * n // PARTS
        xs = [x for x in pointe[a:b] if x is not None]
        ys = [x for x in moyenne[a:b] if x is not None]
        parts.append({"t": int(debut + a * pas_src), "moyenne": _nit(sum(ys) / len(ys)) if ys else None, "pointe": _nit(max(xs)) if xs else None})
    vus = [(x, i) for i, x in enumerate(pointe) if x is not None]
    haut = max(vus) if vus else None
    ys = [x for x in moyenne if x is not None]
    pm = l.get("pointe_max")
    mf = l.get("moyenne_film")
    return {"pointe_max": _nit(pm if C.nombre(pm) else (haut[0] if haut else None)),
            "moyenne_film": _nit(mf if C.nombre(mf) else (sum(ys) / len(ys) if ys else None)),
            "debut_s": debut, "duree_s": int(n * pas_src), "pas_s": pas * pas_src, "pointe": p, "moyenne": m, "parts": parts,
            "plus_claire": {"t": int(debut + haut[1] * pas_src), "pointe": _nit(haut[0])} if haut else None}


def resume(racine, tmdb):
    requete = {"type": "film", "tmdb": tmdb}
    code, l = C.lumiere(racine, requete)
    lum = resume_lumiere(l) if code == 200 else None
    code, t0 = C.atmos(racine, dict(requete, t="0"))
    atm = None
    if code == 200:
        _, e = C.trouver(racine, requete, "atmos")
        texte = C.lire_borne(os.path.join(racine, "atmos", e["id"], "index.json"), C.MAX_INDEX_FILM_O)
        try:
            a = json.loads(texte)
        except (TypeError, ValueError):
            a = {}
        if C.index_sons_valide(a):
            atm = {"objets": a["objets"], "duree_s": int(a["duree_s"]), "tranche_s": a["tranche_s"]}
    if lum is None and atm is None:
        return 404, {"erreur": "pas encore calculé pour ce film"}
    return 200, {"lumiere": lum, "atmos": atm}


def sons(racine, tmdb, t):
    """Par seconde de la tranche : [actifs, en hauteur, à gauche, à droite, vers l'écran, au fond] (dernier relevé de la seconde)."""
    code, d = C.atmos(racine, {"type": "film", "tmdb": tmdb, "t": t})
    if code != 200:
        return code, d
    import base64
    b = base64.b64decode(d["b64"])
    n, par_s = d["objets"], d["par_s"]
    taille = 3 * n
    releves = len(b) // taille
    par_seconde = []
    for s in range(releves // par_s):
        r = min(releves - 1, (s + 1) * par_s - 1)
        o = b[r * taille:(r + 1) * taille]
        v = [(o[i], o[i + 1], o[i + 2]) for i in range(0, taille, 3) if not (o[i] == o[i + 1] == o[i + 2] == 255)]
        par_seconde.append([len(v), sum(1 for x, y, z in v if z >= HAUT), sum(1 for x, y, z in v if x < BAS),
                            sum(1 for x, y, z in v if x > HAUT), sum(1 for x, y, z in v if y < BAS), sum(1 for x, y, z in v if y > HAUT)])
    return 200, {"t0": d["t0"], "par_seconde": par_seconde}


def route(h, meth, chemin):
    if meth != "GET" or chemin not in ("/api/tv/lumiere-atmos", "/api/tv/atmos"):
        return False
    if not h.autorise_api():
        h.envoyer(401, {"erreur": "non autorisé"}); return True
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query)
    autorises = {"tmdb"} | ({"t"} if chemin == "/api/tv/atmos" else set())
    if set(q) - autorises or any(len(v) != 1 for v in q.values()):
        h.envoyer(400, {"erreur": "paramètre refusé"}); return True
    tmdb = (q.get("tmdb") or [""])[0]
    if chemin == "/api/tv/atmos":
        code, d = sons(RACINE, tmdb, (q.get("t") or [""])[0]) if C.RX_TMDB.fullmatch(tmdb) else (400, {"erreur": "tmdb mal formé"})
    else:
        code, d = resume(RACINE, tmdb) if C.RX_TMDB.fullmatch(tmdb) else (400, {"erreur": "tmdb mal formé"})
    h.envoyer(code, d)
    return True
