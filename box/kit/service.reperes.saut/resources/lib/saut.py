# -*- coding: utf-8 -*-
"""Logique de service.reperes.saut sans fenêtre (testable hors Kodi) : appels à media-demandes, choix du bouton, lancement de la suite.

Format de l'API : plan/portails-20261218/page_demandes.md § 13 (repères). Version 1.1.0 (uiux-20261219, lot reperes-boutons) :
- identifiant envoyé : chemin smb:// du fichier lu (la station ne connaît pas encore les ids Kodi : « kodi » vaut null dans ses réponses),
  sinon tvdb (ou tmdb) + saison + épisode de la série de la bibliothèque, sinon tmdb du film ;
- délais courts (2 s repères, 3 s suite et actions) ; station injoignable = aucune requête pendant 5 min, une seule ligne
  d'information au journal, jamais d'erreur ni d'exception qui remonte ;
- cache des repères par saison (6 h) rempli par /api/reperes/saison et par la suite (repères de l'épisode suivant) ;
- profil Kodi « Enfants » : /api/suite avec profil=enfants, jamais de suggestions, /api/telecharger avec profil=enfants.
1.1.1 (corrections après relecture) :
- repli d'identifiant : si la station répond « trouve: false » pour le chemin (clé USB, chemin local, smb inconnu), UNE requête de plus
  avec tvdb (ou tmdb) + saison + épisode, ou le tmdb du film ; l'identifiant qui marche est gardé pour la suite et le signalement ;
- valeur inattendue de l'API (texte à la place d'un objet, liste à la place d'un dict…) : ignorée, comptée (anomalies()), jamais d'exception ;
- adresse et jeton : réglages du service, sinon « Mes demandes » du profil courant, sinon LECTURE SEULE du settings.xml de
  « Mes demandes » du profil home (le profil Enfants n'en a pas). Ce fichier n'est jamais écrit ; le jeton n'est jamais journalisé.
1.1.2 (finition) : _f() refuse inf et nan (repère ignoré) ; saison ou épisode de /api/suite qui n'est pas un nombre : ignoré
  (libellé sans « S00E00 »), un nombre écrit en chiffres (« 2 ») est accepté."""
import json
import math
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

try:
    import xbmc
    import xbmcaddon
except ImportError:                      # banc de test sans faux modules
    xbmc = xbmcaddon = None
try:
    import xbmcvfs
except ImportError:
    xbmcvfs = None

DELAI_REPERES = 2.0
DELAI_SUITE = 3.0
MUET_S = 300                 # station injoignable : plus aucune requête pendant 5 min
CACHE_SAISON_S = 6 * 3600
VIDE_FRAIS_S = 900           # « pas de repère » en cache : redemandé après 15 min (calcul des nouveaux toutes les 15 min)
FENETRE_AVANT, FENETRE_APRES = 2.0, 3.0     # bouton intro / récap proposé de debut - 2 s à fin - 3 s
FIN_AVANT = 1.0
PREPARER_SUITE_S = 45.0      # la suite est demandée 45 s avant le générique (ou à l'entrée dans le générique après un saut)
ALLDEBRID = "plugin://plugin.video.stream.alldebrid/?"
_L = threading.Lock()
_ETAT = {"muet_jusqua": 0.0, "anomalies": 0, "origine_dite": ""}
TYPES = ("recap", "intro", "generique_fin")
CFG_HOME = "special://masterprofile/profiles/home/addon_data/plugin.video.mes.demandes/settings.xml"
CFG_HOME_S = 300             # settings.xml du profil home relu au plus toutes les 5 min
_HOME = {"quand": -1e18, "val": {}}
_SAISONS = {}                # (clé, id série, saison) -> {"quand": t, "complet": bool, "par_smb": {smb: reperes}, "par_ep": {ep: reperes}}


def log(m, niveau=None):
    if xbmc is not None:
        xbmc.log("[service.reperes.saut] %s" % m, xbmc.LOGINFO if niveau is None else niveau)


