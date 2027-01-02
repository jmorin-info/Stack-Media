# -*- coding: utf-8 -*-
"""portail : routes de la page « Mes demandes » v2 (18/12/2026), module de media-demandes (stdlib seule), chargé par serveur.py.

Routes (authentification web identifiant/mot de passe, comme /w/demandes) :
  GET  /w/vue?profil=parent|enfants      demandes enrichies (sections En cours / Disponibles récemment / Bientôt, badges, langue prévue, raison)
  GET  /w/vitrine?profil=                « Pour toi », « Bientôt », « Disponible maintenant » (cache serveur 5 min ; « Pour toi » = module gouts.py
                                         s'il est chargé par serveur.py, sinon recommandations TMDb de dispo.py)
  GET  /w/fiche?type=&tmdb=&profil=      fiche d'un titre (statut de disponibilité, plateformes FR, langue prévue)
  GET  /w/chercher?q=&profil=            recherche TMDb via Ombi (AUCUN indexeur ; statut local seulement)
  GET  /w/bande-annonce?type=&tmdb=&profil=   résout la bande-annonce par media-trailers (jeton gardé ici) -> {url:/w/ba/..., youtube}
  GET  /w/ba/<id>.mp4?e=&s=              relais du mp4 signé de media-trailers (Range géré)
  POST /w/action (actions supplémentaires) demander | prevenir | ignorer (gouts.py) ; garde-fous : profil Enfants (ni suppression, ni annulation, ni
       « meilleure qualité »), « Relancer » limité à une fois par 15 min et par titre (limites des indexeurs).
Aucune recherche d'indexeur au chargement : tout vient de Radarr/Sonarr, de la base de dispo.py (déjà calculée) et d'Ombi (TMDb).
Aucun secret n'est renvoyé au navigateur ni journalisé."""
import datetime, difflib, http.client, json, os, re, sys, threading, time, unicodedata, urllib.error, urllib.parse, urllib.request

