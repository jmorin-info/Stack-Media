#!/usr/bin/env python3
"""home-cinema-releve.py : relevés LECTURE SEULE du dossier home cinéma (vague 1, chantier home-cinema-v1-20261224).

  A-5  Exposition au DTS : nombre exact de films (et de séries) dont la meilleure piste, DANS LA LANGUE SERVIE, est DTS:X, DTS-HD MA
       ou DTS-HD HRA. Films : table des pistes (scripts/pistes-audio.py --calculer, config/demandes/data/pistes-audio.json : piste attendue
       par profil, d'après les pistes réelles de Radarr). Épisodes : la table ne porte que les langues ; le codec vient de Sonarr, qui ne donne
       que celui de la PREMIÈRE piste : il n'est donc exact que si la langue servie est la première piste et la seule de sa langue.
  A-6  « Dolby Vision perdu à la lecture » : chaque séance déjà notée par le journal de visionnage (config/demandes/data/visionnage/
       journal-AAAA.jsonl, champ q.hdr = VideoPlayer.HdrType du dernier relevé de la séance) est comparée au format réel du fichier
       (table sonde de config/qualite/etat.db, puis Radarr / Sonarr mediaInfo.videoDynamicRangeType, puis le nom du fichier).
       AUCUNE requête vers la box ni vers la TV : on relit des données déjà écrites.
  A-13 contrôle du profil de décodage de la chaîne (config/home-cinema/chaine-decodage.json), lu pour l'affichage seulement.
  P-2 / P-6 (chaine-image-20261225) : contrôle de la clé « image » du profil (build, lignée, fel_traitee…) ; si la dernière sauvegarde de
       la box porte un build relevé (box-….build.json, écrit par sauvegarde-box.sh), compare au build du profil et écrit build-box.json
       (build relevé, écart, conseils adaptés) pour la page. Sans build relevé : rien d'écrit (cas actuel : la box est en pause d'absence).

usage : python3 -I home-cinema-releve.py --simuler            calcule et affiche ; n'écrit rien
        python3 -I home-cinema-releve.py --appliquer          calcule et écrit l'état (config/demandes/data/home-cinema/ : exposition-dts.json,
                                                              dv-perdu.json, leurs versions lisibles .md, copie du profil de décodage
                                                              chaine-decodage.json pour la page) ; minuterie media-home-cinema (07:05)
        python3 -I home-cinema-releve.py --appliquer --copie-plan DOSSIER   écrit aussi une copie datée des deux .md dans DOSSIER (sous plan/)
        python3 -I home-cinema-releve.py --verifier-profil    contrôle et affiche le profil de décodage ; n'écrit rien
        python3 -I home-cinema-releve.py --retour             arrête la minuterie et déplace l'état dans /var/lib/autre-service/sauvegardes/home-cinema-v1-20261224/
Lectures : fichiers locaux, Radarr et Sonarr en local (GET, clé lue dans secrets/apps.env, jamais affichée). Rien ne change un choix de
version ni un fichier de la médiathèque. Aucune notification : le bilan du matin et la page lisent l'état (dv-perdu.json : « ligne_bilan »).
"""
import datetime, glob, json, os, re, shutil, sqlite3, sys, tempfile, time, urllib.request

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
DONNEES = os.environ.get("HOME_CINEMA_DONNEES", PILE + "/config/demandes/data/home-cinema")
TABLE = PILE + "/config/demandes/data/pistes-audio.json"
VISIONNAGE = PILE + "/config/demandes/data/visionnage"
SONDE_DB = PILE + "/config/qualite/etat.db"
PROFIL = PILE + "/config/home-cinema/chaine-decodage.json"
SAUVEGARDES = "/var/lib/autre-service/sauvegardes/home-cinema-v1-20261224"
MEDIA_UID, MEDIA_GID = 985, 966
STATION = "10.0.0.10"
ARR_KODI = [("/data/library/movies/", "smb://%s/media/movies/" % STATION), ("/data/library/tv/", "smb://%s/media/tv/" % STATION),
            ("/data/trident/films/", "smb://%s/trident/films/" % STATION), ("/data/trident/series/", "smb://%s/trident/series/" % STATION)]
