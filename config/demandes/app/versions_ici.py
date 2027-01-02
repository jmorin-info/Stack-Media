# -*- coding: utf-8 -*-
"""versions_ici : choisir ENTRE LES FICHIERS DÉJÀ PRÉSENTS chez soi (lot Versions du 26/12, demande de jmorin ; stdlib seule).

Aucune recherche, aucune comparaison avec l'extérieur, aucune prise : ce module ne connaît que des fichiers de la médiathèque.
D'où viennent les versions d'un titre :
  film  : le fichier suivi par Radarr (« principale »), ceux de versions-gardees.json et de versions-rattachees.json (gardees.py) ;
  série : le fichier suivi par Sonarr (« principale ») et ceux des dossiers VOISINS « <dossier de la série> - Version <nom> » (même épisode,
          SxxEyy dans le nom du fichier). Lecture seule : rien n'est déplacé, renommé ni supprimé.
Quelle version est lue (TV et téléphone), dans l'ordre : l'épisode choisi, la saison (ou le film) choisie, la règle de langue (profil Enfants, ou titre
prévu en VF : la version française), sinon la principale. Un choix devenu impossible (fichier parti) est ignoré : la principale est lue.

Choix gardés par profil : <DEMANDES_ETAT>/../profils/versions-lues.json (écriture atomique, 400 titres par profil, 300 épisodes par série), avec
l'état d'avant pour « Annuler ». Aucun chemin ne vient du client ni ne lui est envoyé : seulement des identifiants relus ici.
Routes : GET  /w/versions-ici?type=movie|tv&tmdb=N[&saison=S]
         POST /w/versions-ici {type, tmdb, id, portee: film|saison|episode, s, e} | {type, tmdb, annuler: true}"""
import json, os, re, sys, threading, time, urllib.parse

CTX = {}
FICHIER = os.path.join(os.path.dirname(os.environ.get("DEMANDES_ETAT", "/data/etat.db")), "profils", "versions-lues.json")
MAX_TITRES, MAX_EPISODES = 400, 300
PRINCIPALE = "principale"
RX_ID = re.compile(r"^(?:principale|[1-9]\d{0,8}-[a-z0-9_-]{1,24})$")
RX_VOISIN = re.compile(r"^ - Version ([\w+ '.-]{1,24})$")
RX_EP = re.compile(r"(?<![A-Za-z0-9])S(\d{1,3})E(\d{1,4})((?:-?E\d{1,4})*)(?!\d)", re.I)
RACINES = (("/data/trident/series/", "/mnt/trident/series/"), ("/data/library/tv/", "/data/library/tv/"))
NOMS = {"VF": "Version française", "VO": "Version originale", "IMAX": "IMAX", "LONGUE": "Version longue", "CINEMA": "Version cinéma",
        "DISQUE": "Copie de ton disque", "COPIE": "Autre copie"}      # lot « Mes disques » : rangée par « garder les deux », ou retrouvée sur le disque
_V, _VOISINS, _MESURES = threading.Lock(), {}, {}


def init(ctx):
    CTX.update(ctx or {})


def mod(n):
    return sys.modules.get(n)


def nom_version(v):
    v = str(v or "").strip()
    return NOMS.get(v.upper().replace("É", "E")) or ("Version " + v if v else "Autre version")


# ---------------------------------------------------------------- fichiers présents
def dossiers(chemin):
    """Dossier Sonarr de la série -> [{"slug", "version", "episodes": {(s, e): chemin côté Sonarr}}] des dossiers voisins, triés ; [] le plus souvent."""
    chemin = str(chemin or "").rstrip("/")
    a, b = next(((a, b) for a, b in RACINES if (chemin + "/").startswith(a)), (None, None))
    nom = chemin[len(a):] if a else ""
    if not nom or "/" in nom or nom in (".", ".."):
        return []
    c = _VOISINS.get(chemin)
    if c and time.time() - c[0] < 60:
        return c[1]
    out = []
    try:
        for d in sorted(os.listdir(b)):
            m = RX_VOISIN.match(d[len(nom):]) if d.startswith(nom) else None
            slug = re.sub(r"[^a-z0-9]+", "-", m.group(1).lower()).strip("-") if m else ""
            if slug and slug != PRINCIPALE and os.path.isdir(b + d):
                eps = _episodes(b + d, a + d)
                if eps:
                    out.append({"slug": slug, "version": m.group(1), "episodes": eps})
    except OSError:
        out = []
    if len(_VOISINS) > 300:
        _VOISINS.clear()
    _VOISINS[chemin] = (time.time(), out)
    return out


