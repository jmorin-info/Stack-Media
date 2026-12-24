# -*- coding: utf-8 -*-
"""design-20261222 : captures de la copie publique GitHub, mêmes noms et même cadrage que scripts/publication/captures/pwa-*.png
(390x844, x2), plus pwa-clair.png (mode clair, 390) et pwa-ordinateur.png (PC, 1440x900).
Garde-fous : service worker bloqué ; toute écriture (POST) simulée ; état vu, Ma liste, Reprendre et télé simulés (ces routes lisent la
box côté serveur) : aucune requête vers la box 10.0.0.20 ; arrêt si la simulation n'est pas active. Aucun clic d'action.
Le prénom du profil principal est remplacé par « Parent » dans le HTML et le JavaScript servis au navigateur (rien n'est modifié côté serveur).
--nouvelles (publication-doc-20261223) : seulement pwa-versions (« Choisir la version », liste SIMULÉE : versions d'exemple, aucune recherche
d'indexeur), pwa-reglages (Réglages › Apparence, mode clair) et pwa-tv-eteinte (télécommande, état de la TV simulé : éteinte).
usage : outils/venv-playwright/bin/python scripts/design-20261222-captures-publiques.py <dossier> [--nouvelles]"""
import json, os, sys
from playwright.sync_api import sync_playwright

OUT = sys.argv[1]
NOUVELLES = "--nouvelles" in sys.argv[2:]
URL = "http://127.0.0.1:8480/"
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
os.makedirs(OUT, exist_ok=True)
SIM, BOX = [], []


def anonymiser(route):   # prénom du profil principal -> « Parent », dans le HTML et le JavaScript seulement
    if route.request.resource_type not in ("document", "script"):
        return route.continue_()
    r = route.fetch()
    corps = r.text().replace("Parent", "Parent").replace("parent", "parent")
    return route.fulfill(response=r, body=corps)


def v_ex(i, titre, taille, go, langues, cache, **k):   # version d'exemple (aucune donnée réelle d'indexeur)
    d = dict(id="ex%d" % i, titre_court=titre, taille_txt=taille, taille=int(go * 1e9), langues=langues, cache=cache,
             debit_txt=k.pop("debit", ""), groupe="Groupe " + "ABCDEFGH"[i], res=k.pop("res", 2160), dv=k.pop("dv", False),
             vf="VF" in langues, tier=k.pop("tier", 1), audio_rang=k.pop("audio", 1), score=k.pop("score", 0), langue_niveau="ok")
    d.update(k)
    return d


VERSIONS = {"ok": True, "etat": "pret", "nb": 6, "nb_cache": 4, "maj": 1766500000, "titre": "Dune", "regles": "VO + sous-titres français",
            "dans_mediatheque": True, "garder": False, "tickets": [],
            "explication": {"cache": "« Prête » : déjà chez le débrideur, se lit tout de suite. « Pas prête » : ni lue ni prise tant qu'elle n'y est pas."},
            "versions": [
                v_ex(0, "4K Remux · Dolby Vision · TrueHD Atmos", "64,8 Go", 64.8, "VF + VO", "local", provenance="A", actuelle=True,
                     debit="58 Mb/s", dv=True, tier=5, audio=5, score=3000),
                v_ex(1, "4K Remux · Dolby Vision FEL · TrueHD Atmos", "71,2 Go", 71.2, "VF + VO", "oui", recommandee=True, debit="63 Mb/s",
                     dv=True, tier=6, audio=5, score=3200),
                v_ex(2, "4K WEB · Dolby Vision · DD+ Atmos", "24,1 Go", 24.1, "VO (anglais)", "oui", debit="21 Mb/s", dv=True, tier=3, audio=3, score=2100),
                v_ex(3, "4K Bluray · HDR10 · DTS-HD MA", "38,6 Go", 38.6, "VF + VO", "oui", debit="34 Mb/s", tier=2, audio=4, score=1900),
                v_ex(4, "1080p Bluray · DTS", "14,3 Go", 14.3, "VF + VO", "oui", debit="12 Mb/s", res=1080, tier=1, audio=2, score=900),
                v_ex(5, "4K Remux · HDR10 · DTS:X", "66,0 Go", 66.0, "VO (anglais)", "non", debit="59 Mb/s", tier=4, audio=5, score=2600),
            ]}


def faux(route):
    u, m = route.request.url, route.request.method
    if "/w/versions" in u and m == "GET":   # liste simulée : la vraie route interrogerait les indexeurs
        return route.fulfill(status=200, content_type="application/json", body=json.dumps(VERSIONS))
    if "/w/tv/lg" in u and m == "GET":       # alimentation de la TV : simulée (« éteinte »), aucune requête vers la TV
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "etat": "veille", "appairee": True, "auto": True}))
    if "/w/vus/etat" in u:   # lit la bibliothèque Kodi de la box côté serveur : simulé (« pas encore vu »)
        t = "tv" if "type=tv" in u else "movie"
        d = {"ok": True, "type": t, "kodi": True, "connu": True, "attente": [], "terminees": [], "menage": "", "film": {"etat": "nonvu", "pct": 0}}
        if t == "tv":
            d.update(saisons={}, serie={"vus": 0, "total": 0})
        return route.fulfill(status=200, content_type="application/json", body=json.dumps(d))
    if "/w/ma-liste" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": []}))
    if "/w/reprendre" in u or m == "POST":
        SIM.append(m + " " + u)
    if "/w/reprendre" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": [], "kodi": False}))
    if "/w/tv/riche" in u or "/w/tv/etat" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "joignable": True, "lecture": None}))
    if m == "POST" and "/w/profil" not in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "message": "Simulé."}))
    if any(k in u for k in ("/w/tv", "/a/tv/", "/w/nouveautes", "/w/quota", "/w/assistant", "/w/telecommande")):
        return route.fulfill(status=200, content_type="application/json", body="{}")
    return route.continue_()


