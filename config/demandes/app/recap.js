/* recap.js (pwa-suite-20261224) : « Ton année » façon récap : suite d'écrans plein écran, au doigt ou au clavier.
   Données : GET /w/recap (recap.py, lecture seule) ; extraits : bandes-annonces LOCALES (/w/recap/ba/<tmdb>.mp4), muettes, jamais avec
   « réduire les animations » ni sur données mobiles détectées. Un écran sans données ne s'affiche pas. Aucune ressource externe, aucun émoji.
   Entrées : carte « Ton année AAAA » sur l'accueil en décembre et janvier ; bouton « Voir le récap » dans Bilan › Ta rétrospective. */
(()=>{"use strict";
const $=s=>document.querySelector(s);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const nb=v=>String(v).replace(".",",");
const DOUX=matchMedia("(prefers-reduced-motion: reduce)");
/* revue fluidité 24/12 : navigator.connection n'existe pas sous Safari ; la vidéo ne joue que sur l'adresse de la maison (port 8480), jamais via 8484 / Tailscale */
const maison=()=>location.port==="8480";
const sobre=()=>{const c=navigator.connection||{};return DOUX.matches||!maison()||c.saveData===true||c.type==="cellular"||/(^|-)2g$/.test(c.effectiveType||"")};
const liberer=r=>{if(!r)return;r.querySelectorAll("video").forEach(v=>{try{v.pause();v.removeAttribute("src");v.load()}catch(e){}})};   /* décodeur rendu */
const DUREE=6500;
const MOIS=["","janvier","février","mars","avril","mai","juin","juillet","août","septembre","octobre","novembre","décembre"];
const CSS=`
#recap{position:fixed;inset:0;z-index:2147482000;background:#000;color:#F2EEE6;overflow:hidden;touch-action:manipulation;user-select:none;-webkit-user-select:none;font-feature-settings:"tnum"}
#recap[hidden]{display:none}
#recap .rc-barres{position:absolute;top:max(10px,env(safe-area-inset-top));left:12px;right:12px;display:flex;gap:4px;z-index:5}
#recap .rc-barres i{flex:1;height:3px;border-radius:2px;background:rgba(242,238,230,.25);overflow:hidden}
#recap .rc-barres i b{display:block;height:100%;width:100%;background:#F2EEE6;transform:scaleX(0);transform-origin:left center;will-change:transform}
#recap .rc-haut{position:absolute;top:calc(max(10px,env(safe-area-inset-top)) + 12px);left:12px;right:6px;display:flex;align-items:center;justify-content:space-between;z-index:6}
#recap .rc-qui{font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:rgba(242,238,230,.75)}
#recap .rc-x,#recap .rc-son{width:44px;height:44px;border:0;background:none;color:#F2EEE6;display:inline-flex;align-items:center;justify-content:center;cursor:pointer;border-radius:50%}
#recap .rc-x:focus-visible,#recap button:focus-visible{outline:2px solid #D4A54A;outline-offset:2px}
#recap .rc-ecran{position:absolute;inset:0;display:flex;flex-direction:column;justify-content:flex-end;padding:96px 28px calc(56px + env(safe-area-inset-bottom));box-sizing:border-box}
#recap .rc-fond{position:absolute;inset:0;z-index:0;overflow:hidden}
#recap .rc-fond video,#recap .rc-fond img{width:100%;height:100%;object-fit:cover}
.rc-fond::before{content:"";position:absolute;inset:0;background:rgba(0,0,0,.58);z-index:1}
#recap .rc-fond::after{content:"";position:absolute;inset:0;background:linear-gradient(180deg,rgba(0,0,0,.55) 0%,rgba(0,0,0,.2) 35%,rgba(0,0,0,.85) 75%,#000 100%)}
#recap .rc-c{position:relative;z-index:2;max-width:760px;width:100%;margin:0 auto}
#recap .rc-sur{font-size:14px;letter-spacing:.14em;text-transform:uppercase;color:#D4A54A;font-weight:600;margin:0 0 14px}
#recap .rc-geant{font-size:clamp(64px,19vw,168px);line-height:.9;font-weight:800;letter-spacing:-.04em;margin:0}
#recap .rc-grand{font-size:clamp(36px,9vw,76px);line-height:1;font-weight:800;letter-spacing:-.03em;margin:0 0 12px;overflow-wrap:anywhere}
#recap .rc-txt{font-size:clamp(17px,4.4vw,22px);line-height:1.35;color:rgba(242,238,230,.86);margin:10px 0 0;max-width:34ch}
#recap .rc-chiffres{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-top:26px}
#recap .rc-chiffres div{border-top:1px solid rgba(242,238,230,.25);padding-top:10px}
#recap .rc-chiffres b{display:block;font-size:clamp(30px,8vw,54px);font-weight:800;letter-spacing:-.02em}
#recap .rc-chiffres span{font-size:14px;color:rgba(242,238,230,.7)}
#recap ol.rc-top{list-style:none;margin:8px 0 0;padding:0;display:flex;flex-direction:column;gap:10px}
#recap ol.rc-top li{display:flex;align-items:center;gap:14px;min-height:64px}
#recap ol.rc-top .n{font-size:clamp(40px,10vw,64px);font-weight:800;width:1.1em;text-align:right;color:#D4A54A;line-height:1;flex:none}
#recap ol.rc-top img,#recap ol.rc-top .vide{width:44px;height:66px;object-fit:cover;border-radius:6px;background:#1A1A1D;flex:none}
#recap ol.rc-top .vide.m-teinte{background:hsl(var(--h) 22% 13%);display:grid;place-items:center;color:rgba(242,238,230,.7)}#recap ol.rc-top .vide.m-teinte .ic{width:20px;height:20px}
#recap ol.rc-top .t{font-size:clamp(18px,4.6vw,24px);font-weight:700;line-height:1.15;overflow-wrap:anywhere}
#recap ol.rc-top small{display:block;font-size:14px;font-weight:500;color:rgba(242,238,230,.65);margin-top:2px}
#recap .rc-affiche{width:min(46vw,220px);aspect-ratio:2/3;object-fit:cover;border-radius:12px;box-shadow:0 20px 60px rgba(0,0,0,.6);margin:0 0 22px}
#recap .rc-recon{display:inline-block;margin-top:16px;font-size:13px;color:rgba(242,238,230,.7);border:1px solid rgba(242,238,230,.3);border-radius:999px;padding:5px 12px}
#recap .rc-bts{display:flex;flex-wrap:wrap;gap:10px;margin-top:28px}
#recap .rc-bts button{min-height:48px;border-radius:999px;border:0;padding:0 22px;font:inherit;font-weight:700;font-size:16px;cursor:pointer}
#recap .rc-bts .rc-p{background:#D4A54A;color:#15100A}
#recap .rc-bts .rc-s{background:rgba(242,238,230,.12);color:#F2EEE6}
#recap .rc-pause{position:absolute;bottom:calc(18px + env(safe-area-inset-bottom));left:0;right:0;text-align:center;font-size:12px;color:rgba(242,238,230,.55);z-index:4}
@media (min-width:900px){#recap .rc-ecran{justify-content:center;padding:96px 8vw}}
@keyframes rc-monte{from{opacity:0;transform:translateY(28px)}to{opacity:1;transform:none}}
@keyframes rc-zoom{from{opacity:0;transform:scale(.86)}to{opacity:1;transform:none}}
#recap .rc-a{animation:rc-monte .7s cubic-bezier(.2,.8,.2,1) both}
#recap .rc-z{animation:rc-zoom .9s cubic-bezier(.2,.8,.2,1) both}
#recap.rc-pause-on .rc-a,#recap.rc-pause-on .rc-z{animation-play-state:paused}
@media (prefers-reduced-motion: reduce){#recap .rc-a,#recap .rc-z{animation:none!important}}
.rc-carte{display:flex;align-items:center;gap:16px;width:100%;box-sizing:border-box;text-align:left;border:0;cursor:pointer;margin:12px 0 8px;padding:8px 0;background:transparent;color:var(--t1,#F2EEE6);font:inherit;min-height:56px}
.rc-carte b{display:block;font-size:20px;font-weight:600;line-height:1.2}
.rc-carte span{display:block;font-size:14px;color:var(--t2,rgba(242,238,230,.75));margin-top:2px}
.rc-carte .rc-an{margin-left:auto;font-size:28px;font-weight:600;color:var(--laiton,#D4A54A);flex:none}
.rc-carte:focus-visible{outline:2px solid #D4A54A;outline-offset:3px}
`;
function poserCss(){if($("#rc-css"))return;const s=document.createElement("style");s.id="rc-css";s.textContent=CSS;document.head.appendChild(s)}

/* ---------- écrans (seulement ceux qui ont des données) ---------- */
function ecrans(d){
  const E=[],an=d.type==="annee";const per=an?d.periode:(MOIS[+d.periode.slice(5,7)]+" "+d.periode.slice(0,4));
  const qui=d.vue==="foyer"?"Le foyer":(d.qui_nom||"");
  E.push({fond:d.fond,h:`<p class="rc-sur rc-a">${esc(qui)}</p><h2 class="rc-geant rc-z">${an?"Ton année<br>"+esc(d.periode):"Ton mois<br>"+esc(per)}</h2>
    <p class="rc-txt rc-a" style="animation-delay:.3s">Ce que ${d.vue==="foyer"?"vous avez":"tu as"} regardé sur la TV, en quelques écrans.</p>
    ${d.reconstitue?`<span class="rc-recon rc-a" style="animation-delay:.5s">En partie reconstitué : la station ne mesure les séances que depuis le 19/12/2026</span>`:""}`});
  E.push({h:`<p class="rc-sur rc-a">${an?"Ton année":"Ton mois"} en chiffres</p><p class="rc-geant rc-z" data-compte="${Math.round(d.heures||0)}">${Math.round(d.heures||0)}</p><p class="rc-txt rc-a" style="margin-top:0">heures devant la TV${d.reconstitue?" (dont "+nb(d.heures_reconstituees)+" h reconstituées)":""}</p>
    <div class="rc-chiffres">${[[d.n_films,"film"],[d.n_episodes,"épisode"],[d.jours_actifs,"jour"]].map(([v,l],i)=>`<div class="rc-a" style="animation-delay:${.35+i*.15}s"><b>${+v||0}</b><span>${l}${(+v||0)>1?"s":""}</span></div>`).join("")}</div>`});
  const teinteT=t=>{let h=0;for(const c of String(t||""))h=(h*31+c.charCodeAt(0))%360;return h};   /* revue design n° 10 : cadre teinté d'après le titre */
  const top=(l,titre,f)=>l&&l.length?{fond:(l.find(x=>x.ba)||{}).ba,h:`<p class="rc-sur rc-a">${titre}</p><ol class="rc-top">${l.map((x,i)=>({x,i})).reverse().map(({x,i},k)=>`<li class="rc-a" style="animation-delay:${.25+k*.55}s;order:${i}"><span class="n">${i+1}</span>${x.poster?`<img src="${esc(x.poster)}" alt="">`:`<span class="vide m-teinte" style="--h:${teinteT(x.titre)}"><svg class="ic" aria-hidden="true"><use href="#i-film"/></svg></span>`}<span class="t">${esc(x.titre)}<small>${esc(f(x))}</small></span></li>`).join("")}</ol>`}:null;
  E.push(top(d.top_films,"Tes films les plus regardés",x=>x.fois>1?x.fois+" fois":nb(x.heures)+" h"));
  E.push(top(d.top_series,"Tes séries les plus regardées",x=>x.episodes+" épisode"+(x.episodes>1?"s":"")+" · "+nb(x.heures)+" h"));
  const s=d.serie_annee;if(s)E.push({h:`<p class="rc-sur rc-a">${an?"Ta série de l'année":"Ta série du mois"}</p>${s.poster?`<img class="rc-affiche rc-z" src="${esc(s.poster)}" alt="">`:""}<h2 class="rc-grand rc-a">${esc(s.titre)}</h2><p class="rc-txt rc-a" style="animation-delay:.3s">${s.episodes} épisode${s.episodes>1?"s":""}, ${nb(s.heures)} h.</p>`});
  const g=(d.genres||[])[0];if(g)E.push({h:`<p class="rc-sur rc-a">Ton genre</p><h2 class="rc-geant rc-z" style="font-size:clamp(52px,15vw,140px)">${esc(g.nom)}</h2><p class="rc-txt rc-a" style="animation-delay:.3s">${g.pct} % de ton temps${(d.genres[1]?", devant "+esc(d.genres[1].nom.toLowerCase()):"")}.</p>`});
  const r=(d.realisateurs||[])[0];if(r)E.push({h:`<p class="rc-sur rc-a">Ton réalisateur</p><h2 class="rc-grand rc-z">${esc(r.nom)}</h2><p class="rc-txt rc-a" style="animation-delay:.3s">${nb(r.heures)} h de ses films.</p>`});
  const a=(d.acteurs||[])[0];if(a)E.push({h:`<p class="rc-sur rc-a">L'acteur que tu as le plus vu</p><h2 class="rc-grand rc-z">${esc(a.nom)}</h2><p class="rc-txt rc-a" style="animation-delay:.3s">${nb(a.heures)} h à l'écran avec lui.</p>`});
  const so=d.soiree;if(so)E.push({h:`<p class="rc-sur rc-a">Ta plus longue soirée</p><p class="rc-geant rc-z" style="font-size:clamp(56px,16vw,140px)">${esc(so.duree)}</p><p class="rc-txt rc-a" style="animation-delay:.3s">${esc(so.date_txt)}.</p><p class="rc-txt rc-a" style="animation-delay:.5s;font-size:15px">${esc((so.titres||[]).slice(0,4).join(" · "))}</p>`});
  const m=d.mois_top;if(m)E.push({h:`<p class="rc-sur rc-a">Ton mois le plus cinéphile</p><h2 class="rc-geant rc-z" style="font-size:clamp(52px,15vw,140px)">${esc(m.libelle.split(" ")[0])}</h2><p class="rc-txt rc-a" style="animation-delay:.3s">${nb(m.heures)} h ce mois-là.</p>`});
  const rv=(d.revus||[])[0];if(rv)E.push({h:`<p class="rc-sur rc-a">Le film revu</p>${rv.poster?`<img class="rc-affiche rc-z" src="${esc(rv.poster)}" alt="">`:""}<h2 class="rc-grand rc-a">${esc(rv.titre)}</h2><p class="rc-txt rc-a" style="animation-delay:.3s">Vu ${rv.fois} fois en entier.</p>`});
  const ps=d.profil_spectateur;if(ps)E.push({h:`<p class="rc-sur rc-a">Ton profil de spectateur</p><h2 class="rc-grand rc-z">${esc(ps.titre)}</h2><p class="rc-txt rc-a" style="animation-delay:.3s">${esc(ps.texte)}</p>`});
  E.push({fin:true,h:`<p class="rc-sur rc-a">${an?"Ton année":"Ton mois"} ${esc(an?d.periode:per)}</p><h2 class="rc-grand rc-z">${esc(d.duree)}</h2>
    <p class="rc-txt rc-a">${(d.top_films||[])[0]?"Film n° 1 : "+esc(d.top_films[0].titre)+". ":""}${(d.top_series||[])[0]?"Série n° 1 : "+esc(d.top_series[0].titre)+".":""}</p>
    <div class="rc-bts rc-a" style="animation-delay:.3s"><button type="button" class="rc-p" data-rc="partager">Partager en image</button><button type="button" class="rc-s" data-rc="revoir">Revoir</button><button type="button" class="rc-s" data-rc="fermer">Fermer</button></div>`});
  return E.filter(Boolean);
}

/* ---------- lecteur ---------- */
let D=null,L=[],i=0,t0=0,reste=DUREE,minut=null,raf=null,pause=false,precedent=null;
function boite(){
  let o=$("#recap");if(o)return o;
  o=document.createElement("div");o.id="recap";o.hidden=true;o.setAttribute("role","dialog");o.setAttribute("aria-modal","true");o.setAttribute("aria-label","Récap");o.tabIndex=-1;
  document.body.appendChild(o);
  let appui=null;
  o.addEventListener("pointerdown",e=>{if(e.target.closest("button"))return;appui=setTimeout(()=>{appui="long";arreter(true)},260)});
  o.addEventListener("pointerup",e=>{if(e.target.closest("button"))return;if(appui==="long"){appui=null;arreter(false);return}clearTimeout(appui);appui=null;
    e.clientX<innerWidth*.3?aller(i-1):aller(i+1)});
  o.addEventListener("pointercancel",()=>{if(appui==="long")arreter(false);clearTimeout(appui);appui=null});
  o.addEventListener("click",e=>{const b=e.target.closest("[data-rc]");if(!b)return;const a=b.dataset.rc;
    if(a==="fermer")fermer();else if(a==="revoir")aller(0);else if(a==="partager")partager()});
  o.addEventListener("keydown",e=>{if(e.key==="Escape"){e.preventDefault();fermer()}else if(e.key==="ArrowRight"){aller(i+1)}else if(e.key==="ArrowLeft"){aller(i-1)}
    else if(e.key===" "&&!e.target.closest("button")){e.preventDefault();arreter(!pause)}
    else if(e.key==="Tab"){const f=[...o.querySelectorAll("button")];if(!f.length){e.preventDefault();return}const k=f.indexOf(document.activeElement);
      if(e.shiftKey&&k<=0){e.preventDefault();f[f.length-1].focus()}else if(!e.shiftKey&&k===f.length-1){e.preventDefault();f[0].focus()}}});
  return o;
}
function arreter(p){pause=p;const o=$("#recap");if(!o)return;o.classList.toggle("rc-pause-on",p);const v=o.querySelector("video");
  if(p){reste-=performance.now()-t0;clearTimeout(minut);if(v)v.pause()}else{t0=performance.now();minut=setTimeout(()=>aller(i+1),Math.max(300,reste));if(v&&!sobre())v.play().catch(()=>{})}
  const pz=o.querySelector(".rc-pause");if(pz)pz.textContent=p?"En pause : relâche pour continuer":""}
function aller(n){
  if(n>=L.length){n=L.length-1;arreter(true);return}
  if(n<0)n=0;i=n;const o=$("#recap"),e=L[i];clearTimeout(minut);cancelAnimationFrame(raf);liberer(o);
  const fond=e.fond&&!sobre()?`<div class="rc-fond"><video src="${esc(e.fond)}" muted playsinline autoplay loop preload="metadata" aria-hidden="true"></video></div>`:"";
  o.innerHTML=`<div class="rc-barres" aria-hidden="true">${L.map((_,k)=>`<i><b style="transform:scaleX(${k<i?1:0})"></b></i>`).join("")}</div>
    <div class="rc-haut"><span class="rc-qui">${esc(D.vue==="foyer"?"Foyer":D.qui_nom||"")} · ${i+1}/${L.length}</span><button type="button" class="rc-x" data-rc="fermer" aria-label="Fermer le récap">${window.ic?window.ic("x"):"×"}</button></div>
    <section class="rc-ecran" aria-live="polite">${fond}<div class="rc-c">${e.h}</div></section><p class="rc-pause" aria-live="polite"></p>`;
  const v=o.querySelector("video");if(v){v.muted=true;v.addEventListener("error",()=>{const f=v.closest(".rc-fond");if(f)f.remove()},{once:true});v.play().catch(()=>{})}
  const c=o.querySelector("[data-compte]");if(c&&!DOUX.matches){const fin=+c.dataset.compte,d0=performance.now();const pas=t=>{const k=Math.min(1,(t-d0)/1400);c.textContent=Math.round(fin*(1-Math.pow(1-k,3)));if(k<1)raf=requestAnimationFrame(pas)};raf=requestAnimationFrame(pas)}
  const barre=o.querySelectorAll(".rc-barres b")[i];
  if(e.fin){if(barre)barre.style.transform="scaleX(1)";pause=false;setTimeout(()=>{const b=o.querySelector(".rc-p");if(b)b.focus()},400);return}
  reste=DUREE;t0=performance.now();pause=false;
  if(barre){if(DOUX.matches)barre.style.transform="scaleX(1)";else{barre.style.transition=`transform ${DUREE}ms linear`;requestAnimationFrame(()=>requestAnimationFrame(()=>{barre.style.transform="scaleX(1)"}))}}
  minut=setTimeout(()=>aller(i+1),DUREE);
  o.querySelectorAll(".rc-barres b").forEach((b,k)=>{if(k===i)return});
}
function fermer(){const o=$("#recap");clearTimeout(minut);cancelAnimationFrame(raf);liberer(o);if(o){o.hidden=true;o.innerHTML=""}document.documentElement.style.overflow="";
  if(location.hash==="#recap")history.back();if(precedent&&precedent.focus)try{precedent.focus()}catch(e){}}
async function ouvrir(periode,foyer){
  poserCss();const o=boite();precedent=document.activeElement;
  o.hidden=false;o.innerHTML=`<section class="rc-ecran"><div class="rc-c"><p class="rc-sur">Récap</p><h2 class="rc-grand">Préparation…</h2></div></section>`;
  document.documentElement.style.overflow="hidden";o.focus();
  try{const pf=(()=>{try{return localStorage.getItem("profil")==="enfants"?"enfants":"parent"}catch(e){return "parent"}})();const r=await fetch(`/w/recap?profil=${pf}&periode=${encodeURIComponent(periode)}${foyer?"&vue=foyer":""}`,{credentials:"same-origin",cache:"no-store"});
    if(!r.ok)throw 0;D=await r.json()}catch(e){o.innerHTML=`<section class="rc-ecran"><div class="rc-c"><h2 class="rc-grand">Récap indisponible pour l'instant.</h2><div class="rc-bts"><button type="button" class="rc-s" data-rc="fermer">Fermer</button></div></div></section>`;return}
  if(D.absent||!(D.heures>0)){o.innerHTML=`<section class="rc-ecran"><div class="rc-c"><p class="rc-sur">Récap</p><h2 class="rc-grand">Rien de regardé sur la période.</h2><div class="rc-bts"><button type="button" class="rc-s" data-rc="fermer">Fermer</button></div></div></section>`;return}
  L=ecrans(D);aller(0);
}
window.recapOuvrir=ouvrir;

/* ---------- carte finale à partager (direction de design : vrai noir, laiton) ---------- */
async function partager(){
  if(!D)return;const d=D,c=document.createElement("canvas");c.width=1080;c.height=1350;const x=c.getContext("2d");
  x.fillStyle="#000";x.fillRect(0,0,1080,1350);x.fillStyle="#D4A54A";x.fillRect(70,90,90,8);
  const an=d.type==="annee",per=an?d.periode:(MOIS[+d.periode.slice(5,7)]+" "+d.periode.slice(0,4));
  x.fillStyle="#D4A54A";x.font="700 40px system-ui,sans-serif";x.fillText(((an?"Mon année ":"Mon mois de ")+per).toUpperCase(),70,170);
  x.fillStyle="#F2EEE6";x.font="800 200px system-ui,sans-serif";x.fillText(d.duree,58,380);
  x.font="500 44px system-ui,sans-serif";x.fillStyle="rgba(242,238,230,.8)";x.fillText(`${d.n_films} film${d.n_films>1?"s":""} · ${d.n_episodes} épisode${d.n_episodes>1?"s":""} · ${d.jours_actifs} jour${d.jours_actifs>1?"s":""}`,70,460);
  let y=560;const bloc=(t,l)=>{if(!l.length)return;x.fillStyle="#D4A54A";x.font="700 34px system-ui,sans-serif";x.fillText(t.toUpperCase(),70,y);y+=60;x.fillStyle="#F2EEE6";x.font="600 46px system-ui,sans-serif";
    l.slice(0,5).forEach((s,k)=>{let txt=(k+1)+"  "+s;while(x.measureText(txt).width>940&&txt.length>4)txt=txt.slice(0,-2);if(txt!==(k+1)+"  "+s)txt+="…";x.fillText(txt,70,y);y+=58});y+=30};
  bloc("Films",(d.top_films||[]).map(f=>f.titre));bloc("Séries",(d.top_series||[]).map(s=>s.titre));
  if(d.profil_spectateur&&y<1220){x.fillStyle="#D4A54A";x.font="700 34px system-ui,sans-serif";x.fillText(d.profil_spectateur.titre.toUpperCase(),70,Math.min(y,1230))}
  x.fillStyle="rgba(242,238,230,.55)";x.font="500 28px system-ui,sans-serif";x.fillText((d.reconstitue?"En partie reconstitué · ":"")+"médiathèque de la maison",70,1300);
  const blob=await new Promise(r=>c.toBlob(r,"image/png"));if(!blob)return;
  const f=new File([blob],"recap-"+d.periode+".png",{type:"image/png"});
  try{if(navigator.canShare&&navigator.canShare({files:[f]})){await navigator.share({files:[f],title:"Mon récap"});return}}catch(err){if(err&&err.name==="AbortError")return}
  const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download=f.name;document.body.appendChild(a);a.click();setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove()},2000);
  if(window.msg)window.msg("Image enregistrée : "+f.name);
}

