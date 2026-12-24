#!/usr/bin/env python3
"""FAUX Kodi (JSON-RPC) pour les essais de l'état vu de la page (pwa-vus-20261222). Jamais la vraie box ; écoute 127.0.0.1 seulement.
Imite ce que fait Kodi 21 sur SetEpisodeDetails / SetMovieDetails : playcount 0 sans lastplayed = date gardée (comme le vrai Kodi) ; playcount > 0 sans lastplayed = maintenant ;
resume position 0 = point de reprise effacé. Enregistre chaque appel (etat["appels"]) et chaque écriture (etat["ecritures"]).
Commandes de scénario : etat["joueur"] (lecture en cours, pause comprise), etat["idle"] (System.IdleTime), etat["lecture_apres"] = n (une lecture
démarre après n écritures). Usage en module : demarrer(port) -> (serveur, etat)."""
import copy, json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def nouvel_etat():
    eps = {}
    for i in range(1, 9):                                     # Nocturne (tmdb 2001) : S01 8 épisodes, E1-E3 vus, E4 entamé ; S02 4 épisodes ; 1 bonus en S00
        eps[100 + i] = {"episodeid": 100 + i, "tvshowid": 10, "season": 1, "episode": i, "title": "Épisode %d" % i,
                        "playcount": 1 if i <= 3 else 0, "lastplayed": "2026-12-1%d 21:00:00" % i if i <= 4 else "",
                        "resume": {"position": 900.0 if i == 4 else 0.0, "total": 3000.0 if i == 4 else 0.0}}
    for i in range(1, 5):
        eps[200 + i] = {"episodeid": 200 + i, "tvshowid": 10, "season": 2, "episode": i, "title": "S2 épisode %d" % i, "playcount": 0, "lastplayed": "",
                        "resume": {"position": 0.0, "total": 0.0}}
    eps[300] = {"episodeid": 300, "tvshowid": 10, "season": 0, "episode": 1, "title": "Bonus", "playcount": 0, "lastplayed": "", "resume": {"position": 0.0, "total": 0.0}}
    return {"appels": [], "ecritures": [], "joueur": None, "idle": True, "lecture_apres": None,
            "films": {1: {"movieid": 1, "title": "Tears of Steel", "uniqueid": {"tmdb": "133701"}, "playcount": 0, "lastplayed": "", "resume": {"position": 0.0, "total": 0.0}},
                      2: {"movieid": 2, "title": "Dune", "uniqueid": {"tmdb": "438631"}, "playcount": 2, "lastplayed": "2026-11-02 20:00:00",
                          "resume": {"position": 3600.0, "total": 9000.0}}},
            "series": {10: {"tvshowid": 10, "title": "Nocturne", "uniqueid": {"tmdb": "2001"}}},
            "episodes": eps}


CHAMPS_PERMIS = {"playcount", "lastplayed", "resume"}


def _appliquer(x, p, etat):
    for k, v in p.items():
        if k in ("movieid", "episodeid"):
            continue
        if k == "resume":
            x["resume"] = {"position": float(v.get("position") or 0), "total": float(v.get("total") or 0) if float(v.get("position") or 0) > 0 else 0.0}
        elif k != "playcount":
            x[k] = v
    if "playcount" in p:
        x["playcount"] = int(p["playcount"])
        if False:      # comme le vrai Kodi (constaté le 22/12) : playcount 0 sans lastplayed GARDE l'ancienne date
            pass
        elif x["playcount"] > 0 and "lastplayed" not in p and not x.get("lastplayed"):
            x["lastplayed"] = time.strftime("%Y-%m-%d %H:%M:%S")
    etat["ecritures"].append(copy.deepcopy(p))
    if etat["lecture_apres"] is not None and len(etat["ecritures"]) >= etat["lecture_apres"]:
        etat["joueur"] = {"type": "video", "pause": False}


def _props(x, props):
    return {k: copy.deepcopy(v) for k, v in x.items() if k in set(props) | {"movieid", "episodeid", "tvshowid", "label", "title", "uniqueid"}}


def fabrique(etat):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            m, p = req.get("method"), req.get("params") or {}
            etat["appels"].append((m, copy.deepcopy(p)))
            res, err = None, None
            pr = p.get("properties") or []
            if m == "JSONRPC.Ping":
                res = "pong"
            elif m == "Player.GetActivePlayers":
                res = [{"playerid": 1, "type": "video"}] if etat["joueur"] else []
            elif m == "XBMC.GetInfoBooleans":
                res = {b: bool(etat["idle"]) for b in p.get("booleans", [])}
            elif m == "VideoLibrary.GetMovies":
                res = {"movies": [_props(f, pr) for f in etat["films"].values()]}
            elif m == "VideoLibrary.GetTVShows":
                res = {"tvshows": [_props(s, pr) for s in etat["series"].values()]}
            elif m == "VideoLibrary.GetEpisodes":
                L = [e for e in etat["episodes"].values() if e["tvshowid"] == p.get("tvshowid") and (p.get("season") is None or e["season"] == p["season"])]
                res = {"episodes": [_props(e, pr + ["season", "episode"]) for e in L]}
            elif m == "VideoLibrary.GetMovieDetails":
                f = etat["films"].get(p.get("movieid"))
                res, err = ({"moviedetails": _props(f, pr)}, None) if f else (None, {"code": -32602, "message": "Invalid params."})
            elif m == "VideoLibrary.GetEpisodeDetails":
                e = etat["episodes"].get(p.get("episodeid"))
                res, err = ({"episodedetails": _props(e, pr)}, None) if e else (None, {"code": -32602, "message": "Invalid params."})
            elif m in ("VideoLibrary.SetMovieDetails", "VideoLibrary.SetEpisodeDetails"):
                x = etat["films"].get(p.get("movieid")) if m.endswith("MovieDetails") else etat["episodes"].get(p.get("episodeid"))
                if not x:
                    err = {"code": -32602, "message": "Invalid params."}
                else:
                    _appliquer(x, p, etat)
                    res = "OK"
            else:
                err = {"code": -32601, "message": "Method not found"}
            out = {"jsonrpc": "2.0", "id": req.get("id")}
            out.update({"error": err} if err else {"result": res})
            b = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
    return H


def demarrer(port=18091):
    etat = nouvel_etat()
    s = ThreadingHTTPServer(("127.0.0.1", port), fabrique(etat))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, etat
