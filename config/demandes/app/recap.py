# -*- coding: utf-8 -*-
"""recap : « Ton année » façon récap (24/12/2026, chantier pwa-suite-20261224). Module de media-demandes (stdlib seule), LECTURE SEULE.

Routes (sans identifiant depuis le réseau de la maison, comme la page) :
  GET /w/recap?profil=&periode=AAAA|AAAA-MM[&vue=foyer]   données du récap (retro.calcul du profil de données, + écrans dérivés)
  GET|HEAD /w/recap/ba/<tmdb>.mp4                          bande-annonce LOCALE (fichier movie-trailer.mp4 posé à côté des films,
                                                           dossiers {tmdb-N} de la bibliothèque), servie par plages (Range) ; 404 sinon
  GET /recap.js
Aucune ressource externe, aucune écriture, aucun réencodage : le fichier est servi tel quel.
Honnêteté : le journal de visionnage mesuré n'existe que depuis le 19/12/2026 ; `reconstitue` dit quelle part du récap vient du relevé
Kodi (dernière lecture de chaque titre) ; les écrans qui exigent une mesure (plus longue soirée, film revu) ne sont donnés que mesurés."""
import json, os, re, sys, threading, time, urllib.parse

E = os.environ
APP = os.path.dirname(os.path.abspath(__file__))
BIB = E.get("BIBLIOTHEQUE", "/data/library")
DOSSIERS_BA = [os.path.join(BIB, d) for d in ("trailers-trident", "movies")]
_IDX = {"t": 0, "v": {}}
_V = threading.Lock()
TMDB = re.compile(r"\{tmdb-(\d+)\}")


def index_ba():
    """{tmdb: chemin du movie-trailer.mp4} (relu toutes les 10 min ; un dossier à la fois, aucune récursion profonde)."""
    with _V:
        if time.time() - _IDX["t"] < 600:
            return _IDX["v"]
        v = {}
        for base in DOSSIERS_BA:
            try:
                noms = os.listdir(base)
            except OSError:
                continue
            for n in noms:
                m = TMDB.search(n)
                if not m:
                    continue
                f = os.path.join(base, n, "movie-trailer.mp4")
                if int(m.group(1)) not in v and os.path.isfile(f):
                    v[int(m.group(1))] = f
        _IDX.update(t=time.time(), v=v)
        return v


def ba_url(tmdb):
    try:
        return "/w/recap/ba/%d.mp4" % int(tmdb) if int(tmdb or 0) in index_ba() else None
    except (TypeError, ValueError):
        return None


_LOGOS = {"t": 0, "v": {}}
TVDB = re.compile(r"\{tvdb-(\d+)\}")


NOMS_LOGO = {}


def nom_dossier(n):
    """« Arrival (2016) {tmdb-329865} » -> « Arrival » : titre (original) écrit sur le logo, en général."""
    return re.sub(r"\s*(\(\d{4}\))?\s*(\{[^}]*\}\s*)*$", "", n).strip()


def index_logos():
    """{("movie"|"tv", tmdb): chemin de clearlogo.png} (dossiers {tmdb-N} des films ; séries : {tvdb-N} traduit par Sonarr), 10 min."""
    with _V:
        if time.time() - _LOGOS["t"] < 600:
            return _LOGOS["v"]
    v = {}
    try:
        for n in os.listdir(os.path.join(BIB, "movies")):
            m = TMDB.search(n)
            f = os.path.join(BIB, "movies", n, "clearlogo.png")
            if m and os.path.isfile(f):
                v[("movie", int(m.group(1)))] = f
                NOMS_LOGO[("movie", int(m.group(1)))] = nom_dossier(n)
    except OSError:
        pass
    try:
        tv = {int(t.get("tvdbId") or 0): int(t.get("tmdbId") or 0) for t in sys.modules["dispo"].titres_arr("tv")}
    except Exception:
        tv = {}
    try:
        for n in os.listdir(os.path.join(BIB, "tv")):
            m = TVDB.search(n)
            f = os.path.join(BIB, "tv", n, "clearlogo.png")
            if m and tv.get(int(m.group(1))) and os.path.isfile(f):
                v[("tv", tv[int(m.group(1))])] = f
                NOMS_LOGO[("tv", tv[int(m.group(1))])] = nom_dossier(n)
    except OSError:
        pass
    with _V:
        _LOGOS.update(t=time.time(), v=v)
    return v


