# -*- coding: utf-8 -*-
"""Service : garde en place les deux modifications de TMDb Helper qui renvoient les bandes-annonces vers cet add-on.
Au démarrage puis toutes les 10 minutes : si baseroutes.py ou storedmetadata.py de TMDb Helper n'a pas la modification
(après une mise à jour de TMDb Helper), elle est remise (écriture atomique, copie « .avant-bandes-annonces » conservée). Rien d'autre n'est touché."""
import glob
import os
import re

import xbmc
import xbmcvfs

BASE = "special://home/addons/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/items/database/"
MARQUE = "# bandes-annonces: "
YT = "plugin://plugin.video.youtube/play/?video_id="
# (fichier, texte d'origine, texte de remplacement). Deux points car TMDb Helper mémorise les fiches construites (table stored_metadata) :
#  1) baseroutes.py : champ « trailer » des fiches construites à partir de maintenant ;
#  2) storedmetadata.py (lecture) : fiches déjà mémorisées avec l'ancien lien YouTube.
CORRECTIFS = [
    (BASE + "itemmeta_factories/concrete_classes/baseroutes.py",
     "    trailer = (('video', None), 'path', 'trailer')\n",
     "    trailer = (('video', None), lambda i: i['path'] and (('plugin://plugin.video.bandes.annonces/?pid=%s&yt=%s&lang=%s' % "
     "(i['parent_id'], i['key'], i['iso_language'] or '')) if i['key'] and i['path'].startswith('" + YT + "') else i['path']), "
     "'trailer')  " + MARQUE + "via le service de la station (plugin.video.bandes.annonces)\n"),
    (BASE + "details/storedmetadata.py",
     "        return json.loads(row[0])\n",
     "        data = json.loads(row[0])  " + MARQUE + "fiche mémorisée : lien YouTube -> add-on bandes-annonces\n"
     "        t = (data.get('infolabels') or {}).get('trailer') or ''\n"
     "        if t.startswith('" + YT + "'):\n"
     "            k = {'movie': 'movie', 'tvshow': 'tv'}.get(data['infolabels'].get('mediatype'))\n"
     "            tm = (data.get('unique_ids') or {}).get('tmdb')\n"
     "            data['infolabels']['trailer'] = 'plugin://plugin.video.bandes.annonces/?yt=' + t[len('" + YT + "'):] + (('&type=%s&tmdb=%s' % (k, tm)) if k and tm else '')\n"
     "        return data\n"),
]


def log(m):
    xbmc.log("[plugin.video.bandes.annonces] " + m, xbmc.LOGINFO)


def verifier():
    modifie = False
    for cible, originale, nouvelle in CORRECTIFS:
        p = xbmcvfs.translatePath(cible)
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as f:
            t = f.read()
        if MARQUE in t:
            continue
        if originale not in t:
            log("TMDb Helper : ligne inattendue dans %s, rien modifié (vérifier la nouvelle version)" % os.path.basename(p))
            continue
        if not os.path.exists(p + ".avant-bandes-annonces"):
            with open(p + ".avant-bandes-annonces", "w", encoding="utf-8") as f:
                f.write(t)
        n = p + ".tmp-bandes-annonces"
        with open(n, "w", encoding="utf-8") as f:
            f.write(t.replace(originale, nouvelle, 1))
        os.replace(n, p)
        # les .pyc de CoreELEC sont en mode « unchecked-hash » : Python ne les revalide pas, il faut les retirer (recréés au prochain import)
        for pyc in glob.glob(os.path.join(os.path.dirname(p), "__pycache__", os.path.basename(p)[:-3] + ".*.pyc")):
            os.remove(pyc)
        log("TMDb Helper : %s remis" % os.path.basename(p))
        modifie = True
    if modifie:
        log("modifications posées : prises en compte au PROCHAIN REDÉMARRAGE de Kodi (le service de TMDb Helper garde ses modules en mémoire)")


if __name__ == "__main__":
    m = xbmc.Monitor()
    while not m.abortRequested():
        try:
            verifier()
        except Exception as e:  # noqa
            log("vérification : %s" % type(e).__name__)
        if m.waitForAbort(600):
            break
