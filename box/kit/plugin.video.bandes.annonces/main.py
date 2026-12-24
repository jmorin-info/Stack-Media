# -*- coding: utf-8 -*-
"""plugin.video.bandes.annonces : résout une bande-annonce TMDb via le service media-trailers de la station et la lit.
Appel : plugin://plugin.video.bandes.annonces/?tmdb=<id>&type=movie|tv[&yt=<idYouTube>][&lang=fr]   (ou &pid=movie.<id> / tv.<id> : forme de TMDb Helper)
Config : special://masterprofile/addon_data/plugin.video.bandes.annonces/config.json (profil maître ou profil courant)  {"url": "http://10.0.0.10:8485", "token": "..."}  (600, jamais journalisé)."""
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

ADDON = xbmcaddon.Addon()
HANDLE = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else -1
NOM = "Bandes-annonces"


class PasDeRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def log(m):
    xbmc.log("[plugin.video.bandes.annonces] " + m, xbmc.LOGINFO)


def config():
    # profil « home » de la box : special://profile pointe vers userdata/profiles/home ; le fichier est posé dans userdata/addon_data (profil maître)
    for base in ("special://profile", "special://masterprofile"):
        p = xbmcvfs.translatePath(base + "/addon_data/plugin.video.bandes.annonces/config.json")
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            continue
    raise OSError("config.json introuvable")


def echec(msg):
    log("échec : " + msg)
    xbmcgui.Dialog().notification(NOM, msg, xbmcgui.NOTIFICATION_WARNING, 5000)
    if HANDLE >= 0:
        xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())


def main():
    q = {k: v[0] for k, v in urllib.parse.parse_qs(sys.argv[2][1:] if len(sys.argv) > 2 else "").items()}
    pid = q.get("pid", "")                      # « movie.603 » ou « tv.1399 » (TMDb Helper)
    if "." in pid:
        q.setdefault("type", pid.split(".")[0]); q.setdefault("tmdb", pid.split(".", 1)[1])
    params = {k: q[k] for k in ("tmdb", "type", "yt", "lang") if q.get(k)}
    if not params.get("tmdb") and not params.get("yt"):
        return echec("Aucune bande-annonce demandée")
    try:
        c = config()
        base, token = c["url"].rstrip("/"), c["token"]
    except (OSError, ValueError, KeyError):
        return echec("Add-on non configuré (config.json)")
    url = "%s/trailer?%s" % (base, urllib.parse.urlencode(dict(params, k=token)))
    opener = urllib.request.build_opener(PasDeRedirection)
    try:
        opener.open(url, timeout=120)
        return echec("Réponse inattendue du service")
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307) and e.headers.get("Location"):
            flux = urllib.parse.urljoin(base + "/", e.headers["Location"])
        elif e.code == 404:
            return echec("Pas de bande-annonce trouvée")
        elif e.code == 403:
            return echec("Jeton refusé par le service")
        else:
            return echec("Bande-annonce indisponible (service : %d)" % e.code)
    except Exception as e:  # réseau, délai
        return echec("Service injoignable (%s)" % type(e).__name__)
    log("lecture : tmdb=%s type=%s" % (params.get("tmdb", ""), params.get("type", "")))
    li = xbmcgui.ListItem(path=flux)
    li.setProperty("IsPlayable", "true")
    li.setMimeType("video/mp4"); li.setContentLookup(False)
    if HANDLE >= 0:
        xbmcplugin.setResolvedUrl(HANDLE, True, li)
    else:
        xbmc.Player().play(flux, li)


main()
