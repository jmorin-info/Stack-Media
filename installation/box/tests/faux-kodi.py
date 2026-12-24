#!/usr/bin/env python3
"""FAUX Kodi pour éprouver installer-box.sh (aucun lien avec une vraie box). Usage : faux-kodi.py RACINE PORT_HTTP
Copie étendue de scripts/tests/kodi-faux-hote/faux-kodi.py (non modifié). Imite ce qui compte pour le kit :
 - au démarrage : profil chargé = <lastloaded> de profiles.xml ; base vidéo du profil créée si absente ; lastdate du profil mis à jour ;
   add-ons déposés à la main inconnus de Addons33.db inscrits DÉSACTIVÉS (comme Kodi 19+) ; skin désactivé -> retour à Estuary ;
 - JSON-RPC HTTP avec authentification lue dans le guisettings du profil (serveur web actif seulement si services.webserver=true) ;
 - à l'arrêt (SIGTERM) : guisettings du profil RÉÉCRIT à la façon de Kodi (mise en forme différente, attribut default) ;
 - Files.GetDirectory : joignable seulement si passwords.xml porte le bon identifiant SMB (FAUX_SMB_MDP) pour la source ;
 - VideoLibrary.Scan : les films et séries « apparaissent » (FAUX_FILMS / FAUX_SERIES)."""
import base64, json, os, signal, sqlite3, sys, threading, time, xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

RAC, PH = sys.argv[1], int(sys.argv[2])
UD = RAC + "/storage/.kodi/userdata"
AD = RAC + "/storage/.kodi/addons"
SYS = RAC + "/usr/share/kodi/addons"
SMB_MDP = os.environ.get("FAUX_SMB_MDP", "FauxSamba456")
LECTURE = RAC + "/run/lecture-en-cours"


def profils():
    f = UD + "/profiles.xml"
    if not os.path.isfile(f):
        return 0, [{"id": 0, "name": "Master user", "dir": ""}]
    r = ET.parse(f).getroot()
    out = []
    for p in r.findall("profile"):
        d = (p.findtext("directory") or "").replace("special://masterprofile/", "")
        out.append({"id": int(p.findtext("id") or 0), "name": p.findtext("name"), "dir": d})
    return int(r.findtext("lastloaded") or 0), out


DERNIER, PROFILS = profils()
COURANT = next((p for p in PROFILS if p["id"] == DERNIER), PROFILS[0])
PROF = (UD + "/" + COURANT["dir"]).rstrip("/")
GUI = PROF + "/guisettings.xml"
os.makedirs(PROF, exist_ok=True)

# profiles.xml : Kodi y note la date du dernier chargement (valeur fixe ici pour des comparaisons stables)
if os.path.isfile(UD + "/profiles.xml"):
    r = ET.parse(UD + "/profiles.xml").getroot()
    for p in r.findall("profile"):
        if int(p.findtext("id") or 0) == DERNIER:
            ld = p.find("lastdate")
            if ld is None:
                ld = ET.SubElement(p, "lastdate")
            ld.text = "01/01/2027 - 00:00"
    ET.ElementTree(r).write(UD + "/profiles.xml", encoding="utf-8")

# base vidéo du profil (Kodi la crée au premier chargement du profil)
os.makedirs(PROF + "/Database", exist_ok=True)
MV = PROF + "/Database/MyVideos131.db"
if not os.path.lexists(MV):
    c = sqlite3.connect(MV)
    c.execute("CREATE TABLE path (idPath integer primary key, strPath text, strContent text, strScraper text, strHash text, scanRecursive integer, "
              "useFolderNames bool, strSettings text, noUpdate bool, exclude bool, allAudio bool, dateAdded text, idParentPath integer)")
    c.commit(); c.close()

# add-ons : ceux déposés à la main et inconnus de la base sont inscrits désactivés (comportement de Kodi 19 et plus)
DBA = UD + "/Database/Addons33.db"
def db():
    return sqlite3.connect(DBA, timeout=10)
with db() as c:
    for a in sorted(os.listdir(AD)) if os.path.isdir(AD) else []:
        if os.path.isfile(os.path.join(AD, a, "addon.xml")) and not c.execute("SELECT 1 FROM installed WHERE addonID=?", (a,)).fetchone():
            c.execute("INSERT INTO installed (addonID, enabled, installDate, origin, disabledReason) VALUES (?,0,'2027-01-01','',0)", (a,))

VAL = {}
if os.path.isfile(GUI):
    for st in ET.parse(GUI).getroot().iter("setting"):
        VAL[st.get("id")] = st.text or ""
def actif(a):
    if os.path.isfile(os.path.join(SYS, a, "addon.xml")):
        return True
    with db() as c:
        r = c.execute("SELECT enabled FROM installed WHERE addonID=?", (a,)).fetchone()
    return bool(r and r[0]) and os.path.isfile(os.path.join(AD, a, "addon.xml"))
