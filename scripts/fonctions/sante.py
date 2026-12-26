# -*- coding: utf-8 -*-
"""sante.py : santé de la médiathèque, lisible par un non-technicien, avec un point par jour (chantier fonctions-20261225).

Chiffres sourcés un par un (chaque ligne dit d'où elle vient) : fichiers mesurés (collections.json, pistes-audio.json, series-releve.json),
files de qualité (config/qualite/file-remux.json, file-son-animation.json, series-montee.json, remplacements-langue/etat.json),
remplacements (data/qualite/retours.json), veille des liens (data/liens/etat.json), place disque (intelligence/anticiper/espace.json).
Aucun réseau. L'historique est un point par jour (le dernier calcul du jour remplace le précédent du même jour), 400 jours gardés.

pwa-suite-20261224, lot Santé 2 (26/12) : chiffres revérifiés un par un contre les sources.
  - épisode : classe d'image par la hauteur mesurée, une image large 720p (577 à 699 lignes) n'est plus comptée en définition standard ;
  - file d'amélioration : films DISTINCTS (un film présent dans les deux files n'est plus compté deux fois) ; les files sont lues, jamais modifiées ;
  - « Qualité des séries » : « à voir » seulement s'il reste des épisodes en définition standard de séries diffusées en HD (origine : année de la
    série, format 4:3 d'origine déjà en cache) ; sinon l'origine est dite (définition standard, ou inconnue) ;
  - detail{films, series, langues} : ce qui manque à chaque titre, sans aucune action.
origine-20261226 : origine d'une saison d'une série antérieure à 2009 d'après sa VRAIE date de première diffusion (base locale de Sonarr, lecture
seule) au lieu de l'estimation « année + n - 1 » ; seuils prudents par chaîne (voir SEUIL_HD*)."""
import datetime, json, os, re

import fonctions_commun as F

VO_REGLES = ("vo-stfr", "anime")
# audit-langues-20261226 : un sous-titre français EXTERNE complet à côté du FILM compte (même règle que le relevé des séries,
# scripts/qualite/series-releve.py st_fr_externe) ; avant, seuls les sous-titres intégrés lus par Radarr comptaient pour les films.
RX_ST_FR = re.compile(r"\.(fr|fre|fra)(\.(sdh|hi|cc))?\.(srt|ass|ssa|sub|sup)$", re.I)
KODI_LOCAL = (("smb://10.0.0.10/trident/films/", "/srv/media/trident/Films/"), ("smb://10.0.0.10/trident/series/", "/srv/media/trident/Séries/"),
              ("smb://10.0.0.10/media/", "/srv/media/library/"))
# Sous-titres vérifiés à la main ou par l'audit, que les relevés Radarr/Sonarr ne peuvent pas voir : piste intégrée étiquetée « und »
# mais française (nom de piste ou texte lu), sous-titres français INCRUSTÉS dans l'image (liste ST_INCRUSTES de bazarr-profil-audio.py,
# vérifiée à l'image le 22/12). Fichier facultatif ; absent : rien ne change.
ST_VERIFIES = os.environ.get("SANTE_ST_VERIFIES", os.path.join(F.RACINE, "config/qualite/sous-titres-verifies.json"))


def _local(cle_kodi):
    for a, b in KODI_LOCAL:
        if (cle_kodi or "").startswith(a):
            return b + cle_kodi[len(a):]
    return None


def st_fr_externe_film(cle_kodi, lister=os.listdir):
    """Un sous-titre français complet (pas « forced ») posé à côté du film : « <nom de la vidéo>.fr.srt » et variantes."""
    p = _local(cle_kodi)
    if not p:
        return False
    d, base = os.path.dirname(p), os.path.splitext(os.path.basename(p))[0]
    try:
        noms = lister(d)
    except OSError:
        return False
    return any(x.startswith(base + ".") and RX_ST_FR.search(x) and "forced" not in x.lower() for x in noms)


