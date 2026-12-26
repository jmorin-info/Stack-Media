#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pwa-regressions.py : garde-fou (libellés des rubriques sans compteur ni liste : « Avant (2) » → « Avant » ; « Audio : … », liste repliée selon le nombre de langues, ignorée)
 contre les régressions d'affichage (26/12/2026). LECTURE SEULE : garde-fous de pwa_essai_commun, rien vers la box.
Ouvre des fiches comme un toucher depuis l'accueil (window.ouvrirFiche, pas de lien direct) et les écrans principaux, puis vérifie :
  1. l'écran est au repos : plus aucune modification en boucle (une réécriture permanente empêche les rangements de se faire, panne du 25/12 au soir) ;
  2. les repères et boutons présents dans la référence sont toujours là ;
  3. aucune erreur JavaScript.
usage : venv-playwright/bin/python pwa-regressions.py --verifier | --reference     (--reference : enregistre ce qui est à l'écran comme attendu)
code 0 : rien à signaler ; 1 : régression."""
import json, os, re, sys, urllib.parse, urllib.request
sys.path.insert(0, "/srv/media-stack/scripts")
import pwa_essai_commun as C
from playwright.sync_api import sync_playwright

B = os.environ.get("PWA_BASE", "http://127.0.0.1:8480")
COPIE = os.environ.get("PWA_COPIE", "")      # dossier d'une copie de travail : page et scripts servis depuis elle, données du service
SEULE = os.environ.get("PWA_RAPIDE", "")     # « 1 » : Chromium 390 seulement
REF = "/srv/media-stack/scripts/tests/pwa-regressions-reference.json"
FICHES = (("film", "movie", 438631), ("film à plusieurs versions", "movie", 429617), ("série", "tv", 1396), ("série à plusieurs versions", "tv", 46260), ("film pas chez soi", "movie", 429))
VUES = ("accueil", "mediatheque", "calendrier", "ma-liste", "collections", "bilan", "demandes")
REPOS_MAX = 6          # modifications tolérées en 2,5 s une fois l'écran posé (une boucle en fait 40 et plus)
OBS = """s=>{const c=document.querySelector(s);window.__n=0;window.__q={};if(window.__o)window.__o.disconnect();if(!c)return false;
 window.__o=new MutationObserver(L=>{for(const r of L){window.__n++;const t=r.target,k=(t.id?'#'+t.id:t.tagName+'.'+(t.getAttribute&&t.getAttribute('class')||'')).slice(0,60);window.__q[k]=(window.__q[k]||0)+1}});
 window.__o.observe(c,{childList:true,subtree:true,characterData:true});return true}"""
REPERES = """()=>{const f=document.querySelector('#fiche[open]');if(!f)return null;const o=new Set();
 f.querySelectorAll('details>summary').forEach(x=>{const b=x.querySelector('b,h3,h4,.d-lib');{const t=((b||x).childNodes[0].textContent||'').split(':')[0].replace(/\\s*\\(\\d+\\)\\s*$/,'').trim().slice(0,30);if(!/^(Audio|Sous-titres)$/.test(t))o.add('rubrique : '+t)}});
 f.querySelectorAll('[id]').forEach(x=>{if(/^(vi-|d-plus-opt|d-principal|vu-ligne|ms-bloc|mr-|tel-film|f-options|se-)/.test(x.id)&&!/\\d/.test(x.id))o.add('bloc : #'+x.id)});
 if(f.querySelector('.d-plus-ep'))o.add('menu des épisodes');if(f.querySelector('[data-vx-ouvrir]'))o.add('entrée des versions');if(f.querySelector('[data-a="partager"]'))o.add('partager');
 return [...o].filter(x=>x.length>12).sort()}"""


COURS = "série en cours"         # choisies à chaque passage dans « Reprendre » : elles changent, donc comparées à un minimum fixe et non à la référence
MINIMUM = ("menu des épisodes", "entrée des versions", "bloc : #f-options", "bloc : #vu-ligne", "bloc : #d-principal")


def en_cours(n=2):
    """Séries à reprendre du moment (bloc « Épisode suivant », absent des fiches fixes : boucle vue le 26/12)."""
    q = urllib.request.Request("http://127.0.0.1:8480/w/accueil", headers={"X-Essai-Navigateur": "1", "X-Profil": "parent"})
    d = json.loads(urllib.request.urlopen(q, timeout=60).read())
    return tuple(("%s %d" % (COURS, x["tmdb"]), "tv", x["tmdb"]) for x in d.get("reprendre") or [] if x.get("type") == "tv" and x.get("tmdb"))[:n]


def copie(route):
    p = urllib.parse.urlsplit(route.request.url).path
    if p in ("/", "/index.html"):
        return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=open(COPIE + "/page.html", encoding="utf-8").read())
    m = re.match(r"^/([a-z_]+\.js)$", p)
    if m and os.path.exists(COPIE + "/" + m.group(1)):
        return route.fulfill(status=200, content_type="text/javascript; charset=utf-8", body=open(COPIE + "/" + m.group(1), encoding="utf-8").read())
    return route.fallback()


def passe():
    vu, soucis = {}, []
    try:
        cours = en_cours()
    except Exception as e:
        cours, soucis = (), ["séries en cours illisibles : %s" % type(e).__name__]
    if not cours:
        print("  note : aucune série en cours à essayer")
    with sync_playwright() as p:
        for moteur, larg in (("chromium", 390), ("webkit", 390), ("chromium", 1440))[:1 if SEULE else 3]:
            nav = p.webkit.launch() if moteur == "webkit" else p.chromium.launch(args=["--no-sandbox"])
            for nom, genre, tmdb in FICHES + cours + tuple(("écran " + v, None, v) for v in VUES):
                cle = "%s · %s %d" % (nom, moteur, larg)
                c, J = C.nouveau_contexte(nav, moteur, larg, "sombre", profil="parent")
                if COPIE:
                    c.route("**/*", copie)
                pg = c.new_page()
                err = []
                pg.on("pageerror", lambda e: err.append(str(e)[:200]))
                try:
                    pg.goto(B + "/", wait_until="domcontentloaded")
                    pg.wait_for_timeout(3500)
                    if genre:
                        pg.evaluate("([g,t])=>window.ouvrirFiche({type:g,tmdb:t,titre:''})", [genre, tmdb])
                        pg.wait_for_selector("#fiche[open] #f-titre", timeout=30000)
                    elif tmdb != "accueil":
                        pg.evaluate("v=>window.montrerVue(v)", tmdb)
                    pg.wait_for_timeout(6000)
                    if not pg.evaluate(OBS, "#f-corps" if genre else "#vue-" + tmdb):
                        soucis.append(cle + " : écran introuvable")
                        continue
                    pg.wait_for_timeout(2500)
                    n, q = pg.evaluate("()=>[window.__n,Object.entries(window.__q).sort((a,b)=>b[1]-a[1]).slice(0,3)]")
                    if n > REPOS_MAX:
                        soucis.append("%s : jamais au repos, %d modifications en 2,5 s, surtout %s" % (cle, n, q))
                    if genre:
                        R = pg.evaluate(REPERES) or []
                        if nom.startswith(COURS):
                            m = [x for x in MINIMUM if x not in R]
                            if m:
                                soucis.append("%s : manque : %s" % (cle, ", ".join(m)))
                        else:
                            vu[cle] = R
                    soucis += ["%s : erreur JavaScript %s" % (cle, e) for e in err]
                    soucis += ["%s : garde-fou %s" % (cle, e) for e in J.controle()]
                except Exception as e:
                    soucis.append("%s : %s" % (cle, str(e).splitlines()[0][:200]))
                finally:
                    c.close()
            nav.close()
    return vu, soucis


def main():
    mode = sys.argv[1] if len(sys.argv) == 2 else ""
    if mode not in ("--verifier", "--reference"):
        print(__doc__)
        return 2
    vu, soucis = passe()
    if mode == "--reference":
        if not soucis:
            json.dump(vu, open(REF, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    else:
        try:
            ref = json.load(open(REF, encoding="utf-8"))
        except (OSError, ValueError):
            ref, soucis = {}, soucis + ["référence absente ou illisible : " + REF]
        for k, L in ref.items():
            if SEULE and "chromium 390" not in k:
                continue
            m = [x for x in L if x not in vu.get(k, [])]
            if m:
                soucis.append("%s : disparu : %s" % (k, ", ".join(m)))
    for s in soucis:
        print("  RÉGRESSION " + s)
    print("pwa-regressions : %d écran(s) et des séries en cours, %d souci(s)%s" % ((1 if SEULE else 3) * (len(FICHES) + len(VUES)), len(soucis), " ; référence écrite" if mode == "--reference" and not soucis else ""))
    return 1 if soucis else 0


if __name__ == "__main__":
    sys.exit(main())
