/* sante.js (pwa-suite-20261224, lot Épisode et santé) : « Santé de la médiathèque » dans le Bilan, juste avant « Santé des fichiers » (retro.js).
   État en mots de chaque ligne, barre de part, répartition de l'image et du son (films ou épisodes), semaine, tendance.
   Entrée « Santé de la médiathèque » sous « Plus » : ouvre le Bilan sur cette section. Chargé après retro.js.
   Données : GET /w/sante (sante.py), lecture seule. Profil Enfants : ni section, ni entrée, ni requête.
   pwa-suite-20261224, lot Santé 2 (26/12) : une carte qui a un détail (lignes[].detail) se touche et ouvre une feuille (GET /w/sante?detail=…) :
   films (ce qui manque à chacun), séries (SD, 720p, HD et origine), langues (titres non conformes, avec la raison) ; un titre ouvre sa fiche.
   Aucune action proposée. Un bloc n'est réécrit que si son contenu change. */
"use strict";
(function(){
const bilan=document.getElementById("vue-bilan");if(!bilan)return;
const $=s=>document.querySelector(s),T=x=>typeof x==="string"?x:"",L=x=>Array.isArray(x)?x:[];
const E=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const I=n=>`<svg class="ic" aria-hidden="true" focusable="false"><use href="#i-${n}"/></svg>`;
const enf=()=>(typeof profil!=="undefined"&&profil==="enfants")||document.body.classList.contains("enfants");
const N=n=>Number(n).toLocaleString("fr-FR"),P=p=>(p>0&&p<1?"moins de 1":Math.round(p))+"\u00a0%";
document.head.insertAdjacentHTML("beforeend",`<style id="sm-style">
body.enfants #s-sante-m,body.enfants #menu-plus [data-mv="sante"]{display:none!important}
/* menu « Plus » : ses listes gardent leur hauteur et la feuille défile (avant : listes écrasées, « Bilan » coupé) */
#menu-plus>.d-liste{flex:none}
#s-sante-m .sm-maj{margin:0 0 12px;font-size:14px;color:var(--t2)}
#s-sante-m .sm-l{list-style:none;margin:0;padding:0;display:grid;gap:8px}
#s-sante-m .sm-c{background:var(--s1);border-radius:var(--r);padding:16px;min-width:0}
html[data-theme="clair"] #s-sante-m .sm-c{box-shadow:0 1px 2px rgba(60,45,20,.08),0 0 0 1px rgba(60,45,20,.06)}
#s-sante-m .sm-c h3{margin:0;font-size:16px;font-weight:600;color:var(--t1)}
#s-sante-m .sm-t{display:flex;align-items:center;justify-content:space-between;gap:8px;min-height:24px}
#s-sante-m .sm-e{flex:none;display:inline-flex;align-items:center;gap:6px;font-size:14px;font-weight:600;color:var(--t2)}
#s-sante-m .sm-e .ic{width:16px;height:16px}
#s-sante-m .sm-e.bon{color:var(--ok)}#s-sante-m .sm-e.a_voir{color:var(--warn)}
html[data-theme="clair"] #s-sante-m .sm-e.bon{color:#145C33}html[data-theme="clair"] #s-sante-m .sm-e.a_voir{color:#6B4500}
#s-sante-m .sm-p{margin:6px 0 0;font-size:14px;color:var(--t2);font-variant-numeric:tabular-nums;overflow-wrap:break-word}
#s-sante-m .sm-r{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px 12px;margin-top:12px;font-size:14px;color:var(--t2);font-variant-numeric:tabular-nums}
#s-sante-m .sm-r b{color:var(--t1);font-weight:600}
#s-sante-m .sm-r>i{grid-column:1/-1;display:block;height:8px;border-radius:4px;background:var(--s3);overflow:hidden}
#s-sante-m .sm-r>i>i{display:block;height:100%;min-width:3px;border-radius:4px;background:var(--laiton)}
#s-sante-m .sm-g .sm-r>i>i{background:var(--t2)}
#s-sante-m .sm-g .sm-r>span:first-child{color:var(--t1)}
#s-sante-m .sm-seg{margin:24px 0 8px}
#s-sante-m .sm-g{display:grid;gap:8px}
#s-sante-m .sm-g+.sm-g{margin-top:8px}
#s-sante-m .sm-n{margin:0 0 4px;font-size:14px;color:var(--t2)}
#s-sante-m .sm-ph{margin:8px 0 0;padding:0;list-style:none;display:grid;gap:8px;font-size:14px;color:var(--t2);font-variant-numeric:tabular-nums}
#s-sante-m .sm-c[data-sm-d]{cursor:pointer}
#s-sante-m .sm-o{display:flex;align-items:center;justify-content:space-between;gap:8px;width:100%;min-height:44px;margin:8px 0 -8px;padding:0!important;background:transparent!important;border:0!important;color:var(--laiton);font-size:14px;font-weight:600;text-align:left}
#s-sante-m .sm-o .ic{width:18px;height:18px;flex:none}
html[data-theme="clair"] #s-sante-m .sm-o{color:#7A5A12}
#sm-feuille .sm-x{margin:0 0 12px;font-size:14px;color:var(--t2)}
#sm-feuille .sm-f{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 12px}
#sm-feuille h4{margin:16px 0 4px;font-size:14px;font-weight:600;color:var(--t1)}
#sm-feuille h4+.sm-x{margin-bottom:8px}
#sm-feuille .d-liste{margin:0 0 8px}
#sm-feuille .d-ligne{text-align:left;color:var(--t1);background:transparent;border:0;font-size:14px}
#sm-feuille div.d-ligne{cursor:default}
#sm-feuille .d-ligne small+small{margin-top:2px}
#sm-feuille .sm-file{color:var(--laiton)}
html[data-theme="clair"] #sm-feuille .sm-file{color:#7A5A12}
#sm-feuille .sm-plus{margin:4px 0 8px}
#sm-feuille .d-seg{margin:0 0 12px}
#sm-feuille .sm-cz{margin:0 0 8px;padding:0;list-style:none;display:grid;gap:6px;font-size:14px;color:var(--t2);font-variant-numeric:tabular-nums}
@media(min-width:900px){#s-sante-m .sm-l,#s-sante-m .sm-g{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}#s-sante-m .sm-l>li:last-child:nth-child(odd){grid-column:1/-1}#s-sante-m .sm-seg{max-width:360px}#s-sante-m .sm-g+.sm-g{margin-top:12px}}
</style>`);

const S=document.createElement("section");S.id="s-sante-m";S.setAttribute("aria-labelledby","sm-h");
S.innerHTML=`<h2 id="sm-h">Santé de la médiathèque</h2><div id="sm-corps"><p class="vide">Chargement…</p></div>`;
{const ap=document.getElementById("s-sante-f")||document.getElementById("b-sante");if(ap&&ap.parentNode===bilan)bilan.insertBefore(S,ap);else bilan.appendChild(S)}

const ETATS={bon:["circle-check","Tout va bien"],a_voir:["info","À voir"],inconnu:["info","Non relevé"]};
let D=null,QUOI="films";
const maj1=t=>t.charAt(0).toUpperCase()+t.slice(1);
const barre=(nom,val,pct)=>`<div class="sm-r"><span>${E(nom)}</span><span>${val}</span><i aria-hidden="true"><i style="width:${Math.max(0,Math.min(100,pct))}%"></i></i></div>`;
const NOMS={films:"Qualité des films",series:"Qualité des séries",langues:"Langues et sous-titres"};
function ligne(x){
  const e=ETATS[x.etat]||ETATS.inconnu,dt=x.detail===true&&NOMS[x.id]?x.id:"";
  return `<li class="sm-c"${dt?` data-sm-d="${dt}"`:""}><div class="sm-t"><h3>${E(x.titre)}</h3><span class="sm-e ${ETATS[x.etat]?x.etat:""}">${I(e[0])}${e[1]}</span></div><p class="sm-p">${E(x.phrase)}</p>
    ${typeof x.part==="number"?barre(maj1(T(x.libelle)||"part"),`<b>${P(x.part*100)}</b>`,x.part*100):""}${T(x.tendance)?`<p class="sm-p">${E(x.tendance)}</p>`:""}${dt?`<button type="button" class="sm-o" data-sm-d="${dt}" aria-haspopup="dialog">Voir le détail${I("chevron-right")}</button>`:""}</li>`;
}
const repartition=(t,l)=>L(l).length?`<div class="sm-c"><h3>${t}</h3>${l.map(r=>barre(r.libelle,`${N(r.n)} · <b>${P(r.part)}</b>`,r.part)).join("")}</div>`:"";
const phrases=(t,l)=>L(l).length?`<div class="sm-c"><h3>${t}</h3><ul class="sm-ph">${l.map(p=>`<li>${E(p)}</li>`).join("")}</ul></div>`:"";
function groupe(){
  const g=D[QUOI];if(!g)return "";
  return `<p class="sm-n">${N(g.total)} ${QUOI==="films"?"film":"épisode"}${g.total>1?"s":""} chez toi</p><div class="sm-g">${repartition("Image",g.image)}${repartition("Son",g.son)}</div>`;
}
function releve(){
  if(typeof D.maj!=="number")return "";
  const d=new Date(D.maj*1000);if(isNaN(d))return "";
  const q=d.toLocaleDateString("fr-FR",{day:"numeric",month:"long"})+" à "+d.toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"});
  return `<p class="sm-maj">${Date.now()-d>172800000?"Ces chiffres ne sont plus à jour : dernier relevé le ":"Relevé du "}${E(q)}.</p>`;
}
const poser=(el,h)=>{if(el&&el._smH!==h){el._smH=h;el.innerHTML=h}};   /* lot Santé 2 : un bloc n'est réécrit que si son contenu change */
function rendre(){
  const C=$("#sm-corps");if(!C)return;
  if(!D||!D.pret){poser(C,`<p class="vide">${E(T(D&&D.ok&&D.message)||"Relevé indisponible pour l'instant.")}</p>`);return}
  const deux=D.films&&D.episodes;if(!D[QUOI])QUOI=D.films?"films":"episodes";
  poser(C,releve()+(L(D.lignes).length?`<ul class="sm-l">${D.lignes.map(ligne).join("")}</ul>`:"")
    +(deux?`<div class="d-seg sm-seg" role="radiogroup" aria-label="Répartition de">${[["films","Films"],["episodes","Épisodes"]].map(([k,t])=>`<button type="button" role="radio" data-sm="${k}" aria-checked="${k===QUOI}">${t}</button>`).join("")}</div>`:"")
    +`<div id="sm-rep">${groupe()}</div>`
    +(L(D.semaine).length||L(D.tendance).length?`<div class="sm-g" style="margin-top:12px">${phrases("Cette semaine",D.semaine)}${phrases("Tendance",D.tendance)}</div>`:""));
}
S.addEventListener("click",e=>{const o=e.target.closest("[data-sm-d]");if(o){detail(o.dataset.smD);return}
  const b=e.target.closest("[data-sm]");if(!b||b.dataset.sm===QUOI)return;QUOI=b.dataset.sm;
  S.querySelectorAll("[data-sm]").forEach(x=>x.setAttribute("aria-checked",String(x===b)));const r=$("#sm-rep");if(r){r._smH=undefined;poser(r,groupe())}});
/* ---------- détail d'une carte (lot Santé 2) : feuille, lecture seule ; un titre ouvre sa fiche ---------- */
const PAGE=60;
let DT={},DQ="",DF="tous",DL="films",DN=PAGE,dseq=0;
const an=x=>typeof x.annee==="number"&&!T(x.titre).includes("("+x.annee+")")?` (${x.annee})`:"";
const pl=(n,sg,p)=>`${N(n)} ${n>1?(p||sg+"s"):sg}`;
function rangee(x,genre,lignes){
  const c=`<span class="d-lib">${E(x.titre)}${an(x)}${lignes.filter(Boolean).map(t=>`<small${t.c?` class="${t.c}"`:""}>${E(t.t||t)}</small>`).join("")}</span>`;
  return typeof x.tmdb==="number"&&x.tmdb>0?`<li><button type="button" class="d-ligne d-chev" data-sm-t="${genre}:${x.tmdb}">${c}</button></li>`:`<li><div class="d-ligne">${c}</div></li>`;
}
const liste=l=>l.length?`<ul class="d-liste">${l.join("")}</ul>`:"";
const plus=n=>n>DN?`<button type="button" class="puce sm-plus" data-sm-plus>Afficher ${N(Math.min(PAGE,n-DN))} de plus (${N(n-DN)} restants)</button>`:"";
const FILTRES={tous:["Tous",x=>true],k4:["Pas en 4K",x=>x.manque.some(m=>/^(pas en 4K|image)/.test(m))],son:["Son avec perte",x=>x.manque.some(m=>/^son/.test(m))],file:["Dans la file",x=>x.file]};
function vueFilms(d){
  const l=L(d.films),f=FILTRES[DF]||FILTRES.tous,v=l.filter(f[1]);
  const n={tous:l.length,k4:l.filter(FILTRES.k4[1]).length,son:l.filter(FILTRES.son[1]).length,file:l.filter(FILTRES.file[1]).length};
  return `<p class="sm-x">${d.complets?`${pl(d.complets,"film")} sur ${N(d.total||l.length+d.complets)} ne manque${d.complets>1?"nt":""} de rien (4K avec HDR et son sans perte). `:""}Voici ce qui manque aux autres. Touche un titre pour ouvrir sa fiche.</p>
    <div class="sm-f" role="group" aria-label="Montrer">${Object.keys(FILTRES).filter(k=>n[k]).map(k=>`<button type="button" class="puce" data-sm-f="${k}" aria-pressed="${k===DF}">${FILTRES[k][0]} · ${N(n[k])}</button>`).join("")}</div>
    ${liste(v.slice(0,DN).map(x=>rangee(x,"movie",[x.qualite,x.manque.length?{t:"Manque : "+x.manque.join(", ")}:"",x.file?{t:"Déjà dans la file d'amélioration",c:"sm-file"}:""])))}${plus(v.length)}`;
}
const GR={hd:["Améliorables","Séries diffusées en HD : leurs épisodes en définition standard peuvent être remplacés."],
  inconnue:["Origine inconnue","Rien n'établit qu'une version HD de ces épisodes existe ; ils ne sont pas comptés « à voir »."],
  sd:["Diffusées en définition standard","L'image d'origine est en 4:3, en définition standard ; elles ne sont pas comptées « à voir »."],
  ok:["En HD","Tous leurs épisodes sont en HD 720p ou mieux."]};
function compte(x){const m=[];if(x.sd)m.push(N(x.sd)+" en définition standard");if(x.p720)m.push(N(x.p720)+" en HD 720p");if(x.hd)m.push(N(x.hd)+" en HD 1080p ou mieux");
  return pl(x.sd+x.p720+x.hd,"épisode")+" : "+m.join(", ")}
function vueSeries(d){
  const l=L(d.series);
  return `<p class="sm-x">Par série, le nombre d'épisodes en définition standard, en HD 720p et en HD 1080p ou mieux. Touche une série pour ouvrir sa fiche.</p>`
    +Object.keys(GR).map(g=>{const v=l.filter(x=>x.groupe===g);if(!v.length)return "";
      return `<h4>${GR[g][0]} · ${N(v.length)}</h4><p class="sm-x">${GR[g][1]}</p>${liste(v.map(x=>rangee(x,"tv",[compte(x),g==="ok"?"":x.phrase])))}`}).join("");
}
function vueLangues(d){
  const f=L(d.films),s=L(d.series);if(!f.length)DL="series";if(!s.length)DL="films";
  const seg=f.length&&s.length?`<div class="d-seg" role="radiogroup" aria-label="Titres">${[["films","Films · "+N(f.length)],["series","Séries · "+N(s.length)]].map(([k,t])=>`<button type="button" role="radio" data-sm-l="${k}" aria-checked="${k===DL}">${t}</button>`).join("")}</div>`:"";
  /* audit des langues : les causes en phrases ; les titres améliorables avec les fichiers présents d'abord */
  const c=d.causes||{},cz=[["Films",L(c.films)],["Épisodes",L(c.episodes)]].filter(x=>x[1].length);
  const tri=l=>l.filter(x=>x.ameliorable!==false).concat(l.filter(x=>x.ameliorable===false));
  const v=DL==="films"?tri(f).map(x=>rangee(x,"movie",[x.raison?"Raison : "+x.raison:""])):tri(s).map(x=>rangee(x,"tv",[`${pl(x.n,"épisode")} sur ${N(x.sur)} hors de ta règle`,x.raison]));
  return `<p class="sm-x">Les titres qui ne suivent pas ta règle des langues, avec la raison relevée. Ceux qu'un sous-titre ou une vérification peut arranger viennent d'abord. Touche un titre pour ouvrir sa fiche.</p>`
    +cz.map(([t,l])=>`<h4>${t}</h4><ul class="sm-ph sm-cz">${l.map(p=>`<li>${E(p)}</li>`).join("")}</ul>`).join("")
    +`${cz.length?"<h4>Titres</h4>":""}${seg}${liste(v.slice(0,DN))}${plus(v.length)}`;
}
function rendreDetail(){
  const f=$("#sm-feuille"),c=f&&f.querySelector(".d-feuille-c");if(!c)return;
  const d=DT[DQ];
  if(!d){poser(c,`<p class="sm-x">Chargement…</p>`);return}
  if(!d.pret){poser(c,`<p class="sm-x">${E(T(d.message)||"Détail indisponible pour l'instant. Réessaie dans un moment.")}</p>`);return}
  poser(c,DQ==="films"?vueFilms(d):DQ==="series"?vueSeries(d):vueLangues(d));
}
async function detail(q){
  if(enf()||!NOMS[q]||!window.designFeuille)return;
  const f=window.designFeuille("sm-feuille",NOMS[q]);
  if(!f._sm){f._sm=1;f.querySelector(".d-feuille-c").addEventListener("click",toucherDetail)}
  if(DQ!==q){DQ=q;DF="tous";DL="films";DN=PAGE;const c=f.querySelector(".d-feuille-c");c.scrollTop=0}
  rendreDetail();if(!f.open)f.showModal();
  const n=++dseq;let d=null;
  try{d=await j("/w/sante?detail="+encodeURIComponent(q)+"&profil="+encodeURIComponent(profil))}catch(e){d=null}
  if(n!==dseq||DQ!==q)return;
  if(d&&d.ok&&(d.pret===false||d.quoi===q))DT[q]=d;else if(!DT[q])DT[q]={pret:false};
  rendreDetail();
}
function toucherDetail(e){
  const t=e.target.closest("[data-sm-t]");
  if(t){const [g,id]=t.dataset.smT.split(":"),d=DT[DQ],x=[...L(d&&d.films),...L(d&&d.series)].find(y=>String(y.tmdb)===id);
    if(typeof window.ouvrirFiche==="function")window.ouvrirFiche({type:g,tmdb:+id,titre:x?T(x.titre):"",annee:x&&x.annee||null});return}
  const b=e.target.closest("[data-sm-f],[data-sm-l],[data-sm-plus]");if(!b)return;
  if(b.dataset.smF){if(b.dataset.smF===DF)return;DF=b.dataset.smF;DN=PAGE}
  else if(b.dataset.smL){if(b.dataset.smL===DL)return;DL=b.dataset.smL;DN=PAGE}
  else DN+=PAGE;
  const avant=DN-PAGE;rendreDetail();if(b.isConnected)return;
  const r=b.dataset.smPlus!==undefined?$(`#sm-feuille .d-liste>li:nth-child(${avant+1})>.d-ligne`):$(`#sm-feuille [data-sm-f="${DF}"]`)||$(`#sm-feuille [data-sm-l="${DL}"]`);
  if(r)r.focus({preventScroll:b.dataset.smPlus===undefined});
}

let seq=0;
async function charger(){
  if(enf())return;const n=++seq;let d=null;
  try{d=await j("/w/sante?profil="+encodeURIComponent(profil))}catch(e){d=null}
  if(n!==seq)return;
  if(d||!D)D=d;   /* coupure : les derniers chiffres lus restent affichés */
  rendre();
}
const origine=window.chargerBilan;
window.chargerBilan=function(){charger();return origine?origine.apply(this,arguments):undefined};
if(typeof vueCour!=="undefined"&&vueCour==="bilan")charger();

/* ---------- entrée sous « Plus » : le Bilan, sur cette section ---------- */
/* les sections du dessus se remplissent après : la place est tenue 6 s au plus, et rendue au premier geste */
let lacher=null;
function viser(){
  if(lacher)lacher();
  const aller=()=>S.scrollIntoView({behavior:"auto",block:"start"});
  const ob=window.ResizeObserver?new ResizeObserver(aller):null,g=["wheel","touchstart","pointerdown","keydown"];
  const t=setTimeout(()=>lacher&&lacher(),6000);
  lacher=()=>{lacher=null;clearTimeout(t);if(ob)ob.disconnect();g.forEach(x=>removeEventListener(x,fin,true))};
  const fin=()=>lacher&&lacher();
  g.forEach(x=>addEventListener(x,fin,{capture:true,passive:true}));
  aller();if(ob)ob.observe(bilan);
}
function ouvrir(){
  if(enf())return;
  if(window.designRecherche&&document.body.classList.contains("d-cherche"))window.designRecherche.fermer();
  if(vueCour!=="bilan"){history.replaceState(null,"","#bilan");window.montrerVue("bilan")}
  setTimeout(viser,60);
}
window.santeOuvrir=ouvrir;
function entree(){
  const mp=$("#menu-plus");if(!mp||mp.querySelector('[data-mv="sante"]'))return;
  const b=mp.querySelector('.d-liste [data-mv="bilan"]');if(!b)return;
  const a=document.createElement("a");a.href="#bilan";a.dataset.mv="sante";
  a.innerHTML=`${I("list-checks")}<span>Santé de la médiathèque<small>Liens, place, qualité, langues</small></span>`;
  a.addEventListener("click",e=>{e.preventDefault();ouvrir()});b.after(a);
}
setTimeout(entree,150);addEventListener("load",()=>setTimeout(entree,150));
})();
