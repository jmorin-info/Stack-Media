#!/usr/bin/env python3
"""sante-fichiers.py : suites du tri de la « Santé des fichiers » (chantier sante-fichiers-20261224, demande de jmorin).

Deux actions, toutes deux sur des SOUS-TITRES seulement (aucun fichier vidéo lu autrement qu'en lecture seule, aucun modifié) :

  synchro : sous-titres FR externes signalés « décalés » par le contrôle de nuit (config/integrite/etat.json, niveau « à traiter »)
            1. mesure du calage sur la parole de la piste audio (mesure_sync.py, bibliothèque ffsubsync de l'image Bazarr, conteneur
               sans réseau, montages en lecture seule) ; 2. si le décalage est net (pic de corrélation z >= 5, cadence ou décalage > 1 s)
               ET que le .srt a été posé par Bazarr (historique Bazarr) : copie de l'original, « Synchroniser » de Bazarr (son outil,
               ses réglages), nouvelle mesure ; 3. si la nouvelle mesure n'est pas calée (z >= 5, cadence 1, décalage <= 1 s) :
               l'original est remis aussitôt. Jamais de piste interne, jamais un .srt qui n'est pas de Bazarr.
  bazarr  : recherche Bazarr de sous-titres FR pour les fichiers signalés « ni VF ni sous-titres » (à traiter), fournisseurs DÉJÀ
            configurés, 20 s entre deux recherches, N au plus ; un fichier ajouté à côté d'une vidéo ne remplace rien.

usage : python3 -I sante-fichiers.py synchro --simuler [--n N]     mesure N sous-titres (10) et dit ce qui serait fait ; n'écrit rien
        python3 -I sante-fichiers.py synchro --appliquer [--n N]   N sous-titres (10) au plus
        python3 -I sante-fichiers.py bazarr --simuler [--n N]      liste les N recherches (20) qui seraient lancées
        python3 -I sante-fichiers.py bazarr --appliquer [--n N]    lance N recherches (20, plafond 40)
        python3 -I sante-fichiers.py --etat                        bilan des deux actions
        python3 -I sante-fichiers.py --retour                      remet chaque .srt resynchronisé (s'il n'a pas changé depuis) et met de
                                                                   côté les .srt ajoutés par les recherches (rien n'est effacé)
Pause pendant une lecture sur la box (journal de visionnage local, aucune requête vers la box). Aucun secret affiché."""
import hashlib, json, os, re, shutil, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lib_commun as lc

PILE = "/srv/media-stack"
ICI = os.path.dirname(os.path.abspath(__file__))
ETAT_INTEG = PILE + "/config/integrite/etat.json"
SAUV = "/var/lib/autre-service/sauvegardes/sante-fichiers-20261224"
ETAT = SAUV + "/actions.json"            # resynchronisations (section « synchro »)
ETAT_R = SAUV + "/recherches.json"       # recherches Bazarr (fichier à part : les deux actions peuvent tourner en même temps)
VERROU = SAUV + "/.verrou-"
SRT_SAUV = SAUV + "/srt"
VISION = PILE + "/config/demandes/data/visionnage/etat.json"
BAZARR = "http://127.0.0.1:6767/api"
IMAGE_BAZARR = "lscr.io/linuxserver/bazarr:1.6.2"
PAUSE_SYNCHRO, PAUSE_RECHERCHE, PLAFOND_RECHERCHE = 10, 20, 40
RACINES = [("/data/library/", "/srv/media/library/"), ("/data/trident/films/", "/srv/media/trident/Films/"),
           ("/data/trident/series/", "/srv/media/trident/Séries/")]
INTERDITS = re.compile(r"dossier priv|/photos/|(^|/)\.\.(/|$)", re.I)


def hote(p):
    for a, h in RACINES:
        if (p or "").startswith(a):
            return h + p[len(a):]
    return None


