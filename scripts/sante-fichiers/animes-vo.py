#!/usr/bin/env python3
"""animes-vo.py : épisodes d'animés japonais SANS piste japonaise ni VF (doublage anglais seul) relevés par la « Santé des fichiers »
(chantier sante-fichiers-20261224, accord de jmorin du 24/12 : « ok pour tout »). Cible : japonais + sous-titres français, ou MULTi avec japonais.

File de saisons (la plus touchée d'abord), N saisons par passage (minuterie : 3 par nuit), une seule recherche texte par série et par passage ; outils existants seulement :
  1. recherche TEXTE par Prowlarr (ameliorer.candidats_prowlarr : coût exact, budget des indexeurs relu avant CHAQUE requête) ; JAMAIS de
     recherche Sonarr de saison (sur un animé, Sonarr cherche épisode par épisode : ~10 requêtes par épisode et par indexeur) ;
  2. candidats en cache AllDebrid, jamais sous la qualité actuelle de la saison (même règle qu'ameliorer) ;
  3. AVANT toute prise : l'épisode visé est lu CHEZ LE DÉBRIDEUR (media-stream ?hash=) et sondé (remplacements-langue : pistes audio
     réelles, piste sans étiquette écoutée, durée comparée à l'ancien fichier et à la durée officielle) + sous-titres lus ; accepté seulement
     si japonais ET (VF OU sous-titres français) ;
  4. prise (push Sonarr de la release Prowlarr, ameliorer.pousser_release), suivi de l'import et vérification APRÈS import par
     remplacements-langue.remplacer (pistes réelles, durée, ancienne version dans la corbeille ; retour automatique en cas d'échec) ;
     chaque remplacement est inscrit au journal de remplacements-langue avec sa commande de retour.
Garde d'espace commune (config/seuils-espace.json), verrou commun des traitements de qualité (ameliorer.lock), quota de prises.
Les épisodes en japonais SANS sous-titres ne sont pas traités ici : sous-titres seulement (Bazarr, profil « Animé VO »).

usage : python3 -I animes-vo.py --simuler [--n N]     recherche + lecture chez le débrideur de N saisons (1) ; aucune prise ni écriture
        python3 -I animes-vo.py --appliquer [--n N]   N saisons (1) ; minuterie media-sante-animes.timer (03:40, --n 3)
        python3 -I animes-vo.py --etat                file et résultats
        python3 -I animes-vo.py --retour serie:ID:S [--appliquer]   = remplacements-langue.py --retour (ancienne version remise)
"""
import fcntl, importlib.util, json, os, re, shutil, sys, time

RACINE = "/srv/media-stack"
sys.dont_write_bytecode = True
sys.path.insert(0, RACINE + "/scripts/qualite")
sys.path.insert(0, RACINE + "/scripts")
ETAT = "/var/lib/autre-service/sauvegardes/sante-fichiers-20261224/animes-vo.json"
ETAT_INTEG = RACINE + "/config/integrite/etat.json"
ATTENTE_VERROU_S = 45 * 60
REESSAI_J = 7                # saison sans version convenable : nouvel essai une semaine plus tard
FR = {"fre", "fra", "fr", "french"}
# coherence-20261225 (constat 14) : plafond commun de la nuit (classe « defaut » : correction de langue), et deux gardes par série
FILE_PLAFOND = "sante-animes"
ST_IA_MANIFESTE = RACINE + "/config/sous-titres-ia/manifeste.json"
ST_IA_VERROU = "/run/lock/sous-titres-ia.lock"
ST_IA_RECENT_S = 72 * 3600     # sous-titres générés depuis moins de 3 jours : la série est « en cours de traitement »
ECHECS_MAX, ECHECS_FENETRE_S = 3, 48 * 3600   # 3 prises en échec ou plus en 48 h sur la série : on ne la touche pas


