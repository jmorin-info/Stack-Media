#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Essais HORS LIGNE du module tvlg.py de la page (pwa-tvlg-20261222) : dépôt des tickets, réponses, confirmation pendant une lecture,
réglage du filet de sécurité, profil Enfants, phrases de l'assistant. Faux hôte (fil qui répond aux tickets) et faux Kodi (module stub).
Aucune TV, aucune box, aucun réseau. Lancer : python3 -I scripts/tests/tvlg-pwa-tests.py (code 0 = tout vert)."""
import importlib.util, json, os, re, shutil, sys, tempfile, threading, time, types, unicodedata

TMP = tempfile.mkdtemp(prefix="tvlg-pwa-")
os.environ["TVLG_DIR"] = TMP
KODI = {"joueurs": [], "repond": True}
tc = types.ModuleType("telecommande")


def _kodi(m, params=None, delai=4):
    if not KODI["repond"]:
        raise OSError("box")
    return KODI["joueurs"]


def _norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower().replace("'", " ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


tc.kodi, tc.log, tc.norm = _kodi, (lambda m: None), _norm
sys.modules["telecommande"] = tc
spec = importlib.util.spec_from_file_location("tvlg", "/srv/media-stack/config/demandes/app/tvlg.py")
M = importlib.util.module_from_spec(spec); spec.loader.exec_module(M)
sys.modules["tvlg"] = M

HOTE = {"etat": "allumee", "appairee": True, "recus": [], "repondre": True}
RE_NOM = re.compile(r"[0-9]{10,13}-[a-z0-9]{4,16}\.json")      # même règle que scripts/tv-lg.py demandes


def faux_hote():
    rep = os.path.join(TMP, "demandes")
    while True:
        try:
            noms = sorted(os.listdir(rep))
        except FileNotFoundError:
            noms = []
        for n in noms:
            p = os.path.join(rep, n)
            t = json.load(open(p)); os.remove(p)
            HOTE["recus"].append((n, t))
            if not HOTE["repondre"]:
                continue
            e = {"t": int(time.time()), "etat": HOTE["etat"], "appairee": HOTE["appairee"], "programme": None}
            if t["cmd"] != "etat":
                code = 4 if not HOTE["appairee"] and t["cmd"] == "eteindre" else 0
                e["action"] = {"id": t["id"], "cmd": t["cmd"], "code": code, "ok": code == 0, "message": "ok"}
            json.dump(e, open(os.path.join(TMP, "etat.json"), "w"))
        time.sleep(0.1)


threading.Thread(target=faux_hote, daemon=True).start()
OK, KO = [], []


def verifier(nom, cond, detail=""):
    (OK if cond else KO).append(nom)
    print(("  ok  " if cond else "  KO  ") + nom + ("" if cond else f"   [{detail}]"), flush=True)


def cmd(c, profil="parent"):
    M._DER["cmd"] = 0
    return M.commande(c, profil)


print("== état")
verifier("sans etat.json : inconnu", M.lire_etat()["etat"] == "inconnu")
e = M.rafraichir()
verifier("rafraîchir : demande « etat » déposée et réponse lue", e["etat"] == "allumee" and HOTE["recus"][-1][1]["cmd"] == "etat", e)
verifier("noms de ticket conformes à la règle de la station", all(RE_NOM.fullmatch(n) for n, _ in HOTE["recus"]))
n = len(HOTE["recus"]); M.rafraichir()
verifier("pas plus d'une demande d'état par 15 s", len(HOTE["recus"]) == n)

print("== éteindre")
KODI["joueurs"] = [{"playerid": 1}]
r = cmd({"cmd": "eteindre"})
verifier("lecture en cours -> confirmation, rien déposé", r.get("confirmer") and not r["ok"] and len(HOTE["recus"]) == n, r)
KODI["repond"] = False
r = cmd({"cmd": "eteindre"})
verifier("box injoignable -> confirmation", r.get("confirmer"), r)
KODI.update(repond=True)
r = cmd({"cmd": "eteindre", "forcer": True})
verifier("confirmé -> déposé avec forcer, réponse", r["ok"] and HOTE["recus"][-1][1].get("forcer") is True and r["message"] == "La TV s'éteint.", r)
KODI["joueurs"] = []
r = cmd({"cmd": "eteindre"})
verifier("sans lecture -> éteinte sans confirmation", r["ok"] and not r.get("confirmer"), r)
M._DER["cmd"] = time.time()
r = M.commande({"cmd": "eteindre"}, "parent")
verifier("deux demandes en 2 s -> la seconde attend", not r["ok"], r)
HOTE["appairee"] = False
r = cmd({"cmd": "eteindre"})
verifier("non appairée -> une phrase qui dit quoi faire", r.get("non_appairee") and "appairer" in r["message"], r)
HOTE["appairee"] = True
HOTE["repondre"] = False
t0 = time.time(); r = cmd({"cmd": "eteindre"})
verifier("station muette -> réponse claire en moins de 16 s", not r["ok"] and time.time() - t0 < 16, (r, time.time() - t0))
HOTE["repondre"] = True

print("== allumer, programmer")
r = cmd({"cmd": "allumer"})
time.sleep(0.4)
verifier("allumer : réponse immédiate, ticket attendre", r["ok"] and r.get("attente") and HOTE["recus"][-1][1] == {**HOTE["recus"][-1][1], "cmd": "allumer", "attendre": True}, r)
r = cmd({"cmd": "programmer", "minutes": 30})
verifier("programmer 30 min", r["ok"] and HOTE["recus"][-1][1].get("minutes") == 30, r)
r = cmd({"cmd": "programmer", "minutes": "abc"})
verifier("durée invalide refusée", not r["ok"], r)
r = cmd({"cmd": "programmer", "fin_lecture": True})
verifier("programmer fin de lecture", r["ok"] and HOTE["recus"][-1][1].get("fin_lecture") is True, r)
r = cmd({"cmd": "rm"})
verifier("commande inconnue refusée", not r["ok"])

print("== réglage du filet de sécurité")
r = cmd({"cmd": "reglage", "veille_auto": False, "veille_minutes": 30})
verifier("désactivation écrite", r["ok"] and json.load(open(TMP + "/reglages.json")) == {"veille_auto": False, "veille_minutes": 30}, r)
r = cmd({"cmd": "reglage", "veille_auto": True, "veille_minutes": 5})
verifier("délai borné à 10 min", json.load(open(TMP + "/reglages.json"))["veille_minutes"] == 10, r)
r = cmd({"cmd": "reglage", "veille_auto": False}, "enfants")
verifier("profil Enfants : réglage refusé", not r["ok"] and json.load(open(TMP + "/reglages.json"))["veille_auto"] is True, r)
r = cmd({"cmd": "eteindre", "forcer": True}, "enfants")
verifier("profil Enfants : éteindre permis", r["ok"], r)

print("== phrases de l'assistant")
for phrase, attendu in (("Éteins la télé", ("eteindre", False)), ("éteins la TV", ("eteindre", False)), ("eteindre la television", ("eteindre", False)),
                        ("mets la télé en veille", ("eteindre", False)), ("éteins la télé quand même", ("eteindre", True)),
                        ("allume la télé", ("allumer", False)), ("rallume la tv", ("allumer", False)), ("peux-tu allumer la télé", ("allumer", False)),
                        ("coupe le son", None), ("éteins les sous-titres", None), ("arrête la lecture", None), ("allume la lumière", None), ("lance Dune", None)):
    r = M.regle(_norm(phrase))
    got = (r[0]["etat"], r[0]["forcer"] if r[0]["etat"] == "eteindre" else False) if r else None
    verifier(f"« {phrase} » -> {attendu}", got == attendu, got)
KODI["joueurs"] = [{"playerid": 1}]
M._DER["cmd"] = 0
r = M.assistant("eteindre")
verifier("assistant : lecture en cours -> dit quoi dire", not r["ok"] and "quand même" in r["message"], r)
M._DER["cmd"] = 0
r = M.assistant("eteindre", forcer=True)
verifier("assistant : « quand même » -> éteinte", r["ok"], r)

print(f"\n{len(OK)} vertes, {len(KO)} rouges", flush=True)
shutil.rmtree(TMP, ignore_errors=True)
os._exit(0 if not KO else 3)
