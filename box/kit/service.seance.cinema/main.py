# -*- coding: utf-8 -*-
"""Plugin de service.seance.cinema : rangée / bouton « Séance de la semaine » de l'accueil.

plugin://service.seance.cinema/                       liste : « ▶ Lancer la séance » puis chaque bande-annonce (rangée de l'accueil)
plugin://service.seance.cinema/?action=jouer[&depuis=N]   joue la séance (ouverture + bandes-annonces), sans film (bouton de l'accueil :
                                                          RunPlugin(plugin://service.seance.cinema/?action=jouer))
plugin://service.seance.cinema/?action=demos         « Démos Dolby / DTS » : collection de bandes-démo jouables (copie locale d'abord)
plugin://service.seance.cinema/?action=film&movieid=N séance AUTOMATIQUE au départ d'un film (agent box, 19/12) : si la séance est due, une seule
                                                          liste [ouverture, bandes-annonces, intro, film] ; sinon le film directement (≤ 2 s)
plugin://service.seance.cinema/?action=rejouer        la séance repassera avant le prochain film (réglage « Rejouer la séance »)
plugin://service.seance.cinema/?action=liste_ajouter&i=N | prevenir&i=N   menu contextuel d'une bande-annonce (API de media-demandes)"""
import os
import sys
import urllib.parse

import xbmc
import xbmcgui
import xbmcvfs
import xbmcplugin

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))
import seance_commun as C          # noqa: E402
import seance_liste as S          # noqa: E402

BASE = sys.argv[0]
ICONE = "special://home/addons/service.seance.cinema/icon.png"   # 19/12 : art explicite -> plus de recherche de DefaultFolder.png / DefaultVideo.png (bruit de kodi.log)


def habiller(li, **art):
    a = {"icon": ICONE, "thumb": ICONE}
    a.update({k: v for k, v in art.items() if v})
    li.setArt(a)
    return li


HANDLE = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].lstrip("-").isdigit() else -1
Q = {k: v[0] for k, v in urllib.parse.parse_qs(sys.argv[2][1:] if len(sys.argv) > 2 else "").items()}


def url(**kw):
    return BASE + "?" + urllib.parse.urlencode(kw)


def manifeste():
    m = C.rafraichir_manifeste(delai=4) or C.manifeste_cache()
    return m


def liste():
    m = manifeste()
    bandes = C.bandes(m)
    xbmcplugin.setContent(HANDLE, "videos")
    if not bandes:
        li = xbmcgui.ListItem(label="Pas encore de séance cette semaine")
        li.getVideoInfoTag().setPlot("La séance est composée chaque mercredi matin sur la station.")
        habiller(li)
        xbmcplugin.addDirectoryItem(HANDLE, url(action="rien"), li, False)
        return xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=False)
    li = xbmcgui.ListItem(label="▶ %s (%d)" % (C.NOM, len(bandes)), offscreen=True)
    tag = li.getVideoInfoTag()
    tag.setTitle(C.NOM)
    tag.setPlot("Semaine %s · %d bandes-annonces, dont %d en 4K.\n%s" % (m.get("semaine"), len(bandes), m.get("nb_4k") or 0,
                                                                         "\n".join("• %s — %s" % (x["titre"], x.get("evenement", "")) for x in bandes)))
    habiller(li, fanart=bandes[0].get("fond"), thumb=bandes[0].get("affiche"), poster=bandes[0].get("affiche"))
    xbmcplugin.addDirectoryItem(HANDLE, url(action="jouer"), li, False)
    dm = xbmcgui.ListItem(label="Démos Dolby / DTS (%d)" % len((m or {}).get("demos") or []))
    dm.getVideoInfoTag().setPlot("Bandes-démo pour tester le son et l'image (Atmos, DTS:X, Dolby Vision).")
    habiller(dm)
    xbmcplugin.addDirectoryItem(HANDLE, url(action="demos"), dm, True)
    for i, x in enumerate(bandes):
        it = C.element(x, i + 1, len(bandes))
        it.setLabel("%s  [%s · %s]" % (x.get("titre"), x.get("resolution") or "?", x.get("version") or ""))
        it.setProperty("IsPlayable", "true")
        it.addContextMenuItems([("+ Ma liste", "RunPlugin(%s)" % url(action="liste_ajouter", i=i)),
                                ("Me prévenir à la sortie", "RunPlugin(%s)" % url(action="prevenir", i=i)),
                                ("Lancer la séance à partir d'ici", "RunPlugin(%s)" % url(action="jouer", depuis=i))])
        xbmcplugin.addDirectoryItem(HANDLE, x["chemin_smb"], it, False)
    xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=False)


def demos():
    """« Démos Dolby / DTS » : la collection de bandes-démo (copie locale de la box d'abord, sinon Samba), sans fiche de bibliothèque."""
    m = manifeste()
    xbmcplugin.setContent(HANDLE, "videos")
    clips = (m or {}).get("demos") or []
    if not clips:
        li = habiller(xbmcgui.ListItem(label="Aucune démo déposée (dossier seance/clips/demos de la station)"))
        xbmcplugin.addDirectoryItem(HANDLE, url(action="rien"), li, False)
        return xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=False)
    for x in sorted(clips, key=lambda x: (x.get("marque") or "", x.get("titre") or "")):
        chemin = C.chemin_clip(x)
        son = " · ".join(sorted({"Atmos" if x.get("atmos") else "", "DTS:X" if x.get("dtsx") else ""} - {""})) or \
            "/".join(p.get("codec", "") for p in x.get("pistes_audio") or [])
        li = xbmcgui.ListItem(label="%s  [%s %s · %s]" % (x.get("titre"), x.get("resolution") or "", "" if x.get("hdr") == "SDR" else x.get("hdr") or "", son),
                              path=chemin, offscreen=True)
        tag = li.getVideoInfoTag()
        tag.setTitle(x.get("titre") or "")
        tag.setMediaType("video")
        tag.setDuration(int(x.get("duree_s") or 0))
        tag.setPlot("%s · %s · %s\nPistes : %s\nSource : %s%s" % (x.get("marque"), x.get("resolution"), x.get("hdr"),
                    ", ".join("%s %s %sc" % (p.get("codec"), p.get("profil") or "", p.get("canaux") or "?") for p in x.get("pistes_audio") or []),
                    "copie locale" if C.est_local(chemin) else "station (Samba)", ("\nIntro : " + ", ".join(x["roles"])) if x.get("roles") else ""))
        li.setProperty("IsPlayable", "true")
        li.setProperty("seance.cinema", "1")
        li.setContentLookup(False)
        habiller(li)
        xbmcplugin.addDirectoryItem(HANDLE, chemin, li, False)
    xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=False)