def st_verifies(chemin=None):
    try:
        v = json.load(open(chemin or ST_VERIFIES, encoding="utf-8")) or {}
    except (OSError, ValueError):
        v = {}
    films = {int(x) for x in v.get("films_st_fr") or [] if str(x).isdigit()}
    eps = set(v.get("episodes_st_fr") or [])                        # « <id série Sonarr>:S01E02 »
    inc = {int(k): (None if s in (None, "toutes") else set(s)) for k, s in (v.get("series_incrustees") or {}).items() if str(k).isdigit()}
    return films, eps, inc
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

# ---------------------------------------------------------------- pwa-suite-20261224, lot Santé 2 (26/12) : chiffres revérifiés, détail par carte
# Origine d'un épisode : « hd » (série diffusée en HD : un épisode en définition standard est vraiment améliorable), « sd » (image 4:3
# d'origine, d'après animes-format-origine.json, déjà en cache), « inconnue » (rien d'établi : ni compté « à voir », ni dit sans issue).
ANNEE_HD = 2009          # TNT HD en France (fin 2008), fin de l'analogique aux États-Unis (2009) : une série diffusée depuis est produite en HD
# origine-20261226 (accord jmorin du 26/12) : pour une série plus ancienne, la VRAIE date de première diffusion de chaque saison remplace
# l'estimation « année + n - 1 ». Source : base locale de Sonarr (config/sonarr/sonarr.db, table Episodes, AirDate des métadonnées TVDB déjà
# en cache), lue en LECTURE SEULE, sans réseau ; plus petite date de la saison (le choix le plus prudent). Base absente ou illisible : estimation
# d'avant. Seuils (date de première diffusion de la saison) :
#   - grands réseaux américains (ABC, CBS, NBC, FOX, The CW, HBO) : 1er septembre 2007 (saison 2007-2008 : toute la grille de fiction de soirée
#     de ces réseaux est diffusée en HD ; avant, de 2004 à 2007, le passage se fait série par série, donc rien n'est sûr) ;
#   - animés japonais : 24 juillet 2011 (fin de la diffusion analogique au Japon ; avant, beaucoup d'animés restent produits en SD) ;
#   - autres chaînes (câble américain, Europe, Australie…) : 1er janvier 2009 (comme ANNEE_HD : TNT HD en France fin 2008, fin de l'analogique
#     aux États-Unis en 2009).
# Avant le seuil : « origine inconnue » (ni promise améliorable, ni dite sans issue).
SONARR_DB = os.environ.get("SANTE_SONARR_DB", os.path.join(F.RACINE, "config/sonarr/sonarr.db"))
SEUIL_HD = "2009-01-01"
SEUIL_HD_GRANDS_US = "2007-09-01"
SEUIL_HD_ANIME = "2011-07-24"
GRANDS_US = {"abc (us)", "cbs", "nbc", "fox", "the cw", "hbo"}


def premieres_saisons(chemin=None):
    """{id de série Sonarr (texte) : {n° de saison : date « AAAA-MM-JJ » du premier épisode diffusé}} d'après la base locale de Sonarr,
    en lecture seule ; {} si elle manque ou est illisible (l'estimation par l'année reprend alors)."""
    ch = chemin or SONARR_DB
    if not os.path.exists(ch):
        return {}
    out = {}
    try:
        c = F.sqlite_ro(ch)
        try:
            for sid, sn, d in c.execute("SELECT SeriesId, SeasonNumber, MIN(AirDate) FROM Episodes WHERE SeasonNumber > 0 AND AirDate IS NOT NULL "
                                        "AND AirDate <> '' GROUP BY SeriesId, SeasonNumber"):
                if re.match(r"^\d{4}-\d\d-\d\d", str(d or "")):
                    out.setdefault(str(sid), {})[int(sn)] = str(d)[:10]
        finally:
            c.close()
    except Exception:
        return {}
    return out


