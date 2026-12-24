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


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("--simuler", "--appliquer"):
        print(__doc__)
        return 2
    dossier = "%s/%s" % (ETAT, time.strftime("%Y%m%d-%H%M"))
    cmd = [PY, ICI + "/pwa-qualite.py", "garde", dossier]
    if sys.argv[1] == "--simuler":
        print("lancerait :", " ".join(cmd))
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
    try:
        avant = json.load(open(ETAT + "/etat.json"))
    except (OSError, ValueError):
        avant = {}
    etat = {"maj": int(time.time()), "ok": ok, "graves": len(graves), "defauts": len(rapport.get("defauts", [])), "duree_s": int(time.time() - t0),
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
