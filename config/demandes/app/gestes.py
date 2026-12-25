# -*- coding: utf-8 -*-
"""gestes : « Pas pour moi », côté page (pwa-suite-20261224, lot Goûts ; stdlib seule).
Contrat : plan/ia-autour-20261225/GOUTS.md. La page LIT les fiches de la station et n'écrit que des gestes, un fichier par
geste (jamais effacé ni modifié ensuite). Elle applique aussi à l'affichage ses gestes les plus récents, sans attendre le calcul de la station.
  GET  /w/gouts                        -> {ok, phrase, ecartes[], voulus[]} (chaque ligne : sorte, valeur|cle, nom, phrase)
  GET  /w/gouts/sujets?type=&tmdb=     -> {ok, titre:{cle, etat}, genres[{valeur, etat}], personnes[{valeur, etat}]} ; etat : "", ecarte, voulu
  POST /w/gouts/geste                  {sorte, valeur|cle, geste: pas_pour_moi|plus_comme_ca|annuler, raison?, nom?}
Un titre écarté sort aussi des suggestions (même masque que « Pas intéressé ») ; rien n'est supprimé de la médiathèque."""
import json, os, re, secrets, sys, time, urllib.parse

import images_loc

RACINE = os.path.dirname(os.environ.get("DEMANDES_ETAT", "/data/etat.db"))
GOUTS = os.path.join(RACINE, "intelligence", "gouts")
PROFIL_OK = re.compile(r"[a-z][a-z0-9-]{1,23}")
CLE_OK = re.compile(r"(film|serie)-[1-9]\d{0,8}")
GENRES = ("Action", "Aventure", "Animation", "Comédie", "Crime", "Documentaire", "Drame", "Familial", "Fantastique", "Histoire", "Horreur", "Musique", "Mystère", "Romance",
          "Science-Fiction", "Thriller", "Guerre", "Western")
SORTES = {"genre": "genres", "personne": "personnes", "titre": "titres"}
GESTES = ("pas_pour_moi", "plus_comme_ca", "annuler")
MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")


def d_(x):
    return x if isinstance(x, dict) else {}


def l_(x):
    return x if isinstance(x, list) else []


def t_(x):
    return x.strip() if isinstance(x, str) else ""


