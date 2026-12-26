#!/usr/bin/env python3
"""Essais HORS LIGNE des NFO d'épisode écrits par kodi-biblio-file.py et de l'arrêt des remises en file de kodi-rattrapage.py (kodi-nfo-20261225).
Faux Kodi, faux Sonarr et faux Ombi (titres français) HTTP locaux, dossier temporaire : ni la box, ni Sonarr, ni les vrais disques. Le faux Kodi se comporte comme le vrai :
une analyse crée la fiche d'un fichier si son numéro est connu de « TMDb » ou s'il a un NFO d'épisode lisible, sinon il l'ignore sans rien dire.
usage : python3 -I kodi-nfo-test.py    (KODI_NFO_SCRIPTS=dossier : essayer une autre copie des deux scripts)"""
import contextlib, http.server, importlib.util, io, json, os, re, shutil, sys, tempfile, threading, time
import xml.etree.ElementTree as ET
ICI = os.path.dirname(os.path.abspath(__file__))
S = os.path.dirname(ICI)
SRC = os.environ.get("KODI_NFO_SCRIPTS", S)
sys.path[:0] = [S, S + "/qualite"]
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:500] if detail and not cond else ""))


def charger(nom, chemin):
    sp = importlib.util.spec_from_file_location(nom, chemin); m = importlib.util.module_from_spec(sp); sys.modules[nom] = m; sp.loader.exec_module(m); return m


T = tempfile.mkdtemp(prefix="kodi-nfo-essai-")
os.environ["BOX_ABSENCE_INTERRUPTEUR"] = T + "/BOX-ABSENTE"
import lib_commun as lc
lc.env = lambda cle, defaut="", fichiers=None: "essai" if cle.startswith("KODI_WEB_") else defaut
KB = charger("kb_essai", SRC + "/kodi-biblio-file.py")
KR = charger("kr_essai", SRC + "/kodi-rattrapage.py")
SMB, ARR = "smb://10.0.0.10/", "/data/"
RACINES = {"trident/series/": T + "/trident/Séries/", "media/tv/": T + "/library/tv/"}
ARRS = {"trident/series/": ARR + "trident/series/", "media/tv/": ARR + "library/tv/"}


def local(kodi):
    for r, l in RACINES.items():
        if kodi.startswith(SMB + r): return l + kodi[len(SMB + r):]


class Monde:
    """État commun des deux faux serveurs."""
    def __init__(s): s.vider()
    def vider(s):
        s.fiches, s.scans, s.series, s.fichiers, s.episodes, s.tmdb = {}, [], [], {}, {}, set()
        s.lecture_apres_scan = s.lecture = s.sonarr_mort = False; s.sonarr_appels = []; s.n = 0
        s.ombi, s.ombi_appels, s.ombi_pause = None, [], 0
    def scan(s, d):
        s.scans.append(d)
        for base, _, noms in os.walk(local(d)):
            for n in sorted(noms):
                if not n.endswith(".mkv"): continue
                v = os.path.join(base, n); k = d + os.path.relpath(v, local(d))
                m = re.search(r"S(\d+)E(\d+)", n); num = (int(m[1]), int(m[2])); nfo = v[:-4] + ".nfo"
                if k in s.fiches: continue
                if os.path.exists(nfo):
                    e = ET.parse(nfo).getroot(); num = (int(e.findtext("season")), int(e.findtext("episode"))); titre = e.findtext("title")
                elif num in s.tmdb: titre = "TMDb"
                else: continue
                s.n += 1
                s.fiches[k] = {"episodeid": s.n, "file": k, "season": num[0], "episode": num[1], "title": titre, "playcount": 0,
                               "resume": {"position": 0, "total": 0}, "dateadded": "", "lastplayed": "", "tvshowid": 1}
        if s.lecture_apres_scan: s.lecture = True
    def kodi(s, m, p):
        if m == "Player.GetActivePlayers": return [{"playerid": 1}] if s.lecture else []
        if m == "XBMC.GetInfoBooleans": return {"Library.IsScanningVideo": False}
        if m == "VideoLibrary.Scan": s.scan(p["directory"]); return "OK"
        if m == "VideoLibrary.GetMovies": return {"movies": []}
        if m == "VideoLibrary.GetEpisodes":
            d = (p.get("filter") or {}).get("value", ""); return {"episodes": [f for k, f in s.fiches.items() if k.startswith(d)]}
        if m == "VideoLibrary.RemoveEpisode": s.fiches = {k: f for k, f in s.fiches.items() if f["episodeid"] != p["episodeid"]}; return "OK"
        if m == "VideoLibrary.SetEpisodeDetails":
            next(f for f in s.fiches.values() if f["episodeid"] == p["episodeid"]).update({k: v for k, v in p.items() if k != "episodeid"}); return "OK"
        return "pong"
    def sonarr(s, chemin):
        s.sonarr_appels.append(chemin)
        q = re.search(r"seriesId=(\d+)", chemin)
        return s.series if chemin == "/series" else (s.fichiers if chemin.startswith("/episodefile") else s.episodes)[int(q[1])]


