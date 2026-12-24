#!/usr/bin/python3 -I
# -*- coding: utf-8 -*-
"""Fenêtre nocturne de Trailarr (13/12/2026).

--ouvrir   : (01:00, media-trailarr-ouvrir.timer) synchronise la surveillance puis autorise les téléchargements.
--fermer   : (04:15, media-trailarr-fermer.timer) annule le téléchargement en cours et remet Trailarr en pause.
--etat     : affiche l'état (lecture seule).
--simuler  : avec --ouvrir / --fermer, affiche ce qui serait fait sans rien écrire.

Règles (décision jmorin) :
 - seuls les FILMS sont surveillés : bibliothèque AllDebrid (/data/library/movies, pool WD) et films du Trident ;
   les bandes-annonces des films du Trident vont sur le POOL : /srv/media/library/trailers-trident/<film>/ (dossier « fantôme »
   monté dans Trailarr sous /data/trident/films) ; le disque Trident lui-même n'est JAMAIS monté ni écrit (vérifié : sinon refus) ;
 - les séries ne sont pas surveillées (Kodi ne lit pas de bande-annonce locale de série) ;
 - refus d'ouvrir si le pool a moins de 100 Go libres.
Aucun secret affiché : les identifiants sont lus dans secrets/apps.env (600).
"""
import json, os, shutil, subprocess, sys, urllib.request, urllib.error, http.cookiejar
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

BASE = "http://127.0.0.1:7889"
ENV = "/srv/media-stack/secrets/apps.env"
POOL = "/srv/media/library"
LIB_PREFIX = "/data/library/movies/"
TRI_PREFIX = "/data/trident/films/"
FANTOMES = "/srv/media/library/trailers-trident"
MIN_LIBRE_GO = 100
SIMULER = "--simuler" in sys.argv


def lire_env():
    return lc.lire_env(ENV)   # lib_commun (audit 22/12, migration progressive)


cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def appel(m, p, body=None):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"} if body is not None else {}
    r = urllib.request.Request(BASE + p, data=data, method=m, headers=h)
    t = op.open(r, timeout=60).read().decode()
    try:
        return json.loads(t)
    except ValueError:
        return t


def connexion():
    e = lire_env()
    appel("POST", "/api/v1/auth/login", {"username": e["MEDIA_WEB_USER"], "password": e["MEDIA_WEB_PASSWORD"]})


def trident_monte():
    out = subprocess.run(["docker", "inspect", "-f", "{{range .Mounts}}{{.Source}} {{.Destination}}\n{{end}}", "media-trailarr"],
                         capture_output=True, text=True, check=True).stdout
    # source sur le disque Trident (/srv/media/trident…) : interdit ; la destination « /data/trident/films » est le dossier fantôme du pool
    return [l for l in out.splitlines() if l.split(" ")[0].startswith("/srv/media/trident") or "/mnt/" in l.split(" ")[0] and "trident" in l.split(" ")[0].lower()]


def reglage(cle, valeur):
    print(f"réglage {cle} = {valeur}" + (" (simulé)" if SIMULER else ""))
    if not SIMULER:
        appel("PUT", "/api/v1/settings/update", {"key": cle, "value": valeur})


def fantome(nom):
    import os
    d = os.path.join(FANTOMES, nom)
    if nom and "/" not in nom and not os.path.isdir(d):
        print("dossier fantôme :", nom + (" (simulé)" if SIMULER else ""))
        if not SIMULER:
            os.mkdir(d); os.chmod(d, 0o775); shutil.chown(d, "media", "media")


def synchroniser():
    modif = 0
    for m in appel("GET", "/api/v1/media/all_raw"):
        dossier = (m.get("folder_path") or "") + "/"
        trident = bool(m["is_movie"]) and dossier.startswith(TRI_PREFIX)
        if trident:
            fantome(dossier[len(TRI_PREFIX):].rstrip("/"))
        voulu = bool(m["is_movie"]) and ((dossier.startswith(LIB_PREFIX) and bool(m.get("media_exists"))) or trident)   # Trident : dossier fantôme, le fichier film n'est pas visible
        if bool(m["monitor"]) != voulu:
            modif += 1
            print(f"surveillance {'ON ' if voulu else 'OFF'} : {m['title']} ({m['folder_path']})" + (" (simulé)" if SIMULER else ""))
            if not SIMULER:
                appel("POST", f"/api/v1/media/{m['id']}/monitor?monitor={'true' if voulu else 'false'}")
    print(f"surveillance : {modif} changement(s)")


def etat():
    s = appel("GET", "/api/v1/settings/")
    med = appel("GET", "/api/v1/media/all_raw")
    surv = [m for m in med if m["monitor"]]
    print(f"monitor_enabled={s['monitor_enabled']} downloads_enabled={s['downloads_enabled']} ; surveillés={len(surv)} :")
    for m in surv:
        print("  -", m["title"], m["folder_path"])
    print("Trident monté dans le conteneur :", trident_monte() or "non")
    libre = shutil.disk_usage(POOL).free / 2**30
    print(f"pool libre : {libre:.0f} Go")


def main():
    if "--etat" in sys.argv:
        connexion(); etat(); return 0
    if "--ouvrir" in sys.argv:
        t = trident_monte()
        if t:
            print("REFUS : le Trident est monté dans media-trailarr :", t, file=sys.stderr); return 2
        libre = shutil.disk_usage(POOL).free / 2**30
        if libre < MIN_LIBRE_GO:
            print(f"REFUS : pool à {libre:.0f} Go libres (< {MIN_LIBRE_GO})", file=sys.stderr); return 2
        connexion(); synchroniser()
        reglage("monitor_enabled", True); reglage("downloads_enabled", True)
        if not SIMULER:
            for t in appel("GET", "/api/v1/tasks/"):
                if t.get("name", t.get("task_name", "")) == "Download Missing Trailers":
                    appel("POST", f"/api/v1/tasks/{t['id']}/run"); print("tâche « Download Missing Trailers » lancée")
        return 0
    if "--fermer" in sys.argv:
        connexion()
        reglage("downloads_enabled", False); reglage("monitor_enabled", False)
        if not SIMULER:
            for j in appel("GET", "/api/v1/jobs/"):
                if j.get("task_name") == "Download Missing Trailers" and j.get("status") in ("running", "scheduled", "pending", "started"):
                    if j.get("status") != "scheduled":
                        print("annulation du job", j["id"], j["status"]); appel("POST", f"/api/v1/jobs/{j['id']}/cancel")
        return 0
    print(__doc__); return 1


if __name__ == "__main__":
    sys.exit(main())
