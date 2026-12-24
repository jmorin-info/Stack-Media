"""Accès API Radarr/Sonarr/Bazarr pour le chantier Trident. Les clés sont lues dans secrets/apps.env, jamais affichées."""
import json, urllib.request, urllib.parse
ENV = {}
for l in open("/srv/media-stack/secrets/apps.env", encoding="utf-8"):
    l = l.strip()
    if l and not l.startswith("#") and "=" in l:
        k, v = l.split("=", 1); ENV[k] = v.strip().strip('"').strip("'")
APPS = {"radarr": ("http://127.0.0.1:7878/api/v3", "RADARR_API_KEY"),
        "sonarr": ("http://127.0.0.1:8989/api/v3", "SONARR_API_KEY"),
        "bazarr": ("http://127.0.0.1:6767/api", "BAZARR_API_KEY")}
def call(app, method, path, body=None, params=None, timeout=120):
    base, key = APPS[app]
    url = base + path + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"X-Api-Key": ENV[key], "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        t = r.read()
        return json.loads(t) if t else None
