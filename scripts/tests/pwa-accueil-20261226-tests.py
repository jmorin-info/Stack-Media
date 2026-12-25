#!/usr/bin/env python3
"""pwa-suite-20261224, lot Accueil (26/12), seconde partie : /w/accueil (accueil.py), Médiathèque sur fiches/index.json, la une sur reprises.json.
Essai HORS LIGNE : dossier temporaire, faux gestionnaire ; aucune requête, aucune écriture hors du dossier temporaire.
Usage : python3 -I pwa-accueil-20261226-tests.py [DOSSIER_APP]"""
import json, os, shutil, sys, tempfile, time, types

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


D = tempfile.mkdtemp(prefix="pwa-accueil-")
F = os.path.join(D, "fonctions")
os.makedirs(F + "/fiches")
os.makedirs(F + "/images")
os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=F)
sys.path.insert(0, APP)
sys.dont_write_bytecode = True
N = [0]


def ecrire(n, d):
    N[0] += 1
    f = os.path.join(F, n)
    with open(f, "w", encoding="utf-8") as h:
        h.write(d if isinstance(d, str) else json.dumps(d))
    os.utime(f, ns=(10 ** 18 + N[0], 10 ** 18 + N[0]))


class Foyer(types.ModuleType):
    pid = "parent"

    def qui(self):
        return self.pid

    def enfant(self, p):
        return p == "enfants"


FO = Foyer("foyer")
sys.modules["foyer"] = FO


class H:
    def __init__(self, chemin, impose=None, web=True):
        self.path, self.command, self.headers, self.impose, self.web, self.rep = chemin, "GET", {}, impose, web, None

    def exiger_web(self):
        if not self.web:
            self.rep = (401, {})
        return self.web

    def profil_impose(self):
        return self.impose

    def envoyer(self, c, d, *a, **k):
        json.dumps(d)
        self.rep = (c, d)


import accueil as A

T0 = time.time()


def appel(impose=None):
    h = H("/w/accueil", impose)
    assert A.route(h, "GET", "/w/accueil")
    return h.rep


def carte(i, g="movie", **k):
    p = "film" if g == "movie" else "serie"
    return dict({"cle": "%s-%d" % (p, i), "genre": g, "tmdb": i, "titre": "Titre %d" % i, "annee": 2000 + i, "affiche": "https://ex.org/%d.jpg" % i,
                 "affiche_distante": "https://ex.org/%d.jpg" % i, "affiche_locale": None, "enfants": False}, **k)


