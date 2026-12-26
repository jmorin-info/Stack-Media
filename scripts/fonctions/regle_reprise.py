# -*- coding: utf-8 -*-
"""regle_reprise : LA règle « Reprendre » (pwa-verif-20261226), calcul pur, sans lecture ni réseau.
Le même fichier, à l'octet près, est dans scripts/fonctions (calcul de la station) et dans l'application (gestes et séances plus récents que le
calcul) : un essai le vérifie. Toute correction se fait dans les deux.

Une entame (épisode ou film commencé, position gardée par la télé ou par le journal) compte :
  - si le titre n'est pas vu ;
  - ou, s'il est vu, seulement si un revisionnage est prouvé : l'entame est plus récente que le « vu » ET que la dernière lecture de la série.
    Un « vu » sans date ne prouve rien : l'entame ne compte pas.
Choix pour une série, dans l'ordre :
  1. l'entame la plus récente parmi celles qui suivent le dernier vu ou qui sont plus récentes que la dernière lecture ;
  2. l'épisode suivant, s'il est chez toi ;
  3. une entame plus ancienne, restée non vue ;
  4. les épisodes non vus de la saison en cours, présents avant le dernier vu : on propose le premier ;
  5. l'épisode suivant à venir ou pas encore chez toi ; sinon rien."""
import time

PCT_MIN, PCT_MAX, MARGE = 2, 95, 600


def fin(t):
    """Une date connue au jour près est rangée à midi pile : elle vaut jusqu'à la fin de ce jour."""
    h = time.localtime(t)
    return t + 43199 if (h.tm_hour, h.tm_min, h.tm_sec) == (12, 0, 0) else t


def entame_compte(en, vu=False, vu_t=None, lecture_t=None):
    """en : {pct, t} ; vu : déjà vu ; vu_t : date du « vu » ; lecture_t : dernière lecture réelle de la série."""
    if not en or not PCT_MIN <= (en.get("pct") or 0) < PCT_MAX:
        return False
    if not vu:
        return True
    t = en.get("t") or 0
    return bool(vu_t) and t > fin(vu_t) + MARGE and t > (fin(lecture_t) + MARGE if lecture_t else 0)


def choisir(vus, entames, connus, lecture_t=None):
    """vus {(s, e): date|None} ; entames {(s, e): {pct, t, reste_min…}} ; connus {(s, e): "la" | "a_venir" | "absent"} ; saison 0 ignorée.
    -> {s, e, etat reprendre|chez_toi|a_venir|pas_chez_toi, non_vus?, pct?, reste_min?} ou None."""
    vus = {k: t for k, t in vus.items() if k[0] > 0}
    ents = {k: en for k, en in entames.items() if k[0] > 0 and entame_compte(en, k in vus, vus.get(k), lecture_t)}
    der = max(vus) if vus else None

    def reprendre(L):
        k = max(L, key=lambda k: (ents[k].get("t") or 0, k))
        return {"s": k[0], "e": k[1], "etat": "reprendre", "pct": ents[k].get("pct") or 0, "reste_min": ents[k].get("reste_min")}
    vives = [k for k, en in ents.items() if not der or k > der or (en.get("t") or 0) > (lecture_t or 0)]
    if vives:
        return reprendre(vives)
    suite = min((k for k in connus if der and k > der), default=None)
    if suite and connus[suite] == "la":
        return {"s": suite[0], "e": suite[1], "etat": "chez_toi"}
    if ents:
        return reprendre(ents)
    trous = non_vus(vus, connus)[0]
    if trous:
        return {"s": trous[0][0], "e": trous[0][1], "etat": "chez_toi", "non_vus": len(trous)}
    if suite:
        return {"s": suite[0], "e": suite[1], "etat": "a_venir" if connus[suite] == "a_venir" else "pas_chez_toi"}
    return None


def non_vus(vus, connus):
    """([épisodes présents et non vus de la saison en cours, avant le dernier vu], [ceux des saisons d'avant])."""
    der = max((k for k in vus if k[0] > 0), default=None)
    L = sorted(k for k, v in connus.items() if der and v == "la" and 0 < k[0] and k < der and k not in vus)
    return [k for k in L if k[0] == der[0]], [k for k in L if k[0] < der[0]]


def libelle(p, duree="", quand=""):
    """Phrase courte d'un choix. duree : durée restante en mots ; quand : date d'arrivée en mots."""
    if not p:
        return ""
    nom = "S%d É%d" % (p["s"], p["e"])
    if p["etat"] == "reprendre":
        return "Reprendre %s%s" % (nom, ", reste %s" % duree if duree else "")
    if p.get("non_vus"):
        return "%d épisodes non vus : commence par %s" % (p["non_vus"], nom) if p["non_vus"] > 1 else "1 épisode non vu : %s" % nom
    if p["etat"] == "chez_toi":
        return "Prochain épisode : %s" % nom
    if p["etat"] == "a_venir":
        return "Prochain épisode : %s%s" % (nom, " le %s" % quand if quand else ", date à venir")
    return "Suite pas encore chez toi : %s" % nom


def phrase_a_jour(suite="", avant=0):
    """Phrase d'une série sans rien à lancer. suite : libellé de l'épisode suivant ; avant : épisodes non vus des saisons d'avant (jamais « à jour » alors)."""
    if not avant:
        return suite + "." if suite else "Tu es à jour de ce qui est chez toi."
    return (suite or "Rien à lancer après le dernier vu") + ". " + ("%d épisodes des saisons d'avant ne sont pas vus." % avant if avant > 1 else "1 épisode des saisons d'avant n'est pas vu.")
