#!/usr/bin/env python3
"""pwa-suite-20261224, lot Accueil (26/12), première partie : images LOCALES servies par la page (images_loc.py, GET /w/img/<nom>.webp).
Essai HORS LIGNE : dossier temporaire, faux gestionnaire ; aucune requête, aucune écriture hors du dossier temporaire.
Usage : python3 -I pwa-images-20261226-tests.py [DOSSIER_APP]"""
import json, os, shutil, sys, tempfile

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:200]) if detail and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


D = tempfile.mkdtemp(prefix="pwa-images-")
os.makedirs(D + "/images")
os.environ["FONCTIONS_DOSSIER"] = D
sys.path.insert(0, APP)
sys.dont_write_bytecode = True
import images_loc as I

WEBP = b"RIFF\x1a\x00\x00\x00WEBPVP8 " + b"\x00" * 18
for n in ("film-11.webp", "film-11-logo.webp", "film-11-affiche-185.webp", "film-11-affiche-342.webp", "serie-7.webp"):
    open(D + "/images/" + n, "wb").write(WEBP)
open(D + "/secret.webp", "wb").write(b"SECRET")
open(D + "/images/notes.txt", "w").write("x")
os.symlink(D + "/secret.webp", D + "/images/film-99.webp")
os.mkdir(D + "/images/film-98.webp")


class H:
    def __init__(self, chemin, entetes=None, web=True):
        self.path, self.command, self.headers, self.web = chemin, "GET", entetes or {}, web
        self.rep, self.ent, self.code = None, {}, None

    def exiger_web(self):
        if not self.web:
            self.rep = (401, {"erreur": "non autorisé"}, "application/json")
        return self.web

    def envoyer(self, code, corps, type_="application/json", *a):
        self.rep = (code, corps, type_)

    def _envoyer_octets(self, code, b, type_, cache, etag, zip_ok):
        self.rep, self.ent = (code, b, type_), {"Cache-Control": cache, "ETag": etag}

    def send_response(self, code):
        self.code = code

    def send_header(self, k, v):
        self.ent[k] = v

    def end_headers(self):
        pass


def get(chemin, meth="GET", **kw):
    h = H(chemin, **kw)
    return I.route(h, meth, chemin.split("?")[0]), h


print("1. route /w/img/ : seuls les noms admis, lecture seule")
for n in ("film-11.webp", "film-11-logo.webp", "film-11-affiche-185.webp", "film-11-affiche-342.webp", "serie-7.webp"):
    pris, h = get("/w/img/" + n)
    verifier("%s : 200, image/webp, cache long avec validation" % n, pris and h.rep[0] == 200 and h.rep[1] == WEBP and h.rep[2] == "image/webp"
             and "max-age=2592000" in h.ent["Cache-Control"] and "must-revalidate" in h.ent["Cache-Control"] and h.ent["ETag"])
pris, h = get("/w/img/film-11.webp")
pris2, h2 = get("/w/img/film-11.webp", entetes={"If-None-Match": h.ent["ETag"]})
verifier("If-None-Match égal : 304 sans corps", pris2 and h2.code == 304 and h2.rep is None and h2.ent.get("ETag") == h.ent["ETag"])
REFUS = ["../secret.webp", "..%2Fsecret.webp", "%2e%2e/secret.webp", "film-11.webp/../../secret.webp", "/etc/passwd", "film-11.webp%00.txt", "notes.txt", "film-11.png",
         "FILM-11.webp", "film-11-affiche-500.webp", "film-11-logo-2.webp", "film-.webp", "images/film-11.webp", "", ".webp", "film-11-affiche-185.webp.bak",
         "film-1é.webp", "film-11 .webp", "film-12.webp"]
for n in REFUS:
    pris, h = get("/w/img/" + n)
    verifier("refus de « %s » (404, rien du fichier secret)" % n[:36], pris and h.rep and h.rep[0] == 404 and b"SECRET" not in json.dumps(h.rep[1]).encode(), h.rep)
pris, h = get("/w/img/film-99.webp")
verifier("un lien symbolique au bon nom n'est pas suivi (404)", pris and h.rep[0] == 404)
pris, h = get("/w/img/film-98.webp")
verifier("un dossier au bon nom : 404", pris and h.rep[0] == 404)
for m in ("POST", "PUT", "DELETE"):
    pris, h = get("/w/img/film-11.webp", meth=m)
    verifier("%s refusé (405)" % m, pris and h.rep[0] == 405)
pris, h = get("/w/img/film-11.webp", web=False)
verifier("accès de la page exigé comme pour les autres routes", pris and h.rep[0] == 401)
pris, h = get("/w/images/film-11.webp")
verifier("une autre route n'est pas prise", pris is False and h.rep is None)

print("2. images.json réécrit vers la route, lecture tolérante")


def poser(d):
    json.dump(d, open(D + "/images.json", "w"))
    os.utime(D + "/images.json", ns=(poser.t, poser.t))
    poser.t += 10 ** 9


poser.t = 1798200000 * 10 ** 9
poser({"titres": {"film-11": {"paysage": "/data/fonctions/images/film-11.webp", "logo": "/data/fonctions/images/film-11-logo.webp", "logo_clair": 0.62, "couleur_dominante": "#3a7991",
                              "largeur": 1280, "hauteur": 720, "affiche": {"petite": "/data/fonctions/images/film-11-affiche-185.webp", "grande": "/data/fonctions/images/film-11-affiche-342.webp"}},
                  "serie-7": {"paysage": None, "logo": None, "logo_clair": None, "affiche": None},
                  "film-13": {"paysage": "/data/fonctions/images/../secret.webp", "logo": 12, "logo_clair": "0,5", "couleur_dominante": "rouge", "largeur": "1280", "affiche": ["x"]},
                  "film-14": "texte"}})
