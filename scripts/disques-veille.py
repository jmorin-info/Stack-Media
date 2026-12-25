#!/usr/bin/env python3
"""disques-veille.py : veille des disques de données (Trident USB NTFS et pool WD) et garde « disques présents » (fiabilite-disques-20261223).

Pourquoi : le 20/12 à 17:17 le Trident a quitté le bus USB pendant 1 h 53 ; personne n'a été prévenu, des tâches auraient pu prendre un point de
montage vide pour une médiathèque vide. Ce script prévient tout de suite (urgent, même pendant les heures calmes), met le disque en quarantaine,
arrête les tâches d'écriture en cours sur ce disque et sert de garde (ExecCondition) à ces tâches.

Usage (rien n'est écrit ni envoyé sans --appliquer, sauf --garde qui ne fait que lire) :
  disques-veille.py --simuler                      évalue les deux disques, dit ce qui serait notifié et arrêté ; n'écrit rien, n'envoie rien
  disques-veille.py --appliquer                    une évaluation : état, alerte (une par incident), « revenu », arrêt des tâches d'écriture
  disques-veille.py --veiller                      résident (media-disques-veille.service) : réévalue à chaque changement de la table des
                                                   montages (poll de /proc/self/mountinfo), à chaque message noyau qui concerne un disque
                                                   (journalctl -k -f) et toutes les 5 min ; aucune boucle active
  disques-veille.py --garde trident|pool           garde des unités (ExecCondition) : code 0 = disque monté, bon périphérique, en écriture,
                                                   lisible, sans incident ni quarantaine ; code 1 = la tâche est sautée (pas un échec)
  disques-veille.py --releve [--appliquer]         relevé quotidien de l'espace libre et tendance (jours avant 300 Go libres et avant saturation)
  disques-veille.py --acquitter trident|pool [--appliquer]   lève la quarantaine (après le contrôle du système de fichiers par jmorin)
  disques-veille.py --essai-alerte [--appliquer]   UNE notification réelle « [essai] » par le chemin exact de l'alerte urgente
  disques-veille.py --etat                         état JSON (lecture seule)

Fichiers : /var/lib/media-disques/etat.json (état, incidents), quarantaine-<disque> (présent = écritures suspendues), releves.jsonl (relevés),
evenements.log (journal lisible). Codes : 0 fait ou disque sain, 1 garde refusée, 2 usage, 3 notification impossible (alerte retentée).
Retour arrière : scripts/fiabilite-disques-20261223.sh --retour (unités, fichiers d'ajustement 40-disques-20261223.conf, état).
"""
import datetime, glob, json, os, re, select, subprocess, sys, time

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
ETAT_DIR = os.environ.get("DISQUES_ETAT", "/var/lib/media-disques")
ETAT = ETAT_DIR + "/etat.json"
RELEVES = ETAT_DIR + "/releves.jsonl"
JOURNAL = ETAT_DIR + "/evenements.log"
FSTAB = os.environ.get("DISQUES_FSTAB", "/etc/fstab")
MOUNTINFO = os.environ.get("DISQUES_MOUNTINFO", "/proc/self/mountinfo")
DROPIN = "40-disques-20261223.conf"
UNITES_DIR = os.environ.get("DISQUES_UNITES", "/etc/systemd/system")
SEUIL_LIBRE_GO = 300          # F6 de l'audit : le rapatriement s'arrête à 300 Go de marge
try:                          # socle-20261224 (constat 5) : même seuil que les arrêts, lu dans config/seuils-espace.json
    sys.path.insert(0, os.path.join(PILE, "scripts"))
    import seuils_espace
    SEUIL_LIBRE_GO = int(seuils_espace.trident_arret_go())
except Exception:
    pass
INTERVALLE_S = 300            # réévaluation de fond du mode --veiller
ANTI_REPETITION_S = 1800      # au plus une alerte d'incident par disque toutes les 30 min (disque qui clignote)
SONDE_S = 15                  # délai maximal de la lecture témoin (un montage mort ne doit pas bloquer la garde)
CALME_EVENEMENT_S = 1800      # incident fait seulement d'erreurs noyau (disque resté monté) : clos sans message après 30 min sans nouvelle erreur
# Raisons « événement » (passées) : le reste décrit un état présent (absent, non monté, lecture seule…) et donne lieu à un message « revenu ».
EVENEMENTIELLES = ("reconnecté sous un autre nom", "erreurs d'entrée/sortie", "nouvelle(s) erreur(s) ext4")
sys.path.insert(0, os.path.join(PILE, "scripts"))

