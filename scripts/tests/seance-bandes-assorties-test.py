#!/usr/bin/env python3
"""Essais hors Kodi de service.seance.cinema 1.4.0 : bandes-annonces choisies selon le film lancé (C.bandes_choisies), une seule liste pour main.py et service.py.
Faux xbmc, VRAI code du kit ; aucun accès à la box ni au réseau ; manifeste et titres fabriqués.
usage : python3 -I scripts/tests/seance-bandes-assorties-test.py [dossier du kit]   (code 0 = tout passe)"""
import importlib.util, json, os, runpy, shutil, sys, tempfile, time, types
import xml.etree.ElementTree as ET
KIT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "plan", "am6b", "kit"))
AD = os.path.join(KIT, "service.seance.cinema")
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="seance-assorties-")


class E:
    pass


def film(i, **kw):
    d = {"movieid": i, "title": "Film%d" % i, "file": "smb://h/media/Film%d/F.mkv" % i, "runtime": 7200, "resume": {"position": 0, "total": 0}, "streamdetails": {},
         "art": {}, "uniqueid": {"tmdb": str(500 + i)}, "genre": ["Horror"], "setid": 0, "mpaa": "R"}
    d.update(kw); return d


def neuf(**kw):
    E.rpc, E.joue, E.liste, E.props, E.notifs, E.posts, E.dirs = [], [], [], {}, [], [], []
    E.video = False; E.profil = "home"; E.reglages = {}; E.films = {7: film(7)}; E.station = True; E.lent = 0; E.casse = False; E.vide = False; E.infos = {}
    for f in ("etat.json", "manifeste.json"):
        if os.path.exists(TMP + "/" + f): os.remove(TMP + "/" + f)
    for k, v in kw.items(): setattr(E, k, v)


class ListItem:
    def __init__(self, label="", label2="", path="", offscreen=False): self.p, self.path = {}, path
    def getVideoInfoTag(self):
        class T:
            def __getattr__(s, n): return lambda *a: None
        return T()
    def setProperty(self, k, v): self.p[k] = v
    def setArt(self, a): pass
    def setContentLookup(self, b): pass
    def setLabel(self, l): pass
    def addContextMenuItems(self, l): pass
class PlayList:
    def __init__(self, i): pass
    def clear(self): E.liste.clear()
    def unshuffle(self): pass
    def add(self, u, li=None): E.liste.append((u, li))
    def size(self): return len(E.liste)
class Player:
    def play(self, x=None, li=None): E.joue.append(list(E.liste))
class Monitor:
    def waitForAbort(self, t=0): return False
    def abortRequested(self): return False
def rpc(t):
    q = json.loads(t); m, p = q["method"], q["params"]; E.rpc.append((m, p)); r = {}
    if m == "VideoLibrary.GetMovieDetails":
        if E.casse and "genre" in p["properties"]: raise RuntimeError("JSON-RPC cassé")
        if E.lent and "genre" in p["properties"]: time.sleep(E.lent)
        if E.vide and "genre" in p["properties"]: return json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        r = {"moviedetails": E.films[p["movieid"]]} if p["movieid"] in E.films else {}
    elif m == "VideoLibrary.GetEpisodeDetails": r = {"episodedetails": {"file": "smb://h/e.mkv", "resume": {"position": 0}, "title": "Pilote", "showtitle": "Série"}}
    elif m == "Player.GetActivePlayers": r = [{"playerid": 1, "type": "video"}]
    elif m == "Player.GetItem": f = E.films[7]; r = {"item": {"type": "movie", "id": 7, "file": f["file"], "title": f["title"], "resume": {"position": 0}}}
    elif m == "Player.GetProperties": r = {"playlistid": 0, "position": 0}
    elif m == "Playlist.Add": E.liste.append((p["item"], None))
    return json.dumps({"jsonrpc": "2.0", "id": 1, "result": r})
class Window:
    def __init__(self, i=0): pass
    def setProperty(self, k, v): E.props[k] = v
    def getProperty(self, k): return E.props.get(k, "")
    def clearProperty(self, k): E.props.pop(k, None)
class Dialog:
    def select(self, t, l, **k): return -1
    def notification(self, *a): E.notifs.append(a[1])
class Addon:
    def __init__(self, i=None): pass
    def getSettingBool(self, k): return E.reglages.get(k, DEF[k])
    def getSettingInt(self, k): return E.reglages.get(k, DEF[k])
    def getSetting(self, k): return "/inexistant/" if k == "dossier_local" else ""
    def getAddonInfo(self, k): return ""
