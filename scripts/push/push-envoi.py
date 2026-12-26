#!/usr/bin/env python3
"""push-envoi.py : envoi des notifications de l'application vers les téléphones abonnés (push-20261225).

usage : push-envoi.py --simuler              lit le journal du centre de notifications, les préférences et les abonnements réels ; dit ce qui
                                             partirait ; n'envoie rien, n'écrit rien
        push-envoi.py --simuler --exemple    même chose sur le journal d'exemple (scripts/push/exemple/) avec un abonnement fabriqué en mémoire :
                                             montre la charge utile en clair, sa taille chiffrée et les en-têtes ; aucun réseau, rien n'est gardé
        push-envoi.py --simuler --si-abonne  sur le VRAI journal du centre, comme si chaque profil adulte avait activé les notifications il y a
                                             24 h (abonnement fabriqué en mémoire, bac temporaire) : dit ce qui partirait ; aucun réseau, rien n'est gardé
        push-envoi.py --appliquer            une passe réelle (lancée par la minuterie media-push-envoi) ; ne fait rien sans abonnement
        push-envoi.py --retour               pose l'interrupteur (plus rien ne part) et vide la file d'attente
        push-envoi.py --reprendre            retire l'interrupteur
        push-envoi.py --essai <profil>       dépose une demande de message d'essai pour chaque appareil abonné du profil (part à la passe suivante ;
                                             ne fait rien sans abonnement) : pour l'essai réel avec jmorin, à sa demande
        push-envoi.py --etat                 compte les abonnements, la file et les derniers envois (sans titre, sans adresse)

Tant que personne n'a activé les notifications depuis l'application, il n'existe aucun abonnement : --appliquer ne contacte personne."""
import fcntl, json, os, shutil, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import push_lib as P

ICI = os.path.dirname(os.path.abspath(__file__))
ARRET = os.path.join(P.ETAT, "push.off")


def midi():
    """L'exemple se joue toujours à midi : le soir, les heures calmes retiendraient ses messages et l'essai dépendrait de l'heure."""
    return int(time.mktime(time.localtime()[:3] + (12, 0, 0, 0, 0, -1)))


def exemple():
    """Bac temporaire : journal et préférences d'exemple, un abonnement fabriqué (clés tirées ici, adresse jamais contactée)."""
    bac = tempfile.mkdtemp(prefix="push-exemple-")
    maintenant = midi()
    os.makedirs(bac + "/notifs/preferences")
    os.makedirs(bac + "/donnees/abonnements/parent")
    P.ecrire_json(bac + "/profils.json", {"profils": [{"id": "parent", "enfant": False}, {"id": "enfants", "enfant": True}]})
    j = P.lire_json(ICI + "/exemple/journal-parent.json", {})
    for e in j.get("elements", []):
        e["quand"] = maintenant - int(e.pop("il_y_a_s", 60))
    j["genere"] = maintenant
    P.ecrire_json(bac + "/notifs/parent.json", j)
    shutil.copy(ICI + "/exemple/preferences-parent.json", bac + "/notifs/preferences/parent.json")
    _, pub = P.nouvelle_cle()
    P.ecrire_json(bac + "/donnees/abonnements/parent/exemple.json", {
        "profil": "parent", "endpoint": "https://exemple.push.apple.com/fabrique-pour-la-simulation", "origine": "https://application.exemple:8484",
        "cles": {"p256dh": P.b64u(pub), "auth": P.b64u(os.urandom(16))}, "cree": maintenant - 3600})
    P.ecrire_json(bac + "/etat/etat.json", {"profils": {"parent": {"depuis": maintenant - 3600}}, "reessais": []})
    return bac, {"donnees": bac + "/donnees", "notifs": bac + "/notifs", "profils": bac + "/profils.json", "etat": bac + "/etat"}


def si_abonne():
    """Bac temporaire : vrai journal et vraies préférences (lus en place), un abonnement fabriqué par profil adulte, activation il y a 24 h."""
    bac = tempfile.mkdtemp(prefix="push-si-abonne-")
    maintenant = int(time.time())
    etat = {"profils": {}, "reessais": []}
    for pid, p in P.profils().items():
        if p["enfant"]:
            continue
        _, pub = P.nouvelle_cle()
        P.ecrire_json(bac + "/donnees/abonnements/%s/exemple.json" % pid, {
            "profil": pid, "endpoint": "https://exemple.push.apple.com/fabrique-pour-la-simulation", "origine": "https://application.exemple:8484",
            "cles": {"p256dh": P.b64u(pub), "auth": P.b64u(os.urandom(16))}, "cree": maintenant - 86400})
        etat["profils"][pid] = {"depuis": maintenant - 86400}
    P.ecrire_json(bac + "/etat/etat.json", etat)
    return bac, {"donnees": bac + "/donnees", "notifs": P.NOTIFS, "profils": P.PROFILS, "etat": bac + "/etat"}


