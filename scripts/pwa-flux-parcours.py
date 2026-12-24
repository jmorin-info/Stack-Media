#!/usr/bin/env python3
"""Parcours navigateur (Chromium et WebKit, outils/venv-playwright) du chantier pwa-flux-20261223, LECTURE SEULE :
service worker BLOQUÉ, toute écriture simulée (mécanisme de scripts/pwa-bugs-parcours.py : chaque POST reçoit une réponse fausse ;
/w/vus/etat et /w/ma-liste simulés : aucune requête vers la box), aucune lecture réelle lancée (POST /w/mobile/hls simulé).
  1. « Sur ce téléphone » : l'ORIGINAL d'abord (règle de jmorin : jamais de version allégée par défaut) pour un MKV 4K et un MP4 H.264 ;
     la version allégée seulement sous « Autres choix » ; MP4 : « Regarder ici » lit l'original (aucune conversion) ;
  2. « Regarder ici » relancé : reproduction de la vidéo noire du 22/12 19:57 : deux pages (deux onglets / appareils) lancent chacune un flux,
     la première ferme sa fiche -> l'arrêt envoyé doit porter l'identifiant de SON flux (avant : « {} » = arrêter le flux en cours, celui de l'autre).
     Avec --ancien, la page reçoit l'ancien mobile.js (copie d'avant du chantier) pour montrer le défaut.
usage : pwa-flux-parcours.py <dossier de sortie> [--ancien] [--base http://127.0.0.1:8480]"""
import json, os, sys, time, urllib.parse
from playwright.sync_api import sync_playwright

SORTIE = sys.argv[1]
ANCIEN = "--ancien" in sys.argv
BASE = sys.argv[sys.argv.index("--base") + 1] if "--base" in sys.argv else "http://127.0.0.1:8480"
AVANT_JS = "/var/lib/autre-service/sauvegardes/pwa-flux-20261223/app/mobile.js.avant"
UA_IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
os.makedirs(SORTIE, exist_ok=True)
R = {"verifs": [], "simulees": [], "arrets": []}


def verif(nom, cond, detail=""):
    R["verifs"].append({"nom": nom, "ok": bool(cond), "detail": str(detail)[:400]})
    print(("  ok  " if cond else "  ECHEC ") + nom + ("" if cond else " : " + str(detail)[:300]), flush=True)


def aiguilleur(page_id):
    def h(r):
        rq = r.request
        p = urllib.parse.urlsplit(rq.url).path
        if rq.method == "POST":
            R["simulees"].append("POST " + p)
            if p == "/w/mobile/hls":
                fid = (page_id * 32)[:32]
                return r.fulfill(status=200, content_type="application/json",
                                 body=json.dumps({"ok": True, "flux": fid, "lien": "/w/mobile/hls/%s/master.m3u8" % fid, "choix": "essai (simulé)"}))
            if p == "/w/mobile/hls/arret":
                pass   # relevé par c.on("request")
            return r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "message": "Simulé (pwa-flux)."}))
        if p.startswith("/w/mobile/hls/"):
            return r.fulfill(status=404, body="")         # aucun flux réel
        if p.startswith(("/w/tv", "/w/reprendre", "/w/nouveautes", "/w/quota")) or p.startswith("/a/tv/"):
            R["simulees"].append("GET " + p)
            return r.fulfill(status=200, content_type="application/json", body=json.dumps({"items": [], "ok": True}))
        if p == "/w/ma-liste":
            return r.fulfill(status=200, content_type="application/json", body=json.dumps({"items": []}))
        if p == "/w/vus/etat":
            return r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "kodi": False, "connu": False, "attente": [], "terminees": []}))
        if p.startswith("/w/mobile/f/") and rq.method == "GET":
            return r.fulfill(status=204, body="")          # aucun octet de film lu par l'essai
        return r.continue_()
    return h


def contexte(nav, moteur, page_id):
    c = nav.new_context(service_workers="block", viewport={"width": 390, "height": 844}, device_scale_factor=2, user_agent=UA_IOS,
                        is_mobile=moteur == "chromium", has_touch=True, locale="fr-FR")
    c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil');localStorage.setItem('profil','parent')}catch(e){}"
                      "const _cpt=HTMLMediaElement.prototype.canPlayType;HTMLMediaElement.prototype.canPlayType=function(t){return /mpegurl/i.test(t)?'maybe':_cpt.call(this,t)};")
    # les requêtes « keepalive » (envoyées à la fermeture de la fiche) ne passent PAS par c.route (constaté le 23/12 : 2 arrêts partis vers le vrai
    # serveur, sans effet : aucun flux en cours) : l'arrêt est donc intercepté DANS la page (fetch remplacé), relevé, et jamais envoyé
    c.add_init_script("window.__arrets=[];const _f=window.fetch;window.fetch=function(u,o){if(String(u).includes('/w/mobile/hls/arret')){window.__arrets.push(o&&o.body);"
                      "return Promise.resolve(new Response('{\"ok\":true}',{headers:{'Content-Type':'application/json'}}))}return _f.apply(this,arguments)};")
    c.route("**/w/**", aiguilleur(page_id))
    c.route("**/a/**", aiguilleur(page_id))
    if ANCIEN:
        c.route("**/mobile.js*", lambda r: r.fulfill(status=200, content_type="text/javascript", body=open(AVANT_JS, encoding="utf-8").read()))
    return c


