# -*- coding: utf-8 -*-
"""script.demande.media 1.3.1 : demande un film (Radarr) ou une série (Sonarr) depuis un identifiant TMDb, avec boîte ADAPTÉE à la disponibilité
(service media-demandes /api/dispo : Regarder maintenant + Ajouter / Me prévenir et télécharger à la sortie).

Appel : RunScript(script.demande.media,type=movie,tmdb_id=603[,confirm=false][,title=...][,year=...])
        RunScript(script.demande.media,type=tv,tmdb_id=1396[,tvdb_id=81189][,season=1,episode=1,title=...,year=...])
1.1.1 (18/12) : attente annulable (Retour), recherche approfondie seulement sur demande, « déjà dans la médiathèque » propose la lecture
(film ou ÉPISODE demandé) ou, si l'épisode manque encore, le streaming / le téléchargement de l'épisode.
1.2.0 (18/12, V1-05) : demandes idempotentes : un titre déjà connu de Radarr/Sonarr affiche son état (« Arrive · 45 % »,
« Pas encore sorti (le …) ») et propose Mes demandes, sans seconde demande.
1.3.0 (19/12) : choix des saisons dans la boîte de repli ; « Télécharger cet épisode » de la boîte « bib » par POST /api/telecharger.
1.3.1 (19/12, uiux-20261219 lot demande-media) :
  - I-9 : un épisode d'une série DÉJÀ dans Sonarr (le cas courant) n'affiche plus « déjà demandé » s'il n'est pas surveillé : une seule
    boîte (Regarder maintenant / Télécharger cet épisode / Mes demandes) ; l'épisode passe par POST /api/telecharger (profil Kodi transmis,
    message de la station affiché) ; station muette = message clair, jamais de « déjà demandé » trompeur ;
  - n° 13 / P10 b : choix des saisons (toute la série, saison 1, dernière saison) DANS la boîte de disponibilité (une seule boîte),
    « Télécharger seulement SxxEyy » quand on vient d'un épisode ; choix par défaut : toute la série jusqu'à 3 saisons, saison 1 au-delà ;
  - une seule notification par demande (« Demande envoyée » n'est plus doublée par « Surveillé »).
Aucune dépendance externe (urllib). Les clés API viennent des réglages de l'add-on (addon_data, jamais du code).
"""
import json
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import xbmc
import xbmcaddon
import xbmcgui

ADDON = xbmcaddon.Addon()
NOM = "Demande média"
ICONE = ADDON.getAddonInfo("icon")


def log(msg, niveau=xbmc.LOGINFO):
    xbmc.log("[script.demande.media] %s" % msg, niveau)


def notifier(msg, duree=5000, erreur=False):
    xbmcgui.Dialog().notification(NOM, msg, xbmcgui.NOTIFICATION_ERROR if erreur else ICONE, duree)


def arguments():
    args = {}
    for a in sys.argv[1:]:
        if "=" in a:
            k, v = a.split("=", 1)
            args[k.strip().lower()] = v.strip()
    return args


class Erreur(Exception):
    pass


def api(base, cle, methode, chemin, corps=None):
    url = base.rstrip("/") + chemin
    donnees = None if corps is None else json.dumps(corps).encode("utf-8")
    req = urllib.request.Request(url, data=donnees, method=methode)
    req.add_header("X-Api-Key", cle)
    req.add_header("Accept", "application/json")
    if donnees is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            texte = r.read().decode("utf-8", "replace")
            return json.loads(texte) if texte else None
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        if e.code in (401, 403):
            raise Erreur("clé API refusée (%s)" % e.code)
        raise Erreur("erreur HTTP %s %s" % (e.code, detail))
    except urllib.error.URLError as e:
        raise Erreur("service injoignable (%s)" % e.reason)


def reglage(cle):
    return (ADDON.getSetting(cle) or "").strip()


def profil_id(base, cle, nom):
    profils = api(base, cle, "GET", "/api/v3/qualityprofile") or []
    for p in profils:
        if p.get("name", "").strip().lower() == nom.lower():
            return p["id"]
    raise Erreur("profil de qualité introuvable : %s" % nom)


