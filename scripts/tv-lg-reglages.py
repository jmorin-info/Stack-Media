#!/srv/media-stack/outils/venv-tv-lg/bin/python
# -*- coding: utf-8 -*-
"""Pilotage réseau des réglages du téléviseur LG OLED77C4 (entrée HDMI 4, box AM6B+).

Chantier 19/12/2026, suites de plan/am6b/AUDIT-VIDEO-LG-C4-20261219.md (§ 2c).

Modes (un seul à la fois) :
  --appairer   demande d'appairage (message « Accepter » sur la TV, attente --attente s, 180 par défaut)
  --relever    lit tout ce que l'API laisse lire et l'écrit dans la sauvegarde (aucune écriture TV)
  --simuler    relève puis affiche ce que --appliquer changerait (aucune écriture TV)
  --appliquer  relève (sauvegarde « avant »), écrit, relit et prouve (avant -> après)
  --retour F   remet les valeurs du relevé F (fichier JSON écrit par --relever/--appliquer)
  --lecture-coordonnee  (avec --appliquer/--retour) autorise l'écriture pendant la lecture de test
               lancée exprès par l'agent de la box : seul moyen d'avoir un signal HDR10 ou DV

Garde-fous (codés, pas seulement documentés) :
  - aucune écriture si l'entrée active n'est pas HDMI 4, si l'écran n'est pas allumé
    ou si une lecture est en cours sur la box (Kodi Player.GetActivePlayers, lecture seule) ;
  - jamais de changement d'entrée, d'alimentation, de volume, ni de commande CEC ;
  - liste BLANCHE de clés écrites ; jamais : luminosité OLED, contraste, luminosité, gamma,
    balance des blancs, 2/20 points, gestion des couleurs, étalonnage, menu de service ;
  - les réglages d'image ne sont écrits que pour le type de signal reçu à l'instant
    (SDR, HDR10, Dolby Vision), déduit de la famille du mode d'image courant ;
  - la clé d'appairage est lue/écrite dans secrets/tv-lg-c4.json (600), jamais affichée.

Lancement : /srv/media-stack/outils/venv-tv-lg/bin/python /srv/media-stack/scripts/tv-lg-reglages.py --relever
"""
import argparse
import asyncio
import datetime as dt
import json
import os
import ssl
import sys
import time
import urllib.request
import base64

import websockets

BASE = "/srv/media-stack"
CLE = f"{BASE}/secrets/tv-lg-c4.json"
MANIFESTE = f"{BASE}/scripts/tv-lg-manifest-comp.json"
APPS_ENV = f"{BASE}/secrets/apps.env"
SAUV_DEFAUT = f"{BASE}/sauvegardes/tv-lg-{dt.date.today():%Y%m%d}"
IP_DEFAUT = os.environ.get("TV_LG_IP", "10.0.0.30")
KODI = os.environ.get("KIT_KODI_HOTE", "10.0.0.20") + ":" + os.environ.get("KIT_KODI_PORT", "8080")
APP_HDMI4 = "com.webos.app.hdmi4"

# --- Lecture : clés que l'API publique webOS déclare lisibles (doc bscpylgtv G4, webOS 24) ---
LECT_PUBLIQUE = {
    "picture": [
        "pictureMode", "backlight", "brightness", "contrast", "color", "tint", "sharpness",
        "energySaving", "dynamicContrast", "peakBrightness", "gamma", "blackLevel", "motionEyeCare",
        "colorGamut", "hdrDynamicToneMapping", "realCinema", "truMotionMode", "adjustingLuminance",
        "colorTemperature", "whiteBalancePoint", "superResolution", "noiseReduction",
        "mpegNoiseReduction", "smoothGradation", "dynamicColor", "whiteBalanceMethod",
        "whiteBalanceIre10pt", "whiteBalanceIre", "whiteBalanceRedOffset", "whiteBalanceRedGain",
        "whiteBalanceRed10pt", "whiteBalanceRed", "adjustingLuminance10pt", "whiteBalanceGreenOffset",
        "whiteBalanceGreenGain", "whiteBalanceGreen10pt", "whiteBalanceGreen", "whiteBalanceBlueOffset",
        "whiteBalanceBlueGain", "whiteBalanceBlue10pt", "whiteBalanceBlue", "colorManagementColorSystem",
        "whiteBalanceLuminance",
    ],
    "aspectRatio": ["arcPerApp", "justScan"],
    "other": ["uhdDeepColorHDMI1", "uhdDeepColorHDMI2", "uhdDeepColorHDMI3", "uhdDeepColorHDMI4", "simplinkEnable"],
    "sound": ["eArcSupport", "soundOutput", "soundOutputDigital", "soundMode", "avSync", "avSyncBypassInput"],
}
# Clés hors API publique : tentative de lecture clé par clé (souvent refusée), écriture jamais tentée
LECT_HORS_PUBLIQUE = {
    "picture": ["ambientLightCompensation", "dolbyPrecisionDetail", "truMotionJudder", "truMotionBlur",
                "aspectRatio", "motionProOLED", "filmMakerMode", "eyeComfortMode", "localDimming"],
    "aiPicture": ["ai_Picture", "ai_Brightness", "ai_Genre"],
    "other": ["gameOptimizationHDMI4", "enableALLM", "qmsVrr", "freesyncOLEDHDMI4", "gameMode",
              "uhdDeepColorAutoStatusHDMI4", "hdmiPcMode", "eotfHDMI4", "blackStabilizer"],
}

