# -*- coding: utf-8 -*-
"""Point d'entrée : RunScript(script.infos.techniques). Rien ne tourne tant que le panneau n'est pas ouvert."""
import os
import sys

import xbmc
import xbmcaddon
import xbmcgui

sys.path.insert(0, os.path.join(xbmcaddon.Addon().getAddonInfo("path"), "resources", "lib"))

if __name__ == "__main__":
    if not xbmc.Player().isPlayingVideo():
        xbmcgui.Dialog().notification("Infos techniques", "Aucune vidéo en lecture", xbmcgui.NOTIFICATION_INFO, 3000)
    else:
        import fenetre
        fenetre.ouvrir(xbmcaddon.Addon().getAddonInfo("path"))
