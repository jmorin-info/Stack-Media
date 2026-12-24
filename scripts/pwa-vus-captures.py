# -*- coding: utf-8 -*-
"""Parcours et captures du chantier pwa-vus-20261222 (notes modifiables, état vu) sur la page 8480, téléphone 390x844 (et 360 avec --largeur 360).
AUCUNE écriture réelle : toutes les requêtes POST (/w/noter, /w/vus/*, /w/action…) et les routes de la box (/w/tv, /w/reprendre, /a/tv) sont SIMULÉES ;
l'état vu (/w/vus/etat) est simulé lui aussi (jamais lu sur la box pendant les captures). Lectures réelles : page, fiches, options (lecture seule).
  --mode repro : page actuelle, parcours de jmorin du 22/12 (« Je n'aime pas » depuis « À noter », puis chercher comment corriger)
  --mode apres : même parcours + fiche série (indicateurs, menu d'épisode, saison, en attente), film, « Mes notes », Reprendre
  --injecter   : sert vus.js et notes.js locaux (avant leur mise en service) en les injectant dans la page (VUS_NOTES_JS = autre notes.js)
usage : outils/venv-playwright/bin/python scripts/pwa-vus-captures.py <dossier> <prefixe> --mode repro|apres [--moteur chromium|webkit|les-deux] [--largeur 390|360] [--injecter]"""
import argparse, json, os, re, time
from playwright.sync_api import sync_playwright
A = argparse.ArgumentParser(); A.add_argument("dossier"); A.add_argument("prefixe")
A.add_argument("--mode", choices=("repro", "apres"), default="apres"); A.add_argument("--moteur", choices=("chromium", "webkit", "les-deux"), default="chromium")
A.add_argument("--largeur", type=int, choices=(390, 360), default=390); A.add_argument("--injecter", action="store_true")
ARGS = A.parse_args()
APP = "/srv/media-stack/config/demandes/app"
URL = "http://127.0.0.1:8480/"
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
os.makedirs(ARGS.dossier, exist_ok=True)
SERIE = (292741, "Nocturne")
FILM = (438631, "Dune")
NOTES = {}          # notes simulées : (type, tmdb) -> niveau
FILE = []           # actions vu simulées
RAPPORT = {"ecritures_simulees": [], "erreurs_js": [], "requetes_box": []}
A_NOTER = [{"type": "tv", "tmdb": SERIE[0], "titre": SERIE[1], "annee": 2025, "poster": "", "vu_le": "21/12"},
           {"type": "movie", "tmdb": FILM[0], "titre": FILM[1], "annee": 2021, "poster": "", "vu_le": "20/12"}]


def etat_vu(t, tmdb, attente=False):
    if t == "movie":
        return {"ok": True, "type": t, "tmdb": tmdb, "kodi": True, "connu": True, "attente": [], "terminees": [],
                "menage": "Rien n'est supprimé. Marqué vu, ce film pourra être PROPOSÉ dans « Vu, à supprimer ? » (Bilan) dans 30 jours ; il ne part jamais sans ton appui et ta confirmation.",
                "film": {"etat": "encours", "pct": 42, "reste_min": 88, "deja_vu": False, "vu_le": "20/12"}}
    sa = {}
    for s in range(1, 8):
        ep = {}
        for e in range(1, 25):
            if s == 1 and e <= 3:
                x = {"etat": "vu", "pct": 100, "vu_le": "1%d/12" % e}
            elif s == 1 and e == 4:
                x = {"etat": "encours", "pct": 35, "reste_min": 31, "deja_vu": False, "vu_le": "21/12"}
            else:
                x = {"etat": "nonvu", "pct": 0}
            if attente and s == 1 and e == 5:
                x["attente"] = "vu"
            ep[str(e)] = x
        sa[str(s)] = {"vus": 3 if s == 1 else 0, "total": 24, "episodes": ep}
    att = [{"id": 7, "action": "vu", "portee": "episode", "saison": 1, "episode": 5, "quoi": "S01E05", "libelle": "S01E05 : marqué vu", "etat": "attente",
            "message": "En attente : lecture en cours sur la télé (pause comprise). Appliqué après la lecture."}] if attente else []
    return {"ok": True, "type": t, "tmdb": tmdb, "kodi": True, "connu": True, "attente": att, "terminees": [],
            "menage": "Rien n'est supprimé. Une série terminée et entièrement vue pourra être PROPOSÉE dans « Vu, à supprimer ? » (Bilan) 30 jours après ; rien ne part sans ton appui et ta confirmation.",
            "saisons": sa, "serie": {"vus": 3, "total": 168, "prochain": {"s": 1, "e": 4, "titre": "", "pct": 35, "entame": True}}}


