#!/usr/bin/env python3
"""arrivee_identifier.py (disques-numerises-20261228) : reconnaît et contrôle seul les fichiers que jmorin a tirés de SES PROPRES disques, quand leur nom
ne dit rien (« INCEPTION/title_t00.mkv », « LOST_S1_D2/title_t03.mkv »). Passe juste AVANT arrivee-disques.py, qui reste seul à ranger.

  1. ne prend qu'un fichier dont la copie est finie (même règle qu'arrivee-disques.py) ;
  2. contrôle : durée, pistes, langues, copie réencodée ou agrandie, image d'origine (ni recadrée, ni étirée : qualite/image_origine.py) ;
  3. nom que la chaîne ne comprend pas : titre lu dans le fichier, son nom et ses dossiers, comparé aux fiches (Radarr / Sonarr en lecture) et à la durée.
     SÛR (un seul titre exact, durée à 3 minutes près, aucun homonyme possible) : le fichier reçoit, dans le dossier d'arrivée, un nom que
     arrivee-disques.py reconnaît sans hésiter (« Inception (2010) {tmdb-27205}.mkv ») ; il est rangé au passage suivant.
     DOUTEUX : rien ne bouge, une question en français paraît dans « Mes disques ».
     Épisodes : l'ordre des fichiers d'un disque n'est PAS une preuve. Une seule question par disque ; renommer le dossier « Lost S01E05-E10 » y répond.
Jamais : lecture d'un disque, téléchargement, recherche de version, réencodage, contenu modifié, fichier écrasé ou supprimé.

usage : arrivee_identifier.py --simuler                     lecture seule : plan et questions
        arrivee_identifier.py --appliquer                   un passage (unité media-arrivee-identifier)
        arrivee_identifier.py --confirmer ID --simuler|--appliquer      accepte la proposition d'un fichier douteux (ID affiché)
        arrivee_identifier.py --retour ID|dernier|tout [--simuler]      rend son nom d'origine à un fichier pas encore rangé
Registre : config/arrivee/identification.json. Essais : python3 -I scripts/tests/arrivee-identifier-test.py"""
import fcntl, importlib.util, json, os, re, subprocess, sys, time, urllib.parse
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
sys.path.append(os.path.join(ICI, "qualite"))
import image_origine
import lib_commun as lc
import verrous


def charger(nom, fichier):
    spec = importlib.util.spec_from_file_location(nom, os.path.join(ICI, fichier))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


AD = charger("arrivee_disques", "arrivee-disques.py")
REGISTRE = AD.IDENTIFICATION
IMAGE = os.environ.get("ARRIVEE_IMAGE", "1") == "1"         # 0 : pas de mesure des bandes noires
TOL_S, PLAUSIBLE, REVOIR_S = 180, 0.12, 6 * 3600             # sûr : 3 min ; homonyme encore possible : 12 % ; question réexaminée toutes les 6 h
PAL = 25 / 23.976                                           # un DVD européen passe 4 % plus vite que le film
RX_LOT = re.compile(r"^(.*?)[\s\-:(]*\b(?:s|saison|season)\s*(\d{1,2})(?!\d)(?:[\s\-:(]*(?:d|disc|disk|disque|dvd|bd|vol|volume)\s*(\d{1,2})(?!\d))?", re.I)
RX_DISQUE = re.compile(r"[\s\-(\[]+(?:d|disc|disk|disque|dvd|bd|cd)\s*\d{1,2}(?!\d).*$", re.I)
RX_PISTE = re.compile(r"[\s\-]+(?:[a-z]\d+\s+)?t(?:itle|itre)?\s?\d{1,3}$", re.I)
RX_ZONE = re.compile(r"\s+(?:pal|ntsc|fra?|french|eur?|uk|us|ws|16x9|z[12]|r[12]|disc|disque)$", re.I)
RX_VIDE = re.compile(r"(dvd\s?video|dvd\s?volume|logical volume id(entifier)?|blu\s?ray( disc)?|disc|disque|bdmv|untitled|sans titre|cdrom|new|nouveau dossier.*|t?\d+|[a-z]\d{1,2})", re.I)
MOTS_VERSION = re.compile(r"(?<![a-z])(imax|remux|version[\s._-]longue|extended|director'?s[\s._-]cut|unrated)(?![a-z])", re.I)


# ------------------------------------------------------------------------------------------------------------------------- textes
def clair(t):
    return re.sub(r"\s+", " ", re.sub(r"[_.]", " ", t or "")).strip(" -")


def serre(t):
    return AD.norme(t).replace(" ", "")