# --- Écriture : liste blanche ---
MODE_CIBLE = {"sdr": "filmMaker", "hdr10": "hdrFilmMaker", "dv": "dolbyHdrCinema"}
IMAGE_PAR_MODE = {  # écrit dans le mode courant (donc pour le signal courant, sur l'entrée courante)
    "truMotionMode": "off",
    "superResolution": "off",
    "noiseReduction": "off",
    "mpegNoiseReduction": "off",
    "dynamicContrast": "off",
    "energySaving": "off",
    "blackLevel": "auto",
}
INDEPENDANT_SIGNAL = {  # entrée HDMI 4 ou global
    "aspectRatio": {"arcPerApp": "original", "justScan": "on"},
    "other": {"uhdDeepColorHDMI4": "4k"},
    "sound": {"eArcSupport": "on", "soundOutputDigital": "passThrough"},
}
INTERDITES = {"backlight", "brightness", "contrast", "gamma", "colorTemperature", "peakBrightness",
              "adjustingLuminance", "adjustingLuminance10pt", "whiteBalanceLuminance"}
assert not (set(IMAGE_PAR_MODE) & INTERDITES)
assert not any(k.startswith(("whiteBalance", "colorManagement")) for k in IMAGE_PAR_MODE)

# Ce que l'API publique ne permet pas d'écrire : reste à faire à la télécommande (chemin webOS)
# Constat du 19/12/2026 (webOS 26, release 11.2.0, OLED77C44LA) : l'API publique LIT mais REFUSE toute écriture
# (setSystemSettings -> « 401 insufficient permissions », manifeste non signé seul accepté). La voie « luna par alerte »
# n'est pas utilisée (non autorisée sur la station). --appliquer s'arrête donc au premier refus, sans effet.
MANUEL = [
    ("Format d'image = Original et Juste balayage = Activé (HDMI 4) : NON LISIBLE, indispensable",
     "pendant l'affichage de HDMI 4 : Paramètres > Tous les paramètres > Image > Paramètres du format d'image"),
    ("TruMotion = Désactivé (vérifier en Filmmaker SDR, HDR10 et DV) : non lisible",
     "Paramètres > Tous les paramètres > Image > Paramètres avancés > Clarté de l'image > TruMotion"),
    ("HDMI Ultra HD Deep Colour HDMI 4 = 4K : l'API lit « off » sur les 4 entrées, ce que l'EDID contredit (à vérifier)",
     "Paramètres > Tous les paramètres > Général > Appareils > Paramètres HDMI > HDMI Ultra HD Deep Colour"),
    ("Réponse de jeu instantanée (ALLM) HDMI 4 = Désactivé",
     "Paramètres > Tous les paramètres > Général > Appareils > Paramètres HDMI > Réponse de jeu instantanée"),
    ("VRR et G-Sync / FreeSync Premium = Désactivé",
     "Paramètres > Tous les paramètres > Général > Appareils > Paramètres HDMI (ou Image > Optimiseur de jeu)"),
    ("QMS (Quick Media Switching) = Désactivé",
     "Paramètres > Tous les paramètres > Général > Appareils > Paramètres HDMI > QMS"),
    ("AI Picture Pro, Luminosité AI, Genre AI = Désactivé",
     "Paramètres > Tous les paramètres > Image > Paramètres de l'image AI (ou Général > Service AI)"),
    ("Dolby Vision IQ / Détail de précision / Compensation lumière ambiante = Désactivé (pendant un film DV)",
     "Paramètres > Tous les paramètres > Image > Paramètres avancés > Luminosité"),
]


