#!/usr/bin/env python3
"""mobile-worker.py : file d'attente des « versions mobiles » (pwa-20261222, lot 4 ; unité media-mobile-worker.service).

Rôle : un seul travail à la fois. Prend les tickets déposés par media-demandes (config/demandes/data/mobile/file/<id>.json), lance la conversion
dans un conteneur jetable (image media-dovi:1 : ffmpeg en CPU seulement, `docker run --cpus 8` = quota 800 %, `nice -n 15` ; AUCUN GPU : pas de
/dev/dri, pas de VAAPI, pas de ROCm), publie la progression dans config/demandes/data/mobile/etat/<id>.json (lue par la PWA), notifie ntfy
« Version mobile prête » (lib_commun.ntfy, sans émoji) et entretient le dossier de sortie :
  - sortie : /srv/media/mobile/<id>.mp4 ; purge automatique après 7 jours ; quota 100 Go (les plus anciennes d'abord) ;
  - file longue (3 travaux ou plus en attente) : les travaux attendent la nuit (23:00 - 07:00) ; sinon ils démarrent tout de suite ;
  - jamais d'écriture dans la bibliothèque, sur le Trident ni dans Kodi : la source est montée en lecture seule.
Modes : --servir (service), --une-passe (une itération : entretien + démarrage éventuel), --etat (liste, lecture seule)."""
import json, os, re, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

PILE = lc.RACINE
DATA = PILE + "/config/demandes/data/mobile"
SORTIE = os.environ.get("MOBILE_SORTIE", "/srv/media/mobile")
FILE, ETAT = DATA + "/file", DATA + "/etat"
QUOTA = int(os.environ.get("MOBILE_QUOTA_GO", "100")) * 10 ** 9
VIE_S = 7 * 86400
FILE_LONGUE = 3
NUIT = (23, 7)
IMAGE = "media-dovi:1"
UID_GID = "985:966"
CPUS = os.environ.get("MOBILE_CPUS", "8")
PUBLIC = lc.PWA_PUBLIC


def log(m):
    print(time.strftime("%Y-%m-%d %H:%M:%S ") + m, flush=True)


def lire(p):
    try:
        return json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return None


def ecrire(ident, **kw):
    p = "%s/%s.json" % (ETAT, ident)
    d = lire(p) or {}
    d.update(kw)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.chown(tmp, 985, 966)
    os.replace(tmp, p)


def tickets():
    out = []
    try:
        for f in os.listdir(FILE):
            m = re.fullmatch(r"([0-9a-f]{32})\.json", f)
            if m:
                t = lire(os.path.join(FILE, f))
                if t and t.get("id") == m.group(1):
                    out.append(t)
    except OSError:
        pass
    return sorted(out, key=lambda t: t.get("cree", 0))


def etat_de(ident):
    return lire("%s/%s.json" % (ETAT, ident)) or {}


def taille_dossier():
    n = 0
    try:
        for f in os.listdir(SORTIE):
            if f.endswith(".mp4"):
                n += os.path.getsize(os.path.join(SORTIE, f))
    except OSError:
        pass
    return n


def supprimer_sortie(ident):
    for suf in (".mp4", ".mp4.part"):
        try:
            os.unlink("%s/%s%s" % (SORTIE, ident, suf))
        except OSError:
            pass


