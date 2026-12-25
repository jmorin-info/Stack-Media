/* push-20261225 : notifications de l'application sur le téléphone, dans Réglages (push.py ; l'envoi est fait par la station).
   - Activation : la permission n'est demandée qu'après un appui sur « Activer les notifications » (exigence de l'iPhone).
   - Par profil et par appareil : l'abonnement est rangé sous le profil en cours ; le profil Enfants n'a pas de notifications.
   - Réglages par type (Sonne, Dans le résumé, Rien), heures calmes, résumé du jour ; pastille sur l'icône = non lus du centre.
   - États dits en clair : iPhone trop ancien ou application pas sur l'écran d'accueil, adresse non sécurisée, permission refusée. */
"use strict";
(function(){
const enf=()=>{try{return typeof profil!=="undefined"&&profil==="enfants"}catch(e){return false}};
const e_=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ic_=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const dire=(t,s)=>{if(typeof msg==="function")msg(t,s)};
const TYPES=[["probleme","Un problème","triangle-alert"],["arrivee","Arrivé chez toi","download"],["episode","Nouvel épisode","tv"],["sortie","Sortie d'un titre suivi","clapperboard"],["montee","Meilleure version","circle-arrow-up"],["date","Date repoussée","calendar-days"],["annonce","Vient d'être annoncé","info"],["nuit","Cette nuit","moon"]];
const AU_RESUME=["montee","date","annonce","nuit"];
let ETAT=null,APPAREIL="";
const installee=()=>window.matchMedia("(display-mode: standalone)").matches||navigator.standalone===true;
const possible=()=>"serviceWorker" in navigator&&"PushManager" in window&&"Notification" in window;
const qui=()=>{try{return localStorage.getItem("qui")||"parent"}catch(e){return "parent"}},garde=()=>{try{return localStorage.getItem("push-profil")||""}catch(e){return ""}};
const retenir=v=>{try{if(v)localStorage.setItem("push-profil",v);else localStorage.removeItem("push-profil")}catch(e){}};
const b64=s=>{const p="=".repeat((4-s.length%4)%4),b=atob((s+p).replace(/-/g,"+").replace(/_/g,"/"));return Uint8Array.from(b,c=>c.charCodeAt(0))};
async function empreinte(t){const h=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(t));return Array.from(new Uint8Array(h)).slice(0,8).map(x=>x.toString(16).padStart(2,"0")).join("")}
async function poster(ch,corps){try{const r=await fetch(ch,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(corps||{})});return await r.json()}catch(e){return{ok:false}}}
async function abonnement(){if(!possible()||Notification.permission!=="granted")return null;try{const r=await Promise.race([navigator.serviceWorker.ready,new Promise(f=>setTimeout(f,4000))]);return r?await r.pushManager.getSubscription():null}catch(e){return null}}
async function lire(){
  if(enf()){ETAT=null;return null}
  const a=await abonnement();APPAREIL=a?await empreinte(a.endpoint):"";
  try{const r=await fetch("/w/push/etat?appareil="+APPAREIL,{credentials:"same-origin"});const d=r.ok?await r.json():null;ETAT=d&&d.ok?d:null}catch(e){ETAT=null}
  /* l'appareil est abonné mais la station ne le connaît plus (changement de profil, abonnement renouvelé par le téléphone) : on le redonne */
  /* seulement pour le profil qui a activé sur cet appareil : ouvrir un autre profil un instant ne lui ajoute pas ses notifications */
  if(ETAT&&ETAT.disponible&&a&&!ETAT.abonne&&Notification.permission==="granted"&&garde()===qui()){const d=await poster("/w/push/abonner",{abonnement:a.toJSON()});if(d.ok)ETAT.abonne=true}
  if(window.ncPastille)window.ncPastille();else pastille(ETAT?ETAT.non_lus:0);return ETAT}
function pastille(n){try{if(!navigator.setAppBadge)return;if(n>0)navigator.setAppBadge(n);else navigator.clearAppBadge()}catch(e){}}
window.pushPastille=pastille;   /* le centre de notifications l'appelle quand le nombre de non lus change */

