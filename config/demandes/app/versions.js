/* pwa-versions-20261222 : « Choisir la version » (versions.py). Vue ouverte depuis la rubrique « Version et pistes » de la fiche (film),
   la carte des épisodes (saison) et le détail d'un épisode. Liste façon Réglages (composants de design.js : feuille du bas, listes groupées),
   une ligne par version (titre court, taille en gros, langues, « Prête » / « Pas prête », « Actuelle », « Recommandée ») ; tri et trois filtres ;
   toucher une ligne ouvre le détail complet et les actions (Regarder maintenant : TV ou téléphone ; Prendre pour ma médiathèque ; Garder mon choix).
   Profil Enfants : rien n'est affiché (et le serveur refuse). Aucun émoji ; icônes Lucide (ISC). Retour arrière : retirer la balise <script src="/versions.js…">. */
(()=>{
"use strict";
const $=s=>document.querySelector(s),$$=(s,r)=>[...(r||document).querySelectorAll(s)];
const E=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const I=(n,c)=>window.ic?window.ic(n,c):"";
const enfants=()=>document.body.classList.contains("enfants")||(typeof profil!=="undefined"&&profil==="enfants");
const say=(t,k)=>{if(window.msg)window.msg(t,k);else if(typeof msg==="function")msg(t,k)};
let FI=null;          // fiche ouverte : {type, tmdb, titre}
let VU=null;          // vue ouverte : {cle, type, tmdb, s, e, donnees, tri, filtres}

document.body.insertAdjacentHTML("afterbegin",`<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">
<symbol id="i-layers" viewBox="0 0 24 24"><path d="M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83z"/><path d="M2 12a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 12"/><path d="M2 17a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 17"/></symbol>
<symbol id="i-cloud" viewBox="0 0 24 24"><path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/></symbol>
</svg>`);

const st=document.createElement("style");
st.textContent=`
.vx-barre{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 12px}
.vx-puce{min-height:36px;padding:0 14px;border-radius:999px;background:var(--s2,#1A1A1D);color:var(--t1,#F2EEE6);font-size:14px;font-weight:400;border:0}
.vx-puce[aria-pressed="true"]{background:var(--t1,#F2EEE6);color:var(--sur-t1,#15100A);font-weight:600}   /* pwa-vlc-20261222 : jeton (avant : noir en dur, noir sur noir en mode clair) */
.vx-sep{flex-basis:100%;height:0}
.vx-fbs{display:flex;flex-wrap:wrap;gap:6px;margin-top:4px}.vx-fb{font-size:12px;font-weight:600;padding:2px 8px;border-radius:999px;background:var(--s2,#1A1A1D);color:var(--t2,#B3ADA2)}
.vx-dbl{display:block;font-size:12px;color:var(--t2,#B3ADA2);margin-top:2px}
.vx-pq{display:block;margin-top:2px;font-size:12px;color:var(--t2,#B3ADA2)}.vx-g-ed{font-weight:400;color:var(--t2,#B3ADA2)}
.vx-autres{margin:4px 0 8px}.vx-autres>summary{min-height:44px;display:flex;align-items:center;padding:0 4px;font-size:14px;font-weight:600;color:var(--t2,#B3ADA2);cursor:pointer}
.vx-detail{margin:12px 0 0}.vx-detail>summary{min-height:44px;display:flex;align-items:center;padding:0 4px;font-size:14px;font-weight:600;cursor:pointer}
.vx-perd{display:flex;gap:8px;align-items:flex-start;margin:0 4px 12px;font-size:14px;line-height:1.4;color:var(--t2,#B3ADA2)}
.vx-perd>svg{flex:none;width:18px;height:18px;margin-top:1px}.vx-perd.vx-perd-oui{color:var(--t1,#F2EEE6);font-weight:600}.vx-perd.vx-perd-oui>svg{color:var(--warn,#E0A03C)}
.vx-perd-l{display:block;margin-top:2px;font-size:12px;font-weight:600;color:var(--warn,#E0A03C)}
.vx-etat{font-size:14px;color:var(--t2,#B3ADA2);margin:0 4px 12px;display:flex;gap:8px;align-items:center}
.vx-etat .roue{width:16px;height:16px;border:2px solid var(--s3,#26262A);border-top-color:var(--t1,#F2EEE6);border-radius:50%;animation:vx-tour 1s linear infinite;flex:none}
@keyframes vx-tour{to{transform:rotate(360deg)}}
@media(prefers-reduced-motion:reduce){.vx-etat .roue{animation:none}}
.d-ligne.vx-l{align-items:flex-start;padding-top:12px!important;padding-bottom:12px!important}
.vx-l .d-lib b{display:block;font-weight:600;font-size:16px;line-height:1.3}
.vx-l .d-lib small{line-height:1.4}
.vx-l .d-val{display:flex;flex-direction:column;align-items:flex-end;gap:6px;flex:none}
.vx-go{font-size:20px;font-weight:600;color:var(--t1,#F2EEE6);white-space:nowrap}
.vx-p{display:inline-flex;align-items:center;gap:4px;font-size:12px;line-height:1;padding:4px 8px;border-radius:999px;background:var(--s3,#26262A);color:var(--t1,#F2EEE6);white-space:nowrap}
.vx-p.pret{color:var(--bd-ok-txt,#D6F5E3);background:var(--bd-ok-fond,#17492F);font-weight:600}   /* pwa-vlc-20261222 : jetons de pastille (avant : vert foncé en dur sur --ok, illisible en clair) */
.vx-p.non{color:var(--t2,#B3ADA2);background:var(--s2,#1A1A1D)}
.vx-marques{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
.vx-alerte{color:var(--warn,#E8C06A)}.vx-refus{color:var(--bad,#FF8A80)}
.vx-l.vx-grise .d-lib b{color:var(--t2,#B3ADA2)}
.vx-tete{text-align:center;margin:4px 0 16px}
.vx-tete .vx-go{font-size:28px}
.vx-tete p{margin:6px 0 0;color:var(--t2,#B3ADA2);font-size:14px}
.vx-act{display:flex;flex-direction:column;gap:8px;margin:0 0 16px}
.vx-act button,.vx-act a{min-height:48px;border-radius:12px;border:0;font-size:16px;font-weight:600;display:inline-flex;align-items:center;justify-content:center;gap:8px;text-decoration:none}
.vx-act .vx-prim{background:var(--laiton,#D4A54A);color:var(--sur-laiton,#15100A)}
.vx-act .vx-sec{background:var(--s2,#1A1A1D);color:var(--t1,#F2EEE6)}
.vx-act button:disabled{opacity:.45}
.vx-act .vx-coche{display:flex;align-items:center;gap:12px;min-height:44px;font-size:16px;color:var(--t1,#F2EEE6)}
.vx-act .vx-coche input{width:22px;height:22px;accent-color:var(--laiton,#D4A54A)}
.vx-expl{font-size:14px;color:var(--t2,#B3ADA2);margin:0 4px 12px;line-height:1.45}
.vx-nom{font:12px/1.4 ui-monospace,Menlo,monospace;color:var(--t2,#B3ADA2);word-break:break-all;padding:12px 16px}
.d-liste .vx-kv{display:flex;gap:12px;min-height:44px;padding:10px 16px;align-items:flex-start}
.d-liste .vx-kv+.vx-kv{box-shadow:inset 0 1px 0 var(--s3,#26262A)}
.vx-kv>span:first-child{color:var(--t2,#B3ADA2);flex:0 0 38%;font-size:14px}
.vx-kv>span:last-child{flex:1;font-size:14px;text-align:right}
.vx-entree{margin:8px 0 12px}
`;
document.head.appendChild(st);

const feuille=(id,t)=>window.designFeuille?window.designFeuille(id,t):null;
async function post(chemin,corps){
  try{const r=await fetch(chemin,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(corps)});
    return await r.json()}catch(e){return {ok:false,cause:"station",message:"La médiathèque ne répond pas. Elle redémarre peut-être."}}
}

/* ---------------------------------------------------------------- points d'entrée dans la fiche */
const prev=window.apresFiche;
window.apresFiche=o=>{if(prev)prev(o);FI=o&&o.tmdb?{type:o.type,tmdb:+o.tmdb,titre:o.titre||o.title||""}:null;setTimeout(entrees,60)};
/* fiche déjà ouverte avant le chargement de ce fichier (lien direct #fiche/…, constaté sous WebKit) : la fiche est retrouvée par son bouton Partager (type:tmdb) */
function fiHash(){const b=$('#f-corps [data-a="partager"][data-k]'),m=/^(movie|tv):(\d+)\|/.exec(b?b.dataset.k:"")||/#fiche\/(movie|tv)\/(\d+)/.exec(location.hash);
  return m?{type:m[1],tmdb:+m[2],titre:(($("#f-titre")||{}).textContent||"").trim()}:null}
function ligneEntree(lib,sous,attr){return `<div class="d-liste vx-entree"><button type="button" class="d-ligne d-chev" ${attr}>${I("layers")}<span class="d-lib">${E(lib)}<small>${E(sous)}</small></span></button></div>`}
function saisonCourante(){const b=$('#f-options .saisons [aria-pressed="true"]');return b?+b.dataset.saison:null}
function entrees(){
  if(!$("#fiche")||!$("#fiche").open||enfants())return;
  if(!FI)FI=fiHash();if(!FI)return;
  const c=$("#f-corps");if(!c)return;
  if(FI.type==="movie"){
    const rep=$$("details.d-repli",c).find(d=>/Version et pistes/.test((d.querySelector("summary")||{}).textContent||""));
    /* decisions-20261226 (jmorin) : film de la médiathèque : l'entrée est TOUJOURS dans « Version et pistes ». Posée avant que la rubrique
       (ou le bouton principal) existe, elle tombait sous « Plus d'options » ; elle y est déplacée une fois (aucune écriture si elle y est déjà).
       Film pas encore chez toi : toujours « Plus d'options » (aide et loupe le disent ainsi) */
    const ex=c.querySelector('[data-vx-ouvrir="film"]'),pr=$("#d-principal"),chezToi=!!(pr&&/^lire/.test(pr.dataset.k||""));   /* « lire » : le film est chez toi (design.js) */
    if(ex){const bx=ex.closest(".vx-entree"),co=chezToi&&rep&&rep.querySelector(".d-corps");if(bx&&co&&bx.parentNode!==co)co.insertAdjacentElement("afterbegin",bx);return}
    const html=ligneEntree("Choisir la version","Toutes les versions existantes : taille, image, son, langues",'data-vx-ouvrir="film"');
    if(rep&&chezToi){rep.querySelector(".d-corps").insertAdjacentHTML("afterbegin",html)}   /* pas encore chez toi : sous la fiche, design.js la range dans « Plus d'options » */
    else{const fo=c.querySelector("#f-options");if(fo)fo.insertAdjacentHTML("afterend",html)}
  }else{
    const s=saisonCourante(),eps=c.querySelector("#f-options .bloc.eps");
    if(s!=null&&eps&&!eps.querySelector('[data-vx-ouvrir="saison"]')){
      const h=eps.querySelector(".saisons");if(h)h.insertAdjacentHTML("afterend",ligneEntree("Choisir la version de la saison "+s,"Versions de saison complète (tous les épisodes d'un coup)",'data-vx-ouvrir="saison"'))}
    $$(".ep-det",c).forEach(d=>{if(d.querySelector("[data-vx-ouvrir]"))return;const e=+(d.id||"").replace("det-","");if(!e)return;
      d.insertAdjacentHTML("beforeend",ligneEntree("Choisir la version de cet épisode","Taille, image, son, langues de chaque version",`data-vx-ouvrir="episode" data-vx-e="${e}"`))});
  }
}
{const fc=$("#f-corps");if(fc)new MutationObserver(()=>{clearTimeout(entrees.t);entrees.t=setTimeout(entrees,120)}).observe(fc,{childList:true,subtree:true})}
{const fi=$("#fiche");if(fi)fi.addEventListener("close",()=>{FI=null})}
setTimeout(entrees,300);
document.addEventListener("click",ev=>{
  const b=ev.target.closest("[data-vx-ouvrir]");if(!b)return;if(!(FI=FI||fiHash())){ev.preventDefault();window.journalAppui&&window.journalAppui("versions.js : fiche introuvable");typeof msg==="function"&&msg("La fiche se met à jour : touche encore une fois dans un instant.","err");return}   /* 29/12 : plus de sortie silencieuse */ev.preventDefault();ev.stopPropagation();
  const k=b.dataset.vxOuvrir;
  if(k==="film")ouvrir({type:"movie",tmdb:FI.tmdb,titre:FI.titre});
  else if(k==="saison")ouvrir({type:"tv",tmdb:FI.tmdb,s:saisonCourante(),titre:FI.titre});
  else ouvrir({type:"tv",tmdb:FI.tmdb,s:saisonCourante(),e:+b.dataset.vxE,titre:FI.titre});
},true);

/* ---------------------------------------------------------------- vue « Choisir la version » */
const TRIS=[["recommandee","Recommandée"],["taille","Plus grosse"],["qualite","Meilleure qualité"]];
const FILTRES=[["k4","4K"],["hd","1080p"],["dv","Dolby Vision"],["vf","Avec VF"],["pret","Prête"]];   /* versions-choix-complet-20270102 : 1080p et Prête (tout de suite) ajoutés ; la version actuelle reste toujours visible */
function ouvrir(c){
  if(enfants()){say("Réservé aux profils adultes.","err");return}
  VU={...c,tri:"recommandee",filtres:lireAdresse(),donnees:null,n:0};
  const f=feuille("d-vx","Choisir la version");if(!f)return;
  f.querySelector(".d-feuille-c").innerHTML=`<p class="vx-expl">${E(c.titre||"")}${c.type==="tv"?` · saison ${c.s}${c.e?", épisode "+c.e:""}`:""}</p><div class="vx-etat"><span class="roue"></span>Recherche des versions…</div>`;
  f.querySelector(".d-feuille-c").onclick=clicVue;
  if(!f.open)f.showModal();
  charger(false);
}
function url(raf){return `/w/versions?type=${VU.type}&tmdb=${VU.tmdb}${VU.type==="tv"?`&s=${VU.s}${VU.e?`&e=${VU.e}`:""}`:""}${raf?"&rafraichir=1":""}`}
async function charger(raf){
  const n=++VU.n,v=VU;let d;
  try{const r=await fetch(url(raf),{cache:"no-store",credentials:"same-origin"});d=await r.json()}catch(e){d={ok:false,cause:"station",message:"La médiathèque ne répond pas. Elle redémarre peut-être."}}
  if(VU!==v||n!==v.n)return;
  v.donnees=d;rendre();
  if(d.ok&&d.etat==="recherche"&&(v.essais=(v.essais||0)+1)<80)setTimeout(()=>{if(VU===v&&$("#d-vx")&&$("#d-vx").open)charger(false)},2500);
}
/* lot II (C5) : filtres et tri mémorisés dans l'adresse (?vx=k4.dv&vxt=taille), retirés à la fermeture */
function lireAdresse(){const f={};try{const q=new URLSearchParams(location.search);String(q.get("vx")||"").split(".").forEach(k=>{if(FILTRES.some(x=>x[0]===k))f[k]=true})}catch(e){}return f}
function ecrireAdresse(){try{const q=new URLSearchParams(location.search),k=VU?Object.keys(VU.filtres).filter(x=>VU.filtres[x]):[];
  if(k.length)q.set("vx",k.join("."));else q.delete("vx");if(VU&&VU.tri!=="recommandee")q.set("vxt",VU.tri);else q.delete("vxt");
  const s=q.toString();history.replaceState(history.state,"",location.pathname+(s?"?"+s:"")+location.hash)}catch(e){}}
const AF={k4:v=>v.res>=2160,hd:v=>v.res>=1080&&v.res<2160,dv:v=>!!v.dv,vf:v=>!!v.vf,pret:v=>v.cache==="oui"||v.cache==="local"};
function filtrees(){
  const L=(VU.donnees.versions||[]).slice(),f=VU.filtres;
  let x=L.filter(v=>v.actuelle||Object.keys(AF).every(k=>!f[k]||AF[k](v)));   /* lot II (C2) : ta version reste toujours visible */
  const cq=v=>[v.tier||0,v.audio_rang||0,v.score||0,v.taille||0];
  if(VU.tri==="taille")x.sort((a,b)=>(b.taille||0)-(a.taille||0));
  else if(VU.tri==="qualite")x.sort((a,b)=>{const A=cq(a),B=cq(b);for(let i=0;i<4;i++)if(A[i]!==B[i])return B[i]-A[i];return 0});
  return x;
}
function pastilleCache(v){
  if(v.cache==="local")return `<span class="vx-p">${I(v.provenance==="H"?"hard-drive":"cloud")} ${v.provenance==="H"?"Sur le disque":"Chez toi"}</span>`;
  if(v.cache==="oui")return `<span class="vx-p pret">Prête</span>`;
  if(v.cache==="non")return `<span class="vx-p non">Pas prête</span>`;
  return `<span class="vx-p non">À vérifier</span>`;
}
/* pwa-suite-20261224 (lot I) : doublage en clair (n° 3) et fiabilité en mots (n° 6) ; textes dans lexique_textes.js */
function dbl(v){const D=window.DOUBLAGE||{},F=window.FIABILITE||{};if(v.vostfr&&!v.vf)return F.sans_vf||"";const t=v.vf_type&&D[v.vf_type];return t||""}
function fiab(v){const F=window.FIABILITE||{};return (v.fiab||[]).slice(0,3).map(f=>{const t=String(F[f.k]||"").replace("{age}",f.age||"").replace("{date}",f.date||"");return t?`<span class="vx-fb">${E(t)}</span>`:""}).join("")}
/* lot II (n° 10) : « Pourquoi pas celle-ci », une phrase, pour une version ni actuelle ni recommandée ; « Non retenue » par défaut */
/* lot II (maquette, choix 4) : version écartée = pas d'action, la raison et la fiche seulement */
/* correctif/meilleure-version-visible-20261230 (signalement jmorin du 30/12 : « pour certains titres je ne peux plus choisir une meilleure version ») :
   les rejets qui ne sont que le VERDICT DU PROFIL Radarr/Sonarr (profil « Local (sans mise à niveau) » du Trident, palier atteint, qualité hors
   profil ; textes de versions_lib.REJETS_FR) n'écartent plus la version : versions-prendre.py importe à la main ce que le profil refuse (« le choix
   de jmorin prime sur le profil »). Depuis le lot II (25/12), ils rendaient « Écartée », sans action, toute version de ces titres.
   Les autres rejets (déjà essayée, trop grosse, titre mal reconnu, déjà en route…) écartent toujours. Retour : ecartee() de 25df112. */
const REJ_PROFIL=new Set(["Pas meilleure que la tienne.","Pas dans la qualité voulue."]);
const rejetsBloquants=v=>(v.rejets||[]).filter(r=>!REJ_PROFIL.has(r));
const rejetProfil=v=>(v.rejets||[]).some(r=>REJ_PROFIL.has(r));
function ecartee(v){return !v.actuelle&&(v.source==="light"||v.langue_niveau==="hors"||(v.compat&&v.compat.niveau==="non")||rejetsBloquants(v).length>0)}
function pq(v){
  if(v.actuelle||v.recommandee)return "";
  const A=(VU&&VU.donnees&&VU.donnees.versions||[]).find(x=>x.actuelle);
  let t="";
  if(v.source==="light")t="Version allégée : la maison prend toujours l'original.";
  else if(v.compat&&v.compat.niveau==="non")t="Pas lisible par la box.";
  else if(v.langue_niveau==="hors")t="Hors de tes règles de langue"+(v.vostfr&&!v.vf?" : pas de piste française.":".");
  else if(v.cache==="non")t="Pas prête tout de suite : la maison ne peut pas la prendre maintenant.";
  else if(rejetsBloquants(v).length)t=String(rejetsBloquants(v)[0]).replace(/\.?$/,".");
  else if(A&&(v.tier||0)<(A.tier||0))t="Moins bonne que ta version.";
  else if(A&&(v.tier||0)===(A.tier||0))t="Au même niveau que ta version.";
  else t="Non retenue.";
  return "Pourquoi pas celle-ci : "+t+(v.ad?" Contient une piste d'audiodescription.":"");
}
/* lot II (n° 8) : versions regroupées par famille ; la meilleure de chaque famille visible, les autres repliées ; les allégées comptées, pas proposées */
const FAMILLES=[["disque","Copie intégrale du disque",v=>v.source==="remux"],["recompresse","Disque recompressé",v=>v.source==="bluray"||v.source==="dvd"],
  ["streaming","Streaming",v=>v.source==="web"||v.source==="webrip"],["autre","Autres",v=>v.source!=="light"]];
function groupes(L){
  const pris=new Set();let h="";
  FAMILLES.forEach(([k,t,f])=>{const G=L.filter(v=>!pris.has(v)&&f(v));G.forEach(v=>pris.add(v));if(!G.length)return;
    const eds=[...new Set(G.map(v=>v.edition).filter(Boolean))];
    h+=`<div class="d-groupe-t">${E(t)}${eds.length?` <small class="vx-g-ed">${E(eds.join(", "))}</small>`:""}</div><div class="d-liste">${ligne(G[0])}</div>`
      +(G.length>1?`<details class="vx-autres"><summary>${G.length-1} autre${G.length>2?"s":""}</summary><div class="d-liste">${G.slice(1).map(ligne).join("")}</div></details>`:"")});
  const n=L.filter(v=>v.source==="light").length;
  if(n)h+=`<p class="vx-expl">${n} version${n>1?"s":""} allégée${n>1?"s":""} non proposée${n>1?"s":""} : la maison prend toujours l'original.</p>`;
  return h;
}
function ligne(v){
  const sous=[v.langues,v.service?"de "+v.service:"",v.debit_txt].filter(Boolean).map(E).join(" · ");   /* lot II (C4) : plateforme d'origine en clair */
  const marques=[v.actuelle?`<span class="vx-p">${I("circle-check")} Ta version</span>`:"",v.recommandee?`<span class="vx-p vx-cons">${I("star")} Conseillée</span>`:ecartee(v)?`<span class="vx-p non">Écartée</span>`:"",
    v.langue_niveau==="hors"?`<span class="vx-p non">Hors de tes règles de langue</span>`:"",
    v.compat&&v.compat.niveau==="non"?`<span class="vx-p non vx-refus">${I("triangle-alert")} Pas lisible par la box</span>`:v.compat&&v.compat.niveau==="attention"?`<span class="vx-p non vx-alerte">${I("triangle-alert")} Lecture délicate</span>`:""].filter(Boolean).join("");
  const grise=v.cache==="non"||(v.compat&&v.compat.niveau==="non");
  const perd=v.perte&&v.perte.elements&&v.perte.elements.length?`<span class="vx-perd-l">${E(v.perte.ligne.replace(/ Pas encore comparé.*$/,""))}</span>`:"";   /* lot D */
  return `<button type="button" class="d-ligne d-chev vx-l${grise?" vx-grise":""}" data-vx-v="${E(v.id)}"><span class="d-lib"><b>${E(v.titre_court)}</b><small>${sous}</small>${pq(v)?`<span class="vx-pq">${E(pq(v))}</span>`:""}${perd}${fiab(v)?`<span class="vx-fbs">${fiab(v)}</span>`:""}${marques?`<span class="vx-marques">${marques}</span>`:""}</span><span class="d-val"><span class="vx-go">${E(v.taille_txt||"?")}</span>${pastilleCache(v)}</span></button>`;
}
function rendre(){
  const f=$("#d-vx");if(!f||!VU)return;const d=VU.donnees||{},c=f.querySelector(".d-feuille-c");
  if(!d.ok){c.innerHTML=`<p class="vx-expl">${E(d.message||"Indisponible pour l'instant.")}</p>`;return}
  const L=filtrees(),act=L.filter(v=>v.actuelle),aut=L.filter(v=>!v.actuelle);
  const etat=d.etat==="recherche"?`<div class="vx-etat"><span class="roue"></span>Recherche des versions… (jusqu'à une minute)</div>`:
    d.etat==="limite"||d.etat==="erreur"?`<div class="vx-etat">${I("info")} ${E(d.message)}</div>`:
    `<div class="vx-etat">${d.nb} version${d.nb>1?"s":""}, ${d.nb_cache} prête${d.nb_cache>1?"s":""} tout de suite${d.maj?` · ${new Date(d.maj*1000).toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"})}`:""}</div>`;
  const barre=`<div class="vx-barre" role="group" aria-label="Trier">${TRIS.map(([k,l])=>`<button type="button" class="vx-puce" data-vx-tri="${k}" aria-pressed="${VU.tri===k}">${l}</button>`).join("")}<span class="vx-sep"></span>${FILTRES.filter(([k])=>VU.filtres[k]||(d.versions||[]).some(v=>!v.actuelle&&AF[k](v))).map(([k,l])=>`<button type="button" class="vx-puce" data-vx-f="${k}" aria-pressed="${!!VU.filtres[k]}">${l}</button>`).join("")}</div>`;   /* lot II (C2) : un filtre sans valeur n'est pas proposé */
  const pack=d.pack_saison?`<p class="vx-expl">Ici, des versions de la saison entière : en prendre une remplace tous les épisodes de la saison d'un coup. Pour un seul épisode, ouvre l'épisode puis « Choisir la version de cet épisode ».</p>`:"";
  const garder=d.dans_mediatheque&&(act.length||d.garder)?`<div class="d-groupe-t">Réglage</div><div class="d-liste"><label class="d-ligne" style="cursor:pointer">${I("bookmark")}<span class="d-lib">Garder mon choix<small>La recherche automatique de meilleure qualité ne remplace plus cette version</small></span><input type="checkbox" data-vx-garder ${d.garder?"checked":""} style="width:22px;height:22px;accent-color:var(--laiton)"></label></div>`:"";
  const tickets=(d.tickets||[]).filter(t=>t.action==="prendre").map(t=>`<div class="vx-etat">${I(t.etat==="fini"?"circle-check":t.etat==="echec"||t.etat==="alerte"?"triangle-alert":"hourglass")} ${E(t.titre_court||"Changement de version")} : ${E(t.message||t.etat)}</div>`).join("");
  c.innerHTML=`<p class="vx-expl">${E(d.titre||VU.titre||"")}${VU.type==="tv"?` · saison ${VU.s}${VU.e?", épisode "+VU.e:""}`:""} · ${E((d.regles||""))}</p>${tickets}${etat}${barre}${pack}
    ${act.length?`<div class="d-groupe-t">Dans ta médiathèque</div><div class="d-liste">${act.map(ligne).join("")}</div>`:""}
    ${aut.length?groupes(aut):(d.etat==="pret"&&!act.length?`<p class="vx-expl">Aucune version trouvée${Object.keys(VU.filtres).some(k=>VU.filtres[k])?" avec ces filtres":""}.</p>`:"")}
    ${d.allegees?`<p class="vx-expl">${+d.allegees} version${d.allegees>1?"s":""} allégée${d.allegees>1?"s":""} écartée${d.allegees>1?"s":""} : la maison prend toujours l'original.</p>`:""}
    ${garder}
    <p class="vx-expl">${E((d.explication||{}).cache||"")}</p>
    ${d.etat!=="recherche"?`<div class="d-liste"><button type="button" class="d-ligne" data-vx-raf>${I("rotate-cw")}<span class="d-lib">Chercher de nouveau<small>Au plus une fois toutes les 5 minutes</small></span></button></div>`:""}`;
}
async function clicVue(ev){
  const t=ev.target.closest("[data-vx-tri]");if(t){VU.tri=t.dataset.vxTri;ecrireAdresse();rendre();return}
  const f=ev.target.closest("[data-vx-f]");if(f){const k=f.dataset.vxF;VU.filtres[k]=!VU.filtres[k];ecrireAdresse();rendre();return}
  if(ev.target.closest("[data-vx-raf]")){VU.essais=0;charger(true);return}
  const g=ev.target.closest("[data-vx-garder]");if(g){const r=await post("/w/versions/garder",{cle:VU.donnees.cle,garder:g.checked});say(r.message||"",r.ok?"ok":"err");if(!r.ok)g.checked=!g.checked;else VU.donnees.garder=g.checked;return}
  const l=ev.target.closest("[data-vx-v]");if(l){const v=(VU.donnees.versions||[]).find(x=>x.id===l.dataset.vxV);if(v)detail(v)}
}

/* ---------------------------------------------------------------- détail d'une version et actions */
function kv(k,v){return v?`<div class="vx-kv"><span>${E(k)}</span><span>${v}</span></div>`:""}
function detail(v){
  const d=VU.donnees,f=feuille("d-vx-detail",v.titre_court);if(!f)return;
  const c=f.querySelector(".d-feuille-c"),cp=v.compat||{},ep=VU.type==="tv"&&VU.e;
  const lisible=v.cache==="oui",pack=VU.type==="tv"&&!VU.e;
  let act="";
  if(v.actuelle){
    act=`<p class="vx-expl">C'est la version de ta médiathèque${v.provenance_txt?" ("+E(v.provenance_txt.toLowerCase())+")":""}. Pour la lire : « Lire sur la TV » ou « Regarder ici » dans la fiche.</p>`;
  }else if(ecartee(v)){
    act=`<p class="vx-expl vx-pq">${E(pq(v))}</p>`;   /* lot II (maquette, choix 4) : écartée, aucune action */
  }else if(v.cache==="oui"){
    act=`<div class="vx-act">${pack?"":`<button type="button" class="vx-prim" data-vx-a="tv">${I("tv")} Regarder maintenant sur la TV</button><button type="button" class="vx-sec" data-vx-a="tel">${I("smartphone")} Regarder sur ce téléphone</button>`}
      ${d.dans_mediatheque?`<button type="button" class="vx-sec" data-vx-a="prendre">${I("download")} Prendre pour ma médiathèque</button><label class="vx-coche"><input type="checkbox" data-vx-g checked> Garder mon choix ensuite</label>`:`<p class="vx-expl">Ce titre n'est pas encore dans ta médiathèque : demande-le d'abord pour pouvoir y garder une version.</p>`}</div>
      ${rejetProfil(v)&&d.dans_mediatheque?`<p class="vx-expl">La recherche automatique ne la prend pas d'elle-même (le réglage de ce titre ne cherche pas de mise à niveau) ; tu peux la prendre quand même : ton choix prime.</p>`:""}${pack?`<p class="vx-expl">Une version de saison ne se regarde pas d'un bloc : ouvre l'épisode voulu.</p>`:""}<div class="vx-lien"></div>`;
  }else if(v.cache==="non"){
    act=`<div class="vx-act"><button type="button" class="vx-sec" disabled>${I("play")} Regarder maintenant</button>${d.dans_mediatheque?`<button type="button" class="vx-sec" disabled>${I("download")} Prendre pour ma médiathèque</button>`:""}
      <button type="button" class="vx-sec" data-vx-a="prevenir">${I("bell")} Me prévenir si elle devient prête</button></div>
      <p class="vx-expl">Pas prête : le service de streaming ne l'a pas. La maison ne télécharge jamais une version qui n'est pas prête, elle ne peut donc être ni lue ni prise pour l'instant. Une version demandée par beaucoup de monde finit souvent par y arriver.</p>`;
  }else{
    act=`<div class="vx-act"><button type="button" class="vx-sec" data-vx-a="verifier">${I("rotate-cw")} Vérifier si elle est prête</button></div>
      <p class="vx-expl">Cette source ne donne pas l'empreinte de ses versions : pour savoir si elle est prête, la station doit lire sa petite fiche de description (2 vérifications par heure au plus).</p>`;
  }
  const res=[v.res_txt==="4K"?"4K (2160p)":v.res_txt,v.source_long].filter(Boolean).join(" · ");
  const hdr=v.hdr_txt+(v.dv&&/FEL/.test(v.hdr_txt)?" (double couche : le plus haut niveau)":"");
  const notes=(cp.notes||[]).map(n=>`<div>${E(n)}</div>`).join("");
  c.innerHTML=`<div class="vx-tete"><div class="vx-go">${E(v.taille_txt||"?")}</div><p>${E(v.langues)}${v.debit_txt?" · "+E(v.debit_txt)+" en moyenne":""}</p><div class="vx-marques" style="justify-content:center">${pastilleCache(v)}${v.recommandee?`<span class="vx-p">${I("star")} Recommandée</span>`:""}${v.actuelle?`<span class="vx-p">${I("circle-check")} Actuelle</span>`:""}</div></div>
    ${act}${v.perte?`<p class="vx-perd${v.perte.elements&&v.perte.elements.length?" vx-perd-oui":""}">${I("triangle-alert")}<span>${E(v.perte.ligne)}</span></p>`:""}
    <div class="d-groupe-t">Fiche technique</div><div class="d-liste">${kv("Image",E(res)+`<small class="vx-dbl">${E(hdr)}</small>`)}${kv("Son",E([v.audio,v.canaux].filter(Boolean).join(" ")||"non indiqué"))}${kv("Langues",E(v.langues||"non indiquées")+(dbl(v)?`<small class="vx-dbl">${E(dbl(v))}</small>`:""))}${kv("Sous-titres",E(v.sous_titres_txt||"non annoncés"))}${kv("Taille et débit",E(v.taille_txt||"?")+(v.debit_txt?`<small class="vx-dbl">${E(v.debit_txt)} en moyenne</small>`:""))}</div>
    ${fiab(v)?`<div class="vx-fbs" style="margin:8px 4px 0">${fiab(v)}</div>`:""}${pq(v)?`<p class="vx-expl">${E(pq(v))}</p>`:""}
    <div class="d-groupe-t">Sur la box et la TV</div><div class="d-liste">${kv("Lecture",`<span class="${cp.niveau==="non"?"vx-refus":cp.niveau==="attention"?"vx-alerte":""}">${E(cp.court||"")}</span>`)}${notes?`<div class="vx-kv"><span>Détail</span><span>${notes}</span></div>`:""}</div>
    <details class="vx-detail"><summary>Tout le détail</summary><div class="d-liste">${kv("Codec",E([v.codec,v.bits?v.bits+" bits":""].filter(Boolean).join(" ")))}${kv("Tes règles",`<span class="${v.langue_niveau==="hors"?"vx-alerte":""}">${E(v.langue_txt||"")}</span>`)}${kv("Équipe",E(v.groupe))}${kv("Édition",E(v.edition))}${kv("Plateforme",E(v.service))}${kv("Score de la maison",v.score!=null?E(v.score):"")}${(v.rejets||[]).length?kv("Avis de la médiathèque",E(v.rejets.join(" "))):""}${kv("Provenance",E(v.provenance_txt))}</div>
    <div class="d-liste"><div class="vx-nom">${E(v.nom)}</div></div></details>`;
  c.onclick=ev=>{const b=ev.target.closest("[data-vx-a]");if(b)action(b.dataset.vxA,v,f,b)};
  c.scrollTop=0;if(!f.open)f.showModal();
}
async function action(a,v,f,b){
  const cle=VU.donnees.cle,box=f.querySelector(".vx-lien");
  if(a==="tel"||a==="tv"){
    b.disabled=true;const old=b.innerHTML;b.innerHTML=`${I("loader-circle")} Préparation…`;
    let r=await post("/w/versions/regarder",{cle,vid:v.id,ou:a==="tv"?"tv":"telephone"});
    if(r.confirmer&&await confirmerPage(r.message))r=await post("/w/versions/regarder",{cle,vid:v.id,ou:"tv",confirmer:true});
    b.disabled=false;b.innerHTML=old;
    if(r.perime){say(r.message,"err");return}
    if(!r.ok){say(r.message||"La lecture n'a pas démarré.","err");return}
    if(a==="tv"){say(r.message||"C'est lancé sur la TV.","ok");return}
    const abs=(window.absVlc?window.absVlc(r.lien):location.origin+r.lien),ios=/iPhone|iPad|iPod/.test(navigator.userAgent);   // pwa-vlc-20261222 : https de la maison -> http 8480 pour VLC / Infuse
    if(box)box.innerHTML=`<div class="vx-act">${ios?`<a class="vx-sec" href="vlc-x-callback://x-callback-url/stream?url=${encodeURIComponent(abs)}">${I("play")} Ouvrir dans VLC</a><a class="vx-sec" href="infuse://x-callback-url/play?url=${encodeURIComponent(abs)}">${I("play")} Ouvrir dans Infuse</a>`:`<a class="vx-sec" href="${E(r.lien)}" target="_blank" rel="noopener">${I("play")} Ouvrir le flux</a>`}<button type="button" class="vx-sec" data-vx-copier="${E(abs)}">Copier le lien</button></div><p class="vx-expl">Lien valable ${(r.valable_min||40)>=120?Math.round(r.valable_min/60)+" h":(r.valable_min||40)+" min"}${r.taille_txt?" · "+E(r.taille_txt):""} ; s'il ne s'ouvre pas : « Pourquoi ça n'a pas marché ? » dans « Sur ce téléphone ». Le navigateur ne lit pas toujours le 4K (MKV, Dolby Vision, TrueHD) : VLC ou Infuse le lisent.</p>`;
    box.onclick=ev=>{const c=ev.target.closest("[data-vx-copier]");if(c){const l=c.dataset.vxCopier;(navigator.clipboard?navigator.clipboard.writeText(l):Promise.reject()).then(()=>say("Lien copié","ok"),()=>prompt("Lien :",l))}   /* 29/12 : plus de « Lien copié » quand la copie est refusée */};
    return;
  }
  if(a==="prendre"){
    const garder=!!(f.querySelector("[data-vx-g]")||{}).checked;
    if(!await confirmerPage(`${v.perte&&v.perte.ligne?v.perte.ligne+"\n":"Ce que tu perdrais face à ta version n'est pas connu.\n"}Prendre « ${v.titre_court} » (${v.taille_txt}) pour ta médiathèque ? L'ancienne version reste en place jusqu'à l'arrivée et la vérification de la nouvelle.`))return;
    let r=await post("/w/versions/prendre",{cle,vid:v.id,garder});
    if(r.confirmer_disque){if(!await confirmerPage(r.message))return;r=await post("/w/versions/prendre",{cle,vid:v.id,garder,confirme_disque:true})}
    say(r.message||"",r.ok?"ok":"err");if(r.ok){f.close();charger(false)}return;
  }
  if(a==="prevenir"){const r=await post("/w/versions/prevenir",{cle,vid:v.id});say(r.message||"",r.ok?"ok":"err");return}
  if(a==="verifier"){b.disabled=true;const r=await post("/w/versions/verifier",{cle,vid:v.id});b.disabled=false;say(r.message||"",r.ok?"ok":"err");if(r.ok){v.cache=r.cache;f.close();detail(v);rendre()}}
}
window.versionsOuvrir=ouvrir;   // pour les essais et l'aide « Comment faire… »
})();
