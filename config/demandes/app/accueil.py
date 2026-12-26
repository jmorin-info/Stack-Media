# -*- coding: utf-8 -*-
"""accueil : rayons de l'accueil de la page (pwa-suite-20261224, lot Accueil). LECTURE SEULE.
GET /w/accueil (identifiants web) -> {ok, enfants, reprendre[], nouveau{phrase, items[]}|null, rayons[{id, titre, raison, a_venir, items[]}],
                                      collections[{id, titre, img, ligne}], maj}
Sources, toutes sous /data/fonctions/, écrites par media-fonctions et lues de façon TOLÉRANTE (fichier absent, vide, abîmé ou d'un autre
type : le rayon manque, jamais une erreur) : reprises.json, nouveau.json, pour-toi.json, sagas.json, fiches/index.json.
Carte : {type movie|tv, tmdb, titre, annee, poster (image locale d'abord, repli : adresse d'origine), ligne, raison…}.
Profil Enfants : seulement des titres marqués « enfants » (index de la médiathèque), rayons Dessins animés, Séries, Films.
Autres modules : reprises(pid) sert aussi à la une (une.py)."""
import json, os, re, sys, threading, time

import images_loc

FONCTIONS = os.path.join(os.path.dirname(os.environ.get("DEMANDES_ETAT", "/data/etat.db")), "fonctions")
JOURS = ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche")
_MEMO, _V = {}, threading.Lock()


# ---------------------------------------------------------------- lecture tolérante [pur]
def d_(x):
    return x if isinstance(x, dict) else {}


def l_(x):
    return x if isinstance(x, list) else []


def t_(x):
    return x.strip() if isinstance(x, str) else ""


def n_(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) != float("inf") else None


def lire(nom):
    """Contenu (dict) d'un fichier des fonctions, relu quand il change ; {} s'il manque ou s'il n'est pas lisible."""
    f = os.path.join(FONCTIONS, nom)
    try:
        m = os.stat(f).st_mtime_ns
    except OSError:
        return {}
    with _V:
        c = _MEMO.get(nom)
        if c and c[0] == m:
            return c[1]
    try:
        with open(f, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError, RecursionError):
        d = {}
    d = d_(d)
    with _V:
        _MEMO[nom] = (m, d)
    return d


def genre_de(c):
    g = c.get("genre") or c.get("type")
    return "tv" if g in ("tv", "serie") else "movie" if g in ("movie", "film") else "tv" if t_(c.get("cle")).startswith("serie-") else "movie"


def tmdb_de(c):
    v = c.get("tmdb")
    if isinstance(v, bool):
        return 0
    try:
        return int(v)
    except (TypeError, ValueError):
        m = re.fullmatch(r"(?:film|serie)-(\d+)", t_(c.get("cle")))
        return int(m.group(1)) if m else 0


def affiche_de(c):
    loc = d_(c.get("affiche_locale"))
    u = images_loc.url(loc.get("grande")) or images_loc.url(loc.get("petite"))
    if u:
        return u
    for k in ("affiche_distante", "affiche"):
        if t_(c.get(k)).startswith("https://"):
            return t_(c.get(k))
    return ""


def carte(c):
    """-> carte de la page, ou None (pas un titre)."""
    c = d_(c)
    tm, ti = tmdb_de(c), t_(c.get("titre"))
    if not tm or not ti:
        return None
    a = n_(c.get("annee"))
    return {"type": genre_de(c), "tmdb": tm, "titre": ti, "annee": int(a) if a else None, "poster": affiche_de(c)}


def paysage(x):
    """Ajoute l'image en paysage locale et sa teinte à une carte."""
    im = images_loc.titre(x["type"], x["tmdb"])
    x["paysage"], x["teinte"] = im["paysage"], im["couleur"]
    return x


# ---------------------------------------------------------------- Reprendre
def se(txt):
    m = re.fullmatch(r"S(\d{1,3})E(\d{1,4})", t_(txt))
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def _masques(pid):
    """{(type, tmdb): jour AAAA-MM-JJ} des titres « Retirer de Reprendre » (vus.py)."""
    v = sys.modules.get("vus")
    try:
        return {(m["type"], int(m["tmdb"])): time.strftime("%Y-%m-%d", time.localtime(m["quand"])) for m in (v.masques(pid) if v else []) if m["ou"] == "reprendre"}
    except Exception:
        return {}


