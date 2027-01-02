# -*- coding: utf-8 -*-
"""options : choix explicite « ▶ Regarder maintenant (streaming) » / « ⬇ Télécharger (ajouter à la médiathèque) » (19/12/2026,
chantier portails-20261219), avec qualité, TAILLE, langue et PROVENANCE ; fichiers de la médiathèque (A = AllDebrid, H = disque dur).
Module de media-demandes (stdlib seule), chargé par serveur.py ; s'appuie sur portail.py (règles, fiches) et dispo.py (vérifications).

Routes à jeton (DEMANDES_API_TOKEN, réutilisables par la box) :
  GET  /api/options?type=movie|tv&tmdb=<id>[&saison=<n>][&episode=<n>][&profil=parent|enfants][&verifier=1]
  GET  /api/fichiers?ids=movie:<tmdb>,tv:<tmdb>,tv:<tmdb>:<s>:<e>   (taille, qualité, provenance ; ou ?tout=1 : toute la médiathèque)
  POST /api/telecharger  {type, tmdb, saison?, episode?, profil?}     (film, saison entière ou épisode)
Routes web (identifiants web) : /w/options, /w/fichiers (mêmes paramètres), /w/regarder?type=&tmdb=[&s=&e=][&mode=rapide],
  /w/flux/<id> (lien de lecture temporaire, 40 min, sans identifiants pour VLC/Infuse), POST /w/action action=telecharger.
AUCUNE recherche d'indexeur à l'affichage : options = fichiers Radarr/Sonarr + résultats déjà connus (vérifications de dispo.py,
cache de media-stream /cache). Recherches seulement : verifier=1 (ouverture de la fiche : au plus UNE vérification mise en file,
plafonds de dispo.py), « Regarder maintenant » (media-stream, à la demande) et « Télécharger » (Radarr/Sonarr, à la demande, 1 fois / 15 min / cible)."""
import datetime, http.client, json, os, re, secrets, sys, threading, time, urllib.parse

E = os.environ
CTX = {}
STREAM = E.get("STREAM_URL", "http://stream:8080")
STREAM_TOKEN = E.get("STREAM_API_TOKEN", "")
TTL_FLUX = 2400
ANTI = int(E.get("DEMANDES_ANTI_RELANCE", "900"))
_FLUX, _ANTI, _MEMO = {}, {}, {}
_SEM = threading.Semaphore(2)
PROV = {"A": "Lu en streaming", "H": "Sur disque dur (pool WD ou Trident)"}
LANG = {"multi": "MULTi (VF + VO)", "vostfr": "VO + sous-titres FR", "vo": "VO", "vf": "VF seule"}
GET_W = {"/w/options", "/w/fichiers", "/w/regarder"}
GET_API = {"/api/options", "/api/fichiers"}


_LOCK = threading.Lock()   # REVUE-CODE M-6 : _MEMO et _FLUX partagés entre les fils de ThreadingHTTPServer


def init(ctx):
    CTX.update(ctx)


def ok_enfants_complet(genre, tmdb):
    """Profil Enfants : règles TMDb (portail.ok_enfants) + classification du film (comme tv.titre_ok_enfants)."""
    t = sys.modules.get("tv")
    if t:
        return t.titre_ok_enfants(genre, tmdb)
    return P().ok_enfants(genre, tmdb)


def P():
    return sys.modules["portail"]


def D():
    return CTX["dispo"]


def log(m):
    CTX["log"]("options : " + m)


def memo(cle, ttl, f):
    c = _MEMO.get(cle)
    if c and time.time() - c[0] < ttl:
        return c[1]
    v = f()
    with _LOCK:
        _MEMO[cle] = (time.time(), v)
        if len(_MEMO) > 400:
            for k in sorted(list(_MEMO), key=lambda k: _MEMO[k][0] if k in _MEMO else 0)[:150]:
                _MEMO.pop(k, None)
    return v


# ---------------------------------------------------------------- libellés : qualité, taille, provenance
def taille_txt(o):
    try:
        o = float(o or 0)
    except (TypeError, ValueError):
        return ""
    if o <= 0:
        return ""
    return ("%.1f Go" % (o / 1e9)).replace(".", ",") if o >= 1e9 else "%d Mo" % max(1, round(o / 1e6))


def audio_txt(nom, audio=""):
    n, a = (nom or "").lower(), (audio or "").lower()
    if re.search(r"dts[ ._-]?x\b", n) or "dts-x" in a or "dts:x" in a:
        return "DTS:X"
    base = "TrueHD" if ("truehd" in n or "truehd" in a) else "DTS-HD MA" if (re.search(r"dts[ ._-]?hd", n) or "dts-hd" in a) else \
        "DTS" if (re.search(r"\bdts\b", n) or a.startswith("dts")) else "DD+" if (re.search(r"e-?ac-?3|ddp|dd\+", n) or "eac3" in a) else \
        "DD" if (re.search(r"\b(ac-?3|dd5|dd2|dd)\b", n) or a == "ac3") else "AAC" if ("aac" in n or "aac" in a) else ""
    return (base + " Atmos").strip() if ("atmos" in n or "atmos" in a) else base


def video_txt(nom, res=0, hdr=""):
    b = P().tech(res or 0, "", hdr or "", "", nom or "")
    r = "2160p" if "4K" in b else "1080p" if (res == 1080 or re.search(r"1080p", nom or "", re.I)) else \
        "720p" if (res == 720 or re.search(r"720p", nom or "", re.I)) else ("%dp" % res if res else "")
    if re.search(r"\bremux\b", nom or "", re.I):
        r = (r + " Remux").strip()
    h = next((x for x in b if x in ("DV FEL", "DV MEL", "Dolby Vision", "HDR10+", "HDR10")), "")
    return " ".join(x for x in (r, "DV" if h == "Dolby Vision" else h) if x)


