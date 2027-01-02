#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""journal_nuit.py (ia-autour-20261225, amélioration 7) : « ce que la station a décidé cette nuit », un journal PAR NUIT gardé 30 jours.

Appelé par journal-decisions.py --appliquer (même minuterie, toutes les 30 minutes) avec TOUTES les lignes relues des sources. Il ne décide
rien et ne lit aucune source lui-même. Une nuit va de 12:00 à 12:00 (comme le plafond de nuit) et porte la date du jour où elle commence.
Pour chaque ligne, déduit À LA LECTURE (les sources ne l'écrivent pas encore, voir plan/ia-autour-20261225/JOURNAL-NUIT.md) :
  classe   « decision » (quelque chose a été fait, demandé, laissé, ou t'attend) ou « mesure » (constat technique, état d'une file)
  effet    ameliore | demande | sous_titres | laisse | a_toi | choix
  raison   code court (langue, qualite, demande, suite, plafond, plafond_go, place, pas_pret, pas_mieux, pas_sorti, budget, echec, introuvable…)
  pourquoi phrase simple, SANS nom d'outil ; le texte technique d'origine reste dans « detail »
Sorties (lues par la page, jamais écrites par elle) : config/demandes/data/intelligence/decisions/nuits/
  index.json          {maj, nuits[{nuit, debut, fin, close, phrase, n_decisions, n_mesures}]} du plus récent au plus ancien, 30 au plus
  <AAAA-MM-JJ>.json   {nuit, debut, fin, close, maj, resume{phrase, faits[], laisses[], a_toi[]}, plafond{…}|null, decisions[…], mesures{n, par_type, lignes[…]}}
Le journal CUMULE : une décision vue à un passage reste dans sa nuit même si sa source l'oublie ensuite. Dates en nombre (epoch).
Fonctions pures : nuit_de, classer, resumer, construire ; écriture : mettre_a_jour. Essais : scripts/tests/journal-nuit-test.py."""
import copy, datetime, json, os, re, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import intel_commun as ic  # noqa: E402

NUITS_GARDEES = 30
MESURES_MAX = 60
OUTILS = ("radarr", "sonarr", "bazarr", "prowlarr", "alldebrid", "debrideur", "indexeur", "c411", "nyaa", "torrentleech", "ombi", "jellyfin",
          "kodi", "ntfy", "tmdb", "rclone", "zurg", "usenet", "torrent")          # jamais dans une phrase du résumé (contrôlé par l'essai)

# raison d'un « laissé » : (code, motif sur le texte normalisé, phrase après « parce que »)
LAISSE = [
    ("plafond_go", r"(?=.*plafond)(?=.*\bgo\b)|depasse", "la meilleure version dépasse la place réservée pour la nuit"),
    ("plafond", r"plafond commun|plafond de nuit|plafond de la nuit|plafond", "le nombre prévu pour la nuit était atteint"),
    ("place", r"go libres|garde d espace|echelle d espace|pas assez de place", "il ne restait pas assez de place sur les disques"),
    ("pas_pret", r"pas en cache|pas dans le cache|absente de son cache|aucune meilleure en cache", "la meilleure version n'était pas disponible tout de suite"),
    ("pas_mieux", r"pas meilleure|aucune version meilleure|rien de mieux|deja au meilleur|deja la meilleure|au moins egale|rien ne change", "aucune version meilleure n'existe pour l'instant"),
    ("autre_edition", r"duree differente|ecarte\b|autre edition|pas la meme edition", "la seule version trouvée n'était pas la même édition du film"),
    ("pas_sorti", r"on attend la sortie|rien de paru|copies filmees|pas encore de version acceptable", "il n'est pas encore sorti en vidéo"),
    ("budget", r"budget|requetes", "le nombre de recherches permises était atteint"),
    ("echec", r"en echec|echoue|arrete", "les essais ont échoué (un nouvel essai est prévu)"),
]
# raison d'un « fait » : (code, motif, phrase après « parce que »)
FAIT = [
    ("suite", r"suite de ce qu on regarde|episode suivant|saison suivante d une serie suivie", "c'est la suite de ce que tu regardes"),
    ("demande", r"demande de jmorin|demande meilleure qualite|demande par jmorin|voie normale de la page", "tu l'avais demandé"),
    ("langue", r"langue", "il manquait le français"),
    ("manquant", r"repli|aucun fichier|incomplet", "il manquait des épisodes"),
    ("entretien", r"\blien\b", "la lecture devait être remise en état"),
    ("qualite", r".", "une meilleure version existait"),
]
PHRASES = dict((c, p) for c, _, p in LAISSE + FAIT)
PHRASES.update(introuvable="aucune version n'a été trouvée", a_toi="on y perdrait quelque chose : c'est à toi de choisir", choix="tu as tranché")
# Raison non reconnue : dite telle quelle (« raison non précisée ») et COMPTÉE, jamais maquillée en « la station a préféré attendre ».
NON_PRECISEE = "non_precisee"
VERBE = {"ameliore": "Amélioré", "demande": "Demandé", "sous_titres": "Sous-titres demandés", "laisse": "Laissé", "a_toi": "À toi de choisir", "choix": "Ton choix",
         "sous_titres_trouves": "Sous-titres trouvés", "sur_disque": "Gardé sur le disque"}
EFFETS_DITS = tuple(VERBE)


def _suite(raison):
    """Ce qui suit le verbe : « parce que … », ou « : raison non précisée »."""
    return _pq(PHRASES[raison]) if raison in PHRASES else ": raison non précisée"


def _pourquoi(effet, raison):
    if effet in ("a_toi", "choix"):
        return {"a_toi": "Pas remplacé d'office : " + PHRASES["a_toi"] + ".", "choix": "Tu as tranché."}[effet]
    if effet in ("sous_titres_trouves", "sur_disque") and raison not in PHRASES:
        return VERBE[effet] + "."
    return "%s %s." % (VERBE[effet], _suite(raison))


def _pq(phrase):
    """« parce que … » avec l'élision (« parce qu'aucune »)."""
    return ("parce qu'" if phrase[:1] in "aeiouyhéè" else "parce que ") + phrase


def nuit_de(quand):
    """epoch -> (« AAAA-MM-JJ » du jour où la nuit commence, epoch de son début à 12:00 locale)."""
    t = datetime.datetime.fromtimestamp(quand)
    d = t.replace(hour=12, minute=0, second=0, microsecond=0)
    if t < d:
        d -= datetime.timedelta(days=1)
    return d.strftime("%Y-%m-%d"), int(d.timestamp())


def _genre(cle):
    return "film" if (cle or "").startswith("film-") else "serie" if (cle or "").startswith("serie-") else "station"


def classer(l):
    """Ligne du journal des décisions -> {classe, effet, raison, pourquoi}. Tout est DÉDUIT du texte existant (rien n'est demandé aux sources)."""
    dit = l.get("dit")
    if isinstance(dit, dict) and dit.get("effet") in EFFETS_DITS:           # la source a DIT sa décision : rien n'est deviné
        raison = dit.get("raison") if dit.get("raison") in PHRASES or dit.get("raison") in ("a_toi", "choix") else NON_PRECISEE
        p = " ".join(str(dit.get("pourquoi") or "").split())
        if p and not any(o in ic.norm(p).split() for o in OUTILS):
            p = "%s %s." % (VERBE[dit["effet"]], ("parce qu'" if p[:1].lower() in "aeiouyhéè" else "parce que ") + p[0].lower() + p[1:].rstrip("."))
        else:
            p = _pourquoi(dit["effet"], raison)
        return {"classe": "decision", "effet": dit["effet"], "raison": raison, "pourquoi": p, "dit": True, "disque": bool(dit.get("disque")), "go": dit.get("go")}
    quoi = l.get("quoi")
    txt = ic.norm("%s %s" % (l.get("pourquoi") or "", l.get("regle") or ""))
    laisse = next((c for c, rx, _ in LAISSE if re.search(rx, txt)), None)
    fait = next(c for c, rx, _ in FAIT if re.search(rx, txt))
    effet, raison = None, None
    if quoi == "remplace":
        effet, raison = "ameliore", fait
    elif quoi == "prise":
        effet, raison = ("laisse", laisse or NON_PRECISEE) if re.search(r"\brefus", txt) else ("demande", fait)
    elif quoi == "prepare":
        effet, raison = ("sous_titres" if "sous titres" in txt else "demande"), "suite"
    elif quoi in ("refus", "report"):
        effet, raison = "laisse", laisse or NON_PRECISEE
    elif quoi == "introuvable":
        effet, raison = "laisse", "introuvable"
    elif quoi == "a_choisir":
        effet, raison = "a_toi", "a_toi"
    elif quoi == "choix":
        effet, raison = "choix", "choix"
    elif quoi == "attente" and laisse in ("plafond", "plafond_go", "place", "budget", "echec"):
        effet, raison = "laisse", laisse               # une file qui dit « plafond atteint, nouvel essai plus tard » a décidé de laisser
    if not effet:
        return {"classe": "mesure", "effet": None, "raison": None, "pourquoi": ""}
    return {"classe": "decision", "effet": effet, "raison": raison, "pourquoi": _pourquoi(effet, raison), "dit": False}


def _n(n, un, plusieurs=None):
    return "%d %s" % (n, un if n < 2 else (plusieurs or un + "s"))


def resumer(decisions):
    """Décisions d'une nuit -> {phrase, faits[{effet, genre, n, texte}], laisses[{genre, raison, n, texte}], a_toi[cle]} ; un titre compte une fois,
    pour ce qui lui est arrivé de plus fort (amélioré > à choisir > demandé > laissé)."""
    ordre = ["choix", "ameliore", "a_toi", "demande", "laisse"]
    issue, st, trouves, disque = {}, set(), set(), set()
    for d in decisions:
        if d.get("retire"):                 # sorti de la liste « à choisir » depuis : gardé dans la nuit, plus compté comme en attente
            continue
        if d["effet"] == "sous_titres":
            st.add(d["cle"])
            continue
        if d["effet"] == "sous_titres_trouves":
            trouves.add((d["cle"], d.get("detail") or ""))
            continue
        if d["effet"] == "sur_disque":
            disque.add(d["cle"])
            continue
        a = issue.get(d["cle"])
        if a is None or ordre.index(d["effet"]) < ordre.index(a["effet"]):
            issue[d["cle"]] = d
    compte = {}
    for d in issue.values():
        k = (d["effet"], d["genre"], d["raison"] if d["effet"] == "laisse" else "")
        compte[k] = compte.get(k, 0) + 1
    faits, laisses = [], []
    mots = {("ameliore", "film"): ("film amélioré", "films améliorés"), ("ameliore", "serie"): ("série améliorée", "séries améliorées"),
            ("demande", "film"): ("film demandé", "films demandés"), ("demande", "serie"): ("suite de série demandée", "suites de séries demandées"),
            ("choix", "film"): ("choix de ta part appliqué", "choix de ta part appliqués"), ("choix", "serie"): ("choix de ta part appliqué", "choix de ta part appliqués"),
            ("a_toi", "film"): ("film attend ton choix", "films attendent ton choix"), ("a_toi", "serie"): ("série attend ton choix", "séries attendent ton choix")}
    for eff in ("ameliore", "demande", "choix", "a_toi"):
        for g in ("film", "serie"):
            n = compte.get((eff, g, ""), 0)
            if n:
                faits.append({"effet": eff, "genre": g, "n": n, "texte": _n(n, *mots[(eff, g)])})
    if st:
        faits.append({"effet": "sous_titres", "genre": "serie", "n": len(st), "texte": _n(len(st), "sous-titre demandé", "sous-titres demandés")})
    if trouves:
        faits.append({"effet": "sous_titres_trouves", "genre": "serie", "n": len(trouves), "texte": _n(len(trouves), "sous-titre trouvé", "sous-titres trouvés")})
    if disque:
        faits.append({"effet": "sur_disque", "genre": "film", "n": len(disque), "texte": _n(len(disque), "titre gardé sur le disque", "titres gardés sur le disque")})
    for (eff, g, r), n in sorted(compte.items(), key=lambda x: (-x[1], x[0])):
        if eff != "laisse":
            continue
        quoi = {"film": _n(n, "film laissé", "films laissés"), "serie": _n(n, "série laissée", "séries laissées")}.get(g, "la suite a été reportée")
        laisses.append({"genre": g, "raison": r, "n": n, "texte": "%s %s" % (quoi, _pq(PHRASES[r]) if r in PHRASES else "(raison non précisée)")})
    if not faits and not laisses:
        phrase = "Nuit calme : rien n'a changé dans la médiathèque."
    else:
        phrase = ", ".join(x["texte"] for x in faits)
        if laisses:
            phrase += (" ; " if phrase else "") + " ; ".join(x["texte"] for x in laisses)
        phrase = phrase[0].upper() + phrase[1:] + "."
    return {"phrase": phrase, "faits": faits, "laisses": laisses, "a_toi": sorted(d["cle"] for d in issue.values() if d["effet"] == "a_toi"),
            "n_non_precisees": sum(1 for d in decisions if d.get("raison") == NON_PRECISEE),
            "n_dites": sum(1 for d in decisions if d.get("dit")), "n_deduites": sum(1 for d in decisions if not d.get("dit"))}


COURT_MAX = 80


def resume_court(resume, maxi=COURT_MAX):
    """Résumé d'une nuit en 80 caractères au plus, l'essentiel d'abord : « 5 films et 1 série améliorés, 5 demandes ». Pour la notification
    du matin (le résumé long, `resume.phrase`, ne change pas). Un morceau qui ne tient pas est laissé de côté, jamais coupé."""
    n = {}
    for f in resume.get("faits") or []:
        n[(f["effet"], f["genre"])] = n.get((f["effet"], f["genre"]), 0) + f["n"]
    af, as_ = n.get(("ameliore", "film"), 0), n.get(("ameliore", "serie"), 0)
    morceaux = []
    if af and as_:
        morceaux.append("%s et %s améliorés" % (_n(af, "film"), _n(as_, "série")))
    elif af:
        morceaux.append(_n(af, "film amélioré", "films améliorés"))
    elif as_:
        morceaux.append(_n(as_, "série améliorée", "séries améliorées"))
    dem = sum(v for (e, _), v in n.items() if e in ("demande", "sous_titres"))
    for nb, un, pl in ((sum(v for (e, _), v in n.items() if e == "a_toi"), "à choisir", "à choisir"), (dem, "demande", "demandes"),
                       (sum(v for (e, _), v in n.items() if e == "choix"), "choix appliqué", "choix appliqués"),
                       (sum(v for (e, _), v in n.items() if e == "sous_titres_trouves"), "sous-titre trouvé", "sous-titres trouvés"),
                       (sum(v for (e, _), v in n.items() if e == "sur_disque"), "gardé sur le disque", "gardés sur le disque"),
                       (sum(x["n"] for x in resume.get("laisses") or []), "laissé", "laissés")):
        if nb:
            morceaux.append(_n(nb, un, pl))
    if not morceaux:
        return "Nuit calme"
    out = ""
    for m in morceaux:
        if len(out) + len(m) + (2 if out else 0) <= maxi:
            out += (", " if out else "") + m
    return out[0].upper() + out[1:]


SOURCE_CHOIX = "a-choisir.json"


def marquer_retires(decisions, a_choisir):
    """bilan-choix-20270102 : « N films attendent ton choix » est dit au présent, mais la nuit cumule tout ce qui est passé par la liste.
    a_choisir = clés encore dans la liste ; None (liste illisible) = rien ne change. Un titre revenu dans la liste n'est plus « retire »."""
    if a_choisir is None:
        return
    for d in decisions:
        if d.get("effet") == "a_toi" and d.get("source") == SOURCE_CHOIX:
            if d["cle"] in a_choisir:
                d.pop("retire", None)
            else:
                d["retire"] = True


def construire(lignes, maintenant, anciens=None, plafond=None, a_choisir=None):
    """Lignes de toutes les sources -> {nuit: document}. anciens : {nuit: document déjà écrit} (cumul). plafond : {nuit: bloc} pour la nuit en cours."""
    limite = nuit_de(maintenant - NUITS_GARDEES * 86400)[0]
    docs = {}
    for l in lignes:
        q = l.get("quand")
        if not q or q > maintenant + 3600:
            continue
        nuit, debut = nuit_de(q)
        if nuit < limite:
            continue
        doc = docs.setdefault(nuit, {"nuit": nuit, "debut": debut, "fin": debut + 86400, "_dec": {}, "_mes": []})
        c = classer(l)
        if c["classe"] == "mesure":
            doc["_mes"].append(l)
            continue
        k = "%s|%s|%s|%s" % (l["cle"], c["effet"], c["raison"], l.get("source") or "")
        d = doc["_dec"].get(k)
        if d is None or q > d["quand"]:
            fois = (d["fois"] if d else 0)
            d = doc["_dec"][k] = {"quand": int(q), "cle": l["cle"], "titre": l.get("titre") or "?", "genre": _genre(l["cle"]), "effet": c["effet"],
                                  "raison": c["raison"], "pourquoi": c["pourquoi"], "source": l.get("source") or "", "dit": bool(c.get("dit")),
                                  "detail": " ; ".join(x for x in (l.get("pourquoi"), l.get("regle")) if x)[:300], "fois": fois}
            if c.get("disque"):
                d["disque"] = True
            if c.get("go"):
                d["go"] = c["go"]
        d["fois"] += 1
    for nuit, a in (anciens or {}).items():           # cumul : ce qu'une source a oublié depuis reste dans sa nuit
        if nuit < limite or not isinstance(a, dict):
            continue
        doc = docs.setdefault(nuit, {"nuit": nuit, "debut": a.get("debut"), "fin": a.get("fin"), "_dec": {}, "_mes": []})
        for d in a.get("decisions") or []:
            if d.get("raison") == "autre":                 # nuits écrites avant l'amélioration 11 : « autre » voulait dire « non reconnue »
                d = dict(d, raison=NON_PRECISEE, pourquoi=_pourquoi(d.get("effet") or "laisse", NON_PRECISEE))
            d.setdefault("dit", False)
            k = "%s|%s|%s|%s" % (d.get("cle"), d.get("effet"), d.get("raison"), d.get("source") or "")
            n = doc["_dec"].get(k)
            if n is None:
                doc["_dec"][k] = d
            else:
                n["fois"] = max(n["fois"], d.get("fois") or 1)
        doc["_anc"] = a
    out = {}
    for nuit, doc in docs.items():
        dits = {(d["cle"], d["effet"]) for d in doc["_dec"].values() if d.get("dit")}
        dec = sorted((d for d in doc.pop("_dec").values() if d.get("dit") or (d["cle"], d["effet"]) not in dits),      # dite > devinée, pour la même décision
                     key=lambda d: (-d["quand"], d["cle"]))
        mes = sorted(doc.pop("_mes"), key=lambda l: -l["quand"])
        anc = doc.pop("_anc", {}) or {}
        am = anc.get("mesures") or {}
        par = {}
        for l in mes:
            par[l["quoi"]] = par.get(l["quoi"], 0) + 1
        if (am.get("n") or 0) > len(mes):                # la nuit passée en savait plus (source purgée) : on garde son compte
            mesures = am
        else:
            mesures = {"n": len(mes), "par_type": par,
                       "lignes": [{"quand": int(l["quand"]), "cle": l["cle"], "titre": l.get("titre") or "?", "quoi": l["quoi"], "source": l.get("source") or "",
                                   "detail": " ; ".join(x for x in (l.get("pourquoi"), l.get("mesure")) if x)[:200]} for l in mes[:MESURES_MAX]]}
        marquer_retires(dec, a_choisir)
        res = resumer(dec)
        doc.update(close=bool(maintenant >= doc["fin"]), resume=res, resume_court=resume_court(res), plafond=(plafond or {}).get(nuit) or anc.get("plafond"),
                   decisions=dec, mesures=mesures)
        out[nuit] = doc
    return out


def bloc_plafond(maintenant):
    """Compteur du plafond de la nuit en cours, tel que scripts/plafond_nuit.py le dit (lecture seule) ; None si illisible."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        import plafond_nuit
        e = plafond_nuit.etat_nuit(maintenant, plafond_nuit.ETAT_REEL)
        return {e["nuit"]: {"ligne": plafond_nuit.ligne_bilan(maintenant, plafond_nuit.ETAT_REEL), "automatique": e["automatique"], "manuel": e["manuel"],
                            "en_ligne_go": e["en_ligne_go"], "sur_disque_go": e["sur_disque_go"], "go": e["go"], "plafond": e["plafond"],
                            "atteint": e["atteint"], "releve": int(maintenant)}}
    except Exception:
        return None


def mettre_a_jour(lignes, dossier_decisions, maintenant=None, plafond=None, vrai_plafond=True, a_choisir=None):
    """Écrit decisions/nuits/ (seulement ce qui change). Rend {nuit: phrase}."""
    t = maintenant or ic.maintenant()
    dossier = os.path.join(dossier_decisions, "nuits")
    os.makedirs(dossier, exist_ok=True)
    anciens = {}
    for n in os.listdir(dossier):
        if re.fullmatch(r"\d{4}-\d\d-\d\d\.json", n):
            anciens[n[:-5]] = ic.lire_json(os.path.join(dossier, n), {}) or {}
    if plafond is None and vrai_plafond:
        plafond = bloc_plafond(t)
    docs = construire(lignes, t, copy.deepcopy(anciens), plafond, a_choisir)   # copie : la comparaison plus bas doit voir l'ancien état
    for nuit, doc in docs.items():
        anc = dict(anciens.get(nuit) or {})
        anc.pop("maj", None)
        if anc != doc:
            ic.ecrire_json(os.path.join(dossier, nuit + ".json"), dict(doc, maj=int(t)), indent=None)
    limite = nuit_de(t - NUITS_GARDEES * 86400)[0]
    for nuit in anciens:                                  # nos propres fichiers de plus de 30 nuits
        if nuit < limite:
            os.remove(os.path.join(dossier, nuit + ".json"))
    index = {"maj": int(t), "contrat": "plan/ia-autour-20261225/JOURNAL-NUIT.md",
             "nuits": [{"nuit": n, "debut": d["debut"], "fin": d["fin"], "close": d["close"], "phrase": d["resume"]["phrase"],
                        "resume_court": d["resume_court"], "n_non_precisees": d["resume"]["n_non_precisees"], "n_dites": d["resume"]["n_dites"],
                        "n_decisions": len(d["decisions"]), "n_mesures": d["mesures"]["n"]} for n, d in sorted(docs.items(), reverse=True)][:NUITS_GARDEES]}
    ic.ecrire_json(os.path.join(dossier, "index.json"), index, indent=None)
    return {n: d["resume"]["phrase"] for n, d in docs.items()}


def element_matin(index, maintenant):
    """Pour le centre de notifications : les nuits dont le matin (07:00) est passé depuis moins de 3 jours -> éléments « nuit » (résumé du matin)."""
    out = []
    for n in (index or {}).get("nuits") or []:
        matin = (n.get("debut") or 0) + 19 * 3600
        if not n.get("phrase") or maintenant < matin or matin < maintenant - 3 * 86400 or not n.get("n_decisions"):
            continue
        out.append({"type": "nuit", "titre": "Cette nuit", "cle": "nuit-" + n["nuit"], "quand": int(matin), "phrase": n["phrase"],
                    "resume_court": n.get("resume_court") or "", "lien": "#nuit/" + n["nuit"]})
    return out
