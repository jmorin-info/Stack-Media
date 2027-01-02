/* navigation.js (pwa-suite-20261224, lot 1 du 25/12/2026) : barre du bas à cinq entrées (Accueil, Médiathèque, Sorties, Ma liste, Plus),
   rail de gauche de 88 px dès 900 px (plan/maquettes-interface-20261225/src/socle.css), loupe en haut (design.js), bouton TV rangé
   dans l'en-tête à côté de la loupe, vue « Médiathèque » (GET /w/mediatheque, mediatheque.py ; Collections en rayon depuis /w/collections),
   vue « Demandes » sous « Plus » (section « En cours » de l'accueil déplacée) avec un rappel en bas de l'accueil.
   Chargé après tous les scripts de la page : la barre garde son élément (nav.vues), ses liens et le bouton « Plus » ; seuls l'ordre,
   l'apparence et deux entrées changent. Aucune requête vers un tiers ici ; aucune écriture. */
(()=>{
"use strict";
const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];
const I=(n,t)=>`<svg class="ic" aria-hidden="true"${t?` width="${t}" height="${t}"`:""}><use href="#i-${n}"/></svg>`;
const E=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const nav=$("nav.vues");if(!nav)return;

/* ---------- icônes (Lucide, ISC) ---------- */
document.body.insertAdjacentHTML("afterbegin",`<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">
<symbol id="i-library" viewBox="0 0 24 24"><path d="m16 6 4 14"/><path d="M12 6v14"/><path d="M8 8v12"/><path d="M4 4v16"/></symbol>
<symbol id="i-inbox" viewBox="0 0 24 24"><polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/></symbol>
</svg>`);

/* ---------- apparence : valeurs du socle des maquettes (barre 56 px, icône 22 px, libellé 12 px, rail 88 px, entrées 64 px) ---------- */
const st=document.createElement("style");st.id="nav5-style";st.textContent=`
html body #nav5{position:fixed!important;left:0!important;right:0!important;bottom:0!important;top:auto!important;z-index:50!important;display:flex!important;flex-direction:row!important;
  justify-content:stretch!important;align-items:stretch!important;gap:0!important;margin:0!important;padding:0 4px env(safe-area-inset-bottom)!important;width:auto!important;max-width:none!important;
  height:auto!important;min-height:0!important;background:var(--s0)!important;border:0!important;border-radius:0!important;box-shadow:0 -1px 0 var(--s3)!important;
  -webkit-backdrop-filter:none!important;backdrop-filter:none!important;transform:none!important;overflow:visible!important}
html body #nav5>*{display:none!important}
html body #nav5>a[data-v="accueil"],html body #nav5>a[data-v="mediatheque"],html body #nav5>a[data-v="calendrier"],html body #nav5>a[data-v="ma-liste"],html body #nav5>#onglet-plus,html body.enfants #nav5>#nav-profils{
  display:flex!important;flex:1 1 0!important;min-width:0!important;width:auto!important;min-height:56px!important;height:auto!important;flex-direction:column!important;align-items:center!important;
  justify-content:center!important;gap:3px!important;padding:0!important;margin:0!important;border:0!important;border-radius:var(--r-s,6px)!important;background:transparent!important;
  color:var(--t2)!important;font-size:12px!important;font-weight:400!important;line-height:1.2!important;letter-spacing:0!important;text-decoration:none!important;box-shadow:none!important;
  position:relative!important;order:0!important;white-space:nowrap}
html body #nav5>a[aria-current="page"],html body #nav5>#onglet-plus.actif,html body #nav5>#onglet-plus[aria-expanded="true"]{color:var(--laiton)!important;font-weight:600!important}
html body #nav5>a::before,html body #nav5>a::after,html body #nav5>#onglet-plus::before{display:none!important}
html body #nav5 .ic{display:block!important;width:22px!important;height:22px!important;flex:none}
html body #nav5 #p-encours{position:absolute!important;top:4px;left:calc(50% + 6px);min-width:18px;height:18px;padding:0 5px;border-radius:999px;background:var(--t1);color:var(--s0);
  font-size:12px;font-weight:600;line-height:18px;text-align:center;margin:0}
html body #nav5 #p-encours.masque{display:none!important}
html body #nav5>a:focus-visible,html body #nav5>#onglet-plus:focus-visible{outline:2px solid var(--laiton)!important;outline-offset:-2px}
html body #menu-plus a[data-mv="collections"]{display:none!important}
@media(min-width:900px){
  html body{padding-left:88px!important}
  html body #nav5{right:auto!important;top:0!important;bottom:0!important;width:88px!important;flex-direction:column!important;justify-content:flex-start!important;gap:4px!important;
    padding:24px 8px!important;box-shadow:1px 0 0 var(--s3)!important}
  html body #nav5>a[data-v],html body #nav5>#onglet-plus{flex:none!important;min-height:64px!important}
  html body #menu-plus:not([hidden]){left:96px!important;right:auto!important;top:auto!important;bottom:16px!important}
}
/* bouton TV : dans l'en-tête, à côté de la loupe ; pastille verte quand la télé lit */
html body #d-actions #tv-pastille{position:relative!important;inset:auto!important;display:grid!important;place-items:center!important;width:44px!important;height:44px!important;
  min-width:44px!important;min-height:44px!important;padding:0!important;margin:0!important;border:0!important;border-radius:50%!important;background:transparent!important;
  color:var(--t1)!important;box-shadow:none!important;opacity:1!important;font-size:0!important;order:0!important;z-index:auto!important}
html body #d-actions #tv-pastille .tv-txt{display:none!important}
html body #d-actions #tv-pastille .ic{width:22px!important;height:22px!important}
html body #d-actions #tv-pastille .pt{position:absolute!important;top:8px!important;right:8px!important;left:auto!important;width:8px!important;height:8px!important;border-radius:50%;background:var(--t3)}
html body #d-actions #tv-pastille.lit .pt{background:var(--ok)!important}
html body #d-actions #tv-pastille:focus-visible{outline:2px solid var(--laiton)!important}
/* Médiathèque */
#vue-mediatheque .md-seg,#vue-mediatheque .md-fil{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 0}
#vue-mediatheque .md-fil .n{font-weight:400;margin-left:6px;color:var(--t2);font-variant-numeric:tabular-nums}#vue-mediatheque .md-fil .puce:disabled{opacity:.45}
#vue-mediatheque .md-seg .n{font-weight:400;margin-left:4px;font-variant-numeric:tabular-nums}
#vue-mediatheque .md-outils{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:8px 0 0}
#vue-mediatheque .md-outils select{min-height:44px;border-radius:999px;background:var(--s2);color:var(--t1);border:0;font:inherit;font-size:14px;padding:0 14px}
html body #vue-mediatheque .md-fil{display:flex;flex-wrap:nowrap;gap:8px;overflow-x:auto;max-width:none;width:auto;margin:0 -16px;padding:2px 16px;scrollbar-width:none}
#vue-mediatheque .md-fil::-webkit-scrollbar{display:none}#vue-mediatheque .md-fil .puce{flex:none;margin:0}
html body #vue-mediatheque .md-outils{display:flex;flex-wrap:wrap;gap:8px}html body #vue-mediatheque .md-outils>.md-fil{flex:1 0 100%}
@media(min-width:900px){html body #vue-mediatheque .md-fil{margin:0;padding:2px 0}}
#vue-mediatheque .md-compte{margin:12px 0 8px;font-size:14px;color:var(--t2)}
#md-grille{display:grid;grid-template-columns:repeat(auto-fill,minmax(104px,1fr));gap:16px 8px;margin:0;padding:0;list-style:none}
@media(min-width:900px){#md-grille{grid-template-columns:repeat(auto-fill,minmax(148px,1fr));gap:20px 12px}}
#md-grille .md-t,#md-coll-l .md-t{display:block;width:100%;min-height:44px;padding:0;border:0;background:none;color:inherit;text-align:left;cursor:pointer;border-radius:var(--r-s,6px);font:inherit}
.md-aff{position:relative;display:block;aspect-ratio:2/3;border-radius:var(--r-s,6px);overflow:hidden;background:var(--s2)}
.md-aff img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}
.md-mono{position:absolute;inset:0;display:grid;place-items:center;padding:8px;text-align:center;font-size:14px;font-weight:600;color:var(--t1);background:hsl(var(--h,30) 18% 18%)}
html[data-theme="clair"] .md-mono{background:hsl(var(--h,30) 25% 86%)}
.md-vu{position:absolute;left:6px;top:6px;display:inline-flex;align-items:center;gap:4px;padding:3px 6px;border-radius:4px;font-size:12px;font-weight:600;line-height:1.25;color:#F2EEE6;background:rgba(0,0,0,.72)}.md-vu .ic{width:12px;height:12px}
.md-t .tm{display:block;font-size:12px;color:var(--t2);margin-top:6px;line-height:1.35;font-variant-numeric:tabular-nums}
.md-t .tm b{color:var(--t1);font-weight:600;font-size:14px;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;line-clamp:2;overflow:hidden;overflow-wrap:break-word}
.md-t:active .md-aff{transform:scale(.96)}
.md-t:focus-visible{outline:2px solid var(--laiton);outline-offset:2px}
#md-plus{display:flex;margin:20px auto 0;min-height:44px}
#vue-mediatheque .md-vide{padding:24px 0;color:var(--t2)}
#vue-mediatheque .md-vide button{margin-top:12px}
#md-coll .rayon-t{display:flex;align-items:center;gap:8px;min-height:44px;margin:16px 0 4px}#md-coll .rayon-t h2{flex:1;min-width:0;margin:0;font-size:20px}
#md-coll .rayon-t a{flex:none;min-height:44px;display:inline-flex;align-items:center;gap:2px;font-size:14px;font-weight:600;color:var(--t2);text-decoration:none;padding-left:12px}
#md-coll-l{display:flex;gap:12px;overflow-x:auto;margin:0 -16px;padding:0 16px;list-style:none;scrollbar-width:none;scroll-snap-type:x proximity;scroll-padding-left:16px}
#md-coll-l::-webkit-scrollbar{display:none}#md-coll-l>li{flex:none;width:240px;scroll-snap-align:start}
@media(min-width:900px){#md-coll-l{margin:0;padding:0;scroll-padding-left:0}#md-coll-l>li{width:300px}}
.md-mos{display:grid;grid-template-columns:repeat(3,1fr);gap:2px;border-radius:var(--r,12px);overflow:hidden;background:var(--s2)}
.md-mos .md-aff{border-radius:0}
/* Demandes */
/* groupes, cartes et état vide de la vue Demandes : demandes.js */
#s-dm-rappel{margin:32px 0 0}
#s-dm-rappel button{display:flex;align-items:center;gap:12px;width:100%;min-height:56px;padding:8px 16px;border:0;border-radius:var(--r,12px);background:var(--s1);color:var(--t1);font:inherit;text-align:left;cursor:pointer}
#s-dm-rappel button .ic{width:22px;height:22px;color:var(--t2);flex:none}
#s-dm-rappel button span{flex:1;min-width:0}#s-dm-rappel small{display:block;color:var(--t2);font-size:12px;margin-top:2px}
#s-dm-rappel button:focus-visible{outline:2px solid var(--laiton)}
#vue-mediatheque [hidden],#vue-demandes [hidden]{display:none!important}
.md-sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
@media (prefers-reduced-motion: reduce){.md-t:active .md-aff{transform:none}}
`;document.head.appendChild(st);

/* ---------- la barre : hors de l'en-tête, cinq entrées dans l'ordre ---------- */
nav.id="nav5";nav.setAttribute("aria-label","Navigation principale");document.body.appendChild(nav);
const lien=(v)=>nav.querySelector(`a[data-v="${v}"]`);
const acc=lien("accueil"),cal=lien("calendrier"),liste=lien("ma-liste"),bp=$("#onglet-plus");
let med=document.createElement("a");med.href="#mediatheque";med.dataset.v="mediatheque";med.innerHTML=`${I("library")}<span>Médiathèque</span>`;
if(acc){const pe=acc.querySelector("#p-encours");acc.innerHTML=`${I("house")}<span>Accueil</span>`;if(pe&&bp)bp.appendChild(pe)}
if(cal)cal.innerHTML=`${I("calendar-days")}<span>Sorties</span>`;
if(liste)liste.innerHTML=`${I("bookmark")}<span>Ma liste</span>`;
[acc,med,cal,liste,bp].forEach(x=>{if(x)nav.appendChild(x)});
if(bp){bp.setAttribute("aria-label","Plus : Demandes, Pour toi, Mes notes, Gardés, Bilan, Santé, Réglages, Aide")}

/* bouton TV : dans l'en-tête, avant la loupe */
function rangerTV(){const tv=$("#tv-pastille"),act=$("#d-actions");if(!tv||!act||tv.parentNode===act)return;act.insertBefore(tv,act.firstChild)}
rangerTV();

/* idées d'ergonomie (29/12), I2 : la loupe dans la barre du bas, à portée du pouce (téléphone et tablette : 360 à 899 px). C'est le MÊME bouton
   #d-loupe (même action, même nom accessible), déplacé de l'en-tête vers la barre ; rail de gauche (900 px et plus), très petit écran et profil
   Enfants : il reste dans l'en-tête. Apparence : bloc idees-ergonomie-20261229 de page.html. */
{const lp=$("#d-loupe"),mq=matchMedia("(min-width:360px) and (max-width:899px)");
 if(lp){
  if(!lp.querySelector("span"))lp.insertAdjacentHTML("beforeend","<span>Recherche</span>");
  /* choix du 30/12 : en Verre seulement (rond détaché) ; en Classique, la loupe reste dans l'en-tête (six onglets trop serrés à 390 px) */
  const rangerLoupe=()=>{const bas=mq.matches&&!document.body.classList.contains("enfants")&&document.documentElement.getAttribute("data-style")==="verre",act=$("#d-actions");
    if(bas){if(lp.parentNode!==nav||nav.lastElementChild!==lp)nav.appendChild(lp)}
    else if(act&&lp.parentNode!==act)act.insertBefore(lp,act.querySelector("#d-avatar"))};
  rangerLoupe();mq.addEventListener("change",rangerLoupe);
  new MutationObserver(rangerLoupe).observe(document.body,{attributes:true,attributeFilter:["class"]});
  new MutationObserver(rangerLoupe).observe(nav,{childList:true});
  new MutationObserver(rangerLoupe).observe(document.documentElement,{attributes:true,attributeFilter:["data-style"]});
 }}

/* entrée active : d'après la vue affichée (Collections = Médiathèque ; Demandes, Pour toi, Gardés, Bilan… = Plus) */
const ENTREE={accueil:"accueil",mediatheque:"mediatheque",collections:"mediatheque",calendrier:"calendrier","ma-liste":"ma-liste"};
function allumer(){
  if(document.body.classList.contains("d-cherche"))return;
  const v=document.body.dataset.vue||"accueil",e=document.body.classList.contains("enfants")&&v!=="calendrier"?"accueil":ENTREE[v];
  nav.querySelectorAll("a[data-v]").forEach(a=>{if(e&&a.dataset.v===e)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current")});
  if(bp)bp.classList.toggle("actif",!e);
}
new MutationObserver(allumer).observe(document.body,{attributes:true,attributeFilter:["data-vue","class"]});

/* ---------- vues ---------- */
const main=$("main");
const vM=document.createElement("div");vM.className="vue";vM.id="vue-mediatheque";vM.hidden=true;
vM.innerHTML=`<section><h2 class="md-sr">Chez toi</h2>
<div class="md-seg" role="group" aria-label="Genre">
<button type="button" class="puce" data-mg="films" aria-pressed="true">Films<span class="n" id="md-n-films"></span></button>
<button type="button" class="puce" data-mg="series" aria-pressed="false">Séries<span class="n" id="md-n-series"></span></button>
<button type="button" class="puce" data-mg="animes" aria-pressed="false">Animés<span class="n" id="md-n-animes"></span></button></div>
<div class="md-outils"><div class="md-fil" role="group" aria-label="Filtres" id="md-fil">
<button type="button" class="puce" data-mf="jamais" aria-pressed="false">Jamais vu<span class="n"></span></button>
<button type="button" class="puce" data-mf="fr" aria-pressed="false">En français<span class="n"></span></button>
<button type="button" class="puce" data-mf="4k" aria-pressed="false">4K<span class="n"></span></button>
<button type="button" class="puce" data-mf="fel" aria-pressed="false">Dolby Vision FEL<span class="n"></span></button>
<button type="button" class="puce" data-mf="dv" aria-pressed="false">Dolby Vision<span class="n"></span></button>
<button type="button" class="puce" data-mf="atmos" aria-pressed="false">Atmos<span class="n"></span></button>
<button type="button" class="puce" data-mf="dtsx" aria-pressed="false">DTS:X<span class="n"></span></button>
<button type="button" class="puce" data-mf="court" aria-pressed="false">Moins de 2 h<span class="n"></span></button>
<button type="button" class="puce" data-mf="enf" aria-pressed="false">Pour les enfants<span class="n"></span></button>
<button type="button" class="puce" data-mf="sans_perte" aria-pressed="false">Son sans perte<span class="n"></span></button>
<button type="button" class="puce" data-mf="imax" aria-pressed="false">IMAX<span class="n"></span></button>
<button type="button" class="puce" data-mf="longue" aria-pressed="false">Version longue<span class="n"></span></button></div>
<select id="md-genre" aria-label="Genre"><option value="">Tous les genres</option></select>
<select id="md-tri" aria-label="Trier"><option value="recent">Arrivés récemment</option><option value="titre">Par titre</option><option value="annee">Par année</option></select></div>
<p class="md-compte" id="md-compte" aria-live="polite"></p>
<ul id="md-grille"></ul><div id="md-fin" aria-hidden="true"></div>
<button type="button" class="bt petit" id="md-plus" hidden>Afficher plus</button></section>
<section id="md-coll" hidden><div class="rayon-t"><h2>Collections</h2><a href="#collections" id="md-coll-tout">Tout voir ${I("chevron-right")}</a></div><ul id="md-coll-l"></ul></section>`;   /* lot A 26/12 (constat 13) : le rayon Collections passe sous la grille ; la première affiche monte */
const vD=document.createElement("div");vD.className="vue";vD.id="vue-demandes";vD.hidden=true;
vD.innerHTML=`<h2 class="md-sr">Demandes</h2>`;
if(main){main.appendChild(vM);main.appendChild(vD)}
/* « En cours » (les demandes en route) quitte l'accueil pour la vue Demandes ; rappel en bas de l'accueil */
{const se=$("#s-encours");if(se)vD.insertBefore(se,null)}
const vA=$("#vue-accueil");
if(vA){const r=document.createElement("section");r.id="s-dm-rappel";r.setAttribute("aria-label","Demandes");
  r.innerHTML=`<button type="button" id="dm-rappel">${I("inbox")}<span><span id="dm-rappel-t">Tes demandes</span><small id="dm-rappel-s">Ce qui arrive bientôt chez toi</small></span>${I("chevron-right")}</button>`;
  vA.appendChild(r);r.querySelector("button").addEventListener("click",()=>aller("demandes"))}
/* idees-20261226 : tant qu'une demande est à suivre (en route, pas encore trouvée, souci), le rappel monte sous « Reprendre » (rang lu par vitrine.js) ;
   sinon il reste en bas, comme décidé le 25/12. Rien n'est réécrit si le texte ou la place ne changent pas. */
const ecrire=(el,v)=>{if(el&&el.textContent!==v)el.textContent=v};
function monter(h){const r=$("#s-dm-rappel"),v=h?"1":"";if(!r||(r.dataset.haut||"")===v)return;if(v)r.dataset.haut=v;else delete r.dataset.haut;if(typeof window.accueilRanger==="function")window.accueilRanger()}
function rappel(){
  const p=$("#p-encours"),n=p&&!p.classList.contains("masque")?parseInt(p.textContent,10)||0:0;
  const t=$("#dm-rappel-t"),s=$("#dm-rappel-s");if(!t)return;
  if(window.dmResume){const r=window.dmResume();ecrire(t,r.t);ecrire(s,r.s);monter(r.haut===true);return}   // demandes.js : « en route » ne compte que ce qui l'est
  ecrire(t,n?(n===1?"1 demande en route":n+" demandes en route"):"Tes demandes");
  ecrire(s,n?(n===1?"Touche pour voir où elle en est":"Touche pour voir où elles en sont"):"Rien en route pour l'instant");monter(n>0);
}
{const p=$("#p-encours");if(p)new MutationObserver(rappel).observe(p,{childList:true,characterData:true,subtree:true,attributes:true,attributeFilter:["class"]});rappel()}
window.dmRappel=rappel;

const orig=window.montrerVue;
window.montrerVue=function(v,depuisHash){
  if(v!=="mediatheque"&&v!=="demandes")return orig.apply(this,arguments);
  vueCour=v;document.body.dataset.vue=v;
  $$(".vue").forEach(el=>el.hidden=el.id!=="vue-"+v);
  try{stock.set("vue",v)}catch(e){}
  if(v==="mediatheque")charger();
};
function aller(v){
  if(window.designRecherche&&document.body.classList.contains("d-cherche"))window.designRecherche.fermer();
  if(vueCour===v){scrollTo({top:0,behavior:"smooth"});return}
  history.replaceState(null,"","#"+v);window.montrerVue(v);scrollTo({top:0});
}
med.addEventListener("click",e=>{e.preventDefault();aller("mediatheque")});
$("#md-coll-tout").addEventListener("click",e=>{e.preventDefault();window.collecAller()});

/* entrée « Demandes » en tête de « Plus » (après le rangement de design.js) */
function entreePlus(){
  const mp=$("#menu-plus");if(!mp||mp.querySelector('[data-mv="demandes"]'))return;
  const g=mp.querySelector(".d-liste");if(!g)return;
  const a=document.createElement("a");a.href="#demandes";a.dataset.mv="demandes";
  a.innerHTML=`${I("inbox")}<span>Demandes<small>Ce qui est en route</small></span>`;
  a.addEventListener("click",e=>{e.preventDefault();aller("demandes")});
  g.insertBefore(a,g.firstChild);
}
setTimeout(entreePlus,120);addEventListener("load",()=>setTimeout(()=>{entreePlus();rangerTV()},120));

/* ---------- Médiathèque : données (lecture tolérante : champ absent ou d'un autre type = valeur neutre) ---------- */
let D=null,GENRE_F="",GENRE="films",FIL=new Set(),TRI="recent",N=0,charge=false,COLL=false;
const PAS=60;
const txt=x=>typeof x==="string"?x:"";
const nb=x=>typeof x==="number"&&isFinite(x)?x:0;
const teinte=s=>{let h=0;for(const c of String(s))h=(h*31+c.charCodeAt(0))%360;return h};
const ini=s=>String(s).split(/\s+/).filter(w=>/^[A-Za-zÀ-ÿ0-9]/.test(w)).slice(0,2).map(w=>w[0].toUpperCase()).join("")||"·";
function propre(r){
  const t=Array.isArray(r&&r.titres)?r.titres:[];
  return t.filter(x=>x&&typeof x==="object"&&txt(x.ti)&&nb(x.id)).map(x=>({c:txt(x.c),t:x.t==="tv"?"tv":"movie",id:nb(x.id),ti:txt(x.ti),a:nb(x.a)||null,
    p:txt(x.p),an:x.an===true,f:(Array.isArray(x.f)?x.f.filter(y=>typeof y==="string"):[]).concat(x.v===false?["jamais"]:[]),aj:nb(x.aj),d:nb(x.d),v:x.v===true,en:nb(x.en),
    g:Array.isArray(x.g)?x.g.filter(y=>typeof y==="string"):[]}));
}
/* audit 26/12 : la liste affichée est relue au bout de 5 min (retour sur l'onglet ou au premier plan) : avant, une application restée ouverte gardait
   la liste du premier jour. L'écran n'est redessiné que si la liste a changé, avec autant d'affiches qu'avant. */
let LU_A=0,LU_T="";const vieux=()=>Date.now()-LU_A>300000;
document.addEventListener("retour-app",()=>{if(charge&&vueCour==="mediatheque"&&vieux())charger(false,true)});   /* lot A 26/12 : retour au premier plan limité (page.html) */
async function charger(force,muet){
  const garde=charge&&!force;
  if(garde){if(!muet){rendre();if(!COLL)collections()}if(!vieux())return;LU_A=Date.now()}
  else $("#md-compte").textContent="Chargement…";
  const pr=typeof profil==="string"?profil:"parent";
  let r=null;try{r=await j("/w/mediatheque?profil="+encodeURIComponent(pr))}catch(e){r=null}
  if(garde&&(!r||r.ok===false||!charge||pr!==profil))return;   /* la liste déjà affichée reste */
  if(r&&r.ok!==false){LU_A=typeof HORS!=="undefined"&&HORS?0:Date.now();const t=JSON.stringify(r.titres);if(garde&&t===LU_T)return;LU_T=t}
  if(garde){const n=N;D=propre(r);rendre();while(N<n&&N<L.length)suite();return}
  if(!r||r.ok===false){D=null;charge=false;$("#md-grille").innerHTML="";$("#md-plus").hidden=true;
    $("#md-compte").innerHTML=`<span class="md-vide" style="display:block">La médiathèque n'est pas lisible pour l'instant.<br><button type="button" class="bt petit" id="md-re">Réessayer</button></span>`;
    const b=$("#md-re");if(b)b.addEventListener("click",()=>charger(true));return}
  D=propre(r);charge=true;rendre();collections();
}
function groupe(x){return x.an?"animes":x.t==="tv"?"series":"films"}
function filtres(){
  let l=D.filter(x=>groupe(x)===GENRE);
  FIL.forEach(f=>{l=l.filter(x=>x.f.includes(f))});
  if(GENRE_F)l=l.filter(x=>x.g.includes(GENRE_F));
  const fr=new Intl.Collator("fr",{sensitivity:"base",ignorePunctuation:true});
  if(TRI==="titre")l.sort((a,b)=>fr.compare(a.ti,b.ti));
  else if(TRI==="annee")l.sort((a,b)=>(b.a||0)-(a.a||0)||fr.compare(a.ti,b.ti));
  else l.sort((a,b)=>b.aj-a.aj||fr.compare(a.ti,b.ti));
  return l;
}
function tuile(x){
  const o={type:x.t,tmdb:x.id,titre:x.ti,poster:x.p,annee:x.a,_m:"mediatheque"};
  const k=typeof garder==="function"?garder(o):"";
  const img=x.p&&/^(https:\/\/|\/w\/img\/)/.test(x.p)?`<img src="${E(x.p)}" alt="" loading="lazy" decoding="async" width="200" height="300">`:`<span class="md-mono" style="--h:${teinte(x.ti)}" aria-hidden="true">${E(ini(x.ti))}</span>`;
  return `<li><button type="button" class="md-t" data-a="fiche" data-k="${E(k)}" aria-label="${E(x.ti)}${x.a?", "+x.a:""}${x.v?", vu":""}"><span class="md-aff">${img}${x.v?`<span class="md-vu">${I("check")}Vu</span>`:""}</span><span class="tm"><b>${E(x.ti)}</b>${[x.a||"",x.t==="movie"&&x.d?(x.d>=60?Math.floor(x.d/60)+" h "+String(x.d%60).padStart(2,"0"):x.d+" min"):x.en&&!x.v?x.en+(x.en>1?" épisodes vus":" épisode vu"):""].filter(Boolean).join(" · ")}</span></button></li>`;
}
let L=[];
function rendre(){
  if(!D)return;
  const n={films:0,series:0,animes:0};D.forEach(x=>n[groupe(x)]++);
  for(const g in n){const s=$("#md-n-"+g);if(s)s.textContent=" "+n[g]}
  $$("#vue-mediatheque [data-mg]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.mg===GENRE)));
  /* un filtre qui ne sépare rien dans l'onglet ouvert n'est pas proposé ; genres : ceux de l'onglet, les plus fournis d'abord */
  const LO=D.filter(x=>groupe(x)===GENRE),nf={};LO.forEach(x=>x.f.forEach(f=>{nf[f]=(nf[f]||0)+1}));let avecF=false;
  $$("#vue-mediatheque [data-mf]").forEach(b=>{const f=b.dataset.mf,ok=nf[f]>0&&(nf[f]<LO.length||FIL.has(f));b.hidden=!ok;if(ok)avecF=true;else FIL.delete(f)});
  $("#md-fil").hidden=!avecF;
  {const g=new Map();LO.forEach(x=>x.g.forEach(y=>g.set(y,(g.get(y)||0)+1)));const G=[...g].filter(y=>y[1]>=3).sort((a,b)=>b[1]-a[1]).map(y=>y[0]),s=$("#md-genre");
    if(GENRE_F&&!G.includes(GENRE_F))GENRE_F="";const h='<option value="">Tous les genres</option>'+G.map(y=>`<option value="${E(y)}">${E(y)}</option>`).join("");
    if(s.dataset.h!==h){s.innerHTML=h;s.dataset.h=h}s.value=GENRE_F;s.hidden=!G.length}
  $$("#vue-mediatheque [data-mf]").forEach(b=>b.setAttribute("aria-pressed",String(FIL.has(b.dataset.mf))));
  /* vague4 (idée n° 1, réécrite) : filtres combinables ; chaque puce dit combien il resterait de titres en l'ajoutant aux filtres choisis */
  {const base=LO.filter(x=>[...FIL].every(f=>x.f.includes(f))&&(!GENRE_F||x.g.includes(GENRE_F)));
    $$("#vue-mediatheque [data-mf]").forEach(b=>{if(b.hidden)return;const f=b.dataset.mf,on=FIL.has(f),k=on?base.length:base.filter(x=>x.f.includes(f)).length,n=b.querySelector(".n");
      const t=" "+k;if(n&&n.textContent!==t)n.textContent=t;b.disabled=!on&&!k;
      const lib=b.firstChild.textContent.trim()+", "+k+" "+(k>1?"titres":"titre");if(b.getAttribute("aria-label")!==lib)b.setAttribute("aria-label",lib)})}
  L=filtres();N=0;$("#md-grille").innerHTML="";
  const nom={films:["film","films"],series:["série","séries"],animes:["animé","animés"]}[GENRE];
  if(!L.length){
    $("#md-compte").innerHTML=FIL.size||GENRE_F?`<span class="md-vide" style="display:block">Rien ici avec ces filtres.<br><button type="button" class="bt petit" id="md-sansf">Retirer les filtres</button></span>`
      :`<span class="md-vide" style="display:block">Aucun ${nom[0]} chez toi pour l'instant.</span>`;
    const b=$("#md-sansf");if(b)b.addEventListener("click",()=>{FIL.clear();GENRE_F="";rendre()});
    $("#md-plus").hidden=true;return}
  $("#md-compte").textContent=L.length===1?`1 ${nom[0]} chez toi`:`${L.length} ${nom[1]} chez toi`;
  suite();
}
function suite(){
  if(N>=L.length)return;
  $("#md-grille").insertAdjacentHTML("beforeend",L.slice(N,N+PAS).map(tuile).join(""));N=Math.min(L.length,N+PAS);
  $("#md-plus").hidden=N>=L.length;
}
$("#md-plus").addEventListener("click",suite);
if("IntersectionObserver" in window)new IntersectionObserver(es=>{if(es.some(e=>e.isIntersecting)&&!vM.hidden&&D)suite()},{rootMargin:"600px 0px"}).observe($("#md-fin"));
vM.addEventListener("click",e=>{
  const g=e.target.closest("[data-mg]");if(g){GENRE=g.dataset.mg;rendre();return}
  const f=e.target.closest("[data-mf]");if(f){FIL.has(f.dataset.mf)?FIL.delete(f.dataset.mf):FIL.add(f.dataset.mf);rendre();return}
  const c=e.target.closest("[data-mcoll]");if(c){if(typeof window.collecOuvrir==="function")window.collecOuvrir(c.dataset.mcoll);return}
});
$("#md-tri").addEventListener("change",e=>{TRI=e.target.value;rendre()});
$("#md-genre").addEventListener("change",e=>{GENRE_F=e.target.value;rendre()});
window.mdOuvrir=(g,ge)=>{GENRE=["films","series","animes"].includes(g)?g:"films";FIL.clear();GENRE_F=ge||"";aller("mediatheque");if(D)rendre()};   /* « Tout voir » d'un rayon de l'accueil */

/* Collections en rayon : la première de chaque famille (sagas, réalisateurs, vitrines…) */
async function collections(){
  COLL=true;let r=null;
  try{r=await j("/w/collections?profil="+encodeURIComponent(typeof profil==="string"?profil:"parent"))}catch(e){r=null}
  const cs=Array.isArray(r&&r.collections)?r.collections:[];const vus=new Set(),choix=[];
  for(const c of cs){if(!c||typeof c!=="object"||!txt(c.id)||!txt(c.titre)||vus.has(c.groupe))continue;vus.add(c.groupe);choix.push(c);if(choix.length>=10)break}
  const s=$("#md-coll");if(!choix.length){s.hidden=true;return}
  $("#md-coll-l").innerHTML=choix.map(c=>{
    const it=(Array.isArray(c.items)?c.items:[]).filter(x=>x&&typeof x==="object").slice(0,3);
    const mos=[0,1,2].map(i=>{const x=it[i];const p=x&&txt(x.poster);return `<span class="md-aff">${p&&/^(https:\/\/|\/w\/img\/)/.test(p)?`<img src="${E(p.replace("/original/","/w185/"))}" alt="" loading="lazy" decoding="async" width="120" height="180">`:`<span class="md-mono" style="--h:${teinte(c.titre+i)}"></span>`}</span>`}).join("");
    const n=nb(c.n);
    return `<li><button type="button" class="md-t" data-mcoll="${E(c.id)}" aria-label="${E(c.titre)}${n?", "+n+" titres":""}"><span class="md-mos">${mos}</span><span class="tm"><b>${E(c.titre)}</b>${n?n+(n>1?" titres":" titre"):""}</span></button></li>`}).join("");
  s.hidden=false;
}
/* changement de profil : la liste est refaite (filtrée côté serveur) */
{let enf=document.body.classList.contains("enfants");
 new MutationObserver(()=>{const x=document.body.classList.contains("enfants");if(x===enf)return;enf=x;charge=false;COLL=false;if(vueCour==="mediatheque")charger(true)})
   .observe(document.body,{attributes:true,attributeFilter:["class"]})}

/* idees-vague2-b (26/12) : adresses directes des raccourcis (icône de l'application, app « Raccourcis » d'iOS) : #ce-soir ouvre « Ce soir »
   par-dessus l'accueil, #reprendre amène à « Reprendre » ; l'adresse redevient #accueil (le retour ferme la feuille, rien de plus). */
function raccourci(){
  const h=(location.hash||"").slice(1);if(h!=="ce-soir"&&h!=="reprendre")return;
  history.replaceState(null,"","#accueil");window.montrerVue("accueil");
  let n=0;const B=document.body,pret=()=>h==="ce-soir"?typeof window.ceSoirOuvrir==="function":B.classList.contains("ac-ok");
  (function go(){if(!pret()&&++n<40)return setTimeout(go,150);
    if(h==="ce-soir"){if(window.ceSoirOuvrir)window.ceSoirOuvrir("");return}
    const s=$("#s-reprendre");if(s&&B.classList.contains("ac-rep")){s.scrollIntoView({block:"start"});const c=s.querySelector("button,a");if(c)c.focus({preventScroll:true})}
    else if(typeof msg==="function")msg("Rien à reprendre en ce moment.")})();
}
addEventListener("hashchange",raccourci);setTimeout(raccourci,0);

/* ouverture directe (#mediatheque, #demandes, ou la dernière vue gardée) */
{const h=(location.hash||"").slice(1);if(h==="mediatheque"||h==="demandes")window.montrerVue(h,true)}
allumer();
})();
