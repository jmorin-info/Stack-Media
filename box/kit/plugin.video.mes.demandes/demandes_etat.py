# -*- coding: utf-8 -*-
"""Logique commune « En cours de téléchargement » : sélection des demandes, libellé court, suivi « Prêt ! », cache dans la fenêtre Home.
Importé par service.py (qui interroge le service de la station) et par main.py (qui ne fait que lire le cache : aucun appel réseau depuis la rangée)."""
import json
import os
import time

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

ADDON = xbmcaddon.Addon("plugin.video.mes.demandes")
FENETRE = 10000                      # Home : propriétés lisibles par le skin et par les add-ons
P_CACHE, P_RELOAD = "Demandes.Cache", "Demandes.Reload"
ACTIFS = ("recherche", "attente", "telechargement", "import")          # justifient le rafraîchissement rapide
GARDES = ACTIFS + ("echec", "bloque")                                    # affichés tant qu'ils ne sont pas prêts
PRET_MINUTES = 60                    # un titre devenu disponible reste dans la rangée « Prêt ! » pendant 1 h (ou jusqu'à sa lecture)
INTROUVABLE_HEURES = 24              # « Introuvable » : seulement le premier jour
COULEURS = {"pret": "FF6BCB77", "echec": "FFFF6B6B", "bloque": "FFFF6B6B", "introuvable": "FFFF9F45"}   # le reste : bleu FF4D96FF
ORDRE = {"pret": 0, "telechargement": 1, "import": 2, "attente": 3, "recherche": 4, "bloque": 5, "echec": 6, "introuvable": 7}


BARRES = "special://home/addons/plugin.video.mes.demandes/resources/barre/"


