#!/usr/bin/env python3
"""bazarr-series-vo.py (chantiers-fond-20261225 ; accord de jmorin du 25/12 : 30 par jour, fichiers posés à côté, rien de remplacé) :
même file que bazarr-films-vo.py, pour les ÉPISODES : sous-titres français EXTERNES (.fr.srt à côté du fichier) cherchés par Bazarr, étalés.
Minuterie media-bazarr-series-vo (11:20 et 16:20, hors 17:00-23:00 et hors nuit) : PAR_PASSAGE x PASSAGES_JOUR = 30 recherches par jour.

Épisodes retenus : série d'origine non française (Sonarr), fichier présent, piste de la langue d'origine présente (Sonarr, ou langue
entendue par ecoute-langues.py ; « und » non écoutée : retenue, un .srt français ne gêne pas), AUCUN sous-titre français non forcé
(intégré ou externe, d'après Bazarr). Les séries où la VO manque (VF seule) ne sont pas cherchées : il faut un autre fichier.
Écartés aussi : les épisodes qui ont reçu un sous-titre RECALÉ (journal de scripts/qualite/recaler-sous-titres.py, tous lots : on ne
pose pas un second .fr.srt de Bazarr à côté d'un sous-titre recalé à la main, même si ce dernier a été retiré par son retour) et ceux que
bazarr-prioritaires.py a cherchés depuis moins de RELANCE_J jours (série en cours : à sa charge).
Ordre : séries bientôt regardées (intelligence/anticiper/priorite.json), puis Ma liste, puis le reste ; dans une série, dans l'ordre
des saisons et des épisodes.
Recherche : Bazarr seul (PATCH /api/episodes/subtitles, fr, non forcé, non malentendant), synchronisation habituelle de Bazarr ;
aucun sous-titre généré, aucun fichier vidéo touché, rien d'écrasé. Rythme : PAR_PASSAGE recherches par passage, PAUSE s d'écart,
PASSAGES_JOUR passages par jour. Un épisode sans résultat est relancé après RELANCE_J jours, ESSAIS_MAX fois au plus.
usage : python3 -I bazarr-series-vo.py --etat | --simuler [--n N] [--json FICHIER] | --appliquer [--n N] | --retour
        --retour : arrête la minuterie (les .srt déjà posés restent : fichiers à côté, sans effet sur la vidéo)."""
import importlib.util, json, os, re, subprocess, sys, time, urllib.error, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_s = importlib.util.spec_from_file_location("bfv", os.path.join(os.path.dirname(os.path.abspath(__file__)), "bazarr-films-vo.py"))
BFV = importlib.util.module_from_spec(_s); _s.loader.exec_module(BFV)
JE = BFV.JE                                                       # ia-autour-20261225 : la décision est DITE (journal de nuit), jamais devinée

DOSSIER = os.environ.get("BAZARR_SERIES_VO_ETAT", "/var/lib/media-bazarr-series-vo")
ETAT = DOSSIER + "/etat.json"
JOURNAL = DOSSIER + "/series-vo.log"
RECALES = os.environ.get("RECALER_JOURNAL", "/var/lib/autre-service/sauvegardes/recaler-sous-titres/journal.jsonl")
PRIO = os.environ.get("BAZARR_PRIO_ETAT", "/var/lib/media-bazarr-prio/etat.json")
HOTE_VERS_CONTENEUR = (("/srv/media/trident/Films", "/data/trident/films"), ("/srv/media/trident/Séries", "/data/trident/series"),
                       ("/srv/media/library", "/data/library"), ("/srv/media/debrid", "/mnt/debrid"))   # = qualite_lib.HOTE_VERS_CONTENEUR
BAZARR, SONARR = "http://127.0.0.1:6767", "http://127.0.0.1:8989/api/v3"
PAR_PASSAGE, PAUSE, PASSAGES_JOUR, ATTENTE = 15, 60, 2, 90   # 15 x 2 = 30 recherches par jour (accord du 25/12)
RELANCE_J, ESSAIS_MAX = 14, 3


def code_origine(serie):
    n = ((serie.get("originalLanguage") or {}).get("name") or "").strip().lower()
    return "fre" if n == "french" else BFV.LANGUES.get(n, n[:3] if n else "")


