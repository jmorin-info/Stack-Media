#!/usr/bin/env python3
"""Essais HORS LIGNE de scripts/disques-evenements.py (disques-evenements-20261230) : réaction à un disque branché ou retiré.

Tout se passe sous une racine temporaire : faux lsblk et faux findmnt (un modèle en mémoire des disques branchés et des montages),
faux lsattr, faux docker inspect, faux mount et umount (fonction unique monter() remplacée), fausse disques-veille, faux Radarr et faux
Sonarr (serveur HTTP local qui garde chaque requête), faux ntfy. UUID, numéros de série et titres INVENTÉS. Rien n'est monté, rien
n'est envoyé, rien n'est écrit hors de la racine temporaire.

Cas : premier passage (ajout d'un disque validé : liaisons, rescans, demandes Kodi v1 découpées par 50) ; passage suivant sans
changement ; disque débranché pendant une lecture (liaison occupée, jamais umount -l) et pendant une copie (Trident : quarantaine par
disques-veille) ; disque rebranché sur un autre /dev (quarantaine tenue, vitrine en lecture seule, puis indexation ciblée des seuls
dossiers changés ; retour sans changement = aucune demande) ; montage mort ; deux disques de même nom ; disque monté en lecture seule ;
disque monté vide ; garde-fou des fichiers manquants ; montage qui revient pendant l'indexation ; pool à une branche manquante ;
plage 02:30-04:45 ; deux événements à la suite (verrou, relance, stabilisation) ; registre illisible ; Trident revenu avec des
conteneurs à recréer ; simulation sans écriture ; refus des écritures interdites (Radarr, Sonarr, mount).
usage : python3 -I disques-evenements-test.py"""
import fcntl, http.server, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, threading, time

ICI = os.path.dirname(os.path.abspath(__file__)); PILE = os.path.abspath(ICI + "/../..")
sys.dont_write_bytecode = True
T = tempfile.mkdtemp(prefix="disques-evenements-essai-")
P, ETAT, V = T + "/pile", T + "/etat", T + "/vitrine"
TRIDENT, ESSAI, WD, POOL = T + "/trident", T + "/disques/essai", T + "/branche-wd", T + "/pool"
for d in ("/pile/config/samba", "/pile/config/demandes/data", "/pile/secrets", "/etat", "/by-id", "/vitrine/films/essai", "/vitrine/series/essai",
          "/trident/Films", "/trident/Séries", "/disques/essai/Films", "/disques/essai/Séries", "/branche-wd/movies", "/pool/movies", "/autre"):
    os.makedirs(T + d)
U_TRIDENT, U_WD, U_ESSAI, U_INCONNU = "0a1b2c3d4e5f6071", "11111111-2222-4333-8444-555555555555", "66666666-7777-4888-8999-aaaaaaaaaaaa", "bbbbbbbb-cccc-4ddd-8eee-ffffffffffff"
PROC = T + "/proc"
os.environ.update(MEDIA_STACK_RACINE=P, MEDIA_DISQUES=P + "/config/disques.json", DISQUES_ETAT=ETAT, MEDIA_VITRINE=V, EVT_RELAIS=T + "/relais", EVT_BYID=T + "/by-id", EVT_PROC=PROC,
                  EVT_REGLAGES=P + "/config/disques-evenements.json", KIT_STATION_IP="192.0.2.38", TZ="Europe/Paris")
time.tzset()

# ------------------------------------------------------------------------------------------------ faux Radarr et Sonarr
REQUETES = []
FILMS_ESSAI = ["Le Phare Oublie (2031) {tmdb-900001}", "Les Falaises de Brume (2032) {tmdb-900002}", "La Route des Sables (2033) {tmdb-900003}",
               "Le Dernier Train (2034) {tmdb-900004}", "Les Vents du Nord (2035) {tmdb-900005}"]
SERIES_ESSAI = ["Les Iles Lointaines (2036) {tvdb-800001}"]
ARR = {"movie": [], "series": []}
SUR_POST = []          # fonctions appelées à chaque POST (cas : montage qui revient pendant l'indexation)


def arr_reset():
    ARR["movie"] = [{"id": 10 + i, "path": "/data/disques/films/essai/" + f, "hasFile": True, "movieFile": {"relativePath": f + ".mkv"}}
                    for i, f in enumerate(FILMS_ESSAI)]
    ARR["movie"].append({"id": 90, "path": "/data/trident/films/Le Grand Large (2030) {tmdb-900090}", "hasFile": True,
                         "movieFile": {"relativePath": "Le Grand Large (2030) {tmdb-900090}.mkv"}})
    ARR["series"] = [{"id": 50, "path": "/data/disques/series/essai/" + SERIES_ESSAI[0], "statistics": {"episodeFileCount": 2}}]


