#!/usr/bin/env python3
"""Liaisons par API de la pile média (Radarr, Sonarr, Prowlarr).

Modes : --simuler (affiche ce qui serait fait, n'écrit rien) | --appliquer
Idempotent : chaque objet est repéré par son nom ; il est créé s'il manque, sinon mis à jour.
Les secrets sont lus dans /srv/media-stack/secrets/*.env et ne sont JAMAIS affichés.
Retour arrière : supprimer les objets nommés ci-dessous dans chaque interface, ou restaurer
la sauvegarde automatique de Radarr/Sonarr/Prowlarr (Système > Sauvegardes), ou `docker compose -p media down`
+ suppression de config/ (retour complet).
"""
import json, sys, urllib.request, urllib.error

MODE = sys.argv[1] if len(sys.argv) > 1 else ""
if MODE not in ("--simuler", "--appliquer"):
    sys.exit("usage : 10-relier.py --simuler|--appliquer")
APPLY = MODE == "--appliquer"

def load_env(path):
    d = {}
    for line in open(path):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1); d[k] = v
    return d

S = {**load_env("/srv/media-stack/secrets/media.env"), **load_env("/srv/media-stack/secrets/apps.env")}

class Api:
    def __init__(self, name, base, key):
        self.name, self.base, self.key = name, base, key
    def req(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.base + path, data=data, method=method,
                                   headers={"X-Api-Key": self.key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=60) as resp:
                t = resp.read()
                return json.loads(t) if t else None
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:600]
            raise RuntimeError(f"{self.name} {method} {path} -> HTTP {e.code} : {msg}")
    get = lambda self, p: self.req("GET", p)
    def write(self, method, path, body, label):
        if not APPLY:
            print(f"[simulation] {self.name} : {method} {path.split('?')[0]} ({label})"); return None
        out = self.req(method, path, body)
        print(f"OK {self.name} : {label}")
        return out

def setf(obj, values):
    """Renseigne les champs 'fields' d'un objet *arr à partir d'un dict nom -> valeur."""
    for f in obj["fields"]:
        if f["name"] in values:
            f["value"] = values[f["name"]]
    return obj

def upsert(api, ep, name, build, force=False, label=None):
    """Crée ou met à jour l'objet nommé `name` sur l'endpoint `ep`. build(existing_or_schema) -> objet."""
    existing = next((x for x in api.get(ep) if x.get("name") == name), None)
    q = "?forceSave=true" if force else ""
    if existing:
        obj = build(existing)
        return api.write("PUT", f"{ep}/{existing['id']}{q}", obj, f"mise à jour {label or name}")
    obj = build(None)
    obj["name"] = name
    return api.write("POST", f"{ep}{q}", obj, f"création {label or name}")

def from_schema(api, ep, impl, extra=None):
    sch = next(x for x in api.get(f"{ep}/schema") if x["implementation"] == impl and
               (extra is None or extra(x)))
    sch.pop("id", None)
    return sch

radarr = Api("Radarr", "http://127.0.0.1:7878/api/v3", S["RADARR_API_KEY"])
sonarr = Api("Sonarr", "http://127.0.0.1:8989/api/v3", S["SONARR_API_KEY"])
prowl = Api("Prowlarr", "http://127.0.0.1:9696/api/v1", S["PROWLARR_API_KEY"])

