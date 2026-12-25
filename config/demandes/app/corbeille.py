# -*- coding: utf-8 -*-
"""corbeille : délai de la corbeille de la médiathèque, lu à UN SEUL endroit (pwa-suite-20261224, 25/12/2026).
Corbeille des fichiers supprimés ou remplacés : 14 jours depuis le 25/12/2026 (accord de jmorin ; 30 jours avant). Un fichier mis en
corbeille avant ce jour est purgé 14 jours après sa mise en corbeille : toute date « tu peux revenir jusqu'au… » se calcule avec ce délai
et ne promet jamais plus. Ne concerne PAS la corbeille des doublons du disque Trident (autre réglage, 30 jours)."""
JOURS = 14


def phrase():
    """« 14 jours », pour les textes de la page."""
    return "%d jours" % JOURS
