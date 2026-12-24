#!/usr/bin/env python3
"""pwa-suite-20261224 : « pause d'absence » de la box, essais HORS LIGNE des deux états (témoin présent / absent).
Aucune requête réseau : urllib.request.urlopen est remplacé par un piège qui compte les appels (box présente : il simule un refus de connexion).
Cas : tv.rpc et serveur.kodi ne contactent rien en pause ; /w/tv/etat dit « Box en pause pendant ton absence » ; « Lire sur la TV » répond
sans erreur ; demande de réveil déposée (sans toucher au témoin) ; hors pause : comportement d'avant (appel tenté, message « éteinte »).
Usage : python3 -I pwa-box-absente-20261224-tests.py [DOSSIER_APP]"""
import ast, importlib, json, os, sys, tempfile, types, urllib.error, urllib.request

APP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app")
TMP = tempfile.mkdtemp(prefix="box-absente-")
os.environ["BOX_ABSENTE"] = os.path.join(TMP, "box-absente.json")
os.environ["BOX_REVEIL"] = os.path.join(TMP, "box-reveil.json")
sys.path.insert(0, os.path.abspath(APP))
OK = KO = 0
APPELS = []


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def piege(req, *a, **k):
    APPELS.append(getattr(req, "full_url", str(req)))
    raise urllib.error.URLError(ConnectionRefusedError(111, "refus (essai)"))


urllib.request.urlopen = piege
tv = importlib.import_module("tv")
tv.CTX["log"] = lambda m: None

# serveur.kodi : la fonction seule, extraite du fichier (le module complet démarre un service)
src = open(os.path.join(APP, "serveur.py"), encoding="utf-8").read()
arbre = ast.parse(src)
fn = next(n for n in arbre.body if isinstance(n, ast.FunctionDef) and n.name == "kodi")


class Erreur(Exception):
    pass


NS = {"os": os, "json": json, "base64": __import__("base64"), "urllib": urllib, "Erreur": Erreur, "KODI_USER": "u", "KODI_PASS": "p",
      "KODI_HOTES": ["192.0.2.1"], "E": {}}
exec(compile(ast.Module(body=[fn], type_ignores=[]), "serveur.kodi", "exec"), NS)
kodi = NS["kodi"]


class FauxH:
    def __init__(self):
        self.rep = None
        self.headers = {"X-Requested-With": "demandes", "Origin": ""}
        self.path = "/w/box/reveil"

    def envoyer(self, code, corps):
        self.rep = (code, corps)


print("1. pause d'absence (témoin présent)")
open(os.environ["BOX_ABSENTE"], "w").write("{}")
APPELS.clear()
try:
    tv.rpc("Player.GetActivePlayers")
    verifier("tv.rpc lève Injoignable", False)
except tv.Injoignable:
    verifier("tv.rpc lève Injoignable", True)
try:
    kodi("GUI.ShowNotification", {"title": "Disponible"})
    verifier("serveur.kodi lève l'erreur", False)
except Erreur as e:
    verifier("serveur.kodi : « Kodi injoignable (box en pause d'absence) »", str(e) == "Kodi injoignable (box en pause d'absence)")
tv._ETAT.update(t=0, v=None)
e = tv.etat()
verifier("état : absente, message clair", e.get("absente") is True and e["message"].startswith("Box en pause pendant ton absence") and not e["joignable"])
verifier("aucun appel réseau vers la box", APPELS == [])
r = tv.demander_reveil("parent")
verifier("réveil : demande déposée, message", r["ok"] and os.path.exists(os.environ["BOX_REVEIL"]) and "réveille la box" in r["message"])
verifier("réveil : le témoin n'est pas touché (la station le lève)", os.path.exists(os.environ["BOX_ABSENTE"]))
D_ = json.load(open(os.environ["BOX_REVEIL"]))
verifier("réveil : forme du socle {demande: reveil, quand, profil}", D_.get("demande") == "reveil" and isinstance(D_.get("quand"), int) and D_.get("profil") == "parent")
verifier("réveil : aucun fichier temporaire laissé", not any(x.endswith(".tmp") for x in os.listdir(TMP)))
tv._ETAT.update(t=0, v=None)
verifier("état : heure de la demande de réveil", tv.etat().get("reveil_demande") is not None)
verifier("toujours aucun appel réseau", APPELS == [])

print("2. box présente (témoin absent) : comme avant")
os.remove(os.environ["BOX_ABSENTE"])
os.remove(os.environ["BOX_REVEIL"])
tv._ETAT.update(t=0, v=None)
e = tv.etat()
verifier("état : injoignable classique (box éteinte), pas « absente »", not e.get("absente") and "éteinte" in e["message"])
verifier("un appel a bien été tenté vers la box", len(APPELS) >= 1)
n = len(APPELS)
try:
    kodi("JSONRPC.Ping")
except Erreur as x:
    verifier("serveur.kodi tente l'appel et dit l'échec réseau", len(APPELS) == n + 1 and "pause" not in str(x))
r = tv.demander_reveil("parent")
verifier("réveil hors pause : rien à faire, aucun fichier", r["ok"] and not os.path.exists(os.environ["BOX_REVEIL"]))

print("box-absente : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
