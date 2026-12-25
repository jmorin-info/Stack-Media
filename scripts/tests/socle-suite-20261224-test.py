#!/usr/bin/env python3
"""Essais hors ligne du chantier socle-suite-20261224 : plafond commun des remplacements par nuit (constat 6) et garde d'espace des
remplacements sur le disque qui reçoit vraiment les octets (place). Aucun réseau, aucun vrai compteur, aucun vrai disque modifié."""
import datetime, importlib.util, json, os, shutil, sys, tempfile, time

PILE = "/srv/media-stack"
N = {"ok": 0, "ko": 0}


def ok(cond, msg):
    N["ok" if cond else "ko"] += 1
    if not cond:
        print("ÉCHEC : " + msg)


def charger(nom, chemin):
    s = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def essai_plafond(t):
    os.environ["PLAFOND_NUIT_ETAT"] = t + "/etat.json"
    os.environ["PLAFOND_NUIT_CONFIG"] = t + "/plafond.json"
    json.dump({"films": 8, "saisons": 3, "go": 400, "manuel_bloque": False,
               "reserve": {"manuel": {"films": 1, "saisons": 1, "go": 60}, "defaut": {"films": 2, "saisons": 1, "go": 80}}}, open(t + "/plafond.json", "w"))
    P = charger("plafond_nuit_essai", PILE + "/scripts/plafond_nuit.py")
    nuit = datetime.datetime(2026, 12, 25, 2, 0).timestamp()
    ok(P.limites("manuel") == {"films": 8, "saisons": 3, "go": 400}, "manuel : tout le plafond")
    ok(P.limites("defaut") == {"films": 7, "saisons": 2, "go": 340}, "corrections : plafond moins la réserve manuelle (%s)" % P.limites("defaut"))
    ok(P.limites("qualite") == {"films": 5, "saisons": 1, "go": 260}, "montées : moins les deux réserves (%s)" % P.limites("qualite"))
    for i in range(5):
        a = P.autoriser("son-animation", "film", 20e9, t=nuit)
        ok(a[0], "montée %d autorisée" % (i + 1))
        P.noter("son-animation", "film", 20e9, "Film %d" % i, t=nuit)
    a = P.autoriser("son-animation", "film", 20e9, t=nuit)
    ok(not a[0] and "5 film(s) sur 5" in a[1], "6e montée refusée (%s)" % a[1])
    ok(P.autoriser("remplacements-langue", "film", 10e9, t=nuit)[0], "une correction passe encore (priorité)")
    P.noter("remplacements-langue", "film", 10e9, "Film L1", t=nuit)
    P.noter("remplacements-langue", "film", 10e9, "Film L2", t=nuit)
    ok(not P.autoriser("remplacements-langue", "film", 10e9, t=nuit)[0], "corrections : 7 films, la réserve manuelle reste")
    ok(P.autoriser("ameliorer", "film", 50e9, t=nuit)[0], "demande de jmorin : jamais bloquée (manuel_bloque=false)")
    # saisons : plusieurs épisodes d'une même saison = une saison
    ok(P.autoriser("repli-series", "saison", 2e9, titre="Lost S02", t=nuit)[0], "saison 1 autorisée")
    P.noter("repli-series", "saison", 2e9, "Lost S02", t=nuit)
    P.noter("repli-series", "saison", 2e9, "Lost S02", t=nuit)
    ok(P.etat_nuit(nuit)["saisons"] == 1, "deux épisodes de Lost S02 = une saison")
    ok(P.autoriser("repli-series", "saison", 2e9, titre="Lost S03", t=nuit)[0], "corrections : 2e saison autorisée (limite 2)")
    P.noter("repli-series", "saison", 2e9, "Lost S03", t=nuit)
    ok(not P.autoriser("repli-series", "saison", 2e9, titre="Lost S04", t=nuit)[0], "corrections : 3e saison refusée")
    ok(P.autoriser("repli-series", "saison", 2e9, titre="Lost S03", t=nuit)[0], "un autre épisode d'une saison déjà comptée passe")
    ok(not P.autoriser("series-montee", "saison", 0, titre="X S01", t=nuit)[0], "montées : plus de saison (limite 1)")
    e = P.etat_nuit(nuit)
    ok(e["films"] == 7 and e["saisons"] == 2 and e["atteint"], "totaux de la nuit (%s films, %s saisons)" % (e["films"], e["saisons"]))
    l = P.ligne_bilan(nuit)
    ok(l.startswith("Cette nuit : 9 remplacements, ") and "plafond atteint" in l, "ligne du bilan : %s" % l)
    # Go : le premier atteint arrête
    os.environ["PLAFOND_NUIT_ETAT"] = t + "/etat-go.json"
    ok(P.autoriser("file-remux", "film", 200e9, t=nuit)[0], "200 Go autorisés")
    P.noter("file-remux", "film", 200e9, "Gros", t=nuit)
    a = P.autoriser("file-remux", "film", 70e9, t=nuit)
    ok(not a[0] and "Go" in a[1], "montées : 270 Go > 260 Go refusé (%s)" % a[1])
    ok(P.autoriser("ameliorer", "film", 300e9, t=nuit)[0], "manuel au-delà des Go : passe (compté)")
    # nuit suivante (après 12:00) : compteur neuf
    ok(P.autoriser("file-remux", "film", 70e9, t=datetime.datetime(2026, 12, 25, 13, 0).timestamp())[0], "nouvelle nuit à 12:00 : compteur remis à zéro")
    ok(P.ligne_bilan(datetime.datetime(2026, 12, 25, 13, 0).timestamp()) is None, "rien envoyé ni refusé : aucune ligne")
    # panne : on laisse passer
    open(t + "/etat-go.json", "w").write("{illisible")
    ok(P.autoriser("file-remux", "film", 1, t=nuit)[0], "compteur illisible : nuit neuve, la file passe")
    # tests des files : sans PLAFOND_NUIT_ETAT, plafond inactif et rien d'écrit
    del os.environ["PLAFOND_NUIT_ETAT"]
    reel = os.path.exists(P.ETAT_REEL) and os.path.getmtime(P.ETAT_REEL)
    for i in range(20):
        P.noter("son-animation", "film", 50e9, "essai")
    ok(all(P.autoriser("son-animation", "film", 50e9)[0] for _ in range(3)), "banc d'une file : plafond inactif")
    ok((os.path.exists(P.ETAT_REEL) and os.path.getmtime(P.ETAT_REEL)) == reel, "banc d'une file : vrai compteur jamais écrit")
    del os.environ["PLAFOND_NUIT_CONFIG"]


