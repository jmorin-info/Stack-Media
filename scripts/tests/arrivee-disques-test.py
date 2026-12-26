#!/usr/bin/env python3
"""arrivee-disques-20261225 : essais hors ligne de scripts/arrivee-disques.py dans un bac à sable (dossier temporaire).
Vidéos de quelques secondes fabriquées par ffmpeg (conteneur media-dovi:1, sans réseau), faux Radarr et faux Sonarr locaux qui notent chaque appel,
file de la télé factice. Couvre : film, série, saison entière, doutes, doublons, copie en cours, fichier tronqué ou troué, disque plein, chemins
piégés, interruption à chaque étape, retour exact ; et partout : aucun appel autre qu'un GET, aucun fichier existant touché.
ARRIVEE_ESSAI_BASE=<dossier> : bac à sable ailleurs que /tmp. Usage : python3 -I arrivee-disques-test.py"""
import hashlib, http.server, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, threading, time, urllib.parse
import xml.etree.ElementTree as ET
SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arrivee-disques.py")
T = tempfile.mkdtemp(prefix="arrivee-essai-", dir=os.environ.get("ARRIVEE_ESSAI_BASE"))
os.chmod(T, 0o755)
A, POOL, TF, TS = T + "/pool/arrivee", T + "/pool", T + "/trident/Films", T + "/trident/Séries"
DATA, DON, MOD = T + "/data", T + "/donnees", T + "/modeles"
APPELS, PANNE = [], {"v": False}
ok = ko = 0


def v(nom, c, info=""):
    global ok, ko
    if c:
        ok += 1
    else:
        ko += 1
        print("ÉCHEC", nom, info)


def film(i, tmdb, titre, an, racine="/data/library/movies", fichier=None, minutes=0, dossier=None, **k):
    d = "%s/%s" % (racine, dossier or "%s (%d) {tmdb-%d}" % (titre, an, tmdb))
    f = dict({"id": i, "tmdbId": tmdb, "title": titre, "originalTitle": titre, "year": an, "path": d, "hasFile": bool(fichier), "runtime": minutes,
              "monitored": True, "alternateTitles": []}, **k)
    if fichier:
        f["movieFile"] = {"relativePath": fichier, "path": d + "/" + fichier, "size": 5, "quality": {"quality": {"name": "Bluray-1080p"}}}
    return f


FILMS = [film(1, 101, "Premier Contact", 2016, dossier="Arrival (2016) {tmdb-101}", originalTitle="Arrival", minutes=0),
         film(2, 102, "Thor", 2011, "/data/trident/films", "Thor (2011) {tmdb-102} [Bluray-1080p].mkv"),
         film(3, 103, "Le Long Film", 2001, minutes=120), film(4, 104, "Double", 1999), film(5, 105, "Double", 1999),
         film(6, 106, "Evasion", 2005, dossier="../../dehors"), film(7, 107, "Dune", 2021), film(8, 108, "Heat", 1995), film(9, 109, "Alien", 1979)]
FICHES = [{"tmdbId": 201, "title": "Le Mans 66", "originalTitle": "Ford v Ferrari", "year": 2019, "folder": "Ford v Ferrari (2019) {tmdb-201}", "imdbId": "tt1950186",
           "alternateTitles": [], "runtime": 0}]
SERIES = [{"id": 1, "tvdbId": 301, "tmdbId": 4607, "title": "Lost", "year": 2004, "path": "/data/library/tv/Lost (2004) {tvdb-301}", "seriesType": "standard", "runtime": 0,
           "titleSlug": "lost", "overview": "Des rescapés d'un crash & une île <étrange>.", "network": "ABC", "genres": ["Drama", "Mystery"], "firstAired": "2004-09-22T00:00:00Z",
           "status": "ended", "certification": "TV-14",
           "alternateTitles": [{"title": "Lost : Les Disparus", "seasonNumber": -1}, {"title": "Autre Titre", "seasonNumber": 2}]},
          {"id": 2, "tvdbId": 302, "title": "Kung Fu", "year": 2021, "path": "/data/library/tv/Kung Fu (2021)", "seriesType": "standard", "alternateTitles": []},
          {"id": 3, "tvdbId": 303, "title": "24", "year": 2001, "path": "/data/trident/series/24", "seriesType": "standard", "alternateTitles": []},
          {"id": 4, "tvdbId": 304, "title": "Naruto", "year": 2002, "path": "/data/library/tv/Naruto (2002)", "seriesType": "anime", "alternateTitles": []}]


def eps(sid, saisons, deja=()):
    n, out = 0, []
    for s, nb in saisons:
        for e in range(1, nb + 1):
            n += 1
            out.append({"seriesId": sid, "seasonNumber": s, "episodeNumber": e, "title": "Titre d'épisode %d" % e, "absoluteEpisodeNumber": n, "hasFile": (s, e) in deja,
                        "episodeFileId": 9 if (s, e) in deja else 0, "runtime": 0})
    return out


