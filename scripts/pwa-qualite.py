# -*- coding: utf-8 -*-
"""pwa-qualite.py (pwa-qualite-20261223) : non-régression de la page « Mes demandes » dans Chromium et WebKit (moteur de Safari, pas l'iOS réel).

Sous-commandes (toutes : service worker BLOQUÉ, écritures simulées par scripts/pwa_essai_commun.py, box et TV bloquées, preuve serveur à la fin) :
  inventaire  chaque vue, feuille et menu ; chaque bouton, lien, ligne et champ : atteignable au toucher (elementFromPoint au centre),
              taille (44 px), nom accessible, contraste ; option --clics : chaque élément est touché et son effet relevé
  retour      ouvrir / fermer chaque vue par le retour du navigateur, Échap, le bouton ; historique cohérent
  etats       chargement lent, vide, erreur 500, hors ligne, profil Enfants par liens directs
  clavier     grandes largeurs : tabulation, focus visible, Échap, raccourcis
  perf        temps jusqu'au premier affichage utile (accueil, fiche), poids, requêtes, images, routes lentes
  garde       contrôle rapide pour la nuit et avant livraison : « tout est touchable » (vues principales, 2 thèmes, 390 et 1440 px,
              Chromium et WebKit) + « retour » ; code de sortie 1 si un défaut est trouvé
usage : outils/venv-playwright/bin/python scripts/pwa-qualite.py <sous-commande> <dossier> [--moteur chromium|webkit|les-deux]
        [--largeurs 390,820,1180,1440] [--themes sombre,clair] [--base http://127.0.0.1:8480] [--clics] [--ecrans a,b]"""
import argparse, json, os, re, sys, time, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pwa_essai_commun as C
from playwright.sync_api import sync_playwright

A = argparse.ArgumentParser()
A.add_argument("mode", choices=("inventaire", "retour", "etats", "clavier", "perf", "garde"))
A.add_argument("dossier")
A.add_argument("--moteur", choices=("chromium", "webkit", "les-deux"), default="les-deux")
A.add_argument("--largeurs", default="")
A.add_argument("--themes", default="sombre,clair")
A.add_argument("--base", default="http://127.0.0.1:8480")
A.add_argument("--clics", action="store_true")
A.add_argument("--ecrans", default="")
A.add_argument("--captures", action="store_true")
ARGS = A.parse_args()
B = ARGS.base.rstrip("/")
OUT = ARGS.dossier
os.makedirs(OUT, exist_ok=True)
MOTEURS = ("chromium", "webkit") if ARGS.moteur == "les-deux" else (ARGS.moteur,)
THEMES = ARGS.themes.split(",")
FILM_BIB, FILM_STREAM, SERIE, FILM_ADULTE = 438631, 429, 1396, 680   # Dune (2021, médiathèque), Le Bon, la Brute et le Truand, Breaking Bad, Pulp Fiction
DEFAUTS = []          # un défaut = dict(vue, largeur, theme, moteur, gravite, quoi, detail)


def defaut(cfg, vue, gravite, quoi, detail=""):
    d = dict(vue=vue, largeur=cfg[2], theme=cfg[1], moteur=cfg[0], gravite=gravite, quoi=quoi, detail=str(detail)[:300])
    DEFAUTS.append(d)
    print("  DÉFAUT [%s] %s %s/%s/%d : %s %s" % (gravite, vue, cfg[0], cfg[1], cfg[2], quoi, str(detail)[:160]), flush=True)


# ------------------------------------------------------------------ mesure dans la page
INVENTAIRE = r"""(opts)=>{
 const SEL='a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=link],[role=tab],[role=menuitem],[role=menuitemradio],[role=switch],[role=checkbox],[role=radio],[role=option],[tabindex]:not([tabindex="-1"])';
 const ouverts=[...document.querySelectorAll('dialog[open]')];
 let racine=document.body;
 if(ouverts.length){const m=ouverts.filter(d=>d.matches(':modal'));racine=(m.length?m:ouverts)[(m.length?m:ouverts).length-1]}
 {const mp=document.getElementById('menu-plus');if(mp&&!mp.hidden&&mp.getBoundingClientRect().height>0&&!ouverts.length)racine=mp}
 if(opts.racine){const r=document.querySelector(opts.racine);if(r)racine=r}
 const lum=c=>{if(!c)return null;const srgb=/^color\(srgb/.test(c);const m=c.replace(/^color\(srgb/,'').match(/[\d.]+/g);if(!m)return null;let [r,g,b,a]=m.map(Number);if(srgb){r*=255;g*=255;b*=255}
   const f=v=>{v/=255;return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4)};return {L:.2126*f(r)+.7152*f(g)+.0722*f(b),a:a===undefined?1:a}};
 const fond=el=>{for(let e=el;e;e=e.parentElement){const s=getComputedStyle(e);if(s.backgroundImage&&s.backgroundImage!=="none"&&!/gradient/.test(s.backgroundImage))return null;const c=lum(s.backgroundColor);if(c&&c.a>.9)return c.L;}
   return document.documentElement.dataset.theme==="clair"||getComputedStyle(document.body).backgroundColor.match(/\d+/g).slice(0,3).every(x=>+x>200)?1:0};
 const cache=el=>{for(let e=el;e&&e!==document;e=e.parentElement){if(e.hidden||e.getAttribute&&e.getAttribute('aria-hidden')==='true'&&e!==document.body)return true;
   if(e.tagName==='DETAILS'&&!e.open&&!(el.tagName==='SUMMARY'&&el.parentElement===e))return true;const s=getComputedStyle(e);if(s.display==='none'||s.visibility==='hidden'||+s.opacity===0)return true}return false};
 const desc=el=>{if(!el)return 'rien';return el.tagName.toLowerCase()+(el.id?'#'+el.id:'')+(typeof el.className==='string'&&el.className?'.'+el.className.trim().split(/\s+/).slice(0,3).join('.'):'')};
 const nom=el=>{let n=el.getAttribute('aria-label')||'';
   if(!n&&el.getAttribute('aria-labelledby'))n=el.getAttribute('aria-labelledby').split(/\s+/).map(i=>(document.getElementById(i)||{}).textContent||'').join(' ');
   if(!n&&el.labels&&el.labels.length)n=[...el.labels].map(l=>l.textContent).join(' ');
   if(!n)n=(el.innerText||el.textContent||'');
   if(!n.trim()){const im=el.querySelector('img[alt]');if(im)n=im.alt}
   if(!n.trim())n=el.getAttribute('title')||el.getAttribute('placeholder')||el.value||'';
   return n.replace(/\s+/g,' ').trim()};
 const interactif=el=>el.matches(SEL);
 const cands=new Set([...racine.querySelectorAll(SEL)]);
 if(opts.lignes!==false)racine.querySelectorAll('div,li,span,img,article,section,p,h2,h3,h4,figure,label').forEach(el=>{
   if(cands.has(el))return;if(getComputedStyle(el).cursor!=='pointer')return;
   if(el.parentElement&&getComputedStyle(el.parentElement).cursor==='pointer')return;
   if(el.closest(SEL))return;if(el.querySelector(SEL))return;cands.add(el)});
 const res=[];const sx=scrollX,sy=scrollY;
 const scrolls=[...document.querySelectorAll('*')].filter(e=>e.scrollTop||e.scrollLeft).map(e=>[e,e.scrollTop,e.scrollLeft]);
 let i=0;
 for(const el of cands){
   if(cache(el))continue;
   let r=el.getBoundingClientRect();if(r.width<1||r.height<1)continue;
   el.scrollIntoView({block:'center',inline:'center',behavior:'instant'});
   r=el.getBoundingClientRect();
   if(getComputedStyle(el).display==='inline'&&el.getClientRects().length>1)r=el.getClientRects()[0];   /* lien sur deux lignes : le centre tombe entre les lignes */
   if(el.tagName==='INPUT'&&el.labels&&el.labels.length){const lr=el.labels[0].getBoundingClientRect();if(lr.width*lr.height>r.width*r.height){var rl=lr}}
   const cx=Math.min(Math.max(r.left+r.width/2,1),innerWidth-2),cy=Math.min(Math.max(r.top+r.height/2,1),innerHeight-2);
   const dans=r.right>0&&r.bottom>0&&r.left<innerWidth&&r.top<innerHeight;
   const hit=document.elementFromPoint(cx,cy);
   let ok=!!hit&&(hit===el||el.contains(hit));
   if(!ok&&hit&&el.tagName==='INPUT'&&el.labels&&[...el.labels].some(l=>l.contains(hit)))ok=true;
   if(!ok&&hit&&hit.tagName==='LABEL'&&hit.control===el)ok=true;
   const s=getComputedStyle(el);let w=r.width,h=r.height;if(typeof rl!=='undefined'&&rl){w=rl.width;h=rl.height;rl=null}
   for(const ps of ['::after','::before']){const a=getComputedStyle(el,ps);if(a&&a.content!=='none'&&a.position==='absolute'&&a.pointerEvents!=='none'){const ia=x=>parseFloat(x)||0;
     w=Math.max(w,r.width-ia(a.left)-ia(a.right));h=Math.max(h,r.height-ia(a.top)-ia(a.bottom))}}
   const enLigne=s.display==='inline'&&el.tagName==='A'&&el.parentElement&&/^(P|LI|SPAN|SMALL|DIV)$/.test(el.parentElement.tagName)&&(el.parentElement.textContent||'').trim().length>(el.textContent||'').trim().length+10;
   let contraste=null;const txt=[...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim())?el:[...el.querySelectorAll('*')].find(x=>[...x.childNodes].some(n=>n.nodeType===3&&n.textContent.trim())&&!cache(x));
   if(txt&&!txt.closest('.fiche-haut,.d-une-img,.vis,#d-une,.tuile')){const c=lum(getComputedStyle(txt).color),f=fond(txt);if(c&&f!==null)contraste=+((Math.max(c.L,f)+.05)/(Math.min(c.L,f)+.05)).toFixed(2)}
   res.push({i:i++,el:desc(el),texte:nom(el).slice(0,60),nom:!!nom(el),w:Math.round(w),h:Math.round(h),dessin:[Math.round(r.width),Math.round(r.height)],enLigne,
     touchable:ok,dans,recouvreur:ok?null:desc(hit)+(hit&&hit.closest('dialog')?' (dans '+desc(hit.closest('dialog'))+')':''),contraste,
     ligne:!interactif(el),desactive:!!el.disabled||el.getAttribute('aria-disabled')==='true',
     cible:el.tagName==='A'?(el.getAttribute('href')||''):''});
   el.dataset.pq=String(i-1);
 }
 scrollTo(sx,sy);scrolls.forEach(([e,t,l])=>{e.scrollTop=t;e.scrollLeft=l});
 const debord=document.documentElement.scrollWidth>innerWidth+1;
 return {racine:desc(racine),n:res.length,elements:res,debord,dialogues:ouverts.map(desc)}}"""