class Faux(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _rep(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        REQUETES.append(("GET", self.server.nom, self.path, None))
        self._rep(ARR["movie"] if self.path.endswith("/movie") else ARR["series"] if self.path.endswith("/series") else [])

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        REQUETES.append(("POST", self.server.nom, self.path, corps))
        for f in list(SUR_POST):
            f()
        self._rep({"id": 1, "name": corps.get("name")}, 201)

    do_PUT = do_DELETE = lambda self: (REQUETES.append(("INTERDIT", self.server.nom, self.path, None)), self._rep({}, 405))


def serveur(nom):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Faux); s.nom = nom
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/api/v3" % s.server_address[1]


os.environ["EVT_RADARR"], os.environ["EVT_SONARR"] = serveur("radarr"), serveur("sonarr")

# ------------------------------------------------------------------------------------------------ fausse pile
open(P + "/.env", "w").write("LIBRARY_ROOT=%s\n" % POOL)
open(P + "/compose.yaml", "w", encoding="utf-8").write("""services:
  radarr:
    volumes:
      - { type: bind, source: "${LIBRARY_ROOT}", target: /data/library }
      - { type: bind, source: "%(t)s/Films", target: /data/trident/films }
      - { type: bind, source: "%(v)s", target: /data/disques, bind: { propagation: rslave } }   # comme le patch proposé : UN volume
  sonarr:
    volumes:
      - { type: bind, source: "%(t)s/Séries", target: /data/trident/series }
      - { type: bind, source: "%(v)s", target: /data/disques, bind: { propagation: rslave } }   # comme le patch proposé : UN volume
  samba:
    volumes:
      - { type: bind, source: "%(t)s/Films", target: /srv-trident/films, read_only: true }
      - { type: bind, source: "%(t)s/Séries", target: /srv-trident/series, read_only: true }
      - { type: bind, source: "%(v)s", target: /srv-disques, read_only: true, bind: { propagation: rslave } }
""" % {"t": TRIDENT, "v": V})
open(P + "/config/samba/config.yml", "w").write("share:\n  - name: trident\n    path: /srv-trident\n  - name: disques\n    path: /srv-disques\n")
os.environ["EVT_SAMBA"] = P + "/config/samba/config.yml"
os.environ["EVT_BIBLIO_FILE"] = P + "/config/demandes/data/biblio-file.jsonl"


def registre():
    return {"version": 1, "genere_le": "2031-01-15", "disques": [
        {"id": "uuid:" + U_TRIDENT, "identifiants": {"uuid": U_TRIDENT, "serie": "FAUX0001", "partition": 2, "by_id": ["usb-FAUX_TRIDENT-0:0-part2"]},
         "nom": "Trident", "alias": "trident", "role": "bibliotheque-perso", "lieu": "station", "etat": "present", "montage": TRIDENT,
         "arborescence": ["Films", "Séries"], "seuils": {"arret_go": 300}, "conteneurs": [], "arrivee": "2031-01-02"},
        {"id": "uuid:" + U_WD, "identifiants": {"uuid": U_WD, "serie": "FAUX0002", "partition": 1}, "nom": "media-faux", "role": "pool",
         "pool": POOL, "lieu": "station", "etat": "present", "montage": WD, "conteneurs": [], "arborescence": [], "arrivee": "2031-01-02"},
        {"id": "uuid:" + U_ESSAI, "identifiants": {"uuid": U_ESSAI, "serie": "FAUX0003", "partition": 1, "by_id": ["usb-FAUX_ESSAI-0:0-part1"]},
         "nom": "Archives", "alias": "essai", "role": "bibliotheque-perso", "lieu": "station", "etat": "present", "montage": ESSAI,
         "arborescence": ["Films", "Séries"], "seuils": {"arret_go": 10}, "conteneurs": [], "arrivee": "2031-01-10",
         "vitrine": [{"genre": "films", "dossier": "Films", "point": V + "/films/essai"},
                     {"genre": "series", "dossier": "Séries", "point": V + "/series/essai"}]}],
        "pools": [{"montage": POOL, "alias": "pool", "branches": ["uuid:" + U_WD], "seuils": {}}]}


# ------------------------------------------------------------------------------------------------ modèle de la machine
M = {}


def machine_reset():
    M.clear()
    M["disques"] = {"trident": {"dev": "sdb", "part": "sdb2", "uuid": U_TRIDENT, "label": "Trident", "fs": "ntfs3", "serie": "FAUX0001"},
                    "wd": {"dev": "sda", "part": "sda1", "uuid": U_WD, "label": "media-faux", "fs": "ext4", "serie": "FAUX0002"},
                    "essai": {"dev": "sdc", "part": "sdc1", "uuid": U_ESSAI, "label": "Archives", "fs": "ext4", "serie": "FAUX0003"}}
    M["montages"] = {TRIDENT: {"source": "/dev/sdb2", "fstype": "ntfs3", "fs": "rw", "vfs": "rw", "fsroot": "/", "id": 101},
                     WD: {"source": "/dev/sda1", "fstype": "ext4", "fs": "rw", "vfs": "rw", "fsroot": "/", "id": 102},
                     POOL: {"source": "media-pool", "fstype": "fuse.mergerfs", "fs": "rw", "vfs": "rw", "fsroot": "/", "id": 103},
                     ESSAI: {"source": "/dev/sdc1", "fstype": "ext4", "fs": "rw", "vfs": "rw", "fsroot": "/", "id": 104}}
    M["immuables"] = {V + "/films/essai", V + "/series/essai"}
    M["occupes"] = set()
    M["demarre"] = "2031-01-15T12:00:00.000000000Z"
    M["appels"], M["veille"], M["notifs"], M["lsblk"] = [], [], [], 0
    M["sur_lsblk"] = []
    M["prochain_id"] = 200
    M["figes"], M["sans_propagation"], M["arretes"], M["transforme"] = {}, set(), set(), {}
    M["fuser"] = []                 # pids qui « utilisent » un disque (fuser -m) ; liste de listes = une réponse par appel
    M["lsblk_ko"] = False


# conteneurs : (pid, [(source hôte, cible, rslave, lecture seule)]) — mêmes volumes que le faux compose.yaml
CONT = {"radarr": (4001, [(POOL, "/data/library", False, False), (TRIDENT + "/Films", "/data/trident/films", False, False), (V, "/data/disques", True, False)]),
        "sonarr": (4002, [(TRIDENT + "/Séries", "/data/trident/series", False, False), (V, "/data/disques", True, False)]),
        "samba": (4003, [(TRIDENT + "/Films", "/srv-trident/films", False, True), (TRIDENT + "/Séries", "/srv-trident/series", False, True),
                         (V, "/srv-disques", True, True)])}


def _esc(x):
    return x.replace("\\", "\\134").replace(" ", "\\040")


def mountinfo_de(c):
    """Ce que voit le conteneur c : chaque volume tel qu'il était à la création (ici : l'état actuel de l'hôte), et les montages posés
    dessous ensuite seulement par les volumes rslave (propagation) ; M["figes"][c] = vue figée (conteneur pas recréé)."""
    if c in M["figes"]:
        return M["figes"][c]
    if c in M["transforme"]:
        return M["transforme"][c](mountinfo_de_brut(c))
    return mountinfo_de_brut(c)


def mountinfo_de_brut(c):
    lignes, n = [], 10
    for src, tgt, rslave, ro in CONT[c][1]:
        hm = max((t for t in M["montages"] if src == t or src.startswith(t + "/")), key=len, default=None)
        if hm:
            m = M["montages"][hm]
            racine, source, fst, opts = (m["fsroot"].rstrip("/") + src[len(hm):]) or "/", m["source"], m["fstype"], m["vfs"]
        else:
            racine, source, fst, opts = src, "/dev/nvme0n1p1", "ext4", "rw"
        n += 1
        lignes.append("%d 1 0:%d %s %s %s,relatime - %s %s rw" % (n, n, _esc(racine), _esc(tgt), "ro" if ro else opts, fst, source))
        if rslave and c not in M["sans_propagation"]:
            for t2, m2 in sorted(M["montages"].items()):
                if t2.startswith(src + "/"):
                    n += 1
                    # copie propagée : drapeau ro/rw DU MONTAGE LIÉ au moment de la liaison (vfs_c) ; un remontage ultérieur du
                    # point de l'hôte ne lui arrive pas (comme le noyau, éprouvé sous unshare)
                    lignes.append("%d 1 0:%d %s %s %s,relatime - %s %s rw" % (n, n, _esc(m2["fsroot"]), _esc(tgt + t2[len(src):]),
                                                                          "ro" if ro else m2.get("vfs_c", m2["vfs"]), m2["fstype"], m2["source"]))
    return "\n".join(lignes) + "\n"


def proc_maj():
    """Faux /proc : self (espace de noms de l'hôte), les trois conteneurs, et un processus de l'hôte (pid 4100)."""
    shutil.rmtree(PROC, ignore_errors=True)
    for pid, ns, nom in (("self", "mnt:[1]", "essai"), ("4100", "mnt:[1]", "smbd")):
        os.makedirs(PROC + "/%s/ns" % pid); os.symlink(ns, PROC + "/%s/ns/mnt" % pid)
        open(PROC + "/%s/comm" % pid, "w").write(nom + "\n")
        open(PROC + "/%s/mountinfo" % pid, "w").write("1 0 0:1 / / rw - ext4 /dev/nvme0n1p1 rw\n")
    for c, (pid, _) in CONT.items():
        if c in M["arretes"]:
            continue
        os.makedirs(PROC + "/%d/ns" % pid); os.symlink("mnt:[%d]" % pid, PROC + "/%d/ns/mnt" % pid)
        open(PROC + "/%d/comm" % pid, "w").write(c + "\n")
        open(PROC + "/%d/mountinfo" % pid, "w").write(mountinfo_de(c))
        # evenements-montage-vivant-20270102 : vue du conteneur par /proc/<pid>/root (liens vers le dossier que voit l'hôte, ou vers une
        # copie pour un conteneur qui garde un autre dossier)
        for hote, cible, _, _ in CONT[c][1]:
            if M.get("racines") in ("vivantes", "autre"):
                vue = PROC + "/%d/root" % pid + cible
                os.makedirs(os.path.dirname(vue), exist_ok=True)
                os.symlink(hote if M["racines"] == "vivantes" else T + "/copie-morte", vue)


def lsblk_json():
    racine = {"name": "nvme0n1", "path": "/dev/nvme0n1", "type": "disk", "size": 10 ** 12, "tran": "nvme", "serial": "SYS", "model": "SYS",
              "children": [{"name": "nvme0n1p1", "path": "/dev/nvme0n1p1", "type": "part", "fstype": "ext4", "uuid": "0000", "size": 10 ** 12,
                            "mountpoints": ["/"]}]}
    out = [racine]
    for d in M["disques"].values():
        pts = [t for t, m in M["montages"].items() if m["source"] == "/dev/" + d["part"] and m["fsroot"] == "/"]
        out.append({"name": d["dev"], "path": "/dev/" + d["dev"], "type": "disk", "size": 4 * 10 ** 12, "tran": "usb", "serial": d["serie"],
                    "model": "FAUX", "wwn": None, "children": [{"name": d["part"], "path": "/dev/" + d["part"], "type": "part", "fstype": d["fs"],
                                                                "label": d["label"], "uuid": d["uuid"], "partuuid": None, "size": 4 * 10 ** 12,
                                                                "mountpoints": pts or [None]}]})
    return {"blockdevices": out}


def findmnt_json():
    fs = [{"target": "/", "source": "/dev/nvme0n1p1", "fstype": "ext4", "fs-options": "rw", "vfs-options": "rw", "fsroot": "/", "avail": 10 ** 11, "id": 1}]
    for t, m in sorted(M["montages"].items()):
        fs.append({"target": t, "source": m["source"], "fstype": m["fstype"], "fs-options": m["fs"], "vfs-options": m["vfs"], "fsroot": m["fsroot"],
                   "avail": 2 * 10 ** 12, "id": m["id"]})
    return {"filesystems": fs}


def fausse_commande(args, timeout=30):
    M["appels"].append(list(args))
    if args[0] == "lsblk":
        if M["lsblk_ko"]:
            return 1, "", "lsblk: panne simulée"
        M["lsblk"] += 1
        for f in list(M["sur_lsblk"]):
            f()
        return 0, json.dumps(lsblk_json()), ""
    if args[0] == "findmnt":
        return 0, json.dumps(findmnt_json()), ""
    if args[0] == "lsattr":
        return (0, ("----i---------e------- " if args[-1] in M["immuables"] else "--------------e------- ") + args[-1], "")
    if args[0] == "docker":
        if "{{.State.Pid}}" in args:
            proc_maj()
            c = args[-1][len("media-"):]
            return (0, "0\n", "") if c in M["arretes"] else (0, "%d\n" % CONT[c][0], "")
        return 0, M["demarre"] + "\n", ""
    if args[0] == "fuser":
        proc_maj()
        r = M["fuser"].pop(0) if M["fuser"] and isinstance(M["fuser"][0], list) else list(M["fuser"])
        if M.get("fuser_err"):
            return M["fuser_err"]
        return (0, " ".join(" %d" % p for p in r), args[-1] + ":") if r else (1, "", "")
    if args[0] == sys.executable:                     # lecture témoin : vraie liste du faux dossier
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    return 127, "", "commande inattendue dans l'essai : %s" % args[0]


def faux_monter(args):
    """Faux mount / umount : met à jour le modèle (rien de réel)."""
    M["appels"].append(["MONTER"] + list(args))
    if args[0] == "umount":
        cible = args[-1]
        if cible in M["occupes"]:
            return 32, "", "umount: %s: target is busy." % cible
        M["montages"].pop(cible, None)
        return 0, "", ""
    for motif, rep in list(M.get("pannes_mount", {}).items()):     # échec simulé d'une étape (cible ou forme)
        if motif(args):
            return rep
    if "--bind" in args:
        src, cible = args[-2], args[-1]
        if src in M["montages"]:                 # liaison d'un point de montage : elle en reprend le drapeau ro/rw
            m = M["montages"][src]; vfs, racine = m["vfs"], m["fsroot"]
        else:
            hote = max((t for t in M["montages"] if src.startswith(t + "/")), key=len)
            m = M["montages"][hote]; vfs, racine = "rw", src[len(hote):]
        M["prochain_id"] += 1
        M["montages"][cible] = {"source": m["source"], "fstype": m["fstype"], "fs": m["fs"], "vfs": vfs, "vfs_c": vfs, "fsroot": racine,
                                "id": M["prochain_id"]}
        return 0, "", ""
    if args[1] == "-o" and args[2].startswith("remount,bind,"):
        M["montages"][args[-1]]["vfs"] = args[2].split(",")[-1]      # l'hôte seulement : vfs_c (copies des conteneurs) inchangé
        return 0, "", ""
    return 1, "", "forme inattendue"


def fausse_veille(*args):
    M["veille"].append(list(args))
    if args[0] == "--garde":
        return (1, "", "garde : quarantaine") if os.path.exists(ETAT + "/quarantaine-" + args[1]) else (0, "", "")
    if args[0] == "--appliquer":
        for cle, d, point in (("trident", "trident", TRIDENT), ("pool", "wd", WD)):
            if (d not in M["disques"] or point not in M["montages"]) and not os.path.exists(ETAT + "/quarantaine-" + cle):
                open(ETAT + "/quarantaine-" + cle, "w").write("Quarantaine posée par la fausse veille : disque absent\n")
        return 0, "", ""
    if args[0] == "--acquitter":
        f = ETAT + "/quarantaine-" + args[1]
        if "--appliquer" in args and os.path.exists(f):
            os.replace(f, f + ".levee-essai")
        return 0, "quarantaine levée", ""
    return 2, "", ""


spec = importlib.util.spec_from_file_location("evt", PILE + "/scripts/disques-evenements.py")
E = importlib.util.module_from_spec(spec); spec.loader.exec_module(E)
E.commande, E.monter, E.veille = fausse_commande, faux_monter, fausse_veille
E.notifier = lambda titre, texte, priorite=3: M["notifs"].append((titre, texte)) or True
HEURE = [time.mktime((2031, 1, 15, 14, 0, 0, 0, 0, -1))]
E.maintenant = lambda: HEURE[0]
open(P + "/config/disques-evenements.json", "w").write(json.dumps({"stabilisation_s": 0}))

OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:700] if detail and not cond else ""), flush=True)


def ecrire(chemin, octets=1000):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "wb") as h:
        h.write(b"x" * octets)


def contenu_reset():
    for d in (ESSAI + "/Films", ESSAI + "/Séries", TRIDENT + "/Films"):
        shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    for f in FILMS_ESSAI:
        ecrire("%s/Films/%s/%s.mkv" % (ESSAI, f, f))
    for i in range(55):                                   # 55 dossiers de films inconnus de Radarr : demande Kodi en deux fichiers (50 + 5)
        ecrire("%s/Films/Film Invente %02d (2040) {tmdb-%d}/Film Invente %02d.mkv" % (ESSAI, i, 910000 + i, i))
    for e in ("S01E01", "S01E02"):
        ecrire("%s/Séries/%s/Season 01/Les Iles Lointaines - %s.mkv" % (ESSAI, SERIES_ESSAI[0], e))
    ecrire(TRIDENT + "/Films/Le Grand Large (2030) {tmdb-900090}/Le Grand Large (2030) {tmdb-900090}.mkv")


def tout_reset():
    shutil.rmtree(ETAT, ignore_errors=True); os.makedirs(ETAT)
    open(P + "/config/disques.json", "w").write(json.dumps(registre()))
    machine_reset(); arr_reset(); contenu_reset(); REQUETES.clear(); SUR_POST.clear()
    HEURE[0] = time.mktime((2031, 1, 15, 14, 0, 0, 0, 0, -1))


DERNIER = [None]


def passage(appliquer=True, evenement=False):
    M["notifs"].clear(); REQUETES.clear(); M["appels"].clear(); M["veille"].clear()
    DERNIER[0] = E.Passage(appliquer, evenement)
    return DERNIER[0].lancer(P + "/config/disques.json")


def E_lignes():
    return DERNIER[0].lignes if DERNIER[0] else []


def posts():
    return [(r[1], r[3]) for r in REQUETES if r[0] == "POST"]


def interdits():
    return [r for r in REQUETES if r[0] not in ("GET", "POST") or (r[0] == "POST" and (r[2] != "/api/v3/command" or r[3].get("name") not in ("RescanMovie", "RescanSeries")))]


