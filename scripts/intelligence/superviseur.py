#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""superviseur.py : superviseur de cohérence quotidien de la pile média (chantier intelligence-20261224, partie C-7).

Il rejoue chaque matin les invariants du projet et rend AU PLUS UNE PHRASE pour le bilan du matin, seulement s'il y a quelque chose
de nouveau ou de grave, avec la cause probable et l'action. Le détail complet va dans un fichier lu par la page.

Invariants rejoués (tous en LECTURE SEULE) :
  1. réglages lisibles : plafond de nuit, échelle d'espace, règles de qualité, ARTE, goûts, bilan par profil, chaîne son, profils ;
  2. réglages cohérents entre eux : échelle du WD en ordre et alerte avant les arrêts, Trident (alerte > arrêt), réserves du plafond
     sous le plafond, protections de qualité c1 à c4 effectivement « actif », pause de la box (drapeau et copie de la page d'accord),
     fausse alerte « règles illisibles » (état écrit alors que le fichier se lit) ;
  3. interrupteurs : tout changement depuis la veille est dit une fois (« ce qui change vraiment remonte ») ;
  4. plafond commun de la nuit passée respecté, et compté : comparaison du compteur à un recomptage indépendant (base des
     remplacements, journal des remplacements de langue, replis de séries) ;
  5. minuteries : passées dans les temps (occurrence attendue d'après OnCalendar, ou intervalle), premières exécutions dues jamais
     passées, services en échec ;
  6. promesses datées des rapports de plan/ arrivées à échéance (vérifiées seules quand elles nomment une tâche media-…) ;
  7. unités sans durcissement (ProtectSystem) ; écarts entre les unités du dépôt et celles installées ;
  8. séries de tests présentes dans scripts/tests/ mais absentes du lanceur de nuit.

Corrections SANS RISQUE (et dites) : relancer une tâche IDEMPOTENTE et en lecture seule qui a manqué son passage (liste fermée dans
config/intelligence/reglages.json, « relance_sure ») ; régénérer nos propres fichiers d'état. Tout le reste est PROPOSÉ.
Jamais : aucune requête réseau, aucun indexeur, rien vers la box ni la TV, aucune notification, aucun fichier de jmorin touché.

usage : superviseur.py --simuler | --appliquer | --retour | --etat
  --simuler   calcule et affiche ; n'écrit rien, ne relance rien
  --appliquer écrit config/demandes/data/intelligence/superviseur.json (+ mémoire sous /var/lib/media-intelligence) et fait les
              corrections sans risque
  --retour    met de côté superviseur.json et la mémoire (copie datée sous /var/lib/autre-service/sauvegardes/intelligence-20261224/retour/)
"""
import datetime, glob, hashlib, json, os, re, shutil, subprocess, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import intel_commun as C  # noqa: E402

PILE = C.RACINE
SORTIE = os.path.join(C.SORTIE, "superviseur.json")
MEMOIRE = os.path.join(C.ETAT, "superviseur-memoire.json")
HISTO = os.path.join(C.ETAT, "superviseur-historique.jsonl")
SYSTEMD = os.environ.get("INTEL_SYSTEMD", "/etc/systemd/system")
RELANCE_SURE_DEFAUT = ["media-homepage-etat.service", "media-disques-releve.service", "media-collections.service",
                       "media-intelligence-decisions.service", "media-intelligence-jour.service"]
GRAVITES = {"grave": 0, "a_voir": 1, "info": 2}

R = []          # constats
CORR = []       # corrections faites (ou qui seraient faites en simulation)
PROP = []       # propositions


def constat(cid, gravite, titre, detail="", cause="", action="", donnees=None):
    R.append({"id": cid, "gravite": gravite, "titre": titre, "detail": str(detail)[:400], "cause": cause, "action": action,
              "donnees": donnees or {}})


def sh(*a, timeout=30):
    if os.environ.get("INTEL_SANS_SYSTEMD"):
        return ""
    try:
        return subprocess.run(list(a), capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


# ------------------------------------------------------------------------------------------------ 1-2. réglages lisibles et cohérents
FICHIERS_REGLAGES = {
    "plafond de nuit": "config/plafond-nuit.json",
    "échelle d'espace": "config/seuils-espace.json",
    "règles de qualité": "config/qualite/regles-v2.json",
    "ARTE": "config/arte/reglages.json",
    "goûts (Pour toi)": "config/demandes/data/gouts-reglages.json",
    "bilan par profil": "config/bilan-profils.json",
    "chaîne son": "config/home-cinema/chaine-decodage.json",
    "profils": "config/demandes/data/profils/profils.json",
}


def reglages_lisibles():
    lus = {}
    for nom, rel in FICHIERS_REGLAGES.items():
        ch = os.path.join(PILE, rel)
        if not os.path.exists(ch):
            constat("reglage-absent:" + rel, "a_voir", "Réglage absent : %s" % nom, rel,
                    "fichier supprimé ou déplacé", "le remettre depuis git (git -C %s checkout -- %s) ou la copie d'avant du chantier" % (PILE, rel))
            continue
        try:
            with open(ch, encoding="utf-8") as f:
                lus[rel] = json.load(f)
        except (OSError, ValueError) as e:
            constat("reglage-illisible:" + rel, "grave", "Réglage illisible : %s" % nom, "%s : %s" % (rel, type(e).__name__),
                    "fichier abîmé (écriture interrompue ou édition à la main)",
                    "le réparer ou le remettre depuis git ; tant qu'il est illisible, les valeurs par défaut du code s'appliquent")
    return lus


def coherence(lus):
    # échelle d'espace (fonctions du socle, en lecture)
    try:
        sys.path.insert(0, os.path.join(PILE, "scripts"))
        import seuils_espace
        taille_pool = None
        try:
            st = os.statvfs("/srv/media/library")
            taille_pool = st.f_blocks * st.f_frsize / 1e9
        except OSError:
            pass
        ok, det = seuils_espace.echelle_ok(taille_pool or 6000, os.path.join(PILE, "config/seuils-espace.json"))
        if not ok:
            constat("seuils-ordre", "grave", "Échelle d'espace du WD dans le désordre", det,
                    "une valeur de config/seuils-espace.json a été changée sans les autres",
                    "remettre l'alerte au-dessus du premier arrêt et les arrêts en ordre décroissant (facultatif > remplacements > office > essentiel)")
        brut = lus.get("config/seuils-espace.json") or {}
        t = brut.get("trident") or {}
        if t and not (t.get("alerte_go", 0) > t.get("arret_go", 0)):
            constat("seuils-trident", "a_voir", "Trident : l'alerte n'arrive pas avant l'arrêt", json.dumps(t), "valeurs inversées",
                    "alerte_go doit dépasser arret_go (le code corrige à arret_go + 50, mais le fichier ment)")
    except Exception as e:
        constat("seuils-lecture", "info", "Échelle d'espace non contrôlée", type(e).__name__)
    # plafond : réserves sous le plafond
    p = lus.get("config/plafond-nuit.json") or {}
    if p:
        res = p.get("reserve") or {}
        for k in ("films", "saisons", "go"):
            somme = sum(float((res.get(c) or {}).get(k, 0)) for c in res)
            if k in p and somme >= float(p[k]):
                constat("plafond-reserves:" + k, "a_voir", "Plafond de nuit : les réserves mangent tout le plafond (%s)" % k,
                        "réserves %.0f ≥ plafond %s" % (somme, p[k]), "plafond baissé sans baisser les réserves",
                        "baisser reserve.manuel/defaut.%s ou remonter %s" % (k, k))
    # protections de qualité effectivement actives
    try:
        sys.path.insert(0, os.path.join(PILE, "scripts/qualite"))
        import qualite_lib as Q
        brut = lus.get("config/qualite/regles-v2.json") or {}
        eff = {k: (brut.get(k) if brut.get(k) in ("coupe", "mesure", "actif") else v) for k, v in Q.REGLES_V2_DEFAUT.items()}
        eteintes = [k for k in ("c1_son_garde", "c2_edition_ordre", "c3_dv_selon_master", "c4_noms_son", "b6_garde_edition") if eff.get(k) != "actif"]
        if eteintes:
            constat("protections-eteintes", "grave", "Protections de qualité éteintes : %s" % ", ".join(eteintes),
                    "valeurs effectives : %s" % ", ".join("%s=%s" % (k, eff[k]) for k in eteintes),
                    "config/qualite/regles-v2.json les met à « coupe » ou « mesure »",
                    "les remettre à « actif » dans config/qualite/regles-v2.json (décision de jmorin du 24/12)")
        inconnues = [k for k in brut if k not in Q.REGLES_V2_DEFAUT and not k.startswith("_")]
        if inconnues:
            constat("regles-inconnues", "info", "Règles de qualité inconnues du code : %s" % ", ".join(inconnues), "",
                    "faute de frappe ou règle retirée", "corriger le nom ; une règle inconnue est ignorée")
    except Exception as e:
        constat("protections-lecture", "info", "Protections de qualité non contrôlées", type(e).__name__)
    # fausse alerte « règles illisibles » : l'état dit illisible, le fichier se lit
    et = C.lire_json(os.path.join(PILE, "config/qualite/regles-v2-etat.json"), {}) or {}
    q = et.get("quand") or 0
    if et.get("ligne_bilan") and C.maintenant() - q < 30 * 3600 and "config/qualite/regles-v2.json" in lus:
        mt = os.path.getmtime(os.path.join(PILE, "config/qualite/regles-v2.json"))
        coupables = []
        for f in glob.glob(os.path.join(PILE, "scripts/tests/*.py")) + glob.glob(os.path.join(PILE, "scripts/tests/*/*.py")):
            try:
                if re.search(r"environ\[['\"]QUALITE_REGLES_V2['\"]\]\s*=", open(f, encoding="utf-8").read()):
                    coupables.append(os.path.relpath(f, PILE))
            except OSError:
                pass
        cause = ("l'essai %s pointe QUALITE_REGLES_V2 vers un fichier temporaire absent, et qualite_lib écrit alors l'état RÉEL" % C.et(coupables)
                 if coupables else "un essai ou une tâche lancée avec un autre chemin de règles a écrit l'état réel")
        constat("regles-fausse-alerte", "a_voir", "Fausse alerte attendue au bilan : « règles de qualité illisibles »",
                "état écrit le %s (%s) ; le fichier se lit (modifié le %s)" % (C.jour_fr(q, True), et.get("cause"), C.jour_fr(mt, True)),
                cause,
                "rien à faire sur les règles (elles sont lues) ; l'état s'efface seul après 30 h. Proposition au chantier qualité : n'écrire "
                "l'état que si QUALITE_REGLES_V2 n'est pas surchargé")
    # pause de la box : drapeau et copie lue par la page
    drapeau = os.path.exists(os.path.join(PILE, "config/BOX-ABSENTE"))
    page = C.lire_json(os.path.join(C.DATA, "box-absente.json"), None)
    if page is not None and bool(page.get("absente")) != drapeau:
        constat("box-absence-incoherente", "a_voir", "Pause de la box : la page et le drapeau ne disent pas la même chose",
                "drapeau %s, page %s" % ("posé" if drapeau else "absent", "absente" if page.get("absente") else "présente"),
                "copie de la page pas encore rafraîchie", "python3 -I scripts/box-absence.py --etat (lecture), puis la tâche de la sonde rafraîchit")


# ------------------------------------------------------------------------------------------------ 3. interrupteurs : ce qui a changé
def interrupteurs(lus):
    s = {}
    for k, v in (lus.get("config/qualite/regles-v2.json") or {}).items():
        if not k.startswith("_"):
            s["qualité." + k] = v
    a = lus.get("config/arte/reglages.json") or {}
    s["arte.auto"] = (a.get("auto") or {}).get("actif")
    s["arte.ménage"] = (a.get("menage") or {}).get("actif")
    s["goûts.auto_demande"] = (lus.get("config/demandes/data/gouts-reglages.json") or {}).get("auto_demande")
    p = lus.get("config/plafond-nuit.json") or {}
    for k in ("films", "saisons", "go", "manuel_bloque"):
        s["plafond." + k] = p.get(k)
    se = lus.get("config/seuils-espace.json") or {}
    for d in ("trident", "pool"):
        for k, v in (se.get(d) or {}).items():
            if not k.startswith("_"):
                s["espace.%s.%s" % (d, k)] = v
    s["espace.garde"] = (se.get("remplacements") or {}).get("garde")
    b = lus.get("config/bilan-profils.json") or {}
    s["bilan.actif"] = b.get("actif")
    for pid, x in (b.get("profils") or {}).items():
        s["bilan.abonné.%s" % pid] = (x or {}).get("abonne")
    s["son.secours_sans_dts"] = ((lus.get("config/home-cinema/chaine-decodage.json") or {}).get("secours_sans_dts") or {}).get("actif")
    try:
        txt = open(os.path.join(PILE, "scripts/liens-veille.py"), encoding="utf-8").read()
        for k in ("OFFICE_ACTIF", "OFFICE_MA_LISTE"):
            m = re.search(r"^%s\s*=\s*(\w+)" % k, txt, re.M)
            s["liens." + k] = m.group(1) if m else None
    except OSError:
        pass
    for nom, rel in (("box.pause", "config/BOX-ABSENTE"), ("bilan.coupé", "config/bilan-profils.off"),
                     ("nuit_calme.coupée", "config/demandes/data/nuit-calme.off")):
        s[nom] = os.path.exists(os.path.join(PILE, rel))
    return s


def changements(avant, apres):
    if not avant:
        return []
    out = []
    for k in sorted(set(avant) | set(apres)):
        if avant.get(k) != apres.get(k):
            out.append("%s : %s → %s" % (k, avant.get(k), apres.get(k)))
    return out


# ------------------------------------------------------------------------------------------------ 4. plafond de la nuit passée
def recompte_nuit(debut, fin):
    """Recomptage indépendant du compteur du plafond : [(file, genre, titre)]."""
    out = []
    try:
        c = C.sqlite_ro(os.path.join(PILE, "config/qualite/etat.db"))
        for r in c.execute("select titre, date from remplacements"):
            t = C.epoch(r["date"])
            if t and debut <= t < fin:
                out.append(("meilleure version", "film", r["titre"]))
        c.close()
    except Exception:
        pass
    for x in C.lire_jsonl(os.path.join(PILE, "config/qualite/remplacements-langue/journal.jsonl"), 2000):
        t = C.epoch(x.get("date"))
        if t and debut <= t < fin:
            out.append(("remplacements-langue", "film" if x.get("genre") == "movie" else "saison", x.get("titre")))
    rs = C.lire_json(os.path.join(PILE, "config/qualite/repli-series.json"), {}) or {}
    vus = set()
    for e in (rs.get("episodes") or {}).values():
        p = e.get("pris") or {}
        t = C.epoch(p.get("date"))
        if t and debut <= t < fin:
            k = (e.get("serie"), e.get("s"))
            if k not in vus:
                vus.add(k)
                out.append(("repli-series", "saison", "%s S%02d" % (e.get("serie"), int(e.get("s") or 0))))
    return out


def plafond(lus):
    try:
        sys.path.insert(0, os.path.join(PILE, "scripts"))
        import plafond_nuit
    except Exception as e:
        constat("plafond-lecture", "info", "Plafond de nuit non contrôlé", type(e).__name__)
        return {}
    t = C.maintenant()
    deb = plafond_nuit.debut_nuit(t).timestamp()
    e = plafond_nuit.etat_nuit(t)
    p = lus.get("config/plafond-nuit.json") or {}
    lim = {k: p.get(k, e["plafond"][k]) for k in ("films", "saisons", "go")}
    manuel = (e.get("par_classe") or {}).get("manuel") or {}
    hors_manuel = {k: e[k] - (manuel.get(k) or 0) for k in ("films", "saisons", "go")}
    for k in ("films", "saisons", "go"):
        if hors_manuel[k] > float(lim[k]) + 1e-9:
            constat("plafond-depasse:" + k, "grave", "Plafond de nuit dépassé (%s)" % k,
                    "%s envoyés hors demandes manuelles pour un plafond de %s" % (hors_manuel[k], lim[k]),
                    "une file a envoyé sans passer par plafond_nuit.autoriser()", "relire par_file du compteur (python3 -I scripts/plafond_nuit.py --etat)")
    pose = 0.0
    try:                                    # le plafond n'existe que depuis son premier commit : rien avant ne peut être « non compté »
        pose = float(subprocess.run(["git", "-C", PILE, "log", "--diff-filter=A", "--format=%ct", "--", "scripts/plafond_nuit.py"],
                                    capture_output=True, text=True, timeout=20).stdout.split()[-1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    ind = recompte_nuit(max(deb, pose), t)
    n_ind = {"films": len([x for x in ind if x[1] == "film"]), "saisons": len({x[2] for x in ind if x[1] == "saison"})}
    n_cpt = {"films": e["films"], "saisons": e["saisons"]}
    for k in ("films", "saisons"):
        if n_ind[k] > n_cpt[k]:
            constat("plafond-non-compte:" + k, "a_voir", "Plafond de nuit : %d %s envoyés sans être comptés" % (n_ind[k] - n_cpt[k], k),
                    "recomptés %d (%s), compteur %d" % (n_ind[k], C.et(sorted({x[0] for x in ind if (x[1] == 'film') == (k == 'films')})), n_cpt[k]),
                    "une file remplace sans appeler plafond_nuit.noter() (crochet manquant), ou un remplacement manuel d'avant la pose",
                    "vérifier le crochet dans la file citée ; rien n'est défait")
    return {"nuit": e.get("nuit"), "compteur": n_cpt, "go": e.get("go"), "recompte": n_ind, "plafond": lim, "atteint": e.get("atteint"),
            "detail_recompte": [{"file": a, "genre": b, "titre": c} for a, b, c in ind][:40]}


# ------------------------------------------------------------------------------------------------ 5. minuteries
def _show(unites, props):
    out = sh("systemctl", "show", "--timestamp=unix", "-p", ",".join(props), *unites, timeout=60)
    blocs, cur = [], {}
    for l in out.splitlines() + [""]:
        if not l.strip():
            if cur:
                blocs.append(cur)
                cur = {}
            continue
        k, _, v = l.partition("=")
        if k in cur and k.startswith("Timers"):
            cur[k] += "\n" + v
        else:
            cur[k] = v
    return blocs


def _ts(v):
    v = (v or "").strip()
    return float(v[1:]) if v.startswith("@") and v[1:].replace(".", "").isdigit() else None


_CAL = {}


def occurrences(spec, debut, fin):
    """Occurrences d'une expression OnCalendar entre debut et fin (epoch), par systemd-analyze (aucune unité touchée)."""
    cle = (spec, int(debut) // 60, int(fin) // 60)
    if cle in _CAL:
        return _CAL[cle]
    out = sh("systemd-analyze", "calendar", "--iterations=400", "--base-time=@%d" % int(debut), spec, timeout=20)
    L = []
    for m in re.finditer(r"\(in UTC\): \w+ (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) UTC", out):
        t = datetime.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=datetime.timezone.utc).timestamp()
        if t > fin:
            break
        L.append(t)
    _CAL[cle] = L
    return L


def _duree_s(txt):
    s = 0.0
    for n, u in re.findall(r"(\d+(?:\.\d+)?)\s*(d|h|min|ms|us|s)\b", txt or ""):
        s += float(n) * {"d": 86400, "h": 3600, "min": 60, "s": 1, "ms": 0.001, "us": 1e-6}[u]
    return s


def minuteries():
    noms = sorted(set(re.findall(r"(media-[\w@.-]+?\.timer)", sh("systemctl", "list-timers", "--all", "--plain", "--no-legend", timeout=30))))
    if not noms:
        return {"total": 0}
    props = ["Id", "Unit", "ActiveState", "ActiveEnterTimestamp", "TimersCalendar", "TimersMonotonic", "LastTriggerUSec", "RandomizedDelaySec"]
    T = _show(noms, props)
    services = [x.get("Unit") for x in T if x.get("Unit")]
    S = {x.get("Id"): x for x in _show(services, ["Id", "Result", "ActiveState", "ExecMainStatus", "ExecMainStartTimestamp",
                                                  "ConditionResult", "ProtectSystem", "FragmentPath"])}
    t = C.maintenant()
    manquees, jamais, a_venir, echecs, retards = [], [], [], [], []
    for x in T:
        nom, svc = x.get("Id"), x.get("Unit")
        if x.get("ActiveState") != "active":
            continue
        actif_depuis = _ts(x.get("ActiveEnterTimestamp")) or 0
        dernier = _ts(x.get("LastTriggerUSec"))
        alea = _duree_s(x.get("RandomizedDelaySec"))
        tol = alea + 15 * 60
        s = S.get(svc) or {}
        if s.get("Result") and s.get("Result") != "success" and s.get("ActiveState") == "failed":
            echecs.append({"minuterie": nom, "service": svc, "resultat": s.get("Result"), "code": s.get("ExecMainStatus")})
        specs = re.findall(r"OnCalendar=([^;]+?)\s*;", x.get("TimersCalendar") or "")
        if specs:
            attendu = []
            for sp in specs:
                attendu += [o for o in occurrences(sp.strip(), t - 8 * 86400, t - tol) if o >= actif_depuis]
            if not attendu:
                if not dernier:
                    prochain = min([o for sp in specs for o in occurrences(sp.strip(), t - 60, t + 8 * 86400)] or [0])
                    a_venir.append({"minuterie": nom, "premier": prochain})
                continue
            der_att = max(attendu)
            if not dernier:
                jamais.append({"minuterie": nom, "service": svc, "attendu": der_att, "pose": actif_depuis})
            elif dernier + 60 < der_att - alea - 60:
                manquees.append({"minuterie": nom, "service": svc, "attendu": der_att, "dernier": dernier})
            continue
        m = re.findall(r"OnUnitActiveUSec=([^;]+?)\s*;", x.get("TimersMonotonic") or "")
        if m and dernier:
            per = _duree_s(m[0])
            if per and t - dernier > 3 * per + tol and t - actif_depuis > 3 * per + tol:
                retards.append({"minuterie": nom, "service": svc, "periode_s": per, "dernier": dernier})
    for e in echecs:
        constat("echec:" + e["service"], "grave", "Tâche en échec : %s" % e["service"].replace(".service", ""),
                "résultat %s (code %s)" % (e["resultat"], e["code"]), "voir journalctl -u %s -n 50" % e["service"],
                "lire le journal, corriger, puis systemctl reset-failed %s" % e["service"])
    if jamais:
        constat("premier-passage-manque", "a_voir", "Premier passage dû mais jamais fait : %s" % C.et([j["service"].replace(".service", "") for j in jamais]),
                "; ".join("%s attendu le %s" % (j["minuterie"], C.jour_fr(j["attendu"], True)) for j in jamais[:5]),
                "station éteinte ou en veille à l'heure dite (Persistent=false), ou minuterie posée juste après l'heure",
                "rien de perdu : le passage suivant aura lieu à l'heure ; relancer à la main si c'est urgent",
                {"liste": jamais})
    if manquees:
        constat("passages-manques", "a_voir", "Passages manqués : %s" % C.et([m_["service"].replace(".service", "") for m_ in manquees]),
                "; ".join("%s attendu %s, dernier %s" % (m_["minuterie"], C.jour_fr(m_["attendu"], True), C.jour_fr(m_["dernier"], True)) for m_ in manquees[:5]),
                "station en veille ou redémarrée à l'heure dite (Persistent=false)", "relance sûre si la tâche est dans la liste fermée, sinon attendre le prochain passage",
                {"liste": manquees})
    if retards:
        constat("intervalles-arretes", "a_voir", "Tâches fréquentes arrêtées : %s" % C.et([r_["service"].replace(".service", "") for r_ in retards]),
                "; ".join("%s dernier passage %s" % (r_["minuterie"], C.jour_fr(r_["dernier"], True)) for r_ in retards[:5]),
                "un service resté bloqué (OnUnitActiveSec ne relance qu'après la fin) ou une condition jamais vraie",
                "systemctl status de la tâche citée", {"liste": retards})
    sans_durcissement = sorted({svc.replace(".service", "") for svc, s in S.items() if (s.get("ProtectSystem") or "no") == "no"})
    return {"_services": S, "total": len(T), "echecs": echecs, "jamais": jamais, "manquees": manquees, "intervalles_arretes": retards,
            "premiers_a_venir": sorted(a_venir, key=lambda a: a["premier"])[:30], "sans_durcissement": sans_durcissement}


def relances(mi, appliquer):
    sures = set((C.reglages().get("superviseur") or {}).get("relance_sure") or RELANCE_SURE_DEFAUT)
    for m in (mi.get("manquees") or []) + (mi.get("jamais") or []):
        svc = m.get("service")
        if svc not in sures:
            continue
        if appliquer:
            sh("systemctl", "start", "--no-block", svc, timeout=20)
        CORR.append({"quoi": "relance", "service": svc, "pourquoi": "passage du %s manqué" % C.jour_fr(m["attendu"], True),
                     "fait": bool(appliquer), "texte": "j'ai relancé %s (passage du %s manqué)" % (svc.replace(".service", ""), C.jour_fr(m["attendu"], True))})


# ------------------------------------------------------------------------------------------------ 6. promesses datées des rapports
MOTS_PROMESSE = re.compile(r"(premi[eè]re? (?:passage|nuit|vrai|vraie|mesure|bilan|s[ée]lection|audit|r[ée]sum[ée]|tri|relev[ée])|prochain passage|"
                           r"prochaine nuit|à lire|à v[ée]rifier|à constater|lire (?:leur|son|le) r[ée]sultat|à partir du|dès le|attendu le|pr[ée]vu le|"
                           r"rendez-vous)[^.;|]{0,45}?(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b(?:\s*(?:à|a|,)?\s*(\d{1,2})[:h](\d{2}))?", re.I)


def _date_promesse(j, m, a, h, mi, ref):
    try:
        a = int(a) if a else (ref.year + 1 if int(m) < ref.month - 6 else ref.year)
        return datetime.datetime(a, int(m), int(j), int(h) if h else 23, int(mi) if mi else 59).timestamp()
    except ValueError:
        return None


def promesses(mi_services):
    t = C.maintenant()
    ref = datetime.datetime.fromtimestamp(t)
    dues, a_venir, vues = [], [], set()
    fichiers = [f for f in glob.glob(os.path.join(PILE, "plan/*.md")) + glob.glob(os.path.join(PILE, "plan/*/*.md"))
                if t - os.path.getmtime(f) < 10 * 86400]
    for f in sorted(fichiers):
        try:
            lignes = open(f, encoding="utf-8").read().splitlines()
        except OSError:
            continue
        for l in lignes:
            for d in MOTS_PROMESSE.finditer(l):
                q = _date_promesse(*d.groups()[1:], ref=ref)
                if not q or not (t - 30 * 86400 < q < t + 8 * 86400):
                    continue
                txt = re.sub(r"\s+", " ", l.strip(" -*|"))[:220]
                cle = (os.path.relpath(f, PILE), txt, int(q))
                if cle in vues:
                    continue
                vues.add(cle)
                e = {"fichier": cle[0], "texte": txt, "echeance": int(q)}
                unites = sorted(set(re.findall(r"media-[a-z0-9-]+", l)))
                m_ch = re.match(r"plan/([a-z0-9-]+?)-2026\d{4}/", cle[0])      # rapport d'un chantier : plan/<tâche>-AAAAMMJJ/ -> media-<tâche>
                if not unites and m_ch and (m_ch.group(1) and ("media-%s.service" % m_ch.group(1)) in mi_services):
                    unites = ["media-" + m_ch.group(1)]
                if q <= t:
                    e["verdict"], e["preuve"] = "à relire", ""
                    for u in unites:
                        s = mi_services.get(u + ".service")
                        if s:
                            dern = _ts(s.get("ExecMainStartTimestamp"))
                            if dern and dern >= q - 3 * 3600:
                                e["verdict"] = "tenue" if s.get("Result") == "success" else "en échec"
                                e["preuve"] = "%s passé le %s (%s)" % (u, C.jour_fr(dern, True), s.get("Result"))
                            else:
                                e["verdict"], e["preuve"] = "non tenue", "%s pas passé depuis le %s" % (u, C.jour_fr(q, True))
                            break
                    dues.append(e)
                else:
                    a_venir.append(e)
    dues.sort(key=lambda e: -e["echeance"])
    a_venir.sort(key=lambda e: e["echeance"])
    du_jour = [e for e in dues if e["echeance"] > t - 26 * 3600]
    non_tenues = [e for e in du_jour if e["verdict"] in ("non tenue", "en échec")]
    if non_tenues:
        constat("promesses-non-tenues", "a_voir", "Promesse datée non tenue : %s" % non_tenues[0]["texte"][:90],
                "%s (%s)" % (non_tenues[0]["preuve"], non_tenues[0]["fichier"]), "tâche pas encore passée ou en échec",
                "relire le rapport cité", {"liste": non_tenues})
    a_relire = [e for e in du_jour if e["verdict"] == "à relire"]
    if a_relire:
        constat("promesses-a-relire", "info", "%s des rapports arrivée(s) à échéance, à relire" % C.pluriel(len(a_relire), "promesse"),
                C.et([e["fichier"] for e in a_relire]), "échéance du jour", "voir la liste dans la page (rubrique Intelligence)",
                {"liste": a_relire[:20]})
    return {"dues_24h": du_jour[:40], "a_venir_7j": a_venir[:40], "dues_30j": len(dues)}


# ------------------------------------------------------------------------------------------------ 7. dépôt contre installé
def ecarts_installes():
    ecarts, absents = [], []
    for f in sorted(glob.glob(os.path.join(PILE, "scripts/media-*.service")) + glob.glob(os.path.join(PILE, "scripts/media-*.timer"))
                    + glob.glob(os.path.join(PILE, "scripts/media-*.path")) + glob.glob(os.path.join(PILE, "scripts/media-*.service.d/*.conf"))
                    + glob.glob(os.path.join(PILE, "scripts/intelligence/media-*.service")) + glob.glob(os.path.join(PILE, "scripts/intelligence/media-*.timer"))
                    + glob.glob(os.path.join(PILE, "scripts/intelligence/media-*.service.d/*.conf"))):
        rel = os.path.relpath(f, os.path.dirname(f) if not f.endswith(".conf") else os.path.dirname(os.path.dirname(f)))
        inst = os.path.join(SYSTEMD, rel)
        if not os.path.exists(inst):
            absents.append(rel)
            continue
        try:
            if open(f, "rb").read() != open(inst, "rb").read():
                ecarts.append(rel)
        except OSError:
            pass
    if ecarts:
        constat("ecarts-unites", "a_voir", "%s diffère(nt) entre le dépôt et l'installé" % C.pluriel(len(ecarts), "fichier d'unité", "fichiers d'unités"),
                C.et(ecarts, 4), "modification faite dans /etc/systemd/system sans la reporter dans le dépôt, ou l'inverse",
                "comparer avec diff, garder la bonne version des deux côtés", {"liste": ecarts})
    return {"ecarts": ecarts, "non_installes": absents}


def tests_hors_lanceur():
    try:
        txt = open(os.path.join(PILE, "scripts/tests/tout-lancer.py"), encoding="utf-8").read()
    except OSError:
        constat("lanceur-illisible", "grave", "Le lanceur des essais de nuit est illisible", "scripts/tests/tout-lancer.py",
                "fichier vidé ou supprimé", "git -C %s checkout -- scripts/tests/tout-lancer.py" % PILE)
        return []
    if len(txt) < 2000 or "SERIES" not in txt:
        constat("lanceur-vide", "grave", "Le lanceur des essais de nuit semble vidé", "%d octets" % len(txt),
                "réécriture accidentelle", "git -C %s diff scripts/tests/tout-lancer.py, puis checkout" % PILE)
    hors = []
    for f in sorted(glob.glob(os.path.join(PILE, "scripts/tests/*-test.py")) + glob.glob(os.path.join(PILE, "scripts/tests/*-tests.py"))):
        if os.path.basename(f) not in txt:
            hors.append(os.path.basename(f))
    return hors


# ------------------------------------------------------------------------------------------------ fraîcheur de nos propres sorties
def nos_sorties(appliquer):
    t = C.maintenant()
    attendus = {"decisions/index.json": 3 * 3600, "anticiper/suite.json": 26 * 3600, "usage/gouts.json": 26 * 3600, "recherche/index.json": 26 * 3600}
    vieux = []
    for rel, age in attendus.items():
        ch = os.path.join(C.SORTIE, rel)
        if os.path.exists(ch) and t - os.path.getmtime(ch) > age:
            vieux.append(rel)
    if vieux:
        svc = "media-intelligence-decisions.service" if any(v.startswith("decisions") for v in vieux) else "media-intelligence-jour.service"
        if appliquer:
            sh("systemctl", "start", "--no-block", svc, timeout=20)
        CORR.append({"quoi": "regeneration", "service": svc, "pourquoi": "fichiers d'état trop vieux : " + ", ".join(vieux), "fait": bool(appliquer),
                     "texte": "j'ai régénéré %s" % C.et(vieux)})


# ------------------------------------------------------------------------------------------------ mémoire et phrase du bilan
def empreinte(c):
    brut = re.sub(r"\d+", "#", c["titre"]) + "|" + c["gravite"]
    nombres = re.findall(r"\d+", c["titre"])
    return hashlib.sha1((brut + "|" + ",".join(nombres)).encode()).hexdigest()[:12]


def trier_et_dire(memoire, t):
    """Marque nouveau / changé / connu ; choisit ce qui mérite la phrase. Un point déjà dit et inchangé se tait, sauf le rappel
    hebdomadaire (groupé) ; une urgence se dit chaque jour."""
    for c in R:
        m = memoire.get(c["id"]) or {}
        e = empreinte(c)
        c["empreinte"] = e
        c["depuis"] = m.get("premier") or t
        c["nouveau"] = not m
        c["change"] = bool(m) and m.get("empreinte") != e
        c["dire"] = c["gravite"] == "grave" or ((c["nouveau"] or c["change"]) and c["gravite"] == "a_voir")
    rappel = [c for c in R if c["gravite"] == "a_voir" and not c["dire"] and t - (memoire.get(c["id"]) or {}).get("dit_le", 0) > 7 * 86400]
    return rappel


def court(s, n=90):
    s = re.sub(r"\s*\([^)]*\)", "", str(s or "")).split(";")[0].strip()
    if len(s) > n:
        s = s[:n].rsplit(" ", 1)[0] + "…"
    return s


def phrase(rappel, changes):
    dire = sorted([c for c in R if c["dire"]], key=lambda c: (GRAVITES[c["gravite"]], not c["nouveau"]))
    morceaux = []
    if dire:
        c = dire[0]
        s = c["titre"]
        if c.get("cause"):
            s += " (cause probable : %s)" % court(c["cause"])
        if c.get("action"):
            s += " ; %s" % court(c["action"])
        morceaux.append(s)
        if len(dire) > 1:
            morceaux.append("et %s (voir la page, rubrique Intelligence)" % C.pluriel(len(dire) - 1, "autre point", "autres points"))
    if changes:
        morceaux.append("réglage changé : %s" % C.et(changes, 2))
    if CORR:
        morceaux.append(C.et([x["texte"] for x in CORR], 2))
    if rappel and not dire:
        morceaux.append("%s connus, inchangés (depuis le %s)" % (C.pluriel(len(rappel), "point"), C.jour_fr(min(c["depuis"] for c in rappel))))
    if not morceaux:
        return None
    s = "Superviseur : " + " ; ".join(morceaux)
    return (s[:1].upper() + s[1:]).rstrip(" ;") + "."


def executer(appliquer):
    t = C.maintenant()
    del R[:], CORR[:], PROP[:]
    lus = reglages_lisibles()
    coherence(lus)
    memoire = C.lire_json(MEMOIRE, {}) or {}
    inter = interrupteurs(lus)
    changes = changements(memoire.get("_interrupteurs"), inter)
    pl = plafond(lus)
    mi = minuteries()
    S = mi.pop("_services", {})
    pr = promesses(S)
    ec = ecarts_installes()
    hors = tests_hors_lanceur()
    if hors:
        constat("tests-hors-lanceur", "info", "%s hors des essais de nuit" % C.pluriel(len(hors), "série de tests", "séries de tests"),
                C.et(hors, 5), "ajoutées sans ligne dans scripts/tests/tout-lancer.py", "ajouter une ligne par série (édition ciblée)", {"liste": hors})
    if mi.get("sans_durcissement"):
        constat("sans-durcissement", "info", "%s sans bac à sable" % C.pluriel(len(mi["sans_durcissement"]), "tâche", "tâches"),
                C.et(mi["sans_durcissement"], 6), "durcissement pas encore posé (12 restants annoncés le 24/12)",
                "poser durcissement-20261224.conf une nuit sans autre agent", {"liste": mi["sans_durcissement"]})
    relances(mi, appliquer)
    nos_sorties(appliquer)
    rappel = trier_et_dire(memoire, t)
    ligne = phrase(rappel, changes)
    res = {"quand": int(t), "version": 1, "ligne_bilan": ligne,
           "resume": {"constats": len(R), "graves": len([c for c in R if c["gravite"] == "grave"]),
                      "a_voir": len([c for c in R if c["gravite"] == "a_voir"]), "corrections": len(CORR)},
           "constats": sorted(R, key=lambda c: (GRAVITES[c["gravite"]], c["id"])), "corrections": CORR, "propositions": PROP,
           "interrupteurs_changes": changes, "plafond_nuit": pl,
           "minuteries": {k: v for k, v in mi.items()}, "promesses": pr, "unites": ec, "tests_hors_lanceur": hors}
    if appliquer:
        nouvelle = {"_interrupteurs": inter}
        for c in R:
            m = memoire.get(c["id"]) or {}
            nouvelle[c["id"]] = {"premier": m.get("premier") or int(t), "dernier": int(t), "empreinte": c["empreinte"],
                                 "dit_le": int(t) if (c["dire"] or c in rappel) and ligne else m.get("dit_le", 0)}
        C.ecrire_json(SORTIE, res)
        os.makedirs(C.ETAT, exist_ok=True)
        C.ecrire_json(MEMOIRE, nouvelle)
        C.ajouter_jsonl(HISTO, [{"quand": int(t), "ligne": ligne, "constats": [c["id"] for c in R], "corrections": [x["texte"] for x in CORR]}], 400)
    return res


def retour():
    dest = "/var/lib/autre-service/sauvegardes/intelligence-20261224/retour/superviseur-%s" % time.strftime("%Y%m%d-%H%M%S")
    os.makedirs(dest, exist_ok=True)
    for f in (SORTIE, MEMOIRE, HISTO):
        if os.path.exists(f):
            shutil.move(f, os.path.join(dest, os.path.basename(f)))
    print("mis de côté dans", dest)


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour", "--etat"):
        print("usage : superviseur.py --simuler | --appliquer | --retour | --etat", file=sys.stderr)
        return 2
    if a[0] == "--retour":
        retour()
        return 0
    if a[0] == "--etat":
        d = C.lire_json(SORTIE, {}) or {}
        print(d.get("ligne_bilan") or "rien à dire", "(%s)" % (C.jour_fr(d["quand"], True) if d.get("quand") else "jamais passé"))
        return 0
    res = executer(a[0] == "--appliquer")
    print("Phrase du bilan :", res["ligne_bilan"] or "(rien : silence)")
    for c in res["constats"]:
        print("  [%s]%s %s — %s" % (c["gravite"], " (nouveau)" if c.get("nouveau") else "", c["titre"], c["detail"][:160]))
    for x in res["corrections"]:
        print("  correction%s : %s" % ("" if x["fait"] else " (simulée)", x["texte"]))
    mi = res["minuteries"]
    print("  minuteries : %s ; manquées %d ; premiers passages dus jamais faits %d ; échecs %d ; sans durcissement %d" % (
        mi.get("total"), len(mi.get("manquees") or []), len(mi.get("jamais") or []), len(mi.get("echecs") or []), len(mi.get("sans_durcissement") or [])))
    print("  promesses dues 24 h : %d ; à venir 7 j : %d" % (len(res["promesses"]["dues_24h"]), len(res["promesses"]["a_venir_7j"])))
    if a[0] == "--simuler":
        print("(simulation : rien écrit, rien relancé)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