def lire_titre(texte):
    """Nom de disque ou de fichier -> (titre, année ou None), ou None s'il ne dit rien (« title t00 », « DVD_VIDEO »)."""
    t = RX_PISTE.sub("", clair(texte))
    if not t or AD.RX_GENERIQUE.fullmatch(t) or RX_VIDE.fullmatch(t):
        return None
    t, an = AD.couper(t)
    t = RX_DISQUE.sub("", t)
    while RX_ZONE.search(t):
        t = RX_ZONE.sub("", t)
    t = t.strip(" -([")
    return None if len(serre(t)) < 2 or RX_VIDE.fullmatch(t) or AD.RX_GENERIQUE.fullmatch(t) else (t, an)


def sources(rel, interne):
    """Textes qui peuvent porter le titre : celui inscrit dans le fichier, son nom, puis ses dossiers (du plus proche au plus lointain)."""
    return [x for x in [interne, os.path.splitext(os.path.basename(rel))[0]] + [d for d in reversed(os.path.dirname(rel).split("/")) if d] if x]


def rang_piste(rel):
    """Ordre des titres du disque : numéro final « t03 », sinon ordre naturel du nom."""
    stem = os.path.splitext(os.path.basename(rel))[0]
    m = re.search(r"t(?:itle|itre)?[\s_]?(\d{1,3})$", stem, re.I)
    return (0, int(m.group(1)), "") if m else (1, 0, re.sub(r"\d+", lambda x: x.group().zfill(6), stem.lower()))


# -------------------------------------------------------------------------------------------------------------------------- films
def ecart(duree, minutes, dvd):
    """Écart en secondes avec la durée de la fiche ; None si la fiche n'en donne pas."""
    if not minutes:
        return None
    return min(abs(duree - minutes * 60), abs(duree * PAL - minutes * 60) if dvd else 1e9)


def candidats_films(rel, interne):
    """-> {tmdb: (fiche, exact)}, titres lus. Attente si les fiches ne répondent pas."""
    lus = list(dict.fromkeys(x for x in map(lire_titre, sources(rel, interne)) if x))
    trouves = {}
    for titre, an in lus:
        cle = serre(titre)
        ici = [f for f in AD.une_fois("films", lambda: AD.radarr("/movie")) or []]
        en_ligne = AD.une_fois(("identifier", cle, an), lambda: AD.fiches(
            lambda: AD.radarr("/movie/lookup?term=" + urllib.parse.quote(titre + (" %d" % an if an else ""))), "")) if AD.FICHES else []
        exacts = [f for f in ici + en_ligne if f.get("tmdbId") and cle in {t.replace(" ", "") for t in AD.titres(f)}]
        for f in exacts:
            trouves.setdefault(f["tmdbId"], [f, False, set()])
            trouves[f["tmdbId"]][1] = True
            trouves[f["tmdbId"]][2].add((titre, an))
        for f in en_ligne[:5] if not exacts else ():
            if f.get("tmdbId"):
                trouves.setdefault(f["tmdbId"], [f, False, set()])
    return trouves, lus


def nom_film(f):
    return "%s (%s)" % (f["title"], f.get("year"))


def minutes(s):
    return "%d min" % round(s / 60)


def identifier_film(rel, interne, m):
    """-> {niveau: sur|douteux|inconnu, phrase, film}"""
    trouves, lus = candidats_films(rel, interne)
    dvd = m["hauteur"] <= 576
    if not trouves:
        return {"niveau": "inconnu", "phrase": "Je ne trouve pas de quel film il s'agit%s : renomme le fichier « Titre (année) », ou « Série S01E02 » pour un épisode." % (
            " (le disque dit « %s »)" % lus[0][0] if lus else "")}
    e = {i: ecart(m["duree_s"], f.get("runtime"), dvd) for i, (f, _, _) in trouves.items()}
    possibles = {i for i in trouves if e[i] is None and trouves[i][1] or e[i] is not None and e[i] <= PLAUSIBLE * trouves[i][0]["runtime"] * 60}
    exacts = {i for i in trouves if trouves[i][1]}
    bons = [i for i in exacts & possibles if e[i] is not None and e[i] <= TOL_S]
    annees = {an for _, an in lus if an}
    if AD.FICHES and len(bons) == 1 and exacts & possibles == set(bons) and m["duree_s"] >= 1200:
        f, _, par = trouves[bons[0]]
        autres = exacts - set(bons)
        contredit = any(trouves[i][2] - par for i in autres) or annees - {f.get("year"), f.get("secondaryYear")}
        if not contredit:
            return {"niveau": "sur", "film": f, "phrase": "C'est « %s » : titre exact, durée conforme (%s)." % (nom_film(f), minutes(m["duree_s"]))}
    if not possibles:
        connus = [x for x in trouves.values() if x[0].get("runtime")]
        if not connus:
            return {"niveau": "inconnu", "phrase": "Je ne reconnais pas ce titre avec certitude : renomme le fichier « Titre (année) »."}
        f = min(connus, key=lambda x: (not x[1], abs(m["duree_s"] - x[0]["runtime"] * 60)))[0]
        court = m["duree_s"] < 0.6 * f["runtime"] * 60
        return {"niveau": "bonus" if court else "inconnu", "phrase": (
            "Sans doute un bonus de « %s » (%s, le film dure %d min) : je ne le range pas. Retire-le, ou renomme-le s'il s'agit d'un film." if court else
            "Le nom évoque « %s », mais ce fichier dure %s et le film %d min : renomme-le « Titre (année) ».") % (nom_film(f), minutes(m["duree_s"]), f["runtime"])}
    choix = [trouves[i][0] for i in sorted(possibles, key=lambda i: (not trouves[i][1], e[i] is None, e[i] or 0))][:3]
    noms = ["« %s »%s" % (nom_film(f), " (%d min)" % f["runtime"] if f.get("runtime") else "") for f in choix]
    return {"niveau": "douteux", "film": choix[0], "phrase": "Ce fichier dure %s. Est-ce %s ? Renomme-le « %s », ou avec le bon titre." % (
        minutes(m["duree_s"]), " ou ".join(noms), nom_film(choix[0]).replace("/", " "))}


