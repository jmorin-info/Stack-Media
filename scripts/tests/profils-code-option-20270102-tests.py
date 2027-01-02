#!/usr/bin/env python3
"""Essais HORS LIGNE de l'option « code par profil adulte » (lot code-profil-20270102, demande du propriétaire du 02/01/2027).

Deux parties :
  A. option DÉSACTIVÉE (défaut) : POST /w/profil se comporte exactement comme avant (même statut, même cookie, même corps), un code envoyé
     est ignoré, aucun écran de code (« code_requis »), POST /w/profil/code refuse les réglages, aucun fichier n'est écrit ;
  B. option ACTIVÉE : mauvais code refusé, bon code accepté, limite de 5 essais puis 60 s d'attente, Enfants sans code, réglages depuis un
     profil adulte seulement (code actuel exigé pour changer ou retirer), code jamais en clair sur le disque ni dans une réponse.

Essai HORS RÉSEAU : serveur.py importé dans ce processus, requêtes passées par le vrai gestionnaire H sans socket ; tout chemin vers un dossier
temporaire (DEMANDES_ETAT) ; rien n'est lu ni écrit ailleurs. Titres et noms INVENTÉS.
Usage : MEDIA_STACK_RACINE=<arbre> python3 -I scripts/tests/profils-code-option-20270102-tests.py [DOSSIER_APP]"""
import hashlib, http.client, io, json, os, sys, tempfile, time