t = I.titre("movie", 11)
verifier("titre complet : URL de la route, logo_clair, couleur, dimensions", t == {"paysage": "/w/img/film-11.webp", "logo": "/w/img/film-11-logo.webp", "logo_clair": 0.62,
         "couleur": "#3a7991", "affiche": "/w/img/film-11-affiche-185.webp", "affiche_g": "/w/img/film-11-affiche-342.webp", "l": 1280, "h": 720}, t)
vide = {"paysage": "", "logo": "", "logo_clair": None, "couleur": "", "affiche": "", "affiche_g": "", "l": 0, "h": 0}
verifier("paysage nul, logo nul, affiche nulle : valeurs neutres", I.titre("tv", 7) == vide)
verifier("champs d'un autre type ou chemin douteux : valeurs neutres (« ../secret.webp » ne passe pas)", I.titre("movie", 13) == vide, I.titre("movie", 13))
verifier("titre en texte, titre inconnu, identifiant faux : valeurs neutres", I.titre("movie", 14) == vide and I.titre("movie", 999) == vide and I.titre("movie", "x") == vide and I.titre(None, None) == vide)
verifier("affiche() : grande par défaut, petite sur demande, vide sinon", I.affiche("movie", 11) == "/w/img/film-11-affiche-342.webp" and I.affiche("film", 11, grande=False) == "/w/img/film-11-affiche-185.webp" and I.affiche("tv", 7) == "")
src_ = {"items": [{"type": "movie", "tmdb": 11, "poster": "https://exemple.invalid/a.jpg", "fond": "https://exemple.invalid/f.jpg"},
                  {"type": "tv", "tmdb": "7", "poster": "https://exemple.invalid/b.jpg"}, {"type": "movie", "tmdb": 999, "poster": "https://exemple.invalid/c.jpg"},
                  {"type": "movie", "tmdb": 11, "poster": ""}, {"type": "movie", "tmdb": True, "poster": "https://exemple.invalid/d.jpg"}, "texte", None, 3],
        "une": {"genre": "film", "tmdb": 11, "affiche": "https://exemple.invalid/e.jpg", "poster": "/w/img/film-11-affiche-342.webp"}, "n": 3}
avant_ = json.dumps(src_, sort_keys=True)
loc_ = I.localiser(src_)
verifier("localiser : affiche et fond d'un titre connu remplacés par les images locales", loc_["items"][0]["poster"] == "/w/img/film-11-affiche-342.webp"
         and loc_["items"][0]["fond"] == "/w/img/film-11.webp" and loc_["une"]["affiche"] == "/w/img/film-11-affiche-342.webp")
verifier("localiser : sans image locale, l'adresse d'origine reste (repli)", loc_["items"][1]["poster"].startswith("https://") and loc_["items"][2]["poster"].startswith("https://")
         and loc_["items"][3]["poster"] == "" and loc_["items"][4]["poster"].startswith("https://"))
verifier("localiser : l'objet d'origine n'est pas modifié (il peut être servi aussi à la box)", json.dumps(src_, sort_keys=True) == avant_ and loc_ is not src_)
same_ = {"items": [{"type": "movie", "tmdb": 999, "poster": "https://exemple.invalid/c.jpg"}]}
verifier("localiser : rien à changer = le même objet ; formes inattendues rendues telles quelles", I.localiser(same_) is same_ and I.localiser(None) is None and I.localiser("x") == "x" and I.localiser([1, [2]]) == [1, [2]])
for mauvais in ('{"titres": [1, 2]}', '"texte"', "{", "[]", ""):
    open(D + "/images.json", "w").write(mauvais)
    os.utime(D + "/images.json", ns=(poser.t, poser.t))
    poser.t += 10 ** 9
    verifier("images.json abîmé (%s) : valeurs neutres, aucune exception" % (mauvais[:14] or "vide"), I.titre("movie", 11) == vide)
os.remove(D + "/images.json")
verifier("images.json absent : valeurs neutres", I.titre("movie", 11) == vide)
verifier("url() : seuls les noms admis", I.url("/data/fonctions/images/serie-7.webp") == "/w/img/serie-7.webp" and I.url("https://exemple.invalid/a.webp") == "" and I.url(None) == "" and I.url(3) == ""
         and I.url("/data/fonctions/images/x.webp") == "")

print("3. branchements")
s = lire("serveur.py")
verifier("serveur.py : les réponses des routes /w/ passent par localiser()", 'corps = images_loc.localiser(corps)' in s and 'self.path.startswith("/w/")' in s)
verifier("serveur.py : route branchée (GET)", "images_loc.route(self, \"GET\", chemin)" in s)
verifier("les adresses complètes restent pour la box et les notifications (affiche() du serveur inchangée)", "images_loc" not in s[s.index("def affiche(t, large=False):"):s.index("# ---------------------------------------------------------------- Kodi")])
verifier("médiathèque, sorties : affiche locale d'abord, repli gardé", "images_loc.affiche(" in lire("mediatheque.py") and "def _aff(t):" in lire("sorties_cal.py"))
sw = lire("sw.js")
verifier("service worker : /w/img/ pris en compte (cache d'images, cache d'abord)", "/^\\/w\\/img\\/[a-z]+-\\d+[a-z0-9-]*\\.webp$/.test(u.pathname)" in sw and sw.index("/w\\/img\\/") < sw.index('u.hostname === "image.tmdb.org"'))
verifier("page : une adresse /w/img/ est une image admise", "\\/w\\/img\\/" in lire("page.html") and "\\/w\\/img\\/" in lire("navigation.js"))
shutil.rmtree(D, ignore_errors=True)
print("\n%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
