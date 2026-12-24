#!/usr/bin/env python3
"""Bibliothèque Kodi par événement (V1-08, SPEC-PRODUIT § 3.8) : traite la file écrite par media-demandes.

Sources (config/demandes/data/) :
  biblio-file.jsonl          webhooks Radarr/Sonarr : import, mise à niveau, renommage (chemins Arr /data/...)
  biblio-signalements.jsonl  plugin.video.stream.alldebrid : « ancienne fiche -> nouveau fichier » vu à la lecture (chemins Kodi)
Traitement, par dossier :
  1. relève l'état des fiches à remplacer (compteur de lecture, reprise, date d'ajout, dernière lecture) ;
  2. retire ces fiches de façon CIBLÉE (VideoLibrary.RemoveMovie / RemoveEpisode, jamais Clean) ;
  3. scanne le SEUL dossier (VideoLibrary.Scan directory=...) ;
  4. reporte l'état sur la nouvelle fiche (SetMovieDetails / SetEpisodeDetails).
Garde-fous : regroupement 60 s (la file n'est prise que si sa dernière écriture date d'au moins 60 s) ; rien pendant une lecture ni si
KODI-VERROU est pris par un autre (la file attend la minute suivante) ; KODI-VERROU posé pendant l'écriture ; essais sur 10.0.0.20 puis le
secours ; état d'avant journalisé dans sauvegardes/kodi-biblio-file/AAAAMMJJ.jsonl (retour arrière manuel possible).
Une fiche n'est retirée que si son fichier a disparu de la station ou figure dans « anciens » (fichiers supprimés ou renommés par l'Arr).

usage : kodi-biblio-file.py --simuler | --appliquer | --etat
Code 0 : traité, reporté, ou erreur (file conservée, nouvel essai à la minute suivante) ; 1 : 3e échec consécutif (une alerte). Secrets lus dans secrets/*.env, jamais affichés.
"""
import base64, json, os, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc
import verrous; verrous.sigterm()   # REVUE-CODE I-5 : SIGTERM -> finally exécuté, verrou rendu

PILE = "/srv/media-stack"
DATA = PILE + "/config/demandes/data"
FILES = [DATA + "/biblio-file.jsonl", DATA + "/biblio-signalements.jsonl"]
VERROU = PILE + "/KODI-VERROU"
JOURNAL = PILE + "/sauvegardes/kodi-biblio-file"
STATION = "10.0.0.10"
ARR_KODI = [("/data/library/movies/", f"smb://{STATION}/media/movies/"), ("/data/library/tv/", f"smb://{STATION}/media/tv/"),
            ("/data/trident/films/", f"smb://{STATION}/trident/films/"), ("/data/trident/series/", f"smb://{STATION}/trident/series/")]
KODI_LOCAL = [(f"smb://{STATION}/media/", "/srv/media/library/"), (f"smb://{STATION}/trident/films/", "/srv/media/trident/Films/"),
              (f"smb://{STATION}/trident/series/", "/srv/media/trident/Séries/")]
REGROUPEMENT = 60
ECHECS = PILE + "/sauvegardes/kodi-biblio-file/echecs-consecutifs"


def log(m):
    print(m, flush=True)


def env(p):
    d = {}
    if os.path.isfile(p):
        for l in open(p, encoding="utf-8"):
            l = l.strip()
            if l and not l.startswith("#") and "=" in l:
                k, v = l.split("=", 1)
                d[k] = v
    return d


S = {**env(PILE + "/secrets/media.env"), **env(PILE + "/secrets/apps.env")}
HOTES = [h for h in (S.get("COREELEC_HOST", ""), S.get("COREELEC_HOST_SECOURS", "")) if h]
AUTH = "Basic " + base64.b64encode(("%s:%s" % (S.get("KODI_WEB_USER", ""), S.get("KODI_WEB_PASSWORD", ""))).encode()).decode()
HOTE = None


