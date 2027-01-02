/* Debrid (02/01) : « Versions sur AllDebrid » sur la fiche d'un film ou d'une série. Liste les versions du montage AllDebrid (celles du relevé
   de l'outil) avec leur nom lisible, la qualité, le son, la taille et la marque « choisie » ; « Prendre celle-ci » retient UNE version
   (POST /w/choix-alldebrid). Elle est rattachée au passage suivant de l'outil. Profil adulte seulement (le serveur refuse les autres).
   Données : /w/choix-alldebrid (choix_alldebrid.py). Rien ici ne cherche ni ne télécharge. */
"use strict";
(function(){
const $=(s,r)=>(r||document).querySelector(s);
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const dire=t=>{if(t&&typeof msg==="function")msg(t)};
document.head.insertAdjacentHTML("beforeend",`<style id="ca-style">
#ca-bloc{margin:20px 16px 16px}
#ca-bloc h3{font-size:20px;font-weight:600;margin:0 0 4px}
#ca-bloc .ca-note{margin:0 0 12px;font-size:14px;line-height:1.45;color:var(--t2)}
#ca-bloc .ca-liste{list-style:none;margin:0;padding:0;display:grid;gap:8px}
.ca-v{background:var(--s1);border-radius:12px;padding:12px 14px;display:grid;gap:6px}
.ca-v.ca-choisi{box-shadow:inset 0 0 0 2px var(--laiton-fond,#D4A54A)}
.ca-nom{font-size:16px;line-height:1.35;word-break:break-word}
.ca-info{font-size:14px;color:var(--t2)}
#ca-bloc .ca-prendre{justify-self:start;min-height:40px;padding:8px 14px;border:0;border-radius:999px;background:var(--s2);color:var(--t1);font:inherit;cursor:pointer}
#ca-bloc .ca-prendre[disabled]{opacity:.6;cursor:default}
</style>`);
let O=null,SEQ=0;
const tailleTxt=g=>g==null?"taille inconnue":(+g).toFixed(1).replace(".",",")+" Go";
function bloc(){
  let b=document.getElementById("ca-bloc");
  if(!b){const c=$("#f-corps");if(!c)return null;b=document.createElement("section");b.id="ca-bloc";b.hidden=true;c.appendChild(b);b.style.order="4";}
  return b;
}
function rendre(b,d){
  if(!d||!d.ok||!d.montage||!d.candidats||!d.candidats.length){b.hidden=true;b.innerHTML="";return}
  const n=d.candidats.length;
  const titre=d.mode==="manuel"?"Version choisie à la main":d.egalite?"Deux versions à égalité : à choisir":"Version retenue automatiquement";
  b.hidden=false;
  b.innerHTML=`<h3>Versions en streaming</h3>
    <p class="ca-note">${esc(titre)}. ${n>1?n+" versions trouvées.":"Une seule version trouvée."} Ton choix sera pris en compte au prochain passage de la station.</p>
    <ul class="ca-liste">${d.candidats.map(c=>`<li class="ca-v${c.choisi?" ca-choisi":""}">
      <div class="ca-nom">${esc(c.nom||c.element)}</div>
      <div class="ca-info">${esc(c.qualite||"qualité inconnue")} · ${esc(c.son||"son inconnu")} · ${tailleTxt(c.taille_go)}${c.choisi?" · <strong>choisie</strong>":""}</div>
      ${c.choisi?"":`<button type="button" class="ca-prendre" data-ca-element="${esc(c.element)}">Prendre celle-ci</button>`}
    </li>`).join("")}</ul>`;
}
async function charger(){
  const F=window.optFiche&&window.optFiche();
  const b=bloc();
  if(!b||!F||!F.o){if(b)b.hidden=true;return}
  O=F.o;const s=++SEQ;
  let d=null;
  try{const r=await fetch(`/w/choix-alldebrid?type=${O.type}&tmdb=${+O.tmdb}`,{credentials:"same-origin"});d=r.ok?await r.json():null}catch(e){}
  if(s!==SEQ)return;
  rendre(b,d);
}
async function prendre(el){
  if(!O)return;
  el.disabled=true;
  try{
    const r=await fetch("/w/choix-alldebrid",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},
      body:JSON.stringify({type:O.type,tmdb:+O.tmdb,element:el.dataset.caElement})});
    const d=await r.json().catch(()=>null);
    dire(d&&d.message?d.message:"Le choix n'a pas été enregistré.");
    if(d&&d.ok)charger();
    else el.disabled=false;
  }catch(e){el.disabled=false;dire("Le choix n'a pas été enregistré.")}
}
document.addEventListener("click",e=>{const el=e.target.closest&&e.target.closest("[data-ca-element]");if(el&&!el.disabled){e.preventDefault();prendre(el)}});
{const prev=window.ficheReplisApres;window.ficheReplisApres=function(){if(prev)prev();try{charger()}catch(e){}}}
window.choixAlldebrid={charger};
})();
