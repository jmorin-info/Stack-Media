#!/usr/bin/env python3
"""criteres-banc-test.py (ia-autour-20261225, amélioration 3) : banc de 60 phrases de la recherche par phrase, SANS modèle, hors ligne.

Banc : plan/ia-autour-20261225/recherche/banc-60.json (copie du banc de plan/ia-autour-20261225/modeles/banc.json, dont les phrases citées par
l'audit ; écarts d'attendu justifiés dans le fichier). Une phrase est juste si chaque champ attendu est juste ET si aucun critère principal
absent de l'attendu n'est inventé.
  AVANT : ce que fait la page aujourd'hui sans modèle (recherche locale d'abord pour une personne, une suite, une saga, un documentaire ;
          sinon regles() d'assistant.py), rejoué sur une copie en mémoire, sans réseau ;
  APRÈS : scripts/intelligence/criteres.comprendre().
Puis, sur le vrai catalogue de la station (lecture seule) : chaque résultat respecte TOUS les critères compris (contrôle indépendant du
filtre), « pas vu » est lu PAR PROFIL, une négation exclut, un mot non compris est dit, une phrase sans critère retombe sur le titre.
Seuil : APRÈS >= 54/60 (90 %) ; AVANT est seulement affiché."""
import importlib.util, json, os, re, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.dirname(os.path.dirname(ICI))
sys.path.insert(0, os.path.join(PILE, "scripts", "intelligence"))
sys.dont_write_bytecode = True
import criteres as C

OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = (OK + 1, KO) if cond else (OK, KO + 1)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or not detail else " : %s" % str(detail)[:400]))


BANC = json.load(open(os.path.join(PILE, "plan/ia-autour-20261225/recherche/banc-60.json"), encoding="utf-8"))["phrases"]
PRINCIPAUX = ("type", "genres", "exclure_genres", "duree_max_min", "duree_min_min", "annee_min", "annee_max", "decennie", "vu", "qualite",
              "personnes", "note_min", "action", "langue")
DEF = C.defaut()


def juste(c, att):
    """(vrai/faux, raison) : la fiche c répond-elle à l'attendu ?"""
    for k, v in att.items():
        x = c.get(k, DEF.get(k))
        if k == "personnes":
            noms = [C.norm(p) for p in (x or [])]
            if len(noms) != len(v) or not all(any(e in n for n in noms) for e in v):
                return False, "personnes %s" % x
        elif k == "saisons_max" and v == ">0":
            if not x:
                return False, "saisons_max %s" % x
        elif k == "titre_reference":
            if C.norm(v) not in C.norm(x or ""):
                return False, "titre %r" % x
        elif k == "ambiances":
            if not set(v) <= set(x or []):
                return False, "ambiances %s" % x
        elif isinstance(v, list):
            if sorted(v) != sorted(x or []):
                return False, "%s %s" % (k, x)
        elif x != v:
            return False, "%s %r" % (k, x)
    for k in PRINCIPAUX:
        if k not in att and c.get(k, DEF[k]) != DEF[k]:
            return False, "inventé : %s=%r" % (k, c.get(k))
    return True, ""


# ---------------------------------------------------------------- AVANT (reconstitution hors ligne de la page d'aujourd'hui)
def avant_fonction():
    spec = importlib.util.spec_from_file_location("assistant_avant", os.path.join(PILE, "config/demandes/app/assistant.py"))
    A = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(A)
    spec2 = importlib.util.spec_from_file_location("recherche_lib_avant", os.path.join(PILE, "scripts/intelligence/recherche_lib.py"))
    R = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(R)
    idx = C._lire(os.path.join(PILE, "config/demandes/data/intelligence/recherche/index.json"), {}) or {}

    def f(texte):
        loc = R.comprendre(texte, idx) if idx else {"intention": "inconnu"}
        if loc.get("intention") in ("suite", "documentaire", "saga", "personne"):          # la réponse locale passe avant et jette le reste
            c = C.defaut()
            if loc["intention"] == "personne":
                c["personnes"] = [str(loc.get("personne") or "")]
            return c
        r = A.regles(texte) or {}
        c = C.defaut()
        c.update({k: v for k, v in r.items() if k in c})
        return c
    return f


