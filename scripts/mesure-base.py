#!/usr/bin/env python3
"""mesure-base.py : calculs de mesure-base.sh (V0-02), en lecture seule.

  mesure-base.py rpc FICHIER.json            état Kodi par JSON-RPC (lecture seule)
  mesure-base.py analyser DOSSIER SORTIE.md DOSSIER_JSON
                                             journaux de la box copiés en mémoire + API Radarr/Sonarr (GET)

Aucun secret n'est écrit : les messages d'erreur repris sont normalisés (chiffres, URL et jetons masqués).
"""
import base64, collections, datetime as dt, json, os, re, statistics, sys, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

PILE = "/srv/media-stack"
FMT = "%Y-%m-%d %H:%M:%S"


def env(fichier):
    e = {}
    try:
        for l in open(os.path.join(PILE, "secrets", fichier), encoding="utf-8"):
            if "=" in l and not l.startswith("#"):
                k, v = l.rstrip("\n").split("=", 1)
                e[k] = v
    except OSError:
        pass
    return e


# ------------------------------------------------------------------ JSON-RPC (lecture)
def rpc(methode, params=None):
    return lc.kodi_rpc(methode, params, timeout=15)      # lib_commun (22/12/2026) : repli CPL, liste noire, erreurs claires


def etat_kodi(sortie):
    r = {"heure": dt.datetime.now().strftime(FMT)}
    try:
        r["lecteurs"] = rpc("Player.GetActivePlayers")
        r["gui"] = rpc("GUI.GetProperties", {"properties": ["currentwindow", "fullscreen"]})
        r["labels"] = rpc("XBMC.GetInfoLabels", {"labels": ["System.ScreenResolution", "System.CPUUsage"]})
        r["bool"] = rpc("XBMC.GetInfoBooleans", {"booleans": ["System.ScreenSaverActive", "System.IdleTime(60)"]})
    except Exception as x:  # noqa: BLE001
        r["erreur"] = type(x).__name__
    json.dump(r, open(sortie, "w"), ensure_ascii=False)


# ------------------------------------------------------------------ journaux Kodi
ENT = re.compile(r"^\ufeff?(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\.(\d{3}) T:\d+\s+(\w+) <[^>]+>: (.*)$")