try:
    c, d = appel()
    verifier("aucun fichier : 200, rayons vides", c == 200 and d["ok"] and d["reprendre"] == [] and d["nouveau"] is None and d["rayons"] == [] and d["collections"] == [])
    ecrire("reprises.json", {"profils": {"parent": [
        carte(1, "tv", type="reprendre", episode="S02E05", pct=55, reste_min=22, pret=True, quand="2026-12-24",
              affiche_locale={"petite": "/data/fonctions/images/serie-1-affiche-185.webp", "grande": "/data/fonctions/images/serie-1-affiche-342.webp"}),
        carte(2, "tv", type="suite", episode="S01E10", pct=0, pret=True, quand="2026-12-24"), carte(3, "tv", type="a_jour", episode=None, pct=None),
        carte(4, "tv", type="suite", episode="S01E03", pret=False, manques=["il manque les sous-titres français"], quand="2026-12-20"),
        "texte", None, {"type": "suite"}, carte(5, type="reprendre", pct="beaucoup", reste_min=float("nan"), episode=7)], "enfants": [carte(9, type="reprendre", pct=10), carte(10, type="reprendre", pct=10, enfants=True)]}})
    R = appel()[1]["reprendre"]
    verifier("Reprendre : commencés et suites, jamais « à jour » ni une entrée abîmée", [x["tmdb"] for x in R] == [1, 2, 4, 5], R)
    verifier("Reprendre : ligne en mots, avancement, saison et épisode", R[0]["ligne"] == "S2 · É5 · reste 22 min" and R[0]["pct"] == 55 and (R[0]["s"], R[0]["e"]) == (2, 5)
             and R[1]["ligne"] == "S1 · É10 · prêt" and R[2]["ligne"].endswith("il manque les sous-titres français") and R[3]["pct"] == 0, [x["ligne"] for x in R])
    verifier("affiche locale d'abord (route de la page), adresse d'origine en repli", R[0]["poster"] == "/w/img/serie-1-affiche-342.webp" and R[1]["poster"] == "https://ex.org/2.jpg")
    V = types.ModuleType("vus")
    V.masques = lambda p: [{"ou": "reprendre", "type": "tv", "tmdb": 2, "quand": time.mktime((2026, 12, 25, 9, 0, 0, 0, 0, -1))},
                           {"ou": "reprendre", "type": "tv", "tmdb": 1, "quand": time.mktime((2026, 12, 20, 9, 0, 0, 0, 0, -1))}]
    sys.modules["vus"] = V
    verifier("« Retirer de Reprendre » : masqué, et revient si le titre est relu après", [x["tmdb"] for x in appel()[1]["reprendre"]] == [1, 4, 5])
    del sys.modules["vus"]

    jour = lambda n: T0 - n * 86400
    ecrire("nouveau.json", {"sept_jours": {"jours": [
        {"date": jour(0), "titres": [carte(20, "tv", quoi="episode", phrase="« X » : S01E01 et S01E02 arrivés.", quand=jour(0)), carte(21, quoi="montee", phrase="…", quand=jour(0)), 5]},
        {"date": jour(1), "titres": [carte(22, quoi="film", phrase="« Y : Z » est arrivé en 4K Dolby Vision.", quand=jour(1)), carte(20, "tv", quoi="episode", phrase="« X » : S01E03 arrivé.", quand=jour(1)),
                                     carte(23, "tv", quoi="saison", phrase="« W » : saisons 1 à 4 arrivées (32 épisodes).", quand=jour(1))]},
        {"date": jour(30), "titres": [carte(24, quoi="film", phrase="vieux", quand=jour(30))]}, None, {"titres": "x"}]}})
    nv = appel()[1]["nouveau"]
    verifier("Nouveau chez toi : arrivées seulement, une fois par titre, rien de vieux", [x["tmdb"] for x in nv["items"]] == [20, 22, 23] and nv["montees"] == 1, nv)
    verifier("Nouveau chez toi : jour et ligne en mots", [(x["jour"], x["ligne"]) for x in nv["items"]] == [("Aujourd'hui", "S1 · É1 et S1 · É2"), ("Hier", "4K Dolby Vision"), ("Hier", "Saisons 1 à 4 (32 épisodes)")],
             [(x["jour"], x["ligne"]) for x in nv["items"]])
    verifier("Nouveau chez toi : phrase du rayon", nv["phrase"] == "4 arrivées cette semaine (3 titres), et 1 titre en meilleure qualité.", nv["phrase"])

    ecrire("pour-toi.json", {"profils": {"parent": {"rayons": [
        {"id": "aime-film-1", "titre": "Parce que tu as aimé « A »", "raison": "Tu lui as donné 5 étoiles.", "titres": [carte(30, duree_min=163), carte(31, duree_min="long"), None]},
        {"id": "sans", "titre": "Sans raison", "titres": [carte(32)]}, {"id": "vide", "titre": "Vide", "raison": "r", "titres": []}, "x",
        {"id": "annonces-pour-toi", "titre": "Annoncés pour toi", "raison": "r", "a_venir": True, "titres": [carte(33, a_venir=True, quand="En salle le 3 février 2027.", dans_radarr=False)]}]}}})
    P = appel()[1]["rayons"]
    verifier("Pour toi : un rayon sans raison ou vide n'est pas montré", [r["id"] for r in P] == ["aime-film-1", "annonces-pour-toi"], P)
    verifier("Pour toi : durée en mots, valeur abîmée ignorée", [x["ligne"] for x in P[0]["items"]] == ["2 h 43", ""])
    verifier("Annoncés pour toi : marqués « à venir » (pas de lecture), date en phrase", P[1]["a_venir"] is True and P[1]["items"][0]["a_venir"] is True and "En salle" in P[1]["items"][0]["ligne"])
    FO.pid = "camille"
    verifier("un autre adulte ne reçoit jamais les reprises ni les rayons du titulaire", appel()[1]["reprendre"] == [] and appel()[1]["rayons"] == [])
    FO.pid = "parent"

    ecrire("sagas.json", {"sagas": [
        {"id": "saga-1", "nom": "Grande", "possedes": 9, "resume": "Tu en as 9 sur 9.", "profils": {"parent": {"vus": 0}}},
        {"id": "saga-2", "nom": "Annoncée", "possedes": 3, "annonce": {"t": T0 + 9e6, "phrase": "Prochain film annoncé : « B », en salle le 3 février 2027, en vidéo vers le 2 avril 2027 (date estimée)."}, "profils": {}},
        {"id": "saga-3", "nom": "Commencée", "possedes": 4, "annonce": None, "profils": {"parent": {"vus": 1, "prochain": 5, "phrase": "Le prochain : « C »."}}},
        {"id": "saga-4", "nom": "Seule", "possedes": 1}, {"id": None}, 3, {"id": "saga-5", "nom": "Sans date", "possedes": 2, "resume": "r", "annonce": {"t": None, "phrase": "sans date"}}]})
    C = appel()[1]["collections"]
    verifier("Collections : commencées, puis annoncées à une date, puis les plus grandes", [x["id"] for x in C] == ["saga-3", "saga-2", "saga-1", "saga-5"], C)
    verifier("Collections : phrase de l'annonce, sans la date vidéo (carte étroite)", C[1]["ligne"] == "Prochain film annoncé : « B », en salle le 3 février 2027.", C[1]["ligne"])
    verifier("Collections : seulement celles que l'écran sait ouvrir", [x["id"] for x in A.collections("parent", {"saga-1"})] == ["saga-1"])

    IDX = {"cles": ["film-40"], "titres": [
        {"cle": "film-40", "sorte": "animation", "titre": "Dessin", "annee": 2003, "duree_min": 83, "genres": ["Animation"], "enfants": True, "image": 6, "dv": True, "langues": ["fre"], "vu": {"parent": True}, "ajoute": 1798000000,
         "affiche": "/data/fonctions/images/film-40-affiche-342.webp"},
        {"cle": "serie-41", "sorte": "anime", "titre": "Série jap", "annee": "?", "genres": "x", "enfants": False, "image": None, "langues": None, "vu": [], "entame": {"parent": 23}, "ajoute": None},
        {"cle": "film-42", "sorte": "film", "titre": "Familial", "duree_min": 150, "enfants": True, "image": 3, "langues": ["eng"], "vu": {}}, {"cle": "film-43", "titre": None}, 8, {"cle": "../x", "titre": "y"},
        {"cle": "serie-44", "sorte": "serie", "titre": "Série enfants", "enfants": True, "duree_min": 23}]}
    ecrire("fiches/index.json", IDX)
    e = appel("enfants")[1]
    verifier("Enfants : trois rayons, titres « enfants » seulement, ni Pour toi, ni Nouveau, ni Collections", e["enfants"] is True and {r["titre"]: [x["tmdb"] for x in r["items"]] for r in e["rayons"]}
             == {"Dessins animés": [40], "Séries": [44], "Films": [42]} and e["nouveau"] is None and e["collections"] == [], e["rayons"])
    verifier("Enfants : reprise non marquée « enfants » écartée", [x["tmdb"] for x in e["reprendre"]] == [10])

    import mediatheque as M
    M.init({"titres": lambda g: []})
    v = M.liste(False, "parent")
    t = {x["id"]: x for x in v["titres"]}
    verifier("Médiathèque sur l'index : aucune fiche ouverte, titres lisibles seulement", sorted(t) == [40, 41, 42, 44] and v["n"] == {"films": 2, "series": 1, "animes": 1}, v["n"])
    verifier("Médiathèque : filtres 4K, Dolby Vision, français, moins de 2 h, enfants", set(t[40]["f"]) == {"4k", "dv", "fr", "court", "enf"} and t[42]["f"] == ["enf"], t[40]["f"])
    verifier("Médiathèque : vu et entamé par le profil seulement, installation sans date", t[40]["v"] is True and t[41]["en"] == 23 and t[41]["aj"] == 0 and M.liste(False, "camille")["titres"][0]["v"] is False)
    verifier("Médiathèque Enfants : filtre côté serveur", sorted(x["id"] for x in M.liste(True, "enfants")["titres"]) == [40, 42, 44])

    abimes = ["", "{illisible", "[]", "3", '"x"', "null", '{"profils": [], "sagas": {}, "sept_jours": 4, "titres": "x"}', '{"profils": {"parent": "x"}, "sagas": [[]], "sept_jours": {"jours": {}}, "titres": [null]}',
              '{"profils": {"parent": {"rayons": 5}}, "sagas": [{"id": 3, "nom": 4, "possedes": "x"}], "titres": [{"cle": 4}]}']
    mauvais = []
    for ab in abimes:
        for n in ("reprises.json", "nouveau.json", "pour-toi.json", "sagas.json", "fiches/index.json"):
            ecrire(n, ab)
        for imp in (None, "enfants"):
            try:
                r = appel(imp)
                if r[0] != 200 or not r[1]["ok"]:
                    mauvais.append((ab[:20], imp, r[0]))
            except Exception as x:
                mauvais.append((ab[:20], imp, type(x).__name__))
        try:
            M._C["v"] = None
            M.liste()
        except Exception as x:
            mauvais.append((ab[:20], "mediatheque", type(x).__name__))
    verifier("fichiers vides, illisibles ou d'un autre type : jamais une erreur", not mauvais, mauvais)
    h = H("/w/accueil", web=False)
    A.route(h, "GET", "/w/accueil")
    verifier("route réservée à la page ; GET seulement", h.rep[0] == 401 and A.route(H("/w/accueil"), "POST", "/w/accueil") is False)