def reprises(pid, enfants=False):
    """Séances à reprendre et suites prêtes du profil (jamais « à jour » : il n'y a rien à lancer), la plus récente d'abord."""
    out, caches = [], _masques(pid)
    L, V = l_(d_(lire("reprises.json").get("profils")).get(pid)), sys.modules.get("vues")
    try:
        L = V.cartes(pid, L) if V else L      # pwa-verif-20261226 : gestes et séances depuis le calcul ; même règle que la fiche et la télécommande
    except Exception as ex:
        print("accueil (reprises) : %s" % type(ex).__name__, flush=True)
    for c in L:
        c = d_(c)
        if c.get("type") not in ("reprendre", "suite") or (enfants and c.get("enfants") is not True):
            continue
        x = carte(c)
        if not x:
            continue
        if caches.get((x["type"], x["tmdb"]), "") >= (t_(c.get("quand"))[:10] or "9"):      # retiré par le profil, pas relu depuis
            continue
        s, e = se(c.get("episode"))
        reste, pct = n_(c.get("reste_min")), n_(c.get("pct")) or 0
        bouts = ["S%d · É%d" % (s, e)] if s is not None else []
        if c["type"] == "reprendre" and reste:
            bouts.append("reste %d min" % reste if reste < 60 else "reste %d h %02d" % (reste // 60, reste % 60))
        elif n_(c.get("non_vus")):
            bouts.append("%d non vu%s" % (c["non_vus"], "s" * (c["non_vus"] > 1)))
        elif c.get("pret") is True:
            bouts.append("prêt")
        elif l_(c.get("manques")):
            bouts.append(t_(c["manques"][0]))
        x.update(s=s, e=e, pct=max(0, min(100, int(pct))) if c["type"] == "reprendre" else 0, reste=int(reste) if reste else None,
                 pret=c.get("pret") is True, suite=c["type"] == "suite", ligne=" · ".join(b for b in bouts if b), phrase=t_(c.get("phrase")),
                 non_vus=int(n_(c.get("non_vus")) or 0), quand=t_(c.get("quand"))[:10])
        out.append(paysage(x))
    return out


# ---------------------------------------------------------------- Nouveau chez toi
def jour_txt(t, maintenant):
    """Jour d'arrivée dit au moment où la page le lit (jamais « Hier » écrit la veille)."""
    a, b = time.localtime(t), time.localtime(maintenant)
    ecart = round((time.mktime((b.tm_year, b.tm_mon, b.tm_mday, 12, 0, 0, 0, 0, -1)) - time.mktime((a.tm_year, a.tm_mon, a.tm_mday, 12, 0, 0, 0, 0, -1))) / 86400)
    return "Aujourd'hui" if ecart <= 0 else "Hier" if ecart == 1 else JOURS[a.tm_wday] if ecart < 7 else "Il y a %d jours" % ecart


def ligne_arrivee(c):
    """« « Lost » : S04E14 arrivé. » -> « S4 · É14 » ; « … est arrivé en 4K Dolby Vision. » -> « 4K Dolby Vision »."""
    p = t_(c.get("phrase"))
    m = re.search(r"arrivée? en ([^.]+)\.?$", p)
    if m:
        return m.group(1)
    p = re.sub(r"^«.*»\s*:?\s*", "", p)
    p = re.sub(r"\s+(?:est\s+)?arrivée?s?\b\.?", "", p).strip(" .")
    p = re.sub(r"S0*(\d+)E0*(\d+)", r"S\1 · É\2", p)
    return (p[:1].upper() + p[1:]) if p else ("Film" if genre_de(c) == "movie" else "Série")


def nouveau(enfants=False, maintenant=None):
    maintenant = maintenant or time.time()
    bloc = d_(lire("nouveau.json").get("sept_jours"))
    items, vus, montees, plus_vieux, arrivees = [], set(), 0, None, 0
    for j in l_(bloc.get("jours")):
        j = d_(j)
        for c in l_(j.get("titres")):
            c = d_(c)
            if enfants and c.get("enfants") is not True:
                continue
            t = n_(c.get("quand")) or n_(j.get("date"))
            if not t or t < maintenant - 9 * 86400:      # fichier plus rafraîchi : rien de vieux présenté comme nouveau
                continue
            if c.get("quoi") == "montee":
                montees += 1
                continue
            x = carte(c)
            if not x:
                continue
            arrivees += 1                                 # lot Cohérence (2.6) : même compte que Sorties (chaque saison ou lot d'épisodes est une arrivée)
            if (x["type"], x["tmdb"]) in vus:
                continue
            vus.add((x["type"], x["tmdb"]))
            x.update(jour=jour_txt(t, maintenant), ligne=ligne_arrivee(c))
            plus_vieux = min(plus_vieux or t, t)
            items.append(x)
    if not items:
        return None
    n = len(items)
    ph = "%d arrivée%s cette semaine" % (arrivees, "s" if arrivees > 1 else "")
    if n < arrivees:
        ph += " (%d titre%s)" % (n, "s" if n > 1 else "")
    if montees:
        ph += ", et %d titre%s en meilleure qualité" % (montees, "s" if montees > 1 else "")
    return {"phrase": ph + ".", "n": n, "arrivees": arrivees, "montees": montees, "items": items[:40]}


# ---------------------------------------------------------------- Pour toi (rayons nommés, avec leur raison)
def pour_toi(pid):
    out, g_ = [], sys.modules.get("gestes")
    non = g_.titres_ecartes(pid) if g_ else set()      # lot Goûts : un titre écarté n'est jamais reproposé, sans attendre le calcul de la station
    for r in l_(d_(d_(lire("pour-toi.json").get("profils")).get(pid)).get("rayons")):
        r = d_(r)
        ti, ra, venir = t_(r.get("titre")), t_(r.get("raison")), r.get("a_venir") is True
        if not ti or not ra:                             # un rayon sans raison n'est pas affiché
            continue
        its = []
        for c in l_(r.get("titres")):
            x = carte(c)
            if not x or (x["type"], x["tmdb"]) in non:
                continue
            x["raison"] = t_(d_(c).get("raison"))
            if venir or c.get("a_venir") is True:        # pas chez toi : la page ne propose jamais de le lire
                x.update(a_venir=True, ligne=t_(c.get("quand")), suivi=c.get("dans_radarr") is True)
            else:
                du = n_(c.get("duree_min"))
                x["ligne"] = "%d h %02d" % (du // 60, du % 60) if du and du >= 60 else "%d min" % du if du else ""
            its.append(x)
        if its:
            out.append({"id": re.sub(r"[^a-z0-9-]", "", t_(r.get("id")).lower())[:60] or "rayon-%d" % len(out), "titre": ti, "raison": ra,
                        "a_venir": venir, "items": its[:12]})
    return out[:7]


# ---------------------------------------------------------------- Collections
def collections(pid, connues=None, enfants=False):
    """Sagas possédées : celles que tu as commencées, puis celles dont un film est annoncé à une date, puis les plus grandes.
    connues : identifiants que l'écran Collections sait ouvrir (None : inconnu, tout passe)."""
    L = []
    for s in l_(lire("sagas.json").get("sagas")):
        s = d_(s)
        ident, nom = t_(s.get("id")), t_(s.get("nom"))
        nb = n_(s.get("possedes")) or 0
        if not ident or not nom or nb < 2 or (enfants and s.get("enfants") is not True) or (connues is not None and ident not in connues):
            continue
        pr, an = d_(d_(s.get("profils")).get(pid)), d_(s.get("annonce"))
        vus, prochain, date = n_(pr.get("vus")) or 0, tmdb_de({"tmdb": pr.get("prochain")}), n_(an.get("t"))
        if vus and prochain:
            rang, ligne = 0, t_(pr.get("phrase"))
        elif date and t_(an.get("phrase")):
            rang, ligne = 1, re.split(r", en vidéo ", t_(an.get("phrase")))[0].rstrip(". ") + "."     # carte étroite : la date vidéo est sur la fiche et dans Sorties
        else:
            rang, ligne = 2, t_(s.get("resume"))
        tm = prochain if rang == 0 else 0
        im = images_loc.titre("movie", tm) if tm else {"paysage": "", "couleur": ""}
        if not im["paysage"]:
            im = images_loc.titre("movie", tmdb_de({"tmdb": s.get("affiche_tmdb")}) or 0)
        L.append((rang, date if rang == 1 else -nb, nom.lower(), {"id": ident, "titre": nom, "n": int(nb), "paysage": im["paysage"], "teinte": im["couleur"],
                                                                  "poster": affiche_de(s), "ligne": ligne, "annonce": rang == 1}))
    L.sort(key=lambda x: x[:3])
    return [x[3] for x in L[:14]]


# ---------------------------------------------------------------- profil Enfants : trois rayons
def index_titres():
    return [x for x in l_(lire("fiches/index.json").get("titres")) if isinstance(x, dict)]


def rayons_enfants(pid, maintenant=None):
    """Dessins animés, Séries, Films : jamais vus d'abord, puis les mieux notés connus, ordre changé chaque jour (stable dans la journée)."""
    import hashlib
    jour = time.strftime("%Y%m%d", time.localtime(maintenant or time.time()))
    aimes = {}
    for r in l_(d_(d_(lire("pour-toi.json").get("profils")).get("enfants")).get("rayons")):
        for i, c in enumerate(l_(d_(r).get("titres"))):
            aimes.setdefault(t_(d_(c).get("cle")), i)
    G = {"dessins": [], "series": [], "films": []}
    for c in index_titres():
        if c.get("enfants") is not True:
            continue
        x = carte(c)
        if not x:
            continue
        x["poster"] = images_loc.url(c.get("affiche")) or x["poster"]
        du, cle = n_(c.get("duree_min")), t_(c.get("cle"))
        x["duree"] = ("%d h %02d" % (du // 60, du % 60) if du >= 60 else "%d min" % du) if du else ""
        g = "series" if x["type"] == "tv" else "dessins" if c.get("sorte") in ("animation", "anime") else "films"
        G[g].append(((d_(c.get("vu")).get(pid) is True, 0 if cle in aimes else 1, hashlib.md5((jour + cle).encode()).hexdigest()), x))
    noms = {"dessins": ("Dessins animés", "films"), "series": ("Séries", "series"), "films": ("Films", "films")}
    return [{"id": "enf-" + g, "titre": noms[g][0], "raison": "", "tout": noms[g][1], "genre": "Animation" if g == "dessins" else "", "items": [x for _, x in sorted(L, key=lambda y: y[0])[:18]]}
            for g, L in G.items() if L]


# ---------------------------------------------------------------- route
def _connues():
    c = sys.modules.get("collec")
    try:
        L = l_(d_(c.donnees()).get("collections")) if c else None
        return {t_(d_(x).get("id")) for x in L} if L else None
    except Exception:
        return None


def rayons(pid, enfants):
    def sur(f, defaut):
        try:
            return f()
        except Exception as e:                           # un rayon en échec n'emporte jamais les autres
            print("accueil : rayon illisible (%s)" % type(e).__name__, flush=True)
            return defaut
    v = {"ok": True, "enfants": enfants, "maj": n_(lire("reprises.json").get("maj")), "reprendre": sur(lambda: reprises(pid, enfants), []),
         "nouveau": None, "rayons": [], "collections": []}
    if enfants:
        v["rayons"] = sur(lambda: rayons_enfants(pid), [])
    else:
        g_ = sys.modules.get("gestes")
        v.update(nouveau=sur(nouveau, None), rayons=sur(lambda: pour_toi(pid), []), collections=sur(lambda: collections(pid, _connues()), []))
    return v


def route(h, meth, chemin):
    if chemin != "/w/accueil" or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    import urllib.parse as u
    f_ = sys.modules.get("foyer")
    pid, enf = "parent", False
    try:
        pid = t_(f_.qui() if f_ else "") or "parent"
        enf = h.profil_impose() == "enfants" or dict(u.parse_qsl(u.urlsplit(h.path).query)).get("profil") == "enfants" or bool(f_ and f_.enfant(pid))
    except Exception:
        pass
    if enf and pid == "parent":
        pid = "enfants"
    h.envoyer(200, rayons(pid, enf))
    return True
