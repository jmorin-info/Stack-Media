#!/usr/bin/env python3
"""pwa-suite-20261224, lot Cohérence (26/12, plan/coherence-20261225/RAPPORT.md) : filtre commun du profil Enfants, Bilan par profil, lignes
reconstituées hors des heures, « 60 sur N », arrivées, point bas du disque, nouveautés. Essai HORS LIGNE sur un dossier temporaire ; aucune requête.
Avec --service : parcourt aussi TOUTES les routes de lecture de la page en service sous le profil Enfants (GET seulement, X-Essai-Navigateur: 1).
Usage : python3 -I pwa-coherence-20261226-tests.py [DOSSIER_APP] [--service]"""
import datetime, json, os, re, shutil, sys, tempfile, time, types, urllib.request

A = [a for a in sys.argv[1:] if not a.startswith("--")]
RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP = os.path.abspath(A[0] if A else os.path.join(RACINE, "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:400]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire_app(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


D = tempfile.mkdtemp(prefix="pwa-coherence-")
F = D + "/fonctions"
os.makedirs(F + "/fiches")
os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=F)
sys.path.insert(0, APP)
sys.dont_write_bytecode = True


def ecrire(ch, d):
    with open(ch, "w", encoding="utf-8") as h:
        json.dump(d, h)


try:
    ecrire(F + "/fiches/index.json", {"titres": [{"cle": "film-1", "titre": "Pour enfants", "enfants": True}, {"cle": "film-2", "titre": "Pour adultes", "enfants": False},
                                                 {"cle": "serie-3", "titre": "Série adulte", "enfants": False}, {"cle": "film-4", "titre": "Exclu à la main", "enfants": True}]})
    import accueil, filtre_enfants as FE
    APPELS = []
    sys.modules["portail"] = types.SimpleNamespace(exclu=lambda g, t, *n: t == 4 or "Interdit" in " ".join(x or "" for x in n), ok_enfants=lambda g, t: APPELS.append(t) or t == 50)

    class H:
        def __init__(s, chemin, enfant=True):
            s.path, s.enfant, s.rep = chemin, enfant, None

        def profil_impose(s):
            return "enfants" if s.enfant else None

        def exiger_web(s):
            return True

        def envoyer(s, code, corps, *a):
            s.rep = (code, FE.filtrer(s, corps))
    f = lambda corps, ch="/w/x", enfant=True: FE.filtrer(H(ch, enfant), corps)
    L = [{"type": "movie", "tmdb": 1, "titre": "a"}, {"type": "movie", "tmdb": 2, "titre": "b"}, {"genre": "tv", "tmdb": 3}, {"cle": "film-4"}, {"type": "movie", "tmdb": "50"}, {"type": "tv", "tmdb": 60},
         {"type": "movie", "tmdb": 1, "titre": "Interdit"}, {"type": "episode", "tmdb": 999, "tmdb_serie": 3}, {"type": "movie", "tmdb": None, "titre": "sans numéro"}, {"titre": "un rayon"}, "film-2", "film-1", "texte", 7]
    r = f({"items": L})["items"]
    verifier("listes : seuls les titres permis restent, le reste n'est pas touché", r == [L[0], L[4], L[9], "film-1", "texte", 7], r)
    verifier("autre profil : rien n'est changé", f({"items": L}, enfant=False)["items"] == L)
    r = f({"une": {"type": "movie", "tmdb": 2}, "films": {"movie:2": "x", "movie:1": "y"}, "rayons": [{"items": [{"type": "tv", "tmdb": 3}]}]})
    verifier("champs, tables et listes imbriquées", r == {"une": None, "films": {"movie:1": "y"}, "rayons": [{"items": []}]}, r)
    verifier("/w/medias/index : ni nom ni identifiant refusé", f({"ba": [1], "logos": ["movie:1", "movie:2", "tv:3"], "noms": {"movie:1": "a", "movie:2": "b", "tv:3": "c"}}) == {"ba": [1], "logos": ["movie:1"], "noms": {"movie:1": "a"}})
    r = f({"type": "movie", "tmdb": 2, "titre": "b", "resume": "secret"})
    verifier("fiche d'un titre refusé : seulement le refus", r["refuse"] is True and "resume" not in r and "titre" not in r, r)
    verifier("/w/serie/saisons : une série sans type est reconnue", f({"ok": True, "tmdb": 3, "titre": "Série adulte"}, "/w/serie/saisons?tmdb=3").get("refuse") is True)
    verifier("semaine du foyer, suivis et journal : vides", all("parent" not in json.dumps(f({"profils": {"parent": 1}, "lignes": [{"titre": "parent"}]}, c)) for c in ("/w/foyer/semaine", "/w/foyer/suivis", "/w/intel/journal")))
    n = len(APPELS)
    f({"items": [{"type": "tv", "tmdb": 60}] * 5})
    verifier("titre d'ailleurs : règle demandée une seule fois", len(APPELS) == n, APPELS)
    sys.modules["portail"].ok_enfants = lambda g, t: 1 / 0
    verifier("règle injoignable : retiré dans le doute", f([{"type": "movie", "tmdb": 77}]) == [])
    for ch, att in (("/w/fiche?type=movie&tmdb=2", True), ("/w/serie/saisons?tmdb=3", True), ("/w/regarder?type=tv&tmdb=3&s=1&e=1", True), ("/w/options?type=movie&tmdb=1", False), ("/w/meme-saga?tmdb=2", True),
                    ("/w/inconnue?tmdb=2", True), ("/w/fiche?type=movie&tmdb=abc", False), ("/api/dispo?type=movie&tmdb=2", False)):
        h = H(ch)
        verifier("garde « %s » : %s" % (ch, "arrêtée" if att else "laissée"), FE.garde(h, ch.split("?")[0]) is att and (not att or h.rep[1]["refuse"] is True))
    verifier("garde : un adulte passe", FE.garde(H("/w/fiche?type=movie&tmdb=2", False), "/w/fiche") is False)
    verifier("paramètre ?profil=enfants suffit", FE.actif(H("/w/x?profil=enfants", False)) and not FE.actif(H("/w/x?profil=parent", False)))
    s = lire_app("serveur.py")
    verifier("branchement : toute réponse JSON d'un GET et toute demande passent par le filtre", "corps = filtre_enfants.filtrer(self, corps)" in s and s.index("filtre_enfants.garde(self, chemin)") < s.index('foyer.route(self, "GET", chemin)'))
    # aucune route n'écrit du JSON sans passer par envoyer()
    direct = [(n, l.strip()) for n in sorted(os.listdir(APP)) if n.endswith(".py") and n != "serveur.py" for l in lire_app(n).split("\n") if "wfile.write(" in l and "json" in l]
    verifier("aucune réponse JSON hors du filtre (sauf le flux de l'assistant, un POST)", all(n == "assistant.py" for n, _ in direct), direct)

    # ---- rétrospective : lignes reconstituées
    del sys.modules["portail"]
    import retro, recap, biblio
    auj = datetime.datetime.combine(datetime.date.today(), datetime.time(12)).timestamp()
    J = [{"type": "episode", "serie": "W", "tmdb": 9, "tmdb_serie": 9, "s": 1, "e": i, "debut": auj, "fin": auj + 60, "vu_s": 3600, "termine": True, "reconstitue": True, "qui": "parent"} for i in range(1, 31)]
    J += [{"type": "movie", "tmdb": 5, "titre": "Film", "debut": auj, "fin": auj + 5400, "vu_s": 5400, "termine": True, "qui": "parent"},
          {"type": "episode", "serie": "G", "tmdb": 8, "tmdb_serie": None, "s": 2, "e": 6, "debut": auj, "fin": auj + 2500, "vu_s": 2520, "termine": True, "qui": "camille"},
          {"type": "episode", "serie": "G", "tmdb": 8, "tmdb_serie": None, "s": 2, "e": 6, "debut": auj + 3000, "fin": auj + 5500, "vu_s": 600, "termine": True, "qui": "camille"}]
    j_ = datetime.date.today().isoformat()
    REL = {"maj": 1, "films": [{"tmdb": "6", "titre": "R", "vu": 1, "der": j_, "min": 100, "genres": []}] * 2 + [{"tmdb": "5", "titre": "Film", "vu": 1, "der": j_, "min": 90, "genres": []}],
           "series": [{"id": 1, "titre": "W", "tmdb": "9", "vus": 0, "total": 32, "der": "", "genres": []}, {"id": 2, "titre": "G", "tmdb": "8", "vus": 0, "total": 400, "der": "", "genres": []}],
           "episodes": [{"s": 1, "se": 1, "ep": 31, "vu": 1, "der": j_, "min": 60}, {"s": 1, "se": 1, "ep": 1, "vu": 1, "der": j_, "min": 60}]}
    ecrire(D + "/releve.json", REL)
    retro.RELEVE = biblio.RELEVE = D + "/releve.json"
    retro.journal = lambda: [dict(x) for x in J]
    titres = {"movie": [], "tv": [{"tmdbId": 9, "title": "W"}, {"tmdbId": 8, "title": "G"}]}
    dispo = types.SimpleNamespace(titres_arr=lambda g: titres[g])
    retro.CTX.update(dispo=dispo, log=print)
    biblio.CTX.update(dispo=dispo)
    sys.modules["foyer"] = types.SimpleNamespace(attribuer_journal=lambda J: J, proprietaire_defaut=lambda g, t: "parent", donnees=lambda p: "parent", connu=lambda p: p in ("parent", "camille", "enfants"), enfant=lambda p: p == "enfants",
                                                 qui=lambda: None)
    ev = retro.evenements()[0]
    verifier("lignes reconstituées : aucun temps, l'épisode reste compté", sum(e["min"] for e in ev if e.get("serie") == "W" and e["debut"]) == 0 and sum(1 for e in ev if e.get("serie") == "W") == 31)
    verifier("deux fichiers du même titre dans le relevé : une fois", sum(1 for e in ev if e.get("tmdb") == 6) == 1)
    d = retro.calcul(datetime.date.today().strftime("%Y"), "parent")
    verifier("plus longue soirée : sans les lignes reconstituées", d["soiree"]["min"] < 400, d["soiree"])
    a, b = biblio.stats("parent"), biblio.stats("camille")
    verifier("Bilan de Parent : union sans doublon", (a["episodes_vus"], a["films_vus"]) == (31, 2), (a["episodes_vus"], a["films_vus"]))
    verifier("Bilan de Camille : le sien", (b["episodes_vus"], b["films_vus"], b["heures_total"]) == (1, 0, 1), (b["episodes_vus"], b["films_vus"], b["heures_total"]))
    verifier("séries en cours : mêmes épisodes que le total", [(x["titre"], x["vus"]) for x in a["en_cours"]] == [("W", 31)] and [(x["titre"], x["vus"]) for x in b["en_cours"]] == [("G", 1)], (a["en_cours"], b["en_cours"]))
    MEMO = {}
    biblio.CTX["portail"] = types.SimpleNamespace(memo=lambda c, t, f: MEMO.setdefault(c, f()) if c not in MEMO else MEMO[c])
    biblio.series_pause, biblio.sante = (lambda: ([], [])), (lambda: {})
    verifier("Bilan : un cache par profil", biblio.bilan("parent")["stats"]["episodes_vus"] == 31 and biblio.bilan("camille")["stats"]["episodes_vus"] == 1 and biblio.bilan("enfants") == {"absent": True} and len(MEMO) == 2, list(MEMO))
    P = lambda f_, e: (recap.profil_spectateur({"heures": 3, "n_films": f_, "n_episodes": e}) or {}).get("texte", "")
    verifier("répartition : pas de phrase si films ou séries vaut zéro", "égales" not in P(0, 2) + P(1, 0) and "égales" in P(2, 3), (P(0, 2), P(1, 0)))
    # ---- contrat « vus » : une seule donnée pour tous les écrans
    import sqlite3, serie, vus, vues
    M = int(t0 := time.time()) - 3600
    os.makedirs(F + "/vus")
    EP = lambda s_, e_, o="tele", ts=0: {"s": s_, "e": e_, "quand": M - 86400, "origine": o, "temps_s": ts}
    ecrire(F + "/vus/parent.json", {"profil": "parent", "maj": M, "totaux": {"films_vus": 1, "episodes_vus": 4, "temps_s": 36040}, "films": [{"cle": "film-5", "tmdb": 5, "titre": "Film", "quand": None, "origine": "note"}],
        "series": [{"cle": "serie-9", "tmdb": 9, "titre": "W", "vus": 2, "vus_presents": 2, "presents": 3, "finie": False, "quand": M - 86400, "dernier_vu": {"s": 1, "e": 2}, "episodes": [EP(1, 1), EP(1, 2, "marque")],
                    "prochain": {"s": 1, "e": 3, "etat": "chez_toi", "date": None, "libelle": "Prochain épisode : S1 É3"}},
                   {"cle": "serie-8", "tmdb": 8, "titre": "G", "vus": 2, "vus_presents": 2, "presents": 2, "finie": True, "quand": M - 86400, "dernier_vu": {"s": 1, "e": 2}, "episodes": [EP(1, 1), EP(1, 2)],
                    "prochain": {"s": 2, "e": 1, "etat": "pas_chez_toi", "date": None, "libelle": "Suite pas encore chez toi : S2 É1"}}]})
    vus.DB = D + "/vus.db"
    serie.CTX.update(dispo=types.SimpleNamespace(titres_arr=lambda g: [{"id": 1, "tmdbId": 9}] if g == "tv" else []))
    serie.releve = lambda: {"series": {"1": {"titre": "W", "saisons": [{"saison": 1, "episodes": [{"e": i, "etat": "au_niveau", "image": "1080p WEB"} for i in (1, 2, 3)]}]}}}
    retro.journal = lambda: [{"type": "episode", "serie": "W", "tmdb": 9, "s": 1, "e": 1, "debut": M - 90000, "fin": M - 86400, "vu_s": 3600, "termine": True, "qui": "parent"},
                             {"type": "episode", "serie": "W", "tmdb": 9, "s": 1, "e": 2, "debut": M - 80000, "fin": M - 80000, "vu_s": 0, "termine": True, "origine": "marquage", "qui": "parent"}]
    b = biblio.stats("parent")
    verifier("contrat : totaux et séries en cours du Bilan", (b["films_vus"], b["episodes_vus"], b["heures_total"]) == (1, 4, 10) and [(x["titre"], x["vus"], x["total"], x["suite"]) for x in b["en_cours"]] == [("W", 2, 3, "Prochain épisode : S1 É3")], b["en_cours"])
    P_ = [e for e in retro.evenements()[0]]
    verifier("contrat : temps des séances seulement, marquage compté sans séance", sum(e["min"] for e in P_) == 60 and sum(1 for e in P_ if e["compte"]) == 4 and sum(1 for e in P_ if e.get("marque")) == 1, P_)
    verifier("contrat : épisode suivant de la fiche", serie.vue(9, "parent")["suivant"]["e"] == 3 and vues.suivant(8, "parent")["etat"] == "pas_chez_toi" and vues.suivant(8, "parent")["pret"] is False)
    x = vues.fiche({"ok": True, "kodi": False, "connu": False}, "tv", 9, "parent")
    verifier("télé éteinte : l'état vu vient de la station", x["connu"] and (x["serie"]["vus"], x["serie"]["total"]) == (2, 3) and x["serie"]["prochain"]["e"] == 3, x)
    x = vues.fiche({"ok": True, "connu": True, "saisons": {"1": {"episodes": {"1": {"etat": "nonvu", "pct": 0}, "2": {"etat": "vu"}, "3": {"etat": "vu", "lu": "2020-01-01"}}}}, "serie": {}}, "tv", 9, "parent")
    verifier("fiche : la donnée commune l'emporte sur un vieil état de la télé", [x["saisons"]["1"]["episodes"][i]["etat"] for i in "123"] == ["vu", "vu", "nonvu"], x)
    c_ = vus.con()
    c_.execute("INSERT INTO actions (quand, genre, tmdb, portee, saison, episode, action, etat) VALUES (?, 'tv', 9, 'episode', 1, 3, 'vu', 'attente')", (M + 10,))
    c_.execute("INSERT INTO actions (quand, genre, tmdb, portee, action, etat) VALUES (?, 'movie', 5, 'film', 'nonvu', 'faite')", (M + 11,))
    c_.execute("INSERT INTO actions (quand, genre, tmdb, portee, action, etat) VALUES (?, 'movie', 7, 'film', 'vu', 'annulee')", (M + 12,))
    c_.execute("INSERT INTO actions (quand, genre, tmdb, portee, action, etat) VALUES (?, 'tv', 8, 'serie', 'nonvu', 'faite')", (M - 12,))
    c_.commit()
    c_.close()
    V = vues.de("parent")
    verifier("gestes plus récents superposés, anciens et annulés ignorés", V["films"] == {} and V["series"][9]["finie"] and V["series"][9]["vus_presents"] == 3 and V["totaux"]["episodes_vus"] == 5 and 8 in V["series"], V["totaux"])
    for mauvais in ([], {"maj": "x"}, {"maj": 1, "films": 3, "series": {}}):
        ecrire(F + "/vus/parent.json", mauvais)
        os.utime(F + "/vus/parent.json", (time.time() + len(str(mauvais)), time.time() + len(str(mauvais))))
        verifier("fichier « vus » abîmé %r : ancien calcul, jamais d'erreur" % (mauvais,), vues.de("parent") is None and biblio.stats("parent")["pret"])
    import notifs
    verifier("alerte réglée : grisée, jamais grave", "clos" in notifs.ligne({"id": "n-1", "type": "probleme", "titre": "x", "phrase": "Réglé.", "quand": 1, "lu": True, "clos": True, "grave": True}) and notifs.ligne({"id": "n-1", "type": "probleme", "titre": "x", "phrase": "Réglé.", "quand": 1, "lu": True, "clos": True, "grave": True})["grave"] is False and ".nc-e.clos" in lire_app("notifs.js"))
    # ---- arrivées, disque
    t = time.time()
    ecrire(F + "/nouveau.json", {"sept_jours": {"jours": [{"date": t, "titres": [{"genre": "tv", "tmdb": 7, "titre": "Série", "quand": t, "quoi": "saison", "saison": i} for i in (1, 2, 3)] + [{"genre": "movie", "tmdb": 1, "titre": "F", "quand": t, "quoi": "film"}]}]}})
    n = accueil.nouveau()
    verifier("arrivées : le même nombre que Sorties, et le nombre de titres", n and n["arrivees"] == 4 and n["phrase"].startswith("4 arrivées cette semaine (2 titres)"), n)
    import intelligence
    E = {"projection": [{"date": "2026-12-25", "wd_libre_go": 2343}, {"date": "2027-01-04", "wd_libre_go": 2071}, {"date": "2027-02-23", "wd_libre_go": 2617}]}
    intelligence.lire = lambda n: E if "espace" in n else {"ligne_bilan": "réglage changé : qualité.c2_remux : actif → coupe.", "resume": {}, "quand": t}
    x = intelligence.etat()
    verifier("place libre : le point bas est dit", "d'abord 2\u202f071 Go le 4 janvier" in x["espace"] and "2\u202f617 Go le 23 février" in x["espace"], x["espace"])
    verifier("surveillance : aucune ligne de machine", "c2_" not in x["superviseur"] and x["superviseur"].startswith("Surveillance"), x["superviseur"])
    E["projection"][1]["wd_libre_go"] = 2500
    verifier("place libre : pas de point bas inutile", "d'abord" not in intelligence.etat()["espace"])
    # ---- collections
    import collec
    ecrire(D + "/collections.json", {"maj": 1, "films": {str(i): {"t": "T%d" % i} for i in range(1, 131)}, "collections": [{"id": "x", "groupe": "vitrines", "titre": "X", "sous": "", "n": 130, "items": list(range(1, 131))}]})
    collec.FICHIER = D + "/collections.json"
    c = [collec.liste("parent", "x", 60, depuis=k)["collections"][0] for k in (0, 60, 120)]
    verifier("collection : 60 à la fois, sans trou ni doublon", [i["tmdb"] for y in c for i in y["items"]] == list(range(1, 131)) and all(y["possibles"] == 130 for y in c) and c[2]["items"][0]["rang"] == 121)
    N = []
    collec._ok_enfants = lambda i, f: N.append(i) or True
    sys.modules["portail"] = types.SimpleNamespace(exclusions=lambda: {"mtime": 1})
    r1 = collec.liste("enfants", "x", 60)["collections"][0]
    n = len(N)
    collec.liste("enfants", "x", 60)
    verifier("collections Enfants : même marque que la Médiathèque, règle gardée en mémoire", 2 not in [i["tmdb"] for i in r1["items"]] and len(N) == n and r1["n"] == 129, (r1["n"], n, len(N)))
    js = lire_app("collec.js")
    verifier("« 60 sur N » et « Suite »", "data-csuite" in js and " sur ${nb(t)}" in js)
    nv = json.loads(lire_app("nouveautes.json"))["entrees"]
    txt = json.dumps(nv, ensure_ascii=False)
    verifier("nouveautés : à jour, sans adresse ni outil, corbeille de 14 jours", len(nv) >= 5 and nv[0]["date"] >= "2026-12-26" and not re.search(r"\d+\.\d+\.\d+\.\d+|60 jours|Kodi|Homepage|AllDebrid|[\U0001F000-\U0001FAFF]", txt) and "14 jours" in txt)
    rj = lire_app("retro.js")
    verifier("santé des fichiers : à traiter, puis le total", "n_a_traiter" in rj and "signalements en tout" in rj)

    # ---- toutes les routes de lecture, en service, sous le profil Enfants
    if "--service" in sys.argv:
        src = open(os.path.join(RACINE, "scripts", "pwa_essai_commun.py"), encoding="utf-8").read()
        R = sorted(set(re.findall(r'"(/w/[a-z/.-]+)"', src[src.index("LECTURES = {"):src.index("}", src.index("LECTURES = {"))])))
        DATA = os.path.join(RACINE, "config", "demandes", "data")
        IX = json.load(open(DATA + "/fonctions/fiches/index.json"))["titres"]
        MARQ = {(("movie" if x["cle"].startswith("film") else "tv"), int(x["cle"].split("-")[1])): x.get("enfants") is True for x in IX}
        EX = json.load(open(DATA + "/enfants-exclusions.json"))
        ids = lambda v: {int(k) for k in (v or []) if str(k).isdigit()}
        INTERD = {("movie", i) for i in ids(EX.get("movie"))} | {("tv", i) for i in ids(EX.get("tv"))} | {k for k, v in MARQ.items() if not v}
        fa, sa = next(k for k, v in MARQ.items() if k[0] == "movie" and not v), next(k for k, v in MARQ.items() if k[0] == "tv" and not v)

        def lire(ch):
            q = urllib.request.Request("http://127.0.0.1:8480" + ch, headers={"X-Essai-Navigateur": "1", "X-Profil": "enfants"})
            try:
                with urllib.request.urlopen(q, timeout=90) as r:
                    b = r.read()
            except urllib.error.HTTPError as e:
                b = e.read()
            try:
                return json.loads(b)
            except ValueError:
                return None

        def fautes(x, ou=""):
            if isinstance(x, list):
                return [y for i, v in enumerate(x) for y in fautes(v, ou)]
            if isinstance(x, dict):
                o = [] if x.get("refuse") is True else [k for k in [FE.identite(x)] if k and k in INTERD]
                return [(ou, k) for k in o] + [y for k, v in x.items() for y in fautes(v, ou + "." + str(k))]
            m = FE.CLE.fullmatch(x) if isinstance(x, str) else None
            return [(ou, x)] if m and (FE.GENRES[m.group(1)], int(m.group(2))) in INTERD else []
        nom = next(x["titre"] for x in IX if x["cle"] == "film-%d" % fa[1])
        vus_ = 0
        for c in R:
            for p in ("?profil=enfants", "?profil=enfants&type=movie&tmdb=%d" % fa[1], "?profil=enfants&type=tv&tmdb=%d&saison=1&s=1&e=1" % sa[1]) + (("?profil=enfants&q=" + urllib.request.quote(nom),) if c == "/w/chercher" else ()):
                d = lire(c + p)
                f_ = fautes(d)
                vus_ += 1
                if f_:
                    verifier("en service : %s%s" % (c, p.split("&", 1)[-1]), False, f_[:4])
        verifier("en service : %d lectures sur %d routes, aucun titre exclu" % (vus_, len(R)), KO == 0 and vus_ > 100, vus_)
finally:
    shutil.rmtree(D, ignore_errors=True)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