def _debug(m):
    if xbmc is not None:
        log(m, xbmc.LOGDEBUG)


def anomalie():
    """Une valeur inattendue de la station a été ignorée (compteur lu par le service : une ligne au journal par lecture, au plus)."""
    with _L:
        _ETAT["anomalies"] += 1


def anomalies():
    return _ETAT["anomalies"]


def _d(v):
    """dict attendu : None -> {} ; autre type -> {} et anomalie."""
    if isinstance(v, dict):
        return v
    if v is not None:
        anomalie()
    return {}


def _l(v):
    if isinstance(v, list):
        return v
    if v is not None:
        anomalie()
    return []


def _ent(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _txt(v):
    return v if isinstance(v, str) else ""


def _num(v):
    """Entier positif ou nul (int, ou texte en chiffres) ; autre valeur -> None (anomalie si elle n'est pas absente)."""
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip())
    if _ent(v) is not None and v >= 0:
        return v
    if v is not None:
        anomalie()
    return None


def _reglage(addon_id, cle):
    try:
        return (xbmcaddon.Addon(addon_id).getSetting(cle) or "").strip()
    except Exception:
        return ""


def _lire_home():
    """Adresse et jeton de « Mes demandes » du profil home : LECTURE SEULE du fichier (jamais écrit), relu au plus toutes les 5 min."""
    now = time.time()
    with _L:
        if now - _HOME["quand"] < CFG_HOME_S:
            return _HOME["val"]
    val = {}
    try:
        chemin = xbmcvfs.translatePath(CFG_HOME) if xbmcvfs is not None else ""
        if chemin and os.path.isfile(chemin):
            with open(chemin, "rb") as f:
                racine = ET.fromstring(f.read())
            for x in racine.iter("setting"):
                k = x.get("id")
                if k in ("service_url", "service_token"):
                    v = x.get("value") if x.get("value") is not None else x.text      # format 1 (value=) ou 2 (texte)
                    val[k] = (v or "").strip()
    except Exception as e:
        _debug("réglages du profil home illisibles : %s" % type(e).__name__)
        val = {}
    with _L:
        _HOME.update(quand=now, val=val)
    return val


def config():
    """-> (adresse, jeton) : réglages du service, sinon « Mes demandes » du profil courant, sinon celles du profil home (lecture seule).
    Le jeton n'est jamais journalisé ; seule l'origine l'est, une fois."""
    for origine, lire in (("service", lambda k: _reglage("service.reperes.saut", k)),
                          ("profil courant", lambda k: _reglage("plugin.video.mes.demandes", k)),
                          ("profil home", lambda k: (_lire_home().get(k) or "").strip())):
        base, jeton = lire("service_url"), lire("service_token")
        if base and jeton:
            if _ETAT["origine_dite"] != origine:
                _ETAT["origine_dite"] = origine
                if origine != "profil courant":
                    log("adresse de la station : réglages %s" % ("du service" if origine == "service" else "de « Mes demandes » du profil home (lecture seule)"))
            return base, jeton
    return "", ""


def profil_enfants():
    nom = (xbmc.getInfoLabel("System.ProfileName") or "").strip().lower()
    return "enfant" in nom or "kids" in nom


def station_muette():
    return time.time() < _ETAT["muet_jusqua"]


