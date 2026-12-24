#!/usr/bin/env python3
"""design-20261222-rapide.py : contrôle rapide d'un lot de design de la page « Mes demandes » (Chromium et WebKit).
Service worker bloqué, toutes les écritures simulées (même mécanisme que pwa-bugs-parcours.py), arrêt si la simulation n'est pas active,
aucune requête vers la box (10.0.0.20) tolérée. Mesure sur la vraie page : contrastes du texte visible (4,5:1), zones d'appui (44 px),
défilement horizontal, erreurs JavaScript ; captures des écrans demandés.
Usage : outils/venv-playwright/bin/python scripts/design-20261222-rapide.py <dossier> <prefixe> [--moteur les-deux] [--largeurs 390,1366] [--ecrans accueil,fiche,...]
"""
import argparse, json, os
from playwright.sync_api import sync_playwright

A = argparse.ArgumentParser()
A.add_argument("dossier"); A.add_argument("prefixe")
A.add_argument("--moteur", choices=("chromium", "webkit", "les-deux"), default="les-deux")
A.add_argument("--largeurs", default="390,360,1366")
A.add_argument("--ecrans", default="accueil,recherche,plus,profil,fiche,serie,telecommande,vues,aide,reglages,retour")
A.add_argument("--url", default="http://127.0.0.1:8480/")
A.add_argument("--theme", choices=("sombre", "clair", "auto"), default="sombre")   # D8
ARGS = A.parse_args()
OUT, PRE, URL = ARGS.dossier, ARGS.prefixe, ARGS.url
ECR = set(ARGS.ecrans.split(","))
HAUT = {390: 844, 360: 780, 820: 1180, 1180: 820, 1366: 900, 1440: 900}   # D9 : iPad portrait et paysage, PC
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
os.makedirs(OUT, exist_ok=True)
R = {"requetes_box": [], "simulees": 0, "ecrans": {}}
SIM = []

# Mesures dans la page : texte visible sous 4,5:1 (fond calculé en remontant les ancêtres opaques), cibles sous 44 px, débordement horizontal.
MESURE = r"""()=>{
 const lum=c=>{const srgb=/^color\(srgb/.test(c);const m=c.replace(/^color\(srgb/,'').match(/[\d.]+/g);if(!m)return null;let [r,g,b,a]=m.map(Number);if(srgb){r*=255;g*=255;b*=255}   /* D8 : couleurs issues de color-mix() */
 const f=v=>{v/=255;return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4)};return {L:.2126*f(r)+.7152*f(g)+.0722*f(b),a:a===undefined?1:a}};
 const fond=el=>{for(let e=el;e;e=e.parentElement){const s=getComputedStyle(e);if(s.backgroundImage&&s.backgroundImage!=="none"&&!/gradient/.test(s.backgroundImage))return null;const c=lum(s.backgroundColor);if(c&&c.a>.9)return c.L;}return 0};
 const vis=el=>{const r=el.getBoundingClientRect();if(r.width<1||r.height<1||r.bottom<0||r.top>innerHeight)return false;const s=getComputedStyle(el);return s.visibility!=="hidden"&&s.opacity!=="0"};
 const bas=[],petits=[];
 document.querySelectorAll("body *").forEach(el=>{
   if(!vis(el))return;
   const t=[...el.childNodes].filter(n=>n.nodeType===3&&n.textContent.trim()).map(n=>n.textContent.trim()).join(" ");
   if(t&&!el.closest(".fiche-haut,.d-une-img,.vis,#d-une")){const s=getComputedStyle(el),c=lum(s.color),f=fond(el);
     if(c&&f!==null){const r=(Math.max(c.L,f)+.05)/(Math.min(c.L,f)+.05);if(r<4.5)bas.push({t:t.slice(0,40),r:+r.toFixed(2),cl:String(el.className).slice(0,40)})}}
   if(el.matches("button,a[href],select,input,summary,[role=button]")&&!el.closest("[hidden],.rc-liste,.sug,.d-une-txt")){
     const r=el.getBoundingClientRect();const ap=getComputedStyle(el,"::after");let w=r.width,h=r.height;
     if(ap&&ap.content!=="none"&&ap.position==="absolute"){const ia=x=>parseFloat(x)||0;w+=-(ia(ap.left)+ia(ap.right));h+=-(ia(ap.top)+ia(ap.bottom))}
     if((w<44||h<44)&&!el.matches(".tuile .vis,.d-aff,.rangee .tuile *"))petits.push({el:el.tagName+"."+String(el.className).slice(0,30)+"#"+el.id,t:(el.textContent||el.getAttribute("aria-label")||"").trim().slice(0,30),w:Math.round(w),h:Math.round(h)})}
 });
 return {contraste:bas.slice(0,25),n_contraste:bas.length,cibles:petits.slice(0,25),n_cibles:petits.length,debord:document.documentElement.scrollWidth>innerWidth+1}}"""


