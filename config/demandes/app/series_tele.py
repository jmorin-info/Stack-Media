# -*- coding: utf-8 -*-
"""series_tele : séries de la bibliothèque de la télé SANS identifiant TMDb (lot Télé du 26/12/2026 ; stdlib seule).
Exemples : « Naruto (VERSION FR) » (uniqueid station:naruto-version-fr), « One Piece Kaï » (aucun uniqueid). Elles ont une vraie fiche.

IDENTIFIANT : numero(show), un entier de 900 000 000 à 998 999 999 tiré de l'uniqueid « station », à défaut du titre ; jamais du tvshowid (il change
quand la bibliothèque est refaite). Lot Fiable (26/12) : un numéro attribué est GARDÉ dans data/series-tele-numeros.json (rien n'est écrit dans Kodi) ;
il est retrouvé par le chemin du dossier de la série, puis par son nom actuel : une série renommée (ou déplacée) garde son numéro et ceux de ses
épisodes (calculés sur la clé d'origine). Limite : nom ET dossier changés entre deux relevés (20 min) -> nouveau numéro (jamais celui d'une autre). TMDb en est à quelques millions : aucune collision, et toutes les routes (type=tv&tmdb=N) marchent telles
quelles. Même calcul dans scripts/vus-appliquer.py. Un épisode a son numéro dans la même plage (là où un épisode Sonarr a le sien).
RELEVÉ : data/series-tele.json (séries, épisodes, état vu, tailles) + affiches recopiées dans data/series-tele/. Refait toutes les 20 min, box libre
seulement, LECTURES JSON-RPC seulement. Box éteinte, en pause, autre profil Kodi ou réponse douteuse : le dernier relevé reste, tout s'affiche.
GARDE-FOUS : profil Enfants : toujours refusées (portail.exclu) ; aucune demande, note, liste ni version (refuse_corps) ; rien ne part vers TMDb,
Sonarr ou un indexeur (route() répond à leur place) ; le chemin d'un fichier vient du relevé et repasse par mobile.chemin_sur."""
import json, os, re, sys, threading, time, unicodedata, urllib.parse, zlib

E = os.environ
DATA = os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db"))
RELEVE = E.get("SERIES_TELE", os.path.join(DATA, "series-tele.json"))
IMAGES = os.path.splitext(RELEVE)[0]
NUMEROS = E.get("SERIES_TELE_NUMEROS", IMAGES + "-numeros.json")       # numéros déjà attribués (lot Fiable) ; lu aussi par scripts/vus-appliquer.py
BASE, PLAGE = 900000000, 99000000
PERIODE = 1200
MESSAGE = "Cette série est déjà chez toi, rien à demander."
CTX = {}
_V = threading.Lock()
_MEMO = {"m": None, "d": {}}
_MEMO_N = {"m": None, "d": []}
_VIF = {}
IMAGE = re.compile(r"/w/img/tele-(\d{9})-(affiche|fond)\.webp")      # nom des images locales de la page (page.html, sw.js) ; le vrai type est dans l'en-tête
# routes qui parlent d'un titre et marchent telles quelles ; toute autre demande sur une de ces séries reçoit une réponse neutre
LECTURES = ("/w/serie/saisons", "/w/serie/episodes", "/w/vus/etat")
ECRITURES = ("/w/vus/marquer", "/w/vus/annuler", "/w/tv")


def mod(nom):
    return sys.modules.get(nom)


def init(ctx):
    CTX.update(ctx or {})
    if E.get("SERIES_TELE_FOND", E.get("BIBLIO_FOND", "1")) == "1":
        threading.Thread(target=fond, daemon=True, name="series-tele").start()


def log(m):
    CTX.get("log", print)("series_tele : " + m)


# ---------------------------------------------------------------- identifiant [pur]
def est(tmdb):
    """Vrai pour le numéro d'une série (ou d'un épisode) sans TMDb."""
    try:
        return BASE <= int(tmdb) < BASE + PLAGE
    except (TypeError, ValueError):
        return False


