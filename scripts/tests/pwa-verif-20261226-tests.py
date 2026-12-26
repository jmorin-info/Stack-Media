#!/usr/bin/env python3
"""pwa-verif-20261226 : sept défauts de la vérification du 26/12, essai HORS LIGNE (dossier temporaire, réseau refusé, titres inventés).
1. diagnostic VLC (coupure, mesures) ; 2. « Reprendre » : une seule règle, tous les écrans ; 3. épisodes non vus ; 4. « Pour toi » : regardé = vu ;
5. à noter : le profil qui a vu ; 6. profil Enfants ; 7. « La suite est prête » après un geste.
Le calcul de la station (copie des fonctions) tourne pour de vrai sur une fausse pile, puis l'application lit ses fichiers.
Usage : python3 -I pwa-verif-20261226-tests.py [DOSSIER_APP] [DOSSIER_FONCTIONS]"""
import datetime, json, os, shutil, socket, sqlite3, subprocess, sys, tarfile, tempfile, time, types

A = [a for a in sys.argv[1:] if not a.startswith("--")]
RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP = os.path.abspath(A[0] if A else os.path.join(RACINE, "config", "demandes", "app"))
FN = os.path.abspath(A[1] if len(A) > 1 else os.path.join(RACINE, "scripts", "fonctions"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:500]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def refuse(*a, **k):
    raise OSError("réseau interdit")


socket.socket.connect = refuse
sys.dont_write_bytecode = True
T = tempfile.mkdtemp(prefix="pwa-verif-")
D = T + "/config/demandes/data"
F = D + "/fonctions"
os.makedirs(F)
os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=F, MOBILE_DATA=D + "/mobile", VLC_JOURNAL=D + "/mobile/lectures.jsonl", TZ="Europe/Paris")
time.tzset()
NOW = int(time.time())
JOUR = 86400


def ecrire(ch, d):
    ch = ch if ch.startswith("/") else T + "/" + ch
    os.makedirs(os.path.dirname(ch), exist_ok=True)
    with open(ch, "w", encoding="utf-8") as h:
        h.write(d if isinstance(d, str) else json.dumps(d, ensure_ascii=False))


# ------------------------------------------------------------------------------------------------ fausse pile
PHARE, SERRE, MAREE, CLINIQUE, ILE = 701, 702, 703, 704, 705      # tout vu + vieille entame ; É1-É5 non vus ; commencé, sans séance ; second adulte ; suite prête
VUF, REVU, NEUF = 801, 802, 803                                   # film vu puis entame plus ancienne ; revisionnage prouvé ; film commencé
q = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))
il_y_a = lambda j, s=0: NOW - j * JOUR + s


def base_kodi(ch):
    c = sqlite3.connect(ch)
    c.executescript("create table movie(idMovie, idFile, c00); create table files(idFile, lastPlayed, playCount); create table tvshow(idShow, c00);"
                    "create table episode(idEpisode, idFile, idShow, c12, c13); create table uniqueid(media_id, media_type, value, type);"
                    "create table bookmark(idBookmark, idFile, timeInSeconds, totalTimeInSeconds, type);")
    n = [0]

    def fichier(t, vu, pos=None, duree=None):
        n[0] += 1
        c.execute("insert into files values (?,?,?)", (n[0], q(t), 1 if vu else None))
        if pos:
            c.execute("insert into bookmark values (?,?,?,?,1)", (n[0], n[0], pos, duree))
        return n[0]
    for tm, ti, eps in ((PHARE, "Le Phare des brumes", [(1, 3, il_y_a(4, -3600), 0, 2591, 3294)]),
                        (MAREE, "Marée basse", [(1, 1, il_y_a(11), 0, 1152, 1579)]),
                        (CLINIQUE, "Clinique du Nord", [(3, 5, il_y_a(8), 0, 1938, 2566)])):
        c.execute("insert into tvshow values (?,?)", (tm, ti))
        c.executemany("insert into uniqueid values (?,'tvshow',?,?)", [(tm, str(tm), "tmdb"), (tm, str(tm + 9000), "tvdb")])
        for s, e, t, vu, pos, du in eps:
            f = fichier(t, vu, pos, du)
            c.execute("insert into episode values (?,?,?,?,?)", (f, f, tm, s, e))
    for tm, t, vu, pos, du in ((VUF, il_y_a(9), 0, 3000, 6000), (REVU, il_y_a(2), 1, 1200, 6000), (NEUF, il_y_a(3), 0, 4000, 8000)):
        f = fichier(t, vu, pos, du)
        c.execute("insert into movie values (?,?,?)", (tm, f, "Film %d" % tm))
        c.execute("insert into uniqueid values (?,'movie',?,'tmdb')", (tm, str(tm)))
    c.commit()
    c.close()