def libelle(item):
    titre = item.get("title") or "?"
    annee = item.get("year")
    return "%s (%s)" % (titre, annee) if annee else titre


def demander_film(tmdb_id, confirmer, notif=True):
    base, cle = reglage("radarr_url"), reglage("radarr_key")
    if not base or not cle:
        raise Erreur("clé API Radarr non renseignée dans les réglages de l'add-on")
    trouve = api(base, cle, "GET", "/api/v3/movie/lookup/tmdb?tmdbId=%s" % urllib.parse.quote(tmdb_id))
    if isinstance(trouve, list):
        trouve = trouve[0] if trouve else None
    if not trouve:
        raise Erreur("film introuvable (TMDb %s)" % tmdb_id)
    nom = libelle(trouve)
    if trouve.get("id"):                     # V1-05 : déjà dans Radarr -> état, jamais de seconde demande
        afficher_etat("movie", tmdb_id, nom)
        return False
    profil = reglage("movie_profile") or "2160p Remux VO"
    if confirmer and not xbmcgui.Dialog().yesno(NOM, "Ce film n'est pas dans votre bibliothèque.[CR][CR]Demander « %s » ?[CR]Qualité : %s" % (nom, profil), nolabel="Non", yeslabel="Oui, demander"):
        return
    trouve.update({
        "qualityProfileId": profil_id(base, cle, profil),
        "rootFolderPath": reglage("movie_root") or "/data/library/movies",
        "monitored": True,
        "minimumAvailability": "released",
        "addOptions": {"searchForMovie": True, "monitor": "movieOnly"},
    })
    api(base, cle, "POST", "/api/v3/movie", trouve)
    log("film demandé : tmdb=%s %s" % (tmdb_id, nom))
    if notif:
        notifier("Demande envoyée : %s" % nom)
    return True


# n° 13 / P10 b : suivi Sonarr à l'ajout (addOptions.monitor). Libellés courts : la même liste sert à la boîte de repli et aux boîtes de dispo.
SAISONS = [("all", "toute la série"), ("firstSeason", "saison 1 seulement"), ("latestSeason", "dernière saison seulement")]
SEUIL_SAISON_1 = 4          # à partir de 4 saisons, « Saison 1 » est présélectionnée (une série longue en 2160p = des centaines de Go)


def monitor_defaut(nb):
    """Choix présélectionné : toute la série jusqu'à 3 saisons (ou nombre inconnu), saison 1 au-delà."""
    return "firstSeason" if nb >= SEUIL_SAISON_1 else "all"


def choisir_saisons(nom, profil, nb, derniere=0):
    """Boîte unique de repli (service de disponibilité muet) : -> monitor Sonarr, ou None (Retour / Annuler)."""
    if nb == 1:
        choix = [("all", "Demander la série (1 saison)")]
    else:
        choix = [("all", "Toute la série" + (" (%d saisons)" % nb if nb else "")), ("firstSeason", "Saison 1 seulement"),
                 ("latestSeason", "Dernière saison seulement" + (" (saison %d)" % derniere if derniere else ""))]
    choix.append(("future", "Seulement les prochains épisodes"))
    pre = next((k for k, c in enumerate(choix) if c[0] == monitor_defaut(nb)), 0)
    i = xbmcgui.Dialog().select("Demander « %s » (qualité : %s)" % (nom, profil), [c[1] for c in choix] + ["Annuler"], preselect=pre)
    return choix[i][0] if 0 <= i < len(choix) else None