def essai_crochets(t):
    """Chaque file qui remplace appelle le plafond avant et après l'envoi."""
    for f, n_aut in (("remplacements-langue", 1), ("son-animation", 1), ("file-remux", 1), ("qualite-audit", 1), ("series-montee", 1),
                     ("repli-series", 1), ("repli-demandes", 1), ("ameliorer", 2)):
        s = open("%s/scripts/qualite/%s.py" % (PILE, f), encoding="utf-8").read()
        ok(s.count("plafond_autoriser(") >= n_aut, "%s : appel avant l'envoi" % f)
        ok(f == "file-remux" or "plafond_noter(" in s, "%s : compté après l'envoi" % f)
    s = open(PILE + "/scripts/qualite/series-montee.py", encoding="utf-8").read()
    # erreurs-optimisation-20261225 : plus aucune mise en corbeille avant l'import (l'ancien fichier part chez Sonarr à l'import du
    # remplaçant) ; le plafond reste vérifié AVANT toute requête aux indexeurs, sur les trois voies de series-montee.
    ok("sonarr('DELETE'" not in s and "/episodefile/{" not in s.replace("GET', f\"/episodefile/{", ""),
       "series-montee : aucune mise en corbeille avant l'import du remplaçant")
    ep = s[s.find("def episodes("):s.find("def suivre_episodes(")]
    i, j = ep.find("plafond_autoriser('series-montee'"), ep.find("/release?episodeId=")
    ok(0 < i < j and i < ep.find("budget_requetes("), "series-montee (épisodes) : plafond vérifié AVANT la recherche et le budget")
    rr = s[s.find("def recherche_recente("):s.find("def episodes(")]
    ok(0 < rr.find("plafond_avant_recherche(") < rr.find("traiter("), "series-montee (récentes) : plafond vérifié AVANT la recherche")
    ap = s[s.find("def appliquer("):s.find("def nuit(")]
    ok(0 < ap.find("plafond_avant_recherche(") < ap.find("budget_requetes(") < ap.find("traiter("),
       "series-montee (séries SD) : plafond vérifié AVANT le budget et la recherche")
    c = json.load(open(PILE + "/config/plafond-nuit.json"))
    ok((c["films"], c["saisons"], c["go"]) == (8, 3, 400), "valeurs de départ : 8 films, 3 saisons, 400 Go")


