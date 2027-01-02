# -*- coding: utf-8 -*-
"""assistant_plus.rapport (v102) : rapport technique Markdown, ENTIÈREMENT CALCULÉ (santé, incidents, tâches, disques, qualité de la bibliothèque,
points à décider) à partir des relevés stockés. AUCUN modèle : l'introduction est calculée, rien n'est reformulé (un modèle pourrait inverser
le sens sans changer un chiffre). Lecture seule, aucun réseau. Rapport PARTAGEABLE : adresses IP, chemins absolus, adresses et noms de compte,
hôtes, liens, clés et les prénoms / noms de profils fournis par l'appelant (`noms`) sont masqués sur le texte final. Affichage : textContent."""
import os, re, sys, time
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import commun as C
import diagnostic as D


def introduction(diag, nb_echecs):
    if not diag["mesure"]:
        return "État de la station non mesuré : %s" % diag["note"]
    rouges = sum(1 for p in diag["points"] if p["etat"] == "rouge")
    return "Relevé du %s : %d point(s) rouge(s), %d point(s) orange(s), %d échec(s) de tâche sur les 30 derniers jours." % (
        diag["releve"], rouges, len(diag["points"]) - rouges, nb_echecs)


def _ligne_bilan(l, noms=()):
    return "| %s | %s | %s |" % (C.donnee(l.get("titre"), 60, noms), {"vert": "OK", "orange": "À voir", "rouge": "Problème"}.get(l.get("etat"), "?"), C.donnee(l.get("phrase"), 200, noms))


def rapport(bilan, erreurs=None, sante=None, etats=None, maintenant=None, noms=()):
    """-> texte Markdown masqué. Une source absente ou vieille est écrite « non mesuré »."""
    now = maintenant if maintenant is not None else time.time()
    diag = D.diagnostiquer(bilan, erreurs, etats, now, noms)
    err = erreurs if isinstance(erreurs, dict) and C.frais(erreurs.get("quand"), now, D.ERREURS_VIEUX_S) else None
    nb = len([e for e in ((err or {}).get("echecs") or []) if isinstance(e, dict)])
    L = ["# Rapport technique de la médiathèque", "", "_Rapport du %s, calculé à partir des relevés de la station._" % time.strftime("%d/%m/%Y %H:%M", time.localtime(now)), "",
         introduction(diag, nb), ""]
    L += ["- " + a for a in diag["avertissements"]] + ([""] if diag["avertissements"] else [])
    lignes = bilan.get("lignes") if isinstance(bilan, dict) and isinstance(bilan.get("lignes"), list) else []
    L += ["## Santé", ""]
    L += [diag["note"], ""] if not diag["mesure"] else ["| Sujet | État | Phrase |", "|---|---|---|"] + [_ligne_bilan(l, noms) for l in lignes if isinstance(l, dict)] + [""]
    L += ["## Incidents", ""]
    if not diag["mesure"]:
        L += ["Non mesuré.", ""]
    elif not diag["points"]:
        L += [diag["note"], ""]
    else:
        L += ["| Sujet | Depuis | Cause | Geste conseillé |", "|---|---|---|---|"]
        L += ["| %s | %s | %s | %s |" % (p["sujet"], p["depuis"], p["cause"], p["geste"]) for p in diag["points"]] + [""]
    L += ["## Tâches", ""]
    if err is None:
        L += ["Journal des échecs absent ou trop vieux : non mesuré.", ""]
    else:
        g = [x for x in (err.get("groupes") or []) if isinstance(x, dict) and x.get("classe") == "tache"]
        nc = [x for x in g if x.get("statut") == "non corrigé"]
        L += ["%d tâche(s) ont échoué dans les 30 derniers jours, dont %d non corrigée(s) (relevé du %s)." % (len(g), len(nc), C.date_fr(err.get("quand"))), ""]
        for x in g[:12]:
            f = C.nombre(x.get("fois"))
            L.append("- `%s` : %s fois, dernier échec %s, %s" % (re.sub(r"[^\w@.-]", "", str(x.get("unite")))[:60], "?" if f is None else int(f), C.date_fr(x.get("dernier")), C.donnee(x.get("statut"), 30, noms)))
        L += [""]
    L += ["## Disques", ""]
    dq = [l for l in lignes if isinstance(l, dict) and l.get("id") in ("trident", "pool", "place", "ssd")] if diag["mesure"] else []
    sante_ok = isinstance(sante, dict) and C.frais(sante.get("maj"), now, 3 * 86400)
    pl = (sante.get("place") or {}).get("disques") if sante_ok and isinstance(sante.get("place"), dict) else None
    L += ["- %s : %s" % (C.donnee(l.get("titre"), 60, noms), C.donnee(l.get("phrase"), 200, noms)) for l in dq]
    L += ["- " + C.donnee(x.get("phrase"), 200, noms) for x in (pl or []) if isinstance(x, dict) and x.get("phrase")]
    if not dq and not pl:
        L += ["Non mesuré."]
    L += ["", "## Qualité de la bibliothèque", ""]
    pt = sante.get("point") if sante_ok else None
    if not isinstance(pt, dict):
        L += ["Relevé de santé de la médiathèque absent ou vieux : non mesuré.", ""]
    else:
        def v(k, suf=""):
            x = C.nombre(pt.get(k))
            return "non mesuré" if x is None else ("%d%s" % (x, suf) if x == int(x) else ("%.1f%s" % (x, suf)).replace(".", ","))
        L += ["Relevé du %s (calculé le %s)." % (C.donnee(pt.get("date"), 12, noms), C.date_fr(sante.get("maj"))), "", "| Mesure | Valeur |", "|---|---:|"]
        for nom, k, s in (("Films", "films", ""), ("dont 4K", "films_4k", ""), ("dont Dolby Vision", "films_dv", ""), ("dont son sans perte", "films_sans_perte", ""),
                          ("dont Remux", "films_remux", ""), ("Films en version originale conforme", "vo_conformes_pct", " %"), ("Épisodes", "episodes", ""),
                          ("Épisodes en HD", "episodes_hd_pct", " %"), ("Épisodes en définition standard", "episodes_sd", ""), ("Épisodes absents", "episodes_absents", ""),
                          ("Films avec amélioration attendue", "attente_films", "")):
            L.append("| %s | %s |" % (nom, v(k, s)))
        L += [""]
    L += ["## Points à décider", ""]
    dec = ["%s : %s (%s)" % (p["sujet"], p["geste"], p["etat"]) for p in diag["points"] if p["statut"] == "non corrigé" or not p["cause_connue"]]
    L += ["- " + d for d in dec] if dec else ["Rien à décider d'après les relevés disponibles." if diag["mesure"] else "Non mesuré : rien ne peut être affirmé."]
    L += ["", "_Toute relance reste une proposition à confirmer par un adulte ; ce rapport n'exécute rien._", ""]
    return C.masquer("\n".join(L), noms)
