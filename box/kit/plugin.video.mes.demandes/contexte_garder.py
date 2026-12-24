# -*- coding: utf-8 -*-
"""Menu contextuel « Garder sur le disque » (film, épisode, saison ou série de la bibliothèque Kodi) : rapatriement-20261219,
spécification plan/RAPATRIEMENT-SPEC-INTERFACE.md § 6. La station fait tout (copie à l'identique vérifiée, Radarr/Sonarr, fiche Kodi) :
ce script lit l'état (GET /api/garder-local/etat) et dépose une demande (POST /api/garder-local). Profil Enfants : jamais (le serveur refuse aussi).
Aucune lecture n'est lancée ; rien n'est écrit dans la bibliothèque Kodi."""
import time

import xbmc
import xbmcgui

from demandes_api import ANNULE, Erreur, appeler_avec_attente
import mes_collections

NOM = "Médiathèque"
ACTIFS = ("demande", "en_file", "en_cours", "nouvelle_version_en_cours", "echec_a_reessayer", "retour_en_cours")


def info(x):
    return xbmc.getInfoLabel(x)


def rpc(methode, params):
    import json
    r = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params})))
    return r.get("result", {}) or {}


def portee():
    """-> (corps de requête, nom affiché) ou None. film : tmdb ; épisode / saison / série : tvdb et tmdb de la SÉRIE (jamais ceux de l'épisode)."""
    genre, dbid = info("ListItem.DBType"), info("ListItem.DBID")
    if genre not in ("movie", "episode", "season", "tvshow") or not dbid.isdigit():
        return None
    if genre == "movie":
        tmdb = info("ListItem.UniqueID(tmdb)")
        if not tmdb.isdigit():
            tmdb = str((rpc("VideoLibrary.GetMovieDetails", {"movieid": int(dbid), "properties": ["uniqueid"]}).get("moviedetails", {}).get("uniqueid") or {}).get("tmdb", ""))
        if not tmdb.isdigit():
            return None
        annee = info("ListItem.Year")
        titre = info("ListItem.Title")
        return {"type": "movie", "tmdb": int(tmdb)}, "%s (%s)" % (titre, annee) if annee else titre
    saison = episode = None
    if genre == "episode":
        d = rpc("VideoLibrary.GetEpisodeDetails", {"episodeid": int(dbid), "properties": ["season", "episode", "tvshowid", "showtitle"]}).get("episodedetails", {})
        saison, episode, sid, titre = d.get("season"), d.get("episode"), d.get("tvshowid"), d.get("showtitle", "")
    elif genre == "season":
        d = rpc("VideoLibrary.GetSeasonDetails", {"seasonid": int(dbid), "properties": ["season", "tvshowid", "showtitle"]}).get("seasondetails", {})
        saison, sid, titre = d.get("season"), d.get("tvshowid"), d.get("showtitle", "")
    else:
        sid, titre = int(dbid), info("ListItem.Title")
    if not sid:
        return None
    s = rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": sid, "properties": ["uniqueid", "title"]}).get("tvshowdetails", {})
    uid = s.get("uniqueid") or {}
    corps = {"type": "tv"}
    for k in ("tvdb", "tmdb"):
        if str(uid.get(k, "")).isdigit():
            corps[k] = int(uid[k])
    if len(corps) == 1:
        return None
    nom = s.get("title") or titre
    if saison is not None:
        corps["saison"] = int(saison)
        nom += " S%02d" % int(saison)
    if episode is not None:
        corps["episode"] = int(episode)
        nom += "E%02d" % int(episode)
    return corps, nom


def requete(methode, chemin, corps, message):
    try:
        r = appeler_avec_attente(methode, chemin, corps, message, NOM, delai=20)
    except Erreur as e:
        xbmcgui.Dialog().notification(NOM, "Échec : %s" % e, xbmcgui.NOTIFICATION_ERROR, 8000)
        return None
    if r is ANNULE:
        xbmcgui.Dialog().notification(NOM, "Kodi n'attend plus ; la station termine la demande si elle l'a reçue.", xbmcgui.NOTIFICATION_INFO, 8000)
        return None
    return r


def main():
    if mes_collections.profil() == "enfants":
        return
    p = portee()
    if not p:
        xbmcgui.Dialog().ok(NOM, "Titre introuvable dans la bibliothèque (identifiants manquants).")
        return
    corps, nom = p
    q = "&".join("%s=%s" % (k, v) for k, v in corps.items())
    e = requete("GET", "/api/garder-local/etat?" + q, None, "« %s » : lecture de l'état…" % nom)
    if e is None:
        return
    if e.get("ok") is False and e.get("message"):
        xbmcgui.Dialog().ok(NOM, e["message"])
        return
    etat = e.get("etat", "aucun")
    msg = e.get("message") or ""
    if etat == "sur_le_disque":
        if not e.get("peut_revenir"):
            xbmcgui.Dialog().ok("Sur le disque", msg or "Ce titre est déjà gardé sur le disque.")
            return
        if not xbmcgui.Dialog().yesno("Revenir au streaming ?", "La copie locale part dans la corbeille (60 jours) et « %s » redevient un lien AllDebrid." % nom,
                                      nolabel="Non", yeslabel="Oui, revenir", defaultbutton=xbmcgui.DLG_YESNO_NO_BTN):
            return
        action, mess = "retour", "« %s » : retour au streaming…" % nom
    elif etat in ACTIFS:
        txt = msg or e.get("libelle") or "En cours."
        if e.get("pct") is not None:
            txt += "[CR]%d %%" % round(float(e["pct"]))
        if e.get("prochain_essai"):
            txt += "[CR]Nouvel essai automatique vers %s." % time.strftime("%H:%M", time.localtime(int(e["prochain_essai"])))
        xbmcgui.Dialog().ok(e.get("libelle") or NOM, txt)
        return
    elif etat == "nouvelle_version_locale":
        xbmcgui.Dialog().ok("Déjà sur le disque", msg or "Une nouvelle version est déjà sur le disque.")
        return
    else:
        gb = ((float(e["taille"]) / 1e9) if e.get("taille") else 0)
        det = "Copie à l'identique (%s%s), vérifiée. Tu peux continuer à regarder : la copie se met en pause pendant les lectures." % (
            ("%.1f Go" % gb).replace(".", ",") if gb else "taille inconnue", ", environ %d min" % max(1, round(gb * 1e9 / 80e6 * 2 / 60 + 1)) if gb else "")
        if etat in ("refuse", "echec_definitif") and msg:
            det = msg + "[CR][CR]" + det
        if not xbmcgui.Dialog().yesno("Garder « %s » sur le disque ?" % nom, det, nolabel="Non", yeslabel="Oui, garder"):
            return
        action, mess = "garder", "« %s » : envoi à la station…" % nom
    r = requete("POST", "/api/garder-local", dict(corps, action=action, origine="kodi"), mess)
    if r is None:
        return
    if not r.get("ok"):
        xbmcgui.Dialog().ok(NOM, r.get("message") or r.get("erreur") or "Refusé.")
        return
    xbmcgui.Dialog().notification(NOM, r.get("message") or "Demande envoyée.", xbmcgui.NOTIFICATION_INFO, 7000)


main()
