#!/usr/bin/env python3
"""collections-calcul.py : collections intelligentes de la médiathèque (collections-20261219, demande de jmorin).

Calcul AUTOMATIQUE, sans IA générative, à partir des données déjà présentes sur la station :
  - Radarr (lecture locale) : titres FR, années, durées (fichier réel sinon TMDb), genres et mots-clés TMDb, sagas (collections),
    classification, qualité du fichier, pistes audio ; distribution (GET /credit, lecture locale de la base de Radarr, gardée en cache,
    au plus CREDITS_MAX films par passage) ;
  - qualité RÉELLE : profil Dolby Vision lu dans le fichier (config/qualite/etat.db, table sonde, lecture seule) ;
  - état vu : LA fonction « vus » commune (scripts/fonctions/fonctions_commun.py : télé, journal, marquages, notes) ;
  - films primés : Wikidata (données ouvertes CC0, requête SPARQL générique, aucune donnée personnelle), une requête par semaine
    au plus, mise en cache (collections/primes.json). Oscar du meilleur film (Q102427) et Palme d'or (Q179808), identifiant TMDb P4947.
Aucun indexeur, aucune requête TMDb directe (les mots-clés et la distribution viennent de Radarr), aucune écriture dans Radarr/Sonarr/Kodi.

Sortie : config/demandes/data/collections/collections.json (écriture atomique, propriétaire media), lu par media-demandes (collec.py) :
page 8480 (onglet Collections) et GET /api/collections (jeton) pour les rangées Kodi.

usage : python3 -I collections-calcul.py --simuler    calcule et affiche le résumé, n'écrit rien (ni cache)
        python3 -I collections-calcul.py --appliquer  calcule et écrit (minuteur media-collections.timer, toutes les heures)
        python3 -I collections-calcul.py --retour     arrête le minuteur et met de côté collections.json (la page affiche « pas encore calculé »)
"""
import datetime, json, os, re, sqlite3, sys, tempfile, time, unicodedata, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

PILE = "/srv/media-stack"
DATA = PILE + "/config/demandes/data"
DOSSIER = DATA + "/collections"
SORTIE = DOSSIER + "/collections.json"
CREDITS = DOSSIER + "/credits.json"
PRIMES = DOSSIER + "/primes.json"
QUALITE_DB = PILE + "/config/qualite/etat.db"
CREDITS_MAX = int(os.environ.get("COLLECTIONS_CREDITS_MAX", "250"))
MEDIA_UID, MEDIA_GID = 985, 966
MAX_ITEMS = 60
UA = "media-collections/1.0 (usage domestique ; requete hebdomadaire)"

# coherence-20261225 : une seule source pour les genres, les noms de sagas, l'état vu et la marque « enfants » : scripts/fonctions/
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonctions"))
import donnees  # noqa: E402
import fonctions_commun as FC  # noqa: E402
LANGUES = {"english": "en", "french": "fr", "japanese": "ja", "korean": "ko", "german": "de", "spanish": "es", "italian": "it",
           "chinese": "zh", "mandarin": "zh", "cantonese": "zh", "danish": "da", "swedish": "sv", "norwegian": "no", "russian": "ru",
           "portuguese": "pt", "hindi": "hi", "dutch": "nl", "polish": "pl", "turkish": "tr", "thai": "th"}