def journal(msg):
    print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


# ------------------------------------------------------------------ client webOS minimal
class ErreurTV(Exception):
    pass


class TV:
    def __init__(self, ip):
        self.ip, self.ws, self.n, self.hello = ip, None, 0, {}
        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE

    async def ouvrir(self):
        self.ws = await websockets.connect(f"wss://{self.ip}:3001", ssl=self.ctx, open_timeout=5,
                                           ping_interval=None, max_size=8 * 2**20)
        await self.ws.send(json.dumps({"id": "hello", "type": "hello", "payload": {}}))
        r = json.loads(await asyncio.wait_for(self.ws.recv(), 5))
        if r.get("type") != "hello" or r["payload"].get("deviceType") != "tv":
            raise ErreurTV(f"réponse hello inattendue : {r.get('type')}")
        self.hello = r["payload"]

    async def enregistrer(self, cle=None, attente=20):
        with open(MANIFESTE, encoding="utf-8") as f:
            manifeste = json.load(f)
        p = {"forcePairing": False, "pairingType": "PROMPT", "manifest": manifeste}
        if cle:
            p["client-key"] = cle
        await self.ws.send(json.dumps({"type": "register", "id": "register_0", "payload": p}))
        fin = time.time() + attente
        while time.time() < fin:
            try:
                m = json.loads(await asyncio.wait_for(self.ws.recv(), max(1, fin - time.time())))
            except asyncio.TimeoutError:
                break
            t = m.get("type")
            if t == "registered":
                return m["payload"]["client-key"]
            if t == "error":
                raise ErreurTV(f"appairage refusé par la TV : {m.get('error')}")
            if t == "response" and m.get("payload", {}).get("pairingType") == "PROMPT":
                journal("demande d'appairage affichée sur la TV : appuyer sur « Accepter » à la télécommande")
        raise ErreurTV(f"pas d'acceptation dans le délai ({attente} s)")

    async def req(self, uri, payload=None):
        self.n += 1
        i = f"r{self.n}"
        await self.ws.send(json.dumps({"id": i, "type": "request", "uri": f"ssap://{uri}", "payload": payload or {}}))
        while True:
            m = json.loads(await asyncio.wait_for(self.ws.recv(), 10))
            if m.get("id") != i:
                continue
            if m.get("type") == "error" or m.get("payload", {}).get("returnValue") is False:
                raise ErreurTV(m.get("error") or m.get("payload", {}).get("errorText") or "erreur")
            return m.get("payload", {})

    async def fermer(self):
        if self.ws:
            await self.ws.close()


def lire_cle():
    try:
        with open(CLE, encoding="utf-8") as f:
            return json.load(f).get("client_key")
    except FileNotFoundError:
        return None


def ecrire_cle(ip, cle):
    os.umask(0o077)
    tmp = CLE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"ip": ip, "client_key": cle, "date": dt.datetime.now().isoformat(timespec="seconds")}, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CLE)


async def connecter(ip):
    cle = lire_cle()
    if not cle:
        raise ErreurTV(f"pas de clé d'appairage ({CLE}) : lancer d'abord --appairer")
    tv = TV(ip)
    await tv.ouvrir()
    await tv.enregistrer(cle, attente=10)
    return tv


# ------------------------------------------------------------------ Kodi (lecture seule)
def kodi_lecture_en_cours():
    """Renvoie (bool|None, détail). None = état inconnu (on refuse alors d'écrire)."""
    env = {}
    try:
        with open(APPS_ENV, encoding="utf-8") as f:
            for ligne in f:
                if "=" in ligne and not ligne.lstrip().startswith("#"):
                    k, v = ligne.rstrip("\n").split("=", 1)
                    env[k.strip()] = v.strip().strip('"').strip("'")
        auth = base64.b64encode(f"{env['KODI_WEB_USER']}:{env['KODI_WEB_PASSWORD']}".encode()).decode()
        r = urllib.request.Request(f"http://{KODI}/jsonrpc", method="POST",
                                   data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "Player.GetActivePlayers"}).encode(),
                                   headers={"Content-Type": "application/json", "Authorization": f"Basic {auth}"})
        with urllib.request.urlopen(r, timeout=5) as rep:
            res = json.load(rep).get("result")
        return bool(res), json.dumps(res)
    except Exception as e:  # noqa: BLE001
        return None, f"box injoignable ou erreur : {type(e).__name__}"


