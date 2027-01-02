#!/usr/bin/env python3
"""Essais HORS LIGNE de « Choisir la version » (pwa-versions-20261222). Aucun accès à la vraie pile, au débrideur ni à la box :
faux Radarr / Sonarr / Prowlarr / débrideur en mémoire, faux media-stream HTTP sur 127.0.0.1 (port libre), dossiers temporaires.
  A. analyse de 32 noms de release réels (noms_reels.py) et règles (langue, box, recommandation, tri) ;
  B. module versions.py (routes, recherche en fond, cache, plafond, profil Enfants, prendre / garder / regarder, aucun secret renvoyé) ;
  C. scripts/versions-prendre.py (prise, import manuel « pas une mise à niveau », vérification, garder mon choix, retour, refus) ;
  D. media-stream : ?hash= (version choisie : cache vérifié, sans plafond de taille, jamais listée par /cache).
usage : python3 -I versions-tests.py [-v]     code de retour 0 si tout est vert."""
import http.server, importlib.util, json, os, shutil, socket, sys, tempfile, threading, time, types

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")   # essais-racine-20261227 : racine essayable (arbre de travail), défaut inchangé
APP = PILE + "/config/demandes/app"
VERBEUX = "-v" in sys.argv
OK, KO = [0], []


def verif(cond, libelle):
    if cond:
        OK[0] += 1
        if VERBEUX:
            print("  ok  " + libelle)
    else:
        KO.append(libelle)
        print("  KO  " + libelle)


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(spec)
    sys.modules[nom] = m
    spec.loader.exec_module(m)
    return m


TMP = tempfile.mkdtemp(prefix="versions-tests-")
os.environ["DEMANDES_ETAT"] = TMP + "/data/etat.db"
os.makedirs(TMP + "/data", exist_ok=True)
sys.path.insert(0, APP)
sys.path.insert(0, ICI)
import versions_lib as V   # noqa: E402
import noms_reels          # noqa: E402

# ================================================================ A. analyse
print("A. analyse des noms de release")
for (nom, res, src, dv, h10p, audio, can, lang, grp, ed, serv, ad) in noms_reels.NOMS:
    a = V.analyser(nom)
    obt = (a["res"], a["source"], a["dv"], a["hdr10p"], a["audio"], a["canaux"], V.langues_txt(a["langues"], "eng"), a["groupe"], a["edition"], a["service"], a["ad"])
    att = (res, src, dv, h10p, audio, can, lang, grp, ed, serv, ad)
    verif(obt == att, "analyse « %s »%s" % (nom[:60], "" if obt == att else " : obtenu %r" % (obt,)))
