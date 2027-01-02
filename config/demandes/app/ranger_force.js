/* ranger_force.js (bouton-ranger-20270102, second paquet) : « Ranger quand même » dans la feuille d'une demande (design.js, detailDemande).
   Profil Parent seulement (le serveur refuse aussi). Dépose une demande (POST /w/ranger-force), la station range. Rien au repos. */
(function(){
"use strict";
const LIB="Ranger quand même";
const enfants=()=>document.body.classList.contains("enfants"),ico=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;   /* comme design.js, où elles ne sont pas globales */
window.rangerHtml=function(d){const r=d&&d.ranger_force;if(!r||typeof r.cle!=="string"||enfants()||(window.QUI||"parent")!=="parent")return "";
  const m=r.motifs||[],pq=m.includes("source")?"son nom annonce une copie de cinéma ou d'écran":"le film n'est pas encore sorti en vidéo";
  return `<div class="d-tf" data-rf="${esc(r.cle)}" data-rf-t="${esc(d.titre||"")}" data-rf-s="${m.includes("source")?1:0}">
   <p class="d-tf-e"><b>Fichier trouvé en streaming</b> · mis de côté : ${pq}.<br><span class="sous" style="overflow-wrap:anywhere">${esc(r.fichier||"")}</span></p>
   ${r.libelle?`<p class="d-tf-e${r.etat==="erreur"||r.etat==="refus"?" d-tf-err":""}" role="status"><b>${esc(r.libelle)}</b>${r.raison?" · "+esc(r.raison):""}</p>`:""}
   ${r.bouton?`<div class="actions"><button type="button" class="prim" data-rf-b>${ico("hard-drive")} <span>${LIB}</span></button></div>`:""}</div>`};
document.addEventListener("click",async e=>{const b=e.target.closest("[data-rf-b]"),z=b&&b.closest("[data-rf]");if(!z||b.disabled)return;
  b.disabled=true;const t=z.dataset.rfT;
  if(!await confirmerFeuille(`Ranger « ${t||"ce film"} » ?`,`${z.dataset.rfS==="1"?"C'est une copie de cinéma ou d'écran : l'image et le son peuvent être moins bons. ":""}Une meilleure version ne le remplacera pas forcément toute seule.`,"Ranger",false)){b.disabled=false;return}
  b.setAttribute("aria-busy","true");b.querySelector("span").textContent="Envoi…";let r=null;
  try{const x=await fetch("/w/ranger-force",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify({cle:z.dataset.rf})});r=await x.json()}catch(_){}
  const m=r&&typeof r.message==="string"&&r.message?r.message:"Station injoignable : nouvel essai possible dans un moment.";
  if(r&&r.ok&&r.ranger){for(const d of demandes())if(d.ranger_force&&d.ranger_force.cle===z.dataset.rf)d.ranger_force=r.ranger;   /* fiche rouverte avant la prochaine lecture : déjà « demandé » */
    const n=document.createElement("div");n.innerHTML=window.rangerHtml({titre:t,ranger_force:r.ranger});z.replaceWith(n.firstElementChild)}
  else{let p=z.querySelector("[role=alert]");if(!p){p=document.createElement("p");p.className="d-tf-e d-tf-err";p.setAttribute("role","alert");z.insertBefore(p,z.querySelector(".actions"))}p.textContent=m;
    if(r&&r.refuse)b.closest(".actions").remove();else{b.disabled=false;b.removeAttribute("aria-busy");b.querySelector("span").textContent=LIB}}
  msg(m,r&&r.ok?"":"err")});
/* ranger-dans-fiche-20270102 (demande du propriétaire) : le même bloc en haut de la fiche du film, depuis sa demande */
function demandes(){try{return Array.isArray(VUE.demandes)?VUE.demandes:[]}catch(e){return []}}
function dansFiche(){const c=document.querySelector("#f-corps"),z=c&&c.querySelector("#f-titre")&&c.querySelector(".fiche-txt");if(!z||c.querySelector("[data-rf]"))return;
  const b=c.querySelector(".fiche-act [data-a=partager]"),f=b&&CARTES.get(b.dataset.k);if(!f||f.type!=="movie")return;
  const d=demandes().find(x=>x&&x.type==="movie"&&x.ranger_force&&+x.tmdb===+f.tmdb),h=d?window.rangerHtml(d):"";if(h)z.insertAdjacentHTML("afterbegin",`<div class="d-dem-feuille" style="padding:0;margin:0 0 20px">${h}</div>`)}
{const c=document.querySelector("#f-corps");if(c){new MutationObserver(dansFiche).observe(c,{childList:true});dansFiche()}}
})();
