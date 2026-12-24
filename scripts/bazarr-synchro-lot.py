#!/usr/bin/env python3
"""bazarr-synchro-lot.py : relance, par petits lots etales, la synchronisation Bazarr (« Synchroniser ») des sous-titres FR signales
« desynchro » par le controle d'integrite (config/integrite/etat.json). 22/12/2026, decision de jmorin (« go pour tout »).

Pour chaque sous-titre : copie du .srt d'origine dans sauvegardes/20261222-lots-audit/srt/ (retour arriere), mesure de l'instant du
dernier sous-titre avant / apres, appel PATCH /api/subtitles?action=sync (ffsubsync, reglages Bazarr : decalage max 60 s, cadence,
gss). Un sous-titre n'est tente qu'une fois (resultat « corrige » / « inchange » / « echec » dans config/integrite/synchro-lot.json).
Pas de recherche indexeur, pas de telechargement : lecture locale de l'audio et ecriture du .srt a cote du film.
usage : python3 -I bazarr-synchro-lot.py --etat | --simuler [--n N] | --appliquer [--n N] | --retour
  --appliquer : N sous-titres (defaut 15) puis arret ; minuterie media-bazarr-synchro-lot.timer (une fois par nuit).
  --retour    : remet tous les .srt sauvegardes a leur place (et efface l'etat)."""
import glob, importlib.util, json, os, re, shutil, sys, time, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

PILE = "/srv/media-stack"
ETAT_INTEG = PILE + "/config/integrite/etat.json"
ETAT = PILE + "/config/integrite/synchro-lot.json"
SAUV = PILE + "/sauvegardes/20261222-lots-audit/srt"
BAZARR = "http://127.0.0.1:6767"
PAUSE = 30   # s entre deux synchronisations

def env(nom):
    v = lc.env(nom, fichiers=("apps.env",))   # lib_commun (audit 22/12, migration progressive)
    if not v:
        sys.exit("cle absente")
    return v

def http(base, cle, chemin, methode="GET", entete="X-API-KEY", delai=900):
    r = urllib.request.Request(base + chemin, method=methode, headers={entete: cle})
    with urllib.request.urlopen(r, timeout=delai) as f:
        b = f.read()
    return json.loads(b) if b.strip() else None

def hote(p):
    return p.replace("/data/trident/films", "/srv/media/trident/Films").replace("/data/trident/series", "/srv/media/trident/Séries").replace("/data/library", "/srv/media/library")

def fin_srt():
    sp = importlib.util.spec_from_file_location("integ", PILE + "/scripts/integrite-biblio.py")
    m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m.fin_srt

def liste():
    d = json.load(open(ETAT_INTEG))["res"]
    out = []
    for cle, v in d.items():
        for p in v.get("pb", []):
            if p["cat"] == "desynchro":
                nom = p["texte"].split(" : ")[0]
                out.append({"cle": cle, "type": v["type"], "chemin": v["chemin"], "fin_nom": nom, "titre": v["titre"], "texte": p["texte"]})
                break
    return out

def charger():
    try: return json.load(open(ETAT))
    except (OSError, ValueError): return {}

def sauver(e):
    tmp = ETAT + ".tmp"; json.dump(e, open(tmp, "w"), ensure_ascii=False, indent=1); os.replace(tmp, ETAT)

def resoudre(x, kb, kr, ks, cache):
    """-> (type_bazarr, id_media, chemin_srt_bazarr) ou None."""
    if x["type"] == "movie":
        if "m" not in cache:
            cache["m"] = {m["movieFile"]["id"]: m["id"] for m in http("http://127.0.0.1:7878/api/v3", kr, "/movie", entete="X-Api-Key") if m.get("movieFile")}
        mid = cache["m"].get(int(x["cle"][2:]))
        if not mid: return None
        b = http(BAZARR, kb, f"/api/movies?radarrid%5B%5D={mid}")["data"]
        typ = "movie"
    else:
        eps = http("http://127.0.0.1:8989/api/v3", ks, f"/episode?episodeFileId={int(x['cle'][2:])}", entete="X-Api-Key")
        if not eps: return None
        mid = eps[0]["id"]
        b = http(BAZARR, kb, f"/api/episodes?episodeid%5B%5D={mid}")["data"]
        typ = "episode"
    if not b: return None
    for s in b[0].get("subtitles", []):
        if s.get("path") and s["path"].endswith(x["fin_nom"]) and s.get("code2") == "fr" and not s.get("forced"):
            return typ, mid, s["path"], bool(s.get("hi"))
    return None