def demander_serie(tmdb_id, tvdb_id, confirmer, monitor=None, notif=True):
    """monitor : choix déjà fait dans une boîte de disponibilité (all, firstSeason, latestSeason) ; None = boîte de repli si confirmer,
    sinon toute la série (comportement des appels confirm=false, inchangé)."""
    base, cle = reglage("sonarr_url"), reglage("sonarr_key")
    if not base or not cle:
        raise Erreur("clé API Sonarr non renseignée dans les réglages de l'add-on")
    termes = ["tmdb:%s" % tmdb_id]
    if tvdb_id:
        termes.append("tvdb:%s" % tvdb_id)
    trouve = None
    for terme in termes:
        try:
            res = api(base, cle, "GET", "/api/v3/series/lookup?term=%s" % urllib.parse.quote(terme))
        except Erreur:
            res = None
        if res:
            trouve = res[0]
            break
    if not trouve:
        raise Erreur("série introuvable (TMDb %s)" % tmdb_id)
    nom = libelle(trouve)
    if trouve.get("id"):                     # V1-05 : déjà dans Sonarr -> état, jamais de seconde demande
        afficher_etat("tv", tmdb_id, nom)
        return False
    profil = reglage("tv_profile") or "WEB-DL 2160p VO"
    # analyse UI/UX n° 13 (P10 b, 19/12) : choix des saisons à la demande (Sonarr addOptions.monitor)
    numeros = [int(x.get("seasonNumber") or 0) for x in trouve.get("seasons") or [] if x.get("seasonNumber")]
    nb = len(numeros)
    if monitor not in ("all", "firstSeason", "latestSeason", "future"):
        if confirmer:
            monitor = choisir_saisons(nom, profil, nb, max(numeros) if numeros else 0)
            if monitor is None:
                log("demande annulée : tmdb=%s %s" % (tmdb_id, nom))
                return False
        else:
            monitor = "all"
    trouve.update({
        "qualityProfileId": profil_id(base, cle, profil),
        "rootFolderPath": reglage("tv_root") or "/data/library/tv",
        "monitored": True,
        "seasonFolder": True,
        "addOptions": {"monitor": monitor, "searchForMissingEpisodes": monitor != "future", "searchForCutoffUnmetEpisodes": False},
    })
    api(base, cle, "POST", "/api/v3/series", trouve)
    log("série demandée : tmdb=%s %s (monitor=%s)" % (tmdb_id, nom, monitor))
    if notif:
        quoi = {"firstSeason": " (saison 1)", "latestSeason": " (dernière saison)", "future": " (prochains épisodes)"}.get(monitor, "")
        notifier("Demande envoyée : %s%s" % (nom, quoi))
    return True


# ---------------------------------------------------------------- V1-05 (18/12/2026) : demandes idempotentes, état au lieu d'une seconde demande
def appel_demandes(chemin, delai=6):
    """GET court au service media-demandes (adresse et jeton des réglages de plugin.video.mes.demandes) -> dict ou None."""
    try:
        a = xbmcaddon.Addon("plugin.video.mes.demandes")
        base, jeton = (a.getSetting("service_url") or "").strip().rstrip("/"), (a.getSetting("service_token") or "").strip()
        if not base or not jeton:
            return None
        req = urllib.request.Request(base + chemin)
        req.add_header("Authorization", "Bearer " + jeton)
        with urllib.request.urlopen(req, timeout=delai) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        log("media-demandes %s : %r" % (chemin.split("?")[0], e), xbmc.LOGWARNING)
        return None


def appel_demandes_post(chemin, corps, delai=10):
    """POST court au service media-demandes (mêmes réglages que appel_demandes) -> dict ou None (service muet)."""
    try:
        a = xbmcaddon.Addon("plugin.video.mes.demandes")
        base, jeton = (a.getSetting("service_url") or "").strip().rstrip("/"), (a.getSetting("service_token") or "").strip()
        if not base or not jeton:
            return None
        req = urllib.request.Request(base + chemin, data=json.dumps(corps).encode("utf-8"), method="POST")
        req.add_header("Authorization", "Bearer " + jeton)
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=delai) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            return json.loads(e.read().decode("utf-8", "replace") or "{}")
    except Exception as e:
        log("media-demandes %s : %r" % (chemin, e), xbmc.LOGWARNING)
        return None


def profil_kodi():
    """Profil Kodi actif -> « enfants » ou « parent » (même règle que mes.demandes et la séance : le nom contient « enfant » ou « kids »)."""
    n = (xbmc.getInfoLabel("System.ProfileName") or "").strip().lower()
    return "enfants" if "enfant" in n or "kids" in n else "parent"