# ---------------------------------------------------------------- Radarr / Sonarr
for api, kind, root, cat, port in ((radarr, "radarr", "/data/library/movies", "radarr", 7878),
                                   (sonarr, "sonarr", "/data/library/tv", "sonarr", 8989)):
    # 1. Authentification par formulaire, exigée aussi depuis le LAN (13/12/2026)
    host = api.get("/config/host")
    if host.get("username") != S["MEDIA_WEB_USER"] or host.get("authenticationMethod") != "forms":
        if "allowedHosts" in host:
            host["allowedHosts"] = f"{kind},localhost,127.0.0.1,10.0.0.10"
        host.update({"authenticationMethod": "forms", "authenticationRequired": "enabled",
                     "username": S["MEDIA_WEB_USER"], "password": S["MEDIA_WEB_PASSWORD"], "passwordConfirmation": S["MEDIA_WEB_PASSWORD"]})
        api.write("PUT", f"/config/host/{host['id']}", host, "compte administrateur (formulaire)")
    # 2. Dossier racine
    if not any(r["path"].rstrip("/") == root for r in api.get("/rootfolder")):
        api.write("POST", "/rootfolder", {"path": root}, f"dossier racine {root}")
    # 3. Gestion des médias : pas de contrôle d'espace libre (montage FUSE), renommage, sous-titres importés
    mm = api.get("/config/mediamanagement")
    mm.update({"skipFreeSpaceCheckWhenImporting": True, "importExtraFiles": True,
               "extraFileExtensions": "srt,ass,ssa,sub,idx,sup", "setPermissionsLinux": False,
               "deleteEmptyFolders": True})
    api.write("PUT", f"/config/mediamanagement/{mm['id']}", mm, "gestion des médias")
    nm = api.get("/config/naming")
    if kind == "radarr":
        nm.update({"renameMovies": True, "replaceIllegalCharacters": True,
                   "movieFolderFormat": "{Movie CleanTitle} ({Release Year})",
                   "standardMovieFormat": "{Movie CleanTitle} ({Release Year}) {edition-{Edition Tags}} [{Quality Full}]{[MediaInfo VideoDynamicRangeType]}{[MediaInfo AudioCodec} {MediaInfo AudioChannels]}{-Release Group}"})
    else:
        nm.update({"renameEpisodes": True, "replaceIllegalCharacters": True,
                   "seriesFolderFormat": "{Series TitleYear}", "seasonFolderFormat": "Season {season:00}",
                   "standardEpisodeFormat": "{Series TitleYear} - S{season:00}E{episode:00} - {Episode CleanTitle} [{Quality Full}]{[MediaInfo VideoDynamicRangeType]}{-Release Group}",
                   "dailyEpisodeFormat": "{Series TitleYear} - {Air-Date} - {Episode CleanTitle} [{Quality Full}]{-Release Group}",
                   "animeEpisodeFormat": "{Series TitleYear} - S{season:00}E{episode:00} - {absolute:000} - {Episode CleanTitle} [{Quality Full}]{-Release Group}"})
    api.write("PUT", f"/config/naming/{nm.get('id', 1)}", nm, "nommage compatible Kodi")
    # 4. Client de téléchargement : Decypharr (émulation qBittorrent, AllDebrid)
    catfield = "movieCategory" if kind == "radarr" else "tvCategory"
    def build_dc(ex):
        o = ex or from_schema(api, "/downloadclient", "QBittorrent")
        o.update({"enable": True, "protocol": "torrent", "priority": 1,
                  "removeCompletedDownloads": True, "removeFailedDownloads": False})
        return setf(o, {"host": "decypharr", "port": 8282, "useSsl": False, "urlBase": "",
                        "username": "decypharr", "password": S["DECYPHARR_TOKEN"], catfield: cat})
    upsert(api, "/downloadclient", "Decypharr (AllDebrid)", build_dc)
    # 5. Métadonnées Kodi (NFO + images) : Kodi identifie les titres sans ambiguïté
    for md in api.get("/metadata"):
        if md["implementation"] == "XbmcMetadata" and not md["enable"]:
            md["enable"] = True
            api.write("PUT", f"/metadata/{md['id']}", md, "métadonnées Kodi (NFO) activées")
    # 6. Connexion Kodi (JSON-RPC) — DÉSACTIVÉE : aucun déclencheur coché tant que le serveur web Kodi n'est pas activé
    def build_kodi(ex):
        o = ex or from_schema(api, "/notification", "Xbmc")
        for k in list(o):
            if k.startswith("on") and isinstance(o[k], bool):
                o[k] = False
        o["tags"] = []
        return setf(o, {"host": S["COREELEC_HOST"], "port": 8080, "useSsl": False, "urlBase": "/jsonrpc",
                        "username": S["KODI_WEB_USER"], "password": S["KODI_WEB_PASSWORD"],
                        "notify": False, "updateLibrary": True, "cleanLibrary": True, "alwaysUpdate": True})
    upsert(api, "/notification", "Kodi AM6B+ (DESACTIVEE)", build_kodi, force=True)
    # 7. Interface en français
    ui = api.get("/config/ui")
    if ui.get("uiLanguage") != 2:
        ui["uiLanguage"] = 2
        api.write("PUT", f"/config/ui/{ui['id']}", ui, "interface en français")

