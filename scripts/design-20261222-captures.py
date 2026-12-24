# -*- coding: utf-8 -*-
"""Chantier design-20261222 (épuration et modernisation du design de la PWA « Mes demandes ») : captures de TOUS les écrans
pour l'audit visuel (accueil, recherche, fiche film, Sur ce téléphone, série / saison / épisodes, Ma liste, Calendrier, Collections,
Gardés, Bilan, menu Plus, télécommande, profil Enfants, chargement, station injoignable, recherche sans résultat).
Lecture seule : routes de la box remplacées (AUCUNE requête vers Kodi 10.0.0.20, contrôlé), tout POST simulé (sauf /w/profil,
qui ne fait que mémoriser le profil de la session), aucun téléchargement, aucune conversion, aucun flux HLS.
usage : outils/venv-playwright/bin/python scripts/design-20261222-captures.py <dossier> <prefixe> [--moteur chromium|webkit|les-deux]
        [--largeurs 390,360,1366] [--url http://127.0.0.1:8480/]
  Fichiers : <prefixe><moteur>-<largeur>-<nn>-<ecran>.png et <prefixe>rapport.json (requêtes vers la box, erreurs JS)."""
import argparse, json, os, time
from playwright.sync_api import sync_playwright

A = argparse.ArgumentParser()
A.add_argument("dossier"); A.add_argument("prefixe")
A.add_argument("--moteur", choices=("chromium", "webkit", "les-deux"), default="les-deux")
A.add_argument("--largeurs", default="390,360,1366")
A.add_argument("--url", default="http://127.0.0.1:8480/")
A.add_argument("--theme", choices=("sombre", "clair", "auto"), default="sombre")   # D8
ARGS = A.parse_args()
OUT, PRE, URL = ARGS.dossier, ARGS.prefixe, ARGS.url
HAUT = {390: 844, 360: 780, 1366: 900}
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
BOX = "10.0.0.20"
os.makedirs(OUT, exist_ok=True)
R = {"requetes_box": [], "erreurs_js": {}, "ecrans": []}


SIMULEES = []


ETAT_VU_FILM = {"ok": True, "kodi": True, "connu": True, "attente": [], "terminees": [], "menage": "Rien n'est supprimé (simulé).",
                "film": {"etat": "nonvu", "pct": 0}}


def etat_vu_simule(u):
    """design-20261222 : /w/vus/etat lit la bibliothèque Kodi DE LA BOX côté serveur : toujours simulé pendant les essais (aucune requête vers la box)."""
    q = dict(x.split("=", 1) for x in u.split("?", 1)[1].split("&") if "=" in x)
    if q.get("type") == "movie":
        return dict(ETAT_VU_FILM, type="movie", tmdb=int(q.get("tmdb") or 0))
    sa = {str(s): {"vus": 2 if s == 1 else 0, "total": 10, "episodes": {str(e): ({"etat": "vu", "pct": 100, "vu_le": "20/12"} if s == 1 and e <= 2 else
          {"etat": "encours", "pct": 40, "reste_min": 25} if s == 1 and e == 3 else {"etat": "nonvu", "pct": 0}) for e in range(1, 21)}} for s in range(0, 9)}
    return {"ok": True, "type": "tv", "tmdb": int(q.get("tmdb") or 0), "kodi": True, "connu": True, "attente": [], "terminees": [], "menage": "Rien n'est supprimé (simulé).",
            "saisons": sa, "serie": {"vus": 2, "total": 62, "prochain": {"s": 1, "e": 3, "titre": "", "pct": 40, "entame": True}}}


def faux(route):
    u, m = route.request.url, route.request.method
    if "/w/vus/etat" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps(etat_vu_simule(u)))
    if "/w/ma-liste" in u:   # lit aussi les favoris Kodi DE LA BOX côté serveur : simulée
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": []}))
    if "/w/reprendre" in u or m == "POST": SIMULEES.append(m + " " + u)
    if "/w/reprendre" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": [], "kodi": False}))
    if "/w/tv/etat" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "joignable": True, "lecture": None}))
    if m == "POST" and "/w/profil" not in u:   # toute écriture (action, note, vu, liste, conversion, TV) : réponse simulée
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "message": "Simulé (design-20261222)."}))
    if any(k in u for k in ("/w/tv", "/a/tv/", "/w/nouveautes", "/w/quota", "/w/assistant")):
        return route.fulfill(status=200, content_type="application/json", body="{}")
    return route.continue_()


