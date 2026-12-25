/* pwa-suite-20261224 (lot 5) : « Ma façon de regarder », dans Réglages (facon.py, un réglage par profil, gardé sur la station).
   Qualité : toujours la meilleure version (règle, non réglable). Où garder : streaming (par défaut) ou « mes favoris sur le disque »
   (« J'adore » sur un film le garde sur le disque sans nouvelle question). Édition : dite telle que décidée. Profil Enfants : rien. */
"use strict";
(function(){
let FACON=null;
const enf=()=>{try{return typeof profil!=="undefined"&&profil==="enfants"}catch(e){return false}};
const e_=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ic_=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
async function lire(){if(enf())return null;try{const r=await fetch("/w/facon",{credentials:"same-origin"});const d=r.ok?await r.json():null;FACON=d&&d.ok?d:null}catch(e){}return FACON}
window.faconFavoris=()=>!!(FACON&&FACON.garder==="favoris"&&!enf());
lire();
document.addEventListener("visibilitychange",()=>{if(!document.hidden)lire()});
async function reglages(f){
  if(enf())return;
  const c=f.querySelector(".d-feuille-c")||f;if(c.querySelector(".fc-bloc"))return;
  const m=document.createElement("div");m.className="fc-bloc";
  const ap=c.querySelector(".d-seg[aria-label='Apparence']");const g=ap&&ap.previousElementSibling&&ap.previousElementSibling.matches("h3")?ap.previousElementSibling:null;
  if(g)c.insertBefore(m,g);else c.prepend(m);
  const d0=await lire();if(!d0){m.remove();return}
  const d={garder:d0.garder==="favoris"?"favoris":"streaming",qualite:d0.qualite||"Toujours la meilleure version (règle de la maison)",edition:d0.edition||"IMAX d'abord, sinon la version longue ; la version cinéma est proposée à côté"};
  m.innerHTML=`<h3 class="d-groupe">Ma façon de regarder</h3>
    <div class="d-liste"><div class="d-ligne">${ic_("star")}<span class="d-lib">${e_(d.qualite)}<small>Jamais de version allégée, sur la télé comme sur le téléphone</small></span></div>
    <div class="d-ligne">${ic_("film")}<span class="d-lib">${e_(d.edition)}</span></div></div>
    <div class="d-seg" role="radiogroup" aria-label="Où garder">${[["streaming","Streaming"],["favoris","Favoris sur le disque"]].map(([v,l])=>`<button type="button" role="radio" data-fc="${v}" aria-checked="${d.garder===v}">${ic_(v==="favoris"?"hard-drive":"circle-play")}${l}</button>`).join("")}</div>
    <p class="d-note" data-fc-note>${d.garder==="favoris"?"Un film que tu notes « J'adore » est gardé sur le disque tout de suite, sans nouvelle question.":"Rien n'est copié sur le disque sans ton accord ; « J'adore » le propose."}</p>`;
  m.addEventListener("click",async ev=>{const b=ev.target.closest("[data-fc]");if(!b)return;
    const v=b.dataset.fc;if(FACON&&FACON.garder===v)return;
    let ok=false;try{const r=await fetch("/w/facon",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify({garder:v})});ok=r.ok&&(await r.json()).ok}catch(e){}
    if(!ok){if(typeof msg==="function")msg("Réglage non enregistré pour l'instant : réessaie dans un moment.","err");return}
    FACON=Object.assign(FACON||{},{garder:v});m.querySelectorAll("[data-fc]").forEach(x=>x.setAttribute("aria-checked",String(x===b)));
    const n=m.querySelector("[data-fc-note]");if(n)n.textContent=v==="favoris"?"Un film que tu notes « J'adore » est gardé sur le disque tout de suite, sans nouvelle question.":"Rien n'est copié sur le disque sans ton accord ; « J'adore » le propose.";
  });
}
new MutationObserver(()=>{const f=document.querySelector("dialog#d-reglages[open]");if(f)reglages(f)}).observe(document.body,{subtree:true,attributes:true,attributeFilter:["open"]});
})();