/* ---------- entrées ---------- */
function anneeRecap(){const d=new Date();return d.getMonth()===11?d.getFullYear():d.getMonth()===0?d.getFullYear()-1:null}
function carteAccueil(){
  const a=anneeRecap(),acc=$("#vue-accueil");if(!acc||!a||document.body.classList.contains("enfants")||$("#rc-carte"))return;poserCss();
  const b=document.createElement("button");b.type="button";b.id="rc-carte";b.className="rc-carte";
  b.innerHTML=`<span style="margin:0"><b>Ton année ${a}</b><span>Tes films, tes séries, tes chiffres : le récap.</span></span><span class="rc-an" aria-hidden="true">${String(a).slice(2)}</span>`;
  if(localStorage.getItem("recap-vu-"+a+"-"+(localStorage.getItem("qui")||"parent")))return;   /* revue design 24/12 (13) : masquée une fois le récap ouvert */
  b.addEventListener("click",()=>{try{localStorage.setItem("recap-vu-"+a+"-"+(localStorage.getItem("qui")||"parent"),"1")}catch(e){}ouvrir(String(a),false);setTimeout(()=>b.remove(),600)});
  const u=$("#d-une");if(u)u.after(b);else acc.prepend(b);   /* après la une : l'image d'abord */
}
function boutonBilan(){
  const barre=document.querySelector("#s-retro .wr-barre");if(!barre||$("#rc-bilan"))return;
  const b=document.createElement("button");b.type="button";b.id="rc-bilan";b.className="puce";b.textContent="Voir le récap";
  b.addEventListener("click",()=>{const sel=$("#wr-per"),p=(sel&&/^\d{4}(-\d{2})?$/.test(sel.value)?sel.value:String(new Date().getFullYear()));
    const f=!!document.querySelector('#s-retro [data-wr-vue="foyer"][aria-checked="true"]');ouvrir(p,f)});
  barre.prepend(b);
}
document.addEventListener("DOMContentLoaded",()=>{carteAccueil();boutonBilan();new MutationObserver(()=>boutonBilan()).observe(document.body,{childList:true,subtree:false})});
if(document.readyState!=="loading"){carteAccueil();boutonBilan()}
})();
