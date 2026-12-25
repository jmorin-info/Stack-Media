# -*- coding: utf-8 -*-
"""demandes.py : ce qui manque à la page « Demandes » (point 4 du 25/12 soir, chantier fonctions-20261225). Lecture seule, aucun réseau.

La page calcule en direct l'état de chaque demande (/w/demandes : code, progression, reste) : ce fichier ne le refait pas. Il donne :
  - par titre : qui a demandé et quand (registre « demandé par » de la page, profils/demandes-par.jsonl ; à défaut, date d'ajout hors des
    jours d'import d'installation, sans profil), et la date où il devient prenable en vidéo (calendrier) ;
  - par code de /w/demandes : le groupe, l'étape en mots, la phrase d'état ;
  - pour un blocage : ce qui bloque, ce que cela change, et les gestes qui ont VRAIMENT une route dans la page (lue en lecture seule :
    POST /w/action {type, id, action relancer|annuler}) ; les gestes dessinés sans route sont listés à part.
Phrases sans nom d'outil ni de site."""
import datetime, os

import fonctions_commun as F
import calendrier as CAL

ETAPES = ["demandé", "recherché", "trouvé", "en cours d'arrivée", "chez toi"]
# code de /w/demandes -> (groupe, étape dans ETAPES, étape de la maquette 1 demandé | 2 trouvé | 3 chez toi, phrase d'état)
CODES = {
    "recherche": ("en_attente", 1, 1, "Cherché en ce moment."),
    "introuvable": ("en_attente", 1, 1, "Cherché chaque nuit, pas encore trouvé."),
    "pause": ("en_attente", 0, 1, "En pause : il n'est plus cherché."),
    "attente": ("en_route", 2, 2, "Trouvé. On attend une demi-heure qu'une meilleure version paraisse."),
    "telechargement": ("en_route", 3, 2, "En route vers chez toi."),
    "import": ("en_route", 3, 2, "Dernière vérification avant d'être rangé."),
    "echec": ("a_decider", 3, 2, "L'arrivée s'est arrêtée en route."),
    "bloque": ("a_decider", 3, 2, "Reçu, mais pas rangé : le fichier demande un coup d'œil."),
    "partiel": ("a_decider", 4, 3, "Une partie est chez toi, il en manque encore."),
    "disponible": ("arrivees", 4, 3, "Chez toi."),
}
GROUPES = [("a_decider", "À toi de décider"), ("en_route", "En route"), ("en_attente", "En attente"), ("arrivees", "Arrivées cette semaine")]

# gestes qui existent réellement dans la page (serveur.py, action_web ; lu le 25/12 en lecture seule)
G_RELANCER = {"id": "relancer", "libelle": "Chercher encore", "route": "POST /w/action", "corps": {"action": "relancer"},
              "note": "une recherche complète, au plus une fois par quart d'heure et par titre"}
G_ANNULER = {"id": "annuler", "libelle": "Annuler la demande", "route": "POST /w/action", "corps": {"action": "annuler"},
             "note": "refusé si un fichier est déjà chez toi (il faut alors « Supprimer »)"}
G_ATTENDRE = {"id": "attendre", "libelle": "Attendre", "route": None, "corps": None, "note": "rien à envoyer : la carte se referme"}
BLOCAGES = {
    "echec": {"quoi": "L'arrivée s'est arrêtée en route.",
              "consequence": "Le titre n'est pas chez toi. Une autre version peut être cherchée.",
              "gestes": [G_RELANCER, G_ANNULER]},
    "bloque": {"quoi": "Le fichier est arrivé, mais il n'a pas pu être rangé tout seul.",
               "consequence": "Il n'est pas encore lisible. Rien n'est perdu : il attend un coup d'œil.",
               "gestes": [G_ATTENDRE, G_ANNULER], "titulaire": True},
    "partiel": {"quoi": "Une partie des épisodes n'a pas encore été trouvée.",
                "consequence": "Le reste est chez toi et se regarde déjà.",
                "gestes": [G_ATTENDRE, G_RELANCER]},
    "introuvable": {"quoi": "Aucune version convenable n'a encore été trouvée.",
                    "consequence": "Rien à faire : il sera pris dès qu'une version convenable paraît.",
                    "gestes": [G_ATTENDRE, G_ANNULER]},
    "pause": {"quoi": "Il n'est plus cherché.",
              "consequence": "Il n'arrivera pas tant que la recherche n'est pas reprise.",
              "gestes": [G_RELANCER, G_ANNULER],
              "note": "« Chercher encore » lance une recherche, mais ne remet pas le titre en recherche chaque nuit : il n'y a pas de route pour ça."},
}
SANS_ROUTE = [
    {"id": "prendre_en_attendant", "libelle": "Prendre en attendant",
     "pourquoi": "prendre une version sans français en attendant la bonne : aucune route dans la page"},
    {"id": "qualite_moindre", "libelle": "Accepter une qualité moindre",
     "pourquoi": "prendre une version en dessous de la qualité voulue : aucune route dans la page"},
    {"id": "reprendre_recherche", "libelle": "Reprendre la recherche",
     "pourquoi": "remettre un titre en pause en recherche chaque nuit : aucune route (« Chercher encore » ne cherche qu'une fois)"},
]


