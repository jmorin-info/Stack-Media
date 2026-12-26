/* notifs.js (pwa-suite-20261224, lot Notifications) : cloche de l'en-tête, centre « Notifications » (#notifications) et « Cette nuit » (#nuit/<date>).
   Données : GET /w/notifications (regroupées par jour, 20 lignes à la fois), POST /w/notifications/lu, GET /w/nuit. Rien n'est envoyé d'ici.
   Pas de cloche pour le profil Enfants. La pastille (cloche et icône de l'application, window.pushPastille de push.js) compte ce qui est arrivé depuis la dernière ouverture du centre,
   plus les pannes graves en cours ; les points « non lu » de la liste vivent à part. */
(function(){
const $=(s,r=document)=>r.querySelector(s);
const E=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const F=s=>E(s).replace(/ ([:;!?»])/g,"\u00a0$1").replace(/« /g,"«\u00a0");
const I=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const enf=()=>typeof profil!=="undefined"&&profil==="enfants";
const main=$("main");if(!main)return;
const ICO={sortie:"clapperboard",episode:"tv",arrivee:"download",montee:"circle-arrow-up",probleme:"triangle-alert",info:"info",date:"calendar-days",annonce:"info",nuit:"moon",ensemble:"users"};
const L_=x=>Array.isArray(x)?x.filter(y=>y&&typeof y==="object"):[],T=x=>typeof x==="string"?x:"";
const st=document.createElement("style");st.textContent=`
#nc-cloche{position:relative}
#nc-cloche .nc-n{position:absolute;top:4px;right:2px;min-width:18px;height:18px;padding:0 5px;border-radius:999px;background:#F2EEE6;color:#15100A;font-size:12px;font-weight:600;line-height:18px;text-align:center;font-variant-numeric:tabular-nums}
html[data-theme="clair"] body:not(.ac-image) #nc-cloche .nc-n,html[data-theme="clair"] body.d-replie #nc-cloche .nc-n{background:#1B1915;color:#FFFDF8}
body.enfants #nc-cloche{display:none!important}
@media(max-width:899px){html body header h1{font-size:clamp(20px,6.4vw,28px)!important}html body.d-replie header h1{font-size:20px!important}}
.nc-tete{display:flex;align-items:center;gap:8px;min-height:44px;margin:4px 0 8px;font-size:14px;color:var(--t2)}
.nc-tete>span{flex:1;min-width:0}
.nc-tete button,.nc-lien{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:44px;min-width:44px;padding:0 12px;border:0;border-radius:999px;background:var(--s2);color:var(--t1);font:inherit;font-size:14px;font-weight:600;cursor:pointer}
.nc-tete button .ic{width:20px;height:20px}
.nc-jour{margin:24px 0 4px!important;font-size:14px!important;font-weight:600!important;color:var(--t2)!important}
.nc-l{list-style:none;margin:0;padding:0}
.nc-e{display:flex;align-items:center;gap:12px;width:100%;min-height:72px;padding:8px 0;border:0;border-bottom:1px solid var(--s2);background:none;color:var(--t1);font:inherit;text-align:left;cursor:pointer;border-radius:0}
.nc-e:active{background:var(--s1)}.nc-e:focus-visible{outline:2px solid var(--laiton);outline-offset:-2px}
.nc-v{position:relative;flex:none;width:40px;height:60px;border-radius:6px;overflow:hidden;background:var(--s2);display:grid;place-items:center;color:var(--t2)}
.nc-v img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}.nc-v .ic{width:20px;height:20px}
.nc-e.grave .nc-v{color:#E0913A}
.nc-e.clos .nc-v,.nc-e.clos b{color:var(--dim)}   /* alerte réglée : grisée */
.nc-x{flex:1;min-width:0}.nc-x b{display:block;font-size:16px;font-weight:600;line-height:1.3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.nc-x small{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3;overflow:hidden;margin-top:2px;font-size:14px;line-height:1.4;color:var(--t2)}
.nc-e[aria-expanded="true"].seul .nc-x small{-webkit-line-clamp:unset}
.nc-e.lu .nc-x b{font-weight:400;color:var(--t2)}
.nc-d{flex:none;width:8px;height:8px;border-radius:50%;background:var(--t1)}.nc-e.lu .nc-d{visibility:hidden}
.nc-ch{flex:none;color:var(--t3);transition:transform .2s ease}.nc-ch .ic{width:20px;height:20px;display:block}.nc-e[aria-expanded="true"] .nc-ch{transform:rotate(180deg)}
.nc-s{padding-left:16px}
.nc-vide{display:grid;justify-items:center;gap:8px;padding:64px 24px;text-align:center;color:var(--t2);font-size:14px}.nc-vide .ic{width:40px;height:40px}.nc-vide b{font-size:20px;font-weight:600;color:var(--t1)}
.nc-plus{display:flex;margin:20px auto 0}
.nu-ph{margin:4px 0 16px;font-size:16px;line-height:1.5;color:var(--t1);max-width:62ch}
#vue-nuit h3{margin:28px 0 4px;font-size:20px;font-weight:600}
#vue-nuit .nu-n{margin:0;font-size:14px;color:var(--t2)}
.nc-ret{margin:0 0 8px -12px;background:none!important}.nc-ret .ic{width:20px;height:20px}
.nc-sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
@media(prefers-reduced-motion:reduce){.nc-ch{transition:none}}
`;document.head.appendChild(st);

/* ---------- cloche ---------- */
let NON=0,LUS=0,SU=false;   /* NON : pastille ; LUS : éléments non lus de la liste */   /* SU : nombre connu (sinon l'icône garde la pastille posée par la dernière notification) */
const act=$("#d-actions");
if(act){const b=document.createElement("button");b.type="button";b.id="nc-cloche";b.title="Notifications";b.innerHTML=I("bell");act.insertBefore(b,act.firstChild);b.addEventListener("click",()=>aller("notifications"))}
function pastille(n){
  NON=Math.max(0,+n||0);const b=$("#nc-cloche");
  if(b){b.setAttribute("aria-label",NON?`Notifications : ${NON} nouvelle${NON>1?"s":""}`:"Notifications");let s=b.querySelector(".nc-n");
    if(!NON){if(s)s.remove()}else{if(!s){s=document.createElement("span");s.className="nc-n";s.setAttribute("aria-hidden","true");b.appendChild(s)}s.textContent=NON>99?"99+":NON}}
  window.ncPastille&&window.ncPastille();
}
const compteurs=d=>{SU=true;LUS=Math.max(0,+d.non_lus||0);pastille(typeof d.nouveaux==="number"?d.nouveaux:d.non_lus)};
const dire=()=>{$("#nc-tout").hidden=!LUS;$("#nc-c").textContent=LUS?`${LUS} non lue${LUS>1?"s":""}`:G.length?"Tout est lu":""};
/* centre affiché : la pastille repart de zéro (une panne grave non close y reste) ; retenu par la station, pour tous les appareils du profil */
let OUVRE=false;
async function ouvert(){
  if(OUVRE||!NON||document.hidden)return;OUVRE=true;
  try{const r=await fetch("/w/notifications/lu",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:'{"ouvert":true}'});const d=await r.json();
    if(d&&d.ok&&typeof d.nouveaux==="number")pastille(d.nouveaux)}catch(e){}
  OUVRE=false}
window.ncPastille=()=>{if(window.pushPastille&&!enf()&&SU)window.pushPastille(NON)};
pastille(0);

/* ---------- vues ---------- */
const vue=(id)=>{const v=document.createElement("div");v.className="vue";v.id="vue-"+id;v.hidden=true;main.appendChild(v);return v};
const vN=vue("notifications"),vU=vue("nuit");
vN.innerHTML=`<div class="nc-tete"><span id="nc-c" aria-live="polite"></span><button type="button" id="nc-tout" hidden>${I("check")}Tout marquer comme lu</button><button type="button" id="nc-reg" aria-label="Régler les notifications" title="Régler">${I("settings")}</button></div><div id="nc-liste"></div>`;
const VUES=/^(notifications|nuit(?:\/(\d{4}-\d\d-\d\d))?)$/;
const orig=window.montrerVue;
window.montrerVue=function(v){
  const m=VUES.exec(v||"");
  if(!m||enf())return orig.apply(this,m?["accueil"]:arguments);
  const n=m[1].startsWith("nuit")?"nuit":"notifications";
  vueCour=n;document.body.dataset.vue=n;
  document.querySelectorAll(".vue").forEach(el=>el.hidden=el.id!=="vue-"+n);
  scrollTo({top:0});
  if(n==="nuit")nuit(m[2]||"");else charger(0);
};
function aller(v){
  if(window.designRecherche&&document.body.classList.contains("d-cherche"))window.designRecherche.fermer();
  if(location.hash!=="#"+v)history.pushState(null,"","#"+v);window.montrerVue(v,true)}
window.ncOuvrir=aller;

/* ---------- centre ---------- */
let G=[],SUITE=null,CHARGE=0;
const demander=async ch=>{try{const r=await fetch(ch,{credentials:"same-origin"});const d=r.ok?await r.json():null;return d&&d.ok===true?d:null}catch(e){return null}};
async function lu(corps){
  let d=null;try{const r=await fetch("/w/notifications/lu",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(corps)});d=await r.json()}catch(e){}
  if(!d||!d.ok){if(typeof msg==="function")msg((d&&d.message)||"Pas enregistré pour l'instant. Réessaie dans un moment.","err");return false}
  return true}
