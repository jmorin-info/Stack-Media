# -*- coding: utf-8 -*-
"""calendrier.py : calendrier des sorties, films et séries, « Pour toi » (par profil) et « Tout » (chantier fonctions-20261225).

Fenêtre : 30 jours passés, 120 jours à venir. Aucune requête : dates par pays déjà relevées (config/sorties-monde/cache-dates.json,
data/sorties/monde.json), fiches de la base de films en cache (data/gouts.db), Radarr et Sonarr relus en local (releve.json),
registre des parutions par titre (palier de la meilleure version parue, sans nom de site).
Écrit calendrier.json et un agenda .ics par profil adulte (dates « Pour toi », titres seulement)."""
import datetime, hashlib, os

import fonctions_commun as F

AVANT, APRES = 30, 120
NOTABLES_MAX = 80
SENS = {
    "salle": "Sortie en salle : aucune version de qualité avant la sortie en vidéo.",
    "numerique": "Première sortie numérique dans le monde : une version de bonne qualité (4K du service de streaming) peut paraître dès ce jour.",
    "physique": "Première sortie en Blu-ray : la version du disque, la meilleure, peut paraître dès ce jour (édition 4K non précisée par la base de films).",
    "tv": "Diffusion à la télévision.",
}
LIB_TYPE = {"salle": "En salle", "numerique": "En vidéo", "physique": "Blu-ray", "tv": "À la télévision"}


def _zone():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("Europe/Paris")
    except Exception:
        return None


def heure_paris(utc):
    try:
        d = datetime.datetime.fromisoformat(str(utc).replace("Z", "+00:00"))
        z = _zone()
        return d.astimezone(z).strftime("%H:%M") if z else None
    except ValueError:
        return None


def personnes(D):
    """{profil: [(nom, nature 'realisateur'|'acteur', titre preuve)]} d'après le modèle de goûts de chaque profil adulte."""
    out = {}
    for p in D.adultes:
        dims = ((D.gouts.get("profils") or {}).get(p["id"]) or {}).get("dimensions") or {}
        l = []
        for dim, nature, n in (("realisateurs", "realisateur", 6), ("acteurs", "acteur", 8)):
            for x in (dims.get(dim) or [])[:n]:
                preuve = next((pr.get("titre") for pr in x.get("preuves") or [] if pr.get("titre")), None)
                l.append((x.get("valeur"), nature, preuve))
        out[p["id"]] = l
    return out


def veille(D, cle):
    """Fiche de la veille des dates d'un titre (data/sorties/dates.json, contrat plan/ia-autour-20261225/dates/CONTRAT.md), {} si absente."""
    dv = getattr(D, "dates_veille", None)
    x = dv.get(cle) if isinstance(dv, dict) else None
    return x if isinstance(x, dict) else {}


def _jour_ep(t):
    """Epoch (nombre) -> AAAA-MM-JJ ; tout autre type -> None, jamais d'exception (un champ texte a déjà cassé la page)."""
    if isinstance(t, bool) or not isinstance(t, (int, float)):
        return None
    try:
        return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).date().isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def estimation(D, cle, dates):
    """LA seule estimation de la date en vidéo (celle de la veille des dates), seulement quand le calendrier ne connaît aucune date de vidéo.
    -> {date, min, max, t, t_min, t_max, phrase, explication} ou None. Le calendrier n'estime rien lui-même."""
    if dates.get("numerique_monde") or dates.get("physique_monde"):
        return None
    v = veille(D, cle).get("video")
    if not isinstance(v, dict) or v.get("estimee") is not True:
        return None
    d, a, b = _jour_ep(v.get("t")), _jour_ep(v.get("t_min")), _jour_ep(v.get("t_max"))
    if not (d and a and b):
        return None
    return {"date": d, "min": a, "max": b, "t": int(v["t"]), "t_min": int(v["t_min"]), "t_max": int(v["t_max"]),
            "phrase": "En vidéo vers le %s (date estimée, entre le %s et le %s)" % (F.date_fr(d), F.date_fr(a), F.date_fr(b)),
            "explication": v.get("explication") if isinstance(v.get("explication"), str) else ""}


def report(D, cle):
    """« Repoussé au … » / « Avancé au … » de la veille des dates -> {sens, libelle, detail, avant, apres, jours, t_constat} ou None."""
    r = veille(D, cle).get("repousse")
    if not isinstance(r, dict) or not isinstance(r.get("libelle"), str) or not isinstance(r.get("detail"), str):
        return None
    n = lambda k: int(r[k]) if isinstance(r.get(k), (int, float)) and not isinstance(r.get(k), bool) else None
    return {"sens": r.get("sens") if r.get("sens") in ("repousse", "avance") else "repousse", "libelle": r["libelle"], "detail": r["detail"],
            "avant": n("avant"), "apres": n("apres"), "jours": n("jours"), "t_constat": n("t_constat")}


def _ep(iso):
    """AAAA-MM-JJ -> epoch de midi UTC du jour (la forme des dates de la veille), None si illisible."""
    try:
        d = datetime.date.fromisoformat(str(iso)[:10])
        return int(datetime.datetime(d.year, d.month, d.day, 12, tzinfo=datetime.timezone.utc).timestamp())
    except ValueError:
        return None


