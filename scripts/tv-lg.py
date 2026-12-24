#!/srv/media-stack/outils/venv-tv-lg/bin/python
# -*- coding: utf-8 -*-
"""tv-lg.py : alimentation et petites commandes du téléviseur LG OLED77C4 (webOS 26) par le réseau (tv-lg-20261222).

Lancer avec le venv de la TV :  PY=/srv/media-stack/outils/venv-tv-lg/bin/python ; $PY /srv/media-stack/scripts/tv-lg.py <commande>

  etat [--json] [--reglages-veille]   état : allumée / écran coupé / veille / éteinte ou injoignable ; entrée active ; appairage
  eteindre [--forcer] [--attendre]    éteint (ssap://system/turnOff). Refuse si une lecture est en cours sur la box (pause comprise)
                                      ou si la box ne répond pas, sauf --forcer. --attendre : mesure le délai jusqu'à l'extinction
  allumer [--attendre S] [--automatique]   Wake-on-LAN (paquet magique vers la MAC de la TV) ; écran coupé : le rallume. --attendre : mesure
                                      Nettoyage des pixels (A-16, home-cinema-v1-20261224) : dans les 90 min qui suivent une extinction
                                      après au moins 4 h d'allumage, un allumage AUTOMATIQUE est refusé (code 5) ; une demande explicite
                                      (ligne de commande, page) allume quand même et le message prévient
  volume plus|moins|N  ·  muet oui|non  ·  hdmi (entrée HDMI 4, celle de la box)  ·  notifier "texte" (bulle à l'écran)
  appairer [--attente S]              demande d'autorisation à l'écran (jmorin accepte à la télécommande) ; sans effet si déjà appairée
  essai-complet                       éteindre puis allumer, avec mesures (TV allumée, box libre, KODI-VERROU libre)
  programmer --dans MIN | --fin-lecture · annuler-programme   extinction programmée (unité transitoire media-tv-lg-programme)
  veille --simuler | --appliquer      filet de sécurité (minuterie media-tv-veille) : éteint la TV si elle est allumée, sur l'entrée de la box,
                                      sans lecture (pause comprise), box inactive depuis N min (30 par défaut), KODI-VERROU libre, interrupteur actif
  demandes                            traite les demandes déposées par la page « Mes demandes » (unité media-tv-lg.path)

Codes de retour : 0 fait (etat : TV allumée) · 1 erreur ou refus de la TV · 2 usage · 3 TV injoignable (éteinte ou hors réseau)
                  4 non appairée (clé absente ou refusée) · 5 refusé par une garde (lecture en cours, box inconnue, verrou)
                  6 délai dépassé (allumage sans réponse) · 7 etat : TV en veille ou écran coupé.
Jamais : CEC, écriture sur la box, réglage d'image. Ne lit et n'écrit que la clé secrets/tv-lg-c4.json (jamais affichée).
Une TV injoignable ne bloque jamais : connexion TCP limitée à 2 s, chaque échange à 8 s, une commande entière à 20 s."""
import argparse, asyncio, datetime as dt, importlib.util, json, os, re, socket, subprocess, sys, time

BASE = "/srv/media-stack"
sys.path.insert(0, BASE + "/scripts")
_spec = importlib.util.spec_from_file_location("tv_lg_reglages", BASE + "/scripts/tv-lg-reglages.py")
R = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(R)          # classe TV (client WebSocket), manifeste, lecture de la clé : code d'appairage du 19/12 réutilisé tel quel
import websockets                    # noqa: E402  (venv outils/venv-tv-lg)

E = os.environ
CLE = E.get("TV_LG_CLE", BASE + "/secrets/tv-lg-c4.json")
R.CLE = CLE
MAC = E.get("TV_LG_MAC", "00:00:00:00:00:00")
URL = E.get("TV_LG_URL")             # essais : ws://127.0.0.1:PORT (faux téléviseur) ; sinon wss://IP:3001
WOL = E.get("TV_LG_WOL", "10.0.0.255:9,255.255.255.255:9")
APP_BOX = E.get("TV_LG_APP_BOX", "com.webos.app.hdmi4")
ID_BOX = "HDMI_4"
DONNEES = E.get("TV_LG_DONNEES", BASE + "/config/demandes/data/tv-lg")      # partagé avec le conteneur media-demandes (/data/tv-lg)
ETAT_HOTE = E.get("TV_LG_ETAT_HOTE", "/var/lib/media-tv-lg")
VERROU = E.get("TV_LG_VERROU", BASE + "/KODI-VERROU")
UID_PWA, GID_PWA = int(E.get("TV_LG_UID", "985")), int(E.get("TV_LG_GID", "966"))
ETATS_ALLUMEE = ("Active", "Screen Saver")
ETATS_VEILLE = ("Active Standby", "Suspend", "Power Off", "Request Active Standby", "Request Suspend", "Request Power Off")
CMDS_PWA = ("etat", "eteindre", "allumer", "programmer", "annuler-programme")
# A-16 (home-cinema-v1-20261224) : nettoyage des pixels de l'OLED, lancé par la TV en veille après environ 4 h d'usage (chapitre 04).
# La pile suit l'allumage (première fois vue allumée, dernière fois vue allumée) et l'extinction, dans ETAT_HOTE (allumage.json, extinction.json).
NETTOYAGE_SEUIL_S = int(E.get("TV_LG_NETTOYAGE_SEUIL_S", 4 * 3600))
NETTOYAGE_FENETRE_S = int(E.get("TV_LG_NETTOYAGE_FENETRE_S", 90 * 60))