try:
    AVANT = avant_fonction()
except Exception as e:                                # la page a changé : l'avant n'est plus rejouable, l'essai continue
    AVANT = None
    print("(avant non rejouable : %s)" % type(e).__name__)

# ---------------------------------------------------------------- le banc
t0 = time.time()
CAT = C.construire_catalogue(PILE)
print("catalogue : %d titres, %d personnes (%.1f s)" % (len(CAT["items"]), len(CAT["lexique"]["personnes"]), time.time() - t0))
LEX = CAT["lexique"]
MAINTENANT = time.mktime((2026, 12, 25, 12, 0, 0, 0, 0, -1))
n_av = n_ap = n_av_audit = n_ap_audit = n_audit = 0
faux = []
for p in BANC:
    att = p["attendu"]
    ap = C.comprendre(p["texte"], LEX, MAINTENANT)
    ok_ap, pourquoi = juste(ap["criteres"], att)
    n_ap += ok_ap
    if AVANT:
        try:
            ok_av = juste(AVANT(p["texte"]), att)[0]
        except Exception:
            ok_av = False
        n_av += ok_av
    else:
        ok_av = False
    if p.get("audit"):
        n_audit += 1
        n_ap_audit += ok_ap
        n_av_audit += ok_av
    if not ok_ap:
        faux.append("  n°%d « %s » : %s" % (p["id"], p["texte"], pourquoi))
print("AVANT (règles + recherche locale de la page) : %s/%d justes%s" % (n_av if AVANT else "?", len(BANC), " (phrases de l'audit : %d/%d)" % (n_av_audit, n_audit) if AVANT else ""))
print("APRÈS (criteres.py)                          : %d/%d justes (phrases de l'audit : %d/%d)" % (n_ap, len(BANC), n_ap_audit, n_audit))
for l in faux:
    print(l)
verifier("banc : au moins 54 phrases sur 60 justes sans modèle", n_ap >= 54, n_ap)
verifier("banc : toutes les phrases de l'audit justes", n_ap_audit == n_audit, "%d/%d" % (n_ap_audit, n_audit))

# ---------------------------------------------------------------- les résultats, sur le vrai catalogue
ITEMS = {it["cle"]: it for it in CAT["items"]}


def cles_personne(nom):
    return C.personne_cles(nom, LEX)


r = C.chercher("un film avec Tom Cruise de moins de 2 h pas vu", CAT["items"], LEX, "parent", ["parent", "camille"], MAINTENANT, 200)
tc = cles_personne("tom cruise")
verifier("Tom Cruise, moins de 2 h, pas vu : chaque résultat est un film avec lui, de 120 min au plus, pas vu par Parent",
         bool(tc) and all(it["type"] == "movie" and it["cle"] in tc and (it["duree_min"] or 999) <= 120 and not it["vu"].get("parent") for it in r["items"]),
         [(it["titre"], it["duree_min"]) for it in r["items"]])
verifier("… et rien d'oublié : tous ses films qui conviennent sont rendus",
         r["n"] == sum(1 for k in tc if k in ITEMS and ITEMS[k]["type"] == "movie" and (ITEMS[k]["duree_min"] or 999) <= 120 and not ITEMS[k]["vu"].get("parent")))
r = C.chercher("pas d'horreur, plutôt feel good", CAT["items"], LEX, "parent", None, MAINTENANT, 2000)
verifier("« pas d'horreur » : aucun résultat du genre Horreur (la négation exclut)",
         r["n"] > 0 and not any(any("horreur" in g.lower() for g in it["genres"]) for it in r["items"]))