def lire(p, defaut):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def ecrire(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def empreinte(p):
    try:
        with open(p, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def lecture_box():
    e = (lire(VISION, {}) or {}).get("lecture") or {}
    return bool(e.get("en_cours")) and not e.get("pause") and time.time() - (e.get("maj") or 0) < 3 * 3600


def attendre_box():
    while lecture_box():
        time.sleep(30)


def cle_api(nom):
    v = lc.env(nom, fichiers=("apps.env",))
    if not v:
        sys.exit("clé %s absente" % nom)
    return v


def http(url, cle, entete="X-API-KEY", methode="GET", delai=600):
    r = urllib.request.Request(url, method=methode, headers={entete: cle})
    with urllib.request.urlopen(r, timeout=delai) as f:
        b = f.read()
    return json.loads(b) if b.strip() else None


# ---------------------------------------------------------------- mesure du calage
def mesurer(video, srt):
    """-> dict (z0, z_best, r_best, dec_best…) ou {"erreur": …}. Conteneur sans réseau, lecture seule, priorité basse."""
    cmd = ["nice", "-n", "19", "ionice", "-c3", "timeout", "900", "docker", "run", "--rm", "--network", "none", "--user", "985:966",
           "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only", "--tmpfs", "/tmp:size=64m", "--memory", "2g",
           "--cpus", "2", "--cpu-shares", "64", "--blkio-weight", "10", "--pids-limit", "64",
           "-v", "/srv/media/library:/data/library:ro,rslave", "-v", "/srv/media/debrid:/mnt/debrid:ro,rslave",
           "-v", "/srv/media/trident/Films:/data/trident/films:ro", "-v", "/srv/media/trident/Séries:/data/trident/series:ro",
           "-v", ICI + "/mesure_sync.py:/mesure_sync.py:ro", "-e", "PYTHONPATH=/app/bazarr/bin/libs", "-e", "HOME=/tmp",
           "--entrypoint", "/lsiopy/bin/python3", IMAGE_BAZARR, "/mesure_sync.py", video, srt, ""]
    p = subprocess.run(cmd, capture_output=True, text=True)
    m = re.search(r"RESULTAT (\{.*\})", p.stdout + p.stderr)
    return json.loads(m.group(1)) if m else {"erreur": (p.stdout + p.stderr)[-200:]}


def verdict(m):
    if "erreur" in m:
        return "erreur"
    if m["z_best"] < 5:
        return "indetermine"          # aucun calage net : sous-titre d'une autre version (ou parole trop peu détectable)
    if m["r_best"] == 1.0 and abs(m["dec_best"]) <= 1.0:
        return "cale"
    return "decale"


# ---------------------------------------------------------------- Bazarr : qui a posé quoi, identifiants
def poses_par_bazarr(kb):
    poses = set()
    for genre in ("episodes", "movies"):
        for h in (http("%s/%s/history?start=0&length=100000" % (BAZARR, genre), kb) or {}).get("data") or []:
            if h.get("action") in (1, 2, 3) and h.get("subtitles_path"):
                poses.add(h["subtitles_path"])
    return poses


def ids_bazarr(cle, kb, kr, ks, cache):
    """cle m:<movieFileId> / e:<episodeFileId> -> (type, id Bazarr, id série, liste des sous-titres Bazarr) ou None."""
    if cle.startswith("m:"):
        if "m" not in cache:
            cache["m"] = {m["movieFile"]["id"]: m["id"] for m in http("http://127.0.0.1:7878/api/v3/movie", kr, "X-Api-Key") if m.get("movieFile")}
        mid = cache["m"].get(int(cle[2:]))
        if not mid:
            return None
        d = (http("%s/movies?radarrid%%5B%%5D=%d" % (BAZARR, mid), kb) or {}).get("data") or []
        return ("movie", mid, None, (d[0].get("subtitles") or []) if d else [])
    eps = http("http://127.0.0.1:8989/api/v3/episode?episodeFileId=%d" % int(cle[2:]), ks, "X-Api-Key") or []
    if not eps:
        return None
    eid, sid = eps[0]["id"], eps[0]["seriesId"]
    d = (http("%s/episodes?episodeid%%5B%%5D=%d" % (BAZARR, eid), kb) or {}).get("data") or []
    return ("episode", eid, sid, (d[0].get("subtitles") or []) if d else [])


def a_traiter(cat):
    etat = lire(ETAT_INTEG, {})
    out = []
    for cle, r in sorted((etat.get("res") or {}).items()):
        for p in r.get("pb") or []:
            if p.get("cat") == cat and p.get("niveau", "a-traiter") == "a-traiter":
                out.append((cle, r, p))
                break
    # intelligence-20261224 : ce qui sera regardé bientôt passe d'abord ; le reste garde l'ordre d'avant (clé)
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/qualite")
        import qualite_lib as Q
        bt = Q.bientot("sante-fichiers")
        out.sort(key=lambda x: Q.rang_bientot(bt, None, ("film-%s" if x[1].get("type") == "movie" else "serie-%s") % x[1].get("tmdb")))
    except Exception:
        pass
    return out


# ---------------------------------------------------------------- synchro
def synchro(appliquer, n):
    act = lire(ETAT, {"synchro": {}, "bazarr": {}})
    kb, kr, ks = cle_api("BAZARR_API_KEY"), cle_api("RADARR_API_KEY"), cle_api("SONARR_API_KEY")
    poses = poses_par_bazarr(kb)
    cache, faits = {}, 0
    liste = [(c, r, p) for c, r, p in a_traiter("desynchro") if c not in act["synchro"]]
    print("%d sous-titres décalés à traiter, %d déjà vus par ce chantier" % (len(liste), len(act["synchro"])))
    for cle, r, p in liste:
        if faits >= n:
            break
        nom = p.get("fichier_st")
        if not nom:      # ancien format (avant le 24/12) : nom tronqué à 40 caractères -> le seul .srt FR du fichier qui finit ainsi
            base = os.path.splitext(os.path.basename(r["chemin"]))[0]
            d = os.path.dirname(hote(r["chemin"]) or "")
            fin = p["texte"].split(" : ")[0]
            try:
                c = [x for x in os.listdir(d) if x.startswith(base) and x.endswith(fin) and x.lower().endswith(".srt")]
            except OSError:
                c = []
            nom = c[0] if len(c) == 1 else None
        if not nom:
            continue
        srt_c = os.path.join(os.path.dirname(r["chemin"]), nom)
        srt_h = hote(srt_c)
        if not srt_h or INTERDITS.search(srt_h) or not os.path.isfile(srt_h) or os.path.islink(srt_h):
            continue
        attendre_box()
        faits += 1
        e = {"titre": r["titre"], "srt": srt_h, "date": time.strftime("%F %T")}
        if srt_c not in poses:
            e["etat"] = "non posé par la pile (laissé tel quel)"
            print("  %-45s %s" % (r["titre"][:45], e["etat"]))
            if appliquer:
                act["synchro"][cle] = e
                ecrire(ETAT, act)
            continue
        av = mesurer(r["chemin"], srt_c)
        e["avant"], e["verdict_avant"] = av, verdict(av)
        if e["verdict_avant"] != "decale":
            e["etat"] = {"cale": "déjà calé (faux signalement)", "indetermine": "aucun calage net : sous-titre d'une autre version (à rechercher)",
                         "erreur": "mesure impossible"}[e["verdict_avant"]]
        elif not appliquer:
            e["etat"] = "serait resynchronisé (cadence %s, décalage %s s)" % (av["r_best"], av["dec_best"])
        else:
            ids = ids_bazarr(cle, kb, kr, ks, cache)
            st = next((s for s in (ids[3] if ids else []) if s.get("path") == srt_c and not s.get("forced")), None)
            if not st:
                e["etat"] = "inconnu de Bazarr (laissé tel quel)"
            else:
                os.makedirs(SRT_SAUV, exist_ok=True)
                copie = os.path.join(SRT_SAUV, cle.replace(":", "") + "-" + nom)
                if not os.path.exists(copie):        # la PREMIÈRE copie est l'original : jamais écrasée par un nouvel essai
                    shutil.copy2(srt_h, copie)
                e["copie"], e["empreinte_avant"] = copie, empreinte(srt_h)
                q = urllib.parse.urlencode({"action": "sync", "language": st.get("code2") or "fr", "path": srt_c, "type": ids[0], "id": ids[1],
                                            "forced": "False", "hi": str(bool(st.get("hi")))})
                try:
                    http(BAZARR + "/subtitles?" + q, kb, methode="PATCH", delai=900)
                    e["bazarr"] = "ok"
                except Exception as ex:
                    e["bazarr"] = getattr(ex, "code", None) or type(ex).__name__
                for _ in range(18):          # Bazarr écrit le fichier peu après sa réponse
                    if empreinte(srt_h) != e["empreinte_avant"]:
                        break
                    time.sleep(5)
                ap = mesurer(r["chemin"], srt_c)
                e["apres"], e["verdict_apres"] = ap, verdict(ap)
                if e["verdict_apres"] == "cale" and ap.get("z0", 0) >= 5:
                    e["etat"], e["empreinte_apres"] = "corrigé", empreinte(srt_h)
                else:
                    shutil.copy2(copie, srt_h)          # le contrôle n'est pas bon : l'original revient aussitôt
                    e["etat"] = "échec : original remis (%s)" % e["verdict_apres"]
            time.sleep(PAUSE_SYNCHRO)
        print("  %-45s %s" % (r["titre"][:45], e["etat"]), flush=True)
        if appliquer:
            act["synchro"][cle] = e
            ecrire(ETAT, act)
    if not appliquer:
        print("[simulation] aucun sous-titre modifié")


# ---------------------------------------------------------------- recherches Bazarr
def recherches(appliquer, n):
    n = min(n, PLAFOND_RECHERCHE)
    act = {"bazarr": lire(ETAT_R, {})}
    kb, kr, ks = cle_api("BAZARR_API_KEY"), cle_api("RADARR_API_KEY"), cle_api("SONARR_API_KEY")
    cache, faits = {}, 0
    liste = [(c, r, p) for c, r, p in a_traiter("sous-titres") if c not in act["bazarr"]]
    print("%d fichiers sans VF ni sous-titres FR/EN à traiter, %d déjà cherchés par ce chantier ; %d recherche(s) maintenant"
          % (len(liste), len(act["bazarr"]), min(n, len(liste))))
    for cle, r, p in liste[:n]:
        attendre_box()
        print("  %s" % r["titre"], flush=True)
        if not appliquer:
            continue
        t0 = time.time()
        e = {"titre": r["titre"], "date": time.strftime("%F %T")}
        try:
            ids = ids_bazarr(cle, kb, kr, ks, cache)
            if not ids:
                e["etat"] = "inconnu de Bazarr"
            else:
                avant = {s.get("path") for s in ids[3] if s.get("path")}
                if ids[0] == "movie":
                    q = urllib.parse.urlencode({"radarrid": ids[1], "language": "fr", "forced": "False", "hi": "False"})
                    http(BAZARR + "/movies/subtitles?" + q, kb, methode="PATCH", delai=600)
                else:
                    q = urllib.parse.urlencode({"seriesid": ids[2], "episodeid": ids[1], "language": "fr", "forced": "False", "hi": "False"})
                    http(BAZARR + "/episodes/subtitles?" + q, kb, methode="PATCH", delai=600)
                apres = ids_bazarr(cle, kb, kr, ks, cache)
                neufs = [s.get("path") for s in (apres[3] if apres else []) if s.get("path") and s["path"] not in avant and s.get("code2") == "fr"]
                e["etat"], e["ajoutes"] = ("trouvé" if neufs else "rien trouvé"), [hote(x) for x in neufs]
        except Exception as ex:
            e["etat"] = "erreur %s" % (getattr(ex, "code", None) or type(ex).__name__)
        print("    -> %s" % e["etat"], flush=True)
        act["bazarr"][cle] = e
        ecrire(ETAT_R, act["bazarr"])
        faits += 1
        if faits < min(n, len(liste)):
            time.sleep(max(0, PAUSE_RECHERCHE - (time.time() - t0)))
    if not appliquer:
        print("[simulation] aucune recherche lancée")


def bilan():
    act = {"synchro": lire(ETAT, {}).get("synchro", {}), "bazarr": lire(ETAT_R, {})}
    for k in ("synchro", "bazarr"):
        c = {}
        for v in act.get(k, {}).values():
            et = v.get("etat", "?").split(" (")[0].split(" :")[0]
            c[et] = c.get(et, 0) + 1
        print("%s : %d traités ; %s" % (k, len(act.get(k, {})), ", ".join("%s %d" % kv for kv in sorted(c.items(), key=lambda kv: -kv[1]))))


def retour():
    act = {"synchro": lire(ETAT, {}).get("synchro", {}), "bazarr": lire(ETAT_R, {})}
    n = s = 0
    for cle, e in act.get("synchro", {}).items():
        if e.get("etat") == "corrigé" and e.get("copie") and os.path.exists(e["copie"]):
            if empreinte(e["srt"]) == e.get("empreinte_apres"):
                shutil.copy2(e["copie"], e["srt"]); n += 1
            else:
                print("  %s : le sous-titre a changé depuis (Bazarr ?) : laissé tel quel, original dans %s" % (e["titre"], e["copie"]))
    mis = os.path.join(SAUV, "retour-ajoutes-" + time.strftime("%Y%m%d-%H%M%S"))
    for cle, e in act.get("bazarr", {}).items():
        for p in e.get("ajoutes") or []:
            if p and os.path.isfile(p):
                os.makedirs(mis, exist_ok=True)
                shutil.move(p, os.path.join(mis, cle.replace(":", "") + "-" + os.path.basename(p))); s += 1
    for f in (ETAT, ETAT_R):
        if os.path.exists(f):
            os.replace(f, f + ".retour-" + time.strftime("%Y%m%d-%H%M%S"))
    print("%d sous-titre(s) remis à l'original ; %d sous-titre(s) ajouté(s) mis de côté dans %s" % (n, s, mis))
    print("Bazarr ne connaît plus les fichiers mis de côté au prochain balayage de disque (« Analyser le disque » sur le titre pour l'immédiat).")


def main(a):
    try:
        os.nice(15)
    except OSError:
        pass
    n = int(a[a.index("--n") + 1]) if "--n" in a else None
    if "--retour" in a:
        return retour() or 0
    if "--etat" in a:
        return bilan() or 0
    if "--appliquer" in a and a[:1] in (["synchro"], ["bazarr"]):
        import fcntl
        os.makedirs(SAUV, exist_ok=True)
        global _V
        _V = open(VERROU + a[0], "w")
        try:
            fcntl.flock(_V, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("un passage « %s » tourne déjà : rien lancé" % a[0])
            return 2
    if a[:1] == ["synchro"] and ("--simuler" in a or "--appliquer" in a):
        return synchro("--appliquer" in a, n or 10) or 0
    if a[:1] == ["bazarr"] and ("--simuler" in a or "--appliquer" in a):
        return recherches("--appliquer" in a, n or 20) or 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
