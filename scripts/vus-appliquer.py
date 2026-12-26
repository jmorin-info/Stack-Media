#!/usr/bin/env python3
"""vus-appliquer.py : applique sur la box les actions « vu / non vu / reprendre du début » demandées dans la page « Mes demandes »
(chantier pwa-vus-20261222, demande de jmorin du 22/12/2026 ; module de la page : config/demandes/app/vus.py).

Ce qui est écrit : VideoLibrary.SetEpisodeDetails / SetMovieDetails avec les SEULS champs playcount, lastplayed, resume
  - vu      : playcount = max(1, actuel), lastplayed = maintenant, resume remis à 0 (rien si l'élément est déjà vu et non entamé)
  - nonvu   : playcount = 0, lastplayed = "" (effacé EXPLICITEMENT : Kodi garde l'ancienne date si on ne l'envoie pas,
              constaté en réel le 22/12 sur Tears of Steel), resume remis à 0
  - debut   : resume remis à 0 (le titre sort de « Reprendre »), playcount inchangé
  - restaurer (« Annuler ») : playcount, lastplayed et resume relevés juste avant l'écriture annulée
Après chaque écriture : relecture (GetEpisodeDetails / GetMovieDetails) pour vérifier.
Garde-fous (règles de la box) : UNIQUEMENT des actions déposées par la page (une par appui de jmorin) ; rien si une lecture est en cours (pause
  comprise) ni si la box a servi il y a moins de VUS_IDLE_S secondes (lib_commun.kodi_libre) ; rien si KODI-VERROU est tenu par un autre travail ;
  KODI-VERROU pris pendant les écritures puis rendu ; lecture vérifiée de nouveau avant CHAQUE écriture (une lecture qui démarre arrête tout,
  le reste attend) ; jamais VideoLibrary.Clean, ni scan, ni profil, ni CEC, ni fichier de la box (lib_commun refuse aussi Clean et LoadProfile).
  Box éteinte ou occupée : l'action reste « en attente » (la page l'affiche) et sera appliquée au passage suivant.
usage : vus-appliquer.py --simuler    dit ce qui serait écrit (lecture de Kodi seulement), n'écrit rien (ni base ni box)
        vus-appliquer.py --appliquer  un passage (unités media-vus.path et media-vus.timer)
        vus-appliquer.py --etat       actions en file et dernières actions (lecture de la base seulement)
        vus-appliquer.py --retour     arrête et désactive media-vus.path et media-vus.timer (la file reste dans la base)
Variables d'essai : VUS_DB (autre base), VUS_NUMEROS (autre table des numéros des séries sans TMDb), VUS_HOTE (« ip:port » d'un FAUX Kodi : jamais la vraie box), VUS_VERROU (autre fichier verrou), VUS_IDLE_S (30)."""
import json, os, re, sqlite3, sys, time, unicodedata, zlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("KODI_RPC_PAUSE_S", "0.2")
import lib_commun as lc

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
DB = os.environ.get("VUS_DB", PILE + "/config/demandes/data/vus.db")
HOTE = os.environ.get("VUS_HOTE") or None
VERROU = os.environ.get("VUS_VERROU", PILE + "/KODI-VERROU")
IDLE_S = int(os.environ.get("VUS_IDLE_S", "30"))
MARQUE = "pwa-vus"
MAX_ECRITURES = 600
JOURNAL = os.path.dirname(DB) + "/vus-appliquer.log"
NUMEROS = os.environ.get("VUS_NUMEROS", PILE + "/config/demandes/data/series-tele-numeros.json")   # écrite par l'application (series_tele.py), lue ici


def log(m):
    ligne = "%s %s" % (time.strftime("%F %T"), m)
    print(ligne, flush=True)
    try:
        if os.path.exists(JOURNAL) and os.path.getsize(JOURNAL) > 200_000:
            os.replace(JOURNAL, JOURNAL + ".1")
        with open(JOURNAL, "a", encoding="utf-8") as f:
            f.write(ligne + "\n")
    except OSError:
        pass


def rpc(m, p=None):
    return lc.kodi_rpc(m, p, timeout=20, hote=HOTE)


def base():
    if not os.path.exists(DB):
        return None
    c = sqlite3.connect(DB, timeout=10)
    c.execute("PRAGMA busy_timeout=10000")
    c.row_factory = sqlite3.Row
    return c


