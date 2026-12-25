/* dejavu.js (pwa-suite-20261224, lot Déjà vu) : « Déjà vu… » sur une saga ouverte : cases à cocher, un seul envoi, « Annuler » juste après.
   Rien n'est coché d'avance ; ce qui est déjà noté est grisé. Sert seulement à proposer la bonne suite : rien n'est écrit sur la télé. */
(function(){
const $=(s,r=document)=>r.querySelector(s);
const E=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const I=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const enf=()=>typeof profil!=="undefined"&&profil==="enfants";
const st=document.createElement("style");st.textContent=`
.dv-bt{display:inline-flex;align-items:center;gap:8px;min-height:44px;margin:4px 0 12px;padding:0 16px;border:0;border-radius:999px;background:var(--s2);color:var(--t1);font:inherit;font-size:14px;font-weight:600;cursor:pointer}
.dv-bt .ic{width:20px;height:20px}body.enfants .dv-bt{display:none}
#dv-feuille .d-feuille-c{padding:0 16px}
.dv-n{margin:0 0 12px;font-size:14px;line-height:1.45;color:var(--t2)}
.dv-r{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 8px}.dv-r button{min-height:44px;padding:0 16px;border:0;border-radius:999px;background:var(--s2);color:var(--t1);font:inherit;font-size:14px;font-weight:600;cursor:pointer}
.dv-l{display:flex;align-items:center;gap:12px;min-height:76px;padding:8px 0;border-bottom:1px solid var(--s2);cursor:pointer}
.dv-l input{flex:none;appearance:none;-webkit-appearance:none;width:24px;height:24px;margin:0 6px 0 0;border:2px solid var(--t2);border-radius:6px;background:none;display:grid;place-items:center}
.dv-l input::after{content:"";width:6px;height:12px;margin-top:-3px;border:solid var(--s0);border-width:0 2px 2px 0;transform:rotate(45deg);opacity:0}
.dv-l input:checked{background:var(--t1);border-color:var(--t1)}.dv-l input:checked::after{opacity:1}.dv-l input:focus-visible{outline:2px solid var(--laiton);outline-offset:2px}
.dv-l.deja{cursor:default}.dv-l.deja input{background:var(--s3);border-color:var(--s3)}.dv-l.deja input::after{border-color:var(--t2);opacity:1}
.dv-l img,.dv-l .dv-m{flex:none;width:40px;height:60px;border-radius:6px;object-fit:cover;background:var(--s2)}
.dv-l b{display:block;font-size:16px;font-weight:600;line-height:1.3}.dv-l small{display:block;margin-top:2px;font-size:14px;color:var(--t2)}
.dv-p{position:sticky;bottom:0;display:flex;align-items:center;gap:12px;margin:0 -16px;padding:12px 16px calc(12px + env(safe-area-inset-bottom));background:var(--s1);border-top:1px solid var(--s2)}
.dv-p span{flex:1;min-width:0;font-size:16px;font-weight:600}.dv-p small{display:block;font-size:14px;font-weight:400;color:var(--t2)}
.dv-p button{min-height:48px;padding:0 20px;border:0;border-radius:12px;background:#D4A54A;color:#15100A;font:inherit;font-size:16px;font-weight:600;cursor:pointer}.dv-p button:disabled{background:var(--s3);color:var(--t2);cursor:default}
`;document.head.appendChild(st);
let S=null,F=[];
async function lire(id){try{const r=await fetch("/w/deja-vu?saga="+encodeURIComponent(id),{credentials:"same-origin"});const d=r.ok?await r.json():null;return d&&d.ok===true&&Array.isArray(d.films)?d:null}catch(e){return null}}
async function envoyer(films,action){let d=null;
  try{const r=await fetch("/w/deja-vu",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify({saga:S.id,films,action})});d=await r.json()}catch(e){}
  if(!d||!d.ok){msg((d&&d.message)||"Pas enregistré pour l'instant. Réessaie dans un moment.","err");return null}return d}
/* bouton sous le titre d'une saga ouverte (collec.js écrit la vue ; window.dejaVuBouton est appelé à chaque ouverture) */
window.dejaVuBouton=async function(id){
  if(enf()||!/^(saga-\d+|univers-[a-z0-9-]+)$/.test(id||""))return;
  const d=await lire(id),sec=$("#coll-liste .coll-sec");
  if(!d||!sec||!sec.querySelector("[data-cretour]")||sec.dataset.saga!==id||sec.querySelector(".dv-bt"))return;
  const b=document.createElement("button");b.type="button";b.className="dv-bt";b.innerHTML=`${I("check")}Déjà vu…`;b.addEventListener("click",()=>ouvrir(id));
  (sec.querySelector(".sous")||sec.querySelector("h2")).after(b)};
async function ouvrir(id){
  const d=await lire(id);if(!d){msg("Pas lisible pour l'instant. Réessaie dans un moment.","err");return}
  S=d.saga;F=d.films;const f=window.designFeuille("dv-feuille","Lesquels as-tu déjà vus ?"),c=$(".d-feuille-c",f);
  c.innerHTML=`<p class="dv-n">Coche les films vus ailleurs ou avant. Cela sert seulement à te proposer la bonne suite${"\u00a0"}: rien n'est effacé, et tu peux revenir en arrière.</p>
    <div class="dv-r"><button type="button" data-dv="tous">Tous les films</button><button type="button" data-dv="chez">Ceux chez toi</button><button type="button" data-dv="aucun">Aucun</button></div>
    <div>${F.map(x=>`<label class="dv-l${x.vu?" deja":""}"><input type="checkbox" value="${+x.tmdb}"${x.vu?" checked disabled":""}>${/^(https:\/\/|\/w\/img\/)/.test(x.affiche||"")?`<img src="${E(x.affiche)}" alt="" width="40" height="60" loading="lazy">`:'<span class="dv-m"></span>'}<span><b>${E(x.titre)}</b><small>${[x.annee?+x.annee:"",x.vu?"déjà noté comme vu":x.chez_toi?"chez toi":"pas chez toi"].filter(Boolean).join(" · ")}</small></span></label>`).join("")}</div>
    <div class="dv-p"><span aria-live="polite"></span><button type="button" data-dv="ok">Noter comme vus</button></div>`;
  const cases=()=>[...c.querySelectorAll("input:not(:disabled)")];
  const compter=()=>{const n=cases().filter(x=>x.checked).length;$(".dv-p span",c).innerHTML=(n?`${n} film${n>1?"s":""} choisi${n>1?"s":""}`:"Aucun film choisi")+"<small>Tu pourras annuler juste après.</small>";$('[data-dv="ok"]',c).disabled=!n};
  c.onchange=compter;compter();
  c.onclick=async e=>{const b=e.target.closest("[data-dv]");if(!b)return;const a=b.dataset.dv;
    if(a!=="ok"){const chez=new Set(F.filter(x=>x.chez_toi).map(x=>+x.tmdb));cases().forEach(x=>x.checked=a==="tous"||(a==="chez"&&chez.has(+x.value)));compter();return}
    const L=cases().filter(x=>x.checked).map(x=>+x.value);if(!L.length)return;b.disabled=true;
    const r=await envoyer(L,"vu");b.disabled=false;if(!r)return;f.close();
    const t=`${L.length} film${L.length>1?"s notés comme vus":" noté comme vu"}.${r.suite?` La suite pour toi\u00a0: ${r.suite}.`:""}`;
    if(window.annulable)window.annulable(t,async()=>{if(await envoyer(L,"pas_vu"))msg("Annulé.","ok")});else msg(t,"ok")};
  if(!f.open)f.showModal()}
})();