def n_(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and 0 < x < 1e11 else 0


def lire(*ch):
    try:
        with open(os.path.join(*ch), encoding="utf-8") as f:
            return d_(json.load(f))
    except (OSError, ValueError, RecursionError):
        return {}


def ecrire(dossier, nom, d):
    dossier = os.path.join(dossier, "decisions")
    os.makedirs(dossier, exist_ok=True)
    ch = os.path.join(dossier, "%d-%s-%s" % (int(time.time() * 1000), re.sub(r"[^a-z0-9-]", "", nom.lower())[:60], secrets.token_hex(3)))
    with open(ch + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(ch + ".tmp", ch + ".json")


def recents(dossier, profil, depuis=0):
    """Gestes du profil déposés depuis cet instant, du plus ancien au plus récent."""
    dossier, out = os.path.join(dossier, "decisions"), []
    try:
        noms = sorted(n for n in os.listdir(dossier) if n.endswith(".json"))
    except OSError:
        return []
    for n in noms:
        try:
            if os.stat(os.path.join(dossier, n)).st_mtime < depuis - 5:
                continue
        except OSError:
            continue
        g = lire(dossier, n)
        if g.get("profil") == profil and n_(g.get("quand")):
            out.append((g["quand"], n, g))
    return [g for _, _, g in sorted(out, key=lambda x: x[:2])]


# ---------------------------------------------------------------- goûts
def _id(sorte, x):
    return t_(x.get("cle")) if sorte == "titre" else t_(x.get("valeur")).casefold()


def fiche(profil):
    """Fiche des goûts du profil (forme du contrat : genres, personnes, titres > ecartes, voulus), gestes tout récents compris."""
    f = lire(GOUTS, profil + ".json")
    v = {p: {e: [x for x in l_(d_(f.get(p)).get(e)) if isinstance(x, dict) and _id(s, x)] for e in ("ecartes", "voulus")} for s, p in SORTES.items()}
    for g in recents(GOUTS, profil, n_(f.get("genere"))):
        s, ge = g.get("sorte"), g.get("geste")
        if s not in SORTES or ge not in GESTES or not _id(s, g):
            continue
        for e in ("ecartes", "voulus"):
            v[SORTES[s]][e] = [x for x in v[SORTES[s]][e] if _id(s, x) != _id(s, g)]
        if ge != "annuler":
            j = time.localtime(g["quand"])
            v[SORTES[s]]["ecartes" if ge == "pas_pour_moi" else "voulus"].insert(0, {
                "valeur": t_(g.get("valeur")), "cle": t_(g.get("cle")), "nom": t_(g.get("nom")) or t_(g.get("valeur")) or t_(g.get("cle")), "quand": g["quand"], "geste": ge,
                "phrase": "Tu as dit : %s, le %s %s" % ("pas pour moi" if ge == "pas_pour_moi" else "plus comme ça", "1er" if j.tm_mday == 1 else j.tm_mday, MOIS[j.tm_mon - 1])})
    return v


def titres_ecartes(profil):
    """{(movie|tv, tmdb)} écartés par le profil ; jamais d'erreur."""
    try:
        return {("movie" if c.startswith("film-") else "tv", int(c.split("-")[1])) for x in fiche(profil)["titres"]["ecartes"] for c in [t_(x.get("cle"))] if CLE_OK.fullmatch(c)}
    except Exception:
        return set()


def _catalogue():
    a = sys.modules.get("assistant")
    try:
        return d_(a.catalogue_criteres() if a else None)
    except Exception:
        return {}


def _titre(cle):
    x = next((x for x in l_(_catalogue().get("items")) if x.get("cle") == cle), None)
    return t_(d_(x).get("titre"))


def liste(profil):
    f, v = fiche(profil), {"ok": True, "ecartes": [], "voulus": []}
    for e in ("ecartes", "voulus"):
        for s, p in SORTES.items():
            for x in f[p][e]:
                c = t_(x.get("cle")) if s == "titre" else ""
                if s == "titre" and not CLE_OK.fullmatch(c):
                    continue
                nom = t_(x.get("titre")) or t_(x.get("nom")) or t_(x.get("valeur"))
                if c and (not nom or nom == c):
                    nom = _titre(c) or "Un titre"
                g = "movie" if c.startswith("film-") else "tv"
                v[e].append({"sorte": s, "valeur": t_(x.get("valeur")), "cle": c, "nom": nom, "phrase": t_(x.get("phrase")), "quand": int(n_(x.get("quand"))),
                             "type": g if c else "", "tmdb": int(c.split("-")[1]) if c else 0, "affiche": images_loc.affiche(g, int(c.split("-")[1]), grande=False) if c else ""})
        v[e].sort(key=lambda x: -x["quand"])
    return v


def sujets(profil, genre, tmdb):
    """Ce qu'on peut écarter ou vouloir à partir d'un titre : lui, ses genres, sa réalisation et ses premiers rôles (catalogue de la station)."""
    cle = "%s-%d" % ("film" if genre == "movie" else "serie", tmdb)
    f, cat = fiche(profil), _catalogue()
    def etat(s, i):
        return next((n for e, n in (("ecartes", "ecarte"), ("voulus", "voulu")) if any(_id(s, x) == i for x in f[SORTES[s]][e])), "")
    it = next((x for x in l_(cat.get("items")) if d_(x).get("cle") == cle), {})
    lex = d_(cat.get("lexique"))
    noms = [k for k, v in d_(lex.get("personnes")).items() if isinstance(v, list) and cle in v]
    roles, aff = d_(lex.get("roles")), d_(lex.get("affichage"))
    noms = [k for k in noms if t_(aff.get(k))]           # les alias sans nom d'affichage ne sont pas proposés
    noms.sort(key=lambda k: roles.get(k) != "realisateur")
    return {"ok": True, "titre": {"cle": cle, "etat": etat("titre", cle)}, "genres": [{"valeur": g, "etat": etat("genre", g.casefold())} for g in l_(it.get("genres")) if g in GENRES][:4],
            "personnes": [{"valeur": aff[k], "etat": etat("personne", aff[k].casefold())} for k in noms[:4]]}


def _masquer(profil, cle, retirer, titre=""):
    """Même masque que « Pas intéressé » : les suggestions de la page l'écartent tout de suite."""
    v = sys.modules.get("vus")
    try:
        if v:
            v.masquer(profil, "suggestions", "movie" if cle.startswith("film-") else "tv", int(cle.split("-")[1]), titre, retirer)
        p = sys.modules.get("portail")
        if p:
            p._MEMO.clear()
    except Exception as e:
        print("gestes : masque des suggestions (%s)" % type(e).__name__, flush=True)


def noter(profil, c, masque=True):
    """Écrit un geste de goût. -> message affichable, ou None si la demande n'est pas valide."""
    s, ge = c.get("sorte"), c.get("geste")
    if s not in SORTES or ge not in GESTES:
        return None
    g = {"quand": int(time.time()), "profil": profil, "sorte": s, "geste": ge}
    nom = re.sub(r"[\x00-\x1f<>]", "", t_(c.get("nom")))[:120]
    if s == "titre":
        if not CLE_OK.fullmatch(t_(c.get("cle"))):
            return None
        g["cle"] = t_(c["cle"])
        nom = nom or _titre(g["cle"]) or "Ce titre"
        g["nom"] = nom
    else:
        val = re.sub(r"[\x00-\x1f<>]", "", t_(c.get("valeur")))[:80]
        val = next((x for x in GENRES if x.casefold() == val.casefold()), "") if s == "genre" else val
        if len(val) < 2:
            return None
        g["valeur"] = nom = val
    if t_(c.get("raison")):
        g["raison"] = re.sub(r"[\x00-\x1f]", " ", t_(c["raison"]))[:200]
    ecrire(GOUTS, "%s-%s-%s" % (profil, s, g.get("cle") or "choix"), g)
    if s == "titre" and masque:
        _masquer(profil, g["cle"], ge != "pas_pour_moi", nom)
    if ge == "annuler":
        return "« %s » : choix annulé." % nom
    if ge == "plus_comme_ca":
        return "« %s » : noté, tu en veux plus." % nom
    return "« %s » ne te sera plus proposé." % nom if s == "titre" else "« %s » passera après le reste." % nom


# ---------------------------------------------------------------- routes
def _qui(h):
    f_ = sys.modules.get("foyer")
    p = t_(f_.qui() if f_ else "") or "parent"
    enf = h.profil_impose() == "enfants" or bool(f_ and f_.enfant(p))
    return (p if PROFIL_OK.fullmatch(p) else "parent"), enf


def route(h, meth, chemin):
    if chemin not in ("/w/gouts", "/w/gouts/sujets", "/w/gouts/geste") or (meth == "POST") != chemin.endswith("/geste") or meth not in ("GET", "POST"):
        return False
    if not h.exiger_web():
        return True
    p, enf = _qui(h)
    if meth == "GET":
        if enf:
            h.envoyer(200, {"ok": True, "ecartes": [], "voulus": []})
            return True
        if chemin == "/w/gouts":
            h.envoyer(200, liste(p))
            return True
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(h.path).query))
        bon = q.get("type") in ("movie", "tv") and re.fullmatch(r"[1-9]\d{0,8}", q.get("tmdb", ""))
        h.envoyer(200 if bon else 400, sujets(p, q["type"], int(q["tmdb"])) if bon else {"ok": False, "message": "Cette demande n'a pas été comprise."})
        return True
    if not (h.headers.get("X-Requested-With") == "demandes" and "json" in (h.headers.get("Content-Type") or "") and h.origine_ok()):
        h.envoyer(403, {"ok": False, "message": "Cette demande n'a pas été comprise."})
        return True
    c = d_(h.corps_json())
    if enf:
        h.envoyer(403, {"ok": False, "message": "Ce réglage se fait depuis un profil adulte."})
        return True
    if h.headers.get("X-Essai-Navigateur") == "1":
        h.envoyer(200, {"ok": True, "simule": True, "message": "Essai : rien n'est enregistré."})
        return True
    try:
        m = noter(p, c)
    except OSError:
        h.envoyer(200, {"ok": False, "message": "Pas enregistré pour l'instant. Réessaie dans un moment."})
        return True
    h.envoyer(200 if m else 400, {"ok": bool(m), "message": m or "Cette demande n'a pas été comprise."})
    return True
