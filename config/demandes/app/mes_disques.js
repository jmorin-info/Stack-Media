/* mes_disques.js (lot du 26/12/2026) : écran « Mes disques » (Plus › Mes disques, #disques). L'utilisateur dépose sur la station les copies tirées de
   SES PROPRES disques ; la station les range. Ici : où déposer, comment nommer, où en est chaque fichier, et, quand le titre est déjà là, les deux
   copies côte à côte avec un conseil. Deux choix seulement : « Garder les deux » ou « Laisser de côté » (fichier ou saison), annulables tant que la
   station n'a pas commencé. En bas, les copies déjà sur le disque que rien ne relie à leur film : à confirmer, jamais devinées.
   Données et choix : /w/mes-disques (mes_disques.py). Rien n'est remplacé, supprimé, cherché ni demandé ailleurs. Profil Enfants : absent. */
"use strict";
(function(){
const main=document.querySelector("main");if(!main||document.getElementById("vue-disques"))return;
const $=(s,r)=>(r||document).querySelector(s),L=x=>Array.isArray(x)?x:[],T=x=>typeof x==="string"?x:"";
const E=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]).replace(/ (?=[:;?!»])/g,"\u00a0").replace(/« /g,"«\u00a0").replace(/(\d) (?=(Go|Mo|min|h)\b)/g,"$1\u00a0");
const I=n=>`<svg class="ic" aria-hidden="true" focusable="false"><use href="#i-${n}"/></svg>`;
const enf=()=>(typeof profil!=="undefined"&&profil==="enfants")||document.body.classList.contains("enfants");
const s_=(n,un,des)=>n+" "+(n>1?des:un);
document.body.insertAdjacentHTML("afterbegin",`<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">
<symbol id="i-disc-3" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><path d="M6 12c0-1.7.7-3.2 1.8-4.2"/><circle cx="12" cy="12" r="2"/><path d="M18 12c0 1.7-.7 3.2-1.8 4.2"/></symbol></svg>`);
document.head.insertAdjacentHTML("beforeend",`<style id="dq-style">
body.enfants #menu-plus [data-mv="disques"],body.enfants #vue-disques{display:none!important}
#vue-disques h2{margin:0 0 4px}
#vue-disques .dq-maj{margin:0 0 16px;font-size:14px;line-height:1.45;color:var(--t2)}
#vue-disques .dq-s{margin:32px 0 0}
#vue-disques .dq-s>h3{margin:0;font-size:20px;font-weight:600;line-height:1.25;color:var(--t1)}
#vue-disques .dq-s>h3 .n{margin-left:8px;font-weight:400;color:var(--t2);font-variant-numeric:tabular-nums}
#vue-disques .dq-n{margin:4px 0 0;font-size:14px;line-height:1.45;color:var(--t2);max-width:68ch}
#vue-disques .dq-l{list-style:none;margin:12px 0 0;padding:0;display:grid;gap:8px}
#vue-disques .dq-c{min-width:0;padding:16px;border-radius:var(--r,12px);background:var(--s1)}
html[data-theme="clair"] #vue-disques .dq-c{box-shadow:0 1px 2px rgba(60,45,20,.08),0 0 0 1px rgba(60,45,20,.06)}
#vue-disques .dq-c h4{margin:0;font-size:16px;font-weight:600;line-height:1.3;color:var(--t1);overflow-wrap:anywhere}
#vue-disques .dq-c p{margin:6px 0 0;font-size:14px;line-height:1.45;color:var(--t2);overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
#vue-disques .dq-c p.dq-ph{color:var(--t1)}
#vue-disques .dq-c code{font:inherit;color:var(--t1);overflow-wrap:anywhere;user-select:all;-webkit-user-select:all}
#vue-disques .dq-ou{display:grid;grid-template-columns:24px minmax(0,1fr);gap:4px 12px}
#vue-disques .dq-ou>.ic{width:24px;height:24px;color:var(--laiton)}#vue-disques .dq-ou>:not(.ic){grid-column:2}
#vue-disques details>summary{display:flex;align-items:center;gap:8px;min-height:44px;font-size:14px;font-weight:600;color:var(--t1);cursor:pointer;list-style:none}
#vue-disques details>summary::-webkit-details-marker{display:none}
#vue-disques details>summary .ic{width:18px;height:18px;color:var(--t2);transition:transform .16s}
#vue-disques details[open]>summary .ic{transform:rotate(180deg)}
@media(prefers-reduced-motion:reduce){#vue-disques details>summary .ic{transition:none}}
#vue-disques .dq-nom{list-style:none;margin:0;padding:0 0 4px;display:grid;gap:10px;font-size:14px;line-height:1.45;color:var(--t2)}
#vue-disques .dq-nom b{display:block;color:var(--t1);font-weight:600;overflow-wrap:anywhere}
#vue-disques .dq-t{width:100%;margin:12px 0 0;border-collapse:collapse;table-layout:fixed;font-size:14px;line-height:1.4;font-variant-numeric:tabular-nums}
#vue-disques .dq-t th{padding:8px 0;text-align:left;font-weight:600;color:var(--t1);vertical-align:top}
#vue-disques .dq-t td{padding:8px 0 8px 12px;color:var(--t2);vertical-align:top;overflow-wrap:break-word}
#vue-disques .dq-t thead th{padding-left:12px}#vue-disques .dq-t thead td{width:78px;padding:0}
#vue-disques .dq-t tbody th{width:78px;font-weight:400;color:var(--t2)}
#vue-disques .dq-t tbody tr{border-top:1px solid var(--s3)}
#vue-disques .dq-t .m{color:var(--t1);font-weight:600}#vue-disques .dq-t .m .ic{width:14px;height:14px;margin-right:4px;vertical-align:-2px;color:var(--ok)}
html[data-theme="clair"] #vue-disques .dq-t .m .ic{color:#145C33}
#vue-disques .dq-av{display:grid;grid-template-columns:20px minmax(0,1fr);gap:2px 10px;margin:12px 0 0;padding:12px;border-radius:var(--r-s,8px);background:var(--s2);font-size:14px;line-height:1.45;color:var(--t2)}
#vue-disques .dq-av .ic{width:20px;height:20px;color:var(--laiton)}#vue-disques .dq-av b{color:var(--t1);font-weight:600}#vue-disques .dq-av span{grid-column:2}
#vue-disques .dq-b{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 0}
html body #vue-disques .dq-b button{flex:1 1 132px;display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:48px;margin:0;padding:8px 12px;border:0;border-radius:var(--r,12px);background:var(--s3);color:var(--t1);font:inherit;font-size:14px;font-weight:600;line-height:1.3;cursor:pointer}
html body #vue-disques .dq-b button.p{background:var(--laiton-fond,#D4A54A);color:var(--sur-laiton,#15100A)}
html body #vue-disques .dq-b button.o{flex:1 1 100%;justify-content:flex-start;text-align:left}
html body #vue-disques .dq-b button.o small{display:block;font-size:12px;font-weight:400;color:var(--t2)}
#vue-disques .dq-b button .ic{width:18px;height:18px;flex:none}
#vue-disques button:disabled{opacity:.5;cursor:default}
#vue-disques :is(button,summary):focus-visible{outline:2px solid var(--laiton);outline-offset:2px}
#vue-disques .dq-fait{display:flex;align-items:center;gap:8px;margin:12px 0 0;font-size:14px;line-height:1.4;color:var(--t1)}
#vue-disques .dq-fait .ic{width:18px;height:18px;flex:none;color:var(--ok)}html[data-theme="clair"] #vue-disques .dq-fait .ic{color:#145C33}
#vue-disques .dq-eps{list-style:none;margin:0;padding:0}
#vue-disques .dq-eps>li{padding:12px 0;border-top:1px solid var(--s3)}
#vue-disques .dq-eps b{font-size:14px;color:var(--t1)}
html body #vue-disques .dq-f{display:block;width:100%;min-height:44px;margin:0;padding:0;border:0;background:none;color:inherit;font:inherit;text-align:left;cursor:pointer}
#vue-disques .dq-f>*{display:block}#vue-disques .dq-f b{font-size:16px;font-weight:600;line-height:1.3;color:var(--t1)}#vue-disques .dq-f span{margin-top:6px;font-size:14px;line-height:1.45;color:var(--t2)}
@media(min-width:900px){#vue-disques .dq-l{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;align-items:start}#vue-disques .dq-l>.large{grid-column:1/-1}}
</style>`);
const V=document.createElement("div");V.className="vue";V.id="vue-disques";V.hidden=true;V.setAttribute("aria-live","off");
V.innerHTML=`<h2>Mes disques</h2><div id="dq-corps"><p class="dq-maj">Chargement…</p></div>`;main.appendChild(V);
const C=$("#dq-corps",V);
let D=null,OCCUPE=false,SEQ=0,MIN=0;