def telecharger_station(tmdb_id, saison, episode=None):
    """I-9 : épisode (ou saison) demandé à la station (POST /api/telecharger : ajoute la série sans rien surveiller si besoin, surveille la
    cible, recherche ; garde-fous 1 / 15 min, profil Enfants, séries du Trident refusées). UNE notification : le message de la station."""
    corps = {"type": "tv", "tmdb": int(tmdb_id), "saison": int(saison), "profil": profil_kodi()}
    if episode not in (None, ""):
        corps["episode"] = int(episode)
    r = appel_demandes_post("/api/telecharger", corps)
    if r is None:
        log("télécharger : station injoignable (tmdb=%s S%s E%s)" % (tmdb_id, saison, episode), xbmc.LOGWARNING)
        notifier("Station injoignable : rien n'a été demandé. Réessaie dans un moment.", 7000, True)
        return False
    ok = bool(r.get("ok"))
    msg = r.get("message") or r.get("erreur") or ("Demande envoyée" if ok else "Refusé par la station")
    log("télécharger tmdb=%s S%s E%s -> ok=%s %s" % (tmdb_id, saison, episode, ok, msg))
    notifier(msg, 7000, not ok)
    return ok


def date_fr(iso):
    try:
        return time.strftime("%d/%m/%Y", time.strptime((iso or "")[:10], "%Y-%m-%d"))
    except ValueError:
        return ""


