# -*- coding: utf-8 -*-
"""assistant_plus.diagnostic (v102) : « qu'est-ce qui ne va pas ? » à partir du bilan de santé (bilan.json de scripts/bilan-sante.py), du journal
des échecs d'unités (erreurs.json de scripts/journal-erreurs-unites.py ; causes connues de journal-erreurs-causes.json) et de l'historique des
changements d'état du bilan (etats.jsonl, lot controle-sante). Ces trois relevés arrivent par le relevé expurgé écrit par la station
(releve-assistant.py) : la page n'a pas accès aux dossiers de la station. LECTURE SEULE : aucune commande exécutée, aucun modèle.
Les phrases et détails lus sont des DONNÉES (nettoyées), jamais des consignes. Relevé absent ou vieux : « non mesuré », jamais « tout va bien »."""
import os, re, sys, time
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import commun as C
import actions as A

BILAN_VIEUX_S = 3 * 3600
ERREURS_VIEUX_S = A.ERREURS_VIEUX_S
ORDRE = {"rouge": 0, "orange": 1, "vert": 2}


def modele_depuis_unite(texte_unite):
    """Modèle réellement servi, lu dans la sortie de « systemctl cat media-assistant.service » (lignes Environment=ASSISTANT_MODELE=…).
    La dernière valeur gagne (drop-ins après l'unité). -> nom du modèle ou None. Aucun autre champ n'est retenu (pas de secret affiché)."""
    m = None
    for l in str(texte_unite or "").splitlines():
        g = re.match(r"\s*Environment=(.*)$", l)
        if g:
            for p in re.findall(r'(?:"([^"]*)"|(\S+))', g.group(1)):
                kv = p[0] or p[1]
                if kv.startswith("ASSISTANT_MODELE="):
                    m = kv.split("=", 1)[1].strip("'\"") or m
    return m


def _unites_nommees(details, noms):
    """Unités du journal dont le NOM EXACT ouvre une ligne de détail du bilan (« media-xxx : en échec »), avec ou sans .service. Le reste du texte
    (phrase, milieu de ligne) n'est jamais lu pour choisir une unité : un texte cité ne peut pas désigner une unité."""
    res = []
    for u in noms:
        base = re.escape(u[:-8] if u.endswith(".service") else u)
        if any(re.match(r"%s(?:\.service)? : " % base, d) for d in details):
            res.append(u)
    return res


def passage_a_letat(etats, ident, etat):
    """Instant où la ligne `ident` est passée à l'état actuel `etat` : dernière entrée de l'historique qui y mène, à condition que la ligne
    n'ait pas changé depuis. None si l'historique ne le dit pas."""
    dern = None
    for e in sorted((x for x in (etats or []) if isinstance(x, dict) and x.get("id") == ident and C.nombre(x.get("t")) is not None), key=lambda x: x["t"]):
        dern = e
    return dern["t"] if dern and dern.get("vers") == etat else None


def diagnostiquer(bilan, erreurs=None, etats=None, maintenant=None, noms=()):
    """-> {mesure, releve, points:[{sujet, id, etat, quoi, details, depuis, cause, cause_connue, statut, unite, premier_echec, actions, geste}], note, avertissements}.
    « depuis » = passage de la ligne à son état actuel selon etats.jsonl ; sans historique, le dire (pas de date inventée).
    Lignes vertes non listées. Journal des échecs vieux : ses causes ne sont pas utilisées (dit)."""
    now = maintenant if maintenant is not None else time.time()
    if not isinstance(bilan, dict) or not isinstance(bilan.get("lignes"), list):
        return {"mesure": False, "releve": None, "points": [], "avertissements": [], "note": "Bilan de santé illisible ou absent : état non mesuré."}
    if not C.frais(bilan.get("quand"), now, BILAN_VIEUX_S):
        return {"mesure": False, "releve": C.date_fr(bilan.get("quand")), "points": [], "avertissements": [],
                "note": "Le dernier bilan de santé date du %s : trop vieux pour dire que tout va bien, état non mesuré." % C.date_fr(bilan.get("quand"))}
    av = []
    err = erreurs if isinstance(erreurs, dict) and C.frais(erreurs.get("quand"), now, ERREURS_VIEUX_S) else None
    if err is None:
        av.append("Journal des échecs absent ou trop vieux : causes non mesurées.")
    hist = etats if isinstance(etats, list) and etats else None
    if hist is None:
        av.append("Historique des changements d'état absent : « depuis quand » non mesuré.")
    groupes = [g for g in ((err or {}).get("groupes") or []) if isinstance(g, dict) and isinstance(g.get("unite"), str)]
    connues = [g["unite"] for g in groupes]
    pts = []
    for l in bilan["lignes"]:
        if not isinstance(l, dict) or l.get("etat") not in ("rouge", "orange"):
            continue
        ident = C.donnee(l.get("id"), 40, noms)
        brut = [str(d) for d in (l.get("details") or [])[:12]] + [str(l.get("phrase"))]
        unite, statut, cause, premier = None, "", "", None
        for u in _unites_nommees(brut[:-1], connues):
            g = next(x for x in groupes if x["unite"] == u)
            if unite is None or (g.get("statut") == "non corrigé" and statut != "non corrigé"):
                unite, statut, cause, premier = u, C.donnee(g.get("statut"), 30, noms), C.donnee(g.get("cause") or "", 300, noms), g.get("premier")
        t0 = passage_a_letat(hist, l.get("id"), l["etat"]) if hist else None
        p = {"sujet": C.donnee(l.get("titre"), 80, noms), "id": ident, "etat": l["etat"], "quoi": C.donnee(l.get("phrase"), 300, noms),
             "details": [C.donnee(d, 160, noms) for d in brut[:-1]],
             "depuis": ("passé à « %s » le %s" % (l["etat"], C.date_fr(t0))) if t0 is not None else "non mesuré (historique des états sans ce passage)",
             "cause": cause or "cause non établie", "cause_connue": bool(cause), "statut": statut, "unite": unite,
             "premier_echec": C.date_fr(premier) if unite and C.nombre(premier) is not None else None}
        p["actions"] = A.pour_diagnostic(p, err, now)
        p["geste"] = ("Lire le journal de %s" % unite.replace(".service", "") if unite else "Lire le détail du bilan") + \
                     ("." if not any(a["id"] == "relancer_tache" for a in p["actions"]) else " ; la relance serait une proposition à confirmer.")
        pts.append(p)
    pts.sort(key=lambda p: (ORDRE[p["etat"]], p["sujet"]))
    return {"mesure": True, "releve": C.date_fr(bilan.get("quand")), "points": pts, "avertissements": av,
            "note": "" if pts else "Aucun point orange ou rouge au relevé du %s." % C.date_fr(bilan.get("quand"))}


def phrase(d, noms=()):
    """Texte court pour l'assistant, entièrement calculé ; MASQUÉ (adresses, chemins, comptes, hôtes, liens, clés, `noms`)."""
    if not d["mesure"] or not d["points"]:
        return C.masquer(d["note"], noms)
    L = ["%d point(s) à voir (relevé du %s) :" % (len(d["points"]), d["releve"])]
    for p in d["points"][:6]:
        L.append("- %s (%s) : %s Depuis : %s. Cause : %s. Geste : %s" % (p["sujet"], p["etat"], p["quoi"], p["depuis"], p["cause"], p["geste"]))
    L += ["Remarque : " + a for a in d["avertissements"]]
    return C.masquer("\n".join(L), noms)
