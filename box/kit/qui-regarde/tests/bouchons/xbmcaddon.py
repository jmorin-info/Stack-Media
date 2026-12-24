# -*- coding: utf-8 -*-
"""Bouchon de xbmcaddon : réglages par add-on dans REGLAGES, chemin de l'add-on dans CHEMIN."""
import os

CHEMIN = os.environ.get("QR_ADDON", "")
REGLAGES = {}


class Addon:
    def __init__(self, aid="service.qui.regarde"):
        self.aid = aid

    def getSetting(self, k):
        return REGLAGES.get(self.aid, {}).get(k, "")

    def getAddonInfo(self, k):
        return {"path": CHEMIN, "icon": os.path.join(CHEMIN, "icon.png"), "id": self.aid}.get(k, "")