def seuil_hd(type_serie, reseau):
    if type_serie == "anime":
        return SEUIL_HD_ANIME
    if (reseau or "").strip().lower() in GRANDS_US:
        return SEUIL_HD_GRANDS_US
    return SEUIL_HD


def hauteur_episode(img):
    """Hauteur de CLASSE d'un épisode d'après la hauteur mesurée seule (le relevé des séries n'enregistre pas la largeur).
    577 à 699 lignes : jamais un DVD (576 au plus), c'est une image 720p large (1280x640, 1280x608…) ; 721 à 999 : une 1080p large (1920x800…)."""
    h = F.hauteur_de(img or "")
    if 576 < h < 700:
        return 720
    if 720 < h < 1000:
        return 1080
    return h


def _formats_origine():
    """{id de série : [plages {de, a, format, certitude}]} (numéros d'épisode absolus), d'après le fichier déjà en cache ; {} s'il manque."""
    d = F.lire_json(os.path.join(F.DATA, "qualite/animes-format-origine.json"), {}) or {}
    out = {}
    for s in d.get("series") or [] if isinstance(d, dict) else []:
        if isinstance(s, dict) and s.get("sonarr_id") is not None and isinstance(s.get("plages"), list):
            out[str(s["sonarr_id"])] = [p for p in s["plages"] if isinstance(p, dict)]
    return out


def origine_episode(annee, type_serie, saison, absolu, plages, premiere=None, reseau=None):
    """-> (origine hd|sd|inconnue, certitude « sourcé »|« déduit »|« daté »|None).
    premiere : date de première diffusion de la saison (premieres_saisons) ; reseau : chaîne de la série (Sonarr)."""
    for p in plages if isinstance(plages, list) else []:
        if not isinstance(p, dict):
            continue
        try:
            dedans = int(p.get("de") or 0) <= absolu <= int(p.get("a") or 0)
        except (TypeError, ValueError):
            dedans = False
        if dedans and p.get("format") == "4:3":
            return "sd", p.get("certitude") if p.get("certitude") in ("sourcé", "déduit") else "déduit"
    try:
        annee = int(annee or 0)
    except (TypeError, ValueError):
        annee = 0
    if annee >= ANNEE_HD:
        return "hd", None
    # origine-20261226 : vraie date de première diffusion de la saison, quand la base de Sonarr la donne
    if premiere and re.match(r"^\d{4}-\d\d-\d\d$", str(premiere)):
        return ("hd", "daté") if str(premiere) >= seuil_hd(type_serie, reseau) else ("inconnue", None)
    # série plus ancienne sans date connue : une saison par an au plus pour une série ordinaire, donc la saison n est diffusée au plus tôt en « année + n - 1 »
    if annee and type_serie == "standard" and annee + max(0, saison - 1) >= ANNEE_HD:
        return "hd", None
    return "inconnue", None


def _pl(n, sg, pl=None):
    return "%s %s" % (F.nombre(n), sg if n < 2 else (pl or sg + "s"))


def phrase_origines(o):
    """Ce que valent les épisodes en définition standard, selon l'origine de leur série."""
    if not (o["hd"] or o["sd"] or o["inconnue"]):
        return ""
    m = []
    if o["hd"]:
        m.append("%s améliorable%s (séries diffusées en HD)" % (F.nombre(o["hd"]), "s" if o["hd"] > 1 else ""))
    if o["sd"]:
        m.append("%s d'origine en définition standard (image 4:3)" % F.nombre(o["sd"]))
    if o["inconnue"]:
        m.append("%s d'origine inconnue" % F.nombre(o["inconnue"]))
    return " Parmi ceux en définition standard : " + " ; ".join(m) + "."


