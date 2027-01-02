/* signaler.js : « Signaler un problème » depuis une fiche (idees-vague2-a, 26/12/2026 ; serveur : retro.py, POST /w/integrite/signaler).
   - Film de la médiathèque : une ligne « Signaler un problème » en bas de la fiche ; épisode présent : une entrée dans son menu « … » (design.js).
   - Feuille : choix en mots (Sous-titres décalés, Pas de son ou son bizarre, Mauvaise langue, Image abîmée, Autre) et un champ libre court.
     Profil Enfants : deux choix (Pas de son, Pas en français), sans champ libre, sans code.
   - Le signalement va dans « Santé des fichiers » (à traiter, puis « Laisser comme ça ») et dans le bilan du matin. Rien n'est changé tout seul.
   - Écriture dans le DOM seulement si la ligne manque (leçon du 25-26/12 : aucune écriture au repos). */
"use strict";
(function(){
const $=s=>document.querySelector(s);
const e_=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ic_=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const enf=()=>{try{return document.body.classList.contains("enfants")||(typeof profil!=="undefined"&&profil==="enfants")}catch(e){return false}};
const dire=(t,s)=>{if(typeof msg==="function")msg(t,s)};
const CHOIX=[["sous-titres","Sous-titres décalés","captions"],["son","Pas de son ou son bizarre","circle-x"],["langue","Mauvaise langue","info"],["image","Image abîmée","film"],["autre","Autre","ellipsis"]];
const CHOIX_ENF=[["son","Pas de son","circle-x"],["langue","Pas en français","info"]];
let FI=null;   /* fiche ouverte : {type, tmdb, titre, chez} */
const prev=window.apresFiche;
const retenir=o=>{FI=o&&o.tmdb?{type:o.type,tmdb:+o.tmdb,titre:o.titre||"",chez:["bib","disponible","partiel"].includes(o.code)}:null;poser()};
window.apresFiche=o=>{if(prev)prev(o);retenir(o)};

/* ---- feuille ---- */
function ouvrir(cible){
  if(typeof window.designFeuille!=="function"||!cible)return;
  const f=window.designFeuille("sg-feuille","Signaler un problème"),c=f.querySelector(".d-feuille-c");
  const L=enf()?CHOIX_ENF:CHOIX;let choix="";
  c.innerHTML=`<p class="sg-quoi">${e_(cible.nom)}</p><div class="d-liste" role="radiogroup" aria-label="Ce qui ne va pas">${L.map(([k,t,i])=>`<button type="button" class="d-ligne" role="radio" aria-checked="false" data-sg="${k}">${ic_(i)}<span class="d-lib">${e_(t)}</span></button>`).join("")}</div>
    ${enf()?"":`<label class="sg-champ"><span>En quelques mots (si tu veux)</span><input type="text" maxlength="140" enterkeyhint="done" autocomplete="off" placeholder="Par exemple : décalés d'environ 2 secondes"></label>`}
    <div class="sg-act"><button type="button" class="sg-envoyer" disabled>Envoyer</button></div>
    <p class="sg-note">Rien n'est changé tout seul : on regarde ensuite.</p>`;
  const env=c.querySelector(".sg-envoyer"),champ=c.querySelector("input");
  c.onclick=async ev=>{
    const b=ev.target.closest("[data-sg]");
    if(b){choix=b.dataset.sg;c.querySelectorAll("[data-sg]").forEach(x=>x.setAttribute("aria-checked",String(x===b)));env.disabled=false;return}
    if(ev.target.closest(".sg-envoyer")&&choix&&!env.disabled){
      env.disabled=true;const corps=Object.assign({},cible.corps,{choix,note:champ?champ.value.trim().slice(0,140):""});
      let d={ok:false};
      try{const r=await fetch("/w/integrite/signaler",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(corps)});d=await r.json()}catch(e){}
      if(d.ok){f.close();dire(d.message||"Merci, c'est signalé.","ok")}else{env.disabled=false;dire(d.message||"Pas envoyé pour l'instant : réessaie dans un moment.","err")}}};
  f.showModal();
}
window.signalerProbleme=ouvrir;

/* ---- film : une ligne en bas de la fiche (posée seulement si elle manque) ---- */
function poser(){
  const fc=$("#f-corps"),txt=fc&&fc.querySelector(".fiche-txt"),t=$("#f-titre");
  const bon=FI&&FI.type==="movie"&&FI.chez&&txt&&t&&$("#fiche")&&$("#fiche").open;
  const ex=fc&&fc.querySelector("#sg-ligne");
  if(!bon){if(ex)ex.remove();return}
  if(ex&&ex.dataset.tmdb===String(FI.tmdb))return;
  if(ex)ex.remove();
  const d=document.createElement("div");d.id="sg-ligne";d.className="d-liste";d.dataset.tmdb=String(FI.tmdb);
  d.innerHTML=`<button type="button" class="d-ligne">${ic_("triangle-alert")}<span class="d-lib">Signaler un problème<small>${enf()?"Pas de son, pas en français":"Sous-titres, son, langue, image"}</small></span></button>`;
  d.querySelector("button").addEventListener("click",()=>{if(FI)ouvrir({nom:FI.titre,corps:{type:"movie",tmdb:FI.tmdb,titre:FI.titre}})});
  txt.appendChild(d);
}
{const fc=$("#f-corps");if(fc)new MutationObserver(()=>{clearTimeout(poser.t);poser.t=setTimeout(poser,150)}).observe(fc,{childList:true})}

/* ---- épisode : entrée du menu « … » (design.js appelle ce crochet avant d'ouvrir le menu) ---- */
window.signalerEp=(ep,items)=>{
  try{
    if(!FI||FI.type!=="tv"||!ep||!(ep.saison>=0)||!(ep.episode>0))return;
    const r=ep.ligne;if(r&&!r.querySelector(".tvb,[data-tel-ep]"))return;   /* épisode absent de la médiathèque : rien à signaler */
    const nom=FI.titre+" · S"+ep.saison+" · É"+ep.episode+(ep.titre&&!/^Épisode \d+$/.test(ep.titre)?" · "+ep.titre:"");
    items.push({ic:"triangle-alert",l:"Signaler un problème",sous:enf()?"Pas de son, pas en français":"Sous-titres, son, langue, image",
      fn:()=>ouvrir({nom,corps:{type:"episode",tmdb:FI.tmdb,titre:FI.titre,saison:ep.saison,episode:ep.episode}})});
  }catch(e){}
};

const st=document.createElement("style");
st.textContent=`#sg-ligne{margin:16px 0 0}#sg-ligne .d-ligne small{color:var(--t2)}
#sg-feuille .sg-quoi{margin:0 16px 12px;font-size:16px;font-weight:600;color:var(--t1)}
#sg-feuille [data-sg][aria-checked="true"]{font-weight:600!important}#sg-feuille [data-sg][aria-checked="true"]>svg{color:var(--laiton)}
#sg-feuille [data-sg][aria-checked="true"]::after{content:"\\2713";margin-left:auto;color:var(--laiton);font-weight:600}
.sg-champ{display:block;margin:0 16px 12px}.sg-champ span{display:block;font-size:14px;color:var(--t2);margin:0 0 6px}
.sg-champ input{width:100%;box-sizing:border-box;min-height:44px;border:0;border-radius:var(--r,12px);background:var(--s2);color:var(--t1);padding:0 12px;font:inherit;font-size:16px}
.sg-act{padding:4px 16px 8px}.sg-envoyer{width:100%;min-height:48px;border:0;border-radius:var(--r,12px);background:var(--laiton-fond,#D4A54A)!important;color:var(--sur-laiton,#15100A)!important;font-size:16px;font-weight:600}
.sg-envoyer:disabled{opacity:.5}.sg-note{margin:0 16px 12px;font-size:14px;color:var(--t2)}`;
document.head.appendChild(st);
poser();
if(window.derniereFiche&&$("#fiche")&&$("#fiche").open)retenir(window.derniereFiche);   /* 02/01/2027 : fiche ouverte avant ce script (lien direct, notification) : la ligne manquait */
})();