def en_lecture():
    return bool(rpc("Player.GetActivePlayers"))


def prendre_verrou():
    try:
        fd = os.open(VERROU, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return False
    os.write(fd, ("%s pid %d %s (état vu demandé dans la page, écritures playcount/lastplayed/resume)\n" % (MARQUE, os.getpid(), time.strftime("%Y-%m-%dT%H:%M:%S"))).encode())
    os.close(fd)
    return True


def lacher_verrou():
    try:
        with open(VERROU) as f:
            if f.read().startswith(MARQUE + " pid "):
                os.remove(VERROU)
    except FileNotFoundError:
        pass


# ---------------------------------------------------------------- cibles
PROPS = ["playcount", "lastplayed", "resume"]


def attribution_tele(show, table):
    """Numéro d'une série sans identifiant TMDb (lot Télé du 26/12) : MÊME calcul que attribution() de series_tele.py (application).
    Lot Fiable : numéro déjà attribué retrouvé par le dossier de la série, puis par son nom actuel ; sinon le calcul d'origine. -> (numéro, clé)."""
    slug = lambda t: re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()).strip("-")
    u = show.get("uniqueid") or {}
    s = "" if str(u.get("tmdb") or "").isdigit() else slug(u.get("station")) or slug(show.get("title") or show.get("label"))
    if not s:
        return 0, ""
    c, ch = "station:" + s, str(show.get("file") or "").rstrip("/")
    x = next((x for x in table if ch and x.get("chemin") == ch), None) or next((x for x in table if x.get("nom") == c), None)
    try:
        if x and 900000000 <= int(x.get("n")) < 999000000 and str(x.get("cle") or "").startswith("station:"):
            return int(x["n"]), x["cle"]
    except (TypeError, ValueError):
        pass
    pris, k, n = {x.get("n") for x in table}, 1, 900000000 + zlib.crc32(c.encode()) % 99000000
    while n in pris:
        k += 1
        n = 900000000 + zlib.crc32(("%s#%d" % (c, k)).encode()) % 99000000
    return n, c


def table_tele():
    """Numéros gardés par l'application ; absente ou illisible : [] (le calcul d'origine s'applique)."""
    try:
        with open(NUMEROS, encoding="utf-8") as f:
            d = json.load(f).get("series")
        return [x for x in d if isinstance(x, dict)] if isinstance(d, list) else []
    except (OSError, ValueError, AttributeError):
        return []


def numero_tele(show, table=None):
    return attribution_tele(show, table_tele() if table is None else table)[0]


def cibles(a):
    """-> [(genre_kodi 'movie'|'episode', id, {playcount, lastplayed, resume}, libellé)] ; [] si le titre n'est pas dans Kodi."""
    t = int(a["tmdb"])
    if a["genre"] == "movie":
        for x in (rpc("VideoLibrary.GetMovies", {"properties": ["uniqueid", "title"] + PROPS}) or {}).get("movies") or []:
            if str((x.get("uniqueid") or {}).get("tmdb")) == str(t):
                return [("movie", x["movieid"], x, x.get("title") or "")]
        return []
    sid, table = None, table_tele() if t >= 900000000 else []
    for x in (rpc("VideoLibrary.GetTVShows", {"properties": ["uniqueid", "title", "file"]}) or {}).get("tvshows") or []:
        if (numero_tele(x, table) if t >= 900000000 else str((x.get("uniqueid") or {}).get("tmdb"))) == (t if t >= 900000000 else str(t)):
            sid = x["tvshowid"]
            break
    if sid is None:
        return []
    eps = (rpc("VideoLibrary.GetEpisodes", {"tvshowid": sid, "properties": ["season", "episode"] + PROPS}) or {}).get("episodes") or []
    out = []
    for e in sorted(eps, key=lambda e: (e.get("season") or 0, e.get("episode") or 0)):
        s, n = int(e.get("season") or 0), int(e.get("episode") or 0)
        if a["portee"] == "serie" and s == 0:
            continue                                     # bonus (saison 0) : jamais touchés par « toute la série »
        if a["portee"] in ("saison", "episode") and s != a["saison"] or a["portee"] == "episode" and n != a["episode"]:
            continue
        out.append(("episode", e["episodeid"], e, "S%02dE%02d" % (s, n)))
    return out


