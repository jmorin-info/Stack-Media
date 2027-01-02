#!/usr/bin/env python3
"""journal-nuit-test.py (ia-autour-20261225, amélioration 7) : journal par nuit des décisions, hors ligne, dans un dossier temporaire.
Nuit de 12:00 à 12:00, « pourquoi » déduit à la lecture, mesures à part, résumé en phrases sans nom d'outil, cumul, 30 nuits, dates en nombre,
élément « nuit » du centre de notifications (adultes, résumé du matin, jamais une sonnerie), compteur lisible du plafond de nuit."""
import datetime, json, os, sys, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.dirname(os.path.dirname(ICI))
TMP = tempfile.mkdtemp(prefix="journal-nuit-")
os.environ.update(INTEL_SORTIE=TMP + "/intel", INTEL_ETAT=TMP + "/etat", PLAFOND_NUIT_ETAT=TMP + "/plafond.json", PLAFOND_NUIT_RAPATRIEMENT=TMP + "/rapat.json")
sys.dont_write_bytecode = True
sys.path[:0] = [os.path.join(PILE, "scripts", "intelligence"), os.path.join(PILE, "scripts")]
import journal_nuit as J
import notifications as N
import plafond_nuit as P

OK = KO = 0


def v(nom, cond, detail=""):
    global OK, KO
    OK, KO = (OK + 1, KO) if cond else (OK, KO + 1)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or detail == "" else " : %s" % str(detail)[:500]))


def t(j, h, m=0):
    return int(datetime.datetime(2026, 12, j, h, m).timestamp())


def l(cle, quand, quoi, pourquoi="", regle="", source="s", titre="T", mesure=""):
    return {"cle": cle, "titre": titre, "quand": quand, "quoi": quoi, "pourquoi": pourquoi, "regle": regle, "mesure": mesure, "source": source, "ligne": ""}


v("11:59 appartient à la nuit de la veille, 12:00 à celle du jour", J.nuit_de(t(24, 11, 59))[0] == "2026-12-23" and J.nuit_de(t(24, 12))[0] == "2026-12-24"
  and J.nuit_de(t(25, 3))[0] == "2026-12-24" and J.nuit_de(t(24, 12))[1] == t(24, 12))
L = [l("film-1", t(24, 23), "remplace", "SDTV → X.2160p.REMUX (C411 (Prowlarr))", "meilleure version : palier 5 → 92", "etat.db/remplacements"),
     l("film-1", t(24, 22), "prise", "envoi au débrideur : envoyee", "", "etat.db/tentatives"),
     l("film-2", t(25, 1), "remplace", "Unknown (und) → Y.MULTI.VFF.1080p (eng+fre, C411)", "langue de la maison (vague 1)", "remplacements-langue/journal"),
     l("serie-3", t(25, 2), "prise", "Envoyé : S02 aucun fichier -> 2160p Remux DV", "saison récente", "series-montee.json"),
     l("serie-4", t(25, 2), "prepare", "recherche des sous-titres français de S01E22 (Bazarr)", "suite de ce qu'on regarde", "preparer-suite"),
     l("serie-5", t(25, 2), "prepare", "recherche de l'épisode S02E01 (Sonarr, épisode seul)", "suite de ce qu'on regarde", "preparer-suite"),
     l("serie-6", t(25, 2), "prepare", "recherche des sous-titres français de S01E02 (Bazarr)", "suite de ce qu'on regarde", "preparer-suite"),
     l("serie-7", t(25, 2), "prepare", "recherche des sous-titres français de S03E02 (Bazarr)", "suite de ce qu'on regarde", "preparer-suite"),
     l("film-8", t(25, 3), "report", "file-remux (film) : 31 Go demandés, il reste 20 Go sur 400", "plafond commun de la nuit (config/plafond-nuit.json)", "plafond-nuit-etat.json"),
     l("film-9", t(25, 3), "report", "une meilleure version existe mais n'est pas dans le cache du débrideur", "audit de qualité", "etat.db/audit"),
     l("film-9", t(25, 4), "report", "une meilleure version existe mais n'est pas dans le cache du débrideur", "audit de qualité", "etat.db/audit"),
     l("film-10", t(25, 3), "prise", "envoi au débrideur : son-animation-refus VF pas meilleure (EAC3 contre EAC3)", "", "etat.db/tentatives"),
     l("film-11", t(25, 3), "a_choisir", "1080p contre 4K. Tu gagnes… Tu perds…", "protections de l'audit d'expert", "a-choisir.json"),
     l("serie-12", t(25, 5), "attente", "Plafond commun de la nuit : 2 saison(s) sur 1 (classe qualite) : nouvel essai plus tard.", "saison récente", "series-montee.json"),
     l("film-13", t(25, 5), "mesure", "version lue chez le débrideur avant la prise", "mesure avant prise", "mesure-avant-prise", mesure="3840x2160"),
     l("film-14", t(25, 5), "attente", "en file (motif qualite, priorité 0)", "file des remux", "file-remux.json"),
     l("film-15", t(25, 5), "au_mieux", "aucune version meilleure trouvée chez les indexeurs", "audit de qualité", "etat.db/audit"),
     l("film-16", t(25, 13), "remplace", "A → B", "meilleure version", "etat.db/remplacements"),
     l("film-17", t(20, 23), "remplace", "A → B", "meilleure version", "etat.db/remplacements")]