M = Monde()
ATTENDRE = time.sleep


class Http(http.server.BaseHTTPRequestHandler):
    def log_message(s, *a): pass
    def rendre(s, o, code=200):
        b = json.dumps(o).encode(); s.send_response(code); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
    def do_POST(s):
        r = json.loads(s.rfile.read(int(s.headers["Content-Length"])))
        if s.path == "/api/v1/token": M.ombi_appels.append(s.path); return s.rendre({"access_token": "jeton"}) if M.ombi is not None else s.rendre({}, 503)
        s.rendre({"jsonrpc": "2.0", "id": 1, "result": M.kodi(r["method"], r.get("params") or {})})
    def do_GET(s):
        if s.path.startswith("/api/v2/Search/tv/moviedb/"):
            M.ombi_appels.append(s.path); ATTENDRE(M.ombi_pause)
            try: return s.rendre({"seasonRequests": M.ombi} if s.headers.get("Authorization") == "Bearer jeton" else {}, 200)
            except OSError: return
        s.rendre({}, 503) if M.sonarr_mort else s.rendre(M.sonarr(s.path))


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Http); threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]
os.environ["KODI_RPC_HOTE"] = "127.0.0.1:%d" % PORT
DATA, JOURNAL = T + "/data", T + "/journal"
KB.HOTES, KB.SONARR, KB.OMBI = ["127.0.0.1:%d" % PORT], "http://127.0.0.1:%d" % PORT, "http://127.0.0.1:%d" % PORT
KB.PILE, KB.FILES, KB.VERROU, KB.JOURNAL, KB.ECHECS = T, [DATA + "/biblio-file.jsonl", DATA + "/biblio-signalements.jsonl"], T + "/KODI-VERROU", JOURNAL, JOURNAL + "/echecs"
KB.NFO_RACINES = [(SMB + r, l) for r, l in RACINES.items()]
KB.KODI_LOCAL = KB.NFO_RACINES
KB.time.sleep = lambda s: None                          # module time partagé : aucune attente dans ce processus
KB.verrous.surveiller = KR.verrous.surveiller = lambda *a, **k: True
KR.FILE, KR.DVERROU, KR.JOURNAL, KR.FAITS = DATA + "/biblio-file.jsonl", T + "/DEMANDES-VERROU", T + "/rattrapage", JOURNAL + "/biblio-file.jsonl.fait-*"
KR.ARR_LOCAL = [(ARRS[r], l) for r, l in RACINES.items()]
NTFY = []
KR.Q.ntfy = lambda *a, **k: NTFY.append(a)
KR.Q.Arr = lambda nom: (lambda methode, chemin, corps=None, delai=0: [] if nom == "radarr" else M.sonarr(chemin))


