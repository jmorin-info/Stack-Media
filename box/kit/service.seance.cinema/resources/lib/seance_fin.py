# -*- coding: utf-8 -*-
"""Heure de fin de la séance et choix de la version (27/12/2026). Calculs seulement : aucun appel à Kodi, essayable hors de la box."""
import math
import re
import time

# durées des clips maison (s), mesurées sur la station le 27/12/2026 ; le catalogue des démos du manifeste passe avant pour les intros
CLIPS = {"ouverture": 5, "annonce": 6, "intro_neutre": 6, "intro_atmos": 110, "intro_dv_atmos": 110, "intro_dtsx": 50}
BANDE = 120                                # bande-annonce sans durée dans le manifeste
INTROS = {"intro_dv_atmos": "intro Dolby Atmos", "intro_atmos": "intro Dolby Atmos", "intro_dtsx": "intro DTS:X"}


def nombre(v):
    """Durée exploitable (> 0) ou 0."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return 0
    return v if 0 < v < 86400 else 0


def duree_film(det):
    """Durée (s) d'après les détails de la bibliothèque : fiche, sinon flux vidéo, sinon total du point de reprise ; 0 = inconnue."""
    flux = ((det or {}).get("streamdetails") or {}).get("video") or []
    essais = [(det or {}).get("runtime")] + [v.get("duration") for v in flux] + [((det or {}).get("resume") or {}).get("total")]
    return next((nombre(x) for x in essais if nombre(x)), 0)


def duree_clip(d, m):
    """Durée (s) d'un élément décrit par seance_liste.composer."""
    genre = d.get("genre")
    if genre == "bande":
        return nombre((d.get("x") or {}).get("duree_s")) or BANDE
    if genre == "intro":
        role = (d.get("clip") or "").replace("_", "-")
        for x in (m or {}).get("demos") or []:
            if role in (x.get("roles") or []) and nombre(x.get("duree_s")):
                return nombre(x["duree_s"])
        return CLIPS.get(d.get("clip"), CLIPS["intro_neutre"])
    return CLIPS.get(genre, 0)


def avant_film(desc, m):
    return sum(duree_clip(d, m) for d in desc if d.get("genre") != "film")


def duree_txt(s):
    mn = max(1, int(round(s / 60.0)))
    return "%d min" % mn if mn < 60 else "%d h %02d" % divmod(mn, 60)


def position_txt(s):
    h, mn = divmod(int(s) // 60, 60)
    return "%d h %02d" % (h, mn) if h else "%d min" % mn


def heure(debut, secondes):
    """« 22 h 47 », avec « (demain) » après minuit et « (heure d'hiver / d'été) » si l'heure change avant la fin. L'addition se fait en secondes
    absolues, puis time.localtime : le changement d'heure est donc compté. Minute entamée = minute suivante."""
    fin = math.ceil((debut + secondes) / 60.0) * 60
    a, b = time.localtime(debut), time.localtime(fin)
    notes = []
    if (a.tm_year, a.tm_yday) != (b.tm_year, b.tm_yday):
        notes.append("demain")
    if a.tm_isdst != b.tm_isdst:
        notes.append("heure d'été" if b.tm_isdst else "heure d'hiver")
    return "%d h %02d%s" % (b.tm_hour, b.tm_min, " (%s)" % ", ".join(notes) if notes else "")


def textes(maintenant, attente, desc, m, duree, reprise=0):
    """-> (ligne principale, ligne de détail) du carton. Durée inconnue : on donne l'heure de début du film, jamais une fin inventée."""
    avant = attente + avant_film(desc, m)
    n = sum(1 for d in desc if d.get("genre") == "bande")
    morceaux = ["%d bande%s-annonce%s" % (n, "s" if n > 1 else "", "s" if n > 1 else "")] if n else []
    morceaux += [INTROS[d["clip"]] for d in desc if d.get("genre") == "intro" and d.get("clip") in INTROS]
    suite = ["reprise à %s" % position_txt(reprise)] if reprise else []
    if duree > reprise:
        return "Fin vers " + heure(maintenant, avant + duree - reprise), " · ".join(morceaux + ["film de " + duree_txt(duree)] + suite)
    return "Début du film vers " + heure(maintenant, avant), " · ".join(morceaux + suite + ["durée inconnue, heure de fin non calculée"])


# ---------------------------------------------------------------- versions d'un même film (fiches séparées, même identifiant TMDb)
IMAX = re.compile(r"(?<![a-z0-9])imax(?![a-z0-9])", re.I)
LONGUE = re.compile(r"(?<![a-z])(version[ ._-]longue|extended|director'?s?[ ._-]cut|unrated)(?![a-z])", re.I)
DISQUE = re.compile(r"(?<![a-z])(remux|bdmv|iso)(?![a-z])", re.I)


def edition(fichier):
    nom = "/".join((fichier or "").replace("\\", "/").split("/")[-2:])
    return {"imax": bool(IMAX.search(nom)), "longue": bool(LONGUE.search(nom)), "disque": bool(DISQUE.search(nom))}


def largeur(det):
    return max([int(v.get("width") or 0) for v in ((det.get("streamdetails") or {}).get("video") or [])] or [0])


def classer(versions):
    """Ordre proposé (décisions du propriétaire du 24/12) : la source d'abord (un remux passe avant une diffusion en ligne, même IMAX), puis IMAX,
    puis version longue, puis la définition. Les autres restent proposées."""
    def cle(d):
        e = edition(d.get("file"))
        return (not e["disque"], not e["imax"], not e["longue"], -largeur(d))
    return sorted(versions, key=cle)


def version_txt(det):
    e = edition(det.get("file"))
    noms = [t for t, k in (("IMAX", "imax"), ("Version longue", "longue")) if e[k]] or ["Version cinéma"]
    if e["disque"]:
        noms.append("remux")
    if largeur(det):
        noms.append("4K" if largeur(det) > 2600 else "1080p" if largeur(det) > 1300 else "SD")
    d = duree_film(det)
    return " · ".join(noms + ([duree_txt(d)] if d else ["durée inconnue"]))