/* ---------- affichage ---------- */
const LIGNES=[["image","Image"],["son","Son"],["langues","Langues"],["st","Sous-titres français"],["edition","Édition"],["taille","Taille"]];
function tableau(x){
  const a=x.actuelle,n=x.nouvelle||{},m=(x.conseil||{}).mieux||{};
  const c=(v,g)=>`<td${g?' class="m"':""}>${g?I("check"):""}${E(T(v)||"Non indiqué")}${g?'<span class="md-sr"> (mieux)</span>':""}</td>`;
  return `<table class="dq-t"><thead><tr><td></td><th scope="col">Ta copie actuelle</th><th scope="col">La nouvelle</th></tr></thead><tbody>${LIGNES.filter(([k])=>!(k==="edition"&&x.genre==="tv")).map(([k,t])=>
    `<tr><th scope="row">${t}</th>${a?c(a[k],m[k]==="a"):"<td>Non mesurée</td>"}${c(n[k],m[k]==="n")}</tr>`).join("")}</tbody></table>`;
}
const AVIS={garder:"Conseil : garde les deux",laisser:"Conseil : laisse de côté",melange:"Conseil : regarde épisode par épisode","":"Pas de conseil"};
const avis=c=>`<div class="dq-av">${I("info")}<b>${AVIS[c.avis]||AVIS[""]}</b>${L(c.phrases).map(p=>`<span>${E(p)}</span>`).join("")}</div>`;
const fait=(t,ids)=>`<p class="dq-fait">${I("check")}<span>${E(t)}</span></p><div class="dq-b"><button type="button" data-dq="annuler" data-ids="${ids}">${I("rotate-ccw")}Annuler ce choix</button></div>`;
const FAIT={garder:"Les deux copies seront gardées au prochain passage, dans dix minutes environ.",laisser:"Laissé de côté. Le fichier reste dans le dossier d'arrivée ; retire-le quand tu veux."};
function boutons(ids,garder,av,saison,court){
  const p=k=>av===k&&!court?' class="p"':"";
  return `<div class="dq-b">${garder?`<button type="button" data-dq="garder" data-ids="${ids}"${p("garder")}>${saison?"Garder les deux, toute la saison":"Garder les deux"}</button>`:""}<button type="button" data-dq="laisser" data-ids="${ids}"${p("laisser")}>${saison?"Laisser la saison de côté":"Laisser de côté"}</button></div>`;
}
function carteComparer(x){
  const ids=x.fichiers.map(f=>f.id),un=ids.length===1,f=x.fichiers[0];
  const nom=x.genre==="tv"?`${x.titre} · saison ${x.saison}`:x.titre;
  const sous=un?(x.genre==="tv"?`${f.num} : ${f.nom}`:f.nom):`${s_(ids.length,"épisode","épisodes")} que tu as déjà`;
  const pas=x.garder?"":`<p>${E(x.phrase)}</p>`;
  const det=un?"":`<details data-dq-d="${E(x.cle)}"><summary>Épisode par épisode${I("chevron-down")}</summary><ul class="dq-eps">${x.fichiers.map(y=>`<li><b>${E(y.num)}</b>
      ${y.actuelle?`<p>Actuelle : ${E([y.actuelle.image,y.actuelle.son,y.actuelle.langues].filter(Boolean).join(" · "))}</p>`:""}<p>Nouvelle : ${E([y.nouvelle.image,y.nouvelle.son,y.nouvelle.langues].filter(Boolean).join(" · "))}</p>
      <p class="dq-ph">${E([AVIS[y.conseil.avis]+"."].concat(L(y.conseil.phrases)).join(" "))}</p>${y.choix?fait(y.choix==="garder"?"Les deux copies seront gardées.":"Laissé de côté.",y.id):boutons(y.id,y.garder,y.conseil.avis,false,true)}</li>`).join("")}</ul></details>`;
  const choisi=x.choix==="garder"||x.choix==="laisser";
  return `<li class="dq-c"><h4>${E(nom)}</h4><p>${E(sous)}</p>${tableau(x)}${avis(x.conseil)}${pas}${choisi?fait(FAIT[x.choix],ids.join(",")):boutons(ids.join(","),x.garder,x.conseil.avis,!un)}${det}</li>`;
}
const lieu=x=>[x.dossier?`Dossier ${x.dossier}`:"",x.faits].filter(Boolean).join(" · ");
const carte=(x,plus)=>`<li class="dq-c"><h4>${E(x.titre)}</h4>${x.titre!==x.nom?`<p>${E(x.nom)}</p>`:""}${lieu(x)?`<p>${E(lieu(x))}</p>`:""}<p class="dq-ph">${E(x.phrase)}</p>${plus||""}</li>`;
function carteCopie(x,etat){
  const o=L(x.options),sel=o.find(y=>y.tmdb===x.choix);
  let b;
  if(x.choix!=="")b=`<p class="dq-fait">${I("check")}<span>${E(x.choix==="non"?"Ce fichier ne sera pas relié.":`C'est ${sel?sel.titre:"noté"}. Tu pourras choisir cette copie sur la fiche du film après le prochain passage.`)}</span></p>
    <div class="dq-b"><button type="button" data-dqc="annuler" data-id="${E(x.id)}">${I("rotate-ccw")}Annuler ce choix</button></div>`;
  else if(etat==="relie")b=`<div class="dq-b"><button type="button" data-dqc="non" data-id="${E(x.id)}">Ce n'est pas ce film</button></div>`;
  else b=`<div class="dq-b">${o.map(y=>`<button type="button" class="o" data-dqc="${+y.tmdb}" data-id="${E(x.id)}">${I("film")}<span>C'est ${E(y.titre)}${y.annee?` (${+y.annee})`:""}<small>${E("Ta copie actuelle : "+[y.definition,y.duree,y.taille].filter(Boolean).join(" · "))}</small></span></button>`).join("")}
    <button type="button" class="o" data-dqc="non" data-id="${E(x.id)}">${I("x")}<span>${o.length>1?"Aucun de ces films":"Ce n'est pas ce film"}</span></button></div>`;
  return `<li class="dq-c"><h4>${E(etat==="relie"?x.titre+(x.annee?` (${x.annee})`:""):x.nom)}</h4>${etat==="relie"?`<p>${E(x.nom)}</p>`:""}<p>${E(lieu(x))}</p>${x.phrase&&(etat==="relie"||x.choix==="")?`<p class="dq-ph">${E(x.phrase)}</p>`:""}${b}</li>`;
}
const bloc=(id,t,n,note,l)=>l.length?`<section class="dq-s" id="dq-${id}" aria-labelledby="dq-h-${id}"><h3 id="dq-h-${id}">${t}<span class="n">${n}</span></h3>${note?`<p class="dq-n">${note}</p>`:""}<ul class="dq-l">${l.join("")}</ul></section>`:"";
const replie=(id,t,n,l)=>l.length?`<section class="dq-s" id="dq-${id}"><details data-dq-d="${id}"><summary>${t} (${n})${I("chevron-down")}</summary><ul class="dq-l">${l.join("")}</ul></details></section>`:"";
function passage(){
  if(D.incident)return D.incident;
  if(typeof D.maj!=="number")return "";
  const m=Math.max(0,Math.round((Date.now()/1000-D.maj)/60));
  return m<2?"La station vient de passer.":m<60?`La station est passée il y a ${m} minutes. Elle passe toutes les dix minutes.`:`La station n'est pas passée depuis ${m<120?"une heure":m<2880?Math.round(m/60)+" heures":Math.round(m/1440)+" jours"} : cet écran n'est peut-être plus à jour.`;
}
function deposer(ouvert){
  return `<div class="dq-c dq-ou">${I("folder-down")}<h4>Où déposer tes copies</h4>
    <p>Dossier de la station : <code>${E(T(D.dossier)||"arrivee-disques")}</code></p><p>Uniquement les copies de tes propres disques, en mkv, mp4 ou m4v. Seules, ou en dossiers de saison.</p>
    <details data-dq-d="nom"${ouvert?" open":""}><summary>Comment nommer les fichiers${I("chevron-down")}</summary><ul class="dq-nom">
      <li><b>Le Voyage de Chihiro (2001).mkv</b>Un film : son titre et son année.</li>
      <li><b>Lost S01E04.mkv</b>Un épisode : la série, la saison et le numéro.</li>
      <li><b>Lost / Saison 1 / 04.mkv</b>Une saison entière : un dossier par série, un dossier par saison.</li>
      <li><b>Dune (2021) IMAX.mkv</b>Une édition : ajoute IMAX ou Version longue.</li></ul></details></div>`;
}
function rendre(){
  if(!D)return;
  let h;
  if(!D.ok)h=`<p class="dq-maj">${E(T(D.message)||"La médiathèque ne répond pas pour l'instant.")}</p><div class="dq-b"><button type="button" data-dq-re>Réessayer</button></div>`;
  else{
    const K=D.copies||{},co=L(D.comparer),pr=L(D.a_preciser),ec=L(D.en_cours),rf=L(D.refuses),ra=L(D.ranges),ac=L(K.a_confirmer),re=L(K.relies),ej=L(K.ecartes);
    const vide=!(co.length||pr.length||ec.length||rf.length||ra.length);
    h=(D.pret?`<p class="dq-maj">${E(passage())}</p>`:`<p class="dq-maj">La station n'a pas encore fait de passage.</p>`)+deposer(vide&&!ac.length)
     +(vide&&D.pret?`<p class="dq-n" style="margin-top:16px">Le dossier est vide. Dès qu'un fichier y arrive, tu le verras ici.</p>`:"")
     +(D.ignores?`<p class="dq-n" style="margin-top:16px">${s_(+D.ignores,"fichier laissé tel quel : copie pas finie, ou pas une vidéo.","fichiers laissés tels quels : copies pas finies, ou pas des vidéos.")}</p>`:"")
     +bloc("comparer","Tu les as déjà",co.reduce((n,x)=>n+x.fichiers.length,0),"Ta copie actuelle n'est jamais remplacée. Choisis de garder les deux, ou de laisser la nouvelle de côté.",co.map(carteComparer))
     +bloc("preciser","À préciser",pr.length,"Ces fichiers n'ont pas bougé. Renomme-les, la station réessaiera toute seule.",pr.map(x=>carte(x)))
     +bloc("encours","En cours",ec.length,"",ec.map(x=>carte(x,x.choix&&!x.actif?`<div class="dq-b"><button type="button" data-dq="annuler" data-ids="${E(x.id)}">${I("rotate-ccw")}Annuler ce choix</button></div>`:"")))
     +bloc("refuses","Refusés",rf.length,"Ces fichiers ne peuvent pas être rangés. Ils sont toujours dans le dossier.",rf.map(x=>carte(x)))
     +bloc("ranges","Rangés",ra.length,"",ra.slice(0,6).map(x=>carteRange(x)))+(ra.length>6?replie("ranges2","Les autres fichiers rangés",ra.length-6,ra.slice(6).map(x=>carteRange(x))):"")
     +bloc("confirmer","À confirmer",ac.length,"Ces fichiers sont déjà sur ton disque et ressemblent à un film que tu as. Dis lequel : tu pourras choisir entre les deux copies sur la fiche du film. Aucun fichier n'est déplacé.",ac.map(x=>carteCopie(x,"")))
     +replie("relies","Copies déjà reliées à leur film",re.length,re.map(x=>carteCopie(x,"relie")))
     +replie("ecartes","Fichiers écartés",ej.length,ej.map(x=>carteCopie(x,"ecarte")));
  }
  if(C.dataset.h===h)return;                 /* n'écrire que si le contenu change */
  const ouverts=[...C.querySelectorAll("details[data-dq-d]")].map(d=>[d.dataset.dqD,d.open]),a=C.contains(document.activeElement)?document.activeElement.closest("li,section"):null,
    rang=a?[...C.querySelectorAll("li,section")].indexOf(a):-1;
  C.dataset.h=h;C.innerHTML=h;
  ouverts.forEach(([k,o])=>{const d=[...C.querySelectorAll("details[data-dq-d]")].find(x=>x.dataset.dqD===k);if(d)d.open=o});
  if(rang>=0){const z=C.querySelectorAll("li,section")[rang],b=z&&z.querySelector("button,summary");if(b)b.focus({preventScroll:true})}
}
function carteRange(x){
  if(!x.tmdb||!x.genre)return carte(x);
  return `<li class="dq-c"><button type="button" class="dq-f" data-dq-fiche="${x.genre}:${+x.tmdb}" data-t="${E(x.titre)}"><b>${E(x.titre)}</b><span>${E(lieu(x))}</span><span>${E(x.phrase)}</span></button></li>`;
}