def qualite_txt(nom, taille=0, res=0, hdr="", audio=""):
    return " · ".join(x for x in (video_txt(nom, res, hdr), audio_txt(nom, audio), taille_txt(taille)) if x)


def langue_release(nom):
    try:
        return D().langue_release(nom or "")
    except Exception:
        return None


def provenance(chemin):
    """A = lien symbolique vers AllDebrid (/mnt/debrid) ; H = fichier réel (pool WD, Trident) ; None = inconnu."""
    p = os.path.normpath(chemin or "")
    if not chemin:
        return None
    if p.startswith("/mnt/debrid"):
        return "A"
    if p.startswith("/data/library/"):
        try:
            if os.path.islink(p):
                return "A" if "debrid" in os.readlink(p) else "H"
            return "H" if os.path.exists(p) else None
        except OSError:
            return None
    if p.startswith("/data/trident/"):          # Trident monté en lecture seule sous /mnt/trident (compose, 19/12) : 70 films y sont des liens AllDebrid
        q = "/mnt/trident/" + p[len("/data/trident/"):]
        try:
            if os.path.islink(q):
                return "A" if "debrid" in os.readlink(q) else "H"
            return "H" if os.path.exists(q) else None      # 02/01/2027 : disque démonté ou illisible = inconnu (avant : « H », donc plus de « Garder »)
        except OSError:
            return None
    return "H"          # disques locaux


ST_NOMS = {"fre": "français", "fra": "français", "fr": "français", "french": "français", "eng": "anglais", "en": "anglais", "english": "anglais",
           "ger": "allemand", "deu": "allemand", "de": "allemand", "ita": "italien", "it": "italien", "spa": "espagnol", "es": "espagnol",
           "jpn": "japonais", "ja": "japonais", "por": "portugais", "pt": "portugais", "dut": "néerlandais", "nld": "néerlandais"}
ST_FR = ("fre", "fra", "fr", "french")


def srt_voisins(chemin):
    """Langues des .srt posés à côté de la vidéo (Bazarr : « nom.fr.srt », « nom.fre.forced.srt »…). Lecture du dossier seulement."""
    try:
        h = chemin
        for a, b in (("/data/trident/films/", "/mnt/trident/films/"), ("/data/trident/series/", "/mnt/trident/series/")):
            if h.startswith(a):
                h = b + h[len(a):]
        d, base = os.path.split(h)
        racine = os.path.splitext(base)[0]
        out = []
        for n in os.listdir(d):
            if n.startswith(racine) and n.lower().endswith(".srt"):
                parts = n[len(racine):].lower().split(".")
                out += [x for x in parts if x in ST_NOMS]
        return out
    except OSError:
        return []


def infos_sous_titres(subs, langues, chemin):
    """-> (codes, texte d'alerte ou ""). Alerte seulement quand il n'y a ni audio français ni sous-titres français."""
    codes = [x.strip().lower() for x in re.split(r"[/,]", subs or "") if x.strip()]
    codes += srt_voisins(chemin or "")
    audio = [x.strip().lower() for x in re.split(r"[/,]", langues or "") if x.strip()]
    if any(x in ST_FR for x in audio) or any(x in ST_FR for x in codes):
        return codes, ""
    noms = []
    for x in codes:
        n = ST_NOMS.get(x, x)
        if n not in noms:
            noms.append(n)
    return codes, ("Pas de sous-titres français : sous-titres %s seulement" % ", ".join(noms[:3])) if noms else "Pas de sous-titres français (aucun sous-titre)"


def fiche_fichier(nom, taille, chemin, res=0, hdr="", audio="", langues="", sous_titres=""):
    pv = provenance(chemin)
    st, st_alerte = infos_sous_titres(sous_titres, langues, chemin)
    return {"qualite": qualite_txt(nom, taille, res, hdr, audio), "video": video_txt(nom, res, hdr), "audio": audio_txt(nom, audio),
            "taille": int(taille or 0), "taille_txt": taille_txt(taille), "provenance": pv, "provenance_txt": PROV.get(pv, ""),
            "langues": langues or "", "release": (nom or "")[:160], "sous_titres": st, "st_alerte": st_alerte}


def fichier_film(t):
    f = (t or {}).get("movieFile") or {}
    if not t or not t.get("hasFile") or not f:
        return None
    mi = f.get("mediaInfo") or {}
    q = (f.get("quality") or {}).get("quality") or {}
    nom = " ".join(x for x in (f.get("sceneName"), f.get("relativePath")) if x)
    return fiche_fichier(nom, f.get("size"), f.get("path") or os.path.join(t.get("path") or "", f.get("relativePath") or ""),
                         q.get("resolution") or 0, mi.get("videoDynamicRangeType") or "", mi.get("audioCodec") or "", mi.get("audioLanguages") or "", mi.get("subtitles") or "")


def fichier_episode(f, serie):
    mi = f.get("mediaInfo") or {}
    q = (f.get("quality") or {}).get("quality") or {}
    nom = " ".join(x for x in (f.get("sceneName"), f.get("relativePath")) if x)
    return fiche_fichier(nom, f.get("size"), f.get("path") or os.path.join(serie.get("path") or "", f.get("relativePath") or ""),
                         q.get("resolution") or 0, mi.get("videoDynamicRangeType") or "", mi.get("audioCodec") or "", mi.get("audioLanguages") or "", mi.get("subtitles") or "")