const heure=t=>new Date(t*1000).toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"});
const vignette=x=>`<span class="nc-v">${I(x.retabli||x.clos?"circle-check":ICO[x.type]||"info")}${/^(https:\/\/|\/w\/img\/)/.test(T(x.affiche))?`<img src="${E(x.affiche)}" alt="" loading="lazy" decoding="async" width="40" height="60">`:""}</span>`;
function ligne(x,dans){
  const g=L_(x.items),plie=g.length>0,seul=!plie&&!T(x.lien);
  const ph=x.type==="nuit"&&T(x.court)&&innerWidth<600?x.court:T(x.phrase);
  return `<li><button type="button" class="nc-e${x.lu?" lu":""}${x.grave?" grave":""}${x.clos?" clos":""}${seul?" seul":""}" data-nc="${E(x.id)}"${plie||seul?' aria-expanded="false"':""}>${vignette(x)}<span class="nc-x"><b>${F(T(x.titre))}</b><small>${F(ph)}${x.type==="nuit"||plie?"":" · "+heure(+x.quand||0)}</small></span><span class="nc-d"></span>${plie?`<span class="nc-ch">${I("chevron-down")}</span>`:""}${x.lu?"":'<span class="nc-sr">Non lue</span>'}</button>${plie?`<ul class="nc-l nc-s" hidden></ul>`:""}</li>`}