# dernier élément de la page masqué par la barre du bas ? double barre de défilement ? (fond de page qui défile sous une feuille ouverte)
DEFILEMENT = r"""()=>{
 const nav=document.querySelector('nav.vues');const nr=nav?nav.getBoundingClientRect():null;const navBas=nr&&nr.top>innerHeight/2&&getComputedStyle(nav).display!=='none';
 const ouverts=[...document.querySelectorAll('dialog[open]')];
 const out={navBas,navHaut:nr?Math.round(nr.top):null,dialogues:ouverts.length};
 if(!ouverts.length){scrollTo(0,1e7);const el=[...document.querySelectorAll('.vue:not([hidden]) a[href],.vue:not([hidden]) button,.vue:not([hidden]) .tuile')].filter(e=>e.offsetParent&&e.getBoundingClientRect().height>0);
   const d=el[el.length-1];if(d){const r=d.getBoundingClientRect();out.dernier=Math.round(r.bottom);out.masque=navBas&&r.bottom>nr.top+1}scrollTo(0,0)}
 else{const dl=ouverts[ouverts.length-1];const corpsDefile=document.documentElement.scrollHeight>innerHeight+2&&getComputedStyle(document.documentElement).overflowY!=='hidden'&&getComputedStyle(document.body).overflowY!=='hidden';
   const dlDefile=dl.scrollHeight>dl.clientHeight+2;out.fond_defile=corpsDefile;out.dialogue_defile=dlDefile;out.tactile=matchMedia('(pointer:coarse)').matches;out.contient=getComputedStyle(dl).overscrollBehaviorY==='contain';
   const r=dl.getBoundingClientRect();out.dialogue_coupe=r.bottom>innerHeight+1||r.top<-1;
   dl.scrollTop=1e7;const els=[...dl.querySelectorAll('a[href],button,input,summary')].filter(e=>e.offsetParent&&e.getBoundingClientRect().height>0);
   const d=els[els.length-1];if(d){const q=d.getBoundingClientRect();out.dernier_dialogue=Math.round(q.bottom);out.dernier_hors=q.bottom>innerHeight+1}dl.scrollTop=0}
 out.debord=document.documentElement.scrollWidth>innerWidth+1;return out}"""


# ------------------------------------------------------------------ navigation
def attendre(pg, ms):
    pg.wait_for_timeout(ms)


def accueil(pg, j=None):
    pg.goto(B + "/", wait_until="domcontentloaded")
    pg.wait_for_selector("#l-pourtoi .tuile", timeout=45000)
    C.verifier_simulation(pg)
    attendre(pg, 1500)


def escape_tout(pg):
    for _ in range(4):
        if not pg.evaluate("()=>document.querySelectorAll('dialog[open]').length||!(document.getElementById('menu-plus')||{hidden:true}).hidden"):
            break
        pg.keyboard.press("Escape")
        attendre(pg, 350)


def ouvrir_fiche(pg, genre, tmdb, sel="#fiche[open] #f-titre"):
    """Comme un toucher sur une affiche (window.ouvrirFiche, sans entrée d'historique d'ancre) ; le lien direct #fiche/… est essayé à part."""
    pg.evaluate("([g,t])=>window.ouvrirFiche({type:g,tmdb:t,titre:''})", [genre, tmdb])
    pg.wait_for_selector(sel, timeout=45000)
    attendre(pg, 2500)


def ouvrir_replis(pg):
    pg.evaluate("()=>document.querySelectorAll('#fiche[open] details').forEach(d=>d.open=true)")
    attendre(pg, 1200)
    pg.evaluate("()=>document.querySelectorAll('#fiche[open] details').forEach(d=>d.open=true)")   # replis ajoutés au premier passage (Autres choix…)
    attendre(pg, 800)


def vue(pg, v):
    pg.evaluate("""v=>{const a=document.querySelector('nav.vues a[data-v="'+v+'"]');if(a&&a.offsetParent){a.click();return}
      const p=document.getElementById('onglet-plus');if(p&&p.offsetParent){p.click();setTimeout(()=>{const m=document.querySelector('#menu-plus a[data-mv="'+v+'"],#menu-plus a[data-v="'+v+'"],#menu-plus a[href="#'+v+'"]');if(m)m.click()},400);return}
      location.hash='#'+v}""", v)
    attendre(pg, 3000)