def rpc(methode, params=None, timeout=60):
    # lib_commun.kodi_rpc (22/12/2026) : liste noire (jamais Clean), erreurs claires. L'adresse reste choisie ici (HOTES : principale puis secours).
    return lc.kodi_rpc(methode, params, timeout=timeout, hote=HOTE)


def arr_vers_kodi(p):
    for a, k in ARR_KODI:
        if p and p.startswith(a):
            return k + p[len(a):]
    return ""


def kodi_vers_local(p):
    for k, l in KODI_LOCAL:
        if p and p.startswith(k):
            return l + p[len(k):]
    return ""


def existe(p):
    """Fichier présent sur la station ; un lien symbolique Decypharr (/mnt/debrid/...) est suivi vu de l'hôte. Doute = présent (on garde)."""
    loc = kodi_vers_local(p)
    if not loc:
        return True
    try:
        if os.path.islink(loc):
            cible = os.readlink(loc)
            if cible.startswith("/mnt/debrid/"):
                cible = "/srv/media/debrid/" + cible[len("/mnt/debrid/"):]
            elif not os.path.isabs(cible):
                cible = os.path.join(os.path.dirname(loc), cible)
            return os.path.exists(cible)
        return os.path.exists(loc)
    except OSError:
        return True


def dossier_scan(genre, chemin):
    """Dossier à scanner : celui du film, ou la racine de la série (pas le sous-dossier de saison)."""
    for _, k in ARR_KODI:
        if chemin.startswith(k):
            reste = chemin[len(k):].split("/")
            return k + reste[0] + "/" if reste and reste[0] else ""
    return ""


def lire_files():
    """-> (lignes, fichiers pris) si la file est « calme » depuis REGROUPEMENT secondes, sinon ([], [])."""
    presents = [f for f in FILES if os.path.exists(f) and os.path.getsize(f) > 0]
    if not presents:
        return [], []
    if time.time() - max(os.path.getmtime(f) for f in presents) < REGROUPEMENT:
        log("file récente (< %d s) : regroupement, traitement à la minute suivante" % REGROUPEMENT)
        return [], []
    lignes = []
    for f in presents:
        for l in open(f, encoding="utf-8"):
            try:
                lignes.append(dict(json.loads(l), _source=os.path.basename(f)))
            except ValueError:
                pass
    return lignes, presents


def groupes(lignes):
    """-> {dossier Kodi: {"genre", "nouveaux": set, "anciens": set}}"""
    g = {}
    for x in lignes:
        if x["_source"].startswith("biblio-file"):
            genre = x.get("genre")
            nouveaux = [arr_vers_kodi(p) for p in x.get("nouveaux") or []]
            anciens = [arr_vers_kodi(p) for p in x.get("anciens") or []]
            base = arr_vers_kodi(x.get("dossier", "").rstrip("/") + "/")
        else:
            genre = "movie" if x.get("type") == "movie" else "tv"
            nouveaux, anciens = [x.get("nouveau") or ""], [x.get("ancien") or ""]
            base = (nouveaux[0] or anciens[0]).rsplit("/", 1)[0] + "/"
        d = dossier_scan(genre, base or (nouveaux + [""])[0])
        if not d:
            log("  ignoré (chemin hors bibliothèque) : %s" % (x.get("dossier") or x.get("nouveau")))
            continue
        e = g.setdefault(d, {"genre": genre, "nouveaux": set(), "anciens": set()})
        e["nouveaux"].update(p for p in nouveaux if p)
        e["anciens"].update(p for p in anciens if p)
    return g


PROPS_M = ["file", "playcount", "resume", "dateadded", "lastplayed", "uniqueid", "title"]
PROPS_E = ["file", "playcount", "resume", "dateadded", "lastplayed", "season", "episode", "tvshowid", "title"]


def fiches(genre, dossier):
    filtre = {"field": "path", "operator": "startswith", "value": dossier}
    if genre == "movie":
        return [dict(m, _id=m["movieid"]) for m in (rpc("VideoLibrary.GetMovies", {"filter": filtre, "properties": PROPS_M}, 120) or {}).get("movies", [])]
    return [dict(e, _id=e["episodeid"]) for e in (rpc("VideoLibrary.GetEpisodes", {"filter": filtre, "properties": PROPS_E}, 180) or {}).get("episodes", [])]