class Garde(Exception):
    pass


def journal(m):
    print(f"[{dt.datetime.now():%H:%M:%S}] {m}", flush=True)


def ip_tv():
    if E.get("TV_LG_IP"):
        return E["TV_LG_IP"]
    try:
        with open(CLE, encoding="utf-8") as f:
            return json.load(f).get("ip") or "10.0.0.30"
    except (OSError, ValueError):
        return "10.0.0.30"


def url_tv():
    return URL or f"wss://{ip_tv()}:3001"


def joignable(delai=2.0):
    m = re.match(r"wss?://([^:/]+):(\d+)", url_tv())
    try:
        with socket.create_connection((m.group(1), int(m.group(2))), timeout=delai):
            return True
    except OSError:
        return False


# ------------------------------------------------------------------ client : TV de tv-lg-reglages, URL réglable, appairage sans attente
class TV(R.TV):
    async def ouvrir(self):
        ctx = self.ctx if url_tv().startswith("wss") else None
        self.ws = await websockets.connect(url_tv(), ssl=ctx, open_timeout=4, ping_interval=None, max_size=2**20)
        await self.ws.send(json.dumps({"id": "hello", "type": "hello", "payload": {}}))
        r = json.loads(await asyncio.wait_for(self.ws.recv(), 5))
        if r.get("type") != "hello" or r.get("payload", {}).get("deviceType") != "tv":
            raise R.ErreurTV("réponse hello inattendue")
        self.hello = r["payload"]

    async def avec_cle(self, cle):
        """Enregistrement avec la clé connue. Si la TV affiche une demande (clé refusée), on coupe aussitôt : rien ne reste à l'écran."""
        with open(R.MANIFESTE, encoding="utf-8") as f:
            man = json.load(f)
        await self.ws.send(json.dumps({"type": "register", "id": "register_0",
                                       "payload": {"forcePairing": False, "pairingType": "PROMPT", "manifest": man, "client-key": cle}}))
        fin = time.time() + 6
        while time.time() < fin:
            m = json.loads(await asyncio.wait_for(self.ws.recv(), max(0.5, fin - time.time())))
            if m.get("type") == "registered":
                return
            if m.get("type") == "error" or m.get("payload", {}).get("pairingType") == "PROMPT":
                raise NonAppairee("clé refusée par la TV : réappairer (tv-lg.py appairer)")
        raise NonAppairee("pas de réponse à l'enregistrement")

    async def req(self, uri, payload=None):
        return await asyncio.wait_for(super().req(uri, payload), 8)


class NonAppairee(Exception):
    pass


async def session(travail):
    """Ouvre, enregistre avec la clé, exécute travail(tv), ferme. Lève NonAppairee / OSError."""
    cle = R.lire_cle()
    if not cle:
        raise NonAppairee(f"pas de clé d'appairage ({CLE})")
    tv = TV(ip_tv())
    try:
        await tv.ouvrir()
        await tv.avec_cle(cle)
        return await travail(tv)
    finally:
        try:
            await asyncio.wait_for(tv.fermer(), 2)
        except Exception:  # noqa: BLE001
            pass


def lancer(travail, delai=20):
    return asyncio.run(asyncio.wait_for(session(travail), delai))


