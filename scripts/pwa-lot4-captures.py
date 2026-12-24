# -*- coding: utf-8 -*-
"""Captures 390x844 du lot 4 (pwa-20261222) : fiche avec le bloc « Sur ce téléphone », épisode, télécommande avec les icônes Lucide.
AUCUNE commande vers la box Kodi : toutes les routes qui l'interrogent (/w/tv*, /w/reprendre, /w/nouveautes, /w/quota) sont REMPLACÉES dans le navigateur
par de fausses réponses (le serveur ne les reçoit jamais). Lecture seule côté pile (aucun clic sur Télécharger / Convertir / Regarder).
usage : outils/venv-playwright/bin/python scripts/pwa-lot4-captures.py [dossier]"""
import json, os, sys
from playwright.sync_api import sync_playwright

OUT = sys.argv[1] if len(sys.argv) > 1 else "/srv/media-stack/plan/captures/pwa-20261222/lot4"
URL = os.environ.get("PWA_URL", "http://127.0.0.1:8480/")
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
os.makedirs(OUT, exist_ok=True)
FAUX_TV = {"joignable": True, "profil_kodi": "Parent", "lecture": {"titre": "Dune", "titre_court": "Dune", "serie": "", "pause": False, "position": 3120, "duree": 9326,
           "qualite": "2160p HDR10", "audio_actuel": 0, "st_actuel": 0, "audio_pistes": [{"i": 0, "t": "Anglais TrueHD 7.1"}, {"i": 1, "t": "Français TrueHD 7.1"}],
           "st_pistes": [{"i": 0, "t": "Français"}], "intro": None, "affiche": ""}, "volume": {"niveau": 40, "muet": False}}


def faux(route):
    u = route.request.url
    if "/w/tv/riche" in u or "/w/tv/etat" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps(FAUX_TV))
    if "/w/reprendre" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": [], "kodi": False}))
    return route.fulfill(status=200, content_type="application/json", body="{}")


def main():
    with sync_playwright() as p:
        nav = p.chromium.launch(args=["--no-sandbox"])
        ctx = nav.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, user_agent=UA, is_mobile=True, has_touch=True, locale="fr-FR")
        ctx.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x')}catch(e){}")
        for motif in ("**/w/tv**", "**/w/reprendre**", "**/w/nouveautes**", "**/w/quota**", "**/a/tv/**"):
            ctx.route(motif, faux)
        pg = ctx.new_page()
        erreurs = []
        pg.on("pageerror", lambda e: erreurs.append(str(e)[:160]))
        pg.goto(URL + "#fiche/movie/438631", wait_until="domcontentloaded")
        pg.wait_for_selector("#tel-film:not(.vide) .rang", timeout=45000)
        pg.wait_for_timeout(800)
        el = pg.locator("#tel-film")
        el.scroll_into_view_if_needed()
        pg.evaluate("document.getElementById('tel-film').scrollIntoView({block:'start'})")
        pg.wait_for_timeout(400)
        pg.screenshot(path=OUT + "/01-fiche-sur-ce-telephone.png")
        pg.evaluate("document.getElementById('f-corps').scrollTo(0,0);document.querySelector('#fiche').scrollTo(0,0)")
        pg.wait_for_timeout(300)
        pg.screenshot(path=OUT + "/02-fiche-haut.png")
        # télécommande (fausses données)
        pg.keyboard.press("Escape")
        pg.goto(URL, wait_until="domcontentloaded")
        pg.wait_for_selector("#tv-pastille", timeout=20000)
        pg.screenshot(path=OUT + "/03-accueil-icones.png")
        pg.click("#tv-pastille")
        pg.wait_for_selector("#rc-pad, .rc-haut", timeout=15000)
        pg.wait_for_timeout(1200)
        pg.screenshot(path=OUT + "/04-telecommande-haut.png")
        pg.evaluate("(()=>{for(const s of [document.querySelector(\"#rc .rc-in\"),document.querySelector(\"#rc\")]){if(s)s.scrollTo(0,99999)}})()")
        pg.wait_for_timeout(400)
        pg.screenshot(path=OUT + "/05-telecommande-bas.png")
        # épisode d'une série (Space Goofs, saison 1, épisode 2 : version mobile déjà prête)
        pg.keyboard.press("Escape")
        pg.goto(URL + "#fiche/tv/11801", wait_until="domcontentloaded")
        pg.wait_for_selector('.ep[data-ep="2"][data-eid]', timeout=45000)
        pg.click('.ep[data-ep="2"] [data-detail="2"]')
        pg.wait_for_selector("#tel-ep2:not(.vide) .rang", timeout=45000)
        pg.wait_for_timeout(600)
        pg.evaluate("document.getElementById('tel-ep2').scrollIntoView({block:'start'})")
        pg.wait_for_timeout(400)
        pg.screenshot(path=OUT + "/06-episode-sur-ce-telephone.png")
        if os.environ.get("LOT4_CONVERSION") == "1":    # vraie conversion (film 4K HDR : tres longue), annulée dès la progression visible
            pg.goto(URL + "#fiche/movie/438631", wait_until="domcontentloaded")
            pg.wait_for_selector('#tel-film [data-t="convertir"]', timeout=45000)
            pg.click('#tel-film [data-t="convertir"]')
            pg.wait_for_selector('#tel-trav-film .barre', timeout=20000)
            pg.wait_for_function("(()=>{const b=document.querySelector('#tel-trav-film .barre');return b&&+b.getAttribute('aria-valuenow')>0})()", timeout=90000)
            pg.evaluate("document.getElementById('tel-film').scrollIntoView({block:'start'})")
            pg.wait_for_timeout(500)
            pg.screenshot(path=OUT + "/07-version-mobile-progression.png")
            pg.click('#tel-trav-film [data-t="annuler"]')
        print("erreurs page :", erreurs[:5])
        nav.close()


main()
