# -*- coding: utf-8 -*-
"""Point d'entrée plugin:// de plugin.video.stream.alldebrid (résolution d'une lecture).

plugin://plugin.video.stream.alldebrid/?action=play&type=movie|episode&tmdb=<id>[&season=&episode=][&title=&year=]
    -> 1.1.0 (V1-04) : fichier local accessible ; sinon fichier actuel connu de Radarr/Sonarr ; sinon streaming AllDebrid en cache ;
       sinon « Pas encore disponible » (sans dummy). Anti-boucle de 10 min par titre.
plugin://plugin.video.stream.alldebrid/?action=play_file&file=<chemin d'un fichier de la bibliothèque>
    -> streaming direct (appelé par le service quand la lecture d'un fichier de la bibliothèque échoue).
Appelé par TMDb Helper (lecteur « Streaming AllDebrid », is_resolvable) ou par PlayMedia(plugin://...)."""
import json
import sys
import time
import urllib.parse

import xbmc
import xbmcgui
import xbmcplugin

import secours
from lib import (alerte_cpl, options_station, telecharger_station, FENETRE, choisir_episode, ICONE, NOM, PROP_ACTIF, PROP_EN_COURS, Echec, L, S, accessible, appeler_service, biblio_episode,
                 biblio_film, biblio_par_fichier, chemin_arr, cle_titre, echec_recent, effacer_echec, listitem_flux, log, noter_echec, notifier,
                 signaler)

HANDLE = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].lstrip("-").isdigit() else -1
P = dict(urllib.parse.parse_qsl(sys.argv[2].lstrip("?"))) if len(sys.argv) > 2 else {}


def echec_resolution():
    if HANDLE >= 0:
        xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())


def reussite(li):
    if HANDLE >= 0:
        xbmcplugin.setResolvedUrl(HANDLE, True, li)


def lire_fichier(chemin, type_, tmdb, saison, episode, titre, dbid=None):
    li = xbmcgui.ListItem(label=titre or "", path=chemin)
    tag = li.getVideoInfoTag()
    tag.setMediaType("movie" if type_ == "movie" else "episode")
    if dbid:
        tag.setDbId(int(dbid))
    elif tmdb:
        tag.setUniqueIDs({"tmdb": str(tmdb)}, "tmdb")
    return reussite(li)


TEXTES_V104 = {   # repli si Kodi n'a pas encore rechargé strings.po (chaînes nouvelles de la 1.1.0)
    30130: "« %s » : fichier inaccessible et aucune source en streaming pour l'instant. Réessayez plus tard (disque à rebrancher ?).",
    30131: "Nouvelle version du fichier : lecture", 30132: "Pas encore disponible : « %s ».", 30133: "Pas encore sorti en vidéo",
    30134: "Épisode pas encore diffusé", 30135: "Déjà demandé : il arrivera automatiquement (notification à l'arrivée).", 30136: "Mes demandes"}


def T(n):
    t = L(n)
    return t if t and ("%s" in t) == ("%s" in TEXTES_V104[n]) else TEXTES_V104[n]


def date_fr(iso):
    try:
        return time.strftime("%d/%m/%Y", time.strptime(iso[:10], "%Y-%m-%d"))
    except (ValueError, TypeError):
        return ""