# ---------------------------------------------------------------- lectures Radarr / Sonarr / media-stream (mémoire courte)
def arr_titre(genre, tmdb):
    return next((x for x in D().titres_arr(genre) if x.get("tmdbId") == tmdb), None)


def episodes_sonarr(sid):
    def f():
        eps = CTX["arr"]("tv", "episode?seriesId=%d" % sid) or []
        fic = {x["id"]: x for x in CTX["arr"]("tv", "episodefile?seriesId=%d" % sid) or []}
        return eps, fic
    return memo("eps:%d" % sid, 45, f)


def stream_cache(genre, tmdb, s=None):
    """Résultats déjà résolus par media-stream (aucune recherche) -> liste."""
    if not STREAM_TOKEN:
        return []
    def f():
        u = urllib.parse.urlsplit(STREAM)
        c = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=5)
        try:
            q = {"type": genre, "tmdb": tmdb}
            if s is not None:
                q["s"] = s
            c.request("GET", "/cache?" + urllib.parse.urlencode(q), headers={"Authorization": "Bearer " + STREAM_TOKEN})
            r = c.getresponse()
            d = json.loads(r.read() or b"{}")
        finally:
            c.close()
        return d.get("items") or []
    try:
        return memo("sc:%s:%d:%s" % (genre, tmdb, s), 60, f)
    except Exception as e:
        log("media-stream /cache : %s" % type(e).__name__)
        return []


def sans_allegees(liste):
    """Lot F (A1) : retire les versions allégées d'une liste d'options -> (liste, nombre écarté)."""
    vl = sys.modules.get("versions_lib")
    garde = [x for x in liste if not (vl and vl.est_allegee(x.get("release")))]
    return garde, len(liste) - len(garde)


def opt_release(nom, taille, langue, source, recommande=False, **extra):
    lg = langue or langue_release(nom)
    d = {"release": (nom or "")[:160], "qualite": qualite_txt(nom, taille), "video": video_txt(nom), "audio": audio_txt(nom),
         "taille": int(taille or 0), "taille_txt": taille_txt(taille), "langue": lg, "langue_txt": LANG.get(lg, ""), "source": source,
         "provenance": "A", "recommande": recommande}
    d.update(extra)
    return d


# ---------------------------------------------------------------- options d'un titre
def options(genre, tmdb, profil="parent", saison=None, episode=None, verifier=False):
    dispo, p = D(), P()
    t = arr_titre(genre, tmdb)
    try:
        m = dispo.meta(genre, tmdb)
    except Exception:
        m = {}
    genres = m.get("genres") or (t or {}).get("genres") or []
    lc = p.code_langue(m) if m else (p.code_langue(t) if t else "")
    sortie = {"type": genre, "tmdb": tmdb, "titre": m.get("titre") or (t or {}).get("title") or "", "annee": m.get("annee") or (t or {}).get("year"),
              "langue_prevue": p.langue_prevue(genres, lc, profil), "vise": p.VISE.get(profil, ""), "profil": profil, "legende": PROV,
              "maj": int(time.time())}
    if profil == "enfants" and not p.ok_enfants(genre, tmdb, sortie["titre"]):
        sortie.update(refuse=True, message="Profil Enfants : titre réservé au profil Parent.")
        return sortie
    sortie.update(_film(tmdb, t, m, profil, verifier) if genre == "movie" else _serie(tmdb, t, m, profil, saison, episode, verifier))
    if genre == "movie":   # pwa-suite-20261224 (lot E) : deux versions gardées (station 2d23f96) ; fichier absent : rien
        g = sys.modules.get("gardees")
        vg = g.pour_fiche(tmdb, profil, sortie.get("langue_prevue")) if g else None
        if vg and "versions_ici" not in sys.modules:   # lot Versions (26/12) : un seul endroit, le bloc « Tes versions » (versions_ici.js)
            sortie["versions_gardees"] = vg
    return sortie


def _statut(genre, tmdb, verifier):
    dispo = D()
    try:
        return (dispo.statut(genre, tmdb, 0) if verifier else dispo.statut_cache(genre, tmdb)) or {}
    except Exception:
        return {}


