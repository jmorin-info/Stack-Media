# -*- coding: utf-8 -*-
"""Captures du lot 6 (ergonomie) : mobile 390x844 (Chromium + WebKit) et bureau 1366x900.
Routes de la box remplacées (aucune requête vers Kodi), aucun clic d'action (lecture seule).
usage : outils/venv-playwright/bin/python captures.py <dossier> [prefixe]"""
import json, os, sys
from playwright.sync_api import sync_playwright
OUT = sys.argv[1]; PRE = sys.argv[2] if len(sys.argv) > 2 else ""
URL = "http://127.0.0.1:8480/"
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
os.makedirs(OUT, exist_ok=True)
def faux(route):
    u = route.request.url
    if "/w/reprendre" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": [], "kodi": False}))
    return route.fulfill(status=200, content_type="application/json", body="{}")
def ctx_de(nav, mobile, vide_encours=False):
    if mobile:
        c = nav.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, user_agent=UA, is_mobile=True, has_touch=True, locale="fr-FR")
    else:
        c = nav.new_context(viewport={"width": 1366, "height": 900}, locale="fr-FR")
    c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil')}catch(e){}")
    for m in ("**/w/tv**", "**/w/reprendre**", "**/w/nouveautes**", "**/w/quota**", "**/a/tv/**"):
        c.route(m, faux)
    return c
def shot(pg, nom):
    pg.screenshot(path=f"{OUT}/{PRE}{nom}.png"); print("ok", nom)
def main():
    with sync_playwright() as p:
        nav = p.chromium.launch(args=["--no-sandbox"])
        c = ctx_de(nav, True); pg = c.new_page(); err = []
        pg.on("pageerror", lambda e: err.append(str(e)[:200]))
        pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_timeout(300)
        shot(pg, "m01-accueil-chargement")
        pg.wait_for_selector("#l-pourtoi .tuile", timeout=30000); pg.wait_for_timeout(1500)
        shot(pg, "m02-accueil-haut")
        pg.evaluate("window.scrollBy(0,700)"); pg.wait_for_timeout(500); shot(pg, "m03-accueil-milieu")
        pg.goto(URL + "#fiche/movie/133701", wait_until="domcontentloaded")
        pg.wait_for_selector("#nt-bloc", timeout=30000); pg.wait_for_timeout(1500)
        shot(pg, "m04-fiche-mediatheque")
        pg.evaluate("document.querySelector('#fiche').scrollTo(0,700)"); pg.wait_for_timeout(400); shot(pg, "m05-fiche-mediatheque-bas")
        # fiche d'un titre « dispo » (premier de « À voir maintenant »)
        pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_selector("#l-dispo .tuile .vis", timeout=30000); pg.wait_for_timeout(800)
        pg.click("#l-dispo .tuile .vis"); pg.wait_for_selector("#f-titre", timeout=30000); pg.wait_for_timeout(2500)
        shot(pg, "m06-fiche-dispo")
        pg.keyboard.press("Escape")
        for v in ("gardes", "bilan", "collections", "calendrier", "ma-liste"):
            pg.evaluate(f"document.querySelector('nav.vues a[data-v={v}]').click()"); pg.wait_for_timeout(2500); shot(pg, f"m07-vue-{v}")
        # focus clavier : tabulation sur l'en-tête
        pg.click("nav.vues a[data-v=accueil]"); pg.wait_for_timeout(800); pg.evaluate("window.scrollTo(0,0)")
        for _ in range(3): pg.keyboard.press("Tab")
        pg.wait_for_timeout(200); shot(pg, "m08-focus-clavier")
        if PRE.startswith("apres"):
            pg.click("#onglet-plus"); pg.wait_for_timeout(400); shot(pg, "m10-menu-plus")
            pg.click("#menu-plus a[data-mv=bilan]"); pg.wait_for_timeout(2000); shot(pg, "m11-bilan-via-plus")
            pg.click("nav.vues a[data-v=accueil]"); pg.wait_for_timeout(800)
            pg.click("#as-q0"); pg.wait_for_timeout(300); shot(pg, "m12-assistant-focus"); pg.keyboard.press("Escape"); pg.evaluate("document.activeElement.blur()")
            # fiche ouverte depuis « Arrivés récemment » (boutons de gestion ajoutés)
            pg.evaluate("window.scrollTo(0,0)"); pg.click("#l-recents .tuile .vis"); pg.wait_for_selector("#nt-bloc", timeout=30000); pg.wait_for_timeout(2000)
            shot(pg, "m13-fiche-depuis-arrives")
            pg.evaluate("document.querySelector('#fiche').scrollTo(0,99999)"); pg.wait_for_timeout(400); shot(pg, "m14-fiche-depuis-arrives-bas")
            pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
            pg.click("#tv-pastille"); pg.wait_for_timeout(1500); shot(pg, "m15-telecommande")
            pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
            pg.click(".profils button[data-p=enfants]"); pg.wait_for_timeout(2500); shot(pg, "m16-profil-enfants")
            pg.click(".profils button[data-p=parent]"); pg.wait_for_timeout(1000)
        print("erreurs JS :", err or "aucune"); c.close()
        # service injoignable : toutes les /w/* coupées, cache local vide
        c = ctx_de(nav, True); c.route("**/w/**", lambda r: r.abort()); pg = c.new_page()
        pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_timeout(4000); shot(pg, "m09-injoignable"); c.close()
        # bureau
        c = ctx_de(nav, False); pg = c.new_page()
        pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_selector("#l-pourtoi .tuile", timeout=30000); pg.wait_for_timeout(1500)
        shot(pg, "d01-accueil")
        pg.goto(URL + "#fiche/movie/133701", wait_until="domcontentloaded"); pg.wait_for_selector("#nt-bloc", timeout=30000); pg.wait_for_timeout(1500)
        shot(pg, "d02-fiche"); c.close(); nav.close()
main()
