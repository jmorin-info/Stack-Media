#!/usr/bin/env python3
"""design-20261222 (D7) : regroupement des notifications « Téléchargement lancé » / « Disponible » (serveur.py, ntfy_regroupe).
Le code de ntfy_regroupe est extrait de serveur.py et exécuté avec un ntfy factice : aucun envoi réel, aucun import du serveur.
Vérifie : une suite (sequence_id) par titre et par sorte, des messages qui s'accumulent au lieu de se doubler, une nouvelle suite
après la fenêtre de 5 min, des titres différents jamais mélangés."""
import os, re, secrets, sys, threading, time

SRV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app", "serveur.py")
src = open(SRV, encoding="utf-8").read()
m = re.search(r"^RAFALE_S = .*?(?=^def actions_disponible)", src, re.S | re.M)
assert m, "ntfy_regroupe introuvable dans serveur.py"
ENVOIS = []


def ntfy(titre, message, genre_tags, poster="", actions=None, priorite=3, clic="", suite="", topic=None):   # pwa-qualite-20261223 : sujet de nuit
    ENVOIS.append({"titre": titre, "message": message, "suite": suite, "actions": actions})


horloge = [1000.0]
faux_time = type("T", (), {"time": staticmethod(lambda: horloge[0])})
G = {"ntfy": ntfy, "time": faux_time, "threading": threading, "secrets": secrets}
exec(m.group(0), G)
ok = ko = 0


def verifier(nom, cond):
    global ok, ko
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    ok, ko = ok + bool(cond), ko + (not cond)


R = G["ntfy_regroupe"]
R("Téléchargement lancé", "tv", 1, "Hanna", "S01E01 (1080p)", ["inbox_tray"])
verifier("premier envoi : message simple", ENVOIS[-1]["message"] == "Hanna : S01E01 (1080p)" and ENVOIS[-1]["suite"])
s1 = ENVOIS[-1]["suite"]
horloge[0] += 60
R("Téléchargement lancé", "tv", 1, "Hanna", "S01E02 (1080p)", ["inbox_tray"])
verifier("deuxième envoi dans les 5 min : même suite (remplace la notification)", ENVOIS[-1]["suite"] == s1)
verifier("deuxième envoi : les deux épisodes listés", "2 envois" in ENVOIS[-1]["message"] and "S01E01" in ENVOIS[-1]["message"] and "S01E02" in ENVOIS[-1]["message"])
R("Téléchargement lancé", "tv", 2, "Dark", "S01E01", ["inbox_tray"])
verifier("autre titre : autre suite", ENVOIS[-1]["suite"] != s1 and ENVOIS[-1]["message"] == "Dark : S01E01")
R("Disponible", "tv", 1, "Hanna", "S01E01", ["white_check_mark"], actions=[{"a": 1}])
verifier("autre sorte (Disponible) : autre suite, texte « est disponible »", ENVOIS[-1]["suite"] != s1 and ENVOIS[-1]["message"].startswith("Hanna est disponible (S01E01). Tu peux le regarder") and ENVOIS[-1]["actions"])
R("Disponible", "movie", 9, "Dune", "", ["white_check_mark"])
verifier("film disponible : « Dune est disponible. … Rien à faire. »", ENVOIS[-1]["message"] == "Dune est disponible. Tu peux le regarder sur la TV ou sur ton téléphone. Rien à faire.")   # pwa-design-20261223b : texte de la politique notifs-20261223
R("Téléchargement lancé", "movie", 9, "Dune", "(2160p)", ["inbox_tray"])
verifier("film lancé : « Dune (2160p) »", ENVOIS[-1]["message"] == "Dune (2160p)")
horloge[0] += 301
R("Téléchargement lancé", "tv", 1, "Hanna", "S01E03", ["inbox_tray"])
verifier("après 5 min de calme : nouvelle suite, message simple", ENVOIS[-1]["suite"] != s1 and ENVOIS[-1]["message"] == "Hanna : S01E03")
R("Téléchargement lancé", "tv", 1, "Hanna", "S01E03", ["inbox_tray"])
verifier("même ligne répétée : pas de doublon dans la liste", ENVOIS[-1]["message"] == "Hanna : S01E03")
verifier("aucun envoi réel (ntfy factice seulement)", len(ENVOIS) == 8)
print("Résultat : %d réussis, %d en échec" % (ok, ko))
sys.exit(1 if ko else 0)
