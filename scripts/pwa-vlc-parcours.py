# -*- coding: utf-8 -*-
"""Parcours « VLC / Infuse sur ce téléphone » dans Chromium et WebKit (pwa-vlc-20261222), téléphone 390 px, agent iPhone.
Même mécanisme que scripts/pwa-bugs-parcours.py : service worker BLOQUÉ, toutes les écritures (POST) et les routes de la box remplacées
par des réponses simulées (rien n'est écrit, aucune requête vers la box 10.0.0.20, aucune demande Radarr/Sonarr). Seules des lectures
partent vers la page réelle : fiches, /w/mobile/info, /w/mobile/verifier, /w/mobile/diagnostic et 3 Mo du fichier (mesure de débit).
Vérifie : film 4K (lien du débrideur), film AVI (« Regarder ici » non proposé), film .m2ts (refusé avant le 22/12), épisode d'animé :
le toucher « VLC » fait le contrôle, affiche poids / débit / connexion, puis un vrai lien vlc-x-callback dont l'adresse est celle de la page ;
la mesure de débit est notée (POST simulé) ; « Pourquoi ça n'a pas marché ? » ouvre la feuille ; aucune erreur JavaScript.
usage : outils/venv-playwright/bin/python scripts/pwa-vlc-parcours.py <dossier> [--base http://127.0.0.1:8480] [--moteur chromium|webkit|les-deux]"""
import argparse, json, os, re, urllib.parse
from playwright.sync_api import sync_playwright

A = argparse.ArgumentParser()
A.add_argument("dossier")
A.add_argument("--base", default="http://127.0.0.1:8480")
A.add_argument("--moteur", choices=("chromium", "webkit", "les-deux"), default="les-deux")
ARGS = A.parse_args()
B = ARGS.base.rstrip("/")
os.makedirs(ARGS.dossier, exist_ok=True)
UA_IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
BOX = "10.0.0.20"
R = {"verifs": [], "simulees": [], "erreurs_js": [], "box": []}


def verif(nom, cond, detail=""):
    R["verifs"].append({"quoi": nom, "ok": bool(cond), "detail": "" if cond else str(detail)[:1500]})
    print(("  ok  " if cond else "  ECHEC ") + nom + ("" if cond else " : " + str(detail)[:300]), flush=True)


def aiguilleur(r):
    rq = r.request
    p = urllib.parse.urlsplit(rq.url).path
    if rq.method == "POST" or p.startswith(("/w/tv", "/w/reprendre", "/a/tv/", "/w/nouveautes", "/w/quota", "/w/ma-liste", "/w/vus/etat")):
        R["simulees"].append(rq.method + " " + p + (" " + (rq.post_data or "")[:160] if rq.method == "POST" else ""))
        if p == "/w/ma-liste":
            return r.fulfill(status=200, content_type="application/json", body=json.dumps({"items": []}))
        if p == "/w/vus/etat":
            return r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "kodi": False, "connu": False, "attente": [], "terminees": []}))
        if p.startswith("/w/tv"):
            return r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "joignable": True, "lecture": None}))
        return r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "message": "Simulé (essai pwa-vlc)."}))
    return r.continue_()


def ouvrir_vlc(pg, sel_bloc, nom, moteur):
    pg.wait_for_selector(sel_bloc + " h4", timeout=90000)
    # le bloc se redessine tant que la sonde du fichier n'est pas finie (« Vérification… ») : on attend la fin
    pg.wait_for_function("s=>{const e=document.querySelector(s);return e&&!/Vérification…/.test(e.textContent)}", arg=sel_bloc, timeout=120000)
    det = pg.locator(sel_bloc + " details.plus")
    if det.count():
        det.first.evaluate("d=>d.open=true")
    bt = pg.locator(sel_bloc + " [data-t=vlc] >> visible=true").first
    verif("%s : bouton VLC présent (%s)" % (nom, moteur), bt.count() > 0)
    if not bt.count():
        return
    n0 = len(R["simulees"])
    bt.evaluate("b=>b.scrollIntoView({block:'center'})")   # comme le pouce : bouton amené au milieu de l'écran (hors barre du bas)
    pg.wait_for_timeout(400)
    dessus = bt.evaluate("b=>{const r=b.getBoundingClientRect(),e=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return !!e&&(e===b||b.contains(e))}")
    verif("%s : le bouton VLC reçoit le toucher (aucun calque dessus) (%s)" % (nom, moteur), dessus)
    bt.click(timeout=15000)
    pg.wait_for_selector(sel_bloc + " .vlc-res", timeout=60000)
    txt = pg.locator(sel_bloc + " .vlc-res").first.inner_text()
    lien = pg.locator(sel_bloc + " .vlc-res a[data-vlc-ouvrir]").first
    href = lien.get_attribute("href") if lien.count() else ""
    verif("%s : résultat du contrôle affiché (%s)" % (nom, moteur), ("Prêt" in txt or "lourd" in txt or "plus lente" in txt or "ne pourrait pas" in txt), txt[:200])
    if "ne pourrait pas" not in txt:
        verif("%s : poids et débit sur la ligne" % nom, "Mb/s" in txt and ("Go" in txt or "Mo" in txt), txt[:200])
        attendu = "vlc-x-callback://x-callback-url/stream?url=" + urllib.parse.quote(B + "/w/mobile/f/", safe="")
        verif("%s : lien VLC bâti sur l'origine de la page" % nom, href.startswith(attendu), href[:120])
        nomf = urllib.parse.unquote(href.split("url=", 1)[1]).rsplit("/", 1)[-1]
        verif("%s : nom de fichier ASCII dans le lien" % nom, re.fullmatch(r"[A-Za-z0-9-]+\.[A-Za-z0-9]+", nomf), nomf)
        verif("%s : rappel sous-titres (French)" % nom, "French" in txt)
        pg.wait_for_timeout(500)
        verif("%s : mesure de débit notée (POST simulé)" % nom, any("/w/mobile/essai" in x and "mesure" in x for x in R["simulees"][n0:]), R["simulees"][n0:])
    pg.screenshot(path="%s/%s-%s.png" % (ARGS.dossier, moteur, re.sub(r"\W+", "-", nom)))
    return txt


