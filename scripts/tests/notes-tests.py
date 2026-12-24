#!/usr/bin/env python3
"""Essais de la synchro des notes (scripts/notes-synchro.py) et de notes.py contre un FAUX Kodi local (jamais la vraie box) et une base temporaire.
Vérifie : conversion étoiles <-> userrating ; import d'une note posée sur la télé ; écriture de userrating SEUL (jamais playcount, lastplayed, resume) ;
aucune écriture si une lecture est en cours (pause comprise) ou si la box a eu de l'activité il y a moins de 120 s (la note reste en file) ;
titre absent de Kodi = pas d'écriture ; note Enfants jamais envoyée ; remise à zéro sur la télé ; relecture de vérification.
usage : python3 -I notes-tests.py"""
import importlib.util, os, re, subprocess, sys, tempfile
HOTE = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.abspath(os.path.join(HOTE, "..", ".."))
sys.path.insert(0, HOTE)
def charger(nom, chemin):
    sp = importlib.util.spec_from_file_location(nom, chemin); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
fk = charger("fk", os.path.join(HOTE, "faux-kodi-telecommande.py"))
D = tempfile.mkdtemp(prefix="notes-essai-")
os.environ["NOTES_DB"] = os.path.join(D, "notes.db")
notes = charger("notes", os.path.join(PILE, "config", "demandes", "app", "notes.py"))
srv, ETAT = fk.demarrer(18081)
for f in ETAT["films"]:
    f.update(playcount=3, lastplayed="2026-12-01 20:00:00", resume={"position": 120.0, "total": 7000.0})
OK = KO = 0
def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail) if detail and not cond else ""))
def synchro(*args):
    env = dict(os.environ, NOTES_SYNCHRO_HOTE="127.0.0.1:18081", KODI_RPC_PAUSE_S="0", NOTES_DB=os.environ["NOTES_DB"])
    r = subprocess.run([sys.executable, "-I", os.path.join(PILE, "scripts", "notes-synchro.py")] + list(args or ["--appliquer"]), capture_output=True, text=True, env=env, timeout=120)
    return r.stdout + r.stderr
def ecritures():
    return [e for e in ETAT.get("ecritures", [])]
def ligne(g, t, profil="parent"):
    c = notes.con()
    try:
        return c.execute("SELECT etoiles, source, kodi_val, kodi_etat FROM notes WHERE profil=? AND genre=? AND tmdb=?", (profil, g, t)).fetchone()
    finally:
        c.close()

print("conversions")
verif("2 x étoiles", [notes.kodi_depuis_etoiles(e) for e in (1, 2, 3, 4, 5)] == [2, 4, 6, 8, 10])
verif("userrating -> étoiles", [notes.etoiles_depuis_kodi(v) for v in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10)] == [0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5])
verif("niveaux", [notes.niveau_de(e) for e in (1, 2, 3, 4, 5)] == ["aime_pas", "aime_pas", "moyen", "aime", "adore"])

print("1. note posée sur la télé -> importée")
ETAT["films"][0]["userrating"] = 10          # Dune
out = synchro("--simuler")
verif("--simuler n'écrit rien (base)", ligne("movie", 438631) is None, out)
out = synchro("--appliquer")
l = ligne("movie", 438631)
verif("Dune importé : 5 étoiles, source TV, userrating 10 connu", l == (5, "TV", 10, "synchro"), (l, out))
verif("aucune écriture vers Kodi pour un import", not ecritures())

print("2. note posée dans la page -> écrite dans Kodi, userrating SEUL, box libre")
notes.noter("parent", "movie", 98, niveau="aime", titre="Gladiator", source="PWA")       # Gladiator : J'aime = 4 étoiles = 8
verif("passe en file", ligne("movie", 98)[3] == "a_ecrire")
ETAT["joueur"] = {"item": {"title": "x", "uniqueid": {"tmdb": "1"}, "file": "smb://x", "type": "movie"}, "pos": 10, "pause": True, "audio": 0, "st": None}
out = synchro()
verif("pause = lecture : aucune écriture, la note reste en file", not ecritures() and ligne("movie", 98)[3] == "a_ecrire", out)
ETAT["joueur"] = None; ETAT["idle"] = False
out = synchro()
verif("activité récente (< 120 s) : aucune écriture, en file", not ecritures() and ligne("movie", 98)[3] == "a_ecrire", out)
ETAT["idle"] = True
out = synchro()
e = ecritures()
verif("box libre : une seule écriture, SetMovieDetails", len(e) == 1 and e[0][0] == "VideoLibrary.SetMovieDetails", (e, out))
verif("paramètres = movieid + userrating SEULS", e and set(e[0][1]) == {"movieid", "userrating"} and e[0][1] == {"movieid": 2, "userrating": 8}, e)
verif("relecture de vérification faite", any(a == "VideoLibrary.GetMovieDetails" for a, _ in ETAT["appels"]))
verif("playcount, lastplayed, resume intacts", all(f["playcount"] == 3 and f["lastplayed"] == "2026-12-01 20:00:00" and f["resume"] == {"position": 120.0, "total": 7000.0} for f in ETAT["films"]))
verif("état de la note : synchro, kodi_val 8", ligne("movie", 98) == (4, "PWA", 8, "synchro"), ligne("movie", 98))
n0 = len(ecritures())
synchro()
verif("repasse suivante : rien à réécrire", len(ecritures()) == n0)