def bloc(pg, tmdb):
    pg.goto(BASE + "/#fiche/movie/%d" % tmdb)
    pg.wait_for_selector("#tel-film h4", timeout=60000)
    pg.wait_for_function("(()=>{const e=document.querySelector('#tel-film');return e&&!e.querySelector('.tete [disabled]')})()", timeout=120000)
    return pg.evaluate("""(()=>{const e=document.querySelector('#tel-film');
      const haut=[...e.querySelectorAll('.tete>*, .tete+.bts>*')].map(b=>({t:b.textContent.trim(),prim:b.classList.contains('prim'),a:b.dataset.t||b.tagName}));
      const det=e.querySelector('details.plus');
      return {haut, texte:e.innerText, allegee_hors_repli:[...e.querySelectorAll('[data-t=convertir]')].filter(x=>!det||!det.contains(x)).length,
              allegee_dans_repli:det?det.querySelectorAll('[data-t=convertir]').length:0}})()""")


with sync_playwright() as p:
    for moteur in ("chromium", "webkit"):
        print("== " + moteur + (" (ancien mobile.js)" if ANCIEN else ""))
        nav = getattr(p, moteur).launch()
        if not ANCIEN:
            c = contexte(nav, moteur, "a")
            pg = c.new_page()
            b = bloc(pg, 321612)            # La Belle et la Bête (2017), remux 4K HDR10 MKV 65 Go
            pg.screenshot(path="%s/%s-mkv.png" % (SORTIE, moteur), full_page=False)
            haut = b["haut"]
            verif("%s MKV 4K : 1er bouton = Regarder dans VLC (original, principal)" % moteur, haut and haut[0]["a"] == "vlc" and haut[0]["prim"], haut)
            verif("%s MKV 4K : Télécharger = original dans VLC" % moteur, any("Télécharger dans VLC" in x["t"] for x in haut), haut)
            verif("%s MKV 4K : aucune version allégée hors « Autres choix »" % moteur, b["allegee_hors_repli"] == 0 and "version mobile" not in b["texte"].split("Autres choix")[0].lower(), b["texte"][:300])
            verif("%s MKV 4K : conversion à la volée expliquée, VLC proposé" % moteur, "conversion à la volée" in b["texte"] or "non proposé" in b["texte"], b["texte"][:400])
            b = bloc(pg, 54308)             # L'Odyssée de la vie : MP4 H.264
            pg.screenshot(path="%s/%s-mp4.png" % (SORTIE, moteur), full_page=False)
            verif("%s MP4 H.264 : « Regarder ici » lit l'original en premier" % moteur, b["haut"] and b["haut"][0]["a"] == "ici-orig" and b["haut"][0]["prim"], b["haut"])
            pg.click("#tel-film [data-t=ici-orig]")
            src = pg.eval_on_selector("#f-haut video", "v=>v.getAttribute('src')")
            verif("%s MP4 : la vidéo lit /w/mobile/f/ (original, pas de HLS)" % moteur, src and src.startswith("/w/mobile/f/") and "hls" not in src, src)
            c.close()
        # reproduction de la course : deux pages, deux flux, la première ferme sa fiche
        R["arrets"].clear()
        ca, cb = contexte(nav, moteur, "a"), contexte(nav, moteur, "b")
        pa, pb = ca.new_page(), cb.new_page()
        for pg in (pa, pb):
            bloc(pg, 321612)
        for pg in (pa, pb):
            bt = pg.query_selector("#tel-film [data-t=ici]")
            if not bt:
                pg.click("#tel-film details.plus summary")
                bt = pg.query_selector("#tel-film [data-t=ici]")
            bt.click()
            pg.wait_for_selector("#f-haut.joue", state="attached", timeout=10000)   # la vidéo (flux simulé, 404) peut laisser place au message d'erreur
        pa.evaluate("document.getElementById('fiche').close()")
        time.sleep(1.5)
        corps = pa.evaluate("window.__arrets")
        R["arrets"].append({"page": "a", "corps": corps, "page_b": pb.evaluate("window.__arrets")})
        if ANCIEN:
            verif("%s ANCIEN : la fiche fermée envoie un arrêt SANS identifiant (le serveur coupait le flux de l'autre page)" % moteur, corps == ["{}"], corps)
        else:
            verif("%s : la fiche fermée envoie l'arrêt de SON flux seulement" % moteur, corps == [json.dumps({"flux": "a" * 32}, separators=(",", ":"))], corps)
        ca.close(); cb.close()
        nav.close()
json.dump(R, open(os.path.join(SORTIE, "resultat%s.json" % ("-ancien" if ANCIEN else "")), "w"), ensure_ascii=False, indent=1)
ko = sum(1 for v in R["verifs"] if not v["ok"])
print("%d vérifications, %d en échec ; écritures simulées : %d" % (len(R["verifs"]), ko, len(R["simulees"])))
sys.exit(1 if ko else 0)
