#!/usr/bin/env python3
"""criteres-banc-independant-test.py (ia-autour-20261225, suite) : banc INDÉPENDANT de la recherche par phrase, sans modèle, hors ligne.

Le banc de 60 phrases (criteres-banc-test.py) a été écrit par la session qui a écrit le moteur : 60/60 y est un plafond, pas une mesure.
Celui-ci (scripts/tests/criteres-banc-independant.json) : 80 phrases écrites SANS avoir lu ni ce banc ni le code du moteur, comme on les
tape sur un téléphone ; attendus écrits après lecture du seul SCHEMA_CRITERES. 20 phrases (« reserve ») ne servent JAMAIS à corriger le
moteur : leur taux est la mesure honnête ; les 60 autres ont servi à corriger.
Lexique : celui du vrai catalogue de la station s'il existe (lecture seule), sinon un lexique minimal (les noms absents sont alors « portés »).
Seuils (plancher de non-régression, mesurés le 25/12) : voir SEUIL_TRAVAIL et SEUIL_RESERVE.
Option : --detail (affiche chaque échec avec la fiche rendue)."""
import json, os, sys

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.dirname(os.path.dirname(ICI))
sys.path.insert(0, os.path.join(PILE, "scripts", "intelligence"))
sys.dont_write_bytecode = True
import criteres as C

SEUIL_TRAVAIL = 58    # sur 60 (phrases qui ont servi à corriger)
SEUIL_RESERVE = 15    # sur 20 (phrases gardées de côté)
MAINTENANT = 1798215492          # 25/12/2026 : « récent » ne dépend pas du jour de l'essai
DEF = C.defaut()
# Champs ajoutés au schéma APRÈS l'écriture de ce banc (studio, tri, exclusions : amélioration 9). Les attendus ne pouvaient pas les
# citer : ils ne sont pas comptés comme « inventés » ici (règle dite dans AMELIORATION-9.md ; --strict mesure sans cette règle).
# Le banc 2 (criteres-banc-2-test.py) les juge, lui, strictement.
CHAMPS_APRES = {"studios", "exclure_studios", "saga", "tri", "limite", "exclure_qualite", "exclure_langues", "couleur", "sujets", "exclure_sujets"}
BANC = json.load(open(os.path.join(ICI, "criteres-banc-independant.json"), encoding="utf-8"))["phrases"]


def lexique():
    f = os.path.join(PILE, "config/demandes/data/intelligence/recherche/catalogue-criteres.json")
    try:
        return json.load(open(f, encoding="utf-8"))["lexique"], "catalogue de la station"
    except Exception:
        return {"personnes": {}, "noms_famille": {}, "roles": {}, "affichage": {}, "titres": []}, "lexique vide"


def _porte(mot, r):
    c = r["criteres"]
    sac = " ".join([c.get("titre_reference") or "", " ".join(c.get("personnes") or []), " ".join(r.get("non_compris") or []),
                    r.get("repli_titre") or "", " ".join(str(x.get("libelle", "")) for x in r.get("compris") or [])])
    return C.norm(mot) in C.norm(sac)


def _val(k, v, c, r):
    """Le champ k de la fiche c répond-il à l'attendu v ?"""
    x = c.get(k, DEF.get(k))
    if k == "genres" and isinstance(v, list):                        # une ambiance à un seul genre (drôle, romantique) vaut ce genre
        x = list(x) + [g for amb in c.get("ambiances") or [] if len(C.AMBIANCES.get(amb, ())) == 1 for g in C.AMBIANCES[amb]]
        if x != c.get("genres"):
            x = list(dict.fromkeys(x))
    if isinstance(v, dict) and "parmi" in v:
        return x in v["parmi"]
    if isinstance(v, dict) and "entre" in v:
        return isinstance(x, (int, float)) and v["entre"][0] <= x <= v["entre"][1]
    if k == "personnes":
        noms = [C.norm(p) for p in x]
        return len(noms) == len(v) and all(any(C.norm(f) in n for n in noms) for f in v)
    if isinstance(v, list):
        return isinstance(x, list) and sorted(x) == sorted(v)          # champ absent du moteur : faux, pas une erreur
    return x == v


