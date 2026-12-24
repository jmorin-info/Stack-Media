# -*- coding: utf-8 -*-
"""« Choisir la version » (pwa-versions-20261222) : film, épisode ou saison de la bibliothèque Kodi.
La station fait le travail (GET /api/versions : toutes les versions connues, prêtes ou non chez le débrideur ; POST /api/versions/regarder|prendre|garder).
Ici : une liste lisible à 3 m (titre court, taille, langues, « prête » / « pas prête »), puis pour la version choisie :
  Lire cette version (lien temporaire de la station, lu par le lecteur de Kodi ; aucun point de reprise ni état « vu » touché : l'élément lu n'est pas
  celui de la bibliothèque) · Prendre cette version pour ma médiathèque · Garder mon choix.
Télécommande Flirc : OK / Retour / flèches suffisent (aucune touche de couleur). Profil Enfants : jamais (le serveur refuse aussi)."""
import time

import xbmc
import xbmcgui

from demandes_api import ANNULE, Erreur, appeler, appeler_avec_attente
import mes_collections


NOM = "Choisir la version"


def info(x):
    return xbmc.getInfoLabel(x)


def rpc(methode, params):
    import json
    r = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params})))
    return r.get("result", {}) or {}


PASTILLE = {"oui": "[COLOR FF6FCF97]prête[/COLOR]", "non": "[COLOR FF8A8A8A]pas prête[/COLOR]", "local": "chez toi", "inconnu": "à vérifier"}


def cible():
    """-> (requête GET, nom affiché) ou None."""
    genre, dbid = info("ListItem.DBType"), info("ListItem.DBID")
    if genre not in ("movie", "episode", "season") or not dbid.isdigit():
        return None
    if genre == "movie":
        tmdb = info("ListItem.UniqueID(tmdb)")
        if not tmdb.isdigit():
            tmdb = str((rpc("VideoLibrary.GetMovieDetails", {"movieid": int(dbid), "properties": ["uniqueid"]}).get("moviedetails", {}).get("uniqueid") or {}).get("tmdb", ""))
        return ("type=movie&tmdb=%s" % tmdb, info("ListItem.Title")) if tmdb.isdigit() else None
    if genre == "episode":
        d = rpc("VideoLibrary.GetEpisodeDetails", {"episodeid": int(dbid), "properties": ["season", "episode", "tvshowid", "showtitle"]}).get("episodedetails", {})
    else:
        d = rpc("VideoLibrary.GetSeasonDetails", {"seasonid": int(dbid), "properties": ["season", "tvshowid", "showtitle"]}).get("seasondetails", {})
    if not d.get("tvshowid") or d.get("season") is None:
        return None
    uid = rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": d["tvshowid"], "properties": ["uniqueid"]}).get("tvshowdetails", {}).get("uniqueid") or {}
    tmdb = str(uid.get("tmdb", ""))
    if not tmdb.isdigit():
        return None
    q = "type=tv&tmdb=%s&s=%d" % (tmdb, int(d["season"]))
    nom = "%s S%02d" % (d.get("showtitle", ""), int(d["season"]))
    if genre == "episode":
        q += "&e=%d" % int(d["episode"])
        nom += "E%02d" % int(d["episode"])
    return q, nom


def appel(methode, chemin, corps=None, message="Station…", delai=25):
    try:
        r = appeler_avec_attente(methode, chemin, corps, message, NOM, delai=delai)
    except Erreur as e:
        xbmcgui.Dialog().notification(NOM, "Échec : %s" % e, xbmcgui.NOTIFICATION_ERROR, 8000)
        return None
    return None if r is ANNULE else r