# ------------------------------------------------------------------------------------------------------------------------ séries
def lot_serie(rel, interne):
    """« LOST_S1_D2 », « Lost: Season 1 (Disc 2) », « Lost S01E05-E10 » -> (série de Sonarr, saison, disque ou None, [épisodes] ou None), ou None."""
    for k, t in enumerate(sources(rel, interne)):
        t = clair(t)
        plage, eps = AD.RX_EPISODE.search(t), None
        if plage:
            if k < (2 if interne else 1):
                continue                                            # SxxEyy du fichier lui-même : voir episode_ecrit
            nums = [int(plage.group(2))] + [int(x) for x in re.findall(r"\d+", plage.group(3))]
            titre, saison, disque = t[:plage.start()], int(plage.group(1)), None
            eps = list(range(nums[0], nums[-1] + 1)) if len(nums) == 2 else nums
        else:
            x = RX_LOT.match(t)
            if not x:
                continue
            titre, saison, disque = x.group(1), int(x.group(2)), int(x.group(3)) if x.group(3) else None
        titre = titre.strip(" -:(")
        dossiers = [d for d in os.path.dirname(rel).split("/") if d]
        serie, ennui = AD.essayer_serie(titre or (dossiers[-2] if len(dossiers) > 1 else ""))
        if ennui:
            raise ennui
        if serie:
            return serie, saison, disque, eps
    return None


def episodes(serie, saison):
    L = AD.une_fois(("eps", serie["id"]), lambda: AD.sonarr("/episode?seriesId=%d" % serie["id"])) or []
    return {e["episodeNumber"]: e for e in L if e["seasonNumber"] == saison}


def episode_ecrit(rel, interne, serie, saison, eps):
    """Épisode écrit dans le fichier : « S01E05 », ou titre exact d'un seul épisode de la saison. Rien d'autre ne fait preuve."""
    for t in sources(rel, interne)[:2 if interne else 1]:
        m = AD.RX_EPISODE.search(clair(t))
        if m and int(m.group(1)) == saison and not m.group(3) and int(m.group(2)) in eps:
            return int(m.group(2))
        n = serre(RX_PISTE.sub("", clair(t)))
        for debut in sorted(AD.titres(serie), key=len, reverse=True):
            if n.startswith(debut.replace(" ", "")) and len(n) > len(debut.replace(" ", "")):
                n = n[len(debut.replace(" ", "")):]
                break
        memes = [k for k, e in eps.items() if len(n) >= 4 and serre(e.get("title")) == n and not re.fullmatch(r"(episode|chapitre|chapter|partie|part)\d+", n)]
        if len(memes) == 1:
            return memes[0]
    return None


