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
    def __init__(self, message="", cause=""):   # lot « erreurs et mots » (26/12) : l'erreur porte un code de cause, le texte reste celui du journal
        super().__init__(message)
        self.cause = cause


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
verifier("réveil : demande déposée, message", r["ok"] and os.path.exists(os.environ["BOX_REVEIL"]) and "Pause levée" in r["message"])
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

print("3. garde du 26/12 : la levée de la pause demande deux temps")
open(os.environ["BOX_ABSENTE"], "w").write("{}")
R_ = os.environ["BOX_REVEIL"]
L_ = tv.BOX_LEVEE
for f_ in (R_, L_):
    if os.path.exists(f_):
        os.remove(f_)
tv._JETONS_REVEIL.clear()
tv._ETAT["v"] = None
verifier("un simple chargement de page (lecture de l'état) ne lève rien", tv.etat().get("absente") is True and not os.path.exists(R_))
r1 = tv.reveil_deux_temps({}, maintenant=1000.0)
verifier("un clic isolé (un envoi sans jeton) ne lève rien : demande de confirmation « Tu es rentré ? »",
         r1["ok"] is False and r1.get("confirmer") is True and r1.get("titre") == "Tu es rentré ?" and isinstance(r1.get("jeton"), str) and not os.path.exists(R_))
for corps in ({}, {"confirme": True}, {"confirme": True, "jeton": "faux"}, {"jeton": r1["jeton"]}, {"confirme": "oui", "jeton": r1["jeton"]}, None, "texte", [1], {"confirme": True, "jeton": 12}):
    r = tv.reveil_deux_temps(corps, maintenant=1001.0)
    verifier("corps %r : rien n'est levé" % (str(corps)[:40],), r["ok"] is False and not os.path.exists(R_))
r1 = tv.reveil_deux_temps({}, maintenant=2000.0)
r = tv.reveil_deux_temps({"confirme": True, "jeton": r1["jeton"]}, maintenant=2000.3)
verifier("confirmation en moins d'une seconde (deux envois enchaînés) : refusée", r["ok"] is False and not os.path.exists(R_))
r = tv.reveil_deux_temps({"confirme": True, "jeton": r1["jeton"]}, maintenant=2000.0 + 121)
verifier("jeton de plus de deux minutes : refusé, nouvelle confirmation demandée", r["ok"] is False and r.get("confirmer") is True and not os.path.exists(R_))
r1 = tv.reveil_deux_temps({}, maintenant=3000.0)
r = tv.reveil_deux_temps({"confirme": True, "jeton": r1["jeton"]}, essai=True, maintenant=3002.0)
verifier("avec l'en-tête des essais : refus, même avec un jeton valide", r["ok"] is False and r.get("essai") is True and not os.path.exists(R_))
verifier("avec l'en-tête des essais : pas de jeton donné", "jeton" not in tv.reveil_deux_temps({}, essai=True))
r = tv.reveil_deux_temps({"confirme": True, "jeton": r1["jeton"]}, qui="parent", maintenant=3002.0)
d_ = json.load(open(R_)) if os.path.exists(R_) else {}
verifier("confirmation valide : la demande est écrite, date en nombre", r["ok"] is True and d_.get("demande") == "reveil" and isinstance(d_.get("quand"), int) and d_.get("profil") == "parent")
r = tv.reveil_deux_temps({"confirme": True, "jeton": r1["jeton"]}, maintenant=3004.0)
verifier("le jeton ne sert qu'une fois", r["ok"] is False and r.get("confirmer") is True)
verifier("trace « Pause levée » écrite par la page, date en nombre", isinstance(json.load(open(L_)).get("quand"), int))
verifier("pause encore en place : pas de « Pause levée » annoncée", tv.pause_levee() is None)
r = tv.reveil_deux_temps({"annuler": True})
verifier("« Annuler : laisser en pause » retire la demande tant que la box est en pause", r["ok"] is True and not os.path.exists(R_) and not os.path.exists(L_))
verifier("annuler sans demande : rien, aucune erreur", tv.reveil_deux_temps({"annuler": True})["ok"] is True)
r1 = tv.reveil_deux_temps({}, maintenant=4000.0)
tv.reveil_deux_temps({"confirme": True, "jeton": r1["jeton"]}, maintenant=4002.0)
os.remove(os.environ["BOX_ABSENTE"])
q_ = json.load(open(L_))["quand"]
verifier("pause levée : heure dite pendant 12 h, plus après", tv.pause_levee(q_ + 60) == q_ and tv.pause_levee(q_ + 43300) is None)
for mauvais in ('{"quand": "16:58"}', '{"quand": true}', '[1]', "{", ""):
    open(L_, "w").write(mauvais)
    verifier("trace abîmée (%s) : état neutre" % (mauvais[:16] or "vide"), tv.pause_levee() is None)
