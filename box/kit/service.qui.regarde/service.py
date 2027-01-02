# -*- coding: utf-8 -*-
"""service.qui.regarde : « Qui regarde ? » sur la box (profils-box-20261224, demande du 24/12/2026).

Ce que fait le service (aucun travail pendant une lecture hors d'une requête de 2 s toutes les 5 min) :
- tient à jour sur la fenêtre d'accueil (Window(Home), id 10000) les propriétés QuiRegarde.Id / Nom / Initiale / Teinte /
  TexteInitiale / Enfant / Etat / Photo, que l'habillage peut afficher (« qui regarde » discret dans l'en-tête) ; relu toutes les 60 s
  hors lecture, toutes les 5 min pendant une lecture ou l'économiseur, et tout de suite au réveil, au début et à la fin d'une
  lecture (la page « Mes demandes » peut avoir changé de profil : « Lire sur la TV » depuis le téléphone, par exemple) ;
- ouvre la petite fenêtre de lui-même au démarrage de Kodi et à la sortie de veille / de l'économiseur SEULEMENT si la station
  dit que personne n'a choisi depuis longtemps (retour_auto, ou aucun choix jamais fait), sur l'accueil, sans lecture (pause
  comprise), sans autre dialogue ouvert, au plus une fois par 30 min ; réglage « Proposer au réveil » pour le couper ;
- station injoignable : rien à l'écran, le dernier profil connu reste affiché (QuiRegarde.Etat = « ancien »), une ligne
  d'information au journal, nouvel essai 5 min plus tard.
Jamais : changement de profil Kodi, jeton, adresse ou réponse de la station dans le journal."""
import os
import sys
import threading
import time

import xbmc
import xbmcaddon

DOSSIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(DOSSIER, "resources", "lib"))
import quiregarde as Q    # noqa: E402

ADDON = xbmcaddon.Addon()
PERIODE_S = 60
PERIODE_LENTE_S = 300       # lecture en cours, économiseur
ATTENTE_DEMARRAGE_S = 8     # laisser l'accueil s'afficher et le réseau se lever (autostart.sh attend déjà le réseau)
ATTENTE_REVEIL_S = 3
ACCUEIL_MAX_S = 60
OUVERTURE = ("demarrage", "reveil")


class Moniteur(xbmc.Monitor):
    def __init__(self):
        super().__init__()
        self.evenement = None
        self.reveil = threading.Event()

    def signaler(self, ev):
        if self.evenement not in OUVERTURE:     # un réveil n'est pas écrasé par un simple rafraîchissement
            self.evenement = ev
        self.reveil.set()

    def onNotification(self, sender, method, data):
        if method == "System.OnWake":
            self.signaler("reveil")
        elif method in ("Player.OnAVStart", "Player.OnStop"):
            self.signaler("rafraichir")

    def onScreensaverDeactivated(self):
        self.signaler("reveil")

    def onDPMSDeactivated(self):
        self.signaler("reveil")


def reglage_bool(cle, defaut=True):
    try:
        v = xbmcaddon.Addon().getSetting(cle)
        return defaut if v == "" else v == "true"
    except Exception:
        return defaut


def lecture():
    try:
        return xbmc.Player().isPlaying()     # vrai aussi en pause
    except Exception:
        return True                          # dans le doute : pas de fenêtre


def ecran_libre():
    """Accueil affiché, aucun dialogue, pas d'économiseur : seul cas où la fenêtre peut s'ouvrir d'elle-même."""
    return (xbmc.getCondVisibility("Window.IsActive(home)")
            and not xbmc.getCondVisibility("System.HasActiveModalDialog | System.ScreenSaverActive | Window.IsActive(fullscreenvideo)"))


def tour(mon, ev, derniere_auto):
    """Une relecture de la station (+ ouverture éventuelle). -> nouvelle date de dernière ouverture automatique."""
    if Q.station_muette() and ev not in OUVERTURE:
        return derniere_auto
    if ev in OUVERTURE:
        Q.reveiller()           # un réveil mérite un essai même si la station était muette
    base = Q.adresse()
    if not base:
        return derniere_auto
    etat, code = Q.lire(base)
    from fenetre import poser_proprietes   # import tardif : fenetre importe xbmcgui (présent dans Kodi)
    if etat is not None:
        Q.garder(etat)
        if not lecture():
            Q.copier_photos(base, etat)
        poser_proprietes(etat)
    else:
        d = Q.dernier()
        if d is not None:
            poser_proprietes(d, joignable=False)
    if ev in OUVERTURE:
        ok, raison = Q.faut_ouvrir(etat, time.time(), derniere_auto, lecture(), reglage_bool("auto"))
        if ok and not ecran_libre():
            ok, raison = False, "écran occupé (pas sur l'accueil, dialogue ou économiseur)"
        if ok:
            Q.log("fenêtre proposée (%s, %s)" % (ev, raison))
            xbmc.executebuiltin("RunScript(%s,auto)" % Q.ADDON_ID)
            return time.time()
        Q.log("pas de fenêtre au %s : %s" % ("démarrage" if ev == "demarrage" else "réveil", raison), xbmc.LOGDEBUG)
    return derniere_auto


def main():
    mon = Moniteur()
    Q.log("service démarré")
    if mon.waitForAbort(ATTENTE_DEMARRAGE_S):
        return
    for _ in range(ACCUEIL_MAX_S):            # démarrage : attendre que l'accueil soit affiché (écran de démarrage, mise à jour…)
        if xbmc.getCondVisibility("Window.IsActive(home)") or mon.waitForAbort(1):
            break
    ev, derniere_auto, prochain = "demarrage", 0.0, 0.0
    while not mon.abortRequested():
        if ev is not None or time.time() >= prochain:
            try:
                if ev == "reveil" and mon.waitForAbort(ATTENTE_REVEIL_S):
                    break
                derniere_auto = tour(mon, ev, derniere_auto)
            except Exception as e:              # filet : le service ne s'arrête jamais sur une erreur
                Q.log("tour : %s" % type(e).__name__, xbmc.LOGWARNING)
            lent = lecture() or xbmc.getCondVisibility("System.ScreenSaverActive")
            prochain = time.time() + (PERIODE_LENTE_S if lent else PERIODE_S)
            ev = None
        if mon.waitForAbort(1):
            break
        if mon.reveil.is_set():
            mon.reveil.clear()
            ev, mon.evenement = mon.evenement, None
    Q.log("service arrêté")


if __name__ == "__main__":
    main()
