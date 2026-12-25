# -*- coding: utf-8 -*-
"""nouveau.py : « Nouveau chez toi » sur 7 et 30 jours (chantier fonctions-20261225, point 2). Aucun réseau.

Critère honnête d'arrivée : toute la pile a été installée en décembre ; la date d'ajout d'un titre ne dit donc PAS qu'il est arrivé
récemment (import initial de la médiathèque existante). On part du journal des arrivées réelles : l'historique des imports de
Radarr et Sonarr (relevé local, releve.py), et on garde :
  - « arrivé » : un fichier TÉLÉCHARGÉ par la pile (import passé par le client de téléchargement) pour un titre qui n'avait pas de
    fichier juste avant ; un fichier revenu après une disparition (« absent du disque ») n'est pas une arrivée ;
  - « montée » : un fichier qui en remplace un autre avec un gain MESURABLE (palier d'image, disque d'origine, version française,
    son sans perte), ou des sous-titres français ajoutés (historique local de Bazarr, lu en lecture seule) ; un remplacement sans gain
    (renommage, nouveau lien, même qualité) n'est pas montré ;
  - rien avant la mise en service : le lendemain du dernier jour d'import massif de la médiathèque existante (au moins 50 films
    importés sans client de téléchargement le même jour).
Sources lues pour les gains : l'ancien fichier est celui de la suppression qui précède l'import (même titre, moins d'un jour avant) ;
config/qualite/file-remux.json, series-montee.json, remplacements-langue/etat.json et data/qualite/retours.json décrivent les envois
(pas l'arrivée) : leurs remplacements arrivés figurent dans l'historique, d'où l'on tire date, ancien et nouveau palier."""
import datetime, os, re, sqlite3

import fonctions_commun as F

VAGUE_MIN = 50
BAZARR = os.path.join(F.RACINE, "config/bazarr/db/bazarr.db")
QUOI = ("film", "saison", "episode", "montee")


def _nom(x):
    return (x.get("nom") or "").replace(".", " ").replace("_", " ")


def palier_image(x):
    nom = _nom(x)
    cf = " ".join(x.get("cf") or [])
    h = x.get("res") or F.hauteur_de(x.get("qualite")) or F.hauteur_de(nom)
    if not h and re.search(r"\b(SDTV|DVD|480p|576p|XviD|DivX)\b", nom + " " + (x.get("qualite") or ""), re.I):
        h = 480
    dv = bool(re.search(r"\b(DV|DoVi|Dolby Vision)\b", nom)) or "DV" in cf.replace("no HDR/DV", "")
    hdr = bool(re.search(r"HDR", nom)) or ("HDR" in cf.replace("no HDR/DV", ""))
    return F.palier_image(h, dv, hdr)


def palier_son(x):
    n = _nom(x).lower()
    if re.search(r"truehd.{0,3}atmos|atmos.{0,3}truehd|dts.?x\b", n):
        return 5
    if re.search(r"truehd|dts.?hd.?ma|\bflac\b|\blpcm\b", n):
        return 4
    return 0                                 # le reste n'est pas assez sûr d'après un nom


def remux(x):
    return "remux" in ((x.get("qualite") or "") + " " + _nom(x)).lower()


def francais(x):
    """True / False si les langues sont connues, None sinon."""
    l = [v for v in x.get("langues") or [] if v not in ("Unknown",)]
    if not l:
        return None
    return "French" in l


def gains(avant, apres):
    """Gains mesurables d'un remplacement, en mots, et le palier d'image atteint."""
    g = []
    pa, pn = palier_image(avant), palier_image(apres)
    if pn > pa and pn >= 2:
        g.append("passé en %s" % F.LIB_IMAGE[pn])
    elif remux(apres) and not remux(avant) and pn >= 3 and pn >= pa:
        g.append("passé à la version du disque d'origine")
    fa, fn = francais(avant), francais(apres)
    if fn and fa is False:
        g.append("version française ajoutée")
    sa, sn = palier_son(avant), palier_son(apres)
    connu = re.search(r"\b(aac|ac3|dd|ddp|eac3|dts|truehd|flac|mp3|opus|atmos)\b", _nom(avant).lower())
    if sn >= 4 and sn > sa and connu:
        g.append("son %s" % ("Atmos ou DTS:X sans perte" if sn == 5 else "sans perte"))
    return g, pn


