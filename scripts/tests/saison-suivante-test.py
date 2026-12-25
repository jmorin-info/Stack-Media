#!/usr/bin/env python3
"""saison-suivante-test.py (ia-autour-20261225, amélioration 5) : essai hors ligne des règles de la saison suivante (SIMULATION).
Données fabriquées, fonctions pures de scripts/intelligence/saison_suivante.py ; rien n'est demandé, aucun réseau."""
import datetime, os, sys, time

PILE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(PILE, "scripts/intelligence"))
import saison_suivante as S

OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = (OK + 1, KO) if cond else (OK, KO + 1)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or not detail else " : %s" % str(detail)[:300]))


M = time.mktime((2026, 12, 25, 15, 0, 0, 0, 0, -1))
HIER = datetime.date(2026, 12, 24)
VIEUX = datetime.date(2026, 10, 1)


def serie(tmdb, titre, s1_disque=10, s2=(10, 10, 0, 0), anime=False):
    """s2 = (total, diffusés, sur disque, surveillés)."""
    sa = {1: {"total": 10, "diffuses": 10, "sur_disque": s1_disque, "surveilles": 10}}
    if s2:
        sa[2] = dict(zip(("total", "diffuses", "sur_disque", "surveilles"), s2))
    return {"tmdb": tmdb, "titre": titre, "anime": anime, "profil_qualite": 4, "saisons": sa}


SERIES = [serie(1, "Suivie 90 %"), serie(2, "Vue à 50 %"), serie(3, "Plus regardée"), serie(4, "S2 en cours", s2=(10, 3, 0, 0)),
          serie(5, "S2 pas diffusée", s2=(10, 0, 0, 0)), serie(6, "Déjà surveillée", s2=(10, 10, 0, 10)), serie(7, "Animé", s2=(24, 24, 0, 0), anime=True),
          serie(8, "S2 déjà là", s2=(10, 10, 10, 10)), serie(9, "Me prévenir"), serie(10, "Enfants seulement")]
par, quand = {"parent": {}, "camille": {}, "enfants": {}}, {}


def voir(pid, tmdb, n, q):
    for e in range(1, n + 1):
        k = "tv:%d:1:%d" % (tmdb, e)
        par[pid][k] = "vu"
        quand[(pid, k)] = q


voir("parent", 1, 9, HIER); voir("parent", 2, 5, HIER); voir("parent", 3, 10, VIEUX); voir("parent", 4, 10, HIER)
voir("parent", 5, 10, HIER); voir("parent", 6, 10, HIER); voir("parent", 7, 10, HIER); voir("parent", 8, 10, HIER)
voir("camille", 9, 9, VIEUX); voir("camille", 1, 10, HIER); voir("enfants", 10, 10, HIER)
PROFILS = [{"id": "parent"}, {"id": "camille"}, {"id": "enfants", "enfant": True}]
props, auto, suivies = S.candidats(SERIES, PROFILS, par, quand, {("camille", 9)}, M)
pj = {x["titre"]: x for x in props["parent"]}
verifier("suivie, saison 1 vue à 90 %, saison 2 diffusée : demande automatique", pj["Suivie 90 %"]["auto"])
verifier("saison précédente vue à 50 % : proposée seulement", not pj["Vue à 50 %"]["auto"] and "80" in pj["Vue à 50 %"]["pourquoi_pas_auto"])
verifier("plus d'épisode vu depuis 30 jours : proposée seulement", not pj["Plus regardée"]["auto"])
verifier("saison en cours de diffusion : éligible, dite « en cours »", pj["S2 en cours"]["auto"] and "en cours" in pj["S2 en cours"]["phrase"])
verifier("saison pas encore diffusée : ni proposée ni demandée", "S2 pas diffusée" not in pj)
verifier("Sonarr la surveille déjà : pas de demande", not pj["Déjà surveillée"]["auto"])
verifier("saison déjà sur le disque : rien", "S2 déjà là" not in pj)
verifier("« Me prévenir » vaut suivi (Camille)", {x["titre"]: x for x in props["camille"]}["Me prévenir"]["auto"])
verifier("profil Enfants : jamais de proposition ni de demande", props["enfants"] == [] and not any(a["profil"] == "enfants" for a in auto))
verifier("série suivie par deux profils : une seule demande", sum(1 for a in auto if a["tmdb"] == 1) == 1)
verifier("chaque demande a sa raison en phrase", all("a vu" in a["raison"] for a in auto))
plan = S.planifier(auto, M, 3)
faits = [x for x in plan if x["nuit"]]
verifier("plafonds : au plus 1 par nuit et 3 sur la semaine", len(faits) == 3 and len({x["nuit"] for x in faits}) == 3
         and all(x.get("refus") for x in plan if not x["nuit"]), [(x["titre"], x.get("nuit_texte"), x.get("refus")) for x in plan])
an = next(x for x in plan if x["titre"] == "Animé")
verifier("animé : épisode par épisode, 1 requête par épisode",
         (an.get("methode", "").startswith("épisode par épisode") and an["requetes_indexeurs"] == 24) or "plafond" in (an.get("refus") or ""), an)
verifier("décision écrite au journal, annulable, date en nombre", all(isinstance(x["decision"]["quand"], int) and x["decision"]["annulable"] for x in faits))
verifier("plafond commun à 0 : rien", all(not x["nuit"] for x in S.planifier(auto, M, 0)))
verifier("3 déjà demandées cette semaine : rien de plus", all(not x["nuit"] for x in S.planifier(auto, M, 3, deja_semaine=3)))
ann = S.annoncees({"a_venir_connu": [{"sorte": "saison", "cle": "serie-3", "titre": "Plus regardée", "saison": 2, "t": M + 86400 * 30},
                                     {"sorte": "saison", "cle": "serie-99", "titre": "Inconnue", "saison": 4, "t": M}]}, props, PROFILS, suivies)
verifier("saison annoncée : proposée aux profils qui suivent, jamais demandée", [x["cle"] for x in ann.get("parent", [])] == ["serie-3"] and "camille" not in ann, ann)
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
