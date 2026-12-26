#!/usr/bin/env python3
"""Lot « Mes disques » (26/12/2026) : écran des copies de ses propres disques (mes_disques.py, mes_disques.js), « garder les deux » décidé dans la page et
appliqué par arrivee-disques.py (films, épisodes, saison), secondes copies reliées à leur film (versions-rattacher.py, gardees.py).
Essai HORS LIGNE : tout se passe dans un dossier temporaire ; vidéos de quelques secondes fabriquées, faux Radarr et faux Sonarr (banc
d'arrivee-disques-test.py, repris tel quel) ; aucun fichier de la médiathèque lu ni touché.
Usage : python3 -I pwa-disques-20261226-tests.py [--app DOSSIER_APP] [--station DOSSIER]
        --station : dossier qui contient arrivee-disques.py et versions-rattacher.py (par défaut, scripts/) ; --page-seule : sans les essais de rangement."""
import importlib.util, json, os, re, shutil, sys, tempfile, time, types

ICI = os.path.dirname(os.path.abspath(__file__))
A = sys.argv[1:]
val = lambda o, d: os.path.abspath(A[A.index(o) + 1]) if o in A else d
libre = [a for i, a in enumerate(A) if not a.startswith("--") and (i == 0 or A[i - 1] not in ("--app", "--station"))]
APP = val("--app", os.path.abspath(libre[0]) if libre else os.path.normpath(ICI + "/../../config/demandes/app"))
STATION = val("--station", os.path.dirname(ICI))
D = tempfile.mkdtemp(prefix="pwa-disques-")
DON_PAGE = D + "/data"
os.environ.update(DEMANDES_ETAT=DON_PAGE + "/etat.db", VERSIONS_GARDEES=DON_PAGE + "/qualite/versions-gardees.json", DEMANDES_SECRET="essai", MOBILE_DATA=D + "/mobile")
os.environ.pop("VERSIONS_RATTACHEES", None)
sys.path.insert(0, APP)
sys.dont_write_bytecode = True
OK = KO = 0


def v(nom, cond, detail=""):
    global OK, KO
    if not cond:
        print("  ÉCHEC  " + nom + " : " + str(detail)[:600])
    OK, KO = OK + bool(cond), KO + (not cond)


