#!/usr/bin/env python3
"""pistes-titre (v1.0.2, choix-par-titre, 02/01/2027) : « Langue et sous-titres » retenus par titre. HORS LIGNE : dossier temporaire, faux lecteur (la vraie
telecommande.appliquer_pistes tourne, mais kodi() et _joueur() sont remplacés : aucun appel à la box), aucun service système, aucune vraie donnée.
Cas : réglage posé, appliqué, piste absente, retour à Automatique, série (un seul réglage), Enfants refusé, fichier abîmé, deux écritures simultanées
(fils, puis processus), entrées invalides, taille bornée, lignes d'accroche appliquées sur une COPIE de serveur.py et page.html.
Lancé tel quel : python3 -I scripts/tests/pistes-titre-test.py"""
import json, multiprocessing, os, py_compile, re, shutil, sys, tempfile, threading

PILE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = PILE + "/config/demandes/app"
T = tempfile.mkdtemp(prefix="pistes-titre-")
os.makedirs(T + "/data")
os.environ["DEMANDES_ETAT"] = T + "/data/etat.db"
os.environ.pop("PISTES_TITRE_FICHIER", None)
sys.path.insert(0, APP)
ok = ko = 0


def verif(nom, c, info=""):
    global ok, ko
    if c:
        ok += 1
    else:
        ko += 1
        print("ÉCHEC", nom, str(info)[:300])


import pistes_titre as P
import telecommande as TC

F = T + "/data/pistes-titre.json"
verif("le fichier est dans le dossier d'essai", P.fichier() == F, P.fichier())


# ---- faux lecteur : remplace kodi() et _joueur() de telecommande ; appliquer_pistes est la vraie
class Lecteur:
    def __init__(s, audio, st, actif=True):
        s.audio, s.st, s.actif, s.appels = audio, st, actif, []

    def kodi(s, methode, params=None, delai=4):
        s.appels.append((methode, params))
        if methode == "Player.GetProperties":
            return {"audiostreams": s.audio, "subtitles": s.st}
        return {}

    def joueur(s):
        return 1 if s.actif else None


def poser_lecteur(l):
    TC.kodi, TC._joueur = l.kodi, l.joueur
    return l


def choix(l):
    return [(m, p) for m, p in l.appels if m in ("Player.SetAudioStream", "Player.SetSubtitle")]


AUD = [{"index": 0, "language": "fra", "name": "Français"}, {"index": 1, "language": "eng", "name": "Anglais"}]
SUB = [{"index": 0, "language": "fra", "name": "Français"}, {"index": 1, "language": "eng", "name": "English"}]

# ---- 1. réglage posé
verif("aucun réglage au départ", P.reglage("movie", 603) is None)
c, r = P.ecrire("movie", 603, "en", "fr", 1000)
verif("posé : 200 et le réglage rendu", c == 200 and r["ok"] and r["reglage"] == {"audio": "en", "st": "fr"}, (c, r))
verif("relu", P.reglage("movie", 603) == {"audio": "en", "st": "fr"})
d = json.load(open(F, encoding="utf-8"))
verif("fichier : version et clé", d["v"] == 1 and list(d["titres"]) == ["movie:603"], d)
verif("aucun fichier temporaire ni verrou perdu dans la donnée", not [n for n in os.listdir(T + "/data") if ".tmp" in n], os.listdir(T + "/data"))

# ---- 2. appliqué au lancement (chemin existant : appliquer_pistes)
l = poser_lecteur(Lecteur(AUD, SUB))
P.APPLIQUER = None
r = P.appliquer("movie", 603, 1)
verif("appliqué : audio anglais (piste 1)", ("Player.SetAudioStream", {"playerid": 1, "stream": 1}) in choix(l), choix(l))
verif("appliqué : sous-titres français (piste 0)", ("Player.SetSubtitle", {"playerid": 1, "subtitle": 0, "enable": True}) in choix(l), choix(l))
verif("réponse : appliqué avec un message en français", r["ok"] and r["applique"] and "Réglé pour ce titre" in r["message"], r)
P.ecrire("movie", 604, "", "off")
l = poser_lecteur(Lecteur(AUD, SUB))
P.appliquer("movie", 604, 1)
verif("Aucun : sous-titres coupés, audio non touché", choix(l) == [("Player.SetSubtitle", {"playerid": 1, "subtitle": "off"})], choix(l))

