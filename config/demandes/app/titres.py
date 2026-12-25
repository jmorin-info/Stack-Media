# -*- coding: utf-8 -*-
"""titres : un titre DÉJÀ chez soi est reconnu avant tout le reste (pwa-suite-20261224, lot Recherche ; stdlib seule).
Panne du 25/12 : « harry potter saison 1 » rendait un acteur prénommé Harry. La phrase, sans ses mots de service (« saison 1 », « s01e02 »,
« la série », « le film », « en 4K »), est comparée aux titres de la médiathèque (index de la nuit). Rien n'est cherché ailleurs.
  comprendre(texte) -> {titre, saison, episode, genre}
  trouver(texte, profil) -> {demande, items:[{type, tmdb, titre, annee, exact, saison?, episode?, phrase?}]} ou None (titre absent : la recherche habituelle suit)"""
import re, unicodedata

import accueil

SE = (r"\bs ?(\d{1,2}) ?(?:e|ep) ?(\d{1,3})\b", r"\b(\d{1,2})x(\d{1,3})\b", r"\b(?:saison|season) ?(\d{1,2})(?: (?:episode|ep|e) ?(\d{1,3}))?\b", r"\bs(\d{1,2})\b")
QUALITE = re.compile(r"\b(?:en )?(?:4k|uhd|hdr|1080p|2160p|vf|vo|vostfr)\b")
VERBE = re.compile(r"^(?:je (?:veux|voudrais) (?:voir|regarder) |voir |regarder |cherche |trouve |montre moi |montre |ouvre )")
SORTE = re.compile(r"^(?:la |une |le |un )?(series?|films?)\b ?|(?: la| le)? (series?|films?)$")
ARTICLE = re.compile(r"^(?:le|la|les|l|un|une|the|a) (?=\S)")


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def comprendre(texte):
    t, s, e, g = norm(texte), None, None, None
    for r in SE:
        m = re.search(r, t)
        if m:
            s, e, g = int(m.group(1)), int(m.group(2)) if m.lastindex and m.lastindex > 1 and m.group(2) else None, "tv"
            t = " ".join((t[:m.start()] + " " + t[m.end():]).split())
            t = re.sub(r"^(?:(?:je (?:veux|voudrais) )?(?:voir |regarder )?la )?(?:de |du |d |des )", "", t) if m.start() < 25 else t
            break
    t = VERBE.sub("", " ".join(QUALITE.sub(" ", t).split()))
    m = SORTE.search(t)
    if m and len(t) > len(m.group(0)):
        g = g or ("tv" if (m.group(1) or m.group(2)).startswith("serie") else "movie")
        t = (t[:m.start()] + t[m.end():]).strip()
    return {"titre": t, "saison": s, "episode": e, "genre": g}


def _connus():
    """[(noms normalisés, fiche)] de la médiathèque : titre affiché et titres d'origine."""
    noms = {}
    al = accueil.d_(accueil.d_(_index()).get("alias"))
    for a, ids in al.items():
        for i in ids if isinstance(ids, list) else []:
            noms.setdefault(i, set()).add(a)
    out = []
    for x in accueil.index_titres():
        c = re.fullmatch(r"(film|serie)-([1-9]\d{0,8})", str(x.get("cle") or ""))
        t = accueil.t_(x.get("titre"))
        if c and t:
            out.append((noms.get(x["cle"], set()) | {norm(t)}, norm(t), dict(x, _t="movie" if c.group(1) == "film" else "tv", _n=int(c.group(2)))))
    return out


def _index():
    try:
        import intelligence
        return intelligence.lire("recherche/index.json")
    except Exception:
        return {}


def _phrase_saison(cle, s, e):
    S = [x for x in accueil.l_(accueil.lire("fiches/%s.json" % cle).get("saisons")) if isinstance(x, dict)]
    x = next((x for x in S if x.get("s") == s), None)
    if not x:
        return "Saison %d pas encore connue ici" % s if S else ""
    n, p = int(accueil.n_(x.get("nb")) or 0), int(accueil.n_(x.get("presents")) or 0)
    ep = next((y for y in accueil.l_(x.get("episodes")) if isinstance(y, dict) and y.get("e") == e), None) if e else None
    if e:
        et = ep.get("etat") if ep else None
        return "Saison %d, épisode %d : %s" % (s, e, "introuvable dans cette saison" if not ep else "pas encore sorti" if et == "a_venir" else "chez toi" if et in ("au_niveau", "dessous") else "pas chez toi")
    return "Saison %d : %s" % (s, "pas chez toi" if not p else "complète chez toi" if p >= n else "%d épisode%s sur %d chez toi" % (p, "s" if p > 1 else "", n))


def trouver(texte, profil):
    c = comprendre(texte)
    t = c["titre"]
    if len(t) < 2:
        return None
    sans = ARTICLE.sub("", t)
    brut = norm(texte)
    ex, pr = [], []
    for noms, nom, x in _connus():
        if profil == "enfants" and x.get("enfants") is not True:
            continue
        if nom in (t, brut) or ARTICLE.sub("", nom) == sans:
            ex.append(x)
        elif t in noms or brut in noms:           # titre d'origine ou nom de saga
            (ex if not nom.startswith(t + " ") else pr).append(x)
        elif nom.startswith(t + " ") or ARTICLE.sub("", nom).startswith(sans + " "):
            pr.append(x)
    if not ex and (" " not in t or not pr):        # un seul mot ne suffit que s'il est le titre entier
        return None
    if c["saison"] is not None and not any(x["_t"] == "tv" for x in ex + pr):
        return None                                # la série demandée n'est pas chez soi
    g = c["genre"]
    ordre = lambda x: (bool(g) and x["_t"] != g, accueil.n_(x.get("annee")) or 9999)
    items = []
    for x, exact in [(x, True) for x in sorted(ex, key=ordre)] + [(x, False) for x in sorted(pr, key=ordre)]:
        d = {"type": x["_t"], "tmdb": x["_n"], "titre": x["titre"], "annee": x.get("annee"), "exact": exact}
        if x["_t"] == "tv" and c["saison"] is not None:
            d.update(ouvre_saison=c["saison"], phrase=_phrase_saison(x["cle"], c["saison"], c["episode"]))
            if c["episode"]:
                d["ouvre_episode"] = c["episode"]
        items.append(d)
    if g:
        items.sort(key=lambda d: d["type"] != g)
    return {"demande": c, "items": items[:12]}