def _etat(x):
    r = x.get("resume") or {}
    return {"playcount": int(x.get("playcount") or 0), "lastplayed": x.get("lastplayed") or "",
            "resume": {"position": float(r.get("position") or 0), "total": float(r.get("total") or 0)}}


def parametres(action, x, avant=None):
    """-> dict des champs à écrire (playcount / lastplayed / resume seulement) ou None si rien à faire."""
    e = _etat(x)
    entame = e["resume"]["position"] > 0
    if action == "vu":
        if e["playcount"] > 0 and not entame:
            return None
        return {"playcount": max(1, e["playcount"]), "lastplayed": time.strftime("%Y-%m-%d %H:%M:%S"), "resume": {"position": 0, "total": 0}}
    if action == "nonvu":
        if e["playcount"] == 0 and not entame:
            return None
        return {"playcount": 0, "lastplayed": "", "resume": {"position": 0, "total": 0}}
    if action == "debut":
        return {"resume": {"position": 0, "total": 0}} if entame else None
    if action == "restaurer":
        if avant is None or (avant["playcount"] == e["playcount"] and avant["resume"]["position"] == e["resume"]["position"]
                             and (avant.get("lastplayed") or "") == e["lastplayed"]):
            return None
        # lastplayed toujours renvoyé (même vide) : sinon Kodi garde la date posée par l'action annulée
        return {"playcount": avant["playcount"], "lastplayed": avant.get("lastplayed") or "",
                "resume": dict(avant["resume"]) if avant["resume"]["position"] > 0 else {"position": 0, "total": 0}}
    return None


def ecrire(genre, kid, p):
    if genre == "movie":
        rpc("VideoLibrary.SetMovieDetails", dict({"movieid": int(kid)}, **p))
        rel = (rpc("VideoLibrary.GetMovieDetails", {"movieid": int(kid), "properties": PROPS}) or {}).get("moviedetails") or {}
    else:
        rpc("VideoLibrary.SetEpisodeDetails", dict({"episodeid": int(kid)}, **p))
        rel = (rpc("VideoLibrary.GetEpisodeDetails", {"episodeid": int(kid), "properties": PROPS}) or {}).get("episodedetails") or {}
    r = _etat(rel)
    ok = True
    if "playcount" in p:
        ok = ok and ((r["playcount"] > 0) == (p["playcount"] > 0))
    if "resume" in p:
        ok = ok and abs(r["resume"]["position"] - float(p["resume"]["position"])) < 2
    if "lastplayed" in p:
        ok = ok and r["lastplayed"] == p["lastplayed"]
    return ok


# ---------------------------------------------------------------- passage
def noter(c, i, **champs):
    c.execute("UPDATE actions SET %s WHERE id=?" % ", ".join("%s=?" % k for k in champs), tuple(champs.values()) + (i,))
    c.commit()


def raison_occupee():
    try:
        if en_lecture():
            return "En attente : lecture en cours sur la télé (pause comprise). Appliqué après la lecture."
    except Exception:
        return "En attente : la télé est éteinte ou injoignable. Appliqué à son retour."
    return "En attente : la télécommande a servi il y a moins de %d s." % IDLE_S