# Ambiances : genres TMDb (noms anglais de Radarr) + mots-clés TMDb (anglais). Règles fixes, lisibles, sans apprentissage.
AMBIANCES = [
    ("frissons", "Frissons", "Horreur et suspense pour les soirées sans dormir", {"Horror"}, {"slasher", "haunted house", "supernatural", "serial killer", "possession", "demon", "ghost", "zombie", "found footage"}, {"Family", "Animation"}),
    ("cerveau", "Ça retourne le cerveau", "Temps, rêves, réalités parallèles et retournements", set(), {"time travel", "dream", "plot twist", "twist ending", "nonlinear timeline", "time loop", "parallel world", "alternate reality", "multiple timelines", "mind-bending", "simulated reality", "virtual reality", "memory", "amnesia", "artificial intelligence (a.i.)", "artificial intelligence"}, {"Family"}),
    ("spectacle", "Grand spectacle", "Action, aventure et effets à voir sur le grand écran", {"Action", "Adventure", "Science Fiction"}, {"superhero", "epic", "battle", "giant monster", "disaster", "spaceship", "explosion", "space battle", "kaiju", "based on comic"}, set()),
    ("espace", "Voyage dans l'espace", "Astronautes, vaisseaux et planètes lointaines", set(), {"space", "outer space", "astronaut", "spacecraft", "space travel", "alien planet", "space station", "mars", "space mission"}, set()),
    ("enquete", "Enquêtes et casses", "Détectives, mystères et coups montés", {"Crime", "Mystery"}, {"detective", "investigation", "murder mystery", "whodunit", "heist", "police detective", "con artist", "private detective", "murder investigation"}, {"Animation"}),
    ("rire", "Pour rire", "Comédies, sans horreur ni drame lourd", {"Comedy"}, set(), {"Horror", "War"}),
    ("feelgood", "Ça fait du bien", "Amitié, famille et bonne humeur", set(), {"feel-good", "friendship", "heartwarming", "coming of age", "found family", "road trip", "christmas", "underdog", "best friend"}, {"Horror", "War", "Thriller", "Crime"}),
    ("romance", "Histoires d'amour", "Romances et comédies romantiques", {"Romance"}, set(), {"Horror"}),
    ("vrai", "Histoires vraies", "Inspirés de faits réels, biographies", {"History"}, {"based on true story", "biography", "based on real events", "historical figure", "true crime"}, set()),
    ("famille", "En famille", "Animation et films familiaux pour tous", {"Family", "Animation"}, set(), {"Horror", "Thriller", "Crime", "War"}),
    ("guerre", "Guerre et Histoire", "Fresques militaires et grands événements", {"War"}, {"world war ii", "world war i", "vietnam war", "soldier"}, {"Animation"}),
]

# profil Enfants : mêmes mots-clés écartés que portail.MOTS_ADULTES (le filtre final est fait côté serveur par collec.py)
MOTS_ADULTES = {"adult animation", "adult humor", "sex", "sexuality", "nudity", "gore", "erotic", "drugs", "violence"}
ET = {"spectacle", "enquete"}   # ambiances qui exigent le genre ET un mot-clé (sinon : genre OU mot-clé)

# Grands univers : ordre CHRONOLOGIQUE DE L'HISTOIRE (quand il diffère de l'ordre de sortie). Chaque film est reconnu par un morceau
# de son titre original (normalisé) et son année de sortie, dans la bibliothèque seulement (rien n'est inventé ni demandé).
def univers_paquets(dossier=None):
    """Lot F : [(id sans « univers- », nom, ordre de sortie [tmdb], ordre de l'histoire [tmdb])] des univers que sagas.py a reçus d'un paquet
    (champ « paquet ») ; l'appelant saute ceux qu'il a déjà (les 9 de UNIVERS). Lecture seule ; [] si rien n'est lisible."""
    d = dossier or os.path.join(FC.SORTIE, "sagas")
    out = []
    try:
        noms = sorted(n for n in os.listdir(d) if n.startswith("univers-") and n.endswith(".json"))
    except OSError:
        return out
    for n in noms:
        try:
            with open(os.path.join(d, n), encoding="utf-8") as f:
                s = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(s, dict) or not s.get("paquet") or not isinstance(s.get("ordre_sortie"), list):
            continue
        ent = lambda L: [i for i in L if isinstance(i, int) and not isinstance(i, bool)] if isinstance(L, list) else []
        out.append((n[len("univers-"):-5], str(s.get("nom") or n[8:-5]), ent(s["ordre_sortie"]), ent(s.get("ordre_histoire"))))
    return out