def slug(t):
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def cle(show):
    """« station:<uniqueid> » ou « station:<titre> » ; "" si la série a un TMDb (ou pas de titre)."""
    u = show.get("uniqueid") or {}
    if str(u.get("tmdb") or "").isdigit():
        return ""
    s = slug(u.get("station")) or slug(show.get("title") or show.get("label"))
    return "station:" + s if s else ""


def chemin_serie(show):
    return str(show.get("file") or "").rstrip("/")


def attribution(show, table):
    """-> (numéro, clé d'origine) ; (0, "") si la série a un TMDb. table : liste de {"n", "cle", "chemin", "nom"} (numéros déjà attribués).
    Ordre : même dossier, puis même nom actuel, sinon le calcul d'origine (les numéros d'avant le lot Fiable ne changent donc pas).
    MÊME calcul dans scripts/vus-appliquer.py (attribution_tele)."""
    c = cle(show)
    if not c:
        return 0, ""
    ch = chemin_serie(show)
    x = next((x for x in table if ch and x.get("chemin") == ch), None) or next((x for x in table if x.get("nom") == c), None)
    if x and est(x.get("n")) and str(x.get("cle") or "").startswith("station:"):
        return int(x["n"]), x["cle"]
    pris, k, n = {x.get("n") for x in table}, 1, BASE + zlib.crc32(c.encode()) % PLAGE
    while n in pris:                                                    # déjà attribué à une autre série (qui a pris ce nom avant) : jamais deux fois
        k += 1
        n = BASE + zlib.crc32(("%s#%d" % (c, k)).encode()) % PLAGE
    return n, c


def numeros():
    """Numéros gardés, relus quand le fichier change ; absent ou illisible : []."""
    try:
        m = os.stat(NUMEROS).st_mtime_ns
    except OSError:
        return []
    with _V:
        if _MEMO_N["m"] == m:
            return _MEMO_N["d"]
    try:
        with open(NUMEROS, encoding="utf-8") as f:
            d = json.load(f).get("series")
        d = [x for x in d if isinstance(x, dict)] if isinstance(d, list) else []
    except (OSError, ValueError, AttributeError):
        d = []
    with _V:
        _MEMO_N.update(m=m, d=d)
    return d


def numero(show):
    return attribution(show, numeros())[0]


def retenir(shows, gardes, table):
    """Table mise à jour avec les séries gardées dans le relevé (ids) ; une entrée n'est jamais oubliée (une série absente un temps revient avec son numéro)."""
    T, pris = [dict(x) for x in table], set()
    for s in shows:
        n, c = attribution(s, table)
        if n not in gardes or n in pris:
            continue
        pris.add(n)
        x = next((x for x in T if x.get("n") == n), None)
        if x is None:
            x = {"n": n, "cle": c}
            T.append(x)
        x.update(chemin=chemin_serie(s) or x.get("chemin", ""), nom=cle(s))
    return T


def _ecrire_numeros(T):
    tmp = NUMEROS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"series": T}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, NUMEROS)


def numero_episode(c, s, e):
    return BASE + zlib.crc32(("%s:%d:%d" % (c, s, e)).encode()) % PLAGE


# ---------------------------------------------------------------- relevé gardé sur disque
def donnees():
    """Relevé, relu quand le fichier change ; absent ou illisible : {}."""
    try:
        m = os.stat(RELEVE).st_mtime_ns
    except OSError:
        return {}
    with _V:
        if _MEMO["m"] == m:
            return _MEMO["d"]
    try:
        with open(RELEVE, encoding="utf-8") as f:
            d = json.load(f)
        ok = isinstance(d, dict) and isinstance(d.get("series"), list)
        d = dict(d, series=[x for x in d["series"] if isinstance(x, dict) and est(x.get("id")) and x.get("titre") and isinstance(x.get("episodes"), list)]) if ok else {}
    except (OSError, ValueError):
        d = {}
    with _V:
        _MEMO.update(m=m, d=d)
    return d


def series():
    return donnees().get("series") or []


def trouver(tmdb):
    return next((x for x in series() if x["id"] == int(tmdb)), None) if est(tmdb) else None


def _ecrire(d):
    tmp = RELEVE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, RELEVE)


