#!/usr/bin/env python3
"""films-retour.py : retour arrière, film par film, des 4 films incomplets remplacés par « Meilleure qualité » (sante-fichiers-20261224, 24/12).
La nouvelle version (lien vers le débrideur) et sa .nfo sont rangées dans la corbeille (/srv/media/library/.corbeille/radarr/retours-sante/<date>/),
l'ancienne version et ses fichiers (.srt, .nfo) sont remis depuis la corbeille de Radarr, le profil et la surveillance d'avant sont remis
(copie Radarr d'avant : /var/lib/autre-service/sauvegardes/sante-fichiers-20261224/films-incomplets/radarr-<id>-avant.json), puis nouvelle analyse.
Aucune suppression.

usage : python3 -I films-retour.py --simuler <radarrId>     montre ce qui serait fait
        python3 -I films-retour.py --appliquer <radarrId>   le fait
(ids : 1052 V pour Vendetta, 1054 Le Pacte des loups, 1047 Les Enfants du Paradis ; 760 n'a pas été remplacé)"""
import glob, json, os, shutil, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, "/srv/media-stack/scripts/qualite")
SAUV = "/var/lib/autre-service/sauvegardes/sante-fichiers-20261224/films-incomplets"
CORB = "/srv/media/library/.corbeille/radarr"
HOTE = (("/data/trident/films", "/srv/media/trident/Films"), ("/data/library", "/srv/media/library"))


def hote(p):
    for c, h in HOTE:
        if p.startswith(c + "/"):
            return h + p[len(c):]
    return p


def plan(avant, actuel):
    """-> (à ranger [(src, dest)], à remettre [(src, dest)])."""
    dossier = hote(avant["path"])
    nom_av = os.path.splitext(os.path.basename(avant["movieFile"]["path"]))[0]
    lot = os.path.join(CORB, "retours-sante", time.strftime("%Y%m%d-%H%M%S"), os.path.basename(dossier))
    ranger = []
    if actuel.get("hasFile") and actuel["movieFile"]["path"] != avant["movieFile"]["path"]:
        base = os.path.splitext(hote(actuel["movieFile"]["path"]))[0]
        for f in glob.glob(glob.escape(base) + ".*"):
            ranger.append((f, os.path.join(lot, os.path.basename(f))))
    remettre = [(f, os.path.join(dossier, os.path.basename(f)))
                for f in sorted(glob.glob(os.path.join(glob.escape(os.path.join(CORB, os.path.basename(dossier))), glob.escape(nom_av) + ".*")))]
    return ranger, remettre


def main(a):
    if len(a) != 2 or a[0] not in ("--simuler", "--appliquer") or not a[1].isdigit():
        print(__doc__)
        return 2
    import qualite_lib as Q
    rid = int(a[1])
    avant = json.load(open("%s/radarr-%d-avant.json" % (SAUV, rid)))
    r = Q.Arr("radarr")
    actuel = r("GET", "/movie/%d" % rid)
    ranger, remettre = plan(avant, actuel)
    print("« %s » : profil %s -> %s, surveillé %s -> %s" % (avant["title"], actuel["qualityProfileId"], avant["qualityProfileId"], actuel["monitored"], avant["monitored"]))
    for s, d in ranger:
        print("  nouvelle version rangée : %s -> %s" % (s, d))
    for s, d in remettre:
        print("  ancienne version remise : %s -> %s" % (s, d))
    if not any(os.path.splitext(s)[1].lower() in (".mkv", ".avi", ".m2ts", ".mp4") for s, _ in remettre):
        print("  ancienne vidéo absente de la corbeille : rien n'est fait")
        return 1
    if a[0] == "--simuler":
        print("  (simulation : rien n'est fait)")
        return 0
    for s, d in ranger:
        os.makedirs(os.path.dirname(d), exist_ok=True)
        shutil.move(s, d)
    for s, d in remettre:
        if os.path.exists(d):
            print("  déjà en place : %s" % d)
            continue
        shutil.move(s, d)
    m = r("GET", "/movie/%d" % rid)
    m["qualityProfileId"], m["monitored"] = avant["qualityProfileId"], avant["monitored"]
    r("PUT", "/movie/%d" % rid, m)
    r("POST", "/command", {"name": "RescanMovie", "movieId": rid})
    print("  fait : nouvelle analyse demandée à Radarr")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