E = os.environ
CTX = {}
TRAILERS = E.get("TRAILERS_URL", "http://trailers:8080")
TRAILERS_TOKEN = E.get("TRAILERS_TOKEN", "")
ANTI_RELANCE = int(E.get("DEMANDES_ANTI_RELANCE", "900"))      # 15 min par titre
_MEMO, _RELANCE = {}, {}
_SEM_BA = threading.Semaphore(2)
ROUTES = {"/w/vue", "/w/vitrine", "/w/fiche", "/w/chercher", "/w/bande-annonce", "/w/calendrier", "/w/reprendre", "/w/ma-liste", "/w/sagas", "/w/bilan", "/w/menage", "/api/sorties-ma-liste"}  # BILAN-20261219 : bilan, ménage, API Kodi  # /w/sagas : sorties-20261219     # + /w/ba/<id>.mp4 (relais vidéo)
ENCOURS = ("recherche", "attente", "telechargement", "import", "echec", "bloque")
GENRES_ENFANTS = {"animation", "familial", "family", "kids", "enfants", "anime"}
CERTIF_ADULTE = {"r", "nc-17", "tv-ma", "tv-14", "16", "18", "-16", "-18", "x"}
CERTIF_FR_OK, CERTIF_US_OK = {"u", "tp", "10", "12", "-10", "-12", "al"}, {"g", "pg", "pg-13", "tv-y", "tv-y7", "tv-g", "tv-pg", "nr"}
CERTIF_US = CERTIF_US_OK | {"r", "nc-17", "tv-ma", "tv-14", "x", "not rated", "unrated"}     # le reste (TP, U, 10, 12, 16, 18) est français
GENRES_SOMBRES = {"horreur", "horror", "crime", "thriller", "guerre", "war"}
MOIS = ["", "janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
LANGUES_NOM = {"english": "en", "french": "fr", "japanese": "ja", "korean": "ko", "german": "de", "spanish": "es", "italian": "it", "chinese": "zh"}
NG = {"science fiction": "science-fiction", "sci-fi & fantasy": "science-fiction", "science-fiction & fantastique": "science-fiction",
      "action & adventure": "action", "action & aventure": "action", "comedy": "comédie", "adventure": "aventure", "family": "familial",
      "drama": "drame", "mystery": "mystère", "fantasy": "fantastique", "horror": "horreur", "war": "guerre", "history": "histoire",
      "documentary": "documentaire", "music": "musique", "kids": "familial", "war & politics": "guerre"}


def init(ctx):
    CTX.update(ctx)
    threading.Thread(target=fond, daemon=True, name="portail-vitrine").start()
    if E.get("PORTAIL_OMBI_DISPO", "1") == "1":
        threading.Thread(target=fond_ombi, daemon=True, name="portail-ombi-dispo").start()
    # sorties-20261219 : dates de sortie détaillées, « bonne version attendue », demande auto (Ma liste), alertes 4K, sagas (sorties.py)
    try:
        import sorties
        principal = sys.modules.get("__main__")
        sorties.init({"log": CTX["log"], "arr": CTX["arr"], "Erreur": CTX["Erreur"], "dispo": CTX["dispo"], "portail": sys.modules[__name__],
                      "tech": tech, "ntfy": getattr(principal, "ntfy", None), "public": getattr(principal, "PUBLIC", "http://10.0.0.10:8480")})
    except Exception as e:
        log("module sorties non chargé : %s" % type(e).__name__)
    try:                                     # BILAN-20261219 : statistiques, « Vu, à supprimer ? », séries en pause, santé (biblio.py)
        import biblio
        biblio.init({"log": CTX["log"], "arr": CTX["arr"], "Erreur": CTX["Erreur"], "dispo": CTX["dispo"], "portail": sys.modules[__name__],
                     "kodi": CTX["dispo"].CTX["kodi"], "journaliser": CTX["journaliser"], "vider_cache": CTX["vider_cache"]})
    except Exception as e:
        log("module biblio non chargé : %s" % type(e).__name__)


def log(m):
    CTX["log"]("portail : " + m)


def cle_profil(cle):
    """pwa-suite-20261224 : un cache par profil de données (un adulte ne voit pas la liste d'un autre).
    revue-code 29/12 (constat 18) : le profil de la requête, quel que soit son filtre : deux profils enfants n'ont plus le même cache
    (avant : _dp("parent"), qui ne voyait que les adultes). Titulaire et « enfants » : clé nue, inchangée (celle du fil de fond)."""
    if cle.startswith(("vitrine", "reprendre", "ma-liste", "calendrier", "sagas", "chercher")):
        f = sys.modules.get("foyer")
        q = f.qui() if f else None
        if q and q not in ("parent", "enfants"):
            return "%s@%s" % (cle, q)
    return cle


def memo(cle, ttl, f):
    cle = cle_profil(cle)
    c = _MEMO.get(cle)
    if c and time.time() - c[0] < ttl:
        return c[1]
    try:
        v = f()
    except Exception as e:
        log("%s : %s" % (cle.split("?")[0][:60], e if isinstance(e, (CTX["Erreur"], CTX["dispo"].Erreur)) else type(e).__name__))
        if c:
            return c[1]
        raise
    _MEMO[cle] = (time.time(), v)
    if len(_MEMO) > 600:
        for k in sorted(_MEMO, key=lambda k: _MEMO[k][0])[:200]:
            _MEMO.pop(k, None)
    return v


# ---------------------------------------------------------------- outils
def ng(g):
    g = (g or "").strip().lower()
    return NG.get(g, g)


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def jour(s):
    try:
        return datetime.date.fromisoformat((s or "")[:10]) if s else None
    except ValueError:
        return None


def court(d):
    if not d:
        return ""
    return "%d %s" % (d.day, MOIS[d.month]) + (" %d" % d.year if d.year != datetime.date.today().year else "")


def code_langue(t):
    """Langue originale (code 2 lettres) d'une fiche Radarr/Sonarr ou d'une méta dispo."""
    l = t.get("langue")
    if l:
        return str(l).lower()[:2]
    nom = ((t.get("originalLanguage") or {}).get("name") or "").strip().lower()
    return LANGUES_NOM.get(nom, nom[:2])


def langue_prevue(genres, langue, profil):
    """Règles de jmorin : VO+ST FR (prise de vues réelles), VF (films français), japonais+ST FR (animés), MULTi (dessins animés)."""
    g = {ng(x) for x in genres or []}
    if profil == "enfants":
        return "VF" if langue == "fr" else "MULTi / VF"
    if langue == "fr":
        return "VF (film français)"
    if g & {"animation", "anime"}:
        return "Japonais + sous-titres FR" if langue == "ja" else "MULTi (VF + VO)"
    return "VO + sous-titres FR"


def pour_enfants(genres, certif="", langue=""):
    """Profil Enfants : familial, ou animation sans genre sombre (hors animé japonais non familial) ; jamais au-delà de « 12 ans »."""
    if (certif or "").strip().lower() in CERTIF_ADULTE:
        return False
    g = {ng(x) for x in genres or []}
    if g & GENRES_SOMBRES:
        return False
    if "familial" in g or "kids" in g:
        return True
    return bool(g & {"animation", "anime"}) and langue != "ja"


def certif_film(tmdb):
    """Classification d'un film : FR d'abord, sinon US (fiche TMDb d'Ombi), gardée 30 jours dans la base de dispo.py (clé « cert2: »).
    lot-page-3 (28/12) : Ombi ne renvoie jamais les classifications (1 334 réponses vides en cache) : le contrôle ne bloquait donc aucun film absent de
    la médiathèque. Radarr, qui les connaît, est demandé quand Ombi n'en donne pas. Radarr muet : l'erreur remonte et le titre est refusé aux Enfants."""
    dispo = CTX["dispo"]
    cle = "cert2:movie:%d" % tmdb
    c = dispo.lire("meta", cle, 30 * 86400)
    if c is not None:
        return c.get("c", "")
    try:
        v = certif_de(dispo.ombi("/api/v2/Search/movie/%d" % tmdb) or {})
    except Exception:
        v = ""
    if not v:
        r = CTX["arr"]("movie", "movie/lookup/tmdb?tmdbId=%d" % tmdb) or {}
        r = str(((r[0] if r else {}) if isinstance(r, list) else r).get("certification") or "").strip()
        v = ("us:" if r.lower() in CERTIF_US else "fr:") + r if r else ""
    dispo.ecrire("meta", cle, {"c": v})
    return v


def certif_de(d):
    """Classification lue dans une fiche TMDb déjà reçue (perf-chaine : sortie de certif_film, même règle)."""
    fr, us = "", ""
    for pays in (d.get("releaseDates") or {}).get("results") or []:
        for r in pays.get("releaseDate") or []:
            v = (r.get("certification") or "").strip()
            if v and pays.get("isoCode") == "FR" and not fr:
                fr = v
            if v and pays.get("isoCode") == "US" and not us:
                us = v
    return ("fr:" + fr) if fr else ("us:" + us) if us else ""


MOTS_ADULTES = {"adult animation", "adult humor", "sex", "sexuality", "nudity", "gore", "erotic", "drugs", "violence"}


def info_enfants(genre, tmdb):
    """Contrôle 18/12/2026 : genres, langue et mots-clés TMDb (via Ombi, aucun indexeur), gardés 30 jours (clé « enf: »).
    Sert à écarter du profil Enfants l'animation pour adultes (Les Griffin, Les Simpson, South Park…) qu'aucune classification ne signale."""
    dispo = CTX["dispo"]
    cle = "enf:%s:%d" % (genre, tmdb)
    c = dispo.lire("meta", cle, 30 * 86400)
    if c is not None:
        return c
    d = dispo.ombi(("/api/v2/Search/movie/%d" if genre == "movie" else "/api/v2/Search/tv/moviedb/%d") % tmdb) or {}
    mots = {str(k.get("name") or "").lower() for k in ((d.get("keywords") or {}).get("keywordsValue") or [])}
    c = {"genres": [g.get("name") for g in d.get("genres") or []], "langue": str(d.get("originalLanguage") or "")[:2],
         "adulte": bool(d.get("adult")) or bool(mots & MOTS_ADULTES)}
    dispo.ecrire("meta", cle, c)
    return c


# Liste d'exclusion manuelle du profil Enfants (finitions 18/12/2026) : data/enfants-exclusions.json, relue à chaud (date de modification).
EXCLUSIONS = os.path.join(os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db")), "enfants-exclusions.json")
_EXCL = {"mtime": None, "movie": set(), "tv": set(), "motifs": []}


def exclusions():
    try:
        mt = os.stat(EXCLUSIONS).st_mtime
    except OSError:
        mt = 0
    if mt != _EXCL["mtime"]:
        d = {}
        if mt:
            try:
                with open(EXCLUSIONS, encoding="utf-8") as f:
                    d = json.load(f)
            except (OSError, ValueError) as e:
                log("enfants-exclusions.json illisible (%s) : liste ignorée" % type(e).__name__)
                d = {}
        ids = lambda v: {int(k) for k in (v.keys() if isinstance(v, dict) else v or []) if str(k).isdigit()}
        _EXCL.update(mtime=mt, movie=ids(d.get("movie")), tv=ids(d.get("tv")),
                     motifs=[norm(m) for m in d.get("motifs") or [] if isinstance(m, str) and norm(m)])
    return _EXCL


def exclu(genre, tmdb, *titres):
    """Vrai si le titre est dans la liste d'exclusion manuelle du profil Enfants (identifiant TMDb ou morceau de titre)."""
    L = sys.modules.get("series_tele")
    if L and L.est(tmdb):   # lot Télé (26/12) : série sans TMDb, aucune classification sûre : jamais pour Enfants
        return True
    x = exclusions()
    try:
        if int(tmdb) in x.get(genre, set()):
            return True
    except (TypeError, ValueError):
        pass
    for t in titres:
        n = " %s " % norm(t)
        if n.strip() and any(" %s " % m in n for m in x["motifs"]):
            return True
    return False


def ok_enfants(genre, tmdb, *titres):
    if exclu(genre, tmdb, *titres):
        return False
    try:
        c = info_enfants(genre, tmdb)
    except Exception:
        return False
    if not (not c["adulte"] and pour_enfants(c["genres"], "", c["langue"])):
        return False
    if genre == "tv":       # v102-foyer : limite d'âge des séries ; relevé absent ou vieux = refus « non mesuré » (le filtre de genre reste en plus)
        try:
            import v102_foyer
            return v102_foyer.serie_ok(tmdb)[0]
        except Exception:
            return False
    return True


def certif_ok_enfants(v):
    if not v:
        return True
    pays, _, val = v.partition(":")
    return val.lower() in (CERTIF_FR_OK if pays == "fr" else CERTIF_US_OK)


def badges_tech_film(t):
    f = t.get("movieFile") or {}
    mi = f.get("mediaInfo") or {}
    q = ((f.get("quality") or {}).get("quality") or {})
    nom = " ".join(x for x in (f.get("sceneName"), f.get("relativePath"), f.get("originalFilePath")) if x)
    b = tech(q.get("resolution") or 0, mi.get("resolution") or "", mi.get("videoDynamicRangeType") or "", mi.get("audioCodec") or "", nom)
    # pwa-suite-20261224 (cohérence, constat 2) : le badge de son suit la piste réellement servie (son_lib), comme la feuille et la une
    sl = sys.modules.get("son_lib")
    sb = sl.badge(t.get("tmdbId")) if sl else None
    if sb is not None:
        b = [x for x in b if x not in ("Atmos", "DTS:X")] + ([sb] if sb else [])
    return b


def tech(res, res_mi, hdr, audio, nom):
    # audit E5 : le badge vient de la MESURE du fichier ; le nom ne sert qu'en repli, quand rien n'est mesuré
    sortie = []
    try:
        w, h = [int(x) for x in (res_mi or "0x0").split("x")[:2]]
    except ValueError:
        w, h = 0, 0
    mesure = bool(w or h)
    if (w >= 3200 or h >= 1800) if mesure else (res >= 2160 or re.search(r"2160p|\b4k\b|\buhd\b", nom, re.I)):
        sortie.append("4K")
    dv = "DV" in (hdr or "").split() if (mesure or hdr) else re.search(r"\b(dv|dovi|dolby[ ._-]?vision)\b", nom, re.I)
    if dv:
        if re.search(r"\b(fel|full[ ._-]?enhancement)\b", nom, re.I):
            sortie.append("DV FEL")
        elif re.search(r"\b(mel|minimal[ ._-]?enhancement)\b", nom, re.I):
            sortie.append("DV MEL")
        else:
            sortie.append("Dolby Vision")
    elif "HDR10Plus" in (hdr or "") or "HDR10+" in (hdr or ""):
        sortie.append("HDR10+")
    elif "HDR" in (hdr or ""):
        sortie.append("HDR10")
    if "atmos" in (audio or "").lower() or (not audio and re.search(r"\batmos\b", nom, re.I)):
        sortie.append("Atmos")
    elif "DTS-X" in (audio or "") or (not audio and re.search(r"dts[ ._-]?x\b", nom, re.I)):
        sortie.append("DTS:X")
    return sortie


def badges_tech_serie(t):
    def f():
        fichiers = CTX["arr"]("tv", "episodefile?seriesId=%d" % t["id"]) or []
        meilleur = []
        for x in fichiers[-6:]:
            mi = x.get("mediaInfo") or {}
            q = ((x.get("quality") or {}).get("quality") or {})
            b = tech(q.get("resolution") or 0, mi.get("resolution") or "", mi.get("videoDynamicRangeType") or "", mi.get("audioCodec") or "",
                     " ".join(y for y in (x.get("sceneName"), x.get("relativePath")) if y))
            if len(b) > len(meilleur):
                meilleur = b
        return meilleur
    try:
        return memo("tech:tv:%d:%s" % (t["id"], (t.get("statistics") or {}).get("episodeFileCount")), 1800, f)
    except Exception:
        return []


def index_arr(genre):
    return {t["id"]: t for t in CTX["dispo"].titres_arr(genre)}


def prochaine_rss():
    def f():
        sortie = {}
        for genre in ("movie", "tv"):
            for x in CTX["arr"](genre, "system/task") or []:
                if x.get("taskName") == "RssSync" and x.get("nextExecution"):
                    try:
                        t = datetime.datetime.fromisoformat(x["nextExecution"].replace("Z", "+00:00")).astimezone()
                        sortie[genre] = (t.strftime("%H:%M"), int(x.get("interval") or 0))
                    except ValueError:
                        pass
        return sortie
    try:
        return memo("rss", 120, f)
    except Exception:
        return {}


def pas_sorti(genre, t):
    """D'après Radarr/Sonarr (sans requête) : titre demandé mais pas encore sorti en vidéo -> statut « bientot »/« cinema » ou None.
    Radarr : isAvailable=False (disponibilité minimale « sorti ») ; releaseDate = sortie vidéo estimée. Sonarr : status « upcoming » ou 1er épisode futur."""
    a = datetime.date.today()
    if not t:
        return None
    if genre == "movie":
        if t.get("isAvailable", True) or t.get("hasFile"):
            return None
        cin = jour(t.get("inCinemas"))
        vid = jour(t.get("digitalRelease")) or jour(t.get("physicalRelease")) or jour(t.get("releaseDate"))
        if cin and cin <= a:
            return {"code": "cinema", "date": vid.isoformat() if vid else None,
                    "detail": "Au cinéma depuis le %s" % court(cin) + (" ; sortie vidéo prévue vers le %s" % court(vid) if vid and vid > a else "")}
        p = cin or vid
        return {"code": "bientot", "date": p.isoformat() if p else None, "detail": "Pas encore sorti" + (" : au cinéma le %s" % court(p) if p else "")}
    p = jour(t.get("firstAired")) or jour(t.get("nextAiring"))
    if t.get("status") == "upcoming" or (p and p > a and not (t.get("statistics") or {}).get("episodeFileCount")):
        return {"code": "bientot", "date": p.isoformat() if p else None,
                "detail": "Pas encore diffusée" + (" : premier épisode le %s" % court(p) if p else "")}
    return None


# ---------------------------------------------------------------- vue « Mes demandes » enrichie
def titre_latin(titre, annee, *autres):
    """Titre sans aucune lettre latine (« アクアマン ») : le premier nom latin DÉJÀ connu ici (« Aquaman (2026) » -> « Aquaman ») ; sinon inchangé."""
    titre = titre if isinstance(titre, str) else ""
    latin = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿŒœ]")
    if latin.search(titre) or not any(c.isalpha() for c in titre):
        return titre
    for a in autres:
        if isinstance(a, str) and latin.search(a) and not re.search(r"[\u0370-\u1cff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", a):
            return re.sub(r"\s*\(%s\)$" % re.escape(str(annee)), "", a).strip() or titre
    return titre


def vue(profil):
    dispo = CTX["dispo"]
    idx = {"movie": index_arr("movie"), "tv": index_arr("tv")}
    rss = prochaine_rss()
    sortie = []
    for d in CTX["demandes"]():
        d = dict(d)
        t = idx.get(d["type"], {}).get(d["id"]) or {}
        genres = t.get("genres") or []
        certif = t.get("certification") or ""
        langue = code_langue(t) if t else ""
        d["genres"] = [ng(g) for g in genres]
        d["enfants"] = pour_enfants(genres, certif)
        if profil == "enfants" and (not d["enfants"] or exclu(d["type"], d.get("tmdb"), d.get("titre"), t.get("originalTitle"))
                                    or (d.get("tmdb") and not ok_enfants(d["type"], d["tmdb"], d.get("titre")))):   # registre-20261219 : animé ja / adulte
            continue
        try:      # lot Demandes (26/12) : après le filtre Enfants ; le nom d'origine reste dans titre_orig (relu par filtre_enfants)
            m = (dispo.lire("meta", "%s:%d" % (d["type"], int(d.get("tmdb") or 0)), 0) or {}) if titre_latin(d["titre"], "", "a") == "a" else {}
            tl = titre_latin(d["titre"], d.get("annee"), m.get("titre"), m.get("titre_orig"), t.get("title"))
            if tl != d["titre"]:
                d["titre_orig"], d["titre"] = d["titre"], tl
        except Exception:
            pass
        d["langue_prevue"] = langue_prevue(genres, langue, profil)
        d["demande_le"] = court(datetime.date.fromtimestamp(d["ajoute"])) if d.get("ajoute") else ""
        d["badges"] = []
        if d["code"] in ("disponible", "partiel") and t:
            d["badges"] = badges_tech_film(t) if d["type"] == "movie" else badges_tech_serie(t)
        d["section"] = "recents" if d["code"] in ("disponible", "partiel") else "encours"
        d["raison"] = ""
        d["sortie_fr"] = ""
        if d["code"] in ("introuvable", "pause", "recherche") and d.get("tmdb"):
            s = None
            try:
                s = dispo.statut_cache(d["type"], int(d["tmdb"]))
            except Exception:
                s = None
            s = pas_sorti(d["type"], t) or (s if s and s.get("code") in ("bientot", "cinema") else None)
            if s:
                d["section"] = "bientot"
                d["statut"] = s.get("code")
                dt = jour(s.get("date"))
                d["sortie_fr"] = court(dt) if dt else ""
                d["sortie"] = dt.isoformat() if dt else ""   # lot Demandes : tri par date
                d["raison"] = (s.get("detail") or "").rstrip(".") + ". Surveillé : téléchargement automatique dès la sortie (aucune recherche avant), notification à l'arrivée."
            elif d["code"] == "introuvable":
                h, iv = rss.get(d["type"]) or ("", 0)
                d["raison"] = ("Aucune version conforme (%s) prête en streaming pour l'instant. " % d["langue_prevue"]
                               + ("Prochaine vérification automatique vers %s%s." % (h, " (puis toutes les %d min)" % iv if iv else "") if h
                                  else "Vérification automatique régulière.")
                               + " « Relancer » force une recherche complète (au plus une fois par 15 min).")
        if profil == "enfants":
            d["supprimable"] = False
        sortie.append(d)
    return {"demandes": sortie, "profil": profil, "maj": int(time.time())}


# ---------------------------------------------------------------- vitrine (« Pour toi », « Bientôt », « Disponible maintenant »)
def carte_meta(genre, tmdb, extra=None, profil="parent"):
    """Carte normalisée à partir de la méta et du statut déjà en base (aucune requête lente)."""
    dispo = CTX["dispo"]
    m = dispo.lire("meta", "%s:%d" % (genre, tmdb), 0) or {}
    x = dict(extra or {})
    s = x.get("statut") if isinstance(x.get("statut"), dict) else None
    if s is None:
        try:
            s = dispo.statut_cache(genre, tmdb)
        except Exception:
            s = None
    s = s or {}
    genres = m.get("genres") or x.get("genres") or []
    titre = re.sub(r"[\u200e\u200f\u202a-\u202e]", "", x.get("titre") or m.get("titre") or x.get("title") or "?").strip()
    cjk = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0600-\u06ff\u0e00-\u0e7f]")
    if (cjk.search(titre) or not re.search(r"[A-Za-z]", titre)) and re.search(r"[A-Za-z]", m.get("titre_orig") or "") and not cjk.search(m.get("titre_orig") or ""):
        titre = m["titre_orig"]
    code = s.get("code") or x.get("code") or ""
    ev = x.get("evenement") if isinstance(x.get("evenement"), dict) else {}
    if ev.get("date") and code not in ("dispo", "indispo"):
        x.setdefault("date", ev["date"])
    if code == "cinema":       # au cinéma : la date utile est la sortie vidéo (si connue)
        dt = jour(s.get("date")) if s.get("date_fr") else None
    else:
        dt = jour(s.get("date")) or jour(x.get("date")) or (None if code in ("dispo", "indispo") else jour(m.get("cin_fr")) or jour(m.get("sortie")))
    langue = code_langue(m) if m else str(x.get("langue") or "")[:2]
    return {"type": genre, "tmdb": tmdb, "titre": titre, "annee": m.get("annee") or x.get("annee"),
            "poster": x.get("poster") or m.get("poster") or "", "resume": dispo.coupe(m.get("resume") or x.get("resume"), 420),
            "note": m.get("note") or x.get("note") or 0, "genres": [ng(g) for g in genres],
            "code": code, "badge": s.get("badge") or "", "detail": s.get("detail") or x.get("detail") or "",
            "date": dt.isoformat() if dt else None, "date_fr": court(dt) if dt else "", "raison": x.get("raison") or x.get("pourquoi") or " · ".join(
                [ev.get("texte") or ""] + raisons_triees(x.get("raisons"))[:2]).strip(" ·"),
            "langue_prevue": (x.get("langue_prevue") if profil != "enfants" else "") or langue_prevue(genres, langue, profil),
            "affinite": x.get("affinite"), "pop": m.get("pop") or x.get("pop") or 0, "langue": langue, "latin": bool(re.search(r"[A-Za-zÀ-ÿ]", titre)) and not cjk.search(titre),
            "fr": bool(m.get("cin_fr") or m.get("vid_fr")) or langue in ("fr", "en", "ja") or genre == "tv",
            "enfants": pour_enfants(genres, "", langue)}


