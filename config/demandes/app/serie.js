/* pwa-suite-20261224 (lot A) : fiche d'une série complète (maquette plan/maquettes-versions-20261225/fiche-serie.html). iPhone d'abord.
   - « Épisode suivant » en tête : carte (surtitre, « Prêt » ou « Pas encore là », « Saison 2 · épisode 5 », qualité en une ligne) et le seul
     bouton laiton « Reprendre S2 É5 sur la TV » ; s'il existe déjà un bouton laiton dans la fiche (état vu de la box), la carte n'en ajoute pas.
     Source : la box quand elle répond (vus.js), sinon le journal de visionnage de la station (serie.py).
   - « Saisons » : une carte repliée de 72 px par saison : vus ou nombre d'épisodes, UN repère en mots (Absente, Incomplète, En cours,
     Mélangée, En dessous du reste), la qualité en une ligne, la bande d'épisodes (plein = meilleure qualité de la saison, plein atténué =
     en dessous, contour = pas chez toi, pointillé = pas encore diffusé). Dépliée : la phrase de l'exception, la fiche technique, la légende,
     « Voir les épisodes », et « Demander la saison N » (absente) ou « Chercher les N épisodes manquants » (incomplète), par la route
     habituelle /w/action (mêmes plafonds, feuille de confirmation avant).
   - Détail d'un épisode présent (options.js, zone #det-<e>) : petite fiche Image, Son, Langues, Sous-titres, Taille ; la ligne « Audio » du
     détail lui laisse la place, l'alerte de sous-titres déjà écrite n'est pas redite.
   Données : GET /w/serie/saisons et /w/serie/episodes (serie.py, lecture seule). Profil Enfants : saisons sans bouton de demande. */
