# -*- coding: utf-8 -*-
"""sante : « Santé de la médiathèque » dans le Bilan (pwa-suite-20261224, lot Épisode et santé). LECTURE SEULE.
GET /w/sante (identifiants web) -> {ok, pret, maj, lignes[{id, titre, etat bon|a_voir|inconnu, phrase, part 0-1|null, libelle, tendance}],
  films{total, image[{libelle, n, part}], son[]}|null, episodes{…}|null, semaine[phrases], tendance[phrases]}
Source : /data/fonctions/sante.json (écrit par la station), relu quand il change (accueil.lire). Lecture TOLÉRANTE : fichier absent, vide,
abîmé ou d'un autre type -> {ok: true, pret: false, message}, un champ illisible manque, jamais une erreur.
Profil Enfants : rien (filtre_enfants.VIDES, et l'onglet Bilan n'existe pas). Page : sante.js.
pwa-suite-20261224, lot Santé 2 (26/12) : lignes[].detail (bool) ; GET /w/sante?detail=films|series|langues -> {ok, pret, quoi, …} : le détail
d'une carte (ce qui manque à chaque film, SD/720p/HD et origine par série, titres non conformes à la règle des langues avec la raison), lu
dans le même fichier. Même chemin, donc même garde Enfants (VIDES) ; lecture seule, aucune action proposée."""
import re, urllib.parse

from accueil import d_, l_, lire, n_, t_

FICHIER = "sante.json"
MESSAGE = "Pas encore de relevé."


def _borne(x, haut):
    x = n_(x)
    return None if x is None else max(0, min(haut, x))


def _nombres(s):
    """« 2747 sur 4274 », « 2 343 Go » : milliers séparés, espaces insécables (une année n'est pas touchée)."""
    mille = lambda m: "{:,}".format(int(m.group(0))).replace(",", "\u202f")
    s = re.sub(r"\d{4,7}(?= sur \d)|(?<=\d sur )\d{4,7}", mille, s)
    s = re.sub(r"(?<=\d) (?=\d{3}(?!\d))", "\u202f", s)
    return re.sub(r"(?<=\d) (?=%|Go\b|To\b)|(?<=\S) (?=[:;?!»])|(?<=«) ", "\u00a0", s)


def _phrases(x):
    return [_nombres(t_(p)) for p in l_(d_(x).get("phrases")) if t_(p)][:12]


def _repartition(x):
    out = []
    for r in l_(x)[:12]:
        r = d_(r)
        n, part = n_(r.get("n")), _borne(r.get("part"), 100)
        if t_(r.get("libelle")) and n is not None and n > 0 and part is not None:
            out.append({"libelle": t_(r["libelle"]), "n": int(n), "part": part})
    return out


def _groupe(x):
    x = d_(x)
    image, son, total = _repartition(x.get("image")), _repartition(x.get("son")), n_(x.get("total"))
    return {"total": int(total) if total else sum(r["n"] for r in image or son), "image": image, "son": son} if image or son else None


def vue():
    d = lire(FICHIER)
    lignes = []
    for x in l_(d.get("lignes"))[:12]:
        x = d_(x)
        if t_(x.get("titre")) and t_(x.get("phrase")):
            etat = t_(x.get("etat"))
            lignes.append({"id": t_(x.get("id")), "titre": t_(x["titre"]), "etat": etat if etat in ("bon", "a_voir") else "inconnu", "phrase": _nombres(t_(x["phrase"])),
                           "part": _borne(x.get("part"), 1), "libelle": t_(x.get("part_libelle")), "tendance": _nombres(t_(d_(x.get("tendance")).get("phrase"))),
                           "detail": x.get("detail") is True and t_(x.get("id")) in DETAILS and bool(d_(d_(d.get("detail")).get(t_(x.get("id")))))})
    films, episodes = _groupe(d.get("films")), _groupe(d.get("episodes"))
    if not (lignes or films or episodes):
        return {"ok": True, "pret": False, "lignes": [], "message": MESSAGE}
    return {"ok": True, "pret": True, "maj": n_(d.get("maj")), "lignes": lignes, "films": films, "episodes": episodes,
            "semaine": _phrases(d.get("semaine")), "tendance": _phrases(d.get("tendance"))}