# ------------------------------------------------------------------ état
def drapeau_lire(nom):
    try:
        with open(os.path.join(ETAT_HOTE, nom), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def drapeau_ecrire(nom, valeur):
    os.makedirs(ETAT_HOTE, exist_ok=True)
    p = os.path.join(ETAT_HOTE, nom)
    if valeur is None:
        try:
            os.remove(p)
        except FileNotFoundError:
            pass
        return
    with open(p + ".n", "w", encoding="utf-8") as f:
        json.dump(valeur, f, ensure_ascii=False)
    os.replace(p + ".n", p)


async def _lire_etat(tv, reglages=False):
    d = {}
    try:
        d["power"] = (await tv.req("com.webos.service.tvpower/power/getPowerState")).get("state")
    except Exception as e:  # noqa: BLE001
        d["power"] = None; d["power_erreur"] = str(e)[:80]
    try:
        d["entree"] = (await tv.req("com.webos.applicationManager/getForegroundAppInfo")).get("appId")
    except Exception:  # noqa: BLE001
        d["entree"] = None
    try:
        v = await tv.req("audio/getVolume")
        d["volume"] = v.get("volume", (v.get("volumeStatus") or {}).get("volume"))
        d["muet"] = v.get("muted", (v.get("volumeStatus") or {}).get("muteStatus"))
    except Exception:  # noqa: BLE001
        pass
    if reglages:
        d["reglages_veille"] = {}
        for cat, cles in (("time", ["sleepTimer", "autoOff", "onTimer", "offTimer"]), ("option", ["autoPowerOff", "standByLight", "quickStartMode"]),
                          ("network", ["wolwowlOnOff"]), ("general", ["autoPowerOff"])):
            v, refus = await R.lire_cat(tv, cat, cles)
            d["reglages_veille"][cat] = {"lu": v, "non_lu": refus}
    return d


def etat(reglages=False):
    """Dictionnaire d'état ; ne lève jamais."""
    e = {"t": int(time.time()), "ip": ip_tv(), "appairee": bool(R.lire_cle()), "eteinte_volontairement": bool(drapeau_lire("eteinte-volontaire.json"))}
    if not joignable():
        e["etat"] = "injoignable"
        suivre_allumage("injoignable")
        return e
    try:
        d = lancer(lambda tv: _lire_etat(tv, reglages), 15)
    except NonAppairee as x:
        e.update(etat="allumee", appairee=False, message=str(x))
        return e
    except Exception as x:  # noqa: BLE001
        e.update(etat="injoignable", message=f"{type(x).__name__}")
        return e
    e.update(d)
    p = d.get("power")
    e["etat"] = ("allumee" if p in ETATS_ALLUMEE or p is None else "ecran_coupe" if p == "Screen Off" else "veille" if p in ETATS_VEILLE else "allumee")
    e["sur_la_box"] = d.get("entree") == APP_BOX
    suivre_allumage(e["etat"])
    d0 = drapeau_lire("eteinte-volontaire.json") or {}
    if e["etat"] == "allumee" and time.time() - float(d0.get("t") or 0) > 90:     # 90 s : la TV répond encore juste après l'extinction
        drapeau_ecrire("eteinte-volontaire.json", None)
        e["eteinte_volontairement"] = False
    return e


def suivre_allumage(etat_tv, t=None):
    """A-16 : allumée (ou écran coupé) -> allumage.json {debut, vu} ; vue éteinte ou en veille après un allumage suivi -> extinction.json
    {debut, fin, duree_s} (fin = première fois vue éteinte, borne prudente). Ne lève jamais ; aucune requête vers la TV."""
    t = int(t or time.time())
    try:
        a = drapeau_lire("allumage.json")
        if etat_tv in ("allumee", "ecran_coupe"):
            x = drapeau_lire("extinction.json") or {}
            if x and t - int(x.get("fin") or 0) < 120:      # la TV répond encore « Active » juste après l'extinction : ce n'est pas un allumage
                return
            if x:
                drapeau_ecrire("extinction.json", None)     # rallumée : plus de nettoyage en cours
            drapeau_ecrire("allumage.json", {"debut": (a or {}).get("debut") or t, "vu": t})
        elif etat_tv in ("veille", "injoignable") and a:
            noter_extinction(t, a)
    except Exception:  # noqa: BLE001
        pass


def noter_extinction(t, a=None):
    a = a if a is not None else drapeau_lire("allumage.json")
    if not a:
        return
    debut = int(a.get("debut") or t)
    drapeau_ecrire("extinction.json", {"debut": debut, "fin": int(t), "duree_s": max(0, int(t) - debut)})
    drapeau_ecrire("allumage.json", None)


def nettoyage_pixels(maintenant=None):
    """(True, minutes restantes, durée d'allumage en h) si la TV a été éteinte il y a moins de 90 min après au moins 4 h d'allumage."""
    x = drapeau_lire("extinction.json") or {}
    maintenant = maintenant or time.time()
    try:
        reste = float(x.get("fin") or 0) + NETTOYAGE_FENETRE_S - maintenant
        if float(x.get("duree_s") or 0) >= NETTOYAGE_SEUIL_S and 0 < reste <= NETTOYAGE_FENETRE_S:
            return True, int(reste // 60) + 1, round(float(x["duree_s"]) / 3600, 1)
    except (TypeError, ValueError):
        pass
    return False, 0, 0


def code_etat(e):
    return {"allumee": 0 if e.get("appairee") else 4, "injoignable": 3}.get(e["etat"], 7)


# ------------------------------------------------------------------ box (lecture seule)
def box_lecture():
    """(True|False|None, détail) : None = box injoignable ou état inconnu. Lecture seule (Player.GetActivePlayers)."""
    import lib_commun as lc
    try:
        r = lc.kodi_rpc("Player.GetActivePlayers", timeout=4)
        return bool(r), json.dumps(r)
    except Exception as x:  # noqa: BLE001
        return None, type(x).__name__


def box_inactive(secondes):
    import lib_commun as lc
    cle = "System.IdleTime(%d)" % int(secondes)
    try:
        return bool((lc.kodi_rpc("XBMC.GetInfoBooleans", {"booleans": [cle]}, timeout=4) or {}).get(cle))
    except Exception:  # noqa: BLE001
        return None


def verrou_tenu():
    return os.path.exists(VERROU)


# ------------------------------------------------------------------ actions
def eteindre(forcer=False, attendre=False, origine="station"):
    """-> (code, message, mesures)."""
    if not joignable():
        return 3, "TV injoignable : déjà éteinte, ou hors réseau", {}
    if not forcer:
        lit, det = box_lecture()
        if lit is None:
            return 5, f"box injoignable ({det}) : état de lecture inconnu, rien fait (--forcer pour passer outre)", {}
        if lit:
            return 5, "lecture en cours sur la box (pause comprise) : rien fait (--forcer pour passer outre)", {}
    t0 = time.time()
    try:
        lancer(lambda tv: tv.req("system/turnOff"), 15)
    except NonAppairee as x:
        return 4, str(x), {}
    except R.ErreurTV as x:
        return 1, f"la TV a refusé l'extinction : {x}", {}
    except Exception as x:  # noqa: BLE001
        return 1, f"échec de l'extinction : {type(x).__name__}", {}
    drapeau_ecrire("eteinte-volontaire.json", {"t": int(t0), "origine": origine})
    noter_extinction(int(t0))                 # A-16 : durée d'allumage connue -> fenêtre du nettoyage des pixels
    m = {"commande_s": round(time.time() - t0, 1)}
    if attendre:
        fin = t0 + 60
        while time.time() < fin:
            e = etat()
            if e["etat"] in ("injoignable", "veille"):
                m["extinction_s"] = round(time.time() - t0, 1); m["etat_final"] = e["etat"]
                break
            time.sleep(1)
        else:
            m["extinction_s"] = None
    return 0, "TV éteinte", m


def paquet_magique(mac):
    b = bytes.fromhex(re.sub(r"[^0-9a-fA-F]", "", mac))
    if len(b) != 6:
        raise ValueError("adresse MAC invalide")
    return b"\xff" * 6 + b * 16


def envoyer_wol(mac=MAC):
    p = paquet_magique(mac)
    envoyes = 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for _ in range(3):
            for dest in WOL.split(","):
                h, port = dest.strip().rsplit(":", 1)
                try:
                    s.sendto(p, (h, int(port))); envoyes += 1
                except OSError:
                    pass
            time.sleep(0.2)
    return envoyes


def allumer(attendre=0, automatique=False):
    """automatique=True : allumage décidé par la pile elle-même (jamais pendant le nettoyage des pixels) ; False : demande explicite."""
    t0 = time.time()
    m = {}
    nettoyage, reste_min, duree_h = nettoyage_pixels(t0)
    avertissement = ""
    if nettoyage:
        if automatique:
            return 5, (f"nettoyage des pixels probablement en cours (TV éteinte après {duree_h} h d'allumage) : pas d'allumage "
                       f"automatique avant {reste_min} min"), {"nettoyage_pixels": True}
        m["nettoyage_pixels"] = True
        avertissement = (f" ; attention : la TV a été éteinte après {duree_h} h d'allumage, son nettoyage des pixels est peut-être en cours "
                         f"(encore {reste_min} min) et l'allumage l'interrompt")
    if joignable():
        e = etat()
        if e["etat"] == "allumee":
            drapeau_ecrire("eteinte-volontaire.json", None)
            return 0, "TV déjà allumée", m
        if e["etat"] == "ecran_coupe":
            try:
                lancer(lambda tv: tv.req("com.webos.service.tvpower/power/turnOnScreen"), 10)
                drapeau_ecrire("eteinte-volontaire.json", None)
                return 0, "écran rallumé", m          # écran coupé : la TV n'est pas en veille, aucun nettoyage en cours
            except Exception:  # noqa: BLE001
                pass
    n = envoyer_wol()
    m["paquets"] = n
    drapeau_ecrire("eteinte-volontaire.json", None)
    if not n:
        return 1, "paquet Wake-on-LAN non envoyé (réseau)", m
    if not attendre:
        return 0, "demande d'allumage envoyée (Wake-on-LAN)" + avertissement, m
    fin = t0 + attendre
    relance = t0 + 5
    while time.time() < fin:
        if joignable(1.0):
            m["reseau_s"] = m.get("reseau_s") or round(time.time() - t0, 1)
            e = etat()
            if e["etat"] == "allumee":
                m["allumee_s"] = round(time.time() - t0, 1); m["entree"] = e.get("entree")
                return 0, "TV allumée" + avertissement, m
        if time.time() > relance:
            envoyer_wol(); relance = time.time() + 5
        time.sleep(1)
    return 6, f"pas de réponse de la TV après {attendre} s : réveil par le réseau désactivé sur la TV ?", m


async def _volume(tv, v):
    if v == "plus":
        return await tv.req("audio/volumeUp")
    if v == "moins":
        return await tv.req("audio/volumeDown")
    return await tv.req("audio/setVolume", {"volume": max(0, min(100, int(v)))})


def simple(travail, ok):
    if not joignable():
        return 3, "TV injoignable (éteinte ?)"
    try:
        lancer(travail, 15)
        return 0, ok
    except NonAppairee as x:
        return 4, str(x)
    except R.ErreurTV as x:
        return 1, f"refusé par la TV : {x}"
    except Exception as x:  # noqa: BLE001
        return 1, f"échec : {type(x).__name__}"


# ------------------------------------------------------------------ extinction programmée
UNITE_PROG = "media-tv-lg-programme"


def programmer(dans=None, fin_lecture=False):
    annuler_programme(silencieux=True)
    py, moi = sys.executable, os.path.abspath(__file__)
    if dans:
        dans = max(1, min(240, int(dans)))
        cmd = ["systemd-run", "--unit", UNITE_PROG, "--on-active", f"{dans}m", "--timer-property=AccuracySec=10s",
               "--description", f"TV LG : extinction programmée dans {dans} min (tv-lg-20261222)", py, moi, "_eteindre-programme"]
        info = {"type": "dans", "minutes": dans, "echeance": int(time.time() + dans * 60)}
    else:
        cmd = ["systemd-run", "--unit", UNITE_PROG, "-p", "RuntimeMaxSec=5h",
               "--description", "TV LG : extinction à la fin de la lecture (tv-lg-20261222)", py, moi, "_eteindre-fin-lecture"]
        info = {"type": "fin_lecture"}
    if E.get("TV_LG_ESSAI_SYSTEMD"):            # essais : pas d'unité transitoire
        cmd = None
    if cmd and subprocess.run(cmd, capture_output=True, timeout=15).returncode != 0:
        return 1, "programmation impossible (systemd-run)"
    info["t"] = int(time.time())
    drapeau_ecrire("programme.json", info)
    return 0, ("TV éteinte dans %d min" % dans) if dans else "TV éteinte à la fin de la lecture"


def annuler_programme(silencieux=False):
    if not E.get("TV_LG_ESSAI_SYSTEMD"):
        for u in (UNITE_PROG + ".timer", UNITE_PROG + ".service"):
            subprocess.run(["systemctl", "stop", u], capture_output=True, timeout=15)
    eu = drapeau_lire("programme.json")
    drapeau_ecrire("programme.json", None)
    return 0, "extinction programmée annulée" if eu else "aucune extinction programmée"


def _pause_box():
    """Minuterie de sommeil : met la lecture en pause avant d'éteindre (comme la touche pause de la télécommande ; aucune écriture de fichier)."""
    import lib_commun as lc
    try:
        for p in lc.kodi_rpc("Player.GetActivePlayers", timeout=4) or []:
            lc.kodi_rpc("Player.PlayPause", {"playerid": p["playerid"], "play": False}, timeout=4)
    except Exception:  # noqa: BLE001
        pass


def _eteindre_programme():
    drapeau_ecrire("programme.json", None)
    _pause_box()
    c, msg, _ = eteindre(forcer=True, origine="programme")
    journal(msg)
    publier()
    return c


def _eteindre_fin_lecture(pas=20, maxi=5 * 3600):
    """Attend que l'élément lu change ou que la lecture s'arrête, puis éteint (pause comprise, la pause ne compte pas comme une fin)."""
    import lib_commun as lc

    def courant():
        try:
            ps = lc.kodi_rpc("Player.GetActivePlayers", timeout=4) or []
            if not ps:
                return None
            it = lc.kodi_rpc("Player.GetItem", {"playerid": ps[0]["playerid"], "properties": ["file"]}, timeout=4) or {}
            return (it.get("item") or {}).get("file") or (it.get("item") or {}).get("label") or "?"
        except Exception:  # noqa: BLE001
            return "?"
    depart, t0 = courant(), time.time()
    while time.time() - t0 < maxi:
        c = courant()
        if c is None or (depart not in (None, "?") and c not in ("?", depart)):
            break
        time.sleep(pas)
    if courant():
        _pause_box()          # épisode suivant enchaîné : on le met en pause (point de reprise gardé par Kodi)
    return _eteindre_programme()


# ------------------------------------------------------------------ filet de sécurité : veille automatique
def reglages_pwa():
    try:
        with open(os.path.join(DONNEES, "reglages.json"), encoding="utf-8") as f:
            r = json.load(f)
    except (OSError, ValueError):
        r = {}
    actif = r.get("veille_auto", True) is not False
    try:
        minutes = max(10, min(240, int(r.get("veille_minutes", 30))))
    except (TypeError, ValueError):
        minutes = 30
    return actif, minutes


def veille_decision():
    """(agir: bool, raison, détail) ; lecture seule."""
    e = etat()                            # toujours lu en premier : retire le drapeau « éteinte volontairement » si la TV a été rallumée à la main
    actif, minutes = reglages_pwa()
    if not actif:
        return False, "interrupteur « Éteindre la TV toute seule » désactivé dans la page", {}
    if verrou_tenu():
        return False, "KODI-VERROU tenu (un travail d'agent sur la box)", {}
    if e["etat"] != "allumee":
        return False, f"TV {e['etat']}", {"etat": e["etat"]}
    if not e.get("appairee"):
        return False, "TV non appairée", {}
    if e.get("entree") != APP_BOX:
        return False, f"entrée active {e.get('entree')} : pas celle de la box, on ne touche à rien", {}
    lit, det = box_lecture()
    if lit is None:
        return False, f"box injoignable ({det}) : on ne sait pas, rien", {}
    if lit:
        return False, "lecture en cours (pause comprise)", {}
    ina = box_inactive(minutes * 60)
    if ina is None:
        return False, "inactivité de la box illisible", {}
    if not ina:
        return False, f"box utilisée il y a moins de {minutes} min", {}
    return True, f"TV allumée sur la box, rien en lecture, box inactive depuis {minutes} min", {"minutes": minutes}


def veille(appliquer):
    agir, raison, det = veille_decision()
    trace = {"t": int(time.time()), "decision": ("éteindre" if agir else "rien") + " : " + raison}
    if not agir:
        journal("rien : " + raison)
    elif not appliquer:
        journal("SIMULATION : éteindrait la TV (" + raison + ")")
        trace["decision"] = "simulation : " + trace["decision"]
    else:
        if verrou_tenu():                 # revérifié juste avant d'agir
            journal("rien : KODI-VERROU pris entre-temps"); return 0
        c, msg, _ = eteindre(forcer=False, origine="veille")
        trace["resultat"] = msg
        journal(msg)
        if c == 0:
            try:
                import lib_commun as lc
                lc.ntfy("TV éteinte toute seule", f"La TV était allumée sur la box sans rien regarder depuis {det.get('minutes', 30)} min : "
                        "éteinte par le réseau. Désactivable dans la page Mes demandes (télécommande).", 2, cle="tv-veille", categorie="discret")
            except Exception:  # noqa: BLE001
                pass
            publier()
    if appliquer:
        drapeau_ecrire("veille.json", trace)
    return 0


# ------------------------------------------------------------------ demandes de la page (tickets)
def ecrire_partage(nom, valeur):
    os.makedirs(DONNEES, exist_ok=True)
    p = os.path.join(DONNEES, nom)
    with open(p + ".n", "w", encoding="utf-8") as f:
        json.dump(valeur, f, ensure_ascii=False)
    os.chmod(p + ".n", 0o644)
    try:
        os.chown(p + ".n", UID_PWA, GID_PWA)
    except OSError:
        pass
    os.replace(p + ".n", p)


def publier(e=None, action=None):
    e = dict(e or etat())
    e.pop("reglages_veille", None)
    e["programme"] = drapeau_lire("programme.json")
    e["veille"] = drapeau_lire("veille.json")
    e["veille_auto"], e["veille_minutes"] = reglages_pwa()
    if action:
        e["action"] = action
    else:
        try:
            with open(os.path.join(DONNEES, "etat.json"), encoding="utf-8") as f:
                a = json.load(f).get("action")
            if a:
                e["action"] = a
        except (OSError, ValueError):
            pass
    ecrire_partage("etat.json", e)
    return e


def demandes():
    rep = os.path.join(DONNEES, "demandes")
    os.makedirs(rep, exist_ok=True)
    fait = 0
    for _ in range(20):
        noms = sorted(n for n in os.listdir(rep) if n.endswith(".json"))
        if not noms:
            break
        for n in noms:
            p = os.path.join(rep, n)
            try:
                if os.path.getsize(p) > 2048 or not re.fullmatch(r"[0-9]{10,13}-[a-z0-9]{4,16}\.json", n):
                    raise ValueError("ticket refusé")
                with open(p, encoding="utf-8") as f:
                    t = json.load(f)
            except (OSError, ValueError):
                t = None
            finally:
                try:
                    os.remove(p)
                except OSError:
                    pass
            if not isinstance(t, dict) or t.get("cmd") not in CMDS_PWA:
                continue
            if time.time() - float(t.get("t") or 0) > 120:      # trop vieux : ignoré
                continue
            fait += 1
            traiter(t)
    if not fait:
        publier()
    return 0


def traiter(t):
    cmd, ident, t0 = t["cmd"], str(t.get("id") or "")[:32], time.time()
    m = {}
    if cmd == "etat":
        publier(); return
    if cmd == "eteindre":
        c, msg, m = eteindre(forcer=bool(t.get("forcer")), origine="page")
    elif cmd == "allumer":
        c, msg, m = allumer(attendre=int(t.get("attendre") or 0) and 45)
    elif cmd == "programmer":
        c, msg = programmer(dans=t.get("minutes"), fin_lecture=bool(t.get("fin_lecture"))) if (t.get("minutes") or t.get("fin_lecture")) else (2, "programmation incomplète")
    else:
        c, msg = annuler_programme()
    journal(f"page : {cmd} -> {c} {msg}")
    publier(action={"id": ident, "cmd": cmd, "code": c, "ok": c == 0, "message": msg, "t": int(time.time()), "duree_s": round(time.time() - t0, 1), "mesures": m})


# ------------------------------------------------------------------ essai complet
def essai_complet():
    res = {"debut": dt.datetime.now().isoformat(timespec="seconds")}
    if verrou_tenu():
        journal("KODI-VERROU tenu : essai refusé"); return 5
    e = etat()
    res["avant"] = {k: e.get(k) for k in ("etat", "entree", "power", "appairee")}
    if e["etat"] != "allumee" or not e.get("appairee"):
        journal(f"la TV doit être allumée et appairée (etat={e['etat']}, appairée={e.get('appairee')})"); return code_etat(e) or 1
    a = drapeau_lire("allumage.json") or {}
    if time.time() - float(a.get("debut") or time.time()) >= NETTOYAGE_SEUIL_S:      # A-16 : l'essai rallume 10 s après l'extinction
        journal("TV allumée depuis au moins 4 h : l'extinction lancerait le nettoyage des pixels, que l'essai interromprait ; essai refusé"); return 5
    c, msg, m = eteindre(attendre=True, origine="essai")
    res["eteindre"] = {"code": c, "message": msg, **m}
    journal(f"éteindre : {msg} {m}")
    if c:
        print(json.dumps(res, ensure_ascii=False, indent=1)); return c
    time.sleep(10)
    c2, msg2, m2 = allumer(attendre=90)
    res["allumer"] = {"code": c2, "message": msg2, **m2}
    journal(f"allumer : {msg2} {m2}")
    if c2 == 0:
        time.sleep(3)
        e2 = etat()
        res["apres"] = {k: e2.get(k) for k in ("etat", "entree", "power")}
        res["image_box"] = e2.get("entree") == APP_BOX
        if not res["image_box"]:
            simple(lambda tv: tv.req("tv/switchInput", {"inputId": ID_BOX}), "HDMI 4")
    lit, _ = box_lecture()
    res["box_repond"] = lit is not None
    print(json.dumps(res, ensure_ascii=False, indent=1))
    os.makedirs(BASE + "/plan/tv-lg", exist_ok=True)
    with open(BASE + f"/plan/tv-lg/essai-{dt.datetime.now():%Y%m%d-%H%M%S}.json", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    publier()
    return c2


# ------------------------------------------------------------------ appairage
def appairer(attente):
    if R.lire_cle():
        if not joignable():
            journal("une clé existe ; TV injoignable : impossible de la vérifier maintenant"); return 3
        e = etat()
        if e.get("appairee"):
            journal("déjà appairée : la clé est acceptée par la TV"); return 0
        journal("la clé existante est refusée par la TV : nouvelle demande d'appairage")
        os.replace(CLE, CLE + f".refusee-{dt.datetime.now():%Y%m%d-%H%M%S}")
    if not joignable():
        journal("TV injoignable : l'allumer d'abord (télécommande), puis relancer"); return 3

    async def faire():
        tv = TV(ip_tv())
        await tv.ouvrir()
        journal(f"demande d'autorisation affichée sur la TV : accepter à la télécommande (attente {attente} s)")
        try:
            return await tv.enregistrer(None, attente=attente)
        finally:
            await tv.fermer()
    try:
        cle = asyncio.run(faire())
    except R.ErreurTV as x:
        journal(f"ÉCHEC : {x}. Relancer : {sys.executable} {os.path.abspath(__file__)} appairer"); return 4
    except Exception as x:  # noqa: BLE001  (connexion coupée, TV éteinte pendant l'attente)
        journal(f"ÉCHEC : connexion perdue ({type(x).__name__}). Relancer TV allumée : {sys.executable} {os.path.abspath(__file__)} appairer"); return 3
    R.ecrire_cle(ip_tv(), cle)
    journal(f"appairage accepté ; clé enregistrée ({CLE}, 600, non affichée)")
    return 0


# ------------------------------------------------------------------ ligne de commande
def main(argv=None):
    ap = argparse.ArgumentParser(prog="tv-lg.py", description="Alimentation du LG OLED77C4 par le réseau")
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("etat"); s.add_argument("--json", action="store_true"); s.add_argument("--reglages-veille", action="store_true")
    s = sp.add_parser("eteindre"); s.add_argument("--forcer", action="store_true"); s.add_argument("--attendre", action="store_true")
    s = sp.add_parser("allumer"); s.add_argument("--attendre", type=int, default=0)
    s.add_argument("--automatique", action="store_true")      # A-16 : appel d'un automatisme (refusé pendant le nettoyage des pixels)
    s = sp.add_parser("volume"); s.add_argument("valeur")
    s = sp.add_parser("muet"); s.add_argument("valeur", choices=("oui", "non"))
    sp.add_parser("hdmi")
    s = sp.add_parser("notifier"); s.add_argument("texte")
    s = sp.add_parser("appairer"); s.add_argument("--attente", type=int, default=120)
    sp.add_parser("essai-complet")
    s = sp.add_parser("programmer"); g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--dans", type=int); g.add_argument("--fin-lecture", action="store_true")
    sp.add_parser("annuler-programme")
    s = sp.add_parser("veille"); g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--simuler", action="store_true"); g.add_argument("--appliquer", action="store_true")
    sp.add_parser("demandes"); sp.add_parser("_eteindre-programme"); sp.add_parser("_eteindre-fin-lecture")
    a = ap.parse_args(argv)
    c = a.cmd
    if c == "etat":
        e = etat(a.reglages_veille)
        if a.json:
            print(json.dumps(e, ensure_ascii=False, indent=1))
        else:
            lib = {"allumee": "allumée", "ecran_coupe": "allumée, écran coupé", "veille": "en veille", "injoignable": "éteinte ou injoignable"}[e["etat"]]
            journal(f"TV {lib} ({e['ip']}) ; appairée : {'oui' if e['appairee'] else 'non'}"
                    + (f" ; entrée {e.get('entree')}" if e.get("entree") else "") + (f" ; état webOS {e.get('power')}" if e.get("power") else ""))
        return code_etat(e)
    if c == "eteindre":
        k, msg, m = eteindre(a.forcer, a.attendre); journal(msg + (f" {m}" if m else "")); return k
    if c == "allumer":
        k, msg, m = allumer(a.attendre, automatique=a.automatique); journal(msg + (f" {m}" if m else "")); return k
    if c == "volume":
        if a.valeur not in ("plus", "moins") and not a.valeur.isdigit():
            journal("volume : plus, moins ou un nombre de 0 à 100"); return 2
        k, msg = simple(lambda tv: _volume(tv, a.valeur), "volume réglé")
    elif c == "muet":
        k, msg = simple(lambda tv: tv.req("audio/setMute", {"mute": a.valeur == "oui"}), "son coupé" if a.valeur == "oui" else "son rétabli")
    elif c == "hdmi":
        k, msg = simple(lambda tv: tv.req("tv/switchInput", {"inputId": ID_BOX}), "entrée HDMI 4 (box)")
    elif c == "notifier":
        k, msg = simple(lambda tv: tv.req("system.notifications/createToast", {"message": a.texte[:200]}), "bulle affichée")
    elif c == "appairer":
        return appairer(a.attente)
    elif c == "essai-complet":
        return essai_complet()
    elif c == "programmer":
        k, msg = programmer(a.dans, a.fin_lecture)
    elif c == "annuler-programme":
        k, msg = annuler_programme()
    elif c == "veille":
        return veille(a.appliquer)
    elif c == "demandes":
        return demandes()
    elif c == "_eteindre-programme":
        return _eteindre_programme()
    else:
        return _eteindre_fin_lecture()
    journal(msg)
    return k


if __name__ == "__main__":
    sys.exit(main())
