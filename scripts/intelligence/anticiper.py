#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""anticiper.py : la station anticipe (intelligence-20261224, partie A). LECTURE SEULE de la pile ; n'agit sur aucun fichier, ne cherche
rien chez les indexeurs, ne demande rien. Ce qui serait à préparer est rendu en PROPOSITION (liste simulée), à valider par jmorin.

  A-1  suite.json      la suite de ce qu'on regarde : pour chaque série en cours (par profil), l'épisode suivant est-il prêt ?
                        (fichier présent, lien AllDebrid vivant d'après la veille des liens, langue de la maison, sous-titres français présents
                        et non signalés décalés) ; fin de saison proche -> saison suivante présente ou annoncée ; film d'une saga vu ->
                        film suivant de la saga possédé ou à préparer.
  A-2  sorties.json    sorties qui le concernent (suites de sagas possédées, mêmes réalisateurs que ses films aimés) d'après les fiches
                        déjà sur la station ; la DISPONIBILITÉ vient de ce qui a été réellement trouvé chez les indexeurs (dispo.db,
                        relevé des versions réelles), jamais de la seule date de sortie.
  A-3  espace.json     projection chiffrée des deux disques sur 60 jours (rythme mesuré de la corbeille, purges à 14 jours depuis le 25/12, plafond de nuit,
                        files en cours) et dates où chaque seuil de l'échelle serait franchi.
       priorite.json   ce qui « sera regardé bientôt » et porte un défaut (son, langue, sous-titres décalés, fichier incomplet, lien) :
                        un ORDRE proposé aux files existantes, sans changer leurs règles (elles ne le lisent pas encore : proposition).

