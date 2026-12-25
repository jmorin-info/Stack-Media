/* pwa-suite-20261224 (lot I, n° 1) : lexique au toucher. Dans les feuilles de versions (« Versions et qualité », « Choisir la version »,
   « À choisir », version gardée), chaque étiquette connue (MULTi, VFF, Remux, HDR10+…) est soulignée en pointillé ; au toucher, une bulle de
   trois lignes : le mot, son sens, ce que cela change chez toi. Lexique complet : Plus › Aide › « Lexique », par familles.
   Les textes sont tous dans lexique_textes.js (un seul fichier à corriger). Aucune requête, aucune écriture. */
"use strict";
(function(){
const LX=window.LEXIQUE||{},VAR=window.LEXIQUE_VARIANTES||{};   /* lot F : autres écritures -> mot du lexique */
const e_=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
/* lot V (ECARTS A5) : pas de pose automatique sur les mots évidents (ils restent dans le lexique complet) */
const EVIDENTS=new Set(["SD","2.0","VO","5.1","7.1","1080p","720p","2160p","4K","HEVC","10 bits","x265","x264","H.264","H.265","VF"]);
const CLES=Object.keys(LX).concat(Object.keys(VAR).filter(k=>LX[VAR[k]])).filter(k=>!EVIDENTS.has(k)&&!EVIDENTS.has(VAR[k])).sort((a,b)=>b.length-a.length);
if(!CLES.length)return;
const esc_re=s=>s.replace(/[.*+?^${}()|[\]\\]/g,"\\$&");
/* bornes : pas de lettre, chiffre ou « + » collés (« HDR10 » ne prend pas « HDR10+ ») ; casse exacte sauf MULTi / Remux / WEB */
const RX=new RegExp("(^|[^A-Za-z0-9+])("+CLES.map(esc_re).join("|")+")(?![A-Za-z0-9+])","g");
const ZONES="dialog#rg-feuille[open],dialog#d-vx[open],dialog#rg-choix[open],dialog#d-vgarde[open]";
const EVITER="button,a,summary,label,input,select,textarea,.lx,.lx-bulle,script,style,.vx-nom,.ft-nom,.rg-nom";
document.head.insertAdjacentHTML("beforeend",`<style>
.lx{font:inherit;color:inherit;background:none;border:0;padding:0;margin:0;cursor:help;position:relative;border-bottom:1px dotted var(--t3,#96918A);font-weight:600;min-height:0!important;min-width:0!important;display:inline}
.lx::after{content:"";position:absolute;inset:-14px -6px}
.lx::after{inset:-14px auto;left:50%;width:max(44px,calc(100% + 12px));transform:translateX(-50%)}
.lx:focus-visible{outline:2px solid var(--laiton,#D4A54A);outline-offset:2px;border-radius:2px}
.lx-bulle{position:fixed;z-index:30;max-width:min(340px,calc(100vw - 32px));background:var(--s2,#1A1A1D);border-radius:12px;padding:12px 16px;font-size:14px;line-height:1.4;box-shadow:0 8px 24px #000a}
.lx-bulle b{display:block;font-size:16px;font-weight:600;margin-bottom:2px;color:var(--t1,#F2EEE6)}
.lx-bulle p{margin:0;color:var(--t2,#B3ADA2)}.lx-bulle .cert{margin-top:6px;font-size:12px;color:var(--t3,#96918A)}.lx-bulle .toi{color:var(--t1,#F2EEE6);margin-top:8px}
.lx-groupes{display:flex;gap:8px;overflow-x:auto;margin:0 0 12px;scrollbar-width:none}
.lx-groupes button{flex:none;min-height:44px;padding:0 16px;border-radius:999px;background:var(--s2,#1A1A1D);color:var(--t1,#F2EEE6);border:0;font:inherit;font-size:14px;font-weight:600}
.lx-groupes button[aria-pressed=true]{background:var(--t1,#F2EEE6);color:#15100A}
.lx-liste{background:var(--s1,#0E0E10);border-radius:12px;overflow:hidden}
.lx-ligne{display:grid;grid-template-columns:104px 1fr;gap:12px;padding:10px 16px;border-top:1px solid var(--s3,#26262A);font-size:14px;line-height:1.4}
.lx-ligne:first-child{border-top:0}.lx-ligne small.cert{color:var(--t3,#96918A);font-size:12px}.lx-ligne b{font-weight:600;overflow-wrap:anywhere}.lx-ligne span{color:var(--t2,#B3ADA2)}.lx-ligne small{display:block;color:var(--t1,#F2EEE6);margin-top:4px;font-size:14px}
</style>`);
function decorer(racine){
  const w=document.createTreeWalker(racine,NodeFilter.SHOW_TEXT,{acceptNode:n=>{
    const p=n.parentElement;if(!p||p.closest(EVITER))return NodeFilter.FILTER_REJECT;
    RX.lastIndex=0;return RX.test(n.nodeValue)?NodeFilter.FILTER_ACCEPT:NodeFilter.FILTER_REJECT}});
  const L=[];while(w.nextNode())L.push(w.currentNode);
  L.forEach(n=>{
    const t=n.nodeValue,f=document.createDocumentFragment();let i=0;RX.lastIndex=0;let m;
    while((m=RX.exec(t))){const d=m.index+m[1].length;f.append(t.slice(i,d));
      const b=document.createElement("button");b.type="button";b.className="lx";b.dataset.lx=m[2];b.textContent=m[2];b.setAttribute("aria-label",m[2]+" : explication");f.append(b);i=d+m[2].length}
    f.append(t.slice(i));n.replaceWith(f)});
}
let att=null;
new MutationObserver(()=>{clearTimeout(att);att=setTimeout(()=>document.querySelectorAll(ZONES).forEach(z=>{const c=z.querySelector(".d-feuille-c")||z;decorer(c)}),80)})
  .observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:["open"]});
