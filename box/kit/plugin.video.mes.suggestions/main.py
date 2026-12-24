# -*- coding: utf-8 -*-
"""plugin.video.mes.suggestions : sources de rangées « Disponibles maintenant », « Bientôt disponibles », « Au cinéma », « Recommandé pour toi »,
et, depuis la 1.1.0, « Pour toi » et « Sorties pour toi » (moteur de goûts gouts.py de media-demandes, par profil).

Usage (chemin de rangée du skin ou de la fenêtre Vidéos) :
  plugin://plugin.video.mes.suggestions/?action=liste&source=disponibles|bientot|cinema|recommandes
        [&type=movie|tv|all][&langue=fr|vo][&genre=animation|action|...][&note=6.5][&votes=300][&limite=40]
  plugin://plugin.video.mes.suggestions/?action=liste&source=pourtoi|sorties[&type=movie|tv|all][&limite=30][&profil=parent|enfants]
        (profil : par défaut celui du profil Kodi actif ; éléments en plus : Suggestion.Raison, .Raisons, .Affinite, .Evenement, .Langue, .Plateformes)
1.2.0 (18/12/2026, V2-03 / REV-01 / REV-05) :
  plugin://plugin.video.mes.suggestions/?action=enveloppe&chemin=<dossier TMDb Helper>[&chemin=<autre>][&limite=20]
        relit le(s) dossier(s) TMDb Helper par JSON-RPC (entrelacés, sans doublon) et renvoie les mêmes éléments avec DispoCode, DispoLabel,
        DispoDetail, DispoCouleur et DispoFond en propriétés d'élément (badges visibles : Kodi 21 n'évalue pas le $INFO imbriqué du skin).
  plugin://plugin.video.mes.suggestions/?action=maliste
        « Ma liste » : chaque favori Kodi converti en élément complet (affiche, résumé, note, propriétés Dispo) ; le clic garde la cible du favori.
        Les favoris restent la source (synchro Radarr/Sonarr inchangée).
  plugin://plugin.video.mes.suggestions/?action=tuiles&hub=films|series
        4 tuiles plateformes (Netflix, Disney+, Prime Video, Apple TV+) pour les hubs 1101 / 1102.
  Type de contenu : movies si type=movie, tvshows si type=tv, videos sinon ; setUniqueIDs(tmdb).
Affichage immédiat depuis un cache local (addon_data/.../cache), rafraîchi après l'affichage : la rangée s'affiche même station éteinte.
Chaque élément : propriétés DispoCode (dispo|bib|encours|bientot|cinema|indispo), DispoLabel (badge court), DispoDetail (phrase complète),
DispoPct, DispoDate (ISO), tmdb_id, tmdb_type. Le clic lance le lecteur TMDb Helper du titre (bibliothèque si présent, sinon « Demander »/« Regarder »)."""
import sys
import urllib.parse

import xbmc
import xbmcgui
import xbmcplugin

import enveloppe
import lib

HANDLE = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].lstrip("-").isdigit() else -1
TITRES = {"disponibles": "Disponibles maintenant", "bientot": "Bientôt disponibles", "cinema": "Au cinéma", "recommandes": "Recommandé pour toi",
          "pourtoi": "Pour toi", "sorties": "Sorties pour toi"}
POUR_TOI = {"pourtoi": "recommandes", "sorties": "sorties"}     # source de rangée -> section de /api/pour-toi


