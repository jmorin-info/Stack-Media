# -*- coding: utf-8 -*-
"""Parcours navigateur du bouton d'alimentation de la TV (pwa-tvlg-20261222), Chromium et WebKit, téléphone 390 px.
Sécurité : service worker bloqué ; /w/tv/lg, /w/tv*, /a/*, /w/reprendre et TOUT POST reçoivent des réponses simulées : la TV et la box ne sont
jamais jointes (contrôlé : aucune requête vers 10.0.0.20 ni 10.0.0.30). --injecter : ajoute la balise de tvlg.js à la page servie (avant l'insertion
dans page.html) et sert tvlg.js depuis le disque.
usage : outils/venv-playwright/bin/python scripts/tvlg-parcours-navigateur.py <dossier> [--injecter] [--base http://127.0.0.1:8480]"""
import argparse, json, os, urllib.parse
from playwright.sync_api import sync_playwright

A = argparse.ArgumentParser(); A.add_argument("dossier"); A.add_argument("--injecter", action="store_true"); A.add_argument("--base", default="http://127.0.0.1:8480")
ARGS = A.parse_args(); B = ARGS.base.rstrip("/"); os.makedirs(ARGS.dossier, exist_ok=True)
JS = "/srv/media-stack/config/demandes/app/tvlg.js"
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
VERTS, ROUGES = [], []


def verif(nom, cond, d=""):
    (VERTS if cond else ROUGES).append(nom); print(("  ok  " if cond else "  ECHEC ") + nom + ("" if cond else f" : {d}"), flush=True)


