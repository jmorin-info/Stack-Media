# -*- coding: utf-8 -*-
"""sorties : dates de sortie détaillées et « bonne version attendue » (19/12/2026, chantier sorties-20261219), module de media-demandes
(stdlib seule), chargé par portail.init.

Source des dates : TMDb release_dates (par pays, types 1 à 6) lues par Ombi (/api/v2/Search/movie/<id>), déjà utilisées par dispo.py qui
les fusionne ; ici elles sont détaillées : cinéma FR, VOD FR (type 4), Blu-ray/4K UHD FR (type 5), télé/plateforme FR (type 6), et
premières dates numériques et physiques dans le monde (une WEB-DL 2160p sort avec la 1re sortie numérique, souvent aux États-Unis ;
un remux UHD avec la 1re sortie physique). Ombi ne transmet pas le champ « note » de TMDb : Blu-ray et 4K UHD ne sont pas distingués.

Fonctions :
  jalons(genre, tmdb, cache_seul)  -> {"jalons": [...], "bonne": {...}} pour la fiche, le calendrier et Ma liste ;
  sagas(profil)                    -> sagas Radarr incomplètes (collections, lecture seule de Radarr) ;
  fond()                           -> toutes les heures : préchauffe les dates (Ma liste, films surveillés), « demande automatique à la
                                      sortie numérique » des titres de Ma liste marqués (option par titre), alerte ntfy « version 4K DV /
                                      Atmos disponible » pour Ma liste (vérification de dispo plafonnée : 5 titres par passe, 1 par titre et par
                                      24 h, priorité de fond de dispo.py, donc dans le budget des tâches de fond des indexeurs).
Aucun secret renvoyé ni journalisé. Coupure : SORTIES_FOND=0 (variable d'environnement) arrête le fil de fond."""
import datetime, json, os, re, sys, threading, time