def marches(D, cle, dates):
    """Règle de présentation (tranchée le 25/12) : la date de vidéo ANNONCÉE mise en avant est celle des grands marchés, France d'abord,
    puis États-Unis, puis la première date mondiale si son pays est un grand marché ; une date qui ne vient que d'un pays hors des
    grands marchés (`pays_mineur` de la veille des dates) reste dans le détail. Une date de vidéo plus de 30 jours avant la première
    salle n'est pas retenue (autre édition : même garde que la veille). Si un grand marché a déjà sa sortie, c'est la plus
    ancienne des dates passées qui est dite (« disponible depuis »).
    -> None si la veille ne connaît pas le film (le calendrier fait alors comme avant), sinon
       {avant: {date, zone fr|us|monde, pays_nom, type}|None, mineur: {date, pays_nom, type}|None, dates: copie de `dates` où la première
        date mondiale d'un pays mineur porte le nom du grand marché sorti le même jour, ou la marque pays_mineur}."""
    v = veille(D, cle)
    if not v:
        return None
    auj = D.auj.isoformat()
    vd = [x for x in v.get("dates") or [] if isinstance(x, dict) and x.get("type") in ("numerique", "physique") and _jour_ep(x.get("t"))
          and x.get("douteuse") is not True]
    out = dict(dates)
    cand, mineurs = [], []
    # même garde que la veille : une « vidéo » plus de 30 jours avant la première salle est la date d'une autre édition, écartée
    salles = [d for d in ((dates.get("salle_monde") or {}).get("date"), dates.get("salle_fr"), dates.get("salle_us")) if d]
    salles += [_jour_ep(x.get("t")) for x in v.get("dates") or [] if isinstance(x, dict) and x.get("type") == "salle" and _jour_ep(x.get("t"))
               and x.get("douteuse") is not True]
    limite = (F.jour(min(salles)) - datetime.timedelta(days=30)).isoformat() if salles else ""
    for rang, (z, nom) in enumerate((("fr", "France"), ("us", "États-Unis"))):
        for typ in ("numerique", "physique"):
            d = dates.get("%s_%s" % (typ, z)) or next((_jour_ep(x["t"]) for x in vd if x["type"] == typ and x.get("zone") == z), None)
            if d and d >= limite:
                cand.append((d, rang, {"date": d, "zone": z, "pays_nom": nom, "type": typ}))
    for typ in ("numerique", "physique"):
        m = dates.get(typ + "_monde")
        if not m or m["date"] < limite:
            continue
        vm = next((x for x in vd if x["type"] == typ and x.get("zone") == "monde"), None) or {}
        if vm.get("pays_mineur") is not True:
            cand.append((m["date"], 2, {"date": m["date"], "zone": "monde", "pays_nom": m.get("pays_nom"), "type": typ}))
            continue
        meme = next((c for c in sorted(cand, key=lambda c: c[1]) if c[0] == m["date"] and c[2]["type"] == typ), None)
        if meme:            # sorti le même jour dans un grand marché : on dit le grand marché
            out[typ + "_monde"] = dict(m, pays_nom=meme[2]["pays_nom"])
        else:
            nom = m.get("pays_nom") or (vm.get("pays_nom") if isinstance(vm.get("pays_nom"), str) else None)
            out[typ + "_monde"] = dict(m, pays_nom=nom, pays_mineur=True)
            mineurs.append({"date": m["date"], "pays_nom": nom, "type": typ})
    passees = [c for c in cand if c[0] <= auj]
    avant = min(passees, key=lambda c: (c[0], c[1]))[2] if passees else (min(cand, key=lambda c: (c[1], c[0]))[2] if cand else None)
    mineur = min(mineurs, key=lambda x: x["date"]) if mineurs else None
    if mineur and avant and mineur["date"] >= avant["date"]:
        mineur = None
    return {"avant": avant, "mineur": mineur, "dates": out}