skin = VAL.get("lookandfeel.skin", "skin.estuary")
if skin != "skin.estuary" and not actif(skin):
    VAL["lookandfeel.skin"] = "skin.estuary"     # Kodi retombe sur Estuary si le skin choisi est absent ou désactivé
SCAN = {"fait": False}


def sauver(*_):
    """Réécriture « à la Kodi » : déclaration XML, ordre trié, valeurs par défaut marquées."""
    with open(GUI, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<settings version="2">\n')
        for k in sorted(VAL):
            v = VAL[k].replace("&", "&amp;").replace("<", "&lt;")
            d = ' default="true"' if k == "screensaver.time" and v == "3" else ""
            f.write('  <setting id="%s"%s>%s</setting>\n' % (k, d, v))
        f.write("</settings>\n")
    os._exit(0)
signal.signal(signal.SIGTERM, sauver)


def total(env):
    return int(os.environ.get(env, "0")) if SCAN["fait"] else 0


def traiter(req):
    m, p, i = req.get("method"), req.get("params") or {}, req.get("id")
    ok = lambda r: {"jsonrpc": "2.0", "id": i, "result": r}
    err = lambda msg: {"jsonrpc": "2.0", "id": i, "error": {"code": -32602, "message": msg}}
    if m == "JSONRPC.Ping": return ok("pong")
    if m == "Player.GetActivePlayers": return ok([{"playerid": 1, "type": "video"}] if os.path.exists(LECTURE) else [])
    if m == "Profiles.GetCurrentProfile": return ok({"label": COURANT["name"]})
    if m == "Profiles.GetProfiles": return ok({"profiles": [{"label": x["name"]} for x in PROFILS], "limits": {"total": len(PROFILS)}})
    if m == "Settings.GetSettingValue":
        return ok({"value": VAL.get(p.get("setting"), "")})
    if m == "Addons.GetAddons":
        ids = sorted(set(os.listdir(AD) if os.path.isdir(AD) else []) | set(os.listdir(SYS) if os.path.isdir(SYS) else []))
        return ok({"addons": [{"addonid": a, "enabled": actif(a), "broken": False} for a in ids]})
    if m == "Addons.GetAddonDetails":
        a = p.get("addonid")
        if not (os.path.isdir(os.path.join(AD, a)) or os.path.isdir(os.path.join(SYS, a))):
            return err("Invalid params.")
        return ok({"addon": {"addonid": a, "enabled": actif(a)}})
    if m == "Addons.SetAddonEnabled":
        with db() as c:
            c.execute("UPDATE installed SET enabled=? WHERE addonID=?", (1 if p.get("enabled") else 0, p.get("addonid")))
        return ok("OK")
    if m == "Addons.ExecuteAddon": return ok("OK")
    if m == "Files.GetSources":
        f = PROF + "/sources.xml"
        if not os.path.isfile(f):
            return ok({"sources": []})
        r = ET.parse(f).getroot().find("video")
        return ok({"sources": [{"label": s.findtext("name"), "file": s.findtext("path")} for s in r.findall("source")]})
    if m == "Files.GetDirectory":
        d = p.get("directory", "")
        f = PROF + "/passwords.xml"
        if os.path.isfile(f):
            for x in ET.parse(f).getroot().findall("path"):
                frm, to = x.findtext("from") or "", x.findtext("to") or ""
                if d.startswith(frm.rstrip("/") + "/") and ":%s@" % SMB_MDP in unquote(to):
                    return ok({"files": [{"file": d + "Un film (2020)/", "filetype": "directory"}]})
        return err("Permission denied")
    if m == "VideoLibrary.Scan":
        SCAN["fait"] = True
        return ok("OK")
    if m == "VideoLibrary.GetMovies": return ok({"limits": {"total": total("FAUX_FILMS")}})
    if m == "VideoLibrary.GetTVShows": return ok({"limits": {"total": total("FAUX_SERIES")}})
    return err("Method not found.")


class Http(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        if VAL.get("services.webserver") != "true":
            self.send_response(503); self.end_headers(); return
        att = "Basic " + base64.b64encode(("%s:%s" % (VAL.get("services.webserverusername", "kodi"), VAL.get("services.webserverpassword", ""))).encode()).decode()
        if self.path != "/jsonrpc" or self.headers.get("Authorization") != att:
            self.send_response(401); self.end_headers(); return
        rep = json.dumps(traiter(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(rep))); self.end_headers()
        self.wfile.write(rep)


ThreadingHTTPServer.allow_reuse_address = True
srv = ThreadingHTTPServer(("127.0.0.1", PH), Http)
threading.Thread(target=srv.serve_forever, daemon=True).start()
while True:
    time.sleep(3600)
