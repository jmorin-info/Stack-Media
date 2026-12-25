#!/usr/bin/env python3
"""Relie Radarr, Sonarr et Prowlarr à ntfy (connexion « Ntfy » par API). Idempotent, sans jamais afficher de secret.
  --simuler   : montre ce qui serait créé / modifié
  --appliquer : crée ou met à jour la connexion « ntfy » dans chaque appli (puis envoie le test de l'appli)
  --retour    : supprime les connexions nommées « ntfy » (les autres ne sont pas touchées)
Secrets lus dans /srv/media-stack/secrets/apps.env (600). Les applis joignent ntfy par http://ntfy:8080 (réseau media-net).
Déclencheurs : pas de « grab » (bruyant). Radarr : import, mise à niveau, santé (problème + retour), interaction manuelle
(= échec d'import/téléchargement à traiter), mise à jour de l'appli. Sonarr : fin d'import (une notification par release, pas par épisode),
mise à niveau, santé, interaction manuelle, mise à jour. Prowlarr : santé (problème + retour), mise à jour."""
import json, os, sys, urllib.request, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # python3 -I : le dossier du script n'est pas dans sys.path
import lib_commun as lc
ENV = "/srv/media-stack/secrets/apps.env"
NOM = "ntfy"
APPS = {
  "Radarr":   dict(port=7878, api="v3", cle="RADARR_API_KEY",   lien="https://station.exemple.ts.net:7878", tag="movie_camera",
                   on=["onDownload", "onUpgrade", "onHealthIssue", "onHealthRestored", "onManualInteractionRequired", "onApplicationUpdate"]),
  "Sonarr":   dict(port=8989, api="v3", cle="SONARR_API_KEY",   lien="https://station.exemple.ts.net:8989", tag="tv",
                   on=["onImportComplete", "onUpgrade", "onHealthIssue", "onHealthRestored", "onManualInteractionRequired", "onApplicationUpdate"]),
  "Prowlarr": dict(port=9696, api="v1", cle="PROWLARR_API_KEY", lien="https://station.exemple.ts.net:9696", tag="mag",
                   on=["onHealthIssue", "onHealthRestored", "onApplicationUpdate"]),
}
def lire_env():
    return lc.lire_env(ENV)   # lib_commun (audit 22/12, migration progressive)
def appel(app, env, methode, chemin, corps=None):
    a = APPS[app]
    r = urllib.request.Request("http://127.0.0.1:%d/api/%s/%s" % (a["port"], a["api"], chemin), method=methode,
                               data=None if corps is None else json.dumps(corps).encode(),
                               headers={"X-Api-Key": env[a["cle"]], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as f:
            t = f.read(); return json.loads(t) if t else None
    except urllib.error.HTTPError as e:
        print("  ERREUR HTTP %s sur %s %s : %s" % (e.code, methode, chemin, e.read()[:300].decode("utf8", "replace")), file=sys.stderr); raise SystemExit(1)
def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("--simuler", "--appliquer", "--retour"):
        print("usage : ntfy-relier.py --simuler|--appliquer|--retour", file=sys.stderr); return 2
    mode = sys.argv[1]; env = lire_env()
    for app, a in APPS.items():
        existantes = [n for n in appel(app, env, "GET", "notification") if n["name"] == NOM]
        print("%s : connexion « %s » %s" % (app, NOM, "présente (id %s)" % existantes[0]["id"] if existantes else "absente"))
        if mode == "--retour":
            for n in existantes:
                if mode == "--retour": appel(app, env, "DELETE", "notification/%d" % n["id"]); print("  supprimée")
            continue
        sch = [s for s in appel(app, env, "GET", "notification/schema") if s["implementation"] == "Ntfy"][0]
        valeurs = {"serverUrl": env["NTFY_URL_INTERNE"], "accessToken": env["NTFY_TOKEN"], "userName": "", "password": "",
                   "priority": 3, "topics": [env["NTFY_TOPIC"]], "tags": [a["tag"]], "clickUrl": a["lien"]}
        corps = existantes[0] if existantes else sch
        corps["name"] = NOM
        for k in [k for k in corps if k.startswith("on") and isinstance(corps[k], bool)]: corps[k] = k in a["on"]
        for f in corps["fields"]:
            if f["name"] in valeurs: f["value"] = valeurs[f["name"]]
        corps.pop("presets", None)
        actifs = sorted(k for k in a["on"] if corps.get(k))
        print("  déclencheurs : %s ; sujet %s ; priorité 3" % (", ".join(actifs), env["NTFY_TOPIC"]))
        if mode == "--simuler": continue
        if existantes: res = appel(app, env, "PUT", "notification/%d" % corps["id"], corps)
        else:          res = appel(app, env, "POST", "notification", corps)
        print("  enregistrée (id %s)" % res["id"])
        appel(app, env, "POST", "notification/test", res); print("  test de l'appli envoyé")
    return 0
sys.exit(main())