(function(){
const $=(s,r)=>(r||document).querySelector(s);
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const IC=(n,t)=>`<svg class="ic" width="${t||16}" height="${t||16}" aria-hidden="true" focusable="false"><use href="#i-${n}"/></svg>`;
const enf=()=>{try{return typeof enfants==="function"?enfants():document.body.classList.contains("enfants")}catch(e){return false}};
const MEMO={};let OUV=new Set(),CLE="";
document.head.insertAdjacentHTML("beforeend",`<style id="se-style">
#se-suite,#se-bloc{margin:12px 16px 0}
#se-bloc{margin-top:20px}
#se-bloc>h3{font-size:20px;font-weight:600;margin:0 0 4px}
#se-bloc>.se-tot{margin:0 0 12px;font-size:14px;color:var(--t2);font-variant-numeric:tabular-nums}
#se-bloc>ul{list-style:none;margin:0;padding:0;display:grid;gap:8px}
.se-carte{background:var(--s1);border-radius:12px;overflow:hidden}
#se-suite{display:grid;gap:10px;padding:16px;background:var(--s1);border-radius:12px}
#se-suite .se-sur{display:flex;align-items:center;gap:8px;margin:0;font-size:12px;font-weight:600;letter-spacing:.02em;color:var(--laiton-txt,#D4A54A);text-transform:uppercase}
#se-suite .se-sur span:first-child{flex:1}
#se-suite h4{margin:0;font-size:16px;font-weight:600;font-variant-numeric:tabular-nums}
#se-suite p{margin:0;font-size:14px;color:var(--t2);font-variant-numeric:tabular-nums}
#se-suite .se-lire{width:100%;min-height:48px;border-radius:12px;border:0;font-size:16px;font-weight:600;display:inline-flex;align-items:center;justify-content:center;gap:8px;background:var(--laiton-fond,#D4A54A);color:var(--sur-laiton,#15100A)}
#se-suite .se-lire.sec{background:var(--s2);color:var(--t1)}
.se-pst{display:inline-flex;align-items:center;gap:4px;min-height:24px;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:600;background:var(--s2);color:var(--t1);text-transform:none;letter-spacing:0}
.se-pst.ok{color:var(--ok)}.se-pst.at{color:var(--warn)}
html[data-theme="clair"] .se-pst.ok{color:#145C33}html[data-theme="clair"] .se-pst.at{color:#6B4500}
.se-t{display:grid;grid-template-columns:1fr auto;gap:2px 8px;align-items:center;width:100%;min-height:72px;padding:12px 12px 14px 16px;border:0;background:transparent;color:var(--t1);text-align:left;font:inherit;border-radius:12px;transition:background-color .2s cubic-bezier(.4,0,.2,1)}
.se-t:active{background-color:var(--s3);transition-duration:0s}
.se-l1{display:flex;flex-wrap:wrap;align-items:center;gap:4px 8px;font-weight:600}
.se-l1 small{font-size:14px;font-weight:400;color:var(--t2);font-variant-numeric:tabular-nums}
.se-l2{grid-column:1;font-size:14px;color:var(--t2);overflow-wrap:anywhere}
.se-t>.ic{grid-column:2;grid-row:1/span 3;color:var(--t2);transition:transform .2s}
.se-t[aria-expanded="true"]>.ic{transform:rotate(180deg)}
.se-bande{grid-column:1;display:flex;flex-wrap:wrap;gap:3px;margin-top:8px;max-width:320px}
.se-bande i{flex:1 0 4px;max-width:14px;height:6px;border-radius:2px;background:var(--t1)}
.se-bande i.b{background:var(--t3);opacity:.6}
.se-bande i.m{background:transparent;box-shadow:inset 0 0 0 1px var(--t3)}
.se-bande i.a{background:transparent;box-shadow:none;outline:1px dashed var(--t3);outline-offset:-1px}
.se-c{padding:2px 16px 16px;display:grid;gap:14px}.se-c[hidden]{display:none}
.se-c.entre{animation:se-entre .2s cubic-bezier(.2,.8,.2,1)}
@keyframes se-entre{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.se-rem{display:grid;grid-template-columns:20px 1fr;gap:8px;margin:0;font-size:14px;padding:12px;border-radius:12px;background:var(--s2)}
.se-rem .ic{color:var(--warn);margin-top:2px}html[data-theme="clair"] .se-rem .ic{color:#6B4500}
.se-ft{display:grid;grid-template-columns:84px 1fr;gap:10px;margin:0;font-size:14px}
.se-ft dt{color:var(--t3)}.se-ft dd{margin:0;overflow-wrap:anywhere}.se-ft dd small{display:block;font-size:12px;color:var(--t2)}
.se-ep{margin:10px 0 12px;color:var(--t1)}
.se-leg{display:flex;flex-wrap:wrap;gap:4px 16px;margin:0;font-size:12px;color:var(--t2)}
.se-leg span{display:inline-flex;align-items:center;gap:6px}.se-leg i{width:14px;height:6px;border-radius:2px;background:var(--t1)}
.se-leg i.b{background:var(--t3);opacity:.6}.se-leg i.m{background:transparent;box-shadow:inset 0 0 0 1px var(--t3)}.se-leg i.a{background:transparent;outline:1px dashed var(--t3);outline-offset:-1px}
.se-zone{display:grid;gap:8px}
.se-zone button{min-height:48px;border-radius:12px;border:0;background:var(--s2);color:var(--t1);font-size:16px;font-weight:600;display:inline-flex;align-items:center;justify-content:center;gap:8px}
.se-fait{display:grid;grid-template-columns:20px 1fr;gap:8px;margin:0;font-size:14px}.se-fait .ic{color:var(--ok);margin-top:2px}html[data-theme="clair"] .se-fait .ic{color:#145C33}
.se-sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
@media(prefers-reduced-motion:reduce){.se-c.entre{animation:none}.se-t>.ic{transition:none}}
@media(min-width:900px){#se-suite,#se-bloc{margin-left:32px;margin-right:32px}}
</style>`);

function pastille(s){
  if(s.repere==="Absente")return `<span class="se-pst">Pas chez toi</span>`;
  if(s.repere==="À venir")return `<span class="se-pst">À venir</span>`;
  if(s.repere==="Incomplète"||s.repere==="En cours")return `<span class="se-pst at">${s.repere} · ${s.presents} sur ${s.repere==="En cours"?s.nb:s.diffuses}</span>`;
  if(s.repere)return `<span class="se-pst at">${esc(s.repere)}</span>`;
  return "";
}
function bande(s){
  const b=[...s.bande],n=c=>b.filter(x=>x===c).length,h=n("H"),bb=n("B"),m=n("M"),a=n("A");
  return `<span class="se-bande" aria-hidden="true">${b.map(x=>`<i class="${{B:"b",M:"m",A:"a"}[x]||""}"></i>`).join("")}</span>
    <span class="se-sr">${s.presents?`${h+bb} épisode${h+bb>1?"s":""} chez toi sur ${s.nb}`+(bb?`, dont ${bb} en qualité inférieure`:"")+(m?`, ${m} manquant${m>1?"s":""}`:"")+(a?`, ${a} pas encore diffusé${a>1?"s":""}`:""):"Aucun épisode chez toi"}</span>`;
}
function vusTxt(s,V){
  if(!s.presents)return `${s.nb} épisode${s.nb>1?"s":""}`;
  const v=V&&V[String(s.n)];if(v&&v.vus){return v.vus>=s.presents?"vue":`${v.vus} vu${v.vus>1?"s":""} sur ${s.presents}`}
  return `${s.presents} épisode${s.presents>1?"s":""}`;
}
function zone(s,D){
  const o=D.o;let h="";
  if(!enf()&&s.demander)h+=D.dem[s.n]?`<p class="se-fait">${IC("check",18)}<span>C'est demandé. Tu la retrouves dans « En cours ».</span></p>`
    :`<button type="button" data-se-dem="${s.n}">${IC("plus",18)}Demander la saison ${s.n}</button>`;
  if(!enf()&&s.chercher)h+=D.dem[s.n]?`<p class="se-fait">${IC("check",18)}<span>Recherche relancée pour les épisodes manquants.</span></p>`
    :`<button type="button" data-se-dem="${s.n}">${IC("search",18)}Chercher ${s.chercher>1?`les ${s.chercher} épisodes manquants`:"l'épisode manquant"}</button>`;
  if(s.presents)h+=`<button type="button" data-se-eps="${s.n}">${IC("film",18)}Voir les épisodes</button>`;
  return h?`<div class="se-zone">${h}</div>`:"";
}
function carte(s,D){
  const ouv=OUV.has(s.n),exc=s.phrase,id="se-c-"+s.n;
  const leg=s.presents&&/[BMA]/.test(s.bande)?`<p class="se-leg" aria-hidden="true"><span><i></i>meilleure qualité de la saison</span>${s.bande.includes("B")?'<span><i class="b"></i>en dessous</span>':""}${s.bande.includes("M")?'<span><i class="m"></i>pas chez toi</span>':""}${s.bande.includes("A")?'<span><i class="a"></i>pas encore diffusé</span>':""}</p>`:"";
  return `<li class="se-carte"><button type="button" class="se-t" aria-expanded="${ouv}" aria-controls="${id}" data-se-s="${s.n}">
     <span class="se-l1">Saison ${s.n} <small>${vusTxt(s,D.V)}</small>${pastille(s)}</span>
     <span class="se-l2">${esc(s.l2)}</span>${bande(s)}${IC("chevron-down",20)}</button>
   <div class="se-c" id="${id}" ${ouv?"":"hidden"}>
     ${exc?`<p class="se-rem">${IC(s.repere==="En cours"?"hourglass":"info",18)}<span>${esc(exc)}</span></p>`:""}
     ${s.ft?`<dl class="se-ft">${s.ft.map(([t,a,b])=>`<dt>${esc(t)}</dt><dd>${esc(a)}${b?`<small>${esc(b)}</small>`:""}</dd>`).join("")}</dl>`:""}
     ${leg}${zone(s,D)}</div></li>`;
}
function rendreSuite(D,fi){
  let z=$("#se-suite");const sv=D.r.suivant;
  /* la box répond (vus.js) : le bouton principal « Reprendre » existe déjà ; sinon l'épisode suivant du journal de la station */
  const deja=$("#d-principal .d-pr-bt");
  if(!sv||!D.avec){if(z)z.remove();return}
  if(!z){z=document.createElement("section");z.id="se-suite";z.setAttribute("aria-labelledby","se-suite-t")}
  const pr=$("#d-principal");const ref=pr&&pr.isConnected?pr:fi;if(ref&&ref.nextElementSibling!==z)ref.after(z);
  const k=JSON.stringify([sv,!!deja]);if(z.dataset.k===k)return;z.dataset.k=k;
  const lib=`${sv.entame?"Reprendre":"Lire"} S${sv.s} É${sv.e} sur la TV`;
  z.innerHTML=`<p class="se-sur"><span>${sv.etat==="pas_chez_toi"?"Suite pas encore chez toi":"Épisode suivant"}</span>${sv.pret?`<span class="se-pst ok">${IC("check",14)}Prêt</span>`:`<span class="se-pst at">${IC("hourglass",14)}Pas encore là</span>`}</p>
    <h4 id="se-suite-t">Saison ${+sv.s} · épisode ${+sv.e}</h4>
    <p>${sv.pret?esc(sv.qualite||"")||"Chez toi":sv.a_venir?(sv.libelle&&/ le /.test(sv.libelle)?"Diffusé le "+esc(sv.libelle.split(" le ").pop())+".":"Pas encore diffusé : il arrivera tout seul."):"Pas encore chez toi."}${sv.entame?" · commencé":""}</p>
    ${sv.pret&&!deja?`<button type="button" class="se-lire" data-se-lire>${IC("tv",18)}${lib}</button>`:!sv.pret?`<button type="button" class="se-lire sec" data-se-eps="${+sv.s}">Voir la saison ${+sv.s}</button>`:""}`;
}
function rendre(D){
  const el=$("#f-options");if(!el||!el.isConnected)return;
  const fi=$("#f-corps .fiche-in");
  rendreSuite(D,fi);
  let b=$("#se-bloc");
  if(!b){b=document.createElement("section");b.id="se-bloc";b.setAttribute("aria-labelledby","se-bloc-t")}
  if(el.previousElementSibling!==b)el.before(b);
  const r=D.r,t=r.total||{};
  const html=`<h3 id="se-bloc-t">Saisons</h3><p class="se-tot">${t.saisons} saison${t.saisons>1?"s":""} · ${t.presents} épisode${t.presents>1?"s":""} sur ${t.diffuses} chez toi${t.chez_toi<t.saisons?` · ${t.saisons-t.chez_toi} saison${t.saisons-t.chez_toi>1?"s":""} absente${t.saisons-t.chez_toi>1?"s":""}`:""}</p>
    <ul>${r.saisons.map(s=>carte(s,D)).join("")}</ul>`;
  if(b.dataset.h!==html){b.dataset.h=html;b.innerHTML=html}
}
async function charger(){
  const O=window.optFiche&&window.optFiche();
  if(!O||!O.o||O.o.type!=="tv"||!O.d||O.d.refuse||!$("#fiche")||!$("#fiche").open){const a=$("#se-bloc"),c=$("#se-suite");if(a&&!O)a.remove();if(c&&!O)c.remove();return}
  const tm=+O.o.tmdb,cle=window.ficheN+":"+tm;
  if(CLE!==cle){CLE=cle;OUV=new Set();const a=$("#se-bloc"),c=$("#se-suite");if(a)a.remove();if(c)c.remove()}
  let r=MEMO[tm];
  if(!r||Date.now()-r.t>120000){
    try{const x=await fetch("/w/serie/saisons?tmdb="+tm,{credentials:"same-origin"});r={t:Date.now(),d:await x.json()}}catch(e){r={t:Date.now(),d:{ok:false}}}
    MEMO[tm]=r;
    if(CLE!==cle)return;
  }
  if(!r.d||!r.d.ok||!(r.d.saisons||[]).length)return;
  const FI=window.vusFiche&&window.vusFiche(),V=FI&&FI.o&&+FI.o.tmdb===tm&&FI.d?FI.d.saisons:null;
  const D={o:O.o,r:r.d,V,avec:r.d.total&&r.d.total.presents>0,dem:charger.dem[tm]||(charger.dem[tm]={})};
  charger.D=D;rendre(D);
}
charger.dem={};
async function demander(n,b){
  const D=charger.D;if(!D)return;const s=D.r.saisons.find(x=>x.n===n);if(!s)return;
  const nom=D.o.titre||D.r.titre||"";
  const txt=s.demander?`« ${nom} » : la saison ${n} (${s.diffuses} épisode${s.diffuses>1?"s":""}) est ajoutée à la médiathèque de la maison.`
    :`« ${nom} » : on cherche ${s.chercher>1?`les ${s.chercher} épisodes manquants`:"l'épisode manquant"} de la saison ${n}.`;
  const ok=window.confirmerFeuille?await window.confirmerFeuille(s.demander?`Demander la saison ${n}`:"Chercher les épisodes manquants",txt,s.demander?"Demander":"Chercher"):true;
  if(!ok)return;
  b.disabled=true;b.setAttribute("aria-busy","true");
  try{const r=await fetch("/w/action",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},
      body:JSON.stringify({profil:typeof profil!=="undefined"?profil:"parent",action:"telecharger",type:"tv",tmdb:+D.o.tmdb,saison:n})});
    const x=await r.json();
    if(x.ok){D.dem[n]=1;if(typeof msg==="function")msg(s.demander?`Saison ${n} demandée : suivi dans « En cours ».`:"Recherche relancée.")}
    else if(typeof msg==="function")msg(x.message||"Demande impossible pour l'instant.")}
  catch(e){if(typeof msg==="function")msg("Service injoignable pour l'instant.")}
  b.disabled=false;b.removeAttribute("aria-busy");rendre(D);
}
/* ---------- fiche d'un épisode : à l'ouverture de son détail ---------- */
const EPS={};
async function ficheEpisode(e){
  const O=window.optFiche&&window.optFiche();if(!O||!O.o||O.o.type!=="tv"||!O.d||O.d.refuse)return;
  const p=document.getElementById("det-"+e),ep=(O.d.episodes||[]).find(x=>x.e===e);
  if(!p||p.hidden||p.querySelector(".se-ep")||!ep||!ep.fichier)return;
  const k=+O.o.tmdb+":"+(+O.d.saison);let r=EPS[k];
  if(!r||Date.now()-r.t>120000)r=EPS[k]={t:Date.now(),p:fetch(`/w/serie/episodes?tmdb=${+O.o.tmdb}&saison=${+O.d.saison}`,{credentials:"same-origin"}).then(x=>x.json()).catch(()=>null)};
  const d=await r.p;if(!d||!d.ok){if(EPS[k]===r)delete EPS[k];return}
  const f=d.episodes&&d.episodes[e];if(!f||!Array.isArray(f.ft)||!p.isConnected||p.querySelector(".se-ep"))return;
  const au=p.querySelector(".ep-aud"),al=p.querySelector(".st-alerte");
  const l=f.ft.filter(([t])=>!(t==="Sous-titres"&&al)&&!(t==="Langues"&&au&&!f.langues_connues));
  if(au&&f.langues_connues){const b=[au.nextSibling,au.previousSibling].find(x=>x&&x.nodeName==="BR");if(b)b.remove();au.remove()}
  const h=`<dl class="se-ft se-ep">${l.map(([t,a,b])=>`<dt>${esc(t)}</dt><dd>${esc(t==="Taille"&&ep.fichier.taille_txt||a)}${b?`<small>${esc(b)}</small>`:""}</dd>`).join("")}</dl>`;
  const av=[...p.children].find(x=>x.matches(".vx-entree,.tel"));if(av)av.insertAdjacentHTML("beforebegin",h);else p.insertAdjacentHTML("beforeend",h);
}
document.addEventListener("click",e=>{const d=e.target.closest("[data-detail]");if(d)setTimeout(()=>ficheEpisode(+d.dataset.detail).catch(()=>{}),0)});
document.addEventListener("click",e=>{
  const t=e.target.closest("[data-se-s]");
  if(t){const n=+t.dataset.seS;OUV.has(n)?OUV.delete(n):OUV.add(n);const c=document.getElementById("se-c-"+n),o=OUV.has(n);t.setAttribute("aria-expanded",o);
    if(c){c.hidden=!o;if(o){c.classList.remove("entre");void c.offsetWidth;c.classList.add("entre")}}
    const b=$("#se-bloc");if(b)b.dataset.h="";return}
  const d=e.target.closest("[data-se-dem]");if(d){demander(+d.dataset.seDem,d);return}
  const v=e.target.closest("[data-se-eps]");
  if(v){const n=+v.dataset.seEps,D=charger.D;if(D&&window.blocOptions)window.blocOptions(D.o,n);
    setTimeout(()=>{const z=$("#f-options");if(z)z.scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"start"})},250);return}
  const l=e.target.closest("[data-se-lire]");
  if(l){const D=charger.D,sv=D&&D.r.suivant;if(sv&&window.lireTV)window.lireTV(D.o,+sv.s,+sv.e,l)}
});
{const prev=window.ficheReplisApres;window.ficheReplisApres=function(){if(prev)prev();try{charger()}catch(e){}}}
{const f=$("#fiche");if(f)f.addEventListener("close",()=>{CLE="";charger.D=null;["#se-bloc","#se-suite"].forEach(q=>{const x=$(q);if(x)x.remove()})})}
window.serieSaisons=()=>charger.D;
})();