/* activer : appelé directement par l'appui (pas d'attente avant la demande de permission) */
function activer(bloc){
  const cle=ETAT&&ETAT.cle;if(!cle)return;
  Notification.requestPermission().then(async p=>{
    if(p!=="granted"){rendre(bloc);return}
    try{const r=await navigator.serviceWorker.ready;
      const a=await r.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:b64(cle)});
      const d=await poster("/w/push/abonner",{abonnement:a.toJSON()});
      if(!d.ok){await a.unsubscribe().catch(()=>{});dire(d.message||"Activation impossible pour l'instant : réessaie dans un moment.","err")}
      else{retenir(qui());dire("Notifications activées sur cet appareil.","ok")}
    }catch(e){dire("Activation impossible pour l'instant : réessaie dans un moment.","err")}
    await lire();rendre(bloc)})}
async function desactiver(bloc){
  const a=await abonnement();if(a){await poster("/w/push/desabonner",{appareil:APPAREIL});await a.unsubscribe().catch(()=>{})}retenir("");
  await lire();rendre(bloc);dire("Notifications désactivées sur cet appareil.")}

function etatType(p,k){return !p.types[k]?"rien":p.sonner[k]?"sonne":"resume"}
function rendre(m){
  if(!m)return;
  const titre="";
  if(!ETAT||!ETAT.disponible){m.innerHTML=`<p class="d-note">Les notifications ne sont pas disponibles pour l'instant. Réessaie dans un moment.</p>`;return}
  if(location.protocol!=="https:"){m.innerHTML=titre+`<div class="d-liste"><div class="d-ligne">${ic_("info")}<span class="d-lib">Adresse non sécurisée<small>Les notifications ont besoin de l'adresse sécurisée de l'application.</small></span></div>${ETAT.adresse?`<a class="d-ligne d-chev" href="${e_(ETAT.adresse)}/">${ic_("external-link")}<span class="d-lib">Ouvrir l'adresse sécurisée<small class="pn-ad">${e_(ETAT.adresse)}</small></span></a>`:""}
      <div class="d-ligne">${ic_("share")}<span class="d-lib">Puis, dans Safari : Partager, « Sur l'écran d'accueil »<small>Retire l'ancienne icône, ouvre la nouvelle et reviens ici.</small></span></div></div>`;return}
  if(!possible()||!installee()){m.innerHTML=titre+`<div class="d-liste"><div class="d-ligne">${ic_("smartphone")}<span class="d-lib">Pas encore possible sur cet appareil<small>Ton iPhone doit être en iOS 16.4 ou plus et l'application sur l'écran d'accueil.</small></span></div>
      <div class="d-ligne">${ic_("share")}<span class="d-lib">Dans Safari : Partager, puis « Sur l'écran d'accueil »<small>Ouvre ensuite l'application depuis son icône et reviens ici.</small></span></div></div>`;return}
  if(Notification.permission==="denied"){m.innerHTML=titre+`<div class="d-liste"><div class="d-ligne">${ic_("circle-x")}<span class="d-lib">Notifications refusées pour cette application<small>Autorise-les dans les Réglages de l'iPhone, rubrique Notifications, puis reviens ici.</small></span></div></div>`;return}
  if(!ETAT.abonne){m.innerHTML=titre+`<p class="d-note">Sois prévenu quand un titre que tu attends arrive, quand un nouvel épisode est là, ou en cas de problème. Tu choisis ensuite ce qui sonne.</p>
      <div class="pn-act"><button type="button" class="pn-principal" data-pn="activer">${ic_("bell")}Activer les notifications</button></div>
      <p class="d-note">Pour ce profil, sur cet appareil. Le texte des notifications voyage chiffré jusqu'à ton téléphone.</p>`;return}
  const p=ETAT.preferences;
  m.innerHTML=titre+`<div class="d-liste"><div class="d-ligne">${ic_("circle-check")}<span class="d-lib">Activées sur cet appareil<small>${ETAT.appareils>1?ETAT.appareils+" appareils pour ce profil":"Pour ce profil"}</small></span></div><button type="button" class="d-ligne" data-pn="essai">${ic_("bell")}<span class="d-lib">Envoyer un essai<small>Une notification arrive sur cet appareil dans la minute</small></span></button></div>
    ${TYPES.map(([k,l,i])=>`<div class="pn-type"><span class="pn-lib">${ic_(i)}${e_(l)}</span>
      <div class="d-seg pn-seg" role="radiogroup" aria-label="${e_(l)}">${[["sonne","Sonne"],["resume","Résumé"],["rien","Rien"]].filter(([v])=>!(AU_RESUME.includes(k)&&v==="sonne")).map(([v,t])=>`<button type="button" role="radio" data-pn-type="${k}" data-pn-v="${v}" aria-checked="${etatType(p,k)===v}">${t}</button>`).join("")}</div></div>`).join("")}
    <p class="d-note">Un titre que tu as demandé sonne dès qu'il arrive. Meilleures versions, dates repoussées, annonces et « Cette nuit » arrivent ensemble, dans le résumé du jour. Un problème sonne aussi la nuit.</p>
    <div class="d-liste">
      <label class="d-ligne">${ic_("moon")}<span class="d-lib">Heures calmes<small>Rien ne sonne, sauf un problème</small></span><span class="pn-h"><input type="time" data-pn-h="calme.debut" value="${e_(p.calme.debut)}" aria-label="Début des heures calmes"> à <input type="time" data-pn-h="calme.fin" value="${e_(p.calme.fin)}" aria-label="Fin des heures calmes"></span></label>
      <label class="d-ligne">${ic_("calendar-days")}<span class="d-lib">Résumé du jour<small>Une seule notification pour tout ce qui n'a pas sonné</small></span><span class="pn-h"><input type="time" data-pn-h="resume.heure" value="${e_(p.resume.heure)}" aria-label="Heure du résumé" ${p.resume.actif?"":"disabled"}><button type="button" role="switch" class="pn-int" data-pn="resume" aria-checked="${p.resume.actif}" aria-label="Résumé du jour"></button></span></label>
    </div>
    <div class="d-liste"><button type="button" class="d-ligne" data-pn="couper">${ic_("circle-x")}<span class="d-lib">Désactiver sur cet appareil</span></button></div>`}
async function regler(m,corps){const d=await poster("/w/push/preferences",corps);if(d.ok){ETAT.preferences=d.preferences;rendre(m)}else dire("Réglage non enregistré pour l'instant : réessaie dans un moment.","err")}
/* Réglages : une ligne « Notifications » avec son état ; elle ouvre sa propre feuille (aussi depuis le centre, bouton Régler) */
const resumeEtat=()=>!ETAT||!ETAT.disponible?"Pas disponible pour l'instant":ETAT.abonne?"Activées sur cet appareil":location.protocol!=="https:"?"À activer depuis l'adresse sécurisée":!possible()||!installee()?"À activer depuis l'écran d'accueil":Notification.permission==="denied"?"Refusées dans l'iPhone":"À activer sur cet appareil";
async function ouvrir(){
  if(enf()||typeof window.designFeuille!=="function")return;
  const f=window.designFeuille("pn-feuille","Notifications"),c=f.querySelector(".d-feuille-c")||f;c.innerHTML="";
  if(!f.open)f.showModal();await bloc(c)}
window.pushReglages=ouvrir;
async function reglages(f){
  if(enf())return;
  const c=f.querySelector(".d-feuille-c")||f;if(c.querySelector(".pn-entree"))return;
  const m=document.createElement("div");m.className="pn-entree";
  const ligne=()=>{m.innerHTML=`<h3 class="d-groupe">Notifications</h3><div class="d-liste"><button type="button" class="d-ligne d-chev">${ic_("bell")}<span class="d-lib">Notifications<small>${e_(resumeEtat())}</small></span></button></div>`};
  ligne();c.prepend(m);m.addEventListener("click",ev=>{if(ev.target.closest("button")){f.close();setTimeout(ouvrir,60)}});
  await lire();ligne()}
async function bloc(c){
  const m=document.createElement("div");m.className="pn-bloc";
  m.innerHTML=`<p class="d-note">Chargement…</p>`;c.appendChild(m);
  m.addEventListener("click",ev=>{
    const b=ev.target.closest("[data-pn],[data-pn-type]");if(!b)return;
    if(b.dataset.pnType){const k=b.dataset.pnType,v=b.dataset.pnV;regler(m,{types:{[k]:v!=="rien"},sonner:{[k]:v==="sonne"}});return}
    if(b.dataset.pn==="activer")activer(m);
    else if(b.dataset.pn==="couper")desactiver(m);
    else if(b.dataset.pn==="resume"){ev.preventDefault();regler(m,{resume:{actif:b.getAttribute("aria-checked")!=="true"}})}
    else if(b.dataset.pn==="essai")poster("/w/push/essai",{appareil:APPAREIL}).then(d=>dire(d.message||"Essai impossible pour l'instant.",d.ok?undefined:"err"))});
  m.addEventListener("change",ev=>{const i=ev.target.closest("[data-pn-h]");if(!i||!i.value)return;const [bloc,k]=i.dataset.pnH.split(".");regler(m,{[bloc]:{[k]:i.value}})});
  await lire();rendre(m)}
const style=document.createElement("style");
style.textContent=`#pn-feuille .d-note{font-size:14px;line-height:1.45;color:var(--t2);padding:0 16px 12px;margin:0}#pn-feuille .d-seg{margin-inline:16px}.pn-ad{overflow-wrap:anywhere}a.d-ligne{text-decoration:none;color:var(--t1)}.pn-act{padding:4px 16px 12px}.pn-principal{width:100%;min-height:48px;border-radius:var(--r);background:#D4A54A!important;color:#000!important;font-size:16px;font-weight:600;display:inline-flex;align-items:center;justify-content:center;gap:8px}
.pn-principal svg{width:20px;height:20px}.pn-type{padding:0 0 4px}.pn-lib{display:flex;align-items:center;gap:8px;padding:6px 16px 0;font-size:16px;color:var(--t1)}.pn-lib svg{width:18px;height:18px;color:var(--t2)}
.pn-seg{margin-top:6px}.pn-h{display:inline-flex;align-items:center;gap:6px;color:var(--t2);font-size:14px}.pn-h input::-webkit-calendar-picker-indicator{display:none}.pn-h input{background:var(--s2);color:var(--t1);border:0;border-radius:8px;min-height:44px;padding:0 8px;font:inherit}
.pn-int{width:48px;height:44px;min-height:44px;min-width:48px;padding:0;border:0;background:none!important;position:relative;flex:none}.pn-int::before{content:"";position:absolute;inset:8px 0;border-radius:14px;background:var(--s3)}.pn-int::after{content:"";position:absolute;top:11px;left:3px;width:22px;height:22px;border-radius:50%;background:#fff;transition:transform .15s}
.pn-int[aria-checked="true"]::before{background:#D4A54A}.pn-int[aria-checked="true"]::after{transform:translateX(20px)}`;
document.head.appendChild(style);
new MutationObserver(()=>{const f=document.querySelector("dialog.d-reglages[open]");if(f)reglages(f)}).observe(document.body,{subtree:true,attributes:true,attributeFilter:["open"]});
/* à l'ouverture et au retour dans l'application : pastille à jour, abonnement redonné si besoin */
lire();document.addEventListener("visibilitychange",()=>{if(!document.hidden)lire()});
/* une notification touchée pendant que l'application est ouverte : le service worker donne l'adresse à ouvrir */
if("serviceWorker" in navigator)navigator.serviceWorker.addEventListener("message",ev=>{const d=ev.data||{};if(d.push==="ouvrir"&&typeof d.lien==="string"&&d.lien.startsWith("#")){location.hash=d.lien}});
})();