def _film(tmdb, t, m, profil, verifier):
    s = _statut("movie", tmdb, verifier)
    bib = fichier_film(t)
    # « Regarder » : résultats exacts de media-stream s'il les a déjà, sinon la meilleure version vérifiée par dispo.py (estimation)
    sc = sorted(stream_cache("movie", tmdb), key=lambda x: x.get("mode") != "qualite")
    st = [opt_release(x.get("release"), x.get("taille"), x.get("langue"), "media-stream", i == 0, mode=x.get("mode"), verifie_le=x.get("quand"))
          for i, x in enumerate(sc)]
    connus = [x for x in (s.get("options") or []) if x.get("release")] or ([{"release": s.get("release"), "taille": s.get("taille"), "langue": s.get("langue")}]
                                                                          if s.get("code") == "dispo" and s.get("release") else [])
    est = [opt_release(x["release"], x.get("taille"), x.get("langue"), "verification", i == 0, estime=True, verifie_le=s.get("verifie"))
           for i, x in enumerate(connus)]
    st, n1 = sans_allegees(st)
    est, n2 = sans_allegees(est)
    n_leg = max(n1 + n2, int(s.get("allegees_ecartees") or 0))
    code = "bib" if bib else s.get("code") or ("encours" if t else "")
    pas_sorti = code in ("bientot", "cinema")
    regarder = {"possible": bool(st or est or bib) and not pas_sorti, "options": st or est[:3], "allegees_ecartees": n_leg,
                "note": "Lecture immédiate en streaming (aucun téléchargement)."}
    if pas_sorti:
        regarder["raison"] = s.get("detail") or "Pas encore sorti."
    elif not regarder["possible"]:
        regarder["raison"] = "Aucune version conforme en cache pour l'instant" if code == "indispo" else \
            "Vérification en cours" if code == "verif" else "Pas encore vérifié : « Regarder maintenant » lance la recherche."
        regarder["possible"] = code not in ("indispo",)          # recherche à la demande (media-stream)
    tele = {"possible": False}
    if bib:
        tele.update(present=True, fichier=bib, message="Déjà dans ta médiathèque.", ameliorer=profil != "enfants")
        # versions-choix-complet-20270102 : état du ticket « meilleure qualité » de ce film (même source que amel_item : « En cours de téléchargement »)
        if profil != "enfants":
            try:
                am = next((x for x in CTX["demandes"]() if x.get("type") == "movie" and x.get("tmdb") == tmdb and x.get("amelioration")), None)
            except Exception as e:
                CTX["log"]("options : état de la recherche de meilleure qualité illisible (%s)" % type(e).__name__)
                am = None
            if am:
                tele["amelioration"] = {"etat": am.get("etat") or "", "code": am.get("code") or "", "progres": int(am.get("progres") or 0),
                                        "en_cours": am.get("code") not in ("disponible", "echec")}
    elif t:
        d = next((x for x in CTX["demandes"]() if x["type"] == "movie" and x.get("tmdb") == tmdb), None)
        tele.update(en_cours=True, message=(d or {}).get("etat") or ("Surveillé : téléchargement automatique à la sortie." if pas_sorti else "Demandé."),
                    progres=(d or {}).get("progres"), relancer=not pas_sorti)
    elif code == "dispo":
        tele.update(possible=True, options=(est or st)[:3],
                    message="La médiathèque prend la meilleure version conforme (DV FEL > MEL > P8 > HDR10 ; TrueHD Atmos / DTS:X ; règles de langue). Taille et qualité : estimation d'après la dernière vérification.")
    elif pas_sorti:
        tele.update(surveiller=True, message=(s.get("detail") or "Pas encore sorti") + ". « Me prévenir » : téléchargement automatique à la sortie.")
    elif code == "indispo":
        tele.update(surveiller=True, message="Sorti, mais pas encore disponible en bonne qualité et dans la bonne langue. « Me prévenir » : téléchargement dès qu'une version conforme existe.")
    else:
        tele.update(possible=True, message="Pas encore vérifié : la demande lance la recherche.")
    return {"code": code, "detail": s.get("detail") or "", "regarder": regarder, "telecharger": tele, "fichier": bib, "arr_id": (t or {}).get("id") if bib else None}


def _saisons(tmdb, t):
    if t:
        return [{"n": x["seasonNumber"], "episodes": (x.get("statistics") or {}).get("totalEpisodeCount") or (x.get("statistics") or {}).get("episodeCount") or 0,
                 "fichiers": (x.get("statistics") or {}).get("episodeFileCount") or 0, "taille": (x.get("statistics") or {}).get("sizeOnDisk") or 0,
                 "taille_txt": taille_txt((x.get("statistics") or {}).get("sizeOnDisk")), "surveillee": bool(x.get("monitored"))}
                for x in sorted(t.get("seasons") or [], key=lambda x: x["seasonNumber"]) if x["seasonNumber"] > 0]
    try:
        d = P().detail_ombi("tv", tmdb)
    except Exception:
        d = {}
    return [{"n": x["seasonNumber"], "episodes": len(x.get("episodes") or []), "fichiers": 0, "taille": 0, "taille_txt": "", "surveillee": False}
            for x in sorted(d.get("seasonRequests") or [], key=lambda x: x["seasonNumber"]) if x.get("seasonNumber")]