def ctx(nav, largeur, mode=None):
    mobile = largeur < 900
    kw = dict(viewport={"width": largeur, "height": HAUT[largeur]}, locale="fr-FR")
    if mobile:
        kw.update(device_scale_factor=2, user_agent=UA, is_mobile=True, has_touch=True)
    # pwa-bugs-20261222 : sur 127.0.0.1 le service worker s'installe et contourne les réponses simulées (vraies notes écrites le 22/12) : bloqué
    c = nav.new_context(service_workers="block", **kw)
    c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil');localStorage.setItem('theme','%s')}catch(e){}" % ARGS.theme)
    c.on("request", lambda rq: R["requetes_box"].append(rq.url) if BOX in rq.url else None)
    if mode == "chargement":   # les données ne reviennent jamais : squelettes visibles
        c.route("**/w/**", lambda r: None if r.request.method == "GET" and "/w/profil" not in r.request.url else faux(r)); c.route("**/a/**", faux)
    elif mode == "injoignable":
        c.route("**/w/**", lambda r: r.abort() if "/w/profil" not in r.request.url else faux(r)); c.route("**/a/**", faux)
    else:
        c.route("**/w/**", faux); c.route("**/a/**", faux); c.route("**/api/**", faux)
    return c


def simulation_active(pg):
    """Arrêt immédiat si les réponses simulées ne passent pas (service worker, route manquante) : aucune écriture réelle possible."""
    if not any("/w/reprendre" in x for x in SIMULEES) or pg.evaluate("()=>!!(navigator.serviceWorker&&navigator.serviceWorker.controller)"):
        raise SystemExit("ARRÊT : simulation inactive (service worker actif ou route non interceptée) : aucune capture, aucune action")


