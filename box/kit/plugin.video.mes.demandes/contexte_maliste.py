# -*- coding: utf-8 -*-
"""Menu contextuel « + Ma liste » (finitions 19/12/2026) : ajoute le film ou la série à « Ma liste » de la station (même liste que la page
web 8480, data/ma-liste.json, profil parent), ou l'en retire s'il y est déjà. Rien n'est téléchargé, rien n'est écrit dans Kodi.
Identifiant TMDb : fiche de la bibliothèque (UniqueID tmdb) ou élément TMDb Helper / mes.suggestions (propriété tmdb_id)."""
import xbmc
import xbmcgui

from demandes_api import Erreur, appeler

NOM = "Ma liste"


def info(x):
    return xbmc.getInfoLabel(x)


def main():
    genre = info("ListItem.DBType") or info("ListItem.Property(tmdb_type)")
    genre = {"movie": "movie", "tvshow": "tv", "tv": "tv", "season": "tv", "episode": "tv"}.get(genre, "")
    tmdb = info("ListItem.UniqueID(tmdb)") or info("ListItem.Property(tmdb_id)")
    if genre == "tv" and info("ListItem.DBType") in ("season", "episode"):
        tmdb = info("ListItem.Property(tvshow.tmdb_id)") or tmdb
    titre = info("ListItem.TVShowTitle") or info("ListItem.Title") or info("ListItem.Label")
    if not genre or not tmdb.isdigit():
        xbmcgui.Dialog().notification(NOM, "Identifiant TMDb introuvable pour cet élément", xbmcgui.NOTIFICATION_WARNING, 4000)
        return
    try:
        deja = any(str(c.get("tmdb")) == tmdb and c.get("type") == genre for c in appeler("GET", "/api/ma-liste?profil=parent", delai=8).get("items", []))
        r = appeler("POST", "/api/ma-liste", {"action": "retirer" if deja else "ajouter", "type": genre, "tmdb": int(tmdb), "profil": "parent"}, delai=8)
    except Erreur as e:
        xbmcgui.Dialog().notification(NOM, str(e), xbmcgui.NOTIFICATION_ERROR, 5000)
        return
    if r.get("ok"):
        xbmcgui.Dialog().notification(NOM, ("Retiré de Ma liste : %s" if deja else "Ajouté à Ma liste : %s") % titre, xbmcgui.NOTIFICATION_INFO, 3500)
        xbmcgui.Window(10000).setProperty("MaListe.Reload", str(xbmc.getInfoLabel("System.Time(hh:mm:ss)")))
    else:
        xbmcgui.Dialog().notification(NOM, r.get("message") or "Échec", xbmcgui.NOTIFICATION_ERROR, 5000)


main()