def phrase_serie(x):
    """Une phrase claire sur une série (détail de « Qualité des séries »)."""
    m = []
    if x["ameliorables"]:
        m.append("%s en définition standard alors que la série est diffusée en HD : améliorable" % _pl(x["ameliorables"], "épisode"))
    if x["sd_origine"]:
        src = "source citée" if "sourcé" in x["certitude"] else "déduite de l'époque de diffusion"
        m.append("diffusée en définition standard (image 4:3 d'origine, %s)%s" % (src, "" if not (x["ameliorables"] or x["inconnue"]) else
                                                                                 " pour %s" % _pl(x["sd_origine"], "épisode")))
    if x["inconnue"]:
        ds = sorted(x.get("inconnue_dates") or [])           # origine-20261226 : dates réelles des saisons concernées, si connues
        if not ds:
            quand = "série de %s" % (x["annee"] or "date inconnue")
        elif ds[0][:4] == ds[-1][:4]:
            quand = "%s en %s, avant le seuil retenu pour la HD" % ("saison diffusée" if len(ds) == 1 else "saisons diffusées", ds[0][:4])
        else:
            quand = "saisons diffusées de %s à %s, avant le seuil retenu pour la HD" % (ds[0][:4], ds[-1][:4])
        m.append("origine inconnue pour %s en définition standard (%s) : rien n'établit qu'une version HD existe" % (
            _pl(x["inconnue"], "épisode"), quand))
    if not m:
        m.append("en HD 720p ou mieux" if x["p720"] else "en HD 1080p ou mieux")
    t = " ; ".join(m)
    return t[0].upper() + t[1:] + "."


CAUSES = ("vo_absente", "langue_inconnue", "st_fr_manquant")
RAISON = {"vo_absente": "pas de version originale dans le fichier (VF seule) : un sous-titre n'y changerait rien",
          "langue_inconnue": "langue de la piste inconnue, à vérifier", "st_fr_manquant": "sous-titre français manquant"}


def phrases_causes(c, sg, pl):
    """vo.causes en phrases simples (audit-langues-20261226 ; lot Santé 2)."""
    out = []
    for k in CAUSES:
        n = (c or {}).get(k) or 0
        if not n:
            continue
        q = "%s %s" % (F.nombre(n), sg if n < 2 else pl)
        out.append({"cause": k, "n": n, "phrase": {
            "vo_absente": "%s %s pas de version originale dans le fichier (VF seule) : un sous-titre n'y changerait rien." % (q, "n'a" if n < 2 else "n'ont"),
            "langue_inconnue": "%s : langue inconnue, à vérifier à l'écoute." % q,
            "st_fr_manquant": "%s : sous-titre français manquant." % q}[k]})
    return out


def lang_series_de(par_serie):
    out = []
    for x in par_serie:
        if not x["lang_ko"]:
            continue
        r = []
        if x["vo_absente"]:
            r.append("%s sans la version originale" % F.nombre(x["vo_absente"]))
        if x["langue_inconnue"]:
            r.append("%s de langue inconnue" % F.nombre(x["langue_inconnue"]))
        if x["st_fr_manquant"]:
            r.append("%s sans sous-titre français" % F.nombre(x["st_fr_manquant"]))
        out.append({"tmdb": x["tmdb"], "titre": x["titre"], "annee": x["annee"], "n": x["lang_ko"], "sur": x["lang_n"], "raison": " ; ".join(r) or "à vérifier",
                    "ameliorable": bool(x["langue_inconnue"] or x["st_fr_manquant"])})
    return sorted(out, key=lambda x: (-x["n"], F.norm(x["titre"])))


