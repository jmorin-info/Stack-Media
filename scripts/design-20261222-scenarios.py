#!/usr/bin/env python3
"""design-20261222-scenarios.py : dix tâches courantes jouées sur la vraie page « Mes demandes » (iPhone 390 px, Chromium et WebKit),
en comptant les touchers. Service worker bloqué ; TOUTES les écritures simulées (POST, TV, état vu, Ma liste) ; arrêt si la simulation
n'est pas active ; aucune requête vers la box tolérée. Seul /w/profil passe (cookie de profil de ce navigateur d'essai, comme pwa-bugs-parcours).
Un lien de téléchargement de fichier n'est jamais suivi (le toucher est compté, sa présence vérifiée).
Usage : outils/venv-playwright/bin/python scripts/design-20261222-scenarios.py <dossier> [--moteur les-deux]"""
import argparse, json, os
from playwright.sync_api import sync_playwright

A = argparse.ArgumentParser(); A.add_argument("dossier"); A.add_argument("--moteur", default="les-deux"); A.add_argument("--largeur", type=int, default=390); ARGS = A.parse_args()   # D9 : --largeur 1440 = PC (souris)
URL = "http://127.0.0.1:8480/"
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
os.makedirs(ARGS.dossier, exist_ok=True)
SIM, BOX, R = [], [], {}


def etat_vu(u):
    q = dict(x.split("=", 1) for x in u.split("?", 1)[1].split("&") if "=" in x)
    if q.get("type") == "movie":
        return {"ok": True, "type": "movie", "kodi": True, "connu": True, "attente": [], "terminees": [], "menage": "", "film": {"etat": "nonvu", "pct": 0}}
    sa = {str(s): {"vus": 0, "total": 10, "episodes": {str(e): {"etat": "nonvu", "pct": 0} for e in range(1, 21)}} for s in range(0, 9)}
    return {"ok": True, "type": "tv", "kodi": True, "connu": True, "attente": [], "terminees": [], "menage": "Rien n'est supprimé (simulé).",
            "saisons": sa, "serie": {"vus": 0, "total": 62, "prochain": {"s": 1, "e": 1, "pct": 0, "entame": False}}}


def faux(route):
    rq = route.request; u, m = rq.url, rq.method
    if "/w/vus/etat" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps(etat_vu(u)))
    if "/w/ma-liste" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": []}))
    if "/w/reprendre" in u:
        SIM.append("GET /w/reprendre"); return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": [], "kodi": False}))
    if "/w/tv/etat" in u or "/w/tv/riche" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "joignable": True, "lecture": None}))
    if m == "POST" and "/w/profil" not in u:
        SIM.append("POST " + u.split("?")[0].replace(URL, "/"))
        if "/w/vus/marquer" in u:
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "id": 1, "attente": True, "message": "Simulé"}))
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "message": "Simulé (scénario design-20261222).", "note": {"etoiles": 4}}))
    if any(k in u for k in ("/w/tv", "/a/tv/", "/w/nouveautes", "/w/quota", "/w/assistant")):
        return route.fulfill(status=200, content_type="application/json", body="{}")
    return route.continue_()


