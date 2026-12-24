# -*- coding: utf-8 -*-
"""Captures 390x844 du lot 5 (notes-20261222) : fiche avec statut et « Ta note », rangée « À noter », page « Gardés ».
Aucun clic sur Noter / Garder / Le remettre : l'état « noté J'adore » de la fiche est simulé dans le navigateur (GET /w/note remplacé), la vraie base n'est pas modifiée.
Les routes de la box (/w/tv*, /w/reprendre, /w/nouveautes, /w/quota) sont remplacées par de fausses réponses : aucune commande vers Kodi.
usage : outils/venv-playwright/bin/python scripts/pwa-lot5-captures.py [dossier]"""
import json, os, sys
from playwright.sync_api import sync_playwright

OUT = sys.argv[1] if len(sys.argv) > 1 else "/srv/media-stack/plan/captures/pwa-20261222/lot5"
URL = os.environ.get("PWA_URL", "http://127.0.0.1:8480/")
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mobile/15E148 Safari/604.1)"
os.makedirs(OUT, exist_ok=True)
NOTE_FAUSSE = {"note": {"profil": "parent", "type": "movie", "tmdb": 329865, "etoiles": 5, "niveau": "adore", "libelle": "J'adore", "titre": "Premier contact", "source": "PWA"},
               "statut": {"type": "movie", "tmdb": 329865, "code": "streaming", "texte": "En streaming (AllDebrid)", "detail": "Pas de fichier sur le disque : lu à la demande. Rien n'est supprimé automatiquement.",
                          "remettre": False, "garder_possible": True, "trident": False, "retrait_prevu": None, "marque_garde": False}}


def faux(route):
    u = route.request.url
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
        pg.goto(URL, wait_until="domcontentloaded")
        pg.wait_for_selector("#l-anoter .nt-tuile", timeout=30000)
        pg.evaluate("document.getElementById('s-anoter').scrollIntoView({block:'start'})")
        pg.wait_for_timeout(1200)
        pg.screenshot(path=OUT + "/01-accueil-a-noter.png")
        # fiche : statut réel d'un film gardé (Tears of Steel)
        pg.goto(URL + "#fiche/movie/133701", wait_until="domcontentloaded")
        pg.wait_for_selector("#nt-bloc", timeout=30000)
        pg.wait_for_timeout(800)
        pg.screenshot(path=OUT + "/02-fiche-garde.png")
        # fiche : titre en streaming, noté J'adore (réponse simulée) -> suggestion « Garder sur le disque »
        ctx.route("**/w/note?**", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(NOTE_FAUSSE)) if "tmdb=329865" in r.request.url else r.continue_())
        pg.keyboard.press("Escape")
        pg.goto(URL + "#fiche/movie/329865", wait_until="domcontentloaded")
        pg.wait_for_selector("#nt-bloc .nt-sugg", timeout=30000)
        pg.wait_for_timeout(800)
        pg.screenshot(path=OUT + "/03-fiche-streaming-adore.png")
        # page Gardés / supprimés
        pg.goto(URL, wait_until="domcontentloaded")
        pg.wait_for_selector("nav.vues a[data-v=gardes]", timeout=30000)
        pg.click("nav.vues a[data-v=gardes]")
        pg.wait_for_selector("#g-corps .nt-ligne", timeout=30000)
        pg.wait_for_timeout(1200)
        pg.screenshot(path=OUT + "/04-gardes-supprimes.png")
        pg.evaluate("window.scrollTo(0,document.body.scrollHeight)")
        pg.wait_for_timeout(500)
        pg.screenshot(path=OUT + "/05-gardes-bas.png")
        print("erreurs JS :", erreurs or "aucune")
        nav.close()


main()