def vo_presente(o, langues_sonarr, langues_entendues=()):
    """La VO est (ou peut être) dans le fichier. Langues connues sans la VO (VF seule) : non. « und » non écoutée : oui."""
    ls = [x.strip().lower() for x in (langues_sonarr or "").split("/") if x.strip()]
    alt = BFV.ALTERNES.get(o, (o,))
    if any(x in alt for x in ls) or any(x in alt for x in langues_entendues or ()):
        return True
    if langues_entendues:
        return False
    return bool(ls) and any(x in ("und", "unk", "unknown") for x in ls)


def fr_present(ep_bazarr):
    """Un sous-titre français non forcé, intégré OU externe, d'après Bazarr."""
    return any(s.get("code2") == "fr" and not s.get("forced") for s in ep_bazarr.get("subtitles") or [])


def rangs_series(priorite, ma_liste):
    out = {}
    for n, t in enumerate((priorite or {}).get("titres") or []):
        c = str((t or {}).get("cle") or "")
        if c.startswith("serie-") and c[6:].isdigit():
            out.setdefault(int(c[6:]), (0, n))
    n = 0
    for profil in sorted((ma_liste or {}).keys()):
        for x in (ma_liste or {}).get(profil) or []:
            if x.get("type") in ("tv", "serie") and x.get("tmdb"):
                out.setdefault(int(x["tmdb"]), (1, n)); n += 1
    return out


def vers_conteneur(chemin):
    for h, c in HOTE_VERS_CONTENEUR:
        if chemin == h or chemin.startswith(h + "/"):
            return c + chemin[len(h):]
    return chemin


def recales(lignes):
    """Chemins (vus de Sonarr) des vidéos qui ont reçu un sous-titre recalé, d'après les lignes du journal de recaler-sous-titres.py."""
    out = set()
    for l in lignes:
        try:
            d = json.loads(l)
        except ValueError:
            continue
        if d.get("cible"):
            out.add(vers_conteneur(d["cible"]))
        if d.get("sortie"):                       # cible = .wav de mesure (lot naruto-dvd) : la vidéo est celle à côté du .srt posé
            out.add(vers_conteneur(re.sub(r"(\.[a-z]{2,3})?\.(srt|ass)$", "", d["sortie"])))
    return out


def charger_recales():
    try:
        with open(RECALES, encoding="utf-8") as f:
            return recales(f)
    except OSError:
        return set()


def charger_prio():
    try:
        return {k: v.get("t", 0) for k, v in (json.load(open(PRIO)).get("ep") or {}).items()}
    except (OSError, ValueError, AttributeError):
        return {}


def candidats(series, episodes_par_serie, bazarr_par_episode, etat, rangs, entendues=None, maintenant=None, recale=(), prio=None):
    """-> (liste ordonnée, compteurs). Pure (testée hors ligne).
    series : Sonarr /series ; episodes_par_serie : {sid: [(épisode Sonarr, fichier Sonarr)]} ; bazarr_par_episode : {sonarrEpisodeId: épisode Bazarr} ;
    recale : chemins Sonarr des vidéos à sous-titre recalé (écartées) ; prio : {eid: t} des recherches de bazarr-prioritaires.py."""
    maintenant = maintenant or time.time()
    entendues, prio = entendues or {}, prio or {}
    out, cpt = [], {"episodes_vo": 0, "avec_fr": 0, "sans_fr": 0, "vf_seule": 0, "attente": 0, "abandon": 0, "absent_bazarr": 0,
                    "recale": 0, "prio": 0}
    for s in series:
        o = code_origine(s)
        if o in ("fre", ""):
            continue
        palier, rang = rangs.get(int(s.get("tmdbId") or 0), (2, 0))
        for e, f in episodes_par_serie.get(s["id"]) or []:
            if not f:
                continue
            if not vo_presente(o, (f.get("mediaInfo") or {}).get("audioLanguages"), entendues.get(f.get("path")) or ()):
                cpt["vf_seule"] += 1; continue
            cpt["episodes_vo"] += 1
            if f.get("path") in recale or os.path.splitext(f.get("path") or "")[0] in recale:
                cpt["recale"] += 1; continue
            b = bazarr_par_episode.get(e["id"])
            if b is None:
                cpt["absent_bazarr"] += 1; continue
            if fr_present(b):
                cpt["avec_fr"] += 1; continue
            cpt["sans_fr"] += 1
            d = (etat.get("episodes") or {}).get(str(e["id"])) or {}
            if d.get("essais", 0) >= ESSAIS_MAX:
                cpt["abandon"] += 1; continue
            if d.get("t") and maintenant - d["t"] < RELANCE_J * 86400:
                cpt["attente"] += 1; continue
            if maintenant - (prio.get(str(e["id"])) or 0) < RELANCE_J * 86400:
                cpt["prio"] += 1; continue
            out.append({"sid": s["id"], "eid": e["id"], "serie": s.get("title"), "s": e["seasonNumber"], "e": e["episodeNumber"],
                        "palier": palier, "rang": rang, "essais": d.get("essais", 0)})
    out.sort(key=lambda x: (x["palier"], x["rang"], x["essais"], x["serie"] or "", x["s"], x["e"]))
    return out, cpt