def demandes():
    fs = [f for f in __import__("glob").glob(ETAT + "/scans-kodi/*.json") if not f.endswith(".resultat.json")]
    return [json.load(open(f)) for f in sorted(fs, key=lambda f: (os.stat(f).st_mtime_ns, -len(json.load(open(f))["dossiers"])))]


def montes(motif):
    return [a for a in M["appels"] if a[0] == "MONTER" and a[1] == motif]


def reg():
    return json.load(open(P + "/config/disques.json"))


def entree(u):
    return next(d for d in reg()["disques"] if d["id"] == "uuid:" + u)


# ================================================================================================ 1. premier passage : ajout du disque validé
print("1. ajout d'un disque validé (vitrine, indexation « ajout »)")
tout_reset()
code = passage()
verif("code 0, deux liaisons de vitrine créées par mount --bind (jamais le disque lui-même)",
      code == 0 and sorted(a[-1] for a in montes("mount")) == [V + "/films/essai", V + "/series/essai"]
      and all(a[2] == "--bind" for a in montes("mount")), montes("mount"))
verif("rescans ciblés par identifiant : les 5 films et la série du disque, rien du Trident ; seules commandes RescanMovie/RescanSeries",
      sorted((n, c.get("movieId", c.get("seriesId"))) for n, c in posts()) == sorted([("radarr", 10 + i) for i in range(5)] + [("sonarr", 50)])
      and not interdits(), posts())
dem = demandes()
verif("demandes Kodi v1 : 61 dossiers en deux fichiers (50 + 11), motif « ajout », un dossier par titre, jamais une racine",
      [len(x["dossiers"]) for x in dem] == [50, 11] and all(x["v"] == 1 and x["motif"] == "ajout" and x["disque"] == "uuid:" + U_ESSAI for x in dem)
      and all(re.match(r"^\d{8}-\d{6}-[0-9a-f]{6}$", x["id"]) for x in dem), [len(x["dossiers"]) for x in dem])
tous = [y for x in dem for y in x["dossiers"]]
verif("chemins Kodi tirés de compose.yaml et de la configuration Samba : smb://<station>/disques/films/essai/<film>/",
      all(y["kodi"].startswith("smb://192.0.2.38/disques/") and y["kodi"].endswith("/") and y["kodi"].count("/") == 7 for y in tous)
      and any(y["genre"] == "tv" and y["kodi"] == "smb://192.0.2.38/disques/series/essai/%s/" % SERIES_ESSAI[0] for y in tous)
      and all(y["local"].startswith(V + "/") for y in tous), tous[:2])
verif("chaque fichier de demande a exactement les champs du format v1", all(set(x) == {"v", "id", "motif", "disque", "montage", "cree", "dossiers"}
      and all(set(y) == {"genre", "kodi", "local"} for y in x["dossiers"]) for x in dem))
code = passage()
verif("passage suivant sans changement : rien à faire, aucun POST, aucune nouvelle demande, aucun montage",
      code == 0 and not posts() and len(demandes()) == 2 and not montes("mount") and not M["notifs"], (posts(), M["notifs"]))

# ================================================================================================ 2. débranché pendant une lecture
print("2. disque débranché pendant une lecture (liaison occupée)")
del M["disques"]["essai"]; M["montages"].pop(ESSAI)
M["occupes"].add(V + "/films/essai")
code = passage()
verif("noté « absent » au registre, jamais « vide »", entree(U_ESSAI)["etat"] == "absent")
verif("quarantaine-essai posée (même fichier que disques-veille), aucune garde nouvelle", os.path.exists(ETAT + "/quarantaine-essai"))
verif("aucun rescan, aucune demande Kodi, aucune écriture vers Radarr ou Sonarr", not posts() and len(demandes()) == 2)
verif("umount simple tenté sur les deux liaisons, jamais -l ni -f", sorted(a[-1] for a in montes("umount")) == [V + "/films/essai", V + "/series/essai"]
      and all(len(a) == 3 for a in montes("umount")), montes("umount"))
verif("liaison occupée laissée en place, l'autre retirée", V + "/films/essai" in M["montages"] and V + "/series/essai" not in M["montages"])
verif("point 1 : disque absent, le point de vitrine est TOTALEMENT VIDE (aucun fichier, même caché : Radarr/Sonarr FolderEmpty)",
      os.listdir(V + "/series/essai") == [] and os.listdir(V + "/films/essai") == [], (os.listdir(V + "/series/essai"), os.listdir(V + "/films/essai")))
verif("point 1 : le repère d'absence est HORS de toute racine (<état>/absents/essai), jamais sous la vitrine",
      os.path.isfile(ETAT + "/absents/essai") and not [f for b, _, fs in os.walk(V) for f in fs], [f for b, _, fs in os.walk(V) for f in fs])
verif("une notification claire (absent, rien effacé)", len(M["notifs"]) == 1 and "absent" in M["notifs"][0][1] and "Rien n'est effacé" in M["notifs"][0][1], M["notifs"])
try:
    E.monter.__wrapped__ if False else None
    import types as _t
    vrai = importlib.util.module_from_spec(spec); spec.loader.exec_module(vrai)
    vrai.commande = lambda *a, **k: (0, "", "")
    refus = []
    for args in (["umount", "-l", V + "/films/essai"], ["umount", "-f", V + "/films/essai"], ["mount", "--bind", ESSAI, TRIDENT], ["umount", ESSAI]):
        try:
            vrai.monter(args); refus.append(False)
        except ValueError:
            refus.append(True)
    verif("la vraie fonction monter() refuse umount -l, umount -f, et toute cible hors de la vitrine (le disque n'est jamais démonté)", all(refus), refus)
except Exception as ex:
    verif("monter() chargée", False, ex)
M["occupes"].clear()
code = passage()
verif("passage suivant : la liaison libérée est retirée, plus de nouvelle alerte", V + "/films/essai" not in M["montages"] and not M["notifs"], M["notifs"])
verif("point 1 : le texte de l'installeur et du partage Samba ne posent plus aucun fichier dans un point de vitrine",
      ".disque-absent" not in open(PILE + "/scripts/disques-evenements-installer.sh", encoding="utf-8").read().replace("« .disque-absent »", "")
      and "veto files" not in open(PILE + "/plan/disques-evenements-20261230/samba-partage-disques.yml", encoding="utf-8").read().split("# Plus de")[0])

# ================================================================================================ 3. rebranché sur un autre /dev
print("3. retour du même disque sur un autre /dev")
M["disques"]["essai"] = {"dev": "sdf", "part": "sdf1", "uuid": U_ESSAI, "label": "Archives", "fs": "ext4", "serie": "FAUX0003"}
M["montages"][ESSAI] = {"source": "/dev/sdb2", "fstype": "ext4", "fs": "rw", "vfs": "rw", "fsroot": "/", "id": 150}   # monté depuis l'ancien nom
code = passage()
verif("montage mort (monté depuis un autre périphérique) : rien remis, aucun rescan", not montes("mount") and not posts()
      and E.lire_json(E.ETAT)["disques"]["uuid:" + U_ESSAI]["etat"] == "montage-mort")
M["montages"][ESSAI] = {"source": "/dev/sdf1", "fstype": "ext4", "fs": "rw", "vfs": "rw", "fsroot": "/", "id": 151}
ecrire("%s/Films/Nouveau Venu (2041) {tmdb-920000}/Nouveau Venu (2041) {tmdb-920000}.mkv" % ESSAI)     # ajouté pendant l'absence
ecrire("%s/Films/%s/%s.mkv" % (ESSAI, FILMS_ESSAI[1], FILMS_ESSAI[1]), 2000)                          # fichier remplacé pendant l'absence
code = passage()
verif("revenu sur /dev/sdf1 (même UUID) : registre « present », quarantaine TENUE (disques-veille ne connaît pas ce disque)",
      entree(U_ESSAI)["etat"] == "present" and os.path.exists(ETAT + "/quarantaine-essai"))
verif("vitrine remise en LECTURE SEULE tant que la quarantaine tient", M["montages"][V + "/films/essai"]["vfs"] == "ro"
      and M["montages"][V + "/series/essai"]["vfs"] == "ro")
verif("aucune indexation pendant la quarantaine", not posts() and len(demandes()) == 2)
verif("--acquitter refusé pour « trident » et « pool » (c'est disques-veille qui les tient)", E.acquitter("trident", True) == 2 and E.acquitter("pool", True) == 2)
verif("--acquitter essai (simulation) ne lève rien", E.acquitter("essai", False) == 0 and os.path.exists(ETAT + "/quarantaine-essai"))
verif("--acquitter essai --appliquer : disque sain, quarantaine levée (copie .levee-…)", E.acquitter("essai", True) == 0 and not os.path.exists(ETAT + "/quarantaine-essai"))
code = passage()
dem = demandes()
verif("après la quarantaine : vitrine en lecture-écriture", M["montages"][V + "/films/essai"]["vfs"] == "rw")
verif("indexation ciblée : un seul rescan, celui du film changé (id 11) ; le nouveau dossier n'est pas encore dans Radarr",
      posts() == [("radarr", {"name": "RescanMovie", "movieId": 11})], posts())
verif("une demande Kodi « retour » avec les deux seuls dossiers nouveaux ou changés",
      len(dem) == 3 and dem[-1]["motif"] == "retour" and sorted(os.path.basename(y["local"].rstrip("/")) for y in dem[-1]["dossiers"])
      == sorted(["Nouveau Venu (2041) {tmdb-920000}", FILMS_ESSAI[1]]), dem[-1] if dem else None)
# retour SANS changement
del M["disques"]["essai"]; M["montages"].pop(ESSAI); passage()
os.replace(ETAT + "/quarantaine-essai", ETAT + "/q-essai-de-cote"); os.unlink(ETAT + "/q-essai-de-cote")
M["disques"]["essai"] = {"dev": "sdc", "part": "sdc1", "uuid": U_ESSAI, "label": "Archives", "fs": "ext4", "serie": "FAUX0003"}
M["montages"][ESSAI] = {"source": "/dev/sdc1", "fstype": "ext4", "fs": "rw", "vfs": "rw", "fsroot": "/", "id": 160}
passage()
verif("retour sans aucun changement : AUCUNE demande Kodi, aucun rescan", len(demandes()) == 3 and not posts(), posts())

# ================================================================================================ 4. deux disques de même nom
print("4. deux disques de même nom")
M["disques"]["inconnu"] = {"dev": "sdg", "part": "sdg1", "uuid": U_INCONNU, "label": "Archives", "fs": "ntfs3", "serie": "FAUX0009"}
code = passage()
r = reg()
nouveaux = [d for d in r["disques"] if d["id"] == "uuid:" + U_INCONNU]
verif("le disque inconnu de même nom est inscrit « a-classer », distinct du disque connu", len(nouveaux) == 1 and nouveaux[0]["role"] == "a-classer"
      and entree(U_ESSAI)["role"] == "bibliotheque-perso", nouveaux)
verif("rien monté, rien écrit pour lui ; la notification propose l'assistant et prévient de l'homonymie",
      not montes("mount") and any("assistant" in t and "même nom" in t for _, t in M["notifs"]), M["notifs"])
verif("registre toujours valide après l'inscription", not __import__("disques").valider(r), __import__("disques").valider(r))
code = passage()
verif("passage suivant : il est connu (« a-classer »), plus de notification", not M["notifs"], M["notifs"])
del M["disques"]["inconnu"]

# ================================================================================================ 5. monté en lecture seule
print("5. disque monté en lecture seule")
M["montages"][ESSAI]["fs"] = "ro"
passage()
verif("lecture seule : quarantaine, vitrine en lecture seule, aucune indexation", os.path.exists(ETAT + "/quarantaine-essai")
      and M["montages"][V + "/films/essai"]["vfs"] == "ro" and not posts())


