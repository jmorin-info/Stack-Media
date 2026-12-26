/* ensemble.js (pwa-suite-20261224, lot À voir ensemble ; maquette plan/maquettes-interface-20261225/a-voir-ensemble.html) : liste commune des deux adultes.
   1. fiche : « Proposer à <l'autre> » à côté de « Ma liste » ; un titre proposé par l'autre s'y répond « Oui » ou « Pas ce soir » ;
   2. accueil : une ligne sous « Ce soir », seulement quand une proposition attend ta réponse ; Ma liste : une ligne au-dessus, seulement s'il y a quelque chose ;
   3. feuille « À voir ensemble » : propositions, titres acceptés (retrait), réponses ; « Choisir pour ce soir » ouvre « Ce soir » à deux.
   Les noms viennent des profils (GET /w/ensemble). Profil Enfants : rien n'est demandé, rien n'est affiché.
   Sur la fiche, rien n'est réécrit si le contenu ne change pas (sinon la fiche n'est jamais au repos : panne du 25/12). */
(function(){
const $=(s,r=document)=>r.querySelector(s);
const E=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const F=s=>E(s).replace(/ ([:;!?»])/g,"\u00a0$1").replace(/« /g,"«\u00a0");
const I=n=>`<svg class="ic" aria-hidden="true" focusable="false"><use href="#i-${n}"/></svg>`;
const T=x=>typeof x==="string"?x:"",L_=x=>Array.isArray(x)?x.filter(y=>y&&typeof y==="object"):[];
const U=u=>/^(https:\/\/|\/w\/img\/)/.test(T(u))?u:"";
const enf=()=>typeof profil!=="undefined"&&profil==="enfants"||document.body.classList.contains("enfants");
const dire=t=>{if(t&&typeof msg==="function")msg(t,"ok")};
if(!$("#i-users"))document.body.insertAdjacentHTML("afterbegin",`<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false"><symbol id="i-users" viewBox="0 0 24 24"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></symbol></svg>`);
const st=document.createElement("style");st.id="ensemble-style";st.textContent=`
.en-ligne{margin:12px 0 0}.en-ligne button{display:flex;align-items:center;gap:12px;width:100%;min-height:56px;padding:8px 16px;border:0;border-radius:var(--r,12px);background:var(--s1);color:var(--t1);font:inherit;text-align:left;cursor:pointer}
.en-ligne .ic{flex:none;width:22px;height:22px;color:var(--t2)}.en-ligne span{flex:1;min-width:0;font-weight:600}.en-ligne small{display:block;margin-top:2px;font-size:14px;font-weight:400;color:var(--t2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.en-ligne button:focus-visible{outline:2px solid var(--laiton)}
#en-liste{margin:8px 0 12px}body:not([data-vue="ma-liste"]) #en-liste,body.d-cherche #en-liste,body.cherche #en-liste,body.enfants .en-ligne,body.enfants .en-bt,body.enfants .en-rep{display:none!important}
@media(min-width:900px){.en-ligne{max-width:560px}dialog#en-feuille{max-width:640px}}
.en-rep{flex:1 1 100%;margin:0 0 8px;padding:12px 16px;border-radius:var(--r,12px);background:var(--s1);font-size:16px;line-height:1.4;color:var(--t1)}
.en-rep p{margin:0}.en-oui-non{display:flex;gap:8px;margin-top:12px}
html body .en-oui-non button.en-b,html body #f-corps .fiche-act .en-oui-non button.en-b:not(.prim){flex:1 1 0;display:inline-flex;flex-direction:row;align-items:center;justify-content:center;gap:8px;min-width:0;max-width:none;min-height:48px;padding:0 12px;border:0;border-radius:12px;font:inherit;font-size:16px;font-weight:600;cursor:pointer;background:var(--s2)!important;color:var(--t1)}
html body .en-oui-non button.en-b.en-oui,html body #f-corps .fiche-act .en-oui-non button.en-b.en-oui:not(.prim){background:var(--laiton-fond)!important;color:var(--sur-laiton)!important}html body .en-oui-non button.en-b .ic{width:20px!important;height:20px!important}
.en-oui-non button:focus-visible,.en-t:focus-visible,.en-x:focus-visible,.en-soir:focus-visible{outline:2px solid var(--laiton);outline-offset:2px}
[aria-busy="true"].en-bt,[aria-busy="true"] .en-b,[aria-busy="true"] .en-x{opacity:.6}
#en-feuille h4{margin:24px 0 4px;font-size:14px;font-weight:600;color:var(--t2)}#en-feuille h4:first-child{margin-top:0}
.en-l{margin:0;padding:0;list-style:none}.en-l>li{padding:8px 0}.en-l>li+li{border-top:1px solid var(--s2)}
.en-r{display:flex;align-items:center;gap:8px}
.en-t{flex:1;display:flex;align-items:center;gap:12px;min-width:0;min-height:72px;padding:0;border:0;border-radius:var(--r-s,6px);background:none;color:var(--t1);font:inherit;text-align:left;cursor:pointer}.en-t:hover:not(:disabled){background:none}.en-t:hover b{text-decoration:underline;text-underline-offset:3px}
.en-i{position:relative;flex:none;width:48px;height:72px;border-radius:var(--r-s,6px);overflow:hidden;background:var(--s2)}.en-i img{width:100%;height:100%;object-fit:cover;display:block}
.en-x_{min-width:0}.en-x_ b{display:block;font-size:16px;font-weight:600;line-height:1.3}.en-x_ small{display:block;margin-top:2px;font-size:14px;line-height:1.4;color:var(--t2);font-variant-numeric:tabular-nums}
.en-x{flex:none;display:grid;place-items:center;width:44px;height:44px;min-height:44px;padding:0;border:0;border-radius:50%;background:none;color:var(--t2);cursor:pointer}.en-x .ic{width:20px;height:20px}
.en-l .en-oui-non{margin:4px 0 8px}
.en-soir{display:flex;align-items:center;justify-content:center;gap:8px;width:100%;min-height:48px;margin:8px 0 4px;border:0;border-radius:12px;background:var(--s2);color:var(--t1);font:inherit;font-size:16px;font-weight:600;cursor:pointer}.en-soir .ic{width:20px;height:20px}
.en-v{padding:32px 0 24px;text-align:center;color:var(--t2);line-height:1.45}.en-v b{display:block;margin-bottom:4px;font-size:16px;color:var(--t1)}
`;document.head.appendChild(st);

let V=null,LU=0,OCCUPE=false;
const cleL=()=>"ensemble:"+(window.QUI||"parent");
const bon=d=>d&&d.ok===true&&d.autre&&T(d.autre.nom)&&Array.isArray(d.ensemble)&&Array.isArray(d.recues)?d:null;
const retenir=()=>{try{V?localStorage.setItem(cleL(),JSON.stringify(V)):localStorage.removeItem(cleL())}catch(e){}};
if(!enf())try{V=bon(JSON.parse(localStorage.getItem(cleL())||"null"))}catch(e){}
const autre=()=>T(V&&V.autre.nom);
function etat(type,tmdb){
  const q=l=>L_(V&&V[l]).find(x=>x.type===type&&+x.tmdb===+tmdb);
  for(const l of ["ensemble","recues","envoyees"]){const x=q(l);if(x)return {e:l,x}}
  const r=q("reponses");return r?{e:r.de_moi?"non":"refuse",x:r}:{e:"",x:null}}
async function lire(vieux=0){
  if(enf()||Date.now()-LU<vieux)return;LU=Date.now();
  try{const r=await fetch("/w/ensemble",{credentials:"same-origin",cache:"no-store"});if(!r.ok&&r.status!==404)return;
    const d=r.ok?await r.json():null;if(OCCUPE)return;V=bon(d);retenir();tout()}catch(e){}}   /* hors connexion : la dernière liste connue reste */
async function agir(action,o){
  if(OCCUPE)return null;OCCUPE=true;occupe(true);
  let d=null;
  try{const r=await fetch("/w/ensemble",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify({action,type:o.type,tmdb:+o.tmdb})});d=await r.json()}catch(e){}
  OCCUPE=false;occupe(false);
  if(d&&bon(d.vue)){V=d.vue;LU=Date.now();retenir();tout()}
  if(!d||!d.ok){if(typeof msg==="function")msg(T(d&&d.message)||"Pas enregistré pour l'instant. Réessaie dans un moment.","err");return null}
  return d}
/* un geste, son message, et « Annuler » quand l'inverse existe */
async function geste(action,o){
  const av=etat(o.type,o.tmdb).e,d=await agir(action,o);if(!d)return;
  const inverse=action==="proposer"&&etat(o.type,o.tmdb).e==="envoyees"?"retirer":action==="retirer"&&av==="ensemble"?"remettre":action==="retirer"&&av==="envoyees"?"proposer":"";
  if(inverse&&window.annulable)window.annulable(T(d.message),async()=>{const r=await agir(inverse,o);if(r)dire(T(r.message))});else dire(T(d.message))}
function occupe(oui){document.querySelectorAll(".en-bt,.en-rep,#en-feuille .d-feuille-c").forEach(x=>oui?x.setAttribute("aria-busy","true"):x.removeAttribute("aria-busy"))}

/* ---------- 1. fiche ---------- */
function titreFiche(){   /* le titre de la fiche affichée : porté par son propre bouton « Partager » (jamais celui de la fiche d'avant) */
  const f=$("#fiche"),z=f&&f.open&&$("#f-corps .fiche-act"),p=z&&$('[data-a="partager"]',z),m=/^(movie|tv):([1-9]\d{0,8})(?:\||$)/.exec(p&&p.dataset.k||"");
  return m?{z,p,type:m[1],tmdb:+m[2]}:null}
const OUI_NON=`<div class="en-oui-non"><button type="button" class="en-b en-oui" data-en="oui">${I("check")}Oui</button><button type="button" class="en-b" data-en="non">Pas ce soir</button></div>`;
function fiche(){
  const o=titreFiche();if(!o)return;
  const {z,p}=o;let b=$(".en-bt",z),r=$(".en-rep",z);
  if(!V||enf()){if(b)b.remove();if(r)r.remove();return}
  const {e}=etat(o.type,o.tmdb),n=autre(),avait=z.contains(document.activeElement)&&document.activeElement.closest(".en-bt,.en-rep");
  /* [action, icône, texte, enfoncé] */
  const B=e==="recues"?null:e==="ensemble"?["retirer","check","À voir ensemble",true]:e==="envoyees"?["retirer","check","Proposé à "+n,true]:e==="non"?["oui","users","Dire oui finalement",false]:["proposer","users","Proposer à "+n,false];
  const R=e==="recues"?`<p>${F(n+" te propose de le voir ensemble.")}</p>${OUI_NON}`:e==="refuse"?`<p>${F(n+" a répondu : pas ce soir.")}</p>`:"";
  if(R){if(!r){r=document.createElement("div");r.className="en-rep"}if(r.dataset.h!==R){r.dataset.h=R;r.innerHTML=R}if(z.firstElementChild!==r)z.prepend(r)}else if(r)r.remove();
  if(B){const h=I(B[1])+`<span>${E(B[2])}</span>`;
    if(!b){b=document.createElement("button");b.type="button";b.className="en-bt"}
    if(b.dataset.h!==h){b.dataset.h=h;b.innerHTML=h}
    if(b.dataset.en!==B[0])b.dataset.en=B[0];
    if(b.getAttribute("aria-pressed")!==String(B[3]))b.setAttribute("aria-pressed",String(B[3]));
    if(p.previousElementSibling!==b)p.before(b)}
  else if(b)b.remove();
  if(avait&&!avait.isConnected){const c=$(".en-bt",z)||$(".en-rep button",z);if(c)c.focus({preventScroll:true})}}
document.addEventListener("click",e=>{const b=e.target.closest("#f-corps [data-en]");if(!b)return;const o=titreFiche();if(o)geste(b.dataset.en,{type:o.type,tmdb:o.tmdb})});
{const prev=window.ficheReplisApres;window.ficheReplisApres=function(){if(prev)prev();try{fiche();lire(60000)}catch(e){}}}

/* ---------- 2. lignes de l'accueil et de Ma liste ---------- */
function ligne(id,titre,sous,poser){
  let z=document.getElementById(id);
  if(!titre){if(z)z.remove();return}
  if(!z){z=document.createElement("div");z.id=id;z.className="en-ligne";z.innerHTML=`<button type="button" aria-haspopup="dialog">${I("users")}<span></span>${I("chevron-right")}</button>`;
    z.firstChild.addEventListener("click",ouvrir);if(!poser(z))return}
  const h=`${F(titre)}<small>${F(sous)}</small>`,s=$("span",z);if(s.dataset.h!==h){s.dataset.h=h;s.innerHTML=h}}
function lignes(){
  const R=L_(V&&V.recues),A=L_(V&&V.ensemble),P=L_(V&&V.envoyees),N=L_(V&&V.reponses).filter(x=>!x.de_moi),n=autre(),ok=V&&!enf();
  const prop=R.length>1?`${n} te propose ${R.length} titres`:R.length?`${n} te propose un titre`:"";
  ligne("s-ensemble",ok&&prop,R.length?R.map(x=>T(x.titre)).join(", "):"",z=>{const c=$("#s-cesoir")||$("#ac-envie")||$("#d-une");if(!c)return false;c.after(z);return true});
  ligne("en-liste",ok&&(R.length+A.length+P.length+N.length)?"À voir ensemble":"",[prop,A.length?`${A.length} titre${A.length>1?"s":""} choisi${A.length>1?"s":""} à deux`:"",!prop&&!A.length?(P.length?`En attente : ${n}`:`${n} : pas ce soir`):""].filter(Boolean).join(" · "),
    z=>{const v=$("#vue-ma-liste");if(!v)return false;v.before(z);return true})}

/* ---------- 3. feuille ---------- */
const CARTES_={};
function carte(x,sous,fin,apres=""){
  const k=x.type+":"+(+x.tmdb),po=U(x.poster);CARTES_[k]=x;
  return `<li data-en-k="${E(k)}"><div class="en-r"><button type="button" class="en-t" data-en-fiche><span class="en-i">${po?`<img src="${E(po)}" alt="" width="48" height="72" loading="lazy" decoding="async">`:""}</span><span class="en-x_"><b>${F(T(x.titre))}</b><small>${F(T(x.ligne))}</small>${sous?`<small>${F(sous)}</small>`:""}</span></button>${fin}</div>${apres}</li>`}
const croix=(x,quoi)=>`<button type="button" class="en-x" data-en="retirer" aria-label="${E(quoi+" « "+T(x.titre)+" »")}">${I("x")}</button>`;
function rendre(){
  const f=$("#en-feuille"),c=f&&$(".d-feuille-c",f);if(!c)return;
  const n=autre(),R=L_(V&&V.recues),A=L_(V&&V.ensemble),P=L_(V&&V.envoyees),N=L_(V&&V.reponses).filter(x=>!x.de_moi);
  const bloc=(t,l)=>l.length?`<h4>${F(t)}</h4><ul class="en-l">${l.join("")}</ul>`:"";
  const vu=x=>{const q=(Array.isArray(x.vu_par)?x.vu_par:[]).filter(T);return q.length?`Déjà vu par ${q.join(" et ")}`:""};
  const h=!V?`<div class="en-v"><b>Pas lisible pour l'instant</b>Réessaie dans un moment.</div>`:!(R.length+A.length+P.length+N.length)?`<div class="en-v"><b>Rien à voir ensemble pour l'instant</b>${F(`Sur une fiche, touche « Proposer à ${n} ».`)}</div>`:
    bloc(`${n} te propose`,R.map(x=>carte(x,vu(x),"",OUI_NON)))
    +bloc("Choisis à deux",A.map(x=>carte(x,[`Proposé par ${T(x.par)}`,vu(x)].filter(Boolean).join(" · "),croix(x,"Retirer"))))
    +(A.some(x=>x.chez_toi)&&window.ceSoirOuvrir?`<button type="button" class="en-soir" data-en-soir>${I("moon")}Choisir pour ce soir</button>`:"")
    +bloc(`Proposés à ${n}`,P.map(x=>carte(x,"En attente de sa réponse",croix(x,"Ne plus proposer"))))
    +bloc(`${n} : pas ce soir`,N.map(x=>carte(x,"Tu pourras le proposer un autre jour.","")));
  if(c.dataset.h===h)return;
  const act=c.contains(document.activeElement)?[...c.querySelectorAll("button")].indexOf(document.activeElement):-1;
  c.dataset.h=h;c.innerHTML=h;
  if(act>=0){const L=[...c.querySelectorAll("button")],b=L[Math.min(act,L.length-1)]||$("h3",f);if(b)b.focus({preventScroll:true})}}
function ouvrir(){
  const f=window.designFeuille("en-feuille","À voir ensemble"),c=$(".d-feuille-c",f);c.onclick=toucher;rendre();if(!f.open)f.showModal();lire()}
function toucher(e){
  const b=e.target.closest("button");if(!b)return;
  if(b.hasAttribute("data-en-soir")){$("#en-feuille").close();const g=T(V&&V.groupe);setTimeout(()=>window.ceSoirOuvrir(g),60);return}
  const li=b.closest("[data-en-k]"),x=li&&CARTES_[li.dataset.enK];if(!x)return;
  if(b.hasAttribute("data-en-fiche")){if(typeof window.ouvrirFiche==="function")window.ouvrirFiche({type:x.type,tmdb:+x.tmdb,titre:T(x.titre),annee:x.annee||null,poster:U(x.poster),_m:"ensemble"});return}
  if(b.dataset.en)geste(b.dataset.en,{type:x.type,tmdb:+x.tmdb})}
window.ensembleOuvrir=ouvrir;

function tout(){lignes();fiche();if($("#en-feuille[open]"))rendre()}
if(enf())return;
tout();setTimeout(()=>lire(),900);
document.addEventListener("visibilitychange",()=>{if(!document.hidden)lire(30000)});
new MutationObserver(()=>{if(document.body.dataset.vue==="ma-liste")lire(10000)}).observe(document.body,{attributes:true,attributeFilter:["data-vue"]});
})();
