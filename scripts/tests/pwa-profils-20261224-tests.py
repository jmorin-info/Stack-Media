#!/usr/bin/env python3
"""Essais HORS LIGNE des profils du foyer (chantier pwa-suite-20261224) : migration idempotente, règles du registre,
profil actif de la TV (retour à Parent), attribution des séances, vus par profil, profil de données d'une requête.
Aucun réseau, aucune écriture hors d'un dossier temporaire. Usage : python3 -I pwa-profils-20261224-tests.py [DOSSIER_APP]"""
import importlib, json, os, sys, tempfile, types

APP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app")
TMP = tempfile.mkdtemp(prefix="profils-essai-")
os.environ["DEMANDES_ETAT"] = os.path.join(TMP, "etat.db")
os.environ["FOYER_TV_RETOUR_H"] = "6"
sys.path.insert(0, os.path.abspath(APP))
foyer = importlib.import_module("foyer")
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    if cond:
        OK += 1
    else:
        KO += 1
        print("ÉCHEC :", nom)


# 1. migration : registre créé une fois, idempotente, profils du socle
verifier("première migration écrit", foyer.initialiser() is True)
verifier("deuxième migration n'écrit rien", foyer.initialiser() is False)
foyer._CACHE["t"] = 0
verifier("socle : le titulaire et Enfants, aucun autre prénom écrit dans le code", [p["id"] for p in foyer.SOCLE] == ["parent", "enfants"])
# second adulte : créé comme dans la page (nom neutre)
c_, r_ = foyer.modifier({"action": "creer", "nom": "Adulte deux", "couleur": "prune", "enfant": False})
B = r_["profil"]["id"]
foyer._CACHE["t"] = 0
ids = [p["id"] for p in foyer.liste()]
verifier("registre : Parent, Enfants, puis le 2e adulte", ids == ["parent", "enfants", B])
verifier("Enfants est enfant", foyer.enfant("enfants") and not foyer.enfant(B))
verifier("filtre d'le 2e adulte = parent", foyer.filtre(B) == "parent")
verifier("TOUS dynamique", B in foyer.TOUS and len(foyer.TOUS) == 3)

# 2. registre : créer, renommer, couleur, suppression archivée, Parent protégé
c, r = foyer.modifier({"action": "creer", "nom": "Léa", "couleur": "sauge", "enfant": True})
verifier("création", c == 200 and r["profil"]["id"] == "lea" and r["profil"]["enfant"])
c, r = foyer.modifier({"action": "creer", "nom": "léa"})
verifier("nom en double refusé", c == 409)
c, r = foyer.modifier({"action": "creer", "nom": "<b>"})
verifier("nom invalide refusé", c == 400)
c, r = foyer.modifier({"action": "modifier", "id": "lea", "nom": "Léa B.", "couleur": "cuivre"})
verifier("renommer et couleur", c == 200 and foyer.trouver("lea")["nom"] == "Léa B." and foyer.trouver("lea")["couleur"] == "cuivre")
c, r = foyer.modifier({"action": "modifier", "id": "parent", "enfant": True})
verifier("Parent ne devient pas enfant", c == 409)
c, r = foyer.modifier({"action": "supprimer", "id": "parent"})
verifier("Parent non supprimable", c == 409 and foyer.connu("parent"))
foyer.tv_choisir("lea", "essai", t=1000)
c, r = foyer.modifier({"action": "supprimer", "id": "lea"})
d = json.load(open(foyer.chemin("profils.json")))
verifier("suppression = archive", c == 200 and not foyer.connu("lea") and any(a["id"] == "lea" for a in d["archives"]))
verifier("TV rendue à Parent après suppression", foyer.tv_etat()["profil"] == "parent")
c, r = foyer.modifier({"action": "creer", "nom": "Léa"})
verifier("identifiant archivé jamais réutilisé", c == 200 and r["profil"]["id"] == "lea-2")
verifier("migration après création ne réécrit rien", foyer.initialiser() is False)

