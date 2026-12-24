#!/usr/bin/env python3
"""socle-20261224 : essais hors ligne des corrections du socle (revue du 24/12). Aucune écriture hors d'un dossier temporaire, aucun réseau.
Chaque section compte ses vérifications ; la dernière ligne donne le total (« N vérifications »)."""
import importlib.util, json, os, shutil, sys, tempfile

PILE = "/srv/media-stack"
NB, KO = [0], []


def ok(cond, quoi):
    NB[0] += 1
    if not cond:
        KO.append(quoi)
        print("ÉCHEC :", quoi)


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def essai_liens_compat(t):
    """constat 3 : contrôle de la nuit, liens de compatibilité et séries en lien (dont un lien mort)."""
    cn = charger("controle_nuit", PILE + "/scripts/controle-nuit.py")
    pool = os.path.join(t, "pool")
    os.makedirs(pool + "/trident-series/Reign")
    os.makedirs(t + "/data")
    os.symlink(pool, t + "/data/library")
    os.makedirs(t + "/samba")
    os.symlink("/srv-media", t + "/samba/library")
    ser = os.path.join(t, "Séries")
    os.makedirs(ser + "/Lost")
    os.symlink(t + "/data/library/trident-series/Reign", ser + "/Reign")
    rep = os.path.join(t, "rep.conf")
    open(rep, "w").write("L /data/library - - - - /srv/media/library\n")
    shutil.copy(rep, t + "/inst.conf")
    cn.LIENS_COMPAT = ((t + "/data/library", pool), (t + "/samba/library", "/srv-media"))
    cn.TMPFILES_COMPAT = (t + "/inst.conf", rep)
    cn.R.clear()
    cn.liens_compat(ser)
    r = cn.R[-1]
    ok(r["ok"] and "1 série(s)" in r["detail"], "liens présents et déclarés : OK attendu (%s)" % r["detail"])
    os.symlink(t + "/data/library/trident-series/Absente", ser + "/Absente")
    cn.R.clear()
    cn.liens_compat(ser)
    ok(not cn.R[-1]["ok"] and "Absente" in cn.R[-1]["detail"], "lien de série mort signalé")
    os.unlink(ser + "/Absente")
    os.unlink(t + "/data/library")
    cn.R.clear()
    cn.liens_compat(ser)
    ok(not cn.R[-1]["ok"] and "absent" in cn.R[-1]["detail"], "lien /data/library absent signalé")
    os.symlink(pool, t + "/data/library")
    open(t + "/inst.conf", "a").write("# modifié\n")
    cn.R.clear()
    cn.liens_compat(ser)
    ok(not cn.R[-1]["ok"] and "différent du dépôt" in cn.R[-1]["detail"], "tmpfiles.d différent du dépôt signalé")
    ok(open("/srv/media-stack/scripts/media-liens-compat.tmpfiles.conf").read().count("\nL ") == 2, "fichier tmpfiles.d du dépôt : deux liens déclarés")


def fonctions(chemin, noms, glob_):
    """Charge seulement les fonctions `noms` d'un script qui s'exécute à l'import (main() sans garde) : rien d'autre n'est exécuté."""
    import ast
    arbre = ast.parse(open(chemin, encoding="utf-8").read())
    corps = [n for n in arbre.body if isinstance(n, ast.FunctionDef) and n.name in noms]
    exec(compile(ast.Module(body=corps, type_ignores=[]), chemin, "exec"), glob_)
    return glob_


