#!/usr/bin/env python3
# restauration-essai.py : aide de scripts/restauration-essai-complet.sh (essai de restauration COMPLET dans un bac isolé, 22/12/2026,
# chantier restauration-essai-20261222). Ne s'utilise pas seul : le script bash lui passe les chemins.
#
#   compose BRUT.json SORTIE.json ESSAI PROJET SOUS_RESEAU PONT
#       Transforme la configuration résolue de la pile restaurée (docker compose config --format json --no-env-resolution)
#       en une copie ISOLÉE : autre nom de projet, conteneurs renommés, AUCUN port publié, réseau Docker INTERNE (pas de passerelle :
#       ni Internet ni LAN), montages média remplacés par des dossiers factices VIDES en lecture seule sous ESSAI/factice,
#       pas de /dev/fuse ni SYS_ADMIN (Decypharr ne monte rien), pas de redémarrage automatique, aucune image tirée (pull_policy never).
#       Refuse d'écrire si une règle de sûreté n'est pas tenue (port, montage hors ESSAI, nom « media », réseau non interne).
#   mesurer reel|essai RACINE_PILE SORTIE.json [PROJET]
#       Relève les chiffres de chaque appli. reel : API en LECTURE (GET) sur 127.0.0.1 et bases SQLite ouvertes en lecture seule
#       (mode=ro) ; essai : mêmes GET depuis un conteneur sonde jetable branché sur le réseau interne de l'essai, bases de la copie.
#       Les clés sont lues dans RACINE_PILE/secrets et passées par l'entrée standard ; jamais affichées ni écrites.
#   comparer REEL.json ESSAI.json : tableau réel / copie ; code 1 si une appli de la copie ne répond pas ou a perdu des données.
import json, os, re, sqlite3, subprocess, sys, urllib.request
from pathlib import Path

SONDE_IMAGE = "python:3.13.11-alpine3.23@sha256:2f607129b1b915a949320bf0c4831a73d1c1b1be663c2b1d8c93aa35a5f44a95"
# service : (port dans le réseau de la pile, port publié sur 127.0.0.1 par la pile réelle ou None)
PORTS = {"radarr": (7878, 7878), "sonarr": (8989, 8989), "prowlarr": (9696, 9696), "bazarr": (6767, 6767), "decypharr": (8282, 8282),
         "cleanuparr": (11011, 11011), "ombi": (3579, 3579), "homepage": (3000, 3010), "ntfy": (8080, 2586), "demandes": (8080, 8480),
         "trailers": (8080, 8485), "stream": (8080, 8481), "byparr": (8191, 8191), "trailarr": (7889, 7889), "mobile-flux": (8080, None),
         "porte": (8080, 8480)}   # pwa-flux-20261223 : media-porte tient 8480 / 8484 (demandes n'a plus de port publié : 8480 = la page à travers la porte)


