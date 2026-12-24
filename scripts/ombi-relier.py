#!/usr/bin/env python3
"""Configure Ombi (portail de demandes PWA, SANS serveur média) et le relie à Radarr, Sonarr et ntfy. Idempotent, sans afficher de secret.
  --simuler   : montre l'état et ce qui serait appliqué (aucune écriture)
  --appliquer : assistant (compte administrateur local, étape « serveur média » ignorée), langue/région FR, Radarr, Sonarr, ntfy, auto-approbation
  --retour    : désactive Radarr, Sonarr et ntfy dans Ombi (utilisateurs conservés). Retour complet : voir plan/GUIDE-USAGE.md « Demander un film ou une série ».
Secrets lus dans /srv/media-stack/secrets/apps.env (600). Ombi joint Radarr/Sonarr/ntfy par leurs noms sur media-net.
Choix : Radarr profil « 2160p Remux VO », dossier racine /data/library/movies (AllDebrid, PAS le disque Trident) ;
        Sonarr profil « WEB-DL 2160p VO », dossier racine /data/library/tv (AllDebrid, PAS Trident)."""
import json, sys, time, urllib.request, urllib.error
import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc
ENV = "/srv/media-stack/secrets/apps.env"
OMBI = "http://127.0.0.1:3579"
RADARR_PROFIL, RADARR_RACINE = "2160p Remux VO", "/data/library/movies"
SONARR_PROFIL, SONARR_RACINE = "WEB-DL 2160p VO", "/data/library/tv"
NTFY_URL = "http://ntfy:8080"
MODELES = {  # type de notification -> (sujet, message) en français ; {…} = variables d'Ombi
    0: ("{ApplicationName} : demande reçue, {Title}", "{UserName} a demandé le {Type} « {Title} »."),
    3: ("{ApplicationName} : demande approuvée, {Title}", "La demande « {Title} » est approuvée et part vers Radarr/Sonarr."),
    2: ("{ApplicationName} : {Title} est disponible", "« {Title} » est disponible dans la bibliothèque (Kodi)."),
    12: ("{ApplicationName} : {Title} partiellement disponible", "Une partie de « {Title} » est disponible dans la bibliothèque."),
    6: ("{ApplicationName} : demande refusée, {Title}", "La demande « {Title} » a été refusée."),
}
def lire_env():
    return lc.lire_env(ENV)   # lib_commun (audit 22/12, migration progressive)
