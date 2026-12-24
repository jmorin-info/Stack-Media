# -*- coding: utf-8 -*-
"""Menu contextuel « Chercher une meilleure qualité » (film, série ou saison de la bibliothèque Kodi).
La station fait tout : profil adapté (« … VO », « Anime VO », « Animation MULTi »), recherche, choix d'une release STRICTEMENT meilleure et conforme aux
langues (aucune piste VF/VO perdue), ancien fichier en corbeille 14 jours, suivi dans la rangée « En cours de téléchargement », notification à la fin.
Aucune lecture n'est lancée ; rien n'est écrit dans Kodi."""
import json

import xbmc
import xbmcgui

from demandes_api import ANNULE, Erreur, appeler_avec_attente

NOM = "Médiathèque"


def info(x):
    return xbmc.getInfoLabel(x)


def rpc(methode, params):
    r = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params})))
    return r.get("result", {})


def main():
    genre = info("ListItem.DBType")
    dbid = info("ListItem.DBID")
    if genre not in ("movie", "tvshow", "season") or not dbid.isdigit():
        return
    saison = None
    if genre == "season":
        d = rpc("VideoLibrary.GetSeasonDetails", {"seasonid": int(dbid), "properties": ["season", "tvshowid", "showtitle"]}).get("seasondetails", {})
        if not d.get("tvshowid"):
            xbmcgui.Dialog().ok(NOM, "Saison introuvable dans la bibliothèque.")
            return
        saison = d.get("season")
        s = rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": d["tvshowid"], "properties": ["uniqueid", "title", "year"]}).get("tvshowdetails", {})
        uid, titre, annee = s.get("uniqueid", {}), s.get("title") or d.get("showtitle", ""), s.get("year")
        corps = {"type": "tv", "tmdb_id": str(uid.get("tmdb", "")), "tvdb_id": str(uid.get("tvdb", "")), "imdb_id": str(uid.get("imdb", "")), "saison": saison}
        nom = "%s, saison %s" % (titre, saison)
    else:
        titre = info("ListItem.TVShowTitle") or info("ListItem.Title")
        annee = info("ListItem.Year")
        nom = "%s (%s)" % (titre, annee) if annee else titre
        corps = {"type": "movie" if genre == "movie" else "tv", "tmdb_id": info("ListItem.UniqueID(tmdb)"), "tvdb_id": info("ListItem.UniqueID(tvdb)"),
                 "imdb_id": info("ListItem.UniqueID(imdb)") or info("ListItem.IMDBNumber")}
    if not xbmcgui.Dialog().yesno(NOM, "Chercher une meilleure qualité pour « %s » ?[CR][CR]Le titre passe au profil adapté et la station cherche une version "
                                  "strictement meilleure, avec les mêmes langues (VF/VO). L'ancien fichier part en corbeille 14 jours seulement si elle est importée. "
                                  "Suivi dans « Mes demandes »." % nom, nolabel="Non", yeslabel="Oui, chercher", defaultbutton=xbmcgui.DLG_YESNO_NO_BTN):
        return
    try:
        r = appeler_avec_attente("POST", "/api/ameliorer", corps, "« %s » : envoi à la station…" % nom, NOM)
    except Erreur as e:
        xbmcgui.Dialog().notification(NOM, "Échec : %s" % e, xbmcgui.NOTIFICATION_ERROR, 8000)
        return
    if r is ANNULE:
        xbmcgui.Dialog().notification(NOM, "Kodi n'attend plus ; la station termine la demande si elle l'a reçue.", xbmcgui.NOTIFICATION_INFO, 8000)
        return
    if not r.get("ok"):
        xbmcgui.Dialog().ok(NOM, r.get("message", "Refusé."))
        return
    xbmcgui.Dialog().notification(NOM, "Recherche lancée : « %s »" % nom, xbmcgui.NOTIFICATION_INFO, 6000)


main()