def _serie(tmdb, t, m, profil, saison, episode, verifier):
    a = datetime.date.today()
    s0 = _statut("tv", tmdb, verifier)
    saisons = _saisons(tmdb, t)
    if saison is None and saisons:          # par défaut : dernière saison qui a des fichiers, sinon la 1re
        avec = [x["n"] for x in saisons if x["fichiers"]]
        saison = avec[-1] if avec else saisons[0]["n"]
    eps = []
    trident = bool(t) and not str(t.get("path") or "").startswith("/data/library/tv/")
    sc = {(x["s"], x["e"]): x for x in sorted(stream_cache("tv", tmdb, saison), key=lambda x: x.get("mode") == "qualite")} if saison is not None else {}
    if t and saison is not None:
        liste, fic = episodes_sonarr(t["id"])
        for e in sorted((x for x in liste if x["seasonNumber"] == saison), key=lambda x: x["episodeNumber"]):
            f = fic.get(e.get("episodeFileId")) if e.get("hasFile") else None
            eps.append({"s": saison, "e": e["episodeNumber"], "eid": e["id"], "titre": e.get("title") or "", "date": (e.get("airDate") or "")[:10],
                        "surveille": bool(e.get("monitored")), "fichier": fichier_episode(f, t) if f else None, "resume": (e.get("overview") or "")[:400]})
    elif saison is not None:
        try:
            d = P().detail_ombi("tv", tmdb)
        except Exception:
            d = {}
        for sr in d.get("seasonRequests") or []:
            if sr.get("seasonNumber") == saison:
                for e in sorted(sr.get("episodes") or [], key=lambda x: x["episodeNumber"]):
                    eps.append({"s": saison, "e": e["episodeNumber"], "titre": e.get("title") or "", "date": (e.get("airDate") or "")[:10],
                                "surveille": False, "fichier": None})
    for e in eps:
        dt = P().jour(e["date"])
        e["diffuse"] = bool(dt and dt <= a)
        e["date_fr"] = P().court(dt) if dt else ""
        x = sc.get((e["s"], e["e"]))
        e["regarder"] = {"possible": e["diffuse"], "option": opt_release(x.get("release"), x.get("taille"), x.get("langue"), "media-stream", True)
                         if x and not (sys.modules.get("versions_lib") and sys.modules["versions_lib"].est_allegee(x.get("release"))) else None}   # lot F
        e["telecharger"] = {"possible": e["diffuse"] and not e["fichier"] and not trident, "en_attente": e["surveille"] and not e["fichier"] and e["diffuse"]}
    if episode is not None:
        eps = [e for e in eps if e["e"] == episode]
    manquants = [e for e in eps if e["diffuse"] and not e["fichier"]]
    est = []
    if s0.get("code") == "dispo" and s0.get("release") and not (sys.modules.get("versions_lib") and sys.modules["versions_lib"].est_allegee(s0["release"])):
        est = [opt_release(s0["release"], s0.get("taille"), s0.get("langue"), "verification", True, estime=True, verifie_le=s0.get("verifie"),
                           portee="épisode 1 de la saison 1 (repère de qualité de la série)")]
    code = "bib" if t and (t.get("statistics") or {}).get("episodeFileCount") else s0.get("code") or ("encours" if t else "")
    msg = ""
    if not eps and saison is not None:
        msg = "Aucun épisode connu pour cette saison."
    elif eps and not any(e["diffuse"] for e in eps):
        msg = "Pas encore diffusé%s : « Me prévenir » télécharge chaque épisode à sa sortie." % (" (1er épisode le %s)" % eps[0]["date_fr"] if eps[0]["date_fr"] else "")
    elif trident:
        msg = "Série gardée sur le disque de la maison : les épisodes manquants ne se demandent pas ici."
    return {"code": code, "detail": s0.get("detail") or "", "saisons": saisons, "saison": saison, "episodes": eps,
            "telecharger_saison": {"possible": bool(manquants) and not trident and episode is None, "manquants": len(manquants)},
            "reference_qualite": est, "message": msg, "suivie": bool(t and t.get("monitored")), "trident": trident,
            "taille_totale": taille_txt((t or {}).get("statistics", {}).get("sizeOnDisk")) if t else ""}


# ---------------------------------------------------------------- fichiers (taille + provenance) pour les listes de la page et de la box
def fichiers(ids):
    """ids : ['movie:603', 'tv:1399', 'tv:1399:1:8'] -> {id: {taille_txt, provenance, qualite} | None}."""
    sortie = {}
    films = {x.get("tmdbId"): x for x in D().titres_arr("movie")}
    series = {x.get("tmdbId"): x for x in D().titres_arr("tv")}
    try:
        file_m = {x.get("movieId"): x for x in D().file_arr("movie") or []}
    except Exception:   # pwa-suite-20261224 : file d'attente illisible : les tailles des fichiers déjà là restent données
        file_m = {}
    file_t = {}
    try:
        file_q = D().file_arr("tv") or []
    except Exception:
        file_q = []
    for x in file_q:
        file_t.setdefault(x.get("seriesId"), []).append(x)
    for k in ids[:200]:
        p = k.split(":")
        try:
            genre, tmdb = p[0], int(p[1])
        except (IndexError, ValueError):
            continue
        if genre == "movie":
            t = films.get(tmdb)
            f = fichier_film(t)
            if not f and t and file_m.get(t["id"]):
                q = file_m[t["id"]]
                f = {"taille": q.get("size") or 0, "taille_txt": taille_txt(q.get("size")), "provenance": "A", "telechargement": True,
                     "qualite": qualite_txt(q.get("title") or "", q.get("size"))}
            sortie[k] = f
        elif genre == "tv":
            t = series.get(tmdb)
            if not t:
                sortie[k] = None
                continue
            if len(p) >= 4:
                if not (str(p[2]).isdigit() and str(p[3]).isdigit()):   # REVUE-CODE M-7 : un id mal formé n'abîme pas toute la réponse
                    sortie[k] = None
                    continue
                try:
                    liste, fic = episodes_sonarr(t["id"])
                except Exception as ex:   # pwa-suite-20261224 : Sonarr occupé (HTTP 500 le 24/12 à 12:40, 10 fois) : cet épisode sans taille, pas un 502
                    log("fichiers : épisodes de la série %s illisibles (%s)" % (t.get("id"), type(ex).__name__))
                    sortie[k] = None
                    continue
                e = next((x for x in liste if x["seasonNumber"] == int(p[2]) and x["episodeNumber"] == int(p[3])), None)
                f = fic.get(e.get("episodeFileId")) if e and e.get("hasFile") else None
                sortie[k] = fichier_episode(f, t) if f else None
                continue
            st = t.get("statistics") or {}
            q = file_t.get(t["id"]) or []
            pv = "H" if not str(t.get("path") or "").startswith("/data/library/") else serie_provenance(t)
            sortie[k] = {"taille": st.get("sizeOnDisk") or 0, "taille_txt": taille_txt(st.get("sizeOnDisk")), "provenance": pv,
                         "episodes": CTX["dispo"].episodes_txt(t) if hasattr(CTX.get("dispo"), "episodes_txt") else "%d" % (st.get("episodeFileCount") or 0),
                         "telechargement_txt": taille_txt(sum(x.get("size") or 0 for x in q)) if q else ""} if (st.get("sizeOnDisk") or q) else None
    return sortie