def log(m):
    BFV.lc.journal(m, JOURNAL)


def charger():
    try:
        e = json.load(open(ETAT))
        e.setdefault("episodes", {}); e.setdefault("passages", [])
        return e
    except (OSError, ValueError):
        return {"episodes": {}, "passages": []}


def sauver(e):
    os.makedirs(DOSSIER, mode=0o700, exist_ok=True)
    json.dump(e, open(ETAT + ".tmp", "w"), ensure_ascii=False, indent=1)
    os.replace(ETAT + ".tmp", ETAT)


def collecter():
    ks, kb = BFV.cle("SONARR_API_KEY"), BFV.cle("BAZARR_API_KEY")
    series = BFV.http(SONARR, ks, "/series", "X-Api-Key") or []
    eps, bz = {}, {}
    for s in series:
        if code_origine(s) in ("fre", ""):
            continue
        fs = {f["id"]: f for f in BFV.http(SONARR, ks, "/episodefile?seriesId=%d" % s["id"], "X-Api-Key") or []}
        eps[s["id"]] = [(e, fs.get(e.get("episodeFileId"))) for e in BFV.http(SONARR, ks, "/episode?seriesId=%d" % s["id"], "X-Api-Key") or []
                        if e.get("seasonNumber", 0) > 0]
        for b in (BFV.http(BAZARR, kb, "/api/episodes?seriesid%5B%5D=" + str(s["id"]), "X-API-KEY") or {}).get("data") or []:
            bz[b.get("sonarrEpisodeId")] = b
    try:
        import langues_entendues as LE
        ent = {k: sorted({p.get("langue") for p in v.get("pistes") or [] if p.get("confiance") in ("haute", "moyenne")})
               for k, v in ((json.load(open(LE.ETAT)) or {}).get("fichiers") or {}).items()}
    except Exception:
        ent = {}
    return series, eps, bz, ent, kb


def fr_externe_ep(b):
    return any(s.get("code2") == "fr" and not s.get("forced") and s.get("path") for s in (b or {}).get("subtitles") or [])


def bilan():
    e = charger()
    t = sum(1 for v in e["episodes"].values() if v.get("res") == "trouve")
    print("épisodes cherchés : %d ; .srt français trouvés : %d ; derniers passages :" % (len(e["episodes"]), t))
    for p in e["passages"][-6:]:
        print("  %s : %s cherchés, %s trouvés, %s restants" % (p.get("date"), p.get("cherches"), p.get("trouves"), p.get("restants")))


def retour():
    subprocess.run(["systemctl", "disable", "--now", "media-bazarr-series-vo.timer"])
    print("minuterie arrêtée ; les .srt déjà posés restent (fichiers à côté, la vidéo n'est jamais touchée)")