def mise_en_service(hist):
    """Lendemain du dernier jour où au moins VAGUE_MIN films ont été importés sans client (import de la médiathèque existante)."""
    par = {}
    for x in hist.get("radarr") or []:
        if x.get("ev") == "import" and not x.get("client"):
            j = datetime.date.fromtimestamp(x["t"])
            par[j] = par.get(j, 0) + 1
    vagues = [j for j, n in par.items() if n >= VAGUE_MIN]
    return (max(vagues) + datetime.timedelta(days=1)) if vagues else None


def _bazarr(depuis_ts):
    """Sous-titres français téléchargés (Bazarr, lecture seule) : [(genre, id radarr | (id série, s, e), epoch)]."""
    out = []
    if not os.path.isfile(BAZARR):
        return out
    depuis = datetime.datetime.fromtimestamp(depuis_ts).strftime("%Y-%m-%d %H:%M:%S")
    try:
        c = F.sqlite_ro(BAZARR)
        for r in c.execute("select radarrId, timestamp from table_history_movie where action in (1, 2, 4) and timestamp >= ? "
                           "and (language = 'fr' or language = 'fr:hi')", (depuis,)):
            out.append(("radarr", r[0], _ts(r[1])))
        for r in c.execute("select h.sonarrSeriesId, e.season, e.episode, h.timestamp from table_history h join table_episodes e "
                           "on e.sonarrEpisodeId = h.sonarrEpisodeId where h.action in (1, 2, 4) and h.timestamp >= ? "
                           "and (h.language = 'fr' or h.language = 'fr:hi')", (depuis,)):
            out.append(("sonarr", (r[0], r[1], r[2]), _ts(r[3])))
        c.close()
    except sqlite3.Error:
        pass
    return [x for x in out if x[2]]


def _ts(s):
    try:
        return int(datetime.datetime.fromisoformat(str(s)[:19]).timestamp())
    except ValueError:
        return None


def _saisons_txt(ss):
    ss = sorted(ss)
    if len(ss) == 1:
        return "saison %d" % ss[0]
    if ss == list(range(ss[0], ss[-1] + 1)):
        return "saisons %d à %d" % (ss[0], ss[-1])
    return "saisons " + ", ".join(str(s) for s in ss[:-1]) + " et %d" % ss[-1]


def _joindre(g):
    g = list(dict.fromkeys(g))
    return g[0] if len(g) == 1 else ", ".join(g[:-1]) + " et " + g[-1]


