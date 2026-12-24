#!/srv/media-stack/outils/venv-tv-lg/bin/python
# -*- coding: utf-8 -*-
"""Essais HORS LIGNE de scripts/tv-lg.py (tv-lg-20261222) : faux téléviseur webOS (WebSocket ws://127.0.0.1, appairage, état, extinction,
réveil par paquet magique UDP), faux Kodi (JSON-RPC), dossiers temporaires, faux secrets. Ne joint ni la vraie TV, ni la box, ni ntfy.
Lancer : /srv/media-stack/outils/venv-tv-lg/bin/python -I scripts/tests/tv-lg-tests.py   (code 0 = tout vert)"""
import asyncio, importlib.util, json, os, socket, stat, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import websockets

TMP = tempfile.mkdtemp(prefix="tv-lg-essai-")
MAC = "00:00:00:00:00:00"


def port_libre(kind=socket.SOCK_STREAM):
    s = socket.socket(socket.AF_INET, kind); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


# ------------------------------------------------------------------ faux téléviseur
class FausseTV:
    def __init__(self):
        self.port, self.port_wol = port_libre(), port_libre(socket.SOCK_DGRAM)
        self.power, self.app, self.cle_ok, self.accepter = "Active", "com.webos.app.hdmi4", "CLE-ESSAI", False
        self.wol_actif, self.delai_reveil, self.appels, self.wol_recus, self.serveur = True, 0.5, [], 0, None
        self.volume, self.muet = 12, False
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        threading.Thread(target=self._udp, daemon=True).start()
        self.allumer_reseau()

    def _sur_loop(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(5)

    def allumer_reseau(self, power="Active"):
        self.power = power
        async def f():
            self.serveur = await websockets.serve(self._client, "127.0.0.1", self.port, reuse_address=True)
        self._sur_loop(f())

    def couper_reseau(self):
        async def f():
            if self.serveur:
                self.serveur.close(); await self.serveur.wait_closed(); self.serveur = None
        self._sur_loop(f())

    def _udp(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("127.0.0.1", self.port_wol))
        while True:
            d, _ = s.recvfrom(1024)
            if d == b"\xff" * 6 + bytes.fromhex(MAC.replace(":", "")) * 16:
                self.wol_recus += 1
                if self.wol_actif and self.serveur is None:
                    time.sleep(self.delai_reveil)
                    if self.serveur is None:
                        self.allumer_reseau()

    async def _client(self, ws):
        try:
            async for brut in ws:
                m = json.loads(brut)
                t = m.get("type")
                if t == "hello":
                    await ws.send(json.dumps({"type": "hello", "id": m["id"], "payload": {"deviceType": "tv", "deviceOSReleaseVersion": "11.2.0"}}))
                elif t == "register":
                    cle = m["payload"].get("client-key")
                    if cle == self.cle_ok:
                        await ws.send(json.dumps({"type": "registered", "id": m["id"], "payload": {"client-key": cle}}))
                    else:
                        await ws.send(json.dumps({"type": "response", "id": m["id"], "payload": {"pairingType": "PROMPT", "returnValue": True}}))
                        if self.accepter:
                            await asyncio.sleep(0.3)
                            self.cle_ok = "CLE-NOUVELLE"
                            await ws.send(json.dumps({"type": "registered", "id": m["id"], "payload": {"client-key": "CLE-NOUVELLE"}}))
                elif t == "request":
                    await ws.send(json.dumps(self._req(m)))
        except websockets.ConnectionClosed:
            pass

    def _req(self, m):
        uri = m["uri"].replace("ssap://", ""); p = m.get("payload") or {}
        self.appels.append((uri, p))
        ok = lambda d=None: {"type": "response", "id": m["id"], "payload": dict(d or {}, returnValue=True)}
        if uri == "com.webos.service.tvpower/power/getPowerState":
            return ok({"state": self.power})
        if uri == "com.webos.applicationManager/getForegroundAppInfo":
            return ok({"appId": self.app})
        if uri == "audio/getVolume":
            return ok({"volumeStatus": {"volume": self.volume, "muteStatus": self.muet}})
        if uri == "audio/volumeUp":
            self.volume += 1; return ok()
        if uri == "audio/volumeDown":
            self.volume -= 1; return ok()
        if uri == "audio/setVolume":
            self.volume = p["volume"]; return ok()
        if uri == "audio/setMute":
            self.muet = p["mute"]; return ok()
        if uri in ("tv/switchInput",):
            self.app = "com.webos.app." + p["inputId"].lower().replace("_", ""); return ok()
        if uri == "system.notifications/createToast":
            return ok({"toastId": "1"})
        if uri == "com.webos.service.tvpower/power/turnOnScreen":
            self.power = "Active"; return ok()
        if uri == "system/turnOff":
            self.loop.call_later(0.3, lambda: asyncio.ensure_future(self._eteinte()))
            return ok()
        return {"type": "error", "id": m["id"], "error": "401 insufficient permissions", "payload": {}}

    async def _eteinte(self):
        self.power = "Power Off"
        if self.serveur:
            self.serveur.close(); self.serveur = None


# ------------------------------------------------------------------ faux Kodi
KODI = {"joueur": None, "idle": True, "appels": [], "repond": True, "fichier": "ep1.mkv"}


class FauxKodi(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        if not KODI["repond"]:
            self.send_response(503); self.end_headers(); return
        r = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        m, p = r["method"], r.get("params") or {}
        KODI["appels"].append(m)
        res = None
        if m == "Player.GetActivePlayers":
            res = [{"playerid": 1, "type": "video"}] if KODI["joueur"] else []
        elif m == "XBMC.GetInfoBooleans":
            res = {k: KODI["idle"] for k in p["booleans"]}
        elif m == "Player.GetItem":
            res = {"item": {"file": KODI["fichier"]}}
        elif m == "Player.PlayPause":
            KODI["joueur"] = "pause"; res = {"speed": 0}
        b = json.dumps({"jsonrpc": "2.0", "id": 1, "result": res}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


kodi_srv = ThreadingHTTPServer(("127.0.0.1", 0), FauxKodi)
threading.Thread(target=kodi_srv.serve_forever, daemon=True).start()

# ------------------------------------------------------------------ environnement d'essai puis import du module
tv = FausseTV()
os.makedirs(TMP + "/racine/secrets"); os.makedirs(TMP + "/donnees")
open(TMP + "/racine/secrets/apps.env", "w").write("KODI_WEB_USER=essai\nKODI_WEB_PASSWORD=essai\n")
CLE = TMP + "/cle.json"
json.dump({"ip": "127.0.0.1", "client_key": "CLE-ESSAI"}, open(CLE, "w"))
os.environ.update(TV_LG_CLE=CLE, TV_LG_URL=f"ws://127.0.0.1:{tv.port}", TV_LG_IP="127.0.0.1", TV_LG_MAC=MAC, TV_LG_WOL=f"127.0.0.1:{tv.port_wol}",
                  TV_LG_DONNEES=TMP + "/donnees", TV_LG_ETAT_HOTE=TMP + "/hote", TV_LG_VERROU=TMP + "/KODI-VERROU", TV_LG_ESSAI_SYSTEMD="1",
                  TV_LG_UID=str(os.getuid()), TV_LG_GID=str(os.getgid()),
                  MEDIA_STACK_RACINE=TMP + "/racine", KODI_RPC_HOTE="127.0.0.1:%d" % kodi_srv.server_address[1])
spec = importlib.util.spec_from_file_location("tvlg", "/srv/media-stack/scripts/tv-lg.py")
T = importlib.util.module_from_spec(spec); spec.loader.exec_module(T)
import lib_commun  # noqa: E402  (chargé par tv-lg.py depuis scripts/)
NTFY = []
lib_commun.ntfy = lambda *a, **k: NTFY.append((a, k)) or True        # jamais de vraie notification

OK, KO = [], []


def verifier(nom, cond, detail=""):
    (OK if cond else KO).append(nom)
    print(("  ok  " if cond else "  KO  ") + nom + ("" if cond else f"   [{detail}]"), flush=True)


def remettre(power="Active", app="com.webos.app.hdmi4"):
    time.sleep(0.5)                      # laisse finir une extinction différée du faux téléviseur
    if tv.serveur is None:
        tv.allumer_reseau(power)
    tv.power, tv.app, tv.cle_ok, tv.accepter, tv.wol_actif = power, app, "CLE-ESSAI", False, True
    KODI.update(joueur=None, idle=True, repond=True)
    json.dump({"ip": "127.0.0.1", "client_key": "CLE-ESSAI"}, open(CLE, "w"))
    for f in ("eteinte-volontaire.json", "programme.json", "veille.json", "allumage.json", "extinction.json"):
        T.drapeau_ecrire(f, None)
    for f in ("reglages.json",):
        try:
            os.remove(os.path.join(TMP, "donnees", f))
        except FileNotFoundError:
            pass
    if os.path.exists(TMP + "/KODI-VERROU"):
        os.remove(TMP + "/KODI-VERROU")


print("== état")
e = T.etat()
verifier("allumée, appairée, sur la box", e["etat"] == "allumee" and e["appairee"] and e["sur_la_box"] and T.code_etat(e) == 0, e)
verifier("volume lu", e.get("volume") == 12, e)
tv.power = "Screen Off"; e = T.etat()
verifier("écran coupé -> code 7", e["etat"] == "ecran_coupe" and T.code_etat(e) == 7, e)
tv.power = "Active Standby"; e = T.etat()
verifier("veille réseau (Quick Start+) -> veille", e["etat"] == "veille", e)
remettre()
os.remove(CLE); e = T.etat()
verifier("sans clé -> non appairée, code 4", e["etat"] == "allumee" and not e["appairee"] and T.code_etat(e) == 4, e)
json.dump({"ip": "127.0.0.1", "client_key": "MAUVAISE"}, open(CLE, "w"))
t0 = time.time(); e = T.etat()
verifier("clé refusée -> non appairée, sans attente", not e["appairee"] and time.time() - t0 < 4, (e, time.time() - t0))
remettre(); tv.couper_reseau()
t0 = time.time(); e = T.etat()
verifier("TV éteinte -> injoignable, code 3, < 3 s", e["etat"] == "injoignable" and T.code_etat(e) == 3 and time.time() - t0 < 3, (e, time.time() - t0))

print("== éteindre")
remettre(); KODI["joueur"] = "lecture"
c, msg, _ = T.eteindre()
verifier("lecture en cours -> refus 5, TV non touchée", c == 5 and not any(u == "system/turnOff" for u, _ in tv.appels), msg)
KODI["joueur"] = "pause"; c, msg, _ = T.eteindre()
verifier("pause = lecture -> refus 5", c == 5, msg)
KODI.update(joueur=None, repond=False); c, msg, _ = T.eteindre()
verifier("box injoignable -> refus 5", c == 5, msg)
KODI["repond"] = True
c, msg, m = T.eteindre(attendre=True)
verifier("box libre -> éteinte, code 0", c == 0, msg)
verifier("délai d'extinction mesuré", isinstance(m.get("extinction_s"), (int, float)) and m["extinction_s"] < 10, m)
verifier("drapeau « éteinte volontairement » posé", T.drapeau_lire("eteinte-volontaire.json") is not None)
c, msg, _ = T.eteindre()
verifier("déjà éteinte -> code 3, sans blocage", c == 3, msg)
remettre(); os.remove(CLE)
c, msg, _ = T.eteindre()
verifier("non appairée -> code 4", c == 4, msg)
remettre(); KODI["joueur"] = "lecture"
c, msg, _ = T.eteindre(forcer=True)
verifier("--forcer passe outre la lecture", c == 0, msg)

print("== allumer (Wake-on-LAN)")
remettre(); tv.couper_reseau(); T.drapeau_ecrire("eteinte-volontaire.json", {"t": 1})
n0 = tv.wol_recus
c, msg, m = T.allumer(attendre=15)
verifier("paquet magique reçu (bonne MAC)", tv.wol_recus > n0, tv.wol_recus)
verifier("TV allumée, délai mesuré", c == 0 and m.get("allumee_s") is not None, (c, msg, m))
verifier("drapeau retiré", T.drapeau_lire("eteinte-volontaire.json") is None)
remettre(); tv.couper_reseau(); tv.wol_actif = False
t0 = time.time(); c, msg, m = T.allumer(attendre=4)
verifier("réveil réseau désactivé -> code 6 dans le délai", c == 6 and time.time() - t0 < 7, (c, msg, time.time() - t0))
remettre(); tv.power = "Screen Off"
c, msg, _ = T.allumer()
verifier("écran coupé -> turnOnScreen", c == 0 and tv.power == "Active" and any(u.endswith("turnOnScreen") for u, _ in tv.appels), msg)
verifier("paquet magique : 102 octets", len(T.paquet_magique(MAC)) == 102)

print("== petites commandes")
remettre()
verifier("volume plus", T.simple(lambda x: T._volume(x, "plus"), "")[0] == 0 and tv.volume == 13)
verifier("volume 20", T.simple(lambda x: T._volume(x, "20"), "")[0] == 0 and tv.volume == 20)
verifier("muet", T.simple(lambda x: x.req("audio/setMute", {"mute": True}), "")[0] == 0 and tv.muet)
tv.app = "com.webos.app.livetv"
verifier("entrée HDMI 4", T.simple(lambda x: x.req("tv/switchInput", {"inputId": "HDMI_4"}), "")[0] == 0 and tv.app == "com.webos.app.hdmi4", tv.app)
verifier("bulle à l'écran", T.simple(lambda x: x.req("system.notifications/createToast", {"message": "essai"}), "")[0] == 0)
verifier("refus de la TV -> code 1", T.simple(lambda x: x.req("settings/setSystemSettings", {}), "")[0] == 1)
verifier("ligne de commande : usage -> 2", T.main(["volume", "fort"]) == 2)

print("== veille automatique (filet de sécurité)")


def veille_cas(nom, preparer, attendu_agir):
    remettre(); preparer(); tv.appels.clear(); NTFY.clear()
    agir, raison, _ = T.veille_decision()
    verifier(nom + f" -> {'éteint' if attendu_agir else 'rien'}", agir == attendu_agir, raison)


veille_cas("toutes conditions réunies", lambda: None, True)
veille_cas("interrupteur coupé dans la page", lambda: json.dump({"veille_auto": False}, open(TMP + "/donnees/reglages.json", "w")), False)
veille_cas("KODI-VERROU tenu", lambda: open(TMP + "/KODI-VERROU", "w").write("agent"), False)
veille_cas("TV éteinte", lambda: tv.couper_reseau(), False)
veille_cas("TV en veille réseau", lambda: setattr(tv, "power", "Active Standby"), False)
veille_cas("autre entrée (antenne)", lambda: setattr(tv, "app", "com.webos.app.livetv"), False)
veille_cas("autre entrée (HDMI 1, console)", lambda: setattr(tv, "app", "com.webos.app.hdmi1"), False)
veille_cas("lecture en cours", lambda: KODI.update(joueur="lecture"), False)
veille_cas("pause", lambda: KODI.update(joueur="pause"), False)
veille_cas("box utilisée récemment", lambda: KODI.update(idle=False), False)
veille_cas("box injoignable", lambda: KODI.update(repond=False), False)
veille_cas("TV non appairée", lambda: os.remove(CLE), False)
remettre(); json.dump({"veille_auto": True, "veille_minutes": 45}, open(TMP + "/donnees/reglages.json", "w"))
verifier("délai réglable (45 min)", T.reglages_pwa() == (True, 45))
json.dump({"veille_minutes": 2}, open(TMP + "/donnees/reglages.json", "w"))
verifier("délai borné (10 min mini)", T.reglages_pwa() == (True, 10))
remettre(); tv.appels.clear(); NTFY.clear()
T.veille(appliquer=False)
verifier("--simuler : rien éteint, aucune alerte", not any(u == "system/turnOff" for u, _ in tv.appels) and not NTFY)
remettre(); tv.appels.clear(); NTFY.clear()
T.veille(appliquer=True)
verifier("--appliquer : TV éteinte", any(u == "system/turnOff" for u, _ in tv.appels))
verifier("--appliquer : une alerte ntfy (fonction commune)", len(NTFY) == 1 and NTFY[0][1].get("cle") == "tv-veille", NTFY)
verifier("--appliquer : trace veille.json", "éteindre" in (T.drapeau_lire("veille.json") or {}).get("decision", ""))
remettre(); KODI["joueur"] = "pause"; NTFY.clear()
T.veille(appliquer=True)
verifier("--appliquer sans condition : aucune alerte", not NTFY)

print("== demandes de la page (tickets)")
remettre()
rep = TMP + "/donnees/demandes"; os.makedirs(rep, exist_ok=True)


def ticket(nom, corps):
    with open(os.path.join(rep, nom), "w") as f:
        f.write(corps if isinstance(corps, str) else json.dumps(corps))


now = int(time.time())
ticket(f"{now}000-abcd.json", {"cmd": "eteindre", "id": "x1", "t": now})
ticket(f"{now}001-bad.json", {"cmd": "rm -rf", "id": "x2", "t": now})
ticket("nom-invalide.json", {"cmd": "eteindre", "id": "x3", "t": now})
ticket(f"{now}002-vieux.json", {"cmd": "allumer", "id": "x4", "t": now - 3600})
ticket(f"{now}003-gros.json", "x" * 5000)
T.demandes()
et = json.load(open(TMP + "/donnees/etat.json"))
verifier("ticket valide exécuté, réponse publiée", (et.get("action") or {}).get("id") == "x1" and et["action"]["ok"], et.get("action"))
verifier("tickets invalides ignorés et retirés", os.listdir(rep) == [], os.listdir(rep))
verifier("etat.json lisible par le conteneur (644)", stat.S_IMODE(os.stat(TMP + "/donnees/etat.json").st_mode) == 0o644)
verifier("aucune clé dans etat.json", "CLE-ESSAI" not in open(TMP + "/donnees/etat.json").read())
remettre(); KODI["joueur"] = "lecture"
ticket(f"{now}004-abcd.json", {"cmd": "eteindre", "id": "x5", "t": now}); T.demandes()
a = json.load(open(TMP + "/donnees/etat.json"))["action"]
verifier("page : lecture en cours -> refus 5 publié", a["id"] == "x5" and a["code"] == 5, a)
ticket(f"{now}005-abcd.json", {"cmd": "eteindre", "id": "x6", "t": now, "forcer": True}); T.demandes()
a = json.load(open(TMP + "/donnees/etat.json"))["action"]
verifier("page : confirmé (forcer) -> éteinte", a["id"] == "x6" and a["ok"], a)
remettre(); tv.couper_reseau()
ticket(f"{now}006-abcd.json", {"cmd": "allumer", "id": "x7", "t": now, "attendre": True}); T.demandes()
a = json.load(open(TMP + "/donnees/etat.json"))
verifier("page : allumer -> allumée", a["action"]["id"] == "x7" and a["action"]["ok"] and a["etat"] == "allumee", a)

print("== extinction programmée")
remettre()
c, msg = T.programmer(dans=30)
p = T.drapeau_lire("programme.json")
verifier("dans 30 min : programme publié", c == 0 and p["type"] == "dans" and p["minutes"] == 30, (c, msg, p))
verifier("borne haute 240 min", T.programmer(dans=9999)[0] == 0 and T.drapeau_lire("programme.json")["minutes"] == 240)
c, msg = T.annuler_programme()
verifier("annulation", c == 0 and T.drapeau_lire("programme.json") is None, msg)
KODI["joueur"] = "lecture"; KODI["fichier"] = "ep1.mkv"
threading.Timer(1.0, lambda: KODI.update(fichier="ep2.mkv")).start()
c = T._eteindre_fin_lecture(pas=0.3, maxi=10)
verifier("fin de l'épisode : pause de l'épisode suivant puis extinction", c == 0 and KODI["joueur"] == "pause" and "Player.PlayPause" in KODI["appels"], (c, KODI["joueur"]))

print("== appairage")
remettre(); os.remove(CLE); tv.accepter = True
c = T.appairer(5)
verifier("acceptation à l'écran -> clé enregistrée", c == 0 and json.load(open(CLE))["client_key"] == "CLE-NOUVELLE")
verifier("clé en 600", stat.S_IMODE(os.stat(CLE).st_mode) == 0o600)
remettre(); os.remove(CLE); tv.accepter = False
t0 = time.time(); c = T.appairer(2)
verifier("personne n'accepte -> code 4 après le délai", c == 4 and time.time() - t0 < 6, c)

print("== garde du chien de garde « écran noir »")
spec2 = importlib.util.spec_from_file_location("ecran_noir", "/srv/media-stack/scripts/kodi-ecran-noir.py")
EN = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(EN)
if hasattr(EN, "tv_eteinte_volontairement"):
    EN.TV_DRAPEAU = TMP + "/hote/eteinte-volontaire.json"
    remettre()
    verifier("sans drapeau : surveillance normale", not EN.tv_eteinte_volontairement())
    T.drapeau_ecrire("eteinte-volontaire.json", {"t": int(time.time())})
    verifier("drapeau récent : TV éteinte volontairement", EN.tv_eteinte_volontairement())
    T.drapeau_ecrire("eteinte-volontaire.json", {"t": int(time.time()) - 13 * 3600})
    verifier("drapeau de plus de 12 h : ignoré", not EN.tv_eteinte_volontairement())
else:
    verifier("kodi-ecran-noir.py : garde tv_eteinte_volontairement présente", False)

print("== nettoyage des pixels (A-16, home-cinema-v1-20261224)")
H = 3600
remettre(); T.drapeau_ecrire("allumage.json", {"debut": int(time.time()) - 5 * H, "vu": int(time.time())})
c, msg, _ = T.eteindre()
x = T.drapeau_lire("extinction.json") or {}
verifier("extinction après 5 h : durée notée", c == 0 and x.get("duree_s", 0) >= 5 * H - 5 and T.drapeau_lire("allumage.json") is None, (c, x))
verifier("fenêtre de 90 min ouverte", T.nettoyage_pixels()[0] and T.nettoyage_pixels()[1] in (90, 91), T.nettoyage_pixels())
time.sleep(0.5); tv.couper_reseau(); n0 = tv.wol_recus; tv.appels.clear()
c, msg, m = T.allumer(automatique=True); time.sleep(0.5)
verifier("allumage automatique refusé (code 5), aucun paquet envoyé", c == 5 and tv.wol_recus == n0 and "nettoyage" in msg, (c, msg, tv.wol_recus - n0))
verifier("ligne de commande --automatique -> 5", T.main(["allumer", "--automatique"]) == 5)
c, msg, m = T.allumer(attendre=15)
verifier("demande explicite : allumée, message d'avertissement", c == 0 and "nettoyage des pixels" in msg and m.get("nettoyage_pixels") and tv.wol_recus > n0, (c, msg, m))
remettre(); tv.couper_reseau(); T.drapeau_ecrire("extinction.json", {"debut": int(time.time()) - 6 * H, "fin": int(time.time()) - 91 * 60, "duree_s": 5 * H})
c, msg, _ = T.allumer(automatique=True)
verifier("après 90 min : allumage automatique permis", c == 0 and "attention" not in msg, (c, msg))
remettre(); tv.couper_reseau(); T.drapeau_ecrire("extinction.json", {"debut": int(time.time()) - 4 * H, "fin": int(time.time()) - 60, "duree_s": 3 * H})
c, msg, _ = T.allumer(automatique=True)
verifier("après 3 h d'allumage seulement : permis", c == 0, (c, msg))
remettre(); T.drapeau_ecrire("allumage.json", {"debut": int(time.time()) - int(4.5 * H), "vu": int(time.time()) - 600}); tv.couper_reseau()
e = T.etat(); x = T.drapeau_lire("extinction.json") or {}
verifier("TV vue éteinte (veille de la minuterie) après 4 h 30 : extinction notée", e["etat"] == "injoignable" and x.get("duree_s", 0) >= 4.5 * H - 5, x)
verifier("... et la fenêtre est ouverte", T.nettoyage_pixels()[0])
remettre(); T.drapeau_ecrire("allumage.json", {"debut": int(time.time()) - 5 * H, "vu": int(time.time())}); tv.power = "Active Standby"
T.etat()
verifier("TV vue en veille réseau : extinction notée", (T.drapeau_lire("extinction.json") or {}).get("duree_s", 0) >= 5 * H - 5)
remettre(); T.drapeau_ecrire("extinction.json", {"debut": int(time.time()) - 5 * H, "fin": int(time.time()) - 10, "duree_s": 5 * H})
T.etat()
verifier("« Active » juste après l'extinction : pas un allumage", T.drapeau_lire("extinction.json") is not None and T.drapeau_lire("allumage.json") is None)
T.drapeau_ecrire("extinction.json", {"debut": int(time.time()) - 5 * H, "fin": int(time.time()) - 300, "duree_s": 5 * H})
T.etat()
verifier("rallumée ensuite : fenêtre close, nouvel allumage suivi", T.drapeau_lire("extinction.json") is None and T.drapeau_lire("allumage.json") is not None)
remettre(); T.drapeau_ecrire("allumage.json", {"debut": int(time.time()) - 5 * H, "vu": int(time.time())}); tv.appels.clear()
verifier("essai complet refusé si allumée depuis 4 h (aucune extinction)", T.essai_complet() == 5 and not any(u == "system/turnOff" for u, _ in tv.appels))
remettre(); tv.couper_reseau(); T.drapeau_ecrire("extinction.json", {"debut": int(time.time()) - 5 * H, "fin": int(time.time()) - 60, "duree_s": 5 * H})
ticket(f"{int(time.time())}010-abcd.json", {"cmd": "allumer", "id": "x9", "t": int(time.time()), "attendre": True}); T.demandes()
a = json.load(open(TMP + "/donnees/etat.json"))["action"]
verifier("page : allumer pendant la fenêtre -> fait, avec le message", a["id"] == "x9" and a["ok"] and "nettoyage des pixels" in a["message"], a)
verifier("aucune bulle ni CEC envoyée à la TV pendant ces essais", not any(u.startswith("system.notifications") for u, _ in tv.appels))

print(f"\n{len(OK)} vertes, {len(KO)} rouges", flush=True)
import shutil  # noqa: E402
shutil.rmtree(TMP, ignore_errors=True)
os._exit(0 if not KO else 3)
