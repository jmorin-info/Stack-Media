/* Page « Mes demandes » : choix « Regarder maintenant » / « Télécharger », épisodes et saisons, tailles et provenance A/H
   (19/12/2026, chantier portails-20261219 ; module serveur options.py). Chargé après le script principal de page.html, dont il
   réutilise les fonctions ($, esc, j, msg, garder, CARTES, profil, VUE, chargerVue) et enrichit ficheTMDb et les rendus de listes. */
"use strict";
(function(){
const PROV={A:"Lu en streaming",H:"Sur un disque de la maison","A+H":"En partie en streaming, en partie sur le disque"};
const css=`
.pv{display:inline-flex;align-items:center;justify-content:center;min-width:20px;height:20px;padding:0 4px;border-radius:6px;font:800 .7rem/1 system-ui,sans-serif;color:#fff;letter-spacing:0;vertical-align:middle;border:1px solid #ffffff55}
.pv.A{background:#0f6b80}.pv.H{background:#7a5a1e}.pv.AH{background:linear-gradient(90deg,#0f6b80 50%,#7a5a1e 50%)}
.tuile .pv{position:absolute;right:6px;bottom:8px}
.tl{white-space:nowrap;font-weight:600;color:var(--txt)}
#l-recents.rangee{grid-auto-columns:184px}
.choix{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:10px 0 4px}
@media(max-width:600px){.choix{grid-template-columns:1fr}}
.opt{background:var(--card2);border:1px solid var(--line);border-radius:14px;padding:12px;display:flex;flex-direction:column;gap:6px}
.opt.reco{border-color:var(--accent)}
.opt h4{margin:0;font-size:1rem;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.opt h4 small{flex-basis:100%;font-weight:400;color:var(--dim);font-size:12px;margin-top:-2px}
.opt .q{font-weight:650;font-variant-numeric:tabular-nums}
.opt .n{color:var(--dim);font-size:14px}
.opt label{display:flex;gap:8px;align-items:flex-start;font-size:14px;padding:6px;border-radius:9px;border:1px solid var(--line);cursor:pointer}
.opt label:has(input:checked){border-color:var(--accent);background:color-mix(in srgb,var(--accent) 10%,transparent)}
.opt input{margin-top:3px;accent-color:var(--accent)}
.opt button{width:100%}
.opt.rien{grid-column:1/-1}
.eps{margin:6px 0}
.saisons{display:flex;gap:6px;overflow-x:auto;padding:2px 0 8px;scrollbar-width:none}
.saisons button{flex:none;min-height:36px;padding:4px 12px;border-radius:999px;font-size:14px}
.saisons button[aria-pressed="true"]{background:var(--txt);color:var(--bg)}
.ep{display:grid;grid-template-columns:auto 1fr auto;gap:4px 10px;align-items:center;padding:8px 0;border-top:1px solid var(--line)}
.ep .no{font-weight:800;color:var(--dim);font-variant-numeric:tabular-nums;min-width:34px}
.ep .tt{min-width:0;background:none;border:0;padding:0;text-align:left;color:inherit;min-height:0;font:inherit;cursor:pointer}
.ep-det{color:var(--dim);font-size:14px;padding:0 0 8px 44px}
.ep .tt b{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;font-weight:600;overflow:hidden;overflow-wrap:anywhere}
.choix{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}@media(max-width:600px){.choix{grid-template-columns:minmax(0,1fr)}}
.opt{min-width:0}.opt .q,.opt .n,.ep-det{overflow-wrap:anywhere}
.aud summary{cursor:pointer;list-style:none;display:inline}.aud summary::-webkit-details-marker{display:none}
.aud summary .plus-l{color:var(--accent);white-space:nowrap}.aud[open] summary .plus-l{display:none}
.aud .tout{display:block;margin-top:2px}
.aud .sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.ep .tt span{color:var(--dim);font-size:12px}
.ep .bt{display:flex;gap:6px}
.ep .bt button{min-height:40px;min-width:44px;padding:4px 10px;font-size:14px}
.ep .ok{color:var(--ok);font-size:14px}
/* lot 8 : petit téléphone (360 px) : avec 3 boutons ou plus, les boutons passent sous le titre (avant : titre écrasé, « Lazaru s,… ») */
@media(max-width:380px){.ep:has(.bt>button:nth-child(3)){grid-template-columns:auto minmax(0,1fr)}.ep:has(.bt>button:nth-child(3)) .bt{grid-column:2;flex-wrap:wrap}}
.lecture{display:flex;flex-direction:column;gap:8px}
.lecture .boutons{display:flex;flex-wrap:wrap;gap:8px}.lecture .boutons>*{flex:1 1 auto}
.vers{border:1px solid var(--line);border-radius:10px;padding:0}.vers>summary{list-style:none;cursor:pointer;display:flex;flex-direction:column;gap:2px;padding:8px 10px;min-height:44px}
.vers>summary::-webkit-details-marker{display:none}.vers .vers-choix{display:flex;flex-direction:column;gap:2px}.vers .vers-choix .n{font-size:12px}
.vers .vers-plus{color:var(--accent);font-size:14px;font-weight:600;display:inline-flex;align-items:center;gap:4px;margin-top:2px}.vers .vers-plus .ic{width:16px;height:16px;transition:transform .15s}
.vers[open] .vers-plus .ic{transform:rotate(180deg)}.vers[open]>summary{border-bottom:1px solid var(--line)}.vers label{margin:6px 8px}.vers label:last-child{margin-bottom:8px}
.legende-pv{color:var(--dim);font-size:12px;display:flex;gap:6px 14px;flex-wrap:wrap;margin:6px 0 10px}.legende-pv>span{display:inline-flex;gap:6px;align-items:center}
`;
const st=document.createElement("style");st.textContent=css;document.head.appendChild(st);

const pvBadge=p=>p?`<span class="pv ${p==="A+H"?"AH":p}" title="${esc(PROV[p]||"")}" aria-label="${esc(PROV[p]||"")}" role="img">${p==="A+H"?"A·H":p}</span>`:"";
window.pvBadge=pvBadge;
const legende=`<div class="legende-pv" aria-label="Légende de la provenance"><span>${pvBadge("A")} En streaming</span><span>${pvBadge("H")} Disque dur</span></div>`;   // lot 6 : une seule ligne sur téléphone (détail au survol de chaque pastille)
let OPT=null,suivi=null;
window.optFiche=()=>OPT;   // pwa-design-20261223b : état de la fiche, lu par design.js (bouton principal)
const confirmer=(t,x,b)=>window.confirmerFeuille?window.confirmerFeuille(t,x,b):Promise.resolve(confirm(x));   // pwa-design-20261223b : feuille de la page

async function action(corps,b){
  if(b)b.disabled=true;
  try{
    const r=await fetch("/w/action",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(Object.assign({profil},corps))});
    const d=await r.json();msg(d.message||"Fait.");if(b)b.disabled=!!d.ok;return d;
  }catch(e){msg("Échec : service injoignable");if(b)b.disabled=false;return {ok:false}}
}

/* choix de format (02/01) : « Chercher une meilleure qualité » demande l'original (par défaut, comportement habituel), la 4K ou le 1080p.
   Résout « original », « 2160p », « 1080p » ; null si annulé. Sans la feuille de la page : confirm() et « original ». */
const FORMATS_AMEL=[["original","Meilleure qualité (original)","La meilleure version disponible, comme d'habitude."],["2160p","4K (2160p)","Seulement les versions en 2160p."],["1080p","1080p","Seulement les versions en 1080p."]];
function choisirFormat(nom){
  const texte="Chercher une meilleure qualité pour « "+nom+" » ? La version actuelle reste jusqu'à l'arrivée de la nouvelle.";
  if(typeof feuille!=="function")return Promise.resolve(confirm(texte)?"original":null);
  return new Promise(res=>{
    const dl=feuille("d-conf","Meilleure qualité");const c=dl.querySelector(".d-feuille-c");let fini=false;
    c.innerHTML=`<p></p><fieldset style="border:0;margin:0 0 16px;padding:0"><legend style="font-size:14px;margin:0 0 8px;color:var(--t2)">Format à chercher</legend>${FORMATS_AMEL.map(([v,l,d],i)=>`<label style="display:flex;gap:10px;align-items:flex-start;margin:0 0 10px;font-size:16px"><input type="radio" name="amelformat" value="${v}" ${i===0?"checked":""}><span><b>${l}</b><br><span style="color:var(--t2);font-size:14px">${d}</span></span></label>`).join("")}</fieldset><div class="d-conf-bts"><button type="button" class="d-conf-ok">Chercher</button><button type="button" class="d-conf-non">Annuler</button></div>`;
    c.querySelector("p").textContent=texte;
    const surClose=()=>{if(dl.hasAttribute("open"))return;fin(null)};
    const fin=v=>{if(fini)return;fini=true;dl.removeEventListener("close",surClose);if(dl.open)dl.close();res(v)};
    c.querySelector(".d-conf-ok").onclick=()=>{const r=c.querySelector('input[name="amelformat"]:checked');fin(r?r.value:"original")};
    c.querySelector(".d-conf-non").onclick=()=>fin(null);
    dl.addEventListener("close",surClose);
    try{dl.showModal()}catch(e){fini=true;typeof msg==="function"&&msg("La confirmation n'a pas pu s'ouvrir : touche encore une fois.","err");res(null)}
  });
}

/* ---------- carte d'options (film) ---------- */
const resumeVersion=x=>`<b class="q">${esc(x.qualite||"?")}</b><span class="n">${x.recommande?"meilleure qualité · ":""}${x.mode==="rapide"?"démarrage rapide · ":""}${esc(x.langue_txt||"")}</span>`;
document.addEventListener("change",e=>{const r=e.target;if(r.name!=="oreg")return;const d=r.closest("details.vers"),O=OPT&&OPT.d&&OPT.d.regarder&&OPT.d.regarder.options,x=O&&O[+r.value];
  if(d&&x){d.querySelector(".vers-choix").innerHTML=resumeVersion(x);d.open=false}});
function carteRegarder(o,R){
  if(!R)return "";
  if(!R.possible)return "";
  const ops=R.options||[];
  /* lot 8 : plusieurs versions = une ligne (la version choisie) + « N autres versions » repliées ; avant : une carte haute par version (~370 px pour 3) */
  const tousEst=ops.every(x=>x.estime);
  const liste=ops.length>1?`<details class="vers"><summary><span class="vers-choix">${resumeVersion(ops[0])}</span><span class="vers-plus">${ic("chevron-down")} ${ops.length-1} autre${ops.length>2?"s":""} version${ops.length>2?"s":""}</span></summary>
    ${ops.map((x,i)=>`<label><input type="radio" name="oreg" value="${i}" ${i===0?"checked":""}><span><b>${esc(x.qualite||"?")}</b>${x.recommande?" · meilleure qualité":""}${x.mode==="rapide"?" · démarrage rapide":""}<br><span class="n">${esc(x.langue_txt||"")}${x.estime&&!tousEst?" · estimation":""}</span></span></label>`).join("")}</details>
    ${tousEst?`<div class="n">Tailles et qualités : estimation (vérification de la nuit).</div>`:""}`:
    ops.length?`<div class="q">${esc(ops[0].qualite||"")}</div><div class="n">${esc(ops[0].langue_txt||"")}${ops[0].estime?" · estimation":""}</div>`:`<div class="n">${esc(R.raison||"La meilleure version en cache sera cherchée au clic.")}</div>`;
  return `<div class="opt reco" id="o-reg"><h4>${ic("play","l")} Regarder en streaming ${pvBadge("A")}<small>rien n'est copié sur le disque</small></h4>${liste}
    ${R.allegees_ecartees?`<div class="n">${+R.allegees_ecartees} version${R.allegees_ecartees>1?"s":""} allégée${R.allegees_ecartees>1?"s":""} écartée${R.allegees_ecartees>1?"s":""} : toujours l'original.</div>`:""}
    <button class="prim" data-o="regarder">${ic("play")} Regarder en streaming</button><div class="lecture" id="o-lecture"></div></div>`;   /* lot F (A1) */
}
/* lot 7 : pistes audio résumées par langue, sans doublons (« Audio : français, anglais, allemand +9 »), détail au toucher */
const LG={fre:"français",fra:"français",fr:"français",french:"français",eng:"anglais",en:"anglais",english:"anglais",ger:"allemand",deu:"allemand",de:"allemand",german:"allemand",
 spa:"espagnol",es:"espagnol",spanish:"espagnol",ita:"italien",it:"italien",italian:"italien",por:"portugais",pt:"portugais",portuguese:"portugais",jpn:"japonais",ja:"japonais",japanese:"japonais",
 kor:"coréen",ko:"coréen",korean:"coréen",chi:"chinois",zho:"chinois",zh:"chinois",chinese:"chinois",cmn:"mandarin",yue:"cantonais",rus:"russe",ru:"russe",russian:"russe",pol:"polonais",pl:"polonais",polish:"polonais",
 hun:"hongrois",hu:"hongrois",hungarian:"hongrois",cze:"tchèque",ces:"tchèque",cs:"tchèque",czech:"tchèque",slo:"slovaque",slk:"slovaque",dut:"néerlandais",nld:"néerlandais",nl:"néerlandais",dutch:"néerlandais",
 swe:"suédois",sv:"suédois",swedish:"suédois",nor:"norvégien",nob:"norvégien",no:"norvégien",norwegian:"norvégien",dan:"danois",da:"danois",danish:"danois",fin:"finnois",fi:"finnois",finnish:"finnois",
 tur:"turc",tr:"turc",turkish:"turc",ara:"arabe",ar:"arabe",arabic:"arabe",heb:"hébreu",he:"hébreu",hebrew:"hébreu",hin:"hindi",hi:"hindi",hindi:"hindi",tha:"thaï",th:"thaï",thai:"thaï",
 ukr:"ukrainien",uk:"ukrainien",ukrainian:"ukrainien",gre:"grec",ell:"grec",el:"grec",greek:"grec",rum:"roumain",ron:"roumain",ro:"roumain",romanian:"roumain",bul:"bulgare",bg:"bulgare",bulgarian:"bulgare",
 hrv:"croate",hr:"croate",croatian:"croate",srp:"serbe",sr:"serbe",serbian:"serbe",slv:"slovène",sl:"slovène",slovenian:"slovène",est:"estonien",lav:"letton",lit:"lituanien",
 ind:"indonésien",id:"indonésien",indonesian:"indonésien",may:"malais",msa:"malais",vie:"vietnamien",vi:"vietnamien",vietnamese:"vietnamien",tam:"tamoul",tel:"télougou",cat:"catalan",catalan:"catalan",
 baq:"basque",eus:"basque",glg:"galicien",ice:"islandais",isl:"islandais",per:"persan",fas:"persan",und:"non précisée",unknown:"non précisée"};
function langues(s){   // -> [[nom, nombre de pistes], …] : français puis anglais en tête, puis ordre d'apparition
  const m=new Map();
  for(const x of String(s||"").split(/[\/,|]+/)){const k=x.trim();if(!k)continue;const n=LG[k.toLowerCase()]||k;m.set(n,(m.get(n)||0)+1)}
  const r=[...m];const rang=n=>n==="français"?0:n==="anglais"?1:2;
  return r.map((x,i)=>[x,i]).sort((a,b)=>rang(a[0][0])-rang(b[0][0])||a[1]-b[1]).map(x=>x[0]);
}
function audioTxt(s,detail){
  const L=langues(s);if(!L.length)return "";
  const noms=L.map(x=>esc(x[0]));
  if(detail||L.length<=3)return "Audio : "+noms.join(", ");
  const tout=L.map(x=>esc(x[0])+(x[1]>1?` (${x[1]} pistes)`:"")).join(", ");
  return `<details class="aud"><summary>Audio : ${noms.slice(0,3).join(", ")} <span class="plus-l" aria-hidden="true">+${L.length-3}</span><span class="sr">, et ${L.length-3} autres langues (toucher pour la liste)</span></summary><span class="tout">${tout}</span></details>`;
}
window.audioTxt=audioTxt;
function ameliorationEtat(a){   /* versions-choix-complet-20270102 : état du ticket « meilleure qualité » sous le bouton ; rien sans ticket */
  const p=Math.max(0,Math.min(100,+a.progres||0));
  return `<div class="n" data-o-amel role="status">${esc(a.etat||"")}${a.en_cours&&p?` · ${p} %`:""}</div>${a.en_cours&&p?`<div class="barre"><i style="width:${p}%"></i></div>`:""}`;
}
function carteTele(o,T,code){
  if(!T)return "";
  if(T.present){const f=T.fichier||{};return `<div class="opt"><h4>${ic("check","l")} Dans ta médiathèque ${pvBadge(f.provenance)}</h4><div class="q">${esc(f.qualite||"").replace(/ (Go|Mo|To)\b/g,"&nbsp;$1")}</div>${f.langues?`<div class="n">${audioTxt(f.langues)}</div>`:""}${f.st_alerte?`<div class="n st-alerte">${esc(f.st_alerte)}</div>`:""}
    ${T.ameliorer&&o.id!=null?`<button data-o="ameliorer"${T.amelioration&&T.amelioration.en_cours?" disabled":""}>${ic("circle-arrow-up")} Chercher une meilleure qualité</button>`:""}${T.ameliorer&&T.amelioration?ameliorationEtat(T.amelioration):""}</div>`}
  if(T.en_cours)return `<div class="opt"><h4>${ic("hourglass","l")} Demandé</h4><div class="q">${esc(T.message||"")}${T.progres?` · ${+T.progres} %`:""}</div>${T.progres?`<div class="barre"><i style="width:${+T.progres}%"></i></div>`:""}${T.relancer?`<button data-o="telecharger">Relancer la recherche</button>`:""}</div>`;
  if(T.possible){const x=(T.options||[])[0];return `<div class="opt"><h4>${ic("download","l")} Télécharger ${pvBadge("H")}<small>copie sur le disque de la maison${x&&x.taille_txt?" · "+esc(x.taille_txt):""}</small></h4>${x?`<div class="q">${esc(x.qualite||"")}</div><div class="n">${esc(x.langue_txt||"")}</div>`:""}<div class="n">${esc(T.message||"")}</div><button data-o="telecharger">${ic("download")} Télécharger${x&&x.taille_txt?" ("+esc(x.taille_txt)+")":""}</button></div>`}
  if(T.surveiller)return `<div class="opt rien"><h4>${ic("bell","l")} Pas encore disponible</h4><div class="n">${esc(T.message||"")}</div><button class="prim" data-o="prevenir">${ic("bell")} Me prévenir et télécharger dès que possible</button></div>`;
  return "";
}

/* ---------- séries : saisons et épisodes ---------- */
const sansRetrait=()=>profil==="enfants"||document.body.classList.contains("enfants");   /* remédiation 27/12 : pas d'annulation en profil Enfants */
/* design-20261222 : vocabulaire unique : « Demander » = ajouter à la médiathèque ; « Télécharger » = sur ce téléphone (mobile.js) */
function blocSerie(o,d){
  window.ST_ALERTES={};(d.episodes||[]).forEach(e=>{if(e.fichier&&e.fichier.st_alerte)window.ST_ALERTES[e.e]=e.fichier.st_alerte});
  /* pwa-suite-20261224 : l'onglet dit seulement « Saison N » ; le compte (vus, chez toi) est dit une fois, sous les onglets (vus.js) */
  const sais=(d.saisons||[]).map(s=>`<button type="button" data-saison="${s.n}" aria-pressed="${s.n===d.saison}">Saison ${s.n}</button>`).join("");
  const sc=(d.saisons||[]).find(s=>s.n===d.saison),part=sc&&sc.episodes&&sc.fichiers&&sc.fichiers<sc.episodes?`<p class="detail d-sinfo">${sc.fichiers} épisode${sc.fichiers>1?"s":""} sur ${sc.episodes} chez toi</p>`:"";
  const eps=(d.episodes||[]).map(e=>{
    const f=e.fichier,r=e.regarder&&e.regarder.option;
    let etat,bt="";
    if(f)etat=`<span class="ok">${ic("check")} ${esc(f.qualite||"")}</span> ${pvBadge(f.provenance)}${f.st_alerte?` <span class="st-alerte">Sans sous-titres FR</span>`:""}`;
    else if(!e.diffuse)etat=`<span>${e.date_fr?"Diffusion le "+esc(e.date_fr):"Date inconnue"}</span>`;
    else if(e.telecharger&&e.telecharger.en_attente)etat=`<span>En attente de téléchargement</span>`;
    else etat=r?`<span>Streaming : ${esc(r.qualite||"")}</span>`:`<span>${e.date_fr?"Diffusé le "+esc(e.date_fr):""}</span>`;
    if(e.diffuse)bt+=`<button data-o="regarder-ep" data-e="${e.e}" title="Regarder maintenant (streaming)" aria-label="Regarder l'épisode ${e.e} maintenant">${ic("play")}</button>`;
    if(e.telecharger&&e.telecharger.possible&&!e.telecharger.en_attente)bt+=`<button data-o="telecharger-ep" data-e="${e.e}" title="Demander cet épisode (ajouté à la médiathèque)" aria-label="Demander l'épisode ${e.e}">${ic("plus")}</button>`;
    if(e.surveille&&!f&&!d.trident&&!sansRetrait())bt+=`<button data-o="retirer-ep" data-e="${e.e}" title="Ne plus attendre cet épisode" aria-label="Ne plus attendre l'épisode ${e.e}">${ic("x")}</button>`;   /* remédiation 27/12 : retirer un épisode en attente */
    else if(!e.diffuse&&!e.surveille&&!d.trident)bt+=`<button data-o="telecharger-ep" data-e="${e.e}" title="Surveiller : téléchargement à la diffusion" aria-label="Surveiller l'épisode ${e.e}">${ic("bell")}</button>`;
    const det=[e.date_fr?(e.diffuse?"Diffusé le ":"Diffusion le ")+esc(e.date_fr):"",f&&f.langues?`<span class="ep-aud">${audioTxt(f.langues,true)}</span>`:"",f&&f.st_alerte?`<b class="st-alerte">${esc(f.st_alerte)}</b>`:"",e.resume?esc(e.resume):""].filter(Boolean).join("<br>");
    return `<div class="ep" data-ep="${e.e}"${f&&e.eid?` data-eid="${+e.eid}"`:""}><span class="no">E${String(e.e).padStart(2,"0")}</span><button type="button" class="tt" data-detail="${e.e}" aria-expanded="false"><b>${esc(e.titre||"Épisode "+e.e)}</b>${etat}</button><span class="bt">${bt}</span></div><div class="ep-det" id="det-${e.e}" hidden>${det||"Pas de détail."}</div><div class="lecture" id="lec-${e.e}"></div>`}).join("");
  const ts=d.telecharger_saison||{};
  const att=d.trident||sansRetrait()?0:(d.episodes||[]).filter(e=>e.surveille&&!e.fichier).length;   /* remédiation 27/12 : épisodes encore attendus de la saison affichée */
  const ref=(d.reference_qualite||[])[0];
  return `<div class="bloc eps"><h4>Saisons et épisodes${d.taille_totale&&!document.body.classList.contains("enfants")?` · ${esc(d.taille_totale)} chez toi`:""}</h4>
    <div class="saisons" role="group" aria-label="Saisons">${sais}</div>${part}
    ${d.message?`<p class="n detail">${esc(d.message)}</p>`:""}
    ${ts.possible?`<button class="prim" data-o="telecharger-saison" style="width:100%;margin:4px 0 6px">${ic("plus")} Demander la saison ${d.saison} (${ts.manquants} épisode${ts.manquants>1?"s":""})</button>`:""}
    ${att?`<button type="button" data-o="retirer-saison" data-n="${att}" style="width:100%;margin:4px 0 6px">${ic("x")} Ne plus attendre la saison ${d.saison}</button>`:""}
    ${ref?`<p class="detail">Qualité de référence de la série : ${esc(ref.qualite)} · ${esc(ref.langue_txt||"")}</p>`:""}
    ${eps||`<p class="detail">Aucun épisode connu.</p>`}</div>`;
}

/* ---------- rendu du bloc dans la fiche ---------- */
let seqO=0;   // pwa-bugs-20261222 : seule la dernière demande compte (saisons touchées vite, fiche changée pendant le chargement)
/* 02/01/2027 (retour du propriétaire : options « parfois pas présentes » sur l'iPhone) : /w/options raté alors que la fiche n'a encore aucune option ->
   quatre nouveaux essais espacés, puis arrêt. Avant, une seule lecture ratée privait la fiche de toutes ses options jusqu'à sa réouverture.
   Options déjà affichées : rien à reprendre, elles restent. Fiche fermée, refaite ou redemandée autrement : la reprise est abandonnée. */
const REPRISES_O=[2000,4000,8000,15000];
let ratesO={fn:-1,n:0},repriseO=null;
function reprendreOptions(o,saison,sansVerif,n,fn){
  if(n!==seqO||fn!==window.ficheN||!$("#fiche").open||document.getElementById("f-options"))return;
  if(ratesO.fn!==fn)ratesO={fn,n:0};
  if(ratesO.n>=REPRISES_O.length)return;
  clearTimeout(repriseO);
  repriseO=setTimeout(()=>{if(n===seqO&&fn===window.ficheN&&$("#fiche").open)blocOptions(o,saison,sansVerif)},REPRISES_O[ratesO.n++]);
}
async function blocOptions(o,saison,sansVerif){   // sansVerif (26/12, progression.js) : remise à jour après une arrivée, sans nouvelle vérification de disponibilité
  const zone=document.querySelector("#f-corps .fiche-txt");if(!zone||!o.tmdb)return;
  const n=++seqO,fn=window.ficheN;
  let d;
  try{d=await j(`/w/options?type=${o.type}&tmdb=${o.tmdb}&profil=${profil}${saison!=null?"&saison="+saison:""}${saison==null&&!sansVerif?"&verifier=1":""}`)}catch(e){if(n===seqO&&fn===window.ficheN&&window.ficheSansOptions)window.ficheSansOptions();reprendreOptions(o,saison,sansVerif,n,fn);return}   /* L1-fiche-film v3 : la place gardée du bouton principal ne reste pas vide */
  if(!$("#fiche").open||n!==seqO||fn!==window.ficheN||!zone.isConnected)return;
  OPT={o,d};
  let el=document.getElementById("f-options");
  if(!el){el=document.createElement("div");el.id="f-options";zone.insertBefore(el,zone.firstChild)}
  if(d.refuse){el.innerHTML=`<p class="detail">${esc(d.message||"")}</p>`;return}
  let h="";
  if(o.type==="movie"){
    const reg=carteRegarder(o,d.regarder),tel=carteTele(o,d.telecharger,d.code);
    h=`<div class="choix">${reg}${tel}</div>`;
    if(!reg&&d.regarder&&d.regarder.raison&&!(d.telecharger||{}).surveiller)h+=`<p class="detail">${esc(d.regarder.raison)}</p>`;
  }else h=blocSerie(o,d);
  h+=legende;
  el.innerHTML=h;
  montrerOnglet(el);   // L2 (27/12) : l'onglet de la saison ouverte reste visible dans la rangée qui défile
  if(window.blocTelephone)window.blocTelephone(el,o,d);   // lot 4 pwa-20261222 : bloc « Sur ce téléphone » (mobile.js)
  if(window.carteGarder)window.carteGarder(el,o,d);   // rapatriement-20261219 : carte « Garder sur le disque » (garder.js)
  if(window.progressionApres)window.progressionApres(el,o,d);   // 26/12 : arrivée en cours, par film, saison et épisode, en direct (progression.js)
  // les anciens boutons Demander / Me prévenir de la barre du bas font doublon avec le choix : retirés
  document.querySelectorAll('#f-corps .fiche-act [data-a="demander"], #f-corps .fiche-act [data-a="prevenir"]').forEach(b=>b.remove());
  const enCours=o.type==="movie"?((d.telecharger||{}).en_cours&&(d.telecharger||{}).progres!=null):(d.episodes||[]).some(e=>e.telecharger&&e.telecharger.en_attente);
  /* 26/12 : avec progression.js, plus de rendu complet toutes les 8 s (il réécrivait tout le bloc, et pour une série tant qu'un épisode diffusé
     manquait, c'est-à-dire sans fin) : le suivi léger lit /w/progression et ne redessine le bloc qu'une fois, à l'arrivée */
  clearTimeout(suivi);if(enCours&&!window.progressionApres)suivi=setTimeout(()=>{if($("#fiche").open&&OPT&&OPT.o===o)blocOptions(o,d.saison)},8000);
}
window.blocOptions=blocOptions;
/* L2 (27/12) : rangée « Saison 1 … Saison 23 » : on la fait glisser (scrollLeft de la rangée seulement, jamais la page) pour centrer
   l'onglet choisi. Aucune écriture dans le DOM : seule la position de défilement change, et seulement si elle doit changer. */
function montrerOnglet(el){
  const r=el&&el.querySelector(".saisons"),b=r&&r.querySelector('button[aria-pressed="true"]');
  if(!r||!b||r.scrollWidth<=r.clientWidth)return;
  const base=b.offsetParent===r?0:r.offsetLeft,x=Math.round(b.offsetLeft-base-(r.clientWidth-b.offsetWidth)/2);
  const v=Math.max(0,Math.min(x,r.scrollWidth-r.clientWidth));
  if(Math.abs(r.scrollLeft-v)>1)r.scrollLeft=v;
}

/* ---------- lecture : lien temporaire, VLC, navigateur ---------- */
function liensLecture(r,cible){
  const abs=(window.absVlc?window.absVlc(r.lien):location.origin+r.lien),ios=/iPhone|iPad|iPod/.test(navigator.userAgent),android=/Android/.test(navigator.userAgent);   // pwa-vlc-20261222
  const vlc=ios?`vlc-x-callback://x-callback-url/stream?url=${encodeURIComponent(abs)}`:android?`intent:${abs}#Intent;package=org.videolan.vlc;type=video/*;end`:`vlc://${abs}`;
  cible.innerHTML=`<div class="q">${esc(r.qualite||"")} ${pvBadge("A")}</div><div class="n">${esc(r.langue_txt||"")}${r.indication?" · "+esc(r.indication):""} · lien valable ${r.valable_min||40} min</div>
    <div class="boutons"><a class="lien" href="${esc(vlc)}">Ouvrir dans VLC</a><button type="button" data-o="lire-ici">Lire ici</button><button type="button" data-o="copier" data-l="${esc(abs)}">Copier le lien</button></div>
    ${r.alternative_rapide?`<button type="button" data-o="regarder-rapide">Démarrage rapide (fichier plus léger)</button>`:""}
    <p class="n">Le navigateur ne lit pas toujours les fichiers 4K (MKV, Dolby Vision, TrueHD) : VLC ou Infuse les lisent. Sur la TV, « Lire » utilise la même source.</p>`;
  cible.dataset.lien=r.lien;
}
async function regarder(o,s,e,cible,mode){
  cible.innerHTML=`<div class="attente" style="position:static;padding:10px"><div class="roue"></div>Recherche de la meilleure version en streaming…<br><small>de quelques secondes à 2 minutes</small></div>`;
  let r;try{r=await j(`/w/regarder?type=${o.type}&tmdb=${o.tmdb}&profil=${profil}${o.type==="tv"?`&s=${s}&e=${e}`:""}${mode?"&mode="+mode:""}`)}catch(x){r={ok:false,message:"service injoignable"}}
  if(!r.ok){const loc=o.type==="tv"?document.querySelector(`.ep[data-ep="${e}"][data-eid]`):document.getElementById("tel-film");   // pwa-vlc-20261222 : titre déjà sur la station -> le dire
    cible.innerHTML=`<p class="detail">Pas de lecture immédiate : ${esc(r.message||"aucune version disponible")}. ${loc?`Ce ${o.type==="tv"?"épisode":"film"} est déjà dans ta médiathèque : il se lit depuis la station, bloc « Sur ce téléphone » (Regarder ici, VLC, Infuse).${o.type==="tv"?` <button type="button" data-tel-ep="${+e}">Ouvrir « Sur ce téléphone »</button>`:""}`:"Tu peux « Télécharger » ou « Me prévenir »."}</p>`;return}
  liensLecture(r,cible);
}

document.addEventListener("click",async ev=>{
  const dt=ev.target.closest("[data-detail]");
  if(dt){const x=document.getElementById("det-"+dt.dataset.detail);if(x){x.hidden=!x.hidden;dt.setAttribute("aria-expanded",String(!x.hidden))}return}
  const sb=ev.target.closest("[data-saison]");
  if(sb&&OPT){ev.preventDefault();Promise.resolve(blocOptions(OPT.o,+sb.dataset.saison)).then(()=>{if(sb.isConnected&&$("#fiche").open)msg("La saison n'a pas pu se charger : réessaie dans un instant.","err")});return}   /* 29/12 : onglet resté en place = saison non chargée, on le dit */
  const b=ev.target.closest("[data-o]");if(!b||!OPT)return;
  const {o,d}=OPT,a=b.dataset.o,e=b.dataset.e?+b.dataset.e:null,nom=o.titre||d.titre||"";
  if(a==="regarder"){const sel=document.querySelector('#o-reg input[name="oreg"]:checked');const x=sel?(d.regarder.options||[])[+sel.value]:null;return regarder(o,0,0,$("#o-lecture"),x&&x.mode==="rapide"?"rapide":"")}
  if(a==="regarder-rapide"){const c=b.closest(".lecture");return regarder(o,d.saison,c&&c.id.startsWith("lec-")?+c.id.slice(4):0,c,"rapide")}
  if(a==="regarder-ep")return regarder(o,d.saison,e,document.getElementById("lec-"+e));
  if(a==="lire-ici"){const c=b.closest(".lecture"),h=document.getElementById("f-haut");if(!h)return;h.classList.add("joue");h.style.backgroundImage="";
    h.innerHTML=`<video controls autoplay playsinline src="${esc(c.dataset.lien)}"></video>`;h.querySelector("video").addEventListener("error",()=>{h.innerHTML=`<div class="attente">Format non lisible par ce navigateur : utilise « Ouvrir dans VLC ».</div>`});h.scrollIntoView({behavior:"smooth"});return}
  if(a==="copier"){try{await navigator.clipboard.writeText(b.dataset.l);msg("Lien copié (valable 40 min).")}catch(x){prompt("Lien de lecture :",b.dataset.l)}return}
  if(a==="prevenir"){const r=await action({action:"prevenir",type:o.type,tmdb:+o.tmdb},b);if(r.ok){b.innerHTML="Surveillé "+ic("check","l");chargerVue()}return}
  if(a==="ameliorer"){const f=await choisirFormat(nom);if(f===null)return;await action({action:"ameliorer",type:o.type,id:+o.id,format:f},b);return}
  if(a==="telecharger"){const x=((d.telecharger||{}).options||[])[0];
    if(!await confirmer("Demander",`« ${nom} » sera ajouté à la médiathèque de la maison.\n${x?x.qualite+" ("+(x.langue_txt||"")+")\n":""}Langue prévue : ${d.langue_prevue||""}`,"Demander"))return;
    const r=await action({action:"telecharger",type:o.type,tmdb:+o.tmdb},b);if(r.ok){if(o.type==="movie"&&OPT&&OPT.o===o&&OPT.d)OPT.d.telecharger={possible:false,en_cours:true,message:"En recherche",relancer:true};   /* 26/12 : état suivi tout de suite, sans recharger ; */
      if(window.progressionDemande)window.progressionDemande(o);if(window.ficheEssentiel)try{window.ficheEssentiel()}catch(e){}chargerVue();setTimeout(()=>blocOptions(o),2500)}return}   /* la relecture complète suit 2,5 s après */
  if(a==="retirer-ep"||a==="retirer-saison"){   /* remédiation 27/12 : ne plus attendre ce qui n'est pas arrivé ; rien de ce qui est là n'est supprimé */
    if(sansRetrait())return;
    const n=+b.dataset.n||1,txt=a==="retirer-ep"?`L'épisode ${e} de la saison ${d.saison} de « ${nom} » ne sera plus téléchargé.`:
      (n>1?`Les ${n} épisodes de la saison ${d.saison} de « ${nom} » qui ne sont pas encore arrivés ne seront plus téléchargés.`:`L'épisode de la saison ${d.saison} de « ${nom} » qui n'est pas encore arrivé ne sera plus téléchargé.`);
    if(!(window.confirmerFeuille?await window.confirmerFeuille("Ne plus attendre",txt+"\nCe qui est déjà là reste.","Ne plus attendre"):confirm(txt)))return;
    const r=await action({action:"annuler",type:"tv",tmdb:+o.tmdb,saison:d.saison,episode:a==="retirer-ep"?e:null},b);
    if(r.ok&&!r.essai){chargerVue();setTimeout(()=>{if(OPT&&OPT.o===o)blocOptions(o,d.saison,true)},1500)}return}
  if(a==="telecharger-ep"||a==="telecharger-saison"){
    const quoi=a==="telecharger-saison"?`la saison ${d.saison}`:`S${String(d.saison).padStart(2,"0")}E${String(e).padStart(2,"0")}`;
    if(!await confirmer("Demander",`${quoi[0].toUpperCase()+quoi.slice(1)} de « ${nom} » sera ajouté${a==="telecharger-saison"?"e":""} à la médiathèque de la maison.\nLangue prévue : ${d.langue_prevue||""}`,"Demander"))return;
    const r=await action({action:"telecharger",type:"tv",tmdb:+o.tmdb,saison:d.saison,episode:a==="telecharger-ep"?e:null},b);
    if(r.ok){if(window.progressionDemande)window.progressionDemande(o,d.saison);chargerVue();setTimeout(()=>blocOptions(o,d.saison),2500)}return}
});

/* ---------- fiche : le bloc d'options s'ajoute après le rendu de la fiche ---------- */
window.apresFiche=o=>{window.derniereFiche=o;   /* 02/01/2027 : lue par les scripts du second paquet, chargés après une fiche ouverte par lien direct ou notification */
  OPT=null;clearTimeout(suivi);if($("#fiche").open&&document.getElementById("f-titre"))blocOptions(o,+o.ouvre_saison||undefined).then(()=>versSaison(o))};
/* lot Recherche : « harry potter saison 1 » : la fiche s'ouvre sur la saison, à l'épisode demandé */
function versSaison(o){if(!+o.ouvre_saison)return;setTimeout(()=>{if(!$("#fiche").open||!OPT||+OPT.o.tmdb!==+o.tmdb)return;const z=(+o.ouvre_episode&&document.querySelector(`#f-options .ep[data-ep="${+o.ouvre_episode}"]`))||document.querySelector("#f-options .saisons");
  if(z)z.scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"center"})},700)}
