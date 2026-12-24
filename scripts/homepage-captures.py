#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""homepage-captures.py (22/12/2026, chantier homepage-ntfy-20261222, 2e passe) : captures de la page d'accueil Homepage (3010).
Bureau 1366x900 et téléphone 390x844, écran visible et page complète. LECTURE SEULE : aucun clic, aucune saisie.
Relève aussi les tuiles en erreur (texte « API Error », « Error », widget vide) et les liens de la page (fichier liens-PREFIXE.txt).
usage : outils/venv-playwright/bin/python scripts/homepage-captures.py PREFIXE [dossier]     (PREFIXE = passe2-avant | passe2-apres)"""
import os, sys
from playwright.sync_api import sync_playwright

PREFIXE = sys.argv[1] if len(sys.argv) > 1 else "passe2-avant"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/srv/media-stack/plan/captures/homepage-20261222"
os.makedirs(OUT, exist_ok=True)
BASE = "http://127.0.0.1:3010/"
TAILLES = (("bureau", 1366, 900), ("telephone", 390, 844))


def main():
    with sync_playwright() as p:
        nav = p.chromium.launch(args=["--no-sandbox"])
        liens = set()
        for taille, w, h in TAILLES:
            ctx = nav.new_context(viewport={"width": w, "height": h}, locale="fr-FR", color_scheme="dark",
                                  is_mobile=(taille == "telephone"), device_scale_factor=2 if taille == "telephone" else 1)
            pg = ctx.new_page()
            erreurs = []
            pg.on("console", lambda m: erreurs.append(m.text) if m.type == "error" else None)
            pg.goto(BASE, wait_until="networkidle")
            pg.wait_for_timeout(5000)
            pg.screenshot(path="%s/%s-%s.png" % (OUT, PREFIXE, taille))
            # la page défile dans un conteneur interne : on agrandit la fenêtre à la hauteur du contenu pour la version « complet »
            haut = pg.evaluate("Math.max(...[...document.querySelectorAll('*')].map(e => e.scrollHeight))")
            pg.set_viewport_size({"width": w, "height": min(int(haut) + 40, 9000)})
            pg.wait_for_timeout(1500)
            pg.screenshot(path="%s/%s-%s-complet.png" % (OUT, PREFIXE, taille), full_page=True)
            for a in pg.query_selector_all("a[href]"):
                liens.add(a.get_attribute("href"))
            txt = pg.inner_text("body")
            ko = [l for l in txt.splitlines() if any(m in l for m in ("API Error", "Erreur", "Error", "erreur API"))]
            print(taille, "hauteur du contenu :", haut, "px ; tuiles en erreur :", ko or "aucune",
                  "; erreurs console :", len(erreurs), flush=True)
            for e in erreurs[:8]:
                print("   console :", e[:160])
            ctx.close()
        with open("%s/liens-%s.txt" % (OUT, PREFIXE), "w", encoding="utf-8") as f:
            f.write("\n".join(sorted(l for l in liens if l)) + "\n")
        nav.close()


if __name__ == "__main__":
    main()