def ecrans(pg, grand):
    """-> liste (nom, fonction d'ouverture). Chaque fonction part de l'accueil fraîchement chargé."""
    def recherche():
        pg.click("#d-loupe"); attendre(pg, 500); pg.fill("#q", "dune"); attendre(pg, 3500)

    def assistant():
        pg.click("#d-loupe"); attendre(pg, 600)

    def plus():
        pg.click("#onglet-plus"); attendre(pg, 700)

    def profil():
        pg.click("#d-avatar"); attendre(pg, 700)

    def fiche_bib():
        ouvrir_fiche(pg, "movie", FILM_BIB, "#tel-film .tete"); ouvrir_replis(pg)

    def fiche_stream():
        ouvrir_fiche(pg, "movie", FILM_STREAM); ouvrir_replis(pg)

    def serie():
        ouvrir_fiche(pg, "tv", SERIE, ".ep[data-eid]"); ouvrir_replis(pg)

    def episode_menu():
        ouvrir_fiche(pg, "tv", SERIE, ".ep[data-eid]")
        pg.locator('.ep[data-ep="2"] .d-plus-ep').first.click(); attendre(pg, 900)

    def episode_detail():
        ouvrir_fiche(pg, "tv", SERIE, ".ep[data-eid]")
        b = pg.locator(".ep[data-ep='1'] [data-tel-ep]").first
        if b.count():
            b.click()
        else:
            pg.locator(".ep[data-ep='1'] .t, .ep[data-ep='1'] h4").first.click()
        attendre(pg, 2500); ouvrir_replis(pg)

    def versions():
        ouvrir_fiche(pg, "movie", FILM_BIB, "#tel-film .tete"); ouvrir_replis(pg)
        b = pg.locator("[data-vx-ouvrir]").first
        b.scroll_into_view_if_needed(); b.click(); attendre(pg, 2000)

    def vu_menu():
        ouvrir_fiche(pg, "movie", FILM_BIB, "#tel-film .tete")
        pg.locator("#vu-ligne").first.click(); attendre(pg, 900)

    def telecommande():
        pg.click("#tv-pastille"); attendre(pg, 1800)

    def notes():   # Plus › Mes notes (sur PC : appel direct, comme le lien de Gardés et Bilan)
        if pg.locator("#onglet-plus").is_visible():
            pg.click("#onglet-plus"); attendre(pg, 500); pg.click("#menu-plus [data-vu-mn]")
        else:
            pg.evaluate("()=>window.ouvrirMesNotes()")
        attendre(pg, 2500)

    def reglages():
        pg.evaluate("()=>window.designReglages()"); attendre(pg, 900)

    def aide():
        pg.evaluate("()=>window.ouvrirAide('pas')"); attendre(pg, 1000)

    def encours():
        d = pg.locator("#l-encours .d-ouvrir").first
        if not d.count():
            raise LookupError("aucune demande en cours")
        d.click(); attendre(pg, 900)

    L = [("accueil", lambda: None), ("recherche", recherche), ("assistant", assistant), ("plus", plus), ("profil", profil),
         ("fiche-film", fiche_bib), ("fiche-streaming", fiche_stream), ("fiche-serie", serie), ("episode-menu", episode_menu),
         ("episode-detail", episode_detail), ("choisir-version", versions), ("menu-vu-note", vu_menu), ("telecommande", telecommande),
         ("ma-liste", lambda: vue(pg, "ma-liste")), ("calendrier", lambda: vue(pg, "calendrier")), ("collections", lambda: vue(pg, "collections")),
         ("gardes", lambda: vue(pg, "gardes")), ("bilan", lambda: vue(pg, "bilan")), ("mes-notes", notes), ("reglages", reglages), ("aide", aide),
         ("en-cours", encours)]
    if ARGS.ecrans:
        garder = ARGS.ecrans.split(",")
        L = [x for x in L if x[0] in garder]
    return L


def largeurs(defaut):
    return [int(x) for x in (ARGS.largeurs or defaut).split(",")]


# ------------------------------------------------------------------ inventaire
def analyser(cfg, nom, r, rapport):
    for e in r["elements"]:
        if not e["dans"]:
            defaut(cfg, nom, "moyenne", "élément hors de l'écran même après défilement", e["el"] + " « " + e["texte"] + " »")
        elif not e["touchable"]:
            defaut(cfg, nom, "grave", "élément recouvert : le toucher n'arrive pas", "%s « %s » recouvert par %s" % (e["el"], e["texte"], e["recouvreur"]))
        if not e["nom"] and not e["ligne"]:
            defaut(cfg, nom, "moyenne", "sans nom accessible", e["el"])
        if (e["w"] < 44 or e["h"] < 44) and not e["enLigne"] and not e["desactive"]:
            if min(e["w"], e["h"]) < 32:
                defaut(cfg, nom, "faible", "cible tactile petite (< 32 px)", "%s « %s » %dx%d" % (e["el"], e["texte"], e["w"], e["h"]))
            else:
                rapport.setdefault("cibles_32_44", []).append("%s « %s » %dx%d" % (e["el"], e["texte"], e["w"], e["h"]))
        if e["contraste"] is not None and e["contraste"] < 4.5 and not e["desactive"]:
            defaut(cfg, nom, "moyenne" if e["contraste"] < 3 else "faible", "contraste insuffisant", "%s « %s » %.2f:1" % (e["el"], e["texte"], e["contraste"]))
    if r["debord"]:
        defaut(cfg, nom, "moyenne", "défilement horizontal de la page", "")


EFFET_AVANT = r"""()=>{window.__pqMut=0;if(window.__pqObs)window.__pqObs.disconnect();window.__pqObs=new MutationObserver(m=>{window.__pqMut+=m.length});
 window.__pqObs.observe(document.body,{subtree:true,childList:true,attributes:true,characterData:true});
 return {hash:location.hash,dlg:[...document.querySelectorAll('dialog[open]')].map(d=>d.id).join(','),sy:scrollY,act:document.activeElement&&document.activeElement.outerHTML.slice(0,60),
   plus:!(document.getElementById('menu-plus')||{hidden:true}).hidden,vue:document.body.dataset.vue}}"""
EFFET_APRES = r"""()=>({mut:window.__pqMut,hash:location.hash,dlg:[...document.querySelectorAll('dialog[open]')].map(d=>d.id).join(','),sy:scrollY,
 act:document.activeElement&&document.activeElement.outerHTML.slice(0,60),plus:!(document.getElementById('menu-plus')||{hidden:true}).hidden,vue:document.body.dataset.vue,
 url:location.href})"""