def neuf():
    for d in ("trident", "library", "data", "journal", "rattrapage"): shutil.rmtree(T + "/" + d, ignore_errors=True)
    for d in list(RACINES.values()) + [DATA, JOURNAL]: os.makedirs(d)
    M.vider(); NTFY.clear()


def serie(racine, nom, numeros, sid=1, lien=True):
    """Série de Sonarr et ses fichiers ; lien=True : lien symbolique vers /mnt/debrid (cible absente de l'hôte). -> chemins Arr"""
    a = ARRS[racine] + nom; M.series.append({"id": sid, "title": nom + " & Cie", "path": a, "tmdbId": 1, "statistics": {"episodeFileCount": len(numeros)}})
    M.fichiers[sid], M.episodes[sid], out = [], [], []
    for i, (s, e) in enumerate(numeros, 1):
        rel = "Season %02d/%s - S%02dE%02d.mkv" % (s, nom, s, e); v = RACINES[racine] + nom + "/" + rel; os.makedirs(os.path.dirname(v), exist_ok=True)
        os.symlink("/mnt/debrid/essai/%d.mkv" % i, v) if lien else open(v, "w").close()
        M.fichiers[sid].append({"id": i, "path": a + "/" + rel, "relativePath": rel, "seasonNumber": s,
                                "dateAdded": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 7200))})
        M.episodes[sid].append({"episodeFileId": i, "seasonNumber": s, "episodeNumber": e, "title": "Titre <%d> & fin" % e, "airDate": "2010-01-21", "overview": "Résumé é", "tvdbId": 1000 + i})
        out.append(a + "/" + rel)
    return out


def file(nouveaux, dossier):
    with open(KB.FILES[0], "a") as f: f.write(json.dumps({"t": 1, "genre": "tv", "dossier": dossier, "nouveaux": nouveaux, "anciens": []}) + "\n")
    vieillir()


def vieillir():
    if os.path.exists(KB.FILES[0]): os.utime(KB.FILES[0], (1, time.time() - 120))


def passage(mod=KB, args=("--appliquer",)):
    o, e = io.StringIO(), io.StringIO(); KB.NFO_ECRITS = 0; KB._OMBI.update(jeton=None, muet=False); vieillir()          # un passage = un processus neuf
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
        if mod is KB: sys.argv = ["essai"] + list(args); code = KB.main()
        else: code = KR.main(list(args))
    return code, o.getvalue(), e.getvalue()


def nfos(): return sorted(os.path.join(b, n) for r in RACINES.values() for b, _, ns in os.walk(r) for n in ns if n.endswith(".nfo"))
def en_file(): return os.path.exists(KB.FILES[0]) and os.path.getsize(KB.FILES[0]) > 0


print("1. numérotation inconnue de TMDb, vidéo = lien vers /mnt/debrid")
for racine in RACINES:
    neuf(); ch = serie(racine, "Naruto", [(7, 1), (7, 2)]); file(ch[:1], ARRS[racine] + "Naruto")
    code, o, e = passage(); n = nfos()
    verif(racine + " : la fiche du nouveau fichier est créée", code == 0 and [f["episode"] for f in M.fiches.values()] == [1], (code, o, e))
    verif(racine + " : NFO de CE fichier seulement (le voisin sans fiche n'en reçoit pas)", len(n) == 1 and n[0].endswith("S07E01.nfo"), n)
    verif(racine + " : une analyse, puis UNE seule autre", M.scans == [SMB + racine + "Naruto/"] * 2, M.scans)
    verif(racine + " : file vide, verrou rendu", not en_file() and not os.path.exists(KB.VERROU))
