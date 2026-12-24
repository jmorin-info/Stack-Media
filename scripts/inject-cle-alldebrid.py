#!/usr/bin/env python3
"""Injecte ALLDEBRID_API_KEY (secrets/media.env) dans config/decypharr/config.json sans l'afficher.
Nécessaire : Decypharr 2.7.2 construit ses comptes de téléchargement avant de lire l'environnement.
Modes : --simuler | --appliquer"""
import json, sys, os
mode = sys.argv[1] if len(sys.argv) > 1 else ""
if mode not in ("--simuler", "--appliquer"): sys.exit("usage : --simuler|--appliquer")
env = dict(l.strip().split("=", 1) for l in open("/srv/media-stack/secrets/media.env") if "=" in l and not l.startswith("#"))
key = env.get("ALLDEBRID_API_KEY", "")
if not key: sys.exit("ALLDEBRID_API_KEY vide")
p = "/srv/media-stack/config/decypharr/config.json"
j = json.load(open(p))
d = j["debrids"][0]
etat = "identique" if d.get("api_key") == key and d.get("download_api_keys") == [key] else "à mettre à jour"
print(f"clé AllDebrid dans config.json : {etat}")
if mode == "--appliquer" and etat != "identique":
    d["api_key"] = key; d["download_api_keys"] = [key]
    tmp = p + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f: json.dump(j, f, indent=2)
    os.chown(tmp, os.stat(p).st_uid, os.stat(p).st_gid); os.replace(tmp, p)
    print("écrit (600) ; redémarrer decypharr")
