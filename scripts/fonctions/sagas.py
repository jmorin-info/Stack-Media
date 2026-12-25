# -*- coding: utf-8 -*-
"""sagas.py : sagas et univers de la médiathèque, SOURCE UNIQUE pour la page (chantier fonctions-20261225).

Volets : collections de la base de films telles que Radarr les connaît (tous les volets, possédés ou non) ; univers à ordre de l'histoire
connu (liste UNIVERS de scripts/collections-calcul.py, reprise telle quelle) : ils réunissent plusieurs collections.
Pour chaque saga : ordre de sortie, ordre de l'histoire quand il diffère, ce qui est possédé, vu par profil, prochain à regarder par
profil, ce qui manque (avec date si à venir), qualité de chaque volet et volet en dessous des autres."""
import importlib.util, os, statistics

import fonctions_commun as F


def univers_connus():
    try:
        sp = importlib.util.spec_from_file_location("collections_calcul", os.path.join(F.RACINE, "scripts/collections-calcul.py"))
        m = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(m)
        return m.UNIVERS
    except Exception:
        return []


def _correspond(frag, an, titre_norm, annee):
    if not titre_norm or abs((annee or 0) - an) > 1:
        return False
    t = titre_norm
    f2 = frag[4:] if frag.startswith("the ") else frag
    return t in (frag, f2) or t.startswith(frag + " ") or t.endswith(" " + frag) or t.endswith(" " + f2) or (len(frag) > 8 and (frag in t or f2 in t))


def _nom_saga(D, sid, brut):
    films = sorted((D.film(t) for t, c in D.col.items() if isinstance(c.get("s"), dict) and c["s"].get("id") == sid), key=lambda f: (f["annee"] or 0, f["sortie"] or ""))
    films = films or [D.film(t) for t, r in D.radarr.items() if r.get("collection") == sid and r.get("fichier")]
    tous = next((c.get("films") or [] for c in D.collections_radarr if c.get("tmdb") == sid), [])
    ans = [x["annee"] for x in tous if x.get("annee")]
    premier = bool(films and films[0]["annee"]) and (not ans or films[0]["annee"] <= min(ans))
    return F.nom_saga(brut, D.sagas_cache.get(sid), [f["titre"] for f in films], premier)


def _date_volet(D, tmdb, annee, statut):
    """(date iso ou None, à venir ?, phrase) d'un volet manquant."""
    d = D.dates_film(tmdb)
    pe = None
    for k in ("numerique_monde", "physique_monde"):
        if d.get(k) and (not pe or d[k]["date"] < pe["date"]):
            pe = d[k]
    salle = d.get("salle_monde")
    auj = D.auj.isoformat()
    if salle and salle["date"] > auj:
        return salle["date"], True, "Sort en salle le %s%s." % (F.date_fr(salle["date"]), " (%s d'abord)" % salle["pays_nom"] if salle.get("pays_nom") else "")
    if pe and pe["date"] > auj:
        return pe["date"], True, "En salle ; en vidéo à partir du %s%s." % (F.date_fr(pe["date"]), " (%s d'abord)" % pe["pays_nom"] if pe.get("pays_nom") else "")
    if statut == "announced" and not salle:
        return None, True, "Annoncé%s, sans date de sortie." % (" pour %s" % annee if annee and annee > D.auj.year else "")
    if pe:
        return pe["date"], False, "Disponible en vidéo depuis le %s, pas chez toi." % F.date_fr(pe["date"])
    if salle:
        return salle["date"], False, "Sorti le %s, pas chez toi." % F.date_fr(salle["date"])
    return None, False, ("Sorti en %s, pas chez toi." % annee) if annee else "Pas chez toi."