def profil_spectateur(d):
    """[pur] Une formule courte d'après les chiffres de la période (jamais d'émoji)."""
    h, nf, ne = d.get("heures") or 0, d.get("n_films") or 0, d.get("n_episodes") or 0
    k4 = (d.get("parts") or {}).get("k4") or 0
    g = ((d.get("genres") or [{}])[0] or {}).get("nom") or ""
    if not h:
        return None
    if ne >= 3 * max(1, nf) and ne >= 10:
        t, s = "Marathonien des séries", "%d épisodes : un de plus, toujours un de plus." % ne
    elif nf >= 3 and nf >= ne:
        t, s = "Cinéphile du salon", "%d films : la séance, c'est à la maison." % nf
    elif nf and ne:
        t, s = "Spectateur éclectique", "Des films et des séries, à doses égales."
    else:                                                   # lot Cohérence (1.5) : pas de phrase de répartition quand l'un des deux est à zéro
        n, q = (nf, "film") if nf else (ne, "épisode")
        t, s = "Début de collection", "%d %s%s pour l'instant." % (n, q, "s" if n > 1 else "")
    if k4 >= 50:
        s += " Plus de la moitié du temps en 4K."
    if g:
        s += " Signe particulier : %s." % g.lower()
    return {"titre": t, "texte": s}


def donnees(profil, cle, vue_foyer):
    retro = sys.modules["retro"]
    f_ = sys.modules.get("foyer")
    qui = None if vue_foyer else (f_.donnees(profil) if f_ else "parent")
    d = retro.retro(profil, cle, qui)
    if d.get("absent"):
        return d
    d = json.loads(json.dumps(d, default=str))
    for x in d.get("films") or []:
        x["ba"] = ba_url(x.get("tmdb"))
    d["top_films"] = (d.get("films") or [])[:5]
    d["top_series"] = (d.get("series") or [])[:5]
    d["serie_annee"] = {k: v for k, v in d["top_series"][0].items() if k != "type"} if d["top_series"] else None   # montrée en grand : sans « type », l'affiche d'origine reste
    # mois le plus cinéphile (récap d'une année) : d'après les périodes du même profil
    if d.get("type") == "annee":
        mois = [p for p in d.get("periodes") or [] if len(p.get("cle", "")) == 7 and p["cle"].startswith(d["periode"])]
        d["mois_top"] = max(mois, key=lambda p: p.get("heures") or 0) if len(mois) >= 2 else None
    d["reconstitue"] = bool(d.get("heures_reconstituees"))
    if d.get("soiree") and not d["soiree"].get("mesure"):
        d["soiree"] = None            # plus longue soirée : seulement mesurée
    d["profil_spectateur"] = profil_spectateur(d)
    d["fond"] = next((x["ba"] for x in d["top_films"] if x.get("ba")), None)
    return d


def servir(h, f):
    try:
        taille = os.path.getsize(f)
    except OSError:
        return h.envoyer(404, {"erreur": "absent"})
    deb, fin, code = 0, taille - 1, 200
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", (h.headers.get("Range") or "").strip())
    if m and (m.group(1) or m.group(2)):
        if m.group(1):
            deb = int(m.group(1))
            fin = min(int(m.group(2)), taille - 1) if m.group(2) else taille - 1
        else:
            deb = max(0, taille - int(m.group(2)))
        if deb > fin or deb >= taille:
            h.send_response(416)
            h.send_header("Content-Range", "bytes */%d" % taille)
            h.send_header("Content-Length", "0")
            h.send_header("Connection", "close")
            h.end_headers()
            return
        code = 206
    h.send_response(code)
    h.send_header("Content-Type", "video/mp4")
    h.send_header("Accept-Ranges", "bytes")
    h.send_header("Content-Length", str(fin - deb + 1))
    if code == 206:
        h.send_header("Content-Range", "bytes %d-%d/%d" % (deb, fin, taille))
    h.send_header("Cache-Control", "private, max-age=86400")
    h.send_header("Connection", "close")
    h.end_headers()
    if h.command == "HEAD":
        return
    try:
        with open(f, "rb") as fh:
            fh.seek(deb)
            reste = fin - deb + 1
            while reste > 0:
                b = fh.read(min(262144, reste))
                if not b:
                    break
                h.wfile.write(b)
                reste -= len(b)
    except (BrokenPipeError, ConnectionResetError):
        pass
    h.close_connection = True


