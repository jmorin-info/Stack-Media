/* pwa-suite-20261224 (lot 5) : « Pour le voyage » (REVUE-SEMAINE-20261224 § 6 n° 4), version possible sur un iPhone.
   - Dans la fiche d'un film de la médiathèque, bloc « Sur ce téléphone » : « Pour le voyage » le met de côté (trois films au plus, sur cet appareil).
   - Plus › « Pour le voyage » : les films choisis, leur poids total, et pour chacun le bouton « Télécharger » de l'ORIGINAL (pleine qualité,
     jamais de version allégée), le même que celui de la fiche (mobile.js).
   - Ce qu'une page ne peut pas faire : télécharger seule pendant la nuit (iOS ne le permet pas à une page installée). La feuille le dit et
     invite à lancer les téléchargements sur le Wi-Fi de la maison avant de partir.
   Profil Enfants : rien. Aucune écriture sur la station. */
"use strict";
(function(){
const MAX=3;
const e_=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ic_=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const enf=()=>document.body.classList.contains("enfants");
const cle=()=>"voyage:"+(window.QUI||(()=>{try{return localStorage.getItem("qui")}catch(e){return ""}})()||"parent");
function liste(){try{const l=JSON.parse(localStorage.getItem(cle())||"[]");return Array.isArray(l)?l.filter(x=>x&&x.id).slice(0,MAX):[]}catch(e){return []}}
function garder(l){try{localStorage.setItem(cle(),JSON.stringify(l.slice(0,MAX)))}catch(e){}}
const dit=(t,k)=>{if(typeof window.msg==="function")window.msg(t,k)};
/* fiche : bouton dans « Sur ce téléphone » (film seulement) */
function bouton(el){
  let v;try{v=JSON.parse(el.dataset.vg||"null")}catch(e){v=null}if(!v||!v.id||enf())return;
  let b=el.querySelector(":scope>.vg-bt");
  const dedans=liste().some(x=>+x.id===+v.id);
  if(!b){b=document.createElement("button");b.type="button";b.className="vg-bt";el.appendChild(b);
    b.addEventListener("click",()=>{const l=liste(),i=l.findIndex(x=>+x.id===+v.id);
      if(i>=0){l.splice(i,1);garder(l);dit("Retiré de « Pour le voyage ».","ok")}
      else if(l.length>=MAX){dit("Trois films au plus pour le voyage : retire-en un dans Plus › Pour le voyage.","err");return}
      else{l.push({id:+v.id,t:v.t||""});garder(l);dit("Mis de côté pour le voyage ("+l.length+" sur "+MAX+"). À télécharger avant de partir : Plus › Pour le voyage.","ok")}
      bouton(el)})}
  b.innerHTML=dedans?`${ic_("check")} Pour le voyage`:`${ic_("plus")} Pour le voyage`;
  b.setAttribute("aria-pressed",String(dedans));
}
new MutationObserver(()=>{const el=document.querySelector("#fiche[open] #tel-film[data-vg]");if(el&&!el.querySelector(":scope>.vg-bt"))bouton(el)})
  .observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:["data-vg"]});
