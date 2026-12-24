#!/usr/bin/env python3
"""pwa-design-20261223b-mesure.py : rapidité de l'accueil AVANT / APRÈS le chantier pwa-design-20261223b, dans la même minute (lecture seule).

Les deux versions de la page (page.html et scripts) sont servies au navigateur par le même chemin (route locale de Playwright), depuis
DOSSIER_AVANT et DOSSIER_APRES ; tout le reste (données /w/…, images) vient du vrai serveur, avec la règle commune des essais
(scripts/pwa_essai_commun.py : service worker bloqué, écritures simulées, aucune requête vers la box ni la TV).
Mesures par passe (cache du navigateur froid, nouveau contexte) : premier affichage utile (première affiche « Pour toi » chargée),
DOMContentLoaded, nombre de requêtes, octets reçus du réseau (hors fichiers servis localement), poids des fichiers de la page.
Usage : outils/venv-playwright/bin/python -I scripts/pwa-design-20261223b-mesure.py DOSSIER_AVANT DOSSIER_APRES SORTIE.json [--passes 3]
"""
import argparse, json, os, statistics, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pwa_essai_commun as C
from playwright.sync_api import sync_playwright

A = argparse.ArgumentParser()
A.add_argument("avant"); A.add_argument("apres"); A.add_argument("sortie")
A.add_argument("--passes", type=int, default=3)
A.add_argument("--moteurs", default="chromium,webkit")
ARGS = A.parse_args()
BASE = "http://127.0.0.1:8480"
TYPES = {"html": "text/html; charset=utf-8", "js": "application/javascript; charset=utf-8", "webmanifest": "application/manifest+json"}
PERF = r"""()=>{const nav=performance.getEntriesByType('navigation')[0]||{};const res=performance.getEntriesByType('resource');
 return {dcl:Math.round(nav.domContentLoadedEventEnd||0),n:res.length+1,reseau:res.reduce((a,r)=>a+(r.transferSize||0),0)}}"""


def servir(c, dossier, compte):
    def h(route):
        p = route.request.url.split("?", 1)[0][len(BASE) + 1:] or "page.html"
        f = os.path.join(dossier, "page.html" if p in ("", "index.html") else p)
        if "/" not in p and os.path.isfile(f):
            corps = open(f, "rb").read(); compte.append(len(corps))
            return route.fulfill(status=200, content_type=TYPES.get(f.rsplit(".", 1)[-1], "application/octet-stream"), body=corps)
        return route.fallback()
    c.route(lambda u: u.startswith(BASE) and (u.split("?")[0].endswith((".js", ".html")) or u.split("?")[0].rstrip("/") == BASE), h)


def main():
    R = {"debut": time.strftime("%H:%M:%S"), "mesures": {}}
    J = []
    with sync_playwright() as p:
        for mo in ARGS.moteurs.split(","):
            nav = p.webkit.launch() if mo == "webkit" else p.chromium.launch(args=["--no-sandbox"])
            for lg in (390, 1440):
                for n in range(ARGS.passes):
                    for nom, dossier in (("avant", ARGS.avant), ("apres", ARGS.apres)) if n % 2 == 0 else (("apres", ARGS.apres), ("avant", ARGS.avant)):
                        c, j = C.nouveau_contexte(nav, mo, lg, base=BASE); J.append(j)
                        compte = []; servir(c, dossier, compte)
                        pg = c.new_page(); t0 = time.time()
                        pg.goto(BASE + "/", wait_until="domcontentloaded")
                        pg.wait_for_function("()=>{const i=document.querySelector('#l-pourtoi .tuile img');return i&&i.complete&&i.naturalWidth>0}", timeout=60000)
                        utile = time.time() - t0
                        C.verifier_simulation(pg); pg.wait_for_timeout(1500)
                        m = pg.evaluate(PERF); m.update(utile_s=round(utile, 3), page_octets=sum(compte))
                        R["mesures"].setdefault("%s/%d/%s" % (mo, lg, nom), []).append(m)
                        c.close()
            nav.close()
    resume = {}
    for k, L in R["mesures"].items():
        resume[k] = {"utile_s_mediane": round(statistics.median(x["utile_s"] for x in L), 3), "dcl_ms_mediane": statistics.median(x["dcl"] for x in L),
                     "requetes_mediane": statistics.median(x["n"] for x in L), "reseau_ko_mediane": round(statistics.median(x["reseau"] for x in L) / 1024),
                     "page_ko": round(L[0]["page_octets"] / 1024)}
    R["resume"] = resume
    R["fautes"] = [f for j in J for f in j.controle()]
    R["fin"] = time.strftime("%H:%M:%S")
    json.dump(R, open(ARGS.sortie, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for k in sorted(resume):
        print(k, json.dumps(resume[k]))
    print("fautes :", R["fautes"] or "aucune")
    return 1 if R["fautes"] else 0


if __name__ == "__main__":
    sys.exit(main())
