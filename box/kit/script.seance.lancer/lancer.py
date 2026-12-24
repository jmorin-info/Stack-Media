# -*- coding: utf-8 -*-
"""Appel figé : lance la séance de la semaine, comme l'entrée de l'accueil. Aucun argument n'est lu."""
import xbmc
xbmc.executebuiltin("RunPlugin(plugin://service.seance.cinema/?action=jouer)")