DEF = {}
for s in ET.parse(AD + "/resources/settings.xml").iter("setting"):
    d = s.findtext("default"); DEF[s.get("id")] = {"boolean": lambda x: x == "true", "integer": lambda x: int(x)}.get(s.get("type"), str)(d) if d is not None else None
xbmc = types.SimpleNamespace(LOGINFO=1, LOGWARNING=2, LOGERROR=3, PLAYLIST_VIDEO=1, log=lambda *a: None, executebuiltin=lambda c, a=False: None, executeJSONRPC=rpc,
                             getCondVisibility=lambda c: E.video, getInfoLabel=lambda k: E.profil if k == "System.ProfileName" else "", PlayList=PlayList, Player=Player,
                             Monitor=Monitor, sleep=lambda ms: None)
xbmcplugin = types.SimpleNamespace(setContent=lambda *a: None, addDirectoryItem=lambda h, u, li, d=False: E.dirs.append(u), endOfDirectory=lambda *a, **k: None)
sys.modules.update(xbmc=xbmc, xbmcgui=types.SimpleNamespace(ListItem=ListItem, Window=Window, Dialog=Dialog, WindowXMLDialog=object),
                   xbmcvfs=types.SimpleNamespace(translatePath=lambda p: TMP + "/", exists=lambda p: p.startswith("smb://")), xbmcaddon=types.SimpleNamespace(Addon=Addon), xbmcplugin=xbmcplugin)
sys.path.insert(0, AD + "/resources/lib")
import seance_commun as C      # noqa: E402
C.station_joignable = lambda m, d=0: E.station
n = 0


def ok(c, m):
    global n
    n += 1
    if not c:
        print("ÉCHEC :", m, flush=True); shutil.rmtree(TMP, ignore_errors=True); os._exit(1)


# 6 bandes du manifeste : les 4 premières ne vont pas avec un film d'horreur ; l'horreur est en 5e et 6e position (anglais ou français selon le cas)
def item(i, genres, **kw):
    d = {"type": "movie", "tmdb_id": 100 + i, "cle": "movie:%d" % (100 + i), "titre": "BA%d" % i, "genres": genres, "duree_s": 100, "chemin_smb": "smb://h/media/seance/%d.mkv" % i}
    d.update(kw); return d
GEN = [["Comédie"], ["Animation"], ["Drame"], ["Aventure"], ["Horreur", "Thriller"], ["Horreur"]]
def manifeste(genres=GEN, **kw):
    mer = time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))
    m = {"semaine": "2027-S01", "mercredi": mer, "_recu": time.time(), "clips": {}, "demos": [], "items": [item(i, g) for i, g in enumerate(genres)]}
    m.update(kw); return m
def lancer(q, m=None, **kw):
    r = dict({"jour": 2, "carton": False, "ouverture": False, "intro": False}, **kw.pop("reglages", {})); neuf(reglages=r, **kw)
    if m is not False: json.dump(m or manifeste(), open(TMP + "/manifeste.json", "w"))
    sys.argv = ["plugin://service.seance.cinema/", "-1", "?" + q]
    runpy.run_path(AD + "/main.py", run_name="__main__")
def bas(liste): return [u.rsplit("/", 1)[-1][:-4] for u, _ in liste if isinstance(u, str) and "/seance/" in u]        # numéros des bandes jouées
def etat(): return json.load(open(TMP + "/etat.json")) if os.path.exists(TMP + "/etat.json") else {}
def hebdo(nb=4, m=None): return [x["chemin_smb"].rsplit("/", 1)[-1][:-4] for x in C.bandes(m or manifeste(), nb)]
def genre_rpc(): return [p for m, p in E.rpc if m == "VideoLibrary.GetMovieDetails" and "genre" in p["properties"]]

