#!/usr/bin/env python3
"""notifications-centre-test.py (ia-autour-20261225, amélioration 4) : essai hors ligne du centre de notifications
(scripts/intelligence/notifications.py). Données fabriquées, dossiers temporaires, aucun envoi, aucun réseau."""
import json, os, sqlite3, subprocess, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.dirname(os.path.dirname(ICI))
sys.dont_write_bytecode = True
T = tempfile.mkdtemp(prefix="notifs-centre-")
os.environ.update(INTEL_SORTIE=os.path.join(T, "sortie"), INTEL_ETAT=os.path.join(T, "etat"), INTEL_SANS_CHOWN="1",
                  NOTIFS_NTFY_CACHE=os.path.join(T, "cache.db"))
sys.path.insert(0, os.path.join(PILE, "scripts/intelligence"))
import notifications as N

OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = (OK + 1, KO) if cond else (OK, KO + 1)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or not detail else " : %s" % str(detail)[:300]))


M = time.mktime((2026, 12, 25, 15, 0, 0, 0, 0, -1))         # 25/12 15:00, heure locale
H = 3600
PROFILS = [{"id": "parent"}, {"id": "camille"}, {"id": "enfants", "enfant": True}]


def titre(cle, nom, quoi, quand, enfants=False):
    g, n = cle.split("-")
    return {"cle": cle, "titre": nom, "quoi": quoi, "quand": quand, "genre": "movie" if g == "film" else "tv", "tmdb": int(n), "enfants": enfants,
            "phrase": "« %s » est arrivé." % nom}


NOUVEAU = {"sept_jours": {"jours": [{"titres": [
    titre("film-1", "Demandé par Parent", "arrivee", M - 2 * H),
    titre("film-2", "Arrivé tout seul", "arrivee", M - 3 * H),
    titre("film-3", "Montée A", "montee", M - 1 * H), titre("film-4", "Montée B", "montee", M - 2 * H), titre("film-5", "Montée C", "montee", M - 4 * H),
    titre("serie-10", "Série suivie", "episode", M - 5 * H),
    titre("film-6", "Dessin animé", "arrivee", M - 6 * H, enfants=True),
    titre("film-7", "Arrivé la nuit, demandé", "arrivee", M - 14 * H)]}]},          # 25/12 01:00 : heures calmes
    "trente_jours": {"jours": [{"titres": [titre("film-2", "Arrivé tout seul", "arrivee", M - 3 * H),     # recouvre sept_jours
                                           titre("film-8", "Vieux", "arrivee", M - 40 * 86400)]}]}}
FICHES = {"titres": [{"cle": "serie-10", "entame": {"parent": True}}]}
CAL = {"titres": {"serie-11": {"titre": "Suivie par Parent", "genre": "tv", "tmdb": 11, "actions": {"ma_liste": {"parent": True}}},
                  "serie-12": {"titre": "Personne", "genre": "tv", "tmdb": 12, "actions": {}}},
       "evenements": [{"date": "2026-12-24", "cle": "serie-11", "type": "nouvelle_saison", "phrase": "La saison 2 est sortie."}],
       "vues": {"pour_toi_parent": {"sections": [{"id": "passe", "jours": [{"evenements": [0]}]}]}}}
DATES = {"titres": {"serie-11": {"titre": "Suivie par Parent", "genre": "tv", "tmdb": 11, "repousse": {"t_constat": M - H, "detail": "Prochain épisode repoussé au 3 janvier"}},
                    "serie-12": {"titre": "Personne", "genre": "tv", "tmdb": 12, "repousse": {"t_constat": M - H, "detail": "Repoussé"}}},
         "annonces": [{"t_constat": M - 2 * H, "sorte": "suite", "cle": "film-20", "genre": "movie", "tmdb": 20, "titre": "Saga 4", "libelle": "Une suite est annoncée"},
                      {"t_constat": M - 2 * H, "sorte": "saison", "cle": "serie-12", "genre": "tv", "tmdb": 12, "titre": "Personne", "libelle": "Saison 3 annoncée"}]}
DEMANDES = {"parent": {"film-1": "demander", "film-7": "prevenir"}}
PANNES = [{"quand": M - 30 * 60, "titre": "Échec : stack", "phrase": "La pile ne répond plus.", "grave": True}]

