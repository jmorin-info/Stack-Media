/* pwa-suite-20261224 : calendrier des sorties (demande expresse de jmorin du 25/12 ; maquette plan/maquettes-interface-20261225/calendrier.html).
   Un seul endroit pour « ce qui arrive », dans l'onglet Sorties de la barre du bas (lot 2 du 25/12) : Pour toi / Tout, Films / Séries,
   Agenda (par semaine) / Mois ; la séance de la semaine y a sa ligne ; « Tout voir » de « Bientôt » (accueil) y mène.
   Une sortie = une ligne de 84 px : le jour, l'affiche, le titre, l'état EN MOTS et pourquoi elle te concerne. Au toucher : une feuille
   avec les dates en phrases (pays, sens de la date, « prenable »), puis les actions : Demander, Me prévenir, Ma liste (route habituelle
   /w/action), Ajouter à mon agenda (un fichier d'agenda pour cette sortie, fabriqué dans la page) ; abonnement à tout l'agenda du profil
   (/w/sorties/agenda.ics). Données : GET /w/sorties (sorties_cal.py, lecture seule de /data/fonctions/calendrier.json).
   Rien sans données : l'ancien calendrier reste alors affiché. */
(function(){
const $=(s,r)=>(r||document).querySelector(s),$$=(s,r)=>[...(r||document).querySelectorAll(s)];
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const IC=(n,t)=>`<svg class="ic" width="${t||20}" height="${t||20}" aria-hidden="true" focusable="false"><use href="#i-${n}"/></svg>`;
const enf=()=>{try{return typeof enfants==="function"?enfants():document.body.classList.contains("enfants")}catch(e){return false}};
const ST=(k,v)=>{try{if(v===undefined)return localStorage.getItem("so-"+k);localStorage.setItem("so-"+k,v)}catch(e){return null}};
let D=null,QUI=ST("qui")||"toi",VUE=ST("vue")||"agenda",GEN=new Set((ST("gen")||"film,serie").split(",").filter(Boolean)),MOIS=null,JOUR=null,charge=0,EVT=null,IDS=[];
const OUV=new Set();   /* séries dépliées dans l'agenda */
if(!GEN.size)GEN=new Set(["film","serie"]);
document.head.insertAdjacentHTML("beforeend",`<style id="so-style">
#vue-calendrier.so-pret>section:not(#so-vue){display:none!important}
#so-vue{padding:0 0 24px}
#so-vue>h2{font-size:28px;font-weight:600;margin:8px 0 4px}
#so-vue .so-sous{margin:0 0 8px;font-size:14px;color:var(--t2)}
.so-outils{position:sticky;top:0;z-index:5;background:var(--s0);margin:0;padding:4px 0 8px;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.so-outils .sep{flex:1 1 100%;height:0}
.so-grp{display:flex;gap:8px}.so-vues{margin-left:auto}
.so-puce{min-height:44px;padding:0 16px;border-radius:999px;border:0;background:var(--s2);color:var(--t1);font-size:14px;font-weight:600}
.so-puce[aria-checked="true"],.so-puce[aria-pressed="true"]{background:var(--t1);color:var(--s0)}
#so-vue .so-puce[aria-checked="true"],#so-vue .so-puce[aria-pressed="true"]{background:var(--t1)!important;color:var(--s0)!important}
#so-compte{margin:0 0 0 auto;font-size:14px;color:var(--t2);font-variant-numeric:tabular-nums}
.so-sem{margin-top:24px}
.so-sem>h3{display:flex;align-items:baseline;gap:8px;margin:0 0 10px;font-size:20px;font-weight:600}.so-sem>h3 small{font-size:14px;font-weight:400;color:var(--t2);font-variant-numeric:tabular-nums}
.so-liste{list-style:none;margin:0;padding:0;display:grid;gap:1px;border-radius:12px;overflow:hidden}
.so-l{display:grid;grid-template-columns:48px 40px 1fr 20px;gap:12px;align-items:center;width:100%;min-height:84px;padding:10px 10px 10px 8px;background:var(--s1);border:0;color:var(--t1);text-align:left;font:inherit;transition:background-color .2s cubic-bezier(.4,0,.2,1)}
.so-l:active{background-color:var(--s3);transition-duration:0s}
.so-j{display:grid;place-items:center;width:48px;height:52px;border-radius:6px;background:var(--s2);font-size:12px;color:var(--t2);line-height:1.15;text-align:center}
.so-j b{display:block;font-size:20px;font-weight:600;color:var(--t1);font-variant-numeric:tabular-nums}
.so-j.auj{background:var(--t1);color:var(--s0)}.so-j.auj b{color:var(--s0)}
.so-aff{width:40px;height:60px;border-radius:4px;object-fit:cover;background:var(--s2)}
.so-c{min-width:0;display:grid;gap:3px}
.so-t{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.so-s{font-size:14px;color:var(--t2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.so-e{display:flex;flex-wrap:wrap;gap:4px 6px;align-items:center;margin:2px 0 0}
.so-p{display:inline-flex;align-items:center;gap:4px;min-height:24px;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:600;background:var(--s2);color:var(--t1)}
.so-p.ok{color:var(--ok)}html[data-theme="clair"] .so-p.ok{color:#145C33}
.so-e .pt{font-size:12px;color:var(--t2)}
.so-l>.ic{color:var(--t3)}
.so-s.so-num{white-space:normal}
.so-plus{display:flex;align-items:center;justify-content:flex-start;gap:6px;width:100%;min-height:44px;padding:0 10px 4px 120px;border:0;border-radius:0;background:var(--s1);color:var(--t2);font:inherit;font-size:14px;font-weight:600;text-align:left;cursor:pointer}
.so-plus .ic{flex:none;transition:transform .2s ease}.so-plus[aria-expanded="true"] .ic{transform:rotate(180deg)}
.so-plus:focus-visible{outline:2px solid var(--laiton);outline-offset:-2px}
.so-liste .so-suite{border-radius:0;margin-top:1px}.so-liste .so-suite[hidden]{display:none}
.so-mois-t{display:flex;align-items:center;gap:4px;margin-top:16px}.so-mois-t h3{flex:1;margin:0;font-size:20px;font-weight:600;text-transform:capitalize;text-align:center}
.so-ib{min-width:44px;min-height:44px;border:0;border-radius:999px;background:transparent;color:var(--t1);display:inline-grid;place-items:center}
.so-grille{display:grid;grid-template-columns:repeat(7,1fr);gap:2px;margin-top:8px}
.so-grille .js{font-size:12px;color:var(--t2);text-align:center;padding:4px 0}
.so-jr{display:flex;flex-direction:column;align-items:center;gap:4px;min-height:52px;min-width:0;padding-top:6px;border:0;border-radius:6px;background:transparent;font-size:14px;font-variant-numeric:tabular-nums;color:var(--t1)}
.so-jr.hors{color:var(--t3)}.so-jr.auj{box-shadow:inset 0 0 0 1px var(--t2)}
.so-jr[aria-pressed="true"]{background:var(--t1);color:var(--s0)}
.so-jr .mq{display:flex;gap:3px;height:6px}.so-jr .mq i{width:6px;height:6px;border-radius:50%;background:currentColor}.so-jr .mq i.a{background:transparent;box-shadow:inset 0 0 0 1px currentColor}
.so-leg{display:flex;gap:16px;font-size:12px;color:var(--t2);margin:10px 0 0}.so-leg span{display:inline-flex;align-items:center;gap:6px}
.so-leg i{width:6px;height:6px;border-radius:50%;background:var(--t1)}.so-leg i.a{background:transparent;box-shadow:inset 0 0 0 1px var(--t1)}
.so-vide{display:grid;justify-items:start;gap:8px;margin-top:32px;max-width:560px}.so-vide b{font-size:20px;font-weight:600}.so-vide p{margin:0;color:var(--t2)}
.so-vide .ic{width:40px;height:40px;color:var(--t2)}
.so-abo{display:flex;flex-wrap:wrap;gap:0 16px;margin-top:16px}.so-abo a{display:inline-flex;align-items:center;gap:8px;min-height:44px;font-size:14px;color:var(--t2);text-decoration:none}
.so-seance{display:flex;align-items:center;gap:12px;min-height:56px;margin:16px 0 0;padding:8px 12px;border-radius:12px;background:var(--s1);color:var(--t1);text-decoration:none}
.so-seance .l{flex:1;min-width:0}.so-seance small{display:block;font-size:12px;color:var(--t2)}.so-seance>.ic{color:var(--t2)}
.so-peu{margin:12px 0 0;font-size:16px}
.so-nv{margin-top:16px}.so-nv>h3{margin:0 0 8px;font-size:20px;font-weight:600}
.so-nv ul.so-rail{display:flex;gap:12px;overflow-x:auto;list-style:none;margin:0 -16px;padding:0 16px;scrollbar-width:none;scroll-snap-type:x proximity}
.so-nv ul.so-rail::-webkit-scrollbar{display:none}.so-nv ul.so-rail>li{flex:none;width:114px;scroll-snap-align:start}
@media(min-width:900px){.so-nv ul.so-rail{margin:0;padding:0}.so-nv ul.so-rail>li{width:148px}}
.so-nt{display:block;width:100%;min-height:44px;padding:0;border:0;background:none;color:inherit;text-align:left;font:inherit;cursor:pointer}
.so-nt .so-na{position:relative;display:block;aspect-ratio:2/3;border-radius:6px;overflow:hidden;background:var(--s2)}
.so-nt .so-na img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.so-nt small{display:block;margin-top:6px;font-size:12px;color:var(--t2);line-height:1.35;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.so-deg{position:absolute;inset:0;display:grid;place-items:end start;padding:8px;font-size:12px;font-weight:600;color:#F2EEE6;background:linear-gradient(160deg,hsl(var(--h) 35% 30%),hsl(var(--h) 30% 12%))}
span.so-aff.so-deg{position:relative;display:grid;place-items:center;padding:0;font-size:12px}
.so-mt{margin-top:12px}.so-mt summary{min-height:44px;display:flex;align-items:center;gap:8px;font-size:16px;font-weight:600;cursor:pointer}
.so-mt ul{list-style:none;margin:4px 0 0;padding:0;display:grid;gap:1px;border-radius:12px;overflow:hidden;background:var(--s3)}
.so-mt li button{display:block;width:100%;min-height:48px;padding:10px 12px;border:0;background:var(--s1);color:var(--t1);text-align:left;font:inherit;font-size:14px;cursor:pointer}
dialog#so-f .so-dates{display:grid;margin:12px 0 16px;border-radius:12px;overflow:hidden;background:var(--s3);gap:1px}
dialog#so-f .so-dates>div{display:grid;grid-template-columns:1fr auto;gap:4px 12px;align-items:baseline;padding:12px;background:var(--s2);font-size:14px}
dialog#so-f .so-dates dt{color:var(--t2)}dialog#so-f .so-dates dd{margin:0;font-weight:600;font-variant-numeric:tabular-nums;text-align:right}
dialog#so-f .so-dates small{grid-column:1/-1;font-size:12px;color:var(--t2)}
dialog#so-f .so-prim{width:100%;min-height:48px;border-radius:12px;border:0;font-size:16px;font-weight:600;display:inline-flex;align-items:center;justify-content:center;gap:8px;background:var(--laiton-fond,#D4A54A);color:var(--sur-laiton,#15100A);margin-bottom:12px}
dialog#so-f .so-act{display:grid;gap:1px;border-radius:12px;overflow:hidden;background:var(--s3)}
dialog#so-f .so-act>button,dialog#so-f .so-act>a{display:flex;align-items:center;gap:12px;min-height:56px;padding:8px 12px;background:var(--s2);border:0;color:var(--t1);width:100%;text-align:left;font:inherit;text-decoration:none}
dialog#so-f .so-act .l{flex:1}dialog#so-f .so-act small{display:block;font-size:12px;color:var(--t2)}
dialog#so-f .so-act [aria-checked="true"] .etat::after{content:"Oui";font-size:14px;font-weight:600}
dialog#so-f .so-act .ic{color:var(--t2)}
dialog#so-f .so-detail{margin:0 0 8px;font-size:14px;color:var(--t2)}
@media(min-width:900px){#so-vue{padding:0 0 32px}.so-outils{margin:0;padding:8px 0}.so-outils .sep{display:none}
  .so-mise{display:grid;grid-template-columns:minmax(0,420px) minmax(0,1fr);gap:0 48px;align-items:start}.so-mise .so-cal{position:sticky;top:72px}.so-agenda{max-width:720px}}
@media(prefers-reduced-motion:reduce){.so-l,.so-plus .ic{transition:none}}
</style>`);
const jourD=s=>{const [a,m,j]=String(s).split("-").map(Number);return new Date(a,m-1,j)};
const auj=()=>{const d=new Date();return new Date(d.getFullYear(),d.getMonth(),d.getDate())};
const memeJ=(a,b)=>a.getFullYear()===b.getFullYear()&&a.getMonth()===b.getMonth()&&a.getDate()===b.getDate();
const longue=d=>d.toLocaleDateString("fr-FR",{weekday:"long",day:"numeric",month:"long"});
const teinte=s=>{let h=0;for(const c of String(s))h=(h*31+c.charCodeAt(0))%360;return h};
const iniT=s=>String(s).split(/\s+/).filter(w=>/^[A-Za-zÀ-ÿ0-9]/.test(w)).slice(0,2).map(w=>w[0].toUpperCase()).join("");
/* « Nouveau chez toi » (nouveau.json, 7 jours) en tête : les arrivées d'abord, les montées de qualité regroupées et dépliables */
function nouveauH(){
  const N=D.nouveau||{},A=(N.arrives||[]).filter(genreOk),M=(N.montees||[]).filter(genreOk);if(!A.length&&!M.length)return "";
  const carte=(x,i,k)=>`<li><button type="button" class="so-nt" data-so-nv="${k}:${i}" aria-label="${esc(x.titre)}${x.phrase?" : "+esc(x.phrase):""}"><span class="so-na">${x.affiche?`<img src="${esc(x.affiche)}" alt="" loading="lazy" decoding="async" width="114" height="171">`:`<span class="so-deg" style="--h:${teinte(x.titre)}" aria-hidden="true">${esc(x.titre)}</span>`}</span><small>${esc(x.phrase||x.titre)}</small></button></li>`;
  return `<section class="so-nv" aria-label="Nouveau chez toi"><h3>Nouveau chez toi <small class="so-sous" style="font-weight:400">${A.length===1?"1 arrivée":A.length+" arrivées"} en 7 jours</small></h3>
    ${A.length?`<ul class="so-rail">${A.map((x,i)=>carte(x,i,"a")).join("")}</ul>`:""}
    ${M.length?`<details class="so-mt"><summary>${IC("circle-arrow-up",18)}${M.length===1?"1 titre amélioré cette semaine":M.length+" titres améliorés cette semaine"}</summary><ul>${M.map((x,i)=>`<li><button type="button" data-so-nv="m:${i}">${esc(x.phrase||x.titre)}</button></li>`).join("")}</ul></details>`:""}</section>`;
}
const genreOk=t=>GEN.has(t.genre==="tv"?"serie":"film");
/* épisodes : l'état et les numéros sont ceux de l'ÉPISODE (sorties_cal.episode), jamais ceux de la série entière */
const epi=i=>{const e=D.evenements[i];return e&&+e.e?e:null};
function numeros(ids){
  const S=new Map();ids.map(epi).filter(Boolean).forEach(e=>{const x=S.get(e.s)||{n:new Set(),fin:false};x.n.add(+e.e);x.fin=x.fin||e.fin===true;S.set(e.s,x)});
  return [...S].map(([s,x])=>{const n=[...x.n].sort((a,b)=>a-b),d=n[n.length-1],suivis=n.length>2&&d-n[0]===n.length-1;
    return `Saison ${s} · `+(n.length===1?"Épisode "+n[0]:"Épisodes "+(suivis?n[0]+" à "+d:n.slice(0,-1).join(", ")+" et "+d))+(x.fin?", fin de saison":"")}).join(" · ");
}
const nbEp=ids=>new Set(ids.map(epi).filter(Boolean).map(e=>e.s+":"+e.e)).size;
function etatDe(ids){
  const E=ids.map(epi).filter(Boolean);if(!E.length)return D.titres[D.evenements[ids[0]].cle];
  const ici=new Set(E.filter(e=>e.etat&&e.etat.code==="chez_toi").map(e=>e.s+":"+e.e)).size,n=nbEp(ids);
  return ici&&ici<n?{etat:{code:"",libelle:`${ici} sur ${n} chez toi`}}:E[0];
}
/* état en mots : celui de la station ; une sortie « chez toi » porte la coche */
function etat(t){const e=t.etat||{};if(!e.libelle)return "";return `<span class="so-p${e.code==="chez_toi"?" ok":""}">${e.code==="chez_toi"?IC("check",14):""}${esc(e.libelle||"")}</span>`}
/* dates (ia-autour-20261225) : « Repoussé au … » en pastille, date estimée dite clairement ; champs absents ou d'un autre type : rien */
const repTxt=t=>t&&t.repousse&&typeof t.repousse.libelle==="string"&&t.repousse.libelle?t.repousse.libelle:"";
function repousse(t){const l=repTxt(t);return l?`<span class="so-p">${IC("calendar-days",14)}${esc(l)}</span>`:""}
function ligne(id,ids){   /* ids : les épisodes d'une même série sortis le même jour (agenda) ; la vue Mois donne un événement à la fois */
  const g=Array.isArray(ids)&&epi(id)?ids:null,e=D.evenements[id],t=D.titres[e.cle];if(!t)return "";const d=jourD(e.date),a=memeJ(d,auj());
  const sous=(t.genre==="tv"?"Série":"Film")+(e.libelle?" · "+e.libelle:"")+(e.estime===true?" · date estimée":"")+((d-auj())/864e5>40?" · "+d.toLocaleDateString("fr-FR",{month:"long",year:"numeric"}):"");
  return `<li><button type="button" class="so-l" data-so-ev="${esc(id)}"${g?` data-so-ids="${esc(g.join(","))}"`:""} aria-haspopup="dialog">
    <span class="so-j${a?" auj":""}">${a?"auj.":d.toLocaleDateString("fr-FR",{weekday:"short"})}<b>${d.getDate()}</b></span>
    ${t.affiche?`<img class="so-aff" src="${esc(t.affiche)}" alt="" loading="lazy" decoding="async" width="40" height="60">`:`<span class="so-aff so-deg" style="--h:${teinte(t.titre)}" aria-hidden="true">${esc(iniT(t.titre))}</span>`}
    <span class="so-c"><span class="so-t">${esc(t.titre)}</span><span class="so-s${g?" so-num":""}">${esc(g?numeros(g):sous)}</span>
      <span class="so-e">${etat(etatDe(g||[id]))}${repousse(t)}${t.raison?`<span class="pt">${esc(t.raison)}</span>`:""}</span></span>${IC("chevron-right")}</button>`;
}
const seule=id=>ligne(id)+"</li>";
/* agenda : une ligne par série, au premier jour où elle sort ; le reste derrière « et 7 autres jusqu'au… » */
function grouper(S){
  const vues=new Map();
  return S.map(s=>{const l=[];s.jours.forEach(j=>{const jour=new Map();j.ev.forEach(i=>{
    const e=epi(i);if(!e){l.push({ids:[i],suite:[]});return}
    if(jour.has(e.cle)){jour.get(e.cle).push(i);return}
    const ids=[i];jour.set(e.cle,ids);const v=vues.get(e.cle);
    if(v)v.suite.push(ids);else{const x={ids,suite:[]};vues.set(e.cle,x);l.push(x)}})});
    return {id:s.id,libelle:s.libelle,lignes:l}}).filter(s=>s.lignes.length);
}
function serie(x,passe){
  const h=ligne(x.ids[0],x.ids);if(!x.suite.length)return h+"</li>";
  const n=nbEp(x.suite.flat()),e=D.evenements[x.suite[x.suite.length-1][0]],d=jourD(e.date),cle=(passe?"p-":"")+e.cle,ouv=OUV.has(cle);
  const le=(d.getDate()===1?"1er":d.getDate())+" "+d.toLocaleDateString("fr-FR",{month:"long"})+(d.getFullYear()!==auj().getFullYear()&&Math.abs(d-auj())>2e10?" "+d.getFullYear():"");
  return h+`<button type="button" class="so-plus" data-so-suite="${esc(cle)}" aria-expanded="${ouv}" aria-controls="so-s-${esc(cle)}"><span>et ${n} autre${n>1?"s":""} ${x.suite.length===1?"le":passe?"depuis le":"jusqu'au"} ${le}</span>${IC("chevron-down",18)}</button><ul class="so-liste so-suite" id="so-s-${esc(cle)}"${ouv?"":" hidden"}>${x.suite.map(ids=>ligne(ids[0],ids)+"</li>").join("")}</ul></li>`;
}
function sections(){
  const v=D.vues[QUI==="tout"?"tout":"pour_toi"]||{sections:[]};
  return v.sections.map(s=>({id:s.id,libelle:s.libelle,jours:s.jours.map(j=>({date:j.date,libelle:j.libelle,ev:j.evenements.filter(i=>{const e=D.evenements[i];return e&&D.titres[e.cle]&&genreOk(D.titres[e.cle])})})).filter(j=>j.ev.length)})).filter(s=>s.jours.length);
}
function agenda(S){
  const fut=grouper(S.filter(s=>s.id!=="passe")),pas=grouper(S.filter(s=>s.id==="passe").map(s=>({...s,jours:s.jours.slice().reverse()})))[0];
  let h=fut.map(s=>`<section class="so-sem" aria-label="${esc(s.libelle)}"><h3>${esc(s.libelle)} <small>${s.lignes.length}</small></h3><ul class="so-liste">${s.lignes.map(x=>serie(x)).join("")}</ul></section>`).join("");
  if(pas)h+=`<details class="so-sem"><summary style="min-height:44px;display:flex;align-items:center;font-size:16px;font-weight:600;cursor:pointer">${esc(pas.libelle)} · ${pas.lignes.length}</summary><ul class="so-liste" style="margin-top:8px">${pas.lignes.map(x=>serie(x,true)).join("")}</ul></details>`;
  return `<div class="so-agenda">${h}</div>`;
}
function mois(S){
  const tous=[];S.forEach(s=>s.jours.forEach(j=>j.ev.forEach(i=>tous.push(i))));
  const toi=new Set();(D.vues.pour_toi.sections||[]).forEach(s=>s.jours.forEach(j=>j.evenements.forEach(i=>toi.add(String(i)))));
  if(!MOIS)MOIS=new Date(auj().getFullYear(),auj().getMonth(),1);
  const a=MOIS.getFullYear(),m=MOIS.getMonth(),deb=new Date(a,m,1-((new Date(a,m,1).getDay()+6)%7));let c="";
  const du=d=>tous.filter(i=>memeJ(jourD(D.evenements[i].date),d));
  for(let i=0;i<42;i++){const d=new Date(deb.getFullYear(),deb.getMonth(),deb.getDate()+i);if(i>=35&&d.getMonth()!==m)break;
    const l=du(d),nt=l.filter(x=>toi.has(String(x))).length,sel=JOUR&&memeJ(JOUR,d);
    c+=`<button type="button" class="so-jr${d.getMonth()!==m?" hors":""}${memeJ(d,auj())?" auj":""}" data-so-jour="${d.getFullYear()}-${d.getMonth()+1}-${d.getDate()}" aria-pressed="${!!sel}" aria-label="${longue(d)}${memeJ(d,auj())?", aujourd'hui":""}, ${l.length?l.length+" sortie"+(l.length>1?"s":""):"rien"}">${d.getDate()}<span class="mq" aria-hidden="true">${"<i></i>".repeat(Math.min(nt,3))}${'<i class="a"></i>'.repeat(Math.min(l.length-nt,3-Math.min(nt,3)))}</span></button>`}
  const liste=JOUR?du(JOUR):tous.filter(i=>{const d=jourD(D.evenements[i].date);return d.getMonth()===m&&d.getFullYear()===a});
  return `<div class="so-mise"><section class="so-cal" aria-label="Calendrier du mois"><div class="so-mois-t"><button type="button" class="so-ib" data-so-mois="-1" aria-label="Mois précédent">${IC("chevron-left",22)}</button><h3 aria-live="polite">${MOIS.toLocaleDateString("fr-FR",{month:"long",year:"numeric"})}</h3><button type="button" class="so-ib" data-so-mois="1" aria-label="Mois suivant">${IC("chevron-right",22)}</button></div>
    <div class="so-grille">${["lun","mar","mer","jeu","ven","sam","dim"].map(j=>`<span class="js" aria-hidden="true">${j}</span>`).join("")}${c}</div>
    <p class="so-leg" aria-hidden="true"><span><i></i>te concerne</span><span><i class="a"></i>autre sortie</span></p></section>
    <section class="so-sem" aria-live="polite"><h3>${JOUR?longue(JOUR).replace(/^./,x=>x.toUpperCase()):"Tout le mois"} <small>${liste.length} sortie${liste.length>1?"s":""}</small></h3>
      ${liste.length?`<ul class="so-liste">${liste.map(seule).join("")}</ul>`:`<p class="so-sous">Rien ce jour-là.</p>`}</section></div>`;
}
function rendre(){
  const v=$("#vue-calendrier");if(!v||!D)return;
  let z=$("#so-vue");
  if(!z){z=document.createElement("section");z.id="so-vue";z.setAttribute("aria-labelledby","so-titre");v.prepend(z)}
  v.classList.add("so-pret");
  const S=sections(),avenir=S.filter(s=>s.id!=="passe"),AG=VUE==="mois"?null:grouper(avenir);   /* agenda : une série = une sortie, comme à l'écran */
  const n=AG?AG.reduce((x,s)=>x+s.lignes.length,0):avenir.reduce((x,s)=>x+s.jours.reduce((y,j)=>y+j.ev.length,0),0);
  const sem=AG?(AG.find(s=>s.id==="cette_semaine")||{lignes:[]}).lignes.length:(D.vues[QUI==="tout"?"tout":"pour_toi"]||{}).nb_cette_semaine;
  const corps=!n&&VUE==="agenda"?`<div class="so-vide">${IC("calendar-days",40)}<b>${QUI==="tout"?"Rien à venir":"Rien ne t'attend pour l'instant"}</b><p>${QUI==="tout"?"Aucune sortie dans les semaines qui viennent pour ce choix.":"Aucune sortie ne concerne tes séries, ta liste ou tes sagas dans les semaines qui viennent."}</p>${QUI==="tout"?"":`<button type="button" class="so-puce" data-so-tout>Voir toutes les sorties</button>`}</div>`+(S.length?agenda(S):""):VUE==="mois"?mois(S):agenda(S);
  const peu=D.enfant&&n>0&&n<=10?`<p class="so-peu">Peu de sorties pour les enfants en ce moment : ${n===1?"une seule à venir":n+" à venir"}.</p>`:"";
  z.innerHTML=`<h2 id="so-titre">Sorties</h2><p class="so-sous">Films et séries qui arrivent, en salle, en vidéo et à la télévision. Dates de Paris.</p>
    <div class="so-outils"><div class="so-grp" role="radiogroup" aria-label="Lesquelles">
      <button type="button" class="so-puce" role="radio" aria-checked="${QUI==="toi"}" data-so-qui="toi">Pour toi</button><button type="button" class="so-puce" role="radio" aria-checked="${QUI==="tout"}" data-so-qui="tout">Tout</button></div>
      <div class="so-grp so-vues" role="radiogroup" aria-label="Présentation">
      <button type="button" class="so-puce" role="radio" aria-checked="${VUE==="agenda"}" data-so-vue="agenda">Agenda</button><button type="button" class="so-puce" role="radio" aria-checked="${VUE==="mois"}" data-so-vue="mois">Mois</button></div>
      <span class="sep"></span>
      <div class="so-grp" role="group" aria-label="Genre"><button type="button" class="so-puce" aria-pressed="${GEN.has("film")}" data-so-gen="film">Films</button><button type="button" class="so-puce" aria-pressed="${GEN.has("serie")}" data-so-gen="serie">Séries</button></div>
      <p id="so-compte" role="status" aria-live="polite">${sem!=null&&(AG||GEN.size===2)?sem+" cette semaine · ":""}${n} à venir</p></div>
    ${peu}${nouveauH()}${corps}
    <a class="so-seance" href="/w/seance">${IC("clapperboard")}<span class="l">Séance de la semaine<small>Les bandes-annonces des sorties</small></span>${IC("chevron-right",18)}</a>
    ${enf()||D.enfant?"":`<p class="so-abo"><a href="${esc(lienPage(false,"/w/sorties/agenda.ics").replace(/^http:/,"webcal:"))}">${IC("calendar-days",18)}M'abonner à mes sorties dans l'agenda du téléphone</a><a href="/w/sorties/agenda.ics" download="sorties.ics">${IC("download",18)}Télécharger le fichier d'agenda</a></p>`}`;
}
/* ---------- feuille d'une sortie ---------- */
function feuilleSo(){let d=$("#so-f");if(d)return d;
  d=window.designFeuille?window.designFeuille("so-f",""):null;
  if(!d){d=document.createElement("dialog");d.id="so-f";d.innerHTML=`<div class="d-feuille-c"></div>`;document.body.appendChild(d)}
  return d}
function dateTxt(s){if(!s)return "pas encore annoncée";const d=jourD(s),n=Math.round((d-auj())/864e5);
  const t=d.toLocaleDateString("fr-FR",{weekday:Math.abs(n)<8?"long":undefined,day:"numeric",month:"short",year:d.getFullYear()!==auj().getFullYear()?"numeric":undefined});
  return n===0?"aujourd'hui":n===1?"demain":n===-1?"hier":t}
function ouvrir(id,origine,ids){
  const e=D.evenements[id],t=D.titres[e.cle];if(!t)return;EVT=id;IDS=ids||[id];const ep=epi(id)?numeros(IDS):"";
  const suite=ep&&/^(Dans ta liste, )?épisode \d+ le /i.test(t.pour_toi||"")?"":t.pour_toi;   /* « Épisode 1 le 6 janvier » n'a rien à dire sur un autre épisode */
  const dl=feuilleSo(),c=dl.querySelector(".d-feuille-c")||dl;
  const h=window.designFeuille?(window.designFeuille("so-f",t.titre),dl.querySelector("h3")):null;
  const A=t.actions||{},enfant=enf();
  const prim=t.etat&&t.etat.code==="chez_toi"?["film","Voir la fiche","fiche"]:A.demander&&!A.deja_demande?["plus","Demander","demander"]:null;
  c.innerHTML=`${h?"":`<h2 style="margin:0 0 4px;font-size:20px">${esc(t.titre)}</h2>`}<p class="so-detail">${t.genre==="tv"?"Série":"Film"}${t.annee?" · "+t.annee:""}${t.duree_min?" · "+Math.floor(t.duree_min/60)+" h "+String(t.duree_min%60).padStart(2,"0"):""}</p>
    <p class="so-e">${etat(etatDe(IDS))}${repousse(t)}${t.raison?`<span class="pt">${esc(t.raison)}</span>`:""}</p>${repTxt(t)&&typeof t.repousse.detail==="string"&&t.repousse.detail?`<p class="so-detail" style="margin-top:8px">${esc(t.repousse.detail)}</p>`:""}${t.video&&t.video.estimee===true?`<p class="so-detail" style="margin-top:8px"><b>Date estimée.</b> ${esc([t.video.phrase,t.video.explication].filter(x=>typeof x==="string"&&x).join(" "))}</p>`:""}${suite?`<p class="so-detail" style="margin-top:8px">${esc(suite)}</p>`:""}
    ${t.etat&&t.etat.detail?`<p class="so-detail" style="margin-top:8px">${esc(t.etat.detail)}</p>`:""}
    <dl class="so-dates">${ep?`<div><dt>${esc(ep)}</dt><dd>${esc(dateTxt(e.date))}</dd>${jourD(e.date)>=auj()&&(epi(id).etat||{}).code!=="chez_toi"&&e.phrase?`<small>${esc(e.phrase)}</small>`:""}</div>`:""}${(t.dates||[]).map(x=>`<div><dt>${esc(x.libelle)}</dt><dd>${esc(dateTxt(x.date))}</dd>${x.sens?`<small>${esc(x.sens)}</small>`:""}</div>`).join("")}${t.prenable&&t.prenable.phrase?`<div><dt>En bonne qualité</dt><dd>${esc(dateTxt(t.prenable.date))}</dd><small>${esc(t.prenable.phrase)}</small></div>`:""}</dl>
    ${A.deja_demande&&!t.pour_toi&&!(t.etat&&t.etat.code==="chez_toi")?`<p class="so-detail">Déjà demandé : il arrivera tout seul et tu seras prévenu.</p>`:""}
    ${prim&&!(enfant&&prim[2]==="demander")?`<button type="button" class="so-prim" data-so-prim="${prim[2]}">${IC(prim[0],18)}${prim[1]}</button>`:""}
    <div class="so-act">
      ${A.prevenir&&!A.deja_demande?`<button type="button" role="switch" aria-checked="${!!A.prevenu}" data-so-prev>${IC("bell")}<span class="l">Me prévenir<small>${t.genre==="tv"?"Dès que l'épisode est prêt chez toi":"Demandé tout seul dès qu'il est trouvable en vidéo"}</small></span><span class="etat"></span></button>`:""}
      ${enfant?"":`<button type="button" role="switch" aria-checked="${!!A.ma_liste}" data-so-liste>${IC("bookmark")}<span class="l">${A.ma_liste?"Dans Ma liste":"Ajouter à Ma liste"}</span><span class="etat"></span></button>`}
      ${(jourD(e.date)-auj())>=0?`<button type="button" data-so-ics>${IC("calendar-days")}<span class="l">Ajouter à mon agenda<small>Le ${jourD(e.date).toLocaleDateString("fr-FR",{day:"numeric",month:"long"})}, dans le calendrier du téléphone</small></span></button>`:""}
      ${prim&&prim[2]==="fiche"?"":`<button type="button" data-so-prim="fiche">${IC("info")}<span class="l">Voir la fiche</span>${IC("chevron-right",18)}</button>`}</div>`;
  if(!dl.open){dl.showModal();dl._so_origine=origine}
}
function icsUn(id){   /* un fichier d'agenda pour cette sortie, fabriqué dans la page, sans aucune requête */
  const e=D.evenements[id],t=D.titres[e.cle],d=jourD(e.date),f=x=>`${x.getFullYear()}${String(x.getMonth()+1).padStart(2,"0")}${String(x.getDate()).padStart(2,"0")}`,fin=new Date(d.getFullYear(),d.getMonth(),d.getDate()+1);
  const nett=s=>String(s).replace(/[\\;,]/g,m=>"\\"+m).replace(/\n/g," ");
  const txt=["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//Mediatheque//Sorties//FR","BEGIN:VEVENT","UID:"+e.cle+"-"+e.id+"@mediatheque","DTSTAMP:"+new Date().toISOString().replace(/[-:]/g,"").slice(0,15)+"Z",
    "DTSTART;VALUE=DATE:"+f(d),"DTEND;VALUE=DATE:"+f(fin),"SUMMARY:"+nett(t.titre+" ("+(epi(id)?numeros(IDS):e.libelle)+")"),"END:VEVENT","END:VCALENDAR"].join("\r\n");
  const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([txt],{type:"text/calendar"}));a.download="sortie.ics";document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),1500);
}
async function act(corps){
  try{const r=await fetch("/w/action",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},
    body:JSON.stringify(Object.assign({profil:typeof profil!=="undefined"?profil:"parent"},corps))});return await r.json()}catch(e){return {ok:false,message:"La station ne répond pas. Réessaie dans un instant."}}
}
const dire=t=>{if(typeof msg==="function")msg(t)};
document.addEventListener("click",async ev=>{
  let b;
  if(b=ev.target.closest("[data-so-qui]")){QUI=b.dataset.soQui;ST("qui",QUI);rendre();return}
  if(b=ev.target.closest("[data-so-vue]")){VUE=b.dataset.soVue;ST("vue",VUE);JOUR=null;rendre();return}
  if(b=ev.target.closest("[data-so-gen]")){const g=b.dataset.soGen;GEN.has(g)?GEN.size>1&&GEN.delete(g):GEN.add(g);ST("gen",[...GEN].join(","));rendre();return}
  if(b=ev.target.closest("[data-so-tout]")){QUI="tout";ST("qui",QUI);rendre();const x=$('[data-so-qui="tout"]');if(x)x.focus();return}
  if(b=ev.target.closest("[data-so-mois]")){MOIS=new Date(MOIS.getFullYear(),MOIS.getMonth()+ +b.dataset.soMois,1);JOUR=null;rendre();const x=$(`[data-so-mois="${b.dataset.soMois}"]`);if(x)x.focus();return}
  if(b=ev.target.closest("[data-so-jour]")){const [a,m,j]=b.dataset.soJour.split("-").map(Number),d=new Date(a,m-1,j);JOUR=JOUR&&memeJ(JOUR,d)?null:d;rendre();const x=$(`[data-so-jour="${b.dataset.soJour}"]`);if(x)x.focus({preventScroll:true});return}
  if(b=ev.target.closest("[data-so-suite]")){const o=b.getAttribute("aria-expanded")!=="true",u=b.nextElementSibling;b.setAttribute("aria-expanded",String(o));if(u)u.hidden=!o;OUV[o?"add":"delete"](b.dataset.soSuite);return}
  if(b=ev.target.closest("[data-so-ev]")){ouvrir(b.dataset.soEv,b,b.dataset.soIds?b.dataset.soIds.split(","):null);return}
  if(b=ev.target.closest("[data-so-nv]")){const [k,i]=b.dataset.soNv.split(":"),N=D.nouveau||{},L=(k==="a"?N.arrives:N.montees||[]).filter(genreOk),x=L&&L[+i];
    if(x&&typeof ouvrirFiche==="function")ouvrirFiche({type:x.genre==="tv"?"tv":"movie",tmdb:+x.tmdb,titre:x.titre,poster:x.affiche||""});return}
  if(!EVT||!D)return;
  const e=D.evenements[EVT],t=e&&D.titres[e.cle];if(!t)return;
  const typ=t.genre==="tv"?"tv":"movie";
  if(b=ev.target.closest("[data-so-ics]")){icsUn(EVT);dire("Fichier d'agenda créé : ouvre-le pour l'ajouter à ton calendrier.");return}
  if(b=ev.target.closest("[data-so-liste]")){const on=b.getAttribute("aria-checked")!=="true";b.disabled=true;
    const r=await act({action:on?"liste_ajouter":"liste_retirer",type:typ,tmdb:+t.tmdb});b.disabled=false;
    if(r.ok){t.actions.ma_liste=on;b.setAttribute("aria-checked",on);b.querySelector(".l").textContent=on?"Dans Ma liste":"Ajouter à Ma liste";dire(on?"Ajouté à ta liste.":"Retiré de ta liste.")}else dire(r.message||"Impossible pour l'instant.");return}
  if(b=ev.target.closest("[data-so-prev]")){if(b.getAttribute("aria-checked")==="true"){dire("Déjà noté : tu seras prévenu.");return}b.disabled=true;
    const r=await act({action:"prevenir",type:typ,tmdb:+t.tmdb});b.disabled=false;
    if(r.ok){t.actions.prevenu=true;b.setAttribute("aria-checked","true");dire("Tu seras prévenu.")}else dire(r.message||"Impossible pour l'instant.");return}
  if(b=ev.target.closest("[data-so-prim]")){const k=b.dataset.soPrim;
    if(k==="fiche"){const d=$("#so-f");if(d&&d.open)d.close();if(typeof ouvrirFiche==="function")ouvrirFiche({type:typ,tmdb:+t.tmdb,titre:t.titre,annee:t.annee,poster:t.affiche||""});return}
    if(k==="demander"){const ok=window.confirmerFeuille?await window.confirmerFeuille("Demander",`« ${t.titre} » sera ajouté à la médiathèque de la maison.`,"Demander"):true;if(!ok)return;
      b.disabled=true;const r=await act({action:"demander",type:typ,tmdb:+t.tmdb});
      if(r.ok){t.actions.deja_demande=true;dire(r.message||"C'est demandé.");ouvrir(EVT,null,IDS)}else{b.disabled=false;dire(r.message||"Demande impossible pour l'instant.")}}
  }
});
async function charger(force){
  if(!force&&D&&Date.now()-charge<300000)return rendre();
  try{const r=await fetch("/w/sorties",{credentials:"same-origin"});const x=await r.json();if(x&&x.ok){D=x;charge=Date.now();rendre()}else if(!D){const v=$("#vue-calendrier");if(v)v.classList.remove("so-pret")}}
  catch(e){}
}
{const v=$("#vue-calendrier");if(v){new MutationObserver(()=>{if(!v.hidden)charger()}).observe(v,{attributes:true,attributeFilter:["hidden"]});if(!v.hidden)charger()}}
window.sortiesCal=()=>D;
/* « Tout voir » de « Bientôt » (accueil) mène ici ; la séance de la semaine n'est plus rangée sous « Plus » (elle est dans Sorties) */
document.addEventListener("click",e=>{const b=e.target.closest('[data-plus="bientot"]');if(!b)return;e.preventDefault();e.stopImmediatePropagation();
  const a=document.querySelector('nav.vues a[data-v="calendrier"]');if(a)a.click();scrollTo({top:0})},true);
document.head.insertAdjacentHTML("beforeend",`<style>#menu-plus #seance{display:none!important}</style>`);
})();
