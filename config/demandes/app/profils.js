/* profils.js (pwa-suite-20261224) : profils du foyer : titulaire, second adulte, Enfants… (serveur : foyer.py ; contrat : plan/PROFILS-20261224.md).
   Chargé AVANT le script principal de page.html :
   1. profil choisi sur cet appareil (localStorage « qui ») ; le filtre de catalogue de la page (« profil » : parent / enfants) en découle ;
   2. chaque requête de la page vers /w/* et /a/* porte l'en-tête X-Profil (notes, Ma liste, Pour toi, vus, Bilan… du profil) ;
   3. après chargement : écran « Qui regarde ? » tant qu'aucun profil n'est choisi sur l'appareil, feuille de profil (avatar de l'en-tête),
      Réglages › Profils (créer, renommer, couleur, profil enfant, supprimer = archiver), « La TV est utilisée par » ;
   4. (vague 3, lot 13) profil d'OUVERTURE de cet appareil (localStorage « qui-ouverture ») : vide = le dernier profil utilisé (comme avant),
      « demander » = « Qui regarde ? » à chaque ouverture, sinon l'identifiant d'un profil (tablette des enfants : Enfants). Une ouverture = un
      lancement de la page (sessionStorage vide) ; le rechargement qui suit un changement de profil n'en est pas une. Ni le cookie signé ni le
      serveur ne changent : on passe par le même chemin qu'un toucher sur un profil. Revenir à un autre profil reste un seul toucher.
   Aucun mot de passe ni code (décision de jmorin : réseau de la maison sans mot de passe). */