DTS_HD = ("DTS-X", "DTS-HD MA", "DTS-HD HRA")           # noms de codec de Radarr / Sonarr (mediaInfo)
DTS_PERTE = ("DTS", "DTS-ES")
NOM_DTS = {"DTS-X": "DTS:X", "DTS-HD MA": "DTS-HD MA", "DTS-HD HRA": "DTS-HD HRA", "DTS": "DTS (avec perte)", "DTS-ES": "DTS-ES (avec perte)"}
MOTIF_DTS_NOM = re.compile(r"DTS[-. ]?(HD|X)|DTS[:]X", re.I)
FENETRE_BILAN_S = 36 * 3600                             # séances récentes dites au bilan (couvre la soirée de la veille)


# ------------------------------------------------------------------ outils
def lire_json(p, defaut=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def ecrire(p, contenu, media=True):
    """Écriture atomique, 644, propriétaire media (lu par la page media-demandes) ; media=False : propriétaire inchangé (copie sous plan/)."""
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".%s." % os.path.basename(p), dir=os.path.dirname(p))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(contenu if isinstance(contenu, str) else json.dumps(contenu, ensure_ascii=False, indent=1))
            f.flush(); os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        try:
            if media:
                os.chown(tmp, MEDIA_UID, MEDIA_GID)
        except OSError:
            pass
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def vers_kodi(p):
    for a, k in ARR_KODI:
        if (p or "").startswith(a):
            return k + p[len(a):]
    return None


def cle_api(nom):
    try:
        for l in open(PILE + "/secrets/apps.env", encoding="utf-8"):
            if l.startswith(nom + "="):
                return l.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return ""


def arr_get(service, chemin):
    port = {"radarr": 7878, "sonarr": 8989}[service]
    req = urllib.request.Request("http://127.0.0.1:%d/api/v3%s" % (port, chemin), headers={"X-Api-Key": cle_api(service.upper() + "_API_KEY")})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


# ------------------------------------------------------------------ lectures (locales)
def lire_sonarr():
    """{chemin /data/... : {"codec1", "flux", "langues", "plage", "serie"}} pour chaque fichier d'épisode."""
    out = {}
    for s in arr_get("sonarr", "/series"):
        if not (s.get("statistics") or {}).get("episodeFileCount"):
            continue
        for ef in arr_get("sonarr", "/episodefile?seriesId=%d" % s["id"]):
            mi = ef.get("mediaInfo") or {}
            out[ef["path"]] = {"codec1": mi.get("audioCodec") or "", "flux": mi.get("audioStreamCount"), "langues": mi.get("audioLanguages") or "",
                               "plage": mi.get("videoDynamicRangeType") or "", "serie": s.get("title") or ""}
    return out


def lire_radarr():
    """{chemin : videoDynamicRangeType} des films présents."""
    out = {}
    for m in arr_get("radarr", "/movie"):
        mf = m.get("movieFile") if m.get("hasFile") else None
        if mf and mf.get("path"):
            out[mf["path"]] = (mf.get("mediaInfo") or {}).get("videoDynamicRangeType") or ""
    return out


def lire_sonde(db=SONDE_DB):
    """{chemin : dv} de la table sonde (Dolby Vision mesuré). Lecture seule ; base absente = {}."""
    if not os.path.exists(db):
        return {}
    for uri in ("file:%s?mode=ro" % db, "file:%s?immutable=1" % db):
        try:
            c = sqlite3.connect(uri, uri=True, timeout=10)
            try:
                return {ch: dv for ch, dv in c.execute("SELECT chemin, dv FROM sonde")}
            finally:
                c.close()
        except sqlite3.Error:
            continue
    return {}


