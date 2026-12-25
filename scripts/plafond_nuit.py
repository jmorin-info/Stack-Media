#!/usr/bin/env python3
"""plafond_nuit.py (socle-suite-20261224, constat 6 de la revue du 24/12) : PLAFOND COMMUN des remplacements par nuit.

Chaque file qui remplace un fichier (remplacements-langue, repli-series, repli-demandes, ameliorer, file-remux, qualite-audit, son-animation,
series-montee) garde ses propres limites ; ce module borne en plus le TOTAL de la nuit, en titres et en Go :
  - réglage : config/plafond-nuit.json (un seul fichier ; absent ou illisible : mêmes valeurs par défaut que ci-dessous) ;
  - compteur partagé : config/qualite/plafond-nuit-etat.json (une nuit = 12:00 -> 12:00, comme qualite_lib.debut_nuit), écrit sous flock.
API (deux appels par point d'envoi, juste avant et juste après le POST /release) :
  ok, raison = autoriser(file, genre, go=0, classe=None)   genre « film » ou « saison » (une saison ou des épisodes d'une même saison)
                                                          ou « episode » (coherence-20261225, constat 13 : un épisode seul, ex. « préparer
                                                          la suite » : compté à part, en Go seulement, jamais comme une saison)
  noter(file, genre, go=0, titre="", classe=None)           après un envoi réussi
Priorité quand le plafond approche (classe d'une file : config « classes », ou paramètre classe) :
  manuel (demandé à la main par jmorin) > defaut (corrections : incomplet, langue, fichier abîmé) > qualite (montées de qualité).
  Une classe s'arrête quand le reste de la nuit tombe sous les réserves des classes plus prioritaires ; « manuel » n'est jamais bloqué si
  manuel_bloque=false (compté quand même). Plafond atteint pour les films : plus de film ; pour les saisons : plus de saison ; Go : plus rien.
Essais : lancé depuis les tests ou en simulation (lib_commun.en_essai), rien n'est écrit dans le vrai compteur ; sans PLAFOND_NUIT_ETAT,
le plafond est inactif dans les tests des files (leurs bancs restent ce qu'ils étaient) ; PLAFOND_NUIT_ETAT=<fichier> l'active sur ce fichier.
Usage : plafond_nuit.py --etat   (lecture seule : la nuit en cours, par file et par classe)
"""
import datetime, fcntl, json, os, sys, time

PILE = "/srv/media-stack"
CONFIG = os.environ.get("PLAFOND_NUIT_CONFIG", PILE + "/config/plafond-nuit.json")
ETAT_REEL = PILE + "/config/qualite/plafond-nuit-etat.json"
DEFAUT = {
    "films": 8, "saisons": 3, "go": 400,
    "manuel_bloque": False,
    "go_estime": {"film": 25, "saison": 30, "episode": 3},
    "reserve": {"manuel": {"films": 1, "saisons": 1, "go": 60}, "defaut": {"films": 2, "saisons": 1, "go": 80}},
    # erreurs-optimisation-20261225 (option A, accord de jmorin du 25/12) : part GARANTIE à la montée automatique (classe « qualite »),
    # À L'INTÉRIEUR du plafond : tant qu'elle n'est pas utilisée ni rendue, les classes « defaut » et « qualite hors part » ne la consomment
    # pas ; le manuel passe toujours mais ne la consomme pas non plus. Rendue aux autres classes quand les files de montée ont dit « rien à
    # monter » cette nuit (rendre_part) ou à partir de « liberation » (heure locale).
    # Valeur par défaut nulle : la part n'existe que par config/plafond-nuit.json (retour : retirer la clé « part_qualite »).
    "part_qualite": {"films": 0, "saisons": 0, "go": 0, "liberation": "05:00", "files": ["file-remux", "series-montee"]},
    "classes": {"ameliorer": "manuel", "repli-demandes": "manuel", "remplacements-langue": "defaut", "repli-series": "defaut",
                "file-remux": "qualite", "qualite-audit": "qualite", "son-animation": "qualite", "series-montee": "qualite",
                "ameliorer-anime": "qualite", "liens-veille": "defaut"},
}
ORDRE = ("manuel", "defaut", "qualite")
_MEMOIRE = {}


