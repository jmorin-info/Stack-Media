#!/usr/bin/env python3
"""st-calage-20261228 : mesure et calage sur une parole fabriquée, remplacement et retour sur fichiers temporaires. Hors ligne."""
import importlib.util, os, sys, tempfile
import numpy as np
ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp()
os.environ["ST_CALAGE_ETAT"] = TMP + "/etat"
sp = importlib.util.spec_from_file_location("c", os.path.join(ICI, "st-calage.py"))
c = importlib.util.module_from_spec(sp); sp.loader.exec_module(c)
ko = 0


def verif(nom, ok, detail=""):
    global ko
    ko += not ok
    print(("ok    " if ok else "ÉCHEC ") + nom + ("" if ok else "  %s" % (detail,)))


g = np.random.default_rng(3)
D, t, vrai = 2400, 5., []
while t < D - 20:
    d = g.uniform(1, 4); vrai.append((t, t + d)); t += d + g.choice([.2, .8, 2., 6.])
e = g.normal(0, .8, D * 10)
for a, z in vrai:
    e[int(a * 10):int(z * 10)] += 1.6
e = (e - e.mean()) / e.std()
ext = lambda ts, pts: [c.mesurer(e[int(D * x) * 10:(int(D * x) + c.EXTRAIT) * 10], int(D * x), ts) for x in pts]
plus = lambda o: [(a + o, z + o) for a, z in vrai]
verif("bien calé : BON", c.verdict(ext(vrai, c.POINTS)) == "BON", ext(vrai, c.POINTS))
m = ext(plus(-4), c.POINTS)
verif("4 s d'avance : DÉCALÉ, à ajouter +4", c.verdict(m) == "DECALE" and all(abs(d - 4) <= .4 for d, _ in m), m)
o = c.caler(plus(-4), e)
verif("décalage constant retrouvé", np.abs(o - 4).max() <= .3, (o.min(), o.max()))
pal = [0 if a < 800 else 2 if a < 1600 else 5 for a, _ in vrai]
faux = [(a - p, z - p) for (a, z), p in zip(vrai, pal)]
o = c.caler(faux, e); n = c.decaler(faux, o)
verif("paliers retrouvés (moins de 5 % de répliques à plus de 0,5 s)", (np.abs(o - pal) > .5).mean() < .05, c.paliers(faux, o))
verif("version calée acceptée", c.accepte(ext(n, c.POINTS_FIN)), ext(n, c.POINTS_FIN))
verif("paliers justes confirmés", c.paliers_confirmes(e, n, o))
fin = np.where(np.array([a for a, _ in vrai]) > 2250, 1.9, 0) + o
verif("faux palier final de 1,9 s démenti", not c.paliers_confirmes(e, c.decaler(faux, fin), fin))
verif("version encore décalée refusée", not c.accepte(ext(faux, c.POINTS_FIN)))
B9 = [(0., True)] * 9
verif("un seul extrait net à 1,9 s : refusé", not c.accepte(B9 + [(-1.9, True)]))
verif("un maximum lointain isolé toléré, deux refusés", c.accepte(B9 + [(33., True)]) and not c.accepte(B9 + [(33., True), (-24., True)]))
verif("trop peu d'extraits nets : refusé", not c.accepte([(0., True)] * 4 + [(0., False)] * 6))
pal = [((a - 3) * 23.976 / 25, (z - 3) * 23.976 / 25) for a, z in vrai if a > 5]
q = c.cadence_probable(e, pal)
verif("cadence 25 i/s reconnue, départ à 3 s", q and abs(q[0] - 25 / 23.976) < 1e-6 and abs(q[1] - 3) <= .3, q)
verif("mesure par extraits aveugle à la cadence", c.verdict(ext(pal, c.POINTS)) != "BON")
b2 = [(a * q[0] + q[1], z * q[0] + q[1]) for a, z in pal]; o2 = c.caler(b2, e, -6., 6.)
verif("cadence corrigée : acceptée", c.accepte(ext(c.decaler(b2, o2), c.POINTS_FIN)), ext(c.decaler(b2, o2), c.POINTS_FIN))
verif("bonne cadence : rien à changer, même décalée", c.cadence_probable(e, vrai) is None and c.cadence_probable(e, plus(-4)) is None)
verif("parole sans rapport : aucune cadence", c.cadence_probable(g.normal(0, 1, D * 10), vrai) is None)
# st-interne-20261228 : gros film, référence = piste intégrée (sans parole lue)
def faux_integre(dec, piste=(9,)):
    c.pistes_integrees = lambda v: list(piste)
    c.instants = lambda v, ps, a, n: {i: [t for x in vrai for t in x if a <= t <= a + n] for i in ps}
    return c.examiner_lourd("/v", D, b"", [(x + dec(x), z + dec(x)) for x, z in vrai])


