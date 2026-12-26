# -*- coding: utf-8 -*-
"""ce_soir.py : « Ce soir » et « Prêt pour ce soir » (chantier fonctions-20261225).

Ce soir : pour chaque groupe (chaque adulte seul, les adultes ensemble, avec les enfants) et chaque durée (un épisode, moins de 1 h 30,
2 h, soirée longue), dix titres de la médiathèque classés, chacun avec sa raison en une phrase. Goûts mesurés (usage/scores-<profil>),
séances commencées et suites prêtes (reprises), arrivées récentes, Ma liste, prochain volet d'une saga. Jamais un titre déjà vu par
le profil (sauf reprise), refusé (« Pas pour moi », note « Je n'aime pas ») ; avec les enfants : seulement des titres dont la
classification est connue et adaptée.
Prêt pour ce soir : état vérifié SANS RIEN LANCER, à partir de ce qui est déjà mesuré : veille des liens (data/liens/etat.json), pistes
mesurées (pistes-audio.json) et sous-titres relevés (mediatheque-filtres.json, series-releve.json), selon la règle de langue du titre."""
import datetime, itertools

import fonctions_commun as F

CRENEAUX = [("episode", "Un épisode", 0, 60), ("court", "Moins de 1 h 30", 60, 90), ("deux_heures", "2 h", 90, 125),
            ("soiree", "Toute la soirée", 125, 400)]
PAR_LISTE = 10
VO_REGLES = ("vo-stfr", "anime")
LANGUE_NOM = {"eng": "anglaise", "fre": "française", "jpn": "japonaise", "kor": "coréenne", "spa": "espagnole", "ger": "allemande",
              "ita": "italienne", "dan": "danoise", "swe": "suédoise", "nor": "norvégienne"}


# ------------------------------------------------------------------------------------------------ prêt pour ce soir
def pret_film(D, tmdb, enfants=False):
    controles = []
    lien = next((v for v in (D.liens.get("titres") or {}).values() if v.get("type") == "film" and v.get("tmdb") == tmdb), None)
    if lien:
        ok = lien.get("etat") == "pret"
        q = datetime.datetime.fromtimestamp(lien.get("vu") or 0)
        controles.append({"quoi": "lien", "ok": ok, "texte": ("lien vérifié le %s à %s" % (q.strftime("%d/%m"), q.strftime("%H:%M"))) if ok
                          else "lien de streaming à revoir"})
    elif D.possede_film(tmdb):
        controles.append({"quoi": "fichier", "ok": True, "texte": "fichier sur le disque"})
    else:
        return None
    p = D.pistes_film.get(tmdb)
    if p:
        a = (p.get("attendue_enfants") if enfants else None) or p.get("attendue") or {}
        regle = p.get("regle")
        if enfants and a.get("langue") == "fre":
            regle = "francais"
        if p.get("repli"):
            controles.append({"quoi": "son", "ok": False, "texte": "pas de piste en version %s" % ("originale" if regle in VO_REGLES else "française")})
        else:
            vo = a.get("langue") and a.get("langue") == p.get("vo")
            controles.append({"quoi": "son", "ok": True, "texte": "%s %s" % ("VO" if vo else "VF" if a.get("langue") == "fre" else "piste",
                                                                               F.SON_COURT[F.palier_son(a.get("codec"), a.get("canaux"))][4:])})
        if regle in VO_REGLES and p.get("vo") != "fre":
            st = (D.filtres.get(str(tmdb)) or {}).get("sous_titres") or []
            controles.append({"quoi": "sous_titres", "ok": "fre" in st, "texte": "sous-titres français" if "fre" in st else "pas de sous-titres français"})
    else:
        controles.append({"quoi": "son", "ok": None, "texte": "pistes pas encore mesurées"})
    return _verdict(controles)