E = os.environ
CTX = {}
ETAT = os.path.join(os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db")), "sorties-etat.json")
# ia-autour-20261225 (dates) : la page n'estime plus rien elle-même. LA seule estimation est celle de la veille des dates de la station
# (/data/sorties/dates.json, scripts/sorties/dates-veille.py, contrat plan/ia-autour-20261225/dates/CONTRAT.md) : délai mesuré sur les
# films de la médiathèque, avec sa fourchette. « salle + 60 jours » ne sert plus que si ce fichier est absent (retour arrière).
JOURS_WEB_APRES_CINE = int(E.get("SORTIES_JOURS_WEB_APRES_CINE", "60"))
VEILLE = os.path.join(os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db")), "sorties", "dates.json")
_VEILLE = {"m": None, "d": None}
JOURS_REMUX_APRES_WEB = int(E.get("SORTIES_JOURS_REMUX_APRES_WEB", "28"))
AUTO_MAX, VERIF_MAX, FETCH_MAX = 3, 5, 40
PAYS = {"FR": "France", "US": "États-Unis", "GB": "Royaume-Uni", "DE": "Allemagne", "CA": "Canada", "AU": "Australie", "BE": "Belgique", "JP": "Japon"}
MOIS = ["", "janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
# marchés retenus pour la « première » sortie numérique ou physique (les WEB-DL viennent surtout des boutiques US, GB, CA, AU, DE) ;
# les territoires rattachés (Samoa américaines, Porto Rico…) dupliquent les dates US et faussaient le pays affiché.
MARCHES = set(filter(None, E.get("SORTIES_MARCHES", "US,GB,CA,AU,DE,FR,NL,IT,ES,JP,KR,BE,NZ,IE").split(",")))
_VERROU = threading.Lock()
_MEMO = {}
_SAGAS_TMDB = set()          # films de sagas affichés : leur fiche FR est préchauffée par la passe de fond (cache 30 j de dispo.py)


def init(ctx):
    CTX.update(ctx)
    if E.get("SORTIES_FOND", "1") == "1":
        threading.Thread(target=fond, daemon=True, name="sorties-fond").start()


def log(m):
    CTX["log"]("sorties : " + m)


def jour(s):
    try:
        return datetime.date.fromisoformat(str(s)[:10]) if s else None
    except ValueError:
        return None


def court(d):
    return "%d %s" % (d.day, MOIS[d.month]) + (" %d" % d.year if d.year != datetime.date.today().year else "")


def iso(d):
    return d.isoformat() if d else None


def veille():
    """Fichier de la veille des dates, relu quand il change. -> dict (titres, regle) ou None s'il est absent ou illisible."""
    try:
        m = os.stat(VEILLE).st_mtime
    except OSError:
        _VEILLE.update(m=None, d=None)
        return None
    if _VEILLE["m"] != m:
        try:
            with open(VEILLE, encoding="utf-8") as f:
                d = json.load(f)
            _VEILLE.update(m=m, d=d if isinstance(d, dict) and isinstance(d.get("titres"), dict) else None)
        except (OSError, ValueError):
            _VEILLE.update(m=m, d=None)
    return _VEILLE["d"]


def de_ep(t):
    """Epoch (nombre) -> date ; tout autre type -> None, jamais d'exception."""
    if isinstance(t, bool) or not isinstance(t, (int, float)):
        return None
    try:
        return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).date()
    except (OverflowError, OSError, ValueError):
        return None


# ---------------------------------------------------------------- dates détaillées d'un film
def _detail_film(det):
    par = {}
    for p in (det.get("releaseDates") or {}).get("results") or []:
        code = p.get("isoCode") or "?"
        for r in p.get("releaseDate") or []:
            d, t = jour(r.get("releaseDate")), r.get("type")
            if d and t in (1, 2, 3, 4, 5, 6):
                par.setdefault(code, {}).setdefault(t, []).append(d)
    mn = lambda l: min(l) if l else None

    def premier(types, pays=None):
        best = None
        for code, ty in par.items():
            if (pays and code != pays) or (not pays and code not in MARCHES):
                continue
            for t in types:
                d = mn(ty.get(t))
                if d and (best is None or d < best[0]):
                    best = (d, code)
        return best
    fr = par.get("FR") or {}
    dn = jour(det.get("digitalReleaseDate"))
    num = premier((4,))
    if dn and (not num or dn < num[0]):
        num = (dn, "US")
    return {"cine_fr": iso(mn(fr.get(3)) or mn(fr.get(2))), "cine_monde": iso((premier((3,)) or premier((2,)) or (None,))[0]),
            "vod_fr": iso(mn(fr.get(4))), "phys_fr": iso(mn(fr.get(5))),
            "tv_fr": [iso(d) for d in sorted(set(fr.get(6) or []))],
            "num_monde": iso(num[0]) if num else None, "num_pays": num[1] if num else None,
            "phys_monde": iso((premier((5,)) or (None,))[0]), "phys_pays": (premier((5,)) or (None, None))[1],
            "statut_tmdb": det.get("status") or ""}


def dates_film(tmdb, cache_seul=False):
    """Dates détaillées (cache dispo.db, table meta, clé sorties:movie:<id> : 3 j si une date est proche, 30 j sinon)."""
    dispo = CTX["dispo"]
    cle = "sorties:movie:%d" % tmdb
    c = dispo.lire("meta", cle, 0)
    if c:
        a = datetime.date.today()
        proches = [jour(v) for k, v in c.items() if k in ("cine_fr", "vod_fr", "phys_fr", "num_monde", "phys_monde") and v]
        ttl = 3 * 86400 if any(abs((d - a).days) <= 120 for d in proches if d) or not proches else 30 * 86400
        if cache_seul or time.time() - (c.get("_maj") or 0) < ttl:
            return c
    if cache_seul:
        return None
    det = dispo.ombi("/api/v2/Search/movie/%d" % tmdb) or {}
    if not det.get("title"):
        return c
    d = _detail_film(det)
    d["_maj"] = int(time.time())
    dispo.ecrire("meta", cle, d)
    return d


# ---------------------------------------------------------------- vrai FEL (lot E, 30/12/2026 : information seulement)
# /data/fonctions/fel.json (scripts/fonctions/fel.py, catalogue public relu la nuit). Règle du 30/12 : rien ne cherche, ne choisit ni ne
# prend de version ; ni lien ni bouton vers une version. Seulement « ce film existe sur un disque FEL ». Profil Enfants : rien.
FONCTIONS = E.get("FONCTIONS_DOSSIER", "/data/fonctions")
_FEL, _FEL_V = {"m": None, "d": {}}, threading.Lock()   # verrou à part : passe() tient _VERROU pendant jalons()
MOIS_LONGS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")


def fel_table():
    """{tmdb (texte): date du disque AAAA-MM-JJ | ""} ; {} si le fichier manque ou n'est pas lisible. Relu quand il change."""
    p = os.path.join(FONCTIONS, "fel.json")
    try:
        m = os.stat(p).st_mtime_ns
    except OSError:
        return {}
    with _FEL_V:
        if _FEL["m"] == m:
            return _FEL["d"]
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        fm = d.get("films") if isinstance(d, dict) and isinstance(d.get("films"), dict) else {}
        fm = {k: (v if isinstance(v, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", v) else "") for k, v in fm.items() if isinstance(k, str) and k.isdigit()}
    except (OSError, ValueError, RecursionError):
        fm = {}
    with _FEL_V:
        _FEL.update(m=m, d=fm)
    return fm


def _adulte(profil):
    f_ = sys.modules.get("foyer")
    try:
        return not (f_.enfant(profil) if f_ else profil == "enfants")
    except Exception:
        return profil != "enfants"


def fel_date(tmdb, profil="parent", table=None):
    """Date du disque FEL (« » si inconnue) d'un film, ou None : pas au catalogue, ou profil Enfants."""
    if not _adulte(profil) or isinstance(tmdb, bool) or not str(tmdb).isdigit():
        return None
    return (fel_table() if table is None else table).get(str(int(tmdb)))


def fel_ligne(day):
    """[pur] « Vrai FEL : disque du 22 mai 2018 », ou « Existe en vrai FEL » (même texte que scripts/fonctions/fel.py, repris de Moonlight)."""
    try:
        y, m, d = (int(x) for x in str(day or "").split("-"))
        return "Vrai FEL : disque du %s %s %d" % ("1er" if d == 1 else d, MOIS_LONGS[m - 1], y)
    except (ValueError, IndexError):
        return "Existe en vrai FEL"


# ---------------------------------------------------------------- jalons + « bonne version attendue »
def _jalon(quoi, d, pays="", estime=False, cle=""):
    a = datetime.date.today()
    return {"quoi": quoi, "date": iso(d), "date_txt": court(d), "passe": d <= a, "estime": estime, "pays": PAYS.get(pays, pays), "cle": cle}


def jalons(genre, tmdb, cache_seul=False, profil="parent"):
    a = datetime.date.today()
    dispo = CTX["dispo"]
    sortie = {"jalons": [], "bonne": None}
    if genre == "movie":
        fd = jour(fel_date(tmdb, profil))         # lot E (30/12) : jalon d'information « Vrai FEL » (date du disque) ; Enfants : rien
        if fd:
            sortie["jalons"].append(_jalon("Existe en vrai FEL (disque Dolby Vision complet)", fd, cle="fel"))
        try:
            d = dates_film(tmdb, cache_seul)
        except Exception as e:
            log("dates %d : %s" % (tmdb, e if isinstance(e, dispo.Erreur) else type(e).__name__))
            d = None
        if not d:
            return sortie
        J = sortie["jalons"]
        cfr, cmo = jour(d.get("cine_fr")), jour(d.get("cine_monde"))
        if cfr:
            J.append(_jalon("Au cinéma en France", cfr, cle="cinema"))
        elif cmo:
            J.append(_jalon("Au cinéma (hors France)", cmo, cle="cinema"))
        num, vod = jour(d.get("num_monde")), jour(d.get("vod_fr"))
        if num and (not vod or num < vod):
            J.append(_jalon("En numérique (%s)" % PAYS.get(d.get("num_pays"), d.get("num_pays") or "monde"), num, d.get("num_pays"), cle="numerique"))
        if vod:
            J.append(_jalon("En VOD en France", vod, "FR", cle="vod"))
        pmo, pfr = jour(d.get("phys_monde")), jour(d.get("phys_fr"))
        if pmo and (not pfr or pmo < pfr):
            J.append(_jalon("En Blu-ray / 4K UHD (%s)" % PAYS.get(d.get("phys_pays"), d.get("phys_pays") or "monde"), pmo, d.get("phys_pays"), cle="physique"))
        if pfr:
            J.append(_jalon("En Blu-ray / 4K UHD en France", pfr, "FR", cle="physique_fr"))
        for t in d.get("tv_fr") or []:
            t = jour(t)
            if t and (t >= a - datetime.timedelta(days=60)) and (not cfr or t > cfr):
                J.append(_jalon("À la télé ou sur une plateforme en France", t, "FR", cle="tv"))
                break
        J.sort(key=lambda x: x["date"])
        # bonne version (profil parent : 4K DV ; enfants : meilleure version MULTi, mêmes dates)
        web_est = False
        web = num
        base = cmo or cfr
        V = veille()
        vt = ((V or {}).get("titres") or {}).get("film-%d" % tmdb)
        vt = vt if isinstance(vt, dict) else {}
        vv = vt.get("video") if isinstance(vt.get("video"), dict) else {}
        four = None
        if not web:
            if V is None:                        # veille des dates absente (retour arrière) : ancien calcul, au jugé
                if base:
                    web, web_est = base + datetime.timedelta(days=JOURS_WEB_APRES_CINE), True
            elif vv.get("estimee") is True and de_ep(vv.get("t")):
                web, web_est = de_ep(vv["t"]), True
                if de_ep(vv.get("t_min")) and de_ep(vv.get("t_max")):
                    four = (de_ep(vv["t_min"]), de_ep(vv["t_max"]))
        remux, remux_est = pmo, False
        if not remux and web:
            nj = (((V or {}).get("regle") or {}).get("num_vers_physique") or {}).get("mediane")   # délai numérique -> disque mesuré lui aussi
            nj = nj if isinstance(nj, int) and not isinstance(nj, bool) and 0 < nj < 400 else JOURS_REMUX_APRES_WEB
            remux, remux_est = web + datetime.timedelta(days=nj), True
        st = None
        try:
            st = dispo.statut_cache("movie", tmdb)
        except Exception:
            st = None
        sortie["bonne"] = bonne_version(st, web, web_est, remux, remux_est, profil, four)
        if sortie["bonne"] and web_est:
            sortie["bonne"].update(t=vv.get("t") if four else None, t_min=vv.get("t_min") if four else None, t_max=vv.get("t_max") if four else None)
        rp = vt.get("repousse") if isinstance(vt.get("repousse"), dict) else {}
        if isinstance(rp.get("libelle"), str) and isinstance(rp.get("detail"), str):
            sortie["repousse"] = {"sens": "avance" if rp.get("sens") == "avance" else "repousse", "libelle": rp["libelle"], "detail": rp["detail"],
                                  "apres": rp.get("apres") if isinstance(rp.get("apres"), int) else None,
                                  "avant": rp.get("avant") if isinstance(rp.get("avant"), int) else None}
        if vv.get("confiance") in ("confirmee", "une_source", "constatee", "estimee", "inconnue"):
            sortie["confiance"] = vv["confiance"]
    else:
        try:
            m = dispo.lire("meta", "tv:%d" % tmdb, 0) if cache_seul else dispo.meta("tv", tmdb)
        except Exception:
            m = None
        m = m or {}
        p, n = jour(m.get("sortie")), jour(m.get("prochain"))
        if p and p > a:
            sortie["jalons"].append(_jalon("Premier épisode", p, cle="premiere"))
        if n and n >= a and n != p:
            sortie["jalons"].append(_jalon("Prochain épisode", n, cle="prochain"))
        if p and p > a:
            sortie["bonne"] = {"etat": "attendu", "date": iso(p), "texte": "WEB-DL 4K attendue le jour de la diffusion (%s) ou le lendemain" % court(p), "court": "4K le %s" % court(p)}
        elif n and n >= a:
            sortie["bonne"] = {"etat": "attendu", "date": iso(n), "texte": "Épisodes en WEB-DL 4K le jour de leur diffusion ou le lendemain (prochain : %s)" % court(n), "court": ""}
    return sortie


def bonne_version(st, web, web_est, remux, remux_est, profil, four=None):
    """Pastille « bonne version attendue vers … » (WEB-DL 2160p DV, puis remux UHD) ou état réel si une version a été vérifiée."""
    a = datetime.date.today()
    st = st or {}
    if st.get("code") == "bib":
        return None                              # dans la médiathèque : le bloc « Qualité et langue » de la fiche suffit
    if st.get("code") == "dispo" and st.get("release"):
        q = CTX["tech"](0, "", "", "", st.get("release") or "")
        return {"etat": "dispo", "texte": "Trouvable tout de suite : %s" % (" · ".join(q) if q else "version conforme vérifiée"), "court": " · ".join(q) or "Trouvable",
                "qualite": q}
    vis = "WEB-DL 4K" if profil != "enfants" else "Version numérique"
    if web and web > a:
        t = ("%s attendue vers le %s" if web_est else "%s attendue le %s") % (vis, court(web))
        if web_est:                              # ia-autour-20261225 (dates) : toujours dite « date estimée », avec sa fourchette quand elle existe
            t += " (date estimée, entre le %s et le %s)" % (court(four[0]), court(four[1])) if four else " (date estimée)"
        if remux and profil != "enfants":
            t += " ; remux UHD vers le %s" % court(remux)
        return {"etat": "attendu", "date": iso(web), "texte": t, "court": "4K %s %s" % ("vers" if web_est else "le", court(web)),
                "estime": web_est}
    if web and remux and remux > a:
        return {"etat": "attendu", "date": iso(remux), "texte": "Sorti en numérique le %s ; remux UHD attendu vers le %s%s" % (court(web), court(remux), " (date estimée)" if remux_est else "")
                + (". Pas encore repéré en cache AllDebrid (vérification la nuit)" if st.get("code") == "indispo" else ""),
                "court": "remux vers %s" % court(remux), "estime": remux_est}
    if web:
        return {"etat": "sorti", "date": iso(web), "texte": "Sorti en numérique le %s%s" % (court(web), " ; pas encore repéré en cache AllDebrid (vérification la nuit)" if st.get("code") == "indispo" else ""),
                "court": ""}
    return None


# ---------------------------------------------------------------- état (alertes envoyées, demandes automatiques faites)
def etat_lire():
    try:
        with open(ETAT, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def etat_ecrire(d):
    tmp = ETAT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ETAT)


# ---------------------------------------------------------------- option « demander automatiquement à la sortie numérique » (Ma liste)
def liste_auto(profil, genre, tmdb, actif):
    """Ajoute le titre à Ma liste s'il n'y est pas et pose/retire l'option auto. -> message."""
    P = CTX["portail"]
    with P._ML_VERROU:
        d = P.liste_lire()
        l = d.get(profil) or []
        x = next((x for x in l if x.get("type") == genre and int(x.get("tmdb") or 0) == tmdb), None)
        if not x:
            x = {"type": genre, "tmdb": tmdb, "ajoute": int(time.time())}
            l.insert(0, x)
        if actif:
            x["auto"] = True
        else:
            x.pop("auto", None)
        d[profil] = l[:300]
        tmp = P.MA_LISTE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, P.MA_LISTE)
    P._MEMO.pop("ma-liste:" + profil, None)
    P._MEMO.pop("calendrier:" + profil, None)
    if not actif:
        return "Demande automatique désactivée (le titre reste dans Ma liste)."
    return ("Ajouté à Ma liste. Il sera demandé automatiquement le jour de sa sortie numérique, avec une notification."
            if genre == "movie" else "Ajouté à Ma liste. La série sera demandée automatiquement à la diffusion du premier épisode, avec une notification.")


def est_auto(profil, genre, tmdb):
    try:
        return any(x.get("type") == genre and int(x.get("tmdb") or 0) == int(tmdb) and x.get("auto") for x in CTX["portail"].liste_lire().get(profil) or [])
    except (TypeError, ValueError):
        return False


# ---------------------------------------------------------------- sagas incomplètes (collections Radarr, lecture seule)
def noms_sagas_fr():
    """idees-20261226 : {identifiant TMDb de la collection: nom français}, d'après collections.json (rayons « saga-<id> » de collec.py,
    recalculés chaque heure sur la station). Lecture seule ; module absent ou fichier illisible : {} (nom de Radarr, comme avant)."""
    co = sys.modules.get("collec")
    try:
        d = co.donnees() if co and hasattr(co, "donnees") else None
        L = d.get("collections") if isinstance(d, dict) else None
        return {x["id"][5:]: x["titre"].strip() for x in L or [] if isinstance(x, dict) and isinstance(x.get("id"), str) and x["id"].startswith("saga-")
                and isinstance(x.get("titre"), str) and x["titre"].strip()}
    except Exception:
        return {}


def sagas(profil):
    def f():
        P = CTX["portail"]
        cols = CTX["arr"]("movie", "collection") or []
        a = datetime.date.today().year
        res = []
        for c in cols:
            films = c.get("movies") or []
            presents = [m for m in films if m.get("isExisting")]
            manq = [m for m in films if not m.get("isExisting") and not m.get("isExcluded") and m.get("status") == "released" and (m.get("year") or a) <= a]
            if not presents or not manq or len(films) < 2:
                continue
            res.append((len(presents) / len(films), len(presents), c, presents, manq))
        res.sort(key=lambda r: (-r[0], -r[1], r[2].get("title") or ""))
        sortie, noms = [], noms_sagas_fr()
        tfr = getattr(P, "_titre_fr", None)
        for ratio, n, c, presents, manq in res:
            nom = noms.get(str(c.get("tmdbId") or "")) or re.sub(r"\s*(Collection|- Saga|Saga)$", "", c.get("title") or "").strip()
            for m in sorted(manq, key=lambda m: m.get("year") or 0)[:2]:
                tmdb = m.get("tmdbId")
                if not tmdb:
                    continue
                genres = m.get("genres") or []
                if profil == "enfants" and (not P.pour_enfants(genres, m.get("certification") or "") or P.exclu("movie", tmdb, m.get("title"))):
                    continue
                poster = next((i.get("remoteUrl") for i in m.get("images") or [] if i.get("coverType") == "poster" and i.get("remoteUrl")), "")
                # idees-20261226 : titre français de la fiche déjà en cache (préchauffée par fond()) ; Radarr ne donne que le titre anglais
                # (« Despicable Me 4 », « Serial (Bad) Weddings » pour « Qu'est-ce qu'on a fait au Bon Dieu ? ») ; sans fiche : titre de Radarr
                try:
                    titre = tfr("movie", int(tmdb), m.get("title") or "?") if tfr else m.get("title")
                except Exception:
                    titre = m.get("title")
                x = P.carte_meta("movie", tmdb, {"titre": titre, "poster": poster, "annee": m.get("year"), "genres": genres,
                                                  "raison": "Saga %s : tu en as %d sur %d" % (nom, len(presents), len(presents) + len(manq))}, profil)
                x["saga"] = nom
                sortie.append(x)
                _SAGAS_TMDB.add(tmdb)
            if len(sortie) >= 30:
                break
        return {"items": sortie, "n_sagas": len(res), "maj": int(time.time())}
    return CTX["portail"].memo("sagas:" + profil, 3600, f)


# ---------------------------------------------------------------- fil de fond (toutes les heures)
# ia-autour-20261225 : « Sortie numérique : demande lancée » a sonné le 25/12 à 00:26 : cet envoi passait à côté des heures calmes et de la
# politique (lib_commun.POLITIQUE : « demande lancée » = journal, « … est sorti en 4K » et un échec de demande automatique = bilan du matin).
# Aucune de ces trois notifications ne sonne : sujet du bilan (media-nuit, sans abonnement, relu par le bilan de 07:30), priorité 2.
# Politique coupée (fichier notifs-politique.off, NOTIFS_POLITIQUE=0) : heures calmes seulement, comme les autres envois de la page.
def _sujet_ntfy(sorte):
    nc = sys.modules.get("nuit_calme")               # importé par serveur.py depuis /opt/media-lib ; absent : sujet habituel
    if nc is None:
        return None
    try:
        if sorte == "Demande lancée":
            return nc.sujet_page(sorte)               # « journal » de jour comme de nuit
        if os.environ.get("NOTIFS_POLITIQUE") == "0" or os.path.exists(getattr(nc, "INTERRUPTEUR_POLITIQUE", "")):
            return nc.sujet(urgent=False)
        return nc.SUJET_NUIT                          # classe B : bilan du matin
    except Exception:
        return None


def _ntfy(titre, message, poster="", clic="", tags=None, sorte="bilan"):
    n = CTX.get("ntfy")
    if n:
        topic = _sujet_ntfy(sorte)
        n(titre, message, tags or ["calendar"], poster, None, 2 if topic else 3, clic, topic=topic)


def passe():
    """Une passe : préchauffage des dates, demandes automatiques, alertes « bonne version disponible »."""
    P, dispo = CTX["portail"], CTX["dispo"]
    a = datetime.date.today()
    public = CTX.get("public", "http://10.0.0.10:8480")
    liste = P.liste_lire()
    # 1. préchauffage des dates (Ma liste + films surveillés sans fichier autour de leur sortie)
    films = []
    for profil in ("parent", "enfants"):
        films += [int(x["tmdb"]) for x in liste.get(profil) or [] if x.get("type") == "movie" and str(x.get("tmdb", "")).isdigit()]
    for t in dispo.titres_arr("movie"):
        if t.get("monitored") and not t.get("hasFile") and t.get("tmdbId"):
            ds = [jour(t.get(k)) for k in ("inCinemas", "digitalRelease", "physicalRelease")]
            if any(d and -120 <= (d - a).days <= 365 for d in ds):
                films.append(t["tmdbId"])
    n = 0
    for tmdb in dict.fromkeys(films):
        if dates_film(tmdb, True) and time.time() - (dates_film(tmdb, True).get("_maj") or 0) < 3 * 86400:
            continue
        if n >= FETCH_MAX:
            break
        try:
            dates_film(tmdb)
        except Exception as e:
            log("préchauffage %d : %s" % (tmdb, e if isinstance(e, dispo.Erreur) else type(e).__name__))
        n += 1
        time.sleep(0.5)
    for tmdb in list(_SAGAS_TMDB)[:30]:
        if not dispo.lire("meta", "movie:%d" % tmdb, 0):
            try:
                dispo.meta("movie", tmdb)
                time.sleep(0.5)
            except Exception:
                pass
    # 2. demandes automatiques et 3. alertes
    et = etat_lire()
    et.setdefault("auto", {})
    et.setdefault("alertes", {})
    et.setdefault("verif", {})
    faits = verifs = 0
    for profil in ("parent", "enfants"):
        for x in liste.get(profil) or []:
            genre = x.get("type")
            if genre not in ("movie", "tv") or not str(x.get("tmdb", "")).isdigit():
                continue
            tmdb = int(x["tmdb"])
            cle = "%s:%d" % (genre, tmdb)
            try:
                loc = dispo.local(genre, tmdb)
            except Exception:
                loc = None
            if loc:
                continue                     # déjà dans Radarr/Sonarr ou dans Kodi : les notifications d'import prennent le relais
            j = jalons(genre, tmdb, True, profil)
            try:
                m = dispo.meta(genre, tmdb)
            except Exception:
                continue
            titre = m.get("titre") or cle
            sorti_num = False
            if genre == "movie":
                d = dates_film(tmdb, True) or {}
                w = jour(d.get("num_monde"))
                sorti_num = bool(w and w <= a) or (not w and dispo.doit_chercher("movie", m) and (m.get("statut_tmdb") == "Released"))
            else:
                p = jour(m.get("sortie"))
                sorti_num = bool(p and p <= a)
            st = None
            try:
                st = dispo.statut_cache(genre, tmdb)
            except Exception:
                pass
            # demande automatique (option par titre)
            ka = "%s:%s" % (profil, cle)
            deja = et["auto"].get(ka)    # REVUE-CODE M-3 : un échec est retenté après 24 h
            if x.get("auto") and (not deja or (not deja.get("ok") and time.time() - deja.get("quand", 0) > 86400)) and (sorti_num or (st or {}).get("code") == "dispo") and faits < AUTO_MAX:
                try:      # chaine-page-20261228 : déjà chez la station (demande en pause, sans fichier : dispo.local ne le dit pas) : ni essai ni notification
                    la = P.deja_la(genre, tmdb)
                except Exception:
                    la = None
                if la:
                    et["auto"][ka] = {"quand": int(time.time()), "ok": True, "message": "déjà demandé, rien à faire"}
                    etat_ecrire(et)
                    log("demande automatique %s : déjà demandé, rien à faire" % ka)
                    continue
                try:
                    ok, msg = P.ajouter(genre, tmdb, "demander", profil)
                except Exception as e:
                    ok, msg = False, "échec (%s)" % (e if isinstance(e, (CTX["Erreur"], dispo.Erreur)) else type(e).__name__)
                et["auto"][ka] = {"quand": int(time.time()), "ok": ok, "message": msg}
                etat_ecrire(et)              # REVUE-CODE M-3 : écrit tout de suite (un redémarrage ne rejoue pas la demande)
                faits += 1
                log("demande automatique %s : %s" % (ka, msg))
                _ntfy("Sortie numérique : demande lancée" if ok else "Demande automatique impossible",
                      "« %s » : %s" % (titre, msg), m.get("poster") or "", "%s/#fiche/%s/%d" % (public, genre, tmdb), ["calendar", "inbox_tray"] if ok else ["warning"],
                      sorte="Demande lancée" if ok else "bilan")
                continue
            # alerte « bonne version disponible » (films de Ma liste non demandés)
            if genre == "movie" and sorti_num and profil == "parent":
                if st and st.get("code") == "dispo" and st.get("release"):
                    q = CTX["tech"](0, "", "", "", st.get("release") or "")
                    if "4K" in q and any(b in q for b in ("DV FEL", "DV MEL", "Dolby Vision", "Atmos", "DTS:X")) and cle not in et["alertes"]:
                        et["alertes"][cle] = int(time.time())
                        _ntfy("%s est sorti en 4K" % titre, "Version %s disponible (cache AllDebrid). Touche pour la fiche : Demander ou Me prévenir." % " · ".join(q),
                              m.get("poster") or "", "%s/#fiche/movie/%d" % (public, tmdb), ["sparkles"])
                elif verifs < VERIF_MAX and time.time() - et["verif"].get(cle, 0) > 86400 and dispo.doit_chercher("movie", m):
                    et["verif"][cle] = int(time.time())
                    etat_ecrire(et)          # REVUE-CODE M-3
                    dispo.demander("movie", tmdb, 9)      # priorité de fond : file et plafonds de dispo.py
                    verifs += 1
    # ménage : entrées de plus de 120 jours
    lim = time.time() - 120 * 86400
    for k in ("alertes", "verif"):
        et[k] = {c: v for c, v in et[k].items() if v > lim}
    etat_ecrire(et)
    return {"prechauffes": n, "auto": faits, "verifs": verifs}


def fond():
    time.sleep(150)
    while True:
        try:
            with _VERROU:
                r = passe()
            if r["prechauffes"] or r["auto"] or r["verifs"]:
                log("passe : %s" % r)
        except Exception as e:
            log("passe : %s" % (e if isinstance(e, CTX["dispo"].Erreur) else type(e).__name__))
        time.sleep(3600)


# ---------------------------------------------------------------- API à jeton pour la future rangée Kodi « Sorties de Ma liste » (19/12/2026)
def api_ma_liste(profil):
    """Titres de Ma liste pas encore dans la médiathèque, avec leur prochaine date utile et la pastille courte (cache seulement, aucune requête)."""
    P, dispo = CTX["portail"], CTX["dispo"]
    a = datetime.date.today()
    sortie = []
    for x in P.liste_lire().get(profil) or []:
        genre = x.get("type")
        if genre not in ("movie", "tv") or not str(x.get("tmdb", "")).isdigit():
            continue
        tmdb = int(x["tmdb"])
        try:
            if dispo.local(genre, tmdb):
                continue
        except Exception:
            pass
        J = jalons(genre, tmdb, True, profil)
        m = dispo.lire("meta", "%s:%d" % (genre, tmdb), 0) or {}
        futurs = [j for j in J.get("jalons") or [] if not j["passe"] and j.get("cle") != "fel"]     # lot E : le FEL n'est pas une sortie à attendre
        b = J.get("bonne") or {}
        st = None
        try:
            st = dispo.statut_cache(genre, tmdb)
        except Exception:
            pass
        sortie.append({"type": genre, "tmdb": tmdb, "titre": m.get("titre") or "", "annee": m.get("annee"), "poster": m.get("poster") or "",
                       "fanart": m.get("fanart") or "", "auto": bool(x.get("auto")), "code": (st or {}).get("code") or "",
                       "prochaine": ({"quoi": futurs[0]["quoi"], "date": futurs[0]["date"], "date_txt": futurs[0]["date_txt"]} if futurs else None),
                       "bonne_court": b.get("court") or "", "bonne": b.get("texte") or "", "bonne_date": b.get("date")})
    sortie.sort(key=lambda s: (s["code"] != "dispo", (s["prochaine"] or {}).get("date") or s.get("bonne_date") or "9999"))
    return {"items": sortie, "maj": int(time.time())}
