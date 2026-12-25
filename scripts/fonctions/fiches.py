# -*- coding: utf-8 -*-
"""fiches.py : fiche enrichie de chaque titre possédé (chantier fonctions-20261225).

Un petit fichier par titre (fiches/film-<tmdb>.json, fiches/serie-<tmdb>.json, 1 à 4 Ko) : la page ne charge que la fiche ouverte.
Distribution principale, réalisateur, durée, classification, « Du même réalisateur chez toi », « Avec les mêmes acteurs chez toi »,
« Dans la même saga ». Sources : collections.json (distribution relue en local), fiches en cache (data/gouts.db), sagas.json (même calcul).
Chaque carte porte « enfants » : la page n'en montre aucune autre au profil Enfants."""
import datetime, os, sqlite3

import fonctions_commun as F

SON_FORMAT = [("truehd atmos", "truehd_atmos", "Dolby Atmos sans perte"), ("dts-x", "dtsx", "DTS:X"), ("dts:x", "dtsx", "DTS:X"),
              ("truehd", "truehd", "Dolby TrueHD sans perte"), ("dts-hd ma", "dtshd_ma", "DTS-HD sans perte"), ("dts-hd hra", "dtshd_hra", "DTS-HD"),
              ("eac3 atmos", "ddp_joc", "Dolby Atmos"), ("eac3", "ddp", "Dolby Digital Plus"), ("ac3", "ddp", "Dolby Digital"),
              ("dts", "dts", "DTS"), ("flac", "lpcm8", "son sans perte"), ("pcm", "lpcm8", "son sans perte")]


def phrase_chez_toi(D, q):
    """Une phrase simple sur ce que la chaîne de la maison fait de ce fichier, d'après config/home-cinema/chaine-decodage.json
    (lu pour l'affichage seulement). Rien n'est affirmé au-delà de ce que le fichier dit prouvé."""
    if not q or not q.get("image"):
        return None
    ch = D.chaine or {}
    img = ch.get("image") or {}
    morceaux, apres = [], None
    if q.get("dv"):
        morceaux.append("image Dolby Vision gérée par ta télé")
        if str(q["dv"]).startswith("7-FEL") and img.get("fel_traitee") is not True:
            apres = "Le niveau de détail complet du disque reste à vérifier à l'écran."
    elif q.get("hdr"):
        morceaux.append("image HDR affichée telle quelle par ta télé")
    codec = (q.get("codec") or "").lower()
    fmt = next(((k, nom) for motif, k, nom in SON_FORMAT if motif in codec), None)
    if fmt:
        f = (ch.get("formats") or {}).get(fmt[0]) or {}
        if f.get("barre_decode") is True and f.get("tv_relaie") is True:
            morceaux.append("son %s transmis tel quel à ta barre" % fmt[1])
        elif f:
            morceaux.append("son %s qui devrait arriver tel quel à ta barre" % fmt[1])
            apres = ((apres + " ") if apres else "") + "Le son est à confirmer sur l'écran de la barre."
    elif codec:
        morceaux.append("son décodé par la box puis envoyé à ta barre")
    if not morceaux:
        return None
    return "Chez toi : " + ", ".join(morceaux) + "." + (" " + apres if apres else "")


BAZARR = os.path.join(F.RACINE, "config/bazarr/db/bazarr.db")
LANGUES = {"fre": "français", "fra": "français", "eng": "anglais", "jpn": "japonais", "spa": "espagnol", "ita": "italien", "deu": "allemand",
           "ger": "allemand", "rus": "russe", "kor": "coréen", "chi": "chinois", "zho": "chinois", "hin": "hindi", "dan": "danois",
           "por": "portugais", "nld": "néerlandais", "dut": "néerlandais", "swe": "suédois", "nor": "norvégien", "tam": "tamoul", "tel": "télougou"}


def titres_episodes():
    """{id série Sonarr: {(s, e): titre}} depuis la base locale de Bazarr, en lecture seule ; {} si elle est absente ou illisible."""
    out = {}
    if not os.path.isfile(BAZARR):
        return out
    try:
        c = F.sqlite_ro(BAZARR)
        for r in c.execute("select sonarrSeriesId, season, episode, title from table_episodes"):
            if r[0] is not None and r[1] is not None and r[2] is not None and r[3]:
                out.setdefault(int(r[0]), {})[(int(r[1]), int(r[2]))] = str(r[3])
        c.close()
    except sqlite3.Error:
        pass
    return out