def _episodes(reel, arr):
    ext, eps = getattr(mod("mobile"), "EXTENSIONS", {".mkv", ".mp4", ".avi", ".m4v", ".ts"}), {}
    for sous in [""] + sorted("/" + x for x in os.listdir(reel) if os.path.isdir(os.path.join(reel, x))):
        for f in sorted(os.listdir(reel + sous)):
            m = RX_EP.search(f) if os.path.splitext(f)[1].lower() in ext else None
            if m:
                for e in [m.group(2)] + re.findall(r"\d+", m.group(3)):
                    eps.setdefault((int(m.group(1)), int(e)), "%s%s/%s" % (arr, sous, f))
    return eps


def titre_arr(genre, tmdb):
    return next((x for x in CTX["dispo"].titres_arr(genre) or [] if x.get("tmdbId") == tmdb), None)


def _present(chemin):
    try:
        return bool(mod("mobile").chemin_sur(chemin))
    except Exception:
        return False


def voisins(genre, tmdb, t=None):
    """Les versions EN PLUS de la principale : [{"id", "n", "version", "fichier" (film) | "episodes" (série)}]."""
    if genre == "movie":
        return [{"id": x["id"], "n": x["n"], "version": x.get("version"), "fichier": x["fichier"], "taille_go": x.get("taille_go")} for x in mod("gardees").pour(tmdb) if _present(x["fichier"])]
    t = t or titre_arr("tv", tmdb)
    return [{"id": "%d-%s" % (tmdb, d["slug"]), "n": n, "version": d["version"], "episodes": d["episodes"]} for n, d in enumerate(dossiers((t or {}).get("path")))]


# ---------------------------------------------------------------- choix gardés par profil
def personne(enfants=False):
    """Profil de la requête. Le filtre Enfants imposé (cookie) l'emporte toujours sur l'en-tête."""
    f = mod("foyer")
    q = f.qui() if f else None
    if q and f.connu(q) and (f.enfant(q) or not enfants):
        return q
    return "enfants" if enfants else "parent"


def _lire():
    try:
        with open(FICHIER, encoding="utf-8") as f:
            d = json.load(f)
        p = d.get("profils") if isinstance(d, dict) else None
        return {k: v for k, v in p.items() if isinstance(v, dict)} if isinstance(p, dict) else {}
    except (OSError, ValueError):
        return {}


def _choix(x):
    """Un enregistrement -> forme sûre {"film": id|None, "saisons": {"1": id}, "episodes": {"1:5": id}}."""
    x = x if isinstance(x, dict) else {}
    ok = lambda v: isinstance(v, str) and bool(RX_ID.match(v))
    t = lambda k, rx: {a: b for a, b in (x.get(k) if isinstance(x.get(k), dict) else {}).items() if re.fullmatch(rx, str(a)) and ok(b)}
    return {"film": x["film"] if ok(x.get("film")) else None, "saisons": t("saisons", r"\d{1,3}"), "episodes": t("episodes", r"\d{1,3}:\d{1,4}")}


def lire_choix(profil, genre, tmdb):
    return _choix((_lire().get(profil) or {}).get("%s:%d" % (genre, tmdb)))