def pas_encore(type_, tmdb, saison, episode, titre, cle, info, dans_biblio):
    """Niveau 4 : « Pas encore disponible », SANS dummy (boîte de l'add-on, ou RunScript de script.demande.media). Jamais « Demander »
    pour un titre de la bibliothèque ni pour un titre déjà connu de Radarr/Sonarr (une seule demande, idempotente)."""
    noter_echec(cle)
    nom = titre or info.get("titre") or "?"
    if type_ != "movie":
        nom = "%s S%02dE%02d" % (nom, int(saison or 0), int(episode or 0))
    if dans_biblio:
        xbmcgui.Dialog().ok(NOM, T(30130) % nom)
        return echec_resolution()
    if info.get("connu"):
        d = date_fr(info.get("date"))
        ci = date_fr(info.get("cinema"))
        if info.get("sorti") is False and type_ == "movie" and info.get("cinema") and info["cinema"] <= time.strftime("%Y-%m-%d"):
            etat = "Au cinéma depuis le %s (sortie vidéo %s)" % (ci, "le " + d if d else ": date inconnue")
        elif info.get("sorti") is False:
            etat = (T(30133) if type_ == "movie" else T(30134)) + (" (%s)" % d if d else "")
        else:
            etat = T(30135)
        if xbmcgui.Dialog().yesno(NOM, T(30132) % nom + "\n" + etat, nolabel="OK", yeslabel=T(30136)):
            xbmc.executebuiltin("ActivateWindow(Videos,plugin://plugin.video.mes.demandes/,return)")
        return echec_resolution()
    echec_resolution()
    if S("demander_si_absent") != "false" and str(tmdb).isdigit():   # M-19 : tmdb contrôlé avant RunScript
        args = "type=%s,tmdb_id=%s" % ("movie" if type_ == "movie" else "tv", tmdb)
        if type_ != "movie":
            args += ",season=%s,episode=%s" % (int(saison or 0), int(episode or 0))
        if titre:
            args += ",title=%s" % urllib.parse.quote(titre, safe="")
        xbmc.executebuiltin("RunScript(script.demande.media,%s)" % args)   # boîte adaptée : Demander / Me prévenir (aucune lecture)
    return None


def choisir_option(type_, tmdb, saison, episode, titre, annee):
    """Boîte « Regarder maintenant / Télécharger » (lot 4, demande jmorin) : chaque ligne dit la qualité, la TAILLE et la langue ;
    la meilleure version est présélectionnée (classement de la station : DV FEL > MEL > P8 > HDR10, TrueHD Atmos / DTS:X, règles de langue).
    -> "qualite" | "rapide" (lancer le streaming dans ce mode), "ancien" (station muette), None (annulé ou action faite ici)."""
    d = options_station(type_, tmdb, saison, episode)
    if not d:
        return "ancien"
    ep = (d.get("episodes") or [None])[0] if type_ != "movie" else None
    r, t = d.get("regarder") or {}, d.get("telecharger") or {}
    lignes, actions, presel = [], [], 0
    if ep is not None:                                   # épisode : son propre état
        r = dict(r, possible=(ep.get("regarder") or {}).get("possible"), options=[o for o in [(ep.get("regarder") or {}).get("option")] if o])
        t = dict(t, possible=(ep.get("telecharger") or {}).get("possible"), en_cours=(ep.get("telecharger") or {}).get("en_attente"))
        if ep.get("diffuse") is False:
            lignes.append("Pas encore diffusé" + (" (le %s)" % ep["date_fr"] if ep.get("date_fr") else "")
                          + (" \u00b7 surveillé : il arrivera tout seul" if ep.get("surveille") else ""))
            actions.append(None)
    opts = sorted(r.get("options") or [], key=lambda o: 0 if o.get("recommande") else 1)
    for o in opts[:3]:
        txt = "Regarder maintenant \u00b7 %s" % (o.get("qualite") or o.get("release") or "")
        if o.get("taille_txt") and o["taille_txt"] not in txt:
            txt += " \u00b7 " + o["taille_txt"]
        if o.get("langue_txt"):
            txt += " \u00b7 " + o["langue_txt"]
        if o.get("mode") == "rapide":
            txt += " (démarrage rapide)"
        lignes.append(txt); actions.append("rapide" if o.get("mode") == "rapide" else "qualite")
    if r.get("possible") and not opts:
        lignes.append("Regarder maintenant (meilleure version en cache AllDebrid)"); actions.append("qualite")
    if t.get("en_cours"):
        lignes.append("Téléchargement en cours" + (" \u00b7 %s %%" % t["progres"] if t.get("progres") is not None else "")); actions.append("suivre")
    elif t.get("possible"):
        lignes.append("Demander \u00b7 meilleure version (4K Dolby Vision \u00b7 Atmos)"); actions.append("telecharger")   # pwa-versions-20261222 : mots de la PWA (design-tv L4)
    elif t.get("surveiller"):
        lignes.append("Me prévenir"); actions.append("telecharger")   # pwa-versions-20261222 : mots de la PWA (design-tv L4) ; même action qu'avant
    if not any(a in ("qualite", "rapide") for a in actions) and not (ep is not None and ep.get("diffuse") is False):
        raison = r.get("raison") or d.get("detail") or "pas encore disponible en bonne qualité"
        # 22/12 : ligne informative COURTE (l'ancienne « Indisponible : Aucune version conforme (…) en cache… » était tronquée), sans glyphe
        court = "Pas encore disponible"   # pwa-versions-20261222 : mots de la PWA (design-tv L4)
        lignes.insert(0, court); actions.insert(0, None)
    if not lignes:
        return "ancien"
    presel = next((i for i, a in enumerate(actions) if a in ("qualite", "rapide")), next((i for i, a in enumerate(actions) if a), 0))
    nom = (titre or d.get("titre") or "?") + (" (%s)" % (annee or d.get("annee")) if (annee or d.get("annee")) and type_ == "movie" else "")
    if ep is not None:
        nom += " \u00b7 S%02dE%02d" % (int(ep.get("s") or saison or 0), int(ep.get("e") or episode or 0))
    if d.get("langue_prevue"):
        nom += " \u00b7 " + d["langue_prevue"]
    rep = xbmcgui.Dialog().select(nom, lignes, preselect=presel)
    if rep < 0 or actions[rep] is None:
        return None
    a = actions[rep]
    if a in ("qualite", "rapide"):
        return a
    if a == "suivre":
        xbmc.executebuiltin("ActivateWindow(videos,plugin://plugin.video.mes.demandes/,return)")
        return None
    res = telecharger_station(type_, tmdb, saison, episode)
    xbmcgui.Dialog().notification(NOM, res.get("message") or ("Demande envoyée" if res.get("ok") else "Refusé"), ICONE, 6000)
    return None


