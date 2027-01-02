/* pistes_titre.js : « Langue et sous-titres » d'un titre possédé, dans « Plus d'options » de la fiche (v1.0.2, choix-par-titre, 02/01/2027 ; serveur : pistes_titre.py).
   - Une ligne dans « Plus d'options » (film ou série présents chez toi, adultes seulement) ; elle ouvre une feuille : langue du son (Automatique, puis les langues
     présentes dans le fichier) et sous-titres (Automatique, Aucun, puis ceux présents). Un toucher = enregistré pour ce titre (une série = un seul réglage).
   - « Automatique » efface le réglage.
   - Au lancement sur la TV (lireTV, tv.js) : window.pistesTitreLance(o) demande au serveur d'appliquer le réglage (telecommande.appliquer_pistes) ;
     piste absente du fichier : rien, sans erreur.
   - Film : une ligne « Sous-titres décalés ? » qui ouvre le signalement existant (signaler.js), sans rien dupliquer.
   - Écriture dans le DOM seulement si la ligne manque ou change (aucune écriture au repos). */
"use strict";
(function(){
const $=s=>document.querySelector(s);
const e_=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ic_=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const enf=()=>{try{return document.body.classList.contains("enfants")||(typeof profil!=="undefined"&&profil==="enfants")}catch(e){return false}};
const dire=(t,s)=>{if(typeof msg==="function")msg(t,s)};
/* langues que la télé sait choisir (telecommande.py), nom en français */
const NOMS={fr:"Français",en:"Anglais",ja:"Japonais",ko:"Coréen",es:"Espagnol",it:"Italien",de:"Allemand"};
const CODES={fre:"fr",fra:"fr",fr:"fr",french:"fr","français":"fr",francais:"fr",eng:"en",en:"en",english:"en",anglais:"en",jpn:"ja",ja:"ja",japanese:"ja",japonais:"ja",
  kor:"ko",ko:"ko",korean:"ko","coréen":"ko",coreen:"ko",spa:"es",es:"es",spanish:"es",espagnol:"es",ita:"it",it:"it",italian:"it",italien:"it",ger:"de",deu:"de",de:"de",german:"de",allemand:"de"};
const ORDRE=["fr","en","ja","ko","es","it","de"];
function codes(s){   /* « fre/eng », « French, English », ["fre","eng"] -> ["fr","en"] (ordre fixe, sans doublon, seulement les langues choisissables) */
  const L=Array.isArray(s)?s:String(s==null?"":s).split(/[\/,|]+/);const vu=new Set();
  for(const x of L){const c=CODES[String(x).trim().toLowerCase()];if(c)vu.add(c)}
  return ORDRE.filter(c=>vu.has(c));
}
/* pistes du fichier depuis les données de la fiche (options.js : OPT.d) ; série : tous les épisodes présents de la saison affichée */
function pistesDe(O){
  const d=O&&O.d,o=O&&O.o;if(!d||!o)return null;
  const fs=[];
  if(o.type==="movie"){const T=d.telecharger;if(T&&T.present&&T.fichier)fs.push(T.fichier)}
  else(d.episodes||[]).forEach(x=>{if(x&&x.fichier)fs.push(x.fichier)});
  if(!fs.length)return null;
  const a=new Set(),s=new Set();
  fs.forEach(f=>{codes(f.langues).forEach(c=>a.add(c));codes(f.sous_titres).forEach(c=>s.add(c))});
  return {audio:ORDRE.filter(c=>a.has(c)),st:ORDRE.filter(c=>s.has(c))};
}
function dit(r){   /* réglage -> phrase courte pour la ligne */
  if(!r||(!r.audio&&!r.st))return "Automatique";
  const p=[];if(r.audio)p.push(NOMS[r.audio]||"");
  if(r.st)p.push(r.st==="off"?"sans sous-titres":"sous-titres "+(NOMS[r.st]||"").toLowerCase());
  return p.filter(Boolean).join(", ")||"Automatique";
}
async function appel(methode,chemin,corps){
  try{const r=await fetch(chemin,Object.assign({method:methode,credentials:"same-origin"},corps?{headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(corps)}:{}));return await r.json()}
  catch(e){return {ok:false}}
}

let FI=null,REG=null;   /* fiche ouverte {type,tmdb,titre,chez} ; réglage connu {cle,audio,st} */
const cleFi=()=>FI?FI.type+":"+FI.tmdb:"";
const prev=window.apresFiche;
const retenir=o=>{FI=o&&o.tmdb?{type:o.type,tmdb:+o.tmdb,titre:o.titre||"",chez:["bib","disponible","partiel"].includes(o.code)}:null;if(!FI||REG&&REG.cle!==cleFi())REG=null;poser()};
window.apresFiche=o=>{if(prev)prev(o);retenir(o)};

/* ---- feuille ---- */
function ouvrir(){
  if(typeof window.designFeuille!=="function"||!FI||enf())return;
  const O=window.optFiche&&window.optFiche(),P=pistesDe(O)||{audio:[],st:[]},info=FI;
  const f=window.designFeuille("pt-feuille","Langue et sous-titres"),c=f.querySelector(".d-feuille-c");
  let cur=REG&&REG.cle===cleFi()?{audio:REG.audio||"",st:REG.st||""}:{audio:"",st:""};
  const ligne=(g,v,t)=>`<button type="button" class="d-ligne" role="radio" aria-checked="${cur[g]===v}" data-pt="${g}" data-v="${v}"><span class="d-lib">${e_(t)}</span></button>`;
  const rendre=()=>{
    c.innerHTML=`<p class="pt-quoi">${e_(info.titre)}</p>
      <h4 class="pt-h" id="pt-h1">Langue</h4><div class="d-liste" role="radiogroup" aria-labelledby="pt-h1">${ligne("audio","","Automatique")}${P.audio.map(x=>ligne("audio",x,NOMS[x])).join("")}</div>
      <h4 class="pt-h" id="pt-h2">Sous-titres</h4><div class="d-liste" role="radiogroup" aria-labelledby="pt-h2">${ligne("st","","Automatique")}${ligne("st","off","Aucun")}${P.st.map(x=>ligne("st",x,NOMS[x])).join("")}</div>
      <p class="pt-note">${info.type==="tv"?"Vaut pour tous les épisodes de la série. ":""}Appliqué quand tu lances sur la TV. Si ce choix n'est pas dans le fichier, la télé choisit toute seule.</p>
      ${info.type==="movie"?`<div class="d-liste"><button type="button" class="d-ligne d-chev" data-pt-decale>${ic_("captions")}<span class="d-lib">Sous-titres décalés ?<small>Le dire, pour qu'on regarde</small></span></button></div>`:""}`;
  };
  rendre();
  let su=!!(REG&&REG.cle===cleFi());   /* réglage déjà connu ? sinon il est lu avant tout enregistrement : un choix n'efface jamais l'autre */
  const savoir=async()=>{if(!su&&await lire()&&cleFi()===info.type+":"+info.tmdb){su=true;cur={audio:REG.audio||"",st:REG.st||""};rendre()}return su};
  if(!su)savoir();
  c.onclick=async ev=>{
    if(ev.target.closest("[data-pt-decale]")){f.close();if(typeof window.signalerProbleme==="function"){
      window.signalerProbleme({nom:info.titre,corps:{type:"movie",tmdb:info.tmdb,titre:info.titre}});
      const b=document.querySelector('#sg-feuille [data-sg="sous-titres"]');if(b)b.click()}   /* le choix « Sous-titres décalés » est déjà fait */
      return}
    const b=ev.target.closest("[data-pt]");if(!b)return;
    if(!await savoir()){dire("Pas enregistré pour l'instant : réessaie dans un moment.","err");return}
    const neuf=Object.assign({},cur,{[b.dataset.pt]:b.dataset.v});
    if(neuf.audio===cur.audio&&neuf.st===cur.st)return;
    const d=await appel("POST","/w/pistes-titre",{type:info.type,tmdb:info.tmdb,audio:neuf.audio,st:neuf.st});
    if(!d||!d.ok){dire(d&&d.message||"Pas enregistré pour l'instant : réessaie dans un moment.","err");return}
    cur=neuf;REG={cle:info.type+":"+info.tmdb,audio:neuf.audio||null,st:neuf.st||null};rendre();
    const l=c.querySelector('[data-pt="'+b.dataset.pt+'"][aria-checked="true"]');if(l)l.focus({preventScroll:true});
    dire(d.message||"C'est retenu pour ce titre.","ok");majLigne();
  };
  f.showModal();
}

/* ---- la ligne dans « Plus d'options » (posée seulement si elle manque ou change) ---- */
function possede(){const O=window.optFiche&&window.optFiche();return !!(O&&FI&&O.o&&+O.o.tmdb===FI.tmdb&&pistesDe(O))}
function majLigne(){
  const l=document.getElementById("pt-ligne");if(!l)return;
  const v=l.querySelector(".d-val"),t=dit(REG&&REG.cle===cleFi()?REG:null);if(v&&v.textContent!==t)v.textContent=t;
}
function poser(){
  const c=$("#d-plus-opt .d-corps"),ex=document.getElementById("pt-ligne");
  const bon=FI&&!enf()&&c&&$("#fiche")&&$("#fiche").open&&possede();
  if(!bon){if(ex)ex.remove();return}
  if(ex&&ex.dataset.cle===cleFi()&&ex.parentNode===c){return}
  if(ex)ex.remove();
  const b=document.createElement("button");b.type="button";b.id="pt-ligne";b.className="d-ligne d-chev";b.dataset.cle=cleFi();
  b.innerHTML=`${ic_("captions")}<span class="d-lib">Langue et sous-titres</span><span class="d-val"></span>`;
  b.addEventListener("click",ouvrir);c.appendChild(b);majLigne();
  if(!REG)lire();
}
/* réglage du titre ouvert, lu une fois ; -> vrai s'il est connu (un échec laisse REG vide : relu au prochain besoin, jamais pris pour « Automatique ») */
async function lire(){
  const k=cleFi(),I=FI;if(!I)return false;if(REG&&REG.cle===k)return true;
  const d=await appel("GET","/w/pistes-titre?type="+I.type+"&tmdb="+I.tmdb);
  if(cleFi()!==k||!d||!d.ok)return false;
  if(!(REG&&REG.cle===k)){const r=d.reglage;REG={cle:k,audio:r&&r.audio||null,st:r&&r.st||null}}
  majLigne();return true;
}
{const fc=$("#f-corps");if(fc)new MutationObserver(()=>{clearTimeout(poser.t);poser.t=setTimeout(poser,150)}).observe(fc,{childList:true,subtree:true})}

/* ---- au lancement sur la TV (appelé par lireTV, tv.js, après un lancement réussi) ---- */
window.pistesTitreLance=async o=>{
  try{
    if(enf()||!o||!o.tmdb||!["movie","tv"].includes(o.type))return;
    const d=await appel("POST","/w/pistes-titre/appliquer",{type:o.type,tmdb:+o.tmdb});
    if(d&&d.ok&&d.applique&&d.message)dire(d.message);
  }catch(e){}
};

const st=document.createElement("style");
st.textContent=`#pt-ligne{margin:8px 0 0;border-radius:var(--r,12px);background:var(--s1);min-height:52px}
#pt-feuille .pt-quoi{margin:0 16px 8px;font-size:16px;font-weight:600;color:var(--t1)}
#pt-feuille .pt-h{margin:12px 16px 6px;font-size:14px;font-weight:600;color:var(--t2)}
#pt-feuille .d-ligne{min-height:48px}
#pt-feuille [data-pt][aria-checked="true"]{font-weight:600!important}
#pt-feuille [data-pt][aria-checked="true"]::after{content:"\\2713";margin-left:auto;color:var(--laiton);font-weight:600}
#pt-feuille .pt-note{margin:0 16px 12px;font-size:14px;color:var(--t2)}`;
document.head.appendChild(st);
window.pistesTitre={codes,pistesDe,dit,poser,ouvrir};
if(window.derniereFiche&&$("#fiche")&&$("#fiche").open)retenir(window.derniereFiche);   /* fiche ouverte avant ce script (lien direct, notification) */
if(window.ficheEssentiel)try{window.ficheEssentiel()}catch(e){}   /* fiche ouverte avant ce script : design.js pose le repli si rien d'autre ne le remplit */
poser();
})();
