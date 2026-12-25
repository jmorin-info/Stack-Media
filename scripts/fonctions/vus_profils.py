# -*- coding: utf-8 -*-
"""vus_profils.py (coherence-20261225) : un fichier par profil, vus/<profil>.json, tiré de LA fonction « vus » (fonctions_commun.Vus, règle
REGLE_VUS) : films et épisodes vus sans doublon, temps réellement mesuré, dernier épisode vu et prochain épisode. Aucun réseau.
Contrat pour la page : plan/coherence-20261225/CONTRAT-VUS.md. Dates en epoch (midi quand seul le jour est connu)."""
import datetime, os

import fonctions_commun as F

FORME = ("totaux{films_vus, episodes_vus, series_commencees, series_finies, temps_s, temps_films_s, temps_episodes_s, temps_non_identifie_s} ; "
         "films[{cle, tmdb, titre, annee, enfants, chez_toi, quand (epoch)|null, origine, temps_s}] ; series[{cle, tmdb|null, tvdb|null, titre, enfants, chez_toi, "
         "vus, vus_presents, presents, finie, temps_s, quand (epoch)|null, dernier_vu{s, e}, prochain{s, e, etat reprendre|chez_toi|pas_chez_toi|a_venir, "
         "date (epoch)|null, libelle}|null, episodes[{s, e, quand (epoch)|null, origine, temps_s}]}] ; "
         "origine : journal (séance mesurée), tele (compté lu par la télé), marque (geste « vu »), note")
ORDRE = ("journal", "tele", "sauvegarde", "marque", "note")


def _ep(j, h=12):
    j = F.jour(j) if not isinstance(j, datetime.date) else j
    return int(datetime.datetime.combine(j, datetime.time(h)).timestamp()) if j else None


def _preuve(V, pid, k):
    """(origine, epoch|None) : la preuve la plus sûre, et la date de la dernière lecture réelle (sinon du geste)."""
    L = V.preuves.get(pid, {}).get(k) or []
    src = min((x["src"] for x in L), key=ORDRE.index)
    j, t = V.derniere_lecture(pid, k)
    if not j:
        t = max((x["t"] or _ep(x["jour"]) or 0) for x in L) or None
    return ("tele" if src == "sauvegarde" else src), t or _ep(j)


def prochain(D, pid, t):
    """Épisode à regarder après le plus avancé des épisodes vus : None si rien n'est vu ou si rien ne suit."""
    V, pre = D.vus, "tv:%d:" % t
    par = V.par.get(pid, {})
    se = lambda k: tuple(int(x) for x in k.split(":")[2:])
    vus = [se(k) for k, v in par.items() if k.startswith(pre) and v == "vu" and se(k)[0] > 0]
    ec = [(V.quand.get((pid, k)), se(k), v) for k, v in par.items() if k.startswith(pre) and isinstance(v, tuple) and se(k)[0] > 0]
    der = max(vus) if vus else None
    nom = lambda s, e: "S%d É%d" % (s, e)
    ec = [x for x in ec if not der or x[1] > der]
    if ec:
        _, (s, e), v = max(ec, key=lambda x: (x[0], x[1]))
        return {"s": s, "e": e, "etat": "reprendre", "date": None, "libelle": "Reprendre %s, reste %s" % (nom(s, e), F.duree_txt(max(1, v[3])))}
    if not der:
        return None
    dates = {(x["s"], x["e"]): x.get("date") for x in D.calendrier if x.get("serie") == (D.series_tmdb.get(t) or {}).get("id")}
    for (s, e), etat in sorted(V.episodes.get(t, {}).items()):
        if s > 0 and (s, e) > der:
            j = F.jour(dates.get((s, e)))
            if etat in F.PRESENT:
                return {"s": s, "e": e, "etat": "chez_toi", "date": None, "libelle": "Prochain épisode : %s" % nom(s, e)}
            if etat == "a_venir":
                return {"s": s, "e": e, "etat": "a_venir", "date": _ep(j), "libelle": "Prochain épisode : %s%s" % (nom(s, e), " le %s" % F.date_fr(j) if j else ", date à venir")}
            return {"s": s, "e": e, "etat": "pas_chez_toi", "date": None, "libelle": "Suite pas encore chez toi : %s" % nom(s, e)}
    return None