def calculer(D):
    auj = D.auj.isoformat()
    # 1. volets bruts par collection
    pool = {}
    sagas = {}
    for c in D.collections_radarr:
        ids = []
        for x in c.get("films") or []:
            if not x.get("tmdb") or x.get("exclu"):
                continue
            pool[int(x["tmdb"])] = x
            ids.append(int(x["tmdb"]))
        if len(ids) >= 2 and any(D.possede_film(i) for i in ids):
            sagas["saga-%d" % c["tmdb"]] = {"id": "saga-%d" % c["tmdb"], "nom": _nom_saga(D, c["tmdb"], c.get("titre")), "univers": False,
                                            "ids": ids, "histoire": None}
    # 2. univers (ordre de l'histoire), possédés ou non
    for uid, nom, liste in univers_connus():
        trouves = []
        for frag, an in liste:
            cands = [i for i, x in pool.items() if _correspond(frag, an, F.norm(x.get("tri")), x.get("annee"))]
            cands += [i for i, f in D.col.items() if i not in cands and _correspond(frag, an, F.norm(f.get("to")), f.get("a"))]
            cands.sort(key=lambda i: abs(((pool.get(i) or {}).get("annee") or (D.col.get(i) or {}).get("a") or 0) - an))
            if cands and cands[0] not in trouves:
                trouves.append(cands[0])
        if len(trouves) >= 2 and any(D.possede_film(i) for i in trouves):
            for i in trouves:
                pool.setdefault(i, {"tmdb": i, "titre": (D.col.get(i) or {}).get("t"), "annee": (D.col.get(i) or {}).get("a"), "statut": "released"})
            sagas["univers-" + uid] = {"id": "univers-" + uid, "nom": nom, "univers": True, "ids": list(trouves), "histoire": list(trouves)}
    dans_univers = {i for s in sagas.values() if s["univers"] for i in s["ids"]}
    for k in [k for k, s in sagas.items() if not s["univers"] and all(i in dans_univers for i in s["ids"] if D.possede_film(i))]:
        del sagas[k]
    # 3. détail
    out, par_film = [], {}
    for s in sagas.values():
        volets = []
        for i in s["ids"]:
            x = pool.get(i) or {}
            f = D.film(i)
            possede = f["possede"]
            sortie = f.get("sortie") or (D.dates_film(i).get("salle_monde") or {}).get("date")
            v = {"tmdb": i, "titre": f["titre"] or x.get("titre"), "annee": f["annee"] or x.get("annee"), "sortie": sortie,
                 "duree_min": f["duree_min"] or x.get("duree"), "affiche": f["affiche"] or x.get("affiche"), "possede": possede,
                 "enfants": f["enfants"], "vu": {}}
            if possede:
                q = D.qualite_film(i)
                v["qualite"] = q
            else:
                d, futur, phrase = _date_volet(D, i, v["annee"], x.get("statut"))
                v.update(a_venir=futur, date=d, phrase=phrase)
            for p in D.profils:
                v["vu"][p["id"]] = D.vus.vu(p["id"], "movie", i)
            volets.append(v)
        cle_tri = lambda v: (v.get("sortie") or ("%s-12-31" % v["annee"] if v.get("annee") else "9999"), v["tmdb"])
        ordre_sortie = [v["tmdb"] for v in sorted(volets, key=cle_tri)]
        ordre_histoire = s["histoire"] if s["histoire"] and s["histoire"] != ordre_sortie else None
        possedes = [v for v in volets if v["possede"]]
        if not possedes:
            continue
        # qualité : volet en dessous des autres
        qs = [v["qualite"] for v in possedes if v.get("qualite") and v["qualite"]["image"]]
        if len(qs) >= 3:
            mi = statistics.median_high([q["image"] for q in qs])
            ms = statistics.median_high([q["son"] for q in qs])
            for v in possedes:
                q = v.get("qualite")
                if q and q["image"] and (q["image"] <= mi - 2 or (q["image"] <= mi and q["son"] and ms and q["son"] <= ms - 2)):
                    v["en_dessous"] = "En dessous des autres volets : %s, quand la plupart sont en %s." % (
                        F.libelle_qualite(q["image"], q["son"]), F.libelle_qualite(mi, ms))
        par_id = {v["tmdb"]: v for v in volets}
        ordre = ordre_histoire or ordre_sortie
        profils = {}
        for p in D.profils:
            pid = p["id"]
            cand = [i for i in ordre if not p.get("enfant") or par_id[i]["enfants"]]
            if p.get("enfant") and not any(par_id[i]["possede"] for i in cand):
                continue
            vus = [i for i in cand if par_id[i]["vu"][pid]]
            dernier = max((cand.index(i) for i in vus), default=-1)
            suivants = [i for i in cand[dernier + 1:] if not par_id[i]["vu"][pid] and not par_id[i].get("a_venir")]
            if not suivants:
                suivants = [i for i in cand if not par_id[i]["vu"][pid] and not par_id[i].get("a_venir")]
            pro = suivants[0] if suivants else None
            if pro is None:
                phrase = "Tu as vu tous les volets sortis." if vus else None
            else:
                t = par_id[pro]["titre"]
                rang = "%d sur %d" % (cand.index(pro) + 1, len(cand))
                lequel = "dans l'ordre de l'histoire" if ordre_histoire else "dans l'ordre de sortie"
                if not vus:
                    phrase = "Commence par « %s » (%s, %s)." % (t, rang, lequel)
                else:
                    phrase = "Le prochain : « %s » (%s, %s)." % (t, rang, lequel)
                if not par_id[pro]["possede"]:
                    phrase += " Il n'est pas chez toi."
            profils[pid] = {"vus": len(vus), "total": len(cand), "prochain": pro, "phrase": phrase}
        manquants = [{"tmdb": v["tmdb"], "titre": v["titre"], "annee": v["annee"], "date": v.get("date"), "a_venir": v.get("a_venir", False),
                      "phrase": v.get("phrase")} for v in sorted(volets, key=cle_tri) if not v["possede"]]
        sortis = [v for v in volets if not v.get("a_venir")]
        resume = "Tu en as %d sur %d" % (len(possedes), len(sortis))
        av = [m for m in manquants if m["a_venir"]]
        if av:
            resume += " ; %s à venir" % ("1" if len(av) == 1 else str(len(av)))
            if av[0].get("date"):
                resume += " (« %s », %s)" % (av[0]["titre"], F.date_fr(av[0]["date"]))
        resume += "."
        if any(v.get("en_dessous") for v in possedes):
            resume += " Un volet est en dessous des autres." if sum(1 for v in possedes if v.get("en_dessous")) == 1 else \
                " %d volets sont en dessous des autres." % sum(1 for v in possedes if v.get("en_dessous"))
        item = {"id": s["id"], "nom": s["nom"], "univers": s["univers"], "possedes": len(possedes), "total_sortis": len(sortis),
                "a_venir": len(av), "enfants": any(v["enfants"] and v["possede"] for v in volets),
                "affiche": next((v["affiche"] for v in sorted(possedes, key=cle_tri) if v.get("affiche")), None),
                "affiche_tmdb": next((v["tmdb"] for v in sorted(possedes, key=cle_tri) if v.get("affiche")), None),
                "ordre_sortie": ordre_sortie, "ordre_histoire": ordre_histoire, "volets": {str(v["tmdb"]): v for v in volets},
                "profils": profils, "manquants": manquants, "resume": resume}
        out.append(item)
        for n, i in enumerate(ordre):
            par_film.setdefault(str(i), []).append({"saga": s["id"], "rang": n + 1, "sur": len(ordre),
                                                     "ordre": "histoire" if ordre_histoire else "sortie"})
    # point 3 du 25/12 (nuit) : prochain film annoncé de chaque saga (veille des dates ; sans elle : annonce null, annonces [])
    try:
        import annonces
        suites = annonces.suites(D)
        par, reste = annonces.par_saga(out, suites)
    except Exception:
        annonces, suites, par, reste = None, [], {}, []
    for s in out:
        s["annonces"] = [annonces.carte_saga(a) for a in par.get(s["id"]) or []]
        s["annonce"] = s["annonces"][0] if s["annonces"] else None
    commence = lambda s: any(p["vus"] for p in s["profils"].values())
    out.sort(key=lambda s: (not commence(s), -s["possedes"], s["nom"] or ""))
    return {"genere": F.date_courte(D.auj), "maj": int(F.maintenant()), "nb": len(out),
            "forme": "sagas[{id, nom, univers, possedes, total_sortis, a_venir, enfants, affiche, affiche_tmdb (volet dont vient l'affiche), ordre_sortie[tmdb], ordre_histoire[tmdb]|null, "
                     "volets{tmdb: {titre, annee, sortie, duree_min, affiche, possede, enfants, vu{profil: bool}, qualite{image 0-6, son 0-5, remux, "
                     "libelle}|absent si non possédé, en_dessous (phrase)|absent, a_venir, date, phrase (si non possédé)}}, profils{profil: {vus, total, "
                     "prochain (tmdb)|null, phrase}}, manquants[{tmdb, titre, annee, date, a_venir, phrase}], resume, "
                     "annonce{cle, tmdb, titre, annee, salle{t, pays_nom}|null, video{t, t_min, t_max, estimee, pays_nom}|null, t (epoch de la prochaine date)|null, "
                     "estimee, dans_radarr, phrase « Prochain film annoncé : … »}|null, annonces[idem] (toutes, la plus proche d'abord)}] ; par_film{tmdb: [{saga, rang, sur, ordre}]}",
            "nb_annonces": len(suites), "annonces_sans_saga": [annonces.carte_saga(a) for a in reste] if annonces else [],
            "paliers_image": dict(F.PALIERS_IMAGE), "paliers_son": dict(F.PALIERS_SON),
            "sagas": out, "par_film": par_film}
