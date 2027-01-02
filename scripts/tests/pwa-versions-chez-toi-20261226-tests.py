#!/usr/bin/env python3
"""Lot Versions (26/12/2026) : « Tes versions », choisir entre les fichiers DÉJÀ PRÉSENTS chez soi (versions_ici.py, versions_ici.js).
Essai HORS LIGNE : dossiers et fichiers fabriqués dans un dossier temporaire, Radarr, Sonarr, sonde et box remplacés par des doublures ;
aucune requête, aucun ordre à la télé, aucun fichier de la médiathèque lu ni touché.
Usage : python3 -I pwa-versions-chez-toi-20261226-tests.py [DOSSIER_APP]   (ou --app DOSSIER_APP)"""
import importlib, json, os, re, shutil, sys, tempfile, threading, types

A = [a for a in sys.argv[1:] if a != "--app"]
APP = os.path.abspath(A[0] if A else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
D = tempfile.mkdtemp(prefix="pwa-versions-ici-")
os.environ.update(DEMANDES_ETAT=D + "/etat.db", VERSIONS_GARDEES=D + "/gardees.json", PISTES_AUDIO=D + "/pistes.json", DEMANDES_SECRET="essai", MOBILE_DATA=D + "/mobile",
                  BOX_ABSENTE=D + "/absente", BOX_REVEIL=D + "/reveil", EQUIPES=D + "/equipes.json")
sys.path.insert(0, APP)
sys.dont_write_bytecode = True
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:500]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire_app(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


def poser(ch, taille):
    os.makedirs(os.path.dirname(ch), exist_ok=True)
    with open(ch, "wb") as f:
        f.truncate(taille)


try:
    FILMS, SERIES = D + "/movies/", D + "/series/"
    IMAX = "Essai (2021) {tmdb-100} - Version IMAX/Essai (2021) {tmdb-100} {edition-IMAX} [WEBDL-2160p][DTS-HD MA 5.1][x265].mkv"
    VF1 = "Thor (2017) {tmdb-200} - Version VF/Thor (2017) {tmdb-200} [WEBDL-1080p][AC3 5.1][x264].mkv"
    poser(FILMS + IMAX, 92_600_000_000)
    poser(FILMS + VF1, 12_900_000_000)
    with open(D + "/gardees.json", "w") as f:
        json.dump({"films": {"100": [{"id": "100-imax", "version": "IMAX", "fichier": "/data/library/movies/" + IMAX, "radarr_id": 1}, ],
                             "200": [{"id": "200-vf", "version": "VF", "fichier": "/data/library/movies/" + VF1, "radarr_id": 2}],
                             "300": [{"id": "300-imax", "version": "IMAX", "fichier": "/data/library/movies/Parti - Version IMAX/Parti.mkv", "radarr_id": 3}]}}, f)
    for e in (1, 2, 3, 5):
        poser(SERIES + "Ninja/Season 01/Ninja - S01E%02d [DVD].mkv" % e, 1_100_000_000)
    for e in (1, 2, 3):
        poser(SERIES + "Ninja - Version VF/Season 01/Ninja - S01E%02d - Titre.mkv" % e, 200_000_000)
    poser(SERIES + "Ninja - Version VF/Season 01/Ninja - S01E01 - Titre.nfo", 10)
    poser(SERIES + "Ninja Z/Season 01/Ninja Z - S01E01.mkv", 10)            # autre série : jamais prise pour une version
    poser(SERIES + "Seule/Season 01/Seule - S01E01.mkv", 10)

    ENV = types.SimpleNamespace(qui=None)
    PR = {"parent": False, "camille": False, "enfants": True}
    sys.modules["foyer"] = types.SimpleNamespace(COURANT=types.SimpleNamespace(), qui=lambda: ENV.qui, connu=lambda p: p in PR, enfant=lambda p: PR.get(p, p == "enfants"), trouver=lambda p: {"id": p, "nom": p.capitalize()} if p in PR else None)
    mi = lambda **k: dict({"resolution": "3840x2160", "videoDynamicRangeType": "HDR10", "videoCodec": "x265", "audioCodec": "TrueHD Atmos", "audioChannels": 7.1, "audioLanguages": "fre/eng", "runTime": "2:10:00"}, **k)
    film = lambda i, tm, og="English", **k: {"id": i, "tmdbId": tm, "title": "Film %d" % tm, "year": 2020, "hasFile": True, "runtime": 130, "genres": ["Action"], "originalLanguage": {"name": og}, "path": "/data/trident/films/F%d" % tm,
                                       "movieFile": {"id": i, "size": 60_100_000_000, "path": "/data/trident/films/F%d/F%d [Remux-2160p].mkv" % (tm, tm), "relativePath": "F%d [Remux-2160p].mkv" % tm, "mediaInfo": mi(**k)}}
    TITRES = {"movie": [film(1, 100), film(2, 200, audioLanguages="eng"), film(3, 300), film(4, 400), {"id": 5, "tmdbId": 500, "title": "Pas là", "hasFile": False}, film(6, 600)],
              "tv": [{"id": 9, "tmdbId": 900, "title": "Ninja", "path": "/data/trident/series/Ninja", "genres": ["Animation"], "originalLanguage": {"name": "Japanese"}, "runtime": 23, "statistics": {"episodeFileCount": 4}},
                     {"id": 8, "tmdbId": 800, "title": "Seule", "path": "/data/trident/series/Seule", "genres": [], "originalLanguage": {"name": "English"}, "statistics": {"episodeFileCount": 1}}]}
    EPS = [{"id": 1000 + e, "seriesId": 9, "seasonNumber": 1, "episodeNumber": e, "title": "Titre %d" % e, "episodeFileId": 50 + e if e != 4 else 0, "runtime": 23} for e in range(1, 6)]
    FIC = {50 + e: {"id": 50 + e, "size": 1_100_000_000, "path": "/data/trident/series/Ninja/Season 01/Ninja - S01E%02d [DVD].mkv" % e, "relativePath": "Season 01/Ninja - S01E%02d [DVD].mkv" % e,
                    "quality": {"quality": {"source": "dvd", "resolution": 480}}, "mediaInfo": mi(resolution="704x480", videoDynamicRangeType="", videoCodec="x264", audioCodec="FLAC", audioChannels=2.0, audioLanguages="jpn/eng", runTime="23:20")} for e in (1, 2, 3, 5)}

    def arr(genre, ch, *a):
        if ch.startswith("episode/"):
            return next((x for x in EPS if x["id"] == int(ch.split("/")[1])), None)
        if ch.startswith("series/"):
            return next(x for x in TITRES["tv"] if x["id"] == int(ch.split("/")[1]))
        if ch.startswith("movie/"):
            return next(x for x in TITRES["movie"] if x["id"] == int(ch.split("/")[1]))
        if ch.startswith("episodefile/"):
            return FIC[int(ch.split("/")[1])]
        return []
    dispo = types.SimpleNamespace(titres_arr=lambda g: TITRES[g])
    import filtre_enfants as FE, gardees, mobile, options, portail, regarder, serie, son_lib, tv, versions, versions_ici as VI, versions_lib, vlc
    RAC = (FILMS, SERIES)
    mobile.RACINES = RAC
    mobile.TRADUCTION = (("/data/library/movies/", FILMS), ("/data/trident/series/", SERIES))
    VI.RACINES = (("/data/trident/series/", SERIES),)
    CTX = {"log": lambda m: None, "arr": arr, "Erreur": RuntimeError, "dispo": dispo, "journaliser": lambda *a: None}
    VI.init(CTX)
    for m in (versions, mobile, tv, options):
        m.CTX.update(CTX)
    vlc.journal = lambda *a, **k: None
    options.episodes_sonarr = lambda sid: (EPS, FIC) if sid == 9 else ([{"id": 1, "seasonNumber": 1, "episodeNumber": 1, "episodeFileId": 1}], {1: {"path": "x"}})
    SONDES = []

    def flux(ch, corps=None, delai=0):
        SONDES.append(corps["chemin"])
        vf = "Version VF" in corps["chemin"]
        fr = corps["langue"] == "French"
        det = {"video": "vp9 1920x1080" if "Ninja" in corps["chemin"] else "hevc 3840x2160 HDR", "duree_s": 1380, "dv_profil": None,
               "choix": "français" if fr and vf else "VO (%s)" % corps["langue"] if not vf else "piste par défaut", "audio_langue": "fre" if vf and "Thor" in corps["chemin"] else "eng" if not vf else None}
        return 200, "", json.dumps({"ok": True, "details": det}).encode()
    mobile.appel_flux = flux

    class H:
        command = "GET"

        def __init__(s, chemin="/", enfant=False, corps=None, entetes=None):
            s.path, s.enf, s.corps, s.rep = chemin, enfant, corps, None
            s.headers = {"X-Requested-With": "demandes", "Content-Type": "application/json", **(entetes or {})}

        profil_impose = lambda s: "enfants" if s.enf else None
        exiger_web = origine_ok = lambda s: True
        corps_json = lambda s: s.corps

        def envoyer(s, code, corps, *a):
            s.rep = (code, json.loads(json.dumps(FE.filtrer(s, corps))))

    def get(q, enfant=False):
        h = H("/w/versions-ici?" + q, enfant)
        FE.garde(h, "/w/versions-ici") or VI.route(h, "GET", "/w/versions-ici")
        return h.rep[1]

    def post(c, enfant=False, **e):
        h = H("/w/versions-ici", enfant, c, e.get("entetes"))
        VI.route(h, "POST", "/w/versions-ici")
        return h.rep[1]
    REFUS = {("movie", 100)}
    FE.refuse = lambda g, t, *n: (g, t) in REFUS

    print("films")
    r = get("type=movie&tmdb=100")
    v = {x["id"]: x for x in r["versions"]}
    verifier("deux fichiers : deux versions, la principale lue par défaut", set(v) == {"principale", "100-imax"} and r["lue"] == "principale" and r["pourquoi"] == "defaut" and not r["annulable"], r)
    verifier("chaque carte dit image, son, langues, édition et taille", all(all(x.get(k) for k in ("image", "son", "langues", "edition", "taille_txt")) for x in v.values()), v)
    verifier("valeurs justes", v["100-imax"]["edition"] == "IMAX" and v["100-imax"]["taille_txt"] == "92,6 Go" and v["principale"]["taille_txt"] == "60,1 Go" and v["principale"]["image"].startswith("4K") and v["principale"]["langues"].startswith("VF + VO"), v)
    verifier("aucun chemin de fichier n'est envoyé à la page", "/data/" not in json.dumps(r) and D not in json.dumps(r) and ".mkv" not in json.dumps(r))
    verifier("une seule version : dit, sans carte", get("type=movie&tmdb=400") == {"ok": True, "type": "movie", "tmdb": 400, "present": True, "versions": []})
    verifier("version notée mais fichier parti : une seule version", get("type=movie&tmdb=300")["versions"] == [])
    verifier("titre pas chez soi : rien", get("type=movie&tmdb=500")["present"] is False and get("type=movie&tmdb=77")["present"] is False)
    r = post({"type": "movie", "tmdb": 100, "id": "100-imax"})
    verifier("choix retenu, nouvel état rendu, annulable", r["ok"] and r["vue"]["lue"] == "100-imax" and r["vue"]["pourquoi"] == "choix" and r["vue"]["annulable"], r)
    verifier("la TV et le téléphone lisent ce choix", VI.a_lire("movie", 100)["id"] == "100-imax")
    ENV.qui = "camille"
    verifier("un autre profil garde le sien", get("type=movie&tmdb=100")["lue"] == "principale" and VI.a_lire("movie", 100)["id"] == "principale")
    ENV.qui = None
    post({"type": "movie", "tmdb": 100, "id": "100-imax"})
    r = post({"type": "movie", "tmdb": 100, "annuler": True})
    verifier("annuler : comme avant (même après deux touchers sur la même carte)", r["ok"] and r["vue"]["lue"] == "principale" and not r["vue"]["annulable"], r)
    verifier("annuler deux fois : rien à annuler", post({"type": "movie", "tmdb": 100, "annuler": True})["ok"] is False)
    verifier("langue : la VF reste en second pour un adulte (VO prévue)", get("type=movie&tmdb=200")["lue"] == "principale")
    r = get("type=movie&tmdb=200", True)
    verifier("Enfants : la version française d'abord, sans rien toucher", r["lue"] == "200-vf" and r["pourquoi"] == "regle", r)
    r = post({"type": "movie", "tmdb": 200, "id": "principale"}, True)
    verifier("Enfants : son choix l'emporte, rangé dans son profil", r["ok"] and VI.a_lire("movie", 200, enfants=True)["id"] == "principale" and [p for p, x in VI._lire().items() if "movie:200" in x] == ["enfants"], VI._lire())
    verifier("Enfants : titre refusé, ni lu ni écrit", get("type=movie&tmdb=100", True).get("refuse") is True and post({"type": "movie", "tmdb": 100, "id": "100-imax"}, True).get("refuse") is True and "movie:100" not in VI._lire()["enfants"])
    ENV.qui = "parent"
    verifier("Enfants imposé : l'en-tête d'un autre profil ne sert à rien", VI.personne(True) == "enfants")
    ENV.qui = None

    print("séries")
    r = get("type=tv&tmdb=900&saison=1")
    v = {x["id"]: x for x in r["versions"]}
    verifier("dossier voisin « - Version VF » reconnu, saison dite", set(v) == {"principale", "900-vf"} and r["saisons"] == [1] and v["900-vf"]["episodes"] == [1, 2, 3], r)
    verifier("les épisodes sans cette version sont nommés", v["900-vf"]["manque"] == [5] and v["900-vf"]["manque_txt"] == "5" and v["principale"]["manque"] == [], v)
    verifier("image, son, langues, taille de la saison et de l'épisode", v["principale"]["image"].startswith("480p") and v["principale"]["langues"] == "Japonais, anglais" and v["900-vf"]["image"] == "1080p" and v["900-vf"]["langues"] == "VF"
             and v["900-vf"]["taille_txt"] == "600 Mo" and v["900-vf"]["tailles"]["1"] == "200 Mo" and v["principale"]["taille_txt"] == "4,4 Go", v)
    verifier("ce que le fichier ne dit pas n'est pas inventé (son)", v["900-vf"]["son"] == "", v["900-vf"]["son"])
    verifier("un seul fichier mesuré par saison", len({x for x in SONDES if "Ninja" in x}) == 1)
    verifier("série à une seule version : dit simplement", get("type=tv&tmdb=800")["saisons"] == [] and get("type=tv&tmdb=800")["present"] is True)
    r = post({"type": "tv", "tmdb": 900, "id": "900-vf", "portee": "saison", "s": 1})
    verifier("toute la saison : retenue, l'épisode sans cette version garde l'autre", r["ok"] and r["vue"]["lues"] == {"1": "900-vf", "2": "900-vf", "3": "900-vf", "5": "principale"} and r["vue"]["choix_saison"] == "900-vf" and "Épisode 5" in r["message"], r)
    r = post({"type": "tv", "tmdb": 900, "id": "principale", "portee": "episode", "s": 1, "e": 2})
    verifier("cet épisode : lui seul change", r["ok"] and r["vue"]["lues"] == {"1": "900-vf", "2": "principale", "3": "900-vf", "5": "principale"}, r)
    r = post({"type": "tv", "tmdb": 900, "annuler": True, "s": 1})
    verifier("annuler : la saison redevient entière", r["vue"]["lues"]["2"] == "900-vf", r)
    verifier("version absente de l'épisode : refusée", post({"type": "tv", "tmdb": 900, "id": "900-vf", "portee": "episode", "s": 1, "e": 5})["ok"] is False)
    os.rename(SERIES + "Ninja - Version VF", SERIES + "Ailleurs")
    VI._VOISINS.clear()
    verifier("dossier retiré : le choix est ignoré, la principale est lue", VI.a_lire("tv", 900, 1, 1) is None and get("type=tv&tmdb=900")["versions"] == [])
    os.rename(SERIES + "Ailleurs", SERIES + "Ninja - Version VF")
    VI._VOISINS.clear()

    print("fichier des choix")
    F = VI.FICHIER
    avant = open(F).read()
    for c in ({}, {"type": "movie", "tmdb": "../x", "id": "principale"}, {"type": "movie", "tmdb": 100, "id": "/etc/passwd"}, {"type": "movie", "tmdb": 100, "id": "200-vf"}, {"type": "tv", "tmdb": 900, "id": "900-vf", "portee": "tout", "s": 1},
              {"type": "tv", "tmdb": 900, "id": "900-vf", "portee": "episode", "s": 1}, {"type": "tv", "tmdb": 900, "id": "900-vf", "portee": "saison", "s": True}, {"type": "arte", "tmdb": 1}, {"type": "movie", "tmdb": 400, "id": "400-x"}):
        verifier("refusé sans écrire : %s" % json.dumps(c), post(c)["ok"] is False and open(F).read() == avant)
    verifier("en-tête d'essai : rien n'est écrit", post({"type": "movie", "tmdb": 100, "id": "100-imax"}, entetes={"X-Essai-Navigateur": "1"})["ok"] is False and open(F).read() == avant)
    h = H("/w/versions-ici", False, {"type": "movie", "tmdb": 100, "id": "100-imax"}, {"X-Requested-With": ""})
    VI.route(h, "POST", "/w/versions-ici")
    verifier("requête d'un autre site : 403", h.rep[0] == 403 and open(F).read() == avant)
    T = [threading.Thread(target=VI.enregistrer, args=("parent", "movie", 5000 + i, "film", "principale")) for i in range(VI.MAX_TITRES + 20)]
    [t.start() for t in T], [t.join() for t in T]
    d = json.load(open(F))
    verifier("écritures simultanées : fichier entier, borné à %d titres par profil, autres profils intacts" % VI.MAX_TITRES, len(d["profils"]["parent"]) == VI.MAX_TITRES and "enfants" in d["profils"] and not os.path.exists(F + ".tmp"), len(d["profils"]["parent"]))
    for e in range(1, VI.MAX_EPISODES + 30):
        VI.enregistrer("camille", "tv", 900, "episode", "principale", 1, e)
    verifier("épisodes bornés à %d par série" % VI.MAX_EPISODES, len(VI.lire_choix("camille", "tv", 900)["episodes"]) == VI.MAX_EPISODES)
    open(F, "w").write("{abîmé" + "x" * 80)
    verifier("fichier abîmé : lecture normale, mis de côté au prochain choix", get("type=movie&tmdb=100")["lue"] == "principale" and post({"type": "movie", "tmdb": 100, "id": "100-imax"})["ok"] and os.path.exists(F + ".abime"))
    open(F, "w").write(json.dumps({"profils": {"parent": {"movie:100": {"film": "/etc/passwd"}, "tv:900": ["x"]}}}))
    verifier("contenu inattendu : ignoré", get("type=movie&tmdb=100")["lue"] == "principale" and get("type=tv&tmdb=900")["lue"] == "principale")

    print("télé (doublure : rien n'est envoyé)")
    B = "smb://10.0.0.1/"
    K = {"VideoLibrary.GetMovies": {"movies": [{"movieid": 1, "title": "F100", "uniqueid": {"tmdb": "100"}, "file": B + "trident/films/F100/F100 [Remux-2160p].mkv"}, {"movieid": 4, "title": "F400", "uniqueid": {"tmdb": "400"}, "file": B + "trident/films/F400/a.mkv"}]},
         "VideoLibrary.GetTVShows": {"tvshows": [{"tvshowid": 7, "title": "Ninja", "uniqueid": {"tmdb": "900"}, "file": B + "trident/series/Ninja - Version VF/"}, {"tvshowid": 6, "title": "Ninja", "uniqueid": {"tmdb": "900"}, "file": B + "trident/series/Ninja/"}]}}
    KE = {7: [{"episodeid": 71, "episode": 1, "file": B + "trident/series/Ninja - Version VF/Season 01/Ninja - S01E01 - Titre.mkv"}], 6: [{"episodeid": 61, "episode": 1, "file": B + "trident/series/Ninja/Season 01/Ninja - S01E01 [DVD].mkv"}]}
    ENVOIS, TOUS = [], []

    def rpc(m, p=None, delai=4):
        if m not in tv.LECTURE_SEULE:
            ENVOIS.append((m, p))
            TOUS.append((m, p))
        return {"episodes": KE.get((p or {}).get("tvshowid"), [])} if m == "VideoLibrary.GetEpisodes" else K.get(m, {})
    tv.rpc, tv.lecteur, tv.profil_kodi = rpc, lambda: (None, None), lambda: "Parent"

    def lire(*a, **k):
        tv._DERNIER["t"] = 0
        ENVOIS.clear()
        r = tv.lire(*a, **k)
        return r, (ENVOIS[-1][1]["item"] if ENVOIS else None)
    r, i = lire("movie", 100)
    verifier("film sans choix : la fiche Kodi de la principale, comme avant", i == {"movieid": 1}, (r, i))
    r, i = lire("movie", 100, version="100-imax")
    verifier("version hors de la bibliothèque Kodi : lue par son chemin, dans le BON partage (principale sur le Trident)", i == {"file": B + "media/movies/" + IMAX}, (r, i))
    VI.enregistrer("parent", "movie", 100, "film", "100-imax")
    verifier("choix retenu : « Lire sur la TV » sans rien préciser le suit", lire("movie", 100)[1] == {"file": B + "media/movies/" + IMAX})
    verifier("la principale demandée exprès l'emporte sur le choix", lire("movie", 100, version="principale")[1] == {"movieid": 1})
    r, i = lire("movie", 200, version="principale")
    verifier("principale absente de Kodi : son fichier, jamais une source d'ailleurs", i == {"file": B + "trident/films/F200/F200 [Remux-2160p].mkv"}, (r, i))
    verifier("film à une seule version : rien ne change", lire("movie", 400)[1] == {"movieid": 4})
    verifier("épisode : la principale, même si Kodi connaît d'abord le dossier voisin", lire("tv", 900, 1, 1)[1] == {"episodeid": 61} and tv.episode_kodi(900, 1, 1)[0]["episodeid"] == 61)
    verifier("épisode : la version voulue par sa fiche Kodi", lire("tv", 900, 1, 1, version="900-vf")[1] == {"episodeid": 71})
    verifier("épisode : sinon par son chemin", lire("tv", 900, 1, 2, version="900-vf")[1] == {"file": B + "trident/series/Ninja - Version VF/Season 01/Ninja - S01E02 - Titre.mkv"})
    verifier("épisode : la principale sans fiche Kodi, par son chemin aussi", lire("tv", 900, 1, 2, version="principale")[1] == {"file": B + "trident/series/Ninja/Season 01/Ninja - S01E02 [DVD].mkv"})
    r, i = lire("tv", 900, 1, 5, version="900-vf")
    verifier("version absente de l'épisode : refus clair, rien n'est envoyé", not r["ok"] and i is None, (r, i))
    sauve, VI.a_lire = VI.a_lire, lambda *a, **k: 1 / 0
    r, i = lire("tv", 900, 1, 1, version="900-vf")
    verifier("panne : jamais une autre version à la place de celle demandée", not r["ok"] and i is None)
    verifier("panne sans choix demandé : la lecture d'avant marche", lire("tv", 900, 1, 1)[1] == {"episodeid": 61})
    VI.a_lire = sauve
    verifier("aucun des essais n'est passé par le lecteur de streaming", all("plugin://" not in json.dumps(e) for e in TOUS) and len(TOUS) > 8)

    print("téléphone")
    VI.enregistrer("parent", "tv", 900, "saison", "900-vf", 1)
    g, n, r = mobile.resoudre_choisi(H(), "ep", 1001)
    verifier("épisode : le fichier retenu", (g, n) == ("ev", 100100) and r["chemin"].endswith("Version VF/Season 01/Ninja - S01E01 - Titre.mkv") and r["taille"] == 200_000_000, r)
    verifier("jeton de cette version signé et relu", mobile.lire_jeton(mobile.jeton("ev", n)) == ("ev", n))
    verifier("épisode sans cette version : la principale", mobile.resoudre_choisi(H(), "ep", 1005)[0] == "ep")
    g, n, r = mobile.resoudre_choisi(H(), "movie", 1)
    verifier("film : le fichier retenu", (g, n) == ("mv", 10000) and r["chemin"].endswith("[x265].mkv"), (g, n, r))
    d = mobile.info(H(), "movie", 1)
    verifier("fiche du téléphone : l'identifiant du film ne change pas, le lien mène au fichier retenu", (d["genre"], d["id"]) == ("movie", 1) and mobile.lire_jeton(d["original"]["lien"].split("/")[4]) == ("mv", 10000), d)
    try:
        mobile._resoudre("ev", 100105)
        refus = False
    except mobile.Refus:
        refus = True
    verifier("rang de version inconnu : refusé", refus)
    try:
        mobile.verifie_profil(H(enfant=True), {"genre": "ev", "tmdb": 0})
        refus = False
    except mobile.Refus:
        refus = True
    verifier("Enfants : contrôlé aussi pour ces fichiers", refus)

    print("page")
    js, sv, pg = lire_app("versions_ici.js"), lire_app("serveur.py"), lire_app("page.html")
    py = lire_app("versions_ici.py")
    verifier("périmètre : aucune route de recherche ou de prise appelée", set(re.findall(r'["`](/(?:w|a|api)/[a-z-]+(?:/[a-z-]+)*)', js)) == {"/w/versions-ici"} and not re.search(r"chercher\(|prendre\(|prowlarr|indexeur|chercher_|lister\(", py + js), re.findall(r'["`](/w/[^"`?]*)', js))
    verifier("aucun fichier média écrit, renommé ou supprimé", not re.search(r"os\.(remove|unlink|rmdir|rename|link|symlink)|shutil", py) and py.count("os.replace(") == 2)
    verifier("branché : GET et POST, avant l'ancienne feuille, après la garde Enfants", sv.index("filtre_enfants.garde(self, chemin)") < sv.index('versions_ici.route(self, "GET"') < sv.index('regarder.route(self, "GET"') and 'versions_ici.route(self, "POST"' in sv and 'STATIQUES["/versions_ici.js"]' in sv)
    verifier("« Une seule version » : réécrit seulement si le texte change (sinon la fiche n'est jamais au repos)", "if(u.textContent!==tx)u.textContent=tx" in js and js.count("u.textContent=") == 1)
    verifier("chargé une fois, après serie.js", pg.count('src="/versions_ici.js') == 1 and pg.index("/serie.js") < pg.index("/versions_ici.js"))
    verifier("aucun émoji, cibles de 44 px, icônes du sprite", not re.search("[\U0001F300-\U0001FAFF\u2600-\u27BF]", js + py) and js.count("min-height:44px") >= 5 and all('id="i-%s"' % i in pg for i in re.findall(r'IC\("([a-z-]+)"', js)))
    verifier("un seul endroit : l'ancienne seconde entrée n'est plus servie", '"versions_ici" not in sys.modules' in lire_app("options.py"))
    verifier("la télécommande transmet la version d'un épisode", "if(o.version)corps.version=o.version;" in lire_app("tv.js"))
finally:
    shutil.rmtree(D, ignore_errors=True)
print("versions chez toi : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