def enregistrer(profil, genre, tmdb, portee, vid, s=None, e=None, annuler=False):
    """-> True si écrit. annuler : reprend l'état d'avant le dernier choix de ce titre (un seul pas)."""
    k = "%s:%d" % (genre, tmdb)
    with _V:
        d = _lire()
        if not d and os.path.exists(FICHIER) and os.path.getsize(FICHIER) > 60:      # fichier abîmé : mis de côté, jamais écrasé sans trace
            os.replace(FICHIER, FICHIER + ".abime")
        p = dict(d.get(profil) or {})
        vieux = p.get(k) if isinstance(p.get(k), dict) else {}
        av = _choix(vieux)
        if annuler:
            if not isinstance(vieux.get("avant"), dict):
                return False
            nv, avant = _choix(vieux["avant"]), None
        else:
            nv, avant = json.loads(json.dumps(av)), av
            if portee == "film":
                nv["film"] = vid
            elif portee == "saison":
                nv["saisons"][str(s)] = vid
                nv["episodes"] = {a: b for a, b in nv["episodes"].items() if not a.startswith("%d:" % s)}
            else:
                nv["episodes"].pop("%d:%d" % (s, e), None)
                nv["episodes"]["%d:%d" % (s, e)] = vid
                while len(nv["episodes"]) > MAX_EPISODES:
                    nv["episodes"].pop(next(iter(nv["episodes"])))
        if not annuler and nv == av:      # déjà retenue : l'état d'avant (« Annuler ») n'est pas perdu
            return True
        p.pop(k, None)
        if nv["film"] or nv["saisons"] or nv["episodes"] or avant is not None:
            p[k] = dict(nv, t=int(time.time()), **({"avant": avant} if avant is not None else {}))
        for x in list(p)[:max(0, len(p) - MAX_TITRES)]:      # les plus anciens d'abord (chaque choix remet son titre en fin de liste)
            p.pop(x)
        d[profil] = p
        os.makedirs(os.path.dirname(FICHIER), exist_ok=True)
        tmp = FICHIER + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "profils": d}, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, FICHIER)
    return True


# ---------------------------------------------------------------- quelle version est lue
def regle_vf(genre, t, profil):
    """Même règle qu'avant ce lot (gardees.vf_d_abord) : Enfants, ou titre prévu en VF."""
    f, P = mod("foyer"), mod("portail")
    enf = profil == "enfants" or bool(f and f.enfant(profil))
    try:
        l = P.langue_prevue((t or {}).get("genres") or [], P.code_langue(t or {}), "enfants" if enf else "parent")
    except Exception:
        l = ""
    return mod("gardees").vf_d_abord("enfants" if enf else "parent", l)


def _retenue(genre, t, profil, V, C, s=None, e=None, principale=True):
    """-> (id, "choix" | "regle" | "defaut"). V : voisins ; principale : le fichier suivi existe pour cet épisode."""
    la = [v for v in V if genre == "movie" or (s, e) in v["episodes"]]
    ids = ([PRINCIPALE] if principale else []) + [v["id"] for v in la]
    for x in ([C["film"]] if genre == "movie" else [C["episodes"].get("%s:%s" % (s, e)), C["saisons"].get(str(s))]):
        if x in ids:
            return x, "choix"
    vf = next((v["id"] for v in la if str(v["version"] or "").upper() == "VF"), None)
    if vf and regle_vf(genre, t, profil):
        return vf, "regle"
    return (ids[0] if ids else PRINCIPALE), "defaut"


def _suivi(genre, t, s=None, e=None):
    """Chemin (côté Radarr / Sonarr) du fichier suivi, "" s'il n'y en a pas."""
    if not t:
        return ""
    if genre == "movie":
        return (t.get("movieFile") or {}).get("path") or ""
    eps, fic = mod("options").episodes_sonarr(t["id"])
    x = next((x for x in eps if x.get("seasonNumber") == s and x.get("episodeNumber") == e), None) or {}
    return (fic.get(x.get("episodeFileId")) or {}).get("path") or ""


def a_lire(genre, tmdb, s=None, e=None, enfants=False, demande=""):
    """Pour la TV et le téléphone. -> None s'il n'y a qu'une version chez soi (rien ne change), sinon {"id", "n", "libelle", "chemin"} : le chemin est
    celui du fichier présent, principale comprise. demande : identifiant voulu par la page ; absent du disque : ValueError."""
    t = titre_arr(genre, tmdb)
    V = voisins(genre, tmdb, t)
    la = [v for v in V if genre == "movie" or (s, e) in v["episodes"]]
    if demande and demande != PRINCIPALE and demande not in [v["id"] for v in la]:
        raise ValueError("version absente")
    if not la:
        return None
    p = _suivi(genre, t, s, e)
    if demande == PRINCIPALE and not p:
        raise ValueError("version absente")
    if not demande:
        profil = personne(enfants)
        demande = _retenue(genre, t, profil, V, lire_choix(profil, genre, tmdb), s, e, bool(p))[0]
    v = next((v for v in la if v["id"] == demande), None)
    if not v:
        return {"id": PRINCIPALE, "n": None, "libelle": "version principale", "chemin": p}
    return {"id": v["id"], "n": v["n"], "libelle": nom_version(v["version"]), "chemin": v["fichier"] if genre == "movie" else v["episodes"][(s, e)]}