def _langues_mots(codes):
    noms = [LANGUES.get(c, c) for c in codes]
    return " et ".join([", ".join(noms[:-1]), noms[-1]]) if len(noms) > 1 else (noms[0] if noms else "")


def saisons_serie(D, tmdb, bazarr, pids):
    """Par saison (point 3 du 25/12 soir) : épisodes avec titre et état, vus par profil, langues et sous-titres, phrase quand la saison
    diffère du reste de la série. Source : series-releve.json (sous-titres posés à côté compris : st_fr), Bazarr (titres), vus.json."""
    s = D.series_tmdb.get(int(tmdb)) or {}
    rel = (D.series_releve or {}).get(str(s.get("id"))) or {}
    noms = bazarr.get(s.get("id")) or {}
    for x in D.calendrier or []:                     # titres connus du calendrier (épisodes à venir) quand Bazarr ne les a pas
        if x.get("serie") == s.get("id") and x.get("titre") and x.get("titre") != "TBA":
            noms.setdefault((x.get("s"), x.get("e")), x["titre"])
    out = []
    for sa in rel.get("saisons") or []:
        n = sa.get("saison")
        if n is None:
            continue
        eps, pres = [], []
        for e in sa.get("episodes") or []:
            present = e.get("etat") in ("au_niveau", "dessous")
            eps.append({"e": e.get("e"), "titre": noms.get((n, e.get("e"))), "etat": e.get("etat"), "st_fr": bool(e.get("st_fr")) if present else None})
            if present:
                pres.append(e)
        vus = {}
        for p in pids:
            par = D.vus.par.get(p, {})
            serie_vue = par.get("tv:%d" % int(tmdb)) == "vu"
            l = [e["e"] for e in eps if e["etat"] in ("au_niveau", "dessous") and (serie_vue or par.get("tv:%d:%d:%d" % (int(tmdb), n, e["e"])) == "vu")]
            if l:
                vus[p] = l
        langues = list(dict.fromkeys(l for e in pres for l in e.get("langues") or []))
        partout = [l for l in langues if all(l in (e.get("langues") or []) for e in pres)]
        n_st = sum(1 for e in pres if e.get("st_fr"))
        out.append({"s": n, "nb": sa.get("nb") or len(eps), "presents": len(pres), "a_venir": sa.get("a_venir") or 0, "vus": vus,
                    "langues": langues, "langues_partout": partout,
                    "sous_titres": ["fre"] if pres and n_st == len(pres) else [], "st_fr": n_st, "episodes": eps})
    # phrase seulement pour une saison qui diffère de la plupart des autres
    cles = [(tuple(sorted(x["langues_partout"])), x["st_fr"] == x["presents"]) for x in out if x["presents"]]
    commun = max(set(cles), key=cles.count) if cles else None
    for x in out:
        x["phrase"] = None
        if not x["presents"]:
            continue
        k = (tuple(sorted(x["langues_partout"])), x["st_fr"] == x["presents"])
        if k == commun:
            continue
        lp = _langues_mots(x["langues_partout"]) or "langue non relevée"
        if x["st_fr"] == x["presents"]:
            st = "sous-titres français partout"
        elif x["st_fr"]:
            st = "sous-titres français sur %d épisode%s sur %d" % (x["st_fr"], "s" if x["st_fr"] > 1 else "", x["presents"])
        else:
            st = "sans sous-titres français"
        x["phrase"] = "Saison %d : %s, %s." % (x["s"], lp, st)
    return out


def phrases_langues(sa):
    """Deux phrases pour la fiche : langues, sous-titres (ce qui est vrai pour toute la série, puis ce qui diffère)."""
    pres = [x for x in sa if x["presents"]]
    if not pres:
        return None
    partout = [l for l in pres[0]["langues_partout"] if all(l in x["langues_partout"] for x in pres)]
    tot, st = sum(x["presents"] for x in pres), sum(x["st_fr"] for x in pres)
    p1 = ("En %s sur tous les épisodes." % _langues_mots(partout)) if partout else "Les langues changent selon les saisons."
    p2 = "Sous-titres français sur tous les épisodes." if st == tot else (
        "Pas de sous-titres français." if not st else "Sous-titres français sur %d épisodes sur %d." % (st, tot))
    return {"langues": p1, "sous_titres": p2, "differences": [x["phrase"] for x in pres if x["phrase"]]}


