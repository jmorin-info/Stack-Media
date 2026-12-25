#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""recherche.py : index de recherche local et réponses toutes prêtes pour l'assistant de la page (intelligence-20261224, partie D-10).

L'assistant de la page (config/demandes/app/assistant.py, lu ici sans y toucher) sait déjà traduire une demande par règles quand le modèle
local est occupé ; il lui manque côté station : la suite d'un titre (saga, épisode suivant), les documentaires par sujet (ARTE compris),
les personnes (« un Nolan »), les synonymes de sujets, et des réponses précalculées selon les goûts et le temps habituel de chaque profil.

Sorties (lues par la page) : config/demandes/data/intelligence/recherche/
  index.json              {maj, forme, entrees{id: {id, type: film|serie|documentaire|arte, titre, orig, annee, duree_min, genres[], saga, ou:
                           mediatheque|arte|ailleurs, enfants: bool, tmdb|arte_id, texte (mots normalisés : titres, résumé, mots-clés, sujets)}},
                           alias{titre_normalisé: [id]}, personnes{nom_normalisé: [id]}, sagas{id_saga_TMDb: [id dans l'ordre de sortie]} (entrée : saga, saga_id),
                           synonymes (config/intelligence/synonymes.json)}
  reponses-<profil>.json  {maj, profil, ce_soir_court[], ce_soir_long[], episodes_prets[], documentaires[], nouveautes[], la_suite{id: carte + phrase}}
                           carte = {id, titre, type, ou, annee, duree_min, tmdb|arte_id, raison}
Code de lecture : scripts/intelligence/recherche_lib.py (stdlib pure, à copier dans la page) : repondre(texte, profil, index, reponses).

usage : recherche.py --simuler | --appliquer | --retour | --demander "texte" [--profil parent]
"""
import collections, json, os, shutil, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import intel_commun as C  # noqa: E402
import recherche_lib as RL  # noqa: E402

DOSSIER = os.path.join(C.SORTIE, "recherche")
SYN = os.path.join(C.RACINE, "config/intelligence/synonymes.json")
ADULTES = {"Horreur", "Thriller", "Crime", "Guerre", "Érotique"}


def _fiches():
    out = {}
    try:
        c = C.sqlite_ro(os.path.join(C.DATA, "gouts.db"))
        for r in c.execute("select cle, json from fiche"):
            try:
                out[r["cle"]] = json.loads(r["json"])
            except ValueError:
                pass
        c.close()
    except Exception:
        pass
    return out


def _enfants(genres, langue, mots, exclus, genre, tmdb, titre):
    if str(tmdb) in (exclus.get(genre) or {}) or any(m in C.norm(titre) for m in exclus.get("motifs") or []):
        return False
    g = set(genres or [])
    if {str(m).lower() for m in mots or []} & {"adult animation", "adult humor", "sitcom", "satire"}:
        return False
    return ("Familial" in g or ("Animation" in g and langue != "ja")) and not (g & ADULTES)


def _sujets(texte, syn):
    """Sujets reconnus dans un texte (pour l'index : « baleine » -> animaux, mer)."""
    n = " " + C.norm(texte) + " "
    return [k for k, v in (syn.get("sujets") or {}).items() if any(" " + C.norm(x) + " " in n for x in v)]


def construire():
    syn = C.lire_json(SYN, {}) or {}
    exclus = C.lire_json(os.path.join(C.DATA, "enfants-exclusions.json"), {}) or {}
    col = (C.lire_json(os.path.join(C.DATA, "collections/collections.json"), {}) or {}).get("films") or {}
    rel = C.lire_json(os.path.join(C.DATA, "biblio-releve.json"), {}) or {}
    fiches = _fiches()
    E, alias, personnes, sagas = {}, collections.defaultdict(list), collections.defaultdict(list), collections.defaultdict(list)

    def ajouter(e, noms, gens):
        texte = " ".join([e["titre"] or "", e.get("orig") or "", " ".join(e.get("genres") or []), e.get("saga") or "", e.get("_resume") or "",
                          " ".join(e.get("_mots") or []), " ".join(gens)])
        e["texte"] = " ".join(sorted(set(C.norm(texte).split() + _sujets(texte, syn))))
        e.pop("_resume", None)
        e.pop("_mots", None)
        E[e["id"]] = e
        for n in noms:
            k = C.norm(n)
            if k and e["id"] not in alias[k]:
                alias[k].append(e["id"])
        for p in gens:
            k = C.norm(p)
            if k and e["id"] not in personnes[k]:
                personnes[k].append(e["id"])
        if e.get("saga_id"):
            sagas[str(e["saga_id"])].append(e["id"])
            for nom in (e.get("saga"), (e.get("saga") or "").replace("Collection", "").replace("- Saga", "").replace("Saga", "")):
                k = C.norm(nom)
                if k and e["id"] not in alias[k] and len(alias[k]) < 1:
                    alias[k].append(e["id"])

    for tm, f in col.items():
        fi = fiches.get("movie:%s" % tm) or {}
        saga = (f.get("s") or {}).get("nom") if isinstance(f.get("s"), dict) else None
        saga_id = (f.get("s") or {}).get("id") if isinstance(f.get("s"), dict) else None
        g = f.get("g") or []
        e = {"id": "film-%s" % tm, "type": "documentaire" if "Documentaire" in g else "film", "titre": f.get("t"), "orig": f.get("to"),
             "annee": f.get("a"), "duree_min": f.get("d"), "genres": g, "saga": saga, "saga_id": saga_id, "ou": "mediatheque", "tmdb": int(tm) if tm.isdigit() else tm,
             "enfants": _enfants(g, f.get("l"), fi.get("mots"), exclus, "movie", tm, f.get("t")), "_resume": fi.get("resume") or "", "_mots": fi.get("mots") or []}
        ajouter(e, [f.get("t"), f.get("to")], (f.get("r") or [])[:2] + (f.get("ac") or [])[:5])
    for s in rel.get("series") or []:
        tm = str(s.get("tmdb") or "")
        fi = fiches.get("tv:%s" % tm) or {}
        g = s.get("genres") or fi.get("genres") or []
        e = {"id": "serie-%s" % tm, "type": "serie", "titre": s.get("titre"), "orig": fi.get("titre_orig"), "annee": fi.get("annee"), "duree_min": None,
             "genres": g, "saga": None, "ou": "mediatheque", "tmdb": int(tm) if tm.isdigit() else tm,
             "enfants": _enfants(g, fi.get("langue"), fi.get("mots"), exclus, "tv", tm, s.get("titre")), "_resume": fi.get("resume") or "", "_mots": fi.get("mots") or []}
        ajouter(e, [s.get("titre"), fi.get("titre_orig")], (fi.get("acteurs") or [])[:5] if isinstance(fi.get("acteurs"), list) else [])
    possedees = {e["saga_id"] for e in E.values() if e.get("saga_id")}
    for cle, fi in fiches.items():                     # films hors médiathèque d'une saga possédée (pour « la suite de … »)
        if not cle.startswith("movie:"):
            continue
        tm = cle.split(":")[1]
        sg = (fi.get("saga") or {}).get("nom") if isinstance(fi.get("saga"), dict) else None
        sid = (fi.get("saga") or {}).get("id") if isinstance(fi.get("saga"), dict) else None
        if "film-%s" % tm in E or not sid or sid not in possedees:
            continue
        e = {"id": "film-%s" % tm, "type": "film", "titre": fi.get("titre"), "orig": fi.get("titre_orig"), "annee": fi.get("annee"),
             "duree_min": fi.get("duree"), "genres": fi.get("genres") or [], "saga": sg, "saga_id": sid, "ou": "ailleurs", "tmdb": int(tm) if tm.isdigit() else tm,
             "enfants": _enfants(fi.get("genres"), fi.get("langue"), fi.get("mots"), exclus, "movie", tm, fi.get("titre")), "sortie": fi.get("sortie"),
             "_resume": fi.get("resume") or "", "_mots": fi.get("mots") or []}
        ajouter(e, [fi.get("titre"), fi.get("titre_orig")], [])
    arte = (C.lire_json(os.path.join(C.DATA, "arte/catalogue.json"), {}) or {}).get("programmes") or {}
    telecharges = {x.get("id") for x in (C.lire_json(os.path.join(C.DATA, "arte/telechargements.json"), {}) or {}).get("bibliotheque") or []}
    for i, p in arte.items():
        e = {"id": "arte-%s" % i, "type": "arte", "titre": p.get("titre"), "orig": p.get("sous_titre"), "annee": None, "duree_min": round((p.get("duree_s") or 0) / 60),
             "genres": ["Documentaire"], "saga": None, "ou": "mediatheque" if i in telecharges else "arte", "arte_id": i, "theme": p.get("theme"),
             "fin_droits": p.get("fin"), "enfants": False, "_resume": " ".join(filter(None, [p.get("resume"), p.get("accroche")])), "_mots": p.get("themes") or []}
        ajouter(e, [p.get("titre")], [])
    for k in list(sagas):
        sagas[k] = sorted(set(sagas[k]), key=lambda i: (E[i].get("annee") or 9999, E[i]["titre"] or ""))
    return {"maj": int(C.maintenant()), "forme": __doc__.split("Sorties")[1].split("Code de lecture")[0].strip(),
            "entrees": E, "alias": dict(alias), "personnes": {k: v for k, v in personnes.items() if len(k) > 3}, "sagas": dict(sagas), "synonymes": syn}


def reponses(index, profil):
    t = int(C.maintenant())
    enfant = profil == "enfants"
    sc = C.lire_json(os.path.join(C.SORTIE, "usage/scores-%s.json" % profil), {}) or {}
    su = C.lire_json(os.path.join(C.SORTIE, "anticiper/suite.json"), {}) or {}
    so = C.lire_json(os.path.join(C.SORTIE, "anticiper/sorties.json"), {}) or {}
    hab = ((C.lire_json(os.path.join(C.SORTIE, "usage/habitudes.json"), {}) or {}).get("profils") or {}).get(profil) or {}
    E = index["entrees"]

    def carte(i, raison, **x):
        e = E.get(i)
        if not e or (enfant and not e.get("enfants")):
            return None
        return RL._carte(e, raison, **x)

    biblio = [x for x in sc.get("bibliotheque") or []]
    if not biblio:                                       # profil sans signaux : par note TMDb, et seulement des titres adaptés pour Enfants
        col = (C.lire_json(os.path.join(C.DATA, "collections/collections.json"), {}) or {}).get("films") or {}
        biblio = sorted(({"cle": "film-%s" % tm, "titre": f.get("t"), "score": int((f.get("note") or 0) * 10), "raison": "Bien noté (%s/10)." % f.get("note"),
                          "duree_min": f.get("d")} for tm, f in col.items() if f.get("note")), key=lambda x: -x["score"])
    court_max = 100
    long_min = 130
    R = {"maj": t, "profil": profil, "habitude": hab.get("conseil"), "ce_soir_court": [], "ce_soir_long": [], "episodes_prets": [], "documentaires": [],
         "nouveautes": [], "la_suite": {}}
    for x in biblio:
        d = x.get("duree_min") or (E.get(x["cle"]) or {}).get("duree_min") or 0
        if d and d <= court_max and len(R["ce_soir_court"]) < 10:
            c = carte(x["cle"], "%s (%d min)" % (x.get("raison") or "", d), score=x.get("score"))
            if c:
                R["ce_soir_court"].append(c)
        elif d >= long_min and len(R["ce_soir_long"]) < 10:
            c = carte(x["cle"], "%s (%d min)" % (x.get("raison") or "", d), score=x.get("score"))
            if c:
                R["ce_soir_long"].append(c)
    for s in su.get("series") or []:
        if s.get("profil") != profil:
            continue
        i = s["cle"]
        sv = s.get("suivant") or {}
        if sv.get("pret"):
            c = carte(i, "épisode suivant prêt : %s" % sv["episode"], episode=sv["episode"])
            if c:
                R["episodes_prets"].append(c)
        phrase = ("Prochain épisode de %s : %s, prêt." % (s["titre"], sv["episode"]) if sv.get("pret") else
                  "Prochain épisode de %s : %s (%s)." % (s["titre"], sv["episode"], C.et(sv.get("manques") or [])) if sv.get("episode") else
                  "%s : %s." % (s["titre"], s.get("saison_suivante") or "rien de plus pour l'instant"))
        c = carte(i, phrase, episode=sv.get("episode"), pret=bool(sv.get("pret")))
        if c:
            R["la_suite"][i] = dict(c, phrase=phrase)
    for nom, ids in index["sagas"].items():           # chaque film d'une saga -> le suivant (ordre de sortie)
        for a, b in zip(ids, ids[1:]):
            eb = E.get(b) or {}
            phrase = "Après « %s » : « %s » (%s)%s." % (E[a]["titre"], eb.get("titre"), eb.get("annee") or "?",
                                                       ", dans ta médiathèque" if eb.get("ou") == "mediatheque" else ", pas dans ta médiathèque")
            c = carte(b, "suite de « %s »" % E[a]["titre"])
            if c and a not in R["la_suite"]:
                R["la_suite"][a] = dict(c, phrase=phrase)
    for x in sc.get("arte") or []:
        if len(R["documentaires"]) >= 10:
            break
        c = carte("arte-%s" % x.get("id"), x.get("raison"), rayon=x.get("rayon"))
        if c:
            R["documentaires"].append(c)
    for x in so.get("titres") or []:
        if (x.get("disponibilite") or {}).get("etat") == "trouvee" and len(R["nouveautes"]) < 10 and not enfant:
            R["nouveautes"].append({"id": "film-%s" % x["tmdb"], "titre": x["titre"], "type": "film", "ou": "ailleurs", "tmdb": x["tmdb"],
                                    "raison": "%s ; %s" % (x["raison"], x["disponibilite"]["texte"])})
    return R


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour", "--demander"):
        print("usage : recherche.py --simuler | --appliquer | --retour | --demander \"texte\" [--profil parent]", file=sys.stderr)
        return 2
    if a[0] == "--retour":
        if os.path.isdir(DOSSIER):
            dest = "/var/lib/autre-service/sauvegardes/intelligence-20261224/retour/recherche-%s" % time.strftime("%Y%m%d-%H%M%S")
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(DOSSIER, dest)
            print("mis de côté dans", dest)
        return 0
    if a[0] == "--demander":
        profil = a[a.index("--profil") + 1] if "--profil" in a else "parent"
        texte = " ".join(x for x in a[1:a.index("--profil")] if x) if "--profil" in a else " ".join(a[1:])
        idx = C.lire_json(os.path.join(DOSSIER, "index.json"), None) or construire()
        rep = C.lire_json(os.path.join(DOSSIER, "reponses-%s.json" % profil), None) or reponses(idx, profil)
        r = RL.repondre(texte, profil, idx, rep)
        print("compris :", r["comprise"])
        print(r["phrase"] or "(pas de phrase)")
        for x in r["items"]:
            print("  -", x.get("titre"), "|", x.get("ou"), "|", x.get("raison"))
        return 0
    idx = construire()
    reps = {p["id"]: reponses(idx, p["id"]) for p in C.profils()}
    taille = len(json.dumps(idx, ensure_ascii=False)) / 1e6
    print("index : %d entrées (%s), %d alias, %d personnes, %d sagas ; %.1f Mo" % (
        len(idx["entrees"]), dict(collections.Counter(e["type"] for e in idx["entrees"].values())), len(idx["alias"]), len(idx["personnes"]), len(idx["sagas"]), taille))
    for p, r in reps.items():
        print("réponses %s : court %d, long %d, épisodes prêts %d, documentaires %d, nouveautés %d, suites %d" % (
            p, len(r["ce_soir_court"]), len(r["ce_soir_long"]), len(r["episodes_prets"]), len(r["documentaires"]), len(r["nouveautes"]), len(r["la_suite"])))
    if a[0] == "--appliquer":
        C.ecrire_json(os.path.join(DOSSIER, "index.json"), idx, indent=None)
        for p, r in reps.items():
            C.ecrire_json(os.path.join(DOSSIER, "reponses-%s.json" % p), r, indent=None)
        print("écrit :", DOSSIER)
    else:
        print("(simulation : rien écrit)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