# ---------------------------------------------------------------- détail d'une carte (lot Santé 2)
DETAILS = ("films", "series", "langues")
SANS_DETAIL = "Détail pas encore relevé."
GROUPES = ("hd", "inconnue", "sd", "ok")


def _ent(x, haut=10 ** 6):
    x = n_(x)
    return int(max(0, min(haut, x))) if x is not None else 0


def _tmdb(x):
    x = n_(x)
    return int(x) if x is not None and 0 < x < 10 ** 9 and x == int(x) else None


def _annee(x):
    x = n_(x)
    return int(x) if x is not None and 1880 <= x <= 2100 else None


def _films(l):
    out = []
    for x in l_(l)[:3000]:
        x = d_(x)
        if t_(x.get("titre")) and _tmdb(x.get("tmdb")):
            out.append({"tmdb": _tmdb(x["tmdb"]), "titre": t_(x["titre"]), "annee": _annee(x.get("annee")), "qualite": t_(x.get("qualite")),
                        "manque": [t_(m) for m in l_(x.get("manque"))[:6] if t_(m)], "file": x.get("file") is True})
    return out


def _series(l):
    out = []
    for x in l_(l)[:500]:
        x = d_(x)
        if not t_(x.get("titre")):
            continue
        g = t_(x.get("groupe"))
        out.append(dict({k: _ent(x.get(k)) for k in ("sd", "p720", "hd", "k4", "ameliorables", "sd_origine", "inconnue")},
                        tmdb=_tmdb(x.get("tmdb")), titre=t_(x["titre"]), annee=_annee(x.get("annee")), groupe=g if g in GROUPES else "ok",
                        phrase=_nombres(t_(x.get("phrase")))))
    return out


def _langues(d):
    films = []
    for x in l_(d.get("films"))[:3000]:
        x = d_(x)
        if t_(x.get("titre")) and _tmdb(x.get("tmdb")):
            films.append({"tmdb": _tmdb(x["tmdb"]), "titre": t_(x["titre"]), "annee": _annee(x.get("annee")), "raison": t_(x.get("raison")),
                          "ameliorable": x.get("ameliorable") is not False})
    series = []
    for x in l_(d.get("series"))[:500]:
        x = d_(x)
        if t_(x.get("titre")) and _ent(x.get("n")):
            series.append({"tmdb": _tmdb(x.get("tmdb")), "titre": t_(x["titre"]), "annee": _annee(x.get("annee")), "n": _ent(x.get("n")),
                           "sur": max(_ent(x.get("sur")), _ent(x.get("n"))), "raison": _nombres(t_(x.get("raison"))), "ameliorable": x.get("ameliorable") is not False})
    c = d_(d.get("causes"))
    causes = {k: [_nombres(t_(d_(y).get("phrase"))) for y in l_(c.get(k))[:6] if t_(d_(y).get("phrase"))] for k in ("films", "episodes")}
    return films, series, causes


def detail(quoi):
    d = lire(FICHIER)
    x = d_(d_(d.get("detail")).get(quoi))
    r = {"ok": True, "pret": True, "quoi": quoi, "maj": n_(d.get("maj"))}
    if quoi == "films":
        r.update(films=_films(x.get("films")), **{k: _ent(x.get(k)) for k in ("complets", "total", "pas_4k", "son", "file")})
        vide = not (r["films"] or r["complets"])
    elif quoi == "series":
        r.update(series=_series(x.get("series")))
        vide = not r["series"]
    else:
        f, s, c = _langues(x)
        r.update(films=f, series=s, causes=c)
        vide = not x
    return {"ok": True, "pret": False, "quoi": quoi, "message": SANS_DETAIL} if vide else r


def route(h, meth, chemin):
    if chemin != "/w/sante" or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(getattr(h, "path", "") or "").query, keep_blank_values=True).get("detail")
    if q is not None:
        if q[0] not in DETAILS:
            h.envoyer(400, {"ok": False, "message": "Détail inconnu."})
            return True
        try:
            r = detail(q[0])
        except Exception:
            r = {"ok": True, "pret": False, "quoi": q[0], "message": SANS_DETAIL}
        h.envoyer(200, r)
        return True
    try:
        r = vue()
    except Exception:
        r = {"ok": True, "pret": False, "lignes": [], "message": MESSAGE}
    h.envoyer(200, r)
    return True
