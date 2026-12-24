# -*- coding: utf-8 -*-
"""Menu d'actions maison (vague 22/12/2026, « pose tout ») : ouvert par un appui long sur OK ou par la touche menu / « c » (keymap
kit/menu-actions/zz-menu-actions.xml, fenêtres Home, Videos et MovieInformation du profil home seulement).
Appelé par RunPlugin(plugin://plugin.video.mes.demandes/?action=actions). Trois appuis pour la plupart des gestes (OK long, bas, OK).
Entrées, selon l'élément ciblé (mêmes conditions de visibilité que les entrées de contexte de addon.xml) :
  Reprendre / Lire · + Ma liste (ou Retirer de Ma liste) · Meilleure qualité · Choisir la version · Garder sur le disque · Noter · Bande-annonce · Plus… (menu natif de Kodi)
Les entrées natives ne sont pas supprimées : « Plus… » ouvre le menu contextuel natif intact (Action(ContextMenu), qui ne repasse pas par le keymap).
Rien d'éligible (élément sans identifiant) : le menu natif s'ouvre directement. Aucune écriture ici : chaque entrée lance le script d'origine."""
import xbmc
import xbmcgui

from demandes_api import Erreur, appeler

ADDON_DIR = "special://home/addons/plugin.video.mes.demandes/"
BASE = "plugin://plugin.video.mes.demandes/"
VIDEO = "[String.IsEqual(ListItem.DBType,movie) | String.IsEqual(ListItem.DBType,tvshow) | !String.IsEmpty(ListItem.Property(tmdb_id))]"
COND = {
    "ma_liste": VIDEO,
    "ba": VIDEO,
    "garder": "[String.IsEqual(ListItem.DBType,movie) | String.IsEqual(ListItem.DBType,episode) | String.IsEqual(ListItem.DBType,season) | String.IsEqual(ListItem.DBType,tvshow)]"
              " + !String.IsEmpty(ListItem.DBID) + !String.Contains(System.ProfileName,enfant) + !String.Contains(System.ProfileName,kids)",
    "noter": "[String.IsEqual(ListItem.DBType,movie) | String.IsEqual(ListItem.DBType,tvshow)] + !String.IsEmpty(ListItem.DBID) + !String.Contains(System.ProfileName,enfant) + !String.Contains(System.ProfileName,kids)",
    "versions": "[String.IsEqual(ListItem.DBType,movie) | String.IsEqual(ListItem.DBType,episode) | String.IsEqual(ListItem.DBType,season)] + !String.IsEmpty(ListItem.DBID)"
                " + !String.Contains(System.ProfileName,enfant) + !String.Contains(System.ProfileName,kids)",   # pwa-versions-20261222
    "ameliorer": "[String.IsEqual(ListItem.DBType,movie) | String.IsEqual(ListItem.DBType,tvshow) | String.IsEqual(ListItem.DBType,season)] + !String.IsEmpty(ListItem.DBID)",
}


def info(x):
    return xbmc.getInfoLabel(x)


def _dans_ma_liste(genre, tmdb):
    try:
        return any(str(c.get("tmdb")) == tmdb and c.get("type") == genre for c in appeler("GET", "/api/ma-liste?profil=parent", delai=3).get("items", []))
    except Exception:
        return False


def entrees():
    """-> liste de (libellé, builtin Kodi)."""
    e = []
    dbtype, dbid = info("ListItem.DBType"), info("ListItem.DBID")
    if dbtype in ("movie", "episode") and dbid.isdigit():
        reprise = xbmc.getCondVisibility("ListItem.IsResumable")
        e.append(("Reprendre" if reprise else "Lire", "PlayMedia(%s?action=jouer&type=%s&dbid=%s)" % (BASE, dbtype, dbid)))
    elif dbtype in ("tvshow", "season") or info("ListItem.Property(tmdb_id)"):
        e.append(("Ouvrir la fiche", "Action(Info)"))
    if xbmc.getCondVisibility(COND["ma_liste"]):
        genre = {"movie": "movie", "tvshow": "tv"}.get(dbtype) or {"movie": "movie", "tv": "tv"}.get(info("ListItem.Property(tmdb_type)"), "")
        tmdb = info("ListItem.UniqueID(tmdb)") or info("ListItem.Property(tmdb_id)")
        deja = bool(genre and tmdb.isdigit() and _dans_ma_liste(genre, tmdb))
        e.append(("Retirer de Ma liste" if deja else "+ Ma liste", "RunScript(%scontexte_maliste.py)" % ADDON_DIR))
    if xbmc.getCondVisibility(COND["ameliorer"]):
        e.append(("Meilleure qualité", "RunScript(%scontexte_ameliorer.py)" % ADDON_DIR))
    if xbmc.getCondVisibility(COND["versions"]):   # pwa-versions-20261222
        e.append(("Choisir la version", "RunScript(%scontexte_versions.py)" % ADDON_DIR))
    if xbmc.getCondVisibility(COND["garder"]):
        e.append(("Garder sur le disque", "RunScript(%scontexte_garder.py)" % ADDON_DIR))
    if xbmc.getCondVisibility(COND["noter"]):
        e.append(("Noter", "RunScript(%scontexte_noter.py)" % ADDON_DIR))
    if xbmc.getCondVisibility(COND["ba"]):
        e.append(("Bande-annonce", "RunScript(%scontexte_ba.py)" % ADDON_DIR))
    return e


def ouvrir():
    try:
        e = entrees()
    except Exception as ex:                               # jamais de menu cassé : repli sur le menu natif
        xbmc.log("[plugin.video.mes.demandes] actions : %r" % (ex,), xbmc.LOGWARNING)
        e = []
    if not e:
        xbmc.executebuiltin("Action(ContextMenu)")
        return
    titre = info("ListItem.TVShowTitle") or info("ListItem.Title") or info("ListItem.Label")
    i = xbmcgui.Dialog().select(titre[:40], [x[0] for x in e] + ["Plus…"])
    if i < 0:
        return
    xbmc.executebuiltin(e[i][1] if i < len(e) else "Action(ContextMenu)")