def jouer(type_, tmdb, saison, episode, titre, annee, verif_local, ancien=""):
    """Logique unique de « Lire » (V1-04, SPEC-PRODUIT § 3.4), correspondance par tmdb/saison/épisode :
    1. fichier de la bibliothèque accessible ; 2. nouveau fichier connu de Radarr/Sonarr (/api/chemin) ; 3. streaming en cache ;
    4. « Pas encore disponible » sans dummy. Anti-boucle : un échec du même titre il y a moins de 10 min affiche l'état sans relancer."""
    FENETRE.setProperty(PROP_EN_COURS, str(time.time()))
    try:
        cle = cle_titre(type_, tmdb, saison, episode)
        local = None
        if verif_local:
            try:
                local = biblio_film(tmdb, titre) if type_ == "movie" else biblio_episode(tmdb, saison, episode, titre)
            except Exception as ex:
                log("recherche bibliothèque : %s" % ex, xbmc.LOGWARNING)
        ancien = ancien or (local or {}).get("file", "")
        dans_biblio = bool(ancien)
        if secours.actif() and secours.pc_injoignable():                                   # mode secours (20/12/2026) : PC éteint
            if local and secours.en_chemin_pc(local["file"]):
                log("mode secours : PC injoignable, fiche de la bibliothèque")
                return secours.lire_fiche(type_, local["dbid"], HANDLE) or echec_resolution()
            if not local and verif_local:
                if xbmcgui.Dialog().yesno("PC éteint", "Les nouveaux titres demandent le PC (recherche et téléchargement).\n\nOuvrir le mode secours (titres déjà dans AllDebrid) ?", nolabel="Non", yeslabel="Mode secours"):
                    xbmc.executebuiltin("ActivateWindow(Videos,plugin://plugin.video.stream.alldebrid/?action=secours,return)")
                return echec_resolution()
        if local and accessible(local["file"]):                                          # niveau 1
            log("niveau 1 : fichier local accessible")
            effacer_echec(cle)
            return lire_fichier(local["file"], type_, tmdb, saison, episode, titre, local["dbid"])
        info = chemin_arr(type_, tmdb, saison, episode) if str(tmdb).isdigit() else {}
        if echec_recent(cle):
            log("anti-boucle : échec de %s il y a moins de 10 min : état affiché, pas de nouvel essai" % cle)
            return pas_encore(type_, tmdb, saison, episode, titre, cle, info, dans_biblio)
        nouveau = info.get("chemin") or ""
        if nouveau and nouveau != ancien and accessible(nouveau, 8):                     # niveau 2
            log("niveau 2 : fichier actuel de Radarr/Sonarr (%s) : lecture" % nouveau.split("/")[-1])
            if dans_biblio:
                notifier(T(30131), 4000)
            signaler(type_, tmdb, saison, episode, ancien, nouveau)
            effacer_echec(cle)
            return lire_fichier(nouveau, type_, tmdb, saison, episode, titre)
        if info.get("connu") and info.get("sorti") is False and not dans_biblio:
            log("niveau 4 : %s pas encore sorti (Radarr/Sonarr) : état affiché, pas de recherche en streaming" % cle)
            return pas_encore(type_, tmdb, saison, episode, titre, cle, info, dans_biblio)
        mode = ""
        if not dans_biblio and verif_local and S("choix_hors_biblio") != "false":
            # lot 4 (19/12/2026) : choix explicite, film ou ÉPISODE, avec qualité, taille et langue (media-demandes /api/options)
            choix = choisir_option(type_, tmdb, saison, episode, titre, annee)
            if choix is None:                                   # Retour, ou action déjà faite (téléchargement, état affiché)
                return echec_resolution()
            if choix == "ancien":                               # station muette : ancienne boîte à deux choix
                if not info.get("connu"):
                    nom_aff = "%s%s" % (titre or "?", " (%s)" % annee if annee else "")
                    rep = xbmcgui.Dialog().select(nom_aff, ["\u25b6  " + L(30120), "\u2b07  " + L(30121)], preselect=0)
                    if rep < 0:
                        return echec_resolution()
                    if rep == 1:
                        xbmc.executebuiltin("RunScript(script.demande.media,type=%s,tmdb_id=%s)" % ("movie" if type_ == "movie" else "tv", tmdb))
                        return echec_resolution()
            else:
                mode = choix
            if type_ != "movie" and not info.get("connu") and S("choix_episode") != "false" and not (saison and episode):
                choix_ep = choisir_episode(tmdb, saison, episode, titre)
                if not choix_ep:
                    return echec_resolution()
                saison, episode = choix_ep
                cle = cle_titre(type_, tmdb, saison, episode)
        if dans_biblio:
            notifier(L(30100), 6000)
            log("niveau 3 : fichier inaccessible (%s), aucun autre fichier : streaming" % ancien.split("/")[-1])
        alerte_cpl()
        titre_aff = titre or (local or {}).get("title") or info.get("titre") or ""
        dp = xbmcgui.DialogProgress()
        dp.create(NOM, L(30101) + ("\n" + titre_aff if titre_aff else ""))
        delai = int(S("delai") or 150)

        def progression(t):
            dp.update(min(95, int(100 * t / delai)), L(30101) + ("\n" + titre_aff if titre_aff else ""))
            return not dp.iscanceled()

        try:
            d = appeler_service(type_, tmdb, saison, episode, titre, annee, delai, progression, mode)  # niveau 3
        except Echec as ex:
            dp.close()
            log("pas de flux : %s" % ex)
            if ex.code == -2:                # annulé par l'utilisateur
                return echec_resolution()
            if ex.code != 404:
                notifier(str(ex)[:120], 7000, True)
            return pas_encore(type_, tmdb, saison, episode, titre_aff, cle, info, dans_biblio)   # niveau 4
        dp.close()
        effacer_echec(cle)
        d["titre"] = titre_aff or d.get("titre")
        FENETRE.setProperty(PROP_ACTIF, json.dumps({"type": type_, "tmdb": tmdb, "s": saison, "e": episode, "titre": d["titre"],
                                                    "annee": annee or d.get("annee"), "dans_biblio": dans_biblio or bool(info.get("connu")),
                                                    "t": time.time()}))
        log("streaming : %s [%s, %s]" % (d.get("release"), d.get("indexeur"), d.get("langue")))
        return reussite(listitem_flux(d, type_, tmdb, saison, episode, d["titre"], annee))
    finally:
        FENETRE.clearProperty(PROP_EN_COURS)


