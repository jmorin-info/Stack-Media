#!/usr/bin/env python3
"""pwa-design-20261223b-captures.py : captures de la page « Mes demandes » pour le chantier pwa-design-20261223b (lecture seule).

Règle commune des essais (scripts/pwa_essai_commun.py) : service worker bloqué, toute écriture simulée, fichiers et flux bloqués, aucune
requête vers la box ni la TV (comptée comme faute). Les nouvelles routes de lecture du chantier (/w/pour-vous, /w/bientot, /w/chiffres,
/w/suivi, /w/chercher2) sont autorisées en lecture : elles ne lisent que les données de la page et n'interrogent aucun indexeur.
--local DOSSIER : sert page.html / *.js / manifest depuis DOSSIER (aperçu d'une version en préparation, sans toucher la page servie).
Usage : outils/venv-playwright/bin/python -I scripts/pwa-design-20261223b-captures.py <dossier> <prefixe> [--largeurs 390,820,1440]
        [--themes sombre,clair] [--moteur chromium|webkit] [--ecrans accueil,fiche-film,fiche-serie,recherche,plus,ma-liste,...] [--local DOSSIER]
"""
import argparse, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pwa_essai_commun as C
from playwright.sync_api import sync_playwright

A = argparse.ArgumentParser()
A.add_argument("dossier"); A.add_argument("prefixe")
A.add_argument("--largeurs", default="390,820,1440")
A.add_argument("--themes", default="sombre,clair")
A.add_argument("--moteur", default="chromium")
A.add_argument("--ecrans", default="accueil,fiche-film,fiche-serie,recherche,plus,ma-liste")
A.add_argument("--local", default="")
A.add_argument("--base", default="http://127.0.0.1:8480")
ARGS = A.parse_args()
OUT = ARGS.dossier
os.makedirs(OUT, exist_ok=True)
for r in ():
    C.LECTURES.add(r)   # pwa-design-20261223b : routes de lecture du chantier (aucun indexeur, aucune écriture)
ECR = ARGS.ecrans.split(",")
TYPES = {"html": "text/html; charset=utf-8", "js": "application/javascript; charset=utf-8", "webmanifest": "application/manifest+json"}


def servir_local(c):
    if not ARGS.local:
        return

    def h(route):
        p = route.request.url.split("?", 1)[0].split("/", 3)[3] or "page.html"
        if p in ("", "index.html"):
            p = "page.html"
        f = os.path.join(ARGS.local, p)
        if "/" not in p and os.path.isfile(f):
            return route.fulfill(status=200, content_type=TYPES.get(p.rsplit(".", 1)[-1], "application/octet-stream"), body=open(f, "rb").read())
        return route.fallback()
    c.route(lambda u: u.startswith(ARGS.base) and (u.split("?")[0].endswith((".js", ".html", ".webmanifest")) or u.split("?")[0].rstrip("/") == ARGS.base), h)


FAUX = [{"type": "movie", "id": 900001, "titre": "Essai : téléchargement", "annee": 2025, "etat": "Téléchargement", "code": "telechargement", "progres": 42,
         "etape": 2, "etapes": ["Recherche", "Attente meilleure version", "Envoi AllDebrid", "Disponible"], "vitesse": 38.5, "reste_s": 540, "tmdb": 438631,
         "poster": "https://image.tmdb.org/t/p/w500/qpyaW4xUPeIiYA5ckg5zAZFHvsb.jpg", "section": "encours", "demande_le": "23 déc.", "langue_prevue": "VF + VO"},
        {"type": "tv", "id": 900002, "titre": "Essai : pas encore trouvé", "annee": 2024, "etat": "Pas encore trouvé", "code": "introuvable", "progres": 0,
         "etape": 0, "etapes": ["Recherche", "Attente meilleure version", "Envoi AllDebrid", "Disponible"], "vitesse": 0, "reste_s": None, "tmdb": 1396,
         "poster": "", "section": "encours", "demande_le": "21 déc.", "raison": "Aucune version en VF + VO en cache pour l'instant."}]


def faux_vue(c):
    import urllib.request

    def h(route):
        try:
            d = json.load(urllib.request.urlopen(urllib.request.Request(route.request.url, headers={"X-Essai-Navigateur": "1"}), timeout=20))
        except Exception:
            d = {"demandes": []}
        d["demandes"] = FAUX + list(d.get("demandes") or [])
        route.fulfill(status=200, content_type="application/json", body=json.dumps(d))
    c.route(lambda u: "/w/vue?" in u, h)


