/* pwa-suite-20261224 : « Documentaires ARTE » (contrat plan/ARTE-20261224.md § 6 et § 13.3 ; serveur : arte.py).
   Accueil (profils adultes) : une section « Documentaires ARTE » après « Pour toi » :
   - onglets Pour toi / Nouveautés / Bientôt indisponibles (rayons du profil, 16:9, « Plus que N jours ») ;
   - « À choisir » : un autre montage nettement meilleur existe -> deux boutons (« Prendre cette version » / « Garder la version ARTE ») ;
   - « Dans ta médiathèque » (bibliothèque : source, qualité réelle, raison du choix, gardé ou non) et la file (état, progression, attente) ;
   - « Introuvables sur ARTE » : demander un titre (recherche la nuit), puis choisir une version trouvée ; rien n'est pris sans ton choix.
   Fiche (feuille du bas) : image locale, résumé, durée, langues, « Disponible sur ARTE jusqu'au … », Télécharger / J'aime / Pas pour moi.
   Les images viennent de la station (/w/arte/image/…) : le téléphone ne contacte jamais ARTE. Les demandes sont déposées (POST /w/arte/demande) ;
   le téléchargement attend les heures creuses (pas de bouton « maintenant », par choix du contrat). */
(function(){
const $=(s,r)=>(r||document).querySelector(s),$$=(s,r)=>[...(r||document).querySelectorAll(s)];
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const IC=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
let D=null,RAYON=localStorage.getItem("arte-rayon")||"pour_toi",T=0;

document.head.insertAdjacentHTML("beforeend",`<style id="arte-style">
#s-arte .ar-onglets{display:flex;gap:8px;margin:0 0 12px;overflow-x:auto;scrollbar-width:none}
#s-arte .ar-onglets button{flex:none;min-height:44px;padding:0 16px;border-radius:999px;border:1px solid var(--s3);background:transparent;color:var(--t1);font:inherit;font-size:15px}
#s-arte .ar-onglets button[aria-selected="true"]{background:var(--laiton-fond,#D4A54A);border-color:var(--laiton-fond,#D4A54A);color:var(--sur-laiton,#15100A);font-weight:600}
.ar-rangee{display:grid;grid-auto-flow:column;grid-auto-columns:72vw;gap:12px;overflow-x:auto;scroll-snap-type:x mandatory;padding-bottom:4px;scrollbar-width:none}
@media(min-width:700px){.ar-rangee{grid-auto-columns:280px}}
.ar-t{scroll-snap-align:start;display:flex;flex-direction:column;gap:6px;padding:0;border:0;background:transparent;color:var(--t1);text-align:left;font:inherit;cursor:pointer;min-width:0}
.ar-img{position:relative;aspect-ratio:16/9;border-radius:10px;overflow:hidden;background:var(--s2)}
.ar-img img,.ar-mini img,.ar-grande img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}
.ar-mini,.ar-grande{position:relative}
.ar-vide-img{position:absolute;inset:0;display:flex;align-items:flex-end;justify-content:flex-start;padding:10px;background:hsl(var(--h) 22% 13%);color:#F2EEE6}
.ar-vide-img b{font-size:14px;font-weight:600;line-height:1.25;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.ar-mini .ar-vide-img{align-items:center;justify-content:center;padding:0;color:rgba(242,238,230,.7)}
html[data-theme="clair"] .ar-vide-img{background:hsl(var(--h) 24% 82%);color:#15100A}
#ar-rubrique .ar-onglets{display:flex;gap:8px;margin:0 0 12px;overflow-x:auto;scrollbar-width:none}
#ar-rubrique .ar-onglets button{flex:none;min-height:44px;padding:0 16px;border-radius:999px;border:1px solid var(--s3);background:transparent;color:var(--t1);font:inherit;font-size:15px}
#ar-rubrique .ar-onglets button[aria-selected="true"]{background:var(--laiton-fond,#D4A54A);border-color:var(--laiton-fond,#D4A54A);color:var(--sur-laiton,#15100A);font-weight:600}
#ar-rubrique h3{margin:20px 0 8px;font-size:16px;font-weight:600}
#ar-rubrique .ar-rangee{grid-auto-columns:72%}
.ar-img .ar-pastille{position:absolute;left:8px;bottom:8px;padding:2px 8px;border-radius:999px;background:rgba(0,0,0,.72);color:#fff;font-size:12px}
.ar-img .ar-pastille.or{background:var(--laiton-fond,#D4A54A);color:var(--sur-laiton,#15100A);font-weight:600}
.ar-t b{font-size:15px;font-weight:600;line-height:1.3;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.ar-t small{color:var(--t2);font-size:13px}
#s-arte h3{margin:20px 0 8px;font-size:17px;font-weight:600}
.ar-ligne{display:flex;gap:12px;align-items:flex-start;padding:10px 0;border-top:1px solid var(--s3)}
.ar-ligne:first-of-type{border-top:0}
.ar-ligne .ar-mini{flex:none;width:96px;aspect-ratio:16/9;border-radius:8px;overflow:hidden;background:var(--s2)}
.ar-ligne .ar-mini img{width:100%;height:100%;object-fit:cover}
.ar-ligne .ar-txt{flex:1;min-width:0;font-size:14px;line-height:1.4}
.ar-ligne .ar-txt b{display:block;font-size:15px}
.ar-ligne .ar-txt span{color:var(--t2)}
.ar-choix{margin:0 0 12px;padding:14px;border-radius:12px;border:1px solid var(--laiton);background:var(--s1)}
.ar-choix p{margin:6px 0;font-size:14px;line-height:1.45}
.ar-bts{display:flex;flex-direction:column;gap:8px;margin-top:10px}
.ar-bts button{min-height:48px;padding:8px 14px;border-radius:12px;border:1px solid var(--s3);background:var(--s1);color:var(--t1);font:inherit;font-size:16px;text-align:left}
.ar-bts button.prim{background:var(--laiton-fond,#D4A54A);border-color:var(--laiton-fond,#D4A54A);color:var(--sur-laiton,#15100A);font-weight:600}
.ar-bts button small{display:block;font-size:13px;font-weight:400;opacity:.8}
.ar-form{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0}
.ar-form input{flex:1 1 200px;min-height:44px;padding:0 12px;border-radius:10px;border:1px solid var(--s3);background:var(--s1);color:var(--t1);font:inherit;font-size:16px}
.ar-form input.an{flex:0 0 90px}
.ar-form button{min-height:44px;padding:0 16px;border-radius:10px;border:0;background:var(--laiton-fond,#D4A54A);color:var(--sur-laiton,#15100A);font:inherit;font-weight:600}
.ar-vide{color:var(--t2);font-size:14px;margin:4px 0 8px}
#ar-fiche .ar-grande{aspect-ratio:16/9;border-radius:12px;overflow:hidden;background:var(--s2);margin:0 0 12px}
#ar-fiche .ar-grande img{width:100%;height:100%;object-fit:cover}
#ar-fiche .ar-meta{color:var(--t2);font-size:14px;margin:0 0 8px}
#ar-fiche .ar-res{font-size:15px;line-height:1.5;margin:0 0 12px}
#ar-fiche .ar-raisons{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 12px}
#ar-fiche .ar-raisons span{padding:2px 10px;border-radius:999px;background:var(--s2);font-size:13px}
#ar-fiche .ar-etat{margin:0 0 8px;font-size:14px;color:var(--laiton)}
</style>`);

const enf=()=>{try{return typeof enfants==="function"&&enfants()}catch(e){return false}};
async function charger(){
  const acc=document.getElementById("vue-accueil");if(!acc)return;
  let s=document.getElementById("s-arte");
  if(enf()){if(s)s.remove();return}
  let d=null;try{const r=await fetch("/w/arte",{credentials:"same-origin"});d=r.ok?await r.json():null}catch(e){d=null}
  if(!d||!d.ok||!d.disponible){if(s)s.remove();return}
  D=d;
  if(!s){s=document.createElement("section");s.id="s-arte";s.setAttribute("aria-labelledby","ar-h");
    acc.appendChild(s)}
  accueil(s);
  const f=document.getElementById("ar-rubrique");if(f&&f.open)rendre(f.querySelector(".d-feuille-c"));
}
function teinte(t){let h=0;for(const c of String(t||""))h=(h*31+c.charCodeAt(0))%360;return h}
function vide(x,petit){const t=x.serie&&x.serie!==x.titre?x.serie:x.titre;
  return `<span class="ar-vide-img" style="--h:${teinte(t)}">${petit?IC("film"):`<b>${esc(t)}</b>`}</span>`}
function tuile(x){
  const p=x.etat_txt?`<span class="ar-pastille or">${esc(x.etat_txt)}</span>`:(x.bientot_fini&&x.jours!=null?`<span class="ar-pastille">Plus que ${x.jours} jour${x.jours>1?"s":""}</span>`:"");
  return `<button type="button" class="ar-t" data-ar="${esc(x.id)}" aria-label="${esc((x.serie?x.serie+" : ":"")+x.titre)}"><div class="ar-img">${vide(x)}${x.image?`<img src="${esc(x.image)}" alt="" loading="lazy" decoding="async" onerror="this.remove()">`:""}${p}</div>
    <b>${esc(x.serie&&x.serie!==x.titre?x.serie+" · "+x.titre:x.titre)}</b><small>${esc([x.duree,x.langues].filter(Boolean).join(" · "))}</small></button>`;
}
function ligne(x,detail){
  return `<div class="ar-ligne"><div class="ar-mini">${vide(x,1)}${x.image?`<img src="${esc(x.image)}" alt="" loading="lazy" onerror="this.remove()">`:""}</div><div class="ar-txt"><b>${esc(x.serie&&x.serie!==x.titre?x.serie+" · "+x.titre:x.titre)}</b>${detail}</div></div>`;
}
/* pwa-suite-20261224 (vitrine) : sur l'accueil, UNE rangée (« Pour toi » ARTE, à défaut le premier rayon non vide) et « Tout voir » ;
   onglets, « À choisir », file, médiathèque ARTE et « Introuvables » sont dans la rubrique (feuille du bas). */
function accueil(s){
  const R=D.rayons.find(r=>r.cle==="pour_toi"&&r.items.length)||D.rayons.find(r=>r.items.length);
  if(!R){s.innerHTML=`<h2 id="ar-h">Documentaires ARTE<button type="button" class="plus" data-ar-tout>Tout voir</button></h2>`;return}
  s.innerHTML=`<h2 id="ar-h">Documentaires ARTE<span class="n"> ${R.items.length}</span><button type="button" class="plus" data-ar-tout>Tout voir</button></h2><div class="ar-rangee">${R.items.slice(0,12).map(tuile).join("")}</div>`;
}
function rubrique(){
  if(!D||!window.designFeuille)return;
  const dl=window.designFeuille("ar-rubrique","Documentaires ARTE");rendre(dl.querySelector(".d-feuille-c"));if(!dl.open)dl.showModal();
}
function rendre(s){
  const d=D,R=d.rayons.find(r=>r.cle===RAYON&&r.items.length)||d.rayons.find(r=>r.items.length)||d.rayons[0];
  if(R)RAYON=R.cle;
  let h=`<p class="sous">${esc(d.gouts||"Choisis, ils se téléchargent aux heures creuses.")}</p>`;
  h+=`<div class="ar-onglets" role="tablist" aria-label="Rayons ARTE">${d.rayons.map(r=>`<button type="button" role="tab" aria-selected="${r.cle===RAYON}" data-ar-rayon="${r.cle}">${esc(r.nom)}</button>`).join("")}</div>`;
  h+=R&&R.items.length?`<div class="ar-rangee" role="tabpanel">${R.items.map(tuile).join("")}</div>`:`<p class="ar-vide">Rien dans ce rayon pour l'instant.</p>`;
  if(d.choix.length){h+=`<h3>À choisir</h3>`+d.choix.map(x=>`<div class="ar-choix"><b>${esc(x.serie&&x.serie!==x.titre?x.serie+" · "+x.titre:x.titre)}</b>
    ${x.raison_source?`<p>${esc(x.raison_source)}</p>`:""}${x.autres.map(a=>`<p>Autre version : ${esc(a.qualite||a.titre)}${a.duree?" · "+esc(a.duree):""}${a.duree_arte?" (ARTE : "+esc(a.duree_arte)+")":""}${a.gain?" · "+esc(a.gain):""}</p>`).join("")}
    <div class="ar-bts">${x.autres.slice(0,1).map(a=>`<button type="button" class="prim" data-ar-a="prendre" data-id="${esc(x.id)}" data-hash="${esc(a.hash)}">Prendre cette version<small>${esc(a.qualite||"")}${a.taille?" · "+esc(a.taille):""}</small></button>`).join("")}
    <button type="button" data-ar-a="telecharger" data-id="${esc(x.id)}">Garder la version ARTE<small>Celle de la chaîne, telle quelle</small></button></div></div>`).join("")}
  if(d.file.length){h+=`<h3>File de téléchargement</h3>${d.attente?`<p class="ar-vide">${esc(d.attente)}</p>`:""}`+d.file.map(x=>ligne(x,`<span>${esc(x.etat_txt)}${x.progression?" · "+(+x.progression)+" %":""}${x.decision?" · "+esc(x.decision):""}</span>${x.raison_source?`<br><span>${esc(x.raison_source)}</span>`:""}${x.erreur&&x.etat!=="en-cours"?`<br><span>${esc(x.erreur)}</span>`:""}
      ${["en-file","attente","en-cours"].includes(x.etat)?`<div class="ar-bts"><button type="button" data-ar-a="annuler" data-id="${esc(x.id)}">Annuler</button></div>`:""}`)).join("")}
  if(d.bibliotheque.length){h+=`<h3>Dans ta médiathèque</h3>`+d.bibliotheque.map(x=>ligne(x,`<span>${esc([x.source==="indexeur"?"Version hors ARTE":"Version ARTE",x.qualite].filter(Boolean).join(" · "))}</span>${x.raison_source?`<br><span>${esc(x.raison_source)}</span>`:""}<br><span>${x.garde?"Gardé : "+esc(x.garde):"Proposé au ménage à la fin des droits"+(x.fin?" ("+esc(x.fin)+")":"")+" ; « J'aime » le garde"}</span>`)).join("")}
  h+=`<h3>Introuvables sur ARTE</h3><p class="ar-vide">Un documentaire qui n'est pas (ou plus) sur ARTE : la station cherche la nuit une version sûre, en français, 1080p au moins. Rien n'est pris sans ton choix.</p>
    <form class="ar-form" data-ar-chercher><input name="titre" required minlength="2" maxlength="120" placeholder="Titre du documentaire" aria-label="Titre du documentaire" autocomplete="off"><input class="an" name="annee" inputmode="numeric" pattern="(18|19|20)[0-9]{2}" placeholder="Année" aria-label="Année (facultatif)"><button type="submit">Chercher</button></form>`;
  h+=d.introuvables.map(x=>ligne(x,`<span>${esc(x.etat_txt)}${x.annee?" · "+esc(x.annee):""}</span>${x.raison_source?`<br><span>${esc(x.raison_source)}</span>`:""}${x.erreur?`<br><span>${esc(x.erreur)}</span>`:""}
    ${x.etat==="trouve"&&x.versions.length?`<div class="ar-bts">${x.versions.map(v=>`<button type="button" data-ar-a="prendre" data-id="${esc(x.id)}" data-hash="${esc(v.hash)}">Prendre : ${esc(v.qualite||v.titre)}<small>${esc([v.langue,v.duree,v.taille].filter(Boolean).join(" · "))}</small></button>`).join("")}</div>`:""}
    ${["a-chercher","en-file"].includes(x.etat)?`<div class="ar-bts"><button type="button" data-ar-a="annuler" data-id="${esc(x.id)}">Annuler</button></div>`:""}`)).join("");
  s.innerHTML=h;
}
function trouver(id){
  for(const r of D.rayons)for(const x of r.items)if(x.id===id)return x;
  return [...D.file,...D.bibliotheque,...D.choix].find(x=>x.id===id);
}
function fiche(id){
  const x=trouver(id);if(!x||!window.designFeuille)return;
  const dl=window.designFeuille("ar-fiche",x.serie&&x.serie!==x.titre?x.serie:x.titre);const c=dl.querySelector(".d-feuille-c");
  const pris=["en-file","en-cours","attente","telecharge","choix"].includes(x.etat);
  c.innerHTML=`<div class="ar-grande">${vide(x)}${x.image?`<img src="${esc(x.image)}" alt="" onerror="this.remove()">`:""}</div>
    ${x.serie&&x.serie!==x.titre?`<p class="ar-meta"><b>${esc(x.titre)}</b></p>`:""}
    <p class="ar-meta">${esc([x.duree,x.annee,x.langues].filter(Boolean).join(" · "))}</p>
    ${x.etat_txt?`<p class="ar-etat">${esc(x.etat_txt)}</p>`:""}
    ${(x.raisons||[]).length?`<div class="ar-raisons">${x.raisons.map(r=>`<span>${esc(r)}</span>`).join("")}</div>`:""}
    ${x.fin?`<p class="ar-meta">Disponible sur ARTE jusqu'au ${esc(x.fin)}${x.bientot_fini?" (plus que "+x.jours+" jour"+(x.jours>1?"s":"")+")":""}.</p>`:""}
    <div class="ar-bts">${pris?"":`<button type="button" class="prim" data-ar-a="telecharger" data-id="${esc(x.id)}">${IC("download")} Télécharger<small>Aux heures creuses, dans la médiathèque (lisible sur la TV)</small></button>`}
      <button type="button" data-ar-a="aime" data-id="${esc(x.id)}">J'aime<small>Gardé dans la médiathèque, et des propositions proches</small></button>
      ${pris?"":`<button type="button" data-ar-a="pas-pour-moi" data-id="${esc(x.id)}">Pas pour moi<small>Ne te sera plus proposé</small></button>`}</div>
    <p class="ar-res" style="margin-top:16px">${esc(x.resume||x.accroche||"")}</p>`;
  if(!dl.open)dl.showModal();
}
async function demander(corps,b){
  if(b)b.disabled=true;
  let d;try{const r=await fetch("/w/arte/demande",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(corps)});d=await r.json().catch(()=>({}))}
  catch(e){d={ok:false,message:"La station ne répond pas : réessaie dans un moment."}}
  if(typeof msg==="function")msg(d.message||(d.ok?"C'est noté.":"Demande non déposée."));
  if(b)b.disabled=false;
  clearTimeout(T);T=setTimeout(charger,2500);
  return d;
}
document.addEventListener("click",ev=>{
  if(ev.target.closest("[data-ar-tout]")){rubrique();return}
  const o=ev.target.closest("[data-ar-rayon]");if(o){RAYON=o.dataset.arRayon;try{localStorage.setItem("arte-rayon",RAYON)}catch(e){}const f=document.getElementById("ar-rubrique");if(f)rendre(f.querySelector(".d-feuille-c"));return}
  const t=ev.target.closest(".ar-t[data-ar]");if(t){fiche(t.dataset.ar);return}
  const a=ev.target.closest("[data-ar-a]");if(!a)return;
  const corps={action:a.dataset.arA,id:a.dataset.id};if(a.dataset.hash)corps.hash=a.dataset.hash;
  const dl=a.closest("dialog#ar-fiche");if(dl)dl.close();
  demander(corps,a);
});
document.addEventListener("submit",ev=>{
  const f=ev.target.closest("[data-ar-chercher]");if(!f)return;ev.preventDefault();
  const t=f.titre.value.trim(),an=f.annee.value.trim();if(t.length<2)return;
  demander(Object.assign({action:"chercher",titre:t},an?{annee:an}:{}),f.querySelector("button")).then(d=>{if(d&&d.ok)f.reset()});
});
setTimeout(charger,1200);
document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="visible"&&D)charger()});
})();
