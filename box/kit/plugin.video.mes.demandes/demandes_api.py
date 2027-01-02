# -*- coding: utf-8 -*-
"""Appels au service interne media-demandes (jeton porteur dans les réglages, jamais dans le code)."""
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import xbmc
import xbmcaddon
import xbmcgui

ADDON = xbmcaddon.Addon("plugin.video.mes.demandes")


class Erreur(Exception):
    pass


ANNULE = {"annule": True}


def pool_smb():
    """Partage SMB du pool AllDebrid, déduit de l'adresse du service (réglage service_url), ou None si le réglage est illisible."""
    hote = urllib.parse.urlparse((ADDON.getSetting("service_url") or "").strip()).hostname
    return "smb://%s/media/" % hote if hote else None


def appeler_avec_attente(methode, chemin, corps=None, message="Envoi à la station…", nom="Mes demandes", delai=90):
    """appeler() avec un indicateur d'attente annulable (Retour). L'appel tourne dans un fil DÉMON : si on annule, Kodi n'attend plus,
    mais la station termine l'action déjà reçue. -> réponse du service, ou ANNULE."""
    res = {}

    def fil():
        try:
            res["r"] = appeler(methode, chemin, corps, delai)
        except Exception as e:                       # Erreur ou autre : renvoyée au fil principal
            res["e"] = e
    t = threading.Thread(target=fil, daemon=True)
    t.start()
    dlg, mon, debut = xbmcgui.DialogProgress(), xbmc.Monitor(), time.time()
    dlg.create(nom, message)
    try:
        while t.is_alive():
            if dlg.iscanceled() or mon.abortRequested():
                return ANNULE
            dlg.update(min(99, int((time.time() - debut) * 100 / delai)), message)
            mon.waitForAbort(0.2)
    finally:
        dlg.close()
    if "e" in res:
        raise res["e"] if isinstance(res["e"], Erreur) else Erreur(repr(res["e"]))
    return res.get("r", {})


CALME = "!System.HasActiveModalDialog + !Window.IsActive(busydialog) + !Window.IsActive(busydialognocancel) + !Container.IsUpdating"


def recharger(liste, attente=10):
    """Recharge la liste ouverte après une action, sans jamais croiser un rechargement de Kodi : deux à la fois le font planter
    (défaut trouvé et corrigé par Skolven dans Moonlight 4.12.1, shelves.Renew, GPL-2.0-or-later).
    liste : Container.FolderPath au moment de l'action. Rien n'est fait si on l'a quittée ou si une vidéo est là : Kodi relit la liste en y revenant."""
    mon, fin, calme = xbmc.Monitor(), time.time() + attente, 0
    while time.time() < fin:
        if not liste or not xbmc.getCondVisibility("Window.IsMedia + !Player.HasVideo") or xbmc.getInfoLabel("Container.FolderPath") != liste:
            return False
        calme = calme + 1 if xbmc.getCondVisibility(CALME) else 0
        if calme >= 3:                               # au repos depuis une demi-seconde
            xbmc.executebuiltin("Container.Refresh")
            return True
        if mon.waitForAbort(0.25):
            return False
    return False


def appeler(methode, chemin, corps=None, delai=90):
    base = (ADDON.getSetting("service_url") or "").strip().rstrip("/")
    jeton = (ADDON.getSetting("service_token") or "").strip()
    if not base or not jeton:
        raise Erreur("jeton du service non renseigné dans les réglages de l'add-on")
    req = urllib.request.Request(base + chemin, method=methode, data=None if corps is None else json.dumps(corps).encode("utf-8"))
    req.add_header("Authorization", "Bearer " + jeton)
    req.add_header("Accept", "application/json")
    if corps is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=delai) as r:
            return json.loads(r.read().decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise Erreur("jeton refusé par le service")
        try:
            return json.loads(e.read().decode("utf-8", "replace"))
        except Exception:
            raise Erreur("erreur HTTP %s" % e.code)
    except (urllib.error.URLError, OSError) as e:
        raise Erreur("service injoignable (%s)" % getattr(e, "reason", e))