def raisons_essai():
    return [e.get("raisons") for k, e in E.lire_json(E.ETAT)["disques"].items() if U_ESSAI in k]


verif("vitrine-etape2 : en lecture seule, la raison est inscrite à l'état", raisons_essai() == [["monté en lecture seule"]], raisons_essai())
M["montages"][ESSAI]["fs"] = "rw"; os.unlink(ETAT + "/quarantaine-essai"); passage()
verif("vitrine-etape2 : quarantaine levée, disque sain : l'état ne garde PLUS de raison (avant : « Films illisible » restait des jours)",
      raisons_essai() == [[]], raisons_essai())

# ================================================================================================ 6. monté vide, garde-fou des manquants
print("6. disque monté vide, puis mauvais disque (fichiers manquants)")
os.rename(ESSAI + "/Films", T + "/autre/Films"); os.rename(ESSAI + "/Séries", T + "/autre/Séries")
os.makedirs(ESSAI + "/Films"); os.makedirs(ESSAI + "/Séries")
passage()
etat_e = E.lire_json(E.ETAT)["disques"]["uuid:" + U_ESSAI]
verif("monté VIDE : pas pris pour un disque vide de titres ; quarantaine, liaisons retirées, aucun rescan, alerte",
      etat_e["etat"] == "vide" and os.path.exists(ETAT + "/quarantaine-essai") and V + "/films/essai" not in M["montages"] and not posts() and M["notifs"], etat_e)
os.unlink(ETAT + "/quarantaine-essai")
ecrire(ESSAI + "/Films/Autre Chose (2050) {tmdb-990000}/Autre Chose.mkv")          # « mauvais disque » : un seul film, aucun de ceux connus
ecrire(ESSAI + "/Séries/Autre Serie/Season 01/Autre - S01E01.mkv")
code = passage()
verif("plus de 10 % des fichiers connus introuvables : ARRÊT, alerte, aucun rescan, aucune demande Kodi",
      code == 1 and not posts() and len(demandes()) == 3 and any("introuvables" in t for t, _ in M["notifs"]), (code, posts(), M["notifs"]))
code = passage()
verif("point 7 : même panne au passage suivant : code 0 (pas d'OnFailure toutes les 5 min), aucune seconde alerte, toujours aucun rescan",
      code == 0 and not M["notifs"] and not posts(), (code, M["notifs"]))
shutil.rmtree(ESSAI + "/Films"); shutil.rmtree(ESSAI + "/Séries")
os.rename(T + "/autre/Films", ESSAI + "/Films"); os.rename(T + "/autre/Séries", ESSAI + "/Séries")
ecrire("%s/Films/%s/%s.mkv" % (ESSAI, FILMS_ESSAI[2], FILMS_ESSAI[2]), 3000); ecrire("%s/Films/%s/%s.mkv" % (ESSAI, FILMS_ESSAI[3], FILMS_ESSAI[3]), 3000)

# ================================================================================================ 7. montage qui revient pendant l'indexation
print("7. montage qui revient pendant l'indexation")
def remonter():
    M["prochain_id"] += 1
    if ESSAI in M["montages"]:
        M["montages"][ESSAI]["id"] = M["prochain_id"]
SUR_POST.append(remonter)
code = passage()
SUR_POST.clear()
verif("le montage change après le premier rescan : arrêt, un seul POST, aucune demande Kodi", len(posts()) == 1 and len(demandes()) == 3, posts())
verif("l'indexation reste « en attente » pour le passage suivant", E.lire_json(E.ETAT)["disques"]["uuid:" + U_ESSAI]["indexation"] == "en_attente")
code = passage()
verif("passage suivant, montage stable : les deux films changés rescannés, une demande Kodi « retour »",
      sorted(c["movieId"] for _, c in posts()) == [12, 13] and len(demandes()) == 4 and demandes()[-1]["motif"] == "retour", posts())

# ================================================================================================ 8. pool à une branche manquante
print("8. pool à une branche manquante")
M["montages"].pop(WD); del M["disques"]["wd"]
code = passage()
verif("branche manquante : quarantaine du pool (par disques-veille, puis le même fichier), alerte « pool incomplet »",
      os.path.exists(ETAT + "/quarantaine-pool") and ["--appliquer"] in M["veille"] and any("pool incomplet" in t for t, _ in M["notifs"]), M["veille"])
verif("aucun rescan, aucun montage", not posts() and not montes("mount"))
verif("branche notée « absent » au registre", entree(U_WD)["etat"] == "absent")
M["disques"]["wd"] = {"dev": "sda", "part": "sda1", "uuid": U_WD, "label": "media-faux", "fs": "ext4", "serie": "FAUX0002"}
M["montages"][WD] = {"source": "/dev/sda1", "fstype": "ext4", "fs": "rw", "vfs": "rw", "fsroot": "/", "id": 300}
passage()
verif("branche revenue : la quarantaine du pool reste (acquittement par disques-veille, acquitter_auto coupé)", os.path.exists(ETAT + "/quarantaine-pool"))
os.unlink(ETAT + "/quarantaine-pool")

# ================================================================================================ 9. plage 02:30-04:45
print("9. plage 02:30-04:45 : protection seulement")
HEURE[0] = time.mktime((2031, 1, 16, 3, 0, 0, 0, 0, -1))
del M["disques"]["essai"]; M["montages"].pop(ESSAI)
passage()
verif("à 03:00, retrait : la quarantaine agit et les liaisons sont retirées", os.path.exists(ETAT + "/quarantaine-essai") and V + "/films/essai" not in M["montages"])
os.unlink(ETAT + "/quarantaine-essai")
M["disques"]["essai"] = {"dev": "sdc", "part": "sdc1", "uuid": U_ESSAI, "label": "Archives", "fs": "ext4", "serie": "FAUX0003"}
M["montages"][ESSAI] = {"source": "/dev/sdc1", "fstype": "ext4", "fs": "rw", "vfs": "rw", "fsroot": "/", "id": 400}
ecrire("%s/Films/%s/%s.mkv" % (ESSAI, FILMS_ESSAI[4], FILMS_ESSAI[4]), 5000)
passage()
verif("à 03:00, retour : aucune liaison remise, aucun rescan, aucune demande Kodi", not montes("mount") and not posts() and len(demandes()) == 4)
HEURE[0] = time.mktime((2031, 1, 16, 4, 46, 0, 0, 0, -1))
passage()
verif("à 04:46 : vitrine remise et indexation du film changé (id 14)", len(montes("mount")) == 2 and posts() == [("radarr", {"name": "RescanMovie", "movieId": 14})], posts())

# ================================================================================================ 10. deux événements à la suite
print("10. deux événements à la suite (verrou, relance, stabilisation)")
h = open(E.VERROU, "a+"); fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB)
code = E.main(["--appliquer"])
verif("verrou tenu par un autre passage : code 4, rien fait, relance notée", code == 4 and os.path.exists(E.RELANCE))
h.close(); os.unlink(E.RELANCE)
compte = {"n": 0}
def relance_une_fois():
    compte["n"] += 1
    if compte["n"] == 1:
        open(E.RELANCE, "w").close()
M["sur_lsblk"].append(relance_une_fois)
M["lsblk"] = 0
code = E.main(["--appliquer"])
M["sur_lsblk"].clear()
verif("un événement arrivé pendant le passage : un second passage enchaîné, puis fin (pas de boucle)", code == 0 and compte["n"] >= 2 and not os.path.exists(E.RELANCE), compte)
open(P + "/config/disques-evenements.json", "w").write(json.dumps({"stabilisation_s": 0.01, "stabilisation_essais": 3}))
bascule = {"n": 0}
def clignote():
    bascule["n"] += 1
    if bascule["n"] % 2:
        M["disques"].pop("essai", None)
    else:
        M["disques"]["essai"] = {"dev": "sdc", "part": "sdc1", "uuid": U_ESSAI, "label": "Archives", "fs": "ext4", "serie": "FAUX0003"}
M["sur_lsblk"].append(clignote)
code = passage(evenement=True)
M["sur_lsblk"].clear()
verif("disque qui clignote (relevés différents) : protection seulement, aucune liaison ni indexation", not montes("mount") and not posts())
open(P + "/config/disques-evenements.json", "w").write(json.dumps({"stabilisation_s": 0}))
M["disques"]["essai"] = {"dev": "sdc", "part": "sdc1", "uuid": U_ESSAI, "label": "Archives", "fs": "ext4", "serie": "FAUX0003"}
for f in __import__("glob").glob(ETAT + "/quarantaine-*"):
    os.unlink(f)
passage(); passage()

# ================================================================================================ 11. registre illisible
print("11. registre illisible")
open(P + "/config/disques.json", "w").write("{ pas du json")
code = passage()
verif("registre illisible : code 1, une alerte, aucun montage, aucun appel à la veille, aucun POST, aucune quarantaine posée",
      code == 1 and len(M["notifs"]) == 1 and "illisible" in M["notifs"][0][0] and not montes("mount") and not montes("umount")
      and not M["veille"] and not posts() and not __import__("glob").glob(ETAT + "/quarantaine-*"), (M["notifs"], M["veille"]))
code = passage()
verif("point 3 : même registre illisible au passage suivant : pas de seconde alerte, code 0 (pas d'OnFailure toutes les 5 min)",
      code == 0 and not M["notifs"], (code, M["notifs"]))
open(P + "/config/disques.json", "w").write(json.dumps(registre()))
code = passage()
verif("point 3 : registre revenu : code 0, clé « registre-illisible » effacée", code == 0
      and "registre-illisible" not in E.lire_json(E.ETAT)["notifie"], E.lire_json(E.ETAT)["notifie"])
open(P + "/config/disques.json", "w").write("{ encore cassé")
code = passage()
verif("point 3 : seconde panne : de nouveau une alerte et le code 1 une fois", code == 1 and len(M["notifs"]) == 1
      and "illisible" in M["notifs"][0][0], (code, M["notifs"]))
code = passage()
verif("point 3 : seconde panne, passage suivant : 0, aucune alerte", code == 0 and not M["notifs"], (code, M["notifs"]))
os.unlink(P + "/config/disques.json")
verif("registre absent : rien à faire, code 0", passage() == 0 and not M["notifs"] and not montes("mount"))

# ================================================================================================ 12. Trident (hors vitrine, D5)
print("12. Trident : débranché pendant une copie, revenu avec des conteneurs à recréer")
tout_reset(); passage()
del M["disques"]["trident"]; M["montages"].pop(TRIDENT)
passage()
verif("Trident débranché : passage de disques-veille (quarantaine et arrêt des tâches gardées), quarantaine-trident présente",
      ["--appliquer"] in M["veille"] and os.path.exists(ETAT + "/quarantaine-trident"), M["veille"])
verif("Trident : aucune liaison de vitrine (D5), aucun umount", not montes("mount") and not montes("umount"))
M["disques"]["trident"] = {"dev": "sdh", "part": "sdh2", "uuid": U_TRIDENT, "label": "Trident", "fs": "ntfs3", "serie": "FAUX0001"}
M["montages"][TRIDENT] = {"source": "/dev/sdh2", "fstype": "ntfs3", "fs": "rw", "vfs": "rw", "fsroot": "/", "id": 500}
ecrire(TRIDENT + "/Films/Le Grand Large (2030) {tmdb-900090}/Le Grand Large (2030) {tmdb-900090}.mkv", 7000)
passage()
verif("Trident revenu : quarantaine tenue (seul disques-veille l'acquitte), aucun rescan", os.path.exists(ETAT + "/quarantaine-trident") and not posts())
E.veille("--acquitter", "trident", "--appliquer")
passage()
verif("quarantaine levée par disques-veille mais conteneurs démarrés AVANT le retour : aucune indexation, alerte « à recréer »",
      not posts() and any("recréer" in t for t, _ in M["notifs"]), M["notifs"])
