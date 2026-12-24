#!/usr/bin/env python3
"""FAUX Radarr/Sonarr (API v3 minimale). Usage : faux-arr.py PORT CLE_API IDENTIFIANT_ATTENDU MDP_ATTENDU"""
import json, re, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
PORT, CLE, U, P = int(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
def notif(kind):
    trig = ["onGrab", "onDownload", "onUpgrade", "onRename", "onHealthIssue"] + (
        ["onMovieDelete", "onMovieFileDelete", "onMovieFileDeleteForUpgrade"] if kind == "radarr" else
        ["onSeriesDelete", "onEpisodeFileDelete", "onEpisodeFileDeleteForUpgrade"])
    o = {"id": 3, "name": "Kodi AM6B+ (DESACTIVEE)", "implementation": "Xbmc", "tags": [],
         "fields": [{"name": n, "value": v} for n, v in [("host", "10.0.0.21"), ("port", 8080), ("useSsl", False), ("urlBase", "/jsonrpc"),
                    ("username", U), ("password", "********"), ("notify", False), ("updateLibrary", True), ("cleanLibrary", True), ("alwaysUpdate", True)]]}
    for t in trig: o[t] = False; o["supports" + t[0].upper() + t[1:]] = True
    return o
ETAT = {"radarr": [notif("radarr")], "sonarr": [notif("sonarr")]}
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def rep(self, code, obj=None):
        b = json.dumps(obj).encode() if obj is not None else b""
        self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def kind(self):
        if self.headers.get("X-Api-Key") != CLE: self.rep(401); return None, None
        m = re.match(r"/(radarr|sonarr)/api/v3(/.*)", self.path); return m.group(1), m.group(2).split("?")[0]
    def corps(self): return json.loads(self.rfile.read(int(self.headers["Content-Length"])))
    def do_GET(self):
        k, p = self.kind()
        if not k: return
        if p == "/notification": return self.rep(200, ETAT[k])
        m = re.match(r"/notification/(\d+)", p)
        if m: return self.rep(200, next(n for n in ETAT[k] if n["id"] == int(m.group(1))))
        self.rep(404)
    def do_POST(self):
        k, p = self.kind()
        if not k: return
        o = self.corps(); f = {x["name"]: x["value"] for x in o["fields"]}
        if p == "/notification/test":
            return self.rep(200) if (f["username"], f["password"]) == (U, P) else self.rep(400, [{"errorMessage": "Unable to connect to Kodi"}])
        self.rep(404)
    def do_PUT(self):
        k, p = self.kind()
        if not k: return
        o = self.corps(); ETAT[k] = [o if n["id"] == o["id"] else n for n in ETAT[k]]; self.rep(202, o)
ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
