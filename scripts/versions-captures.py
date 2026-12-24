# -*- coding: utf-8 -*-
"""Essais navigateur et captures de « Choisir la version » (pwa-versions-20261222) sur la page 8480, téléphone 390 px (Chromium, agent iPhone)
et WebKit (moteur de Safari, pas l'iOS réel).
Sécurité (même mécanisme que scripts/pwa-bugs-parcours.py) : service worker BLOQUÉ ; /w/versions servi depuis un relevé réel enregistré
(--donnees, sortie de l'essai de lecture réelle : aucune nouvelle recherche chez les indexeurs) ; tous les POST simulés (rien n'est pris, lu, gardé) ;
routes de la box simulées, AUCUNE requête vers Kodi (contrôlé). Si la page servie n'a pas encore la balise versions.js, elle est ajoutée à la volée
(on peut donc essayer avant la pose).
usage : outils/venv-playwright/bin/python scripts/versions-captures.py <dossier> --donnees <r.json> [--base http://127.0.0.1:8480] [--moteur chromium|webkit|les-deux]"""
import argparse, json, os, re, urllib.parse
from playwright.sync_api import sync_playwright

A = argparse.ArgumentParser()
A.add_argument("dossier")
A.add_argument("--donnees", required=True)
A.add_argument("--base", default="http://127.0.0.1:8480")
A.add_argument("--moteur", choices=("chromium", "webkit", "les-deux"), default="les-deux")
ARGS = A.parse_args()
B = ARGS.base.rstrip("/")
OUT = ARGS.dossier
os.makedirs(OUT, exist_ok=True)
DONNEES = json.load(open(ARGS.donnees))
UA_IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
BOX = "10.0.0.20"
JS = open("/srv/media-stack/config/demandes/app/versions.js", encoding="utf-8").read()
RES = {"ok": 0, "ko": [], "posts": [], "box": [], "js": []}


def verif(q, c, d=""):
    if c:
        RES["ok"] += 1
        print("  ok  " + q, flush=True)
    else:
        RES["ko"].append(q + " : " + str(d)[:200])
        print("  ECHEC " + q + " : " + str(d)[:200], flush=True)


def cle_de(qs):
    t = qs.get("type", [""])[0]
    k = "%s:%s:%s:%s" % (t, qs.get("tmdb", ["0"])[0], qs.get("s", ["0"])[0], qs.get("e", ["0"])[0])
    return k


def aiguilleur(etat):
    def h(r):
        rq = r.request
        u = urllib.parse.urlsplit(rq.url)
        p = u.path
        if p == "/" and rq.method == "GET" and rq.resource_type == "document":
            rep = r.fetch()
            html = rep.text()
            if "/versions.js" not in html:
                html = html.replace("</body>", "<script>%s</script></body>" % JS.replace("</script", "<\\/script"), 1)
            return r.fulfill(response=rep, body=html, headers=dict(rep.headers, **{"content-type": "text/html; charset=utf-8"}))
        if p == "/w/versions":
            k = cle_de(urllib.parse.parse_qs(u.query))
            d = DONNEES.get(k)
            if d is None:
                d = {"ok": True, "etat": "recherche", "cle": "x", "versions": [], "nb": 0, "nb_cache": 0}
            elif etat.get("recherche_d_abord") and not etat.get(k):
                etat[k] = 1
                d = dict(d, etat="recherche", versions=[v for v in d["versions"] if v.get("actuelle")])
            return r.fulfill(status=200, content_type="application/json", body=json.dumps(d))
        if rq.method == "POST" and p.startswith("/w/versions/"):
            c = json.loads(rq.post_data or "{}")
            RES["posts"].append((p, c))
            a = p.rsplit("/", 1)[1]
            if a == "regarder":
                b = {"ok": True, "lien": "/w/flux/essai", "valable_min": 40, "message": "Lancé sur la TV (simulé)"}
            elif a == "prendre" and not c.get("confirme_disque") and etat.get("disque"):
                b = {"ok": False, "confirmer_disque": True, "message": "La version actuelle est un fichier réel sur le disque : elle partira à la corbeille (60 jours) quand la nouvelle sera arrivée et vérifiée. Continuer ?"}
            elif a == "verifier":
                b = {"ok": True, "cache": "oui", "message": "Elle est prête (simulé)."}
            else:
                b = {"ok": True, "message": "Simulé (essai versions)."}
            return r.fulfill(status=200, content_type="application/json", body=json.dumps(b))
        if rq.method == "POST" and p not in ("/w/profil",):
            RES["posts"].append((p, None))
            return r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "message": "Simulé."}))
        if p.startswith(("/w/tv", "/w/reprendre", "/a/tv/", "/w/nouveautes", "/w/quota", "/w/ma-liste", "/w/vus/")):
            return r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "items": [], "kodi": False, "joignable": True, "lecture": None}))
        return r.continue_()
    return h


def capture(pg, nom, plein=False):
    pg.wait_for_timeout(400)
    pg.screenshot(path=os.path.join(OUT, nom), full_page=plein)