def juger(phrase, att, r, strict=False):
    """(juste, [raisons]) selon les règles de jugement écrites dans le banc."""
    c, pb, vus = r["criteres"], [], set(att.get("_libre", [])) | {"source", "vu_qui"} | (set() if strict else CHAMPS_APRES)

    def bloc(a):
        p = []
        for k, v in a.items():
            if k == "_porte":
                if not _porte(v, r):
                    p.append("« %s » avalé en silence" % v)
            elif not k.startswith("_"):
                vus.add(k)
                if not strict and k == "sous_titres" and v == "indifferent" and c.get(k) == "sans":
                    continue                                         # valeur « sans » ajoutée au schéma après l'écriture du banc (même règle que CHAMPS_APRES)
                if not _val(k, v, c, r):
                    p.append("%s = %r (attendu %r)" % (k, c.get(k), v))
        return p

    pb += bloc({k: v for k, v in att.items() if k != "_un_de"})
    if "_un_de" in att:
        essais = [bloc(a) for a in att["_un_de"]]
        if not any(not e for e in essais):
            pb.append("aucune variante : " + " | ".join("; ".join(e) for e in essais))
    if "_les_deux_ou_aucun" in att:
        a, b = att["_les_deux_ou_aucun"]
        vus.update((a, b))
        if bool(c[a]) != bool(c[b]):
            pb.append("contradiction tranchée en silence (%s=%r, %s=%r)" % (a, c[a], b, c[b]))
    if "_les_deux_ou_aucun_genre" in att:
        g = att["_les_deux_ou_aucun_genre"]
        vus.update(("genres", "exclure_genres"))
        if (g in c["genres"]) != (g in c["exclure_genres"]):
            pb.append("contradiction tranchée en silence (genres=%r, exclus=%r)" % (c["genres"], c["exclure_genres"]))
    if att.get("_hors_sujet"):
        if c["intention"] == "hors_sujet":
            return not pb, pb
        vus.discard("intention")
    for k, d in DEF.items():                                         # rien d'inventé hors de l'attendu
        if k in vus or c.get(k, d) == d:
            continue
        if k == "titre_reference" and c[k] == (r.get("repli_titre") or ""):   # repli annoncé sur le titre : pas une invention
            continue
        if k == "type" and c[k] == "tv" and c.get("sorte") == "anime":         # les animés du catalogue sont des séries
            continue
        if k == "sorte" and ((c.get("type") == "movie" and c[k] == "film") or (c.get("type") == "tv" and c[k] == "serie")):
            continue
        if k == "intention" and c[k] == "ce_soir" and "ce soir" in phrase:
            continue
        if k == "ambiances" and all(len(C.AMBIANCES.get(x, ())) == 1 and set(C.AMBIANCES[x]) <= set(att.get("genres") or []) for x in c[k]):
            continue
        pb.append("%s inventé : %r" % (k, c[k]))
    return not pb, pb


def main(a):
    lex, quoi = lexique()
    res = {True: [0, 0], False: [0, 0]}                              # reserve -> [justes, total]
    echecs, stricts = [], {True: 0, False: 0}
    for p in BANC:
        r = C.comprendre(p["phrase"], lex, MAINTENANT)
        ok, pb = juger(p["phrase"], p["attendu"], r, "--strict" in a)
        stricts[p["reserve"]] += juger(p["phrase"], p["attendu"], r, True)[0]
        res[p["reserve"]][1] += 1
        res[p["reserve"]][0] += ok
        if not ok:
            echecs.append((p, pb, r))
    for p, pb, r in echecs:
        print("%s %2d « %s » [%s] : %s" % ("RÉSERVE" if p["reserve"] else "échec  ", p["n"], p["phrase"], p["categorie"], " ; ".join(pb)[:300]))
        if "--detail" in a:
            c = r["criteres"]
            print("        rendu : %s | non compris : %s | repli : %s" % ({k: v for k, v in c.items() if v != DEF[k]}, r["non_compris"], r["repli_titre"]))
    t, s = res[False], res[True]
    print("lexique : %s" % quoi)
    print("banc indépendant : %d/%d ; phrases de travail %d/%d ; phrases gardées de côté %d/%d" % (t[0] + s[0], t[1] + s[1], t[0], t[1], s[0], s[1]))
    print("jugement strict (champs ajoutés depuis comptés comme inventés) : travail %d/%d ; gardées de côté %d/%d" % (stricts[False], t[1], stricts[True], s[1]))
    ko = 0
    for nom, cond in (("80 phrases, dont 20 gardées de côté", t[1] == 60 and s[1] == 20),
                      ("phrases de travail >= %d/60" % SEUIL_TRAVAIL, t[0] >= SEUIL_TRAVAIL),
                      ("phrases gardées de côté >= %d/20" % SEUIL_RESERVE, s[0] >= SEUIL_RESERVE)):
        print(("ok    " if cond else "ÉCHEC ") + nom)
        ko += not cond
    print("%d vérification(s), %d échec(s)" % (3, ko))
    return 1 if ko else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
