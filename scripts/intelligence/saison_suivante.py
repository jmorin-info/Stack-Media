#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""saison_suivante.py (ia-autour-20261225, amélioration 5, accord de jmorin du 25/12) : « demander seule la saison suivante d'une série
suivie, sous plafond ». LIVRÉ EN SIMULATION : ce script ne demande RIEN (aucun appel à Sonarr ni à Ombi, aucune recherche chez les
indexeurs). Il écrit :
  - la rangée de propositions par profil (« La saison 3 de X est disponible : la demander ? ») :
    config/demandes/data/intelligence/saison-suivante/propositions-<profil>.json ;
  - la liste de ce que la demande automatique AURAIT demandé, plafonds appliqués : .../simulation.json (cette nuit et les 7 prochaines).
Règles de la demande automatique (toutes requises) :
  - profil adulte qui SUIT la série : un épisode vu depuis 30 jours au plus, ou « Me prévenir » touché pour la série ;
  - saison précédente vue à plus de 80 % (épisodes diffusés de cette saison) par ce profil ;
  - saison suivante déjà diffusée en entier ou en cours (au moins un épisode diffusé), absente du disque, pas déjà surveillée par Sonarr ;
  - plafonds durs : 1 saison par nuit, 3 par semaine glissante, et pas plus que le plafond « saisons » de config/plafond-nuit.json ;
  - animé : la demande devra passer épisode par épisode (jamais de recherche « de saison ») ; budget indexeurs 300 requêtes / h, 100 de
    17:00 à 23:00 : la simulation compte les requêtes que ça coûterait (1 par épisode) et reporte à la nuit suivante si ça dépasse ;
  - qualité et langues : celles du profil de qualité Sonarr de la série (inchangées) ;
  - chaque demande serait écrite au journal des décisions avec sa raison et annulable (forme donnée dans simulation.json, `decision`).
