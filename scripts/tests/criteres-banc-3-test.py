#!/usr/bin/env python3
"""criteres-banc-3-test.py (ia-autour-20261225, suite) : banc 3 de la recherche par phrase : SUJETS LIBRES (super-héros, Noël, catastrophe,
braquage, espace, zombies, procès…), à partir des mots-clés déjà présents en local. Sans modèle, hors ligne.

30 phrases et attendus écrits AVANT d'avoir regardé un seul mot-clé et avant toute modification du moteur (criteres-banc-3-sujets.json) ; les
15 numéros PAIRS (« reserve ») ne servent JAMAIS à corriger. Juge du banc indépendant, en mode STRICT. Un sujet attendu que la médiathèque ne
porte pas doit être DIT non compris : le juge le vérifie à la place. Le lexique est celui d'un catalogue construit sur le moment (lecture seule).
Aussi : phrases piégées (titres, noms, sagas), filtre sur un petit catalogue, vitesse. Option : --detail."""
import importlib.util, json, os, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.dirname(os.path.dirname(ICI))
sys.path.insert(0, os.path.join(PILE, "scripts", "intelligence"))
sys.dont_write_bytecode = True
import criteres as C

_s = importlib.util.spec_from_file_location("banc_indep", os.path.join(ICI, "criteres-banc-independant-test.py"))
J = importlib.util.module_from_spec(_s)
_s.loader.exec_module(J)
SEUIL_TRAVAIL, SEUIL_RESERVE = 15, 14                  # sur 15 et 15 (planchers de non-régression)
BANC = json.load(open(os.path.join(ICI, "criteres-banc-3-sujets.json"), encoding="utf-8"))["phrases"]
N, KO = 0, 0


def v(nom, cond, detail=""):
    global N, KO
    N += 1
    KO += not cond
    print(("ok    " if cond else "ÉCHEC ") + nom + ((" : " + str(detail)) if detail and not cond else ""))


def attendu(p, lex):
    """Attendu, un sujet absent de la médiathèque étant remplacé par « le mot est porté (dit) »."""
    a = dict(p["attendu"])
    for k in ("sujets", "exclure_sujets"):
        for s in a.get(k) or []:
            if not (lex.get("sujets") or {}).get(s):
                a[k] = [x for x in a[k] if x != s]
                a["_porte"] = s.rstrip("s")
    return a