/* ---------- données et choix ---------- */
async function charger(){
  if(enf()||OCCUPE)return;
  const n=++SEQ;let d=null;
  try{const r=await fetch("/w/mes-disques",{credentials:"same-origin",cache:"no-store"});d=await r.json()}catch(e){d=null}
  if(n!==SEQ)return;
  if(d&&d.ok&&Array.isArray(d.comparer))D=d;else if(!D||!D.ok)D={ok:false,message:d&&d.message};   /* coupure : le dernier état lu reste affiché */
  rendre();
}
async function envoyer(corps){
  if(OCCUPE)return;OCCUPE=true;SEQ++;
  C.setAttribute("aria-busy","true");C.querySelectorAll(".dq-b button").forEach(b=>b.disabled=true);
  let d=null;
  try{const r=await fetch("/w/mes-disques",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(corps)});d=await r.json()}catch(e){}
  OCCUPE=false;C.removeAttribute("aria-busy");C.querySelectorAll(".dq-b button").forEach(b=>b.disabled=false);
  if(d&&d.vue&&d.vue.ok){D=d.vue;rendre()}
  if(typeof msg==="function")msg(T(d&&d.message)||"La médiathèque ne répond pas : rien n'a été noté.",d&&d.ok?"ok":"err");
}
C.addEventListener("click",e=>{
  const b=e.target.closest("button");if(!b||b.disabled)return;const x=b.dataset;
  if(x.dq)return envoyer({ids:x.ids.split(","),choix:x.dq});
  if(x.dqc)return envoyer({version:x.id,choix:/^\d+$/.test(x.dqc)?+x.dqc:x.dqc});
  if("dqRe" in x)return charger();
  if(x.dqFiche&&window.ouvrirFiche){const [g,t]=x.dqFiche.split(":");window.ouvrirFiche({type:g,tmdb:+t,titre:x.t||""})}
});