/* feuille */
async function ouvrir(){
  const F=window.designFeuille;if(!F||enf())return;
  const f=F("d-voyage","Pour le voyage");f.classList.add("d-aux");
  const c=f.querySelector(".d-feuille-c")||f;const l=liste();
  c.innerHTML=l.length?`<p class="d-note">Lance les téléchargements sur le Wi-Fi de la maison avant de partir : le téléphone ne peut pas les faire seul pendant la nuit. Toujours le fichier original, en pleine qualité ; les sous-titres français suivent quand il en faut (même nom de fichier : le lecteur les trouve seul).</p>
    <div class="d-liste vg-liste">${l.map(x=>`<div class="vg-l" data-vg-id="${+x.id}"><div class="vg-t"><b>${e_(x.t||"Film")}</b><small>vérification…</small></div><div class="vg-b"></div>
      <button type="button" class="vg-retirer" data-vg-retirer="${+x.id}" aria-label="Retirer ${e_(x.t||"ce film")}">${ic_("x")}</button></div>`).join("")}</div>
    <p class="d-note vg-total"></p>`
    :`<div class="vg-vide">${ic_("smartphone")}<b>Rien pour le voyage</b><p>Dans la fiche d'un film, rubrique « Sur ce téléphone », touche « Pour le voyage ». Trois films au plus.</p></div>`;
  c.onclick=ev=>{const r=ev.target.closest("[data-vg-retirer]");if(!r)return;garder(liste().filter(x=>+x.id!==+r.dataset.vgRetirer));ouvrir()};
  if(!f.open)f.showModal();
  let total=0,n=0;
  await Promise.all(l.map(async x=>{
    const row=c.querySelector(`[data-vg-id="${+x.id}"]`);if(!row)return;
    let d=null;try{const r=await fetch(`/w/mobile/info?type=movie&id=${+x.id}`,{credentials:"same-origin"});d=r.ok?await r.json():null}catch(e){}
    const s=row.querySelector("small"),b=row.querySelector(".vg-b");
    if(!d||!d.ok||!d.original||!d.original.lien){s.textContent=(d&&d.message)||"Pas disponible pour l'instant (le fichier n'est pas sur la station).";return}
    s.textContent=[d.duree_txt,d.original.taille_txt,String(d.original.ext||"").toUpperCase()].filter(Boolean).join(" · ");
    b.innerHTML=(window.mobileTelecharger?window.mobileTelecharger(d):"")+(window.mobileSrt?window.mobileSrt(d):"");   /* lot C : + le .srt français quand ta règle veut des sous-titres */total+=d.original.taille||0;n++;
  }));
  const t=c.querySelector(".vg-total");
  if(t&&n){const go=total/1e9;t.textContent=`${n} film${n>1?"s":""} · ${go>=10?Math.round(go):go.toFixed(1).replace(".",",")} Go en tout : vérifie la place libre du téléphone (Réglages › Général › Stockage).`}
}
window.voyageOuvrir=ouvrir;
/* entrée dans Plus (groupe du bas, avec Réglages) */
function entree(){
  const mp=document.getElementById("menu-plus");if(!mp||enf()||mp.querySelector("[data-vg-ouvrir]"))return;
  const g=[...mp.querySelectorAll(":scope>.d-liste")].pop();if(!g)return;
  const a=document.createElement("button");a.type="button";a.className="d-ligne d-chev";a.dataset.vgOuvrir="1";
  a.innerHTML=`${ic_("smartphone")}<span class="d-lib">Pour le voyage<small>Trois films à télécharger sur le téléphone avant de partir</small></span>`;
  a.addEventListener("click",()=>{if(!mp.hidden){mp.hidden=true;const bp=document.querySelector('[aria-controls="menu-plus"]');if(bp)bp.setAttribute("aria-expanded","false")}setTimeout(ouvrir,60)});
  g.appendChild(a);
}
entree();{const mp=document.getElementById("menu-plus");if(mp)new MutationObserver(entree).observe(mp,{childList:true})}
const css=document.createElement("style");css.textContent=`
.vg-bt{min-height:44px;margin-top:8px;width:100%}
.vg-bt[aria-pressed="true"]{border-color:var(--laiton,#D4A54A);color:var(--laiton,#D4A54A)}
.vg-l{display:grid;grid-template-columns:1fr 44px;gap:8px 12px;align-items:center;padding:12px 16px;border-bottom:1px solid var(--s3,#2a2a2e)}
.vg-l:last-child{border-bottom:0}
.vg-t{display:flex;flex-direction:column;gap:2px;min-width:0}.vg-t b{font-weight:600}.vg-t small{color:var(--t2);font-variant-numeric:tabular-nums}
.vg-b{grid-column:1/-1}.vg-b{display:flex;flex-direction:column;gap:8px}.vg-b a.bt{display:flex;align-items:center;justify-content:center;gap:8px;min-height:44px;border-radius:12px;background:var(--laiton-fond,#D4A54A);color:var(--sur-t1,#15100A);font-weight:600;text-decoration:none}
.vg-b:empty{display:none}
.vg-b a.bt+a.bt{background:transparent;color:var(--t1);border:1px solid var(--s3,#2a2a2e)}
.vg-retirer{grid-row:1;grid-column:2;width:44px;height:44px;border-radius:999px;background:transparent;color:var(--t2)}
.vg-vide{display:flex;flex-direction:column;align-items:center;text-align:center;gap:8px;padding:40px 24px 24px;color:var(--t2)}
.vg-vide svg{width:40px;height:40px;color:var(--t3)}.vg-vide b{font-size:20px;color:var(--t1)}.vg-vide p{margin:0;max-width:30ch;line-height:1.45}`;
document.head.appendChild(css);
})();
