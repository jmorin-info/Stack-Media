# -*- coding: utf-8 -*-
"""Chasse aux bugs de la page 8480 (pwa-bugs-20261222) : parcours fonctionnels dans Chromium et WebKit (moteur de Safari, pas l'iOS réel),
téléphone 390 et 360 px, PC 1366 px. Relève les erreurs JavaScript (dont promesses rejetées), messages de console, requêtes en échec et
réponses 5xx, et vérifie : recherche (fautes, sans résultat, caractères spéciaux, très longue), assistant (modèle indisponible simulé),
fiches (médiathèque, streaming, absent, série, saisons touchées vite), fiche changée pendant le chargement (réponse lente simulée),
Ma liste, Calendrier, Collections, Gardés, Bilan, profil Enfants (onglets, routes /#bilan /#gardes, fiche « grands » par lien direct),
retour arrière, rechargement pendant une fiche, double toucher, hors ligne puis retour.
Sécurité : routes de la box (/w/tv*, /w/reprendre, /a/tv/*), notes, actions (/w/action), Garder sur le disque, conversions et lecture ici
remplacées par des réponses simulées : rien n'est écrit, AUCUNE requête vers Kodi 10.0.0.20 (contrôlé), aucune demande Radarr/Sonarr.
usage : outils/venv-playwright/bin/python scripts/pwa-bugs-parcours.py <dossier> [--moteur chromium|webkit|les-deux] [--largeurs 390,360,1366]
        [--base http://127.0.0.1:8480]"""
import argparse, json, os, re, time, urllib.parse
from playwright.sync_api import sync_playwright

A = argparse.ArgumentParser()
A.add_argument("dossier")
A.add_argument("--moteur", choices=("chromium", "webkit", "les-deux"), default="les-deux")
A.add_argument("--largeurs", default="390,360,1366")
A.add_argument("--base", default="http://127.0.0.1:8480")
ARGS = A.parse_args()
B = ARGS.base.rstrip("/")
OUT = ARGS.dossier
os.makedirs(OUT, exist_ok=True)
UA_IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
BOX = "10.0.0.20"
RAPPORT = {}


class Essai:
    def __init__(self, nom):
        self.nom, self.verifs, self.erreurs_js, self.console, self.echecs, self.r5xx, self.box, self.simulees = nom, [], [], [], [], [], [], []
        self.actions = []

    def verif(self, quoi, cond, detail=""):
        self.verifs.append({"quoi": quoi, "ok": bool(cond), "detail": "" if cond else str(detail)[:300]})
        print(("  ok  " if cond else "  ECHEC ") + self.nom + " : " + quoi + ("" if cond else " : " + str(detail)[:300]), flush=True)


def ouvrir_recherche(pg):
    """design-20261222 : la recherche est derrière la loupe (#d-loupe) ; le champ #q n'est visible qu'une fois ouverte."""
    if not pg.locator("#q").is_visible() and pg.locator("#d-loupe").count():
        pg.click("#d-loupe")
        pg.wait_for_timeout(300)


def choisir_profil(pg, p):
    """design-20261222 : les profils sont dans la feuille de l'avatar (#d-avatar) ; mêmes boutons .profils button[data-p]."""
    sel = ".profils button[data-p=%s]" % p
    if not pg.locator(sel).is_visible() and pg.locator("#d-avatar").count():
        pg.click("#d-avatar")
        pg.wait_for_timeout(400)
    pg.click(sel)


def faux(E, route):
    rq = route.request
    u = rq.url
    p = urllib.parse.urlsplit(u).path
    E.simulees.append(rq.method + " " + p)
    if "/w/reprendre" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": [], "kodi": False}))
    if p in ("/w/tv/etat", "/w/tv/riche"):
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "joignable": True, "lecture": None}))
    if p == "/w/action":
        try:
            c = json.loads(rq.post_data or "{}")
        except ValueError:
            c = {}
        E.actions.append(c.get("action"))
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "message": "Simulé (essai pwa-bugs)."}))
    if p == "/w/noter":
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "message": "Simulé.", "note": {"etoiles": 4}}))
    if rq.method == "POST":
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "message": "Simulé (essai pwa-bugs)."}))
    return route.fulfill(status=200, content_type="application/json", body="{}")


