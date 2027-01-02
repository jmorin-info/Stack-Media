/* Lot Versions (26/12) : « Tes versions », UN seul bloc sur la fiche pour choisir ENTRE LES FICHIERS DÉJÀ PRÉSENTS chez soi. iPhone d'abord.
   - Une carte par version : image, son, langues, édition, taille ; celle qui est lue porte « Utilisée ». Toucher la carte la retient pour ce
     profil ; « Lire sur la TV » et « Sur ce téléphone » la retiennent et la lancent, en un toucher.
   - Série : « Toute la saison » ou « Cet épisode » ; les épisodes qui n'ont pas cette version sont nommés.
   - Une seule version chez soi : une ligne, pas de bloc. Titre pas chez soi : rien.
   Données et choix : /w/versions-ici (versions_ici.py). Lecture : window.lireTV (tv.js) et bloc « Sur ce téléphone » (mobile.js), les voies
   existantes. Rien ici ne cherche, ne compare ni ne demande une version venue d'ailleurs. Profil Enfants : la TV seulement. */
"use strict";
(function(){
const $=(s,r)=>(r||document).querySelector(s);
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const IC=(n,t)=>`<svg class="ic" width="${t||18}" height="${t||18}" aria-hidden="true" focusable="false"><use href="#i-${n}"/></svg>`;
const enf=()=>{try{return typeof enfants==="function"?enfants():document.body.classList.contains("enfants")}catch(e){return false}};
const dire=t=>{if(t&&typeof msg==="function")msg(t)};
document.head.insertAdjacentHTML("beforeend",`<style id="vi-style">
@media(max-width:899px){#f-corps>#vi-bloc,#f-corps>#vi-une{order:4}}   /* affiche.js range la fiche par « order » : juste sous « Versions et qualité » et les actions */
#vi-bloc{margin:20px 16px 16px}
#vi-bloc h3{font-size:20px;font-weight:600;margin:0 0 4px}
#vi-bloc .vi-note{margin:0 0 12px;font-size:14px;line-height:1.45;color:var(--t2)}
#vi-bloc .vi-liste{list-style:none;margin:0;padding:0;display:grid;gap:8px}
.vi-v{background:var(--s1);border-radius:12px;overflow:hidden}
.vi-v.vi-lue{box-shadow:inset 0 0 0 2px var(--laiton-fond,#D4A54A)}
#vi-bloc .vi-choisir{display:grid;grid-template-columns:22px 1fr;gap:4px 12px;width:100%;min-height:44px;padding:14px 16px 10px;border:0;border-radius:12px;background:transparent;color:var(--t1);font:inherit;text-align:left;cursor:pointer}
#vi-bloc .vi-choisir:active{background:var(--s2)}
.vi-rond{width:22px;height:22px;border-radius:999px;box-shadow:inset 0 0 0 2px var(--t3);display:grid;place-items:center}
.vi-lue .vi-rond{background:var(--laiton-fond,#D4A54A);box-shadow:none;color:var(--sur-laiton,#15100A)}
.vi-t{display:flex;flex-wrap:wrap;align-items:center;gap:4px 8px;font-size:16px;font-weight:600;min-height:22px}
.vi-t small{font-size:12px;font-weight:600;color:var(--laiton)}
.vi-f{grid-column:2;display:grid;grid-template-columns:62px 1fr;gap:3px 10px;font-size:14px;line-height:1.4;color:var(--t1)}
.vi-f>span:nth-child(odd){color:var(--t2)}.vi-f>span{overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.vi-manque{display:grid;grid-template-columns:18px 1fr;gap:8px;margin:0;padding:2px 16px 8px 18px;font-size:14px;line-height:1.4;color:var(--t2)}
.vi-manque .ic{margin-top:1px;color:var(--warn)}html[data-theme="clair"] .vi-manque .ic{color:#6B4500}
.vi-acts{display:flex;flex-wrap:wrap;gap:8px;padding:2px 16px 14px}
#vi-bloc .vi-acts button{flex:1 1 132px;min-height:44px;padding:8px 6px;border:0;border-radius:12px;background:var(--s3);color:var(--t1);font:inherit;font-size:14px;font-weight:600;display:inline-flex;align-items:center;justify-content:center;gap:8px;cursor:pointer}
#vi-bloc button:disabled{opacity:.5;cursor:default}
body.box-absente #vi-bloc [data-vi-tv]{opacity:.45}
.vi-seg{display:flex;gap:4px;margin:0 0 8px;padding:4px;border-radius:12px;background:var(--s1)}
#vi-bloc .vi-seg button{flex:1;min-height:44px;padding:0 8px;border:0;border-radius:9px;background:transparent;color:var(--t2);font:inherit;font-size:14px;font-weight:600;cursor:pointer}
#vi-bloc .vi-seg button[aria-pressed="true"]{background:var(--s3);color:var(--t1)}
#vi-bloc select{width:100%;min-height:44px;margin:0 0 8px;padding:0 12px;border:1px solid var(--s3);border-radius:12px;background:var(--s1);color:var(--t1);font:inherit;font-size:16px}
.vi-lab{display:block;font-size:14px;color:var(--t2);margin:0 0 4px}
#vi-bloc .vi-annuler{display:inline-flex;align-items:center;gap:8px;min-height:44px;margin:4px 0 0;padding:0 12px 0 0;border:0;background:transparent;color:var(--t1);font:inherit;font-size:14px;font-weight:600;cursor:pointer}
#vi-une{margin:12px 16px 0;font-size:14px;color:var(--t2)}
@media(min-width:760px){#vi-bloc .vi-liste{grid-template-columns:repeat(auto-fit,minmax(300px,1fr))}}
@media(min-width:1100px){#f-corps>#vi-bloc,#f-corps>#vi-une{grid-column:1;margin-left:24px;margin-right:0}}
</style>`);

let D=null,O=null,CLE="",PORTEE="saison",EP=0,EPVOULU=false,SAISON=null,OCCUPE=false,SEQ=0;
const nu=v=>Object.assign({},v);
const lue=v=>D.type==="movie"?D.lue===v.id:PORTEE==="episode"?(D.lues||{})[EP]===v.id:(D.lue||D.choix_saison)===v.id;
const a_=(v,e)=>D.type==="movie"||v.episodes.includes(+e);
/* l'épisode que « Lire » lance pour toute la saison : le suivant à voir s'il est dans cette saison, sinon le premier de cette version */
function suivant(){   /* le même que « Reprendre S1 É3 » (vus.js), sinon celui du journal de la station (serie.js) */
  const V=window.vusFiche&&window.vusFiche(),S=window.serieSaisons&&window.serieSaisons();
  return V&&V.d&&V.d.serie&&V.d.serie.prochain||S&&S.r&&S.r.suivant||null;
}
function prochain(v){
  const x=suivant();
  return x&&+x.s===+D.saison&&v.episodes.includes(+x.e)?+x.e:v.episodes[0];
}
const epDe=v=>D.type==="movie"?null:PORTEE==="episode"?EP:prochain(v);
function fiche(v){
  const x=PORTEE==="episode"&&D.type==="tv"&&v.par_episode&&v.par_episode[EP]?Object.assign(nu(v),v.par_episode[EP]):v;
  const t=D.type==="tv"?(PORTEE==="episode"?(v.tailles||{})[EP]:v.taille_txt+" en tout"):[v.taille_txt,v.duree_txt].filter(Boolean).join(" · ");
  return [["Image",x.image],["Son",x.son],["Langues",x.langues],["Édition",x.edition],["Taille",t]].filter(l=>l[1]).map(([a,b])=>`<span>${a}</span><span>${esc(b).replace(/ :/g,"\u00a0:")}</span>`).join("");
}
function carte(v){
  const ok=lue(v),abs=PORTEE==="episode"&&!a_(v,EP),e=epDe(v),n=D.type==="tv"&&PORTEE==="saison"&&!ok?Object.values(D.lues||{}).filter(x=>x===v.id).length:0;
  const tel=!enf()&&!abs&&(D.type==="movie"?v.tel:(v.tel||{})[e]);
  const man=abs?`Pas pour l'épisode ${EP}.`:D.type==="tv"&&PORTEE==="saison"&&v.manque.length?`${v.manque.length>1?"Épisodes":"Épisode"} ${v.manque_txt} : pas dans cette version. L'autre sera lue.`:"";
  return `<li class="vi-v${ok?" vi-lue":""}"><button type="button" class="vi-choisir" data-vi="${esc(v.id)}" aria-pressed="${ok}"${abs?" disabled":""}>
      <span class="vi-rond">${ok?IC("check",16):""}</span><span class="vi-t">${esc(v.nom)}${ok?"<small>Utilisée</small>":n?`<small>Utilisée pour ${n} épisode${n>1?"s":""}</small>`:""}</span>
      <span class="vi-f">${fiche(v)}</span></button>
    ${man?`<p class="vi-manque">${IC("info")}<span>${esc(man)}</span></p>`:""}
    ${abs?"":`<div class="vi-acts"><button type="button" data-vi-tv="${esc(v.id)}">${IC("tv")}<span>${e?`Lire É${e} sur la TV`:"Lire sur la TV"}</span></button>${tel?`<button type="button" data-vi-tel="${esc(v.id)}">${IC("smartphone")}<span>${e?`É${e} sur téléphone`:"Sur ce téléphone"}</span></button>`:""}</div>`}</li>`;
}
function rendre(){
  let b=$("#vi-bloc"),u=$("#vi-une");
  const pr=$("#d-principal"),fa=$("#f-corps .fiche-act"),ancre=[$("#se-suite"),fa,pr,$("#f-corps .fiche-in")].filter(x=>x&&x.isConnected).sort((x,y)=>x.compareDocumentPosition(y)&4?1:-1)[0];
  if(!D||!D.ok||!D.present||!ancre){if(b)b.remove();if(u)u.remove();return}
  if(!D.versions.length||D.versions.length<2){
    if(b)b.remove();
    if(!u){u=document.createElement("p");u.id="vi-une"}
    /* n'écrire que si le texte change : une réécriture à l'identique relance les observateurs de la fiche, qui n'est alors jamais au repos
       (menu « … » des épisodes, « Plus d'options » et « Choisir la version » jamais posés, 26/12) */
    const tx=D.type==="movie"?"Une seule version chez toi.":"Une seule version de chaque épisode chez toi.";if(u.textContent!==tx)u.textContent=tx;
    if(ancre.nextElementSibling!==u)ancre.after(u);return}
  if(u)u.remove();
  if(!b){b=document.createElement("section");b.id="vi-bloc";b.setAttribute("aria-labelledby","vi-titre");b.addEventListener("click",clic);b.addEventListener("change",changer)}
  if(ancre.nextElementSibling!==b)ancre.after(b);
  const ou=enf()?"sur la TV":"sur la TV et sur ce téléphone",tv=D.type==="tv";
  if(tv&&(!EPVOULU||!(EP in (D.lues||{})))){const x=suivant();EP=x&&+x.s===+D.saison&&(+x.e in D.lues)?+x.e:+Object.keys(D.lues)[0]}
  const note=D.pourquoi==="choix"?`Retenu pour ${esc(D.profil)}, ${ou}.`:D.pourquoi==="regle"?`En français d'abord pour ${esc(D.profil)}. Touche une version pour changer.`:`Touche la version à lire : c'est retenu pour ${esc(D.profil)}, ${ou}.`;
  const h=`<h3 id="vi-titre">Tes versions${tv?` · saison ${+D.saison}`:""}</h3><p class="vi-note">${note}</p>
    ${tv&&D.saisons.length>1?`<div class="vi-seg" role="group" aria-label="Saison">${D.saisons.map(s=>`<button type="button" data-vi-saison="${+s}" aria-pressed="${+s===+D.saison}">Saison ${+s}</button>`).join("")}</div>`:""}
    ${tv?`<div class="vi-seg" role="group" aria-label="Pour quoi choisir"><button type="button" data-vi-portee="episode" aria-pressed="${PORTEE==="episode"}">Cet épisode</button><button type="button" data-vi-portee="saison" aria-pressed="${PORTEE==="saison"}">Toute la saison</button></div>`:""}
    ${tv&&PORTEE==="episode"?`<label class="vi-lab" for="vi-ep">Épisode</label><select id="vi-ep">${Object.keys(D.lues).map(Number).sort((x,y)=>x-y).map(e=>`<option value="${e}"${e===EP?" selected":""}>${e}${(D.titres||{})[e]?" · "+esc(D.titres[e]):""}</option>`).join("")}</select>`:""}
    <ul class="vi-liste">${D.versions.map(carte).join("")}</ul>
    ${D.annulable?`<button type="button" class="vi-annuler" data-vi-annuler>${IC("rotate-ccw")}Annuler le dernier choix</button>`:""}`;
  if(b.dataset.h===h)return;
  const act=b.contains(document.activeElement)?document.activeElement:null,att=act&&[...act.attributes].find(x=>x.name.startsWith("data-vi")),q=att?`[${att.name}="${att.value}"]`:act&&act.id==="vi-ep"?"#vi-ep":"";
  b.dataset.h=h;b.innerHTML=h;
  if(act){const z=(q&&$(q,b))||$('.vi-choisir[aria-pressed="true"]',b);if(z)z.focus({preventScroll:true})}
}
async function charger(force){
  const F=window.optFiche&&window.optFiche(),f=$("#fiche");
  if(!F||!F.o||!F.d||!f||!f.open)return;
  if(F.d.refuse||!+F.o.tmdb||(F.o.type!=="movie"&&F.o.type!=="tv")){D=null;rendre();return}
  const cle=window.ficheN+":"+F.o.type+":"+F.o.tmdb;
  if(CLE!==cle){CLE=cle;D=null;PORTEE="saison";EP=0;EPVOULU=false;SAISON=null;rendre()}
  O=F.o;
  if(D&&!force){rendre();return}
  if(charger.k===cle&&!force)return;      /* déjà en route (ou sans réponse pour cette fiche) */
  charger.k=cle;const n=++SEQ;
  const s=SAISON!=null?SAISON:F.d.saison;let d=null;
  try{const r=await fetch(`/w/versions-ici?type=${O.type}&tmdb=${+O.tmdb}${O.type==="tv"&&s!=null?"&saison="+(+s):""}`,{credentials:"same-origin"});d=r.ok?await r.json():null}catch(e){}
  if(CLE!==cle||n!==SEQ)return;
  if(!d)charger.k="";      /* 02/01/2027 : lecture ratée : le prochain passage (repli, redessin) relit ; avant, le bloc manquait jusqu'à la fermeture */
  if(d&&d.ok&&Array.isArray(d.versions)){D=d;rendre()}else if(force)msg("Cette saison n'a pas pu se charger : réessaie dans un instant.","err")   /* 29/12 : plus d'appui muet sur « Saison N » */
}
async function envoyer(corps){
  if(OCCUPE)return false;OCCUPE=true;
  const cle=CLE,b=$("#vi-bloc");if(b)b.setAttribute("aria-busy","true");
  let d;
  try{const r=await fetch("/w/versions-ici",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(Object.assign({type:O.type,tmdb:+O.tmdb},corps))});d=await r.json()}
  catch(e){d={ok:false,message:"La médiathèque ne répond pas : réessaie dans un moment."}}
  OCCUPE=false;if(b)b.removeAttribute("aria-busy");
  if(CLE!==cle)return false;
  if(d&&d.vue&&d.vue.ok){D=d.vue;rendre()}
  dire(d&&d.message||(d&&d.ok?"":"Choix non retenu."));
  if(d&&d.ok&&window.blocOptions){const F=window.optFiche&&window.optFiche();if(F&&F.o)window.blocOptions(F.o,F.d.saison)}   /* « Sur ce téléphone » reprend la version retenue */
  return !!(d&&d.ok);
}
/* retient une version (sauf si elle est déjà lue) : film, saison ou épisode */
const retenir=(v,portee,e)=>envoyer(D.type==="movie"?{id:v.id}:{id:v.id,portee,s:+D.saison,e:portee==="episode"?e:undefined});
const deja=(v,e)=>D.type==="movie"?D.lue===v.id&&D.pourquoi==="choix":PORTEE==="saison"?D.choix_saison===v.id&&lue(v):(D.lues||{})[e]===v.id&&D.pourquoi==="choix";
function changer(ev){if(ev.target.id==="vi-ep"){EP=+ev.target.value;EPVOULU=true;rendre()}}
async function clic(ev){
  const b=ev.target.closest("button");if(!b||b.disabled)return;if(!D){window.journalAppui&&window.journalAppui("versions_ici.js : versions absentes");typeof msg==="function"&&msg("Les versions se rechargent : touche encore une fois dans un instant.","err");return}   /* 29/12 : plus de sortie silencieuse */const x=b.dataset;
  if(x.viPortee){PORTEE=x.viPortee;rendre();return}
  if(x.viSaison){SAISON=+x.viSaison;EP=0;EPVOULU=false;charger(true);return}
  if("viAnnuler" in x){await envoyer(D.type==="tv"?{annuler:true,s:+D.saison}:{annuler:true});return}
  const v=D.versions.find(y=>y.id===(x.vi||x.viTv||x.viTel));if(!v)return;
  const e=epDe(v),o=O;
  if(x.vi){if(!deja(v,e))await retenir(v,PORTEE,e);return}
  if(!deja(v,e)&&!await retenir(v,PORTEE,e))return;
  if(x.viTv){if(window.lireTV)window.lireTV(Object.assign({},o,{version:v.id}),e?+D.saison:null,e,$(`#vi-bloc [data-vi-tv="${v.id}"]`));return}
  const t=D.type==="movie"?v.tel:(v.tel||{})[e];if(t)telephone(v,t,e);
}
/* le bloc « Sur ce téléphone » de mobile.js, pour CE fichier ; le contrôle avant VLC part tout seul (un toucher de moins) */
function telephone(v,t,e){
  if(!window.designFeuille||!window.blocTelephoneVersion)return;
  const f=window.designFeuille("vi-tel",(e?`Épisode ${e} · `:"")+v.nom),c=f.querySelector(".d-feuille-c")||f;
  c.innerHTML="";const el=window.blocTelephoneVersion(c,+t.id,t.type);
  c.onclick=ev=>{if(ev.target.closest('[data-t="ici-orig"]'))setTimeout(()=>f.close(),0)};
  if(!f.open)f.showModal();
  let n=0;const i=setInterval(()=>{const b=el&&el.querySelector('.tete [data-t="vlc"]');if(b||++n>40||!f.open){clearInterval(i);if(b&&f.open)b.click()}},200);
}
document.addEventListener("click",ev=>{const d=ev.target.closest("[data-detail]");if(!d||!D||D.type!=="tv")return;
  const F=window.optFiche&&window.optFiche();if(F&&F.d&&+F.d.saison===+D.saison&&(+d.dataset.detail in (D.lues||{}))){EP=+d.dataset.detail;EPVOULU=true;rendre()}});   /* l'épisode ouvert devient « Cet épisode » */
{const prev=window.ficheReplisApres;window.ficheReplisApres=function(){if(prev)prev();try{charger()}catch(e){}}}
{const f=$("#fiche");if(f)f.addEventListener("close",()=>{CLE="";D=null;charger.k="";SEQ++;["#vi-bloc","#vi-une"].forEach(q=>{const x=$(q);if(x)x.remove()})})}
/* « Versions et qualité » (regarder.js) : ses boutons parlent de la version principale */
window.versionsIci={etat:()=>D,principale:async o=>{if(!D||D.type!=="movie"||!O||+O.tmdb!==+o.tmdb||D.versions.length<2||D.lue==="principale")return true;return envoyer({id:"principale"})}};
})();