def reglages():
    d = json.loads(json.dumps(DEFAUT))
    try:
        u = json.load(open(CONFIG, encoding="utf-8"))
        for k in ("films", "saisons", "go"):
            if k in u:
                d[k] = max(0, int(u[k]))
        if "manuel_bloque" in u:
            d["manuel_bloque"] = bool(u["manuel_bloque"])
        for k in ("go_estime", "reserve", "classes", "part_qualite"):
            if isinstance(u.get(k), dict):
                d[k].update(u[k])
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return d


def debut_nuit(t=None):
    t = datetime.datetime.fromtimestamp(t or time.time())
    d = t.replace(hour=12, minute=0, second=0, microsecond=0)
    return d if t >= d else d - datetime.timedelta(days=1)


def _essai():
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import lib_commun
        return lib_commun.en_essai("")
    except Exception:
        return ""


def _mode():
    """-> (chemin ou None, écriture permise, actif)."""
    env = os.environ.get("PLAFOND_NUIT_ETAT")
    if env:
        return env, True, True
    e = _essai()
    if not e:
        return ETAT_REEL, True, True
    if "simulation" in e:
        return ETAT_REEL, False, True        # --simuler d'une file : lit le vrai compteur, n'écrit rien
    return None, False, False                # tests des files : plafond inactif, rien d'écrit