def etat_film(D, tmdb, dates, demande, possede, est=None, mar=None):
    auj = D.auj.isoformat()
    monde = min([dates[k]["date"] for k in ("numerique_monde", "physique_monde") if dates.get(k)] or [None]) if any(
        dates.get(k) for k in ("numerique_monde", "physique_monde")) else None
    video = ((mar["avant"] or {}).get("date") if mar else monde)      # mise en avant : grands marchés ; sans la veille : comme avant
    salle = (dates.get("salle_monde") or {}).get("date")
    best = D.meilleure_parution("movie", tmdb)
    if possede:
        q = D.qualite_film(tmdb)
        det = "Ta version : %s." % q["libelle"] if q and q["image"] else "Dans ta médiathèque."
        ph = (dates.get("physique_monde") or {}).get("date")
        if ph and ph > auj and not (q and q.get("remux")):
            det += " Le Blu-ray sort le %s : une meilleure version deviendra possible." % F.date_fr(ph)
        return {"code": "chez_toi", "libelle": "Chez toi", "detail": det}
    if monde and monde <= auj and best is not None and best < 42:      # un fait (des versions sont parues) : première date mondiale
        return {"code": "version_provisoire", "libelle": "Version provisoire seulement",
                "detail": "Sorti en vidéo le %s, mais seules des versions HD sont parues ; la 4K est attendue." % F.date_fr(video or monde)}
    if demande:
        if video and video <= auj:
            det = "Disponible en vidéo depuis le %s ; la meilleure version est cherchée chaque nuit." % F.date_fr(video)
        elif video:
            det = "Bientôt en vidéo (le %s) : il arrivera chez toi après cette date." % F.date_fr(video)
        else:
            det = est["phrase"] + "." if est else "Pas encore de date de sortie en vidéo."
        return {"code": "demande", "libelle": "Demandé", "detail": det}
    if salle and salle > auj:
        return {"code": "bientot_salle", "libelle": "En salle le %s" % F.date_fr(salle),
                "detail": (est["phrase"] + "." if est else "Sortie en vidéo pas encore annoncée.") if not video else "En vidéo à partir du %s." % F.date_fr(video)}
    if video and video > auj:
        return {"code": "bientot_video", "libelle": "Bientôt en vidéo (le %s)" % F.date_fr(video), "detail": "En salle en ce moment." if salle else ""}
    if video:
        return {"code": "video", "libelle": "Disponible en vidéo depuis le %s" % F.date_fr(video), "detail": "Pas chez toi."}
    if salle:
        return {"code": "salle", "libelle": "En salle", "detail": est["phrase"] + "." if est else "Sortie en vidéo pas encore annoncée."}
    return {"code": "inconnu", "libelle": "Date à venir", "detail": ""}


def liste_dates(dates):
    out = []
    for typ in ("salle", "numerique", "physique", "tv"):
        m = dates.get(typ + "_monde")
        if m:
            out.append({"type": typ + "_monde", "date": m["date"], "pays_nom": m.get("pays_nom"),
                        "libelle": "%s, première dans le monde%s" % (LIB_TYPE[typ], " (%s)" % m["pays_nom"] if m.get("pays_nom") else ""),
                        "sens": SENS[typ], "prenable": typ in ("numerique", "physique"), **({"pays_mineur": True} if m.get("pays_mineur") else {})})
        for z, nom in (("us", "États-Unis"), ("fr", "France")):
            d = dates.get("%s_%s" % (typ, z))
            if d and not (m and m["date"] == d and m.get("pays_nom") == nom):
                out.append({"type": "%s_%s" % (typ, z), "date": d, "pays_nom": nom, "libelle": "%s aux %s" % (LIB_TYPE[typ], nom) if z == "us"
                            else "%s en France" % LIB_TYPE[typ], "sens": SENS[typ] if typ != "numerique" else
                            "Sortie numérique dans ce pays.", "prenable": False})
    out.sort(key=lambda x: x["date"])
    return out


def prenable(dates):
    best = None
    for typ in ("numerique_monde", "physique_monde"):
        if dates.get(typ) and (not best or dates[typ]["date"] < best[1]["date"]):
            best = (typ, dates[typ])
    if not best:
        return None
    typ, m = best
    ou = " (%s)" % m["pays_nom"] if m.get("pays_nom") else ""
    quoi = "sortie numérique" if typ.startswith("numerique") else "sortie en Blu-ray"
    return {"date": m["date"], "type": typ, "phrase": "Une version de bonne qualité peut paraître dès le %s : première %s dans le monde%s." % (
        F.date_fr(m["date"], True), quoi, ou)}