# ------------------------------------------------------------------ relevé
def famille_signal(mode):
    if not isinstance(mode, str):
        return "inconnu"
    if mode.startswith("dolbyHdr"):
        return "dv"
    if mode.startswith("technicolor"):
        return "autre"
    if mode.startswith("hdr"):
        return "hdr10"  # HDR10 ou HLG : webOS utilise la même famille de modes
    return "sdr"


async def lire_cat(tv, cat, cles):
    """Lit une catégorie ; en cas de refus global, retombe clé par clé. Renvoie (valeurs, refus)."""
    vals, refus = {}, {}
    try:
        r = await tv.req("settings/getSystemSettings", {"category": cat, "keys": cles})
        vals.update(r.get("settings", {}))
        manquantes = [k for k in cles if k not in vals]
    except ErreurTV:
        manquantes = list(cles)
    for k in manquantes:
        try:
            r = await tv.req("settings/getSystemSettings", {"category": cat, "keys": [k]})
            if k in r.get("settings", {}):
                vals[k] = r["settings"][k]
            else:
                refus[k] = "absente de la réponse"
        except ErreurTV as e:
            refus[k] = str(e)
    return vals, refus


async def relever(tv):
    etat = {"date": dt.datetime.now().isoformat(timespec="seconds"), "ip": tv.ip,
            "tv": {k: tv.hello.get(k) for k in ("deviceOS", "deviceOSVersion", "deviceOSReleaseVersion", "deviceUUID")},
            "lisible": {}, "non_lisible": {}}
    for nom, uri in (("power", "com.webos.service.tvpower/power/getPowerState"),
                     ("app", "com.webos.applicationManager/getForegroundAppInfo"),
                     ("son_sortie", "com.webos.service.apiadapter/audio/getSoundOutput"),
                     ("systeme", "system/getSystemInfo"),
                     ("logiciel", "com.webos.service.update/getCurrentSWInformation"),
                     ("entrees", "tv/getExternalInputList")):
        try:
            p = await tv.req(uri)
            p.pop("returnValue", None)
            etat[nom] = p
        except ErreurTV as e:
            etat[nom] = {"erreur": str(e)}
    for groupe in (LECT_PUBLIQUE, LECT_HORS_PUBLIQUE):
        for cat, cles in groupe.items():
            v, r = await lire_cat(tv, cat, cles)
            etat["lisible"].setdefault(cat, {}).update(v)
            if r:
                etat["non_lisible"].setdefault(cat, {}).update(r)
    mode = etat["lisible"].get("picture", {}).get("pictureMode")
    etat["mode_image"] = mode
    etat["signal"] = famille_signal(mode)
    etat["entree_active"] = etat.get("app", {}).get("appId")
    return etat


def sauver(etat, dossier, prefixe):
    os.makedirs(dossier, mode=0o700, exist_ok=True)
    chemin = f"{dossier}/{prefixe}-{dt.datetime.now():%Y%m%d-%H%M%S}.json"
    os.umask(0o077)
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(etat, f, ensure_ascii=False, indent=2, sort_keys=True)
    initial = f"{dossier}/etat-initial.json"
    if not os.path.exists(initial):  # premier relevé : référence de retour arrière, jamais réécrite
        with open(initial, "w", encoding="utf-8") as f:
            json.dump(etat, f, ensure_ascii=False, indent=2, sort_keys=True)
    return chemin


def resume(etat):
    pic = etat["lisible"].get("picture", {})
    journal(f"TV webOS {etat['tv'].get('deviceOSReleaseVersion')} ; écran : {etat.get('power', {}).get('state')} ; "
            f"entrée active : {etat['entree_active']} ; mode d'image : {etat['mode_image']} (signal {etat['signal']})")
    for cat, cles in (("aspectRatio", ["arcPerApp", "justScan"]), ("other", ["uhdDeepColorHDMI4"]),
                      ("sound", ["eArcSupport", "soundOutputDigital", "soundOutput"])):
        journal(f"  {cat} : " + ", ".join(f"{k}={etat['lisible'].get(cat, {}).get(k, '?')}" for k in cles))
    journal("  image : " + ", ".join(f"{k}={pic.get(k, '?')}" for k in IMAGE_PAR_MODE))
    nl = {c: sorted(v) for c, v in etat["non_lisible"].items()}
    if nl:
        journal(f"  non lisibles par l'API : {json.dumps(nl, ensure_ascii=False)}")