def jouer(nav, mo):
    if ARGS.largeur >= 900:
        c = nav.new_context(service_workers="block", viewport={"width": ARGS.largeur, "height": 900}, locale="fr-FR")
    else:
        c = nav.new_context(service_workers="block", viewport={"width": 390, "height": 844}, device_scale_factor=2, user_agent=UA, is_mobile=True, has_touch=True, locale="fr-FR")
    c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil')}catch(e){}")
    c.on("request", lambda rq: BOX.append(rq.url) if "10.0.0.20" in rq.url else None)
    c.route("**/w/**", faux); c.route("**/a/**", faux); c.route("**/api/**", faux)
    pg = c.new_page(); err = []; pg.on("pageerror", lambda e: err.append(str(e)[:160]))
    DLG = [0]
    def dialogue(d):
        DLG[0] += 1; d.accept()
    pg.on("dialog", dialogue)
    res = R.setdefault(mo, {})

    def accueil():
        pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_selector("#l-pourtoi .tuile", timeout=40000); pg.wait_for_timeout(1500)
        if not any("reprendre" in x for x in SIM) or pg.evaluate("()=>!!(navigator.serviceWorker&&navigator.serviceWorker.controller)"):
            raise SystemExit("ARRÊT : simulation inactive")
        pg.evaluate("()=>{document.querySelectorAll('dialog[open]').forEach(d=>d.close())}")

    def scen(nom, fn):
        accueil(); n0 = len(SIM); t = {"n": 0}; d0 = DLG[0]

        def tap(sel, compter=True):
            el = pg.locator(sel).first; el.wait_for(state="visible", timeout=30000); el.scroll_into_view_if_needed(); el.click(); pg.wait_for_timeout(700)
            if compter: t["n"] += 1
        try:
            ok = fn(tap, t); t["n"] += DLG[0] - d0   # chaque confirmation du navigateur compte pour un toucher
            res[nom] = {"touchers": t["n"], "ok": bool(ok), "ecritures_simulees": SIM[n0:]}
        except Exception as e:
            res[nom] = {"touchers": t["n"], "ok": False, "erreur": str(e)[:200]}
        pg.screenshot(path=f"{ARGS.dossier}/{mo}-{nom}.png"); print(mo, nom, res[nom])

    def chercher(tap, q):
        tap("#d-loupe"); pg.fill("#q", q); pg.wait_for_timeout(3500); tap("#l-recherche .tuile .vis"); pg.wait_for_selector("#f-options", timeout=40000); pg.wait_for_timeout(2500)

    def s1(tap, t):
        chercher(tap, "pulp fiction")
        tap('#f-options [data-o="telecharger"], #f-corps .fiche-act [data-a="demander"], #f-options [data-o="prevenir"]')
        return any("/w/action" in x for x in SIM)
    scen("1-demander-un-film", s1)

    def s2(tap, t):
        chercher(tap, "nocturne"); pg.wait_for_selector(".ep", timeout=40000); pg.wait_for_timeout(1500)
        tap(".ep .tvb >> visible=true"); return any("/w/tv" in x for x in SIM)
    scen("2-reprendre-serie-sur-la-tv", s2)

    def s3(tap, t):
        chercher(tap, "breaking bad"); pg.wait_for_selector(".ep[data-eid]", timeout=40000); pg.wait_for_timeout(1500)
        tap('[data-tel-ep="1"]'); pg.wait_for_selector("#tel-ep1 .tete", timeout=40000); pg.wait_for_timeout(800)
        b = pg.locator('#tel-ep1 .tete [data-t="convertir"]')
        if b.count() and b.first.is_visible(): tap('#tel-ep1 .tete [data-t="convertir"]'); return True
        t["n"] += 1; return pg.locator("#tel-ep1 .tete a").count() > 0   # lien de fichier : compté, jamais suivi
    scen("3-telecharger-un-episode", s3)

    def s4(tap, t):
        chercher(tap, "breaking bad"); pg.wait_for_selector(".tel-saison [data-ts]", timeout=40000)
        tap(".tel-saison [data-ts]"); return any("/w/mobile/saison" in x for x in SIM)
    scen("4-telecharger-une-saison", s4)

    def s5(tap, t):
        chercher(tap, "dune"); tap("#vu-ligne"); tap('dialog.vu-feuille[open] [data-vn="aime"]'); return any("/w/noter" in x for x in SIM)
    scen("5-corriger-une-note", s5)

    def s6(tap, t):
        chercher(tap, "breaking bad"); pg.wait_for_selector('.vu-saison [data-vu="saison"]', timeout=40000)
        tap('.vu-saison [data-vu="saison"]'); tap('dialog.vu-feuille[open] button:has-text("tout marquer vu")'); tap("dialog.vu-feuille[open] [data-ok]")
        return any("/w/vus/marquer" in x for x in SIM)
    scen("6-marquer-une-saison-vue", s6)

    def s7(tap, t):
        tap("#onglet-plus"); tap('#menu-plus a:has-text("Mes notes")'); return pg.evaluate("()=>!!document.querySelector('dialog[open]')")
    scen("7-retrouver-mes-notes", s7)

    def s8(tap, t):
        if not pg.locator("#l-encours .carte.d-dem").count():
            # aucune demande en cours ce soir : une demande « Pas encore trouvé » d'essai est ajoutée à la page (rien n'est écrit sur la station)
            R.setdefault("notes", []).append("8 : demande d'essai injectée dans la page (aucune demande réelle en cours)")
            pg.evaluate("""()=>{const o={id:999999,type:"movie",genre:"movie",tmdb:0,titre:"Demande d'essai",annee:2024,code:"introuvable",texte:"Pas encore trouvé",
              etapes:["Demandé","Recherche","Téléchargement","Import","Disponible"],etape:1,section:"encours",a_venir:false,repli:false};
              const L=document.querySelector("#l-encours");if(!L)return;L.insertAdjacentHTML("afterbegin",window.carteEnCours(o));const S=L.closest("section");if(S)S.classList.remove("masque");}""")
            pg.wait_for_timeout(300)
        tap("#l-encours .carte.d-dem"); return pg.locator("#d-demande[open] .sous").count() > 0
    scen("8-pourquoi-une-demande-n-arrive-pas", s8)

    def s9(tap, t):
        tap("#tv-pastille"); pg.wait_for_timeout(1200)
        t["n"] += 1   # choix de la piste (rubrique « Langue », visible seulement pendant une lecture : compté, non joué)
        return pg.evaluate("()=>!!document.querySelector('#rc[open],#tv[open]')")
    scen("9-langue-audio-pendant-la-lecture", s9)

    def s10(tap, t):
        tap("#d-avatar"); tap(".profils button[data-p=enfants]"); pg.wait_for_timeout(1500)
        ok = pg.evaluate("()=>document.body.classList.contains('enfants')")
        tap("#d-avatar", False); tap(".profils button[data-p=parent]", False); pg.wait_for_timeout(1200)
        return ok and not pg.evaluate("()=>document.body.classList.contains('enfants')")
    scen("10-profil-enfants", s10)
    res["erreurs_js"] = err; c.close()


with sync_playwright() as p:
    for mo in (("chromium", "webkit") if ARGS.moteur == "les-deux" else (ARGS.moteur,)):
        nav = p.webkit.launch() if mo == "webkit" else p.chromium.launch(args=["--no-sandbox"])
        jouer(nav, mo); nav.close()
R["requetes_box"] = sorted(set(BOX))
json.dump(R, open(f"{ARGS.dossier}/scenarios.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("requêtes vers la box :", R["requetes_box"] or "aucune")