def main():
    rapport = {"erreurs_js": {}, "echecs": [], "fautes": []}
    with sync_playwright() as p:
        nav = p.webkit.launch() if ARGS.moteur == "webkit" else p.chromium.launch(args=["--no-sandbox"])
        for th in ARGS.themes.split(","):
            for lg in [int(x) for x in ARGS.largeurs.split(",")]:
                cle = "%s-%d-%s" % (ARGS.moteur, lg, th)
                c, J = C.nouveau_contexte(nav, ARGS.moteur, lg, th, base=ARGS.base)
                servir_local(c)
                if "suivi" in ECR:
                    faux_vue(c)
                pg = c.new_page(); js = rapport["erreurs_js"].setdefault(cle, [])
                pg.on("pageerror", lambda e: js.append(str(e)[:300]))

                def shot(nom, plein=False):
                    pg.screenshot(path="%s/%s-%s-%s.png" % (OUT, ARGS.prefixe, cle, nom), full_page=plein)

                def accueil():
                    pg.goto(ARGS.base + "/", wait_until="domcontentloaded")
                    pg.wait_for_selector("#l-pourtoi .tuile", timeout=45000)
                    C.verifier_simulation(pg)
                    pg.wait_for_timeout(2500)
                for nom in ECR:
                    try:
                        accueil()
                        if nom == "accueil":
                            shot("accueil"); shot("accueil-page", plein=True)
                        elif nom == "fiche-film":
                            pg.evaluate("()=>window.ouvrirFiche({type:'movie',tmdb:438631,titre:''})"); pg.wait_for_selector("#tel-film .tete", timeout=45000)
                            pg.wait_for_timeout(2500); shot("fiche-film")
                            pg.evaluate("()=>{const f=document.querySelector('#fiche[open]');if(f)f.scrollTo(0,700)}"); pg.wait_for_timeout(500); shot("fiche-film-2")
                        elif nom == "fiche-serie":
                            pg.evaluate("()=>window.ouvrirFiche({type:'tv',tmdb:1396,titre:''})"); pg.wait_for_selector(".ep[data-eid]", timeout=45000)
                            pg.wait_for_timeout(2500); shot("fiche-serie")
                        elif nom.startswith("f."):   # f.<movie|tv>.<tmdb>.<nom> : une fiche quelconque (haut, puis plein)
                            _, ty, tm, nm = nom.split(".", 3)
                            pg.evaluate("([t,i])=>window.ouvrirFiche({type:t,tmdb:+i,titre:''})", [ty, tm]); pg.wait_for_selector("#fiche[open] #f-titre", timeout=45000)
                            try:
                                pg.wait_for_selector("#fiche[open] #f-options", timeout=60000)
                            except Exception:
                                pass
                            pg.wait_for_timeout(4000); shot("fiche-" + nm)
                            pg.evaluate("()=>{const f=document.querySelector('#fiche[open]');if(f)f.scrollTo(0,800)}"); pg.wait_for_timeout(500); shot("fiche-" + nm + "-2")
                        elif nom == "fiche-stream":
                            pg.evaluate("()=>window.ouvrirFiche({type:'movie',tmdb:429,titre:''})"); pg.wait_for_selector("#fiche[open] #f-titre", timeout=45000)
                            pg.wait_for_timeout(2500); shot("fiche-stream")
                        elif nom == "recherche":
                            pg.click("#d-loupe"); pg.wait_for_timeout(600); shot("recherche-vide")
                            pg.fill("#q", "dnue"); pg.wait_for_timeout(3500); shot("recherche-faute")
                        elif nom == "plus":
                            pg.click("#onglet-plus") if pg.locator("#onglet-plus").is_visible() else pg.click("#d-avatar")
                            pg.wait_for_timeout(800); shot("plus")
                        elif nom in ("ma-liste", "calendrier", "collections", "gardes", "bilan", "pour-toi"):
                            pg.evaluate("""v=>{const a=document.querySelector('nav.vues a[data-v="'+v+'"]');if(a&&a.offsetParent){a.click();return}location.hash='#'+v}""", nom)
                            pg.wait_for_timeout(3200); pg.evaluate("scrollTo(0,0)"); shot(nom); shot(nom + "-page", plein=True)
                        elif nom == "telecommande":
                            pg.click("#tv-pastille"); pg.wait_for_timeout(1800); shot("telecommande")
                        elif nom == "recherche-filtres":
                            pg.click("#d-loupe"); pg.wait_for_timeout(500); pg.fill("#q", "dune"); pg.wait_for_timeout(3500)
                            pg.click('.d-rf [data-rf="movie"]'); pg.wait_for_timeout(400); shot("recherche-filtre-films")
                            pg.locator("#l-recherche .tuile:not(.d-rf-non) .vis").first.click(); pg.wait_for_selector("#fiche[open] #f-titre", timeout=45000)
                            pg.keyboard.press("Escape"); pg.wait_for_timeout(500)
                            pg.evaluate("()=>{const q=document.querySelector('#q');q.value='';q.dispatchEvent(new Event('input'))}"); pg.wait_for_timeout(500)
                            shot("recherche-recentes")
                        elif nom == "suivi":
                            pg.wait_for_selector("#l-encours .d-ouvrir", timeout=20000)
                            shot("accueil-en-cours")
                            pg.locator("#l-encours .d-ouvrir").nth(0).click(); pg.wait_for_timeout(900); shot("suivi-telechargement"); pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
                            pg.locator("#l-encours .d-ouvrir").nth(1).click(); pg.wait_for_timeout(900); shot("suivi-introuvable")
                        elif nom == "pour-toi-vide":
                            pass
                    except Exception as e:
                        rapport["echecs"].append("%s %s : %s" % (cle, nom, str(e).splitlines()[0][:200]))
                        print("ÉCHEC", cle, nom, str(e).splitlines()[0][:200], flush=True)
                    for _ in range(4):
                        pg.keyboard.press("Escape"); pg.wait_for_timeout(150)
                rapport["fautes"] += J.controle()
                c.close()
        nav.close()
    json.dump(rapport, open("%s/%s-%s-rapport.json" % (OUT, ARGS.prefixe, ARGS.moteur), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("erreurs js :", {k: len(v) for k, v in rapport["erreurs_js"].items() if v}, "échecs :", len(rapport["echecs"]), "fautes :", rapport["fautes"] or "aucune")
    return 1 if rapport["fautes"] else 0


if __name__ == "__main__":
    sys.exit(main())