def appeler(methode, chemin, corps=None, delai=DELAI_REPERES):
    """-> dict (réponse JSON, y compris le corps JSON d'une erreur HTTP), {} si rien d'exploitable. Jamais d'exception."""
    if station_muette():
        return {}
    try:
        base, jeton = config()
        base = base.rstrip("/")
    except Exception:
        return {}
    if not base or not jeton:
        return {}
    req = urllib.request.Request(base + chemin, method=methode, data=None if corps is None else json.dumps(corps).encode("utf-8"))
    req.add_header("Authorization", "Bearer " + jeton)
    if corps is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=delai) as r:
            d = json.loads(r.read().decode("utf-8", "replace") or "{}")
            return d if isinstance(d, dict) else {}
    except urllib.error.HTTPError as e:              # 400/401/404/421 : la station répond, elle n'est pas rendue muette
        _debug("HTTP %s sur %s" % (e.code, chemin.split("?")[0]))
        try:
            d = json.loads(e.read().decode("utf-8", "replace") or "{}")
            return dict(d, _http=e.code) if isinstance(d, dict) else {}
        except Exception:
            return {}
    except (urllib.error.URLError, OSError, ValueError) as e:
        with _L:
            deja = station_muette()
            _ETAT["muet_jusqua"] = time.time() + MUET_S
        if not deja:
            log("station injoignable (%s) : pas de bouton pendant %d min" % (type(e).__name__, MUET_S // 60))
        return {}
    except Exception as e:                           # filet : rien ne doit remonter dans le fil de suivi
        _debug("appel %s : %r" % (chemin.split("?")[0], e))
        return {}


# ---------------------------------------------------------------- identifiants
def identifiants(item, fichier):
    """item : Player.GetItem (+ « serie_uid » : uniqueid de la série) ; fichier : getPlayingFile(). -> dict de paramètres ou None."""
    if fichier.startswith(("smb://", "nfs://", "/")):
        return {"chemin": fichier}
    return ident_bibliotheque(item)


def ident_bibliotheque(item):
    """tvdb (ou tmdb) + saison + épisode de la série, ou tmdb du film, d'après la bibliothèque Kodi. -> dict ou None.
    Sert de repli quand la station ne connaît pas le chemin lu (clé USB, chemin local, smb inconnu)."""
    item = item or {}
    typ, uid = item.get("type"), item.get("uniqueid") or {}
    s, e = item.get("season"), item.get("episode")
    if typ == "episode" and isinstance(s, int) and isinstance(e, int) and s >= 0 and e > 0:
        su = item.get("serie_uid") or {}
        for k in ("tvdb", "tmdb"):
            if str(su.get(k) or "").isdigit():
                return {k: su[k], "saison": s, "episode": e}
    if typ == "movie" and str(uid.get("tmdb") or "").isdigit():
        return {"tmdb": uid["tmdb"]}
    return None


def cle_saison(item):
    su = (item or {}).get("serie_uid") or {}
    s = (item or {}).get("season")
    for k in ("tvdb", "tmdb"):
        if str(su.get(k) or "").isdigit() and isinstance(s, int):
            return (k, str(su[k]), s)
    return None


# ---------------------------------------------------------------- cache par saison
def propres(reps):
    """Repères utilisables seulement : {type: {debut, fin, …}} avec debut et fin numériques. Le reste est ignoré (anomalie)."""
    r = {}
    for k, v in _d(reps).items():
        if k not in TYPES:
            continue
        if isinstance(v, dict) and _f(v, "debut") is not None and _f(v, "fin") is not None:
            r[k] = v
        else:
            anomalie()
    return r


def ranger(cle, ep, smb, reps, quand=None):
    if not cle:
        return
    reps = propres(reps)
    with _L:
        c = _SAISONS.setdefault(cle, {"quand": quand or time.time(), "complet": False, "par_smb": {}, "par_ep": {}})
        if isinstance(smb, str) and smb:
            c["par_smb"][smb] = reps
        for n in ep if isinstance(ep, list) else [ep]:
            if _ent(n) is not None:
                c["par_ep"][n] = reps


def depuis_cache(cle, item, fichier):
    """-> repères (dict, éventuellement vide) si le cache de la saison les connaît encore, sinon None."""
    if not cle:
        return None
    with _L:
        c = _SAISONS.get(cle)
        if not c or time.time() - c["quand"] > CACHE_SAISON_S:
            return None
        r = c["par_smb"].get(fichier)
        if r is None:
            r = c["par_ep"].get((item or {}).get("episode"))
        quand = c["quand"]
    if r is None:
        return None
    if not r and time.time() - quand > VIDE_FRAIS_S:
        return None
    return r


def remplir_saison(cle):
    """Une requête /api/reperes/saison, au plus une fois toutes les 6 h par saison. -> True si le cache est complet."""
    if not cle:
        return False
    with _L:
        c = _SAISONS.get(cle)
        if c and c.get("complet") and time.time() - c["quand"] < CACHE_SAISON_S:
            return True
    k, v, s = cle
    d = appeler("GET", "/api/reperes/saison?" + urllib.parse.urlencode({k: v, "saison": s}), delai=DELAI_SUITE)
    eps = d.get("episodes")
    if not isinstance(eps, list):
        if eps is not None:
            anomalie()
        return False
    now = time.time()
    with _L:
        _SAISONS[cle] = {"quand": now, "complet": True, "par_smb": {}, "par_ep": {}}
    for x in eps:
        if isinstance(x, dict):
            ranger(cle, x.get("episodes") or x.get("episode"), x.get("smb"), x.get("reperes"), now)
        else:
            anomalie()
    return True


# ---------------------------------------------------------------- appels
def _qs(ident, **plus):
    return urllib.parse.urlencode(dict(ident, **{k: v for k, v in plus.items() if v}))


def reperes(ident):
    """-> {trouve, genre, reperes, …} ou {} (station muette, fichier inconnu)."""
    if not ident:
        return {}
    d = appeler("GET", "/api/reperes?" + _qs(ident), delai=DELAI_REPERES)
    return d if d.get("trouve") else {}


def suite(ident, enfants=False):
    if not ident:
        return {}
    d = appeler("GET", "/api/suite?" + _qs(ident, profil="enfants" if enfants else ""), delai=DELAI_SUITE)
    return d if d.get("trouve") else {}


def _avec_repli(route, ident, repli, plus, delai):
    """GET route avec ident ; si la station répond explicitement « trouve: false » (chemin inconnu), UNE requête de plus avec repli.
    -> (réponse si trouve, sinon {} ; identifiant à garder pour les appels suivants)."""
    if not ident and not repli:
        return {}, ident
    essais = [i for i in (ident, repli) if i]
    if len(essais) == 2 and essais[0] == essais[1]:
        essais = essais[:1]
    for n, i in enumerate(essais):
        d = appeler("GET", route + "?" + _qs(i, **plus), delai=delai)
        if d.get("trouve") is True:
            return d, i
        if not (d.get("trouve") is False and "_http" not in d):
            break                         # station muette, erreur, réponse illisible : pas de seconde requête
    return {}, ident


def chercher_reperes(ident, repli=None):
    return _avec_repli("/api/reperes", ident, repli, {}, DELAI_REPERES)


def chercher_suite(ident, repli=None, enfants=False):
    return _avec_repli("/api/suite", ident, repli, {"profil": "enfants" if enfants else ""}, DELAI_SUITE)


def signaler(ident, type_):
    if not ident:
        return False
    r = appeler("POST", "/api/reperes/signaler", dict(ident, type=type_, motif="signalé depuis la box (Ce repère est faux)", origine="box"),
                delai=DELAI_SUITE)
    return bool(r.get("ok"))


def demander(corps, enfants=False):
    c = dict(corps or {})
    if enfants:
        c["profil"] = "enfants"
    r = appeler("POST", "/api/telecharger", c, delai=DELAI_SUITE)
    if not r:
        return False, "Station injoignable"
    return bool(r.get("ok")), str(r.get("message") or ("Demande envoyée" if r.get("ok") else "Demande refusée"))


def repli_s():
    try:
        return int(xbmcaddon.Addon("service.reperes.saut").getSetting("repli_s") or 85)
    except Exception:
        return 85


# ---------------------------------------------------------------- fenêtres de temps
def _f(r, k):
    """Nombre FINI ou None (inf, nan, texte, booléen : None)."""
    try:
        v = r.get(k)
        if isinstance(v, bool):
            return None
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError, AttributeError, OverflowError):
        return None


def bornes(rep, type_, duree):
    """-> (début, fin) de la fenêtre d'affichage du bouton pour ce repère, ou None."""
    r = (rep or {}).get(type_)
    if not isinstance(r, dict):
        return None
    d, f = _f(r, "debut"), _f(r, "fin")
    if d is None or f is None:
        return None
    if type_ in ("intro", "recap"):
        a, b = d - FENETRE_AVANT, f - FENETRE_APRES
    else:
        a, b = d - FIN_AVANT, (duree - 2 if duree and duree > d else 1e9)
    return (a, b) if b > a else None


def repere_actif(rep, t, duree):
    """Type de repère dont la fenêtre contient t (secondes), ou None. Le récap passe avant l'intro."""
    for k in ("recap", "intro", "generique_fin"):
        b = bornes(rep, k, duree)
        if b and b[0] <= t < b[1]:
            return k
    return None


def attente(rep, t, duree, vitesse=1.0):
    """Secondes à dormir avant la prochaine limite de fenêtre (entrée ou sortie) ou la préparation de la suite ; entre 0,5 et 30 s
    (un saut, une pause, une reprise ou un changement de vitesse réveillent le fil plus tôt)."""
    cibles = []
    for k in ("recap", "intro", "generique_fin"):
        b = bornes(rep, k, duree)
        if b:
            cibles += [b[0], b[1]]
            if k == "generique_fin":
                cibles.append(b[0] + FIN_AVANT - PREPARER_SUITE_S)
    futur = [c - t for c in cibles if c - t > 0.05]
    w = min(futur) if futur else 30.0
    if vitesse and abs(vitesse) > 1:
        w = w / abs(vitesse)
    return max(0.5, min(30.0, w))


def faut_preparer_suite(rep, t, duree):
    b = bornes(rep, "generique_fin", duree)
    return bool(b) and t >= b[0] + FIN_AVANT - PREPARER_SUITE_S


# ---------------------------------------------------------------- ce que propose le générique de fin
def _titre_film(x):
    a = x.get("annee")
    return "%s%s" % (_txt(x.get("titre")), " (%s)" % a if isinstance(a, (int, str)) and a else "")


def _date_fr(iso):
    try:
        a, m, j = iso[:10].split("-")
        return "%s/%s/%s" % (j, m, a) if a.isdigit() and m.isdigit() and j.isdigit() else ""
    except Exception:
        return ""


def offre_fin(genre, s, enfants, post_generique=False):
    """-> {libelle, detail, action, …} pour le générique de fin, ou None (aucun bouton).
    action : ouvrir (item), demander (corps), choisir (films), note (texte en notification, pas de bouton)."""
    s = _d(s)
    scene = " · scène après le générique possible" if post_generique else ""
    if genre == "ep":
        x = _d(s.get("suite"))
        et = x.get("etat")
        sa, ne = _num(x.get("saison")), _num(x.get("episode"))
        num = "S%02dE%02d" % (sa, ne) if sa is not None and ne is not None else ""      # saison ou épisode illisible : pas de « S00E00 »
        kodi, smb, titre = _ent(x.get("kodi")), _txt(x.get("smb")), _txt(x.get("titre"))
        if et == "disponible" and (kodi or smb):
            item = {"episodeid": kodi} if kodi else {"smb": smb}
            detail = " · ".join(p for p in (num, titre) if p) + scene
            return {"libelle": "Épisode suivant ▶", "detail": detail[3:] if detail.startswith(" · ") else detail,
                    "action": "ouvrir", "item": item, "genre": "ep"}
        if et == "pas_encore_diffuse":
            d = _date_fr(_txt(x.get("date")))
            return {"action": "note", "texte": ("Prochain épisode le %s" % d) if d else (_txt(x.get("message")) or "Prochain épisode pas encore diffusé")}
        if et == "pas_telecharge" and isinstance(_d(x.get("demander")).get("corps"), dict):
            return {"libelle": "Demander l'épisode ▶", "detail": (num + " · " if num else "") + "pas encore dans la médiathèque",
                    "action": "demander", "corps": x["demander"]["corps"]}
        return None
    if genre != "film":
        return None
    x = _d(s.get("saga"))
    et = x.get("etat")
    kodi, smb = _ent(x.get("kodi")), _txt(x.get("smb"))
    if et == "dans_mediatheque" and (kodi or smb):
        item = {"movieid": kodi} if kodi else {"smb": smb}
        return {"libelle": "Film suivant ▶", "detail": _titre_film(x) + scene, "action": "ouvrir", "item": item, "genre": "film"}
    if et == "streaming" and str(x.get("tmdb") or "").isdigit():
        url = ALLDEBRID + urllib.parse.urlencode({"action": "play", "type": "movie", "tmdb": x["tmdb"], "title": _txt(x.get("titre")),
                                                  "year": x.get("annee") if isinstance(x.get("annee"), (int, str)) else ""})
        return {"libelle": "Film suivant ▶", "detail": _titre_film(x) + " · en streaming" + scene, "action": "ouvrir",
                "item": {"file": url}, "genre": "film"}
    if et == "a_demander" and isinstance(_d(x.get("demander")).get("corps"), dict):
        return {"libelle": "Demander la suite ▶", "detail": _titre_film(x), "action": "demander", "corps": x["demander"]["corps"]}
    if et == "bientot":
        m = _txt(x.get("message"))
        return {"action": "note", "texte": "Suite : %s%s" % (_titre_film(x), (" · " + m) if m else ", bientôt")}
    if enfants:                       # règle du registre (Repères 5) : jamais de suggestions en profil Enfants
        return None
    films = [f for f in _l(s.get("suggestions")) if isinstance(f, dict) and (_ent(f.get("kodi")) or _txt(f.get("smb")))][:3]
    if films:
        return {"libelle": "Suggestions ▶", "detail": " · ".join(_txt(f.get("titre")) for f in films)[:90], "action": "choisir",
                "films": films}
    return None


# ---------------------------------------------------------------- Kodi (JSON-RPC local)
def _rpc(m, p):
    try:
        return json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": m, "params": p}))).get("result", {}) or {}
    except Exception:
        return {}


def item_kodi(item, genre):
    """{"smb": …} -> {"episodeid"|"movieid": …} d'après le nom du fichier dans la bibliothèque, sinon {"file": smb}."""
    if "smb" not in item:
        return item
    chemin = item["smb"]
    nom = os.path.basename(chemin)
    if genre == "ep":
        e = _rpc("VideoLibrary.GetEpisodes", {"filter": {"field": "filename", "operator": "is", "value": nom}, "limits": {"end": 1}}).get("episodes") or []
        return {"episodeid": e[0]["episodeid"]} if e else {"file": chemin}
    f = _rpc("VideoLibrary.GetMovies", {"filter": {"field": "filename", "operator": "is", "value": nom}, "limits": {"end": 1}}).get("movies") or []
    return {"movieid": f[0]["movieid"]} if f else {"file": chemin}


def ouvrir(item, genre):
    it = item_kodi(item, genre)
    log("suite : %s" % (list(it)[0],))
    _rpc("Player.Open", {"item": it, "options": {"resume": False}})
    return True


def lire_item():
    """Player.GetItem du lecteur vidéo + uniqueid de la série (JSON-RPC local, sans réseau). {} si rien."""
    act = _rpc("Player.GetActivePlayers", {})
    pid = next((p.get("playerid") for p in act if isinstance(p, dict) and p.get("type") == "video"), None) if isinstance(act, list) else None
    if pid is None:
        return {}
    it = _rpc("Player.GetItem", {"playerid": pid, "properties": ["season", "episode", "tvshowid", "uniqueid", "file"]}).get("item") or {}
    if it.get("type") == "episode" and isinstance(it.get("tvshowid"), int) and it["tvshowid"] > 0:
        it["serie_uid"] = (_rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": it["tvshowid"], "properties": ["uniqueid"]}).get("tvshowdetails") or {}).get("uniqueid") or {}
    return it
