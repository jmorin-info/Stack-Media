/* accueil.js (pwa-suite-20261224, lot Accueil du 26/12) : maquette plan/maquettes-interface-20261226/accueil.html et enfants.html.
   Un seul appel, GET /w/accueil : Reprendre (reprises.json), Nouveau chez toi (nouveau.json), Pour toi avec sa raison (pour-toi.json),
   Collections (sagas.json) ; profil Enfants : Reprendre, Dessins animés, Séries, Films, et trois entrées en bas.
   La une (5:6, image en paysage, logo) est rendue par design.js ; ici : son en-tête posé sur l'image et ses mesures.
   Un rayon vide ne s'affiche pas. Si l'appel échoue : la dernière copie reste, sinon les anciens rayons (class ac-ok retirée). */
(function(){
const $=(s,r=document)=>r.querySelector(s);
const E=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const I=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const enf=()=>typeof profil!=="undefined"&&profil==="enfants";
const vA=$("#vue-accueil");if(!vA)return;
const U=typeof urlOk==="function"?urlOk:(u=>/^(https:\/\/|\/w\/img\/)/.test(u||"")?u:"");
const T=x=>typeof x==="string"?x:"",L_=x=>Array.isArray(x)?x.filter(y=>y&&typeof y==="object"):[];

const st=document.createElement("style");st.id="accueil-style";st.textContent=`
/* ---- la une : 5:6 au téléphone, 21:9 dès 900 px ; toujours noire, texte clair, dans les deux thèmes ---- */
html body main #d-une{margin:0 calc(-1*max(16px,env(safe-area-inset-left))) 0;background:#000;color:#F2EEE6;border-radius:0;box-shadow:none!important;overflow:hidden}
html body main #d-une .d-une-img{aspect-ratio:5/6;max-height:max(64vh,420px);max-height:max(64svh,420px);width:100%;border-radius:0;background:#0b0b0c}
html body main #d-une .d-une-img.d-une-attente{margin-bottom:64px}
html body main #d-une .d-une-img img{object-position:50% 30%!important}
html body main #d-une .d-une-img::before{content:"";position:absolute;z-index:1;left:0;right:0;top:0;height:136px;background:linear-gradient(to bottom,rgba(0,0,0,.7) 0,rgba(0,0,0,.66) 50%,transparent 100%);pointer-events:none}
html body main #d-une .d-une-img::after{z-index:1;height:66%!important;background:linear-gradient(to bottom,transparent 0,rgba(0,0,0,.82) 36%,#000 100%)!important;pointer-events:none}
html body main #d-une .d-une-txt{position:relative;left:auto;right:auto;bottom:auto;z-index:2;margin:-188px 0 0;padding:0 16px 4px;max-width:none;width:auto}
html body main #d-une .d-une-sur{color:#D4A54A!important;font-size:12px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
html body main #d-une h2{height:72px;margin:8px 0;display:flex;align-items:flex-end;font-size:28px;line-height:1.1;text-shadow:none}
html body main #d-une h2>.d-une-t{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;text-wrap:balance}
html body main #d-une h2 .af-logo{display:block;max-width:min(72%,340px);max-height:72px;width:auto;height:auto;margin:0;object-fit:contain;object-position:left bottom;animation:af-fondu var(--m-ample,320ms) ease both}
html body main #d-une .d-une-m{color:#C9C3B8!important;margin:0 0 16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
html body main #d-une .d-une-bt{display:flex;flex-wrap:nowrap;gap:8px}
html body main #d-une .d-une-bt button.prim{flex:1 1 auto;max-width:none;min-height:48px;min-width:0}
html body main #d-une .d-une-bt button.d-rond{flex:none;width:48px;min-width:48px;max-width:48px;height:48px;min-height:48px;padding:0;border-radius:50%;background:rgba(242,238,230,.16);color:#F2EEE6;display:grid;place-items:center}
html body main #d-une .d-une-bt button.d-rond .ic{width:22px;height:22px;margin:0}
html body main #d-une .d-une-pts{margin:0;gap:4px;max-width:none}
html body main #d-une .d-une-pt{flex:0 1 44px;min-width:24px}
@media(min-width:900px){
 html body main #d-une{margin:0 0 16px;border-radius:var(--r-l,20px)}
 html body main #d-une .d-une-img{aspect-ratio:21/9;max-height:62vh;min-height:420px}
 html body main #d-une .d-une-img.d-une-attente{margin-bottom:0}
 html body main #d-une .d-une-img::before{display:none}
 html body main #d-une .d-une-img::after{height:100%!important;background:linear-gradient(to right,rgba(0,0,0,.9) 0,rgba(0,0,0,.84) 44%,rgba(0,0,0,.4) 60%,transparent 78%),linear-gradient(to bottom,transparent 55%,#000 100%)!important}
 html body main #d-une .d-une-txt{position:absolute;left:32px;bottom:20px;margin:0;padding:0;width:460px;max-width:60%}
 html body main #d-une h2{height:112px;font-size:40px!important}
 html body main #d-une h2 .af-logo{max-width:420px;max-height:112px}
 html body main #d-une .d-une-bt button.prim{flex:0 1 260px}
}
/* en-tête posé sur l'image (téléphone, haut de l'accueil) : la une remonte dessous ; opaque dès qu'on défile */
@media(max-width:899px){
 html body.ac-image main{padding-top:0!important}
 html body.ac-image main #vue-accueil{margin-top:calc(-1*var(--ac-tete,68px))}
 html body.ac-image header{transition:background-color .2s ease}
 html body.ac-image:not(.d-replie) header{background:transparent!important;box-shadow:none!important;color:#F2EEE6!important}
 html body.ac-image:not(.d-replie) header h1,html body.ac-image:not(.d-replie) header h1 *,html body.ac-image:not(.d-replie) header #d-actions button,html body.ac-image:not(.d-replie) header #d-actions button .ic{color:#F2EEE6!important}
}
#ac-envie{min-height:48px;margin:20px 0 0}#ac-envie #as-barre{margin:0!important}
body.enfants #ac-envie{display:none}
/* ---- rayons ---- */
.ac-s{margin:32px 0 0}
.ac-s .ac-h{display:flex;align-items:flex-end;gap:8px;min-height:28px}
.ac-s h2{flex:1;min-width:0;margin:0!important;font-size:20px;font-weight:600;line-height:1.25;text-wrap:balance}
.ac-s .ac-tout{flex:none;display:inline-flex;align-items:center;gap:2px;min-height:44px;margin:-8px -8px -8px 0;padding:0 8px;border:0;background:none;color:var(--t2);font:inherit;font-size:14px;font-weight:600;cursor:pointer}
.ac-s .ac-tout .ic{width:18px;height:18px}
.ac-r{margin:2px 0 0;font-size:14px;line-height:1.4;color:var(--t2)}
.ac-rail{display:flex;gap:8px;overflow-x:auto;overflow-y:hidden;margin:8px calc(-1*max(16px,env(safe-area-inset-left))) 0;padding:2px max(16px,env(safe-area-inset-left));list-style:none;scrollbar-width:none;scroll-snap-type:x proximity;scroll-padding-left:16px;-webkit-overflow-scrolling:touch}
.ac-rail::-webkit-scrollbar{display:none}.ac-rail>li{flex:none;width:114px;scroll-snap-align:start}
.ac-rail.pay{gap:12px}.ac-rail.pay>li{width:240px}
body.enfants .ac-rail:not(.pay)>li{width:148px}
@media(min-width:900px){.ac-rail{margin-inline:0;padding-inline:0;scroll-padding-left:0;gap:12px}.ac-rail>li{width:148px}.ac-rail.pay>li{width:300px}body.enfants .ac-rail:not(.pay)>li{width:184px}}
.ac-c{display:block;width:100%;min-height:44px;padding:0;border:0;background:none;color:inherit;font:inherit;text-align:left;cursor:pointer;border-radius:var(--r-s,6px)}
.ac-c:focus-visible{outline:2px solid var(--laiton);outline-offset:3px}
.ac-i{position:relative;display:block;aspect-ratio:2/3;border-radius:var(--r-s,6px);overflow:hidden;background:var(--s2);transition:transform .12s ease}
.pay .ac-i{aspect-ratio:16/9;border-radius:var(--r,12px)}
.ac-c:active .ac-i{transform:scale(.97)}
.ac-i img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:50% 30%;display:block;-webkit-touch-callout:none;-webkit-user-select:none;user-select:none}
.ac-mono{position:absolute;inset:0;display:flex;align-items:flex-end;padding:10px;font-size:12px;font-weight:600;color:#F2EEE6;background:linear-gradient(160deg,hsl(var(--h,40) 28% 24%),hsl(var(--h,40) 30% 9%))}
.pay .ac-i::after{content:"";position:absolute;left:0;right:0;bottom:0;height:56%;background:linear-gradient(to bottom,transparent,rgba(0,0,0,.82));pointer-events:none}
.ac-it{position:absolute;z-index:1;left:10px;right:10px;bottom:10px;font-size:14px;font-weight:600;color:#F2EEE6;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ac-b{position:absolute;z-index:1;left:8px;right:8px;bottom:8px;height:3px;border-radius:2px;background:rgba(242,238,230,.32);overflow:hidden}.ac-b i{display:block;height:100%;background:#D4A54A}
.ac-b~.ac-it{bottom:18px}
.ac-j{position:absolute;z-index:1;left:6px;top:6px;padding:3px 6px;border-radius:4px;font-size:12px;font-weight:600;line-height:1.25;color:#F2EEE6;background:rgba(0,0,0,.72)}
.ac-j.d{left:auto;right:6px}
.ac-x{display:block;margin-top:6px;font-size:12px;line-height:1.35;color:var(--t2);font-variant-numeric:tabular-nums}
.ac-x b{display:block;font-size:14px;font-weight:600;color:var(--t1);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ac-x span{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.pay .ac-x span{-webkit-line-clamp:3}
/* rayons remplacés (une seule source chacun) */
body.ac-ok #s-suite,body.ac-ok #s-recents{display:none!important}
body.ac-ok:not(.ac-rep) #s-reprendre{display:none!important}
html body #vue-accueil #s-reprendre.ac-s>.sous{display:none!important}
/* profil Enfants : trois entrées, moins de choses, plus grandes */
body.enfants.ac-ok #vue-accueil>:is(#s-encours,#s-maliste,.filtres,#s-pourtoi,#s-vient,#s-sagas,#s-dispo,#s-bientot,#s-top,#s-anoter,#s-arte,#rc-carte,#s-dm-rappel,#s-choisir,#retour-carte){display:none!important}
html body.enfants[data-vue="accueil"] .enfants-bandeau{display:none!important}
#nav-profils{display:none}
html body.enfants #nav5 :is(a[data-v="mediatheque"],a[data-v="ma-liste"]),html body.enfants #nav5 #onglet-plus{display:none!important}
html body.enfants #nav5 #nav-profils{display:flex!important}
#ac-changer{margin:32px 0 0}
#ac-changer button{display:flex;align-items:center;gap:12px;width:100%;min-height:64px;padding:8px 16px;border:0;border-radius:var(--r,12px);background:var(--s1);color:var(--t1);font:inherit;font-weight:600;text-align:left;cursor:pointer}
#ac-changer .ic{width:22px;height:22px;color:var(--t2);flex:none}#ac-changer span{flex:1;min-width:0}#ac-changer small{display:block;font-size:14px;font-weight:400;color:var(--t2);margin-top:2px}
#ac-changer button:focus-visible{outline:2px solid var(--laiton)}
@media(prefers-reduced-motion:reduce){.ac-i{transition:none}.ac-c:active .ac-i{transform:none}html body.ac-image header{transition:none}}
`;document.head.appendChild(st);
document.body.classList.add("ac-ok");

/* ---------- places fixes (l'ordre est celui de vitrine.js) ---------- */
const poser=(tag,id,cl)=>{let e=document.getElementById(id);if(!e){e=document.createElement(tag);e.id=id;if(cl)e.className=cl;vA.appendChild(e)}return e};
const envie=poser("div","ac-envie");
const sR=$("#s-reprendre"),sN=poser("section","s-nouveau","ac-s"),dR=poser("div","ac-rayons"),sC=poser("section","s-coll","ac-s");
sN.hidden=sC.hidden=true;
if(sR)sR.classList.add("ac-s");
/* barre « Une envie ? » : sous la une ; elle part dans le panneau de recherche puis revient */
function barre(){const b=$("#as-barre");if(b&&!document.body.classList.contains("d-cherche")&&b.parentNode!==envie)envie.appendChild(b)}
new MutationObserver(barre).observe(document.body,{attributes:true,attributeFilter:["class"]});
{const m=$("main");if(m)new MutationObserver(barre).observe(m,{childList:true})}

/* rayon « Pour toi » d'avant : ce sont des titres PAS chez toi ; son nom le dit */
{const h=$("#s-pourtoi h2");if(h&&h.firstChild&&h.firstChild.nodeType===3)h.firstChild.textContent="À découvrir";
 if(h)h.insertAdjacentHTML("afterend",`<p class="ac-r" style="margin:-4px 0 8px">Pas encore chez toi : un toucher pour les demander.</p>`)}

/* ---------- cartes ---------- */
const teinte=s=>{let h=0;for(const c of String(s))h=(h*31+c.charCodeAt(0))%360;return h};
const cle=x=>typeof garder==="function"?garder({type:x.type==="tv"?"tv":"movie",tmdb:+x.tmdb,titre:T(x.titre),annee:x.annee||null,poster:U(x.poster),raison:T(x.raison),sous:T(x.ligne),suite:x.suite===true,_m:"accueil"}):"";
const img=(u,ti,l,h,vite)=>U(u)?`<img src="${E(u)}" alt="" width="${l}" height="${h}" decoding="async"${vite?"":' loading="lazy"'}>`:`<span class="ac-mono" style="--h:${teinte(ti)}" aria-hidden="true">${E(ti)}</span>`;
function affiche(x,o={}){
  const ti=T(x.titre),lg=T(x.ligne),dit=[ti,o.jour&&T(x.jour),lg,T(x.duree)].filter(Boolean).join(", ");
  return `<li><button type="button" class="ac-c" data-a="fiche" data-k="${E(cle(x))}" aria-label="${E(dit)}"><span class="ac-i">${img(x.poster,ti,200,300)}${o.jour&&T(x.jour)?`<span class="ac-j">${E(x.jour)}</span>`:""}${T(x.duree)?`<span class="ac-j d">${E(x.duree)}</span>`:""}</span><span class="ac-x"><b>${E(ti)}</b>${lg?`<span>${fr(lg)}</span>`:""}</span></button></li>`}
function large(x,att,sous){
  const ti=T(x.titre),pct=Math.max(0,Math.min(100,+x.pct||0)),c=/^#[0-9a-f]{6}$/i.test(T(x.teinte))?x.teinte:"";
  return `<li><button type="button" class="ac-c" ${att} aria-label="${E(ti+(sous?", "+sous:""))}"><span class="ac-i"${c?` style="background:${c}"`:""}>${img(x.paysage||x.poster,U(x.paysage||x.poster)?ti:"",480,270)}${pct?`<span class="ac-b"><i style="width:${Math.max(pct,3)}%"></i></span>`:""}<span class="ac-it">${E(ti)}</span></span>${sous?`<span class="ac-x"><span>${fr(sous)}</span></span>`:""}</button></li>`}
const fr=s=>E(s).replace(/ ([:;!?»])/g,"\u00a0$1").replace(/« /g,"«\u00a0");   /* espaces insécables : jamais « : » en début de ligne */
const tete=(ti,ra,tout)=>`<div class="ac-h"><h2>${fr(ti)}</h2>${tout||""}</div>${ra?`<p class="ac-r">${fr(ra)}</p>`:""}`;
const bTout=(q,dit)=>`<button type="button" class="ac-tout" data-ac-tout="${E(q)}" aria-label="${E(dit)}">Tout voir ${I("chevron-right")}</button>`;
const mettre=(el,h)=>{if(el&&el.dataset.h!==h){const r=el.querySelector(".ac-rail"),x=r?r.scrollLeft:0;el.innerHTML=h;el.dataset.h=h;const n=el.querySelector(".ac-rail");if(n&&x)n.scrollLeft=x}};

function rendre(D){
  const R=L_(D.reprendre);
  document.body.classList.toggle("ac-rep",R.length>0);
  if(sR){sR.classList.toggle("masque",!R.length);
    mettre(sR,R.length?tete("Reprendre","")+`<ul class="ac-rail pay" id="l-reprendre">${R.map(x=>large(x,`data-a="fiche" data-k="${E(cle(x))}"`,T(x.ligne)||T(x.phrase))).join("")}</ul>`:`<ul class="ac-rail pay" id="l-reprendre"></ul>`)}
  const N=D.nouveau&&typeof D.nouveau==="object"?D.nouveau:null,NI=N?L_(N.items):[];
  sN.hidden=!NI.length;
  mettre(sN,NI.length?tete("Nouveau chez toi",T(N.phrase),bTout("sorties","Tout voir : nouveau chez toi"))+`<ul class="ac-rail">${NI.map(x=>affiche(x,{jour:true})).join("")}</ul>`:"");
  const P=L_(D.rayons).filter(r=>T(r.titre)&&L_(r.items).length);
  mettre(dR,P.map(r=>`<section class="ac-s${r.a_venir?" ac-venir":""}" data-r="${E(r.id)}">${tete(T(r.titre),T(r.raison),r.tout?bTout("md:"+r.tout+":"+T(r.genre),"Tout voir : "+T(r.titre)):"")}<ul class="ac-rail">${L_(r.items).map(x=>affiche(x)).join("")}</ul></section>`).join("")
    +(D.enfants?`<section id="ac-changer"><button type="button" data-ac-qui>${I("user-round")}<span>Changer de profil<small>Sans code : un toucher suffit.</small></span>${I("chevron-right")}</button></section>`:""));
  const C=L_(D.collections).filter(c=>T(c.id)&&T(c.titre));
  sC.hidden=!C.length;
  mettre(sC,C.length?tete("Collections","Tes sagas : celles que tu as commencées, puis celles qui auront une suite.",bTout("collections","Tout voir : collections"))
    +`<ul class="ac-rail pay">${C.map(c=>large(c,`data-ac-coll="${E(c.id)}"`,T(c.ligne))).join("")}</ul>`:"");
}

/* ---------- données ---------- */
const copie=()=>{let q="";try{q=localStorage.getItem("qui")||""}catch(e){}return "accueil-copie:"+q+":"+(typeof profil==="undefined"?"":profil)};
let D0=null,enCours=null,quand=0;
try{const c=JSON.parse(localStorage.getItem(copie())||"null");if(c&&c.ok&&!!c.enfants===enf()){D0=c;rendre(c)}}catch(e){}
async function charger(force){
  if(enCours)return enCours;
  if(!force&&Date.now()-quand<60000)return;
  enCours=(async()=>{
    let d=null;
    try{const r=await fetch("/w/accueil?profil="+encodeURIComponent(typeof profil==="undefined"?"parent":profil),{credentials:"same-origin"});d=r.ok?await r.json():null}catch(e){d=null}
    if(!d||d.ok!==true||typeof d!=="object"){if(!D0)document.body.classList.remove("ac-ok");return}
    quand=Date.now();D0=d;document.body.classList.add("ac-ok");
    try{localStorage.setItem(copie(),JSON.stringify(d))}catch(e){}
    try{rendre(d)}catch(e){console.error(e)}
  })();
  try{await enCours}finally{enCours=null}
}
window.rendreReprendre=()=>{};window.chargerReprendre=()=>charger(true);   /* « Reprendre » n'a plus qu'une source : reprises.json */
document.addEventListener("visibilitychange",()=>{if(!document.hidden)charger()});
{let e0=enf();new MutationObserver(()=>{const n=enf();if(n===e0)return;e0=n;D0=null;charger(true)}).observe(document.body,{attributes:true,attributeFilter:["class"]})}
charger(true);

/* ---------- gestes ---------- */
const aller=v=>{history.replaceState(null,"","#"+v);window.montrerVue(v);scrollTo({top:0})};
document.addEventListener("click",e=>{
  const c=e.target.closest("[data-ac-coll]");
  if(c){if(typeof window.collecOuvrir==="function"){window.collecOuvrir(c.dataset.acColl);scrollTo({top:0})}return}
  if(e.target.closest("[data-ac-qui]")){if(window.quiRegarde)window.quiRegarde();return}
  const t=e.target.closest("[data-ac-tout]");if(!t)return;
  const q=t.dataset.acTout;
  if(q==="sorties")aller("calendrier");
  else if(q==="collections"){if(window.collecAller)window.collecAller();else aller("collections")}
  else if(q.startsWith("md:")){const [,g,ge]=q.split(":");if(window.mdOuvrir)window.mdOuvrir(g,ge||"");else aller("mediatheque")}
});

/* ---------- la une sous l'en-tête (téléphone) ---------- */
const tetePage=$("header"),une=$("#d-une");
function image(){
  const b=document.body,avant=tetePage&&[...document.querySelectorAll("#hors:not([hidden]),#aide-bandeau:not([hidden])")].some(x=>x.offsetHeight>0);
  const oui=!!une&&!une.hidden&&!avant&&!b.classList.contains("d-cherche")&&!b.classList.contains("cherche")&&!b.classList.contains("sans-donnees")&&(b.dataset.vue||"accueil")==="accueil";
  if(b.classList.contains("ac-image")!==oui)b.classList.toggle("ac-image",oui);
}
if(tetePage){
  const mes=()=>{if(!document.body.classList.contains("d-replie"))document.documentElement.style.setProperty("--ac-tete",tetePage.offsetHeight+"px")};
  mes();if(window.ResizeObserver)new ResizeObserver(mes).observe(tetePage);
  new MutationObserver(image).observe(document.body,{attributes:true,attributeFilter:["class","data-vue"]});
  if(une)new MutationObserver(image).observe(une,{attributes:true,attributeFilter:["hidden"]});
  const h=$("#hors");if(h)new MutationObserver(image).observe(h,{attributes:true,attributeFilter:["hidden"]});
  image();
}

/* ---------- barre du bas du profil Enfants : Accueil, Bientôt, Profils ---------- */
{const nav=$("#nav5")||$("nav.vues");
 if(nav){const b=document.createElement("button");b.type="button";b.id="nav-profils";b.className="onglet-plus";b.innerHTML=`${I("user-round")}<span>Profils</span>`;
   b.addEventListener("click",()=>{if(window.quiRegarde)window.quiRegarde()});nav.appendChild(b);
   const s=nav.querySelector('a[data-v="calendrier"] span:not(.pastille)');
   const nom=()=>{if(s){const t=enf()?"Bientôt":"Sorties";if(s.textContent!==t)s.textContent=t}};
   nom();new MutationObserver(nom).observe(document.body,{attributes:true,attributeFilter:["class"]})}}
})();