verif(V.analyser("Fury 2014 PROPER UHD BluRay 2160p TrueHD Atmos 7 1 DV HEVC REMUX-FraMeSToR")["titre_court"] == "4K Remux · Dolby Vision P7 · TrueHD Atmos", "titre court remux DV P7")
verif(V.analyser("Film.2020.2160p.UHD.BluRay.REMUX.DV.FEL.HDR10.TrueHD.Atmos.7.1.HEVC-X")["tier"] == 100.0, "remux DV FEL = rang 100")
verif(V.analyser("Film.2020.MULTI.1080p.WEB.AV1.Opus-X")["codec"] == "AV1", "AV1 reconnu")
verif(V.compat_box(V.analyser("Film.2020.MULTI.1080p.WEB.AV1.Opus-X"))["niveau"] == "non", "AV1 : pas lisible par la box")
verif(V.compat_box(V.analyser("Film.2020.MULTI.2160p.BluRay.REMUX.DV.HDR10.TrueHD.7.1-X", 80e9, 120))["niveau"] == "attention", "remux 80 Go en 2 h : débit très élevé signalé")
verif(any("HDR10" in n for n in V.compat_box(V.analyser("Hanna.S01.MULTI.VFF.2160p.WEB.HDR10Plus.EAC3.5.1.H265-Skav"))["notes"]), "HDR10+ : affiché en HDR10 sur la TV LG")
verif(V.compat_box(V.analyser("Film.2020.3D.HSBS.1080p.BluRay-X"))["niveau"] == "non", "3D refusée")
verif(V.analyser("x", 60e9, 100)["debit"] == 80.0, "débit moyen 60 Go / 100 min = 80 Mb/s")
verif(V.langue_regle(V.analyser("Film.2020.VFF.1080p.BluRay.x264-X"), "eng", ["Drama"])[0] == "hors", "titre étranger en VF seule : hors règles")
verif(V.langue_regle(V.analyser("Film.2020.VOSTFR.1080p.WEB.x264-X"), "eng", ["Drama"])[0] == "conforme", "VOSTFR conforme (prise de vues réelle)")
verif(V.langue_regle(V.analyser("Film.2020.FRENCH.1080p.WEB.x264-X"), "fre", ["Comedy"])[0] == "conforme", "film français en VF : conforme")
verif(V.langue_regle(V.analyser("Anime.2020.VOSTFR.1080p.WEB.x264-X"), "jpn", ["Animation"])[0] == "conforme", "animé VOSTFR conforme")
verif(V.langue_regle(V.analyser("Anime.2020.VFF.1080p.WEB.x264-X"), "jpn", ["Animation"])[0] == "hors", "animé VF seule : hors règles")
verif(V.langue_regle(V.analyser("Cartoon.2020.1080p.WEB.x264-X"), "eng", ["Animation"])[0] == "acceptable", "dessin animé VO seule : acceptable")
verif(V.langue_regle(V.analyser("Cartoon.2020.MULTI.1080p.WEB.x264-X"), "eng", ["Animation"])[0] == "conforme", "dessin animé MULTi : conforme")
vs = [{"id": "a", "cache": "oui", "langue_niveau": "conforme", "compat": {"niveau": "ok"}, "tier": 80, "audio_rang": 6, "score": 10, "taille": 70e9},
      {"id": "b", "cache": "non", "langue_niveau": "conforme", "compat": {"niveau": "ok"}, "tier": 100, "audio_rang": 6, "score": 99, "taille": 90e9},
      {"id": "c", "cache": "oui", "langue_niveau": "hors", "compat": {"niveau": "ok"}, "tier": 90, "audio_rang": 6, "score": 50, "taille": 80e9},
      {"id": "d", "cache": "local", "langue_niveau": "conforme", "compat": {"niveau": "ok"}, "tier": 60, "audio_rang": 2, "score": 0, "taille": 20e9, "actuelle": True},
      {"id": "e", "cache": "oui", "langue_niveau": "conforme", "compat": {"niveau": "non"}, "tier": 95, "audio_rang": 6, "score": 0, "taille": 30e9}]
verif(V.recommander(vs) == "a", "recommandée : prête, conforme, lisible, meilleure image (pas la plus grosse hors cache, ni la VF seule, ni l'AV1)")
verif([v["id"] for v in V.trier(vs, "taille")] == ["b", "c", "a", "e", "d"], "tri par taille décroissante")
verif(V.trier(vs, "qualite")[0]["id"] == "b", "tri par qualité")
verif(V.rejets_fr(["Not enough seeders: 0. Minimum seeders: 1", "HDTV-2160p is not wanted in profile"]) == ["Trop rare pour arriver vite.", "Pas dans la qualité voulue."], "rejets traduits")


# ================================================================ B. module versions.py (faux services)
print("B. module versions.py")


class Erreur(Exception):
    pass