M["demarre"] = time.strftime("%Y-%m-%dT%H:%M:%S.000000000Z", time.gmtime(HEURE[0] + 60))
passage()
dem = demandes()
verif("conteneurs recréés : rescan du seul film changé (id 90), demande Kodi smb://<station>/trident/films/<film>/",
      posts() == [("radarr", {"name": "RescanMovie", "movieId": 90})] and dem[-1]["motif"] == "retour"
      and dem[-1]["dossiers"] == [{"genre": "movie", "kodi": "smb://192.0.2.38/trident/films/Le Grand Large (2030) {tmdb-900090}/",
                                   "local": TRIDENT + "/Films/Le Grand Large (2030) {tmdb-900090}/"}], (posts(), dem[-1] if dem else None))

# ================================================================================================ 12 b. conteneurs anciens mais montage vivant
print("12 b. Trident revenu, conteneurs démarrés avant : recréation inutile s'ils lisent le montage actuel (evenements-montage-vivant)")
tout_reset(); M["demarre"] = "2020-01-01T00:00:00.000000000Z"; passage()
del M["disques"]["trident"]; M["montages"].pop(TRIDENT); passage()
M["disques"]["trident"] = {"dev": "sdh", "part": "sdh2", "uuid": U_TRIDENT, "label": "Trident", "fs": "ntfs3", "serie": "FAUX0001"}
M["montages"][TRIDENT] = {"source": "/dev/sdh2", "fstype": "ntfs3", "fs": "rw", "vfs": "rw", "fsroot": "/", "id": 501}
ecrire(TRIDENT + "/Films/Le Grand Large (2030) {tmdb-900090}/Le Grand Large (2030) {tmdb-900090}.mkv", 8192)
passage(); E.veille("--acquitter", "trident", "--appliquer")
os.makedirs(T + "/copie-morte/Le Grand Large (2030) {tmdb-900090}", exist_ok=True)
M["racines"] = "autre"; M["notifs"].clear(); passage()
verif("12 b : un conteneur qui voit un AUTRE dossier (ancien montage) : aucun rescan, alerte « à recréer » avec la raison",
      not posts() and any("recréer" in t for t, _ in M["notifs"]) and any("pas le dossier" in x for _, x in M["notifs"]), M["notifs"])
M["racines"] = "vivantes"; M["notifs"].clear(); passage()
verif("12 b : conteneurs démarrés avant le retour mais qui lisent le montage actuel (même dossier, lecture sans cache) : rescan ciblé sans recréation",
      posts() == [("radarr", {"name": "RescanMovie", "movieId": 90})], (posts(), M["notifs"]))
M["racines"] = None

# ================================================================================================ 12 c. liens vers debrid (chemin des conteneurs)
print("12 c. garde-fou des manquants : un lien présent sur le disque compte, même si sa cible n'existe que dans les conteneurs")
LC = T + "/liens-essai"
os.makedirs(LC + "/Film (2031)", exist_ok=True); os.makedirs(LC + "/Serie/Saison 1", exist_ok=True)
for c in (LC + "/Film (2031)/Film (2031).mkv", LC + "/Serie/Saison 1/S01E01.mkv", LC + "/Serie/Saison 1/S01E02.mkv"):
    if not os.path.lexists(c):
        os.symlink("/mnt/debrid-inexistant-essai/" + os.path.basename(c), c)
tl = [{"genre": "movie", "connus": 1, "fichier": LC + "/Film (2031)/Film (2031).mkv", "hote": LC + "/Film (2031)"},
      {"genre": "movie", "connus": 1, "fichier": LC + "/Absent (2032)/Absent.mkv", "hote": LC + "/Absent (2032)"},
      {"genre": "tv", "connus": 3, "fichier": None, "hote": LC + "/Serie"}]
verif("12 c : liens morts vus de l'hôte comptés présents ; film vraiment absent et épisode manquant comptés (5 connus, 2 absents)",
      E.manquants(tl) == (5, 2), E.manquants(tl))

# ================================================================================================ 13. biblio-file, réponses de la box, simulation
print("13. biblio-file.jsonl, réponses de la box, simulation sans écriture")
open(os.environ["EVT_BIBLIO_FILE"], "w").write(json.dumps({"genre": "movie", "dossier": "/data/disques/films/essai/" + FILMS_ESSAI[0]}) + "\n")
del M["disques"]["essai"]; M["montages"].pop(ESSAI); passage()
os.unlink(ETAT + "/quarantaine-essai")
M["disques"]["essai"] = {"dev": "sdc", "part": "sdc1", "uuid": U_ESSAI, "label": "Archives", "fs": "ext4", "serie": "FAUX0003"}
M["montages"][ESSAI] = {"source": "/dev/sdc1", "fstype": "ext4", "fs": "rw", "vfs": "rw", "fsroot": "/", "id": 600}
ecrire("%s/Films/%s/%s.mkv" % (ESSAI, FILMS_ESSAI[0], FILMS_ESSAI[0]), 8000)
ecrire("%s/Films/Encore Un (2042) {tmdb-930000}/Encore Un.mkv" % ESSAI)
n_avant = len(demandes())
passage()
dem = demandes()
verif("un dossier déjà dans biblio-file.jsonl n'a pas de seconde demande Kodi (le film importé y passe déjà)",
      len(dem) == n_avant + 1 and [os.path.basename(y["local"].rstrip("/")) for y in dem[-1]["dossiers"]] == ["Encore Un (2042) {tmdb-930000}"], dem[-1])
json.dump({"id": dem[-1]["id"], "resultat": "fait"}, open(ETAT + "/scans-kodi/%s.resultat.json" % dem[-1]["id"], "w"))
import io, contextlib
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    E.afficher_etat()
sortie = json.loads(buf.getvalue())
verif("--etat lit les réponses de la box (<id>.resultat.json) ; les autres demandes restent « en attente »",
      any(x["id"] == dem[-1]["id"] and x["resultat"] == "fait" for x in sortie["scans_kodi"])
      and any(x["resultat"] == "en attente" for x in sortie["scans_kodi"]), sortie["scans_kodi"][-2:])
verif("--etat masque les identifiants (quatre derniers caractères)", all(x["disque"].startswith(("uuid:…", "pool:")) for x in sortie["disques"]), sortie["disques"])


def photo():
    out = {}
    for base, _, fichiers in os.walk(T):
        for f in fichiers:
            p = os.path.join(base, f)
            if "/scripts/" in p:
                continue
            try:
                st = os.stat(p); out[p] = (st.st_size, st.st_mtime_ns)
            except OSError:
                pass
    return out


del M["disques"]["essai"]; M["montages"].pop(ESSAI)
avant = photo(); montages_avant = json.dumps(M["montages"], sort_keys=True)
code = passage(appliquer=False)
verif("--simuler sur un retrait : dit la quarantaine et le retrait des liaisons, mais n'écrit RIEN (état, registre, quarantaine, demandes)",
      photo() == avant and json.dumps(M["montages"], sort_keys=True) == montages_avant and not M["notifs"] and not posts()
      and not montes("umount"), set(photo()) ^ set(avant))

# ================================================================================================ 14. écritures interdites
print("14. écritures interdites")
refus = []
for corps in ({"name": "MoviesSearch", "movieIds": [10]}, {"name": "RescanMovie", "movieIds": [10]}, {"name": "RenameFiles", "movieId": 10}, {"name": "RescanMovie", "movieId": 10, "x": 1},
              {"name": "RefreshMovie", "movieIds": [10]}):
    try:
        E.http(os.environ["EVT_RADARR"] + "/command", corps); refus.append(False)
    except ValueError:
        refus.append(True)
try:
    E.http(os.environ["EVT_RADARR"] + "/movie/10", {"name": "RescanMovie", "movieId": 10}); refus.append(False)
except ValueError:
    refus.append(True)
verif("http() refuse recherche, renommage, rafraîchissement, champ en trop et tout POST hors /command", all(refus), refus)
verif("aucune requête autre que GET et POST /command Rescan* n'a atteint les faux Radarr et Sonarr de tout l'essai", not interdits())

# ================================================================================================ 15. empreinte stable d'un processus à l'autre
print("15. empreinte : hashlib, même valeur dans deux processus séparés")
tout_reset()
code_sig = ("import importlib.util,sys;s=importlib.util.spec_from_file_location('e',sys.argv[1]);m=importlib.util.module_from_spec(s);"
            "s.loader.exec_module(m);print(m._empreinte_dossier(sys.argv[2])['sig'])")
cible = "%s/Films/%s" % (ESSAI, FILMS_ESSAI[0])
sigs = []
for graine in ("1", "2"):
    env = dict(os.environ, PYTHONHASHSEED=graine)
    r = subprocess.run([sys.executable, "-I", "-c", code_sig, PILE + "/scripts/disques-evenements.py", cible], capture_output=True, text=True, env=env)
    sigs.append(r.stdout.strip() or r.stderr[-200:])
verif("point 2 : deux lancements de python3 -I (graines de hash() différentes) donnent la même empreinte, et la même qu'ici",
      sigs[0] == sigs[1] == E._empreinte_dossier(cible)["sig"] and re.match(r"^[0-9a-f]{16}$", sigs[0]), sigs)
corps_emp = open(PILE + "/scripts/disques-evenements.py", encoding="utf-8").read().split("def _empreinte_dossier")[1].split("def empreinte")[0]
verif("point 2 : plus aucun hash() dans le calcul de l'empreinte (hashlib.sha256)",
      not re.search(r"(?<![\w.])hash\(", "\n".join(l.split("#")[0] for l in corps_emp.splitlines())) and "hashlib.sha256" in corps_emp)

# ================================================================================================ 16. règle udev : retrait
print("16. règle udev : le retrait démarre l'unité")
regle = [l for l in open(PILE + "/scripts/99-media-disques.rules", encoding="utf-8").read().splitlines() if l and not l.startswith("#")]
verif("point 3 : ACTION==\"remove\" lance systemctl --no-block start media-disques-evenements.service (RUN+=)",
      any('ACTION=="remove"' in l and 'SUBSYSTEM=="block"' in l and 'KERNEL=="sd*"' in l
          and 'RUN+="/usr/bin/systemctl --no-block start media-disques-evenements.service"' in l for l in regle), regle)
verif("point 3 : SYSTEMD_WANTS reste pour l'arrivée seulement (jamais compté pour le retrait)",
      all("remove" not in l for l in regle if "SYSTEMD_WANTS" in l) and any("SYSTEMD_WANTS" in l and "add" in l for l in regle), regle)

# ================================================================================================ 17. preuve que les conteneurs voient le disque
print("17. indexation seulement si radarr, sonarr et samba voient le disque")
tout_reset(); passage()


def retour_avec_changement(n_film, octets):
    del M["disques"]["essai"]; M["montages"].pop(ESSAI); passage()
    for f in __import__("glob").glob(ETAT + "/quarantaine-*"):
        os.unlink(f)
    M["disques"]["essai"] = {"dev": "sdc", "part": "sdc1", "uuid": U_ESSAI, "label": "Archives", "fs": "ext4", "serie": "FAUX0003"}
    M["prochain_id"] += 1
    M["montages"][ESSAI] = {"source": "/dev/sdc1", "fstype": "ext4", "fs": "rw", "vfs": "rw", "fsroot": "/", "id": M["prochain_id"]}
    ecrire("%s/Films/%s/%s.mkv" % (ESSAI, FILMS_ESSAI[n_film], FILMS_ESSAI[n_film]), octets)