def configurer(actif):
    """Branche (ou débranche) le lecteur « Streaming AllDebrid » comme lecteur par défaut de TMDb Helper (via l'API de réglages de Kodi :
    pas d'édition de fichier pendant que Kodi tourne).
    V1-03 (18/12/2026) : « Demander » n'est plus un lecteur TMDb Helper (il passait par dummy.mp4 : bascules HDMI, boucles). Débrancher
    vide donc le lecteur par défaut : TMDb Helper lit alors le fichier local (« Lire les fichiers locaux » = automatique) ou propose
    sa liste ; « Demander » reste proposé par les boîtes de cet add-on (« Ajouter à ma médiathèque », « Demander ce titre ? »), par RunScript,
    sans dummy."""
    import xbmcaddon
    t = xbmcaddon.Addon("plugin.video.themoviedb.helper")
    if actif:
        t.setSetting("default_player_movies", "stream_alldebrid.json play_movie")
        t.setSetting("default_player_episodes", "stream_alldebrid.json play_episode")
    else:
        t.setSetting("default_player_movies", "")
        t.setSetting("default_player_episodes", "")
    log("TMDb Helper : lecteur par défaut = %s" % ("stream_alldebrid.json" if actif else "(aucun)"))


def main():
    action = P.get("action") or ("play" if P.get("tmdb") else "secours")      # sans paramètre (ouverture de l'add-on) : hub « Mode secours »
    if action == "secours":
        return secours.hub(HANDLE, P)
    if action == "secours_lire":
        return secours.lire_hub(HANDLE, P)
    if action == "secours_fiche":                                              # bouton Lecture de la fiche (patch SECOURS du skin)
        return secours.lire_fiche(P.get("dbtype", ""), P.get("dbid", "0"))
    if action == "secours_etat":
        return secours.etat()
    if action == "secours_sync":
        notifier("Liste de secours : %s" % {"jour": "déjà à jour", "neuf": "mise à jour", "absent": "pas encore publiée", "erreur": "erreur (PC éteint ?)"}[secours.synchroniser(P.get("force") == "1")], 4000)
        return
    if action == "secours_test":                                               # essai : « PC injoignable » simulé 30 min (adresse inaccessible) ; sans « hote » : retour au normal
        if P.get("hote"):
            FENETRE.setProperty(secours.PROP_TEST, "%d|%s" % (time.time(), P["hote"]))
        else:
            FENETRE.clearProperty(secours.PROP_TEST)
        secours.pc_joignable(True)
        return log("secours : essai %s" % ("PC simulé injoignable (%s)" % P["hote"] if P.get("hote") else "terminé (mode normal)"))
    if action in ("configurer", "retablir"):
        return configurer(action == "configurer")
    if action == "play":
        t = "movie" if P.get("type", "movie") == "movie" else "episode"
        return jouer(t, P.get("tmdb", ""), P.get("season") or 0, P.get("episode") or 0, P.get("title", ""),
                     int(P.get("year") or 0) if (P.get("year") or "0").isdigit() else 0, True)
    if action == "play_file":
        if secours.actif() and secours.en_chemin_pc(P.get("file", "")) and secours.pc_injoignable():   # échec d'ouverture d'un fichier du PC éteint
            ident = secours.fiche_par_fichier(P.get("file", ""))
            if ident:
                return secours.lire_fiche(ident[0], ident[1], HANDLE) or echec_resolution()
        info = biblio_par_fichier(P.get("file", ""))
        if not info:
            notifier("Fichier absent de la bibliothèque", 5000, True)
            return echec_resolution()
        return jouer(info["type"], info["tmdb"], info["season"], info["episode"], info["title"], info.get("year") or 0, False, P.get("file", ""))
    echec_resolution()


main()