# ------------------------------------------------------------------ plan d'écriture
def valeur_blacklevel(actuel, cible):
    if isinstance(actuel, dict):  # ancien format (par norme) : HDMI = clé « unknown »
        nv = dict(actuel)
        nv["unknown"] = cible
        return nv
    return cible


def plan(etat):
    """Liste de (catégorie, clé, avant, cible) pour le contexte courant."""
    p = []
    for cat, kv in INDEPENDANT_SIGNAL.items():
        for k, cible in kv.items():
            avant = etat["lisible"].get(cat, {}).get(k)
            if avant != cible:
                p.append((cat, k, avant, cible))
    sig = etat["signal"]
    if sig in MODE_CIBLE:
        avant = etat["mode_image"]
        if avant != MODE_CIBLE[sig]:
            p.append(("picture", "pictureMode", avant, MODE_CIBLE[sig]))
        pic = etat["lisible"].get("picture", {})
        for k, cible in IMAGE_PAR_MODE.items():
            avant = pic.get(k)
            c = valeur_blacklevel(avant, cible) if k == "blackLevel" else cible
            # après un changement de mode, les valeurs relues avant ne valent plus : on écrit quand même
            if avant != c or avant is None:
                p.append(("picture", k, avant, c))
    return p


async def ecrire(tv, cat, kv, current_app=None):
    payload = {"category": cat, "settings": kv}
    if current_app is not None:
        payload["current_app"] = current_app
    return await tv.req("settings/setSystemSettings", payload)


def preconditions(etat, lecture_coordonnee=False):
    ko = []
    if etat["entree_active"] != APP_HDMI4:
        ko.append(f"entrée active = {etat['entree_active']} (attendu {APP_HDMI4}) ; je ne change pas d'entrée")
    if etat.get("power", {}).get("state") not in ("Active", None):
        ko.append(f"écran pas allumé (état {etat.get('power', {}).get('state')})")
    lecture, detail = kodi_lecture_en_cours()
    if lecture is None:
        ko.append(f"état de lecture de la box inconnu ({detail}) : par prudence, pas d'écriture")
    elif lecture and lecture_coordonnee:
        journal(f"lecture en cours sur la box ({detail}) : acceptée car --lecture-coordonnee (fenêtre validée)")
    elif lecture:
        ko.append(f"lecture en cours sur la box ({detail}) : relevé seulement, relancer après la fin "
                  f"(ou --lecture-coordonnee si la lecture est la lecture de test coordonnée)")
    return ko


async def appliquer_plan(tv, p, etat):
    """Écrit dans l'ordre : indépendant du signal, puis mode d'image, puis réglages du mode."""
    faits, echecs = [], []
    par_cat = {}
    for cat, k, _a, c in p:
        if cat != "picture":
            par_cat.setdefault(cat, {})[k] = c
    for cat, kv in par_cat.items():
        try:
            await ecrire(tv, cat, kv)
            faits.append((cat, kv))
        except ErreurTV as e:
            echecs.append((cat, kv, str(e)))
            if "401" in str(e) or "permission" in str(e).lower():
                journal("écriture refusée par la TV (webOS 26 sans manifeste signé) : rien n'est modifié, "
                        "faire les réglages à la télécommande (voir --simuler)")
                return faits, echecs  # droit d'écriture refusé : inutile d'insister
    # justScan/arcPerApp : certains firmwares exigent current_app ; on vérifie et on retente une fois
    if "aspectRatio" in par_cat:
        v, _ = await lire_cat(tv, "aspectRatio", list(par_cat["aspectRatio"]))
        if any(v.get(k) != c for k, c in par_cat["aspectRatio"].items()):
            try:
                await ecrire(tv, "aspectRatio", par_cat["aspectRatio"], current_app=True)
                faits.append(("aspectRatio(current_app)", par_cat["aspectRatio"]))
            except ErreurTV as e:
                echecs.append(("aspectRatio(current_app)", par_cat["aspectRatio"], str(e)))
    image = {k: c for cat, k, _a, c in p if cat == "picture"}
    if "pictureMode" in image:
        mode = image.pop("pictureMode")
        try:
            await ecrire(tv, "picture", {"pictureMode": mode})
            faits.append(("picture", {"pictureMode": mode}))
            await asyncio.sleep(3)
            v, _ = await lire_cat(tv, "picture", ["pictureMode"])
            if famille_signal(v.get("pictureMode")) != etat["signal"]:
                echecs.append(("picture", {"pictureMode": mode}, "le type de signal a changé entre-temps : arrêt"))
                return faits, echecs
            # relire les réglages du nouveau mode et ne réécrire que l'écart
            pic, _ = await lire_cat(tv, "picture", list(IMAGE_PAR_MODE))
            image = {k: (valeur_blacklevel(pic.get(k), c) if k == "blackLevel" else c)
                     for k, c in IMAGE_PAR_MODE.items()
                     if pic.get(k) != (valeur_blacklevel(pic.get(k), c) if k == "blackLevel" else c)}
        except ErreurTV as e:
            echecs.append(("picture", {"pictureMode": mode}, str(e)))
            return faits, echecs
    for k, c in image.items():  # une clé à la fois : un refus n'empêche pas les autres
        try:
            await ecrire(tv, "picture", {k: c})
            faits.append(("picture", {k: c}))
        except ErreurTV as e:
            echecs.append(("picture", {k: c}, str(e)))
    return faits, echecs