def cle(genre, f):
    return str((f.get("uniqueid") or {}).get("tmdb") or f.get("title")) if genre == "movie" else (f.get("season"), f.get("episode"))


def etat(f):
    return {k: f.get(k) for k in ("playcount", "resume", "dateadded", "lastplayed")}


def reporter(genre, nouvelle, avant):
    p = {"playcount": max(int(avant.get("playcount") or 0), int(nouvelle.get("playcount") or 0))}
    r = avant.get("resume") or {}
    if r.get("position"):
        p["resume"] = {"position": float(r["position"]), "total": float(r.get("total") or 0)}
    for k in ("dateadded", "lastplayed"):
        if avant.get(k):
            p[k] = avant[k]
    if genre == "movie":
        rpc("VideoLibrary.SetMovieDetails", dict(p, movieid=nouvelle["_id"]))
    else:
        rpc("VideoLibrary.SetEpisodeDetails", dict(p, episodeid=nouvelle["_id"]))
    return p


def attendre_scan(limite=180):
    time.sleep(2)
    fin = time.time() + limite
    while time.time() < fin:
        if not (rpc("XBMC.GetInfoBooleans", {"booleans": ["Library.IsScanningVideo"]}) or {}).get("Library.IsScanningVideo"):
            return True
        time.sleep(2)
    return False


def traiter(dossier, e, appliquer, journal):
    genre = e["genre"]
    avant = fiches(genre, dossier)
    retirer = [f for f in avant if f["file"] in e["anciens"] or not existe(f["file"])]
    if any(not kodi_vers_local(f["file"]) for f in retirer):
        raise RuntimeError("chemin hors station dans %s : arrêt" % dossier)
    log("  [%s] %s : %d fiche(s), %d à remplacer, %d nouveau(x) fichier(s)" % (genre, dossier, len(avant), len(retirer), len(e["nouveaux"])))
    for f in retirer:
        log("    %s %s : %s (vu %s, reprise %s s)" % ("RETRAIT" if appliquer else "à retirer", f["_id"], f["file"].rsplit("/", 1)[-1],
                                                     f.get("playcount"), int((f.get("resume") or {}).get("position") or 0)))
    if not appliquer:
        log("    scan prévu : %s" % dossier)
        return
    for f in retirer:
        journal.write(json.dumps({"t": int(time.time()), "genre": genre, "dossier": dossier, "fiche": f}, ensure_ascii=False) + "\n")
    journal.flush()
    for f in retirer:
        rpc("VideoLibrary.RemoveMovie" if genre == "movie" else "VideoLibrary.RemoveEpisode", {("movieid" if genre == "movie" else "episodeid"): f["_id"]})
    rpc("VideoLibrary.Scan", {"directory": dossier, "showdialogs": False})
    if not attendre_scan():
        log("    scan toujours en cours après 180 s : report de l'état au prochain passage impossible, voir le journal")
    apres = {cle(genre, f): f for f in fiches(genre, dossier)}
    for f in retirer:
        n = apres.get(cle(genre, f))
        if n is None:
            log("    nouvelle fiche introuvable pour %s : état conservé dans le journal" % f["file"].rsplit("/", 1)[-1])
            continue
        p = reporter(genre, n, etat(f))
        log("    état reporté sur %s %s : %s" % (n["_id"], n["file"].rsplit("/", 1)[-1], p))


