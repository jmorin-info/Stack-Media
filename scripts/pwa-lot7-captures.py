# -*- coding: utf-8 -*-
"""Captures et contrôle de mise en page du lot 7 (finitions visuelles, pwa-20261222) : mobile 390x844 et bureau 1366x900.
Défile tout l'accueil et quatre fiches (film en médiathèque avec beaucoup de pistes audio, film en streaming, série avec épisodes,
fiche ouverte depuis « Arrivés récemment ») et signale : défilement horizontal, éléments qui sortent de l'écran, texte coupé,
bouton masqué par le bouton TV. Lecture seule : routes de la box remplacées (aucune requête vers Kodi), aucun clic d'action.
usage : outils/venv-playwright/bin/python scripts/pwa-lot7-captures.py <dossier> <prefixe> [--moteur chromium|webkit|les-deux] [--largeur 390|360] [--ecrans m,d]
  (prefixe : avant- ou apres-). Lot 8 : --moteur webkit = moteur de Safari (WebKit de Playwright ; ce n'est pas l'iOS réel) ; les-deux = Chromium puis
  WebKit, fichiers suffixés « -chromium » / « -webkit » dans le préfixe ; --largeur 360 = petit téléphone 360x780 (390x844 par défaut)."""
import argparse, json, os, sys
from playwright.sync_api import sync_playwright
_A = argparse.ArgumentParser(); _A.add_argument("dossier"); _A.add_argument("prefixe")
_A.add_argument("--moteur", choices=("chromium", "webkit", "les-deux"), default="chromium")
_A.add_argument("--largeur", type=int, choices=(390, 360), default=390); _A.add_argument("--ecrans", default="m,d")
ARGS = _A.parse_args()
OUT = ARGS.dossier; PRE = ARGS.prefixe
TAILLE_M = {390: (390, 844), 360: (360, 780)}[ARGS.largeur]
URL = "http://127.0.0.1:8480/"
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
FICHES = [("dune", "movie/438631"), ("streaming", "movie/329865"), ("serie", "tv/292741")]
os.makedirs(OUT, exist_ok=True)
SONDE = r"""
(racine) => {
  const W = innerWidth, H = innerHeight, out = {hscroll: [], deborde: [], coupe: [], masque: []};
  const doc = document.scrollingElement;
  if (doc.scrollWidth > doc.clientWidth + 1) out.hscroll.push("page " + doc.scrollWidth + ">" + doc.clientWidth);
  const f = document.querySelector("#fiche[open]");
  if (f && f.scrollWidth > f.clientWidth + 1) out.hscroll.push("fiche " + f.scrollWidth + ">" + f.clientWidth);
  const vis = e => { const s = getComputedStyle(e); return s.display !== "none" && s.visibility !== "hidden" };
  const dansDefileur = e => { for (let p = e.parentElement; p; p = p.parentElement) { const s = getComputedStyle(p).overflowX; if ((s === "auto" || s === "scroll") && p !== doc && p.tagName !== "DIALOG") return true } return false };
  const nom = e => ((e.getAttribute("aria-label") || e.textContent || e.id || e.tagName).trim().replace(/\s+/g, " ").slice(0, 50));
  const R = document.querySelector(racine) || document.body;
  R.querySelectorAll("*").forEach(e => {
    if (!vis(e) || e.closest("svg") || e.closest("#menu-plus[hidden]")) return;
    const r = e.getBoundingClientRect(); if (!r.width || !r.height || r.bottom < 0 || r.top > H) return;
    if ((r.right > W + 1 || r.left < -1) && !dansDefileur(e) && !e.closest(".fiche-haut")) out.deborde.push(e.tagName + "." + (typeof e.className === "string" ? e.className : "") + " " + nom(e) + " [" + Math.round(r.left) + "," + Math.round(r.right) + "]");
    const s = getComputedStyle(e);
    if ((s.textOverflow === "ellipsis" || s.overflow === "hidden") && e.scrollWidth > e.clientWidth + 2 && e.textContent.trim() && !e.matches(".rangee,.casting,.vis,dialog,.fiche-haut,.barre,.tuile,.tv-barre,.sr"))
      out.coupe.push(nom(e) + " (" + e.scrollWidth + ">" + e.clientWidth + ")");
  });
  const p = document.getElementById("tv-pastille");
  if (p && vis(p) && !document.querySelector("dialog[open]")) {
    const a = p.getBoundingClientRect();
    if (getComputedStyle(p).position === "fixed" || !p.closest("nav"))
      document.querySelectorAll("main button, main a[href]").forEach(b => {
        const r = b.getBoundingClientRect(); if (!r.width || !vis(b)) return;
        if (r.left < a.right && r.right > a.left && r.top < a.bottom && r.bottom > a.top) out.masque.push(nom(b));
      });
  }
  for (const k in out) out[k] = [...new Set(out[k])].slice(0, 15);
  return out;
}"""
RAPPORT = {}
def faux(route):
    u = route.request.url
    if "/w/reprendre" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": [], "kodi": False}))
    return route.fulfill(status=200, content_type="application/json", body="{}")