def raisons_triees(r):
    """« Parce que tu as regardé X » et « Tu suis cette série » d'abord (raison la plus parlante), puis le reste."""
    r = [str(y) for y in (r or []) if y]
    return sorted(r, key=lambda y: 0 if y.startswith(("Parce que", "Tu suis")) else 1 if y.startswith("Saga") else 2)


def gouts_mod():
    """Moteur de goûts (module gouts.py, autre chantier du 18/12/2026) s'il est chargé par serveur.py ; sinon None (repli sur dispo.py)."""
    g = sys.modules.get("gouts")
    return g if g is not None and hasattr(g, "pour_toi") else None


def _pour_toi_api(profil):
    g = gouts_mod()
    if not g:
        return None
    try:
        j = g.pour_toi(profil, "tout", "all", 30)
    except Exception as e:
        log("gouts.pour_toi : %s" % type(e).__name__)
        return None
    return j if (j and (j.get("recommandes") or j.get("sorties"))) else None


def _items(j, *cles):
    for k in cles:
        v = (j or {}).get(k) if isinstance(j, dict) else None
        if isinstance(v, dict):
            v = v.get("items")
        if isinstance(v, list):
            return v
    return []


def _id(x):
    genre = {"movie": "movie", "film": "movie", "tv": "tv", "serie": "tv", "série": "tv", "show": "tv"}.get(str(x.get("type") or x.get("genre") or "").lower())
    t = x.get("tmdb") or x.get("tmdb_id") or x.get("tmdbId") or x.get("id")
    try:
        return genre, int(t)
    except (TypeError, ValueError):
        return genre, None


def vitrine(profil):
    if cle_profil("vitrine:" + profil) != "vitrine:" + profil:
        # revue-code 29/12 (constat 2) : la vitrine précalculée par le fil de fond est celle du titulaire (ses goûts, son historique) ; un autre
        # profil de données (second adulte, second enfant) a la sienne, calculée à la demande et gardée 5 min sous sa propre clé
        return memo("vitrine:" + profil, 300, lambda: _vitrine(profil))
    _ACCES[profil] = time.time()
    c = _MEMO.get("vitrine:" + profil)
    if c and time.time() - c[0] < 900:          # le fil de fond la recalcule toutes les 5 min tant que la page sert
        return c[1]
    return memo("vitrine:" + profil, 300, lambda: _vitrine(profil))


_ACCES = {}


def fond():
    """Pré-calcul des vitrines (5 min) tant que la page a servi dans l'heure : la page s'affiche sans attendre."""
    time.sleep(20)
    while True:
        for p in ("parent", "enfants"):
            if time.time() - _ACCES.get(p, 0) < 3600 or "vitrine:" + p not in _MEMO:
                try:
                    _MEMO["vitrine:" + p] = (time.time(), _vitrine(p))
                except Exception as e:
                    log("vitrine %s : %s" % (p, type(e).__name__))
        time.sleep(300)


def _vitrine(profil):
    dispo = CTX["dispo"]
    enf = profil == "enfants"
    def ok(c):
        if not c["latin"] or (c["type"] == "movie" and not c["fr"]):
            return False
        if not enf:
            return True
        if not c["enfants"] or not ok_enfants(c["type"], c["tmdb"], c["titre"]):
            return False
        if c["type"] == "movie":
            try:
                return certif_ok_enfants(certif_film(c["tmdb"]))
            except Exception:
                return False
        return True
    sections = {"pour_toi": [], "bientot": [], "dispo": [], "source_pour_toi": "dispo"}
    vus = set()

    def ajouter(sec, genre, tmdb, extra=None, maxi=24):
        if not genre or not tmdb or (genre, tmdb) in vus or len(sections[sec]) >= maxi:
            return
        c = carte_meta(genre, tmdb, extra, profil)
        if c["code"] in ("bib", "encours") or not ok(c):
            return
        vus.add((genre, tmdb))
        sections[sec].append(c)

    j = _pour_toi_api(profil)
    if j:
        sections["source_pour_toi"] = "gouts"
        auj_iso = datetime.date.today().isoformat()
        sortis = []
        for x in _items(j, "sorties", "sorties_pour_toi", "bientot"):
            g, t = _id(x)
            ev = x.get("evenement") or {}
            r = x.get("raison") or " · ".join([ev.get("texte") or ""] + raisons_triees(x.get("raisons"))[:1]).strip(" ·") or "Sortie pour toi"
            if (ev.get("date") or "9999") < auj_iso:
                sortis.append((g, t, dict(x, raison=r)))      # déjà sorti (19/12) : n'a rien à faire dans « Bientôt » -> tête de « Pour toi »
                continue
            ajouter("bientot", g, t, dict(x, raison=r))
        reco = _items(j, "recommandes", "recommande", "pour_toi", "items", "suggestions")
        for g, t, x in sortis[:6]:
            ajouter("pour_toi", g, t, x)
        for x in reco:
            g, t = _id(x)
            ajouter("pour_toi", g, t, x)
    limite = 100 if enf else 40
    if len(sections["pour_toi"]) < 6:
        for x in dispo.suggestions("recommandes", "all", "", "", 6.0, 100, limite):
            ajouter("pour_toi", x["type"], x["tmdb"], dict(x, statut=x.get("statut")))
    # « Bientôt » : pas de seuil de note ni de votes (un titre pas encore sorti n'a pas de votes), tri par date
    # repli non personnalisé : seulement les sorties notables (film populaire avec date FR ; série en anglais, français ou japonais)
    n_perso = len(sections["bientot"])
    for x in dispo.suggestions("bientot", "all", "", "", 0, 0, 100):
        if len(sections["bientot"]) >= max(24, n_perso):
            break
        c0 = carte_meta(x["type"], x["tmdb"], dict(x, statut=x.get("statut")), profil)
        if x["type"] == "movie" and (c0["pop"] < 10 and not enf or c0["pop"] < 3):
            continue
        if x["type"] == "tv" and c0["langue"] not in ("en", "fr", "ja"):
            continue
        ajouter("bientot", x["type"], x["tmdb"], dict(x, statut=x.get("statut")), 30)
    sections["bientot"].sort(key=lambda c: (0 if c.get("raison") else 1, 1 if c["code"] == "cinema" else 0, c.get("date") or "9999"))
    for x in dispo.suggestions("disponibles", "all", "", "", 6.5 if not enf else 6.0, 300 if not enf else 100, limite):
        ajouter("dispo", x["type"], x["tmdb"], dict(x, statut=x.get("statut")))
    if not enf and len(sections["pour_toi"]) < 6:
        for x in dispo.suggestions("disponibles", "all", "", "", 7.0, 1000, 20):
            ajouter("pour_toi", x["type"], x["tmdb"], dict(x, statut=x.get("statut")))
    sections["maj"] = int(time.time())
    return sections


# ---------------------------------------------------------------- fiche, recherche
def plateformes_lues(genre, tmdb):
    r = CTX["dispo"].ombi("/api/v2/Search/stream/%s/%d" % ("movie" if genre == "movie" else "tv", tmdb)) or []
    return [{"nom": x.get("streamingProvider"), "logo": "https://image.tmdb.org/t/p/w92" + x["logo"] if x.get("logo") else ""}
            for x in sorted(r, key=lambda x: x.get("order", 99)) if x.get("streamingProvider") and "with Ads" not in x.get("streamingProvider", "")][:6]


def plateformes(genre, tmdb):
    try:
        return memo("stream:%s:%d" % (genre, tmdb), 12 * 3600, lambda: plateformes_lues(genre, tmdb))
    except Exception:
        return []


def enfants_refuse(genre, tmdb):
    """pwa-bugs-20261222 : profil Enfants : un titre non familial ouvert par lien direct (#fiche/…, partage) n'est plus affiché (la recherche et
    les rangées le masquaient déjà, pas la fiche ni la bande-annonce). Mêmes règles que « Regarder » (options.ok_enfants_complet) ; prudente en cas de doute."""
    o = sys.modules.get("options")
    try:
        return not (o.ok_enfants_complet(genre, tmdb) if o and hasattr(o, "ok_enfants_complet") else ok_enfants(genre, tmdb))
    except Exception:
        return True


def fiche(genre, tmdb, profil):
    dispo = CTX["dispo"]
    if profil == "enfants" and enfants_refuse(genre, tmdb):
        return {"type": genre, "tmdb": tmdb, "refuse": True, "erreur": "Profil Enfants : ce titre est réservé au profil Parent."}   # L1-fiche-film (28/12) : refus, pas une panne (pas de « Réessayer »)
    fc, gardee, ttl_meta = sys.modules.get("fiches_cache"), None, None
    if fc and fc.CTX:        # perf-chaine (28/12) : casting, durée, vidéos et plateformes gardés sur le disque ; périmés, servis puis relus en arrière-plan
        try:
            gardee, ttl_meta = fc.prendre(genre, tmdb)
        except Exception as e:          # source en panne : chemin d'avant, avec ses propres replis
            log("copie de la fiche %s:%d : %s" % (genre, tmdb, type(e).__name__))
    s = dispo.statut(genre, tmdb, 0, ttl_meta=ttl_meta)        # comme l'ouverture d'une fiche à la TV : au plus UNE vérification mise en file (plafonds de dispo.py)
    m = dispo.meta(genre, tmdb, ttl=ttl_meta)
    c = carte_meta(genre, tmdb, {"statut": s}, profil)
    c.update(plateformes=gardee["plateformes"] if gardee else plateformes(genre, tmdb), titre_orig=m.get("titre_orig"), statut_tmdb=m.get("statut_tmdb"), fanart=m.get("fanart") or "")
    if s.get("code") == "dispo" and s.get("langue"):
        c["langue_dispo"] = {"multi": "VO + VF", "vostfr": "VO sous-titrée", "vo": "VO", "vf": "VF seule"}.get(s["langue"], "")
    try:
        c.update(enrichir_fiche(genre, tmdb, s, profil, gardee["detail"] if gardee else None))
    except Exception as e:          # la fiche de base reste utilisable
        log("fiche enrichie %s:%d : %s" % (genre, tmdb, type(e).__name__))
    completer_fiche(c, genre, tmdb, s, gardee["detail"] if gardee else None)
    if genre == "movie" and s.get("code") == "bib":
        langue_du_fichier(c, tmdb)
    return c


def completer_fiche(c, genre, tmdb, s, d=None):
    """fiches-completes-20261228 : résumé entier, et champs vides d'un titre présent remplis avec ce que la station sait déjà."""
    try:
        import fiche_complete
        try:
            entier = (detail_ombi(genre, tmdb) if d is None else d).get("overview") or ""
        except Exception:
            entier = ""
        if s.get("code") == "bib":
            t = next((x for x in CTX["dispo"].titres_arr(genre) if x.get("tmdbId") == tmdb), None)
            fiche_complete.completer(c, genre, tmdb, t, entier)
        elif entier:
            c["resume"] = fiche_complete.coupe(entier, fiche_complete.RESUME_MAX)
    except Exception as e:          # jamais une panne de la fiche
        log("fiche complétée %s:%d : %s" % (genre, tmdb, type(e).__name__))


def langue_du_fichier(c, tmdb):
    """correctif-sintel (27/12) : film présent -> la langue MESURÉE sur le fichier (langue_fichier, sous_titres_fichier) ; la règle d'avant la
    prise ne passe plus pour la langue du fichier : langue_prevue vidé, gardé en mots dans « prevu » (affiché « pas encore mesurée (prévu : …) »)."""
    r_ = sys.modules.get("regarder")
    try:
        m = r_.langues_fichier(tmdb) if r_ and hasattr(r_, "langues_fichier") else {}
    except Exception as e:
        log("langue du fichier %d : %s" % (tmdb, type(e).__name__))
        m = {}
    c["langue_fichier"] = m.get("langue_fichier") or ""
    c["sous_titres_fichier"] = m.get("sous_titres_fichier") or ""
    c["prevu"] = c.get("langue_prevue") or ""
    c["langue_prevue"] = ""
    return c


EDITION = re.compile(r"\s+(?:en\s+)?(?:version\s+(?:longue|cin[ée]ma|imax|fran[çc]aise|originale|int[ée]grale)|director['’]?s\s+cut|(?:en\s+)(?:4k|vf|vo|vostfr|imax))\s*$", re.I)


def sans_edition(q):
    """« Le Seigneur des anneaux version longue » -> « Le Seigneur des anneaux » : la base de titres ne connaît pas les éditions. [pur]"""
    s = EDITION.sub("", q)
    return s if len(s) >= 2 else q