def charger(q, nom):
    """Attend la fin de la recherche (au plus ~60 s, annulable). -> réponse ou None."""
    debut, d = time.time(), None
    dlg = xbmcgui.DialogProgress()
    dlg.create(NOM, "« %s » : recherche des versions…" % nom)
    mon = xbmc.Monitor()
    try:
        while True:
            try:
                d = appeler("GET", "/api/versions?" + q, None, 20)
            except Erreur as e:
                xbmcgui.Dialog().notification(NOM, "Échec : %s" % e, xbmcgui.NOTIFICATION_ERROR, 8000)
                return None
            if not d.get("ok") or d.get("etat") != "recherche" or time.time() - debut > 75:
                return d
            dlg.update(min(95, int((time.time() - debut) * 100 / 60)), "« %s » : recherche chez les indexeurs…[CR]%d version(s) déjà connue(s)" % (nom, len(d.get("versions") or [])))
            for _ in range(10):
                if dlg.iscanceled() or mon.abortRequested():
                    return None
                mon.waitForAbort(0.25)
    finally:
        dlg.close()


def libelle(v):
    marques = []
    if v.get("actuelle"):
        marques.append("actuelle")
    if v.get("recommandee"):
        marques.append("[COLOR FFD4A54A]recommandée[/COLOR]")
    if (v.get("compat") or {}).get("niveau") == "non":
        marques.append("[COLOR FFFF8A80]illisible sur la box[/COLOR]")
    l1 = "%s   [B]%s[/B]" % (v.get("titre_court", "?"), v.get("taille_txt", "?"))
    l2 = " · ".join(x for x in [v.get("langues"), PASTILLE.get(v.get("cache"), "")] + marques if x)
    return l1, l2


def detail(v, d, cle):
    cp = v.get("compat") or {}
    txt = "[B]%s[/B]  ·  %s[CR]" % (v.get("titre_court", ""), v.get("taille_txt", ""))
    txt += "Langues : %s  ·  sous-titres : %s[CR]" % (v.get("langues", ""), v.get("sous_titres_txt", ""))
    txt += "Tes règles : %s[CR]" % v.get("langue_txt", "")
    txt += "Box et TV : %s[CR]" % (cp.get("court") or "")
    for n in (cp.get("notes") or [])[:3]:
        txt += "  - %s[CR]" % n
    if v.get("debit_txt"):
        txt += "Débit moyen : %s[CR]" % v["debit_txt"]
    txt += "[CR][COLOR FF8A8A8A]%s[/COLOR]" % v.get("nom", "")
    choix = []
    if v.get("actuelle"):
        xbmcgui.Dialog().textviewer(NOM, txt + "[CR][CR]C'est la version de ta médiathèque : « Lire » dans le menu la lance.")
        return
    if v.get("cache") == "oui":
        if not v.get("pack"):
            choix.append(("Lire cette version", "lire"))
        if d.get("dans_mediatheque"):
            choix.append(("Prendre cette version pour ma médiathèque", "prendre"))
    elif v.get("cache") == "non":
        choix.append(("Me prévenir quand elle sera prête", "prevenir"))
    else:
        choix.append(("Vérifier si elle est prête", "verifier"))
    choix.append(("Voir le détail", "detail"))
    while True:
        i = xbmcgui.Dialog().select("%s · %s" % (v.get("titre_court", ""), v.get("taille_txt", "")), [c[0] for c in choix])
        if i < 0:
            return
        a = choix[i][1]
        if a == "detail":
            xbmcgui.Dialog().textviewer(NOM, txt + ("[CR][CR]Pas prête : le débrideur ne l'a pas, elle ne peut être ni lue ni prise pour l'instant." if v.get("cache") == "non" else ""))
            continue
        if a == "lire":
            if xbmc.Player().isPlaying():
                xbmcgui.Dialog().ok(NOM, "Une lecture est en cours : arrête-la d'abord.")
                return
            r = appel("POST", "/api/versions/regarder", {"cle": cle, "vid": v["id"]}, "Préparation du lien (de quelques secondes à une minute)…", 90)
            if not r:
                return
            if not r.get("ok") or not r.get("lien_box"):
                xbmcgui.Dialog().ok(NOM, r.get("message") or "Lecture impossible.")
                return
            li = xbmcgui.ListItem(label=v.get("titre_court", ""), path=r["lien_box"])
            li.setProperty("IsPlayable", "true")
            xbmc.Player().play(r["lien_box"], li)
            return
        if a == "prendre":
            reels = any(x.get("actuelle") and x.get("provenance") == "H" for x in d.get("versions") or [])
            msg = "L'ancienne version reste en place jusqu'à l'arrivée et la vérification de la nouvelle."
            if reels:
                msg += "[CR][B]La version actuelle est un fichier réel sur le disque : elle partira à la corbeille (60 jours).[/B]"
            if not xbmcgui.Dialog().yesno("Prendre « %s » (%s) ?" % (v.get("titre_court", ""), v.get("taille_txt", "")), msg, nolabel="Non", yeslabel="Oui, prendre",
                                          defaultbutton=xbmcgui.DLG_YESNO_NO_BTN):
                continue
            garder = xbmcgui.Dialog().yesno(NOM, "Garder ce choix ensuite ?[CR](la recherche automatique de meilleure qualité ne la remplacera plus)", nolabel="Non", yeslabel="Oui, garder")
            r = appel("POST", "/api/versions/prendre", {"cle": cle, "vid": v["id"], "garder": garder, "confirme_disque": reels}, "Envoi à la station…")
        elif a == "prevenir":
            r = appel("POST", "/api/versions/prevenir", {"cle": cle, "vid": v["id"]}, "Envoi à la station…")
        else:
            r = appel("POST", "/api/versions/verifier", {"cle": cle, "vid": v["id"]}, "Vérification chez le débrideur…", 60)
            if r and r.get("ok"):
                v["cache"] = r.get("cache") or v.get("cache")
                xbmcgui.Dialog().ok(NOM, r.get("message") or "")
                return detail(v, d, cle)
        if r:
            xbmcgui.Dialog().notification(NOM, r.get("message") or ("Fait." if r.get("ok") else "Refusé."), xbmcgui.NOTIFICATION_INFO if r.get("ok") else xbmcgui.NOTIFICATION_WARNING, 8000)
        return


