# -*- coding: utf-8 -*-
"""Petite fenêtre « Qui regarde ? » (WindowXMLDialog, script-qui-regarde.xml) et déroulé complet d'une ouverture.

- Liste des profils reçus de la station : pastille (photo du profil, sinon initiale sur la teinte), nom, « Profil enfant » s'il y a lieu, coche sur le profil
  actif ; focus sur le profil actif à l'arrivée. Haut / bas pour aller d'un profil à l'autre, OK = choisi (une seule pression),
  Retour = fermer.
- Ouverture automatique (mode « auto ») : compte à rebours en bas ; sans réponse, ou Retour, la fenêtre se ferme sur le profil
  en vigueur (celui que donne la station : le profil principal, par la règle par défaut) ; ce choix par défaut est noté par la station avec
  par = « box-auto ». Toute touche arrête le compte à rebours (quelqu'un est là).
- Ouverture à la demande : pas de compte à rebours ; fermeture d'elle-même après 2 min sans touche.
- Station injoignable : aucune fenêtre d'erreur ; une notification brève seulement si quelqu'un a demandé la fenêtre."""
import threading
import time

import xbmc
import xbmcaddon
import xbmcgui

import quiregarde as Q

LISTE = 100
FOND, PANNEAU, TITRE, SOUS_TITRE, PIED = 200, 201, 202, 203, 204
A_BACK, A_PREVIOUS_MENU, A_NAV_BACK = 92, 10, 92
ACTIONS_FERMER = (A_BACK, A_PREVIOUS_MENU, xbmcgui.ACTION_NAV_BACK, xbmcgui.ACTION_PREVIOUS_MENU)
LIGNE_H = 96
LARGEUR = 720
HAUT_PANNEAU = 40 + 48 + 10 + 40 + 26      # marge, titre, écart, sous-titre, écart avant la liste
BAS_PANNEAU = 24 + 34 + 34                 # écart, pied, marge
MANUEL_MAX_S = 120
VERROU = "QuiRegarde.Ouvert"
VERROU_S = 180


def accueil():
    return xbmcgui.Window(10000)


def poser_proprietes(etat, joignable=True):
    w = accueil()
    for k, v in Q.proprietes(etat, joignable).items():
        w.setProperty("QuiRegarde." + k, v)


def notifier(texte, ms=2500):
    try:
        icone = xbmcaddon.Addon(Q.ADDON_ID).getAddonInfo("icon")
    except Exception:
        icone = xbmcgui.NOTIFICATION_INFO
    xbmcgui.Dialog().notification("Qui regarde ?", texte, icone, ms, False)