/* ---------- la vue et son entrée sous « Plus » ---------- */
function minuter(oui){clearInterval(MIN);MIN=oui?setInterval(()=>{if(V.hidden)return minuter(false);if(!document.hidden)charger()},60000):0}
const orig=window.montrerVue;
window.montrerVue=function(v){
  if(v!=="disques")return orig.apply(this,arguments);
  if(enf()){history.replaceState(null,"","#accueil");return orig.call(this,"accueil")}
  vueCour="disques";document.body.dataset.vue="disques";
  document.querySelectorAll(".vue").forEach(el=>el.hidden=el!==V);
  document.querySelectorAll("nav.vues a,#menu-plus a").forEach(a=>{if((a.dataset.v||a.dataset.mv)==="disques")a.setAttribute("aria-current","page");else a.removeAttribute("aria-current")});
  charger();minuter(true);
};
function ouvrir(){
  if(enf())return;
  if(window.designRecherche&&document.body.classList.contains("d-cherche"))window.designRecherche.fermer();
  if(vueCour==="disques"){scrollTo({top:0,behavior:"smooth"});return}
  history.replaceState(null,"","#disques");window.montrerVue("disques");scrollTo({top:0});
}
window.disquesOuvrir=ouvrir;
function entree(){
  const mp=$("#menu-plus");if(!mp||mp.querySelector('[data-mv="disques"]'))return;
  const b=mp.querySelector('.d-liste [data-mv="gardes"]')||mp.querySelector('.d-liste [data-mv="bilan"]');if(!b)return;
  const a=document.createElement("a");a.href="#disques";a.dataset.mv="disques";
  a.innerHTML=`${I("disc-3")}<span>Mes disques<small>Ranger les copies de tes disques</small></span>`;
  a.addEventListener("click",e=>{e.preventDefault();ouvrir()});b.after(a);
}
setTimeout(entree,150);addEventListener("load",()=>setTimeout(entree,150));
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&!V.hidden)charger()});
new MutationObserver(()=>{if(enf()&&vueCour==="disques"){D=null;C.innerHTML="";delete C.dataset.h;history.replaceState(null,"","#accueil");window.montrerVue("accueil")}}).observe(document.body,{attributes:true,attributeFilter:["class"]});
if(location.hash==="#disques")window.montrerVue("disques");
})();