# ---- 1. choix assorti au film (action=film, bouton Lecture)
lancer("action=film&movieid=7")
ok(len(E.joue) == 1 and len(bas(E.joue[0])) == 4 and sorted(bas(E.joue[0])[-2:]) == ["4", "5"], "film d'horreur (genre Kodi anglais « Horror ») : les 2 bandes d'horreur juste avant le film, 4 en tout : %s" % bas(E.joue[0]))
ok(bas(E.joue[0]) != hebdo()[:2], "différent des premières du manifeste")
ok(etat()["choix"]["film"] == "movieid:7" and etat()["choix"]["semaine"] == "2027-S01" and len(etat()["choix"]["cles"]) == 4, "choix gardé avec la semaine et le film")
ok(len(genre_rpc()) == 1, "une seule lecture locale du film (JSON-RPC) : %s" % genre_rpc())
ok(etat()["semaine_vue"] == "2027-S01" and etat()["recentes"] == etat()["choix"]["cles"], "séance notée vue, bandes passées gardées")
# ---- 2. film lancé exclu
m = manifeste(); m["items"][4]["tmdb_id"] = 507; m["items"][4]["cle"] = "movie:507"       # la bande du film lancé (tmdb 507 = Film7)
lancer("action=film&movieid=7", m=m)
ok("4" not in bas(E.joue[0]) and "5" in bas(E.joue[0]), "la bande-annonce du film lancé n'est pas jouée avant lui : %s" % bas(E.joue[0]))
# ---- 3. bandes récentes évitées
neuf(); C.ecrire("etat.json", {"recentes": ["movie:105"], "semaine_vue": "2026-S52"}); json.dump(manifeste(), open(TMP + "/manifeste.json", "w"))
sys.argv = ["x", "-1", "?action=film&movieid=7"]; runpy.run_path(AD + "/main.py", run_name="__main__")
ok("5" not in bas(E.joue[0]) and "4" in bas(E.joue[0]), "une bande passée lors d'une séance récente est évitée : %s" % bas(E.joue[0]))
ok(etat()["recentes"][-1] == "movie:105" and "movie:104" in etat()["recentes"], "anciennes et nouvelles gardées")
e = {"semaine_vue": "x", "recentes": ["a%d" % i for i in range(40)], "choix": {"semaine": "2027-S01", "cles": ["movie:100", "movie:101"]}}; neuf(); C.ecrire("etat.json", e)
C.marquer_vue({"semaine": "2027-S01"}); r = etat()["recentes"]
ok(len(r) == C.RECENTES_MAX and r[:2] == ["movie:100", "movie:101"], "liste des récentes bornée à %d : %d" % (C.RECENTES_MAX, len(r)))
C.marquer_vue({"semaine": "2027-S02"}); ok(etat()["recentes"] == r, "les bandes d'une autre semaine que le choix gardé ne sont pas ajoutées")
# ---- 4. genres français / anglais des deux côtés
ok(C.genres_fr(["Science Fiction", "Horror", "Drame", "TV Movie", "Sci-Fi", "Inconnu"]) == ["Science-Fiction", "Horreur", "Drame", "Téléfilm", "Science-Fiction", "Inconnu"], "table des genres : %s" % C.genres_fr(["Science Fiction", "Horror"]))
lancer("action=film&movieid=7", films={7: film(7, genre=["Horreur"])}); ok(len(bas(E.joue[0])) == 4 and sorted(bas(E.joue[0])[-2:]) == ["4", "5"], "Kodi en français, manifeste en français : %s" % bas(E.joue[0]))
m = manifeste([["Comedy"], ["Animation"], ["Drama"], ["Adventure"], ["Horror", "Thriller"], ["Horror"]])
lancer("action=film&movieid=7", m=m, films={7: film(7, genre=["Horreur"])}); ok(len(bas(E.joue[0])) == 4 and sorted(bas(E.joue[0])[-2:]) == ["4", "5"], "manifeste en anglais, Kodi en français : %s" % bas(E.joue[0]))
lancer("action=film&movieid=7", m=m); ok(len(bas(E.joue[0])) == 4 and sorted(bas(E.joue[0])[-2:]) == ["4", "5"], "anglais des deux côtés : %s" % bas(E.joue[0]))
lancer("action=film&movieid=7", films={7: film(7, genre=["Science Fiction"])}, m=manifeste([["Comédie"], ["Animation"], ["Drame"], ["Aventure"], ["Science-Fiction"], ["Science-Fiction", "Action"]]))
ok(len(bas(E.joue[0])) == 4 and sorted(bas(E.joue[0])[-2:]) == ["4", "5"], "« Science Fiction » (Kodi) = « Science-Fiction » (manifeste) : %s" % bas(E.joue[0]))
# ---- 5. saga : la bande de la même saga passe en premier (champ facultatif du manifeste)
m = manifeste(); m["items"][2]["saga"] = 9
lancer("action=film&movieid=7", m=m, films={7: film(7, genre=[], setid=9)}); ok("2" in bas(E.joue[0])[-2:] and len(bas(E.joue[0])) == 4, "saga (au plus près du film, complétée à 4) : %s" % bas(E.joue[0]))
# ---- 6. replis : 1.3.0 exact
def identique(q="action=film&movieid=7", **kw):
    lancer(q, **kw); return bas(E.joue[0]) == hebdo() and bas(E.joue[0]) == ["0", "1", "2", "3"]