const tous=()=>G.flatMap(j=>L_(j.items));
const trouver=id=>{for(const x of tous()){if(x.id===id)return x;const y=L_(x.items).find(z=>z.id===id);if(y)return y}return null};
function rendre(){
  const z=$("#nc-liste");dire();
  if(!G.length){z.innerHTML=`<div class="nc-vide">${I("bell")}<b>Rien de nouveau</b><span>Les arrivées, les sorties et les problèmes s'affichent ici.</span></div>`;return}
  z.innerHTML=G.map(j=>`<section><h2 class="nc-jour">${E(j.jour)}</h2><ul class="nc-l">${L_(j.items).map(x=>ligne(x)).join("")}</ul></section>`).join("")
    +(SUITE!=null?`<button type="button" class="nc-lien nc-plus" id="nc-suite">Afficher plus</button>`:"")}
async function charger(dep){
  const c=++CHARGE;if(!dep&&!G.length)$("#nc-c").textContent="Chargement…";
  const d=await demander("/w/notifications?depuis="+(dep||0));if(c!==CHARGE)return;
  if(!d){if(!G.length){$("#nc-c").textContent="";$("#nc-liste").innerHTML=`<div class="nc-vide">${I("bell")}<b>Pas lisible pour l'instant</b><button type="button" class="nc-lien" id="nc-re">Réessayer</button></div>`}return}
  compteurs(d);SUITE=typeof d.suite==="number"?d.suite:null;
  if(dep){for(const j of L_(d.groupes)){const f=G[G.length-1];if(f&&f.jour===j.jour)f.items=L_(f.items).concat(L_(j.items));else G.push(j)}}else G=L_(d.groupes);
  if(document.body.dataset.vue==="notifications"){rendre();ouvert()}}
