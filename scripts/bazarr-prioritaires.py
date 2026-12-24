#!/usr/bin/env python3
"""bazarr-prioritaires.py : cherche en priorite les sous-titres FR des series que jmorin regarde en ce moment (22/12/2026).

Series « en cours » : (a) un episode vu dans les 30 derniers jours (historique Kodi, VideoLibrary.GetEpisodes lastplayed, lecture seule ;
box injoignable : repli sur les ancres memorisees puis sur l'historique Sonarr) ; (b) series suivies en diffusion (Sonarr) avec un episode
sorti dans les 14 derniers jours. Par serie : les 3 episodes suivants a regarder d'abord, puis le reste de la saison en cours, uniquement
les episodes disponibles (fichier present) sans sous-titre francais (aucun FR non force, y compris pistes integrees : on ne remplace jamais).
Recherche Bazarr (PATCH /api/episodes/subtitles, fr, non force, non malentendant) une par une, espacee de 20 s, plafond 30 par passage.
Un episode cherche depuis moins de 24 h n'est pas relance. Etat : /var/lib/media-bazarr-prio/etat.json. ntfy court seulement si un
sous-titre est trouve pour un episode « suivant a regarder ».
usage : python3 -I bazarr-prioritaires.py --etat | --simuler [--n N] | --appliquer [--n N]"""
import json, os, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
from datetime import date, datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

DOSSIER = "/var/lib/media-bazarr-prio"
ETAT = DOSSIER + "/etat.json"
JOURNAL = DOSSIER + "/prio.log"
BAZARR, SONARR = "http://127.0.0.1:6767", "http://127.0.0.1:8989/api/v3"
PAUSE, PLAFOND, SILENCE = 20, 30, 24 * 3600
JOURS_VU, JOURS_SORTIE, NB_SUIVANTS = 30, 14, 3

def cle(nom):
    v = lc.env(nom, fichiers=("apps.env",))
    if not v: sys.exit("cle absente : " + nom)
    return v

def http(base, k, chemin, entete, methode="GET", delai=300):
    r = urllib.request.Request(base + chemin, method=methode, headers={entete: k})
    with urllib.request.urlopen(r, timeout=delai) as f:
        b = f.read()
    return json.loads(b) if b.strip() else None

def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()

def log(m): lc.journal(m, JOURNAL)

def charger():
    try: return json.load(open(ETAT))
    except (OSError, ValueError): return {"ep": {}, "ancres": {}, "resume": {}}

def sauver(e):
    os.makedirs(DOSSIER, mode=0o700, exist_ok=True)
    tmp = ETAT + ".tmp"; json.dump(e, open(tmp, "w"), ensure_ascii=False, indent=1); os.replace(tmp, ETAT)

def a_fr(ep):
    """Sous-titre francais non force deja la (fichier ou piste integree) : on n'y touche pas."""
    return any(s.get("code2") == "fr" and not s.get("forced") for s in ep.get("subtitles", []))

# ---------------------------------------------------------------- series en cours
def hotes_kodi():
    if lc.box_absente():          # box-absence-20261224 : pause d'absence, aucune requête (= box injoignable)
        return []
    h = lc.kodi_hote(); sec = lc.env("COREELEC_HOST_SECOURS", fichiers=("media.env",))
    return [h] + ([sec + ":8080"] if sec and not h.startswith(sec) else [])

def vus_kodi():
    """-> {tvdb: (saison, episode, titre)} ancres des series vues depuis 30 j, ou None si la box ne repond pas."""
    for h in hotes_kodi():
        try:
            r = lc.rpc("VideoLibrary.GetEpisodes", {"properties": ["showtitle", "season", "episode", "lastplayed", "tvshowid"],
                       "filter": {"field": "lastplayed", "operator": "inthelast", "value": "%d days" % JOURS_VU}}, hote=h, timeout=10)
            t = lc.rpc("VideoLibrary.GetTVShows", {"properties": ["title", "uniqueid"]}, hote=h, timeout=20)
        except Exception as ex:
            log("Kodi %s injoignable (%s)" % (h, type(ex).__name__)); continue
        ids = {s["tvshowid"]: s for s in t.get("tvshows", [])}
        out = {}
        for e in (r or {}).get("episodes", []):
            s = ids.get(e["tvshowid"], {}); tvdb = str(s.get("uniqueid", {}).get("tvdb", ""))
            k = tvdb or "t:" + norm(e["showtitle"])
            if e["season"] <= 0: continue
            if k not in out or (e["season"], e["episode"]) > out[k][:2]:
                out[k] = (e["season"], e["episode"], e["showtitle"])
        return out
    return None

