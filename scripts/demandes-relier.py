#!/usr/bin/env python3
"""Relie Radarr et Sonarr au service media-demandes. Idempotent, aucun secret affiché.
  --simuler   : montre ce qui serait modifié
  --appliquer : (1) connexion Webhook « demandes » (Grab + import) vers http://demandes:8080/webhook/<appli>, authentifiée ;
                (2) connexion « ntfy » : retire l'import (le service envoie « Disponible » avec affiche et boutons, sinon doublon) ;
                (3) connexion « Kodi AM6B+ » : désactive « Nettoyer la bibliothèque » (Clean global) et retire « film/série supprimé » (évite le VideoLibrary.Clean GLOBAL de Radarr/Sonarr :
                    la suppression passe par le service, qui retire la fiche Kodi de façon ciblée)
  --retour    : supprime le Webhook « demandes » et rétablit les déclencheurs d'origine (état d'avant : sauvegardes/media-demandes-20261213/)
"""
import json, os, sys, urllib.request, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc
P = "/srv/media-stack/secrets/"
def env(f):
    return lc.lire_env(P + f)   # lib_commun (audit 22/12, migration progressive)
A, D = env("apps.env"), env("demandes.env")
APPS = {"Radarr": dict(port=7878, cle=A["RADARR_API_KEY"], url="http://demandes:8080/webhook/radarr", grab="onGrab", imp="onDownload",
                       ntfy_off=["onDownload"], kodi_off=["onMovieDelete"]),
        "Sonarr": dict(port=8989, cle=A["SONARR_API_KEY"], url="http://demandes:8080/webhook/sonarr", grab="onGrab", imp="onImportComplete",
                       ntfy_off=["onImportComplete"], kodi_off=["onSeriesDelete"])}
def appel(a, m, c, corps=None):
    r = urllib.request.Request("http://127.0.0.1:%d/api/v3/%s" % (a["port"], c), method=m, data=None if corps is None else json.dumps(corps).encode(),
                               headers={"X-Api-Key": a["cle"], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as f:
            t = f.read(); return json.loads(t) if t else None
    except urllib.error.HTTPError as e:
        print("ERREUR HTTP %s %s %s : %s" % (e.code, m, c, e.read()[:300].decode("utf8", "replace")), file=sys.stderr); sys.exit(1)
def regler(n, off, on=(), nettoyage=None):
    for k in off: n[k] = False
    for k in on: n[k] = True
    if nettoyage is not None:   # « Nettoyer la bibliothèque » de la connexion Kodi = VideoLibrary.Clean GLOBAL (Kodi 21 ignore « directory »)
        for f in n["fields"]:
            if f["name"] == "cleanLibrary": f["value"] = nettoyage
def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("--simuler", "--appliquer", "--retour"): print(__doc__); return 2
    mode = sys.argv[1]
    for nom, a in APPS.items():
        notifs = appel(a, "GET", "notification")
        par = {n["name"]: n for n in notifs}
        print("%s : connexions %s" % (nom, ", ".join(sorted(par))))
        if mode == "--retour":
            if "demandes" in par: appel(a, "DELETE", "notification/%d" % par["demandes"]["id"]); print("  Webhook « demandes » supprimé")
            if "ntfy" in par: n = par["ntfy"]; regler(n, [], a["ntfy_off"]); appel(a, "PUT", "notification/%d" % n["id"], n); print("  ntfy : import rétabli")
            if "Kodi AM6B+" in par: n = par["Kodi AM6B+"]; regler(n, [], a["kodi_off"], True); appel(a, "PUT", "notification/%d" % n["id"], n); print("  Kodi : suppression et nettoyage rétablis")
            continue
        sch = [s for s in appel(a, "GET", "notification/schema") if s["implementation"] == "Webhook"][0]
        n = par.get("demandes", sch)
        n["name"] = "demandes"
        for k in [k for k in n if k.startswith("on") and isinstance(n[k], bool)]: n[k] = k in (a["grab"], a["imp"])
        vals = {"url": a["url"], "method": 1, "username": D["DEMANDES_WEBHOOK_USER"], "password": D["DEMANDES_WEBHOOK_PASSWORD"]}
        for f in n["fields"]:
            if f["name"] in vals: f["value"] = vals[f["name"]]
        n.pop("presets", None)
        print("  Webhook « demandes » : %s + %s -> %s" % (a["grab"], a["imp"], a["url"]))
        if mode == "--simuler":
            print("  ntfy : retire %s ; Kodi : retire %s" % (a["ntfy_off"], a["kodi_off"])); continue
        res = appel(a, "PUT" if "demandes" in par else "POST", "notification" + ("/%d" % n["id"] if "demandes" in par else ""), n)
        print("  enregistré (id %s)" % res["id"])
        if "ntfy" in par: x = par["ntfy"]; regler(x, a["ntfy_off"]); appel(a, "PUT", "notification/%d" % x["id"], x); print("  ntfy : %s retiré" % a["ntfy_off"])
        if "Kodi AM6B+" in par: x = par["Kodi AM6B+"]; regler(x, a["kodi_off"], (), False); appel(a, "PUT", "notification/%d" % x["id"], x); print("  Kodi : %s retiré, « Nettoyer la bibliothèque » désactivé (Clean global ; le nettoyage ciblé de 04:40 le remplace)" % a["kodi_off"])
    return 0
sys.exit(main())