def passage(simuler, n):
    kb, kr, ks = env("BAZARR_API_KEY"), env("RADARR_API_KEY"), env("SONARR_API_KEY")
    etat = charger(); fin = fin_srt(); cache = {}
    att = [x for x in liste() if x["cle"] not in etat]
    print(f"{len(att)} sous-titres a traiter, {len(etat)} deja tentes")
    faits = 0
    for x in att:
        if faits >= n: break
        try: r = resoudre(x, kb, kr, ks, cache)
        except Exception as ex: r = None; print("  resolution impossible", x["cle"], type(ex).__name__)
        if not r:
            if not simuler: etat[x["cle"]] = {"etat": "introuvable", "date": time.strftime("%F %T"), "titre": x["titre"]}; sauver(etat)
            print(f"  {x['cle']} {x['titre']} : sous-titre introuvable dans Bazarr (fichier change depuis le controle ?)"); continue
        typ, mid, srt, hi = r; h = hote(srt)
        avant = fin(h)
        print(f"  {x['cle']} {x['titre']} : {os.path.basename(srt)[-40:]} dernier ST a {avant and round(avant)} s" + ("  [simulation]" if simuler else ""))
        faits += 1
        if simuler: continue
        os.makedirs(SAUV, exist_ok=True)
        copie = f"{SAUV}/{x['cle'].replace(':', '')}-{os.path.basename(srt)}"
        shutil.copy2(h, copie)
        q = urllib.parse.urlencode({"action": "sync", "language": "fr", "path": srt, "type": typ, "id": mid, "forced": "False", "hi": str(hi)})
        try:
            http(BAZARR, kb, "/api/subtitles?" + q, "PATCH"); res = "ok"
        except urllib.error.HTTPError as ex: res = f"HTTP {ex.code}"
        except Exception as ex: res = type(ex).__name__
        apres = fin(h)
        duree = None
        m = re.search(r"pour une vid.o de (\d+) h (\d+)|pour une vid.o de (\d+) min", x["texte"])
        if m: duree = int(m.group(1)) * 3600 + int(m.group(2)) * 60 if m.group(1) else int(m.group(3)) * 60
        corrige = res == "ok" and apres is not None and duree and apres <= duree + 30
        etat[x["cle"]] = {"etat": "corrige" if corrige else ("inchange" if res == "ok" else "echec"), "res": res, "avant": avant and round(avant),
                          "apres": apres and round(apres), "duree": duree, "srt": h, "copie": copie, "date": time.strftime("%F %T"), "titre": x["titre"]}
        sauver(etat); print("    ->", etat[x["cle"]]["etat"], res, "apres", apres and round(apres), "s")
        time.sleep(PAUSE)

def bilan():
    e = charger(); tot = len(liste()); c = {}
    for v in e.values(): c[v["etat"]] = c.get(v["etat"], 0) + 1
    print(f"{tot} sous-titres signales ; tentes {len(e)} ; restants {tot - len(e)} ; resultats {c}")

def retour():
    e = charger(); n = 0
    for k, v in e.items():
        if v.get("copie") and os.path.exists(v["copie"]):
            shutil.copy2(v["copie"], v["srt"]); n += 1
    os.replace(ETAT, ETAT + ".retour-" + time.strftime("%Y%m%d-%H%M%S")) if os.path.exists(ETAT) else None
    print(n, ".srt remis")

if __name__ == "__main__":
    a = sys.argv[1:]
    try: os.nice(15)
    except OSError: pass
    n = int(a[a.index("--n") + 1]) if "--n" in a else 15
    if "--etat" in a: bilan()
    elif "--simuler" in a: passage(True, n)
    elif "--appliquer" in a: passage(False, n); bilan()
    elif "--retour" in a: retour()
    else: print(__doc__)
