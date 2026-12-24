#!/usr/bin/env python3
"""diun-preparer.py : prépare Diun (alertes de nouvelles versions d'images, AUCUNE mise à jour automatique).
  --simuler   : montre ce qui serait écrit (sans secret)
  --appliquer : écrit config/diun/conf/images.yml (liste des images de compose.yaml) et secrets/diun.env (dérivé de apps.env, 600)
  --retour    : supprime secrets/diun.env et config/diun (le service est à retirer de compose.yaml)
Choix de sécurité : Diun lit une LISTE D'IMAGES (provider « file »), PAS le socket Docker. Un socket monté en « :ro » reste
pleinement utilisable en écriture par l'API (équivalent root sur l'hôte) : on évite donc de l'exposer à un conteneur qui parle à Internet.
"""
import json, os, re, subprocess, sys, pathlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc
RACINE = pathlib.Path("/srv/media-stack")
CONF = RACINE / "config/diun/conf"; DATA = RACINE / "config/diun/data"
UID, GID = 985, 966

def images():
    j = json.loads(subprocess.check_output(["docker", "compose", "-p", "media", "config", "--format", "json"], cwd=RACINE, text=True))
    return sorted((s["image"].split("@")[0], n) for n, s in j["services"].items() if "image" in s)   # 22/12/2026 : les images sont épinglées par digest (tag@sha256:...), Diun suit le tag

def regex(tag):  # forme du tag courant -> motif ancré (exclut -ls123, -rc, -beta, latest...)
    return "^" + re.sub(r"\d+", r"\\d+", tag).replace(".", r"\.").replace(r"\\d+", r"\d+") + "$"

def yml():
    out = ["# Généré par scripts/diun-preparer.py depuis compose.yaml : NE PAS ÉDITER À LA MAIN (relancer --appliquer après un changement de tag)."]
    for img, svc in images():
        if ":" not in img.rsplit("/", 1)[-1]: continue
        if img.startswith("media-trailers:"): continue   # image locale (reconstruite par trailers-maj.sh), absente de tout registre
        tag = img.rsplit(":", 1)[1]
        out += [f"- name: {img}", "  watch_mode: all", "  sort_tags: semver", "  max_tags: 5",
                f"  include_tags:\n    - '{regex(tag)}'", f"  metadata:\n    service: {svc}"]
    return "\n".join(out) + "\n"

def lire_apps():
    return lc.lire_env("apps.env")   # lib_commun (audit 22/12, migration progressive)

def env():
    a = lire_apps()
    return ("# Dérivé de apps.env par diun-preparer.py (600). Jeton ntfy limité au sujet « media ».\n"
            f"DIUN_NOTIF_NTFY_ENDPOINT={a['NTFY_URL_INTERNE']}\nDIUN_NOTIF_NTFY_TOPIC={a['NTFY_TOPIC']}\nDIUN_NOTIF_NTFY_TOKEN={a['NTFY_TOKEN']}\n")

m = sys.argv[1] if len(sys.argv) > 1 else ""
if m == "--simuler":
    print(yml()); a = lire_apps(); print("secrets/diun.env : DIUN_NOTIF_NTFY_ENDPOINT=%s TOPIC=%s TOKEN=<masqué, %d car.>" % (a["NTFY_URL_INTERNE"], a["NTFY_TOPIC"], len(a["NTFY_TOKEN"])))
elif m == "--appliquer":
    for d in (CONF.parent, CONF, DATA):
        d.mkdir(parents=True, exist_ok=True); os.chown(d, UID, GID); os.chmod(d, 0o700)
    e = RACINE / "secrets/diun.env"; e.write_text(env()); os.chmod(e, 0o600)   # d'abord : « compose config » l'exige
    f = CONF / "images.yml"; f.write_text(yml()); os.chown(f, UID, GID); os.chmod(f, 0o600)
    print("écrit :", f, "et", e, "(600)")
elif m == "--retour":
    (RACINE / "secrets/diun.env").unlink(missing_ok=True)
    import shutil; shutil.rmtree(RACINE / "config/diun", ignore_errors=True); print("diun.env et config/diun supprimés")
else:
    sys.exit("usage : --simuler | --appliquer | --retour")