def fichier_episode(tmdb, n, s, e):
    """Jeton « ev » du téléphone : rang du dossier voisin + épisode -> (chemin, libellé) ou None."""
    v = next((v for v in voisins("tv", tmdb) if v["n"] == n), None)
    f = v["episodes"].get((s, e)) if v else None
    return (f, nom_version(v["version"])) if f else None


# ---------------------------------------------------------------- vue de la fiche
def mesurer(chemin, langue):
    """Image et langues d'un fichier voisin (que Radarr et Sonarr ne connaissent pas) : sonde du téléphone, déjà en service, gardée en mémoire.
    -> {"image", "vo", "vf", "duree_s"} ; {} si la sonde ne répond pas (rien n'est deviné)."""
    m = mod("mobile")
    try:
        cle = (chemin, os.path.getmtime(m.chemin_sur(chemin)))
    except Exception:
        return {}
    if cle in _MESURES:
        return _MESURES[cle]
    r = {}
    try:
        for i, lg in enumerate([langue] if langue in ("French", "") else [langue, "French"]):     # la sonde ne dit que la piste qu'elle choisirait : on la demande dans chaque langue
            st, _, b = m.appel_flux("/sonde", {"chemin": chemin, "langue": lg}, 25)
            d = json.loads(b or b"{}") if st == 200 else {}
            x = d.get("details") if d.get("ok") else None
            if not x:
                return {}
            if i == 0:
                g = re.search(r"(\d+)x(\d+)", x.get("video") or "")
                l, ht = (int(g.group(1)), int(g.group(2))) if g else (0, 0)
                res = "4K" if l >= 3200 or ht >= 1800 else "1080p" if l >= 1800 or ht >= 1000 else "720p" if l >= 1200 or ht >= 700 else ("%dp" % ht) if ht else ""
                r = {"image": " · ".join(y for y in (res, "Dolby Vision" if x.get("dv_profil") else "HDR" if "HDR" in (x.get("video") or "") else "") if y),
                     "duree_s": x.get("duree_s") or 0, "vo": str(x.get("choix") or "").startswith("VO") and langue not in ("French", ""), "vf": False}
            r["vf"] = r["vf"] or x.get("audio_langue") in ("fre", "fra", "fr")
    except Exception:
        return {}
    if len(_MESURES) > 500:
        _MESURES.clear()
    _MESURES[cle] = r
    return r


def _go(o):
    return mod("mobile").taille_txt(o)


def _principale(f, c, t):
    """Fiche du fichier suivi par Radarr ou Sonarr (mediaInfo réel, mêmes phrases que « Versions et qualité »)."""
    v, R = mod("versions").version_fichier(f, c, t), mod("regarder")
    mi = f.get("mediaInfo") or {}
    if c["genre"] == "tv":      # la source dite par Sonarr, pas un mot trouvé dans le titre de l'épisode
        v["source_txt"] = {"dvd": "DVD", "bluray": "Blu-ray", "blurayraw": "Remux", "web": "WEB", "webrip": "WEB", "television": "TV", "televisionraw": "TV"}.get(str(((f.get("quality") or {}).get("quality") or {}).get("source") or "").lower(), "")
    im = R.image(v)
    if c["genre"] == "tv" and v.get("res_txt") == "SD":
        im = im.replace("SD", "%sp" % str(mi.get("resolution") or "").split("x")[-1], 1) if "x" in str(mi.get("resolution") or "") else im
    noms = getattr(mod("serie"), "LANGUES", {})
    lg = [noms.get(x, x) for x in v.get("langues_audio") or []]
    if c["genre"] == "movie":
        sl = mod("son_lib")
        lt = (sl.langues(c["tmdb"]) if sl else "") or v.get("langues") or ""
        so = R.son(dict(v, langues=""), c["tmdb"])
        so = " · ".join(x for x in so.split(" · ") if not x.startswith(("VF seule", "VF + VO", "VO (")))
    else:
        lt, so = ", ".join(lg), R.son(dict(v, langues=""))
    return {"image": im, "son": so, "langues": lt[:1].upper() + lt[1:], "edition": R.edition(v)}


