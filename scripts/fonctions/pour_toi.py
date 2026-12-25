# -*- coding: utf-8 -*-
"""pour_toi.py : « Pour toi », rayons nommés par profil (chantier fonctions-20261225, point 1). Aucun réseau, aucun modèle de langage.

Rayons, remplis dans cet ordre, sans doublon d'un rayon à l'autre (un rayon de moins de 4 titres est omis, 6 rayons au plus) :
  « Parce que tu as aimé X »     X = titre noté au moins 4 étoiles par le profil (les mieux notés d'abord, deux rayons au plus) ;
                                  titres du même réalisateur, puis avec les mêmes acteurs, puis des mêmes genres (deux en commun) ;
  « Sagas à finir »              le volet suivant de chaque saga dont le profil a vu au moins un film (sagas.json), s'il est chez toi ;
  « Du même réalisateur : N »    un réalisateur dont le profil a vu ou aimé un film, et dont au moins 4 films jamais vus sont chez toi ;
  « Jamais lancés, en 4K Dolby Vision »   films au palier d'image 6 que le profil n'a jamais commencés ;
  « Moins de 1 h 45 »            films de 1 h à 1 h 45, jamais vus ;
  compléments, seulement s'il y a moins de 4 rayons : « Arrivés ce mois-ci » (arrivées réelles de nouveau.json, 30 jours) et
  « Les mieux notés, jamais vus » (note publique d'au moins 7,5 sur 10, 500 votes au moins).
Toujours : titres chez toi seulement, jamais un titre vu par le profil, ni refusé (« Pas pour moi », note de 1 ou 2 étoiles) ;
profil Enfants : seulement des titres dont la classification est connue et adaptée (règle de la page). Chaque titre a sa raison."""
import datetime

import fonctions_commun as F

PAR_RAYON = 12
MIN_RAYON = 4
MAX_RAYONS = 6
GENRES_NOM = {"Science-Fiction": "science-fiction", "Familial": "film familial", "Animation": "animation"}


def _g(x):
    return GENRES_NOM.get(x, x.lower())


def _carte(c, raison):
    return {"cle": c["cle"], "genre": c["genre"], "tmdb": c["tmdb"], "titre": c["titre"], "annee": c.get("annee"), "affiche": c["affiche"],
            "duree_min": c.get("duree_min"), "raison": raison}


def catalogue(D):
    """Titres chez toi : films (avec qualité) et séries (au moins un épisode)."""
    out = []
    films = [t for t in D.radarr if D.possede_film(t)] or list(D.col)
    for t in films:
        f = D.film(t)
        if not f["titre"]:
            continue
        q = D.qualite_film(t)
        out.append(dict(f, cle="film-%d" % t, genre="movie", image=(q or {}).get("image") or 0, q=q))
    for t, s in D.series_tmdb.items():
        if s.get("episodes_fichiers") and t > 0:          # clé de repli (sans TMDb) : fiche et médiathèque seulement
            x = D.serie(t)
            if x["titre"]:
                out.append(dict(x, cle="serie-%d" % t, genre="tv", image=0, q=None))
    return out


def _etat_profil(D, pid):
    """(films touchés, films vus, séries touchées, séries vues) du profil."""
    par = D.vus.par.get(pid, {})
    ft, fv, st, sv = set(), set(), set(), set()
    for k, v in par.items():
        p = k.split(":")
        if not p[1].isdigit():
            continue
        t = int(p[1])
        if p[0] == "movie":
            ft.add(t)
            if v == "vu":
                fv.add(t)
        elif p[0] == "tv":
            st.add(t)
            if v == "vu":
                sv.add(t)
    return ft, fv, st, sv


def _score(D, pid, c):
    x = D.scores.get(pid, {}).get(c["cle"]) or {}
    return (x.get("score") or 0) + (c.get("note") or 0)