def _image(art, nom):
    """Adresse d'une image de Kodi -> adresse pour la page. Image d'un site public : telle quelle, à la bonne taille ; image du disque : recopiée."""
    m = re.fullmatch(r"image://(.+?)/?", str(art or ""))
    u = urllib.parse.unquote(m.group(1)) if m else ""
    if u.startswith("https://image.tmdb.org/t/p/"):
        return u.replace("/original/", "/w342/" if nom.endswith("affiche") else "/w1280/")
    p = mod("biblio").chemin_arr(u)
    if not p or ".." in p.split("/") or not re.search(r"\.(jpe?g|png|webp)$", p, re.I):
        return ""
    for a, b in mod("mobile").TRADUCTION:
        if p.startswith(a):
            p = b + p[len(a):]
    try:
        cible, st = os.path.join(IMAGES, nom), os.stat(p)
        if st.st_size > 3000000:
            return ""
        if not os.path.exists(cible) or os.stat(cible).st_mtime < st.st_mtime or os.stat(cible).st_size != st.st_size:
            os.makedirs(IMAGES, exist_ok=True)
            with open(p, "rb") as f, open(cible + ".tmp", "wb") as g:
                g.write(f.read())
            os.replace(cible + ".tmp", cible)
    except OSError:
        if not os.path.exists(os.path.join(IMAGES, nom)):
            return ""
    return "/w/img/%s.webp" % nom


SONS = {"eac3": "DD+", "ac3": "DD", "truehd": "TrueHD", "truehd_atmos": "TrueHD Atmos", "dtshd_ma": "DTS-HD MA", "dca": "DTS", "aac": "AAC", "opus": "Opus", "flac": "FLAC", "mp3": "MP3"}


def _episode(c, x, dossier):
    """Épisode de Kodi -> ligne du relevé (qualité et taille comprises : la page n'a plus besoin ni de la box ni du disque)."""
    s, e, f = int(x.get("season") or 0), int(x.get("episode") or 0), str(x.get("file") or "")
    sd = x.get("streamdetails") or {}
    v = (sd.get("video") or [{}])[0] or {}
    a = (sd.get("audio") or [{}])[0] or {}
    nom, chemin = f.rsplit("/", 1)[-1], mod("biblio").chemin_arr(f)
    vrai = lambda L: list(dict.fromkeys(y["language"] for y in L or [] if y.get("language") and y["language"] != "und"))
    lg, st = vrai(sd.get("audio")), vrai(sd.get("subtitle"))
    if re.search(r"VOST ?FR", nom, re.I):                                # piste non étiquetée : ce que dit le nom du fichier, sinon du dossier
        st = list(dict.fromkeys(st + ["fre"]))
    elif not lg and re.search(r"\b(VF|VFF|TRUEFRENCH|FRENCH|VERSION FR(ANCAISE)?)\b", slug(nom + " " + dossier).replace("-", " "), re.I):
        lg = ["fre"]
    taille = 0
    if chemin:
        try:
            taille = os.path.getsize(mod("mobile").chemin_sur(chemin))
        except Exception:
            chemin = None                                               # absent du disque ou hors de la bibliothèque : ni lien ni téléphone
    l, h = int(v.get("width") or 0), int(v.get("height") or 0)
    res = 2160 if l >= 3200 or h >= 1600 else 1080 if l >= 1800 or h >= 1000 else 720 if l >= 1200 or h >= 700 else h
    hdr = {"dolbyvision": "Dolby Vision", "hdr10": "HDR10", "hdr10plus": "HDR10", "hlg": "HDR10"}.get(str(v.get("hdrtype") or "").lower(), "")
    son = SONS.get(str(a.get("codec") or "").lower(), str(a.get("codec") or "").upper())
    fic = mod("options").fiche_fichier("", taille, None, res, hdr, son, "/".join(lg), "/".join(st)) if chemin else None
    if fic:
        fic.update(provenance="H", provenance_txt="", release=nom[:160], qualite=" · ".join(y for y in (fic["video"], son, fic["taille_txt"]) if y), audio=son)
        if not lg:                                                      # langue inconnue : aucune alerte inventée
            fic["st_alerte"] = ""
    can = {1: "1", 2: "2", 6: "5.1", 8: "7.1"}.get(int(a.get("channels") or 0), "")
    return {"s": s, "e": e, "id": numero_episode(c, s, e), "titre": x.get("title") or "", "resume": (x.get("plot") or "")[:400], "chemin": chemin, "taille": taille,
            "duree": int(x.get("runtime") or 0), "image": ("%dp %s" % (res, "Dolby Vision" if hdr == "Dolby Vision" else "HDR" if hdr else "")).strip() if res else "",
            "son": (son + " " + can).strip(), "langues": lg, "st_fr": "fre" in st, "fichier": fic,
            "vu": {"playcount": int(x.get("playcount") or 0), "lastplayed": x.get("lastplayed") or "", "resume": x.get("resume") or {}}}


