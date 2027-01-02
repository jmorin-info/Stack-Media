#!/usr/bin/env python3
"""FAUX Kodi (JSON-RPC) pour les essais de la télécommande et de « Demander à la TV » (pwa-20261222). Jamais la vraie box.
Usage en module : demarrer(port) -> (serveur, etat) ; etat["appels"] liste (methode, params). Écoute 127.0.0.1 seulement."""
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

def nouvel_etat():
    return {"appels": [], "joueur": None, "volume": 40, "muet": False, "boite_texte": True,
            "films": [{"movieid": 1, "title": "Dune", "uniqueid": {"tmdb": "438631"}, "file": "smb://10.0.0.10/media/movies/Dune (2021)/Dune.mkv"},
                      {"movieid": 2, "title": "Gladiator", "uniqueid": {"tmdb": "98"}, "file": "smb://10.0.0.10/media/movies/Gladiator.mkv"},
                      {"movieid": 3, "title": "Le Roi Lion", "uniqueid": {"tmdb": "8587"}, "file": "smb://10.0.0.10/media/movies/Lion.mkv"}],
            "series": [{"tvshowid": 10, "title": "Nocturne", "uniqueid": {"tmdb": "2001"}}, {"tvshowid": 11, "title": "Hanna", "uniqueid": {"tmdb": "2002"}}],
            "episodes": {10: [{"episodeid": 100 + i, "season": 1, "episode": i, "playcount": 1 if i <= 4 else 0, "resume": {"position": 0, "total": 0}} for i in range(1, 11)],
                         11: [{"episodeid": 200 + i, "season": 1, "episode": i, "playcount": 0, "resume": {"position": 600 if i == 2 else 0, "total": 3000}} for i in range(1, 9)]}}

AUDIO = [{"index": 0, "language": "eng", "name": "TrueHD Atmos 7.1", "codec": "truehd", "channels": 8, "isdefault": True},
         {"index": 1, "language": "fra", "name": "AC3 5.1", "codec": "ac3", "channels": 6, "isdefault": False}]
SOUS = [{"index": 0, "language": "fra", "name": "Forcés", "isdefault": False}, {"index": 1, "language": "fra", "name": "Complets", "isdefault": False},
        {"index": 2, "language": "eng", "name": "SDH", "isdefault": False}]

