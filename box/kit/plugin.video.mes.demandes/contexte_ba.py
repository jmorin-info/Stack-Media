# -*- coding: utf-8 -*-
"""Menu contextuel « Bande-annonce » (finitions 19/12/2026, demande jmorin) : lance la bande-annonce DIRECTEMENT en plein écran
(PlayMedia, sans fenêtre réduite ni boîte intermédiaire). Source : la bande-annonce de la fiche (Trailarr en SMB ou plugin.video.bandes.annonces),
sinon plugin.video.bandes.annonces par l'identifiant TMDb. Retour (Stop) ramène à l'écran d'où l'on vient."""
import xbmc
import xbmcgui


def info(x):
    return xbmc.getInfoLabel(x)


def main():
    url = info("ListItem.Trailer")
    if not url or "plugin.video.youtube" in url:
        genre = {"movie": "movie", "tvshow": "tv", "season": "tv", "episode": "tv"}.get(info("ListItem.DBType") or info("ListItem.Property(tmdb_type)"), "")
        genre = genre or {"tv": "tv", "movie": "movie"}.get(info("ListItem.Property(tmdb_type)"), "")
        tmdb = info("ListItem.UniqueID(tmdb)") or info("ListItem.Property(tmdb_id)")
        if not genre or not tmdb.isdigit():
            xbmcgui.Dialog().notification("Bande-annonce", "Aucune bande-annonce pour cet élément", xbmcgui.NOTIFICATION_INFO, 3500)
            return
        url = "plugin://plugin.video.bandes.annonces/?type=%s&tmdb=%s" % (genre, tmdb)
    xbmc.executebuiltin('PlayMedia("%s")' % url.replace('"', "%22"))   # M-16 : guillemets (virgules dans les chemins)


main()