rec = c.reecrire; c.reecrire = lambda b, n: n
verif("gros film calé : BON", faux_integre(lambda t: .1)["etat"] == "BON")
q = faux_integre(lambda t: 3.)
verif("gros film, 3 s de retard constant : corrigé et revérifié", q["accepte"] and abs(q["contenu"][50][0] - vrai[50][0]) <= .1, q.get("mesures"))
q = faux_integre(lambda t: 0 if t < 1200 else 7.)
verif("gros film, décalage qui change en route : signalé, pas corrigé", q["etat"] == "DECALE" and not q["accepte"] and "contenu" not in q, q["mesures"])
vi = c.sur_integres
rep = iter([[1., 1.1, .9, 1.], []]); c.sur_integres = lambda *a: next(rep)
verif("quatre mesures pareilles, aucun démenti : corrigé", c.examiner_lourd("/v", D, b"", vrai)["accepte"])
rep = iter([[1., 1.1, .9, 1.], [-1.2]])
verif("un seul démenti : laissé", not c.examiner_lourd("/v", D, b"", vrai)["accepte"])
rep = iter([[1., 1.1, .9], [0.]])
verif("trois mesures sans revérification suffisante : laissé", not c.examiner_lourd("/v", D, b"", vrai)["accepte"])
c.sur_integres = vi
verif("aucune piste intégrée : écarté", faux_integre(lambda t: 3., ())["etat"] == "ECARTE")
c.reecrire = rec
verif("pas de parole : INDÉCIS", c.verdict([c.mesurer(g.normal(0, 1, 2400), 0, vrai) for _ in range(5)]) == "INDECIS")
verif("mesure au bord de la fenêtre ignorée", c.verdict([(39.8, True), (-39.8, True), (0., True)]) == "INDECIS")
p = TMP + "/x.fr.srt"; src = "1\r\n00:00:01,000 --> 00:00:02,500\r\nÇa va ?\r\n\r\n2\r\n01:00:00.100 --> 01:00:01.200\r\n<i>Oui</i>\r\n".encode("cp1252")
open(p, "wb").write(src); b, ts = c.lire(p); r = c.reecrire(b, c.decaler(ts, [2, -.5]))
verif("seuls les horodatages changent", c.HORO.sub(b"", r) == c.HORO.sub(b"", src) and b"00:00:03,000 --> 00:00:04,500" in r and b"00:59:59,600" in r, r)
verif("jamais négatif", b"00:00:00,000" in c.reecrire(b, c.decaler(ts, [-9, 0])))
c.remplacer(p, r)
verif("remplacé, original gardé", open(p, "rb").read() == r and open(c.charger(c.JOURNAL, [])[0]["copie"], "rb").read() == src)
open(p, "ab").write(b"x"); c.retour()
verif("retour : fichier changé depuis, laissé", open(p, "rb").read() == r + b"x")
open(p, "wb").write(r); c.retour()
verif("retour : original remis", open(p, "rb").read() == src)
env = []
c.lc.ntfy = lambda t, m, **k: env.append((t, m)) or True
verif("rien de recalé : aucun message", c.annoncer([]) is False and not env)
c.annoncer(["/x/Série Une (2017) - S01E09 - Titre [WEBDL].fr.srt", "/x/Film Deux (2016) {tmdb-1} [X].en.sdh.srt"])
verif("message : titres courts, une fois", env == [("Sous-titres de la nuit : 2 recalés", "Recalés sur la parole : Film Deux (2016) (anglais), Série Une 1x09. Les originaux sont gardés.")], env)
g4 = c.lc.regle_de(*env[0])
verif("message sans sonnerie, jour et nuit", g4 and g4[0] == "soustitres-nuit" and g4[2:] == ("discret", "discret"), g4)
# passage complet : une source décalée acceptée est remplacée en --appliquer, jamais en --simuler ; déjà vue : pas remesurée
appels = []
c.recents, c.lecture_en_cours = lambda j: [p], lambda: (lambda: (False, ""))
vrai_examiner = c.examiner
c.examiner = lambda f: appels.append(f) or {"etat": "DECALE", "accepte": True, "paliers": "0:00 +2.0", "contenu": r}
c.passage(False, 3, 9, [])
verif("fichier remis par --retour et inchangé : laissé, pas remesuré (contre-lecture-st-20261229)", not appels and c.charger(c.ETAT, {})[p].get("remis") is True)
os.utime(p, (1700000000, 1700000000))        # le fichier change (nouvelle arrivée de Bazarr) : la marque « remis » ne vaut plus
c.passage(False, 3, 9, []); avant = open(p, "rb").read()
c.passage(True, 3, 9, []); c.passage(True, 3, 9, [])
verif("simuler n'écrit rien, appliquer remplace une seule fois", avant == src and open(p, "rb").read() == r and len(appels) == 2, len(appels))
lot = c.charger(c.JOURNAL, [])[-1]["lot"]
c.main(["--retour", "--lot", "autre"]); a1 = open(p, "rb").read(); c.main(["--retour", "--lot", lot]); a2 = open(p, "rb").read()
verif("retour par lot : seul le lot demandé", lot and a1 == r and a2 == src)
c.examiner = vrai_examiner
d = TMP + "/s"; os.makedirs(d); open(d + "/a.mkv", "w").close(); open(d + "/a.fr.srt", "w").write("1\n00:00:00,010 --> 00:00:00,020\n\u00a0\n")
c.RACINES = (("/data/t", TMP),)
verif("fichier vidé exprès (texte gravé) : écarté sans lire la vidéo", c.examiner(d + "/a.fr.srt")["etat"] == "ECARTE")
os.symlink("/mnt/debrid/alldebrid/b.mkv", d + "/b.mkv"); open(d + "/b.fr.srt", "wb").write(src)
verif("vidéo liée au débrideur : écartée sans la lire", "lien" in c.examiner(d + "/b.fr.srt")["raison"])
c.examiner = lambda f: appels.append(f) or {"etat": "BON"}
c.lecture_en_cours = lambda: (lambda: (True, "lecture en cours")); n0 = len(appels); os.utime(p, (1, 1)); c.passage(True, 3, 9, [])
verif("rien pendant une lecture", len(appels) == n0)
os.symlink("/mnt/debrid/alldebrid/x.mkv", TMP + "/l.mkv")
c.RACINES = (("/data/t", TMP),); open(TMP + "/v.mkv", "w").close()
verif("lien vers le débrideur refusé, vrai fichier admis", not c.local(TMP + "/l.mkv") and c.local(TMP + "/v.mkv") and not c.local("/etc/hostname"))
# chaine-langues-20261228 : pannes passagères, piste audio vide, file d'attente tenace
import subprocess
vrai_run = subprocess.run
class _R:
    def __init__(s, code, out): s.returncode, s.stdout = code, out