def vus_sonarr(sonarr_series, ks):
    """Repli : series dont un episode a ete importe (historique Sonarr) dans les 30 derniers jours -> {tvdb: None} (pas d'ancre)."""
    h = http(SONARR, ks, "/history?page=1&pageSize=500&sortKey=date&sortDirection=descending", "X-Api-Key")
    lim = (datetime.utcnow() - timedelta(days=JOURS_VU)).strftime("%Y-%m-%dT%H:%M:%S")
    out = {}
    for r in h.get("records", []):
        if r["date"] < lim: break
        if r.get("eventType") in ("downloadFolderImported", "grabbed") and r["seriesId"] in sonarr_series:
            out[str(sonarr_series[r["seriesId"]]["tvdbId"])] = None
    return out

def en_diffusion(ks):
    """Series suivies en diffusion avec un episode (fichier present) sorti dans les 14 derniers jours -> {sonarrSeriesId: {(s,e)}}."""
    d1, d0 = date.today(), date.today() - timedelta(days=JOURS_SORTIE)
    cal = http(SONARR, ks, "/calendar?start=%s&end=%s&unmonitored=true&includeSeries=true" % (d0, d1 + timedelta(days=1)), "X-Api-Key")
    out = {}
    for e in cal or []:
        s = e.get("series", {})
        if e.get("hasFile") and s.get("monitored") and s.get("status") == "continuing" and e["seasonNumber"] > 0:
            out.setdefault(e["seriesId"], set()).add((e["seasonNumber"], e["episodeNumber"]))
    return out

# ---------------------------------------------------------------- plan
def plan(etat, kb, ks):
    sonarr = {s["id"]: s for s in http(SONARR, ks, "/series", "X-Api-Key")}
    par_tvdb = {str(s["tvdbId"]): s["id"] for s in sonarr.values() if s.get("tvdbId")}
    par_titre = {}
    for s in sonarr.values():
        for t in [s["title"]] + [a["title"] for a in s.get("alternateTitles", [])]: par_titre.setdefault(norm(t), s["id"])
    source = "kodi"
    vus = vus_kodi()
    if vus is None:
        source = "sonarr (box injoignable)"
        vus = {k: tuple(v) if v else None for k, v in etat.get("ancres", {}).items()}
        vus = {k: v for k, v in vus.items()}
        for k in vus_sonarr(sonarr, ks): vus.setdefault(k, None)
    else:
        etat["ancres"] = {k: list(v) for k, v in vus.items()}
    enc = {}   # sid -> {"ancre": (s,e)|None, "recents": set}
    for k, v in vus.items():
        sid = par_tvdb.get(k) or (par_titre.get(k[2:]) if k.startswith("t:") else None)
        if sid is None and v and len(v) > 2: sid = par_titre.get(norm(v[2]))
        if sid is None: log("serie vue non retrouvee dans Sonarr : %s" % (v[2] if v and len(v) > 2 else k)); continue
        enc[sid] = {"ancre": tuple(v[:2]) if v else None, "recents": set(), "raison": "vue"}
    for sid, eps in en_diffusion(ks).items():
        enc.setdefault(sid, {"ancre": None, "recents": set(), "raison": "diffusion"})["recents"] |= eps
    bz = {s["sonarrSeriesId"] for s in http(BAZARR, kb, "/api/series?start=0&length=-1", "X-API-KEY")["data"]}
    suivants, restes, series = [], [], []
    for sid, c in enc.items():
        if sid not in bz: continue
        titre = sonarr[sid]["title"]
        eps = http(BAZARR, kb, "/api/episodes?seriesid%5B%5D=" + str(sid), "X-API-KEY")["data"]
        eps = sorted([e for e in eps if e.get("path") and e["season"] > 0], key=lambda e: (e["season"], e["episode"]))
        if not eps: continue
        anc = c["ancre"]
        if anc:
            apres = [e for e in eps if (e["season"], e["episode"]) > anc]
            nxt = apres[:NB_SUIVANTS]
        else:
            nxt = [e for e in eps if (e["season"], e["episode"]) in c["recents"]]
            if not nxt:   # repli sans ancre : premiers episodes sans FR de la saison la plus recente
                s_max = max(e["season"] for e in eps); nxt = [e for e in eps if e["season"] == s_max and not a_fr(e)][:NB_SUIVANTS]
            apres = nxt
        ids_n = {e["sonarrEpisodeId"] for e in nxt}
        nxt += [e for e in eps if (e["season"], e["episode"]) in c["recents"] and e["sonarrEpisodeId"] not in ids_n and (not anc or (e["season"], e["episode"]) > anc)]
        ids_n = {e["sonarrEpisodeId"] for e in nxt}
        s_cours = max([e["season"] for e in nxt] + ([anc[0]] if anc else []) or [0])
        rest = [e for e in eps if e["season"] == s_cours and e["sonarrEpisodeId"] not in ids_n and (not anc or (e["season"], e["episode"]) > anc)]
        def item(e, role):
            return {"sid": sid, "eid": e["sonarrEpisodeId"], "serie": titre, "code": "S%02dE%02d" % (e["season"], e["episode"]), "role": role}
        sn = [item(e, "suivant") for e in nxt if not a_fr(e)]
        rs = [item(e, "reste") for e in rest if not a_fr(e)]
        suivants += sn; restes += rs
        series.append((titre, c["raison"], anc, len(sn), len(rs)))
    return source, series, suivants + restes