def texte_etat(genre, tmdb_id, saison="", episode=""):
    """« Arrive · 45 % · ~3 min », « Pas encore sorti (le …) », « Pas encore diffusé (le …) », ou l'état de Mes demandes."""
    q = "/api/chemin?type=%s&tmdb=%s" % (genre, tmdb_id) + ("&s=%s&e=%s" % (saison, episode) if genre == "tv" and saison.isdigit() and episode.isdigit() else "")
    c = appel_demandes(q) or {}
    if c.get("sorti") is False:
        d, ci = date_fr(c.get("date")), date_fr(c.get("cinema"))
        if genre == "movie" and c.get("cinema") and c["cinema"] <= time.strftime("%Y-%m-%d"):
            return "Au cinéma depuis le %s (sortie vidéo %s)" % (ci, "le " + d if d else ": date inconnue")
        if genre == "movie" and ci and not d:
            return "Pas encore sorti (au cinéma le %s)" % ci
        return ("Pas encore sorti" if genre == "movie" else "Pas encore diffusé") + (" (le %s)" % d if d else "")
    d = appel_demandes("/api/demandes") or {}
    x = next((x for x in d.get("demandes", []) if x.get("type") == genre and str(x.get("tmdb")) == str(tmdb_id)), None)
    if x:
        p = int(x.get("progres") or 0)
        if x.get("code") == "disponible" or p >= 100:
            return "Disponible dans ta médiathèque" if c.get("chemin") or genre == "tv" else x.get("etat") or "Disponible"
        if 0 < p < 100:
            r = x.get("reste_s")
            return "Arrive · %d %%%s" % (p, " · ~%d min" % max(1, int(r) // 60) if isinstance(r, (int, float)) and r > 0 else "")
        return x.get("etat") or "Demandé : recherche en cours"
    return "Déjà demandé : il arrivera automatiquement (notification à l'arrivée)"


def afficher_etat(genre, tmdb_id, nom, saison="", episode=""):
    """Titre déjà demandé : affiche son état, propose Mes demandes, ne redemande jamais."""
    etat = texte_etat(genre, tmdb_id, saison, episode)
    log("déjà demandé : %s %s -> %s" % (genre, tmdb_id, etat))
    if xbmcgui.Dialog().yesno(NOM, "« %s » : déjà demandé.[CR]%s" % (nom, etat), nolabel="OK", yeslabel="Mes demandes"):
        xbmc.executebuiltin("ActivateWindow(Videos,plugin://plugin.video.mes.demandes/,return)")


# ---------------------------------------------------------------- disponibilité (1.1.0)
STREAM = "plugin.video.stream.alldebrid"


def appel_dispo(genre, tmdb_id, appro=False, attendre=25):
    """-> dict de statut, ou None si le service est indisponible (on retombe alors sur l'ancien comportement)."""
    try:
        a = xbmcaddon.Addon("plugin.video.mes.demandes")
        base, jeton = (a.getSetting("service_url") or "").strip().rstrip("/"), (a.getSetting("service_token") or "").strip()
        if not base or not jeton:
            return None
        url = "%s/api/dispo?type=%s&tmdb=%s&attendre=%d%s" % (base, genre, tmdb_id, attendre, "&approfondi=1" if appro else "")
        req = urllib.request.Request(url)
        req.add_header("Authorization", "Bearer " + jeton)
        with urllib.request.urlopen(req, timeout=attendre + 5) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        log("disponibilité indisponible : %r" % (e,), xbmc.LOGWARNING)
        return None


ANNULE = "annule"


def _appel_annulable(dlg, genre, tmdb_id, appro, attendre, msg):
    """Appel dans un fil DÉMON (Kodi n'attend pas sa fin si on annule) ; boucle sur Retour toutes les 200 ms."""
    res = {}
    t = threading.Thread(target=lambda: res.__setitem__("s", appel_dispo(genre, tmdb_id, appro, attendre)), daemon=True)
    t.start()
    dlg.update(0, msg)
    debut, mon = time.time(), xbmc.Monitor()
    while t.is_alive():
        if dlg.iscanceled() or mon.abortRequested():
            return ANNULE
        dlg.update(min(99, int((time.time() - debut) * 100 / (attendre + 5))), msg)
        mon.waitForAbort(0.2)
    return res.get("s")


def statut_avec_attente(genre, tmdb_id, appro=False):
    """-> dict de statut, None (service indisponible) ou ANNULE (touche Retour)."""
    msg = "Recherche approfondie (≈1 min)…" if appro else "Vérification de la disponibilité…"
    dlg = xbmcgui.DialogProgress()
    dlg.create(NOM, msg)
    try:
        return _appel_annulable(dlg, genre, tmdb_id, appro, 50 if appro else 25, msg)
    finally:
        dlg.close()


def regarder(genre, tmdb_id, a, s):
    titre = urllib.parse.quote(urllib.parse.unquote(a.get("title") or "") or s.get("titre") or "")
    annee = a.get("year") or s.get("annee") or ""
    if genre == "movie":
        chemin = "plugin://%s/?action=play&type=movie&tmdb=%s&title=%s&year=%s" % (STREAM, tmdb_id, titre, annee)
    else:
        chemin = "plugin://%s/?action=play&type=episode&tmdb=%s&season=%s&episode=%s&title=%s" % (STREAM, tmdb_id, a.get("season") or "1", a.get("episode") or "1", titre)
    xbmc.executebuiltin("PlayMedia(%s)" % chemin)


def rpc(methode, params):
    r = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params})))
    if "error" in r:
        raise Erreur("JSON-RPC %s : %s" % (methode, r["error"].get("message", "?")))
    return r.get("result") or {}


def _meme_id(uid, cle, valeur):
    return bool(valeur) and str((uid or {}).get(cle, "")) == str(valeur)


def film_bibliotheque(tmdb_id, annee):
    """-> movieid Kodi du film (comparaison uniqueid.tmdb en Python : le JSON-RPC n'a pas de filtre uniqueid), ou None."""
    params = {"properties": ["uniqueid"]}
    if str(annee).isdigit():
        params["filter"] = {"field": "year", "operator": "is", "value": str(annee)}
    for m in rpc("VideoLibrary.GetMovies", params).get("movies", []):
        if _meme_id(m.get("uniqueid"), "tmdb", tmdb_id):
            return m["movieid"]
    return None