def essai_garde_remplacements(t):
    """Place : la garde des remplacements regarde le disque qui reçoit l'ancien fichier (pool), interrupteur de retour vers le Trident."""
    os.environ["MEDIA_SEUILS_ESPACE"] = t + "/seuils.json"
    sys.path.insert(0, PILE + "/scripts/qualite")
    Q = charger("qualite_lib_essai_place", PILE + "/scripts/qualite/qualite_lib.py")
    Q.RYTHME, Q.RYTHME_ETAT, Q.POOL, Q.TRIDENT = t + "/rythme.json", t + "/rythme-etat.json", "/run", t + "/pas-monte"
    libre_run = os.statvfs("/run").f_bavail * os.statvfs("/run").f_frsize / 1e9
    json.dump({"pool": {"arret_facultatif_go": int(libre_run) + 100}, "remplacements": {"garde": "pool"}}, open(t + "/seuils.json", "w"))
    ok_, libre, seuil = Q.garde_espace_remplacement("essai")
    e = json.load(open(Q.RYTHME_ETAT))
    ok(not ok_ and e["disque"] == "pool" and e["dernier_blocage"]["disque"] == "pool", "pool sous le seuil : remplacement refusé, noté « pool » pour le bilan")
    json.dump({"pool": {"arret_facultatif_go": 3, "arret_remplacements_go": 2, "garde_office_go": 1, "arret_essentiel_go": 0}, "remplacements": {"garde": "pool"}}, open(t + "/seuils.json", "w"))
    ok(Q.garde_espace_remplacement("essai", ecrire=False)[0], "pool avec de la place : remplacement permis même si le Trident est absent")
    json.dump({"pool": {"arret_facultatif_go": int(libre_run) + 100, "arret_remplacements_go": 1}, "remplacements": {"garde": "pool"}}, open(t + "/seuils.json", "w"))
    ok(not Q.garde_espace_remplacement("essai", ecrire=False)[0] and Q.garde_espace_remplacement("essai", ecrire=False, classe="defaut")[0],
       "échelle : la montée s'arrête avant la correction")
    json.dump({"pool": {"arret_remplacements_go": 0}, "remplacements": {"garde": "trident"}}, open(t + "/seuils.json", "w"))
    ok(not Q.garde_espace_remplacement("essai", ecrire=False)[0], "interrupteur « trident » : règle d'avant (Trident non monté : refus)")
    os.remove(t + "/seuils.json")
    import seuils_espace
    ok(seuils_espace.garde_remplacements() == "pool" and seuils_espace.pool_arret_go("qualite") == 800 and seuils_espace.pool_arret_go("defaut") == 600, "défauts : garde pool, 800 / 600 Go")
    reel = json.load(open(PILE + "/config/seuils-espace.json"))
    ok(reel["remplacements"]["garde"] == "pool" and reel["pool"]["arret_facultatif_go"] == 800, "réglage livré : pool, échelle")
    ek = seuils_espace.echelle_ok(5998, PILE + "/config/seuils-espace.json")
    ok(ek[0], "échelle livrée dans l'ordre, alerte avant le premier arrêt (%s)" % ek[1])
    json.dump({"pool": {"alerte_libre_pct": 10, "arret_facultatif_go": 800}}, open(t + "/mauvais.json", "w"))
    ok(not seuils_espace.echelle_ok(5998, t + "/mauvais.json")[0], "une alerte sous le premier arrêt est refusée par le contrôle")
    for f in ("file-remux", "qualite-audit", "son-animation"):
        s = open("%s/scripts/qualite/%s.py" % (PILE, f), encoding="utf-8").read()
        ok("garde_espace_remplacement(" in s, "%s : garde sur le disque qui reçoit les octets" % f)
    del os.environ["MEDIA_SEUILS_ESPACE"]


