#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""espace.py : plan d'espace des deux disques, EN LECTURE SEULE (chantier fonctions-20261225). Rien n'est supprimé ni déplacé.

Sources (métadonnées seulement, aucun contenu lu) :
  - Radarr / Sonarr locaux : fichiers de chaque titre (chemin, date d'ajout) ; taille RÉELLE par lstat du chemin connu (un lien vers le
    débrideur pèse 0 octet sur le disque, même si les API comptent la taille de sa cible) ;
  - WD : tailles des dossiers déjà connus de la médiathèque (pas du dossier privé, compté dans « autre ») ; corbeille Radarr / Sonarr :
    taille et date d'arrivée de chaque fichier (purge à 14 jours depuis le 25/12, accord jmorin ; 30 avant) ;
  - Trident : seulement les fichiers connus de Radarr / Sonarr ; le premier niveau n'est jamais listé (le reste est « autre, non détaillé ») ;
  - config/seuils-espace.json, config/plafond-nuit.json, intelligence/anticiper/espace.json (rythme mesuré et files de montée),
    config/decypharr/config.json (taille du cache), qualite/versions-gardees.json (doubles versions).
Sortie : data/fonctions/espace.json (phrases prêtes pour « Santé »).

usage : espace.py --simuler | --appliquer
"""
import collections, datetime, json, os, re, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fonctions_commun as F  # noqa: E402

LIB = os.environ.get("FONCTIONS_LIB", "/srv/media/library")
TRIDENT = os.environ.get("FONCTIONS_TRIDENT", "/srv/media/trident")
HOTE = (("/data/trident/films", TRIDENT + "/Films"), ("/data/trident/series", TRIDENT + "/Séries"), ("/data/library", LIB))
# dossiers connus du WD (premier niveau de la médiathèque, hors dossier privé)
DOSSIERS_WD = [("films", "Films (fichiers sur le disque)", "movies"), ("series", "Séries", "tv"),
               ("series_deplacees", "Séries déplacées du grand disque", "trident-series"),
               ("corbeille_films", "Corbeille des films", ".corbeille/radarr"), ("corbeille_series", "Corbeille des séries", ".corbeille/sonarr"),
               ("cache_lecture", "Cache de lecture en ligne", ".cache-debrid"), ("bandes_annonces", "Bandes-annonces", "trailers-trident"),
               ("seance", "Séance (préparée pour ce soir)", "seance"), ("arte", "Documentaires ARTE", "documentaires-arte"),
               ("sauvegardes", "Sauvegardes", ".sauvegardes-config"), ("sauvegardes_box", "Sauvegardes de la box", ".sauvegardes-box"),
               ("essais", "Essais de débit", ".tests-debit")]
GO = 1e9
JOURS_CORBEILLE = 14     # environnement-20261225 : 30 -> 14 (recycleBinCleanupDays de Radarr et Sonarr, accord jmorin du 25/12)


def hote(p):
    for a, b in HOTE:
        if p and p.startswith(a + "/"):
            return b + p[len(a):]
    return None


def reel(chemin):
    """Octets réellement occupés (0 pour un lien) ; None si absent."""
    try:
        st = os.lstat(chemin)
    except OSError:
        return None
    return 0 if os.path.islink(chemin) else st.st_blocks * 512


def taille_dossier(d):
    tot = 0
    for r, ds, fs in os.walk(d):
        for f in fs:
            try:
                st = os.lstat(os.path.join(r, f))
                tot += st.st_blocks * 512
            except OSError:
                pass
    return tot


def statvfs(p):
    try:
        st = os.statvfs(p)
        return st.f_bavail * st.f_frsize, st.f_blocks * st.f_frsize, (st.f_blocks - st.f_bfree) * st.f_frsize
    except OSError:
        return None, None, None


def corbeille():
    """{jour d'arrivée: octets}, nombre de fichiers (métadonnées seulement)."""
    par_jour, n = collections.Counter(), 0
    for sous in ("radarr", "sonarr"):
        for r, _, fs in os.walk(os.path.join(LIB, ".corbeille", sous)):
            for f in fs:
                p = os.path.join(r, f)
                try:
                    st = os.lstat(p)
                except OSError:
                    continue
                if os.path.islink(p):
                    continue
                par_jour[datetime.date.fromtimestamp(st.st_mtime)] += st.st_blocks * 512
                n += 1
    return par_jour, n


def fichiers_pile():
    """[(disque wd|trident, type, octets réels, date d'ajout, lien)] des films et épisodes connus de Radarr / Sonarr."""
    import releve as R
    out = []
    for m in R.api(R.RADARR, "RADARR_API_KEY", "movie"):
        mf = m.get("movieFile") or {}
        h = hote(mf.get("path"))
        if not h:
            continue
        o = reel(h)
        if o is None:
            continue
        typ = "animation" if "Animation" in (m.get("genres") or []) else "films"
        out.append(("trident" if h.startswith(TRIDENT) else "wd", typ, o, (mf.get("dateAdded") or "")[:10], o == 0))
    for s in R.api(R.SONARR, "SONARR_API_KEY", "series"):
        typ = "anime" if s.get("seriesType") == "anime" else "series"
        for ef in R.api(R.SONARR, "SONARR_API_KEY", "episodefile?seriesId=%d" % s["id"]):
            h = hote(ef.get("path"))
            if not h:
                continue
            o = reel(h)
            if o is None:
                continue
            # une série déplacée vers le WD garde son chemin Trident (lien de dossier) : la place est comptée sur le WD
            disque = "trident" if h.startswith(TRIDENT) and not os.path.realpath(h).startswith(LIB) else "wd"
            out.append((disque, typ, o, (ef.get("dateAdded") or "")[:10], o == 0))
    return out


def go(o):
    return round((o or 0) / GO, 1)


def gfr(x):
    """« 1 234 Go » / « 1,2 To »."""
    x = float(x or 0)
    if x >= 1000:
        return ("%.1f To" % (x / 1000)).replace(".", ",")
    return "%s Go" % F.nombre(int(round(x)))


def calculer():
    t0 = time.time()
    auj = F.aujourdhui()
    seuils = F.lire_json(os.path.join(F.RACINE, "config/seuils-espace.json"), {}) or {}
    sp, st_tr = seuils.get("pool") or {}, seuils.get("trident") or {}
    plaf = F.lire_json(os.path.join(F.RACINE, "config/plafond-nuit.json"), {}) or {}
    anti = F.lire_json(os.path.join(F.DATA, "intelligence/anticiper/espace.json"), {}) or {}
    dec = F.lire_json(os.path.join(F.RACINE, "config/decypharr/config.json"), {}) or {}
    vg = (F.lire_json(os.path.join(F.DATA, "qualite/versions-gardees.json"), {}) or {}).get("films") or {}

    wd_libre, wd_taille, wd_utilise = statvfs(LIB)
    tr_libre, tr_taille, tr_utilise = statvfs(TRIDENT + "/Films")
    alerte_wd = (sp.get("alerte_libre_pct") or 16) / 100.0 * (wd_taille or 6e12)

    # ---- répartition du WD (dossiers connus) et du Trident (fichiers connus)
    rep_wd = []
    for id_, lib, rel in DOSSIERS_WD:
        p = os.path.join(LIB, rel)
        if os.path.isdir(p):
            rep_wd.append({"id": id_, "libelle": lib, "octets": taille_dossier(p)})
    connu = sum(x["octets"] for x in rep_wd)
    rep_wd.append({"id": "autre", "libelle": "Autre (dossier privé, système de fichiers)", "octets": max(0, (wd_utilise or 0) - connu)})
    fp = fichiers_pile()
    par = collections.Counter()
    liens = collections.Counter()
    for disque, typ, o, quand, lien in fp:
        par[(disque, typ)] += o
        if lien:
            liens[typ] += 1
    libs = {"films": "Films", "animation": "Films d'animation", "series": "Séries", "anime": "Animés"}
    rep_tr = [{"id": typ, "libelle": libs[typ], "octets": par[("trident", typ)]} for typ in libs if par[("trident", typ)]]
    rep_tr.append({"id": "autre", "libelle": "Autre (non détaillé)", "octets": max(0, (tr_utilise or 0) - sum(x["octets"] for x in rep_tr))})
    for l, tot in ((rep_wd, wd_taille), (rep_tr, tr_taille)):
        for x in l:
            x["go"] = go(x.pop("octets"))
            x["part"] = round(x["go"] * GO / tot, 4) if tot else None
        l.sort(key=lambda x: (x["id"] == "autre", -x["go"]))
    medialib = {"wd": {typ: go(par[("wd", typ)]) for typ in libs}, "trident": {typ: go(par[("trident", typ)]) for typ in libs},
                "liens_vers_le_debrideur": dict(liens), "liens_de_lecture": dict(liens)}    # second nom : celui à afficher (25/12 soir)

    # ---- corbeille : purges à venir (JOURS_CORBEILLE après l'arrivée)
    cb, nb = corbeille()
    purges = collections.Counter()
    for j, o in cb.items():
        purges[j + datetime.timedelta(days=JOURS_CORBEILLE)] += o
    purges_liste = [{"date": d.isoformat(), "go": go(o)} for d, o in sorted(purges.items()) if d >= auj]
    libere = lambda n: go(sum(o for d, o in purges.items() if auj <= d <= auj + datetime.timedelta(days=n)))  # noqa: E731
    cb_go = go(sum(cb.values()))

    # ---- doubles versions gardées
    doubles = [{"tmdb": int(k), "titre": v.get("titre"), "version": v.get("version"), "go": v.get("taille_go")}
               for k, l in vg.items() if str(k).isdigit() for v in l]
    doubles_go = round(sum(x["go"] or 0 for x in doubles), 1)

    # ---- cache de lecture en ligne
    m = re.match(r"(\d+)\s*G", str((((dec.get("mount") or {}).get("rclone") or {}).get("vfs_cache_max_size")) or dec.get("vfs_cache_max_size") or ""))
    cache_max = int(m.group(1)) if m else None
    cache_go = next((x["go"] for x in rep_wd if x["id"] == "cache_lecture"), 0)

    # ---- projection jour par jour sur 90 jours
    rythme = float(anti.get("rythme_go_nuit") or 0)               # anciennes versions vers la corbeille du WD (montées de qualité)
    file_go = float(anti.get("go_en_file_sur_trident") or 0)
    plafond = float(plaf.get("go") or 400)
    rythme = min(rythme, plafond)
    # Ajouts : la pile a été installée en décembre, les dates d'ajout de Radarr / Sonarr ne mesurent donc pas encore un rythme ;
    # les nouveautés arrivent en lien (0 octet) : on ne projette pas d'ajout réel (rapatriements à la main non projetés).
    ajout_wd = ajout_tr = 0.0
    garde = float(sp.get("arret_facultatif_go") or 800)

    def projeter(r, retention=JOURS_CORBEILLE, cache_gain=0.0, purge_avancee=0.0):
        wd, tr, reste = (wd_libre or 0) / GO + cache_gain + purge_avancee, (tr_libre or 0) / GO, file_go
        pur = collections.Counter({d: o / GO for d, o in purges.items()})
        if retention < JOURS_CORBEILLE:                            # purges existantes avancées
            pur = collections.Counter()
            for j, o in cb.items():
                d = j + datetime.timedelta(days=retention)
                if d > auj:
                    pur[d] += o / GO
        pts, monte_tot, date_alerte = [], 0.0, None
        for n in range(0, 91):
            d = auj + datetime.timedelta(days=n)
            if n:
                e = min(r, reste) if wd - r >= garde else 0.0
                reste -= e
                monte_tot += e
                wd += pur.get(d, 0.0) - e - ajout_wd
                tr += e - ajout_tr
                pur[d + datetime.timedelta(days=retention)] += e
            if date_alerte is None and wd * GO < alerte_wd:
                date_alerte = d.isoformat()
            pts.append({"jour": n, "date": d.isoformat(), "wd_libre_go": round(wd), "trident_libre_go": round(tr)})
        return pts, date_alerte, monte_tot

    base, alerte_base, monte = projeter(rythme)
    nuits = [float(v) for v in ((anti.get("corbeille") or {}).get("arrivees_7_nuits") or {}).values()]
    rythme_haut = min(plafond, sum(nuits) / len(nuits)) if nuits else rythme      # moyenne des 7 nuits (les grosses nuits comptent)
    haut, alerte_haut, _ = projeter(rythme_haut)
    j = lambda pts, n: pts[n]  # noqa: E731
    min_wd = min(base, key=lambda p: p["wd_libre_go"])

    # ---- trois scénarios (rien n'est fait : à proposer à jmorin)
    sc = []
    a_pts, a_alerte, _ = projeter(rythme, retention=14, purge_avancee=0.0)
    gain_a = go(sum(o for jj, o in cb.items() if jj + datetime.timedelta(days=14) <= auj))
    gain_a_txt = gfr(gain_a) + " libérés tout de suite" if gain_a else "rien tout de suite (tout est arrivé depuis moins de 14 jours)"
    a_pts, a_alerte, _ = projeter(rythme, retention=14, purge_avancee=gain_a)
    if JOURS_CORBEILLE <= 14:                                     # environnement-20261225 : appliqué (accord jmorin du 25/12)
        sc.append({"id": "corbeille_14_jours", "titre": "Corbeille gardée 14 jours (en place depuis le 25/12)", "applique": True,
                   "gain_immediat_go": 0.0, "wd_libre_j30_go": j(base, 30)["wd_libre_go"], "wd_libre_min_go": min_wd["wd_libre_go"],
                   "alerte": alerte_base, "reversible": True,
                   "phrase": "Les anciennes versions restent 14 jours dans la corbeille (30 jours avant le 25/12) : au plus bas %s libres sur le disque principal."
                             % gfr(min_wd["wd_libre_go"]),
                   "en_place_depuis": int(datetime.datetime(2026, 12, 25).timestamp()),
                   "_interne": {"comment": "Réglage « nettoyage de la corbeille » de Radarr et Sonarr : 14 (retour : 30)."}})
    else:
        sc.append({"id": "corbeille_14_jours", "titre": "Garder la corbeille 14 jours au lieu de %d" % JOURS_CORBEILLE,
                   "gain_immediat_go": gain_a, "wd_libre_j30_go": j(a_pts, 30)["wd_libre_go"], "wd_libre_min_go": min(p["wd_libre_go"] for p in a_pts),
                   "alerte": a_alerte, "reversible": True,
                   "phrase": "Les anciennes versions resteraient 14 jours au lieu de %d : %s, puis au plus bas %s libres sur le disque principal au lieu de %s."
                             % (JOURS_CORBEILLE, gain_a_txt, gfr(min(p["wd_libre_go"] for p in a_pts)), gfr(min_wd["wd_libre_go"])),
                   "_interne": {"comment": "Réglage « nettoyage de la corbeille » de Radarr et Sonarr : %d → 14." % JOURS_CORBEILLE}})
    cible_cache = 200
    gain_c = max(0.0, round(cache_go - cible_cache, 1))
    c_pts, c_alerte, _ = projeter(rythme, cache_gain=gain_c)
    sc.append({"id": "cache_lecture_200", "titre": "Réduire le cache de lecture en ligne à %d Go" % cible_cache,
               "gain_immediat_go": gain_c, "wd_libre_j30_go": j(c_pts, 30)["wd_libre_go"], "wd_libre_min_go": min(p["wd_libre_go"] for p in c_pts),
               "alerte": c_alerte, "reversible": True,
               "phrase": "Le cache de lecture en ligne occupe %s (plafond %s Go) : le ramener à %d Go rendrait %s ; un film relu longtemps après repartirait d'Internet."
                         % (gfr(cache_go), cache_max or "?", cible_cache, gfr(gain_c)),
               "_interne": {"comment": "Taille maximale du cache dans la configuration du débrideur, puis redémarrage du service."}})
    r2 = min(rythme, 25.0)
    b_pts, b_alerte, monte_b = projeter(r2)
    sc.append({"id": "montees_25_go", "titre": "Ralentir les montées de qualité à 25 Go par nuit",
               "gain_immediat_go": 0.0, "wd_libre_j30_go": j(b_pts, 30)["wd_libre_go"], "wd_libre_min_go": min(p["wd_libre_go"] for p in b_pts),
               "alerte": b_alerte, "reversible": True,
               "phrase": "Les montées de qualité passeraient de %s à 25 Go par nuit : au plus bas %s libres sur le disque principal ; le grand disque se libérerait plus lentement (%s en 90 jours au lieu de %s)."
                         % (gfr(rythme), gfr(min(p["wd_libre_go"] for p in b_pts)), gfr(monte_b), gfr(monte)),
               "_interne": {"comment": "Plafond de nuit des montées (config/plafond-nuit.json)."}})

    # ---- ce qui se libère tout seul
    seul = [{"quoi": "corbeille", "go_7j": libere(7), "go_30j": libere(30),
             "phrase": "La corbeille (%s, %s fichiers) se vide toute seule %d jours après chaque arrivée : %s dans les 7 jours, %s dans les 30 jours."
                       % (gfr(cb_go), F.nombre(nb), JOURS_CORBEILLE, gfr(libere(7)), gfr(libere(30)))},
            {"quoi": "cache_lecture", "go_7j": 0.0, "go_30j": 0.0,
             "phrase": "Le cache de lecture en ligne (%s) se renouvelle seul au-delà de %s Go ou de 30 jours sans lecture : il ne baisse pas de lui-même."
                       % (gfr(cache_go), cache_max or "?")}]

    # ---- phrases pour « Santé »
    j30, j90 = j(base, 30), j(base, 90)
    jours_alerte = (datetime.date.fromisoformat(alerte_base) - auj).days if alerte_base else None
    phrases = {
        "resume": ("Au rythme habituel (%s par nuit), le disque principal %s son seuil d'alerte (%s libres)%s. Avec des nuits comme cette semaine (%s en moyenne), %s." %
                   (gfr(rythme), "atteindrait" if alerte_base else "n'atteindrait pas", gfr(alerte_wd / GO),
                    " vers le %s, dans %d jours" % (F.date_fr(alerte_base), jours_alerte) if alerte_base else " dans les 90 jours : la corbeille se vide à mesure",
                    gfr(rythme_haut), ("il l'atteindrait vers le %s" % F.date_fr(alerte_haut)) if alerte_haut else
                    "il descendrait au plus bas à %s le %s, sans l'atteindre" % (gfr(min(p["wd_libre_go"] for p in haut)), F.date_fr(min(haut, key=lambda p: p["wd_libre_go"])["date"])))),
        "wd": "Disque principal : %s libres sur %s. Au plus bas %s le %s, puis %s dans 30 jours et %s dans 90 jours." % (
            gfr((wd_libre or 0) / GO), gfr((wd_taille or 0) / GO), gfr(min_wd["wd_libre_go"]), F.date_fr(min_wd["date"]),
            gfr(j30["wd_libre_go"]), gfr(j90["wd_libre_go"])),
        # coherence-20261225 (constat 2.9) : le point bas d'abord, il vient avant la remontée
        "point_bas": "Place libre : %s aujourd'hui, au plus bas %s le %s, puis %s le %s." % (
            gfr((wd_libre or 0) / GO), gfr(min_wd["wd_libre_go"]), F.date_fr(min_wd["date"]), gfr(j90["wd_libre_go"]), F.date_fr(j90["date"])),
        "trident": "Grand disque : %s libres sur %s (%d %% occupé). Les montées de qualité le libèrent : %s dans 30 jours, %s dans 90 jours." % (
            gfr((tr_libre or 0) / GO), gfr((tr_taille or 0) / GO), round(100 * (tr_utilise or 0) / (tr_taille or 1)), gfr(j30["trident_libre_go"]), gfr(j90["trident_libre_go"])),
        "montee": "Montées de qualité : %s encore en file ; %s par nuit partent dans la corbeille du disque principal et y restent %d jours." % (
            gfr(file_go), gfr(rythme), JOURS_CORBEILLE),
        "doubles": ("%d film%s gardé%s en deux versions : %s." % (len(doubles), "s" if len(doubles) > 1 else "", "s" if len(doubles) > 1 else "", gfr(doubles_go))) if doubles else None,
    }
    return {"genere": F.date_courte(auj), "maj": int(F.maintenant()), "duree_s": round(time.time() - t0, 2),
            "forme": "disques{wd|trident: {taille_go, libre_go, utilise_go, part_occupee, alerte_go}} ; repartition{wd|trident: [{id, libelle, go, part}]} ; "
                     "mediatheque{wd|trident{films, animation, series, anime (Go réels)}, liens_vers_le_debrideur{type: n}} ; "
                     "corbeille{go, fichiers, jours, purges[{date, go}], libere_7j_go, libere_30j_go} ; doubles{n, go, titres[]} ; "
                     "cache_lecture{go, plafond_go} ; se_libere_seul[{quoi, go_7j, go_30j, phrase}] ; projection{points[{jour, date, wd_libre_go, "
                     "trident_libre_go}] (91 jours), j30, j90, alerte_wd (date)|null, plus_bas{date, t (epoch), wd_libre_go}, haute{par_nuit_go, alerte_wd, plus_bas_wd_go, j30, j90} (moyenne des 7 nuits), montee{file_go, par_nuit_go, "
                     "go_90j}, ajouts_par_jour_go{wd, trident}} ; scenarios[{id, titre, gain_immediat_go, wd_libre_j30_go, wd_libre_min_go, alerte, "
                     "reversible, phrase, applique?, en_place_depuis (epoch)?, _interne{comment} (JAMAIS affiché : noms d'outils)}] ; "
                     "phrases{resume, wd, point_bas, trident, montee, doubles} (affichables, sans nom de disque ni d'outil) ; disques.<id>.nom (libellé "
                     "affichable) ; mediatheque.liens_de_lecture (= liens_vers_le_debrideur, nom affichable) ; _interne{hypotheses}",
            "disques": {"wd": {"taille_go": go(wd_taille), "libre_go": go(wd_libre), "utilise_go": go(wd_utilise),
                               "part_occupee": round((wd_utilise or 0) / (wd_taille or 1), 3), "alerte_go": round(alerte_wd / GO),
                               "nom": "disque principal"},
                        "trident": {"taille_go": go(tr_taille), "libre_go": go(tr_libre), "utilise_go": go(tr_utilise),
                                    "part_occupee": round((tr_utilise or 0) / (tr_taille or 1), 3), "alerte_go": st_tr.get("alerte_go"),
                                    "nom": "grand disque"}},
            "repartition": {"wd": rep_wd, "trident": rep_tr}, "mediatheque": medialib,
            "corbeille": {"go": cb_go, "fichiers": nb, "jours": JOURS_CORBEILLE, "purges": purges_liste, "libere_7j_go": libere(7), "libere_30j_go": libere(30)},
            "doubles": {"n": len(doubles), "go": doubles_go, "titres": doubles}, "cache_lecture": {"go": cache_go, "plafond_go": cache_max},
            "se_libere_seul": seul,
            "projection": {"points": base, "j30": j30, "j90": j90, "alerte_wd": alerte_base, "plus_bas": {"date": min_wd["date"], "t": int(datetime.datetime.combine(F.jour(min_wd["date"]), datetime.time(12)).timestamp()), "wd_libre_go": min_wd["wd_libre_go"]},
                           "haute": {"par_nuit_go": round(rythme_haut, 1), "alerte_wd": alerte_haut, "plus_bas_wd_go": min(p["wd_libre_go"] for p in haut),
                                     "j30": j(haut, 30), "j90": j(haut, 90)},
                           "montee": {"file_go": round(file_go, 1), "par_nuit_go": round(rythme, 1), "go_90j": round(monte, 1)},
                           "ajouts_par_jour_go": {"wd": round(ajout_wd, 1), "trident": round(ajout_tr, 1)}},
            "scenarios": sc, "phrases": phrases,
            "_interne": {"hypotheses": "Lecture seule. Montées : rythme mesuré des 7 dernières nuits (borné par le plafond de nuit) tant qu'il reste des titres "
                          "en file, arrêtées sous le seuil facultatif du disque principal ; l'ancienne version quitte le Trident et reste 14 jours dans "
                          "la corbeille ; la nouvelle arrive en lien (0 octet). Ajouts : les nouveautés arrivent en lien (0 octet) ; rapatriements et copies à la main non projetés. "
                          "Le premier niveau du Trident n'est pas lu : ce qui n'est pas un fichier de Radarr ou Sonarr y est « autre »."}}


def main(a):
    mode = a[0] if a else ""
    if mode not in ("--simuler", "--appliquer"):
        print("usage : espace.py --simuler | --appliquer", file=sys.stderr)
        return 2
    e = calculer()
    print("\n".join(v for v in e["phrases"].values() if v))
    for s in e["scenarios"]:
        print("scénario :", s["phrase"])
    print("mesuré en %.1f s" % e["duree_s"])
    if mode == "--appliquer":
        F.ecrire_json(os.path.join(F.SORTIE, "espace.json"), e)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