def entretien():
    """Purge à 7 jours, quota, orphelins. Ne touche que /srv/media/mobile et les tickets/états du chantier."""
    maintenant = time.time()
    os.makedirs(SORTIE, exist_ok=True)
    connus = set()
    try:
        etats = [f[:-5] for f in os.listdir(ETAT) if re.fullmatch(r"[0-9a-f]{32}\.json", f)]
    except OSError:
        etats = []
    for ident in etats:
        e = etat_de(ident)
        connus.add(ident)
        if e.get("etat") in ("pret", "expire", "echec", "annule"):
            fin = e.get("fin") or e.get("cree") or 0
            if e.get("etat") == "pret" and maintenant - fin > VIE_S:
                supprimer_sortie(ident)
                ecrire(ident, etat="expire", message="Version supprimée au bout de 7 jours.")
                log("purge 7 jours : %s" % ident)
            elif e.get("etat") != "pret" and maintenant - fin > 2 * 86400:
                for d in (ETAT, FILE):
                    for suf in (".json", ".annule"):
                        try:
                            os.unlink("%s/%s%s" % (d, ident, suf))
                        except OSError:
                            pass
            elif e.get("etat") == "expire" and maintenant - fin > VIE_S + 2 * 86400:
                for d in (ETAT, FILE):
                    try:
                        os.unlink("%s/%s.json" % (d, ident))
                    except OSError:
                        pass
    # suppression demandée depuis la PWA (marqueur <id>.supprimer déposé par media-demandes)
    for ident in etats:
        m = "%s/%s.supprimer" % (FILE, ident)
        if os.path.exists(m):
            supprimer_sortie(ident)
            if etat_de(ident).get("etat") in ("pret", "echec"):
                ecrire(ident, etat="expire", fin=int(time.time()), message="Version supprimée à ta demande.")
            try:
                os.unlink(m)
            except OSError:
                pass
    # fichiers sans état (état effacé, essai interrompu) : supprimés après 1 h
    try:
        for f in os.listdir(SORTIE):
            m = re.fullmatch(r"([0-9a-f]{32})\.mp4(\.part)?", f)
            if m and m.group(1) not in connus and maintenant - os.path.getmtime(os.path.join(SORTIE, f)) > 3600:
                os.unlink(os.path.join(SORTIE, f))
    except OSError:
        pass
    # quota : les plus anciennes versions prêtes d'abord
    total = taille_dossier()
    if total > QUOTA:
        prets = sorted(((etat_de(i).get("fin") or 0, i) for i in etats if etat_de(i).get("etat") == "pret"))
        for _, ident in prets:
            if total <= QUOTA:
                break
            try:
                total -= os.path.getsize("%s/%s.mp4" % (SORTIE, ident))
            except OSError:
                pass
            supprimer_sortie(ident)
            ecrire(ident, etat="expire", fin=int(time.time()), message="Version supprimée : quota de 100 Go atteint.")
            log("purge quota : %s" % ident)


def heure_de_nuit(h=None):
    h = time.localtime().tm_hour if h is None else h
    return h >= NUIT[0] or h < NUIT[1]


def prochain_travail():
    """-> (ticket | None, en_attente) : applique la règle « file longue = la nuit »."""
    attente = [t for t in tickets() if etat_de(t["id"]).get("etat") in ("attente", None)]
    for i, t in enumerate(attente):
        e = etat_de(t["id"])
        if os.path.exists("%s/%s.annule" % (FILE, t["id"])):
            ecrire(t["id"], etat="annule", fin=int(time.time()), message="Annulée.")
            continue
        quand = ""
        if len(attente) >= FILE_LONGUE and not heure_de_nuit():
            quand = "file longue : prévue cette nuit (23:00)"
        if i or quand:
            ecrire(t["id"], etat="attente", position=i + 1, message=quand or "En attente (%d avant)" % i)
        if quand:
            continue
        if i:
            continue
        return t, attente
    return None, attente