def ecrire(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(d if isinstance(d, str) else json.dumps(d))


def lire(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------------------------------------------------------------------ la page
import mes_disques as M, gardees, filtre_enfants as FE


class CorpsInvalide(Exception):
    pass


class H:
    """Doublure de la requête."""
    def __init__(self, corps=None, profil=None, entetes=None, connecte=True):
        self.corps, self.profil, self.connecte, self.rendu = corps, profil, connecte, None
        self.headers = dict({"X-Requested-With": "demandes"}, **(entetes or {}))
        self.path = "/w/mes-disques"

    def exiger_web(self):
        if not self.connecte:
            self.rendu = (401, {})
        return self.connecte

    def corps_json(self):
        if isinstance(self.corps, Exception):
            raise self.corps
        return self.corps

    def profil_impose(self):
        return self.profil

    def envoyer(self, code, d, *a, **k):
        self.rendu = (code, d)


sys.modules["tv"] = types.SimpleNamespace(csrf_ok=lambda h: h.headers.get("X-Requested-With") == "demandes")
VRAI_ACTIF = FE.actif
FE.actif = lambda h: h.profil == "enfants"
DEC = DON_PAGE + "/arrivee/decisions.json"
DEJA = ["garder-les-deux", "retirer"]


def faits(l, h, son="AC3 5.1", langues=("eng", "fre"), st=True, **k):
    return dict({"largeur": l, "hauteur": h, "rapport": round(l / h, 3), "plage": "", "remux": False, "son": [{"nom": son, "langue": "eng"}], "langues": list(langues), "sous_titres": [],
                 "sous_titres_fr": st, "taille": 10 ** 10, "duree_s": 7000, "edition": None}, **k)


def comp(a, n, anime=False, origine=None):
    return {"actuelle": a, "nouvelle": n, "anime": anime, "origine": origine}


def fichier(i, nom, taille=1000, phrase="Tu as déjà ce film : choisis.", **k):
    return dict({"id": "%010x" % i, "fichier": nom, "taille": taille, "phrase": phrase, "titre": nom.rsplit("/")[-1], "mesure": {}}, **k)


def ep(i, n, c, saison=1):
    return fichier(i, "Naruto/Saison %d/%02d.mkv" % (saison, n), genre="tv", tmdb=46260, serie="Naruto", arr=4, saison=saison, num="S%02dE%02d" % (saison, n), choix=DEJA, comparaison=c)


def poster(corps, **k):
    h = H(corps, **k)
    assert M.route(h, "POST", "/w/mes-disques")
    return h.rendu


def essais_page():
    v("autre adresse : pas pour ce module", M.route(H(), "GET", "/w/autre") is False)
    v("sans aucun fichier : page vide et honnête", M.vue()["ok"] and M.vue()["pret"] is False and M.vue()["comparer"] == [])
    hd, uhd = faits(1920, 1080), faits(3840, 2160, "TrueHD Atmos 7.1", ("eng",), False, remux=True, plage="DV HDR10")
    quatre, seize = faits(1440, 1080, "FLAC 2.0", ("jpn",)), faits(1920, 1080, "AAC 2.0", ("jpn",))
    arr = {"genere": time.strftime("%Y-%m-%dT%H:%M:%S"), "dossier": "/srv/media/library/arrivee-disques", "incident": "", "ignores": ["a.txt"],
           "recus": [fichier(1, "Heat (1995).mkv", phrase="Copie en cours : j'attends qu'elle soit finie."), fichier(2, "Dune (2021).mkv", phrase="Rangement en cours.")],
           "a_preciser": [fichier(3, "title.mkv", phrase="Je ne reconnais pas ce titre."), fichier(4, "Arrival (2016).mkv", genre="movie", tmdb=329865, choix=DEJA, comparaison=comp(hd, uhd)),
                          fichier(5, "Thor (2011).mkv", genre="movie", tmdb=10195, choix=["retirer"], comparaison=comp(hd, hd))]
           + [ep(16 + n, n, comp(seize, quatre, True, "4:3")) for n in (3, 1, 2)] + [ep(32, 1, comp(seize, quatre, True, "4:3"), 2)],
           "refuses": [fichier(6, "Alien.mkv", phrase="Fichier incomplet.")], "ranges": [dict(fichier(7, "Barbie (2023).mkv", phrase="Rangé."), genre="movie", tmdb=346698, quand="2026-12-26 00:43:10")]}
    ecrire(M.ARRIVEE, arr)
    h = H()
    M.route(h, "GET", "/w/mes-disques")
    d = h.rendu[1]
    v("lecture : chaque fichier à sa place", h.rendu[0] == 200 and [len(d[k]) for k in ("comparer", "a_preciser", "en_cours", "refuses", "ranges")] == [4, 1, 2, 1, 1], d)
    s1 = next(x for x in d["comparer"] if x["genre"] == "tv" and x["saison"] == 1)
    v("une saison = une carte, épisodes dans l'ordre", [f["num"] for f in s1["fichiers"]] == ["S01E01", "S01E02", "S01E03"] and len([x for x in d["comparer"] if x["genre"] == "tv"]) == 2, s1)
    v("saison : tailles additionnées", s1["nouvelle"]["taille"] == "30 Go en tout", s1["nouvelle"])
    f = next(x for x in d["comparer"] if x["tmdb"] == 329865)
    v("film : les deux copies en mots", f["nouvelle"]["image"] == "4K · Dolby Vision · copie intégrale du disque" and f["actuelle"]["langues"] == "Français, anglais" and f["nouvelle"]["st"] == "Non", f)
    v("lecture : aucun choix écrit", not os.path.exists(DEC))

    # --- conseils
    c = lambda *a, **k: M.conseil(comp(*a, **k))
    x = c(hd, uhd)
    v("conseil : 4K et meilleur son, mais ni VF ni sous-titres", x["avis"] == "garder" and x["mieux"] == {"image": "n", "son": "n", "langues": "a", "st": "a"} and "français" in x["phrases"][1], x)
    v("conseil : tout est moins bien", c(uhd, faits(1920, 1080, langues=("eng",), st=False))["avis"] == "laisser")
    v("conseil : pareilles", c(hd, hd)["avis"] == "laisser" and "se valent" in c(hd, hd)["phrases"][0])
    v("conseil : IMAX moins définie, garder les deux", c(uhd, faits(1920, 1080, edition="IMAX"))["avis"] == "garder" and "l'IMAX" in c(uhd, faits(1920, 1080, edition="IMAX"))["phrases"][0])
    v("conseil : version longue", "la version longue" in c(hd, faits(1920, 1080, edition="longue"))["phrases"][0])
    x = c(seize, quatre, anime=True, origine="4:3")
    v("animé : le 4:3 d'origine l'emporte", x["avis"] == "garder" and x["mieux"]["image"] == "n" and "4:3" in x["phrases"][0], x)
    x = c(faits(1440, 1080), faits(3840, 2160), anime=True, origine="4:3")
    v("animé : 4K élargie contre 4:3 d'origine, laisser de côté et dire pourquoi", x["avis"] == "laisser" and x["mieux"]["image"] == "a" and "passe avant" in " ".join(x["phrases"]), x)
    x = c(seize, quatre, anime=True)
    v("animé : format d'origine inconnu, rien d'affirmé", x["avis"] == "garder" and "d'origine" not in " ".join(x["phrases"]) and "voir laquelle" in " ".join(x["phrases"]), x)
    v("film ordinaire : le format n'entre pas en compte", c(seize, faits(1440, 1080, "AAC 2.0", ("jpn",)))["avis"] == "laisser")
    v("copie actuelle inconnue : pas de conseil", M.conseil(comp(None, hd))["avis"] == "" and M.conseil(None)["avis"] == "" and M.conseil(comp({"largeur": "x", "son": 3, "langues": "a"}, hd))["avis"] in ("garder", "laisser"))

    # --- refus
    avant = lambda: os.path.exists(DEC)
    v("Enfants : lecture refusée", (lambda h: (M.route(h, "GET", "/w/mes-disques"), h.rendu)[1])(H(profil="enfants"))[0] == 403)
    v("Enfants : choix refusé", poster({"ids": ["%010x" % 4], "choix": "garder"}, profil="enfants")[0] == 403 and not avant())
    v("sans session : refusé", poster({"ids": ["%010x" % 4], "choix": "garder"}, connecte=False)[0] == 401 and not avant())
    v("sans jeton d'en-tête : refusé", poster({"ids": ["%010x" % 4], "choix": "garder"}, entetes={"X-Requested-With": ""})[0] == 403 and not avant())
    v("essai de navigateur : rien écrit", poster({"ids": ["%010x" % 4], "choix": "garder"}, entetes={"X-Essai-Navigateur": "1"})[1].get("essai") is True and not avant())
    for nom, corps in (("choix inconnu", {"ids": ["%010x" % 4], "choix": "remplacer"}), ("supprimer", {"ids": ["%010x" % 4], "choix": "supprimer"}), ("liste vide", {"ids": [], "choix": "garder"}),
                       ("trop de fichiers", {"ids": ["%010x" % 4] * 401, "choix": "garder"}), ("chemin", {"ids": ["../../etc"], "choix": "garder"}), ("pas une liste", {"ids": "%010x" % 4, "choix": "garder"}),
                       ("nombre", {"ids": [4], "choix": "garder"}), ("fichier inconnu", {"ids": ["f" * 10], "choix": "garder"}), ("rien", {}), ("rien à annuler", {"ids": ["%010x" % 4], "choix": "annuler"}),
                       ("fichier sans doublon", {"ids": ["%010x" % 3], "choix": "garder"}), ("seconde copie déjà là", {"ids": ["%010x" % 5], "choix": "garder"}), ("en cours", {"ids": ["%010x" % 1], "choix": "laisser"}),
                       ("choix en liste", {"ids": ["%010x" % 4], "choix": ["garder"]}), ("version inconnue", {"version": "f" * 10, "choix": "non"}), ("version piégée", {"version": ["a"], "choix": 3}),
                       ("version : choix vrai", {"version": "f" * 10, "choix": True})):
        r = poster(corps)
        v("refusé sans rien écrire : " + nom, r[0] == 200 and r[1]["ok"] is False and not avant(), r)
    try:
        poster(CorpsInvalide())
        v("corps illisible : remonté au serveur", False)
    except CorpsInvalide:
        v("corps illisible : remonté au serveur", True)

    # --- choix, annulation, bornes
    r = poster({"ids": ["%010x" % 4], "choix": "garder"})[1]
    v("garder : noté avec la taille", r["ok"] and {k: x[k] for x in [lire(DEC)["fichiers"]["%010x" % 4]] for k in ("choix", "taille")} == {"choix": "garder", "taille": 1000}, r)
    v("garder : visible aussitôt", next(x for x in r["vue"]["comparer"] if x["tmdb"] == 329865)["choix"] == "garder")
    r = poster({"ids": ["%010x" % (16 + n) for n in (1, 2, 3)], "choix": "laisser"})[1]
    v("saison entière laissée de côté", r["ok"] and r["message"].startswith("3 fichiers") and len(lire(DEC)["fichiers"]) == 4, r)
    r = poster({"ids": ["%010x" % 18], "choix": "garder"})[1]
    v("un épisode change d'avis : carte mélangée", next(x for x in r["vue"]["comparer"] if x["saison"] == 1)["choix"] == "melange")
    r = poster({"ids": ["%010x" % (16 + n) for n in (1, 2, 3)], "choix": "annuler"})[1]
    v("annuler : la saison attend de nouveau", r["ok"] and list(lire(DEC)["fichiers"]) == ["%010x" % 4] and next(x for x in r["vue"]["comparer"] if x["saison"] == 1)["choix"] == "", r)
    arr["recus"].append(dict(next(x for x in arr["a_preciser"] if x["id"] == "%010x" % 4), phrase="Contrôlé, prêt à être rangé."))
    arr["a_preciser"] = [x for x in arr["a_preciser"] if x["id"] != "%010x" % 4]
    arr["recus"][-1]["phrase"] = "Rangement en cours."
    ecrire(M.ARRIVEE, arr)
    r = poster({"ids": ["%010x" % 4], "choix": "annuler"})[1]
    v("rangement commencé : annulation refusée, choix gardé", r["ok"] is False and "Trop tard" in r["message"] and "%010x" % 4 in lire(DEC)["fichiers"], r)
    arr["recus"][-1]["phrase"] = "Pas assez de place sur le disque."
    ecrire(M.ARRIVEE, arr)
    v("encore en attente : annulation possible", poster({"ids": ["%010x" % 4], "choix": "annuler"})[1]["ok"] and not lire(DEC)["fichiers"])
    vieux = {"%010x" % (900000 + n): {"choix": "laisser", "taille": 1, "t": int(time.time())} for n in range(M.MAX_CHOIX)}
    ecrire(DEC, {"version": 1, "fichiers": vieux, "versions": {}})
    poster({"ids": ["%010x" % 17], "choix": "laisser"})
    d = lire(DEC)["fichiers"]
    v("choix bornés, le plus ancien sort", len(d) == M.MAX_CHOIX and "%010x" % 17 in d and "%010x" % 900000 not in d and os.path.getsize(DEC) < 1_000_000, (len(d), os.path.getsize(DEC)))
    ecrire(DEC, '{"fichiers": {"abc' + " " * 80)
    v("fichier de choix abîmé : mis de côté, choix retenu", poster({"ids": ["%010x" % 17], "choix": "laisser"})[1]["ok"] and os.path.exists(DEC + ".abime") and list(lire(DEC)["fichiers"]) == ["%010x" % 17])
    v("aucun reste d'écriture", not os.path.exists(DEC + ".tmp"))
    arr["a_preciser"][2]["taille"] = 2000
    autre = next(x for x in arr["a_preciser"] if x["id"] == "%010x" % 17)
    autre["taille"] = 777
    ecrire(M.ARRIVEE, arr)
    v("fichier changé depuis : le choix ne vaut plus", next(f for x in M.vue()["comparer"] if x["saison"] == 1 for f in x["fichiers"] if f["id"] == "%010x" % 17)["choix"] == "")
    ecrire(M.ARRIVEE, {"genere": 5, "a_preciser": [3, {"id": 5}, None, {"id": "%010x" % 3, "fichier": ["x"]}, dict(ep(40, 1, None), num=None, saison="x")], "recus": "x", "ranges": [{}], "refuses": None, "ignores": 4, "dossier": 4})
    v("état étrange : la page tient", M.vue()["ok"] and len(M.vue()["comparer"]) == 1)
    ecrire(M.ARRIVEE, "[abîmé")
    v("état illisible : la page tient", M.vue()["ok"] and M.vue()["pret"] is False)

    # --- copies à confirmer
    o = lambda t, n, a: {"tmdb": t, "titre": n, "annee": a, "duree_s": 5300, "definition": "4K", "taille": 5 * 10 ** 10}
    x = lambda i, nom, opts, **k: dict({"id": "%010x" % i, "fichier": nom, "dossier": "Disney", "taille": 700, "definition": "SD", "duree_s": 5290, "langues": ["fre"], "phrase": "Son nom ne dit pas l'année.", "options": opts}, **k)
    mulan = [o(10674, "Mulan", 1998), o(337401, "Mulan", 2020)]
    ecrire(M.LIENS, {"a_confirmer": [x(50, "Mulan.avi", mulan)], "relies": [x(51, "First Man.mkv", [o(369972, "First Man", 2018)], tmdb=369972, titre="First Man", annee=2018, confirme=False)], "ecartes": []})
    v("copies : les deux Mulan proposés, rien de choisi", [(y["tmdb"], y["annee"]) for y in M.vue()["copies"]["a_confirmer"][0]["options"]] == [(10674, 1998), (337401, 2020)] and M.vue()["copies"]["a_confirmer"][0]["choix"] == "")
    v("copie : film jamais proposé, refusé", poster({"version": "%010x" % 50, "choix": 603})[1]["ok"] is False and not lire(DEC)["versions"])
    r = poster({"version": "%010x" % 50, "choix": 10674})[1]
    v("copie : film choisi", r["ok"] and lire(DEC)["versions"]["%010x" % 50]["choix"] == 10674 and r["vue"]["copies"]["a_confirmer"][0]["choix"] == 10674, r)
    v("copie : « aucun de ces films »", poster({"version": "%010x" % 50, "choix": "non"})[1]["ok"] and lire(DEC)["versions"]["%010x" % 50]["choix"] == "non")
    v("copie : annuler", poster({"version": "%010x" % 50, "choix": "annuler"})[1]["ok"] and not lire(DEC)["versions"])
    v("copie reliée : « ce n'est pas ce film »", poster({"version": "%010x" % 51, "choix": "non"})[1]["ok"] and lire(DEC)["versions"]["%010x" % 51]["choix"] == "non")

    # --- versions reliées lues par « Tes versions »
    ecrire(gardees.SOURCE, {"films": {"100": [{"id": "100-imax", "version": "IMAX", "fichier": "/data/library/movies/A/a.mkv"}]}})
    v("sans fichier des copies reliées : comme avant", [(y["id"], y["n"]) for y in gardees.pour(100)] == [("100-imax", 0)], gardees.pour(100))
    ecrire(gardees.RATTACHEES, {"films": {"100": [{"id": "100-copie-abcdef", "version": "copie", "fichier": "/data/trident/films/A/b.mkv"}, {"id": "100-copie-000000", "version": "copie", "fichier": "/data/library/movies/A/a.mkv"},
                                                  {"id": "100-copie-111111", "version": "copie", "fichier": "/etc/passwd"}, {"id": "100-copie-222222", "version": "copie", "fichier": "/data/trident/films/../x.mkv"}],
                                          "200": [{"id": "200-disque", "version": "disque", "fichier": "/data/library/movies/B/b.mkv"}]}})
    gardees._CACHE_R.update(m=None)
    v("copie reliée ajoutée après, rang à part, jamais deux fois, chemins bornés", [(y["id"], y["n"]) for y in gardees.pour(100)] == [("100-imax", 0), ("100-copie-abcdef", 50)] and len(gardees.pour(200)) == 1, gardees.pour(100))
    ecrire(gardees.SOURCE, {"films": {"100": [{"id": "100-imax", "version": "IMAX", "fichier": "/data/trident/films/A/a.mkv"}]}})
    gardees._CACHE.update(m=None)
    v("versions-gardees.json : règle de dossier inchangée", [y["id"] for y in gardees._source(gardees.SOURCE, {"m": None, "d": {}}, gardees.RACINE).get("100", [])] == [])
    import versions_ici
    v("nom des copies en français", versions_ici.nom_version("disque") == "Copie de ton disque" and versions_ici.nom_version("copie") == "Autre copie", (versions_ici.nom_version("disque"), versions_ici.nom_version("copie")))

    # --- branchements et règles d'écriture
    t = {n: open(os.path.join(APP, n), encoding="utf-8").read() for n in ("serveur.py", "page.html", "sw.js", "mes_disques.js", "mes_disques.py", "filtre_enfants.py")}
    v("serveur : module branché", all(x in t["serveur.py"] for x in ("import mes_disques", 'STATIQUES["/mes_disques.js"]', 'mes_disques.route(self, "GET", chemin)', 'mes_disques.route(self, "POST"', "mes_disques.init(")))
    v("page : script chargé une fois", len(re.findall(r"<script data-plus-tard src=\"/mes_disques\.js\?v=", t["page.html"])) == 1)
    v("Enfants : réponse vide prévue", FE.VIDES.get("/w/mes-disques", {}).get("refuse") is True and callable(VRAI_ACTIF))
    js = t["mes_disques.js"]
    v("aucun émoji", not re.search("[\U0001F000-\U0001FAFF\u2600-\u27BF]", js + t["mes_disques.py"]))
    v("la page n'écrit que si le contenu change", "if(C.dataset.h===h)return" in js)
    icones = set(re.findall(r'I\("([a-z0-9-]+)"\)', js))
    v("toutes les icônes existent", all('id="i-%s"' % i in t["page.html"] + js for i in icones), [i for i in icones if 'id="i-%s"' % i not in t["page.html"] + js])
    v("aucune commande de remplacement, suppression ou recherche", not re.search(r"os\.(remove|unlink|rename)\b|shutil|rmtree|urllib|/release|MoviesSearch|prowlarr|alldebrid", t["mes_disques.py"], re.I))


# ------------------------------------------------------------------------------------------------------------- la station (banc de l'essai existant)
def essais_station():
    global OK, KO
    src = open(ICI + "/arrivee-disques-test.py", encoding="utf-8").read()
    corps, _, fin = src.partition("\ntry:\n    essais()\nfinally:")
    assert fin, "banc d'arrivee-disques-test.py changé"
    i = corps.index("def essais():")
    j = corps.index("    brut = open(MOD", i)
    B = {"__file__": ICI + "/arrivee-disques-test.py", "__name__": "banc"}
    exec(compile(corps[:i] + corps[i:j].replace("def essais():", "def modeles():"), "banc", "exec"), B)          # le banc et ses vidéos modèles, sans ses essais
    B["SCRIPT"] = STATION + "/arrivee-disques.py"
    try:
        station(types.SimpleNamespace(**B), B)
    finally:
        B["srv"].shutdown()
        shutil.rmtree(B["T"], ignore_errors=True)
    OK, KO = OK + B["ok"], KO + B["ko"]


def station(b, B):
    b.modeles()
    media = lambda **k: dict({"resolution": "1920x1080", "videoDynamicRangeType": "", "audioCodec": "AAC", "audioChannels": 2, "audioLanguages": "jpn", "subtitles": "fre", "runTime": "0:12"}, **k)
    for e in B["EPISODES"][1]:
        if e["hasFile"]:
            e["episodeFile"] = {"path": "/data/library/tv/Lost (2004) {tvdb-301}/Season 02/Lost - S02E03.mkv", "relativePath": "Season 02/Lost - S02E03.mkv", "size": 7, "quality": {"quality": {"name": "WEBDL-1080p"}}, "mediaInfo": media()}
    for e in B["EPISODES"][1]:
        if e["seasonNumber"] == 2:
            e.update(hasFile=True, episodeFileId=100 + e["episodeNumber"], episodeFile={"path": "/data/library/tv/Lost (2004) {tvdb-301}/Season 02/Lost - S02E%02d.mkv" % e["episodeNumber"], "size": 7, "quality": {}, "mediaInfo": media()})
    B["SERIES"][0]["tmdbId"] = 4607
    choix = b.DATA + "/arrivee/decisions.json"
    ident = lambda p, k, rel: next(x for x in p[k] if x["fichier"] == rel)

    def decider(**k):
        ecrire(choix, dict({"version": 1, "fichiers": {}, "versions": {}}, **k))

    def bibli():
        b.neuf()
        for n in (1, 2, 3):
            p = b.POOL + "/tv/Lost (2004) {tvdb-301}/Season 02/Lost - S02E%02d.mkv" % n
            os.makedirs(os.path.dirname(p), exist_ok=True)
            shutil.copyfile(b.MOD + "/sd.mp4", p)
    tele = lambda: b.arbre(b.POOL + "/tv")

    # --- film : comparaison, garder, laisser, retour
    bibli()
    avant_f, avant_t = b.arbre(b.T + "/trident"), tele()
    b.poser("Thor (2011).mkv")
    p = b.passer()
    x = ident(p, "a_preciser", "Thor (2011).mkv")
    v("film déjà là : choix proposés, rien rangé", x.get("choix") == DEJA and x.get("genre") == "movie" and x["comparaison"]["nouvelle"]["hauteur"] == 1080 and x["comparaison"]["actuelle"] is None, x)
    decider(fichiers={x["id"]: {"choix": "laisser", "taille": x["taille"]}})
    p = b.passer()
    x = ident(p, "a_preciser", "Thor (2011).mkv")
    v("laissé de côté : le fichier reste, rien ne bouge", "laissé de côté" in x["phrase"] and x["choix"] == DEJA and os.path.exists(b.A + "/Thor (2011).mkv") and b.arbre(b.T + "/trident") == avant_f, x)
    decider(fichiers={x["id"]: {"choix": "garder", "taille": x["taille"] + 1}})
    v("choix pris pour un autre fichier (taille) : ignoré", not b.passer()["ranges"])
    decider(fichiers={x["id"]: {"choix": "remplacer", "taille": x["taille"]}})
    v("choix inconnu : ignoré", not b.passer()["ranges"])
    ecrire(choix, "{abîmé")
    v("choix illisibles : ignorés, le passage continue", not b.passer()["ranges"])
    decider(fichiers={x["id"]: {"choix": "garder", "taille": x["taille"]}})
    p = b.passer()
    v("garder les deux : rangé à côté, l'ancienne copie intacte", len(p["ranges"]) == 1 and " - Version disque/" in p["ranges"][0]["chemin"] and os.path.exists(b.local(p["ranges"][0]["chemin"])) and b.arbre(b.T + "/trident") == avant_f, p)
    r = lire(b.DATA + "/qualite/versions-rattachees.json")
    v("garder les deux : la copie est donnée à « Tes versions »", [(y["version"], y["n"], y["fichier"]) for y in r["films"].get("102", [])] == [("disque", 50, p["ranges"][0]["chemin"])], r)
    b.lancer("--retour", "dernier")
    v("retour : exact", os.path.exists(b.A + "/Thor (2011).mkv") and b.arbre(b.T + "/trident") == avant_f and not [n for n in os.listdir(b.POOL + "/movies") if "Version" in n])
    b.passer()
    v("retour : la liste des versions suit au passage d'après", not lire(b.DATA + "/qualite/versions-rattachees.json")["films"].get("102"))

    # --- épisodes : toute la saison
    bibli()
    avant = tele()
    for n in (1, 2, 3):
        b.poser("Lost/Saison 2/%02d.mkv" % n)
    p = b.passer()
    L = p["a_preciser"]
    v("saison déjà là : chaque épisode attend un choix, copie actuelle connue", len(L) == 3 and all(y["choix"] == DEJA and y["serie"] == "Lost" and y["saison"] == 2 and y["comparaison"]["actuelle"]["hauteur"] == 1080 for y in L), L)
    # la vraie page lit ce que la vraie station écrit, et son choix repart vers la station
    shutil.copyfile(b.DATA + "/fonctions/arrivee.json", M.ARRIVEE)
    ecrire(DEC, {"version": 1, "fichiers": {}, "versions": {}})
    c = M.vue()["comparer"]
    v("page : une carte pour la saison", len(c) == 1 and c[0]["titre"] == "Lost" and len(c[0]["fichiers"]) == 3, c)
    r = poster({"ids": [f["id"] for f in c[0]["fichiers"]][:2], "choix": "garder"})[1]
    os.makedirs(os.path.dirname(choix), exist_ok=True)
    shutil.copyfile(DEC, choix)
    p = b.passer()
    v("deux épisodes gardés, le troisième attend", r["ok"] and len(p["ranges"]) == 2 and len(p["a_preciser"]) == 1 and all("/Lost (2004) {tvdb-301} - Version disque/Season 02/" in y["chemin"] for y in p["ranges"]), p)
    neuf = {k: x for k, x in tele().items() if " - Version disque" in k}
    v("les épisodes d'avant n'ont pas bougé", {k: x for k, x in tele().items() if k not in neuf} == avant)
    fiche = b.POOL + "/tv/Lost (2004) {tvdb-301} - Version disque/tvshow.nfo"
    v("la télé reconnaît le dossier voisin par sa fiche", os.path.exists(fiche) and "themoviedb.org/tv/4607" in open(fiche).read())
    b.lancer("--retour", "dernier")
    v("retour d'un épisode : la fiche reste pour l'autre", os.path.exists(fiche))
    b.lancer("--retour", "dernier")
    v("retour du dernier : la bibliothèque est exactement celle d'avant", tele() == avant and all(os.path.exists(b.A + "/Lost/Saison 2/%02d.mkv" % n) for n in (1, 2, 3)), set(tele()) ^ set(avant))
    v("aucun ordre, seulement des lectures, chez Radarr et Sonarr", {a[0] for a in b.APPELS} == {"GET"}, {a[:2] for a in b.APPELS if a[0] != "GET"})

    # --- secondes copies : preuve ou question
    b.neuf()
    os.environ.update({k: x for k, x in b.bac().items() if k.startswith(("ARRIVEE_", "MEDIA_"))})
    spec = importlib.util.spec_from_file_location("versions_rattacher", STATION + "/versions-rattacher.py")
    V = importlib.util.module_from_spec(spec)
    sys.path.insert(0, STATION)
    spec.loader.exec_module(V)
    AD = V.arrivee()
    films = [b.film(20, 10674, "Mulan", 1998, "/data/trident/films", "Mulan (1998).mkv"), b.film(21, 337401, "Mulan", 2020, "/data/trident/films", "Mulan (2020).mkv"),
             b.film(22, 369972, "First Man", 2018, "/data/trident/films", "First Man (2018).mkv"), b.film(23, 19995, "Avatar", 2009, "/data/trident/films", "Avatar (2009).mkv"),
             b.film(24, 372058, "Your Name.", 2016, "/data/trident/films", "Your Name (2016).mkv")]
    DUREE = {10674: "1:27:51", 337401: "1:55:11", 369972: "2:21:22", 19995: "2:41:52", 372058: "1:46:37"}
    for f in films:
        f["movieFile"]["mediaInfo"] = {"resolution": "1920x1080", "runTime": DUREE[f["tmdbId"]]}
    sec = lambda t: V.secondes(t)
    disque = {}

    def copie(rel, duree, nfo=None):
        q = b.TF + "/" + rel
        os.makedirs(os.path.dirname(q), exist_ok=True)
        with open(q, "wb") as f:
            f.truncate(60_000_000)
        disque[q] = duree
        if nfo:
            ecrire(os.path.splitext(q)[0] + ".nfo", nfo)
        return q
    copie("Vrac/Mulan (1998) 4K.mkv", sec("1:27:49"))
    copie("Vrac/Mulan.avi", sec("1:28:10"))
    copie("Vrac/Mulan (2020).avi", sec("1:28:00"))                       # le nom dit 2020, la durée est celle de 1998
    copie("A/First Man.mkv", sec("2:21:20"), "https://www.themoviedb.org/movie/369972")
    copie("B/Mulan (1998).mkv", sec("1:27:51"), "https://www.themoviedb.org/movie/337401")   # nom et fiche se contredisent
    copie("Vrac/Avatar (2009) 3D.mkv", sec("2:41:50"))
    copie("Vrac/Your Name (2016).mkv", sec("1:20:00"))
    copie("Vrac/Mulan (1998) - trailer.mkv", 120)
    copie("Vrac/Film inconnu (1998).mkv", 5000)
    HOMO = [{"tmdbId": 441705, "title": "Mulan", "year": 1998, "runtime": 50}]
    AD.radarr = lambda ch: films if ch == "/movie" else HOMO if ch.startswith("/movie/lookup") else []
    AD.ffprobe = lambda q, *o, racine=None: ({"format": {"duration": str(disque[q])}, "streams": [{"codec_type": "video", "width": 3840, "height": 2160}, {"codec_type": "audio", "tags": {"language": "fre"}}]}, "")
    AD.APPLIQUER = True
    REG = {"ops": {}}
    avant = b.arbre(b.T + "/trident")

    def rattacher(**k):
        getattr(AD, "_CACHE", {}).clear() if isinstance(getattr(AD, "_CACHE", None), dict) else None
        if k:
            decider(**k)
        return V.passer(AD, REG, force=True)
    ve, ec = rattacher()
    par = lambda L: {y["fichier"]: y for y in L}
    v("preuves : Mulan 1998 et First Man, et rien d'autre", {y["fichier"]: y["tmdb"] for y in ec["relies"]} == {"Mulan (1998) 4K.mkv": 10674, "First Man.mkv": 369972}, ec["relies"])
    Q = par(ec["a_confirmer"])
    v("Mulan sans année : question, jamais une devinette", "Mulan.avi" in Q and "10674" in str(Q["Mulan.avi"]["options"]) and "année" in Q["Mulan.avi"]["phrase"], Q)
    v("Mulan (2020) à la durée de 1998 : jamais relié", "Mulan (2020).avi" not in {y["fichier"] for y in ec["relies"]})
    v("nom et fiche en désaccord : question", "ne disent pas le même film" in Q["Mulan (1998).mkv"]["phrase"], Q.get("Mulan (1998).mkv"))
    v("3D : question", "3D" in Q["Avatar (2009) 3D.mkv"]["phrase"], Q.get("Avatar (2009) 3D.mkv"))
    v("durée éloignée : question", "autre édition" in Q["Your Name (2016).mkv"]["phrase"], Q.get("Your Name (2016).mkv"))
    v("bande-annonce et film inconnu : absents", not {"Mulan (1998) - trailer.mkv", "Film inconnu (1998).mkv"} & (set(Q) | set(par(ec["relies"]))))
    v("liste pour « Tes versions » : chemins de la bibliothèque", sorted(y["fichier"] for L in ve["films"].values() for y in L) == ["/data/trident/films/A/First Man.mkv", "/data/trident/films/Vrac/Mulan (1998) 4K.mkv"], ve)
    HOMO[0]["runtime"] = 88
    ve, ec = rattacher()
    v("homonyme de même durée : plus de preuve", "Mulan (1998) 4K.mkv" in par(ec["a_confirmer"]), ec)
    HOMO[0]["runtime"] = 0
    ve, ec = rattacher()
    v("homonyme de durée inconnue : plus de preuve", "Mulan (1998) 4K.mkv" in par(ec["a_confirmer"]), ec)
    HOMO[0]["runtime"] = 50
    q = Q["Mulan.avi"]
    ve, ec = rattacher(versions={q["id"]: {"choix": 10674, "taille": q["taille"]}})
    v("confirmé par l'utilisateur : relié", par(ec["relies"]).get("Mulan.avi", {}).get("confirme") is True and len(ve["films"]["10674"]) == 2, ec["relies"])
    ve, ec = rattacher(versions={q["id"]: {"choix": 372058, "taille": q["taille"]}})
    v("film non proposé dans le fichier de choix : ignoré", "Mulan.avi" in par(ec["a_confirmer"]))
    y = next(z for z in ec["relies"] if z["fichier"] == "First Man.mkv")
    ve, ec = rattacher(versions={y["id"]: {"choix": "non", "taille": y["taille"]}})
    v("« ce n'est pas ce film » : détaché, et retrouvable", "369972" not in ve["films"] and "First Man.mkv" in par(ec["ecartes"]))
    ve, ec = rattacher(versions={})
    v("choix annulé : relié de nouveau", "369972" in ve["films"])
    v("aucun fichier de films touché", b.arbre(b.T + "/trident") == avant)
    ecrire(M.LIENS, json.dumps(lire(b.DATA + "/fonctions/rattachements.json")))
    v("la page lit ce que la station écrit", len(M.vue()["copies"]["relies"]) == 2 and M.vue()["copies"]["relies"][0]["tmdb"])


try:
    essais_page()
    if "--page-seule" not in A:
        essais_station()
finally:
    shutil.rmtree(D, ignore_errors=True)
print("pwa-disques-20261226 : %d essais bons, %d en échec" % (OK, KO))
sys.exit(1 if KO else 0)
