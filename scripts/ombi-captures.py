#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ombi-captures.py (22/12/2026) : captures d'Ombi (3579) au bureau 1440x900 et au téléphone 390x844, page de connexion puis intérieur.
Intérieur sans session : un faux jeton JWT NON SIGNE est posé dans le stockage local du navigateur sans tête (le serveur ne le voit jamais :
la requête est réécrite avant l'envoi) et chaque appel /api/ part avec l'en-tête « ApiKey » (clé lue dans la base d'Ombi, jamais affichée,
mécanisme d'API officiel d'Ombi). LECTURE SEULE : aucune action, aucun clic de demande.
usage : outils/venv-playwright/bin/python scripts/ombi-captures.py PREFIXE [dossier]        (PREFIXE = avant | apres)"""
import base64, json, os, sqlite3, sys, time
from playwright.sync_api import sync_playwright

PREFIXE = sys.argv[1] if len(sys.argv) > 1 else "avant"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/srv/media-stack/plan/captures/ombi-20261222"
os.makedirs(OUT, exist_ok=True)
BASE = "http://127.0.0.1:3579"
TAILLES = (("bureau", 1440, 900), ("mobile", 390, 844))
PAGES = (("connexion", "/login", False), ("decouvrir", "/discover", True), ("demandes", "/requests-list", True), ("fiche", "/details/movie/1003596", True),
         ("reglages", "/Settings/Customization", True), ("utilisateurs", "/usermanagement", True), ("signalements", "/issues", True))


def cle():
    c = sqlite3.connect("file:/srv/media-stack/config/ombi/OmbiSettings.db?mode=ro", uri=True)
    return json.loads(c.execute("select Content from GlobalSettings where SettingsName='OmbiSettings'").fetchone()[0]).get("ApiKey", "")


def b64(d):
    return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")


def faux_jeton():
    exp = int(time.time()) + 3600
    return ".".join((b64({"alg": "none", "typ": "JWT"}), b64({"sub": "apercu", "name": "apercu", "unique_name": "apercu", "role": ["Admin", "PowerUser", "RequestMovie", "RequestTv", "AutoApproveMovie", "AutoApproveTv"], "exp": exp, "nbf": exp - 3600}), "x"))


def main():
    K = cle()
    jeton = faux_jeton()
    with sync_playwright() as p:
        nav = p.chromium.launch(args=["--no-sandbox"])
        for taille, w, h in TAILLES:
            ctx = nav.new_context(viewport={"width": w, "height": h}, locale="fr-FR", color_scheme="dark")
            ctx.add_init_script("try{localStorage.setItem('id_token','%s');localStorage.setItem('aide-vue','1')}catch(e){}" % jeton)

            def reecrire(route, request):
                en = {k: v for k, v in request.headers.items() if k.lower() != "authorization"}
                en["ApiKey"] = K
                route.continue_(headers=en)
            ctx.route("**/api/**", reecrire)
            for nom, chemin, interieur in PAGES:
                if not interieur:
                    ctx2 = nav.new_context(viewport={"width": w, "height": h}, locale="fr-FR", color_scheme="dark")
                    pg = ctx2.new_page()
                else:
                    ctx2, pg = None, ctx.new_page()
                pg.goto(BASE + chemin, wait_until="domcontentloaded")
                pg.wait_for_timeout(6000)
                pg.screenshot(path="%s/%s-%s-%s.png" % (OUT, PREFIXE, nom, taille))
                print(taille, nom, "->", pg.url.replace(BASE, ""), flush=True)
                pg.close()
                if ctx2:
                    ctx2.close()
            ctx.close()
        nav.close()


main()
