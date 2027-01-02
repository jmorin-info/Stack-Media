# -*- coding: utf-8 -*-
"""sagas.py : sagas et univers de la médiathèque, SOURCE UNIQUE pour la page (chantier fonctions-20261225).

Volets : collections de la base de films telles que Radarr les connaît (tous les volets, possédés ou non) ; univers à ordre de l'histoire
connu (liste UNIVERS de scripts/collections-calcul.py, reprise telle quelle) : ils réunissent plusieurs collections.
Pour chaque saga : ordre de sortie, ordre de l'histoire quand il diffère, ce qui est possédé, vu par profil, prochain à regarder par
profil, ce qui manque (avec date si à venir), qualité de chaque volet et volet en dessous des autres.
Titres (finitions du 26/12) : le titre français passe devant le titre anglais quand il est déjà connu, sans réseau : cache de la page
(data/dispo.db, fiches de la base de films en français), puis le relevé de nuit plafonné d'episodes_fr.py (titres-films-fr, même cache d'état)."""
import importlib.util, json, os, re, statistics

import fonctions_commun as F

# Lot F (30/12/2026) : source « paquets » (paquets.py, ordres de visionnage jellyfin-doomsday lus la nuit, une fois par semaine, en cache
# hors git). Rapprochement par identifiant TMDb. Pas de doublon : un paquet ÉTEND la saga ou l'univers qui existe déjà (les 9 univers
# gardent leur identifiant, leur nom et leurs volets ; les volets du paquet s'y ajoutent, et l'ordre de l'histoire du paquet complète le
# leur sans le bouleverser) ; un univers NOUVEAU n'apparaît qu'à partir de 3 titres chez toi. Séries (avec saisons ou plage d'épisodes) :
# champ « series » et « ordre_mixte » de chaque saga, à part des volets (les autres calculs ne lisent que les films).
# Retour : FONCTIONS_PAQUETS=0, ou paquets.py --retour.
ALIAS_PAQUETS = {"mcu": "mcu", "starwars": "star-wars", "harry-potter": "wizarding", "middle-earth": "terre-du-milieu", "alien-predator": "alien",
                 "indiana-jones": "indiana-jones", "fast-and-furious": "fast-furious", "hunger-games": "hunger-games", "monsterverse": "monsterverse"}


def paquets():
    try:
        import paquets as P
        return P.charger(), P.LEAST
    except Exception:
        return {}, 3


def cle_noeud(n):
    """« movie:603 », « tv:1399 », « tv:1399:s1-3 », « tv:1399:s3:e2-5 » : une clé par titre ou partie de série."""
    k = "%s:%d" % (n["type"], n["id"])
    if n["type"] == "tv" and n.get("seasons"):
        k += ":s%d" % n["seasons"][0] + ("-%d" % n["seasons"][-1] if len(n["seasons"]) > 1 else "")
    if n["type"] == "tv" and n.get("range"):
        k += ":e%d-%d" % (n["range"][0], n["range"][1])
    return k


def partie(n):
    """« Saison 7 », « Saisons 1 à 6 », « Saison 3 · épisodes 2 à 5 », vide pour une série entière (Moonlight worlds.part, en clair)."""
    s, r = n.get("seasons") or [], n.get("range")
    if not s:
        return ""
    t = "Saison %d" % s[0] if len(s) == 1 else "Saisons %d à %d" % (s[0], s[-1])
    if len(s) == 1 and r:
        t += " · épisode %d et suivants" % r[0] if r[1] >= 9999 else " · épisodes %d à %d" % (r[0], r[1])
    return t


def fusion_ordre(base, route):
    """[pur] L'ordre existant reste tel quel ; chaque titre du paquet absent de base se place juste après son prédécesseur dans le paquet."""
    out = list(base)
    for n, k in enumerate(route):
        if k in out:
            continue
        prec = next((route[j] for j in range(n - 1, -1, -1) if route[j] in out), None)
        out.insert(out.index(prec) + 1 if prec is not None else 0, k)
    return out


def _routes(p):
    R = {r["id"]: r["keys"] for r in p.get("routes") or [] if isinstance(r, dict) and isinstance(r.get("keys"), list)}
    sortie = R.get("release") or next(iter(R.values()), [])
    return sortie, R.get("chronological")


def _possede_serie(D, i):
    return bool((D.series_tmdb.get(int(i)) or {}).get("episodes_fichiers"))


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


TITRES_FR = os.path.join(F.ETAT, "titres-films-fr.json")


