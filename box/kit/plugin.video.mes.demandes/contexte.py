# -*- coding: utf-8 -*-
"""Menu contextuel « Supprimer de la médiathèque » (films et séries de la bibliothèque Kodi).
Protection : refus local si le titre n'est pas dans le partage « media » du pool AllDebrid ; le service refuse aussi (Trident, USB, fichier réel)."""
import json
import re

import xbmc
import xbmcgui

from demandes_api import ANNULE, Erreur, appeler_avec_attente, pool_smb, recharger

NOM = "Médiathèque"
POOL = pool_smb()                                   # smb://<hôte de service_url>/media/ (plus d'adresse codée en dur)


def info(x):
    return xbmc.getInfoLabel(x)


def refus(msg):
    xbmcgui.Dialog().ok(NOM, msg)


def main():
    genre = info("ListItem.DBType")
    dbid = info("ListItem.DBID")
    liste = info("Container.FolderPath")
    titre = info("ListItem.TVShowTitle") or info("ListItem.Title")
    annee = info("ListItem.Year")
    nom = "%s (%s)" % (titre, annee) if annee else titre
    chemin = info("ListItem.Path") or info("ListItem.FolderPath")
    if genre not in ("movie", "tvshow") or not dbid.isdigit():
        return
    if not POOL:
        refus("Adresse du service illisible dans les réglages de « Mes demandes » : suppression refusée.")
        return
    if not chemin.lower().startswith(POOL.lower()) or re.search(r"trident|/var/media", chemin, re.I):
        refus("« %s » n'est pas dans la médiathèque AllDebrid (disque Trident ou disque USB).[CR]Suppression refusée : ces fichiers sont protégés." % nom)
        return
    if not xbmcgui.Dialog().yesno(NOM, "Supprimer « %s » de la médiathèque ?[CR][CR]Le titre sera retiré de Radarr/Sonarr et de Kodi, et ses liens supprimés (AllDebrid)." % nom,
                                  nolabel="Non", yeslabel="Oui, supprimer", defaultbutton=xbmcgui.DLG_YESNO_NO_BTN):
        return
    corps = {"type": "movie" if genre == "movie" else "tv", "tmdb_id": info("ListItem.UniqueID(tmdb)"), "tvdb_id": info("ListItem.UniqueID(tvdb)"),
             "imdb_id": info("ListItem.UniqueID(imdb)") or info("ListItem.IMDBNumber"), "kodi": False}
    try:
        r = appeler_avec_attente("POST", "/api/supprimer", corps, "Suppression de « %s »…" % nom, NOM)
    except Erreur as e:
        xbmcgui.Dialog().notification(NOM, "Échec : %s" % e, xbmcgui.NOTIFICATION_ERROR, 8000)
        return
    if r is ANNULE:
        xbmcgui.Dialog().notification(NOM, "Kodi n'attend plus ; la station termine la suppression si elle l'a reçue.", xbmcgui.NOTIFICATION_INFO, 8000)
        return
    if not r.get("ok"):
        refus(r.get("message", "Suppression refusée."))
        return
    methode, cle = ("VideoLibrary.RemoveMovie", "movieid") if genre == "movie" else ("VideoLibrary.RemoveTVShow", "tvshowid")
    xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": {cle: int(dbid)}}))   # retrait ciblé, jamais de Clean global
    xbmcgui.Dialog().notification(NOM, "« %s » supprimé" % nom, xbmcgui.NOTIFICATION_INFO, 6000)
    recharger(liste)


main()