// fiche ouverte avant le chargement de ce script (lien profond #fiche/…) : rattrapage ; 02/01/2027 : toute la suite (notes, vu, « Langue », « Signaler »), plus seulement les options
const rattrape=setInterval(()=>{const f=document.getElementById("f-titre");if(f&&$("#fiche").open&&!document.getElementById("f-options")){const k=[...CARTES.keys()].reverse().find(k=>k.endsWith("|fiche"));if(k){clearInterval(rattrape);const o=CARTES.get(k);window.derniereFiche?blocOptions(o):window.apresFiche(o)}}},800);
setTimeout(()=>clearInterval(rattrape),15000);
$("#fiche").addEventListener("close",()=>{clearTimeout(suivi);clearTimeout(repriseO);OPT=null;seqO++});

/* ---------- tailles et provenance sur les tuiles (Arrivés, Reprendre, Ma liste, En cours, recherche) ---------- */
let decoT=null;
function idTuile(o){
  if(!o||!o.tmdb||!o.type)return null;
  if(o.type==="tv"){const m=/S(\d+)(?:E| · É)(\d+)/.exec(o.sous||"");if(m&&o.pct!=null&&!/Prochain/.test(o.sous||""))return `tv:${o.tmdb}:${+m[1]}:${+m[2]}`;return `tv:${o.tmdb}`}
  return `movie:${o.tmdb}`;
}
async function decorer(){
  const tuiles=[...document.querySelectorAll(".tuile, .carte")].filter(t=>!t.dataset.deco);
  const par=new Map();
  for(const t of tuiles){
    const b=t.querySelector("[data-k]");const o=b&&CARTES.get(b.dataset.k);if(!o)continue;
    const loc=["bib","disponible","partiel","encours","telechargement","import"].includes(o.code)||o.section==="recents"||o.pct!=null||o.source;
    if(!loc)continue;
    const id=idTuile(o);if(!id)continue;
    t.dataset.deco="p";   // ux-20261222 : marqué tout de suite (deux passes qui se chevauchent ajoutaient la taille deux fois)
    (par.get(id)||par.set(id,[]).get(id)).push(t);
  }
  if(!par.size)return;
  let r;try{r=await j("/w/fichiers?ids="+encodeURIComponent([...par.keys()].slice(0,150).join(",")))}catch(e){par.forEach(ts=>ts.forEach(t=>{delete t.dataset.deco}));return}
  for(const [id,ts] of par){
    const f=(r.items||{})[id];
    for(const t of ts){
      t.dataset.deco="1";if(!f)continue;
      const tx=f.taille_txt||f.telechargement_txt;
      const m=t.querySelector(".txt > div.m, .corps > .meta");
      if(m&&tx)m.insertAdjacentHTML("beforeend",` · <span class="tl">${esc(tx)}${f.telechargement?" (téléchargement)":""}</span>`);
      const v=t.querySelector(".vis");
      if(v&&f.provenance&&!v.querySelector(".pv"))v.insertAdjacentHTML("beforeend",pvBadge(f.provenance));
      else if(!v&&f.provenance){const tt=t.querySelector(".titre");if(tt)tt.insertAdjacentHTML("beforeend"," "+pvBadge(f.provenance))}
    }
  }
}
// légende A / H sous « Arrivés récemment » et « Reprendre »
["#s-recents .sous","#s-reprendre .sous"].forEach(q=>{const e=document.querySelector(q);if(e)e.insertAdjacentHTML("afterend",legende)});
function planifier(){clearTimeout(decoT);decoT=setTimeout(decorer,250)}
new MutationObserver(planifier).observe(document.querySelector("main"),{childList:true,subtree:true});
planifier();
})();
