#!/usr/bin/env python3
"""disques-evenements.py : réaction à un disque branché ou retiré (disques-evenements-20261230). Compare, à chaque passage, l'état réel des
disques (lsblk, findmnt) au registre unique (config/disques.json, scripts/disques.py) et à l'état du passage précédent.

Appelé par la règle udev 99-media-disques.rules (unité media-disques-evenements.service), par la minuterie de repli
(media-disques-evenements.timer, toutes les 5 min) et à chaque passage de veille. Rien de ce qui suit
n'est fait sans --appliquer ; --simuler (défaut) dit ce qui serait fait et n'écrit RIEN (ni état, ni verrou, ni registre).

Disque retiré (connu du registre, absent ou non monté) :
  - noté « absent » au registre, jamais pris pour un disque vide ;
  - écritures suspendues par la quarantaine EXISTANTE de disques-veille (fichier quarantaine-<alias> de /var/lib/media-disques ; pour
    « trident » et « pool », par un passage de disques-veille.py lui-même, qui arrête aussi les tâches gardées) ;
  - liaisons de la vitrine retirées par « umount » simple (jamais -l ni -f ; occupé = réessayé au passage suivant), le dossier
    immuable reste à sa place TOTALEMENT VIDE (aucun fichier, même caché : Radarr et Sonarr ne sautent l'analyse d'un titre absent que si
    sa racine est vide ou absente, DiskScanService.Scan / FolderEmpty) ; le repère d'absence est HORS de toute racine :
    /var/lib/media-disques/absents/<alias> ;
  - aucun rescan Radarr ou Sonarr, aucune demande à Kodi, aucun nettoyage ; une notification.
  Liaison en lecture seule (quarantaine) : toujours par un point intermédiaire hors vitrine (lier()), jamais par un remontage du point
  de vitrine, que les conteneurs (rslave) ne verraient pas ; changement de mode = umount simple puis nouvelle liaison ; umount refusé =
  ancien mode gardé et quarantaine dite « incomplète » si le disque reste inscriptible.
  Une branche du pool qui manque : quarantaine du pool (aucune écriture dans le pool, D2/D3 du plan).
Disque connu qui revient (même identifiant stable) : bon périphérique, lecture témoin, place ; la quarantaine ne finit que si
  disques-veille le permet (--garde rend 0, ou --acquitter accepté si acquitter_auto) ; vitrine remise (en LECTURE SEULE tant que la
  quarantaine tient) ; puis indexation ciblée : RescanMovie / RescanSeries des seuls titres dont le dossier a changé, et une demande de
  scan Kodi (format v1, /var/lib/media-disques/scans-kodi/<id>.json) traitée par la session de la box sous son verrou.
Disque inconnu : rien n'est monté ni écrit dessus ; inscrit « a-classer » au registre ; une notification propose l'assistant (D6).

Garde-fous : première pose (aucun état) refusée si le pool n'est pas reconnu tel que le registre l'attend ; registre illisible = rien fait + alerte ; disque monté vide, en lecture seule, montage mort, à moitié vu = pas d'indexation ;
plus de manquants_pct % des fichiers connus d'un disque absents alors qu'il est monté = ARRÊT et alerte, aucun rescan ; 02:30-04:45 :
protection seulement ; verrou exclusif (un seul passage à la fois) et stabilisation (deux relevés identiques) contre les rafales ;
Radarr et Sonarr lus par GET, seule écriture permise : POST /command RescanMovie | RescanSeries par identifiant (jamais de recherche,
jamais de renommage) ; aucune commande vers Kodi ni vers la box. Le Trident ne passe pas par la vitrine (D5). Avant tout rescan : la
liaison est en place en lecture-écriture ET radarr, sonarr et samba la voient (/proc/<pid>/mountinfo, pid lu par docker inspect).

Usage :
  disques-evenements.py [--simuler]             (défaut) un passage, rien n'est écrit, Radarr et Sonarr lus par GET seulement
  disques-evenements.py --appliquer [--evenement]   un passage réel (--evenement : appelé par udev, attente de stabilisation)
  disques-evenements.py --etat                  état JSON (lecture seule) : disques, attentes, demandes Kodi et réponses de la box
  disques-evenements.py --acquitter ALIAS [--appliquer]   lève la quarantaine d'un disque que disques-veille ne connaît pas encore
                                                (lot 2 du plan) ; « trident » et « pool » : disques-veille.py --acquitter, refusé ici
  disques-evenements.py --liberer ALIAS [--appliquer]     retrait propre à la demande (--simuler par défaut) : quarantaine, attente de
                                                la fin d'une lecture, liaisons retirées, plus rien ne l'utilise, démontage, « tu peux débrancher »
  disques-evenements.py --verifier-pose         lecture seule : 0 si chaque pool est reconnu tel que le registre l'attend, 1 sinon
Codes : 0 fait ou rien à faire, 1 registre illisible ou garde-fou déclenché (une fois : le passage qui alerte ; ensuite 0 tant que la
panne dure, puis la clé est effacée au retour),
2 usage, 3 notification impossible, 4 passage déjà en cours.
Retour arrière : scripts/disques-evenements-installer.sh --retour (unités, règle udev) ; l'état est sous /var/lib/media-disques/evenements.
"""
import datetime, errno, fcntl, glob, hashlib, json, os, re, secrets, subprocess, sys, tempfile, time, urllib.error, urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import disques as D                     # noqa: E402
try:
    import lib_commun as lc             # noqa: E402
except Exception:                       # pragma: no cover
    lc = None

RACINE = D.RACINE
ETAT_VEILLE = os.environ.get("DISQUES_ETAT", "/var/lib/media-disques")       # quarantaine-<alias> de disques-veille.py
ETAT_DIR = os.path.join(ETAT_VEILLE, "evenements")
ETAT = os.path.join(ETAT_DIR, "etat.json")
VERROU = os.path.join(ETAT_DIR, "verrou")
RELANCE = os.path.join(ETAT_DIR, "relancer")
SCANS = os.path.join(ETAT_VEILLE, "scans-kodi")
VITRINE = os.environ.get("MEDIA_VITRINE", "/srv/media/vitrine")
VITRINE_GENRES = ("films", "series")
RELAIS = os.environ.get("EVT_RELAIS", "/run/media-disques/ro")   # points intermédiaires d'une liaison en lecture seule (HORS vitrine)
ABSENTS = os.path.join(ETAT_VEILLE, "absents")   # repère d'absence d'un disque de vitrine : HORS de toute racine (le point reste vide)
PROC = os.environ.get("EVT_PROC", "/proc")      # /proc/<pid>/mountinfo des conteneurs (lecture seule)
VEILLE = os.path.join(ICI, "disques-veille.py")
CLES_VEILLE = ("trident", "pool")       # disques que disques-veille.py connaît aujourd'hui (table DISQUES)
RADARR = os.environ.get("EVT_RADARR", "http://127.0.0.1:7878/api/v3")
SONARR = os.environ.get("EVT_SONARR", "http://127.0.0.1:8989/api/v3")
STATION = os.environ.get("KIT_STATION_IP", "10.0.0.10")   # même valeur que kodi-biblio-file.py et kodi-nettoyage-cible.py
SAMBA = os.environ.get("EVT_SAMBA", os.path.join(RACINE, "config", "samba", "config.yml"))
BIBLIO_FILE = os.environ.get("EVT_BIBLIO_FILE", os.path.join(RACINE, "config", "demandes", "data", "biblio-file.jsonl"))
REGLAGES_F = os.environ.get("EVT_REGLAGES", os.path.join(RACINE, "config", "disques-evenements.json"))
REGLAGES = {
    "manquants_pct": 10,           # garde-fou : plus de 10 % des fichiers connus absents, disque monté = arrêt
    "manquants_min": 3,            # ... et au moins 3 fichiers (un film retiré à la main sur un petit disque n'arrête pas tout)
    "rescan_max": 50,              # rescans par passage ; le reste au passage suivant
    "scan_kodi_max": 50,           # dossiers par demande de scan Kodi (format v1 : 50 au plus)
    "stabilisation_s": 5,          # deux relevés à cet écart doivent être identiques (rafale d'événements udev)
    "stabilisation_essais": 3,
    "plage_interdite": [[2, 30], [4, 45]],   # bornes comprises : protection seulement
    "acquitter_auto": False,       # D-E1 : lever soi-même la quarantaine d'un disque revenu sain (absence seule) : non par défaut
    "empreinte_age_s": 3600,       # empreinte des dossiers d'un disque présent rafraîchie au plus une fois par heure
    "sonde_s": 15,                 # délai maximal de la lecture témoin
    "liberer_attente_s": 4 * 3600, # --liberer : attente maximale de la fin d'une lecture (un film entier)
    "liberer_pas_s": 30,           # --liberer : intervalle entre deux contrôles
}
SERVICES_VUS = ("radarr", "sonarr", "samba")   # conteneurs qui doivent VOIR le disque avant toute indexation
VIDEO = D.VIDEO
SERIES = D.DOSSIERS_SERIES
COMMANDES_ARR = {"RescanMovie": "movieId", "RescanSeries": "seriesId"}   # seules écritures permises vers Radarr et Sonarr ; « movieId », un entier :
                                                                          # avec « movieIds », Radarr ignore le champ et relit TOUS ses films


class Arret(Exception):
    """Garde-fou déclenché : rien de plus n'est fait pour ce disque. `code` : 1 au passage qui alerte, 0 ensuite (pas d'OnFailure toutes
    les 5 min pour une panne déjà signalée)."""
    def __init__(self, texte, code=1):
        Exception.__init__(self, texte)
        self.code = code


# ------------------------------------------------------------------------------------------------ points de contact (remplacés par les essais)
def maintenant():
    return time.time()


def dormir(s):
    time.sleep(s)


def commande(args, timeout=30):
    """SEUL point d'exécution d'une commande (lsblk, findmnt, lsattr, mount, umount, docker inspect, disques-veille). -> (code, sortie, erreur)."""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return 124, "", "délai dépassé"
    except OSError as e:
        return 127, "", str(e)


def monter(args):
    """Fonction UNIQUE par laquelle passe toute commande mount ou umount. Refuse -l, -f, --lazy, --force et tout ce qui n'est pas une
    liaison de la vitrine ou un point intermédiaire de RELAIS (le disque lui-même n'est jamais monté ni démonté ici)."""
    if not args or args[0] not in ("mount", "umount"):
        raise ValueError("monter : seulement mount ou umount")
    if any(a in ("-l", "-f", "--lazy", "--force", "-lf", "-fl") for a in args):
        raise ValueError("monter : umount -l ou -f refusé")
    cible = os.path.normpath(args[-1])
    if not any(D._sous(cible, base) and cible != os.path.normpath(base) for base in (VITRINE, RELAIS)):
        raise ValueError("monter : %s n'est ni un point de la vitrine ni un point intermédiaire" % cible)
    if any("remount" in a for a in args) and not D._sous(cible, RELAIS):
        # un remontage du point de vitrine ne change que l'hôte : les copies rslave des conteneurs resteraient en lecture-écriture
        raise ValueError("monter : remontage refusé hors d'un point intermédiaire (%s)" % cible)
    return commande(args, timeout=60)


def demonter_disque(d, args):
    """Fonction UNIQUE par laquelle passe le démontage d'un disque (--liberer) : « umount <son point du registre> », rien d'autre.
    Jamais -l, -f ni --lazy, --force ; jamais un autre chemin."""
    if list(args) != ["umount", d.get("montage")] or not d.get("montage") or os.path.normpath(d["montage"]) in ("/", VITRINE):
        raise ValueError("demonter_disque : seulement « umount %s »" % d.get("montage"))
    return commande(list(args), timeout=120)


def notifier(titre, texte, priorite=3):
    if lc is None:
        return False
    return lc.ntfy(titre, texte, priorite=priorite, categorie="probleme" if priorite >= 4 else None, cle="disques-evenements:" + titre[:60])