rj = C.chercher("un film pas vu", CAT["items"], LEX, "parent", ["parent", "camille"], MAINTENANT, 5000)
rh = C.chercher("un film pas vu", CAT["items"], LEX, "camille", ["parent", "camille"], MAINTENANT, 5000)
rf = C.chercher("un film qu'on n'a pas vu", CAT["items"], LEX, "camille", ["parent", "camille"], MAINTENANT, 5000)
verifier("« pas vu » est par profil (Parent et Camille n'ont pas la même liste) ; « qu'on n'a pas vu » = aucun des deux",
         {i["cle"] for i in rj["items"]} != {i["cle"] for i in rh["items"]} and rf["n"] <= min(rj["n"], rh["n"]), (rj["n"], rh["n"], rf["n"]))
r = C.chercher("un film de moins de 2 h en Dolby Vision qu'on n'a pas vu", CAT["items"], LEX, "parent", ["parent", "camille"], MAINTENANT, 500)
verifier("moins de 2 h, Dolby Vision, pas vu du foyer : chaque résultat le respecte",
         all((it["duree_min"] or 999) <= 120 and (it["dv"] or it["image"] >= 6) and not it["vu"].get("parent") and not it["vu"].get("camille") for it in r["items"]))
r = C.chercher("un film avec Tom Cruise tchoupi bidule", CAT["items"], LEX, "parent", None, MAINTENANT)
verifier("mots non compris : dits, pas ignorés en silence", "tchoupi" in r["non_compris"] and "bidule" in r["non_compris"], r["non_compris"])
r = C.chercher("Oppenheimer", CAT["items"], LEX, "parent", None, MAINTENANT)
verifier("phrase sans critère : repli sur la recherche par titre", r["repli_titre"] == "Oppenheimer" and not r["compris"], r)
r = C.chercher("un western des années 50 en Dolby Vision avec du son Atmos de moins de 1 h 20", CAT["items"], LEX, "parent", None, MAINTENANT)
verifier("rien trouvé : la phrase dit quels critères bloquent", r["n"] == 0 and r["bloquant"] and ("si on retire" in r["bloquant"] or "Ça bloque à" in r["bloquant"]), r.get("bloquant"))
r = C.chercher("un film avec Tom Cruise de moins de 1 h 45 en Dolby Vision", CAT["items"], LEX, "parent", None, MAINTENANT)
verifier("rien trouvé, un critère de trop : « N si on retire … »", r["n"] > 0 or "si on retire" in (r["bloquant"] or ""), r.get("bloquant"))
verifier("le lexique n'est pas modifié par une phrase (fonction pure)", "_inconnus" not in LEX and C.comprendre("une comédie avec Louis de Funès", LEX)["criteres"]["personnes"] in (["Louis de Funès"], ["Louis De Funès"]),
         C.comprendre("une comédie avec Louis de Funès", LEX)["criteres"]["personnes"])
r = C.chercher("un film d'horreur", CAT["items"], LEX, "enfants", None, MAINTENANT, 500)
verifier("profil Enfants : seulement des titres pour enfants", all(it["enfants"] for it in r["items"]))
verifier("compris : une pastille par critère, en mots simples",
         [x["libelle"] for x in C.comprendre("un film avec Tom Cruise de moins de 2 h pas vu", LEX, MAINTENANT)["compris"]]
         == ["pas vu par toi", "moins de 2 h", "film", "avec Tom Cruise"])
fiche = C.valider_criteres({"type": "movie", "personnes": ["Tom Cruise"], "duree_max_min": 120, "vu": "non_vu", "qualite": ["8K"], "inconnu": 1, "note_min": 42})
verifier("valider_criteres (fiche du modèle) : champs inconnus et valeurs hors liste retirés",
         fiche["qualite"] == [] and "inconnu" not in fiche and fiche["note_min"] == 0 and fiche["personnes"] == ["Tom Cruise"] and fiche["duree_max_min"] == 120)
t = time.time()
for p in BANC:
    C.chercher(p["texte"], CAT["items"], LEX, "parent", ["parent", "camille"], MAINTENANT)
verifier("vitesse : les 60 phrases comprises et filtrées en moins de 3 s", time.time() - t < 3, "%.2f s" % (time.time() - t))
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
