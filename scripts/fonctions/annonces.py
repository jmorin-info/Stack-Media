# -*- coding: utf-8 -*-
"""annonces.py : suites de sagas et saisons annoncées (chantier fonctions-20261225, point 3 du 25/12, nuit). Aucun réseau.

Source unique : data/sorties/dates.json (veille des dates, contrat plan/ia-autour-20261225/dates/CONTRAT.md) : `a_venir_connu[]`
(suites des sagas possédées, saisons à venir) et `titres[cle]` (dates de salle, LA date en vidéo annoncée ou estimée).
Rien n'est demandé ni cherché ici : ce sont des phrases et des dates pour la page. Toute date écrite est un nombre (epoch).
Lecture tolérante : un champ absent ou d'un autre type se lit « inconnu », jamais d'exception ; fichier absent : listes vides."""
import re

import fonctions_commun as F
import calendrier as CAL


def _n(x):
    return int(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _salle(D, cle, tmdb):
    """Date de salle à dire : France d'abord, puis États-Unis, puis première mondiale -> {t, pays_nom}|None."""
    vd = [x for x in CAL.veille(D, cle).get("dates") or [] if isinstance(x, dict) and x.get("type") == "salle" and CAL._jour_ep(x.get("t"))
          and x.get("douteuse") is not True]
    loc = D.dates_film(tmdb)
    for z, nom in (("fr", "France"), ("us", "États-Unis"), ("monde", None)):
        x = next((x for x in vd if x.get("zone") == z), None)
        if x:
            return {"t": int(x["t"]), "pays_nom": nom or (x.get("pays_nom") if isinstance(x.get("pays_nom"), str) else None)}
        d = loc.get("salle_" + z)
        if d:
            return {"t": CAL._ep(d["date"] if isinstance(d, dict) else d), "pays_nom": nom or (d.get("pays_nom") if isinstance(d, dict) else None)}
    return None


def _video(D, cle, tmdb):
    """LA date en vidéo : annoncée (grands marchés d'abord, règle du calendrier) ou estimée par la veille -> {t, t_min, t_max, estimee, pays_nom}|None."""
    dates = D.dates_film(tmdb)
    est = CAL.estimation(D, cle, dates)
    if est:
        return {"t": est["t"], "t_min": est["t_min"], "t_max": est["t_max"], "estimee": True, "pays_nom": None}
    mar = CAL.marches(D, cle, dates)
    av = (mar or {}).get("avant")
    if av and CAL._ep(av["date"]):
        return {"t": CAL._ep(av["date"]), "t_min": None, "t_max": None, "estimee": False, "pays_nom": av.get("pays_nom")}
    return None


def _le(t):
    return F.date_fr(CAL._jour_ep(t))


def titre_fr(D, t, brut):
    """Le titre du calendrier (français), partout (coherence-20261225, constat 2.4) ; « Untitled … Sequel » dit en français."""
    titre = D.film(t)["titre"] or brut
    m = re.match(r"^Untitled (?:(?:Second|Third|Fourth|Fifth|Sixth) )?(.+?)(?: (?:Sequel|Film|Movie|Project))+$", titre, re.I)
    return "Suite de « %s » (titre à venir)" % m.group(1) if m else titre


def suites(D):
    """Suites annoncées des sagas possédées, pas encore sorties en vidéo et pas chez toi, la plus proche d'abord.
    -> [{cle, tmdb, titre, annee, saga_nom, salle{t, pays_nom}|None, video{t, t_min, t_max, estimee, pays_nom}|None, t (epoch de la prochaine
         date à dire)|None, estimee (cette date est l'estimation), dans_radarr, quand (« en salle le…, en vidéo vers le… (date estimée) »)}]"""
    out, vus = [], set()
    maintenant = CAL._ep(D.auj.isoformat())
    for x in getattr(D, "a_venir_connu", None) or []:
        if not isinstance(x, dict) or x.get("sorte") != "suite" or _n(x.get("tmdb")) is None or not isinstance(x.get("titre"), str):
            continue
        t = _n(x["tmdb"])
        if t in vus or x.get("deja_en_video") is True or D.possede_film(t):
            continue
        vus.add(t)
        cle = "film-%d" % t
        salle, video = _salle(D, cle, t), _video(D, cle, t)
        if video and not video["estimee"] and video["t"] <= maintenant:
            continue                               # déjà en vidéo dans un grand marché : un manquant, plus une annonce
        m = []
        if salle and salle["t"]:
            ou = " (%s)" % salle["pays_nom"] if salle.get("pays_nom") and salle["pays_nom"] != "France" else ""
            m.append(("en salle le %s%s" if salle["t"] > maintenant else "en salle depuis le %s%s") % (_le(salle["t"]), ou))
        if video:
            m.append("en vidéo vers le %s (date estimée)" % _le(video["t"]) if video["estimee"] else "en vidéo le %s" % _le(video["t"]))
        an = _n(x.get("annee"))
        if not m:
            m.append("pour %d, sans date précise" % an if an and an >= D.auj.year else "sans date pour l'instant")
        if salle and salle["t"] and salle["t"] > maintenant:
            quand, estimee = salle["t"], False
        elif video:
            quand, estimee = video["t"], video["estimee"]
        else:
            quand, estimee = (salle or {}).get("t"), False
        out.append({"cle": cle, "tmdb": t, "titre": titre_fr(D, t, x["titre"]), "annee": an, "saga_nom": x.get("saga") if isinstance(x.get("saga"), str) else None,
                    "salle": salle if salle and salle["t"] else None, "video": video, "t": quand, "estimee": estimee,
                    "dans_radarr": x.get("dans_radarr") is True, "quand": ", ".join(m)})
    out.sort(key=lambda a: (a["t"] is None, a["t"] or 0, a["titre"]))
    return out


def saisons(D):
    """Saisons à venir des séries suivies -> [{cle, tmdb, titre, saison, t (epoch de la première diffusion)|None, quand}]"""
    out, vus = [], set()
    for x in getattr(D, "a_venir_connu", None) or []:
        if not isinstance(x, dict) or x.get("sorte") != "saison" or _n(x.get("tmdb")) is None or not isinstance(x.get("titre"), str):
            continue
        t, sn, quand = _n(x["tmdb"]), _n(x.get("saison")), _n(x.get("t"))
        if t in vus:
            continue
        vus.add(t)
        j = CAL._jour_ep(quand) if quand else None
        nom = "saison %d" % sn if sn else "nouvelle saison"
        out.append({"cle": "serie-%d" % t, "tmdb": t, "titre": x["titre"], "saison": sn, "t": quand if j else None,
                    "quand": "%s le %s" % (nom, F.date_fr(j)) if j else "%s annoncée, sans date pour l'instant" % nom})
    out.sort(key=lambda a: (a["t"] is None, a["t"] or 0, a["titre"]))
    return out


def par_saga(sagas, liste):
    """Range les suites annoncées dans les sagas calculées : par identifiant de film (volet connu de la saga), sinon par nom de saga.
    -> ({id de saga: [suite]}, [suites sans saga])"""
    par_film, par_nom = {}, {}
    for s in sagas:
        for i in s.get("ordre_sortie") or []:
            par_film.setdefault(int(i), []).append(s["id"])
        par_nom.setdefault(F.norm(s.get("nom")), []).append(s["id"])
    out, reste = {}, []
    for a in liste:
        ids = par_film.get(a["tmdb"]) or par_nom.get(F.norm(a.get("saga_nom"))) or []
        for i in ids:
            out.setdefault(i, []).append(a)
        if not ids:
            reste.append(a)
    return out, reste


def carte_saga(a):
    """Forme écrite dans sagas.json : le prochain film annoncé d'une saga."""
    return {"cle": a["cle"], "tmdb": a["tmdb"], "titre": a["titre"], "annee": a["annee"], "salle": a["salle"], "video": a["video"], "t": a["t"],
            "estimee": a["estimee"], "dans_radarr": a["dans_radarr"],
            "phrase": "Prochain film annoncé : « %s », %s." % (a["titre"], a["quand"])}
