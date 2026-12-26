#!/usr/bin/env python3
"""versions-rattacher.py (lot « Mes disques » du 26/12/2026) : retrouve les SECONDES COPIES de films déjà présentes sur les disques de la maison mais que
rien ne relie à leur film, et les donne à la page (« Tes versions », versions_ici.py). Aucun fichier n'est déplacé, renommé, modifié ni supprimé ; aucune
recherche ailleurs. Appelé par arrivee-disques.py à la fin d'un passage (parcours des dossiers une fois par jour, sinon seulement si un choix change).

Une copie est reliée toute seule si elle est PROUVÉE :
  - identité : {tmdb-N} dans son nom ou son dossier, ou fiche NFO à côté d'elle, ou titre exact ET année dans son nom (un seul film de ce titre cette
    année-là, homonymes de la base de fiches écartés par leur durée) ; deux indices qui se contredisent ne prouvent rien ;
  - ET durée mesurée (ffprobe) à 1 % près (90 s au plus) de celle de la copie suivie par Radarr ;
  - ET rien d'autre au nom (3D, partie 1 ou 2 d'un film coupé).
Sinon elle est proposée dans « À confirmer » avec les films possibles : seul jmorin décide (decisions.json, écrit par la page). Un choix ne vaut que pour
ce fichier (même taille) et que pour un film proposé. Une copie rangée par « garder les deux » (registre d'arrivee-disques.py) est reliée d'office.

Écrit : config/demandes/data/qualite/versions-rattachees.json (même forme que versions-gardees.json, lu par gardees.py),
        config/demandes/data/fonctions/rattachements.json (écran « Mes disques »), config/arrivee/rattachements-etat.json (mesures gardées).
usage : versions-rattacher.py --simuler | --appliquer     (retour arrière : supprimer les deux premiers fichiers, rien d'autre n'a changé)"""
import hashlib, importlib.util, json, os, re, sys, time

JOUR = 20 * 3600
RX_AUTRE = re.compile(r"(?<![a-z0-9])(3d|sbs|h?tab|cd ?\d|partie ?\d|part ?\d|disc ?\d|disque ?\d)(?![a-z0-9])", re.I)
RX_BONUS = re.compile(r"(^|[/ .\[(_-])(bonus|extras?|making[ ._-]?of|featurettes?)([/ .\])_-]|$)", re.I)
RX_LISIBLE = re.compile(r"\.(mkv|mp4|m4v|avi|ts|m2ts)$", re.I)