def lire_seances(dossier=VISIONNAGE):
    L = []
    for p in sorted(glob.glob(dossier + "/journal-*.jsonl")):
        with open(p, encoding="utf-8") as f:
            for l in f:
                try:
                    L.append(json.loads(l))
                except ValueError:
                    pass
    return L


# ------------------------------------------------------------------ A-5 : exposition au DTS (pur, testé hors ligne)
def exposition(table, sonarr):
    """table : pistes-audio.json ; sonarr : lire_sonarr(). -> dict (chiffres, listes)."""
    films, films_enf, films_perte = [], [], []
    sans_piste = 0
    for k, v in table.items():
        if v.get("type") != "film":
            continue
        a = v.get("attendue") or {}
        if not a:
            sans_piste += 1
            continue
        ligne = {"titre": v.get("titre"), "codec": a.get("codec"), "langue": a.get("langue"), "canaux": a.get("canaux"), "regle": v.get("regle"),
                 "repli": bool(v.get("repli"))}
        if a.get("codec") in DTS_HD:
            films.append(ligne)
        elif a.get("codec") in DTS_PERTE:
            films_perte.append(ligne)
        e = v.get("attendue_enfants") or {}
        if e.get("codec") in DTS_HD:
            films_enf.append({"titre": v.get("titre"), "codec": e.get("codec"), "langue": e.get("langue")})
    # épisodes : codec exact seulement si la langue servie est la 1re piste et la seule de sa langue (Sonarr ne donne que la 1re)
    par_chemin = {}
    for chemin, s in sonarr.items():
        k = vers_kodi(chemin)
        if k:
            par_chemin[k] = (chemin, s)
    series, inconnus, a_verifier, n_ep = {}, 0, {}, 0
    for k, v in table.items():
        if v.get("type") != "episode":
            continue
        servie = (v.get("attendue") or {}).get("langue")
        if not servie:
            continue
        n_ep += 1
        chemin, s = par_chemin.get(k, (None, None))
        ls = v.get("langues") or []
        statut, codec = "inconnu", None
        if s and ls and s.get("flux") == len(ls) and ls[0] == servie:
            codec = s.get("codec1")
            if ls.count(servie) == 1:
                statut = "exact"
            elif codec in DTS_HD:
                statut = "probable"        # autre piste de la même langue : une TrueHD pourrait passer devant
        nom = v.get("titre") or (s or {}).get("serie") or "?"
        if statut in ("exact", "probable") and codec in DTS_HD:
            x = series.setdefault(nom, {"serie": nom, "episodes": 0, "codecs": {}, "probables": 0})
            x["episodes"] += 1
            x["codecs"][codec] = x["codecs"].get(codec, 0) + 1
            x["probables"] += statut == "probable"
        elif statut == "inconnu":
            inconnus += 1
            if MOTIF_DTS_NOM.search(os.path.basename(k)):
                a_verifier[nom] = a_verifier.get(nom, 0) + 1
    par_codec = {c: sum(1 for f in films if f["codec"] == c) for c in DTS_HD}
    return {
        "films": {"total": sum(1 for v in table.values() if v.get("type") == "film"), "sans_piste": sans_piste,
                  "exposes": len(films), "par_codec": par_codec, "liste": sorted(films, key=lambda f: (f["titre"] or "").lower()),
                  "dts_avec_perte": len(films_perte), "liste_dts_avec_perte": sorted(films_perte, key=lambda f: (f["titre"] or "").lower()),
                  "exposes_profil_enfants": len(films_enf)},
        "series": {"exposees": len(series), "episodes_exposes": sum(x["episodes"] for x in series.values()),
                   "episodes_probables": sum(x["probables"] for x in series.values()), "episodes_vus": n_ep,
                   "episodes_codec_inconnu": inconnus, "liste": sorted(series.values(), key=lambda x: x["serie"].lower()),
                   "a_verifier_nom_dts": [{"serie": k, "episodes": n} for k, n in sorted(a_verifier.items())]},
    }


