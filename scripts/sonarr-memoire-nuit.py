#!/usr/bin/env python3
"""sonarr-memoire-nuit.py (environnement-20261225) : recrée le conteneur media-sonarr UNE nuit, dans la fenêtre 02:00-05:00, pour que la
nouvelle limite de mémoire de compose.yaml (mem_limit 3g -> 4g, OOM du 24-25/12) prenne effet. Rien d'autre n'est recréé (--no-deps).

Gardes, vérifiées toutes les 5 min jusqu'à 05:00 :
  - aucune prise ni import en cours dans Sonarr (file d'attente : téléchargement, en attente d'import, import ; commandes de Sonarr en cours) ;
  - le verrou des traitements de qualité (config/qualite/ameliorer.lock) est libre ; il est TENU pendant la recréation (aucune tâche de
    qualité ne parle à Sonarr pendant ce temps).
Si les gardes ne se libèrent pas avant 05:00 : renonce, ne touche à rien, et le dit au bilan du matin. Dans tous les cas, la minuterie
media-sonarr-memoire.timer (date fixe) est désactivée à la fin (pas de « minuterie échue » au contrôle de nuit).
Le résultat est écrit dans /var/lib/media-sonarr-memoire/etat.json (champ ligne_bilan, lu par scripts/bilan-matin.py).

  --simuler   état des gardes, limite actuelle et limite voulue, ce qui serait fait ; n'écrit rien, ne recrée rien
  --appliquer passage de la nuit (media-sonarr-memoire.service) ; hors de la fenêtre 02:00-05:00, attend 02:00 ou renonce
  --retour    remet mem_limit 3g dans compose.yaml (copie datée d'abord), désactive la minuterie ; NE recrée PAS le conteneur :
              la commande à lancer dans une fenêtre calme est affichée
Variables d'essai : SM_ETAT (dossier d'état), SM_DEBUT, SM_FIN (HH:MM), SM_PAS_S (secondes entre deux essais), SM_SANS_DOCKER=1.
"""
import datetime, fcntl, json, os, re, shutil, subprocess, sys, time, urllib.request

PILE = "/srv/media-stack"
COMPOSE = PILE + "/compose.yaml"
ETAT = os.environ.get("SM_ETAT", "/var/lib/media-sonarr-memoire")
VERROU = PILE + "/config/qualite/ameliorer.lock"
DEBUT, FIN = os.environ.get("SM_DEBUT", "02:00"), os.environ.get("SM_FIN", "05:00")
PAS = int(os.environ.get("SM_PAS_S", "300"))
MINUTERIE = "media-sonarr-memoire.timer"
SAUV = "/var/lib/autre-service/sauvegardes/environnement-20261225"
EN_COURS = {"downloading", "importpending", "importing", "queued", "paused", "delay"}   # trackedDownloadState / status d'une prise vivante
COMMANDES_PRISE = re.compile(r"(Search|Import|Download|Rss|ProcessMonitored|RefreshSeries|RescanSeries|RenameFiles|MoveSeries)", re.I)


def log(m):
    print(time.strftime("%Y-%m-%d %H:%M:%S ") + m, flush=True)


def cle():
    for f in ("apps.env", "media.env"):
        try:
            for l in open(PILE + "/secrets/" + f, encoding="utf-8"):
                if l.startswith("SONARR_API_KEY="):
                    return l.split("=", 1)[1].strip().strip('"')
        except OSError:
            pass
    return ""


def sonarr(chemin):
    r = urllib.request.Request("http://127.0.0.1:8989/api/v3" + chemin, headers={"X-Api-Key": cle()})
    with urllib.request.urlopen(r, timeout=30) as h:
        return json.loads(h.read() or b"null")


def limite_voulue():
    """Octets de mem_limit du service sonarr dans compose.yaml (None si illisible)."""
    dans = False
    for l in open(COMPOSE, encoding="utf-8"):
        if re.match(r"^  [a-z]", l):
            dans = l.strip() == "sonarr:"
        m = re.match(r"^    mem_limit:\s*(\d+)([kmg])\b", l)
        if dans and m:
            return int(m.group(1)) * {"k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}[m.group(2)]
    return None


def limite_actuelle():
    o = subprocess.run(["docker", "inspect", "media-sonarr", "--format", "{{.HostConfig.Memory}}"], capture_output=True, text=True, timeout=30)
    return int(o.stdout.strip()) if o.returncode == 0 and o.stdout.strip().isdigit() else None


def gardes():
    """Liste des raisons d'attendre (vide = la voie est libre)."""
    r = []
    try:
        q = sonarr("/queue?pageSize=200&includeUnknownSeriesItems=true")
        vivants = [x for x in q.get("records") or [] if (x.get("trackedDownloadState") or "").lower() in EN_COURS
                   or (x.get("status") or "").lower() in EN_COURS]
        if vivants:
            r.append("%d prise(s) ou import(s) en cours dans Sonarr" % len(vivants))
    except Exception as e:
        r.append("file d'attente de Sonarr illisible (%s)" % type(e).__name__)
    try:
        c = [x["name"] for x in sonarr("/command") or [] if x.get("status") in ("queued", "started") and COMMANDES_PRISE.search(x.get("name") or "")]
        if c:
            r.append("commande(s) Sonarr en cours : " + ", ".join(sorted(set(c))[:3]))
    except Exception as e:
        r.append("commandes de Sonarr illisibles (%s)" % type(e).__name__)
    return r


def hm(s):
    h, m = s.split(":")
    return datetime.datetime.now().replace(hour=int(h), minute=int(m), second=0, microsecond=0)


def ecrire(etat, ligne, **k):
    os.makedirs(ETAT, exist_ok=True)
    d = dict(quand=int(time.time()), etat=etat, ligne_bilan=ligne, **k)
    tmp = ETAT + "/etat.json.tmp"
    json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, ETAT + "/etat.json")
    log("état : %s : %s" % (etat, ligne))