base_kodi(T + "/h.db")
os.makedirs(T + "/box")
with tarfile.open(T + "/a.tar", "w") as t_:
    t_.add(T + "/h.db", "storage/.kodi/userdata/profiles/home/Database/MyVideos131.db")
subprocess.run(["zstd", "-q", T + "/a.tar", "-o", T + "/box/box-20261225-000000.tar.zst"], check=True)
SERIES = [(1, PHARE, "Le Phare des brumes"), (2, SERRE, "La Serre"), (3, MAREE, "Marée basse"), (4, CLINIQUE, "Clinique du Nord"), (5, ILE, "L'Île sans nord")]
ecrire(D + "/profils/profils.json", {"profils": [{"id": "parent", "nom": "A"}, {"id": "camille", "nom": "B"}, {"id": "enfants", "nom": "E", "enfant": True}]})
ecrire(D + "/profils/regles.json", {"regles": [{"genre": "tv", "tmdb": CLINIQUE, "de": "parent", "vers": "camille", "futur": True}]})
ecrire("etat/releve.json", {"radarr": {"films": [{"id": t, "tmdb": t, "titre": "Film %d" % t, "annee": 2020, "fichier": True, "suivi": True, "statut": "released", "genres": ["Drama"], "cert": "12"}
                                                 for t in (VUF, REVU, NEUF)]}, "radarr_quand": NOW,
                            "sonarr": {"series": [{"id": i, "tmdb": t, "tvdb": t + 9000, "titre": n, "episodes_fichiers": 5, "suivi": True, "genres": ["Drama"]} for i, t, n in SERIES],
                                       "calendrier": [{"serie": 4, "s": 3, "e": 7, "date": time.strftime("%Y-%m-%d", time.localtime(NOW + 13 * JOUR)), "fichier": False}]},
                            "historique": {"radarr": [], "sonarr": []}})
eps = lambda s, l, etat="au_niveau": {"saison": s, "episodes": [{"e": e, "etat": etat, "langues": ["fre"], "st_fr": True, "image": "1080p WEB"} for e in l]}
ecrire(D + "/qualite/series-releve.json", {"series": {
    "1": {"titre": "Le Phare des brumes", "saisons": [eps(1, range(1, 9)), eps(2, [1], "absent_suivi")]}, "2": {"titre": "La Serre", "saisons": [eps(1, [1, 2], "absent_non_suivi"), eps(2, range(1, 9))]},
    "3": {"titre": "Marée basse", "saisons": [eps(1, [1, 2, 3])]}, "4": {"titre": "Clinique du Nord", "saisons": [eps(1, [1, 2, 3]), {"saison": 3, "episodes": eps(3, [5, 6])["episodes"] + eps(3, [7], "a_venir")["episodes"]}]},
    "5": {"titre": "L'Île sans nord", "saisons": [eps(1, [1, 2, 3])]}}})
seance = lambda tm, s, e, fin, pct=100: {"type": "episode", "serie": next(n for _, t, n in SERIES if t == tm), "tmdb": tm, "tmdb_serie": tm, "s": s, "e": e, "debut": fin - 2000, "fin": fin, "vu_s": 1990,
                                         "duree": 2500, "pos_fin": 25 * pct, "termine": pct >= 95}
J = [seance(PHARE, 1, e, il_y_a(6 if e <= 6 else 3, e * 60)) for e in range(1, 9)] + [seance(SERRE, 2, e, il_y_a(5, e * 60)) for e in (6, 7, 8)] \
    + [seance(CLINIQUE, 3, 6, il_y_a(8, 3600)), seance(ILE, 1, 1, il_y_a(7))] \
    + [{"type": "movie", "titre": "Film %d" % t, "tmdb": t, "debut": il_y_a(8), "fin": il_y_a(8, 5700), "vu_s": 5700, "duree": 6000, "pos_fin": 5900, "termine": True} for t in (VUF, REVU)]