retour_avec_changement(3, 11111)
M["sans_propagation"] = {"samba"}             # racine de la vitrine pas « shared » (redémarrage) : samba ne reçoit pas la liaison
n_dem = len(demandes())
passage()
etat_e = E.lire_json(E.ETAT)["disques"]["uuid:" + U_ESSAI]
verif("point 4 : liaison posée mais samba ne la voit pas (mountinfo) : aucun rescan, aucune demande, alerte, indexation en attente",
      len(montes("mount")) == 2 and not posts() and len(demandes()) == n_dem and etat_e["indexation"] == "en_attente"
      and any("pas encore vu" in t and "media-samba" in x for t, x in M["notifs"]), (posts(), M["notifs"]))
passage()
verif("point 8 : même cause au passage suivant : pas de seconde alerte", not M["notifs"] and not posts(), M["notifs"])
M["sans_propagation"] = set()
passage()
verif("point 4 : samba la voit : rescan du seul film changé (id 13) et une demande Kodi", posts() == [("radarr", {"name": "RescanMovie", "movieId": 13})]
      and len(demandes()) == n_dem + 1, posts())
# radarr voit la liaison en lecture seule
retour_avec_changement(1, 22222)
M["transforme"]["radarr"] = lambda t: t.replace("/data/disques/films/essai rw,", "/data/disques/films/essai ro,")
passage()
verif("point 4 : radarr voit la liaison en lecture seule : aucune indexation", not posts() and any("lecture seule" in x for _, x in M["notifs"]), M["notifs"])
M["transforme"]["radarr"] = lambda t: "\n".join(l for l in t.splitlines() if "/data/disques" not in l) + "\n"
passage()
verif("point 4 : radarr ne voit plus rien sous /data/disques (conteneur figé) : aucune indexation", not posts())
M["transforme"].clear(); M["arretes"] = {"sonarr"}
passage()
verif("point 4 : media-sonarr arrêté (pid 0 par docker inspect) : aucune indexation", not posts() and E.lire_json(E.ETAT)["disques"]["uuid:" + U_ESSAI]["indexation"] == "en_attente")
M["arretes"] = set()
passage()
verif("point 4 : tout est visible : le film changé (id 11) est rescanné", posts() == [("radarr", {"name": "RescanMovie", "movieId": 11})], posts())
lus = [a for a in M["appels"] if a[0] == "docker"]
verif("point 4 : docker n'est appelé qu'en lecture (inspect)", lus and all(a[1] == "inspect" for a in lus), lus[:3])
# vitrine_remettre() en échec : aucune indexation
retour_avec_changement(2, 33333)
M["immuables"].discard(V + "/films/essai")
passage()
verif("point 4 : vitrine_remettre() échoue (point inscriptible) : aucune indexation, même pour les séries", not posts()
      and any("chattr +i manquant" in t for t, _ in M["notifs"]), M["notifs"])
# Trident : conteneurs « frais » mais qui gardent l'ancien montage (mountinfo figé sur le disque système)
M["immuables"].add(V + "/films/essai"); passage()
del M["disques"]["trident"]; M["montages"].pop(TRIDENT); passage()
os.unlink(ETAT + "/quarantaine-trident")
fige = {c: mountinfo_de(c) for c in CONT}
M["disques"]["trident"] = {"dev": "sdh", "part": "sdh2", "uuid": U_TRIDENT, "label": "Trident", "fs": "ntfs3", "serie": "FAUX0001"}
M["montages"][TRIDENT] = {"source": "/dev/sdh2", "fstype": "ntfs3", "fs": "rw", "vfs": "rw", "fsroot": "/", "id": 700}
ecrire(TRIDENT + "/Films/Le Grand Large (2030) {tmdb-900090}/Le Grand Large (2030) {tmdb-900090}.mkv", 9000)
M["demarre"] = time.strftime("%Y-%m-%dT%H:%M:%S.000000000Z", time.gmtime(HEURE[0] + 60))
M["figes"].update(fige)
passage()
verif("point 4 : Trident revenu, conteneurs démarrés après mais montage figé (disque système) : aucune indexation", not posts()
      and any("pas encore vu" in t for t, _ in M["notifs"]), M["notifs"])
M["figes"].clear()
passage()
verif("point 4 : conteneurs qui voient /dev/sdh2:/Films : le film du Trident est rescanné", posts() == [("radarr", {"name": "RescanMovie", "movieId": 90})], posts())

# ================================================================================================ 18. 120 titres, le montage bouge au 2e passage
print("18. 120 titres : aucun rescan perdu")
tout_reset()
FILMS_120 = ["Titre Invente %03d (2045) {tmdb-%d}" % (i, 950000 + i) for i in range(120)]
for f in FILMS_120:
    ecrire("%s/Films/%s/%s.mkv" % (ESSAI, f, f))
ARR["movie"] = [{"id": 1000 + i, "path": "/data/disques/films/essai/" + f, "hasFile": True, "movieFile": {"relativePath": f + ".mkv"}}
                for i, f in enumerate(FILMS_120)]
vus, par_passage = set(), []
code = passage()
par_passage.append(len(posts())); vus |= {c.get("movieId", c.get("seriesId")) for _, c in posts()}
etat_e = E.lire_json(E.ETAT)["disques"]["uuid:" + U_ESSAI]
verif("point 5 : 1er passage : 50 rescans, l'empreinte N'EST PAS encore enregistrée, le reste est gardé (en_cours)",
      par_passage[0] == 50 and etat_e.get("empreinte") is None and len(etat_e["en_cours"]["rescans"]) == 71 and not demandes(),
      (par_passage, etat_e.get("empreinte") is None, len((etat_e.get("en_cours") or {}).get("rescans", []))))
SUR_POST.append(remonter)
passage()
SUR_POST.clear()
par_passage.append(len(posts())); vus |= {c.get("movieId", c.get("seriesId")) for _, c in posts()}
etat_e = E.lire_json(E.ETAT)["disques"]["uuid:" + U_ESSAI]
verif("point 5 : 2e passage : le montage bouge, arrêt ; en_cours jeté, empreinte toujours absente, indexation en attente",
      par_passage[1] == 1 and etat_e.get("empreinte") is None and not etat_e.get("en_cours") and etat_e["indexation"] == "en_attente", par_passage)
for _ in range(6):
    if E.lire_json(E.ETAT)["disques"]["uuid:" + U_ESSAI].get("indexation") == "faite":
        break
    passage(); par_passage.append(len(posts())); vus |= {c.get("movieId", c.get("seriesId")) for _, c in posts()}
etat_e = E.lire_json(E.ETAT)["disques"]["uuid:" + U_ESSAI]
attendus = {1000 + i for i in range(120)} | {50}
verif("point 5 : au final TOUS les titres (120 films + la série) ont été rescannés, puis empreinte et demandes Kodi",
      attendus <= vus and etat_e["indexation"] == "faite" and len(etat_e["empreinte"]) >= 120 and demandes(), (par_passage, len(attendus - vus)))

# ================================================================================================ 19. clés de notification effacées
print("19. panne, retour, seconde panne : deux alertes")
tout_reset(); passage()


def deux_pannes(nom, casser, reparer, mot):
    casser(); passage(); a1 = [t for t, _ in M["notifs"] if mot in t]
    passage(); a2 = [t for t, _ in M["notifs"] if mot in t]
    reparer(); passage(); passage()
    casser(); passage(); a3 = [t for t, _ in M["notifs"] if mot in t]
    reparer(); passage()
    verif("point 8 : %s : alerte, pas de répétition, puis seconde alerte après le retour" % nom, len(a1) == 1 and not a2 and len(a3) == 1, (a1, a2, a3))


deux_pannes("relevé impossible", lambda: M.__setitem__("lsblk_ko", True), lambda: M.__setitem__("lsblk_ko", False), "relevé impossible")
deux_pannes("liaison inattendue (vitrine-autre)", lambda: M["montages"][V + "/films/essai"].__setitem__("source", "/dev/sdz9"),
            lambda: M["montages"][V + "/films/essai"].__setitem__("source", "/dev/sdc1"), "liaison inattendue")


def casser_prot():
    M["montages"].pop(V + "/films/essai", None); M["immuables"].discard(V + "/films/essai")


deux_pannes("point inscriptible (vitrine-prot)", casser_prot, lambda: M["immuables"].add(V + "/films/essai"), "chattr +i manquant")
U_BOX = "dddddddd-eeee-4fff-8000-111111111111"
r = reg()
r["disques"].append({"id": "uuid:" + U_BOX, "identifiants": {"uuid": U_BOX, "serie": "FAUX0BOX"}, "nom": "Boite", "role": "box", "lieu": "box",
                     "etat": "present", "montage": None, "conteneurs": [], "seuils": {}, "arborescence": [], "arrivee": "2031-01-03"})
open(P + "/config/disques.json", "w").write(json.dumps(r))
deux_pannes("disque de la box branché sur la station (box-)",
            lambda: M["disques"].__setitem__("box", {"dev": "sdk", "part": "sdk1", "uuid": U_BOX, "label": "Boite", "fs": "ext4", "serie": "FAUX0BOX"}),
            lambda: M["disques"].pop("box", None), "Disque de la box")

# ================================================================================================ 20. sonde : abandon sans attendre
print("20. sonde : lecture bloquée abandonnée sans wait()")
apres_kill = []


vrai_popen, vrai_lecteur = subprocess.Popen, E.LECTEUR


class PopenEspion(vrai_popen):
    def kill(self):
        self._tue = True
        return vrai_popen.kill(self)

    def wait(self, *a, **k):
        if getattr(self, "_tue", False):
            apres_kill.append("wait")
        return vrai_popen.wait(self, *a, **k)

    def communicate(self, *a, **k):
        if getattr(self, "_tue", False):
            apres_kill.append("communicate")
        return vrai_popen.communicate(self, *a, **k)


subprocess.Popen = PopenEspion
E.LECTEUR = [sys.executable, "-I", "-c", "import time; time.sleep(30)"]
t0 = time.time()
try:
    n = E.sonde(ESSAI + "/Films", 0.5)
finally:
    subprocess.Popen, E.LECTEUR = vrai_popen, vrai_lecteur
duree = time.time() - t0
verif("point 9 : lecture bloquée : None après le délai (%.1f s), processus tué, ni wait() ni communicate() après kill" % duree,
      n is None and duree < 3 and not apres_kill, (n, duree, apres_kill))
verif("point 9 : lecture normale toujours juste", E.sonde(ESSAI + "/Films", 5) == len(os.listdir(ESSAI + "/Films")))

# ================================================================================================ 21. --liberer
print("21. --liberer : retrait propre à la demande")
tout_reset(); passage()
dem_dis = []


def faux_demonter(d, args):
    M["appels"].append(["DEMONTER"] + list(args))
    if args != ["umount", d["montage"]]:
        raise ValueError("forme refusée")
    M["montages"].pop(d["montage"], None)
    return 0, "", ""


vrai_demonter = E.demonter_disque
E.demonter_disque = faux_demonter
E.dormir = lambda s: HEURE.__setitem__(0, HEURE[0] + s)
buf = io.StringIO()
M["fuser"] = [4100]; M["appels"].clear()
montages_avant = json.dumps(M["montages"], sort_keys=True)
with contextlib.redirect_stdout(buf):
    code = E.liberer("essai", False, P + "/config/disques.json")
verif("point 10 : --liberer en simulation (défaut) : code 0, rien fait (ni quarantaine, ni umount, ni démontage), étapes dites",
      code == 0 and not os.path.exists(ETAT + "/quarantaine-essai") and json.dumps(M["montages"], sort_keys=True) == montages_avant
      and not [a for a in M["appels"] if a[0] in ("MONTER", "DEMONTER")] and "Tu peux débrancher" in buf.getvalue()
      and "j'attendrais" in buf.getvalue(), buf.getvalue()[-600:])
