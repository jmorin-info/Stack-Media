# -*- coding: utf-8 -*-
"""Lot 8 de pwa-20261222 : parcours de la page 8480 dans WebKit (moteur de Safari, version Playwright sous Linux), profil iPhone.
Ce que l'on vérifie (et ce que l'on ne peut pas) : WebKit sous Linux n'est PAS Safari iOS (pas de lecteur HLS natif, pas de « Fichiers »,
pas d'écran d'accueil). Le HLS est donc vérifié en le jouant par Media Source (init + 3 segments fMP4 du flux réel) : des images doivent
être décodées. Le reste (mise en page, clics, liens, téléchargement, service worker) est vérifié tel quel.
Sécurité : routes de la box remplacées par des réponses simulées (AUCUNE requête vers Kodi 10.0.0.20, contrôlé), notes et actions simulées
(rien n'est écrit), un seul flux HLS démarré puis arrêté, téléchargements annulés dès le début (rien n'est enregistré).
usage : outils/venv-playwright/bin/python scripts/pwa-lot8-webkit.py <dossier> <prefixe> [--largeur 390|360] [--base http://10.0.0.10:8480]
        [--sans-hls] [--fenetre] [--profil-sw <dossier de profil persistant>]
  --fenetre (avec « xvfb-run -a ») : WebKitGTK au lieu de WPE sans fenêtre, seul moyen d'obtenir des images vidéo sous Linux.
  Limite connue de WebKit Linux (GStreamer) : un MP4 qui contient une piste de sous-titres mov_text (nos versions mobiles) ne démarre pas ;
  le même MP4 sans cette piste se lit. Ce n'est pas le comportement de l'iPhone (format standard d'Apple).   (--profil-sw : seulement l'essai service worker / cache, à relancer après mise à jour)"""
import argparse, json, os, re, sys, urllib.parse
from playwright.sync_api import sync_playwright

A = argparse.ArgumentParser()
A.add_argument("dossier"); A.add_argument("prefixe")
A.add_argument("--largeur", type=int, choices=(390, 360), default=390)
A.add_argument("--base", default="http://10.0.0.10:8480")
A.add_argument("--sans-hls", action="store_true")
A.add_argument("--profil-sw")
A.add_argument("--fenetre", action="store_true", help="WebKit avec fenêtre (GTK) : à lancer sous xvfb-run -a ; sans fenêtre (WPE), la vidéo ne démarre pas")
ARGS = A.parse_args()
OUT, PRE, B = ARGS.dossier, ARGS.prefixe, ARGS.base.rstrip("/")
W, H = {390: (390, 844), 360: (360, 780)}[ARGS.largeur]
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
BOX = "10.0.0.20"
os.makedirs(OUT, exist_ok=True)
R = {"moteur": None, "largeur": W, "base": B, "etapes": {}, "erreurs_js": [], "console": [], "requetes_box": [], "simulees": []}


def note(k, v):
    R["etapes"][k] = v
    print(k, ":", json.dumps(v, ensure_ascii=False)[:600])


def faux(route):
    u = route.request.url
    R["simulees"].append(route.request.method + " " + urllib.parse.urlsplit(u).path)
    if "/w/reprendre" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": [], "kodi": False}))
    if "/w/tv/etat" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "joignable": True, "lecture": None}))
    if "/w/noter" in u:   # réponse au format de notes.py (« J'aime » = 4 étoiles), rien n'est écrit
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "message": "Simulé (essai lot 8).", "note": {"etoiles": 4}}))
    if "/w/action" in u or "/w/tv/" in u:
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "message": "Simulé (essai lot 8)."}))
    return route.fulfill(status=200, content_type="application/json", body="{}")


def contexte(nav, base_url=None, persistant=None, p=None):
    kw = dict(viewport={"width": W, "height": H}, device_scale_factor=2, user_agent=UA, is_mobile=True, has_touch=True, locale="fr-FR")
    c = p.webkit.launch_persistent_context(persistant, headless=not ARGS.fenetre, **kw) if persistant else nav.new_context(**kw)
    c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil')}catch(e){}")
    for m in ("**/w/tv**", "**/w/reprendre**", "**/w/nouveautes**", "**/w/quota**", "**/a/tv/**", "**/w/noter**", "**/w/action**"):
        c.route(m, faux)
    c.on("request", lambda rq: R["requetes_box"].append(rq.url) if BOX in rq.url else None)
    return c


