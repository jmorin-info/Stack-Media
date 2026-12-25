/* pwa-suite-20261224 : « À ton retour » : la fiche de réglages (TV, box, barre de son), les essais à l'œil et à l'oreille et les points
   ouverts de la box, avec pour chaque ligne deux cases mémorisées « Vu » et « Pas bon » (retour.py). Accueil : une carte qui dit où tu en es ;
   la liste s'ouvre en feuille du bas, par sections repliables. Profils adultes seulement. Rien n'est envoyé à la box ni à la TV. */
(function(){
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const IC=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
let D=null;
document.head.insertAdjacentHTML("beforeend",`<style id="retour-style">
#retour-carte{margin:12px 0}
#retour-carte .rt-bt{display:flex;align-items:center;gap:12px;width:100%;min-height:56px;padding:12px 14px;border-radius:12px;border:1px solid var(--s3);background:var(--s1);color:var(--t1);font:inherit;text-align:left;cursor:pointer}
#retour-carte .rt-bt>svg{color:var(--laiton);flex:none}
#retour-carte .rt-bt span{flex:1;display:flex;flex-direction:column;gap:2px}
#retour-carte .rt-bt b{font-size:16px;font-weight:600}#retour-carte .rt-bt small{color:var(--t2);font-size:14px}
#rt-feuille details{border-top:1px solid var(--s3)}
#rt-feuille summary{min-height:48px;display:flex;align-items:center;gap:8px;font-weight:600;font-size:16px;cursor:pointer;list-style:none}
#rt-feuille summary::-webkit-details-marker{display:none}
#rt-feuille summary small{margin-left:auto;color:var(--t2);font-weight:400;font-size:14px}
.rt-l{padding:10px 0 12px;border-top:1px solid color-mix(in srgb,var(--s3) 50%,transparent)}
.rt-l p{margin:2px 0;font-size:14px;line-height:1.45}
.rt-l .rt-t{font-size:16px;font-weight:600}.rt-l .rt-id{color:var(--t2);font-weight:400;margin-right:6px}
.rt-l .rt-v{color:var(--laiton)}.rt-l .rt-s{color:var(--t2)}
.rt-c{display:flex;gap:8px;margin-top:8px}
.rt-c button{min-height:44px;min-width:96px;padding:0 14px;border-radius:999px;border:1px solid var(--s3);background:transparent;color:var(--t1);font:inherit;font-size:16px}
.rt-c button[aria-pressed="true"][data-e="vu"]{background:var(--laiton-fond,#D4A54A);border-color:var(--laiton-fond,#D4A54A);color:var(--sur-laiton,#15100A);font-weight:600}
.rt-c button[aria-pressed="true"][data-e="pas-bon"]{background:var(--bad);border-color:var(--bad);color:#fff;font-weight:600}
</style>`);
const enf=()=>{try{return typeof enfants==="function"&&enfants()}catch(e){return false}};
async function charger(){
  const acc=document.getElementById("vue-accueil");if(!acc)return;
  let c=document.getElementById("retour-carte");
  if(enf()){if(c)c.remove();return}
  let d=null;try{const r=await fetch("/w/retour",{credentials:"same-origin"});d=r.ok?await r.json():null}catch(e){}
  if(!d||!d.ok||!d.disponible){if(c)c.remove();return}
  D=d;
  if(!c){c=document.createElement("section");c.id="retour-carte";c.setAttribute("aria-label","À ton retour");
    acc.appendChild(c)}   // lot 3 (n° 9) : posée directement à sa place (dernière), sans déplacement après coup
  const reste=d.total-d.vus;
  c.innerHTML=`<button type="button" class="rt-bt" data-rt-ouvrir>${IC("tv")}<span><b>À ton retour : réglages et essais</b><small>${d.vus} sur ${d.total} vus${d.pas_bons?" · "+d.pas_bons+" pas bon"+(d.pas_bons>1?"s":""):""}${reste?"":" · tout est vu"}</small></span>${IC("chevron-right")}</button>`;
  const f=document.getElementById("rt-feuille");if(f&&f.open)rendre(f);
}
function rendre(dl){
  const c=dl.querySelector(".d-feuille-c");
  const ouverts=new Set([...c.querySelectorAll("details[open]")].map(x=>x.dataset.cle));
  c.innerHTML=`<p class="rt-s" style="margin:0 0 8px;font-size:14px;color:var(--t2)">Télécommande en main. Chaque ligne : ce qu'il faut régler, la valeur, pourquoi. Coche « Vu » quand c'est bon, « Pas bon » sinon : c'est gardé.</p>`
   +D.sections.map(s=>{const v=s.items.filter(i=>i.coche==="vu").length;
    return `<details data-cle="${esc(s.cle)}"${ouverts.has(s.cle)?" open":""}><summary>${esc(s.titre)}<small>${v}/${s.items.length}</small></summary>`
     +s.items.map(i=>`<div class="rt-l"><p class="rt-t"><span class="rt-id">${esc(i.id)}</span>${esc(i.titre)}</p>${i.valeur?`<p class="rt-v">${esc(i.valeur)}</p>`:""}${i.pourquoi?`<p>${esc(i.pourquoi)}</p>`:""}${i.test?`<p class="rt-s">Test : ${esc(i.test)}</p>`:""}${i.etat?`<p class="rt-s">${esc(i.etat)}</p>`:""}${i.niveau?`<p class="rt-s">${esc(i.niveau[0].toUpperCase()+i.niveau.slice(1))}</p>`:""}
      <div class="rt-c" role="group" aria-label="${esc(i.id)}"><button type="button" data-rt="${esc(i.id)}" data-e="vu" aria-pressed="${i.coche==="vu"}">Vu</button><button type="button" data-rt="${esc(i.id)}" data-e="pas-bon" aria-pressed="${i.coche==="pas-bon"}">Pas bon</button></div></div>`).join("")+`</details>`}).join("");
}
document.addEventListener("click",async ev=>{
  if(ev.target.closest("[data-rt-ouvrir]")){if(!D||!window.designFeuille)return;const dl=window.designFeuille("rt-feuille","À ton retour");rendre(dl);if(!dl.open)dl.showModal();return}
  const b=ev.target.closest("[data-rt]");if(!b)return;
  const id=b.dataset.rt,e=b.getAttribute("aria-pressed")==="true"?"":b.dataset.e;
  b.disabled=true;
  let ok=false;try{const r=await fetch("/w/retour/coche",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify({id,etat:e})});ok=(await r.json().catch(()=>({}))).ok}catch(x){}
  b.disabled=false;
  if(!ok){if(typeof msg==="function")msg("Case non enregistrée : réessaie dans un moment.");return}
  for(const s of D.sections)for(const i of s.items)if(i.id===id)i.coche=e;
  D.vus=D.sections.reduce((n,s)=>n+s.items.filter(i=>i.coche==="vu").length,0);D.pas_bons=D.sections.reduce((n,s)=>n+s.items.filter(i=>i.coche==="pas-bon").length,0);
  const g=b.parentNode;g.querySelectorAll("button").forEach(x=>x.setAttribute("aria-pressed",String(x.dataset.e===e)));
  const det=b.closest("details");if(det){const s=D.sections.find(x=>x.cle===det.dataset.cle);det.querySelector("summary small").textContent=s.items.filter(i=>i.coche==="vu").length+"/"+s.items.length}
  const c=document.getElementById("retour-carte");if(c){const sm=c.querySelector("small");if(sm)sm.textContent=`${D.vus} sur ${D.total} vus${D.pas_bons?" · "+D.pas_bons+" pas bon"+(D.pas_bons>1?"s":""):""}`}
});
setTimeout(charger,1600);
})();
