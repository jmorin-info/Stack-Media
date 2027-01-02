#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""garder-propositions-unite-test.py (existant-v102) : l'unité et la minuterie de garder-propositions.py, fichiers du dépôt seulement.
Horaire hors 01:00-07:00, calcul seul (pas de rapatrier.py, pas d'écriture hors du dossier de données), gardes des disques, bac à sable,
et classement « propre à la station » dans kit.py. Hors ligne. usage : python3 -I garder-propositions-unite-test.py"""
import os, re, sys

RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
lire = lambda p: open(os.path.join(RACINE, p), encoding="utf-8").read()
S, T, K = lire("scripts/media-garder-propositions.service"), lire("scripts/media-garder-propositions.timer"), lire("installation/serveur/kit.py")
sans = lambda t: "\n".join(l for l in t.splitlines() if not l.lstrip().startswith("#"))
S_, T_ = sans(S), sans(T)
ko = 0


def v(nom, cond):
    global ko
    ko += not cond
    print(("  ok   " if cond else "  ÉCHEC ") + nom)


h = re.search(r"^OnCalendar=\S+ (\d\d):(\d\d)", T_, re.M)
v("minuterie quotidienne à heure fixe", bool(h) and "*-*-*" in T_)
v("hors de la nuit 01:00-07:00", bool(h) and not 1 <= int(h.group(1)) < 7)
v("ExecStart = garder-propositions.py --appliquer, rien d'autre", re.findall(r"^ExecStart=(.*)$", S_, re.M) == ["/usr/bin/python3 -I /srv/media-stack/scripts/garder-propositions.py --appliquer"])
v("jamais rapatrier.py, rsync, cp, rm dans l'unité", not re.search(r"rapatrier|rsync|\bcp\b|\brm\b|\bmv\b", S_))
v("écriture limitée au dossier de données de la page", re.findall(r"^ReadWritePaths=(.*)$", S_, re.M) == ["/srv/media-stack/config/demandes/data"] and "ProtectSystem=strict" in S_)
v("gardes trident et pool comme les voisines", "--garde trident" in S_ and "--garde pool" in S_)
v("réseau limité à localhost", "IPAddressAllow=localhost" in S_ and "IPAddressDeny=any" in S_ and "NoNewPrivileges=yes" in S_)
v("échec notifié (OnFailure)", "OnFailure=media-notifier-echec@%n.service" in S_)
v("classée « propre à la station » dans kit.py", '"media-garder-propositions.timer":' in K)
print("garder-propositions-unite : %s" % ("tout est vert" if not ko else "%d ÉCHEC(S)" % ko))
sys.exit(1 if ko else 0)