MAINT = t(25, 14)
docs = J.construire(L, MAINT)
d = docs["2026-12-24"]
v("trois nuits ; celle du 24 est close à 14:00 le 25, celle du 25 est ouverte", sorted(docs) == ["2026-12-20", "2026-12-24", "2026-12-25"] and d["close"] and not docs["2026-12-25"]["close"])
eff = {(x["cle"], x["effet"], x["raison"]) for x in d["decisions"]}
v("classement et raison déduits à la lecture", {("film-1", "ameliore", "qualite"), ("film-2", "ameliore", "langue"), ("serie-3", "demande", "manquant"),
                                               ("serie-4", "sous_titres", "suite"), ("serie-5", "demande", "suite"), ("film-8", "laisse", "plafond_go"),
                                               ("film-9", "laisse", "pas_pret"), ("film-10", "laisse", "pas_mieux"), ("film-11", "a_toi", "a_toi"),
                                               ("serie-12", "laisse", "plafond")} <= eff, sorted(eff))
v("un « refus » rangé parmi les prises par sa source est lu comme laissé", ("film-10", "demande", "qualite") not in eff)
v("mesures techniques à part (mesure, état de file, « déjà au mieux ») : 3, aucune dans les décisions",
  d["mesures"]["n"] == 3 and d["mesures"]["par_type"] == {"mesure": 1, "attente": 1, "au_mieux": 1} and not {"film-13", "film-14", "film-15"} & {x["cle"] for x in d["decisions"]})
v("chaque décision a un « pourquoi » en clair, le texte technique dans « detail », la date en nombre",
  all(x["pourquoi"] and x["detail"] and isinstance(x["quand"], int) for x in d["decisions"]))
v("répétition (même titre, même raison, même source) : une ligne, « fois » = 2", [x["fois"] for x in d["decisions"] if x["cle"] == "film-9"] == [2])
ph = d["resume"]["phrase"]
print("      résumé :", ph)
v("résumé : « 2 films améliorés » (le film amélioré n'est pas recompté comme demandé)", ph.startswith("2 films améliorés, 2 suites de séries demandées, 1 film attend ton choix, 3 sous-titres demandés ; "), ph)
v("résumé : « 1 film laissé parce que la meilleure version dépasse la place réservée »", "1 film laissé parce que la meilleure version dépasse la place réservée" in ph, ph)
v("résumé : élision « parce qu'aucune »", "parce qu'aucune version meilleure" in ph and "parce que aucune" not in ph, ph)
tout = " ".join([x["resume"]["phrase"] for x in docs.values()] + [x["pourquoi"] for dd in docs.values() for x in dd["decisions"]]
                + [y["texte"] for dd in docs.values() for y in dd["resume"]["faits"] + dd["resume"]["laisses"]])
v("aucun nom d'outil dans les phrases (résumés et « pourquoi »)", not [o for o in J.OUTILS if o in J.ic.norm(tout)], [o for o in J.OUTILS if o in J.ic.norm(tout)])
v("nuit sans décision : « Nuit calme »", J.resumer([])["phrase"].startswith("Nuit calme"))

# écriture, cumul, 30 nuits
DEC = TMP + "/intel/decisions"
r = J.mettre_a_jour(L, DEC, MAINT, vrai_plafond=False)
idx = json.load(open(DEC + "/nuits/index.json"))
v("index : 3 nuits du plus récent au plus ancien, phrase, comptes, dates en nombre",
  [n["nuit"] for n in idx["nuits"]] == ["2026-12-25", "2026-12-24", "2026-12-20"] and all(isinstance(n["debut"], int) and n["phrase"] for n in idx["nuits"]))
m1 = os.path.getmtime(DEC + "/nuits/2026-12-24.json")
os.utime(DEC + "/nuits/2026-12-24.json", (m1 - 100, m1 - 100))
J.mettre_a_jour(L, DEC, MAINT + 60, vrai_plafond=False)
v("rien de neuf : le fichier de la nuit n'est pas réécrit", os.path.getmtime(DEC + "/nuits/2026-12-24.json") == m1 - 100)
J.mettre_a_jour([x for x in L if x["cle"] not in ("film-2", "film-13")], DEC, MAINT + 120, vrai_plafond=False)
d2 = json.load(open(DEC + "/nuits/2026-12-24.json"))
v("cumul : une décision oubliée par sa source reste dans sa nuit (et le compte des mesures ne baisse pas)",
  any(x["cle"] == "film-2" for x in d2["decisions"]) and d2["mesures"]["n"] == 3 and d2["resume"]["phrase"] == ph)
J.mettre_a_jour(L, DEC, MAINT + 20 * 86400, vrai_plafond=False)
v("30 nuits gardées : la nuit du 20/12 est encore là 20 jours après, plus 36 jours après",
  os.path.exists(DEC + "/nuits/2026-12-20.json") and (J.mettre_a_jour(L, DEC, MAINT + 36 * 86400, vrai_plafond=False) or True) and not os.path.exists(DEC + "/nuits/2026-12-20.json"))

