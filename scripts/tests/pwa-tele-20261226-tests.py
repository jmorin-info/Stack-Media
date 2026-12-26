#!/usr/bin/env python3
"""Lot Télé (26/12/2026) : séries de la bibliothèque de la télé sans identifiant TMDb (series_tele.py) : relevé, fiche, recherche, télé, téléphone, Enfants.
Essai HORS LIGNE : le vrai serveur de l'application tourne dans ce processus sur 127.0.0.1 (ports libres), données dans un dossier temporaire, télé et
services remplacés par des doublures. Aucun ordre à la vraie télé, aucun état vu réel, aucun fichier de la médiathèque lu ni touché.
Usage : python3 -I pwa-tele-20261226-tests.py [DOSSIER_APP] [--vus-appliquer CHEMIN]"""
import base64, copy, importlib.util, json, os, re, shutil, sys, tempfile, threading, time, urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

A = [a for a in sys.argv[1:] if a != "--app"]
ICI = os.path.dirname(os.path.abspath(__file__))
VA = os.path.join(ICI, "..", "vus-appliquer.py")
if "--vus-appliquer" in A:
    i = A.index("--vus-appliquer")
    VA = A[i + 1]
    del A[i:i + 2]
APP = os.path.abspath(A[0] if A else os.path.join(ICI, "..", "..", "config", "demandes", "app"))
D = tempfile.mkdtemp(prefix="pwa-tele-")
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:500]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


# ---------------------------------------------------------------- doublures
VF, KAI = "Naruto VF 1080p (Intégrale) - Version VF", "One Piece"
BASE = "smb://10.0.0.10/trident/series/"
vid = lambda w, h, c="aac": {"video": [{"width": w, "height": h, "codec": "h264"}], "audio": [{"codec": c, "channels": 2, "language": ""}], "subtitle": []}


def ep(i, s, e, titre, f, sd, **k):
    return dict({"episodeid": i, "season": s, "episode": e, "title": titre, "plot": "", "playcount": 0, "lastplayed": "", "resume": {"position": 0, "total": 0}, "runtime": 1400, "file": f, "streamdetails": sd}, **k)


SHOWS = [{"tvshowid": 126, "title": "Naruto (VERSION FR)", "originaltitle": "ナルト", "uniqueid": {"station": "naruto-version-fr"}, "year": 2002, "plot": "Résumé d'essai.", "genre": ["Animation", "Action & Adventure"],
          "art": {"poster": "image://" + urllib.parse.quote(BASE + VF + "/poster.jpg", safe="") + "/", "fanart": "image://" + urllib.parse.quote("https://image.tmdb.org/t/p/original/a.jpg", safe="") + "/"},
          "file": BASE + VF + "/", "mpaa": "Rated 16", "studio": ["TV Tokyo"], "dateadded": "2026-12-25 17:30:00"},
         {"tvshowid": 104, "title": "One Piece Kaï", "originaltitle": "", "uniqueid": {}, "year": 1969, "plot": "", "genre": ["Animation"], "art": {}, "file": BASE + KAI + "/", "mpaa": "", "studio": [], "dateadded": "2026-01-02 10:00:00"},
         {"tvshowid": 50, "title": "Naruto", "uniqueid": {"tmdb": "46260", "tvdb": "78857"}, "year": 2002, "file": BASE + "Naruto/"},
         {"tvshowid": 51, "title": "Suivie par Sonarr", "uniqueid": {"tvdb": "999"}, "year": 2020, "file": BASE + "Suivie/"}]
EPS = {126: [ep(1, 1, 1, "Un", BASE + VF + "/Season 01/Naruto - S01E01.mkv", vid(1920, 1080, "opus"), playcount=1, lastplayed="2026-12-24 20:00:00"),
             ep(2, 1, 2, "Deux", BASE + VF + "/Season 01/Naruto - S01E02.mkv", vid(1920, 1080), resume={"position": 700, "total": 1400}),
             ep(3, 2, 1, "Trois", BASE + VF + "/Season 02/Naruto - S02E01.mp4", vid(640, 480))],
       104: [ep(11, 1, 23, "Arc", BASE + KAI + "/One Piece Kai 23 VOSTFR 720p.mkv", vid(1280, 720)), ep(12, 1, 24, "Perdu", BASE + KAI + "/absent.mkv", vid(1280, 720))],
       50: [ep(21, 1, 1, "Original", BASE + "Naruto/S01E01.mkv", vid(720, 480))], 51: [ep(31, 1, 1, "x", BASE + "Suivie/S01E01.mkv", vid(720, 480))]}