print("3. série et film absent de Kodi, profil Enfants")
notes.noter("parent", "tv", 2001, niveau="adore", titre="Nocturne", source="PWA")
notes.noter("parent", "movie", 999999, niveau="aime", titre="Film absent de Kodi", source="PWA")
notes.noter("enfants", "movie", 8587, niveau="adore", titre="Le Roi Lion", source="PWA")
synchro()
e = ecritures()
verif("série : SetTVShowDetails userrating 10", any(a == "VideoLibrary.SetTVShowDetails" and p == {"tvshowid": 10, "userrating": 10} for a, p in e), e)
verif("film absent de Kodi : pas d'écriture, état « absent »", ligne("movie", 999999)[3] == "absent" and not any(p.get("movieid") == 999999 for _, p in e), ligne("movie", 999999))
verif("note Enfants : jamais envoyée à Kodi", ligne("movie", 8587, "enfants")[3] == "" and all(p.get("movieid") != 3 for _, p in e), ligne("movie", 8587, "enfants"))
verif("toutes les écritures = userrating seul", all(set(p) - {"movieid", "tvshowid"} == {"userrating"} for _, p in e), e)

print("4. changement et remise à zéro sur la télé")
ETAT["films"][0]["userrating"] = 6           # Dune : 6 -> 3 étoiles
out = synchro()
verif("Dune mis à jour : 3 étoiles, source TV", ligne("movie", 438631)[:2] == (3, "TV"), ligne("movie", 438631))
ETAT["films"][0]["userrating"] = 0
out = synchro()
verif("remise à 0 sur la télé : note retirée de la station", ligne("movie", 438631)[0] == 0, (ligne("movie", 438631), out))

print("5. conflit : la note de la page (en file) l'emporte sur l'ancienne valeur de Kodi")
notes.noter("parent", "movie", 98, niveau="adore", titre="Gladiator", source="PWA")         # 5 étoiles ; Kodi garde 8
ETAT["idle"] = False
synchro()
verif("pas d'import tant que la note est en file", ligne("movie", 98)[0] == 5 and ligne("movie", 98)[3] == "a_ecrire", ligne("movie", 98))
ETAT["idle"] = True
out = synchro()
verif("puis écrite : userrating 10", ETAT["films"][1]["userrating"] == 10 and ligne("movie", 98)[3] == "synchro", (out, ligne("movie", 98)))

print("6. notes.py n'appelle jamais Kodi")
src = open(os.path.join(PILE, "config", "demandes", "app", "notes.py"), encoding="utf-8").read()
verif("aucun appel JSON-RPC dans notes.py", "jsonrpc" not in src.lower() and not re.search(r"(?<![A-Za-z_])(?:kodi|rpc|kodi_rpc)\(", src))
print("7. GET /w/gardes-supprimes : vide pour le profil Enfants (onglet masqué), 22/12/2026")
class FauxH:
    def __init__(self, chemin, impose=None):
        self.path, self._impose, self.rep = chemin, impose, None
    def exiger_web(self): return True
    def profil_impose(self): return self._impose
    def envoyer(self, code, obj, *a): self.rep = (code, obj)
_appels = []
_vrai = notes.gardes_supprimes
notes.gardes_supprimes = lambda p="parent", jours=90: (_appels.append(p), {"gardes": [{"x": 1}], "supprimes": [], "notes": [], "regle": "r"})[1]
for chemin, impose, nom in (("/w/gardes-supprimes?profil=enfants", None, "?profil=enfants"), ("/w/gardes-supprimes?profil=parent", "enfants", "cookie Enfants imposé"),
                            ("/w/gardes-supprimes", "enfants", "cookie Enfants, sans paramètre")):
    h = FauxH(chemin, impose); notes.route(h, "GET", "/w/gardes-supprimes")
    verif("Enfants (%s) : 200 et listes vides" % nom, h.rep and h.rep[0] == 200 and h.rep[1]["gardes"] == [] and h.rep[1]["supprimes"] == [] and h.rep[1]["notes"] == [], h.rep)
verif("Enfants : la page n'est jamais calculée", not _appels, _appels)
h = FauxH("/w/gardes-supprimes?profil=parent"); notes.route(h, "GET", "/w/gardes-supprimes")
verif("Parent : contenu servi", h.rep and h.rep[0] == 200 and h.rep[1]["gardes"] == [{"x": 1}] and _appels == ["parent"], h.rep)
notes.gardes_supprimes = _vrai

print("\nRésultat : %d réussis, %d en échec" % (OK, KO))
sys.exit(1 if KO else 0)
