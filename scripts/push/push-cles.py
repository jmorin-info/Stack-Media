#!/usr/bin/env python3
"""push-cles.py : clé d'envoi des notifications de l'application (push-20261225). Une seule clé pour la station, créée UNE fois.

usage : push-cles.py --simuler                       dit ce qui serait fait ; n'écrit rien, n'affiche aucun secret
        push-cles.py --appliquer --origine <URL>     crée la clé (refuse s'il en existe déjà une) ; <URL> = adresse HTTPS de l'application,
                                                     donnée au service de notification comme contact de l'expéditeur (aucun nom, aucun courriel)
        push-cles.py --retour                        met la clé de côté (sauvegardes) et retire la clé publique : plus rien ne peut partir ;
                                                     les abonnements des téléphones deviennent caducs (il faudra réactiver depuis l'application)

La partie privée reste dans secrets/push-vapid.json (droits 600, jamais dans git, jamais affichée). La partie publique, qui n'est pas un
secret, est posée pour la page dans config/demandes/data/push/cle-publique.json : le navigateur en a besoin pour s'abonner."""
import os, shutil, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import push_lib as P

SAUVEGARDES = os.environ.get("PUSH_SAUVEGARDES", "/var/lib/autre-service/sauvegardes/ia-autour-20261225/push")
PUBLIQUE = os.path.join(P.DONNEES, "cle-publique.json")


def poser_publique(publique, cree):
    P.ecrire_json(PUBLIQUE, {"cle": P.b64u(publique), "cree": cree}, 0o644)
    try:
        st = os.stat(os.path.dirname(P.DONNEES))
        for ch in (P.DONNEES, PUBLIQUE):
            os.chown(ch, st.st_uid, st.st_gid)
    except OSError:
        pass


def main(args):
    mode = args[0] if args else ""
    existe = P.lire_secret() is not None
    if mode == "--simuler":
        print("clé d'envoi : %s (%s)" % ("présente" if existe else "absente", P.SECRET))
        print("clé publique pour la page : %s (%s)" % ("présente" if os.path.exists(PUBLIQUE) else "absente", PUBLIQUE))
        print("--appliquer %s" % ("ne ferait rien : une clé existe déjà" if existe else "créerait la clé (droits 600) et poserait la clé publique"))
        return 0
    if mode == "--appliquer":
        if existe:
            s = P.lire_secret()
            if not os.path.exists(PUBLIQUE):
                poser_publique(s["publique"], int(time.time()))
                print("clé déjà présente ; clé publique reposée pour la page")
            else:
                print("clé déjà présente : rien à faire")
            return 0
        if os.path.exists(P.SECRET):
            print("fichier de clé présent mais illisible : rien n'est écrasé (%s)" % P.SECRET)
            return 1
        origine = args[args.index("--origine") + 1] if "--origine" in args[:-1] else ""
        if not origine.startswith("https://") or " " in origine:
            print("--origine attendue : l'adresse HTTPS de l'application")
            return 2
        privee, publique = P.nouvelle_cle()
        cree = int(time.time())
        P.ecrire_json(P.SECRET, {"cree": cree, "privee": P.b64u(privee), "publique": P.b64u(publique), "contact": origine.rstrip("/")}, 0o600)
        poser_publique(publique, cree)
        print("clé créée (droits 600) ; clé publique posée pour la page")
        return 0
    if mode == "--retour":
        if os.path.exists(P.SECRET):
            os.makedirs(SAUVEGARDES, mode=0o700, exist_ok=True)
            cible = os.path.join(SAUVEGARDES, "push-vapid-%d.json" % int(time.time()))
            shutil.move(P.SECRET, cible)
            os.chmod(cible, 0o600)
            print("clé mise de côté : %s" % cible)
        if os.path.exists(PUBLIQUE):
            os.remove(PUBLIQUE)
            print("clé publique retirée : la page ne propose plus l'activation")
        return 0
    print("usage : push-cles.py --simuler | --appliquer --origine <URL HTTPS> | --retour")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