r = ET.parse(n[0]).getroot()
verif("contenu : titre échappé, saison, épisode, date, identifiant TVDB", (r.findtext("title"), r.findtext("season"), r.findtext("episode"), r.findtext("aired"), r.findtext("uniqueid")) == ("Titre <1> & fin", "7", "1", "2010-01-21", "1001"))
verif("propriétaire de la vidéo (lstat), droits 664", os.lstat(n[0]).st_uid == os.lstat(n[0][:-4] + ".mkv").st_uid and os.stat(n[0]).st_mode & 0o777 == 0o664)
verif("NFO créé noté pour le retour arrière", json.loads(open(JOURNAL + "/nfo-crees.journal").read())["chemin"] == n[0])
neuf(); ch = serie("media/tv/", "Lost", [(4, 13)]); M.episodes[1].append(dict(M.episodes[1][0], episodeNumber=14)); file(ch, ARR + "library/tv/Lost"); passage()
verif("fichier double : un bloc par épisode", open(nfos()[0]).read().count("<episodedetails>") == 2)

print("2. rien à faire")
neuf(); M.tmdb = {(1, 1)}; ch = serie("trident/series/", "Connue", [(1, 1)]); file(ch, ARR + "trident/series/Connue"); passage()
verif("numéro connu de TMDb : fiche TMDb, aucun NFO, une seule analyse, Sonarr non lu", len(M.fiches) == 1 and not nfos() and len(M.scans) == 1 and not M.sonarr_appels)
neuf(); ch = serie("trident/series/", "Voisine", [(1, 1), (1, 2)]); file([], ARR + "trident/series/Voisine"); passage()
verif("fichiers anciens sans fiche, aucun nouveau : aucun NFO", not nfos() and len(M.scans) == 1)
neuf(); ch = serie("trident/series/", "Partie", [(1, 1)]); os.unlink(RACINES["trident/series/"] + "Partie/Season 01/Partie - S01E01.mkv"); file(ch, ARR + "trident/series/Partie"); passage()
verif("vidéo repartie entre-temps : aucun NFO", not nfos() and len(M.scans) == 1)

print("3. NFO déjà présent")
neuf(); ch = serie("trident/series/", "Deja", [(7, 1)]); n = RACINES["trident/series/"] + "Deja/Season 07/Deja - S07E01.nfo"
MOI = "<episodedetails><title>À moi</title><season>7</season><episode>1</episode></episodedetails>"
open(n, "w").write(MOI); file(ch, ARR + "trident/series/Deja"); passage()
verif("NFO existant intact, sa fiche est créée, une analyse", open(n).read() == MOI and [f["title"] for f in M.fiches.values()] == ["À moi"] and len(M.scans) == 1)
os.unlink(n); os.symlink("/mnt/debrid/absent.nfo", n)
verif("NFO = lien cassé : compté comme présent", KB.nfo_chemin(SMB + "trident/series/Deja/Season 07/Deja - S07E01.mkv") is None and os.path.islink(n))
try: KB.ecrire_nfo(n[:-4] + ".mkv", n, "x"); refus = False
except FileExistsError: refus = True
verif("création exclusive : jamais d'écrasement, même en course", refus and os.path.islink(n))
verif("hors des racines : refusé", KB.nfo_chemin(SMB + "media/movies/F/F.mkv") is None and KB.nfo_chemin(SMB + "trident/series/../../x/F.mkv") is None)

print("4. échecs")
neuf(); ch = serie("trident/series/", "Echec", [(7, 1), (7, 2)]); file(ch, ARR + "trident/series/Echec")
vrai = os.chown
def chown(p, u, g):
    if p.endswith("S07E01.nfo"): raise OSError(30, "Read-only file system")
    return vrai(p, u, g)
KB.os.chown = chown; code, o, e = passage(); KB.os.chown = vrai
verif("échec d'écriture : code 0, dit sur la sortie d'erreur", code == 0 and "Read-only file system" in e, (code, e))
verif("échec : aucun NFO incomplet laissé, l'autre fichier est traité", [os.path.basename(x) for x in nfos()] == ["Echec - S07E02.nfo"] and len(M.fiches) == 1)
verif("échec : rien ne revient dans la file, deux analyses au plus", not en_file() and len(M.scans) == 2)
neuf(); ch = serie("trident/series/", "Muet", [(7, 1)]); file(ch, ARR + "trident/series/Muet"); M.sonarr_mort = True; code, o, e = passage()
verif("Sonarr muet : code 0, file vidée, une seule analyse", code == 0 and not en_file() and len(M.scans) == 1 and "503" in e, (code, e))

