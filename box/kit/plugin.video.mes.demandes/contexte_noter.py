# -*- coding: utf-8 -*-
"""« Noter » (notes-20261222) : Je n'aime pas / J'aime / J'adore sur un film ou une série de la bibliothèque Kodi (menu d'actions maison ou menu contextuel).
  1. Écrit le champ natif userrating de la fiche (SetMovieDetails / SetTVShowDetails avec CE SEUL champ : jamais playcount, lastplayed ni reprise) :
     Je n'aime pas = 2, J'aime = 8, J'adore = 10 (2 x étoiles de la station : 1, 4, 5).
  2. Prévient la station (POST /api/noter, source Kodi, kodi=true) : la note entre dans « Pour toi » et l'assistant, sans réécriture dans Kodi.
Choisir de nouveau le niveau déjà actif retire la note (userrating 0). Profil Enfants : entrée masquée (les notes Enfants restent côté page web).
Aucune lecture n'est lancée, rien n'est supprimé. Si la station est injoignable, la note reste dans Kodi : la synchro de la station (toutes les 15 min) l'importera."""
import json

import xbmc
import xbmcgui

from demandes_api import Erreur, appeler

NOM = "Noter"
NIVEAUX = [("Je n'aime pas", 1), ("J'aime", 4), ("J'adore", 5)]


def info(x):
    return xbmc.getInfoLabel(x)


def rpc(methode, params):
    r = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params})))
    return r.get("result", {}) or {}


def main():
    dbtype, dbid = info("ListItem.DBType"), info("ListItem.DBID")
    if dbtype not in ("movie", "tvshow") or not dbid.isdigit():
        xbmcgui.Dialog().notification(NOM, "Un film ou une série de la bibliothèque est nécessaire", xbmcgui.NOTIFICATION_WARNING, 4000)
        return
    dbid = int(dbid)
    if dbtype == "movie":
        d = rpc("VideoLibrary.GetMovieDetails", {"movieid": dbid, "properties": ["uniqueid", "userrating", "title", "year"]}).get("moviedetails", {})
    else:
        d = rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": dbid, "properties": ["uniqueid", "userrating", "title", "year"]}).get("tvshowdetails", {})
    tmdb = str((d.get("uniqueid") or {}).get("tmdb", ""))
    if not tmdb.isdigit():
        xbmcgui.Dialog().notification(NOM, "Identifiant TMDb introuvable pour cet élément", xbmcgui.NOTIFICATION_WARNING, 4000)
        return
    actuel = int(d.get("userrating") or 0)
    etoiles_act = (actuel + 1) // 2
    marque = {1: 1, 2: 1, 4: 4, 5: 5}.get(etoiles_act, 0)
    libelles = [("● " if n == marque else "") + l for l, n in NIVEAUX]
    i = xbmcgui.Dialog().select("Noter « %s »" % (d.get("title") or info("ListItem.Title"))[:40], libelles)
    if i < 0:
        return
    etoiles = NIVEAUX[i][1]
    if etoiles == marque:
        etoiles = 0                                           # même niveau : retire la note
    val = 2 * etoiles
    cle = "movieid" if dbtype == "movie" else "tvshowid"
    rpc("VideoLibrary.SetMovieDetails" if dbtype == "movie" else "VideoLibrary.SetTVShowDetails", {cle: dbid, "userrating": val})
    try:
        r = appeler("POST", "/api/noter", {"type": "movie" if dbtype == "movie" else "tv", "tmdb": int(tmdb), "etoiles": etoiles, "titre": d.get("title") or "",
                                           "annee": d.get("year") or None, "source": "Kodi", "kodi": True}, delai=8)
        msg = r.get("message") or "Noté."
    except Erreur as e:
        msg = "Noté sur la télé ; la station l'importera plus tard"
        xbmc.log("[plugin.video.mes.demandes] noter : %s" % (e,), xbmc.LOGWARNING)
    xbmcgui.Dialog().notification(NOM, msg[:70], xbmcgui.NOTIFICATION_INFO, 4000)


main()