MAX_REAL = 12
MAX_ACTEURS = 4
MAX_PAR_ACTEUR = 8


def calculer(D, sagas_res=None):
    titres = {}
    for t in D.radarr:
        if D.possede_film(t):
            f = D.film(t)
            titres["film-%d" % t] = dict(f, genre="movie")
    for t in D.series_tmdb:
        s = D.serie(t)
        if s["possede"]:
            titres[F.cle_serie(t)] = dict(s, genre="tv")
    par_real, par_acteur = {}, {}
    for cle, x in titres.items():
        for r in x["realisateurs"][:3]:
            par_real.setdefault(r, []).append(cle)
        for a in x["acteurs"][:6]:
            par_acteur.setdefault(a, []).append(cle)

    def carte(cle):
        x = titres[cle]
        return {"cle": cle, "genre": x["genre"], "tmdb": x["tmdb"] if x["tmdb"] > 0 else None, "titre": x["titre"], "annee": x["annee"], "affiche": x["affiche"], "enfants": x["enfants"]}
    tri = lambda c: -(titres[c]["annee"] or 0)
    saga_de = {}
    for s in (sagas_res or {}).get("sagas") or []:
        for i in s["ordre_histoire"] or s["ordre_sortie"]:
            saga_de.setdefault(i, s)
    out = {}
    bazarr = titres_episodes() if any(x["genre"] == "tv" for x in titres.values()) else {}
    pids = [p["id"] for p in D.profils]
    for cle, x in titres.items():
        reals = x["realisateurs"][:3]
        meme_real = []
        for r in reals:
            for c in sorted(par_real.get(r, []), key=tri):
                if c != cle and c not in [m["cle"] for m in meme_real]:
                    meme_real.append(dict(carte(c), personne=r))
        acteurs = []
        for a in x["acteurs"][:6]:
            autres = [carte(c) for c in sorted(par_acteur.get(a, []), key=tri) if c != cle][:MAX_PAR_ACTEUR]
            if autres:
                acteurs.append({"acteur": a, "phrase": "Avec %s, chez toi" % a, "titres": autres})
            if len(acteurs) >= MAX_ACTEURS:
                break
        saga = None
        s = saga_de.get(x["tmdb"]) if x["genre"] == "movie" else None
        if s:
            ordre = s["ordre_histoire"] or s["ordre_sortie"]
            rang = ordre.index(x["tmdb"]) + 1
            saga = {"id": s["id"], "nom": s["nom"], "rang": rang, "sur": len(ordre), "ordre": "histoire" if s["ordre_histoire"] else "sortie",
                    "phrase": "Film %d sur %d de %s%s." % (rang, len(ordre), "l'univers" if s["univers"] else "la saga", " « %s »" % s["nom"]),
                    "volets": [{"tmdb": i, "titre": s["volets"][str(i)]["titre"], "annee": s["volets"][str(i)]["annee"], "affiche": s["volets"][str(i)]["affiche"],
                                "possede": s["volets"][str(i)]["possede"], "enfants": s["volets"][str(i)]["enfants"], "courant": i == x["tmdb"]} for i in ordre]}
            sv = next((i for i in ordre[rang:] if not s["volets"][str(i)].get("a_venir")), None)
            if sv:
                v = s["volets"][str(sv)]
                saga["suivant"] = {"tmdb": sv, "titre": v["titre"], "possede": v["possede"],
                                   "phrase": "Le suivant : « %s »%s." % (v["titre"], "" if v["possede"] else ", pas chez toi")}
        q = D.qualite_film(x["tmdb"]) if x["genre"] == "movie" else None
        out[cle] = {"cle": cle, "genre": x["genre"], "tmdb": x["tmdb"], "titre": x["titre"], "annee": x["annee"], "duree_min": x["duree_min"],
                    "duree": F.duree_txt(x["duree_min"]), "classification": x["cert"], "enfants": x["enfants"], "genres": x["genres"],
                    "realisateurs": reals, "distribution": x["acteurs"][:8],
                    "roles": {n: r for n, r in (D.roles.get(x["tmdb"]) or [])[:10] if n and r} if x["genre"] == "movie" else {},
                    "qualite": {"image": {"palier": q["image"], "libelle": F.LIB_IMAGE[q["image"]]}, "son": {"palier": q["son"], "libelle": F.LIB_SON[q["son"]]},
                                "remux": q["remux"], "libelle": q["libelle"], "chez_toi": phrase_chez_toi(D, q)} if q and q["image"] else None,
                    "meme_realisateur": {"phrase": ("Du même réalisateur chez toi" if len(reals) == 1 else "Des mêmes réalisateurs chez toi") if meme_real else None,
                                         "titres": meme_real[:MAX_REAL]},
                    "memes_acteurs": acteurs, "saga": saga}
        if x["genre"] == "tv":
            sa = saisons_serie(D, x["tmdb"], bazarr, pids)
            out[cle]["saisons"] = sa
            out[cle]["langues_phrases"] = phrases_langues(sa)
            if x["tmdb"] < 0:                     # clé de repli « serie-tvdb-<id> » : pas d'identifiant TMDb
                out[cle].update(tmdb=None, tvdb=-x["tmdb"])
    personnes = {"realisateurs": {r: sorted(l, key=tri) for r, l in par_real.items() if len(l) >= 2},
                 "acteurs": {a: sorted(l, key=tri) for a, l in par_acteur.items() if len(l) >= 2}}
    return out, personnes