# pertinence-20261228 : débuts de phrase qui sont une demande, pas un titre
DEMANDE = re.compile(r"^(?:(?:je (?:veux|voudrais|cherche)|trouve moi|propose moi|montre moi|envie d(?: un| une)?) )?(?:un |une |des |d |les )?(?:(?:bons?|bonnes?|petite?s?|vieux|vieil|vieille|grande?s?) )*"
                     r"(?:films?|series?|comedies?|thrillers?|polars?|westerns?|documentaires?|docus?|dessins? animes?|animes?|trucs?|quelque chose|qqch|qqchose) ")


def chercher_phrase(q, profil, partiel=False):
    """ia-autour-20261225 (amélioration 3) : une PHRASE comprise par le moteur de critères (assistant.repondre_criteres, même moteur que
    l'assistant) est servie depuis la médiathèque et les titres connus, sans rien envoyer à la base en ligne. -> réponse de /w/chercher
    enrichie de « compris » (pastilles), « non_compris », « n_total », « bloquant » ; None si la phrase n'est pas entièrement comprise
    (recherche par titre, comme avant).
    partiel=True (pertinence-20261228) : demande (« un film de guerre intimiste ») dont une partie seulement est comprise ; il faut au moins un
    critère en plus de « film » ou « série » ; les mots laissés de côté sont rendus dans « non_compris » et dits à l'écran."""
    a_ = sys.modules.get("assistant")
    if not a_ or not getattr(a_, "CRIT", None) or len(q.split()) < 2:
        return None
    cat = a_.catalogue_criteres()
    if not cat:
        return None
    r = a_.CRIT.chercher(q, cat["items"], cat["lexique"], profil, a_._adultes(cat), n_max=20, gouts=a_._fiche_gouts(profil))
    c = r["criteres"]
    if r["repli_titre"] or (r["non_compris"] and not partiel) or not r["compris"] or c["action"] != "aucune" or c["intention"] != "recherche" or c["source"] in ("streaming", "a_venir"):
        return None
    if partiel and (not r["items"] or not DEMANDE.match(norm(q) + " ") or {x["champ"] for x in r["compris"]} <= {"type", "sorte", "tri"}):
        return None
    items = []
    for it in r["items"]:
        num = it["cle"].rsplit("-", 1)[1]
        if num.isdigit():
            g = it["type"]
            items.append({"type": g, "tmdb": int(num), "titre": it["titre"] or "?", "annee": it.get("annee"), "poster": _poster_tmdb(g, int(num)), "resume": ""})
    out = _decorer(items, profil)
    out.update(compris=r["compris"], non_compris=r["non_compris"][:6], n_total=r["n"], bloquant=r.get("bloquant"), phrase=True)
    return out


def chercher_titre(q, profil):
    """pwa-suite-20261224 (lot Recherche) : « harry potter saison 1 », « harry potter la série » : le titre déjà chez soi, série ouverte sur la bonne
    saison, puis les films du même nom. None si la phrase n'a pas de mots de service ou si le titre n'est pas là : recherche habituelle."""
    T = sys.modules.get("titres")
    if not T:
        return None
    c = T.comprendre(q)
    if c["saison"] is None and not c["genre"]:
        return None
    r = T.trouver(q, profil)
    if not r:
        return None
    return dict(_decorer([dict(x, poster=_poster_tmdb(x["type"], x["tmdb"]), resume="") for x in r["items"]], profil), corrige=None)


def chercher(q, profil):
    r, L = _chercher(q, profil), sys.modules.get("series_tele")
    return L.completer(r, q, profil) if L else r   # lot Télé (26/12) : séries sans TMDb


def _chercher(q, profil):
    try:
        rt = chercher_titre(" ".join((q or "").split())[:200], profil)
    except Exception as e:
        log("chercher (titre) : %s" % type(e).__name__)
        rt = None
    if rt is not None:
        return rt
    try:
        rp = chercher_phrase(" ".join((q or "").split())[:200], profil)
    except Exception as e:
        log("chercher (phrase) : %s" % type(e).__name__)
        rp = None
    if rp is not None:
        return rp
    phrase = " ".join((q or "").split())[:200]
    q = sans_edition(phrase)[:60]
    if len(q) < 2:
        return {"items": []}

    def f():
        r = CTX["dispo"].ombi("/api/v2/Search/multi/%s" % urllib.parse.quote(q), {"movies": True, "tvShows": True, "people": False, "music": False}) or []
        return _resultats(r)
    return _chercher_suite(q, profil, f, phrase)


def _resultats(r):
    sortie = []
    for x in r[:20]:
        genre = "movie" if x.get("mediaType") == "movie" else "tv" if x.get("mediaType") == "tv" else None
        try:
            tmdb = int(x.get("id"))
        except (TypeError, ValueError):
            continue
        if not genre:
            continue
        titre = x.get("title") or "?"
        mm = re.match(r"^(.*) \((\d{4})\)$", titre)
        sortie.append({"type": genre, "tmdb": tmdb, "titre": mm.group(1) if mm else titre, "annee": int(mm.group(2)) if mm else None,
                       "poster": ("https://image.tmdb.org/t/p/w342" + x["poster"]) if x.get("poster") else "", "resume": (x.get("overview") or "")[:300]})
    return sortie


def _chercher_suite(q, profil, f, phrase=None):
    items = memo("cherche:" + norm(q), 600, f)
    corrige = None
    art = lambda t: re.sub(r"^(?:the|le|la|les|l|un|une) (?=\S)", "", norm(t))
    items = sorted(items, key=lambda x: art(x["titre"]) != art(q))      # « les avengers » : « Avengers » avant les titres qui ne font que le citer
    try:       # remediation-titre-original (27/12) : titre d'origine ou alternatif déjà connu ici (« Sen to Chihiro ») : exact devant, début derrière
        ex, de = par_alias(q)
        pos = {(x["type"], x["tmdb"]): x for x in items}
        ex = [pos.get((x["type"], x["tmdb"]), x) for x in ex]      # déjà trouvé en ligne : ce résultat-là, remonté
        deja = {(x["type"], x["tmdb"]) for x in ex}
        items = ex + [x for x in items if (x["type"], x["tmdb"]) not in deja]
        deja |= {(x["type"], x["tmdb"]) for x in items}
        items = items + [x for x in de if (x["type"], x["tmdb"]) not in deja]
    except Exception as e:
        log("chercher (alias) : %s" % type(e).__name__)
        ex = []
    if not items:      # pertinence-20261228 : aucun titre de ce nom : la demande comprise en partie vaut mieux qu'un écran vide ou qu'une fausse correction
        try:
            rp = chercher_phrase(phrase or q, profil, partiel=True)
        except Exception as e:
            log("chercher (phrase en partie) : %s" % type(e).__name__)
            rp = None
        if rp is not None:
            return rp
    if not ex and len(norm(q)) >= 4 and (len(items) < 3 or not any(norm(q) in norm(x["titre"]) for x in items[:5])):          # 19/12 : recherche tolérante aux fautes (« interstelar », « dnue », « gray anatomy »)
        corrige = correction(q)
        if corrige:
            q2 = corrige
            def f2():
                r = CTX["dispo"].ombi("/api/v2/Search/multi/%s" % urllib.parse.quote(q2), {"movies": True, "tvShows": True, "people": False, "music": False}) or []
                return r
            try:
                deja = {(x["type"], x["tmdb"]) for x in items}
                plus = [x for x in _resultats(memo("cherche-brut:" + norm(q2), 600, f2)) if (x["type"], x["tmdb"]) not in deja]
                items = plus + items if not items else items + plus
            except Exception:
                corrige = None
        if corrige:      # le titre corrigé d'abord (« Interstellar » avant le court-métrage « Interstelar »)
            nc = norm(corrige)
            items = sorted(items, key=lambda x: (norm(x["titre"]) != nc, not norm(x["titre"]).startswith(nc)))
    if profil == "enfants":     # contrôle 18/12/2026 : la recherche du profil Enfants n'affiche que l'animation / le familial non adulte
        items = memo("cherche-enf:" + norm(q), 600, lambda: [x for x in items if ok_enfants(x["type"], x["tmdb"])])
        items = [x for x in items if not exclu(x["type"], x["tmdb"], x.get("titre"))]     # liste manuelle : appliquée hors cache (effet immédiat)
    ms = sys.modules.get("memesaga")
    return dict(_decorer(ms.grouper(items) if ms else items, profil), corrige=corrige)      # lot Recherche : une saga reste groupée, dans l'ordre de sortie


def _decorer(items, profil):
    """Statut local de chaque résultat (« Dans ta médiathèque », « Demandé », date…), Ma liste. (ia-autour-20261225 : sorti de _chercher_suite)."""
    if profil == "enfants":
        items = [x for x in items if not exclu(x["type"], x["tmdb"], x.get("titre"))]
    dispo = CTX["dispo"]
    sortie = []
    for x in items:
        c = dict(x, code="", badge="", detail="")
        try:
            loc = dispo.local(x["type"], x["tmdb"])        # Radarr/Sonarr/Kodi seulement (aucun indexeur)
        except Exception:
            loc = None
        if loc:
            c["code"] = "bib" if loc["code"] == "bib" else "encours"
            c["badge"] = "Dans ta médiathèque" if loc["code"] == "bib" else "Demandé"
        else:
            s = None
            try:
                s = dispo.statut_cache(x["type"], x["tmdb"])
            except Exception:
                pass
            if s:
                c.update(code=s.get("code"), badge=s.get("badge"), detail=s.get("detail"), date_fr=court(jour(s.get("date"))))
        if loc and loc.get("code") == "encours" and loc.get("sous") == "telechargement":
            c["badge"] = "%d %%" % int(loc.get("pct") or 0)
        c["dans_liste"] = dans_liste(profil, x["type"], x["tmdb"])
        sortie.append(c)
    return {"items": sortie}


# ---------------------------------------------------------------- bandes-annonces (relais vers media-trailers ; le jeton ne quitte pas le serveur)
def choix_youtube(genre, tmdb, profil, langue, d=None):
    """-> (identifiant YouTube, est_francais) d'après les vidéos TMDb d'Ombi. VF d'abord ; pour un film en VO (profil Parent) : VOST d'abord."""
    try:
        d = detail_ombi(genre, tmdb) if d is None else d
        d = {"videos": [v for v in ((d.get("videos") or {}).get("results") or []) if v.get("site") == "YouTube" and v.get("key")],
             "trailer": d.get("trailer") or ""}
    except Exception:
        d = {"videos": [], "trailer": ""}
    vids = d["videos"]
    vostfr_d_abord = False      # bande-annonce : VF d'abord pour tous (repli VO) ; la VOST n'est préférée nulle part

    def rang(v):
        n = (v.get("name") or "").lower()
        fr = v.get("iso_639_1") == "fr"
        bande = v.get("type") == "Trailer"
        vost = bool(re.search(r"vost|sous[- ]titr", n))
        vf = fr and not vost
        if fr and bande:
            score = 0 if (vost if vostfr_d_abord else vf) else 1
        elif fr and v.get("type") == "Teaser":
            score = 2
        elif bande:
            score = 3
        else:
            score = 4 if fr else 5
        return (score, 0 if re.search(r"officiel|official", n) else 1)
    if vids:
        v = sorted(vids, key=rang)[0]
        return v["key"], (v.get("iso_639_1") == "fr" and v.get("type") in ("Trailer", "Teaser"))
    t = d.get("trailer") or ""
    m = re.search(r"([A-Za-z0-9_-]{11})$", t)
    if not m and genre == "movie":   # fiches-completes-20261228 : aucune vidéo dans la fiche en ligne : celle que Radarr connaît
        f = next((x for x in CTX["dispo"].titres_arr("movie") if x.get("tmdbId") == tmdb), None) or {}
        m = re.fullmatch(r"([A-Za-z0-9_-]{11})", str(f.get("youTubeTrailerId") or ""))
    return (m.group(1) if m else ""), False


def bande_annonce(genre, tmdb, profil):
    if profil == "enfants" and enfants_refuse(genre, tmdb):     # pwa-bugs-20261222
        return {"ok": False, "youtube": None, "url": None, "message": "titre réservé au profil Parent"}
    m = CTX["dispo"].lire("meta", "%s:%d" % (genre, tmdb), 0) or {}
    yt, fr = choix_youtube(genre, tmdb, profil, code_langue(m) if m else "")
    sortie = {"ok": False, "youtube": yt or None, "url": None}
    if not TRAILERS_TOKEN:
        sortie["message"] = "relais des bandes-annonces non configuré"
        return sortie
    if not _SEM_BA.acquire(timeout=5):
        sortie["message"] = "deux bandes-annonces sont déjà en préparation : réessayez dans un instant"
        return sortie
    try:
        q = {"k": TRAILERS_TOKEN, "tmdb": tmdb, "type": genre}
        if yt:
            q["yt"] = yt
            if fr:
                q["lang"] = "fr"
        u = urllib.parse.urlsplit(TRAILERS)
        c = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=170)
        try:
            c.request("GET", "/trailer?" + urllib.parse.urlencode(q))
            r = c.getresponse()
            loc = r.getheader("Location") or ""
            r.read()
        finally:
            c.close()
        m2 = re.fullmatch(r"/v/([A-Za-z0-9_-]{11})\.mp4\?e=(\d+)&s=([0-9a-fA-F]+)", loc)
        if r.status == 302 and m2:
            sortie.update(ok=True, url="/w/ba/%s.mp4?e=%s&s=%s" % m2.groups())
        else:
            sortie["message"] = "aucune bande-annonce lisible ici" if r.status == 404 else "résolution impossible pour l'instant"
    except OSError:
        sortie["message"] = "service des bandes-annonces injoignable"
    finally:
        _SEM_BA.release()
    return sortie


