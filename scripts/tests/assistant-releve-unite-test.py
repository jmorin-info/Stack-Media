#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assistant-releve-unite-test.py (assistant-v102) : l'unité et la minuterie de releve-assistant.py, fichiers du dépôt seulement. Toutes les 15 minutes,
un seul ExecStart (--appliquer), écriture limitée au dossier de données de la page, aucun réseau, échec notifié, classement dans kit.py, systemd-analyze.
Hors ligne. usage : python3 -I assistant-releve-unite-test.py"""
import os, re, shutil, subprocess, sys

RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
lire = lambda p: open(os.path.join(RACINE, p), encoding="utf-8").read()
S, T, K = lire("scripts/media-assistant-releve.service"), lire("scripts/media-assistant-releve.timer"), lire("installation/serveur/kit.py")
sans = lambda t: "\n".join(l for l in t.splitlines() if not l.lstrip().startswith("#"))
S_, T_ = sans(S), sans(T)
ko = 0


def v(nom, cond):
    global ko
    ko += not cond
    print(("  ok   " if cond else "  ÉCHEC ") + nom)


v("minuterie toutes les 15 minutes", re.findall(r"^OnCalendar=(.*)$", T_, re.M) == ["*:0/15"] and "WantedBy=timers.target" in T_)
v("ExecStart = releve-assistant.py --appliquer, rien d'autre", re.findall(r"^ExecStart=(.*)$", S_, re.M) == ["/usr/bin/python3 -I /srv/media-stack/scripts/assistant_plus/releve-assistant.py --appliquer"])
v("le script existe dans le dépôt", os.path.exists(os.path.join(RACINE, "scripts/assistant_plus/releve-assistant.py")))
v("jamais de copie, suppression ni déplacement dans l'unité", not re.search(r"rapatrier|rsync|\bcp\b|\brm\b|\bmv\b|systemctl", S_))
v("écriture limitée au dossier de données de la page", re.findall(r"^ReadWritePaths=(.*)$", S_, re.M) == ["/srv/media-stack/config/demandes/data"] and "ProtectSystem=strict" in S_)
v("aucun réseau", "RestrictAddressFamilies=AF_UNIX" in S_ and "IPAddressDeny=any" in S_ and "NoNewPrivileges=yes" in S_ and "AF_INET" not in S_)
v("échec notifié (OnFailure)", "OnFailure=media-notifier-echec@%n.service" in S_)
v("bac à sable : dossiers secrets inaccessibles, /tmp privé", "InaccessiblePaths=" in S_ and "PrivateTmp=yes" in S_ and "/srv/autre-service-secrets" in S_)
v("aucun nom de personne ni adresse dans l'unité", not re.search(r"--noms\b|\d+\.\d+\.\d+\.\d+", S_))
v("classée « propre à la station » dans kit.py", '"media-assistant-releve.timer":' in K)
if shutil.which("systemd-analyze"):
    r = subprocess.run(["systemd-analyze", "verify", os.path.join(RACINE, "scripts/media-assistant-releve.service"), os.path.join(RACINE, "scripts/media-assistant-releve.timer")],
                       capture_output=True, text=True)
    dit = [l for l in (r.stdout + r.stderr).splitlines() if l.strip() and "media-notifier-echec" not in l]   # l'unité d'échec est posée sur la station, pas dans cet essai
    v("systemd-analyze verify : rien à redire", not dit and True)
    if dit:
        print("\n".join(dit[:6]))
print("assistant-releve-unite : %s" % ("tout est vert" if not ko else "%d ÉCHEC(S)" % ko))
sys.exit(1 if ko else 0)