ETAT_VU_FILM = {"ok": True, "kodi": True, "connu": True, "attente": [], "terminees": [], "menage": "Rien n'est supprimé (simulé).",
                "film": {"etat": "nonvu", "pct": 0}}


def etat_vu_simule(u):
    """design-20261222 : /w/vus/etat lit la bibliothèque Kodi DE LA BOX côté serveur : toujours simulé pendant les essais (aucune requête vers la box)."""
    q = dict(x.split("=", 1) for x in u.split("?", 1)[1].split("&") if "=" in x)
    if q.get("type") == "movie":
        return dict(ETAT_VU_FILM, type="movie", tmdb=int(q.get("tmdb") or 0))
    sa = {str(s): {"vus": 2 if s == 1 else 0, "total": 10, "episodes": {str(e): ({"etat": "vu", "pct": 100, "vu_le": "20/12"} if s == 1 and e <= 2 else
          {"etat": "encours", "pct": 40, "reste_min": 25} if s == 1 and e == 3 else {"etat": "nonvu", "pct": 0}) for e in range(1, 21)}} for s in range(0, 9)}
    return {"ok": True, "type": "tv", "tmdb": int(q.get("tmdb") or 0), "kodi": True, "connu": True, "attente": [], "terminees": [], "menage": "Rien n'est supprimé (simulé).",
            "saisons": sa, "serie": {"vus": 2, "total": 62, "prochain": {"s": 1, "e": 3, "titre": "", "pct": 40, "entame": True}}}


def faux(route):
    u, m = route.request.url, route.request.method
    if "/w/vus/etat" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps(etat_vu_simule(u)))
    if "/w/ma-liste" in u:   # lit aussi les favoris Kodi DE LA BOX côté serveur : simulée
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": []}))
    if "/w/reprendre" in u or m == "POST": SIM.append(m + " " + u)
    if "/w/reprendre" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": [], "kodi": False}))
    if "/w/tv/etat" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "joignable": True, "lecture": None}))
    if m == "POST" and "/w/profil" not in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "message": "Simulé (design-20261222)."}))
    if any(k in u for k in ("/w/tv", "/a/tv/", "/w/nouveautes", "/w/quota", "/w/assistant", "/w/telecommande")):
        return route.fulfill(status=200, content_type="application/json", body="{}")
    return route.continue_()