def _voisine(v, fichier, langue):
    """Fiche d'un fichier voisin : ce que dit son nom, complété par la mesure ; ce qui n'est pas connu n'est pas écrit."""
    VL, vs, R = mod("versions_lib"), mod("versions"), mod("regarder")
    nom = os.path.basename(fichier)
    try:
        taille = os.path.getsize(mod("mobile").chemin_sur(fichier))
    except Exception:
        taille = 0
    a = VL.analyser(nom, taille, 0, [], {})
    a["titre_court"] = a.get("titre_court") or VL.titre_court(a)
    x = vs.enrichir(a, {"orig": "", "genres": []}, nom)
    m = mesurer(fichier, langue)
    vf = m.get("vf") or str(v["version"] or "").upper() == "VF"
    lg = "VF + VO" if vf and m.get("vo") else "VF" if vf else "VO" if m.get("vo") else ""
    im = R.image(x) if x.get("res_txt") else m.get("image") or ""
    return {"image": im, "son": R.son(dict(x, langues="")), "langues": lg, "edition": R.edition(dict(x, nom=nom)), "taille": taille, "duree_s": m.get("duree_s") or 0}


def _duree(s):
    return mod("mobile").duree_txt(s) if s else ""


def vue_film(tmdb, enfants=False):
    t = titre_arr("movie", tmdb)
    f = (t or {}).get("movieFile") or {}
    base = {"ok": True, "type": "movie", "tmdb": tmdb}
    if not t or not f.get("path"):
        return dict(base, present=False, versions=[])
    V = voisins("movie", tmdb)
    if not V:
        return dict(base, present=True, versions=[])
    vs, g = mod("versions"), mod("gardees")
    profil = personne(enfants)
    C = lire_choix(profil, "movie", tmdb)
    id_, pq = _retenue("movie", t, profil, V, C)
    c = {"genre": "movie", "tmdb": tmdb, "duree": t.get("runtime") or 0, "orig": vs.lang_orig(t), "genres": t.get("genres") or [], "chemin": t.get("path") or ""}
    p = _principale(f, c, t)
    L = [dict(p, id=PRINCIPALE, nom=p["edition"] or "Version principale", taille_txt=_go(f.get("size")), duree_txt=_duree(int(60 * vs._duree_mi(f.get("mediaInfo") or {}))),
              tel={"type": "movie", "id": t["id"]})]
    for v in V:
        x = _voisine(v, v["fichier"], (t.get("originalLanguage") or {}).get("name") or "")
        L.append(dict(image=x["image"], son=x["son"], langues=x["langues"], edition=x["edition"], id=v["id"], nom=nom_version(v["version"]), taille_txt=_go(x["taille"]), duree_txt=_duree(x["duree_s"]),
                      tel={"type": "mv", "id": int(tmdb) * 100 + int(v["n"])}))
    for x in L:
        x["edition"] = x["edition"] or "Version cinéma"
    poss = None
    if not (enfants or (mod("foyer") and mod("foyer").enfant(profil))):      # v102-qualite : comparaison, regroupement, « Conseillée » ; le choix manuel passe avant (profil Enfants : rien de technique)
        try:
            import v102_versions
            poss = v102_versions.possedees(t, f, f.get("path"), "radarr", V, L, [x["id"] for x in g.pour(tmdb)], id_ if pq == "choix" else None)
        except Exception as x:
            CTX.get("log", print)("versions_ici : possedees %s" % type(x).__name__)
    return dict(base, present=True, versions=L, lue=id_, pourquoi=pq, profil=nom_profil(profil), annulable=annulable(profil, "movie", tmdb), **({"possedees": poss} if poss else {}))


def nom_profil(pid):
    f = mod("foyer")
    try:
        return (f.trouver(pid) or {}).get("nom") or pid.capitalize()
    except Exception:
        return pid.capitalize()