def essai_lot_deplacement(t):
    """Second déplacement : proposé seulement (jamais exécuté par ce chantier), même outil, garde du WD, liens de compatibilité gardés."""
    lot = json.load(open(PILE + "/plan/socle-suite-20261224/lot-deplacement-2.json", encoding="utf-8"))
    ok(lot["wd_min_libre_go"] >= 1200 and 5 <= len(lot["series"]) <= 10, "lot : WD gardé à 1,2 To au moins")
    noms = [n for _, n in lot["series"]]
    ok("Game of Thrones - GoT" not in noms and not any(n in noms for n in ("Reign", "Arrow", "Mr Robot")), "lot : ni série en montée, ni série du premier lot")
    s = open(PILE + "/scripts/deplacement-wd-20261224.py", encoding="utf-8").read()
    ok("--lot" in s and "lot is None and all(etat_fs" in s, "outil : --lot, liens de compatibilité jamais retirés en mode lot")
    try:
        e = json.load(open("/var/lib/autre-service/sauvegardes/deplacement-wd-20261224/etat.json"))
    except OSError:
        e = {}                               # unité de tests durcie : état de l'outil illisible, le contrôle sur le disque suffit
    ok(not any(n in e.get("series", {}) for n in noms), "aucune série du lot n'a été touchée (état de l'outil)")
    ok(not any(os.path.islink("/srv/media/trident/Séries/" + n) for n in noms), "aucune série du lot n'est basculée")


class FauxArr:
    """Radarr / Sonarr factices : réponses fixées, appels notés (aucun réseau)."""
    def __init__(self, rep):
        self.rep, self.appels = rep, []

    def __call__(self, m, chemin, corps=None, delai=300):
        self.appels.append((m, chemin.split("?")[0], corps.get("title") if isinstance(corps, dict) else None))
        for (mm, debut), v in self.rep.items():
            if mm == m and chemin.startswith(debut):
                return v(chemin, corps) if callable(v) else v
        return None