# ------------------------------------------------------------------ A-6 : Dolby Vision perdu (pur, testé hors ligne)
def famille_plage(t):
    """videoDynamicRangeType de Radarr / Sonarr -> dv | hdr10+ | hdr10 | hlg | sdr."""
    t = (t or "").upper()
    if t.startswith("DV"):
        return "dv"
    if "HDR10PLUS" in t:
        return "hdr10+"
    if "HLG" in t:
        return "hlg"
    if "HDR" in t or t == "PQ":
        return "hdr10"
    return "sdr"


def famille_nom(nom):
    n = os.path.basename(nom or "")
    if re.search(r"(?<![A-Za-z])(DV|DoVi)(?![A-Za-z])|Dolby[ .]?Vision", n, re.I):
        return "dv"
    if re.search(r"HDR10(\+|Plus)", n, re.I):
        return "hdr10+"
    if re.search(r"(?<![A-Za-z])HDR(10)?(?![A-Za-z])|HLG", n, re.I):
        return "hdr10"
    return None


def famille_observee(hdr):
    h = (hdr or "").lower()
    if "dolby" in h or h == "dv":
        return "dv"
    if h.startswith("hdr10") or h == "hdr":
        return "hdr10"
    if h == "hlg":
        return "hlg"
    return "sdr"


def format_reel(fichier, sonde, radarr, sonarr):
    """(famille, source) du fichier ; (None, raison) si on ne sait pas (flux, clé USB, fichier inconnu)."""
    if not fichier or not fichier.startswith("/data/"):
        return None, "flux ou clé USB : aucun fichier de la médiathèque"
    if sonde.get(fichier):
        return "dv", "sonde (DV %s mesuré)" % sonde[fichier]
    if fichier in radarr:
        return famille_plage(radarr[fichier]), "Radarr (%s)" % (radarr[fichier] or "SDR")
    if fichier in sonarr:
        return famille_plage(sonarr[fichier].get("plage")), "Sonarr (%s)" % (sonarr[fichier].get("plage") or "SDR")
    f = famille_nom(fichier)
    if f:
        return f, "nom du fichier (indice, fichier remplacé depuis)"
    return None, "fichier remplacé depuis la séance, format non prouvé"


