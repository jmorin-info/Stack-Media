# -*- coding: utf-8 -*-
"""Point d'entrée de la fenêtre « Qui regarde ? ».
RunScript(service.qui.regarde)        : à la demande (touche de la télécommande, menu de l'accueil) ; pas de compte à rebours.
RunScript(service.qui.regarde,auto)   : lancé par le service au démarrage / à la sortie de veille quand la station dit que
                                        personne n'a choisi depuis longtemps ; compte à rebours, puis profil par défaut."""
import os
import sys

import xbmcaddon

CHEMIN = xbmcaddon.Addon().getAddonInfo("path")
sys.path.insert(0, os.path.join(CHEMIN, "resources", "lib"))

if __name__ == "__main__":
    import fenetre
    fenetre.ouvrir(CHEMIN, auto=len(sys.argv) > 1 and sys.argv[1] == "auto")