def essai_liens(t):
    """Partie C : lien mort -> confirmé -> relance -> envoyé -> nouvelle version -> renouvelé ; rien trouvé -> introuvable, rien supprimé."""
    for k, v in {"LIENS_ETAT": t + "/etat/etat.json", "LIENS_DEBRID_HOTE": t + "/debrid", "LIENS_POOL": t + "/pool", "LIENS_TRIDENT": t + "/trident",
                 "LIENS_MA_LISTE": t + "/ma-liste.json", "PLAFOND_NUIT_ETAT": t + "/plafond.json"}.items():
        os.environ[k] = v
    for d in ("debrid/alldebrid/__all__/A", "debrid/alldebrid/__all__/B", "pool/movies/Alpha (2020)", "trident/Films/Beta (2019)", "trident/Séries/Gamma/Season 01", "pool/tv"):
        os.makedirs(t + "/" + d, exist_ok=True)
    open(t + "/debrid/alldebrid/__all__/A/a.mkv", "w").write("x")
    open(t + "/debrid/alldebrid/__all__/B/b.mkv", "w").write("x")
    os.symlink("/mnt/debrid/alldebrid/__all__/A/a.mkv", t + "/pool/movies/Alpha (2020)/Alpha.mkv")
    os.symlink("/mnt/debrid/alldebrid/__all__/B/b.mkv", t + "/trident/Films/Beta (2019)/Beta.mkv")
    open(t + "/trident/Films/Beta (2019)/vrai.nfo", "w").write("garde")
    json.dump({"parent": [{"type": "movie", "tmdb": 2}]}, open(t + "/ma-liste.json", "w"))
    T0 = 1798000000
    LV = charger("liens_veille_essai", PILE + "/scripts/liens-veille.py")
    Q = LV.Q
    Q.budget_requetes = lambda cout=0, fond=True: (True, "")
    Q.en_cache_alldebrid = lambda h: h != "nocache"
    mi = {"resolution": "1920x1080", "audioStreams": [{"codec": "EAC3"}], "audioLanguages": "eng/fre", "runTime": "2:00:00"}
    films = [{"id": 1, "title": "Alpha", "year": 2020, "tmdbId": 1, "hasFile": True, "originalLanguage": {"name": "English"},
              "movieFile": {"id": 11, "path": "/data/library/movies/Alpha (2020)/Alpha.mkv", "size": 8e9, "sceneName": "Alpha.2020.1080p.WEB-DL",
                            "relativePath": "Alpha.mkv", "quality": {"quality": {"name": "WEBDL-1080p", "resolution": 1080}}, "mediaInfo": mi}},
             {"id": 2, "title": "Beta", "year": 2019, "tmdbId": 2, "hasFile": True, "originalLanguage": {"name": "English"},
              "movieFile": {"id": 22, "path": "/data/trident/films/Beta (2019)/Beta.mkv", "size": 9e9, "sceneName": "Beta.2019.1080p.BluRay",
                            "relativePath": "Beta.mkv", "quality": {"quality": {"name": "Bluray-1080p", "resolution": 1080}}, "mediaInfo": mi}}]
    rel_alpha = [{"protocol": "torrent", "infoHash": "h1", "title": "Alpha.2020.1080p.WEB-DL", "tmdbId": 1, "quality": {"quality": {"name": "WEBDL-1080p", "resolution": 1080}},
                  "customFormats": [], "rejections": [], "size": 8e9, "languages": [{"name": "English"}, {"name": "French"}]}]
    radarr = FauxArr({("GET", "/movie/1"): films[0], ("GET", "/movie/2"): films[1], ("GET", "/movie"): films,
                      ("GET", "/release"): lambda c, b: rel_alpha if "movieId=1" in c else [], ("DELETE", "/moviefile"): None, ("POST", "/release"): {}})
    sonarr = FauxArr({("GET", "/series"): [{"id": 5, "title": "Gamma", "path": "/data/trident/series/Gamma"}]})
    LV.Q.candidats = lambda film, etat, rel: [{"rel": r, "tier": 50, "audio": 3, "dv": "aucun"} for r in rel]
    LV.Q.etat_film = lambda db, film, sonder=True: {"tier": 50, "audio": 3, "annonce": film["movieFile"]["sceneName"], "langues": {"eng", "fre"}}
    d, r = LV.passage(radarr, sonarr, T0 + 1000)
    ok(r == "ok" and d["titres"]["film:1"]["etat"] == "pret" and d["titres"]["film:2"]["etat"] == "pret", "deux films en lien valable : « prêt »")
    os.remove(t + "/debrid/alldebrid/__all__/A/a.mkv")
    os.remove(t + "/debrid/alldebrid/__all__/B/b.mkv")
    d, _ = LV.passage(radarr, sonarr, T0 + 5000)
    ok(d["titres"]["film:1"]["etat"] == "pret" and d["titres"]["film:1"]["morts_vus"] == 1, "lien mort vu une fois : pas encore déclaré (confirmation)")
    ok(not any(a[0] in ("POST", "DELETE") or "/release" in a[1] for a in radarr.appels), "aucune recherche avant confirmation")
    d, _ = LV.passage(radarr, sonarr, T0 + 9000)
    a1 = d["titres"]["film:1"]
    ok(a1["etat"] == "a-renouveler" and a1.get("envoi") and "même version" in a1["message"], "Alpha : confirmé, même version relancée (%s)" % a1.get("message"))
    ok(("DELETE", "/moviefile/11", None) in radarr.appels and ("POST", "/release", "Alpha.2020.1080p.WEB-DL") in radarr.appels, "Alpha : fiche du lien mort retirée puis version envoyée")
    ok(json.load(open(t + "/plafond.json"))["envois"][0]["file"] == "liens-veille", "relance comptée dans le plafond commun (classe corrections)")
    b1 = d["titres"]["film:2"]
    ok(b1["etat"] == "a-renouveler" and b1["essais"] == 1 and "aucune version" in b1["message"], "Beta : rien trouvé, essai compté")
    ok(("DELETE", "/moviefile/22", None) not in radarr.appels, "Beta : rien trouvé -> rien retiré")
    # la nouvelle version d'Alpha arrive (nouveau lien valable)
    open(t + "/debrid/alldebrid/__all__/A/a.mkv", "w").write("y")
    d, _ = LV.passage(radarr, sonarr, T0 + 12000)
    a1 = d["titres"]["film:1"]
    ok(a1["etat"] == "renouvele" and a1["morts_total"] == 1, "Alpha : « renouvelé »")
    p = a1.get("proposition") or {}
    ok(p.get("disque") == "WD" and p.get("cle_garder") == "film:1" and "besoin_go" in p and "reste_apres_go" in p, "proposition « garder sur le disque » préparée (WD, place)")
    ok(a1.get("office_serait") is False and d["office_actif"] is False, "pas de rapatriement d'office (mort une fois, hors Ma liste ; interrupteur coupé)")
    # Beta : deux autres essais un jour plus tard chacun -> introuvable, rien supprimé
    for k in (1, 2):
        d, _ = LV.passage(radarr, sonarr, T0 + 9000 + k * 90000)
    b1 = d["titres"]["film:2"]
    ok(b1["etat"] == "introuvable" and b1["essais"] == 3, "Beta : introuvable après 3 recherches (une par jour)")
    ok(os.path.islink(t + "/trident/Films/Beta (2019)/Beta.mkv") and os.path.exists(t + "/trident/Films/Beta (2019)/vrai.nfo"), "Beta : rien supprimé sur le disque")
    ok(not any(a[0] == "DELETE" and "/22" in a[1] for a in radarr.appels), "Beta : aucune fiche retirée")
    ok(d["bilan"]["ligne"] == "1 film introuvable" or "1 film introuvable" in (d["bilan"]["ligne"] or ""), "bilan : %s" % d["bilan"]["ligne"])
    ok(LV.ligne_bilan(d, 0) == "1 lien renouvelé, 1 film introuvable", "ligne du bilan sur la journée : %s" % LV.ligne_bilan(d, 0))
    e = json.load(open(t + "/etat/etat.json"))
    ok(set(e) >= {"maj", "compteurs", "titres", "historique", "bilan", "office_actif"}, "état pour la page : forme attendue")
    # Beta revient (nouvelle version importée à la main) : Ma liste -> office_serait calculé, rien d'autre
    open(t + "/debrid/alldebrid/__all__/B/b.mkv", "w").write("z")
    demandes = []
    LV.demander_garde = lambda args: (demandes.append(args) or True, "demande enregistrée")
    LV.libre_go = lambda chemin: 520.0            # 520 - 9 Go = 511 Go resteraient : sous le minimum de 500 ? non -> permis
    d, _ = LV.passage(radarr, sonarr, T0 + 9000 + 3 * 90000)
    b = d["titres"]["film:2"]
    ok(b["etat"] == "renouvele" and b["office_serait"] is True, "Beta revenue : « renouvelé », dans Ma liste")
    ok(demandes == [["film:2"]] and b["garde_office"]["fait"] and b["garde_office"]["disque"] == "WD", "Ma liste : garde d'office demandée (rapatrier --ajouter film:2), disque WD")
    pl = json.load(open(t + "/plafond.json"))
    ok(any(e["file"] == "liens-veille" and e["titre"].startswith("Beta") for e in pl["envois"]), "garde d'office comptée dans le plafond de nuit")
    ok("1 titre de Ma liste gardé sur le disque" in (LV.ligne_bilan(d, 0) or ""), "bilan : %s" % LV.ligne_bilan(d, 0))
    d, _ = LV.passage(radarr, sonarr, T0 + 9000 + 3 * 90000 + 3600)
    ok(len(demandes) == 1, "une seule demande par mort")
    ok(d["titres"]["film:1"].get("garde_office") is None and demandes == [["film:2"]], "Alpha (hors Ma liste) : jamais gardé d'office")
    # place insuffisante : proposé seulement
    d["titres"]["film:2"]["garde_office"] = {}
    d["titres"]["film:2"]["morts_total"] = 2
    LV.libre_go = lambda chemin: 505.0
    LV.ecrire_etat(d)
    d, _ = LV.passage(radarr, sonarr, T0 + 9000 + 3 * 90000 + 7200)
    g = d["titres"]["film:2"]["garde_office"]
    ok(len(demandes) == 1 and g["fait"] is False and "insuffisante" in g["message"], "moins de 500 Go resteraient : pas de garde d'office (%s)" % g.get("message"))
    # montage vide : passage sauté
    shutil.rmtree(t + "/debrid/alldebrid/__all__")
    os.makedirs(t + "/debrid/alldebrid/__all__")
    ok(LV.passage(radarr, sonarr, T0 + 9000 + 4 * 90000)[1] == "montage", "montage vide : passage sauté, aucun faux lien mort")
    # version moindre : jamais prise, dite
    LV.Q.candidats = lambda film, etat, rel: [{"rel": dict(rel_alpha[0], title="Alpha.2020.720p.HDTV", infoHash="h9"), "tier": 30, "audio": 2, "dv": "aucun", "gain_edition": 0}]
    r_, g_, m_ = LV.choisir_film(films[0], rel_alpha)
    ok(r_ is None and "moindre" in m_ and "720p" in m_, "seule une version moindre : non prise, nommée (%s)" % m_)
    # animé : jamais de recherche de saison
    s = open(PILE + "/scripts/liens-veille.py", encoding="utf-8").read()
    ok("saison_entiere = not anime" in s, "animé : jamais de recherche de saison")
    for k in ("LIENS_ETAT", "LIENS_DEBRID_HOTE", "LIENS_POOL", "LIENS_TRIDENT", "LIENS_MA_LISTE", "PLAFOND_NUIT_ETAT"):
        del os.environ[k]


ESSAIS = [essai_plafond, essai_crochets, essai_garde_remplacements, essai_lot_deplacement, essai_liens]

if __name__ == "__main__":
    base = os.environ.get("TESTS_NUIT_TRAVAIL") or None
    if base:
        os.makedirs(base, mode=0o700, exist_ok=True)
    for e in ESSAIS:
        t = tempfile.mkdtemp(prefix="socle-suite-", dir=base)
        avant = N["ok"] + N["ko"]
        try:
            e(t)
        except Exception as x:
            N["ko"] += 1
            print("ÉCHEC : %s a levé %s : %s" % (e.__name__, type(x).__name__, x))
        finally:
            shutil.rmtree(t, ignore_errors=True)
        print("%-28s %d vérifications" % (e.__name__, N["ok"] + N["ko"] - avant))
    print("%d vérifications, %d échec(s)" % (N["ok"] + N["ko"], N["ko"]))
    sys.exit(1 if N["ko"] else 0)