def route(h, meth, chemin):
    if meth == "GET" and chemin == "/recap.js":
        with open(os.path.join(APP, "recap.js"), "rb") as f:
            h.envoyer(200, f.read(), "text/javascript")
        return True
    if chemin == "/w/top-maison" and meth == "GET":     # revue design (idée 2) : « Les plus regardés à la maison » (vue Foyer, année en cours)
        if not h.exiger_web():
            return True
        if h.profil_impose() == "enfants" or (sys.modules.get("foyer") and sys.modules["foyer"].qui() and sys.modules["foyer"].enfant(sys.modules["foyer"].qui())):
            h.envoyer(200, {"items": []})
            return True
        an = time.strftime("%Y")
        if time.strftime("%m") == "01" and int(time.strftime("%d")) < 15:
            an = str(int(an) - 1)
        try:
            d = sys.modules["retro"].retro("parent", an, None)
        except Exception:
            d = {}
        it = [{"type": "movie", "tmdb": f.get("tmdb"), "titre": f.get("titre"), "poster": f.get("poster"), "h": f.get("heures") or 0} for f in d.get("films") or [] if f.get("tmdb")]
        it += [{"type": "tv", "tmdb": x.get("tmdb"), "titre": x.get("titre"), "poster": x.get("poster"), "h": x.get("heures") or 0} for x in d.get("series") or [] if x.get("tmdb")]
        it.sort(key=lambda x: -x["h"])
        h.envoyer(200, {"items": it[:10], "annee": an})
        return True
    if chemin == "/w/medias/index" and meth == "GET":     # pwa-suite-20261224 : quels titres ont une bande-annonce locale, un logo
        if not h.exiger_web():
            return True
        lg = index_logos()
        ba, F = sorted(index_ba()), sys.modules.get("filtre_enfants")
        if F and F.actif(h):                    # numéros nus : le filtre commun ne les reconnaît pas
            M = F._marques()
            ba = [i for i in ba if M.get(("movie", i))]
        h.envoyer(200, {"ba": ba, "logos": sorted("%s:%d" % k for k in lg),
                          "noms": {"%s:%d" % k: NOMS_LOGO.get(k, "") for k in lg}})   # revue design 24/12 : logo seulement si son titre est celui affiché
        return True
    ml = re.fullmatch(r"/w/medias/logo/(movie|tv)/(\d{1,9})\.png", chemin)
    if ml and meth == "GET":
        if not h.exiger_web():
            return True
        f = index_logos().get((ml.group(1), int(ml.group(2))))
        if not f:
            h.envoyer(404, {"erreur": "pas de logo"})
            return True
        with open(f, "rb") as fh:
            h.envoyer(200, fh.read(), "image/png")
        return True
    m = re.fullmatch(r"/w/recap/ba/(\d{1,9})\.mp4", chemin)
    if m and meth in ("GET", "HEAD"):
        if not h.exiger_web():
            return True
        f = index_ba().get(int(m.group(1)))
        if not f:
            h.envoyer(404, {"erreur": "pas de bande-annonce locale"})
            return True
        servir(h, f)
        return True
    if chemin != "/w/recap" or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).items()}
    profil = "enfants" if q.get("profil") == "enfants" else "parent"
    pe = q.get("periode") or time.strftime("%Y")
    if not re.fullmatch(r"\d{4}(-(0[1-9]|1[0-2]))?", pe):
        h.envoyer(400, {"erreur": "période invalide (AAAA ou AAAA-MM)"})
        return True
    try:
        h.envoyer(200, donnees(profil, pe, q.get("vue") == "foyer"))
    except Exception as e:
        try:
            sys.modules["retro"].CTX["log"]("recap : %s" % type(e).__name__)
        except Exception:
            pass
        h.envoyer(502, {"erreur": "récap indisponible pour l'instant"})
    return True