def episode_bibliotheque(tmdb_id, tvdb_id, saison, episode):
    """-> (tvshowid ou None, episodeid ou None)."""
    tvshowid = None
    for t in rpc("VideoLibrary.GetTVShows", {"properties": ["uniqueid"]}).get("tvshows", []):
        if _meme_id(t.get("uniqueid"), "tmdb", tmdb_id) or _meme_id(t.get("uniqueid"), "tvdb", tvdb_id):
            tvshowid = t["tvshowid"]
            break
    if tvshowid is None:
        return None, None
    for e in rpc("VideoLibrary.GetEpisodes", {"tvshowid": tvshowid, "season": int(saison), "properties": ["episode"]}).get("episodes", []):
        if e.get("episode") == int(episode):
            return tvshowid, e["episodeid"]
    return tvshowid, None


def attendre_fin_dummy():
    """TMDb Helper peut lire son dummy.mp4 (lecteur non résolvable) : attendre au plus 5 s qu'il s'arrête.
    -> False si une AUTRE lecture est en cours (on ne la coupe pas)."""
    p, mon = xbmc.Player(), xbmc.Monitor()
    fin = time.time() + 5
    while p.isPlaying() and time.time() < fin:
        try:
            en_cours = p.getPlayingFile()
        except RuntimeError:
            en_cours = ""
        if not en_cours.endswith("dummy.mp4"):
            break
        if mon.waitForAbort(0.25):
            return False
    if p.isPlaying():
        notifier("Une lecture est en cours : rien n'est lancé.")
        return False
    return True


def lire_bibliotheque(item):
    if attendre_fin_dummy():
        rpc("Player.Open", {"item": item})


def boite_bib(genre, tmdb_id, a, s, titre):
    """Statut « bib » (dans la médiathèque de la station) : proposer la lecture depuis Kodi, ou une issue si l'élément manque encore.
    -> True si traité ; toute erreur JSON-RPC retombe sur la simple notification (comportement 1.1.0)."""
    stream = xbmc.getCondVisibility("System.HasAddon(%s)" % STREAM)
    if genre == "movie":
        movieid = film_bibliotheque(tmdb_id, a.get("year") or s.get("annee") or "")
        if movieid is not None:
            if xbmcgui.Dialog().select("%s : dans ta médiathèque" % titre, ["▶ Lire depuis la médiathèque", "Annuler"]) == 0:
                lire_bibliotheque({"movieid": movieid})
            return True
        options = [("regarder", "▶ Regarder maintenant (streaming)")] if stream else []
        i = xbmcgui.Dialog().select("%s : dans ta médiathèque, pas encore indexé dans Kodi" % titre, [o[1] for o in options] + ["Annuler"])
        if 0 <= i < len(options):
            regarder(genre, tmdb_id, a, s)
        return True
    saison, episode = a.get("season", ""), a.get("episode", "")
    if not (saison.isdigit() and episode.isdigit()):
        notifier("Déjà dans ta médiathèque : %s" % titre)
        return True
    sxe = "S%02dE%02d" % (int(saison), int(episode))
    _, episodeid = episode_bibliotheque(tmdb_id, a.get("tvdb_id", ""), saison, episode)
    if episodeid is not None:
        if xbmcgui.Dialog().select("%s : %s dans ta médiathèque" % (titre, sxe), ["▶ Lire %s (médiathèque)" % sxe, "Annuler"]) == 0:
            lire_bibliotheque({"episodeid": episodeid})
        return True
    options = ([("regarder", "▶ Regarder maintenant (streaming AllDebrid)")] if stream else []) + [("telecharger", "Télécharger cet épisode")]
    i = xbmcgui.Dialog().select("%s : %s pas encore dans la médiathèque (série présente)" % (titre, sxe), [o[1] for o in options] + ["Annuler"])
    if 0 <= i < len(options):
        if options[i][0] == "regarder":
            regarder(genre, tmdb_id, a, s)
        else:
            # I-9 (revue 19/12) : série déjà dans Sonarr → demander_serie() ne faisait qu'afficher « déjà demandé ».
            # L'épisode est demandé à la station (POST /api/telecharger) ; station muette = message clair (1.3.1), plus de repli trompeur.
            telecharger_station(tmdb_id, saison, episode)
    return True