def essai_clics(pg, cfg, nom, r, ouvrir, J, rapport):
    """Touche chaque élément et relève un effet (requête simulée, navigation, couche, changement du DOM). Rouvre l'écran après chaque effet."""
    sans_effet = []
    elements = [e for e in r["elements"] if e["touchable"] and e["dans"] and not e["desactive"]]
    # éléments du même genre (tuiles d'une rangée, épisodes…) : les 3 premiers suffisent à prouver l'effet du toucher
    vus_sig = {}
    for e in elements:
        sig = re.sub(r"\d+", "#", e["el"])
        if "." not in sig and "#" not in sig:
            sig += "|" + e["texte"]     # bouton ou lien sans classe : chaque libellé compte
        vus_sig[sig] = vus_sig.get(sig, 0) + 1
        e["_saute"] = vus_sig[sig] > 3
    elements = [e for e in elements if not e.pop("_saute")]
    carte = {}

    def remarquer():   # repose les marques data-pq ; l'écran rouvert peut différer (repli ouvert…) : on retrouve chaque élément par son genre et son libellé
        r2 = pg.evaluate(INVENTAIRE, {"lignes": True})
        carte.clear()
        for x in r2["elements"]:
            carte.setdefault((x["el"], x["texte"]), x["i"])
    DLG = "()=>[...document.querySelectorAll('dialog[open]')].map(d=>d.id||d.className).join(',')+'|'+!!(document.getElementById('menu-plus')&&!document.getElementById('menu-plus').hidden)"
    base_dlg = pg.evaluate(DLG)
    for e in elements:
        if pg.evaluate(DLG) != base_dlg:   # une couche s'est ouverte après coup (télécommande après « Lire sur la TV »…) : on rouvre l'écran
            pg.context.clear_cookies(); accueil(pg); ouvrir(); remarquer()
        if e["cible"] and not e["cible"].startswith(("#", "/", "http", "javascript")) or e["cible"].startswith(("vlc", "infuse")):
            continue     # schéma d'application (vlc-x-callback, infuse) : vérifié par l'adresse, pas lancé
        if e["cible"].startswith("http") and urllib.parse.urlsplit(e["cible"]).netloc != urllib.parse.urlsplit(B).netloc:
            continue     # lien vers une autre application (Ombi…) : pas suivi
        if C.BLOQUES.match(urllib.parse.urlsplit(e["cible"]).path or ""):
            rapport.setdefault("liens_fichier", []).append("%s « %s »" % (e["el"], e["texte"]))
            continue     # lien vers un fichier ou un flux : vérifié par l'adresse (inventaire), jamais suivi (pwa-qualite-20261223)
        loc = pg.locator('[data-pq="%d"]' % (carte.get((e["el"], e["texte"]), -1) if carte else e["i"]))
        if not loc.count():
            continue
        avant = pg.evaluate(EFFET_AVANT)
        n0 = len(J.simulees) + len(J.reelles) + len(J.bloquees)
        try:
            # un toucher précédent sur un résumé a pu refermer le repli qui contient l'élément : on le rouvre, comme le ferait le doigt
            loc.first.evaluate("e=>{let d=e.closest('details');while(d){if(!d.open)d.open=true;d=d.parentElement&&d.parentElement.closest('details')}}")
            loc.first.scroll_into_view_if_needed(timeout=2000)
            if cfg[2] < 700:
                loc.first.tap(timeout=2500)
            else:
                loc.first.click(timeout=2500)
        except Exception as ex:
            # l'écran a pu changer sous l'effet du toucher précédent (bloc remplacé, repli refermé) : seul un élément visible que le doigt
            # n'atteint pas est un défaut ; sinon l'élément est compté « non touché » (l'inventaire elementFromPoint l'a déjà vérifié)
            try:
                vu = loc.first.evaluate("e=>{if(!e.isConnected||!e.getClientRects().length||e.closest('details:not([open])>:not(summary)'))return 'cache';const r=e.getBoundingClientRect();const t=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);return (t===e||e.contains(t)||(t&&t.closest('label')&&t.closest('label').contains(e)))?'atteint':'recouvert par '+(t?(t.tagName+'#'+t.id+'.'+t.className).slice(0,60)+' dans '+((t.closest('dialog,[id]')||{}).id||''):'rien')}")
            except Exception:
                vu = "cache"
            if vu.startswith("recouvert"):
                defaut(cfg, nom, "grave", "toucher impossible : recouvert au moment du toucher", "%s « %s » : %s" % (e["el"], e["texte"], vu))
            else:
                rapport.setdefault("non_touches", []).append("%s « %s » (%s)" % (e["el"], e["texte"], vu))
            continue
        attendre(pg, 700)
        apres = pg.evaluate(EFFET_APRES)
        req = len(J.simulees) + len(J.reelles) + len(J.bloquees) - n0
        change = req or apres["mut"] or any(apres[k] != avant[k] for k in ("hash", "dlg", "sy", "act", "plus", "vue"))
        if not change:
            sans_effet.append("%s « %s »" % (e["el"], e["texte"]))
        if not apres["url"].startswith(B):
            defaut(cfg, nom, "grave", "un toucher quitte la page", "%s « %s » -> %s" % (e["el"], e["texte"], apres["url"][:80]))
        if req or any(apres[k] != avant[k] for k in ("hash", "dlg", "plus", "vue")) or not apres["url"].startswith(B):
            pg.context.clear_cookies()   # un toucher sur « Enfants » pose le cookie de profil : on repart du profil Parent
            accueil(pg)
            ouvrir()
            remarquer()
    pg.context.clear_cookies()
    rapport["sans_effet"] = sans_effet
    for x in sans_effet:
        if not any(k in x for k in ("input", "summary", "textarea", "select")):
            defaut(cfg, nom, "faible", "toucher sans effet visible", x)


def mode_inventaire(p):
    total = 0
    R = {}
    for mo in MOTEURS:
        nav = p.webkit.launch() if mo == "webkit" else p.chromium.launch(args=["--no-sandbox"])
        for th in THEMES:
            for lg in largeurs("390,820,1180,1440"):
                cfg = (mo, th, lg)
                cle = "%s-%s-%d" % cfg
                c, J = C.nouveau_contexte(nav, mo, lg, th, base=B)
                pg = c.new_page()
                js = []
                pg.on("pageerror", lambda e: js.append(str(e)[:200]))
                for nom, ouvrir in ecrans(pg, lg >= 900):
                    rap = {}
                    try:
                        accueil(pg)
                        ouvrir()
                        r = pg.evaluate(INVENTAIRE, {"lignes": True})
                    except LookupError as ex:
                        R["%s/%s" % (cle, nom)] = {"saute": str(ex)}
                        continue
                    except Exception as ex:
                        defaut(cfg, nom, "grave", "écran impossible à ouvrir", str(ex).splitlines()[0][:200])
                        continue
                    total += r["n"]
                    analyser(cfg, nom, r, rap)
                    try:
                        dfl = pg.evaluate(DEFILEMENT)
                        rap["defilement"] = dfl
                        if dfl.get("masque"):
                            defaut(cfg, nom, "moyenne", "dernier élément caché sous la barre du bas", dfl)
                        # au doigt, la page ne doit pas défiler sous la feuille ; à la souris (PC), seul l'enchaînement compte (overscroll-behavior)
                        if dfl.get("fond_defile") and dfl.get("dialogue_defile") and (dfl.get("tactile") or not dfl.get("contient")):
                            defaut(cfg, nom, "faible", "double défilement : la page défile sous la feuille ouverte", "")
                        if dfl.get("dialogue_coupe") or dfl.get("dernier_hors"):
                            defaut(cfg, nom, "moyenne", "feuille coupée : le bas n'est pas atteignable", dfl)
                    except Exception as ex:
                        rap["defilement"] = str(ex)[:100]
                    if ARGS.captures:
                        pg.screenshot(path="%s/%s-%s.png" % (OUT, cle, nom))
                    if ARGS.clics and lg in (390, 1440) and th == "sombre":
                        try:
                            essai_clics(pg, cfg, nom, r, ouvrir, J, rap)
                        except Exception as ex:
                            rap["clics_erreur"] = str(ex)[:200]
                    rap.update(n=r["n"], racine=r["racine"], elements=r["elements"])
                    R["%s/%s" % (cle, nom)] = rap
                if js:
                    for x in sorted(set(js)):
                        defaut(cfg, "page", "moyenne", "erreur JavaScript", x)
                R[cle + "/journal"] = {"reelles": len(J.reelles), "simulees": sorted(set(J.simulees)), "bloquees": sorted(set(J.bloquees)), "fautes": J.controle()}
                for x in J.controle():
                    defaut(cfg, "sécurité", "grave", "garde-fou d'essai", x)
                c.close()
                print("fini", cle, "éléments cumulés :", total, flush=True)
        nav.close()
    return {"elements_testes": total, "ecrans": R}


# ------------------------------------------------------------------ retour
def etat(pg):
    return pg.evaluate("""()=>({url:location.href,vue:document.body.dataset.vue,dlg:[...document.querySelectorAll('dialog[open]')].map(d=>d.id||d.className).join(','),
      plus:!(document.getElementById('menu-plus')||{hidden:true}).hidden,rech:!!document.querySelector('body.d-recherche, #d-panneau:not([hidden]) #q, .d-rech-ouverte'),
      hl:history.length})""")