def annulable(profil, genre, tmdb):
    x = (_lire().get(profil) or {}).get("%s:%d" % (genre, tmdb))
    return isinstance(x, dict) and isinstance(x.get("avant"), dict)


def _commun(L):
    """Valeurs d'une saison -> « 480p » ou « 480p (34 épisodes), 1080p (2) » : le plus fréquent d'abord, deux au plus."""
    n = {}
    for x in L:
        if x:
            n[x] = n.get(x, 0) + 1
    r = sorted(n.items(), key=lambda x: -x[1])
    return r[0][0] if len(r) == 1 else " ; ".join("%s (%d épisode%s)" % (a, b, "s" if b > 1 else "") for a, b in r[:2])


def vue_serie(tmdb, saison=None, enfants=False):
    t = titre_arr("tv", tmdb)
    base = {"ok": True, "type": "tv", "tmdb": tmdb}
    if not t or not (t.get("statistics") or {}).get("episodeFileCount"):
        return dict(base, present=False, versions=[])
    V = voisins("tv", tmdb, t)
    saisons = sorted({s for v in V for s, _ in v["episodes"]})
    if not saisons:
        return dict(base, present=True, saisons=[], versions=[])
    s = saison if saison in saisons else saisons[0]
    eps, fic = mod("options").episodes_sonarr(t["id"])
    E = {x["episodeNumber"]: x for x in eps if x.get("seasonNumber") == s}
    P = {n: fic[x["episodeFileId"]] for n, x in E.items() if x.get("episodeFileId") in fic}
    vs, sr = mod("versions"), mod("serie")
    c = {"genre": "tv", "tmdb": tmdb, "duree": t.get("runtime") or 0, "orig": vs.lang_orig(t), "genres": t.get("genres") or [], "chemin": t.get("path") or ""}
    langue = (t.get("originalLanguage") or {}).get("name") or ""
    tous = sorted(set(P) | {e for v in V for s_, e in v["episodes"] if s_ == s})
    profil = personne(enfants)
    C = lire_choix(profil, "tv", tmdb)
    ret = {e: _retenue("tv", t, profil, V, C, s, e, e in P) for e in tous}
    fiches = {e: _principale(f, c, t) for e, f in P.items()}

    def ligne(vid, nom, L, tailles, F, tel):
        manque = [e for e in tous if e not in L]
        return {"id": vid, "nom": nom, "episodes": L, "taille_txt": _go(sum(tailles.values())), "tailles": {e: _go(x) for e, x in tailles.items()}, "tel": tel, "manque": manque,
                "manque_txt": sr.plages(manque) if manque else "", "edition": "", **{k: _commun([f[k] for f in F]) for k in ("image", "son", "langues")}}
    L = []
    if P:
        L.append(ligne(PRINCIPALE, "Version principale", sorted(P), {e: f.get("size") or 0 for e, f in P.items()}, list(fiches.values()), {e: {"type": "ep", "id": E[e]["id"]} for e in P}))
        L[0]["par_episode"] = {e: {k: f[k] for k in ("image", "son", "langues")} for e, f in fiches.items()} if any(len({f[k] for f in fiches.values()}) > 1 for k in ("image", "son", "langues")) else {}
    for v in V:
        la = sorted(e for s_, e in v["episodes"] if s_ == s)
        if not la:
            continue
        tl = {}
        for e in la:
            try:
                tl[e] = os.path.getsize(mod("mobile").chemin_sur(v["episodes"][(s, e)]))
            except Exception:
                tl[e] = 0
        x = _voisine(v, v["episodes"][(s, la[0])], langue)      # un fichier mesuré par saison : le premier
        L.append(dict(ligne(v["id"], nom_version(v["version"]), la, tl, [x], {e: {"type": "ev", "id": E[e]["id"] * 100 + v["n"]} for e in la if e in E}), par_episode={}))
    lues = {ret[e][0] for e in tous}
    return dict(base, present=True, saisons=saisons, saison=s, versions=L, lues={e: r[0] for e, r in ret.items()}, lue=lues.pop() if len(lues) == 1 else "",
                choix_saison=C["saisons"].get(str(s)) or "", pourquoi="choix" if any(r[1] == "choix" for r in ret.values()) else "regle" if any(r[1] == "regle" for r in ret.values()) else "defaut",
                titres={e: x.get("title") or "" for e, x in E.items() if e in tous}, profil=nom_profil(profil), annulable=annulable(profil, "tv", tmdb))