UNIVERS = [
    ("star-wars", "Star Wars", [("phantom menace", 1999), ("attack of the clones", 2002), ("revenge of the sith", 2005), ("solo", 2018),
                                ("rogue one", 2016), ("star wars", 1977), ("empire strikes back", 1980), ("return of the jedi", 1983),
                                ("force awakens", 2015), ("last jedi", 2017), ("rise of skywalker", 2019)]),
    ("mcu", "Univers cinématographique Marvel", [("captain america the first avenger", 2011), ("captain marvel", 2019), ("iron man", 2008),
                                          ("iron man 2", 2010), ("incredible hulk", 2008), ("thor", 2011), ("avengers", 2012),
                                          ("thor the dark world", 2013), ("iron man 3", 2013), ("winter soldier", 2014),
                                          ("guardians of the galaxy", 2014), ("guardians of the galaxy vol 2", 2017), ("age of ultron", 2015),
                                          ("ant man", 2015), ("civil war", 2016), ("black widow", 2021), ("black panther", 2018),
                                          ("spider man homecoming", 2017), ("doctor strange", 2016), ("thor ragnarok", 2017),
                                          ("ant man and the wasp", 2018), ("infinity war", 2018), ("endgame", 2019), ("shang chi", 2021),
                                          ("far from home", 2019), ("eternals", 2021), ("no way home", 2021), ("multiverse of madness", 2022),
                                          ("love and thunder", 2022), ("wakanda forever", 2022), ("quantumania", 2023),
                                          ("guardians of the galaxy vol 3", 2023), ("the marvels", 2023), ("deadpool wolverine", 2024),
                                          ("brave new world", 2025), ("thunderbolts", 2025)]),
    ("wizarding", "Harry Potter et Animaux fantastiques", [("fantastic beasts and where to find them", 2016), ("crimes of grindelwald", 2018),
                                                           ("secrets of dumbledore", 2022), ("philosopher s stone", 2001), ("chamber of secrets", 2002),
                                                           ("prisoner of azkaban", 2004), ("goblet of fire", 2005), ("order of the phoenix", 2007),
                                                           ("half blood prince", 2009), ("deathly hallows part 1", 2010), ("deathly hallows part 2", 2011)]),
    ("terre-du-milieu", "La Terre du Milieu", [("war of the rohirrim", 2024), ("unexpected journey", 2012), ("desolation of smaug", 2013),
                                               ("battle of the five armies", 2014), ("fellowship of the ring", 2001), ("two towers", 2002),
                                               ("return of the king", 2003)]),
    ("alien", "Alien", [("prometheus", 2012), ("alien covenant", 2017), ("alien", 1979), ("alien romulus", 2024), ("aliens", 1986),
                        ("alien 3", 1992), ("alien resurrection", 1997)]),
    ("indiana-jones", "Indiana Jones", [("temple of doom", 1984), ("raiders of the lost ark", 1981), ("last crusade", 1989),
                                        ("crystal skull", 2008), ("dial of destiny", 2023)]),
    ("fast-furious", "Fast & Furious", [("the fast and the furious", 2001), ("2 fast 2 furious", 2003), ("fast furious", 2009), ("fast five", 2011),
                                        ("fast furious 6", 2013), ("tokyo drift", 2006), ("furious 7", 2015), ("fate of the furious", 2017),
                                        ("hobbs shaw", 2019), ("f9", 2021), ("fast x", 2023)]),
    ("hunger-games", "Hunger Games", [("ballad of songbirds", 2023), ("the hunger games", 2012), ("catching fire", 2013),
                                      ("mockingjay part 1", 2014), ("mockingjay part 2", 2015)]),
    ("monsterverse", "MonsterVerse (Godzilla et Kong)", [("kong skull island", 2017), ("godzilla", 2014), ("king of the monsters", 2019),
                                                         ("godzilla vs kong", 2021), ("godzilla x kong", 2024)]),
]


def log(m):
    print(time.strftime("%F %T"), m, flush=True)


def sec(cle):
    return lc.env(cle, fichiers=("apps.env",))   # lib_commun (audit 22/12, migration progressive)


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def lire_json(p, defaut):
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, type(defaut)) else defaut
    except (OSError, ValueError):
        return defaut