def mode_retour(p, rapide=False):
    R = {}
    for mo in MOTEURS:
        nav = p.webkit.launch() if mo == "webkit" else p.chromium.launch(args=["--no-sandbox"])
        for th in (THEMES[:1] if not rapide else THEMES):
            for lg in largeurs("390,1440"):
                cfg = (mo, th, lg)
                c, J = C.nouveau_contexte(nav, mo, lg, th, base=B)
                pg = c.new_page()
                L = [x for x in ecrans(pg, lg >= 900) if x[0] not in ("accueil", "ma-liste", "calendrier", "collections", "gardes", "bilan")]
                for nom, ouvrir in L:
                    res = {}
                    try:
                        pg.goto("about:blank")
                        accueil(pg)
                        if nom == "en-cours":   # pwa-suite-20261224 (barre du bas) : les demandes en cours sont sous Plus › Demandes (préparation, avant l'état de référence)
                            vue(pg, "demandes")
                        base = etat(pg)
                        ouvrir()
                        ouvert = etat(pg)
                        if ouvert == base:
                            res["note"] = "rien d'ouvert"
                        # 1) retour du navigateur : ferme la couche du dessus, reste sur la page et la vue
                        pg.go_back(); attendre(pg, 900)
                        e1 = etat(pg)
                        res["apres_retour"] = e1
                        if not e1["url"].startswith(B):
                            defaut(cfg, nom, "grave", "le retour quitte la page au lieu de fermer", ouvert)
                        else:
                            if nom.startswith(("episode-menu", "choisir-version", "menu-vu")):
                                if e1["dlg"] == ouvert["dlg"] and not e1["dlg"] == "fiche":
                                    defaut(cfg, nom, "grave", "le retour ne ferme pas la couche du dessus", e1)
                                if "fiche" not in e1["dlg"]:
                                    defaut(cfg, nom, "moyenne", "le retour ferme aussi la fiche (deux couches d'un coup)", e1)
                            elif e1["dlg"] or e1["plus"]:
                                defaut(cfg, nom, "grave", "le retour ne ferme pas", e1)
                            if e1["vue"] != base["vue"]:
                                defaut(cfg, nom, "grave", "le retour change de vue", "%s -> %s" % (base["vue"], e1["vue"]))
                        # 2) fermer par Échap puis retour : doit quitter la page (pas d'entrée d'historique orpheline)
                        escape_tout(pg)
                        pg.goto("about:blank")   # historique propre : la couche laissée ouverte au 1) avait sa propre entrée
                        accueil(pg)
                        if nom == "en-cours":   # lot « erreurs et mots » (26/12) : même préparation qu'au 1), sinon le bouton cherché est dans une vue cachée (4 « essai de retour impossible »)
                            vue(pg, "demandes")
                        ouvrir()
                        escape_tout(pg)
                        pg.evaluate("()=>{const p=document.getElementById('d-annuler');if(p&&p.offsetParent)p.click()}"); attendre(pg, 400)
                        e2 = etat(pg)
                        if e2["dlg"] or e2["plus"]:
                            defaut(cfg, nom, "moyenne", "Échap ne ferme pas", e2)
                        pg.go_back(); attendre(pg, 900)
                        e3 = etat(pg)
                        res["echap_puis_retour"] = e3
                        if nom == "en-cours":   # la vue Demandes a sa propre entrée d'historique : après fermeture, le retour ramène à l'accueil (une fois), sans quitter la page
                            if not e3["url"].startswith(B) or e3["vue"] == "demandes" or e3["dlg"]:
                                defaut(cfg, nom, "moyenne", "historique désynchronisé : après fermeture, le retour ne ramène pas de Demandes à l'accueil", e3)
                        elif e3["url"].startswith(B):
                            defaut(cfg, nom, "moyenne", "historique désynchronisé : après fermeture, le retour reste sur la page (il faut appuyer deux fois)", e3)
                    except Exception as ex:
                        if "aucune demande en cours" in str(ex):   # rien à ouvrir ce jour-là : non essayé, pas un défaut
                            res["note"] = "non essayé : aucune demande en cours"
                        else:
                            defaut(cfg, nom, "moyenne", "essai de retour impossible", str(ex).splitlines()[0][:200])
                    res["ouvert"] = locals().get("ouvert")
                    R["%s-%s-%d/%s" % (mo, th, lg, nom)] = res
                # fermeture groupée (pwa-qualite-20261223) : menu « … » et fiche fermés dans le même instant (une action qui ferme tout) ;
                # Safari ne fait qu'un retour pour deux history.back() de suite : il restait une entrée, il fallait deux « retour »
                try:
                    pg.goto("about:blank"); accueil(pg)
                    ouvrir_fiche(pg, "tv", SERIE, ".ep[data-eid]")
                    pg.locator('.ep[data-ep="2"] .d-plus-ep').first.click(); attendre(pg, 900)
                    pg.evaluate("()=>{[...document.querySelectorAll('dialog[open]')].reverse().forEach(d=>d.close())}"); attendre(pg, 700)
                    pg.go_back(); attendre(pg, 900); e = etat(pg)
                    R["%s-%s-%d/fermeture-groupee" % cfg] = e
                    if e["url"].startswith(B):
                        defaut(cfg, "episode-menu", "moyenne", "fermeture groupée (menu et fiche) : il faut deux « retour » pour quitter", e)
                except Exception as ex:
                    defaut(cfg, "episode-menu", "moyenne", "essai de fermeture groupée impossible", str(ex).splitlines()[0][:200])
                # enchaînements réels : Plus › Gardés, Plus › Bilan, fiche › menu « … » › retour › retour
                try:
                    pg.goto("about:blank"); accueil(pg)
                    vue(pg, "gardes")
                    if pg.evaluate("()=>document.body.dataset.vue") != "gardes":
                        defaut(cfg, "plus-gardes", "grave", "Plus › Gardés n'affiche pas Gardés", pg.evaluate("()=>document.body.dataset.vue"))
                    pg.go_back(); attendre(pg, 900)
                    R["%s-%s-%d/plus-gardes-retour" % cfg] = etat(pg)
                    pg.goto("about:blank"); accueil(pg)
                    ouvrir_fiche(pg, "tv", SERIE, ".ep[data-eid]")
                    pg.locator('.ep[data-ep="2"] .d-plus-ep').first.click(); attendre(pg, 900)
                    pg.go_back(); attendre(pg, 900); a = etat(pg)
                    pg.go_back(); attendre(pg, 900); b = etat(pg)
                    R["%s-%s-%d/fiche-menu-retour-retour" % cfg] = [a, b]
                    if "fiche" not in a["dlg"]:
                        defaut(cfg, "episode-menu", "grave", "retour : le menu « … » et la fiche se ferment ensemble", a)
                    if b["url"].startswith(B) and b["dlg"]:
                        defaut(cfg, "fiche-serie", "grave", "second retour : la fiche reste ouverte", b)
                    # fiche ouverte depuis la fiche (titre de saga / « Plus comme ça ») : un retour revient à la première
                    pg.goto("about:blank"); accueil(pg)
                    pg.click("#l-pourtoi .tuile .vis"); pg.wait_for_selector("#fiche[open] #f-titre", timeout=30000); attendre(pg, 1200)
                    pg.go_back(); attendre(pg, 900); e = etat(pg)
                    if e["dlg"] or not e["url"].startswith(B):
                        defaut(cfg, "fiche", "grave", "retour depuis une fiche ouverte par une affiche", e)
                    # deux fiches successives par lien : retour ferme, ne rouvre pas l'ancienne
                    pg.goto("about:blank"); accueil(pg)
                    ouvrir_fiche(pg, "movie", FILM_BIB, "#tel-film .tete"); pg.keyboard.press("Escape"); attendre(pg, 500)
                    ouvrir_fiche(pg, "movie", FILM_STREAM); pg.go_back(); attendre(pg, 1200); e = etat(pg)
                    R["%s-%s-%d/deux-fiches" % cfg] = e
                    if e["url"].startswith(B) and e["dlg"]:
                        defaut(cfg, "fiche", "grave", "après deux fiches, le retour rouvre ou laisse une fiche", e)
                except Exception as ex:
                    defaut(cfg, "enchainements", "moyenne", "essai impossible", str(ex).splitlines()[0][:200])
                for x in J.controle():
                    defaut(cfg, "sécurité", "grave", "garde-fou d'essai", x)
                c.close()
        nav.close()
    return R


