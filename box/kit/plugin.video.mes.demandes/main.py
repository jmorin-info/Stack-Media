# -*- coding: utf-8 -*-
"""plugin.video.mes.demandes : « Mes demandes » (liste, relancer, annuler, supprimer).
1.3.0 (18/12/2026, V1-06) : plus de faux dossiers (GetDirectory en échec) ; « Disponible » lisible seulement si Kodi a la fiche.
1.4.0 (18/12/2026, V2-02 / REV-04) : rangée « Reprendre et À suivre » (action=reprendre, JSON-RPC local, OK = lecture via action=jouer) ;
action=nouveaux : « Nouveaux épisodes » regroupés par série (REV-06) ;
menu contextuel : « ↑ Meilleure qualité » en tête, « Supprimer de la médiathèque » en dernier, confirmation avec « Non » présélectionné.
1.4.1 (19/12/2026, finitions) : « Nouveaux épisodes » présente la série (sans résumé d'épisode non vu) et l'ouvre ;
action=exception : « Image et son d'exception » triée FEL > MEL > P8 > Atmos/DTS:X, avec ligne qualité (vitrine.py)."""
import re
import sys
import urllib.parse

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin

from demandes_api import ANNULE, Erreur, appeler, appeler_avec_attente, recharger
import demandes_etat as E
import reprendre
import vitrine
import mes_collections as collections_kodi

ADDON = xbmcaddon.Addon()
NOM = "Mes demandes"
ICONE = ADDON.getAddonInfo("icon")
BASE = "plugin://plugin.video.mes.demandes/"
HANDLE = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].lstrip("-").isdigit() else -1
COULEURS = {"disponible": "FF6BCB77", "telechargement": "FF4D96FF", "recherche": "FFFFD93D", "attente": "FFFFD93D", "partiel": "FF6BCB77",
            "introuvable": "FFFF9F45", "echec": "FFFF6B6B", "bloque": "FFFF6B6B", "import": "FF4D96FF", "pause": "FFAAAAAA"}


def _nom_annee(d):
    """Titre + « (année) » sans doublon : « Criminal (2027) » (22/12 : le titre de la demande contient parfois déjà l'année)."""
    t = d.get("titre") or ""
    a = str(d.get("annee") or "")
    return t if (not a or re.search(r"\(\s*\d{4}\s*\)\s*$", t)) else "%s (%s)" % (t, a)


def notifier(msg, erreur=False, duree=6000):
    xbmcgui.Dialog().notification(NOM, msg, xbmcgui.NOTIFICATION_ERROR if erreur else ICONE, duree)


def lien(**kw):
    return BASE + "?" + urllib.parse.urlencode(kw)


def _biblio():
    """Fiches de la bibliothèque Kodi par identifiant : {("movie", tmdb): movieid, ("tv", tmdb|tvdb): tvshowid} (un seul appel par type)."""
    m = {}
    for f in E.rpc("VideoLibrary.GetMovies", {"properties": ["uniqueid"]}).get("movies", []):
        if f.get("uniqueid", {}).get("tmdb"):
            m[("movie", str(f["uniqueid"]["tmdb"]))] = f["movieid"]
    for t in E.rpc("VideoLibrary.GetTVShows", {"properties": ["uniqueid"]}).get("tvshows", []):
        u = t.get("uniqueid", {})
        for k in ("tmdb", "tvdb"):
            if u.get(k):
                m.setdefault(("tv", "%s:%s" % (k, u[k])), t["tvshowid"])
    return m


def _element_neutre(texte, plot=""):
    """Ligne d'information (service injoignable, liste vide) : non dossier, clic sans effet ni erreur GetDirectory."""
    li = xbmcgui.ListItem(texte)
    li.setArt({"thumb": ICONE})
    li.setProperty("IsPlayable", "false")
    tag = li.getVideoInfoTag()
    tag.setMediaType("video")
    if plot:
        tag.setPlot(plot)
    xbmcplugin.addDirectoryItem(HANDLE, lien(action="rien", x="1"), li, False)