GENRES = {"Action & Adventure": ["Action", "Aventure"], "Science-Fiction & Fantastique": ["Science-Fiction", "Fantastique"], "War & Politics": ["Guerre"]}


def composer(shows, episodes, connus=(), table=None):
    """shows : GetTVShows ; episodes(tvshowid) -> GetEpisodes ; connus : TVDB des séries de Sonarr (elles ont déjà leur fiche) ; table : numéros gardés."""
    out, vus, table = [], set(), numeros() if table is None else table
    for x in shows:
        n, c = attribution(x, table)
        if not n or n in vus or str((x.get("uniqueid") or {}).get("tvdb") or "-") in connus:
            continue
        vus.add(n)
        dossier = urllib.parse.unquote(str(x.get("file") or "")).rstrip("/").rsplit("/", 1)[-1]
        eps = sorted((_episode(c, y, dossier + " " + (x.get("title") or "")) for y in episodes(x["tvshowid"])), key=lambda y: (y["s"], y["e"]))
        if not eps:
            continue
        art, an = x.get("art") or {}, int(x.get("year") or 0)
        lg = {"/".join(y["langues"]) for y in eps}
        out.append({"id": n, "cle": c, "titre": x.get("title") or x.get("label"), "titre_orig": x.get("originaltitle") or "", "annee": an if an > 1970 else None,
                    "resume": x.get("plot") or "", "genres": [z for y in x.get("genre") or [] for z in GENRES.get(y, [y])], "certif": (re.findall(r"\d+", x.get("mpaa") or "") or [""])[0], "dossier": dossier,
                    "chaine": (x.get("studio") or [""])[0], "ajoute": str(x.get("dateadded") or ""), "affiche": _image(art.get("poster"), "tele-%d-affiche" % n),
                    "fond": _image(art.get("fanart"), "tele-%d-fond" % n), "langue": "Version française" if lg == {"fre"} else
                    "VO sous-titrée en français" if all(y["st_fr"] for y in eps) else "", "episodes": eps})
    return out


def relever():
    """Un relevé complet (lectures seules). -> texte pour le journal ; lève tv.Injoignable si la box ne répond pas."""
    t = mod("tv")
    if t.rpc("Player.GetActivePlayers"):
        return "reporté : lecture en cours"
    if "enfant" in str(t.profil_kodi()).lower():
        return "reporté : la télé est sur un autre profil"
    champs = ["uniqueid", "title", "originaltitle", "year", "plot", "genre", "art", "file", "mpaa", "studio", "dateadded"]
    shows = (t.rpc("VideoLibrary.GetTVShows", {"properties": champs}, 20) or {}).get("tvshows") or []
    avant = donnees()
    if not shows or len(shows) < (avant.get("total") or 0) / 2:         # bibliothèque en cours de reconstruction : le relevé d'avant reste
        return "reporté : bibliothèque de la télé incomplète (%d séries)" % len(shows)
    props = ["season", "episode", "title", "plot", "playcount", "lastplayed", "resume", "runtime", "file", "streamdetails"]
    try:
        connus = {str(x.get("tvdbId")) for x in CTX["dispo"].titres_arr("tv") if x.get("tmdbId")}
    except Exception:
        connus = set()
    table = numeros()
    L = composer(shows, lambda i: (t.rpc("VideoLibrary.GetEpisodes", {"tvshowid": i, "properties": props}, 20) or {}).get("episodes") or [], connus, table)
    neuve = retenir(shows, {x["id"] for x in L}, table)
    if neuve != table:                                                  # AVANT le relevé : un numéro publié est toujours retrouvable
        try:
            _ecrire_numeros(neuve)
        except OSError as e:
            log("numéros non gardés : %s" % type(e).__name__)
    if L != avant.get("series") or not avant.get("total"):
        _ecrire({"maj": int(time.time()), "total": len(shows), "series": L})
    return "%d série(s) sans TMDb sur %d" % (len(L), len(shows))