def candidats(liste, etat):
    maintenant = time.time(); out, ignores = [], 0
    for x in liste:
        d = etat["ep"].get(str(x["eid"]))
        if d and maintenant - d["t"] < SILENCE: ignores += 1; continue
        out.append(x)
    return out, ignores

# ---------------------------------------------------------------- execution
def passage(simuler, n):
    kb, ks = cle("BAZARR_API_KEY"), cle("SONARR_API_KEY")
    etat = charger()
    source, series, liste = plan(etat, kb, ks)
    log("series en cours (%s) : %d" % (source, len(series)))
    for titre, raison, anc, ns, nr in sorted(series):
        log("  %s [%s]%s : %d suivants, %d reste de saison sans FR" % (titre, raison, " apres S%02dE%02d" % anc if anc else "", ns, nr))
    cand, ign = candidats(liste, etat)
    log("%d episodes sans FR, %d ignores (cherches depuis moins de 24 h), %d a chercher (plafond %d)%s" % (len(liste), ign, len(cand), n, "  [simulation]" if simuler else ""))
    if simuler:
        for x in cand[:n]: log("  chercherait %s %s (%s)" % (x["serie"], x["code"], x["role"]))
        return
    trouves, rien, erreurs = [], [], []
    for i, x in enumerate(cand[:n]):
        debut = time.time()
        q = urllib.parse.urlencode({"seriesid": x["sid"], "episodeid": x["eid"], "language": "fr", "forced": "False", "hi": "False"})
        res = "ok"
        try: http(BAZARR, kb, "/api/episodes/subtitles?" + q, "X-API-KEY", "PATCH", delai=600)
        except urllib.error.HTTPError as ex: res = "HTTP %d" % ex.code
        except Exception as ex: res = type(ex).__name__
        # la recherche Bazarr se termine en tache de fond : on attend l'apparition du .fr.srt (60 s au plus)
        ok, t0 = False, time.time()
        while True:
            try:
                ep = http(BAZARR, kb, "/api/episodes?episodeid%5B%5D=" + str(x["eid"]), "X-API-KEY")["data"][0]
                ok = any(s.get("code2") == "fr" and not s.get("forced") and s.get("path") for s in ep.get("subtitles", []))
            except Exception: ok = False
            if ok or time.time() - t0 > 60: break
            time.sleep(5)
        etat["ep"][str(x["eid"])] = {"t": time.time(), "date": time.strftime("%F %T"), "res": "trouve" if ok else "rien", "serie": x["serie"], "code": x["code"], "role": x["role"]}
        sauver(etat)
        (trouves if ok else rien).append(x)
        log("  %s %s (%s) : %s%s" % (x["serie"], x["code"], x["role"], "TROUVE" if ok else "pas encore disponible", "" if res == "ok" or ok else " [" + res + "]"))
        if i < min(n, len(cand)) - 1: time.sleep(max(0, PAUSE - (time.time() - debut)))
    etat["resume"] = {"date": time.strftime("%F %T"), "source": source, "series": len(series), "cherches": len(trouves) + len(rien),
                      "trouves": ["%s %s" % (x["serie"], x["code"]) for x in trouves], "pas_encore": ["%s %s" % (x["serie"], x["code"]) for x in rien],
                      "restants": max(0, len(cand) - n)}
    sauver(etat)
    log("resume : %d trouves, %d pas encore disponibles, %d restants pour un prochain passage" % (len(trouves), len(rien), etat["resume"]["restants"]))
    suiv = [x for x in trouves if x["role"] == "suivant"]
    if suiv:
        txt = ", ".join("%s %s" % (x["serie"], x["code"]) for x in suiv[:6]) + (" ..." if len(suiv) > 6 else "")
        lc.ntfy("Sous-titres FR trouvés", txt, categorie="soustitres")

def bilan():
    e = charger(); r = e.get("resume") or {}
    if not r: print("aucun passage enregistre"); return
    print("dernier passage %s : %d series, %d cherches, %d trouves, %d pas encore, %d restants" % (r["date"], r["series"], r["cherches"], len(r["trouves"]), len(r["pas_encore"]), r["restants"]))
    for t in r["trouves"]: print("  trouve :", t)
    rec = sum(1 for v in e["ep"].values() if time.time() - v["t"] < SILENCE)
    print("%d episodes cherches depuis moins de 24 h (non relances)" % rec)

if __name__ == "__main__":
    a = sys.argv[1:]
    try: os.nice(10)
    except OSError: pass
    n = int(a[a.index("--n") + 1]) if "--n" in a else PLAFOND
    if "--etat" in a: bilan()
    elif "--simuler" in a: passage(True, n)
    elif "--appliquer" in a: passage(False, n)
    else: print(__doc__)