def boite_episode_connu(tmdb_id, a, c, nom):
    """I-9 (1.3.1) : série DÉJÀ dans Sonarr, épisode sans fichier (/api/chemin : connu, chemin vide).
    Épisode surveillé : état comme avant (V1-05, rien à redemander). Non surveillé (série en « dernière saison », épisode ancien…) :
    une seule boîte Regarder maintenant / Télécharger cet épisode / Mes demandes, au lieu d'un « déjà demandé » faux."""
    saison, episode = a.get("season", ""), a.get("episode", "")
    if c.get("surveille"):
        return afficher_etat("tv", tmdb_id, nom, saison, episode)
    sorti = c.get("sorti") is not False
    d = date_fr(c.get("date"))
    if sorti:
        etat = "Série suivie, mais cet épisode n'est pas demandé."
        libelle_tele = "Télécharger cet épisode"
    else:
        etat = "Pas encore diffusé%s ; cet épisode n'est pas surveillé." % (" (le %s)" % d if d else "")
        libelle_tele = "Me prévenir et télécharger à la diffusion"
    options = []
    if sorti and xbmc.getCondVisibility("System.HasAddon(%s)" % STREAM):
        options.append(("regarder", "▶ Regarder maintenant (streaming AllDebrid)"))
    options += [("telecharger", libelle_tele), ("demandes", "Mes demandes")]
    i = xbmcgui.Dialog().select("%s : %s" % (nom, etat), [o[1] for o in options] + ["Fermer"])
    if not 0 <= i < len(options):
        log("épisode : boîte fermée (tmdb=%s S%s E%s)" % (tmdb_id, saison, episode))
        return
    if options[i][0] == "regarder":
        regarder("tv", tmdb_id, a, {"titre": c.get("titre") or ""})
    elif options[i][0] == "telecharger":
        telecharger_station(tmdb_id, saison, episode)
    else:
        xbmc.executebuiltin("ActivateWindow(Videos,plugin://plugin.video.mes.demandes/,return)")


def boite_adaptee(genre, tmdb_id, a, s, deja_appro=False):
    """Affiche la boîte adaptée au statut. -> True si traité (rien d'autre à faire), False pour retomber sur l'ancien comportement."""
    code = s.get("code")
    titre = "%s%s" % (s.get("titre") or a.get("title") or "", " (%s)" % s["annee"] if s.get("annee") else "")
    entete = "%s : %s" % (titre, s.get("detail", ""))
    if code == "bib":
        try:
            return boite_bib(genre, tmdb_id, a, s, titre)
        except Exception as e:
            log("médiathèque Kodi illisible : %r" % (e,), xbmc.LOGWARNING)
            notifier("Déjà dans ta médiathèque : %s" % titre)
            return True
    if code == "encours":
        xbmcgui.Dialog().ok(NOM, "%s[CR][CR]Suivi : Accueil > « En cours de téléchargement », ou Mes demandes." % entete)
        return True
    saison, episode = a.get("season", ""), a.get("episode", "")
    d_ep = genre == "tv" and saison.isdigit() and episode.isdigit() and int(saison) > 0
    if code == "dispo":
        options = []
        if xbmc.getCondVisibility("System.HasAddon(%s)" % STREAM):
            options.append(("regarder", "▶ Regarder maintenant (streaming AllDebrid)"))
        if genre == "movie":
            options.append(("ajouter", "Ajouter à la médiathèque (télécharger)"))
        else:
            # n° 13 / P10 b : le choix des saisons est DANS cette boîte (pas de seconde boîte) ; depuis un épisode, l'épisode seul d'abord
            if d_ep:
                options.append(("episode", "Télécharger seulement S%02dE%02d" % (int(saison), int(episode))))
            options += [("ajouter:" + m, "Ajouter à la médiathèque : " + t) for m, t in SAISONS]
        i = xbmcgui.Dialog().select(entete, [o[1] for o in options] + ["Annuler"])
        if 0 <= i < len(options):
            o = options[i][0]
            if o == "regarder":
                regarder(genre, tmdb_id, a, s)
            elif o == "episode":
                telecharger_station(tmdb_id, saison, episode)
            elif genre == "movie":
                demander_film(tmdb_id, False)
            else:
                demander_serie(tmdb_id, a.get("tvdb_id", ""), False, o.split(":", 1)[1])
        else:
            log("boîte « dispo » annulée (tmdb=%s)" % tmdb_id)
        return True
    if code in ("cinema", "bientot", "indispo"):
        libelle_bouton = "Me prévenir et télécharger dès que possible" if code == "indispo" else "Me prévenir et télécharger à la sortie"
        approfondir = code == "indispo" and not deja_appro          # passe TorrentLeech (quota limité) seulement sur choix explicite
        if genre == "tv" and code == "indispo":                     # n° 13 : saisons dans la même boîte (série déjà sortie)
            options = [("suivre:" + m, "Me prévenir et télécharger : " + t) for m, t in SAISONS]
        else:
            options = [("suivre:all", libelle_bouton)]
        if approfondir:
            options.append(("appro", "Chercher plus loin (≈1 min)"))
        i = xbmcgui.Dialog().select(entete, [o[1] for o in options] + ["Annuler"])
        if not 0 <= i < len(options):
            log("boîte « %s » annulée (tmdb=%s)" % (code, tmdb_id))
            return True
        if options[i][0] == "appro":
            s2 = statut_avec_attente(genre, tmdb_id, True)
            if s2 in (None, ANNULE):
                return True
            return boite_adaptee(genre, tmdb_id, a, s2, True)
        monitor = options[i][0].split(":", 1)[1]
        # une seule notification (1.3.1) : « Surveillé … » remplace « Demande envoyée » (notif=False)
        if demander_film(tmdb_id, False, False) if genre == "movie" else demander_serie(tmdb_id, a.get("tvdb_id", ""), False, monitor, False):
            notifier("Surveillé : %s. Téléchargement automatique dès qu'il est disponible, notification ntfy à l'arrivée." % titre, 9000)
        return True
    return False