def fond():
    time.sleep(45)
    dernier = ""
    while True:
        try:
            m = relever()
        except Exception as e:
            m = "reporté : %s" % type(e).__name__
        if m != dernier:
            log(m)
            dernier = m
        time.sleep(PERIODE if not m.startswith("reporté") else 300)


# ---------------------------------------------------------------- état vu (vus.py, vues.py)
def _lignes(x):
    return [dict(y["vu"], season=y["s"], episode=y["e"], title=y["titre"]) for y in x["episodes"]]


def episodes(tmdb):
    """-> (épisodes à la façon de Kodi, télé jointe ?) ; télé injoignable : ceux du relevé. (None, …) : série inconnue."""
    x, t = trouver(tmdb), mod("tv")
    if not x:
        return None, True
    c = _VIF.get(x["id"])
    if c and time.time() - c[0] < (8 if c[1] else 60):
        return c[1] or _lignes(x), bool(c[1])
    L = None
    try:
        sid = next((s["tvshowid"] for s in t.series_kodi() if numero(s) == x["id"]), None)
        if sid:
            L = (t.rpc("VideoLibrary.GetEpisodes", {"tvshowid": sid, "properties": ["season", "episode", "playcount", "resume", "lastplayed", "title"]}) or {}).get("episodes")
    except Exception:
        L = None
    _VIF[x["id"]] = (time.time(), L)
    if L:                                                               # l'état frais va aussi dans le relevé : il servira box éteinte
        frais = {(int(y.get("season") or 0), int(y.get("episode") or 0)): {"playcount": int(y.get("playcount") or 0), "lastplayed": y.get("lastplayed") or "", "resume": y.get("resume") or {}} for y in L}
        if any(frais.get((y["s"], y["e"]), y["vu"]) != y["vu"] for y in x["episodes"]):
            d = donnees()
            try:
                _ecrire(dict(d, series=[dict(z, episodes=[dict(y, vu=frais.get((y["s"], y["e"]), y["vu"])) for y in z["episodes"]]) if z["id"] == x["id"] else z for z in d["series"]]))
            except OSError:
                pass
    return L or _lignes(x), bool(L)


def oublier():
    _VIF.clear()


def suivant(tmdb, pid):
    """Épisode à regarder, même forme que vues.suivant ; d'après le relevé (jamais d'attente de la box). None : tout est vu."""
    x, V, F = trouver(tmdb), mod("vus"), mod("foyer")
    if not x:
        return None
    L = _lignes(x)
    if pid != "parent":
        P = F.vus_profil(pid) if F else {}
        for y in L:
            v = P.get("tv:%d:%d:%d" % (x["id"], y["season"], y["episode"]))
            y.update(playcount=1 if v == "vu" else 0, lastplayed="", resume={"position": v[1], "total": 100} if isinstance(v, (tuple, list)) else {})
    p = V.prochain(L)
    if not p:
        return None
    non = sum(1 for y in L if y["season"] and not y["playcount"])
    return {"s": p["s"], "e": p["e"], "entame": p["entame"], "pret": True, "a_venir": False, "etat": "reprendre" if p["entame"] else "chez_toi",
            "libelle": "%s S%d É%d" % ("Reprendre" if p["entame"] else "Prochain épisode :", p["s"], p["e"]), "pct": p["pct"], "non_vus": non}


