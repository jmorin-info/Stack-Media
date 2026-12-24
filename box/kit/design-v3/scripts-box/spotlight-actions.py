# -*- coding: utf-8 -*-
"""Boutons « Bande-annonce » et « + Ma liste » de la bannière d'accueil (design v3, 22/12/2026).
Déposé sur la box dans /storage/.kodi/userdata/scripts-v3/spotlight-actions.py ; appelé par le skin : RunScript(<ce fichier>,ba) ou RunScript(<ce fichier>,maliste).
Dans la bannière, le focus est sur un BOUTON : ListItem.* est vide ; on lit donc explicitement l'élément de la liste cachée 301 (Container(301).ListItem.*).
Même logique que contexte_ba.py et contexte_maliste.py de plugin.video.mes.demandes (mêmes appels, même liste « Ma liste » du profil parent), sans les modifier.
Rien n'est écrit dans Kodi ; « Ma liste » écrit seulement côté station (API media-demandes), comme le menu d'actions."""
import sys

sys.path.insert(0, '/storage/.kodi/addons/plugin.video.mes.demandes')   # demandes_api (lit service_url / service_token dans les réglages de l'add-on)
import xbmc
import xbmcgui

PREFIXE = 'Container(301).ListItem.'
GENRES = {'movie': 'movie', 'tvshow': 'tv', 'tv': 'tv', 'season': 'tv', 'episode': 'tv'}


def info(x):
    return xbmc.getInfoLabel(PREFIXE + x)


def identite():
    """-> (genre 'movie'|'tv'|'', identifiant TMDb ou '', titre)."""
    dbtype = info('DBType')
    genre = GENRES.get(dbtype or info('Property(tmdb_type)'), '') or GENRES.get(info('Property(tmdb_type)'), '')
    tmdb = info('UniqueID(tmdb)') or info('Property(tmdb_id)')
    if genre == 'tv' and dbtype in ('season', 'episode'):
        tmdb = info('Property(tvshow.tmdb_id)') or tmdb
    return genre, tmdb, info('TVShowTitle') or info('Title') or info('Label')


def bande_annonce():
    url = info('Trailer')
    if not url or 'plugin.video.youtube' in url:
        genre, tmdb, _ = identite()
        if not genre or not tmdb.isdigit():
            xbmcgui.Dialog().notification('Bande-annonce', 'Aucune bande-annonce pour cet élément', xbmcgui.NOTIFICATION_INFO, 3500)
            return
        url = 'plugin://plugin.video.bandes.annonces/?type=%s&tmdb=%s' % (genre, tmdb)
    xbmc.executebuiltin('PlayMedia("%s")' % url.replace('"', '%22'))


def ma_liste():
    from demandes_api import Erreur, appeler
    nom = 'Ma liste'
    genre, tmdb, titre = identite()
    if not genre or not tmdb.isdigit():
        xbmcgui.Dialog().notification(nom, 'Identifiant TMDb introuvable pour cet élément', xbmcgui.NOTIFICATION_WARNING, 4000)
        return
    try:
        deja = any(str(c.get('tmdb')) == tmdb and c.get('type') == genre for c in appeler('GET', '/api/ma-liste?profil=parent', delai=8).get('items', []))
        r = appeler('POST', '/api/ma-liste', {'action': 'retirer' if deja else 'ajouter', 'type': genre, 'tmdb': int(tmdb), 'profil': 'parent'}, delai=8)
    except Erreur as e:
        xbmcgui.Dialog().notification(nom, str(e), xbmcgui.NOTIFICATION_ERROR, 5000)
        return
    if r.get('ok'):
        xbmcgui.Dialog().notification(nom, ('Retiré de Ma liste : %s' if deja else 'Ajouté à Ma liste : %s') % titre, xbmcgui.NOTIFICATION_INFO, 3500)
        xbmcgui.Window(10000).setProperty('MaListe.Reload', str(xbmc.getInfoLabel('System.Time(hh:mm:ss)')))
    else:
        xbmcgui.Dialog().notification(nom, r.get('message') or 'Échec', xbmcgui.NOTIFICATION_ERROR, 5000)


def main(argv=None):
    argv = argv if argv is not None else sys.argv
    action = argv[1] if len(argv) > 1 else ''
    if not xbmc.getInfoLabel(PREFIXE + 'Label'):
        xbmcgui.Dialog().notification('Accueil', 'Aucun titre sélectionné dans la bannière', xbmcgui.NOTIFICATION_INFO, 2500)
        return
    if action == 'ba':
        bande_annonce()
    elif action == 'maliste':
        ma_liste()


if __name__ == '__main__':
    main()
