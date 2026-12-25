# -*- coding: utf-8 -*-
"""sante.py : santé de la médiathèque, lisible par un non-technicien, avec un point par jour (chantier fonctions-20261225).

Chiffres sourcés un par un (chaque ligne dit d'où elle vient) : fichiers mesurés (collections.json, pistes-audio.json, series-releve.json),
files de qualité (config/qualite/file-remux.json, file-son-animation.json, series-montee.json, remplacements-langue/etat.json),
remplacements (data/qualite/retours.json), veille des liens (data/liens/etat.json), place disque (intelligence/anticiper/espace.json).
Aucun réseau. L'historique est un point par jour (le dernier calcul du jour remplace le précédent du même jour), 400 jours gardés."""
import datetime, os

import fonctions_commun as F

VO_REGLES = ("vo-stfr", "anime")
MOTIFS = {
    "langue-inconnue": "la langue des pistes est à vérifier avant de chercher mieux",
    "pire": "une meilleure image est attendue",
    "qualite": "une meilleure image est attendue",
    "langue": "il manque la version originale ou la version française",
    "allegee": "la version compressée doit être remplacée par l'original",
    "integrite-audio": "le son du fichier est imparfait",
    "integrite-duree": "le fichier est incomplet",
    "sans-perte": "un son sans perte est attendu",
}
POURQUOI_ATTENTE = "Les recherches sont limitées chaque nuit (pour ne pas être bloqué par les sites) : la file avance de quelques titres par nuit."


def _repartition(paliers, libs):
    tot = sum(paliers.values()) or 1
    return [{"palier": k, "libelle": libs[k], "n": paliers.get(k, 0), "part": round(100.0 * paliers.get(k, 0) / tot, 1)}
            for k in sorted(libs, reverse=True) if paliers.get(k)]


def pct(a, b):
    return round(100.0 * a / b, 1) if b else 0.0