print("5. pas de boucle")
neuf(); ch = serie("trident/series/", "Boucle", [(7, 1)]); M.scan = lambda d: M.scans.append(d)       # Kodi qui ne crée jamais la fiche
for _ in range(4):
    file(ch, ARR + "trident/series/Boucle"); passage()
verif("fiche jamais créée malgré le NFO : 1 NFO, 2 analyses puis 1 par demande, file vide", len(nfos()) == 1 and len(M.scans) == 5 and not en_file(), M.scans)
del M.scan
neuf(); ch = serie("trident/series/", "Lot", [(7, i) for i in range(1, 8)]); file(ch, ARR + "trident/series/Lot"); KB.NFO_MAX = 3; compte = []
while en_file() and len(compte) < 10:
    passage(); compte.append(len(nfos()))
verif("plafond par passage : 3, 6, 7 puis plus rien en file", compte == [3, 6, 7] and len(M.fiches) == 7, compte)
KB.NFO_MAX = 100
neuf(); ch = serie("trident/series/", "Lecture", [(7, 1)]); file(ch, ARR + "trident/series/Lecture"); M.lecture_apres_scan = True; passage()
verif("lecture démarrée pendant l'analyse : aucun NFO, pas de seconde analyse, fichier gardé en file", not nfos() and len(M.scans) == 1 and en_file())
passage(); verif("lecture en cours : rien n'est tenté", len(M.scans) == 1 and en_file())
M.lecture = M.lecture_apres_scan = False; passage(); verif("après la lecture : NFO et fiche", len(nfos()) == 1 and len(M.fiches) == 1 and not en_file())

print("6. état vu reporté sur le fichier de remplacement")
neuf(); ch = serie("trident/series/", "Vu", [(7, 1)]); vieux = SMB + "trident/series/Vu/Season 07/ancien.mkv"
M.fiches[vieux] = {"episodeid": 900, "file": vieux, "season": 7, "episode": 1, "title": "a", "playcount": 2, "resume": {"position": 33, "total": 99}, "dateadded": "2026-01-01 00:00:00", "lastplayed": "2026-02-02 00:00:00"}
file(ch, ARR + "trident/series/Vu"); passage(); f = list(M.fiches.values())
verif("vu et reprise suivent grâce au NFO", len(f) == 1 and f[0]["playcount"] == 2 and f[0]["resume"]["position"] == 33, f)

print("7. titre français (Ombi)")
def ombi(titre="Le vagabond", date="2010-01-21T00:00:00Z"):         # saison 0, puis 2 épisodes en saison 1 (n° 1, 2) et la suite numérotée en absolu
    e = lambda n, t, d="2009-01-01T00:00:00Z": {"episodeNumber": n, "title": t, "airDate": d}
    return [{"seasonNumber": 2, "episodes": [e(3, titre, date)]}, {"seasonNumber": 0, "episodes": [e(1, "Bonus")]}, {"seasonNumber": 1, "episodes": [e(2, "b"), e(1, "a")]}]
def essai_fr(o, absolu=3, pause=0, numeros=((7, 1),)):
    neuf(); ch = serie("trident/series/", "Fr", list(numeros)); M.ombi, M.ombi_pause = o, pause
    for i, x in enumerate(M.episodes[1]): x["absoluteEpisodeNumber"] = absolu + i if absolu else None
    file(ch, ARR + "trident/series/Fr"); code, o, e = passage(); return code, [ET.parse(n).getroot().findtext("title") for n in nfos()], o + e