def ctx_de(nav, mobile):
    if mobile:
        c = nav.new_context(viewport={"width": TAILLE_M[0], "height": TAILLE_M[1]}, device_scale_factor=2, user_agent=UA, is_mobile=True, has_touch=True, locale="fr-FR",
                            service_workers="block")   # pwa-bugs-20261222 : sinon WebKit contourne les réponses simulées (/w/tv…)
    else:
        c = nav.new_context(viewport={"width": 1366, "height": 900}, locale="fr-FR", service_workers="block")
    c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil')}catch(e){}")
    for m in ("**/w/tv**", "**/w/reprendre**", "**/w/nouveautes**", "**/w/quota**", "**/a/tv/**"):
        c.route(m, faux)
    return c
def shot(pg, nom, racine="body"):
    pg.screenshot(path=f"{OUT}/{PRE}{nom}.png")
    r = pg.evaluate(SONDE, racine); RAPPORT[PRE + nom] = r
    pb = {k: v for k, v in r.items() if v}
    print("ok", nom, json.dumps(pb, ensure_ascii=False) if pb else "")
def accueil(pg, p):
    pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_selector("#l-pourtoi .tuile", timeout=30000); pg.wait_for_timeout(2500)
    h = pg.evaluate("document.scrollingElement.scrollHeight"); vh = pg.evaluate("innerHeight"); y, i = 0, 1
    while True:
        pg.evaluate(f"window.scrollTo(0,{y})"); pg.wait_for_timeout(600); shot(pg, f"{p}-accueil-{i:02d}")
        if y + vh >= h or i >= 12: break
        y += vh - 140; i += 1
    pg.evaluate("window.scrollTo(0,0)")
def fiche(pg, p, nom, chemin=None, depuis_arrives=False):
    if depuis_arrives:
        pg.evaluate("window.scrollTo(0,0)"); pg.click("#l-recents .tuile .vis")
    else:
        pg.goto(URL + "#fiche/" + chemin, wait_until="domcontentloaded")
    pg.wait_for_selector("#f-titre", timeout=30000); pg.wait_for_timeout(3500)
    h = pg.evaluate("document.querySelector('#fiche').scrollHeight"); vh = pg.evaluate("document.querySelector('#fiche').clientHeight"); y, i = 0, 1
    while True:
        pg.evaluate(f"document.querySelector('#fiche').scrollTo(0,{y})"); pg.wait_for_timeout(400); shot(pg, f"{p}-fiche-{nom}-{i}", "#fiche")
        if y + vh >= h or i >= 8: break
        y += vh - 160; i += 1
    pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
def main():
    global PRE
    base = PRE
    moteurs = ("chromium", "webkit") if ARGS.moteur == "les-deux" else (ARGS.moteur,)
    with sync_playwright() as p:
      for moteur in moteurs:
        PRE = base + (moteur + "-" if ARGS.moteur == "les-deux" else "")
        nav = p.webkit.launch() if moteur == "webkit" else p.chromium.launch(args=["--no-sandbox"])
        print("moteur :", moteur, nav.version)
        ecrans = [(m, px) for m, px in ((True, "m"), (False, "d")) if px in ARGS.ecrans.split(",")]
        for mobile, px in ecrans:
            c = ctx_de(nav, mobile); pg = c.new_page(); err = []
            pg.on("pageerror", lambda e: err.append(str(e)[:200]))
            accueil(pg, px)
            for nom, ch in FICHES:
                fiche(pg, px, nom, ch)
            pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_selector("#l-recents .tuile", timeout=30000); pg.wait_for_timeout(1500)
            fiche(pg, px, "arrives", depuis_arrives=True)
            # focus clavier dans la fiche : Tab depuis l'ouverture
            pg.goto(URL + "#fiche/movie/438631", wait_until="domcontentloaded"); pg.wait_for_selector("#f-titre", timeout=30000); pg.wait_for_timeout(2500)
            pg.keyboard.press("Tab"); pg.wait_for_timeout(200); shot(pg, f"{px}-fiche-focus-clavier", "#fiche"); pg.keyboard.press("Escape")
            pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_selector("#l-recents .tuile", timeout=30000); pg.wait_for_timeout(1500)
            pg.click("#tv-pastille"); pg.wait_for_timeout(1500); shot(pg, f"{px}-telecommande"); pg.keyboard.press("Escape")
            print("erreurs JS :", err or "aucune"); RAPPORT[f"{PRE}{px}-erreurs-js"] = err; c.close()
        nav.close()
    with open(f"{OUT}/{base}rapport.json", "w", encoding="utf-8") as f:
        json.dump(RAPPORT, f, ensure_ascii=False, indent=1)
main()
