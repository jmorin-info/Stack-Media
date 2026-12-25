#!/usr/bin/env python3
"""Essais HORS LIGNE de scripts/journal-erreurs-unites.py (environnement-20261225) : faux journal (lignes JSON), fausses causes, faux état
des unités ; rien lu dans le vrai journal, rien écrit hors d'un dossier temporaire."""
import importlib.util, json, os, sys, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("jeu", os.path.join(ICI, "..", "journal-erreurs-unites.py"))
J = importlib.util.module_from_spec(spec)
spec.loader.exec_module(J)
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("ok    " if cond else "ÉCHEC ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


T0 = 1_798_000_000


def l(t, msg, unit=None, su="init.scope", pid=1, prio=6):
    return {"MESSAGE": msg, "UNIT": unit, "_SYSTEMD_UNIT": su, "_PID": str(pid), "PRIORITY": str(prio), "__REALTIME_TIMESTAMP": str(int((T0 + t) * 1e6))}


lignes = [
    l(0, "media-a.service: Main process exited, code=exited, status=1/FAILURE", "media-a.service"),
    l(1, "Traceback: erreur avec token=abc123secret", su="media-a.service", pid=42, prio=5),
    l(2, "media-a.service: Failed with result 'exit-code'.", "media-a.service"),
    l(10, "media-b.service: start operation timed out. Terminating.", "media-b.service"),
    l(11, "media-b.service: Failed with result 'timeout'.", "media-b.service"),
    l(20, "banc-x-1.service: Failed with result 'start-limit-hit'.", "banc-x-1.service"),
    l(30, "autre.service: Failed with result 'exit-code'.", "autre.service"),          # hors périmètre
    l(40, "media-a.service: Failed with result 'exit-code'.", "media-a.service"),
]
e = J.relever(lignes)
verifier("trois unités suivies, l'unité hors périmètre ignorée", sorted({x["unite"] for x in e}) == ["banc-x-1.service", "media-a.service", "media-b.service"])
a = [x for x in e if x["unite"] == "media-a.service"]
verifier("deux échecs pour media-a, détail = code de sortie", len(a) == 2 and a[0]["detail"] == "exited 1/FAILURE")
verifier("sortie d'erreur retenue et jeton masqué", a[0]["sortie"] and "abc123secret" not in a[0]["sortie"][0] and "***" in a[0]["sortie"][0])
verifier("délai dépassé repéré", [x["detail"] for x in e if x["unite"] == "media-b.service"] == ["start operation timed out"])

causes = [{"motif": "^media-b\\.service$", "resultat": "timeout", "jusqu_au": "2027-01-01T00:00:00", "cause": "c", "correction": "k"},
          {"motif": "^banc-x-\\d+\\.service$", "resultat": "(unit-)?start-limit-hit", "statut": "attendu", "cause": "voulu"},
          {"motif": "^media-a\\.service$", "jusqu_au": "2000-01-01T00:00:00", "cause": "trop ancienne"}]
etat = {"media-a.service": ("loaded", "exit-code", T0 + 40), "media-b.service": ("loaded", "success", T0 + 99), "banc-x-1.service": ("not-found", None, None)}
J.statuer(e, causes, etat=lambda u: etat[u])
st = {(x["unite"], x["quand"]): x["statut"] for x in e}
verifier("cause connue : corrigé", st[("media-b.service", T0 + 11)] == "corrigé")
verifier("contre-épreuve : attendu", st[("banc-x-1.service", T0 + 20)] == "attendu")
verifier("correction antérieure à l'échec : pas couverte, non corrigé", st[("media-a.service", T0 + 40)] == "non corrigé")
verifier("échec ancien suivi d'un autre échec : non corrigé", st[("media-a.service", T0 + 2)] == "non corrigé")
etat["media-a.service"] = ("loaded", "success", T0 + 50)
e2 = J.statuer([{k: v for k, v in x.items() if k != "statut"} for x in e], causes, etat=lambda u: etat[u])
verifier("passage réussi après le dernier échec : repassé au vert", [x["statut"] for x in e2 if x["unite"] == "media-a.service"] == ["repassé au vert"] * 2)

g = J.regrouper(e)
verifier("regroupement : media-a deux fois", next(x for x in g if x["unite"] == "media-a.service")["fois"] == 2)
lb = J.ligne_bilan(g, T0 - 1)
verifier("ligne du bilan : tâches seulement, non corrigé nommé", lb and "sur 2 unités" in lb and "media-a" in lb and "banc" not in lb)
verifier("ligne du bilan : rien en 24 h -> None", J.ligne_bilan(g, T0 + 1000) is None)
f = J.fusionner(e, e, T0 + 100)
verifier("fusion : pas de doublon", len(f) == len(e))
verifier("fusion : 30 jours gardés", J.fusionner(e, [], T0 + 31 * 86400) == [])

# bout en bout : --simuler / --appliquer / --retour avec un faux journal et un dossier d'état temporaire
tmp = tempfile.mkdtemp(prefix="erreurs-unites-")
fj = os.path.join(tmp, "journal.jsonl")
open(fj, "w").write("".join(json.dumps(x) + "\n" for x in lignes))
fc = os.path.join(tmp, "causes.json")
json.dump({"causes": causes}, open(fc, "w"))
J.etat_unite = lambda u: ("not-found", None, None)
args = ["--journal", fj, "--etat", tmp + "/etat", "--causes", fc]
verifier("--simuler : code 0, rien écrit", J.main(["--simuler"] + args) == 0 and not os.path.exists(tmp + "/etat"))
verifier("--appliquer : erreurs.json et erreurs.md écrits", J.main(["--appliquer"] + args) == 0 and os.path.exists(tmp + "/etat/erreurs.json") and os.path.exists(tmp + "/etat/erreurs.md"))
d = json.load(open(tmp + "/etat/erreurs.json"))
verifier("état lisible par le bilan : quand, ligne_bilan, groupes", {"quand", "ligne_bilan", "groupes", "echecs"} <= set(d))
verifier("aucun secret dans l'état", "abc123secret" not in open(tmp + "/etat/erreurs.json").read() + open(tmp + "/etat/erreurs.md").read())
verifier("--retour : fichiers retirés (copie gardée)", J.main(["--retour"] + args) == 0 and not os.path.exists(tmp + "/etat/erreurs.json")
         and any(x.startswith("erreurs.json.retour-") for x in os.listdir(tmp + "/etat")))
verifier("sans argument : refus (code 2)", J.main([]) == 2)
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