def parcours(nav, moteur):
    S = {"etat": {"ok": True, "etat": "allumee", "appairee": True, "sur_la_box": True, "veille_auto": True, "veille_minutes": 30, "age": 3, "programme": None},
         "posts": [], "lecture": True, "interdits": []}
    c = nav.new_context(service_workers="block", viewport={"width": 390, "height": 844}, device_scale_factor=2, user_agent=UA, has_touch=True,
                        is_mobile=moteur == "chromium", locale="fr-FR")
    c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil');localStorage.setItem('profil','parent')}catch(e){}")
    c.on("request", lambda r: S["interdits"].append(r.url) if ("10.0.0.20" in r.url or "10.0.0.30" in r.url) else None)

    def tvlg(route):
        rq = route.request
        if rq.method == "POST":
            b = json.loads(rq.post_data or "{}"); S["posts"].append(b)
            if b.get("cmd") == "eteindre" and S["lecture"] and not b.get("forcer"):
                return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": False, "confirmer": True, "message": "Une lecture est en cours sur la télé. Éteindre la TV quand même ? (la lecture continue sur la box)"}))
            if b.get("cmd") == "eteindre":
                S["etat"].update(etat="injoignable", eteinte_volontairement=True)
                return route.fulfill(status=200, content_type="application/json", body=json.dumps(dict(S["etat"], ok=True, message="La TV s'éteint.")))
            if b.get("cmd") == "allumer":
                S["etat"].update(etat="allumee", eteinte_volontairement=False)
                return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "attente": True, "message": "Allumage demandé."}))
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "message": "Simulé."}))
        return route.fulfill(status=200, content_type="application/json", body=json.dumps(S["etat"]))

    def autres(route):
        rq = route.request; p = urllib.parse.urlsplit(rq.url).path
        if p.startswith("/w/tv/lg"):
            return tvlg(route)
        if rq.method == "POST" or p.startswith(("/w/tv", "/a/", "/w/reprendre", "/w/nouveautes", "/w/quota", "/w/ma-liste", "/w/vus/etat")):
            body = {"ok": True, "joignable": True, "lecture": None, "items": [], "message": "Simulé."}
            return route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
        return route.continue_()
    c.route("**/w/**", autres); c.route("**/a/**", autres)
    if ARGS.injecter:
        c.route("**/tvlg.js*", lambda r: r.fulfill(status=200, content_type="text/javascript", body=open(JS, encoding="utf-8").read()))

        def page(r):
            rep = r.fetch(); h = rep.text()
            if "tvlg.js" not in h:
                h = h.replace('<script src="/remote.js?v=4"></script>', '<script src="/remote.js?v=4"></script><script src="/tvlg.js?v=1"></script>', 1)
            r.fulfill(response=rep, body=h)
        c.route(B + "/", page)
    pg = c.new_page(); erreurs = []
    pg.on("pageerror", lambda e: erreurs.append(str(e)))
    pg.goto(B + "/#accueil"); pg.wait_for_timeout(1500)
    pg.evaluate("window.ouvrirRC()"); pg.wait_for_timeout(1200)
    b = pg.locator("#tvlg-b")
    verif(f"{moteur} : bouton présent, « Éteindre la TV »", b.count() == 1 and "Éteindre la TV" in b.inner_text(), b.inner_text() if b.count() else "absent")
    verif(f"{moteur} : état « TV allumée »", pg.locator("#tvlg-l").inner_text() == "TV allumée")
    pg.screenshot(path=f"{ARGS.dossier}/{moteur}-1-allumee.png")
    b.click(); pg.wait_for_timeout(800)
    f = pg.locator("#tvlg-feuille[open]")
    verif(f"{moteur} : lecture en cours -> feuille de confirmation", f.count() == 1)
    pg.screenshot(path=f"{ARGS.dossier}/{moteur}-2-confirmation.png")
    if f.count():
        f.locator('[data-r="1"]').click(); pg.wait_for_timeout(1200)
    verif(f"{moteur} : confirmé -> envoi avec forcer", any(p.get("cmd") == "eteindre" and p.get("forcer") for p in S["posts"]), S["posts"])
    pg.wait_for_timeout(4500)
    verif(f"{moteur} : état « TV éteinte », bouton « Allumer la TV »", pg.locator("#tvlg-l").inner_text() == "TV éteinte" and "Allumer" in b.inner_text(),
          (pg.locator("#tvlg-l").inner_text(), b.inner_text()))
    pg.screenshot(path=f"{ARGS.dossier}/{moteur}-3-eteinte.png")
    pg.locator("#tvlg-plus").click(); pg.wait_for_timeout(700)
    verif(f"{moteur} : feuille minuterie et réglage", pg.locator("#tvlg-feuille[open] #tvlg-auto").count() == 1)
    pg.screenshot(path=f"{ARGS.dossier}/{moteur}-4-minuterie.png")
    pg.locator('#tvlg-feuille[open] [data-p="30"]').click(); pg.wait_for_timeout(700)
    verif(f"{moteur} : « dans 30 min » envoyé", any(p.get("cmd") == "programmer" and p.get("minutes") == 30 for p in S["posts"]))
    b.click(); pg.wait_for_timeout(3500)
    verif(f"{moteur} : allumer -> « TV allumée »", pg.locator("#tvlg-l").inner_text() == "TV allumée", pg.locator("#tvlg-l").inner_text())
    S["etat"].update(etat="allumee", appairee=False)
    pg.evaluate("document.getElementById('rc').close()"); pg.evaluate("window.ouvrirRC()"); pg.wait_for_timeout(1200)
    verif(f"{moteur} : non appairée -> phrase d'explication", "non appairée" in pg.locator("#tvlg-l").inner_text())
    n = len(S["posts"]); b.click(); pg.wait_for_timeout(500)
    verif(f"{moteur} : non appairée -> aucun envoi, message", len(S["posts"]) == n and "appairer" in pg.locator("#msg").inner_text(), pg.locator("#msg").inner_text())
    pg.screenshot(path=f"{ARGS.dossier}/{moteur}-5-non-appairee.png")
    # « Lire sur la TV » TV éteinte : bouton factice de même classe que celui de la fiche (aucune lecture réelle)
    S["etat"].update(etat="injoignable", appairee=True, age=1)
    pg.evaluate("document.getElementById('rc').close();window.__lu=0;const b=document.createElement('button');b.className='tv-bt tv-lire';b.id='faux-lire';b.textContent='Lire sur la TV';b.onclick=()=>{window.__lu++};document.body.appendChild(b)")
    pg.locator("#faux-lire").click(); pg.wait_for_timeout(1500)
    verif(f"{moteur} : Lire sur la TV, TV éteinte -> proposition d'allumer", pg.locator("#tvlg-feuille[open] [data-r=allumer]").count() == 1 and pg.evaluate("window.__lu") == 0)
    pg.screenshot(path=f"{ARGS.dossier}/{moteur}-6-lire-tv-eteinte.png")
    pg.locator('#tvlg-feuille[open] [data-r="lire"]').click(); pg.wait_for_timeout(600)
    verif(f"{moteur} : « Lire quand même » -> lecture lancée une fois", pg.evaluate("window.__lu") == 1, pg.evaluate("window.__lu"))
    verif(f"{moteur} : aucune erreur JavaScript", not erreurs, erreurs)
    verif(f"{moteur} : aucune requête vers la box ou la TV", not S["interdits"], S["interdits"])
    c.close()


with sync_playwright() as p:
    for m in ("chromium", "webkit"):
        nav = getattr(p, m).launch(); parcours(nav, m); nav.close()
print(f"\n{len(VERTS)} vertes, {len(ROUGES)} rouges")
raise SystemExit(0 if not ROUGES else 3)