def item(x):
    s = x.get("statut") or {}
    genre = "movie" if x["type"] == "movie" else "tv"
    nom = x["titre"] + (" (%s)" % x["annee"] if x.get("annee") else "")
    li = xbmcgui.ListItem(x["titre"], nom, offscreen=True)
    tag = li.getVideoInfoTag()
    tag.setTitle(x["titre"])
    tag.setMediaType("movie" if genre == "movie" else "tvshow")
    tag.setUniqueIDs({"tmdb": str(x["tmdb"])}, "tmdb")
    couleur = lib.COULEURS.get(s.get("code"), "FFFFFFFF")
    raisons = [r for r in (x.get("raisons") or []) if r]
    evenement = (x.get("evenement") or {}).get("texte") or ""
    entete = "[B][COLOR %s]%s[/COLOR][/B]" % (couleur, evenement or s.get("detail", ""))
    if evenement and s.get("detail"):
        entete += "\n[COLOR %s]%s[/COLOR]" % (couleur, s["detail"])
    if raisons:
        entete += "\n[I]%s[/I]" % " · ".join(raisons[:2])
    tag.setPlot("%s\n\n%s" % (entete, x.get("resume") or ""))
    if raisons:
        tag.setTagLine(raisons[0])
    if x.get("annee"):
        tag.setYear(int(x["annee"]))
    if x.get("note"):
        tag.setRating(float(x["note"]), int(x.get("votes") or 0), "tmdb", True)
    if x.get("genres"):
        tag.setGenres([g for g in x["genres"] if g])
    if x.get("sortie"):
        tag.setPremiered(x["sortie"])
    li.setArt({"poster": x.get("poster", ""), "thumb": x.get("poster", ""), "fanart": x.get("fanart", "")})
    couleur_badge, fond_badge = lib.badge_visuel(s.get("code", ""), s.get("badge", ""))
    for k, v in (("tmdb_id", str(x["tmdb"])), ("tmdb_type", genre), ("DispoCode", s.get("code", "")), ("DispoLabel", lib.badge_court(s.get("badge", ""))),
                 ("DispoDetail", s.get("detail", "")), ("DispoPct", str(s.get("pct", 0))), ("DispoDate", s.get("date") or ""),
                 ("DispoCouleur", couleur_badge), ("DispoFond", fond_badge),
                 ("Suggestion.Raison", raisons[0] if raisons else ""), ("Suggestion.Raisons", " · ".join(raisons)),
                 ("Suggestion.Affinite", str(x.get("affinite") or "")), ("Suggestion.Evenement", evenement),
                 ("Suggestion.Langue", x.get("langue_prevue") or ""), ("Suggestion.Plateformes", " · ".join(x.get("plateformes") or []))):
        li.setProperty(k, v)
    li.setProperty("IsPlayable", "true")
    # même chemin que les rangées TMDb Helper : « Lire » = bibliothèque si présent, sinon boîte adaptée (Regarder / Ajouter / Me prévenir)
    chemin = "plugin://plugin.video.themoviedb.helper/?info=play&tmdb_type=%s&tmdb_id=%s" % (genre, x["tmdb"])
    xbmcplugin.addDirectoryItem(HANDLE, chemin, li, False)


def liste(p):
    src = p.get("source", "disponibles")
    if HANDLE < 0:
        return
    xbmcplugin.setPluginCategory(HANDLE, TITRES.get(src, "Suggestions"))
    if src in POUR_TOI:
        cle = POUR_TOI[src]
        chemin = "/api/pour-toi?" + lib.requete(profil=p.get("profil") or lib.profil(), section=cle, type=p.get("type"), limite=p.get("limite") or "30")
    else:
        cle = "items"
        chemin = "/api/suggestions?" + lib.requete(source=src, type=p.get("type"), langue=p.get("langue"), genre=p.get("genre"), note=p.get("note"),
                                                 votes=p.get("votes"), limite=p.get("limite"))
    elements, a_rafraichir = [], False
    try:
        rep, a_rafraichir = lib.obtenir(chemin)
        elements = [x for x in (rep.get(cle) or []) if isinstance(x, dict)]
    except lib.Erreur as e:
        xbmc.log("[plugin.video.mes.suggestions] %s" % e, xbmc.LOGWARNING)
    t = p.get("type") or ""
    xbmcplugin.setContent(HANDLE, "movies" if t == "movie" else "tvshows" if t == "tv" else "videos")   # P11 : bon type de contenu
    for x in elements:
        try:
            item(x)
        except Exception as e:
            xbmc.log("[plugin.video.mes.suggestions] élément ignoré : %r" % (e,), xbmc.LOGWARNING)
    xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=False)
    if a_rafraichir:                                 # la rangée est déjà affichée : le réseau ne fait attendre personne
        lib.rafraichir(chemin)