def calculer(D):
    auj = D.auj
    racine_q = os.path.join(F.RACINE, "config/qualite")
    # ---------------------------------------------------------------- films
    films = [t for t in D.radarr if D.possede_film(t)] or list(D.col)
    pi, ps, remux = {}, {}, 0
    vo_n = vo_ok = fr_n = fr_ok = 0
    for t in films:
        q = D.qualite_film(t)
        if q:
            pi[q["image"]] = pi.get(q["image"], 0) + 1
            ps[q["son"]] = ps.get(q["son"], 0) + 1
            remux += 1 if q["remux"] else 0
        else:
            pi[0] = pi.get(0, 0) + 1
            ps[0] = ps.get(0, 0) + 1
        p = D.pistes_film.get(t)
        if not p:
            continue
        langues = {x[1] for x in p.get("pistes") or [] if len(x) > 1} | set(p.get("langues") or [])
        if p.get("regle") in VO_REGLES and p.get("vo") != "fre":
            vo_n += 1
            st = (D.filtres.get(str(t)) or {}).get("sous_titres") or []
            vo_ok += 1 if (not p.get("repli") and (p.get("vo") in langues or not langues) and "fre" in st) else 0
        else:
            fr_n += 1
            fr_ok += 1 if (not p.get("repli") and ("fre" in langues or not langues)) else 0
    # ---------------------------------------------------------------- épisodes
    regle_serie = {}
    for v in D.pistes.values():
        if isinstance(v, dict) and v.get("type") == "episode" and v.get("titre"):
            regle_serie.setdefault(v["titre"], (v.get("regle"), v.get("vo")))
    ei, es = {}, {}
    ep_tot = ep_abs = ep_dessous = ep_venir = 0
    evo_n = evo_ok = 0
    for s in D.series_releve.values():
        regle, vo = regle_serie.get(s.get("titre"), (None, None))
        for sa in s.get("saisons") or []:
            for e in sa.get("episodes") or []:
                et = e.get("etat")
                if et == "absent":
                    ep_abs += 1
                    continue
                if et == "a_venir":
                    ep_venir += 1
                    continue
                if et not in ("au_niveau", "dessous"):
                    continue
                ep_tot += 1
                ep_dessous += 1 if et == "dessous" else 0
                img = e.get("image") or ""
                k = F.palier_image(F.hauteur_de(img), "Dolby Vision" in img, "HDR" in img)
                ei[k] = ei.get(k, 0) + 1
                k2 = F.palier_son(e.get("son")) if e.get("son") and not str(e.get("son")).startswith("Autre") else (
                    1 if str(e.get("son") or "").endswith(" 2") or str(e.get("son") or "").endswith(" 1") else 2 if e.get("son") else 0)
                es[k2] = es.get(k2, 0) + 1
                if regle in VO_REGLES and vo != "fre":
                    evo_n += 1
                    evo_ok += 1 if (e.get("st_fr") and (vo in (e.get("langues") or []) or not e.get("langues"))) else 0
    # ---------------------------------------------------------------- cette semaine
    il_y_a_7 = auj - datetime.timedelta(days=7)
    arrives = [t for t in films if (D.col.get(t) or {}).get("ajout") and F.jour(D.col[t]["ajout"]) and F.jour(D.col[t]["ajout"]) >= il_y_a_7]
    ret = F.lire_json(os.path.join(F.DATA, "qualite/retours.json"), {}) or {}
    remplaces = []
    for x in ret.get("films") or []:
        try:
            d = datetime.datetime.strptime(x.get("remplace_le") or "", "%d/%m/%Y").date()
        except ValueError:
            continue
        if d >= il_y_a_7:
            remplaces.append(x.get("titre"))
    rl = F.lire_json(os.path.join(racine_q, "remplacements-langue/etat.json"), {}) or {}
    seuil = F.maintenant() - 7 * 86400
    langue_faits = [k for k, v in (rl.get("titres") or {}).items() if v.get("statut") == "fait" and (v.get("quand") or 0) >= seuil]
    sm = F.lire_json(os.path.join(racine_q, "series-montee.json"), {}) or {}
    montees = [s.get("titre") for s in sm.get("series") or [] if s.get("etat") == "termine" and ((s.get("ticket") or {}).get("debut") or 0) >= seuil]
    # ---------------------------------------------------------------- ce qui attend
    fr = F.lire_json(os.path.join(racine_q, "file-remux.json"), {}) or {}
    par_motif = {}
    for x in fr.get("films") or []:
        if x.get("etat") in ("attente", "aucune", "langue-nuit", "envoye"):
            par_motif[x.get("motif")] = par_motif.get(x.get("motif"), 0) + 1
    attente = []
    regroup = {}
    for m, n in par_motif.items():
        lib = MOTIFS.get(m, "une meilleure version est attendue")
        regroup[lib] = regroup.get(lib, 0) + n
    for lib, n in sorted(regroup.items(), key=lambda kv: -kv[1]):
        attente.append({"quoi": "films", "n": n, "phrase": "%d film%s : %s." % (n, "s" if n > 1 else "", lib)})
    sa = F.lire_json(os.path.join(racine_q, "file-son-animation.json"), {}) or {}
    n_sa = sum(1 for x in sa.get("films") or [] if x.get("groupe") == "a-chercher")
    if n_sa:
        attente.append({"quoi": "films", "n": n_sa, "phrase": "%d dessins animés : la version française n'a pas le meilleur son ; une meilleure version est cherchée (%s par nuit)." % (
            n_sa, sa.get("par_nuit") or "quelques-uns")})
    n_sm = sum(1 for s in sm.get("series") or [] if s.get("etat") == "attente")
    if n_sm:
        attente.append({"quoi": "series", "n": n_sm, "phrase": "%d séries en définition standard attendent une version HD (une saison par nuit au plus)." % n_sm})
    if ep_abs:
        attente.append({"quoi": "episodes", "n": ep_abs, "phrase": "%d épisodes de séries suivies déjà diffusés ne sont pas encore chez toi." % ep_abs})
    if ep_dessous:
        attente.append({"quoi": "episodes", "n": ep_dessous, "phrase": "%d épisodes sont en dessous du reste de leur saison." % ep_dessous})
    ach = F.lire_json(os.path.join(F.DATA, "qualite/a-choisir.json"), {}) or {}
    if ach.get("films"):
        attente.append({"quoi": "choix", "n": len(ach["films"]), "phrase": "%d films attendent ton choix entre deux versions." % len(ach["films"])})
    # ---------------------------------------------------------------- place
    esp = D.espace or {}
    rythme = esp.get("rythme_go_nuit") or 0
    # verif-20261225 : la projection jour par jour (espace.py) compte la corbeille qui se vide ; la division « marge / rythme » l'ignorait et
    # annonçait une alerte à tort. Division gardée seulement si la projection manque ou date de plus de 36 h.
    detail = F.lire_json(os.path.join(F.SORTIE, "espace.json"), {}) or {}
    proj = detail.get("projection") if F.maintenant() - (detail.get("maj") or 0) < 36 * 3600 else None
    disques = []
    for cle, nom in (("wd", "Disque principal"), ("trident", "Disque d'archives")):
        d = (esp.get("disques") or {}).get(cle)
        if not d:
            continue
        marge = (d.get("libre_go") or 0) - (d.get("alerte_go") or 0)
        jours = int(marge / rythme) if rythme and marge > 0 else None
        phrase = "%s : %s Go libres sur %s." % (nom, F.nombre(d.get("libre_go")), F.nombre(d.get("taille_go")))
        if cle == "wd" and proj and (proj.get("plus_bas") or {}).get("date"):
            alerte = proj.get("alerte_wd")
            jours = (datetime.date.fromisoformat(alerte) - datetime.date.fromtimestamp(F.maintenant())).days if alerte else None
            phrase += (" Le seuil d'alerte serait atteint vers le %s." % F.date_fr(alerte)) if alerte else (
                " Au plus bas %s Go le %s, sans alerte en vue dans les 90 jours." % (F.nombre(proj["plus_bas"]["wd_libre_go"]), F.date_fr(proj["plus_bas"]["date"])))
        elif cle == "wd" and jours is not None:
            phrase += " Au rythme des 7 dernières nuits (%s Go par nuit), le seuil d'alerte serait atteint dans %d jours environ." % (
                str(round(rythme)).replace(".", ","), jours) if jours < 365 else " Au rythme actuel, aucune alerte en vue avant un an."
        disques.append({"id": cle, "nom": nom, "libre_go": d.get("libre_go"), "taille_go": d.get("taille_go"), "alerte_go": d.get("alerte_go"),
                        "jours_avant_alerte": jours if cle == "wd" else None, "phrase": phrase})
    # ---------------------------------------------------------------- liens
    lt = (D.liens.get("titres") or {})
    liens_ok = sum(1 for v in lt.values() if v.get("etat") == "pret")
    lq = datetime.datetime.fromtimestamp(D.liens.get("maj") or 0)
    # ---------------------------------------------------------------- lignes
    nf = len(films)
    f4k = sum(n for k, n in pi.items() if k >= 4)
    fdv = pi.get(6, 0)
    fsp = sum(n for k, n in ps.items() if k >= 4)
    e_sd = ei.get(1, 0)
    e_hd = sum(n for k, n in ei.items() if k >= 3)
    attente_films = sum(a["n"] for a in attente if a["quoi"] == "films")
    lignes = [
        {"id": "liens", "titre": "Liens de lecture", "etat": "bon" if liens_ok == len(lt) else "a_voir",
         "phrase": "%d titres en streaming, %s ; dernière vérification le %s à %s." % (len(lt), "tous lisibles" if liens_ok == len(lt) else "%d à revoir" % (len(lt) - liens_ok),
                                                                                      lq.strftime("%d/%m"), lq.strftime("%H:%M")), "action": None},
        {"id": "place", "titre": "Place", "etat": "bon" if not esp.get("seuils_franchis") else "a_voir", "phrase": disques[0]["phrase"] if disques else "Place non mesurée.",
         "action": None},
        {"id": "films", "titre": "Qualité des films", "etat": "bon",
         "phrase": "%s films : %s en 4K (%s en Dolby Vision), %s avec un son sans perte. %s sont dans la file d'amélioration." % (
             F.nombre(nf), F.nombre(f4k), F.nombre(fdv), F.nombre(fsp), F.nombre(attente_films)), "action": None},
        {"id": "series", "titre": "Qualité des séries", "etat": "a_voir" if e_sd > e_hd else "bon",
         "phrase": "%s épisodes : %s %% en HD 1080p ou mieux, %s %% en HD 720p, %s %% en définition standard%s." % (
             F.nombre(ep_tot), str(pct(e_hd, ep_tot)).replace(".", ","), str(pct(ei.get(2, 0), ep_tot)).replace(".", ","), str(pct(e_sd, ep_tot)).replace(".", ","),
             ", %s %% non mesurés" % str(pct(ei[0], ep_tot)).replace(".", ",") if ei.get(0) else ""),
         "action": None},
        {"id": "langues", "titre": "Langues et sous-titres", "etat": "bon" if pct(vo_ok, vo_n) >= 90 else "a_voir",
         "phrase": "Films en VO sous-titrée : %s %% conformes à ta règle (%d sur %d). Épisodes : %s %% (%d sur %d)." % (
             str(pct(vo_ok, vo_n)).replace(".", ","), vo_ok, vo_n, str(pct(evo_ok, evo_n)).replace(".", ","), evo_ok, evo_n), "action": None},
    ]
    parts = {"liens": (liens_ok / len(lt)) if lt else None,
             "place": ((disques[0]["libre_go"] or 0) / disques[0]["taille_go"]) if disques and disques[0].get("taille_go") else None,
             "films": (f4k / nf) if nf else None, "series": (e_hd / ep_tot) if ep_tot else None, "langues": (vo_ok / vo_n) if vo_n else None}
    sens_part = {"liens": "part des liens lisibles", "place": "part libre du disque principal", "films": "part des films en 4K",
                 "series": "part des épisodes en HD ou mieux", "langues": "part des films en VO sous-titrée conformes à ta règle"}
    for l in lignes:
        v = parts.get(l["id"])
        l["part"] = round(v, 3) if v is not None else None
        l["part_libelle"] = sens_part[l["id"]]
    semaine = []
    if arrives:
        semaine.append("%d film%s arrivé%s chez toi." % (len(arrives), "s" if len(arrives) > 1 else "", "s" if len(arrives) > 1 else ""))
    if remplaces:
        semaine.append("%d film%s remplacé%s par une meilleure version (dont « %s »)." % (len(remplaces), "s" if len(remplaces) > 1 else "",
                                                                                      "s" if len(remplaces) > 1 else "", remplaces[0]))
    if langue_faits:
        semaine.append("%d titre%s ont reçu la langue qui leur manquait." % (len(langue_faits), "s" if len(langue_faits) > 1 else ""))
    if montees:
        semaine.append("%d série%s passée%s en HD." % (len(montees), "s" if len(montees) > 1 else "", "s" if len(montees) > 1 else ""))
    point = {"date": auj.isoformat(), "films": nf, "films_4k": f4k, "films_dv": fdv, "films_sans_perte": fsp, "films_remux": remux,
             "vo_conformes_pct": pct(vo_ok, vo_n), "episodes": ep_tot, "episodes_hd_pct": pct(e_hd, ep_tot), "episodes_sd": e_sd,
             "episodes_absents": ep_abs, "attente_films": attente_films, "libre_go": (disques[0]["libre_go"] if disques else None),
             "parts": {k: (round(v, 4) if v is not None else None) for k, v in parts.items()}}
    sante = {"genere": F.date_courte(auj), "maj": int(F.maintenant()),
             "forme": "lignes[{id liens|place|films|series|langues, titre, etat bon|a_voir, phrase, action|null, part 0-1|null, part_libelle, tendance{points, sens hausse|baisse|stable, depuis, phrase} (absente avant 7 jours de relevés)}] ; films{total, image[{palier, libelle, n, part}], "
                      "son[...], remux, vo{regle_vo, conformes, part}, francais{n, conformes, part}} ; episodes{total, image[...], son[...], vo{...}, absents, "
                      "dessous, a_venir} ; semaine{phrases[], arrives, remplaces, langues_ajoutees, series_hd} ; attente[{quoi, n, phrase}], pourquoi_attente ; "
                      "place{disques[{id, nom, libre_go, taille_go, alerte_go, jours_avant_alerte, phrase}], rythme_go_nuit} ; tendance{phrases[]} ; "
                      "point (le point du jour, repris dans sante-historique.json)",
             "lignes": lignes,
             "films": {"total": nf, "image": _repartition(pi, F.LIB_IMAGE), "son": _repartition(ps, F.LIB_SON), "remux": remux,
                       "vo": {"regle_vo": vo_n, "conformes": vo_ok, "part": pct(vo_ok, vo_n)},
                       "francais": {"n": fr_n, "conformes": fr_ok, "part": pct(fr_ok, fr_n)}},
             "episodes": {"total": ep_tot, "image": _repartition(ei, F.LIB_IMAGE), "son": _repartition(es, F.LIB_SON),
                          "vo": {"regle_vo": evo_n, "conformes": evo_ok, "part": pct(evo_ok, evo_n)}, "absents": ep_abs, "dessous": ep_dessous,
                          "a_venir": ep_venir},
             "semaine": {"phrases": semaine or ["Rien de nouveau cette semaine."], "arrives": len(arrives), "remplaces": len(remplaces),
                         "langues_ajoutees": len(langue_faits), "series_hd": len(montees)},
             "attente": attente, "pourquoi_attente": POURQUOI_ATTENTE,
             "place": {"disques": disques, "rythme_go_nuit": rythme}, "point": point}
    return sante