def passe(appliquer):
    c = base()
    if c is None:
        log("aucune file (base absente) : rien à faire") if not appliquer else None
        return 0
    try:
        file_ = [dict(r) for r in c.execute("SELECT * FROM actions WHERE etat='attente' ORDER BY id")]
        if not file_:
            if not appliquer:
                log("file vide : rien à faire")
            return 0
        if os.path.exists(VERROU) and not open(VERROU).read().startswith(MARQUE + " pid "):
            m = "En attente : la box est occupée par une autre tâche de la station."
            log("KODI-VERROU tenu par un autre travail : %d action(s) attendent" % len(file_))
            if appliquer:
                for a in file_:
                    noter(c, a["id"], message=m)
            return 0
        if not lc.kodi_libre(IDLE_S, hote=HOTE):
            m = raison_occupee()
            log("box pas libre (%s) : %d action(s) restent en file" % (m, len(file_)))
            if appliquer:
                for a in file_:
                    noter(c, a["id"], message=m)
            return 0
        if not appliquer:
            for a in file_:
                cs = cibles(a)
                av = {str(k): v for k, v in json.loads(a["avant"] or "{}").items()}
                n = [(g, k, lib, parametres(a["action"], x, av.get(str(k)))) for g, k, x, lib in cs]
                n = [x for x in n if x[3]]
                log("#%d %s %s:%s %s : %d élément(s) dans Kodi, %d écriture(s) : %s" % (a["id"], a["action"], a["genre"], a["tmdb"], a["portee"], len(cs), len(n),
                    "; ".join("%s %s" % (lib, json.dumps(p, ensure_ascii=False)) for g, k, lib, p in n[:6]) + (" …" if len(n) > 6 else "")))
            return 0
        if not prendre_verrou():
            log("KODI-VERROU pris par un autre travail à l'instant : rien écrit")
            if appliquer:
                for a in file_:
                    noter(c, a["id"], message="En attente : la box est occupée par une autre tâche de la station.")
            return 0
        ecrites = 0
        try:
            for a in file_:
                try:
                    cs = cibles(a)
                except (OSError, lc.KodiErreur) as e:
                    noter(c, a["id"], message="En attente : la télé ne répond pas. Appliqué à son retour.")
                    log("#%d : lecture de Kodi impossible (%s) : reste en file" % (a["id"], type(e).__name__))
                    break
                if not cs:
                    noter(c, a["id"], etat="echec", fait_quand=int(time.time()),
                          message="Ce titre n'est pas dans la bibliothèque de la télé : rien n'a été changé.")
                    log("#%d %s:%s absent de Kodi : rien écrit" % (a["id"], a["genre"], a["tmdb"]))
                    continue
                avant = json.loads(a["avant"] or "{}")
                ref = {}
                if a["action"] == "restaurer":
                    r = c.execute("SELECT avant FROM actions WHERE id=?", (a["ref"],)).fetchone()
                    ref = json.loads((r and r["avant"]) or "{}")
                n_ok = n_ko = 0
                interrompu = False
                for g, kid, x, lib in cs:
                    p = parametres(a["action"], x, ref.get(str(kid)) if a["action"] == "restaurer" else None)
                    if not p:
                        continue
                    if ecrites >= MAX_ECRITURES or en_lecture():
                        interrompu = True
                        break
                    avant.setdefault(str(kid), _etat(x))     # état d'origine, gardé même si l'action reprend en plusieurs passages
                    noter(c, a["id"], avant=json.dumps(avant))
                    try:
                        ok = ecrire(g, kid, p)
                    except (OSError, lc.KodiErreur) as e:
                        log("#%d %s : écriture refusée ou télé muette (%s)" % (a["id"], lib, str(e)[:120]))
                        interrompu = True
                        break
                    ecrites += 1
                    n_ok += ok
                    n_ko += not ok
                    log("#%d %s %s (%s id %s) : %s" % (a["id"], a["action"], lib, g, kid, "vérifié" if ok else "NON confirmé"))
                if interrompu:
                    noter(c, a["id"], message="En attente : une lecture a démarré, la suite sera appliquée après.")
                    log("#%d interrompu (lecture démarrée ou plafond) : la suite au prochain passage" % a["id"])
                    break
                quoi = "%d élément%s" % (n_ok, "s" if n_ok > 1 else "") if n_ok else "rien à changer (déjà dans cet état)"
                noter(c, a["id"], etat="faite" if not n_ko else "echec", fait_quand=int(time.time()),
                      message=("Fait sur la télé : %s." % quoi) if not n_ko else ("%d écriture(s) non confirmée(s) par la télé." % n_ko))
        finally:
            lacher_verrou()
        return 0
    finally:
        c.close()
        for suf in ("", "-journal"):
            try:
                os.chown(DB + suf, 985, 966)       # utilisateur « media » : le conteneur doit pouvoir réécrire la base
            except OSError:
                pass


def etat():
    c = base()
    if c is None:
        print("aucune file")
        return
    try:
        for r in c.execute("SELECT id, datetime(quand,'unixepoch','localtime'), genre, tmdb, portee, saison, episode, action, etat, message FROM actions ORDER BY id DESC LIMIT 20"):
            print(tuple(r))
        print("en attente :", c.execute("SELECT COUNT(*) FROM actions WHERE etat='attente'").fetchone()[0])
    finally:
        c.close()


def retour():
    os.system("systemctl disable --now media-vus.path media-vus.timer")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["--simuler"]:
        sys.exit(passe(False))
    if a == ["--appliquer"]:
        sys.exit(passe(True))
    if a == ["--etat"]:
        etat()
    elif a == ["--retour"]:
        retour()
    else:
        print(__doc__)
        sys.exit(2)
