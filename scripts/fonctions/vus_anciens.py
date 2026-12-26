#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vus_anciens.py : « vu » d'avant le journal (chantier fonctions-20261225), EN LECTURE SEULE.

Lit la sauvegarde locale la plus récente de la box (/srv/media/library/.sauvegardes-box/box-*.tar.zst, déjà sur la station : aucune
requête vers la box), en extrait seulement les bases vidéo de Kodi (MyVideos*.db, profils « Master » et « home ») dans un dossier
temporaire privé, et relève les films et épisodes commencés (« entames », pwa-verif-20261226) et marqués lus (playCount > 0) avec leur tmdb et la date de dernière lecture (quand, et t en
epoch), plus « ids_series » {tvdb: tmdb}, qui complète les séries que Sonarr connaît sans identifiant TMDb.
Le profil « Enfants » de Kodi n'est pas lu. Sortie : /var/lib/media-fonctions/vus-anciens.json, relu par fonctions_commun.Vus
(attribution au propriétaire du titre, comme le relevé de la TV). L'archive n'est jamais modifiée.

usage : vus_anciens.py --simuler | --appliquer | --retour
"""
import glob, json, os, re, shutil, sqlite3, subprocess, sys, tarfile, tempfile, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fonctions_commun as F  # noqa: E402

SAUVEGARDES_BOX = os.environ.get("FONCTIONS_SAUVEGARDES_BOX", "/srv/media/library/.sauvegardes-box")
SORTIE = os.path.join(F.ETAT, "vus-anciens.json")
PROFILS = {"storage/.kodi/userdata/Database/": "master", "storage/.kodi/userdata/profiles/home/Database/": "home"}


def epoch(q):
    try:
        return int(time.mktime(time.strptime(q or "", "%Y-%m-%d %H:%M:%S")))
    except (ValueError, OverflowError):
        return None


def extraire(src, tmp):
    """Copie les seules bases vidéo des deux profils dans tmp -> {profil: chemin de la plus récente}. Lecture au fil de l'eau par Python :
    « tar -x » remet le propriétaire et les droits de la box, ce que le bac à sable de l'unité peut refuser sans rien dire
    (coherence-20261225 : le relevé du calcul était vide alors que 86 épisodes sont dans la sauvegarde)."""
    trouves = {}
    z = subprocess.Popen(["zstd", "-dcq", src], stdout=subprocess.PIPE)
    try:
        with tarfile.open(fileobj=z.stdout, mode="r|") as t:
            for m in t:
                d, n = os.path.split(m.name.removeprefix("./"))
                g = re.fullmatch(r"MyVideos(\d+)\.db", n)
                if m.isfile() and g and d + "/" in PROFILS:
                    nom = PROFILS[d + "/"]
                    if nom not in trouves or int(g.group(1)) > trouves[nom][0]:
                        ch = os.path.join(tmp, "%s-%s" % (nom, n))
                        with open(ch, "wb") as f:
                            shutil.copyfileobj(t.extractfile(m), f)
                        trouves[nom] = (int(g.group(1)), ch)
    finally:
        z.stdout.close()
        z.wait()
    return {k: v[1] for k, v in trouves.items()}


def ids_series(db):
    """{tvdb: tmdb} des séries de la télé (un identifiant TMDb égal au TVDB est une erreur de la base : écarté)."""
    c = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
    r = {str(a): int(b) for a, b in c.execute("select a.value, b.value from uniqueid a join uniqueid b on b.media_id = a.media_id and b.media_type = 'tvshow' "
                                             "and b.type = 'tmdb' where a.media_type = 'tvshow' and a.type = 'tvdb'")
         if str(a).isdigit() and str(b).isdigit() and str(a) != str(b)}
    c.close()
    return r


def entames(db):
    """pwa-verif-20261226 : films et épisodes commencés (point de reprise de la télé, table bookmark, type 1), avec leur date, leur position et leur durée.
    Base sans cette table : aucun."""
    c = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
    marque = ("from bookmark b join files f on f.idFile = b.idFile ", " where b.type = 1 and b.timeInSeconds > 0 and b.totalTimeInSeconds > 0")
    out = []
    try:
        for n, t, p, d, q in c.execute("select m.c00, u.value, b.timeInSeconds, b.totalTimeInSeconds, f.lastPlayed " + marque[0] + "join movie m on m.idFile = b.idFile "
                                       "join uniqueid u on u.media_id = m.idMovie and u.media_type = 'movie' and u.type = 'tmdb'" + marque[1]):
            if str(t).isdigit() and epoch(q):
                out.append({"tmdb": int(t), "titre": n, "pos": int(p), "duree": int(d), "t": epoch(q)})
        for n, t, s, e, p, d, q in c.execute("select t.c00, u.value, e.c12, e.c13, b.timeInSeconds, b.totalTimeInSeconds, f.lastPlayed " + marque[0] +
                                             "join episode e on e.idFile = b.idFile join tvshow t on t.idShow = e.idShow "
                                             "join uniqueid u on u.media_id = t.idShow and u.media_type = 'tvshow' and u.type = 'tmdb'" + marque[1]):
            if str(t).isdigit() and str(s).isdigit() and str(e).isdigit() and epoch(q):
                out.append({"tmdb_serie": int(t), "titre": n, "s": int(s), "e": int(e), "pos": int(p), "duree": int(d), "t": epoch(q)})
    except sqlite3.OperationalError:
        pass
    c.close()
    return out


def sans_date(films, eps, ents):
    """Un titre lu puis recommencé : la télé n'a qu'une date, celle de l'interruption. Elle ne date pas le « vu », qui reste donc sans date
    (le journal, lui, garde la vraie) ; sinon un revisionnage ne serait jamais prouvé."""
    dates = {(x.get("tmdb_serie") or x.get("tmdb"), x.get("s"), x.get("e")): x["t"] for x in ents}
    for x in films + eps:
        if dates.get((x.get("tmdb_serie") or x.get("tmdb"), x.get("s"), x.get("e"))) == x["t"] and x["t"]:
            x.update(quand="", t=None)


def relever(db):
    c = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
    films = [{"tmdb": int(t), "titre": n, "quand": (q or "")[:10], "t": epoch(q)} for n, t, q in c.execute(
        "select m.c00, u.value, f.lastPlayed from movie m join files f on f.idFile = m.idFile join uniqueid u on u.media_id = m.idMovie "
        "and u.media_type = 'movie' and u.type = 'tmdb' where f.playCount > 0") if str(t).isdigit()]
    eps = [{"tmdb_serie": int(t), "serie": n, "s": int(s), "e": int(e), "quand": (q or "")[:10], "t": epoch(q)} for n, t, s, e, q in c.execute(
        "select t.c00, u.value, e.c12, e.c13, f.lastPlayed from episode e join files f on f.idFile = e.idFile join tvshow t on t.idShow = e.idShow "
        "join uniqueid u on u.media_id = t.idShow and u.media_type = 'tvshow' and u.type = 'tmdb' where f.playCount > 0")
        if str(t).isdigit() and str(s).isdigit() and str(e).isdigit()]
    c.close()
    return films, eps


def main(a):
    mode = a[0] if a else ""
    if mode not in ("--simuler", "--appliquer", "--retour"):
        print("usage : vus_anciens.py --simuler | --appliquer | --retour", file=sys.stderr)
        return 2
    if mode == "--retour":
        if os.path.exists(SORTIE):
            os.remove(SORTIE)       # fichier dérivé ; l'archive de la box reste intacte
        print("vus-anciens.json retiré")
        return 0
    arch = sorted(glob.glob(os.path.join(SAUVEGARDES_BOX, "box-*.tar.zst")))
    if not arch:
        print("aucune sauvegarde de la box")
        return 0
    src = arch[-1]
    tmp = tempfile.mkdtemp(prefix="vus-anciens-")
    os.chmod(tmp, 0o700)
    try:
        out = {"source": os.path.basename(src), "maj": int(F.maintenant()), "profils": {}, "ids_series": {}}
        dbs = extraire(src, tmp)
        for nom in PROFILS.values():             # « home » en dernier : ses identifiants l'emportent
            if nom in dbs:
                f, e = relever(dbs[nom])
                en = entames(dbs[nom])
                sans_date(f, e, en)
                out["profils"][nom] = {"films": f, "episodes": e, "entames": en}
                out["ids_series"].update(ids_series(dbs[nom]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for nom, x in out["profils"].items():
        print("%s : %d films, %d épisodes marqués lus" % (nom, len(x["films"]), len(x["episodes"])))
    if not out["profils"]:                       # jamais écraser un bon relevé par un relevé vide
        print("<4>AUCUNE base vidéo lue dans %s : relevé précédent gardé" % os.path.basename(src), file=sys.stderr)
        return 0
    if mode == "--appliquer":
        os.makedirs(F.ETAT, exist_ok=True)
        with open(SORTIE + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False)
        os.chmod(SORTIE + ".tmp", 0o640)
        os.replace(SORTIE + ".tmp", SORTIE)
        print("écrit :", SORTIE)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
