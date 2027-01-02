#!/usr/bin/env python3
"""pwa-suite-20261224, lot Ce soir (26/12) : « Ce soir » (/w/ce-soir), « Du même réalisateur » (/w/meme-realisateur), équipe cliquable de la fiche,
Collections montées au défilement avec leur historique. Essai HORS LIGNE sur un dossier temporaire ; aucune requête, aucun service.
Usage : python3 -I pwa-soir-20261226-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, sys, tempfile, types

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


D = tempfile.mkdtemp(prefix="pwa-soir-")
F = D + "/fonctions"
os.makedirs(F + "/fiches")
os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=F)
sys.path.insert(0, APP)
sys.dont_write_bytecode = True
N = [0]


def ecrire(nom, d):
    ch = F + "/" + nom
    with open(ch, "w", encoding="utf-8") as h:
        h.write(d if isinstance(d, str) else json.dumps(d))
    N[0] += 10 ** 9                                         # date de fichier toujours différente : relu à coup sûr
    os.utime(ch, ns=(10 ** 18 + N[0], 10 ** 18 + N[0]))


class H:
    def __init__(s, chemin, impose=None, web=True):
        s.path, s.impose, s.web, s.rep = chemin, impose, web, None

    def profil_impose(s):
        return s.impose

    def exiger_web(s):
        return s.web

    def envoyer(s, code, corps, *a):
        s.rep = (code, corps)


def T(tmdb, titre, raison="Parce que.", genre="movie", **k):
    return dict({"genre": genre, "tmdb": tmdb, "titre": titre, "raison": raison, "ligne": "1 h 40 · 4K HDR", "episode": None, "affiche": "https://image.tmdb.org/t/p/w342/a.jpg"}, **k)


try:
    import accueil, ce_soir, filtre_enfants
    INDEX = [{"cle": "film-%d" % i, "titre": "F%d" % i, "enfants": i in (1, 2, 4)} for i in range(1, 9)] + [{"cle": "serie-50", "titre": "S", "enfants": False}]
    ecrire("fiches/index.json", {"titres": INDEX})
    VIVANTS = {"movie": [{"tmdbId": i, "hasFile": i != 7} for i in range(1, 9)], "tv": [{"tmdbId": 50, "statistics": {"episodeFileCount": 3}}]}
    sys.modules["dispo"] = types.SimpleNamespace(titres_arr=lambda g: VIVANTS[g])
    sys.modules["portail"] = types.SimpleNamespace(exclu=lambda g, t, *n: t == 4, ok_enfants=lambda g, t: t in (1, 2))
    import filtre_enfants as FE_   # parcours-20261227 : dans l'application, ces verdicts sont préparés dès la première réponse
    [FE_.refuse("movie", t) for t in (1, 2)]
    sys.modules["foyer"] = types.SimpleNamespace(COURANT=types.SimpleNamespace(), qui=lambda: "camille", enfant=lambda p: p == "enfants", connu=lambda p: p in ("parent", "camille", "enfants"))
    sys.modules["gestes"] = types.SimpleNamespace(titres_ecartes=lambda p: {("movie", 5)} if p == "camille" else set())
    sys.modules["vues"] = types.SimpleNamespace(de=lambda p: {"films": {6: {"quand": 2000}, 3: {"quand": 500}}} if p == "parent" else None)
    sys.modules["memesaga"] = types.SimpleNamespace(saga=lambda t, p, e: {"films": [{"tmdb": 3}]})
    C = lambda **k: dict({"episode": [], "deux_heures": []}, **k)
    BON = {"maj": 1000, "creneaux": [{"id": "episode", "libelle": "Un épisode"}, {"id": "deux_heures", "libelle": "2 h"}, {"id": 3}, "x"],
           "groupes": [{"id": "parent", "libelle": "Parent seul", "profils": ["parent"], "enfants": False}, {"id": "camille", "libelle": "Camille seul", "profils": ["camille"], "enfants": False},
                       {"id": "parent+camille", "libelle": "Parent et Camille", "profils": ["parent", "camille"], "enfants": False}, {"id": "famille", "libelle": "Avec les enfants", "profils": ["parent", "enfants"], "enfants": True}],
           "propositions": {"parent": {"confiance": None, "creneaux": C(episode=[T(50, "S", "La suite est prête : S1 É10. (47 min)", "tv", episode="S01E10", ligne="47 min")],
                                                                      deux_heures=[T(1, "a"), T(1, "a"), T(3, "vu avant"), T(6, "vu depuis"), T(7, "sans fichier"), T(99, "pas chez soi"), T(8, "sans raison", ""), "abîmé", T(None, "x")])},
                            "camille": {"confiance": "Encore peu de signaux.", "creneaux": C(deux_heures=[T(5, "écarté"), T(2, "b")])},
                            "parent+camille": {"creneaux": C(deux_heures=[T(5, "écarté"), T(2, "b", "Aucun de vous deux ne l'a vu ; Parce que tu as mis « Le Titre » dans Ma liste.")])},
                            "famille": {"confiance": "Adaptés.", "creneaux": C(deux_heures=[T(1, "a"), T(3, "adulte"), T(4, "exclu à la main"), T(2, "b")])}}}
    ecrire("ce-soir.json", BON)

    def appel(ch, **k):
        h = H(ch, **k)
        return ce_soir.route(h, "GET", ch.split("?")[0]) and h.rep

    code, r = appel("/w/ce-soir?profil=camille")
    G = {g["id"]: g for g in r["groupes"]}
    ids = lambda g, c="deux_heures": [x["tmdb"] for x in G[g]["titres"][c]]
    verifier("quatre groupes, créneaux abîmés écartés", code == 200 and list(G) == ["parent", "camille", "parent+camille", "famille"] and [c["id"] for c in r["creneaux"]] == ["episode", "deux_heures"], r)
    verifier("groupe proposé d'abord : celui du profil", r["defaut"] == "camille" and ce_soir.ce_soir("parent", False)["defaut"] == "parent")
    verifier("chez soi seulement, une fois, avec raison, pas vu depuis le calcul", ids("parent") == [1, 3], ids("parent"))
    verifier("« Pas pour moi » d'un des spectateurs respecté", ids("camille") == [2] and ids("parent+camille") == [2])
    verifier("avec les enfants : filtre commun titre par titre", ids("famille") == [1, 2], ids("famille"))
    s = G["parent"]["titres"]["episode"][0]
    verifier("épisode : raison sans durée répétée, ligne complète", (s["type"], s["raison"], s["ligne"], s["episode"]) == ("tv", "La suite est prête : S1 É10.", "S1 · É10 · 47 min", "S1 · É10"), s)
    verifier("noms sans « seul », phrase de confiance", G["camille"]["libelle"] == "Camille" and G["camille"]["confiance"] == "Encore peu de signaux." and G["parent"]["confiance"] == "")
    verifier("raison du couple : majuscule corrigée, titres intacts", G["parent+camille"]["titres"]["deux_heures"][0]["raison"] == "Aucun de vous deux ne l'a vu ; parce que tu as mis « Le Titre » dans Ma liste.")
    for ch, k in (("/w/ce-soir?profil=enfants", {}), ("/w/ce-soir", {"impose": "enfants"})):
        r = appel(ch, **k)[1]
        verifier("profil Enfants (%s) : groupe famille seul" % (k or "adresse"), r["enfants"] is True and [g["id"] for g in r["groupes"]] == ["famille"] and [x["tmdb"] for x in r["groupes"][0]["titres"]["deux_heures"]] == [1, 2], r)
    sys.modules["dispo"].titres_arr = lambda g: 1 / 0
    r = ce_soir.ce_soir("parent", False)
    verifier("liste vivante en panne : l'index de la médiathèque décide", [x["tmdb"] for x in r["groupes"][0]["titres"]["deux_heures"]] == [1, 3, 7], r["groupes"][0])
    sys.modules["dispo"].titres_arr = lambda g: VIVANTS[g]
    MAUVAIS = ["", "{", "[]", "null", "3", {}, {"groupes": 3, "propositions": []}, {"groupes": [None, {"id": 4}], "creneaux": "x", "propositions": {"parent": 3}}, dict(BON, propositions={"parent": {"creneaux": []}}),
               dict(BON, propositions={"parent": {"creneaux": {"deux_heures": [{"tmdb": {}}, {"tmdb": 1, "titre": 3}, [], None]}}}), dict(BON, groupes=[{"id": "parent", "profils": 5}]), dict(BON, maj="x")]
    rates = []
    for m in MAUVAIS:
        ecrire("ce-soir.json", m)
        c, r = appel("/w/ce-soir")
        if c != 200 or r["ok"] is not True or not isinstance(r["groupes"], list):
            rates.append(m)
    os.remove(F + "/ce-soir.json")
    verifier("fichier absent, vide ou abîmé (%d formes) : 200, jamais d'erreur" % (len(MAUVAIS) + 1), not rates and appel("/w/ce-soir")[1]["groupes"] == [], rates)
    x = ce_soir.ce_soir
    ce_soir.ce_soir = lambda *a: 1 / 0
    verifier("panne inattendue : 200, réponse vide", appel("/w/ce-soir") == (200, {"ok": True, "enfants": True, "maj": 0, "defaut": None, "creneaux": [], "groupes": []}))
    ce_soir.ce_soir = x
    verifier("identifiants exigés, lecture seule, autres routes laissées", appel("/w/ce-soir", web=False) is None and ce_soir.route(H("/w/ce-soir"), "POST", "/w/ce-soir") is False and ce_soir.route(H("/w/x"), "GET", "/w/x") is False)

    # ---- du même réalisateur
    CA = lambda i, p="Une Personne": {"cle": "film-%d" % i, "genre": "movie", "tmdb": i, "titre": "F%d" % i, "annee": 2000 + i, "affiche": "https://image.tmdb.org/x.jpg", "personne": p}
    ecrire("fiches/film-1.json", {"meme_realisateur": {"phrase": "Du même réalisateur chez toi", "titres": [CA(1), CA(2), CA(2), CA(3), CA(4, "Autre"), CA(7), CA(99), CA(8)]}, "saga": {"volets": [{"tmdb": 8}]}})
    r = appel("/w/meme-realisateur?type=movie&tmdb=1")[1]
    verifier("même réalisateur : chez soi, sans le film ouvert ni ceux de la saga", [x["tmdb"] for x in r["items"]] == [2, 4] and r["titre"] == "Du même réalisateur" and r["qui"] == "Une Personne et Autre", r)
    import filtre_enfants as FE
    h = H("/w/meme-realisateur?type=movie&tmdb=1&profil=enfants")
    verifier("même réalisateur, profil Enfants : filtre commun à la sortie", [x["tmdb"] for x in FE.filtrer(h, r)["items"]] == [2] and FE.garde(H("/w/meme-realisateur?type=movie&tmdb=3&profil=enfants"), "/w/meme-realisateur") is True)
    verifier("fiche absente, adresse abîmée : aucun rayon, 200", all(appel("/w/meme-realisateur" + q) == (200, dict(appel("/w/meme-realisateur" + q)[1], items=[])) for q in ("?type=movie&tmdb=12345", "?type=movie&tmdb=../x", "?type=x&tmdb=1", "")))
    ecrire("fiches/film-2.json", {"meme_realisateur": {"phrase": 3, "titres": [None, 4, {"tmdb": "x"}]}})
    verifier("fiche abîmée : aucun rayon", appel("/w/meme-realisateur?type=movie&tmdb=2")[1]["items"] == [])

    # ---- branchement et écran (lecture des fichiers)
    s, p, js, co, sw = (lire_app(n) for n in ("serveur.py", "page.html", "ce_soir.js", "collec.js", "sw.js"))
    verifier("serveur : module, route et script branchés", "import ce_soir" in s and 'ce_soir.route(self, "GET", chemin)' in s and 'STATIQUES["/ce_soir.js"]' in s)
    verifier("page : ce_soir.js après accueil.js et design.js, dans le paquet", 0 < p.index('src="/design.js') < p.index('src="/accueil.js') < p.index('<script src="/ce_soir.js?v='))
    verifier("fiche : acteurs et réalisateur en boutons, résumé « Équipe » toujours lisible", 'data-pers="${esc(c.nom)}"' in p and 'role:"Réalisation"' in p and 'data-pers' in js and '<span><button type="button" class="pers"' in p)
    verifier("nom touché : recherche existante, sans route neuve", "designRecherche.ouvrir()" in js and "/w/chercher" not in js)
    verifier("aucune écriture, aucune recherche de version", not re.search(r'method:|POST|/w/versions|/w/options|/w/demander|/w/action', js))
    verifier("cibles de 44 px, mouvement réduit respecté", "min-height:44px" in js and "min-height:52px" in js and "prefers-reduced-motion:no-preference" in js)
    emoji = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50]")
    verifier("aucun émoji, icônes du sprite", not emoji.search(js + co) and all('id="i-%s"' % i in "".join(lire_app(n) for n in ("page.html", "design.js", "navigation.js")) for i in ("moon", "chevron-right", "rotate-cw", "check")))
    m = re.search(r"const PAS=(\d+)", co)
    verifier("Collections : 10 à 12 rayons montés, la suite au défilement", m and 10 <= int(m.group(1)) <= 12 and "IntersectionObserver" in co and "VIS.slice(N,N+PAS)" in co and "vis.map(section)" not in co)
    verifier("Collections : une entrée d'historique, position rendue", "history.pushState(e" in co and "GARDE={f,y,x}" in co and "placer(g.y)" in co and 'data-cretour' in co)
    verifier("entrées de Collections par la même porte", "window.collecAller" in lire_app("navigation.js") and "window.collecAller" in lire_app("accueil.js") and 'replaceState(null,"","#collections")' not in co + lire_app("navigation.js"))

    def lum(h_):
        v = [int(h_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
        return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]
    regle = re.search(r"\.coll-vu\{([^}]*)\}", co).group(1)
    fond = 255 * (1 - .72)                                   # pire cas : fond noir à 72 % posé sur une affiche blanche
    cont = (lum(re.search(r"color:(#[0-9A-Fa-f]{6})", regle).group(1)) + .05) / (lum("#%02x%02x%02x" % ((int(fond),) * 3)) + .05)
    verifier("badge « Vu » : lisible sur toute affiche, dans les deux thèmes (%.1f:1)" % cont, "rgba(0,0,0,.72)" in regle and "--b-ok" not in regle and cont >= 4.5, regle)
finally:
    shutil.rmtree(D, ignore_errors=True)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
