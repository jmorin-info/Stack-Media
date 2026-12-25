#!/usr/bin/env python3
"""pwa-suite-20261224 (lot « barre du bas », 25/12) : barre du bas à cinq entrées, vue « Médiathèque » (mediatheque.py, navigation.js),
« Demandes » sous « Plus », et LECTURE TOLÉRANTE : les grandes routes de lecture de la page sont appelées avec des données abîmées (champ
absent, nul, d'un autre type, fichier illisible) et doivent répondre un JSON (état neutre), jamais une exception (défaut du 25/12 : `maj`
en texte, page en 500 pendant 1 h 30).
Essai HORS LIGNE : dossier de données temporaire, faux gestionnaire de requête ; aucune requête réseau, aucune écriture hors du dossier temporaire.
Usage : python3 -I pwa-nav5-20261225-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, sys, tempfile, traceback

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


def ecrire(chemin, contenu):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(contenu if isinstance(contenu, str) else json.dumps(contenu))


class H:
    """Faux gestionnaire : identifiants web acceptés, profil imposé au choix, réponse capturée."""
    def __init__(self, chemin, enfants=False):
        self.path, self.command, self.enf, self.rep = chemin, "GET", enfants, None
        self.headers = {}

    def exiger_web(self):
        return True

    def profil_impose(self):
        return "enfants" if self.enf else None

    def envoyer(self, code, corps, *a, **k):
        self.rep = (code, corps)


D = tempfile.mkdtemp(prefix="pwa-nav5-")
os.environ.update({"DEMANDES_ETAT": os.path.join(D, "etat.db"), "RETOUR_DONNEES": os.path.join(D, "retour"),
                   "INTELLIGENCE_DONNEES": os.path.join(D, "intelligence"), "SERIES_RELEVE": os.path.join(D, "qualite", "series-releve.json")})
sys.path.insert(0, APP)
sys.dont_write_bytecode = True
F = os.path.join(D, "fonctions", "fiches")
# ---- données abîmées
ecrire(os.path.join(F, "index.json"), {"cles": ["film-1", "film-2", "film-3", "serie-4", "serie-5", "film-x", 7, None, "../etc"]})
ecrire(os.path.join(F, "film-1.json"), {"titre": "Bon film", "annee": 2001, "genres": ["Action"], "enfants": True, "duree_min": 100})
ecrire(os.path.join(F, "film-2.json"), {"titre": "Année en texte", "annee": "deux mille", "genres": "Animation", "enfants": "oui", "duree_min": None})
ecrire(os.path.join(F, "film-3.json"), "{illisible")
ecrire(os.path.join(F, "serie-4.json"), {"titre": "Un animé", "annee": 2010, "genres": ["Animation"], "enfants": False})
ecrire(os.path.join(F, "serie-5.json"), {"titre": None, "annee": 2010})
ecrire(os.path.join(D, "qualite", "mediatheque-filtres.json"), {"films": {"1": {"francais": True, "imax": "oui", "longue": True, "ajoute_le": "2026-12-01"}, "2": "texte"}})
ecrire(os.path.join(D, "collections", "collections.json"), {"collections": "texte", "films": [], "maj": "hier"})
ecrire(os.path.join(D, "qualite", "series-releve.json"), {"series": "pas une liste", "maj": "hier"})
ecrire(os.path.join(D, "retour", "liste.json"), {"sections": [{"items": [{"id": 1, "titre": None}, "texte"]}, None], "genere": "hier"})
ecrire(os.path.join(D, "retour", "coches.json"), ["pas", "un", "dict"])


def listes(g):
    if g != "tv":
        raise RuntimeError("liste des films injoignable")
    return [{"tmdbId": 4, "seriesType": "anime", "added": "2026-12-20T10:00:00Z",
             "images": [{"coverType": "poster", "remoteUrl": "https://image.tmdb.org/t/p/original/a.jpg"}]}, "texte", {"tmdbId": "x"}]


import mediatheque as M
M.init({"titres": listes})
try:
    h = H("/w/mediatheque")
    M.route(h, "GET", "/w/mediatheque")
    code, r = h.rep
    t = {x["id"]: x for x in r["titres"]}
    verifier("Médiathèque : réponse 200 malgré une fiche illisible, des types faux et la liste des films injoignable", code == 200 and r["ok"] is True)
    verifier("Médiathèque : seules les fiches lisibles avec un titre passent (1, 2, 4)", sorted(t) == [1, 2, 4])
    verifier("Médiathèque : année en texte -> nulle ; filtres d'un autre type ignorés ; « imax » en texte non pris",
             t[2]["a"] is None and t[2]["f"] == [] and t[1]["f"] == ["vf", "longue"])
    verifier("Médiathèque : série « anime » rangée dans Animés, affiche réduite en w342",
             t[4]["an"] is True and "/w342/" in t[4]["p"] and r["n"] == {"films": 2, "series": 0, "animes": 1})
    verifier("Médiathèque : date d'arrivée lue depuis les filtres quand la liste manque", t[1]["aj"] > 0)
    verifier("Médiathèque : réponse sans clé interne (enfants, durée)", all(set(x) == {"t", "id", "ti", "a", "p", "an", "f", "aj"} for x in r["titres"]))
    h = H("/w/mediatheque", enfants=True)
    M._C["v"] = None
    M.route(h, "GET", "/w/mediatheque")
    verifier("Médiathèque : profil Enfants filtré côté serveur (« enfants » en texte ne compte pas)", [x["id"] for x in h.rep[1]["titres"]] == [1])
except Exception:
    traceback.print_exc()
    verifier("Médiathèque : aucune exception", False)
ecrire(os.path.join(F, "index.json"), ["pas", "un", "dict"])
M._C["v"] = None
h = H("/w/mediatheque")
M.route(h, "GET", "/w/mediatheque")
verifier("Médiathèque : index d'un autre type -> liste vide, pas d'erreur", h.rep[0] == 200 and h.rep[1]["titres"] == [])

# ---- grandes routes de lecture avec des données abîmées
import collec, serie, retour, intelligence
for mod in (collec, serie, retour, intelligence):
    try:
        mod.init({"log": lambda *a, **k: None, "dispo": None}) if hasattr(mod, "init") else None
    except Exception:
        pass
for rel in ("etat.json", "raisons.json", "suite.json", "journal.json"):
    ecrire(os.path.join(D, "intelligence", rel), {"maj": "hier", "lignes": "texte", "profils": [], "items": None})
ROUTES = [(collec, "/w/collections", "/w/collections?profil=parent"), (collec, "/w/collection", "/w/collection?id=x&profil=parent"),
          (serie, "/w/serie/saisons", "/w/serie/saisons?tmdb=4"), (retour, "/w/retour", "/w/retour"),
          (intelligence, "/w/intel/etat", "/w/intel/etat"), (intelligence, "/w/intel/raisons", "/w/intel/raisons?profil=parent")]
for mod, chemin, path in ROUTES:
    h = H(path)
    try:
        pris = mod.route(h, "GET", chemin)
        bon = (not pris) or (h.rep is not None and h.rep[0] < 500)
        verifier("lecture tolérante : %s répond sans erreur (%s)" % (path, h.rep[0] if h.rep else "non prise"), bon)
    except Exception as e:
        print("    %s : %s" % (path, "".join(traceback.format_exception_only(type(e), e)).strip()))
        verifier("lecture tolérante : %s répond sans erreur" % path, False)
shutil.rmtree(D, ignore_errors=True)

# ---- page : barre, vues, rangements
nj, pg, dj, sw = lire("navigation.js"), lire("page.html"), lire("design.js"), lire("sw.js")
verifier("barre : cinq entrées dans l'ordre Accueil, Médiathèque, Sorties, Ma liste, Plus", "[acc,med,cal,liste,bp].forEach" in nj
         and "<span>Sorties</span>" in nj and "<span>Médiathèque</span>" in nj and 'html body #nav5>*{display:none!important}' in nj)
verifier("barre : 56 px, icône 22 px, libellé 12 px ; rail de 88 px et entrées de 64 px dès 900 px", "min-height:56px!important" in nj and "width:22px!important" in nj
         and "font-size:12px!important" in nj and "width:88px!important" in nj and "min-height:64px!important" in nj and "@media(min-width:900px)" in nj)
verifier("barre : sortie de l'en-tête, garde nav.vues et #onglet-plus (contrôle avant livraison)", 'nav.id="nav5"' in nj and "document.body.appendChild(nav)" in nj)
verifier("bouton TV gardé, rangé dans l'en-tête avant la loupe, 44 px", "act.insertBefore(tv,act.firstChild)" in nj and "#d-actions #tv-pastille{" in nj
         and "width:44px!important;height:44px!important" in nj)
verifier("Médiathèque : Films, Séries, Animés, filtres, tri, Collections en rayon, pas de 60", all(x in nj for x in ('data-mg="films"', 'data-mg="series"', 'data-mg="animes"',
         'data-mf="fr"', 'data-mf="4k"', 'data-mf="jamais"', 'id="md-genre"', 'data-mf="sans_perte"', 'data-mf="imax"', 'data-mf="longue"', 'id="md-tri"', 'id="md-coll"', "const PAS=60")))
verifier("Médiathèque : images paresseuses à dimensions réservées, monogramme sans image", 'loading="lazy" decoding="async" width="200" height="300"' in nj
         and "md-mono" in nj and "aspect-ratio:2/3" in nj)
verifier("Demandes : sous « Plus », section « En cours » déplacée, rappel en bas de l'accueil", 'a.dataset.mv="demandes"' in nj and "vD.insertBefore(se" in nj
         and 'r.id="s-dm-rappel"' in nj and "demandes en route" in nj)
verifier("Collections : retirées de « Plus », ouvertes depuis le rayon (collecOuvrir)", 'html body #menu-plus a[data-mv="collections"]{display:none!important}' in nj
         and "window.collecOuvrir=function(id)" in lire("collec.js"))
verifier("page : script chargé, cache du service worker changé, noms d'écran", '<script src="/navigation.js?v=' in pg and re.search(r'const CACHE = "demandes-v(\d+)"', sw) and int(re.search(r'const CACHE = "demandes-v(\d+)"', sw).group(1)) >= 61
         and 'calendrier:"Sorties",mediatheque:"Médiathèque",demandes:"Demandes"' in dj)
verifier("sections ajoutées à l'accueil seulement quand l'ancre y est (regarder.js, intel.js)", "ap&&acc.contains(ap)" in lire("regarder.js")
         and "find(x=>x&&acc.contains(x))" in lire("intel.js"))
ecran = re.sub(r"/\*.*?\*/", "", nj, flags=re.S)
verifier("aucun nom d'outil ni laiton en fond dans navigation.js", not re.search(r"Kodi|Radarr|Sonarr|Bazarr|AllDebrid|Ombi|débrideur", ecran) and "laiton-fond" not in ecran)
verifier("aucune adresse tierce écrite en dur dans navigation.js", not re.search(r"https?://(?!www\.w3\.org)", ecran))
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
