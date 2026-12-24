# -*- coding: utf-8 -*-
"""Composition de la liste de lecture « comme au cinéma » : [ouverture] + bandes-annonces + [intro son] + [film].

Intro choisie selon le film qui suit (détails de flux de la bibliothèque Kodi, puis nom du fichier) :
  Dolby Vision + Atmos -> intro_dv_atmos ; Atmos -> intro_atmos ; DTS:X -> intro_dtsx ; sinon (et en repli de chacune) -> intro_neutre."""
import re

import xbmc
import xbmcgui

from seance_commun import element, rpc, log, NOM, chemin_clip, reglage_bool

ATMOS = re.compile(r"atmos|truehd_atmos|ddp_atmos|\bjoc\b", re.I)
DTSX = re.compile(r"dts.?x\b|dtshd_ma_x|dts_x|dtsx", re.I)
DV = re.compile(r"dolbyvision|dolby.?vision|\bdovi\b|\bdv\b", re.I)


def format_film(movieid, fichier=""):
    """-> {"atmos": bool, "dtsx": bool, "dv": bool} d'après streamdetails (Kodi 21 : codecs truehd_atmos, eac3_ddp_atmos, dtshd_ma_x…)."""
    atmos = dtsx = dv = False
    try:
        d = rpc("VideoLibrary.GetMovieDetails", {"movieid": int(movieid), "properties": ["streamdetails", "file"]})["moviedetails"]
        sd = d.get("streamdetails") or {}
        codecs = " ".join(str(a.get("codec") or "") for a in sd.get("audio") or [])
        hdr = " ".join(str(v.get("hdrtype") or "") for v in sd.get("video") or [])
        fichier = fichier or d.get("file") or ""
        atmos, dtsx, dv = bool(ATMOS.search(codecs)), bool(DTSX.search(codecs)), bool(DV.search(hdr))
    except Exception as e:
        log("détails du film %s illisibles (%s) : repli sur le nom du fichier" % (movieid, e))
    nom = fichier.rsplit("/", 1)[-1]
    atmos = atmos or bool(ATMOS.search(nom))
    dtsx = dtsx or bool(DTSX.search(nom))
    dv = dv or bool(re.search(r"[.\s\-\[](dv|dovi|dolby.?vision)[.\s\-\]]", nom, re.I))
    return {"atmos": atmos, "dtsx": dtsx, "dv": dv}


def choisir_intro(m, fmt, station=True):
    """Station injoignable : seules les intros présentes dans le dossier local de la box sont retenues."""
    c = (m or {}).get("clips") or {}
    ordre = []
    if fmt.get("dv") and fmt.get("atmos"):
        ordre.append("intro_dv_atmos")
    if fmt.get("atmos"):
        ordre.append("intro_atmos")
    if fmt.get("dtsx"):
        ordre.append("intro_dtsx")
    ordre.append("intro_neutre")
    for k in ordre:
        if c.get(k, {}).get("chemin_smb") and (station or not chemin_clip(c[k]).startswith("smb://")):
            return k, c[k]
    return None, None


def clip_item(nom, clip, libelle, chemin=None):
    li = xbmcgui.ListItem(label=libelle, path=chemin or clip["chemin_smb"], offscreen=True)
    tag = li.getVideoInfoTag()
    tag.setTitle(libelle)
    tag.setMediaType("video")
    li.setProperty("seance.cinema", "1")
    li.setProperty("seance.clip", nom)
    li.setContentLookup(False)
    return li


def composer(m, bandes, avec_ouverture, avec_intro, film=None, station=True):
    """Remplit la liste de lecture vidéo. film = {"movieid", "file", "titre"} ou None (séance seule).
    -> (playlist, nombre d'éléments AVANT le film, liste des éléments décrits pour le service)."""
    pl = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
    pl.clear()
    try:
        pl.unshuffle()
    except Exception:
        pass
    desc = []
    clips = (m or {}).get("clips") or {}
    if bandes and avec_ouverture and clips.get("ouverture", {}).get("chemin_smb"):
        c = chemin_clip(clips["ouverture"])
        if station or not c.startswith("smb://"):
            pl.add(c, clip_item("ouverture", clips["ouverture"], "%s · Prochainement" % NOM, c))
            desc.append({"genre": "ouverture"})
    for i, x in enumerate(bandes, 1):
        pl.add(x["chemin_smb"], element(x, i, len(bandes)))
        desc.append({"genre": "bande", "x": x})
    if avec_intro and film and not film.get("episodeid"):      # épisode : pas d'intro son (ouverture + bandes-annonces seulement)
        k, clip = choisir_intro(m, format_film(film["movieid"], film.get("file", "")), station)
        if clip:
            ann = clips.get("annonce") or clips.get("intro_neutre") or {}   # intro-neutre = lien vers le carton « annonce »
            if k != "intro_neutre" and ann.get("chemin_smb") and reglage_bool("annonce", True):
                # carton « Votre film va commencer · Bonne séance » avant une intro Dolby/DTS (l'intro neutre EST ce carton)
                ca = chemin_clip(ann)
                if station or not ca.startswith("smb://"):
                    pl.add(ca, clip_item("annonce", ann, "Bonne séance", ca))
                    desc.append({"genre": "annonce"})
            c = chemin_clip(clip)
            pl.add(c, clip_item(k, clip, "Bonne séance", c))
            desc.append({"genre": "intro", "clip": k})
            log("intro retenue : %s (%s)" % (k, "locale" if not c.startswith("smb://") else "Samba"))
    n_avant = len(desc)
    if film and n_avant:
        # le film est ajouté comme ÉLÉMENT DE BIBLIOTHÈQUE (movieid) : fiche, reprise, « vu » et pistes gérés par Kodi comme d'habitude
        rpc("Playlist.Add", {"playlistid": 1, "item": {"episodeid": int(film["episodeid"])} if film.get("episodeid") else {"movieid": int(film["movieid"])}})
        desc.append({"genre": "film"})
    return pl, n_avant, desc