def arrivee():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arrivee-disques.py")
    spec = importlib.util.spec_from_file_location("arrivee_disques", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def lire(p):
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def decisions(A):
    """{identifiant: (numéro du film | "non", taille)}"""
    try:
        if os.path.islink(A.DECISIONS) or os.path.getsize(A.DECISIONS) > 1_000_000:
            return {}
    except OSError:
        return {}
    d = lire(A.DECISIONS).get("versions")
    return {k: (x["choix"], x["taille"]) for k, x in (d if isinstance(d, dict) else {}).items()
            if re.fullmatch(r"[0-9a-f]{10}", k) and isinstance(x, dict) and type(x.get("taille")) is int and (x.get("choix") == "non" or type(x.get("choix")) is int)}


def secondes(t):
    n = 0
    for y in str(t or "").split(":"):
        n = n * 60 + (float(y) if re.fullmatch(r"[\d.]+", y) else 0)
    return int(n)


def minutes(s):
    return "%d h %02d" % (s // 3600, s % 3600 // 60) if s >= 3600 else "%d min" % (s // 60)


# ------------------------------------------------------------------------------------------------------------------------------ inventaire
def libres(A, films):
    """Vidéos des deux dossiers de films que ni Radarr ni « garder les deux » ne suivent : [(chemin, stat)]. Aucun lien suivi."""
    suivis = {A.hote((f.get("movieFile") or {}).get("path")) for f in films}
    out = []
    for racine in (A.TRIDENT_FILMS, A.FILMS_POOL):
        for d, ds, fs in os.walk(racine):
            ds[:] = sorted(x for x in ds if not x.startswith(".") and " - Version " not in x)
            for n in sorted(fs):
                p = os.path.join(d, n)
                if RX_LISIBLE.search(n) and not n.startswith(".") and p not in suivis and not A.EXTRAS.search(n) and not RX_BONUS.search(p[len(racine):]):
                    st = os.lstat(p)
                    if not os.path.islink(p) and st.st_size > 50e6:
                        out.append((p, st))
    return out


def numero_nfo(p):
    """Numéros de fiche (tmdb, imdb) écrits dans le NFO de cette vidéo (même nom, ou movie.nfo si elle est seule dans son dossier)."""
    d = os.path.dirname(p)
    noms = [os.path.splitext(p)[0] + ".nfo"]
    if len([n for n in os.listdir(d) if RX_LISIBLE.search(n)]) == 1:
        noms.append(d + "/movie.nfo")
    for n in noms:
        try:
            if os.path.getsize(n) < 500_000:
                t = open(n, encoding="utf-8", errors="replace").read()
                m = re.search(r'themoviedb\.org/movie/(\d+)|<tmdbid>(\d+)|<uniqueid[^>]*type="tmdb"[^>]*>(\d+)', t)
                i = re.search(r"\btt\d{6,10}\b", t)
                if m or i:
                    return int(next(x for x in m.groups() if x)) if m else None, i.group(0) if i else None
        except OSError:
            pass
    return None, None


def possibles(A, p, films):
    """-> (films possibles, identité prouvée ou None, phrase). Uniquement des films déjà chez soi (fichier suivi)."""
    chez = [f for f in films if (f.get("movieFile") or {}).get("path")]
    par = {f["tmdbId"]: f for f in chez}
    stem, dossier = os.path.splitext(os.path.basename(p))[0], os.path.basename(os.path.dirname(p))
    ids = {int(n) for s, n in A.RX_ID.findall(dossier + "/" + stem) if s.lower() == "tmdb"}
    nt, ni = numero_nfo(p)
    nfo = nt or next((f["tmdbId"] for f in films if ni and f.get("imdbId") == ni), None)
    titre, an = A.couper(stem)
    t = A.norme(titre)
    exacts = [f for f in chez if t and t in A.titres(f)]
    if an:
        exacts = [f for f in exacts if an in (f.get("year"), f.get("secondaryYear") or None)]
    sur = ids | ({nfo} if nfo else set())
    if len(sur) == 1:
        n = next(iter(sur))
        if n not in par:
            return [], None, ""
        if exacts and n not in {f["tmdbId"] for f in exacts}:
            return [par[n]] + exacts, None, "Le nom du fichier et sa fiche ne disent pas le même film."
        return [par[n]], "la fiche rangée avec le fichier" if nfo else "le numéro de fiche écrit dans son nom", ""
    if len(sur) > 1:
        return [par[n] for n in sorted(sur) if n in par], None, "Le nom du fichier et sa fiche ne disent pas le même film."
    if exacts:
        if len(exacts) == 1 and an:
            return exacts, "son titre et son année", ""
        return exacts, None, "Son nom ne dit pas l'année." if not an else "Plusieurs films portent ce titre cette année-là."
    trouves = {}
    for f in chez:                                                  # titre contenu dans le nom : jamais une preuve, une proposition à confirmer
        for x in A.titres(f):
            if len(x) >= 5 and " %s " % x in " %s " % t and (not an or abs(an - (f.get("year") or 0)) <= 1):
                trouves[f["tmdbId"]] = max(trouves.get(f["tmdbId"], 0), len(x))
    haut = max(trouves.values(), default=0)
    return [par[n] for n, l in trouves.items() if l == haut], None, "Son nom ne donne pas exactement le titre du film."


def seul_de_son_titre(A, tmdb, titre, an, duree_s):
    """Aucun autre film de ce titre cette année-là dans la base de fiches, sauf d'une tout autre durée (Mulan 1998 : 88 min ; son homonyme : 50 min).
    Durée inconnue de l'homonyme : pas de preuve. None si la base ne répond pas (nouvel essai demain)."""
    if not A.FICHES:
        return None
    try:
        r = A.radarr("/movie/lookup?term=" + A.urllib.parse.quote("%s %d" % (titre, an))) or []
    except A.Attente:
        return None
    t = A.norme(titre)
    autres = [x for x in r if x.get("tmdbId") != tmdb and t in A.titres(x) and an in (x.get("year"), x.get("secondaryYear") or None)]
    return all((x.get("runtime") or 0) > 0 and abs(x["runtime"] * 60 - duree_s) > 0.2 * duree_s for x in autres)


def sonder(A, p, st, sondes):
    c = sondes.get(p)
    if not c or c["sig"] != [st.st_size, st.st_mtime_ns]:
        racine = next(r for r in (A.TRIDENT_FILMS, A.FILMS_POOL) if A.dans(p, r))
        d, _ = A.ffprobe(p, "-show_entries", "format=duration:stream=codec_type,width,height,color_transfer:stream_tags=language:stream_disposition=attached_pic", racine=racine)
        v = next((s for s in d.get("streams") or [] if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")), None) or {}
        try:
            duree = int(float((d.get("format") or {}).get("duration") or 0))
        except ValueError:
            duree = 0
        c = {"sig": [st.st_size, st.st_mtime_ns], "duree_s": duree, "largeur": v.get("width") or 0, "hauteur": v.get("height") or 0,
             "langues": sorted({((s.get("tags") or {}).get("language") or "und").lower() for s in d.get("streams") or [] if s.get("codec_type") == "audio"})}
    sondes[p] = c
    return c


def definition(l, h):
    return "4K" if l > 2600 or h > 1500 else "1080p" if l > 1300 or h > 800 else "720p" if l > 1100 or h > 650 else "SD"


def relever(A, etat):
    """Parcours complet (une fois par jour) -> liste des copies sans lien, chacune avec ses films possibles et sa preuve s'il y en a une."""
    films = A.une_fois("films", lambda: A.radarr("/movie")) or []
    avant, sondes, out = etat.get("sondes") or {}, {}, []
    for p, st in libres(A, films):
        poss, preuve, phrase = possibles(A, p, films)
        if not poss:
            continue
        if p in avant:
            sondes[p] = avant[p]
        m = sonder(A, p, st, sondes)
        if not m["duree_s"] or not m["largeur"]:
            continue                                                # illisible : « Santé des fichiers » s'en occupe
        exact, options = phrase != "Son nom ne donne pas exactement le titre du film.", []
        for f in poss:
            mf = f["movieFile"]
            d = secondes((mf.get("mediaInfo") or {}).get("runTime")) or 60 * (f.get("runtime") or 0)
            ecart = abs(m["duree_s"] - d)
            if d and ecart <= d * (0.3 if exact else 0.03):
                t = re.fullmatch(r"(\d+)x(\d+)", (mf.get("mediaInfo") or {}).get("resolution") or "")
                options.append({"tmdb": f["tmdbId"], "radarr_id": f["id"], "titre": f["title"], "annee": f.get("year"), "duree_s": d, "ecart_s": m["duree_s"] - d,
                                "definition": definition(int(t.group(1)), int(t.group(2))) if t else "", "taille": mf.get("size") or 0})
        if not options:
            continue
        options.sort(key=lambda o: abs(o["ecart_s"]))
        stem = os.path.splitext(os.path.basename(p))[0]
        o, autre = options[0], RX_AUTRE.search(stem)
        if preuve:
            if autre:
                preuve, phrase = None, "C'est une version 3D." if autre.group(1).lower() in ("3d", "sbs", "tab", "htab") else "Ce fichier semble n'être qu'une partie du film."
            elif abs(o["ecart_s"]) > min(90, o["duree_s"] * 0.01):
                preuve, phrase = None, "Il dure %s, ta copie actuelle %s : c'est peut-être une autre édition." % (minutes(m["duree_s"]), minutes(o["duree_s"]))
            elif preuve == "son titre et son année":
                titre, an = A.couper(stem)
                seul = seul_de_son_titre(A, o["tmdb"], titre, an, m["duree_s"])
                if not seul:
                    preuve, phrase = None, "Plusieurs films portent ce titre cette année-là." if seul is False else "Je n'ai pas encore pu vérifier qu'un seul film porte ce titre."
        out.append({"id": hashlib.sha1(p.encode("utf-8", "surrogateescape")).hexdigest()[:10], "chemin": p, "taille": st.st_size, "mesure": m, "options": options[:6],
                    "preuve": preuve, "phrase": phrase, "trois_d": bool(autre and autre.group(1).lower() in ("3d", "sbs", "tab", "htab"))})
    etat["sondes"] = sondes
    return out


# --------------------------------------------------------------------------------------------------------------------------------- sorties
def vers_arr(A, p):
    return next(a + p[len(h):] for a, h in A.ARR_HOTE if A.dans(p, h))


def composer(A, reg, copies, choix):
    """-> (versions-rattachees, rattachements pour l'écran)."""
    films, relies, confirmer, ecartes = {}, [], [], []
    deja = {x.get("fichier") for L in (lire(A.DATA + "/qualite/versions-gardees.json").get("films") or {}).values() if isinstance(L, list) for x in L if isinstance(x, dict)}

    def ajouter(tmdb, x):
        L = films.setdefault(str(tmdb), [])
        if len(L) < 40 and x["fichier"] not in deja:
            L.append(dict(x, n=50 + len(L)))                        # rang à part de celui de versions-gardees.json (jetons du téléphone)
    ops = [o for o in reg["ops"].values() if o["etat"] == "fini" and o["genre"] == "movie" and o["version"] and o["tmdb"]]
    radarr = {f["tmdbId"]: f for f in A.une_fois("films", lambda: A.radarr("/movie")) or []} if ops else {}
    for o in sorted(ops, key=lambda o: o["quand"]):
        if o["tmdb"] in radarr and os.path.isfile(o["fichiers"][0]["dst"]):
            ajouter(o["tmdb"], {"id": "%d-%s" % (o["tmdb"], o["version"].lower()), "version": o["version"], "libelle": "Copie de ton disque", "radarr_id": radarr[o["tmdb"]]["id"],
                                "titre": o["titre"], "taille_go": round(o["fichiers"][0]["taille"] / 1e9, 1), "depuis": o["quand"], "fichier": o["video_arr"], "preuve": "rangée par « garder les deux »"})
    for c in copies:
        try:
            if os.lstat(c["chemin"]).st_size != c["taille"]:
                continue
        except OSError:
            continue
        ch, taille = choix.get(c["id"], (None, None))
        ch = ch if taille == c["taille"] else None
        m, base = c["mesure"], next(r for r in (A.TRIDENT_FILMS, A.FILMS_POOL) if A.dans(c["chemin"], r))
        fiche = {"id": c["id"], "fichier": os.path.basename(c["chemin"]).encode("utf-8", "replace").decode(), "dossier": os.path.dirname(c["chemin"])[len(base) + 1:].encode("utf-8", "replace").decode(),
                 "taille": c["taille"], "definition": definition(m["largeur"], m["hauteur"]), "duree_s": m["duree_s"], "langues": m["langues"], "phrase": c["phrase"],
                 "options": [{k: o[k] for k in ("tmdb", "titre", "annee", "duree_s", "definition", "taille")} for o in c["options"]]}
        o = next((o for o in c["options"] if o["tmdb"] == ch), None) if ch not in (None, "non") else c["options"][0] if c["preuve"] and ch != "non" else None
        if ch == "non":
            ecartes.append(fiche)
        elif not o:
            confirmer.append(fiche)
        else:
            version = "3D" if c["trois_d"] else fiche["definition"] if fiche["definition"] != o["definition"] else "copie"
            preuve = "confirmé par toi" if ch else c["preuve"]
            ajouter(o["tmdb"], {"id": "%d-copie-%s" % (o["tmdb"], c["id"][:6]), "version": version, "libelle": "Autre copie" if version == "copie" else "Autre version : " + version,
                                "radarr_id": o["radarr_id"], "titre": o["titre"], "taille_go": round(c["taille"] / 1e9, 1), "depuis": "", "fichier": vers_arr(A, c["chemin"]), "preuve": preuve})
            relies.append(dict(fiche, tmdb=o["tmdb"], titre=o["titre"], annee=o["annee"], confirme=bool(ch),
                               phrase="Confirmé par toi." if ch else "Relié d'après %s, et la même durée." % c["preuve"]))
    return {"films": films}, {"a_confirmer": confirmer, "relies": relies, "ecartes": ecartes}


def ecrire_si_change(A, p, d):
    v = lire(p)
    v.pop("genere", None)
    if v != json.loads(json.dumps(d)):
        A.ecrire_json(p, dict(genere=time.strftime("%Y-%m-%dT%H:%M:%S"), **d), media=True)


def passer(A, reg, force=False):
    p_etat = A.DONNEES + "/rattachements-etat.json"
    etat, choix = lire(p_etat), decisions(A)
    entrees = hashlib.sha1(json.dumps([sorted(choix.items()), sorted((o["id"], o["etat"]) for o in reg["ops"].values())], ensure_ascii=False).encode()).hexdigest()
    neuf = force or not 0 <= time.time() - (etat.get("fait") or 0) < JOUR
    if not neuf and etat.get("entrees") == entrees:
        return None
    if neuf:
        etat["copies"] = relever(A, etat)
        etat["fait"] = int(time.time())
    versions, ecran = composer(A, reg, etat.get("copies") or [], choix)
    if A.APPLIQUER:
        ecrire_si_change(A, A.DATA + "/qualite/versions-rattachees.json", versions)
        ecrire_si_change(A, A.DATA + "/fonctions/rattachements.json", ecran)
        etat["entrees"] = entrees
        A.ecrire_json(p_etat, etat)
    return versions, ecran


def main(a):
    if a not in (["--simuler"], ["--appliquer"]):
        print(__doc__)
        return 2
    A = arrivee()
    A.APPLIQUER = a == ["--appliquer"]
    if not A.montages_ok():
        print("disque absent : rien n'est fait")
        return 0
    versions, ecran = passer(A, A.lire_registre(), force=True)
    for k, nom in (("relies", "relié"), ("a_confirmer", "à confirmer"), ("ecartes", "écarté")):
        for x in ecran[k]:
            print("%s [%s] : %s/%s (%s, %s) : %s%s" % (nom, x["id"], x["dossier"], x["fichier"], x["definition"], minutes(x["duree_s"]), x["phrase"], " -> " + " | ".join(
                "%s (%s) %s" % (o["titre"], o["annee"], minutes(o["duree_s"])) for o in x["options"])))
    print("bilan : %d reliées, %d à confirmer, %d écartées ; %d films avec une seconde copie" % (len(ecran["relies"]), len(ecran["a_confirmer"]), len(ecran["ecartes"]), len(versions["films"])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