def relayer_video(h, chemin, requete):
    m = re.fullmatch(r"/w/ba/([A-Za-z0-9_-]{11})\.mp4", chemin)
    q = dict(urllib.parse.parse_qsl(requete))
    if not m or not re.fullmatch(r"\d{1,12}", q.get("e", "")) or not re.fullmatch(r"[0-9a-fA-F]{8,128}", q.get("s", "")):
        return h.envoyer(400, {"erreur": "lien invalide"})
    u = urllib.parse.urlsplit(TRAILERS)
    c = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=60)
    try:
        ent = {"Range": h.headers["Range"]} if h.headers.get("Range") else {}
        c.request("GET", "/v/%s.mp4?%s" % (m.group(1), urllib.parse.urlencode({"e": q["e"], "s": q["s"]})), headers=ent)
        r = c.getresponse()
        h.send_response(r.status)
        for k in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
            if r.getheader(k):
                h.send_header(k, r.getheader(k))
        h.send_header("Cache-Control", "private, max-age=3600")
        h.send_header("Connection", "close")
        h.end_headers()
        if h.command == "HEAD":
            return
        while True:
            b = r.read(262144)
            if not b:
                break
            h.wfile.write(b)
    except (BrokenPipeError, ConnectionResetError):
        pass
    finally:
        c.close()
        h.close_connection = True


# ---------------------------------------------------------------- actions : Demander / Me prévenir (même logique que l'add-on TV script.demande.media)
PROFILS = {"movie": E.get("PROFIL_DEMANDE_FILMS", "2160p Remux VO"), "tv": E.get("PROFIL_DEMANDE_SERIES", "WEB-DL 2160p VO")}
PROFIL_ENFANTS = E.get("PROFIL_DEMANDE_ENFANTS", "Animation MULTi")
RACINES = {"movie": "/data/library/movies", "tv": "/data/library/tv"}


ETIQUETTE_ENFANTS = "enfants"


def etiquette_enfants(genre):
    arr = CTX["arr"]
    e = next((x["id"] for x in arr(genre, "tag") or [] if x.get("label") == ETIQUETTE_ENFANTS), None)
    return e if e is not None else arr(genre, "tag", "POST", {"label": ETIQUETTE_ENFANTS})["id"]


class DejaLa(Exception):
    """Ajout refusé parce que le titre est déjà là (ajouté entre-temps, ou non vu par la recherche de fiche)."""


def _poster(genre, tmdb, nom, chemin, t):
    """Ajout chez Radarr / Sonarr. Refus « 400 » : si le titre est en fait déjà là, c'est dit ainsi (DejaLa) au lieu d'une erreur de la station."""
    try:
        CTX["arr"](genre, chemin, "POST", t)
    except CTX["Erreur"] as e:
        if "HTTP 400" not in str(e):
            raise
        CTX["vider_cache"]()
        try:
            ex = deja_la(genre, tmdb, t.get("tvdbId"))
        except CTX["Erreur"]:
            ex = None
        if not ex:
            raise
        raise DejaLa(phrase_deja(genre, nom, ex))


def deja_la(genre, tmdb, tvdb=None):
    """chaine-page-20261228 : titre déjà présent chez la station (dict Radarr / Sonarr), ou None. Lecture seule.
    Film : GET movie?tmdbId=N (movie/lookup/tmdb renvoie id absent même pour un film déjà ajouté : 18 refus « déjà ajouté » le 27/12, film 1177369).
    Série : GET series?tvdbId=N si le numéro TheTVDB est connu, sinon la liste déjà gardée par dispo (par numéro TMDb)."""
    arr = CTX["arr"]
    if genre == "movie":
        r = arr("movie", "movie?tmdbId=%d" % int(tmdb))
    elif tvdb:
        r = arr("tv", "series?tvdbId=%d" % int(tvdb))
    else:
        r = [x for x in CTX["dispo"].titres_arr("tv") if isinstance(x, dict) and x.get("tmdbId") == tmdb]
    r = [r] if isinstance(r, dict) else r if isinstance(r, list) else []
    return next((x for x in r if isinstance(x, dict) and x.get("id")), None)


def phrase_deja(genre, nom, ex):
    """[pur] « déjà dans la médiathèque » seulement s'il y a un fichier ; sinon la demande existe déjà (en pause ou suivie)."""
    a_fichier = bool(ex.get("hasFile")) if genre == "movie" else ((ex.get("statistics") or {}).get("episodeFileCount") or 0) > 0
    if a_fichier or ex.get("monitored") is None:
        return "« %s » est déjà dans la médiathèque." % nom
    if not ex.get("monitored"):
        return "« %s » est déjà demandé, mais en pause : rien n'est cherché pour l'instant. Suivi dans Plus › Demandes." % nom
    return "« %s » est déjà demandé. Suivi dans Plus › Demandes." % nom


def ajouter(genre, tmdb, mode, profil):
    """mode = demander (recherche immédiate si le titre est sorti) | prevenir (surveillé ; recherche seulement s'il est déjà sorti)."""
    try:
        return _ajouter(genre, tmdb, mode, profil)
    except DejaLa as e:
        return False, str(e)


def _ajouter(genre, tmdb, mode, profil):
    arr, dispo = CTX["arr"], CTX["dispo"]
    if genre == "movie":
        t = arr("movie", "movie/lookup/tmdb?tmdbId=%d" % tmdb)
        t = (t[0] if t else None) if isinstance(t, list) else t
    else:
        r = arr("tv", "series/lookup?term=" + urllib.parse.quote("tmdb:%d" % tmdb)) or []
        t = r[0] if r else None
    if not t or not t.get("title"):
        return False, "Titre introuvable (TMDb %d)." % tmdb
    nom = "%s (%s)" % (t["title"], t["year"]) if t.get("year") else t["title"]
    if t.get("id"):
        return False, phrase_deja(genre, nom, t)
    try:      # chaine-page-20261228 : la recherche de fiche ne dit pas toujours que le titre est déjà là
        ex = deja_la(genre, tmdb, t.get("tvdbId"))
    except CTX["Erreur"]:
        ex = None
    if ex:
        return False, phrase_deja(genre, nom, ex)
    if profil == "enfants" and exclu(genre, tmdb, t.get("title"), t.get("originalTitle")):
        return False, "Profil Enfants : « %s » est dans la liste des titres réservés aux grands." % nom
    if profil == "enfants" and (not pour_enfants(t.get("genres") or [], t.get("certification")) or not ok_enfants(genre, tmdb)):
        return False, "Profil Enfants : seuls les dessins animés et les titres familiaux peuvent être demandés ici."
    try:
        m = dispo.meta(genre, tmdb)
        sorti = dispo.doit_chercher(genre, m)
    except Exception:
        sorti = True
    chercher_ = mode == "demander" or sorti
    noms = {v: k for k, v in CTX["profils"](genre).items()}
    pnom = PROFIL_ENFANTS if profil == "enfants" else PROFILS[genre]
    pid = noms.get(pnom) or noms.get(PROFILS[genre])
    if pid is None:
        return False, "Profil de qualité « %s » introuvable." % pnom
    t.update({"qualityProfileId": pid, "rootFolderPath": RACINES[genre], "monitored": True})
    if profil == "enfants":       # étiquette « enfants » : serveur.profil_auto garde « Animation MULTi » (VF) même pour un animé japonais
        t["tags"] = sorted(set(t.get("tags") or []) | {etiquette_enfants(genre)})
    if genre == "movie":
        t.update({"minimumAvailability": "released", "addOptions": {"searchForMovie": bool(chercher_), "monitor": "movieOnly"}})
        _poster(genre, tmdb, nom, "movie", t)
    else:
        futur = mode == "prevenir" and sorti            # série déjà diffusée : « Me prévenir » = nouveaux épisodes seulement, sans recherche
        t.update({"seasonFolder": True, "addOptions": {"monitor": "future" if futur else "all", "searchForMissingEpisodes": bool(chercher_) and not futur,
                                                       "searchForCutoffUnmetEpisodes": False}})
        _poster(genre, tmdb, nom, "series", t)
    CTX["journaliser"]("web" + ("-enfants" if profil == "enfants" else ""), genre, nom, "demandé" if mode == "demander" else "surveillé (me prévenir)")
    _MEMO.pop("vitrine:" + profil, None)
    CTX["vider_cache"]()
    if mode == "prevenir" and genre == "tv" and sorti:
        return True, "« %s » est suivi : les prochains épisodes seront téléchargés automatiquement, notification à l'arrivée." % nom
    if mode == "prevenir" and not sorti:
        return True, "« %s » est surveillé : téléchargement automatique à la sortie, notification à l'arrivée." % nom
    return True, "Demande envoyée : « %s ». Suivi dans Plus › Demandes." % nom   # idees-20261226 : « En cours » a quitté l'accueil le 25/12


def action(c):
    """Pré-traitement de POST /w/action. -> réponse (dict) ou None pour laisser serveur.action_web faire."""
    profil = "enfants" if c.get("profil") == "enfants" else "parent"
    a = c.get("action")
    if sys.modules.get("biblio"):                       # BILAN-20261219 : ménage, séries en pause, réglages (refus Enfants dans biblio.action)
        r_ = sys.modules["biblio"].action(c, profil)
        if r_ is not None:
            return r_
    if a == "liste_auto":                                # sorties-20261219 : demande automatique à la sortie numérique (option par titre)
        genre, so = c.get("type"), sys.modules.get("sorties")
        if genre not in ("movie", "tv") or not str(c.get("tmdb", "")).isdigit() or not so:
            return {"ok": False, "message": "Cette demande n'a pas été comprise."}
        tmdb = int(c["tmdb"])
        if profil == "enfants" and not ok_enfants(genre, tmdb):
            return {"ok": False, "refuse": True, "message": "Profil Enfants : seuls les dessins animés et les titres familiaux vont dans la liste."}
        return {"ok": True, "message": so.liste_auto(profil, genre, tmdb, bool(c.get("actif", True)))}
    if a in ("liste_ajouter", "liste_retirer"):          # « Ma liste » (19/12) : rien n'est téléchargé
        genre = c.get("type")
        if genre not in ("movie", "tv") or not str(c.get("tmdb", "")).isdigit():
            return {"ok": False, "message": "Cette demande n'a pas été comprise."}
        tmdb = int(c["tmdb"])
        if a == "liste_ajouter" and profil == "enfants" and not ok_enfants(genre, tmdb):
            return {"ok": False, "refuse": True, "message": "Profil Enfants : seuls les dessins animés et les titres familiaux vont dans la liste."}
        liste_modifier(profil, genre, tmdb, a == "liste_ajouter")
        return {"ok": True, "message": "Ajouté à Ma liste." if a == "liste_ajouter" else "Retiré de Ma liste."}
    if a == "ignorer":
        g = sys.modules.get("gouts")
        if not g or not hasattr(g, "ignorer") or c.get("type") not in ("movie", "tv") or not str(c.get("tmdb", "")).isdigit():
            return {"ok": False, "message": "« Ne plus proposer » n'est pas disponible."}
        ok, msg = g.ignorer(profil, c["type"], int(c["tmdb"]))
        _MEMO.pop("vitrine:" + profil, None)
        return {"ok": ok, "message": msg}
    if a in ("demander", "prevenir"):
        genre = c.get("type")
        if genre not in ("movie", "tv") or not str(c.get("tmdb", "")).isdigit():
            return {"ok": False, "message": "Cette demande n'a pas été comprise."}
        try:
            ok, msg = ajouter(genre, int(c["tmdb"]), a, profil)
        except (CTX["Erreur"], CTX["dispo"].Erreur) as e:
            log("ajouter %s %s : %s" % (genre, c.get("tmdb"), e))   # lot « erreurs et mots » : détail au journal
            return {"ok": False, "refuse": True, "cause": "demande", "message": "La demande n'est pas partie. Rien n'a été enregistré."}
        return {"ok": ok, "refuse": not ok, "message": msg}
    if profil == "enfants" and a in ("supprimer", "annuler", "ameliorer", "garder"):   # pwa-bugs-20261222 : « Protéger du ménage » aussi (bouton masqué, route ouverte)
        return {"ok": False, "refuse": True, "message": "Profil Enfants : action réservée au profil Parent."}
    if a == "relancer":
        cle = (c.get("type"), str(c.get("id")))
        dern = _RELANCE.get(cle, 0)
        if time.time() - dern < ANTI_RELANCE:
            reste = int((ANTI_RELANCE - (time.time() - dern)) / 60) + 1
            return {"ok": False, "refuse": True, "message": "Recherche déjà relancée il y a peu : nouvel essai possible dans %d min." % reste}
        _RELANCE[cle] = time.time()
        for k in [k for k, v in _RELANCE.items() if time.time() - v > ANTI_RELANCE]:
            _RELANCE.pop(k, None)
    return None