verif("point 10 : main() : --liberer sans --appliquer = simulation", "--liberer" in open(PILE + "/scripts/disques-evenements.py", encoding="utf-8").read()
      and E.main(["--liberer"]) == 2)
M["fuser"] = [[4100], [4100], [], []]; M["appels"].clear()
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    code = E.liberer("essai", True, P + "/config/disques.json")
sortie = buf.getvalue()
ordre = [a[0] if a[0] != "MONTER" else "umount-vitrine" for a in M["appels"] if a[0] in ("fuser", "MONTER", "DEMONTER")]
verif("point 10 : --appliquer : quarantaine, attente de la fin de lecture (2 contrôles occupés), liaisons retirées, contrôle, démontage",
      code == 0 and os.path.exists(ETAT + "/quarantaine-essai") and ordre == ["fuser", "fuser", "fuser", "umount-vitrine", "umount-vitrine", "fuser", "DEMONTER"]
      and ESSAI not in M["montages"] and V + "/films/essai" not in M["montages"], (code, ordre, sortie[-500:]))
verif("point 10 : message clair « tu peux débrancher » ; jamais umount -l ni -f",
      "Tu peux débrancher" in sortie and "attends la fin de la lecture" in sortie
      and all(not set(a) & {"-l", "-f", "--lazy", "--force"} for a in M["appels"] if a[0] in ("MONTER", "DEMONTER")), sortie[-300:])
verif("point 10 : les points de vitrine restent vides, repère d'absence hors vitrine", os.listdir(V + "/films/essai") == [] and os.path.isfile(ETAT + "/absents/essai"))
code = passage()
verif("point 10 : le passage suivant voit « non monté » : noté absent, sans alerte de retrait (libéré à la demande), code 0",
      code == 0 and entree(U_ESSAI)["etat"] == "absent" and not any("Archives" in t for t, _ in M["notifs"]), M["notifs"])
# erreurs : on s'arrête et on dit pourquoi
tout_reset(); passage()
M["occupes"].add(V + "/series/essai"); M["fuser"] = []
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    code = E.liberer("essai", True, P + "/config/disques.json")
verif("point 10 : liaison occupée : ARRÊT avec la raison, disque NON démonté, quarantaine tenue",
      code == 1 and "ARRÊT" in buf.getvalue() and "occupée" in buf.getvalue() and ESSAI in M["montages"]
      and os.path.exists(ETAT + "/quarantaine-essai") and not [a for a in M["appels"] if a[0] == "DEMONTER"], buf.getvalue()[-300:])
M["occupes"].clear()
tout_reset(); passage()
M["fuser"] = [4100]
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    code = E.liberer("essai", True, P + "/config/disques.json")
verif("point 10 : lecture qui ne finit pas : arrêt après l'attente maximale, rien démonté", code == 1 and "toujours utilisé" in buf.getvalue()
      and ESSAI in M["montages"] and V + "/films/essai" in M["montages"], buf.getvalue()[-200:])
M["fuser"] = []
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    code = E.liberer("trident", True, P + "/config/disques.json")
verif("point 10 : Trident monté dans des conteneurs sans propagation : ARRÊT (autre espace de noms), jamais démonté",
      code == 1 and "autre espace de noms" in buf.getvalue() and "radarr" in buf.getvalue() and TRIDENT in M["montages"], buf.getvalue()[-300:])
E.demonter_disque = vrai_demonter
vrai = importlib.util.module_from_spec(spec); spec.loader.exec_module(vrai)
vrai.commande = lambda *a, **k: (0, "", "")
d_essai = next(d for d in registre()["disques"] if d.get("alias") == "essai")
refus = []
for args in (["umount", "-l", ESSAI], ["umount", "-f", ESSAI], ["umount", TRIDENT], ["umount", "--lazy", ESSAI], ["mount", ESSAI]):
    try:
        vrai.demonter_disque(d_essai, args); refus.append(False)
    except ValueError:
        refus.append(True)
verif("point 10 : la vraie demonter_disque() refuse -l, -f, --lazy, un autre disque, et tout ce qui n'est pas « umount <son point> »",
      all(refus) and vrai.demonter_disque(d_essai, ["umount", ESSAI])[0] == 0, refus)
verif("point 10 : branche du pool et alias inconnu refusés (code 2)", E.liberer("pool", True, P + "/config/disques.json") == 2
      and E.liberer("inconnu-x", True, P + "/config/disques.json") == 2)

# ================================================================================================ 21b. lecture seule étanche (point intermédiaire)
print("21b. quarantaine : lecture seule par un point intermédiaire, jamais de remontage du point de vitrine")
FV, SV, RELAIS_T = V + "/films/essai", V + "/series/essai", T + "/relais"


def cmds_vitrine():
    return [a[1:] for a in M["appels"] if a[0] == "MONTER"]


def remontes_vitrine():
    return [a for a in cmds_vitrine() if "-o" in a and any(x.startswith("remount") for x in a) and a[-1].startswith(V + "/")]


def vu_par(c, point_c):
    lignes = [l for l in mountinfo_de(c).splitlines() if l.split()[4] == point_c]
    return lignes[-1].split()[5].split(",")[0] if lignes else None


def etat_essai():
    return E.lire_json(E.ETAT)["disques"]["uuid:" + U_ESSAI]


def mettre_q():
    open(ETAT + "/quarantaine-essai", "w").write("Quarantaine posée par l'essai : contrôle à faire\n")


tout_reset(); passage()
mettre_q()
code = passage()
seq = cmds_vitrine()
verif("point 1 : rw -> ro : umount simple du point, puis bind source->relais, remount ro du RELAIS, bind relais->point, umount relais",
      seq[:5] == [["umount", FV], ["mount", "--bind", ESSAI + "/Films", RELAIS_T + "/films-essai"],
                  ["mount", "-o", "remount,bind,ro", RELAIS_T + "/films-essai"], ["mount", "--bind", RELAIS_T + "/films-essai", FV],
                  ["umount", RELAIS_T + "/films-essai"]], seq)
verif("point 1 : AUCUN remontage d'un point de vitrine", not remontes_vitrine(), remontes_vitrine())
verif("point 1 : hôte ET conteneurs (radarr, sonarr) voient la vitrine en lecture seule ; le relais n'est plus monté",
      M["montages"][FV]["vfs"] == "ro" and M["montages"][SV]["vfs"] == "ro" and vu_par("radarr", "/data/disques/films/essai") == "ro"
      and vu_par("sonarr", "/data/disques/series/essai") == "ro" and not [t for t in M["montages"] if t.startswith(RELAIS_T)],
      (M["montages"].get(FV), vu_par("radarr", "/data/disques/films/essai")))
verif("point 1 : état « étanche », aucune alerte de quarantaine incomplète, aucun rescan", etat_essai().get("quarantaine_vitrine") == "étanche"
      and not any("incomplète" in t for t, _ in M["notifs"]) and not posts(), (etat_essai().get("quarantaine_vitrine"), M["notifs"]))
passage()
verif("point 1 : passage suivant en quarantaine : rien à refaire (aucun mount ni umount)", not cmds_vitrine(), cmds_vitrine())
os.unlink(ETAT + "/quarantaine-essai")
passage()
seq = cmds_vitrine()
verif("point 1 : ro -> rw : umount simple puis « mount --bind » direct, jamais de remontage",
      ["umount", FV] in seq and ["mount", "--bind", ESSAI + "/Films", FV] in seq and not remontes_vitrine()
      and seq.index(["umount", FV]) < seq.index(["mount", "--bind", ESSAI + "/Films", FV]) and M["montages"][FV]["vfs"] == "rw"
      and vu_par("radarr", "/data/disques/films/essai") == "rw" and "quarantaine_vitrine" not in etat_essai(), seq)

# umount refusé (fichier ouvert dans un conteneur)
tout_reset(); passage()
M["occupes"].add(FV); mettre_q()
code = passage()
verif("point 1 : umount refusé : ancien mode (lecture-écriture) gardé et dit, nouvel essai prévu, rien n'est indexé",
      M["montages"][FV]["vfs"] == "rw" and any("ancien mode gardé (lecture-écriture)" in l for l in E_lignes()) and not posts(), E_lignes()[-8:])
verif("point 1 : quarantaine dite INCOMPLÈTE (état et alerte « le disque reste inscriptible »), jamais étanche",
      etat_essai().get("quarantaine_vitrine") == "incomplète" and len([t for t, _ in M["notifs"] if "incomplète, le disque reste inscriptible" in t]) == 1
      and not any("étanche" in l for l in E_lignes()), (etat_essai().get("quarantaine_vitrine"), M["notifs"]))
passage()
verif("point 1 : même panne au passage suivant : nouvel essai d'umount, pas de seconde alerte", ["umount", FV] in cmds_vitrine()
      and not any("incomplète" in t for t, _ in M["notifs"]), M["notifs"])
M["occupes"].discard(FV)
passage()
verif("point 1 : libéré : liaison refaite en lecture seule, étanche, clé effacée", M["montages"][FV]["vfs"] == "ro"
      and vu_par("radarr", "/data/disques/films/essai") == "ro" and etat_essai().get("quarantaine_vitrine") == "étanche"
      and "q-vitrine-uuid:" + U_ESSAI not in E.lire_json(E.ETAT)["notifie"])
M["occupes"].add(FV); os.unlink(ETAT + "/quarantaine-essai"); passage()
verif("point 1 : ro -> rw refusé (occupé) : la lecture seule reste, c'est dit", M["montages"][FV]["vfs"] == "ro"
      and any("ancien mode gardé (lecture seule)" in l for l in E_lignes()), E_lignes()[-5:])
M["occupes"].discard(FV); passage()
mettre_q(); M["occupes"].add(FV); passage()
verif("point 1 : seconde panne (umount refusé) : de nouveau une alerte", len([t for t, _ in M["notifs"] if "incomplète" in t]) == 1, M["notifs"])
M["occupes"].discard(FV); os.unlink(ETAT + "/quarantaine-essai"); passage()

# échec au milieu : jamais de liaison rw en quarantaine
for nom, motif in (("bind source->relais", lambda a: a[:2] == ["mount", "--bind"] and a[-1].startswith(RELAIS_T)),
                   ("remount ro du relais", lambda a: "remount,bind,ro" in a),
                   ("bind relais->vitrine", lambda a: a[:2] == ["mount", "--bind"] and a[-2].startswith(RELAIS_T))):
    tout_reset(); passage()
    mettre_q(); M["pannes_mount"] = {motif: (32, "", "mount: panne simulée")}
    passage()
    m = M["montages"].get(FV)
    verif("point 1 : échec simulé (%s) : point de vitrine VIDE, jamais en lecture-écriture, relais retiré, rien d'indexé" % nom,
          m is None and not [t for t in M["montages"] if t.startswith(RELAIS_T)] and not posts()
          and etat_essai().get("quarantaine_vitrine") != "incomplète", (m, cmds_vitrine()))
    M["pannes_mount"] = {}
    passage()
    verif("point 1 : après l'échec (%s), passage suivant : liaison posée en lecture seule partout" % nom,
          M["montages"].get(FV, {}).get("vfs") == "ro" and vu_par("radarr", "/data/disques/films/essai") == "ro", M["montages"].get(FV))
    os.unlink(ETAT + "/quarantaine-essai")