def titres_fr(ids, dispo_db=None, cache=None):
    """{tmdb: titre français} sans réseau : cache de la page (« movie:<id> », puis films des sagas « saga:movie:<id> »), puis le relevé de nuit."""
    ids = sorted({int(i) for i in ids if str(i).isdigit()})
    out, sagas = {}, {}
    ok = lambda t: t.strip() if isinstance(t, str) and t.strip() and len(t) <= 200 and re.search(r"[A-Za-zÀ-ÿ]", t) else ""
    try:
        c = F.sqlite_ro(dispo_db or os.path.join(F.DATA, "dispo.db"))
        try:
            cles = ["movie:%d" % i for i in ids] + ["saga:movie:%d" % i for i in ids]
            for n in range(0, len(cles), 400):
                q = cles[n:n + 400]
                for r in c.execute("SELECT cle, json FROM meta WHERE cle IN (%s)" % ",".join("?" * len(q)), q):
                    try:
                        v = json.loads(r["json"])
                    except (TypeError, ValueError):
                        continue
                    if r["cle"].startswith("saga:"):
                        for f in (v.get("films") or []) if isinstance(v, dict) else []:
                            if isinstance(f, dict) and f.get("tmdb") in ids and ok(f.get("titre")):
                                sagas.setdefault(f["tmdb"], ok(f["titre"]))
                    elif isinstance(v, dict) and ok(v.get("titre")):
                        out[int(r["cle"].split(":")[1])] = ok(v["titre"])
        finally:
            c.close()
    except Exception:
        pass
    for i, t in sagas.items():
        out.setdefault(i, t)
    nuit = F.lire_json(cache or TITRES_FR, {}) or {}
    for k, v in (nuit.get("films") or {}).items() if isinstance(nuit.get("films"), dict) else ():
        if str(k).isdigit() and int(k) in ids and isinstance(v, dict) and ok(v.get("titre")):
            out.setdefault(int(k), ok(v["titre"]))
    return out