# ---- 3. piste absente : comportement automatique, sans erreur
P.ecrire("movie", 605, "ja", "ko")
l = poser_lecteur(Lecteur(AUD, SUB))
r = P.appliquer("movie", 605, 1)
verif("piste absente : aucun choix envoyé à la box", choix(l) == [], choix(l))
verif("piste absente : pas d'erreur, rien d'appliqué, aucun message", r == {"ok": True, "applique": False, "message": ""}, r)
P.ecrire("movie", 606, "fr", "en")
l = poser_lecteur(Lecteur([AUD[0]], [SUB[0]]))
r = P.appliquer("movie", 606, 1)
verif("audio présent, sous-titres absents : seul l'audio est réglé", [m for m, _ in choix(l)] == ["Player.SetAudioStream"] and r["applique"], (choix(l), r))
l = poser_lecteur(Lecteur([], [], actif=False))
r = P.appliquer("movie", 603, 1)
verif("rien en lecture : rien, sans erreur", r["ok"] and not r["applique"] and choix(l) == [], r)
def boum(*a, **k):
    raise RuntimeError("box muette")
TC.kodi = boum
r = P.appliquer("movie", 603, 1)
verif("box muette (exception) : rien, sans erreur", r["ok"] and not r["applique"], r)
r = P.appliquer("movie", 9999, 1)
verif("titre sans réglage : rien, sans même interroger la box", r == {"ok": True, "applique": False})
P.APPLIQUER = lambda *a: (_ for _ in ()).throw(ValueError("x"))
verif("appliquer_pistes qui plante : rien, sans erreur", P.appliquer("movie", 603, 1)["ok"] is True)
P.APPLIQUER = None

# ---- 4. retour à Automatique
c, r = P.ecrire("movie", 603, "", "")
verif("Automatique : réglage effacé", c == 200 and r["ok"] and r["reglage"] is None and P.reglage("movie", 603) is None, (c, r))
verif("Automatique : la clé a quitté le fichier", "movie:603" not in json.load(open(F, encoding="utf-8"))["titres"])
c, r = P.ecrire("movie", 603, "auto", None)
verif("« auto » et None = Automatique aussi", c == 200 and P.reglage("movie", 603) is None)
l = poser_lecteur(Lecteur(AUD, SUB))
P.appliquer("movie", 603, 1)
verif("après effacement : rien n'est appliqué", choix(l) == [])

# ---- 5. série : un seul réglage pour toute la série
P.ecrire("tv", 1399, "en", "fr")
verif("série : un réglage par série", P.reglage("tv", 1399) == {"audio": "en", "st": "fr"})
verif("série et film de même numéro ne se mélangent pas", P.reglage("movie", 1399) is None)
l = poser_lecteur(Lecteur(AUD, SUB))
P.appliquer("tv", 1399, 1)   # le numéro d'épisode n'entre pas en compte
verif("série : appliqué quel que soit l'épisode", len(choix(l)) == 2, choix(l))

# ---- 6. Enfants refusé (routes)
class Ent(dict):
    def get(s, k, d=None):
        return dict.get(s, k, d)


class H:
    def __init__(s, corps=None, enfant=False, chemin="/w/pistes-titre", csrf=True, origine=True):
        s.headers = Ent({"X-Requested-With": "demandes" if csrf else "", "Content-Type": "application/json"})
        s.path, s.c, s.enf, s.orig, s.rep = chemin, corps if corps is not None else {}, enfant, origine, None

    def profil_impose(s): return "enfants" if s.enf else None
    def exiger_web(s): return True
    def origine_ok(s): return s.orig
    def corps_json(s, maxi=65536):
        if len(json.dumps(s.c)) > maxi:
            raise ValueError("longueur")
        return s.c
    def envoyer(s, code, d, *a, **k): s.rep = (code, d)