def faux(route):
    r = route.request
    u = r.url
    if r.method == "POST":
        corps = r.post_data or ""
        RAPPORT["ecritures_simulees"].append([u.split("8480")[-1], corps[:200]])
        if "/w/noter" in u:
            c = json.loads(corps or "{}")
            NOTES[(c.get("type"), int(c.get("tmdb") or 0))] = c.get("niveau")
            lib = {"aime_pas": "Je n'aime pas", "aime": "J'aime", "adore": "J'adore"}.get(c.get("niveau"), "")
            e = {"aime_pas": 1, "aime": 4, "adore": 5}.get(c.get("niveau"), 0)
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "note": {"etoiles": e, "niveau": c.get("niveau") if e else "", "libelle": lib},
                                 "statut": {"code": "streaming", "texte": "En streaming (AllDebrid)"}, "message": ("Noté : %s." % lib) if e else "Note retirée."}))
        if "/w/vus/marquer" in u:
            FILE.append(json.loads(corps or "{}"))
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "id": 7, "attente": True, "message": "En attente"}))
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "message": "Simulé (essai)."}))
    if "/w/vus/etat" in u:
        RAPPORT.setdefault("etat_vu_lu", []).append(u.split("?")[1])
        q = dict(x.split("=") for x in u.split("?")[1].split("&"))
        return route.fulfill(status=200, content_type="application/json", body=json.dumps(etat_vu(q["type"], int(q["tmdb"]), attente=bool(FILE))))
    if "/w/a-noter" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": [x for x in A_NOTER if (x["type"], x["tmdb"]) not in NOTES]}))
    if "/w/note?" in u:
        q = dict(x.split("=") for x in u.split("?")[1].split("&"))
        n = NOTES.get((q["type"], int(q["tmdb"])))
        e = {"aime_pas": 1, "aime": 4, "adore": 5}.get(n, 0)
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"note": {"etoiles": e, "niveau": n, "libelle": n} if e else None,
                             "statut": {"code": "streaming", "texte": "En streaming (AllDebrid)", "detail": "Lu à la demande depuis AllDebrid."}}))
    if "/w/vus/notes" in u:
        it = [{"type": "tv", "tmdb": SERIE[0], "titre": SERIE[1], "annee": 2025, "poster": "", "etoiles": 1, "niveau": "aime_pas", "libelle": "Je n'aime pas", "quand": time.time(), "jour": "22/12"},
              {"type": "tv", "tmdb": 54155, "titre": "Hanna", "annee": 2019, "poster": "", "etoiles": 5, "niveau": "adore", "libelle": "J'adore", "quand": time.time() - 60, "jour": "22/12"},
              {"type": "tv", "tmdb": 253372, "titre": "L'Institut", "annee": 2025, "poster": "", "etoiles": 4, "niveau": "aime", "libelle": "J'aime", "quand": time.time() - 90, "jour": "22/12"},
              {"type": "tv", "tmdb": 1429, "titre": "L'Attaque des Titans", "annee": 2013, "poster": "", "etoiles": 5, "niveau": "adore", "libelle": "J'adore", "quand": time.time() - 9000, "jour": "22/12"},
              {"type": "movie", "tmdb": FILM[0], "titre": FILM[1], "annee": 2021, "poster": "", "etoiles": 4, "niveau": "aime", "libelle": "J'aime", "quand": time.time() - 99000, "jour": "21/12"}]
        for x in it:
            n = NOTES.get((x["type"], x["tmdb"]))
            if n:
                x["niveau"] = "" if n == "aucune" else n
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "items": it}))
    if "/w/vus/masques" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "items": [], "suggestions": [{"ou": "suggestions", "type": "movie", "tmdb": 27205, "titre": "Inception", "quand": 0}]}))
    if "/w/reprendre" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": [
            {"type": "tv", "tmdb": SERIE[0], "titre": SERIE[1], "pct": 35, "sous": "S01E04 · reste 31 min", "quand": "2026-12-21 22:10:00", "poster": ""},
            {"type": "movie", "tmdb": FILM[0], "titre": FILM[1], "annee": 2021, "pct": 42, "sous": "reste 1 h 28", "quand": "2026-12-20 21:00:00", "poster": ""}], "kodi": True}))
    RAPPORT["requetes_box"].append(u.split("8480")[-1][:80])
    return route.fulfill(status=200, content_type="application/json", body="{}")


def filet(route):
    if route.request.method not in ("GET", "HEAD"):
        RAPPORT.setdefault("filet", []).append(route.request.url.split("8480")[-1][:80])
        return faux(route)
    return route.fallback()


