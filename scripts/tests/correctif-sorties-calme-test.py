#!/usr/bin/env python3
"""correctif-sorties-calme-test.py (ia-autour-20261225) : essai hors ligne du correctif prêt pour la page
plan/ia-autour-20261225/correctifs-page/sorties-heures-calmes.patch (« Sortie numérique : demande lancée » sonnait la nuit).

Applique le correctif à une COPIE de config/demandes/app/sorties.py dans un dossier temporaire (git apply), en extrait _sujet_ntfy et
_ntfy, et les fait tourner avec le vrai scripts/nuit_calme.py et un faux envoi : aucune notification, aucun réseau, la page n'est pas touchée.
Si le correctif est déjà posé dans la page, l'essai tourne sur le vrai fichier."""
import ast, datetime, os, shutil, subprocess, sys, tempfile, types

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.dirname(os.path.dirname(ICI))
PATCH = os.path.join(PILE, "plan/ia-autour-20261225/correctifs-page/sorties-heures-calmes.patch")
sys.path.insert(0, os.path.join(PILE, "scripts"))
sys.dont_write_bytecode = True
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = (OK + 1, KO) if cond else (OK, KO + 1)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or not detail else " : %s" % detail))


src = open(os.path.join(PILE, "config/demandes/app/sorties.py"), encoding="utf-8").read()
if "_sujet_ntfy" not in src:
    t = tempfile.mkdtemp(prefix="correctif-sorties-")
    try:
        os.makedirs(t + "/config/demandes/app")
        shutil.copy(os.path.join(PILE, "config/demandes/app/sorties.py"), t + "/config/demandes/app/")
        r = subprocess.run(["git", "apply", "-p1", PATCH], cwd=t, capture_output=True, text=True)
        verifier("le correctif s'applique à la version actuelle de la page", r.returncode == 0, r.stderr.strip())
        src = open(t + "/config/demandes/app/sorties.py", encoding="utf-8").read()
    finally:
        shutil.rmtree(t, ignore_errors=True)
else:
    print("(correctif déjà posé dans la page : essai sur le vrai fichier)")
arbre = ast.parse(src)
fns = [n for n in arbre.body if isinstance(n, ast.FunctionDef) and n.name in ("_sujet_ntfy", "_ntfy")]
verifier("les deux fonctions sont là", len(fns) == 2)
import nuit_calme
ENVOIS = []
g = {"sys": sys, "os": os, "CTX": {"ntfy": lambda titre, message, tags, poster, actions, prio, clic, topic=None: ENVOIS.append((titre, prio, topic))}}
exec(compile(ast.Module(body=fns, type_ignores=[]), "sorties-corrige", "exec"), g)
os.environ.pop("NOTIFS_POLITIQUE", None)
os.environ["NUIT_CALME"] = "1"
nuit_calme.INTERRUPTEUR = "/inexistant/nuit-calme.off"
nuit_calme.INTERRUPTEUR_POLITIQUE = "/inexistant/notifs-politique.off"
vrai = nuit_calme.heures_calmes
for nom, heure in (("nuit (00:26)", datetime.datetime(2026, 12, 25, 0, 26)), ("jour (15:00)", datetime.datetime(2026, 12, 25, 15, 0))):
    nuit_calme.heures_calmes = lambda maintenant=None, h=heure: vrai(h)
    ENVOIS.clear()
    g["_ntfy"]("Sortie numérique : demande lancée", "« X » : demandé", "", "", ["calendar"], sorte="Demande lancée")
    g["_ntfy"]("Demande automatique impossible", "« X » : échec", "", "", ["warning"], sorte="bilan")
    g["_ntfy"]("X est sorti en 4K", "Version 4K", "", "", ["sparkles"])
    verifier("%s : les trois envois de sorties.py vont au sujet du bilan, sans son" % nom,
             [(t, p) for _, p, t in ENVOIS] == [("media-nuit", 2)] * 3, ENVOIS)
nuit_calme.heures_calmes = lambda maintenant=None: vrai(datetime.datetime(2026, 12, 25, 15, 0))
os.environ["NOTIFS_POLITIQUE"] = "0"
ENVOIS.clear()
g["_ntfy"]("X est sorti en 4K", "Version 4K", "", "", ["sparkles"])
verifier("politique coupée, de jour : comportement d'avant (sujet habituel, priorité 3)", ENVOIS == [("X est sorti en 4K", 3, None)], ENVOIS)
del sys.modules["nuit_calme"]
ENVOIS.clear()
g["_ntfy"]("X est sorti en 4K", "Version 4K", "", "", ["sparkles"])
verifier("nuit_calme absent du conteneur : sujet habituel, rien ne casse", ENVOIS == [("X est sorti en 4K", 3, None)], ENVOIS)
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