def post(corps, chemin="/w/pistes-titre", **k):
    h = H(corps, chemin=chemin, **k)
    return (P.route(h, "POST", chemin.split("?")[0]), h.rep)

def lire(t, n, **k):
    h = H(chemin="/w/pistes-titre?type=%s&tmdb=%s" % (t, n), **k)
    return (P.route(h, "GET", "/w/pistes-titre"), h.rep)

avant = open(F, "rb").read() if os.path.exists(F) else b""
tr, rep = post({"type": "movie", "tmdb": 700, "audio": "en", "st": "fr"}, enfant=True)
verif("Enfants : écriture refusée (403)", tr and rep[0] == 403 and not rep[1]["ok"], rep)
verif("Enfants : le fichier n'a pas bougé", (open(F, "rb").read() if os.path.exists(F) else b"") == avant and P.reglage("movie", 700) is None)
l = poser_lecteur(Lecteur(AUD, SUB))
tr, rep = post({"type": "tv", "tmdb": 1399}, chemin="/w/pistes-titre/appliquer", enfant=True)
verif("Enfants : application refusée, la box n'est pas touchée", rep[0] == 403 and l.appels == [], (rep, l.appels))
tr, rep = lire("tv", 1399, enfant=True)
verif("Enfants : lecture ne montre rien", rep[1].get("refuse") is True and rep[1]["reglage"] is None, rep)
fe_vrai = sys.modules.get("filtre_enfants")
class FE:
    @staticmethod
    def actif(h): raise RuntimeError("doute")
sys.modules["filtre_enfants"] = FE
tr, rep = post({"type": "movie", "tmdb": 701, "audio": "en", "st": ""})
verif("filtre en panne : dans le doute, refusé", rep[0] == 403 and P.reglage("movie", 701) is None, rep)
if fe_vrai is not None:
    sys.modules["filtre_enfants"] = fe_vrai
else:
    del sys.modules["filtre_enfants"]

# ---- 7. adulte : routes, entrées validées
tr, rep = post({"type": "movie", "tmdb": 702, "audio": "de", "st": "off"})
verif("adulte : écriture acceptée", tr and rep[0] == 200 and rep[1]["ok"] and P.reglage("movie", 702) == {"audio": "de", "st": "off"}, rep)
tr, rep = lire("movie", 702)
verif("adulte : lecture rend le réglage", rep[0] == 200 and rep[1]["reglage"] == {"audio": "de", "st": "off"}, rep)
tr, rep = lire("movie", 70200)
verif("adulte : titre sans réglage -> null", rep[1]["ok"] and rep[1]["reglage"] is None, rep)
tr, rep = post({"type": "tv", "tmdb": 1399}, chemin="/w/pistes-titre/appliquer")
verif("adulte : application acceptée (réponse propre)", rep[0] == 200 and rep[1]["ok"] is True, rep)
for nom, corps in (("type inconnu", {"type": "episode", "tmdb": 5, "audio": "en", "st": ""}), ("tmdb texte", {"type": "movie", "tmdb": "x", "audio": "", "st": ""}),
                   ("tmdb négatif", {"type": "movie", "tmdb": -3, "audio": "", "st": ""}), ("tmdb booléen", {"type": "movie", "tmdb": True, "audio": "", "st": ""}),
                   ("tmdb énorme", {"type": "movie", "tmdb": 10 ** 12, "audio": "", "st": ""}), ("tmdb absent", {"type": "movie", "audio": "en", "st": ""}),
                   ("langue inconnue", {"type": "movie", "tmdb": 5, "audio": "xx", "st": ""}), ("audio « off »", {"type": "movie", "tmdb": 5, "audio": "off", "st": ""}),
                   ("langue en liste", {"type": "movie", "tmdb": 5, "audio": ["en"], "st": ""}), ("langue en objet", {"type": "movie", "tmdb": 5, "audio": "", "st": {"a": 1}}),
                   ("chemin en guise de langue", {"type": "movie", "tmdb": 5, "audio": "../../etc/passwd", "st": ""})):
    tr, rep = post(corps)
    verif("entrée refusée : " + nom, rep[0] == 400 and not rep[1]["ok"] and P.reglage("movie", 5) is None, rep)
