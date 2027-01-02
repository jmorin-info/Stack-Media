#!/usr/bin/env python3
"""Vague 3, lot 13, constat 4 (26/12/2026) : qui reçoit quoi. Sans fichier de préférences, le second adulte ne reçoit plus « Cette nuit »,
les Enfants ni « Cette nuit » ni « Meilleures versions » (centre de la page, réglages, envoi sur le téléphone) ; le titulaire ne change pas ;
un fichier de préférences existant reste la seule règle. Menu Plus : Santé, Cette nuit et Mes disques masqués au second adulte (la recherche
des fonctions les garde). Rien n'est ajouté au choix ni à la prise de versions. Essai HORS LIGNE (dossier temporaire, aucune requête).
Usage : python3 -I pwa-profils-notifs-20261226-tests.py [DOSSIER_APP]"""
import json, os, shutil, sys, tempfile, types

ICI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "config", "demandes", "app"))
PUSH = os.path.abspath(os.path.join(APP, "..", "..", "..", "scripts", "push"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n, d=APP):
    try:
        with open(os.path.join(d, n), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def ecrire(ch, d):
    os.makedirs(os.path.dirname(ch), exist_ok=True)
    with open(ch, "w", encoding="utf-8") as h:
        json.dump(d, h)


D = tempfile.mkdtemp(prefix="pwa-profils-notifs-")
N = D + "/intelligence/notifications"
os.makedirs(N)
os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=D + "/fonctions", PUSH_NOTIFS=N, PUSH_PROFILS=D + "/profils/profils.json",
                  NOTIFS_DOSSIER=N, NOTIFICATIONS_DOSSIER=N)
sys.dont_write_bytecode = True
sys.path.insert(0, APP)


class Foyer(types.ModuleType):
    def qui(self):
        return "parent"

    def enfant(self, p):
        return p in ("enfants", "lea")


sys.modules["foyer"] = Foyer("foyer")
try:
    import notifs
    notifs.NOTIFS = N
    TYPES = ("sortie", "montee", "nuit", "arrivee")
    T0 = 1798000000
    for p in ("parent", "camille", "enfants", "lea"):
        ecrire("%s/%s.json" % (N, p), {"genere": T0, "elements": [{"id": "e%d-%s" % (i, t), "type": t, "quand": T0 - i, "titre": "Titre " + t}
                                                                 for i, t in enumerate(TYPES)]})
    vus = lambda p: sorted({e["type"] for e in notifs.elements(p)})
    print("1. centre de notifications (notifs.py)")
    verifier("fonction par_defaut présente", hasattr(notifs, "par_defaut"))
    verifier("titulaire : tout, comme avant", vus("parent") == sorted(TYPES), vus("parent"))
    verifier("second adulte : plus de « Cette nuit »", vus("camille") == ["arrivee", "montee", "sortie"], vus("camille"))
    verifier("Enfants : ni « Cette nuit » ni « Meilleures versions »", vus("enfants") == ["arrivee", "sortie"], vus("enfants"))
    verifier("autre enfant du registre : même règle", vus("lea") == ["arrivee", "sortie"], vus("lea"))
    ecrire(N + "/preferences/camille.json", {"types": {"nuit": True}})
    verifier("préférences choisies : elles seules comptent", "nuit" in vus("camille"), vus("camille"))
    ecrire(N + "/enfants.json", {"genere": T0, "elements": [{"id": "grave1", "type": "nuit", "quand": T0, "titre": "Panne", "grave": True}]})
    verifier("une panne grave passe toujours", vus("enfants") == ["nuit"], vus("enfants"))

    print("2. réglages de la page (push.py)")
    import push
    push.NOTIFS = N
    pr = push.preferences("lea")
    verifier("enfant sans fichier : réglages montrent nuit et meilleures versions coupés",
             pr["types"]["nuit"] is False and pr["types"]["montee"] is False and pr["types"]["sortie"] is True and pr["sonner"]["nuit"] is False, pr["types"])
    verifier("titulaire sans fichier : défauts d'avant", push.preferences("parent")["types"] == push.PREFS_DEFAUT["types"])
    verifier("second adulte avec fichier : son choix", push.preferences("camille")["types"]["nuit"] is True)
    os.remove(N + "/preferences/camille.json")
    verifier("second adulte sans fichier : « Cette nuit » coupé, le reste d'avant",
             push.preferences("camille")["types"] == dict(push.PREFS_DEFAUT["types"], nuit=False), push.preferences("camille")["types"])

    print("3. envoi sur le téléphone (scripts/push/push_lib.py)")
    if os.path.isdir(PUSH):
        sys.path.insert(0, PUSH)
        import push_lib
        push_lib.NOTIFS, push_lib.PROFILS = N, D + "/profils/profils.json"
        ecrire(push_lib.PROFILS, {"profils": [{"id": "parent"}, {"id": "camille"}, {"id": "enfants", "enfant": True}]})
        verifier("fonction types_coupes présente", hasattr(push_lib, "types_coupes"))
        p = push_lib.preferences("camille", N)
        verifier("second adulte sans fichier : « Cette nuit » ne part pas", push_lib.decider({"type": "nuit"}, p, T0) == "rien" and p["types"]["montee"] is True, p["types"])
        verifier("titulaire : « Cette nuit » part comme avant (au résumé)", push_lib.decider({"type": "nuit"}, push_lib.preferences("parent", N), T0) != "rien")
        verifier("même règle que la page", set(push_lib.types_coupes("enfants")) == set(notifs.par_defaut("enfants")) and
                 set(push_lib.types_coupes("camille")) == set(notifs.par_defaut("camille")) and not push_lib.types_coupes("parent"))
        ecrire(N + "/preferences/camille.json", {"types": {"nuit": True}, "sonner": {}})
        verifier("fichier existant : son choix", push_lib.preferences("camille", N)["types"]["nuit"] is True)
    else:
        verifier("push_lib.py trouvé", False, PUSH)

    print("4. menu Plus (profils.js)")
    pj = lire("profils.js")
    verifier("classe pf-second pour l'adulte non titulaire", 'classList.toggle("pf-second",!!(q&&!q.enfant&&q.id!=="parent"))' in pj)
    verifier("Santé, Cette nuit, Mes disques masqués au second adulte",
             'body.pf-second #menu-plus :is([data-mv="sante"],[data-mv="nuit"],[data-mv="disques"]){display:none!important}' in pj)
    verifier("Gardés, Bilan, Demandes, Notifications, Tes goûts restent", not any('pf-second #menu-plus [data-mv="%s"]' % v in pj for v in ("gardes", "bilan", "demandes", "notifications", "gouts")))
    verifier("la recherche des fonctions garde ces entrées", "allerPlus(\"sante\")" in lire("design_suite.js") and "allerPlus(\"nuit\")" in lire("design_suite.js"))
    # code-profil-20270102 : code facultatif accepté par le propriétaire le 02/01/2027, à condition de rester désactivé par défaut et sans code pour Enfants
    cp = lire("code_profil.py")
    verifier("code de profil : désactivé par défaut, jamais pour Enfants",
             'return foyer._lire(FICHIER, {})' in cp and 'return _etat().get("option") is True' in cp and "not foyer.enfant(pid)" in cp)
    verifier("rien ajouté au choix ni à la prise de versions", all("version" not in x.lower() for x in (pj.split("pf-second")[1][:400] if "pf-second" in pj else "",)))
except Exception as e:      # version d'avant : modules sans ces fonctions
    verifier("essai déroulé jusqu'au bout", False, repr(e))
finally:
    shutil.rmtree(D, ignore_errors=True)
print("\n%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