# ---------------------------------------------------------------- aiguillage GET /w/*
def get(h, chemin, requete):
    """Appelé par serveur.do_GET pour chemin dans ROUTES ou sous /w/ba/."""
    if chemin.startswith("/w/ba/"):
        if not h.exiger_web():
            return
        return relayer_video(h, chemin, requete)
    if chemin == "/api/sorties-ma-liste":     # BILAN-20261219 : jeton DEMANDES_API_TOKEN (comme /api/ma-liste), pour la rangée Kodi
        if not h.autorise_api():
            return h.envoyer(401, {"erreur": "non autorisé"})
        p_ = (urllib.parse.parse_qs(requete).get("profil") or ["parent"])[0]
        if p_ not in ("parent", "enfants") or not sys.modules.get("sorties"):
            return h.envoyer(400, {"erreur": "profil inconnu"})
        return h.envoyer(200, sys.modules["sorties"].api_ma_liste(p_))
    if not h.exiger_web():
        return
    q = {k: v[0] for k, v in urllib.parse.parse_qs(requete).items()}
    profil = "enfants" if q.get("profil") == "enfants" else "parent"
    try:
        if chemin == "/w/vue":
            r_ = vue(profil)
            f_ = sys.modules.get("foyer")      # pwa-suite-20261224 : « demandé par » (quand le foyer a plus d'un profil adulte)
            if f_:
                par, noms = f_.demandes_par(), {p["id"]: p["nom"] for p in f_.liste()}
                r_ = dict(r_, demandes=[dict(d, par=noms.get(par.get((d.get("type"), int(d.get("tmdb") or 0)))), par_id=par.get((d.get("type"), int(d.get("tmdb") or 0)))) if par.get((d.get("type"), int(d.get("tmdb") or 0))) in noms else d
                                        for d in r_.get("demandes") or []])
            return h.envoyer(200, r_)
        if chemin == "/w/vitrine":
            v_ = vitrine(profil)
            in_ = sys.modules.get("intelligence")     # pwa-suite-20261224 (lot 2) : la vraie raison du score (usage/scores-<profil>.json)
            if in_ and profil != "enfants" and v_.get("pour_toi"):
                try:
                    f_ = sys.modules.get("foyer")
                    rs = in_.raisons((f_.qui() if f_ else None) or "parent")
                    if rs:
                        v_ = dict(v_, pour_toi=[dict(x, raison=rs[(x.get("type"), x.get("tmdb"))]) if (x.get("type"), x.get("tmdb")) in rs else x
                                                for x in v_["pour_toi"]])
                except Exception as e:
                    log("raisons : %s" % type(e).__name__)
            return h.envoyer(200, v_)
        if chemin == "/w/chercher":
            return h.envoyer(200, chercher(q.get("q", ""), profil))
        if chemin == "/w/calendrier":
            return h.envoyer(200, calendrier(profil))
        if chemin == "/w/reprendre":
            return h.envoyer(200, reprendre(profil))
        if chemin == "/w/ma-liste":
            return h.envoyer(200, ma_liste(profil))
        if chemin in ("/w/bilan", "/w/menage") and sys.modules.get("biblio"):     # BILAN-20261219
            b_ = sys.modules["biblio"]
            return h.envoyer(200, b_.bilan(q.get("profil") or profil) if chemin == "/w/bilan" else b_.menage_page(profil))
        if chemin == "/w/sagas" and sys.modules.get("sorties"):
            return h.envoyer(200, sys.modules["sorties"].sagas(profil))
        if chemin in ("/w/fiche", "/w/bande-annonce"):
            genre = {"movie": "movie", "tv": "tv"}.get(q.get("type"))
            if not genre or not q.get("tmdb", "").isdigit():
                return h.envoyer(400, {"erreur": "paramètres : type=movie|tv, tmdb=<identifiant>"})
            if chemin == "/w/fiche":
                return h.envoyer(200, fiche(genre, int(q["tmdb"]), profil))
            return h.envoyer(200, bande_annonce(genre, int(q["tmdb"]), profil))
    except (CTX["Erreur"], CTX["dispo"].Erreur) as e:
        return h.envoyer(502, {"erreur": str(e)})
    return h.envoyer(404, {"erreur": "inconnu"})


# ================================================================ ajouts du 19/12/2026 (chantier portails-20261219)
# Fiche enrichie, recherche tolérante, calendrier des sorties, « Reprendre » (Kodi, lecture seule), « Ma liste », disponibilité Ombi.
# Aucun indexeur n'est interrogé ici ; Kodi : lectures JSON-RPC seulement ; Radarr/Sonarr : lectures seulement (calendrier, fiches).

def detail_ombi(genre, tmdb):
    """Fiche TMDb complète d'Ombi (casting, durée, vidéos…), gardée 12 h en mémoire."""
    return memo("detail:%s:%d" % (genre, tmdb), 12 * 3600, lambda: CTX["dispo"].ombi(
        ("/api/v2/Search/movie/%d" if genre == "movie" else "/api/v2/Search/tv/moviedb/%d") % tmdb) or {})


VISE = {"parent": "Visé : 4K Dolby Vision (FEL > MEL > P8 > HDR10), son TrueHD Atmos ou DTS:X quand ils existent",
        "enfants": "Visé : meilleure version MULTi (piste VF incluse)"}


def enrichir_fiche(genre, tmdb, s, profil, d=None):
    gardee = d is not None        # perf-chaine : copie de fiches_cache, écrite avec la méta et les dates : rien à redemander ici
    if d is None:
        try:
            d = detail_ombi(genre, tmdb)
        except Exception as e:          # fiches-completes-20261228 : base en ligne muette : la qualité, la liste et les sources locales restent données
            log("détail %s:%d : %s" % (genre, tmdb, type(e).__name__))
            d = {}
    sortie = {"tagline": d.get("tagline") or "", "youtube": None, "vise": VISE.get(profil, "")}
    if genre == "movie":
        cr = d.get("credits") or {}
        sortie["casting"] = [{"nom": x.get("name"), "role": x.get("character") or ""} for x in (cr.get("cast") or [])[:8] if x.get("name")]
        sortie["realisation"] = [x.get("name") for x in cr.get("crew") or [] if x.get("job") == "Director"][:2]
        sortie["duree"] = int(d.get("runtime") or 0)
        try:
            cf = certif_film(tmdb)
            sortie["certif"] = cf.split(":", 1)[1] if cf else ""
        except Exception:
            sortie["certif"] = ""
        coll = d.get("belongsToCollection") or {}
        sortie["saga"] = coll.get("name") or ""
    else:
        sortie["casting"] = [{"nom": x.get("person"), "role": x.get("character") or ""} for x in (d.get("cast") or [])[:8] if x.get("person")]
        sortie["realisation"] = []
        sortie["duree"] = int(d.get("runtime") or 0)
        sortie["certif"] = d.get("certification") or ""
        sortie["chaine"] = (d.get("network") or {}).get("name") or ""
        sortie["saisons"] = len([x for x in d.get("seasonRequests") or [] if x.get("seasonNumber")])
    try:
        sortie["youtube"] = choix_youtube(genre, tmdb, profil, "", d)[0] or None
    except Exception:
        pass
    # qualité : version disponible (nom de la release vérifiée la nuit) ou version déjà dans la médiathèque (Radarr/Sonarr)
    q = []
    if s.get("code") == "dispo" and s.get("release"):
        q = tech(0, "", "", "", s.get("release") or "")
        sortie["qualite_source"] = "disponible"
    elif s.get("code") == "bib":
        t = next((x for x in CTX["dispo"].titres_arr(genre) if x.get("tmdbId") == tmdb), None)
        if t:
            q = badges_tech_film(t) if genre == "movie" else badges_tech_serie(t)
            sortie["qualite_source"] = "mediatheque"
            if genre == "movie":   # pwa-suite-20261224 (cohérence, constat 18) : la durée du fichier possédé, plus celle de TMDb
                try:
                    h_, m_, s2 = [int(float(x)) for x in str((((t.get("movieFile") or {}).get("mediaInfo")) or {}).get("runTime") or "").split(":")]
                    if h_ * 60 + m_ > 20:
                        sortie["duree"] = h_ * 60 + m_ + (1 if s2 >= 30 else 0)
                except (ValueError, TypeError):
                    pass
    sortie["qualite"] = q
    f_ = sys.modules.get("foyer")
    if genre == "movie" and s.get("code") == "bib" and profil != "enfants" and not (f_ and f_.enfant(profil)):
        try:   # vague 3, lot 4 : édition et langue du fichier possédé, en mots, sous le titre (affichage seul ; rien pour Enfants)
            r_ = sys.modules.get("regarder")
            sortie["reperes"] = r_.reperes_fiche(tmdb) if r_ else {}
        except Exception as e:
            log("repères de la fiche %d : %s" % (tmdb, type(e).__name__))
    sortie["dans_liste"] = dans_liste(profil, genre, tmdb)
    so = sys.modules.get("sorties")          # sorties-20261219 : jalons de sortie, bonne version attendue, option auto
    if so:
        try:
            sortie["sorties"] = so.jalons(genre, tmdb, gardee, profil)
        except Exception as e:
            log("jalons %s:%d : %s" % (genre, tmdb, type(e).__name__))
        sortie["auto"] = so.est_auto(profil, genre, tmdb)
    return sortie


# ---------------------------------------------------------------- recherche tolérante aux fautes
def vocabulaire():
    """Titres connus (Radarr, Sonarr, fiches TMDb déjà en cache) -> {forme normalisée: titre} ; mots -> fréquence. 1 h en mémoire."""
    def f():
        titres = {}
        for genre in ("movie", "tv"):
            for t in CTX["dispo"].titres_arr(genre):
                for k in ("title", "originalTitle"):
                    if t.get(k):
                        titres.setdefault(norm(t[k]), t[k])
        try:
            with CTX["dispo"].VERROU, CTX["dispo"].db() as c:
                lignes = c.execute("SELECT json FROM meta WHERE cle GLOB 'movie:[0-9]*' OR cle GLOB 'tv:[0-9]*' OR cle GLOB 'reco:*'").fetchall()
            for (j,) in lignes:
                v = json.loads(j)
                for x in (v if isinstance(v, list) else [v]):
                    for k in ("titre", "titre_orig"):
                        if isinstance(x, dict) and x.get(k):
                            titres.setdefault(norm(x[k]), x[k])
        except Exception as e:
            log("vocabulaire : %s" % type(e).__name__)
        titres.pop("", None)
        mots = {}
        for n in titres:
            for m in n.split():
                if len(m) >= 3:
                    mots[m] = mots.get(m, 0) + 1
        return {"titres": titres, "mots": mots}
    return memo("vocabulaire", 3600, f)


def alias_titres():
    """remediation-titre-original (27/12) : titres d'origine et alternatifs DÉJÀ connus de la station (fiches en cache, Radarr/Sonarr) ->
    {"alias": {forme normalisée: [(genre, tmdb)]}, "noms": {(genre, tmdb): (titre, année)}}. 1 h en mémoire, aucune requête de plus."""
    def f():
        alias, noms = {}, {}

        def ajouter(g, n, *ts):
            for t in ts:
                k = norm(t) if isinstance(t, str) else ""
                if k and (g, n) not in alias.setdefault(k, []):
                    alias[k].append((g, n))
        try:
            with CTX["dispo"].VERROU, CTX["dispo"].db() as c:
                lignes = c.execute("SELECT cle, json FROM meta WHERE cle GLOB 'movie:[0-9]*' OR cle GLOB 'tv:[0-9]*'").fetchall()
            for cle, j in lignes:
                x, (g, n) = json.loads(j), cle.split(":", 1)
                if isinstance(x, dict) and n.isdigit() and x.get("titre"):
                    noms[(g, int(n))] = (x["titre"], x.get("annee"))
                    alt = x.get("alternes")
                    ajouter(g, int(n), x.get("titre_orig"), *(alt if isinstance(alt, list) else []))
        except Exception as e:
            log("alias_titres : %s" % type(e).__name__)
        for g in ("movie", "tv"):
            for t in CTX["dispo"].titres_arr(g) or []:
                n = t.get("tmdbId") if isinstance(t, dict) else None
                if isinstance(n, int) and n > 0 and t.get("title"):
                    noms.setdefault((g, n), (t["title"], t.get("year") or None))
                    ajouter(g, n, t["title"], t.get("originalTitle"), *[a.get("title") for a in t.get("alternateTitles") or [] if isinstance(a, dict)])
        return {"alias": alias, "noms": noms}
    return memo("alias-titres", 3600, f)


def par_alias(q):
    """-> (exacts, débuts) : titres dont un nom d'origine ou alternatif vaut la recherche (« Sen to Chihiro » -> « Le Voyage de Chihiro »),
    ou commence par elle (4 lettres au moins). Format des résultats de recherche ; 8 au plus."""
    n = norm(q)
    if len(n) < 3:
        return [], []
    v = alias_titres()
    ex, de, vus = [], [], set()
    sans = lambda a: re.sub(r"^(?:the|le|la|les|l) (?=\S)", "", a)      # « lord of the rings » = « The Lord of the Rings… » (pertinence-20261228)
    debuts = [ids for a, ids in v["alias"].items() if a.startswith(n + " ") or sans(a).startswith(sans(n) + " ")] if len(n) >= 4 else []
    for cible, ids in [(ex, v["alias"].get(n, []))] + [(de, x) for x in debuts]:
        for g, t in ids:
            if (g, t) not in vus and len(vus) < 8:
                vus.add((g, t))
                titre, annee = v["noms"].get((g, t), (None, None))
                if titre:
                    cible.append({"type": g, "tmdb": t, "titre": titre, "annee": annee, "poster": _poster_tmdb(g, t), "resume": ""})
    return ex, de