def serie_provenance(t):
    def f():
        _, fic = episodes_sonarr(t["id"])
        pv = {provenance(x.get("path")) for x in list(fic.values())[:12]} - {None}
        return "A" if pv == {"A"} else "H" if pv == {"H"} else ("A+H" if pv else None)
    return memo("pv:%d" % t["id"], 1800, f)


def fichiers_tout():
    """Toute la médiathèque Radarr/Sonarr : {movie: {tmdb: {...}}, tv: {tmdb: {...}}} (mémoire 15 min)."""
    def f():
        out = {"movie": {}, "tv": {}}
        for t in D().titres_arr("movie"):
            x = fichier_film(t)
            if x and t.get("tmdbId"):
                out["movie"][str(t["tmdbId"])] = {k: x[k] for k in ("taille", "taille_txt", "provenance", "qualite")}
        for t in D().titres_arr("tv"):
            st = t.get("statistics") or {}
            if st.get("sizeOnDisk") and t.get("tmdbId"):
                out["tv"][str(t["tmdbId"])] = {"taille": st["sizeOnDisk"], "taille_txt": taille_txt(st["sizeOnDisk"]),
                                               "provenance": "H" if not str(t.get("path") or "").startswith("/data/library/") else serie_provenance(t),
                                               "episodes": CTX["dispo"].episodes_txt(t) if hasattr(CTX.get("dispo"), "episodes_txt") else "%d" % (st.get("episodeFileCount") or 0)}
        out["maj"] = int(time.time())
        out["legende"] = PROV
        return out
    return memo("tout", 900, f)