def releve_dv(seances, sonde, radarr, sonarr, maintenant=None):
    maintenant = maintenant or time.time()
    lignes, compte = [], {"conforme": 0, "dv_perdu": 0, "hdr_perdu": 0, "non_prouve": 0}
    for s in seances:
        q = s.get("q") or {}
        reel, source = format_reel(s.get("fichier") or "", sonde, radarr, sonarr)
        obs = famille_observee(q.get("hdr"))
        if reel is None:
            verdict = "non_prouve"
        elif reel == "dv" and obs != "dv":
            verdict = "dv_perdu"
        elif reel in ("hdr10", "hdr10+", "hlg") and obs == "sdr":
            verdict = "hdr_perdu"
        else:
            verdict = "conforme"
        compte[verdict] += 1
        nom = ("%s S%02dE%02d" % (s["serie"], s.get("s") or 0, s.get("e") or 0)) if s.get("serie") else (s.get("titre") or "?")
        lignes.append({"debut": s.get("debut"), "fin": s.get("fin"), "titre": nom, "type": s.get("type"), "prov": s.get("prov"),
                       "res": q.get("res"), "observe": q.get("hdr") or "", "reel": reel, "source": source, "verdict": verdict,
                       "vu_min": int((s.get("vu_s") or 0) // 60)})
    recentes = [l for l in lignes if l["verdict"] in ("dv_perdu", "hdr_perdu") and (l.get("fin") or 0) >= maintenant - FENETRE_BILAN_S]
    ligne_bilan = None
    if recentes:
        noms = list(dict.fromkeys(l["titre"] for l in recentes))
        dv = sum(1 for l in recentes if l["verdict"] == "dv_perdu")
        quoi = ("Dolby Vision perdu à la lecture" if dv == len(recentes) else
                "image dégradée à la lecture (Dolby Vision ou HDR perdu)")
        ligne_bilan = "%s : %d séance%s (%s)" % (quoi, len(recentes), "s" if len(recentes) > 1 else "",
                                                 ", ".join(noms[:3]) + (" et %d autres" % (len(noms) - 3) if len(noms) > 3 else ""))
    return {"seances": len(lignes), "compte": compte, "lignes": lignes, "recentes": len(recentes), "ligne_bilan": ligne_bilan}


# ------------------------------------------------------------------ A-13 : profil de décodage (lu pour l'affichage)
VALEURS = (True, False, "a_verifier")


def verifier_profil(p=PROFIL):
    """(erreurs, résumé lisible)."""
    d = lire_json(p)
    if not isinstance(d, dict):
        return ["profil absent ou illisible : %s" % p], []
    err, res = [], []
    src = d.get("sources") or {}
    for cle, f in (d.get("formats") or {}).items():
        for champ in ("tv_relaie", "barre_decode", "vu_afficheur"):
            if f.get(champ) not in VALEURS:
                err.append("%s.%s : valeur %r (attendu true, false ou \"a_verifier\")" % (cle, champ, f.get(champ)))
        pr = f.get("preuves") or []
        if not pr:
            err.append("%s : aucune preuve" % cle)
        for x in pr:
            if x not in src:
                err.append("%s : preuve inconnue %r" % (cle, x))
        if f.get("barre_decode") is True and not any((src.get(x) or {}).get("date") for x in pr):
            err.append("%s : « décodé » sans preuve datée" % cle)
        dates = sorted({(src.get(x) or {}).get("date") for x in pr if (src.get(x) or {}).get("date")})
        lib = {True: "oui", False: "non", "a_verifier": "à vérifier"}
        res.append("%-28s TV relaie : %-10s barre décode : %-10s afficheur : %-10s preuves : %s (%s)" % (
            f.get("nom", cle)[:28], lib.get(f.get("tv_relaie"), "?"), lib.get(f.get("barre_decode"), "?"), lib.get(f.get("vu_afficheur"), "?"),
            ", ".join(pr), ", ".join(dates) or "sans date"))
    e2, r2 = verifier_image(d)
    return err + e2, res + r2


def verifier_image(d):
    """P-2 : clé « image » (facultative). fel_traitee : true seulement avec fel_verifiee_le (essai E1 à l'écran)."""
    img = d.get("image")
    if img is None:
        return [], []
    err = []
    if not isinstance(img, dict):
        return ["image : section illisible"], []
    for k in ("build", "lignee", "mode_dv", "releve_du"):
        if not img.get(k):
            err.append("image.%s : absent" % k)
    if img.get("fel_traitee") not in VALEURS:
        err.append("image.fel_traitee : valeur %r (attendu true, false ou \"a_verifier\")" % img.get("fel_traitee"))
    if img.get("fel_traitee") is True and not img.get("fel_verifiee_le"):
        err.append("image.fel_traitee = true sans date d'essai à l'écran (fel_verifiee_le)")
    for x in img.get("preuves") or []:
        if x not in (d.get("sources") or {}):
            err.append("image : preuve inconnue %r" % x)
    lib = {True: "oui", False: "non", "a_verifier": "à vérifier"}
    return err, ["Chaîne image : %s (lignée %s), %s, FEL lue : %s, ajout CM v4.0 : %s, VS10 : %s, HDR10+ → DV : %s (relevé du %s)" % (
        img.get("build"), img.get("lignee"), img.get("mode_dv"), lib.get(img.get("fel_traitee"), "?"), img.get("cmv40_append"), img.get("vs10"),
        lib.get(img.get("hdr10plus_convert"), "?"), img.get("releve_du"))]


ARCHIVES_BOX = os.environ.get("HOME_CINEMA_ARCHIVES_BOX", "/srv/media/library/.sauvegardes-box:/var/lib/media-sauvegardes/box")


def build_releve(profil, dossiers=None):
    """P-6 : build relevé dans la plus récente box-….build.json -> dict pour la page, ou None (aucun relevé de build : rien à dire)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import importlib.util
    sp = importlib.util.spec_from_file_location("reglages_dv_box", os.path.join(os.path.dirname(os.path.abspath(__file__)), "reglages-dv-box.py"))
    R = importlib.util.module_from_spec(sp); sp.loader.exec_module(R)
    fic = []
    for d in (dossiers or ARCHIVES_BOX).split(":"):
        fic += glob.glob(os.path.join(d, "box-*.build.json"))
    if not fic:
        return None
    dern = max(fic, key=os.path.basename)
    b = lire_json(dern, {}) or {}
    prevu = ((profil or {}).get("image") or {}).get("build") or "avdvplus R10"
    build = b.get("build") or R.nom_build(b.get("version"))
    return {"build": build, "version": b.get("version"), "date": b.get("date"), "profil": prevu, "change": bool(build) and build != prevu,
            "conseils": R.conseils_build(build, prevu), "source": os.path.basename(dern)}


# ------------------------------------------------------------------ rendus lisibles
def date_fr(t):
    return datetime.datetime.fromtimestamp(t).strftime("%d/%m/%Y %H:%M") if t else "?"


def md_exposition(x, quand, profil):
    f, s = x["films"], x["series"]
    dtsx = ((profil or {}).get("formats") or {}).get("dtsx") or {}
    L = ["# Exposition au DTS (A-5)", "",
         "> Généré le %s par `scripts/home-cinema-releve.py` (lecture seule). Source : table des pistes `config/demandes/data/pistes-audio.json`"
         " (piste attendue dans la langue servie, profil Parent) et Sonarr pour le codec des épisodes." % date_fr(quand), "",
         "## Le chiffre", "",
         "**%d films** sur %d ont pour meilleure piste, dans la langue servie, une piste DTS sans perte : %d en DTS:X, %d en DTS-HD MA, %d en DTS-HD HRA."
         % (f["exposes"], f["total"], f["par_codec"]["DTS-X"], f["par_codec"]["DTS-HD MA"], f["par_codec"]["DTS-HD HRA"]), "",
         "**%d séries** (%d épisodes) ont des épisodes servis en DTS sans perte, d'après le codec connu de façon sûre."
         % (s["exposees"], s["episodes_exposes"]), "",
         "Profil Enfants (VF d'abord pour l'animation) : %d films en DTS sans perte." % f["exposes_profil_enfants"], "",
         "En plus, **%d films** sont servis en DTS **avec perte** (DTS 5.1, DTS-ES) : une barre ou une TV sans DTS du tout (le LG C6 a perdu le DTS)"
         " les toucherait aussi." % f["dts_avec_perte"], "",
         "Barre actuelle : DTS-HD MA décodé (manuel + EDID du 19/12) ; DTS:X : %s." % (
             "décodé" if dtsx.get("barre_decode") is True else "à vérifier à l'afficheur (essai E4)"), "",
         "## Limites", "",
         "- Langue servie = langue attendue par la règle de la pile (même règle que LPM) ; les lectures observées (`observations.jsonl`) ne la contredisent pas en général, mais LPM peut choisir autrement sur un titre.",
         "- Radarr distingue « DTS-X » de « DTS-HD MA » d'après MediaInfo ; un DTS:X mal reconnu est compté en DTS-HD MA (même total).",
         "- Épisodes : Sonarr ne donne que le codec de la première piste. %d épisodes sur %d ont un codec inconnu pour la langue servie (piste servie qui n'est pas la première) ; "
         "%d séries ont un nom de fichier qui annonce du DTS-HD parmi ces épisodes inconnus (à vérifier). %d épisodes comptés sont « probables » (autre piste de même langue)."
         % (s["episodes_codec_inconnu"], s["episodes_vus"], len(s["a_verifier_nom_dts"]), s["episodes_probables"]), "",
         "## Films (%d)" % f["exposes"], "", "| Film | Piste | Langue | Canaux | Règle |", "|---|---|---|---|---|"]
    for x1 in f["liste"]:
        L.append("| %s | %s | %s | %s | %s%s |" % (x1["titre"], NOM_DTS.get(x1["codec"], x1["codec"]), x1["langue"], x1["canaux"] or "?", x1["regle"],
                                                  " (repli)" if x1["repli"] else ""))
    L += ["", "## Séries (%d)" % s["exposees"], "", "| Série | Épisodes | Codecs |", "|---|---|---|"]
    for x1 in s["liste"]:
        L.append("| %s | %d%s | %s |" % (x1["serie"], x1["episodes"], " (dont %d probables)" % x1["probables"] if x1["probables"] else "",
                                         ", ".join("%s %d" % (NOM_DTS.get(c, c), n) for c, n in sorted(x1["codecs"].items()))))
    if s["a_verifier_nom_dts"]:
        L += ["", "Séries à vérifier (nom de fichier DTS-HD, codec de la piste servie inconnu) : " +
              ", ".join("%s (%d)" % (y["serie"], y["episodes"]) for y in s["a_verifier_nom_dts"]) + "."]
    L += ["", "## Films servis en DTS avec perte (%d)" % f["dts_avec_perte"], "",
          ", ".join("%s (%s)" % (y["titre"], NOM_DTS.get(y["codec"], y["codec"])) for y in f["liste_dts_avec_perte"]) or "aucun", ""]
    return "\n".join(L)


def md_dv(r, quand):
    c = r["compte"]
    L = ["# Dolby Vision perdu à la lecture (A-6)", "",
         "> Généré le %s par `scripts/home-cinema-releve.py` (lecture seule, aucune requête vers la box). Source : journal de visionnage déjà tenu"
         " (`config/demandes/data/visionnage/journal-*.jsonl`, image notée par Kodi au dernier relevé de la séance) croisé avec le format réel du fichier"
         " (table sonde, puis Radarr / Sonarr, puis le nom)." % date_fr(quand), "",
         "## Le chiffre", "",
         "**%d séances avec Dolby Vision perdu** sur %d séances notées ; %d avec HDR perdu (affiché en SDR) ; %d conformes ; %d non prouvées (flux, clé USB ou fichier remplacé)."
         % (c["dv_perdu"], r["seances"], c["hdr_perdu"], c["conforme"], c["non_prouve"]), "",
         "Ligne du bilan du matin : %s" % (r["ligne_bilan"] or "aucune (rien de récent à signaler)"), "",
         "## Limites", "",
         "- Le journal ne garde que l'image du **dernier** relevé de chaque séance (une lecture par minute, le champ est remplacé).",
         "- `VideoPlayer.HdrType` dit ce que Kodi a reconnu dans le flux, **pas** ce que la box envoie à la TV : une conversion faite à la sortie"
         " (réglage de la box) ne se voit pas ici. Le contrôle de la sortie (C-1, lecture de la box) est prévu au retour de jmorin.",
         "- Le HDR10+ est noté « hdr10 » par Kodi et affiché en HDR10 par la TV : c'est attendu, compté conforme.", "",
         "## Séances", "", "| Début | Titre | Provenance | Rés. | Noté par Kodi | Format réel | Source | Verdict |", "|---|---|---|---|---|---|---|---|"]
    lib = {"conforme": "conforme", "dv_perdu": "**DV PERDU**", "hdr_perdu": "**HDR PERDU**", "non_prouve": "non prouvé"}
    for l in r["lignes"]:
        L.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (date_fr(l["debut"]), l["titre"], l["prov"] or "?", l["res"] or "?", l["observe"] or "SDR",
                                                              l["reel"] or "?", l["source"], lib[l["verdict"]]))
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------ programme
def calculer():
    table = lire_json(TABLE, {})
    if not table:
        raise SystemExit("table des pistes absente ou illisible : %s" % TABLE)
    sonarr = lire_sonarr()
    radarr = lire_radarr()
    expo = exposition(table, sonarr)
    dv = releve_dv(lire_seances(), lire_sonde(), radarr, sonarr)
    return table, expo, dv


def resume(expo, dv):
    f, s = expo["films"], expo["series"]
    print("A-5 exposition au DTS : %d films sur %d (DTS:X %d, DTS-HD MA %d, DTS-HD HRA %d) ; %d séries (%d épisodes, codec inconnu pour %d épisodes) ; "
          "%d films en DTS avec perte" % (f["exposes"], f["total"], f["par_codec"]["DTS-X"], f["par_codec"]["DTS-HD MA"], f["par_codec"]["DTS-HD HRA"],
                                         s["exposees"], s["episodes_exposes"], s["episodes_codec_inconnu"], f["dts_avec_perte"]))
    c = dv["compte"]
    print("A-6 Dolby Vision perdu : %d séance(s) sur %d ; HDR perdu %d ; conformes %d ; non prouvées %d ; ligne du bilan : %s"
          % (c["dv_perdu"], dv["seances"], c["hdr_perdu"], c["conforme"], c["non_prouve"], dv["ligne_bilan"] or "aucune"))


def main(a):
    if "--verifier-profil" in a:
        err, res = verifier_profil()
        print("\n".join(res))
        for e in err:
            print("ERREUR profil : " + e)
        return 1 if err else 0
    if "--retour" in a:
        os.system("systemctl disable --now media-home-cinema.timer")
        if os.path.isdir(DONNEES):
            dest = "%s/retour-%s" % (SAUVEGARDES, time.strftime("%Y%m%d-%H%M%S"))
            os.makedirs(SAUVEGARDES, exist_ok=True)
            shutil.move(DONNEES, dest)
            print("état déplacé dans", dest)
        print("minuterie arrêtée ; réactiver : systemctl enable --now media-home-cinema.timer")
        return 0
    if "--simuler" not in a and "--appliquer" not in a:
        print(__doc__)
        return 2
    quand = time.time()
    _, expo, dv = calculer()
    resume(expo, dv)
    err, _ = verifier_profil()
    for e in err:
        print("ERREUR profil : " + e)
    if "--simuler" in a:
        print("simulation : rien n'est écrit")
        return 0
    profil = lire_json(PROFIL, {})
    ecrire(DONNEES + "/exposition-dts.json", dict(expo, quand=int(quand), v=1))
    ecrire(DONNEES + "/dv-perdu.json", {"quand": int(quand), "v": 1, "seances": dv["seances"], "compte": dv["compte"], "recentes": dv["recentes"],
                                        "ligne_bilan": dv["ligne_bilan"], "lignes": dv["lignes"]})
    if profil and not err:
        ecrire(DONNEES + "/chaine-decodage.json", profil)     # copie pour la page (le conteneur ne voit que config/demandes/data)
    try:
        br = build_releve(profil)
    except (OSError, ValueError, ImportError, SyntaxError) as x:
        br = None; print("build de la box : non lu (%s)" % type(x).__name__)
    if br:
        ecrire(DONNEES + "/build-box.json", dict(br, quand=int(quand), v=1))
        print("build de la box : %s%s" % (br["build"], " (DIFFÉRENT du profil : %s)" % br["profil"] if br["change"] else ""))
    m1, m2 = md_exposition(expo, quand, profil), md_dv(dv, quand)
    ecrire(DONNEES + "/exposition-dts.md", m1)
    ecrire(DONNEES + "/dv-perdu.md", m2)
    if "--copie-plan" in a:
        d = a[a.index("--copie-plan") + 1]
        if not os.path.realpath(d).startswith(PILE + "/plan/"):
            print("--copie-plan : dossier hors de plan/, refusé"); return 2
        jour = time.strftime("%Y%m%d", time.localtime(quand))
        for nom, m in (("EXPOSITION-DTS-%s.md" % jour, m1), ("DV-PERDU-%s.md" % jour, m2)):
            ecrire(os.path.join(d, nom), m, media=False)
            print("copie :", os.path.join(d, nom))
    print("état écrit :", DONNEES)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