ok(identique(reglages={"assorties": False}) and not genre_rpc(), "réglage coupé : les 4 premières du manifeste, aucune lecture du film")
ok(identique(casse=True), "JSON-RPC en erreur : comme la 1.3.0")
ok(identique(vide=True), "film illisible : comme la 1.3.0")
sys.modules["bandes_annonces"] = None; ok(identique(), "module illisible (import impossible) : comme la 1.3.0"); del sys.modules["bandes_annonces"]
lire_vrai = C.lire_film; C.lire_film = lambda f: (_ for _ in ()).throw(ValueError("x")); ok(identique(), "exception dans le choix : comme la 1.3.0"); C.lire_film = lire_vrai
ok(identique(profil="Invité"), "profil sans nom adulte connu (garde de choisir) : comme la 1.3.0")
for g in ("Familial", "Animation", "Family"):
    lancer("action=film&movieid=7", m=manifeste([["Horreur"], ["Thriller"], ["Comédie"], ["Drame"], ["Aventure"], ["Animation"]]), films={7: film(7, genre=[g])}); ok(E.joue and bas(E.joue[0]) and not set(bas(E.joue[0])) & {"0", "1"} and len(bas(E.joue[0])) == 4, "film %s : ni horreur ni thriller avant lui, 4 bandes : %s" % (g, bas(E.joue[0])))
lancer("action=film&movieid=7", films={7: film(7, genre=["Inconnu"])}); ok(len(bas(E.joue[0])) == 4, "genre inconnu partout : quand même 4 bandes")
m = manifeste([[], [], [], [], [], []]); lancer("action=film&movieid=7", m=m); ok(bas(E.joue[0]) == ["0", "1", "2", "3"], "manifeste sans aucun genre : liste hebdomadaire")
m = manifeste(); m["items"] = m["items"][:1]; lancer("action=film&movieid=7", m=m); ok(bas(E.joue[0]) == ["0"], "une seule bande au manifeste : elle passe")
# ---- 7. tout écarté : hebdomadaire sans le film, jamais zéro bande ni le film lui-même
m = manifeste(); m["items"] = m["items"][:2]; m["items"][0]["tmdb_id"] = 507; m["items"][0]["cle"] = "movie:507"
lancer("action=film&movieid=7", m=m); ok(bas(E.joue[0]) == ["1"], "seule autre bande : elle passe, pas celle du film : %s" % bas(E.joue[0]))
neuf(); C.ecrire("etat.json", {"recentes": ["movie:10%d" % i for i in range(6)], "semaine_vue": "2026-S52"}); json.dump(manifeste(), open(TMP + "/manifeste.json", "w"))
sys.argv = ["x", "-1", "?action=film&movieid=7"]; runpy.run_path(AD + "/main.py", run_name="__main__")
ok(len(bas(E.joue[0])) == 4, "toutes récentes : la liste hebdomadaire plutôt que zéro bande : %s" % bas(E.joue[0]))
# ---- 8. Enfants : aucune séance, aucun choix
lancer("action=film&movieid=7", profil="Enfants"); ok(not E.joue and not genre_rpc() and not etat().get("choix"), "Enfants : film direct, rien lu ni choisi")
neuf(profil="Enfants"); ok(C.bandes_choisies(manifeste(), {"movieid": 7}, 4) == [] and not genre_rpc(), "Enfants : bandes_choisies ne rend aucune bande")
# ---- 9. épisode et séance libre : liste hebdomadaire
lancer("action=episode&episodeid=3"); ok(bas(E.joue[0]) == ["0", "1", "2", "3"] and not genre_rpc(), "épisode : hebdomadaire, aucune lecture de film")
lancer("action=jouer"); ok(bas(E.joue[0]) == ["0", "1", "2", "3", "4", "5"] and not genre_rpc(), "séance libre (bouton) : toute la liste hebdomadaire")
lancer("action=jouer&depuis=2"); ok(bas(E.joue[0]) == ["2", "3", "4", "5"], "« à partir d'ici » : index sur la liste hebdomadaire")
# ---- 10. index du menu : la rangée et « + Ma liste » visent la même bande
import urllib.parse as up
sys.modules["xbmcplugin"] = xbmcplugin
lancer("")
vus = [u for u in E.dirs if u.startswith("smb://")]
ok([u.rsplit("/", 1)[-1][:-4] for u in vus] == ["0", "1", "2", "3", "4", "5"], "menu : liste hebdomadaire : %s" % vus)
for i in (0, 4, 5):
    C.appeler = lambda ch, corps=None, delai=8: E.posts.append(corps) or {"ok": True}
    lancer("action=liste_ajouter&i=%d" % i); ok(E.posts and E.posts[0]["tmdb"] == 100 + i, "« + Ma liste » de la rangée n°%d vise la bande n°%d (tmdb %s)" % (i, i, E.posts))