# 3. profil actif de la TV : règle de retour à Parent (pure)
H = 3600
ch = [{"t": 1000, "profil": B}]
verifier("avant tout choix : parent", foyer.actif_a(500, ch, [])[0] == "parent")
verifier("juste après le choix : 2e adulte", foyer.actif_a(1000 + H, ch, [])[0] == B)
verifier("7 h sans activité : retour parent", foyer.actif_a(1000 + 7 * H, ch, [], 6 * H) == ("parent", True))
se = [(1000 + 5 * H, 1000 + 8 * H)]
verifier("séance qui prolonge : toujours 2e adulte", foyer.actif_a(1000 + 13 * H, ch, se, 6 * H)[0] == B)
verifier("puis 7 h d'inactivité : parent", foyer.actif_a(1000 + 15 * H + 1, ch, se, 6 * H)[0] == "parent")
verifier("séance après 7 h d'inactivité : parent", foyer.actif_a(1000 + 7 * H + 60, ch, [(1000 + 7 * H, 1000 + 8 * H)], 6 * H)[0] == "parent")

# 4. attribution des séances et propriétaires des reprises (pur)
J = [{"debut": 100, "fin": 200, "type": "movie", "tmdb": 1, "termine": True},
     {"debut": 2000, "fin": 2600, "type": "movie", "tmdb": 2, "termine": False, "pos_fin": 600, "duree": 6000},
     {"debut": 2700, "fin": 3000, "type": "episode", "tmdb_serie": 9, "s": 1, "e": 2, "termine": True}]
chg = [{"t": 1500, "profil": B}]
A = foyer.attribuer_journal(J, chg)
verifier("historique d'avant = parent", A[0]["qui"] == "parent")
verifier("séance après choix = 2e adulte", A[1]["qui"] == B and A[2]["qui"] == B)
P = foyer.proprietaires(J, chg)
verifier("reprise du film 2 à 2e adulte", P[("movie", 2)] == B)
verifier("reprise visible pour 2e adulte seulement", foyer.reprise_visible("movie", 2, B, P) and not foyer.reprise_visible("movie", 2, "parent", P))
verifier("titre sans séance : parent et enfants", foyer.reprise_visible("movie", 77, "parent", P) and foyer.reprise_visible("movie", 77, "enfants", P)
         and not foyer.reprise_visible("movie", 77, B, P))
V = foyer.vus_profil(B, J, chg)
verifier("vus du 2e adulte", V.get("tv:9:1:2") == "vu" and V.get("movie:2") == ("encours", 10) and "movie:1" not in V)
verifier("vus de parent (séances d'avant)", foyer.vus_profil("parent", J, chg) == {"movie:1": "vu"})

# 5. marques d'un profil autre que Parent (jamais vers la box)
foyer.marquer(B, "tv", 9, "saison", "vu", 1, None, [(1, 1), (1, 2), (2, 1)])
m = foyer.marques(B)
verifier("marque de saison", m == {"tv:9:1:1": "vu", "tv:9:1:2": "vu"})
try:
    foyer.marquer("parent", "movie", 1, "film", "vu")
    verifier("Parent refusé (il passe par la file Kodi)", False)
except ValueError:
    verifier("Parent refusé (il passe par la file Kodi)", True)

# 6. profil de données d'une requête (en-tête X-Profil + filtre)
class H_:
    def __init__(self, x):
        self.headers = {"X-Profil": x} if x else {}
for entete, impose, filtre, attendu in [(None, None, "parent", "parent"), (B, None, "parent", B), (B, "enfants", "enfants", "enfants"),
                                        ("inconnu", None, "parent", "parent"), ("enfants", None, "enfants", "enfants"), (B, None, "enfants", "enfants"),
                                        ("lea-2", None, "parent", "lea-2")]:
    foyer.debut_requete(H_(entete), impose)
    verifier("donnees(%s, %s, %s)" % (entete, impose, filtre), foyer.donnees(filtre) == attendu)
foyer.debut_requete(H_(None), None)

# 7. demandé par
foyer.noter_demande("movie", 841, B, "Dune")
foyer.noter_demande("movie", 841, "parent", "Dune")
verifier("demandé par : la dernière l'emporte", foyer.demandes_par()[("movie", 841)] == "parent")
verifier("TV : choix d'un profil inconnu refusé", foyer.tv_choisir("personne")[0] == 404)
c, v = foyer.tv_choisir(B, "box")
verifier("TV : choix accepté", c == 200 and v["choisi"] == B and v["par"] == "box")