# ---------------------------------------------------------------- même forme que les autres sources de la page
def pour_serie(tmdb):
    """Série du relevé par saison (serie.py) -> (série, relevé)."""
    x, saisons = trouver(tmdb), {}
    if not x:
        return None, None
    for y in x["episodes"]:
        saisons.setdefault(y["s"], []).append({"e": y["e"], "etat": "au_niveau", "image": y["image"], "image_mesuree": True, "son": y["son"], "langues": y["langues"],
                                               "langues_entendues": [], "st_fr": y["st_fr"], "st_fr_externe": False, "taille_go": y["taille"] / 1e9})
    S = []
    for n, L in sorted(saisons.items()):
        plus = lambda k: max((z[k] for z in L), key=[z[k] for z in L].count)
        S.append({"saison": n, "nb": len(L), "episodes": L, "image": plus("image"), "son": plus("son"), "langues": plus("langues"), "langues_partielles": [],
                  "st_fr": sum(1 for z in L if z["st_fr"]), "repere": None})
    return {"titre": x["titre"], "saisons": S}, {"genere": time.strftime("%Y-%m-%dT%H:%M", time.localtime(donnees().get("maj") or 0))}


def fichier(ident):
    """Épisode du relevé pour « Sur ce téléphone » (mobile.resoudre), ou None. Le chemin repasse par mobile.chemin_sur chez l'appelant."""
    for x in series():
        for y in x["episodes"]:
            if y["id"] == ident and y["chemin"]:
                code = "S%02dE%02d" % (y["s"], y["e"])
                return {"genre": "ep", "id": ident, "s": y["s"], "e": y["e"], "chemin": y["chemin"], "titre": "%s %s" % (x["titre"], code),
                        "nom": mod("mobile").nom_propre(("%s - %s - %s" % (x["titre"], code, y["titre"])).rstrip(" -")), "langue": "French" if y["langues"] == ["fre"] else "",
                        "tmdb": x["id"], "taille": y["taille"], "duree_s": y["duree"], "anime": any("anim" in g.lower() for g in x["genres"])}
    return None


def carte(x):
    return {"type": "tv", "tmdb": x["id"], "titre": x["titre"], "annee": x["annee"], "poster": x["affiche"], "resume": x["resume"][:300], "code": "bib",
            "badge": "Dans ta médiathèque", "detail": "", "dans_liste": False}