def desactiver():
    if os.environ.get("SM_SANS_DOCKER"):
        return
    subprocess.run(["systemctl", "disable", MINUTERIE], capture_output=True, timeout=30)


def recreer():
    if os.environ.get("SM_SANS_DOCKER"):
        return True, "essai : recréation simulée"
    o = subprocess.run(["docker", "compose", "-p", "media", "--project-directory", PILE, "-f", COMPOSE, "up", "-d", "--no-deps", "sonarr"],
                       capture_output=True, text=True, timeout=600)
    if o.returncode != 0:
        return False, "docker compose en échec (code %d)" % o.returncode
    for _ in range(60):                                    # santé : jusqu'à 10 min (start_period 180 s)
        s = subprocess.run(["docker", "inspect", "media-sonarr", "--format", "{{.State.Health.Status}}"], capture_output=True, text=True).stdout.strip()
        if s == "healthy":
            return True, "conteneur sain"
        time.sleep(10)
    return False, "conteneur recréé mais pas encore sain après 10 min"


def appliquer():
    voulue = limite_voulue()
    actuelle = None if os.environ.get("SM_SANS_DOCKER") else limite_actuelle()
    if voulue is None:
        ecrire("erreur", "Sonarr : limite de mémoire illisible dans compose.yaml, rien n'est fait.")
        return 1
    if actuelle == voulue:
        ecrire("deja", None, limite=voulue)
        desactiver()
        return 0
    debut, fin = hm(DEBUT), hm(FIN)
    if datetime.datetime.now() >= fin:
        ecrire("hors-fenetre", "Sonarr : passage à %d Go non fait (lancé après %s) ; à refaire une nuit." % (voulue // 1024 ** 3, FIN))
        return 0
    while datetime.datetime.now() < debut:
        time.sleep(min(PAS, max(1, (debut - datetime.datetime.now()).total_seconds())))
    raisons = []
    while datetime.datetime.now() < fin:
        raisons = gardes()
        if not raisons:
            with open(VERROU, "a") as v:
                try:
                    fcntl.flock(v, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    raisons = ["traitement de qualité en cours (verrou)"]
                else:
                    raisons = gardes()                     # revérifié sous le verrou
                    if not raisons:
                        log("voie libre : recréation de media-sonarr (limite %s -> %s octets)" % (actuelle, voulue))
                        ok, det = recreer()
                        apres = None if os.environ.get("SM_SANS_DOCKER") else limite_actuelle()
                        if ok:
                            ecrire("fait", "Sonarr : mémoire portée à %d Go cette nuit (recréé à %s, %s)." % (voulue // 1024 ** 3, time.strftime("%H:%M"), det),
                                   limite=apres)
                        else:
                            ecrire("echec", "Sonarr : recréation de cette nuit à vérifier (%s)." % det, limite=apres)
                        desactiver()
                        return 0 if ok else 1
        log("attente : " + " ; ".join(raisons))
        time.sleep(min(PAS, max(1, (fin - datetime.datetime.now()).total_seconds())))
    ecrire("renonce", "Sonarr : passage à %d Go reporté (à %s : %s) ; rien n'a été touché." % (voulue // 1024 ** 3, FIN, "; ".join(raisons) or "fenêtre finie"),
           raisons=raisons)
    desactiver()
    return 0


def simuler():
    v, a = limite_voulue(), limite_actuelle()
    print("limite voulue (compose.yaml) : %s octets ; limite du conteneur : %s octets" % (v, a))
    if v == a:
        print("=> rien à faire (déjà à la limite voulue)")
        return 0
    g = gardes()
    print("gardes maintenant : " + ("; ".join(g) if g else "voie libre"))
    try:
        with open(VERROU, "a") as h:
            fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB)
        print("verrou de qualité : libre")
    except OSError:
        print("verrou de qualité : tenu")
    print("=> la nuit (%s-%s) : recréation de media-sonarr seul (docker compose -p media up -d --no-deps sonarr) dès que la voie est libre ;"
          " sinon renonce à %s et le dit au bilan. (simulation : rien n'est fait)" % (DEBUT, FIN, FIN))
    return 0


def retour():
    os.makedirs(SAUV, exist_ok=True)
    copie = SAUV + "/compose.yaml.retour-" + time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(COMPOSE, copie)
    t = open(COMPOSE, encoding="utf-8").read()
    n = re.sub(r"(?m)^    mem_limit: 4g   # environnement-20261225 .*$",
               "    mem_limit: 3g   # B2-07 (registre-20261219) : 2 Gio trop juste (4 300 épisodes, analyses de fichiers)", t)
    open(COMPOSE, "w", encoding="utf-8").write(n)
    subprocess.run(["systemctl", "disable", "--now", MINUTERIE], capture_output=True, timeout=30)
    print("compose.yaml : mem_limit de sonarr remis à 3g (%s) ; copie : %s ; minuterie désactivée" % ("modifié" if n != t else "déjà à 3g", copie))
    print("pour que le conteneur reprenne 3g, dans une fenêtre calme : docker compose -p media up -d --no-deps sonarr")
    return 0


if __name__ == "__main__":
    m = sys.argv[1] if len(sys.argv) > 1 else ""
    if m not in ("--simuler", "--appliquer", "--retour"):
        print("usage : sonarr-memoire-nuit.py --simuler | --appliquer | --retour", file=sys.stderr)
        sys.exit(2)
    sys.exit({"--simuler": simuler, "--appliquer": appliquer, "--retour": retour}[m]())
