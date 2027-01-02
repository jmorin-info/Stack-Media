#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fonctions.py : calcul des données des fonctions de la page (chantier fonctions-20261225). Aucun réseau, lecture seule de la pile.

Écrit sous config/demandes/data/fonctions/ (propriétaire media, 644 ; la page les lit sous /data/fonctions/) :
  sagas.json (+ sagas/<id>.json)   sagas et univers, source unique
  calendrier.json, calendrier-pour-toi.ics (+ calendrier-pour-toi-<profil>.ics)   calendrier des sorties
  reprises.json                    « Reprendre partout »
  vus/<profil>.json, vus.json      ce que chaque profil a vu, temps mesuré, prochain épisode (une seule règle, F.REGLE_VUS)
  ensemble.json                    « À voir ensemble » (décisions écrites par la page sous data/ensemble/decisions/)
  ce-soir.json, pret.json          « Ce soir » et « Prêt pour ce soir »
  sante.json, sante-historique.json   santé de la médiathèque
  fiches/<film|serie>-<tmdb>.json, fiches/index.json, personnes.json   fiche enrichie
  nouveau.json                     « Nouveau chez toi » : arrivées réelles et montées de qualité, 7 et 30 jours
  pour-toi.json                    « Pour toi » : rayons nommés par profil, une raison par titre
  recap-semaine.json               « Ta semaine » : 7 derniers jours par profil
  demandes.json                    « Demandes » : qui a demandé et quand, étapes en mots, blocages et gestes réels
  fel.json                         films qui existent en vrai FEL (lot E, 30/12 : information seulement), depuis le cache du relevé de nuit fel.py
  etat.json                        durée et poids de chaque fichier, erreurs
Préalable : /var/lib/media-fonctions/releve.json (releve.py, Radarr et Sonarr relus en local) ; sans lui, calendrier et sagas sont partiels.