def http(url, corps=None, cle=None, timeout=60):
    """GET (corps None) ou POST /command (corps = RescanMovie|RescanSeries par identifiant, rien d'autre)."""
    if corps is not None:
        if not url.endswith("/command") or set(corps) != {"name", COMMANDES_ARR.get(corps.get("name"), "?")}:
            raise ValueError("écriture refusée vers %s : %r" % (url, corps))
    entetes = {"X-Api-Key": (lc.env(cle) if lc and cle else "") or "", "Accept": "application/json"}
    donnees = None
    if corps is not None:
        donnees = json.dumps(corps).encode()
        entetes["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=donnees, headers=entetes, method="POST" if corps is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def lire_veille_etat():
    try:
        with open(os.path.join(ETAT_VEILLE, "etat.json"), encoding="utf-8") as h:
            return json.load(h)
    except (OSError, ValueError):
        return {}


def veille(*args):
    """disques-veille.py appelé tel quel (jamais modifié) : --garde, --acquitter, ou un passage (--appliquer)."""
    return commande([sys.executable, "-I", VEILLE] + list(args), timeout=120)


# ------------------------------------------------------------------------------------------------ petites aides
def journal(lignes, texte):
    lignes.append(texte)
    print(texte, flush=True)


def lire_json(f, defaut=None):
    try:
        with open(f, encoding="utf-8") as h:
            return json.load(h)
    except (OSError, ValueError):
        return defaut


def ecrire_atomique(f, donnees, mode=0o640):
    os.makedirs(os.path.dirname(f), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(f) + ".", dir=os.path.dirname(f))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as h:
            h.write(donnees if isinstance(donnees, str) else json.dumps(donnees, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
            h.flush()
            os.fsync(h.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, f)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def reglages():
    r = dict(REGLAGES)
    perso = lire_json(REGLAGES_F, {}) or {}
    for k, v in perso.items():
        if k in r and type(v) is type(r[k]):
            r[k] = v
    return r


def plage_interdite(t, plage):
    lt = time.localtime(t)
    hm = (lt.tm_hour, lt.tm_min)
    return tuple(plage[0]) <= hm <= tuple(plage[1])


def jour(t):
    return time.strftime("%Y-%m-%d", time.localtime(t))


def nom_court(d):
    return "%s (%s)" % (d.get("nom") or d.get("alias") or "disque", D.masquer(d.get("id")))


# ------------------------------------------------------------------------------------------------ relevé
LSBLK = ["lsblk", "-J", "-b", "-o", "NAME,PATH,TYPE,FSTYPE,LABEL,UUID,PARTUUID,SERIAL,WWN,MODEL,SIZE,MOUNTPOINTS,TRAN,PKNAME,RM,HOTPLUG"]
FINDMNT = ["findmnt", "-J", "-b", "-o", "TARGET,SOURCE,FSTYPE,FS-OPTIONS,VFS-OPTIONS,FSROOT,SIZE,AVAIL,ID"]


def releve():
    """-> {"lsblk", "findmnt", "by_id"} ; RuntimeError si lsblk ou findmnt ne répondent pas (rien n'est alors décidé)."""
    out = {}
    for cle, cmd in (("lsblk", LSBLK), ("findmnt", FINDMNT)):
        code, sortie, err = commande(cmd)
        if code != 0:
            raise RuntimeError("%s impossible (%s)" % (cmd[0], (err or "").strip()[:80]))
        try:
            out[cle] = json.loads(sortie)
        except ValueError:
            raise RuntimeError("%s : sortie illisible" % cmd[0])
    out["by_id"] = _by_id(os.environ.get("EVT_BYID", "/dev/disk/by-id"))
    return out


def _by_id(dossier):
    out = {}
    try:
        noms = sorted(os.listdir(dossier))
    except OSError:
        return out
    for n in noms:
        try:
            out.setdefault(os.path.basename(os.readlink(os.path.join(dossier, n))), []).append(n)
        except OSError:
            continue
    return out


def montages(findmnt):
    """findmnt -J -> {point: {"source", "fstype", "options" (du système de fichiers : jamais celles du bac à sable, leçon du 23/12 20:34),
    "fsroot", "libre"}}."""
    out = {}
    def parcourir(fs):
        for f in fs or []:
            out[f.get("target")] = {"source": f.get("source"), "fstype": f.get("fstype"), "fsroot": f.get("fsroot") or "/",
                                    "options": set((f.get("fs-options") or "").split(",")), "libre": _entier(f.get("avail")),
                                    "vfs": set((f.get("vfs-options") or "").split(",")), "id": f.get("id")}
            parcourir(f.get("children"))
    parcourir((findmnt or {}).get("filesystems"))
    return out


def _entier(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def volumes(r):
    """Volumes de données vus par lsblk (même lecture que disques-inventaire.volumes_lsblk : disque système, boucles, petites partitions
    écartés), avec leur périphérique (/dev/…)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("disques_inventaire", os.path.join(ICI, "disques-inventaire.py"))
    inv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(inv)
    vols = inv.volumes_lsblk(r["lsblk"], r["by_id"], r["findmnt"])
    chemins = {}
    def parcourir(ns):
        for n in ns or []:
            chemins[n.get("name")] = n.get("path") or "/dev/" + str(n.get("name"))
            parcourir(n.get("children"))
    parcourir((r["lsblk"] or {}).get("blockdevices"))
    for v in vols:
        v["chemin"] = chemins.get(v["dev"], "/dev/" + v["dev"])
        v["id"] = inv.id_stable(v)
    return vols


def resume(r):
    """Forme courte d'un relevé, pour comparer deux relevés (stabilisation)."""
    m = montages(r["findmnt"])
    vols = sorted((v["id"] or "", v["chemin"]) for v in volumes(r))
    return json.dumps([vols, sorted((k, v["source"], sorted(v["options"])) for k, v in m.items() if k)], sort_keys=True)


def trouver_volume(d, vols):
    """Le volume relevé qui EST ce disque du registre (identifiants forts ; jamais le nom)."""
    cles = {c for c in D.cles_identite(d) if not c.startswith("wwn:")}
    for v in vols:
        cv = {c for c in D.cles_identite({"id": v["id"], "identifiants": v["identifiants"]}) if not c.startswith("wwn:")}
        if cles & cv:
            return v
    return None


LECTEUR = [sys.executable, "-I", "-c", "import os,sys;print(len(os.listdir(sys.argv[1])))"]


def sonde(chemin, delai):
    """Lecture témoin bornée (un montage mort ne doit pas bloquer) : liste du dossier dans un processus à part. Délai dépassé : le
    processus est tué et ABANDONNÉ, sans wait() ni communicate() (bloqué dans le noyau, il ne meurt qu'à la fin de l'E/S ; l'attendre
    bloquerait le passage). subprocess le ramasse plus tard s'il finit par mourir."""
    try:
        p = subprocess.Popen(LECTEUR + [chemin], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                             start_new_session=True)
    except OSError:
        return None
    try:
        sortie, _ = p.communicate(timeout=delai)
    except subprocess.TimeoutExpired:
        try:
            p.kill()
        except OSError:
            pass
        try:
            p.stdout.close()
        except OSError:
            pass
        return None
    if p.returncode != 0:
        return None
    try:
        return int(sortie.strip())
    except ValueError:
        return None


# ------------------------------------------------------------------------------------------------ évaluation d'un disque
def evaluer(d, vols, mts, reg):
    """-> {"etat": present|absent|non-monte|montage-mort|lecture-seule|vide|illisible, "raisons": [...], "volume", "source", "libre",
    "dossiers": {nom: nombre d'entrées}} pour un disque du registre (rôle bibliotheque-perso ou pool). Lecture seule."""
    v = trouver_volume(d, vols)
    point = d.get("montage")
    m = mts.get(point) if point else None
    info = {"volume": v, "source": (m or {}).get("source"), "libre": (m or {}).get("libre"), "montage_id": (m or {}).get("id"),
            "raisons": [], "dossiers": {}}
    if v is None:
        info.update(etat="absent", raisons=["disque absent (débranché ou hors tension)"])
        return info
    if not m:
        info.update(etat="non-monte", raisons=["branché mais non monté sur %s" % point])
        return info
    if os.path.realpath(m["source"] or "") != os.path.realpath(v["chemin"]) and m["source"] != v["chemin"]:
        info.update(etat="montage-mort", raisons=["monté depuis %s, le disque est maintenant %s" % (m["source"], v["chemin"])])
        return info
    if "ro" in m["options"]:
        info.update(etat="lecture-seule", raisons=["monté en lecture seule"])
        return info
    for dossier in d.get("arborescence") or []:
        n = sonde(os.path.join(point, dossier), reg["sonde_s"])
        info["dossiers"][dossier] = n
        if n is None:
            info["raisons"].append("%s illisible" % dossier)
        elif n == 0:
            info["raisons"].append("%s vide" % dossier)
    if any(n is None for n in info["dossiers"].values()):
        info["etat"] = "illisible"
    elif d.get("arborescence") and all(n == 0 for n in info["dossiers"].values()):
        info["etat"] = "vide"
        info["raisons"] = ["monté mais vide (mauvais montage ?)"]
    else:
        info["etat"] = "present"
        info["raisons"] = []           # un dossier vide parmi d'autres pleins n'est pas un incident (« Séries » encore vide)
    return info


def pools_mal_reconnus(registre, evalues, mts):
    """-> [raison] : pools que le relevé ne reconnaît pas tels que le registre les attend (branche introuvable, absente ou non saine,
    pool non monté en mergerfs). Sert au garde-fou de première pose : un pool mal reconnu mettrait toute la pile en quarantaine."""
    out = []
    for p in registre.get("pools", []):
        attendues = list(p.get("branches") or [])
        brs = {b["id"]: b for b in D.branches(registre, p)}
        for bid in attendues:
            b = brs.get(bid)
            if b is None:
                out.append("pool %s : branche %s absente du registre" % (p.get("montage"), D.masquer(bid)))
                continue
            i = evalues.get(bid) or {}
            if i.get("etat") != "present":
                out.append("pool %s : branche %s %s" % (p.get("montage"), nom_court(b), "; ".join(i.get("raisons") or ["non évaluée"])))
        m = mts.get(p.get("montage"))
        if not m or m.get("fstype") != "fuse.mergerfs":
            out.append("pool %s : non monté en mergerfs" % p.get("montage"))
        if not attendues:
            out.append("pool %s : aucune branche attendue au registre" % p.get("montage"))
    return out


def cle_quarantaine(d, reg_registre):
    """Nom du fichier quarantaine-<clé> : l'alias du disque ; une branche du pool met en quarantaine son POOL (alias du pool)."""
    if d.get("role") == "pool":
        p = D.pool_de(reg_registre, d.get("pool")) if d.get("pool") else None
        return (p or {}).get("alias") or "pool"
    return d.get("alias")


def en_quarantaine(cle):
    return bool(cle) and os.path.exists(os.path.join(ETAT_VEILLE, "quarantaine-" + cle))


# ------------------------------------------------------------------------------------------------ vitrine
def liaisons(d):
    """Liaisons de vitrine VALIDÉES au registre pour ce disque : [{"genre", "dossier", "point", "source"}]. Le registre les porte seulement
    si le disque a été validé à la main (assistant, étape b3) ; le Trident n'en a pas (D5). Toute liaison mal formée est écartée."""
    out = []
    if d.get("role") != "bibliotheque-perso" or not d.get("alias") or not d.get("montage"):
        return out
    for x in d.get("vitrine") or []:
        if not isinstance(x, dict):
            continue
        g, dossier, point = x.get("genre"), x.get("dossier"), x.get("point")
        attendu = os.path.join(VITRINE, str(g), d["alias"])
        if g in VITRINE_GENRES and dossier in (d.get("arborescence") or []) and point == attendu:
            out.append({"genre": g, "dossier": dossier, "point": point, "source": os.path.join(d["montage"], dossier)})
    return out


def point_protege(point):
    """Le dossier sous-jacent d'un point de vitrine doit être immuable (chattr +i, posé par l'installeur) : sinon, disque absent, une
    écriture irait sur le disque système. -> (bool, raison)."""
    if not os.path.isdir(point):
        return False, "point de vitrine absent (à préparer : disques-evenements-installer.sh --vitrine ALIAS)"
    code, sortie, _ = commande(["lsattr", "-d", point])
    drapeaux = sortie.split()[0] if code == 0 and sortie.split() else ""
    if "i" not in drapeaux:
        return False, "point de vitrine inscriptible (chattr +i manquant)"
    return True, ""


def liaison_en_place(l, mts, v):
    m = mts.get(l["point"])
    if not m:
        return None
    bon = v is not None and (m["source"] == v["chemin"] or os.path.realpath(m["source"] or "") == os.path.realpath(v["chemin"]))
    # lecture seule d'une liaison = option du point de montage, pas du système de fichiers
    return {"bon": bon and m["fsroot"].rstrip("/").endswith("/" + l["dossier"]), "ro": "ro" in m.get("vfs", set()), "source": m["source"]}


def relais_de(point):
    """Point intermédiaire d'une liaison en lecture seule : RELAIS/<genre>-<alias>, HORS de la vitrine (points_vitrine() de la box prend
    tout dossier trouvé sous films/ et series/)."""
    return os.path.join(RELAIS, os.path.relpath(os.path.normpath(point), os.path.normpath(VITRINE)).replace("/", "-"))


def montages_actuels():
    """Relevé findmnt relu tout de suite (après un mount ou un umount) -> {point: ...} ; None si findmnt ne répond pas."""
    code, sortie, _ = commande(FINDMNT)
    if code != 0:
        return None
    try:
        return montages(json.loads(sortie))
    except ValueError:
        return None


def lier(source, point, ro):
    """Pose UNE liaison de vitrine. -> (bool, texte). Lecture-écriture : « mount --bind source point ».

    Lecture seule : JAMAIS par un remontage du point de vitrine. « remount,bind,ro » ne change que le point de l'hôte : les copies que
    les conteneurs ont reçues par rslave restent en lecture-écriture (éprouvé sous unshare, util-linux 2.41.3 ; « mount --bind -o ro »
    d'un coup donne le même résultat). Une copie propagée reprend en revanche le drapeau « ro » du montage qu'on lie. D'où :
      1. lier la source sur un point intermédiaire HORS de la vitrine (relais_de) ;
      2. passer CE point en remount,bind,ro ;
      3. lier ce point sur le point de vitrine : l'hôte et chaque conteneur reçoivent une liaison en lecture seule ;
      4. retirer le point intermédiaire (la protection reste).
    Une étape qui échoue : ce qui a été posé est retiré, le point de vitrine reste VIDE ; jamais de liaison en lecture-écriture à la place
    d'une liaison en lecture seule. Un contrôle final relit findmnt : si le point n'est pas en lecture seule, la liaison est retirée."""
    if not ro:
        code, _, err = monter(["mount", "--bind", source, point])
        return code == 0, "" if code == 0 else "liaison %s impossible : %s" % (point, (err or "").strip()[:80])
    r = relais_de(point)
    try:
        os.makedirs(r, exist_ok=True)
    except OSError as e:
        return False, "point intermédiaire %s impossible (%s) : %s laissé vide" % (r, e, point)
    mts = montages_actuels()
    if mts is None:
        return False, "findmnt muet : %s laissé vide" % point
    if r in mts:                                        # reste d'un passage interrompu
        code, _, err = monter(["umount", r])
        if code != 0:
            return False, "point intermédiaire %s déjà monté et occupé (%s) : %s laissé vide" % (r, (err or "").strip()[:80], point)
    code, _, err = monter(["mount", "--bind", source, r])
    if code != 0:
        return False, "liaison du point intermédiaire %s impossible (%s) : %s laissé vide" % (r, (err or "").strip()[:80], point)
    code, _, err = monter(["mount", "-o", "remount,bind,ro", r])
    if code != 0:
        monter(["umount", r])
        return False, "lecture seule du point intermédiaire %s impossible (%s) : %s laissé vide" % (r, (err or "").strip()[:80], point)
    code, _, err = monter(["mount", "--bind", r, point])
    if code != 0:
        monter(["umount", r])
        return False, "liaison %s depuis le point intermédiaire impossible (%s) : laissé vide" % (point, (err or "").strip()[:80])
    c2, _, err2 = monter(["umount", r])
    note = "" if c2 == 0 else "point intermédiaire %s pas retiré (%s) : sans effet sur la protection, retiré au prochain essai" % (
        r, (err2 or "").strip()[:60])
    m = (montages_actuels() or {}).get(point)
    if not m or "ro" not in m.get("vfs", set()):
        c3, _, _ = monter(["umount", point])
        return False, "contrôle : %s pas en lecture seule après la liaison : %s" % (
            point, "retirée, point laissé vide" if c3 == 0 else "RETRAIT IMPOSSIBLE (occupée)")
    return True, note


# ------------------------------------------------------------------------------------------------ indexation
def compose_montages():
    try:
        return D.montages_compose(os.path.join(RACINE, "compose.yaml"), [os.path.join(RACINE, ".env")])
    except Exception:
        return []


def _dicts(ms):
    return [x for x in ms if isinstance(x, dict)]


def conteneur_de(hote, service, ms):
    """Chemin de l'hôte -> chemin dans le conteneur `service` (montage compose le plus précis), et le montage qui l'apporte."""
    best = None
    for x in _dicts(ms):
        if x["service"] == service and D._sous(hote, x["station"]) and (best is None or len(x["station"]) > len(best["station"])):
            best = x
    if not best:
        return None, None
    return os.path.normpath(best["conteneur"] + hote[len(best["station"].rstrip("/")):]), best


def racines_disque(d, ms):
    """-> [{"genre": movie|tv, "hote": dossier à lire (sur le disque), "expose": chemin d'hôte vu par les conteneurs (vitrine ou disque),
    "par_vitrine": bool}]."""
    out = []
    ls = liaisons(d)
    if ls:
        for l in ls:
            out.append({"genre": "movie" if l["genre"] == "films" else "tv", "hote": l["source"], "expose": l["point"], "par_vitrine": True})
        return out
    for dossier in d.get("arborescence") or []:
        if dossier.casefold() == D.DOSSIER_DCP.casefold():     # dcp-20270102 : DCP/ n'est jamais indexé (ni Radarr, ni Sonarr, ni Kodi)
            continue
        g = "tv" if dossier.lower() in SERIES else "movie"
        h = os.path.join(d["montage"], dossier)
        out.append({"genre": g, "hote": h, "expose": h, "par_vitrine": False})
    return out


def _empreinte_dossier(chemin):
    """Signature d'un dossier de titre : vidéos (chemin relatif, taille, date) jusqu'à trois niveaux ; ignore le reste."""
    sig = []
    for base, dirs, fichiers in os.walk(chemin):
        if base[len(chemin):].count(os.sep) >= 3:
            dirs[:] = []
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        for f in fichiers:
            if f.lower().endswith(VIDEO):
                p = os.path.join(base, f)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                sig.append("%s|%d|%d" % (os.path.relpath(p, chemin), st.st_size, int(st.st_mtime)))
    # hashlib, jamais hash() : la graine de hash() sur du texte change à chaque processus (PYTHONHASHSEED), l'empreinte doit survivre
    return {"n": len(sig), "sig": hashlib.sha256("\n".join(sorted(sig)).encode("utf-8", "surrogateescape")).hexdigest()[:16]}


def empreinte(d, ms):
    """{"<genre>:<dossier exposé>/<titre>": {"n", "sig", "genre", "expose"}} pour chaque dossier de titre du disque. Lecture seule."""
    out = {}
    for r in racines_disque(d, ms):
        try:
            noms = sorted(os.listdir(r["hote"]))
        except OSError:
            continue
        for n in noms:
            p = os.path.join(r["hote"], n)
            if n.startswith(".") or not os.path.isdir(p):
                continue
            e = _empreinte_dossier(p)
            if e["n"]:
                e.update(genre=r["genre"], expose=os.path.join(r["expose"], n), hote=p)
                out["%s:%s" % (r["genre"], os.path.join(r["expose"], n))] = e
    return out


def titres_arr(d, ms):
    """Titres de Radarr et Sonarr dont le dossier est sur ce disque (GET seulement). -> [{"genre", "id", "conteneur", "hote", "connus",
    "fichier"}] ; RuntimeError si une application ne répond pas."""
    out = []
    for r in racines_disque(d, ms):
        service = "radarr" if r["genre"] == "movie" else "sonarr"
        racine_c, _ = conteneur_de(r["expose"], service, ms)
        if not racine_c:
            continue
        base, cle, chemin = (RADARR, "RADARR_API_KEY", "/movie") if r["genre"] == "movie" else (SONARR, "SONARR_API_KEY", "/series")
        try:
            liste = http(base + chemin, cle=cle) or []
        except (OSError, ValueError) as e:
            raise RuntimeError("%s ne répond pas (%s)" % (service, type(e).__name__))
        for t in liste:
            p = os.path.normpath(t.get("path") or "")
            if not D._sous(p, racine_c) or p == racine_c:
                continue
            hote_expose = r["expose"] + p[len(racine_c):]
            hote = r["hote"] + p[len(racine_c):]
            if r["genre"] == "movie":
                mf = t.get("movieFile") or {}
                fichier = os.path.join(hote, mf["relativePath"]) if t.get("hasFile") and mf.get("relativePath") else None
                out.append({"genre": "movie", "id": t.get("id"), "conteneur": p, "hote": hote, "expose": hote_expose,
                            "connus": 1 if fichier else 0, "fichier": fichier})
            else:
                n = int(((t.get("statistics") or {}).get("episodeFileCount")) or 0)
                out.append({"genre": "tv", "id": t.get("id"), "conteneur": p, "hote": hote, "expose": hote_expose, "connus": n, "fichier": None})
    return out


def vers_dcp(t):
    """dcp-20270102 : ce titre vise-t-il un DCP (dossier DCP/ à la racine d'un disque, ou dossier qui porte un ASSETMAP) ? Jamais rescanné."""
    for c in (t.get("hote"), t.get("expose"), t.get("conteneur")):
        if c and any(p.casefold() == D.DOSSIER_DCP.casefold() for p in os.path.normpath(c).split(os.sep)):
            return True
    try:
        return bool(t.get("hote")) and D.est_dcp_noms(os.listdir(t["hote"]))
    except OSError:
        return False


def _videos_en_place(chemin):
    """evenements-manquants-liens-20270102 : nombre de vidéos PRÉSENTES dans le dossier d'un titre (trois niveaux, comme l'empreinte),
    liens compris SANS suivre leur cible : un lien vers le montage debrid vise le chemin des conteneurs (/mnt/debrid), absent de
    l'hôte ; il est pourtant bien sur ce disque. La question du garde-fou est « est-ce le bon disque ? », pas « la cible répond-elle ? »."""
    n = 0
    for base, dirs, fichiers in os.walk(chemin):
        if base[len(chemin):].count(os.sep) >= 3:
            dirs[:] = []
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        n += sum(1 for f in fichiers if f.lower().endswith(VIDEO) and os.path.lexists(os.path.join(base, f)))
    return n


def manquants(titres):
    """-> (connus, manquants) : fichiers que Radarr et Sonarr disent avoir sur ce disque et qui n'y sont pas. Un lien présent compte comme
    présent, même si sa cible n'est visible que dans les conteneurs (evenements-manquants-liens-20270102, fausse alerte du 02/01/2027)."""
    connus = absents = 0
    for t in titres:
        if not t["connus"]:
            continue
        connus += t["connus"]
        if t["genre"] == "movie":
            absents += 0 if os.path.lexists(t["fichier"]) else 1
        else:
            vus = _videos_en_place(t["hote"]) if os.path.isdir(t["hote"]) else 0
            absents += max(0, t["connus"] - vus)
    return connus, absents


def partages_samba():
    """config/samba/config.yml -> [(nom du partage, chemin dans le conteneur samba)]."""
    try:
        import yaml
        with open(SAMBA, encoding="utf-8") as h:
            c = yaml.safe_load(h) or {}
        return [(s["name"], os.path.normpath(s["path"])) for s in c.get("share") or [] if s.get("name") and s.get("path")]
    except Exception:
        return []


def chemin_kodi(hote_expose, ms, partages):
    """Chemin d'hôte d'un dossier exposé -> smb://<station>/<partage>/<reste>/ d'après compose.yaml (volumes de samba) et la
    configuration de samba ; None si aucun partage ne le couvre (rien n'est inventé)."""
    c, _ = conteneur_de(hote_expose, "samba", ms)
    if not c:
        return None
    for nom, chemin in sorted(partages, key=lambda x: -len(x[1])):
        if D._sous(c, chemin):
            reste = c[len(chemin.rstrip("/")):].strip("/")
            return "smb://%s/%s/%s/" % (STATION, nom, reste) if reste else None
    return None


def dossiers_en_file(ms):
    """Dossiers (hôte) déjà dans biblio-file.jsonl (et sa reprise) : un titre importé par Radarr ou Sonarr y passe déjà."""
    out = set()
    for f in (BIBLIO_FILE, os.path.join(os.path.dirname(BIBLIO_FILE), "biblio-file-reprise.jsonl")):
        try:
            with open(f, encoding="utf-8") as h:
                for l in h:
                    try:
                        x = json.loads(l)
                    except ValueError:
                        continue
                    dos = (x.get("dossier") or "").rstrip("/")
                    if not dos:
                        continue
                    for m in _dicts(ms):
                        if m["service"] in ("radarr", "sonarr") and D._sous(dos, m["conteneur"]):
                            out.add(os.path.normpath(m["station"] + dos[len(m["conteneur"]):]))
        except OSError:
            continue
    return out


def nouvel_id(t):
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(t)) + "-" + secrets.token_hex(3)


def demandes_kodi(d, motif, dossiers, t, reg):
    """-> liste de demandes v1 (50 dossiers au plus chacune). `dossiers` : [{"genre", "kodi", "local"}], déjà filtrés."""
    out, n = [], reg["scan_kodi_max"]
    for i in range(0, len(dossiers), n):
        out.append({"v": 1, "id": nouvel_id(t), "motif": motif, "disque": d["id"], "montage": d.get("montage"), "cree": int(t),
                    "dossiers": dossiers[i:i + n]})
    return out


def resultats_kodi():
    """Demandes déposées et réponses de la box (<id>.resultat.json : fait, reporté ou refusé)."""
    out = []
    for f in sorted(glob.glob(os.path.join(SCANS, "*.json"))):
        if f.endswith(".resultat.json"):
            continue
        dem = lire_json(f, {}) or {}
        res = lire_json(f[:-5] + ".resultat.json")
        out.append({"id": dem.get("id"), "motif": dem.get("motif"), "disque": D.masquer(dem.get("disque")), "dossiers": len(dem.get("dossiers") or []),
                    "resultat": (res or {}).get("resultat") or (res or {}).get("etat") or ("en attente" if res is None else "illisible")})
    return out


def conteneurs_frais(services, depuis):
    """Vrai si chaque conteneur a démarré APRÈS le retour du disque (sinon il garde l'ancien montage mort : compose.yaml:126-130)."""
    for s in services:
        code, sortie, _ = commande(["docker", "inspect", "-f", "{{.State.StartedAt}}", "media-" + s])
        if code != 0:
            return False, "media-%s introuvable" % s
        try:
            debut = datetime.datetime.fromisoformat(sortie.strip()[:19] + "+00:00").timestamp()   # « 2026-12-30T10:11:12.123456789Z »
        except ValueError:
            return False, "date de démarrage de media-%s illisible" % s
        if debut < depuis:
            return False, "media-%s démarré avant le retour du disque (à recréer, sur accord)" % s
    return True, ""


def _premiere_video(dossier, profondeur=3):
    """Première vidéo (ordre alphabétique) sous `dossier`, au plus `profondeur` niveaux ; None s'il n'y en a pas."""
    try:
        noms = sorted(os.listdir(dossier))
    except OSError:
        return None
    for n in noms:
        c = os.path.join(dossier, n)
        if os.path.isfile(c) and os.path.splitext(n)[1].lower() in VIDEO:
            return c
    if profondeur > 1:
        for n in noms:
            c = os.path.join(dossier, n)
            if os.path.isdir(c) and not n.startswith("."):
                v = _premiere_video(c, profondeur - 1)
                if v:
                    return v
    return None


def _lecture_directe(chemin):
    """Lit 4 Kio au début de `chemin` sans le cache (O_DIRECT) : un montage mort (disque parti) répond par une erreur même si ses
    dossiers restent listables depuis le cache. -> (bool, raison)."""
    import mmap
    try:
        fd = os.open(chemin, os.O_RDONLY | getattr(os, "O_DIRECT", 0))
    except OSError as ex:
        return False, "ouverture impossible (%s)" % (ex.strerror or type(ex).__name__)
    try:
        tampon = mmap.mmap(-1, 4096)
        return os.preadv(fd, [tampon], 0) > 0, "lecture vide"
    except OSError as ex:
        return False, "lecture impossible (%s)" % (ex.strerror or type(ex).__name__)
    finally:
        os.close(fd)


def conteneurs_vivants(racines, ms):
    """evenements-montage-vivant-20270102 : des conteneurs démarrés AVANT le retour du disque n'ont à être recréés que s'ils gardent
    un montage mort. Cas du 01/01/2027 : Trident bloqué 4 min sans jamais être démonté, conteneurs intacts mais indexation bloquée.
    Vrai seulement si, pour chaque racine et chaque conteneur qui la voit, par /proc/<pid>/root (lecture seule, aucune commande
    dans le conteneur) : même dossier que l'hôte (st_dev et st_ino), même liste de noms, et une vidéo lue sans le cache. Sinon
    -> (False, raison) : l'alerte « à recréer » reste."""
    for x in racines:
        try:
            noms_hote, st_hote = set(os.listdir(x["expose"])), os.stat(x["expose"])
        except OSError as ex:
            return False, "%s illisible sur l'hôte (%s)" % (x["expose"], type(ex).__name__)
        video = _premiere_video(x["expose"])
        for s in ("radarr" if x["genre"] == "movie" else "sonarr", "samba"):
            c, _ = conteneur_de(x["expose"], s, ms)
            if not c:
                continue
            pid = pid_conteneur(s)
            if not pid:
                return False, "media-%s ne tourne pas" % s
            vue = os.path.join(PROC, str(pid), "root") + c
            try:
                st, noms = os.stat(vue), set(os.listdir(vue))
            except OSError as ex:
                return False, "media-%s : %s illisible (%s)" % (s, c, type(ex).__name__)
            if (st.st_dev, st.st_ino) != (st_hote.st_dev, st_hote.st_ino) or noms != noms_hote:
                return False, "media-%s : %s n'est pas le dossier que voit l'hôte" % (s, c)
            if video:
                ok, raison = _lecture_directe(vue + video[len(x["expose"].rstrip("/")):])
                if not ok:
                    return False, "media-%s : %s : %s" % (s, c, raison)
    return True, ""


def _deseq(x):
    """Échappements octaux de mountinfo (\\040 espace, \\011, \\012, \\134)."""
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), x)


def lire_mountinfo(f):
    """/proc/<pid>/mountinfo -> [{"point", "racine", "options" (du point), "fstype", "source"}] dans l'ordre (le dernier d'un point est
    celui du dessus) ; None si illisible."""
    try:
        with open(f, encoding="utf-8", errors="surrogateescape") as h:
            lignes = h.read().splitlines()
    except OSError:
        return None
    out = []
    for l in lignes:
        avant, sep, apres = l.partition(" - ")
        a, b = avant.split(), apres.split()
        if not sep or len(a) < 6 or len(b) < 2:
            continue
        out.append({"racine": _deseq(a[3]), "point": _deseq(a[4]), "options": set(a[5].split(",")), "fstype": b[0], "source": _deseq(b[1])})
    return out


def pid_conteneur(service):
    """Pid du processus principal de media-<service> (docker inspect, lecture seule) ; None s'il ne tourne pas."""
    code, sortie, _ = commande(["docker", "inspect", "-f", "{{.State.Pid}}", "media-" + service])
    try:
        pid = int(sortie.strip()) if code == 0 else 0
    except ValueError:
        pid = 0
    return pid or None


def meme_source(a, b):
    return bool(a) and bool(b) and (a == b or os.path.realpath(a) == os.path.realpath(b))


def mode_vu(pid, chemin_c, source, dossier):
    """Ce que voit le processus `pid` au point `chemin_c` (son /proc/<pid>/mountinfo, pas celui de l'hôte) -> (mode, raison) ;
    mode : "ro" | "rw" pour le bon dossier du bon disque, None sinon (illisible, rien de monté, autre source)."""
    mi = lire_mountinfo(os.path.join(PROC, str(pid), "mountinfo"))
    if mi is None:
        return None, "mountinfo illisible"
    dessus = [m for m in mi if m["point"] == chemin_c]
    if not dessus:
        return None, "aucun montage sur %s (racine de la vitrine pas « shared » ?)" % chemin_c
    m = dessus[-1]
    if not meme_source(m["source"], source) or not m["racine"].rstrip("/").endswith("/" + dossier):
        return None, "%s vu depuis %s:%s, pas le disque (%s:/%s)" % (chemin_c, m["source"], m["racine"], source, dossier)
    return ("ro" if "ro" in m["options"] else "rw"), ""


def vu_dans(service, chemin_c, source, dossier, rw):
    """-> (bool, raison) : le conteneur voit-il, au point `chemin_c`, le dossier `dossier` du disque `source` (et en lecture-écriture si
    `rw`) ? Lu dans /proc/<pid>/mountinfo : c'est ce que voit le conteneur, pas ce que voit l'hôte."""
    pid = pid_conteneur(service)
    if not pid:
        return False, "media-%s ne tourne pas" % service
    mode, raison = mode_vu(pid, chemin_c, source, dossier)
    if mode is None:
        return False, "media-%s : %s" % (service, raison)
    if rw and mode != "rw":
        return False, "media-%s voit %s en lecture seule" % (service, chemin_c)
    return True, ""


def espaces_tenant(source):
    """Espaces de noms de montage AUTRES que celui de l'hôte où `source` est encore monté (un conteneur sans propagation garde le disque
    vivant après le démontage de l'hôte). -> [(pid, nom du processus, point)] ; lecture seule de /proc."""
    try:
        moi = os.readlink(os.path.join(PROC, "self", "ns", "mnt"))
    except OSError:
        moi = None
    vus, out = set(), []
    try:
        pids = sorted((int(x) for x in os.listdir(PROC) if x.isdigit()))
    except OSError:
        return out
    for pid in pids:
        try:
            ns = os.readlink(os.path.join(PROC, str(pid), "ns", "mnt"))
        except OSError:
            continue
        if ns == moi or ns in vus:
            continue
        vus.add(ns)
        for m in lire_mountinfo(os.path.join(PROC, str(pid), "mountinfo")) or []:
            if meme_source(m["source"], source):
                try:
                    nom = open(os.path.join(PROC, str(pid), "comm"), encoding="utf-8").read().strip()
                except OSError:
                    nom = "?"
                out.append((pid, nom, m["point"]))
                break
    return out


def utilisateurs(chemin):
    """Processus qui utilisent le système de fichiers de `chemin` (fuser -m, lecture seule) : [(pid, nom)] ; None si fuser échoue.
    fuser rend 1 pour « personne » ET pour une erreur (chemin absent : un message, puis 1) : seul le code 1 SANS rien sur la sortie
    d'erreur veut dire « personne » ; 1 avec un message, ou tout autre code que 0 et 1 = None (--liberer s'arrête)."""
    code, sortie, err = commande(["fuser", "-m", chemin])
    if code == 1:
        return [] if not (err or "").strip() and not (sortie or "").strip() else None
    if code != 0:
        return None
    out = []
    for x in re.findall(r"\d+", sortie or ""):
        try:
            nom = open(os.path.join(PROC, x, "comm"), encoding="utf-8").read().strip()
        except OSError:
            nom = "?"
        out.append((int(x), nom))
    return out


def ecrire_absent(alias, d):
    os.makedirs(ABSENTS, exist_ok=True)
    ecrire_atomique(os.path.join(ABSENTS, alias), "Disque absent : « %s » (%s) n'est pas branché ; ses points de vitrine sont vides. "
                    "Rien n'a été supprimé.\n" % (d.get("nom") or alias, D.masquer(d.get("id"))), 0o644)


def effacer_absent(alias):
    try:
        os.unlink(os.path.join(ABSENTS, alias))
    except OSError:
        pass


# ------------------------------------------------------------------------------------------------ registre (seuls champs écrits : etat, vu_le, nouvelles entrées « a-classer »)
def ecrire_registre(r, fichier):
    erreurs = D.valider(r)
    if erreurs:
        raise RuntimeError("registre modifié invalide, rien écrit : " + " ; ".join(erreurs[:3]))
    ecrire_atomique(fichier, r)


# ------------------------------------------------------------------------------------------------ un passage
class Passage:
    def __init__(self, appliquer, evenement=False):
        self.appliquer, self.evenement = appliquer, evenement
        self.t = maintenant()
        self.reg = reglages()
        self.lignes, self.actions, self.alertes = [], [], []
        self.code = 0
        self.registre_modifie = False

    def dire(self, texte):
        journal(self.lignes, texte)

    def faire(self, texte, fn=None):
        """Une action : dite, puis faite seulement avec --appliquer."""
        self.actions.append(texte)
        self.dire(("FAIT    " if self.appliquer else "[simulation] ") + texte)
        if self.appliquer and fn:
            return fn()
        return None

    def oublier(self, cle):
        """La condition a disparu : la clé est effacée, une seconde panne alertera de nouveau."""
        self.etat.setdefault("notifie", {}).pop(cle, None)

    def alerter(self, titre, texte, priorite=4, cle=None):
        if cle and cle in self.etat.setdefault("notifie", {}):
            return
        self.alertes.append(titre)
        self.dire(("ALERTE  " if self.appliquer else "[simulation] alerte : ") + titre + " : " + texte.replace("\n", " "))
        if self.appliquer:
            if notifier(titre, texte, priorite):
                if cle:
                    self.etat["notifie"][cle] = int(self.t)
            else:
                self.code = max(self.code, 3)

    # -------------------------------------------------------------------- relevé stable
    def relever(self):
        r = releve()
        essais = self.reg["stabilisation_essais"] if self.evenement or self.reg["stabilisation_s"] else 1
        for _ in range(max(1, essais) - 1):
            if not self.reg["stabilisation_s"]:
                break
            time.sleep(self.reg["stabilisation_s"])
            r2 = releve()
            if resume(r2) == resume(r):
                return r2, True
            r = r2
        if self.reg["stabilisation_s"] and essais > 1:
            return r, False
        return r, True

    # -------------------------------------------------------------------- principal
    def lancer(self, fichier_registre):
        self.fichier_registre = fichier_registre
        self.premiere = not os.path.exists(ETAT)
        self.etat = (lire_json(ETAT, {}) or {}) if os.path.exists(ETAT) else {}
        self.etat.setdefault("disques", {})
        self.etat.setdefault("notifie", {})
        if not os.path.exists(fichier_registre):
            self.dire("registre absent (%s) : rien à faire ; il se crée par disques-inventaire.py --appliquer" % os.path.relpath(fichier_registre, RACINE))
            return 0
        try:
            registre = D.lire(fichier_registre, strict=True)
        except D.Refus as e:
            # comme le garde-fou des manquants : une alerte, le code 1 une seule fois (au passage qui alerte), puis 0 ; clé effacée au retour
            nouvelle = "registre-illisible" not in self.etat["notifie"]
            self.alerter("Disques : registre illisible", "%s. Rien n'est fait (ni quarantaine levée, ni vitrine, ni indexation) "
                         "tant qu'il n'est pas corrigé." % e, 4, cle="registre-illisible")
            self.dire("registre illisible%s : rien n'est fait" % ("" if nouvelle else " (déjà signalé)"))
            self.sauver()
            return max(self.code, 1 if nouvelle else 0)
        self.etat["notifie"].pop("registre-illisible", None)
        self.registre = registre
        try:
            r, stable = self.relever()
        except RuntimeError as e:
            self.alerter("Disques : relevé impossible", "%s : rien n'est décidé." % e, 3, cle="releve")
            self.sauver()
            return 1
        self.oublier("releve")
        self.stable = stable
        if not stable:
            self.dire("relevés instables (événements en rafale) : protection seulement à ce passage ; le suivant reprendra")
        self.mts = montages(r["findmnt"])
        self.vols = volumes(r)
        self.ms = compose_montages()
        self.interdite = plage_interdite(self.t, self.reg["plage_interdite"])
        if self.interdite:
            self.dire("plage %02d:%02d-%02d:%02d : protection seulement (aucune vitrine remise, aucune indexation)"
                      % tuple(self.reg["plage_interdite"][0] + self.reg["plage_interdite"][1]))
        evalues = {}
        for d in registre.get("disques", []):
            if d.get("lieu") != "station" or d.get("role") not in ("bibliotheque-perso", "pool"):
                continue
            evalues[d["id"]] = evaluer(d, self.vols, self.mts, self.reg)
        if self.appliquer and self.premiere:
            mal = pools_mal_reconnus(registre, evalues, self.mts)
            if mal:
                # rien n'est écrit (ni état, ni quarantaine) : la première pose se reprend après correction, en commençant par --simuler
                self.dire("REFUS première pose (aucun état antérieur) : le pool n'est pas reconnu tel que le registre l'attend ; rien n'est "
                          "fait. Relire disques-evenements.py --simuler (ou --verifier-pose) et corriger le registre ou le montage : "
                          + " ; ".join(mal))
                return 1
        # les pools d'abord : une branche manquante met tout le pool en quarantaine
        for p in registre.get("pools", []):
            self.traiter_pool(p, evalues)
        for d in registre.get("disques", []):
            if d["id"] in evalues and d.get("role") == "bibliotheque-perso":
                try:
                    self.traiter_disque(d, evalues[d["id"]])
                except Arret as e:
                    self.code = max(self.code, e.code)
                    self.dire("ARRÊT %s : %s" % (nom_court(d), e))
        self.inconnus()
        if self.registre_modifie:
            self.faire("registre mis à jour (%s)" % os.path.relpath(fichier_registre, RACINE),
                       lambda: ecrire_registre(self.registre, fichier_registre))
        if not self.actions and not self.alertes:
            self.dire("rien à faire")
        self.sauver()
        return self.code

    def sauver(self):
        self.etat["dernier_passage"] = int(self.t)
        if self.appliquer:
            ecrire_atomique(ETAT, self.etat)

    # -------------------------------------------------------------------- registre
    def noter_etat(self, d, etat):
        """Champ « etat » du registre : present | absent (jamais « vide »). La quarantaine n'est pas écrite ici (disques-veille la tient)."""
        if d.get("etat") != etat and not (etat == "present" and d.get("etat") == "quarantaine"):
            self.dire("registre : %s %s -> %s" % (nom_court(d), d.get("etat"), etat))
            d["etat"] = etat
            self.registre_modifie = True
        if etat == "present" and d.get("vu_le") != jour(self.t):
            d["vu_le"] = jour(self.t)
            self.registre_modifie = True

    # -------------------------------------------------------------------- quarantaine (mécanisme de disques-veille)
    def poser_quarantaine(self, cle, raison):
        if en_quarantaine(cle):
            return
        def faire():
            if cle in CLES_VEILLE:
                veille("--appliquer")                     # passage de la veille : quarantaine, alerte, arrêt des tâches gardées
            if not en_quarantaine(cle):                   # même fichier, même forme que disques-veille.py
                os.makedirs(ETAT_VEILLE, exist_ok=True)
                ecrire_atomique(os.path.join(ETAT_VEILLE, "quarantaine-" + cle),
                                "Quarantaine posée le %s : %s (disques-evenements)\nLever : %s\n"
                                % (time.strftime("%d/%m/%Y %H:%M", time.localtime(self.t)), raison,
                                   ("%s/scripts/disques-veille.py --acquitter %s --appliquer" if cle in CLES_VEILLE else
                                    "%s/scripts/disques-evenements.py --acquitter %s --appliquer") % (RACINE, cle)), 0o644)
        self.faire("quarantaine-%s : écritures de la pile suspendues (%s)" % (cle, raison), faire)

    def quarantaine_levable(self, cle, info):
        """-> (levée ou absente, raison). La quarantaine ne finit que si disques-veille le permet."""
        if not en_quarantaine(cle):
            if cle in CLES_VEILLE:
                code, _, err = veille("--garde", cle)
                return code == 0, (err or "").strip()[-200:] or "garde de disques-veille refusée"
            return True, ""
        if cle not in CLES_VEILLE:
            return False, "quarantaine-%s maintenue : lever après contrôle par disques-evenements.py --acquitter %s --appliquer" % (cle, cle)
        texte = ""
        try:
            texte = open(os.path.join(ETAT_VEILLE, "quarantaine-" + cle), encoding="utf-8").read()
        except OSError:
            pass
        absence_seule = re.search(r"absent|non monté", texte) and not re.search(r"NTFS|ext4|entrée/sortie|lecture seule|montage mort", texte)
        if not self.reg["acquitter_auto"] or not absence_seule:
            return False, ("quarantaine-%s maintenue : contrôle du volume puis disques-veille.py --acquitter %s --appliquer" % (cle, cle))
        code, sortie, _ = (veille("--acquitter", cle, "--appliquer") if self.appliquer else veille("--acquitter", cle))
        self.faire("disques-veille.py --acquitter %s (acquitter_auto) : %s" % (cle, sortie.strip()[:120]))
        return code == 0 and (not self.appliquer or not en_quarantaine(cle)), "disques-veille refuse : " + sortie.strip()[:120]

    # -------------------------------------------------------------------- pool
    def traiter_pool(self, p, evalues):
        cle = p.get("alias") or "pool"
        brs = D.branches(self.registre, p)
        manquent = [(b, evalues.get(b["id"])) for b in brs if (evalues.get(b["id"]) or {}).get("etat") != "present"]
        if not self.mts.get(p["montage"]) or self.mts[p["montage"]]["fstype"] != "fuse.mergerfs":
            manquent.append(({"nom": "mergerfs", "id": "pool"}, {"raisons": ["pool non monté sur %s" % p["montage"]]}))
        e = self.etat["disques"].setdefault("pool:" + p["montage"], {})
        for b in brs:
            if b["id"] in evalues:
                self.noter_etat(b, "present" if evalues[b["id"]]["etat"] == "present" else "absent")
        if manquent:
            raisons = "; ".join("%s : %s" % (nom_court(b), "; ".join(i["raisons"]) if i else "inconnu") for b, i in manquent)
            if e.get("etat") != "incomplet":
                self.alerter("Disques : pool incomplet", "Branche(s) du pool %s : %s. Aucune écriture dans le pool tant qu'il manque une "
                             "branche (D2 du plan) ; rien n'est effacé, aucun rescan." % (p["montage"], raisons), 4, cle="pool-" + p["montage"])
            self.poser_quarantaine(cle, "pool incomplet : " + raisons)
            e.update(etat="incomplet", depuis=e.get("depuis") if e.get("etat") == "incomplet" else int(self.t))
            return
        if e.get("etat") == "incomplet":
            ok, raison = self.quarantaine_levable(cle, None)
            self.dire("pool %s complet de nouveau%s" % (p["montage"], "" if ok else " ; " + raison))
            self.etat["notifie"].pop("pool-" + p["montage"], None)
        e.update(etat="complet")

    # -------------------------------------------------------------------- disque de contenu
    def traiter_disque(self, d, info):
        e = self.etat["disques"].setdefault(d["id"], {})
        avant = e.get("etat") or ("present" if d.get("etat") in ("present", "quarantaine") else "absent")
        cle = cle_quarantaine(d, self.registre)
        ls = liaisons(d)
        if info["etat"] != "present":
            self.retrait(d, info, e, avant, cle, ls)
            return
        # présent et sain
        self.noter_etat(d, "present")
        if avant != "present":
            e["revenu_le"] = int(self.t)
            e["indexation"] = "en_attente"
            self.dire("%s : revenu (%s)" % (nom_court(d), info["source"]))
            self.oublier("retrait-" + d["id"])
            e.pop("libere_le", None)
        # vitrine-etape2-20270102 : un disque présent et sain n'a plus de raison d'être en défaut ; l'ancienne liste (« Films illisible »
        # d'une contention passée) restait dans l'état et dans --etat alors que le disque était sain et la quarantaine levée.
        e.update(etat="present", source=info["source"], vu=int(self.t), raisons=[])
        if not self.stable:
            return
        seuil = D.seuils(self.registre, d).get("arret_go")
        plein = seuil is not None and info["libre"] is not None and info["libre"] < seuil * 10 ** 9
        if plein:
            self.dire("%s : %d Go libres, sous le seuil d'arrêt (%d Go) : écritures à surveiller" % (nom_court(d), info["libre"] // 10 ** 9, seuil))
        libre_q, raison_q = self.quarantaine_levable(cle, info) if cle else (True, "")
        if not libre_q and avant != "present":
            self.alerter("Disque %s revenu" % (d.get("nom") or d.get("alias")), "Branché, monté et lisible. %s." % raison_q, 3,
                         cle="retour-q-" + d["id"])
        if self.interdite:
            return
        vitrine_ok = self.vitrine_remettre(d, info, ls, quarantaine=not libre_q)
        if not libre_q:
            if e.get("indexation") == "en_attente":
                self.dire("%s : indexation en attente de la fin de quarantaine" % nom_court(d))
            return
        self.oublier("retour-q-" + d["id"])
        if not vitrine_ok:
            if e.get("indexation") == "en_attente" or e.get("en_cours"):
                self.dire("%s : vitrine pas remise entièrement : aucune indexation à ce passage" % nom_court(d))
            return
        self.indexer(d, info, e)

    def retrait(self, d, info, e, avant, cle, ls):
        etat = info["etat"]
        if etat in ("absent", "non-monte"):
            self.noter_etat(d, "absent")
        if e.get("libere_le") and etat in ("absent", "non-monte"):
            self.dire("%s : libéré à la demande (--liberer), %s" % (nom_court(d), info["raisons"][0]))
        elif avant == "present" or not e.get("etat"):
            if avant == "present":
                self.alerter("Disque %s : %s" % (d.get("nom") or d.get("alias"), info["raisons"][0]),
                             "Noté absent au registre (jamais pris pour un disque vide). Écritures suspendues (quarantaine), liaisons de la "
                             "vitrine retirées, aucun rescan Radarr ou Sonarr, aucun nettoyage Kodi. Rien n'est effacé." if etat in ("absent", "non-monte")
                             else "Ce disque n'est pas utilisable tel quel (%s) : écritures suspendues, aucune indexation." % "; ".join(info["raisons"]),
                             4, cle="retrait-" + d["id"])
        if cle:
            self.poser_quarantaine(cle, "; ".join(info["raisons"]))
        else:
            self.dire("%s : sans alias au registre, aucune quarantaine possible (à compléter)" % nom_court(d))
        e.update(etat=etat, depuis=e.get("depuis") if e.get("etat") == etat else int(self.t), raisons=info["raisons"])
        if e.get("empreinte") is not None or etat in ("absent", "non-monte"):
            e["indexation"] = "en_attente"        # au retour : indexation ciblée (comparée à l'empreinte d'avant le retrait)
        if etat == "lecture-seule" and not self.interdite:
            self.vitrine_remettre(d, info, ls, quarantaine=True)     # lecture seule : la vitrine reste lisible, en lecture seule
            return
        if ls and d.get("alias") and not os.path.exists(os.path.join(ABSENTS, d["alias"])):
            self.faire("repère d'absence %s (hors de la vitrine : le point reste vide)" % os.path.join(ABSENTS, d["alias"]),
                       lambda: ecrire_absent(d["alias"], d))
        if self.appliquer:
            e.pop("quarantaine_vitrine", None)
        for l in ls:
            self.vitrine_retirer(d, l, info)
        if e.get("quarantaine_vitrine") != "incomplète":
            self.oublier("q-vitrine-" + d["id"])

    def vitrine_retirer(self, d, l, info):
        m = self.mts.get(l["point"])
        if not m:
            return
        e = self.etat["disques"].setdefault(d["id"], {})
        def faire():
            code, _, err = monter(["umount", l["point"]])
            if code != 0:
                # disque débranché : le périphérique n'est plus là, rien ne s'y écrit ; non monté, vide, montage mort : la liaison
                # restante garde le système de fichiers vivant et inscriptible
                inscriptible = "ro" not in m.get("vfs", set()) and info["etat"] != "absent"
                self.dire("liaison %s occupée (%s) : laissée, nouvel essai au passage suivant (jamais umount -l ni -f)%s"
                          % (l["point"], (err or "").strip()[:80],
                             " ; quarantaine incomplète : le disque reste inscriptible par cette liaison" if inscriptible else ""))
                e["vitrine_occupee"] = True
                if inscriptible:
                    e["quarantaine_vitrine"] = "incomplète"
                    self.alerter("Disque %s : quarantaine incomplète, le disque reste inscriptible" % (d.get("nom") or d.get("alias")),
                                 "%s est occupée et reste en lecture-écriture (%s). Nouvel essai au passage suivant ; aucune indexation."
                                 % (l["point"], "; ".join(info["raisons"])), 4, cle="q-vitrine-" + d["id"])
            else:
                e.pop("vitrine_occupee", None)
        self.faire("vitrine : liaison %s retirée (umount simple) ; le dossier immuable reste, totalement vide" % l["point"], faire)

    def modes_conteneurs(self, l, v):
        """Ce que radarr et sonarr voient de la liaison `l` (mountinfo) -> [(service, mode|None, raison)] ; un service sans volume sur la
        vitrine (compose.yaml) ou arrêté est sauté (arrêté : il recevra à son départ la copie du montage actuel de l'hôte)."""
        out = []
        for s in ("radarr", "sonarr"):
            c, _ = conteneur_de(l["point"], s, self.ms)
            if not c:
                continue
            pid = pid_conteneur(s)
            if not pid:
                continue
            mode, raison = mode_vu(pid, c, v["chemin"], l["dossier"])
            out.append((s, mode, raison))
        return out

    def vitrine_remettre(self, d, info, ls, quarantaine):
        """Pose ou règle les liaisons. -> vrai si TOUTES sont en place dans le bon mode à la fin (sinon : aucune indexation).
        Lecture seule : par lier() (point intermédiaire). Changement de mode : umount simple du point puis nouvelle liaison, JAMAIS de
        remontage du point de vitrine. Umount refusé : l'ancien mode reste, c'est dit, nouvel essai au passage suivant. En quarantaine, la
        preuve par mountinfo vaut aussi : radarr et sonarr doivent voir « ro » ; sinon la quarantaine est dite incomplète (une alerte)."""
        tout = True
        e = self.etat["disques"].setdefault(d["id"], {})
        v = info["volume"]
        for l in ls:
            place = liaison_en_place(l, self.mts, v)
            fuite = []
            if place and place["bon"] and place["ro"] == quarantaine:
                if quarantaine and v is not None:
                    # hôte en lecture seule mais un conteneur en lecture-écriture (remontage direct d'avant) : liaison à refaire
                    fuite = [s for s, mode, _ in self.modes_conteneurs(l, v) if mode == "rw"]
                if not fuite:
                    self.oublier("vitrine-autre-" + l["point"])
                    self.oublier("vitrine-prot-" + l["point"])
                    continue
            if place and not place["bon"]:
                self.alerter("Vitrine : liaison inattendue", "%s est monté depuis %s, pas depuis %s : je n'y touche pas."
                             % (l["point"], place["source"], nom_court(d)), 4, cle="vitrine-autre-" + l["point"])
                tout = False
                continue
            self.oublier("vitrine-autre-" + l["point"])
            ok, raison = point_protege(l["point"]) if not place else (True, "")
            if not ok:
                self.alerter("Vitrine : %s" % raison, "%s n'est pas lié (%s)." % (l["point"], nom_court(d)), 4, cle="vitrine-prot-" + l["point"])
                tout = False
                continue
            self.oublier("vitrine-prot-" + l["point"])
            if place:              # bonne liaison, mauvais mode (ou vue en lecture-écriture par un conteneur) : retrait puis nouvelle liaison
                ancien = "lecture seule" if place["ro"] else "lecture-écriture"
                def changer(l=l, ancien=ancien):
                    code, _, err = monter(["umount", l["point"]])
                    if code != 0:
                        self.dire("vitrine : %s occupée (%s) : ancien mode gardé (%s), nouvel essai au passage suivant ; rien n'est indexé%s"
                                  % (l["point"], (err or "").strip()[:80], ancien,
                                     " ; quarantaine incomplète : le disque reste inscriptible" if quarantaine and ancien == "lecture-écriture" else ""))
                        return False
                    ok2, texte = lier(l["source"], l["point"], quarantaine)
                    if texte:
                        self.dire("vitrine : %s : %s" % (l["point"], texte))
                    return ok2
                motif = (" (vue en lecture-écriture par %s)" % ", ".join(fuite)) if fuite else ""
                if not self.faire("vitrine : %s passe de %s à %s%s : umount simple puis nouvelle liaison%s"
                                  % (l["point"], ancien, "lecture seule (quarantaine)" if quarantaine else "lecture-écriture", motif,
                                     " par un point intermédiaire" if quarantaine else ""), changer):
                    tout = False
                continue
            if e.get("empreinte") is None:
                e["indexation"] = "en_attente"      # première liaison d'un disque validé : indexation « ajout »
            def poser(l=l):
                ok2, texte = lier(l["source"], l["point"], quarantaine)
                if texte:
                    self.dire("vitrine : %s : %s" % (l["point"], texte))
                return ok2
            if not self.faire("vitrine : %s lié à %s%s" % (l["point"], l["source"], " en lecture seule par un point intermédiaire (quarantaine)"
                                                            if quarantaine else ""), poser):
                tout = False
        if quarantaine and ls:
            self.preuve_quarantaine(d, info, ls, e)
        else:
            e.pop("quarantaine_vitrine", None)
            self.oublier("q-vitrine-" + d["id"])
        if tout and ls and d.get("alias") and os.path.exists(os.path.join(ABSENTS, d["alias"])):
            self.faire("repère d'absence %s effacé" % os.path.join(ABSENTS, d["alias"]), lambda: effacer_absent(d["alias"]))
        return tout

    def preuve_quarantaine(self, d, info, ls, e):
        """Quarantaine d'un disque présent : relevé relu (l'hôte voit chaque point en lecture seule ou vide) et mountinfo de radarr et
        sonarr (« ro »). Étanche seulement si tout est prouvé ; sinon « incomplète », une alerte par panne, clé effacée au retour."""
        if not self.appliquer:
            return
        mts = montages_actuels()
        v = info["volume"]
        problemes, inscriptible = [], False
        for l in ls:
            m = (mts or {}).get(l["point"]) if mts is not None else None
            if mts is None:
                problemes.append("findmnt muet")
                break
            if not m:
                continue                              # point vide : rien n'y est écrit (dossier immuable)
            if "ro" not in m.get("vfs", set()):
                inscriptible = True
                problemes.append("%s en lecture-écriture sur l'hôte" % l["point"])
                continue
            for s, mode, raison in (self.modes_conteneurs(l, v) if v is not None else []):
                if mode == "rw":
                    inscriptible = True
                    problemes.append("media-%s voit %s en lecture-écriture" % (s, l["point"]))
                elif mode is None:
                    problemes.append("media-%s : %s" % (s, raison))
        if not problemes:
            e["quarantaine_vitrine"] = "étanche"
            self.oublier("q-vitrine-" + d["id"])
            return
        e["quarantaine_vitrine"] = "incomplète"
        e["quarantaine_raisons"] = problemes[:5]
        titre = ("Disque %s : quarantaine incomplète, le disque reste inscriptible" if inscriptible
                 else "Disque %s : quarantaine incomplète, lecture seule non prouvée") % (d.get("nom") or d.get("alias"))
        self.dire("%s (%s)" % (titre, " ; ".join(problemes[:3])))
        self.alerter(titre, "%s. Aucune indexation ; nouvel essai au passage suivant." % " ; ".join(problemes[:3]), 4, cle="q-vitrine-" + d["id"])

    # -------------------------------------------------------------------- indexation ciblée
    def preuve_conteneurs(self, d, info, racines):
        """Avant tout rescan : chaque liaison de vitrine en place, en lecture-écriture, depuis CE disque (relevé relu) ; et radarr, sonarr,
        samba qui VOIENT le dossier du disque à leur chemin (/proc/<pid>/mountinfo). Couvre une racine de vitrine pas « shared » (au
        redémarrage), un conteneur qui garde un ancien montage, une liaison retirée entre-temps. -> (bool, raison)."""
        try:
            r = releve()
        except RuntimeError as ex:
            return False, str(ex)
        mts = montages(r["findmnt"])
        v = trouver_volume(d, volumes(r))
        if v is None:
            return False, "le disque n'est plus vu"
        for x in racines:
            dossier = os.path.basename(x["hote"].rstrip("/"))
            if x["par_vitrine"]:
                place = liaison_en_place({"point": x["expose"], "dossier": dossier}, mts, v)
                if not place or not place["bon"] or place["ro"]:
                    return False, "liaison %s pas en place en lecture-écriture" % x["expose"]
            requis = ("radarr" if x["genre"] == "movie" else "sonarr", "samba")
            for s in SERVICES_VUS:
                c, _ = conteneur_de(x["expose"], s, self.ms)
                if not c:
                    if s in requis:
                        return False, "%s n'est monté dans aucun volume de media-%s (compose.yaml)" % (x["expose"], s)
                    continue
                ok, raison = vu_dans(s, c, v["chemin"], dossier, rw=(s != "samba"))
                if not ok:
                    return False, raison
        return True, ""

    def meme_montage(self, d, info):
        """Relit le relevé : faux si le disque a bougé depuis le début (parti, remonté ailleurs, autre périphérique)."""
        try:
            r = releve()
        except RuntimeError:
            return False
        i2 = evaluer(d, volumes(r), montages(r["findmnt"]), self.reg)
        return i2["etat"] == "present" and i2["source"] == info["source"] and i2["montage_id"] == info["montage_id"]

    def indexer(self, d, info, e):
        """Indexation ciblée. L'empreinte n'est enregistrée qu'une fois TOUT fini (tous les rescans, puis les demandes Kodi) : entre deux
        passages, le travail en cours est dans e["en_cours"] (empreinte visée, rescans restants, dossiers pour Kodi, montage). Si le
        montage bouge, en_cours est jeté et tout est recalculé contre l'ANCIENNE empreinte : aucun titre n'est perdu (un rescan refait
        est sans effet)."""
        en_cours = e.get("en_cours")
        if en_cours and (en_cours.get("montage_id") != info["montage_id"] or en_cours.get("source") != info["source"]):
            self.dire("%s : le montage a changé depuis le passage précédent : indexation recalculée en entier" % nom_court(d))
            if self.appliquer:
                e.pop("en_cours", None)
            en_cours = None
            e["indexation"] = "en_attente"
        if not en_cours and e.get("indexation") != "en_attente":
            age = self.t - e.get("empreinte_le", 0)
            if self.appliquer and (age >= self.reg["empreinte_age_s"] or not e.get("empreinte")):
                emp = empreinte(d, self.ms)
                if emp or not e.get("empreinte"):
                    e["empreinte"], e["empreinte_le"] = emp, int(self.t)
            return
        racines = racines_disque(d, self.ms)
        if not racines:
            e["indexation"] = "faite"
            return
        if any(not r["par_vitrine"] for r in racines):
            ok, raison = conteneurs_frais(["radarr", "sonarr", "samba"], e.get("revenu_le", self.t))
            if not ok:
                vivant, pourquoi = conteneurs_vivants(racines, self.ms)      # evenements-montage-vivant-20270102
                if vivant:
                    self.dire("%s : %s, mais chaque conteneur lit le montage actuel (même dossier, lecture sans cache) : pas de "
                              "recréation nécessaire" % (nom_court(d), raison))
                    ok = True
                else:
                    raison = "%s ; %s" % (raison, pourquoi)
            if not ok:
                self.alerter("Disque %s revenu : conteneurs à recréer" % (d.get("nom") or d.get("alias")),
                             "%s. Aucune indexation tant que ce n'est pas fait." % raison, 3, cle="frais-" + d["id"])
                return
            self.oublier("frais-" + d["id"])
        ok, raison = self.preuve_conteneurs(d, info, racines)
        if not ok:
            self.alerter("Disque %s : pas encore vu par les conteneurs" % (d.get("nom") or d.get("alias")),
                         "%s. Aucune indexation tant que radarr, sonarr et samba ne le voient pas." % raison, 3, cle="invisible-" + d["id"])
            return
        self.oublier("invisible-" + d["id"])
        if en_cours:
            emp, motif, dossiers, a_rescanner = en_cours["empreinte"], en_cours["motif"], en_cours["kodi"], en_cours["rescans"]
            self.dire("%s : %s en cours, %d rescan(s) restant(s), %d dossier(s) pour Kodi à la fin" % (nom_court(d), motif, len(a_rescanner), len(dossiers)))
        else:
            try:
                titres = titres_arr(d, self.ms)
            except RuntimeError as ex:
                self.dire("%s : indexation reportée (%s)" % (nom_court(d), ex))
                return
            connus, absents = manquants(titres)
            if connus and absents > connus * self.reg["manquants_pct"] / 100.0 and absents >= self.reg["manquants_min"]:
                nouvelle = ("manquants-" + d["id"]) not in self.etat["notifie"]
                self.alerter("Disque %s : %d fichier(s) sur %d introuvables" % (d.get("nom") or d.get("alias"), absents, connus),
                             "Le disque est monté mais il manque %d %% des fichiers que Radarr et Sonarr connaissent : mauvais disque ou mauvais "
                             "montage ? ARRÊT : aucun rescan, aucune demande à Kodi." % (100 * absents // connus), 4, cle="manquants-" + d["id"])
                raise Arret("%d fichiers connus sur %d introuvables%s" % (absents, connus, "" if nouvelle else " (déjà signalé)"),
                            1 if nouvelle else 0)
            self.oublier("manquants-" + d["id"])
            emp = empreinte(d, self.ms)
            ancienne = e.get("empreinte")
            motif = "retour" if ancienne is not None else "ajout"
            changes = {k: v for k, v in emp.items() if not ancienne or (ancienne.get(k) or {}).get("sig") != v["sig"]}
            par_hote = {os.path.normpath(t["hote"]): t for t in titres}
            a_rescanner = [{"genre": t["genre"], "id": t["id"], "nom": os.path.basename(t["hote"])}
                           for t in (par_hote[os.path.normpath(v["hote"])] for v in changes.values() if os.path.normpath(v["hote"]) in par_hote)
                           if not vers_dcp(t)]                                                  # dcp-20270102
            en_file = dossiers_en_file(self.ms)
            partages = partages_samba()
            dossiers, sans_smb = [], 0
            for k, v in sorted(changes.items()):
                if os.path.normpath(v["expose"]) in en_file or os.path.normpath(v["hote"]) in en_file:
                    continue
                k_smb = chemin_kodi(v["expose"], self.ms, partages)
                if not k_smb:
                    sans_smb += 1
                    continue
                dossiers.append({"genre": v["genre"], "kodi": k_smb, "local": v["expose"].rstrip("/") + "/"})
            self.dire("%s : %s, %d dossier(s) nouveau(x) ou changé(s), %d rescan(s), %d dossier(s) pour Kodi%s"
                      % (nom_court(d), motif, len(changes), len(a_rescanner), len(dossiers),
                         ", %d sans partage Samba connu (pas de demande)" % sans_smb if sans_smb else ""))
        if not self.rescans(d, info, e, a_rescanner, {"empreinte": emp, "motif": motif, "kodi": dossiers}):
            return
        if dossiers:
            if not self.meme_montage(d, info):
                self.dire("%s : le montage a changé pendant l'indexation : arrêt, aucune demande à Kodi, tout reprendra" % nom_court(d))
                if self.appliquer:
                    e.pop("en_cours", None)
                    e["indexation"] = "en_attente"
                return
            for dem in demandes_kodi(d, motif, dossiers, self.t, self.reg):
                self.faire("demande de scan Kodi %s (%s, %d dossier(s)) -> %s" % (dem["id"], motif, len(dem["dossiers"]), SCANS),
                           lambda dem=dem: ecrire_atomique(os.path.join(SCANS, dem["id"] + ".json"), dem, 0o644))
        if self.appliquer:
            e.pop("en_cours", None)
            e["empreinte"], e["empreinte_le"] = emp, int(self.t)      # SEULEMENT ici : tout est fini
            e["indexation"] = "faite"

    def rescans(self, d, info, e, liste, travail):
        """RescanMovie / RescanSeries par identifiant, rescan_max par passage. Le montage est relu avant chaque commande : s'il a bougé,
        arrêt et tout est recalculé au passage suivant (faux). S'il en reste, le travail est gardé dans e["en_cours"] (faux : pas fini)."""
        liste = [t for t in liste if not vers_dcp(t)]                  # dcp-20270102 : aucun RescanMovie vers un dossier DCP/
        a_faire, reste = liste[:self.reg["rescan_max"]], liste[self.reg["rescan_max"]:]
        for t in a_faire:
            if not self.meme_montage(d, info):
                self.dire("%s : le montage a changé pendant l'indexation : arrêt, tout reprendra au passage suivant" % nom_court(d))
                if self.appliquer:
                    e.pop("en_cours", None)              # l'empreinte n'a PAS été enregistrée : tout sera recalculé, rien n'est perdu
                    e["indexation"] = "en_attente"
                return False
            corps = {"name": "RescanMovie", "movieId": t["id"]} if t["genre"] == "movie" else {"name": "RescanSeries", "seriesId": t["id"]}
            base, cle = (RADARR, "RADARR_API_KEY") if t["genre"] == "movie" else (SONARR, "SONARR_API_KEY")
            self.faire("%s %s %d (%s)" % ("Radarr" if t["genre"] == "movie" else "Sonarr", corps["name"], t["id"], t.get("nom", "")),
                       lambda base=base, corps=corps, cle=cle: http(base + "/command", corps, cle))
        if reste:
            self.dire("%s : %d rescan(s) restant(s), au passage suivant (rescan_max %d)" % (nom_court(d), len(reste), self.reg["rescan_max"]))
            if self.appliquer:
                e["en_cours"] = dict(travail, rescans=reste, montage_id=info["montage_id"], source=info["source"])
            return False
        return True

    # -------------------------------------------------------------------- disques inconnus
    def inconnus(self):
        box_vus = set()
        for v in self.vols:
            if v.get("chiffre") or not v["id"]:
                continue
            connu = None
            for d in self.registre.get("disques", []):
                if trouver_volume(d, [v]):
                    connu = d
                    break
            if connu:
                if connu.get("lieu") == "box":
                    box_vus.add(connu["id"])
                    self.alerter("Disque de la box branché sur la station", "%s : rien n'est fait (ni montage, ni écriture)." % nom_court(connu),
                                 3, cle="box-" + connu["id"])
                continue
            e = self.etat["disques"].setdefault(v["id"], {})
            occupe = " ; monté par la session (%s) : occupé, je n'y touche pas" % v["montage"] if v.get("montage") else ""
            entree = {"id": v["id"], "identifiants": {k: x for k, x in v["identifiants"].items() if x not in (None, [], "")},
                      "nom": v.get("nom"), "role": "a-classer", "lieu": "station", "etat": "present", "montage": None,
                      "systeme": v.get("systeme"), "transport": v.get("transport"), "taille_octets": v.get("taille_octets"),
                      "conteneurs": [], "seuils": {}, "arborescence": [], "arrivee": jour(self.t), "vu_le": jour(self.t)}
            self.registre.setdefault("disques", []).append(entree)
            self.registre_modifie = True
            self.dire("disque inconnu %s (%s, %s Go)%s : inscrit « à classer », rien monté ni écrit dessus"
                      % (nom_court(entree), v.get("systeme"), (v.get("taille_octets") or 0) // 10 ** 9, occupe))
            homonymes = [x for x in self.registre["disques"] if x is not entree and x.get("nom") and x.get("nom") == v.get("nom")]
            self.alerter("Nouveau disque branché : %s" % (v.get("nom") or "sans nom"),
                         "%s Go, %s, %s. Inscrit « à classer » ; rien n'est monté ni écrit. Pour l'examiner : disques-assistant.py --inventaire "
                         "--disque %s (lecture seule).%s" % ((v.get("taille_octets") or 0) // 10 ** 9, v.get("systeme"), v.get("transport") or "?",
                                                             (v["identifiants"].get("by_id") or [v["chemin"]])[0],
                                                             " Attention : même nom qu'un disque déjà connu, ce n'est PAS lui." if homonymes else ""),
                         3, cle="inconnu-" + v["id"])
            e.update(etat="a-classer", vu=int(self.t))
        for k in [k for k in self.etat["notifie"] if k.startswith("box-") and k[4:] not in box_vus]:
            self.oublier(k)                     # disque de la box débranché : un second branchement alertera de nouveau


# ------------------------------------------------------------------------------------------------ état, acquittement
def afficher_etat():
    etat = lire_json(ETAT, {}) or {}
    registre = D.lire()
    sortie = {"dernier_passage": etat.get("dernier_passage"), "disques": [], "quarantaines": sorted(
        os.path.basename(f)[len("quarantaine-"):] for f in glob.glob(os.path.join(ETAT_VEILLE, "quarantaine-*")) if ".levee-" not in f),
        "scans_kodi": resultats_kodi()}
    for k, e in sorted((etat.get("disques") or {}).items()):
        d = D.par_identifiant(registre, k) if not k.startswith("pool:") else None
        sortie["disques"].append({"disque": k if k.startswith("pool:") else D.masquer(k), "nom": (d or {}).get("nom"), "etat": e.get("etat"),
                                  "indexation": e.get("indexation"), "depuis": e.get("depuis"),
                                  "raisons": [] if e.get("etat") == "present" else e.get("raisons"),   # jamais de raison pour un disque sain
                                  "quarantaine_vitrine": e.get("quarantaine_vitrine"),
                                  "titres_suivis": len(e.get("empreinte") or {})})
    print(json.dumps(sortie, ensure_ascii=False, indent=1))
    return 0


def acquitter(cle, appliquer):
    if cle in CLES_VEILLE:
        print("refusé : « %s » est tenu par disques-veille : %s/scripts/disques-veille.py --acquitter %s --appliquer" % (cle, RACINE, cle))
        return 2
    registre = D.lire(strict=True)
    t, d = D.par_alias(registre, cle)
    if t != "disque":
        print("refusé : alias %r inconnu du registre" % cle)
        return 2
    try:
        r = releve()
    except RuntimeError as e:
        print("refusé : %s" % e)
        return 1
    info = evaluer(d, volumes(r), montages(r["findmnt"]), reglages())
    if info["etat"] != "present":
        print("refusé : %s n'est pas sain maintenant (%s)" % (nom_court(d), "; ".join(info["raisons"])))
        return 1
    f = os.path.join(ETAT_VEILLE, "quarantaine-" + cle)
    if not os.path.exists(f):
        print("pas de quarantaine")
        return 0
    if not appliquer:
        print("[simulation] la quarantaine serait levée")
        return 0
    os.replace(f, f + ".levee-" + time.strftime("%Y%m%d-%H%M%S"))
    print("quarantaine levée")
    return 0


def verifier_pose(fichier):
    """--verifier-pose (lecture seule) : le relevé reconnaît-il chaque pool tel que le registre l'attend ? 0 oui, 1 non."""
    if not os.path.exists(fichier):
        print("registre absent (%s) : rien à vérifier ; sans registre, un passage ne fait rien" % fichier)
        return 0
    try:
        registre = D.lire(fichier, strict=True)
        r = releve()
    except (D.Refus, RuntimeError) as e:
        print("REFUS : %s" % e)
        return 1
    vols, mts, reg = volumes(r), montages(r["findmnt"]), reglages()
    evalues = {d["id"]: evaluer(d, vols, mts, reg) for d in registre.get("disques", [])
               if d.get("lieu") == "station" and d.get("role") in ("bibliotheque-perso", "pool")}
    mal = pools_mal_reconnus(registre, evalues, mts)
    for d in registre.get("disques", []):
        if d["id"] in evalues:
            print("  %-12s %-40s %s" % (d.get("role"), nom_court(d), evalues[d["id"]]["etat"]))
    if mal:
        print("REFUS : pool mal reconnu, --appliquer serait refusé à la première pose : " + " ; ".join(mal))
        return 1
    print("pools reconnus tels que le registre les attend (%d)" % len(registre.get("pools", [])))
    return 0


def liberer(alias, appliquer, fichier=None):
    """--liberer ALIAS : retrait propre à la demande, DANS CET ORDRE ; la moindre erreur arrête tout et dit pourquoi. Jamais de démontage
    forcé ni paresseux. 1 quarantaine ; 2 attente de la fin d'une lecture (la box lit par smbd de media-samba, qui garde le fichier
    ouvert : on attend que plus aucun processus n'utilise le disque) ; 3 liaisons de vitrine retirées (umount simple) ; 4 plus rien ne
    l'utilise (fuser -m) et aucun autre espace de noms (conteneur sans propagation) ne le garde monté ; 5 « umount <point> » ;
    6 « tu peux débrancher ». Codes : 0 fait (ou simulé), 1 arrêt, 2 usage, 4 un passage est en cours."""
    def dire(x):
        print(("FAIT    " if appliquer else "[simulation] ") + x if x[:1] != "!" else x[1:], flush=True)
    def stop(raison):
        print("ARRÊT : %s. Rien de plus n'est fait : le disque reste en quarantaine, NE PAS le débrancher." % raison, flush=True)
        return 1
    try:
        registre = D.lire(fichier or D.FICHIER, strict=True)
    except D.Refus as e:
        return stop("registre illisible (%s)" % e)
    t, d = D.par_alias(registre, alias)
    if t != "disque" or d.get("lieu") != "station":
        print("refusé : alias %r inconnu du registre (ou disque de la box)" % alias)
        return 2
    if d.get("role") == "pool":
        print("refusé : %s est une branche du pool : un pool ne vit pas à moitié (D2) ; retrait d'une branche = situation 1E du plan" % nom_court(d))
        return 2
    reg = reglages()
    try:
        r = releve()
    except RuntimeError as e:
        return stop(str(e))
    info = evaluer(d, volumes(r), montages(r["findmnt"]), reg)
    point = d.get("montage")
    v = info["volume"]
    if info["etat"] in ("absent", "non-monte"):
        print("%s : déjà %s ; rien à démonter. Tu peux débrancher." % (nom_court(d), "absent" if info["etat"] == "absent" else "non monté"))
        return 0
    if info["etat"] == "montage-mort":
        return stop("montage mort (%s) : à voir à la main" % "; ".join(info["raisons"]))
    source = info["source"]
    cle = cle_quarantaine(d, registre)
    # 1. quarantaine
    f = os.path.join(ETAT_VEILLE, "quarantaine-" + cle)
    if os.path.exists(f):
        dire("!1. quarantaine-%s déjà posée" % cle)
    else:
        dire("1. quarantaine-%s : écritures de la pile suspendues (retrait demandé)" % cle)
        if appliquer:
            os.makedirs(ETAT_VEILLE, exist_ok=True)
            ecrire_atomique(f, "Quarantaine posée le %s : retrait demandé (disques-evenements --liberer)\nLever : %s\n"
                            % (time.strftime("%d/%m/%Y %H:%M"), ("%s/scripts/disques-veille.py --acquitter %s --appliquer" if cle in CLES_VEILLE else
                                                                "%s/scripts/disques-evenements.py --acquitter %s --appliquer") % (RACINE, cle)), 0o644)
    # 2. fin d'une lecture
    debut = maintenant()
    while True:
        u = utilisateurs(point)
        if u is None:
            return stop("fuser impossible sur %s" % point)
        if not u:
            dire("!2. aucune lecture en cours sur %s" % nom_court(d))
            break
        noms = ", ".join("%s (%d)" % (n, p) for p, n in u[:5])
        if not appliquer:
            dire("2. lecture ou accès en cours (%s) : j'attendrais sa fin (%d min au plus)" % (noms, reg["liberer_attente_s"] // 60))
            break
        if maintenant() - debut >= reg["liberer_attente_s"]:
            return stop("toujours utilisé après %d min (%s)" % (reg["liberer_attente_s"] // 60, noms))
        print("2. en cours d'utilisation (%s) : j'attends la fin de la lecture…" % noms, flush=True)
        dormir(reg["liberer_pas_s"])
    verrou = prendre_verrou() if appliquer else None
    if appliquer and verrou is None:
        return stop("un passage de disques-evenements est en cours : relancer dans une minute")
    try:
        # 3. liaisons de vitrine
        mts = montages(releve()["findmnt"])
        for l in liaisons(d):
            if not mts.get(l["point"]):
                dire("!3. %s : pas de liaison" % l["point"])
                continue
            dire("3. liaison %s retirée (umount simple)" % l["point"])
            if appliquer:
                code, _, err = monter(["umount", l["point"]])
                if code != 0:
                    return stop("liaison %s occupée (%s)" % (l["point"], (err or "").strip()[:80]))
        if appliquer and liaisons(d):
            ecrire_absent(d["alias"], d)
        # 4. plus rien ne l'utilise
        u = utilisateurs(point)
        if u is None:
            return stop("fuser impossible sur %s" % point)
        tenants = espaces_tenant(source)
        texte_t = ", ".join("%s (%d) sur %s" % (n, p, pt) for p, n, pt in tenants[:5])
        if appliquer:
            if u:
                return stop("encore utilisé par %s" % ", ".join("%s (%d)" % (n, p) for p, n in u[:5]))
            if tenants:
                return stop("encore monté dans un autre espace de noms : %s (conteneur monté sans propagation : à arrêter ou recréer "
                            "d'abord, sur accord)" % texte_t)
            dire("4. plus aucun processus n'utilise le disque, aucun conteneur ne le garde monté")
        else:
            # avant le retrait (simulé) des liaisons, les copies propagées dans les conteneurs sont normales : elles partiront avec elles
            dire("4. contrôle : plus aucun processus (fuser -m) ni aucun conteneur ne doit le tenir ; aujourd'hui : %s ; %s"
                 % ("utilisé par " + ", ".join("%s (%d)" % (n, p) for p, n in u[:5]) if u else "aucun processus",
                    "monté aussi dans " + texte_t if tenants else "aucun autre espace de noms"))
        # 5. démontage
        dire("5. umount %s (ni -l ni -f)" % point)
        if appliquer:
            code, _, err = demonter_disque(d, ["umount", point])
            if code != 0:
                return stop("umount %s refusé (%s)" % (point, (err or "").strip()[:120]))
            r2 = releve()
            if montages(r2["findmnt"]).get(point):
                return stop("%s toujours monté après umount" % point)
            etat = lire_json(ETAT, {}) or {}
            etat.setdefault("disques", {}).setdefault(d["id"], {})["libere_le"] = int(maintenant())
            ecrire_atomique(ETAT, etat)
    finally:
        if verrou:
            verrou.close()
    # 6.
    if appliquer:
        print("%s est démonté proprement (%s). Tu peux débrancher." % (nom_court(d), (v or {}).get("chemin") or source), flush=True)
    else:
        print("[simulation] rien n'a été fait ; avec --appliquer : « %s est démonté proprement. Tu peux débrancher. »" % nom_court(d), flush=True)
    return 0


# ------------------------------------------------------------------------------------------------ programme
def prendre_verrou():
    os.makedirs(ETAT_DIR, exist_ok=True)
    h = open(VERROU, "a+")
    try:
        fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        h.close()
        if e.errno in (errno.EAGAIN, errno.EACCES):
            return None
        raise
    return h


def main(a):
    connus = {"--simuler", "--appliquer", "--etat", "--evenement", "--acquitter", "--registre", "--liberer", "--verifier-pose"}
    options = [x for x in a if x.startswith("--")]
    if any(x not in connus for x in options) or ("--appliquer" in a and "--simuler" in a):
        print("usage : disques-evenements.py [--simuler | --appliquer [--evenement] | --etat | --acquitter ALIAS [--appliquer] | "
              "--liberer ALIAS [--appliquer] | --verifier-pose]", file=sys.stderr)
        return 2
    appliquer = "--appliquer" in a
    fichier = D.FICHIER
    if "--registre" in a:
        i = a.index("--registre")
        if i + 1 >= len(a):
            return 2
        fichier = a[i + 1]
    if "--etat" in a:
        return afficher_etat()
    if "--verifier-pose" in a:
        return verifier_pose(fichier)
    if "--liberer" in a:
        i = a.index("--liberer")
        if i + 1 >= len(a) or a[i + 1].startswith("--"):
            return 2
        return liberer(a[i + 1], appliquer, fichier)
    if "--acquitter" in a:
        i = a.index("--acquitter")
        if i + 1 >= len(a) or a[i + 1].startswith("--"):
            return 2
        return acquitter(a[i + 1], appliquer)
    if not appliquer:
        return Passage(False, "--evenement" in a).lancer(fichier)
    verrou = prendre_verrou()
    if verrou is None:
        open(RELANCE, "w").close()                         # le passage en cours repassera une fois à la fin (rafale d'événements)
        print("un passage est déjà en cours : il reprendra cet événement à sa fin")
        return 4
    try:
        code = 0
        for _ in range(3):
            if os.path.exists(RELANCE):
                os.unlink(RELANCE)
            code = Passage(True, "--evenement" in a).lancer(fichier)
            if not os.path.exists(RELANCE):
                break
        return code
    finally:
        verrou.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