def _detail(D, films, qf, dans_file, par_serie, lang_films, lang_series):
    """Détail des cartes « Qualité des films », « Qualité des séries », « Langues et sous-titres » (lot Santé 2). Lecture seule, aucune action."""
    out = {}
    # films : ce qui manque à chacun (4K, HDR, son sans perte), et s'il est déjà dans la file d'amélioration (lu, jamais modifié)
    fl, complets = [], 0
    for t in films:
        q = qf.get(t) or {"image": 0, "son": 0, "remux": False}
        m = []
        if q["image"] == 0:
            m.append("image non mesurée")
        elif q["image"] < 4:
            m.append("pas en 4K")
        elif q["image"] == 4:
            m.append("4K sans HDR")
        if q["son"] == 0:
            m.append("son non mesuré")
        elif q["son"] < 4:
            m.append("son avec perte")
        f = D.film(t)
        if not m:
            complets += 1
            continue
        fl.append({"tmdb": t, "titre": f.get("titre") or "", "annee": f.get("annee"), "qualite": F.libelle_qualite(q["image"], q["son"], q.get("remux")),
                   "manque": m, "file": t in dans_file})
    fl.sort(key=lambda x: (F.norm(x["titre"]), x["annee"] or 0))
    out["films"] = {"films": fl, "complets": complets, "total": len(films),
                    "pas_4k": sum(1 for x in fl if "pas en 4K" in x["manque"] or "image non mesurée" in x["manque"]),
                    "son": sum(1 for x in fl if "son avec perte" in x["manque"] or "son non mesuré" in x["manque"]), "file": sum(1 for x in fl if x["file"])}
    # séries : SD, 720p, HD par série ; origine en clair ; les améliorables d'abord
    sl = []
    for x in par_serie:
        org = "hd" if x["ameliorables"] else "inconnue" if x["inconnue"] else "sd" if x["sd_origine"] else "ok"
        sl.append({"tmdb": x["tmdb"], "titre": x["titre"], "annee": x["annee"], "sd": x["sd"], "p720": x["p720"], "hd": x["hd"], "k4": x["k4"],
                   "ameliorables": x["ameliorables"], "sd_origine": x["sd_origine"], "inconnue": x["inconnue"], "groupe": org, "phrase": phrase_serie(x)})
    rang = {"hd": 0, "inconnue": 1, "sd": 2, "ok": 3}
    sl.sort(key=lambda x: (rang[x["groupe"]], -(x["ameliorables"] or x["inconnue"] or x["sd_origine"] or x["p720"]), F.norm(x["titre"])))
    out["series"] = {"series": sl}
    # langues : titres non conformes à la règle, avec la condition de la règle qui manque
    lf = []
    for t, c in lang_films:
        f = D.film(t)
        lf.append({"tmdb": t, "titre": f.get("titre") or "", "annee": f.get("annee"), "raison": RAISON.get(c, "à vérifier"), "cause": c,
                   "ameliorable": c != "vo_absente"})
    lf.sort(key=lambda x: (F.norm(x["titre"]), x["annee"] or 0))
    out["langues"] = {"films": lf, "series": lang_series}
    return out