def maliste(p):
    """« Ma liste » (finitions 19/12) : la liste de la station (page 8480 et « + Ma liste » de Kodi, plus récente d'abord), puis les favoris
    Kodi (REV-05), sans doublon. Station lue en direct (3 s au plus), repli sur le dernier cache si elle ne répond pas."""
    if HANDLE < 0:
        return
    chemin = "/api/ma-liste?" + lib.requete(profil=p.get("profil") or lib.profil())
    web = []
    try:
        rep = lib.appeler(chemin, delai=3)
        lib.cache_ecrire(chemin, rep)
    except lib.Erreur as e:
        xbmc.log("[plugin.video.mes.suggestions] ma liste : %s (cache)" % e, xbmc.LOGWARNING)
        rep = lib.cache_lire(chemin)[0] or {}
    web = [x for x in (rep.get("items") or []) if isinstance(x, dict) and x.get("tmdb")]
    # lot 6 (19/12) : « Sorties de Ma liste » (media-demandes /api/sorties-ma-liste, cache seul côté station) fusionnée ici pour garder
    # l'accueil à 15 rangées : badge court (Dispo / date), accroche « 4K vers 14 févr. 2027 », titres disponibles d'abord.
    sorties = {}
    try:
        cs = "/api/sorties-ma-liste?" + lib.requete(profil=p.get("profil") or lib.profil())
        rs = lib.appeler(cs, delai=3)
        lib.cache_ecrire(cs, rs)
    except lib.Erreur:
        rs = lib.cache_lire(cs)[0] or {}
    for x in rs.get("items") or []:
        if isinstance(x, dict) and x.get("tmdb"):
            sorties["%s:%s" % ("movie" if x.get("type") == "movie" else "tv", x["tmdb"])] = x
    def enrichir(x):
        so = sorties.get("%s:%s" % ("movie" if x.get("type") == "movie" else "tv", x.get("tmdb")))
        if not so:
            return x
        pro = so.get("prochaine") or {}
        badge = "Dispo" if so.get("code") == "dispo" else (pro.get("date_txt") or "").split(" (")[0][:14] or x.get("badge", "")
        return dict(x, code=so.get("code") or x.get("code", ""), badge=badge,
                    detail=so.get("bonne") or (("%s : %s" % (pro.get("quoi"), pro.get("date_txt"))) if pro else x.get("detail", "")),
                    raisons=[r for r in [so.get("bonne_court"), pro.get("quoi") and "%s · %s" % (pro.get("quoi"), pro.get("date_txt"))] if r] or x.get("raisons"))
    web = sorted((enrichir(x) for x in web), key=lambda x: 0 if x.get("code") == "dispo" else 1)
    xbmcplugin.setContent(HANDLE, "videos")
    vus = set()
    for x in web:
        try:
            item(dict(x, statut={"code": x.get("code", ""), "badge": x.get("badge", ""), "detail": x.get("detail", "")}))
            vus.add("%s:%s" % ("movie" if x["type"] == "movie" else "tv", x["tmdb"]))
        except Exception as e:
            xbmc.log("[plugin.video.mes.suggestions] ma liste, élément ignoré : %r" % (e,), xbmc.LOGWARNING)
    enveloppe.maliste(HANDLE, exclure=vus)


def main():
    brut = urllib.parse.parse_qs((sys.argv[2] if len(sys.argv) > 2 else "").lstrip("?"))
    p = {k: v[0] for k, v in brut.items()}
    try:
        if p.get("action") == "enveloppe":
            enveloppe.rangee(HANDLE, brut.get("chemin", []), int(p.get("limite") or 20))
        elif p.get("action") == "maliste":
            maliste(p)
        elif p.get("action") == "tuiles":
            enveloppe.tuiles(HANDLE, p.get("hub") or "films")
        else:
            liste(p)
    except Exception as e:                           # ne jamais planter Kodi
        xbmc.log("[plugin.video.mes.suggestions] erreur : %r" % (e,), xbmc.LOGERROR)
        if HANDLE >= 0:
            xbmcplugin.endOfDirectory(HANDLE, succeeded=False)


main()