def calculer(D, sagas_res=None, nouveau_res=None):
    cat = catalogue(D)
    par_cle = {c["cle"]: c for c in cat}
    profils = {}
    try:                                  # annonces de la veille des dates ; sans elle (ou illisible) : pas de rayon « Annoncés pour toi »
        import annonces
        ann_sagas, _ = annonces.par_saga((sagas_res or {}).get("sagas") or [], annonces.suites(D))
        ann_saisons = annonces.saisons(D)
    except Exception:
        ann_sagas, ann_saisons = {}, []
    lies = {}
    for p in D.profils:
        pid, enfant = p["id"], bool(p.get("enfant"))
        ft, fv, st, sv = _etat_profil(D, pid)
        refuse = D.ignores.get(pid, set())

        def ok(c):
            if enfant and not c["enfants"]:
                return False
            g = "movie" if c["genre"] == "movie" else "tv"
            if "%s:%d" % (g, c["tmdb"]) in refuse or D.notes.get((pid, g, c["tmdb"]), 9) < 3:
                return False
            return c["tmdb"] not in (fv if g == "movie" else sv)
        dispo = [c for c in cat if ok(c)]
        pris, rayons = set(), []

        def poser(rid, titre, raison, cartes):
            cartes = [x for x in cartes if x["cle"] not in pris][:PAR_RAYON]
            if len(cartes) < MIN_RAYON or len(rayons) >= MAX_RAYONS:
                return False
            pris.update(x["cle"] for x in cartes)
            rayons.append({"id": rid, "titre": titre, "raison": raison, "titres": cartes})
            return True

        # 1. Parce que tu as aimé X
        aimes = sorted(((e, g, t) for (pp, g, t), e in D.notes.items() if pp == pid and (e or 0) >= 4), key=lambda x: (-x[0], x[1], x[2]))
        n_aime = 0
        for e, g, t in aimes:
            if n_aime >= 2:
                break
            a = D.film(t) if g == "movie" else D.serie(t)
            if not a["titre"] or (enfant and not a["enfants"]):
                continue
            ra, ac, ge = set(a["realisateurs"]), list(a["acteurs"])[:6], set(a["genres"])
            cands = []
            for c in dispo:
                if c["tmdb"] == t and c["genre"] == g:
                    continue
                r_ = ra & set(c["realisateurs"])
                a_ = [x for x in ac if x in set(c["acteurs"])]
                g_ = [x for x in a["genres"] if x in set(c["genres"])]
                if r_:
                    sc, rai = 300, "Du même réalisateur que « %s » : %s." % (a["titre"], sorted(r_)[0])
                elif a_:
                    sc, rai = 200 + 10 * len(a_), "Avec %s, comme dans « %s »." % (" et ".join(a_[:2]), a["titre"])
                elif len(g_) >= min(2, len(ge)) and g_:
                    sc, rai = 100 + 5 * len(g_), "%s, comme « %s »." % (" et ".join(_g(x) for x in g_[:2]).capitalize(), a["titre"])
                else:
                    continue
                cands.append((sc + _score(D, pid, c) / 10.0, c, rai))
            cands.sort(key=lambda x: -x[0])
            if poser("aime-%s-%d" % ("film" if g == "movie" else "serie", t), "Parce que tu as aimé « %s »" % a["titre"],
                     "Tu lui as donné %d étoiles." % e, [_carte(c, r) for _, c, r in cands]):
                n_aime += 1

        # 2. Sagas à finir
        cartes = []
        for s in (sagas_res or {}).get("sagas") or []:
            x = s["profils"].get(pid) or {}
            nx = x.get("prochain")
            c = par_cle.get("film-%s" % nx) if nx else None
            if (x.get("vus") or 0) > 0 and c and ok(c):
                tot = x.get("total") or len(s.get("ordre_sortie") or []) or None
                cartes.append(_carte(c, "La suite de « %s » : tu en as vu %d%s." % (s["nom"], x["vus"], " sur %d" % tot if tot else "")))
        poser("sagas-a-finir", "Sagas à finir", "Le volet suivant de chaque saga commencée, déjà chez toi.", cartes)

        # 3. Du même réalisateur
        vus_films = sorted(((D.vus.quand.get((pid, "movie:%d" % t)) or F.aujourdhui().replace(year=2000), t) for t in fv), reverse=True)
        noms = []
        for _, g, t in aimes:
            noms += [(n, (D.film(t) if g == "movie" else D.serie(t))["titre"], "aimé") for n in (D.film(t) if g == "movie" else D.serie(t))["realisateurs"]]
        for _, t in vus_films:
            f = D.film(t)
            noms += [(n, f["titre"], "vu") for n in f["realisateurs"]]
        vus_noms = set()
        for nom, preuve, nature in noms:
            if nom in vus_noms or not nom:
                continue
            vus_noms.add(nom)
            l = sorted((c for c in dispo if c["genre"] == "movie" and nom in c["realisateurs"] and c["cle"] not in pris),
                       key=lambda c: -_score(D, pid, c))
            if len(l) >= MIN_RAYON and poser("realisateur-%s" % F.norm(nom).replace(" ", "-"), "Du même réalisateur : %s" % nom,
                                              "Tu as %s « %s »." % (nature, preuve),
                                              [_carte(c, "Réalisé par %s%s, jamais vu." % (nom, " en %s" % c["annee"] if c.get("annee") else "")) for c in l]):
                break

        # 4. Jamais lancés, en 4K Dolby Vision
        l = sorted((c for c in dispo if c["genre"] == "movie" and c["image"] == 6 and c["tmdb"] not in ft), key=lambda c: -_score(D, pid, c))
        poser("jamais-lances-4k-dv", "Jamais lancés, en 4K Dolby Vision", "Les plus belles images de ta médiathèque, jamais commencées.",
              [_carte(c, "Jamais lancé : %s." % (c["q"] or {}).get("libelle", F.LIB_IMAGE[6]).replace(" · ", ", ")) for c in l])

        # 5. Moins de 1 h 45
        l = sorted((c for c in dispo if c["genre"] == "movie" and 60 <= (c.get("duree_min") or 0) <= 105), key=lambda c: -_score(D, pid, c))
        cartes = []
        for c in l:
            r = (D.scores.get(pid, {}).get(c["cle"]) or {}).get("raison")
            r = (r[0].lower() + r[1:]).rstrip(".") if r else ("noté %s sur 10" % str(round(c["note"], 1)).replace(".", ",") if c.get("note") else "jamais vu")
            cartes.append(_carte(c, "%s : %s." % (F.duree_txt(c["duree_min"]), r)))
        poser("moins-1h45", "Moins de 1 h 45", "Pour une soirée courte : de 1 h à 1 h 45, jamais vus.", cartes)

        # compléments (moins de 4 rayons)
        if len(rayons) < 4:
            cartes = []
            for j in ((nouveau_res or {}).get("trente_jours") or {}).get("jours") or []:
                for x in j["titres"]:
                    c = par_cle.get(x["cle"])
                    if c and c in dispo and x["quoi"] != "montee" and not any(y["cle"] == c["cle"] for y in cartes):
                        cartes.append(_carte(c, "Arrivé chez toi %s." % ("aujourd'hui" if j["libelle"] == "Aujourd'hui" else "hier" if j["libelle"] == "Hier"
                                                                        else "le " + F.date_fr(datetime.date.fromtimestamp(j["date"])))))
            poser("arrives-ce-mois", "Arrivés ce mois-ci", "Vraiment arrivés ces 30 derniers jours, jamais vus.", cartes)
        if len(rayons) < 4:
            l = sorted((c for c in dispo if c["genre"] == "movie" and (c.get("note") or 0) >= 7.5 and (c.get("votes") or 0) >= 500),
                       key=lambda c: -(c.get("note") or 0))
            poser("mieux-notes", "Les mieux notés, jamais vus", "Les films les mieux notés de ta médiathèque que tu n'as pas encore vus.",
                  [_carte(c, "Noté %s sur 10%s." % (str(round(c["note"], 1)).replace(".", ","), " (%s)" % c["annee"] if c.get("annee") else ""))
                   for c in l])
        # « Annoncés pour toi » (point 3 du 25/12, nuit) : suites de sagas et nouvelles saisons annoncées, PAS chez toi, liées à ce que
        # le profil a vu ou noté (au moins 3 étoiles) ; le rayon n'existe qu'avec au moins 4 titres liés ; toujours le dernier rayon
        cartes = {}
        for s in (sagas_res or {}).get("sagas") or []:
            l = ann_sagas.get(s["id"]) or []
            x = s["profils"].get(pid) or {}
            vus = x.get("vus") or 0
            if not l or not (vus or any((D.notes.get((pid, "movie", i)) or 0) >= 3 for i in s.get("ordre_sortie") or [])):
                continue
            tot = x.get("total") or len(s.get("ordre_sortie") or []) or None
            for a in l:
                f = D.film(a["tmdb"])
                if a["cle"] in cartes or (enfant and not f["enfants"]) or "movie:%d" % a["tmdb"] in refuse:
                    continue
                rai = ("La suite de « %s » : tu en as vu %d%s." % (s["nom"], vus, " sur %d" % tot if tot else "")) if vus else \
                    "La suite de « %s », dont tu as noté un film." % s["nom"]
                cartes[a["cle"]] = {"cle": a["cle"], "genre": "movie", "tmdb": a["tmdb"], "titre": a["titre"], "annee": a["annee"],
                                    "affiche": f["affiche"] or ((s.get("volets") or {}).get(str(a["tmdb"])) or {}).get("affiche"), "duree_min": None,
                                    "raison": rai, "a_venir": True, "t": a["t"], "estimee": a["estimee"],
                                    "quand": a["quand"][0].upper() + a["quand"][1:] + ".", "saga": s["id"], "saison": None, "dans_radarr": a["dans_radarr"]}
        for a in ann_saisons:
            if not (a["tmdb"] in st or (D.notes.get((pid, "tv", a["tmdb"])) or 0) >= 3):
                continue
            x = D.serie(a["tmdb"])
            if a["cle"] in cartes or (enfant and not x["enfants"]) or "tv:%d" % a["tmdb"] in refuse:
                continue
            cartes[a["cle"]] = {"cle": a["cle"], "genre": "tv", "tmdb": a["tmdb"], "titre": x["titre"] or a["titre"], "annee": x["annee"],
                                "affiche": x["affiche"], "duree_min": None, "raison": "Une série que tu as %s." % ("commencée" if a["tmdb"] in st else "notée"),
                                "a_venir": True, "t": a["t"], "estimee": False, "quand": a["quand"][0].upper() + a["quand"][1:] + ".",
                                "saga": None, "saison": a["saison"], "dans_radarr": None}
        cartes = sorted(cartes.values(), key=lambda c: (c["t"] is None, c["t"] or 0, c["titre"] or ""))[:PAR_RAYON]
        lies[pid] = len(cartes)
        if len(cartes) >= MIN_RAYON:
            rayons.append({"id": "annonces-pour-toi", "titre": "Annoncés pour toi", "a_venir": True,
                           "raison": "Les suites et les nouvelles saisons annoncées de ce que tu as vu ou noté. Pas encore chez toi.", "titres": cartes})
        profils[pid] = {"rayons": rayons}
    return {"genere": F.date_courte(D.auj), "maj": int(F.maintenant()),
            "regle": "Titres chez toi seulement, jamais un titre vu par le profil ni refusé ; un titre n'apparaît que dans un rayon ; "
                     "un rayon de moins de %d titres n'est pas montré ; profil Enfants : titres adaptés seulement. Exception : le rayon "
                     "« Annoncés pour toi » (a_venir true), toujours le dernier, ne porte que des titres pas encore chez toi." % MIN_RAYON,
            "annonces_liees": lies,
            "forme": "profils{profil: {rayons[{id, titre, raison, titres[{cle, genre movie|tv, tmdb, titre, annee, affiche, duree_min, raison}]}]}} "
                     "(rayons dans l'ordre d'affichage, %d titres au plus par rayon) ; rayon « annonces-pour-toi » (seulement s'il a au moins %d titres liés à ce que "
                      "le profil a vu ou noté) : a_venir true, titres[{… + a_venir true, t (epoch de la prochaine date)|null, estimee, quand (phrase), "
                      "saga (id de sagas.json)|null, saison|null, dans_radarr}] ; annonces_liees{profil: nombre de titres annoncés liés}" % (PAR_RAYON, MIN_RAYON),
            "profils": profils}