def lister():
    """V1-06 (1.3.0) : aucun faux dossier. « Disponible » n'apparaît que si Kodi a la fiche : l'élément est alors LISIBLE (lecture directe,
    dbid). Les autres éléments ne sont ni des dossiers ni lisibles : Kodi exécute alors le plugin (menu d'actions), sans GetDirectory ni lecture."""
    try:
        liste = appeler("GET", "/api/demandes", delai=30).get("demandes", [])
    except Erreur as e:
        liste = None
        erreur = str(e)
    if HANDLE < 0:
        return
    xbmcplugin.setContent(HANDLE, "movies")
    if liste is None:
        _element_neutre("Suivi indisponible : %s" % erreur)
    elif not liste:
        _element_neutre("Aucune demande récente", "Pour demander un titre : sur la fiche d'un titre TMDb, appuyez sur Lire, puis « Ajouter à ma médiathèque ».")
    try:
        bib = _biblio() if liste else {}
    except Exception as e:
        xbmc.log("[plugin.video.mes.demandes] bibliothèque illisible : %r" % (e,), xbmc.LOGWARNING)
        bib = {}
    for d in liste or []:
        nom = _nom_annee(d)
        dbid = bib.get(("movie", str(d.get("tmdb")))) if d["type"] == "movie" else \
            (bib.get(("tv", "tmdb:%s" % d.get("tmdb"))) or bib.get(("tv", "tvdb:%s" % d.get("tvdb"))))
        pret = d["code"] in ("disponible", "partiel") and dbid is not None
        etat = d["etat"] if pret or d["code"] not in ("disponible", "partiel") else "Prêt : indexation dans Kodi en cours"
        li = xbmcgui.ListItem(nom, etat, offscreen=True)
        tag = li.getVideoInfoTag()
        tag.setTitle(nom)
        tag.setTagLine(etat)
        tag.setPlot("[B][COLOR %s]%s[/COLOR][/B]\n%s\n\n%s" % (COULEURS.get(d["code"], "FFFFFFFF"), etat, d.get("etapes_txt", ""), d.get("resume", "")))
        if not pret:                                  # barre + libellé court sur l'affiche (overlay du skin, voir kit/skin-demandes)
            li.setProperty("DemandeLabel", E.libelle(d, False))
            li.setProperty("DemandePct", str(int(d.get("progres", 0)) if d["code"] in ("telechargement", "import") else 0))
            li.setProperty("DemandeCode", d["code"])
            li.setProperty("DemandeCouleur", E.COULEURS.get(d["code"], "FF4D96FF"))
            li.setProperty("DemandeBarre", E.barre(d.get("progres", 0) if d["code"] in ("telechargement", "import") else 0))
        if d.get("annee"):
            tag.setYear(int(d["annee"]))
        li.setArt({"poster": d.get("poster", ""), "thumb": d.get("poster", ""), "fanart": d.get("fanart", "")})
        li.setProperty("IsPlayable", "true" if pret else "false")   # non lisible et non dossier : Kodi exécute le plugin (menu), sans lecture
        li.setProperty("DemandeEtat", etat)
        li.setProperty("DemandeProgres", str(d.get("progres", 0)))
        base = dict(type=d["type"], id=d["id"], nom=nom, code=d["code"])
        menu = [("Relancer la recherche", "RunPlugin(%s)" % lien(action="relancer", **base))]
        if d["code"] not in ("disponible", "partiel"):
            menu.append(("Annuler la demande", "RunPlugin(%s)" % lien(action="annuler", **base)))
        else:
            menu.append(("↑ Meilleure qualité", "RunPlugin(%s)" % lien(action="ameliorer", **base)))
            menu.append(("Supprimer de la médiathèque", "RunPlugin(%s)" % lien(action="supprimer", **base)))
        li.addContextMenuItems(menu)
        if pret:                                      # fiche Kodi connue : lecture directe (film, ou premier épisode non vu)
            tag.setMediaType("movie" if d["type"] == "movie" else "tvshow")
            tag.setDbId(int(dbid))
            xbmcplugin.addDirectoryItem(HANDLE, lien(action="lire", type=d["type"], dbid=dbid, cle="%s:%s" % (d["type"], d["id"])), li, False)
        else:                                         # pas un type « bibliothèque » : le skin n'ouvre pas de fiche ; clic = menu d'actions
            tag.setMediaType("video")
            xbmcplugin.addDirectoryItem(HANDLE, lien(action="menu", x="1", **base), li, False)
    xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=False)