# ---------------------------------------------------------------- Prowlarr
host = prowl.get("/config/host")
if host.get("username") != S["MEDIA_WEB_USER"]:
    if "allowedHosts" in host:
        host["allowedHosts"] = "prowlarr,localhost,127.0.0.1,10.0.0.10"
    host.update({"authenticationMethod": "forms", "authenticationRequired": "enabled",
                 "username": S["MEDIA_WEB_USER"], "password": S["MEDIA_WEB_PASSWORD"], "passwordConfirmation": S["MEDIA_WEB_PASSWORD"]})
    prowl.write("PUT", f"/config/host/{host['id']}", host, "compte administrateur (formulaire)")
ui = prowl.get("/config/ui")
if ui.get("uiLanguage") not in ("fr", "fr_FR"):
    ui["uiLanguage"] = "fr"; prowl.write("PUT", f"/config/ui/{ui['id']}", ui, "interface en français")

# Tag + proxy anti-Cloudflare (Byparr, API FlareSolverr) : utilisé seulement si un défi est détecté
tags = {t["label"]: t["id"] for t in prowl.get("/tag")}
if "flaresolverr" not in tags:
    t = prowl.write("POST", "/tag", {"label": "flaresolverr"}, "tag flaresolverr")
    tags["flaresolverr"] = t["id"] if t else -1
def build_proxy(ex):
    o = ex or from_schema(prowl, "/indexerproxy", "FlareSolverr")
    o["tags"] = [tags["flaresolverr"]]
    return setf(o, {"host": "http://byparr:8191/", "requestTimeout": 60})
upsert(prowl, "/indexerproxy", "Byparr", build_proxy)

# Profil de synchronisation prudent : recherche interactive seulement (risque de bannissement trackers privés + debrid)
profiles = {p["name"]: p for p in prowl.get("/appprofile")}
if "Interactif seulement" not in profiles:
    p = prowl.write("POST", "/appprofile", {"name": "Interactif seulement", "enableRss": False,
                    "enableAutomaticSearch": False, "enableInteractiveSearch": True, "minimumSeeders": 1},
                    "profil de synchro « Interactif seulement »")
    profiles["Interactif seulement"] = p or {"id": -1}
prudent = profiles["Interactif seulement"]["id"]
# 13/12/2026 : jmorin a VALIDÉ le mode automatique (risque de ban assumé) : C411 et TorrentLeech utilisent « Standard »
# (RSS + recherche automatique + interactive). Pour revenir au mode prudent : remplacer auto par prudent ci-dessous.
auto = profiles["Standard"]["id"] if "Standard" in profiles else prudent
LIMITES = {"baseSettings.queryLimit": 300, "baseSettings.grabLimit": 10, "baseSettings.limitsUnit": 1}  # par heure

# Applications : synchro complète vers Radarr et Sonarr
for impl, url, key, name in (("Radarr", "http://radarr:7878", S["RADARR_API_KEY"], "Radarr"),
                             ("Sonarr", "http://sonarr:8989", S["SONARR_API_KEY"], "Sonarr")):
    def build_app(ex, impl=impl, url=url, key=key):
        o = ex or from_schema(prowl, "/applications", impl)
        o["syncLevel"] = "fullSync"
        return setf(o, {"prowlarrUrl": "http://prowlarr:9696", "baseUrl": url, "apiKey": key})
    upsert(prowl, "/applications", name, build_app)

# Indexeur TorrentLeech (identifiants du fichier de secrets)
def build_tl(ex):
    o = ex or from_schema(prowl, "/indexer", "Cardigann", lambda x: x.get("definitionName") == "torrentleech")
    o.update({"enable": True, "appProfileId": auto, "priority": 25, "tags": [tags["flaresolverr"]]})
    return setf(o, {**LIMITES, "username": S["TORRENTLEECH_USER"], "password": S["TORRENTLEECH_PASSWORD"],
                    "exclude_archives": True})
upsert(prowl, "/indexer", "TorrentLeech", build_tl)

# Indexeur C411 : préparé, DÉSACTIVÉ tant que C411_API_KEY est vide
c411_key = S.get("C411_API_KEY", "")
def build_c411(ex):
    o = ex or from_schema(prowl, "/indexer", "Cardigann", lambda x: x.get("definitionName") == "c411")
    o.update({"enable": bool(c411_key), "appProfileId": auto, "priority": 10, "tags": []})
    return setf(o, {**LIMITES, "apikey": c411_key or None, "multilang": False, "vostfr": False})
upsert(prowl, "/indexer", "C411", build_c411, force=not c411_key,
       label="C411 (" + ("activé" if c411_key else "DÉSACTIVÉ : clé API vide") + ")")
print("Terminé", MODE)