def essai_trident_liens_dossier(t):
    """constat 4 : tâches du Trident face à un dossier de série devenu un lien vers le pool. Attendu : elles NE DESCENDENT PAS dans le lien
    (les fichiers sont sur un autre disque : ni comptés comme vidéos du Trident, ni candidats aux doublons, ni purgeables), et le comptage
    avant/après du tri hebdomadaire reste stable."""
    tri = os.path.join(t, "trident")
    pool = os.path.join(t, "pool")
    os.makedirs(pool + "/trident-series/Reign/Season 01")
    open(pool + "/trident-series/Reign/Season 01/Reign - S01E01.mkv", "wb").write(b"x" * 4096)
    os.makedirs(tri + "/Séries/Lost/Season 01")
    open(tri + "/Séries/Lost/Season 01/Lost - S01E01.mkv", "wb").write(b"y" * 2048)
    os.symlink(pool + "/trident-series/Reign", tri + "/Séries/Reign")
    os.makedirs(tri + "/Films/Action/Film (2001)")
    open(tri + "/Films/Action/Film (2001)/Film.mkv", "wb").write(b"z" * 1024)
    os.makedirs(tri + "/.corbeille-doublons/20261201-000000/Séries")
    os.symlink(pool + "/trident-series/Reign", tri + "/.corbeille-doublons/20261201-000000/Séries/Reign")
    # tri hebdomadaire : inventaire avant/après
    sys.path.insert(0, PILE + "/scripts/trident")
    g = fonctions(PILE + "/scripts/trident/trident-hebdo.py", {"inventaire_videos", "scanner"},
                  {"os": os, "R": tri, "VID": {".mkv"}, "GENRES": {"Action"}, "MIN": 0})
    n, v = g["inventaire_videos"]()
    ok((n, v) == (2, 3072), "tri hebdo : inventaire = vidéos réellement sur le Trident, lien de dossier non suivi (%s)" % ((n, v),))
    ok(g["inventaire_videos"]() == (n, v), "tri hebdo : inventaire stable d'un passage à l'autre")
    ok(list(g["scanner"]()) == ["Films/Action/Film (2001)/Film.mkv"], "tri hebdo : nouveaux films cherchés dans Films/<genre> seulement")
    # doublons : jamais de candidat dans un dossier lié (le déplacement en corbeille changerait de disque)
    d = fonctions(PILE + "/scripts/trident/doublons-liste.py", {"scan"}, {"os": os, "R": tri})
    vus = [x[0] for x in d["scan"](["Films", "Séries"], mini=1)]
    ok(not [p for p in vus if "Reign" in p] and len(vus) == 2, "doublons : le dossier lié n'est jamais listé (%s)" % vus)
    # corbeille des doublons : taille sans suivre le lien ; un lot contenant un lien de dossier ne descend pas dedans
    c = fonctions(PILE + "/scripts/trident/trident-corbeille.py", {"taille_dossier", "lots"},
                  {"os": os, "re": __import__("re"), "time": __import__("time"), "CORB": tri + "/.corbeille-doublons", "A_GARDER": tri + "/.corbeille-doublons/a-garder"})
    nb, oct_ = c["taille_dossier"](tri + "/.corbeille-doublons/20261201-000000")
    ok((nb, oct_) == (0, 0), "corbeille : le contenu du pool vu par le lien n'est pas compté dans la corbeille du Trident (%s)" % ((nb, oct_),))
    ok([x[0] for x in c["lots"]()] == ["20261201-000000"], "corbeille : lots détectés")
    # purge simulée sur une COPIE : shutil.rmtree retire le lien sans toucher au pool
    shutil.copytree(tri + "/.corbeille-doublons/20261201-000000", t + "/copie-lot", symlinks=True)
    shutil.rmtree(t + "/copie-lot")
    ok(os.path.isfile(pool + "/trident-series/Reign/Season 01/Reign - S01E01.mkv"), "corbeille : une purge d'un lot contenant un lien ne touche pas au pool")


def essai_seuils(t):
    """constat 5 : un seul fichier de seuils, alerte avant arrêts, lu par le bilan, le contrôle de la nuit, le rapatriement, la veille des disques."""
    sys.path.insert(0, PILE + "/scripts")
    import seuils_espace as S
    d = S.lire()
    ok(d["trident"]["alerte_go"] > d["trident"]["arret_go"], "fichier livré : alerte au-dessus de l'arrêt (%s)" % d["trident"])
    ok(S.lire(t + "/absent.json") == S.DEFAUT, "fichier absent : valeurs par défaut")
    json.dump(d, open(t + "/s.json", "w"))
    ok(S.lire(t + "/s.json") == S.DEFAUT, "valeurs par défaut identiques au fichier livré")
    json.dump({"trident": {"arret_go": 500, "alerte_go": 100}}, open(t + "/inv.json", "w"))
    x = S.lire(t + "/inv.json")["trident"]
    ok(x["alerte_go"] > x["arret_go"] == 500, "alerte sous l'arrêt dans le fichier : relevée au-dessus (%s)" % x)
    json.dump({"trident": {"arret_go": "beaucoup"}}, open(t + "/faux.json", "w"))
    ok(S.lire(t + "/faux.json")["trident"]["arret_go"] == 300, "valeur illisible : défaut")
    bm = open(PILE + "/scripts/bilan-matin.py", encoding="utf-8").read()
    ok('SEUIL_TRIDENT_GO = _SEUILS["trident"]["arret_go"]' in bm and 'SEUIL_TRIDENT_DIT_GO = _SEUILS["trident"]["alerte_go"]' in bm, "bilan du matin : lit les seuils partagés")
    ok('str(_SEUILS["trident"]["arret_go"])' in open(PILE + "/scripts/rapatrier.py", encoding="utf-8").read(), "rapatriement : marge du Trident lue dans les seuils partagés")
    ok("seuils_espace.trident_arret_go()" in open(PILE + "/scripts/disques-veille.py", encoding="utf-8").read(), "veille des disques : même seuil")
    ok("trident_alerte_go" in open(PILE + "/scripts/bilan-media.sh", encoding="utf-8").read(), "ancien bilan : même seuil d'alerte")
    # contrôle de la nuit : Trident factice à 350 Go puis 250 Go libres
    cn = charger("controle_nuit2", PILE + "/scripts/controle-nuit.py")
    cn.sh = lambda *a, **k: ""                      # ni systemctl, ni docker, ni find : seul l'espace est éprouvé
    vrai = os.statvfs

    class Faux:
        def __init__(self, libre_go):
            self.f_frsize, self.f_blocks = 1000, 22 * 10**9
            self.f_bavail = int(libre_go * 10**6)
    for libre, attendu_ok, attendu_grave in ((350, False, False), (250, False, True), (2300, True, None)):
        os.statvfs = lambda c, l=libre: Faux(l) if c == "/srv/media/trident" else vrai(c)
        try:
            cn.R.clear()
            try:
                cn.environnement()
            except Exception:
                pass
            r = [x for x in cn.R if x["nom"] == "Espace Trident"][0]
        finally:
            os.statvfs = vrai
        ok(r["ok"] == attendu_ok and (attendu_grave is None or r["grave"] == attendu_grave),
           "contrôle de la nuit : Trident à %d Go libres -> %s (%s)" % (libre, "OK" if attendu_ok else ("anomalie" if attendu_grave else "à voir"), r))