def calculer(D, sagas_res=None):
    auj = D.auj
    debut, fin = (auj - datetime.timedelta(days=AVANT)).isoformat(), (auj + datetime.timedelta(days=APRES)).isoformat()
    dans = lambda d: bool(d) and debut <= d <= fin
    titres, evenements = {}, []
    raisons = {}          # cle -> {profil: phrase}

    def raison(cle, pid, phrase):
        r = raisons.setdefault(cle, {})
        if pid not in r:
            r[pid] = phrase

    # ---------------------------------------------------------------- films : candidats
    cand = {}
    for t, r in D.radarr.items():
        if r.get("suivi") and not r.get("fichier"):
            cand.setdefault(t, set()).add("demande")
    for p in D.profils:
        for x in D.ma_liste.get(p["id"]) or []:
            if x.get("type") == "movie" and str(x.get("tmdb") or "").isdigit():
                cand.setdefault(int(x["tmdb"]), set()).add("liste:" + p["id"])
    for s in (sagas_res or {}).get("sagas") or []:
        for m in s["manquants"]:
            cand.setdefault(int(m["tmdb"]), set()).add("saga:" + s["nom"])
    pers = personnes(D)
    index_pers = {}
    for pid, l in pers.items():
        for nom, nature, preuve in l:
            index_pers.setdefault(nom, []).append((pid, nature, preuve))
    notables = []
    for k, fi in D.fiches.items():
        if not k.startswith("movie:") or not str(fi.get("tmdb") or "").isdigit():
            continue
        t = int(fi["tmdb"])
        ds = [fi.get(x) for x in ("sortie", "cin_monde", "cin_fr", "vid_monde", "vid_fr")]
        if not any(dans(d) for d in ds):
            continue
        for nom in (fi.get("realisateurs") or []) + (fi.get("acteurs") or [])[:4]:
            if nom in index_pers:
                cand.setdefault(t, set()).add("personne:" + nom)
        notables.append((fi.get("pop") or 0, t))
    for t in [t for _, t in sorted(notables, reverse=True)[:NOTABLES_MAX]]:
        cand.setdefault(t, set()).add("notable")
    for t in D.cache_dates:
        cand.setdefault(t, set()).add("notable")
    for k in D.prevenir:
        if k[0] == "movie" and k[1].isdigit():
            cand.setdefault(int(k[1]), set()).add("prevenir")

    for t, why in cand.items():
        dates = D.dates_film(t)
        cles_ev = [(k, (dates.get(k) or {}).get("date") if isinstance(dates.get(k), dict) else dates.get(k))
                   for k in ("salle_monde", "salle_fr", "numerique_monde", "numerique_fr", "physique_monde", "physique_fr")]
        cles_ev = [(k, d) for k, d in cles_ev if dans(d)]
        cle = "film-%d" % t
        est = estimation(D, cle, dates)           # ia-autour-20261225 (dates) : une seule estimation, celle de la veille des dates
        if not cles_ev and not (est and dans(est["date"])):
            continue
        f = D.film(t)
        if not f["titre"]:
            continue
        demande = "demande" in why
        mar = marches(D, cle, dates)               # règle de présentation : grands marchés d'abord (None : film inconnu de la veille)
        et = etat_film(D, t, dates, demande, f["possede"], est, mar)
        dates_dites = mar["dates"] if mar else dates
        mineur = (mar or {}).get("mineur")
        if mineur and not f["possede"]:
            if not mar["avant"]:                   # aucune date dans un grand marché : on le dit tel quel
                for vieux in ("Sortie en vidéo pas encore annoncée.", "Pas encore de date de sortie en vidéo."):
                    et["detail"] = et["detail"].replace(vieux, "Pas encore de date de sortie en vidéo en France ni aux États-Unis.")
            et["detail"] = (et["detail"] + " " if et["detail"] else "") + "%s en vidéo %s le %s." % (
                "Déjà sorti" if mineur["date"] <= auj.isoformat() else "Annoncé", ("dans un premier pays (%s)" % mineur["pays_nom"]) if mineur.get("pays_nom")
                else "dans un premier pays", F.date_fr(mineur["date"]))
        rep = None if f["possede"] else report(D, cle)
        if rep:
            et["detail"] = (et["detail"] + " " if et["detail"] else "") + rep["detail"] + "."
        vv = veille(D, cle).get("video") if isinstance(veille(D, cle).get("video"), dict) else {}
        pre = prenable(dates_dites)
        if pre and (dates_dites.get(pre["type"]) or {}).get("pays_mineur"):
            pre["pays_mineur"] = True
        if mar:
            av = mar["avant"]
        else:                                      # sans la veille : la première date mondiale, comme avant
            av = {"date": pre["date"], "zone": "monde", "pays_nom": (dates.get(pre["type"]) or {}).get("pays_nom"), "type": pre["type"].split("_")[0]} if pre else None
        titres[cle] = {"genre": "movie", "tmdb": t, "titre": f["titre"], "annee": f["annee"], "affiche": f["affiche"], "genres": f["genres"],
                       "duree_min": f["duree_min"], "enfants": f["enfants"], "etat": et, "dates": liste_dates(dates_dites), "prenable": pre,
                       "actions": {"demander": not f["possede"] and not demande, "deja_demande": demande,
                                   "prevenir_video": not f["possede"] and not (prenable(dates) and prenable(dates)["date"] <= auj.isoformat()),
                                   "ma_liste": {p["id"]: D.dans_ma_liste(p["id"], "movie", t) for p in D.profils}},
                       "notable": "notable" in why,
                       "video": {"t": est["t"], "t_min": est["t_min"], "t_max": est["t_max"], "estimee": True, "confiance": "estimee",
                                 "phrase": est["phrase"], "explication": est["explication"]} if est else
                                {"t": _ep(av["date"]) if av else None, "t_min": None, "t_max": None, "estimee": False,
                                 "zone": av["zone"] if av else None, "pays_nom": av.get("pays_nom") if av else None, "type": av["type"] if av else None,
                                 "confiance": vv.get("confiance") if vv.get("confiance") in ("confirmee", "une_source", "constatee") and prenable(dates) else
                                 ("une_source" if prenable(dates) else "inconnue"),
                                 "phrase": ("En vidéo %s le %s%s" % ("depuis" if av["date"] <= auj.isoformat() else "", F.date_fr(av["date"]),
                                                                     " (%s)" % av["pays_nom"] if av.get("pays_nom") else "")).replace("  ", " ") if av else "",
                                 "explication": "",
                                 "ailleurs": {"t": _ep(mineur["date"]), "pays_nom": mineur.get("pays_nom"), "type": mineur["type"]} if mineur else None},
                       "repousse": rep}
        titres[cle]["actions"]["prevenir_deja"] = sorted(D.prevenir.get(("movie", str(t))) or [])
        for pid in D.prevenir.get(("movie", str(t))) or []:
            raison(cle, pid, "Tu as demandé à être prévenu.")
        for w in sorted(why):
            if w == "demande":
                for pid in D.demandes_par.get(("movie", str(t))) or {D.adultes[0]["id"] if D.adultes else "parent"}:
                    raison(cle, pid, "Tu l'as demandé.")
            elif w.startswith("liste:"):
                raison(cle, w[6:], "Dans ta liste.")
            elif w.startswith("saga:"):
                for p in D.profils:
                    if not p.get("enfant") or f["enfants"]:
                        raison(cle, p["id"], "Un volet de la saga « %s », que tu as chez toi." % w[5:])
            elif w.startswith("personne:"):
                for pid, nature, preuve in index_pers.get(w[9:], []):
                    raison(cle, pid, "%s de %s%s." % ("Nouveau film" if nature == "realisateur" else "Avec", w[9:],
                                                      ", que tu as aimé dans « %s »" % preuve if preuve else ""))
        faits = {(k.split("_")[0], d) for k, d in cles_ev}
        for k, d in list(cles_ev):
            # pays mineur seul à cette date : l'événement mis en avant est celui des États-Unis s'il existe (la France a déjà le sien)
            x = dates_dites.get(k) if isinstance(dates_dites.get(k), dict) else {}
            us = dates.get(k.split("_")[0] + "_us")
            if x.get("pays_mineur") and us and dans(us) and (k.split("_")[0], us) not in faits:
                cles_ev.append((k.split("_")[0] + "_us", us))
                faits.add((k.split("_")[0], us))
        for k, d in cles_ev:
            typ = k.split("_")[0]
            dk = dates_dites.get(k)
            pays = dk.get("pays_nom") if isinstance(dk, dict) else ("France" if k.endswith("_fr") else "États-Unis" if k.endswith("_us") else None)
            if isinstance(dk, dict) and dk.get("pays_mineur") and any(k2 != k and k2.split("_")[0] == typ for k2, _ in cles_ev):
                continue                           # la même sortie a son événement dans un grand marché : le pays mineur reste dans dates[]
            if k.endswith("_us"):
                evenements.append({"date": d, "cle": cle, "type": k, "libelle": "%s aux États-Unis" % LIB_TYPE[typ], "prenable": True, "phrase": SENS[typ]})
                continue
            if k.endswith("_fr"):
                lib = "%s en France" % LIB_TYPE[typ]
            else:
                lib = "%s%s" % (LIB_TYPE[typ], " · première sortie (%s)" % pays if pays and typ != "physique" else (" (%s)" % pays if pays else ""))
            evenements.append({"date": d, "cle": cle, "type": k, "libelle": lib, "prenable": k in ("numerique_monde", "physique_monde"),
                               **({"pays_mineur": True} if isinstance(dk, dict) and dk.get("pays_mineur") else {}),
                               "phrase": SENS[typ] if not k.endswith("_fr") else {"salle": "Sortie française.", "numerique": "Sortie numérique en France.",
                                                                                     "physique": "Sortie en disque en France."}[typ]})

        if est and dans(est["date"]):
            evenements.append({"date": est["date"], "cle": cle, "type": "video_estimee", "libelle": "En vidéo · date estimée", "prenable": False,
                               "estime": True, "t": est["t"], "t_min": est["t_min"], "t_max": est["t_max"],
                               "phrase": "Date estimée, entre le %s et le %s. %s" % (
                                   F.date_fr(est["min"]), F.date_fr(est["max"]), est["explication"])})

    # ---------------------------------------------------------------- séries : épisodes du calendrier de Sonarr
    par_saison = {}
    for e in D.calendrier:
        if not dans(e.get("date")) or not e.get("s"):
            continue
        par_saison.setdefault((e["serie"], e["s"]), []).append(e)
    for (sid, sn), eps in par_saison.items():
        s = D.series.get(sid) or {}
        if not s.get("tmdb"):
            continue
        t = int(s["tmdb"])
        info = D.serie(t)
        cle = "serie-%d" % t
        eps.sort(key=lambda e: (e["date"], e["e"]))
        sai = (D.saisons.get(str(sid)) or {}).get(str(sn)) or {}
        fin_date = sai.get("fin") or (sai.get("derniere") if sai.get("dernier_e") else None)
        # coherence-20261225 (constat 2.7) : un épisode déjà chez toi n'est plus « à venir », même daté d'aujourd'hui
        a_venir = [e for e in eps if e["date"] >= auj.isoformat() and not e["fichier"]]
        passes = [e for e in eps if e["date"] < auj.isoformat() or e["fichier"]]
        if a_venir:
            nxt = a_venir[0]
            libelle = "Épisode %d le %s" % (nxt["e"], F.date_fr(nxt["date"]))
            det = "Saison %d : %d épisode%s à venir%s." % (
                sn, len(a_venir), "s" if len(a_venir) > 1 else "", ", %d déjà chez toi" % sum(1 for e in passes if e["fichier"]) if any(e["fichier"] for e in passes) else "")
            code = "a_venir"
        else:
            libelle, code = "Diffusé", "diffuse"
            det = "Saison %d : %d épisode%s diffusé%s ces 30 derniers jours." % (sn, len(passes), "s" if len(passes) > 1 else "", "s" if len(passes) > 1 else "")
        manquent = [e for e in passes if not e["fichier"]]
        if passes and not manquent:
            code, libelle = "chez_toi", "Chez toi"
            det += " Tous les épisodes diffusés sont chez toi."
        elif manquent and s.get("suivi"):
            det += " %d épisode%s diffusé%s pas encore chez toi : %s." % (len(manquent), "s" if len(manquent) > 1 else "", "s" if len(manquent) > 1 else "",
                                                                       "cherché%s chaque nuit" % ("s" if len(manquent) > 1 else ""))
        item = titres.get(cle) or {"genre": "tv", "tmdb": t, "titre": info["titre"] or s.get("titre"), "annee": info["annee"], "affiche": info["affiche"],
                                    "genres": info["genres"], "duree_min": info["duree_min"], "enfants": info["enfants"], "reseau": s.get("reseau"),
                                    "saisons": {}, "actions": {"demander": not s.get("suivi"), "deja_demande": bool(s.get("suivi")), "prevenir_video": False, "prevenir_deja": [],
                                                               "ma_liste": {p["id"]: D.dans_ma_liste(p["id"], "tv", t) for p in D.profils}},
                                    "notable": False, "dates": [], "prenable": None}
        item["etat"] = {"code": code, "libelle": libelle, "detail": det}
        item["saisons"][str(sn)] = {"episodes": [{"s": e["s"], "e": e["e"], "titre": e.get("titre") if e.get("titre") not in ("TBA", "TBD") else None,
                                                  "date": e["date"], "heure_paris": heure_paris(e.get("utc")), "chez_toi": e["fichier"]} for e in eps],
                                    "fin_saison": {"date": fin_date, "phrase": "Fin de la saison %d le %s (%d épisodes)." % (sn, F.date_fr(fin_date), sai.get("n") or 0)}
                                    if fin_date else None}
        titres[cle] = item
        prop = F.proprietaire("tv", t, D.vus.R)
        for p in D.profils:
            if (p.get("enfant") and info["enfants"] and info["possede"]) or (not p.get("enfant") and p["id"] == prop and s.get("suivi")):
                raison(cle, p["id"], "Ta série%s." % (", sur %s" % s["reseau"] if s.get("reseau") else ""))
        for e in eps:
            h = heure_paris(e.get("utc"))
            nouvelle = e["e"] == 1
            fin_ev = fin_date == e["date"] and e == eps[-1]
            evenements.append({"date": e["date"], "cle": cle, "type": "nouvelle_saison" if nouvelle else "fin_saison" if fin_ev else "episode",
                               "libelle": ("Saison %d, début" % sn) if nouvelle else ("S%02dE%02d%s" % (sn, e["e"], " · fin de saison" if fin_ev else "")),
                               "heure_paris": h, "prenable": True,
                               "phrase": "Diffusion d'origine%s : l'épisode peut arriver chez toi dans les heures qui suivent." % (
                                   " (%s à Paris)" % h if h else "")})

    # ---------------------------------------------------------------- vues et regroupements
    for cle, r in raisons.items():
        if cle in titres:
            titres[cle]["raisons"] = r
    for cle, x in titres.items():
        x.setdefault("raisons", {})
    evenements.sort(key=lambda e: (e["date"], e["cle"], e["type"]))
    for n, e in enumerate(evenements):
        e["id"] = n
    lundi = auj - datetime.timedelta(days=auj.weekday())

    def section(d):
        d = F.jour(d)
        if d < auj:
            return "passe"
        if d < lundi + datetime.timedelta(days=7):
            return "cette_semaine"
        if d < lundi + datetime.timedelta(days=14):
            return "semaine_prochaine"
        if d <= auj + datetime.timedelta(days=30):
            return "ce_mois_ci"
        return "plus_tard"
    LIB_SEC = [("passe", "Ces 30 derniers jours"), ("cette_semaine", "Cette semaine"), ("semaine_prochaine", "La semaine prochaine"),
               ("ce_mois_ci", "Ce mois-ci"), ("plus_tard", "Plus tard")]

    def vue(filtre):
        evs = [e for e in evenements if filtre(titres[e["cle"]], e)]
        secs = []
        for sid, lib in LIB_SEC:
            l = [e for e in evs if section(e["date"]) == sid]
            if sid == "passe":
                l.sort(key=lambda e: e["date"], reverse=True)
            jours = []
            for e in l:
                if not jours or jours[-1]["date"] != e["date"]:
                    d = F.jour(e["date"])
                    jours.append({"date": e["date"], "libelle": ("Aujourd'hui" if d == auj else "Demain" if d == auj + datetime.timedelta(days=1)
                                                                 else "%s %s" % (F.JOURS[d.weekday()].capitalize(), F.date_fr(d))), "evenements": []})
                jours[-1]["evenements"].append(e["id"])
            if jours:
                secs.append({"id": sid, "libelle": lib, "nb": len(l), "jours": jours})
        return {"nb": len(evs), "sections": secs}

    vues = {"tout": vue(lambda t, e: True)}
    vues["tout_enfants"] = vue(lambda t, e: t["enfants"])
    for p in D.profils:
        pid = p["id"]
        # profil Enfants : pas de goûts propres, « Pour toi » = tous les titres adaptés de la fenêtre
        vues["pour_toi_" + pid] = vue((lambda t, e: t["enfants"]) if p.get("enfant") else (lambda t, e, pid=pid: pid in t["raisons"]))
    # fonctions-20261225 point 3 : compteurs prêts (événements à venir) et phrase « pour toi » de chaque titre
    for v in vues.values():
        nb = {s["id"]: s["nb"] for s in v["sections"]}
        v["nb_cette_semaine"] = nb.get("cette_semaine", 0)
        v["nb_ce_mois"] = nb.get("cette_semaine", 0) + nb.get("semaine_prochaine", 0) + nb.get("ce_mois_ci", 0)
    demandes = dates_demande(D)
    for cle, t in titres.items():
        t["pour_toi"] = {p["id"]: phrase_pour_toi(D, t, p, demandes.get((t["genre"], t["tmdb"])) or {})
                         for p in D.profils if not p.get("enfant") or t["enfants"]}
    return {"genere": F.date_courte(auj), "maj": int(F.maintenant()), "fenetre": {"debut": debut, "fin": fin},
            "forme": "titres{cle film-<tmdb>|serie-<tmdb>: {genre, tmdb, titre, annee, affiche, genres[], duree_min, enfants, notable, "
                     "etat{code chez_toi|demande|version_provisoire|bientot_salle|bientot_video|video|salle|a_venir|diffuse|inconnu, libelle, detail}, "
                     "dates[{type, date, pays_nom, libelle, sens, prenable, pays_mineur? (true : première date mondiale d'un pays hors des grands marchés, détail seulement)}], "
                     "prenable{date, type, phrase, pays_mineur?}|null, raisons{profil: phrase}, "
                     "actions{demander, deja_demande, prevenir_video, prevenir_deja[profil], ma_liste{profil: bool}}, (films) video{t (epoch ; estimée, ou date annoncée mise en avant : France, puis États-Unis, puis première mondiale d'un grand marché)|null, "
                     "t_min, t_max (epochs, seulement si estimee), estimee, zone fr|us|monde|null, pays_nom, type, confiance confirmee|une_source|constatee|estimee|inconnue, phrase, explication, "
                     "ailleurs{t, pays_nom, type}|null (date d'un pays mineur, plus tôt : détail)}, repousse{sens, libelle, detail, avant, apres (epochs), jours, t_constat}|null, (séries) reseau, saisons{n: {episodes[{s, e, titre, date, "
                     "heure_paris, chez_toi}], fin_saison{date, phrase}|null}}}} ; evenements[{id, date, cle, type (salle|numerique|physique _monde|_fr, numerique_us|physique_us quand la première mondiale est d'un pays mineur, "
                     "video_estimee : estime true, t, t_min, t_max ; libellé « En vidéo · date estimée »), pays_mineur? (true : seule date connue, d'un pays mineur), libelle, heure_paris?, prenable, phrase}] ; "
                     "pour_toi{profil: phrase} (demandé le…, dans ta liste, attendu en vidéo le…, version provisoire) ; "
                     "vues{tout, tout_enfants, pour_toi_<profil>: {nb, nb_cette_semaine, nb_ce_mois (événements à venir d'ici 30 jours), sections[{id passe|cette_semaine|semaine_prochaine|ce_mois_ci|plus_tard, libelle, nb, "
                     "jours[{date, libelle, evenements[id]}]}]}}",
            "legende_prenable": "La date « prenable » est la première sortie numérique ou Blu-ray dans le monde : avant elle, aucune version de "
                                "bonne qualité ne peut exister (les copies tournées en salle sont toujours écartées).",
            "titres": titres, "evenements": evenements, "vues": vues}