ORDRES, SORTIES, ETAT = [], [], {"eteinte": False, "lecture": False, "profil": "home"}


class Kodi(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        c = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        m, p = c["method"], c.get("params") or {}
        if ETAT["eteinte"]:
            return self.connection.close()
        r = {}
        if m == "VideoLibrary.GetTVShows":
            r = {"tvshows": SHOWS}
        elif m == "VideoLibrary.GetEpisodes":
            r = {"episodes": [y for y in EPS.get(p.get("tvshowid"), []) if "season" not in p or y["season"] == p["season"]]}
        elif m == "Profiles.GetCurrentProfile":
            r = {"label": ETAT["profil"]}
        elif m == "Player.GetActivePlayers":
            r = [{"playerid": 1, "type": "video"}] if ETAT["lecture"] else []
        elif not m.startswith(("VideoLibrary.Get", "JSONRPC", "Player.Get")):
            ORDRES.append((m, p))
            r = "OK"
        repondre(self, {"id": 1, "result": r})


def repondre(h, d):
    b = json.dumps(d).encode()
    h.send_response(200)
    h.send_header("Content-Length", str(len(b)))
    h.end_headers()
    h.wfile.write(b)


class Vide(BaseHTTPRequestHandler):
    """Radarr, Sonarr, TMDb par Radarr… : note tout ce qui est demandé."""
    def log_message(self, *a):
        pass

    def rep(self):
        n = int(self.headers.get("Content-Length") or 0)
        corps = self.rfile.read(n).decode("utf-8", "replace") if n else ""
        SORTIES.append("%s %s %s" % (self.command, self.path, corps))
        repondre(self, [{"id": 7, "tvdbId": 999, "tmdbId": 777, "title": "Suivie par Sonarr", "path": "/data/trident/series/Suivie"}] if self.path.split("?")[0].endswith("/api/v3/series") else [])
    do_GET = do_POST = do_PUT = do_DELETE = rep


def servir(H):
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.server_address[1]


def appel(chemin, corps=None, enfants=False, brut=False):
    e = {"Host": "127.0.0.1:8080", "Authorization": "Basic " + base64.b64encode(b"essai:essai-mdp").decode()}
    if enfants:
        e["Cookie"] = "dprofil=" + serveur.cookie_enfants()
    if corps is not None:
        e.update({"Content-Type": "application/json", "Origin": "http://127.0.0.1:8080", "X-Requested-With": "demandes"})
    r = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT[0], chemin), data=json.dumps(corps).encode() if corps is not None else None, headers=e)
    try:
        with urllib.request.urlopen(r, timeout=30) as f:
            c, t, b = f.status, f.headers.get("Content-Type", ""), f.read()
    except urllib.error.HTTPError as x:
        c, t, b = x.code, x.headers.get("Content-Type", ""), x.read()
    return (c, t, b) if brut else (c, json.loads(b or b"null") if "json" in t else b)


