#!/usr/bin/env python3
"""saison-suivante-action-test.py (ia-autour-20261225, amélioration 8) : action réelle de la saison suivante et son annulation, HORS LIGNE.
Sonarr, budget et plafond sont des doublures (aucun réseau, aucune recherche) ; le plafond commun est aussi essayé pour de vrai sur un
compteur temporaire. Vérifie aussi que l'automatisme est INACTIF sur la station."""
import datetime, importlib.util, json, os, sys, tempfile, time

PILE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp(prefix="saison-action-")
os.environ.update(INTEL_ETAT=TMP + "/etat", INTEL_SORTIE=TMP + "/intel", PLAFOND_NUIT_ETAT=TMP + "/plafond.json")
os.makedirs(TMP + "/etat")
sys.dont_write_bytecode = True
sys.path[:0] = [os.path.join(PILE, "scripts/intelligence"), os.path.join(PILE, "scripts")]
import saison_suivante as S
import plafond_nuit as P

OK = KO = 0


def v(nom, cond, detail=""):
    global OK, KO
    OK, KO = (OK + 1, KO) if cond else (OK, KO + 1)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or detail == "" else " : %s" % str(detail)[:400]))


M = time.mktime((2026, 12, 25, 15, 0, 0, 0, 0, -1))
NUIT = int(time.mktime((2026, 12, 25, 12, 0, 0, 0, 0, -1)))


class Faux:
    def __init__(self, n_eps=8, plafond_ok=True, budget_ok=True, surveilles=(1, 2)):
        self.appels, self.plafond_ok, self.budget_ok = [], plafond_ok, budget_ok
        self.s = {"id": 7, "tmdbId": 100, "seasons": [{"seasonNumber": 1, "monitored": True}, {"seasonNumber": 2, "monitored": False}]}
        self.eps = [{"id": 200 + i, "seasonNumber": 2, "hasFile": False, "monitored": i in surveilles, "airDateUtc": "2026-11-%02dT20:00:00Z" % (i + 1)} for i in range(n_eps)]

    def serie(self, tmdb):
        return self.s if tmdb == 100 else None

    def episodes(self, sid):
        return self.eps

    def surveiller_saison(self, sid, saison, oui):
        self.appels.append(("saison", saison, oui))
        self.s["seasons"][1]["monitored"] = oui

    def surveiller_episodes(self, eids, oui):
        if eids:
            self.appels.append(("episodes", sorted(eids), oui))
        for e in self.eps:
            if e["id"] in eids:
                e["monitored"] = oui

    def chercher_saison(self, sid, saison):
        self.appels.append(("recherche-saison", saison))

    def chercher_episode(self, eid):
        self.appels.append(("recherche-episode", eid))

    def budget(self, cout):
        self.appels.append(("budget", cout))
        return self.budget_ok

    def reserver(self, cout, motif):
        self.appels.append(("reserve", cout))

    def plafond(self, titre):
        self.appels.append(("plafond", titre))
        return (True, "") if self.plafond_ok else (False, "plafond commun de la nuit : 3 saison(s) sur 3 (classe qualite)")

    def noter_plafond(self, titre):
        self.appels.append(("note", titre))


def plan(anime=False, cle="serie-100", saison=2, nuit=NUIT):
    return [{"cle": cle, "tmdb": 100, "titre": "Série", "saison": saison, "anime": anime, "profil": "parent", "raison": "Parent suit Série et a vu 100 % de la saison 1 ; saison 2 diffusée en entier.",
             "episodes": 8, "nuit": nuit, "methode": "recherche de la saison"}]


v("la station : automatisme INACTIF (aucune clé saison_suivante.active dans les réglages)", S.actif() is False)
f = Faux()
r = S.agir(plan(), f, M, J=[], ecrire=False)
noms = [a[0] for a in f.appels]
v("série : plafond puis budget AVANT toute écriture ; saison surveillée, 8 épisodes surveillés, UNE recherche de saison, plafond noté",
  noms == ["plafond", "budget", "saison", "episodes", "reserve", "recherche-saison", "note"] and f.appels[0][1] == "Série S02" and f.appels[1][1] == 1, f.appels)
v("ligne de journal : demande, raison, état d'avant (saison non surveillée, épisodes 1 et 2 surveillés), annulable, date en nombre",
  len(r) == 1 and r[0]["resultat"] == "demande" and r[0]["annulable"] and isinstance(r[0]["quand"], int) and r[0]["avant"]["saison"] is False
  and sorted(k for k, m in r[0]["avant"]["episodes"].items() if m) == ["201", "202"] and "suit Série" in r[0]["pourquoi"], r)
f2 = Faux()
v("déjà demandée (journal) : rien de plus", S.agir(plan(), f2, M + 3600, J=r, ecrire=False) == [] and not f2.appels)
x = S.annuler("serie-100", 2, f, M + 7200, "parent", J=r, ecrire=False)
v("annulation : chaque épisode retrouve sa surveillance d'avant (1 et 2 gardés), la saison n'est plus surveillée, rien d'autre n'est touché",
  x and x["resultat"] == "annule" and sorted(e["id"] for e in f.eps if e["monitored"]) == [201, 202] and f.s["seasons"][1]["monitored"] is False
  and not [a for a in f.appels[7:] if a[0] not in ("episodes", "saison")], f.appels[7:])
