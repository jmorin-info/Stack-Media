# -*- coding: utf-8 -*-
"""vus_profils.py (coherence-20261225) : un fichier par profil, vus/<profil>.json, tiré de LA fonction « vus » (fonctions_commun.Vus, règle
REGLE_VUS) : films et épisodes vus sans doublon, temps réellement mesuré, dernier épisode vu et prochain épisode. Aucun réseau.
Contrat pour la page : plan/coherence-20261225/CONTRAT-VUS.md. Dates en epoch (midi quand seul le jour est connu)."""
import datetime, os

import fonctions_commun as F
import regle_reprise

FORME = ("totaux{films_vus, episodes_vus, series_commencees, series_finies, temps_s, temps_films_s, temps_episodes_s, temps_non_identifie_s} ; "
         "films[{cle, tmdb, titre, annee, enfants, chez_toi, quand (epoch)|null, origine, temps_s}] ; series[{cle, tmdb|null, tvdb|null, titre, enfants, chez_toi, "
         "vus, vus_presents, presents, finie, temps_s, quand (epoch)|null, dernier_vu{s, e}, prochain{s, e, etat reprendre|chez_toi|pas_chez_toi|a_venir, "
         "date (epoch)|null, libelle, pct?, reste_min?, non_vus?}|null, episodes[{s, e, quand (epoch)|null, origine, temps_s}]}] ; "
         "entames[{genre movie|tv, tmdb, s|null, e|null, pct, t (epoch), pos, duree, reste_min}] (positions gardées, avant la règle regle_reprise.py) ; "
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


def _donnees_serie(D, pid, t):
    """(vus {(s, e): date|None}, entames {(s, e): position}, connus {(s, e): la|a_venir|absent}, dernière lecture réelle|None) pour regle_reprise."""
    V, pre = D.vus, "tv:%d:" % t
    se = lambda k: tuple(int(x) for x in k.split(":")[2:])
    cles = [k for k, v in V.par.get(pid, {}).items() if k.startswith(pre) and v == "vu"]
    vus = {se(k): _preuve(V, pid, k)[1] for k in cles}
    L = [q or _ep(j) for j, q in (V.derniere_lecture(pid, k) for k in cles) if j]
    connus = {k: "la" if etat in F.PRESENT else "a_venir" if etat == "a_venir" else "absent" for k, etat in V.episodes.get(t, {}).items()}
    return vus, {se(k): en for (q, k), en in V.entames.items() if q == pid and k.startswith(pre)}, connus, max(L, default=None)


def prochain(D, pid, t):
    """Épisode à regarder (règle commune : regle_reprise.choisir) ; None si rien n'est vu ni commencé, ou si rien ne suit."""
    vus, ents, connus, lecture = _donnees_serie(D, pid, t)
    p = regle_reprise.choisir(vus, ents, connus, lecture)
    if not p:
        return None
    dates = {(x["s"], x["e"]): x.get("date") for x in D.calendrier if x.get("serie") == (D.series_tmdb.get(t) or {}).get("id")}
    j = F.jour(dates.get((p["s"], p["e"]))) if p["etat"] == "a_venir" else None
    return dict(p, date=_ep(j), libelle=regle_reprise.libelle(p, F.duree_txt(p["reste_min"]) if p.get("reste_min") else "", F.date_fr(j) if j else ""))


def non_vus_avant(D, pid, t):
    """Nombre d'épisodes présents et non vus des saisons d'avant celle du dernier vu."""
    vus, _, connus, _ = _donnees_serie(D, pid, t)
    return len(regle_reprise.non_vus(vus, connus)[1])


def entames(D, pid, enfant=False):
    """Positions gardées du profil, avant la règle : la page la rejoue quand un geste ou une séance arrive après le calcul."""
    L = []
    for (q, k), en in D.vus.entames.items():
        if q == pid and regle_reprise.PCT_MIN <= en["pct"] < regle_reprise.PCT_MAX:
            m = k.split(":")
            if not enfant or (D.film if m[0] == "movie" else D.serie)(int(m[1]))["enfants"]:
                L.append(dict({"genre": m[0], "tmdb": int(m[1]), "s": int(m[2]) if m[0] == "tv" else None, "e": int(m[3]) if m[0] == "tv" else None}, **en))
    return sorted(L, key=lambda x: -x["t"])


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
                    "films": films, "series": L, "entames": entames(D, pid, bool(p.get("enfant")))}
    return out
