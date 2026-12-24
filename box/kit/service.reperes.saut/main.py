# -*- coding: utf-8 -*-
"""RunScript(service.reperes.saut,saut) : saut de repli sans repère = fin du chapitre s'il y en a, sinon +85 s (réglage).
RunScript(service.reperes.saut,suivant) (1.3.0, box-episodes-20261222) : « Épisode suivant » à la demande, depuis les touches
« suivant » de la télécommande (keymap zz-episode-suivant.xml) et le bouton ⏭ de l'OSD d'Arctic Fuse 3 (patch OSD-SUIVANT) :
- liste de lecture avec un élément après celui-ci (hors liste TMDb Helper) : élément suivant (Player.GoTo next) ;
- épisode de la médiathèque : épisode suivant d'après la bibliothèque (même règle que la fenêtre d'Up Next), lancé tout de suite
  (reprise s'il était entamé ; pistes choisies à la main reprises) ; pas de suite : notification qui dit pourquoi ;
- autre vidéo (film, fichier) : comportement natif de Kodi (PlayerControl(Next) : chapitre suivant ou élément suivant)."""
import os
import sys

import xbmc
import xbmcgui

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))
import saut as L        # noqa: E402
import suite as S       # noqa: E402


def saut():
    try:
        n = int(xbmc.getInfoLabel("Player.ChapterCount") or 0)
    except ValueError:
        n = 0
    xbmc.log("[service.reperes.saut] saut de repli demandé (chapitres : %d, repli %d s)" % (n, L.repli_s()), xbmc.LOGINFO)
    if n > 1:
        xbmc.executebuiltin("Action(ChapterOrBigStepForward)")
    else:
        p = xbmc.Player()
        p.seekTime(p.getTime() + L.repli_s())


def note(texte, ms=4000):
    xbmcgui.Dialog().notification("Épisode suivant", texte, xbmcgui.NOTIFICATION_INFO, ms, False)


def suivant():
    liste = S.liste_video()
    if liste["suivants"] and not liste["tmdbh_suivants"]:
        S.noter_choix_avant_suite()
        S.log("épisode suivant demandé : élément suivant de la liste de lecture")
        S.rpc("Player.GoTo", {"playerid": S._joueur(), "to": "next"})
        return
    fichier = xbmc.Player().getPlayingFile()
    item = L.lire_item()
    if not S.item_episode(item, fichier):
        xbmc.executebuiltin("PlayerControl(Next)")
        return
    cur, eps = S.episode_courant(item, fichier)
    if not cur:
        S.log("épisode suivant demandé : épisode hors médiathèque, comportement natif")
        xbmc.executebuiltin("PlayerControl(Next)")
        return
    etat, x = S.prochain(eps, cur)
    if etat == "ok":
        nxt = S.details(x["episodeid"]) or x
        S.noter_choix_avant_suite()
        num = S.sxe(nxt.get("season"), nxt.get("episode"))
        S.log("épisode suivant demandé : %s -> %s" % (S.sxe(cur.get("season"), cur.get("episode")), num))
        note(" · ".join(p for p in (num, nxt.get("title") or "") if p), 3000)
        S.rpc("Player.Open", {"item": {"episodeid": x["episodeid"]}, "options": {"resume": True}})
        return
    if etat == "ignorer":
        xbmc.executebuiltin("PlayerControl(Next)")
        return
    s = {}
    if etat == "fin" and not L.station_muette():
        s, _ = L.chercher_suite(L.identifiants(item, fichier), L.ident_bibliotheque(item), L.profil_enfants())
    texte = S.message_fin(etat, x if etat == "absent" else None, s)
    S.log("épisode suivant demandé : aucun (%s)" % texte)
    note(texte, 6000)


if xbmc.Player().isPlayingVideo():
    if len(sys.argv) > 1 and sys.argv[1] == "suivant":
        try:
            suivant()
        except Exception as e:
            xbmc.log("[service.reperes.saut] épisode suivant : %r" % (e,), xbmc.LOGWARNING)
    else:
        saut()