def detail_causes(detail, vo_causes, evo_causes):
    detail["langues"]["causes"] = {"films": phrases_causes(vo_causes, "film", "films"), "episodes": phrases_causes(evo_causes, "épisode", "épisodes")}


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
    qf, lang_films = {}, []
    v_films, v_eps, v_inc = st_verifies()
    vo_causes = {"vo_absente": 0, "langue_inconnue": 0, "st_fr_manquant": 0}
    cle_kodi = {id(v): k for k, v in D.pistes.items()}
    for t in films:
        q = D.qualite_film(t)
        qf[t] = q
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
            audio_ok = not p.get("repli") and (p.get("vo") in langues or not langues)
            st_ok = "fre" in st or t in v_films or st_fr_externe_film(cle_kodi.get(id(p)))
            vo_ok += 1 if (audio_ok and st_ok) else 0
            if not audio_ok:       # audit-langues-20261226 : causes ; lot Santé 2 : la même cause, titre par titre, pour le détail
                c = "langue_inconnue" if not (langues - {"und", ""}) else "vo_absente"
                vo_causes[c] += 1
                lang_films.append((t, c))
            elif not st_ok:
                vo_causes["st_fr_manquant"] += 1
                lang_films.append((t, "st_fr_manquant"))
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
    formats = _formats_origine()
    premieres = premieres_saisons()          # origine-20261226 : dates réelles de diffusion des saisons (base locale de Sonarr, lecture seule)
    evo_causes = {"vo_absente": 0, "langue_inconnue": 0, "st_fr_manquant": 0}
    par_serie, lang_series = [], []
    orig_n = {"hd": 0, "sd": 0, "inconnue": 0}       # épisodes en définition standard, par origine
    for sid, s in D.series_releve.items():
        if not isinstance(s, dict):
            continue
        regle, vo = regle_serie.get(s.get("titre"), (None, None))
        info = D.series.get(int(sid)) if str(sid).isdigit() else None
        info = info or {}
        typ = info.get("type") or "standard"
        ps_ = {"sd": 0, "p720": 0, "hd": 0, "k4": 0, "ameliorables": 0, "sd_origine": 0, "inconnue": 0, "certitude": set(), "lang_n": 0, "lang_ko": 0,
               "vo_absente": 0, "langue_inconnue": 0, "st_fr_manquant": 0, "inconnue_dates": set()}
        absolu = 0
        for sa in sorted((x for x in s.get("saisons") or [] if isinstance(x, dict)), key=lambda x: x.get("saison") or 0):
            num = sa.get("saison") or 0
            for e in sa.get("episodes") or []:
                if not isinstance(e, dict):
                    continue
                absolu_e = absolu + (e.get("e") or 0) if isinstance(e.get("e"), int) else 0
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
                k = F.palier_image(hauteur_episode(img), "Dolby Vision" in img, "HDR" in img)
                ei[k] = ei.get(k, 0) + 1
                ps_["k4" if k >= 4 else "hd" if k == 3 else "p720" if k == 2 else "sd"] += 1
                if k >= 4:
                    ps_["hd"] += 1
                if k == 1:
                    prem = premieres.get(str(sid), {}).get(num)
                    o, cert = origine_episode(s.get("annee") or info.get("annee"), typ, num, absolu_e, formats.get(str(sid)), prem, info.get("reseau"))
                    orig_n[o] += 1
                    ps_["ameliorables" if o == "hd" else "sd_origine" if o == "sd" else "inconnue"] += 1
                    if cert:
                        ps_["certitude"].add(cert)
                    if o == "inconnue" and prem:
                        ps_["inconnue_dates"].add(prem)
                k2 = F.palier_son(e.get("son")) if e.get("son") and not str(e.get("son")).startswith("Autre") else (
                    1 if str(e.get("son") or "").endswith(" 2") or str(e.get("son") or "").endswith(" 1") else 2 if e.get("son") else 0)
                es[k2] = es.get(k2, 0) + 1
                if regle in VO_REGLES and vo != "fre":
                    evo_n += 1
                    sidn = int(sid) if str(sid).isdigit() else None
                    inc = sidn in v_inc and (v_inc[sidn] is None or num in v_inc[sidn])
                    st_ok = e.get("st_fr") or inc or ("%s:S%02dE%02d" % (sidn, num, e.get("e") or 0)) in v_eps
                    audio_ok = vo in (e.get("langues") or []) or not e.get("langues")
                    evo_ok += 1 if (st_ok and audio_ok) else 0
                    ps_["lang_n"] += 1
                    c = "vo_absente" if not audio_ok else None if st_ok else ("langue_inconnue" if not e.get("langues") else "st_fr_manquant")
                    if c:
                        evo_causes[c] += 1
                        ps_["lang_ko"] += 1
                        ps_[c] += 1
            absolu += max([x.get("e") for x in sa.get("episodes") or [] if isinstance(x, dict) and isinstance(x.get("e"), int)] or [0])
        ps_.update(sid=str(sid), tmdb=info.get("tmdb") if (info.get("tmdb") or 0) > 0 else None, titre=s.get("titre") or info.get("titre") or "",
                   annee=s.get("annee") or info.get("annee"))
        if ps_["sd"] + ps_["p720"] + ps_["hd"]:
            par_serie.append(ps_)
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
    rid = {f.get("id"): t for t, f in D.radarr.items() if isinstance(f, dict) and f.get("id") is not None}
    dans_file = set()          # lot Santé 2 : films DISTINCTS (un film des deux files n'est compté qu'une fois) ; lecture seule des files
    for x in fr.get("films") or []:
        if x.get("etat") in ("attente", "aucune", "langue-nuit", "envoye"):
            par_motif[x.get("motif")] = par_motif.get(x.get("motif"), 0) + 1
            dans_file.add(rid.get(x.get("id"), ("radarr", x.get("id"))))
    attente = []
    regroup = {}
    for m, n in par_motif.items():
        lib = MOTIFS.get(m, "une meilleure version est attendue")
        regroup[lib] = regroup.get(lib, 0) + n
    for lib, n in sorted(regroup.items(), key=lambda kv: -kv[1]):
        attente.append({"quoi": "films", "n": n, "phrase": "%d film%s : %s." % (n, "s" if n > 1 else "", lib)})
    sa = F.lire_json(os.path.join(racine_q, "file-son-animation.json"), {}) or {}
    n_sa = sum(1 for x in sa.get("films") or [] if x.get("groupe") == "a-chercher")
    dans_file |= {(int(x["tmdb"]) if str(x.get("tmdb") or "").isdigit() else ("anim", x.get("cle"))) for x in sa.get("films") or [] if x.get("groupe") == "a-chercher"}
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
    attente_films = len(dans_file) if dans_file else sum(a["n"] for a in attente if a["quoi"] == "films")
    e_ameliorables = orig_n["hd"]
    detail = _detail(D, films, qf, dans_file, par_serie, lang_films, lang_series_de(par_serie))
    detail_causes(detail, vo_causes, evo_causes)
    lang_amel_f = vo_causes["langue_inconnue"] + vo_causes["st_fr_manquant"]
    lang_amel_e = evo_causes["langue_inconnue"] + evo_causes["st_fr_manquant"]
    lignes = [
        {"id": "liens", "titre": "Liens de lecture", "etat": "bon" if liens_ok == len(lt) else "a_voir",
         "phrase": "%d titres en streaming, %s ; dernière vérification le %s à %s." % (len(lt), "tous lisibles" if liens_ok == len(lt) else "%d à revoir" % (len(lt) - liens_ok),
                                                                                      lq.strftime("%d/%m"), lq.strftime("%H:%M")), "action": None},
        {"id": "place", "titre": "Place", "etat": "bon" if not esp.get("seuils_franchis") else "a_voir", "phrase": disques[0]["phrase"] if disques else "Place non mesurée.",
         "action": None},
        {"id": "films", "titre": "Qualité des films", "etat": "bon",
         "phrase": "%s films : %s en 4K (%s en Dolby Vision), %s avec un son sans perte. %s sont dans la file d'amélioration." % (
             F.nombre(nf), F.nombre(f4k), F.nombre(fdv), F.nombre(fsp), F.nombre(attente_films)), "action": None},
        # lot Santé 2 : « À voir » seulement s'il reste des épisodes en définition standard de séries diffusées en HD (vraiment améliorables)
        {"id": "series", "titre": "Qualité des séries", "etat": "a_voir" if e_ameliorables else "bon",
         "phrase": "%s épisodes : %s %% en HD 1080p ou mieux, %s %% en HD 720p, %s %% en définition standard%s.%s" % (
             F.nombre(ep_tot), str(pct(e_hd, ep_tot)).replace(".", ","), str(pct(ei.get(2, 0), ep_tot)).replace(".", ","), str(pct(e_sd, ep_tot)).replace(".", ","),
             ", %s %% non mesurés" % str(pct(ei[0], ep_tot)).replace(".", ",") if ei.get(0) else "", phrase_origines(orig_n)),
         "action": None},
        # lot Santé 2 : « à voir » seulement pour ce qui s'améliore avec les fichiers présents (sous-titre à ajouter, langue à vérifier) ;
        # un film en VF seule n'est pas améliorable par un sous-titre
        {"id": "langues", "titre": "Langues et sous-titres", "etat": "a_voir" if lang_amel_f + lang_amel_e else "bon",
         "phrase": "Films en VO sous-titrée : %s %% conformes à ta règle (%d sur %d). Épisodes : %s %% (%d sur %d).%s" % (
             str(pct(vo_ok, vo_n)).replace(".", ","), vo_ok, vo_n, str(pct(evo_ok, evo_n)).replace(".", ","), evo_ok, evo_n,
             (" Améliorables avec les fichiers présents (sous-titre à ajouter ou langue à vérifier) : %s et %s." % (_pl(lang_amel_f, "film"), _pl(lang_amel_e, "épisode")))
             if lang_amel_f + lang_amel_e else " Le reste n'a pas de version originale dans le fichier : un sous-titre n'y changerait rien."),
         "action": None},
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
        l["detail"] = l["id"] in detail          # lot Santé 2 : la carte s'ouvre sur son détail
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
                      "son[...], remux, vo{regle_vo, conformes, part, causes{vo_absente, langue_inconnue, st_fr_manquant}}, francais{n, conformes, part}} ; episodes{total, image[...], son[...], vo{...}, absents, "
                      "dessous, a_venir} ; semaine{phrases[], arrives, remplaces, langues_ajoutees, series_hd} ; attente[{quoi, n, phrase}], pourquoi_attente ; "
                      "place{disques[{id, nom, libre_go, taille_go, alerte_go, jours_avant_alerte, phrase}], rythme_go_nuit} ; tendance{phrases[]} ; "
                      "point (le point du jour, repris dans sante-historique.json) ; lignes[].detail (bool) ; detail{films{films[{tmdb, titre, annee, qualite, manque[], file}], complets, total, "
                      "pas_4k, son, file}, series{series[{tmdb, titre, annee, sd, p720, hd, k4, ameliorables, sd_origine, inconnue, groupe hd|inconnue|sd|ok, phrase}]}, "
                      "langues{films[{tmdb, titre, annee, raison, cause, ameliorable}], series[{tmdb, titre, annee, n, sur, raison, ameliorable}], causes{films[{cause, n, phrase}], episodes[...]}}}",
             "lignes": lignes,
             "films": {"total": nf, "image": _repartition(pi, F.LIB_IMAGE), "son": _repartition(ps, F.LIB_SON), "remux": remux,
                       "vo": {"regle_vo": vo_n, "conformes": vo_ok, "part": pct(vo_ok, vo_n), "causes": vo_causes},
                       "francais": {"n": fr_n, "conformes": fr_ok, "part": pct(fr_ok, fr_n)}},
             "episodes": {"total": ep_tot, "image": _repartition(ei, F.LIB_IMAGE), "son": _repartition(es, F.LIB_SON),
                          "vo": {"regle_vo": evo_n, "conformes": evo_ok, "part": pct(evo_ok, evo_n), "causes": evo_causes}, "absents": ep_abs, "dessous": ep_dessous,
                          "a_venir": ep_venir, "sd_par_origine": dict(orig_n)},
             "semaine": {"phrases": semaine or ["Rien de nouveau cette semaine."], "arrives": len(arrives), "remplaces": len(remplaces),
                         "langues_ajoutees": len(langue_faits), "series_hd": len(montees)},
             "attente": attente, "pourquoi_attente": POURQUOI_ATTENTE, "detail": detail,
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