def tableau(avant, apres):
    lignes = ["| Catégorie | Clé | Avant | Après |", "|---|---|---|---|"]
    cles = [(c, k) for c, kv in INDEPENDANT_SIGNAL.items() for k in kv]
    cles += [("picture", "pictureMode")] + [("picture", k) for k in IMAGE_PAR_MODE]
    for c, k in cles:
        a = avant["lisible"].get(c, {}).get(k, "non lisible")
        b = apres["lisible"].get(c, {}).get(k, "non lisible")
        marque = " (modifié)" if a != b else ""
        lignes.append(f"| {c} | {k} | {json.dumps(a, ensure_ascii=False)} | {json.dumps(b, ensure_ascii=False)}{marque} |")
    return "\n".join(lignes)


# ------------------------------------------------------------------ modes
async def m_appairer(a):
    if lire_cle():
        journal(f"une clé existe déjà ({CLE}) ; supprimer ce fichier pour réappairer")
        return 0
    tv = TV(a.ip)
    await tv.ouvrir()
    journal(f"TV jointe : webOS release {tv.hello.get('deviceOSReleaseVersion')} ; envoi de la demande d'appairage "
            f"(attente {a.attente} s)")
    try:
        cle = await tv.enregistrer(None, attente=a.attente)
    except ErreurTV as e:
        journal(f"ÉCHEC : {e}")
        journal("=> jmorin doit appuyer sur « Accepter » sur la TV pendant l'attente, puis relancer --appairer")
        return 2
    finally:
        await tv.fermer()
    ecrire_cle(a.ip, cle)
    journal(f"appairage accepté ; clé enregistrée dans {CLE} (600), non affichée")
    return 0


async def m_relever(a, sauver_fichier=True):
    tv = await connecter(a.ip)
    try:
        etat = await relever(tv)
    finally:
        await tv.fermer()
    resume(etat)
    if sauver_fichier:
        journal(f"relevé écrit : {sauver(etat, a.dossier, 'releve')}")
    return etat


async def m_simuler(a):
    etat = await m_relever(a, sauver_fichier=False)
    for ligne in preconditions(etat):
        journal(f"PRÉCONDITION NON REMPLIE : {ligne}")
    p = plan(etat)
    if etat["signal"] not in MODE_CIBLE:
        journal(f"signal « {etat['signal']} » : aucun réglage d'image prévu pour ce type")
    journal(f"{len(p)} écriture(s) prévue(s) (rien n'est écrit) :")
    for cat, k, av, c in p:
        journal(f"  {cat}.{k} : {json.dumps(av, ensure_ascii=False)} -> {json.dumps(c, ensure_ascii=False)}")
    journal("hors API (à la télécommande) :")
    for quoi, chemin in MANUEL:
        journal(f"  - {quoi} : {chemin}")
    return 0