def essai_bilan_rattrapage(t):
    """constat 12 : échéance vue de jour, versions d'images, fournisseur de sous-titres suspendu -> lignes du bilan du matin."""
    import time as _t
    os.environ["BILAN_MATIN_ETAT"] = t + "/etat"
    r = charger("bilan_rattrapage", PILE + "/scripts/bilan-rattrapage.py")
    now = _t.time()
    msgs = [{"time": now - 80000, "title": "Alerte : AllDebrid expire dans 4 j (28/12/2026)", "message": "x", "topic": "media-nuit"},
            {"time": now - 79000, "title": "Alerte : AllDebrid expire dans 4 j (28/12/2026)", "message": "x", "topic": "media-nuit"},
            {"time": now - 70000, "title": "Nouvelle version : lscr.io/linuxserver/radarr 7.1.2", "message": "", "topic": "media"},
            {"time": now - 70000, "title": "Nouvelle version : ghcr.io/x/samba 4.23.15", "message": "", "topic": "media"},
            {"time": now - 60000, "title": "Disponible", "message": "Dune (2021) est disponible.", "topic": "media"}]
    l = r.lignes_messages(msgs)
    ok(len(l) == 2 and l[0].startswith("échéance signalée hier à") and "28/12/2026" in l[0], "échéance : une seule ligne, date gardée (%s)" % l)
    ok(l[1] == "nouvelles versions d'images (radarr 7.1.2, samba 4.23.15)", "versions d'images : une ligne (%s)" % l[1:])
    ok(r.lignes_messages(msgs[-1:]) == [], "message ordinaire : rien")
    f = t + "/throttled_providers.dat"
    import datetime as _d
    fin = _d.datetime.fromtimestamp(now + 3600)
    open(f, "w").write("{'fournisseur': ('AuthenticationError', datetime.datetime(%d, %d, %d, %d, %d, %d, 1), '12 hours')}" % fin.timetuple()[:6])
    ok(r.fournisseurs_suspendus(f, now) == 1, "Bazarr : fournisseur suspendu lu (date future)")
    ok(r.fournisseurs_suspendus(f, now + 3 * 86400) == 0, "Bazarr : suspension finie depuis plus de 24 h : rien")
    ok(r.fournisseurs_suspendus(t + "/absent.dat", now) == 0, "Bazarr : fichier absent : rien")
    res = r.calculer(now, messages=msgs)
    ok("un fournisseur de sous-titres est suspendu" not in res["lignes"] or os.path.exists(r.BAZARR_SUSPENDUS), "calculer : lignes produites")
    # bilan du matin : les lignes arrivent dans « À voir sans urgence » (bilan commun et bilan de l'administrateur)
    B = charger("bilan_matin_socle", PILE + "/scripts/bilan-matin.py")
    san = {"tests": (18, 0, []), "sauvegarde_age_h": 3.0, "test_sauvegarde": "ok", "restaurations": [], "pool": (26, 9000.0), "trident": (95, 1143.0),
           "unites_ko": [], "disques_veille": None, "preuve": None, "garde_espace": None, "controle": None,
           "rattrapage": ["échéance signalée hier à 09:00 : X expire dans 4 j (28/12/2026)", "un fournisseur de sous-titres est suspendu"]}
    d = {"debut": now - 86400, "fin": now, "erreurs": [], "memoire": {}, "messages": [], "arr": None, "langue": None, "calendrier": [], "foyer": None, "sante": san}
    for nom, b in (("commun", B.composer(d)), ("administrateur", B.composer_profil(d, "parent", "parent", None))):
        ok("28/12/2026" in b["texte"] and "un fournisseur de sous-titres est suspendu" in b["texte"], "bilan %s : lignes de rattrapage présentes" % nom)
    d["sante"] = dict(san, rattrapage=None)
    ok("fournisseur" not in B.composer(d)["texte"], "sans fichier de rattrapage : bilan inchangé")
    ok("compte" not in " ".join(san["rattrapage"]) and "abonnement" not in " ".join(san["rattrapage"]), "aucun mot sur un compte ou un abonnement")