def aiguilleur(E):
    def h(r):
        u = r.request.url
        p = urllib.parse.urlsplit(u).path
        if (r.request.method == "POST" and p not in ("/w/assistant", "/w/profil")) or p.startswith(("/w/tv", "/w/reprendre", "/a/tv/", "/w/nouveautes", "/w/quota")):
            return faux(E, r)
        if p == "/w/ma-liste":   # design-20261222 : lit aussi les favoris Kodi de la box côté serveur : simulée
            E.simulees.append("GET " + p)
            return r.fulfill(status=200, content_type="application/json", body=json.dumps({"items": []}))
        if p == "/w/vus/etat":   # design-20261222 : cette route lit la bibliothèque Kodi DE LA BOX côté serveur : simulée (aucune requête vers la box)
            E.simulees.append("GET " + p)
            return r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "kodi": False, "connu": False, "attente": [], "terminees": [],
                                                                                           "message": "État vu simulé (essai)."}))
        return r.continue_()
    return h


def contexte(nav, moteur, largeur, E):
    if largeur >= 1000:
        kw = dict(viewport={"width": largeur, "height": 900}, locale="fr-FR")
    else:
        kw = dict(viewport={"width": largeur, "height": 844 if largeur == 390 else 780}, device_scale_factor=2, user_agent=UA_IOS,
                  is_mobile=moteur == "chromium", has_touch=True, locale="fr-FR")
    # sur 127.0.0.1 (contexte sécurisé) le service worker s'installe ; avec lui, WebKit ne passe plus par les réponses simulées
    # (constaté le 22/12 : /w/action et /w/assistant partis vers le vrai serveur) : il est donc bloqué ici
    c = nav.new_context(service_workers="block", **kw)
    c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil');localStorage.setItem('profil','parent')}catch(e){}")
    # toutes les requêtes /w et /a passent par l'aiguilleur : chaque POST (sauf l'assistant, en lecture) et chaque route de la box
    # reçoivent une réponse simulée, le reste (lectures) va au vrai serveur
    c.route("**/w/**", aiguilleur(E))
    c.route("**/a/**", aiguilleur(E))
    c.on("request", lambda rq: E.box.append(rq.url) if BOX in rq.url else None)
    return c


def suivre(pg, E):
    pg.on("pageerror", lambda e: E.erreurs_js.append(str(e)[:300]))
    pg.on("console", lambda m: E.console.append(m.type + ": " + m.text[:200]) if m.type in ("error", "warning") else None)
    pg.on("requestfailed", lambda rq: E.echecs.append(rq.method + " " + rq.url[:110] + " : " + str(rq.failure)[:60]))
    pg.on("response", lambda r: E.r5xx.append("%d %s %s" % (r.status, r.request.method, r.url[:110])) if r.status >= 500 and "/w/assistant" not in r.url else None)   # 503 de l'assistant : simulé


def texte(pg, sel):
    try:
        return (pg.text_content(sel, timeout=3000) or "").strip()
    except Exception:
        return ""


def attendre_fiche(pg, t=40000):
    pg.wait_for_selector("#fiche[open] #f-titre", timeout=t)