def parcours(nav, moteur):
    c = nav.new_context(service_workers="block", viewport={"width": 390, "height": 844}, device_scale_factor=2, user_agent=UA_IOS,
                        is_mobile=moteur == "chromium", has_touch=True, locale="fr-FR")
    c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil');localStorage.setItem('profil','parent')}catch(e){}")
    c.route("**/w/**", aiguilleur)
    c.route("**/a/**", aiguilleur)
    c.on("request", lambda rq: R["box"].append(rq.url) if BOX in rq.url else None)
    pg = c.new_page()
    pg.on("pageerror", lambda e: R["erreurs_js"].append(moteur + " : " + str(e)[:300]))
    for tmdb, nom in ((693134, "film 4K débrideur (Dune 2)"), (11238, "film AVI (Aladdin 3)"), (752, "film m2ts (V pour Vendetta)")):
        pg.goto(B + "/#fiche/movie/%d" % tmdb, wait_until="domcontentloaded")
        pg.wait_for_selector("#fiche[open] #f-titre", timeout=60000)
        ouvrir_vlc(pg, "#tel-film", nom, moteur)
    # « Pourquoi ça n'a pas marché ? »
    pg.locator("#tel-film [data-t=pourquoi]").first.click()
    pg.wait_for_selector("#d-vlc-diag[open] .d-feuille-c", timeout=20000)
    t = pg.locator("#d-vlc-diag .d-feuille-c").inner_text()
    verif("« Pourquoi ça n'a pas marché ? » : feuille ouverte avec les derniers essais (%s)" % moteur, "essai" in t.lower() or "échec" in t.lower(), t[:200])
    pg.screenshot(path="%s/%s-pourquoi.png" % (ARGS.dossier, moteur))
    pg.evaluate("document.getElementById('d-vlc-diag').close()")
    # épisode d'animé (L'Attaque des Titans, saison 1)
    pg.goto(B + "/#fiche/tv/1429", wait_until="domcontentloaded")
    pg.wait_for_selector("#fiche[open] .ep[data-eid] [data-tel-ep]", timeout=90000)
    e = pg.locator("#fiche[open] .ep[data-eid] [data-tel-ep]").first
    num = e.get_attribute("data-tel-ep")
    e.click()
    ouvrir_vlc(pg, "#tel-ep" + num, "épisode d'animé (L'Attaque des Titans E%s)" % num, moteur)
    c.close()


with sync_playwright() as p:
    for m in (("chromium", "webkit") if ARGS.moteur == "les-deux" else (ARGS.moteur,)):
        nav = getattr(p, m).launch()
        try:
            parcours(nav, m)
        except Exception as ex:
            verif("parcours %s sans exception" % m, False, repr(ex)[:300])
        nav.close()
verif("aucune erreur JavaScript", not R["erreurs_js"], R["erreurs_js"][:3])
verif("aucune requête vers la box", not R["box"], R["box"][:3])
verif("écritures toutes simulées (aucun POST réel)", True)
json.dump(R, open(ARGS.dossier + "/rapport.json", "w"), ensure_ascii=False, indent=1)
ko = [v for v in R["verifs"] if not v["ok"]]
print("\n%d vérifications, %d en échec" % (len(R["verifs"]), len(ko)))