def executer(action, p):
    corps = {"type": p["type"], "id": int(p["id"])}
    liste = xbmc.getInfoLabel("Container.FolderPath")
    nom = p.get("nom", "ce titre")
    if action == "annuler" and not xbmcgui.Dialog().yesno(NOM, "Annuler la demande de « %s » ?" % nom, nolabel="Non", yeslabel="Oui, annuler", defaultbutton=xbmcgui.DLG_YESNO_NO_BTN):
        return
    if action == "ameliorer" and not xbmcgui.Dialog().yesno(
            NOM, "Chercher une meilleure qualité pour « %s » ?[CR][CR]Même langues (VF/VO) exigées ; l'ancien fichier part en corbeille 14 jours seulement si la nouvelle version est importée." % nom,
            nolabel="Non", yeslabel="Oui, chercher", defaultbutton=xbmcgui.DLG_YESNO_NO_BTN):
        return
    if action == "supprimer" and not xbmcgui.Dialog().yesno(
            NOM, "Supprimer « %s » de la médiathèque ?[CR][CR]Le titre sera retiré de Radarr/Sonarr, de Kodi, et ses liens supprimés (AllDebrid)." % nom,
            nolabel="Non", yeslabel="Oui, supprimer", defaultbutton=xbmcgui.DLG_YESNO_NO_BTN):
        return
    try:
        r = appeler_avec_attente("POST", "/api/" + action, corps, "« %s » : envoi à la station…" % nom, NOM)
    except Erreur as e:
        notifier("Échec : %s" % e, True, 8000)
        return
    if r is ANNULE:
        notifier("Kodi n'attend plus la réponse ; la station termine l'action si elle l'a reçue.", False, 8000)
        return
    if r.get("refuse"):
        xbmcgui.Dialog().ok(NOM, r.get("message", "Refusé."))
    else:
        notifier(r.get("message", "Fait."), not r.get("ok", True), 7000)
    recharger(liste)


def trouver_demande(p):
    """Demande (cache de la rangée, sinon service) pour afficher l'état et les étapes."""
    cle = "%s:%s" % (p.get("type"), p.get("id"))
    for x in E.lire_cache():
        if x["cle"] == cle:
            return x
    try:
        for d in appeler("GET", "/api/demandes", delai=20).get("demandes", []):
            if d["type"] == p.get("type") and str(d["id"]) == str(p.get("id")):
                return d
    except Erreur:
        pass
    return None


def menu(p):
    """Détails d'une demande : état, étapes, puis Relancer / Annuler (ou Supprimer si disponible)."""
    d = trouver_demande(p)
    infos = []
    if d:
        infos.append("État : %s" % d.get("etat", ""))
        infos.append("Étapes : %s" % d.get("etapes_txt", "").replace("[B]", "").replace("[/B]", ""))
    pret = p.get("code") in ("disponible", "partiel", "pret")
    options = [("relancer", "Relancer la recherche")] if not (d and d.get("amelioration")) else []
    if pret:
        options += [("ameliorer", "↑ Meilleure qualité"), ("supprimer", "Supprimer de la médiathèque")]
    elif not (d and d.get("amelioration")):
        options.append(("annuler", "Annuler la demande"))
    i = xbmcgui.Dialog().select(p.get("nom", ""), infos + [o[1] for o in options] + ["Fermer"])
    j = i - len(infos)
    if 0 <= j < len(options):
        executer(options[j][0], p)