def parcours(nav, moteur):
    print("== " + moteur)
    kw = dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, user_agent=UA_IOS, has_touch=True, locale="fr-FR")
    if moteur == "chromium":
        kw["is_mobile"] = True
    c = nav.new_context(service_workers="block", **kw)
    c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil');localStorage.setItem('profil','parent')}catch(e){}")
    etat = {"recherche_d_abord": True}
    c.route("**/*", aiguilleur(etat))
    c.on("request", lambda rq: RES["box"].append(rq.url) if BOX in rq.url else None)
    pg = c.new_page()
    pg.on("pageerror", lambda e: RES["js"].append(moteur + " : " + str(e)[:200]))
    pg.on("dialog", lambda d: d.accept())
    p = moteur[:2] + "-"
    # ---- film : entrée dans « Version et pistes »
    pg.goto(B + "/#fiche/movie/693134", wait_until="domcontentloaded")
    pg.wait_for_selector("#fiche[open] #f-titre", timeout=40000)
    pg.wait_for_timeout(2500)
    rep = pg.locator("details.d-repli", has_text="Version et pistes").first
    verif(moteur + " : rubrique « Version et pistes » présente", rep.count() == 1)
    if rep.count():
        rep.locator("summary").click()
        pg.wait_for_timeout(300)
    e = pg.locator('[data-vx-ouvrir="film"]')
    verif(moteur + " : entrée « Choisir la version » dans la fiche", e.count() == 1, e.count())
    e.first.scroll_into_view_if_needed()
    capture(pg, p + "01-fiche-entree.png")
    e.first.click()
    pg.wait_for_selector("#d-vx[open]", timeout=8000)
    capture(pg, p + "02-recherche-en-cours.png")
    verif(moteur + " : « recherche en cours » affichée tout de suite", "Recherche" in pg.locator("#d-vx .vx-etat").first.inner_text())
    pg.wait_for_selector("#d-vx .vx-l >> nth=3", timeout=12000)
    n = pg.locator("#d-vx .vx-l").count()
    verif(moteur + " : liste complète (67 versions)", n == 67, n)
    capture(pg, p + "03-liste-recommandee.png")
    t1 = pg.locator("#d-vx .vx-l").nth(1).inner_text()
    verif(moteur + " : première « autre version » = la recommandée ou une prête", "Prête" in t1 or "Recommandée" in t1, t1)
    pg.click('#d-vx [data-vx-tri="taille"]')
    tailles = pg.locator("#d-vx .d-liste:nth-of-type(2) .vx-go").all_inner_texts() if False else pg.locator("#d-vx .vx-go").all_inner_texts()
    capture(pg, p + "04-tri-plus-grosse.png")
    def go(t):
        m = re.match(r"([\d,]+) (Go|Mo)", t)
        return float(m.group(1).replace(",", ".")) * (1 if m.group(2) == "Go" else 0.001) if m else 0
    autres = tailles[1:]
    verif(moteur + " : tri « Plus grosse » décroissant", all(go(a) >= go(b) for a, b in zip(autres, autres[1:])), autres[:5])
    pg.click('#d-vx [data-vx-f="dv"]')
    pg.click('#d-vx [data-vx-f="vf"]')
    n2 = pg.locator("#d-vx .vx-l").count()
    verif(moteur + " : filtres Dolby Vision + VF réduisent la liste", 0 < n2 < n, n2)
    capture(pg, p + "05-filtres-dv-vf.png")
    pg.click('#d-vx [data-vx-f="dv"]')
    pg.click('#d-vx [data-vx-f="vf"]')
    pg.click('#d-vx [data-vx-tri="recommandee"]')
    # ---- détail d'une version prête, actions simulées
    pg.locator("#d-vx .vx-l", has_text="Prête").first.click()
    pg.wait_for_selector("#d-vx-detail[open]", timeout=5000)
    capture(pg, p + "06-detail-prete.png")
    pg.locator("#d-vx-detail .d-feuille-c").evaluate("e=>e.scrollTop=e.scrollHeight")
    capture(pg, p + "07-detail-prete-bas.png")
    pg.locator("#d-vx-detail .d-feuille-c").evaluate("e=>e.scrollTop=0")
    pg.click('#d-vx-detail [data-vx-a="tel"]')
    pg.wait_for_timeout(800)
    verif(moteur + " : « Regarder sur ce téléphone » : liens VLC / Infuse", pg.locator('#d-vx-detail a[href^="vlc-x-callback"]').count() == 1)
    capture(pg, p + "08-regarder-telephone.png")
    pg.click('#d-vx-detail [data-vx-a="tv"]')
    pg.wait_for_timeout(600)
    etat["disque"] = True
    pg.click('#d-vx-detail [data-vx-a="prendre"]')
    pg.wait_for_timeout(1200)
    pr = [x for x in RES["posts"] if x[0].endswith("/prendre")]
    verif(moteur + " : « Prendre » : confirmation disque puis envoi confirmé", len(pr) >= 2 and pr[-1][1].get("confirme_disque") is True and pr[-1][1].get("garder") is True, pr[-2:])
    # ---- version pas prête
    pg.wait_for_timeout(400)
    if pg.locator("#d-vx-detail[open]").count():
        pg.keyboard.press("Escape")
    pg.wait_for_selector("#d-vx[open]", timeout=5000)
    np_ = pg.locator("#d-vx .vx-l", has_text="À vérifier").first
    if np_.count():
        np_.click()
        pg.wait_for_selector("#d-vx-detail[open]", timeout=5000)
        capture(pg, p + "09-detail-a-verifier.png")
        pg.click('#d-vx-detail [data-vx-a="verifier"]')
        pg.wait_for_timeout(800)
        verif(moteur + " : « Vérifier » : la version passe « Prête »", pg.locator('#d-vx-detail [data-vx-a="tel"]').count() == 1)
        pg.keyboard.press("Escape")
    # ---- garder mon choix
    pg.wait_for_selector("#d-vx[open]", timeout=5000)
    g = pg.locator("#d-vx [data-vx-garder]")
    g.scroll_into_view_if_needed()
    g.check()
    pg.wait_for_timeout(600)
    verif(moteur + " : « Garder mon choix » envoyé", any(x[0].endswith("/garder") and x[1].get("garder") is True for x in RES["posts"]))
    capture(pg, p + "10-garder-mon-choix.png")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)
    pg.keyboard.press("Escape")
    # ---- Tears of Steel (versions « à vérifier », fichier actuel)
    pg.goto(B + "/#fiche/movie/133701", wait_until="domcontentloaded")
    pg.wait_for_selector("#fiche[open] #f-titre", timeout=40000)
    pg.wait_for_timeout(2500)
    pg.evaluate("()=>window.versionsOuvrir({type:'movie',tmdb:133701,titre:'Tears of Steel'})")
    pg.wait_for_selector("#d-vx .vx-l >> nth=1", timeout=12000)
    capture(pg, p + "11-tears-of-steel.png")
    pg.keyboard.press("Escape")
    # ---- épisode d'une série : entrée dans le détail de l'épisode
    pg.goto(B + "/#fiche/tv/63639", wait_until="domcontentloaded")
    pg.wait_for_selector("#fiche[open] #f-titre", timeout=40000)
    pg.wait_for_selector("#f-options .ep", timeout=40000)
    s1 = pg.locator('#f-options .saisons [data-saison="1"]')
    if s1.count() and s1.first.get_attribute("aria-pressed") != "true":
        s1.first.click()
        pg.wait_for_timeout(2500)
    pg.wait_for_timeout(1500)
    verif(moteur + " : entrée « saison » sous les pastilles", pg.locator('[data-vx-ouvrir="saison"]').count() == 1)
    b = pg.locator('#f-options [data-detail="1"]').first
    if b.count():
        b.click()
        pg.wait_for_timeout(400)
    ee = pg.locator('#det-1 [data-vx-ouvrir="episode"]')
    verif(moteur + " : entrée « épisode » dans le détail de l'épisode 1", ee.count() == 1)
    if ee.count():
        ee.scroll_into_view_if_needed()
        capture(pg, p + "12-episode-entree.png")
        ee.click()
        pg.wait_for_selector("#d-vx .vx-l >> nth=1", timeout=12000)
        capture(pg, p + "13-episode-liste.png")
    pg.keyboard.press("Escape")
    # ---- profil Enfants : aucune entrée
    c2 = nav.new_context(service_workers="block", **kw)
    c2.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('profil','enfants')}catch(e){}")
    c2.route("**/*", aiguilleur({}))
    c2.on("request", lambda rq: RES["box"].append(rq.url) if BOX in rq.url else None)
    pe = c2.new_page()
    pe.goto(B + "/?profil=enfants#fiche/movie/438631", wait_until="domcontentloaded")
    pe.wait_for_timeout(5000)
    verif(moteur + " : profil Enfants : pas d'entrée « Choisir la version »", pe.locator("[data-vx-ouvrir]").count() == 0)
    c2.close()
    c.close()


with sync_playwright() as pw:
    for m in (("chromium", "webkit") if ARGS.moteur == "les-deux" else (ARGS.moteur,)):
        nav = getattr(pw, m).launch()
        try:
            parcours(nav, m)
        except Exception as ex:
            RES["ko"].append("%s : exception %s" % (m, str(ex)[:300]))
            print("  ECHEC exception " + str(ex)[:300])
        nav.close()
verif("aucune requête vers la box", not RES["box"], RES["box"][:3])
verif("aucune erreur JavaScript", not RES["js"], RES["js"][:3])
json.dump({k: v for k, v in RES.items()}, open(os.path.join(OUT, "rapport.json"), "w"), ensure_ascii=False, indent=1, default=str)
print("%d ok, %d échecs ; captures et rapport : %s" % (RES["ok"], len(RES["ko"]), OUT))