def dates_demande(D):
    """{(genre, tmdb): {profil|None: epoch}} : date de la demande (registre « demandé par » de la page), sinon date d'ajout dans Radarr
    si elle n'est pas d'un jour d'import massif (installation de décembre : la date d'ajout n'y dit rien de la demande)."""
    out = {}
    for x in F.lire_jsonl(os.path.join(F.DATA, "profils/demandes-par.jsonl")):
        if x.get("sorte") == "prevenir" or not x.get("t") or not str(x.get("tmdb") or "").isdigit():
            continue
        d = out.setdefault((x.get("type"), int(x["tmdb"])), {})
        for k in (x.get("profil"), None):
            if k not in d or x["t"] < d[k]:
                d[k] = int(x["t"])
    par_jour = {}
    for f in D.radarr.values():
        par_jour[f.get("ajoute")] = par_jour.get(f.get("ajoute"), 0) + 1
    massifs = [j for j, n in par_jour.items() if j and n >= 50]
    borne = max(massifs) if massifs else ""
    for t, f in D.radarr.items():
        a = f.get("ajoute")
        if a and a > borne and f.get("suivi") and not f.get("fichier"):
            d = out.setdefault(("movie", t), {})
            if None not in d:
                d[None] = int(datetime.datetime.combine(F.jour(a), datetime.time()).timestamp())
    return out