async def m_appliquer(a):
    tv = await connecter(a.ip)
    try:
        avant = await relever(tv)
        f_avant = sauver(avant, a.dossier, f"avant-{avant['signal']}")
        resume(avant)
        journal(f"sauvegarde « avant » : {f_avant}")
        ko = preconditions(avant, a.lecture_coordonnee)
        if ko:
            for ligne in ko:
                journal(f"ARRÊT : {ligne}")
            return 3
        p = plan(avant)
        if not p:
            journal("rien à changer pour ce contexte")
            return 0
        faits, echecs = await appliquer_plan(tv, p, avant)
        await asyncio.sleep(2)
        apres = await relever(tv)
        f_apres = sauver(apres, a.dossier, f"apres-{avant['signal']}")
    finally:
        await tv.fermer()
    journal(f"relecture : {f_apres}")
    print(tableau(avant, apres))
    for cat, kv, err in echecs:
        journal(f"REFUSÉ : {cat} {json.dumps(kv, ensure_ascii=False)} : {err}")
    journal(f"retour arrière : {sys.argv[0]} --retour {f_avant}")
    return 0 if not echecs else 4


async def m_retour(a):
    with open(a.retour, encoding="utf-8") as f:
        ref = json.load(f)
    tv = await connecter(a.ip)
    try:
        cour = await relever(tv)
        sauver(cour, a.dossier, "avant-retour")
        ko = preconditions(cour, a.lecture_coordonnee)
        if ko:
            for ligne in ko:
                journal(f"ARRÊT : {ligne}")
            return 3
        p = []
        for cat, kv in INDEPENDANT_SIGNAL.items():
            for k in kv:
                if k in ref["lisible"].get(cat, {}) and ref["lisible"][cat][k] != cour["lisible"].get(cat, {}).get(k):
                    p.append((cat, k, cour["lisible"].get(cat, {}).get(k), ref["lisible"][cat][k]))
        if ref["signal"] == cour["signal"]:
            rp = ref["lisible"].get("picture", {})
            if rp.get("pictureMode") and rp["pictureMode"] != cour["mode_image"]:
                p.append(("picture", "pictureMode", cour["mode_image"], rp["pictureMode"]))
        else:
            journal(f"signal courant {cour['signal']} ≠ signal du relevé {ref['signal']} : "
                    f"réglages d'image non restaurés (relancer pendant un contenu {ref['signal']})")
        faits, echecs = await appliquer_plan(tv, p, cour) if p else ([], [])
        # réglages du mode restauré : valeurs du relevé
        if ref["signal"] == cour["signal"] and not echecs:
            rp = ref["lisible"].get("picture", {})
            for k in IMAGE_PAR_MODE:
                if k in rp:
                    try:
                        await ecrire(tv, "picture", {k: rp[k]})
                    except ErreurTV as e:
                        echecs.append(("picture", {k: rp[k]}, str(e)))
        apres = await relever(tv)
        sauver(apres, a.dossier, "apres-retour")
    finally:
        await tv.fermer()
    print(tableau(cour, apres))
    for cat, kv, err in echecs:
        journal(f"REFUSÉ : {cat} {json.dumps(kv, ensure_ascii=False)} : {err}")
    return 0 if not echecs else 4


def main():
    ap = argparse.ArgumentParser(description="Réglages réseau du LG OLED77C4 (HDMI 4)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--appairer", action="store_true")
    g.add_argument("--relever", action="store_true")
    g.add_argument("--simuler", action="store_true")
    g.add_argument("--appliquer", action="store_true")
    g.add_argument("--retour", metavar="RELEVE_JSON")
    ap.add_argument("--ip", default=IP_DEFAUT)
    ap.add_argument("--dossier", default=SAUV_DEFAUT, help="dossier des relevés (retour arrière)")
    ap.add_argument("--lecture-coordonnee", action="store_true",
                    help="autorise l'écriture pendant une lecture LANCÉE EXPRÈS par l'agent de la box (fenêtre validée)")
    ap.add_argument("--attente", type=int, default=180, help="attente de l'acceptation (s)")
    a = ap.parse_args()
    f = (m_appairer if a.appairer else m_relever if a.relever else m_simuler if a.simuler
         else m_appliquer if a.appliquer else m_retour)
    try:
        r = asyncio.run(f(a))
    except ErreurTV as e:
        journal(f"ÉCHEC : {e}")
        return 2
    except (OSError, asyncio.TimeoutError) as e:
        journal(f"TV injoignable ({a.ip}) : {type(e).__name__} {e}")
        return 2
    return r if isinstance(r, int) else 0


if __name__ == "__main__":
    sys.exit(main())