def contexte(nav, largeur=390, theme="sombre"):
    if largeur >= 900:
        c = nav.new_context(service_workers="block", viewport={"width": largeur, "height": 900}, locale="fr-FR")
    else:
        c = nav.new_context(service_workers="block", viewport={"width": 390, "height": 844}, device_scale_factor=2, user_agent=UA, is_mobile=True, has_touch=True, locale="fr-FR")
    c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil');localStorage.setItem('theme','%s')}catch(e){}" % theme)
    c.on("request", lambda rq: BOX.append(rq.url) if ("10.0.0.20" in rq.url or "10.0.0.30" in rq.url) else None)
    c.route("**/*", anonymiser)
    c.route("**/w/**", faux); c.route("**/a/**", faux); c.route("**/api/**", faux)
    pg = c.new_page()
    pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_selector("#l-recents .tuile .vis", timeout=40000); pg.wait_for_timeout(2500)
    if not any("/w/reprendre" in x for x in SIM) or pg.evaluate("()=>!!(navigator.serviceWorker&&navigator.serviceWorker.controller)"):
        raise SystemExit("ARRÊT : simulation inactive : aucune capture")
    return c, pg


def shot(pg, nom):
    if BOX:
        raise SystemExit("ARRÊT : requête vers la box détectée")
    pg.screenshot(path=f"{OUT}/{nom}.png"); print("ok", nom)


def fiche(pg, chemin):
    pg.evaluate("h=>{location.hash=h}", "#fiche/" + chemin)
    pg.wait_for_selector("#f-options", timeout=40000); pg.wait_for_timeout(3500)


def defiler_vers(pg, js_element, marge=12):
    pg.evaluate("""([s,m])=>{const f=document.querySelector('#fiche');const e=(new Function('return '+s))();if(!e)return;
      f.scrollTo(0,e.getBoundingClientRect().top-f.getBoundingClientRect().top+f.scrollTop-m)}""", [js_element, marge]); pg.wait_for_timeout(700)


def nouvelles(nav, err):
    c, pg = contexte(nav); pg.on("pageerror", lambda e: err.append(str(e)[:200]))
    fiche(pg, "movie/438631")
    pg.evaluate("()=>window.versionsOuvrir({type:'movie',tmdb:438631,titre:'Dune'})")
    pg.wait_for_selector("#d-vx .vx-l", timeout=20000); pg.wait_for_timeout(1200); shot(pg, "pwa-versions")
    c.close()
    c, pg = contexte(nav, 390, "clair"); pg.on("pageerror", lambda e: err.append(str(e)[:200]))
    pg.evaluate("()=>window.designReglages()"); pg.wait_for_selector("#d-reglages [data-theme-v]", timeout=20000); pg.wait_for_timeout(1000)
    shot(pg, "pwa-reglages")
    c.close()
    c, pg = contexte(nav); pg.on("pageerror", lambda e: err.append(str(e)[:200]))
    pg.click("#tv-pastille"); pg.wait_for_timeout(2500); shot(pg, "pwa-tv-eteinte")
    c.close()


with sync_playwright() as p:
    nav = p.chromium.launch(args=["--no-sandbox"])
    err = []
    if NOUVELLES:
        nouvelles(nav, err); nav.close()
        print("erreurs JS :", err or "aucune", "| écritures simulées :", sum(1 for x in SIM if x.startswith("POST")), "| box :", len(BOX))
        raise SystemExit(0)
    c, pg = contexte(nav); pg.on("pageerror", lambda e: err.append(str(e)[:200]))
    shot(pg, "pwa-accueil")
    fiche(pg, "movie/438631"); shot(pg, "pwa-fiche")                               # Dune (2021)
    defiler_vers(pg, "[...document.querySelectorAll('#fiche h4')].find(x=>/Sur ce téléphone/.test(x.textContent))?.closest('.opt')", 2)
    shot(pg, "pwa-sur-ce-telephone")
    pg.keyboard.press("Escape"); pg.wait_for_timeout(500)
    fiche(pg, "tv/1429")                                                           # note réelle (« J'adore »), statut Gardé
    defiler_vers(pg, "document.querySelector('#vu-ligne')", 140); shot(pg, "pwa-notes")
    pg.keyboard.press("Escape"); pg.wait_for_timeout(500)
    pg.click("#onglet-plus"); pg.wait_for_timeout(500); pg.click("#menu-plus a:has-text(\"Gardés\") >> visible=true"); pg.wait_for_timeout(3000)
    pg.evaluate("window.scrollTo(0,0)"); pg.wait_for_timeout(300); shot(pg, "pwa-gardes")
    pg.click("#tv-pastille"); pg.wait_for_timeout(2000); shot(pg, "pwa-telecommande")
    c.close()
    c, pg = contexte(nav, 390, "clair"); pg.on("pageerror", lambda e: err.append(str(e)[:200]))
    fiche(pg, "movie/438631"); shot(pg, "pwa-clair")
    c.close()
    c, pg = contexte(nav, 1440); pg.on("pageerror", lambda e: err.append(str(e)[:200]))
    shot(pg, "pwa-ordinateur")
    c.close(); nav.close()
    print("erreurs JS :", err or "aucune", "| écritures simulées :", sum(1 for x in SIM if x.startswith("POST")), "| box :", len(BOX))