def item_attente(x):
    """Élément de la rangée pour une demande pas encore prête : clic = détails (étapes, Relancer, Annuler)."""
    nom = _nom_annee(x)
    li = xbmcgui.ListItem(nom, x["label"], offscreen=True)
    tag = li.getVideoInfoTag()
    tag.setTitle(nom)
    tag.setMediaType("video")                          # pas un type « bibliothèque » : le skin n'ouvre pas sa fiche d'information
    tag.setTagLine(x["label"])
    tag.setPlot("[B]%s[/B]\n%s\n\n%s" % (x["etat"], x.get("etapes_txt", ""), x.get("resume", "")))
    if x.get("annee"):
        tag.setYear(int(x["annee"]))
    li.setArt({"poster": x.get("poster", ""), "thumb": x.get("poster", ""), "fanart": x.get("fanart", "")})
    li.setProperty("IsPlayable", "true")               # non dossier : le clic exécute le plugin (menu) sans ouvrir de fenêtre
    base = dict(type=x["type"], id=x["id"], nom=nom, code=x["code"])
    for k, v in (("DemandeLabel", x["label"]), ("DemandePct", str(x["pct"])), ("DemandeCode", x["code"]), ("DemandeEtat", x["etat"]),
                 ("DemandeCouleur", E.COULEURS.get(x["code"], "FF4D96FF")), ("DemandeBarre", E.barre(x["pct"]))):
        li.setProperty(k, v)
    li.addContextMenuItems([("Relancer la recherche", "RunPlugin(%s)" % lien(action="relancer", **base)),
                            ("Annuler la demande", "RunPlugin(%s)" % lien(action="annuler", **base))])
    xbmcplugin.addDirectoryItem(HANDLE, lien(action="menu", r="1", **base), li, False)


def item_biblio(x):
    """Demande prête et indexée par Kodi : la fiche de la bibliothèque (affiche, résumé, note) ; clic = lecture directe."""
    films = x["type"] == "movie"
    if films:
        det = E.rpc("VideoLibrary.GetMovieDetails", {"movieid": int(x["dbid"]), "properties": ["title", "plot", "year", "rating", "runtime", "art", "genre"]}).get("moviedetails")
    else:
        det = E.rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": int(x["dbid"]), "properties": ["title", "plot", "year", "rating", "art", "genre"]}).get("tvshowdetails")
    if not det:
        return item_attente(dict(x, label="Prêt ! (indexation…)"))
    li = xbmcgui.ListItem(det["title"], "Prêt !", offscreen=True)
    tag = li.getVideoInfoTag()
    tag.setTitle(det["title"])
    tag.setMediaType("movie" if films else "tvshow")
    tag.setDbId(int(x["dbid"]))
    tag.setPlot(det.get("plot", ""))
    tag.setTagLine("Prêt !")
    if det.get("year"):
        tag.setYear(int(det["year"]))
    if det.get("rating"):
        tag.setRating(float(det["rating"]))
    if det.get("runtime"):
        tag.setDuration(int(det["runtime"]))
    if det.get("genre"):
        tag.setGenres(det["genre"])
    li.setArt(vitrine.art_propre(det.get("art")) or {"poster": x.get("poster", "")})
    li.setProperty("IsPlayable", "true")
    for k, v in (("DemandeLabel", "Prêt !"), ("DemandePct", "100"), ("DemandeCode", "pret"), ("DemandeCouleur", E.COULEURS["pret"]), ("DemandeBarre", E.barre(100))):
        li.setProperty(k, v)
    xbmcplugin.addDirectoryItem(HANDLE, lien(action="lire", type=x["type"], dbid=x["dbid"], cle=x["cle"]), li, False)


def widget():
    """Rangée d'accueil « En cours de téléchargement » : lit le cache du service (aucun appel réseau ici). Vide = rangée masquée."""
    xbmcplugin.setContent(HANDLE, "movies")
    for x in E.lire_cache():
        try:
            if x["code"] == "pret" and x.get("dbid"):
                item_biblio(x)
            else:
                item_attente(x)
        except Exception as e:
            xbmc.log("[plugin.video.mes.demandes] rangée : %r" % (e,), xbmc.LOGERROR)
    xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=False)


def lire(p):
    """Lecture directe du fichier de la bibliothèque : le film, ou le premier épisode non vu (sinon le premier) de la série."""
    E.marquer_lu(p.get("cle", ""))
    fichier, reprise = "", 0
    if p["type"] == "movie":
        det = E.rpc("VideoLibrary.GetMovieDetails", {"movieid": int(p["dbid"]), "properties": ["file", "resume"]}).get("moviedetails", {})
        fichier, reprise = det.get("file", ""), det.get("resume", {}).get("position", 0)
    else:
        eps = E.rpc("VideoLibrary.GetEpisodes", {"tvshowid": int(p["dbid"]), "properties": ["file", "playcount", "season", "episode", "resume"]}).get("episodes", [])
        eps = sorted(eps, key=lambda e: (e.get("season", 0) == 0, e.get("season", 0), e.get("episode", 0)))   # saison 0 (bonus) en dernier
        choix = next((e for e in eps if not e.get("playcount")), eps[0] if eps else None)
        if choix:
            fichier, reprise = choix["file"], choix.get("resume", {}).get("position", 0)
    if not fichier:
        notifier("Fichier introuvable dans la bibliothèque", True)
        xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
        return
    li = xbmcgui.ListItem(path=fichier)
    if reprise:
        li.setProperty("StartOffset", str(int(reprise)))
    xbmcplugin.setResolvedUrl(HANDLE, True, li)


