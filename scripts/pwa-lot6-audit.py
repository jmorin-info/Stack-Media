# Audit automatique : contrastes, cibles tactiles, noms accessibles (390x844, plusieurs vues). Lecture seule.
# (lot 6 pwa-20261222) usage : outils/venv-playwright/bin/python scripts/pwa-lot6-audit.py ; lecture seule, routes de la box remplacées
import json, sys
from playwright.sync_api import sync_playwright
URL="http://127.0.0.1:8480/"
UA="Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
JS=r"""
() => {
 const lum=c=>{const m=c.match(/[\d.]+/g);if(!m)return null;const [r,g,b]=m.slice(0,3).map(x=>{x=+x/255;return x<=.03928?x/12.92:Math.pow((x+.055)/1.055,2.4)});return {L:.2126*r+.7152*g+.0722*b,a:m[3]!=null?+m[3]:1}};
 const bgOf=el=>{for(let e=el;e;e=e.parentElement){const s=getComputedStyle(e);const c=s.backgroundColor;const l=lum(c);if(l&&l.a>0.5&&s.backgroundImage==="none")return l.L; if(s.backgroundImage!=="none" && !/gradient/.test(s.backgroundImage)) return null;}return 0};
 const vis=e=>{const r=e.getBoundingClientRect();if(!r.width||!r.height)return false;const s=getComputedStyle(e);return s.visibility!=="hidden"&&s.display!=="none"&&+s.opacity>0.3&&r.bottom>0&&r.top<innerHeight*3};
 const out={contraste:[],cibles:[],noms:[]};
 const seen=new Set();
 document.querySelectorAll("body *").forEach(e=>{
   if(!vis(e))return;
   const t=[...e.childNodes].filter(n=>n.nodeType===3&&n.textContent.trim()).map(n=>n.textContent.trim()).join(" ");
   if(t){const s=getComputedStyle(e);const f=lum(s.color);const b=bgOf(e);if(f&&b!=null){const hi=Math.max(f.L,b),lo=Math.min(f.L,b);const r=(hi+.05)/(lo+.05);const big=parseFloat(s.fontSize)>=24||(parseFloat(s.fontSize)>=18.6&&+s.fontWeight>=700);
     if(r<(big?3:4.5)){const k=s.color+"|"+t.slice(0,30);if(!seen.has(k)){seen.add(k);out.contraste.push({t:t.slice(0,50),r:+r.toFixed(2),c:s.color,fs:s.fontSize,cl:e.className&&e.className.baseVal===undefined?e.className:""})}}}}
   if(e.matches("button,a[href],select,input:not([type=hidden]),[role=button]")){
     const r=e.getBoundingClientRect();if(r.width<44||r.height<44){if(!e.closest(".casting,.jalons"))out.cibles.push({t:(e.getAttribute("aria-label")||e.textContent||e.id||e.tagName).trim().slice(0,40),w:Math.round(r.width),h:Math.round(r.height),cl:typeof e.className==="string"?e.className:""})}
     const nom=(e.getAttribute("aria-label")||e.textContent||e.title||"").trim();
     if(!nom&&!e.labels?.length)out.noms.push({tag:e.tagName,id:e.id,cl:typeof e.className==="string"?e.className:"",html:e.outerHTML.slice(0,120)});
   }
 });
 return out;}
"""
def faux(r):
    return r.fulfill(status=200,content_type="application/json",body=json.dumps({"items":[],"kodi":False}) if "/w/reprendre" in r.request.url else "{}")
with sync_playwright() as p:
    b=p.chromium.launch(args=["--no-sandbox"])
    c=b.new_context(viewport={"width":390,"height":844},device_scale_factor=1,user_agent=UA,is_mobile=True,has_touch=True,locale="fr-FR")
    c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil')}catch(e){}")
    for m in ("**/w/tv**","**/w/reprendre**","**/w/nouveautes**","**/w/quota**","**/a/tv/**"): c.route(m,faux)
    pg=c.new_page();pg.goto(URL);pg.wait_for_selector("#l-pourtoi .tuile",timeout=30000);pg.wait_for_timeout(1500)
    res={"accueil":pg.evaluate(JS)}
    for v in ("gardes","bilan","collections","calendrier","ma-liste"):
        pg.evaluate(f"document.querySelector('nav.vues a[data-v={v}]').click()");pg.wait_for_timeout(2500);res[v]=pg.evaluate(JS)
    pg.goto(URL+"#fiche/movie/133701");pg.wait_for_selector("#nt-bloc",timeout=30000);pg.wait_for_timeout(2000);res["fiche"]=pg.evaluate(JS)
    pg.keyboard.press("Escape");pg.evaluate("document.getElementById('tv-pastille').click()");pg.wait_for_timeout(1500);res["telecommande"]=pg.evaluate(JS)
    for k,v in res.items():
        print("==",k)
        for kk in ("contraste","cibles","noms"):
            print(" ",kk,len(v[kk]))
            for x in v[kk][:25]: print("    ",x)