def fabrique(etat):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            m, p = req.get("method"), req.get("params") or {}
            etat["appels"].append((m, p))
            res, err = None, None
            j = etat["joueur"]
            if m == "JSONRPC.Ping": res = "pong"
            elif m == "Profiles.GetCurrentProfile": res = {"label": "Parent"}
            elif m == "Player.GetActivePlayers": res = [{"playerid": 1, "type": "video"}] if j else []
            elif m == "Player.GetItem":
                res = {"item": j["item"]} if j else {"item": {}}
            elif m == "Player.GetProperties":
                res = {"time": {"hours": 0, "minutes": j["pos"] // 60, "seconds": j["pos"] % 60} if j else {}, "totaltime": {"hours": 2, "minutes": 0, "seconds": 0},
                       "speed": 0 if j and j["pause"] else 1, "audiostreams": AUDIO, "currentaudiostream": AUDIO[j["audio"]] if j else {},
                       "subtitles": SOUS, "currentsubtitle": SOUS[j["st"]] if j and j["st"] is not None else {}, "subtitleenabled": bool(j and j["st"] is not None),
                       "currentvideostream": {"width": 3840, "height": 2160, "hdrtype": "dolbyvision", "codec": "hevc"}, "percentage": 10.0}
            elif m == "Application.GetProperties": res = {"volume": etat["volume"], "muted": etat["muet"]}
            elif m == "Application.SetVolume":
                v = p.get("volume"); etat["volume"] = min(100, etat["volume"] + 5) if v == "increment" else max(0, etat["volume"] - 5) if v == "decrement" else int(v); res = etat["volume"]
            elif m == "Application.SetMute": etat["muet"] = not etat["muet"]; res = etat["muet"]
            elif m in ("Input.Up", "Input.Down", "Input.Left", "Input.Right", "Input.Select", "Input.Back", "Input.Home", "Input.ContextMenu", "Input.Info"): res = "OK"
            elif m == "Input.SendText":
                if etat["boite_texte"]: res = "OK"
                else: err = {"code": -32100, "message": "no keyboard"}
            elif m == "GUI.ActivateWindow": res = "OK"
            elif m == "Addons.ExecuteAddon": res = "OK"
            elif m == "Player.PlayPause":
                if j: j["pause"] = not j["pause"] if p.get("play") is None else not p["play"]
                res = {"speed": 0 if j and j["pause"] else 1}
            elif m == "Player.Stop": etat["joueur"] = None; res = "OK"
            elif m == "Player.Seek":
                if j: v = p["value"]; j["pos"] = max(0, j["pos"] + v["seconds"]) if "seconds" in v else v["time"]["hours"] * 3600 + v["time"]["minutes"] * 60 + v["time"]["seconds"]
                res = {}
            elif m == "Player.GoTo": res = "OK"
            elif m == "Player.SetAudioStream": j and j.update(audio=p["stream"] if isinstance(p["stream"], int) else (j["audio"] + 1) % 2); res = "OK"
            elif m == "Player.SetSubtitle":
                if j: j["st"] = None if p["subtitle"] == "off" else (p["subtitle"] if isinstance(p["subtitle"], int) else 0)
                res = "OK"
            elif m == "Player.Open":
                it = p.get("item") or {}
                titre, show = "Titre en streaming", None
                if "movieid" in it: titre = next(f["title"] for f in etat["films"] if f["movieid"] == it["movieid"])
                item = {"title": titre, "uniqueid": {"tmdb": "438631"}, "file": "smb://x/y.mkv", "type": "movie"}
                if "episodeid" in it:
                    item = {"title": "Épisode", "showtitle": "Nocturne", "season": 1, "episode": 5, "uniqueid": {"tmdb": "2001"}, "file": "smb://x/e.mkv", "type": "episode"}
                etat["joueur"] = {"item": item, "pos": 0, "pause": False, "audio": 0, "st": None}; res = "OK"
            elif m == "VideoLibrary.GetMovies": res = {"movies": [dict(f, userrating=f.get("userrating", 0)) for f in etat["films"]]}
            elif m == "VideoLibrary.GetTVShows": res = {"tvshows": [dict(f, userrating=f.get("userrating", 0)) for f in etat["series"]]}
            elif m == "XBMC.GetInfoBooleans": res = {b: bool(etat.get("idle", True)) for b in p.get("booleans", [])}      # notes-20261222 : System.IdleTime(n)
            elif m == "VideoLibrary.SetMovieDetails" or m == "VideoLibrary.SetTVShowDetails":      # notes-20261222 : l'essai vérifie que SEUL userrating est écrit
                cle, liste, idc = ("films", etat["films"], "movieid") if m.endswith("SetMovieDetails") else ("series", etat["series"], "tvshowid")
                etat.setdefault("ecritures", []).append((m, dict(p)))
                for f in liste:
                    if f[idc] == p.get(idc):
                        for k, v in p.items():
                            if k != idc: f[k] = v
                res = "OK"
            elif m == "VideoLibrary.GetMovieDetails": res = {"moviedetails": next((dict(f, userrating=f.get("userrating", 0)) for f in etat["films"] if f["movieid"] == p.get("movieid")), {})}
            elif m == "VideoLibrary.GetTVShowDetails": res = {"tvshowdetails": next((dict(f, userrating=f.get("userrating", 0)) for f in etat["series"] if f["tvshowid"] == p.get("tvshowid")), {})}
            elif m == "VideoLibrary.GetEpisodes": res = {"episodes": etat["episodes"].get(p.get("tvshowid"), [])}
            else: err = {"code": -32601, "message": "Method not found"}
            out = {"jsonrpc": "2.0", "id": req.get("id")}
            out.update({"error": err} if err else {"result": res})
            b = json.dumps(out).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    return H

def demarrer(port=18080):
    etat = nouvel_etat()
    s = ThreadingHTTPServer(("127.0.0.1", port), fabrique(etat))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, etat