DISQUES = {
    "trident": {"nom": "Trident", "point": "/srv/media/trident", "fstype": "ntfs3", "temoin": "Films",
                "fstab": "/srv/media/trident", "dossiers_vides": ("Films", "Séries")},
    "pool": {"nom": "pool (disque WD)", "point": "/srv/media/library", "fstype": "fuse.mergerfs", "temoin": None,
             "branche": "/mnt/media/hdd-wd6t", "branche_fstype": "ext4", "fstab": "/mnt/media/hdd-wd6t"},
}
# Messages noyau qui concernent un disque (le reste du journal est ignoré : le port SATA neutralisé « ata5 » n'en fait pas partie).
MOTIF_NOYAU = re.compile(r"USB disconnect|device offline error|I/O error, dev (sd[a-z]+)|Buffer I/O error on dev (sd[a-z]+)|ntfs3\(|"
                         r"EXT4-fs (error|warning) \(device (sd[a-z]+)|[Rr]emounting filesystem read-only|uas_eh_|reset SuperSpeed|"
                         r"Attached SCSI disk|critical medium error|Synchronize Cache.*failed|blk_update_request")


# ------------------------------------------------------------------------------------------------ petites aides
def maintenant():
    return time.time()


def boot_id():
    try:
        return open("/proc/sys/kernel/random/boot_id").read().strip()
    except OSError:
        return ""


def evenementielle(r):
    return any(x in r for x in EVENEMENTIELLES)


def hfr(t=None):
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(t or maintenant()))


def lire_json(f, defaut=None):
    try:
        with open(f, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return defaut


def ecrire_atomique(f, texte):
    os.makedirs(os.path.dirname(f), exist_ok=True)
    tmp = "%s.%d.tmp" % (f, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(texte)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, f)


def noter(ligne, appliquer=True):
    print(ligne, flush=True)
    if appliquer:
        try:
            os.makedirs(ETAT_DIR, exist_ok=True)
            with open(JOURNAL, "a", encoding="utf-8") as fh:
                fh.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), ligne))
        except OSError:
            pass


def montages(mountinfo=None):
    """{point de montage: (source, fstype, options DU SYSTÈME DE FICHIERS)} d'après /proc/self/mountinfo (le dernier montage d'un point l'emporte).
    Seules les options de super-bloc (après « - ») disent si le disque est vraiment en lecture seule : les options propres au montage
    (6e champ) valent « ro » dans tout bac à sable systemd (ProtectSystem=strict), ce qui a causé la fausse alerte du 23/12 à 20:34."""
    res = {}
    try:
        with open(mountinfo or MOUNTINFO, encoding="utf-8", errors="replace") as fh:
            for l in fh:
                gauche, _, droite = l.partition(" - ")
                g, d = gauche.split(), droite.split()
                if len(g) < 6 or len(d) < 3:
                    continue
                point = g[4].replace("\\040", " ")
                res[point] = (d[1], d[0], set(d[2].split(",")))
    except OSError:
        pass
    return res


def uuid_fstab(point, fstab=None):
    try:
        with open(fstab or FSTAB, encoding="utf-8") as fh:
            for l in fh:
                c = l.split()
                if len(c) >= 2 and not c[0].startswith("#") and c[1] == point:
                    m = re.match(r"(?:UUID=|/dev/disk/by-uuid/)(\S+)", c[0])
                    return m.group(1) if m else None
    except OSError:
        pass
    return None


def peripherique_attendu(point):
    """Chemin réel du périphérique de l'UUID de fstab (/dev/sdd2), ou None si le disque n'est pas branché."""
    u = uuid_fstab(point)
    if not u:
        return None
    p = "/dev/disk/by-uuid/" + u
    return os.path.realpath(p) if os.path.exists(p) else None


def port_usb(dev):
    """Port USB du disque (« 6-1 ») d'après sysfs, None si ce n'est pas un disque USB."""
    if not dev:
        return None
    base = re.sub(r"\d+$", "", os.path.basename(dev))
    m = re.search(r"/usb\d+/(\d+-[\d.]+)/", os.path.realpath("/sys/block/" + base))
    return m.group(1) if m else None