def suivre(pg):
    pg.on("pageerror", lambda e: R["erreurs_js"].append(str(e)[:300]))
    pg.on("requestfailed", lambda rq: R["console"].append("échec " + rq.method + " " + rq.url[:120] + " : " + str(rq.failure)[:80]))
    pg.on("console", lambda m: R["console"].append(m.type + ": " + m.text[:200]) if m.type in ("error", "warning") else None)


def shot(pg, nom):
    pg.screenshot(path=f"{OUT}/{PRE}{nom}.png")


def fiche(pg, chemin, attendre="#f-titre"):
    pg.goto(B + "/#fiche/" + chemin, wait_until="domcontentloaded")
    pg.wait_for_selector(attendre, timeout=40000); pg.wait_for_timeout(2500)


def debord(pg):
    return pg.evaluate("""()=>{const d=document.scrollingElement,f=document.querySelector('#fiche[open]');
      return {page:d.scrollWidth>d.clientWidth+1?d.scrollWidth+'>'+d.clientWidth:'', fiche:f&&f.scrollWidth>f.clientWidth+1?f.scrollWidth+'>'+f.clientWidth:''}}""")


def verif_lien(req, url):
    """Range 0-1023 sur un lien de fichier : 206, type vidéo, pas de page HTML."""
    try:
        r = req.get(url, headers={"Range": "bytes=0-1023"}, timeout=60000)
        h = r.headers
        return {"statut": r.status, "type": h.get("content-type"), "disposition": (h.get("content-disposition") or "")[:80],
                "plage": h.get("content-range"), "html": (h.get("content-type") or "").startswith("text/html")}
    except Exception as e:
        return {"erreur": str(e)[:200]}


HLS_MSE = r"""async (lien) => {
  const out = {};
  const txt = async u => { const r = await fetch(u, {credentials: 'same-origin'}); out['http_' + u.split('/').pop().split('?')[0]] = r.status; return r.ok ? r.text() : '' };
  const abs = (b, u) => new URL(u, new URL(b, location.href)).href;
  const m = await txt(lien); out.master = m.split('\n').filter(l => l.startsWith('#EXT-X-STREAM-INF') || l.startsWith('#EXT-X-MEDIA')).slice(0, 4);
  const lignes = m.split('\n'); let codecs = '', vp = '';
  for (let i = 0; i < lignes.length; i++) if (lignes[i].startsWith('#EXT-X-STREAM-INF')) { const c = lignes[i].match(/CODECS="([^"]+)"/); codecs = c ? c[1] : ''; vp = lignes[i + 1].trim(); break }
  if (!vp) return out;
  const vurl = abs(lien, vp); let pl = '';
  for (let k = 0; k < 40; k++) { pl = await txt(vurl); if ((pl.match(/\.m4s/g) || []).length >= 3) break; await new Promise(r => setTimeout(r, 1500)) }
  const init = (pl.match(/#EXT-X-MAP:URI="([^"]+)"/) || [])[1], segs = pl.split('\n').filter(l => l && !l.startsWith('#')).slice(0, 3);
  out.init = init; out.segments = segs.length;
  const vcodec = codecs.split(',').map(s => s.trim()).filter(s => /^(avc|hvc|hev|dvh)/.test(s))[0] || 'avc1.640028';
  const typ = 'video/mp4; codecs="' + vcodec + '"'; out.type = typ; out.supporte = MediaSource.isTypeSupported(typ);
  const v = document.createElement('video'); v.muted = true; v.playsInline = true; document.body.appendChild(v);
  const ms = new MediaSource(); v.src = URL.createObjectURL(ms);
  await new Promise(r => ms.addEventListener('sourceopen', r, {once: true}));
  const sb = ms.addSourceBuffer(typ);
  const ajout = async u => { const b = await (await fetch(abs(vurl, u), {credentials: 'same-origin'})).arrayBuffer(); sb.appendBuffer(b); await new Promise((r, j) => { sb.addEventListener('updateend', r, {once: true}); sb.addEventListener('error', j, {once: true}) }); return b.byteLength };
  try { out.octets = await ajout(init); for (const s of segs) out.octets += await ajout(s) } catch (e) { out.erreur_append = String(e) }
  out.tampon = sb.buffered.length ? [sb.buffered.start(0), sb.buffered.end(sb.buffered.length - 1)] : [];
  if (out.tampon.length) v.currentTime = out.tampon[0] + 0.1;
  try { await v.play() } catch (e) { out.play = String(e) }
  await new Promise(r => setTimeout(r, 4000));
  out.t = v.currentTime; out.w = v.videoWidth; out.h = v.videoHeight;
  const q = v.getVideoPlaybackQuality ? v.getVideoPlaybackQuality() : null; out.images = q ? q.totalVideoFrames : null; out.perdues = q ? q.droppedVideoFrames : null;
  try { const c = document.createElement('canvas'); c.width = 64; c.height = 36; const x = c.getContext('2d'); x.drawImage(v, 0, 0, 64, 36);
        const d = x.getImageData(0, 0, 64, 36).data; let s = 0; for (let i = 0; i < d.length; i += 4) s += d[i] + d[i + 1] + d[i + 2]; out.luminance_moy = Math.round(s / (d.length / 4) / 3) } catch (e) { out.canvas = String(e) }
  v.pause(); v.remove();
  return out }"""


