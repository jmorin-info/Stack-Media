# -*- coding: utf-8 -*-
"""Service : publie les badges de disponibilité de tous les titres connus de la station dans la fenêtre Home (propriétés
Dispo.<movie|tv>.<tmdb>.Code / .Label / .Detail / .Pct / .Couleur / .Fond). Une requête légère toutes les 15 min (aucune pendant une lecture ni sous l'écran de veille).
Le skin les lit pour les rangées TMDb Helper (tmdb_id / tmdb_type). Les calculs lourds (indexeurs, AllDebrid) se font la nuit sur la station."""
import xbmc
import xbmcgui

import lib

PAUSE, PAUSE_ERREUR, PAUSE_LECTURE = 900, 120, 60
PUBLIES = set()


FICHIERS_PUBLIES = set()


def publier_fichiers(f):
    """Lot 6 (19/12/2026) : taille et qualité des fichiers de la bibliothèque (media-demandes /api/fichiers?tout=1, 30 ms, mémoire 15 min) en
    propriétés de la fenêtre Home Fichier.<movie|tv>.<tmdb>.Taille / .Qualite / .Provenance, lues par la fiche (patch skin-provenance)."""
    try:
        d = lib.appeler("/api/fichiers?tout=1", delai=15)
    except lib.Erreur as e:
        xbmc.log("[plugin.video.mes.suggestions] fichiers : %s" % e, xbmc.LOGWARNING)
        return
    courant = set()
    for genre in ("movie", "tv"):
        for tmdb, v in (d.get(genre) or {}).items():
            if not isinstance(v, dict):
                continue
            p = "Fichier.%s.%s." % (genre, tmdb)
            f.setProperty(p + "Taille", v.get("taille_txt") or "")
            f.setProperty(p + "Qualite", v.get("qualite") if v.get("qualite") and v.get("qualite") != v.get("taille_txt") else "")
            f.setProperty(p + "Provenance", v.get("provenance") or "")
            courant.add(p)
    for p in FICHIERS_PUBLIES - courant:
        for k in ("Taille", "Qualite", "Provenance"):
            f.clearProperty(p + k)
    FICHIERS_PUBLIES.clear()
    FICHIERS_PUBLIES.update(courant)


def cycle():
    if xbmc.Player().isPlaying() or xbmc.getCondVisibility("System.ScreenSaverActive"):
        return PAUSE_LECTURE
    try:
        badges = lib.appeler("/api/dispo/badges", delai=20).get("badges", {})
    except lib.Erreur as e:
        xbmc.log("[plugin.video.mes.suggestions] service : %s" % e, xbmc.LOGWARNING)
        return PAUSE_ERREUR
    f = xbmcgui.Window(lib.FENETRE)
    courant = set()
    for cle, v in badges.items():
        genre, _, tmdb = cle.partition(":")
        p = "Dispo.%s.%s." % (genre, tmdb)
        f.setProperty(p + "Code", v[0])
        f.setProperty(p + "Label", lib.badge_court(v[1]))
        f.setProperty(p + "Detail", v[2])
        f.setProperty(p + "Pct", str(v[3]))
        couleur, fond = lib.badge_visuel(v[0], v[1])
        f.setProperty(p + "Couleur", couleur)
        f.setProperty(p + "Fond", fond)
        courant.add(cle)
    for cle in PUBLIES - courant:
        genre, _, tmdb = cle.partition(":")
        for k in ("Code", "Label", "Detail", "Pct", "Couleur", "Fond"):
            f.clearProperty("Dispo.%s.%s.%s" % (genre, tmdb, k))
    PUBLIES.clear()
    PUBLIES.update(courant)
    publier_fichiers(f)
    return PAUSE


def suivre_fiche(mon):
    """Lot 6 : Kodi 21 ne résout pas un $INFO imbriqué dans un nom de propriété : quand la fiche (fenêtre d'informations) est ouverte,
    la taille et la qualité du titre affiché sont recopiées dans Fichier.Courant.Taille / .Qualite (lues par le patch skin-provenance).
    Coût : une lecture d'infolabels toutes les 0,4 s, fiche ouverte seulement ; 2 s sinon (M-17)."""
    f, dernier = xbmcgui.Window(lib.FENETRE), None
    while not mon.abortRequested():
        if xbmc.getCondVisibility("Window.IsActive(movieinformation)"):
            genre = {"movie": "movie", "tvshow": "tv", "season": "tv", "episode": "tv"}.get(xbmc.getInfoLabel("ListItem.DBType"), "")
            tmdb = xbmc.getInfoLabel("ListItem.UniqueID(tmdb)") or xbmc.getInfoLabel("ListItem.Property(tmdb_id)")
            cle = (genre, tmdb)
            if cle != dernier:
                p = "Fichier.%s.%s." % cle
                f.setProperty("Fichier.Courant.Taille", f.getProperty(p + "Taille") if genre and tmdb else "")
                f.setProperty("Fichier.Courant.Qualite", f.getProperty(p + "Qualite") if genre and tmdb else "")
                dernier = cle
            if mon.waitForAbort(0.4):
                break
        else:
            if dernier is not None:
                f.clearProperty("Fichier.Courant.Taille"); f.clearProperty("Fichier.Courant.Qualite"); dernier = None
            if mon.waitForAbort(2):            # M-17 : 2 s hors fiche
                break


def main():
    mon = xbmc.Monitor()
    import threading
    threading.Thread(target=suivre_fiche, args=(mon,), daemon=True).start()
    mon.waitForAbort(25)
    while not mon.abortRequested():
        try:
            pause = cycle()
        except Exception as e:
            xbmc.log("[plugin.video.mes.suggestions] service : erreur %r" % (e,), xbmc.LOGERROR)
            pause = PAUSE_ERREUR
        if mon.waitForAbort(pause):
            break


main()