function marquer(x,el){
  const L=L_(x.items).length?L_(x.items):[x],ids=L.filter(y=>!y.lu).map(y=>y.id);if(!ids.length)return;
  L.forEach(y=>y.lu=true);x.lu=true;
  tous().forEach(g=>{if(L_(g.items).length&&L_(g.items).every(y=>y.lu))g.lu=true});
  if(el){el.classList.add("lu");const s=el.querySelector(".nc-sr");if(s)s.remove()}
  LUS=Math.max(0,LUS-ids.length);dire();
  lu({ids}).then(ok=>{if(!ok){L.forEach(y=>{if(ids.includes(y.id))y.lu=false});x.lu=false;LUS+=ids.length;if(document.body.dataset.vue==="notifications")rendre()}})}
vN.addEventListener("click",async e=>{
  if(e.target.closest("#nc-re"))return charger(0);
  if(e.target.closest("#nc-suite"))return charger(SUITE);
  if(e.target.closest("#nc-reg")){if(window.pushReglages)window.pushReglages();return}
  if(e.target.closest("#nc-tout")){const b=$("#nc-tout");b.disabled=true;const ok=await lu({tout:true});b.disabled=false;
    if(ok){tous().forEach(x=>{x.lu=true;L_(x.items).forEach(y=>y.lu=true)});LUS=0;rendre()}return}
  const b=e.target.closest("[data-nc]");if(!b)return;
  const x=trouver(b.dataset.nc);if(!x)return;
  if(L_(x.items).length){const u=b.nextElementSibling,ouv=b.getAttribute("aria-expanded")!=="true";b.setAttribute("aria-expanded",String(ouv));
    if(ouv&&!u.childElementCount)u.innerHTML=L_(x.items).map(y=>ligne(y,true)).join("");u.hidden=!ouv;if(ouv)marquer(x,b);return}
  marquer(x,b);
  const l=T(x.lien);
  if(l.startsWith("#fiche/")){const m=/^#fiche\/(movie|tv)\/(\d+)$/.exec(l);if(m&&typeof ouvrirFiche==="function")ouvrirFiche({type:m[1],tmdb:+m[2],titre:T(x.titre),poster:T(x.affiche),_m:"notification"})}
  else if(l.startsWith("#nuit"))aller(l.slice(1));
  else b.setAttribute("aria-expanded",String(b.getAttribute("aria-expanded")!=="true"));
});

/* ---------- « Cette nuit » ---------- */
let DEM=0;
async function nuit(date){
  const c=++DEM;vU.innerHTML=`<p class="nu-n" aria-live="polite">Chargement…</p>`;
  const d=await demander("/w/nuit"+(date?"?date="+date:""));if(c!==DEM)return;
  const ret=`<button type="button" class="nc-lien nc-ret" data-nu-ret>${I("chevron-left")}Notifications</button>`;
  if(!d){vU.innerHTML=ret+`<div class="nc-vide">${I("moon")}<b>Pas lisible pour l'instant</b><button type="button" class="nc-lien" data-nu="${E(date)}">Réessayer</button></div>`;return}
  const n=d.nuit&&typeof d.nuit==="object"?d.nuit:null,autres=L_(d.nuits).filter(x=>!n||x.nuit!==n.nuit);
  if(!n&&!autres.length){vU.innerHTML=ret+`<div class="nc-vide">${I("moon")}<b>Rien à raconter</b><span>Le résumé de la nuit apparaît ici chaque matin.</span></div>`;return}
  vU.innerHTML=ret+(n?`<h2>${E(n.libelle)}</h2><p class="nu-ph">${F((Array.isArray(n.faits)?n.faits.filter(x=>typeof x==="string"):[]).join(", ")||T(n.phrase))}${n.ouverte?" (en cours)":""}</p>${T(n.plafond)?`<p class="nu-n">${F(n.plafond)}</p>`:""}
    ${L_(n.groupes).map(g=>`<h3>${E(g.titre)}<span class="nu-n" style="font-weight:400"> ${L_(g.items).length}</span></h3><ul class="nc-l">${L_(g.items).map(x=>`<li><${x.tmdb?`button type="button" data-nu-f="${E(x.type)}/${+x.tmdb}"`:"div"} class="nc-e">${vignette({type:"nuit",affiche:x.affiche})}<span class="nc-x"><b>${F(T(x.titre))}</b><small>${F(T(x.pourquoi))}</small></span></${x.tmdb?"button":"div"}></li>`).join("")}</ul>`).join("")}`
    :`<div class="nc-vide">${I("moon")}<b>Cette nuit n'est plus gardée</b><span>La station garde les trente dernières nuits.</span></div>`)
    +(autres.length?`<h3>Les autres nuits</h3><ul class="nc-l">${autres.map(x=>`<li><button type="button" class="nc-e" data-nu="${E(x.nuit)}"><span class="nc-x"><b>${E(x.libelle)}</b><small>${F(T(x.texte))}${x.ouverte?" · en cours":""}</small></span><span class="nc-ch">${I("chevron-right")}</span></button></li>`).join("")}</ul>`:"")}
vU.addEventListener("click",e=>{
  if(e.target.closest("[data-nu-ret]"))return aller("notifications");
  const f=e.target.closest("[data-nu-f]");if(f){const [t,i]=f.dataset.nuF.split("/");if(typeof ouvrirFiche==="function")ouvrirFiche({type:t,tmdb:+i,titre:f.querySelector("b").textContent,_m:"nuit"});return}
  const b=e.target.closest("[data-nu]");if(b)aller(b.dataset.nu?"nuit/"+b.dataset.nu:"nuit")});

/* ---------- entrées sous « Plus » ---------- */
function entrees(){
  const mp=$("#menu-plus");if(!mp||mp.querySelector('[data-mv="nuit"]'))return;const g=mp.querySelector(".d-liste");if(!g)return;
  const mettre=(v,i,t,s)=>{const a=document.createElement("a");a.href="#"+v;a.dataset.mv=v;a.innerHTML=`${I(i)}<span>${t}<small>${s}</small></span>`;a.addEventListener("click",ev=>{ev.preventDefault();aller(v)});return a};
  const ap=g.querySelector('[data-mv="demandes"]');const n=mettre("notifications","bell","Notifications","Arrivées, sorties, problèmes"),u=mettre("nuit","moon","Cette nuit","Ce que la station a fait pendant que tu dormais");
  if(ap)ap.after(n,u);else g.prepend(n,u)}
setTimeout(entrees,200);addEventListener("load",()=>setTimeout(entrees,250));
const css=document.createElement("style");css.textContent='body.enfants #menu-plus [data-mv="notifications"],body.enfants #menu-plus [data-mv="nuit"]{display:none!important}';document.head.appendChild(css);

/* ---------- nombre de non lus : à l'ouverture (après la page), au retour ---------- */
let t0=0;
async function compter(){if(enf()||document.hidden||Date.now()-t0<30000)return;t0=Date.now();const d=await demander("/w/notifications");if(!d)return;compteurs(d);
  if(document.body.dataset.vue==="notifications"){if(!SUITE){G=L_(d.groupes);SUITE=typeof d.suite==="number"?d.suite:null;rendre()}ouvert()}}
setTimeout(compter,2500);document.addEventListener("visibilitychange",()=>{if(!document.hidden)setTimeout(compter,1200)});
{const h=(location.hash||"").slice(1);if(VUES.test(h))window.montrerVue(h,true)}
})();