# 8. /api/* : la box (FOYER_BOX_IP) suit le profil actif de la TV ; les autres clients restent sur Parent ; X-Profil prime
class HA:
    def __init__(self, path, ip, x=None):
        self.path, self.client_address, self.headers = path, (ip, 1234), ({"X-Profil": x} if x else {})
foyer._TVC["v"] = None
foyer.tv_choisir(B, "box", t=int(__import__("time").time()))
foyer.debut_requete(HA("/api/pour-toi?profil=parent", "10.0.0.20"))
verifier("box sans X-Profil : profil de la TV", foyer.donnees("parent") == B and not foyer.api_enfant())
foyer.debut_requete(HA("/api/pour-toi?profil=parent", "172.18.0.1"))
verifier("script de la station : Parent", foyer.donnees("parent") == "parent")
foyer.debut_requete(HA("/api/ma-liste", "10.0.0.20", "parent"))
verifier("box avec X-Profil : X-Profil prime", foyer.donnees("parent") == "parent")
foyer.tv_choisir("enfants", "box-auto", t=int(__import__("time").time()))
foyer.debut_requete(HA("/api/pour-toi", "10.0.0.20"))
verifier("TV sur Enfants : filtre Enfants imposé à /api", foyer.api_enfant() and foyer.donnees("enfants") == "enfants")
v = foyer.tv_vue()
verifier("box-auto = par défaut", v["par"] == "box-auto" and v["par_defaut"] is True and v["retour_auto"] is False)
foyer.debut_requete(HA("/api/tv/profil", "10.0.0.20"))
verifier("/api/tv/profil n'est pas filtré", not foyer.api_enfant())
verifier("personne n'a choisi : retour_auto vrai", foyer.actif_a(10, [], []) == ("parent", True))

# 9. règles d'attribution (Série exemple -> le 2e adulte) : défaut seulement, choix explicite prioritaire, futur, relevé, reprises
R = [{"genre": "tv", "tmdb": 90001, "de": "parent", "vers": B, "pose": 5000, "futur": True}]
Jg = [{"debut": 1000, "fin": 1500, "type": "episode", "tmdb_serie": 90001, "s": 1, "e": 1, "termine": True},
      {"debut": 2000, "fin": 2500, "type": "episode", "tmdb_serie": 99, "s": 1, "e": 1, "termine": True},
      {"debut": 3000, "fin": 3500, "type": "episode", "tmdb_serie": 90001, "s": 1, "e": 2, "termine": True},
      {"debut": 6000, "fin": 6500, "type": "episode", "tmdb_serie": 90001, "s": 1, "e": 3, "termine": True}]
ch = [{"t": 2900, "profil": "parent", "par": "box"}]
q = {x["debut"]: x["qui"] for x in foyer.attribuer_journal(Jg, ch, R)}
verifier("règle : séance par défaut -> 2e adulte", q[1000] == B)
verifier("règle : autre série reste à parent", q[2000] == "parent")
verifier("règle : choix explicite de Parent sur la TV l'emporte", q[3000] == "parent")
verifier("règle : choix explicite encore actif à 6000", q[6000] == "parent")
verifier("règle avec futur : séance après la pose, sans choix -> 2e adulte", {x["debut"]: x["qui"] for x in foyer.attribuer_journal(Jg, [], R)}[6000] == B)
q2 = {x["debut"]: x["qui"] for x in foyer.attribuer_journal(Jg, [], [dict(R[0], futur=False)])}
verifier("règle sans futur : avant la pose seulement", q2[1000] == B and q2[6000] == "parent")
q3 = {x["debut"]: x["qui"] for x in foyer.attribuer_journal(Jg, [{"t": 2900, "profil": "parent", "par": "box-auto"}], R)}
verifier("box-auto compte comme défaut", q3[3000] == B)
verifier("sans règle : rien ne change", all(x["qui"] == "parent" for x in foyer.attribuer_journal(Jg, [], [])))
foyer.regles = lambda: R
verifier("propriétaire du relevé : 2e adulte", foyer.proprietaire_defaut("tv", 90001) == B and foyer.proprietaire_defaut("tv", 99) == "parent")
verifier("reprise sans séance : à 2e adulte, pas à parent ni enfants",
         foyer.reprise_visible("tv", 90001, B, {}) and not foyer.reprise_visible("tv", 90001, "parent", {}) and not foyer.reprise_visible("tv", 90001, "enfants", {}))
