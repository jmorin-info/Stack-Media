# -*- coding: utf-8 -*-
"""Fenêtre « Infos techniques » (WindowXMLDialog). Un fil de rafraîchissement n'existe que fenêtre ouverte (1 passe / 2 s) ; Retour ferme."""
import threading

import xbmc
import xbmcgui

import collecte

ACTIONS_FERMER = (xbmcgui.ACTION_PREVIOUS_MENU, xbmcgui.ACTION_NAV_BACK, 10, 92)
CARTES = ("fichier", "video", "audio", "soustitres", "hdmi", "lecture", "box", "lumiere", "sons", "lumiere_dispo")
ACTIONS_BASCULER = (7, 1, 2, 100)     # OK (ACTION_SELECT_ITEM), gauche, droite, clic : page « Lumière et sons » <-> page principale
PERIODE = 2.0


class Fenetre(xbmcgui.WindowXMLDialog):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._arret = threading.Event()
        self._fil = None
        self._derniere = {}
        self.page = 0

    def onInit(self):
        self._arret.clear()
        self._fil = threading.Thread(target=self._boucle, name="infos-techniques", daemon=True)
        self._fil.start()

    def onAction(self, action):
        if action.getId() in ACTIONS_FERMER:
            self.close()
        elif action.getId() in ACTIONS_BASCULER and self._derniere.get("lumiere_dispo"):    # rien à basculer tant que la station n'a rien calculé
            self.page = 1 - self.page
            self.setProperty("it.page", "2" if self.page else "1")

    def onClose(self):
        self._arret.set()

    def _boucle(self):
        coll = collecte.Collecteur()
        mon = xbmc.Monitor()
        while not self._arret.is_set() and not mon.abortRequested():
            try:
                if not xbmc.Player().isPlayingVideo():
                    self.close()
                    return
                cartes = coll.passe()
                if not cartes.get("lumiere_dispo") and self.page:      # le calcul a disparu : retour à la page principale
                    self.page = 0
                    self.setProperty("it.page", "1")
                for cle in CARTES:
                    t = cartes.get(cle, "")
                    if self._derniere.get(cle) != t:
                        self._derniere[cle] = t
                        self.setProperty("it." + cle, t)
            except Exception as e:  # une erreur de lecture ne ferme jamais le panneau
                xbmc.log("[script.infos.techniques] passe : %r" % (e,), xbmc.LOGWARNING)
            if mon.waitForAbort(PERIODE) or self._arret.wait(0):
                return

    def fermer_fil(self):
        self._arret.set()
        if self._fil:
            self._fil.join(3)


def ouvrir(chemin_addon):
    w = Fenetre("script-infos-techniques.xml", chemin_addon, "default", "1080i")
    w.doModal()
    w.fermer_fil()
    del w