J, E = N.calculer(PROFILS, NOUVEAU, CAL, FICHES, PANNES, [], {}, M, {}, DATES, DEMANDES)
ju = {x["titre"]: x for x in J["parent"]["elements"]}
he = {x["titre"]: x for x in J["camille"]["elements"]}
verifier("arrivée demandée par le profil : immédiate (pour_toi)", ju["Demandé par Parent"].get("pour_toi") == "demander" and ju["Demandé par Parent"]["envoi"] == "immediat")
verifier("… la même arrivée pour un autre profil : au résumé", he["Demandé par Parent"]["envoi"] == "resume" and not he["Demandé par Parent"].get("pour_toi"))
verifier("arrivée non demandée : au résumé", ju["Arrivé tout seul"]["envoi"] == "resume")
verifier("arrivée demandée mais pendant les heures calmes : au résumé (rien la nuit)", ju["Arrivé la nuit, demandé"]["envoi"] == "resume")
verifier("sept et trente jours se recouvrent : un seul élément", sum(1 for x in J["parent"]["elements"] if x["titre"] == "Arrivé tout seul") == 1)
verifier("plus de 30 jours : absent", "Vieux" not in ju)
mt = [x for x in J["parent"]["elements"] if x["type"] == "montee"]
verifier("montées de qualité regroupées en un élément par jour, au résumé", len(mt) == 1 and mt[0]["nombre"] == 3 and mt[0]["envoi"] in ("resume", "aucun")
         and "3 titres" in mt[0]["phrase"], mt)
verifier("épisode d'une série que le profil regarde : type episode, immédiat", ju["Série suivie"]["type"] == "episode" and ju["Série suivie"]["envoi"] == "immediat")
verifier("… pour un profil qui ne la regarde pas : une arrivée", he["Série suivie"]["type"] == "arrivee")
verifier("sortie du calendrier « pour toi » (date sans heure annoncée à 09:00)", ju["Suivie par Parent"]["type"] in ("sortie", "date"))
dt = [x for x in J["parent"]["elements"] if x["type"] == "date"]
verifier("« repoussé au… » seulement pour un titre suivi par le profil", [x["cle"] for x in dt] == ["serie-11"] and not any(x["type"] == "date" for x in J["camille"]["elements"]), dt)
an = [(x["cle"], x["envoi"]) for x in J["camille"]["elements"] if x["type"] == "annonce"]
verifier("annonce : suite de saga pour tous les adultes, saison seulement si suivie ; au résumé", an == [("film-20", "resume")], an)
pb = [x for x in J["parent"]["elements"] if x["type"] == "probleme"]
verifier("panne grave : immédiate, champ grave", pb and pb[0]["grave"] and pb[0]["envoi"] == "immediat")
en = J["enfants"]["elements"]
verifier("profil Enfants : seulement le titre pour enfants, ni panne ni annonce adulte", [x["titre"] for x in en if x["type"] != "montee"] == ["Dessin animé"], en)
verifier("ids stables et uniques", len({x["id"] for x in J["parent"]["elements"]}) == len(J["parent"]["elements"]))

# préférences : type coupé, grave passe quand même ; heures calmes changées ; résumé
P = {"parent": {"types": {"probleme": False, "arrivee": False}, "calme": {"debut": "10:00", "fin": "16:00"}, "resume": {"actif": False, "heure": "19:00"}}}
J2, E2 = N.calculer(PROFILS, NOUVEAU, CAL, FICHES, PANNES, [], P, M, {}, DATES, DEMANDES)
x2 = {x["titre"]: x for x in J2["parent"]["elements"]}
verifier("type coupé : envoi « aucun » et hors des non lus", x2["Arrivé tout seul"]["envoi"] == "aucun" and J2["parent"]["non_lus"] < J["parent"]["non_lus"])
verifier("… sauf une panne grave", x2["Échec : stack"]["envoi"] == "immediat")
verifier("heures calmes du profil (10:00-16:00) : l'épisode de 10:00 attend le résumé", x2["Série suivie"]["envoi"] == "resume")
pr = N.preferences("parent", P["parent"])
verifier("bloc résumé lu ; valeur mal formée ignorée", pr["resume"] == {"actif": False, "heure": "19:00"}
         and N.preferences("x", {"resume": {"heure": "25:99"}, "calme": {"debut": "7h"}})["resume"]["heure"] == "07:30")

