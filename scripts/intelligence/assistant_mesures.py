#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assistant_mesures.py (ia-autour-20261225, amélioration 2) : compteur par jour de l'assistant de la page, SANS le texte des demandes.

Deux sources, lues seulement :
  - la page : ses lignes « assistant : intention=… source=… redaction=… n=… X s [repli] » (journal du conteneur media-demandes, fichiers
    json de Docker lus directement, rotation comprise) ; ces lignes ne contiennent aucun texte de demande ;
  - le relais du modèle : /var/lib/media-assistant/compteurs.json (appels, réussites, refus par raison, délais dépassés, démarrages à froid,
    durées), tenu par scripts/media-assistant-relais.py.
Le journal de la page ne garde que quelques heures : un passage par heure (media-intelligence-assistant.timer) recopie les lignes nouvelles
dans ETAT/assistant-demandes.jsonl (curseur = horodatage de la dernière ligne lue ; 20 000 lignes au plus, sans texte).

Sortie lue par la page (santé) : config/demandes/data/intelligence/assistant/mesures.json (/data/intelligence/assistant/mesures.json).
Modes : --simuler (calcule et affiche, n'écrit rien) | --appliquer | --retour (met la sortie de côté).
Essais : scripts/tests/assistant-mesures-test.py (hors ligne).
"""
import glob, json, os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import intel_commun as ic

SORTIE_F = os.path.join(ic.SORTIE, "assistant", "mesures.json")
BRUT = os.path.join(ic.ETAT, "assistant-demandes.jsonl")
CURSEUR = os.path.join(ic.ETAT, "assistant-curseur.json")
RELAIS = os.environ.get("ASSISTANT_MESURES_RELAIS", "/var/lib/media-assistant/compteurs.json")
DOCKER = os.environ.get("ASSISTANT_DOCKER_CONTENEURS", "/var/lib/docker/containers")
CONTENEUR = "media-demandes"
JOURS = 30
LIGNE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) assistant : intention=(\S+) source=(\S+)(?: redaction=(\S+))? n=(\d+) ([\d.]+) s( repli)?\s*$")
SOURCES = {"regles": "regles", "règles": "regles", "local": "local", "modèle": "modele", "modele": "modele", "criteres": "criteres"}
CLES_SOURCES = ("regles", "criteres", "local", "modele")     # criteres : moteur de critères sans modèle (ia-autour-20261225, amélioration 3)


def journaux_page():
    """Fichiers json de Docker du conteneur de la page, du plus ancien au plus récent."""
    for cfg in glob.glob(os.path.join(DOCKER, "*", "config.v2.json")):
        try:
            if json.load(open(cfg, encoding="utf-8")).get("Name") == "/" + CONTENEUR:
                d = os.path.dirname(cfg)
                fs = glob.glob(os.path.join(d, "*-json.log*"))
                rang = lambda f: int(f.rsplit(".", 1)[1]) if re.search(r"\.log\.\d+$", f) else 0
                return sorted(fs, key=rang, reverse=True)
        except (OSError, ValueError):
            continue
    return []


def lire_page(depuis):
    """Lignes nouvelles de la page (horodatage > depuis) -> [{quand, intention, source, redaction, n, duree_s, repli}]. Jamais de texte."""
    out = []
    for f in journaux_page():
        try:
            h = open(f, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with h:
            for l in h:
                if "assistant : intention=" not in l:
                    continue
                try:
                    m = LIGNE.match((json.loads(l).get("log") or "").strip())
                except ValueError:
                    continue
                if not m:
                    continue
                q = int(time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")))
                if q <= depuis:
                    continue
                out.append({"quand": q, "intention": m.group(2), "source": SOURCES.get(m.group(3), m.group(3)), "redaction": m.group(4) or "-",
                            "n": int(m.group(5)), "duree_s": float(m.group(6)), "repli": bool(m.group(7))})
    out.sort(key=lambda x: x["quand"])
    return out


def centile(v, p):
    if not v:
        return None
    v = sorted(v)
    k = (len(v) - 1) * p
    i = int(k)
    return round(v[i] + (v[min(i + 1, len(v) - 1)] - v[i]) * (k - i), 2)


def minuit(t):
    l = time.localtime(t)
    return int(time.mktime((l.tm_year, l.tm_mon, l.tm_mday, 0, 0, 0, 0, 0, -1)))


def calculer(demandes, relais, maintenant):
    """Fonction pure : lignes de la page + compteurs du relais -> mesures.json."""
    jours = {}
    for d in demandes:
        jours.setdefault(minuit(d["quand"]), {"demandes": []})["demandes"].append(d)
    rj = {int(k): v for k, v in ((relais or {}).get("jours") or {}).items()}
    for k in rj:
        jours.setdefault(k, {"demandes": []})
    limite = minuit(maintenant) - (JOURS - 1) * 86400
    out = []
    tot = {"demandes": [], "relais": []}
    for k in sorted((k for k in jours if k >= limite), reverse=True):
        ds = jours[k]["demandes"]
        r = rj.get(k) or {}
        par = {s: sum(1 for d in ds if d["source"] == s) for s in CLES_SOURCES}
        n = len(ds)
        jour = {"jour": k, "date": time.strftime("%Y-%m-%d", time.localtime(k)), "demandes": n, "par_source": par,
                "part_pct": {s: (round(100.0 * v / n) if n else 0) for s, v in par.items()},
                "replis": sum(1 for d in ds if d["repli"]), "rien_trouve": sum(1 for d in ds if d["n"] == 0),
                "intentions": dict(sorted(((i, sum(1 for d in ds if d["intention"] == i)) for i in {d["intention"] for d in ds}), key=lambda x: -x[1])),
                "duree_demande_s": {"mediane": centile([d["duree_s"] for d in ds], 0.5), "p95": centile([d["duree_s"] for d in ds], 0.95)},
                "modele": {"appels": r.get("appels", 0), "ok": r.get("ok", 0), "mediane_s": centile(r.get("durees") or [], 0.5),
                           "p95_s": centile(r.get("durees") or [], 0.95), "froids": r.get("froids", 0),
                           "chargement_mediane_s": centile(r.get("charges") or [], 0.5), "refus": r.get("refus") or {},
                           "refus_total": sum((r.get("refus") or {}).values()), "delais_depasses": r.get("delais", 0), "echecs": r.get("echecs", 0),
                           "prechauffages": r.get("chauffes", 0)}}
        out.append(jour)
        if k > minuit(maintenant) - 7 * 86400:
            tot["demandes"] += ds
            tot["relais"].append(r)
    ds, rs = tot["demandes"], tot["relais"]
    n = len(ds)
    sept = {"demandes": n, "part_pct": {s: (round(100.0 * sum(1 for d in ds if d["source"] == s) / n) if n else 0) for s in CLES_SOURCES},
            "duree_demande_s": {"mediane": centile([d["duree_s"] for d in ds], 0.5), "p95": centile([d["duree_s"] for d in ds], 0.95)},
            "modele_appels": sum(r.get("appels", 0) for r in rs), "modele_mediane_s": centile([x for r in rs for x in r.get("durees") or []], 0.5),
            "modele_p95_s": centile([x for r in rs for x in r.get("durees") or []], 0.95), "froids": sum(r.get("froids", 0) for r in rs),
            "refus": sum(sum((r.get("refus") or {}).values()) for r in rs), "delais_depasses": sum(r.get("delais", 0) for r in rs)}
    return {"genere": int(maintenant), "forme": "jours[{jour (epoch minuit), date, demandes, par_source{regles,criteres,local,modele}, part_pct, replis, rien_trouve, "
            "intentions{}, duree_demande_s{mediane,p95}, modele{appels, ok, mediane_s, p95_s, froids, chargement_mediane_s, refus{raison:n}, refus_total, "
            "delais_depasses, echecs, prechauffages}}] (plus récent d'abord, 30 jours) ; sept_jours{…} ; aucune donnée de texte",
            "depuis": min((d["quand"] for d in demandes), default=None), "relais_maj": (relais or {}).get("maj"), "jours": out, "sept_jours": sept}


def main(a):
    mode = a[0] if a else "--simuler"
    if mode not in ("--simuler", "--appliquer", "--retour"):
        print("modes : --simuler | --appliquer | --retour", file=sys.stderr)
        return 2
    if mode == "--retour":
        if os.path.exists(SORTIE_F):
            os.replace(SORTIE_F, SORTIE_F + ".retour-%d" % int(time.time()))
        print("sortie mise de côté (les lignes brutes restent dans %s)" % BRUT)
        return 0
    t = ic.maintenant()
    cur = (ic.lire_json(CURSEUR, {}) or {}).get("quand", 0)
    nouvelles = lire_page(cur)
    anciennes = ic.lire_jsonl(BRUT)
    relais = ic.lire_json(RELAIS, {})
    m = calculer(anciennes + nouvelles, relais, t)
    print("lignes nouvelles de la page : %d (curseur %s) ; lignes gardées : %d ; jours : %d" % (len(nouvelles), cur, len(anciennes), len(m["jours"])))
    for j in m["jours"][:3]:
        print("  %s : %d demandes, règles %d %%, critères %d %%, local %d %%, modèle %d %% ; modèle : %d appels, médiane %s s, p95 %s s, %d à froid, %d refus, %d délais"
              % (j["date"], j["demandes"], j["part_pct"]["regles"], j["part_pct"]["criteres"], j["part_pct"]["local"], j["part_pct"]["modele"], j["modele"]["appels"],
                 j["modele"]["mediane_s"], j["modele"]["p95_s"], j["modele"]["froids"], j["modele"]["refus_total"], j["modele"]["delais_depasses"]))
    if mode == "--simuler":
        print("(simulation : rien écrit)")
        return 0
    if nouvelles:
        ic.ajouter_jsonl(BRUT, nouvelles, garder=20000)
        ic.ecrire_json(CURSEUR, {"quand": nouvelles[-1]["quand"]})
    ic.ecrire_json(SORTIE_F, m)
    print("écrit : %s" % SORTIE_F)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