def parcours(p, nav):
    c = contexte(nav, p=p); pg = c.new_page(); suivre(pg); req = c.request
    # accueil + prises en charge CSS / JS
    pg.goto(B + "/", wait_until="domcontentloaded"); pg.wait_for_selector("#l-pourtoi .tuile", timeout=40000); pg.wait_for_timeout(2000)
    shot(pg, "01-accueil")
    note("prise_en_charge", pg.evaluate("""()=>({has:CSS.supports('selector(:has(a))'),dvh:CSS.supports('height:100dvh'),safe_area:CSS.supports('padding:env(safe-area-inset-top)'),
      color_mix:CSS.supports('color:color-mix(in srgb,red 50%,blue)'),backdrop:CSS.supports('backdrop-filter:blur(2px)')||CSS.supports('-webkit-backdrop-filter:blur(2px)'),
      aspect:CSS.supports('aspect-ratio:1'),line_clamp:CSS.supports('-webkit-line-clamp:2'),dialog:typeof HTMLDialogElement==='function'&&'showModal' in HTMLDialogElement.prototype,
      contexte_securise:isSecureContext,service_worker:'serviceWorker' in navigator,presse_papiers:!!(navigator.clipboard&&navigator.clipboard.writeText),hls_natif:document.createElement('video').canPlayType('application/vnd.apple.mpegurl')})"""))
    note("accueil_debordement", debord(pg))
    note("entete", pg.evaluate("""()=>{const h=document.querySelector('h1'),q=document.getElementById('q'),cs=getComputedStyle(q,'::placeholder'),cv=document.createElement('canvas').getContext('2d');
      cv.font=cs.fontWeight+' '+cs.fontSize+' '+cs.fontFamily;const dispo=q.clientWidth-parseFloat(getComputedStyle(q).paddingLeft)-parseFloat(getComputedStyle(q).paddingRight);
      return {titre_coupe:h.scrollWidth>h.clientWidth+1,titre:[h.scrollWidth,h.clientWidth],indication_coupee:cv.measureText(q.placeholder).width>dispo+1,indication:[Math.round(cv.measureText(q.placeholder).width),Math.round(dispo)]}}"""))

    # film en médiathèque (Dune) : bloc « Sur ce téléphone », pistes audio, liens VLC / Infuse
    fiche(pg, "movie/438631", "#tel-film .tete"); shot(pg, "02-fiche-film-mediatheque")
    note("film_mediatheque", {"debord": debord(pg), "boutons_tete": pg.eval_on_selector_all("#tel-film .tete > *", "l=>l.map(e=>e.textContent.trim().replace(/\\s+/g,' '))")})
    aud = pg.query_selector("#f-corps .aud summary")
    if aud:
        aud.scroll_into_view_if_needed(); aud.click(); pg.wait_for_timeout(400)
        note("pistes_audio", pg.evaluate("()=>{const d=document.querySelector('#f-corps .aud');return {ouvert:d.open,detail:(d.querySelector('.tout')||{}).textContent||''}}"))
        shot(pg, "03-pistes-audio")
    else:
        note("pistes_audio", "résumé des pistes absent")
    pg.evaluate("document.querySelector('#tel-film details.plus').open=true"); pg.wait_for_timeout(300)
    liens = pg.eval_on_selector_all("#tel-film a[href]", "l=>l.map(a=>a.getAttribute('href'))")
    controle = []
    for h in liens:
        if h.startswith(("vlc-x-callback://", "infuse://")):
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(h).query); u = (q.get("url") or [""])[0]
            controle.append({"schema": h.split(":")[0], "action": urllib.parse.urlsplit(h).path, "url_absolue": u.startswith("http"),
                             "url_encodee": "%3A%2F%2F" in h, "nom": (q.get("filename") or [""])[0][:60], "fichier": verif_lien(req, u.replace("?dl=1", "")) if u else None})
    note("liens_vlc_infuse", controle)
    pg.evaluate("document.querySelector('#tel-film').scrollIntoView()"); pg.wait_for_timeout(300); shot(pg, "04-autres-choix")

    # film en streaming avec plusieurs versions (Le Bon, la Brute et le Truand)
    fiche(pg, "movie/429", "#o-reg"); pg.evaluate("document.querySelector('#o-reg').scrollIntoView({block:'start'})"); pg.wait_for_timeout(500)
    shot(pg, "05-fiche-streaming-versions")
    note("streaming_versions", pg.evaluate("()=>{const o=document.querySelector('#o-reg');return {hauteur:Math.round(o.getBoundingClientRect().height),versions:o.querySelectorAll('input[name=oreg]').length,ecran:innerHeight}}") | {"debord": debord(pg)})

    # série : saison, épisodes, bloc de l'épisode, version mobile prête (Breaking Bad S01E01)
    fiche(pg, "tv/1396", ".ep[data-eid]"); pg.wait_for_timeout(1500); shot(pg, "06-serie")
    note("serie", {"debord": debord(pg), "episodes": pg.eval_on_selector_all(".ep[data-eid]", "l=>l.length"),
                   "titres_ecrases": pg.eval_on_selector_all(".ep .tt", "l=>l.filter(e=>e.getBoundingClientRect().width<110).length")})
    s1 = pg.query_selector('.saisons button:has-text("Saison 1 ")')
    if s1 and s1.get_attribute("aria-pressed") != "true":
        s1.click(); pg.wait_for_selector('.ep[data-ep="1"][data-eid]', timeout=40000); pg.wait_for_timeout(1500)
    pg.click('[data-tel-ep="1"]'); pg.wait_for_selector("#tel-ep1 .tete", timeout=40000); pg.wait_for_timeout(1200)
    shot(pg, "07-episode-sur-ce-telephone")
    dl = pg.query_selector("#tel-ep1 .tete a.bt.prim")
    if dl:
        href = dl.get_attribute("href")
        res = {"href_type": "version mobile" if "/w/mobile/m/" in (href or "") else "original", "attribut_download": dl.get_attribute("download") is not None,
               "cible": dl.get_attribute("target"), "fichier": verif_lien(req, B + href)}
        try:
            with pg.expect_download(timeout=20000) as d:
                dl.click()
            t = d.value; res["telechargement"] = {"nom_propose": t.suggested_filename, "url": urllib.parse.urlsplit(t.url).path[:60]}
            t.cancel()
        except Exception as e:
            res["telechargement"] = "aucun téléchargement déclenché : " + str(e)[:150]
            res["page_apres_clic"] = pg.url
        note("telecharger_version_mobile", res)
    else:
        note("telecharger_version_mobile", "bouton absent")
    # Regarder ici : chemin réel de WebKit Linux (pas de HLS natif), puis chemin iPhone simulé + lecture par Media Source
    ici = pg.query_selector('#tel-ep1 [data-t="ici"]')
    if ici and not ARGS.sans_hls:
        ici.click(); pg.wait_for_timeout(800)
        note("regarder_ici_webkit_linux", pg.evaluate("()=>(document.getElementById('msg')||{}).textContent||''"))
        pg.evaluate("""()=>{const o=HTMLMediaElement.prototype.canPlayType;HTMLMediaElement.prototype.canPlayType=function(t){return /mpegurl/i.test(t)?'maybe':o.call(this,t)}}""")
        with pg.expect_response(lambda r: "/w/mobile/hls" in r.url and r.request.method == "POST", timeout=120000) as rp:
            ici.click()
        rep = rp.value.json()
        pg.wait_for_timeout(1500); shot(pg, "08-regarder-ici-lance")
        etat = {"reponse_ok": rep.get("ok"), "choix": rep.get("choix"), "message": rep.get("message"),
                "lecteur_insere": pg.evaluate("()=>!!document.querySelector('#f-haut.joue video')")}
        if rep.get("ok"):
            etat["mse"] = pg.evaluate(HLS_MSE, rep["lien"])
        note("regarder_ici_hls", etat)
    pg.keyboard.press("Escape"); pg.wait_for_timeout(800)

    # menu « Plus », Gardés
    pg.goto(B + "/", wait_until="domcontentloaded"); pg.wait_for_selector("#l-recents .tuile", timeout=40000); pg.wait_for_timeout(1200)
    pg.click("#onglet-plus"); pg.wait_for_timeout(500); shot(pg, "09-menu-plus")
    note("menu_plus", pg.evaluate("()=>{const m=document.getElementById('menu-plus');return {visible:!!m&&!m.hidden&&m.getBoundingClientRect().height>0,entrees:m?[...m.querySelectorAll('a,button')].map(e=>e.textContent.trim()):[]}}"))
    pg.click("#menu-plus a[data-mv=gardes]"); pg.wait_for_timeout(3000); shot(pg, "10-gardes")
    note("gardes", {"vue": pg.evaluate("()=>location.hash"), "debord": debord(pg), "elements": pg.evaluate("()=>document.querySelectorAll('#v-gardes .nt-ligne,#v-gardes .tuile,[data-vue=gardes] .nt-ligne').length")})

    # notes (envoi simulé)
    fiche(pg, "movie/133701", "#nt-bloc"); pg.evaluate("document.querySelector('#nt-bloc').scrollIntoView({block:'center'})"); pg.wait_for_timeout(300)
    bts = pg.query_selector_all("#nt-bloc button")
    avant = [b.get_attribute("aria-pressed") for b in bts]
    if len(bts) >= 2:
        bts[1].click(); pg.wait_for_timeout(900)
    note("notes", {"boutons": len(bts), "avant": avant, "apres": [b.get_attribute("aria-pressed") for b in pg.query_selector_all("#nt-bloc button")],
                   "envoi_simule": any("/w/noter" in s for s in R["simulees"])})
    shot(pg, "11-notes"); pg.keyboard.press("Escape"); pg.wait_for_timeout(500)

    # télécommande (réponses simulées)
    pg.click("#tv-pastille"); pg.wait_for_timeout(1500); shot(pg, "12-telecommande")
    rc = pg.query_selector_all("#rc button:visible")
    noms = []
    for b in rc[:40]:
        n = (b.get_attribute("aria-label") or b.text_content() or "").strip()
        if re.search(r"haut|bas|gauche|droite|retour|pause|lecture", n, re.I) and len(noms) < 4:
            b.click(); pg.wait_for_timeout(300); noms.append(n)
    note("telecommande", {"ouverte": pg.evaluate("()=>!!document.querySelector('#rc[open]')"), "boutons": len(rc), "appuyes": noms,
                          "requetes_simulees": [s for s in R["simulees"] if "/w/tv/" in s][-6:], "debord": debord(pg)})
    pg.keyboard.press("Escape"); pg.wait_for_timeout(400)

    # profil Enfants
    pg.click(".profils button[data-p=enfants]"); pg.wait_for_timeout(3000); shot(pg, "13-profil-enfants")
    note("profil_enfants", pg.evaluate("()=>({profil:document.querySelector('.profils [aria-checked=true]').dataset.p,onglets:[...document.querySelectorAll('nav.vues a,nav.vues button')].filter(e=>getComputedStyle(e).display!=='none').map(e=>e.textContent.trim())})") | {"debord": debord(pg)})
    fiche(pg, "movie/438631"); pg.wait_for_timeout(1500); shot(pg, "14-enfants-fiche")
    note("enfants_fiche_dune", pg.evaluate("()=>({sur_ce_tel:(document.querySelector('#tel-film')||{}).textContent?.trim().slice(0,160)||'absent',gerer:!!document.querySelector('.bloc.gerer:not([hidden])')})"))
    pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
    pg.click(".profils button[data-p=parent]"); pg.wait_for_timeout(1500)
    c.close()