os.remove(R_)
verifier("hors pause : annuler et lever ne font rien", tv.reveil_deux_temps({"annuler": True})["ok"] is False and tv.reveil_deux_temps({})["ok"] is True and not os.path.exists(R_))
src_tv, js_tv = open(os.path.join(APP, "tv.py"), encoding="utf-8").read(), open(os.path.join(APP, "tv.js"), encoding="utf-8").read()
verifier("la route passe par la garde (plus d'appel direct de demander_reveil)", 'reveil_deux_temps(c_, h.headers.get("X-Essai-Navigateur") == "1", qui)' in src_tv and "h.envoyer(200, demander_reveil(qui))" not in src_tv)
verifier("page : feuille de confirmation distincte avant le second envoi", "window.confirmerFeuille(d.titre||\"Tu es rentré ?\"" in js_tv and "env({confirme:true,jeton:d.jeton})" in js_tv and "data-box-annuler" in js_tv)

print("4. « Remettre en pause » et état écrit par la station")
if hasattr(tv, "demander_pause"):
    E_ = tv.BOX_PAUSE_ETAT
    for f_ in (R_, L_, E_):
        if os.path.exists(f_):
            os.remove(f_)
    verifier("essai : « Remettre en pause » refusé avec l'en-tête des essais", tv.reveil_deux_temps({"pause": True}, essai=True)["ok"] is False and not os.path.exists(R_))
    r = tv.reveil_deux_temps({"pause": True}, qui="parent")
    d_ = json.load(open(R_)) if os.path.exists(R_) else {}
    verifier("hors pause : la demande de pause est déposée, forme du socle, date en nombre",
             r["ok"] is True and d_.get("demande") == "pause" and isinstance(d_.get("quand"), int) and d_.get("profil") == "parent" and set(d_) == {"demande", "quand", "profil"})
    os.remove(R_)
    import time as _t
    n_ = int(_t.time())
    json.dump({"en_pause": False, "depuis": None, "levee_a": n_ - 600, "cause": "bouton de la page"}, open(E_, "w"))
    verifier("état de la station : « Pause levée à … » vient de levee_a", tv.pause_levee() == n_ - 600)
    for mauvais in ('{"en_pause": false, "levee_a": "17:45"}', '{"en_pause": false, "levee_a": true}', '{"en_pause": false, "levee_a": null}',
                    '{"en_pause": true, "levee_a": %d}' % n_, '{"levee_a": %d}' % n_, "[]", "{", ""):
        open(E_, "w").write(mauvais)
        verifier("état de la station inattendu (%s) : neutre" % (mauvais[:30] or "vide"), tv.pause_levee() is None)
    open(os.environ["BOX_ABSENTE"], "w").write("{}")
    json.dump({"en_pause": False, "levee_a": n_ - 60}, open(E_, "w"))
    verifier("en pause : jamais de « Pause levée », et « Remettre en pause » ne dépose rien", tv.pause_levee() is None and tv.reveil_deux_temps({"pause": True})["ok"] is True and not os.path.exists(R_))
    os.remove(os.environ["BOX_ABSENTE"])
    js_tv = open(os.path.join(APP, "tv.js"), encoding="utf-8").read()
    verifier("page : « Remettre en pause » demande son accord avant d'envoyer", 'confirmerFeuille("Remettre en pause ?"' in js_tv and "JSON.stringify({pause:true})" in js_tv)
else:
    print("  (non posé : demander_pause absent de cette version de tv.py)")

print("box-absente : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