# centre de notifications : élément « nuit » au résumé du matin
J.mettre_a_jour(L, DEC, MAINT, vrai_plafond=False)
els = J.element_matin(json.load(open(DEC + "/nuits/index.json")), MAINT)
v("centre : un élément pour la nuit du 24 (matin du 25 à 07:00), aucun pour la nuit en cours ni pour une nuit de plus de 3 jours",
  [e["cle"] for e in els] == ["nuit-2026-12-24"] and els[0]["quand"] == t(25, 7) and els[0]["phrase"] == ph and els[0]["lien"] == "#nuit/2026-12-24", els)
jx, env = N.calculer([{"id": "parent"}, {"id": "enfants", "enfant": True}], {}, {}, {}, [], [], {}, MAINT, nuits=N.lire_nuits(MAINT))
ej = [e for e in jx["parent"]["elements"] if e["type"] == "nuit"]
v("centre : l'adulte le voit, au résumé (jamais une sonnerie) ; le profil Enfants ne le voit pas ; rien à envoyer",
  len(ej) == 1 and ej[0]["envoi"] == "resume" and not ej[0]["sonnerait"] and not [e for e in jx["enfants"]["elements"] if e["type"] == "nuit"]
  and not env["parent"]["elements"], ej)

# bilan-choix-20270102 : un film sorti de la liste « à choisir » n'est plus annoncé comme en attente
CH = [{"cle": "film-%d" % i, "titre": "Choix %d" % i, "quand": t(24, 23), "quoi": "a_choisir", "pourquoi": "x contre y", "regle": "", "source": "a-choisir.json"} for i in (901, 902, 903)]
D3 = TMP + "/choix"
lire3 = lambda: json.load(open(D3 + "/nuits/2026-12-24.json"))
n3 = lambda: sum(f["n"] for f in lire3()["resume"]["faits"] if f["effet"] == "a_toi")
J.mettre_a_jour(CH, D3, MAINT, vrai_plafond=False, a_choisir={"film-901", "film-902", "film-903"})
v("choix : 3 films dans la liste, 3 annoncés", n3() == 3)
J.mettre_a_jour(CH[:1], D3, MAINT + 60, vrai_plafond=False, a_choisir={"film-901"})
v("choix : 2 films sortis de la liste, 1 seul annoncé, les 3 décisions gardées", n3() == 1 and len(lire3()["decisions"]) == 3 and lire3()["resume"]["a_toi"] == ["film-901"])
J.mettre_a_jour([], D3, MAINT + 120, vrai_plafond=False, a_choisir=None)
v("choix : liste illisible, rien ne change", n3() == 1)
J.mettre_a_jour(CH[:2], D3, MAINT + 180, vrai_plafond=False, a_choisir={"film-901", "film-902"})
v("choix : un film revenu dans la liste est de nouveau annoncé", n3() == 2)
J.mettre_a_jour([], D3, MAINT + 240, vrai_plafond=False, a_choisir=set())
v("choix : liste vide, plus aucun film annoncé", n3() == 0)

# compteur du plafond : ce qu'il dit, pas ses règles
NUIT = t(24, 23)
json.dump({"nuit": "2026-12-24", "refus": [], "envois":
           [{"quand": NUIT, "file": "ameliorer", "classe": "manuel", "genre": "film", "go": 70, "titre": "F%d" % i} for i in range(12)]
           + [{"quand": NUIT, "file": "file-remux", "classe": "qualite", "genre": "film", "go": 24, "titre": "A%d" % i} for i in range(2)]}, open(TMP + "/plafond.json", "w"))
json.dump({"termines": []}, open(TMP + "/rapat.json", "w"))
e = P.etat_nuit(NUIT)
lb = P.ligne_bilan(NUIT)
print("      plafond :", lb)
v("plafond : 14 films et 888 Go restent comptés (aucune règle changée)", e["films"] == 14 and e["go"] == 888.0)
v("plafond : « automatique 2 / manuel 12 ; servi en ligne 888 Go / sur disque 0 Go »", "automatique 2 / manuel 12 ; servi en ligne 888 Go / sur disque 0 Go" in lb, lb)
json.dump({"termines": [{"etat": "fait", "action": "rapatrier", "fin": NUIT + 60, "octets": 30 * 10**9}, {"etat": "fait", "action": "rapatrier", "fin": NUIT - 86400, "octets": 9 * 10**9},
                        {"etat": "echec", "action": "rapatrier", "fin": NUIT, "octets": 5 * 10**9}]}, open(TMP + "/rapat.json", "w"))
v("plafond : une copie « garder sur le disque » finie cette nuit est dite (30 Go), pas celle de la veille ni un échec",
  P.etat_nuit(NUIT)["sur_disque_go"] == 30.0 and "sur disque 30 Go" in P.ligne_bilan(NUIT))
v("plafond : nuit vide -> aucune ligne", P.ligne_bilan(NUIT + 5 * 86400) is None)
print("journal-nuit : %d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