def pret_episode(D, tmdb, s, e):
    serie = D.series_tmdb.get(tmdb) or {}
    controles = []
    lien = next((v for v in (D.liens.get("titres") or {}).values() if v.get("type") == "saison" and v.get("tmdb") == tmdb and v.get("saison") == s), None)
    if lien:
        ok = lien.get("etat") == "pret" and not lien.get("episodes_morts")
        q = datetime.datetime.fromtimestamp(lien.get("vu") or 0)
        controles.append({"quoi": "lien", "ok": ok, "texte": ("lien vérifié le %s à %s" % (q.strftime("%d/%m"), q.strftime("%H:%M"))) if ok
                          else "lien de streaming à revoir"})
    rel = next((x for x in D.series_releve.values() if x.get("tvdb") == serie.get("tvdb")), None) if serie.get("tvdb") else None
    ep = None
    for sa in (rel or {}).get("saisons") or []:
        if sa.get("saison") == s:
            ep = next((x for x in sa.get("episodes") or [] if x.get("e") == e), None)
    if not ep or ep.get("etat") in ("absent", "absent_non_suivi", "a_venir"):
        controles.append({"quoi": "fichier", "ok": False, "texte": "épisode pas encore chez toi"})
        return _verdict(controles)
    if not lien:
        controles.append({"quoi": "fichier", "ok": True, "texte": "fichier sur le disque"})
    if ep.get("son"):
        controles.append({"quoi": "son", "ok": True, "texte": F.SON_COURT[F.palier_son(ep["son"])]})
    langues = ep.get("langues") or []
    regle = next((v.get("regle") for k, v in D.pistes.items() if v.get("type") == "episode" and v.get("titre") == serie.get("titre")), None)
    if regle in VO_REGLES:
        controles.append({"quoi": "sous_titres", "ok": bool(ep.get("st_fr")), "texte": "sous-titres français" if ep.get("st_fr") else "pas de sous-titres français"})
    elif regle and "fre" not in langues and langues:
        controles.append({"quoi": "son", "ok": False, "texte": "pas de piste française"})
    return _verdict(controles)


def _verdict(controles):
    ko = [c for c in controles if c["ok"] is False]
    if ko:
        ligne = "À régler : " + ", ".join(c["texte"] for c in ko) + "."
    else:
        ligne = "Prêt : " + ", ".join(c["texte"] for c in controles) + "."
    return {"pret": not ko and all(c["ok"] for c in controles), "ligne": ligne[0] + ligne[1:], "controles": controles,
            "verifie": F.date_courte(F.aujourdhui())}


# ------------------------------------------------------------------------------------------------ ce soir
def groupes(D):
    out = [{"id": p["id"], "libelle": "%s seul%s" % (p["nom"], ""), "profils": [p["id"]], "enfants": False} for p in D.adultes]
    for a, b in itertools.combinations(D.adultes, 2):
        out.append({"id": "%s+%s" % (a["id"], b["id"]), "libelle": "%s et %s" % (a["nom"], b["nom"]), "profils": [a["id"], b["id"]], "enfants": False})
    if D.enfant:
        out.append({"id": "famille", "libelle": "Avec les enfants", "profils": [p["id"] for p in D.adultes] + [D.enfant["id"]], "enfants": True})
    return out


def _confiance(D, pid):
    g = ((D.gouts.get("profils") or {}).get(pid) or {})
    return g.get("signaux") or 0, g.get("confiance") or "faible"