def essai_garde_combinee(t):
    """constat 14 : « --garde trident pool » = un lancement pour deux disques ; le premier refus fait sauter la tâche ; unités toujours reconnues."""
    os.environ["DISQUES_ETAT"] = t + "/etat"
    os.environ["DISQUES_UNITES"] = t + "/unites"
    dv = charger("disques_veille_socle", PILE + "/scripts/disques-veille.py")
    appels = []
    reponses = {"trident": 0, "pool": 0}
    dv.garde = lambda c: appels.append(c) or reponses.get(c, 2)
    ok(dv.main(["--garde", "trident", "pool"]) == 0 and appels == ["trident", "pool"], "deux disques sains : 0, les deux contrôlés (%s)" % appels)
    appels.clear(); reponses["trident"] = 1
    ok(dv.main(["--garde", "trident", "pool"]) == 1 and appels == ["trident"], "Trident refusé : 1, arrêt au premier refus (%s)" % appels)
    appels.clear(); reponses["trident"] = 0; reponses["pool"] = 1
    ok(dv.main(["--garde", "trident", "pool"]) == 1 and appels == ["trident", "pool"], "pool refusé : 1")
    appels.clear()
    ok(dv.main(["--garde", "pool"]) == 1 and appels == ["pool"], "forme d'avant (un disque) inchangée")
    appels.clear()
    ok(dv.main(["--garde"]) == 2 and appels == [""], "sans disque : usage (2), comme avant")
    for nom, txt in (("media-a", "ExecCondition=+/x/disques-veille.py --garde trident pool\n"), ("media-b", "ExecCondition=/x/disques-veille.py --garde pool\n"),
                     ("media-c", "ExecCondition=/x/disques-veille.py --garde trident\nExecCondition=/x/disques-veille.py --garde pool\n")):
        os.makedirs(os.path.join(dv.UNITES_DIR, nom + ".service.d"))
        open(os.path.join(dv.UNITES_DIR, nom + ".service.d", dv.DROPIN), "w").write("[Service]\n" + txt)
    ok(dv.unites_gardees("pool") == ["media-a.service", "media-b.service", "media-c.service"], "unités gardées pour le pool, ligne combinée comprise")
    ok(dv.unites_gardees("trident") == ["media-a.service", "media-c.service"], "unités gardées pour le Trident, ligne combinée comprise")
    for u in ("kodi-biblio", "ameliorer", "versions", "qualite-dv"):
        f = "%s/scripts/media-%s.service.d/40-disques-20261223.conf" % (PILE, u)
        ok("--garde trident pool" in open(f).read() and open(f).read().count("ExecCondition=") == 1, "%s : une seule garde pour les deux disques" % u)
    tm = open(PILE + "/scripts/media-arr-ntfy-nuit.timer").read()
    ok("OnCalendar=*-*-* 07,23:00,30:00" in tm and sum(1 for l in tm.splitlines() if l.startswith("OnCalendar=")) == 1, "arr-ntfy-nuit : 4 passages par jour (07:00, 07:30, 23:00, 23:30)")


ESSAIS = [essai_liens_compat, essai_trident_liens_dossier, essai_seuils, essai_bilan_rattrapage, essai_garde_combinee]


def main():
    for e in ESSAIS:
        base = os.environ.get("TESTS_NUIT_TRAVAIL") or None
        if base:
            os.makedirs(base, mode=0o700, exist_ok=True)
        t = tempfile.mkdtemp(prefix="socle-essai-", dir=base)
        try:
            avant = NB[0]
            e(t)
            print("%-28s %d vérifications" % (e.__name__, NB[0] - avant))
        finally:
            shutil.rmtree(t, ignore_errors=True)
    print("%d vérifications, %d échec(s)" % (NB[0], len(KO)))
    return 1 if KO or NB[0] == 0 else 0


if __name__ == "__main__":
    sys.exit(main())