# ------------------------------------------------------------------ états
def mode_etats(p):
    R = {}
    for mo in MOTEURS:
        nav = p.webkit.launch() if mo == "webkit" else p.chromium.launch(args=["--no-sandbox"])
        lg = 390
        cfg = (mo, "sombre", lg)
        # chargement lent : squelettes visibles, rien de cassé
        # le délai est posé dans la page (fetch retardé de 5 s) : un time.sleep dans l'aiguilleur bloquerait tout l'essai, pas seulement la réponse
        c, J = C.nouveau_contexte(nav, mo, lg, base=B)
        c.add_init_script("""(()=>{const f=window.fetch;window.fetch=function(u,o){const s=String(u&&u.url||u);
          if(/\\/w\\/(vitrine|demandes|pour-toi|vue)(\\?|$)/.test(s))return new Promise(r=>setTimeout(r,5000)).then(()=>f.call(this,u,o));return f.apply(this,arguments)}})()""")
        pg = c.new_page(); js = []; pg.on("pageerror", lambda e: js.append(str(e)[:200]))
        pg.goto(B + "/", wait_until="domcontentloaded"); attendre(pg, 1500)
        R[mo + "/lent"] = pg.evaluate("()=>({squelettes:document.querySelectorAll('.squelette,.sq,[class*=squel]').length,texte:document.body.innerText.slice(0,200)})")
        if not R[mo + "/lent"]["squelettes"]:
            defaut(cfg, "accueil", "faible", "chargement lent : aucun squelette visible", R[mo + "/lent"]["texte"][:120])
        c.close()
        # erreur 500 partout, puis hors ligne
        for panne in (500, "horsligne"):
            c, J = C.nouveau_contexte(nav, mo, lg, base=B, panne={"*": panne})
            pg = c.new_page(); js = []; pg.on("pageerror", lambda e: js.append(str(e)[:200]))
            pg.goto(B + "/", wait_until="domcontentloaded"); attendre(pg, 6000)
            r = pg.evaluate(INVENTAIRE, {"lignes": False})
            info = pg.evaluate("""()=>({bandeau:[...document.querySelectorAll('[role=alert],.bandeau,.hors-ligne,#d-hors,.injoignable')].filter(e=>e.offsetParent).map(e=>e.innerText.slice(0,120)),
               reessayer:[...document.querySelectorAll('button')].filter(b=>/r[ée]essayer/i.test(b.innerText)&&b.offsetParent).length,texte:document.body.innerText.slice(0,300)})""")
            R["%s/panne-%s" % (mo, panne)] = dict(info, js=js)
            if not info["reessayer"]:
                defaut(cfg, "accueil", "moyenne", "panne %s : pas de bouton Réessayer visible" % panne, info["texte"][:150])
            for e in r["elements"]:
                if e["dans"] and not e["touchable"]:
                    defaut(cfg, "accueil (panne %s)" % panne, "grave", "élément recouvert", "%s « %s » par %s" % (e["el"], e["texte"], e["recouvreur"]))
            for x in js:
                defaut(cfg, "accueil (panne %s)" % panne, "moyenne", "erreur JavaScript", x)
            # une fiche en panne
            try:
                pg.evaluate("location.hash='#fiche/movie/%d'" % FILM_BIB); attendre(pg, 4000)
                R["%s/panne-%s-fiche" % (mo, panne)] = pg.evaluate("()=>({fiche:!!document.querySelector('#fiche[open]'),texte:(document.querySelector('#fiche')||{innerText:''}).innerText.slice(0,200)})")
            except Exception as ex:
                R["%s/panne-%s-fiche" % (mo, panne)] = str(ex)[:100]
            c.close()
        # vide : Ma liste vide, rien à noter
        c, J = C.nouveau_contexte(nav, mo, lg, base=B)
        c.route("**/w/ma-liste*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"items":[]}'))
        pg = c.new_page(); accueil(pg); vue(pg, "ma-liste")
        R[mo + "/ma-liste-vide"] = pg.evaluate("()=>(document.getElementById('vue-ma-liste')||{innerText:''}).innerText.slice(0,200)")
        if not R[mo + "/ma-liste-vide"].strip():
            defaut(cfg, "ma-liste", "faible", "Ma liste vide : écran blanc sans explication", "")
        c.close()
        # profil Enfants : ce qui doit être masqué l'est-il, y compris par lien direct ?
        c, J = C.nouveau_contexte(nav, mo, lg, base=B, profil="enfants")
        c.add_cookies([{"name": "profil", "value": "enfants", "url": B}])
        pg = c.new_page(); js = []; pg.on("pageerror", lambda e: js.append(str(e)[:200]))
        accueil(pg)
        cfgE = (mo, "enfants", lg)
        for h in ("#bilan", "#gardes"):
            pg.evaluate("h=>{location.hash=h}", h); attendre(pg, 1500)
            v = pg.evaluate("()=>document.body.dataset.vue")
            if v in ("bilan", "gardes"):
                defaut(cfgE, h, "grave", "profil Enfants : vue réservée ouverte par lien direct", v)
        pg.evaluate("location.hash='#mes-notes'"); attendre(pg, 1500)
        pg.evaluate("h=>{location.hash=h}", "#fiche/movie/%d" % FILM_ADULTE); attendre(pg, 4000)
        f = pg.evaluate("()=>({ouverte:!!document.querySelector('#fiche[open]'),texte:(document.querySelector('#fiche[open]')||{innerText:''}).innerText.slice(0,200)})")
        R[mo + "/enfants-fiche-adulte"] = f
        if f["ouverte"] and any(k in f["texte"] for k in ("Demander", "Lire sur la TV", "Regarder")):
            defaut(cfgE, "fiche", "grave", "profil Enfants : fiche « grands » utilisable par lien direct", f["texte"][:150])
        escape_tout(pg)
        ouvrir_fiche(pg, "movie", 862, "#fiche[open] #f-titre")   # Toy Story : autorisé
        ouvrir_replis(pg)
        # actions seulement (boutons, liens) : « Meilleure qualité : lecture directe du fichier original… » est un texte d'explication
        txt = pg.evaluate("()=>[...document.querySelectorAll('#fiche[open] button,#fiche[open] a,#fiche[open] [role=button]')].filter(e=>e.getClientRects().length).map(e=>e.innerText).join(' | ')")
        interdits = [k for k in ("Supprimer", "Choisir la version", "Meilleure qualité", "Marquer vu", "Protéger du ménage") if k in txt]
        R[mo + "/enfants-fiche-ok"] = interdits
        if interdits:
            defaut(cfgE, "fiche", "grave", "profil Enfants : actions réservées visibles", interdits)
        escape_tout(pg)
        # entrées réellement affichées : barre de navigation, puis menu « Plus » ouvert s'il existe pour ce profil
        vis = pg.evaluate("()=>[...document.querySelectorAll('nav.vues a')].filter(a=>a.getClientRects().length).map(a=>a.innerText.trim())")
        plus = pg.query_selector("nav.vues .onglet-plus")
        if plus and plus.is_visible():
            plus.click(); attendre(pg, 600)
            vis += pg.evaluate("()=>[...document.querySelectorAll('#menu-plus a,#menu-plus button')].filter(a=>a.getClientRects().length).map(a=>a.innerText.trim())")
            escape_tout(pg)
        R[mo + "/enfants-nav"] = vis
        for k in ("Gardés", "Bilan"):
            if any(k in x for x in vis):
                defaut(cfgE, "navigation", "moyenne", "profil Enfants : entrée réservée visible", k)
        for x in js:
            defaut(cfgE, "page", "moyenne", "erreur JavaScript", x)
        for x in J.controle():
            defaut(cfgE, "sécurité", "grave", "garde-fou d'essai", x)
        c.close()
        nav.close()
    return R


# ------------------------------------------------------------------ clavier
def mode_clavier(p):
    R = {}
    for mo in MOTEURS:
        nav = p.webkit.launch() if mo == "webkit" else p.chromium.launch(args=["--no-sandbox"])
        for lg in largeurs("1180,1440"):
            cfg = (mo, "sombre", lg)
            c, J = C.nouveau_contexte(nav, mo, lg, base=B)
            pg = c.new_page(); accueil(pg)
            pg.mouse.click(5, 300)
            suite, invisibles, sans_focus = [], [], []
            for i in range(45):
                pg.keyboard.press("Tab"); attendre(pg, 60)
                f = pg.evaluate("""()=>{const e=document.activeElement;if(!e||e===document.body)return null;const r=e.getBoundingClientRect();const s=getComputedStyle(e);
                   const vis=r.width>0&&r.height>0&&s.visibility!=='hidden';
                   const anneau=(s.outlineStyle!=='none'&&parseFloat(s.outlineWidth)>0)||(s.boxShadow&&s.boxShadow!=='none');
                   return {el:e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+'.'+String(e.className).slice(0,25),t:(e.innerText||e.getAttribute('aria-label')||'').trim().slice(0,30),
                     vis,dansEcran:r.bottom>0&&r.top<innerHeight,anneau,y:Math.round(r.top+scrollY)}}""")
                suite.append(f)
                if f and not f["vis"]:
                    invisibles.append(f)
                elif f and not f["anneau"]:
                    sans_focus.append(f)
            R["%s-%d/tab" % (mo, lg)] = suite
            for f in invisibles[:5]:
                defaut(cfg, "accueil", "moyenne", "Tab s'arrête sur un élément invisible", f)
            for f in sans_focus[:8]:
                defaut(cfg, "accueil", "moyenne", "focus clavier invisible", f)
            # raccourcis
            escape_tout(pg); pg.keyboard.press("Escape"); pg.evaluate("()=>{document.activeElement&&document.activeElement.blur&&document.activeElement.blur()}")
            etat_r = pg.evaluate("()=>({dlg:[...document.querySelectorAll('dialog[open]')].map(d=>d.id),actif:document.activeElement&&document.activeElement.tagName})")
            pg.keyboard.press("/"); attendre(pg, 500)
            if pg.evaluate("()=>document.activeElement&&document.activeElement.id") != "q":
                defaut(cfg, "raccourcis", "faible", "« / » n'ouvre pas la recherche", etat_r)
            pg.keyboard.press("Escape"); attendre(pg, 400)
            if pg.evaluate("()=>document.activeElement&&document.activeElement.id") == "q":
                defaut(cfg, "raccourcis", "faible", "Échap ne ferme pas la recherche", "")
            escape_tout(pg); pg.evaluate("()=>{document.activeElement&&document.activeElement.blur&&document.activeElement.blur()}")
            pg.keyboard.press("Control+k"); attendre(pg, 500)
            if pg.evaluate("()=>document.activeElement&&document.activeElement.id") != "q":
                defaut(cfg, "raccourcis", "faible", "Ctrl+K n'ouvre pas la recherche", "")
            escape_tout(pg); pg.evaluate("()=>{const p=document.getElementById('d-annuler');if(p&&p.offsetParent)p.click()}"); attendre(pg, 300)
            pg.mouse.click(5, 300); pg.keyboard.press("Shift+?"); attendre(pg, 600)
            R["%s-%d/aide-raccourcis" % (mo, lg)] = pg.evaluate("()=>[...document.querySelectorAll('dialog[open]')].map(d=>d.innerText.slice(0,80))")
            if not R["%s-%d/aide-raccourcis" % (mo, lg)]:
                defaut(cfg, "raccourcis", "faible", "« ? » n'ouvre pas la liste des raccourcis", "")
            escape_tout(pg)
            # Entrée sur une affiche ouvre la fiche, Échap la ferme et rend le focus à l'affiche
            pg.focus("#l-pourtoi .tuile .vis") if pg.locator("#l-pourtoi .tuile .vis").count() else None
            pg.keyboard.press("Enter"); attendre(pg, 2500)
            ouv = pg.evaluate("()=>!!document.querySelector('#fiche[open]')")
            pg.keyboard.press("Escape"); attendre(pg, 700)
            retour_focus = pg.evaluate("()=>{const e=document.activeElement;return e&&e.closest('#l-pourtoi')?'affiche':(e?e.tagName+'.'+e.className:'')}")
            R["%s-%d/entree-echap" % (mo, lg)] = [ouv, retour_focus]
            if not ouv:
                defaut(cfg, "accueil", "moyenne", "Entrée sur une affiche n'ouvre pas la fiche", "")
            elif retour_focus != "affiche":
                defaut(cfg, "fiche", "faible", "après Échap, le focus ne revient pas à l'affiche", retour_focus)
            for x in J.controle():
                defaut(cfg, "sécurité", "grave", "garde-fou d'essai", x)
            c.close()
        nav.close()
    return R


# ------------------------------------------------------------------ rapidité
PERF = r"""()=>{const nav=performance.getEntriesByType('navigation')[0]||{};const res=performance.getEntriesByType('resource');
 const imgs=[...document.images].filter(i=>i.complete&&i.naturalWidth&&i.getBoundingClientRect().width>0).map(i=>({src:i.currentSrc.slice(-60),nat:i.naturalWidth,aff:Math.round(i.getBoundingClientRect().width*devicePixelRatio),
   lazy:i.loading,dansEcran:i.getBoundingClientRect().top<innerHeight}));
 const lents=res.filter(r=>/\/w\//.test(r.name)&&r.responseStart-r.requestStart>300).map(r=>({u:r.name.replace(location.origin,'').slice(0,70),ms:Math.round(r.responseStart-r.requestStart)}));
 const poids=res.reduce((a,r)=>a+(r.transferSize||0),0)+(nav.transferSize||0);
 return {dcl:Math.round(nav.domContentLoadedEventEnd||0),load:Math.round(nav.loadEventEnd||0),n:res.length+1,poids,
   images:imgs.length,trop_grandes:imgs.filter(i=>i.nat>i.aff*1.6).length,img_detail:imgs.slice(0,6),hors_ecran_sans_lazy:imgs.filter(i=>!i.dansEcran&&i.lazy!=='lazy').length,lents}}"""


def mode_perf(p):
    R = {}
    bases = [x for x in (B, "http://10.0.0.10:8480", "https://station.exemple.ts.net:8484") if x]
    TS = "station.exemple.ts.net"   # la station ne résout pas son propre nom MagicDNS : Chromium le reçoit par une règle de résolution
    try:
        ip_ts = __import__("subprocess").run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=10).stdout.split()[0]
    except Exception:
        ip_ts = ""
    for mo in MOTEURS:
        nav = p.webkit.launch() if mo == "webkit" else p.chromium.launch(args=["--no-sandbox"] + (["--host-resolver-rules=MAP %s %s" % (TS, ip_ts)] if ip_ts else []))
        for base in dict.fromkeys(bases):
            if TS in base and (mo == "webkit" or not ip_ts):
                R["%s/%s" % (mo, TS)] = "non mesuré (nom Tailscale non résolu sur la station pour ce moteur)"
                continue
            for lg in (390, 1440):
                c, J = C.nouveau_contexte(nav, mo, lg, base=base)
                c.set_default_timeout(60000)
                tailles = []
                pg = c.new_page()
                pg.on("response", lambda r: tailles.append(r) if mo == "chromium" else None)
                res = {}
                for passe in ("froid", "chaud"):
                    t0 = time.time()
                    pg.goto(base + "/", wait_until="domcontentloaded")
                    pg.wait_for_function("()=>{const i=document.querySelector('#l-pourtoi .tuile img');return i&&i.complete&&i.naturalWidth>0}", timeout=60000)
                    t_utile = time.time() - t0
                    attendre(pg, 1500)
                    m = pg.evaluate(PERF)
                    t1 = time.time()
                    pg.evaluate("location.hash='#fiche/movie/%d'" % FILM_BIB)
                    pg.wait_for_selector("#fiche[open] #f-titre", timeout=60000)
                    pg.wait_for_function("()=>{const i=document.querySelector('#fiche[open] img');return !i||(i.complete&&i.naturalWidth>0)}", timeout=60000)
                    t_fiche = time.time() - t1
                    t2 = time.time()
                    pg.evaluate("location.hash='#fiche/tv/%d'" % SERIE)
                    pg.wait_for_selector(".ep[data-eid]", timeout=60000)
                    t_serie = time.time() - t2
                    res[passe] = dict(m, accueil_utile_s=round(t_utile, 2), fiche_s=round(t_fiche, 2), serie_s=round(t_serie, 2))
                    escape_tout(pg)
                # fluidité du défilement d'une rangée (images par seconde pendant un défilement programmé)
                res["defilement_ips"] = pg.evaluate("""async()=>{const r=document.querySelector('#l-pourtoi');if(!r)return null;let n=0,go=true;const f=()=>{n++;if(go)requestAnimationFrame(f)};requestAnimationFrame(f);
                    const t=performance.now();for(let i=0;i<30;i++){r.scrollLeft+=40;await new Promise(x=>setTimeout(x,16))}go=false;return Math.round(n*1000/(performance.now()-t))}""")
                R["%s/%s/%d" % (mo, urllib.parse.urlsplit(base).netloc, lg)] = res
                print(mo, base, lg, json.dumps({k: (v.get("accueil_utile_s"), v.get("fiche_s"), v.get("serie_s"), v.get("poids"), v.get("n")) if isinstance(v, dict) else v for k, v in res.items()}), flush=True)
                c.close()
        nav.close()
    return R