def calculer(D, sagas_res=None, reprises_res=None, ensemble_res=None):
    auj = D.auj
    # « À voir ensemble » : titres ACCEPTÉS par les deux, que ni l'un ni l'autre n'a vus, proposés d'abord au groupe du couple ; une proposition
    # sans réponse (etat « propose ») ne passe pas devant (lot ensemble2 du 26/12, même règle que la page)
    ens = {(x["genre"], x["tmdb"]): x for x in (ensemble_res or {}).get("titres") or []
           if x.get("etat") == "accepte" and x.get("ni_l_un_ni_l_autre") and x.get("possede")}
    groupe_ens = (ensemble_res or {}).get("groupe")
    rep = (reprises_res or {}).get("profils") or {}
    prochains = {}
    for s in (sagas_res or {}).get("sagas") or []:
        for pid, x in s["profils"].items():
            if x.get("prochain") and (x.get("vus") or 0) > 0:
                prochains.setdefault(pid, {})[x["prochain"]] = s["nom"]
    films = [t for t in (D.radarr or {}) if D.possede_film(t)] or list(D.col)
    infos = {t: D.film(t) for t in films}
    out, pret = {}, {}
    G = groupes(D)
    for g in G:
        pids = g["profils"] if not g["enfants"] else [D.enfant["id"]]
        adultes = [p for p in g["profils"] if p != (D.enfant or {}).get("id")]
        conf = {p: _confiance(D, p) for p in adultes}
        mince = [p for p in adultes if conf[p][0] < 10]
        forts = [p for p in adultes if conf[p][0] >= 10]
        note_conf = None
        if len(adultes) == 1 and mince and not g["enfants"]:
            note_conf = "Je connais encore mal tes goûts : ces idées s'affineront à mesure que tu regardes et notes."
        if g["enfants"]:
            note_conf = "Seulement des titres adaptés aux enfants : classification connue, au plus « 12 ans », jamais vus par le profil Enfants."
        elif len(adultes) > 1 and mince and forts:
            noms = {p["id"]: p["nom"] for p in D.profils}
            note_conf = "Surtout d'après les goûts de %s : ceux de %s sont encore mal connus." % (
                " et ".join(noms[p] for p in forts), " et ".join(noms[p] for p in mince))
        res = {}
        for cid, clib, dmin, dmax in CRENEAUX:
            cands = []
            # reprises et suites (séries) d'abord
            if g["id"] == groupe_ens and cid in ("episode", "court"):
                for (genre, t), x in ens.items():
                    if genre == "tv":
                        d = (D.series_tmdb.get(t) or {}).get("duree") or None
                        cands.append((170, {"genre": "tv", "tmdb": t, "titre": x["titre"], "affiche": x["affiche"], "duree_min": d, "episode": None,
                                            "raison": "Sur votre liste à voir ensemble, proposée par %s : vous ne l'avez vue ni l'un ni l'autre." % (x["propose_par"]["nom"] or "l'un de vous"),
                                            "source": "ensemble"}))
            for pid in g["profils"]:
                for r in rep.get(pid) or []:
                    if g["enfants"] and not r.get("enfants"):
                        continue
                    if r["type"] == "reprendre" and r.get("reste_min") and (r["reste_min"] <= dmax or cid == "soiree"):
                        cands.append((200, {"genre": r["genre"], "tmdb": r["tmdb"], "titre": r["titre"], "affiche": r["affiche"], "duree_min": r["reste_min"],
                                            "episode": r.get("episode"), "raison": "Tu l'as commencé %s : il te reste %s." % (r["quand_txt"], F.duree_txt(r["reste_min"])),
                                            "source": "reprendre"}))
                    elif r["type"] == "suite" and r.get("pret") and cid in ("episode", "court"):
                        d = (D.series_tmdb.get(r["tmdb"]) or {}).get("duree") or None
                        cands.append((150, {"genre": "tv", "tmdb": r["tmdb"], "titre": r["titre"], "affiche": r["affiche"], "duree_min": d,
                                            "episode": r["episode"], "raison": "%s%s" % (r["phrase"], " (%s)" % F.duree_txt(d) if d else ""),
                                            "source": "suite"}))
            if cid != "episode":
                for t, f in infos.items():
                    d = f["duree_min"] or 0
                    if not (dmin < d <= dmax) or not f["titre"]:
                        continue
                    if g["enfants"] and not f["enfants"]:
                        continue
                    if any(D.vus.vu(p, "movie", t) for p in pids if p in g["profils"]) or any(D.vus.vu(p, "movie", t) for p in adultes if len(adultes) > 1):
                        continue
                    if any("movie:%d" % t in D.ignores.get(p, set()) or D.notes.get((p, "movie", t), 9) < 3 for p in g["profils"]):
                        continue
                    scores = [(D.scores.get(p, {}).get("film-%d" % t) or {}) for p in adultes]
                    base = (f["note"] or 5) * 6 if (f["votes"] or 0) >= 50 else 30
                    if g["enfants"]:
                        sc, rai = base + (10 if "Familial" in f["genres"] else 0), None
                    elif len(adultes) == 1:
                        sc, rai = (scores[0].get("score") or base * 0.8), scores[0].get("raison")
                    else:
                        vals = [x.get("score") for x in scores if x.get("score")]
                        sc = (sum(vals) / len(vals)) if vals else base * 0.8
                        if len(vals) == len(adultes):
                            sc += 5
                        rai = "Aucun de vous deux ne l'a vu"
                        if vals:
                            i_ = max(range(len(scores)), key=lambda i: scores[i].get("score") or 0)
                            nom = next(p["nom"] for p in D.profils if p["id"] == adultes[i_])
                            r_ = (scores[i_].get("raison") or "").replace("Parce que tu as aimé", "%s a aimé" % nom).replace(
                                "Parce que tu as vu", "%s a vu" % nom).replace("Parce que tu as noté", "%s a noté" % nom)
                            rai += (" ; " + r_) if r_ else "."
                        else:
                            rai += "."
                    src = "gouts"
                    if any(D.dans_ma_liste(p, "movie", t) for p in g["profils"]):
                        sc += 12
                        rai, src = "Dans ta liste" + (" ; " + rai[0].lower() + rai[1:] if rai else "."), "ma_liste"
                    if g["id"] == groupe_ens and ("movie", t) in ens:
                        sc += 25
                        rai, src = "Sur votre liste à voir ensemble, proposé par %s : vous ne l'avez vu ni l'un ni l'autre." % (
                            ens[("movie", t)]["propose_par"]["nom"] or "l'un de vous"), "ensemble"
                    sag = next((prochains[p][t] for p in g["profils"] if t in prochains.get(p, {})), None)
                    if sag and src != "ensemble":
                        sc += 10
                        rai, src = "Le prochain de la saga « %s »." % sag, "saga"
                    if f["ajout"] and (auj - (F.jour(f["ajout"]) or auj)).days <= 10 and src != "ensemble":
                        sc += 8
                        if src == "gouts":
                            rai = "Arrivé chez toi %s" % ("aujourd'hui" if f["ajout"] == auj.isoformat() else "le %s" % F.date_fr(f["ajout"])) + (
                                " ; " + rai[0].lower() + rai[1:] if rai else ".")
                            src = "arrive"
                    if not rai:
                        if g["enfants"]:
                            rai = "Pour toute la famille : classé %s%s." % ("tous publics" if (f["cert"] or "").lower() in ("tp", "u", "g", "al") else "« %s »" % f["cert"],
                                                                         ", noté %s sur 10" % str(round(f["note"], 1)).replace(".", ",") if f["note"] else "")
                        else:
                            rai = "Bien noté (%s sur 10), jamais vu." % str(round(f["note"] or 0, 1)).replace(".", ",")
                    if not rai.endswith("."):
                        rai += "."
                    cands.append((sc, {"genre": "movie", "tmdb": t, "titre": f["titre"], "affiche": f["affiche"], "duree_min": d, "episode": None,
                                       "raison": rai, "source": src, "saga": (f.get("saga") or {}).get("id")}))
            cands.sort(key=lambda c: -c[0])
            vus_cle, sagas_vues, liste = set(), set(), []
            for sc, c in cands:
                k = (c["genre"], c["tmdb"])
                if k in vus_cle or (c.get("saga") and c["saga"] in sagas_vues):
                    continue
                vus_cle.add(k)
                if c.get("saga"):
                    sagas_vues.add(c["saga"])
                q = D.qualite_film(c["tmdb"]) if c["genre"] == "movie" else None
                c["ligne"] = " · ".join(x for x in (F.duree_txt(c["duree_min"]), q and q["image"] and F.LIB_IMAGE[q["image"]]) if x)
                c["score"] = int(min(99, sc)) if sc < 150 else 99
                c.pop("saga", None)
                c["rang"] = len(liste) + 1
                c["trois_autres"] = 4 <= c["rang"] <= 6
                liste.append(c)
                if len(liste) >= PAR_LISTE:
                    break
            for c in liste[:3]:
                cle = "%s-%d%s" % ("film" if c["genre"] == "movie" else "serie", c["tmdb"],
                                   ":" + c["episode"] if c.get("episode") else ":enfants" if g["enfants"] else "")
                if cle not in pret:
                    if c["genre"] == "movie":
                        v = pret_film(D, c["tmdb"], g["enfants"])
                    else:
                        import re
                        m = re.match(r"S(\d+)E(\d+)", c.get("episode") or "")
                        v = pret_episode(D, c["tmdb"], int(m.group(1)), int(m.group(2))) if m else None
                    if v:
                        pret[cle] = v
                c["pret_cle"] = cle if cle in pret else None
            res[cid] = liste
            if g["id"] == groupe_ens and ensemble_res:
                for c in liste:
                    x = next((y for y in ensemble_res["titres"] if (y["genre"], y["tmdb"]) == (c["genre"], c["tmdb"]) and y.get("etat") == "accepte"), None)
                    if x and (not x["ce_soir"] or c["rang"] < x["ce_soir"]["rang"]):
                        x["ce_soir"] = {"groupe": g["id"], "creneau": cid, "rang": c["rang"]}
        out[g["id"]] = {"libelle": g["libelle"], "profils": g["profils"], "enfants": g["enfants"], "confiance": note_conf, "creneaux": res}
    # « Prêt pour ce soir » aussi pour Ma liste et les reprises
    for p in D.profils:
        for x in D.ma_liste.get(p["id"]) or []:
            if x.get("type") == "movie" and str(x.get("tmdb") or "").isdigit() and "film-%s" % x["tmdb"] not in pret:
                v = pret_film(D, int(x["tmdb"]))
                if v:
                    pret["film-%s" % x["tmdb"]] = v
        for r in rep.get(p["id"]) or []:
            if r["genre"] == "tv" and r.get("episode"):
                import re
                m = re.match(r"S(\d+)E(\d+)", r["episode"])
                cle = "serie-%d:%s" % (r["tmdb"], r["episode"])
                if m and cle not in pret:
                    pret[cle] = pret_episode(D, r["tmdb"], int(m.group(1)), int(m.group(2)))
    ce_soir = {"genere": F.date_courte(auj), "maj": int(F.maintenant()), "valable_jusqu_a": "prochain calcul (06:35 et 17:25)",
               "creneaux": [{"id": c[0], "libelle": c[1], "max_min": c[3]} for c in CRENEAUX],
               "groupes": [{"id": g["id"], "libelle": g["libelle"], "profils": g["profils"], "enfants": g["enfants"]} for g in G],
               "forme": "propositions{groupe: {libelle, profils[], enfants, confiance (phrase)|null, creneaux{episode|court|deux_heures|soiree: "
                        "[{genre movie|tv, tmdb, titre, affiche, duree_min, episode SxxEyy|null, raison, ligne, source reprendre|suite|ensemble|ma_liste|saga|arrive|gouts, "
                        "score 0-99, rang 1-10, trois_autres (rangs 4 à 6), pret_cle (clé dans pret.json)|null}]}}}",
               "propositions": out}
    pret_json = {"genere": F.date_courte(auj), "maj": int(F.maintenant()),
                 "regle": "Rien n'est lancé : lien d'après la veille des liens (dernière vérification), son et sous-titres d'après les mesures déjà faites, "
                          "selon la règle de langue du titre (VO sous-titrée, animé, français).",
                 "forme": "titres{film-<tmdb> | serie-<tmdb>:SxxEyy: {pret bool, ligne (phrase), controles[{quoi lien|fichier|son|sous_titres, ok bool|null, texte}], verifie}}",
                 "titres": {k: v for k, v in pret.items() if v}}
    return ce_soir, pret_json