def historique(sante, chemin_hist):
    """Ajoute (ou remplace) le point du jour ; ajoute la tendance sur 7 jours à `sante`. -> historique complet."""
    h = F.lire_json(chemin_hist, {}) or {}
    pts = [p for p in h.get("points") or [] if p.get("date") != sante["point"]["date"]]
    pts.append(sante["point"])
    pts = sorted(pts, key=lambda p: p["date"])[-400:]
    ref = None
    lim = (F.jour(sante["point"]["date"]) - datetime.timedelta(days=7)).isoformat()
    for p in pts:
        if p["date"] <= lim:
            ref = p
    tend = []
    if ref:
        a = sante["point"]
        for k, lib in (("films_4k", "films en 4K"), ("films_dv", "films en Dolby Vision"), ("films_sans_perte", "films au son sans perte")):
            d = (a.get(k) or 0) - (ref.get(k) or 0)
            if d:
                tend.append("%+d %s depuis le %s." % (d, lib, F.date_fr(ref["date"])))
        d = round((a.get("episodes_hd_pct") or 0) - (ref.get("episodes_hd_pct") or 0), 1)
        if d:
            tend.append("Épisodes en HD : %s %s points depuis le %s." % ("+" if d > 0 else "", str(d).replace(".", ","), F.date_fr(ref["date"])))
    else:
        tend.append("La tendance apparaîtra au bout de 7 jours de relevés (premier point le %s)." % F.date_fr(pts[0]["date"]))
    sante["tendance"] = {"phrases": tend or ["Stable depuis une semaine."], "reference": ref["date"] if ref else None}
    if ref:                       # tendance par ligne : seulement avec 7 jours de relevés (sinon le champ est absent)
        for l in sante["lignes"]:
            a_, b_ = (sante["point"].get("parts") or {}).get(l["id"]), (ref.get("parts") or {}).get(l["id"])
            if a_ is None or b_ is None:
                continue
            d = round(100 * (a_ - b_), 1)
            l["tendance"] = {"points": d, "sens": "hausse" if d > 0 else "baisse" if d < 0 else "stable", "depuis": ref["date"],
                             "phrase": ("Stable depuis le %s." % F.date_fr(ref["date"])) if not d else
                             "%s%s point%s depuis le %s." % ("+" if d > 0 else "−", ("%g" % abs(d)).replace(".", ","), "s" if abs(d) >= 2 else "", F.date_fr(ref["date"]))}
    return {"forme": "points[{date, films, films_4k, films_dv, films_sans_perte, films_remux, vo_conformes_pct, episodes, episodes_hd_pct, episodes_sd, "
                     "episodes_absents, attente_films, libre_go}] (un par jour)", "points": pts}