def main(a):
    cat = C.construire_catalogue()
    vrai = bool(cat["items"])
    lex = cat["lexique"] if vrai else dict(cat["lexique"], sujets={n: 1 for n in C.NOMS_SUJETS})
    res = {True: [0, 0], False: [0, 0]}
    t0 = time.perf_counter()
    rendus = [C.comprendre(p["phrase"], lex, J.MAINTENANT) for p in BANC for _ in range(5)][::5]
    ms = (time.perf_counter() - t0) * 1000 / len(BANC) / 5
    for p, r in zip(BANC, rendus):
        ok, pb = J.juger(p["phrase"], attendu(p, lex), r, True)
        res[p["reserve"]][1] += 1
        res[p["reserve"]][0] += ok
        if not ok:
            print("%s %2d « %s » : %s" % ("RÉSERVE" if p["reserve"] else "échec  ", p["n"], p["phrase"], " ; ".join(pb)[:300]))
        if "--detail" in a:
            n = C.filtrer(r["criteres"], cat["items"], "parent", ["parent", "camille"], lex)
            print("   %2d %s | %s | non compris %s | %d résultat(s) : %s" % (p["n"], p["phrase"], " · ".join(x["libelle"] for x in r["compris"]), r["non_compris"], n["n"],
                                                                         ", ".join(i["titre"] for i in n["items"][:4])))
    print("lexique : %s, %d sujets portés" % ("vraie médiathèque" if vrai else "vide", len(lex["sujets"])))
    print("banc 3 : travail %d/%d ; gardées de côté %d/%d ; %.2f ms par phrase" % (*res[False], *res[True], ms))
    v("30 phrases, dont 15 gardées de côté", res[False][1] == res[True][1] == 15)
    v("phrases de travail >= %d/15" % SEUIL_TRAVAIL, res[False][0] >= SEUIL_TRAVAIL, res[False][0])
    v("phrases gardées de côté >= %d/15" % SEUIL_RESERVE, res[True][0] >= SEUIL_RESERVE, res[True][0])
    v("vitesse : moins de 1 ms par phrase", ms < 1, "%.2f ms" % ms)

    # ---- petit catalogue figé : le filtre et les pièges ne dépendent pas de la médiathèque
    def it(cle, titre, sujets=(), typ="movie", **k):
        return dict({"cle": cle, "type": typ, "sorte": "serie" if typ == "tv" else "film", "titre": titre, "annee": 2000, "duree_min": 100, "genres": [], "enfants": False,
                     "image": 1, "son": 1, "langues": ["fre"], "sous_titres": [], "vu": {}, "ou": "mediatheque", "note": 6.0, "langue_orig": "en", "studios": [], "saga": None,
                     "nb": False, "sujets": list(sujets)}, **k)
    items = [it("film-1", "Ocean's Eleven", ["braquage"]), it("film-2", "Zombieland", ["zombies"], genres=["Comédie", "Horreur"]),
             it("film-3", "Pirates des Caraïbes : La Fontaine de jouvence", ["pirates", "sirènes"], saga="Pirates des Caraïbes"),
             it("film-4", "Le Dernier Samouraï", ["samouraïs"]), it("film-5", "Dragons", ["dragons", "vikings"], saga="Dragons"), it("film-6", "Dragons 2", ["dragons"], saga="Dragons"),
             it("film-7", "Amélie"), it("serie-8", "The Walking Dead", ["zombies"], "tv")]
    lx = {"personnes": {"noel coward": ["film-7"], "tom cruise": ["film-4"]}, "noms_famille": {"coward": "noel coward", "cruise": "tom cruise"}, "roles": {},
          "affichage": {"noel coward": "Noël Coward", "tom cruise": "Tom Cruise"}, "titres": sorted(C.norm(x["titre"]) for x in items),
          "sagas": {"dragons": ["film-5", "film-6"], "pirates des caraibes": ["film-3"]}, "sagas_affichage": {"dragons": "Dragons"},
          "sujets": {"braquage": 1, "zombies": 2, "pirates": 1, "samouraïs": 1, "dragons": 2, "vikings": 1, "Noël": 1, "sirènes": 1}}

    def q(phrase):
        r = C.chercher(phrase, items, lx, "parent", ["parent"], J.MAINTENANT)
        return sorted(x["cle"] for x in r["items"]), r
    for phrase, voulu in (("un film de braquage", ["film-1"]), ("un truc avec des zombies", ["film-2", "serie-8"]), ("un film de zombies", ["film-2"]),
                          ("un film sans zombies ni braquage", ["film-3", "film-4", "film-5", "film-6", "film-7"]), ("un film de dragons sans vikings", ["film-6"]),
                          ("le dernier dragons", ["film-6"]), ("un film pas de dragons et avec Tom Cruise", ["film-4"]), ("un film de pirates avec des sirènes", ["film-3"]),
                          ("un film de zombis", ["film-2"])):
        k, r = q(phrase)
        if phrase == "le dernier dragons":
            v("saga : « le dernier dragons » reste une saga, pas un sujet", r["criteres"]["saga"] == "Dragons" and not r["criteres"]["sujets"], r["criteres"])
        else:
            v("filtre : « %s »" % phrase, k == voulu, (k, r["compris"], r["non_compris"]))
    for phrase in ("pirates des caraibes", "le dernier samourai", "dragons"):
        r = q(phrase)[1]
        v("titre connu : « %s » reste une recherche par titre" % phrase, r["repli_titre"] and not r["criteres"]["sujets"], (r["compris"], r["repli_titre"]))
    lx["sujets"]["extraterrestres"] = 1
    v("titre très connu absent de la médiathèque : « alien » et « le film alien » ne deviennent pas un sujet",
      not any(q(x)[1]["criteres"]["sujets"] for x in ("alien", "le film alien", "un alien")) and q("un film avec un alien")[1]["criteres"]["sujets"] == ["extraterrestres"])
    r = q("un film avec noel coward")[1]
    v("nom connu : « Noël Coward » est une personne, pas Noël", r["criteres"]["personnes"] == ["Noël Coward"] and not r["criteres"]["sujets"], r["compris"])
    r = q("la nuit des dragons rouges")[1]
    v("sujet au milieu de mots inconnus : recherche par titre", bool(r["repli_titre"]), r["compris"])
    r = q("un film de requins")[1]
    v("sujet absent de la médiathèque : dit non compris", "requins" in r["non_compris"] and not r["criteres"]["sujets"], (r["compris"], r["non_compris"]))
    r = C.comprendre("un film de zombies", {k: x for k, x in lx.items() if k != "sujets"}, J.MAINTENANT)
    v("ancien catalogue (sans sujets) : dit non compris, jamais une erreur", "zombies" in r["non_compris"] and not r["criteres"]["sujets"], r)
    f = C.valider_criteres({"sujets": ["zombies", "inconnu"], "exclure_sujets": ["Noël"]})
    v("valider_criteres : sujets gardés, inconnus retirés", f["sujets"] == ["zombies"] and f["exclure_sujets"] == ["Noël"], f)
    v("mots-clés : super-héros reconnu, « enclosed space » n'est pas l'espace", C.sujets_de({"superhero team"}) == ["super-héros"] and not C.sujets_de({"enclosed space"}))
    print("%d vérifications, %d échec(s)" % (N, KO))
    return 1 if KO else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