def phrase_pour_toi(D, t, p, dem):
    """Une phrase prête pour la carte : demandé le…, dans ta liste, attendu en vidéo le…, version provisoire, chez toi."""
    pid, auj = p["id"], D.auj.isoformat()
    m = []
    et = t.get("etat") or {}
    if (t["actions"] or {}).get("deja_demande") and t["genre"] == "movie":
        q = dem.get(pid) or dem.get(None)
        qui = "Tu l'as demandé" if pid in dem else "Demandé"
        m.append(qui + (" le %s" % F.date_fr(datetime.date.fromtimestamp(q)) if q else ""))
    if D.dans_ma_liste(pid, t["genre"], t["tmdb"]):
        m.append("dans ta liste")
    if t["genre"] == "movie":
        vi = t.get("video") or {}
        pr = _jour_ep(vi.get("t")) if not vi.get("estimee") else None      # date annoncée mise en avant (grands marchés d'abord)
        if et.get("code") == "chez_toi":
            m.append("chez toi")
        elif et.get("code") == "version_provisoire":
            m.append("version provisoire seulement, la 4K est attendue")
        elif pr and pr > auj:
            m.append("attendu en vidéo le %s" % F.date_fr(pr))
        elif pr:
            m.append("en vidéo depuis le %s" % F.date_fr(pr))
        elif et.get("code") == "bientot_salle":
            m.append(et["libelle"][0].lower() + et["libelle"][1:])
        elif (t.get("video") or {}).get("estimee") and _jour_ep((t.get("video") or {}).get("t")):
            m.append("attendu en vidéo vers le %s (date estimée)" % F.date_fr(_jour_ep(t["video"]["t"])))
        elif vi.get("ailleurs") and _jour_ep(vi["ailleurs"].get("t")):
            m.append("pas encore de date en France ni aux États-Unis (%s dans un premier pays le %s)" % (
                "sorti" if _jour_ep(vi["ailleurs"]["t"]) <= auj else "annoncé", F.date_fr(_jour_ep(vi["ailleurs"]["t"]))))
        else:
            m.append("date de sortie en vidéo pas encore connue")
    else:
        if et.get("code") == "a_venir":
            m.append(et["libelle"][0].lower() + et["libelle"][1:])
        elif et.get("code") == "chez_toi":
            m.append("tous les épisodes diffusés sont chez toi")
        else:
            m.append(et.get("libelle", "").lower() or "diffusée")
    s = ", ".join(x for x in m if x)
    return s[0].upper() + s[1:] + "."