def main():
    global HOTE
    a = sys.argv[1:]
    if len(a) != 1 or a[0] not in ("--simuler", "--appliquer", "--etat"):
        print(__doc__, file=sys.stderr)
        return 2
    if a[0] == "--etat":
        for f in FILES:
            n = sum(1 for _ in open(f, encoding="utf-8")) if os.path.exists(f) else 0
            log("%s : %d ligne(s)" % (os.path.basename(f), n))
        return 0
    appliquer = a[0] == "--appliquer"
    if appliquer and os.path.exists(VERROU):
        verrous.surveiller(VERROU, journal=log)   # REVUE-CODE I-5 : verrou périmé (pid mort / > 2 h sans pid) retiré avec alerte ; tenu > 60 min signalé
    if appliquer and not os.path.exists(VERROU):  # REVUE-CODE I-5 : *.traitement orphelins (arrêt brutal) remis dans la file
        for f in FILES:
            if os.path.exists(f + ".traitement"):
                with open(f + ".traitement", encoding="utf-8") as src, open(f, "a", encoding="utf-8") as dst:
                    dst.write(src.read())
                os.unlink(f + ".traitement")
                log("file orpheline %s.traitement remise en attente" % os.path.basename(f))
    lignes, pris = lire_files()
    if not lignes:
        return 0
    if os.path.exists(VERROU):
        log("KODI-VERROU pris par un autre : file conservée")
        return 0
    for h in HOTES:
        HOTE = h
        try:
            rpc("JSONRPC.Ping", timeout=8)
            break
        except Exception:
            HOTE = None
    if not HOTE:
        log("Kodi injoignable (%s) : file conservée" % ", ".join(HOTES))
        return 0
    if rpc("Player.GetActivePlayers"):
        log("lecture en cours : file conservée (aucun scan pendant une lecture)")
        return 0
    g = groupes(lignes)
    log("file : %d ligne(s), %d dossier(s), Kodi %s" % (len(lignes), len(g), HOTE))
    if not appliquer:
        for d, e in g.items():
            traiter(d, e, False, None)
        return 0
    try:
        fd = os.open(VERROU, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        log("KODI-VERROU pris entre-temps : file conservée")
        return 0
    os.write(fd, ("kodi-biblio-file %s pid %d\n" % (time.strftime("%F %T"), os.getpid())).encode())
    os.close(fd)
    os.makedirs(JOURNAL, exist_ok=True)
    code = 0
    try:
        # file prise : renommée AVANT traitement (les nouvelles lignes arrivent dans un fichier neuf)
        enc = []
        for f in pris:
            n = f + ".traitement"
            os.replace(f, n)
            enc.append(n)
        time.sleep(1)                       # une écriture en cours dans l'ancien fichier se termine dans le fichier renommé
        lignes = []
        for n in enc:
            for l in open(n, encoding="utf-8"):
                try:
                    lignes.append(dict(json.loads(l), _source=os.path.basename(n)))
                except ValueError:
                    pass
        g = groupes(lignes)
        with open(JOURNAL + "/%s.jsonl" % time.strftime("%Y%m%d"), "a", encoding="utf-8") as journal:
            for d, e in g.items():
                if rpc("Player.GetActivePlayers"):
                    raise RuntimeError("lecture démarrée pendant le traitement : arrêt")
                traiter(d, e, True, journal)
        for n in enc:                       # file traitée : archivée avec le journal
            os.replace(n, JOURNAL + "/" + os.path.basename(n).replace(".traitement", ".fait-" + time.strftime("%Y%m%d-%H%M%S")))
    except Exception as ex:
        log("ERREUR : %s : la file en cours est remise en attente" % ex)
        for n in [f + ".traitement" for f in pris if os.path.exists(f + ".traitement")]:
            with open(n, encoding="utf-8") as src, open(n.replace(".traitement", ""), "a", encoding="utf-8") as dst:
                dst.write(src.read())
            os.unlink(n)
        # une seule alerte (code 1 -> OnFailure ntfy) au 3e échec consécutif, pas une par minute
        n = int(open(ECHECS).read() or 0) + 1 if os.path.exists(ECHECS) else 1
        open(ECHECS, "w").write(str(n))
        code = 1 if n == 3 else 0
    else:
        if os.path.exists(ECHECS):
            os.unlink(ECHECS)
    finally:
        if open(VERROU).read().startswith("kodi-biblio-file"):
            os.unlink(VERROU)
    return code


if __name__ == "__main__":
    sys.exit(main())