v("annulée : jamais redemandée seule", S.agir(plan(), Faux(), M + 86400, J=r + [x], ecrire=False) == [] and S.annuler("serie-100", 2, Faux(), M, J=r + [x], ecrire=False) is None)
f3 = Faux(plafond_ok=False)
r3 = S.agir(plan(), f3, M, J=[], ecrire=False)
v("plafond commun atteint : refus dit, AUCUNE écriture dans le gestionnaire, aucune recherche", r3[0]["resultat"] == "refus" and "plafond" in r3[0]["pourquoi"] and [a[0] for a in f3.appels] == ["plafond"], f3.appels)
f4 = Faux(budget_ok=False)
r4 = S.agir(plan(), f4, M, J=[], ecrire=False)
v("budget des recherches atteint : refus, aucune écriture", r4[0]["resultat"] == "refus" and "budget" in r4[0]["pourquoi"] and not [a for a in f4.appels if a[0] in ("saison", "episodes", "recherche-saison", "note")])
f5 = Faux(n_eps=30)
r5 = S.agir(plan(anime=True), f5, M, J=[], ecrire=False)
v("animé : jamais de recherche de saison ; 20 recherches d'épisode au plus par passage, budget compté à 20",
  not [a for a in f5.appels if a[0] == "recherche-saison"] and len([a for a in f5.appels if a[0] == "recherche-episode"]) == 20 and ("budget", 20) in f5.appels and r5[0]["methode"] == "épisode par épisode")
v("prévue pour une autre nuit : rien cette nuit", S.agir(plan(nuit=NUIT + 86400), Faux(), M, J=[], ecrire=False) == [])
J3 = [{"resultat": "demande", "cle": "serie-%d" % i, "saison": 1, "quand": int(M) - i * 86400} for i in (1, 2, 3)]
r6 = S.agir(plan(), Faux(), M, J=J3, ecrire=False)
v("3 demandes dans la semaine : la 4e est refusée", r6[0]["resultat"] == "refus" and "semaine" in r6[0]["pourquoi"])
auto = [dict(plan()[0], vu_precedente_pct=100)]
p0 = S.planifier(auto, M, 3, 0, reste_cette_nuit=0)
p1 = S.planifier(auto, M, 3, 0, reste_cette_nuit=1)
v("réservation dans le plafond commun : plus de place cette nuit -> reportée à la nuit suivante", p0[0]["nuit"] == NUIT + 86400 and p1[0]["nuit"] == NUIT, (p0[0]["nuit"], NUIT))

# plafond commun réel, sur un compteur temporaire : la saison est comptée, classe « qualite » (automatique)
ok, _ = P.autoriser(S.FILE, "saison", classe="qualite", titre="Série S02", t=M)
P.noter(S.FILE, "saison", titre="Série S02", classe="qualite", t=M)
e = P.etat_nuit(M)
v("plafond réel (compteur temporaire) : 1 saison comptée, côté automatique", ok and e["saisons"] == 1 and e["automatique"]["saisons"] == 1 and e["manuel"]["titres"] == 0, e)

# journal des décisions : source « saison-suivante », puis journal par nuit
S.ic.ajouter_jsonl(S.JOURNAL, r + r3 + [x])
sp = importlib.util.spec_from_file_location("jd", os.path.join(PILE, "scripts/intelligence/journal-decisions.py"))
jd = importlib.util.module_from_spec(sp)
sp.loader.exec_module(jd)
del jd.L[:]
n = jd.src_saison_suivante(None)
import journal_nuit as JN
cl = [(l["quoi"], JN.classer(l)["effet"], JN.classer(l)["raison"]) for l in jd.L]
v("journal des décisions : 3 lignes de la source « saison-suivante » (demande, report au plafond, annulation), lues par le journal par nuit",
  n == 3 and cl == [("prise", "demande", "suite"), ("report", "laisse", "plafond"), ("choix", "choix", "choix")] and ("saison suivante", jd.src_saison_suivante) in jd.SOURCES, cl)

# rangée : saisons annoncées recoupées de dates.json
dates = {"titres": {"serie-100": {"prochain": {"t": 1800000000, "s": 3, "e": 1, "confiance": "confirmee", "sources": ["sonarr", "tvmaze"]}}},
         "a_venir_connu": [{"sorte": "saison", "cle": "serie-100", "genre": "tv", "tmdb": 100, "titre": "Série", "saison": 3, "t": 1800000000},
                           {"sorte": "saison", "cle": "serie-200", "genre": "tv", "tmdb": 200, "titre": "Autre", "saison": 2, "t": None},
                           {"sorte": "suite", "cle": "film-1", "titre": "Film 2", "t": 1800000000}]}
profils = [{"id": "parent"}, {"id": "enfants", "enfant": True}]
an = S.annoncees(dates, {}, profils, {"parent": {"serie-100", "serie-200"}, "enfants": {"serie-100"}})
v("annoncées : séries suivies seulement, date confirmée par deux sources dite sans réserve, sans date dite, Enfants exclus, « Me prévenir » proposé",
  [x["cle"] for x in an.get("parent", [])] == ["serie-100", "serie-200"] and an["parent"][0]["confiance"] == "confirmee" and "à confirmer" not in an["parent"][0]["phrase"]
  and "sans date" in an["parent"][1]["phrase"] and an["parent"][0]["action"] == "prevenir" and "enfants" not in an, an)
an2 = S.annoncees(dict(dates, titres={}), {}, profils, {"parent": {"serie-100"}})
v("annoncée par une seule source : « (date à confirmer) »", "(date à confirmer)" in an2["parent"][0]["phrase"] and an2["parent"][0]["confiance"] == "une_source")
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