def http(base, chemin, methode="GET", corps=None, entetes=None):
    h = {"Content-Type": "application/json"}; h.update(entetes or {})
    r = urllib.request.Request(base + chemin, method=methode, data=None if corps is None else json.dumps(corps).encode(), headers=h)
    try:
        with urllib.request.urlopen(r, timeout=60) as f:
            t = f.read()
            try: return f.status, json.loads(t) if t else None
            except ValueError: return f.status, t.decode("utf8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:300].decode("utf8", "replace")
def ok(st, ou):
    if st >= 300: print("  ERREUR HTTP %s sur %s" % (st, ou), file=sys.stderr); raise SystemExit(1)
def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("--simuler", "--appliquer", "--retour"):
        print("usage : ombi-relier.py --simuler|--appliquer|--retour", file=sys.stderr); return 2
    mode = sys.argv[1]; env = lire_env(); simul = mode == "--simuler"
    u, p = env["MEDIA_WEB_USER"], env["MEDIA_WEB_PASSWORD"]
    for _ in range(30):
        try:
            if http(OMBI, "/api/v1/Status/info")[0] == 200: break
        except OSError: pass
        time.sleep(2)
    else:
        print("Ombi ne répond pas sur 127.0.0.1:3579", file=sys.stderr); return 1
    st, _ = http(OMBI, "/api/v1/token", "POST", {"username": u, "password": p, "rememberMe": False})
    if st != 200:
        print("Compte administrateur « %s » : absent -> %s" % (u, "à créer par l'assistant" if not simul else "sera créé"))
        if simul: return 0
        if mode == "--retour": return 0
        http(OMBI, "/api/v2/wizard/config", "POST", {"applicationName": "Médiathèque"})   # étape « serveur média » : ignorée (jamais appelée)
        st, r = http(OMBI, "/api/v1/Identity/Wizard", "POST", {"username": u, "password": p, "usePlexAdminAccount": False})
        if st != 200 or not r.get("result"): print("  assistant : échec %s %s" % (st, r), file=sys.stderr); return 1
        st, _ = http(OMBI, "/api/v1/token", "POST", {"username": u, "password": p, "rememberMe": False}); ok(st, "token")
    st, r = http(OMBI, "/api/v1/token", "POST", {"username": u, "password": p, "rememberMe": False})
    H = {"Authorization": "Bearer " + r["access_token"]}
    print("Ombi : compte « %s » connecté" % u)
    def ombi(m, c, b=None):
        return http(OMBI, "/api/v1/" + c, m, b, H)
    def arr(port, cle, c):
        return http("http://127.0.0.1:%d" % port, "/api/v3/" + c, "GET", None, {"X-Api-Key": env[cle]})
    # -- Radarr / Sonarr : profils et dossiers racine retrouvés PAR NOM dans les applis (jamais par numéro figé)
    st, pr = arr(7878, "RADARR_API_KEY", "qualityprofile"); ok(st, "radarr/qualityprofile")
    st, rr = arr(7878, "RADARR_API_KEY", "rootfolder"); ok(st, "radarr/rootfolder")
    st, ps = arr(8989, "SONARR_API_KEY", "qualityprofile"); ok(st, "sonarr/qualityprofile")
    st, rs = arr(8989, "SONARR_API_KEY", "rootfolder"); ok(st, "sonarr/rootfolder")
    rp = [x["id"] for x in pr if x["name"] == RADARR_PROFIL]; rd = [x["id"] for x in rr if x["path"] == RADARR_RACINE]
    sp = [x["id"] for x in ps if x["name"] == SONARR_PROFIL]; sd = [x["id"] for x in rs if x["path"] == SONARR_RACINE]
    if not (rp and rd and sp and sd): print("profil ou dossier racine introuvable (Radarr %s/%s, Sonarr %s/%s)" % (rp, rd, sp, sd), file=sys.stderr); return 1
    actif = mode != "--retour"
    print("Radarr : profil « %s » (id %s), dossier %s (id %s) | Sonarr : profil « %s » (id %s), dossier %s (id %s) | actif=%s" %
          (RADARR_PROFIL, rp[0], RADARR_RACINE, rd[0], SONARR_PROFIL, sp[0], SONARR_RACINE, sd[0], actif))
    if simul: print("(simulation : rien écrit)"); return 0
    st, g = ombi("GET", "Settings/Ombi"); ok(st, "Settings/Ombi")
    g["defaultLanguageCode"] = "fr"; g["collectAnalyticData"] = False   # TMDb en français ; aucune télémétrie vers Ombi
    ok(*ombi("POST", "Settings/Ombi", g)[:1], "Settings/Ombi")
    st, c = ombi("GET", "Settings/customization"); ok(st, "customization")
    c["applicationName"] = "Médiathèque"; c["applicationUrl"] = c.get("applicationUrl") or "http://10.0.0.10:3579"
    ombi("POST", "Settings/customization", c)
    base = {"enabled": actif, "ssl": False, "subDir": "", "port": 0, "ip": ""}
    radarr = dict(base, apiKey=env["RADARR_API_KEY"], ip="radarr", port=7878, defaultQualityProfile=str(rp[0]), defaultRootPath=RADARR_RACINE,
                  addOnly=False, minimumAvailability="Released", scanForAvailability=True, prioritizeArrAvailability=True, sendUserTags=False)
    st, cur = ombi("GET", "Settings/Radarr")
    cur["radarr"].update(radarr)
    r1 = ombi("POST", "Settings/Radarr", cur); ok(r1[0], "Settings/Radarr")
    sonarr = dict(base, apiKey=env["SONARR_API_KEY"], ip="sonarr", port=8989, qualityProfile=str(sp[0]), rootPath=str(sd[0]), seasonFolders=True,
                  languageProfile=1, languageProfileAnime=1, addOnly=False, scanForAvailability=True, prioritizeArrAvailability=True, sendUserTags=False)
    st, cur = ombi("GET", "Settings/Sonarr"); cur.update(sonarr)
    r2 = ombi("POST", "Settings/Sonarr", cur); ok(r2[0], "Settings/Sonarr")
    print("Radarr et Sonarr enregistrés dans Ombi")
    # -- ntfy
    st, n = ombi("GET", "Settings/notifications/ntfy"); ok(st, "ntfy")
    n.update(enabled=actif, baseUrl=NTFY_URL, topic=env["NTFY_TOPIC"], authorizationHeader="Bearer " + env["NTFY_TOKEN"], priority=3)
    for t in n["notificationTemplates"]:
        if t["notificationType"] in MODELES:
            t["subject"], t["message"] = MODELES[t["notificationType"]]; t["enabled"] = True
    r3 = ombi("POST", "Settings/notifications/ntfy", n); ok(r3[0], "Settings/notifications/ntfy")
    if actif:
        st, t = http(OMBI, "/api/v1/Tester/ntfy", "POST", {k: v for k, v in n.items() if k != "notificationTemplates"}, H)
        print("ntfy : enregistré ; message de test", "envoyé" if st == 200 and t is True else "ÉCHEC (%s %s)" % (st, t))
    # -- utilisateur parent : langue FR, région FR, droits de demande + approbation automatique
    ok(*ombi("POST", "Identity/language", {"lang": "fr"})[:1], "language")
    ok(*ombi("POST", "Identity/streamingcountry", {"code": "FR"})[:1], "streamingcountry")
    st, moi = ombi("GET", "Identity"); ok(st, "Identity")
    voulus = {"Admin", "RequestMovie", "RequestTv", "AutoApproveMovie", "AutoApproveTv", "PowerUser"}
    for cl in moi["claims"]: cl["enabled"] = cl["value"] in voulus
    moi["streamingCountry"] = "FR"
    if not moi.get("emailAddress"): moi["emailAddress"] = "parent@mediatheque.lan"
    st, rr_ = ombi("PUT", "Identity", moi)
    print("Utilisateur « %s » : langue fr, région FR, droits %s -> %s" % (u, ",".join(sorted(voulus)), "OK" if st == 200 and not (rr_ or {}).get("errors") else "ÉCHEC %s %s" % (st, rr_)))
    return 0
if __name__ == "__main__":
    sys.exit(main())
