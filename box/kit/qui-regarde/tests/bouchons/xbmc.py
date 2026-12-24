# -*- coding: utf-8 -*-
"""Bouchon de xbmc (essais hors Kodi de service.qui.regarde). État réglable par les essais : ETAT."""
import time

LOGDEBUG, LOGINFO, LOGWARNING, LOGERROR = 0, 1, 2, 3
JOURNAL = []          # (niveau, message) : relu par les essais (aucun secret, aucune adresse)
TOUT = []             # tout le journal de la séance d'essais (jamais vidé)
BUILTINS = []
ETAT = {"lecture": False, "conditions": {"Window.IsActive(home)": True}, "abandon": False}


def log(m, niveau=LOGDEBUG):
    JOURNAL.append((niveau, m))
    TOUT.append((niveau, m))


def executebuiltin(c, attendre=False):
    BUILTINS.append(c)


def getCondVisibility(c):
    c = c.strip()
    if "|" in c:
        return any(getCondVisibility(x) for x in c.split("|"))
    return bool(ETAT["conditions"].get(c, False))


def getInfoLabel(c):
    return ""


class Player:
    def isPlaying(self):
        return ETAT["lecture"]

    def isPlayingVideo(self):
        return ETAT["lecture"]


class Monitor:
    def __init__(self):
        pass

    def abortRequested(self):
        return ETAT["abandon"]

    def waitForAbort(self, t=0):
        if t:
            time.sleep(min(t, ETAT.get("sommeil_max", 0.01)))
        return ETAT["abandon"]