# ------------------------------------------------------------------ garde (nuit, avant livraison)
def mode_garde(p):
    """Vues principales, 2 thèmes, 390 et 1440 px, deux moteurs : élément recouvert, hors écran, erreur JavaScript ; puis retour."""
    principaux = {"accueil", "recherche", "plus", "profil", "fiche-film", "fiche-streaming", "fiche-serie", "episode-menu", "choisir-version",
                  "telecommande", "ma-liste", "calendrier", "gardes", "bilan", "mes-notes", "reglages"}
    total = 0
    for mo in MOTEURS:
        nav = p.webkit.launch() if mo == "webkit" else p.chromium.launch(args=["--no-sandbox"])
        for th in THEMES:
            for lg in largeurs("390,1440"):
                cfg = (mo, th, lg)
                c, J = C.nouveau_contexte(nav, mo, lg, th, base=B)
                pg = c.new_page(); js = []; pg.on("pageerror", lambda e: js.append(str(e)[:200]))
                for nom, ouvrir in ecrans(pg, lg >= 900):
                    if nom not in principaux:
                        continue
                    try:
                        accueil(pg); ouvrir()
                        r = pg.evaluate(INVENTAIRE, {"lignes": True})
                    except Exception as ex:
                        defaut(cfg, nom, "grave", "écran impossible à ouvrir", str(ex).splitlines()[0][:200]); continue
                    total += r["n"]
                    for e in r["elements"]:
                        if e["dans"] and not e["touchable"]:
                            defaut(cfg, nom, "grave", "élément recouvert : le toucher n'arrive pas", "%s « %s » recouvert par %s" % (e["el"], e["texte"], e["recouvreur"]))
                        elif not e["dans"]:
                            defaut(cfg, nom, "moyenne", "élément hors de l'écran même après défilement", e["el"] + " « " + e["texte"] + " »")
                    if r["debord"]:
                        defaut(cfg, nom, "moyenne", "défilement horizontal de la page", "")
                for x in sorted(set(js)):
                    defaut(cfg, "page", "moyenne", "erreur JavaScript", x)
                for x in J.controle():
                    defaut(cfg, "sécurité", "grave", "garde-fou d'essai", x)
                c.close()
        nav.close()
    retour = mode_retour(p, rapide=False)
    return {"elements_testes": total, "retour": retour}