class Fenetre(xbmcgui.WindowXMLDialog):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.etat = None
        self.auto = False
        self.delai = 20
        self.choix = None          # identifiant choisi (OK)
        self.expire = False        # compte à rebours arrivé à 0
        self.retour = False        # Retour pressé
        self._touche = threading.Event()
        self._fin = threading.Event()
        self._fil = None

    # appelée avant doModal()
    def preparer(self, etat, auto=False, delai=20):
        self.etat, self.auto, self.delai = etat, auto, max(5, int(delai or 20))

    def onInit(self):
        e = self.etat
        n = len(e["profils"])
        items, actif = [], 0
        for i, p in enumerate(e["profils"]):
            li = xbmcgui.ListItem(p["nom"])
            li.setProperty("id", p["id"])
            li.setProperty("initiale", Q.initiale(p["nom"]))
            li.setProperty("teinte", Q.couleur_kodi(p["teinte"]))
            li.setProperty("texte_initiale", Q.couleur_initiale(p["teinte"]))
            li.setProperty("photo", Q.photo_locale(p))
            li.setProperty("enfant", "1" if p["enfant"] else "")
            li.setProperty("actif", "1" if p["id"] == e["profil"] else "")
            if p["id"] == e["profil"]:
                actif = i
            items.append(li)
        self._geometrie(n)
        self.setProperty("qr.sous_titre", "Sur la TV en ce moment : %s" % e["nom"])
        self.setProperty("qr.pied", "OK : choisir  ·  Retour : fermer")
        lst = self.getControl(LISTE)
        lst.reset()
        lst.addItems(items)
        lst.selectItem(actif)
        self.setFocusId(LISTE)
        self._fil = threading.Thread(target=self._compte, name="qui-regarde", daemon=True)
        self._fil.start()

    def _geometrie(self, n):
        """Panneau à la taille de la liste, centré à l'écran (1920 x 1080)."""
        h = HAUT_PANNEAU + n * LIGNE_H + BAS_PANNEAU
        top = max(40, (1080 - h) // 2)
        left = (1920 - LARGEUR) // 2
        try:
            p = self.getControl(PANNEAU)
            p.setPosition(left, top)
            p.setHeight(h)
            self.getControl(TITRE).setPosition(left + 48, top + 40)
            self.getControl(SOUS_TITRE).setPosition(left + 48, top + 40 + 48 + 10)
            lst = self.getControl(LISTE)
            lst.setPosition(left + 48, top + HAUT_PANNEAU)
            lst.setHeight(n * LIGNE_H)
            self.getControl(PIED).setPosition(left + 48, top + HAUT_PANNEAU + n * LIGNE_H + 24)
        except Exception as e:      # géométrie par défaut du XML (8 lignes) : jamais bloquant
            Q.log("géométrie : %s" % type(e).__name__, xbmc.LOGDEBUG)

    def _compte(self):
        """Compte à rebours (mode auto) ou fermeture après 2 min sans touche (mode manuel)."""
        reste = self.delai if self.auto else MANUEL_MAX_S
        mon = xbmc.Monitor()
        while reste > 0 and not self._fin.is_set():
            if self.auto and not self._touche.is_set():
                self.setProperty("qr.pied", "Sans réponse : %s dans %d s" % (self.etat["nom"], reste))
            if self._touche.is_set():
                self._touche.clear()
                if self.auto:       # quelqu'un est là : plus de compte à rebours, la fenêtre attend 2 min comme à la demande
                    self.auto = False
                    self.setProperty("qr.pied", "OK : choisir  ·  Retour : fermer")
                reste = MANUEL_MAX_S
            if mon.waitForAbort(1):
                break
            reste -= 1
        if not self._fin.is_set():
            self.expire = True
            self.close()

    def onAction(self, action):
        a = action.getId()
        if a in ACTIONS_FERMER:
            self.retour = True
            self.fermer()
            return
        self._touche.set()

    def onClick(self, cid):
        if cid == LISTE:
            try:
                self.choix = self.getControl(LISTE).getSelectedItem().getProperty("id") or None
            except Exception:
                self.choix = None
            self.fermer()

    def fermer(self):
        self._fin.set()
        self.close()

    def onClose(self):
        self._fin.set()


def _verrou_pris():
    w = accueil()
    try:
        t = float(w.getProperty(VERROU) or 0)
    except ValueError:
        t = 0
    if time.time() - t < VERROU_S:
        return True
    w.setProperty(VERROU, str(time.time()))
    return False


def _verrou_rendre():
    accueil().clearProperty(VERROU)


def _delai_auto():
    try:
        return int(xbmcaddon.Addon(Q.ADDON_ID).getSetting("delai_auto") or 20)
    except Exception:
        return 20


def ouvrir(chemin_addon, auto=False):
    """Déroulé complet : lecture de la station, fenêtre, envoi du choix, confirmation. Jamais d'exception."""
    if _verrou_pris():
        return
    try:
        _ouvrir(chemin_addon, auto)
    except Exception as e:
        Q.log("ouverture : %s" % type(e).__name__, xbmc.LOGWARNING)
    finally:
        _verrou_rendre()


def _ouvrir(chemin_addon, auto):
    base = Q.adresse()
    if not base:
        if not auto:
            notifier("Adresse de la station inconnue (réglages de « Mes demandes »)", 4000)
        return
    if not auto:
        Q.reveiller()
    etat, code = Q.lire(base)
    if etat is None:
        if not auto:
            d = Q.dernier()
            notifier("Station injoignable : %s reste choisi" % d["nom"] if d else "Station injoignable : profil inchangé", 3500)
        return
    Q.garder(etat)
    Q.copier_photos(base, etat)
    poser_proprietes(etat)
    if auto:   # la situation a pu changer pendant la requête : on revérifie lecture et règle
        ok, raison = Q.faut_ouvrir(etat, time.time(), 0, xbmc.Player().isPlaying())
        if not ok:
            Q.log("fenêtre non ouverte : %s" % raison)
            return
    w = Fenetre("script-qui-regarde.xml", chemin_addon, "default", "1080i")
    w.preparer(etat, auto=auto, delai=_delai_auto())
    w.doModal()
    choix, expire, retour = w.choix, w.expire, w.retour
    del w
    if choix:
        ok, etat2, code, message = Q.choisir(base, choix, Q.PAR_BOX)
        if ok:
            Q.garder(etat2)
            poser_proprietes(etat2)
            notifier(Q.bonjour(etat2["nom"]))
            Q.log("profil choisi à la télécommande")
        else:
            notifier(message, 3500)
            Q.log("choix non enregistré (code %d)" % code)
    elif auto and (expire or retour):
        ok, etat2, code, _ = Q.choisir(base, etat["profil"], Q.PAR_AUTO)   # personne n'a choisi : profil par défaut noté
        if ok:
            Q.garder(etat2)
            poser_proprietes(etat2)
        Q.log("fenêtre fermée sans choix : profil par défaut%s" % ("" if ok else " (non noté par la station)"))