def _series(D, s, ordre_sortie, ordre_histoire):
    """Lot F : ({clé: série}, {sortie: [clés], histoire: [clés]|None}) d'une saga qui a reçu des séries d'un paquet ; ({}, None) sinon.
    Une série est « chez toi » quand Sonarr a des fichiers pour elle (la plage de saisons est dite, pas vérifiée saison par saison)."""
    P = s.get("paquet")
    if not P:
        return {}, None
    nodes, out = P["nodes"], {}
    for k in P["sortie"] + [k for k in nodes if k not in P["sortie"]]:
        n = nodes[k]
        if n["type"] != "tv":
            continue
        c = cle_noeud(n)
        if c in out:
            continue
        sr = D.serie(n["id"])
        out[c] = {"cle": c, "type": "tv", "tmdb": n["id"], "titre": sr.get("titre") or n["title"], "annee": n["year"], "saisons": n.get("seasons") or [],
                  "plage": n.get("range"), "partie": partie(n), "possede": _possede_serie(D, n["id"]), "enfants": bool(sr.get("enfants")),
                  "affiche": sr.get("affiche"), "vu": {p["id"]: D.vus.vu(p["id"], "tv", n["id"]) for p in D.profils}}
    if not out:
        return {}, None
    conv = lambda keys: list(dict.fromkeys(("movie:%d" % nodes[k]["id"]) if nodes[k]["type"] == "movie" else cle_noeud(nodes[k]) for k in keys if k in nodes))
    films_s = ["movie:%d" % i for i in ordre_sortie]
    sortie = [x for x in fusion_ordre(films_s, conv(P["sortie"])) if x in out or x in films_s]
    sortie += [c for c in out if c not in sortie]
    hist = None
    if P.get("histoire"):
        base = ["movie:%d" % i for i in (ordre_histoire or ordre_sortie)]
        hist = [x for x in fusion_ordre(base, conv(P["histoire"])) if x in out or x in films_s]
        hist += [c for c in sortie if c not in hist]
        hist = None if hist == sortie else hist
    return out, {"sortie": sortie, "histoire": hist}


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
    # 2 bis. lot F : paquets (films et séries par identifiant TMDb) : étendre l'existant, ou un univers nouveau à partir de LEAST titres
    pq, least = paquets()
    for pid in sorted(pq):
        p = pq[pid]
        nodes = p["nodes"]
        films = [n["id"] for n in nodes.values() if n["type"] == "movie"]
        series = [n for n in nodes.values() if n["type"] == "tv"]
        chez = [i for i in films if D.possede_film(i)]
        n_chez = len(chez) + len({n["id"] for n in series if _possede_serie(D, n["id"])})
        cible = "univers-" + ALIAS_PAQUETS[pid] if pid in ALIAS_PAQUETS and "univers-" + ALIAS_PAQUETS[pid] in sagas else None
        if not cible and not series and chez:
            cible = next((k for k, s_ in sagas.items() if not s_["univers"] and set(chez) <= set(s_["ids"])), None)   # tout dans UNE saga : l'étendre
        if not cible:
            if n_chez < least or not chez and not series:
                continue
            cible = "univers-" + ALIAS_PAQUETS.get(pid, pid)
            sagas[cible] = {"id": cible, "nom": p["name"], "univers": True, "ids": [], "histoire": []}
        s_ = sagas[cible]
        s_.setdefault("paquets", []).append(pid)
        sortie_k, hist_k = _routes(p)
        for k in sortie_k + [k for k in nodes if k not in sortie_k]:
            n = nodes[k]
            if n["type"] == "movie":
                if n["id"] not in s_["ids"]:
                    s_["ids"].append(n["id"])
                pool.setdefault(n["id"], {"tmdb": n["id"], "titre": n["title"], "annee": n["year"], "statut": "released"})
        if hist_k:
            h_films = list(dict.fromkeys(nodes[k]["id"] for k in hist_k if nodes[k]["type"] == "movie"))
            s_["histoire"] = fusion_ordre(s_["histoire"] or [], h_films)
        if s_["histoire"]:                       # l'ordre de l'histoire garde TOUS les volets (ceux hors du paquet suivent leur prédécesseur)
            s_["histoire"] = fusion_ordre(s_["histoire"], s_["ids"])
        if series:
            s_["paquet"] = {"id": pid, "nodes": nodes, "sortie": sortie_k, "histoire": hist_k}
    dans_univers = {i for s in sagas.values() if s["univers"] for i in s["ids"]}
    for k in [k for k, s in sagas.items() if not s["univers"] and all(i in dans_univers for i in s["ids"] if D.possede_film(i))]:
        del sagas[k]
    # 3. détail
    out, par_film = [], {}
    fr = titres_fr({i for s_ in sagas.values() for i in s_["ids"]})        # finitions 26/12 : titres français déjà connus, sans réseau
    for s in sagas.values():
        volets = []
        for i in s["ids"]:
            x = pool.get(i) or {}
            f = D.film(i)
            possede = f["possede"]
            sortie = f.get("sortie") or (D.dates_film(i).get("salle_monde") or {}).get("date")
            v = {"tmdb": i, "titre": fr.get(i) or f["titre"] or x.get("titre"), "annee": f["annee"] or x.get("annee"), "sortie": sortie,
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
        series_out, mixte = _series(D, s, ordre_sortie, ordre_histoire)          # lot F : séries de l'univers (paquets)
        if not possedes and not any(x["possede"] for x in series_out.values()):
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
        if series_out:
            ns, nsc = len(series_out), sum(1 for x in series_out.values() if x["possede"])
            resume += " Avec %s de l'univers, dont %d chez toi." % ("1 série" if ns == 1 else "%d séries" % ns, nsc)
        if any(v.get("en_dessous") for v in possedes):
            resume += " Un volet est en dessous des autres." if sum(1 for v in possedes if v.get("en_dessous")) == 1 else \
                " %d volets sont en dessous des autres." % sum(1 for v in possedes if v.get("en_dessous"))
        item = {"id": s["id"], "nom": s["nom"], "univers": s["univers"], "possedes": len(possedes), "total_sortis": len(sortis),
                "a_venir": len(av), "enfants": any(v["enfants"] and v["possede"] for v in volets),
                "affiche": next((v["affiche"] for v in sorted(possedes, key=cle_tri) if v.get("affiche")), None),
                "affiche_tmdb": next((v["tmdb"] for v in sorted(possedes, key=cle_tri) if v.get("affiche")), None),
                "ordre_sortie": ordre_sortie, "ordre_histoire": ordre_histoire, "volets": {str(v["tmdb"]): v for v in volets},
                "profils": profils, "manquants": manquants, "resume": resume}
        if s.get("paquets"):
            item["paquet"] = s["paquets"][0]
        if series_out:
            item.update(series=series_out, ordre_mixte=mixte)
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
                     "estimee, dans_radarr, phrase « Prochain film annoncé : … »}|null, annonces[idem] (toutes, la plus proche d'abord)}] ; par_film{tmdb: [{saga, rang, sur, ordre}]} ; lot F : series{clé: {cle, type tv, tmdb, titre, annee, saisons[], plage[de, à]|null, partie, possede, enfants, affiche, vu{profil}}} et ordre_mixte{sortie[clés « movie:N » / « tv:N… »], histoire[clés]|null} quand un paquet apporte des séries",
            "nb_annonces": len(suites), "annonces_sans_saga": [annonces.carte_saga(a) for a in reste] if annonces else [], "paquets": len(pq),
            "paliers_image": dict(F.PALIERS_IMAGE), "paliers_son": dict(F.PALIERS_SON),
            "sagas": out, "par_film": par_film}