# échec au milieu d'un ro qui existait (repose demandée parce qu'un conteneur voit rw) : l'ancienne liaison ro est gardée si l'umount échoue
tout_reset(); passage()
mettre_q(); M["occupes"].add(FV)
M["montages"][FV]["vfs"] = "ro"                  # ancien remontage direct : l'hôte en ro, la copie de radarr et sonarr reste rw (vfs_c)
passage()
verif("point 1 : témoin du remontage direct : hôte ro mais radarr voit rw : vu, repose tentée, umount refusé, ro de l'hôte gardé, "
      "quarantaine dite incomplète", vu_par("radarr", "/data/disques/films/essai") == "rw" and M["montages"][FV]["vfs"] == "ro"
      and any("vue en lecture-écriture par radarr, sonarr" in l for l in E_lignes())
      and etat_essai().get("quarantaine_vitrine") == "incomplète" and any("reste inscriptible" in t for t, _ in M["notifs"]), (E_lignes()[-6:], M["notifs"]))
M["occupes"].discard(FV); passage()
verif("point 1 : libéré : refaite par le relais, radarr voit ro, étanche", vu_par("radarr", "/data/disques/films/essai") == "ro"
      and etat_essai().get("quarantaine_vitrine") == "étanche")
# preuve par mountinfo en quarantaine : un conteneur qui ne voit pas « ro »
M["transforme"]["sonarr"] = lambda t: "\n".join(l for l in t.splitlines() if "/data/disques/series" not in l) + "\n"
passage(); a1 = [t for t, _ in M["notifs"] if "incomplète" in t]
passage(); a2 = [t for t, _ in M["notifs"] if "incomplète" in t]
M["transforme"].clear(); passage(); ok_retour = etat_essai().get("quarantaine_vitrine") == "étanche" and "q-vitrine-uuid:" + U_ESSAI not in E.lire_json(E.ETAT)["notifie"]
M["transforme"]["sonarr"] = lambda t: "\n".join(l for l in t.splitlines() if "/data/disques/series" not in l) + "\n"
passage(); a3 = [t for t, _ in M["notifs"] if "incomplète" in t]
M["transforme"].clear()
verif("point 1 : mountinfo en quarantaine : sonarr ne voit pas « ro » : une alerte par panne, clé effacée au retour, seconde panne réalertée",
      len(a1) == 1 and "non prouvée" in a1[0] and not a2 and ok_retour and len(a3) == 1, (a1, a2, ok_retour, a3))
os.unlink(ETAT + "/quarantaine-essai"); passage()
ref = [l for l in open(PILE + "/scripts/disques-evenements.py", encoding="utf-8").read().splitlines()
       if "remount,bind" in l and "monter(" in l]
verif("point 1 : dans le code, le seul « remount,bind » vise le point intermédiaire (r), jamais un point de vitrine",
      len(ref) == 1 and ref[0].strip().endswith(', r])'), ref)
if True:
    vrai2 = importlib.util.module_from_spec(spec); spec.loader.exec_module(vrai2); vrai2.commande = lambda *a, **k: (0, "", "")
    refus_r = []
    for args in (["mount", "--bind", "/x", RELAIS_T], ["mount", "--bind", "/x", T + "/ailleurs/r"], ["umount", "-l", RELAIS_T + "/films-essai"],
                 ["mount", "-o", "remount,bind,ro", FV], ["mount", "-o", "remount,bind,rw", FV]):
        try:
            vrai2.monter(args); refus_r.append(False)
        except ValueError:
            refus_r.append(True)
    verif("point 1 : la vraie monter() accepte un point intermédiaire et refuse la racine du relais, un autre chemin, -l, tout remontage d'un point de vitrine",
          all(refus_r) and vrai2.monter(["mount", "--bind", "/x", RELAIS_T + "/films-essai"])[0] == 0, refus_r)

# ================================================================================================ 21c. fuser : « personne » ou erreur
print("21c. utilisateurs() : fuser rend 1 pour « personne » et pour une erreur")
M["fuser_err"] = (1, "", "")
verif("point 2 : code 1 sans rien sur la sortie d'erreur = personne ([])", E.utilisateurs(ESSAI) == [])
M["fuser_err"] = (1, "", "Le nom de fichier /nexistepas n'existe pas.\n")
verif("point 2 : code 1 AVEC un message = erreur (None)", E.utilisateurs(ESSAI) is None)
M["fuser_err"] = (2, "", "")
verif("point 2 : code inattendu (2) = erreur (None)", E.utilisateurs(ESSAI) is None)
M["fuser_err"] = (127, "", "fuser: introuvable")
verif("point 2 : fuser absent (127) = erreur (None)", E.utilisateurs(ESSAI) is None)
M["fuser_err"] = None
tout_reset(); passage()
E.demonter_disque = faux_demonter
M["fuser_err"] = (1, "", "Le nom de fichier %s n'existe pas.\n" % ESSAI); M["appels"].clear()
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    code = E.liberer("essai", True, P + "/config/disques.json")
verif("point 2 : --liberer : fuser en erreur (code 1 + message) : ARRÊT, rien retiré ni démonté", code == 1 and "fuser impossible" in buf.getvalue()
      and ESSAI in M["montages"] and FV in M["montages"] and not [a for a in M["appels"] if a[0] in ("MONTER", "DEMONTER")], buf.getvalue()[-300:])
M["fuser_err"] = None
E.demonter_disque = vrai_demonter

# ================================================================================================ 22. première pose
print("22. première pose : pool mal reconnu = --appliquer refusé")
tout_reset()
del M["disques"]["wd"]; M["montages"].pop(WD)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    code = passage()
    code_v = E.verifier_pose(P + "/config/disques.json")
verif("point 11 : aucun état antérieur et branche du pool absente : --appliquer REFUSÉ, rien écrit (ni état, ni quarantaine, ni montage)",
      code == 1 and not os.path.exists(E.ETAT) and not __import__("glob").glob(ETAT + "/quarantaine-*") and not montes("mount") and not posts()
      and "REFUS première pose" in buf.getvalue(), buf.getvalue()[-300:])
verif("point 11 : --verifier-pose (lecture seule) rend 1 et dit pourquoi", code_v == 1 and "pool mal reconnu" in buf.getvalue())
M["disques"]["wd"] = {"dev": "sda", "part": "sda1", "uuid": U_WD, "label": "media-faux", "fs": "ext4", "serie": "FAUX0002"}
M["montages"][WD] = {"source": "/dev/sda1", "fstype": "ext4", "fs": "rw", "vfs": "rw", "fsroot": "/", "id": 102}
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    code_v = E.verifier_pose(P + "/config/disques.json")
code = passage()
verif("point 11 : pool reconnu : --verifier-pose 0, la première pose a lieu", code_v == 0 and code == 0 and os.path.exists(E.ETAT))
del M["disques"]["wd"]; M["montages"].pop(WD)
passage()
verif("point 11 : APRÈS la première pose, une branche qui manque met bien le pool en quarantaine (protection normale)",
      os.path.exists(ETAT + "/quarantaine-pool"))

# ================================================================================================ 23. installeur relançable (vrai chattr)
print("23. installeur : relançable, trap, rien d'autre que des points de disque")
INST = PILE + "/scripts/disques-evenements-installer.sh"
verif("bash -n de l'installeur", subprocess.run(["bash", "-n", INST]).returncode == 0)
BASE = None
if os.geteuid() == 0:
    BASE = tempfile.mkdtemp(prefix="disques-evt-inst-", dir="/var/tmp")
    if subprocess.run(["chattr", "+i", BASE], capture_output=True).returncode != 0:
        shutil.rmtree(BASE); BASE = None
    else:
        subprocess.run(["chattr", "-i", BASE])
if BASE is None:
    print("  (installeur : chattr indisponible ici (pas root ou système de fichiers sans drapeau) : essai réel SAUTÉ, seulement bash -n)")
else:
    VI = BASE + "/vitrine"
    open(P + "/config/disques.json", "w").write(json.dumps(registre()))
    env = dict(os.environ, MEDIA_VITRINE=VI, MEDIA_STACK_RACINE=PILE, MEDIA_DISQUES=P + "/config/disques.json")

    def inst(*a):
        r = subprocess.run(["bash", INST] + list(a), capture_output=True, text=True, env=env)
        return r.returncode, r.stdout + r.stderr

    def attrs(p):
        return subprocess.run(["lsattr", "-d", p], capture_output=True, text=True).stdout.split()[0]

    def arbre():
        return sorted(os.path.relpath(os.path.join(b, x), VI) for b, ds, fs in os.walk(VI) for x in ds + fs)
    try:
        c1, o1 = inst("--racine-vitrine", "--appliquer")
        c2, o2 = inst("--racine-vitrine", "--appliquer")
        verif("point 6 : --racine-vitrine --appliquer deux fois : code 0 les deux fois (« déjà prêt »), films/ series/ en 0555 +i",
              c1 == 0 and c2 == 0 and "déjà prêt" in o2 and all("i" in attrs(VI + "/" + g) and oct(os.stat(VI + "/" + g).st_mode & 0o777) == "0o555"
                                                                for g in ("films", "series")), o1[-300:] + o2[-300:])
        c3, o3 = inst("--vitrine", "essai", "--appliquer")
        c4, o4 = inst("--vitrine", "essai", "--appliquer")
        verif("point 6 : --vitrine essai --appliquer deux fois : code 0, points 0555 +i, parents toujours +i",
              c3 == 0 and c4 == 0 and all("i" in attrs(p) for p in (VI + "/films", VI + "/series", VI + "/films/essai", VI + "/series/essai")), o3[-300:] + o4[-300:])
        verif("point 1 : les points créés par l'installeur sont TOTALEMENT vides", os.listdir(VI + "/films/essai") == [] == os.listdir(VI + "/series/essai"))
        c5, o5 = inst("--vitrine", "pas-au-registre", "--appliquer")
        verif("vitrine : alias inconnu du registre refusé, rien créé", c5 != 0 and "REFUS" in o5 and not os.path.exists(VI + "/films/pas-au-registre"))
        verif("vitrine : l'installeur n'a créé QUE des points de disque (films/<alias>, series/<alias>), rien d'autre",
              arbre() == ["films", "films/essai", "series", "series/essai"], arbre())
        # arrêt au milieu : un fichier à la place du point, mkdir échoue après chattr -i du parent
        r = registre(); r["disques"][2]["alias"] = "casse"; r["disques"][2]["vitrine"] = []
        open(P + "/config/disques.json", "w").write(json.dumps(r))
        subprocess.run(["chattr", "-i", VI + "/films"]); open(VI + "/films/casse", "w").close(); subprocess.run(["chattr", "+i", VI + "/films"])
        c6, o6 = inst("--vitrine", "casse", "--appliquer")
        verif("point 6 : arrêt au milieu (mkdir impossible) : code non nul, le trap a remis +i sur films/",
              c6 != 0 and "i" in attrs(VI + "/films") and "trap" in o6, (c6, o6[-300:]))
        open(P + "/config/disques.json", "w").write(json.dumps(registre()))
        subprocess.run(["chattr", "-i", VI + "/films/essai", VI + "/films"])
        os.rmdir(VI + "/films/essai")
        subprocess.run(["chattr", "+i", VI + "/films"])
        cs, os_ = inst("--vitrine", "essai")
        verif("installeur en --simuler : il dit mkdir et chattr, mais rien n'est créé ni changé", cs == 0 and "[simulation] mkdir" in os_
              and "i" in attrs(VI + "/films") and arbre() ==
              ["films", "films/casse", "series", "series/essai"], (os_[-300:], arbre()))
        verif("installeur : la sortie de --vitrine ne nomme QUE des points de disque sous la vitrine",
              all(re.match(r"^%s/(films|series)(/essai)?$" % re.escape(VI), m) for m in re.findall(r"(%s\S*)" % re.escape(VI), os_)), os_)
    finally:
        subprocess.run(["chattr", "-R", "-i", BASE], capture_output=True)
        shutil.rmtree(BASE, ignore_errors=True)
        open(P + "/config/disques.json", "w").write(json.dumps(registre()))

shutil.rmtree(T, ignore_errors=True)
print("disques-evenements : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