# ---------------------------------------------------------------- « Regarder maintenant » (media-stream, à la demande) et lien de lecture
def regarder(genre, tmdb, s=0, e=0, mode="qualite"):
    if not STREAM_TOKEN:
        return {"ok": False, "message": "lecture en streaming non configurée"}
    if not _SEM.acquire(timeout=5):
        return {"ok": False, "message": "deux lectures sont déjà en préparation : réessaie dans un instant"}
    try:
        q = {"type": "movie" if genre == "movie" else "episode", "tmdb": tmdb, "mode": "rapide" if mode == "rapide" else "qualite"}
        if genre == "tv":
            q.update(s=s, e=e)
        u = urllib.parse.urlsplit(STREAM)
        c = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=250)
        try:
            c.request("GET", "/stream?" + urllib.parse.urlencode(q), headers={"Authorization": "Bearer " + STREAM_TOKEN})
            r = c.getresponse()
            d = json.loads(r.read() or b"{}")
        finally:
            c.close()
    except (OSError, ValueError):
        return {"ok": False, "message": "service de streaming injoignable"}
    finally:
        _SEM.release()
    if not d.get("ok") or not str(d.get("url") or "").startswith("http"):
        return {"ok": False, "message": d.get("erreur") or "aucune version prête en streaming pour l'instant"}
    _MEMO.pop("sc:%s:%d:%s" % (genre, tmdb, None), None)
    _MEMO.pop("sc:%s:%d:%s" % (genre, tmdb, s if genre == "tv" else None), None)
    ident = secrets.token_urlsafe(18)
    with _LOCK:
        for k in [k for k, v in list(_FLUX.items()) if v[1] < time.time()]:
            _FLUX.pop(k, None)
        _FLUX[ident] = (d["url"], time.time() + TTL_FLUX)
    nom = d.get("release") or d.get("fichier") or ""
    return {"ok": True, "release": nom[:160], "qualite": qualite_txt(nom, d.get("taille")), "taille_txt": taille_txt(d.get("taille")),
            "langue": d.get("langue"), "langue_txt": LANG.get(d.get("langue"), ""), "indication": d.get("indication") or "",
            "alternative_rapide": bool(d.get("alternative_rapide")), "lien": "/w/flux/" + ident, "valable_min": TTL_FLUX // 60, "provenance": "A"}


def flux(h, ident):   # pwa-vlc-20261222 : remplacée au démarrage par vlc.flux (liens gardés sur disque, 3 h, HEAD, redirections résolues, refus journalisés)
    v = _FLUX.get(ident)
    if not v or v[1] < time.time():
        return h.envoyer(404, {"erreur": "lien de lecture expiré : relance « Regarder maintenant »"})
    h.send_response(302)
    h.send_header("Location", v[0])
    h.send_header("Cache-Control", "no-store")
    h.send_header("Content-Length", "0")
    h.end_headers()


# ---------------------------------------------------------------- « Télécharger » : film, saison ou épisode
def anti(cle):
    d = _ANTI.get(cle, 0)
    if time.time() - d < ANTI:
        return int((ANTI - (time.time() - d)) / 60) + 1
    _ANTI[cle] = time.time()
    for k in [k for k, v in list(_ANTI.items()) if time.time() - v > ANTI]:
        _ANTI.pop(k, None)
    return 0


def telecharger(genre, tmdb, profil="parent", saison=None, episode=None):
    arr, p = CTX["arr"], P()
    if genre == "movie":
        t = arr_titre("movie", tmdb)
        if not t:
            ok, msg = p.ajouter("movie", tmdb, "demander", profil)
            D()._C.pop("arr:movie", None)
            return {"ok": ok, "message": msg}
        if t.get("hasFile"):
            return {"ok": False, "message": "Déjà dans ta médiathèque (utilise « Meilleure qualité » pour la remplacer)."}
        r = anti(("movie", tmdb))
        if r:
            return {"ok": False, "refuse": True, "message": "Recherche déjà lancée il y a peu : nouvel essai possible dans %d min." % r}
        arr("movie", "command", "POST", {"name": "MoviesSearch", "movieIds": [t["id"]]})
        CTX["journaliser"]("web", "movie", t.get("title"), "recherche (télécharger)")
        return {"ok": True, "message": "Recherche lancée pour « %s ». Suivi dans « En cours »." % t.get("title")}
    # série : épisode ou saison
    if saison is None:
        return {"ok": False, "message": "Choisis une saison ou un épisode."}
    t = arr_titre("tv", tmdb)
    if t and not str(t.get("path") or "").startswith("/data/library/tv/"):
        return {"ok": False, "refuse": True, "message": "Série gardée sur le disque de la maison : ses épisodes ne se demandent pas ici."}
    if not t:
        if profil == "enfants" and not p.ok_enfants("tv", tmdb):
            return {"ok": False, "refuse": True, "message": "Profil Enfants : seuls les dessins animés et les titres familiaux peuvent être demandés ici."}
        r = arr("tv", "series/lookup?term=" + urllib.parse.quote("tmdb:%d" % tmdb)) or []
        t0 = r[0] if r else None
        if not t0 or not t0.get("title"):
            return {"ok": False, "message": "Série introuvable (TMDb %d)." % tmdb}
        noms = {v: k for k, v in CTX["profils"]("tv").items()}
        pnom = p.PROFIL_ENFANTS if profil == "enfants" else p.PROFILS["tv"]
        pid = noms.get(pnom) or noms.get(p.PROFILS["tv"])
        if pid is None:
            return {"ok": False, "message": "Profil de qualité « %s » introuvable." % pnom}
        t0.update({"qualityProfileId": pid, "rootFolderPath": p.RACINES["tv"], "monitored": True, "seasonFolder": True,
                   "addOptions": {"monitor": "none", "searchForMissingEpisodes": False, "searchForCutoffUnmetEpisodes": False}})
        if profil == "enfants":
            t0["tags"] = sorted(set(t0.get("tags") or []) | {p.etiquette_enfants("tv")})
        t = arr("tv", "series", "POST", t0)
        D()._C.pop("arr:tv", None)      # fiabilité 22/12 : sinon une 2e demande dans les 20 s ré-ajoutait la série (HTTP 400 « déjà ajoutée »)
        CTX["journaliser"]("web" + ("-enfants" if profil == "enfants" else ""), "tv", t.get("title"), "ajoutée sans épisode surveillé (télécharger S%02d%s)" % (saison, "E%02d" % episode if episode else ""))
        time.sleep(1.5)        # Sonarr crée la liste des épisodes juste après l'ajout
        _MEMO.pop("eps:%d" % t["id"], None)
    a = datetime.date.today().isoformat()
    liste = CTX["arr"]("tv", "episode?seriesId=%d" % t["id"]) or []
    cibles = [x for x in liste if x["seasonNumber"] == saison and (episode is None or x["episodeNumber"] == episode)]
    diffuses = [x for x in cibles if (x.get("airDate") or "9999") <= a]
    manquants = [x for x in diffuses if not x.get("hasFile")]
    if not cibles:
        return {"ok": False, "message": "Épisode pas encore connu de la médiathèque (réessaie dans une minute)."}
    if not manquants:
        if not diffuses:
            ids = [x["id"] for x in cibles]
            arr("tv", "episode/monitor", "PUT", {"episodeIds": ids, "monitored": True})
            _MEMO.pop("eps:%d" % t["id"], None)
            return {"ok": True, "message": "Pas encore diffusé : %s surveillé%s, téléchargement automatique à la sortie." % (
                "l'épisode est" if episode else "les %d épisodes sont" % len(ids), "" if episode else "s")}
        futurs = [x["id"] for x in cibles if (x.get("airDate") or "9999") > a and not x.get("monitored")]   # REVUE-CODE M-10
        if futurs:
            arr("tv", "episode/monitor", "PUT", {"episodeIds": futurs, "monitored": True})
            _MEMO.pop("eps:%d" % t["id"], None)
            return {"ok": True, "message": "Déjà dans ta médiathèque pour les épisodes diffusés ; %d épisode%s à venir surveillé%s (téléchargement à la sortie)." % (
                len(futurs), "s" if len(futurs) > 1 else "", "s" if len(futurs) > 1 else "")}
        return {"ok": False, "message": "Déjà dans ta médiathèque."}
    r = anti(("tv", tmdb, saison, episode))
    if r:
        return {"ok": False, "refuse": True, "message": "Recherche déjà lancée il y a peu : nouvel essai possible dans %d min." % r}
    ids = [x["id"] for x in cibles]
    arr("tv", "episode/monitor", "PUT", {"episodeIds": ids, "monitored": True})
    if not t.get("monitored"):
        t2 = arr("tv", "series/%d" % t["id"])
        t2["monitored"] = True
        arr("tv", "series/%d" % t["id"], "PUT", t2)
    if episode is None and len(manquants) > 1:
        arr("tv", "command", "POST", {"name": "SeasonSearch", "seriesId": t["id"], "seasonNumber": saison})
        quoi = "saison %d (%d épisodes)" % (saison, len(manquants))
    else:
        arr("tv", "command", "POST", {"name": "EpisodeSearch", "episodeIds": [x["id"] for x in manquants]})
        quoi = "S%d · É%d" % (saison, manquants[0]["episodeNumber"])   # vague 3 lot 12 (constat 16)
    _MEMO.pop("eps:%d" % t["id"], None)
    CTX["vider_cache"]()
    CTX["journaliser"]("web" + ("-enfants" if profil == "enfants" else ""), "tv", t.get("title"), "télécharger %s" % quoi)
    return {"ok": True, "message": "Téléchargement demandé : « %s » %s. Suivi dans « En cours »." % (t.get("title"), quoi)}


def action(c):
    """Pré-traitement de POST /w/action : « telecharger ». -> dict ou None."""
    if c.get("action") != "telecharger":
        return None
    genre, profil = c.get("type"), ("enfants" if c.get("profil") == "enfants" else "parent")
    try:
        tmdb = int(c.get("tmdb"))
        saison = int(c["saison"]) if c.get("saison") not in (None, "") else None
        episode = int(c["episode"]) if c.get("episode") not in (None, "") else None
    except (TypeError, ValueError):
        return {"ok": False, "message": "Cette demande n'a pas été comprise."}
    if genre not in ("movie", "tv"):
        return {"ok": False, "message": "Cette demande n'a pas été comprise."}
    if profil == "enfants" and not ok_enfants_complet(genre, tmdb):   # REVUE-CODE I-1 (registre-20261219) : films ET séries (même déjà dans Sonarr)
        return {"ok": False, "refuse": True, "message": "Profil Enfants : seuls les dessins animés et les titres familiaux peuvent être demandés ici."}
    try:
        return telecharger(genre, tmdb, profil, saison, episode)
    except Exception as e:
        log("télécharger : %s" % (e if isinstance(e, (CTX["Erreur"], D().Erreur)) else type(e).__name__))
        return {"ok": False, "cause": "demande", "message": "La demande n'est pas partie. Rien n'a été enregistré."}   # lot « erreurs et mots » (G1) : le détail est au journal (ligne du dessus)


# ---------------------------------------------------------------- aiguillage (appelé par serveur.do_GET / do_POST)
def _q(h):
    return {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).items()}