def main():
    if mes_collections.profil() == "enfants":
        return
    c = cible()
    if not c:
        xbmcgui.Dialog().ok(NOM, "Titre introuvable dans la bibliothèque (identifiant TMDb manquant).")
        return
    q, nom = c
    d = charger(q, nom)
    if not d:
        return
    if not d.get("ok"):
        xbmcgui.Dialog().ok(NOM, d.get("message") or "Indisponible.")
        return
    ordre = "recommandee"
    while True:
        vs = list(d.get("versions") or [])
        if ordre == "taille":
            vs.sort(key=lambda v: -(v.get("taille") or 0))
        elif ordre == "qualite":
            vs.sort(key=lambda v: (-(v.get("tier") or 0), -(v.get("audio_rang") or 0), -(v.get("taille") or 0)))
        items = []
        for v in vs:
            l1, l2 = libelle(v)
            li = xbmcgui.ListItem(label=l1, label2=l2)
            items.append(li)
        tri_txt = {"recommandee": "recommandée d'abord", "taille": "plus grosse d'abord", "qualite": "meilleure qualité d'abord"}[ordre]
        garder_txt = "Garder mon choix : %s" % ("oui (ne plus remplacer)" if d.get("garder") else "non")
        extra = [xbmcgui.ListItem(label="Trier : %s" % tri_txt, label2="OK pour changer")]
        if d.get("dans_mediatheque"):
            extra.append(xbmcgui.ListItem(label=garder_txt, label2="OK pour changer"))
        etat = "" if d.get("etat") == "pret" else " · %s" % (d.get("message") or d.get("etat"))
        i = xbmcgui.Dialog().select("%s · %d versions%s" % (nom, len(vs), etat), items + extra, useDetails=True)
        if i < 0:
            return
        if i < len(vs):
            detail(vs[i], d, d.get("cle"))
            return
        if i == len(vs):
            ordre = {"recommandee": "taille", "taille": "qualite", "qualite": "recommandee"}[ordre]
            continue
        r = appel("POST", "/api/versions/garder", {"cle": d.get("cle"), "garder": not d.get("garder")}, "Envoi à la station…")
        if r and r.get("ok"):
            d["garder"] = not d.get("garder")
        if r:
            xbmcgui.Dialog().notification(NOM, r.get("message") or "", xbmcgui.NOTIFICATION_INFO, 6000)


main()