def correction(q):
    """-> titre corrigé (ou None) : titre entier proche, sinon mot à mot. « interstelar » -> « Interstellar », « gray anatomy » -> « grey s anatomy »."""
    v = vocabulaire()
    n = norm(q)
    if not n or n in v["titres"]:
        return None
    cles = list(v["titres"])

    def meilleur(w, pool, seuil, freq=None):
        """Plus proche candidat ; bonus aux lettres inversées (« dnue » -> « dune ») et aux mots fréquents."""
        cands = difflib.get_close_matches(w, pool, 6, seuil)
        if not cands:
            return None
        note = lambda c: difflib.SequenceMatcher(None, w, c).ratio() + (0.25 if sorted(c) == sorted(w) else 0) \
            + (0.1 if len(c) == len(w) else 0) + (0.02 * min((freq or {}).get(c, 0), 5))
        return max(cands, key=note)
    # 1) titre entier (ou début de titre)
    m = meilleur(n, cles, 0.74)
    if m:
        return v["titres"][m]
    debuts = {k[:len(n) + 2].strip(): k for k in cles if len(k) > len(n)}
    m = difflib.get_close_matches(n, list(debuts), 1, 0.84)
    if m:
        return v["titres"][debuts[m[0]]]
    # 2) mot à mot
    mots, change = [], False
    for w in n.split():
        if w in v["mots"] or len(w) < 4:
            mots.append(w)
            continue
        c = meilleur(w, list(v["mots"]), 0.72, v["mots"])
        mots.append(c or w)
        change = change or bool(c)
    return " ".join(mots) if change else None


# ---------------------------------------------------------------- calendrier des sorties (séries et films suivis + sorties « pour toi »)
JOURS_SEM = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]


def libelle_jour(d):
    a = datetime.date.today()
    if d == a:
        return "Aujourd'hui"
    if d == a + datetime.timedelta(days=1):
        return "Demain"
    if d == a - datetime.timedelta(days=1):
        return "Hier"
    return "%s %s" % (JOURS_SEM[d.weekday()], court(d))


def _affiche_arr(t):
    try:
        return CTX["dispo"].CTX["affiche"](t)
    except Exception:
        return ""


def _titre_fr(genre, tmdb, defaut):
    m = CTX["dispo"].lire("meta", "%s:%d" % (genre, tmdb), 0) if tmdb else None
    t = (m or {}).get("titre") or defaut
    return t if re.search(r"[A-Za-zÀ-ÿ]", t or "") else defaut


def calendrier(profil):
    return memo("calendrier:" + profil, 600, lambda: _calendrier(profil))


def _calendrier(profil):
    arr, a = CTX["arr"], datetime.date.today()
    enf = profil == "enfants"
    evts = []
    # séries suivies : épisodes surveillés de Sonarr (hier -> +45 j)
    try:
        eps = arr("tv", "calendar?start=%s&end=%s&includeSeries=true&unmonitored=false" % (a - datetime.timedelta(days=1), a + datetime.timedelta(days=45))) or []
    except Exception as e:
        log("calendrier Sonarr : %s" % type(e).__name__)
        eps = []
    groupes = {}
    for e in eps:
        se = e.get("series") or {}
        if not e.get("monitored") or not se.get("monitored"):
            continue
        try:
            h = datetime.datetime.fromisoformat(e["airDateUtc"].replace("Z", "+00:00")).astimezone()
        except (KeyError, ValueError):
            continue
        tmdb = se.get("tmdbId") or 0
        if enf and (not pour_enfants(se.get("genres") or [], se.get("certification")) or exclu("tv", tmdb, se.get("title")) or not ok_enfants("tv", tmdb, se.get("title"))):   # registre-20261219
            continue
        cle = (h.date(), se.get("id"))
        g = groupes.setdefault(cle, {"date": h.date().isoformat(), "heure": h.strftime("%H:%M"), "type": "tv", "tmdb": tmdb, "id": se.get("id"),
                                      "titre": _titre_fr("tv", tmdb, se.get("title") or "?"), "poster": _affiche_arr(se), "eps": [], "fichiers": 0,
                                      "genre_evt": "episode", "suivi": True, "langue_prevue": langue_prevue(se.get("genres"), code_langue(se), profil)})
        g["eps"].append((e.get("seasonNumber"), e.get("episodeNumber"), e.get("title") or ""))
        g["fichiers"] += 1 if e.get("hasFile") else 0
    for g in groupes.values():
        eps_ = sorted(g.pop("eps"))
        s0, e0, t0 = eps_[0]
        g["sous"] = "S%d · É%d" % (s0, e0) + (" à É%d" % eps_[-1][1] if len(eps_) > 1 else "")   # vague 3 lot 12 (constat 16) : une seule écriture à l'écran
        g["sous"] = g["sous"] + (" · %s" % t0 if len(eps_) == 1 and t0 and not t0.startswith("Episode ") else "")
        if e0 == 1:
            g["sous"] = ("Nouvelle série · " if s0 == 1 else "Nouvelle saison · ") + g["sous"]
        g["etat"] = "Téléchargé" if g["fichiers"] >= len(eps_) else ""
        g.pop("fichiers")
        evts.append(g)
    # films surveillés de Radarr : cinéma, sortie numérique, Blu-ray (-3 j -> +180 j ; dates FR de la fiche TMDb quand elles existent)
    try:
        films = arr("movie", "calendar?start=%s&end=%s&unmonitored=false" % (a - datetime.timedelta(days=3), a + datetime.timedelta(days=180))) or []
    except Exception as e:
        log("calendrier Radarr : %s" % type(e).__name__)
        films = []
    if sys.modules.get("sorties"):           # sorties-20261219 : + films surveillés sans fichier hors fenêtre Radarr (au cinéma, date numérique estimée)
        vus_ = {t.get("tmdbId") for t in films}
        films += [t for t in CTX["dispo"].titres_arr("movie") if t.get("monitored") and not t.get("hasFile") and t.get("tmdbId") not in vus_
                  and not t.get("isAvailable") and jour(t.get("inCinemas")) and jour(t.get("inCinemas")) >= a - datetime.timedelta(days=200)]
    for t in films:
        if not t.get("monitored"):
            continue
        tmdb = t.get("tmdbId") or 0
        if enf and (not pour_enfants(t.get("genres") or [], t.get("certification")) or exclu("movie", tmdb, t.get("title")) or not ok_enfants("movie", tmdb, t.get("title"))):   # registre-20261219
            continue
        m = CTX["dispo"].lire("meta", "movie:%d" % tmdb, 0) or {}
        base = {"type": "movie", "tmdb": tmdb, "id": t.get("id"), "titre": _titre_fr("movie", tmdb, t.get("title") or "?"), "poster": _affiche_arr(t),
                "suivi": True, "langue_prevue": langue_prevue(t.get("genres"), code_langue(t), profil), "etat": "Téléchargé" if t.get("hasFile") else ""}
        vus = set()
        so = sys.modules.get("sorties")      # sorties-20261219 : jalons détaillés (cinéma FR, numérique, VOD FR, Blu-ray/4K UHD) s'ils sont en cache
        J = []
        if so:
            try:
                J = so.jalons("movie", tmdb, True, profil)
            except Exception:
                J = {}
        if J and J.get("jalons"):
            bonne = (J.get("bonne") or {})
            for x in J["jalons"]:
                d = jour(x["date"])
                if not d or d < a - datetime.timedelta(days=3) or d > a + datetime.timedelta(days=180):
                    continue
                s_ = x["quoi"] + (" · WEB-DL 4K attendue" if x["cle"] == "numerique" or (x["cle"] == "vod" and not any(y["cle"] == "numerique" for y in J["jalons"])) else "") \
                    + (" · remux UHD attendu" if x["cle"] == "physique" or (x["cle"] == "physique_fr" and not any(y["cle"] == "physique" for y in J["jalons"])) else "")
                evts.append(dict(base, date=d.isoformat(), heure="", sous=s_, genre_evt="cinema" if x["cle"] == "cinema" else "video", bonne=bonne.get("texte") or ""))
            d = jour(bonne.get("date"))
            if bonne.get("estime") and d and a <= d <= a + datetime.timedelta(days=180):
                evts.append(dict(base, date=d.isoformat(), heure="", sous="WEB-DL 4K attendue (estimation : pas encore de date numérique)", genre_evt="video",
                                 bonne=bonne.get("texte") or ""))
            continue
        for champ, champ_fr, quoi in (("inCinemas", "cin_fr", "Au cinéma"), ("digitalRelease", "vid_fr", "Sortie vidéo (VOD)"), ("physicalRelease", None, "Blu-ray / DVD")):
            d = jour(m.get(champ_fr)) if champ_fr else None
            d = d or jour(t.get(champ))
            if not d or d < a - datetime.timedelta(days=3) or d > a + datetime.timedelta(days=180) or (quoi, d) in vus:
                continue
            vus.add((quoi, d))
            evts.append(dict(base, date=d.isoformat(), heure="", sous=quoi + ("" if champ_fr and m.get(champ_fr) else " (date US)" if champ != "physicalRelease" else ""),
                             genre_evt="cinema" if champ == "inCinemas" else "video"))
    # Ma liste (sorties-20261219) : titres à voir plus tard pas encore demandés, avec leurs jalons en cache
    so = sys.modules.get("sorties")
    deja = {(e["type"], e["tmdb"]) for e in evts}
    for x in (liste_lire().get(_dp(profil)) or []) if so else []:      # revue-code 29/12 (constat 3) : liste du profil de données, comme _ma_liste
        genre, tmdb = x.get("type"), int(x.get("tmdb") or 0) if str(x.get("tmdb", "")).isdigit() else 0
        if genre not in ("movie", "tv") or not tmdb or (genre, tmdb) in deja:
            continue
        try:
            J = so.jalons(genre, tmdb, True, profil)
        except Exception:
            continue
        m = CTX["dispo"].lire("meta", "%s:%d" % (genre, tmdb), 0) or {}
        for j_ in J.get("jalons") or []:
            d = jour(j_["date"])
            if not d or d < a - datetime.timedelta(days=3) or d > a + datetime.timedelta(days=180):
                continue
            evts.append({"type": genre, "tmdb": tmdb, "titre": _titre_fr(genre, tmdb, m.get("titre") or "?"), "poster": m.get("poster") or "", "date": d.isoformat(),
                         "heure": "", "sous": j_["quoi"], "genre_evt": "liste", "suivi": True, "liste": True, "auto": bool(x.get("auto")),
                         "langue_prevue": langue_prevue(m.get("genres"), code_langue(m), profil), "bonne": (J.get("bonne") or {}).get("texte") or ""})
        bo = J.get("bonne") or {}
        d = jour(bo.get("date"))
        if bo.get("estime") and d and a <= d <= a + datetime.timedelta(days=180):
            evts.append({"type": genre, "tmdb": tmdb, "titre": _titre_fr(genre, tmdb, m.get("titre") or "?"), "poster": m.get("poster") or "", "date": d.isoformat(),
                         "heure": "", "sous": "WEB-DL 4K attendue (estimation : pas encore de date numérique)", "genre_evt": "liste", "suivi": True, "liste": True,
                         "auto": bool(x.get("auto")), "langue_prevue": langue_prevue(m.get("genres"), code_langue(m), profil), "bonne": bo.get("texte") or ""})
    # sorties « pour toi » non suivies (vitrine Bientôt déjà calculée : aucune requête)
    try:
        vit = vitrine(profil)
    except Exception:
        vit = {}
    deja = {(e["type"], e["tmdb"]) for e in evts}
    for c in vit.get("bientot") or []:
        d = jour(c.get("date"))
        if not d or d < a or d > a + datetime.timedelta(days=180) or (c["type"], c["tmdb"]) in deja:
            continue
        evts.append({"type": c["type"], "tmdb": c["tmdb"], "titre": c["titre"], "poster": c.get("poster") or "", "date": d.isoformat(), "heure": "",
                     "sous": c.get("raison") or ("Sortie vidéo" if c.get("code") == "cinema" else "Sortie"),
                     "genre_evt": "suggestion", "suivi": False, "code": c.get("code"), "langue_prevue": c.get("langue_prevue"), "note": c.get("note")})
    evts.sort(key=lambda e: (e["date"], 0 if e.get("suivi") else 1, e.get("heure") or "99", e["titre"]))
    jours = []
    for e in evts:
        if not jours or jours[-1]["date"] != e["date"]:
            jours.append({"date": e["date"], "libelle": libelle_jour(datetime.date.fromisoformat(e["date"])), "items": []})
        jours[-1]["items"].append(e)
    return {"jours": jours, "n": len(evts), "maj": int(time.time())}


# ---------------------------------------------------------------- « Reprendre » : en cours de lecture sur Kodi (JSON-RPC en LECTURE seule)
def _kodi(methode, params):
    return CTX["dispo"].CTX["kodi"](methode, params) or {}