RACINE = os.path.abspath(os.environ.get("MEDIA_STACK_RACINE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
A = [a for a in sys.argv[1:] if not a.startswith("--")]
APP = os.path.abspath(A[0] if A else os.path.join(RACINE, "config", "demandes", "app"))
D = tempfile.mkdtemp(prefix="code-profil-essai-")
DATA = os.path.join(D, "data")
os.makedirs(os.path.join(DATA, "profils"), exist_ok=True)
ferme = "http://127.0.0.1:9"
SECRET, JETON = "s" * 40, "j" * 40
WEB = ("essai", "essai-mdp")
os.environ.update({
    "DEMANDES_SECRET": SECRET, "DEMANDES_API_TOKEN": JETON, "DEMANDES_WEBHOOK_USER": "webhook", "DEMANDES_WEBHOOK_PASSWORD": "w" * 20,
    "MEDIA_WEB_USER": WEB[0], "MEDIA_WEB_PASSWORD": WEB[1],
    "DEMANDES_ETAT": os.path.join(DATA, "etat.db"), "FOYER_BOX_IP": "10.0.0.20", "NOTIF_CHOIX_ETAT": os.path.join(DATA, "choix.json"),
    "DISPO_ETAT": os.path.join(DATA, "dispo.db"), "DISPO_SOURCES_ACCUEIL": os.path.join(DATA, "sources-accueil.json"),
    "GOUTS_ETAT": os.path.join(DATA, "gouts.db"), "GOUTS_REGLAGES": os.path.join(DATA, "gouts-reglages.json"),
    "GARDER_DIR": os.path.join(DATA, "rapatriement"), "REPERES_DATA": DATA, "NOTES_DB": os.path.join(DATA, "notes.db"),
    "MOBILE_DATA": os.path.join(DATA, "mobile"), "SEANCE_DIR": os.path.join(DATA, "seance"), "BIBLIOTHEQUE": os.path.join(DATA, "library"),
    "ARTE_DONNEES": os.path.join(DATA, "arte"),
    "RADARR_URL": ferme, "RADARR_API_KEY": "x", "SONARR_URL": ferme, "SONARR_API_KEY": "x", "OMBI_URL": ferme, "PROWLARR_URL": ferme,
    "PROWLARR_API_KEY": "x", "STREAM_URL": ferme, "STREAM_API_TOKEN": "x", "TRAILERS_URL": ferme, "TRAILERS_TOKEN": "x",
    "MOBILE_FLUX_URL": ferme, "MOBILE_TOKEN": "x", "NTFY_URL": ferme, "ALLDEBRID_URL": ferme, "ALLDEBRID_API_KEY": "x",
    "KODI_HOTES": "127.0.0.2", "KODI_PORT": "9", "ASSISTANT_SOCK": os.path.join(D, "absent.sock"), "ASSISTANT_CA_CRT": os.path.join(D, "absent.crt"),
    "TLS_CRT": os.path.join(D, "absent.crt"), "TLS_KEY": os.path.join(D, "absent.key"),
    "BIBLIO_FOND": "0", "SORTIES_FOND": "0", "DISPO_NUIT": "99:99", "DISPO_RECH_FOND": "0"})
sys.dont_write_bytecode = True
sys.path.insert(0, APP)
import serveur, foyer, code_profil  # noqa: E402

OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    if cond:
        OK += 1
    else:
        KO += 1
        print("ÉCHEC :", nom, detail if detail else "")


class Faux(serveur.H):
    """Le vrai gestionnaire, sans socket."""

    def __init__(self, meth, chemin, entetes=None, corps=None, ip="127.0.0.1"):
        b = b"" if corps is None else json.dumps(corps).encode()
        e = dict({"Host": "127.0.0.1:8080"}, **(entetes or {}))
        if corps is not None:
            e.setdefault("Content-Type", "application/json")
            e["Content-Length"] = str(len(b))
        brut = "".join("%s: %s\r\n" % kv for kv in e.items()) + "\r\n"
        self.headers = http.client.parse_headers(io.BytesIO(brut.encode("latin-1")))
        self.command, self.path, self.request_version = meth, chemin, "HTTP/1.1"
        self.requestline = "%s %s HTTP/1.1" % (meth, chemin)
        self.client_address = (ip, 50000)
        self.rfile, self.wfile = io.BytesIO(b), io.BytesIO()
        self.close_connection = True

    def lancer(self):
        getattr(self, "do_" + self.command)()
        brut = self.wfile.getvalue()
        tete, _, corps = brut.partition(b"\r\n\r\n")
        lignes = tete.decode("latin-1").split("\r\n")
        st = int(lignes[0].split()[1])
        ent = http.client.parse_headers(io.BytesIO(("\r\n".join(lignes[1:]) + "\r\n\r\n").encode("latin-1")))
        return st, ent, corps


ENTETES = {"X-Requested-With": "demandes"}


def post(chemin, corps, cookie=None, profil=None):
    e = dict(ENTETES)
    if cookie:
        e["Cookie"] = cookie
    if profil:
        e["X-Profil"] = profil
    st, ent, c = Faux("POST", chemin, e, corps).lancer()
    try:
        return st, ent, json.loads(c or b"{}")
    except ValueError:
        return st, ent, {}


def set_cookie(ent):
    return ent.get("Set-Cookie") or ""


def reinit():
    """Dossier de données neuf : registre socle + un adulte d'essai, option absente."""
    for n in ("profils.json", code_profil.FICHIER):
        try:
            os.remove(os.path.join(DATA, "profils", n))
        except OSError:
            pass
    foyer._CACHE.update(t=0, d=None)
    code_profil._ESSAIS.clear()
    foyer.initialiser()
    foyer._CACHE["t"] = 0


def fichier_codes():
    return os.path.join(DATA, "profils", code_profil.FICHIER)


COOKIE_ENF = "dprofil=" + serveur.cookie_enfants()

reinit()
c_, r_ = foyer.modifier({"action": "creer", "nom": "Adulte essai", "couleur": "prune", "enfant": False})
B = r_["profil"]["id"]
foyer._CACHE["t"] = 0

# ---------------------------------------------------------------- A. option désactivée
print("A. option désactivée (défaut)")
verifier("A1 : aucun fichier d'option au départ", not os.path.exists(fichier_codes()))
verifier("A1 : actif() faux, code_requis faux, verifier_entree ne demande rien",
         not code_profil.actif() and not code_profil.code_requis(B) and code_profil.verifier_entree(B, None) is None
         and code_profil.verifier_entree(B, "1234") is None)
st, ent, c = post("/w/profil", {"profil": B})
verifier("A2 : ouverture d'un adulte sans code = 200, cookie Enfants retiré, corps d'avant",
         st == 200 and c == {"ok": True, "profil": "parent"} and "dprofil=;" in set_cookie(ent), (st, c, set_cookie(ent)))
st, ent, c = post("/w/profil", {"profil": B, "code": "1234"})
verifier("A3 : un code envoyé est ignoré quand l'option est désactivée (même réponse)", st == 200 and c == {"ok": True, "profil": "parent"}, (st, c))
st, ent, c = post("/w/profil", {"profil": B}, cookie=COOKIE_ENF)
verifier("A4 : sortie d'Enfants sans code = 200 (comme avant)", st == 200 and c.get("profil") == "parent", (st, c))
st, ent, c = post("/w/profil", {"profil": "enfants"})
verifier("A5 : Enfants = 200 avec cookie Enfants", st == 200 and c.get("profil") == "enfants" and "enfants." in set_cookie(ent), (st, c))
st, ent, c = post("/w/profil/code", {"action": "definir", "profil": B, "code": "4821"})
verifier("A6 : réglage des codes refusé tant que l'option est fermée (409)", st == 409 and "Activez" in c.get("message", ""), (st, c))
st, ent, c = post("/w/profil/code", {"action": "definir", "profil": B, "code": "4821"}, cookie=COOKIE_ENF)
verifier("A7 : réglage depuis Enfants refusé (403)", st == 403, (st, c))
verifier("A8 : aucun fichier écrit pendant la partie A", not os.path.exists(fichier_codes()))

# ---------------------------------------------------------------- B. option activée
print("B. option activée")
st, ent, c = post("/w/profil/code", {"action": "activer"}, profil="parent")
verifier("B1 : activation depuis un profil adulte = 200", st == 200 and c.get("option") is True, (st, c))
st, ent, c = post("/w/profil/code", {"action": "definir", "profil": B, "code": "4821"}, profil="parent")
verifier("B2 : code défini (4 chiffres) = 200, réponse sans code", st == 200 and "4821" not in json.dumps(c), (st, c))
raw = open(fichier_codes(), encoding="utf-8").read()
verifier("B3 : code jamais en clair sur le disque", "4821" not in raw and '"hash"' in raw and '"scrypt"' in raw)
d = json.loads(raw)["profils"][B]
h = hashlib.scrypt(b"4821", salt=bytes.fromhex(d["sel"]), n=d["n"], r=d["r"], p=d["p"], dklen=32, maxmem=64 * 1024 * 1024).hex()
verifier("B4 : le hachage scrypt + sel se vérifie (et pas un texte en clair)", h == d["hash"] and d["sel"] != "")
for mauvais in ("12", "abcd", "123456789", ""):
    st, ent, c = post("/w/profil/code", {"action": "definir", "profil": B, "code": mauvais}, profil="parent")
    verifier("B5 : code de forme refusée (%r) = 400" % mauvais, st == 400, (st, c))
verifier("B5 : les formes refusées n'ont rien écrit", json.loads(open(fichier_codes(), encoding="utf-8").read())["profils"][B]["hash"] == d["hash"])

st, ent, c = post("/w/profil", {"profil": B})
verifier("B6 : adulte protégé sans code = 403 code_requis, aucun cookie posé", st == 403 and c.get("code_requis") is True and not set_cookie(ent), (st, c))
st, ent, c = post("/w/profil", {"profil": B}, cookie=COOKIE_ENF)
verifier("B7 : sortie d'Enfants vers l'adulte protégé sans code = refusée", st == 403 and c.get("code_requis") is True, (st, c))
st, ent, c = post("/w/profil", {"profil": B, "code": "0000"}, cookie=COOKIE_ENF)
verifier("B8 : mauvais code refusé (403), restants annoncés", st == 403 and "restant" in c.get("message", "") and not set_cookie(ent), (st, c))
# B8 compte déjà 1 essai : 2e, 3e, 4e essais mauvais = 403 ; 5e = 429 (attente)
st2, ent2, c2 = post("/w/profil", {"profil": B, "code": "9999"})
st3, ent3, c3 = post("/w/profil", {"profil": B, "code": "9998"})
st4, ent4, c4 = post("/w/profil", {"profil": B, "code": "9997"})
verifier("B9 : 2e, 3e et 4e mauvais essais = 403", (st2, st3, st4) == (403, 403, 403), (st2, st3, st4))
st5, ent5, c5 = post("/w/profil", {"profil": B, "code": "9996"})
verifier("B9 : 5e mauvais essai = 429 avec attente", st5 == 429 and c5.get("attente", 0) > 0, (st5, c5))
st6, ent6, c6 = post("/w/profil", {"profil": B, "code": "4821"})
verifier("B10 : pendant l'attente, même le bon code est refusé (429)", st6 == 429 and not set_cookie(ent6), (st6, c6))
verifier("B10 : aucun code ni hachage dans les réponses d'échec", "4821" not in json.dumps([c, c2, c3, c4, c5, c6]) and d["hash"] not in json.dumps([c6]))
code_profil._ESSAIS["profil:" + B]["jusque"] = time.time() - 1   # l'attente est passée
st7, ent7, c7 = post("/w/profil", {"profil": B, "code": "4821"}, cookie=COOKIE_ENF)
verifier("B11 : après l'attente, le bon code ouvre le profil (200, cookie Enfants retiré)", st7 == 200 and c7.get("profil") == "parent" and "dprofil=;" in set_cookie(ent7), (st7, c7))
verifier("B11 : le compteur est remis à zéro après la réussite", "profil:" + B not in code_profil._ESSAIS)
st, ent, c = post("/w/profil", {"profil": B, "code": "4821"})
verifier("B12 : bon code = 200 sans cookie Enfants", st == 200 and c.get("profil") == "parent", (st, c))
st, ent, c = post("/w/profil", {"profil": "enfants"})
verifier("B13 : Enfants n'a jamais de code (200)", st == 200 and c.get("profil") == "enfants", (st, c))
st, ent, c = post("/w/profil", {"profil": "parent"})
verifier("B14 : le titulaire sans code attaché s'ouvre comme avant (200)", st == 200 and c.get("profil") == "parent", (st, c))

st, ent, c = post("/w/profil/code", {"action": "definir", "profil": B, "code": "1357"}, profil="parent")
verifier("B15 : changer un code sans code actuel = 403", st == 403, (st, c))
st, ent, c = post("/w/profil/code", {"action": "definir", "profil": B, "code": "1357", "code_actuel": "0000"}, profil="parent")
verifier("B15 : code actuel faux = 403", st == 403, (st, c))
st, ent, c = post("/w/profil/code", {"action": "definir", "profil": B, "code": "1357", "code_actuel": "4821"}, profil="parent")
verifier("B16 : changement avec le bon code actuel = 200", st == 200, (st, c))
st, ent, c = post("/w/profil", {"profil": B, "code": "1357"})
verifier("B16 : le nouveau code ouvre", st == 200, (st, c))
st, ent, c = post("/w/profil/code", {"action": "definir", "profil": B, "code": "1111"}, cookie=COOKIE_ENF)
verifier("B17 : réglage depuis Enfants = 403", st == 403, (st, c))
st, ent, c = post("/w/profil/code", {"action": "effacer", "profil": B}, profil="parent")
verifier("B18 : retirer un code sans le code actuel = 403", st == 403, (st, c))
st, ent, c = post("/w/profil/code", {"action": "effacer", "profil": B, "code_actuel": "1357"}, profil="parent")
verifier("B18 : retirer avec le code actuel = 200 ; le profil s'ouvre ensuite sans code", st == 200 and code_profil.code_requis(B) is False, (st, c))
st, ent, c = post("/w/profil", {"profil": B})
verifier("B18 : profil sans code = 200", st == 200, (st, c))

st, ent, c = post("/w/profil/code", {"action": "definir", "profil": B, "code": "2468"}, profil="parent")
verifier("B19 : nouveau code posé", st == 200, (st, c))
st, ent, c = post("/w/profil/code", {"action": "desactiver"}, profil="parent")
verifier("B20 : désactiver sans code actuel = 403 quand des codes existent", st == 403, (st, c))
st, ent, c = post("/w/profil/code", {"action": "desactiver", "code_actuel": "2468"}, profil="parent")
verifier("B20 : désactiver avec le code = 200", st == 200 and c.get("option") is False, (st, c))
st, ent, c = post("/w/profil", {"profil": B})
verifier("B21 : option fermée = retour au comportement d'avant (200 sans code)", st == 200 and c == {"ok": True, "profil": "parent"}, (st, c))
verifier("B21 : verifier_entree redevient None", code_profil.verifier_entree(B, None) is None)

# ---------------------------------------------------------------- C. hors route
print("C. autres chemins inchangés")
st, ent, c = Faux("GET", "/w/profil/code", {"Cookie": COOKIE_ENF}).lancer()
verifier("C1 : GET /w/profil/code depuis Enfants = 403", st == 403, st)
st, ent, c = Faux("GET", "/w/profil/code", {"X-Profil": B}).lancer()
verifier("C1 : GET /w/profil/code depuis un adulte = 200, état seul (option, identifiants), sans code", st == 200 and json.loads(c) == {"ok": True, "option": False, "avec": [B]}, (st, c))
st, ent, c = Faux("POST", "/w/profil/code", {}, {"action": "activer"}).lancer()
verifier("C2 : POST sans X-Requested-With = 403, option inchangée", st == 403 and json.loads(open(fichier_codes(), encoding="utf-8").read())["option"] is False, (st,))

print("Bilan : %d réussi(s), %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