tr, rep = post({"type": "movie", "tmdb": 5, "audio": "en", "st": ""}, csrf=False)
verif("sans l'en-tête de la page : refusé (403)", rep[0] == 403 and P.reglage("movie", 5) is None, rep)
tr, rep = post({"type": "movie", "tmdb": 5, "audio": "en", "st": ""}, origine=False)
verif("origine étrangère : refusé (403)", rep[0] == 403 and P.reglage("movie", 5) is None, rep)
tr, rep = post({"type": "movie", "tmdb": 5, "audio": "en", "st": "", "bourrage": "x" * 5000})
verif("corps trop gros : refusé (400)", rep[0] == 400 and P.reglage("movie", 5) is None, rep)
verif("autre route : non traitée", P.route(H(), "GET", "/w/autre") is False)
h = H(); verif("méthode DELETE : 405", P.route(h, "DELETE", "/w/pistes-titre") is True and h.rep[0] == 405)
verif("les messages n'ont ni terme technique ni émoji", all(not re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]|json|tmdb|kodi|http", m, re.I) for m in (P.ecrire("movie", 8, "en", "")[1]["message"], P.ecrire("movie", 8, "", "")[1]["message"])))

# ---- 8. fichier abîmé
for nom, contenu in (("JSON tronqué", b'{"v":1,"titres":{"movie:1":{"au'), ("binaire", b"\x00\xff\xfe\x01"), ("liste au lieu d'objet", b"[1,2]"), ("NaN", b'{"titres":{"movie:1":{"audio":NaN}}}'),
                     ("titres pas un objet", b'{"v":1,"titres":5}'), ("clé étrangère et langue inconnue", b'{"titres":{"../x":{"audio":"en"},"movie:2":{"audio":"zz"},"movie:3":{"audio":"en","st":"fr"}}}'),
                     ("profondeur folle", b"[" * 200000), ("vide", b"")):
    open(F, "wb").write(contenu)
    try:
        a, b = P.reglage("movie", 1), P.reglage("movie", 2)
        lu = P.reglage("movie", 3)
        verif("abîmé (%s) : lecture sans erreur, aucun réglage" % nom, a is None and b is None)
        if "clé étrangère" in nom:
            verif("abîmé : l'entrée saine est gardée, les autres écartées", lu == {"audio": "en", "st": "fr"}, lu)
        l = poser_lecteur(Lecteur(AUD, SUB))
        verif("abîmé (%s) : l'application ne fait rien" % nom, P.appliquer("movie", 1, 1) == {"ok": True, "applique": False} and choix(l) == [])
    except Exception as x:  # noqa: BLE001
        verif("abîmé (%s) : aucune exception" % nom, False, repr(x))
open(F, "wb").write(b'{"titres": {"movie:1": {"audio":"en"')
c, r = P.ecrire("movie", 10, "fr", "")
verif("abîmé puis écriture : réussit, repart propre", c == 200 and P.reglage("movie", 10) == {"audio": "fr", "st": None}, (c, r))
verif("l'ancien fichier abîmé est gardé à côté", os.path.exists(F + ".abime"))
# revue-code-20270102 : un fichier SAIN mais vide (dernier réglage effacé) n'est pas abîmé : la copie .abime d'avant reste intacte
ABIME = open(F + ".abime", "rb").read()
P.ecrire("movie", 10, "", "")
c, r = P.ecrire("movie", 11, "en", "")
verif("fichier sain mais vide : pas pris pour abîmé, la copie .abime d'avant est gardée", c == 200 and open(F + ".abime", "rb").read() == ABIME
      and P.reglage("movie", 11) == {"audio": "en", "st": None})
os.remove(F + ".abime")
open(F, "wb").write(b"x" * (P.MAX_OCTETS + 10))
c, r = P.ecrire("movie", 12, "en", "")
verif("fichier trop gros puis écriture : mis de côté en .abime", c == 200 and os.path.getsize(F + ".abime") == P.MAX_OCTETS + 10, (c, r))
os.remove(F)
verif("fichier absent : aucun réglage", P.reglage("movie", 10) is None)
open(F, "wb").write(b"x" * (P.MAX_OCTETS + 10))
verif("fichier trop gros : ignoré", P.reglage("movie", 10) is None)
os.remove(F)

# ---- 9. taille bornée
P.MAX_TITRES = 5
for i in range(1, 9):
    P.ecrire("movie", 100 + i, "en", "", 5000 + i)
t = json.load(open(F, encoding="utf-8"))["titres"]
verif("bornée à 5 titres, les plus anciens partent", sorted(t) == ["movie:104", "movie:105", "movie:106", "movie:107", "movie:108"], sorted(t))
P.MAX_TITRES = 3000
os.remove(F)

# ---- 10. deux écritures simultanées
def ecrivain(i):
    P.ecrire("movie", 2000 + i, "en", "fr")

fils = [threading.Thread(target=ecrivain, args=(i,)) for i in range(40)]
[x.start() for x in fils]; [x.join() for x in fils]
t = json.load(open(F, encoding="utf-8"))["titres"]
verif("40 écritures en fils : aucune perdue, fichier sain", len(t) == 40 and all(("movie:%d" % (2000 + i)) in t for i in range(40)), len(t))
def proc(i):
    P.ecrire("tv", 3000 + i, "fr", "off")

if __name__ == "__main__":
    ps = [multiprocessing.get_context("fork").Process(target=proc, args=(i,)) for i in range(16)]
    [p.start() for p in ps]; [p.join(60) for p in ps]
    t = json.load(open(F, encoding="utf-8"))["titres"]
    verif("16 écritures en processus : aucune perdue, fichier sain", sum(1 for k in t if k.startswith("tv:")) == 16 and sum(1 for k in t if k.startswith("movie:")) == 40, len(t))
    verif("aucun fichier temporaire oublié", not [n for n in os.listdir(T + "/data") if ".tmp" in n], os.listdir(T + "/data"))

    # ---- 11. accroches : posées dans les vrais fichiers le 02/01/2027 (page v104)
    serveur = open(APP + "/serveur.py", encoding="utf-8").read()
    page = open(APP + "/page.html", encoding="utf-8").read()
    for quoi, n in (("import pistes_titre ", 1), ('STATIQUES["/pistes_titre.js"]', 1), ('if pistes_titre.route(self, "GET", chemin):', 1), ('if pistes_titre.route(self, "POST", self.path.split("?")[0]):', 1)):
        verif("serveur.py : une seule accroche « %s »" % quoi.strip(), serveur.count(quoi) == n, serveur.count(quoi))
    verif("serveur.py : les routes v102 restent à leur place", 'if v102_sante.route(self, "GET", chemin)' in serveur and 'if v102_seance.route(self, "POST", self.path.split("?")[0]):' in serveur)
    verif("serveur.py : la route GET précède celle du v102", serveur.index('pistes_titre.route(self, "GET"') < serveur.index('v102_sante.route(self, "GET"'))
    verif("page.html : le script une seule fois, après signaler.js et design.js", page.count("/pistes_titre.js") == 1 and page.index("/pistes_titre.js") > page.index("/signaler.js") > page.index("/design.js"))
    design = open(APP + "/design.js", encoding="utf-8").read()
    verif("design.js : « Plus d'options » reste pour un titre présent, adultes seulement", "!enfants()&&PT&&PT.pistesDe(OP)" in design)
    verif("tv.js : une seule ligne ajoutée, appelée après un lancement réussi", sum(1 for x in open(APP + "/tv.js", encoding="utf-8") if "pistesTitreLance" in x) == 1)

    shutil.rmtree(T, ignore_errors=True)
    print("pistes-titre : %d vérifications, %d échec(s)" % (ok + ko, ko))
    sys.exit(1 if ko else 0)