verif("rang absolu et date concordants : titre français dans le NFO et la fiche", essai_fr(ombi())[:2] == (0, ["Le vagabond"]) and [f["title"] for f in M.fiches.values()] == ["Le vagabond"])
verif("résumé et identifiant de Sonarr gardés", "Résumé é" in open(nfos()[0]).read() and "1001" in open(nfos()[0]).read())
verif("date différente : titre anglais", essai_fr(ombi(date="2011-05-05T00:00:00Z"))[1] == ["Titre <1> & fin"])
verif("pas de numéro absolu, ou hors liste : titre anglais", essai_fr(ombi(), None)[1] == essai_fr(ombi(), 99)[1] == ["Titre <1> & fin"])
verif("titre générique, vide ou non latin : titre anglais", all(essai_fr(ombi(t))[1] == ["Titre <1> & fin"] for t in ("Épisode 3", "Episode 3", "", "ナルト")))
code, t, o = essai_fr(None, numeros=((7, 1), (7, 2)))
verif("Ombi en panne : titres anglais, code 0, UN seul essai, deux analyses", (code, len(t), len(M.ombi_appels), len(M.scans)) == (0, 2, 1, 2) and "titres français indisponibles" in o, (code, t, o, M.ombi_appels))
KB.OMBI_DELAI = 0.3; t0 = time.time(); code, t, o = essai_fr(ombi(), pause=1.5); KB.OMBI_DELAI = 8
verif("Ombi trop lent : abandon au délai, titre anglais", code == 0 and t == ["Titre <1> & fin"] and time.time() - t0 < 1.4, (code, t, time.time() - t0))
essai_fr(ombi(), numeros=((7, 1), (7, 2), (7, 3)))
verif("une série : un jeton et une lecture d'Ombi pour tous ses fichiers", len(M.ombi_appels) == 2, M.ombi_appels)

print("8. rattrapage")
neuf(); ch = serie("trident/series/", "Rat", [(7, i) for i in range(1, 26)])
code, o, e = passage(KR, ["--rattraper"])
verif("jamais analysés : remis en file, code 0", code == 0 and "25 ajout(s)" in o and en_file(), (code, o))
verif("liste : 20 lignes et plafond annoncé", o.count("  manque :") == 20 and "plafonnée à 20 lignes sur 25" in o, o)
def fait(quand):
    os.replace(KB.FILES[0], JOURNAL + "/biblio-file.jsonl.fait-" + time.strftime("%Y%m%d-%H%M%S", time.localtime(quand)))
fait(time.time() - 1000); code, o, e = passage(KR, ["--rattraper"])
verif("analysés une fois sans résultat : une dernière remise, mais code 3", code == 3 and "25 ajout(s)" in o and "25 absent(s) DÉJÀ" in o and "25 épisode(s) sans NFO" in o, (code, o))
fait(time.time() - 500); code, o, e = passage(KR, ["--rattraper"])
verif("analysés deux fois : plus remis en file, code 3", code == 3 and not en_file() and "rien remis en file" in o, (code, o))
code, o, e = passage(KR, ["--verifier"])
verif("observation : code 3 et notification « déjà analysé(s) »", code == 3 and "25 déjà analysé(s)" in NTFY[-1][1], NTFY)
der = json.loads(open(KR.JOURNAL + "/" + os.listdir(KR.JOURNAL)[0]).read().splitlines()[-1])
verif("journal : liste complète, champ « deja »", len(der["manquants"]) == 25 and der["deja"] == 25)
for x in os.listdir(JOURNAL): os.rename(JOURNAL + "/" + x, JOURNAL + "/biblio-file.jsonl.fait-20200101-00000%d" % len(x[-1:]))
code, o, e = passage(KR, ["--rattraper"])
verif("analyse antérieure à l'import (même nom) : ne compte pas", code == 0 and "25 ajout(s)" in o, (code, o))
passage(); code, o, e = passage(KR, ["--rattraper"])
verif("bout en bout : la file remise est réparée, plus aucun absent, code 0", code == 0 and "; 0 absents" in o and len(M.fiches) == 25, (code, o))

srv.shutdown(); shutil.rmtree(T, ignore_errors=True)
print("=> %d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