# ---- 11. « Séance » à la demande : assorties, film lancé exclu ; réglage coupé = 1.3.0
m = manifeste(); m["items"][5]["tmdb_id"] = 507; m["items"][5]["cle"] = "movie:507"
lancer("action=seance&movieid=7", m=m); ok("4" in bas(E.joue[0]) and "5" not in bas(E.joue[0]), "à la demande : assorties, sans la bande du film : %s" % bas(E.joue[0]))
lancer("action=seance&movieid=7", m=m, reglages={"assorties": False}); ok(bas(E.joue[0]) == ["0", "1", "2", "3"] and not genre_rpc(), "à la demande, réglage coupé : 1.3.0")
m2 = manifeste(); m2["items"][0]["tmdb_id"] = 507
lancer("action=seance&movieid=7", m=m2, reglages={"assorties": False}); ok(bas(E.joue[0]) == ["1", "2", "3", "4"], "à la demande, réglage coupé : la bande du film reste exclue comme en 1.3.0 : %s" % bas(E.joue[0]))
lancer("action=seance&movieid=7", profil="Enfants"); ok(not E.joue and not genre_rpc(), "à la demande, Enfants : le film")
# ---- 12. nombre
lancer("action=film&movieid=7", reglages={"nombre": 2}); ok(bas(E.joue[0]) == ["4", "5"], "nombre = 2 : %s" % bas(E.joue[0]))
lancer("action=film&movieid=7", reglages={"nombre": 6}); ok(len(bas(E.joue[0])) == 6 and sorted(bas(E.joue[0])[-2:]) == ["4", "5"], "nombre = 6 : tenu, l'assorti au plus près du film : %s" % bas(E.joue[0]))
# ---- 13. un passage par semaine, station, due fondé sur le manifeste
lancer("action=film&movieid=7"); ok(len(E.joue) == 1, "première fois : séance")
sys.argv = ["x", "-1", "?action=film&movieid=7"]; e = etat(); E.joue.clear(); E.rpc.clear(); runpy.run_path(AD + "/main.py", run_name="__main__")
ok(not E.joue and not genre_rpc() and etat()["semaine_vue"] == "2027-S01", "deuxième film de la semaine : pas de séance, aucun choix calculé")
lancer("action=film&movieid=7", station=False); ok(not E.joue and not genre_rpc(), "station éteinte : film direct")
lancer("action=film&movieid=7", m=manifeste([["Horreur"]] * 2)); ok(len(E.joue) == 1, "« due » vient du manifeste")
neuf(); json.dump({"semaine": "2027-S01", "items": []}, open(TMP + "/manifeste.json", "w")); sys.argv = ["x", "-1", "?action=film&movieid=7"]; runpy.run_path(AD + "/main.py", run_name="__main__")
ok(not E.joue, "manifeste sans bande : pas de séance")
# ---- 14. mémorisation : même liste pour main.py et service.py, sans relire le film
lancer("action=film&movieid=7")
liste_main = bas(E.joue[0]); E.rpc.clear()
ok(C.bandes_choisies(manifeste(), {"movieid": 7}, 4) and bas([(x["chemin_smb"], None) for x in C.bandes_choisies(manifeste(), {"movieid": 7}, 4)]) == liste_main and not genre_rpc(), "deuxième appel pour le même film : liste mémorisée, aucune relecture")
ok(C.bandes_choisies(manifeste(), {"movieid": 7}, 2) != C.bandes_choisies(manifeste(), {"movieid": 7}, 4), "autre nombre : autre choix")
neuf(); e = {"choix": {"semaine": "2026-S52", "film": "movieid:7", "nombre": 4, "cles": ["movie:100"]}}; C.ecrire("etat.json", e)
neuves = bas([(x["chemin_smb"], None) for x in C.bandes_choisies(manifeste(), {"movieid": 7}, 4)]); ok(len(neuves) == 4 and sorted(neuves[-2:]) == ["4", "5"], "mémoire d'une autre semaine ignorée")
# service : intercepter()
sp = importlib.util.spec_from_file_location("svc", AD + "/service.py"); svc = importlib.util.module_from_spec(sp); sp.loader.exec_module(svc)
def service(**kw):
    neuf(reglages={"jour": 2, "ouverture": False, "intro": False}, **kw); json.dump(manifeste(), open(TMP + "/manifeste.json", "w"))
    mo = svc.Moteur(); mo.play = lambda pl: E.joue.append(list(E.liste)); mo.intercepter(); return mo