try:
    P_KODI, P_VIDE = servir(Kodi), servir(Vide)
    F, d = "http://127.0.0.1:%d" % P_VIDE, D + "/data"
    os.makedirs(d)
    for k in list(os.environ):
        if k.endswith(("_URL", "_TOKEN", "_KEY", "_PASSWORD")):
            os.environ.pop(k)
    os.environ.update({"DEMANDES_SECRET": "s" * 40, "DEMANDES_API_TOKEN": "j" * 40, "DEMANDES_WEBHOOK_PASSWORD": "w" * 20, "MEDIA_WEB_USER": "essai", "MEDIA_WEB_PASSWORD": "essai-mdp", "RADARR_API_KEY": "x", "SONARR_API_KEY": "x",
                       "DEMANDES_ETAT": d + "/etat.db", "DISPO_ETAT": d + "/dispo.db", "GOUTS_ETAT": d + "/gouts.db", "GOUTS_REGLAGES": d + "/gouts-reglages.json", "GARDER_DIR": d + "/rapatriement", "REPERES_DATA": d, "NOTES_DB": d + "/notes.db",
                       "MOBILE_DATA": d + "/mobile", "SEANCE_DIR": d, "BIBLIOTHEQUE": d + "/library", "FONCTIONS_DOSSIER": d + "/fonctions", "SERIES_RELEVE": d + "/qualite/series-releve.json", "PROFILS_DIR": d + "/profils",
                       "KODI_HOTES": "127.0.0.1", "KODI_PORT": str(P_KODI), "ASSISTANT_SOCK": D + "/non.sock", "TLS_CRT": D + "/non", "TLS_KEY": D + "/non", "BOX_ABSENTE": d + "/box-absente.json", "BOX_REVEIL": d + "/box-reveil.json",
                       "BIBLIO_FOND": "0", "SERIES_TELE_FOND": "0", "SORTIES_FOND": "0", "DISPO_NUIT": "99:99", "DISPO_RECH_FOND": "0"})
    for k in ("RADARR", "SONARR", "OMBI", "PROWLARR", "STREAM", "TRAILERS", "MOBILE_FLUX", "NTFY", "ALLDEBRID"):
        os.environ[k + "_URL"] = F
    sys.path.insert(0, APP)
    sys.dont_write_bytecode = True
    import serveur, mobile, tv, mediatheque, portail
    if not os.path.exists(APP + "/series_tele.py"):
        print("ÉCHEC : series_tele.py absent de " + APP)
        sys.exit(1)
    import series_tele as T
    # médiathèque fabriquée
    DISQUE = D + "/series/"
    for L in EPS.values():
        for y in L:
            ch = DISQUE + y["file"][len(BASE):]
            if "absent" not in ch:
                os.makedirs(os.path.dirname(ch), exist_ok=True)
                with open(ch, "wb") as f:
                    f.truncate(5_000_000)
    with open(DISQUE + VF + "/poster.jpg", "wb") as f:
        f.write(b"\xff\xd8\xff\xe0" + b"0" * 500)
    mobile.RACINES += (DISQUE,)
    mobile.TRADUCTION = (("/data/trident/series/", DISQUE),)
    PORT, vrai = [0], ThreadingHTTPServer

    def lance(a, H):
        s = vrai(("127.0.0.1", 0), H)
        PORT[0] = s.server_address[1]
        return s
    serveur.ThreadingHTTPServer = lance
    __import__("signal").signal = lambda *a: None                             # le serveur tourne ici dans un fil, pas dans le fil principal
    threading.Thread(target=serveur.main, daemon=True).start()
    for _ in range(100):
        if PORT[0]:
            break
        time.sleep(0.1)

    print("== identifiant")
    N, K = T.numero(SHOWS[0]), T.numero(SHOWS[1])
    verifier("stable d'un calcul à l'autre (valeurs figées)", (N, K) == (952265856, 949487712), (N, K))
    verifier("le tvshowid ne compte pas", T.numero(dict(SHOWS[0], tvshowid=9999)) == N)
    verifier("un titre changé ne change rien quand l'uniqueid propre existe", T.numero(dict(SHOWS[0], title="Autre")) == N)
    verifier("jamais dans la plage de TMDb", all(T.BASE <= T.numero({"title": "Essai %d" % i}) < 10 ** 9 for i in range(3000)))
    verifier("une série avec TMDb n'en reçoit pas", T.numero(SHOWS[2]) == 0 and not T.est(46260) and not T.est("abc") and not T.est(None))

    print("== relevé")
    m = T.relever()
    verifier("deux séries relevées (celle de Sonarr et celle avec TMDb écartées)", {x["id"] for x in T.series()} == {N, K}, m)
    verifier("affiche du disque recopiée, image publique gardée", T.trouver(N)["affiche"] == "/w/img/tele-%d-affiche.webp" % N and T.trouver(N)["fond"] == "https://image.tmdb.org/t/p/w1280/a.jpg", T.trouver(N))
    verifier("« 1969 » n'est pas une année", T.trouver(K)["annee"] is None)
    ref = open(T.RELEVE).read()
    sauf = list(SHOWS)
    SHOWS[:] = []
    m = T.relever()
    verifier("bibliothèque vide : relevé gardé", m.startswith("reporté") and open(T.RELEVE).read() == ref, m)
    SHOWS[:] = sauf[:1]
    m = T.relever()
    verifier("bibliothèque à moitié reconstruite : relevé gardé", m.startswith("reporté") and open(T.RELEVE).read() == ref, m)
    SHOWS[:] = sauf
    for k, v, lib in (("lecture", True, "lecture en cours"), ("profil", "Enfants", "profil Enfants de la télé")):
        av = ETAT[k]
        ETAT[k] = v
        verifier(lib + " : rien n'est relevé", T.relever().startswith("reporté"))
        ETAT[k] = av

    print("== médiathèque et recherche")
    titres = {x["id"]: x for x in appel("/w/mediatheque")[1]["titres"]}
    verifier("les deux sont dans Médiathèque", N in titres and K in titres and titres[N]["ti"] == "Naruto (VERSION FR)", list(titres))
    verifier("série entamée, pas encore vue", titres.get(N, {}).get("en") == 1 and titres[N]["v"] is False, titres.get(N))
    ids = lambda q, **k: [x["tmdb"] for x in appel("/w/chercher?q=" + urllib.parse.quote(q), **k)[1]["items"]]
    verifier("recherche : titre, dossier, sans accent, mot partiel", N in ids("naruto") and N in ids("naruto vf") and K in ids("one piece kai") and K in ids("one pie"))
    verifier("recherche : un mot qui n'y est pas", N not in ids("naruto shippuden") and N not in ids("n"))
    r = T.completer({"items": [{"titre": "Naruto", "tmdb": 46260}, {"titre": "Naruto Shippuden", "tmdb": 31910}]}, "naruto", "parent")
    verifier("le titre exact reste en tête", [x["tmdb"] for x in r["items"]] == [46260, N, 31910], r)

    print("== fiche")
    SORTIES.clear()
    c, f = appel("/w/fiche?type=tv&tmdb=%d" % N)
    verifier("fiche complète", c == 200 and f["titre"] == "Naruto (VERSION FR)" and f["resume"] == "Résumé d'essai." and f["code"] == "bib" and f["saisons"] == 2 and f["langue_prevue"] == "Version française", f)
    o = appel("/w/options?type=tv&tmdb=%d" % N)[1]
    verifier("saisons et épisodes, saison en cours ouverte", [x["n"] for x in o["saisons"]] == [1, 2] and o["saison"] == 1 and len(o["episodes"]) == 2, o)
    verifier("aucune demande proposée", not o["telecharger_saison"]["possible"] and not any(e["telecharger"]["possible"] or e["regarder"]["possible"] or e["surveille"] or e["diffuse"] for e in o["episodes"]) and o["trident"])
    verifier("autre saison", [e["titre"] for e in appel("/w/options?type=tv&tmdb=%d&saison=2" % N)[1]["episodes"]] == ["Trois"])
    s = appel("/w/serie/saisons?tmdb=%d" % N)[1]
    verifier("bloc Saisons et épisode suivant", s["ok"] and len(s["saisons"]) == 2 and all(not x["chercher"] for x in s["saisons"]) and s["suivant"] and (s["suivant"]["s"], s["suivant"]["e"], s["suivant"]["entame"]) == (1, 2, True), s)
    v = appel("/w/vus/etat?type=tv&tmdb=%d" % N)[1]
    verifier("vu, en cours, non vu", v["kodi"] and v["connu"] and [v["saisons"]["1"]["episodes"][x]["etat"] for x in "12"] == ["vu", "encours"] and v["saisons"]["2"]["episodes"]["1"]["etat"] == "nonvu", v)
    verifier("reprise au bon endroit", v["serie"]["prochain"]["s"] == 1 and v["serie"]["prochain"]["e"] == 2 and v["serie"]["prochain"]["pct"] == 50, v["serie"])
    c, t, b = appel(f["poster"], brut=True)
    verifier("affiche servie avec son vrai type", c == 200 and t.startswith("image/jpeg") and len(b) == 504, (c, t))
    verifier("image d'un autre nom : refusée", appel("/w/img/tele-900000001-affiche.webp", brut=True)[0] == 404)
    for r in ("/w/versions", "/w/versions-ici", "/w/regarder/versions", "/w/note", "/w/garder-local/etat", "/w/meme-realisateur", "/w/bande-annonce", "/w/regarder"):
        c, x = appel("%s?type=tv&tmdb=%d&saison=1&episode=1&s=1&e=1" % (r, N))
        verifier("%s : réponse neutre" % r, c == 200 and x.get("ok") is False and x.get("sans_tmdb"), (c, x))
    verifier("série disparue de la télé : message, pas d'erreur", "erreur" in appel("/w/fiche?type=tv&tmdb=900000001")[1])
    verifier("le numéro n'est parti vers aucun service", not [x for x in SORTIES if str(N) in x or str(K) in x], SORTIES[:5])

    print("== écritures refusées")
    SORTIES.clear()
    ORDRES.clear()
    for a in ("telecharger", "surveiller", "demander", "ajouter_liste", "retirer_liste", "supprimer"):
        c, x = appel("/w/action", {"action": a, "type": "tv", "tmdb": N, "saison": 1, "titre": "x"})
        verifier("action « %s » refusée" % a, c == 200 and x["ok"] is False and x.get("refuse"), (c, x))
    for r in ("/w/noter", "/w/gouts/geste", "/w/garder-local", "/w/versions-ici", "/w/vus/masquer"):
        c, x = appel(r, {"type": "tv", "tmdb": N, "niveau": "adore", "geste": "pas_pour_moi", "cle": "serie-%d" % N})
        verifier("%s refusé" % r, c in (400, 403, 502) and not (x or {}).get("ok"), (c, x))
    verifier("rien n'est parti", not [x for x in SORTIES if not x.startswith("GET")] and not ORDRES, (SORTIES[:3], ORDRES[:3]))

    print("== lecture sur la télé (fausse télé)")
    c, x = appel("/w/tv", {"action": "lire", "type": "tv", "tmdb": N, "s": 1, "e": 2, "titre": "Naruto"})
    lus = [p for m_, p in ORDRES if m_ == "Player.Open"]
    verifier("le bon épisode de la bibliothèque part", x.get("ok") and len(lus) == 1 and lus[0]["item"] == {"episodeid": 2}, (x, ORDRES))
    ORDRES.clear()
    SHOWS[0]["tvshowid"] = 777
    EPS[777] = EPS.pop(126)
    tv._DERNIER["t"] = 0                                                 # garde « un ordre à la fois » de tv.lire
    c, x = appel("/w/tv", {"action": "lire", "type": "tv", "tmdb": N, "s": 4, "e": 9, "titre": "Naruto"})
    verifier("épisode introuvable : message, aucun repli en streaming", x.get("ok") is False and "ne trouve pas cet épisode" in x["message"] and not ORDRES, (x, ORDRES))

    print("== téléphone")
    eid = o["episodes"][0]["eid"]
    r = mobile._resoudre("ep", eid)
    verifier("l'épisode mène à son fichier", r["s"] == 1 and r["e"] == 1 and mobile.chemin_sur(r["chemin"]).endswith("S01E01.mkv") and r["tmdb"] == N, r)
    try:
        mobile._resoudre("ep", 900000002)
        verifier("numéro d'épisode inconnu refusé", False)
    except mobile.Refus:
        verifier("numéro d'épisode inconnu refusé", True)
    ko = appel("/w/options?type=tv&tmdb=%d" % K)[1]["episodes"]
    verifier("fichier absent du disque : pas de lecture téléphone", ko[0]["fichier"] and ko[1]["fichier"] is None, ko)
    verifier("sous-titres français lus dans le nom", ko[0]["fichier"]["sous_titres"] == ["fre"], ko[0])

    print("== profil Enfants")
    verifier("absentes de Médiathèque", not {N, K} & {x["id"] for x in appel("/w/mediatheque", enfants=True)[1]["titres"]})
    verifier("absentes de la recherche", N not in ids("naruto", enfants=True))
    for r in ("/w/fiche?type=tv&tmdb=%d", "/w/options?type=tv&tmdb=%d", "/w/serie/saisons?tmdb=%d", "/w/vus/etat?type=tv&tmdb=%d"):
        c, x = appel(r % N, enfants=True)
        verifier(r.split("?")[0] + " : rien du titre", "Naruto" not in json.dumps(x, ensure_ascii=False) and not (isinstance(x, dict) and (x.get("saisons") or x.get("episodes"))), (c, x))
    verifier("affiche refusée", appel(f["poster"], enfants=True, brut=True)[0] in (403, 404))
    ORDRES.clear()
    c, x = appel("/w/tv", {"action": "lire", "type": "tv", "tmdb": N, "s": 1, "e": 1}, enfants=True)
    verifier("lecture télé refusée", not ORDRES and not (isinstance(x, dict) and x.get("ok")), (c, x))
    c, x = appel("/w/mobile/info?genre=ep&id=%d" % eid, enfants=True)
    verifier("téléphone refusé", not (isinstance(x, dict) and x.get("ok")), (c, x))

    print("== box éteinte")
    ETAT["eteinte"] = True
    T.oublier()
    for k in ("_MEMO", "_K", "_C"):
        z = getattr(tv, k, None)
        if isinstance(z, dict):
            z.clear() if k == "_MEMO" else None
    verifier("toujours dans Médiathèque", N in {x["id"] for x in appel("/w/mediatheque")[1]["titres"]})
    verifier("fiche et saisons toujours là", appel("/w/fiche?type=tv&tmdb=%d" % N)[1]["titre"] and len(appel("/w/options?type=tv&tmdb=%d" % N)[1]["saisons"]) == 2)
    v = appel("/w/vus/etat?type=tv&tmdb=%d" % N)[1]
    verifier("dernier état vu connu", v["connu"] and v["saisons"]["1"]["vus"] == 1 and v["serie"]["prochain"]["e"] == 2, v)
    verifier("relevé impossible sans perte", len(T.series()) == 2)
    ETAT["eteinte"] = False

    print("== la bibliothèque est refaite (tvshowid changé)")
    T.oublier()
    T.relever()
    verifier("même numéro, même fiche", T.trouver(N) and T.trouver(N)["titre"] == "Naruto (VERSION FR)")

    print("== numéro gardé (lot Fiable) : rien n'est écrit dans Kodi")
    ecritures_kodi = len(ORDRES)
    tab = json.load(open(T.NUMEROS, encoding="utf-8"))["series"] if os.path.exists(T.NUMEROS) else []
    verifier("table voisine du relevé écrite avec les deux numéros actuels", {x["n"] for x in tab} == {N, K} and all(x["chemin"].startswith(BASE) for x in tab), tab)
    eps_k = sorted(y["id"] for y in T.trouver(K)["episodes"])
    table_avant = open(T.NUMEROS, encoding="utf-8").read()
    garde_shows = copy.deepcopy(SHOWS)
    SHOWS[1]["title"] = "One Piece Kai - Édition renommée"
    verifier("série renommée (même dossier) : même numéro", T.numero(SHOWS[1]) == K, T.numero(SHOWS[1]))
    T.relever()
    verifier("relevé après renommage : même fiche, nouveau titre, mêmes numéros d'épisodes",
             T.trouver(K) and T.trouver(K)["titre"] == SHOWS[1]["title"] and sorted(y["id"] for y in T.trouver(K)["episodes"]) == eps_k, T.trouver(K) and T.trouver(K)["titre"])
    SHOWS[1]["file"] = BASE + "One Piece (déplacée)/"
    verifier("puis dossier déplacé (même nom) : même numéro", T.numero(SHOWS[1]) == K)
    T.relever()
    SHOWS[:] = copy.deepcopy(garde_shows)
    intrus = dict(copy.deepcopy(garde_shows[1]), tvshowid=105, file=BASE + "Autre One Piece/")
    verifier("une autre série qui prend l'ancien nom ne vole pas le numéro (déjà attribué)", T.est(T.numero(intrus)) and T.numero(intrus) not in (N, K), T.numero(intrus))
    verifier("la série d'origine (renommée puis déplacée) garde le sien", T.numero(dict(SHOWS[1], title="One Piece Kai - Édition renommée", file=BASE + "One Piece (déplacée)/")) == K)
    SHOWS[0]["title"] = "Naruto renommé"
    verifier("Naruto (uniqueid station) renommé : même numéro", T.numero(SHOWS[0]) == N)
    SHOWS[:] = copy.deepcopy(garde_shows)
    nt = T.NUMEROS
    T.NUMEROS = D + "/absente.json"
    verifier("table absente : le calcul d'origine (952265856, 949487712)", (T.numero(SHOWS[0]), T.numero(SHOWS[1])) == (952265856, 949487712))
    T.NUMEROS = nt
    SHOWS[1]["title"], SHOWS[1]["file"] = "Kaï X", BASE + "Kai X/"
    verifier("limite connue : nom ET dossier changés d'un relevé à l'autre -> nouveau numéro, jamais celui d'une autre", T.est(T.numero(SHOWS[1])) and T.numero(SHOWS[1]) not in (N, K))
    SHOWS[:] = copy.deepcopy(garde_shows)
    with open(T.NUMEROS, "w", encoding="utf-8") as f:
        f.write(table_avant)
    verifier("aucun ordre envoyé à la télé pendant ces essais", len(ORDRES) == ecritures_kodi, ORDRES[ecritures_kodi:])
    T.relever()

    print("== marquer vu sur la station (vus-appliquer.py)")
    src = open(VA, encoding="utf-8").read()
    i, j = src.find("def attribution_tele("), src.find("\n\n\ndef cibles(")
    esp = {"NUMEROS": T.NUMEROS}
    if i > 0:
        exec("import json, re, unicodedata, zlib\n" + src[i:j], esp)
    verifier("vus-appliquer.py connaît le même numéro", i > 0 and [esp["numero_tele"](x) for x in SHOWS[:3]] == [N, K, 0], VA)
    if i > 0:
        tab = json.load(open(T.NUMEROS, encoding="utf-8"))["series"]
        cas = [dict(SHOWS[1], file=BASE + "Autre/"), dict(SHOWS[1], title="Renommée"), dict(SHOWS[1], file=BASE + "Ailleurs/"), dict(SHOWS[1], title="Renommée", file=BASE + "Ailleurs/"),
               dict(SHOWS[0], title="X"), {"title": "Nouvelle série", "file": BASE + "Nouvelle/"}, SHOWS[2], SHOWS[3], {"title": ""}]
        verifier("vus-appliquer.py et l'application : mêmes numéros et mêmes clés, table lue ou passée",
                 [esp["attribution_tele"](x, tab) for x in cas] == [T.attribution(x, tab) for x in cas] and [esp["numero_tele"](x) for x in cas] == [T.numero(x) for x in cas],
                 [(esp["attribution_tele"](x, tab), T.attribution(x, tab)) for x in cas])
        verifier("table illisible : vus-appliquer.py retombe sur le calcul d'origine", esp["attribution_tele"](SHOWS[1], [{"n": "x", "chemin": SHOWS[1]["file"].rstrip("/"), "cle": "station:z"}])[0] == K)

    print("== la page")
    p = open(APP + "/page.html", encoding="utf-8").read()
    verifier("les entrées sans objet sont masquées par un seul attribut", 'toggleAttribute("data-sans-tmdb"' in p and "#fiche[data-sans-tmdb]" in p)
    verifier("design.js et serie.js ne se disputent plus la place sous le bouton", 'su.id==="se-suite"' in open(APP + "/design.js", encoding="utf-8").read())
finally:
    shutil.rmtree(D, ignore_errors=True)
print("\n%d essais, %d échec(s)" % (OK + KO, KO))
sys.stdout.flush()
os._exit(1 if KO else 0)