verifier("reprise sans règle : parent et enfants comme avant", foyer.reprise_visible("tv", 99, "parent", {}) and foyer.reprise_visible("tv", 99, "enfants", {}))

# 10. bilan-profils : « Me prévenir » par profil, demandeur, temps de la semaine
foyer.noter_demande("movie", 11, B, "Film A", "prevenir")
foyer.noter_demande("movie", 12, "parent", "Film B", "demander")
pv = foyer.prevenir_par()
verifier("Me prévenir noté pour 2e adulte seulement", [x["tmdb"] for x in pv.get(B, [])] == [11] and "parent" not in pv)
verifier("demandé par : les deux sortes comptent", foyer.demandes_par().get(("movie", 11)) == B and foyer.demandes_par().get(("movie", 12)) == "parent")
import datetime as _dt
retro_f = types.ModuleType("retro")
retro_f.evenements = lambda: ([{"date": _dt.date(2026, 12, 21), "qui": B, "min": 45.4, "type": "episode"},
                               {"date": _dt.date(2026, 12, 24), "qui": "parent", "min": 120, "type": "movie"},
                               {"date": _dt.date(2026, 12, 14), "qui": "parent", "min": 60, "type": "movie"}], None, {}, {}, {})
sys.modules["retro"] = retro_f
sm = foyer.semaine("2026-W52")
verifier("semaine 52 : 2e adulte 45 min, parent 1 film (la semaine 50 exclue)", sm["profils"].get(B, {}).get("minutes") == 45 and sm["profils"]["parent"]["films"] == 1 and sm["profils"]["parent"]["minutes"] == 120)
try:
    foyer.semaine("2026-52"); verifier("semaine mal écrite refusée", False)
except ValueError:
    verifier("semaine mal écrite refusée", True)

# 11. « Disponible » adressé (bilan-profils § 7.1/7.7) : ntfy_regroupe extrait de serveur.py, ntfy et nuit_calme factices, rien d'envoyé
import re as _re, secrets as _sec, threading as _th, time
_src = open(os.path.join(APP, "serveur.py"), encoding="utf-8").read()
_m = _re.search(r"^RAFALE_S = .*?(?=^def actions_disponible)", _src, _re.S | _re.M)
_E = []
_nc = types.SimpleNamespace(SUJET_NUIT="media-nuit", sujet_demande=lambda sorte, genre, tmdb: {("movie", 603): "media-" + B, ("movie", 604): "media-nuit"}.get((genre, tmdb)))
_G = {"ntfy": lambda *a, **k: _E.append(k), "time": time, "threading": _th, "secrets": _sec, "nuit_calme": _nc}
exec(_m.group(0), _G)
_G["ntfy_regroupe"]("Disponible", "movie", 1, "Matrix", "", ["x"], tmdb=603)
verifier("Disponible : sujet du demandeur abonné, TMDb dans la suite, pas « -nuit »", _E[-1]["topic"] == "media-" + B and _E[-1]["suite"].startswith("dem-m603-") and not _E[-1]["suite"].endswith("-nuit"))
_G["ntfy_regroupe"]("Disponible", "movie", 2, "Matrix 2", "", ["x"], tmdb=604)
verifier("la nuit : sujet de nuit et suite « -nuit »", _E[-1]["topic"] == "media-nuit" and _E[-1]["suite"].endswith("-nuit"))
_G["ntfy_regroupe"]("Disponible", "movie", 3, "Inconnu", "", ["x"], tmdb=999)
verifier("demandeur inconnu ou non abonné : sujet commun (None), comme avant", _E[-1]["topic"] is None)
_G["nuit_calme"] = None
_G["ntfy_regroupe"]("Disponible", "tv", 4, "Série", "S01E01", ["x"])
verifier("sans nuit_calme ni TMDb : sujet commun, suite dem-t0-", _E[-1]["topic"] is None and _E[-1]["suite"].startswith("dem-t0-"))

print("profils : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
