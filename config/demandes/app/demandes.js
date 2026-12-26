/* demandes.js (pwa-suite-20261224, lot Demandes du 26/12/2026) : affichage de la vue « Demandes » (#vue-demandes, créée par navigation.js).
   Quatre groupes avec leur nombre : En route, Au cinéma ou pas encore sorti (par date), Pas encore trouvé, Arrivés récemment ; un cinquième, « Un souci »,
   n'apparaît que s'il y en a un. Une frise d'étapes par carte. Toucher la carte ouvre la fiche du titre ; le bouton de droite ouvre le suivi de la demande
   (feuille existante de design.js : étapes, explication, Relancer, Annuler), là où il existait déjà.
   Les données sont celles de /w/vue, déjà chargées par la page (VUE.demandes, filtrées par le serveur pour le profil Enfants) : aucune requête, aucune écriture ici.
   « partiel » (série incomplète mais regardable) est rangé avec les arrivés, jamais « en route ».
   Chargé après navigation.js ; réutilise garder, urlOk, dur, VUE. */
(()=>{
"use strict";
const $=s=>document.querySelector(s);
const E=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const I=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const T=x=>typeof x==="string"?x:"";
const N=x=>{const n=typeof x==="number"||typeof x==="string"&&x.trim()?+x:NaN;return Number.isFinite(n)?n:0};
const pct=d=>Math.max(0,Math.min(100,Math.round(N(d.progres))));
const s_=n=>n>1?"s":"";
const PREMIERS=()=>innerWidth>=900?8:6;   // arrivés montrés avant « Afficher les autres »

/* ---------- dates : jour local, en français ---------- */
const MOIS=["janvier","février","mars","avril","mai","juin","juillet","août","septembre","octobre","novembre","décembre"];
const jourDe=(a,m,j)=>{const d=new Date(a,m,j);return d.getFullYear()===a&&d.getMonth()===m&&d.getDate()===j?d:null};
const minuit=()=>{const d=new Date();return new Date(d.getFullYear(),d.getMonth(),d.getDate())};
/* -> {d:Date, sur:bool} ou null. La date écrite dans l'état est annoncée ; celle de « sortie_fr » seule est, pour un film au cinéma, une estimation. */
function sortie(d){
  let m=/(\d\d)\/(\d\d)\/(\d{4})/.exec(T(d.etat));
  if(m){const x=jourDe(+m[3],+m[2]-1,+m[1]);if(x)return {d:x,sur:true}}
  const sur=T(d.statut)!=="cinema";
  m=/^(\d{4})-(\d\d)-(\d\d)/.exec(T(d.sortie));
  if(m){const x=jourDe(+m[1],+m[2]-1,+m[3]);if(x)return {d:x,sur}}
  m=/^(\d{1,2})(?:er)?\s+([a-zéûô]+)\.?(?:\s+(\d{4}))?$/i.exec(T(d.sortie_fr).trim());
  if(m){const k=m[2].toLowerCase(),i=MOIS.findIndex(x=>x===k||k.length>2&&x.startsWith(k)),x=i<0?null:jourDe(+(m[3]||new Date().getFullYear()),i,+m[1]);if(x)return {d:x,sur}}
  return null;
}
const enClair=d=>(d.getDate()===1?"1er":d.getDate())+" "+MOIS[d.getMonth()]+(d.getFullYear()!==new Date().getFullYear()?" "+d.getFullYear():"");
function dans(d){const n=Math.round((d-minuit())/864e5);return n===0?"aujourd'hui":n===1?"demain":n>1&&n<=14?`dans ${n} jours`:""}
function phraseSortie(d){
  const cine=T(d.statut)==="cinema"||/^Au cinéma/.test(T(d.etat)),x=sortie(d),passe=x&&x.d<minuit();
  if(cine)return !x?"Au cinéma, date de sortie en vidéo inconnue":passe?"Au cinéma, sortie en vidéo attendue":x.sur?"En vidéo le "+enClair(x.d):`En vidéo vers ${MOIS[x.d.getMonth()]} ${x.d.getFullYear()}`;
  if(!x)return "Date de sortie pas encore connue";
  if(passe)return "Sortie attendue";
  return (d.type==="tv"?"Premier épisode le ":/au cinéma le/.test(T(d.raison))?"Au cinéma le ":"Sortie le ")+enClair(x.d);
}

/* ---------- groupes ---------- */
const aVenir=d=>d.section==="bientot"||d.a_venir===true;
function groupe(d){
  const c=T(d.code);
  if(c==="disponible"||c==="partiel")return "arrives";
  if(aVenir(d))return "avenir";
  if(c==="echec"||c==="bloque")return "souci";
  if(["recherche","attente","telechargement","import"].includes(c))return "route";
  if(c==="introuvable"||c==="pause")return "cherche";
  return N(d.etape)>=3?"arrives":N(d.etape)>=1?"route":"cherche";   // état inconnu : l'étape décide
}
const GROUPES=[
  {id:"souci",t:"Un souci",c:"Souci",s:"La station n'a pas pu finir. Touche les trois points pour voir pourquoi."},
  {id:"route",t:"En route",c:"En route",s:""},
  {id:"avenir",t:"Au cinéma ou pas encore sorti",c:"À venir",s:"Ces titres arrivent tout seuls dès leur sortie."},
  {id:"cherche",t:"Pas encore trouvé",c:"Pas trouvé",s:"La station réessaie toute seule."},
  {id:"arrives",t:"Arrivés récemment",c:"Arrivés",s:"Tes demandes des 30 derniers jours, prêtes à regarder."}];
function ranger(L){
  const G={souci:[],route:[],avenir:[],cherche:[],arrives:[]};
  for(const d of Array.isArray(L)?L:[])if(d&&typeof d==="object"&&!Array.isArray(d))G[groupe(d)].push(d);
  const quand=d=>{const x=sortie(d);return x?+x.d:Infinity},rang={telechargement:0,import:0,attente:1,recherche:2};
  const recent=(a,b)=>N(b.ajoute)-N(a.ajoute);
  G.avenir.sort((a,b)=>{const x=quand(a),y=quand(b);return x===y?T(a.titre).localeCompare(T(b.titre),"fr"):x<y?-1:1});
  G.route.sort((a,b)=>(rang[a.code]??3)-(rang[b.code]??3)||recent(a,b));
  G.souci.sort(recent);G.cherche.sort(recent);G.arrives.sort(recent);
  return G;
}

/* ---------- une carte ---------- */
function phrase(d,g){
  const c=T(d.code),mieux=d.amelioration===true;
  if(g==="avenir"){const x=sortie(d),q=x&&(x.sur||x.d<minuit())?dans(x.d):"";return {t:phraseSortie(d),s:q}}
  if(c==="telechargement"){const r=N(d.reste_s);return {t:`${pct(d)} % récupéré`,s:[d.reste_s!=null&&r>0?"encore "+dur(r):"",mieux?"meilleure version, déjà regardable":""].filter(Boolean).join(" · ")}}
  if(c==="import")return {t:"Rangement chez toi",s:"plus que quelques minutes"};
  if(c==="attente")return mieux?{t:"Meilleure version demandée",s:"déjà regardable en attendant"}:{t:"Version trouvée",s:"30 min d'attente au plus, au cas où une meilleure arrive"};
  if(c==="recherche")return {t:mieux?"Recherche d'une meilleure version":"Recherche en cours",s:mieux?"déjà regardable en attendant":""};
  if(c==="pause")return {t:"En pause",s:"rien n'est cherché pour l'instant"};
  if(c==="echec")return mieux?{t:"Meilleure version pas récupérée",s:"la tienne reste en place"}:{t:"La récupération a échoué",s:""};
  if(c==="bloque")return {t:"Arrêté pendant le rangement",s:"la station a besoin d'un coup de main"};
  if(c==="partiel"){
    const m=/(\d+)\s*\/\s*(\d+)/.exec(T(d.etat));
    return {t:m?`${m[1]} épisode${s_(+m[1])} sur ${m[2]}`:"Incomplète",s:"déjà regardable, la suite est surveillée"}}
  if(g==="arrives")return {t:mieux?"Meilleure version arrivée":"Prêt à regarder",s:d.repli===true?"une meilleure version est recherchée":""};
  if(g==="route")return {t:"En route",s:""};
  return {t:"Pas encore trouvé",s:"nouvel essai automatique"};
}
/* frise : Demandé, Recherche (ou Sortie), En route, Chez toi. -> [{n, e: fait|ici|souci|part|"", p}] */
function frise(d,g){
  const noms=["Demandé",g==="avenir"?"Sortie":"Recherche","En route","Chez toi"],c=T(d.code);
  if(g==="arrives")return noms.map((n,i)=>i===3&&c==="partiel"?{n,e:"part",p:pct(d)}:{n,e:"fait"});
  const ici=g==="avenir"||g==="cherche"?1:g==="souci"?2:["telechargement","import"].includes(c)||N(d.etape)>=2?2:1;
  return noms.map((n,i)=>i<ici?{n,e:"fait"}:i>ici?{n,e:""}:{n,e:g==="souci"?"souci":"ici",p:c==="telechargement"?pct(d):c==="import"?100:null});
}
const htmlFrise=(F,noms)=>`<span class="dm-fr${noms?"":" nue"}" aria-hidden="true">${F.map(x=>`<span class="${x.e}"><i>${x.p!=null?`<b style="width:${x.p}%"></b>`:""}</i>${noms?E(x.n):""}</span>`).join("")}</span>`;
const teinte=t=>{let h=0;for(const c of t)h=(h*31+c.codePointAt(0))%360;return h};
function carte(d,g){
  const k=E(garder(d)),t=T(d.titre)||"Titre inconnu",P=phrase(d,g),F=frise(d,g),src=urlOk(d.poster);
  const img=src?`<img src="${E(src)}" alt="" width="56" height="84" loading="lazy" decoding="async">`:"";
  const meta=[d.type==="movie"?"Film":"Série",N(d.annee)||"",g==="avenir"&&T(d.statut)==="cinema"?"au cinéma":""].filter(Boolean).join(" · ");
  const qui=T(d.demande_le)?`Demandé le ${T(d.demande_le)}${T(d.par)?" par "+T(d.par):""}`:"";
  const etape=F.find(x=>x.e==="ici"||x.e==="souci"),suivi=["souci","route","cherche"].includes(g);
  const lu=[t,meta,P.t,P.s,etape?"étape : "+etape.n:"",qui].filter(Boolean).join(", ");
  return `<li class="dm-c g-${g}${suivi?" suivi":""}"><button type="button" class="dm-f" data-a="fiche" data-k="${k}" aria-label="${E(lu)}. Ouvrir la fiche">
<span class="dm-aff"><span class="dm-mono" style="--h:${teinte(t)}">${E(t.slice(0,1).toUpperCase())}</span>${img}</span>
<span class="dm-tx"><b class="dm-t">${E(t)}</b><span class="dm-m">${E(meta)}</span><span class="dm-e">${E(P.t)}</span>${P.s?`<span class="dm-s">${E(P.s)}</span>`:""}${g==="cherche"&&qui?`<span class="dm-s">${E(qui)}</span>`:""}</span>
${htmlFrise(F,g!=="arrives"||T(d.code)==="partiel")}</button>${suivi?`<button type="button" class="d-ouvrir" data-dem-ouvrir="${k}" aria-label="Suivi de la demande ${E(t)}">${I("ellipsis")}</button>`:""}</li>`;
}

/* ---------- la vue ---------- */
let TOUT=false,DERNIER="";
function html(L){
  const G=ranger(L),n=x=>G[x].length,total=GROUPES.reduce((a,g)=>a+n(g.id),0);
  if(!total)return `<div class="dm-rien">${I("inbox")}<h3>Aucune demande pour l'instant</h3><p>Envie d'un film ou d'une série ? Touche la loupe en haut, choisis un titre, puis « Demander ». Tu suivras son arrivée ici.</p></div>`;
  const vus=GROUPES.filter(g=>n(g.id)||g.id==="route");
  const som=`<div class="dm-som" role="group" aria-label="Aller à">${vus.filter(g=>n(g.id)).map(g=>`<button type="button" class="puce" data-dm-vers="${g.id}">${E(g.c)}<span class="n">${n(g.id)}</span></button>`).join("")}</div>`;
  const pr=G.avenir.find(d=>{const x=sortie(d);return x&&x.sur&&x.d>=minuit()});
  return som+vus.map(g=>{
    const l=G[g.id],cache=g.id==="arrives"&&!TOUT&&l.length>PREMIERS()+2,m=cache?l.slice(0,PREMIERS()):l;
    const corps=l.length?`<ul>${m.map(d=>carte(d,g.id)).join("")}</ul>${cache?`<button type="button" class="dm-plus" data-dm-tout>Afficher les ${l.length-PREMIERS()} autres ${I("chevron-down")}</button>`:""}`
      :`<p class="dm-calme">Rien en route en ce moment.${pr?` Prochaine sortie : <b>${E(T(pr.titre))}</b>, le ${E(enClair(sortie(pr).d))}.`:""}</p>`;
    return `<section class="dm-g" id="dm-${g.id}" aria-labelledby="dm-h-${g.id}"><h3 id="dm-h-${g.id}" tabindex="-1">${E(g.t)}<span class="n">${l.length||""}</span></h3>${g.s&&l.length?`<p class="sous">${E(g.s)}</p>`:""}${corps}</section>`}).join("");
}
function rendre(L){
  const el=$("#l-encours");if(!el)return;
  const h=html(L);                    // garder() rafraîchit aussi les données des cartes, même si l'affichage ne change pas
  if(h===DERNIER&&el.querySelector(".dm-g,.dm-rien"))return;
  const a=document.activeElement,ka=a&&el.contains(a)&&a.dataset.k?`.dm-f[data-k="${CSS.escape(a.dataset.k)}"]`:"";
  DERNIER=h;el.innerHTML=h;
  if(ka){const b=el.querySelector(ka);if(b)b.focus({preventScroll:true})}
}
/* rappel en bas de l'accueil (navigation.js) : « en route » ne compte que ce qui l'est */
window.dmResume=()=>{
  let L=[];try{L=VUE&&VUE.demandes}catch(e){}
  const G=ranger(L),r=G.route.length,c=G.cherche.length,q=G.souci.length,v=G.avenir.length;
  const s=[q?`${q} à vérifier`:"",r&&c?`${c} pas encore trouvé${s_(c)}`:"",v?`${v} à venir`:""].filter(Boolean).join(" · ");
  return {t:r?(r===1?"1 demande en route":r+" demandes en route"):c?`${c} demande${s_(c)} pas encore trouvée${s_(c)}`:"Tes demandes",s:s||(r||c?"Touche pour voir le détail":"Rien en route pour l'instant")};
};
/* la page remplit « En cours » par remplir("encours", …) à chaque rafraîchissement : ce rayon est désormais dessiné ici */
{const prev=window.remplir;if(typeof prev==="function")window.remplir=function(id){if(id!=="encours")return prev.apply(this,arguments);try{rendre(VUE.demandes)}catch(e){prev.apply(this,arguments)}}}
document.addEventListener("click",e=>{
  const v=e.target.closest("[data-dm-vers]");
  if(v){const h=$("#dm-h-"+v.dataset.dmVers);if(h){h.scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"start"});h.focus({preventScroll:true})}return}
  if(e.target.closest("[data-dm-tout]")){TOUT=true;rendre(VUE.demandes);const s=document.querySelectorAll("#dm-arrives .dm-f")[PREMIERS()];if(s)s.focus({preventScroll:true})}
});
document.addEventListener("error",e=>{const i=e.target;if(i&&i.tagName==="IMG"&&i.closest(".dm-aff"))i.remove()},true);   // affiche illisible : le monogramme reste

