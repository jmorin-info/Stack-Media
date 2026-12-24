#!/usr/bin/env python3 -I
"""Code 0 si la box est AU REPOS : AUCUNE lecture en cours (Player.GetActivePlayers vide) ET écran au repos (économiseur actif ou 10 min sans appui) ;
1 sinon, 2 si la box ne répond pas (ou si la liste des lecteurs est illisible : dans le doute, pas au repos).
Garde avant tout `buildtemplate` SkinVariables ou `ReloadSkin` (analyse UI/UX n° 18 : jmorin ne doit pas voir « Skin Variables 50 % »).
Revue-pm I-3 : pendant un film regardé sans toucher la télécommande, `System.IdleTime(600)` devient vrai (le minuteur d'inactivité n'est remis à zéro que par un appui,
pas par la lecture) : la lecture est donc contrôlée À PART, d'abord. Lecture seule.
KODI_RPC_HOTE (« hôte:port ») ne sert qu'aux essais contre un faux Kodi."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc      # kodi_rpc : KODI_RPC_HOTE (faux Kodi) géré par la bibliothèque ; repli CPL si la box ne répond pas


def rpc(methode, params=None):
    return lc.kodi_rpc(methode, params, timeout=8)


try:
    joueurs = rpc("Player.GetActivePlayers")
    if not isinstance(joueurs, list):
        sys.exit(2)
    if joueurs:
        sys.exit(1)                      # une lecture est en cours : jamais « au repos », quel que soit le minuteur d'inactivité
    d = rpc("XBMC.GetInfoBooleans", {"booleans": ["System.ScreenSaverActive", "System.IdleTime(600)"]})
except Exception:
    sys.exit(2)
sys.exit(0 if any(d.values()) else 1)