# ---------------------------------------------------------------- routes
def _entier(v, bas, haut):
    s = str(v if v is not None and not isinstance(v, bool) else "")
    return int(s) if re.fullmatch(r"\d{1,9}", s) and bas <= int(s) <= haut else None


def poser(c, enfants=False):
    """Corps du POST -> réponse. Le choix n'est écrit que si le fichier existe (et, au profil Enfants, si le titre lui est permis)."""
    genre, tmdb = c.get("type"), _entier(c.get("tmdb"), 1, 999999999)
    if genre not in ("movie", "tv") or not tmdb:
        return {"ok": False, "message": "Cette demande n'a pas été comprise."}
    profil, f = personne(enfants), mod("foyer")
    if enfants or (f and f.enfant(profil)):
        fe = mod("filtre_enfants")
        if not fe or fe.refuse(genre, tmdb):
            return {"ok": False, "refuse": True, "message": "Ce titre n'est pas dans le profil Enfants."}
    s, e = _entier(c.get("s"), 0, 999), _entier(c.get("e"), 1, 9999)
    vue = lambda: vue_film(tmdb, enfants) if genre == "movie" else vue_serie(tmdb, s, enfants)
    if c.get("annuler") is True:
        ok = enregistrer(profil, genre, tmdb, "", "", annuler=True)
        return {"ok": ok, "message": "Choix annulé : comme avant." if ok else "Rien à annuler.", "vue": vue()}
    vid, portee = str(c.get("id") or "")[:40], "film" if genre == "movie" else c.get("portee")
    if portee not in ("film", "saison", "episode") or not RX_ID.match(vid) or (genre == "tv" and (s is None or (portee == "episode" and not e))):
        return {"ok": False, "message": "Cette demande n'a pas été comprise."}
    v = vue()
    x = next((x for x in v["versions"] if x["id"] == vid), None)
    if not x or (portee == "episode" and e not in x["episodes"]) or (genre == "tv" and v.get("saison") != s):
        return {"ok": False, "message": "Cette version n'est plus sur le disque.", "vue": v}
    enregistrer(profil, genre, tmdb, portee, vid, s, e)
    quoi = "" if portee == "film" else " pour l'épisode %d" % e if portee == "episode" else " pour la saison %d" % s
    m = "%s : c'est retenu%s." % (x["nom"], quoi)
    if portee == "saison" and x["manque"]:
        m += " %s : autre version, celle-ci n'existe pas." % ("Épisode " + x["manque_txt"] if len(x["manque"]) == 1 else "Épisodes " + x["manque_txt"])
    return {"ok": True, "message": m, "vue": vue()}


def route(h, meth, chemin):
    if chemin != "/w/versions-ici":
        return False
    if not h.exiger_web():
        return True
    enfants = h.profil_impose() == "enfants"
    try:
        if meth == "GET":
            q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).items()}
            tmdb = _entier(q.get("tmdb"), 1, 999999999)
            if q.get("type") not in ("movie", "tv") or not tmdb:
                h.envoyer(400, {"ok": False, "message": "type=movie|tv&tmdb=<identifiant>"})
            else:
                h.envoyer(200, vue_film(tmdb, enfants) if q["type"] == "movie" else vue_serie(tmdb, _entier(q.get("saison"), 0, 999), enfants))
        elif meth == "POST":
            if not mod("tv").csrf_ok(h):
                h.envoyer(403, {"ok": False, "message": "requête refusée"})
            elif h.headers.get("X-Essai-Navigateur") == "1":
                h.envoyer(200, {"ok": False, "essai": True, "message": "Essai : rien n'est retenu."})
            else:
                h.envoyer(200, poser(h.corps_json() or {}, enfants))
        else:
            h.envoyer(405, {"ok": False})
    except Exception as x:
        if type(x).__name__ == "CorpsInvalide":
            raise
        CTX.get("log", print)("versions_ici : %s" % type(x).__name__)
        h.envoyer(502, {"ok": False, "message": "La médiathèque ne répond pas pour l'instant."})
    return True
