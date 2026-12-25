/* pwa-suite-20261224 (lot E) : deux versions gardées d'un même film (station 2d23f96, versions-gardees.json).
   Sur la fiche, sous le bouton principal, une seconde entrée claire (« Autre version : IMAX », « Version avec piste française ») ; elle ouvre
   cette feuille, qui lit CETTE version par le même parcours que la principale : la box (Lire sur la TV), le téléphone (Regarder, Télécharger
   l'original : bloc de mobile.js, type « mv »). Aucun chemin ne part du client : seulement l'identifiant de la station (« 634649-imax »).
   Profil Enfants : la TV seulement (comme la fiche). */
"use strict";
(function(){
const e_=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ic_=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const enf=()=>document.body.classList.contains("enfants");
document.head.insertAdjacentHTML("beforeend",`<style>
.d-aux .vgd-l{display:flex;flex-direction:column;gap:8px;margin:0 0 12px}
.d-aux .vgd-l .d-pr-bt{width:100%}
.d-aux .vgd-l .vgd-tel{margin:4px 0 0}
</style>`);
window.versionGardee=function(o,v){
  const F=window.designFeuille;if(!F||!o||!v||!v.id)return;
  const f=F("d-vgarde",v.libelle||"Autre version");f.classList.add("d-aux");
  const c=f.querySelector(".d-feuille-c")||f;
  c.innerHTML=`<p class="d-note">${e_(v.libelle||"Autre version")}${v.taille_go?` · ${e_(String(v.taille_go).replace(".",","))} Go`:""}. Gardée à côté de ta meilleure version : les deux sont sur le disque. Image, son et durée de chacune : « Versions et qualité ».</p>
    <div class="vgd-l"><button type="button" class="d-pr-bt" data-vgd="tv">${ic_("tv")}<span>Lire sur la TV</span></button>
    ${enf()||!v.ident?"":`<div class="vgd-tel"></div>`}</div>`;
  c.querySelector('[data-vgd="tv"]').onclick=ev=>{if(window.lireTV)window.lireTV(Object.assign({},o,{version:v.id}),null,null,ev.currentTarget)};
  const t=c.querySelector(".vgd-tel");
  if(t&&window.blocTelephoneVersion)window.blocTelephoneVersion(t,+v.ident);
  c.onclick=ev=>{if(ev.target.closest('[data-t="ici-orig"]'))setTimeout(()=>f.close(),0)};   /* « Regarder ici » joue en haut de la fiche */
  if(!f.open)f.showModal();
};
})();