def main():
    p = {k: v[0] for k, v in urllib.parse.parse_qs((sys.argv[2] if len(sys.argv) > 2 else "").lstrip("?")).items()}
    a = p.get("action", "liste")
    try:
        if a == "liste":
            lister()
        elif a == "rien":
            if p.get("x"):
                pass                                                                     # élément exécuté (non dossier, non lisible)
            elif HANDLE >= 0 and p.get("r"):
                xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())             # élément non dossier : rien à lire, aucune erreur
            elif HANDLE >= 0:
                xbmcplugin.endOfDirectory(HANDLE, succeeded=False, cacheToDisc=False)
        elif a == "widget":
            widget()
        elif a == "reprendre":
            if HANDLE >= 0:
                reprendre.rangee(HANDLE)
        elif a == "nouveaux":
            if HANDLE >= 0:
                reprendre.nouveaux(HANDLE)
        elif a == "redemarrer":       # analyse UI/UX n° 14 : remplace « Quitter » du menu marche (confirmation, Non présélectionné)
            if xbmcgui.Dialog().yesno("Redémarrer l'interface", "Kodi va se fermer puis revenir tout seul en quelques secondes.\nÀ n'utiliser que si l'interface ne répond plus bien.",
                                      nolabel="Non", yeslabel="Redémarrer", defaultbutton=xbmcgui.DLG_YESNO_NO_BTN):
                xbmc.executebuiltin("RestartApp")
        elif a == "collections":     # Collections (route /api/collections, 19/12)
            if HANDLE >= 0:
                collections_kodi.collections_du_groupe(HANDLE, p["groupe"]) if p.get("groupe") else collections_kodi.groupes(HANDLE)
        elif a in ("sagas", "saga", "saga_film"):     # Sagas complètes (1.7.5, route /api/sagas-box)
            import mes_sagas
            if a == "saga_film":
                mes_sagas.film_absent(p.get("id", ""), p.get("tmdb", ""))
            elif HANDLE >= 0:
                mes_sagas.films(HANDLE, p.get("id", "")) if a == "saga" else mes_sagas.liste(HANDLE)
        elif a == "collection":
            if HANDLE >= 0:
                collections_kodi.films(HANDLE, p.get("id", ""), p.get("ordre", ""))
        elif a == "collection_du_jour":
            if HANDLE >= 0:
                collections_kodi.du_jour(HANDLE)
        elif a == "bib":
            if HANDLE >= 0 and p.get("chemin"):
                vitrine.bib(HANDLE, p["chemin"])
        elif a == "exception":
            if HANDLE >= 0:
                vitrine.rangee(HANDLE)
        elif a == "actions":          # menu d'actions maison (22/12) : RunPlugin depuis le keymap, jamais une liste
            import actions
            actions.ouvrir()
        elif a == "jouer":
            reprendre.jouer(HANDLE, p)
        elif a == "lire":
            lire(p)
        elif a == "menu":
            menu(p)
            if p.get("x"):
                pass                                                                     # V1-06 : exécuté comme RunPlugin, rien à rendre
            elif HANDLE >= 0 and p.get("r"):
                xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())             # élément non dossier (rangée d'accueil) : rien à lire, aucune erreur
            elif HANDLE >= 0:
                xbmcplugin.endOfDirectory(HANDLE, succeeded=False, cacheToDisc=False)   # reste sur la liste, aucune erreur « GetDirectory »
        elif a in ("relancer", "annuler", "supprimer", "ameliorer"):
            executer(a, p)
    except Exception as e:  # ne jamais laisser planter Kodi
        xbmc.log("[plugin.video.mes.demandes] erreur : %r" % (e,), xbmc.LOGERROR)
        notifier("Erreur (voir kodi.log)", True)


main()