finally:
    shutil.rmtree(D, ignore_errors=True)

js, dj, vj, uj, sv = lire("accueil.js"), lire("design.js"), lire("vitrine.js"), lire("une.py"), lire("serveur.py")
verifier("page : script servi et chargé, route branchée", 'STATIQUES["/accueil.js"]' in sv and "accueil.route(self" in sv and '<script src="/accueil.js' in lire("page.html"))
verifier("la une : 5:6 au téléphone, 21:9 dès 900 px, image et logo locaux, bouton rond de 48 px", "aspect-ratio:5/6" in js and "aspect-ratio:21/9" in js and "urlOk(loc.paysage)" in dj and "urlOk(loc.logo)" in dj and "width:48px" in js)
verifier("la une : reprise d'après reprises.json ; l'ancienne liste seulement si le fichier manque", 'ac.lire("reprises.json")' in uj and "[] if faites else" in uj)
verifier("un seul rayon Reprendre : « La suite est prête » et « Arrivés récemment » remplacés", "body.ac-ok #s-suite,body.ac-ok #s-recents{display:none!important}" in js and '"ac-envie","s-encours","s-reprendre"' in vj)
verifier("échec de l'appel : la dernière copie reste, sinon les anciens rayons", 'if(!D0)document.body.classList.remove("ac-ok")' in js)
verifier("Enfants : trois entrées en bas, changement de profil sans code", "nav-profils" in js and '"Bientôt":"Sorties"' in js and "Sans code" in js)
print("%d vérifications, %d en échec" % (OK + KO, KO))
sys.exit(1 if KO else 0)