def lire(p, defaut):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def ecrire(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(p + ".tmp", p)


# ---------------------------------------------------------------- logique pure (testée hors ligne)
def cibles(etat_integ):
    """Clés « e:<episodeFileId> » des épisodes « ni japonais ni VF » (niveau à traiter) du contrôle de nuit."""
    out = []
    for cle, r in (etat_integ.get("res") or {}).items():
        if r.get("type") != "episode" or not cle.startswith("e:"):
            continue
        if any(p.get("cat") == "audio" and p.get("niveau") == "a-traiter" and p.get("texte", "").startswith("ni japonais ni VF")
               for p in r.get("pb") or []):
            out.append(cle)
    return sorted(out, key=lambda k: int(k[2:]))


def file_de(fichiers):
    """[(seriesId, saison, n° épisode)] -> (file ordonnée « serie:ID:S » (la saison la plus touchée d'abord), {clé: {épisodes}})."""
    eps = {}
    for sid, n, e in fichiers:
        eps.setdefault("serie:%d:%d" % (sid, n), set()).add(e)
    return sorted(eps, key=lambda c: (-len(eps[c]), c)), eps


def sous_titres_fr(sonde_json):
    """Sous-titres français complets (non forcés) d'une sortie ffprobe JSON."""
    for s in (sonde_json or {}).get("streams") or []:
        if s.get("codec_type") != "subtitle":
            continue
        t = {a.lower(): b for a, b in (s.get("tags") or {}).items()}
        if str(t.get("language") or "").lower() in FR and "forc" not in str(t.get("title") or "").lower():
            return True
    return False


def acceptable(langues, st_fr):
    """Règle des animés : japonais + (VF ou sous-titres français). -> (ok, raison)."""
    lg = set(langues or [])
    if "jpn" not in lg:
        return False, "pas de piste japonaise (pistes réelles : %s)" % ("+".join(sorted(lg)) or "aucune")
    if "fre" not in lg and not st_fr:
        return False, "japonais sans VF ni sous-titres français"
    return True, "japonais + " + ("VF" if "fre" in lg else "sous-titres français")


def occupee(sid, num, file_sonarr, tickets):
    """Saison déjà en cours ailleurs (file Sonarr, ticket « Meilleure qualité » actif sur cette saison) -> raison, sinon ''."""
    if any(q.get("seasonNumber") == num for q in file_sonarr):
        return "saison déjà dans la file de téléchargement"
    for tk in tickets:
        if tk.get("genre") == "tv" and int(tk.get("id", -1)) == sid and (num in (tk.get("faits") or [])
                or (tk.get("etat") != "envoye" and tk.get("saison") in (None, num))):
            return "ticket « Meilleure qualité » en cours sur la série (%s)" % tk.get("etat")
    return ""


def _verrou_tenu(chemin):
    try:
        with open(chemin, "a") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(f, fcntl.LOCK_UN)
                return False
            except OSError:
                return True
    except OSError:
        return False


def garde_serie(chemin_serie, echecs_dates, maintenant=None, manifeste=None, verrou_tenu=None):
    """Série à ne pas toucher cette nuit -> raison, sinon ''. (1) sous-titres IA en cours ou récents sur ses fichiers (les remplacer
    jetterait ce travail) ; (2) prises en échec répétées (ex. une série : des centaines de « downloadFailed » en un jour)."""
    t = maintenant or time.time()
    dossier = os.path.basename((chemin_serie or "").rstrip("/"))
    man = lire(ST_IA_MANIFESTE, {}) if manifeste is None else manifeste
    tenu = _verrou_tenu(ST_IA_VERROU) if verrou_tenu is None else verrou_tenu
    import datetime
    for x in (man.get("fichiers") or []) if isinstance(man, dict) else []:
        v = x.get("video") or ""
        if dossier and ("/%s/" % dossier) in v:
            if tenu:
                return "sous-titres IA en cours de génération sur la série"
            try:
                quand = datetime.datetime.fromisoformat(x.get("date")).timestamp()
            except (TypeError, ValueError):
                quand = 0
            if t - quand < ST_IA_RECENT_S:
                return "sous-titres IA générés depuis moins de 3 jours sur la série"
    n = 0
    for d in echecs_dates:
        try:
            if t - datetime.datetime.fromisoformat(str(d).replace("Z", "+00:00")).timestamp() < ECHECS_FENETRE_S:
                n += 1
        except ValueError:
            pass
    if n >= ECHECS_MAX:
        return "%d prises en échec sur la série en 48 h : pas de nouvel essai tant que la cause n'est pas réglée" % n
    return ""


def prochaine(file_, etat, maintenant=None):
    """Prochaine saison à tenter : jamais faite, ou « aucune » / « attente » depuis plus de REESSAI_J jours (attente : dès le lendemain)."""
    t = maintenant or time.time()
    for c in file_:
        e = etat.get(c) or {}
        st = e.get("statut")
        if st in (None, "a-faire"):
            return c
        if st == "attente" and t - e.get("t", 0) > 20 * 3600:
            return c
        if st in ("aucune", "echec", "echec-verif") and t - e.get("t", 0) > REESSAI_J * 86400:
            return c
    return None


# ---------------------------------------------------------------- passage réel
def charger_outils():
    import qualite_lib as Q
    import ameliorer as A
    sp = importlib.util.spec_from_file_location("rl", RACINE + "/scripts/qualite/remplacements-langue.py")
    RL = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(RL)
    return Q, A, RL


def file_saisons(sonarr):
    fichiers = []
    for cle in cibles(lire(ETAT_INTEG, {})):
        try:
            f = sonarr("GET", "/episodefile/" + cle[2:])
        except Exception:
            continue                                   # fichier remplacé depuis le contrôle de nuit
        for e in sonarr("GET", "/episode?episodeFileId=%d" % f["id"]):
            fichiers.append((f["seriesId"], f["seasonNumber"], e["episodeNumber"]))
    return file_de(fichiers)


def examiner(Q, A, RL, sonarr, db, cle, eps_vises, autres=(), cache=None):
    _, sid, num = cle.split(":")
    sid, num = int(sid), int(num)
    s = sonarr("GET", "/series/%d" % sid)
    if not A.est_anime_ja(s):
        return {"statut": "exclu", "message": "pas un animé japonais"}
    et = RL.etat_saison_actuel(sonarr, s, num)
    if not et:
        return {"statut": "exclu", "message": "aucun épisode présent"}
    ok, d = Q.budget_requetes(0, True)
    if not ok:
        return {"statut": "attente", "message": "budget des indexeurs : " + d}
    nums = {num} | set(autres)                  # saisons de la même série dans la file : UNE recherche texte pour toutes
    etats = {n: A.etat_saison(sonarr, s, n) for n in nums}
    tentes = {r[0] for r in db.execute("SELECT release FROM tentatives WHERE film_id=? AND resultat LIKE 'serie%'", (-sid,))}
    try:
        if cache is not None and sid in cache:
            prow = cache[sid]                       # même passage : 0 requête
        else:
            prow = A.candidats_prowlarr(sonarr, A.Prowlarr(), s, nums, A.INDEXEURS_ANIME, etats, tentes, True, [])
            if cache is not None:
                cache[sid] = prow
    except A.BudgetAtteint as b:
        return {"statut": "attente", "message": "budget des indexeurs atteint pendant la recherche (%s)" % b}
    cands = sorted(prow.get(num, []), key=lambda c: (c.get("st_fr", False), c["tier"], c["score"], c["rel"].get("seeders", 0)), reverse=True)
    cands = [c for c in cands if c["tier"] >= etats[num]["max"]]          # jamais sous le meilleur épisode actuel
    vise = min([f for f in et["fichiers"] if f["e"] in eps_vises] or et["fichiers"], key=lambda f: f["e"])
    avant = {"qualite": et["libelle"], "res": et["res"], "langues": sorted(et["langues"]), "fichiers": et["fichiers"], "tier": et["tier"]}
    base = {"titre": "%s S%02d" % (s["title"], num), "tmdb": s.get("tmdbId"), "avant": avant, "voulues": ["jpn"], "episodes": et["episodes"],
            "n_fichiers": len(et["fichiers"]), "nb_releases": len(prow.get(num, []))}
    refus = []
    for c in cands[:4]:
        r, h = c["rel"], c["rel"]["infoHash"].lower()
        cache = Q.en_cache_alldebrid(h)
        if not cache:
            refus.append((r["title"][:80], "pas en cache" if cache is False else "cache indéterminé"))
            continue
        try:
            url, fichier, taille = RL.lire_chez_debrideur("tv", s["tmdbId"], h, num, vise["e"])
        except Exception as ex:
            refus.append((r["title"][:80], "illisible chez le débrideur (%s %s)" % (type(ex).__name__, getattr(ex, "code", ""))))
            continue
        so = RL.sonder(url, True)
        try:
            p = RL._docker("read -r U; " + RL.FFPROBE, url + "\n", True, (), 240)
            st_fr = sous_titres_fr(json.loads(p.stdout))
        except Exception:
            st_fr = False
        pb = RL.verifier_sonde(so, {"jpn"}, et["res"], vise["duree"], vise.get("officielle", 0))
        okl, raison = acceptable(so.get("langues"), st_fr)
        if not okl:
            pb.append(raison)
        if pb:
            refus.append((r["title"][:80], "lu chez le débrideur : " + " ; ".join(pb)))
            continue
        q = r["quality"]["quality"]
        return dict(base, statut="pret", release=r, hash=h, sonde=so, st_fr=st_fr, fichier=fichier, refus=refus,
                    apres={"qualite": q["name"], "res": q.get("resolution"), "tier": c["tier"], "langues": so["langues"], "release": r["title"],
                           "indexeur": r["indexer"].split(" ")[0], "taille": r.get("size")},
                    message="%s -> %s : %s (pistes réelles de l'E%02d : %s)" % (et["libelle"], q["name"], raison, vise["e"], "+".join(so["langues"])))
    provisoire = any("illisible" in m or "indéterminé" in m for _, m in refus)     # nouvel essai dès le passage suivant
    return dict(base, statut="attente" if provisoire else "aucune", refus=refus[:4],
                message="; ".join("%s : %s" % x for x in refus[:3]) or "aucun pack de saison japonais + ST FR / MULTi au moins aussi bon (%d pack(s) de saison reconnu(s))" % base["nb_releases"])


def passage(appliquer, n):
    Q, A, RL = charger_outils()
    import seuils_espace
    try:
        libre = shutil.disk_usage("/srv/media/trident").free / 1e9
        if libre < float(seuils_espace.trident_arret_go()):
            print("garde d'espace : Trident à %.0f Go libres (arrêt sous %s Go) : rien" % (libre, seuils_espace.trident_arret_go()))
            return 0
    except OSError:
        pass
    verrou, t0 = open(A.VERROU, "w"), time.time()
    while True:                                          # verrou commun des traitements de qualité : attente 45 min au plus
        try:
            fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:
            if time.time() - t0 > ATTENTE_VERROU_S:
                print("un autre traitement de qualité tient le verrou commun depuis 45 min : passage reporté")
                return 0
            time.sleep(60)
    sonarr, radarr = Q.Arr("sonarr"), Q.Arr("radarr")
    db = A.init_db()
    etat = lire(ETAT, {})
    file_, eps = file_saisons(sonarr)
    print("file : %s" % ", ".join(file_))
    faits, cache, gardes_series, vues = 0, {}, {}, set()
    while faits < n:
        cle = prochaine([c for c in file_ if c not in vues], etat)
        if cle:
            vues.add(cle)
        if not cle:
            print("rien à tenter maintenant")
            break
        faits += 1
        sid, num = int(cle.split(":")[1]), int(cle.split(":")[2])
        occupe = occupee(sid, num, [q for q in sonarr("GET", "/queue?pageSize=500")["records"] if q.get("seriesId") == sid], A.tickets_actifs())
        if occupe:
            print("%s : %s : nouvel essai au passage suivant" % (cle, occupe), flush=True)
            etat[cle] = dict(etat.get(cle) or {}, statut="attente", t=time.time(), date=time.strftime("%F %T"), message=occupe)
            if appliquer:
                ecrire(ETAT, etat)
            faits -= 1
            continue
        if sid not in gardes_series:
            try:
                ech = [x.get("date") for x in sonarr("GET", "/history/series?seriesId=%d&eventType=4" % sid) or []]
                chemin_s = sonarr("GET", "/series/%d" % sid).get("path")
                gardes_series[sid] = garde_serie(chemin_s, ech)
            except Exception as x:                        # historique illisible : prudence, on ne touche pas la série
                gardes_series[sid] = "historique Sonarr illisible (%s)" % type(x).__name__
        if gardes_series[sid]:
            print("%s : %s : passe son tour" % (cle, gardes_series[sid]), flush=True)
            etat[cle] = dict(etat.get(cle) or {}, statut="attente", t=time.time(), date=time.strftime("%F %T"), message=gardes_series[sid])
            if appliquer:
                ecrire(ETAT, etat)
            faits -= 1
            continue
        autres = [int(c.split(":")[2]) for c in file_ if c != cle and c.split(":")[1] == str(sid)]
        ex = examiner(Q, A, RL, sonarr, db, cle, eps.get(cle, set()), autres, cache)
        print("%s : %s : %s" % (ex.get("titre", cle), ex["statut"], ex["message"][:300]), flush=True)
        e = {"t": time.time(), "date": time.strftime("%F %T"), "statut": ex["statut"], "message": ex["message"], "titre": ex.get("titre"),
             "refus": ex.get("refus", [])}
        if ex["statut"] == "pret" and appliquer:
            r = ex["release"]
            titre_p = "%s S%02d" % (ex.get("titre") or "série %d" % sid, num)
            okp, raison_p = Q.plafond_autoriser(FILE_PLAFOND, "saison", r.get("size") or 0, "defaut", titre_p)
            ok, g = (A.quota_ok(radarr, sonarr, r["indexer"]) if okp else (False, 0))
            if not okp:
                e.update(statut="attente", message=raison_p or "plafond commun de la nuit")
                print("  -> %s : %s" % (e["statut"], e["message"][:200]), flush=True)
                etat[cle] = e
                if appliquer:
                    ecrire(ETAT, etat)
                break                                       # plafond atteint : plus rien cette nuit
            elif not ok:
                e.update(statut="attente", message="quota de prises (%s grabs/h)" % g)
            else:
                db.execute("INSERT INTO tentatives VALUES (?,?,?,?)", (-sid, ex["hash"], Q.horodatage(), "serie S%d sante-fichiers" % num))
                db.commit()
                ex["t_prise"], ex["nuit"] = time.time(), time.strftime("%Y%m%d")
                s = sonarr("GET", "/series/%d" % sid)
                A.preparer_serie(sonarr, s, "WEB-DL 1080p VO")     # comme ameliorer : profil « Anime VO », type anime (jamais « Local »)
                res, raisons = A.pousser_release(sonarr, s, num, r)
                if res != "approuvee":
                    e.update(statut="attente" if res == "differee" else "echec", message="Sonarr : %s (%s)" % (res, "; ".join(raisons)[:200]))
                else:
                    p = {"cle": cle, "type": "saison", "vague": "sante-fichiers-20261224"}
                    Q.plafond_noter(FILE_PLAFOND, "saison", r.get("size") or 0, titre_p, "defaut")
                    st, msg, entree = RL.remplacer(radarr, sonarr, db, p, ex, False)
                    e.update(statut=st, message=msg, retour=(entree or {}).get("retour"))
            print("  -> %s : %s" % (e["statut"], e["message"][:200]), flush=True)
        etat[cle] = e                               # en mémoire toujours (passer à la saison suivante) ; sur disque si --appliquer
        if appliquer:
            ecrire(ETAT, etat)
    return 0


def main(a):
    try:
        os.nice(15)
    except OSError:
        pass
    n = int(a[a.index("--n") + 1]) if "--n" in a else 1
    if "--etat" in a:
        for k, v in sorted(lire(ETAT, {}).items()):
            print("%-14s %-30s %-10s %s %s" % (k, (v.get("titre") or "")[:30], v.get("statut"), v.get("date"), (v.get("message") or "")[:120]))
        return 0
    if "--retour" in a:
        i = a.index("--retour")
        cmd = ["/usr/bin/python3", "-I", RACINE + "/scripts/qualite/remplacements-langue.py", "--retour", a[i + 1]] + (["--appliquer"] if "--appliquer" in a else [])
        os.execv(cmd[0], cmd)
    if "--simuler" in a or "--appliquer" in a:
        return passage("--appliquer" in a, n)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