c.subprocess.run = lambda *a, **k: _R(1, "")
try:
    c.duree(TMP + "/v.mkv"); leve = False
except OSError:
    leve = True
verif("ffprobe en échec (conteneur arrêté) : panne passagère, pas « durée courte »", leve)
c.subprocess.run = lambda *a, **k: _R(0, "")
verif("ffprobe sans durée mais sans erreur : 0 (écarté)", c.duree(TMP + "/v.mkv") == 0.0)
c.subprocess.run = vrai_run
gros = TMP + "/g.mkv"; open(gros, "w").close(); gs = TMP + "/g.fr.srt"
open(gs, "w").write("".join("%d\n00:%02d:%02d,000 --> 00:%02d:%02d,900\nx\n\n" % (i, i // 60, i % 60, i // 60, i % 60) for i in range(1, 90)))
c.examiner = vrai_examiner; c.duree, c.energie = (lambda v: 2400.0), (lambda v, a, n: np.zeros(0))
try:
    quoi = "rien : %s" % (c.examiner(gs),)
except OSError as x:
    quoi = str(x)
except ValueError:
    quoi = "ValueError"
verif("piste audio illisible : « mesure impossible », plus de plantage (FFT de 0 point)", quoi == "piste audio illisible", quoi)
E2 = TMP + "/etat2"; c.DOSSIER, c.ETAT, c.JOURNAL = E2, E2 + "/etat.json", E2 + "/journal.json"
fs = []
for i in range(5):
    f = "%s/q%d.fr.srt" % (TMP, i); open(f, "wb").write(src); fs.append(f)
appels.clear(); c.examiner = lambda f: appels.append(f) or {"etat": "BON"}
c.lecture_en_cours = lambda: (lambda: (False, ""))
c.recents = lambda j: fs
c.passage(True, 3, 2, [])
e2 = c.charger(c.ETAT, {})
verif("au-delà de N : les suivants sont notés en attente", appels == fs[:2] and all(e2[f]["etat"] == "ATTENTE" for f in fs[2:]), (appels, e2))
c.recents = lambda j: []                    # sortis de la fenêtre de 3 jours
c.passage(True, 3, 2, []); c.passage(True, 3, 2, [])
e2 = c.charger(c.ETAT, {})
verif("sortis de la fenêtre : mesurés quand même aux passages suivants, une seule fois", sorted(appels) == sorted(fs) and all(e2[f]["etat"] == "BON" for f in fs), appels)
e2["/absent.fr.srt"] = {"etat": "ATTENTE", "vu": 1}; c.sauver(c.ETAT, e2); c.passage(True, 3, 2, [])
verif("attente périmée ou fichier disparu : retirée", "/absent.fr.srt" not in c.charger(c.ETAT, {}))
verif("file_attente : liste du jour d'abord, sans doublon", c.file_attente({"a": {"etat": "ATTENTE", "vu": 9e9}, "b": {"etat": "BON"}}, ["c", "a"]) == ["c", "a"])
def _casse(f):
    raise OSError("ffprobe : code 1")
c.examiner = _casse; f9 = TMP + "/q9.fr.srt"; open(f9, "wb").write(src); c.recents = lambda j: [f9]; c.passage(True, 3, 2, [])
verif("mesure impossible : fichier gardé en attente, pas écarté", c.charger(c.ETAT, {})[f9]["etat"] == "ATTENTE")
# calage-signales-20270102 : titres signalés depuis la page, mesurés en premier
import json, sqlite3
DS = TMP + "/Films/Un film (2001)"; os.makedirs(DS); c.RACINES = (("/data/f", TMP + "/Films"),)
for n in ("Un film.mkv", "Un film.fr.srt", "Un film.en.hi.srt", "Un film.fr.forced.srt", "Un film.es.srt", "Un film 2.fr.srt"):
    open(DS + "/" + n, "wb").write(src)
os.symlink(DS + "/Un film.mkv", DS + "/Lien.mkv"); open(DS + "/Lien.fr.srt", "wb").write(src)
B = TMP + "/b.db"; q = sqlite3.connect(B)
q.executescript("create table table_movies(tmdbId text, path text); create table table_shows(sonarrSeriesId int, tmdbId int);"
                "create table table_episodes(sonarrSeriesId int, season int, episode int, path text);")
q.execute("insert into table_movies values('603','/data/f/Un film (2001)/Un film.mkv')"); q.execute("insert into table_movies values('7','/data/f/Un film (2001)/Lien.mkv')")
q.execute("insert into table_shows values(5, 1399)"); q.execute("insert into table_episodes values(5,1,2,'/data/f/Un film (2001)/Un film 2.mkv')"); q.commit(); q.close()
SG, BU = TMP + "/sig.json", "file:%s?mode=ro" % B
def sig(*L):
    json.dump({"signalements": list(L)}, open(SG, "w")); return [os.path.basename(x) for x in c.signales(1000000, SG, BU)]
F = {"type": "movie", "tmdb": 603, "choix": "sous-titres", "quand": 999000}
verif("signalé : fr et en à côté du film, ni forcé, ni autre langue, ni autre film", sig(F) == ["Un film.en.hi.srt", "Un film.fr.srt"], sig(F))
verif("signalé : épisode retrouvé, le plus récent d'abord, sans doublon",
      sig(F, F, {"type": "episode", "tmdb": 1399, "saison": 1, "episode": 2, "choix": "sous-titres", "quand": 999500}) == ["Un film 2.fr.srt", "Un film.en.hi.srt", "Un film.fr.srt"])
verif("signalé : autre motif, trop vieux, inconnu, lien ou mal formé = rien", sig(dict(F, choix="son"), dict(F, quand=1000000 - 61 * 86400), dict(F, tmdb=9), dict(F, tmdb=7), "x", {}) == [])
open(SG, "w").write("{abîmé"); verif("signalements abîmés ou absents, base absente : rien, sans erreur",
      c.signales(1000000, SG, BU) == [] and c.signales(1000000, TMP + "/absent", BU) == [] and sig(F) and c.signales(1000000, SG, "file:%s/absente.db?mode=ro" % TMP) == [])
ordre = []; c.examiner = lambda f: (ordre.append(f), {"etat": "BON"})[1]
v1, v2 = DS + "/Un film.fr.srt", TMP + "/recent.fr.srt"; open(v2, "wb").write(src)
c.signales, c.recents = lambda: [v1], lambda j: [v2, v1]; c.sauver(c.ETAT, {}); c.passage(True, 3, 5, [])
verif("passage : le signalé d'abord, une seule fois", ordre == [v1, v2], ordre)
c.passage(True, 3, 5, []); verif("passage suivant : rien n'est remesuré tant que le fichier n'a pas changé", ordre == [v1, v2], ordre)
print("%d en échec" % ko)
sys.exit(1 if ko else 0)