Sources (lecture seule) : data/biblio-releve.json (historique Kodi relevé), data/visionnage/journal-*.jsonl, data/reperes.db (fichiers),
data/pistes-audio.json, data/integrite/rapport.json, data/liens/etat.json, data/ma-liste.json, data/collections/collections.json,
data/gouts.db (fiches TMDb en cache), data/dispo.db, config/qualite/* (files), data/profils/regles.json, config/seuils-espace.json,
config/plafond-nuit.json, /srv/media/library/.corbeille (tailles et dates seulement), statvfs des deux disques.
Jamais : aucun dossier privé du Trident (seuls les dossiers des fichiers vidéo déjà connus sont listés, pour les sous-titres).

usage : anticiper.py --simuler | --appliquer | --retour
"""
import collections, datetime, json, os, re, shutil, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import intel_commun as C  # noqa: E402

DOSSIER = os.path.join(C.SORTIE, "anticiper")
Q = os.path.join(C.RACINE, "config/qualite")
LIB = os.environ.get("INTEL_POOL", "/srv/media/library")
TRIDENT = os.environ.get("INTEL_TRIDENT", "/srv/media/trident")
JOURS_EN_COURS = 45
SOUS_TITRES = re.compile(r"\.(fr|fre|fra|french|vf|vff|vfq)(\.(forced|sdh|hi|ia))*\.(srt|ass|ssa|sub|vtt)$", re.I)


def _pistes():
    p = C.lire_json(os.path.join(C.DATA, "pistes-audio.json"), {}) or {}
    return {os.path.basename(k): v for k, v in p.items()}


def _integrite():
    i = C.lire_json(os.path.join(C.DATA, "integrite/rapport.json"), {}) or {}
    par_fichier, par_tmdb = collections.defaultdict(list), collections.defaultdict(list)
    for p in i.get("problemes") or []:
        if p.get("fichier"):
            par_fichier[p["fichier"]].append(p)
        if p.get("tmdb"):
            par_tmdb[("movie" if p.get("type") == "movie" else "tv", int(p["tmdb"]))].append(p)
    return par_fichier, par_tmdb


def _reperes():
    films, eps = {}, collections.defaultdict(dict)
    try:
        c = C.sqlite_ro(os.path.join(C.DATA, "reperes.db"))
        for r in c.execute("select chemin, genre, serie, titre, tmdb, saison, episode, radarr, sonarr_serie, duree from r"):
            if r["genre"] == "film" and r["tmdb"]:
                films[int(r["tmdb"])] = dict(r)
            elif r["genre"] == "ep" and r["tmdb"] and r["saison"] is not None:
                eps[int(r["tmdb"])][(int(r["saison"]), int(r["episode"] or 0))] = dict(r)
        c.close()
    except Exception:
        pass
    return films, eps


def _fiches(prefixe):
    out = {}
    try:
        c = C.sqlite_ro(os.path.join(C.DATA, "gouts.db"))
        for r in c.execute("select cle, json from fiche where cle like ?", (prefixe + ":%",)):
            try:
                out[int(r["cle"].split(":")[1])] = json.loads(r["json"])
            except (ValueError, IndexError):
                pass
        c.close()
    except Exception:
        pass
    return out


def _dispo():
    out = {}
    try:
        c = C.sqlite_ro(os.path.join(C.DATA, "dispo.db"))
        for r in c.execute("select cle, maj, ok, json from verif"):
            try:
                out[r["cle"]] = dict(json.loads(r["json"] or "{}"), maj=r["maj"], ok=r["ok"])
            except ValueError:
                pass
        c.close()
    except Exception:
        pass
    return out


def disponibilite(genre, tmdb, D, VR):
    """Ce qui a été RÉELLEMENT trouvé chez les indexeurs ; jamais la date de sortie seule."""
    v = (VR.get("films") or {}).get(str(tmdb)) if genre == "movie" else None
    if v:
        m = v.get("meilleure") or {}
        if not m.get("texte"):
            return {"etat": "absente", "texte": "relevé réel du %s : aucune version chez les indexeurs" % str(v.get("releve"))[:10], "source": "versions-reelles"}
        return {"etat": "trouvee", "texte": "relevé réel du %s : %s" % (str(v.get("releve"))[:10], m.get("texte")), "source": "versions-reelles"}
    d = D.get("%s:%s" % (genre, tmdb))
    if d:
        if d.get("ok"):
            return {"etat": "trouvee", "texte": "trouvée chez %s le %s (%s)" % (d.get("indexeur") or "un indexeur", C.jour_fr(d["maj"]), d.get("release") or ""),
                    "source": "dispo.db"}
        return {"etat": "absente", "texte": "pas encore chez les indexeurs (vérifié le %s)" % C.jour_fr(d["maj"]), "source": "dispo.db"}
    return {"etat": "non_verifiee", "texte": "non vérifiée chez les indexeurs : la date de sortie seule ne promet rien", "source": None}


def profil_de(genre, tmdb, regles):
    for r in regles:
        if r.get("genre") == genre and str(r.get("tmdb")) == str(tmdb):
            return r.get("vers") or "parent"
    return "parent"


# ------------------------------------------------------------------------------------------------ A-1 la suite
def _sous_titres_dossier(chemin, cache):
    d = os.path.dirname(chemin or "")
    if not d or not (d.startswith(LIB) or d.startswith(os.path.join(TRIDENT, "Séries")) or d.startswith(os.path.join(TRIDENT, "Films"))):
        return None
    if d not in cache:
        try:
            cache[d] = os.listdir(d)
        except OSError:
            cache[d] = None
    return cache[d]


def etat_episode(r, serie_titre, pistes, integ, liens, cache, profil_enfant):
    """-> (pret: bool, manques: [texte], details)"""
    manques, det = [], {}
    ch = r.get("chemin") or ""
    base = os.path.basename(ch)
    if not ch or not os.path.lexists(ch):
        manques.append("fichier absent")
        return False, manques, det
    p = pistes.get(base) or {}
    regle = p.get("regle")
    det["regle"] = regle
    langues = p.get("langues") or [x[1] for x in p.get("pistes") or []]
    if profil_enfant:
        if langues and "fre" not in langues:
            manques.append("pas de VF pour le profil Enfants")
    elif p.get("vo") and langues and p["vo"] not in langues:
        manques.append("VO (%s) absente" % p["vo"])
    if regle in ("vo-stfr", "anime", "vostfr", "animé") and not profil_enfant:
        noms = _sous_titres_dossier(ch, cache)
        souche = os.path.splitext(base)[0]
        if noms is not None and not any(n.startswith(souche) and SOUS_TITRES.search(n) for n in noms):
            if "MULTi" not in base and "VOSTFR" not in base:
                manques.append("sous-titres français absents (fichier externe)")
                det["st_incertain"] = True    # ils peuvent être intégrés au fichier : non lu ici
    for pb in integ.get(base, []):
        if pb.get("cat") in ("desynchro", "sous-titres", "audio", "duree", "tronque", "illisible"):
            manques.append(pb.get("cat_txt") or pb.get("texte"))
    if os.path.islink(ch):
        cible = os.path.realpath(ch)
        if "/debrid/" in cible:
            det["lien"] = True
            mort = [x for x in liens.values() if x.get("type") == "saison" and C.norm(x.get("titre", "")).startswith(C.norm(serie_titre)[:20])
                    and x.get("saison") == r.get("saison") and x.get("etat") in ("a-renouveler", "introuvable")]
            if mort:
                manques.append("lien AllDebrid %s" % mort[0]["etat"])
    return not manques, manques, det


def suite(ctx):
    t = C.maintenant()
    rel, eps, pistes, (integ, _), liens = ctx["releve"], ctx["eps"], ctx["pistes"], ctx["integrite"], ctx["liens"]
    regles, fiches_tv = ctx["regles"], ctx["fiches_tv"]
    profils = {p["id"]: p for p in C.profils()}
    vus_par_serie = collections.defaultdict(set)
    der_par_serie = {}
    for e in rel.get("episodes") or []:
        if e.get("vu"):
            vus_par_serie[e["s"]].add((e.get("se"), e.get("ep")))
    for x in ctx["journal"]:
        if x.get("type") == "episode" and x.get("termine") and x.get("tmdb_serie"):
            vus_par_serie[("tmdb", x["tmdb_serie"])].add((x.get("s"), x.get("e")))
            der_par_serie[x["tmdb_serie"]] = max(der_par_serie.get(x["tmdb_serie"], 0), x.get("fin") or x.get("debut") or 0)
    cache, series = {}, []
    for s in rel.get("series") or []:
        tm = int(s["tmdb"]) if str(s.get("tmdb") or "").isdigit() else None
        der = max(C.epoch(s.get("der")) or 0, der_par_serie.get(tm, 0))
        vus = vus_par_serie.get(s["id"], set()) | vus_par_serie.get(("tmdb", tm), set())
        if not tm or not vus or not der or t - der > JOURS_EN_COURS * 86400:
            continue
        if s.get("total") and s.get("vus", 0) >= s["total"] and len(vus) >= s["total"]:
            continue
        dispo_eps = eps.get(tm, {})
        dernier = max(v for v in vus if v[0] is not None)
        suivants = sorted(k for k in dispo_eps if k > dernier and k[0] > 0)
        pid = profil_de("tv", tm, regles)
        enfant = bool((profils.get(pid) or {}).get("enfant"))
        item = {"cle": "serie-%d" % tm, "tmdb": tm, "titre": s.get("titre"), "profil": pid, "dernier_vu": "S%02dE%02d" % dernier,
                "dernier_vu_le": C.jour_fr(der), "vus": len(vus), "total": s.get("total")}
        if suivants:
            k = suivants[0]
            r = dispo_eps[k]
            pret, manques, det = etat_episode(r, s.get("titre") or "", pistes, integ, liens, cache, enfant)
            item["suivant"] = {"episode": "S%02dE%02d" % k, "pret": pret, "manques": manques, "lien": bool(det.get("lien")), "regle": det.get("regle")}
            fin_saison = not any(x[0] == k[0] and x[1] > k[1] for x in dispo_eps)
            if fin_saison:
                prochaine = sorted(x for x in dispo_eps if x[0] == k[0] + 1)
                f = fiches_tv.get(tm) or {}
                annonce = [e for e in (f.get("episodes") or []) if isinstance(e, list) and len(e) == 3 and e[1] == k[0] + 1]
                item["saison_suivante"] = ("présente (%d épisodes)" % len(prochaine)) if prochaine else (
                    "annoncée : S%02dE%02d le %s" % (annonce[0][1], annonce[0][2], annonce[0][0]) if annonce else "pas dans la médiathèque, pas annoncée (fiche en cache)")
            if not pret:
                item["proposition"] = "préparer %s de %s : %s (par la voie existante : %s)" % (
                    item["suivant"]["episode"], s.get("titre"), C.et(manques),
                    "file de synchronisation des sous-titres" if any("sous-titre" in m or "décal" in m.lower() for m in manques)
                    else "veille des liens" if any("lien" in m for m in manques) else "ticket « meilleure qualité » de la fiche")
        else:
            f = fiches_tv.get(tm) or {}
            a_venir = [e for e in (f.get("episodes") or []) if isinstance(e, list) and len(e) == 3 and (e[1], e[2]) > dernier]
            aujourd = datetime.date.fromtimestamp(t).isoformat()
            sortis = [e for e in a_venir if str(e[0]) <= aujourd]
            item["suivant"] = {"episode": None, "pret": False, "manques": ["aucun épisode suivant dans la médiathèque"]}
            if sortis:
                item["saison_suivante"] = "S%02dE%02d diffusé le %s mais absent de la médiathèque" % (sortis[0][1], sortis[0][2], sortis[0][0])
                item["proposition"] = "préparer %s S%02dE%02d (déjà diffusé) par la voie existante : surveillance Sonarr ou ticket « meilleure qualité » de la fiche" % (
                    s.get("titre"), sortis[0][1], sortis[0][2])
            else:
                item["saison_suivante"] = ("prochain épisode annoncé : S%02dE%02d le %s" % (a_venir[0][1], a_venir[0][2], a_venir[0][0])) if a_venir else "rien d'annoncé (fiche en cache)"
            if not a_venir:
                item["proposition"] = "vérifier que %s est bien surveillée dans Sonarr (rien d'annoncé, rien en médiathèque après %s)" % (s.get("titre"), item["dernier_vu"])
        series.append(item)
    series.sort(key=lambda x: (x["suivant"]["pret"], x["titre"] or ""))
    return series


def sagas_suite(ctx):
    """Films d'une saga vus dans les 120 derniers jours : le suivant (par date de sortie) est-il possédé ?"""
    t = C.maintenant()
    col = ctx["collections"].get("films") or {}
    fiches = ctx["fiches_film"]
    vus = {}
    for f in ctx["releve"].get("films") or []:
        if f.get("der") and t - (C.epoch(f["der"]) or 0) < 120 * 86400 and str(f.get("tmdb", "")).isdigit():     # lancé (vu ou entamé)
            vus[int(f["tmdb"])] = f["der"]
    for x in ctx["journal"]:
        if x.get("type") == "movie" and x.get("tmdb") and x.get("termine"):
            vus[int(x["tmdb"])] = C.date_iso(x["debut"])[:10]
    membres = collections.defaultdict(dict)
    for tm, f in fiches.items():
        s = f.get("saga")
        if isinstance(s, dict) and s.get("id"):
            membres[s["id"]][tm] = {"titre": f.get("titre"), "sortie": f.get("sortie") or "", "possede": str(tm) in col}
    for tm, f in col.items():
        s = f.get("s")
        if isinstance(s, dict) and s.get("id"):
            membres[s["id"]].setdefault(int(tm), {"titre": f.get("t"), "sortie": f.get("sortie") or "", "possede": True})
            membres[s["id"]][int(tm)]["possede"] = True
    out = []
    for tm, der in vus.items():
        f = col.get(str(tm)) or fiches.get(tm) or {}
        s = f.get("s") or f.get("saga")
        if not isinstance(s, dict) or not s.get("id"):
            continue
        m = membres.get(s["id"], {})
        sortie = (m.get(tm) or {}).get("sortie") or f.get("sortie") or ""
        apres = sorted(((v["sortie"], k, v) for k, v in m.items() if k != tm and v["sortie"] and v["sortie"] > sortie), key=lambda x: x[0])
        if not apres:
            continue
        so, k, v = apres[0]
        item = {"saga": s.get("nom"), "vu": f.get("t") or f.get("titre"), "vu_le": der, "suivant": v["titre"], "tmdb": k, "sortie": so,
                "possede": v["possede"]}
        if not v["possede"]:
            item["disponibilite"] = disponibilite("movie", k, ctx["dispo"], ctx["vr"])
            item["proposition"] = "demander « %s » (%s) : %s" % (v["titre"], so[:4], item["disponibilite"]["texte"])
        out.append(item)
    return out


# ------------------------------------------------------------------------------------------------ A-2 sorties
def sorties(ctx):
    t = C.maintenant()
    aujourd = datetime.date.fromtimestamp(t).isoformat()
    fin = datetime.date.fromtimestamp(t + 180 * 86400).isoformat()
    debut = datetime.date.fromtimestamp(t - 60 * 86400).isoformat()
    col = ctx["collections"].get("films") or {}
    fiches = ctx["fiches_film"]
    notes = ctx["notes"]
    aimes = set()
    for f in ctx["releve"].get("films") or []:
        if (f.get("vu") or f.get("der")) and str(f.get("tmdb", "")).isdigit():
            aimes.add(int(f["tmdb"]))
    aimes |= {n["tmdb"] for n in notes if n["genre"] in ("movie", "film") and (n["etoiles"] or 0) >= 4}
    deteste = {n["tmdb"] for n in notes if (n["etoiles"] or 0) <= 1}
    realisateurs = collections.Counter()
    for tm in aimes:
        f = col.get(str(tm)) or fiches.get(tm) or {}
        for r in (f.get("r") or f.get("realisateurs") or [])[:2]:
            realisateurs[r] += 1
    sagas_possedees = {}
    for tm, f in col.items():
        s = f.get("s")
        if isinstance(s, dict) and s.get("id"):
            sagas_possedees.setdefault(s["id"], {"nom": s.get("nom"), "possedes": []})["possedes"].append(f.get("t"))
    out = []
    for tm, f in fiches.items():
        if str(tm) in col or tm in deteste or f.get("adulte"):
            continue
        so = f.get("sortie") or ""
        s = f.get("saga")
        raisons = []
        if isinstance(s, dict) and s.get("id") in sagas_possedees:
            raisons.append("suite de la saga « %s » (tu as %s)" % (sagas_possedees[s["id"]]["nom"], C.et(sagas_possedees[s["id"]]["possedes"], 2)))
        rs = [r for r in (f.get("realisateurs") or []) if realisateurs.get(r)]
        if rs:
            raisons.append("réalisé par %s, comme des films que tu as vus" % rs[0])
        if not raisons:
            continue
        a_venir = aujourd <= so <= fin
        recent = debut <= so < aujourd
        manque_saga = so and so < aujourd and isinstance(s, dict) and s.get("id") in sagas_possedees
        if not (a_venir or recent or manque_saga):
            continue
        d = disponibilite("movie", tm, ctx["dispo"], ctx["vr"])
        out.append({"tmdb": tm, "titre": f.get("titre"), "sortie": so, "type": "a_venir" if a_venir else ("saga_incomplete" if manque_saga and not recent else "sortie_recente"),
                    "raison": raisons[0], "disponibilite": d})
    ordre = {"trouvee": 0, "absente": 1, "non_verifiee": 2}
    out.sort(key=lambda x: (x["type"] != "sortie_recente", ordre[x["disponibilite"]["etat"]], x["sortie"]))
    return out


# ------------------------------------------------------------------------------------------------ A-3 espace
def _libre(chemin):
    try:
        st = os.statvfs(chemin)
        return st.f_bavail * st.f_frsize / 1e9, st.f_blocks * st.f_frsize / 1e9
    except OSError:
        return None, None


def corbeille(t):
    """Tailles et dates d'arrivée (mtime) de la corbeille Radarr/Sonarr du WD : métadonnées seulement."""
    racine = os.path.join(LIB, ".corbeille")
    par_jour = collections.Counter()
    total = n = 0
    for d, _, fs in os.walk(racine):
        for f in fs:
            try:
                st = os.lstat(os.path.join(d, f))
            except OSError:
                continue
            if not os.path.isfile(os.path.join(d, f)) or os.path.islink(os.path.join(d, f)):
                continue
            jour = datetime.date.fromtimestamp(st.st_mtime).isoformat()
            par_jour[jour] += st.st_size / 1e9
            total += st.st_size / 1e9
            n += 1
    return {"go": round(total, 1), "fichiers": n, "par_jour": {k: round(v, 1) for k, v in sorted(par_jour.items())}}


def taille_fichier(ch):
    try:
        return os.stat(ch).st_size / 1e9 if ch and not os.path.islink(ch) else 0.0
    except OSError:
        return 0.0


def espace(ctx):
    t = C.maintenant()
    seuils = (C.lire_json(os.path.join(C.RACINE, "config/seuils-espace.json"), {}) or {})
    sp = seuils.get("pool") or {}
    st = seuils.get("trident") or {}
    plaf = C.lire_json(os.path.join(C.RACINE, "config/plafond-nuit.json"), {}) or {}
    wd_libre, wd_taille = _libre(LIB)
    tr_libre, tr_taille = _libre(TRIDENT)
    jours_corb = 14          # environnement-20261225 : recycleBinCleanupDays de Radarr et Sonarr 30 -> 14 (accord jmorin du 25/12)
    cb = corbeille(t)
    nuits = sorted(cb["par_jour"].items())[-7:]
    rythme = sorted(v for _, v in nuits) or [0]
    median = rythme[len(rythme) // 2]
    films_rad = ctx["films_reperes"]
    files = {}
    fr = C.lire_json(os.path.join(Q, "file-remux.json"), {}) or {}
    att = [x for x in fr.get("films") or [] if x.get("etat") in ("attente", "langue-nuit")]
    par_radarr = {int(v["radarr"]): v for v in films_rad.values() if v.get("radarr")}
    go_tr = sum(taille_fichier((par_radarr.get(int(x["id"])) or {}).get("chemin")) for x in att if x.get("id"))
    files["file-remux"] = {"titres": len(att), "go_anciens": round(go_tr, 1)}
    sa = C.lire_json(os.path.join(Q, "file-son-animation.json"), {}) or {}
    att = [x for x in sa.get("films") or [] if x.get("groupe") == "a-chercher"]
    files["son-animation"] = {"titres": len(att), "go_anciens": round(sum(float(x.get("taille_go") or 0) for x in att), 1)}
    rl = C.lire_json(os.path.join(Q, "remplacements-langue/plan.json"), {}) or {}
    n_rl = len(rl.get("titres") or rl.get("plan") or []) if isinstance(rl, dict) else len(rl)
    files["remplacements-langue"] = {"titres": n_rl, "go_anciens": None}
    total_files = sum(v["go_anciens"] or 0 for v in files.values())
    # projection : entrées = rythme médian des 7 dernières nuits, borné par le plafond de nuit (Go), tant qu'il reste des files ;
    # sorties = purges à jours_corb jours (dates connues pour ce qui est déjà là ; pour le reste, jours_corb jours après l'entrée).
    entree = min(median, float(plaf.get("go") or 400)) if total_files > 0 else 0.0
    purge = collections.Counter()
    for j, go in cb["par_jour"].items():
        purge[(datetime.date.fromisoformat(j) + datetime.timedelta(days=jours_corb)).isoformat()] += go
    wd = wd_libre or 0.0
    tr = tr_libre or 0.0
    reste = total_files
    proj, arrets = [], {k: None for k in ("arret_facultatif_go", "arret_remplacements_go", "garde_office_go", "arret_essentiel_go")}
    alerte_go = (sp.get("alerte_libre_pct") or 16) / 100.0 * (wd_taille or 6000)
    date_alerte = None
    for d in range(0, 61):
        jour = datetime.date.fromtimestamp(t) + datetime.timedelta(days=d)
        if d:
            e = min(entree, reste)
            if wd - e < float(sp.get("arret_facultatif_go") or 800):
                e = 0.0                         # la garde arrête les montées (on ne projette que les corrections pour rester prudent : 0)
            reste -= e
            wd += purge.get(jour.isoformat(), 0.0) - e
            tr += e                              # les anciens fichiers quittent le Trident (estimation : ils y étaient)
            purge[(jour + datetime.timedelta(days=jours_corb)).isoformat()] += e
        for k in arrets:
            if arrets[k] is None and wd < float(sp.get(k) or 0):
                arrets[k] = jour.isoformat()
        if date_alerte is None and wd < alerte_go:
            date_alerte = jour.isoformat()
        if d % 5 == 0:
            proj.append({"date": jour.isoformat(), "wd_libre_go": round(wd), "trident_libre_go": round(tr)})
    franchis = {k: v for k, v in arrets.items() if v}
    if franchis:
        k, v = sorted(franchis.items(), key=lambda kv: kv[1])[0]
        ligne = "Place : au rythme actuel (%.0f Go par nuit vers la corbeille du WD), le seuil « %s » serait franchi vers le %s." % (
            entree, k.replace("_go", "").replace("_", " "), datetime.date.fromisoformat(v).strftime("%d/%m"))
    else:
        ligne = None
    return {"maj": int(t), "disques": {"wd": {"libre_go": round(wd_libre or 0), "taille_go": round(wd_taille or 0), "alerte_go": round(alerte_go),
                                                "seuils": {k: sp.get(k) for k in arrets}},
                                         "trident": {"libre_go": round(tr_libre or 0), "taille_go": round(tr_taille or 0), "alerte_go": st.get("alerte_go"), "arret_go": st.get("arret_go")}},
            "corbeille": {"go": cb["go"], "fichiers": cb["fichiers"], "jours": jours_corb, "arrivees_7_nuits": dict(nuits)},
            "rythme_go_nuit": round(entree, 1), "files": files, "go_en_file_sur_trident": round(total_files, 1),
            "projection": proj, "seuils_franchis": franchis, "alerte_wd": date_alerte, "ligne_bilan": ligne,
            "hypotheses": "entrées = médiane des 7 dernières nuits de la corbeille, bornée par le plafond de nuit (Go) et par ce qui reste dans les files ; "
                          "purges %d jours après l'arrivée ; les montées s'arrêtent sous le seuil facultatif ; rapatriements et ajouts à la main non projetés." % jours_corb}


# ------------------------------------------------------------------------------------------------ A-3 priorité « sera regardé bientôt »
def priorite(ctx, series, sagas):
    t = C.maintenant()
    integ_f, integ_t = ctx["integrite"]
    bientot = {}

    def noter(cle, titre, score, pourquoi):
        x = bientot.setdefault(cle, {"cle": cle, "titre": titre, "score": 0, "pourquoi": []})
        x["score"] = max(x["score"], score)
        if pourquoi not in x["pourquoi"]:
            x["pourquoi"].append(pourquoi)

    for s in series:
        noter(("tv", s["tmdb"]), s["titre"], 100 if s["suivant"]["pret"] is False else 90, "série en cours (%s, dernier vu %s)" % (s["profil"], s["dernier_vu"]))
    for pid, L in (ctx["ma_liste"] or {}).items():
        for x in L if isinstance(L, list) else []:
            g = "movie" if x.get("type") == "movie" else "tv"
            noter((g, int(x["tmdb"])), None, 80, "dans Ma liste (%s)" % pid)
    for s in sagas:
        if s.get("possede"):
            noter(("movie", int(s["tmdb"])), s["suivant"], 75, "suite de « %s », vu le %s" % (s["vu"], s["vu_le"]))
    for k, sc in (ctx.get("scores") or {}).items():
        g, _, tm = k.partition("-")
        if sc.get("score", 0) >= 70 and tm.isdigit():
            noter(("movie" if g == "film" else "tv", int(tm)), sc.get("titre"), 50 + sc["score"] // 5, "goûts : %s" % sc.get("raison"))
    # défauts connus, par titre
    fr = {int(x["id"]): x for x in (C.lire_json(os.path.join(Q, "file-remux.json"), {}) or {}).get("films") or [] if x.get("id")}
    par_radarr = {int(v["radarr"]): int(tm) for tm, v in ctx["films_reperes"].items() if v.get("radarr")}
    remux_par_tmdb = {par_radarr[i]: x for i, x in fr.items() if i in par_radarr}
    son = {int(x["tmdb"]): x for x in (C.lire_json(os.path.join(Q, "file-son-animation.json"), {}) or {}).get("films") or [] if x.get("tmdb")}
    out = []
    for (g, tm), x in bientot.items():
        defauts = []
        for p in integ_t.get((g, tm), []):
            defauts.append({"file": "santé des fichiers", "motif": p.get("cat_txt") or p.get("cat"), "texte": p.get("texte")})
        if g == "movie" and tm in remux_par_tmdb and remux_par_tmdb[tm].get("etat") in ("attente", "langue-nuit"):
            r = remux_par_tmdb[tm]
            defauts.append({"file": "file-remux", "motif": r.get("motif"), "id": r.get("id"), "prio_actuelle": r.get("prio")})
        if g == "movie" and tm in son and son[tm].get("groupe") == "a-chercher":
            defauts.append({"file": "son-animation", "motif": "son de la VF %s" % son[tm].get("vf"), "id": son[tm].get("id")})
        if g == "tv":
            for s in series:
                if s["tmdb"] == tm and s["suivant"].get("manques"):
                    defauts.append({"file": "épisode suivant", "motif": C.et(s["suivant"]["manques"])})
        uniques = []
        for d in defauts:                                 # un même défaut relevé sur plusieurs fichiers : dit une fois
            if d not in uniques:
                uniques.append(d)
        defauts = uniques
        if not defauts:
            continue
        titre = x["titre"] or (ctx["collections"].get("films", {}).get(str(tm)) or {}).get("t") or (ctx["fiches_film"].get(tm) or {}).get("titre") \
            or next((r.get("titre") for r in (ctx["releve"].get("series") or []) if g == "tv" and str(r.get("tmdb")) == str(tm)), None) \
            or (_fiches("tv").get(tm) or {}).get("titre") or "%s TMDb %d" % ("film" if g == "movie" else "série", tm)
        out.append({"cle": "%s-%d" % ("film" if g == "movie" else "serie", tm), "titre": titre, "score": x["score"], "pourquoi_bientot": C.et(x["pourquoi"], 2),
                    "defauts": defauts})
    out.sort(key=lambda x: -x["score"])
    ordre = collections.defaultdict(list)
    for x in out:
        for d in x["defauts"]:
            if d.get("id") is not None:
                ordre[d["file"]].append(d["id"])
    return {"maj": int(t), "titres": out, "ordre_par_file": dict(ordre),
            "branchement": "PROPOSITION, coupée : les files ne lisent pas encore ce fichier. Une file pourrait, à priorité égale, passer d'abord les "
                           "identifiants de ordre_par_file[<file>] ; aucune règle de classement ne changerait."}


# ------------------------------------------------------------------------------------------------ contexte et sorties
def contexte():
    films, eps = _reperes()
    journal = []
    for f in sorted(os.listdir(os.path.join(C.DATA, "visionnage"))) if os.path.isdir(os.path.join(C.DATA, "visionnage")) else []:
        if f.startswith("journal-") and f.endswith(".jsonl"):
            journal += C.lire_jsonl(os.path.join(C.DATA, "visionnage", f))
    notes = []
    try:
        c = C.sqlite_ro(os.path.join(C.DATA, "notes.db"))
        notes = [dict(r) for r in c.execute("select profil, genre, tmdb, etoiles, titre from notes")]
        c.close()
    except Exception:
        pass
    scores = {}
    for p in C.profils():
        for x in (C.lire_json(os.path.join(C.SORTIE, "usage/scores-%s.json" % p["id"]), {}) or {}).get("bibliotheque", [])[:40]:
            scores.setdefault(x["cle"], x)
    return {"releve": C.lire_json(os.path.join(C.DATA, "biblio-releve.json"), {}) or {}, "eps": eps, "films_reperes": films,
            "pistes": _pistes(), "integrite": _integrite(), "liens": (C.lire_json(os.path.join(C.DATA, "liens/etat.json"), {}) or {}).get("titres") or {},
            "regles": (C.lire_json(os.path.join(C.DATA, "profils/regles.json"), {}) or {}).get("regles") or [],
            "fiches_tv": _fiches("tv"), "fiches_film": _fiches("movie"), "journal": journal, "notes": notes,
            "collections": C.lire_json(os.path.join(C.DATA, "collections/collections.json"), {}) or {}, "dispo": _dispo(),
            "vr": C.lire_json(os.path.join(Q, "versions-reelles/page.json"), {}) or {}, "ma_liste": C.lire_json(os.path.join(C.DATA, "ma-liste.json"), {}) or {},
            "scores": scores}


def calculer():
    ctx = contexte()
    t = int(C.maintenant())
    se = suite(ctx)
    sg = sagas_suite(ctx)
    so = sorties(ctx)
    es = espace(ctx)
    pr = priorite(ctx, se, sg)
    a_preparer = [s["proposition"] for s in se if s.get("proposition")] + [s["proposition"] for s in sg if s.get("proposition")]
    return {"suite": {"maj": t, "forme": "series[{cle, titre, profil, dernier_vu, suivant{episode, pret, manques[], lien}, saison_suivante, proposition}], "
                                         "sagas[{saga, vu, suivant, tmdb, sortie, possede, disponibilite{etat, texte}, proposition}]",
                      "series": se, "sagas": sg, "propositions": a_preparer,
                      "propositions_etat": "coupé : rien n'est préparé d'office ; chaque ligne nomme la voie existante qui le ferait"},
            "sorties": {"maj": t, "forme": "titres[{tmdb, titre, sortie, type: a_venir|sortie_recente|saga_incomplete, raison, disponibilite{etat: trouvee|absente|non_verifiee, texte, source}}]",
                        "titres": so[:80]},
            "espace": es, "priorite": pr}


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour"):
        print("usage : anticiper.py --simuler | --appliquer | --retour", file=sys.stderr)
        return 2
    if a[0] == "--retour":
        if os.path.isdir(DOSSIER):
            dest = "/var/lib/autre-service/sauvegardes/intelligence-20261224/retour/anticiper-%s" % time.strftime("%Y%m%d-%H%M%S")
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(DOSSIER, dest)
            print("mis de côté dans", dest)
        return 0
    R = calculer()
    se, sg = R["suite"]["series"], R["suite"]["sagas"]
    print("A-1 séries en cours : %d (prêtes %d) ; sagas : %d suites repérées" % (len(se), len([s for s in se if s["suivant"]["pret"]]), len(sg)))
    for s in se:
        print("   %-24s %-8s dernier %s -> %s %s %s" % ((s["titre"] or "")[:24], s["profil"], s["dernier_vu"], s["suivant"].get("episode"),
                                                    "PRÊT" if s["suivant"]["pret"] else "manque : " + C.et(s["suivant"]["manques"]), s.get("saison_suivante") or ""))
    for s in sg[:6]:
        print("   saga %s : vu « %s », suivant « %s » %s" % (s["saga"], s["vu"], s["suivant"], "possédé" if s["possede"] else s["disponibilite"]["texte"]))
    so = R["sorties"]["titres"]
    print("A-2 sorties qui te concernent : %d (%s)" % (len(so), dict(collections.Counter(x["disponibilite"]["etat"] for x in so))))
    for x in so[:6]:
        print("   %s (%s) %s — %s" % (x["titre"], x["sortie"], x["raison"], x["disponibilite"]["texte"]))
    es = R["espace"]
    print("A-3 espace : WD %s Go libres, Trident %s Go ; corbeille %s Go ; rythme %s Go/nuit ; files %s Go ; seuils : %s" % (
        es["disques"]["wd"]["libre_go"], es["disques"]["trident"]["libre_go"], es["corbeille"]["go"], es["rythme_go_nuit"], es["go_en_file_sur_trident"],
        es["seuils_franchis"] or "aucun dans 60 jours"))
    pr = R["priorite"]
    print("A-3 priorité « bientôt » : %d titres avec un défaut ; ordre proposé : %s" % (len(pr["titres"]), {k: len(v) for k, v in pr["ordre_par_file"].items()}))
    for x in pr["titres"][:6]:
        print("   %s (%s) : %s" % (x["titre"], x["pourquoi_bientot"], C.et([d["file"] + " " + str(d["motif"]) for d in x["defauts"]])))
    if a[0] == "--appliquer":
        for nom in ("suite", "sorties", "espace", "priorite"):
            C.ecrire_json(os.path.join(DOSSIER, nom + ".json"), R[nom])
        print("écrit :", DOSSIER)
    else:
        print("(simulation : rien écrit)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
