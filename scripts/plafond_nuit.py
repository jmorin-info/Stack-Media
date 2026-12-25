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
        for k in ("go_estime", "reserve", "classes"):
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


def _decider(d, genre, go, classe, r, titre=""):
    t = totaux(d)
    k = "films" if genre == "film" else "saisons"
    if classe == "manuel" and not r["manuel_bloque"]:
        return True, ""
    lim = limites(classe, r)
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
            ok, raison = _decider(d, genre, g, c, r, titre)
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


def etat_nuit(t=None, chemin=None):
    """Résumé d'une nuit (lecture seule) : films, saisons, go, atteint (un refus a eu lieu), refus, par_file."""
    r = reglages()
    d = _lire(chemin or _mode()[0], t)       # tests des files (sans PLAFOND_NUIT_ETAT) : nuit vide, jamais le vrai compteur
    tt = totaux(d)
    tt.update(nuit=d["nuit"], refus=d["refus"], atteint=bool(d["refus"]),
              plafond={"films": r["films"], "saisons": r["saisons"], "go": r["go"]})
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
    if e["atteint"]:
        s += " ; plafond atteint (%d films, %d saisons, %d Go), la suite reprend la nuit prochaine" % (e["plafond"]["films"], e["plafond"]["saisons"], e["plafond"]["go"])
    return s


if __name__ == "__main__":
    if sys.argv[1:] != ["--etat"]:
        print("usage : plafond_nuit.py --etat", file=sys.stderr)
        sys.exit(2)
    e = etat_nuit()
    print(json.dumps({k: e[k] for k in ("nuit", "films", "saisons", "go", "atteint", "plafond", "par_classe", "par_file", "refus")},
                     ensure_ascii=False, indent=1))
    print(ligne_bilan() or "rien cette nuit")