def ecrire_json(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    try:
        os.chown(os.path.dirname(p), MEDIA_UID, MEDIA_GID)
    except OSError:
        pass
    fd, tmp = tempfile.mkstemp(prefix=".%s." % os.path.basename(p), dir=os.path.dirname(p))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        try:
            os.chown(tmp, MEDIA_UID, MEDIA_GID)
        except OSError:
            pass
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def radarr(chemin):
    req = urllib.request.Request("http://127.0.0.1:7878/api/v3/" + chemin, headers={"X-Api-Key": sec("RADARR_API_KEY")})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


# ---------------------------------------------------------------- sources
def credits(films, simuler):
    """Réalisateurs et 6 premiers rôles par film (Radarr /credit, base locale de Radarr). Incrémental, CREDITS_MAX par passage."""
    cache = lire_json(CREDITS, {})
    vide = lambda c: not c or not (c.get("r") or c.get("a"))       # fiches-completes-20261228 : un vide est relu à chaque passage (lecture locale)
    manquants = sorted((f for f in films if vide(cache.get(str(f["tmdbId"])))), key=lambda f: str(f["tmdbId"]) in cache)
    n = 0
    for f in manquants[:CREDITS_MAX]:
        try:
            c = radarr("credit?movieId=%d" % f["id"])
        except Exception as e:
            log("crédits %s : %s" % (f.get("title"), type(e).__name__))
            continue
        cast = sorted([x for x in c if x.get("type") == "cast"], key=lambda x: x.get("order", 99))[:6]
        cache[str(f["tmdbId"])] = {"r": [x["personName"] for x in c if x.get("job") == "Director"][:3], "a": [x["personName"] for x in cast]}
        n += 1
        time.sleep(0.05)
    if n and not simuler:
        ecrire_json(CREDITS, cache)
    return cache, n, len(manquants) - n


def primes(simuler):
    """Oscar du meilleur film et Palme d'or (Wikidata, CC0). Une requête par semaine au plus ; en cas d'échec, l'ancien cache sert."""
    p = lire_json(PRIMES, {})
    if time.time() - p.get("maj", 0) < 7 * 86400 or simuler and p:
        return p
    q = """SELECT ?tmdb ?prix ?annee WHERE { VALUES ?prix { wd:Q102427 wd:Q179808 } ?film p:P166 ?st . ?st ps:P166 ?prix .
           OPTIONAL { ?st pq:P585 ?date . BIND(YEAR(?date) AS ?annee) } ?film wdt:P4947 ?tmdb . }"""
    try:
        req = urllib.request.Request("https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": q}),
                                     headers={"Accept": "application/sparql-results+json", "User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            b = json.load(r)["results"]["bindings"]
    except Exception as e:
        log("Wikidata injoignable (%s) : ancien cache gardé, nouvel essai dans 6 h" % type(e).__name__)
        if not simuler and p:        # revue-pm M-15 : sans cela, une tentative de 60 s toutes les heures tant que Wikidata ne répond pas
            p = dict(p, maj=int(time.time()) - 7 * 86400 + 6 * 3600)
            ecrire_json(PRIMES, p)
        return p
    out = {"maj": int(time.time()), "source": "Wikidata (CC0), propriétés P166/P4947", "oscar": {}, "palme": {}}
    for x in b:
        t = x["tmdb"]["value"]
        if not t.isdigit():
            continue
        k = "oscar" if x["prix"]["value"].endswith("Q102427") else "palme"
        an = int(x["annee"]["value"]) if x.get("annee") and x["annee"]["value"].isdigit() else None
        out[k][t] = min(an, out[k].get(t) or 9999) if an else out[k].get(t)
    if not simuler:
        ecrire_json(PRIMES, out)
    log("Wikidata : %d Oscars du meilleur film, %d Palmes d'or" % (len(out["oscar"]), len(out["palme"])))
    return out


def sondes():
    try:
        c = sqlite3.connect("file:%s?mode=ro" % QUALITE_DB, uri=True, timeout=10)
        r = {(a, b): d for a, b, d in c.execute("SELECT fichier_id, taille, dv FROM sonde WHERE erreur IS NULL")}
        c.close()
        return r
    except sqlite3.Error:
        return {}


def vus(V=None):
    """{profil: {tmdb (film): dernière date vue}} par LA fonction « vus » (scripts/fonctions/fonctions_commun.py, REGLE_VUS), la même que la
    Médiathèque et l'accueil (coherence-20261225, constat 1.7 : une note vaut « vu » ici aussi)."""
    V = V or FC.Vus()
    return {p: V.films_vus(p) for p in V.par}


def sagas_fr():
    """Noms français des sagas déjà en cache TMDb (gouts.db, fiches lues via Ombi par le moteur « Pour toi ») : lecture seule, aucun appel."""
    try:
        c = sqlite3.connect("file:%s?mode=ro" % (DATA + "/gouts.db"), uri=True, timeout=10)
        r = {}
        for i, n in c.execute("SELECT json_extract(json,'$.saga.id'), json_extract(json,'$.saga.nom') FROM fiche WHERE cle LIKE 'movie:%' AND json_extract(json,'$.saga.id') IS NOT NULL"):
            n = re.sub(r"\s*-?\s*(Saga|Collection)$", "", n or "").strip()
            if n:
                r[int(i)] = n
        c.close()
        return r
    except sqlite3.Error:
        return {}


def minutes_fichier(mi):
    m = re.match(r"(\d+):(\d+):(\d+)", (mi or {}).get("runTime") or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else 0


def qualite(f, sonde):
    mf = f.get("movieFile") or {}
    mi = mf.get("mediaInfo") or {}
    q = ((mf.get("quality") or {}).get("quality") or {})
    try:
        h = int((mi.get("resolution") or "0x0").split("x")[-1])
    except ValueError:
        h = 0
    codecs = [a.get("codec") or "" for a in mi.get("audioStreams") or []] or [mi.get("audioCodec") or ""]
    dv = sonde.get((mf.get("id"), mf.get("size")))
    hdr = mi.get("videoDynamicRangeType") or ""
    return {"k4": (q.get("resolution") or 0) >= 2160 or h >= 1600, "remux": "remux" in (q.get("name") or "").lower(), "qn": q.get("name") or "",
            "dv": dv if dv and dv != "aucun" else ("DV" if "DV" in hdr.split() else None), "hdr": hdr,
            "atmos": any("Atmos" in c for c in codecs), "thd_atmos": "TrueHD Atmos" in codecs, "dtsx": "DTS-X" in codecs,
            "go": round((mf.get("size") or 0) / 1e9, 1)}


def rang_image(q):
    dv = q.get("dv") or ""
    return (3 if dv == "7-FEL" else 2 if dv == "7-MEL" else 1 if dv else 0, 1 if q["remux"] and q["k4"] else 0, q["go"])


# ---------------------------------------------------------------- calcul
def calculer(simuler=False):
    t0 = time.time()
    films = [f for f in radarr("movie") if f.get("hasFile") and f.get("tmdbId")]
    cr, n_cr, reste_cr = credits(films, simuler)
    pr = primes(simuler)
    so = sondes()
    DON = donnees.Donnees()
    vus_par = vus(DON.vus)
    vu = vus_par.get("parent") or {}
    F = {}
    for f in films:
        mf = f.get("movieFile") or {}
        poster = next((i.get("remoteUrl") for i in f.get("images") or [] if i.get("coverType") == "poster"), "") or ""
        fanart = next((i.get("remoteUrl") for i in f.get("images") or [] if i.get("coverType") == "fanart"), "") or ""
        q = qualite(f, so)
        try:
            prov = "A" if os.path.islink(mf.get("path", "").replace("/data/trident/films/", "/srv/media/trident/Films/").replace("/data/library/", "/srv/media/library/")) else "H"
        except OSError:
            prov = "?"
        c = cr.get(str(f["tmdbId"])) or {}
        F[f["tmdbId"]] = {"t": f.get("title"), "to": f.get("originalTitle") or "", "a": f.get("year"), "d": minutes_fichier(mf.get("mediaInfo")) or f.get("runtime") or 0,
                          "dt": f.get("runtime") or 0, "g": FC.genres_fr(f.get("genres")), "ge": f.get("genres") or [],
                          "k": [k.lower() for k in (f.get("keywords") or [])][:40], "cert": f.get("certification") or "",
                          "l": LANGUES.get(((f.get("originalLanguage") or {}).get("name") or "").lower(), ""), "p": poster, "fa": fanart,
                          "ad": bool({k.lower() for k in f.get("keywords") or []} & MOTS_ADULTES),
                          "s": {"id": f["collection"]["tmdbId"], "nom": f["collection"].get("title")} if (f.get("collection") or {}).get("tmdbId") else None,
                          "q": q, "prov": prov, "note": round(((f.get("ratings") or {}).get("tmdb") or {}).get("value") or 0, 1),
                          "votes": ((f.get("ratings") or {}).get("tmdb") or {}).get("votes") or 0,
                          "sortie": (f.get("inCinemas") or f.get("digitalRelease") or "")[:10], "ajout": (f.get("added") or "")[:10],
                          "r": c.get("r") or [], "ac": c.get("a") or [], "vu": f["tmdbId"] in vu, "vu_par": sorted(p for p, v in vus_par.items() if f["tmdbId"] in v), "der": vu.get(f["tmdbId"], "")}
    for i, f in F.items():                   # même marque « enfants » que la Médiathèque : mêmes données, mêmes secours, même règle
        fi = DON.fiches.get("movie:%d" % i) or {}
        f["enfants"] = FC.pour_enfants("movie", i, f["t"] or fi.get("titre"), f["g"] or FC.genres_fr(fi.get("genres")),
                                       f["cert"] or fi.get("certification") or DON.certif(i), f["l"] or fi.get("langue") or "", DON.EX)
    C = []

    def coll(groupe, id_, titre, sous, ids, **kw):
        ids = [i for i in ids if i in F]
        if ids:
            C.append(dict({"groupe": groupe, "id": id_, "titre": titre, "sous": sous, "items": ids[:MAX_ITEMS], "n": len(ids)}, **kw))

    par_date = lambda i: (F[i]["sortie"] or "%04d" % (F[i]["a"] or 0), F[i]["t"] or "")
    # 1. réalisateurs et acteurs les plus présents
    real, act = {}, {}
    for i, f in F.items():
        for r in f["r"]:
            real.setdefault(r, []).append(i)
        for a in f["ac"][:4]:
            act.setdefault(a, []).append(i)
    for nom, ids in sorted(real.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:30]:
        if len(ids) >= 4:
            vus_n = sum(1 for i in ids if F[i]["vu"])
            coll("realisateurs", "real-" + norm(nom).replace(" ", "-"), nom, "%d films · %d vus" % (len(ids), vus_n), sorted(ids, key=par_date))
    for nom, ids in sorted(act.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:24]:
        if len(ids) >= 6:
            coll("acteurs", "act-" + norm(nom).replace(" ", "-"), nom, "%d films en tête d'affiche" % len(ids), sorted(ids, key=par_date))
    # 2. sagas (collections TMDb de Radarr) dans l'ordre de sortie ; grands univers aussi dans l'ordre de l'histoire
    sagas = {}
    for i, f in F.items():
        if f["s"]:
            sagas.setdefault(f["s"]["id"], {"nom": f["s"]["nom"], "ids": []})["ids"].append(i)
    univers_de = {}
    for uid, nom, liste in UNIVERS:
        trouves = []
        for frag, an in liste:
            cands = [i for i, f in F.items() if abs((f["a"] or 0) - an) <= 1 and (norm(f["to"]) == frag or norm(f["to"]).startswith(frag + " ")
                     or norm(f["to"]).endswith(" " + frag) or (len(frag) > 8 and frag in norm(f["to"])))]
            cands.sort(key=lambda i: (abs((F[i]["a"] or 0) - an), len(norm(F[i]["to"]))))
            if cands and cands[0] not in trouves:
                trouves.append(cands[0])
        if len(trouves) >= 2:
            sortie = sorted(trouves, key=par_date)
            coll("sagas", "univers-" + uid, nom, "%d films · ordre de sortie ou de l'histoire" % len(trouves), sortie,
                 histoire=trouves if trouves != sortie else None, univers=True)
            for i in trouves:
                univers_de[i] = uid
    # lot F (30/12/2026) : univers NOUVEAUX venus des paquets (scripts/fonctions/sagas.py, sagas/univers-*.json) : même rangée, mêmes règles ;
    # leurs films comptent comme « dans un univers » (pas de saga en double). Les 9 univers ci-dessus ne changent pas ici.
    deja = {c["id"] for c in C}
    for uid, nom, sortie_, hist_ in univers_paquets():
        if "univers-" + uid in deja:
            continue
        sortie = [i for i in sortie_ if i in F]
        if not sortie:
            continue
        coll("sagas", "univers-" + uid, nom, "%d films · ordre de sortie ou de l'histoire" % len(sortie), sortie,
             histoire=[i for i in hist_ if i in F] or None, univers=True)
        for i in sortie:
            univers_de[i] = uid
    fr = sagas_fr()
    for sid, s in sorted(sagas.items(), key=lambda kv: (-len(kv[1]["ids"]), kv[1]["nom"] or "")):
        if len(s["ids"]) >= 2 and not all(i in univers_de for i in s["ids"]):
            ids = sorted(s["ids"], key=par_date)
            nom = FC.nom_saga(s["nom"], fr.get(sid), [F[i]["t"] for i in ids])
            coll("sagas", "saga-%d" % sid, nom, "%d films · ordre de sortie" % len(ids), ids)
    # 3. « à finir » : sagas commencées (au moins un vu, au moins un non vu), prochain film dans l'ordre (de l'histoire si connu)
    for c in [c for c in C if c["groupe"] == "sagas"]:
        ordre = c.get("histoire") or c["items"]
        nv = [i for i in ordre if not F[i]["vu"]]
        if 0 < len(nv) < len(ordre):
            coll("a-finir", "finir-" + c["id"], c["titre"], "%d vus sur %d · prochain : %s" % (len(ordre) - len(nv), len(ordre), F[nv[0]]["t"]), nv, saga=c["id"])
    # 4. vitrines image et son
    img = [i for i, f in F.items() if f["q"]["dv"] in ("7-FEL", "7-MEL") or (f["q"]["remux"] and f["q"]["k4"])]
    img.sort(key=lambda i: tuple(-x for x in rang_image(F[i]["q"])))
    coll("vitrines", "vitrine-image", "Vitrine image", "Dolby Vision FEL puis MEL (profil lu dans le fichier), puis les meilleurs remux 4K", img)
    son = [i for i, f in F.items() if f["q"]["thd_atmos"] or f["q"]["dtsx"]]
    son.sort(key=lambda i: (0 if F[i]["q"]["thd_atmos"] else 1, -int(F[i]["q"]["remux"]), -F[i]["note"]))
    coll("vitrines", "vitrine-son", "Vitrine son", "TrueHD Atmos puis DTS:X", son)
    # 5. films primés (Wikidata)
    if pr.get("oscar") or pr.get("palme"):
        osc = sorted([i for i in F if str(i) in pr.get("oscar", {})], key=lambda i: pr["oscar"][str(i)] or F[i]["a"] or 0, reverse=True)
        pal = sorted([i for i in F if str(i) in pr.get("palme", {})], key=lambda i: pr["palme"][str(i)] or F[i]["a"] or 0, reverse=True)
        coll("primes", "oscar", "Oscar du meilleur film", "Lauréats présents dans ta médiathèque (source : Wikidata)", osc,
             annees={str(i): pr["oscar"][str(i)] for i in osc})
        coll("primes", "palme", "Palme d'or", "Lauréats présents dans ta médiathèque (source : Wikidata)", pal, annees={str(i): pr["palme"][str(i)] for i in pal})
    # 6. jamais vus, ce soir (< 1 h 45), décennies
    bien = lambda i: (-(F[i]["note"] if F[i]["votes"] >= 50 else 0), -(F[i]["a"] or 0))
    jv = sorted([i for i, f in F.items() if not f["vu"]], key=bien)
    coll("jamais-vus", "jamais-vus", "Jamais vus", "Dans ta médiathèque, jamais regardés sur la télé (les mieux notés d'abord)", jv)
    soir = sorted([i for i, f in F.items() if not f["vu"] and 60 <= f["d"] <= 105 and f["note"] >= 6.3 and f["votes"] >= 100], key=bien)
    coll("ce-soir", "ce-soir", "Moins de 1 h 45 pour ce soir", "Jamais vus, bien notés, courts", soir)
    dec = {}
    for i, f in F.items():
        if f["a"]:
            dec.setdefault(f["a"] // 10 * 10, []).append(i)
    for d in sorted(dec, reverse=True):
        if len(dec[d]) >= 5:
            coll("decennies", "annees-%d" % d, "Années %s" % (str(d)[2:] if 1930 <= d < 2000 else str(d)), "%d films" % len(dec[d]), sorted(dec[d], key=bien))
    # 7. ambiances (genres + mots-clés TMDb)
    for aid, nom, sous, genres, mots, sauf in AMBIANCES:
        ids = []
        for i, f in F.items():
            ge, mk = set(f["ge"]), set(f["k"])
            if ge & sauf:
                continue
            g_ok, m_ok = bool(ge & genres), bool(mk & mots)
            if (g_ok and m_ok) if aid in ET else (g_ok or m_ok):
                ids.append(i)
        ids.sort(key=bien)
        coll("ambiances", "ambiance-" + aid, nom, sous, ids)
    groupes = {"vitrines": 1, "ce-soir": 2, "a-finir": 3, "sagas": 4, "realisateurs": 5, "acteurs": 6, "primes": 7, "ambiances": 8, "jamais-vus": 9, "decennies": 10}
    C.sort(key=lambda c: groupes.get(c["groupe"], 99))
    utiles = {i for c in C for i in c["items"]}
    sortie = {"maj": int(time.time()), "v": 1, "films": {str(i): {k: v for k, v in F[i].items() if k not in ("k", "dt")} for i in utiles},
              "collections": C, "sources": {"radarr": len(films), "credits": len(cr), "credits_restants": reste_cr, "vus": len(vu),
                                            "primes_maj": pr.get("maj"), "sondes_dv": len(so), "duree_s": round(time.time() - t0, 1)}}
    return sortie, n_cr


def main(a):
    if "--retour" in a:
        os.system("systemctl disable --now media-collections.timer")
        if os.path.exists(SORTIE):
            dest = "%s/sauvegardes/collections-20261219/collections-retire-%s.json" % (PILE, time.strftime("%Y%m%d-%H%M%S"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            os.replace(SORTIE, dest)
            print("collections.json mis de côté :", dest)
        print("minuteur arrêté ; réactiver : systemctl enable --now media-collections.timer")
        return 0
    if "--simuler" not in a and "--appliquer" not in a:
        print(__doc__)
        return 2
    try:
        os.nice(15)
    except OSError:
        pass
    simuler = "--simuler" in a
    s, n_cr = calculer(simuler)
    par = {}
    for c in s["collections"]:
        par.setdefault(c["groupe"], []).append("%s (%d)" % (c["titre"], c["n"]))
    log("%d collections, %d films cités ; crédits lus ce passage : %d (reste %d) ; vus : %d ; %.1f s" % (
        len(s["collections"]), len(s["films"]), n_cr, s["sources"]["credits_restants"], s["sources"]["vus"], s["sources"]["duree_s"]))
    for g, l in par.items():
        log("  %-12s %s" % (g, ", ".join(l[:12]) + (" …" if len(l) > 12 else "")))
    if not simuler:
        ecrire_json(SORTIE, s)
        log("écrit : %s (%d Ko)" % (SORTIE, os.path.getsize(SORTIE) // 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
