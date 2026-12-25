#!/usr/bin/env python3
"""pwa-garde-nuit.py (pwa-qualite-20261223) : garde-fou permanent de la page « Mes demandes », lancé chaque nuit par media-pwa-garde.timer.
Lance `pwa-qualite.py garde` (Chromium et WebKit, thèmes sombre et clair, 390 et 1440 px : « tout est touchable » par elementFromPoint sur les
vues principales, puis « retour » : chaque vue s'ouvre et se ferme par le retour, sans historique désynchronisé). Service worker bloqué, toute
écriture simulée, box et TV bloquées (scripts/pwa_essai_commun.py) ; preuve serveur vérifiée par l'essai lui-même.
Alerte ntfy par la fonction commune (lib_commun.ntfy) SEULEMENT en cas d'échec (ou de retour au vert), sur le sujet des heures calmes
(nuit_calme.sujet : repris par le bilan de 07:30). Résultats : /var/lib/media-pwa-garde/<date>/ (14 derniers gardés) et etat.json.
usage : python3 -I scripts/pwa-garde-nuit.py --simuler | --appliquer"""
import json, os, shutil, subprocess, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import lib_commun as lc     # noqa: E402
import nuit_calme           # noqa: E402

PILE = "/srv/media-stack"
PY = PILE + "/outils/venv-playwright/bin/python"
ETAT = os.environ.get("STATE_DIRECTORY", "/var/lib/media-pwa-garde")


APP = PILE + "/config/demandes/app"


def empreinte_page(racine=APP):
    """environnement-20261225 : empreinte de la page (chemin, taille, date de chaque fichier servi) : change dès qu'un fichier de la page change."""
    import hashlib
    h = hashlib.sha256()
    for d, sous, fichiers in os.walk(racine):
        sous[:] = sorted(x for x in sous if x not in ("__pycache__", "node_modules", ".git"))
        for f in sorted(fichiers):
            try:
                st = os.stat(os.path.join(d, f))
            except OSError:
                continue
            h.update(("%s %d %d\n" % (os.path.relpath(os.path.join(d, f), racine), st.st_size, int(st.st_mtime))).encode())
    return h.hexdigest()[:16]


def matrice(avant, empreinte, maintenant=None):
    """environnement-20261225 (audit L5 : 25 min et 1 693 s de processeur chaque matin) : matrice complète (2 moteurs, 2 thèmes) le dimanche,
    quand la page a changé depuis la dernière matrice complète, après un défaut, ou si la dernière complète a plus de 7 jours ;
    sinon Chromium, thème sombre (390 et 1440 px, mêmes vues). -> (complete, arguments en plus)."""
    t = maintenant or time.time()
    complete = (time.localtime(t).tm_wday == 6 or not avant or not avant.get("ok") or avant.get("empreinte_complete") != empreinte
                or t - (avant.get("maj_complete") or 0) > 7 * 86400)
    return complete, ([] if complete else ["--moteur", "chromium", "--themes", "sombre"])


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("--simuler", "--appliquer"):
        print(__doc__)
        return 2
    dossier = "%s/%s" % (ETAT, time.strftime("%Y%m%d-%H%M"))
    try:
        avant = json.load(open(ETAT + "/etat.json"))
    except (OSError, ValueError):
        avant = {}
    emp = empreinte_page()
    complete, plus = matrice(avant, emp)
    cmd = [PY, ICI + "/pwa-qualite.py", "garde", dossier] + plus
    if sys.argv[1] == "--simuler":
        print("lancerait (%s) :" % ("matrice complète" if complete else "Chromium, thème sombre"), " ".join(cmd))
        return 0
    os.makedirs(dossier, exist_ok=True)
    t0 = time.time()
    with open(dossier + "/garde.log", "w") as journal:
        r = subprocess.run(cmd, stdout=journal, stderr=subprocess.STDOUT, timeout=3 * 3600)
    try:
        rapport = json.load(open(dossier + "/garde-rapport.json", encoding="utf-8"))
    except (OSError, ValueError):
        rapport = {"defauts": [{"gravite": "grave", "vue": "essai", "quoi": "rapport absent (essai interrompu)"}]}
    graves = [d for d in rapport.get("defauts", []) if d.get("gravite") == "grave"]
    ok = r.returncode == 0 and not graves
    etat = {"maj": int(time.time()), "ok": ok, "complete": complete,
            "empreinte_complete": emp if complete and ok else avant.get("empreinte_complete"),
            "maj_complete": int(time.time()) if complete and ok else avant.get("maj_complete"), "graves": len(graves), "defauts": len(rapport.get("defauts", [])), "duree_s": int(time.time() - t0),
            "dossier": dossier, "exemples": ["%s : %s" % (d.get("vue"), d.get("quoi")) for d in graves[:5]]}
    json.dump(etat, open(ETAT + "/etat.json", "w"), ensure_ascii=False)
    sujet = nuit_calme.sujet(urgent=False)
    if not ok:
        resume = "\n".join("• " + x for x in dict.fromkeys(etat["exemples"])) or "voir le journal"
        lc.ntfy("Page Mes demandes : défaut d'usage détecté", "Le contrôle de la nuit a trouvé %d défaut(s) grave(s) (bouton recouvert, retour "
                "cassé…).\n%s\nDétail : %s" % (len(graves), resume, dossier), categorie="probleme", topic=sujet)
    elif avant and not avant.get("ok"):
        lc.ntfy("Page Mes demandes : de nouveau sans défaut", "Le contrôle de la nuit ne trouve plus de défaut grave.", categorie="repare", topic=sujet)
    dates = sorted(d for d in os.listdir(ETAT) if d[:8].isdigit())
    for d in dates[:-14]:
        shutil.rmtree(os.path.join(ETAT, d), ignore_errors=True)
    print(json.dumps(etat, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