mo = service(); ok(len(E.joue) == 1 and mo.n_avant == 4 and bas(E.joue[0]) == liste_main, "service (lecture lancée hors plugin) : la même liste que main.py : %s / %s" % (bas(E.joue[0]), liste_main))
ok(etat()["semaine_vue"] == "2027-S01" and sorted(d["x"]["titre"] for d in mo.desc if d.get("x")) == ["BA0", "BA1", "BA4", "BA5"], "service : séance notée vue, éléments décrits = bandes choisies")
neuf(reglages={"jour": 2, "ouverture": False, "intro": False, "assorties": False}); json.dump(manifeste(), open(TMP + "/manifeste.json", "w"))
mo = svc.Moteur(); mo.play = lambda pl: E.joue.append(list(E.liste)); mo.intercepter(); ok(bas(E.joue[0]) == ["0", "1", "2", "3"], "service, réglage coupé : 1.3.0")
service(profil="Enfants"); ok(not E.joue and not genre_rpc(), "service, Enfants : aucune séance")
service(casse=True); ok(bas(E.joue[0]) == ["0", "1", "2", "3"], "service, erreur du choix : 1.3.0")
# ---- 15. budget de temps
t = time.time(); C.BUDGET_CHOIX = 0.2
lancer("action=film&movieid=7", lent=0.5); d = time.time() - t
ok(bas(E.joue[0]) == ["0", "1", "2", "3"] and d < 1.5, "lecture du film trop lente : liste hebdomadaire (%.2f s)" % d)
neuf(lent=0.5); C.ecrire("etat.json", {}); ok(C.bandes_choisies(manifeste(), {"movieid": 7}, 4) == C.bandes(manifeste(), 4), "bandes_choisies : lenteur = 1.3.0")
C.BUDGET_CHOIX = 1.0
t = time.time(); lancer("action=film&movieid=7"); ok(time.time() - t < 0.5 and len(E.joue) == 1, "choix normal : bien en dessous de 2 s (%.3f s)" % (time.time() - t))
ok(not any(m in ("VideoLibrary.GetMovies",) for m, p in E.rpc), "aucun autre appel que le JSON-RPC local")
# ---- 16. fichiers du kit
ok(all(open(AD + "/resources/lib/" + f, "rb").read() == open(os.path.join(KIT, "..", "..", "..", "scripts", "lot_seance", f), "rb").read() for f in ("bandes_annonces.py", "profil.py")) or KIT != os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "plan", "am6b", "kit")), "copies de lot_seance identiques")
ok('version="1.4.0"' in open(AD + "/addon.xml", encoding="utf-8").read().split("<requires>")[0] and DEF["assorties"] is True, "version 1.4.0, réglage « assorties » actif par défaut")
ids = {x.get("label") for x in ET.parse(AD + "/resources/settings.xml").iter("setting")} | {x.get("help") for x in ET.parse(AD + "/resources/settings.xml").iter("setting")}
for l in ("fr_fr", "en_gb"): ok({"32075", "32076"} <= set(__import__("re").findall(r'msgctxt "#(\d+)"', open(AD + "/resources/language/resource.language.%s/strings.po" % l, encoding="utf-8").read())), "textes du réglage (%s)" % l)
shutil.rmtree(TMP, ignore_errors=True)
print("seance-bandes-assorties : %d contrôles, tout passe" % n)