usage : fonctions.py --simuler | --appliquer | --retour   [--seulement sagas,calendrier,reprises,ensemble,ce-soir,sante,fiches,nouveau,pour-toi,recap,demandes]
"""
import datetime, json, os, shutil, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fonctions_commun as F  # noqa: E402

TOUTES = ["sagas", "calendrier", "reprises", "ensemble", "ce-soir", "sante", "fiches", "nouveau", "pour-toi", "recap", "demandes", "fel"]
SAUVEGARDES = os.environ.get("FONCTIONS_SAUVEGARDES", "/var/lib/autre-service/sauvegardes/fonctions-20261225")
ARRIVEES = os.path.join(F.ETAT, "arrivees.json")   # {cle: epoch} dernière arrivée réelle, gardée au-delà des 35 jours d'historique local


AFFICHES = None            # clés des titres qui ont une affiche locale (images.json), lues une fois par passage
FORME_AFFICHES = (" ; à côté de chaque `affiche` : affiche_distante (adresse d'origine)|null, affiche_locale{petite (185 px), grande (342 px)}|null "
                  "(affiche locale du titre ; `affiche` pointe dessus quand la route d'images de la page est en service)")


def _json(d, affiches=False):
    """Texte d'une sortie. Point 2 du 25/12 (nuit), avec affiches=True : chaque carte qui porte `affiche` reçoit `affiche_distante` et
    `affiche_locale`, sur une copie (le résultat d'un calcul sert encore aux suivants). Les fiches n'y passent pas (leur index porte
    déjà l'affiche locale ; 1 170 fichiers resteraient à réécrire pour rien)."""
    t = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    if affiches and AFFICHES is not None and '"affiche":' in t:
        c = json.loads(t)
        if F.poser_affiches(c, AFFICHES):
            if isinstance(c, dict) and isinstance(c.get("forme"), str):
                c["forme"] += FORME_AFFICHES
            t = json.dumps(c, ensure_ascii=False, separators=(",", ":"))
    return t + "\n"


def main(a):
    mode = a[0] if a else ""
    if mode not in ("--simuler", "--appliquer", "--retour"):
        print("usage : fonctions.py --simuler | --appliquer | --retour [--seulement a,b]", file=sys.stderr)
        return 2
    if mode == "--retour":
        if os.path.isdir(F.SORTIE):
            dest = os.path.join(SAUVEGARDES, "retour", time.strftime("%Y%m%d-%H%M%S"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(F.SORTIE, dest)
            print("sorties mises de côté :", dest)
        return 0
    seul = TOUTES
    if "--seulement" in a:
        seul = [x for x in a[a.index("--seulement") + 1].split(",") if x in TOUTES]
    import donnees, sagas, calendrier, reprises, ensemble, ce_soir, sante, fiches, nouveau, pour_toi, recap, demandes, vus_profils, completude, fel
    global AFFICHES
    AFFICHES = F.affiches_locales()
    ecrire = mode == "--appliquer"
    etat = F.lire_json(os.path.join(F.SORTIE, "etat.json"), {}) or {}
    etat.setdefault("fichiers", {})
    etat["erreurs"] = {}
    sorties = {}            # chemin relatif -> texte
    t0 = time.time()
    D = donnees.Donnees()
    t_charge = round(time.time() - t0, 2)
    rel = D.releve
    print("données chargées en %.2f s (relevé local du %s)" % (t_charge, datetime.datetime.fromtimestamp(rel.get("radarr_quand") or 0).strftime("%d/%m %H:%M")
                                                              if rel.get("radarr_quand") else "— absent"))
    etat["series_signalees"] = D.series_signalees
    for x in D.series_signalees:            # « <4> » : niveau avertissement du journal système (l'unité ne garde pas les messages ordinaires)
        if x["etat"] != "box":
            print("<4>série %s : « %s » (tvdb %s, %s épisodes), pas d'identifiant TMDb trouvé" % (
                "ÉCARTÉE" if x["etat"] == "ecartee" else "gardée sous une clé de repli", x["titre"], x["tvdb"], x["episodes"]), file=sys.stderr)
        else:
            print("série « %s » : identifiant TMDb %s retrouvé par la base de la télé (tvdb %s)" % (x["titre"], x["tmdb"], x["tvdb"]))
    S = R = None
    mesures = {}

    def faire(nom, fn):
        t = time.time()
        try:
            r = fn()
            mesures[nom] = round(time.time() - t, 3)
            return r
        except Exception as e:
            import traceback
            etat["erreurs"][nom] = "%s : %s" % (type(e).__name__, str(e)[:200])
            print("ERREUR %s : %s" % (nom, traceback.format_exc()), file=sys.stderr)
            return None
    if {"sagas", "calendrier", "ce-soir", "fiches", "pour-toi"} & set(seul):
        S = faire("sagas", lambda: sagas.calculer(D))
    if S and "sagas" in seul:
        index = {k: v for k, v in S.items() if k not in ("sagas", "par_film")}
        index["forme"] = ("sagas[{id, nom, univers, possedes, total_sortis, a_venir, enfants, affiche, affiche_tmdb, resume, annonce{cle, tmdb, titre, annee, salle{t, pays_nom}|null, video{t, t_min, t_max, estimee, pays_nom}|null, t, estimee, dans_radarr, phrase}|null (prochain film annoncé ; dates en epoch), profils{profil: {vus, prochain, phrase} (prochain et phrase seulement si vus > 0 ; sinon voir le détail)}, "
                          "nb_manquants, en_dessous}] ; détail complet : sagas/<id>.json (" + S["forme"].split("sagas[")[1].split("] ;")[0] + ") ; sagas/par-film.json : {tmdb: [{saga, rang, sur, ordre}]}")
        index["sagas"] = [{k: s[k] for k in ("id", "nom", "univers", "possedes", "total_sortis", "a_venir", "enfants", "affiche", "affiche_tmdb", "resume", "annonce")}
                          | {"profils": {p: ({"vus": x["vus"], "prochain": x["prochain"], "phrase": x["phrase"]} if x["vus"] else {"vus": 0})
                                         for p, x in s["profils"].items()}}
                          | {"nb_manquants": len(s["manquants"]), "en_dessous": sum(1 for v in s["volets"].values() if v.get("en_dessous"))} for s in S["sagas"]]
        sorties["sagas.json"] = _json(index, True)
        sorties["sagas/par-film.json"] = _json(S["par_film"])
        for s in S["sagas"]:
            sorties["sagas/%s.json" % s["id"]] = _json(dict(s, genere=S["genere"]), True)
    if {"reprises", "ce-soir"} & set(seul):
        R = faire("reprises", lambda: reprises.calculer(D, S))
        if R and "reprises" in seul:
            sorties["reprises.json"] = _json(R, True)
    C = None
    if "calendrier" in seul:
        C = faire("calendrier", lambda: calendrier.calculer(D, S))
        if C:
            sorties["calendrier.json"] = _json(C, True)
            for i, p in enumerate(D.adultes):
                txt = calendrier.ics(C, p["id"])
                sorties["calendrier-pour-toi.ics" if i == 0 else "calendrier-pour-toi-%s.ics" % p["id"]] = txt
                sorties["calendrier-suivis.ics" if i == 0 else "calendrier-suivis-%s.ics" % p["id"]] = calendrier.ics(C, p["id"], True)   # moonlight-suivis-20261228
    if "demandes" in seul:            # point 4 du 25/12 soir
        r = faire("demandes", lambda: demandes.calculer(D, C))
        if r:
            sorties["demandes.json"] = _json(r)
    E_ = None
    if {"ensemble", "ce-soir"} & set(seul):
        E_ = faire("ensemble", lambda: ensemble.calculer(D))
    if "ce-soir" in seul:
        r = faire("ce-soir", lambda: ce_soir.calculer(D, S, R, E_))
        if r:
            sorties["ce-soir.json"] = _json(r[0], True)
            sorties["pret.json"] = _json(r[1])
    if "ensemble" in seul:            # coherence-20261225 : vus/<profil>.json, la même réponse pour tous les écrans
        for pid, x in (faire("vus", lambda: vus_profils.calculer(D)) or {}).items():
            sorties["vus/%s.json" % pid] = _json(x)
    if "ensemble" in seul:            # « vu » : bilan des sources et décisions « Déjà vu » en lot (écrites par la page)
        anc = F.lire_json(os.path.join(F.ETAT, "vus-anciens.json"), {}) or {}
        sorties["vus.json"] = _json({
            "genere": F.date_courte(D.auj), "maj": int(F.maintenant()),
            "decisions": {"dossier": "/data/vus-lot/decisions/",
                          "forme": "un fichier .json par geste (temporaire puis renommage) : {action vu|pas_vu, profil, films[tmdb], series[tmdb] "
                                   "(série entière), saga (id de sagas.json)|null, quand (epoch)} ; appliqué dans l'ordre de « quand », le dernier "
                                   "a raison ; relu à chaque calcul et dès qu'un fichier arrive (media-fonctions-ensemble.path)"},
            "sources": {"tv_avant_pause": "relevé de la TV (biblio-releve.json)", "sauvegarde_box": anc.get("source"),
                        "sauvegarde_box_films": sum(len(x.get("films") or []) for x in (anc.get("profils") or {}).values()),
                        "sauvegarde_box_episodes": sum(len(x.get("episodes") or []) for x in (anc.get("profils") or {}).values()),
                        "regle": F.REGLE_VUS, "par_profil": "vus/<profil>.json", "journal_depuis": "2026-12-19", "notes": "une note d'au moins une étoile = vu", "page": "marques « vu » de la page",
                        "lots": len(D.vus.lots)},
            "profils": {p["id"]: {"films_vus": sum(1 for k, v in D.vus.par.get(p["id"], {}).items() if v == "vu" and k.startswith("movie:")),
                                  "episodes_vus": sum(1 for k, v in D.vus.par.get(p["id"], {}).items() if v == "vu" and k.count(":") == 3),
                                  "series_vues": sum(1 for k, v in D.vus.par.get(p["id"], {}).items() if v == "vu" and k.count(":") == 1 and k.startswith("tv:"))}
                        for p in D.profils},
            "lots": [{"profil": x["profil"], "action": x["action"], "saga": x.get("saga"), "n": x["n"], "quand": x.get("quand")} for x in D.vus.lots[-50:]],
            "forme": "decisions{dossier, forme} ; sources{…} ; profils{profil: {films_vus, episodes_vus, series_vues}} ; lots[{profil, action, saga, n, quand}] (50 derniers)"})
    if E_ and "ensemble" in seul:
        sorties["ensemble.json"] = _json(E_, True)
    if "sante" in seul:
        s = faire("sante", lambda: sante.calculer(D))
        if s:
            h = sante.historique(s, os.path.join(F.SORTIE, "sante-historique.json"))
            sorties["sante.json"] = _json(s)
            sorties["sante-historique.json"] = _json(h)
    N = None                          # points 1, 2 et 4 du 25/12 : « Nouveau chez toi », « Pour toi », « Ta semaine » (avant les fiches : leur index en a besoin)
    if {"nouveau", "pour-toi", "recap", "fiches"} & set(seul):
        N = faire("nouveau", lambda: nouveau.calculer(D))
        if N and "nouveau" in seul:
            sorties["nouveau.json"] = _json(N, True)
    fiches_cles = registre = None
    if "fiches" in seul:
        r = faire("fiches", lambda: fiches.calculer(D, S))
        if r:
            fi, pers = r
            fiches_cles = set()
            for cle, x in fi.items():
                sorties["fiches/%s.json" % cle] = _json(x)
                fiches_cles.add(cle + ".json")
            # point 2 du 25/12 soir : index de la médiathèque (sorte, vu, dv, langues, sous-titres, date d'arrivée réelle, affiche locale)
            registre = F.lire_json(ARRIVEES, {}) or {}
            evs, mes = [], None
            try:
                evs, mes, _ = nouveau.evenements(D)
            except Exception as e:
                etat["erreurs"]["fiches-index"] = "%s : %s" % (type(e).__name__, str(e)[:200])
            imgs = (F.lire_json(os.path.join(F.SORTIE, "images.json"), {}) or {}).get("titres") or {}
            ix = faire("fiches-index", lambda: fiches.index(D, fi, evs, mes, registre, imgs))
            if ix:
                sorties["fiches/index.json"] = _json(ix)
                registre = {x["cle"]: x["ajoute"] for x in ix["titres"] if x.get("ajoute")}
            else:
                sorties["fiches/index.json"] = _json({"genere": F.date_courte(D.auj), "forme": "cles[] : fiches présentes (fiches/<cle>.json)", "cles": sorted(fi)})
                registre = None
            # fiches-completes-20261228 : taux de remplissage des fiches, mesuré tout seul à chaque passage
            c_ = faire("completude", lambda: completude.calculer(fi, imgs, completude.metas(), F.lire_json(os.path.join(F.SORTIE, "completude.json"), {})))
            if c_:
                sorties["completude.json"] = _json(c_)
            sorties["personnes.json"] = _json({"genere": F.date_courte(D.auj), "forme": "realisateurs|acteurs{nom: [cle]} (au moins 2 titres chez toi, plus récents d'abord)",
                                               **pers})
    if "pour-toi" in seul:
        r = faire("pour-toi", lambda: pour_toi.calculer(D, S, N))
        if r:
            sorties["pour-toi.json"] = _json(r, True)
    if "recap" in seul:
        r = faire("recap", lambda: recap.calculer(D, N))
        if r:
            sorties["recap-semaine.json"] = _json(r, True)
    if "fel" in seul:                 # lot E (30/12) : vrai FEL, information seulement ; cache du relevé de nuit, aucun réseau ici
        r = faire("fel", fel.calculer)
        if r:
            sorties["fel.json"] = _json(r)
    # ---------------------------------------------------------------- bilan
    tailles = {}
    for k, v in sorted(sorties.items()):
        if "/" in k and not k.startswith("fiches/index"):
            d = k.split("/")[0]
            tailles.setdefault(d + "/*", [0, 0])
            tailles[d + "/*"][0] += 1
            tailles[d + "/*"][1] += len(v.encode())
        else:
            tailles[k] = len(v.encode())
    for k, v in tailles.items():
        print("  %-32s %s" % (k, ("%d fichiers, %d octets (max %d)" % (v[0], v[1], max(len(sorties[x].encode()) for x in sorties if x.startswith(k[:-1]) and not x.endswith("index.json"))))
                                  if isinstance(v, list) else "%d octets" % v))
    print("mesures (s) :", mesures, "; total %.2f s" % (time.time() - t0))
    if not ecrire:
        print("simulation : rien n'est écrit")
        return 1 if etat["erreurs"] else 0
    ecrits = 0
    for k, v in sorties.items():
        ch = os.path.join(F.SORTIE, k)
        try:
            with open(ch, encoding="utf-8", newline="") as f:
                if f.read() == v:
                    continue
        except OSError:
            pass
        F.ecrire_texte(ch, v)
        ecrits += 1
    if registre:
        F.ecrire_json(ARRIVEES, registre)
    for dossier, garder in (("fiches", fiches_cles), ("sagas", {k.split("/", 1)[1] for k in sorties if k.startswith("sagas/")} if S and "sagas" in seul else None)):
        if garder is None:
            continue
        d = os.path.join(F.SORTIE, dossier)
        for n in os.listdir(d) if os.path.isdir(d) else []:
            if n.endswith(".json") and n not in ("index.json", "par-film.json") and n not in garder:
                os.remove(os.path.join(d, n))
    for k, v in tailles.items():
        etat["fichiers"][k] = {"octets": v[1] if isinstance(v, list) else v, "nb": v[0] if isinstance(v, list) else 1, "quand": int(F.maintenant())}
    etat.update(maj=int(F.maintenant()), duree_s=round(time.time() - t0, 2), mesures=mesures, chargement_s=t_charge,
                releve_local=datetime.datetime.fromtimestamp(rel.get("radarr_quand") or 0).isoformat() if rel.get("radarr_quand") else None,
                releve_erreurs={k: rel.get(k + "_erreur") for k in ("radarr", "sonarr") if rel.get(k + "_erreur")})
    F.ecrire_json(os.path.join(F.SORTIE, "etat.json"), etat, compact=False)
    print("écrit : %d fichiers changés sous %s" % (ecrits, F.SORTIE))
    return 1 if etat["erreurs"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