def _poster_tmdb(genre, tmdb, defaut=""):
    m = CTX["dispo"].lire("meta", "%s:%d" % (genre, tmdb), 0) if tmdb else None
    if m and m.get("poster"):
        return m["poster"]
    t = next((x for x in CTX["dispo"].titres_arr(genre) if x.get("tmdbId") == tmdb), None) if tmdb else None
    return _affiche_arr(t) if t else defaut


def _reprendre_commun(profil):
    """pwa-verif-20261226 : « Reprendre » de la donnée commune (accueil.reprises : même règle que l'accueil, la fiche et la télécommande), box éteinte ou non.
    None : calcul de la station absent, l'ancienne lecture de Kodi sert de repli."""
    A, V, pid = sys.modules.get("accueil"), sys.modules.get("vues"), _dp(profil)
    if not A or not V or not isinstance(A.d_(A.lire("reprises.json").get("profils")).get(pid), list) or V.de(pid) is None:
        return None
    f_ = sys.modules.get("foyer")
    enf, items = profil == "enfants" or bool(f_ and f_.enfant(pid)), []
    for x in A.reprises(pid, enf)[:16]:
        if enf and (exclu(x["type"], x["tmdb"], x["titre"]) or not ok_enfants(x["type"], x["tmdb"], x["titre"])):
            continue
        ep, reste = "S%d · É%d" % (x["s"], x["e"]) if x["s"] is not None else "", "reste %s" % duree_txt(x["reste"] * 60) if x["reste"] else ""   # audits-20261227 (constat 16) : « S1 · É2 » partout à l'écran
        items.append({"type": x["type"], "tmdb": x["tmdb"], "titre": x["titre"], "annee": x["annee"], "pct": x["pct"], "poster": x["poster"] or _poster_tmdb(x["type"], x["tmdb"]),
                      "sous": "Prochain : " + ep + (" · %d non vus" % x["non_vus"] if x["non_vus"] > 1 else "") if x["suite"] else " · ".join(b for b in (ep, reste) if b),
                      "quand": x["quand"], "s": x["s"], "e": x["e"]})
    return {"items": items, "kodi": True}


def reprendre(profil):
    try:
        r = _reprendre_commun(profil)
        if r is not None:
            return r
    except Exception as e:
        log("reprendre (donnée commune) : %s" % type(e).__name__)
    try:
        r = memo("reprendre:" + profil, 60, lambda: _reprendre(profil))
    except Exception:
        return {"items": [], "kodi": False}
    f_ = sys.modules.get("foyer")       # pwa-suite-20261224 : une reprise de la TV va au profil de sa dernière séance (avant : Parent)
    if f_:
        try:
            pid, props = _dp(profil), f_.proprietaires()
            r = dict(r, items=[x for x in r.get("items") or [] if f_.reprise_visible(x.get("type"), x.get("tmdb"), pid, props)])
        except Exception as e:
            log("reprendre (profils) : %s" % type(e).__name__)
    return r


def _reprendre(profil):
    enf = profil == "enfants"
    items = []
    films = _kodi("VideoLibrary.GetMovies", {"filter": {"field": "inprogress", "operator": "true", "value": ""}, "limits": {"end": 12},
                                             "properties": ["title", "year", "resume", "uniqueid", "lastplayed", "genre", "playcount"], "sort": {"method": "lastplayed", "order": "descending"}})
    for f in films.get("movies") or []:
        r = f.get("resume") or {}
        if f.get("playcount"):      # pwa-verif-20261226 : déjà vu, revisionnage non prouvé
            continue
        tmdb = int((f.get("uniqueid") or {}).get("tmdb") or 0)
        if enf and (not pour_enfants(f.get("genre")) or exclu("movie", tmdb, f.get("title")) or not ok_enfants("movie", tmdb, f.get("title"))):   # registre-20261219 : + règles TMDb (animé ja, adulte)
            continue
        if not r.get("total"):
            continue
        pct = int(100 * r["position"] / r["total"])
        items.append({"type": "movie", "tmdb": tmdb, "titre": _titre_fr("movie", tmdb, f.get("title")), "annee": f.get("year"), "pct": pct,
                      "sous": "reste %s" % duree_txt(r["total"] - r["position"]), "quand": f.get("lastplayed") or "", "poster": _poster_tmdb("movie", tmdb)})
    eps = _kodi("VideoLibrary.GetEpisodes", {"filter": {"field": "inprogress", "operator": "true", "value": ""}, "limits": {"end": 12},
                                             "properties": ["showtitle", "season", "episode", "resume", "tvshowid", "lastplayed", "title", "playcount"],
                                             "sort": {"method": "lastplayed", "order": "descending"}})
    series = {s["tvshowid"]: s for s in (_kodi("VideoLibrary.GetInProgressTVShows", {"properties": ["title", "uniqueid", "lastplayed", "genre"]}).get("tvshows") or [])}
    vus = set()
    for e in eps.get("episodes") or []:
        r = e.get("resume") or {}
        if e.get("playcount"):
            continue
        se = series.get(e.get("tvshowid")) or {}
        tmdb = int((se.get("uniqueid") or {}).get("tmdb") or 0)
        if enf and (not pour_enfants(se.get("genre")) or exclu("tv", tmdb, e.get("showtitle")) or not ok_enfants("tv", tmdb, e.get("showtitle"))):   # registre-20261219
            continue
        if not r.get("total") or e.get("tvshowid") in vus:
            continue
        vus.add(e.get("tvshowid"))
        items.append({"type": "tv", "tmdb": tmdb, "titre": _titre_fr("tv", tmdb, e.get("showtitle")), "pct": int(100 * r["position"] / r["total"]),
                      "sous": "S%d · É%d · reste %s" % (e["season"], e["episode"], duree_txt(r["total"] - r["position"])),   # audits-20261227 (constat 16)
                      "quand": e.get("lastplayed") or "", "poster": _poster_tmdb("tv", tmdb)})
    # séries commencées sans épisode entamé : prochain épisode non vu (6 séries au plus, triées par dernière lecture)
    for sid, se in sorted(series.items(), key=lambda kv: kv[1].get("lastplayed") or "", reverse=True)[:6]:
        if sid in vus:
            continue
        tmdb = int((se.get("uniqueid") or {}).get("tmdb") or 0)
        if enf and (not pour_enfants(se.get("genre")) or exclu("tv", tmdb, se.get("title")) or not ok_enfants("tv", tmdb, se.get("title"))):   # registre-20261219
            continue
        tous = _kodi("VideoLibrary.GetEpisodes", {"tvshowid": sid, "properties": ["season", "episode", "playcount"]}).get("episodes") or []
        tous = sorted((e for e in tous if e.get("season")), key=lambda e: (e["season"], e["episode"]))      # saison 0 (bonus) ignorée
        dernier = max((i for i, e in enumerate(tous) if e.get("playcount")), default=-1)
        n = [e for e in tous[dernier + 1:] if not e.get("playcount")][:1]
        if not n:
            continue
        items.append({"type": "tv", "tmdb": tmdb, "titre": _titre_fr("tv", tmdb, se.get("title")), "pct": 0,
                      "sous": "Prochain : S%d · É%d" % (n[0]["season"], n[0]["episode"]), "quand": se.get("lastplayed") or "", "poster": _poster_tmdb("tv", tmdb)})
    items.sort(key=lambda x: x["quand"], reverse=True)
    return {"items": items[:16], "kodi": True}


def duree_txt(sec):
    m = int(sec // 60)
    return "%d min" % max(m, 1) if m < 60 else "%d h %02d" % (m // 60, m % 60)


# ---------------------------------------------------------------- « Ma liste » (à voir plus tard, sans rien télécharger)
# data/ma-liste.json : {"parent": [{"type", "tmdb", "ajoute"}], "enfants": [...]} ; + favoris TMDb Helper de Kodi (lecture seule, profil Parent).
MA_LISTE = os.path.join(os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db")), "ma-liste.json")
_ML_VERROU = threading.Lock()


def _dp(p):
    """pwa-suite-20261224 : profil de DONNÉES (titulaire, second adulte…) pour le filtre p (« parent » / « enfants ») ; voir foyer.py."""
    f = sys.modules.get("foyer")
    return f.donnees(p) if f else p


def liste_lire():
    try:
        with open(MA_LISTE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def dans_liste(profil, genre, tmdb):
    try:
        return any(x.get("type") == genre and int(x.get("tmdb") or 0) == int(tmdb) for x in liste_lire().get(_dp(profil)) or [])
    except (TypeError, ValueError):
        return False


def liste_modifier(profil, genre, tmdb, ajouter_):
    with _ML_VERROU:
        d = liste_lire()
        cle = _dp(profil)      # pwa-suite-20261224 : liste du profil de données
        l = [x for x in d.get(cle) or [] if not (x.get("type") == genre and int(x.get("tmdb") or 0) == tmdb)]
        if ajouter_:
            l.insert(0, {"type": genre, "tmdb": tmdb, "ajoute": int(time.time())})
        d[cle] = l[:300]
        tmp = MA_LISTE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, MA_LISTE)
    for k in [k for k in list(_MEMO) if k.startswith(("ma-liste:", "calendrier:"))]:   # pwa-suite-20261224 : toutes les variantes par profil
        _MEMO.pop(k, None)      # sorties-20261219 : Ma liste apparaît dans le calendrier


def ma_liste(profil):
    return memo("ma-liste:" + profil, 30, lambda: _ma_liste(profil))


def _ma_liste(profil):
    dispo = CTX["dispo"]
    entrees = [(x["type"], int(x["tmdb"]), "web", x.get("ajoute") or 0) for x in liste_lire().get(_dp(profil)) or [] if x.get("type") in ("movie", "tv")]
    if _dp(profil) == "parent":      # favoris Kodi : la box n'a qu'un profil, ils restent à Parent
        g = sys.modules.get("gouts")
        try:
            fav = memo("favoris-kodi", 300, g.favoris) if g and hasattr(g, "favoris") else []
        except Exception:
            fav = []
        deja = {(a, b) for a, b, _, _ in entrees}
        entrees += [(a, int(b), "tv-kodi", 0) for a, b, _ in fav if (a, int(b)) not in deja]
    sortie = []
    for genre, tmdb, src, quand in entrees[:120]:
        try:
            dispo.meta(genre, tmdb)            # fiche TMDb via Ombi (cache 30 j) : titre, affiche, genres
        except Exception:
            pass
        try:
            loc = dispo.local(genre, tmdb)
        except Exception:
            loc = None
        st = {"code": "bib" if loc["code"] == "bib" else "encours", "badge": "Dans ta médiathèque" if loc["code"] == "bib" else "Demandé"} if loc else None
        c = carte_meta(genre, tmdb, {"statut": st} if st else None, profil)
        if loc and loc.get("sous") == "telechargement":
            c["badge"] = "%d %%" % int(loc.get("pct") or 0)
        c.update(source=src, ajoute=quand, dans_liste=src == "web")
        so = sys.modules.get("sorties")      # sorties-20261219 : « 4K vers 16 mars », option auto
        if so and not loc:
            try:
                b = (so.jalons(genre, tmdb, True, profil) or {}).get("bonne") or {}
                c["bonne_court"] = b.get("court") or ""
            except Exception:
                pass
            c["auto"] = src == "web" and so.est_auto(profil, genre, tmdb)
        sortie.append(c)
    return {"items": sortie, "maj": int(time.time())}


# ---------------------------------------------------------------- Ombi : marquer « Disponible » les demandes arrivées (B3-24)
def ombi_disponibles():
    """Ombi sans Plex/Emby/Jellyfin ne passe jamais ses demandes à « Disponible ». Film : Radarr a le fichier. Série : tous les épisodes
    diffusés sont présents ET la série n'a plus d'épisode à venir (sinon la demande reste « en cours », c'est juste). Lecture Radarr/Sonarr ;
    écriture Ombi seulement (POST /api/v1/Request/<movie|tv>/available) ; notification « Disponible » d'Ombi coupée (doublon de media-demandes)."""
    dispo, faits = CTX["dispo"], []
    films = {t.get("tmdbId"): t for t in dispo.titres_arr("movie")}
    for r in dispo.ombi("/api/v1/Request/movie") or []:
        if r.get("available") or r.get("denied") or not r.get("approved"):
            continue
        t = films.get(r.get("theMovieDbId"))
        if t and t.get("hasFile"):
            dispo.ombi("/api/v1/Request/movie/available", {"id": r["id"]})
            faits.append(r.get("title"))
    series = {t.get("tvdbId"): t for t in dispo.titres_arr("tv")}
    for r in dispo.ombi("/api/v1/Request/tv") or []:
        t = series.get(r.get("tvDbId"))
        st = (t or {}).get("statistics") or {}
        complet = t and st.get("episodeCount") and st.get("episodeFileCount", 0) >= st["episodeCount"] and not t.get("nextAiring") and t.get("status") == "ended"
        for c in r.get("childRequests") or []:
            if complet and c.get("approved") and not c.get("available") and not c.get("denied"):
                dispo.ombi("/api/v1/Request/tv/available", {"id": c["id"]})
                faits.append(r.get("title"))
    if faits:
        log("Ombi : marqué disponible : %s" % ", ".join(str(x) for x in faits))
    return faits


def fond_ombi():
    time.sleep(90)
    while True:
        try:
            ombi_disponibles()
        except Exception as e:
            log("Ombi disponibles : %s" % (e if isinstance(e, CTX["dispo"].Erreur) else type(e).__name__))
        time.sleep(1800)
