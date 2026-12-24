#!/usr/bin/env python3
"""« Parce que vous avez regardé <titre> » : met à jour la rangée de recommandations de l'accueil Kodi.

Lit le dernier film VU (identifiant TMDb) et écrit sur la box nodes/dynamic/because.json, source de la rangée
« Recommandés pour vous » (recommandations TMDb) ; le titre source est repris dans l'étiquette « names ».
Garde-fous : KODI-VERROU absent (pris pendant l'écriture), aucune lecture, écriture atomique, rien si le titre n'a pas changé.
  kodi-because-maj.py --simuler | --appliquer
"""
import argparse, base64, json, os, subprocess, sys, time, hashlib
PILE = "/srv/media-stack"; VERROU = PILE + "/KODI-VERROU"
DEST = "/storage/.kodi/userdata/profiles/home/addon_data/script.skinvariables/nodes/dynamic/because.json"
def env(f, k):
    for l in open(f"{PILE}/secrets/{f}"):
        if l.startswith(k + "="): return l.split("=", 1)[1].strip()
    sys.exit("secret manquant " + k)
def env_facultatif(f, k):
    try:
        for l in open(f"{PILE}/secrets/{f}"):
            if l.startswith(k + "="): return l.split("=", 1)[1].strip()
    except OSError: pass
    return ""
# Adresse de la box : COREELEC_HOST seul ; secours facultatif COREELEC_HOST_SECOURS (vide par défaut) : les identifiants ne partent vers aucune autre adresse
HOTES = [h for h in (env("media.env", "COREELEC_HOST"), env_facultatif("media.env", "COREELEC_HOST_SECOURS")) if h]
AUTH = "Basic " + base64.b64encode((env("apps.env", "KODI_WEB_USER") + ":" + env("apps.env", "KODI_WEB_PASSWORD")).encode()).decode()
import urllib.request
HOTE_OK = None
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); import lib_commun as lc
def _rpc(h, m, p, timeout):
    return lc.kodi_rpc(m, p, timeout=timeout, hote=h, brut=True)      # lib_commun (22/12/2026) : réponse entière, liste noire, erreurs claires
def rpc(m, p=None):
    """Box éteinte : Ping court (5 s par hôte) avant le premier appel, puis délai de 20 s sur l'hôte qui a répondu."""
    global HOTE_OK
    if HOTE_OK is None:
        for h in HOTES:
            try:
                if _rpc(h, "JSONRPC.Ping", None, 5).get("result") == "pong": HOTE_OK = h; break
            except (OSError, ValueError, lc.KodiErreur): continue
        else: return None, None
    try: return _rpc(HOTE_OK, m, p, 20), HOTE_OK
    except (OSError, ValueError, lc.KodiErreur): return None, None
def main():
    ap = argparse.ArgumentParser(); g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--simuler", action="store_true"); g.add_argument("--appliquer", action="store_true"); a = ap.parse_args()
    r, h = rpc("VideoLibrary.GetMovies", {"properties": ["lastplayed", "uniqueid"], "filter": {"field": "playcount", "operator": "greaterthan", "value": "0"}, "sort": {"method": "lastplayed", "order": "descending"}, "limits": {"start": 0, "end": 1}})
    if not r: print("Kodi injoignable"); return 0
    m = (r["result"].get("movies") or [None])[0]
    if not m:
        r, h = rpc("VideoLibrary.GetMovies", {"properties": ["lastplayed", "uniqueid"], "sort": {"method": "lastplayed", "order": "descending"}, "limits": {"start": 0, "end": 1}}); m = r["result"]["movies"][0]
    tid = m["uniqueid"].get("tmdb")
    if not tid: print("pas d'identifiant TMDb"); return 0
    nouveau = {"info": "get_filter_dir", "library": "video", "paths": [f"plugin://plugin.video.themoviedb.helper/?info=recommendations&tmdb_type=movie&tmdb_id={tid}"],
               "names": ["Parce que vous avez regardé " + m["label"]], "no_label_dupes": "true"}
    txt = json.dumps(nouveau, ensure_ascii=False, indent=2)
    print("dernier film :", m["label"], "TMDb", tid)
    if a.simuler: return 0
    if os.path.exists(VERROU): print("verrou tenu : report"); return 0
    if rpc("Player.GetActivePlayers")[0]["result"]: print("lecture en cours : report"); return 0
    pw = env("media.env", "COREELEC_PASSWORD")
    import tempfile
    with tempfile.TemporaryDirectory(dir="/dev/shm") as d:
        pf = d + "/pw"; open(pf, "w").write(pw); os.chmod(pf, 0o600)
        ap_ = d + "/ask"; open(ap_, "w").write(f"#!/bin/sh\ncat {pf}\n"); os.chmod(ap_, 0o700)
        cmd = ["ssh", "-o", "ConnectTimeout=8", "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={PILE}/config/kodi-ssh/known_hosts",
               "-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=password,keyboard-interactive", "-o", "NumberOfPasswordPrompts=1", "-o", "LogLevel=ERROR", f"root@{h}",
               f"grep -qi coreelec /etc/os-release && cmp -s - {DEST} && echo identique || {{ cat > {DEST}.claude-new && mv -f {DEST}.claude-new {DEST} && echo ecrit; }}"]
        try:
            fd = os.open(VERROU, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644); os.write(fd, f"agent because-maj {time.strftime('%FT%T')}\n".encode()); os.close(fd)
        except FileExistsError:
            print("verrou tenu : report"); return 0
        try:
            out = subprocess.run(cmd, input=txt.encode(), capture_output=True, timeout=60, env={**os.environ, "SSH_ASKPASS": ap_, "SSH_ASKPASS_REQUIRE": "force"})
            print(out.stdout.decode().strip() or out.stderr.decode()[:200])
        finally:
            os.remove(VERROU)
    return 0
if __name__ == "__main__": sys.exit(main())