def main(args):
    mode = args[0] if args else ""
    if mode == "--simuler":
        bac, dossiers, secret = None, None, None
        if "--exemple" in args:
            bac, dossiers = exemple()
            priv, pub = P.nouvelle_cle()
            secret = {"privee": priv, "publique": pub, "contact": "https://application.exemple:8484"}
            print("SIMULATION SUR L'EXEMPLE (abonnement fabriqué, aucun réseau)")
        if "--si-abonne" in args:
            bac, dossiers = si_abonne()
            print("SIMULATION SUR LE VRAI JOURNAL, comme si chaque adulte avait activé il y a 24 h (abonnements fabriqués, aucun réseau)")
        try:
            cr = P.passe(midi() if "--exemple" in args else None, envoyer=False, dossiers=dossiers, sortie=print if "--detail" in args or "--exemple" in args else None)
            for pid, c in sorted(cr["profils"].items()):
                n = {}
                for _, typ, d in c["nouveaux"]:
                    n[d] = n.get(d, 0) + 1
                print("%s : %s ; au résumé du jour : %d ; en attente : %d" % (pid, ", ".join("%d %s" % (v, k) for k, v in sorted(n.items())) or "rien de nouveau", c["au_resume"], c["en_attente"]))
                for m in c["messages"] if not ("--detail" in args or "--exemple" in args) else []:
                    print("  PARTIRAIT [%s] %s | %s" % (m["type"], m["titre"], m["phrase"]))
            if not cr["profils"]:
                print("aucun abonnement : rien ne partirait (personne n'a encore activé les notifications depuis l'application)")
            for e in cr["envois"] if "--exemple" in args or "--detail" in args else []:
                print("  charge utile en clair (%d octets) : %s" % (len(e["clair"].encode()), e["clair"]))
            if bac and "--exemple" in args and cr["envois"]:
                ab = P.abonnements(dossiers["donnees"], P.profils(dossiers["profils"]))[0]["parent"][0]
                adresse, entetes, corps = P.requete(ab, cr["envois"][0]["message"], secret, cr["quand"])
                print("  premier message chiffré : %d octets (taille fixe) ; en-têtes : %s" % (
                    len(corps), ", ".join("%s=%s" % (k, v if k != "Authorization" else "vapid (signé, %d caractères)" % len(v)) for k, v in sorted(entetes.items()))))
            if not bac or "--si-abonne" in args:
                for pid in cr["profils"]:           # comparaison avec la simulation du centre de notifications (a-envoyer-<profil>.json)
                    eux = {e.get("id") for e in (P.lire_json(os.path.join(P.NOTIFS, "a-envoyer-%s.json" % pid), {}).get("elements") or [])}
                    nous = {i for i, _, d in cr["profils"][pid]["nouveaux"] if d == "pousser"}
                    if eux ^ nous:
                        print("%s : écart avec la simulation du centre : %d chez lui seulement, %d ici seulement" % (pid, len(eux - nous), len(nous - eux)))
        finally:
            if bac:
                shutil.rmtree(bac, ignore_errors=True)
        return 0
    if mode == "--etat":
        abos, refuses = P.abonnements()
        etat = P.lire_etat()
        print("interrupteur : %s ; clé d'envoi : %s" % ("posé" if os.path.exists(ARRET) else "absent", "présente" if P.lire_secret() else "absente"))
        print("abonnements : %s ; écartés : %d" % (", ".join("%s %d" % (p, len(a)) for p, a in sorted(abos.items())) or "aucun", len(refuses)))
        for pid, ep in sorted(etat["profils"].items()):
            print("%s : %d en attente, %d pour le résumé" % (pid, len(ep.get("attente") or []), len(ep.get("resume") or [])))
        print("reprises en attente : %d ; dernière passe (epoch) : %s" % (len(etat["reessais"]), etat.get("derniere_passe", "jamais")))
        if etat.get("refus_cle"):
            print("ATTENTION : le service de notification a refusé la clé d'envoi (epoch %d)" % etat["refus_cle"])
        return 0
    if mode == "--appliquer":
        os.makedirs(P.ETAT, mode=0o700, exist_ok=True)
        with open(os.path.join(P.ETAT, "verrou"), "w") as v:
            try:
                fcntl.flock(v, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                print("une passe est déjà en cours")
                return 0
            cr = P.passe(envoyer=True, sortie=None)
            if cr["envois"] or cr["retires"]:
                print("envois : %d ; abonnements retirés : %d ; à reprendre : %d" % (len(cr["envois"]), cr["retires"], cr["reessais"]))
            if cr.get("sans_cle"):
                print("clé d'envoi absente : rien n'est parti")
            return 0
    if mode == "--retour":
        os.makedirs(P.ETAT, mode=0o700, exist_ok=True)
        open(ARRET, "w").close()
        etat = P.lire_etat()
        for ep in etat["profils"].values():
            ep["attente"], ep["resume"] = [], []
        etat["reessais"] = []
        P.ecrire_json(os.path.join(P.ETAT, "etat.json"), etat)
        print("interrupteur posé (%s) et file vidée : plus rien ne part. Reprendre : push-envoi.py --reprendre" % ARRET)
        return 0
    if mode == "--essai" and len(args) == 2:
        abos, _ = P.abonnements()
        cibles = abos.get(args[1], [])
        for ab in cibles:
            P.ecrire_json(os.path.join(P.DONNEES, "essais", "%s--%s.json" % (args[1], ab["appareil"])), {"profil": args[1], "appareil": ab["appareil"], "quand": int(time.time())})
        print("%d demande(s) d'essai déposée(s)" % len(cibles) if cibles else "aucun appareil abonné pour ce profil : rien à envoyer")
        return 0
    if mode == "--reprendre":
        if os.path.exists(ARRET):
            os.remove(ARRET)
        print("interrupteur retiré")
        return 0
    print("usage : push-envoi.py --simuler [--exemple] | --appliquer | --essai <profil> | --retour | --reprendre | --etat")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