EPISODES = {1: eps(1, [(0, 2), (1, 4), (2, 3)], {(2, 3)}), 2: eps(2, [(1, 2)]), 3: eps(3, [(1, 24)]), 4: eps(4, [(1, 3)])}


class Faux(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def repondre(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        APPELS.append((self.command, u.path, self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()))
        r = {"/r/movie": lambda: FILMS, "/r/movie/lookup": lambda: FICHES, "/s/series": lambda: SERIES, "/s/episode": lambda: EPISODES[int(q["seriesId"][0])],
             "/s/series/lookup": lambda: SERIES + [{"tvdbId": 999, "title": "Kung Fu (1972)", "year": 1972}],
             "/r/movie/lookup/tmdb": lambda: next((x for x in FICHES if x["tmdbId"] == int(q["tmdbId"][0])), None), "/r/command": dict, "/s/command": dict}.get(u.path)
        r = r() if r and not PANNE["v"] else None
        b = json.dumps(r).encode()
        self.send_response(503 if PANNE["v"] else 404 if r is None else 200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    do_GET = do_POST = do_PUT = do_DELETE = repondre


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Faux)
threading.Thread(target=srv.serve_forever, daemon=True).start()
B = "http://127.0.0.1:%d" % srv.server_port
SEUILS = T + "/seuils.json"


def seuils(pool):
    json.dump({"pool": {"arret_essentiel_go": pool}, "trident": {"arret_go": 0, "alerte_go": 1}}, open(SEUILS, "w"))


def lancer(*args, **env):
    e = bac(**env)
    time.sleep(0.3)
    return subprocess.run([sys.executable, "-I", SCRIPT] + list(args), capture_output=True, text=True, env=e, timeout=300)


def bac(**env):
    return dict(os.environ, **dict(dict(ARRIVEE_POOL=POOL, ARRIVEE_TRIDENT_FILMS=TF, ARRIVEE_TRIDENT_SERIES=TS, ARRIVEE_DOSSIER=A, ARRIVEE_DONNEES=DON, ARRIVEE_DATA=DATA,
             ARRIVEE_RADARR=B + "/r", ARRIVEE_SONARR=B + "/s", ARRIVEE_MONTAGES="0", ARRIVEE_STABLE_S="0.2", MEDIA_SEUILS_ESPACE=SEUILS,
             MEDIA_STACK_RACINE=T + "/sans-secrets"), **env))


def page():
    return json.load(open(DATA + "/fonctions/arrivee.json"))


def passer(**env):
    r = lancer("--appliquer", **env)
    v("passage sans erreur", r.returncode == 0, r.stdout[-800:] + r.stderr[-1500:])
    return page()


def poser(rel, modele="hd.mkv"):
    p = os.path.join(A, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    shutil.copyfile(os.path.join(MOD, modele), p)
    os.utime(p, (1600000000, 1600000000))
    return p


def arbre(racine, dates=True):
    """{chemin: (type, empreinte, mode, propriétaire, date)}"""
    out = {}
    for rac, ds, fs in os.walk(racine):
        for n in ds + fs:
            p = os.path.join(rac, n)
            s = os.lstat(p)
            out[os.path.relpath(p, racine)] = ("d", None, s.st_mode, s.st_uid) if os.path.isdir(p) and not os.path.islink(p) else (
                "l", os.readlink(p)) if os.path.islink(p) else ("f", hashlib.sha256(open(p, "rb").read()).hexdigest(), s.st_mode, s.st_uid, s.st_mtime_ns)
    return out


def neuf():
    """Bac remis à neuf : dossiers vides, un film déjà là sur le Trident."""
    for d in (T + "/pool", T + "/trident", DATA, DON):
        shutil.rmtree(d, ignore_errors=True)
    for d in (A, POOL + "/movies", POOL + "/tv", TF + "/Thor (2011) {tmdb-102}", TS + "/24", DATA + "/fonctions"):
        os.makedirs(d)
    shutil.copyfile(MOD + "/sd.mp4", TF + "/Thor (2011) {tmdb-102}/Thor (2011) {tmdb-102} [Bluray-1080p].mkv")
    seuils(0)
    PANNE["v"] = False


def phrase(p, liste, rel):
    return next((x["phrase"] for x in p[liste] if x["fichier"] == rel), "")


def rangement(p, rel):
    return next((x["chemin"] for x in p["ranges"] if x["fichier"] == rel), "")


def SERIES_TELE():
    """app/series_tele.py de la page, chargé tel quel (aucune écriture à l'import) ; ARRIVEE_ESSAI_APP=<dossier app> pour un autre."""
    p = os.path.join(os.environ.get("ARRIVEE_ESSAI_APP", "/srv/media-stack/config/demandes/app"), "series_tele.py")
    spec = importlib.util.spec_from_file_location("series_tele_essai", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def local(c):
    return c.replace("/data/library", POOL).replace("/data/trident/films", TF).replace("/data/trident/series", TS)


def ffmpeg(sortie, *args):
    subprocess.run(["docker", "run", "--rm", "--network", "none", "-v", MOD + ":/m", "--entrypoint", "ffmpeg", "media-dovi:1", "-v", "error", "-y"] + list(args) +
                   ["/m/" + sortie], check=True, timeout=180)


def essais():
    os.makedirs(MOD)
    open(MOD + "/st.srt", "w").write("1\n00:00:01,000 --> 00:00:02,000\nBonjour\n")
    src = ["-f", "lavfi", "-i", "testsrc2=s=%s:r=24:d=12", "-f", "lavfi", "-i", "anoisesrc=d=12:a=0.1"]
    s = lambda t: [x.replace("%s", t) for x in src]
    ffmpeg("hd.mkv", *s("1920x1080"), "-i", "/m/st.srt", "-map", "0:v", "-map", "1:a", "-map", "1:a", "-map", "2:s", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "ac3",
           "-ac", "6", "-metadata:s:a:0", "language=eng", "-metadata:s:a:1", "language=fre", "-metadata:s:s:0", "language=fre")
    ffmpeg("sd.mp4", *s("720x576"), "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-ac", "2")
    ffmpeg("uhd.mkv", *s("3840x1600"), "-c:v", "libx265", "-preset", "ultrafast", "-x265-params", "log-level=none:pools=none:transfer=smpte2084:colorprim=bt2020:colormatrix=bt2020nc", "-c:a", "eac3", "-ac", "6")
    brut = open(MOD + "/hd.mkv", "rb").read()
    open(MOD + "/tronque.mkv", "wb").write(brut[:len(brut) * 2 // 3])
    trou = bytearray(brut)
    trou[len(trou) // 2:] = bytes(len(trou) - len(trou) // 2)
    open(MOD + "/trou.mkv", "wb").write(trou)
    mp4 = open(MOD + "/sd.mp4", "rb").read()
    open(MOD + "/tronque.mp4", "wb").write(mp4[:len(mp4) // 2])
    open(MOD + "/faux.mkv", "wb").write(b"#EXTM3U\nfile:///etc/passwd\n" * 100)

    # --- dossier vide, dossier absent, simulation sans effet
    neuf()
    v("dossier vide", passer()["compte"] == {"recus": 0, "ranges": 0, "a_preciser": 0, "refuses": 0, "ignores": 0})
    os.rmdir(A)
    v("dossier absent", lancer("--simuler").returncode == 0)
    neuf()
    poser("Arrival (2016).mkv")
    avant = arbre(T)
    r = lancer("--simuler")
    v("simulation : annonce le rangement", "rangerait : Arrival (2016).mkv" in r.stdout, r.stdout + r.stderr)
    v("simulation : rien d'écrit", arbre(T) == avant)

    # --- films
    neuf()
    poser("Arrival (2016).mkv")
    shutil.copy(MOD + "/st.srt", A + "/Arrival (2016).fr.srt")
    poser("Ford v Ferrari (2019)/title_t00.mkv", "uhd.mkv")
    poser("Alien.1979.Remux.1080p.m4v", "sd.mp4")
    empr = hashlib.sha256(open(MOD + "/hd.mkv", "rb").read()).hexdigest()
    p = passer()
    c = rangement(p, "Arrival (2016).mkv")
    v("film connu : nom", c == "/data/library/movies/Arrival (2016) {tmdb-101}/Arrival (2016) {tmdb-101} [Bluray-1080p][AC3 5.1][h264].mkv", c or p)
    st = os.stat(local(c))
    v("film : octets identiques", hashlib.sha256(open(local(c), "rb").read()).hexdigest() == empr)
    v("film : compte media, 664, date gardée", (st.st_uid, st.st_gid, st.st_mode & 0o777, int(st.st_mtime)) == (985, 966, 0o664, 1600000000), st)
    v("dossier : compte media, 775", (os.stat(os.path.dirname(local(c))).st_uid, os.stat(os.path.dirname(local(c))).st_mode & 0o777) == (985, 0o775))
    v("sous-titres suivis", os.path.isfile(local(c)[:-4] + ".fr.srt"))
    v("film connu : pas de NFO ajouté", not os.path.exists(local(c)[:-4] + ".nfo"))
    m = next(x for x in p["ranges"] if x["chemin"] == c)["mesure"]
    v("mesure lisible", m["image"] == "1920 x 1080" and m["son"] == ["AC3 5.1 (anglais)", "AC3 5.1 (français)"] and m["sous_titres"] == ["fre"], m)
    c2 = rangement(p, "Ford v Ferrari (2019)/title_t00.mkv")
    v("film inconnu de Radarr : fiche exacte, 4K HDR", c2.endswith("/Ford v Ferrari (2019) {tmdb-201}/Ford v Ferrari (2019) {tmdb-201} [Bluray-2160p][HDR10][EAC3 5.1][h265].mkv"), c2)
    v("film inconnu : NFO comme les autres", open(local(c2)[:-4] + ".nfo").read() == "https://www.themoviedb.org/movie/201\nhttps://www.imdb.com/title/tt1950186")
    v("SD : DVD, extension gardée", rangement(p, "Alien.1979.Remux.1080p.m4v").endswith("[DVD][AAC 2.0][AVC].m4v"), rangement(p, "Alien.1979.Remux.1080p.m4v"))
    v("dossier d'arrivée vidé", os.listdir(A) == [], os.listdir(A))
    f = [json.loads(l) for l in open(DATA + "/biblio-file.jsonl")]
    v("télé : un dossier par titre", len(f) == 3 and {"genre": "movie", "dossier": os.path.dirname(c), "nouveaux": [c], "anciens": []}.items() <= f[
        [x["nouveaux"][0] for x in f].index(c)].items(), f)
    v("file de la télé au compte media", os.stat(DATA + "/biblio-file.jsonl").st_uid == 985)
    v("aucun fichier provisoire", not [x for x in arbre(POOL) if ".arrivee" in x])
    v("second passage : rien", passer()["compte"]["ranges"] == 3 and len(open(DATA + "/biblio-file.jsonl").readlines()) == 3)

    # --- séries
    neuf()
    os.rmdir(TS + "/24")
    os.makedirs(POOL + "/trident-series/24")
    os.symlink("/data/library/trident-series/24", TS + "/24")       # série déplacée sur le pool : lien écrit avec le chemin des conteneurs
    for i in range(1, 5):
        poser("Lost/Saison 1/%02d - Titre.mkv" % i)
    poser("Lost.S02E01E02.mkv")
    poser("Lost - Les Disparus - 0x01.mkv")
    poser("24/Season 1/24 - 05.mkv")
    poser("Kung Fu (2021)/Saison 1/Kung Fu S01E02.mkv")
    poser("Naruto (2002)/S01/Naruto (2002) S01E02.mkv")
    p = passer()
    v("saison entière", all(rangement(p, "Lost/Saison 1/%02d - Titre.mkv" % i) == "/data/library/tv/Lost (2004) {tvdb-301}/Season 01/Lost (2004) - S01E%02d - Titre dépisode %d "
                            "[Bluray-1080p][AC3 5.1][h264].mkv" % (i, i) for i in range(1, 5)), [p["ranges"], p["a_preciser"]])
    v("dossier de saison vidé retiré", not os.path.exists(A + "/Lost"))
    v("épisode double", "/Season 02/Lost (2004) - S02E01-E02 - Titre dépisode 1 + Titre dépisode 2 [" in rangement(p, "Lost.S02E01E02.mkv"), p["a_preciser"])
    v("hors-série par autre titre", "/Specials/Lost (2004) - S00E01 - " in rangement(p, "Lost - Les Disparus - 0x01.mkv"), p["a_preciser"])
    c = rangement(p, "24/Season 1/24 - 05.mkv")
    v("série au titre en chiffres, dossier déplacé", "/data/trident/series/24/Season 01/24 (2001) - S01E05" in c and
      os.path.isfile(c.replace("/data/trident/series", POOL + "/trident-series")), c or p["a_preciser"])
    v("homonyme : l'année du dossier suffit", "/Kung Fu (2021)/Season 01/Kung Fu (2021) - S01E02" in rangement(p, "Kung Fu (2021)/Saison 1/Kung Fu S01E02.mkv"), p["a_preciser"])
    v("animé : numéro absolu", "/Naruto (2002) - S01E02 - 002 - Titre dépisode 2 [Bluray-1080p][h264][AC3 5.1].mkv" in rangement(p, "Naruto (2002)/S01/Naruto (2002) S01E02.mkv"), p)

    # --- doutes : tout reste en place
    neuf()
    doutes = {"Arrival.mkv": "Il manque l'année", "title_t00.mkv": "Je ne reconnais pas", "Arrival (2015).mkv": "Je ne trouve aucun film", "Double (1999).mkv": "Plusieurs films",
              "Heat (1995)/bonus.mkv": "dit autre chose", "Thor (2011)/Alien (1979).mkv": "garde le bon", "Kung Fu S01E01.mkv": "plusieurs séries",
              "Inconnue S01E01.mkv": "Je ne connais pas la série", "Lost S01E09.mkv": "n'a pas d'épisode", "Lost/Saison 2/Lost S01E01.mkv": "Le dossier dit saison 2",
              "Lost/Saison 1/title_t03.mkv": "numéro de l'épisode", "Autre Titre S02E01.mkv": "Je ne connais pas la série", "Dune (2021)/a (2021) {tmdb-107}.mkv": "Plusieurs fichiers",
              "Dune (2021).mkv": "Plusieurs fichiers", "Le Long Film (2001).mkv": "peut-être un bonus", "Heat.1995.WEB-DL.mkv": "réservé à ce que tu tires de tes disques",
              "X {tmdb-999}.mkv": "Aucun film ne porte", "Evasion (2005).mkv": "hors de la médiathèque"}
    for d in doutes:
        poser(d)
    avant, biblio = arbre(A), arbre(TF)
    p = passer()
    for d, t in doutes.items():
        v("doute : " + d, t in phrase(p, "a_preciser", d), phrase(p, "a_preciser", d) or [x for x in p["ranges"] + p["recus"] + p["refuses"] if x["fichier"] == d])
    v("doute : tout est resté", arbre(A) == avant and p["compte"]["ranges"] == 0 and os.listdir(POOL + "/movies") == [] and arbre(TF) == biblio)

    # --- doublons
    neuf()
    os.makedirs(POOL + "/tv/Lost (2004) {tvdb-301}/Season 01")
    shutil.copyfile(MOD + "/sd.mp4", POOL + "/tv/Lost (2004) {tvdb-301}/Season 01/Lost - S01E01 ancien.mkv")
    for d in ("Thor (2011).mkv", "Lost S02E03.mkv", "Lost S01E01.mkv"):
        poser(d)
    avant, en_place = arbre(A), (arbre(TF), arbre(POOL + "/tv"))
    p = passer()
    v("doublon film : attend un choix", "Tu as déjà ce film" in phrase(p, "a_preciser", "Thor (2011).mkv") and p["a_preciser"][-1].get("choix") == ["garder-les-deux", "retirer"], p["a_preciser"])
    v("doublon épisode (Sonarr, puis fichier seul)", all("Tu as déjà cet épisode" in phrase(p, "a_preciser", x) for x in ("Lost S02E03.mkv", "Lost S01E01.mkv")))
    v("doublon : rien n'a bougé", arbre(A) == avant and (arbre(TF), arbre(POOL + "/tv")) == en_place)
    ident = next(x["id"] for x in p["a_preciser"] if x["fichier"] == "Thor (2011).mkv")
    v("identifiant inconnu refusé", lancer("--garder-les-deux", "0000000000", "--appliquer").returncode == 1)
    v("version inconnue refusée", lancer("--garder-les-deux", ident, "--version", "../x", "--appliquer").returncode == 2)
    r = lancer("--garder-les-deux", ident, "--appliquer")
    c = rangement(page(), "Thor (2011).mkv")
    v("garder les deux", c.startswith("/data/library/movies/Thor (2011) {tmdb-102} - Version disque/Thor (2011) {tmdb-102} [") and os.path.isfile(local(c)), r.stdout + r.stderr)
    v("garder les deux : NFO, version en place intacte", os.path.isfile(local(c)[:-4] + ".nfo") and arbre(TF) == en_place[0])
    poser("Thor (2011) IMAX.mkv")
    p = passer()
    v("édition IMAX rangée à côté", "- Version IMAX/Thor (2011) {tmdb-102} {edition-IMAX} [" in rangement(p, "Thor (2011) IMAX.mkv") and arbre(TF) == en_place[0], p)
    poser("Thor (2011) IMAX.mkv")
    v("seconde IMAX : attend", "Tu as déjà ce film" in phrase(passer(), "a_preciser", "Thor (2011) IMAX.mkv"))

    # --- version-disque-20261226 : épisode gardé à côté = série à part pour la télé (modèle « Naruto VF »)
    ident = next(x["id"] for x in page()["a_preciser"] if x["fichier"] == "Lost S01E01.mkv")
    tv_avant = arbre(POOL + "/tv/Lost (2004) {tvdb-301}")
    r = lancer("--garder-les-deux", ident, "--appliquer")
    c = rangement(page(), "Lost S01E01.mkv")
    vd = POOL + "/tv/Lost (2004) {tvdb-301} - Version disque"
    v("série : épisode gardé à côté", c.startswith("/data/library/tv/Lost (2004) {tvdb-301} - Version disque/Season 01/Lost (2004) - S01E01 - ") and os.path.isfile(local(c)),
      r.stdout + r.stderr)
    v("série : série d'origine intacte", arbre(POOL + "/tv/Lost (2004) {tvdb-301}") == tv_avant)
    texte = open(vd + "/tvshow.nfo", encoding="utf-8").read() if os.path.isfile(vd + "/tvshow.nfo") else ""
    try:
        x = ET.fromstring(texte.encode())
    except ET.ParseError:
        x = ET.Element("rien")
    v("série : tvshow.nfo complet (XML)", x.tag == "tvshow" and x.findtext("title") == "Lost (Version disque)" and x.findtext("year") == "2004"
      and x.findtext("premiered") == "2004-09-22" and x.findtext("status") == "Ended" and x.findtext("studio") == "ABC" and x.findtext("mpaa") == "TV-14"
      and [g.text for g in x.findall("genre")] == ["Drama", "Mystery"], texte)
    v("série : résumé repris de la fiche (échappé)", "Des rescapés d'un crash & une île <étrange>." in (x.findtext("plot") or "") and "&amp;" in texte and "&lt;" in texte, texte)
    u = x.findall("uniqueid")
    v("série : un seul uniqueid, « station », par défaut, stable", [(i.get("type"), i.get("default"), i.text) for i in u] == [("station", "true", "lost-version-disque")], texte)
    v("série : aucun identifiant TMDb ni TVDB", not re.search(r"themoviedb|thetvdb|tmdb|tvdb|4607|>301<", texte, re.I), texte)
    ep = local(c)[:-4] + ".nfo"
    y = ET.fromstring(open(ep, "rb").read()) if os.path.isfile(ep) else ET.Element("rien")
    v("série : NFO de l'épisode (titre, saison, épisode, sans identifiant)", y.tag == "episodedetails" and y.findtext("season") == "1" and y.findtext("episode") == "1"
      and y.findtext("title") == "Titre d'épisode 1" and y.find("uniqueid") is None, open(ep).read() if os.path.isfile(ep) else "absent")
    # la page lit ces séries par app/series_tele.py : clé « station:<uniqueid> », numéro dans la plage des séries sans TMDb
    st = SERIES_TELE()
    show = {"title": x.findtext("title"), "uniqueid": {i.get("type"): i.text for i in u}, "file": "smb://box/x/Lost (2004) {tvdb-301} - Version disque/"}
    n, cle_t = st.attribution(show, [])
    v("série : reconnue par series_tele (clé et numéro)", cle_t == "station:lost-version-disque" and st.est(n), (n, cle_t))
    origine = {"title": "Lost", "uniqueid": {"tmdb": "4607", "tvdb": "301"}, "file": "smb://box/x/Lost (2004) {tvdb-301}/"}
    v("série : l'originale reste une série TMDb (pas de numéro station)", st.attribution(origine, []) == (0, ""))
    v("série : numéro stable d'un relevé à l'autre", st.attribution(dict(show, file="ailleurs"), [{"n": n, "cle": cle_t, "chemin": show["file"], "nom": cle_t}])[0] == n)
    poser("Lost S01E02.mkv")
    shutil.copyfile(MOD + "/sd.mp4", POOL + "/tv/Lost (2004) {tvdb-301}/Season 01/Lost - S01E02 ancien.mkv")
    ident2 = next(x["id"] for x in passer()["a_preciser"] if x["fichier"] == "Lost S01E02.mkv")
    nfo_avant = open(vd + "/tvshow.nfo", "rb").read()
    lancer("--garder-les-deux", ident2, "--appliquer")
    c2 = rangement(page(), "Lost S01E02.mkv")
    v("série : second épisode, même fiche de série (non réécrite)", "Version disque/Season 01/Lost (2004) - S01E02" in c2 and open(vd + "/tvshow.nfo", "rb").read() == nfo_avant
      and os.path.isfile(local(c2)[:-4] + ".nfo"))
    r = lancer("--retour", "dernier")
    v("série : retour du second, la fiche partagée reste", r.returncode == 0 and not os.path.exists(local(c2)) and not os.path.exists(local(c2)[:-4] + ".nfo")
      and os.path.isfile(vd + "/tvshow.nfo") and os.path.isfile(local(c)[:-4] + ".nfo"), r.stdout + r.stderr)
    r = lancer("--retour", "dernier")
    v("série : retour du premier, plus rien à côté", r.returncode == 0 and not os.path.exists(vd) and os.path.isfile(A + "/Lost S01E01.mkv")
      and {k: w for k, w in arbre(POOL + "/tv/Lost (2004) {tvdb-301}").items() if "S01E02" not in k} == tv_avant,
      [r.stdout + r.stderr, arbre(POOL + "/tv")])

    # --- copie en cours, partiels, annexes
    neuf()
    q = poser("Heat (1995).mkv")
    poser("Alien (1979).mkv.part")
    open(A + "/notes.txt", "w").write("x")
    p = passer(ARRIVEE_STABLE_S="30")
    v("copie en cours (date du fichier ancienne) : attend", "Copie en cours" in phrase(p, "recus", "Heat (1995).mkv") and os.path.exists(q), p)
    v("partiel et inconnu ignorés", sorted(p["ignores"]) == ["Alien (1979).mkv.part", "notes.txt"], p["ignores"])
    v("copie finie : rangé", rangement(passer(), "Heat (1995).mkv") and os.path.exists(A + "/Alien (1979).mkv.part"))

    # --- fichiers abîmés
    neuf()
    abimes = {"Heat (1995).mkv": ("tronque.mkv", "la fin manque"), "Alien (1979).mkv": ("trou.mkv", "jamais été écrite"), "Dune (2021).mp4": ("tronque.mp4", "la fin manque"),
              "Arrival (2016).mkv": ("faux.mkv", "illisible")}
    for d, (mod, _) in abimes.items():
        poser(d, mod)
    open(A + "/vide (2001).mkv", "w").close()
    open(A + "/disque.iso", "w").write("x")
    os.makedirs(A + "/Un disque/BDMV/STREAM")
    p = passer()
    for d, (_, t) in abimes.items():
        v("abîmé : " + d, t in phrase(p, "refuses", d), p["refuses"])
    v("vide, iso, structure de disque refusés", {"vide (2001).mkv", "disque.iso", "Un disque/BDMV"} <= {x["fichier"] for x in p["refuses"]}, p["refuses"])
    v("abîmés : laissés sur place", all(os.path.exists(os.path.join(A, d)) for d in abimes) and not p["ranges"])

    # --- disque plein : prévu, puis en pleine copie
    neuf()
    poser("Heat (1995).mkv")
    avant = arbre(A)
    seuils(10 ** 7)
    p = passer()
    v("place insuffisante : attend", "Pas assez de place" in phrase(p, "recus", "Heat (1995).mkv") and arbre(A) == avant and os.listdir(POOL + "/movies") == [], p)
    seuils(0)
    code = ("import resource,runpy,sys,signal;signal.signal(signal.SIGXFSZ,signal.SIG_IGN);n=%d;resource.setrlimit(resource.RLIMIT_FSIZE,(n,n));"
            "sys.argv=['x','--appliquer'];runpy.run_path(%r,run_name='__main__')" % (os.path.getsize(MOD + "/hd.mkv") // 2, SCRIPT))
    time.sleep(0.3)
    r = subprocess.run([sys.executable, "-I", "-c", code], env=bac(), capture_output=True, text=True)
    p = page()
    v("écriture impossible en pleine copie : annulée", "ton fichier est intact" in phrase(p, "recus", "Heat (1995).mkv") and arbre(A) == avant and os.listdir(POOL + "/movies") == [],
      [p, r.stderr[-600:]])
    v("puis rangé quand la place revient", rangement(passer(), "Heat (1995).mkv"))

    # --- chemins piégés
    neuf()
    os.makedirs(T + "/dehors", exist_ok=True)
    shutil.copyfile(MOD + "/hd.mkv", T + "/dehors/Heat (1995).mkv")
    os.symlink(T + "/dehors/Heat (1995).mkv", A + "/Heat (1995).mkv")
    os.symlink(T + "/dehors", A + "/dossier")
    poser("Lost S01E02\n.mkv")
    shutil.copyfile(MOD + "/hd.mkv", os.fsencode(A) + b"/Alien \xff (1979).mkv")
    poser(".. (2016).mkv")
    os.rename(POOL + "/tv", T + "/tv-ailleurs")
    os.symlink(T + "/tv-ailleurs", POOL + "/tv")                    # dossier de destination qui sort de la médiathèque
    poser("Lost S01E03.mkv")
    dehors = arbre(T + "/dehors")
    p = passer()
    v("liens refusés", sum("raccourci" in x["phrase"] for x in p["refuses"]) == 2, p["refuses"])
    v("noms piégés refusés", sum("caractères interdits" in x["phrase"] for x in p["refuses"]) == 2, p["refuses"])
    v("destination hors médiathèque", "hors de la médiathèque" in phrase(p, "a_preciser", "Lost S01E03.mkv"), p["a_preciser"])
    v("rien lu ni écrit dehors", not p["ranges"] and arbre(T + "/dehors") == dehors and os.listdir(T + "/tv-ailleurs") == [])
    shutil.rmtree(T + "/tv-ailleurs")
    neuf()
    shutil.rmtree(A)
    os.symlink(T + "/dehors", A)
    v("dossier d'arrivée remplacé par un lien : arrêt", lancer("--appliquer").returncode == 1 and arbre(T + "/dehors") == dehors)
    os.unlink(A)

    # --- interruptions (SIGKILL) à chaque étape, puis reprise ; retour interrompu
    for point in ("pendant-copie", "verifie", "mise-en-place", "en-place", "retrait"):
        neuf()
        poser("Lost/Saison 1/Lost S01E01.mkv")
        shutil.copy(MOD + "/st.srt", A + "/Lost/Saison 1/Lost S01E01.fr.srt")
        avant = arbre(A)
        r = lancer("--appliquer", ARRIVEE_COUPURE=point)
        v("coupure %s : interrompu" % point, r.returncode == -9, r.stdout + r.stderr)
        v("coupure %s : une copie entière existe toujours" % point, empr in {x[1] for x in list(arbre(A).values()) + list(arbre(POOL + "/tv").values())})
        p = passer()
        t = {k: x for k, x in arbre(POOL + "/tv").items() if x[0] == "f"}
        v("coupure %s : repris" % point, len(t) == 2 and empr in {x[1] for x in t.values()} and os.listdir(A) == [] and p["compte"]["ranges"] == 1, [t, p])
        lancer("--retour", "dernier", ARRIVEE_COUPURE="retour")
        r = lancer("--appliquer")
        v("coupure %s puis retour interrompu : exact" % point, arbre(A) == avant and arbre(POOL + "/tv") == {}, [r.stdout, r.stderr, arbre(A), avant, arbre(POOL + "/tv")])

    # --- original modifié après la copie : jamais retiré
    neuf()
    q = poser("Heat (1995).mkv")
    lancer("--appliquer", ARRIVEE_COUPURE="en-place")
    open(q, "ab").write(b"x")
    p = passer()
    v("original modifié entre-temps : gardé", os.path.exists(q) and "L'original a changé" in p["ranges"][0]["phrase"], p)

    # --- retour exact
    neuf()
    for i in (1, 2):
        poser("Lost/Saison 1/%02d.mkv" % i)
    poser("Ford v Ferrari (2019).mkv")
    os.chmod(A + "/Lost", 0o711)
    avant = arbre(A)
    p = passer()
    v("retour : 3 rangés", p["compte"]["ranges"] == 3, p)
    etat = arbre(T)
    v("retour simulé : rien", lancer("--retour", "tout", "--simuler").returncode == 0 and arbre(T) == etat)
    r = lancer("--retour", "tout")
    v("retour : arrivée identique (octets, droits, dates)", arbre(A) == avant, [r.stdout, r.stderr])
    v("retour : médiathèque identique", arbre(POOL + "/movies") == {} and arbre(POOL + "/tv") == {}, [arbre(POOL + "/movies"), arbre(POOL + "/tv")])
    f = [json.loads(l) for l in open(DATA + "/biblio-file.jsonl")]
    v("retour : fiches de la télé à retirer", len(f) == 6 and all(x["anciens"] and not x["nouveaux"] for x in f[3:]))
    p = passer()
    v("retour : pas rangé de nouveau", p["compte"]["ranges"] == 0 and all("Revenu ici" in x["phrase"] for x in p["a_preciser"]) and p["compte"]["a_preciser"] == 3, p)
    ident = next(x["id"] for x in p["a_preciser"] if x["fichier"].startswith("Ford"))
    lancer("--reprendre", ident, "--appliquer")
    p = page()
    v("--reprendre : ce fichier seulement", p["compte"]["ranges"] == 1 and p["compte"]["a_preciser"] == 2, p)
    c = local(p["ranges"][0]["chemin"])
    open(c, "ab").write(b"x")
    r = lancer("--retour", "dernier")
    v("retour refusé si le fichier a changé", r.returncode == 1 and os.path.exists(c), r.stdout + r.stderr)

    # --- bibliothèque muette, registre illisible, second lancement, relecture optionnelle
    neuf()
    poser("Heat (1995).mkv")
    PANNE["v"] = True
    p = passer()
    v("Radarr muet : attend", "J'attends que la bibliothèque réponde" in phrase(p, "recus", "Heat (1995).mkv"), p)
    PANNE["v"] = False
    v("jusqu'ici : que des lectures", {a[0] for a in APPELS} == {"GET"}, {a[:2] for a in APPELS if a[0] != "GET"})
    v("jusqu'ici : aucune adresse d'indexeur ou de téléchargement", {a[1] for a in APPELS} <= {"/r/movie", "/r/movie/lookup", "/r/movie/lookup/tmdb", "/s/series", "/s/series/lookup", "/s/episode"})
    n = len(APPELS)
    passer(ARRIVEE_RESCAN="1")
    v("relecture demandée seulement avec ARRIVEE_RESCAN=1", [json.loads(a[2]) for a in APPELS[n:] if a[0] != "GET"] == [{"name": "RescanMovie", "movieIds": [8]}], APPELS[n:])
    poser("Alien (1979).mkv")
    open(DON + "/registre.json", "w").write("{abîmé")
    r = lancer("--appliquer")
    v("registre illisible : arrêt, rien touché", r.returncode == 1 and os.path.exists(A + "/Alien (1979).mkv") and open(DON + "/registre.json").read() == "{abîmé")
    v("sans argument, ou argument inconnu : usage", lancer().returncode == 2 and lancer("--appliquer", "--oups").returncode == 2)
    code = open(SCRIPT, encoding="utf-8").read()
    v("aucune commande de recherche dans le code", not re.search(r"MoviesSearch|EpisodeSearch|SeasonSearch|SeriesSearch|/release|searchFor|prowlarr|alldebrid|decypharr", code, re.I))


try:
    essais()
finally:
    srv.shutdown()
    shutil.rmtree(T, ignore_errors=True)
print("arrivee-disques : %d essais bons, %d en échec" % (ok, ko))
sys.exit(1 if ko else 0)
