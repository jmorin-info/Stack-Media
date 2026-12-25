#!/usr/bin/env python3
"""sonarr-memoire-test.py (environnement-20261225) : scripts/sonarr-memoire-nuit.py hors ligne. Gardes, Docker, systemctl et l'horloge
sont remplacés : aucun conteneur touché, aucun appel réseau. Vérifie : voie libre -> recrée une fois ; prise en cours -> attend puis renonce
à la fin de la fenêtre (ligne du bilan) ; verrou de qualité tenu -> n'agit pas ; déjà à la bonne limite -> rien ; minuterie désactivée."""
import fcntl, importlib.util, json, os, sys, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
N, ECHECS = [0], []


def verifier(nom, ok):
    N[0] += 1
    print(("ok    " if ok else "ÉCHEC ") + nom)
    if not ok:
        ECHECS.append(nom)


with tempfile.TemporaryDirectory() as t:
    os.environ.update(SM_ETAT=t, SM_PAS_S="1", SM_SANS_DOCKER="1")
    sp = importlib.util.spec_from_file_location("sm", os.path.join(os.path.dirname(ICI), "sonarr-memoire-nuit.py"))
    sm = importlib.util.module_from_spec(sp); sp.loader.exec_module(sm)
    sm.VERROU = os.path.join(t, "ameliorer.lock")
    sm.log = lambda m: None
    appels = {"recreer": 0, "desactiver": 0}
    sm.recreer = lambda: (appels.__setitem__("recreer", appels["recreer"] + 1), (True, "essai"))[1]
    sm.desactiver = lambda: appels.__setitem__("desactiver", appels["desactiver"] + 1)
    sm.limite_voulue = lambda: 4 * 1024 ** 3
    etat = lambda: json.load(open(os.path.join(t, "etat.json")))
    import datetime
    maintenant = datetime.datetime.now()
    fen = lambda a, b: (setattr(sm, "DEBUT", (maintenant + datetime.timedelta(minutes=a)).strftime("%H:%M")),
                        setattr(sm, "FIN", (maintenant + datetime.timedelta(minutes=b)).strftime("%H:%M")))

    # 1. voie libre, dans la fenêtre
    fen(-1, 2); sm.gardes = lambda: []
    verifier("voie libre : code 0", sm.appliquer() == 0)
    verifier("voie libre : recréé une fois, minuterie désactivée", appels == {"recreer": 1, "desactiver": 1})
    verifier("voie libre : état « fait », ligne du bilan « portée à 4 Go »", etat()["etat"] == "fait" and "portée à 4 Go" in etat()["ligne_bilan"])

    # 2. prise en cours jusqu'à la fin de la fenêtre : renonce (fenêtre finissant dans moins d'une minute)
    appels.update(recreer=0, desactiver=0)
    sm.FIN = (datetime.datetime.now() + datetime.timedelta(seconds=3)).strftime("%H:%M:%S")
    sm.hm = (lambda orig: (lambda s: orig(s) if s.count(":") == 1 else datetime.datetime.combine(datetime.date.today(), datetime.time.fromisoformat(s))))(sm.hm)
    sm.gardes = lambda: ["1 prise(s) ou import(s) en cours dans Sonarr"]
    verifier("prise en cours : code 0", sm.appliquer() == 0)
    verifier("prise en cours : rien recréé, minuterie désactivée", appels == {"recreer": 0, "desactiver": 1})
    verifier("prise en cours : état « renonce », raison dite au bilan", etat()["etat"] == "renonce" and "prise(s) ou import(s)" in etat()["ligne_bilan"]
             and "rien n'a été touché" in etat()["ligne_bilan"])

    # 3. verrou de qualité tenu : n'agit pas
    appels.update(recreer=0, desactiver=0)
    sm.FIN = (datetime.datetime.now() + datetime.timedelta(seconds=3)).strftime("%H:%M:%S")
    sm.gardes = lambda: []
    with open(sm.VERROU, "a") as v:
        fcntl.flock(v, fcntl.LOCK_EX)
        import subprocess
        code = subprocess.run([sys.executable, "-I", "-c", "import sys,importlib.util as u,os,datetime as d\n"
                               "s=u.spec_from_file_location('sm',sys.argv[1]);m=u.module_from_spec(s);s.loader.exec_module(m)\n"
                               "m.VERROU=sys.argv[2];m.log=lambda x:None;m.gardes=lambda:[];m.recreer=lambda:(_ for _ in ()).throw(SystemExit(9))\n"
                               "m.desactiver=lambda:None;m.limite_voulue=lambda:4*1024**3\n"
                               "f=d.datetime.now()+d.timedelta(seconds=3);m.hm=lambda x:(d.datetime.now()-d.timedelta(minutes=1)) if x==m.DEBUT else f\n"
                               "sys.exit(m.appliquer())", os.path.join(os.path.dirname(ICI), "sonarr-memoire-nuit.py"), sm.VERROU],
                              env=dict(os.environ), capture_output=True, text=True).returncode
    verifier("verrou de qualité tenu : pas de recréation (code 0)", code == 0)
    verifier("verrou de qualité tenu : renonce en le disant", etat()["etat"] == "renonce" and "verrou" in etat()["ligne_bilan"])

    # 4. après la fenêtre : rien
    appels.update(recreer=0, desactiver=0)
    fen(-120, -60)
    sm.hm = lambda s: (maintenant - datetime.timedelta(minutes=120)) if s == sm.DEBUT else (maintenant - datetime.timedelta(minutes=60))
    verifier("hors fenêtre : code 0, rien recréé", sm.appliquer() == 0 and appels["recreer"] == 0 and etat()["etat"] == "hors-fenetre")

    # 5. déjà à la bonne limite
    os.environ.pop("SM_SANS_DOCKER")
    sm.limite_actuelle = lambda: 4 * 1024 ** 3
    appels.update(recreer=0, desactiver=0)
    verifier("déjà à 4 Go : rien recréé, pas de ligne au bilan", sm.appliquer() == 0 and appels["recreer"] == 0 and etat()["ligne_bilan"] is None)

print("=> %d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
