#!/usr/bin/env python3
"""Attend (jusqu'à 03:00 du lendemain) que des unités systemd données soient inactives ET que la box soit libre (Player.GetActivePlayers vide
+ System.IdleTime(BOX_IDLE_S, défaut 600), deux contrôles à 20 s d'écart), puis exécute la commande donnée. Lecture seule tant qu'il attend.
usage : kodi-attendre-libre.py [--unite MOTIF]... -- commande args..."""
import datetime, os, subprocess, sys, time
a = sys.argv[1:]; unites = []
while a and a[0] == '--unite': unites.append(a[1]); a = a[2:]
assert a and a[0] == '--' and len(a) > 1, __doc__
cmd = a[1:]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc   # 22/12/2026 : lc.kodi_libre (guide d'exploitation § 4 septies)
IDLE_S = int(os.environ.get('BOX_IDLE_S', '600'))
LIMITE = datetime.datetime.combine(datetime.date.today() + datetime.timedelta(days=1), datetime.time(3, 0))
def log(*x): print(time.strftime('%F %T'), *x, flush=True)
def libre():
    return lc.kodi_libre(IDLE_S)   # aucune lecture (pause comprise) ET System.IdleTime(IDLE_S) ; toute erreur = False
ok = 0
while datetime.datetime.now() < LIMITE:
    if all(subprocess.run(['systemctl', 'is-active', '--quiet', u]).returncode != 0 for u in unites) and libre():
        ok += 1
        if ok >= 2: break
    else: ok = 0
    time.sleep(20)
else:
    log('jamais libre avant la limite : abandon, rien écrit'); sys.exit(3)
log('libre, lancement :', ' '.join(cmd)); sys.exit(subprocess.run(cmd).returncode)
