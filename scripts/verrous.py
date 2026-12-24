#!/usr/bin/env python3
"""verrous.py : outils communs des verrous KODI-VERROU et DEMANDES-VERROU (REVUE-CODE I-5, registre-20261219).

- sigterm() : un SIGTERM (systemctl stop, TimeoutStartSec, arrêt de la station) devient SystemExit(143) : les blocs finally
  s'exécutent et le verrou est rendu. À appeler au début de chaque script qui pose un verrou.
- examiner(chemin) -> dict : porteur, pid, âge, vivant (pid présent dans /proc), perime (pid mort, ou sans pid et plus de 2 h).
- surveiller(chemin, ntfy=True) : retire un verrou PÉRIMÉ (pid mort, ou sans pid et > 2 h) avec une alerte ntfy ; alerte une seule fois
  (toutes les 6 h) si un verrou vivant est tenu depuis plus de 60 min. Renvoie True si le verrou est libre après examen.
Lecture seule sinon ; aucun secret affiché (jeton ntfy lu dans secrets/apps.env et passé dans l'en-tête)."""
import json, os, re, signal, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # python3 -I : le dossier du script n'est pas dans sys.path
import lib_commun as lc

PILE = "/srv/media-stack"
ETAT = "/run/media-verrous"
PERIME_S, LONG_S = 2 * 3600, 3600


def sigterm():
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(143))


def examiner(chemin):
    try:
        st = os.stat(chemin)
        texte = open(chemin, encoding="utf-8", errors="replace").read(300).strip()
    except OSError:
        return None
    m = re.search(r"pid (\d+)", texte)
    pid = int(m.group(1)) if m else None
    vivant = os.path.exists("/proc/%d" % pid) if pid else None
    age = time.time() - st.st_mtime
    return {"porteur": texte.split()[0] if texte else "?", "texte": texte[:120], "pid": pid, "vivant": vivant, "age_s": int(age),
            "perime": (pid is not None and not vivant) or (pid is None and age > PERIME_S)}


def ntfy(titre, message):
    lc.ntfy(titre, message, tags=["lock"], categorie="probleme")   # lib_commun : jamais d'exception (audit 22/12, migration progressive)


def surveiller(chemin, avec_ntfy=True, journal=print):
    e = examiner(chemin)
    if e is None:
        return True
    nom = os.path.basename(chemin)
    if e["perime"]:
        try:
            os.rename(chemin, "%s.perime-%s" % (chemin, time.strftime("%Y%m%d-%H%M%S")))   # gardé pour l'enquête, pas supprimé
        except OSError:
            return False
        raison = "pid %s mort" % e["pid"] if e["pid"] else "posé il y a %d min sans pid" % (e["age_s"] // 60)
        journal("%s périmé (%s) retiré : %s" % (nom, raison, e["texte"]))
        if avec_ntfy:
            ntfy("%s périmé retiré" % nom, "Verrou « %s » (%s) retiré automatiquement ; copie : %s.perime-*." % (e["texte"][:80], raison, chemin))
        return True
    if e["age_s"] > LONG_S:
        os.makedirs(ETAT, exist_ok=True)
        marque = "%s/%s-%s" % (ETAT, nom, e["porteur"])
        if not os.path.exists(marque) or time.time() - os.path.getmtime(marque) > 6 * 3600:
            open(marque, "w").close()
            journal("%s tenu depuis %d min par %s" % (nom, e["age_s"] // 60, e["texte"]))
            if avec_ntfy:
                ntfy("%s tenu depuis %d min" % (nom, e["age_s"] // 60), "Porteur : %s. Les tâches qui en dépendent sont reportées." % e["texte"][:100])
    return False


if __name__ == "__main__":
    for v in ("KODI-VERROU", "DEMANDES-VERROU"):
        print(v, json.dumps(examiner(PILE + "/" + v), ensure_ascii=False))
