#!/usr/bin/env python3
"""Essai hors ligne (qualite-lot-20261225 point 3) : durée de la corbeille Radarr / Sonarr lue à UN endroit (qualite_lib.corbeille_jours),
repli 14, le plus court des deux ; « Revenir » (a-choisir.fin_retour) jamais promis après la purge ; plus aucun « 30 jours » de corbeille
dans scripts/qualite. Aucun réseau (lecture simulée)."""
import importlib.util, os, re, sys, time
PILE = "/srv/media-stack"
sys.path.insert(0, PILE + "/scripts/qualite")
import qualite_lib as Q
ok = ko = 0


def verifier(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("  ok  " if c else "  KO  ") + nom + ("" if c else "   %s" % (detail,)))


verifier("Radarr 14, Sonarr 14 : 14", Q.corbeille_jours(lire=lambda s: {"recycleBinCleanupDays": 14}) == 14)
verifier("le plus court des deux (30 et 14 : 14)", Q.corbeille_jours(lire=lambda s: {"recycleBinCleanupDays": 30 if s == "radarr" else 14}) == 14)
verifier("illisible : repli 14", Q.corbeille_jours(lire=lambda s: 1 / 0) == 14 == Q.CORBEILLE_REPLI_JOURS)
verifier("0 (purge désactivée) ignoré : repli 14", Q.corbeille_jours(lire=lambda s: {"recycleBinCleanupDays": 0}) == 14)
os.environ.setdefault("ACH_GARDES_DEUX", "/nonexistent")
sp = importlib.util.spec_from_file_location("ach", PILE + "/scripts/qualite/a-choisir.py"); A = importlib.util.module_from_spec(sp)
try:
    sp.loader.exec_module(A)
    maj = time.mktime((2026, 12, 25, 16, 0, 0, 0, 0, -1))
    fin = A.fin_retour(maj, 14)
    verifier("Revenir : promis jusqu'au 07/01 pour un remplacement du 25/12 (purge au plus tôt le 08/01)",
             time.strftime("%d/%m/%Y", time.localtime(fin)) == "07/01/2027" and fin < maj + 14 * 86400, time.localtime(fin))
except SystemExit:
    verifier("a-choisir importable", False)
reste = []
for n in os.listdir(PILE + "/scripts/qualite"):
    if n.endswith((".py", ".sh")):
        for i, l in enumerate(open(PILE + "/scripts/qualite/" + n, encoding="utf-8", errors="replace"), 1):
            if re.search(r"corbeille[^\n]{0,40}\b30 j", l) and "Trident" not in l:
                reste.append("%s:%d" % (n, i))
verifier("plus aucune corbeille « 30 jours » dans scripts/qualite (hors doublons du Trident)", not reste, reste)
print("corbeille-jours : %d ok, %d KO" % (ok, ko))
sys.exit(1 if ko else 0)