def evenements(D):
    """[(jour, cle, quoi, phrase, quand)] des arrivées réelles et des montées, depuis la mise en service, sur 30 jours."""
    hist = D.releve.get("historique") or {}
    mes = mise_en_service(hist)
    auj = D.auj
    debut = auj - datetime.timedelta(days=29)
    if mes and mes > debut:
        debut = mes
    debut_ts = datetime.datetime.combine(debut, datetime.time()).timestamp()
    id_film = {f.get("id"): t for t, f in D.radarr.items() if f.get("id")}
    # --- films
    films = {}            # (jour, tmdb) -> {"arrive": x, "gains": [], "palier": p, "quand": t}
    dern_suppr = {}
    for x in hist.get("radarr") or []:
        if x["ev"] == "suppr":
            dern_suppr[x["item"]] = x
            continue
        s = dern_suppr.pop(x["item"], None)
        if s and x["t"] - s["t"] > 86400:
            s = None
        if x["t"] < debut_ts or x["item"] not in id_film:
            continue
        t = id_film[x["item"]]
        k = (datetime.date.fromtimestamp(x["t"]), t)
        if s is None:
            if x.get("client"):
                films.setdefault(k, {"gains": [], "quand": x["t"]}).update(arrive=x, palier=palier_image(x), quand=x["t"])
        elif s.get("raison") != "MissingFromDisk":
            g, p = gains(s, x)
            if g:
                e = films.setdefault(k, {"gains": [], "quand": x["t"]})
                e["gains"] += g
                e["palier"], e["quand"] = p, x["t"]
    # --- épisodes
    series = {}           # (jour, tmdb) -> {"nouveaux": {(s, e)}, "montes": {(s, e)}, "gains": [], "paliers": [], "quand": t}
    tmdb_serie = {sid: int(s["tmdb"]) for sid, s in D.series.items() if s.get("tmdb")}
    dern_suppr = {}
    for x in hist.get("sonarr") or []:
        if x["ev"] == "suppr":
            dern_suppr[x["item"]] = x
            continue
        s = dern_suppr.pop(x["item"], None)
        if s and x["t"] - s["t"] > 86400:
            s = None
        if x["t"] < debut_ts or x.get("serie") not in tmdb_serie or x.get("s") is None:
            continue
        k = (datetime.date.fromtimestamp(x["t"]), tmdb_serie[x["serie"]])
        e = series.setdefault(k, {"nouveaux": set(), "montes": set(), "gains": [], "paliers": [], "quand": x["t"]})
        e["quand"] = max(e["quand"], x["t"])
        if s is None:
            if x.get("client"):
                e["nouveaux"].add((x["s"], x["e"]))
                e["paliers"].append(palier_image(x))
        elif s.get("raison") != "MissingFromDisk":
            g, p = gains(s, x)
            if g:
                e["montes"].add((x["s"], x["e"]))
                e["gains"] += g
                e["paliers"].append(p)
    # --- sous-titres français (Bazarr)
    deja = {}
    for (j, t), e in films.items():
        deja.setdefault(("movie", t), []).append(j)
    for (j, t), e in series.items():
        if e["nouveaux"] or e["montes"]:
            deja.setdefault(("tv", t), []).append(j)
    st_films, st_series = {}, {}
    for genre, ident, q in _bazarr(debut_ts):
        j = datetime.date.fromtimestamp(q)
        if genre == "radarr":
            t = id_film.get(ident)
            if t is None:
                continue
            k = ("movie", t)
        else:
            if ident[0] not in tmdb_serie:
                continue
            t = tmdb_serie[ident[0]]
            k = ("tv", t)
        if any(0 <= (j - d).days <= 2 for d in deja.get(k, [])):      # suit une arrivée ou une montée : déjà dit
            continue
        if genre == "radarr":
            st_films.setdefault((j, t), q)
        else:
            st_series.setdefault((j, t), [q, set()])[1].add(ident[1])
    out = []
    for (j, t), e in films.items():
        f = D.film(t)
        if not f["titre"]:
            continue
        if e.get("arrive"):
            p = e.get("palier") or 0
            out.append((j, "film-%d" % t, "film", "« %s » est arrivé%s." % (f["titre"], " en %s" % F.LIB_IMAGE[p] if p >= 2 else ""), e["quand"], f))
        elif e["gains"]:
            out.append((j, "film-%d" % t, "montee", "« %s » : %s." % (f["titre"], _joindre(e["gains"])), e["quand"], f))
    for (j, t), q in st_films.items():
        f = D.film(t)
        if f["titre"] and not any(o[0] == j and o[1] == "film-%d" % t for o in out):
            out.append((j, "film-%d" % t, "montee", "« %s » : sous-titres français ajoutés." % f["titre"], q, f))
    for (j, t), e in series.items():
        s = D.serie(t)
        if not s["titre"]:
            continue
        if e["nouveaux"]:
            n = len(e["nouveaux"])
            ss = {x[0] for x in e["nouveaux"]}
            if n >= 3:
                out.append((j, F.cle_serie(t), "saison", "« %s » : %s arrivée%s (%d épisodes)." % (
                    s["titre"], _saisons_txt(ss), "s" if len(ss) > 1 else "", n), e["quand"], s))
            else:
                eps = sorted(e["nouveaux"])
                out.append((j, F.cle_serie(t), "episode", "« %s » : %s arrivé%s." % (
                    s["titre"], " et ".join("S%02dE%02d" % x for x in eps), "s" if n > 1 else ""), e["quand"], s))
        if e["montes"]:
            ss = {x[0] for x in e["montes"]}
            gs = [g for g in dict.fromkeys(e["gains"]) if not g.startswith("passé en")]
            ps = [p for p in e["paliers"] if p]
            if any(g.startswith("passé en") for g in e["gains"]) and ps:
                gs.insert(0, "passée en %s" % F.LIB_IMAGE[max(set(ps), key=ps.count)])
            gs = [g.replace("passé à", "passée à") for g in gs]
            out.append((j, F.cle_serie(t), "montee", "« %s » (%s) : %s." % (s["titre"], _saisons_txt(ss), _joindre(gs)), e["quand"], s))
    for (j, t), (q, ss) in st_series.items():
        s = D.serie(t)
        if s["titre"] and not any(o[0] == j and o[1] == F.cle_serie(t) for o in out):
            out.append((j, F.cle_serie(t), "montee", "« %s » (%s) : sous-titres français ajoutés." % (s["titre"], _saisons_txt(ss)), q, s))
    return out, mes, debut