def hors_ligne(p, nav):
    """Service worker et hors ligne : seulement sur une origine « sûre » (127.0.0.1 ici ; https://…:8484 ou Tailscale chez jmorin).
    Sur http://10.0.0.10:8480, ni Safari ni Chromium n'activent de service worker."""
    base = "http://127.0.0.1:8480"
    c = contexte(nav, persistant=ARGS.profil_sw, p=p) if ARGS.profil_sw else contexte(nav, p=p)
    pg = c.pages[0] if ARGS.profil_sw and c.pages else c.new_page(); suivre(pg)
    pg.goto(base + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(4000)
    sw = pg.evaluate("""async()=>{const r=await navigator.serviceWorker.getRegistration();if(r)await r.update().catch(()=>{});
      await new Promise(x=>setTimeout(x,2500));const r2=await navigator.serviceWorker.getRegistration();
      return {enregistre:!!r2,actif:r2&&r2.active?r2.active.state:null,en_attente:!!(r2&&r2.waiting),caches:await caches.keys()}}""")
    note("service_worker", sw)
    if ARGS.profil_sw:
        c.close(); return
    pg.wait_for_selector("#l-pourtoi .tuile", timeout=40000); pg.wait_for_timeout(1500)
    c.set_offline(True)
    try:
        pg.reload(wait_until="domcontentloaded", timeout=20000); pg.wait_for_timeout(4000)
        note("hors_ligne", pg.evaluate("()=>({titre:document.title,bandeau:!!document.querySelector('#hors:not([hidden])'),texte:(document.querySelector('#hors')||{}).textContent?.trim().slice(0,120)||'',tuiles:document.querySelectorAll('.tuile').length})"))
        shot(pg, "15-hors-ligne")
    except Exception as e:
        note("hors_ligne", "page non servie hors ligne : " + str(e)[:200])
    c.set_offline(False); c.close()


with sync_playwright() as p:
    nav = p.webkit.launch(headless=not ARGS.fenetre); R["moteur"] = "webkit " + nav.version
    print("moteur :", R["moteur"], W, "x", H, "base", B)
    if not ARGS.profil_sw:
        parcours(p, nav)
    hors_ligne(p, nav)
    nav.close()
R["requetes_box"] = sorted(set(R["requetes_box"]))
print("requêtes vers la box :", R["requetes_box"] or "aucune")
print("erreurs JS :", R["erreurs_js"] or "aucune")
print("console (erreurs, avertissements) :", R["console"][:15] or "rien")
R["simulees"] = sorted(set(R["simulees"]))
with open(f"{OUT}/{PRE}rapport.json", "w", encoding="utf-8") as f:
    json.dump(R, f, ensure_ascii=False, indent=1)