HASH_A = "a" * 40      # remux 4K DV, C411, en cache
HASH_B = "b" * 40      # remux FEL, C411, PAS en cache
HASH_C = "c" * 40      # WEB, C411, en cache, VF seule
RELEASES = [
    {"title": "Tears.of.Steel.2012.MULTI.2160p.UHD.BluRay.REMUX.DV.HDR10.TrueHD.Atmos.7.1.HEVC-GRP", "size": 60e9, "indexer": "C411 (Prowlarr)", "indexerId": 2,
     "guid": "https://c411.example/t/1?secret=NEPASFUIR", "downloadUrl": "http://prowlarr:9696/2/download?apikey=CLEAPI&link=x", "infoHash": HASH_A,
     "protocol": "torrent", "quality": {"quality": {"name": "Remux-2160p", "resolution": 2160}}, "languages": [{"name": "French"}, {"name": "English"}],
     "customFormatScore": 4200, "rejections": [], "approved": True, "seeders": 12, "age": 3, "mappedMovieId": 1096},
    {"title": "Tears.of.Steel.2012.2160p.UHD.BluRay.REMUX.DV.FEL.HDR10.TrueHD.Atmos.7.1.HEVC-FEL", "size": 80e9, "indexer": "C411 (Prowlarr)", "indexerId": 2,
     "guid": "g2", "downloadUrl": "http://prowlarr:9696/2/download?apikey=CLEAPI", "infoHash": HASH_B, "protocol": "torrent",
     "quality": {"quality": {"name": "Remux-2160p", "resolution": 2160}}, "languages": [{"name": "English"}], "customFormatScore": 6000,
     "rejections": ["Not enough seeders: 0. Minimum seeders: 1"], "approved": False, "seeders": 0, "mappedMovieId": 1096},
    {"title": "Tears.of.Steel.2012.VFF.1080p.WEB.H264-VF", "size": 3e9, "indexer": "C411 (Prowlarr)", "indexerId": 2, "guid": "g3", "infoHash": HASH_C,
     "protocol": "torrent", "quality": {"quality": {"name": "WEBDL-1080p", "resolution": 1080}}, "languages": [{"name": "French"}], "customFormatScore": -300,
     "mappedMovieId": 1096},
    {"title": "Tears of Steel 2012 2160p WEB H265-CLASSiCALUHD", "size": 1.5e9, "indexer": "TorrentLeech (Prowlarr)", "indexerId": 1, "guid": "g4",
     "downloadUrl": "http://prowlarr:9696/1/download?apikey=CLEAPI&link=y", "infoHash": "", "protocol": "torrent",
     "quality": {"quality": {"name": "WEBDL-2160p", "resolution": 2160}}, "languages": [{"name": "English"}], "mappedMovieId": 1096},
    {"title": "Tears.of.Steel.2012.1080p.WEB.AV1.Opus-AV", "size": 0.8e9, "indexer": "C411 (Prowlarr)", "indexerId": 2, "guid": "g5", "infoHash": "d" * 40,
     "protocol": "torrent", "quality": {"quality": {"name": "WEBDL-1080p", "resolution": 1080}}, "languages": [{"name": "English"}], "mappedMovieId": 1096},
]
FILM = {"id": 1096, "tmdbId": 133701, "title": "Tears of Steel", "year": 2012, "runtime": 12, "originalLanguage": {"name": "English"},
        "genres": ["Science Fiction"], "tags": [], "hasFile": True, "path": "/data/library/movies/Tears of Steel (2012)",
        "movieFile": {"id": 1148, "relativePath": "Tears of Steel (2012) [WEBDL-1080p][Vorbis][VP8].webm", "size": 571346576,
                      "path": "/data/library/movies/Tears of Steel (2012)/Tears of Steel (2012) [WEBDL-1080p][Vorbis][VP8].webm",
                      "quality": {"quality": {"name": "WEBDL-1080p", "resolution": 1080}},
                      "mediaInfo": {"audioCodec": "Vorbis", "audioChannels": 2, "audioLanguages": "und", "videoCodec": "VP8", "resolution": "1920x800",
                                    "runTime": "12:14", "videoDynamicRangeType": "", "subtitles": ""}}}
APPELS = {"http": [], "ad_prets": [], "kodi": [], "stream": []}
PROVENANCE = {"v": "H"}


class FauxDispo(types.ModuleType):
    Erreur = Erreur

    def titres_arr(self, genre):
        return [FILM] if genre == "movie" else []

    def meta(self, genre, tmdb):
        return {"titre": "Film absent", "annee": 2020, "langue": "en", "genres": ["Drame"]}

    def ad_prets(self, hashes):
        APPELS["ad_prets"].append(list(hashes))
        return {h for h in hashes if h in (HASH_A, HASH_C, "d" * 40)}

    def requetes(self, m, genre):
        return ["Film absent 2020"]

    def prowlarr_chercher(self, q, idx, cats):
        return []

    def correspond(self, *a):
        return True, "film"

    def hash_depuis_torrent(self, r):
        return "e" * 40


def faux_http(base, chemin, methode="GET", corps=None, entetes=None, delai=30):
    APPELS["http"].append((methode, chemin))
    if chemin.startswith("/api/v3/release?movieId=1096"):
        time.sleep(0.3)
        return [dict(r) for r in RELEASES]
    raise Erreur("inattendu " + chemin)


def faux_arr(genre, chemin, methode="GET", corps=None):
    if chemin == "tag":
        return [{"id": 3, "label": "dv-fel"}]
    raise Erreur("inattendu " + chemin)


opt = types.ModuleType("options")
opt._FLUX, opt._LOCK, opt.TTL_FLUX = {}, threading.Lock(), 2400
opt.provenance = lambda chemin: PROVENANCE["v"]
sys.modules["options"] = opt


class Injoignable(Exception):
    pass


tvm = types.ModuleType("tv")
tvm.Injoignable = Injoignable
tvm.LECTURE = {"pid": None}
tvm.lecteur = lambda: (tvm.LECTURE["pid"], None)
tvm.rpc = lambda m, p=None, delai=4: APPELS["kodi"].append((m, p))
sys.modules["tv"] = tvm