def barre(pct):
    """Texture de la barre (pas de 5 %, arrondi vers le haut tant que ce n'est pas terminé)."""
    pct = max(0, min(100, int(pct)))
    pas = 100 if pct >= 100 else min(95, -(-pct // 5) * 5)
    return "%sp%03d.png" % (BARRES, pas)


def fenetre():
    return xbmcgui.Window(FENETRE)


def duree_courte(sec):
    sec = int(sec)
    if sec < 90:
        return "~%d s" % max(10, round(sec / 10.0) * 10)
    if sec < 5400:
        return "~%d min" % round(sec / 60.0)
    return "~%d h %02d" % (sec // 3600, (sec % 3600) // 60)


def libelle(d, pret):
    """Libellé court affiché sur l'affiche."""
    c = d["code"]
    if pret:
        return "Prêt !"
    if c == "telechargement":
        return "%d %%" % d["progres"] + (" · " + duree_courte(d["reste_s"]) if d.get("reste_s") else "")
    e = d.get("etat", "")
    if c in ("introuvable", "pause") and e.startswith(("Au cinéma", "Pas encore sorti")):   # V1-06 : état honnête (service media-demandes)
        # pwa-versions-20261222 : mot de la PWA « À venir » (design-tv L5), date gardée quand elle est connue
        return "À venir · au cinéma" if e.startswith("Au cinéma") else "À venir · " + e.replace("Pas encore sorti (le ", "le ").rstrip(")") if "(le " in e else "À venir"
    # pwa-versions-20261222 : états courts de la PWA (design-tv L5) : « Pas encore trouvé » au lieu de Recherche / Attente meilleure version / Introuvable
    return {"recherche": "Pas encore trouvé", "attente": "Pas encore trouvé", "import": "Import…", "echec": "Téléchargement en échec",
            "bloque": "Import bloqué", "introuvable": "Pas encore trouvé", "partiel": "Prêt (épisodes) !"}.get(c, d.get("etat", ""))


# ------------------------------------------------------------------ suivi (fichier JSON dans addon_data)
def _fichier():
    dossier = xbmcvfs.translatePath(ADDON.getAddonInfo("profile"))
    return os.path.join(dossier, "suivi.json")


def charger_suivi():
    try:
        with open(_fichier(), "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def sauver_suivi(s):
    try:
        os.makedirs(os.path.dirname(_fichier()), exist_ok=True)
        tmp = _fichier() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(s, f)
        os.replace(tmp, _fichier())
    except OSError as e:
        xbmc.log("[plugin.video.mes.demandes] suivi non écrit : %r" % (e,), xbmc.LOGWARNING)


def marquer_lu(cle):
    s = charger_suivi()
    if cle in s:
        s[cle]["lu"] = True
        sauver_suivi(s)
    rangee = lire_cache()
    if rangee:
        ecrire_cache([x for x in rangee if x["cle"] != cle])


# ------------------------------------------------------------------ sélection de la rangée
def construire(demandes, suivi, maintenant=None):
    """-> liste d'éléments de la rangée (dicts) ; met à jour `suivi` (modifié sur place)."""
    maintenant = maintenant or time.time()
    sortie = []
    for d in demandes:
        cle = "%s:%s" % (d["type"], d["id"])
        s = suivi.get(cle, {})
        c = d["code"]
        pret = False
        if c in GARDES or (c == "introuvable" and maintenant - d.get("ajoute", 0) < INTROUVABLE_HEURES * 3600):
            s["vu"] = maintenant                       # on l'a vu « pas encore prêt »
            s.pop("pret", None)
            s.pop("lu", None)
        elif c in ("disponible", "partiel") and s.get("vu"):
            if c == "partiel" and maintenant - s["vu"] > 1800:
                continue                               # série partielle sans activité depuis 30 min : plus dans la rangée
            s.setdefault("pret", maintenant)
            pret = True
            if s.get("lu") or maintenant - s["pret"] > PRET_MINUTES * 60:
                suivi[cle] = s
                continue
        else:
            continue
        suivi[cle] = s
        code = "pret" if pret else c
        pct = 100 if pret else (d["progres"] if c in ("telechargement", "import") else 0)
        sortie.append({"cle": cle, "type": d["type"], "id": d["id"], "titre": d["titre"], "annee": d.get("annee"), "code": code,
                       "label": libelle(d, pret) if not (pret and c == "partiel") else "Prêt ! (épisodes)", "pct": int(pct),
                       "etat": d.get("etat", ""), "etapes_txt": d.get("etapes_txt", ""), "resume": d.get("resume", ""), "poster": d.get("poster", ""),
                       "fanart": d.get("fanart", ""), "tmdb": d.get("tmdb"), "tvdb": d.get("tvdb"), "reste_s": d.get("reste_s"),
                       "vitesse": d.get("vitesse", 0), "dbid": s.get("dbid"), "amelioration": bool(d.get("amelioration"))})
    for cle in [k for k, v in suivi.items() if maintenant - v.get("vu", 0) > 2 * 86400]:
        del suivi[cle]
    sortie.sort(key=lambda x: (ORDRE.get(x["code"], 9), -x["pct"]))
    return sortie


def signature(rangee):
    return json.dumps([(x["cle"], x["label"], x["pct"], x["code"], x.get("dbid")) for x in rangee], sort_keys=True)


# ------------------------------------------------------------------ cache (propriétés de la fenêtre Home)
def ecrire_cache(rangee):
    fenetre().setProperty(P_CACHE, json.dumps(rangee, ensure_ascii=False))


def lire_cache():
    try:
        return json.loads(fenetre().getProperty(P_CACHE) or "[]")
    except ValueError:
        return []


# ------------------------------------------------------------------ bibliothèque Kodi
def rpc(methode, params):
    r = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params})))
    return r.get("result", {})


def trouver_bibliotheque(x):
    """-> identifiant de fiche de la bibliothèque Kodi (movieid / tvshowid) ou None. Cherche par identifiant TMDb (le titre Kodi est en français)."""
    if not x.get("tmdb"):
        return None
    genre = x["type"]
    filtre = {"field": "year", "operator": "is", "value": str(x["annee"])} if x.get("annee") else None
    if genre == "movie":
        p = {"properties": ["uniqueid"]}
        if filtre:
            p["filter"] = filtre
        for m in rpc("VideoLibrary.GetMovies", p).get("movies", []):
            if str(m.get("uniqueid", {}).get("tmdb")) == str(x["tmdb"]):
                return m["movieid"]
    else:
        for s in rpc("VideoLibrary.GetTVShows", {"properties": ["uniqueid"]}).get("tvshows", []):
            u = s.get("uniqueid", {})
            if str(u.get("tmdb")) == str(x["tmdb"]) or (x.get("tvdb") and str(u.get("tvdb")) == str(x["tvdb"])):
                return s["tvshowid"]
    return None