def lancer(t):
    ident = t["id"]
    est = int(t.get("estime") or 0)
    entretien()
    if taille_dossier() + est > QUOTA:
        ecrire(ident, etat="echec", fin=int(time.time()), message="Quota de 100 Go atteint : supprime une version mobile.")
        return
    nom = "media-mobile-conv-" + ident[:12]
    cmd = ["docker", "run", "--rm", "--init", "--name", nom, "--network", "none", "--user", UID_GID, "--cap-drop", "ALL",
           "--security-opt", "no-new-privileges:true", "--read-only", "--tmpfs", "/tmp:size=64m", "--pids-limit", "256", "--memory", "2g",
           "--cpus", CPUS, "--cpu-shares", "128", "--cgroup-parent", "media.slice",
           "-v", "/srv/media/library:/data/library:ro,rslave", "-v", "/srv/media/debrid:/mnt/debrid:ro,rslave",
           "-v", "/srv/media/trident/Films:/mnt/trident/films:ro", "-v", "/srv/media/trident/Séries:/mnt/trident/series:ro",
           "-v", SORTIE + ":/out", "-v", DATA + ":/mob", "-v", PILE + "/scripts/mobile:/app:ro",
           "-e", "PYTHONDONTWRITEBYTECODE=1", "--entrypoint", "nice", IMAGE, "-n", "15", "python3", "-I", "/app/mobile_conv.py", "/mob/file/%s.json" % ident]
    ecrire(ident, etat="en_cours", pct=0, debut=int(time.time()), message="Conversion en cours")
    log("conversion %s : %s" % (ident, t.get("nom", "")[:80]))
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    while p.poll() is None:
        time.sleep(3)
        if os.path.exists("%s/%s.annule" % (FILE, ident)):
            subprocess.run(["docker", "rm", "-f", nom], capture_output=True, timeout=60)
            supprimer_sortie(ident)
            ecrire(ident, etat="annule", fin=int(time.time()), message="Annulée.")
            log("conversion %s annulée" % ident)
            return
    e = etat_de(ident)
    if p.returncode == 0 and e.get("etat") == "pret":
        taille = e.get("taille") or 0
        ecrire(ident, fin=int(time.time()), expire=int(time.time()) + VIE_S)
        gros = ("%.1f Go" % (taille / 1e9)).replace(".", ",") if taille >= 1e9 else "%d Mo" % round(taille / 1e6)
        txt = "%s : %s, disponible 7 jours." % (t.get("titre") or t.get("nom"), gros)
        lien = "%s/w/mobile/m/%s/%s" % (PUBLIC, ident, urllib_quote(t.get("nom") or "video") + ".mp4?dl=1")
        lc.ntfy("Version mobile prête", txt, categorie="ajout", ouvrir=lien, regrouper=False)
        log("conversion %s terminée (%.1f Go en %ss)" % (ident, taille / 1e9, e.get("duree_conv_s")))
        entretien()
    else:
        ecrire(ident, etat="echec", fin=int(time.time()), message=e.get("message") if e.get("etat") == "echec" else "Conversion interrompue.")
        supprimer_sortie(ident)
        log("conversion %s en échec (%s)" % (ident, e.get("message")))


def urllib_quote(s):
    import urllib.parse
    return urllib.parse.quote(s, safe="")


def reprise():
    """Après un redémarrage : un travail « en cours » sans conteneur repasse en attente."""
    for t in tickets():
        e = etat_de(t["id"])
        if e.get("etat") == "en_cours":
            supprimer_sortie(t["id"])
            ecrire(t["id"], etat="attente", pct=0, message="Reprise après redémarrage")


def passe():
    entretien()
    t, _ = prochain_travail()
    if t:
        lancer(t)
        return True
    return False


def main():
    if "--etat" in sys.argv:
        for t in tickets():
            e = etat_de(t["id"])
            print(t["id"][:8], e.get("etat"), e.get("pct"), (t.get("nom") or "")[:60])
        print("sortie : %.2f Go / %d Go" % (taille_dossier() / 1e9, QUOTA // 10 ** 9))
        return 0
    os.makedirs(FILE, exist_ok=True)
    os.makedirs(ETAT, exist_ok=True)
    reprise()
    if "--une-passe" in sys.argv:
        passe()
        return 0
    if "--servir" in sys.argv:
        import signal
        signal.signal(signal.SIGTERM, lambda *a: sys.exit(143))
        log("media-mobile-worker prêt (file : %s)" % FILE)
        derniere = 0
        while True:
            try:
                if not passe():
                    if time.time() - derniere > 600:
                        derniere = time.time()
                    time.sleep(5)
            except Exception as e:      # noqa : le service ne doit jamais s'arrêter sur une erreur ponctuelle
                log("erreur : %r" % (e,))
                time.sleep(20)
    print("modes : --servir | --une-passe | --etat")
    return 2


if __name__ == "__main__":
    sys.exit(main())