def main():
    moteurs = ("chromium", "webkit") if ARGS.moteur == "les-deux" else (ARGS.moteur,)
    with sync_playwright() as p:
        for mo in moteurs:
            nav = p.webkit.launch() if mo == "webkit" else p.chromium.launch(args=["--no-sandbox"])
            for lg in [int(x) for x in ARGS.largeurs.split(",")]:
                cle = f"{mo}-{lg}"; res = R["ecrans"].setdefault(cle, {"erreurs_js": []})
                kw = dict(viewport={"width": lg, "height": HAUT[lg]}, locale="fr-FR")
                if lg < 700: kw.update(device_scale_factor=2, user_agent=UA, is_mobile=True, has_touch=True)
                elif lg < 1300: kw.update(has_touch=True)   # D9 : iPad (tactile, sans agent iPhone)
                c = nav.new_context(service_workers="block", **kw)
                c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil');localStorage.setItem('theme','%s')}catch(e){}" % ARGS.theme)
                c.on("request", lambda rq: R["requetes_box"].append(rq.url) if "10.0.0.20" in rq.url else None)
                c.route("**/w/**", faux); c.route("**/a/**", faux); c.route("**/api/**", faux)
                pg = c.new_page(); pg.on("pageerror", lambda e: res["erreurs_js"].append(str(e)[:200]))
                pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_selector("#l-pourtoi .tuile", timeout=40000); pg.wait_for_timeout(2500)
                if not any("/w/reprendre" in x for x in SIM) or pg.evaluate("()=>!!(navigator.serviceWorker&&navigator.serviceWorker.controller)"):
                    raise SystemExit("ARRÊT : simulation inactive : aucune capture, aucune action")
                n = [0]

                def shot(nom, mesurer=True, plein=False):
                    n[0] += 1
                    pg.screenshot(path=f"{OUT}/{PRE}{cle}-{n[0]:02d}-{nom}.png", full_page=plein)
                    if mesurer: res[nom] = pg.evaluate(MESURE)

                def essai(nom, fn):
                    if nom not in ECR: return
                    try: fn()
                    except Exception as e: res.setdefault("echecs", []).append(nom + " : " + str(e)[:200]); print("ÉCHEC", cle, nom, str(e)[:200])

                def accueil():
                    shot("accueil"); pg.evaluate("window.scrollTo(0,600)"); pg.wait_for_timeout(500); shot("accueil-defile")
                    pg.evaluate("window.scrollTo(0,document.body.scrollHeight)"); pg.wait_for_timeout(600); shot("accueil-bas")
                    bas = pg.evaluate("""()=>{const n=document.querySelector('nav.vues').getBoundingClientRect();const t=[...document.querySelectorAll('#vue-accueil section:not(.masque) .tuile')].filter(x=>x.offsetParent);
                      const d=t[t.length-1];if(!d)return null;const r=d.getBoundingClientRect();return {bas_tuile:Math.round(r.bottom),haut_nav:Math.round(n.top),masquee:r.bottom>n.top+1}}""")
                    res["derniere_rangee"] = bas
                    pg.evaluate("window.scrollTo(0,0)"); pg.wait_for_timeout(300)
                    d = pg.query_selector("#l-encours .d-ouvrir")
                    if d: d.click(); pg.wait_for_timeout(700); shot("en-cours-feuille"); pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
                essai("accueil", accueil)

                def recherche():
                    pg.click("#d-loupe"); pg.wait_for_timeout(500)
                    res["recherche_focus"] = pg.evaluate("()=>document.activeElement&&document.activeElement.id")
                    shot("recherche-ouverte"); pg.fill("#q", "notes"); pg.wait_for_timeout(1500); shot("recherche-notes")
                    pg.fill("#q", "dune"); pg.wait_for_timeout(3500); shot("recherche-dune")
                    pg.click("#d-annuler"); pg.wait_for_timeout(400)
                essai("recherche", recherche)

                def plus():
                    pg.click("#onglet-plus"); pg.wait_for_timeout(600); shot("plus")
                    pg.go_back(); pg.wait_for_timeout(700); res["plus_ferme_par_retour"] = pg.evaluate("()=>document.getElementById('menu-plus').hidden")
                    # correctif du 22/12 : Plus › Gardés doit afficher Gardés (la fermeture de la couche ne doit pas revenir en arrière)
                    pg.click("#onglet-plus"); pg.wait_for_timeout(600); pg.click('#menu-plus a:has-text("Gardés") >> visible=true'); pg.wait_for_timeout(1500)
                    res["plus_vers_gardes"] = pg.evaluate("()=>document.body.dataset.vue")
                    if res["plus_vers_gardes"] != "gardes": raise RuntimeError("Plus › Gardés n'affiche pas Gardés : " + str(res["plus_vers_gardes"]))
                    pg.click('nav.vues a[data-v="accueil"]'); pg.wait_for_timeout(800)
                essai("plus", plus)

                def profil():
                    pg.click("#d-avatar"); pg.wait_for_timeout(600); shot("profil"); pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
                essai("profil", profil)

                def fiche():
                    pg.evaluate("location.hash='#fiche/movie/438631'"); pg.wait_for_selector("#tel-film .tete", timeout=40000); pg.wait_for_timeout(2500)
                    shot("fiche-film"); pg.evaluate("document.querySelector('#fiche').scrollTo(0,700)"); pg.wait_for_timeout(400); shot("fiche-film-2")
                    pg.evaluate("document.querySelector('#fiche').scrollTo(0,1e6)"); pg.wait_for_timeout(400); shot("fiche-film-bas")
                    g = pg.query_selector("#d-gerer summary")
                    if g: g.click(); pg.wait_for_timeout(400); shot("fiche-gerer")
                    pg.keyboard.press("Escape"); pg.wait_for_timeout(600)
                    pg.evaluate("location.hash='#fiche/movie/429'"); pg.wait_for_selector("#o-reg", timeout=40000); pg.wait_for_timeout(2000); shot("fiche-streaming")
                    pg.keyboard.press("Escape"); pg.wait_for_timeout(600)
                essai("fiche", fiche)

                def serie():
                    pg.evaluate("location.hash='#fiche/tv/1396'"); pg.wait_for_selector(".ep[data-eid]", timeout=40000); pg.wait_for_timeout(2500)
                    pg.evaluate("(()=>{const e=document.querySelector('.saisons');if(e)e.scrollIntoView({block:'start'})})()"); pg.wait_for_timeout(400); shot("serie-saison")
                    m = pg.query_selector('.ep[data-ep="2"] .d-plus-ep')
                    if m: m.click(); pg.wait_for_timeout(800); shot("episode-menu"); pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
                    pg.keyboard.press("Escape"); pg.wait_for_timeout(600)
                essai("serie", serie)

                def tele():
                    pg.click("#tv-pastille"); pg.wait_for_timeout(1500); shot("telecommande")
                    pg.evaluate("(()=>{const r=document.querySelector('#rc .rc-in');if(r)r.scrollTo(0,1e6)})()"); pg.wait_for_timeout(400); shot("telecommande-bas")
                    pg.keyboard.press("Escape"); pg.wait_for_timeout(500)
                essai("telecommande", tele)

                def vues():
                    for v in ("ma-liste", "calendrier", "collections", "gardes", "bilan"):
                        pg.evaluate(f"(()=>{{const a=document.querySelector('nav.vues a[data-v={v}]');if(a)a.click()}})()"); pg.wait_for_timeout(2800)
                        pg.evaluate("window.scrollTo(0,0)"); pg.wait_for_timeout(300); shot(v)
                    pg.evaluate("location.hash='#mes-notes'"); pg.wait_for_timeout(2500); shot("mes-notes"); pg.keyboard.press("Escape"); pg.wait_for_timeout(500)
                    pg.evaluate("(()=>{const a=document.querySelector('nav.vues a[data-v=accueil]');if(a)a.click()})()"); pg.wait_for_timeout(800)
                essai("vues", vues)

                def aide():
                    pg.evaluate("()=>window.ouvrirAide('pas')"); pg.wait_for_timeout(800); shot("aide"); pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
                essai("aide", aide)

                def reglages():   # D8
                    pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_selector("#l-pourtoi .tuile", timeout=40000); pg.wait_for_timeout(1500)
                    pg.evaluate("()=>window.designReglages()"); pg.wait_for_timeout(900); shot("reglages"); pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
                essai("reglages", reglages)

                def retour():
                    pg.goto(ARGS.url, wait_until="domcontentloaded"); pg.wait_for_selector("#l-pourtoi .tuile .vis", timeout=40000); pg.wait_for_timeout(1200)   # page propre (les écrans précédents laissent des fenêtres)
                    pg.click("#l-pourtoi .tuile .vis"); pg.wait_for_selector("#f-titre", timeout=30000); pg.wait_for_timeout(800)
                    pg.go_back(); pg.wait_for_timeout(1200)
                    res["retour_fiche"] = {"url": pg.url, "fiche_ouverte": pg.evaluate("()=>!!document.querySelector('#fiche[open]')")}
                essai("retour", retour)
                c.close()
            nav.close()
    R["requetes_box"] = sorted(set(R["requetes_box"])); R["simulees"] = len(SIM)
    with open(f"{OUT}/{PRE}rapport.json", "w", encoding="utf-8") as f:
        json.dump(R, f, ensure_ascii=False, indent=1)
    print("requêtes vers la box :", R["requetes_box"] or "aucune")
    for k, v in R["ecrans"].items():
        print(k, "js:", len(v.get("erreurs_js", [])), "échecs:", v.get("echecs", []), "contraste:", {e: x["n_contraste"] for e, x in v.items() if isinstance(x, dict) and "n_contraste" in x and x["n_contraste"]},
              "cibles:", {e: x["n_cibles"] for e, x in v.items() if isinstance(x, dict) and x.get("n_cibles")}, "débord:", [e for e, x in v.items() if isinstance(x, dict) and x.get("debord")],
              "dernière rangée:", v.get("derniere_rangee"), "retour:", v.get("retour_fiche"), "plus/retour:", v.get("plus_ferme_par_retour"), "focus:", v.get("recherche_focus"))


main()