def calculer(D, C=None):
    noms = {p["id"]: p.get("nom") for p in D.profils}
    dem = CAL.dates_demande(D)
    # séries : même règle que les films (date d'ajout hors des jours d'import d'installation, série encore incomplète)
    par_jour = {}
    for s in D.series_tmdb.values():
        par_jour[s.get("ajoute")] = par_jour.get(s.get("ajoute"), 0) + 1
    for f in D.radarr.values():
        par_jour[f.get("ajoute")] = par_jour.get(f.get("ajoute"), 0) + 1
    borne = max([j for j, n in par_jour.items() if j and n >= 50] or [""])
    for genre, t, a in [("tv", t, s.get("ajoute")) for t, s in D.series_tmdb.items()] + [("movie", t, f.get("ajoute")) for t, f in D.radarr.items()]:
        if a and a > borne and F.jour(a):            # films déjà arrivés compris (« Arrivées cette semaine » : qui et quand)
            d = dem.setdefault((genre, t), {})
            if None not in d:
                d[None] = int(datetime.datetime.combine(F.jour(a), datetime.time()).timestamp())
    registre = {}
    for x in F.lire_jsonl(os.path.join(F.DATA, "profils/demandes-par.jsonl")):
        if x.get("sorte") != "prevenir" and str(x.get("tmdb") or "").isdigit() and x.get("t"):
            registre.setdefault((x.get("type"), int(x["tmdb"])), []).append((int(x["t"]), x.get("profil")))
    titres = {}
    cal = (C or {}).get("titres") or {}
    for (genre, t), d in dem.items():
        if genre not in ("movie", "tv"):
            continue
        cle = ("film-%d" if genre == "movie" else "serie-%d") % t
        par = []
        for q, p in sorted(registre.get((genre, t)) or []):
            if p and p not in [x["profil"] for x in par]:
                par.append({"profil": p, "nom": noms.get(p), "quand": q})
        quand = d.get(None)
        x = {"demande_par": par, "demande_le": quand, "source": "registre" if par else "ajout",
             "phrase": None, "prenable": None}
        if par:
            x["phrase"] = "Demandé par %s le %s." % (" et ".join(y["nom"] or y["profil"] for y in par),
                                                     F.date_fr(datetime.date.fromtimestamp(par[0]["quand"])))
        elif quand:
            x["phrase"] = "Demandé le %s." % F.date_fr(datetime.date.fromtimestamp(quand))
        c = cal.get(cle) or {}
        if c.get("prenable") and str(c["prenable"].get("date") or "") >= D.auj.isoformat():     # pas encore prenable en vidéo
            x["prenable"] = {"date": c["prenable"].get("date"), "phrase": c["prenable"].get("phrase")}
        titres[cle] = x
    return {"genere": F.date_courte(D.auj), "maj": int(F.maintenant()),
            "etapes": ETAPES, "groupes": [{"id": i, "libelle": l} for i, l in GROUPES],
            "codes": {k: {"groupe": g, "etape": e, "etape_mots": ETAPES[e], "etape_maquette": m, "phrase": p} for k, (g, e, m, p) in CODES.items()},
            "blocages": BLOCAGES, "gestes_sans_route": SANS_ROUTE, "titres": titres,
            "forme": "titres{film-|serie-<tmdb>: {demande_par[{profil, nom, quand (epoch)}] (registre de la page ; vide si demandé avant le "
                     "registre), demande_le (epoch)|null, source registre|ajout, phrase|null, prenable{date, phrase}|null}} ; "
                     "codes{code de /w/demandes: {groupe, etape (index dans etapes), etape_mots, etape_maquette 1-3, phrase}} ; "
                     "groupes[{id, libelle}] (ordre d'affichage) ; blocages{code: {quoi, consequence, gestes[{id, libelle, route|null, "
                     "corps (à compléter par type et id)|null, note}], titulaire?, note?}} ; gestes_sans_route[{id, libelle, pourquoi}]"}