(()=>{"use strict";
const LS={get(k){try{return localStorage.getItem(k)}catch(e){return null}},set(k,v){try{localStorage.setItem(k,v)}catch(e){}}};
const DEF=[{id:"parent",nom:"Parent",teinte:"#D4A54A",couleur:"laiton",enfant:false,supprimable:false},
  {id:"enfants",nom:"Enfants",teinte:"#2B4A7A",couleur:"bleu",enfant:true,supprimable:true}];
let REG=null;try{REG=JSON.parse(LS.get("profils-reg")||"null")}catch(e){}
const liste=()=>(REG&&Array.isArray(REG.profils)&&REG.profils.length?REG.profils:DEF);
const trouve=id=>liste().find(p=>p.id===id);
let QUI=LS.get("qui");
if(QUI&&!/^[a-z][a-z0-9-]{1,23}$/.test(QUI))QUI=null;
/* lot 13 : décision d'ouverture, fonction pure (essai : scripts/tests/pwa-enfants-20261226-tests.py) ;
   -> rien | demander | poser (profil posé avant le premier affichage) | recharger (quitter Enfants : le cookie doit d'abord être retiré) */
function decideOuverture(pref,qui,deja,trouveF){
  if(deja||!pref)return {action:"rien"};
  if(pref==="demander")return {action:"demander"};
  const p=/^[a-z][a-z0-9-]{1,23}$/.test(pref)?trouveF(pref):null;
  if(!p||p.id===qui)return {action:"rien"};
  const q=qui?trouveF(qui):null;
  if(q&&q.enfant&&!p.enfant)return {action:"recharger",id:p.id};
  return {action:"poser",id:p.id,enfant:!!p.enfant};
}
const SS={get(k){try{return sessionStorage.getItem(k)}catch(e){return "1"}},set(k,v){try{sessionStorage.setItem(k,v)}catch(e){}}};   /* sans sessionStorage : comme avant */
const OUV=decideOuverture(LS.get("qui-ouverture")||"",QUI,!!SS.get("qui-session"),trouve);
SS.set("qui-session","1");
if(OUV.action==="poser"){QUI=OUV.id;LS.set("qui",QUI)}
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
/* 02/01/2027 : photo du profil (photos_profil.py) posée PAR-DESSUS l'initiale : absente ou illisible, l'initiale reste */
const photoDe=p=>p&&/^[0-9a-f]{10}$/.test(p.photo||"")?`<img class="pf-ph" src="/w/profils/photo?id=${encodeURIComponent(p.id)}&amp;v=${p.photo}" alt="" decoding="async">`:"";
document.addEventListener("error",e=>{const t=e.target;if(t&&t.classList&&t.classList.contains("pf-ph"))t.remove()},true);
const pastille=(p,cl)=>`<span class="pf-av${cl?" "+cl:""}" style="background:${esc(p.teinte||"#4A5A6E")};color:${clair(p.teinte)?"#15100A":"#FFFFFF"}" aria-hidden="true">${esc((p.nom||"?").trim().charAt(0).toUpperCase())}${photoDe(p)}</span>`;
const ic=(n)=>window.ic?window.ic(n):"";
const ENT={"Content-Type":"application/json","X-Requested-With":"demandes"};
async function lireRegistre(){try{const r=await fetch("/w/profils",{credentials:"same-origin",cache:"no-store"});if(!r.ok)throw 0;REG=await r.json();LS.set("profils-reg",JSON.stringify({profils:REG.profils,couleurs:REG.couleurs}));return REG}catch(e){return REG}}
async function poster(u,c){try{const r=await fetch(u,{method:"POST",credentials:"same-origin",headers:ENT,body:JSON.stringify(c)});const d=await r.json().catch(()=>({}));return Object.assign({ok:r.ok},d)}catch(e){return {ok:false,message:"Service injoignable"}}}
const msg=t=>{const m=document.getElementById("msg");if(m&&window.msg){window.msg(t)}else if(m){m.textContent=t}};
if(OUV.action==="poser"&&OUV.enfant)poster("/w/profil",{profil:OUV.id});   /* lot 13 : filtre Enfants posé tout de suite (la page le vérifie aussi) */

/* changer de profil : le filtre (cookie Enfants) suit, puis la page se recharge sur les données du profil */
async function choisir(id,code){
  const p=trouve(id);if(!p)return;
  const avant=window.QUI,avantProfil=LS.get("profil");
  LS.set("qui",id);LS.set("profil",p.enfant?"enfants":"parent");window.QUI=id;
  const d=await poster("/w/profil",code?{profil:id,code:code}:{profil:id});
  if(d&&d.code_requis){   /* lot code-profil-20270102 : profil adulte protégé par un code (option désactivée = jamais) ; rien n'est changé tant que le code n'est pas bon */
    LS.set("qui",avant||"");LS.set("profil",avantProfil||"");window.QUI=avant;
    if(code){msg(d.message||"Code refusé.");return}
    const saisi=await saisirCodes("Code du profil","« "+p.nom+" » est protégé par un code.",[{id:"code",label:"Code",requis:true}],"Ouvrir");
    if(saisi&&saisi.code)choisir(id,saisi.code);
    return;
  }
  if(d&&d.ok===false&&d.message)msg(d.message);
  if(avant===null&&id==="parent"&&!document.body.classList.contains("enfants")){fermerQui();majAvatar();return}   /* première ouverture : les données chargées sont déjà celles de Parent */
  location.reload();
}

/* ---------- styles (jetons de la direction de design : --s1, --s2, --t1, --laiton…) ---------- */
const CSS=`
html body.pf-second #menu-plus :is([data-mv="sante"],[data-mv="nuit"],[data-mv="disques"]){display:none!important}
.pf-av{display:inline-flex;align-items:center;justify-content:center;border-radius:50%;font-weight:700;flex:none;width:32px;height:32px;font-size:16px;line-height:1}
.pf-av,#d-avatar .d-ini.pf-ini{position:relative;overflow:hidden}.pf-ph{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;border-radius:50%}
.pf-photo{display:flex;align-items:center;gap:16px;margin:0 0 4px}.pf-photo button{min-height:44px;padding:0 18px;border-radius:999px;border:1px solid var(--s3);background:var(--s2);color:var(--t1);font:inherit;font-size:16px;cursor:pointer}
.pf-av.pf-l{width:84px;height:84px;font-size:40px;border-radius:50%}   /* revue design (24) : rond partout */
.pf-av.pf-m{width:40px;height:40px;font-size:20px}
#qui-regarde{position:fixed;inset:0;z-index:2147483000;background:radial-gradient(120% 80% at 50% 0%,#1a1712 0%,#000 60%);color:#F2EEE6;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:24px;overflow:auto}
#qui-regarde h2{color:#F2EEE6;font-size:clamp(24px,5vw,34px);font-weight:600;margin:0 0 28px;letter-spacing:-.01em}
#qui-regarde .pf-grille{display:flex;flex-wrap:wrap;gap:22px 12px;justify-content:center;max-width:640px;list-style:none;margin:0;padding:0}
#qui-regarde .pf-choix{background:none;border:0;color:inherit;display:flex;flex-direction:column;align-items:center;gap:10px;padding:6px;border-radius:26px;min-width:96px;min-height:44px;cursor:pointer;font:inherit}
#qui-regarde .pf-choix:hover .pf-av,#qui-regarde .pf-choix:focus-visible .pf-av{outline:3px solid #F2EEE6;outline-offset:3px}
#qui-regarde .pf-choix:focus-visible{outline:none}
#qui-regarde .pf-nom{font-size:16px;color:#F2EEE6}
#qui-regarde .pf-choix:hover .pf-nom,#qui-regarde .pf-choix:focus-visible .pf-nom{color:#FFFFFF}
#qui-regarde .pf-gerer{margin-top:34px;background:none;border:1px solid #3a3a40;color:#B3ADA2;border-radius:999px;padding:0 20px;min-height:44px;font:inherit;font-size:16px;cursor:pointer}
#qui-regarde .pf-note{margin:14px 0 0;color:#B3ADA2;font-size:14px;text-align:center;max-width:420px}
#d-avatar .d-ini.pf-ini{width:32px;height:32px;border-radius:50%;display:inline-flex;align-items:center;justify-content:center;font-weight:700}
.pf-ligne{display:flex;align-items:center;gap:14px;width:100%;min-height:60px;padding:8px 16px;background:transparent;border:0;color:var(--t1);text-align:left;font:inherit;cursor:pointer}
.pf-ligne+.pf-ligne{box-shadow:inset 0 1px 0 var(--s3)}
.pf-ligne .pf-lib{flex:1;min-width:0;display:flex;flex-direction:column;font-size:16px}
.pf-ligne .pf-lib small{color:var(--t2);font-size:14px;margin-top:2px}
.pf-ligne .pf-ok svg{width:22px;height:22px;color:var(--laiton)}
.pf-ligne .pf-chev svg{width:18px;height:18px;color:var(--t3)}
.pf-ligne:focus-visible{outline:2px solid var(--laiton);outline-offset:-2px}
.pf-form label{display:block;font-size:14px;color:var(--t2);margin:12px 0 6px}
.pf-form input[type=text]{width:100%;box-sizing:border-box;min-height:44px;border-radius:12px;border:1px solid var(--s3);background:var(--s2);color:var(--t1);padding:0 12px;font:inherit;font-size:16px}
.pf-coul{display:flex;flex-wrap:wrap;gap:10px}
.pf-coul button{width:44px;height:44px;border-radius:50%;border:2px solid transparent;cursor:pointer;padding:0}
.pf-coul button[aria-checked=true]{border-color:var(--t1);box-shadow:0 0 0 2px var(--s1) inset}
.pf-case{display:flex;align-items:center;gap:12px;min-height:44px;margin-top:10px;color:var(--t1);font-size:16px}
.pf-case input{width:22px;height:22px;accent-color:var(--laiton)}
/* vague 3, lot 11 : « Profil enfant » en interrupteur (avant : case de 22 px) ; toute la ligne (44 px au moins) se touche */
.pf-case.pf-int{justify-content:space-between;cursor:pointer}.pf-case.pf-int>span{flex:1;min-width:0}.pf-case.pf-int small{display:block;color:var(--t2);font-size:14px}
.pf-case.pf-int input{-webkit-appearance:none;appearance:none;flex:none;width:51px;height:31px;margin:0;border-radius:16px;cursor:pointer;border:1px solid var(--line);
  background:radial-gradient(circle at 15px 50%,#fff 0 12px,transparent 12.5px),var(--s3)}
.pf-case.pf-int input:checked{background:radial-gradient(circle at 35px 50%,#fff 0 12px,transparent 12.5px),var(--laiton);border-color:var(--laiton)}
.pf-case.pf-int input:disabled{opacity:.5;cursor:default}
.pf-case.pf-int input:focus-visible{outline:2px solid var(--laiton);outline-offset:2px}
.pf-bts{display:flex;flex-direction:column;gap:10px;margin-top:20px}
.pf-bts button{min-height:48px;border-radius:12px;border:0;font:inherit;font-weight:600;font-size:16px;cursor:pointer}
.pf-bts .pf-ok-bt{background:var(--laiton);color:var(--sur-laiton,#15100A)}
.pf-bts .pf-suppr{background:var(--s2);color:var(--danger,#E5484D)}
.pf-note2{font-size:14px;color:var(--t2);margin:8px 0 0}
/* vague 3, lot 13 : profil Enfants, rien de technique ni de gestion du disque (parcours vérifié le 26/12 : accueil, fiche film, fiche série,
   Bientôt, Ma liste). Uniquement du CSS : aucun bloc de la fiche n'est réécrit (leçon du 25/12). « Choisir la version » est déjà masqué
   pour Enfants par design.js ; rien ici ne le concerne. */
html body.enfants :is(#nt-statut,#vi-une,#vi-bloc,#f-options .d-fichier,#f-corps .rg-entree,#f-options .bloc.eps>p.n.detail,#f-options .ep .tt>.ok,
  #f-options .ep .st-alerte,#se-bloc .se-l2,#se-bloc .se-leg,#se-bloc .se-bande,#se-bloc .se-ft){display:none!important}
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
  o.onclick=e=>{const b=e.target.closest("[data-pf]");if(b){if(window.QUI&&b.dataset.pf===window.QUI&&trouve(window.QUI)){fermerQui();return}choisir(b.dataset.pf);return}if(e.target.closest("[data-pf-gerer]")){fermerQui();gerer()}};
  o.onkeydown=e=>{if(e.key==="Escape"&&window.QUI){fermerQui()}
    if(e.key==="Tab"){const f=[...o.querySelectorAll("button")];if(!f.length)return;const i=f.indexOf(document.activeElement);
      if(e.shiftKey&&i<=0){e.preventDefault();f[f.length-1].focus()}else if(!e.shiftKey&&i===f.length-1){e.preventDefault();f[0].focus()}}};
  setTimeout(()=>{const b=o.querySelector(`[data-pf="${window.QUI||"parent"}"]`)||o.querySelector("[data-pf]");if(b&&window.navClavier)b.focus();else{o.tabIndex=-1;o.focus({preventScroll:true})}},30);   /* revue design (24) : pas d'anneau au premier affichage tactile */
}
function fermerQui(){const o=document.getElementById("qui-regarde");if(o){o.hidden=true;o.innerHTML=""}document.documentElement.style.overflow="";if(precedent&&precedent.focus)try{precedent.focus()}catch(e){}}
window.quiRegarde=ouvrirQui;

/* ---------- avatar de l'en-tête et feuille « Profil » ---------- */
function majAvatar(){
  {const q=trouve(window.QUI||"parent");document.body.classList.toggle("pf-second",!!(q&&!q.enfant&&q.id!=="parent"))}   /* vague 3, lot 13 (constat 4) : adulte non titulaire */
  const b=document.getElementById("d-avatar");if(!b)return;const p=window.profilActif();
  const i=b.querySelector(".d-ini");if(i){i.innerHTML=esc((p.nom||"?").charAt(0).toUpperCase())+photoDe(p);i.classList.add("pf-ini");i.style.background=p.teinte||"";i.style.color=clair(p.teinte)?"#15100A":"#FFFFFF"}
  b.setAttribute("aria-label","Profil : "+p.nom+". Changer de profil"+(p.enfant?"":", réglages"));b.title="Profil : "+p.nom;
}
window.profilsMaj=majAvatar;
/* decisions-20261226 (jmorin) : le profil Enfants n'a pas « Plus » (3 entrées) ; « Qui regarde ? » lui donne Apparence (clair, sombre,
   automatique : même réglage que Réglages › Apparence, gardé sur l'appareil) et l'Aide. Rien d'autre pour Enfants. */
function pfEnfantsReglages(){
  const v=window.designTheme?window.designTheme.actuel():"sombre";
  const T=[["auto","Automatique","sun-moon"],["clair","Clair","sun"],["sombre","Sombre","moon"]];
  return `<h3 class="d-groupe-t" id="pf-app-t">Apparence</h3><div class="d-seg" role="radiogroup" aria-labelledby="pf-app-t">${T.map(([x,l,i])=>`<button type="button" role="radio" data-pf-theme="${x}" aria-checked="${x===v}">${ic(i)}${l}</button>`).join("")}</div>
    <div class="d-liste"><button type="button" class="pf-ligne" data-pf-aide>${ic("circle-help")}<span class="pf-lib">Aide<small>Comment faire…</small></span><span class="pf-chev">${ic("chevron-right")}</span></button></div>`;
}
function feuilleProfil(){
  if(!window.designFeuille)return null;
  const f=window.designFeuille("d-profil","Qui regarde ?");const c=f.querySelector(".d-feuille-c");const P=window.profilActif();
  const enf=document.body.classList.contains("enfants");
  const vieux=document.querySelector(".profils");if(vieux&&c.contains(vieux)){vieux.style.display="none";document.body.appendChild(vieux)}   /* anciens boutons Parent / Enfants : gardés (scripts existants), cachés */
  c.innerHTML=`<div class="d-liste" id="pf-liste">${liste().map(p=>`<button type="button" class="pf-ligne" data-pf="${esc(p.id)}" aria-current="${p.id===P.id}">${pastille(p,"pf-m")}<span class="pf-lib">${esc(p.nom)}<small>${p.enfant?"Profil enfant : dessins animés et films familiaux":"Tout le catalogue"}</small></span><span class="pf-ok" style="visibility:${p.id===P.id?"visible":"hidden"}">${ic("check")}</span></button>`).join("")}</div>
    ${enf?pfEnfantsReglages():""}${enf?"":`<div class="d-liste"><button type="button" class="pf-ligne" data-pf-tv>${ic("tv")}<span class="pf-lib">La TV est utilisée par<small id="pf-tv-nom">…</small></span><span class="pf-chev">${ic("chevron-right")}</span></button>
    <button type="button" class="pf-ligne" data-pf-gerer>${ic("sliders-horizontal")}<span class="pf-lib">Gérer les profils<small>Photo, nom, couleur, profil enfant</small></span><span class="pf-chev">${ic("chevron-right")}</span></button>${window.heuresEnfantsLigne?window.heuresEnfantsLigne():""}</div>
    <div class="d-liste"><button type="button" class="pf-ligne" data-pf-reglages>${ic("settings")}<span class="pf-lib">Réglages<small>Apparence, style, taille du texte, À la une</small></span><span class="pf-chev">${ic("chevron-right")}</span></button></div>`}
    <p class="sous">Chaque profil a ses notes, sa liste, ses suggestions, ses vus et son Bilan. La médiathèque est commune. Aucun code : on change d'un toucher.</p>`;
  c.onclick=e=>{const b=e.target.closest("[data-pf]");if(b){if(b.dataset.pf===window.profilActif().id&&window.QUI){f.close();return}f.close();choisir(b.dataset.pf);return}
    const th=e.target.closest("[data-pf-theme]");if(th){if(window.designTheme)window.designTheme.choisir(th.dataset.pfTheme);c.querySelectorAll("[data-pf-theme]").forEach(x=>x.setAttribute("aria-checked",String(x===th)));return}   /* decisions-20261226 */
    if(e.target.closest("[data-pf-aide]")){f.close();setTimeout(()=>{const a=document.getElementById("b-aide");if(a)a.click()},60);return}
    if(e.target.closest("[data-pf-gerer]")){f.close();setTimeout(gerer,60);return}
    if(e.target.closest("[data-pf-reglages]")){f.close();setTimeout(()=>{if(window.designReglages)window.designReglages()},60);return}   /* idées d'ergonomie (29/12), I3 : Réglages depuis l'avatar (avant : Plus, défiler, Réglages) ; pas pour le profil Enfants, qui a déjà Apparence et Aide ici */
    if(e.target.closest("[data-pf-he]")&&window.heuresEnfantsOuvrir){f.close();setTimeout(window.heuresEnfantsOuvrir,60);return}   /* idée C (26/12) : heures des enfants (heures_enfants.js) */
    if(e.target.closest("[data-pf-tv]")){f.close();setTimeout(choisirTv,60)}};
  if(!enf)fetch("/w/tv/profil",{credentials:"same-origin",cache:"no-store"}).then(r=>r.json()).then(d=>{const n=document.getElementById("pf-tv-nom");if(n)n.textContent=(d.nom||"Parent")+(d.par_defaut||d.retour_auto?" (par défaut)":"")}).catch(()=>{const n=document.getElementById("pf-tv-nom");if(n)n.textContent="indisponible pour l'instant"});
  return f;
}

/* ---------- La TV est utilisée par… ---------- */
async function choisirTv(){
  if(!window.designFeuille)return;const f=window.designFeuille("pf-tv","La TV est utilisée par");const c=f.querySelector(".d-feuille-c");
  c.innerHTML=`<p class="vide">Chargement…</p>`;if(!f.open)f.showModal();
  let d;try{d=await (await fetch("/w/tv/profil",{credentials:"same-origin",cache:"no-store"})).json()}catch(e){c.innerHTML=`<p class="vide">Indisponible pour l'instant.</p>`;return}
  const L=(d.profils&&d.profils.length?d.profils:liste()).map(p=>Object.assign({photo:(trouve(p.id)||{}).photo},p));
  c.innerHTML=`<div class="d-liste">${L.map(p=>`<button type="button" class="pf-ligne" data-tv="${esc(p.id)}" aria-current="${p.id===d.profil}">${pastille(p,"pf-m")}<span class="pf-lib">${esc(p.nom)}</span><span class="pf-ok" style="visibility:${p.id===d.profil?"visible":"hidden"}">${ic("check")}</span></button>`).join("")}</div>
    <p class="pf-note2">Ce qui est regardé sur la TV compte pour ce profil (vus, reprises, Bilan). Sans activité pendant ${String(d.retour_h||6).replace(".",",")} h, la TV revient à Parent. « Reprendre sur la TV » depuis ce téléphone passe la TV sur ton profil.</p>`;
  c.onclick=async e=>{const b=e.target.closest("[data-tv]");if(!b)return;const r=await poster("/w/tv/profil",{profil:b.dataset.tv,par:"pwa"});
    if(r.ok){f.close();msg("La TV est maintenant utilisée par "+(r.nom||b.dataset.tv)+".")}else msg(r.message||"Échec")};
}
window.profilsTv=choisirTv;

/* ---------- lot code-profil-20270102 : saisie de code (feuille de la page, masquée, 4 à 8 chiffres) ---------- */
/* champs : [{id,label,requis}] ; secondaire : {libelle, ids} = second bouton qui ne valide que ces champs (ex. « Retirer le code »).
   -> Promise<{id: valeur, sec?: true} | null> ; rien n'est envoyé ici. */
function saisirCodes(titre,texte,champs,bouton,secondaire){
  return new Promise(res=>{
    if(!window.designFeuille){res(null);return}
    poserCss();
    const f=window.designFeuille("pf-saisie",titre);const c=f.querySelector(".d-feuille-c");let fini=false;
    c.innerHTML=`<form class="pf-form" novalidate>${texte?`<p class="pf-note2">${esc(texte)}</p>`:""}${champs.map(x=>`<label for="pfs-${esc(x.id)}">${esc(x.label)}</label><input id="pfs-${esc(x.id)}" type="password" inputmode="numeric" autocomplete="off" maxlength="8" data-pfs="${esc(x.id)}">`).join("")}
      <div class="pf-bts"><button type="submit" class="pf-ok-bt">${esc(bouton||"Valider")}</button>${secondaire?`<button type="button" class="pf-suppr" data-pfs-sec>${esc(secondaire.libelle)}</button>`:""}<button type="button" class="pf-annuler" data-pfs-non>Annuler</button></div></form>`;
    const fin=v=>{if(fini)return;fini=true;if(f.open)f.close();res(v)};
    f.addEventListener("close",()=>{if(!fini){fini=true;res(null)}},{once:true});
    const lire=(ids)=>{const v={};let bon=true;for(const x of champs){const s=String(c.querySelector("#pfs-"+x.id).value||"").trim();v[x.id]=s;const doit=ids?ids.includes(x.id):(x.requis||s!=="");if(doit&&!/^[0-9]{4,8}$/.test(s))bon=false}return bon?v:null};
    c.querySelector("form").onsubmit=e=>{e.preventDefault();const v=lire(null);if(!v){msg("Le code fait de 4 à 8 chiffres.");return}fin(v)};
    if(secondaire)c.querySelector("[data-pfs-sec]").onclick=()=>{const v=lire(secondaire.ids);if(!v){msg("Le code fait de 4 à 8 chiffres.");return}fin(Object.assign({sec:true},v))};
    c.querySelector("[data-pfs-non]").onclick=()=>fin(null);
    if(!f.open)f.showModal();
    setTimeout(()=>{const i=c.querySelector("[data-pfs]");if(i)i.focus()},40);
  });
}
/* état des codes (GET /w/profil/code : option, identifiants des profils qui ont un code ; jamais de code) */
let CODES=null;
async function lireCodes(){try{const r=await fetch("/w/profil/code",{credentials:"same-origin",cache:"no-store"});if(!r.ok)throw 0;CODES=await r.json()}catch(e){CODES=null}return CODES}
function blocCodes(){
  if(document.body.classList.contains("enfants"))return "";   /* réglage réservé aux profils adultes */
  const on=!!(CODES&&CODES.option),avec=(CODES&&CODES.avec)||[];
  const sw=`<label class="pf-case pf-int"><span>Code par profil<small>${on?"activé : un profil adulte peut avoir un code":"désactivé"}</small></span><input type="checkbox" role="switch" data-cd-sw ${on?"checked":""} aria-label="Code par profil"></label>`;
  if(!on)return `<h3 class="d-groupe-t" id="pf-cd-t">Code des profils</h3><div class="d-liste">${sw}</div>`;
  return `<h3 class="d-groupe-t" id="pf-cd-t">Code des profils</h3><div class="d-liste">${sw}${liste().filter(p=>!p.enfant).map(p=>`<button type="button" class="pf-ligne" data-cd="${esc(p.id)}">${pastille(p,"pf-m")}<span class="pf-lib">${esc(p.nom)}<small>${avec.includes(p.id)?"Code défini":"Pas de code"}</small></span><span class="pf-chev">${ic("chevron-right")}</span></button>`).join("")}</div>
    <p class="pf-note2">Un profil avec code ne s'ouvre qu'avec ce code. Le profil Enfants n'en a jamais.</p>`;
}
async function basculerCodes(voulu){
  if(voulu){const r=await poster("/w/profil/code",{action:"activer"});msg(r.message||(r.ok?"":"Échec"))}
  else{const corps={action:"desactiver"};
    if((CODES&&CODES.avec||[]).length){const s=await saisirCodes("Désactiver les codes","Le code actuel d'un profil est demandé pour fermer cette option.",[{id:"actuel",label:"Code actuel",requis:true}],"Désactiver");
      if(!s){gerer();return}corps.code_actuel=s.actuel}
    const r=await poster("/w/profil/code",corps);msg(r.message||(r.ok?"":"Échec"))}
  await lireCodes();gerer();
}
async function editerCode(pid){
  const p=trouve(pid);if(!p)return;
  if(!((CODES&&CODES.avec)||[]).includes(pid)){
    const s=await saisirCodes("Code de « "+p.nom+" »","Ce code sera demandé pour ouvrir ce profil.",[{id:"nouveau",label:"Nouveau code (4 à 8 chiffres)",requis:true}],"Définir le code");
    if(s){const r=await poster("/w/profil/code",{action:"definir",profil:pid,code:s.nouveau});msg(r.message||"Échec")}
  }else{
    const s=await saisirCodes("Code de « "+p.nom+" »","Le code actuel est demandé pour le changer ou le retirer.",
      [{id:"actuel",label:"Code actuel",requis:true},{id:"nouveau",label:"Nouveau code (vide = inchangé)",requis:false}],"Changer le code",{libelle:"Retirer le code",ids:["actuel"]});
    if(s&&s.sec){const r=await poster("/w/profil/code",{action:"effacer",profil:pid,code_actuel:s.actuel});msg(r.message||"Échec")}
    else if(s&&s.nouveau){const r=await poster("/w/profil/code",{action:"definir",profil:pid,code:s.nouveau,code_actuel:s.actuel});msg(r.message||"Échec")}
    else if(s)msg("Rien à changer.")
  }
  await lireCodes();gerer();
}
window.profilsChoisir=choisir;
window.profilsSaisirCodes=saisirCodes;

/* ---------- Réglages › Profils ---------- */
async function gerer(){
  if(!window.designFeuille)return;poserCss();
  const f=window.designFeuille("pf-gerer","Profils");const c=f.querySelector(".d-feuille-c");
  const rendre=()=>{c.innerHTML=`<div class="d-liste">${liste().map(p=>`<button type="button" class="pf-ligne" data-ed="${esc(p.id)}">${pastille(p,"pf-m")}<span class="pf-lib">${esc(p.nom)}<small>${p.enfant?"Profil enfant":"Adulte"}${p.id==="parent"?" · profil principal":""}</small></span><span class="pf-chev">${ic("chevron-right")}</span></button>`).join("")}
      ${liste().length<8?`<button type="button" class="pf-ligne" data-ed="">${ic("plus")}<span class="pf-lib">Ajouter un profil</span></button>`:""}</div>
    ${blocCodes()}
    <div class="d-liste"><button type="button" class="pf-ligne" data-ouv>${ic("smartphone")}<span class="pf-lib">À l'ouverture de cet appareil<small id="pf-ouv-lib">${esc(libOuverture())}</small></span><span class="pf-chev">${ic("chevron-right")}</span></button></div>
    <p class="pf-note2">Supprimer un profil range ses données à part (rien n'est effacé). Parent ne peut pas être supprimé.</p>`};
  rendre();if(!f.open)f.showModal();
  await lireRegistre();await lireCodes();rendre();
  c.onchange=e=>{const t=e.target;if(t&&t.closest&&t.closest("[data-cd-sw]"))basculerCodes(!!t.checked)};
  c.onclick=e=>{if(e.target.closest("[data-ouv]")){f.close();setTimeout(choisirOuverture,60);return}
    const cd=e.target.closest("[data-cd]");if(cd){editerCode(cd.dataset.cd);return}
    const b=e.target.closest("[data-ed]");if(!b)return;f.close();setTimeout(()=>editer(b.dataset.ed),60)};
}
/* lot 13 : profil d'ouverture de CET appareil (rien n'est envoyé au serveur) */
function libOuverture(){const v=LS.get("qui-ouverture")||"";if(v==="demander")return "Demander « Qui regarde ? »";const p=v?trouve(v):null;return p?p.nom:"Le dernier profil utilisé"}
function choisirOuverture(){
  if(!window.designFeuille)return;poserCss();
  const f=window.designFeuille("pf-ouv","À l'ouverture de cet appareil");const c=f.querySelector(".d-feuille-c");
  const v0=LS.get("qui-ouverture")||"",cur=v0&&(v0==="demander"||trouve(v0))?v0:"";
  const L=[{v:"",nom:"Le dernier profil utilisé",sous:"Comme avant"},{v:"demander",nom:"Demander « Qui regarde ? »",sous:"À chaque ouverture de la page"}]
    .concat(liste().map(p=>({v:p.id,nom:p.nom,sous:p.enfant?"Profil enfant : dessins animés et films familiaux":"Tout le catalogue",p})));
  c.innerHTML=`<div class="d-liste" role="radiogroup" aria-label="À l'ouverture de cet appareil">${L.map(x=>`<button type="button" class="pf-ligne" role="radio" data-ouv-v="${esc(x.v)}" aria-checked="${x.v===cur}">${x.p?pastille(x.p,"pf-m"):`<span class="pf-av pf-m" style="background:var(--s2);color:var(--t2)" aria-hidden="true">${x.v?"?":"↺"}</span>`}<span class="pf-lib">${esc(x.nom)}<small>${esc(x.sous)}</small></span><span class="pf-ok" style="visibility:${x.v===cur?"visible":"hidden"}">${ic("check")}</span></button>`).join("")}</div>
    <p class="pf-note2">Réglé pour cet appareil seulement. Changer de profil reste un toucher sur la pastille en haut à droite, sans code.</p>`;
  c.onclick=e=>{const b=e.target.closest("[data-ouv-v]");if(!b)return;const v=b.dataset.ouvV;LS.set("qui-ouverture",v);
    msg(v?"À l'ouverture de cet appareil : "+libOuverture()+".":"À l'ouverture : le dernier profil utilisé.");f.close();setTimeout(gerer,60)};
  if(!f.open)f.showModal();
}
window.profilsOuverture=choisirOuverture;
window.profilsGerer=gerer;
function editer(id){
  const p=id?trouve(id):null;const C=(REG&&REG.couleurs)||{laiton:"#D4A54A",bleu:"#2B4A7A",prune:"#6E4A6B",sauge:"#4F7A5A",cuivre:"#9A5B3C",ardoise:"#4A5A6E"};
  const NOMS_C={laiton:"Laiton",bleu:"Bleu nuit",prune:"Prune",sauge:"Sauge",cuivre:"Cuivre",ardoise:"Ardoise"};
  const f=window.designFeuille("pf-edit",p?"Modifier « "+p.nom+" »":"Nouveau profil");const c=f.querySelector(".d-feuille-c");
  let coul=p?p.couleur:"ardoise";
  const fixe=p&&(p.id==="parent"||p.id==="enfants");
  c.innerHTML=`<form class="pf-form" novalidate><div class="pf-photo"><span id="pf-apercu"></span><button type="button" id="pf-photo-bt">Changer la photo</button></div><label for="pf-nom">Nom</label><input id="pf-nom" type="text" maxlength="20" autocomplete="off" value="${esc(p?p.nom:"")}" required>
    <label id="pf-c-l">Couleur</label><div class="pf-coul" role="radiogroup" aria-labelledby="pf-c-l">${Object.entries(C).map(([k,v])=>`<button type="button" role="radio" data-c="${k}" aria-checked="${k===coul}" aria-label="${NOMS_C[k]||k}" style="background:${v}"></button>`).join("")}</div>
    <label class="pf-case pf-int"><span>Profil enfant<small>Dessins animés et films familiaux, rien à supprimer ni à régler</small></span><input type="checkbox" role="switch" id="pf-enf" ${p&&p.enfant?"checked":""} ${fixe?"disabled":""}></label>
    <div class="pf-bts"><button type="submit" class="pf-ok-bt">${p?"Enregistrer":"Créer le profil"}</button>${p&&p.supprimable!==false&&p.id!=="parent"?`<button type="button" class="pf-suppr">Supprimer le profil</button>`:""}</div></form>`;
  /* photo : rien n'est envoyé avant « Enregistrer » ; undefined = inchangée, "" = retirée, sinon le carré JPEG préparé par avatars.js */
  let photo;const apercu=()=>{const a=c.querySelector("#pf-apercu");a.innerHTML=pastille({id:p?p.id:"",nom:c.querySelector("#pf-nom").value||(p&&p.nom)||"?",teinte:C[coul],photo:photo===undefined&&p?p.photo:""},"pf-l");
    if(photo){const i=document.createElement("img");i.className="pf-ph";i.alt="";i.src=photo;a.firstElementChild.appendChild(i)}};apercu();
  c.querySelector("#pf-photo-bt").onclick=()=>{if(!window.avatarChoisir){msg("La page finit de se charger : réessaie dans un instant.");return}window.avatarChoisir(p?p.nom:"",v=>{photo=v;apercu()})};
  c.querySelector("#pf-nom").onchange=apercu;
  c.querySelector(".pf-coul").onclick=e=>{const b=e.target.closest("[data-c]");if(!b)return;coul=b.dataset.c;c.querySelectorAll("[data-c]").forEach(x=>x.setAttribute("aria-checked",String(x===b)));apercu()};
  c.querySelector("form").onsubmit=async e=>{e.preventDefault();const nom=c.querySelector("#pf-nom").value.trim();if(!nom){msg("Donne un nom au profil.");return}
    const corps=p?{action:"modifier",id:p.id,nom,couleur:coul}:{action:"creer",nom,couleur:coul,enfant:c.querySelector("#pf-enf").checked};
    if(p&&!fixe)corps.enfant=c.querySelector("#pf-enf").checked;
    let r=await poster("/w/profils",corps);
    if(r.ok&&photo!==undefined){const q=await poster("/w/profils/photo",{id:p?p.id:r.profil&&r.profil.id,photo});if(!q.ok)r=Object.assign({},r,{message:"Profil enregistré, mais pas la photo : "+(q.message||"réessaie dans un moment.")})}
    msg(r.message||(r.ok?"Fait.":"Échec"));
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
  if(OUV.action==="recharger")choisir(OUV.id);      /* lot 13 : quitter Enfants passe par le serveur (cookie), puis rechargement */
  else if(!window.QUI||OUV.action==="demander")ouvrirQui();
  lireRegistre().then(()=>{majAvatar();const o=document.getElementById("qui-regarde");if(o&&!o.hidden&&!window.QUI)ouvrirQui()});
});
})();