def ics(cal, pid):
    """Agenda .ics des dates « Pour toi » d'un profil : événements d'une journée, titres seulement (aucune raison, aucun nom)."""
    vue = cal["vues"].get("pour_toi_" + pid) or {}
    ids = {i for s in vue.get("sections") or [] if s["id"] != "passe" for j in s["jours"] for i in j["evenements"]}
    stamp = datetime.datetime.fromtimestamp(cal["maj"], datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    L = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//mediatheque//calendrier des sorties//FR", "CALSCALE:GREGORIAN",
         "X-WR-CALNAME:Sorties", "X-WR-TIMEZONE:Europe/Paris"]

    def esc(s):
        return str(s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
    for e in cal["evenements"]:
        if e["id"] not in ids:
            continue
        t = cal["titres"][e["cle"]]
        d = F.jour(e["date"])
        uid = hashlib.sha1(("%s|%s|%s" % (e["cle"], e["type"], e["libelle"])).encode()).hexdigest()[:20]
        L += ["BEGIN:VEVENT", "UID:%s@sorties.invalid" % uid, "DTSTAMP:" + stamp, "DTSTART;VALUE=DATE:" + d.strftime("%Y%m%d"),
              "DTEND;VALUE=DATE:" + (d + datetime.timedelta(days=1)).strftime("%Y%m%d"),
              "SUMMARY:" + esc("%s : %s" % (t["titre"], e["libelle"])), "DESCRIPTION:" + esc(e["phrase"]), "TRANSP:TRANSPARENT", "END:VEVENT"]
    L.append("END:VCALENDAR")
    out = []
    for l in L:                         # pliage des lignes à 75 octets (RFC 5545)
        b = l.encode("utf-8")
        while len(b) > 75:
            cut = 75
            while (b[cut] & 0xC0) == 0x80:
                cut -= 1
            out.append(b[:cut].decode("utf-8"))
            b = b" " + b[cut:]
        out.append(b.decode("utf-8"))
    return "\r\n".join(out) + "\r\n"