def lire_env(f):
    d = {}
    try:
        for l in Path(f).read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*([A-Za-z0-9_]+)\s*=\s*(.*)$", l)
            if m and not l.lstrip().startswith("#"):
                d[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    except OSError:
        pass
    return d


# ---------------------------------------------------------------- compose
def compose(brut, sortie, essai, projet, sous_reseau, pont):
    essai = os.path.realpath(essai)
    if projet in ("media", "") or not re.fullmatch(r"[a-z0-9][a-z0-9_-]+", projet):
        sys.exit("nom de projet refusé : %r" % projet)
    c = json.loads(Path(brut).read_text())
    fact = Path(essai) / "factice"
    c["name"] = projet
    for nom, s in c["services"].items():
        s.pop("ports", None); s.pop("dns", None); s.pop("dns_search", None); s.pop("extra_hosts", None)
        s["container_name"] = "%s-%s" % (projet, nom)
        s["networks"] = {"essai": None}
        s["restart"] = "no"
        s["pull_policy"] = "never"
        s.setdefault("labels", {})["media.essai"] = "restauration"
        if s.get("devices"):
            s.pop("devices")                               # pas de /dev/fuse : Decypharr ne monte rien dans l'essai
        if "cap_add" in s:
            s["cap_add"] = [x for x in s["cap_add"] if x != "SYS_ADMIN"]
        if "security_opt" in s:
            s["security_opt"] = [x for x in s["security_opt"] if not x.startswith("apparmor")]
        vols = []
        for v in s.get("volumes", []):
            if v.get("type") != "bind":
                if v.get("type") == "tmpfs":
                    vols.append(v); continue
                sys.exit("volume non « bind » refusé (%s : %s)" % (nom, v))
            src = os.path.normpath(v["source"])
            cible = v["target"]
            if not src.startswith(essai + "/"):
                # montage hors de la copie restaurée (Trident, versions mobiles, relais assistant…) : dossier factice vide
                src = str(fact / src.strip("/").replace("/", "_"))
                Path(src).mkdir(parents=True, exist_ok=True)
                v["read_only"] = cible != "/work"          # /work : dossier de travail des versions mobiles, factice mais inscriptible
            elif src.startswith(str(fact) + "/"):
                v["read_only"] = True                      # bibliothèque et montage AllDebrid factices (LIBRARY_ROOT, DEBRID_MOUNT de l'essai)
            v["source"] = src
            v["bind"] = {"create_host_path": False, "propagation": "rprivate"}
            vols.append(v)
        if vols:
            s["volumes"] = vols
    c["networks"] = {"essai": {"name": "%s-net" % projet, "driver": "bridge", "internal": True,
                               "driver_opts": {"com.docker.network.bridge.name": pont},
                               "ipam": {"config": [{"subnet": sous_reseau}]}}}
    c.pop("volumes", None)
    # --- règles de sûreté (refus plutôt que risque)
    texte = json.dumps(c)
    assert '"ports"' not in texte, "un port serait publié"
    for nom, s in c["services"].items():
        assert not s["container_name"].startswith("media-"), nom
        for v in s.get("volumes", []):
            if v.get("type") == "bind":
                assert v["source"].startswith(essai + "/"), "montage hors essai : %s %s" % (nom, v["source"])
                assert not v["source"].startswith("/srv/media"), nom
        for e in s.get("env_file", []) or []:
            p = e["path"] if isinstance(e, dict) else e
            assert p.startswith(essai + "/"), "env_file hors essai : %s" % p
    for sec in (c.get("secrets") or {}).values():
        assert sec.get("file", "").startswith(essai + "/"), "secret hors essai"
    assert c["networks"]["essai"]["internal"] is True
    fd = os.open(sortie, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(c, f, indent=1)
    print("compose isolé écrit : %d services, réseau interne %s (%s), 0 port publié, montages hors copie -> %s" % (len(c["services"]), c["networks"]["essai"]["name"], sous_reseau, fact))


# ---------------------------------------------------------------- mesurer
SONDE_CODE = r'''
import json, sys, urllib.request
req = json.load(sys.stdin); out = {}
for k, (url, h) in req.items():
    try:
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60)
        except (TimeoutError, OSError) as e:
            if isinstance(e, urllib.error.HTTPError):
                raise
            # sans Internet, Prowlarr met parfois plus d'une minute à lister ses indexeurs (écart M2 du 22/12) : second essai, plus long
            r = urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=240)
        b = r.read(); st = r.status
    except urllib.error.HTTPError as e:
        b = b""; st = e.code
    except Exception as e:
        out[k] = {"st": 0, "err": type(e).__name__}; continue
    try:
        j = json.loads(b)
    except Exception:
        j = None
    out[k] = {"st": st, "j": j}
print(json.dumps(out))
'''


def requetes(pile, essai):
    s = Path(pile) / "secrets"
    k = {"radarr": lire_env(s / "radarr.env").get("RADARR__AUTH__APIKEY", ""), "sonarr": lire_env(s / "sonarr.env").get("SONARR__AUTH__APIKEY", ""),
         "prowlarr": lire_env(s / "prowlarr.env").get("PROWLARR__AUTH__APIKEY", ""), "bazarr": lire_env(s / "apps.env").get("BAZARR_API_KEY", ""),
         "demandes": lire_env(s / "demandes.env").get("DEMANDES_API_TOKEN", "")}

    def base(svc):
        pi, pr = PORTS[svc]
        return "http://%s:%d" % (svc, pi) if essai else ("http://127.0.0.1:%d" % pr if pr else None)
    R = {}

    def add(cle, svc, chemin, h=None):
        b = base(svc)
        if b:
            R[cle] = (b + chemin, h or {})
    for a in ("radarr", "sonarr"):
        h = {"X-Api-Key": k[a]}
        for c in ("system/status", "qualityprofile", "customformat", "indexer", "downloadclient", "tag", "notification", "rootfolder", "importlist"):
            add("%s.%s" % (a, c), a, "/api/v3/" + c, h)
    add("radarr.movie", "radarr", "/api/v3/movie", {"X-Api-Key": k["radarr"]})
    add("sonarr.series", "sonarr", "/api/v3/series", {"X-Api-Key": k["sonarr"]})
    h = {"X-Api-Key": k["prowlarr"]}
    for c in ("system/status", "indexer", "applications", "tag", "notification"):
        add("prowlarr." + c, "prowlarr", "/api/v1/" + c, h)
    h = {"X-API-KEY": k["bazarr"]}
    add("bazarr.status", "bazarr", "/api/system/status", h)
    add("bazarr.profils", "bazarr", "/api/system/languages/profiles", h)
    add("bazarr.movies", "bazarr", "/api/movies?start=0&length=1", h)
    add("bazarr.series", "bazarr", "/api/series?start=0&length=1", h)
    h = {"Authorization": "Bearer " + k["demandes"]}
    add("demandes.health", "demandes", "/health")
    add("demandes.demandes", "demandes", "/api/demandes", h)
    add("demandes.notes", "demandes", "/api/notes?profil=parent", h)
    add("demandes.ma-liste", "demandes", "/api/ma-liste?profil=parent", h)
    add("homepage.accueil", "homepage", "/", {"Host": "localhost:3010"})
    add("ntfy.health", "ntfy", "/v1/health")
    for svc, ch in (("decypharr", "/"), ("cleanuparr", "/"), ("ombi", "/"), ("trailers", "/health"), ("stream", "/health"),
                    ("byparr", "/openapi.json"), ("trailarr", "/"), ("mobile-flux", "/health"), ("porte", "/__porte/sante")):   # porte : pwa-flux-20261223
        add(svc + ".http", svc, ch)
    return R


def sql_comptes(f, tables=None):
    if not Path(f).is_file():
        return None
    try:
        c = sqlite3.connect("file:%s?mode=ro" % f, uri=True, timeout=10)
        try:
            noms = [t for (t,) in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
            return {t: c.execute('select count(*) from "%s"' % t).fetchone()[0] for t in noms if tables is None or t in tables}
        finally:
            c.close()
    except sqlite3.Error as e:
        return {"erreur": str(e)[:80]}


def mesurer(qui, pile, sortie, projet=None):
    essai = qui == "essai"
    req = requetes(pile, essai)
    if essai:
        net = "%s-net" % projet
        r = subprocess.run(["docker", "run", "--rm", "-i", "--network", net, "--pull", "never", "--cap-drop", "ALL", "--read-only",
                            "--security-opt", "no-new-privileges:true", "--memory", "128m", "--label", "media.essai=restauration",
                            "--name", "%s-sonde" % projet, SONDE_IMAGE, "python3", "-I", "-c", SONDE_CODE],
                           input=json.dumps(req), capture_output=True, text=True, timeout=600)
        if r.returncode:
            sys.exit("sonde en échec : %s" % r.stderr[-300:])
        rep = json.loads(r.stdout)
    else:
        rep = {}
        for cle, (url, h) in req.items():
            try:
                rr = urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60)
                b = rr.read(); st = rr.status
            except urllib.error.HTTPError as e:
                b = b""; st = e.code
            except Exception as e:
                rep[cle] = {"st": 0, "err": type(e).__name__}; continue
            try:
                j = json.loads(b)
            except Exception:
                j = None
            rep[cle] = {"st": st, "j": j}
    M = {}

    def n(cle):
        x = rep.get(cle) or {}
        j = x.get("j")
        if x.get("st") != 200:
            return "HTTP %s" % (x.get("st") or x.get("err"))
        if isinstance(j, list):
            return len(j)
        if isinstance(j, dict):
            for c in ("total", "data", "demandes", "items", "notes"):
                if c in j:
                    v = j[c]
                    return v if isinstance(v, int) else len(v)
        return "200"
    for cle in sorted(req):
        M[cle] = n(cle)
    mv = (rep.get("radarr.movie") or {}).get("j")
    if isinstance(mv, list):
        M["radarr.films_avec_fichier"] = sum(1 for m in mv if m.get("hasFile"))
        M["radarr.films_surveilles"] = sum(1 for m in mv if m.get("monitored"))
    se = (rep.get("sonarr.series") or {}).get("j")
    if isinstance(se, list):
        M["sonarr.episodes"] = sum((s.get("statistics") or {}).get("episodeCount", 0) for s in se)
        M["sonarr.episodes_avec_fichier"] = sum((s.get("statistics") or {}).get("episodeFileCount", 0) for s in se)
    for a in ("radarr", "sonarr", "prowlarr"):
        st = (rep.get(a + ".system/status") or {}).get("j")
        if isinstance(st, dict):
            M[a + ".version"] = st.get("version")
    ix = (rep.get("prowlarr.indexer") or {}).get("j")
    if isinstance(ix, list):
        M["prowlarr.indexeurs_actifs"] = sum(1 for i in ix if i.get("enable"))
    # bases et fichiers (lecture seule)
    cfg = Path(pile) / "config"
    om = sql_comptes(cfg / "ombi/Ombi.db", {"MovieRequests", "TvRequests", "ChildRequests", "AspNetUsers", "Issues"})
    for t, v in (om or {}).items():
        M["ombi.db." + t] = v
    na = sql_comptes(cfg / "ntfy/auth.db", {"user", "user_access", "user_token"})
    for t, v in (na or {}).items():
        M["ntfy.auth." + t] = v
    try:
        c = sqlite3.connect("file:%s?mode=ro" % (cfg / "ntfy/cache.db"), uri=True, timeout=10)
        M["ntfy.sujets_en_cache"] = c.execute("select count(distinct topic) from messages").fetchone()[0]
        c.close()
    except sqlite3.Error:
        M["ntfy.sujets_en_cache"] = "illisible"
    for base in ("etat", "notes", "vus", "gouts", "reperes", "dispo"):
        for t, v in (sql_comptes(cfg / ("demandes/data/%s.db" % base)) or {}).items():
            M["demandes.%s.%s" % (base, t)] = v
    try:
        ml = json.loads((cfg / "demandes/data/ma-liste.json").read_text(encoding="utf-8"))
        M["demandes.ma-liste.json"] = sum(len(v) for v in ml.values() if isinstance(v, list)) if isinstance(ml, dict) else len(ml)
    except Exception as e:
        M["demandes.ma-liste.json"] = type(e).__name__
    try:
        M["homepage.tuiles_services.yaml"] = sum(1 for l in (cfg / "homepage/services.yaml").read_text(encoding="utf-8").splitlines() if re.match(r"^\s+- [^:#]+:\s*$", l))
    except OSError:
        M["homepage.tuiles_services.yaml"] = "absent"
    for t, v in (sql_comptes(cfg / "cleanuparr/cleanuparr.db") or {}).items():
        if v:
            M["cleanuparr.db." + t] = v
    if essai:
        for svc in ("samba", "recyclarr", "diun", "mobile-flux", "decypharr"):
            r = subprocess.run(["docker", "inspect", "-f", "{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}", "%s-%s" % (projet, svc)], capture_output=True, text=True)
            M["etat." + svc] = r.stdout.strip() or "absent"
        r = subprocess.run(["docker", "exec", "%s-ntfy" % projet, "ntfy", "access", "--auth-file", "/var/lib/ntfy/auth.db"], capture_output=True, text=True)
        M["ntfy.cmd_access_lignes"] = len([l for l in r.stdout.splitlines() if l.strip()]) if r.returncode == 0 else "rc %d" % r.returncode
        r = subprocess.run(["docker", "exec", "%s-samba" % projet, "testparm", "-s"], capture_output=True, text=True)
        M["samba.testparm"] = "ok" if r.returncode == 0 else "rc %d" % r.returncode
        M["samba.partages"] = len(re.findall(r"^\[(?!global\])", r.stdout, re.M)) if r.returncode == 0 else None
    fd = os.open(sortie, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(M, f, indent=1, sort_keys=True)
    print("mesures (%s) : %d valeurs -> %s" % (qui, len(M), sortie))


# ---------------------------------------------------------------- comparer
def comparer(fr, fe):
    R = json.loads(Path(fr).read_text()); E = json.loads(Path(fe).read_text())
    ko = 0
    print("%-48s %14s %14s  %s" % ("mesure", "pile réelle", "copie restaurée", "verdict"))
    for k in sorted(set(R) | set(E)):
        r, e = R.get(k, "-"), E.get(k, "-")
        if isinstance(e, str) and e.startswith("HTTP") and not e.startswith("HTTP 401"):
            v = "KO (ne répond pas)"; ko += 1
        elif isinstance(r, int) and isinstance(e, int):
            v = "=" if r == e else ("copie plus ancienne : %+d" % (e - r))
            if r >= 10 and e < r * 0.9 and not k.startswith(("ntfy.sujets", "demandes.dispo", "cleanuparr")):
                v = "KO (perte > 10 %%) %+d" % (e - r); ko += 1
        else:
            v = "=" if r == e else ("info" if r == "-" or e == "-" else "diffère")
        print("%-48s %14s %14s  %s" % (k, str(r)[:14], str(e)[:14], v))
    print("\n%d point(s) KO" % ko)
    return 1 if ko else 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["compose"] and len(a) == 7:
        compose(*a[1:])
    elif a[:1] == ["mesurer"] and len(a) in (4, 5) and a[1] in ("reel", "essai"):
        mesurer(a[1], a[2], a[3], a[4] if len(a) == 5 else None)
    elif a[:1] == ["comparer"] and len(a) == 3:
        sys.exit(comparer(a[1], a[2]))
    else:
        sys.exit("usage : voir l'en-tête (aide de restauration-essai-complet.sh)")
