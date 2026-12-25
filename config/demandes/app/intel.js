/* pwa-suite-20261224 (lot 2) : ce que sait l'intelligence de la station (intelligence.py, /data/intelligence/), en mots simples.
   - Fiche : « Pourquoi cette version » (dernière décision et historique), dans « Plus d'options » ; rien si aucune décision.
   - Accueil : rayon « La suite est prête » (épisode suivant vérifié), après « Reprendre » ; rien s'il est vide.
   - Réglages : « La station » (surveillance, place disque) et « Journal des décisions ». Profil Enfants : seulement la suite. */
"use strict";
(function(){
const $=s=>document.querySelector(s);
const e_=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const enf=()=>{try{return typeof profil!=="undefined"&&profil==="enfants"}catch(e){return false}};
const lire=u=>fetch(u,{credentials:"same-origin"}).then(r=>r.ok?r.json():null).catch(()=>null);
const jour=q=>{try{return new Date(q*1000).toLocaleDateString("fr-FR",{day:"2-digit",month:"2-digit"})}catch(e){return ""}};
document.head.insertAdjacentHTML("beforeend",`<style>
.in-pq{margin:8px 0 4px;padding:12px 14px;border-radius:12px;background:var(--surface-2,rgba(255,255,255,.04))}
.in-pq h4{margin:0 0 4px;font-size:16px}
.in-pq p{margin:0;font-size:16px;line-height:1.45;color:var(--t1)}
.in-pq details{margin-top:8px}.in-pq summary{min-height:44px;display:flex;align-items:center;color:var(--laiton);cursor:pointer}
.in-pq ul,.in-j{margin:0;padding:0;list-style:none}.in-pq li,.in-j li{padding:6px 0;font-size:14px;color:var(--t2);line-height:1.4}
.in-j li b{color:var(--t1);font-weight:600}
</style>`);

/* ---------- fiche : « Pourquoi cette version » ---------- */
let enCours="";const VIDE=new Set();
async function fiche(){
  if(enf())return;
  const O=window.optFiche&&window.optFiche();if(!O||!O.o||!O.o.tmdb)return;
  const plus=$("#d-plus-opt .d-corps")||$("#f-corps .fiche-txt");if(!plus)return;
  const cle=O.o.type+":"+O.o.tmdb;
  const deja=document.querySelector("#f-corps .in-pq[data-cle='"+cle+"']");
  if(deja){if(deja.parentNode!==plus)plus.appendChild(deja);return}
  if(enCours===cle||VIDE.has(cle))return;
  enCours=cle;
  const d=await lire(`/w/intel/pourquoi?type=${encodeURIComponent(O.o.type)}&tmdb=${encodeURIComponent(O.o.tmdb)}`);enCours="";
  if(d&&d.ok&&!d.reponse)VIDE.add(cle);
  const P=window.optFiche&&window.optFiche();if(!P||!P.o||P.o.type+":"+P.o.tmdb!==cle)return;
  document.querySelectorAll("#f-corps .in-pq").forEach(x=>x.remove());
  if(!d||!d.ok||!d.reponse)return;
  const h=d.historique||[];
  plus.insertAdjacentHTML("beforeend",`<div class="in-pq" data-cle="${e_(cle)}"><h4>Pourquoi cette version</h4><p>${e_(d.reponse)}</p>${h.length?`<details><summary>Avant (${h.length})</summary><ul>${h.map(x=>`<li>${e_(x.texte)}</li>`).join("")}</ul></details>`:""}</div>`);
}
let TF=0;new MutationObserver(()=>{clearTimeout(TF);TF=setTimeout(fiche,250)}).observe(document.body,{childList:true,subtree:true});

/* ---------- accueil : « La suite est prête » ---------- */
async function suite(){
  const acc=$("#vue-accueil");if(!acc||typeof tuile!=="function")return;
  const cle="in-suite:"+(typeof profil!=="undefined"?profil:"");
  if(!$("#s-suite")){try{const c=JSON.parse(localStorage.getItem(cle)||"null");if(c&&c.length)dessinerSuite(acc,c)}catch(e){}}
  const d=await lire("/w/intel/suite");
  if(!d||!d.ok)return;
  const it=d.items||[];
  try{localStorage.setItem(cle,JSON.stringify(it))}catch(e){}
  dessinerSuite(acc,it);
}
function dessinerSuite(acc,it){
  let s=$("#s-suite");
  if(!it.length){if(s)s.remove();return}
  if(!s){s=document.createElement("section");s.id="s-suite";
    s.innerHTML=`<h2>La suite est prête<span class="n" id="c-suite"></span></h2><div class="rangee" id="l-suite"></div>`;
    const ap=[$("#s-reprendre"),$("#s-encours")].find(x=>x&&acc.contains(x));if(ap)ap.insertAdjacentElement("afterend",s);else acc.appendChild(s)}
  const h=it.map(o=>tuile({type:"tv",tmdb:o.tmdb,titre:o.titre,poster:o.poster,raison:o.texte,code:""},"sugg")).join("");
  const l=s.querySelector("#l-suite");if(l.innerHTML!==h)l.innerHTML=h;
  s.querySelector("#c-suite").textContent=" "+it.length;
}
suite();
document.addEventListener("visibilitychange",()=>{if(!document.hidden)setTimeout(suite,1600)});

/* ---------- Réglages : « La station » et « Journal des décisions » ---------- */
async function reglages(f){
  if(enf())return;
  const c=f.querySelector(".d-feuille-c")||f;if(c.querySelector(".in-station"))return;
  const m=document.createElement("div");m.className="in-station";c.appendChild(m);
  const d=await lire("/w/intel/etat");
  if(!d||!d.ok||(!d.superviseur&&!d.espace)){m.remove();return}
  m.innerHTML=`<h3 class="d-groupe">La station</h3><div class="d-liste">
    ${d.superviseur?`<div class="d-ligne">${ic_("circle-check")}<span class="d-lib">${e_(d.superviseur)}${(d.constats||[]).length?`<small>${d.constats.map(x=>e_(x.titre)).join(" · ")}</small>`:""}</span></div>`:""}
    ${d.espace?`<div class="d-ligne">${ic_("hard-drive")}<span class="d-lib">${e_(d.espace)}</span></div>`:""}
    <button type="button" class="d-ligne d-chev" data-in-journal>${ic_("hourglass")}<span class="d-lib">Journal des décisions<small>Ce que la station a décidé pour chaque titre, et pourquoi</small></span></button></div>`;
}
function ic_(n){return `<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`}
new MutationObserver(()=>{const f=document.querySelector("dialog.d-reglages[open]");if(f)reglages(f)}).observe(document.body,{subtree:true,attributes:true,attributeFilter:["open"]});
document.addEventListener("click",async ev=>{
  if(!ev.target.closest("[data-in-journal]")||typeof window.designFeuille!=="function")return;
  const dl=window.designFeuille("in-journal","Journal des décisions");const c=dl.querySelector(".d-feuille-c")||dl;
  c.innerHTML=`<p class="d-note">Chargement…</p>`;if(!dl.open)dl.showModal();
  const d=await lire("/w/intel/journal");const L=(d&&d.ok&&d.lignes)||[];
  c.innerHTML=L.length?`<ul class="in-j">${L.map(x=>`<li><b>${e_(x.titre)}</b> · ${e_(x.texte)}</li>`).join("")}</ul>`:`<p class="d-note">Aucune décision récente.</p>`;
});
})();
