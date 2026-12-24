# -*- coding: utf-8 -*-
"""Captures de la copie publique GitHub (lot 7, pwa-20261222) : mêmes noms et même cadrage mobile (390x844, x2 -> 780x1688)
que scripts/publication/captures/pwa-*.png, faites sur la vraie page 8480.
Lecture seule : aucune requête vers la box (routes /w/tv*, /a/tv/* remplacées ; pour la télécommande, l'état renvoyé est
« télé joignable, rien en lecture », sans contacter Kodi), aucun clic d'action (seulement ouvrir des fiches, des vues et la télécommande).
usage : outils/venv-playwright/bin/python scripts/pwa-lot7-captures-publiques.py <dossier>"""
import json, os, sys
from playwright.sync_api import sync_playwright
OUT = sys.argv[1]
URL = "http://127.0.0.1:8480/"
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
os.makedirs(OUT, exist_ok=True)
def faux(route):
    u = route.request.url
    if "/w/reprendre" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": [], "kodi": False}))
    if "/w/tv/riche" in u or "/w/tv/etat" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"joignable": True, "lecture": None}))
    return route.fulfill(status=200, content_type="application/json", body="{}")
def shot(pg, nom):
    pg.screenshot(path=f"{OUT}/{nom}.png"); print("ok", nom)
def fiche(pg, chemin):
    pg.goto(URL + "#fiche/" + chemin, wait_until="domcontentloaded")
    pg.wait_for_selector("#nt-bloc", timeout=30000); pg.wait_for_timeout(3500)
def defiler_vers(pg, sel, marge=12):
    pg.evaluate("""([s,m])=>{const f=document.querySelector('#fiche');const e=[...document.querySelectorAll(s)][0];
      f.scrollTo(0,e.getBoundingClientRect().top-f.getBoundingClientRect().top+f.scrollTop-m)}""", [sel, marge]); pg.wait_for_timeout(600)
with sync_playwright() as p:
    nav = p.chromium.launch(args=["--no-sandbox"])
    c = nav.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, user_agent=UA, is_mobile=True, has_touch=True, locale="fr-FR")
    c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil')}catch(e){}")
    for m in ("**/w/tv**", "**/w/reprendre**", "**/w/nouveautes**", "**/w/quota**", "**/a/tv/**"):
        c.route(m, faux)
    pg = c.new_page(); err = []; pg.on("pageerror", lambda e: err.append(str(e)[:200]))
    pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_selector("#l-recents .tuile .pv", timeout=30000); pg.wait_for_timeout(2500)
    shot(pg, "pwa-accueil")
    fiche(pg, "movie/438631"); shot(pg, "pwa-fiche")                         # Dune (2021) : médiathèque, streaming, Lire sur la TV
    pg.evaluate("""()=>{const f=document.querySelector('#fiche');const h=[...f.querySelectorAll('h4')].find(x=>/Sur ce téléphone/.test(x.textContent));
      const e=h.closest('.opt')||h;f.scrollTo(0,e.getBoundingClientRect().top-f.getBoundingClientRect().top+f.scrollTop-2)}"""); pg.wait_for_timeout(600)
    shot(pg, "pwa-sur-ce-telephone")
    pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
    fiche(pg, "tv/1429")                                                     # note « J'adore » réelle, statut « Gardé »
    defiler_vers(pg, "#f-corps .f-resume", 16); shot(pg, "pwa-notes")
    pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
    pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_selector("#l-recents .tuile", timeout=30000); pg.wait_for_timeout(1000)
    pg.click("#onglet-plus"); pg.wait_for_timeout(300); pg.click("#menu-plus a[data-mv=gardes]"); pg.wait_for_timeout(3000)
    pg.evaluate("window.scrollTo(0,0)"); pg.wait_for_timeout(300); shot(pg, "pwa-gardes")
    pg.click("#tv-pastille"); pg.wait_for_timeout(2000); shot(pg, "pwa-telecommande")
    print("erreurs JS :", err or "aucune"); c.close(); nav.close()