# ------------------------------------------------------------------------------------------------ index de la médiathèque (point 2 du 25/12 soir)
LANGUE_JA = {"ja", "Japanese"}


def sorte(genre, genres, langue, type_serie=None):
    """film | serie | anime | animation | documentaire. Même règle « animé » que la page (mediatheque.py) : série de type anime, ou
    langue japonaise avec le genre Animation ; puis Animation ; puis Documentaire."""
    g = set(genres or [])
    if type_serie == "anime" or (langue in LANGUE_JA and "Animation" in g):
        return "anime"
    if "Animation" in g:
        return "animation"
    if "Documentaire" in g:
        return "documentaire"
    return "film" if genre == "movie" else "serie"


def episodes_presents(D):
    """{tmdb série: [(s, e, épisode du relevé)]} : épisodes présents (au niveau ou en dessous), saison 0 comprise."""
    out = {}
    for sid, x in (D.series_releve or {}).items():
        s = D.series.get(int(sid)) if str(sid).isdigit() else None
        if not s or not s.get("tmdb"):
            continue
        L = out.setdefault(int(s["tmdb"]), [])
        for sa in x.get("saisons") or []:
            for e in sa.get("episodes") or []:
                if e.get("etat") in ("au_niveau", "dessous"):
                    L.append((sa.get("saison"), e.get("e"), e))
    return out


def ajouts(D, evs, mes, registre):
    """{cle: epoch} de la dernière arrivée RÉELLE (critère de nouveau.py : fichier téléchargé pour un titre qui n'en avait pas, import
    d'installation écarté), fusionnée avec le registre gardé d'un passage à l'autre (l'historique local ne garde que 35 jours)."""
    out = dict(registre or {})
    for j, cle, quoi, phrase, q, info in evs or []:
        if quoi in ("film", "saison", "episode"):
            out[cle] = max(int(q), int(out.get(cle) or 0))
    return out