def etat_ntfs(dev):
    """'clean' ou 'dirty' : état RÉEL du volume vu par ntfs3 depuis le montage (erreurs détectées), lu sans démonter ; None si illisible.
    /proc/fs/ntfs3/<dev>/volinfo : ..., puis « clean|dirty » (état réel), puis « clean|dirty » (drapeau du volume, toujours posé en écriture)."""
    try:
        l = open("/proc/fs/ntfs3/%s/volinfo" % os.path.basename(dev), encoding="utf-8").read().split()
        etats = [x for x in l if x in ("clean", "dirty")]
        return etats[0] if etats else None
    except (OSError, TypeError):
        return None


def erreurs_ext4(dev):
    try:
        return int(open("/sys/fs/ext4/%s/errors_count" % os.path.basename(dev)).read().strip())
    except (OSError, ValueError, TypeError):
        return None


def sonde(chemin, temoin=None):
    """Lecture témoin dans un processus fils, bornée à SONDE_S secondes (un montage USB mort peut bloquer) : (ok, détail).
    temoin : sous-dossier qui doit exister et contenir au moins une entrée ; sinon statvfs du point de montage."""
    code = ("import os,sys\np=sys.argv[1]\nt=sys.argv[2] if len(sys.argv)>2 else ''\n"
            "if t:\n it=os.scandir(os.path.join(p,t)); next(it); print('ok')\nelse:\n s=os.statvfs(p); print('ok' if s.f_blocks else 'vide')\n")
    try:
        pr = subprocess.Popen([sys.executable, "-I", "-c", code, chemin] + ([temoin] if temoin else []),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    except OSError as e:
        return False, "sonde impossible (%s)" % type(e).__name__
    fin = time.time() + SONDE_S
    while pr.poll() is None and time.time() < fin:
        time.sleep(0.05)
    if pr.poll() is None:
        try:
            pr.kill()
        except OSError:
            pass
        return False, "lecture bloquée plus de %d s" % SONDE_S     # on n'attend pas un processus bloqué dans le noyau
    out, err = pr.communicate()
    if pr.returncode == 0 and out.strip() == "ok":
        return True, "lisible"
    if "StopIteration" in err:
        return False, "dossier témoin vide"
    m = re.findall(r"(\w+Error): (.*)", err)
    return False, ("lecture impossible : %s" % m[-1][0]) if m else "lecture impossible"


# ------------------------------------------------------------------------------------------------ évaluation
def evaluer(cle, mi=None, avec_sonde=True):
    """État présent d'un disque : {"ok": bool, "raisons": [...], "source": "/dev/sdd2", "port": "6-1"}. Lecture seule."""
    d = DISQUES[cle]
    mi = mi if mi is not None else montages()
    raisons, info = [], {}
    if cle == "trident":
        attendu = peripherique_attendu(d["fstab"])
        m = mi.get(d["point"])
        info["source"] = m[0] if m else attendu
        info["port"] = port_usb(info["source"])
        if not attendu:
            raisons.append("disque absent (débranché ou hors tension)")
        if not m or m[1] != d["fstype"]:
            raisons.append("non monté")
        else:
            if attendu and os.path.realpath(m[0]) != attendu:
                raisons.append("montage mort (monté depuis %s, le disque est maintenant %s)" % (m[0], attendu))
            if "ro" in m[2]:
                raisons.append("repassé en lecture seule")
            if etat_ntfs(m[0]) == "dirty":
                raisons.append("erreurs NTFS détectées par le pilote")
            if avec_sonde and not raisons:
                ok, det = sonde(d["point"], d["temoin"])
                if not ok and avec_sonde == "deux":          # disque très occupé : une seconde lecture avant de conclure
                    time.sleep(5)
                    ok, det = sonde(d["point"], d["temoin"])
                if not ok:
                    raisons.append(det)
    else:
        b = mi.get(d["branche"])
        info["source"] = b[0] if b else peripherique_attendu(d["fstab"])
        info["port"] = None
        if not peripherique_attendu(d["fstab"]):
            raisons.append("disque WD absent")
        if not b or b[1] != d["branche_fstype"]:
            raisons.append("disque WD non monté")
        elif "ro" in b[2]:
            raisons.append("disque WD repassé en lecture seule")
        else:
            n = erreurs_ext4(b[0])
            info["erreurs_ext4"] = n
        m = mi.get(d["point"])
        if not m or m[1] != d["fstype"]:
            raisons.append("pool (mergerfs) non monté")
        elif avec_sonde and not raisons:
            ok, det = sonde(d["point"])
            if not ok and avec_sonde == "deux":
                time.sleep(5)
                ok, det = sonde(d["point"])
            if not ok:
                raisons.append("pool : " + det)
    info["ok"], info["raisons"] = not raisons, raisons
    return info


def erreurs_noyau(cle, info, depuis):
    """Messages noyau d'erreur concernant ce disque depuis `depuis` (epoch) : liste de lignes courtes. Lecture du journal (journalctl -k)."""
    try:
        out = subprocess.run(["journalctl", "-k", "--no-pager", "-q", "-o", "short-iso", "--since", "@%d" % int(depuis)],
                             capture_output=True, text=True, timeout=30).stdout
    except Exception:
        return []
    return [l for l in out.splitlines() if concerne(cle, l, info) and est_erreur(l)]


def concerne(cle, ligne, info):
    if not MOTIF_NOYAU.search(ligne):
        return False
    dev = os.path.basename(re.sub(r"\d+$", "", info.get("source") or "")) if info.get("source") else ""
    if cle == "trident":
        port = info.get("port")
        return bool("ntfs3(" in ligne or (dev and re.search(r"\b%s\d*\b|\[%s\]" % (dev, dev), ligne)) or
                    (port and re.search(r"usb %s:" % re.escape(port), ligne)))
    return bool("EXT4-fs" in ligne and dev and dev in ligne) or bool(dev and re.search(r"\b%s\d*\b|\[%s\]" % (dev, dev), ligne))


def est_erreur(ligne):
    return bool(re.search(r"USB disconnect|offline|I/O error|failed|error|read-only|uas_eh_|reset", ligne, re.I)) and "Attached SCSI disk" not in ligne


# ------------------------------------------------------------------------------------------------ unités gardées
def unites_gardees(cle):
    """Unités qui portent le fichier d'ajustement 40-disques-20261223.conf pour ce disque (garde --garde <cle>)."""
    res = []
    for f in sorted(glob.glob(os.path.join(UNITES_DIR, "*.service.d", DROPIN))):
        try:
            t = open(f, encoding="utf-8").read()
        except OSError:
            continue
        if re.search(r"--garde(?:\s+[a-z]+)*?\s+%s\b" % cle, t) or (cle == "trident" and "ConditionPathIsMountPoint=/srv/media/trident" in t):
            res.append(os.path.basename(os.path.dirname(f))[:-2])
    return res


def arreter_ecritures(cle, appliquer):
    """Arrête (systemctl stop --no-block) les unités gardées de ce disque qui tournent en ce moment. Les autres (résidentes non gardées,
    opérations lancées à la main) ne sont jamais touchées."""
    actives = []
    for u in unites_gardees(cle):
        try:
            st = subprocess.run(["systemctl", "is-active", u], capture_output=True, text=True, timeout=10).stdout.strip()
        except Exception:
            st = "?"
        if st in ("active", "activating", "reloading"):
            actives.append(u)
    for u in actives:
        noter("%s : arrêt de %s (écriture sur un disque en incident)" % (cle, u), appliquer)
        if appliquer:
            subprocess.run(["systemctl", "stop", "--no-block", u], capture_output=True, timeout=20)
    return actives


# ------------------------------------------------------------------------------------------------ notifications
def notifier(titre, texte, cle, revenu=False, appliquer=True):
    """Notification par la fonction commune (lib_commun.ntfy). Alerte : priorité 5, catégorie problème, sujet habituel même pendant les
    heures calmes (nuit_calme.sujet(urgent=True) = None). « Revenu » : catégorie réparé, même clé (remplace l'alerte si < 30 min)."""
    if not appliquer:
        print("[simulation] notification %s : %s | %s" % ("revenu" if revenu else "URGENTE", titre, texte.replace("\n", " / ")))
        return True
    try:
        import lib_commun as lc, nuit_calme
    except Exception as e:
        noter("notification impossible : bibliothèque commune illisible (%s)" % type(e).__name__)
        return False
    sujet = nuit_calme.sujet(urgent=True)
    if revenu:
        return lc.ntfy(titre, texte, priorite=3, categorie="repare", topic=sujet, regrouper=False)   # pas de clé : l'alerte reste visible
    return lc.ntfy(titre, texte, priorite=5, categorie="probleme", topic=sujet, regrouper=False)


def texte_alerte(cle, info, erreurs):
    d = DISQUES[cle]
    l = ["%s le %s." % ("; ".join(info["raisons"]) if info["raisons"] else "erreurs noyau", hfr())]
    if erreurs:
        l.append("Noyau : %s" % re.sub(r"^\S+ \S+ kernel: ", "", erreurs[-1])[:160])
    l.append("Fait : écritures de la pile sur ce disque suspendues (quarantaine) ; tâches en cours arrêtées.")
    if cle == "trident":
        l.append("À faire : ne pas débrancher à chaud ; contrôle du volume avant toute reprise (plan/FIABILITE-DISQUES-20261223.md, § Retour de jmorin).")
    else:
        l.append("À faire : la pile ne démarre pas sans le pool ; voir plan/FIABILITE-DISQUES-20261223.md.")
    return "\n".join(l)


# ------------------------------------------------------------------------------------------------ une passe
def passe(appliquer, evenements=None):
    etat = lire_json(ETAT, {}) or {}
    t = maintenant()
    mi = montages()
    code = 0
    for cle, d in DISQUES.items():
        e = etat.setdefault(cle, {"etat": "ok", "depuis": t})
        info = evaluer(cle, mi, avec_sonde="deux")
        info["port"] = info.get("port") or e.get("port")      # disque parti : sysfs ne donne plus le port, on garde le dernier connu
        depuis = max(e.get("derniere_lecture_noyau", t - 600), t - 86400)
        err = [l for l in (evenements or []) if concerne(cle, l, info) and est_erreur(l)] or erreurs_noyau(cle, info, depuis)
        if cle == "pool" and info.get("erreurs_ext4") is not None:
            base = e.get("erreurs_ext4_base")
            if base is None:
                e["erreurs_ext4_base"] = info["erreurs_ext4"]
            elif info["erreurs_ext4"] > base:
                info["raisons"].append("%d nouvelle(s) erreur(s) ext4 sur le disque WD" % (info["erreurs_ext4"] - base))
                info["ok"] = False
        # changement de nom du périphérique alors que le disque est monté : reconnexion (cas du 20/12 : sda -> sdd)
        ancien = e.get("source") if e.get("boot") == boot_id() else None     # un redémarrage renomme les disques sans incident
        if info.get("source") and ancien and info["source"] != ancien and cle == "trident":
            info["raisons"].append("reconnecté sous un autre nom (%s -> %s)" % (os.path.basename(ancien), os.path.basename(info["source"])))
            info["ok"] = False
        if err and info["ok"]:
            info["raisons"].append("erreurs d'entrée/sortie ou NTFS dans le journal noyau")
            info["ok"] = False
        e["derniere_lecture_noyau"] = t
        quarantaine = os.path.exists(os.path.join(ETAT_DIR, "quarantaine-" + cle))
        print("%-8s %s%s%s" % (d["nom"], "sain" if info["ok"] else "INCIDENT : " + "; ".join(info["raisons"]),
                                " (quarantaine : écritures suspendues)" if quarantaine else "", " [%s]" % info.get("source") if info.get("source") else ""))
        if not info["ok"]:
            nouveau = e.get("etat") != "incident"
            if nouveau:
                e.update({"etat": "incident", "depuis": t, "raisons": info["raisons"], "alerte_envoyee": False})
                noter("%s : INCIDENT %s" % (cle, "; ".join(info["raisons"])), appliquer)
                if appliquer:
                    ecrire_atomique(os.path.join(ETAT_DIR, "quarantaine-" + cle),
                                    "Quarantaine posée le %s : %s\nLever : %s/scripts/disques-veille.py --acquitter %s --appliquer\n"
                                    % (hfr(t), "; ".join(info["raisons"]), PILE, cle))
                    e.setdefault("incidents", []).append({"debut": t, "raisons": info["raisons"]})
                    e["incidents"] = e["incidents"][-20:]
            else:
                e["raisons"] = sorted(set(e.get("raisons", [])) | set(info["raisons"]))
            arreter_ecritures(cle, appliquer)
            if not e.get("alerte_envoyee"):
                trop_tot = t - e.get("derniere_alerte", 0) < ANTI_REPETITION_S
                if trop_tot:
                    noter("%s : alerte retenue (une alerte déjà envoyée il y a moins de 30 min)" % cle, appliquer)
                    e["alerte_envoyee"] = True
                elif notifier("Disque %s : %s" % (d["nom"], info["raisons"][0]), texte_alerte(cle, info, err), cle, appliquer=appliquer):
                    e["alerte_envoyee"], e["derniere_alerte"] = True, t
                    noter("%s : alerte urgente envoyée" % cle, appliquer)
                else:
                    noter("%s : ALERTE NON ENVOYÉE (ntfy injoignable) : nouvel essai à la prochaine passe" % cle, appliquer)
                    code = 3
        elif e.get("etat") == "incident" and all(evenementielle(r) for r in e.get("raisons", [])):
            if t - e.get("depuis", t) >= CALME_EVENEMENT_S:      # erreurs passées, disque resté monté et lisible : clos sans message
                noter("%s : plus d'erreur noyau depuis 30 min, incident clos (quarantaine maintenue)" % cle, appliquer)
                if e.get("incidents"):
                    e["incidents"][-1]["fin"] = t
                e.update({"etat": "ok", "depuis": t, "raisons": [], "alerte_envoyee": False})
        else:
            if e.get("etat") == "incident":
                duree = int((t - e.get("depuis", t)) / 60)
                txt = ("%s de nouveau monté et lisible le %s (incident de %d min : %s).\nLes écritures de la pile restent suspendues jusqu'au contrôle "
                       "du volume puis : disques-veille.py --acquitter %s --appliquer" % (d["nom"], hfr(t), duree, "; ".join(e.get("raisons", [])), cle))
                if notifier("Disque %s revenu" % d["nom"], txt, cle, revenu=True, appliquer=appliquer):
                    noter("%s : revenu (incident de %d min), quarantaine maintenue" % (cle, duree), appliquer)
                    if e.get("incidents"):
                        e["incidents"][-1]["fin"] = t
                    e.update({"etat": "ok", "depuis": t, "raisons": [], "alerte_envoyee": False})
                else:
                    code = 3
        e["source"], e["boot"] = info.get("source") or e.get("source"), boot_id()
        if info.get("port"):
            e["port"] = info["port"]
        e["vu"] = t
    if appliquer:
        ecrire_atomique(ETAT, json.dumps(etat, ensure_ascii=False, indent=1) + "\n")
    return code


# ------------------------------------------------------------------------------------------------ garde (ExecCondition)
def _sortie_garde():
    """environnement-20261225 : sortie standard comme avant (dv-cm.py et arte_lib.py lisent la raison sur la sortie standard), sauf quand elle
    est écartée (/dev/null : StandardOutput=null de 60-journal-erreurs-socle-20261224.conf) : alors la sortie d'erreur, gardée au journal."""
    try:
        st, nul = os.fstat(1), os.stat(os.devnull)
        if (st.st_dev, st.st_ino, st.st_rdev) == (nul.st_dev, nul.st_ino, nul.st_rdev):
            return sys.stderr
    except OSError:
        return sys.stderr
    return sys.stdout


def garde(cle):
    """Code 0 si le disque peut recevoir des écritures de la pile, 1 sinon (la tâche est sautée, pas en échec : pas d'alerte d'échec).
    Lecture seule. Le préfixe <5> rend la raison visible malgré LogLevelMax=notice des unités media-*.
    environnement-20261225 : sur la sortie d'erreur quand la sortie standard est écartée (_sortie_garde)."""
    if cle not in DISQUES:
        print("<3>garde : disque inconnu %r" % cle, file=_sortie_garde())
        return 2
    if os.path.exists(os.path.join(ETAT_DIR, "quarantaine-" + cle)):
        print("<5>garde %s : quarantaine (incident non acquitté) : tâche sautée" % cle, file=_sortie_garde())
        return 1
    e = (lire_json(ETAT, {}) or {}).get(cle, {})
    if e.get("etat") == "incident":
        print("<5>garde %s : incident en cours (%s) : tâche sautée" % (cle, "; ".join(e.get("raisons", []))), file=_sortie_garde())
        return 1
    info = evaluer(cle)
    if not info["ok"]:
        print("<5>garde %s : %s : tâche sautée" % (cle, "; ".join(info["raisons"])), file=_sortie_garde())
        return 1
    return 0


# ------------------------------------------------------------------------------------------------ relevé quotidien
def tendance(points, seuil_go=SEUIL_LIBRE_GO):
    """points : [(epoch, octets libres)] -> (Go par jour (négatif = l'espace libre baisse), jours avant `seuil_go` libres, jours avant 0) ;
    None quand ce n'est pas calculable (moins de 3 relevés sur au moins 2 jours) ou quand l'espace libre ne baisse pas."""
    pts = [(t, f) for t, f in points if f is not None][-14:]
    if len(pts) < 3 or pts[-1][0] - pts[0][0] < 2 * 86400:
        return None
    n = len(pts)
    mx = sum(t for t, _ in pts) / n
    my = sum(f for _, f in pts) / n
    den = sum((t - mx) ** 2 for t, _ in pts)
    if not den:
        return None
    pente = sum((t - mx) * (f - my) for t, f in pts) / den * 86400 / 1e9     # Go par jour
    libre = pts[-1][1] / 1e9
    if pente >= -0.5:
        return (round(pente, 1), None, None)
    return (round(pente, 1), max(0, int((libre - seuil_go) / -pente)), max(0, int(libre / -pente)))


def releve(appliquer):
    mi = montages()
    l = {"quand": int(maintenant()), "date": time.strftime("%Y-%m-%d")}
    for cle, d in DISQUES.items():
        info = evaluer(cle, mi, avec_sonde=False)
        try:
            if not info["ok"]:
                raise OSError
            s = os.statvfs(d["point"])
            l[cle] = {"libre": s.f_bavail * s.f_frsize, "total": s.f_blocks * s.f_frsize}
        except OSError:
            l[cle] = None
    hist = lire_releves()
    deja = any(h.get("date") == l["date"] for h in hist)
    res = {}
    for cle in DISQUES:
        pts = [(h["quand"], (h.get(cle) or {}).get("libre")) for h in hist if h.get("date") != l["date"]] + [(l["quand"], (l.get(cle) or {}).get("libre"))]
        res[cle] = tendance(pts)
        x = l.get(cle)
        print("%-8s %s ; tendance %s" % (cle, ("%d Go libres sur %d" % (x["libre"] / 1e9, x["total"] / 1e9)) if x else "absent",
                                       "non calculable (moins de 3 relevés sur 2 jours)" if res[cle] is None else
                                       ("%+.1f Go/j, %s jours avant %d Go libres, %s jours avant saturation" % (res[cle][0], res[cle][1], SEUIL_LIBRE_GO, res[cle][2])
                                        if res[cle][1] is not None else "%+.1f Go/j (l'espace libre ne baisse pas)" % res[cle][0])))
    l["tendance"] = res
    if appliquer:
        if deja:
            hist = [h for h in hist if h.get("date") != l["date"]]
        hist.append(l)
        ecrire_atomique(RELEVES, "".join(json.dumps(h, ensure_ascii=False) + "\n" for h in hist[-400:]))
        print("relevé enregistré (%s)" % RELEVES)
    return 0


def lire_releves():
    res = []
    try:
        for x in open(RELEVES, encoding="utf-8"):
            try:
                res.append(json.loads(x))
            except ValueError:
                pass
    except OSError:
        pass
    return res


# ------------------------------------------------------------------------------------------------ résident
def veiller():
    """Réévalue sur événement : poll de /proc/self/mountinfo (le noyau signale tout changement de la table des montages par POLLPRI),
    lignes du journal noyau (journalctl -k -f) qui concernent un disque, et toutes les INTERVALLE_S secondes. Aucune boucle active."""
    noter("veille démarrée (événements : table des montages, journal noyau ; réévaluation toutes les %d s)" % INTERVALLE_S)
    passe(True)
    mi = open(MOUNTINFO, "rb")
    mi.read()
    points = {DISQUES["trident"]["point"], DISQUES["pool"]["point"], DISQUES["pool"]["branche"]}
    instantane = lambda: {k: v[:2] for k, v in montages().items() if k in points}
    vu = instantane()
    jk = subprocess.Popen(["journalctl", "-k", "-f", "-n", "0", "-q", "-o", "short-iso"], stdout=subprocess.PIPE, text=True, bufsize=1)
    p = select.poll()
    p.register(mi, select.POLLPRI | select.POLLERR)
    p.register(jk.stdout, select.POLLIN)
    derniere, lignes = time.time(), []
    while True:
        attente = INTERVALLE_S * 1000 if not lignes else 3000      # 3 s pour regrouper une rafale de messages noyau
        evts = p.poll(attente)
        declenche = False
        for fd, ev in evts:
            if fd == mi.fileno():
                mi.seek(0)
                mi.read()
                n = instantane()                 # les conteneurs montent sans cesse : seuls nos points de montage comptent
                if n != vu:
                    vu, declenche = n, True
            elif fd == jk.stdout.fileno():
                l = jk.stdout.readline()
                if not l:
                    noter("journalctl -k -f s'est arrêté : relance du service par systemd")
                    return 1
                if MOTIF_NOYAU.search(l):
                    lignes.append(l.strip())
        if (not evts and lignes) or declenche or time.time() - derniere >= INTERVALLE_S:
            if declenche or lignes:
                noter("événement : %s" % ("table des montages" if declenche else lignes[-1][:160]))
            time.sleep(1 if declenche else 0)
            passe(True, lignes)
            lignes, derniere = [], time.time()


# ------------------------------------------------------------------------------------------------ programme
def main(a):
    appliquer = "--appliquer" in a
    if "--garde" in a:
        # socle-20261224 (constat 14) : « --garde trident pool » = un seul lancement pour les deux disques (avant : deux ExecCondition) ;
        # chaque disque est contrôlé dans l'ordre, le premier refus fait sauter la tâche (même code et même message qu'avant)
        i = a.index("--garde")
        cles = []
        for x in a[i + 1:]:
            if x.startswith("--"):
                break
            cles.append(x)
        for c in cles or [""]:
            r = garde(c)
            if r:
                return r
        return 0
    if "--etat" in a:
        print(json.dumps({"etat": lire_json(ETAT, {}), "quarantaines": sorted(os.path.basename(f)[12:] for f in glob.glob(ETAT_DIR + "/quarantaine-*")),
                          "unites_gardees": {c: unites_gardees(c) for c in DISQUES}}, ensure_ascii=False, indent=1))
        return 0
    if "--releve" in a:
        return releve(appliquer)
    if "--acquitter" in a:
        i = a.index("--acquitter")
        cle = a[i + 1] if i + 1 < len(a) else ""
        if cle not in DISQUES:
            print("usage : --acquitter trident|pool [--appliquer]", file=_sortie_garde())
            return 2
        info = evaluer(cle)
        if not info["ok"]:
            print("refusé : %s n'est pas sain maintenant (%s)" % (DISQUES[cle]["nom"], "; ".join(info["raisons"])))
            return 1
        f = os.path.join(ETAT_DIR, "quarantaine-" + cle)
        print(("quarantaine levée" if appliquer else "[simulation] la quarantaine serait levée") if os.path.exists(f) else "pas de quarantaine")
        if appliquer and os.path.exists(f):
            os.replace(f, f + ".levee-" + time.strftime("%Y%m%d-%H%M%S"))
            etat = lire_json(ETAT, {}) or {}
            etat.setdefault(cle, {}).update({"etat": "ok", "raisons": [], "alerte_envoyee": False, "acquitte": maintenant()})
            ecrire_atomique(ETAT, json.dumps(etat, ensure_ascii=False, indent=1) + "\n")
            noter("%s : quarantaine levée par --acquitter" % cle)
        return 0
    if "--essai-alerte" in a:
        ok = notifier("[essai] Disque Trident : alerte urgente", "[essai] Notification d'essai de la veille des disques (aucun incident réel). "
                      "Les vraies alertes arrivent ainsi, même entre 23:00 et 07:30.", "essai", appliquer=appliquer)
        print("essai envoyé" if ok and appliquer else ("[simulation] rien envoyé" if not appliquer else "ÉCHEC de l'envoi"))
        return 0 if ok else 3
    if "--veiller" in a:
        return veiller()
    if "--simuler" in a or appliquer:
        return passe(appliquer)
    print(__doc__.split("\n\n")[1], file=_sortie_garde())
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
