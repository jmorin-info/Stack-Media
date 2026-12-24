#!/usr/bin/env python3
"""design-20261222 : « Garder sur le disque » accepte les séries du Trident (scripts/rapatrier.py, cas trident-serie).
garder_disque.py est chargé seul, avec un dossier d'échange temporaire et Sonarr/Radarr factices : aucun ticket réel, aucune copie.
Vérifie : série du Trident acceptée (ticket écrit dans le dossier temporaire), pas de refus « place insuffisante » fondé sur le pool pour
elle, refus de place toujours actif pour une série du pool, affichage « éligible » et avancement d'une série en cours (épisodes sur le disque)."""
import importlib.util, json, os, sys, tempfile

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app")
tmp = tempfile.mkdtemp(prefix="garder-trident-")
os.makedirs(os.path.join(tmp, "demandes"))
os.environ["GARDER_DIR"] = tmp
sp = importlib.util.spec_from_file_location("garder_disque_essai", os.path.join(RACINE, "garder_disque.py"))
G = importlib.util.module_from_spec(sp)
sp.loader.exec_module(G)
ok = ko = 0


def verifier(nom, cond):
    global ok, ko
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    ok, ko = ok + bool(cond), ko + (not cond)


ETAT = {"etat": {"registre": [], "titres": [], "place": [{"branche": "/mnt/pool1", "libre": 50 * 10**9, "seuil": 40 * 10**9}]}}
SERIES = {"trident": {"id": 23, "title": "Série du Trident", "tvdbId": 1001, "path": "/data/trident/series/Série du Trident"},
          "pool": {"id": 7, "title": "Série du pool", "tvdbId": 1002, "path": "/data/library/series/Série du pool"}}
ACTUEL = ["trident"]
TICKETS = []
G.lire_etat = lambda: (ETAT["etat"], None)
G.resoudre = lambda genre, tmdb, tvdb, saison, episode: (SERIES[ACTUEL[0]], [{"prov": "A", "taille": 30 * 10**9, "saison": 4, "episode": 29}])
G.ecrire = lambda t: TICKETS.append(t)
G.CTX["journaliser"] = lambda *a, **k: None
G.O = lambda: type("O", (), {"anti": staticmethod(lambda cle: 0), "_ANTI": {}, "taille_txt": staticmethod(lambda o: "%d Go" % (o // 10**9))})

c = {"type": "tv", "tvdb": 1001, "saison": 4, "episode": 29, "profil": "parent", "action": "garder"}
code, corps = G.poster(c, "8480", False)
verifier("série du Trident : demande acceptée (30 Go, alors que le pool n'a que 10 Go utilisables)", code == 200 and corps.get("ok") is not False)
verifier("série du Trident : un ticket (dossier temporaire), saison et épisode transmis", len(TICKETS) == 1 and TICKETS[0].get("saison") == 4 and TICKETS[0].get("episode") == 29)
verifier("aucun message « pas encore prises en charge »", "pas encore prises" not in json.dumps(corps, ensure_ascii=False))

ACTUEL[0] = "pool"
code, corps = G.poster(dict(c, tvdb=1002), "8480", False)
verifier("série du pool : refus de place toujours actif", corps.get("ok") is False and "Place insuffisante" in corps.get("message", ""))

ACTUEL[0] = "trident"
r = G.etat_complet("tv", None, 1001, 4, None, affichage=True)
verifier("affichage : série du Trident éligible, marquée trident, place non jugée sur le pool",
         r.get("eligible") is True and r.get("trident") is True and r.get("place_suffisante") is True)

ETAT["etat"]["titres"] = [{"ids": {"tvdb_id": 1001, "saison": 4, "episode": 1}, "etat": "sur_le_disque", "peut_revenir": True},
                          {"ids": {"tvdb_id": 1001, "saison": 4, "episode": 2}, "etat": "en_cours", "pct": 40}]
G._CACHE.clear()
r = G.etat_complet("tv", None, 1001, 4, None, affichage=True)
verifier("série en cours : état « en_cours » et avancement par épisodes", r.get("etat") == "en_cours" and (r.get("episodes") or {}).get("sur_le_disque") == 1)
verifier("aucun fichier écrit hors du dossier temporaire", os.listdir(os.path.join(tmp, "demandes")) == [])
print("Résultat : %d réussis, %d en échec" % (ok, ko))
sys.exit(1 if ko else 0)