def index(D, fi, evs, mes, registre, images):
    """fiches/index.json : une carte par titre chez toi, de quoi trier et filtrer dans la page sans ouvrir chaque fiche."""
    mes_ts = int(datetime.datetime.combine(mes, datetime.time()).timestamp()) if mes else None
    arr = ajouts(D, evs, mes, registre)
    eps = episodes_presents(D)
    pids = [p["id"] for p in D.profils]
    titres = []
    for cle in sorted(fi):
        x = fi[cle]
        t, genre = x["tmdb"] if x["tmdb"] is not None else -x["tvdb"], x["genre"]
        if genre == "movie":
            info = D.film(t)
            q = D.qualite_film(t) or {}
            dv = bool(q.get("dv")) or q.get("image") == 6
            pistes = (D.pistes_film.get(t) or {}).get("pistes") or []
            langues = list(dict.fromkeys(p[1] for p in pistes if isinstance(p, list) and len(p) > 1 and p[1]))
            st = list(dict.fromkeys((D.filtres.get(str(t)) or {}).get("sous_titres") or []))
            vu = {p: True for p in pids if D.vus.vu(p, "movie", t)}
            entame = {}
            img, son, remux = q.get("image") or 0, q.get("son") or 0, bool(q.get("remux"))
            date_secours = (D.filtres.get(str(t)) or {}).get("ajoute_le") or (D.radarr.get(t) or {}).get("ajoute")
            type_serie = None
        else:
            info = D.serie(t)
            L = eps.get(t) or []
            ims = [e.get("image") or "" for _, _, e in L]
            dv = any(" DV" in (" " + i) for i in ims)
            langues = list(dict.fromkeys(l for _, _, e in L for l in (e.get("langues") or [])))
            n_st = sum(1 for _, _, e in L if e.get("st_fr"))
            st = ["fre"] if L and n_st * 2 >= len(L) else []
            vu, entame = {}, {}
            for p in pids:
                par = D.vus.par.get(p, {})
                n = sum(1 for s_, e_, _ in L if s_ and par.get("tv:%d:%d:%d" % (t, s_, e_)) == "vu")     # hors saison 0
                tot = sum(1 for s_, _, _ in L if s_)
                if par.get("tv:%d" % t) == "vu" or (tot and n >= tot):
                    vu[p] = True
                elif n:
                    entame[p] = n
            hs = [F.hauteur_de(i) for i in ims if i]
            img = F.palier_image(max(set(hs), key=hs.count)) if hs else 0
            son, remux = 0, bool(ims) and sum(1 for i in ims if "Remux" in i) * 2 >= len(ims)
            date_secours = (D.series.get((D.series_tmdb.get(t) or {}).get("id")) or {}).get("ajoute")
            type_serie = (D.series_tmdb.get(t) or {}).get("type")
        aj = arr.get(cle)
        if not aj and date_secours and mes:
            j = F.jour(date_secours)
            if j and j >= mes:                         # arrivé après la mise en service mais sorti de l'historique local
                aj = int(datetime.datetime.combine(j, datetime.time(12)).timestamp())
        im = (images.get(cle) or {}).get("affiche") or {}
        c = {"cle": cle, "sorte": sorte(genre, x["genres"], info.get("langue"), type_serie), "titre": x["titre"], "annee": x["annee"],
             "duree_min": x["duree_min"], "genres": x["genres"], "enfants": x["enfants"], "image": img, "son": son, "remux": remux, "dv": dv,
             "langues": langues, "sous_titres": st, "vu": vu, "ajoute": aj or None, "affiche": im.get("grande")}
        if genre == "tv":
            c["entame"] = entame
        if not aj:
            c["installation"] = True
        titres.append(c)
    return {"genere": F.date_courte(D.auj), "maj": int(F.maintenant()), "cles": sorted(fi), "mise_en_service": mes_ts,
            "critere_ajoute": "« ajoute » = dernière arrivée réelle d'après le journal des imports (fichier téléchargé pour un titre qui n'en "
                              "avait pas ; pour une série, dernier épisode arrivé). Les titres importés avec la médiathèque existante "
                              "(installation des 13 et 14 décembre) n'ont pas de date : ajoute null et installation true ; les trier après.",
            "forme": "cles[] (fiches présentes, fiches/<cle>.json) ; titres[{cle, sorte film|serie|anime|animation|documentaire, titre, annee, "
                     "duree_min, genres[], enfants, image (palier 0-6), son (palier 0-5 ; 0 pour les séries), remux, dv, langues[] (codes à "
                     "3 lettres des pistes audio), sous_titres[] (codes ; série : « fre » si au moins la moitié des épisodes en a, "
                     "sous-titres posés à côté compris), vu{profil: true}, entame{profil: nb d'épisodes vus} (séries), ajoute (epoch)|null, "
                     "installation (true si importé avec la médiathèque existante), affiche (url locale 342 px ; 185 px : même nom en "
                     "-affiche-185.webp)|null}] ; mise_en_service (epoch) ; critere_ajoute (phrase)",
            "titres": titres}