# décisions « lu »
i1 = ju["Demandé par Parent"]["id"]
D = [{"profil": "parent", "action": "lu", "ids": [i1], "quand": M + 60},
     {"profil": "parent", "action": "tout_lu", "avant": M - 3 * H, "quand": M + 120},
     {"profil": "parent", "action": "non_lu", "ids": [ju["Arrivé tout seul"]["id"]], "quand": M + 180},
     {"profil": "camille", "action": "tout_lu", "avant": M + 10, "quand": M + 10}]
J3, E3 = N.calculer(PROFILS, NOUVEAU, CAL, FICHES, PANNES, D, {}, M + 200, {}, DATES, DEMANDES)
x3 = {x["titre"]: x for x in J3["parent"]["elements"]}
verifier("lu : l'élément est lu et ne sonnerait plus", x3["Demandé par Parent"]["lu"] and not x3["Demandé par Parent"]["sonnerait"])
verifier("tout lu avant une heure : les plus anciens lus, les plus récents non", x3["Série suivie"]["lu"] and not x3["Montées de qualité" if False else "Échec : stack"]["lu"])
verifier("non lu après tout lu : redevient non lu", not x3["Arrivé tout seul"]["lu"])
verifier("les décisions d'un profil ne touchent pas l'autre", J3["camille"]["non_lus"] == 0 and J3["parent"]["non_lus"] > 0)

# simulation de l'envoi : seulement le neuf des 24 h, jamais deux fois
ids = [x["id"] for x in E["parent"]["elements"]]
verifier("simulation : immédiats des dernières 24 h seulement", ids and all(x["envoi"] == "immediat" for x in J["parent"]["elements"] if x["id"] in ids)
         and all(x["quand"] >= M - 86400 for x in E["parent"]["elements"]))
_, E4 = N.calculer(PROFILS, NOUVEAU, CAL, FICHES, PANNES, [], {}, M, {"parent": ids}, DATES, DEMANDES)
verifier("… déjà annoncés : plus rien à envoyer", E4["parent"]["elements"] == [])

# panne lue dans le cache ntfy : politique de lib_commun (une alerte « bilan » n'est pas une panne ; un essai non plus)
c = sqlite3.connect(os.environ["NOTIFS_NTFY_CACHE"])
c.execute("create table messages (time int, title text, message text, priority int, topic text)")
c.executemany("insert into messages values (?,?,?,?,?)", [(int(M - 600), "Échec : stack", "media-demandes ne répond plus", 5, "media"),
                                                         (int(M - 500), "Échec : stack [essai]", "", 5, "media"),
                                                         (int(M - 400), "Échec : stack", "", 5, "media-essai"),
                                                         (int(M - 300), "Nouveautés", "3 films", 3, "media")])
c.commit(); c.close()
pn = N.lire_pannes(M)
verifier("cache ntfy : la vraie panne seulement (ni essai, ni sujet d'essai, ni nouveautés), grave", [(x["titre"], x["grave"]) for x in pn] == [("Échec : stack", True)], pn)

# --appliquer dans des dossiers temporaires (aucun envoi), puis --retour
env = dict(os.environ, INTEL_MAINTENANT=str(int(M)), PYTHONDONTWRITEBYTECODE="1")
r = subprocess.run([sys.executable, "-I", os.path.join(PILE, "scripts/intelligence/notifications.py"), "--appliquer"], env=env, capture_output=True, text=True)
d = os.path.join(T, "sortie/notifications")
verifier("--appliquer écrit journaux, simulation et index ; crée decisions/ et preferences/", r.returncode == 0 and
         all(os.path.exists(os.path.join(d, f)) for f in ("index.json", "parent.json", "a-envoyer-parent.json", "decisions", "preferences")), r.stderr[-300:])
j = json.load(open(os.path.join(d, "parent.json")))
verifier("contrat : champs de chaque élément", all({"id", "type", "titre", "phrase", "cle", "quand", "lu", "nombre", "sonnerait", "envoi"} <= set(x) for x in j["elements"])
         and all(isinstance(x["quand"], int) for x in j["elements"]))
r = subprocess.run([sys.executable, "-I", os.path.join(PILE, "scripts/intelligence/notifications.py"), "--retour"], env=env, capture_output=True, text=True)
verifier("--retour met les journaux de côté", r.returncode == 0 and not os.path.exists(os.path.join(d, "parent.json")))
subprocess.run(["rm", "-rf", T])
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