def duree_attendue(serie, eps, durees):
    r = sorted(e.get("runtime") or serie.get("runtime") or 0 for e in eps.values())
    r = [x for x in r if x]
    return r[len(r) // 2] * 60 if r else sorted(durees)[len(durees) // 2]


def identifier_lot(serie, saison, disque, voulus, fichiers):
    """fichiers : {rel: (titre interne, mesure)} d'un même disque -> {rel: avis}. Une seule question pour tout le disque."""
    eps, nom, out = episodes(serie, saison), "%s, saison %d" % (serie["title"], saison), {}
    if not eps:
        return {r: {"niveau": "inconnu", "phrase": "« %s » n'a pas de saison %d d'après la bibliothèque : vérifie le nom du dossier." % (serie["title"], saison)} for r in fichiers}
    norme_s = duree_attendue(serie, eps, [m["duree_s"] for _, m in fichiers.values()])
    vrais = []
    for r in sorted(fichiers, key=rang_piste):
        d = fichiers[r][1]["duree_s"]
        if 0.7 * norme_s <= d <= 1.4 * norme_s:
            vrais.append(r)
        else:
            out[r] = {"niveau": "bonus", "phrase": "Dure %s, un épisode de « %s » environ %s : sans doute %s. Je ne le range pas." % (
                minutes(d), serie["title"], minutes(norme_s), "un bonus" if d < norme_s else "plusieurs épisodes d'un coup")}
    ecrits = {r: episode_ecrit(r, fichiers[r][0], serie, saison, eps) for r in vrais}
    pris = [n for n in ecrits.values() if n]
    sur = lambda r, n, dit: {"niveau": "sur", "serie": serie, "saison": saison, "episode": n, "phrase": "C'est « %s S%02dE%02d » : %s." % (serie["title"], saison, n, dit)}
    if voulus:
        if len(vrais) == len(voulus) and all(n in eps for n in voulus) and all(e in (None, n) for e, n in zip(ecrits.values(), voulus)):
            return dict(out, **{r: sur(r, n, "d'après les numéros du dossier, dans l'ordre du disque") for r, n in zip(vrais, voulus)})
        phrase = "Le dossier annonce %d épisodes, j'ai trouvé %d fichiers de la bonne durée : garde seulement les épisodes, ou corrige les numéros du dossier." % (len(voulus), len(vrais))
        if len(vrais) == len(voulus):
            phrase = "Les numéros du dossier ne vont pas avec les épisodes de « %s » : vérifie-les." % nom
        return dict(out, **{r: {"niveau": "douteux", "phrase": phrase} for r in vrais})
    reste = [r for r in vrais if not (ecrits[r] and pris.count(ecrits[r]) == 1)]
    out.update({r: sur(r, ecrits[r], "l'épisode est écrit dans le fichier") for r in vrais if r not in reste})
    if not reste:
        return out
    libres = [n for n in sorted(eps) if not (eps[n].get("hasFile") or eps[n].get("episodeFileId")) and n not in pris]
    debut = 1 if disque == 1 or len(vrais) == len(eps) else libres[0] if disque and libres and libres[0] > 1 else None
    suite = list(range(debut, debut + len(reste))) if debut and all(n in libres for n in range(debut, debut + len(reste))) else []
    if len(pris) != len(set(pris)):
        suite = []
    s = "s" if len(reste) > 1 else ""
    if suite:
        borne = "S%02dE%02d" % (saison, suite[0]) + ("-E%02d" % suite[-1] if s else "")
        phrase = "« %s » : %d fichier%s de la bonne durée. Est-ce %s, dans l'ordre du disque ? Si oui, mets-%s dans un dossier nommé « %s %s »." % (
            nom, len(reste), s, borne, "les" if s else "le", AD.propre(serie["title"]), borne)
    else:
        phrase = "« %s » : %d fichier%s de la bonne durée, mais je ne sais pas quels épisodes. Mets-%s dans un dossier nommé avec les bons numéros, par exemple « %s S%02dE01%s »." % (
            nom, len(reste), s, "les" if s else "le", AD.propre(serie["title"]), saison, "-E%02d" % len(reste) if s else "")
    for i, r in enumerate(reste):
        out[r] = dict({"niveau": "douteux", "phrase": phrase}, **({"serie": serie, "saison": saison, "episode": suite[i]} if suite else {}))
    return out


# --------------------------------------------------------------------------------------------------------------------- contrôle
def details(rel):
    """Ce que mesurer() ne garde pas : titre inscrit, encodeur, pixels, piste par défaut."""
    d, _ = AD.ffprobe(os.path.join(AD.ARRIVEE, rel), "-show_format", "-show_streams")
    flux, tags = d.get("streams") or [], {k.lower(): str(x) for k, x in ((d.get("format") or {}).get("tags") or {}).items()}
    v = next((s for s in flux if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")), {})
    texte = " ".join(list(tags.values()) + [str(x) for x in (v.get("tags") or {}).values()])
    e = re.search(r"handbrake|x26[45]|nvenc|svt-?av1|qsv|vaapi", texte, re.I)
    return {"titre": tags.get("title", "")[:200], "encodeur": e.group(0) if e else "", "pixels": v.get("sample_aspect_ratio"),
            "defaut": next((i for i, s in enumerate(s for s in flux if s.get("codec_type") == "audio") if (s.get("disposition") or {}).get("default")), None)}


def mesurer_image(rel):
    """Bandes noires et rapport réel (4 extraits de 4 s), par la sonde sans réseau, lecture seule."""
    cmd = ["docker", "run", "--rm", "--network", "none", "--log-driver", "none", "--user", "%d:%d" % (AD.UID, AD.GID), "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
           "--read-only", "--memory", "2g", "--cpus", "1", "-v", "%s:/sonde:ro" % AD.ARRIVEE, "--entrypoint", "sh", "media-dovi:1", "-c", image_origine.SCRIPT, "sonde", "/sonde/" + rel]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=420)
    except (OSError, subprocess.TimeoutExpired):
        return {"erreur": "sonde"}
    m = image_origine.analyser(r.stdout)
    if m.get("erreur"):
        AD.log("%s : image non mesurée (%s)" % (rel, (r.stderr or m["erreur"]).strip()[:200]))
    return {k: x for k, x in m.items() if k != "crops"}


def piste_retenue(cible, m):
    """Piste que la règle de la maison prendra à la lecture (pistes-audio.py) : (n°, langue voulue, servie), ou None."""
    try:
        P = AD.une_fois("pistes", lambda: charger("pistes_audio", "pistes-audio.py"))
        f = cible["fiche"]
        vo = P.ISO1_2.get((f.get("originalLanguage") or {}).get("name"), "und")
        if vo == "und":
            return None
        anime = f.get("seriesType") == "anime"
        _, voulues = P.regle(anime or "Animation" in (f.get("genres") or []), anime or vo == "jpn", vo)
        iso = {"fra": "fre", "deu": "ger", "zho": "chi", "nld": "dut"}
        pistes = [(i, iso.get(s["langue"], s["langue"]), " ".join(s["nom"].split(" ")[:-1]), float(re.sub(r"[^\d.]", "", s["nom"].split(" ")[-1]) or 0)) for i, s in enumerate(m["son"])]
        p, servie = P.choisir(pistes, voulues)
        return (p[0] if p else None, voulues[0], servie)
    except Exception as ex:                                         # confort : son absence ne bloque jamais un fichier
        AD.log("piste retenue non calculée (%s)" % type(ex).__name__)
        return None


def langue(c):
    return lc.LANGUES_CODES.get(c, c)


def controler(rel, m, d, image, cible):
    """-> phrases à savoir sur ce fichier. Aucune ne bloque le rangement, aucune ne déclenche de traitement."""
    out, sd = [], m["hauteur"] <= 576 and m["largeur"] <= 720
    if d["encodeur"]:
        out.append("copie réencodée (%s), pas l'image intégrale du disque" % d["encodeur"])
    elif sd and m["codec"] != "mpeg2video":
        out.append("image de DVD en %s : sans doute réencodée" % (m["codec"] or "format inconnu"))
    if not sd and re.search(r"(?<![a-z])dvd(?![a-z])", rel, re.I):
        out.append("annoncée DVD mais en %d x %d : sans doute agrandie" % (m["largeur"], m["hauteur"]))
    if sd and m["largeur"] >= 704 and d["pixels"] in (None, "", "0:1", "1:1"):
        out.append("format d'image non indiqué : elle peut paraître déformée")
    attendu = cible["minutes"] * 60 if cible else 0
    if attendu >= 300 and (m["duree_s"] < 0.9 * attendu or m["duree_s"] > 1.1 * attendu and cible.get("edition") is None):
        out.append("dure %s au lieu de %s" % (minutes(m["duree_s"]), minutes(attendu)))
    if image and not image.get("erreur"):
        orig = {"format": "non établi"}
        if cible and cible["genre"] == "tv":
            orig = image_origine.origine_sure(cible["fiche"]["id"], cible["eps"][0].get("absoluteEpisodeNumber"))
        verdict, dit = image_origine.verdict(image, orig)
        if verdict in ("recadree", "etiree", "bandes"):
            out.append("image : " + dit)
    if not {"fre", "fra"} & (set(m["langues"]) | set(m["sous_titres"])):
        out.append("ni son ni sous-titres indiqués en français")
    if "und" in m["langues"]:
        n = sum(s["langue"] == "und" for s in m["son"])
        out.append("%d piste%s son sans langue indiquée" % (n, "s" if n > 1 else ""))
    elif cible:
        p = piste_retenue(cible, m)
        if p and p[2] != p[1]:
            out.append("pas de son en %s%s" % (langue(p[1]), ", ce sera %s" % langue(p[2]) if p[2] and p[2] != "und" else ""))
    return out


# ------------------------------------------------------------------------------------------------------------------ registre et nom
def lire():
    try:
        with open(REGISTRE, encoding="utf-8") as f:
            r = json.load(f)
    except FileNotFoundError:
        r = {}
    r.setdefault("fichiers", {})
    r.setdefault("ops", [])
    return r


def sauver(reg):
    if AD.APPLIQUER:
        AD.ecrire_json(REGISTRE, reg)


def nouveau_nom(rel, avis):
    """Nom que arrivee-disques.py reconnaît sans hésiter ; les mots « IMAX », « remux », « version longue » du nom d'origine sont gardés."""
    if avis.get("film"):
        f, base = avis["film"], "%s (%s) {tmdb-%d}"
        base = base % (AD.propre(f["title"]), f["year"], f["tmdbId"])
    else:
        f = avis["serie"]
        base = "%s (%s) S%02dE%02d {tvdb-%d}" % (AD.propre(AD.sans_annee(f["title"])[0]), f.get("year"), avis["saison"], avis["episode"], f["tvdbId"])
    mots = " ".join(dict.fromkeys(clair(x).lower() for x in MOTS_VERSION.findall(os.path.splitext(os.path.basename(rel))[0])))
    return os.path.join(os.path.dirname(rel), base + (" " + mots if mots else "") + os.path.splitext(rel)[1].lower())


def bon_nom(rel, avis):
    """Relecture par arrivee-disques.py lui-même : le nouveau nom doit donner exactement ce titre."""
    neuf = nouveau_nom(rel, avis)
    c = AD.reconnaitre(neuf)
    voulu = "movie:%d" % avis["film"]["tmdbId"] if avis.get("film") else "tv:%d:%d:%d" % (avis["serie"]["id"], avis["saison"], avis["episode"])
    if c["cles"] != [voulu]:
        raise AD.Doute("Le dossier et le titre trouvé se contredisent : renomme le fichier « %s »." % os.path.basename(neuf))
    return neuf, c


def renommer(reg, rel, st, neuf):
    """Même dossier, même contenu, jamais d'écrasement ; noté AVANT d'agir. Les sous-titres du même nom suivent."""
    base = os.path.splitext(neuf)[0]
    paires = [[rel, neuf]] + [[a, base + suffixe] for a, suffixe in AD.annexes(rel)]
    if any(os.path.lexists(os.path.join(AD.ARRIVEE, b)) for _, b in paires):
        raise AD.Doute("Un fichier « %s » est déjà dans le dossier d'arrivée : garde le bon." % os.path.basename(neuf))
    if AD.signature(os.lstat(os.path.join(AD.ARRIVEE, rel))) != AD.signature(st):
        raise AD.Attente("Copie en cours : le fichier change encore.")
    op = {"id": time.strftime("%Y%m%d-%H%M%S-") + AD.identifiant(rel), "etat": "en-cours", "cle": AD.cle_fichier(st), "noms": paires}
    reg["ops"].append(op)
    sauver(reg)
    deplacer(paires)
    op["etat"] = "fait"
    sauver(reg)
    AD.log("nommé : %s -> %s" % (rel, neuf))


def deplacer(paires):
    """[ancien, nouveau]… ; reprenable (coupure entre le lien et le retrait de l'ancien nom comprise)."""
    for a, b in paires:
        a, b = os.path.join(AD.ARRIVEE, a), os.path.join(AD.ARRIVEE, b)
        if os.path.lexists(a) and os.path.lexists(b) and os.path.samefile(a, b):
            os.unlink(a)
        elif os.path.lexists(a):
            AD.poser(a, b)
        AD.coupure("nom")


def reprendre(reg):
    for op in reg["ops"]:
        if op["etat"] in ("en-cours", "retour"):
            try:
                deplacer(op["noms"] if op["etat"] == "en-cours" else [[b, a] for a, b in op["noms"]])
                op["etat"] = "fait" if op["etat"] == "en-cours" else "revenu"
            except OSError as ex:
                op["etat"] = "a-verifier"
                AD.log("À VÉRIFIER : nom non repris (%s) : %s (rien n'a été supprimé)" % (type(ex).__name__, op["noms"][0][0]))
            sauver(reg)


def retour(reg, quoi):
    ops = [o for o in reversed(reg["ops"]) if o["etat"] == "fait" and (quoi in ("dernier", "tout") or o["id"] == quoi)]
    ops, ko = ops[:1] if quoi == "dernier" else ops, 0
    if not ops:
        AD.log("retour : rien à défaire (%s)" % quoi)
        return 1
    for op in ops:
        a, b = op["noms"][0]
        p = os.path.join(AD.ARRIVEE, b)
        if not os.path.lexists(p) or AD.cle_fichier(os.lstat(p)) != op["cle"]:
            AD.log("RETOUR REFUSÉ : %s : plus dans le dossier d'arrivée (déjà rangé ? d'abord arrivee-disques.py --retour)" % b)
            ko = 1 if quoi != "tout" else ko
        elif any(os.path.lexists(os.path.join(AD.ARRIVEE, x)) for x, _ in op["noms"]):
            AD.log("RETOUR REFUSÉ : %s : un fichier occupe déjà ce nom" % a)
            ko = 1
        elif not AD.APPLIQUER:
            AD.log("reprendrait son nom : %s -> %s" % (b, a))
        else:
            op["etat"] = "retour"
            reg["fichiers"].setdefault(op["cle"], {})["revenu"] = a      # sinon le prochain passage le renommerait aussitôt
            sauver(reg)
            deplacer([[y, x] for x, y in op["noms"]])
            op["etat"] = "revenu"
            sauver(reg)
            AD.log("a repris son nom : %s" % a)
    return ko


# --------------------------------------------------------------------------------------------------------------------------- passage
def muet(rel):
    """Le nom suffit-il à arrivee-disques.py ? -> (cible, None) s'il le comprend, (None, True) s'il ne dit rien, (None, False) si autre doute."""
    try:
        return AD.reconnaitre(rel), None
    except AD.Doute:
        if AD.RX_VERSION_WEB.search(os.path.basename(rel)) or AD.RX_ID.search(rel):
            return None, False                                      # refus voulu, ou numéro de fiche écrit à la main : sa phrase reste la bonne
        try:
            lu = AD.lire_episode(rel)
        except AD.Doute:
            return None, False
        return None, not (lu and lu[4])


def passage(reg, confirmer=None):
    ad_reg = AD.lire_registre()
    videos, _, _ = AD.parcourir()      # dcp-20270102 : un DCP déposé n'en sort jamais (AD.parcourir le reconnaît en bloc) : rien à identifier
    cles, a_lire = {}, {}
    for rel, st in videos:
        cles[rel] = AD.cle_fichier(st)
        if AD.stable(st):
            a_lire[rel] = st
    gardes = {cles[r]: reg["fichiers"][cles[r]] for r in cles if cles[r] in reg["fichiers"]}
    reg["fichiers"] = gardes
    faits, lots, avis, cibles, noter = {}, {}, {}, {}, {}
    groupe = lambda r: (os.path.dirname(r),)
    signatures = {}
    for rel in sorted(a_lire):                                      # un disque se juge en entier : un fichier de plus, et tout le dossier est revu
        signatures.setdefault(groupe(rel), []).append(cles[rel])
    connu = lambda r: (e := gardes.get(cles[r]) or {}).get("rel") == r and e.get("groupe") == signatures[groupe(r)] and time.time() - e.get("t", 0) < REVOIR_S
    laisse = lambda r: r in ad_reg["revenus"] or (gardes.get(cles[r]) or {}).get("revenu") == r      # rendu à la demande de jmorin : on n'y touche plus
    revus = {groupe(r) for r in a_lire if not laisse(r) and not connu(r)}
    en_copie = {os.path.dirname(r) for r in cles if r not in a_lire} - {""}
    for rel, st in a_lire.items():
        e = gardes.setdefault(cles[rel], {})
        try:
            if "mesure" not in e:
                try:
                    e.update(mesure=AD.mesure_gardee(ad_reg, rel, st), details=details(rel))
                except AD.Refus:
                    e.update(illisible=True)                        # arrivee-disques.py le dira avec ses mots
            if e.get("illisible"):
                continue
            faits[rel] = e
            if laisse(rel) or groupe(rel) not in revus:
                continue
            c, rien = muet(rel)
            if c:
                cibles[rel] = c
            elif rien and os.path.dirname(rel) in en_copie:
                continue                                            # un disque se juge entier : attendre la fin de la copie du dossier
            elif rien:
                lot = lot_serie(rel, e["details"]["titre"])
                if lot:
                    k = (os.path.dirname(rel), lot[0]["id"], lot[1], lot[2], tuple(lot[3] or ()))
                    lots.setdefault(k, (lot, {}))[1][rel] = (e["details"]["titre"], e["mesure"])
                else:
                    avis[rel] = identifier_film(rel, e["details"]["titre"], e["mesure"])
            noter[rel] = True
        except AD.Attente as ex:
            e.pop("t", None)
            e["attente"] = str(ex)
            AD.log("%s : %s" % (rel, ex))
        except AD.Doute as ex:
            avis[rel], noter[rel] = {"niveau": "douteux", "phrase": str(ex)}, True
        except Exception as ex:                                     # un fichier étrange n'arrête pas les autres, et ne reste pas bloqué
            AD.log("%s : identification impossible (%s : %s)" % (rel, type(ex).__name__, str(ex)[:200]))
            noter[rel] = True
    for lot, fichiers in lots.values():
        try:
            avis.update(identifier_lot(*lot, fichiers))
        except AD.Attente as ex:
            for r in fichiers:
                noter.pop(r, None)
            AD.log("%s : %s" % (lot[0]["title"], ex))
    qui = {}
    for r, a in avis.items():
        if a["niveau"] in ("sur", "douteux") and (a.get("film") or a.get("episode")):
            qui.setdefault(a["film"]["tmdbId"] if a.get("film") else (a["serie"]["id"], a["saison"], a["episode"]), []).append(r)
    for L in qui.values():
        if len(L) > 1 and any(avis[r]["niveau"] == "sur" for r in L):
            for r in L:
                avis[r] = {"niveau": "douteux", "phrase": "Plusieurs fichiers semblent être le même titre (%s) : garde le bon." % ", ".join(sorted(L)[:3])}
    for rel, a in avis.items():
        if a["niveau"] in ("sur", "douteux") and (a.get("film") or a.get("episode")):
            try:
                a["nom"], cibles[rel] = bon_nom(rel, a)
            except (AD.Doute, AD.Attente) as ex:
                a.update(niveau="douteux", phrase=str(ex))
    for rel in noter:
        e, a = faits.get(rel), avis.get(rel)
        if e is None:
            gardes[cles[rel]].update(t=time.time(), rel=rel)
            continue
        e.pop("attente", None)
        if IMAGE and (e.get("image") or {"erreur": 1}).get("erreur"):
            e["image"] = mesurer_image(rel)
        e.update(rel=rel, id=AD.identifiant(rel), groupe=signatures[groupe(rel)], t=time.time(), niveau=a["niveau"] if a else "nomme", phrase=a["phrase"] if a else "",
                 nom=(a or {}).get("nom"), controle=controler(rel, e["mesure"], e["details"], e.get("image"), cibles.get(rel)), controle_fait=True)
    for e in gardes.values():                                       # illisible ou étrange : ne jamais retenir arrivee-disques.py
        if e.get("illisible") or ("t" in e and "controle" not in e):
            e.update(controle=e.get("controle", []), controle_fait=True)
    reg["passage"] = time.time()
    sauver(reg)
    code = 0
    if confirmer and not any(faits[r].get("id") == confirmer and faits[r].get("nom") for r in faits):
        print("aucune proposition ne porte l'identifiant %s" % confirmer)
        code = 1
    for rel in sorted(faits):
        e = faits[rel]
        if not e.get("niveau"):
            continue
        va = e.get("nom") and e.get("revenu") != rel and (e["niveau"] == "sur" or e["id"] == confirmer)
        print("%-8s [%s] %s%s%s" % (e["niveau"], e["id"], rel, " : " + e["phrase"] if e["phrase"] else "", " | à savoir : " + " ; ".join(e["controle"]) if e["controle"] else ""))
        if va and not AD.APPLIQUER:
            print("         nommerait : %s" % e["nom"])
        elif va:
            try:
                renommer(reg, rel, a_lire[rel], e["nom"])
                e.update(rel=e["nom"], niveau="nomme", phrase="", nom=None, groupe=None)
            except AD.Doute as ex:
                e.update(niveau="douteux", phrase=str(ex), nom=None)
            except (AD.Attente, OSError) as ex:
                AD.log("%s : nom non donné, nouvel essai au prochain passage (%s)" % (rel, ex))
            sauver(reg)
    return code


def main(a):
    verrous.sigterm()
    quoi, confirmer = AD.valeur(a, "--retour"), AD.valeur(a, "--confirmer")
    if set(a) - {"--simuler", "--appliquer", "--retour", "--confirmer", quoi, confirmer} or ("--simuler" in a) == ("--appliquer" in a) and not (quoi and "--appliquer" not in a):
        print(__doc__)
        return 2
    AD.APPLIQUER = "--simuler" not in a
    if not AD.montages_ok() or not os.path.isdir(AD.ARRIVEE):
        AD.log("disque ou dossier d'arrivée absent : rien n'est fait")
        return 0
    if AD.APPLIQUER:                                                # même verrou que le rangement : jamais les deux à la fois
        os.makedirs(AD.DONNEES, mode=0o700, exist_ok=True)
        verrou = open(AD.DONNEES + "/.verrou", "a")
        try:
            fcntl.flock(verrou, fcntl.LOCK_EX | (0 if quoi or confirmer else fcntl.LOCK_NB))
        except BlockingIOError:
            print("un rangement est déjà en cours")
            return 0
    try:
        reg = lire()
        if AD.APPLIQUER:
            reprendre(reg)
        return retour(reg, quoi) if quoi else passage(reg, confirmer)
    except ValueError as ex:
        print("registre illisible (%s) : arrêt, rien n'est fait" % ex, file=sys.stderr)
        return 1
    except (AD.Refus, AD.Attente) as ex:
        AD.log(str(ex))
        return 1 if isinstance(ex, AD.Refus) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