def J_FAUTES():
    return [f for j in C.JOURNAUX for f in j.fautes]


def main():
    debut = time.time()
    cap = C.capture_debut("%s/box-tcpdump.txt" % OUT)
    try:
        with sync_playwright() as p:
            res = {"inventaire": mode_inventaire, "retour": mode_retour, "etats": mode_etats, "clavier": mode_clavier, "perf": mode_perf, "garde": mode_garde}[ARGS.mode](p)
    finally:
        paquets = C.capture_fin(cap, "%s/box-tcpdump.txt" % OUT)
    time.sleep(1)
    serveur = C.journaux_serveur(debut)
    preuve = {"paquets_vers_box_ou_tv": paquets, "serveur": serveur, "debut": time.strftime("%H:%M:%S", time.localtime(debut)),
              "fin": time.strftime("%H:%M:%S")}
    # le serveur lit la bibliothèque Kodi pour afficher une fiche (JSON-RPC en lecture, comme pour toute page affichée) : noté, pas un défaut ;
    # tout autre appel (commande, notification, lecture lancée) ou tout paquet vers la TV est un défaut grave
    if paquets and paquets.get("hors_lecture"):
        DEFAUTS.append(dict(vue="sécurité", largeur=0, theme="", moteur="", gravite="grave", quoi="appel vers la box ou la TV qui n'est pas une lecture, pendant l'essai", detail=str(paquets["hors_lecture"][:5])))
    if J_FAUTES():
        DEFAUTS.append(dict(vue="sécurité", largeur=0, theme="", moteur="", gravite="grave", quoi="le navigateur a tenté de joindre la box ou la TV (coupé)", detail=str(J_FAUTES()[:5])))
    if serveur.get("ecritures_non_expliquees"):
        DEFAUTS.append(dict(vue="sécurité", largeur=0, theme="", moteur="", gravite="grave", quoi="écriture vue par le serveur pendant l'essai", detail=str(serveur["demandes_ecritures"][:3])))
    if serveur.get("donnees_modifiees"):   # pwa-qualite-20261223 : un fichier de données des actions de jmorin a changé pendant l'essai
        DEFAUTS.append(dict(vue="sécurité", largeur=0, theme="", moteur="", gravite="grave", quoi="fichier de données modifié pendant l'essai (essai ou autre client : à vérifier)", detail=str(serveur["donnees_modifiees"][:5])))
    if serveur.get("porte_fichiers"):
        DEFAUTS.append(dict(vue="sécurité", largeur=0, theme="", moteur="", gravite="grave", quoi="fichier servi par media-porte pendant l'essai", detail=str(serveur["porte_fichiers"][:3])))
    # liens signés (fichier original, version allégée : valables 48 h) masqués : le rapport peut être rangé dans plan/ (pwa-qualite-20261223)
    texte = json.dumps({"mode": ARGS.mode, "defauts": DEFAUTS, "resultats": res, "preuve": preuve}, ensure_ascii=False, indent=1)
    texte = re.sub(r"/w/mobile/(f|m)/[A-Za-z0-9_.\-]+", r"/w/mobile/\1/<jeton>", texte)
    with open("%s/%s-rapport.json" % (OUT, ARGS.mode), "w", encoding="utf-8") as f:
        f.write(texte)
    graves = [d for d in DEFAUTS if d["gravite"] == "grave"]
    print("\n%s : %d défaut(s) dont %d grave(s) ; éléments testés : %s ; paquets vers box/TV : %s ; écritures serveur : %d ; données modifiées : %s ; durée %d s"
          % (ARGS.mode, len(DEFAUTS), len(graves), res.get("elements_testes", "-") if isinstance(res, dict) else "-", ("%d paquets, appels Kodi %s, hors lecture %d" % (paquets["paquets"], ",".join(paquets["methodes"]) or "aucun", len(paquets["hors_lecture"]))) if paquets is not None else "capture impossible",
             serveur.get("ecritures_non_expliquees", 0), serveur.get("donnees_modifiees"), time.time() - debut))
    return 1 if (graves if ARGS.mode == "garde" else [d for d in graves if d["vue"] == "sécurité"]) else 0


if __name__ == "__main__":
    sys.exit(main())