def lire_kodi(chemin):
    ents = []
    try:
        lignes = open(chemin, encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        return ents
    for l in lignes:
        m = ENT.match(l)
        if m:
            t = dt.datetime.strptime(m.group(1), FMT) + dt.timedelta(milliseconds=int(m.group(2)))
            ents.append([t, m.group(3), m.group(4)])
        elif ents:
            ents[-1][2] += "\n" + l.strip()
    return ents


def normaliser(msg):
    m = msg.split("\n")[0]
    m = re.sub(r"(https?|smb|plugin)://[^\s>'\"]*", lambda u: u.group(0).split("?")[0][:60], m)
    m = re.sub(r"[0-9a-fA-F]{16,}", "<hex>", m)
    m = re.sub(r"\d+", "N", m)
    return m[:110]


def intervalles_lecture(ents):
    """Lectures = aml_set_perf_governors_for_playback -> aml_restore_governors_after_playback.
    Une lecture est « dummy » si TMDb Helper a résolu dummy.mp4 dans les 15 s précédentes."""
    res, debut, dummy_ts = [], None, []
    for t, niv, msg in ents:
        if "resolving dummy path" in msg:
            dummy_ts.append(t)
        if "aml_set_perf_governors_for_playback" in msg:
            if debut is None:
                debut = t
        elif "aml_restore_governors_after_playback" in msg and debut is not None:
            dummy = any(0 <= (debut - d).total_seconds() <= 15 for d in dummy_ts)
            res.append((debut, t, dummy))
            debut = None
        elif "Starting Kodi (" in msg and debut is not None:
            res.append((debut, t, False)); debut = None
    if debut is not None:
        res.append((debut, ents[-1][0], False))
    return res, dummy_ts


def pct(a, b):
    return round(100.0 * a / b, 1) if b else None


def analyser(d, sortie_md, dossier_json):
    lire = lambda n: open(os.path.join(d, n), encoding="utf-8", errors="replace").read() if os.path.exists(os.path.join(d, n)) else ""
    debut, fin = lire("debut.txt").strip(), lire("fin.txt").strip()
    maintenant = dt.datetime.strptime(debut[:19], FMT)
    ents = lire_kodi(os.path.join(d, "old.log")) + lire_kodi(os.path.join(d, "cur.log"))
    ents.sort(key=lambda e: e[0])
    R = {"debut": debut, "fin": fin, "verrou_kodi_present": bool(lire("verrou.txt").strip())}
    if not ents:
        sys.exit("journaux Kodi vides : arrêt")
    t0, t1 = ents[0][0], ents[-1][0]
    R["fenetre_journaux"] = [t0.strftime(FMT), t1.strftime(FMT), round((t1 - t0).total_seconds() / 3600, 1)]
    lectures, dummy_ts = intervalles_lecture(ents)
    vraies = [(a, b) for a, b, du in lectures if not du]
    en_lecture = lambda t, marge=0: any(a - dt.timedelta(seconds=marge) <= t <= b + dt.timedelta(seconds=marge) for a, b, _ in lectures)

    # 1. processeur kodi.bin
    p = {}
    for l in lire("proc.txt").splitlines():
        k, _, v = l.partition(" ")
        p[k] = v.split()
    cpu = {}
    try:
        u1, tot1, idle1, k1 = map(float, p["s1"]); u2, tot2, idle2, k2 = map(float, p["s2"])
        n = int(p["ncpu"][0]); el = u2 - u1
        hz = (tot2 - tot1) / n / el
        cpu = {"duree_s": round(el, 1), "hz": round(hz), "ncpu": n,
               "kodi_pct_coeur": round(100 * (k2 - k1) / hz / el, 1),
               "systeme_pct": round(100 * (1 - (idle2 - idle1) / (tot2 - tot1)), 1),
               "rss_mo": round(int(p["rss"][0]) / 1024), "load": " ".join(p.get("load", [])),
               "meme_pid": p.get("pid") == p.get("pid2")}
    except (KeyError, ValueError, ZeroDivisionError, IndexError):
        cpu = {"erreur": "échantillon incomplet"}
    av, ap = [json.load(open(os.path.join(d, f))) for f in ("rpc-avant.json", "rpc-apres.json")]
    cpu["lecture_pendant"] = bool(av.get("lecteurs") or ap.get("lecteurs"))
    cpu["fenetre"] = [(x.get("gui") or {}).get("currentwindow", {}).get("label") for x in (av, ap)]
    cpu["economiseur"] = [(x.get("bool") or {}).get("System.ScreenSaverActive") for x in (av, ap)]
    cpu["inactif_60s"] = [(x.get("bool") or {}).get("System.IdleTime(60)") for x in (av, ap)]
    cpu["resolution_gui"] = (av.get("labels") or {}).get("System.ScreenResolution")
    charges = [t for t, _, m in ents if m.startswith("Unloaded skin") or "Starting Kodi (" in m]
    cpu["min_depuis_dernier_chargement_skin"] = round((maintenant - charges[-1]).total_seconds() / 60) if charges else None
    if cpu["lecture_pendant"]:
        cpu["valide"] = False; cpu["motif"] = "lecture en cours"
    else:
        motifs = []
        if R["verrou_kodi_present"]: motifs.append("verrou Kodi présent (chantier en cours)")
        if cpu.get("min_depuis_dernier_chargement_skin") is not None and cpu["min_depuis_dernier_chargement_skin"] < 10:
            motifs.append("skin rechargé il y a moins de 10 min")
        if "Accueil" not in str(cpu["fenetre"]) and "Home" not in str(cpu["fenetre"]): motifs.append("pas sur l'accueil")
        cpu["valide"] = not motifs; cpu["motif"] = ", ".join(motifs)
    R["processeur"] = cpu

    # 2. accueil : démarrage de Kodi -> Home.xml ; rechargements du skin -> Home.xml
    froids, chauds, depart, recharge = [], [], None, None
    for t, _, m in ents:
        if "Starting Kodi (" in m:
            depart, recharge = t, None
        elif m.startswith("Unloaded skin") and depart is None:
            recharge = t
        elif m.startswith("Loading skin file: Home.xml"):
            if depart is not None:
                froids.append((depart.strftime(FMT), round((t - depart).total_seconds(), 2))); depart = None
            elif recharge is not None:
                if (t - recharge).total_seconds() <= 60:  # au-delà : déchargement sans rechargement (arrêt, veille)
                    chauds.append(round((t - recharge).total_seconds(), 2))
                recharge = None
    R["accueil"] = {"froid": froids, "rechargements_skin_s": chauds}

    # 3. démarrage de la box (journal) et interface réseau (autostart.log)
    boots, cur = [], None
    for l in lire("boots.txt").splitlines():
        if l.startswith("BOOT "):
            cur = {"index": l.split()[1], "noyau": None, "kodi": None, "evenements": []}; boots.append(cur); continue
        if cur is None or len(l) < 25:
            continue
        ts = dt.datetime.strptime(l[:19], "%Y-%m-%dT%H:%M:%S")
        if cur["noyau"] is None:
            cur["noyau"] = ts
        if "Started kodi.service" in l and cur["kodi"] is None:
            cur["kodi"] = ts
        if any(k in l for k in ("status=", "Failed with result", "SIGKILL", "Killed", "Control process exited")):
            cur["evenements"].append(l[:19] + " " + l.split(": ", 1)[-1][:90])
    kh = statistics.median([s for _, s in froids]) if froids else None
    R["demarrage_box"] = [{"index": b["index"], "noyau": b["noyau"].strftime(FMT) if b["noyau"] else None,
                           "noyau_vers_kodi_s": (b["kodi"] - b["noyau"]).total_seconds() if b["kodi"] and b["noyau"] else None,
                           "estimation_accueil_s": round((b["kodi"] - b["noyau"]).total_seconds() + kh, 1) if b["kodi"] and b["noyau"] and kh else None,
                           "evenements_kodi": b["evenements"]} for b in boots]
    reseau = re.findall(r"^(\S+ \S+) réseau \[(\w+)\s*\]", lire("autostart.txt"), re.M)
    R["reseau_demarrage"] = {"entrees": reseau, "wlan0": sum(1 for _, i in reseau if i == "wlan0"), "total": len(reseau),
                             "route_actuelle": (lire("route.txt").splitlines() or [""])[0]}

    # 4. dummy.mp4 et bascules HDMI
    jours = collections.OrderedDict()
    def j(t): return jours.setdefault(t.strftime("%Y-%m-%d"), collections.Counter())
    for t in dummy_ts: j(t)["dummy"] += 1
    for t, _, m in ents:
        if "skipped dummy no resolve handle" in m: j(t)["dummy_sans_handle"] += 1
    for a, b, du in lectures: j(a)["lectures_dummy" if du else "lectures_reelles"] += 1
    hd = []
    for l in lire("hdmitx.txt").splitlines():
        m = re.match(r"^(\S+?)[+-]\d\d:\d\d .*setting mode (\S+)", l)
        if m:
            hd.append((dt.datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S"), m.group(2)))
    for t, mode in hd:
        c = j(t)
        if t < t0:
            c["hdmi_non_classees"] += 1
        elif any(a - dt.timedelta(seconds=20) <= t <= b + dt.timedelta(seconds=20) for a, b in vraies):
            c["hdmi_en_lecture"] += 1
        else:
            c["hdmi_hors_lecture"] += 1
    R["hdmi_modes"] = dict(collections.Counter(m for _, m in hd))

    # 5. plantages
    cr = sorted(re.findall(r"kodi_crashlog_(\d{14})\.log", lire("crash.txt")))
    crd = [dt.datetime.strptime(x, "%Y%m%d%H%M%S") for x in cr]
    R["plantages"] = {"crashlogs_14j": [x.strftime(FMT) for x in crd if (maintenant - x).days < 14],
                      "dernier": crd[-1].strftime(FMT) if crd else None,
                      "jours_depuis_dernier": round((maintenant - crd[-1]).total_seconds() / 86400, 1) if crd else None,
                      "evenements_systemd": [e for b in boots for e in b["evenements"]],
                      "arrets_anormaux": sum(1 for b in boots for e in b["evenements"] if "Failed with result" in e)}

    # 6. erreurs par heure au repos (heures pleines sans lecture ni démarrage de Kodi)
    heures = collections.Counter(); exclues = set(); msgs = collections.Counter()
    for a, b, _ in lectures:
        h = (a - dt.timedelta(minutes=5)).replace(minute=0, second=0, microsecond=0)
        while h <= b + dt.timedelta(minutes=5):
            exclues.add(h); h += dt.timedelta(hours=1)
    for t, _, m in ents:
        if "Starting Kodi (" in m or m.startswith("Unloaded skin"):
            exclues.add(t.replace(minute=0, second=0, microsecond=0))
    h = (t0 + dt.timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    pleines = []
    while h + dt.timedelta(hours=1) <= t1:
        if h not in exclues: pleines.append(h)
        h += dt.timedelta(hours=1)
    pl = set(pleines)
    for t, niv, m in ents:
        hh = t.replace(minute=0, second=0, microsecond=0)
        if niv == "error" and hh in pl:
            heures[hh] += 1; msgs[normaliser(m)] += 1
    serie = [heures[x] for x in pleines]
    R["erreurs_repos"] = {"heures": len(pleines), "mediane": statistics.median(serie) if serie else None,
                          "moyenne": round(statistics.mean(serie), 1) if serie else None,
                          "max": max(serie) if serie else None,
                          "heures_ok_le_1": sum(1 for x in serie if x <= 1),
                          "top": msgs.most_common(8)}

    # 7. Misplaced, unplayable, GetDirectory Mes demandes
    dern = charges[-1] if charges else t0
    def cpt(f, depuis=None): return sum(1 for t, _, m in ents if f(m) and (depuis is None or t >= depuis))
    mis = lambda m: m.startswith("Misplaced [")
    unp = lambda m: "unplayable" in m.lower()
    gdd = lambda m: "GetDirectory - Error getting plugin://plugin.video.mes.demandes" in m
    R["skin_demandes"] = {"misplaced": cpt(mis), "misplaced_dernier_chargement": cpt(mis, dern),
                          "dernier_chargement_skin": dern.strftime(FMT),
                          "unplayable": cpt(unp), "getdirectory_mes_demandes": cpt(gdd),
                          "getdirectory_mes_demandes_24h": cpt(gdd, maintenant - dt.timedelta(hours=24))}

    # 8. scans de bibliothèque par jour, pendant une lecture, au démarrage
    for t, _, m in ents:
        if m.startswith("VideoInfoScanner: Starting scan"):
            c = j(t); c["scans"] += 1
            if any(a <= t <= b for a, b in vraies): c["scans_en_lecture"] += 1
        elif "Starting video library startup scan" in m:
            j(t)["scans_demarrage"] += 1
        else:
            mm = re.search(r"Scanning for video info took (\d+) ms", m)
            if mm:
                j(t)["scan_ms"] += int(mm.group(1))
                if int(mm.group(1)) > 60000: j(t)["scans_plus_60s"] += 1
    imports = imports_arr(t0)
    for jour, n in imports.items():
        j(dt.datetime.strptime(jour, "%Y-%m-%d"))["imports_arr"] += n
    R["par_jour"] = {k: dict(v) for k, v in sorted(jours.items())}
    R["jour_complet"] = [k for k in sorted(jours) if dt.datetime.strptime(k, "%Y-%m-%d") >= t0.replace(hour=0, minute=0, second=0, microsecond=0) + dt.timedelta(days=1)
                         and dt.datetime.strptime(k, "%Y-%m-%d") + dt.timedelta(days=1) <= t1]

    # 9. remux 2160p proposables en streaming (plafond STREAM_MAX_GO_FILM)
    R["remux"] = remux()

    os.makedirs(dossier_json, exist_ok=True)
    horo = maintenant.strftime("%Y%m%d-%H%M%S")
    pj = os.path.join(dossier_json, "mesure-base-%s.json" % horo)
    json.dump(R, open(pj, "w"), ensure_ascii=False, indent=1, default=str)
    open(sortie_md, "w", encoding="utf-8").write(rapport(R, os.path.relpath(pj, os.path.dirname(sortie_md))))
    print("données brutes : " + pj)


def get(url, cle):
    req = urllib.request.Request(url, headers={"X-Api-Key": cle})
    return json.load(urllib.request.urlopen(req, timeout=60))


def imports_arr(depuis):
    a = env("apps.env"); res = collections.Counter()
    for nom, port, cle in (("radarr", 7878, "RADARR_API_KEY"), ("sonarr", 8989, "SONARR_API_KEY")):
        try:
            for e in get("http://127.0.0.1:%d/api/v3/history/since?date=%s&eventType=3" % (port, depuis.strftime("%Y-%m-%dT%H:%M:%S")), a[cle]):
                res[e["date"][:10]] += 1
        except Exception:  # noqa: BLE001
            res["erreur-" + nom] += 0
    return {k: v for k, v in res.items() if not k.startswith("erreur")}


def remux():
    a = env("apps.env")
    plafond = float(env("stream.env").get("STREAM_MAX_GO_FILM") or 35)
    try:
        films = get("http://127.0.0.1:7878/api/v3/movie", a["RADARR_API_KEY"])
    except Exception as x:  # noqa: BLE001
        return {"erreur": type(x).__name__}
    tailles = [f["movieFile"]["size"] for f in films if f.get("movieFile")
               and (f["movieFile"].get("quality") or {}).get("quality", {}).get("name") == "Remux-2160p"]
    n = len(tailles)
    sous = sum(1 for s in tailles if s <= plafond * 1e9)
    sous12 = sum(1 for s in tailles if s <= plafond * 1.2e9)
    return {"plafond_go": plafond, "remux_2160p": n, "sous_plafond": sous, "pct": pct(sous, n),
            "sous_plafond_x1_2": sous12, "pct_x1_2": pct(sous12, n),
            "mediane_go": round(statistics.median(tailles) / 1e9, 1) if tailles else None}


# ------------------------------------------------------------------ rapport Markdown
def rapport(R, lien_json):
    c, a, sd, er, pj, rm = R["processeur"], R["accueil"], R["skin_demandes"], R["erreurs_repos"], R["par_jour"], R["remux"]
    jc = R["jour_complet"] or list(pj)
    tot = lambda k, js=None: sum(pj[x].get(k, 0) for x in (js or pj))
    parj = lambda k: ", ".join("%s : %d" % (x[5:], pj[x].get(k, 0)) for x in pj)
    froid = ", ".join("%.2f s (%s)" % (s, d[5:16]) for d, s in a["froid"]) or "aucun démarrage dans les journaux"
    boot = [b for b in R["demarrage_box"] if b["noyau_vers_kodi_s"] is not None]
    rs = R["reseau_demarrage"]
    cpu_txt = ("%s %% d'un cœur" % c.get("kodi_pct_coeur")) if "kodi_pct_coeur" in c else c.get("erreur", "?")
    if not c.get("valide"):
        cpu_txt += " (**perturbée** : %s)" % (c.get("motif") or "?")
    scans_max = max((pj[x].get("scans", 0) for x in pj), default=0)
    L = []
    w = L.append
    w("# Mesures « avant » : ligne de base des performances (V0-02)")
    w("")
    w("> Produit par `scripts/mesure-base.sh --mesurer` **en lecture seule** (aucune écriture sur la box, aucun verrou, aucune lecture lancée, aucune commande CEC).")
    w("> Mesure du **%s** au **%s**. Journaux Kodi analysés : %s → %s (%.1f h, kodi.old.log + kodi.log)." % (
        R["debut"], R["fin"], R["fenetre_journaux"][0], R["fenetre_journaux"][1], R["fenetre_journaux"][2]))
    w("> Référence : SPEC-PRODUIT § 3.10. Données brutes : [`%s`](%s). À refaire en V4 : `mesure-base.sh --mesurer --sortie plan/produit-20261218/MESURES-APRES.md`." % (lien_json, lien_json))
    w("")
    w("## Synthèse § 3.10")
    w("")
    w("| Indicateur | Ligne de base mesurée | Cible | Méthode |")
    w("|---|---|---|---|")
    w("| Processeur kodi.bin à l'accueil au repos (%s s) | %s ; système %s %% ; RSS %s Mo | ≤ 35 %% | `/proc/<pid>/stat` (utime+stime) sur la box, HZ déduit de `/proc/stat` |" % (
        c.get("duree_s"), cpu_txt, c.get("systeme_pct"), c.get("rss_mo")))
    w("| Accueil à froid : premier affichage | %s | ≤ 2 s | `Starting Kodi` → `Loading skin file: Home.xml` (kodi.log) |" % froid)
    w("| Accueil à froid : dernière rangée chargée | **non mesurable en lecture seule** (le niveau de journal `info` ne trace pas le remplissage des rangées) | ≤ 6 s | à mesurer en V2-01/V4 : chronomètre devant la TV ou journal debug temporaire |")
    w("| Démarrage de la box jusqu'à l'accueil | %s | ≤ 45 s | journal : noyau → `Started kodi.service`, + médiane Kodi → Home.xml (estimation) |" % (
        "; ".join("≈ %s s (démarrage du %s)" % (b["estimation_accueil_s"], b["noyau"][5:16]) for b in boot) or "non disponible"))
    w("| Interface au démarrage en Wi-Fi | **%d/%d** démarrages sur wlan0 (2 derniers : %s) ; route actuelle : `%s` | 100 %% wlan0 | `/storage/.claude-autostart.log` |" % (
        rs["wlan0"], rs["total"], ", ".join(i for _, i in rs["entrees"][-2:]) or "?", rs["route_actuelle"]))
    w("| Lectures de `dummy.mp4` | %d en %d jours (%s) ; + %d « skipped dummy no resolve handle » | 0 | « resolving dummy path » (TMDb Helper) |" % (tot("dummy"), len(pj), parj("dummy"), tot("dummy_sans_handle")))
    w("| Bascules HDMI hors vraie lecture | %d (%s) ; en lecture : %d ; non classées : %d | 0 | journal noyau `hdmitx: system: setting mode`, hors fenêtres de lecture réelle ± 20 s |" % (
        tot("hdmi_hors_lecture"), parj("hdmi_hors_lecture"), tot("hdmi_en_lecture"), tot("hdmi_non_classees")))
    pl = R["plantages"]
    w("| Plantages Kodi | %d crashlog(s) sur 14 jours (dernier : %s, il y a %s j) ; %d fin(s) en échec de kodi.service (journal des 2 derniers démarrages) | 0 sur 14 jours | `kodi_crashlog_*.log`, `journalctl -u kodi` (« Failed with result ») |" % (
        len(pl["crashlogs_14j"]), pl["dernier"], pl["jours_depuis_dernier"], pl["arrets_anormaux"]))
    w("| Erreurs kodi.log par heure au repos | médiane **%s**, moyenne %s, max %s sur %d heures pleines sans lecture (%d h ≤ 1) | ≤ 1 | entrées `error` par heure, heures avec lecture ou démarrage exclues |" % (
        er["mediane"], er["moyenne"], er["max"], er["heures"], er["heures_ok_le_1"]))
    w("| « Misplaced [ » / « unplayable » / GetDirectory Mes demandes en échec | %d / %d / %d sur la fenêtre ; « Misplaced [ » au dernier chargement du skin (%s) : **%d** ; GetDirectory Mes demandes sur 24 h : %d | 0 | kodi.log + kodi.old.log |" % (
        sd["misplaced"], sd["unplayable"], sd["getdirectory_mes_demandes"], sd["dernier_chargement_skin"][5:16], sd["misplaced_dernier_chargement"], sd["getdirectory_mes_demandes_24h"]))
    w("| Scans Kodi par jour | max **%d**/jour ; %d scans pour %d imports Arr ; %d pendant une lecture ; %d de plus de 60 s | ≤ 1 par import réel, 0 pendant une lecture | `VideoInfoScanner: Starting scan` ; imports = historique Radarr+Sonarr `downloadFolderImported` |" % (
        scans_max, tot("scans"), tot("imports_arr"), tot("scans_en_lecture"), tot("scans_plus_60s")))
    if "erreur" in rm:
        w("| Remux 2160p proposés en streaming | non mesuré (%s) | ≥ 95 %% | API Radarr |" % rm["erreur"])
    else:
        w("| Remux 2160p proposés en streaming | **%s %%** (%d/%d remux 2160p ≤ %g Go) ; %s %% avec la tolérance × 1,2 ; médiane %s Go | ≥ 95 %% | API Radarr (`Remux-2160p`) contre `STREAM_MAX_GO_FILM` de media-stream |" % (
            rm["pct"], rm["sous_plafond"], rm["remux_2160p"], rm["plafond_go"], rm["pct_x1_2"], rm["mediane_go"]))
    w("")
    w("## Détail")
    w("")
    w("### Conditions de l'échantillon processeur")
    w("- Fenêtre (avant/après) : %s ; économiseur d'écran : %s ; inactif depuis 60 s : %s ; lecture pendant la mesure : %s." % (
        c.get("fenetre"), c.get("economiseur"), c.get("inactif_60s"), "oui" if c.get("lecture_pendant") else "non"))
    w("- Interface : %s ; %s cœurs, HZ %s, charge %s ; même pid de bout en bout : %s." % (
        c.get("resolution_gui"), c.get("ncpu"), c.get("hz"), c.get("load"), c.get("meme_pid")))
    w("- Dernier chargement du skin il y a %s min ; verrou Kodi présent : %s. Mesure %s." % (
        c.get("min_depuis_dernier_chargement_skin"), "oui" if R["verrou_kodi_present"] else "non", "valide" if c.get("valide") else "**perturbée** (%s)" % c.get("motif")))
    w("- Rechargements du skin observés (Unloaded skin → Home.xml) : %s s." % (", ".join("%.2f" % x for x in a["rechargements_skin_s"]) or "aucun"))
    w("")
    w("### Par jour (journaux Kodi et noyau de la box)")
    w("")
    w("| Jour | dummy | lectures réelles | lectures dummy | HDMI hors lecture | HDMI en lecture | HDMI non classées | scans | scans en lecture | scans > 60 s | durée scans (s) | imports Arr |")
    w("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for x in pj:
        v = pj[x]
        w("| %s%s | %d | %d | %d | %d | %d | %d | %d | %d | %d | %d | %d |" % (
            x, "" if x in R["jour_complet"] else " (partiel)", v.get("dummy", 0), v.get("lectures_reelles", 0), v.get("lectures_dummy", 0),
            v.get("hdmi_hors_lecture", 0), v.get("hdmi_en_lecture", 0), v.get("hdmi_non_classees", 0), v.get("scans", 0),
            v.get("scans_en_lecture", 0), v.get("scans_plus_60s", 0), v.get("scan_ms", 0) // 1000, v.get("imports_arr", 0)))
    w("")
    w("Modes HDMI posés depuis le dernier démarrage de la box : %s." % ", ".join("%s × %d" % kv for kv in sorted(R["hdmi_modes"].items(), key=lambda kv: -kv[1])))
    w("")
    w("### Démarrages de la box et de Kodi")
    for b in R["demarrage_box"]:
        w("- Démarrage %s du %s : noyau → kodi.service %s s ; estimation jusqu'à l'accueil %s s." % (b["index"], b["noyau"], b["noyau_vers_kodi_s"], b["estimation_accueil_s"]))
    w("- Interface choisie par `autostart.sh` : %s." % ("; ".join("%s %s" % e for e in rs["entrees"]) or "aucune entrée"))
    w("- Événements anormaux de kodi.service : %s." % ("; ".join(pl["evenements_systemd"]) or "aucun"))
    w("- Crashlogs sur 14 jours : %s." % (", ".join(pl["crashlogs_14j"]) or "aucun"))
    w("")
    w("### Erreurs au repos les plus fréquentes (messages normalisés)")
    w("")
    w("| Nombre | Message |")
    w("|---|---|")
    for m, n in er["top"]:
        w("| %d | `%s` |" % (n, m.replace("|", "/").replace("`", "'")))
    w("")
    w("## Limites")
    w("- « Dernière rangée chargée » : non mesurable sans changer le niveau de journal (écriture interdite en V0) : mesure à faire en V4 devant la TV.")
    w("- Démarrage de la box : estimation (le kodi.log du démarrage n'est plus disponible après un redémarrage de Kodi), sans le temps du chargeur d'amorçage (u-boot, non journalisé) ; aucun redémarrage de la box n'est fait pour la mesure. Mesure réelle au chronomètre en V1-10/V4.")
    w("- Processeur : mesuré tel quel (économiseur d'écran actif ou non, voir les conditions) ; aucune touche n'est envoyée à la box pour le désactiver.")
    w("- Les bascules HDMI antérieures au début de kodi.old.log ne peuvent pas être rattachées à une lecture (« non classées »).")
    w("- Scans « hors import » : les journaux ne disent pas qui a demandé le scan ; le rapport donne le nombre de scans et le nombre d'imports Arr du même jour.")
    w("")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "rpc":
        etat_kodi(sys.argv[2])
    elif len(sys.argv) == 5 and sys.argv[1] == "analyser":
        analyser(sys.argv[2], sys.argv[3], sys.argv[4])
    else:
        sys.exit(__doc__)
