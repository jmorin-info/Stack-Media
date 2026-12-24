#!/usr/bin/env python3
"""FAUX Kodi pour tester le kit (aucun lien avec la box). Usage : faux-kodi.py RACINE_FAUSSE PORT_HTTP PORT_TCP
Lit/écrit les réglages dans le guisettings.xml du profil home comme Kodi (lecture au démarrage, écriture à l'arrêt)."""
import base64, json, os, signal, socketserver, sys, threading, xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
RAC, PH, PT = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
PROF = f"{RAC}/storage/.kodi/userdata/profiles/home"
GUI = PROF + "/guisettings.xml"
DEF = {  # id: (défaut, options)
 "services.webserver": (False, None), "services.webserverport": (8080, None), "services.webserverusername": ("kodi", None),
 "services.webserverpassword": ("", None), "services.esenabled": (True, None),
 "filecache.memorysize": (256, None),
 "filecache.readfactor": (400, [("Adaptatif", 0), ("1x", 100), ("4x", 400), ("10x", 1000)]),
 "smb.minprotocol": (0, [("Aucun", 0), ("SMBv1", 1), ("SMBv2", 2), ("SMBv3", 3)]),
 "videolibrary.updateonstartup": (False, None), "videolibrary.backgroundupdate": (False, None),
 "videolibrary.artworklevel": (1, [("Maximum", 0), ("Basique", 1), ("Personnalisé", 2), ("Aucun", 3)]),
}
def conv(v, d):
    if isinstance(d, bool): return v.strip().lower() == "true"
    if isinstance(d, int): return int(v)
    return v
VAL = {k: d for k, (d, _) in DEF.items()}
if os.path.isfile(GUI):
    for st in ET.parse(GUI).getroot().iter("setting"):
        if st.get("id") in DEF: VAL[st.get("id")] = conv(st.text or "", DEF[st.get("id")][0])
AF = f"{RAC}/run/addon-desactive"
ADDON = {"enabled": not os.path.exists(AF)}
def sauver(*_):
    root = ET.parse(GUI).getroot() if os.path.isfile(GUI) else ET.Element("settings", {"version": "2"})
    ex = {s.get("id"): s for s in root.iter("setting")}
    for k, v in VAL.items():
        s = ex.get(k) or ET.SubElement(root, "setting", {"id": k})
        s.text = str(v).lower() if isinstance(v, bool) else str(v)
    ET.ElementTree(root).write(GUI, encoding="utf-8"); os._exit(0)
signal.signal(signal.SIGTERM, sauver)
def traiter(req):
    m, p, i = req.get("method"), req.get("params") or {}, req.get("id")
    ok = lambda r: {"jsonrpc": "2.0", "id": i, "result": r}
    err = lambda msg: {"jsonrpc": "2.0", "id": i, "error": {"code": -32602, "message": msg}}
    if m == "JSONRPC.Ping": return ok("pong")
    if m == "Player.GetActivePlayers": return ok([])   # faux Kodi au repos : aucune lecture
    if m == "Profiles.GetCurrentProfile": return ok({"label": "home"})
    if m == "Settings.GetSettings":
        return ok({"settings": [{"id": k, "value": VAL[k], **({"options": [{"label": l, "value": v} for l, v in o]} if o else {})}
                                for k, (d, o) in DEF.items() if "password" not in k]})
    if m == "Settings.GetSettingValue":
        return ok({"value": VAL[p["setting"]]}) if p.get("setting") in VAL else err("Invalid params.")
    if m == "Settings.SetSettingValue":
        s = p.get("setting")
        if s not in DEF: return err("Invalid params.")
        if s == "services.webserver" and p["value"] and not VAL["services.webserverpassword"]: return ok(False)
        VAL[s] = p["value"]; return ok(True)
    if m == "Addons.GetAddonDetails":
        return ok({"addon": {"addonid": p["addonid"], "enabled": ADDON["enabled"], "version": "1.0.0"}})
    if m == "Addons.SetAddonEnabled":
        ADDON["enabled"] = p["enabled"]
        (open(AF, "w").close() if not p["enabled"] else (os.path.exists(AF) and os.remove(AF)))
        return ok("OK")
    if m == "Files.GetSources":
        r = ET.parse(PROF + "/sources.xml").getroot().find("video")
        return ok({"sources": [{"label": s.findtext("name"), "file": s.findtext("path")} for s in r.findall("source")]})
    if m == "Files.GetDirectory":
        pw = open(PROF + "/passwords.xml").read() if os.path.isfile(PROF + "/passwords.xml") else ""
        return ok({"files": []}) if "smb://10.0.0.10/media<" in pw.replace("</from>", "<") else err("Permission denied")
    if m == "VideoLibrary.Scan": return ok("OK")
    return err("Method not found.")
class Http(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        if not VAL["services.webserver"]: self.send_response(503); self.end_headers(); return
        att = "Basic " + base64.b64encode(f"{VAL['services.webserverusername']}:{VAL['services.webserverpassword']}".encode()).decode()
        if self.headers.get("Authorization") != att: self.send_response(401); self.end_headers(); return
        rep = json.dumps(traiter(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(rep))); self.end_headers(); self.wfile.write(rep)
class Tcp(socketserver.BaseRequestHandler):
    def handle(self):
        if os.environ.get("FAUX_SANS_TCP") == "1" or not VAL["services.esenabled"]: return
        d = json.JSONDecoder(); buf = ""
        while True:
            c = self.request.recv(65536)
            if not c: return
            buf += c.decode()
            try: o, n = d.raw_decode(buf)
            except ValueError: continue
            buf = buf[n:]
            self.request.sendall(b'{"jsonrpc":"2.0","method":"GUI.OnScreensaverDeactivated","params":{}}' + json.dumps(traiter(o)).encode())
socketserver.ThreadingTCPServer.allow_reuse_address = True
ThreadingHTTPServer.allow_reuse_address = True
threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", PH), Http).serve_forever, daemon=True).start()
socketserver.ThreadingTCPServer(("127.0.0.1", PT), Tcp).serve_forever()