class FauxStream(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        APPELS["stream"].append((self.path, self.headers.get("Authorization")))
        b = json.dumps({"ok": True, "url": "https://cdn.exemple.invalid/f.mkv", "release": "x", "taille": 60e9}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


def port_libre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


PS = port_libre()
srv = http.server.ThreadingHTTPServer(("127.0.0.1", PS), FauxStream)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["STREAM_URL"] = "http://127.0.0.1:%d" % PS
os.environ["STREAM_API_TOKEN"] = "jeton-de-test-0123456789abcdef0123456789"
os.environ["VERSIONS_RECH_HEURE"] = "3"
versions = charger("versions", APP + "/versions.py")
versions.veilleur = lambda: None
versions.init({"log": lambda m: print("    [journal] " + m) if VERBEUX else None, "arr": faux_arr, "http": faux_http, "RADARR": ("http://radarr", "K"), "SONARR": ("http://sonarr", "K"),
               "Erreur": Erreur, "dispo": FauxDispo("dispo"), "journaliser": lambda *a: None, "ntfy": lambda *a, **k: None})


class Requete:
    def __init__(self, meth, chemin, corps=None, api=False, enfants=False, origine=True):
        self.path, self.meth, self._c, self.api, self.enf, self.orig = chemin, meth, corps, api, enfants, origine
        self.headers = {"X-Requested-With": "demandes", "Content-Type": "application/json"}
        self.code, self.rep = None, None

    def autorise_api(self):
        return self.api

    def exiger_web(self):
        return True

    def profil_impose(self):
        return "enfants" if self.enf else None

    def origine_ok(self):
        return self.orig

    def corps_json(self):
        return dict(self._c or {})

    def envoyer(self, code, corps, type_="application/json"):
        self.code, self.rep = code, corps


def appel(meth, chemin, corps=None, **k):
    r = Requete(meth, chemin, corps, **k)
    versions.route(r, meth, chemin.split("?")[0])
    return r


r = appel("GET", "/w/versions?type=movie&tmdb=133701", enfants=True)
verif(r.code == 403, "profil Enfants : accès refusé (page)")
r = appel("GET", "/api/versions?type=movie&tmdb=133701&profil=enfants", api=True)
verif(r.code == 403, "profil Enfants : accès refusé (box)")
r = appel("GET", "/api/versions?type=movie&tmdb=133701")
verif(r.code == 401, "box sans jeton : 401")
r = appel("GET", "/w/versions?type=movie&tmdb=133701")
verif(r.code == 200 and r.rep["etat"] == "recherche", "première ouverture : « recherche en cours » immédiate")
verif(any(v.get("actuelle") for v in r.rep["versions"]), "la version actuelle est affichée pendant la recherche")
t0 = time.time()
while time.time() - t0 < 10:
    r = appel("GET", "/w/versions?type=movie&tmdb=133701")
    if r.rep["etat"] != "recherche":
        break
    time.sleep(0.1)
verif(r.rep["etat"] == "pret", "recherche terminée : état « pret »")
L = {v["nom"][:40]: v for v in r.rep["versions"]}
verif(len(r.rep["versions"]) == 6, "6 versions : 1 actuelle + 5 trouvées")
va = next(v for v in r.rep["versions"] if v["nom"].endswith("HEVC-GRP"))
vb = next(v for v in r.rep["versions"] if v["nom"].endswith("HEVC-FEL"))
vc = next(v for v in r.rep["versions"] if v["nom"].endswith("H264-VF"))
vt = next(v for v in r.rep["versions"] if "CLASSiCALUHD" in v["nom"])
vav1 = next(v for v in r.rep["versions"] if "AV1" in v["nom"])
vact = next(v for v in r.rep["versions"] if v.get("actuelle"))
verif(va["cache"] == "oui" and vb["cache"] == "non" and vc["cache"] == "oui", "cache du débrideur : prête / pas prête")
verif(vt["cache"] == "inconnu", "TorrentLeech sans empreinte : cache inconnu (vérification à la demande)")
verif(vav1["compat"]["niveau"] == "non", "AV1 signalé illisible par la box")
verif(not any("d" * 40 in h for x in APPELS["ad_prets"] for h in x), "AV1 illisible : cache non interrogé")
verif(va["recommandee"] and not vb["recommandee"], "recommandée = remux DV prêt (pas le FEL hors cache)")
verif(r.rep["versions"][0]["id"] == va["id"], "la recommandée en tête de liste")
verif(va["titre_court"] == "4K Remux · Dolby Vision · TrueHD Atmos" and va["langues"] == "VF + VO", "titre court et langues lisibles")
verif(vc["langue_niveau"] == "hors", "VF seule d'un film étranger : hors règles")
verif(vact["cache"] == "local" and vact["provenance"] == "H" and vact["audio"] == "Vorbis", "actuelle : données réelles (mediaInfo), fichier disque")
verif(vb["rejets"] == ["Trop rare pour arriver vite."], "rejets de Radarr traduits")
verif(va["score"] == 4200, "score de la maison (Radarr)")
texte = json.dumps(r.rep)
verif("guid" not in texte and "apikey" not in texte.lower() and "NEPASFUIR" not in texte and "downloadUrl" not in texte, "aucun lien d'indexeur ni clé dans la réponse")
n_http = len(APPELS["http"])
appel("GET", "/w/versions?type=movie&tmdb=133701")
verif(len(APPELS["http"]) == n_http, "cache 15 min : pas de seconde recherche")
appel("GET", "/w/versions?type=movie&tmdb=133701&rafraichir=1")
verif(len(APPELS["http"]) == n_http, "« actualiser » refusé avant 5 min")
cle = r.rep["cle"]
# regarder
rp = appel("POST", "/w/versions/regarder", {"cle": cle, "vid": vb["id"]})
verif(rp.rep["ok"] is False and "pas prête" in rp.rep["message"], "regarder une version pas prête : refus expliqué")
rp = appel("POST", "/w/versions/regarder", {"cle": cle, "vid": va["id"]})
verif(rp.rep.get("ok") and rp.rep["lien"].startswith("/w/flux/"), "regarder (téléphone) : lien de lecture temporaire" + ("" if rp.rep.get("ok") else " %r" % rp.rep))
verif(APPELS["stream"] and ("hash=" + HASH_A) in APPELS["stream"][-1][0] and APPELS["stream"][-1][1].startswith("Bearer "), "media-stream appelé avec CETTE release (hash) et le jeton")
verif(len(opt._FLUX) == 1 and list(opt._FLUX.values())[0][0].startswith("https://cdn."), "lien de flux enregistré (URL débridée gardée côté serveur)")
verif("cdn.exemple" not in json.dumps(rp.rep), "l'URL débridée ne part pas vers la page")
tvm.LECTURE["pid"] = 1
rp = appel("POST", "/w/versions/regarder", {"cle": cle, "vid": va["id"], "ou": "tv"})
verif(rp.rep.get("confirmer") and not APPELS["kodi"], "TV qui lit déjà : confirmation demandée, rien n'est envoyé")
tvm.LECTURE["pid"] = None
rp = appel("POST", "/w/versions/regarder", {"cle": cle, "vid": va["id"], "ou": "tv"})
verif(APPELS["kodi"] and APPELS["kodi"][-1][0] == "Player.Open" and "/w/flux/" in APPELS["kodi"][-1][1]["item"]["file"], "TV : Player.Open sur le lien de flux")
rp = appel("POST", "/api/versions/regarder", {"cle": cle, "vid": va["id"]}, api=True)
verif(rp.rep.get("lien_box", "").startswith("http://10.0.0.10:8480/w/flux/") and len(APPELS["kodi"]) == 1, "box (jeton) : lien absolu, aucune commande Kodi")
rp = appel("POST", "/w/versions/regarder", {"cle": cle, "vid": va["id"]}, origine=False)
verif(rp.code == 403, "POST sans Origin autorisée : refus")
# prendre
rp = appel("POST", "/w/versions/prendre", {"cle": cle, "vid": vb["id"]})
verif(rp.rep["ok"] is False and "pas prête" in rp.rep["message"], "prendre une version pas prête : refus")
rp = appel("POST", "/w/versions/prendre", {"cle": cle, "vid": va["id"]})
verif(rp.rep.get("confirmer_disque") and not os.listdir(versions.FILE), "fichier réel actuel : confirmation explicite exigée, aucun ticket")
rp = appel("POST", "/w/versions/prendre", {"cle": cle, "vid": va["id"], "confirme_disque": True})
fics = os.listdir(versions.FILE)
verif(rp.rep.get("ok") and len(fics) == 1, "prendre confirmé : un ticket déposé")
tk = json.load(open(os.path.join(versions.FILE, fics[0])))
verif(tk["hash"] == HASH_A and tk["guid"].startswith("https://c411") and tk["garder"] is True and tk["actuelles"][0]["provenance"] == "H", "ticket complet (guid gardé côté station, garder par défaut)")
rp = appel("POST", "/w/versions/prendre", {"cle": cle, "vid": va["id"], "confirme_disque": True})
verif(rp.rep["ok"] is False and "déjà en cours" in rp.rep["message"], "un seul changement à la fois par titre")
# garder
rp = appel("POST", "/w/versions/garder", {"cle": cle, "garder": True})
verif(rp.rep.get("ok") and "movie:1096" in json.load(open(versions.CHOIX)), "garder mon choix : choix.json (id Radarr)")
r = appel("GET", "/w/versions?type=movie&tmdb=133701")
verif(r.rep["garder"] is True, "la vue montre « garder mon choix » actif")
appel("POST", "/w/versions/garder", {"cle": cle, "garder": False})
c_, versions.cible = versions.cible, (lambda f: lambda *x: dict(f(*x), actuelles=[]))(versions.cible); rs = appel("POST", "/w/versions/garder", {"cle": cle, "garder": True}); versions.cible = c_
verif(rs.rep["ok"] is False and "aucun fichier" in rs.rep["message"], "« garder » sans fichier : refusé par la page, rien déposé")
verif("movie:1096" not in json.load(open(versions.CHOIX)), "libérer le choix")
# vérifier une release TorrentLeech, me prévenir
rp = appel("POST", "/w/versions/verifier", {"cle": cle, "vid": vt["id"]})
verif(rp.rep.get("ok") and rp.rep["cache"] == "non", "vérifier TorrentLeech : une prise, résultat du cache")
rp = appel("POST", "/w/versions/prevenir", {"cle": cle, "vid": vb["id"]})
verif(rp.rep.get("ok") and HASH_B in json.load(open(versions.VEILLE)), "me prévenir : release surveillée")
# plafond horaire
versions._RECH[:] = [time.time()] * 3
FILM2 = dict(FILM, id=2, tmdbId=99, hasFile=False, movieFile=None)
FauxDispo.titres_arr = lambda self, g: [FILM, FILM2]
r = appel("GET", "/w/versions?type=movie&tmdb=99")
verif(r.rep["etat"] == "limite" and "Trop de recherches" in r.rep["message"], "plafond horaire atteint : état « limite », message clair")
rq = appel("POST", "/w/versions/prendre", {"cle": "movie:x", "vid": "zz"})
verif(rq.code == 400, "clé invalide : 400")


# ================================================================ C. scripts/versions-prendre.py
print("C. versions-prendre.py")
os.environ["VERSIONS_DONNEES"] = TMP + "/data/versions"
sys.argv = [sys.argv[0]]
W = charger("versions_prendre", PILE + "/scripts/versions-prendre.py")
Q = W.Q
ECRITS = []


class FauxRadarr:
    def __init__(self):
        self.film = json.loads(json.dumps(FILM))
        self.film["monitored"] = True
        self.queue = []
        self.prises = []
        self.commandes = []
        self.suppr = []

    def __call__(self, methode, chemin, corps=None, delai=300):
        ECRITS.append((methode, chemin))
        if methode == "GET" and chemin == "/movie/1096":
            return json.loads(json.dumps(self.film))
        if methode == "PUT" and chemin == "/movie/1096":
            self.film["monitored"] = corps["monitored"]
            return corps
        if methode == "GET" and chemin.startswith("/parse"):   # erreurs-optimisation 856fe8c : la prise vérifie le titre de la sortie
            return {"movie": {"id": 1096, "tmdbId": 133701, "title": "Tears of Steel"}}
        if methode == "POST" and chemin == "/release":
            self.prises.append(corps)
            return {}
        if methode == "GET" and chemin.startswith("/queue"):
            return {"records": self.queue}
        if methode == "GET" and chemin.startswith("/manualimport"):
            return [{"path": "/data/library/dl/Tears.of.Steel.mkv", "size": 60e9, "quality": {"quality": {"name": "Remux-2160p"}}, "languages": [{"name": "French"}]}]
        if methode == "POST" and chemin == "/command":
            self.commandes.append(corps)
            if corps["name"] == "ManualImport":
                self.queue = []
                self.film["movieFile"] = {"id": 2000, "relativePath": "Tears of Steel (2012) [Remux-2160p].mkv", "size": 60.5e9,
                                          "mediaInfo": {"resolution": "3840x1600", "audioLanguages": "fre/eng"}}
            return {}
        if methode == "DELETE":
            self.suppr.append(chemin)
            return None
        raise AssertionError("appel inattendu %s %s" % (methode, chemin))


RAD = FauxRadarr()
Q.Arr = lambda service: RAD
CACHE = {"v": True}
Q.en_cache_alldebrid = lambda h: CACHE["v"]
NOTIFS = []
Q.ntfy = lambda *a, **k: NOTIFS.append(a)
import ameliorer as AM   # noqa: E402
AM.quota_ok = lambda r, s, i: (True, 0)
W.CHOIX = TMP + "/data/versions/choix.json"
json.dump({}, open(W.CHOIX, "w"))
W.passage()
tk = json.load(open(os.path.join(W.FILE, fics[0])))
verif(tk["etat"] == "envoye" and RAD.prises == [{"guid": tk["guid"], "indexerId": 2}], "prise de CETTE release (guid, indexeur)")
verif(RAD.film["movieFile"]["id"] == 1148, "l'ancienne version reste en place pendant le téléchargement")
RAD.queue = [{"downloadId": HASH_A.upper(), "trackedDownloadState": "importBlocked", "status": "completed", "size": 60e9, "sizeleft": 0,
              "statusMessages": [{"messages": ["Not an upgrade for existing movie file"]}]}]
W.passage()
tk = json.load(open(os.path.join(W.FILE, fics[0])))
verif(tk["etat"] == "import" and RAD.commandes and RAD.commandes[-1]["name"] == "ManualImport" and RAD.commandes[-1]["files"][0]["movieId"] == 1096,
      "« pas une mise à niveau » : import manuel du fichier choisi")
W.passage()
tk = json.load(open(os.path.join(W.FILE, fics[0])))
verif(tk["etat"] == "fini" and tk["nouveaux"] == [2000], "nouvelle version vérifiée : fini")
verif(RAD.film["monitored"] is False and "movie:1096" in json.load(open(W.CHOIX)), "garder mon choix : film non surveillé + choix.json")
verif(json.load(open(W.ETAT))["movie:1096"]["monitored"] is True, "surveillance d'avant notée pour le retour")
verif(NOTIFS and NOTIFS[-1][0] == "Nouvelle version en place", "notification de fin")
verif(not RAD.suppr, "aucune suppression par le script (Radarr met l'ancienne à la corbeille à l'import)")
# retour
corb = TMP + "/corbeille/radarr/Tears of Steel (2012)"
os.makedirs(corb)
ancien = corb + "/Tears of Steel (2012) [WEBDL-1080p][Vorbis][VP8].webm"
open(ancien, "w").write("x")
W.CORBEILLE = {"movie": TMP + "/corbeille/radarr", "tv": TMP + "/corbeille/sonarr"}
W.HOTE = (("/data/library", TMP + "/bib"),)
W.retour(tk["id"], False)
verif(os.path.exists(ancien) and not RAD.suppr, "retour en lecture seule : rien ne bouge")
W.retour(tk["id"], True)
verif(RAD.suppr == ["/moviefile/2000"] and os.path.exists(TMP + "/bib/movies/Tears of Steel (2012)/Tears of Steel (2012) [WEBDL-1080p][Vorbis][VP8].webm"),
      "retour : nouvelle version à la corbeille, ancienne remise dans le dossier du film")
verif(RAD.commandes[-1] == {"name": "RescanMovie", "movieId": 1096} and RAD.film["monitored"] is True and "movie:1096" not in json.load(open(W.CHOIX)),
      "retour : nouvelle analyse du dossier, surveillance et choix d'avant")
# refus et échec
def ticket(**k):
    t = dict({"id": "t-%d" % len(os.listdir(W.FILE)), "action": "prendre", "cle": "movie:133701", "genre": "movie", "arr_id": 1096, "guid": "g", "indexerId": 2,
              "hash": HASH_A, "release": "x", "taille": 1e9, "etat": "demande", "quand": int(time.time()), "actuelles": [{"fichier_id": 1148, "provenance": "A"}]}, **k)
    json.dump(t, open(os.path.join(W.FILE, t["id"] + ".json"), "w"))
    return t["id"]


n_prises = len(RAD.prises)
i1 = ticket(actuelles=[{"fichier_id": 1148, "provenance": "H"}])
W.passage()
verif(json.load(open(os.path.join(W.FILE, i1 + ".json")))["etat"] == "refuse" and len(RAD.prises) == n_prises, "fichier réel sans confirmation : refus, aucune prise")
CACHE["v"] = False
i2 = ticket()
W.passage()
verif(json.load(open(os.path.join(W.FILE, i2 + ".json")))["etat"] == "echec" and len(RAD.prises) == n_prises, "plus en cache : échec, ancienne version intacte")
i3 = ticket(simulation=True)
W.passage()
verif(json.load(open(os.path.join(W.FILE, i3 + ".json")))["etat"] == "fini" and len(RAD.prises) == n_prises, "ticket d'essai (simulation) : rien envoyé")
RAD.film["monitored"] = True
i4 = ticket(action="garder", cle="movie:133701")
W.passage()
verif(RAD.film["monitored"] is False, "ticket « garder » : film non surveillé")
i5 = ticket(action="liberer", cle="movie:133701")
W.passage()
verif(RAD.film["monitored"] is True, "ticket « libérer » : surveillance d'avant")
# 02/01/2027 : « garder » sans fichier coupait le suivi, et le film n'arrivait jamais
mf_, RAD.film["hasFile"], RAD.film["movieFile"] = RAD.film.get("movieFile"), False, None
json.dump({"movie:1096": {}}, open(W.CHOIX, "w")); i6 = ticket(action="garder", cle="movie:133701")
W.passage()
t6 = json.load(open(os.path.join(W.FILE, i6 + ".json")))
verif(RAD.film["monitored"] is True and t6["etat"] == "fini" and "aucun fichier" in t6["message"] and json.load(open(W.CHOIX)) == {}, "« garder » sans fichier : film toujours suivi, choix retiré")
RAD.film["hasFile"], RAD.film["movieFile"] = True, mf_
EPS = [{"id": i, "seasonNumber": 1, "episodeNumber": i, "monitored": True, "hasFile": i == 1} for i in (1, 2, 3)]; PUTS = []
api_, W.api = W.api, lambda g: lambda m, c, corps=None, delai=300: PUTS.append(corps) if m == "PUT" else json.loads(json.dumps(EPS))
W.surveiller({"genre": "tv", "arr_id": 77, "s": 1}, True); verif(PUTS == [{"episodeIds": [1], "monitored": False}], "« garder » une saison incomplète : seuls les épisodes présents quittent le suivi")
W.surveiller({"genre": "tv", "arr_id": 77, "s": 1}, False); verif(PUTS[-1] == {"episodeIds": [1], "monitored": True}, "« libérer » la saison : état d'avant")
n_ = len(PUTS); W.surveiller({"genre": "tv", "arr_id": 77, "s": 1, "e": 2}, True); verif(len(PUTS) == n_, "« garder » un épisode absent : toujours suivi")
W.api = api_
# garde dans ameliorer / qualite-audit
import choix_manuel as CMm   # noqa: E402
CMm.FICHIER = W.CHOIX
json.dump({"movie:5": {}, "tv:7:2:3": {}}, open(W.CHOIX, "w"))
verif(CMm.film_protege(5) and not CMm.film_protege(6), "choix_manuel : film protégé")
verif(CMm.saison_protegee(7, 2) and not CMm.saison_protegee(7, 1), "choix_manuel : saison protégée par un épisode choisi")


# ================================================================ D. media-stream ?hash=
print("D. media-stream : version choisie")
os.environ["STREAM_ETAT"] = TMP + "/stream.db"
S = charger("stream_serveur", PILE + "/config/stream/app/serveur.py")
AD = {"magnets": [], "suppr": [], "ready": True}


def faux_ad(chemin, donnees=None):
    if chemin == "/v4/magnet/upload":
        return {"magnets": [{"hash": HASH_A, "id": 77, "ready": AD["ready"]}]}
    if chemin == "/v4/magnet/files":
        return {"magnets": [{"files": [{"n": "Film", "e": [{"n": "Film.2160p.REMUX.mkv", "s": int(90e9), "l": "https://alldebrid.example/f/1"},
                                                            {"n": "sample.mkv", "s": 100, "l": "https://alldebrid.example/f/2"}]}]}]}
    if chemin == "/v4/link/unlock":
        return {"link": "https://cdn.example/film.mkv", "filename": "Film.2160p.REMUX.mkv", "filesize": int(90e9)}
    raise AssertionError(chemin)


S.ad = faux_ad
S.ad_magnets = lambda: AD["magnets"]
S.ad_supprimer = lambda i: AD["suppr"].append(i)
d = S.resoudre_hash("movie", 133701, 0, 0, HASH_A, "film")
verif(d["ok"] and d["url"].startswith("https://cdn.") and d["taille"] == int(90e9), "version choisie de 90 Go : servie (pas de plafond de taille)")
verif(S.cache_public({"type": ["movie"], "tmdb": ["133701"]})["items"] == [], "jamais listée par /cache (la page garde « la meilleure version »)")
AD["ready"] = False
S.cache_oublier("hash:movie:133701:0:0:" + HASH_A)
try:
    S.resoudre_hash("movie", 133701, 0, 0, HASH_A, "film")
    verif(False, "version pas prête : refus")
except S.Erreur as ex:
    verif(ex.code == 404 and 77 in AD["suppr"], "version pas prête : refus 404, magnet de test supprimé")

shutil.rmtree(TMP, ignore_errors=True)
srv.shutdown()
print("%d vérifications vertes, %d rouges" % (OK[0], len(KO)))
sys.exit(1 if KO else 0)