def calculer(D):
    V = D.vus
    rel = {int(s["tmdb"]): s for s in (F.lire_json(os.path.join(F.DATA, "biblio-releve.json"), {}) or {}).get("series") or [] if str(s.get("tmdb") or "").isdigit()}
    noms_j = {int(x["tmdb_serie"]): x.get("serie") for x in V.J if x.get("tmdb_serie")}
    out = {}
    for p in D.profils:
        pid = p["id"]
        films, series = [], {}
        for k, v in V.par.get(pid, {}).items():
            m = k.split(":")
            if v != "vu" or (m[0] == "tv" and len(m) != 4):
                continue
            src, q = _preuve(V, pid, k)
            tps = V.temps.get((pid, k), 0)
            if m[0] == "movie":
                f = D.film(int(m[1]))
                if not p.get("enfant") or f["enfants"]:
                    films.append({"cle": "film-%s" % m[1], "tmdb": int(m[1]), "titre": f["titre"], "annee": f["annee"], "enfants": f["enfants"],
                                  "chez_toi": f["possede"], "quand": q, "origine": src, "temps_s": tps})
            else:
                series.setdefault(int(m[1]), []).append({"s": int(m[2]), "e": int(m[3]), "quand": q, "origine": src, "temps_s": tps})
        L = []
        for t, eps in series.items():
            x = D.serie(t)
            if p.get("enfant") and not x["enfants"]:
                continue
            eps.sort(key=lambda e: (e["s"], e["e"]))
            pres = {se for se in V.presents(t) if se[0] > 0}
            vus = {(e["s"], e["e"]) for e in eps if e["s"] > 0}
            n = len(pres) or (rel.get(t) or {}).get("total") or 0          # série connue de la télé seulement
            vp = len(vus & pres) if pres else len(vus)
            reelles = [e["quand"] for e in eps if e["origine"] in ("journal", "tele") and e["quand"]] or [e["quand"] for e in eps if e["quand"]]
            tps = sum(v for (q_, k), v in V.temps.items() if q_ == pid and k.startswith("tv:%d:" % t))
            der = max(vus) if vus else None
            L.append({"cle": F.cle_serie(t), "tmdb": t if t > 0 else None, "tvdb": (D.series_tmdb.get(t) or {}).get("tvdb"),
                      "titre": x["titre"] or (rel.get(t) or {}).get("titre") or noms_j.get(t), "enfants": x["enfants"], "chez_toi": bool(n), "vus": len(vus), "vus_presents": vp, "presents": n,
                      "finie": bool(n) and vp >= n, "temps_s": tps, "quand": max(reelles) if reelles else None,
                      "dernier_vu": {"s": der[0], "e": der[1]} if der else None, "prochain": prochain(D, pid, t), "episodes": eps})
        tri = lambda x: (-(x["quand"] or 0), x["titre"] or "")
        films.sort(key=tri)
        L.sort(key=tri)
        tf = sum(v for (q_, k), v in V.temps.items() if q_ == pid and k.startswith("movie:"))
        te = sum(v for (q_, k), v in V.temps.items() if q_ == pid and k.startswith("tv:"))
        tn = sum(F.temps_mesure(x) for x in V.J if x.get("qui") == pid and not (
            x.get("type") == "movie" and x.get("tmdb") or x.get("type") == "episode" and x.get("tmdb_serie") and x.get("s") is not None and x.get("e") is not None))
        out[pid] = {"profil": pid, "maj": int(F.maintenant()), "regle": F.REGLE_VUS, "forme": FORME,
                    "totaux": {"films_vus": len(films), "episodes_vus": sum(x["vus"] for x in L), "series_commencees": len(L),
                               "series_finies": sum(1 for x in L if x["finie"]), "temps_s": tf + te, "temps_films_s": tf, "temps_episodes_s": te,
                               "temps_non_identifie_s": tn},
                    "films": films, "series": L}
    return out