Saisons annoncées (data/sorties/dates.json, `a_venir_connu`, recoupées par deux sources) : proposées seulement (« annoncée pour le… »).
Modes : --simuler (calcule, affiche) | --appliquer (écrit les fichiers de proposition et de simulation, RIEN n'est demandé) | --retour
        | --annuler <cle> <saison> (défait une demande automatique : remet la surveillance comme avant, ne supprime aucun fichier).

SUITE (amélioration 8) : l'action réelle et son annulation sont écrites (agir, annuler, classe Voies) mais l'automatisme reste INACTIF tant que
config/intelligence/reglages.json ne porte pas {"saison_suivante": {"active": true}} (absent = inactif). Inactif, --appliquer écrit en plus
a-valider.json : la première demande que l'automatisme ferait cette nuit, à montrer à jmorin avant d'activer. Actif, --appliquer demande
par les voies existantes : surveillance de la saison dans Sonarr puis recherche (saison entière ; animé : épisode par épisode, 20 par
passage), APRÈS le plafond commun (plafond_nuit.autoriser, file « saison-suivante », genre « saison », classe « qualite ») et le budget des
indexeurs ; chaque demande, refus ou annulation est une ligne de /var/lib/media-intelligence/saison-suivante.jsonl (source « saison-suivante »
du journal des décisions). Gestes de la page : un fichier par geste dans saison-suivante/decisions/ (contrat : plan/ia-autour-20261225/SAISON-SUIVANTE.md)."""
import datetime, json, os, sqlite3, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import intel_commun as ic

DOSSIER = os.path.join(ic.SORTIE, "saison-suivante")
SONARR = os.environ.get("SAISON_SONARR_DB", os.path.join(ic.RACINE, "config/sonarr/sonarr.db"))
PLAFOND = os.path.join(ic.RACINE, "config/plafond-nuit.json")
JOURNAL_SIM = os.path.join(ic.ETAT, "saison-suivante-simulation.jsonl")
SUIT_JOURS, SEUIL_VU, PAR_NUIT, PAR_SEMAINE = 30, 0.80, 1, 3
BUDGET_HEURE, BUDGET_SOIREE = 300, 100
JOURNAL = os.path.join(ic.ETAT, "saison-suivante.jsonl")
GESTES = os.path.join(DOSSIER, "decisions")
FILE, ANIME_PAR_PASSAGE = "saison-suivante", 20


def actif():
    return (ic.reglages().get("saison_suivante") or {}).get("active") is True


class Voies:
    """Voies existantes (Sonarr par scripts/trident/api.py, budget des indexeurs, plafond commun). Remplacée par une doublure dans les essais."""

    def __init__(self):
        for d in ("scripts/qualite", "scripts/trident", "scripts"):
            sys.path.insert(0, os.path.join(ic.RACINE, d))
        import qualite_lib, plafond_nuit  # noqa: E401
        from api import call
        self.q, self.p, self.call = qualite_lib, plafond_nuit, call

    def serie(self, tmdb):
        return next((x for x in self.call("sonarr", "GET", "/series") or [] if x.get("tmdbId") == tmdb), None)

    def episodes(self, sid):
        return self.call("sonarr", "GET", "/episode", params={"seriesId": sid}) or []

    def surveiller_saison(self, sid, saison, oui):
        x = self.call("sonarr", "GET", "/series/%d" % sid)
        for sn in x.get("seasons") or []:
            if sn.get("seasonNumber") == saison:
                sn["monitored"] = bool(oui)
        self.call("sonarr", "PUT", "/series/%d" % sid, x)

    def surveiller_episodes(self, eids, oui):
        if eids:
            self.call("sonarr", "PUT", "/episode/monitor", {"episodeIds": list(eids), "monitored": bool(oui)})

    def chercher_saison(self, sid, saison):
        self.call("sonarr", "POST", "/command", {"name": "SeasonSearch", "seriesId": sid, "seasonNumber": saison})

    def chercher_episode(self, eid):
        self.call("sonarr", "POST", "/command", {"name": "EpisodeSearch", "episodeIds": [eid]})

    def budget(self, cout):
        return self.q.budget_requetes(cout, fond=True)

    def reserver(self, cout, motif):
        return self.q.reserver_requetes(cout, motif)

    def plafond(self, titre):
        return self.p.autoriser(FILE, "saison", classe="qualite", titre=titre)

    def noter_plafond(self, titre):
        self.p.noter(FILE, "saison", titre=titre, classe="qualite")

    def reste_plafond(self, maintenant):
        e, lim = self.p.etat_nuit(maintenant), self.p.limites("qualite")
        return max(0, int(lim["saisons"] - e["saisons"]))


def journal():
    return list(ic.lire_jsonl(JOURNAL, 2000))


def en_cours(J):
    """{(cle, saison): ligne} des demandes automatiques faites et non annulées ; et l'ensemble des (cle, saison) annulées (jamais redemandées seules)."""
    faites, annulees = {}, set()
    for x in J:
        k = (x.get("cle"), x.get("saison"))
        if x.get("resultat") == "demande":
            faites[k] = x
        elif x.get("resultat") == "annule":
            faites.pop(k, None)
            annulees.add(k)
    return faites, annulees


def agir(plan, voies, maintenant, J=None, ecrire=True):
    """Demande RÉELLE des saisons prévues pour la nuit en cours. Appelée seulement si l'automatisme est actif. -> lignes de journal écrites."""
    J = journal() if J is None else J
    faites, annulees = en_cours(J)
    semaine = sum(1 for x in J if x.get("resultat") == "demande" and x.get("quand", 0) > maintenant - 7 * 86400 and (x.get("cle"), x.get("saison")) in faites)
    debut = planifier([], maintenant, 0, 0, rendre_debut=True)
    out = []
    for a in plan:
        k = (a["cle"], a["saison"])
        if a.get("refus") or a.get("nuit") != int(debut) or k in faites or k in annulees:
            continue
        base = {"quand": int(maintenant), "cle": a["cle"], "tmdb": a["tmdb"], "titre": a["titre"], "saison": a["saison"], "profil": a["profil"],
                "acteur": FILE, "raison": a["raison"]}
        titre_p = "%s S%02d" % (a["titre"], a["saison"])
        if semaine >= PAR_SEMAINE:
            out.append(dict(base, resultat="refus", pourquoi="déjà %d saisons demandées seules cette semaine" % PAR_SEMAINE))
            continue
        ok, r = voies.plafond(titre_p)
        if not ok:
            out.append(dict(base, resultat="refus", pourquoi=r))
            continue
        s = voies.serie(a["tmdb"])
        if not s:
            out.append(dict(base, resultat="refus", pourquoi="série introuvable dans le gestionnaire des séries"))
            continue
        eps = [e for e in voies.episodes(s["id"]) if e.get("seasonNumber") == a["saison"]]
        manquants = [e for e in eps if not e.get("hasFile") and e.get("airDateUtc") and ic.epoch(e["airDateUtc"]) <= maintenant]
        cout = min(len(manquants), ANIME_PAR_PASSAGE) if a.get("anime") else 1
        if not manquants or not voies.budget(cout):
            out.append(dict(base, resultat="refus", pourquoi="aucun épisode diffusé manquant" if not manquants else "budget des recherches atteint pour cette heure"))
            continue
        avant = {"saison": next((bool(x.get("monitored")) for x in s.get("seasons") or [] if x.get("seasonNumber") == a["saison"]), False),
                 "episodes": {str(e["id"]): bool(e.get("monitored")) for e in eps}}
        voies.surveiller_saison(s["id"], a["saison"], True)
        voies.surveiller_episodes([e["id"] for e in eps], True)
        voies.reserver(cout, FILE)
        if a.get("anime"):
            for e in manquants[:ANIME_PAR_PASSAGE]:
                voies.chercher_episode(e["id"])
        else:
            voies.chercher_saison(s["id"], a["saison"])
        voies.noter_plafond(titre_p)
        semaine += 1
        faites[k] = True
        out.append(dict(base, resultat="demande", sonarr=s["id"], avant=avant, annulable=True, episodes=len(manquants),
                        methode="épisode par épisode" if a.get("anime") else "saison entière",
                        pourquoi="saison %d demandée seule : %s" % (a["saison"], a["raison"])))
    if ecrire and out:
        ic.ajouter_jsonl(JOURNAL, out)
    return out


def annuler(cle, saison, voies, maintenant, profil="", J=None, ecrire=True):
    """Défait une demande automatique : la surveillance de la saison et de chaque épisode revient à ce qu'elle était. Aucun fichier n'est supprimé
    (un épisode déjà arrivé reste) ; la saison n'est plus jamais redemandée seule. -> ligne de journal, ou None si rien à annuler."""
    d = en_cours(journal() if J is None else J)[0].get((cle, int(saison)))
    if not isinstance(d, dict):
        return None
    av = d.get("avant") or {}
    for etat in (True, False):
        voies.surveiller_episodes([int(e) for e, m in (av.get("episodes") or {}).items() if m is etat], etat)
    voies.surveiller_saison(d["sonarr"], int(saison), bool(av.get("saison")))
    x = {"quand": int(maintenant), "cle": cle, "tmdb": d.get("tmdb"), "titre": d.get("titre"), "saison": int(saison), "profil": profil or d.get("profil"),
         "acteur": FILE, "resultat": "annule", "pourquoi": "demande automatique annulée : la surveillance est revenue comme avant, aucun fichier supprimé"}
    if ecrire:
        ic.ajouter_jsonl(JOURNAL, [x])
    return x


def lire_gestes():
    """Gestes écrits par la page (un fichier par geste) : {quand, profil, cle, saison, geste: annuler | pas_pour_moi}."""
    out = []
    try:
        noms = sorted(n for n in os.listdir(GESTES) if n.endswith(".json"))
    except OSError:
        return out
    for n in noms:
        x = ic.lire_json(os.path.join(GESTES, n), None)
        if isinstance(x, dict) and x.get("geste") in ("annuler", "pas_pour_moi") and isinstance(x.get("cle"), str) and isinstance(x.get("quand"), (int, float)):
            out.append(dict(x, _fichier=n))
    return out


def ecarter_gouts(props, auto, gouts_par_profil):
    """Goûts corrigeables (gouts_profil.py) : une série écartée par un profil ne lui est JAMAIS proposée, et n'est jamais demandée seule en
    son nom. Fonction pure. gouts_par_profil : {profil: fiche de goûts ou None}. -> (props, auto, [(profil, cle)] retirés)."""
    ecartes = {pid: {x.get("cle") for x in ((g or {}).get("titres") or {}).get("ecartes") or [] if isinstance(x, dict)} for pid, g in (gouts_par_profil or {}).items()}
    retires = []
    props2 = {}
    for pid, L in props.items():
        props2[pid] = [x for x in L if x["cle"] not in ecartes.get(pid, ())]
        retires += [(pid, x["cle"]) for x in L if x["cle"] in ecartes.get(pid, ())]
    auto2 = [x for x in auto if x["cle"] not in ecartes.get(x.get("profil"), ())]
    return props2, auto2, retires


def series_sonarr(maintenant):
    """-> [{tmdb, titre, anime, profil_qualite, saisons{n: {diffuses, total, sur_disque, surveilles, premiere, derniere}}}] (lecture seule)."""
    c = sqlite3.connect("file:%s?mode=ro" % SONARR, uri=True, timeout=10)
    try:
        S = {r[0]: {"tmdb": r[1], "titre": r[2], "anime": (r[3] == 2 or str(r[3]).lower() == "anime"), "profil_qualite": r[4], "saisons": {}}
             for r in c.execute("select Id, TmdbId, Title, SeriesType, QualityProfileId from Series where TmdbId > 0")}
        for sid, sn, air, fid, mon in c.execute("select SeriesId, SeasonNumber, AirDateUtc, EpisodeFileId, Monitored from Episodes where SeasonNumber > 0"):
            if sid not in S:
                continue
            q = ic.epoch(air) if air else None
            s = S[sid]["saisons"].setdefault(sn, {"diffuses": 0, "total": 0, "sur_disque": 0, "surveilles": 0, "premiere": None, "derniere": None})
            s["total"] += 1
            s["sur_disque"] += 1 if fid else 0
            s["surveilles"] += 1 if mon else 0
            if q and q <= maintenant:
                s["diffuses"] += 1
            if q:
                s["premiere"] = min(s["premiere"] or q, q)
                s["derniere"] = max(s["derniere"] or q, q)
    finally:
        c.close()
    return list(S.values())


def suivi(pid, tmdb, par, quand, prevenir, maintenant):
    """Le profil suit-il la série ? -> (bool, raison)."""
    if (pid, tmdb) in prevenir:
        return True, "« Me prévenir » touché"
    der = max((q for (p, k), q in quand.items() if p == pid and k.startswith("tv:%d:" % tmdb) and par.get(pid, {}).get(k) == "vu"), default=None)
    if der and (maintenant - time.mktime(der.timetuple())) <= SUIT_JOURS * 86400:
        return True, "épisode vu le %s" % der.strftime("%d/%m")
    return False, "pas d'épisode vu depuis %d jours" % SUIT_JOURS if der else "jamais regardée"


def candidats(series, profils, par, quand, prevenir, maintenant):
    """Fonction pure : propositions par profil et candidats à la demande automatique."""
    props, auto, suivies = {}, [], {}
    for p in profils:
        pid = p["id"]
        if p.get("enfant"):
            props[pid] = []
            continue
        L = []
        for s in series:
            if suivi(pid, s["tmdb"], par, quand, prevenir, maintenant)[0]:
                suivies.setdefault(pid, set()).add("serie-%d" % s["tmdb"])
            ns = sorted(s["saisons"])
            sur = [n for n in ns if s["saisons"][n]["sur_disque"]]
            if not sur:
                continue
            prec = max(sur)
            suiv = prec + 1
            if suiv not in s["saisons"]:
                continue
            ss, sp = s["saisons"][suiv], s["saisons"][prec]
            if ss["sur_disque"] or not ss["diffuses"]:
                continue
            vus = sum(1 for e in range(1, sp["total"] + 1) if par.get(pid, {}).get("tv:%d:%d:%d" % (s["tmdb"], prec, e)) == "vu")
            base = max(1, sp["diffuses"] or sp["total"])
            part = vus / base
            if part == 0 and (pid, s["tmdb"]) not in prevenir:
                continue                                        # rien vu de la saison précédente : ni proposition ni demande
            ok_suivi, raison_suivi = suivi(pid, s["tmdb"], par, quand, prevenir, maintenant)
            entiere = ss["diffuses"] >= ss["total"]
            etat = "diffusée en entier" if entiere else "en cours de diffusion (%d épisode(s) sur %d)" % (ss["diffuses"], ss["total"])
            x = {"cle": "serie-%d" % s["tmdb"], "tmdb": s["tmdb"], "titre": s["titre"], "saison": suiv, "anime": s["anime"],
                 "phrase": "La saison %d de %s est disponible (%s) : la demander ?" % (suiv, s["titre"], etat),
                 "vu_precedente_pct": round(100 * part), "suivi": ok_suivi, "raison_suivi": raison_suivi, "episodes": ss["total"],
                 "deja_surveillee": ss["surveilles"] > 0, "profil_qualite": s["profil_qualite"]}
            x["auto"] = ok_suivi and part > SEUIL_VU and not x["deja_surveillee"]
            x["pourquoi_pas_auto"] = None if x["auto"] else ("Sonarr la surveille déjà" if x["deja_surveillee"] else
                                                               "saison %d vue à %d %% (il faut plus de 80 %%)" % (prec, round(100 * part)) if part <= SEUIL_VU else raison_suivi)
            L.append(x)
            if x["auto"]:
                auto.append(dict(x, profil=pid, raison="%s suit %s (%s) et a vu %d %% de la saison %d ; saison %d %s." % (
                    p.get("nom") or pid, s["titre"], raison_suivi, round(100 * part), prec, suiv, etat)))
        props[pid] = sorted(L, key=lambda x: (not x["auto"], -x["vu_precedente_pct"]))
    vus_cles, uniques = set(), []
    for a in sorted(auto, key=lambda a: -a["vu_precedente_pct"]):     # une série suivie par deux profils : une seule demande
        if (a["tmdb"], a["saison"]) not in vus_cles:
            vus_cles.add((a["tmdb"], a["saison"]))
            uniques.append(a)
    return props, uniques, suivies


def annoncees(dates, props, profils, suivies=None):
    """Saisons annoncées (deux sources d'accord) des séries proposées ou suivies : proposition « annoncée pour le… », jamais de demande."""
    out = {}
    suivies = {p["id"]: {x["cle"] for x in props.get(p["id"], [])} | set((suivies or {}).get(p["id"]) or ()) for p in profils}
    T = (dates or {}).get("titres") or {}
    T = {x.get("cle"): x for x in T if isinstance(x, dict)} if isinstance(T, list) else T
    for a in (dates or {}).get("a_venir_connu") or []:
        if a.get("sorte") != "saison":
            continue
        pr = ((T.get(a.get("cle")) or {}).get("prochain") or {}) if isinstance(T.get(a.get("cle")), dict) else {}
        conf = pr.get("confiance") if pr.get("s") in (None, a.get("saison")) else None
        quand = time.strftime("%d/%m/%Y", time.localtime(a["t"])) if a.get("t") else None
        phrase = ("La saison %s de %s est annoncée pour le %s%s." % (a.get("saison"), a.get("titre"), quand,
                                                                  "" if conf == "confirmee" else " (date à confirmer)")) if quand else \
                 "La saison %s de %s est annoncée, sans date pour l'instant." % (a.get("saison"), a.get("titre"))
        for p in profils:
            if not p.get("enfant") and a.get("cle") in suivies.get(p["id"], set()):
                out.setdefault(p["id"], []).append({"cle": a["cle"], "tmdb": a.get("tmdb"), "titre": a.get("titre"), "saison": a.get("saison"), "t": a.get("t"),
                                                    "confiance": conf or "une_source", "sources": pr.get("sources") or [], "action": "prevenir", "phrase": phrase})
    for L in out.values():
        L.sort(key=lambda x: (x["t"] or 4e9, x["titre"] or ""))
    return out


def planifier(auto, maintenant, plafond_saisons, deja_semaine=0, rendre_debut=False, reste_cette_nuit=None):
    """Plafonds : 1 par nuit, 3 par semaine glissante, plafond commun des saisons, budget indexeurs (animé : épisode par épisode).
    -> [{nuit, ...}] sur les 7 prochaines nuits (la nuit commence à 12:00, comme config/plafond-nuit.json)."""
    plan, file = [], list(auto)
    l = time.localtime(maintenant)
    midi = time.mktime((l.tm_year, l.tm_mon, l.tm_mday, 12, 0, 0, 0, 0, -1))
    debut = midi if maintenant >= midi else midi - 86400
    if rendre_debut:
        return debut
    semaine = deja_semaine
    for j in range(7):
        if not file or semaine >= PAR_SEMAINE:
            break
        n_nuit = min(PAR_NUIT, max(0, plafond_saisons))
        if j == 0 and reste_cette_nuit is not None:              # réservation dans le plafond commun : ce qu'il reste VRAIMENT cette nuit
            n_nuit = min(n_nuit, reste_cette_nuit)
        for _ in range(n_nuit):
            if not file or semaine >= PAR_SEMAINE:
                break
            a = file.pop(0)
            requetes = a["episodes"] if a["anime"] else 1
            if requetes > BUDGET_HEURE:
                plan.append(dict(a, nuit=None, refus="%d requêtes, plus que le budget de %d par heure" % (requetes, BUDGET_HEURE)))
                continue
            nuit = debut + j * 86400
            plan.append(dict(a, nuit=int(nuit), nuit_texte=time.strftime("nuit du %d/%m", time.localtime(nuit)),
                             requetes_indexeurs=requetes, methode="épisode par épisode (animé : jamais de recherche de saison)" if a["anime"]
                             else "recherche de la saison", quand_lancer="après 23:00 (budget de soirée 100 / h)" if requetes > BUDGET_SOIREE // 2 else "dans la nuit",
                             decision={"quand": int(nuit) + 13 * 3600, "acteur": "saison-suivante", "action": "demander-saison", "cle": a["cle"],
                                       "saison": a["saison"], "profil": a["profil"], "raison": a["raison"], "annulable": True}))
            semaine += 1
    for a in file:
        plan.append(dict(a, nuit=None, refus="plafond atteint (1 par nuit, %d par semaine)" % PAR_SEMAINE))
    return plan


def main(a):
    mode = a[0] if a else "--simuler"
    if mode not in ("--simuler", "--appliquer", "--retour", "--annuler") or (mode == "--annuler" and len(a) != 3):
        print("modes : --simuler | --appliquer | --retour | --annuler <cle> <saison>", file=sys.stderr)
        return 2
    if mode == "--retour":
        if os.path.isdir(DOSSIER):
            os.replace(DOSSIER, DOSSIER + ".retour-%d" % int(time.time()))
        print("propositions et simulation mises de côté")
        return 0
    t = ic.maintenant()
    if mode == "--annuler":
        x = annuler(a[1], int(a[2]), Voies(), t)
        print(x["pourquoi"] if x else "aucune demande automatique en cours pour %s saison %s" % (a[1], a[2]))
        return 0 if x else 1
    sys.path.insert(0, os.path.join(ic.RACINE, "scripts/fonctions"))
    import fonctions_commun as fc                                  # état « vu » par profil, même calcul que les fiches (lecture seule)
    V = fc.Vus()
    prevenir = set()
    try:
        with open(os.path.join(ic.DATA, "profils/demandes-par.jsonl"), encoding="utf-8") as f:
            for l in f:
                try:
                    x = json.loads(l)
                    if x.get("sorte") == "prevenir" and x.get("type") == "tv":
                        prevenir.add((x["profil"], int(x["tmdb"])))
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        pass
    profils = ic.profils()
    props, auto, suivies = candidats(series_sonarr(t), profils, V.par, V.quand, prevenir, t)
    import gouts_profil                                            # goûts corrigeables : série écartée = jamais proposée (GOUTS.md)
    props, auto, par_gouts = ecarter_gouts(props, auto, {p["id"]: gouts_profil.charger(p["id"]) for p in profils})
    J = journal()
    faites, annulees = en_cours(J)
    gestes = lire_gestes()
    ecartes = {(g["profil"], g["cle"], g.get("saison")) for g in gestes if g["geste"] == "pas_pour_moi"}
    for pid in props:                                             # « pas pour moi » : plus proposée à ce profil, plus jamais demandée seule
        props[pid] = [x for x in props[pid] if (pid, x["cle"], x["saison"]) not in ecartes and (pid, x["cle"], None) not in ecartes]
    for x in [x for L in props.values() for x in L]:
        x["demandee_seule"] = (x["cle"], x["saison"]) in faites
    auto = [x for x in auto if (x["cle"], x["saison"]) not in annulees and (x["cle"], x["saison"]) not in faites
            and not any(e[1] == x["cle"] and e[2] in (None, x["saison"]) for e in ecartes)]
    ann = annoncees(ic.lire_json(os.path.join(ic.DATA, "sorties/dates.json"), {}), props, profils, suivies)
    plaf = (ic.lire_json(PLAFOND, {}) or {}).get("saisons", 3)
    semaine = sum(1 for x in J if x.get("resultat") == "demande" and x.get("quand", 0) > t - 7 * 86400 and (x.get("cle"), x.get("saison")) in faites)
    reste = None
    if actif():
        voies = Voies()
        reste = voies.reste_plafond(t)
    plan = planifier(auto, t, plaf, semaine, reste_cette_nuit=reste)
    print("séries dans Sonarr : %d ; suivies (épisode vu depuis %d j ou « Me prévenir ») : %s" % (
        len(series_sonarr(t)), SUIT_JOURS, ", ".join("%s %d" % (k, len(v)) for k, v in sorted(suivies.items())) or "aucune"))
    if par_gouts:
        print("écartées par les goûts (jamais proposées) : %s" % ", ".join("%s pour %s" % (c, p) for p, c in par_gouts))
    for p in profils:
        L = props.get(p["id"], [])
        print("%s : %d proposition(s), dont %d éligible(s) à la demande automatique ; %d saison(s) annoncée(s)" % (
            p["id"], len(L), sum(1 for x in L if x["auto"]), len(ann.get(p["id"], []))))
    print("SIMULATION, cette semaine la demande automatique demanderait :")
    for x in plan:
        print("  - %s : %s saison %d (%s) — %s" % (x.get("nuit_texte") or "non", x["titre"], x["saison"], x["profil"], x.get("refus") or x["raison"]))
    if not plan:
        print("  rien")
    if mode == "--simuler":
        print("(simulation : rien écrit, rien demandé)")
        return 0
    for p in profils:
        ic.ecrire_json(os.path.join(DOSSIER, "propositions-%s.json" % p["id"]),
                       {"profil": p["id"], "genere": int(t), "propositions": props.get(p["id"], []), "annoncees": ann.get(p["id"], [])})
    debut = planifier([], t, 0, 0, rendre_debut=True)
    cette_nuit = [x for x in plan if x.get("nuit") == int(debut) and not x.get("refus")]
    for g in gestes:                                              # gestes de la page : annulation (toujours permise), puis rangés (jamais effacés)
        if g["geste"] == "annuler" and (g["cle"], g.get("saison")) in faites:
            x = annuler(g["cle"], g["saison"], Voies(), t, g.get("profil"))
            print("annulé à la demande de %s : %s saison %s" % (g.get("profil"), g["cle"], g.get("saison")) if x else "rien à annuler")
            os.makedirs(os.path.join(GESTES, "traitees"), exist_ok=True)
            os.replace(os.path.join(GESTES, g["_fichier"]), os.path.join(GESTES, "traitees", g["_fichier"]))
    if not os.path.isdir(GESTES):                                 # dossier où la page écrit (compte media)
        os.makedirs(GESTES, mode=0o755)
        ic._chown_media(GESTES)
    faits = agir(plan, voies, t, J) if actif() else []
    for x in faits:
        print("  %s : %s saison %d : %s" % (x["resultat"].upper(), x["titre"], x["saison"], x["pourquoi"]))
    anc = ic.lire_json(os.path.join(DOSSIER, "a-valider.json"), {}) or {}
    vus = {(x.get("cle"), x.get("saison")): x.get("vu_le") for x in anc.get("demandes") or []}
    ic.ecrire_json(os.path.join(DOSSIER, "a-valider.json"), {
        "genere": int(t), "active": actif(), "note": "Ce que l'automatisme demanderait cette nuit s'il était actif. Rien n'est demandé tant que « active » est faux.",
        "demandes": [{"cle": x["cle"], "tmdb": x["tmdb"], "titre": x["titre"], "saison": x["saison"], "profil": x["profil"], "raison": x["raison"],
                      "methode": x["methode"], "episodes": x["episodes"], "vu_le": vus.get((x["cle"], x["saison"])) or int(t)} for x in cette_nuit]})
    ic.ecrire_json(os.path.join(DOSSIER, "simulation.json"), {"genere": int(t), "simulation": not actif(), "active": actif(),
                   "demandes_en_cours": [{"cle": k[0], "saison": k[1], "quand": v.get("quand"), "titre": v.get("titre"), "annulable": True} for k, v in faites.items() if isinstance(v, dict)],
                   "plafonds": {"par_nuit": PAR_NUIT, "par_semaine": PAR_SEMAINE, "plafond_commun_saisons": plaf,
                                "indexeurs_par_heure": BUDGET_HEURE, "indexeurs_soiree": BUDGET_SOIREE},
                   "cette_semaine": plan})
    print("écrit : %s (%s)" % (DOSSIER, "%d demande(s) réelle(s)" % sum(1 for x in faits if x["resultat"] == "demande") if actif() else "INACTIF : rien demandé"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