def _lire(chemin, t=None):
    nuit = debut_nuit(t).strftime("%Y-%m-%d")
    if chemin is None:
        d = _MEMOIRE
    else:
        try:
            d = json.load(open(chemin, encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
    if d.get("nuit") != nuit:
        d = {"nuit": nuit, "envois": [], "refus": []}
    d.setdefault("envois", [])
    d.setdefault("refus", [])
    return d


def _ecrire(chemin, d):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, chemin)


class _Verrou:
    def __init__(self, chemin):
        self.p = (chemin + ".verrou") if chemin else None
        self.f = None

    def __enter__(self):
        if self.p:
            os.makedirs(os.path.dirname(self.p), exist_ok=True)
            self.f = open(self.p, "a")
            fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        if self.f:
            fcntl.flock(self.f, fcntl.LOCK_UN)
            self.f.close()


def _classe(file, classe, r):
    c = classe or r["classes"].get(file) or "qualite"
    return c if c in ORDRE else "qualite"


def _go(genre, go, r):
    try:
        go = float(go or 0)
    except (TypeError, ValueError):
        go = 0.0
    if go > 1e6:            # octets -> Go
        go = go / 1e9
    return round(go if go > 0 else float(r["go_estime"].get(genre, 25)), 1)


def _cle_saison(e):
    return (e.get("titre") or "").strip().lower() or None


def totaux(d):
    """Une saison = un titre « Série Snn » distinct (plusieurs épisodes d'une même saison comptent pour une saison)."""
    t = {"films": 0, "saisons": 0, "episodes": 0, "go": 0.0, "par_file": {}, "par_classe": {}}
    vues = set()
    for e in d.get("envois", []):
        k = {"film": "films", "episode": "episodes"}.get(e.get("genre"), "saisons")
        if k == "saisons":
            c = _cle_saison(e)
            if c and c in vues:
                t["go"] += float(e.get("go") or 0)
                continue
            if c:
                vues.add(c)
        t[k] += 1
        t["go"] += float(e.get("go") or 0)
        for cle, nom in (("par_file", e.get("file")), ("par_classe", e.get("classe"))):
            x = t[cle].setdefault(nom or "?", {"films": 0, "saisons": 0, "episodes": 0, "go": 0.0})
            x[k] += 1
            x["go"] = round(x["go"] + float(e.get("go") or 0), 1)
    t["go"] = round(t["go"], 1)
    return t


def limites(classe, r=None):
    """Limites de la nuit pour une classe : plafond moins les réserves des classes plus prioritaires."""
    r = r or reglages()
    lim = {"films": r["films"], "saisons": r["saisons"], "go": float(r["go"])}
    for c in ORDRE[:ORDRE.index(classe)]:
        res = r["reserve"].get(c) or {}
        for k in lim:
            lim[k] -= float(res.get(k, 0))
    return {k: max(0, v) for k, v in lim.items()}


def part_restante(d, r, t=None):
    """Part de la montée automatique encore réservée cette nuit : {films, saisons, go} (zéros si rendue ou libérée)."""
    p = r.get("part_qualite") or {}
    z = {"films": 0, "saisons": 0, "go": 0.0}
    if not p or not any(float(p.get(k) or 0) for k in z):
        return z
    lib = str(p.get("liberation") or "")
    try:
        h, m = (int(x) for x in lib.split(":"))
        maintenant = datetime.datetime.fromtimestamp(t or time.time())
        if maintenant.hour < 12 and (maintenant.hour, maintenant.minute) >= (h, m):
            return z
    except ValueError:
        pass
    files = set(p.get("files") or [])
    if files and files <= set(d.get("parts_rendues") or []):
        return z
    q = totaux(d)["par_classe"].get("qualite") or {}
    return {k: max(0.0, float(p.get(k) or 0) - float(q.get(k) or 0)) for k in z}


def dans_part(d, genre, go, r, titre="", t=None):
    """La montée automatique tient-elle dans ce qui reste de SA part (comptée par classe) ? Une part rendue ou libérée ne garantit plus
    rien : la montée suit alors la règle commune (la part n'augmente jamais le total)."""
    res = part_restante(d, r, t)
    if genre == "film" and res["films"] < 1:
        return False
    if genre not in ("film", "episode"):
        deja = titre and any(e.get("classe") == "qualite" and e.get("genre") != "film" and _cle_saison(e) == titre.strip().lower() for e in d.get("envois", []))
        if not deja and res["saisons"] < 1:
            return False
    return go <= res["go"] + 1e-9


def _decider(d, genre, go, classe, r, titre="", t_=None):
    t = totaux(d)
    k = "films" if genre == "film" else "saisons"
    if classe == "manuel" and not r["manuel_bloque"]:
        return True, ""
    if classe == "qualite" and dans_part(d, genre, go, r, titre, t_):
        return True, ""                          # option A : la part garantie de la montée automatique
    lim = limites(classe, r)
    res_q = part_restante(d, r, t_)              # option A : la part non utilisée de la montée n'est consommée par personne d'autre
    for kk in lim:
        lim[kk] = max(0, lim[kk] - res_q[kk])
    if genre == "episode":                       # un épisode seul : en Go seulement, ne consomme ni film ni saison
        if t["go"] + go > lim["go"] + 1e-9:
            return False, "plafond commun de la nuit : %.0f Go + %.0f Go dépasserait %.0f Go (classe %s)" % (t["go"], go, lim["go"], classe)
        return True, ""
    deja = k == "saisons" and titre and any(e.get("genre") != "film" and _cle_saison(e) == titre.strip().lower() for e in d.get("envois", []))
    if not deja and t[k] + 1 > lim[k]:
        return False, "plafond commun de la nuit : %d %s sur %d (classe %s)" % (t[k], "film(s)" if k == "films" else "saison(s)", lim[k], classe)
    if t["go"] + go > lim["go"] + 1e-9:
        return False, "plafond commun de la nuit : %.0f Go + %.0f Go dépasserait %.0f Go (classe %s)" % (t["go"], go, lim["go"], classe)
    return True, ""


def autoriser(file, genre, go=0, classe=None, t=None, titre=""):
    """(ok, raison). Refus : à traiter comme un quota passager (nouvel essai la nuit suivante). Ne lève jamais d'exception."""
    try:
        chemin, ecrit, actif = _mode()
        if not actif:
            return True, ""
        r = reglages()
        c = _classe(file, classe, r)
        g = _go(genre, go, r)
        with _Verrou(chemin if ecrit else None):
            d = _lire(chemin, t)
            ok, raison = _decider(d, genre, g, c, r, titre, t)
            if not ok and ecrit and not any(x.get("file") == file and x.get("genre") == genre for x in d["refus"]):
                d["refus"].append({"quand": int(time.time()), "file": file, "classe": c, "genre": genre, "raison": raison})
                _ecrire(chemin, d)
        return ok, raison
    except Exception as e:                       # le plafond ne doit jamais casser une file : en cas de panne, on laisse passer
        return True, "plafond illisible (%s)" % type(e).__name__


def noter(file, genre, go=0, titre="", classe=None, t=None):
    try:
        chemin, ecrit, actif = _mode()
        if not actif or not ecrit:
            return
        r = reglages()
        with _Verrou(chemin):
            d = _lire(chemin, t)
            d["envois"].append({"quand": int(time.time()), "file": file, "classe": _classe(file, classe, r), "genre": genre,
                                "go": _go(genre, go, r), "titre": (titre or "")[:120]})
            _ecrire(chemin, d)
    except Exception:
        pass


def rendre_part(file, t=None):
    """Une file de montée n'a rien à monter cette nuit : elle rend sa part (quand toutes l'ont rendue, la part revient aux autres)."""
    try:
        chemin, ecrit, actif = _mode()
        if not actif or not ecrit:
            return
        with _Verrou(chemin):
            d = _lire(chemin, t)
            if file not in d.setdefault("parts_rendues", []):
                d["parts_rendues"].append(file)
                _ecrire(chemin, d)
    except Exception:
        pass


def etat_nuit(t=None, chemin=None):
    """Résumé d'une nuit (lecture seule) : films, saisons, go, atteint (un refus a eu lieu), refus, par_file."""
    r = reglages()
    d = _lire(chemin or _mode()[0], t)       # tests des files (sans PLAFOND_NUIT_ETAT) : nuit vide, jamais le vrai compteur
    tt = totaux(d)
    q = tt["par_classe"].get("qualite") or {}
    tt["part_qualite"] = {"reglage": r.get("part_qualite"), "utilise": {k: q.get(k, 0) for k in ("films", "saisons", "go")},
                          "rendue_par": d.get("parts_rendues") or []}
    tt.update(nuit=d["nuit"], refus=d["refus"], atteint=bool(d["refus"]),
              plafond={"films": r["films"], "saisons": r["saisons"], "go": r["go"]})
    # ia-autour-20261225 (lisibilité seulement, AUCUNE règle changée) : qui a rempli la nuit (automatique / manuel) et ce qui pèse vraiment
    # sur le disque. Un envoi passe par un lien (servi en ligne, 0 octet sur le disque) sauf s'il porte « disque » ; s'y ajoutent les
    # copies « Garder sur le disque » terminées cette nuit (état du rapatriement, lecture seule, seulement pour le vrai compteur).
    vide = {"films": 0, "saisons": 0, "episodes": 0, "go": 0.0}
    man = dict(vide, **(tt["par_classe"].get("manuel") or {}))
    auto = dict(vide)
    for cl, x in tt["par_classe"].items():
        if cl != "manuel":
            for k in vide:
                auto[k] = round(auto[k] + x.get(k, 0), 1) if k == "go" else auto[k] + x.get(k, 0)
    for x in (man, auto):
        x["titres"] = x["films"] + x["saisons"] + x["episodes"]
    disque = sum(float(e.get("go") or 0) for e in d.get("envois", []) if e.get("disque"))
    copies = 0
    f_rap = os.environ.get("PLAFOND_NUIT_RAPATRIEMENT") or (PILE + "/config/rapatriement/etat.json" if (chemin or _mode()[0]) == ETAT_REEL else None)
    if f_rap:
        try:
            t0 = debut_nuit(t).timestamp()
            for x in json.load(open(f_rap, encoding="utf-8")).get("termines") or []:
                if x.get("etat") in ("fait", "termine", "ok") and t0 <= (x.get("fin") or 0) < t0 + 86400 and "retour" not in str(x.get("action")):
                    disque += (x.get("octets") or x.get("total") or 0) / 1e9
                    copies += 1
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    tt.update(manuel=man, automatique=auto, sur_disque_go=round(disque, 1), copies_disque=copies,
              en_ligne_go=round(max(0.0, tt["go"] - sum(float(e.get("go") or 0) for e in d.get("envois", []) if e.get("disque"))), 1))
    return tt


def ligne_bilan(t=None, chemin=None):
    """« Cette nuit : N remplacements, X Go » (+ plafond atteint) ; None si rien envoyé ni refusé."""
    e = etat_nuit(t, chemin)
    n = e["films"] + e["saisons"] + e.get("episodes", 0)
    if not n and not e["atteint"]:
        return None
    det = []
    if e["films"]:
        det.append("%d film%s" % (e["films"], "s" if e["films"] > 1 else ""))
    if e["saisons"]:
        det.append("%d saison%s" % (e["saisons"], "s" if e["saisons"] > 1 else ""))
    if e.get("episodes"):
        det.append("%d épisode%s seul%s" % (e["episodes"], "s" if e["episodes"] > 1 else "", "s" if e["episodes"] > 1 else ""))
    s = "Cette nuit : %d remplacement%s, %.0f Go" % (n, "s" if n > 1 else "", e["go"])
    if det:
        s += " (" + ", ".join(det) + ")"
    if n:                                             # ia-autour-20261225 : qui a demandé, et ce qui pèse sur le disque
        s += " ; automatique %d / manuel %d ; servi en ligne %.0f Go / sur disque %.0f Go" % (
            e["automatique"]["titres"], e["manuel"]["titres"], e["en_ligne_go"], e["sur_disque_go"])
    pq = e.get("part_qualite") or {}
    fin = ""
    if (pq.get("reglage") or {}).get("go"):
        u = pq["utilise"]
        fin = " ; part de la montée automatique : %.0f Go sur %d (%d film%s, %d saison%s)%s" % (
            u["go"], pq["reglage"].get("go", 0), u["films"], "s" if u["films"] > 1 else "", u["saisons"], "s" if u["saisons"] > 1 else "",
            ", rendue aux autres (rien à monter)" if pq.get("rendue_par") and not u["go"] else "")
    if e["atteint"]:
        s += " ; plafond atteint (%d films, %d saisons, %d Go), la suite reprend la nuit prochaine" % (e["plafond"]["films"], e["plafond"]["saisons"], e["plafond"]["go"])
        # coherence-20261225 : quand les choix de jmorin ont rempli la nuit à eux seuls, le dire, avec ce qui a été reporté
        m = (e.get("par_classe") or {}).get("manuel") or {}
        if m.get("films", 0) >= e["plafond"]["films"] or m.get("go", 0) >= e["plafond"]["go"]:
            noms = {"file-remux": "la file des remux", "series-montee": "les montées de qualité des séries", "a-choisir": "les montées « même édition »",
                    "ameliorer": "les montées de qualité", "remplacements-langue": "les remplacements de langue", "repli-series": "les replis de séries"}
            rep = list(dict.fromkeys(noms.get(r.get("file"), r.get("file") or "?") for r in e["refus"] if r.get("classe") != "manuel"))
            s = "Cette nuit : %d remplacement%s, %.0f Go" % (n, "s" if n > 1 else "", e["go"]) + (" (" + ", ".join(det) + ")" if det else "")
            s += " ; automatique %d / manuel %d ; servi en ligne %.0f Go / sur disque %.0f Go" % (
                e["automatique"]["titres"], e["manuel"]["titres"], e["en_ligne_go"], e["sur_disque_go"])
            s += " ; tes choix (%d film%s, %.0f Go) remplissaient à eux seuls la nuit (plafond %d films, %d Go)" % (
                m.get("films", 0), "s" if m.get("films", 0) > 1 else "", m.get("go", 0), e["plafond"]["films"], e["plafond"]["go"])
            if rep:
                s += " ; reporté%s à la nuit prochaine : %s" % ("s" if len(rep) > 1 else "", ", ".join(rep[:-1]) + (" et " if len(rep) > 1 else "") + rep[-1])
    return s + fin


if __name__ == "__main__":
    if sys.argv[1:] != ["--etat"]:
        print("usage : plafond_nuit.py --etat", file=sys.stderr)
        sys.exit(2)
    e = etat_nuit()
    print(json.dumps({k: e[k] for k in ("nuit", "films", "saisons", "go", "atteint", "plafond", "par_classe", "par_file", "refus", "automatique", "manuel", "en_ligne_go", "sur_disque_go")},
                     ensure_ascii=False, indent=1))
    print(ligne_bilan() or "rien cette nuit")