/* bulle */
let bulle=null;
function fermer(){if(bulle){bulle.remove();bulle=null}}
function montrer(b){
  const k=LX[b.dataset.lx]?b.dataset.lx:VAR[b.dataset.lx],v=LX[k];if(!v)return;fermer();
  const hote=b.closest("dialog")||document.body;
  bulle=document.createElement("div");bulle.className="lx-bulle";bulle.setAttribute("role","status");
  bulle.innerHTML=`<b>${e_(k)}${v.nom&&v.nom!==k?` · ${e_(v.nom)}`:""}</b><p>${e_(v.c)}</p>${v.toi?`<p class="toi">${e_(v.toi)}</p>`:""}${v.cert?`<p class="cert">Certitude : ${e_(v.cert)}</p>`:""}`;
  hote.appendChild(bulle);
  const r=b.getBoundingClientRect(),h=bulle.offsetHeight,W=innerWidth;
  const x=Math.max(16,Math.min(r.left,W-16-bulle.offsetWidth)),y=r.bottom+8+h<innerHeight-8?r.bottom+8:Math.max(8,r.top-8-h);
  bulle.style.left=x+"px";bulle.style.top=y+"px";
}
document.addEventListener("click",ev=>{
  const b=ev.target.closest(".lx");
  if(b){ev.preventDefault();ev.stopPropagation();if(bulle&&bulle.dataset.k===b.dataset.lx){fermer();return}montrer(b);if(bulle)bulle.dataset.k=b.dataset.lx;return}
  if(bulle&&!ev.target.closest(".lx-bulle"))fermer();
},true);
document.addEventListener("scroll",fermer,true);
addEventListener("resize",fermer);
/* Plus › Aide › « Lexique » */
const FAM=[["langue","Langues"],["image","Image"],["son","Son"],["origine","Origine"]];
function liste(g){return Object.entries(LX).filter(([,v])=>v.g===g).map(([k,v])=>`<div class="lx-ligne"><b>${e_(k)}</b><span>${v.nom?`<b>${e_(v.nom)}</b> · `:""}${e_(v.c)}${v.toi?`<small>${e_(v.toi)}</small>`:""}${v.cert?`<small class="cert">Certitude : ${e_(v.cert)}</small>`:""}</span></div>`).join("")}
function rendreAide(g){
  const AC=document.getElementById("aide-corps");if(!AC)return;
  AC.innerHTML=`<p class="detail">Les mots que tu croises dans « Versions et qualité ». Touche un mot souligné dans une feuille pour la même explication.</p>
    <div class="lx-groupes" role="group" aria-label="Famille">${FAM.map(([k,t])=>`<button type="button" data-lxg="${k}" aria-pressed="${k===g}">${t}</button>`).join("")}</div>
    <div class="lx-liste">${liste(g)}</div>`;
}
const og=document.querySelector("#aide .aide-onglets");
if(og&&!og.querySelector('[data-ao="lexique"]'))og.insertAdjacentHTML("beforeend",`<button type="button" data-ao="lexique" aria-pressed="false">Lexique</button>`);
const prev=window.ouvrirAide;
window.ouvrirAide=o=>{
  if(o!=="lexique"){if(prev)return prev(o);return}
  const A=document.getElementById("aide");if(!A)return;
  A.querySelectorAll("[data-ao]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.ao==="lexique")));
  rendreAide("langue");if(!A.open)A.showModal();
};
document.addEventListener("click",ev=>{const b=ev.target.closest("#aide [data-lxg]");if(b)rendreAide(b.dataset.lxg)});
window.lexiqueDecorer=decorer;
})();