const st=document.createElement("style");st.id="dm-style";st.textContent=`
#vue-demandes #s-encours{display:block!important;margin:8px 0 0}#vue-demandes #s-encours>h2{display:none}
#vue-demandes #l-encours{display:block;background:none;border-radius:0;overflow:visible}
#vue-demandes .dm-som{display:flex;gap:8px;overflow-x:auto;margin:0 -16px;padding:4px 16px;scrollbar-width:none}
#vue-demandes .dm-som::-webkit-scrollbar{display:none}
#vue-demandes .dm-som .puce{flex:none;min-height:44px;margin:0}#vue-demandes .dm-som .n{margin-left:6px;font-weight:400;color:var(--t2);font-variant-numeric:tabular-nums}
#vue-demandes .dm-g{margin:28px 0 0}
#vue-demandes .dm-g>h3{margin:0;font-size:20px;font-weight:600;line-height:1.25;color:var(--t1);scroll-margin-top:calc(var(--dm-haut,64px) + 12px);outline:none}
#vue-demandes .dm-g>h3 .n{margin-left:8px;font-weight:400;color:var(--t2);font-variant-numeric:tabular-nums}
#vue-demandes .dm-g>.sous{margin:4px 0 0;font-size:14px;color:var(--t2)}
#vue-demandes .dm-calme{margin:8px 0 0;font-size:14px;line-height:1.5;color:var(--t2)}#vue-demandes .dm-calme b{color:var(--t1);font-weight:600}
#vue-demandes .dm-g ul{list-style:none;margin:12px 0 0;padding:0;display:grid;gap:8px}
#vue-demandes .dm-c{position:relative;min-width:0;border-radius:var(--r,12px);background:var(--s1)}
html body #vue-demandes .dm-f{display:grid;grid-template-columns:56px minmax(0,1fr);grid-template-rows:1fr auto;gap:10px 12px;width:100%;height:100%;min-height:44px;margin:0;padding:12px;border:0;border-radius:inherit;background:none;color:var(--t1);
  font:inherit;font-weight:400;text-align:left;white-space:normal;cursor:pointer;box-shadow:none}
@media(hover:hover){html body #vue-demandes .dm-f:hover{background:var(--s2)}}
html body #vue-demandes .dm-f:active{background:var(--s2);transform:none}
#vue-demandes :is(.dm-f,.d-ouvrir,.dm-plus):focus-visible{outline:2px solid var(--laiton);outline-offset:-2px}
#vue-demandes .dm-aff{position:relative;width:56px;height:84px;border-radius:var(--r-s,6px);overflow:hidden;background:var(--s2)}
#vue-demandes .dm-aff img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
#vue-demandes .dm-mono{position:absolute;inset:0;display:grid;place-items:center;font-size:20px;font-weight:600;color:var(--t1);background:hsl(var(--h) 18% 18%)}
html[data-theme="clair"] #vue-demandes .dm-mono{background:hsl(var(--h) 25% 86%)}
#vue-demandes .dm-tx{display:block;min-width:0;align-self:center}#vue-demandes .suivi .dm-tx{padding-right:40px}
#vue-demandes .dm-tx>*{display:block}
#vue-demandes .dm-t{font-size:16px;font-weight:600;line-height:1.3;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
#vue-demandes .dm-m,#vue-demandes .dm-s{font-size:14px;line-height:1.4;color:var(--t2)}
#vue-demandes .dm-e{margin-top:4px;font-size:14px;font-weight:600;line-height:1.4;font-variant-numeric:tabular-nums}
#vue-demandes .g-souci .dm-e{color:var(--bad)}
#vue-demandes .dm-fr{grid-column:1/-1;display:grid;grid-template-columns:repeat(4,1fr);gap:4px;font-size:12px;line-height:1.3;color:var(--t2)}
#vue-demandes .dm-fr>span{min-width:0}
#vue-demandes .dm-fr i{display:block;height:4px;margin-bottom:5px;border-radius:2px;background:var(--s3);overflow:hidden}
#vue-demandes .dm-fr.nue i{height:3px;margin:0}
#vue-demandes .dm-fr b{display:block;height:100%;border-radius:2px;background:var(--laiton)}
#vue-demandes .dm-fr .fait i,#vue-demandes .dm-fr .part b{background:var(--ok)}
#vue-demandes .dm-fr .ici{color:var(--t1);font-weight:600}#vue-demandes .dm-fr .ici i:empty{background:var(--laiton)}
#vue-demandes .dm-fr .souci{color:var(--bad);font-weight:600}#vue-demandes .dm-fr .souci i{background:var(--bad)}
#vue-demandes .dm-fr .part{color:var(--t1)}
html body #vue-demandes .d-ouvrir{position:absolute;top:4px;right:4px;display:grid;place-items:center;width:44px;height:44px;min-width:44px;min-height:44px;margin:0;padding:0;border:0;border-radius:50%;background:none;color:var(--t2);cursor:pointer}
#vue-demandes .d-ouvrir .ic{width:20px;height:20px}
html body #vue-demandes .dm-plus{display:flex;align-items:center;justify-content:center;gap:6px;width:100%;min-height:48px;margin:8px 0 0;padding:0 16px;border:0;border-radius:var(--r,12px);background:var(--s1);color:var(--t1);font:inherit;font-size:14px;font-weight:600;cursor:pointer}
#vue-demandes .dm-plus .ic{width:18px;height:18px;color:var(--t2)}
#vue-demandes .dm-rien{max-width:36ch;margin:0 auto;padding:56px 0;text-align:center}
#vue-demandes .dm-rien .ic{width:40px;height:40px;color:var(--t3)}
#vue-demandes .dm-rien h3{margin:16px 0 0;font-size:20px;font-weight:600;color:var(--t1)}#vue-demandes .dm-rien p{margin:8px 0 0;font-size:14px;line-height:1.55;color:var(--t2)}
@media(min-width:700px){#vue-demandes .dm-g ul{grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:12px}html body #vue-demandes .dm-plus{width:auto}}
@media(min-width:900px){#vue-demandes .dm-som{margin:0;padding:4px 0}#vue-demandes .dm-g{margin-top:36px}}
`;document.head.appendChild(st);
{const x=$("header"),mes=()=>{if(x&&getComputedStyle(x).position!=="static")document.documentElement.style.setProperty("--dm-haut",Math.min(x.offsetHeight,140)+"px")};mes();addEventListener("resize",mes,{passive:true})}
try{if(VUE&&Array.isArray(VUE.demandes)&&VUE.demandes.length)rendre(VUE.demandes)}catch(e){}
if(typeof window.dmRappel==="function")window.dmRappel();
window.dmEssai={ranger,groupe,phrase,frise,sortie,phraseSortie,html};   // essais hors ligne
})();
