# -*- coding: utf-8 -*-
"""Essai en navigateur sans tête (Chromium de Playwright) de « Demande à l'assistant » : 390 px (téléphone) et 1366 px (bureau), contexte sécurisé,
micro, HTTPS. LECTURE SEULE : aucune action n'est confirmée (pas de lecture sur la télé, pas de téléchargement, pas d'ajout à Ma liste).
usage : outils/venv-playwright/bin/python scripts/assistant-navigateur.py [dossier_captures]
Accès sans identifiant : la station et 10.0.0.0/24 sont de confiance (décision « pas de mdp »)."""
import json, os, sys, time
from playwright.sync_api import sync_playwright

OUT = sys.argv[1] if len(sys.argv) > 1 else "/srv/media-stack/plan/portails-20261218/captures-assistant-20261219"
os.makedirs(OUT, exist_ok=True)
ADRESSES = [("http://127.0.0.1:8480/", "localhost"), ("http://10.0.0.10:8480/", "LAN HTTP"), ("https://10.0.0.10:8484/", "LAN HTTPS")]
SONDE = """() => ({secure: window.isSecureContext, mediaDevices: !!navigator.mediaDevices, getUserMedia: !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia),
  reco: !!(window.SpeechRecognition || window.webkitSpeechRecognition), sw: 'serviceWorker' in navigator, origine: location.origin})"""


INIT = "try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x')}catch(e){}"   # pas d'aide « Premiers pas » ouverte par-dessus


def main():
    rapport = {}
    with sync_playwright() as p:
        nav = p.chromium.launch(args=["--no-sandbox"])
        for url, nom in ADRESSES:
            ctx = nav.new_context(viewport={"width": 390, "height": 844}, ignore_https_errors=True, locale="fr-FR")
            ctx.add_init_script(INIT)
            pg = ctx.new_page()
            erreurs = []
            pg.on("pageerror", lambda e: erreurs.append(str(e)[:120]))
            pg.on("console", lambda m: erreurs.append(m.text[:120]) if m.type == "error" else None)
            pg.goto(url, wait_until="domcontentloaded")
            pg.wait_for_selector("#as-q0", timeout=15000)
            rapport[nom] = pg.evaluate(SONDE)
            rapport[nom]["note_pied"] = pg.inner_text("#as-barre")[:200]
            rapport[nom]["erreurs_console"] = erreurs[:5]
            ctx.close()
        # parcours complet en HTTPS : téléphone puis bureau
        for taille, w, h in (("tel", 390, 844), ("pc", 1366, 800)):
            ctx = nav.new_context(viewport={"width": w, "height": h}, ignore_https_errors=True, locale="fr-FR", color_scheme="dark" if taille == "tel" else "light")
            ctx.add_init_script(INIT)
            pg = ctx.new_page()
            erreurs = []
            pg.on("pageerror", lambda e: erreurs.append(str(e)[:120]))
            pg.on("console", lambda m: erreurs.append(m.text[:120]) if m.type == "error" else None)
            pg.goto("https://10.0.0.10:8484/", wait_until="domcontentloaded")
            pg.wait_for_selector("#as-q0")
            pg.wait_for_timeout(2500)
            pg.screenshot(path="%s/barre-%s.png" % (OUT, taille))
            pg.fill("#as-q0", "un thriller de moins de deux heures en 4K que je n'ai pas vu")
            t = time.time()
            pg.press("#as-q0", "Enter")
            pg.wait_for_selector("#as-dlg[open]")
            pg.wait_for_timeout(1200)
            pg.screenshot(path="%s/reflexion-%s.png" % (OUT, taille))
            pg.wait_for_selector(".as-carte, .as-conf, #as-fil .as-txt:not(.as-att)", timeout=60000)
            rapport["duree_navigateur_%s_s" % taille] = round(time.time() - t, 1)
            pg.wait_for_timeout(1500)
            rapport["cartes_%s" % taille] = pg.locator(".as-carte").count()
            rapport["boutons_%s" % taille] = pg.locator(".as-carte").first.locator("button, a").all_inner_texts() if pg.locator(".as-carte").count() else []
            rapport["debordement_%s" % taille] = pg.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 1")
            pg.screenshot(path="%s/reponse-%s.png" % (OUT, taille))
            # précision : demande floue -> une question, puce, propositions
            pg.wait_for_timeout(11000)       # reste sous la limite de 6 demandes par minute
            pg.fill("#as-q1", "un truc")
            pg.press("#as-q1", "Enter")
            pg.wait_for_selector(".as-puces button", timeout=60000)
            rapport["question_%s" % taille] = True
            pg.wait_for_timeout(11000)
            avant = pg.locator(".as-carte").count()
            pg.click("#as-fil .as-puces button >> nth=1")
            pg.wait_for_function("n => document.querySelectorAll('.as-carte').length > n", arg=avant, timeout=60000)
            pg.wait_for_timeout(800)
            pg.screenshot(path="%s/precision-%s.png" % (OUT, taille))
            # commande vocale écrite : la confirmation s'affiche, on n'appuie PAS dessus
            pg.wait_for_timeout(11000)
            pg.fill("#as-q1", "lance Inception sur la télé")
            pg.press("#as-q1", "Enter")
            pg.wait_for_selector(".as-conf", timeout=60000)
            rapport["confirmation_%s" % taille] = pg.inner_text(".as-conf")[:120]
            pg.screenshot(path="%s/confirmation-%s.png" % (OUT, taille))
            rapport["erreurs_console_%s" % taille] = erreurs[:5]
            ctx.close()
        # profil Enfants : horreur demandée
        ctx = nav.new_context(viewport={"width": 390, "height": 844}, ignore_https_errors=True, locale="fr-FR")
        ctx.add_init_script(INIT)
        pg = ctx.new_page()
        pg.goto("https://10.0.0.10:8484/", wait_until="domcontentloaded")
        pg.wait_for_selector("#as-q0")
        pg.click('.profils button[data-p="enfants"]')
        pg.wait_for_timeout(1200)
        pg.wait_for_timeout(11000)
        pg.fill("#as-q0", "un film d'horreur très gore")
        pg.press("#as-q0", "Enter")
        pg.wait_for_selector(".as-carte, #as-fil .as-txt:not(.as-att)", timeout=60000)
        pg.wait_for_timeout(1500)
        rapport["enfants_genres"] = pg.evaluate("() => [...document.querySelectorAll('.as-carte')].map(c => c.querySelector('h4').innerText)")
        pg.screenshot(path="%s/enfants-tel.png" % OUT)
        ctx.close()
        nav.close()
    print(json.dumps(rapport, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