def _ent(q, k):
    v = q.get(k, "")
    return int(v) if str(v).isdigit() else None


def route(h, meth, chemin):
    """-> True si la requête a été traitée."""
    if meth == "GET" and chemin.startswith("/w/flux/"):
        m = re.fullmatch(r"/w/flux/([A-Za-z0-9_-]{20,40})", chemin)
        flux(h, m.group(1)) if m else h.envoyer(404, {"erreur": "inconnu"})
        return True
    if meth == "GET" and chemin in GET_W | GET_API:
        if chemin in GET_API:
            if not h.autorise_api():
                h.envoyer(401, {"erreur": "non autorisé"})
                return True
        elif not h.exiger_web():
            return True
        q = _q(h)
        profil = "enfants" if q.get("profil") == "enfants" else "parent"
        genre = {"movie": "movie", "tv": "tv"}.get(q.get("type"))
        try:
            if chemin.endswith("/fichiers"):
                if q.get("tout") == "1":
                    h.envoyer(200, fichiers_tout())
                else:
                    h.envoyer(200, {"items": fichiers([x for x in (q.get("ids") or "").split(",") if x]), "legende": PROV})
                return True
            tmdb = _ent(q, "tmdb")
            if not genre or not tmdb:
                h.envoyer(400, {"erreur": "paramètres : type=movie|tv, tmdb=<identifiant>"})
                return True
            essai = bool(getattr(D()._ESSAI, "oui", False))   # pwa-suite-20261224 (lot A) : requête d'essai : jamais de recherche (ni vérification, ni media-stream)
            if chemin.endswith("/options"):
                h.envoyer(200, options(genre, tmdb, profil, _ent(q, "saison"), _ent(q, "episode"), q.get("verifier") == "1" and not essai))
            elif essai:
                h.envoyer(200, {"ok": False, "essai": True, "message": "Essai : lecture simulée, aucune recherche lancée."})
            else:
                if profil == "enfants" and not ok_enfants_complet(genre, tmdb):   # REVUE-CODE M-8 : classification du film comprise
                    h.envoyer(200, {"ok": False, "message": "Profil Enfants : titre réservé au profil Parent."})
                elif genre == "tv" and not (_ent(q, "s") is not None and _ent(q, "e")):
                    h.envoyer(400, {"ok": False, "message": "paramètres : s et e pour un épisode"})
                else:
                    h.envoyer(200, regarder(genre, tmdb, _ent(q, "s") or 0, _ent(q, "e") or 0, q.get("mode") or "qualite"))
        except Exception as e:
            log("%s : %s" % (chemin, e if isinstance(e, (CTX["Erreur"], D().Erreur)) else type(e).__name__))
            h.envoyer(502, {"erreur": "service indisponible pour l'instant"})
        return True
    if meth == "POST" and chemin == "/api/telecharger":
        if not h.autorise_api():
            h.envoyer(401, {"erreur": "non autorisé"})
            return True
        c = h.corps_json() or {}
        h.envoyer(200, action(dict(c, action="telecharger")))
        return True
    return False