def jouer(depuis=0):
    m = manifeste()
    bandes = C.bandes(m)[depuis:]
    if not bandes or not C.station_joignable(m, 1.5):
        return C.notifier("Séance indisponible (station injoignable ou pas encore composée)")
    pl, n, _ = S.composer(m, bandes, C.reglage_bool("ouverture", True) and depuis == 0, False, None)
    w = xbmcgui.Window(10000)
    w.setProperty(C.PROP + "Mode", "libre")
    w.setProperty(C.PROP + "N", str(n))
    xbmc.Player().play(pl)


def film(mid, eid=0):
    """Départ d'un film (ou, eid > 0, d'un ÉPISODE lancé à la main depuis sa fiche) par le bouton Lecture ou une rangée maison : rien n'a
    commencé avant la séance. Épisode : seulement si le réglage « Séance avant » vaut « films et séries » ; jamais sur une reprise ; l'enchaînement
    d'Up Next ne passe pas par ici ; la séance reste unique pour la semaine (état partagé avec les films)."""
    import json, time
    t0 = time.time()
    cle = {"episodeid": eid} if eid else {"movieid": mid}

    def direct(reprise=False):
        C.rpc("Player.Open", {"item": cle, "options": {"resume": bool(reprise)}})

    xbmc.executebuiltin("Dialog.Close(all,true)")
    if eid:
        det = (C.rpc("VideoLibrary.GetEpisodeDetails", {"episodeid": eid, "properties": ["file", "resume", "title", "showtitle"]}) or {}).get("episodedetails") or {}
        if det:
            det["title"] = "%s : %s" % (det.get("showtitle", ""), det.get("title", ""))
    else:
        det = (C.rpc("VideoLibrary.GetMovieDetails", {"movieid": mid, "properties": ["file", "resume", "title"]}) or {}).get("moviedetails") or {}
    if not det:
        return C.notifier("Titre introuvable")
    if (det.get("resume") or {}).get("position", 0) > 0:
        return direct(True)                                  # reprise : jamais de séance
    if eid and C.reglage_int("portee", 1) != 1:
        return direct()                                      # réglage « films » seulement
    m = C.manifeste_cache()
    due = bool(not C.profil_enfants() and C.reglage_bool("actif", True) and m and C.periode_ok(m) and not C.deja_vue(m) and C.bandes(m))
    if not due or not C.station_joignable(m, 1.5):
        C.log("film direct (séance non due ou station injoignable, %.2f s)" % (time.time() - t0))
        return direct()
    bandes = [x for x in C.bandes(m, max(1, min(6, C.reglage_int("nombre", 4)))) if time.time() - t0 < 2.0 and xbmcvfs.exists(x["chemin_smb"])]
    if not bandes:
        return direct()
    f = {"movieid": mid, "file": det.get("file", ""), "titre": det.get("title", "")}
    if eid:
        f = {"movieid": 0, "episodeid": eid, "file": det.get("file", ""), "titre": det.get("title", "")}
    pl, n, desc = S.composer(m, bandes, C.reglage_bool("ouverture", True), C.reglage_bool("intro", True), f, True)
    if not n:
        return direct()
    C.marquer_vue(m)
    w = xbmcgui.Window(10000)
    w.setProperty(C.PROP + "Mode", "film")
    w.setProperty(C.PROP + "N", str(n))
    w.setProperty(C.PROP + "Film", json.dumps(f))
    w.setProperty(C.PROP + "Desc", json.dumps(desc))
    w.clearProperty("seance.due")
    w.clearProperty("seance.due.serie")
    C.log("séance au départ de « %s » : %d élément(s) avant le film (décision %.2f s)" % (f["titre"], n, time.time() - t0))
    xbmc.Player().play(pl)
    xbmc.executebuiltin("ActivateWindow(fullscreenvideo)")


def action_titre(fn):
    m = C.manifeste_cache()
    try:
        x = C.bandes(m)[int(Q.get("i", "-1"))]
    except (ValueError, IndexError, TypeError):
        return C.notifier("Titre introuvable")
    ok, msg = fn(x)
    C.notifier(msg[:120])


a = Q.get("action", "")
if a == "film":
    film(int(Q.get("movieid", "0") or 0))
elif a == "episode":
    film(0, int(Q.get("episodeid", "0") or 0))
elif a == "jouer":
    jouer(int(Q.get("depuis", "0") or 0))
elif a == "rejouer":
    C.rejouer()
    C.notifier("La séance repassera avant le prochain film")
elif a == "liste_ajouter":
    action_titre(C.ajouter_a_liste)
elif a == "prevenir":
    action_titre(C.prevenir)
elif a == "demos":
    demos()
elif a == "rien":
    pass
else:
    liste()