def page_injectee(route):
    rep = route.fetch()
    h = rep.text()
    if "/vus.js" not in h:
        h = h.replace('<script src="/notes.js', '<script src="/notes-local.js').replace("</body>", '<script src="/vus.js?v=essai"></script></body>')
    route.fulfill(response=rep, body=h)


def fichier(nom):
    def f(route):
        chemin = os.environ.get("VUS_NOTES_JS") if nom == "notes.js" and os.environ.get("VUS_NOTES_JS") else os.path.join(APP, nom)
        route.fulfill(status=200, content_type="text/javascript", body=open(chemin, encoding="utf-8").read())
    return f


def ctx_de(nav):
    w, h = {390: (390, 844), 360: (360, 780)}[ARGS.largeur]
    # service_workers="block" : sinon (WebKit) les requêtes passent par le service worker de la page et échappent à l'interception (essai du 22/12 17:58 :
    # trois notes réelles écrites puis remises à la main)
    c = nav.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, user_agent=UA, is_mobile=True, has_touch=True, locale="fr-FR",
                        service_workers="block")
    c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil');localStorage.setItem('profil','parent')}catch(e){}")
    c.route("**/*", filet)        # filet : toute écriture non prévue est simulée (jamais envoyée à la page réelle)
    for m in ("**/w/tv**", "**/w/reprendre**", "**/w/nouveautes**", "**/w/quota**", "**/a/tv/**", "**/w/vus/**", "**/w/a-noter**", "**/w/note?**", "**/w/noter", "**/w/action", "**/w/garder-local**", "**/w/profil"):
        c.route(m, faux)
    if ARGS.injecter:
        c.route(re.compile(r"^http://127\.0\.0\.1:8480/(\?.*)?(#.*)?$"), page_injectee)
        c.route("**/vus.js**", fichier("vus.js"))
        c.route("**/notes-local.js**", fichier("notes.js"))
    return c


def shot(pg, nom):
    p = "%s/%s%s.png" % (ARGS.dossier, PRE, nom)
    pg.screenshot(path=p)
    d = pg.evaluate("(()=>{const e=document.scrollingElement;return e.scrollWidth>e.clientWidth+1?'défilement horizontal':''})()")
    print("ok", nom, d)


