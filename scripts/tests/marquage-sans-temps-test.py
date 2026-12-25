#!/usr/bin/env python3
"""marquage-sans-temps-test.py (coherence-20261225, constat 1.1) : un marquage « vu » ne compte jamais comme du temps regardé.
Hors ligne : faux Kodi, dossiers temporaires, fausse base vus.db ; jamais la vraie box ni le vrai journal.
usage : python3 -I marquage-sans-temps-test.py"""
import importlib.util, json, os, shutil, sqlite3, sys, tempfile, time
ICI = os.path.dirname(os.path.abspath(__file__))
T = tempfile.mkdtemp(prefix="marquage-essai-")
for k, v in {"BOX_ABSENCE_INTERRUPTEUR": "BOX-ABSENTE", "BOX_ABSENCE_ETAT": "etat", "BOX_ABSENCE_TEMOIN": "box-absente.json", "BOX_ABSENCE_REVEIL": "reveil.json",
             "BOX_ABSENCE_ETAT_PAGE": "pause.json", "BOX_ABSENCE_VISIONNAGE": "visionnage", "BOX_ABSENCE_VUS": "vus.db", "MEDIA_DECISIONS_DITES": "dites"}.items():
    os.environ[k] = os.path.join(T, v)
os.makedirs(T + "/etat"); os.makedirs(T + "/visionnage")
sp = importlib.util.spec_from_file_location("box_absence", os.path.join(ICI, "..", "box-absence.py"))
BA = importlib.util.module_from_spec(sp); sp.loader.exec_module(BA)
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:400] if detail and not cond else ""))


R = 1798214195                                  # reprise de la box
heure = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))
c = sqlite3.connect(T + "/vus.db")
c.execute("CREATE TABLE actions (id INTEGER PRIMARY KEY, quand INTEGER, genre TEXT, tmdb INTEGER, portee TEXT, saison INTEGER, episode INTEGER, action TEXT, etat TEXT, fait_quand INTEGER)")
c.executemany("insert into actions (quand, genre, tmdb, portee, saison, episode, action, etat, fait_quand) values (?,?,?,?,?,?,?,?,?)", [
    (R + 200, "tv", 77, "serie", None, None, "vu", "faite", R + 500), (R + 2000, "tv", 78, "episode", 1, 2, "vu", "faite", R + 2005),
    (R + 3000, "tv", 79, "saison", 2, None, "vu", "faite", R + 3010)])
c.commit(); c.close()


def ep(sid, s, e, fin, joue=1, pos=0):
    return {"title": "É%d" % e, "showtitle": "Série %d" % sid, "season": s, "episode": e, "lastplayed": heure(fin), "playcount": joue,
            "resume": {"position": pos}, "runtime": 3600, "tvshowid": sid}


EPS = [ep(77, 1, 1, R + 490), ep(77, 1, 2, R + 492), ep(78, 1, 2, R + 2004), ep(78, 1, 1, R - 40000), ep(79, 2, 1, R + 3005), ep(79, 1, 1, R - 80000),
       ep(80, 1, 1, R - 20000), ep(80, 1, 2, R - 19990), ep(81, 1, 1, R - 5000, 0, 900)]


def rpc(m, p=None):
    return {"VideoLibrary.GetMovies": {"movies": []}, "VideoLibrary.GetEpisodes": {"episodes": EPS},
            "VideoLibrary.GetTVShowDetails": {"tvshowdetails": {"uniqueid": {"tmdb": str((p or {}).get("tvshowid"))}, "year": 2019}}}[m]


open(T + "/etat/pause-debut", "w").write("%d\n" % (R - 86400)); open(T + "/etat/reprise", "w").write("%d\n" % R)
BA.reconstituer(rpc=rpc, maintenant=R + 4000)
J = {(x["tmdb"], x["s"], x["e"]): x for f in os.listdir(T + "/visionnage") for x in map(json.loads, open(T + "/visionnage/" + f))}
verif("neuf lignes écrites", len(J) == 9, len(J))
for k, nom in (((77, 1, 1), "série"), ((77, 1, 2), "série (2)"), ((78, 1, 2), "épisode"), ((79, 2, 1), "saison"), ((80, 1, 1), "rafale sans marquage de la page")):
    x = J[k]
    verif("marquage de portée %s : vu_s = 0, origine marquage, « vu » gardé" % nom, x["vu_s"] == 0 and x.get("origine") == "marquage" and x["termine"] and x["debut"] == x["fin"], x)
verif("lecture réelle du même titre gardée", J[(78, 1, 1)]["vu_s"] == 3600 and J[(78, 1, 1)].get("origine") == "kodi", J[(78, 1, 1)])
verif("autre saison que celle marquée : lecture gardée", J[(79, 1, 1)]["vu_s"] == 3600, J[(79, 1, 1)])
verif("épisode commencé : position gardée, pas un marquage", J[(81, 1, 1)]["vu_s"] == 900 and not J[(81, 1, 1)]["termine"], J[(81, 1, 1)])
verif("tmdb_serie écrit pour chaque épisode", all(x.get("tmdb_serie") == k[0] for k, x in J.items()))
verif("bilan : marquages dits à part", any("6 titre(s) marqué(s)" in l and "3 séance(s)" in l for l in BA.ligne_bilan(0)), BA.ligne_bilan(0))
shutil.rmtree(T)
print("%d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