ecrire(D + "/visionnage/journal-2026.jsonl", "".join(json.dumps(x) + "\n" for x in J))
ecrire(D + "/biblio-releve.json", {"maj": NOW, "films": [], "series": [], "episodes": []})
ENV = dict(os.environ, FONCTIONS_RACINE=T, FONCTIONS_SORTIE=F, FONCTIONS_ETAT=T + "/etat", FONCTIONS_SANS_CHOWN="1", FONCTIONS_SAUVEGARDES_BOX=T + "/box", FONCTIONS_SAUVEGARDES=T + "/sauv",
           PYTHONDONTWRITEBYTECODE="1")


def station():
    for x in (["vus_anciens.py", "--appliquer"], ["fonctions.py", "--appliquer", "--seulement", "reprises,ensemble,fiches"]):
        r = subprocess.run([sys.executable, FN + "/" + x[0]] + x[1:], env=ENV, capture_output=True, text=True)
        if r.returncode:
            print(r.stdout[-1500:], r.stderr[-1500:])


lire = lambda n: json.load(open(F + "/" + n, encoding="utf-8"))
try:
    print("station : calcul sur la fausse pile")
    if FN not in sys.path:
        verifier("règle : même fichier, à l'octet près, à la station et dans l'application",
                 os.path.exists(FN + "/regle_reprise.py") and open(FN + "/regle_reprise.py", "rb").read() == open(APP + "/regle_reprise.py", "rb").read())
    station()
    carte = lambda pid: {(x["genre"], x["tmdb"]): x for x in lire("reprises.json")["profils"][pid]}
    a, b = carte("parent"), carte("camille")
    verifier("tout vu : l'entame d'un épisode déjà vu ne compte pas (E3 à 78 %, plus récente que son « vu », plus ancienne que la dernière lecture)",
             a[("tv", PHARE)]["type"] == "a_jour" and a[("tv", PHARE)]["phrase"] == "Suite pas encore chez toi : S2 É1.", a[("tv", PHARE)])
    x = a[("tv", SERRE)]
    verifier("derniers épisodes vus, les premiers non : « 5 épisodes non vus », le premier proposé", (x["type"], x["episode"], x.get("non_vus")) == ("suite", "S02E01", 5) and x["phrase"] == "5 épisodes non vus : commence par S2 É1.", x)
    x = a.get(("tv", MAREE), {})
    verifier("commencé d'après la télé seulement : 72 %, position et durée restante", (x.get("type"), x.get("episode"), x.get("pct"), x.get("reste_min")) == ("reprendre", "S01E01", 72, 7), x)
    x = b.get(("tv", CLINIQUE), {})
    verifier("second adulte : l'épisode à 75 % resté non vu, avant celui qui arrive", (x.get("type"), x.get("episode"), x.get("pct")) == ("reprendre", "S03E05", 75) and ("tv", CLINIQUE) not in a, x)
    verifier("films : vu après l'entame = rien ; revisionnage prouvé et film commencé = repris", ("movie", VUF) not in a and a.get(("movie", REVU), {}).get("pct") == 20 and a.get(("movie", NEUF), {}).get("pct") == 50, sorted(a))
    vj = lire("vus/parent.json")
    verifier("vus/<profil>.json : positions gardées et épisode suivant disent la même chose", len(vj["entames"]) == 4 and next(s for s in vj["series"] if s["tmdb"] == SERRE)["prochain"]["non_vus"] == 5, vj["entames"])

    # ------------------------------------------------------------------------------------------------ application
    print("application : tous les écrans")
    sys.path.insert(0, APP)
    import accueil, foyer, filtre_enfants as FE, intelligence, portail, regle_reprise, retro, serie, telecommande, une, vues, vus
    import homecinema, mobile, notes, regarder, retour, vlc
    import seance as seance_
    QUI = {"v": None}
    foyer.qui = lambda: QUI["v"]
    foyer.donnees = lambda f_: QUI["v"] or ("enfants" if f_ == "enfants" else "parent")
    foyer.marques = lambda pid: {}
    foyer.attribuer_journal = lambda J=None, *a: [dict(x, qui="camille" if x.get("tmdb_serie") == CLINIQUE else "parent") for x in (JX if J is None else J)]
    foyer.connu = lambda p: p in ("parent", "camille", "enfants")
    foyer.enfant = lambda p: p == "enfants"
    JX = list(J)
    retro.journal = lambda: [dict(x) for x in JX]
    faux_dispo = types.SimpleNamespace(titres_arr=lambda g: [{"id": i, "tmdbId": t, "title": n} for i, t, n in SERIES] if g == "tv" else [], lire=lambda *a: None)
    serie.CTX.update(dispo=faux_dispo)
    serie.RELEVE = D + "/qualite/series-releve.json"

    def kodi_absent(*a, **k):
        raise OSError("télé éteinte")
    portail.CTX.update(dispo=faux_dispo, kodi=kodi_absent, log=lambda m: None)
    portail.exclu = lambda *a: False
    vus.CTX.update(kodi=kodi_absent, log=lambda m: None)
    vus.DB = D + "/vus.db"
    vus.con().close()

    def ecrans(tm, pid="parent"):
        """Ce que chaque écran propose pour une série : {écran: (s, e, pct)} ; None : rien."""
        QUI["v"] = pid
        p1 = next(((x["s"], x["e"], x["pct"]) for x in accueil.reprises(pid) if x["tmdb"] == tm), None)
        p2 = next(((x["s"], x["e"], x["pct"]) for x in portail.reprendre("parent")["items"] if x["tmdb"] == tm), None)
        sv = vues.suivant(tm, pid)
        p3 = (sv["s"], sv["e"], sv["pct"]) if sv and sv["pret"] else None
        f = vues.fiche({"ok": True, "type": "tv", "tmdb": tm, "kodi": False}, "tv", tm, pid)["serie"]["prochain"]
        p4 = (f["s"], f["e"], f["pct"]) if f else None
        r = [p1, p2, p3, p4]
        t = telecommande.prochain_episode(tm, "parent") if sv else None
        r.append(t and t + ((p1 or (0, 0, 0))[2],))
        return dict(zip(("accueil", "reprendre", "suivant", "fiche", "télécommande"), r))
    for nom, tm, pid, att in (("tout vu", PHARE, "parent", None), ("épisodes non vus", SERRE, "parent", (2, 1, 0)), ("commencé à 72 %", MAREE, "parent", (1, 1, 72)),
                              ("second adulte, 75 %", CLINIQUE, "camille", (3, 5, 75)), ("suite prête", ILE, "parent", (1, 2, 0))):
        E_ = ecrans(tm, pid)
        verifier("%s : accueil, Reprendre, fiche et télécommande identiques" % nom, set(E_.values()) == {att}, E_)
    QUI["v"] = "parent"
    verifier("assistant et télécommande : « Reprendre » sans la télé", portail.reprendre("parent")["kodi"] is True and "S01E01 · reste 7 min" in [x["sous"] for x in portail.reprendre("parent")["items"]])
    verifier("chacun les siens : la reprise du second adulte n'est pas chez le titulaire", not [x for x in accueil.reprises("parent") if x["tmdb"] == CLINIQUE] and accueil.reprises("enfants", True) == [])
    K = {"ok": True, "type": "tv", "tmdb": PHARE, "kodi": True, "saisons": {"1": {"episodes": {str(e): ({"etat": "encours", "pct": 78, "deja_vu": True, "reste_min": 12} if e == 3 else {"etat": "vu", "pct": 100, "lu": ""})
         for e in range(1, 9)}}}, "serie": {"vus": 8, "total": 8, "prochain": {"s": 1, "e": 3, "pct": 78, "entame": True}}}
    r = vues.fiche(json.loads(json.dumps(K)), "tv", PHARE, "parent")
    verifier("fiche, télé allumée : « Tout vu » sans « Reprendre » l'épisode 3", r["serie"]["prochain"] is None and r["serie"]["vus"] == 8 and r["saisons"]["1"]["episodes"]["3"]["etat"] == "vu", r["serie"])
    # revisionnage prouvé : une séance d'aujourd'hui, non finie, sur un épisode déjà vu
    maj = lire("vus/parent.json")["maj"]
    JX.append(dict(seance(PHARE, 1, 2, maj + 60, 40)))
    verifier("revisionnage après la dernière lecture : repris partout, sans attendre le calcul", set(ecrans(PHARE).values()) == {(1, 2, 40)}, ecrans(PHARE))
    JX.append(dict(seance(PHARE, 1, 2, maj + 120)))
    verifier("... puis fini : plus rien à reprendre", set(ecrans(PHARE).values()) == {None}, ecrans(PHARE))

    print("« La suite est prête » après un geste")
    suite = lambda: {x["tmdb"]: x["episode"] for x in intelligence.suite("parent")["items"]}
    verifier("avant le geste", suite().get(ILE) == "S01E02", suite())

    def geste(action, tm, s, e, t):
        c = vus.con()
        c.execute("INSERT INTO actions (quand, genre, tmdb, titre, portee, saison, episode, action, etat) VALUES (?,?,?,?,?,?,?,?,?)", (t, "tv", tm, "", "episode", s, e, action, "attente"))
        c.commit()
        c.close()
    geste("vu", ILE, 1, 2, maj + 200)
    verifier("épisode 2 marqué vu : la suite est l'épisode 3, partout", suite().get(ILE) == "S01E03" and set(ecrans(ILE).values()) == {(1, 3, 0)}, (suite(), ecrans(ILE)))
    geste("vu", ILE, 1, 3, maj + 201)
    verifier("tout marqué vu : plus de suite", ILE not in suite() and set(ecrans(ILE).values()) == {None}, suite())
    geste("nonvu", ILE, 1, 3, maj + 202)
    verifier("« non vu » : la suite revient", suite().get(ILE) == "S01E03", suite())
    geste("debut", MAREE, 1, 1, maj + 203)
    verifier("« Reprendre du début » : la position d'avant ne compte plus", ecrans(MAREE)["accueil"] is None, ecrans(MAREE))
    d = lire("vus/parent.json")
    del d["entames"]
    ecrire(F + "/vus/parent.json", d)
    verifier("calcul de la station plus ancien que la règle : ses cartes telles quelles, aucune erreur", len(accueil.reprises("parent")) == len([x for x in lire("reprises.json")["profils"]["parent"] if x["type"] != "a_jour"]))
    station()

    print("règle [pur]")
    R, h_ = regle_reprise, 3600
    verifier("vu sans date : un revisionnage n'est pas prouvé", not R.entame_compte({"pct": 50, "t": NOW}, True, None))
    midi = int(datetime.datetime.combine(datetime.date.fromtimestamp(NOW - 5 * JOUR), datetime.time(12)).timestamp())
    verifier("« vu » connu au jour près : l'entame du même jour ne prouve rien", not R.entame_compte({"pct": 50, "t": midi + 9 * h_}, True, midi) and R.entame_compte({"pct": 50, "t": midi + 30 * h_}, True, midi))
    verifier("moins de 2 % ou plus de 95 % : ni commencé, ni à reprendre", not R.entame_compte({"pct": 1, "t": 1}) and not R.entame_compte({"pct": 95, "t": 1}) and R.entame_compte({"pct": 2, "t": 1}))
    verifier("saisons d'avant non vues : jamais « à jour »", "à jour" not in R.phrase_a_jour("", 3) and R.phrase_a_jour("", 3).endswith("3 épisodes des saisons d'avant ne sont pas vus."))

    # ------------------------------------------------------------------------------------------------ 1. diagnostic VLC
    print("diagnostic VLC")
    ev = lambda dt, ev_, cause="ok", **k: dict({"t": NOW - dt, "ev": ev_, "cause": cause}, **k)
    L = [ev(9000, "lecture", titre="Film A", cle="movie:1", app="VLC"), ev(8000, "demarrage")]
    verifier("lecture puis redémarrage, transfert gardé par la porte : pas de coupure", [e["cause"] for e in vlc.analyser(L, NOW)] == ["ok"] and vlc.bilan(L, 0)["echecs"] == 0)
    L += [ev(7000, "mesure", "trop_lourd", titre="Film A", cle="movie:1", mesure=12.0, debit=61), ev(6990, "mesure", "trop_lourd", titre="Film A", cle="movie:1", mesure=11.0, debit=61)]
    b_ = vlc.bilan(L, 0)
    verifier("deux mesures de suite : une ligne, aucun échec", (b_["echecs"], b_["mesures"], b_["lectures_ok"], b_["redemarrages"], b_["par_cause"]) == (0, 1, 1, 1, {}), b_)
    os.makedirs(D + "/mobile", exist_ok=True)

    class HV:
        headers, path, command = {"User-Agent": "VLC/3"}, "/w/mobile/f/x/y", "GET"
        client_address = ("10.0.0.9", 1)
    hv = HV()
    vlc.lecture(hv, {"titre": "Film B", "genre": "movie", "id": 2}, "j" * 20, 200)
    i1, i2, i3 = vlc.envoi_debut(hv, "b"), vlc.envoi_debut(hv, "b"), vlc.envoi_debut(hv, "b")
    vlc.envoi_fin(i1)
    vlc.accrocher_flux = lambda: None
    vlc.init({})                                               # la page redémarre alors que deux connexions de la même lecture sont ouvertes
    d_ = vlc.diagnostic()
    verifier("envoi direct encore ouvert au redémarrage : une coupure, à la place de la lecture", d_["dernier_echec"] and d_["dernier_echec"]["cause"] == "coupure" and d_["bilan_24h"]["par_cause"] == {"coupure": 1}
             and d_["bilan_24h"]["lectures_ok"] == 0, d_["bilan_24h"])
    vlc.envoi_fin(i2), vlc.envoi_fin(i3)
    vlc.init({})
    verifier("envoi fini avant le redémarrage : rien de plus", vlc.diagnostic()["bilan_24h"]["par_cause"] == {"coupure": 1})

    # ------------------------------------------------------------------------------------------------ 4. Pour toi
    print("Pour toi : « regardé » seulement si vu")
    import gouts
    gouts.DB = D + "/gouts.db"
    vc = gouts.vus_communs()
    verifier("titres vraiment vus : d'après la donnée commune", "movie:%d" % REVU in vc and "tv:%d" % PHARE in vc and "tv:%d" % MAREE not in vc and "tv:%d" % CLINIQUE not in vc, vc)
    V_ = lambda cle, raison, **k: gouts.verbe(dict({"cle": cle, "raison": raison}, **k), vc)
    verifier("mis dans la liste, demandé, commencé, vu", [V_("movie:9", "Ma liste + demandé", favori=True), V_("movie:9", "demandé"), V_("movie:9", "commencé (40 %)"), V_("movie:%d" % REVU, "Ma liste", favori=True)]
             == ["mis dans ta liste", "demandé", "commencé", "regardé"])
    verifier("rien de vrai à dire : pas de phrase", V_("movie:9", "lancé") is None and gouts.verbe({"cle": "tv:1", "raison": "3 épisode(s) vu(s)"}, None) == "regardé")
    base = lambda v: {"genres": {"Drame": 1.0}, "sagas": {}, "personnes": {}, "mots": {}, "anime": 0, "masse": 1, "rejets": {"genres": {}, "personnes": {}, "langues": {}, "pays": {}}, "langues": {}, "pays": {}, "verbes": v}
    fi = {"genres": ["Drame"], "langue": "en", "titre": "X"}
    r1, r2 = gouts.affinite(base({"Film pas sorti": "mis dans ta liste"}), fi, [("Film pas sorti", 0.9)])[1], gouts.affinite(base({}), fi, [("Film pas sorti", 0.9)])[1]
    verifier("raison affichée", "Parce que tu as mis dans ta liste « Film pas sorti »" in r1 and not [x for x in r2 if "regardé" in x], (r1, r2))

    # ------------------------------------------------------------------------------------------------ 5. à noter
    print("à noter : chacun ce qu'il a vu")
    notes.toutes = lambda p: {}
    notes._arr_titre = lambda g, t: None
    notes._carte = lambda g, t, ti, an, arr: {"type": g, "tmdb": t, "titre": ti}
    portail._titre_fr = lambda g, t, ti: ti
    nj, nh = ({(x["type"], x["tmdb"]) for x in notes.a_noter(p)} for p in ("parent", "camille"))
    verifier("le second adulte ne note que sa série", nh == {("tv", CLINIQUE)}, nh)
    verifier("le titulaire note les siennes, pas celle du second adulte", ("tv", PHARE) in nj and ("movie", REVU) in nj and ("tv", CLINIQUE) not in nj, nj)

    # ------------------------------------------------------------------------------------------------ 6. profil Enfants
    print("profil Enfants")

    class H:
        command, client_address = "GET", ("10.0.0.9", 1)

        def __init__(s, chemin, cookie=False, methode="GET", corps=None):
            s.path, s.cookie, s.rep, s.c, s.command = chemin, cookie, None, corps, methode
            s.headers = {"X-Requested-With": "demandes", "Content-Type": "application/json"}
        profil_impose = lambda s: "enfants" if s.cookie else None
        exiger_web = origine_ok = lambda s: True
        corps_json = lambda s: s.c

        def envoyer(s, code, corps, *a):
            s.rep = (code, FE.filtrer(s, corps) if s.command == "GET" else corps)
    ADULTE = "Titre pour adultes"
    vlc.diagnostic = lambda: {"ok": True, "derniers": [{"titre": ADULTE}], "dernier_echec": {"titre": ADULTE}, "bilan_24h": {}}
    accueil.index_titres = lambda: [{"cle": "film-31", "titre": "Pour enfants", "annee": 2001, "enfants": True}, {"cle": "film-32", "titre": ADULTE, "annee": 2002, "enfants": False}]
    homecinema.donnees = lambda: {"ok": True, "films": {"pour enfants 2001": "DTS-X", "titre pour adultes 2002": "DTS-X"}, "images": {"31": {"court": "a"}, "32": {"court": "b"}}, "dts": {"series": [ADULTE]}, "dv": {}}
    retour.vue = lambda: {"ok": True, "sections": [{"items": [{"test": ADULTE}]}]}
    regarder.a_choisir = lambda: {"ok": True, "films": [{"titre": ADULTE}]}
    seance_.manifeste = lambda: {"items": [], "ecartes": [{"titre": ADULTE}]}
    ecrits = []
    retour.cocher = lambda *a: ecrits.append(a) or True
    regarder.decider = lambda *a: ecrits.append(a) or (True, "")
    ROUTES = (("/w/mobile/diagnostic", lambda h: mobile.route(h, "GET", "/w/mobile/diagnostic")), ("/w/home-cinema", lambda h: homecinema.route(h, "GET", "/w/home-cinema")),
              ("/w/retour", lambda h: retour.route(h, "GET", "/w/retour")), ("/w/a-choisir", lambda h: regarder.route_choix(h, "GET", "/w/a-choisir")), ("/w/seance.json", lambda h: seance_.get(h, "/w/seance.json")))
    for ch, f_ in ROUTES:
        S_ = []
        for cookie, qui, url in ((True, None, ch), (False, "enfants", ch), (False, None, ch + "?profil=enfants"), (False, "parent", ch)):
            QUI["v"] = qui
            h = H(url, cookie)
            f_(h)
            S_.append(ADULTE.lower() in json.dumps(h.rep, ensure_ascii=False).lower())
        verifier("%s : aucun titre d'adulte (cookie, en-tête X-Profil, ?profil=) ; un adulte voit tout" % ch, S_ == [False, False, False, True], S_)
    QUI["v"] = "enfants"
    h = H("/w/home-cinema")
    homecinema.route(h, "GET", "/w/home-cinema")
    verifier("/w/home-cinema : les titres permis restent", h.rep[1]["films"] == {"pour enfants 2001": "DTS-X"} and list(h.rep[1]["images"]) == ["31"], h.rep)
    retour.route(H("/w/retour/coche", False, "POST", {"id": "a", "etat": "ok"}), "POST", "/w/retour/coche")
    regarder.route_choix(H("/w/a-choisir/decision", False, "POST", {"cle": "a", "decision": "garder"}), "POST", "/w/a-choisir/decision")
    verifier("Enfants par l'en-tête seul : aucune case cochée, aucune décision prise", ecrits == [], ecrits)
    sys.modules["options"] = types.SimpleNamespace(ok_enfants_complet=lambda g, t: False)
    try:
        mobile.verifie_profil(H("/w/mobile/info"), {"tmdb": 0, "genre": "movie"})
        refus = False
    except Exception as x:
        refus = type(x).__name__ == "Refus"
    verifier("Enfants par l'en-tête seul : fichier refusé", refus)
finally:
    shutil.rmtree(T, ignore_errors=True)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