def parcours(nav):
    c = ctx_de(nav)
    pg = c.new_page()
    pg.on("pageerror", lambda e: RAPPORT["erreurs_js"].append(str(e)[:200]))
    pg.goto(URL, wait_until="domcontentloaded")
    pg.wait_for_selector("#l-anoter .nt-tuile", timeout=30000)
    pg.wait_for_timeout(1500)
    pg.locator("#s-anoter").scroll_into_view_if_needed()
    shot(pg, "01-a-noter")
    pg.locator('#l-anoter .nt-tuile button[data-n="aime_pas"]').first.click()
    pg.wait_for_timeout(450)
    shot(pg, "02-apres-je-naime-pas")
    pg.wait_for_timeout(1200)
    shot(pg, "03-tuile-disparue")
    if pg.locator("#onglet-plus").is_visible():
        pg.locator("#onglet-plus").click(); pg.wait_for_timeout(400)
        shot(pg, "04-menu-plus")
        pg.keyboard.press("Escape")
    # la fiche de la série (ouverte par le lien direct, comme une recherche)
    pg.goto(URL + "#fiche/tv/%d" % SERIE[0], wait_until="domcontentloaded")
    pg.wait_for_selector("#f-titre", timeout=30000); pg.wait_for_timeout(3500)
    shot(pg, "05-fiche-haut")
    if pg.locator("#nt-bloc").count():
        pg.locator("#nt-bloc").scroll_into_view_if_needed(); pg.wait_for_timeout(400)
        shot(pg, "06-fiche-ta-note")
    if ARGS.mode == "repro":
        return c
    # --- après : ligne d'état, menu du titre, notes depuis la fiche
    pg.locator("#vu-ligne").scroll_into_view_if_needed(); pg.wait_for_timeout(300)
    shot(pg, "07-fiche-ligne-etat")
    pg.locator("#vu-ligne").click(); pg.wait_for_timeout(500)
    shot(pg, "08-menu-titre")
    pg.locator('.vu-feuille [data-vn="aime"]').click(); pg.wait_for_timeout(700)
    shot(pg, "09-note-changee-annuler")
    pg.locator(".vu-toast button").click(); pg.wait_for_timeout(900)
    shot(pg, "10-annule")
    # épisodes
    if pg.locator("#f-options .ep[data-ep]").count():
        pg.locator("#f-options .vu-saison").scroll_into_view_if_needed(); pg.wait_for_timeout(500)
        shot(pg, "11-episodes-indicateurs")
        pg.locator("#f-options .ep[data-ep] .vu-ind").nth(4).click(); pg.wait_for_timeout(500)
        shot(pg, "12-menu-episode")
        pg.locator(".vu-feuille .vf-l > button").first.click(); pg.wait_for_timeout(1800)
        shot(pg, "13-en-attente")
        pg.locator("#f-options .vu-saison button").click(); pg.wait_for_timeout(500)
        shot(pg, "14-menu-saison")
        b = pg.locator(".vu-feuille .vf-l > button", has_text="tout marquer vu").first
        b.click(); pg.wait_for_timeout(400)
        shot(pg, "15-confirmation-saison")
        pg.locator(".vu-feuille [data-retour]").click(); pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
    # film
    pg.goto(URL + "#fiche/movie/%d" % FILM[0], wait_until="domcontentloaded")
    pg.wait_for_selector("#f-titre", timeout=30000); pg.wait_for_timeout(3000)
    shot(pg, "16-film-ligne-etat")
    pg.locator("#vu-ligne").click(); pg.wait_for_timeout(500)
    shot(pg, "17-film-menu")
    pg.keyboard.press("Escape"); pg.wait_for_timeout(200)
    pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d=>d.close())")
    # Mes notes
    pg.goto(URL + "#mes-notes", wait_until="domcontentloaded"); pg.wait_for_timeout(2500)
    shot(pg, "18-mes-notes")
    pg.locator('#mes-notes [data-mnf="aime_pas"]').click(); pg.wait_for_timeout(300)
    shot(pg, "19-mes-notes-filtre")
    pg.locator('#mes-notes .mn-ligne [data-vn="aime"]').first.click(); pg.wait_for_timeout(600)
    shot(pg, "20-mes-notes-change-annuler")
    pg.locator('#mes-notes [data-mn="fermer"]').click(); pg.wait_for_timeout(300)
    if pg.locator("#onglet-plus").is_visible():
        pg.locator("#onglet-plus").click(); pg.wait_for_timeout(400)
        shot(pg, "21-menu-plus-mes-notes")
        pg.keyboard.press("Escape")
    # Reprendre : appui long sur une tuile
    pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d=>d.close())")
    if pg.locator("#l-reprendre .tuile").count():
        t = pg.locator("#l-reprendre .tuile .vis").first
        t.scroll_into_view_if_needed(); pg.wait_for_timeout(300)
        b = t.bounding_box()
        t.dispatch_event("pointerdown", {"clientX": b["x"] + 20, "clientY": b["y"] + 20, "button": 0, "pointerType": "touch"})
        pg.wait_for_timeout(800)
        t.dispatch_event("pointerup", {"clientX": b["x"] + 20, "clientY": b["y"] + 20, "pointerType": "touch"})
        pg.wait_for_timeout(300)
        shot(pg, "22-reprendre-appui-long")
        pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d=>d.close())")
    # profil Enfants : ni état vu ni actions vu
    pg.locator('.profils button[data-p="enfants"]').click(); pg.wait_for_timeout(800)
    RAPPORT["profil_apres_clic"] = pg.evaluate("profil")
    pg.goto(URL + "#fiche/movie/8587", wait_until="domcontentloaded")      # Le Roi Lion : titre familial
    pg.wait_for_selector("#f-titre", timeout=30000); pg.wait_for_timeout(3000)
    RAPPORT["enfants_indicateurs_vu"] = pg.locator(".vu-ind, .vu-saison").count()
    RAPPORT["enfants_appels_etat"] = sum(1 for x in RAPPORT.get("etat_vu_lu", []) if "profil=enfants" in x)
    shot(pg, "23-enfants-fiche")
    pg.locator("#vu-ligne").click(); pg.wait_for_timeout(400)
    RAPPORT["enfants_menu"] = pg.locator(".vu-feuille .vf-l").inner_text()[:300]
    shot(pg, "24-enfants-menu")
    return c


with sync_playwright() as p:
    for moteur in (("chromium", "webkit") if ARGS.moteur == "les-deux" else (ARGS.moteur,)):
        PRE = ARGS.prefixe + (moteur + "-" if ARGS.moteur == "les-deux" else "")
        nav = getattr(p, moteur).launch()
        try:
            parcours(nav).close()
        finally:
            nav.close()
RAPPORT["actions_vu_simulees"] = FILE
json.dump(RAPPORT, open("%s/%srapport.json" % (ARGS.dossier, ARGS.prefixe), "w"), ensure_ascii=False, indent=1)
print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in RAPPORT.items()}, ensure_ascii=False))
print("erreurs JS :", RAPPORT["erreurs_js"])