def main():
    moteurs = ("chromium", "webkit") if ARGS.moteur == "les-deux" else (ARGS.moteur,)
    with sync_playwright() as p:
        for moteur in moteurs:
            nav = p.webkit.launch() if moteur == "webkit" else p.chromium.launch(args=["--no-sandbox"])
            for largeur in [int(x) for x in ARGS.largeurs.split(",")]:
                cle = f"{moteur}-{largeur}"; err = R["erreurs_js"].setdefault(cle, [])
                n = [0]

                def shot(pg, nom, plein=False):
                    n[0] += 1; f = f"{OUT}/{PRE}{cle}-{n[0]:02d}-{nom}.png"
                    pg.screenshot(path=f, full_page=plein); R["ecrans"].append(os.path.basename(f)); print("ok", os.path.basename(f))

                def essai(nom, fn):
                    try:
                        fn()
                    except Exception as e:
                        print("ÉCHEC", cle, nom, str(e)[:160]); err.append(nom + " : " + str(e)[:160])

                c = ctx(nav, largeur); pg = c.new_page(); pg.on("pageerror", lambda e: err.append(str(e)[:200]))
                pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_selector("#l-pourtoi .tuile", timeout=40000); pg.wait_for_timeout(2500)
                simulation_active(pg)
                shot(pg, "accueil")
                essai("accueil-long", lambda: shot(pg, "accueil-long", plein=True))

                def encours():
                    d = pg.query_selector("#l-encours .carte.d-dem .d-ouvrir")
                    if d:
                        d.click(); pg.wait_for_timeout(800); shot(pg, "en-cours-detail"); pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
                    pg.evaluate("window.scrollTo(0,document.body.scrollHeight)"); pg.wait_for_timeout(600); shot(pg, "accueil-bas"); pg.evaluate("window.scrollTo(0,0)")
                essai("en-cours", encours)

                def recherche():
                    if not pg.locator("#q").is_visible() and pg.locator("#d-loupe").count():
                        pg.click("#d-loupe"); pg.wait_for_timeout(500); shot(pg, "recherche-ouverte")
                    pg.fill("#q", "notes"); pg.wait_for_timeout(1200); shot(pg, "recherche-fonctions")
                    pg.fill("#q", "dune"); pg.wait_for_timeout(3500); shot(pg, "recherche")
                    pg.fill("#q", "zzqxwv"); pg.wait_for_timeout(3000); shot(pg, "recherche-vide")
                    pg.fill("#q", ""); pg.wait_for_timeout(600)
                    pg.evaluate("()=>window.designRecherche&&window.designRecherche.fermer()"); pg.wait_for_timeout(300)
                essai("recherche", recherche)

                def fiche(chemin, nom, attendre="#f-titre"):
                    pg.goto(URL + "#fiche/" + chemin, wait_until="domcontentloaded"); pg.wait_for_selector(attendre, timeout=40000); pg.wait_for_timeout(3000)
                    shot(pg, nom)

                def film():
                    fiche("movie/438631", "fiche-film", "#tel-film .tete")
                    pg.evaluate("document.querySelector('#tel-film').scrollIntoView({block:'start'})"); pg.wait_for_timeout(400); shot(pg, "fiche-film-sur-ce-telephone")
                    pg.evaluate("(()=>{const d=document.querySelector('#tel-film details.plus');if(d)d.open=true})()"); pg.wait_for_timeout(300)
                    shot(pg, "fiche-film-autres-choix")
                    pg.evaluate("document.querySelector('#fiche').scrollTo(0,1e6)"); pg.wait_for_timeout(400); shot(pg, "fiche-film-bas")
                    pg.keyboard.press("Escape"); pg.wait_for_timeout(500)
                essai("film", film)

                def streaming():
                    fiche("movie/429", "fiche-streaming", "#o-reg"); pg.keyboard.press("Escape"); pg.wait_for_timeout(500)
                essai("streaming", streaming)

                def serie():
                    fiche("tv/1396", "fiche-serie", ".ep[data-eid]")
                    s1 = pg.query_selector('.saisons button:has-text("Saison 1 ")')
                    if s1 and s1.get_attribute("aria-pressed") != "true":
                        s1.click(); pg.wait_for_selector('.ep[data-ep="1"][data-eid]', timeout=40000); pg.wait_for_timeout(1500)
                    pg.evaluate("(()=>{const e=document.querySelector('.saisons');if(e)e.scrollIntoView({block:'start'})})()"); pg.wait_for_timeout(500)
                    shot(pg, "saison-episodes")
                    pg.evaluate("(()=>{const e=document.querySelector('.ep[data-eid]');if(e)e.scrollIntoView({block:'start'})})()"); pg.wait_for_timeout(500)
                    shot(pg, "episodes")
                    m = pg.query_selector('.ep[data-ep="2"] .d-plus-ep')
                    if m:
                        m.click(); pg.wait_for_timeout(900); shot(pg, "episode-menu"); pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
                    b = pg.query_selector('[data-tel-ep="1"]')
                    if b:
                        b.click(); pg.wait_for_selector("#tel-ep1 .tete", timeout=40000); pg.wait_for_timeout(1200); shot(pg, "episode-sur-ce-telephone")
                    pg.keyboard.press("Escape"); pg.wait_for_timeout(600)
                essai("serie", serie)

                def vues():
                    pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_selector("#l-recents .tuile", timeout=40000); pg.wait_for_timeout(1200)
                    pg.click("#onglet-plus"); pg.wait_for_timeout(600); shot(pg, "menu-plus")
                    pg.evaluate("()=>{const m=document.getElementById('menu-plus');m.hidden=true;document.getElementById('onglet-plus').setAttribute('aria-expanded','false')}"); pg.wait_for_timeout(300)
                    pg.evaluate("location.hash='#mes-notes'"); pg.wait_for_timeout(2500); shot(pg, "mes-notes"); pg.keyboard.press("Escape"); pg.wait_for_timeout(500)
                    pg.evaluate("()=>window.ouvrirAide&&window.ouvrirAide('pas')"); pg.wait_for_timeout(800); shot(pg, "aide"); pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
                    for v in ("calendrier", "ma-liste", "collections", "gardes", "bilan"):
                        pg.evaluate(f"(()=>{{const a=document.querySelector('nav.vues a[data-v={v}]');if(a)a.click();else location.hash='#{v}'}})()")
                        pg.wait_for_timeout(3000); pg.evaluate("window.scrollTo(0,0)"); pg.wait_for_timeout(300); shot(pg, v)
                essai("vues", vues)

                def telecommande():
                    pg.evaluate("location.hash='#accueil'"); pg.wait_for_timeout(800)
                    pg.click("#tv-pastille"); pg.wait_for_timeout(1500); shot(pg, "telecommande")
                    pg.evaluate("(()=>{const r=document.querySelector('#rc');if(r)r.scrollTo(0,1e6)})()"); pg.wait_for_timeout(400); shot(pg, "telecommande-bas")
                    pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
                essai("telecommande", telecommande)

                def profil(p):
                    if not pg.locator(f".profils button[data-p={p}]").is_visible() and pg.locator("#d-avatar").count():
                        pg.click("#d-avatar"); pg.wait_for_timeout(500)
                        if p == "enfants": shot(pg, "profil-feuille")
                    pg.click(f".profils button[data-p={p}]")

                def enfants():
                    profil("enfants"); pg.wait_for_timeout(3000); pg.evaluate("window.scrollTo(0,0)"); shot(pg, "enfants-accueil")
                    pg.evaluate("location.hash='#ma-liste'"); pg.wait_for_timeout(2500); shot(pg, "enfants-ma-liste")
                    fiche("movie/438631", "enfants-fiche", "#f-corps .fiche-txt"); pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
                    profil("parent"); pg.wait_for_timeout(1500)
                essai("enfants", enfants)
                c.close()

                for mode in ("chargement", "injoignable"):
                    c = ctx(nav, largeur, mode); pg = c.new_page(); pg.on("pageerror", lambda e: err.append(str(e)[:200]))
                    try:
                        pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_timeout(2500 if mode == "chargement" else 6000); shot(pg, mode)
                    except Exception as e:
                        err.append(mode + " : " + str(e)[:160])
                    c.close()
            nav.close()
    R["requetes_box"] = sorted(set(R["requetes_box"]))
    print("requêtes vers la box :", R["requetes_box"] or "aucune")
    with open(f"{OUT}/{PRE}rapport.json", "w", encoding="utf-8") as f:
        json.dump(R, f, ensure_ascii=False, indent=1)


main()