def main(a):
    if "--etat" in a:
        bilan(); return 0
    if "--retour" in a:
        retour(); return 0
    if not {"--simuler", "--appliquer"} & set(a):
        print("modes : --etat | --simuler [--n N] [--json FICHIER] | --appliquer [--n N] | --retour"); return 2
    simuler = "--simuler" in a
    n = int(a[a.index("--n") + 1]) if "--n" in a else PAR_PASSAGE
    series, eps, bz, ent, kb = collecter()
    def lire(p):
        try:
            return json.load(open(p))
        except (OSError, ValueError):
            return {}
    rangs = rangs_series(lire(BFV.PRIORITE), lire(BFV.MA_LISTE))
    etat = charger()
    liste, cpt = candidats(series, eps, bz, etat, rangs, ent, recale=charger_recales(), prio=charger_prio())
    par_jour = PAR_PASSAGE * PASSAGES_JOUR
    par_serie = {}
    for x in liste:
        par_serie[x["serie"]] = par_serie.get(x["serie"], 0) + 1
    log("épisodes en VO : %d ; avec sous-titre français : %d ; sans : %d (dont en attente %d, abandonnés %d, cherchés par la file prioritaire %d) ; "
        "sous-titre recalé (écartés) : %d ; VF seule (hors file) : %d ; absents de Bazarr : %d%s"
        % (cpt["episodes_vo"], cpt["avec_fr"], cpt["sans_fr"], cpt["attente"], cpt["abandon"], cpt["prio"], cpt["recale"], cpt["vf_seule"],
           cpt["absent_bazarr"], "  [simulation]" if simuler else ""))
    log("file : %d épisodes ; budget %d recherches par jour (%d passages de %d, %d s d'écart) : %d jours pour un premier tour"
        % (len(liste), par_jour, PASSAGES_JOUR, PAR_PASSAGE, PAUSE, -(-len(liste) // par_jour) if liste else 0))
    if "--json" in a:
        json.dump({"compteurs": cpt, "file": len(liste), "par_jour": par_jour, "par_serie": par_serie, "premiers": liste[:50]},
                  open(a[a.index("--json") + 1], "w"), ensure_ascii=False, indent=1)
    if simuler:
        for t_, k in sorted(par_serie.items(), key=lambda kv: -kv[1])[:20]:
            log("  %4d  %s" % (k, t_))
        for x in liste[:n]:
            log("  chercherait %s S%02dE%02d" % (x["serie"], x["s"], x["e"]))
        log("simulation seulement : aucune recherche lancée")
        return 0
    trouves = []
    for i, x in enumerate(liste[:n]):
        debut = time.time()
        q = urllib.parse.urlencode({"seriesid": x["sid"], "episodeid": x["eid"], "language": "fr", "forced": "False", "hi": "False"})
        res = "ok"
        try:
            BFV.http(BAZARR, kb, "/api/episodes/subtitles?" + q, "X-API-KEY", "PATCH", delai=600)
        except urllib.error.HTTPError as ex:
            res = "HTTP %d" % ex.code
        except Exception as ex:
            res = type(ex).__name__
        ok, t0 = False, time.time()
        while True:                                   # la recherche Bazarr se termine en tâche de fond : on attend le .fr.srt
            try:
                ok = fr_externe_ep(BFV.http(BAZARR, kb, "/api/episodes?episodeid%5B%5D=" + str(x["eid"]), "X-API-KEY")["data"][0])
            except Exception:
                ok = False
            if ok or time.time() - t0 > ATTENTE:
                break
            time.sleep(10)
        d = etat["episodes"].get(str(x["eid"])) or {}
        etat["episodes"][str(x["eid"])] = {"t": time.time(), "date": time.strftime("%F %T"), "res": "trouve" if ok else "rien",
                                           "essais": d.get("essais", 0) + (0 if ok else 1), "serie": x["serie"], "code": "S%02dE%02d" % (x["s"], x["e"])}
        sauver(etat)
        if ok:
            trouves.append("%s S%02dE%02d" % (x["serie"], x["s"], x["e"]))
            JE.decision("sous-titres-series", "sous_titres_trouves", "langue", "il manquait des sous-titres français", "serie-s%s" % x["sid"],
                        titre=x["serie"], saison=x["s"], episode=x["e"], langue="fre", detail="S%02dE%02d" % (x["s"], x["e"]))
        log("  %s S%02dE%02d : %s%s" % (x["serie"], x["s"], x["e"], "TROUVÉ" if ok else "rien pour l'instant", "" if res == "ok" or ok else " [" + res + "]"))
        if i < min(n, len(liste)) - 1:
            time.sleep(max(0, PAUSE - (time.time() - debut)))
    etat["passages"] = etat["passages"][-60:] + [{"date": time.strftime("%F %T"), "cherches": min(n, len(liste)), "trouves": len(trouves),
                                                  "restants": max(0, len(liste) - n)}]
    sauver(etat)
    log("passage : %d cherchés, %d trouvés, %d restants" % (min(n, len(liste)), len(trouves), max(0, len(liste) - n)))
    if trouves:
        BFV.lc.ntfy("Sous-titres français ajoutés (épisodes) : %d" % len(trouves), ", ".join(trouves[:8]) + (" …" if len(trouves) > 8 else ""),
                    categorie="soustitres")
    return 0


if __name__ == "__main__":
    try:
        os.nice(10)
    except OSError:
        pass
    sys.exit(main(sys.argv[1:]))