def parcours(nav, moteur, largeur):
    nom = "%s-%d" % (moteur, largeur)
    E = Essai(nom)
    mobile = largeur < 1000
    c = contexte(nav, moteur, largeur, E)
    pg = c.new_page()
    suivre(pg, E)
    shot = lambda n: pg.screenshot(path="%s/%s-%s.png" % (OUT, nom, n))
    # ---- accueil
    pg.goto(B + "/", wait_until="domcontentloaded")
    pg.wait_for_selector("#l-pourtoi .tuile", timeout=40000)
    pg.wait_for_timeout(1500)
    E.verif("accueil : suggestions affichées", pg.locator("#l-pourtoi .tuile").count() > 0)
    if not any("/w/reprendre" in x for x in E.simulees):
        raise RuntimeError("réponses simulées inactives (service worker ?) : parcours arrêté avant toute action")
    # ---- recherche
    ouvrir_recherche(pg)
    for q, attendu in (("dnue", "resultats"), ("zzqxwvvkj", "aucun"), ("l'été <b>&\"%", "repond"), ("a" * 300, "repond")):
        pg.fill("#q", "")
        pg.wait_for_timeout(200)
        try:
            with pg.expect_response(lambda r: "/w/chercher" in r.url, timeout=30000):
                pg.fill("#q", q)
                pg.press("#q", "Enter")
        except Exception:
            pass
        pg.wait_for_timeout(500)
        t = texte(pg, "#l-recherche")
        n = pg.locator("#l-recherche .tuile").count()
        if attendu == "resultats":
            E.verif("recherche avec faute « dnue » : des résultats (Dune)", n > 0 and re.search(r"dune", (pg.text_content("#l-recherche") or ""), re.I), t[:100])
        elif attendu == "aucun":
            E.verif("recherche sans résultat : message clair", "Aucun titre trouvé" in t, t[:100])
        else:
            E.verif("recherche « %s » : réponse sans erreur, texte échappé" % q[:20], ("Aucun titre" in t or n > 0) and pg.locator("#l-recherche b").count() == 0, t[:100])
    if largeur == 390:
        shot("recherche-speciale")
    pg.click("#effacer")
    E.verif("effacer : résultats masqués", pg.locator("#s-recherche.masque").count() == 1)
    # ---- assistant : modèle indisponible (réponse 503 simulée), puis 429 : l'assistant doit rester utilisable
    if pg.locator("#as-barre input").count():
        etat = {"n": 0}

        def as_faux(r):
            etat["n"] += 1
            st = 429 if etat["n"] == 1 else 503
            return r.fulfill(status=st, content_type="application/json", body=json.dumps({"ok": False, "message": "Trop de demandes : patiente une minute." if st == 429 else "Modèle indisponible (essai)."}))
        pg.route("**/w/assistant", as_faux)
        pg.fill("#as-barre input", "un film de science-fiction")
        pg.press("#as-barre input", "Enter")
        pg.wait_for_timeout(1500)
        t1 = texte(pg, "#as-fil")
        champ = pg.locator("#as-dlg input, #as-dlg textarea").first
        if champ.count():
            champ.fill("une comédie")
            champ.press("Enter")
            pg.wait_for_timeout(1500)
        t2 = texte(pg, "#as-fil")
        E.verif("assistant : 429 puis 503 : deux messages (l'assistant répond encore après un refus)", etat["n"] == 2 and "Modèle indisponible" in t2, "appels %d ; fil : %s" % (etat["n"], t2[-160:]))
        if largeur == 390:
            shot("assistant-indisponible")
        pg.unroute("**/w/assistant")
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(400)
    pg.evaluate("()=>window.designRecherche&&window.designRecherche.fermer()")   # design-20261222 : referme la recherche
    pg.wait_for_timeout(300)
    # ---- fiches
    for chemin, quoi in (("movie/438631", "film en médiathèque"), ("movie/429", "film en streaming"), ("movie/680", "film absent"), ("tv/1396", "série")):
        pg.goto(B + "/#fiche/" + chemin, wait_until="domcontentloaded")
        attendre_fiche(pg)
        try:
            pg.wait_for_selector("#f-options", timeout=40000)
        except Exception:
            pass
        pg.wait_for_timeout(1500)
        d = pg.evaluate("()=>{const f=document.querySelector('#fiche[open]');return f?f.scrollWidth>f.clientWidth+1:false}")
        E.verif("fiche %s : titre, options, pas de défilement horizontal" % quoi, bool(texte(pg, "#f-titre")) and pg.locator("#f-options").count() == 1 and not d,
                (texte(pg, "#f-titre"), d))
        if chemin == "tv/1396":
            bts = pg.locator(".saisons button")
            if bts.count() >= 3:
                # saisons touchées vite : la dernière doit gagner
                for i in (1, 2, 0):
                    bts.nth(i).click()
                pg.wait_for_timeout(6000)
                actif = pg.evaluate("()=>{const b=document.querySelector('.saisons [aria-pressed=true]');return b?+b.dataset.saison:null}")
                prem = pg.evaluate("()=>+document.querySelector('.saisons button').dataset.saison")
                E.verif("série : 3 saisons touchées vite : la dernière touchée est affichée", actif == prem, (actif, prem))
            # détail d'un épisode puis bouton « sur ce téléphone »
            tt = pg.locator(".ep [data-detail]").first
            if tt.count():
                tt.click()
                pg.wait_for_timeout(1500)
                E.verif("série : détail d'épisode ouvert", pg.locator(".ep-det:not([hidden])").count() >= 1)
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(400)
    # ---- fiche changée pendant le chargement (réponse de la première retardée de 3 s dans la page)
    pg.goto(B + "/", wait_until="domcontentloaded")
    pg.wait_for_selector("#l-pourtoi .tuile", timeout=40000)
    pg.evaluate("""()=>{const f=window.fetch;window.fetch=(u,o)=>{if(String(u).includes('/w/fiche')&&String(u).includes('438631')&&!window._lent){window._lent=1;
      return new Promise(r=>setTimeout(r,3000)).then(()=>f(u,o))}return f(u,o)}}""")
    pg.evaluate("location.hash='#fiche/movie/438631'")
    pg.wait_for_timeout(400)
    pg.evaluate("location.hash='#fiche/movie/429'")
    pg.wait_for_timeout(9000)
    t = texte(pg, "#f-titre")
    E.verif("fiche ouverte pendant le chargement d'une autre : la dernière reste affichée", t and "Dune" not in t and pg.locator("#f-titre").count() == 1, t)
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)
    # ---- double toucher sur « + Ma liste » (action simulée)
    pg.goto(B + "/#fiche/movie/438631", wait_until="domcontentloaded")
    attendre_fiche(pg)
    pg.wait_for_timeout(1500)
    n0 = len(E.actions)
    bl = pg.locator('#f-corps .fiche-act button.liste[data-a^="liste_"]').first
    if bl.count():
        bl.dblclick()
        pg.wait_for_timeout(1500)
        E.verif("double toucher sur « Ma liste » : une seule requête", len(E.actions) - n0 == 1, E.actions[n0:])
    # ---- rechargement pendant une fiche, puis retour arrière
    pg.reload(wait_until="domcontentloaded")
    pg.wait_for_selector("#l-pourtoi .tuile", timeout=40000)
    pg.wait_for_timeout(800)
    E.verif("rechargement avec une fiche ouverte : page d'accueil propre", pg.evaluate("()=>!document.querySelector('#fiche[open]')") and pg.url.endswith("#accueil"), pg.url)
    pg.click("#l-pourtoi .tuile .vis")
    attendre_fiche(pg)
    pg.wait_for_timeout(800)
    try:
        pg.go_back(timeout=8000)
    except Exception:
        pass
    pg.wait_for_timeout(1500)
    # design-20261222 : le retour du téléphone ferme la fiche et reste sur la page (avant : la page était quittée)
    E.verif("retour arrière avec une fiche ouverte : la fiche se ferme, la page reste", pg.url.startswith(B) and not pg.evaluate("()=>!!document.querySelector('#fiche[open]')"), pg.url)
    RAPPORT.setdefault(nom, {})["retour_arriere"] = {"url": pg.url, "fiche_ouverte": pg.evaluate("()=>!!document.querySelector('#fiche[open]')") if pg.url.startswith(B) else None}
    pg.goto(B + "/", wait_until="domcontentloaded")
    pg.wait_for_selector("#l-pourtoi .tuile", timeout=40000)
    pg.wait_for_timeout(800)
    # ---- vues
    for v in ("calendrier", "ma-liste", "collections", "gardes", "bilan", "accueil"):
        pg.evaluate("v=>{location.hash='#'+v}", v)
        pg.wait_for_timeout(3500)
        vis = pg.evaluate("v=>{const e=document.getElementById('vue-'+v);return !!e&&!e.hidden&&e.textContent.trim().length>0}", v)
        E.verif("vue %s affichée" % v, vis)
        if largeur == 390 and v in ("gardes", "bilan", "collections"):
            shot("vue-" + v)
    # ---- profil Enfants
    choisir_profil(pg, "enfants")
    pg.wait_for_timeout(2500)
    for v in ("bilan", "gardes"):
        pg.evaluate("v=>{location.hash='#'+v}", v)
        pg.wait_for_timeout(1500)
        E.verif("Enfants : #%s redirige vers l'accueil" % v, pg.evaluate("()=>document.body.dataset.vue") == "accueil")
    pg.goto(B + "/#fiche/movie/680", wait_until="domcontentloaded")
    pg.wait_for_timeout(6000)
    t = texte(pg, "#f-corps")
    E.verif("Enfants : fiche d'un film « grands » par lien direct refusée", "réservé au profil Parent" in t and not pg.locator("#f-titre").count(), t[:120])
    if largeur == 390:
        shot("enfants-lien-direct")
    pg.keyboard.press("Escape")
    r = pg.evaluate("async()=>{const r=await fetch('/w/bilan?profil=parent');return await r.text()}")
    E.verif("Enfants : /w/bilan par fetch : vide", '"absent": true' in r, r[:100])
    choisir_profil(pg, "parent")
    pg.wait_for_timeout(2500)
    E.verif("retour au profil Parent", pg.evaluate("()=>document.querySelector('.profils [aria-checked=true]').dataset.p") == "parent")
    # ---- hors ligne puis retour
    c.set_offline(True)
    pg.evaluate("()=>chargerVue()")
    pg.wait_for_timeout(2500)
    E.verif("hors ligne : bandeau affiché", pg.evaluate("()=>!document.getElementById('hors').hidden"))
    pg.click("#l-pourtoi .tuile .vis")
    pg.wait_for_timeout(2500)
    E.verif("hors ligne : fiche : message clair", "indisponible" in texte(pg, "#f-corps"), texte(pg, "#f-corps")[:100])
    if largeur == 390:
        shot("hors-ligne")
    pg.keyboard.press("Escape")
    c.set_offline(False)
    b = pg.locator("[data-reessayer]").first
    if b.count() and b.is_visible():
        b.click()
    else:
        pg.evaluate("()=>chargerVue()")
    pg.wait_for_timeout(3500)
    E.verif("retour en ligne : bandeau retiré", pg.evaluate("()=>document.getElementById('hors').hidden"))
    c.close()
    # bilan
    E.verif("aucune requête vers la box", not E.box, E.box[:3])
    js = [e for e in E.erreurs_js]
    E.verif("aucune erreur JavaScript ni promesse rejetée", not js, js[:5])
    E.verif("aucune réponse 5xx", not E.r5xx, E.r5xx[:5])
    RAPPORT.setdefault(nom, {}).update({"verifs": E.verifs, "erreurs_js": E.erreurs_js, "console": E.console[:40], "echecs": E.echecs[:40], "r5xx": E.r5xx})


with sync_playwright() as p:
    moteurs = ("chromium", "webkit") if ARGS.moteur == "les-deux" else (ARGS.moteur,)
    for m in moteurs:
        nav = p.webkit.launch() if m == "webkit" else p.chromium.launch(args=["--no-sandbox"])
        for l in [int(x) for x in ARGS.largeurs.split(",") if x]:
            try:
                parcours(nav, m, l)
            except Exception as e:
                print("  ECHEC %s-%d : parcours interrompu : %s" % (m, l, str(e)[:300]), flush=True)
                RAPPORT.setdefault("%s-%d" % (m, l), {})["interrompu"] = str(e)[:500]
        nav.close()
with open(OUT + "/rapport.json", "w", encoding="utf-8") as f:
    json.dump(RAPPORT, f, ensure_ascii=False, indent=1)
ko = sum(1 for v in RAPPORT.values() for x in v.get("verifs", []) if not x["ok"]) + sum(1 for v in RAPPORT.values() if "interrompu" in v)
print("\n%d échec(s) ; rapport %s/rapport.json" % (ko, OUT))