def main():
    a = arguments()
    genre = a.get("type", "").lower()
    tmdb_id = a.get("tmdb_id", "")
    confirmer = a.get("confirm", "true").lower() != "false"
    if not tmdb_id.isdigit() or genre not in ("movie", "tv"):
        notifier("Paramètres invalides (type, tmdb_id)", erreur=True)
        return
    try:
        sxe = a.get("season", ""), a.get("episode", "")
        q = "/api/chemin?type=%s&tmdb=%s" % (genre, tmdb_id) + ("&s=%s&e=%s" % sxe if genre == "tv" and sxe[0].isdigit() and sxe[1].isdigit() else "")
        c = appel_demandes(q, 4) or {}
        if c.get("connu") and not c.get("chemin") and (genre == "movie" or (sxe[0].isdigit() and sxe[1].isdigit())):
            nom = c.get("titre") or urllib.parse.unquote(a.get("title") or "") or tmdb_id
            if genre == "tv":
                nom = "%s S%02dE%02d" % (nom, int(sxe[0]), int(sxe[1]))
                return boite_episode_connu(tmdb_id, a, c, nom)   # I-9 (1.3.1) : épisode non surveillé -> Télécharger cet épisode
            return afficher_etat(genre, tmdb_id, nom, *sxe)      # V1-05 : déjà demandé -> état, jamais de seconde demande
        s = statut_avec_attente(genre, tmdb_id) if confirmer else None
        if s == ANNULE:
            log("vérification annulée (tmdb=%s)" % tmdb_id)
            return
        if s and boite_adaptee(genre, tmdb_id, a, s):
            return
        if genre == "movie":
            demander_film(tmdb_id, confirmer)
        else:
            demander_serie(tmdb_id, a.get("tvdb_id", ""), confirmer)
    except Erreur as e:
        log("échec : %s" % e, xbmc.LOGERROR)
        notifier("Échec de la demande : %s" % e, 8000, True)
    except Exception as e:  # ne jamais laisser planter Kodi
        log("erreur inattendue : %r" % (e,), xbmc.LOGERROR)
        notifier("Échec de la demande (voir kodi.log)", 8000, True)


main()
