/* profils.js (pwa-suite-20261224) : profils du foyer : titulaire, second adulte, Enfants… (serveur : foyer.py ; contrat : plan/PROFILS-20261224.md).
   Chargé AVANT le script principal de page.html :
   1. profil choisi sur cet appareil (localStorage « qui ») ; le filtre de catalogue de la page (« profil » : parent / enfants) en découle ;
   2. chaque requête de la page vers /w/* et /a/* porte l'en-tête X-Profil (notes, Ma liste, Pour toi, vus, Bilan… du profil) ;
   3. après chargement : écran « Qui regarde ? » tant qu'aucun profil n'est choisi sur l'appareil, feuille de profil (avatar de l'en-tête),
      Réglages › Profils (créer, renommer, couleur, profil enfant, supprimer = archiver), « La TV est utilisée par ».
   Aucun mot de passe ni code (décision de jmorin : réseau de la maison sans mot de passe). */
(()=>{"use strict";
const LS={get(k){try{return localStorage.getItem(k)}catch(e){return null}},set(k,v){try{localStorage.setItem(k,v)}catch(e){}}};
const DEF=[{id:"parent",nom:"Parent",teinte:"#D4A54A",couleur:"laiton",enfant:false,supprimable:false},{id:"camille",nom:"Camille",teinte:"#6E4A6B",couleur:"prune",enfant:false,supprimable:true},
  {id:"enfants",nom:"Enfants",teinte:"#2B4A7A",couleur:"bleu",enfant:true,supprimable:true}];
let REG=null;try{REG=JSON.parse(LS.get("profils-reg")||"null")}catch(e){}
const liste=()=>(REG&&Array.isArray(REG.profils)&&REG.profils.length?REG.profils:DEF);
const trouve=id=>liste().find(p=>p.id===id);
let QUI=LS.get("qui");
if(QUI&&!/^[a-z][a-z0-9-]{1,23}$/.test(QUI))QUI=null;
if(QUI){const p=trouve(QUI);LS.set("profil",p&&p.enfant?"enfants":"parent")}
window.QUI=QUI;
window.profilActif=()=>trouve(window.QUI||"parent")||DEF[0];
/* en-tête X-Profil sur les requêtes de la page (même origine) */
const f0=window.fetch.bind(window);
window.fetch=(u,o)=>{
  try{const url=typeof u==="string"?u:(u&&u.url)||"";const ch=url.startsWith(location.origin)?url.slice(location.origin.length):url;
    if(window.QUI&&/^\/(w|a)\//.test(ch)){o=Object.assign({},o||{});const h=new Headers(o.headers||(typeof u!=="string"&&u.headers)||{});h.set("X-Profil",window.QUI);o.headers=h}}catch(e){}
  return f0(u,o)};

const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const clair=hex=>{const m=/^#?([0-9a-f]{6})$/i.exec(hex||"");if(!m)return false;const n=parseInt(m[1],16),r=n>>16,g=n>>8&255,b=n&255;return (0.299*r+0.587*g+0.114*b)>150};
const pastille=(p,cl)=>`<span class="pf-av${cl?" "+cl:""}" style="background:${esc(p.teinte||"#4A5A6E")};color:${clair(p.teinte)?"#15100A":"#FFFFFF"}" aria-hidden="true">${esc((p.nom||"?").trim().charAt(0).toUpperCase())}</span>`;
const ic=(n)=>window.ic?window.ic(n):"";
const ENT={"Content-Type":"application/json","X-Requested-With":"demandes"};
async function lireRegistre(){try{const r=await fetch("/w/profils",{credentials:"same-origin",cache:"no-store"});if(!r.ok)throw 0;REG=await r.json();LS.set("profils-reg",JSON.stringify({profils:REG.profils,couleurs:REG.couleurs}));return REG}catch(e){return REG}}
async function poster(u,c){try{const r=await fetch(u,{method:"POST",credentials:"same-origin",headers:ENT,body:JSON.stringify(c)});const d=await r.json().catch(()=>({}));return Object.assign({ok:r.ok},d)}catch(e){return {ok:false,message:"Service injoignable"}}}
const msg=t=>{const m=document.getElementById("msg");if(m&&window.msg){window.msg(t)}else if(m){m.textContent=t}};

/* changer de profil : le filtre (cookie Enfants) suit, puis la page se recharge sur les données du profil */
async function choisir(id){
  const p=trouve(id);if(!p)return;
  const avant=window.QUI;
  LS.set("qui",id);LS.set("profil",p.enfant?"enfants":"parent");window.QUI=id;
  const d=await poster("/w/profil",{profil:id});
  if(d&&d.ok===false&&d.message)msg(d.message);
  if(avant===null&&id==="parent"&&!document.body.classList.contains("enfants")){fermerQui();majAvatar();return}   /* première ouverture : les données chargées sont déjà celles de Parent */
  location.reload();
}

/* ---------- styles (jetons de la direction de design : --s1, --s2, --t1, --laiton…) ---------- */
const CSS=`
.pf-av{display:inline-flex;align-items:center;justify-content:center;border-radius:50%;font-weight:700;flex:none;width:32px;height:32px;font-size:15px;line-height:1}
.pf-av.pf-l{width:84px;height:84px;font-size:36px;border-radius:50%}   /* revue design (24) : rond partout */
.pf-av.pf-m{width:40px;height:40px;font-size:18px}
#qui-regarde{position:fixed;inset:0;z-index:2147483000;background:radial-gradient(120% 80% at 50% 0%,#1a1712 0%,#000 60%);color:#F2EEE6;color:var(--t1,#F2EEE6);display:flex;flex-direction:column;align-items:center;justify-content:center;padding:24px;overflow:auto}
#qui-regarde h2{font-size:clamp(24px,5vw,34px);font-weight:600;margin:0 0 28px;letter-spacing:-.01em}
#qui-regarde .pf-grille{display:flex;flex-wrap:wrap;gap:22px 12px;justify-content:center;max-width:640px;list-style:none;margin:0;padding:0}
#qui-regarde .pf-choix{background:none;border:0;color:inherit;display:flex;flex-direction:column;align-items:center;gap:10px;padding:6px;border-radius:26px;min-width:96px;min-height:44px;cursor:pointer;font:inherit}
#qui-regarde .pf-choix:hover .pf-av,#qui-regarde .pf-choix:focus-visible .pf-av{outline:3px solid var(--t1,#F2EEE6);outline-offset:3px}
#qui-regarde .pf-choix:focus-visible{outline:none}
#qui-regarde .pf-nom{font-size:16px;color:var(--t2,#B3ADA2)}
#qui-regarde .pf-choix:hover .pf-nom,#qui-regarde .pf-choix:focus-visible .pf-nom{color:var(--t1,#F2EEE6)}
#qui-regarde .pf-gerer{margin-top:34px;background:none;border:1px solid var(--s3,#26262A);color:var(--t2,#B3ADA2);border-radius:999px;padding:0 20px;min-height:44px;font:inherit;font-size:15px;cursor:pointer}
#qui-regarde .pf-note{margin:14px 0 0;color:var(--t3,#96918A);font-size:13px;text-align:center;max-width:420px}
#d-avatar .d-ini.pf-ini{width:32px;height:32px;border-radius:50%;display:inline-flex;align-items:center;justify-content:center;font-weight:700}
.pf-ligne{display:flex;align-items:center;gap:14px;width:100%;min-height:60px;padding:8px 16px;background:transparent;border:0;color:var(--t1);text-align:left;font:inherit;cursor:pointer}
.pf-ligne+.pf-ligne{box-shadow:inset 0 1px 0 var(--s3)}
.pf-ligne .pf-lib{flex:1;min-width:0;display:flex;flex-direction:column;font-size:16px}
.pf-ligne .pf-lib small{color:var(--t2);font-size:13px;margin-top:2px}
.pf-ligne .pf-ok svg{width:22px;height:22px;color:var(--laiton)}
.pf-ligne .pf-chev svg{width:18px;height:18px;color:var(--t3)}
.pf-ligne:focus-visible{outline:2px solid var(--laiton);outline-offset:-2px}
.pf-form label{display:block;font-size:14px;color:var(--t2);margin:12px 0 6px}
.pf-form input[type=text]{width:100%;box-sizing:border-box;min-height:44px;border-radius:12px;border:1px solid var(--s3);background:var(--s2);color:var(--t1);padding:0 12px;font:inherit;font-size:16px}
.pf-coul{display:flex;flex-wrap:wrap;gap:10px}
.pf-coul button{width:44px;height:44px;border-radius:50%;border:2px solid transparent;cursor:pointer;padding:0}
.pf-coul button[aria-checked=true]{border-color:var(--t1);box-shadow:0 0 0 2px var(--s1) inset}
.pf-case{display:flex;align-items:center;gap:12px;min-height:44px;margin-top:10px;color:var(--t1);font-size:15px}
.pf-case input{width:22px;height:22px;accent-color:var(--laiton)}
.pf-bts{display:flex;flex-direction:column;gap:10px;margin-top:20px}
.pf-bts button{min-height:48px;border-radius:12px;border:0;font:inherit;font-weight:600;font-size:16px;cursor:pointer}
.pf-bts .pf-ok-bt{background:var(--laiton);color:var(--sur-laiton,#15100A)}
.pf-bts .pf-suppr{background:var(--s2);color:var(--danger,#E5484D)}
.pf-note2{font-size:13px;color:var(--t2);margin:8px 0 0}
`;
function poserCss(){if(document.getElementById("pf-css"))return;const s=document.createElement("style");s.id="pf-css";s.textContent=CSS;document.head.appendChild(s)}

/* ---------- « Qui regarde ? » ---------- */
let precedent=null;
function ouvrirQui(){
  poserCss();let o=document.getElementById("qui-regarde");
  if(!o){o=document.createElement("div");o.id="qui-regarde";o.setAttribute("role","dialog");o.setAttribute("aria-modal","true");o.setAttribute("aria-labelledby","qui-t");document.body.appendChild(o)}
  const L=liste();
  o.innerHTML=`<h2 id="qui-t">Qui regarde ?</h2><ul class="pf-grille">${L.map(p=>`<li><button type="button" class="pf-choix" data-pf="${esc(p.id)}" aria-label="${esc(p.nom)}${p.enfant?" (profil enfant)":""}">${pastille(p,"pf-l")}<span class="pf-nom">${esc(p.nom)}</span></button></li>`).join("")}</ul>
    ${window.QUI&&trouve(window.QUI)&&!trouve(window.QUI).enfant?`<button type="button" class="pf-gerer" data-pf-gerer>Gérer les profils</button>`:""}
    <p class="pf-note">Le choix est gardé sur cet appareil. Pour changer plus tard : la pastille en haut à droite.</p>`;
  o.hidden=false;document.documentElement.style.overflow="hidden";
  precedent=document.activeElement;
  o.onclick=e=>{const b=e.target.closest("[data-pf]");if(b){choisir(b.dataset.pf);return}if(e.target.closest("[data-pf-gerer]")){fermerQui();gerer()}};
  o.onkeydown=e=>{if(e.key==="Escape"&&window.QUI){fermerQui()}
    if(e.key==="Tab"){const f=[...o.querySelectorAll("button")];if(!f.length)return;const i=f.indexOf(document.activeElement);
      if(e.shiftKey&&i<=0){e.preventDefault();f[f.length-1].focus()}else if(!e.shiftKey&&i===f.length-1){e.preventDefault();f[0].focus()}}};
  setTimeout(()=>{const b=o.querySelector(`[data-pf="${window.QUI||"parent"}"]`)||o.querySelector("[data-pf]");if(b&&window.navClavier)b.focus();else{o.tabIndex=-1;o.focus({preventScroll:true})}},30);   /* revue design (24) : pas d'anneau au premier affichage tactile */
}
function fermerQui(){const o=document.getElementById("qui-regarde");if(o){o.hidden=true;o.innerHTML=""}document.documentElement.style.overflow="";if(precedent&&precedent.focus)try{precedent.focus()}catch(e){}}
window.quiRegarde=ouvrirQui;

/* ---------- avatar de l'en-tête et feuille « Profil » ---------- */
function majAvatar(){
  const b=document.getElementById("d-avatar");if(!b)return;const p=window.profilActif();
  const i=b.querySelector(".d-ini");if(i){i.textContent=(p.nom||"?").charAt(0).toUpperCase();i.classList.add("pf-ini");i.style.background=p.teinte||"";i.style.color=clair(p.teinte)?"#15100A":"#FFFFFF"}
  b.setAttribute("aria-label","Profil : "+p.nom+". Changer de profil");b.title="Profil : "+p.nom;
}
window.profilsMaj=majAvatar;
function feuilleProfil(){
  if(!window.designFeuille)return null;
  const f=window.designFeuille("d-profil","Qui regarde ?");const c=f.querySelector(".d-feuille-c");const P=window.profilActif();
  const enf=document.body.classList.contains("enfants");
  const vieux=document.querySelector(".profils");if(vieux&&c.contains(vieux)){vieux.style.display="none";document.body.appendChild(vieux)}   /* anciens boutons Parent / Enfants : gardés (scripts existants), cachés */
  c.innerHTML=`<div class="d-liste" id="pf-liste">${liste().map(p=>`<button type="button" class="pf-ligne" data-pf="${esc(p.id)}" aria-current="${p.id===P.id}">${pastille(p,"pf-m")}<span class="pf-lib">${esc(p.nom)}<small>${p.enfant?"Profil enfant : dessins animés et films familiaux":"Tout le catalogue"}</small></span><span class="pf-ok" style="visibility:${p.id===P.id?"visible":"hidden"}">${ic("check")}</span></button>`).join("")}</div>
    ${enf?"":`<div class="d-liste"><button type="button" class="pf-ligne" data-pf-tv>${ic("tv")}<span class="pf-lib">La TV est utilisée par<small id="pf-tv-nom">…</small></span><span class="pf-chev">${ic("chevron-right")}</span></button>
    <button type="button" class="pf-ligne" data-pf-gerer>${ic("sliders-horizontal")}<span class="pf-lib">Gérer les profils<small>Créer, renommer, couleur, profil enfant</small></span><span class="pf-chev">${ic("chevron-right")}</span></button></div>`}
    <p class="sous">Chaque profil a ses notes, sa liste, ses suggestions, ses vus et son Bilan. La médiathèque est commune. Aucun code : on change d'un toucher.</p>`;
  c.onclick=e=>{const b=e.target.closest("[data-pf]");if(b){if(b.dataset.pf===window.profilActif().id&&window.QUI){f.close();return}f.close();choisir(b.dataset.pf);return}
    if(e.target.closest("[data-pf-gerer]")){f.close();setTimeout(gerer,60);return}
    if(e.target.closest("[data-pf-tv]")){f.close();setTimeout(choisirTv,60)}};
  if(!enf)fetch("/w/tv/profil",{credentials:"same-origin",cache:"no-store"}).then(r=>r.json()).then(d=>{const n=document.getElementById("pf-tv-nom");if(n)n.textContent=(d.nom||"Parent")+(d.par_defaut||d.retour_auto?" (par défaut)":"")}).catch(()=>{const n=document.getElementById("pf-tv-nom");if(n)n.textContent="indisponible pour l'instant"});
  return f;
}

/* ---------- La TV est utilisée par… ---------- */
async function choisirTv(){
  if(!window.designFeuille)return;const f=window.designFeuille("pf-tv","La TV est utilisée par");const c=f.querySelector(".d-feuille-c");
  c.innerHTML=`<p class="vide">Chargement…</p>`;if(!f.open)f.showModal();
  let d;try{d=await (await fetch("/w/tv/profil",{credentials:"same-origin",cache:"no-store"})).json()}catch(e){c.innerHTML=`<p class="vide">Indisponible pour l'instant.</p>`;return}
  const L=(d.profils&&d.profils.length?d.profils:liste());
  c.innerHTML=`<div class="d-liste">${L.map(p=>`<button type="button" class="pf-ligne" data-tv="${esc(p.id)}" aria-current="${p.id===d.profil}">${pastille(p,"pf-m")}<span class="pf-lib">${esc(p.nom)}</span><span class="pf-ok" style="visibility:${p.id===d.profil?"visible":"hidden"}">${ic("check")}</span></button>`).join("")}</div>
    <p class="pf-note2">Ce qui est regardé sur la TV compte pour ce profil (vus, reprises, Bilan). Sans activité pendant ${String(d.retour_h||6).replace(".",",")} h, la TV revient à Parent. « Reprendre sur la TV » depuis ce téléphone passe la TV sur ton profil.</p>`;
  c.onclick=async e=>{const b=e.target.closest("[data-tv]");if(!b)return;const r=await poster("/w/tv/profil",{profil:b.dataset.tv,par:"pwa"});
    if(r.ok){f.close();msg("La TV est maintenant utilisée par "+(r.nom||b.dataset.tv)+".")}else msg(r.message||"Échec")};
}
window.profilsTv=choisirTv;

/* ---------- Réglages › Profils ---------- */
async function gerer(){
  if(!window.designFeuille)return;poserCss();
  const f=window.designFeuille("pf-gerer","Profils");const c=f.querySelector(".d-feuille-c");
  const rendre=()=>{c.innerHTML=`<div class="d-liste">${liste().map(p=>`<button type="button" class="pf-ligne" data-ed="${esc(p.id)}">${pastille(p,"pf-m")}<span class="pf-lib">${esc(p.nom)}<small>${p.enfant?"Profil enfant":"Adulte"}${p.id==="parent"?" · profil principal":""}</small></span><span class="pf-chev">${ic("chevron-right")}</span></button>`).join("")}
      ${liste().length<8?`<button type="button" class="pf-ligne" data-ed="">${ic("plus")}<span class="pf-lib">Ajouter un profil</span></button>`:""}</div>
    <p class="pf-note2">Supprimer un profil range ses données à part (rien n'est effacé). Parent ne peut pas être supprimé.</p>`};
  rendre();if(!f.open)f.showModal();
  await lireRegistre();rendre();
  c.onclick=e=>{const b=e.target.closest("[data-ed]");if(!b)return;f.close();setTimeout(()=>editer(b.dataset.ed),60)};
}
window.profilsGerer=gerer;
function editer(id){
  const p=id?trouve(id):null;const C=(REG&&REG.couleurs)||{laiton:"#D4A54A",bleu:"#2B4A7A",prune:"#6E4A6B",sauge:"#4F7A5A",cuivre:"#9A5B3C",ardoise:"#4A5A6E"};
  const NOMS_C={laiton:"Laiton",bleu:"Bleu nuit",prune:"Prune",sauge:"Sauge",cuivre:"Cuivre",ardoise:"Ardoise"};
  const f=window.designFeuille("pf-edit",p?"Modifier « "+p.nom+" »":"Nouveau profil");const c=f.querySelector(".d-feuille-c");
  let coul=p?p.couleur:"ardoise";
  const fixe=p&&(p.id==="parent"||p.id==="enfants");
  c.innerHTML=`<form class="pf-form" novalidate><label for="pf-nom">Nom</label><input id="pf-nom" type="text" maxlength="20" autocomplete="off" value="${esc(p?p.nom:"")}" required>
    <label id="pf-c-l">Couleur</label><div class="pf-coul" role="radiogroup" aria-labelledby="pf-c-l">${Object.entries(C).map(([k,v])=>`<button type="button" role="radio" data-c="${k}" aria-checked="${k===coul}" aria-label="${NOMS_C[k]||k}" style="background:${v}"></button>`).join("")}</div>
    <label class="pf-case"><input type="checkbox" id="pf-enf" ${p&&p.enfant?"checked":""} ${fixe?"disabled":""}> Profil enfant (dessins animés et films familiaux, rien à supprimer ni à régler)</label>
    <div class="pf-bts"><button type="submit" class="pf-ok-bt">${p?"Enregistrer":"Créer le profil"}</button>${p&&p.supprimable!==false&&p.id!=="parent"?`<button type="button" class="pf-suppr">Supprimer le profil</button>`:""}</div></form>`;
  c.querySelector(".pf-coul").onclick=e=>{const b=e.target.closest("[data-c]");if(!b)return;coul=b.dataset.c;c.querySelectorAll("[data-c]").forEach(x=>x.setAttribute("aria-checked",String(x===b)))};
  c.querySelector("form").onsubmit=async e=>{e.preventDefault();const nom=c.querySelector("#pf-nom").value.trim();if(!nom){msg("Donne un nom au profil.");return}
    const corps=p?{action:"modifier",id:p.id,nom,couleur:coul}:{action:"creer",nom,couleur:coul,enfant:c.querySelector("#pf-enf").checked};
    if(p&&!fixe)corps.enfant=c.querySelector("#pf-enf").checked;
    const r=await poster("/w/profils",corps);msg(r.message||(r.ok?"Fait.":"Échec"));
    if(r.ok){await lireRegistre();f.close();majAvatar();if(p&&p.id===window.QUI&&corps.enfant!==undefined&&corps.enfant!==p.enfant){choisir(p.id);return}setTimeout(gerer,60)}};
  const s=c.querySelector(".pf-suppr");
  if(s)s.onclick=async()=>{const ok=window.confirmerFeuille?await window.confirmerFeuille("Supprimer « "+p.nom+" » ?","Ses notes, sa liste, ses vus et son Bilan sont rangés à part : rien n'est effacé. Le profil disparaît de « Qui regarde ? ».","Supprimer",true):false;
    if(!ok)return;const r=await poster("/w/profils",{action:"supprimer",id:p.id});msg(r.message||"");
    if(r.ok){await lireRegistre();f.close();if(window.QUI===p.id){LS.set("qui","");window.QUI=null;choisir("parent");return}setTimeout(gerer,60)}};
  if(!f.open)f.showModal();setTimeout(()=>{const i=c.querySelector("#pf-nom");if(i&&!p)i.focus()},40);
}

/* ---------- branchement après le chargement de la page (design.js chargé en dernier) ---------- */
document.addEventListener("DOMContentLoaded",()=>{
  poserCss();majAvatar();
  const av=document.getElementById("d-avatar");
  if(av)av.addEventListener("click",e=>{const f=feuilleProfil();if(!f)return;e.stopImmediatePropagation();if(!f.open)f.showModal()},true);   /* remplace la feuille à deux profils */
  if(!window.QUI)ouvrirQui();
  lireRegistre().then(()=>{majAvatar();const o=document.getElementById("qui-regarde");if(o&&!o.hidden&&!window.QUI)ouvrirQui()});
});
})();