def calculer(D):
    evs, mes, debut = evenements(D)
    auj = D.auj

    def periode(n):
        borne = auj - datetime.timedelta(days=n - 1)
        jours = {}
        for j, cle, quoi, phrase, q, info in evs:
            if j < borne:
                continue
            jours.setdefault(j, []).append({"cle": cle, "genre": "movie" if cle.startswith("film-") else "tv", "tmdb": int(cle.split("-")[1]),
                                            "titre": info["titre"], "affiche": info["affiche"], "enfants": info["enfants"],
                                            "quoi": quoi, "phrase": phrase, "quand": int(q)})
        L = []
        for j in sorted(jours, reverse=True):
            ts = sorted(jours[j], key=lambda x: (QUOI.index(x["quoi"]) == 3, -x["quand"]))
            L.append({"date": int(datetime.datetime.combine(j, datetime.time()).timestamp()),
                      "libelle": "Aujourd'hui" if j == auj else "Hier" if j == auj - datetime.timedelta(days=1)
                      else "%s %s" % (F.JOURS[j.weekday()].capitalize(), F.date_fr(j)), "titres": ts})
        tous = [x for d in L for x in d["titres"]]
        return {"nb_titres": len(tous), "nb_arrives": sum(1 for x in tous if x["quoi"] != "montee"),
                "nb_montees": sum(1 for x in tous if x["quoi"] == "montee"), "jours": L}
    return {"genere": F.date_courte(auj), "maj": int(F.maintenant()),
            "mise_en_service": int(datetime.datetime.combine(mes, datetime.time()).timestamp()) if mes else None,
            "depuis": int(datetime.datetime.combine(debut, datetime.time()).timestamp()),
            "critere": "Arrivées réelles seulement, d'après le journal des imports : un fichier téléchargé pour un titre qui n'en avait pas "
                       "(« arrivé »), ou un remplacement avec un gain mesurable, ou des sous-titres français ajoutés (« montée »). "
                       "L'import de la médiathèque existante (installation de décembre) n'est pas compté.",
            "sept_jours": periode(7), "trente_jours": periode(30),
            "forme": "sept_jours|trente_jours{nb_titres, nb_arrives, nb_montees, jours[{date (epoch, minuit), libelle, titres[{cle, genre, tmdb, "
                     "titre, affiche, enfants, quoi film|saison|episode|montee, phrase, quand (epoch)}]}]} (plus récent d'abord) ; "
                     "mise_en_service (epoch)|null, depuis (epoch) ; critere (phrase)"}
