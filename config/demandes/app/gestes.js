/* gestes.js (pwa-suite-20261224, lot Goûts) : feuille « Pas pour moi » (appui long sur une affiche, menu de la fiche), écran « Tes goûts » (#gouts).
   Rien n'est supprimé de la médiathèque ; chaque geste s'annule. Pas pour le profil Enfants. */
(function(){
const $=(s,r=document)=>r.querySelector(s);
const E=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const F=s=>E(s).replace(/ ([:;!?»])/g,"\u00a0$1").replace(/« /g,"«\u00a0");
const I=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const enf=()=>typeof profil!=="undefined"&&profil==="enfants";
const L_=x=>Array.isArray(x)?x.filter(y=>y&&typeof y==="object"):[],T=x=>typeof x==="string"?x:"";
const main=$("main");if(!main)return;
const st=document.createElement("style");st.textContent=`
.ge-g{margin:20px 0 4px;font-size:14px;font-weight:600;color:var(--t2)}
.ge-e{display:flex;align-items:center;gap:12px;min-height:60px;padding:8px 0;border-bottom:1px solid var(--s2)}
.ge-e>span:not(.ge-v){flex:1;min-width:0}.ge-e b{display:block;font-size:16px;font-weight:600;line-height:1.3}.ge-e small{display:block;margin-top:2px;font-size:14px;line-height:1.4;color:var(--t2)}
.ge-v{flex:none;width:40px;height:60px;border-radius:6px;overflow:hidden;background:var(--s2);display:grid;place-items:center;color:var(--t2)}.ge-v img{width:100%;height:100%;object-fit:cover}.ge-v .ic{width:20px;height:20px}.ge-v.r{height:40px}
.ge-b{flex:none;display:inline-flex;align-items:center;justify-content:center;gap:6px;min-width:44px;min-height:44px;padding:0 12px;border:0;border-radius:999px;background:var(--s2);color:var(--t1);font:inherit;font-size:14px;font-weight:600;cursor:pointer}
.ge-b .ic{width:20px;height:20px}.ge-b[aria-pressed="true"]{background:var(--t1);color:var(--s0)}.ge-b:focus-visible{outline:2px solid var(--laiton);outline-offset:2px}
#ge-feuille .d-feuille-c{padding:0 16px 16px}
.ge-n{margin:0 0 8px;font-size:14px;line-height:1.45;color:var(--t2)}
.af-ap-non{min-height:44px;border:0;border-radius:12px;background:var(--s2);color:var(--t1);font:inherit;font-size:16px;font-weight:600;cursor:pointer}
body.enfants #menu-plus [data-mv="gouts"]{display:none!important}
`;document.head.appendChild(st);
const lire=async ch=>{try{const r=await fetch(ch,{credentials:"same-origin"});const d=r.ok?await r.json():null;return d&&d.ok===true?d:null}catch(e){return null}};
async function poster(ch,c){let d=null;try{const r=await fetch(ch,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(c)});d=await r.json()}catch(e){}
  if(!d||!d.ok){if(typeof msg==="function")msg((d&&d.message)||"Pas enregistré pour l'instant. Réessaie dans un moment.","err");return null}return d}
const cleDe=o=>(o.type==="tv"?"serie-":"film-")+(+o.tmdb);
function retirer(o,non){   /* l'affiche quitte tout de suite les rayons de suggestions (jamais « Reprendre », « Nouveau » ni la Médiathèque) */
  document.querySelectorAll(`.ac-rayons .ac-c[data-k],#s-pourtoi [data-k],#vue-pour-toi [data-k]`).forEach(b=>{const x=typeof CARTES!=="undefined"&&CARTES.get(b.dataset.k);
    if(x&&x.type===o.type&&+x.tmdb===+o.tmdb){const c=b.closest("li,.tuile");if(c)c.hidden=non}})}
async function geste(c,o){
  const d=await poster("/w/gouts/geste",c);if(!d)return false;
  if(o&&c.sorte==="titre")retirer(o,c.geste==="pas_pour_moi");
  if(c.geste==="annuler"||!window.annulable){if(typeof msg==="function")msg(d.message,"ok")}
  else window.annulable(d.message,async()=>{const r=await poster("/w/gouts/geste",Object.assign({},c,{geste:"annuler"}));if(r){if(o)retirer(o,false);msg(r.message,"ok");if(document.body.dataset.vue==="gouts")charger()}});
  return true}

/* ---------- feuille d'un titre ---------- */
let DEM=0;
async function ouvrir(o){
  if(enf()||!o||!+o.tmdb||typeof window.designFeuille!=="function")return;
  const n=++DEM,f=window.designFeuille("ge-feuille","Affiner tes goûts"),c=$(".d-feuille-c",f);
  const S=[{sorte:"titre",cle:cleDe(o),nom:T(o.titre)||"Ce titre",etat:""}];
  const rendre=()=>{const l=(x,i)=>`<div class="ge-e"><span><b>${F(x.nom)}</b><small>${x.sorte==="titre"?"Ce titre":x.sorte==="genre"?"Genre":"Personne"}</small></span>
      <button type="button" class="ge-b" data-ge="${i}" data-g="plus_comme_ca" aria-pressed="${x.etat==="voulu"}" aria-label="${E("Plus comme ça : "+x.nom)}">${I("thumbs-up")}</button>
      <button type="button" class="ge-b" data-ge="${i}" data-g="pas_pour_moi" aria-pressed="${x.etat==="ecarte"}" aria-label="${E("Pas pour moi : "+x.nom)}">${I("thumbs-down")}${i?"":"Pas pour moi"}</button></div>`;
    c.innerHTML=`<p class="ge-n">Un titre écarté ne t'est plus proposé. Un genre ou une personne passent après le reste. Rien n'est supprimé.</p>${S.map(l).join("")}`};
  c.onclick=async e=>{const b=e.target.closest("[data-ge]");if(!b)return;const x=S[+b.dataset.ge],deja=b.getAttribute("aria-pressed")==="true";
    const corps=x.sorte==="titre"?{sorte:"titre",cle:x.cle,nom:x.nom}:{sorte:x.sorte,valeur:x.nom};corps.geste=deja?"annuler":b.dataset.g;
    b.disabled=true;const ok=await geste(corps,o);b.disabled=false;if(!ok)return;
    x.etat=deja?"":b.dataset.g==="pas_pour_moi"?"ecarte":"voulu";if(x.sorte==="titre"&&x.etat==="ecarte")f.close();else rendre()};
  rendre();if(!f.open)f.showModal();
  const d=await lire(`/w/gouts/sujets?type=${o.type==="tv"?"tv":"movie"}&tmdb=${+o.tmdb}`);
  if(!d||n!==DEM||!f.open)return;
  S[0].etat=d.titre?T(d.titre.etat):"";
  L_(d.genres).forEach(g=>S.push({sorte:"genre",nom:T(g.valeur),etat:T(g.etat)}));L_(d.personnes).forEach(g=>S.push({sorte:"personne",nom:T(g.valeur),etat:T(g.etat)}));rendre()}
window.goutsOuvrir=ouvrir;
document.addEventListener("click",e=>{const b=e.target.closest("[data-ge-ouvrir]");if(!b)return;
  const o=typeof CARTES!=="undefined"&&CARTES.get(b.dataset.geOuvrir);if(o)setTimeout(()=>ouvrir(o),30)});

/* ---------- écran « Tes goûts » ---------- */
const v=document.createElement("div");v.className="vue";v.id="vue-gouts";v.hidden=true;main.appendChild(v);
const orig=window.montrerVue;
window.montrerVue=function(x){
  if(x!=="gouts")return orig.apply(this,arguments);
  if(enf())return orig.call(this,"accueil");
  vueCour="gouts";document.body.dataset.vue="gouts";document.querySelectorAll(".vue").forEach(el=>el.hidden=el!==v);scrollTo({top:0});charger()};
let G=[];
async function charger(){
  if(!v.childElementCount)v.innerHTML=`<p class="ge-n" aria-live="polite">Chargement…</p>`;
  const d=await lire("/w/gouts");
  if(!d){v.innerHTML=`<div class="nc-vide">${I("heart")}<b>Pas lisible pour l'instant</b><button type="button" class="ge-b" data-ge-re>Réessayer</button></div>`;return}
  G=L_(d.ecartes).concat(L_(d.voulus));
  const l=(x,i)=>`<li class="ge-e"><span class="ge-v${x.sorte==="titre"?"":" r"}">${/^(https:\/\/|\/w\/img\/)/.test(T(x.affiche))?`<img src="${E(x.affiche)}" alt="" width="40" height="60" loading="lazy">`:I(x.sorte==="personne"?"user-round":x.sorte==="titre"?"film":"layers")}</span><span><b>${F(T(x.nom))}</b><small>${F(T(x.phrase))}</small></span><button type="button" class="ge-b" data-ge-an="${i}" aria-label="${E("Annuler : "+T(x.nom))}">Annuler</button></li>`;
  const n=L_(d.ecartes).length,bl=(t,L,o)=>L.length?`<h2 class="ge-g">${t}</h2><ul class="nc-l">${L.map((x,i)=>l(x,i+o)).join("")}</ul>`:"";
  v.innerHTML=`<p class="ge-n">Ce que tu as écarté ou demandé en plus, pour ce profil.</p>`+(G.length?bl("Pas pour toi",L_(d.ecartes),0)+bl("Plus comme ça",L_(d.voulus),n)
    :`<div class="nc-vide">${I("heart")}<b>Rien d'écarté</b><span>Garde le doigt sur une affiche, puis touche « Pas pour moi ». Le titre ne te sera plus proposé.</span></div>`)}
v.addEventListener("click",async e=>{
  if(e.target.closest("[data-ge-re]"))return charger();
  const b=e.target.closest("[data-ge-an]");if(!b)return;const x=G[+b.dataset.geAn];if(!x)return;b.disabled=true;
  const o=x.sorte==="titre"?{type:x.type,tmdb:x.tmdb}:null;
  if(await geste(x.sorte==="titre"?{sorte:"titre",cle:x.cle,nom:x.nom,geste:"annuler"}:{sorte:x.sorte,valeur:x.valeur,geste:"annuler"},o))charger();else b.disabled=false});
const aller=()=>{if(location.hash!=="#gouts")history.pushState(null,"","#gouts");window.montrerVue("gouts",true)};
function entree(){const mp=$("#menu-plus");if(!mp||mp.querySelector('[data-mv="gouts"]'))return;const g=mp.querySelector(".d-liste");if(!g)return;
  const a=document.createElement("a");a.href="#gouts";a.dataset.mv="gouts";a.innerHTML=`${I("thumbs-up")}<span>Tes goûts<small>Ce que tu as écarté ou demandé en plus</small></span>`;
  a.addEventListener("click",ev=>{ev.preventDefault();aller()});const ap=g.querySelector('[data-mv="nuit"]')||g.lastElementChild;if(ap)ap.after(a);else g.append(a)}
setTimeout(entree,300);addEventListener("load",()=>setTimeout(entree,350));

if(location.hash==="#gouts")window.montrerVue("gouts",true);
})();