def fiche(x):
    eps = [y for y in x["episodes"] if y["s"]]
    n, d = len({y["s"] for y in eps}), sorted(y["duree"] for y in eps if y["duree"])
    return dict(carte(x), resume=x["resume"], fanart=x["fond"], genres=[g.lower() for g in x["genres"]], saisons=n, duree=d[len(d) // 2] // 60 if d else None, certif=x["certif"],
                chaine=x["chaine"], titre_orig=x["titre_orig"], detail="Dans ta médiathèque (%d épisode%s)" % (len(eps), "s" * (len(eps) > 1)), qualite=[],
                qualite_source="mediatheque", langue_prevue=x["langue"], plateformes=[], casting=[], realisation=[], sorties={}, sans_tmdb=True)


def options(x, saison=None):
    """Même forme que options._serie : épisodes présents seulement, rien à demander, rien à chercher."""
    O, par = mod("options"), {}
    for y in x["episodes"]:
        if y["s"]:
            par.setdefault(y["s"], []).append(y)
    if saison not in par:                                               # par défaut : la saison à regarder
        p = suivant(x["id"], (mod("foyer").qui() if mod("foyer") else None) or "parent")
        saison = p["s"] if p and p["s"] in par else min(par, default=None)
    poids = lambda L: sum(y["taille"] for y in L)
    return {"type": "tv", "tmdb": x["id"], "titre": x["titre"], "annee": x["annee"], "langue_prevue": x["langue"], "vise": "", "legende": O.PROV, "maj": int(time.time()), "code": "bib",
            "detail": "", "saisons": [{"n": n, "episodes": len(L), "fichiers": len(L), "taille": poids(L), "taille_txt": O.taille_txt(poids(L)), "surveillee": False} for n, L in sorted(par.items())],
            "saison": saison, "episodes": [{"s": y["s"], "e": y["e"], "eid": y["id"], "titre": y["titre"], "date": "", "date_fr": "", "surveille": False, "fichier": y["fichier"],
                                            "resume": y["resume"], "diffuse": False, "regarder": {"possible": False, "option": None},
                                            "telecharger": {"possible": False, "en_attente": False}} for y in par.get(saison, [])],
            "telecharger_saison": {"possible": False, "manquants": 0}, "reference_qualite": [], "message": "", "suivie": False, "trident": True,
            "taille_totale": O.taille_txt(poids(x["episodes"])), "sans_tmdb": True}


def pour_mediatheque():
    """Titres au format interne de mediatheque.py (enfants : jamais)."""
    out = []
    for x in series():
        eps = [y for y in x["episodes"] if y["s"]]
        vus = sum(1 for y in eps if y["vu"]["playcount"])
        im = [y["image"] for y in eps]
        f = (["fr"] if x["langue"] == "Version française" else []) + (["4k"] if im and all(i.startswith("2160p") for i in im) else [])
        out.append({"c": "serie-%d" % x["id"], "t": "tv", "id": x["id"], "ti": x["titre"], "a": x["annee"], "p": x["affiche"], "an": any("anim" in g.lower() for g in x["genres"]),
                    "f": f, "d": 0, "aj": mod("mediatheque")._epoch(x["ajoute"].replace(" ", "T")), "e": False, "g": x["genres"][:6],
                    "vu": {"parent"} if eps and vus >= len(eps) else set(), "en": {"parent": vus}})
    return out


def chercher(q):
    """Séries dont le titre, le titre d'origine ou le dossier contient tous les mots cherchés."""
    mots = slug(q).split("-")
    ok = lambda x: all(any(w.startswith(m) for w in slug("%s %s %s" % (x["titre"], x["titre_orig"], x["dossier"])).split("-")) for m in mots)
    return [carte(x) for x in series() if len(slug(q)) >= 2 and ok(x)]


def completer(r, q, profil):
    """Réponse de la recherche + ces séries, juste après le titre exact s'il est en tête. Profil Enfants : rien d'ajouté."""
    if profil == "enfants" or not isinstance(r, dict) or not isinstance(r.get("items"), list):
        return r
    L = chercher(q)
    i = 0
    while L and i < len(r["items"]) and slug(r["items"][i].get("titre")) == slug(q):
        i += 1
    return dict(r, items=r["items"][:i] + L + r["items"][i:], corrige=r.get("corrige") if r["items"] else None) if L else r


# ---------------------------------------------------------------- aiguillage (serveur.py)
def _servir_image(h, m):
    fe = mod("filtre_enfants")
    if fe and fe.actif(h) or not trouver(m.group(1)):
        return h.envoyer(404, {"erreur": "inconnu"})
    try:
        ch = os.path.join(IMAGES, "tele-%s-%s" % m.groups())
        st = os.stat(ch)
        with open(ch, "rb") as f:
            b = f.read()
    except OSError:
        return h.envoyer(404, {"erreur": "inconnu"})
    type_ = "image/png" if b[:4] == b"\x89PNG" else "image/webp" if b[8:12] == b"WEBP" else "image/jpeg"
    h._envoyer_octets(200, b, type_, "public, max-age=2592000, must-revalidate", '"%x-%x"' % (st.st_mtime_ns, st.st_size), False)


def route(h, chemin):
    """GET sur une de ces séries -> True si la réponse est donnée ici. Appelée APRÈS filtre_enfants.garde."""
    m = IMAGE.fullmatch(chemin)
    if m:
        if h.exiger_web():
            _servir_image(h, m)
        return True
    if not chemin.startswith("/w/") or chemin in LECTURES:
        return False
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).items()}
    if not est(q.get("tmdb")):
        return False
    if not h.exiger_web():
        return True
    x = trouver(q["tmdb"])
    if chemin == "/w/fiche":
        h.envoyer(200, fiche(x) if x else {"erreur": "Cette série n'est plus dans la bibliothèque de la télé."})
    elif chemin == "/w/options" and x:
        h.envoyer(200, options(x, int(q["saison"]) if str(q.get("saison", "")).isdigit() else None))
    else:
        h.envoyer(200, {"ok": False, "sans_tmdb": True, "items": [], "message": "Pas disponible pour cette série."})
    return True


def refuse_corps(chemin, c):
    """POST sur une de ces séries : seulement lire sur la télé et marquer vu ; demande, liste, note, goût, version, copie : refusés."""
    return chemin.startswith("/w/") and chemin not in ECRITURES and bool(est(c.get("tmdb")) or re.fullmatch(r"(serie|tv)[-:]9\d{8}", str(c.get("cle") or "")))
